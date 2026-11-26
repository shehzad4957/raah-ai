using System.Net;
using System.Text;
using Raah.Client.Services;
using Raah.Client.State;

namespace Raah.Client.Tests;

public sealed class AuthorizedHandlerTests
{
    private const string RefreshBody =
        "{\"success\":true,\"message\":\"ok\",\"data\":{\"accessToken\":\"access-2\",\"accessTokenExpiresAt\":\"2026-11-23T12:15:00Z\"," +
        "\"refreshToken\":\"refresh-2\",\"refreshTokenExpiresAt\":\"2026-11-30T12:00:00Z\",\"user\":{\"id\":\"8f0c5a0e-1111-4c1e-9f6b-6c6b3a0b9e01\",\"fullName\":\"Amina\",\"email\":\"a@b.pk\",\"roles\":[\"Student\"]}}}";

    [Fact]
    public async Task Expired_access_token_is_refreshed_once_and_the_request_retried_with_its_body()
    {
        var js = new FakeJsRuntime();
        var refreshCalls = 0;
        var publicHttp = new PublicHttp(new HttpClient(new Stub(_ =>
        {
            refreshCalls++;
            return new HttpResponseMessage(HttpStatusCode.OK) { Content = new StringContent(RefreshBody, Encoding.UTF8, "application/json") };
        })) { BaseAddress = new Uri("http://localhost/") });
        var session = new AuthSession(new TokenStore(js), publicHttp);
        await session.SignInAsync(Samples.Auth());

        var seen = new List<(string? Token, string Body)>();
        var api = new HttpClient(new AuthorizedHandler(session)
        {
            InnerHandler = new Stub(request =>
            {
                seen.Add((request.Headers.Authorization?.Parameter, request.Content?.ReadAsStringAsync().Result ?? ""));
                return new HttpResponseMessage(request.Headers.Authorization?.Parameter == "access-2" ? HttpStatusCode.OK : HttpStatusCode.Unauthorized);
            }),
        }) { BaseAddress = new Uri("http://localhost/") };

        var response = await api.PostAsync("api/v1/runs", new StringContent("{\"aiProcessingConsent\":true}", Encoding.UTF8, "application/json"));

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal(1, refreshCalls);
        Assert.Equal([("access-1", "{\"aiProcessingConsent\":true}"), ("access-2", "{\"aiProcessingConsent\":true}")], seen);
        Assert.Equal("refresh-2", js.Storage["raah.refreshToken"]);
    }

    [Fact]
    public async Task Failed_refresh_signs_the_user_out_and_returns_the_401()
    {
        var js = new FakeJsRuntime();
        var publicHttp = new PublicHttp(new HttpClient(new Stub(_ => new HttpResponseMessage(HttpStatusCode.Unauthorized)
        {
            Content = new StringContent("{\"success\":false,\"message\":\"expired\"}", Encoding.UTF8, "application/json"),
        })) { BaseAddress = new Uri("http://localhost/") });
        var session = new AuthSession(new TokenStore(js), publicHttp);
        await session.SignInAsync(Samples.Auth());
        var api = new HttpClient(new AuthorizedHandler(session) { InnerHandler = new Stub(_ => new HttpResponseMessage(HttpStatusCode.Unauthorized)) })
        {
            BaseAddress = new Uri("http://localhost/"),
        };

        var response = await api.GetAsync("api/v1/profile");

        Assert.Equal(HttpStatusCode.Unauthorized, response.StatusCode);
        Assert.False(session.IsSignedIn);
        Assert.False(js.Storage.ContainsKey("raah.refreshToken"));
    }

    private sealed class Stub(Func<HttpRequestMessage, HttpResponseMessage> respond) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken) =>
            Task.FromResult(respond(request));
    }
}
