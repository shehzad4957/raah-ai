namespace Raah.Domain.Enums;

// String values are persisted and shared with the Python AI service schemas; renaming a member is a breaking change.

public enum OpportunityType { Scholarship, Admission, Fellowship, Grant, Training, Internship }

public enum EducationLevel { Matric, Intermediate, Diploma, Bachelors, Masters, MPhil, PhD }

public enum VerificationStatus { Discovered, Extracted, NeedsReview, Verified, Rejected, Expired, RecheckRequired }

/// <summary>Live = retrieved from an official source during a run. DemoFixture = curated demo data, always labelled in the UI.</summary>
public enum DataOrigin { Live, DemoFixture }

public enum RequirementNodeType { And, Or, Condition }

public enum ConditionType
{
    MinPercentage,
    MinMarks,
    EducationLevel,
    Nationality,
    Domicile,
    Region,
    MinAge,
    MaxAge,
    MaxHouseholdIncome,
    DegreeProgram,
    University,
    Other
}

public enum ConditionOperator { Gte, Lte, Eq, In, NotIn }

public enum WorkflowState
{
    RequestReceived,
    ProfileValidation,
    NeedsInfo,
    DiscoveryRunning,
    ExtractionRunning,
    VerificationRunning,
    EligibilityRunning,
    PlanningRunning,
    Completed,
    NeedsHumanReview,
    Failed
}

public enum AgentName { Orchestrator, Discovery, Extraction, Verification, Eligibility, Planning }

public enum StepStatus { Started, Succeeded, Failed, Skipped }

public enum EligibilityClassification { Eligible, PotentiallyEligible, NotEligible, Unverified }

public enum TaskOrigin { Official, Suggested }

public enum ApplicationTaskStatus { NotStarted, InProgress, Done }
