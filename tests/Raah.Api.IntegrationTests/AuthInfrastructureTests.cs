using Microsoft.Extensions.Options;
using Microsoft.IdentityModel.JsonWebTokens;
using Microsoft.IdentityModel.Tokens;
using Raah.Application.Auth;
using Raah.Infrastructure.Auth;

namespace Raah.Api.IntegrationTests;

public sealed class AuthInfrastructureTests
{
    private readonly Pbkdf2PasswordHasher _hasher = new();

    [Fact]
    public void Password_hash_verifies_and_uses_unique_salt()
    {
        var first = _hasher.Hash("correct-horse-battery");
        var second = _hasher.Hash("correct-horse-battery");

        Assert.StartsWith("PBKDF2-SHA256$600000$", first);
        Assert.NotEqual(first, second);
        Assert.True(_hasher.Verify("correct-horse-battery", first));
        Assert.False(_hasher.Verify("Correct-horse-battery", first));
    }

    [Theory]
    [InlineData("")]
    [InlineData("not-a-hash")]
    [InlineData("PBKDF2-SHA256$abc$xx$yy")]
    [InlineData("PBKDF2-SHA256$1000$!!notbase64$yy")]
    [InlineData("MD5$1$aaaa$bbbb")]
    public void Malformed_hashes_never_verify(string stored) => Assert.False(_hasher.Verify("anything", stored));

    [Fact]
    public async Task Access_token_carries_identity_roles_permissions_and_expiry()
    {
        var options = new JwtOptions { Issuer = "raah-ai", Audience = "raah-ai-client", SigningKey = new string('k', 48), AccessTokenMinutes = 15 };
        var service = new JwtTokenService(Options.Create(options), TimeProvider.System);
        var userId = Guid.NewGuid();

        var token = service.CreateAccessToken(new AuthenticatedUser(userId, "Amina", "amina@example.pk", ["Admin"], ["users.manage"]));

        var result = await new JsonWebTokenHandler().ValidateTokenAsync(token.Token, new TokenValidationParameters
        {
            ValidIssuer = "raah-ai",
            ValidAudience = "raah-ai-client",
            IssuerSigningKey = options.CreateSigningKey(),
        });
        Assert.True(result.IsValid);
        Assert.Equal(userId.ToString(), result.Claims[RaahClaimTypes.Subject]);
        Assert.Equal("Admin", result.Claims[RaahClaimTypes.Role]);
        Assert.Equal("users.manage", result.Claims[RaahClaimTypes.Permission]);
        Assert.InRange(token.ExpiresAt, DateTime.UtcNow.AddMinutes(14), DateTime.UtcNow.AddMinutes(16));
    }

    [Fact]
    public void Refresh_tokens_are_random_and_only_their_hash_is_deterministic()
    {
        var service = new JwtTokenService(Options.Create(new JwtOptions { SigningKey = new string('k', 48) }), TimeProvider.System);

        var a = service.CreateRefreshToken();
        var b = service.CreateRefreshToken();

        Assert.NotEqual(a.RawToken, b.RawToken);
        Assert.Equal(64, a.TokenHash.Length);
        Assert.Equal(a.TokenHash, service.HashRefreshToken(a.RawToken));
        Assert.DoesNotContain(a.RawToken, a.TokenHash);
    }
}
