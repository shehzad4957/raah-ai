using Raah.Domain.Common;
using Raah.Domain.Enums;

namespace Raah.Domain.Entities;

/// <summary>One navigator run requested by a student.</summary>
public class AgentExecution : Entity
{
    public Guid UserId { get; set; }
    public Guid? StudentProfileId { get; set; }
    public WorkflowState State { get; set; } = WorkflowState.RequestReceived;

    /// <summary>The student's request with obvious contact details redacted.</summary>
    public string? RequestText { get; set; }

    /// <summary>Profile values actually used by the run, so results stay explainable after the profile changes.</summary>
    public string ProfileSnapshotJson { get; set; } = "{}";

    public string? Error { get; set; }

    /// <summary>The AI service's final report (JSON) for display; normalized rows are stored alongside it.</summary>
    public string? ResultJson { get; set; }

    public DateTime CreatedAt { get; set; }
    public DateTime? StartedAt { get; set; }
    public DateTime? CompletedAt { get; set; }

    /// <summary>Set while a worker owns the run; an expired lease marks an abandoned run.</summary>
    public DateTime? LeaseExpiresAt { get; set; }

    public ICollection<AgentExecutionStep> Steps { get; set; } = [];
    public ICollection<EligibilityEvaluation> Evaluations { get; set; } = [];

    public static readonly IReadOnlySet<WorkflowState> TerminalStates =
        new HashSet<WorkflowState> { WorkflowState.Completed, WorkflowState.NeedsHumanReview, WorkflowState.Failed, WorkflowState.NeedsInfo };

    public bool IsTerminal => TerminalStates.Contains(State);
}

/// <summary>A real execution event reported by the orchestrator. Shown in the Agent Execution screen.</summary>
public class AgentExecutionStep : Entity
{
    public Guid ExecutionId { get; set; }
    public int Sequence { get; set; }
    public WorkflowState State { get; set; }
    public AgentName Agent { get; set; }
    public string? Tool { get; set; }
    public string? InputSummary { get; set; }
    public string? OutputSummary { get; set; }
    public StepStatus Status { get; set; }
    public DateTime StartedAt { get; set; }
    public int? DurationMs { get; set; }
    public string SourceUrlsJson { get; set; } = "[]";
    public string? Error { get; set; }

    public AgentExecution Execution { get; set; } = null!;
}

public class EligibilityEvaluation : Entity
{
    public Guid ExecutionId { get; set; }
    public Guid CycleId { get; set; }
    public EligibilityClassification Classification { get; set; }
    public string MatchedJson { get; set; } = "[]";
    public string FailedJson { get; set; } = "[]";
    public string MissingJson { get; set; } = "[]";
    public string Explanation { get; set; } = string.Empty;
    public string EvidenceRefsJson { get; set; } = "[]";
    public string EngineVersion { get; set; } = string.Empty;
    public DateTime EvaluatedAt { get; set; }

    public AgentExecution Execution { get; set; } = null!;
    public OpportunityCycle Cycle { get; set; } = null!;
    public ApplicationPlan? Plan { get; set; }
}

/// <summary>Guidance for one opportunity. Official items come from the source; suggested items are AI advice and labelled as such.</summary>
public class ApplicationPlan : Entity
{
    public Guid EvaluationId { get; set; }
    public string Summary { get; set; } = string.Empty;

    /// <summary>"template" (deterministic) or "ai" (Gemini wording that passed validation).</summary>
    public string SummarySource { get; set; } = "template";

    public DateTime CreatedAt { get; set; }

    public EligibilityEvaluation Evaluation { get; set; } = null!;
    public ICollection<ApplicationTask> Tasks { get; set; } = [];
}

public class ApplicationTask : Entity
{
    public Guid PlanId { get; set; }
    public string Title { get; set; } = string.Empty;
    public string? Detail { get; set; }
    public DateOnly? DueOn { get; set; }
    public TaskOrigin Origin { get; set; }
    public ApplicationTaskStatus Status { get; set; } = ApplicationTaskStatus.NotStarted;
    public Guid? EvidenceId { get; set; }
    public int SortOrder { get; set; }
    public DateTime? CompletedAt { get; set; }

    public ApplicationPlan Plan { get; set; } = null!;
    public ExtractedEvidence? Evidence { get; set; }
}

public class AuditLog
{
    public long Id { get; set; }
    public Guid? UserId { get; set; }
    public string Action { get; set; } = string.Empty;
    public string EntityType { get; set; } = string.Empty;
    public string? EntityId { get; set; }
    public string? Details { get; set; }
    public DateTime CreatedAt { get; set; }
}
