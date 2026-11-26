using System.ComponentModel.DataAnnotations;
using System.Net.Http.Json;
using System.Runtime.CompilerServices;
using System.Text;
using System.Text.Json;
using Microsoft.Extensions.Logging;
using Raah.Application.Common;

namespace Raah.Infrastructure.AiService;

public sealed class AiServiceOptions
{
    public const string SectionName = "AiService";
    public const string ServiceKeyHeader = "X-Service-Key";

    [Required, Url]
    public string BaseUrl { get; set; } = string.Empty;

    /// <summary>Shared secret for service-to-service calls. Supplied via user-secrets / environment, never appsettings.</summary>
    [Required, MinLength(32)]
    public string ApiKey { get; set; } = string.Empty;

    [Range(1, 120)]
    public int InteractiveTimeoutSeconds { get; set; } = 30;

    /// <summary>Upper bound for a whole navigator run (discovery → planning).</summary>
    [Range(1, 60)]
    public int RunTimeoutMinutes { get; set; } = 10;
}

internal sealed class AiServiceClient(HttpClient httpClient, IHttpClientFactory httpClientFactory, ILogger<AiServiceClient> logger)
    : IAiServiceClient
{
    public const string RunsClientName = "ai-runs";

    public async Task<AiServiceInfo> GetInfoAsync(CancellationToken cancellationToken)
    {
        try
        {
            using var response = await httpClient.GetAsync("v1/info", cancellationToken);
            if (!response.IsSuccessStatusCode)
            {
                logger.LogWarning("AI service info request failed with status {StatusCode}", (int)response.StatusCode);
                throw new DependencyUnavailableException("The AI service is currently unavailable.");
            }

            return await response.Content.ReadFromJsonAsync<AiServiceInfo>(cancellationToken)
                   ?? throw new DependencyUnavailableException("The AI service returned an empty response.");
        }
        catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException && !cancellationToken.IsCancellationRequested)
        {
            logger.LogWarning(ex, "AI service is unreachable");
            throw new DependencyUnavailableException("The AI service is currently unavailable.");
        }
    }

    public async IAsyncEnumerable<AiRunStreamLine> StreamRunAsync(string runRequestJson, [EnumeratorCancellation] CancellationToken cancellationToken)
    {
        // Runs take minutes: a dedicated client without the interactive timeout; the caller's token bounds the run.
        var client = httpClientFactory.CreateClient(RunsClientName);
        using var request = new HttpRequestMessage(HttpMethod.Post, "v1/runs")
        {
            Content = new StringContent(runRequestJson, Encoding.UTF8, "application/json"),
        };

        HttpResponseMessage response;
        try
        {
            response = await client.SendAsync(request, HttpCompletionOption.ResponseHeadersRead, cancellationToken);
        }
        catch (HttpRequestException ex)
        {
            logger.LogWarning(ex, "AI service is unreachable for a run");
            throw new DependencyUnavailableException("The AI service is currently unavailable.");
        }

        using (response)
        {
            if (!response.IsSuccessStatusCode)
            {
                logger.LogWarning("AI service rejected the run with status {StatusCode}", (int)response.StatusCode);
                throw new DependencyUnavailableException($"The AI service rejected the run (HTTP {(int)response.StatusCode}).");
            }

            await using var stream = await response.Content.ReadAsStreamAsync(cancellationToken);
            using var reader = new StreamReader(stream, Encoding.UTF8);
            while (await reader.ReadLineAsync(cancellationToken) is { } line)
            {
                if (string.IsNullOrWhiteSpace(line))
                {
                    continue;
                }

                using var document = JsonDocument.Parse(line);
                var root = document.RootElement;
                var type = root.TryGetProperty("type", out var t) ? t.GetString() ?? "unknown" : "unknown";
                JsonElement? data = root.TryGetProperty("data", out var d) ? d.Clone() : null;
                var message = root.TryGetProperty("message", out var m) ? m.GetString() : null;
                yield return new AiRunStreamLine(type, data, message);
            }
        }
    }
}
