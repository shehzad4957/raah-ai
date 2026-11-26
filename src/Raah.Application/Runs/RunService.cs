using System.Text.Json;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;
using Raah.Application.Auth;
using Raah.Application.Common;
using Raah.Application.Profiles;
using Raah.Contracts.DTOs.Common;
using Raah.Contracts.DTOs.Runs;
using Raah.Domain.Entities;
using Raah.Domain.Enums;

namespace Raah.Application.Runs;

public interface IExecutionRepository
{
    void Add(AgentExecution execution);

    /// <summary>The caller's run with steps after <paramref name="afterSequence"/>; null if it does not exist or is not theirs.</summary>
    Task<AgentExecution?> GetOwnedWithStepsAsync(Guid userId, Guid runId, int afterSequence, CancellationToken cancellationToken);

    Task<(IReadOnlyList<AgentExecution> Items, int Total)> ListOwnedAsync(Guid userId, int pageNumber, int pageSize, CancellationToken cancellationToken);
}

/// <summary>Hands accepted runs to the background worker.</summary>
public interface IRunQueue
{
    ValueTask EnqueueAsync(Guid runId, CancellationToken cancellationToken);
}

public interface IRunService
{
    Task<StartRunResponse> StartAsync(Guid userId, StartRunRequest request, CancellationToken cancellationToken);

    Task<RunStatusDto> GetAsync(Guid userId, Guid runId, int afterSequence, CancellationToken cancellationToken);

    Task<PagedResponse<RunSummaryDto>> ListAsync(Guid userId, PagedRequest paging, CancellationToken cancellationToken);
}

internal sealed partial class RunService(
    IExecutionRepository executions,
    IProfileRepository profiles,
    IUnitOfWork unitOfWork,
    IRunQueue queue,
    TimeProvider timeProvider) : IRunService
{
    private static readonly JsonSerializerOptions SnapshotJson = new(JsonSerializerDefaults.Web)
    {
        Converters = { new JsonStringEnumConverter() },
        DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull,
    };

    public async Task<StartRunResponse> StartAsync(Guid userId, StartRunRequest request, CancellationToken cancellationToken)
    {
        RequestValidator.Validate(request);
        var profile = await profiles.GetByUserIdAsync(userId, cancellationToken);
        var text = string.IsNullOrWhiteSpace(request.RequestText) ? null : Redact(request.RequestText.Trim());
        if (profile is null && text is null)
        {
            throw new BusinessRuleException("Save your academic profile or describe your background before starting a run.");
        }

        var now = timeProvider.GetUtcNow().UtcDateTime;
        if (profile is not null)
        {
            profile.AiProcessingConsentAt = now;
        }

        var execution = new AgentExecution
        {
            Id = Guid.NewGuid(),
            UserId = userId,
            StudentProfileId = profile?.Id,
            State = WorkflowState.RequestReceived,
            RequestText = text,
            ProfileSnapshotJson = profile is null ? "null" : JsonSerializer.Serialize(AiProfile.From(profile), SnapshotJson),
            CreatedAt = now,
        };
        executions.Add(execution);
        await unitOfWork.SaveChangesAsync(cancellationToken);
        await queue.EnqueueAsync(execution.Id, cancellationToken);
        return new StartRunResponse(execution.Id, execution.State.ToString());
    }

    public async Task<RunStatusDto> GetAsync(Guid userId, Guid runId, int afterSequence, CancellationToken cancellationToken)
    {
        var run = await executions.GetOwnedWithStepsAsync(userId, runId, Math.Max(0, afterSequence), cancellationToken)
                  ?? throw new NotFoundException("Run not found.");
        JsonElement? report = run.IsTerminal && run.ResultJson is not null ? JsonDocument.Parse(run.ResultJson).RootElement.Clone() : null;
        var steps = run.Steps.OrderBy(s => s.Sequence).Select(s => new RunStepDto(
            s.Sequence, s.State.ToString(), s.Agent.ToString(), s.Tool, s.InputSummary, s.OutputSummary, s.Status.ToString(), s.StartedAt,
            s.DurationMs, JsonSerializer.Deserialize<List<string>>(s.SourceUrlsJson) ?? [], s.Error)).ToList();
        return new RunStatusDto(run.Id, run.State.ToString(), run.IsTerminal, run.CreatedAt, run.CompletedAt, run.Error, steps, report);
    }

    public async Task<PagedResponse<RunSummaryDto>> ListAsync(Guid userId, PagedRequest paging, CancellationToken cancellationToken)
    {
        var (page, size) = paging.Normalize();
        var (items, total) = await executions.ListOwnedAsync(userId, page, size, cancellationToken);
        return PagedResponse<RunSummaryDto>.Create(
            items.Select(r => new RunSummaryDto(r.Id, r.State.ToString(), r.CreatedAt, r.CompletedAt, r.RequestText)).ToList(),
            page, size, total);
    }

    /// <summary>Removes obvious contact details before the text is stored or sent to the AI provider.</summary>
    internal static string Redact(string text) =>
        PhoneRegex().Replace(EmailRegex().Replace(text, "[email removed]"), "[phone removed]");

    [GeneratedRegex(@"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", RegexOptions.IgnoreCase)]
    private static partial Regex EmailRegex();

    // 10+ digits, optionally with +, spaces or dashes (e.g. +92 300 1234567). Marks like 814/1100 are untouched.
    [GeneratedRegex(@"\+?\d(?:[\s-]?\d){9,}")]
    private static partial Regex PhoneRegex();
}

/// <summary>The profile exactly as the AI service schema expects it (camelCase, no names or contact details).</summary>
public sealed record AiProfile(
    string? Region, string? District, string? Domicile, string? Nationality, EducationLevel? EducationLevel, string? DesiredDegree,
    string? TargetInstitution, decimal? HouseholdMonthlyIncomePkr, DateOnly? DateOfBirth, IReadOnlyList<AiAcademicRecord> AcademicRecords)
{
    public static AiProfile From(StudentProfile p) => new(
        p.Region, p.District, p.Domicile, p.Nationality, p.EducationLevel, p.DesiredDegree, p.TargetInstitution,
        p.HouseholdMonthlyIncomePkr, p.DateOfBirth,
        p.AcademicRecords.Select(r => new AiAcademicRecord(r.Level, r.Board, r.PassingYear, r.ObtainedMarks, r.TotalMarks, r.Percentage,
            r.Cgpa, r.CgpaScale)).ToList());
}

public sealed record AiAcademicRecord(
    EducationLevel Level, string? Board, int? PassingYear, int? ObtainedMarks, int? TotalMarks, decimal? Percentage, decimal? Cgpa,
    decimal? CgpaScale);
