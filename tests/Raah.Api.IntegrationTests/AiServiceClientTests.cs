using System.Net;
using System.Text;
using Microsoft.Extensions.Logging.Abstractions;
using Raah.Application.Common;
using Raah.Infrastructure.AiService;

namespace Raah.Api.IntegrationTests;

public sealed class AiServiceClientTests
{
    private const string Key = "unit-test-service-key-0123456789abcdef";

    [Fact]
    public async Task Sends_service_key_and_parses_info()
    {
        var handler = new StubHandler(_ => new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new StringContent("""{"service":"raah-ai-service","version":"0.1.0","llmProvider":"gemini","llmConfigured":true}""", Encoding.UTF8, "application/json"),
        });

        var info = await CreateClient(handler).GetInfoAsync(CancellationToken.None);

        Assert.True(info.LlmConfigured);
        Assert.Equal("http://ai.test/v1/info", handler.LastRequest!.RequestUri!.ToString());
        Assert.Equal(Key, Assert.Single(handler.LastRequest.Headers.GetValues(AiServiceOptions.ServiceKeyHeader)));
    }

    [Theory]
    [InlineData(HttpStatusCode.Unauthorized)]
    [InlineData(HttpStatusCode.InternalServerError)]
    public async Task Non_success_status_becomes_dependency_unavailable(HttpStatusCode status)
    {
        var client = CreateClient(new StubHandler(_ => new HttpResponseMessage(status)));

        await Assert.ThrowsAsync<DependencyUnavailableException>(() => client.GetInfoAsync(CancellationToken.None));
    }

    [Fact]
    public async Task Connection_failure_becomes_dependency_unavailable()
    {
        var client = CreateClient(new StubHandler(_ => throw new HttpRequestException("connection refused")));

        await Assert.ThrowsAsync<DependencyUnavailableException>(() => client.GetInfoAsync(CancellationToken.None));
    }

    [Fact]
    public async Task Run_stream_is_read_line_by_line_with_the_service_key()
    {
        var body = "{\"type\":\"step\",\"data\":{\"sequence\":1}}\n\n{\"type\":\"report\",\"data\":{\"state\":\"Completed\"}}\n";
        var handler = new StubHandler(_ => new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new StringContent(body, Encoding.UTF8, "application/x-ndjson"),
        });

        var lines = new List<AiRunStreamLine>();
        await foreach (var line in CreateClient(handler).StreamRunAsync("{}", CancellationToken.None))
        {
            lines.Add(line);
        }

        Assert.Equal(["step", "report"], lines.Select(l => l.Type));
        Assert.Equal("http://ai.test/v1/runs", handler.LastRequest!.RequestUri!.ToString());
        Assert.Equal(Key, Assert.Single(handler.LastRequest.Headers.GetValues(AiServiceOptions.ServiceKeyHeader)));
    }

    [Fact]
    public async Task Run_stream_rejection_becomes_dependency_unavailable()
    {
        var client = CreateClient(new StubHandler(_ => new HttpResponseMessage(HttpStatusCode.UnprocessableEntity)));

        await Assert.ThrowsAsync<DependencyUnavailableException>(async () =>
        {
            await foreach (var _ in client.StreamRunAsync("{}", CancellationToken.None))
            {
            }
        });
    }

    private static AiServiceClient CreateClient(HttpMessageHandler handler)
    {
        HttpClient Make()
        {
            var http = new HttpClient(handler, disposeHandler: false) { BaseAddress = new Uri("http://ai.test/") };
            http.DefaultRequestHeaders.Add(AiServiceOptions.ServiceKeyHeader, Key);
            return http;
        }

        return new AiServiceClient(Make(), new SingleClientFactory(Make), NullLogger<AiServiceClient>.Instance);
    }

    private sealed class SingleClientFactory(Func<HttpClient> make) : IHttpClientFactory
    {
        public HttpClient CreateClient(string name) => make();
    }

    private sealed class StubHandler(Func<HttpRequestMessage, HttpResponseMessage> respond) : HttpMessageHandler
    {
        public HttpRequestMessage? LastRequest { get; private set; }

        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
        {
            LastRequest = request;
            return Task.FromResult(respond(request));
        }
    }
}
