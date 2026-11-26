using Raah.Domain.Entities;

namespace Raah.Application.Auth;

public interface IPasswordHasher
{
    string Hash(string password);

    bool Verify(string password, string passwordHash);
}

/// <summary>Identity and authorization data embedded in an access token.</summary>
public sealed record AuthenticatedUser(Guid Id, string FullName, string Email, IReadOnlyList<string> Roles, IReadOnlyList<string> Permissions);

public sealed record AccessToken(string Token, DateTime ExpiresAt);

/// <summary>A newly issued refresh token. Only <see cref="TokenHash"/> is persisted; <see cref="RawToken"/> goes to the client once.</summary>
public sealed record IssuedRefreshToken(string RawToken, string TokenHash, DateTime ExpiresAt);

public interface ITokenService
{
    AccessToken CreateAccessToken(AuthenticatedUser user);

    IssuedRefreshToken CreateRefreshToken();

    string HashRefreshToken(string rawToken);
}

public interface IUserRepository
{
    Task<bool> EmailExistsAsync(string normalizedEmail, CancellationToken cancellationToken);

    Task<User?> FindByEmailAsync(string normalizedEmail, CancellationToken cancellationToken);

    Task<User?> FindByIdAsync(Guid userId, CancellationToken cancellationToken);

    Task<(IReadOnlyList<string> Roles, IReadOnlyList<string> Permissions)> GetRolesAndPermissionsAsync(Guid userId, CancellationToken cancellationToken);

    void Add(User user);
}

public interface IRefreshTokenRepository
{
    Task<RefreshToken?> FindByHashAsync(string tokenHash, CancellationToken cancellationToken);

    Task<IReadOnlyList<RefreshToken>> GetActiveInFamilyAsync(Guid familyId, CancellationToken cancellationToken);

    void Add(RefreshToken token);
}

public interface IUnitOfWork
{
    /// <summary>Persists pending changes. Unique-constraint violations surface as <see cref="Common.ConflictException"/>.</summary>
    Task SaveChangesAsync(CancellationToken cancellationToken);
}
