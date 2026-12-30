using System.Diagnostics;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using OlympKlass.Core.Agent;
using OlympKlass.Core.Protocol;
using SIPSorcery.Net;

namespace OlympKlass.Core.Direct;

/// <summary>
/// The pupil's side of one direct link. The teacher's program or page makes the offer; the site hands it over in the
/// poll answer; this side answers with its own addresses on every network card (host candidates). No STUN or TURN:
/// inside a school the addresses are reachable, across subnets too when the routers route; when they are not, the
/// teacher uses the site instead. The installer opens the program in the Windows firewall for private addresses.
/// </summary>
public sealed class DirectSession : IDisposable
{
    public const int LiveFps = 10;
    private const ulong MaxBuffered = 1 << 20;

    private readonly IDirectHost _host;
    private readonly RTCPeerConnection _pc;
    private readonly CancellationTokenSource _cts = new();
    private readonly Action<string>? _log;
    private RTCDataChannel? _dc;
    private DirectChannel? _ch;
    private DateTime _lastHeard = DateTime.UtcNow;
    private volatile bool _live;
    private volatile bool _key = true;
    private volatile bool _clipSync;
    private volatile int _thumbInterval;
    private int _fps = LiveFps;
    private Task? _liveTask;
    private Task? _thumbTask;
    private string? _dropDir;
    private int _closed;

    private DirectSession(string id, IDirectHost host, Action<string>? log)
    {
        Id = id;
        _host = host;
        _log = log;
        _pc = new RTCPeerConnection(new RTCConfiguration { iceServers = [] });
        _pc.ondatachannel += OnChannel;
        _pc.onconnectionstatechange += state =>
        {
            if (state is RTCPeerConnectionState.failed or RTCPeerConnectionState.closed or RTCPeerConnectionState.disconnected)
                Close();
        };
    }

    public string Id { get; }
    private string Stream => "d:" + Id;
    public bool Open => _ch is { Open: true } && _closed == 0;
    public bool Live => Open && _live;
    public bool Thumbs => Open && _thumbInterval > 0;
    public event Action<DirectSession>? Closed;

    /// <summary>Takes the page's offer and returns this side's answer (null when the offer is not a data channel).</summary>
    public static async Task<(DirectSession? Session, string? Answer)> AcceptAsync(string id, string offer, IDirectHost host,
        Action<string>? log = null, CancellationToken ct = default)
    {
        if (string.IsNullOrEmpty(offer) || Encoding.UTF8.GetByteCount(offer) > DirectProtocol.MaxOfferBytes ||
            !offer.Contains("webrtc-datachannel", StringComparison.Ordinal))
            return (null, null);
        var s = new DirectSession(id, host, log);
        try
        {
            var result = s._pc.setRemoteDescription(new RTCSessionDescriptionInit { type = RTCSdpType.offer, sdp = offer });
            if (result != SetDescriptionResultEnum.OK)
            {
                s.Dispose();
                return (null, null);
            }
            var answer = s._pc.createAnswer();
            await s._pc.setLocalDescription(answer).ConfigureAwait(false);
            // Host candidates come at once; wait a little for every network card.
            var clock = Stopwatch.StartNew();
            while (s._pc.iceGatheringState != RTCIceGatheringState.complete && clock.ElapsedMilliseconds < 1500)
                await Task.Delay(50, ct).ConfigureAwait(false);
            _ = s.WatchIdleAsync();
            return (s, s._pc.localDescription.sdp.ToString());
        }
        catch
        {
            s.Dispose();
            throw;
        }
    }

    private void OnChannel(RTCDataChannel dc)
    {
        if (dc.label != DirectProtocol.Channel || _dc is not null)
        {
            dc.close();
            return;
        }
        _dc = dc;
        _ch = new DirectChannel(dc, DirectoryFor);
        _ch.Message += (t, m) => { _lastHeard = DateTime.UtcNow; Handle(t, m); };
        _ch.Binary += (type, data) => { _lastHeard = DateTime.UtcNow; HandleBinary(type, data); };
        _ch.Error += e => _log?.Invoke($"direct {Id}: {e.GetType().Name}: {e.Message}");
        _host.ClipboardChanged += OnClipboard;
        dc.onclose += Close;
        dc.onopen += Hello;
        if (dc.readyState == RTCDataChannelState.open) Hello();
    }

    private void Hello()
    {
        var (w, h) = _host.ScreenSize;
        _ch?.Send(new { t = "hello", w, h, v = 2 });
        _log?.Invoke($"direct {Id} open");
    }

    private string? DirectoryFor(string? to)
    {
        _lastHeard = DateTime.UtcNow;
        return to switch
        {
            FileTargets.Drop => _dropDir ?? _host.DownloadDirectory(),
            FileTargets.Clip => _host.ClipDirectory(),
            _ => _host.DownloadDirectory(),
        };
    }

    private void Handle(string t, JsonElement m)
    {
        switch (t)
        {
            case "live":
                _fps = Int(m, "fps") is > 0 and <= 20 and int f ? f : LiveFps;
                SetLive(Bool(m, "on"));
                break;
            case "key":
                _key = true;
                break;
            case "thumb":
                SetThumbs(Math.Clamp(Int(m, "interval"), 0, 60));
                break;
            case "input" when _live && m.TryGetProperty("events", out var ev):
                var events = (Json.Deserialize<List<InputEvent>>(ev.GetRawText()) ?? []).Take(500).ToList();
                if (events.Any(e => e.Type == InputEventType.Cad)) _host.CtrlAltDel();
                events.RemoveAll(e => e.Type is InputEventType.Unknown or InputEventType.Cad);
                if (events.Count > 0) _ = _host.SendInputAsync(events, _cts.Token);
                break;
            case "clip-sync":
                _clipSync = Bool(m, "on");
                break;
            case "clip" when m.TryGetProperty("text", out var text) && text.ValueKind == JsonValueKind.String:
                _ = SetClipboard(new ClipContent(Text: text.GetString()));
                break;
            case "clip-start":
                _ch!.Receiver.NewBatch();
                Empty(_host.ClipDirectory());
                break;
            case "clip-files":
                if (_ch!.Receiver.Saved.Count > 0) _ = SetClipboard(new ClipContent(Files: [.. _ch.Receiver.Saved]));
                break;
            case "drop":
                _ = PrepareDropAsync(Int(m, "x"), Int(m, "y"));
                break;
            case "drop-end":
                _ch!.Send(new { t = "drop-done", files = _ch.Receiver.Files, dir = Path.GetFileName((_dropDir ?? _host.DownloadDirectory()).TrimEnd('\\', '/')) });
                break;
            case "bye":
                Close();
                break;
        }
    }

    private void HandleBinary(byte type, byte[] data)
    {
        if (type == DirectProtocol.ImageType && data.Length > 1 && data.Length <= DirectProtocol.MaxClipImage)
            _ = SetClipboard(new ClipContent(Png: data[1..]));
    }

    private async Task SetClipboard(ClipContent c)
    {
        try { await _host.SetClipboardAsync(c, _cts.Token).ConfigureAwait(false); }
        catch (Exception e) { _log?.Invoke($"direct {Id} clipboard: {e.Message}"); }
    }

    /// <summary>Files dropped on the picture go into the folder under the cursor (an Explorer window or the desktop).</summary>
    private async Task PrepareDropAsync(int x, int y)
    {
        string? dir = null;
        try { dir = await _host.DropFolderAsync(x, y, _cts.Token).ConfigureAwait(false); }
        catch (Exception e) { _log?.Invoke($"direct {Id} drop: {e.Message}"); }
        _dropDir = string.IsNullOrEmpty(dir) || !Directory.Exists(dir) ? _host.DownloadDirectory() : dir;
        _ch!.Receiver.NewBatch();
        _ch.Send(new { t = "drop-ready", dir = Path.GetFileName(_dropDir.TrimEnd('\\', '/')) });
    }

    /// <summary>The pupil copied something while the teacher controls the screen: it goes into the teacher's clipboard.</summary>
    private void OnClipboard(ClipContent c)
    {
        if (!Live || !_clipSync || _ch is null) return;
        var ch = _ch;
        _ = Task.Run(async () =>
        {
            try
            {
                if (c.Files is { Count: > 0 })
                {
                    var entries = FileTree.Expand(c.Files);
                    long total = entries.Sum(e => e.Size);
                    if (total > DirectProtocol.MaxClipFiles)
                    {
                        ch.Send(new { t = "clip-big", size = total });
                        return;
                    }
                    ch.Send(new { t = "clip-start" });
                    await ch.SendTreeAsync(entries, FileTargets.Clip, null, _cts.Token).ConfigureAwait(false);
                    ch.Send(new { t = "clip-files" });
                }
                else if (c.Png is { Length: > 0 } png && png.Length < DirectProtocol.MaxClipImage)
                {
                    ch.SendBinary([DirectProtocol.ImageType, .. png]);
                }
                else if (c.Text is not null)
                {
                    ch.Send(new { t = "clip", text = c.Text });
                }
            }
            catch (Exception e)
            {
                _log?.Invoke($"direct {Id} clipboard out: {e.Message}");
            }
        });
    }

    public static void Empty(string dir)
    {
        try
        {
            if (!Directory.Exists(dir)) return;
            foreach (var f in Directory.GetFiles(dir)) try { File.Delete(f); } catch { }
            foreach (var d in Directory.GetDirectories(dir)) try { Directory.Delete(d, true); } catch { }
        }
        catch { }
    }

    private static int Int(JsonElement m, string name) => m.TryGetProperty(name, out var v) && v.TryGetInt32(out int i) ? i : 0;
    private static bool Bool(JsonElement m, string name) => m.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.True;

    // ---- screen ----

    private void SetLive(bool on)
    {
        _live = on;
        if (on)
        {
            _key = true;
            if (_liveTask is null || _liveTask.IsCompleted) _liveTask = Task.Run(LiveLoopAsync);
        }
        else
        {
            _host.DropStream(Stream);
        }
    }

    private async Task LiveLoopAsync()
    {
        var ct = _cts.Token;
        var pacer = new LivePacer(_fps);
        var clock = Stopwatch.StartNew();
        TimeSpan lastCapture = TimeSpan.FromDays(-1), lastSend = TimeSpan.FromDays(-1);
        bool first = true;
        try
        {
            while (_live && Open && !ct.IsCancellationRequested)
            {
                var wait = pacer.DelayBeforeCapture(clock.Elapsed - lastCapture);
                if (wait > TimeSpan.Zero) await Task.Delay(wait, ct).ConfigureAwait(false);
                lastCapture = clock.Elapsed;
                // The network is the limit: wait until the viewer has taken what was sent.
                while (Open && _ch!.Buffered > MaxBuffered) await Task.Delay(20, ct).ConfigureAwait(false);
                bool full = _key;
                _key = false;
                var frame = await _host.CaptureFrameAsync(Stream, full, DirectProtocol.DirectQuality, ct).ConfigureAwait(false);
                if (frame is null || frame.Width <= 0)
                {
                    _key = true;
                    await Task.Delay(500, ct).ConfigureAwait(false);
                    continue;
                }
                if (!pacer.ShouldSend(frame.Count, clock.Elapsed - lastSend, first) && !full) continue;
                first = false;
                lastSend = clock.Elapsed;
                if (frame.Tiles.Length == 0) continue;
                foreach (var msg in DirectProtocol.FrameMessages(frame.Width, frame.Height, frame.Tiles))
                    if (!_ch!.SendBinary(msg)) { _key = true; break; }
            }
        }
        catch (OperationCanceledException) { }
        catch (Exception e)
        {
            _log?.Invoke($"direct {Id} live: {e.Message}");
        }
    }

    // ---- small screenshots ----

    private void SetThumbs(int interval)
    {
        _thumbInterval = interval;
        if (interval > 0 && (_thumbTask is null || _thumbTask.IsCompleted)) _thumbTask = Task.Run(ThumbLoopAsync);
    }

    private async Task ThumbLoopAsync()
    {
        var ct = _cts.Token;
        byte[]? lastHash = null;
        DateTime lastSent = DateTime.MinValue;
        try
        {
            while (_thumbInterval > 0 && Open && !ct.IsCancellationRequested)
            {
                var jpeg = await _host.CaptureThumbAsync(ct).ConfigureAwait(false);
                if (jpeg is { Length: > 0 })
                {
                    // An unchanged screen costs nothing but a reminder every half a minute.
                    var hash = SHA256.HashData(jpeg);
                    if (lastHash is null || !hash.AsSpan().SequenceEqual(lastHash) || DateTime.UtcNow - lastSent > TimeSpan.FromSeconds(30))
                    {
                        if (_ch!.SendBinary(DirectProtocol.ThumbMessage(jpeg)))
                        {
                            lastHash = hash;
                            lastSent = DateTime.UtcNow;
                        }
                    }
                }
                await Task.Delay(TimeSpan.FromSeconds(Math.Max(1, _thumbInterval)), ct).ConfigureAwait(false);
            }
        }
        catch (OperationCanceledException) { }
        catch (Exception e)
        {
            _log?.Invoke($"direct {Id} thumb: {e.Message}");
        }
    }

    // ---- the end ----

    private async Task WatchIdleAsync()
    {
        try
        {
            // The viewer says something at least every 10 s; nothing for a minute means it is gone.
            await Task.Delay(TimeSpan.FromSeconds(20), _cts.Token).ConfigureAwait(false);
            if (_dc is null)
            {
                Close();
                return;
            }
            while (!_cts.IsCancellationRequested)
            {
                await Task.Delay(TimeSpan.FromSeconds(5), _cts.Token).ConfigureAwait(false);
                if (DateTime.UtcNow - _lastHeard > DirectProtocol.IdleTimeout) Close();
            }
        }
        catch (OperationCanceledException) { }
    }

    public void Close()
    {
        if (Interlocked.Exchange(ref _closed, 1) == 1) return;
        _live = false;
        _thumbInterval = 0;
        _host.ClipboardChanged -= OnClipboard;
        _cts.Cancel();
        _ch?.Receiver.Drop();
        _ch?.Closed();
        try { _pc.close(); } catch { }
        _host.DropStream(Stream);
        _log?.Invoke($"direct {Id} closed");
        Closed?.Invoke(this);
    }

    public void Dispose()
    {
        Close();
        _cts.Dispose();
    }
}
