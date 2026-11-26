using Microsoft.Extensions.Logging.Abstractions;
using Raah.Application.Auth;
using Raah.Application.Common;
using Raah.Contracts.DTOs.Auth;
using Raah.Domain.Authorization;
using Raah.Domain.Entities;

namespace Raah.Application.Tests.Auth;

public sealed class AuthServiceTests
{
    private const string Password = "correct-horse-battery";
    private readonly InMemoryAuthStore _store = new();
    private readonly FakeClock _clock = new(new DateTimeOffset(2026, 11, 23, 12, 0, 0, TimeSpan.Zero));
    private readonly AuthService _sut;

    public AuthServiceTests()
    {
        _sut = new AuthService(_store, _store, _store, new FakePasswordHasher(), new FakeTokenService(_clock), _clock,
            NullLogger<AuthService>.Instance);
    }

    [Fact]
    public async Task Register_creates_student_with_normalized_email_hashed_password_and_tokens()
    {
        var result = await RegisterAsync("  Amina@Example.PK ");

        var user = Assert.Single(_store.Users);
        Assert.Equal("amina@example.pk", user.Email);
        Assert.NotEqual(Password, user.PasswordHash);
        Assert.Equal([Roles.Student], result.User.Roles);
        Assert.False(string.IsNullOrEmpty(result.AccessToken));
        var stored = Assert.Single(_store.Tokens);
        Assert.NotEqual(result.RefreshToken, stored.TokenHash);
    }

    [Fact]
    public async Task Register_rejects_duplicate_email_case_insensitively()
    {
        await RegisterAsync("amina@example.pk");

        await Assert.ThrowsAsync<ConflictException>(() => RegisterAsync("AMINA@example.pk"));
    }

    [Theory]
    [InlineData("", "a@b.pk", Password, "fullName")]
    [InlineData("Amina", "not-an-email", Password, "email")]
    [InlineData("Amina", "a@b.pk", "short", "password")]
    public async Task Register_validates_input(string name, string email, string password, string field)
    {
        var ex = await Assert.ThrowsAsync<RequestValidationException>(() =>
            _sut.RegisterAsync(new RegisterRequest { FullName = name, Email = email, Password = password }, null, CancellationToken.None));

        Assert.Contains(field, ex.Errors.Keys);
        Assert.Empty(_store.Users);
    }

    [Fact]
    public async Task Login_succeeds_with_correct_password_and_records_last_login()
    {
        await RegisterAsync("amina@example.pk");

        var result = await _sut.LoginAsync(new LoginRequest { Email = "AMINA@example.pk", Password = Password }, null, CancellationToken.None);

        Assert.Equal("amina@example.pk", result.User.Email);
        Assert.Equal(_clock.GetUtcNow().UtcDateTime, _store.Users[0].LastLoginAt);
    }

    [Fact]
    public async Task Login_failures_share_one_generic_message()
    {
        await RegisterAsync("amina@example.pk");

        var wrongPassword = await Assert.ThrowsAsync<UnauthorizedException>(() =>
            _sut.LoginAsync(new LoginRequest { Email = "amina@example.pk", Password = "wrong-password!" }, null, CancellationToken.None));
        var unknownEmail = await Assert.ThrowsAsync<UnauthorizedException>(() =>
            _sut.LoginAsync(new LoginRequest { Email = "nobody@example.pk", Password = Password }, null, CancellationToken.None));

        Assert.Equal(wrongPassword.Message, unknownEmail.Message);
    }

    [Fact]
    public async Task Login_is_refused_for_deactivated_user()
    {
        await RegisterAsync("amina@example.pk");
        _store.Users[0].IsActive = false;

        await Assert.ThrowsAsync<UnauthorizedException>(() =>
            _sut.LoginAsync(new LoginRequest { Email = "amina@example.pk", Password = Password }, null, CancellationToken.None));
    }

    [Fact]
    public async Task Refresh_rotates_token_within_the_same_family()
    {
        var first = await RegisterAsync("amina@example.pk");

        var second = await RefreshAsync(first.RefreshToken);

        Assert.NotEqual(first.RefreshToken, second.RefreshToken);
        var old = _store.Tokens.Single(t => t.TokenHash == FakeTokenService.Hash(first.RefreshToken));
        var current = _store.Tokens.Single(t => t.TokenHash == FakeTokenService.Hash(second.RefreshToken));
        Assert.NotNull(old.RevokedAt);
        Assert.Equal(current.Id, old.ReplacedByTokenId);
        Assert.Equal(old.FamilyId, current.FamilyId);
        Assert.Null(current.RevokedAt);
    }

    [Fact]
    public async Task Reusing_a_rotated_token_revokes_the_whole_family()
    {
        var first = await RegisterAsync("amina@example.pk");
        var second = await RefreshAsync(first.RefreshToken);

        await Assert.ThrowsAsync<UnauthorizedException>(() => RefreshAsync(first.RefreshToken));

        Assert.All(_store.Tokens, t => Assert.NotNull(t.RevokedAt));
        await Assert.ThrowsAsync<UnauthorizedException>(() => RefreshAsync(second.RefreshToken));
    }

    [Fact]
    public async Task Expired_or_unknown_refresh_token_is_rejected()
    {
        var first = await RegisterAsync("amina@example.pk");
        _clock.Advance(TimeSpan.FromDays(FakeTokenService.RefreshDays).Add(TimeSpan.FromSeconds(1)));

        await Assert.ThrowsAsync<UnauthorizedException>(() => RefreshAsync(first.RefreshToken));
        await Assert.ThrowsAsync<UnauthorizedException>(() => RefreshAsync("not-a-real-token"));
    }

    [Fact]
    public async Task Logout_revokes_own_token_and_ignores_other_users_tokens()
    {
        var amina = await RegisterAsync("amina@example.pk");
        var bilal = await RegisterAsync("bilal@example.pk");

        await _sut.LogoutAsync(amina.User.Id, new RefreshTokenRequest { RefreshToken = bilal.RefreshToken }, CancellationToken.None);
        Assert.Null(_store.Tokens.Single(t => t.UserId == bilal.User.Id).RevokedAt);

        await _sut.LogoutAsync(amina.User.Id, new RefreshTokenRequest { RefreshToken = amina.RefreshToken }, CancellationToken.None);
        Assert.NotNull(_store.Tokens.Single(t => t.UserId == amina.User.Id).RevokedAt);
        await Assert.ThrowsAsync<UnauthorizedException>(() => RefreshAsync(amina.RefreshToken));
    }

    private Task<AuthResponse> RegisterAsync(string email) =>
        _sut.RegisterAsync(new RegisterRequest { FullName = "Test Student", Email = email, Password = Password }, "127.0.0.1", CancellationToken.None);

    private Task<AuthResponse> RefreshAsync(string token) =>
        _sut.RefreshAsync(new RefreshTokenRequest { RefreshToken = token }, null, CancellationToken.None);
}
