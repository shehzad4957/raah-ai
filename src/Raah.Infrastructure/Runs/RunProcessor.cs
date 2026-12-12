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

    /// <summary>The AI service accepts at most this many cached records per run (RunRequest.cachedRecords max_length).</summary>
    internal const int MaxCachedRecords = 50;

    internal sealed record CycleReading(Guid CycleId, Guid ExecutionId, DateTime CompletedAt, string Slug, string CycleLabel);

    /// <summary>Recently read opportunities the AI service may reuse instead of paying to read their pages again (Gate 2d, D-046).
    /// The opportunity tables choose WHICH cycles: every cycle evaluated in a successful run within the lookback, not rejected,
    /// newest reading per cycle. The content is that run's own record, exactly as the AI service produced and verified it
    /// (the tables keep a cycle's original facts while a revision is pending, so rebuilding from them could serve outdated
    /// details). Only opportunity records are taken, never a profile. The AI service applies the freshness policy per source.</summary>
    private async Task<JsonArray> RecentVerifiedRecordsAsync(CancellationToken ct)
    {
        var since = Now - CachedRecordsLookback;
        var readings = await db.EligibilityEvaluations.AsNoTracking()
            .Where(e => (e.Execution.State == WorkflowState.Completed || e.Execution.State == WorkflowState.NeedsHumanReview)
                        && e.Execution.CompletedAt >= since && e.Execution.ResultJson != null
                        && e.Cycle.VerificationStatus != VerificationStatus.Rejected)
            .Select(e => new CycleReading(e.CycleId, e.ExecutionId, e.Execution.CompletedAt!.Value, e.Cycle.Opportunity.Slug, e.Cycle.CycleLabel))
            .ToListAsync(ct);

        var chosen = LatestReadingPerCycle(readings, MaxCachedRecords);
        var executionIds = chosen.Select(r => r.ExecutionId).Distinct().ToList();
        var reports = await db.AgentExecutions.AsNoTracking()
            .Where(r => executionIds.Contains(r.Id))
            .Select(r => new { r.Id, r.ResultJson })
            .ToDictionaryAsync(r => r.Id, r => r.ResultJson, ct);

        var records = new JsonArray();
        foreach (var group in chosen.GroupBy(r => r.ExecutionId))
        {
            var wanted = group.Select(r => (r.Slug, r.CycleLabel)).ToHashSet();
            if (reports.GetValueOrDefault(group.Key) is not { } json || JsonNode.Parse(json)?["results"] is not JsonArray results)
            {
                continue;
            }

            foreach (var record in results.Select(r => r?["record"]).OfType<JsonObject>())
            {
                var key = (record["slug"]?.GetValue<string>() ?? "", record["cycle"]?["cycleLabel"]?.GetValue<string>() ?? "");
                if (wanted.Remove(key)) // once per cycle, even if a report lists it twice
                {
                    records.Add(record.DeepClone());
                }
            }
        }

        return records;
    }

    /// <summary>Newest reading of each cycle, newest cycles first, at most <paramref name="limit"/>.</summary>
    internal static List<CycleReading> LatestReadingPerCycle(IEnumerable<CycleReading> readings, int limit) =>
        readings.GroupBy(r => r.CycleId)
            .Select(g => g.OrderByDescending(r => r.CompletedAt).ThenByDescending(r => r.ExecutionId).First())
            .OrderByDescending(r => r.CompletedAt).ThenBy(r => r.CycleId)
            .Take(limit)
            .ToList();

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
