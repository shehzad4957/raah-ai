using Raah.Application.Auth;
using Raah.Application.Common;
using Raah.Domain.Authorization;
using Raah.Domain.Entities;

namespace Raah.Application.Tests.Auth;

/// <summary>In-memory users/tokens that mimic EF semantics needed by AuthService (ids on add, unique email on save).</summary>
internal sealed class InMemoryAuthStore : IUserRepository, IRefreshTokenRepository, IUnitOfWork
{
    public List<User> Users { get; } = [];
    public List<RefreshToken> Tokens { get; } = [];

    public Task<bool> EmailExistsAsync(string normalizedEmail, CancellationToken cancellationToken) =>
        Task.FromResult(Users.Any(u => u.Email == normalizedEmail));

    public Task<User?> FindByEmailAsync(string normalizedEmail, CancellationToken cancellationToken) =>
        Task.FromResult(Users.SingleOrDefault(u => u.Email == normalizedEmail));

    public Task<User?> FindByIdAsync(Guid userId, CancellationToken cancellationToken) =>
        Task.FromResult(Users.SingleOrDefault(u => u.Id == userId));

    public Task<(IReadOnlyList<string> Roles, IReadOnlyList<string> Permissions)> GetRolesAndPermissionsAsync(Guid userId, CancellationToken cancellationToken)
    {
        var user = Users.Single(u => u.Id == userId);
        IReadOnlyList<string> roles = user.UserRoles.Select(r => r.RoleId == Roles.AdminId ? Roles.Admin : Roles.Student).ToList();
        IReadOnlyList<string> permissions = roles.Contains(Roles.Admin) ? Permissions.All.Select(p => p.Code).ToList() : [];
        return Task.FromResult((roles, permissions));
    }

    public void Add(User user)
    {
        user.Id = Guid.NewGuid();
        Users.Add(user);
    }

    public Task<RefreshToken?> FindByHashAsync(string tokenHash, CancellationToken cancellationToken) =>
        Task.FromResult(Tokens.SingleOrDefault(t => t.TokenHash == tokenHash));

    public Task<IReadOnlyList<RefreshToken>> GetActiveInFamilyAsync(Guid familyId, CancellationToken cancellationToken) =>
        Task.FromResult<IReadOnlyList<RefreshToken>>(Tokens.Where(t => t.FamilyId == familyId && t.RevokedAt == null).ToList());

    public void Add(RefreshToken token) => Tokens.Add(token);

    public Task SaveChangesAsync(CancellationToken cancellationToken)
    {
        if (Users.GroupBy(u => u.Email).Any(g => g.Count() > 1))
        {
            throw new ConflictException("duplicate");
        }

        return Task.CompletedTask;
    }
}

internal sealed class FakePasswordHasher : IPasswordHasher
{
    public string Hash(string password) => "hashed:" + new string(password.Reverse().ToArray());

    public bool Verify(string password, string passwordHash) => Hash(password) == passwordHash;
}

internal sealed class FakeTokenService(TimeProvider clock) : ITokenService
{
    public const int RefreshDays = 7;

    public AccessToken CreateAccessToken(AuthenticatedUser user) =>
        new($"access-for-{user.Id}", clock.GetUtcNow().UtcDateTime.AddMinutes(15));

    public IssuedRefreshToken CreateRefreshToken()
    {
        var raw = Guid.NewGuid().ToString("N");
        return new IssuedRefreshToken(raw, Hash(raw), clock.GetUtcNow().UtcDateTime.AddDays(RefreshDays));
    }

    public string HashRefreshToken(string rawToken) => Hash(rawToken);

    public static string Hash(string raw) => "h:" + raw;
}

internal sealed class FakeClock(DateTimeOffset start) : TimeProvider
{
    private DateTimeOffset _now = start;

    public override DateTimeOffset GetUtcNow() => _now;

    public void Advance(TimeSpan by) => _now += by;
}
