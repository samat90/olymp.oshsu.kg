using System.Net;
using System.Text;

namespace OlympKlass.Tests;

/// <summary>Records requests and answers with a scripted response.</summary>
public sealed class FakeHandler : HttpMessageHandler
{
    public sealed record Seen(HttpMethod Method, Uri Uri, string? Auth, string? ContentType, byte[] Body, string? UserAgent);

    public List<Seen> Requests { get; } = [];
    public Func<HttpRequestMessage, HttpResponseMessage> Respond { get; set; } = _ => new HttpResponseMessage(HttpStatusCode.OK);

    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct)
    {
        byte[] body = request.Content is null ? [] : await request.Content.ReadAsByteArrayAsync(ct);
        Requests.Add(new Seen(
            request.Method,
            request.RequestUri!,
            request.Headers.Authorization?.ToString(),
            request.Content?.Headers.ContentType?.ToString(),
            body,
            request.Headers.UserAgent.ToString()));
        return Respond(request);
    }

    public static HttpResponseMessage Json(HttpStatusCode code, string json) =>
        new(code) { Content = new StringContent(json, Encoding.UTF8, "application/json") };
}
