using Microsoft.AspNetCore.Diagnostics;
using Raah.Application.Common;
using Raah.Contracts.DTOs.Common;

namespace Raah.Api.Infrastructure;

/// <summary>Maps application exceptions to status codes and the standard envelope. Unexpected errors never leak details.</summary>
internal sealed class ApiExceptionHandler(ILogger<ApiExceptionHandler> logger) : IExceptionHandler
{
    public async ValueTask<bool> TryHandleAsync(HttpContext httpContext, Exception exception, CancellationToken cancellationToken)
    {
        if (exception is OperationCanceledException && httpContext.RequestAborted.IsCancellationRequested)
        {
            // Client went away; nothing useful to write.
            httpContext.Response.StatusCode = 499;
            return true;
        }

        var (status, body) = exception switch
        {
            RequestValidationException v => (StatusCodes.Status400BadRequest,
                (object)ApiResponse<IReadOnlyDictionary<string, string[]>>.Fail(v.Message, v.Errors)),
            NotFoundException => (StatusCodes.Status404NotFound, Fail(exception.Message)),
            UnauthorizedException => (StatusCodes.Status401Unauthorized, Fail(exception.Message)),
            ForbiddenException => (StatusCodes.Status403Forbidden, Fail(exception.Message)),
            ConflictException => (StatusCodes.Status409Conflict, Fail(exception.Message)),
            BusinessRuleException => (StatusCodes.Status422UnprocessableEntity, Fail(exception.Message)),
            DependencyUnavailableException => (StatusCodes.Status503ServiceUnavailable, Fail(exception.Message)),
            _ => (StatusCodes.Status500InternalServerError, Fail("An unexpected error occurred. Please try again later.")),
        };

        if (status >= 500)
        {
            logger.LogError(exception, "Request {Method} {Path} failed (trace {TraceId})",
                httpContext.Request.Method, httpContext.Request.Path, httpContext.TraceIdentifier);
        }
        else
        {
            logger.LogInformation("Request {Method} {Path} returned {Status}: {ExceptionType}",
                httpContext.Request.Method, httpContext.Request.Path, status, exception.GetType().Name);
        }

        httpContext.Response.StatusCode = status;
        await httpContext.Response.WriteAsJsonAsync(body, body.GetType(), cancellationToken);
        return true;
    }

    private static object Fail(string message) => ApiResponse<object>.Fail(message);
}
