using Raah.Application.Auth;
using Raah.Application.Common;
using Raah.Contracts.DTOs.Profiles;
using Raah.Domain.Entities;
using Raah.Domain.Enums;

namespace Raah.Application.Profiles;

public interface IProfileRepository
{
    Task<StudentProfile?> GetByUserIdAsync(Guid userId, CancellationToken cancellationToken);

    void Add(StudentProfile profile);

    void RemoveAcademicRecords(IEnumerable<AcademicRecord> records);
}

public interface IProfileService
{
    /// <summary>Returns the caller's profile, or null if none has been saved yet.</summary>
    Task<StudentProfileDto?> GetAsync(Guid userId, CancellationToken cancellationToken);

    Task<StudentProfileDto> UpdateAsync(Guid userId, UpdateProfileRequest request, CancellationToken cancellationToken);
}

internal sealed class ProfileService(IProfileRepository profiles, IUnitOfWork unitOfWork) : IProfileService
{
    public async Task<StudentProfileDto?> GetAsync(Guid userId, CancellationToken cancellationToken)
    {
        var profile = await profiles.GetByUserIdAsync(userId, cancellationToken);
        return profile is null ? null : ToDto(profile);
    }

    public async Task<StudentProfileDto> UpdateAsync(Guid userId, UpdateProfileRequest request, CancellationToken cancellationToken)
    {
        // Field and cross-field rules live on the DTOs (shared with the Blazor client); re-applied here for any caller.
        RequestValidator.Validate(request);

        var profile = await profiles.GetByUserIdAsync(userId, cancellationToken);
        if (profile is null)
        {
            profile = new StudentProfile { UserId = userId };
            profiles.Add(profile);
        }

        profile.Region = Clean(request.Region);
        profile.District = Clean(request.District);
        profile.Domicile = Clean(request.Domicile);
        profile.Nationality = Clean(request.Nationality);
        profile.EducationLevel = request.EducationLevel is null ? null : Enum.Parse<EducationLevel>(request.EducationLevel);
        profile.DesiredDegree = Clean(request.DesiredDegree);
        profile.TargetInstitution = Clean(request.TargetInstitution);
        profile.HouseholdMonthlyIncomePkr = request.HouseholdMonthlyIncomePkr;
        profile.DateOfBirth = request.DateOfBirth;

        // Records are replaced as a set: the client always sends the complete list.
        profiles.RemoveAcademicRecords(profile.AcademicRecords.ToList());
        profile.AcademicRecords.Clear();
        foreach (var record in request.AcademicRecords)
        {
            profile.AcademicRecords.Add(new AcademicRecord
            {
                Level = Enum.Parse<EducationLevel>(record.Level),
                Board = Clean(record.Board),
                PassingYear = record.PassingYear,
                ObtainedMarks = record.ObtainedMarks,
                TotalMarks = record.TotalMarks,
                Percentage = record.Percentage,
                Cgpa = record.Cgpa,
                CgpaScale = record.CgpaScale,
            });
        }

        await unitOfWork.SaveChangesAsync(cancellationToken);
        return ToDto(profile);
    }

    private static string? Clean(string? value) => string.IsNullOrWhiteSpace(value) ? null : value.Trim();

    internal static StudentProfileDto ToDto(StudentProfile p) => new(
        p.Region, p.District, p.Domicile, p.Nationality, p.EducationLevel?.ToString(), p.DesiredDegree, p.TargetInstitution, p.HouseholdMonthlyIncomePkr,
        p.DateOfBirth, p.AiProcessingConsentAt,
        p.AcademicRecords.OrderBy(r => r.Level).Select(r => new AcademicRecordDto
        {
            Level = r.Level.ToString(), Board = r.Board, PassingYear = r.PassingYear, ObtainedMarks = r.ObtainedMarks,
            TotalMarks = r.TotalMarks, Percentage = r.Percentage, Cgpa = r.Cgpa, CgpaScale = r.CgpaScale,
        }).ToList(),
        p.UpdatedAt);
}
