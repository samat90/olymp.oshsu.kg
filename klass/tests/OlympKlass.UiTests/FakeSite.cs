using System.Collections.Concurrent;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Text.Json;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using OlympKlass.Core.Direct;
using OlympKlass.Core.Protocol;
using OlympKlass.Core.Screen;

namespace OlympKlass.UiTests;

/// <summary>
/// olymp.oshsu.kg on this computer for the tests of the teacher's window: the same calls and answers, three
/// computers, and a pupil's side that answers direct-link offers for «ПК-1» (the real DirectSession).
/// </summary>
public sealed class FakeSite : IDisposable, IDirectHost
{
    public const int ScreenW = 1024, ScreenH = 640;
    private readonly HttpListener _http = new();
    private readonly CancellationTokenSource _cts = new();
    private readonly ConcurrentDictionary<string, string?> _answers = new();
    private readonly List<DirectSession> _sessions = [];
    private readonly byte[] _tiles;
    private readonly List<TileRecord> _records;
    private readonly byte[] _thumb;
    private int _tokenPolls;

    public readonly ConcurrentQueue<string> Actions = new();
    public readonly ConcurrentQueue<InputEvent> Input = new();
    public readonly ConcurrentQueue<string> RelayInput = new();
    public string Url { get; }
    public bool Locked2 { get; set; } = true;
    public string Name1 { get; set; } = "ПК-1";
    public bool Deleted2 { get; set; }

    public FakeSite()
    {
        int port;
        using (var probe = new TcpListener(IPAddress.Loopback, 0))
        {
            probe.Start();
            port = ((IPEndPoint)probe.LocalEndpoint).Port;
        }
        Url = $"http://127.0.0.1:{port}";
        (_records, _thumb) = Pictures.Make();
        _tiles = TileCodec.Encode(_records);
        _http.Prefixes.Add(Url + "/");
        _http.Start();
        _ = Task.Run(LoopAsync);
    }

    private async Task LoopAsync()
    {
        while (!_cts.IsCancellationRequested)
        {
            HttpListenerContext ctx;
            try { ctx = await _http.GetContextAsync(); }
            catch { return; }
            _ = Task.Run(() => Handle(ctx));
        }
    }

    private static string Body(HttpListenerRequest r)
    {
        using var reader = new StreamReader(r.InputStream, Encoding.UTF8);
        return reader.ReadToEnd();
    }

    private async Task Handle(HttpListenerContext ctx)
    {
        var req = ctx.Request;
        var resp = ctx.Response;
        string path = req.Url!.AbsolutePath;
        try
        {
            bool authed = req.Headers["Authorization"] == "Teacher test-token";
            if (path == "/pc/app/login") { Json(resp, new { code = "TEST-CODE", secret = "s", url = Url + "/pc/app/allow/TEST-CODE", interval = 1, expires = 600 }); return; }
            if (path == "/pc/app/token")
            {
                if (Interlocked.Increment(ref _tokenPolls) < 2) { Json(resp, new { wait = true }, 202); return; }
                Json(resp, new { token = "test-token", username = "teacher", name = "Учитель Тест" });
                return;
            }
            if (!authed) { Json(resp, new { error = "unauthorized" }, 401); return; }
            switch (path)
            {
                case "/pc/app/me": Json(resp, new { username = "teacher", name = "Учитель Тест", code = "123456", developer = false }); return;
                case "/pc/app/logout": Json(resp, new { ok = true }); return;
                case "/pc/watch": Body(req); Json(resp, new { ok = true }); return;
                case "/pc/state": Json(resp, State(req.QueryString["room"] ?? "all")); return;
                case "/pc/action":
                    string body = Body(req);
                    Actions.Enqueue(body);
                    using (var doc = JsonDocument.Parse(body))
                    {
                        string action = doc.RootElement.GetProperty("action").GetString()!;
                        if (action == "rename") Name1 = doc.RootElement.GetProperty("name").GetString()!;
                        if (action == "delete") Deleted2 = true;
                    }
                    Json(resp, new { ok = true, count = 1 });
                    return;
                case "/pc/group": Actions.Enqueue("group " + Body(req)); Json(resp, new { ok = true, id = 77, name = "Новая" }); return;
                case "/pc/code": Json(resp, new { code = "654321" }); return;
            }
            var parts = path.Split('/', StringSplitOptions.RemoveEmptyEntries);
            if (parts.Length == 3 && parts[0] == "pc" && int.TryParse(parts[1], out int id))
            {
                switch (parts[2])
                {
                    case "thumb": Bytes(resp, _thumb, "image/jpeg"); return;
                    case "frame":
                        long since = long.TryParse(req.QueryString["since"], out var s) ? s : 0;
                        resp.Headers["X-Seq"] = "1";
                        resp.Headers["X-Screen"] = $"{ScreenW}x{ScreenH}";
                        resp.Headers["X-Online"] = "1";
                        if (since == 0) Bytes(resp, _tiles, "application/octet-stream");
                        else { resp.StatusCode = 204; resp.Close(); }
                        return;
                    case "input": RelayInput.Enqueue(Body(req)); Json(resp, new { ok = true }); return;
                    case "stop": Json(resp, new { ok = true }); return;
                    case "rtc": await Rtc(ctx, id); return;
                }
            }
            Json(resp, new { error = "not found" }, 404);
        }
        catch (Exception e)
        {
            try { Json(resp, new { error = e.Message }, 500); } catch { }
        }
    }

    private async Task Rtc(HttpListenerContext ctx, int computer)
    {
        var req = ctx.Request;
        if (req.HttpMethod == "POST")
        {
            using var doc = JsonDocument.Parse(Body(req));
            if (doc.RootElement.TryGetProperty("alive", out _)) { Json(ctx.Response, new { ok = true }); return; }
            string offerId = Guid.NewGuid().ToString("N")[..16];
            Json(ctx.Response, new { id = offerId });
            string sdp = doc.RootElement.GetProperty("sdp").GetString()!;
            // Only «ПК-1» has a direct path; «ПК-2» answers through the site.
            if (computer != 1) { _answers[offerId] = null; return; }
            var (session, answer) = await DirectSession.AcceptAsync(offerId, sdp, this);
            if (session is not null) lock (_sessions) _sessions.Add(session);
            _answers[offerId] = answer;
            return;
        }
        string? id = req.QueryString["id"];
        if (id is null || !_answers.TryGetValue(id, out var sdpAnswer)) { ctx.Response.StatusCode = 204; ctx.Response.Close(); return; }
        if (sdpAnswer is null) Json(ctx.Response, new { error = "busy" });
        else Json(ctx.Response, new { sdp = sdpAnswer });
    }

    private object State(string room) => new
    {
        room,
        computers = Computers(room),
        groups = new object[]
        {
            new { id = 5, name = "9А", total = 2, online = 2, share = Array.Empty<object>() },
            new { id = 6, name = "Информатика 8", total = 0, online = 0, share = Array.Empty<object>() },
            new { id = 9, name = "Кабинет 204", total = 1, online = 0, shared = true, owner = "Айбек Тестов" },
        },
        total = Deleted2 ? 2 : 3,
        online = Deleted2 ? 1 : 2,
        none = new { total = 0, online = 0 },
    };

    private object[] Computers(string room)
    {
        var all = new List<object>
        {
            new { id = 1, name = Name1, group = 5, locked = false, online = true, user = "Айгерим", os = "Windows 11", version = "1.0.9", lan = "192.168.1.11", thumb = 1, mine = true, locked_by = "", live_by = "" },
            new { id = 10, name = "ПК-10", group = 9, locked = false, online = false, user = "", os = "Windows 10", version = "1.0.9", lan = "192.168.1.20", thumb = 0, mine = false, locked_by = "", live_by = "" },
        };
        if (!Deleted2)
            all.Insert(1, new { id = 2, name = "ПК-2", group = 5, locked = Locked2, online = true, user = "Бакыт", os = "Windows 10", version = "1.0.9", lan = "192.168.1.12", thumb = 1, mine = true, locked_by = "", live_by = "Айбек Тестов" });
        return room switch
        {
            "5" => all.Where(c => (int)c.GetType().GetProperty("group")!.GetValue(c)! == 5).ToArray(),
            "9" => all.Where(c => (int)c.GetType().GetProperty("group")!.GetValue(c)! == 9).ToArray(),
            "6" or "none" => [],
            _ => all.ToArray(),
        };
    }

    private static void Json(HttpListenerResponse resp, object value, int status = 200)
    {
        var data = JsonSerializer.SerializeToUtf8Bytes(value);
        resp.StatusCode = status;
        resp.ContentType = "application/json; charset=utf-8";
        resp.ContentLength64 = data.Length;
        resp.OutputStream.Write(data);
        resp.Close();
    }

    private static void Bytes(HttpListenerResponse resp, byte[] data, string type)
    {
        resp.ContentType = type;
        resp.ContentLength64 = data.Length;
        resp.OutputStream.Write(data);
        resp.Close();
    }

    // ---- the pupil's side of «ПК-1» ----

    public Task<DirectFrame?> CaptureFrameAsync(string stream, bool full, int quality, CancellationToken ct) =>
        Task.FromResult<DirectFrame?>(new DirectFrame(ScreenW, ScreenH, full ? _records.Count : 0, full ? _tiles : []));

    public void DropStream(string stream) { }
    public Task<byte[]?> CaptureThumbAsync(CancellationToken ct) => Task.FromResult<byte[]?>(_thumb);

    public Task SendInputAsync(IReadOnlyList<InputEvent> events, CancellationToken ct)
    {
        foreach (var e in events) Input.Enqueue(e);
        return Task.CompletedTask;
    }

    public void CtrlAltDel() => Input.Enqueue(InputEvent.Cad());
    public string DownloadDirectory() => Path.Combine(Path.GetTempPath(), "olymp-ui-files");
    public (int Width, int Height) ScreenSize => (ScreenW, ScreenH);

    public readonly string Explorer = Path.Combine(Path.GetTempPath(), "olymp-ui-explorer");
    public Task<string?> DropFolderAsync(int x, int y, CancellationToken ct)
    {
        Directory.CreateDirectory(Explorer);
        return Task.FromResult<string?>(Explorer);
    }
    public string ClipDirectory() { string d = Path.Combine(Path.GetTempPath(), "olymp-ui-clip"); Directory.CreateDirectory(d); return d; }
    public readonly ConcurrentQueue<ClipContent> Clips = new();
    public Task SetClipboardAsync(ClipContent content, CancellationToken ct) { Clips.Enqueue(content); return Task.CompletedTask; }
    public event Action<ClipContent>? ClipboardChanged;
    public void Copy(ClipContent c) => ClipboardChanged?.Invoke(c);

    public void Dispose()
    {
        _cts.Cancel();
        lock (_sessions) foreach (var s in _sessions) s.Dispose();
        try { _http.Stop(); } catch { }
    }
}

/// <summary>A test picture of a desktop, cut into 128×128 JPEG tiles, and its small screenshot.</summary>
internal static class Pictures
{
    public static (List<TileRecord> Tiles, byte[] Thumb) Make()
    {
        (List<TileRecord>, byte[])? result = null;
        var t = new Thread(() =>
        {
            var visual = new DrawingVisual();
            using (var dc = visual.RenderOpen())
            {
                dc.DrawRectangle(new LinearGradientBrush(Color.FromRgb(30, 58, 95), Color.FromRgb(60, 110, 160), 45), null,
                    new Rect(0, 0, FakeSite.ScreenW, FakeSite.ScreenH));
                dc.DrawRectangle(Brushes.White, null, new Rect(120, 90, 560, 360));
                dc.DrawRectangle(new SolidColorBrush(Color.FromRgb(245, 179, 1)), null, new Rect(120, 90, 560, 36));
                var text = new FormattedText("Рабочий стол ученика", System.Globalization.CultureInfo.GetCultureInfo("ru-RU"),
                    FlowDirection.LeftToRight, new Typeface("Segoe UI"), 32, Brushes.Black, 1.0);
                dc.DrawText(text, new Point(150, 160));
                dc.DrawRectangle(new SolidColorBrush(Color.FromRgb(15, 23, 42)), null, new Rect(0, FakeSite.ScreenH - 48, FakeSite.ScreenW, 48));
            }
            var full = new RenderTargetBitmap(FakeSite.ScreenW, FakeSite.ScreenH, 96, 96, PixelFormats.Pbgra32);
            full.Render(visual);
            var tiles = new List<TileRecord>();
            foreach (var r in TileDiffer.AllTiles(FakeSite.ScreenW, FakeSite.ScreenH))
                tiles.Add(new TileRecord(r, Jpeg(new CroppedBitmap(full, new Int32Rect(r.X, r.Y, r.W, r.H)))));
            var small = new TransformedBitmap(full, new ScaleTransform(320.0 / FakeSite.ScreenW, 320.0 / FakeSite.ScreenW));
            result = (tiles, Jpeg(small));
        });
        t.SetApartmentState(ApartmentState.STA);
        t.Start();
        t.Join();
        return result!.Value;
    }

    private static byte[] Jpeg(BitmapSource src)
    {
        var enc = new JpegBitmapEncoder { QualityLevel = 80 };
        enc.Frames.Add(BitmapFrame.Create(src));
        using var ms = new MemoryStream();
        enc.Save(ms);
        return ms.ToArray();
    }
}
