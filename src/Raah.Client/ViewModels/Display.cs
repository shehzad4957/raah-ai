namespace Raah.Client.ViewModels;

/// <summary>Human labels and status tones. Colour is never the only signal: every tone is paired with a text label.</summary>
public static class Display
{
    public enum Tone { Positive, Caution, Negative, Neutral }

    public static (string Label, Tone Tone) Classification(string value) => value switch
    {
        "Eligible" => ("Eligible", Tone.Positive),
        "PotentiallyEligible" => ("Potentially eligible", Tone.Caution),
        "NotEligible" => ("Not eligible", Tone.Negative),
        _ => ("Unverified", Tone.Neutral),
    };

    public static (string Label, Tone Tone) Verification(string value) => value switch
    {
        "Verified" => ("Verified against official source", Tone.Positive),
        "NeedsReview" => ("Needs human review", Tone.Caution),
        "RecheckRequired" => ("Recheck required", Tone.Caution),
        "Expired" => ("Expired", Tone.Negative),
        "Rejected" => ("Rejected", Tone.Negative),
        _ => (value, Tone.Neutral),
    };

    public static (string Label, Tone Tone) StepStatus(string value) => value switch
    {
        "Succeeded" => ("Done", Tone.Positive),
        "Failed" => ("Failed", Tone.Negative),
        "Skipped" => ("Skipped", Tone.Neutral),
        _ => ("Running", Tone.Caution),
    };

    public static string RunState(string value) => value switch
    {
        "RequestReceived" => "Waiting to start",
        "ProfileValidation" => "Checking your profile",
        "NeedsInfo" => "More information needed",
        "DiscoveryRunning" => "Searching official sources",
        "ExtractionRunning" => "Reading announcements",
        "VerificationRunning" => "Checking evidence",
        "EligibilityRunning" => "Evaluating eligibility",
        "PlanningRunning" => "Preparing guidance",
        "Completed" => "Completed",
        "NeedsHumanReview" => "Completed — some results need human review",
        "Failed" => "Failed",
        _ => value,
    };

    public static Tone RunTone(string state) => state switch
    {
        "Completed" => Tone.Positive,
        "NeedsHumanReview" or "NeedsInfo" => Tone.Caution,
        "Failed" => Tone.Negative,
        _ => Tone.Neutral,
    };

    public static readonly IReadOnlyList<(string State, string Label)> Stages =
    [
        ("ProfileValidation", "Profile"),
        ("DiscoveryRunning", "Discovery"),
        ("ExtractionRunning", "Extraction"),
        ("VerificationRunning", "Verification"),
        ("EligibilityRunning", "Eligibility"),
        ("PlanningRunning", "Planning"),
    ];

    public static string Agent(string value) => value == "Orchestrator" ? "Orchestrator" : $"{value} Agent";

    public static string ProfileField(string field) => field switch
    {
        "academicRecords" => "your marks or percentage",
        "region" => "your region or domicile",
        "domicile" => "your domicile",
        "dateOfBirth" => "your date of birth",
        "householdMonthlyIncomePkr" => "your household monthly income",
        "desiredDegree" => "the degree you want to study",
        "educationLevel" => "your education level",
        "nationality" => "your nationality",
        "targetUniversity" or "targetInstitution" => "the university you will apply to",
        "educationLevelMismatch" => "a highest qualification that matches your latest result (it is set higher or lower than your results)",
        _ when field.StartsWith("academicRecords[", StringComparison.Ordinal) =>
            $"your {field["academicRecords[".Length..].Split(']')[0]} marks",
        _ => field,
    };

    public enum Intake { Upcoming, Open, Closed, Unknown }

    /// <summary>The one place the client decides whether an intake is open. Judged on the official dates when the result is
    /// viewed (not when the run happened), so an old report never shows a past intake as open. Open needs a stated closing
    /// date that has not passed; without any date the status is Unknown, never assumed open.</summary>
    public static Intake IntakeStatus(DateOnly? opensOn, DateOnly? closesOn, string? verificationStatus, DateOnly today)
    {
        if (verificationStatus == "Expired" || closesOn is { } closes && closes < today)
        {
            return Intake.Closed;
        }

        if (opensOn is { } opens && opens > today)
        {
            return Intake.Upcoming;
        }

        return closesOn is null ? Intake.Unknown : Intake.Open;
    }

    public static (string Label, Tone Tone) IntakeText(Intake intake, DateOnly? opensOn) => intake switch
    {
        Intake.Open => ("Open now", Tone.Positive),
        Intake.Upcoming => ($"Opens {opensOn:d MMM yyyy}", Tone.Caution),
        Intake.Closed => ("Closed", Tone.Negative),
        _ => ("Dates not stated", Tone.Neutral),
    };

    /// <summary>Deadline wording and urgency. Dates are official values; "days left" is simple calendar arithmetic.
    /// For an intake that has not opened yet the detail says when it opens instead of counting down.</summary>
    public static (string Label, string? Detail, Tone Tone) Deadline(DateOnly? closesOn, DateOnly today, DateOnly? opensOn = null)
    {
        var upcoming = opensOn is { } opens && opens > today && (closesOn is null || closesOn >= today);
        if (closesOn is not { } date)
        {
            return ("Not stated in the official source", upcoming ? $"Opens {opensOn:d MMM yyyy}" : null, Tone.Neutral);
        }

        if (upcoming)
        {
            return (date.ToString("d MMMM yyyy"), $"Opens {opensOn:d MMM yyyy}", Tone.Neutral);
        }

        var days = date.DayNumber - today.DayNumber;
        var label = date.ToString("d MMMM yyyy");
        return days switch
        {
            < 0 => (label, "Closed", Tone.Negative),
            0 => (label, "Closes today", Tone.Negative),
            <= 14 => (label, $"{days} day{(days == 1 ? "" : "s")} left", Tone.Negative),
            <= 45 => (label, $"{days} days left", Tone.Caution),
            _ => (label, $"{days} days left", Tone.Positive),
        };
    }

    public enum ResultGroup { WorthApplying, CheckFirst, NotNow }

    /// <summary>What the student should do with a result. Closed opportunities are never "worth applying".</summary>
    public static ResultGroup Group(string classification, DateOnly? closesOn, DateOnly today) =>
        closesOn is { } date && date < today ? ResultGroup.NotNow : classification switch
        {
            "Eligible" or "PotentiallyEligible" => ResultGroup.WorthApplying,
            "Unverified" => ResultGroup.CheckFirst,
            _ => ResultGroup.NotNow,
        };

    public static (string Title, string Description) GroupText(ResultGroup group) => group switch
    {
        ResultGroup.WorthApplying => ("Worth applying", "Your details meet every requirement RAAH could check. Confirm the remaining points on the official source."),
        ResultGroup.CheckFirst => ("Check first", "RAAH could not fully verify these against the official source, so treat them as leads to confirm."),
        _ => ("Not for you right now", "Closed for this intake (watch the official page for the next one), or a requirement is not met."),
    };

    public static string Host(string url) =>
        Uri.TryCreate(url, UriKind.Absolute, out var uri) ? uri.Host.Replace("www.", "", StringComparison.Ordinal) : url;

    /// <summary>Report notes that list what the relevance filter left out, kept apart from search limitations.</summary>
    public static bool IsRelevanceNote(string note) => note.StartsWith("Not relevant to ", StringComparison.Ordinal);

    public static int ClassificationOrder(string value) => value switch
    {
        "Eligible" => 0,
        "PotentiallyEligible" => 1,
        "Unverified" => 2,
        _ => 3,
    };

    public static string ToneClass(Tone tone) => tone switch
    {
        Tone.Positive => "tone-positive",
        Tone.Caution => "tone-caution",
        Tone.Negative => "tone-negative",
        _ => "tone-neutral",
    };
}
