using System.Net;
using System.Net.Http.Headers;
using System.Text.Json;

namespace OlympKlass.Core.Protocol;

/// <summary>The site removed this computer (401). The token is dead.</summary>
public sealed class UnpairedException() : Exception("unpaired");

public sealed class ApiException(HttpStatusCode status, string? error)
    : Exception($"HTTP {(int)status}{(error is null ? "" : ": " + error)}")
{
    public HttpStatusCode Status { get; } = status;
    public string? Error { get; } = error;
}

public sealed class PairResult
{
    public bool Ok => Response is not null;
    public PairResponse? Response { get; init; }
    public string? Error { get; init; }
    public bool NetworkError { get; init; }
    public int StatusCode { get; init; }
}

/// <summary>HTTP calls of the agent as described in PROTOCOL.md.</summary>
public sealed class ApiClient
{
    public const string DefaultBaseUrl = "https://olymp.oshsu.kg";

    private readonly HttpClient _http;
    private readonly Uri _base;

    public ApiClient(HttpClient http, string? baseUrl = null, string? version = null)
    {
        _http = http;
        string b = string.IsNullOrWhiteSpace(baseUrl) ? DefaultBaseUrl : baseUrl.Trim();
        _base = new Uri(b.TrimEnd('/') + "/");
        Version = version ?? "1.0.0";
    }

    public string? Token { get; set; }
    public string Version { get; }
    public Uri BaseUri => _base;
    public TimeSpan RequestTimeout { get; set; } = TimeSpan.FromSeconds(30);
    public TimeSpan FileTimeout { get; set; } = TimeSpan.FromMinutes(10);

    public async Task<PairResult> PairAsync(PairRequest request, CancellationToken ct = default)
    {
        try
        {
            using var msg = NewRequest(HttpMethod.Post, "pc/api/pair", auth: false);
            msg.Content = JsonContent(request);
            using var cts = Timeout(ct, RequestTimeout);
            using var resp = await _http.SendAsync(msg, cts.Token).ConfigureAwait(false);
            string body = await resp.Content.ReadAsStringAsync(cts.Token).ConfigureAwait(false);
            if (resp.IsSuccessStatusCode)
            {
                var pr = TryParse<PairResponse>(body);
                if (pr is null || string.IsNullOrEmpty(pr.Token))
                    return new PairResult { Error = "Неверный ответ сервера", StatusCode = (int)resp.StatusCode };
                return new PairResult { Response = pr, StatusCode = (int)resp.StatusCode };
            }
            string error = TryParse<ErrorResponse>(body)?.Error ?? $"Ошибка сервера ({(int)resp.StatusCode})";
            return new PairResult { Error = error, StatusCode = (int)resp.StatusCode };
        }
        catch (Exception e) when (e is HttpRequestException || (e is OperationCanceledException && !ct.IsCancellationRequested))
        {
            return new PairResult { Error = "Нет связи с сервером", NetworkError = true };
        }
    }

    /// <summary>The latest program on the site (for the teacher's copy); null when the site does not know one.</summary>
    public async Task<UpdateInfo?> LatestAsync(CancellationToken ct = default)
    {
        using var msg = NewRequest(HttpMethod.Get, "pc/api/version", auth: false);
        using var cts = Timeout(ct, RequestTimeout);
        using var resp = await _http.SendAsync(msg, cts.Token).ConfigureAwait(false);
        string body = await EnsureOk(resp, cts.Token).ConfigureAwait(false);
        var info = TryParse<UpdateInfo>(body);
        return info is null || string.IsNullOrEmpty(info.Version) ? null : info;
    }

    public async Task<PollResponse> PollAsync(PollRequest request, CancellationToken ct = default)
    {
        using var msg = NewRequest(HttpMethod.Post, "pc/api/poll", auth: true);
        msg.Content = JsonContent(request);
        using var cts = Timeout(ct, RequestTimeout);
        using var resp = await _http.SendAsync(msg, cts.Token).ConfigureAwait(false);
        string body = await EnsureOk(resp, cts.Token).ConfigureAwait(false);
        return TryParse<PollResponse>(body) ?? throw new ApiException(resp.StatusCode, "bad json");
    }

    public async Task PostThumbAsync(byte[] jpeg, CancellationToken ct = default)
    {
        using var msg = NewRequest(HttpMethod.Post, "pc/api/thumb", auth: true);
        msg.Content = new ByteArrayContent(jpeg);
        msg.Content.Headers.ContentType = new MediaTypeHeaderValue("image/jpeg");
        using var cts = Timeout(ct, RequestTimeout);
        using var resp = await _http.SendAsync(msg, cts.Token).ConfigureAwait(false);
        await EnsureOk(resp, cts.Token).ConfigureAwait(false);
    }

    /// <summary>Downloads a file into the stream. 404 comes as ApiException.</summary>
    public async Task DownloadFileAsync(int fileId, Stream destination, CancellationToken ct = default)
    {
        using var msg = NewRequest(HttpMethod.Get, $"pc/api/file/{fileId}", auth: true);
        using var cts = Timeout(ct, FileTimeout);
        using var resp = await _http.SendAsync(msg, HttpCompletionOption.ResponseHeadersRead, cts.Token).ConfigureAwait(false);
        if (!resp.IsSuccessStatusCode)
        {
            await EnsureOk(resp, cts.Token).ConfigureAwait(false);
            return;
        }
        await using var src = await resp.Content.ReadAsStreamAsync(cts.Token).ConfigureAwait(false);
        await src.CopyToAsync(destination, 81920, cts.Token).ConfigureAwait(false);
    }

    public async Task<FrameResponse> PostFrameAsync(string session, int width, int height, byte[] tiles, CancellationToken ct = default)
    {
        string path = $"pc/api/frame?session={Uri.EscapeDataString(session)}&w={width}&h={height}";
        using var msg = NewRequest(HttpMethod.Post, path, auth: true);
        msg.Content = new ByteArrayContent(tiles);
        msg.Content.Headers.ContentType = new MediaTypeHeaderValue("application/octet-stream");
        using var cts = Timeout(ct, RequestTimeout);
        using var resp = await _http.SendAsync(msg, cts.Token).ConfigureAwait(false);
        string body = await EnsureOk(resp, cts.Token).ConfigureAwait(false);
        return TryParse<FrameResponse>(body) ?? throw new ApiException(resp.StatusCode, "bad json");
    }

    /// <summary>This computer's answer to a direct-link offer, or why there is none.</summary>
    public async Task PostRtcAnswerAsync(string id, string? sdp, string? error, CancellationToken ct = default)
    {
        using var msg = NewRequest(HttpMethod.Post, "pc/api/rtc", auth: true);
        msg.Content = JsonContent(new Dictionary<string, string?> { ["id"] = id, ["sdp"] = sdp, ["error"] = error });
        using var cts = Timeout(ct, RequestTimeout);
        using var resp = await _http.SendAsync(msg, cts.Token).ConfigureAwait(false);
        await EnsureOk(resp, cts.Token).ConfigureAwait(false);
    }

    private HttpRequestMessage NewRequest(HttpMethod method, string relative, bool auth)
    {
        var msg = new HttpRequestMessage(method, new Uri(_base, relative));
        msg.Headers.UserAgent.Add(new ProductInfoHeaderValue("OlympKlass", Version));
        msg.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue("application/json"));
        if (auth)
        {
            if (string.IsNullOrEmpty(Token)) throw new UnpairedException();
            msg.Headers.Authorization = new AuthenticationHeaderValue("Bearer", Token);
        }
        return msg;
    }

    private static ByteArrayContent JsonContent<T>(T value)
    {
        var c = new ByteArrayContent(Json.SerializeToUtf8(value));
        c.Headers.ContentType = new MediaTypeHeaderValue("application/json") { CharSet = "utf-8" };
        return c;
    }

    private static async Task<string> EnsureOk(HttpResponseMessage resp, CancellationToken ct)
    {
        string body = await resp.Content.ReadAsStringAsync(ct).ConfigureAwait(false);
        if (resp.StatusCode == HttpStatusCode.Unauthorized) throw new UnpairedException();
        if (!resp.IsSuccessStatusCode)
            throw new ApiException(resp.StatusCode, TryParse<ErrorResponse>(body)?.Error);
        return body;
    }

    private static T? TryParse<T>(string body) where T : class
    {
        if (string.IsNullOrWhiteSpace(body)) return null;
        try { return Json.Deserialize<T>(body); }
        catch (JsonException) { return null; }
    }

    private static CancellationTokenSource Timeout(CancellationToken ct, TimeSpan timeout)
    {
        var cts = CancellationTokenSource.CreateLinkedTokenSource(ct);
        if (timeout != System.Threading.Timeout.InfiniteTimeSpan) cts.CancelAfter(timeout);
        return cts;
    }
}
