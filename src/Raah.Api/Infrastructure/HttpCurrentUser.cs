using System.Security.Claims;
using Raah.Application.Common;
using Raah.Infrastructure.Auth;

namespace Raah.Api.Infrastructure;

/// <summary>Reads the caller's identity from validated JWT claims only (inbound claim mapping is disabled).</summary>
internal sealed class HttpCurrentUser(IHttpContextAccessor accessor) : ICurrentUser
{
    private ClaimsPrincipal? Principal => accessor.HttpContext?.User;

    public bool IsAuthenticated => Principal?.Identity?.IsAuthenticated == true;

    public Guid UserId =>
        IsAuthenticated && Guid.TryParse(Principal!.FindFirstValue(RaahClaimTypes.Subject), out var id)
            ? id
            : throw new UnauthorizedException();

    public bool HasPermission(string permission) =>
        IsAuthenticated && Principal!.HasClaim(RaahClaimTypes.Permission, permission);
}
