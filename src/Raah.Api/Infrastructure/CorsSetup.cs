namespace Raah.Api.Infrastructure;

/// <summary>
/// Cross-origin access for a Blazor client started separately from the API (e.g. on http://localhost:5000 in development).
/// Origins come only from configuration ("Cors:AllowedOrigins"); an empty list means same-origin only.
/// Authentication uses bearer tokens in the Authorization header, so credentials (cookies) are not allowed.
/// </summary>
internal static class CorsSetup
{
    public const string SectionName = "Cors:AllowedOrigins";

    public static IServiceCollection AddRaahCors(this IServiceCollection services, IConfiguration configuration)
    {
        var origins = ReadAllowedOrigins(configuration);

        services.AddCors(options => options.AddDefaultPolicy(policy =>
        {
            if (origins.Length == 0)
            {
                return;
            }

            policy.WithOrigins(origins)
                .WithMethods("GET", "POST", "PUT", "DELETE")
                .WithHeaders("Authorization", "Content-Type");
        }));

        return services;
    }

    /// <summary>Fails startup on a malformed origin instead of silently allowing or blocking the wrong one.</summary>
    internal static string[] ReadAllowedOrigins(IConfiguration configuration)
    {
        var configured = configuration.GetSection(SectionName).Get<string[]>() ?? [];
        var origins = new List<string>(configured.Length);

        foreach (var value in configured)
        {
            if (string.IsNullOrWhiteSpace(value))
            {
                continue;
            }

            if (value.Trim() == "*"
                || !Uri.TryCreate(value.Trim(), UriKind.Absolute, out var uri)
                || (uri.Scheme != Uri.UriSchemeHttp && uri.Scheme != Uri.UriSchemeHttps)
                || uri.AbsolutePath != "/"
                || !string.IsNullOrEmpty(uri.Query))
            {
                throw new InvalidOperationException(
                    $"Invalid CORS origin '{value}' in {SectionName}. Use an explicit scheme://host[:port] with no path, e.g. http://localhost:5000.");
            }

            origins.Add(uri.GetLeftPart(UriPartial.Authority));
        }

        return [.. origins];
    }
}
