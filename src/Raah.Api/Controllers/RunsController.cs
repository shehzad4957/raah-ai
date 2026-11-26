using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.RateLimiting;
using Raah.Api.Infrastructure;
using Raah.Application.Common;
using Raah.Application.Runs;
using Raah.Contracts.DTOs.Common;
using Raah.Contracts.DTOs.Runs;

namespace Raah.Api.Controllers;

/// <summary>Navigator runs. A run is processed in the background; clients poll GET runs/{id}?afterSequence=n for new steps.</summary>
[Route("api/v1/runs")]
[Authorize]
public sealed class RunsController(IRunService runs, ICurrentUser currentUser) : BaseApiController
{
    [HttpPost]
    [EnableRateLimiting(AuthenticationSetup.RunsRateLimitPolicy)]
    [ProducesResponseType<ApiResponse<StartRunResponse>>(StatusCodes.Status202Accepted)]
    public async Task<ActionResult<ApiResponse<StartRunResponse>>> Start(StartRunRequest request, CancellationToken cancellationToken)
    {
        var started = await runs.StartAsync(currentUser.UserId, request, cancellationToken);
        return Accepted($"/api/v1/runs/{started.RunId}", ApiResponse<StartRunResponse>.Ok(started, "Run accepted."));
    }

    [HttpGet("{runId:guid}")]
    public async Task<ActionResult<ApiResponse<RunStatusDto>>> Get(Guid runId, [FromQuery] int afterSequence, CancellationToken cancellationToken) =>
        OkResponse(await runs.GetAsync(currentUser.UserId, runId, afterSequence, cancellationToken));

    [HttpGet]
    public async Task<ActionResult<ApiResponse<PagedResponse<RunSummaryDto>>>> List([FromQuery] PagedRequest paging, CancellationToken cancellationToken) =>
        OkResponse(await runs.ListAsync(currentUser.UserId, paging, cancellationToken));
}
