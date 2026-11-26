namespace Raah.Application.Common;

/// <summary>Identity of the caller, resolved from authenticated claims only.</summary>
public interface ICurrentUser
{
    bool IsAuthenticated { get; }

    /// <summary>Throws <see cref="UnauthorizedException"/> when the caller is not authenticated.</summary>
    Guid UserId { get; }

    bool HasPermission(string permission);
}
