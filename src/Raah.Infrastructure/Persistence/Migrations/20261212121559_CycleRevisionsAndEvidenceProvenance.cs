using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Raah.Infrastructure.Persistence.Migrations
{
    /// <inheritdoc />
    public partial class CycleRevisionsAndEvidenceProvenance : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "PromptVersion",
                table: "ExtractedEvidence",
                type: "nvarchar(40)",
                maxLength: 40,
                nullable: true);

            migrationBuilder.AddColumn<DateTime>(
                name: "VerifiedAt",
                table: "ExtractedEvidence",
                type: "datetime2",
                nullable: true);

            migrationBuilder.CreateTable(
                name: "CycleRevisions",
                columns: table => new
                {
                    Id = table.Column<Guid>(type: "uniqueidentifier", nullable: false),
                    CycleId = table.Column<Guid>(type: "uniqueidentifier", nullable: false),
                    FirstSeenInExecutionId = table.Column<Guid>(type: "uniqueidentifier", nullable: true),
                    FactsFingerprint = table.Column<string>(type: "char(64)", unicode: false, fixedLength: true, maxLength: 64, nullable: false),
                    FactsJson = table.Column<string>(type: "nvarchar(max)", maxLength: -1, nullable: false),
                    ChangesJson = table.Column<string>(type: "nvarchar(max)", maxLength: -1, nullable: false),
                    SourceContentChanged = table.Column<bool>(type: "bit", nullable: false),
                    PromptVersion = table.Column<string>(type: "nvarchar(40)", maxLength: 40, nullable: true),
                    Status = table.Column<string>(type: "nvarchar(40)", maxLength: 40, nullable: false),
                    FirstSeenAt = table.Column<DateTime>(type: "datetime2", nullable: false),
                    LastSeenAt = table.Column<DateTime>(type: "datetime2", nullable: false),
                    TimesSeen = table.Column<int>(type: "int", nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_CycleRevisions", x => x.Id);
                    table.CheckConstraint("CK_CycleRevisions_Seen", "[TimesSeen] >= 1 AND [LastSeenAt] >= [FirstSeenAt]");
                    table.ForeignKey(
                        name: "FK_CycleRevisions_OpportunityCycles_CycleId",
                        column: x => x.CycleId,
                        principalTable: "OpportunityCycles",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.CreateIndex(
                name: "IX_CycleRevisions_CycleId_FactsFingerprint",
                table: "CycleRevisions",
                columns: new[] { "CycleId", "FactsFingerprint" },
                unique: true);

            migrationBuilder.CreateIndex(
                name: "IX_CycleRevisions_Status",
                table: "CycleRevisions",
                column: "Status");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "CycleRevisions");

            migrationBuilder.DropColumn(
                name: "PromptVersion",
                table: "ExtractedEvidence");

            migrationBuilder.DropColumn(
                name: "VerifiedAt",
                table: "ExtractedEvidence");
        }
    }
}
