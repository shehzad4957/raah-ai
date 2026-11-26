using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata.Builders;
using Raah.Domain.Entities;

namespace Raah.Infrastructure.Persistence.Configurations;

internal sealed class AgentExecutionConfiguration : IEntityTypeConfiguration<AgentExecution>
{
    public void Configure(EntityTypeBuilder<AgentExecution> b)
    {
        b.ToTable("AgentExecutions");
        b.Property(x => x.RequestText).HasMaxLength(2000);
        b.Property(x => x.ProfileSnapshotJson).HasMaxLength(4000).IsRequired();
        b.Property(x => x.Error).HasMaxLength(2000);
        b.Property(x => x.ResultJson).HasMaxLength(-1);
        b.HasIndex(x => new { x.UserId, x.CreatedAt }).IsDescending(false, true);
        b.HasIndex(x => new { x.State, x.CompletedAt });
        b.HasIndex(x => new { x.State, x.LeaseExpiresAt });
        b.HasOne<User>().WithMany().HasForeignKey(x => x.UserId).OnDelete(DeleteBehavior.Cascade);
        b.HasOne<StudentProfile>().WithMany().HasForeignKey(x => x.StudentProfileId).OnDelete(DeleteBehavior.Restrict);
    }
}

internal sealed class AgentExecutionStepConfiguration : IEntityTypeConfiguration<AgentExecutionStep>
{
    public void Configure(EntityTypeBuilder<AgentExecutionStep> b)
    {
        b.ToTable("AgentExecutionSteps");
        b.Property(x => x.Tool).HasMaxLength(100);
        b.Property(x => x.InputSummary).HasMaxLength(1000);
        b.Property(x => x.OutputSummary).HasMaxLength(2000);
        b.Property(x => x.SourceUrlsJson).HasMaxLength(-1).IsRequired();
        b.Property(x => x.Error).HasMaxLength(1000);
        b.HasIndex(x => new { x.ExecutionId, x.Sequence }).IsUnique();
        b.HasOne(x => x.Execution).WithMany(e => e.Steps).HasForeignKey(x => x.ExecutionId).OnDelete(DeleteBehavior.Cascade);
    }
}

internal sealed class EligibilityEvaluationConfiguration : IEntityTypeConfiguration<EligibilityEvaluation>
{
    public void Configure(EntityTypeBuilder<EligibilityEvaluation> b)
    {
        b.ToTable("EligibilityEvaluations");
        b.Property(x => x.MatchedJson).HasMaxLength(-1).IsRequired();
        b.Property(x => x.FailedJson).HasMaxLength(-1).IsRequired();
        b.Property(x => x.MissingJson).HasMaxLength(-1).IsRequired();
        b.Property(x => x.Explanation).HasMaxLength(4000).IsRequired();
        b.Property(x => x.EvidenceRefsJson).HasMaxLength(-1).IsRequired();
        b.Property(x => x.EngineVersion).HasMaxLength(20).IsRequired();
        b.HasIndex(x => new { x.ExecutionId, x.CycleId }).IsUnique();
        b.HasOne(x => x.Execution).WithMany(e => e.Evaluations).HasForeignKey(x => x.ExecutionId).OnDelete(DeleteBehavior.Cascade);
        b.HasOne(x => x.Cycle).WithMany().HasForeignKey(x => x.CycleId).OnDelete(DeleteBehavior.Restrict);
    }
}

internal sealed class ApplicationPlanConfiguration : IEntityTypeConfiguration<ApplicationPlan>
{
    public void Configure(EntityTypeBuilder<ApplicationPlan> b)
    {
        b.ToTable("ApplicationPlans");
        b.Property(x => x.Summary).HasMaxLength(4000).IsRequired();
        b.Property(x => x.SummarySource).HasMaxLength(20).IsRequired().HasDefaultValue("template");
        b.HasIndex(x => x.EvaluationId).IsUnique();
        b.HasOne(x => x.Evaluation).WithOne(e => e.Plan).HasForeignKey<ApplicationPlan>(x => x.EvaluationId).OnDelete(DeleteBehavior.Cascade);
    }
}

internal sealed class ApplicationTaskConfiguration : IEntityTypeConfiguration<ApplicationTask>
{
    public void Configure(EntityTypeBuilder<ApplicationTask> b)
    {
        b.ToTable("ApplicationTasks");
        b.Property(x => x.Title).HasMaxLength(300).IsRequired();
        b.Property(x => x.Detail).HasMaxLength(2000);
        b.HasIndex(x => new { x.PlanId, x.SortOrder });
        b.HasOne(x => x.Plan).WithMany(p => p.Tasks).HasForeignKey(x => x.PlanId).OnDelete(DeleteBehavior.Cascade);
        b.HasOne(x => x.Evidence).WithMany().HasForeignKey(x => x.EvidenceId).OnDelete(DeleteBehavior.Restrict);
    }
}

internal sealed class AuditLogConfiguration : IEntityTypeConfiguration<AuditLog>
{
    public void Configure(EntityTypeBuilder<AuditLog> b)
    {
        b.ToTable("AuditLogs");
        b.Property(x => x.Action).HasMaxLength(100).IsRequired();
        b.Property(x => x.EntityType).HasMaxLength(100).IsRequired();
        b.Property(x => x.EntityId).HasMaxLength(100);
        b.Property(x => x.Details).HasMaxLength(4000);
        b.HasIndex(x => new { x.EntityType, x.EntityId });
        b.HasIndex(x => x.CreatedAt);
    }
}
