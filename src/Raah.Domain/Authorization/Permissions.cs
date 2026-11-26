namespace Raah.Domain.Authorization;

/// <summary>Permission codes issued as "perm" claims. Ids are stable and seeded by migration.</summary>
public static class Permissions
{
    /// <summary>Resolve opportunities escalated to human review (NeedsReview) by the Verification Agent.</summary>
    public const string OpportunitiesReview = "opportunities.review";

    public const string UsersManage = "users.manage";

    public static readonly IReadOnlyList<(int Id, string Code, string Description)> All =
    [
        (1, OpportunitiesReview, "Review and resolve opportunities flagged for human verification"),
        (2, UsersManage, "Manage user accounts and roles"),
    ];
}

public static class Roles
{
    public const string Student = "Student";
    public const string Admin = "Admin";

    public const int StudentId = 1;
    public const int AdminId = 2;
}
