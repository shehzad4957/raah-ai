using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;
using Microsoft.AspNetCore.Hosting;
using Raah.Api.IntegrationTests.Infrastructure;

namespace Raah.Api.IntegrationTests;

[Collection(ApiCollection.Name)]
public sealed class AuthEndpointTests(RaahApiFactory factory)
{
    private const string Password = "correct-horse-battery";
    private readonly HttpClient _client = factory.CreateClient();

    [Fact]
    public async Task Register_returns_201_with_tokens_and_student_role()
    {
        var email = UniqueEmail();

        var response = await RegisterAsync(email);

        Assert.Equal(HttpStatusCode.Created, response.StatusCode);
        var data = (await ReadAsync(response)).GetProperty("data");
        Assert.False(string.IsNullOrEmpty(data.GetProperty("accessToken").GetString()));
        Assert.False(string.IsNullOrEmpty(data.GetProperty("refreshToken").GetString()));
        Assert.Equal(email, data.GetProperty("user").GetProperty("email").GetString());
        Assert.Equal("Student", data.GetProperty("user").GetProperty("roles")[0].GetString());
    }

    [Fact]
    public async Task Register_duplicate_email_returns_409()
    {
        var email = UniqueEmail();
        await RegisterAsync(email);

        var response = await RegisterAsync(email.ToUpperInvariant());

        Assert.Equal(HttpStatusCode.Conflict, response.StatusCode);
        Assert.False((await ReadAsync(response)).GetProperty("success").GetBoolean());
    }

    [Fact]
    public async Task Register_invalid_input_returns_400_with_field_errors()
    {
        var response = await _client.PostAsJsonAsync("/api/v1/auth/register", new { fullName = "A", email = "bad", password = "short" });

        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        var errors = (await ReadAsync(response)).GetProperty("data");
        Assert.True(errors.TryGetProperty("Email", out _) || errors.TryGetProperty("email", out _));
        Assert.True(errors.TryGetProperty("Password", out _) || errors.TryGetProperty("password", out _));
    }

    [Fact]
    public async Task Login_with_wrong_password_returns_401_generic_message()
    {
        var email = UniqueEmail();
        await RegisterAsync(email);

        var response = await _client.PostAsJsonAsync("/api/v1/auth/login", new { email, password = "wrong-password!!" });

        Assert.Equal(HttpStatusCode.Unauthorized, response.StatusCode);
        Assert.Equal("Invalid email or password.", (await ReadAsync(response)).GetProperty("message").GetString());
    }

    [Fact]
    public async Task Me_requires_a_valid_bearer_token()
    {
        var anonymous = await _client.GetAsync("/api/v1/auth/me");
        Assert.Equal(HttpStatusCode.Unauthorized, anonymous.StatusCode);
        Assert.False((await ReadAsync(anonymous)).GetProperty("success").GetBoolean());

        var tampered = new HttpRequestMessage(HttpMethod.Get, "/api/v1/auth/me");
        tampered.Headers.Authorization = new AuthenticationHeaderValue("Bearer", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.invalid");
        Assert.Equal(HttpStatusCode.Unauthorized, (await _client.SendAsync(tampered)).StatusCode);

        var email = UniqueEmail();
        var tokens = (await ReadAsync(await RegisterAsync(email))).GetProperty("data");
        var me = await GetMeAsync(tokens.GetProperty("accessToken").GetString()!);
        Assert.Equal(HttpStatusCode.OK, me.StatusCode);
        Assert.Equal(email, (await ReadAsync(me)).GetProperty("data").GetProperty("email").GetString());
    }

    [Fact]
    public async Task Refresh_rotates_and_reuse_of_old_token_ends_the_session()
    {
        var first = (await ReadAsync(await RegisterAsync(UniqueEmail()))).GetProperty("data").GetProperty("refreshToken").GetString()!;

        var rotated = await _client.PostAsJsonAsync("/api/v1/auth/refresh", new { refreshToken = first });
        Assert.Equal(HttpStatusCode.OK, rotated.StatusCode);
        var second = (await ReadAsync(rotated)).GetProperty("data").GetProperty("refreshToken").GetString()!;
        Assert.NotEqual(first, second);

        var reuse = await _client.PostAsJsonAsync("/api/v1/auth/refresh", new { refreshToken = first });
        Assert.Equal(HttpStatusCode.Unauthorized, reuse.StatusCode);

        var afterTheft = await _client.PostAsJsonAsync("/api/v1/auth/refresh", new { refreshToken = second });
        Assert.Equal(HttpStatusCode.Unauthorized, afterTheft.StatusCode);
    }

    [Fact]
    public async Task Logout_revokes_the_refresh_token()
    {
        var data = (await ReadAsync(await RegisterAsync(UniqueEmail()))).GetProperty("data");
        var refresh = data.GetProperty("refreshToken").GetString()!;
        var request = new HttpRequestMessage(HttpMethod.Post, "/api/v1/auth/logout") { Content = JsonContent.Create(new { refreshToken = refresh }) };
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", data.GetProperty("accessToken").GetString());

        Assert.Equal(HttpStatusCode.OK, (await _client.SendAsync(request)).StatusCode);
        Assert.Equal(HttpStatusCode.Unauthorized, (await _client.PostAsJsonAsync("/api/v1/auth/refresh", new { refreshToken = refresh })).StatusCode);
    }

    [Fact]
    public async Task Auth_endpoints_are_rate_limited_per_client()
    {
        using var limited = factory.WithWebHostBuilder(b => b.UseSetting("RateLimiting:AuthPermitLimit", "2"));
        var client = limited.CreateClient();
        var body = new { email = "nobody@example.test", password = "whatever-password" };

        var statuses = new List<HttpStatusCode>();
        for (var i = 0; i < 3; i++)
        {
            statuses.Add((await client.PostAsJsonAsync("/api/v1/auth/login", body)).StatusCode);
        }

        Assert.Equal([HttpStatusCode.Unauthorized, HttpStatusCode.Unauthorized, HttpStatusCode.TooManyRequests], statuses);
    }

    private Task<HttpResponseMessage> RegisterAsync(string email) =>
        _client.PostAsJsonAsync("/api/v1/auth/register", new { fullName = "Test Student", email, password = Password });

    private Task<HttpResponseMessage> GetMeAsync(string accessToken)
    {
        var request = new HttpRequestMessage(HttpMethod.Get, "/api/v1/auth/me");
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", accessToken);
        return _client.SendAsync(request);
    }

    private static string UniqueEmail() => $"student-{Guid.NewGuid():N}@example.test";

    private static async Task<JsonElement> ReadAsync(HttpResponseMessage response)
    {
        using var doc = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
        return doc.RootElement.Clone();
    }
}
