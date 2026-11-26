using Microsoft.EntityFrameworkCore;
using Raah.Application.Profiles;
using Raah.Application.Runs;
using Raah.Domain.Entities;

namespace Raah.Infrastructure.Persistence.Repositories;

internal sealed class ProfileRepository(RaahDbContext db) : IProfileRepository
{
    public Task<StudentProfile?> GetByUserIdAsync(Guid userId, CancellationToken cancellationToken) =>
        db.StudentProfiles.Include(p => p.AcademicRecords).SingleOrDefaultAsync(p => p.UserId == userId, cancellationToken);

    public void Add(StudentProfile profile) => db.StudentProfiles.Add(profile);

    public void RemoveAcademicRecords(IEnumerable<AcademicRecord> records) => db.AcademicRecords.RemoveRange(records);
}

internal sealed class ExecutionRepository(RaahDbContext db) : IExecutionRepository
{
    public void Add(AgentExecution execution) => db.AgentExecutions.Add(execution);

    public async Task<AgentExecution?> GetOwnedWithStepsAsync(Guid userId, Guid runId, int afterSequence, CancellationToken cancellationToken)
    {
        var run = await db.AgentExecutions.AsNoTracking().SingleOrDefaultAsync(r => r.Id == runId && r.UserId == userId, cancellationToken);
        if (run is null)
        {
            return null;
        }

        run.Steps = await db.AgentExecutionSteps.AsNoTracking()
            .Where(s => s.ExecutionId == runId && s.Sequence > afterSequence)
            .OrderBy(s => s.Sequence)
            .ToListAsync(cancellationToken);
        return run;
    }

    public async Task<(IReadOnlyList<AgentExecution> Items, int Total)> ListOwnedAsync(
        Guid userId, int pageNumber, int pageSize, CancellationToken cancellationToken)
    {
        var query = db.AgentExecutions.AsNoTracking().Where(r => r.UserId == userId);
        var total = await query.CountAsync(cancellationToken);
        var items = await query.OrderByDescending(r => r.CreatedAt).Skip((pageNumber - 1) * pageSize).Take(pageSize)
            .Select(r => new AgentExecution { Id = r.Id, State = r.State, CreatedAt = r.CreatedAt, CompletedAt = r.CompletedAt, RequestText = r.RequestText })
            .ToListAsync(cancellationToken);
        return (items, total);
    }
}
