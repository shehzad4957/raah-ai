using System.ComponentModel.DataAnnotations;
using Microsoft.Extensions.Logging;
using Raah.Application.Common;
using Raah.Contracts.DTOs.Auth;
using Raah.Domain.Authorization;
using Raah.Domain.Entities;

namespace Raah.Application.Auth;

public interface IAuthService
{
    Task<AuthResponse> RegisterAsync(RegisterRequest request, string? clientIp, CancellationToken cancellationToken);

    Task<AuthResponse> LoginAsync(LoginRequest request, string? clientIp, CancellationToken cancellationToken);

    /// <summary>Rotates a refresh token. Presenting an already-revoked token revokes its whole family (theft detection).</summary>
    Task<AuthResponse> RefreshAsync(RefreshTokenRequest request, string? clientIp, CancellationToken cancellationToken);

    /// <summary>Revokes the given refresh token if it belongs to the caller. Idempotent.</summary>
    Task LogoutAsync(Guid userId, RefreshTokenRequest request, CancellationToken cancellationToken);

    Task<UserDto> GetCurrentUserAsync(Guid userId, CancellationToken cancellationToken);
}

internal sealed class AuthService(
    IUserRepository users,
    IRefreshTokenRepository refreshTokens,
    IUnitOfWork unitOfWork,
    IPasswordHasher passwordHasher,
    ITokenService tokenService,
    TimeProvider timeProvider,
    ILogger<AuthService> logger) : IAuthService
{
    private const string InvalidCredentials = "Invalid email or password.";
    private const string InvalidRefreshToken = "The session has expired. Please sign in again.";

    // Verified against when the email is unknown, so response time does not reveal which emails are registered.
    private readonly Lazy<string> _dummyHash = new(() => passwordHasher.Hash(Guid.NewGuid().ToString("N")));

    public async Task<AuthResponse> RegisterAsync(RegisterRequest request, string? clientIp, CancellationToken cancellationToken)
    {
        Validate(request);
        var email = User.NormalizeEmail(request.Email);

        if (await users.EmailExistsAsync(email, cancellationToken))
        {
            throw new ConflictException("An account with this email already exists.");
        }

        var user = new User
        {
            FullName = request.FullName.Trim(),
            Email = email,
            PasswordHash = passwordHasher.Hash(request.Password),
            IsActive = true,
        };
        user.UserRoles.Add(new UserRole { User = user, RoleId = Roles.StudentId });
        users.Add(user);
        await unitOfWork.SaveChangesAsync(cancellationToken);

        logger.LogInformation("User {UserId} registered", user.Id);
        return await IssueTokensAsync(user, familyId: Guid.NewGuid(), clientIp, cancellationToken);
    }

    public async Task<AuthResponse> LoginAsync(LoginRequest request, string? clientIp, CancellationToken cancellationToken)
    {
        Validate(request);
        var user = await users.FindByEmailAsync(User.NormalizeEmail(request.Email), cancellationToken);

        if (user is null)
        {
            passwordHasher.Verify(request.Password, _dummyHash.Value);
            throw new UnauthorizedException(InvalidCredentials);
        }

        if (!passwordHasher.Verify(request.Password, user.PasswordHash) || !user.IsActive)
        {
            logger.LogInformation("Failed login for user {UserId}", user.Id);
            throw new UnauthorizedException(InvalidCredentials);
        }

        user.LastLoginAt = UtcNow;
        return await IssueTokensAsync(user, familyId: Guid.NewGuid(), clientIp, cancellationToken);
    }

    public async Task<AuthResponse> RefreshAsync(RefreshTokenRequest request, string? clientIp, CancellationToken cancellationToken)
    {
        Validate(request);
        var now = UtcNow;
        var stored = await refreshTokens.FindByHashAsync(tokenService.HashRefreshToken(request.RefreshToken), cancellationToken)
                     ?? throw new UnauthorizedException(InvalidRefreshToken);

        if (stored.IsRevoked)
        {
            // A rotated token was presented again: assume it was stolen and end every session in this family.
            foreach (var token in await refreshTokens.GetActiveInFamilyAsync(stored.FamilyId, cancellationToken))
            {
                token.Revoke(now);
            }

            await unitOfWork.SaveChangesAsync(cancellationToken);
            logger.LogWarning("Refresh token reuse detected for user {UserId}; token family revoked", stored.UserId);
            throw new UnauthorizedException(InvalidRefreshToken);
        }

        var user = await users.FindByIdAsync(stored.UserId, cancellationToken);
        if (!stored.IsActive(now) || user is not { IsActive: true })
        {
            throw new UnauthorizedException(InvalidRefreshToken);
        }

        var response = await IssueTokensAsync(user, stored.FamilyId, clientIp, cancellationToken, rotated: stored);
        return response;
    }

    public async Task LogoutAsync(Guid userId, RefreshTokenRequest request, CancellationToken cancellationToken)
    {
        Validate(request);
        var stored = await refreshTokens.FindByHashAsync(tokenService.HashRefreshToken(request.RefreshToken), cancellationToken);

        // Tokens of other users are ignored silently: the response must not confirm whether a token exists.
        if (stored is null || stored.UserId != userId || stored.IsRevoked)
        {
            return;
        }

        stored.Revoke(UtcNow);
        await unitOfWork.SaveChangesAsync(cancellationToken);
    }

    public async Task<UserDto> GetCurrentUserAsync(Guid userId, CancellationToken cancellationToken)
    {
        var user = await users.FindByIdAsync(userId, cancellationToken);
        if (user is not { IsActive: true })
        {
            throw new UnauthorizedException();
        }

        var (roles, _) = await users.GetRolesAndPermissionsAsync(user.Id, cancellationToken);
        return new UserDto(user.Id, user.FullName, user.Email, roles);
    }

    private async Task<AuthResponse> IssueTokensAsync(
        User user, Guid familyId, string? clientIp, CancellationToken cancellationToken, RefreshToken? rotated = null)
    {
        var (roles, permissions) = await users.GetRolesAndPermissionsAsync(user.Id, cancellationToken);
        var access = tokenService.CreateAccessToken(new AuthenticatedUser(user.Id, user.FullName, user.Email, roles, permissions));
        var refresh = tokenService.CreateRefreshToken();

        var entity = new RefreshToken
        {
            Id = Guid.NewGuid(),
            UserId = user.Id,
            TokenHash = refresh.TokenHash,
            FamilyId = familyId,
            ExpiresAt = refresh.ExpiresAt,
            CreatedAt = UtcNow,
            CreatedByIp = Truncate(clientIp, 64),
        };
        refreshTokens.Add(entity);
        rotated?.Revoke(UtcNow, replacedBy: entity.Id);
        await unitOfWork.SaveChangesAsync(cancellationToken);

        return new AuthResponse(access.Token, access.ExpiresAt, refresh.RawToken, refresh.ExpiresAt,
            new UserDto(user.Id, user.FullName, user.Email, roles));
    }

    private DateTime UtcNow => timeProvider.GetUtcNow().UtcDateTime;

    private static string? Truncate(string? value, int max) => value is null || value.Length <= max ? value : value[..max];

    /// <summary>Applies the DTO's DataAnnotations here too, so the rules hold regardless of the caller.</summary>
    private static void Validate(object request)
    {
        var results = new List<ValidationResult>();
        if (Validator.TryValidateObject(request, new ValidationContext(request), results, validateAllProperties: true))
        {
            return;
        }

        var errors = results
            .SelectMany(r => (r.MemberNames.Any() ? r.MemberNames : [string.Empty]).Select(m => (Member: m, r.ErrorMessage)))
            .GroupBy(x => JsonName(x.Member))
            .ToDictionary(g => g.Key, g => g.Select(x => x.ErrorMessage ?? "Invalid value.").ToArray());
        throw new RequestValidationException(errors);
    }

    private static string JsonName(string member) => member.Length == 0 ? member : char.ToLowerInvariant(member[0]) + member[1..];
}
