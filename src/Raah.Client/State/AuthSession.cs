using System.Net.Http.Json;
using Raah.Contracts.DTOs.Auth;
using Raah.Contracts.DTOs.Common;

namespace Raah.Client.State;

/// <summary>The signed-in user for this browser tab. Refresh is single-flight so parallel 401s trigger one refresh.</summary>
public sealed class AuthSession(TokenStore tokens, PublicHttp publicHttp)
{
    private readonly SemaphoreSlim _refreshLock = new(1, 1);
    private bool _restored;

    public string? AccessToken { get; private set; }
    public UserDto? User { get; private set; }
    public bool IsSignedIn => AccessToken is not null;

    public event Action? Changed;

    public async Task RestoreAsync()
    {
        if (_restored)
        {
            return;
        }

        _restored = true;
        if (await tokens.GetRefreshTokenAsync() is not null)
        {
            await TryRefreshAsync();
        }
    }

    public async Task SignInAsync(AuthResponse response)
    {
        AccessToken = response.AccessToken;
        User = response.User;
        await tokens.SetRefreshTokenAsync(response.RefreshToken);
        Changed?.Invoke();
    }

    public async Task SignOutAsync()
    {
        var refresh = await tokens.GetRefreshTokenAsync();
        if (refresh is not null && AccessToken is not null)
        {
            try
            {
                using var request = new HttpRequestMessage(HttpMethod.Post, "api/v1/auth/logout")
                {
                    Content = JsonContent.Create(new RefreshTokenRequest { RefreshToken = refresh }),
                };
                request.Headers.Authorization = new("Bearer", AccessToken);
                await publicHttp.Client.SendAsync(request);
            }
            catch (HttpRequestException)
            {
                // Signing out locally must work even if the server is unreachable.
            }
        }

        await ClearAsync();
    }

    /// <summary>Exchanges the stored refresh token for a new token pair. Returns false (and signs out) if that is not possible.</summary>
    public async Task<bool> TryRefreshAsync()
    {
        var tokenBefore = AccessToken;
        await _refreshLock.WaitAsync();
        try
        {
            if (AccessToken != tokenBefore && AccessToken is not null)
            {
                return true; // another caller already refreshed
            }

            var refresh = await tokens.GetRefreshTokenAsync();
            if (refresh is null)
            {
                await ClearAsync();
                return false;
            }

            var response = await publicHttp.Client.PostAsJsonAsync("api/v1/auth/refresh", new RefreshTokenRequest { RefreshToken = refresh });
            var body = response.IsSuccessStatusCode ? await response.Content.ReadFromJsonAsync<ApiResponse<AuthResponse>>() : null;
            if (body?.Data is null)
            {
                await ClearAsync();
                return false;
            }

            await SignInAsync(body.Data);
            return true;
        }
        catch (HttpRequestException)
        {
            return false;
        }
        finally
        {
            _refreshLock.Release();
        }
    }

    private async Task ClearAsync()
    {
        AccessToken = null;
        User = null;
        await tokens.SetRefreshTokenAsync(null);
        Changed?.Invoke();
    }
}

/// <summary>Unauthenticated client (login, register, refresh). Kept separate so token refresh never recurses through the auth handler.</summary>
public sealed record PublicHttp(HttpClient Client);
