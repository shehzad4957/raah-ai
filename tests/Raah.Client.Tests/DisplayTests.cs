using Raah.Client.ViewModels;

namespace Raah.Client.Tests;

public sealed class DisplayTests
{
    private static readonly DateOnly Today = new(2026, 11, 24);

    [Theory]
    [InlineData(null, "Not stated in the official source", null, Display.Tone.Neutral)]
    [InlineData("2026-11-23", "23 November 2026", "Closed", Display.Tone.Negative)]
    [InlineData("2026-11-24", "24 November 2026", "Closes today", Display.Tone.Negative)]
    [InlineData("2026-11-25", "25 November 2026", "1 day left", Display.Tone.Negative)]
    [InlineData("2026-12-20", "20 December 2026", "26 days left", Display.Tone.Caution)]
    [InlineData("2027-01-04", "4 January 2027", "41 days left", Display.Tone.Caution)] // COMSATS Spring 2027, real deadline
    [InlineData("2027-03-01", "1 March 2027", "97 days left", Display.Tone.Positive)]
    public void Deadline_shows_the_official_date_with_days_left_and_urgency(string? closes, string label, string? detail, Display.Tone tone)
    {
        var date = closes is null ? (DateOnly?)null : DateOnly.Parse(closes);
        Assert.Equal((label, detail, tone), Display.Deadline(date, Today));
    }

    [Theory]
    [InlineData(null, null, "Verified", Display.Intake.Unknown)]                  // no dates: never assumed open
    [InlineData("2026-10-01", null, "Verified", Display.Intake.Unknown)]          // opened, no closing date stated
    [InlineData(null, "2026-11-23", "Verified", Display.Intake.Closed)]
    [InlineData(null, "2026-11-24", "Verified", Display.Intake.Open)]             // closes today
    [InlineData(null, "2027-01-04", "Verified", Display.Intake.Open)]
    [InlineData("2026-11-24", "2027-01-04", "Verified", Display.Intake.Open)]     // opens today
    [InlineData("2026-12-01", "2027-01-04", "Verified", Display.Intake.Upcoming)]
    [InlineData("2026-12-01", null, "Verified", Display.Intake.Upcoming)]
    [InlineData(null, "2027-01-04", "Expired", Display.Intake.Closed)]            // verification says expired
    [InlineData("2027-02-01", "2026-11-20", "NeedsReview", Display.Intake.Closed)] // inconsistent dates: closed wins
    public void Intake_status_is_judged_on_official_dates_when_viewed(string? opens, string? closes, string verification, Display.Intake expected)
    {
        Assert.Equal(expected, Display.IntakeStatus(Parse(opens), Parse(closes), verification, Today));
    }

    [Theory]
    [InlineData("2026-12-01", "2027-01-04", "4 January 2027", "Opens 1 Dec 2026")]
    [InlineData("2026-12-01", null, "Not stated in the official source", "Opens 1 Dec 2026")]
    [InlineData("2026-10-01", "2027-01-04", "4 January 2027", "41 days left")] // already open: countdown as before
    public void Deadline_of_an_upcoming_intake_says_when_it_opens(string? opens, string? closes, string label, string detail)
    {
        var (actualLabel, actualDetail, _) = Display.Deadline(Parse(closes), Today, Parse(opens));
        Assert.Equal((label, detail), (actualLabel, actualDetail));
    }

    private static DateOnly? Parse(string? value) => value is null ? null : DateOnly.Parse(value);

    [Theory]
    [InlineData("Eligible", null, Display.ResultGroup.WorthApplying)]
    [InlineData("PotentiallyEligible", "2027-01-04", Display.ResultGroup.WorthApplying)]
    [InlineData("PotentiallyEligible", "2026-10-20", Display.ResultGroup.NotNow)] // closed: never "worth applying"
    [InlineData("Unverified", null, Display.ResultGroup.CheckFirst)]
    [InlineData("Unverified", "2026-06-12", Display.ResultGroup.NotNow)]
    [InlineData("NotEligible", "2027-01-04", Display.ResultGroup.NotNow)]
    public void Results_are_grouped_by_what_the_student_should_do(string classification, string? closes, Display.ResultGroup expected)
    {
        var date = closes is null ? (DateOnly?)null : DateOnly.Parse(closes);
        Assert.Equal(expected, Display.Group(classification, date, Today));
    }

    [Fact]
    public void Relevance_notes_are_told_apart_from_limitations()
    {
        Assert.True(Display.IsRelevanceNote("Not relevant to BS Computer Science at COMSATS: 3 pages skipped before reading: …"));
        Assert.False(Display.IsRelevanceNote("Web search stopped early: the AI search usage limit was reached."));
    }

    [Theory]
    [InlineData("https://www.hec.gov.pk/english/a", "hec.gov.pk")]
    [InlineData("https://lahore.comsats.edu.pk/new/admissions", "lahore.comsats.edu.pk")]
    [InlineData("not a url", "not a url")]
    public void Source_host_is_shown_when_a_page_has_no_title(string url, string expected) =>
        Assert.Equal(expected, Display.Host(url));
}
