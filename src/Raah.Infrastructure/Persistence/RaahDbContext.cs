using Microsoft.EntityFrameworkCore;
using Raah.Domain.Entities;

namespace Raah.Infrastructure.Persistence;

public class RaahDbContext(DbContextOptions<RaahDbContext> options) : DbContext(options)
{
    public DbSet<User> Users => Set<User>();
    public DbSet<Role> Roles => Set<Role>();
    public DbSet<Permission> Permissions => Set<Permission>();
    public DbSet<UserRole> UserRoles => Set<UserRole>();
    public DbSet<RolePermission> RolePermissions => Set<RolePermission>();
    public DbSet<RefreshToken> RefreshTokens => Set<RefreshToken>();
    public DbSet<StudentProfile> StudentProfiles => Set<StudentProfile>();
    public DbSet<AcademicRecord> AcademicRecords => Set<AcademicRecord>();
    public DbSet<Opportunity> Opportunities => Set<Opportunity>();
    public DbSet<OpportunityCycle> OpportunityCycles => Set<OpportunityCycle>();
    public DbSet<OpportunitySource> OpportunitySources => Set<OpportunitySource>();
    public DbSet<CycleSource> CycleSources => Set<CycleSource>();
    public DbSet<ExtractedEvidence> ExtractedEvidence => Set<ExtractedEvidence>();
    public DbSet<EligibilityRequirement> EligibilityRequirements => Set<EligibilityRequirement>();
    public DbSet<VerificationResult> VerificationResults => Set<VerificationResult>();
    public DbSet<CycleRevision> CycleRevisions => Set<CycleRevision>();
    public DbSet<AgentExecution> AgentExecutions => Set<AgentExecution>();
    public DbSet<AgentExecutionStep> AgentExecutionSteps => Set<AgentExecutionStep>();
    public DbSet<EligibilityEvaluation> EligibilityEvaluations => Set<EligibilityEvaluation>();
    public DbSet<ApplicationPlan> ApplicationPlans => Set<ApplicationPlan>();
    public DbSet<ApplicationTask> ApplicationTasks => Set<ApplicationTask>();
    public DbSet<AuditLog> AuditLogs => Set<AuditLog>();

    protected override void ConfigureConventions(ModelConfigurationBuilder configurationBuilder)
    {
        // Enums as readable strings: stable if members are reordered, legible in SQL, identical to the Python schema values.
        configurationBuilder.Properties<Enum>().HaveConversion<string>().HaveMaxLength(40);
        configurationBuilder.Properties<string>().HaveMaxLength(500);
    }

    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        // Every relationship declares OnDelete explicitly in its configuration: Cascade only for owned child rows,
        // Restrict elsewhere (SQL Server rejects multiple cascade paths, and user data must not disappear implicitly).
        modelBuilder.ApplyConfigurationsFromAssembly(typeof(RaahDbContext).Assembly);
    }
}
