using System.Net;
using System.Text.Json;
using Microsoft.JSInterop;
using Raah.Client.Interfaces;
using Raah.Client.Services;
using Raah.Contracts.DTOs.Auth;
using Raah.Contracts.DTOs.Common;
using Raah.Contracts.DTOs.Profiles;
using Raah.Contracts.DTOs.Runs;

namespace Raah.Client.Tests;

/// <summary>localStorage stand-in for TokenStore.</summary>
internal sealed class FakeJsRuntime : IJSRuntime
{
    public Dictionary<string, string> Storage { get; } = new();

    public ValueTask<TValue> InvokeAsync<TValue>(string identifier, object?[]? args) => InvokeAsync<TValue>(identifier, default, args);

    public ValueTask<TValue> InvokeAsync<TValue>(string identifier, CancellationToken cancellationToken, object?[]? args)
    {
        var key = (string)args![0]!;
        switch (identifier)
        {
            case "localStorage.getItem":
                return ValueTask.FromResult((TValue)(object?)Storage.GetValueOrDefault(key)!);
            case "localStorage.setItem":
                Storage[key] = (string)args[1]!;
                break;
            case "localStorage.removeItem":
                Storage.Remove(key);
                break;
        }

        return ValueTask.FromResult(default(TValue)!);
    }
}

internal sealed class FakeRunsApi : IRunsApi
{
    public Queue<ApiResult<RunStatusDto>> Statuses { get; } = new();
    public List<int> RequestedAfterSequence { get; } = [];

    public Task<ApiResult<StartRunResponse>> StartAsync(StartRunRequest request) =>
        Task.FromResult(new ApiResult<StartRunResponse>(true, new StartRunResponse(Guid.NewGuid(), "RequestReceived"), "OK", ApiResult<StartRunResponse>.NoErrors, HttpStatusCode.Accepted));

    public Task<ApiResult<RunStatusDto>> GetAsync(Guid runId, int afterSequence, CancellationToken cancellationToken = default)
    {
        RequestedAfterSequence.Add(afterSequence);
        return Task.FromResult(Statuses.Count > 1 ? Statuses.Dequeue() : Statuses.Peek());
    }

    public Task<ApiResult<PagedResponse<RunSummaryDto>>> ListAsync(int pageNumber = 1, int pageSize = 20) =>
        Task.FromResult(new ApiResult<PagedResponse<RunSummaryDto>>(true, PagedResponse<RunSummaryDto>.Create([], 1, 20, 0), "OK",
            ApiResult<PagedResponse<RunSummaryDto>>.NoErrors, HttpStatusCode.OK));
}

internal sealed class FakeAuthApi(ApiResult<AuthResponse> login) : IAuthApi
{
    public Task<ApiResult<AuthResponse>> RegisterAsync(RegisterRequest request) => Task.FromResult(login);

    public Task<ApiResult<AuthResponse>> LoginAsync(LoginRequest request) => Task.FromResult(login);
}

internal sealed class FakeProfileApi : IProfileApi
{
    public Task<ApiResult<StudentProfileDto>> GetAsync() =>
        Task.FromResult(new ApiResult<StudentProfileDto>(true, null, "No profile saved yet.", ApiResult<StudentProfileDto>.NoErrors, HttpStatusCode.OK));

    public Task<ApiResult<StudentProfileDto>> UpdateAsync(UpdateProfileRequest request) => throw new NotSupportedException();
}

internal static class Samples
{
    private static readonly JsonSerializerOptions Camel = new(JsonSerializerDefaults.Web);

    public static AuthResponse Auth(string name = "Amina") =>
        new("access-1", DateTime.UtcNow.AddMinutes(15), "refresh-1", DateTime.UtcNow.AddDays(7), new UserDto(Guid.NewGuid(), name, "a@b.pk", ["Student"]));

    public static RunStepDto Step(int sequence, string state, string agent, string status, string? tool = null, string? input = null,
                                  string? output = null, DateTime? startedAt = null) =>
        new(sequence, state, agent, tool, input, output, status, startedAt ?? new DateTime(2026, 11, 23, 12, 0, 0, DateTimeKind.Utc), 10, [], null);

    public static ApiResult<RunStatusDto> Status(string state, bool terminal, IReadOnlyList<RunStepDto> steps, object? report = null, string? error = null) =>
        new(true, new RunStatusDto(Guid.NewGuid(), state, terminal, DateTime.UtcNow, terminal ? DateTime.UtcNow : null, error, steps,
                report is null ? null : JsonSerializer.SerializeToElement(report, Camel)),
            "OK", ApiResult<RunStatusDto>.NoErrors, HttpStatusCode.OK);

    public static object Evidence(string passage = "Applicant must be a citizen of Gilgit-Baltistan") =>
        new { sourceUrl = "https://www.doecgb.gov.pk/nominations/nest-scholarships/criteria", passage, locator = "NEST Scholarships Criteria" };

    public static object Result(string name, string classification, string status = "Verified", string origin = "Live", string? closesOn = null,
        string? opensOn = null) => new
    {
        record = new
        {
            slug = name.ToLowerInvariant().Replace(' ', '-'), name, sponsor = "DOEC GB", opportunityType = (string?)null,
            cycle = new
            {
                cycleLabel = "2026", opensOn, closesOn, applicationUrl = (string?)null,
                requiredDocuments = new[] { new { name = "Attested certificates", evidence = Evidence("Certificates/Transcript/Degrees to be attached must be attested") } },
                dataOrigin = origin,
                verification = new
                {
                    status,
                    checks = new[] { new { check = "RequiredFieldsEvidenced", passed = status == "Verified", detail = "value has no supporting passage", field = "sponsor" } },
                    checkedAt = DateTime.UtcNow,
                },
            },
            sources = new[] { new { url = "https://www.doecgb.gov.pk/nominations/nest-scholarships/criteria", title = "NEST Scholarships Criteria", retrievedAt = DateTime.UtcNow } },
        },
        evaluation = new
        {
            classification,
            matched = new[] { new { description = "Applicant must be a citizen of Gilgit-Baltistan", conditionType = "Domicile", outcome = "Met", isMandatory = true,
                                    actualValue = "Ghanche", expectedValue = "Gilgit-Baltistan", explanation = "Your domicile 'Ghanche' satisfies the requirement.", evidence = Evidence() } },
            failed = Array.Empty<object>(),
            missing = new[] { new { description = "University criteria apply", conditionType = "Other", outcome = "Unverifiable", isMandatory = true,
                                    actualValue = (string?)null, expectedValue = (string?)null, explanation = "Confirm it with the official source.", evidence = (object?)null } },
            missingProfileFields = Array.Empty<string>(),
            explanation = "1 requirement(s) met; 1 still to be confirmed.",
        },
        plan = new
        {
            summary = "Confirm the university criteria.", summarySource = "template", officialApplicationUrl = (string?)null,
            officialSourceUrl = "https://www.doecgb.gov.pk/nominations/nest-scholarships/criteria", deadline = (string?)null,
            tasks = new object[]
            {
                new { title = "Prepare: Attested certificates", detail = (string?)null, dueOn = (string?)null, origin = "Official", evidence = Evidence("Certificates/Transcript/Degrees to be attached must be attested") },
                new { title = "Find the application deadline on the official page", detail = "The source RAAH read does not state a deadline.", dueOn = (string?)null, origin = "Suggested", evidence = (object?)null },
            },
            disclaimer = "RAAH does not submit applications.",
        },
    };

    public static object Report(string state, object[] results, string[]? missing = null, string[]? notes = null) =>
        new { state, results, missingProfileFields = missing ?? [], researchPerformed = true, notes = notes ?? [] };
}
