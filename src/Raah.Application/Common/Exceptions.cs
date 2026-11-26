namespace Raah.Application.Common;

/// <summary>Base for expected application failures. The API maps each subtype to an HTTP status code.</summary>
public abstract class AppException(string message) : Exception(message);

public sealed class NotFoundException(string message = "The requested resource was not found.") : AppException(message);

public sealed class ConflictException(string message) : AppException(message);

public sealed class ForbiddenException(string message = "You do not have permission to perform this action.") : AppException(message);

public sealed class UnauthorizedException(string message = "Authentication is required.") : AppException(message);

/// <summary>A request that is well-formed but violates a business rule (HTTP 422).</summary>
public sealed class BusinessRuleException(string message) : AppException(message);

/// <summary>Input validation failure with per-field messages (HTTP 400).</summary>
public sealed class RequestValidationException(IReadOnlyDictionary<string, string[]> errors, string message = "One or more validation errors occurred.")
    : AppException(message)
{
    public IReadOnlyDictionary<string, string[]> Errors { get; } = errors;
}

/// <summary>A required downstream dependency (e.g. the AI service) is unavailable (HTTP 503).</summary>
public sealed class DependencyUnavailableException(string message) : AppException(message);
