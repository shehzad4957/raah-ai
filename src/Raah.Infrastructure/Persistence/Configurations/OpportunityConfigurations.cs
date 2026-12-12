using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata.Builders;
using Raah.Domain.Entities;

namespace Raah.Infrastructure.Persistence.Configurations;

internal sealed class OpportunityConfiguration : IEntityTypeConfiguration<Opportunity>
{
    public void Configure(EntityTypeBuilder<Opportunity> b)
    {
        b.ToTable("Opportunities");
        b.Property(x => x.Slug).HasMaxLength(200).IsRequired();
        b.HasIndex(x => x.Slug).IsUnique();
        b.Property(x => x.Name).HasMaxLength(300).IsRequired();
        b.Property(x => x.Sponsor).HasMaxLength(200).IsRequired();
        b.Property(x => x.Country).HasMaxLength(100).IsRequired();
    }
}

internal sealed class OpportunityCycleConfiguration : IEntityTypeConfiguration<OpportunityCycle>
{
    public void Configure(EntityTypeBuilder<OpportunityCycle> b)
    {
        b.ToTable("OpportunityCycles");
        b.Property(x => x.CycleLabel).HasMaxLength(50).IsRequired();
        b.Property(x => x.ApplicationUrl).HasMaxLength(2048);
        b.Property(x => x.Procedure).HasMaxLength(4000);
        b.Property(x => x.RequiredDocumentsJson).HasMaxLength(-1).IsRequired();
        b.Property(x => x.RowVersion).IsRowVersion();
        b.HasIndex(x => new { x.OpportunityId, x.CycleLabel }).IsUnique();
        b.HasIndex(x => new { x.VerificationStatus, x.ClosesOn });
        b.HasOne(x => x.Opportunity).WithMany(o => o.Cycles).HasForeignKey(x => x.OpportunityId).OnDelete(DeleteBehavior.Restrict);
        b.ToTable(t => t.HasCheckConstraint("CK_OpportunityCycles_Dates", "[OpensOn] IS NULL OR [ClosesOn] IS NULL OR [ClosesOn] >= [OpensOn]"));
    }
}

internal sealed class OpportunitySourceConfiguration : IEntityTypeConfiguration<OpportunitySource>
{
    public void Configure(EntityTypeBuilder<OpportunitySource> b)
    {
        b.ToTable("OpportunitySources");
        b.Property(x => x.Url).HasMaxLength(2048).IsRequired();
        b.Property(x => x.UrlHash).HasMaxLength(64).IsFixedLength().IsUnicode(false).IsRequired();
        b.HasIndex(x => x.UrlHash).IsUnique();
        b.Property(x => x.Domain).HasMaxLength(253).IsRequired();
        b.HasIndex(x => x.Domain);
        b.Property(x => x.Title).HasMaxLength(500);
        b.Property(x => x.ContentType).HasMaxLength(100);
        b.Property(x => x.ContentHash).HasMaxLength(64).IsFixedLength().IsUnicode(false);
        b.HasIndex(x => x.ContentHash);
        b.Property(x => x.FailureReason).HasMaxLength(500);
    }
}

internal sealed class CycleSourceConfiguration : IEntityTypeConfiguration<CycleSource>
{
    public void Configure(EntityTypeBuilder<CycleSource> b)
    {
        b.ToTable("CycleSources");
        b.HasKey(x => new { x.CycleId, x.SourceId });
        b.HasOne(x => x.Cycle).WithMany(c => c.Sources).HasForeignKey(x => x.CycleId).OnDelete(DeleteBehavior.Cascade);
        b.HasOne(x => x.Source).WithMany().HasForeignKey(x => x.SourceId).OnDelete(DeleteBehavior.Restrict);
    }
}

internal sealed class ExtractedEvidenceConfiguration : IEntityTypeConfiguration<ExtractedEvidence>
{
    public void Configure(EntityTypeBuilder<ExtractedEvidence> b)
    {
        b.ToTable("ExtractedEvidence");
        b.Property(x => x.FieldName).HasMaxLength(100).IsRequired();
        b.Property(x => x.Passage).HasMaxLength(4000).IsRequired();
        b.Property(x => x.Locator).HasMaxLength(200);
        b.Property(x => x.Confidence).HasPrecision(3, 2);
        b.Property(x => x.PromptVersion).HasMaxLength(40);
        b.HasIndex(x => new { x.CycleId, x.FieldName });
        b.HasOne(x => x.Cycle).WithMany(c => c.Evidence).HasForeignKey(x => x.CycleId).OnDelete(DeleteBehavior.Cascade);
        b.HasOne(x => x.Source).WithMany().HasForeignKey(x => x.SourceId).OnDelete(DeleteBehavior.Restrict);
    }
}

internal sealed class CycleRevisionConfiguration : IEntityTypeConfiguration<CycleRevision>
{
    public void Configure(EntityTypeBuilder<CycleRevision> b)
    {
        b.ToTable("CycleRevisions");
        b.Property(x => x.FactsFingerprint).HasMaxLength(64).IsFixedLength().IsUnicode(false).IsRequired();
        b.Property(x => x.FactsJson).HasMaxLength(-1).IsRequired();
        b.Property(x => x.ChangesJson).HasMaxLength(-1).IsRequired();
        b.Property(x => x.PromptVersion).HasMaxLength(40);
        b.HasIndex(x => new { x.CycleId, x.FactsFingerprint }).IsUnique();
        b.HasIndex(x => x.Status);
        b.HasOne(x => x.Cycle).WithMany(c => c.Revisions).HasForeignKey(x => x.CycleId).OnDelete(DeleteBehavior.Cascade);
        b.ToTable(t => t.HasCheckConstraint("CK_CycleRevisions_Seen", "[TimesSeen] >= 1 AND [LastSeenAt] >= [FirstSeenAt]"));
    }
}

internal sealed class EligibilityRequirementConfiguration : IEntityTypeConfiguration<EligibilityRequirement>
{
    public void Configure(EntityTypeBuilder<EligibilityRequirement> b)
    {
        b.ToTable("EligibilityRequirements");
        b.Property(x => x.ValueJson).HasMaxLength(2000);
        b.Property(x => x.Description).HasMaxLength(1000).IsRequired();
        b.HasIndex(x => new { x.CycleId, x.ParentId, x.SortOrder });
        b.HasOne(x => x.Cycle).WithMany(c => c.Requirements).HasForeignKey(x => x.CycleId).OnDelete(DeleteBehavior.Cascade);
        // Self-reference cannot cascade in SQL Server; children are removed with the cycle.
        b.HasOne(x => x.Parent).WithMany(p => p.Children).HasForeignKey(x => x.ParentId).OnDelete(DeleteBehavior.Restrict);
        b.HasOne(x => x.Evidence).WithMany().HasForeignKey(x => x.EvidenceId).OnDelete(DeleteBehavior.Restrict);
        b.ToTable(t => t.HasCheckConstraint("CK_EligibilityRequirements_Condition",
            "([NodeType] = N'Condition' AND [ConditionType] IS NOT NULL) OR ([NodeType] <> N'Condition' AND [ConditionType] IS NULL)"));
    }
}

internal sealed class VerificationResultConfiguration : IEntityTypeConfiguration<VerificationResult>
{
    public void Configure(EntityTypeBuilder<VerificationResult> b)
    {
        b.ToTable("VerificationResults");
        b.Property(x => x.ChecksJson).HasMaxLength(-1).IsRequired();
        b.Property(x => x.ConflictsJson).HasMaxLength(-1).IsRequired();
        b.HasIndex(x => new { x.CycleId, x.CheckedAt });
        b.HasOne(x => x.Cycle).WithMany(c => c.VerificationResults).HasForeignKey(x => x.CycleId).OnDelete(DeleteBehavior.Cascade);
    }
}
