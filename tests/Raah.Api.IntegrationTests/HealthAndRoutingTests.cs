using System.Net;
using System.Text.Json;
using Raah.Api.IntegrationTests.Infrastructure;

namespace Raah.Api.IntegrationTests;

[Collection(ApiCollection.Name)]
public sealed class HealthAndRoutingTests(RaahApiFactory factory)
{
    private readonly HttpClient _client = factory.CreateClient();

    [Fact]
    public async Task Liveness_returns_healthy_envelope()
    {
        var response = await _client.GetAsync("/health");

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        using var json = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
        Assert.True(json.RootElement.GetProperty("success").GetBoolean());
        Assert.Equal("Healthy", json.RootElement.GetProperty("data").GetProperty("status").GetString());
    }

    [Fact]
    public async Task Readiness_reports_database_healthy_and_ai_status_without_failing()
    {
        factory.AiService.Available = false;
        var unavailable = await GetChecksAsync();
        Assert.Equal("Healthy", unavailable.GetProperty("database").GetString());
        Assert.Equal("Unavailable", unavailable.GetProperty("aiService").GetString());

        factory.AiService.Available = true;
        var degraded = await GetChecksAsync();
        Assert.Equal("Degraded (LLM not configured)", degraded.GetProperty("aiService").GetString());
    }

    [Fact]
    public async Task Unknown_api_route_returns_json_404_not_spa_shell()
    {
        var response = await _client.GetAsync("/api/v1/does-not-exist");

        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
        Assert.Equal("application/json", response.Content.Headers.ContentType?.MediaType);
        using var json = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
        Assert.False(json.RootElement.GetProperty("success").GetBoolean());
    }

    [Fact]
    public async Task Client_routes_fall_back_to_blazor_host_page()
    {
        var response = await _client.GetAsync("/dashboard");

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal("text/html", response.Content.Headers.ContentType?.MediaType);
        Assert.Contains("<div id=\"app\">", await response.Content.ReadAsStringAsync());
    }

    private async Task<JsonElement> GetChecksAsync()
    {
        var response = await _client.GetAsync("/health/ready");
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        using var json = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
        return json.RootElement.GetProperty("data").GetProperty("checks").Clone();
    }
}
