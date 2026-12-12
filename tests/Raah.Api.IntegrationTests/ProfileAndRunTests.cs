using System.Net;
using System.Net.Http.Json;
using System.Text;
using System.Text.Json;
using Microsoft.AspNetCore.Hosting;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Raah.Api.IntegrationTests.Infrastructure;
using Raah.Domain.Entities;
using Raah.Domain.Enums;
using Raah.Infrastructure.Persistence;
using Raah.Infrastructure.Runs;

namespace Raah.Api.IntegrationTests;

[Collection(ApiCollection.Name)]
public sealed class ProfileAndRunTests(RaahApiFactory factory)
{
    private static readonly JsonSerializerOptions Camel = new(JsonSerializerDefaults.Web);
    private const string SourceUrl = "https://www.doecgb.gov.pk/nominations/nest-scholarships/criteria";

    private static readonly object DemoProfile = new
    {
        region = "Gilgit-Baltistan", district = "Ghanche", domicile = "Ghanche", nationality = "Pakistani", educationLevel = "Intermediate",
        desiredDegree = "BS Computer Science", householdMonthlyIncomePkr = 50000,
        academicRecords = new[] { new { level = "Intermediate", obtainedMarks = 814, totalMarks = 1100 } },
    };

    // ---- profile --------------------------------------------------------------------------------------------------

    [Fact]
    public async Task Profile_is_private_saved_and_validated()
    {
        var amina = await TestUsers.SignedInClientAsync(factory);
        var bilal = await TestUsers.SignedInClientAsync(factory);

        Assert.Equal(JsonValueKind.Null, (await (await amina.GetAsync("/api/v1/profile")).ReadAsync()).GetProperty("data").ValueKind);
        var saved = await amina.PutAsJsonAsync("/api/v1/profile", DemoProfile);
        Assert.Equal(HttpStatusCode.OK, saved.StatusCode);

        var profile = (await (await amina.GetAsync("/api/v1/profile")).ReadAsync()).GetProperty("data");
        Assert.Equal("Ghanche", profile.GetProperty("district").GetString());
        Assert.Equal(814, profile.GetProperty("academicRecords")[0].GetProperty("obtainedMarks").GetInt32());
        Assert.Equal(JsonValueKind.Null, (await (await bilal.GetAsync("/api/v1/profile")).ReadAsync()).GetProperty("data").ValueKind);
    }

    [Fact]
    public async Task Invalid_profiles_are_rejected_with_field_errors()
    {
        var client = await TestUsers.SignedInClientAsync(factory);

        var response = await client.PutAsJsonAsync("/api/v1/profile", new
        {
            educationLevel = "FSc",
            academicRecords = new object[]
            {
                new { level = "Intermediate", obtainedMarks = 1200, totalMarks = 1100 },
                new { level = "Bachelors", cgpa = 3.2 },
            },
        });

        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        var keys = (await response.ReadAsync()).GetProperty("data").EnumerateObject().Select(p => p.Name).ToList();
        Assert.Contains("educationLevel", keys);
        Assert.Contains("academicRecords[0].obtainedMarks", keys); // obtained above total
        Assert.Contains("academicRecords[1].cgpa", keys);          // CGPA without a scale
    }

    [Theory]
    [InlineData("Bachelors")] // the real 2026-11-24 case: planning a BS, only an Intermediate result
    [InlineData("Matric")]
    public async Task Education_level_that_contradicts_the_results_is_rejected(string level)
    {
        var client = await TestUsers.SignedInClientAsync(factory);

        var response = await client.PutAsJsonAsync("/api/v1/profile", new
        {
            region = "Gilgit-Baltistan", educationLevel = level, desiredDegree = "BS Computer Science",
            academicRecords = new[] { new { level = "Matric", obtainedMarks = 900, totalMarks = 1100 }, new { level = "Intermediate", obtainedMarks = 775, totalMarks = 1100 } },
        });

        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        var errors = (await response.ReadAsync()).GetProperty("data");
        Assert.Contains("Intermediate", errors.GetProperty("educationLevel")[0].GetString());
    }

    [Fact]
    public async Task Target_institution_is_saved_and_sent_to_the_ai_service()
    {
        var label = $"target-{Guid.NewGuid():N}"[..20];
        factory.AiService.Script = request => HappyStream(request, label);
        var client = await TestUsers.SignedInClientAsync(factory);
        var saved = await client.PutAsJsonAsync("/api/v1/profile", new
        {
            region = "Gilgit-Baltistan", educationLevel = "Intermediate", desiredDegree = "BS Computer Science", targetInstitution = "  COMSATS ",
            academicRecords = new[] { new { level = "Intermediate", obtainedMarks = 775, totalMarks = 1100 } },
        });
        Assert.Equal(HttpStatusCode.OK, saved.StatusCode);
        Assert.Equal("COMSATS", (await (await client.GetAsync("/api/v1/profile")).ReadAsync()).GetProperty("data")
            .GetProperty("targetInstitution").GetString());

        var start = await client.PostAsJsonAsync("/api/v1/runs", new { aiProcessingConsent = true });
        var runId = (await start.ReadAsync()).GetProperty("data").GetProperty("runId").GetGuid();
        await PollUntilTerminalAsync(client, runId);

        var sent = factory.AiService.Requests.Last(r => r.RootElement.GetProperty("runId").GetString() == runId.ToString()).RootElement;
        Assert.Equal("COMSATS", sent.GetProperty("profile").GetProperty("targetInstitution").GetString());
    }

    // ---- runs -----------------------------------------------------------------------------------------------------

    [Fact]
    public async Task Runs_require_consent_and_some_profile_information()
    {
        var client = await TestUsers.SignedInClientAsync(factory);

        Assert.Equal(HttpStatusCode.BadRequest, (await client.PostAsJsonAsync("/api/v1/runs", new { aiProcessingConsent = false })).StatusCode);
        Assert.Equal(HttpStatusCode.UnprocessableEntity, (await client.PostAsJsonAsync("/api/v1/runs", new { aiProcessingConsent = true })).StatusCode);
        Assert.Equal(HttpStatusCode.Unauthorized, (await factory.CreateClient().PostAsJsonAsync("/api/v1/runs", new { aiProcessingConsent = true })).StatusCode);
    }

    [Fact]
    public async Task Completed_run_streams_steps_and_persists_evidence_backed_results()
    {
        var label = $"unlabelled-{Guid.NewGuid():N}"[..20];
        factory.AiService.Script = request => HappyStream(request, label);
        var client = await TestUsers.SignedInClientAsync(factory);
        await client.PutAsJsonAsync("/api/v1/profile", DemoProfile);

        var start = await client.PostAsJsonAsync("/api/v1/runs", new { aiProcessingConsent = true, requestText = "Find scholarships for BS CS" });
        Assert.Equal(HttpStatusCode.Accepted, start.StatusCode);
        var runId = (await start.ReadAsync()).GetProperty("data").GetProperty("runId").GetGuid();

        var status = await PollUntilTerminalAsync(client, runId);

        Assert.Equal("Completed", status.GetProperty("state").GetString());
        Assert.Equal([1, 2, 3], status.GetProperty("steps").EnumerateArray().Select(s => s.GetProperty("sequence").GetInt32()));
        Assert.Equal("PotentiallyEligible", status.GetProperty("report").GetProperty("results")[0].GetProperty("evaluation")
            .GetProperty("classification").GetString());
        var later = (await (await client.GetAsync($"/api/v1/runs/{runId}?afterSequence=2")).ReadAsync()).GetProperty("data");
        Assert.Single(later.GetProperty("steps").EnumerateArray());

        var sent = factory.AiService.Requests.Last(r => r.RootElement.GetProperty("runId").GetString() == runId.ToString()).RootElement;
        Assert.Equal("Intermediate", sent.GetProperty("profile").GetProperty("educationLevel").GetString());
        Assert.False(sent.GetProperty("profile").TryGetProperty("fullName", out _));
        Assert.True(sent.GetProperty("aiProcessingConsent").GetBoolean());

        await using var scope = factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<RaahDbContext>();
        var cycle = await db.OpportunityCycles.Include(c => c.Opportunity).Include(c => c.Requirements).Include(c => c.Evidence)
            .Include(c => c.Sources).Include(c => c.VerificationResults).SingleAsync(c => c.CycleLabel == label);
        Assert.Equal("NEST Scholarships", cycle.Opportunity.Name);
        Assert.Null(cycle.Opportunity.OpportunityType);
        Assert.Equal(VerificationStatus.Verified, cycle.VerificationStatus);
        Assert.Equal(4, cycle.Requirements.Count); // And root + Domicile + MinPercentage + Other
        var domicile = cycle.Requirements.Single(r => r.ConditionType == ConditionType.Domicile);
        Assert.NotNull(domicile.EvidenceId);
        Assert.Contains(cycle.Evidence, e => e.Passage == "Applicant must be a citizen of Gilgit-Baltistan");
        Assert.Single(cycle.Sources);
        Assert.Single(cycle.VerificationResults);

        var evaluation = await db.EligibilityEvaluations.Include(e => e.Plan!).ThenInclude(p => p.Tasks).SingleAsync(e => e.ExecutionId == runId);
        Assert.Equal(EligibilityClassification.PotentiallyEligible, evaluation.Classification);
        Assert.Equal("ai", evaluation.Plan!.SummarySource);
        Assert.Equal(2, evaluation.Plan.Tasks.Count);
        Assert.NotNull(evaluation.Plan.Tasks.Single(t => t.Origin == TaskOrigin.Official).EvidenceId);
    }

    [Fact]
    public async Task Second_run_reuses_recent_records_and_never_duplicates_the_cycle()
    {
        var label = $"unlabelled-{Guid.NewGuid():N}"[..20];
        factory.AiService.Script = request => HappyStream(request, label);
        var client = await TestUsers.SignedInClientAsync(factory);
        await client.PutAsJsonAsync("/api/v1/profile", DemoProfile);

        await PollUntilTerminalAsync(client, await StartAsync(client));
        var second = await StartAsync(client);
        await PollUntilTerminalAsync(client, second);

        var sent = factory.AiService.Requests.Last(r => r.RootElement.GetProperty("runId").GetString() == second.ToString()).RootElement;
        Assert.Contains(sent.GetProperty("cachedRecords").EnumerateArray(), r => r.GetProperty("cycle").GetProperty("cycleLabel").GetString() == label);

        await using var scope = factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<RaahDbContext>();
        var cycles = await db.OpportunityCycles.Include(c => c.VerificationResults).Where(c => c.CycleLabel == label).ToListAsync();
        Assert.Single(cycles);
        Assert.Equal(2, cycles[0].VerificationResults.Count);
    }

    [Fact]
    public async Task Runs_are_visible_only_to_their_owner()
    {
        factory.AiService.Script = request => HappyStream(request, $"unlabelled-{Guid.NewGuid():N}"[..20]);
        var owner = await TestUsers.SignedInClientAsync(factory);
        await owner.PutAsJsonAsync("/api/v1/profile", DemoProfile);
        var runId = await StartAsync(owner);
        var stranger = await TestUsers.SignedInClientAsync(factory);

        Assert.Equal(HttpStatusCode.NotFound, (await stranger.GetAsync($"/api/v1/runs/{runId}")).StatusCode);
        var list = (await (await owner.GetAsync("/api/v1/runs")).ReadAsync()).GetProperty("data");
        Assert.Contains(list.GetProperty("items").EnumerateArray(), r => r.GetProperty("runId").GetGuid() == runId);
        Assert.Empty((await (await stranger.GetAsync("/api/v1/runs")).ReadAsync()).GetProperty("data").GetProperty("items").EnumerateArray());
    }

    [Theory]
    [InlineData("error", "The run failed unexpectedly.")]
    [InlineData("no-report", "The AI service ended the run without a report.")]
    public async Task Failed_streams_mark_the_run_failed_and_keep_its_steps(string mode, string expectedError)
    {
        factory.AiService.Script = request =>
        {
            var runId = request.RootElement.GetProperty("runId").GetString()!;
            var lines = new List<string> { Step(1, "DiscoveryRunning", "Discovery", "Started") };
            if (mode == "error")
            {
                lines.Add(JsonSerializer.Serialize(new { type = "error", message = "The run failed unexpectedly." }));
            }

            return lines;
        };
        var client = await TestUsers.SignedInClientAsync(factory);
        await client.PutAsJsonAsync("/api/v1/profile", DemoProfile);

        var status = await PollUntilTerminalAsync(client, await StartAsync(client));

        Assert.Equal("Failed", status.GetProperty("state").GetString());
        Assert.Equal(expectedError, status.GetProperty("error").GetString());
        Assert.Single(status.GetProperty("steps").EnumerateArray());
        Assert.Equal(JsonValueKind.Null, status.GetProperty("report").ValueKind);
    }

    [Fact]
    public async Task Unexpected_errors_while_processing_mark_the_run_failed_instead_of_leaving_it_running()
    {
        factory.AiService.Script = _ => throw new NotSupportedException("unexpected bug");
        var client = await TestUsers.SignedInClientAsync(factory);
        await client.PutAsJsonAsync("/api/v1/profile", DemoProfile);

        var status = await PollUntilTerminalAsync(client, await StartAsync(client));

        Assert.Equal("Failed", status.GetProperty("state").GetString());
        Assert.Equal("The run failed unexpectedly. Please try again.", status.GetProperty("error").GetString());
        Assert.DoesNotContain("unexpected bug", status.GetRawText()); // internal details stay in the server log
    }

    [Fact]
    public async Task Contact_details_in_request_text_are_redacted_before_storage_and_sending()
    {
        factory.AiService.Script = request => HappyStream(request, $"unlabelled-{Guid.NewGuid():N}"[..20]);
        var client = await TestUsers.SignedInClientAsync(factory);

        var runId = (await (await client.PostAsJsonAsync("/api/v1/runs", new
        {
            aiProcessingConsent = true,
            requestText = "I am from Ghanche, 814/1100 in FSc. Email me at amina@example.pk or call +92 300 1234567",
        })).ReadAsync()).GetProperty("data").GetProperty("runId").GetGuid();
        await PollUntilTerminalAsync(client, runId);

        var sent = factory.AiService.Requests.Last(r => r.RootElement.GetProperty("runId").GetString() == runId.ToString())
            .RootElement.GetProperty("requestText").GetString()!;
        Assert.Contains("814/1100", sent);
        Assert.DoesNotContain("amina@example.pk", sent);
        Assert.DoesNotContain("1234567", sent);
        Assert.Contains("[email removed]", sent);
        Assert.Contains("[phone removed]", sent);
    }

    [Fact]
    public async Task Run_starts_are_rate_limited_per_user()
    {
        using var limited = factory.WithWebHostBuilder(b => b.UseSetting("RateLimiting:RunsPermitLimit", "1"));
        factory.AiService.Script = request => HappyStream(request, $"unlabelled-{Guid.NewGuid():N}"[..20]);
        var client = await TestUsers.SignedInClientAsync(limited);
        await client.PutAsJsonAsync("/api/v1/profile", DemoProfile);

        Assert.Equal(HttpStatusCode.Accepted, (await client.PostAsJsonAsync("/api/v1/runs", new { aiProcessingConsent = true })).StatusCode);
        Assert.Equal(HttpStatusCode.TooManyRequests, (await client.PostAsJsonAsync("/api/v1/runs", new { aiProcessingConsent = true })).StatusCode);
    }

    [Fact]
    public async Task Runs_abandoned_by_a_previous_process_are_marked_failed()
    {
        await using var scope = factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<RaahDbContext>();
        var user = new User { FullName = "Recovery", Email = $"r-{Guid.NewGuid():N}@example.test", PasswordHash = "x" };
        db.Users.Add(user);
        await db.SaveChangesAsync();
        var run = new AgentExecution { Id = Guid.NewGuid(), UserId = user.Id, State = WorkflowState.ExtractionRunning,
            CreatedAt = DateTime.UtcNow.AddHours(-1) };
        db.AgentExecutions.Add(run);
        await db.SaveChangesAsync();

        var worker = factory.Services.GetServices<IHostedService>().OfType<RunWorker>().Single();
        await worker.RecoverAbandonedRunsAsync(CancellationToken.None);

        await db.Entry(run).ReloadAsync();
        Assert.Equal(WorkflowState.Failed, run.State);
        Assert.Contains("server restart", run.Error);
    }

    // ---- Gate 2c: provenance when an official page changes (D-045) -----------------------------------------------------

    private async Task<(HttpClient Client, string Label)> StoredCycleAsync(Reading first)
    {
        var label = $"Intake {Guid.NewGuid():N}"[..20]; // a stated cycle label: a later reading of the page keeps it
        factory.AiService.Script = request => HappyStream(request, label, first);
        var client = await TestUsers.SignedInClientAsync(factory);
        await client.PutAsJsonAsync("/api/v1/profile", DemoProfile);
        await PollUntilTerminalAsync(client, await StartAsync(client));
        return (client, label);
    }

    private async Task<(Guid RunId, JsonElement Status)> ReadAgainAsync(HttpClient client, string label, Reading reading)
    {
        factory.AiService.Script = request => HappyStream(request, label, reading);
        var runId = await StartAsync(client);
        return (runId, await PollUntilTerminalAsync(client, runId));
    }

    private async Task<OpportunityCycle> CycleAsync(string label)
    {
        await using var scope = factory.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<RaahDbContext>();
        return await db.OpportunityCycles.AsNoTracking().Include(c => c.Requirements).Include(c => c.VerificationResults)
            .Include(c => c.Revisions).Include(c => c.Evidence).SingleAsync(c => c.CycleLabel == label);
    }

    private static readonly Reading Changed = new(MinPercentage: 60.0, ClosesOn: "2027-01-31", ContentHash: new string('b', 64),
                                                 PromptVersion: "extraction.v3");

    [Fact]
    public async Task Changed_official_details_are_kept_as_a_revision_and_never_overwrite_the_stored_cycle()
    {
        var (client, label) = await StoredCycleAsync(new Reading(ContentHash: new string('a', 64)));

        var (runId, status) = await ReadAgainAsync(client, label, Changed);

        var cycle = await CycleAsync(label);
        Assert.Contains("\"value\":50", cycle.Requirements.Single(r => r.ConditionType == ConditionType.MinPercentage).ValueJson);
        Assert.Null(cycle.ClosesOn); // the stored cycle is unchanged
        Assert.Equal(VerificationStatus.NeedsReview, cycle.VerificationStatus);
        var latest = cycle.VerificationResults.OrderBy(v => v.CheckedAt).Last();
        Assert.Equal(VerificationStatus.NeedsReview, latest.Status);
        Assert.Contains("kept as a revision for review", latest.ConflictsJson);

        var revision = Assert.Single(cycle.Revisions);
        Assert.Equal(CycleRevisionStatus.PendingReview, revision.Status);
        Assert.Equal(runId, revision.FirstSeenInExecutionId);
        Assert.True(revision.SourceContentChanged);
        Assert.Equal("extraction.v3", revision.PromptVersion);
        Assert.Contains("2027-01-31", revision.FactsJson);
        var changes = JsonSerializer.Deserialize<List<string>>(revision.ChangesJson)!;
        Assert.Contains("closing date: not stated -> 2027-01-31", changes);
        Assert.Contains(changes, c => c.StartsWith("requirement no longer stated: MinPercentage Gte", StringComparison.Ordinal) && c.Contains("value:50"));
        Assert.Contains(changes, c => c.StartsWith("requirement added: MinPercentage Gte", StringComparison.Ordinal) && c.Contains("value:60"));

        var notes = status.GetProperty("report").GetProperty("notes").EnumerateArray().Select(n => n.GetString()!).ToList();
        Assert.Contains("Web search was not used.", notes); // the AI service's own notes are kept
        Assert.Contains(notes, n => n.StartsWith("NEST Scholarships: the official source now states different details", StringComparison.Ordinal)
                                    && n.Contains("closing date: not stated -> 2027-01-31"));
    }

    [Fact]
    public async Task The_same_changed_version_seen_again_is_counted_not_duplicated()
    {
        var (client, label) = await StoredCycleAsync(new Reading());

        await ReadAgainAsync(client, label, Changed);
        await ReadAgainAsync(client, label, Changed);

        var revision = Assert.Single((await CycleAsync(label)).Revisions);
        Assert.Equal(2, revision.TimesSeen);
        Assert.True(revision.LastSeenAt >= revision.FirstSeenAt);
        Assert.False(revision.SourceContentChanged); // the first reading stored no page fingerprint: change unknown, not assumed
    }

    [Fact]
    public async Task Same_facts_in_other_wording_case_or_order_are_not_a_change()
    {
        var (client, label) = await StoredCycleAsync(new Reading());

        var (_, status) = await ReadAgainAsync(client, label, new Reading(Reworded: true));

        var cycle = await CycleAsync(label);
        Assert.Empty(cycle.Revisions);
        Assert.Equal(VerificationStatus.Verified, cycle.VerificationStatus);
        Assert.DoesNotContain(status.GetProperty("report").GetProperty("notes").EnumerateArray(),
            n => n.GetString()!.Contains("now states different details"));
    }

    [Fact]
    public async Task A_revision_already_reviewed_is_not_flagged_again()
    {
        var (client, label) = await StoredCycleAsync(new Reading());
        await ReadAgainAsync(client, label, Changed);
        await using (var scope = factory.Services.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<RaahDbContext>();
            var stored = await db.CycleRevisions.SingleAsync(r => r.Cycle.CycleLabel == label);
            stored.Status = CycleRevisionStatus.Rejected; // a reviewer dismissed it (review workflow is a later gate)
            await db.SaveChangesAsync();
        }

        await ReadAgainAsync(client, label, Changed);

        var cycle = await CycleAsync(label);
        Assert.Equal(VerificationStatus.Verified, cycle.VerificationStatus);
        Assert.Equal(2, Assert.Single(cycle.Revisions).TimesSeen);
    }

    [Theory]
    [InlineData("Verified", true)]
    [InlineData("NeedsReview", false)]
    public async Task Evidence_records_its_prompt_version_and_verification_time(string verification, bool verified)
    {
        var (_, label) = await StoredCycleAsync(new Reading(PromptVersion: "extraction.v3", Status: verification));

        var evidence = (await CycleAsync(label)).Evidence;

        Assert.NotEmpty(evidence);
        Assert.All(evidence, e => Assert.Equal("extraction.v3", e.PromptVersion));
        Assert.All(evidence, e => Assert.Equal(verified, e.VerifiedAt is not null));
    }

    // ---- Gate 2d: reuse recent readings from every successful run, not only the latest (D-046) -------------------------

    [Fact]
    public async Task Cached_records_come_from_earlier_runs_with_the_newest_reading_per_cycle_and_no_student_data()
    {
        var (client, first) = await StoredCycleAsync(new Reading());
        var second = $"Intake {Guid.NewGuid():N}"[..20];
        await ReadAgainAsync(client, second, new Reading());   // a later run that reads a different intake
        await ReadAgainAsync(client, first, Changed);          // the first intake read again, with new facts

        var (runId, _) = await ReadAgainAsync(client, first, new Reading());

        var cached = SentCachedRecords(runId);
        var firstRecords = cached.Where(r => Label(r) == first).ToList();
        Assert.Single(firstRecords);                           // once per cycle
        Assert.Equal("2027-01-31", firstRecords[0].GetProperty("cycle").GetProperty("closesOn").GetString()); // newest reading
        Assert.Contains(cached, r => Label(r) == second);       // before Gate 2d only the latest run's records were sent
        Assert.True(cached.Count <= RunProcessor.MaxCachedRecords);
        var json = string.Join("", cached.Select(r => r.GetRawText()));
        Assert.DoesNotContain("profileUsed", json);
        Assert.DoesNotContain("fullName", json);
        Assert.DoesNotContain("@example.test", json);
        Assert.DoesNotContain("Test Student", json);
    }

    [Fact]
    public async Task Rejected_cycles_are_not_offered_for_reuse()
    {
        var (client, label) = await StoredCycleAsync(new Reading());
        await using (var scope = factory.Services.CreateAsyncScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<RaahDbContext>();
            (await db.OpportunityCycles.SingleAsync(c => c.CycleLabel == label)).VerificationStatus = VerificationStatus.Rejected;
            await db.SaveChangesAsync();
        }

        var runId = await StartAsync(client);
        await PollUntilTerminalAsync(client, runId);

        Assert.DoesNotContain(SentCachedRecords(runId), r => Label(r) == label);
    }

    [Fact]
    public void Latest_reading_per_cycle_is_chosen_newest_first_and_capped()
    {
        var day = new DateTime(2026, 12, 1, 0, 0, 0, DateTimeKind.Utc);
        var a = Guid.NewGuid();
        var b = Guid.NewGuid();
        var c = Guid.NewGuid();
        RunProcessor.CycleReading Reading(Guid cycle, int dayOffset) => new(cycle, Guid.NewGuid(), day.AddDays(dayOffset), "slug", cycle.ToString());

        var chosen = RunProcessor.LatestReadingPerCycle([Reading(a, 0), Reading(a, 3), Reading(b, 2), Reading(c, 1)], limit: 2);

        Assert.Equal([(a, day.AddDays(3)), (b, day.AddDays(2))], chosen.Select(r => (r.CycleId, r.CompletedAt)));
    }

    private List<JsonElement> SentCachedRecords(Guid runId) =>
        factory.AiService.Requests.Last(r => r.RootElement.GetProperty("runId").GetString() == runId.ToString())
            .RootElement.GetProperty("cachedRecords").EnumerateArray().ToList();

    private static string? Label(JsonElement record) => record.GetProperty("cycle").GetProperty("cycleLabel").GetString();

    // ---- helpers --------------------------------------------------------------------------------------------------

    private static async Task<Guid> StartAsync(HttpClient client)
    {
        var response = await client.PostAsJsonAsync("/api/v1/runs", new { aiProcessingConsent = true });
        Assert.Equal(HttpStatusCode.Accepted, response.StatusCode);
        return (await response.ReadAsync()).GetProperty("data").GetProperty("runId").GetGuid();
    }

    private static async Task<JsonElement> PollUntilTerminalAsync(HttpClient client, Guid runId)
    {
        for (var i = 0; i < 100; i++)
        {
            var data = (await (await client.GetAsync($"/api/v1/runs/{runId}")).ReadAsync()).GetProperty("data");
            if (data.GetProperty("isTerminal").GetBoolean())
            {
                return data;
            }

            await Task.Delay(100);
        }

        throw new TimeoutException($"run {runId} did not finish");
    }

    /// <summary>A distinct source per test (the URL hash is unique in the database), so tests never share a page's fingerprint.</summary>
    private static string UrlHashFor(string label) => Convert.ToHexStringLower(System.Security.Cryptography.SHA256.HashData(Encoding.UTF8.GetBytes(label)));

    private static string Step(int sequence, string state, string agent, string status) => JsonSerializer.Serialize(new
    {
        type = "step",
        data = new { sequence, state, agent, tool = (string?)null, status, startedAt = DateTime.UtcNow, durationMs = 5, sourceUrls = new[] { SourceUrl } },
    }, Camel);

    /// <summary>Optional overrides describe a later reading of the same cycle (Gate 2c): different facts, different wording or
    /// order (same facts), a changed page fingerprint, the extraction prompt version or a verification status.</summary>
    private sealed record Reading(double MinPercentage = 50.0, string? ClosesOn = null, string? ContentHash = null, string? PromptVersion = null,
                                  bool Reworded = false, string Status = "Verified");

    private static IEnumerable<string> HappyStream(JsonDocument request, string label) => HappyStream(request, label, new Reading());

    private static IEnumerable<string> HappyStream(JsonDocument request, string label, Reading reading)
    {
        var runId = request.RootElement.GetProperty("runId").GetString()!;
        yield return Step(1, "DiscoveryRunning", "Discovery", "Started");
        yield return Step(2, "DiscoveryRunning", "Discovery", "Succeeded");
        yield return Step(3, "Completed", "Orchestrator", "Succeeded");

        var evidence = new { sourceUrl = SourceUrl, passage = "Applicant must be a citizen of Gilgit-Baltistan", locator = "NEST Scholarships Criteria" };
        var report = new
        {
            runId,
            state = "Completed",
            results = new[]
            {
                new
                {
                    record = new
                    {
                        slug = "doec-gb-nest-scholarships", name = "NEST Scholarships", sponsor = "Directorate of Education (Colleges) Gilgit-Baltistan",
                        opportunityType = (string?)null, country = "Pakistan",
                        cycle = new
                        {
                            cycleLabel = label, targetLevel = (string?)null, opensOn = (string?)null, closesOn = reading.ClosesOn, applicationUrl = (string?)null,
                            procedure = Array.Empty<string>(),
                            requiredDocuments = new[] { new { name = "Attested certificates", evidence } },
                            requirements = new
                            {
                                nodeType = "And", isMandatory = true, description = (string?)null,
                                children = new object[]
                                {
                                    new { nodeType = "Condition", conditionType = "Domicile", @operator = "In",
                                          value = new { kind = "text_set", values = new[] { reading.Reworded ? "gilgit-baltistan " : "Gilgit-Baltistan" } },
                                          description = reading.Reworded ? "Must hold GB citizenship" : "Applicant must be a citizen of Gilgit-Baltistan",
                                          isMandatory = true, evidence },
                                    new { nodeType = "Condition", conditionType = "MinPercentage", @operator = "Gte",
                                          value = new { kind = "number", value = reading.MinPercentage, unit = "percent" },
                                          description = "50% Marks in HSSC", isMandatory = true, evidence = (object?)null },
                                    new { nodeType = "Condition", conditionType = "Other", @operator = (string?)null, value = (object?)null,
                                          description = "University criteria apply", isMandatory = true, evidence = (object?)null },
                                }.ReversedIf(reading.Reworded),
                            },
                            dataOrigin = "Live",
                            verification = new { status = reading.Status, checks = Array.Empty<object>(), conflicts = Array.Empty<string>(), checkedAt = DateTime.UtcNow },
                            extractionPromptVersion = reading.PromptVersion,
                        },
                        sources = new[]
                        {
                            new { url = SourceUrl, urlHash = UrlHashFor(label), domain = "www.doecgb.gov.pk",
                                  title = "NEST Scholarships Criteria", contentType = "text/html", contentHash = reading.ContentHash,
                                  publishedOn = (string?)null, retrievedAt = DateTime.UtcNow, reachable = true, failureReason = (string?)null },
                        },
                    },
                    evaluation = new
                    {
                        opportunitySlug = "doec-gb-nest-scholarships", cycleLabel = label, classification = "PotentiallyEligible",
                        matched = Array.Empty<object>(), failed = Array.Empty<object>(), missing = Array.Empty<object>(),
                        missingProfileFields = Array.Empty<string>(), explanation = "2 met; 1 to confirm.", engineVersion = "1.0.0",
                    },
                    plan = new
                    {
                        summary = "Confirm the university criteria.", summarySource = "ai", officialApplicationUrl = (string?)null, deadline = (string?)null,
                        tasks = new object[]
                        {
                            new { title = "Prepare: Attested certificates", detail = (string?)null, dueOn = (string?)null, origin = "Official", evidence },
                            new { title = "Find the application deadline on the official page", detail = (string?)null, dueOn = (string?)null,
                                  origin = "Suggested", evidence = (object?)null },
                        },
                    },
                },
            },
            missingProfileFields = Array.Empty<string>(),
            notes = new[] { "Web search was not used." },
        };
        yield return JsonSerializer.Serialize(new { type = "report", data = report }, Camel);
    }
}

internal static class ReadingOrder
{
    /// <summary>The same requirements in reverse order: a reading that differs only in order must not count as a change.</summary>
    public static object[] ReversedIf(this object[] items, bool reverse) => reverse ? items.Reverse().ToArray() : items;
}
