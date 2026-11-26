using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;
using Raah.Domain.Entities;
using Raah.Domain.Enums;
using Raah.Infrastructure.Persistence;

namespace Raah.Infrastructure.Runs;

/// <summary>Processes queued runs one at a time. At startup, runs left unfinished by a previous process are marked Failed:
/// the in-memory queue does not survive restarts, and re-running them silently would repeat paid model calls.</summary>
internal sealed class RunWorker(ChannelRunQueue queue, IServiceScopeFactory scopes, TimeProvider timeProvider, ILogger<RunWorker> logger)
    : BackgroundService
{
    private readonly DateTime _startedAt = timeProvider.GetUtcNow().UtcDateTime;

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        try
        {
            await RecoverAbandonedRunsAsync(stoppingToken);
        }
        catch (Exception ex) when (ex is not OperationCanceledException)
        {
            // An unhandled exception in a BackgroundService stops the whole API host; recovery is not worth that.
            logger.LogError(ex, "Could not recover abandoned runs at startup (is the database migrated?)");
        }

        await foreach (var runId in queue.ReadAllAsync(stoppingToken))
        {
            try
            {
                await using var scope = scopes.CreateAsyncScope();
                await scope.ServiceProvider.GetRequiredService<RunProcessor>().ProcessAsync(runId, stoppingToken);
            }
            catch (OperationCanceledException) when (stoppingToken.IsCancellationRequested)
            {
                return;
            }
            catch (Exception ex)
            {
                // Never let one run stop the worker, and never leave a run looking "in progress" forever.
                logger.LogError(ex, "Unexpected failure while processing run {RunId}", runId);
                await MarkFailedAsync(runId);
            }
        }
    }

    private async Task MarkFailedAsync(Guid runId)
    {
        try
        {
            await using var scope = scopes.CreateAsyncScope();
            var db = scope.ServiceProvider.GetRequiredService<RaahDbContext>();
            var run = await db.AgentExecutions.SingleOrDefaultAsync(r => r.Id == runId);
            if (run is { IsTerminal: false })
            {
                run.State = WorkflowState.Failed;
                run.Error = "The run failed unexpectedly. Please try again.";
                run.CompletedAt = timeProvider.GetUtcNow().UtcDateTime;
                await db.SaveChangesAsync();
            }
        }
        catch (Exception ex)
        {
            logger.LogError(ex, "Could not mark run {RunId} as failed", runId);
        }
    }

    internal async Task RecoverAbandonedRunsAsync(CancellationToken ct)
    {
        await using var scope = scopes.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<RaahDbContext>();
        var terminal = AgentExecution.TerminalStates.ToList();
        // Only runs from before this process started: a run accepted during startup is still in the queue.
        var abandoned = await db.AgentExecutions.Where(r => !terminal.Contains(r.State) && r.CreatedAt < _startedAt).ToListAsync(ct);
        foreach (var run in abandoned)
        {
            run.State = WorkflowState.Failed;
            run.Error = "The run was interrupted by a server restart. Please start a new run.";
            run.CompletedAt = timeProvider.GetUtcNow().UtcDateTime;
        }

        if (abandoned.Count > 0)
        {
            await db.SaveChangesAsync(ct);
            logger.LogWarning("Marked {Count} abandoned run(s) as failed", abandoned.Count);
        }
    }
}
