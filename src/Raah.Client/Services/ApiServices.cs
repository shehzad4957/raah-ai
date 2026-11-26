using System.Net.Http.Json;
using Raah.Client.Interfaces;
using Raah.Client.State;
using Raah.Contracts.DTOs.Auth;
using Raah.Contracts.DTOs.Common;
using Raah.Contracts.DTOs.Profiles;
using Raah.Contracts.DTOs.Runs;

namespace Raah.Client.Services;

/// <summary>Authenticated client (token attached and refreshed by <see cref="AuthorizedHandler"/>).</summary>
public sealed record ApiHttp(HttpClient Client);

public sealed class AuthApi(PublicHttp http) : IAuthApi
{
    public Task<ApiResult<AuthResponse>> RegisterAsync(RegisterRequest request) =>
        ApiCall.SendAsync<AuthResponse>(() => http.Client.PostAsJsonAsync("api/v1/auth/register", request));

    public Task<ApiResult<AuthResponse>> LoginAsync(LoginRequest request) =>
        ApiCall.SendAsync<AuthResponse>(() => http.Client.PostAsJsonAsync("api/v1/auth/login", request));
}

public sealed class ProfileApi(ApiHttp http) : IProfileApi
{
    public Task<ApiResult<StudentProfileDto>> GetAsync() =>
        ApiCall.SendAsync<StudentProfileDto>(() => http.Client.GetAsync("api/v1/profile"));

    public Task<ApiResult<StudentProfileDto>> UpdateAsync(UpdateProfileRequest request) =>
        ApiCall.SendAsync<StudentProfileDto>(() => http.Client.PutAsJsonAsync("api/v1/profile", request));
}

public sealed class RunsApi(ApiHttp http) : IRunsApi
{
    public Task<ApiResult<StartRunResponse>> StartAsync(StartRunRequest request) =>
        ApiCall.SendAsync<StartRunResponse>(() => http.Client.PostAsJsonAsync("api/v1/runs", request));

    public Task<ApiResult<RunStatusDto>> GetAsync(Guid runId, int afterSequence, CancellationToken cancellationToken = default) =>
        ApiCall.SendAsync<RunStatusDto>(() => http.Client.GetAsync($"api/v1/runs/{runId}?afterSequence={afterSequence}", cancellationToken));

    public Task<ApiResult<PagedResponse<RunSummaryDto>>> ListAsync(int pageNumber = 1, int pageSize = 20) =>
        ApiCall.SendAsync<PagedResponse<RunSummaryDto>>(() => http.Client.GetAsync($"api/v1/runs?pageNumber={pageNumber}&pageSize={pageSize}"));
}
