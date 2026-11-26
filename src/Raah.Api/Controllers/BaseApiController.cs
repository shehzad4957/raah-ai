using Microsoft.AspNetCore.Mvc;
using Raah.Contracts.DTOs.Common;

namespace Raah.Api.Controllers;

/// <summary>Base for all API controllers: versioned route prefix, JSON, and envelope helpers.
/// Failures are raised as application exceptions and mapped centrally, so controllers only express success.</summary>
[ApiController]
[Produces("application/json")]
public abstract class BaseApiController : ControllerBase
{
    protected ActionResult<ApiResponse<T>> OkResponse<T>(T data, string message = "OK") => Ok(ApiResponse<T>.Ok(data, message));

    protected ActionResult<ApiResponse<T>> CreatedResponse<T>(string? location, T data, string message = "Created") =>
        Created(location, ApiResponse<T>.Ok(data, message));
}
