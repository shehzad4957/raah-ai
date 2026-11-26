using Raah.Domain.Entities;
using Raah.Domain.Enums;

namespace Raah.Domain.Tests;

public sealed class EntityBehaviourTests
{
    private static readonly DateTime Now = new(2026, 11, 23, 12, 0, 0, DateTimeKind.Utc);

    [Theory]
    [InlineData("  Student@Example.PK ", "student@example.pk")]
    [InlineData("a@b.c", "a@b.c")]
    public void Email_is_normalized_for_uniqueness(string input, string expected) =>
        Assert.Equal(expected, User.NormalizeEmail(input));

    [Fact]
    public void Refresh_token_is_active_only_before_expiry_and_while_not_revoked()
    {
        var token = new RefreshToken { ExpiresAt = Now.AddMinutes(1) };

        Assert.True(token.IsActive(Now));
        Assert.False(token.IsActive(Now.AddMinutes(1)));

        token.Revoke(Now);
        Assert.False(token.IsActive(Now));
    }

    [Fact]
    public void Revoking_twice_keeps_the_first_revocation_time_and_replacement()
    {
        var replacement = Guid.NewGuid();
        var token = new RefreshToken { ExpiresAt = Now.AddDays(1) };

        token.Revoke(Now, replacement);
        token.Revoke(Now.AddHours(1), Guid.NewGuid());

        Assert.Equal(Now, token.RevokedAt);
        Assert.Equal(replacement, token.ReplacedByTokenId);
    }

    [Theory]
    [InlineData(null, false)]
    [InlineData("2026-11-23", false)] // closing today is still open
    [InlineData("2026-11-22", true)]
    public void Cycle_is_expired_only_after_a_known_closing_date(string? closesOn, bool expected)
    {
        var cycle = new OpportunityCycle { ClosesOn = closesOn is null ? null : DateOnly.Parse(closesOn) };

        Assert.Equal(expected, cycle.IsExpired(DateOnly.FromDateTime(Now)));
    }

    [Theory]
    [InlineData(WorkflowState.Completed, true)]
    [InlineData(WorkflowState.NeedsHumanReview, true)]
    [InlineData(WorkflowState.Failed, true)]
    [InlineData(WorkflowState.NeedsInfo, true)]
    [InlineData(WorkflowState.DiscoveryRunning, false)]
    [InlineData(WorkflowState.RequestReceived, false)]
    public void Execution_terminal_states(WorkflowState state, bool terminal) =>
        Assert.Equal(terminal, new AgentExecution { State = state }.IsTerminal);
}
