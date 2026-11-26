using System.ComponentModel.DataAnnotations;

namespace Raah.Contracts.DTOs.Auth;

public static class PasswordRules
{
    public const int MinLength = 10;
    public const int MaxLength = 128;
}

public sealed class RegisterRequest
{
    [Required, StringLength(200, MinimumLength = 2)]
    public string FullName { get; set; } = string.Empty;

    [Required, EmailAddress, StringLength(256)]
    public string Email { get; set; } = string.Empty;

    [Required, StringLength(PasswordRules.MaxLength, MinimumLength = PasswordRules.MinLength,
        ErrorMessage = "Password must be between 10 and 128 characters.")]
    public string Password { get; set; } = string.Empty;
}

public sealed class LoginRequest
{
    [Required, EmailAddress, StringLength(256)]
    public string Email { get; set; } = string.Empty;

    [Required, StringLength(PasswordRules.MaxLength)]
    public string Password { get; set; } = string.Empty;
}

public sealed class RefreshTokenRequest
{
    [Required, StringLength(200)]
    public string RefreshToken { get; set; } = string.Empty;
}

public sealed record UserDto(Guid Id, string FullName, string Email, IReadOnlyList<string> Roles);

public sealed record AuthResponse(
    string AccessToken,
    DateTime AccessTokenExpiresAt,
    string RefreshToken,
    DateTime RefreshTokenExpiresAt,
    UserDto User);
