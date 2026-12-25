using System.Net;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using OlympKlass.Core.Protocol;

namespace OlympKlass.Core.Teacher;

public sealed class TeacherUnauthorizedException() : Exception("unauthorized");

/// <summary>The site refused with a message for the teacher ({"error": "..."}).</summary>
public sealed class TeacherApiException(HttpStatusCode status, string message) : Exception(message)
{
    public HttpStatusCode Status { get; } = status;
}

public sealed class LoginStart
{
    [JsonPropertyName("code")] public string Code { get; set; } = "";
    [JsonPropertyName("secret")] public string Secret { get; set; } = "";
    [JsonPropertyName("url")] public string Url { get; set; } = "";
    [JsonPropertyName("interval")] public int Interval { get; set; } = 2;
    [JsonPropertyName("expires")] public int Expires { get; set; } = 600;
}

public enum LoginState { Waiting, Done, Gone }

public sealed record LoginResult(LoginState State, string? Token = null, string? Username = null, string? Name = null, string? Error = null);

public sealed class TeacherMe
{
    [JsonPropertyName("username")] public string Username { get; set; } = "";
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("code")] public string Code { get; set; } = "";
    [JsonPropertyName("developer")] public bool Developer { get; set; }
}

public sealed class PcInfo
{
    [JsonPropertyName("id")] public int Id { get; set; }
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("group")] public int? Group { get; set; }
    [JsonPropertyName("locked")] public bool Locked { get; set; }
    [JsonPropertyName("online")] public bool Online { get; set; }
    [JsonPropertyName("user")] public string User { get; set; } = "";
    [JsonPropertyName("os")] public string Os { get; set; } = "";
    [JsonPropertyName("version")] public string Version { get; set; } = "";
    [JsonPropertyName("lan")] public string Lan { get; set; } = "";
    /// <summary>"" up to date, "old" updates itself, "manual" the first program that has to be reinstalled.</summary>
    [JsonPropertyName("update")] public string Update { get; set; } = "";
    [JsonPropertyName("update_error")] public string UpdateError { get; set; } = "";
    [JsonPropertyName("mac")] public string Mac { get; set; } = "";
    [JsonPropertyName("net")] public string Net { get; set; } = "";
    [JsonPropertyName("thumb")] public long Thumb { get; set; }
    [JsonPropertyName("mine")] public bool Mine { get; set; } = true;
    [JsonPropertyName("locked_by")] public string LockedBy { get; set; } = "";
    [JsonPropertyName("live_by")] public string LiveBy { get; set; } = "";
}

public sealed class ShareInfo
{
    [JsonPropertyName("username")] public string Username { get; set; } = "";
    [JsonPropertyName("name")] public string Name { get; set; } = "";
}

public sealed class GroupInfo
{
    [JsonPropertyName("id")] public int Id { get; set; }
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("total")] public int Total { get; set; }
    [JsonPropertyName("online")] public int Online { get; set; }
    [JsonPropertyName("shared")] public bool Shared { get; set; }
    [JsonPropertyName("owner")] public string Owner { get; set; } = "";
    [JsonPropertyName("share")] public List<ShareInfo> Share { get; set; } = [];
}

public sealed class CountInfo
{
    [JsonPropertyName("total")] public int Total { get; set; }
    [JsonPropertyName("online")] public int Online { get; set; }
}

public sealed class TeacherState
{
    [JsonPropertyName("room")] public string Room { get; set; } = "all";
    [JsonPropertyName("computers")] public List<PcInfo> Computers { get; set; } = [];
    [JsonPropertyName("groups")] public List<GroupInfo> Groups { get; set; } = [];
    [JsonPropertyName("total")] public int Total { get; set; }
    [JsonPropertyName("online")] public int Online { get; set; }
    [JsonPropertyName("none")] public CountInfo None { get; set; } = new();
}

public sealed record RelayFrame(long Seq, int Width, int Height, bool Online, byte[] Tiles);

/// <summary>The calls of the teacher's program: the same rights as «Мои компьютеры», with "Authorization: Teacher".</summary>
public sealed class TeacherApi(HttpClient http, string baseUrl, string version)
{
    public static readonly TimeSpan RequestTimeout = TimeSpan.FromSeconds(20);
    private readonly Uri _base = new(baseUrl.TrimEnd('/') + "/");

    public string? Token { get; set; }
    public string BaseUrl => _base.ToString().TrimEnd('/');

    // ---- sign-in through the site ----

    public async Task<LoginStart> StartLoginAsync(string machine, CancellationToken ct = default)
    {
        var body = await SendJsonAsync(HttpMethod.Post, "pc/app/login", new Dictionary<string, string> { ["name"] = machine }, auth: false, ct);
        return Parse<LoginStart>(body);
    }

    public async Task<LoginResult> PollLoginAsync(string secret, CancellationToken ct = default)
    {
        using var msg = Request(HttpMethod.Post, "pc/app/token", auth: false);
        msg.Content = Json(new Dictionary<string, string> { ["secret"] = secret });
        using var resp = await SendAsync(msg, ct);
        string text = await resp.Content.ReadAsStringAsync(ct);
        if (resp.StatusCode == HttpStatusCode.Accepted) return new LoginResult(LoginState.Waiting);
        if (resp.IsSuccessStatusCode)
        {
            using var doc = JsonDocument.Parse(text);
            var r = doc.RootElement;
            return new LoginResult(LoginState.Done, Str(r, "token"), Str(r, "username"), Str(r, "name"));
        }
        if (resp.StatusCode == HttpStatusCode.Gone) return new LoginResult(LoginState.Gone, Error: ErrorOf(text));
        throw new TeacherApiException(resp.StatusCode, ErrorOf(text) ?? resp.StatusCode.ToString());
    }

    public async Task<TeacherMe> MeAsync(CancellationToken ct = default) => Parse<TeacherMe>(await SendJsonAsync(HttpMethod.Get, "pc/app/me", null, true, ct));

    public async Task LogoutAsync(CancellationToken ct = default) => await SendJsonAsync(HttpMethod.Post, "pc/app/logout", new { }, true, ct);

    // ---- computers and groups ----

    public async Task<TeacherState> StateAsync(string room, CancellationToken ct = default) =>
        Parse<TeacherState>(await SendJsonAsync(HttpMethod.Get, "pc/state?room=" + Uri.EscapeDataString(room), null, true, ct));

    /// <summary>The computers of this room poll often and send small screenshots for a while.</summary>
    public async Task WatchAsync(string room, CancellationToken ct = default) =>
        await SendFormAsync("pc/watch", [new("room", room)], ct);

    /// <summary>The window was closed, minimized or another group opened: the computers go back to the rare poll.</summary>
    public async Task UnwatchAsync(string room, CancellationToken ct = default) =>
        await SendFormAsync("pc/watch", [new("room", room), new("leave", "1")], ct);

    /// <summary>«Включить»: how many got a computer that is on next to them, and the names of those that have none.</summary>
    public async Task<(int Count, List<string> NoPath)> WakeAsync(IEnumerable<int> ids, CancellationToken ct = default)
    {
        var body = await SendJsonAsync(HttpMethod.Post, "pc/action", new Dictionary<string, object?> { ["action"] = "wake", ["ids"] = ids.ToArray() }, true, ct);
        using var doc = JsonDocument.Parse(body);
        var root = doc.RootElement;
        var names = new List<string>();
        if (root.TryGetProperty("nopath", out var np) && np.ValueKind == JsonValueKind.Array)
            foreach (var n in np.EnumerateArray()) if (n.GetString() is { } s) names.Add(s);
        return (root.TryGetProperty("count", out var c) ? c.GetInt32() : 0, names);
    }

    /// <summary>lock, unlock, message (text, full), clipboard (text), rename (name), move (to), delete, shutdown, restart.</summary>
    public async Task<int> ActionAsync(string action, IEnumerable<int> ids, string? text = null, bool full = false,
        string? name = null, string? to = null, CancellationToken ct = default)
    {
        var data = new Dictionary<string, object?> { ["action"] = action, ["ids"] = ids.ToArray() };
        if (text is not null) data["text"] = text;
        if (full) data["full"] = true;
        if (name is not null) data["name"] = name;
        if (to is not null) data["to"] = to;
        var body = await SendJsonAsync(HttpMethod.Post, "pc/action", data, true, ct);
        using var doc = JsonDocument.Parse(body);
        return doc.RootElement.TryGetProperty("count", out var c) ? c.GetInt32() : 0;
    }

    public async Task<int> SendFileAsync(IEnumerable<int> ids, Stream file, string name, CancellationToken ct = default)
    {
        using var form = new MultipartFormDataContent();
        foreach (int id in ids) form.Add(new StringContent(id.ToString()), "ids");
        var content = new StreamContent(file);
        content.Headers.ContentType = new MediaTypeHeaderValue("application/octet-stream");
        form.Add(content, "file", name);
        using var msg = Request(HttpMethod.Post, "pc/file", auth: true);
        msg.Content = form;
        using var cts = CancellationTokenSource.CreateLinkedTokenSource(ct);
        cts.CancelAfter(TimeSpan.FromMinutes(10));
        using var resp = await http.SendAsync(msg, cts.Token);
        string body = await Ensure(resp, cts.Token);
        using var doc = JsonDocument.Parse(body);
        return doc.RootElement.TryGetProperty("count", out var c) ? c.GetInt32() : 0;
    }

    /// <summary>Creates (no id), renames, or with <paramref name="delete"/> removes a group. Returns its id.</summary>
    public async Task<int> GroupAsync(int? id, string? name, bool delete = false, CancellationToken ct = default)
    {
        var fields = new List<KeyValuePair<string, string>>();
        if (id is not null) fields.Add(new("id", id.Value.ToString()));
        if (name is not null) fields.Add(new("name", name));
        if (delete) fields.Add(new("delete", "1"));
        var body = await SendFormAsync("pc/group", fields, ct);
        using var doc = JsonDocument.Parse(body);
        return doc.RootElement.TryGetProperty("id", out var v) && v.ValueKind == JsonValueKind.Number ? v.GetInt32() : id ?? 0;
    }

    public async Task<List<ShareInfo>> ShareAsync(int group, string username, bool remove = false, CancellationToken ct = default)
    {
        var fields = new List<KeyValuePair<string, string>> { new("id", group.ToString()), new("username", username) };
        if (remove) fields.Add(new("remove", "1"));
        var body = await SendFormAsync("pc/share", fields, ct);
        using var doc = JsonDocument.Parse(body);
        return doc.RootElement.TryGetProperty("share", out var s) ? s.Deserialize<List<ShareInfo>>() ?? [] : [];
    }

    public async Task<string> NewCodeAsync(CancellationToken ct = default)
    {
        var body = await SendFormAsync("pc/code", [], ct);
        using var doc = JsonDocument.Parse(body);
        return Str(doc.RootElement, "code") ?? "";
    }

    public async Task<byte[]?> ThumbAsync(int id, CancellationToken ct = default)
    {
        using var msg = Request(HttpMethod.Get, $"pc/{id}/thumb", auth: true);
        using var resp = await SendAsync(msg, ct);
        if (resp.StatusCode == HttpStatusCode.NotFound) return null;
        if (resp.StatusCode == HttpStatusCode.Unauthorized) throw new TeacherUnauthorizedException();
        if (!resp.IsSuccessStatusCode) return null;
        return await resp.Content.ReadAsByteArrayAsync(ct);
    }

    // ---- the screen through the site ----

    public async Task<RelayFrame> FrameAsync(int id, long since, CancellationToken ct = default)
    {
        using var msg = Request(HttpMethod.Get, $"pc/{id}/frame?since={since}", auth: true);
        using var resp = await SendAsync(msg, ct);
        if (resp.StatusCode == HttpStatusCode.Unauthorized) throw new TeacherUnauthorizedException();
        if (resp.StatusCode != HttpStatusCode.NoContent && !resp.IsSuccessStatusCode) await Ensure(resp, ct);
        long seq = long.TryParse(Header(resp, "X-Seq"), out var s) ? s : 0;
        var size = (Header(resp, "X-Screen") ?? "0x0").Split('x');
        int w = size.Length == 2 && int.TryParse(size[0], out var a) ? a : 0;
        int h = size.Length == 2 && int.TryParse(size[1], out var b) ? b : 0;
        bool online = Header(resp, "X-Online") == "1";
        byte[] tiles = resp.StatusCode == HttpStatusCode.NoContent ? [] : await resp.Content.ReadAsByteArrayAsync(ct);
        return new RelayFrame(seq, w, h, online, tiles);
    }

    public async Task InputAsync(int id, IReadOnlyList<InputEvent> events, CancellationToken ct = default) =>
        await SendJsonAsync(HttpMethod.Post, $"pc/{id}/input", new { events }, true, ct);

    public async Task StopAsync(int id, CancellationToken ct = default) =>
        await SendJsonAsync(HttpMethod.Post, $"pc/{id}/stop", new { }, true, ct);

    // ---- the direct link: the site only passes the offer and the answer ----

    public async Task<string> RtcOfferAsync(int id, string sdp, string kind, CancellationToken ct = default)
    {
        var body = await SendJsonAsync(HttpMethod.Post, $"pc/{id}/rtc", new { sdp, kind }, true, ct);
        using var doc = JsonDocument.Parse(body);
        return Str(doc.RootElement, "id") ?? throw new TeacherApiException(HttpStatusCode.OK, "no id");
    }

    /// <summary>The answer, null while the computer has not answered; an exception when it refused or the offer is gone.</summary>
    public async Task<string?> RtcAnswerAsync(int id, string offer, CancellationToken ct = default)
    {
        using var msg = Request(HttpMethod.Get, $"pc/{id}/rtc?id={Uri.EscapeDataString(offer)}", auth: true);
        using var resp = await SendAsync(msg, ct);
        if (resp.StatusCode == HttpStatusCode.NoContent) return null;
        string body = await Ensure(resp, ct);
        using var doc = JsonDocument.Parse(body);
        string? error = Str(doc.RootElement, "error");
        if (error is not null) throw new TeacherApiException(resp.StatusCode, error);
        return Str(doc.RootElement, "sdp");
    }

    public async Task RtcAliveAsync(int id, CancellationToken ct = default) =>
        await SendJsonAsync(HttpMethod.Post, $"pc/{id}/rtc", new { alive = true }, true, ct);

    /// <summary>Offer through the site, then ask for the answer every 300 ms for up to <paramref name="wait"/> (25 s).</summary>
    public Func<string, CancellationToken, Task<string?>> Signal(int id, string kind, TimeSpan? wait = null) => async (sdp, ct) =>
    {
        string offer = await RtcOfferAsync(id, sdp, kind, ct);
        // A computer at rest polls every 15 s: give it time to see the offer.
        var end = DateTime.UtcNow + (wait ?? TimeSpan.FromSeconds(25));
        while (DateTime.UtcNow < end)
        {
            string? answer;
            try
            {
                answer = await RtcAnswerAsync(id, offer, ct);
            }
            catch (TeacherApiException)
            {
                return null;
            }
            if (!string.IsNullOrEmpty(answer)) return answer;
            await Task.Delay(300, ct);
        }
        return null;
    };

    // ---- plumbing ----

    private HttpRequestMessage Request(HttpMethod method, string relative, bool auth)
    {
        var msg = new HttpRequestMessage(method, new Uri(_base, relative));
        msg.Headers.UserAgent.Add(new ProductInfoHeaderValue("OlympKlass", version));
        msg.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue("application/json"));
        if (auth)
        {
            if (string.IsNullOrEmpty(Token)) throw new TeacherUnauthorizedException();
            msg.Headers.Authorization = new AuthenticationHeaderValue("Teacher", Token);
        }
        return msg;
    }

    private async Task<HttpResponseMessage> SendAsync(HttpRequestMessage msg, CancellationToken ct)
    {
        using var cts = CancellationTokenSource.CreateLinkedTokenSource(ct);
        cts.CancelAfter(RequestTimeout);
        return await http.SendAsync(msg, cts.Token);
    }

    private async Task<string> SendJsonAsync(HttpMethod method, string path, object? body, bool auth, CancellationToken ct)
    {
        using var msg = Request(method, path, auth);
        if (body is not null) msg.Content = Json(body);
        using var resp = await SendAsync(msg, ct);
        return await Ensure(resp, ct);
    }

    private async Task<string> SendFormAsync(string path, IEnumerable<KeyValuePair<string, string>> fields, CancellationToken ct)
    {
        using var msg = Request(HttpMethod.Post, path, auth: true);
        msg.Content = new FormUrlEncodedContent(fields);
        using var resp = await SendAsync(msg, ct);
        return await Ensure(resp, ct);
    }

    private static async Task<string> Ensure(HttpResponseMessage resp, CancellationToken ct)
    {
        string text = await resp.Content.ReadAsStringAsync(ct);
        if (resp.StatusCode == HttpStatusCode.Unauthorized) throw new TeacherUnauthorizedException();
        if (!resp.IsSuccessStatusCode)
            throw new TeacherApiException(resp.StatusCode, ErrorOf(text) ?? "Ошибка " + (int)resp.StatusCode);
        return text;
    }

    private static ByteArrayContent Json(object value)
    {
        var c = new ByteArrayContent(Protocol.Json.SerializeToUtf8(value));
        c.Headers.ContentType = new MediaTypeHeaderValue("application/json") { CharSet = "utf-8" };
        return c;
    }

    private static T Parse<T>(string text) where T : new() =>
        Protocol.Json.Deserialize<T>(text) ?? new T();

    private static string? Str(JsonElement e, string name) =>
        e.ValueKind == JsonValueKind.Object && e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() : null;

    private static string? ErrorOf(string text)
    {
        try
        {
            using var doc = JsonDocument.Parse(text);
            return Str(doc.RootElement, "error");
        }
        catch (JsonException)
        {
            return null;
        }
    }

    private static string? Header(HttpResponseMessage resp, string name) =>
        resp.Headers.TryGetValues(name, out var v) ? v.FirstOrDefault() : null;
}
