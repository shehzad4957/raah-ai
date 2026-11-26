using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Raah.Application.Common;
using Raah.Application.Profiles;
using Raah.Contracts.DTOs.Common;
using Raah.Contracts.DTOs.Profiles;

namespace Raah.Api.Controllers;

/// <summary>The signed-in student's own academic profile. There is no way to read another user's profile.</summary>
[Route("api/v1/profile")]
[Authorize]
public sealed class ProfileController(IProfileService profiles, ICurrentUser currentUser) : BaseApiController
{
    [HttpGet]
    public async Task<ActionResult<ApiResponse<StudentProfileDto?>>> Get(CancellationToken cancellationToken)
    {
        var profile = await profiles.GetAsync(currentUser.UserId, cancellationToken);
        return OkResponse(profile, profile is null ? "No profile saved yet." : "OK");
    }

    [HttpPut]
    public async Task<ActionResult<ApiResponse<StudentProfileDto>>> Update(UpdateProfileRequest request, CancellationToken cancellationToken) =>
        OkResponse(await profiles.UpdateAsync(currentUser.UserId, request, cancellationToken), "Profile saved.");
}
