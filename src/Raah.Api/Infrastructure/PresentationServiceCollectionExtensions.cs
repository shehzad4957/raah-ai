using System.Text.Json.Serialization;
using Microsoft.AspNetCore.Mvc;
using Raah.Application.Common;
using Raah.Contracts.DTOs.Common;

namespace Raah.Api.Infrastructure;

internal static class PresentationServiceCollectionExtensions
{
    public static IServiceCollection AddApiPresentation(this IServiceCollection services)
    {
        services.AddHttpContextAccessor();
        services.AddScoped<ICurrentUser, HttpCurrentUser>();

        services.AddControllers()
            .AddJsonOptions(o => o.JsonSerializerOptions.Converters.Add(new JsonStringEnumConverter()))
            .ConfigureApiBehaviorOptions(o =>
            {
                // Model-binding/validation failures use the standard envelope with per-field errors in Data.
                o.InvalidModelStateResponseFactory = context =>
                {
                    var errors = context.ModelState
                        .Where(kv => kv.Value is { Errors.Count: > 0 })
                        .ToDictionary(
                            kv => CamelCasePath(kv.Key),
                            kv => kv.Value!.Errors.Select(e => string.IsNullOrWhiteSpace(e.ErrorMessage) ? "The value is invalid." : e.ErrorMessage).ToArray());

                    return new BadRequestObjectResult(
                        ApiResponse<IReadOnlyDictionary<string, string[]>>.Fail("One or more validation errors occurred.", errors));
                };
            });

        services.ConfigureHttpJsonOptions(o => o.SerializerOptions.Converters.Add(new JsonStringEnumConverter()));
        services.AddProblemDetails();
        services.AddExceptionHandler<ApiExceptionHandler>();

        return services;
    }

    /// <summary>"AcademicRecords[0].ObtainedMarks" → "academicRecords[0].obtainedMarks", matching the JSON the client sent.</summary>
    internal static string CamelCasePath(string key) =>
        string.Join('.', key.Split('.').Select(part => part.Length == 0 ? part : char.ToLowerInvariant(part[0]) + part[1..]));
}
