using Microsoft.JSInterop;

namespace Raah.Client.State;

/// <summary>Persists only the refresh token (browser localStorage). The access token lives in memory (see DECISIONS D-006).</summary>
public sealed class TokenStore(IJSRuntime js)
{
    private const string Key = "raah.refreshToken";

    public async Task<string?> GetRefreshTokenAsync()
    {
        try
        {
            return await js.InvokeAsync<string?>("localStorage.getItem", Key);
        }
        catch (JSException)
        {
            return null; // storage unavailable (e.g. private mode): the user signs in again
        }
    }

    public async Task SetRefreshTokenAsync(string? token)
    {
        try
        {
            if (token is null)
            {
                await js.InvokeVoidAsync("localStorage.removeItem", Key);
            }
            else
            {
                await js.InvokeVoidAsync("localStorage.setItem", Key, token);
            }
        }
        catch (JSException)
        {
        }
    }
}
