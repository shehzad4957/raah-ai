using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata.Builders;
using Raah.Domain.Entities;

namespace Raah.Infrastructure.Persistence.Configurations;

internal sealed class StudentProfileConfiguration : IEntityTypeConfiguration<StudentProfile>
{
    public void Configure(EntityTypeBuilder<StudentProfile> b)
    {
        b.ToTable("StudentProfiles");
        b.HasIndex(x => x.UserId).IsUnique();
        b.HasOne(x => x.User).WithOne(u => u.StudentProfile).HasForeignKey<StudentProfile>(x => x.UserId).OnDelete(DeleteBehavior.Cascade);
        b.Property(x => x.Region).HasMaxLength(100);
        b.Property(x => x.District).HasMaxLength(100);
        b.Property(x => x.Domicile).HasMaxLength(100);
        b.Property(x => x.Nationality).HasMaxLength(60);
        b.Property(x => x.DesiredDegree).HasMaxLength(200);
        b.Property(x => x.TargetInstitution).HasMaxLength(150);
        b.Property(x => x.HouseholdMonthlyIncomePkr).HasPrecision(12, 2);
        b.ToTable(t => t.HasCheckConstraint("CK_StudentProfiles_Income", "[HouseholdMonthlyIncomePkr] IS NULL OR [HouseholdMonthlyIncomePkr] >= 0"));
    }
}

internal sealed class AcademicRecordConfiguration : IEntityTypeConfiguration<AcademicRecord>
{
    public void Configure(EntityTypeBuilder<AcademicRecord> b)
    {
        b.ToTable("AcademicRecords");
        b.Property(x => x.Board).HasMaxLength(150);
        b.Property(x => x.Percentage).HasPrecision(5, 2);
        b.Property(x => x.Cgpa).HasPrecision(4, 2);
        b.Property(x => x.CgpaScale).HasPrecision(3, 1);
        b.HasIndex(x => new { x.StudentProfileId, x.Level }).IsUnique();
        b.HasOne(x => x.StudentProfile).WithMany(p => p.AcademicRecords).HasForeignKey(x => x.StudentProfileId).OnDelete(DeleteBehavior.Cascade);
        b.ToTable(t =>
        {
            t.HasCheckConstraint("CK_AcademicRecords_Marks",
                "([ObtainedMarks] IS NULL AND [TotalMarks] IS NULL) OR ([ObtainedMarks] >= 0 AND [TotalMarks] > 0 AND [ObtainedMarks] <= [TotalMarks])");
            t.HasCheckConstraint("CK_AcademicRecords_Percentage", "[Percentage] IS NULL OR ([Percentage] >= 0 AND [Percentage] <= 100)");
            t.HasCheckConstraint("CK_AcademicRecords_Cgpa", "[Cgpa] IS NULL OR ([Cgpa] >= 0 AND [CgpaScale] IS NOT NULL AND [Cgpa] <= [CgpaScale])");
        });
    }
}
