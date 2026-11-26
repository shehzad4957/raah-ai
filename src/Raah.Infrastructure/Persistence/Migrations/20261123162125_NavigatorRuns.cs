using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Raah.Infrastructure.Persistence.Migrations
{
    /// <inheritdoc />
    public partial class NavigatorRuns : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AlterColumn<string>(
                name: "OpportunityType",
                table: "Opportunities",
                type: "nvarchar(40)",
                maxLength: 40,
                nullable: true,
                oldClrType: typeof(string),
                oldType: "nvarchar(40)",
                oldMaxLength: 40);

            migrationBuilder.AddColumn<string>(
                name: "SummarySource",
                table: "ApplicationPlans",
                type: "nvarchar(20)",
                maxLength: 20,
                nullable: false,
                defaultValue: "template");

            migrationBuilder.AddColumn<string>(
                name: "ResultJson",
                table: "AgentExecutions",
                type: "nvarchar(max)",
                maxLength: -1,
                nullable: true);

            migrationBuilder.CreateIndex(
                name: "IX_AgentExecutions_State_CompletedAt",
                table: "AgentExecutions",
                columns: new[] { "State", "CompletedAt" });
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropIndex(
                name: "IX_AgentExecutions_State_CompletedAt",
                table: "AgentExecutions");

            migrationBuilder.DropColumn(
                name: "SummarySource",
                table: "ApplicationPlans");

            migrationBuilder.DropColumn(
                name: "ResultJson",
                table: "AgentExecutions");

            migrationBuilder.AlterColumn<string>(
                name: "OpportunityType",
                table: "Opportunities",
                type: "nvarchar(40)",
                maxLength: 40,
                nullable: false,
                defaultValue: "",
                oldClrType: typeof(string),
                oldType: "nvarchar(40)",
                oldMaxLength: 40,
                oldNullable: true);
        }
    }
}
