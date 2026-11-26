using System.Net;
using System.Net.Http.Json;
using System.Text.Json;

namespace Raah.Client.Services;

/// <summary>Outcome of an API call, decoded from the server's ApiResponse envelope. Components never see raw HTTP.</summary>
public sealed record ApiResult<T>(bool Success, T? Data, string Message, IReadOnlyDictionary<string, string[]> Errors, HttpStatusCode Status)
{
    public static readonly IReadOnlyDictionary<string, string[]> NoErrors = new Dictionary<string, string[]>();

    public static ApiResult<T> NetworkFailure() =>
        new(false, default, "Could not reach the server. Check your connection and try again.", NoErrors, 0);
}

internal static class ApiCall
{
    public static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

    public static async Task<ApiResult<T>> SendAsync<T>(Func<Task<HttpResponseMessage>> send)
    {
        HttpResponseMessage response;
        try
        {
            response = await send();
        }
        catch (HttpRequestException)
        {
            return ApiResult<T>.NetworkFailure();
        }

        using (response)
        {
            JsonElement root;
            try
            {
                root = await response.Content.ReadFromJsonAsync<JsonElement>(Json);
            }
            catch (JsonException)
            {
                return new(false, default, $"Unexpected response from the server ({(int)response.StatusCode}).", ApiResult<T>.NoErrors, response.StatusCode);
            }

            var success = root.TryGetProperty("success", out var s) && s.ValueKind == JsonValueKind.True;
            var message = root.TryGetProperty("message", out var m) ? m.GetString() ?? string.Empty : string.Empty;
            root.TryGetProperty("data", out var data);

            if (success && response.IsSuccessStatusCode)
            {
                var value = data.ValueKind is JsonValueKind.Undefined or JsonValueKind.Null ? default : data.Deserialize<T>(Json);
                return new(true, value, message, ApiResult<T>.NoErrors, response.StatusCode);
            }

            var errors = response.StatusCode == HttpStatusCode.BadRequest && data.ValueKind == JsonValueKind.Object
                ? data.Deserialize<Dictionary<string, string[]>>(Json) ?? new()
                : new Dictionary<string, string[]>();
            return new(false, default, string.IsNullOrEmpty(message) ? "The request failed." : message, errors, response.StatusCode);
        }
    }
}
