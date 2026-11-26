using System.Text.Json;
using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.Logging.Abstractions;
using Raah.Api.Infrastructure;
using Raah.Application.Common;

namespace Raah.Api.IntegrationTests;

public sealed class ExceptionHandlingTests
{
    public static TheoryData<Exception, int> Cases => new()
    {
        { new NotFoundException(), StatusCodes.Status404NotFound },
        { new UnauthorizedException(), StatusCodes.Status401Unauthorized },
        { new ForbiddenException(), StatusCodes.Status403Forbidden },
        { new ConflictException("exists"), StatusCodes.Status409Conflict },
        { new BusinessRuleException("rule"), StatusCodes.Status422UnprocessableEntity },
        { new DependencyUnavailableException("down"), StatusCodes.Status503ServiceUnavailable },
        { new RequestValidationException(new Dictionary<string, string[]> { ["email"] = ["Required"] }), StatusCodes.Status400BadRequest },
    };

    [Theory]
    [MemberData(nameof(Cases))]
    public async Task Application_exceptions_map_to_status_and_failure_envelope(Exception exception, int expectedStatus)
    {
        var (status, json) = await HandleAsync(exception);

        Assert.Equal(expectedStatus, status);
        Assert.False(json.GetProperty("success").GetBoolean());
        Assert.Equal(exception.Message, json.GetProperty("message").GetString());
    }

    [Fact]
    public async Task Validation_errors_are_returned_in_data()
    {
        var (_, json) = await HandleAsync(new RequestValidationException(new Dictionary<string, string[]> { ["email"] = ["Required"] }));

        Assert.Equal("Required", json.GetProperty("data").GetProperty("email")[0].GetString());
    }

    [Fact]
    public async Task Unexpected_exception_returns_500_without_leaking_details()
    {
        var (status, json) = await HandleAsync(new InvalidOperationException("Login failed for user 'sa' at Server=prod-db"));

        Assert.Equal(StatusCodes.Status500InternalServerError, status);
        Assert.DoesNotContain("prod-db", json.GetRawText());
    }

    private static async Task<(int Status, JsonElement Json)> HandleAsync(Exception exception)
    {
        var context = new DefaultHttpContext();
        context.Response.Body = new MemoryStream();
        var handler = new ApiExceptionHandler(NullLogger<ApiExceptionHandler>.Instance);

        Assert.True(await handler.TryHandleAsync(context, exception, CancellationToken.None));

        context.Response.Body.Position = 0;
        using var doc = await JsonDocument.ParseAsync(context.Response.Body);
        return (context.Response.StatusCode, doc.RootElement.Clone());
    }
}
