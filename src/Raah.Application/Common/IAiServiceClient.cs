using System.Text.Json;

namespace Raah.Application.Common;

/// <summary>Typed boundary to the internal Python AI service. Implementations authenticate with the service key.</summary>
public interface IAiServiceClient
{
    /// <summary>Returns service metadata; throws <see cref="DependencyUnavailableException"/> when unreachable or rejected.</summary>
    Task<AiServiceInfo> GetInfoAsync(CancellationToken cancellationToken);

    /// <summary>Starts a navigator run and yields the NDJSON stream line by line (steps, then one report or error).</summary>
    IAsyncEnumerable<AiRunStreamLine> StreamRunAsync(string runRequestJson, CancellationToken cancellationToken);
}

public sealed record AiServiceInfo(string Service, string Version, string LlmProvider, bool LlmConfigured);

/// <summary>One line of the run stream: Type is "step", "report" or "error".</summary>
public sealed record AiRunStreamLine(string Type, JsonElement? Data, string? Message);
