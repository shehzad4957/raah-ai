using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.RateLimiting;
using Raah.Api.Infrastructure;
using Raah.Application.Auth;
using Raah.Application.Common;
using Raah.Contracts.DTOs.Auth;
using Raah.Contracts.DTOs.Common;

namespace Raah.Api.Controllers;

[Route("api/v1/auth")]
public sealed class AuthController(IAuthService authService, ICurrentUser currentUser) : BaseApiController
{
    [HttpPost("register")]
    [AllowAnonymous]
    [EnableRateLimiting(AuthenticationSetup.AuthRateLimitPolicy)]
    [ProducesResponseType<ApiResponse<AuthResponse>>(StatusCodes.Status201Created)]
    public async Task<ActionResult<ApiResponse<AuthResponse>>> Register(RegisterRequest request, CancellationToken cancellationToken)
    {
        var result = await authService.RegisterAsync(request, ClientIp, cancellationToken);
        return CreatedResponse("/api/v1/auth/me", result, "Account created.");
    }

    [HttpPost("login")]
    [AllowAnonymous]
    [EnableRateLimiting(AuthenticationSetup.AuthRateLimitPolicy)]
    public async Task<ActionResult<ApiResponse<AuthResponse>>> Login(LoginRequest request, CancellationToken cancellationToken) =>
        OkResponse(await authService.LoginAsync(request, ClientIp, cancellationToken), "Signed in.");

    [HttpPost("refresh")]
    [AllowAnonymous]
    [EnableRateLimiting(AuthenticationSetup.AuthRateLimitPolicy)]
    public async Task<ActionResult<ApiResponse<AuthResponse>>> Refresh(RefreshTokenRequest request, CancellationToken cancellationToken) =>
        OkResponse(await authService.RefreshAsync(request, ClientIp, cancellationToken), "Session refreshed.");

    [HttpPost("logout")]
    [Authorize]
    public async Task<ActionResult<ApiResponse<object?>>> Logout(RefreshTokenRequest request, CancellationToken cancellationToken)
    {
        await authService.LogoutAsync(currentUser.UserId, request, cancellationToken);
        return OkResponse<object?>(null, "Signed out.");
    }

    [HttpGet("me")]
    [Authorize]
    public async Task<ActionResult<ApiResponse<UserDto>>> Me(CancellationToken cancellationToken) =>
        OkResponse(await authService.GetCurrentUserAsync(currentUser.UserId, cancellationToken));

    private string? ClientIp => HttpContext.Connection.RemoteIpAddress?.ToString();
}
