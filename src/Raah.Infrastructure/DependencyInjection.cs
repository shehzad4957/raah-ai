using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Options;
using Raah.Application.Auth;
using Raah.Application.Common;
using Raah.Application.Profiles;
using Raah.Application.Runs;
using Raah.Infrastructure.Runs;
using Raah.Infrastructure.AiService;
using Raah.Infrastructure.Auth;
using Raah.Infrastructure.Persistence;
using Raah.Infrastructure.Persistence.Repositories;

namespace Raah.Infrastructure;

public static class DependencyInjection
{
    public static IServiceCollection AddInfrastructure(this IServiceCollection services, IConfiguration configuration)
    {
        var connectionString = configuration.GetConnectionString("Default");
        if (string.IsNullOrWhiteSpace(connectionString))
        {
            throw new InvalidOperationException("Connection string 'Default' is not configured.");
        }

        services.AddSingleton(TimeProvider.System);
        services.AddSingleton<AuditTimestampsInterceptor>();
        services.AddDbContext<RaahDbContext>((sp, options) =>
        {
            options.UseSqlServer(connectionString, sql => sql.EnableRetryOnFailure(3));
            options.AddInterceptors(sp.GetRequiredService<AuditTimestampsInterceptor>());
        });

        services.AddScoped<IUserRepository, UserRepository>();
        services.AddScoped<IRefreshTokenRepository, RefreshTokenRepository>();
        services.AddScoped<IUnitOfWork, EfUnitOfWork>();
        services.AddScoped<IProfileRepository, ProfileRepository>();
        services.AddScoped<IExecutionRepository, ExecutionRepository>();

        services.AddSingleton<ChannelRunQueue>();
        services.AddSingleton<IRunQueue>(sp => sp.GetRequiredService<ChannelRunQueue>());
        services.AddScoped<RunResultWriter>();
        services.AddScoped<RunProcessor>();
        services.AddHostedService<RunWorker>();

        services.AddOptions<JwtOptions>()
            .Bind(configuration.GetSection(JwtOptions.SectionName))
            .ValidateDataAnnotations()
            .ValidateOnStart();
        services.AddSingleton<IPasswordHasher, Pbkdf2PasswordHasher>();
        services.AddSingleton<ITokenService, JwtTokenService>();

        services.AddOptions<AiServiceOptions>()
            .Bind(configuration.GetSection(AiServiceOptions.SectionName))
            .ValidateDataAnnotations()
            .ValidateOnStart();

        services.AddHttpClient<IAiServiceClient, AiServiceClient>((sp, client) => Configure(sp, client, interactive: true));
        // Runs stream for minutes; their duration is bounded by RunTimeoutMinutes via a cancellation token instead.
        services.AddHttpClient(AiServiceClient.RunsClientName, (sp, client) => Configure(sp, client, interactive: false));

        return services;
    }

    private static void Configure(IServiceProvider sp, HttpClient client, bool interactive)
    {
        var options = sp.GetRequiredService<IOptions<AiServiceOptions>>().Value;
        client.BaseAddress = new Uri(options.BaseUrl.TrimEnd('/') + "/");
        client.Timeout = interactive ? TimeSpan.FromSeconds(options.InteractiveTimeoutSeconds) : Timeout.InfiniteTimeSpan;
        client.DefaultRequestHeaders.Add(AiServiceOptions.ServiceKeyHeader, options.ApiKey);
    }
}
