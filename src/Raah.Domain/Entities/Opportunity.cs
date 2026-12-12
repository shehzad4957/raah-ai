using Raah.Domain.Common;
using Raah.Domain.Enums;

namespace Raah.Domain.Entities;

/// <summary>Stable identity of a scholarship or admission programme, independent of any single intake.</summary>
public class Opportunity : Entity, IAuditable
{
    public string Slug { get; set; } = string.Empty;
    public string Name { get; set; } = string.Empty;
    public string Sponsor { get; set; } = string.Empty;

    /// <summary>Null when the official source does not state it (never guessed).</summary>
    public OpportunityType? OpportunityType { get; set; }

    public string Country { get; set; } = "Pakistan";
    public DateTime CreatedAt { get; set; }
    public DateTime UpdatedAt { get; set; }

    public ICollection<OpportunityCycle> Cycles { get; set; } = [];
}

/// <summary>One intake/cycle of an opportunity (e.g. "2026"). Cycles are never overwritten; a new intake is a new row.</summary>
public class OpportunityCycle : Entity, IAuditable
{
    public Guid OpportunityId { get; set; }
    public string CycleLabel { get; set; } = string.Empty;
    public EducationLevel? TargetLevel { get; set; }

    /// <summary>Null = unknown. Never inferred.</summary>
    public DateOnly? OpensOn { get; set; }

    /// <summary>Null = unknown. Never inferred.</summary>
    public DateOnly? ClosesOn { get; set; }

    public string? ApplicationUrl { get; set; }
    public string? Procedure { get; set; }

    /// <summary>JSON array of required document names, each with an evidence reference.</summary>
    public string RequiredDocumentsJson { get; set; } = "[]";

    public VerificationStatus VerificationStatus { get; set; } = VerificationStatus.Discovered;
    public DateTime? LastCheckedAt { get; set; }
    public DataOrigin DataOrigin { get; set; } = DataOrigin.Live;
    public DateTime CreatedAt { get; set; }
    public DateTime UpdatedAt { get; set; }
    public byte[] RowVersion { get; set; } = [];

    public Opportunity Opportunity { get; set; } = null!;
    public ICollection<CycleSource> Sources { get; set; } = [];
    public ICollection<EligibilityRequirement> Requirements { get; set; } = [];
    public ICollection<ExtractedEvidence> Evidence { get; set; } = [];
    public ICollection<VerificationResult> VerificationResults { get; set; } = [];
    public ICollection<CycleRevision> Revisions { get; set; } = [];

    public bool IsExpired(DateOnly today) => ClosesOn is { } closes && closes < today;
}

/// <summary>An official web page or document retrieved during discovery.</summary>
public class OpportunitySource : Entity
{
    public string Url { get; set; } = string.Empty;

    /// <summary>Hex SHA-256 of the canonical URL; unique, used for duplicate detection.</summary>
    public string UrlHash { get; set; } = string.Empty;

    public string Domain { get; set; } = string.Empty;
    public string? Title { get; set; }
    public string? ContentType { get; set; }

    /// <summary>Hex SHA-256 of the retrieved content; detects identical documents at different URLs and content changes.</summary>
    public string? ContentHash { get; set; }

    public DateOnly? PublishedOn { get; set; }
    public DateTime RetrievedAt { get; set; }
    public DateTime LastCheckedAt { get; set; }
    public bool Reachable { get; set; }
    public string? FailureReason { get; set; }
}

public class CycleSource
{
    public Guid CycleId { get; set; }
    public Guid SourceId { get; set; }

    public OpportunityCycle Cycle { get; set; } = null!;
    public OpportunitySource Source { get; set; } = null!;
}

/// <summary>A passage from an official source that supports an extracted field or requirement.</summary>
public class ExtractedEvidence : Entity
{
    public Guid CycleId { get; set; }
    public Guid SourceId { get; set; }
    public string FieldName { get; set; } = string.Empty;
    public string Passage { get; set; } = string.Empty;

    /// <summary>Page number or section heading where the passage was found.</summary>
    public string? Locator { get; set; }

    public decimal? Confidence { get; set; }
    public DateTime CreatedAt { get; set; }

    /// <summary>When the passage was matched verbatim against its source. Set only when every check of the cycle passed
    /// (status Verified); null = not confirmed, or recorded before 2026-12-12.</summary>
    public DateTime? VerifiedAt { get; set; }

    /// <summary>Extraction prompt that produced the passage, e.g. "extraction.v3". Null for rows recorded before 2026-12-12.</summary>
    public string? PromptVersion { get; set; }

    public OpportunityCycle Cycle { get; set; } = null!;
    public OpportunitySource Source { get; set; } = null!;
}

/// <summary>Node of an AND/OR requirement tree. Condition nodes carry a typed comparison; And/Or nodes group children.</summary>
public class EligibilityRequirement : Entity
{
    public Guid CycleId { get; set; }
    public Guid? ParentId { get; set; }
    public RequirementNodeType NodeType { get; set; }
    public ConditionType? ConditionType { get; set; }
    public ConditionOperator? Operator { get; set; }

    /// <summary>Typed JSON value including unit, e.g. {"value":60,"unit":"percent"}. Interpreted only by the eligibility engine.</summary>
    public string? ValueJson { get; set; }

    public string Description { get; set; } = string.Empty;
    public bool IsMandatory { get; set; } = true;
    public Guid? EvidenceId { get; set; }
    public int SortOrder { get; set; }

    public OpportunityCycle Cycle { get; set; } = null!;
    public EligibilityRequirement? Parent { get; set; }
    public ICollection<EligibilityRequirement> Children { get; set; } = [];
    public ExtractedEvidence? Evidence { get; set; }
}

/// <summary>Backend-only (not shared with the AI service). Review of a revision is a later, controlled step.</summary>
public enum CycleRevisionStatus { PendingReview, Accepted, Rejected }

/// <summary>A later reading of an existing cycle whose facts (dates, link, documents, requirements) differ from the stored ones.
/// The stored cycle is never overwritten; the difference is kept here for review. One row per distinct version: seeing the
/// same version again only updates <see cref="LastSeenAt"/> and <see cref="TimesSeen"/>.</summary>
public class CycleRevision : Entity
{
    public Guid CycleId { get; set; }

    /// <summary>Run that first saw this version. A provenance pointer, deliberately not a foreign key: runs are deleted with their
    /// owner's account, knowledge is not.</summary>
    public Guid? FirstSeenInExecutionId { get; set; }

    /// <summary>Hex SHA-256 of the canonical facts; unique per cycle.</summary>
    public string FactsFingerprint { get; set; } = string.Empty;

    /// <summary>The cycle as read (AI service JSON), for review.</summary>
    public string FactsJson { get; set; } = "{}";

    /// <summary>JSON array of readable differences from the stored cycle, e.g. "closing date: not stated -> 2027-01-31".</summary>
    public string ChangesJson { get; set; } = "[]";

    /// <summary>True when a source page's content fingerprint differs from the one stored before this reading.</summary>
    public bool SourceContentChanged { get; set; }

    public string? PromptVersion { get; set; }
    public CycleRevisionStatus Status { get; set; } = CycleRevisionStatus.PendingReview;
    public DateTime FirstSeenAt { get; set; }
    public DateTime LastSeenAt { get; set; }
    public int TimesSeen { get; set; } = 1;

    public OpportunityCycle Cycle { get; set; } = null!;
}

public class VerificationResult : Entity
{
    public Guid CycleId { get; set; }
    public VerificationStatus Status { get; set; }

    /// <summary>JSON array of individual deterministic check outcomes.</summary>
    public string ChecksJson { get; set; } = "[]";

    public string ConflictsJson { get; set; } = "[]";
    public DateTime CheckedAt { get; set; }

    public OpportunityCycle Cycle { get; set; } = null!;
}
