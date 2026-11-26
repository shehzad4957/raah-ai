using System.ComponentModel.DataAnnotations;
using System.Text.Json;

namespace Raah.Contracts.DTOs.Runs;

public sealed class StartRunRequest
{
    /// <summary>Optional natural-language description, e.g. "I am from Ghanche … find scholarships". Contact details are redacted.</summary>
    [StringLength(2000)]
    public string? RequestText { get; set; }

    /// <summary>Must be true: the student agrees that the profile and request are sent to Google's Gemini models (via Google Cloud Vertex AI) for this run.</summary>
    [Range(typeof(bool), "true", "true", ErrorMessage = "Consent to AI processing is required to start a run.")]
    public bool AiProcessingConsent { get; set; }
}

public sealed record StartRunResponse(Guid RunId, string State);

public sealed record RunStepDto(
    int Sequence,
    string State,
    string Agent,
    string? Tool,
    string? InputSummary,
    string? OutputSummary,
    string Status,
    DateTime StartedAt,
    int? DurationMs,
    IReadOnlyList<string> SourceUrls,
    string? Error);

public sealed record RunStatusDto(
    Guid RunId,
    string State,
    bool IsTerminal,
    DateTime CreatedAt,
    DateTime? CompletedAt,
    string? Error,
    IReadOnlyList<RunStepDto> Steps,
    /// <summary>The final report (results, evaluations, plans, notes) once the run is terminal; otherwise null.</summary>
    JsonElement? Report);

public sealed record RunSummaryDto(Guid RunId, string State, DateTime CreatedAt, DateTime? CompletedAt, string? RequestText);
