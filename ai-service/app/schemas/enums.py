"""Enumerations shared with the .NET backend.

Values are identical to the member names in src/Raah.Domain/Enums/Enums.cs (persisted as strings in SQL Server).
tests/test_enum_parity.py fails if the two drift apart.
"""

from enum import StrEnum


class OpportunityType(StrEnum):
    SCHOLARSHIP = "Scholarship"
    ADMISSION = "Admission"
    FELLOWSHIP = "Fellowship"
    GRANT = "Grant"
    TRAINING = "Training"
    INTERNSHIP = "Internship"


class EducationLevel(StrEnum):
    MATRIC = "Matric"
    INTERMEDIATE = "Intermediate"
    DIPLOMA = "Diploma"
    BACHELORS = "Bachelors"
    MASTERS = "Masters"
    MPHIL = "MPhil"
    PHD = "PhD"


class VerificationStatus(StrEnum):
    DISCOVERED = "Discovered"
    EXTRACTED = "Extracted"
    NEEDS_REVIEW = "NeedsReview"
    VERIFIED = "Verified"
    REJECTED = "Rejected"
    EXPIRED = "Expired"
    RECHECK_REQUIRED = "RecheckRequired"


class DataOrigin(StrEnum):
    LIVE = "Live"
    DEMO_FIXTURE = "DemoFixture"


class RequirementNodeType(StrEnum):
    AND = "And"
    OR = "Or"
    CONDITION = "Condition"


class ConditionType(StrEnum):
    MIN_PERCENTAGE = "MinPercentage"
    MIN_MARKS = "MinMarks"
    EDUCATION_LEVEL = "EducationLevel"
    NATIONALITY = "Nationality"
    DOMICILE = "Domicile"
    REGION = "Region"
    MIN_AGE = "MinAge"
    MAX_AGE = "MaxAge"
    MAX_HOUSEHOLD_INCOME = "MaxHouseholdIncome"
    DEGREE_PROGRAM = "DegreeProgram"
    UNIVERSITY = "University"
    OTHER = "Other"


class ConditionOperator(StrEnum):
    GTE = "Gte"
    LTE = "Lte"
    EQ = "Eq"
    IN = "In"
    NOT_IN = "NotIn"


class WorkflowState(StrEnum):
    REQUEST_RECEIVED = "RequestReceived"
    PROFILE_VALIDATION = "ProfileValidation"
    NEEDS_INFO = "NeedsInfo"
    DISCOVERY_RUNNING = "DiscoveryRunning"
    EXTRACTION_RUNNING = "ExtractionRunning"
    VERIFICATION_RUNNING = "VerificationRunning"
    ELIGIBILITY_RUNNING = "EligibilityRunning"
    PLANNING_RUNNING = "PlanningRunning"
    COMPLETED = "Completed"
    NEEDS_HUMAN_REVIEW = "NeedsHumanReview"
    FAILED = "Failed"


class AgentName(StrEnum):
    ORCHESTRATOR = "Orchestrator"
    DISCOVERY = "Discovery"
    EXTRACTION = "Extraction"
    VERIFICATION = "Verification"
    ELIGIBILITY = "Eligibility"
    PLANNING = "Planning"


class StepStatus(StrEnum):
    STARTED = "Started"
    SUCCEEDED = "Succeeded"
    FAILED = "Failed"
    SKIPPED = "Skipped"


class EligibilityClassification(StrEnum):
    ELIGIBLE = "Eligible"
    POTENTIALLY_ELIGIBLE = "PotentiallyEligible"
    NOT_ELIGIBLE = "NotEligible"
    UNVERIFIED = "Unverified"


class TaskOrigin(StrEnum):
    OFFICIAL = "Official"
    SUGGESTED = "Suggested"


class ApplicationTaskStatus(StrEnum):
    NOT_STARTED = "NotStarted"
    IN_PROGRESS = "InProgress"
    DONE = "Done"


# Python-only enums (not persisted as .NET enums).


class ConditionOutcome(StrEnum):
    """Result of one leaf condition. Missing = the student's value is unknown; Unverifiable = the requirement has no structured value."""

    MET = "Met"
    FAILED = "Failed"
    MISSING = "Missing"
    UNVERIFIABLE = "Unverifiable"


class VerificationCheckName(StrEnum):
    SOURCE_REACHABLE = "SourceReachable"
    OFFICIAL_DOMAIN = "OfficialDomain"
    EVIDENCE_MATCHED = "EvidenceMatched"
    REQUIRED_FIELDS_EVIDENCED = "RequiredFieldsEvidenced"
    DATES_CONSISTENT = "DatesConsistent"
    NOT_EXPIRED = "NotExpired"
    NO_CONFLICTS = "NoConflicts"
    FRESH = "Fresh"
