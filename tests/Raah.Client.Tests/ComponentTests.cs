using System.Net;
using System.Text.Json;
using Bunit;
using Microsoft.AspNetCore.Components;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.JSInterop;
using Raah.Client.Components;
using Raah.Client.Interfaces;
using Raah.Client.Pages;
using Raah.Client.Services;
using Raah.Client.State;
using Raah.Client.ViewModels;
using Raah.Contracts.DTOs.Auth;
using Raah.Contracts.DTOs.Profiles;
using Raah.Contracts.DTOs.Runs;

namespace Raah.Client.Tests;

public sealed class ComponentTests : BunitContext
{
    private readonly FakeRunsApi _runs = new();
    private readonly AuthSession _session;

    public ComponentTests()
    {
        var js = new FakeJsRuntime();
        _session = new AuthSession(new TokenStore(js), new PublicHttp(new HttpClient { BaseAddress = new Uri("http://localhost/") }));
        Services.AddSingleton<IJSRuntime>(js);
        Services.AddSingleton(_session);
        Services.AddSingleton<IRunsApi>(_runs);
        Services.AddSingleton<IProfileApi>(new FakeProfileApi());
    }

    private Task SignInAsync() => _session.SignInAsync(Samples.Auth());

    // ---- display rules -------------------------------------------------------------------------------------------

    [Theory]
    [InlineData("Eligible", "Eligible", Display.Tone.Positive)]
    [InlineData("PotentiallyEligible", "Potentially eligible", Display.Tone.Caution)]
    [InlineData("NotEligible", "Not eligible", Display.Tone.Negative)]
    [InlineData("Unverified", "Unverified", Display.Tone.Neutral)]
    public void Classifications_have_a_text_label_and_a_tone(string value, string label, Display.Tone tone) =>
        Assert.Equal((label, tone), Display.Classification(value));

    [Fact]
    public void Status_badge_shows_text_not_only_colour()
    {
        var cut = Render<StatusBadge>(p => p.Add(b => b.Label, "Needs human review").Add(b => b.Tone, Display.Tone.Caution));

        Assert.Contains("Needs human review", cut.Markup);
        Assert.Contains("tone-caution", cut.Find("span.badge").ClassName);
    }

    // ---- execution timeline --------------------------------------------------------------------------------------

    [Fact]
    public void Timeline_pairs_started_and_finished_events_and_shows_running_steps()
    {
        RunStepDto[] steps =
        [
            Samples.Step(1, "ProfileValidation", "Orchestrator", "Started", "validate_profile"),
            Samples.Step(2, "ProfileValidation", "Orchestrator", "Succeeded", "validate_profile", output: "Profile valid"),
            Samples.Step(3, "DiscoveryRunning", "Discovery", "Started", "fetch_official_page", input: "https://www.doecgb.gov.pk/x",
                         startedAt: new DateTime(2026, 11, 23, 12, 0, 5, DateTimeKind.Utc)),
        ];

        var cut = Render<StepTimeline>(p => p.Add(t => t.Steps, steps).Add(t => t.CurrentState, "DiscoveryRunning").Add(t => t.IsTerminal, false));

        var rows = cut.FindAll("li.step");
        Assert.Equal(2, rows.Count);
        Assert.Contains("Done", rows[0].TextContent);
        Assert.Contains("Profile valid", rows[0].TextContent);
        Assert.Contains("Running", rows[1].TextContent);
        Assert.Contains("Discovery Agent", rows[1].TextContent);
        Assert.Contains("stage-done", cut.FindAll("li.stage")[0].ClassName);
        Assert.Contains("stage-active", cut.FindAll("li.stage")[1].ClassName);
        Assert.Contains("stage-pending", cut.FindAll("li.stage")[2].ClassName);
    }

    [Fact]
    public void One_failed_page_fetch_is_not_a_failed_stage_but_an_orchestrator_failure_is()
    {
        RunStepDto[] steps =
        [
            Samples.Step(1, "DiscoveryRunning", "Discovery", "Failed", "fetch_official_page", input: "https://www.doecgb.gov.pk/down"),
            Samples.Step(2, "DiscoveryRunning", "Discovery", "Succeeded", output: "20 candidate sources"),
            Samples.Step(3, "ExtractionRunning", "Orchestrator", "Failed", "timeout"),
        ];

        var cut = Render<StepTimeline>(p => p.Add(t => t.Steps, steps).Add(t => t.CurrentState, "Failed").Add(t => t.IsTerminal, true));

        var stages = cut.FindAll("li.stage");
        Assert.Contains("stage-done", stages[1].ClassName);
        Assert.Contains("stage-failed", stages[2].ClassName);
        Assert.Contains("stage-skipped", stages[3].ClassName);
    }

    // ---- results ---------------------------------------------------------------------------------------------------

    [Fact]
    public void Opportunity_card_shows_evidence_labels_and_honest_unknowns()
    {
        var result = ReportVm.From(JsonSerializer.SerializeToElement(Samples.Report("Completed", [Samples.Result("NEST Scholarships", "PotentiallyEligible")]),
            new JsonSerializerOptions(JsonSerializerDefaults.Web)))!.Results![0];

        var cut = Render<OpportunityCard>(p => p.Add(c => c.Result, result));

        Assert.Contains("Potentially eligible", cut.Markup);
        Assert.Contains("Verified against official source", cut.Markup);
        Assert.Contains("Not stated in the official source", cut.Markup);
        Assert.Contains("“Applicant must be a citizen of Gilgit-Baltistan”", cut.Markup);
        Assert.Contains("https://www.doecgb.gov.pk/nominations/nest-scholarships/criteria", cut.Find("blockquote.evidence a").GetAttribute("href"));
        Assert.Equal(["Official requirement", "Suggestion"], cut.FindAll(".checklist .tag").Select(t => t.TextContent.Trim()));
        Assert.Contains("RAAH does not submit applications.", cut.Markup);
        Assert.Contains("Rule-based summary", cut.Markup);
        Assert.Empty(cut.FindAll(".verification-details"));
        Assert.DoesNotContain("Demo data", cut.Markup);
    }

    [Theory]
    [InlineData(null, null, "Dates not stated")]
    [InlineData(null, "2027-01-04", "Open now")]
    [InlineData("2026-12-01", "2027-01-04", "Opens 1 Dec 2026")]
    [InlineData(null, "2026-11-01", "Closed")]
    public void Opportunity_card_shows_the_intake_status(string? opensOn, string? closesOn, string expected)
    {
        var report = Samples.Report("Completed", [Samples.Result("NEST Scholarships", "PotentiallyEligible", closesOn: closesOn, opensOn: opensOn)]);
        var result = ReportVm.From(JsonSerializer.SerializeToElement(report, new JsonSerializerOptions(JsonSerializerDefaults.Web)))!.Results![0];

        var cut = Render<OpportunityCard>(p => p.Add(c => c.Result, result).Add(c => c.Today, new DateOnly(2026, 11, 24)));

        Assert.Contains(expected, cut.FindAll(".badges *").Select(b => b.TextContent.Trim()));
        if (opensOn is not null)
        {
            Assert.DoesNotContain("days left", cut.Markup); // an intake that has not opened is not counted down
        }
    }

    [Fact]
    public void Unverified_and_demo_records_are_clearly_labelled()
    {
        var report = Samples.Report("NeedsHumanReview", [Samples.Result("GB Scholarship", "Unverified", status: "NeedsReview", origin: "DemoFixture")]);
        var result = ReportVm.From(JsonSerializer.SerializeToElement(report, new JsonSerializerOptions(JsonSerializerDefaults.Web)))!.Results![0];

        var cut = Render<OpportunityCard>(p => p.Add(c => c.Result, result));

        Assert.Contains("Needs human review", cut.Markup);
        Assert.Contains("Demo data — not live", cut.Markup);
        Assert.Contains("value has no supporting passage", cut.Find(".verification-details").TextContent);
    }

    [Fact]
    public async Task Results_page_orders_by_classification_and_shows_missing_information_and_limitations()
    {
        await SignInAsync();
        _runs.Statuses.Enqueue(Samples.Status("Completed", true, [], Samples.Report("Completed",
            [Samples.Result("Zeta Grant", "NotEligible"), Samples.Result("Alpha Nominations", "Eligible"), Samples.Result("Beta Scholarship", "PotentiallyEligible")],
            missing: ["domicile"], notes: ["Web search was not used (Gemini not configured)."])));

        var cut = Render<Results>(p => p.Add(r => r.RunId, Guid.NewGuid()));

        cut.WaitForAssertion(() => Assert.Equal(3, cut.FindAll("article.opportunity").Count));
        Assert.Equal(["Alpha Nominations", "Beta Scholarship", "Zeta Grant"], cut.FindAll("article.opportunity h3").Select(h => h.TextContent));
        Assert.Contains("your domicile", cut.Markup);
        Assert.Contains("Web search was not used", cut.Markup);
        Assert.Contains("3 opportunities checked against official sources", cut.Markup);
    }

    [Fact]
    public async Task Results_page_explains_when_nothing_could_be_confirmed_or_the_run_failed()
    {
        await SignInAsync();
        _runs.Statuses.Enqueue(Samples.Status("Completed", true, [], Samples.Report("Completed", [])));
        var empty = Render<Results>(p => p.Add(r => r.RunId, Guid.NewGuid()));
        empty.WaitForAssertion(() => Assert.Contains("No opportunities could be confirmed", empty.Markup));

        _runs.Statuses.Clear();
        _runs.Statuses.Enqueue(Samples.Status("Failed", true, [], error: "The AI service is currently unavailable."));
        var failed = Render<Results>(p => p.Add(r => r.RunId, Guid.NewGuid()));
        failed.WaitForAssertion(() => Assert.Contains("The AI service is currently unavailable.", failed.Markup));
    }

    // ---- live run page -----------------------------------------------------------------------------------------------

    [Fact]
    public async Task Run_page_polls_incrementally_until_terminal_then_links_to_results()
    {
        await SignInAsync();
        _runs.Statuses.Enqueue(Samples.Status("DiscoveryRunning", false, [Samples.Step(1, "DiscoveryRunning", "Discovery", "Started")]));
        _runs.Statuses.Enqueue(Samples.Status("Completed", true, [Samples.Step(2, "DiscoveryRunning", "Discovery", "Succeeded", output: "20 candidate sources"),
                                                                 Samples.Step(3, "Completed", "Orchestrator", "Succeeded", "finish")],
                                              Samples.Report("Completed", [])));
        var runId = Guid.NewGuid();

        var cut = Render<Run>(p => p.Add(r => r.RunId, runId).Add(r => r.PollInterval, TimeSpan.FromMilliseconds(10)));

        cut.WaitForAssertion(() => Assert.Contains("View results", cut.Markup), TimeSpan.FromSeconds(3));
        Assert.Equal($"runs/{runId}/results", cut.Find("a.btn-primary").GetAttribute("href"));
        Assert.Equal(0, _runs.RequestedAfterSequence[0]);
        Assert.Contains(1, _runs.RequestedAfterSequence); // second poll asked only for steps after the first one
        Assert.Contains("20 candidate sources", cut.Markup);
        Assert.Equal("Completed", cut.Find("h1").TextContent);
    }

    [Fact]
    public async Task Run_page_asks_for_missing_information()
    {
        await SignInAsync();
        _runs.Statuses.Enqueue(Samples.Status("NeedsInfo", true, [], Samples.Report("NeedsInfo", [], missing: ["academicRecords"])));

        var cut = Render<Run>(p => p.Add(r => r.RunId, Guid.NewGuid()));

        cut.WaitForAssertion(() => Assert.Contains("your marks or percentage", cut.Markup));
        Assert.Contains("Update my details", cut.Markup);
    }

    // ---- auth and forms ------------------------------------------------------------------------------------------------

    [Fact]
    public void Protected_pages_redirect_signed_out_users_to_login_with_return_url()
    {
        var nav = Services.GetRequiredService<NavigationManager>();
        nav.NavigateTo("runs");

        Render<Raah.Client.Pages.Runs>();

        Assert.EndsWith("login?returnUrl=runs", nav.Uri);
    }

    [Theory]
    [InlineData(null, "start")]
    [InlineData("runs/abc", "runs/abc")]
    [InlineData("/runs", "runs")]
    [InlineData("https://evil.example", "start")]
    [InlineData("//evil.example", "start")]
    [InlineData("javascript:alert(1)", "start")]
    public void Login_return_url_cannot_leave_the_site(string? returnUrl, string expected) =>
        Assert.Equal(expected, Login.SafeReturnUrl(returnUrl));

    [Fact]
    public void Failed_login_shows_the_servers_generic_message()
    {
        Services.AddSingleton<IAuthApi>(new FakeAuthApi(new ApiResult<AuthResponse>(false, null, "Invalid email or password.",
            ApiResult<AuthResponse>.NoErrors, HttpStatusCode.Unauthorized)));
        var cut = Render<Login>();

        cut.Find("#email").Change("a@b.pk");
        cut.Find("#password").Change("wrong-password");
        cut.Find("form").Submit();

        cut.WaitForAssertion(() => Assert.Contains("Invalid email or password.", cut.Find(".alert").TextContent));
        Assert.False(_session.IsSignedIn);
    }

    [Fact]
    public void Server_field_errors_resolve_to_nested_inputs()
    {
        var model = new UpdateProfileRequest { AcademicRecords = [new AcademicRecordDto { Level = "Intermediate" }] };

        var field = ServerValidation.Resolve(model, "academicRecords[0].obtainedMarks");

        Assert.NotNull(field);
        Assert.Same(model.AcademicRecords[0], field!.Value.Model);
        Assert.Equal(nameof(AcademicRecordDto.ObtainedMarks), field.Value.FieldName);
        Assert.Null(ServerValidation.Resolve(model, "academicRecords[3].obtainedMarks"));
        Assert.Equal("EducationLevel", ServerValidation.Resolve(model, "educationLevel")!.Value.FieldName);
    }
}
