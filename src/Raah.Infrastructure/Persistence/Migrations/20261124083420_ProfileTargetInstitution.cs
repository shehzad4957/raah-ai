using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Raah.Infrastructure.Persistence.Migrations
{
    /// <inheritdoc />
    public partial class ProfileTargetInstitution : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "TargetInstitution",
                table: "StudentProfiles",
                type: "nvarchar(150)",
                maxLength: 150,
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "TargetInstitution",
                table: "StudentProfiles");
        }
    }
}
