using System.Text.Json;

namespace Raah.Client.ViewModels;

// Read-only view of the AI service's final report (camelCase JSON), as returned in RunStatusDto.Report.
// Enum values stay strings here; Display maps them to labels.

public sealed record ReportVm(string State, List<ResultVm>? Results, List<string>? MissingProfileFields, bool ResearchPerformed, List<string>? Notes)
{
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

    public static ReportVm? From(JsonElement? report) =>
        report is { ValueKind: JsonValueKind.Object } value ? value.Deserialize<ReportVm>(Json) : null;
}

public sealed record ResultVm(RecordVm Record, EvaluationVm Evaluation, PlanVm? Plan);

public sealed record RecordVm(string Slug, string Name, string Sponsor, string? OpportunityType, CycleVm Cycle, List<SourceVm> Sources);

public sealed record CycleVm(
    string CycleLabel, DateOnly? OpensOn, DateOnly? ClosesOn, string? ApplicationUrl, List<DocumentVm>? RequiredDocuments,
    string DataOrigin, VerificationVm Verification);

public sealed record DocumentVm(string Name, EvidenceVm? Evidence);

public sealed record VerificationVm(string Status, List<CheckVm>? Checks, DateTimeOffset CheckedAt);

public sealed record CheckVm(string Check, bool Passed, string Detail, string? Field);

public sealed record SourceVm(string Url, string? Title, DateTimeOffset RetrievedAt);

public sealed record EvaluationVm(
    string Classification, List<ConditionVm>? Matched, List<ConditionVm>? Failed, List<ConditionVm>? Missing,
    List<string>? MissingProfileFields, string Explanation);

public sealed record ConditionVm(
    string Description, string ConditionType, string Outcome, bool IsMandatory, string? ActualValue, string? ExpectedValue,
    string Explanation, EvidenceVm? Evidence);

public sealed record EvidenceVm(string SourceUrl, string Passage, string? Locator);

public sealed record PlanVm(
    string Summary, string SummarySource, string? OfficialApplicationUrl, string OfficialSourceUrl, DateOnly? Deadline,
    List<TaskVm>? Tasks, string Disclaimer);

public sealed record TaskVm(string Title, string? Detail, DateOnly? DueOn, string Origin, EvidenceVm? Evidence);
