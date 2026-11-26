namespace Raah.Client.Services;

/// <summary>Chooses the API base address: the configured ApiBaseUrl, or the client's own origin when none is set.</summary>
public static class ApiAddress
{
    public static Uri Resolve(string? configuredApiBaseUrl, string hostBaseAddress)
    {
        if (string.IsNullOrWhiteSpace(configuredApiBaseUrl))
        {
            return new Uri(hostBaseAddress);
        }

        if (!Uri.TryCreate(configuredApiBaseUrl.Trim(), UriKind.Absolute, out var uri)
            || (uri.Scheme != Uri.UriSchemeHttp && uri.Scheme != Uri.UriSchemeHttps))
        {
            throw new InvalidOperationException($"ApiBaseUrl '{configuredApiBaseUrl}' must be an absolute http(s) URL.");
        }

        // A trailing slash keeps relative request paths ("api/v1/...") appended rather than replacing the last segment.
        return uri.AbsoluteUri.EndsWith('/') ? uri : new Uri(uri.AbsoluteUri + "/");
    }
}
