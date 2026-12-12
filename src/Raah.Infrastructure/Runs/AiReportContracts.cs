using System.Text.Json;
using System.Text.Json.Serialization;
using Raah.Domain.Enums;

namespace Raah.Infrastructure.Runs;

// Mirrors the AI service's camelCase wire contracts (ai-service/app/schemas). Enum strings are shared with Raah.Domain.Enums
// (guarded by ai-service/tests/test_enum_parity.py), so an unknown value fails the run loudly instead of being stored wrongly.

internal static class AiJson
{
    public static readonly JsonSerializerOptions Options = new(JsonSerializerDefaults.Web)
    {
        Converters = { new JsonStringEnumConverter() },
    };
}

internal sealed record AiStepEvent(
    int Sequence, WorkflowState State, AgentName Agent, string? Tool, string? InputSummary, string? OutputSummary, StepStatus Status,
    DateTimeOffset StartedAt, int? DurationMs, List<string>? SourceUrls, string? Error);

internal sealed record AiEvidence(string SourceUrl, string Passage, string? Locator, decimal? Confidence);

internal sealed record AiRequiredDocument(string Name, AiEvidence? Evidence);

internal sealed record AiVerification(VerificationStatus Status, JsonElement Checks, JsonElement Conflicts, DateTimeOffset CheckedAt);

internal sealed record AiCycle(
    string CycleLabel, EducationLevel? TargetLevel, DateOnly? OpensOn, DateOnly? ClosesOn, string? ApplicationUrl, List<string>? Procedure,
    List<AiRequiredDocument>? RequiredDocuments, JsonElement? Requirements, DataOrigin DataOrigin, AiVerification Verification,
    string? ExtractionPromptVersion = null);

internal sealed record AiSource(
    string Url, string UrlHash, string Domain, string? Title, string? ContentType, string? ContentHash, DateOnly? PublishedOn,
    DateTimeOffset RetrievedAt, bool Reachable, string? FailureReason);

internal sealed record AiRecord(
    string Slug, string Name, string Sponsor, OpportunityType? OpportunityType, string Country, AiCycle Cycle, List<AiSource> Sources);

internal sealed record AiEvaluation(
    string OpportunitySlug, string CycleLabel, EligibilityClassification Classification, JsonElement Matched, JsonElement Failed,
    JsonElement Missing, List<string>? MissingProfileFields, string Explanation, string EngineVersion);

internal sealed record AiTask(string Title, string? Detail, DateOnly? DueOn, TaskOrigin Origin, AiEvidence? Evidence);

internal sealed record AiPlan(string Summary, string SummarySource, string? OfficialApplicationUrl, DateOnly? Deadline, List<AiTask>? Tasks);

internal sealed record AiResult(AiRecord Record, AiEvaluation Evaluation, AiPlan? Plan);

internal sealed record AiReport(string RunId, WorkflowState State, List<AiResult>? Results, List<string>? MissingProfileFields, List<string>? Notes);
