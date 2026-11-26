using System.ComponentModel.DataAnnotations;

namespace Raah.Contracts.DTOs.Profiles;

/// <summary>Education levels accepted by the API (identical to the server-side enum names).</summary>
public static class EducationLevels
{
    public static readonly IReadOnlyList<string> All = ["Matric", "Intermediate", "Diploma", "Bachelors", "Masters", "MPhil", "PhD"];

    /// <summary>Position in <see cref="All"/> (lowest first), or -1 for an unknown or empty value.</summary>
    public static int Rank(string? level)
    {
        for (var i = 0; i < All.Count; i++)
        {
            if (All[i] == level)
            {
                return i;
            }
        }

        return -1;
    }
}

public sealed class AcademicRecordDto : IValidatableObject
{
    public IEnumerable<ValidationResult> Validate(ValidationContext validationContext)
    {
        if (ObtainedMarks.HasValue != TotalMarks.HasValue)
        {
            yield return new ValidationResult("Obtained and total marks must be provided together.", [nameof(ObtainedMarks)]);
        }
        else if (ObtainedMarks > TotalMarks)
        {
            yield return new ValidationResult("Obtained marks cannot exceed total marks.", [nameof(ObtainedMarks)]);
        }

        if (Cgpa.HasValue && (!CgpaScale.HasValue || Cgpa > CgpaScale))
        {
            yield return new ValidationResult("CGPA requires a CGPA scale and cannot exceed it.", [nameof(Cgpa)]);
        }
    }

    [Required, AllowedValues("Matric", "Intermediate", "Diploma", "Bachelors", "Masters", "MPhil", "PhD")]
    public string Level { get; set; } = string.Empty;

    [StringLength(150)]
    public string? Board { get; set; }

    [Range(1950, 2100)]
    public int? PassingYear { get; set; }

    [Range(0, 100_000)]
    public int? ObtainedMarks { get; set; }

    [Range(1, 100_000)]
    public int? TotalMarks { get; set; }

    [Range(0, 100)]
    public decimal? Percentage { get; set; }

    [Range(0, 10)]
    public decimal? Cgpa { get; set; }

    [Range(1, 10)]
    public decimal? CgpaScale { get; set; }
}

public sealed class UpdateProfileRequest : IValidatableObject
{
    public IEnumerable<ValidationResult> Validate(ValidationContext validationContext)
    {
        if (AcademicRecords.GroupBy(r => r.Level).Any(g => g.Count() > 1))
        {
            yield return new ValidationResult("Only one record per education level is allowed.", [nameof(AcademicRecords)]);
        }

        if (DateOfBirth > DateOnly.FromDateTime(DateTime.UtcNow))
        {
            yield return new ValidationResult("Date of birth cannot be in the future.", [nameof(DateOfBirth)]);
        }

        // The education level is the highest qualification already passed; it must agree with the results entered.
        // ('Bachelors' with only an Intermediate result would be evaluated as a graduate: a false-eligible risk.)
        var highest = AcademicRecords.Select(r => EducationLevels.Rank(r.Level)).DefaultIfEmpty(-1).Max();
        if (EducationLevel is not null && highest >= 0 && EducationLevels.Rank(EducationLevel) != highest)
        {
            yield return new ValidationResult(
                $"Your highest qualification passed must match your latest result ({EducationLevels.All[highest]}). " +
                "Put the degree you want to start in 'Degree you want to study'.",
                [nameof(EducationLevel)]);
        }
    }

    [StringLength(100)] public string? Region { get; set; }
    [StringLength(100)] public string? District { get; set; }
    [StringLength(100)] public string? Domicile { get; set; }
    [StringLength(60)] public string? Nationality { get; set; }

    [AllowedValues(null, "Matric", "Intermediate", "Diploma", "Bachelors", "Masters", "MPhil", "PhD")]
    public string? EducationLevel { get; set; }

    [StringLength(200)] public string? DesiredDegree { get; set; }

    /// <summary>University the student wants to apply to, e.g. "COMSATS". Optional; limits university sources and admissions.</summary>
    [StringLength(150)] public string? TargetInstitution { get; set; }

    [Range(0, 100_000_000)]
    public decimal? HouseholdMonthlyIncomePkr { get; set; }

    public DateOnly? DateOfBirth { get; set; }

    [MaxLength(10)]
    public List<AcademicRecordDto> AcademicRecords { get; set; } = [];
}

public sealed record StudentProfileDto(
    string? Region,
    string? District,
    string? Domicile,
    string? Nationality,
    string? EducationLevel,
    string? DesiredDegree,
    string? TargetInstitution,
    decimal? HouseholdMonthlyIncomePkr,
    DateOnly? DateOfBirth,
    DateTime? AiProcessingConsentAt,
    IReadOnlyList<AcademicRecordDto> AcademicRecords,
    DateTime UpdatedAt);
