using System.Net;
using System.Net.Http.Headers;
using Raah.Client.State;

namespace Raah.Client.Services;

/// <summary>Attaches the access token; on 401 refreshes once and retries the request; otherwise the session is signed out.</summary>
public sealed class AuthorizedHandler(AuthSession session) : DelegatingHandler
{
    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
    {
        // Buffer the body so the request can be re-sent after a refresh.
        var body = request.Content is null ? null : await request.Content.ReadAsByteArrayAsync(cancellationToken);
        var contentType = request.Content?.Headers.ContentType;

        var response = await base.SendAsync(WithToken(request, body, contentType, clone: false), cancellationToken);
        if (response.StatusCode != HttpStatusCode.Unauthorized || !await session.TryRefreshAsync())
        {
            return response;
        }

        response.Dispose();
        return await base.SendAsync(WithToken(request, body, contentType, clone: true), cancellationToken);
    }

    private HttpRequestMessage WithToken(HttpRequestMessage original, byte[]? body, MediaTypeHeaderValue? contentType, bool clone)
    {
        var request = original;
        if (clone)
        {
            request = new HttpRequestMessage(original.Method, original.RequestUri);
            foreach (var header in original.Headers.Where(h => h.Key != "Authorization"))
            {
                request.Headers.TryAddWithoutValidation(header.Key, header.Value);
            }
        }

        if (body is not null)
        {
            request.Content = new ByteArrayContent(body);
            request.Content.Headers.ContentType = contentType;
        }

        request.Headers.Authorization = session.AccessToken is null ? null : new AuthenticationHeaderValue("Bearer", session.AccessToken);
        return request;
    }
}
