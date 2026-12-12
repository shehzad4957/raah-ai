using System.Text.Json;
using System.Text.Json.Nodes;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using Raah.Application.Common;
using Raah.Domain.Entities;
using Raah.Domain.Enums;
using Raah.Infrastructure.AiService;
using Raah.Infrastructure.Persistence;

namespace Raah.Infrastructure.Runs;

/// <summary>Executes one queued run: builds the AI request, streams events, saves each step as it arrives, then the final report.</summary>
internal sealed class RunProcessor(
    RaahDbContext db,
    IAiServiceClient ai,
    RunResultWriter writer,
    TimeProvider timeProvider,
    IOptions<AiServiceOptions> options,
    ILogger<RunProcessor> logger)
{
    /// <summary>How far back to look for reusable records. Not the freshness policy: the AI service decides per source what is
    /// fresh (education-context/operational/policies.yaml, at most 90 days) and drops the rest, so this only has to be at least
    /// that maximum. Checked by ai-service/tests/test_context.py.</summary>
    public static readonly TimeSpan CachedRecordsLookback = TimeSpan.FromDays(90);

    public async Task ProcessAsync(Guid runId, CancellationToken stoppingToken)
    {
        var run = await db.AgentExecutions.SingleOrDefaultAsync(r => r.Id == runId, stoppingToken);
        if (run is null || run.IsTerminal)
        {
            return;
        }

        run.StartedAt = Now;
        await db.SaveChangesAsync(stoppingToken);

        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(stoppingToken);
        timeout.CancelAfter(TimeSpan.FromMinutes(options.Value.RunTimeoutMinutes));
        try
        {
            var reportReceived = false;
            await foreach (var line in ai.StreamRunAsync(await BuildRequestAsync(run, timeout.Token), timeout.Token))
            {
                switch (line.Type)
                {
                    case "step" when line.Data is { } data:
                        await SaveStepAsync(run, data.Deserialize<AiStepEvent>(AiJson.Options)!, timeout.Token);
                        break;
                    case "report" when line.Data is { } data:
                        await SaveReportAsync(run, data, timeout.Token);
                        reportReceived = true;
                        break;
                    case "error":
                        await FailAsync(run, line.Message ?? "The AI service reported an error.");
                        return;
                }
            }

            if (!reportReceived)
            {
                await FailAsync(run, "The AI service ended the run without a report.");
            }
        }
        catch (OperationCanceledException) when (!stoppingToken.IsCancellationRequested)
        {
            await FailAsync(run, $"The run exceeded {options.Value.RunTimeoutMinutes} minutes.");
        }
        catch (DependencyUnavailableException ex)
        {
            await FailAsync(run, ex.Message);
        }
        catch (Exception ex) when (ex is JsonException or InvalidOperationException or ArgumentException or DbUpdateException or KeyNotFoundException)
        {
            logger.LogError(ex, "Run {RunId} could not be processed", run.Id);
            await FailAsync(run, "The run's results could not be processed.");
        }
    }

    private async Task<string> BuildRequestAsync(AgentExecution run, CancellationToken ct)
    {
        var request = new JsonObject
        {
            ["runId"] = run.Id.ToString(),
            ["requestText"] = run.RequestText,
            ["profile"] = JsonNode.Parse(run.ProfileSnapshotJson),
            ["aiProcessingConsent"] = true, // consent was required when the run was accepted (RunService)
            ["cachedRecords"] = await RecentVerifiedRecordsAsync(ct),
        };
        return request.ToJsonString();
    }

    /// <summary>Records from the latest successful run within the lookback; the AI service applies the freshness policy per source.</summary>
    private async Task<JsonArray> RecentVerifiedRecordsAsync(CancellationToken ct)
    {
        var since = Now - CachedRecordsLookback;
        var latest = await db.AgentExecutions.AsNoTracking()
            .Where(r => (r.State == WorkflowState.Completed || r.State == WorkflowState.NeedsHumanReview)
                        && r.CompletedAt >= since && r.ResultJson != null)
            .OrderByDescending(r => r.CompletedAt)
            .Select(r => r.ResultJson)
            .FirstOrDefaultAsync(ct);

        var records = new JsonArray();
        if (latest is not null && JsonNode.Parse(latest)?["results"] is JsonArray results)
        {
            foreach (var result in results)
            {
                if (result?["record"] is { } record)
                {
                    records.Add(record.DeepClone());
                }
            }
        }

        return records;
    }

    private async Task SaveStepAsync(AgentExecution run, AiStepEvent step, CancellationToken ct)
    {
        db.AgentExecutionSteps.Add(new AgentExecutionStep
        {
            ExecutionId = run.Id,
            Sequence = step.Sequence,
            State = step.State,
            Agent = step.Agent,
            Tool = step.Tool,
            InputSummary = step.InputSummary,
            OutputSummary = step.OutputSummary,
            Status = step.Status,
            StartedAt = step.StartedAt.UtcDateTime,
            DurationMs = step.DurationMs,
            SourceUrlsJson = JsonSerializer.Serialize(step.SourceUrls ?? []),
            Error = step.Error,
        });
        if (!AgentExecution.TerminalStates.Contains(step.State))
        {
            run.State = step.State;
        }

        await db.SaveChangesAsync(ct);
    }

    private async Task SaveReportAsync(AgentExecution run, JsonElement data, CancellationToken ct)
    {
        var report = data.Deserialize<AiReport>(AiJson.Options) ?? throw new JsonException("empty report");
        await writer.WriteAsync(run, report, ct);
        run.State = report.State;
        run.ResultJson = WithNotes(data.GetRawText(), writer.ChangeNotes);
        run.CompletedAt = Now;
        run.Error = null;
        // One SaveChanges = one database transaction: the report's rows and the terminal state commit together or not at all.
        await db.SaveChangesAsync(ct);
    }

    /// <summary>Adds the writer's notes (official details changed since stored, Gate 2c) to the report the student sees.</summary>
    private static string WithNotes(string reportJson, IReadOnlyList<string> notes)
    {
        if (notes.Count == 0 || JsonNode.Parse(reportJson) is not JsonObject report)
        {
            return reportJson;
        }

        if (report["notes"] is not JsonArray list)
        {
            list = [];
            report["notes"] = list;
        }

        foreach (var note in notes)
        {
            list.Add(note);
        }

        return report.ToJsonString();
    }

    private async Task FailAsync(AgentExecution run, string message)
    {
        // Discard partially written report rows; keep the steps already saved (they show where the run stopped).
        foreach (var entry in db.ChangeTracker.Entries().Where(e => e.State == EntityState.Added && e.Entity is not AgentExecutionStep).ToList())
        {
            entry.State = EntityState.Detached;
        }

        run.State = WorkflowState.Failed;
        run.Error = message.Length <= 2000 ? message : message[..2000];
        run.CompletedAt = Now;
        await db.SaveChangesAsync(CancellationToken.None);
    }

    private DateTime Now => timeProvider.GetUtcNow().UtcDateTime;
}
