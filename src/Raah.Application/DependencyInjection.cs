using System.Runtime.CompilerServices;
using Microsoft.Extensions.DependencyInjection;
using Raah.Application.Auth;
using Raah.Application.Profiles;
using Raah.Application.Runs;

[assembly: InternalsVisibleTo("Raah.Application.Tests")]

namespace Raah.Application;

public static class DependencyInjection
{
    public static IServiceCollection AddApplication(this IServiceCollection services)
    {
        services.AddScoped<IAuthService, AuthService>();
        services.AddScoped<IProfileService, ProfileService>();
        services.AddScoped<IRunService, RunService>();
        return services;
    }
}
