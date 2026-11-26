using Raah.Domain.Common;
using Raah.Domain.Enums;

namespace Raah.Domain.Entities;

/// <summary>
/// A student's profile. Every field is optional: missing values lead to "Potentially eligible", never to assumptions.
/// </summary>
public class StudentProfile : Entity, IAuditable
{
    public Guid UserId { get; set; }

    /// <summary>E.g. "Gilgit-Baltistan".</summary>
    public string? Region { get; set; }

    /// <summary>E.g. "Ghanche".</summary>
    public string? District { get; set; }

    /// <summary>Domicile as stated on the domicile certificate (district/province).</summary>
    public string? Domicile { get; set; }

    public string? Nationality { get; set; }
    public EducationLevel? EducationLevel { get; set; }
    public string? DesiredDegree { get; set; }

    /// <summary>University the student wants to apply to, e.g. "COMSATS". Optional.</summary>
    public string? TargetInstitution { get; set; }
    public decimal? HouseholdMonthlyIncomePkr { get; set; }
    public DateOnly? DateOfBirth { get; set; }

    /// <summary>When the student consented to sending profile data to the external AI provider. Null = no consent.</summary>
    public DateTime? AiProcessingConsentAt { get; set; }

    public DateTime CreatedAt { get; set; }
    public DateTime UpdatedAt { get; set; }

    public User User { get; set; } = null!;
    public ICollection<AcademicRecord> AcademicRecords { get; set; } = [];
}

/// <summary>
/// One completed or ongoing qualification. Marks and CGPA are separate measures; they are never converted into each other here.
/// </summary>
public class AcademicRecord : Entity
{
    public Guid StudentProfileId { get; set; }
    public EducationLevel Level { get; set; }
    public string? Board { get; set; }
    public int? PassingYear { get; set; }
    public int? ObtainedMarks { get; set; }
    public int? TotalMarks { get; set; }

    /// <summary>Percentage as stated by the student; the eligibility engine cross-checks it against marks.</summary>
    public decimal? Percentage { get; set; }

    public decimal? Cgpa { get; set; }
    public decimal? CgpaScale { get; set; }

    public StudentProfile StudentProfile { get; set; } = null!;
}
