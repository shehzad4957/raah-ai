using Raah.Contracts.DTOs.Common;
using Raah.Infrastructure.Persistence;

namespace Raah.Api.Infrastructure;

internal static class HealthEndpoints
{
    public sealed record HealthStatus(string Status, IReadOnlyDictionary<string, string> Checks);

    public static void MapHealthEndpoints(this IEndpointRouteBuilder app)
    {
        // Liveness: the process is up. No dependencies, so orchestrators do not restart us for a DB blip.
        app.MapGet("/health", () => Results.Ok(ApiResponse<HealthStatus>.Ok(new("Healthy", new Dictionary<string, string>()))));

        // Readiness: the database is reachable. The AI service is reported but does not gate readiness,
        // because deterministic features keep working without it.
        app.MapGet("/health/ready", async (RaahDbContext db, Raah.Application.Common.IAiServiceClient ai, CancellationToken ct) =>
        {
            var dbOk = await CanConnectAsync(db, ct);
            string aiStatus;
            try
            {
                var info = await ai.GetInfoAsync(ct);
                aiStatus = info.LlmConfigured ? "Healthy" : "Degraded (LLM not configured)";
            }
            catch (Raah.Application.Common.DependencyUnavailableException)
            {
                aiStatus = "Unavailable";
            }

            var checks = new Dictionary<string, string> { ["database"] = dbOk ? "Healthy" : "Unavailable", ["aiService"] = aiStatus };
            return dbOk
                ? Results.Ok(ApiResponse<HealthStatus>.Ok(new("Healthy", checks)))
                : Results.Json(ApiResponse<HealthStatus>.Fail("Database unavailable", new("Unhealthy", checks)), statusCode: StatusCodes.Status503ServiceUnavailable);
        });
    }

    private static async Task<bool> CanConnectAsync(RaahDbContext db, CancellationToken ct)
    {
        try
        {
            return await db.Database.CanConnectAsync(ct);
        }
        catch (Exception ex) when (ex is not OperationCanceledException)
        {
            return false;
        }
    }
}

internal static class ApiFallback
{
    public static IResult NotFound() =>
        Results.Json(ApiResponse<object>.Fail("The requested API endpoint does not exist."), statusCode: StatusCodes.Status404NotFound);
}
