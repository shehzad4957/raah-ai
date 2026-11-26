using Raah.Domain.Common;

namespace Raah.Domain.Entities;

public class User : Entity, IAuditable
{
    public string FullName { get; set; } = string.Empty;

    /// <summary>Stored normalized via <see cref="NormalizeEmail"/>.</summary>
    public string Email { get; set; } = string.Empty;

    public string PasswordHash { get; set; } = string.Empty;
    public bool IsActive { get; set; } = true;
    public DateTime? LastLoginAt { get; set; }
    public DateTime CreatedAt { get; set; }
    public DateTime UpdatedAt { get; set; }

    public ICollection<UserRole> UserRoles { get; set; } = [];
    public ICollection<RefreshToken> RefreshTokens { get; set; } = [];
    public StudentProfile? StudentProfile { get; set; }

    public static string NormalizeEmail(string email) => email.Trim().ToLowerInvariant();
}

public class Role
{
    public int Id { get; set; }
    public string Name { get; set; } = string.Empty;
    public string? Description { get; set; }

    public ICollection<RolePermission> RolePermissions { get; set; } = [];
}

public class Permission
{
    public int Id { get; set; }
    public string Code { get; set; } = string.Empty;
    public string? Description { get; set; }
}

public class UserRole
{
    public Guid UserId { get; set; }
    public int RoleId { get; set; }

    public User User { get; set; } = null!;
    public Role Role { get; set; } = null!;
}

public class RolePermission
{
    public int RoleId { get; set; }
    public int PermissionId { get; set; }

    public Role Role { get; set; } = null!;
    public Permission Permission { get; set; } = null!;
}

public class RefreshToken : Entity
{
    public Guid UserId { get; set; }

    /// <summary>Hex SHA-256 of the raw token. The raw token is never stored.</summary>
    public string TokenHash { get; set; } = string.Empty;

    /// <summary>All tokens issued from one login share a family; reuse of a revoked token revokes the family.</summary>
    public Guid FamilyId { get; set; }

    public DateTime ExpiresAt { get; set; }
    public DateTime CreatedAt { get; set; }
    public DateTime? RevokedAt { get; set; }
    public Guid? ReplacedByTokenId { get; set; }
    public string? CreatedByIp { get; set; }

    public User User { get; set; } = null!;

    public bool IsRevoked => RevokedAt is not null;

    public bool IsActive(DateTime utcNow) => !IsRevoked && utcNow < ExpiresAt;

    public void Revoke(DateTime utcNow, Guid? replacedBy = null)
    {
        RevokedAt ??= utcNow;
        ReplacedByTokenId ??= replacedBy;
    }
}
