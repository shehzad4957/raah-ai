using System.Net;
using Microsoft.AspNetCore.Hosting;
using Microsoft.Extensions.Configuration;
using Raah.Api.Infrastructure;
using Raah.Api.IntegrationTests.Infrastructure;

namespace Raah.Api.IntegrationTests;

[Collection(ApiCollection.Name)]
public sealed class CorsTests(RaahApiFactory factory)
{
    private const string AllowedOrigin = "http://localhost:5000";

    [Fact]
    public async Task Preflight_from_configured_origin_is_allowed_with_authorization_header()
    {
        using var client = factory.WithWebHostBuilder(b => b.UseSetting($"{CorsSetup.SectionName}:0", AllowedOrigin)).CreateClient();

        var response = await client.SendAsync(Preflight(AllowedOrigin, "POST", "authorization,content-type"));

        Assert.Equal(HttpStatusCode.NoContent, response.StatusCode);
        Assert.Equal(AllowedOrigin, Assert.Single(response.Headers.GetValues("Access-Control-Allow-Origin")));
        Assert.False(response.Headers.Contains("Access-Control-Allow-Credentials"));
    }

    [Fact]
    public async Task Actual_request_from_configured_origin_gets_cors_header_on_error_responses()
    {
        using var client = factory.WithWebHostBuilder(b => b.UseSetting($"{CorsSetup.SectionName}:0", AllowedOrigin)).CreateClient();
        using var request = new HttpRequestMessage(HttpMethod.Post, "/api/v1/auth/login")
        {
            Content = new StringContent("{\"email\":\"nobody@example.com\",\"password\":\"wrong-password-123\"}", System.Text.Encoding.UTF8, "application/json"),
        };
        request.Headers.Add("Origin", AllowedOrigin);

        var response = await client.SendAsync(request);

        Assert.Equal(HttpStatusCode.Unauthorized, response.StatusCode);
        Assert.Equal(AllowedOrigin, Assert.Single(response.Headers.GetValues("Access-Control-Allow-Origin")));
    }

    [Fact]
    public async Task Unlisted_origin_gets_no_cors_headers()
    {
        using var client = factory.WithWebHostBuilder(b => b.UseSetting($"{CorsSetup.SectionName}:0", AllowedOrigin)).CreateClient();

        var response = await client.SendAsync(Preflight("http://evil.example", "POST", "authorization"));

        Assert.False(response.Headers.Contains("Access-Control-Allow-Origin"));
    }

    [Fact]
    public async Task No_configured_origins_means_same_origin_only()
    {
        var response = await factory.CreateClient().SendAsync(Preflight(AllowedOrigin, "POST", "authorization"));

        Assert.False(response.Headers.Contains("Access-Control-Allow-Origin"));
    }

    [Theory]
    [InlineData("*")]
    [InlineData("localhost:5000")]
    [InlineData("http://localhost:5000/app")]
    [InlineData("ftp://localhost:5000")]
    public void Malformed_origin_fails_startup(string origin)
    {
        var configuration = new ConfigurationBuilder()
            .AddInMemoryCollection(new Dictionary<string, string?> { [$"{CorsSetup.SectionName}:0"] = origin })
            .Build();

        Assert.Throws<InvalidOperationException>(() => CorsSetup.ReadAllowedOrigins(configuration));
    }

    [Fact]
    public void Origin_with_trailing_slash_is_normalised()
    {
        var configuration = new ConfigurationBuilder()
            .AddInMemoryCollection(new Dictionary<string, string?> { [$"{CorsSetup.SectionName}:0"] = "http://localhost:5000/" })
            .Build();

        Assert.Equal([AllowedOrigin], CorsSetup.ReadAllowedOrigins(configuration));
    }

    private static HttpRequestMessage Preflight(string origin, string method, string headers)
    {
        var request = new HttpRequestMessage(HttpMethod.Options, "/api/v1/auth/login");
        request.Headers.Add("Origin", origin);
        request.Headers.Add("Access-Control-Request-Method", method);
        request.Headers.Add("Access-Control-Request-Headers", headers);
        return request;
    }
}
