using System.Net;
using System.Text.Json;
using Microsoft.AspNetCore.Hosting;
using Raah.Api.IntegrationTests.Infrastructure;

namespace Raah.Api.IntegrationTests;

[Collection(ApiCollection.Name)]
public sealed class SwaggerTests(RaahApiFactory factory)
{
    [Fact]
    public async Task Development_serves_openapi_document_with_auth_endpoints_and_bearer_scheme()
    {
        using var dev = factory.WithWebHostBuilder(b => b.UseEnvironment("Development"));
        var client = dev.CreateClient();

        var response = await client.GetAsync("/swagger/v1/swagger.json");

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        using var doc = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
        var root = doc.RootElement;
        Assert.Equal("RAAH AI API", root.GetProperty("info").GetProperty("title").GetString());

        var paths = root.GetProperty("paths");
        foreach (var path in new[] { "/api/v1/auth/register", "/api/v1/auth/login", "/api/v1/auth/refresh", "/api/v1/auth/logout", "/api/v1/auth/me" })
        {
            Assert.True(paths.TryGetProperty(path, out _), $"missing {path}");
        }

        var scheme = root.GetProperty("components").GetProperty("securitySchemes").GetProperty("Bearer");
        Assert.Equal("bearer", scheme.GetProperty("scheme").GetString());

        // Padlock only where a token is really required.
        Assert.True(paths.GetProperty("/api/v1/auth/me").GetProperty("get").TryGetProperty("security", out _));
        Assert.True(paths.GetProperty("/api/v1/auth/logout").GetProperty("post").TryGetProperty("security", out _));
        Assert.False(paths.GetProperty("/api/v1/auth/login").GetProperty("post").TryGetProperty("security", out _));
    }

    [Fact]
    public async Task Development_serves_swagger_ui()
    {
        using var dev = factory.WithWebHostBuilder(b => b.UseEnvironment("Development"));

        var response = await dev.CreateClient().GetAsync("/swagger/index.html");

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Contains("swagger-ui", await response.Content.ReadAsStringAsync());
    }

    [Fact]
    public async Task Openapi_document_is_not_exposed_outside_development()
    {
        var response = await factory.CreateClient().GetAsync("/swagger/v1/swagger.json");

        // Falls through to the SPA shell (HTML), never the API description.
        Assert.NotEqual("application/json", response.Content.Headers.ContentType?.MediaType);
        Assert.DoesNotContain("\"openapi\"", await response.Content.ReadAsStringAsync());
    }
}
