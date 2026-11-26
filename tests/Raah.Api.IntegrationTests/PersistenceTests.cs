using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Raah.Api.IntegrationTests.Infrastructure;
using Raah.Domain.Authorization;
using Raah.Domain.Entities;
using Raah.Domain.Enums;
using Raah.Infrastructure.Persistence;

namespace Raah.Api.IntegrationTests;

[Collection(ApiCollection.Name)]
public sealed class PersistenceTests(RaahApiFactory factory)
{
    [Fact]
    public async Task Migration_seeds_roles_and_grants_all_permissions_to_admin()
    {
        await using var scope = factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<RaahDbContext>();

        var roles = await db.Roles.OrderBy(r => r.Id).Select(r => r.Name).ToListAsync();
        var adminPermissions = await db.RolePermissions.Where(rp => rp.RoleId == Roles.AdminId).Select(rp => rp.Permission.Code).ToListAsync();

        Assert.Equal([Roles.Student, Roles.Admin], roles);
        Assert.Equal(Permissions.All.Select(p => p.Code).Order(), adminPermissions.Order());
        Assert.Empty(await db.Database.GetPendingMigrationsAsync());
    }

    [Fact]
    public async Task Audit_timestamps_are_set_on_insert_and_created_at_is_immutable()
    {
        await using var scope = factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<RaahDbContext>();
        var user = NewUser();

        db.Users.Add(user);
        await db.SaveChangesAsync();
        var created = user.CreatedAt;
        Assert.NotEqual(default, created);
        Assert.Equal(created, user.UpdatedAt);

        user.CreatedAt = created.AddYears(-1);
        user.FullName = "Timestamp Test Updated";
        await db.SaveChangesAsync();

        var reloaded = await db.Users.AsNoTracking().SingleAsync(u => u.Id == user.Id);
        Assert.Equal(created, reloaded.CreatedAt, TimeSpan.FromMilliseconds(1));
    }

    [Fact]
    public async Task Academic_marks_must_be_consistent()
    {
        await using var scope = factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<RaahDbContext>();
        var user = NewUser();
        user.StudentProfile = new StudentProfile { Region = "Gilgit-Baltistan", District = "Ghanche" };
        user.StudentProfile.AcademicRecords.Add(new AcademicRecord { Level = EducationLevel.Intermediate, ObtainedMarks = 1200, TotalMarks = 1100 });
        db.Users.Add(user);

        await Assert.ThrowsAsync<DbUpdateException>(() => db.SaveChangesAsync());
    }

    [Fact]
    public async Task Valid_profile_with_marks_is_stored()
    {
        await using var scope = factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<RaahDbContext>();
        var user = NewUser();
        user.StudentProfile = new StudentProfile { Region = "Gilgit-Baltistan", District = "Ghanche", HouseholdMonthlyIncomePkr = 50_000 };
        user.StudentProfile.AcademicRecords.Add(new AcademicRecord { Level = EducationLevel.Intermediate, ObtainedMarks = 814, TotalMarks = 1100, Percentage = 74m });
        db.Users.Add(user);
        await db.SaveChangesAsync();

        var record = await db.AcademicRecords.AsNoTracking().SingleAsync(r => r.StudentProfileId == user.StudentProfile.Id);
        Assert.Equal(814, record.ObtainedMarks);
        Assert.Equal(74m, record.Percentage);
    }

    [Fact]
    public async Task Opportunity_cycles_are_unique_per_label_and_never_overwritten()
    {
        await using var scope = factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<RaahDbContext>();
        var opportunity = new Opportunity { Slug = $"test-{Guid.NewGuid():N}", Name = "Test Scholarship", Sponsor = "Test Sponsor" };
        opportunity.Cycles.Add(new OpportunityCycle { CycleLabel = "2026", DataOrigin = DataOrigin.DemoFixture });
        db.Opportunities.Add(opportunity);
        await db.SaveChangesAsync();

        db.OpportunityCycles.Add(new OpportunityCycle { OpportunityId = opportunity.Id, CycleLabel = "2026" });

        await Assert.ThrowsAsync<DbUpdateException>(() => db.SaveChangesAsync());
    }

    [Fact]
    public async Task Requirement_condition_nodes_must_declare_a_condition_type()
    {
        await using var scope = factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<RaahDbContext>();
        var opportunity = new Opportunity { Slug = $"req-{Guid.NewGuid():N}", Name = "Req Test", Sponsor = "Sponsor" };
        var cycle = new OpportunityCycle { CycleLabel = "2026" };
        cycle.Requirements.Add(new EligibilityRequirement { NodeType = RequirementNodeType.Condition, ConditionType = null, Description = "invalid" });
        opportunity.Cycles.Add(cycle);
        db.Opportunities.Add(opportunity);

        await Assert.ThrowsAsync<DbUpdateException>(() => db.SaveChangesAsync());
    }

    private static User NewUser() =>
        new() { FullName = "Persistence Test", Email = $"p-{Guid.NewGuid():N}@example.test", PasswordHash = "x" };
}
