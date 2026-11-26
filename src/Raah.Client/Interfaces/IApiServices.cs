using Raah.Client.Services;
using Raah.Contracts.DTOs.Auth;
using Raah.Contracts.DTOs.Common;
using Raah.Contracts.DTOs.Profiles;
using Raah.Contracts.DTOs.Runs;

namespace Raah.Client.Interfaces;

public interface IAuthApi
{
    Task<ApiResult<AuthResponse>> RegisterAsync(RegisterRequest request);

    Task<ApiResult<AuthResponse>> LoginAsync(LoginRequest request);
}

public interface IProfileApi
{
    Task<ApiResult<StudentProfileDto>> GetAsync();

    Task<ApiResult<StudentProfileDto>> UpdateAsync(UpdateProfileRequest request);
}

public interface IRunsApi
{
    Task<ApiResult<StartRunResponse>> StartAsync(StartRunRequest request);

    Task<ApiResult<RunStatusDto>> GetAsync(Guid runId, int afterSequence, CancellationToken cancellationToken = default);

    Task<ApiResult<PagedResponse<RunSummaryDto>>> ListAsync(int pageNumber = 1, int pageSize = 20);
}
