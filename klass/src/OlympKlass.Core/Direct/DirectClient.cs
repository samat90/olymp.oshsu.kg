using System.Diagnostics;
using System.Text.Json;
using OlympKlass.Core.Protocol;
using OlympKlass.Core.Screen;
using SIPSorcery.Net;

namespace OlympKlass.Core.Direct;

/// <summary>
/// The teacher's side of a direct link: makes the offer, hands it to the site and waits for the pupil's answer
/// (both through the signal function), then talks over the data channel. No STUN or TURN: host addresses only.
/// </summary>
public sealed class DirectClient : IDisposable
{
    public static readonly TimeSpan ConnectTimeout = TimeSpan.FromSeconds(6);
    private static readonly TimeSpan PingEvery = TimeSpan.FromSeconds(10);

    private readonly RTCPeerConnection _pc;
    private readonly CancellationTokenSource _cts = new();
    private readonly string _clipDir;
    private DirectChannel? _ch;
    private readonly TaskCompletionSource<bool> _opened = new(TaskCreationOptions.RunContinuationsAsynchronously);
    private TaskCompletionSource<string>? _dropReady;
    private TaskCompletionSource<(int, string)>? _dropDone;
    private int _closed;

    private DirectClient(string clipDir)
    {
        _clipDir = clipDir;
        _pc = new RTCPeerConnection(new RTCConfiguration { iceServers = [] });
        _pc.onconnectionstatechange += state =>
        {
            if (state is RTCPeerConnectionState.failed or RTCPeerConnectionState.closed or RTCPeerConnectionState.disconnected)
                Close();
        };
    }

    public bool Open => _ch is { Open: true } && _closed == 0;
    public int ScreenWidth { get; private set; }
    public int ScreenHeight { get; private set; }

    /// <summary>Screen tiles: width, height, tiles (raised on a network thread).</summary>
    public event Action<int, int, List<TileRecord>>? Frame;
    public event Action<byte[]>? Thumb;
    public event Action<int, int>? Hello;
    public event Action? Closed;
    /// <summary>The pupil copied text, a picture or files while the teacher controls the screen.</summary>
    public event Action<ClipContent>? Clipboard;
    /// <summary>The pupil copied more files than the clipboard carries (their size in bytes).</summary>
    public event Action<long>? ClipboardTooBig;

    /// <summary>Connects or returns null when no direct path opened in time.</summary>
    /// <param name="signal">Sends the offer through the site and returns the answer (null when there is none).</param>
    /// <param name="clipDirectory">Where files the pupil copies are put for the teacher's clipboard.</param>
    public static async Task<DirectClient?> ConnectAsync(Func<string, CancellationToken, Task<string?>> signal,
        TimeSpan? timeout = null, CancellationToken ct = default, string? clipDirectory = null)
    {
        var c = new DirectClient(clipDirectory ?? Path.Combine(Path.GetTempPath(), "OlympKlass", "clip", Guid.NewGuid().ToString("N")[..8]));
        try
        {
            using var limit = CancellationTokenSource.CreateLinkedTokenSource(ct);
            limit.CancelAfter((timeout ?? ConnectTimeout) + TimeSpan.FromSeconds(30));
            var dc = await c._pc.createDataChannel(DirectProtocol.Channel).ConfigureAwait(false);
            c.Attach(dc);
            var offer = c._pc.createOffer();
            await c._pc.setLocalDescription(offer).ConfigureAwait(false);
            var clock = Stopwatch.StartNew();
            while (c._pc.iceGatheringState != RTCIceGatheringState.complete && clock.ElapsedMilliseconds < 1500)
                await Task.Delay(50, limit.Token).ConfigureAwait(false);
            string? answer = await signal(c._pc.localDescription.sdp.ToString(), limit.Token).ConfigureAwait(false);
            if (string.IsNullOrEmpty(answer))
            {
                c.Dispose();
                return null;
            }
            var result = c._pc.setRemoteDescription(new RTCSessionDescriptionInit { type = RTCSdpType.answer, sdp = answer });
            if (result != SetDescriptionResultEnum.OK)
            {
                c.Dispose();
                return null;
            }
            var opened = await Task.WhenAny(c._opened.Task, Task.Delay(timeout ?? ConnectTimeout, limit.Token)).ConfigureAwait(false);
            if (opened != c._opened.Task || !c.Open)
            {
                c.Dispose();
                return null;
            }
            _ = c.PingLoopAsync();
            return c;
        }
        catch (Exception) when (!ct.IsCancellationRequested)
        {
            c.Dispose();
            return null;
        }
        catch
        {
            c.Dispose();
            throw;
        }
    }

    private void Attach(RTCDataChannel dc)
    {
        _ch = new DirectChannel(dc, to => to == FileTargets.Clip ? _clipDir : null);
        _ch.Message += OnMessage;
        _ch.Binary += OnBinary;
        dc.onopen += () => _opened.TrySetResult(true);
        dc.onclose += Close;
    }

    private void OnMessage(string t, JsonElement root)
    {
        switch (t)
        {
            case "hello":
                ScreenWidth = Int(root, "w");
                ScreenHeight = Int(root, "h");
                Hello?.Invoke(ScreenWidth, ScreenHeight);
                break;
            case "clip" when root.TryGetProperty("text", out var text) && text.ValueKind == JsonValueKind.String:
                Clipboard?.Invoke(new ClipContent(Text: text.GetString()));
                break;
            case "clip-start":
                _ch!.Receiver.NewBatch();
                DirectSession.Empty(_clipDir);
                break;
            case "clip-files":
                if (_ch!.Receiver.Saved.Count > 0) Clipboard?.Invoke(new ClipContent(Files: [.. _ch.Receiver.Saved]));
                break;
            case "clip-big":
                ClipboardTooBig?.Invoke(root.TryGetProperty("size", out var s) && s.TryGetInt64(out long size) ? size : 0);
                break;
            case "drop-ready":
                _dropReady?.TrySetResult(Str(root, "dir") ?? "");
                break;
            case "drop-done":
                _dropDone?.TrySetResult((Int(root, "files"), Str(root, "dir") ?? ""));
                break;
        }
    }

    private void OnBinary(byte type, byte[] data)
    {
        if (type == DirectProtocol.FrameType && DirectProtocol.TryParseFrame(data, out int fw, out int fh, out var tiles))
        {
            ScreenWidth = fw;
            ScreenHeight = fh;
            Frame?.Invoke(fw, fh, tiles);
        }
        else if (type == DirectProtocol.ThumbType && data.Length > 1)
        {
            Thumb?.Invoke(data[1..]);
        }
        else if (type == DirectProtocol.ImageType && data.Length > 1)
        {
            Clipboard?.Invoke(new ClipContent(Png: data[1..]));
        }
    }

    public void StartLive(int fps = 15) => Send(new { t = "live", on = true, fps });
    public void StopLive() => Send(new { t = "live", on = false });
    public void RequestKey() => Send(new { t = "key" });
    public void SetThumbs(int interval) => Send(new { t = "thumb", interval });
    public void SendInput(IReadOnlyList<InputEvent> events) => Send(new { t = "input", events });
    /// <summary>While on, what the pupil copies comes into the teacher's clipboard.</summary>
    public void SetClipboardSync(bool on) => Send(new { t = "clip-sync", on });

    /// <summary>One file into «От учителя»; null on success, otherwise the reason.</summary>
    public Task<string?> SendFileAsync(Stream data, string name, long size, IProgress<long>? progress = null, CancellationToken ct = default) =>
        _ch is null ? Task.FromResult<string?>("closed") : _ch.SendFileAsync(data, name, size, null, progress, ct);

    /// <summary>Files and folders dropped on the picture at (x, y): into the folder under that point on the pupil's
    /// screen. Returns how many files arrived, the folder's name and an error if any.</summary>
    public async Task<(int Files, string Dir, string? Error)> DropAsync(int x, int y, IReadOnlyList<string> paths,
        IProgress<(long Done, long Total)>? progress = null, CancellationToken ct = default)
    {
        if (_ch is null || !Open) return (0, "", "closed");
        var entries = await Task.Run(() => FileTree.Expand(paths), ct).ConfigureAwait(false);
        _dropReady = new TaskCompletionSource<string>(TaskCreationOptions.RunContinuationsAsynchronously);
        _dropDone = new TaskCompletionSource<(int, string)>(TaskCreationOptions.RunContinuationsAsynchronously);
        Send(new { t = "drop", x, y });
        var ready = await Task.WhenAny(_dropReady.Task, Task.Delay(TimeSpan.FromSeconds(10), ct)).ConfigureAwait(false);
        if (ready != _dropReady.Task) return (0, "", "timeout");
        var (files, error) = await _ch.SendTreeAsync(entries, FileTargets.Drop, progress, ct).ConfigureAwait(false);
        Send(new { t = "drop-end" });
        var done = await Task.WhenAny(_dropDone.Task, Task.Delay(TimeSpan.FromSeconds(30), ct)).ConfigureAwait(false);
        string dir = done == _dropDone.Task ? _dropDone.Task.Result.Item2 : _dropReady.Task.Result;
        return (files, dir, error);
    }

    /// <summary>The teacher's clipboard into the pupil's: text, a picture, or files (up to 500 MB).</summary>
    public async Task<string?> SendClipboardAsync(ClipContent c, CancellationToken ct = default)
    {
        if (_ch is null || !Open) return "closed";
        if (c.Files is { Count: > 0 })
        {
            var entries = await Task.Run(() => FileTree.Expand(c.Files), ct).ConfigureAwait(false);
            if (entries.Sum(e => e.Size) > DirectProtocol.MaxClipFiles) return "big";
            Send(new { t = "clip-start" });
            var (_, error) = await _ch.SendTreeAsync(entries, FileTargets.Clip, null, ct).ConfigureAwait(false);
            Send(new { t = "clip-files" });
            return error;
        }
        if (c.Png is { Length: > 0 } png)
        {
            if (png.Length >= DirectProtocol.MaxClipImage) return "big";
            return _ch.SendBinary([DirectProtocol.ImageType, .. png]) ? null : "closed";
        }
        if (c.Text is not null) Send(new { t = "clip", text = c.Text });
        return null;
    }

    private void Send(object value) => _ch?.Send(value);

    private async Task PingLoopAsync()
    {
        try
        {
            while (!_cts.IsCancellationRequested && Open)
            {
                await Task.Delay(PingEvery, _cts.Token).ConfigureAwait(false);
                Send(new { t = "ping" });
            }
        }
        catch (OperationCanceledException) { }
    }

    private static int Int(JsonElement m, string name) => m.TryGetProperty(name, out var v) && v.TryGetInt32(out int i) ? i : 0;
    private static string? Str(JsonElement m, string name) => m.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() : null;

    public void Close()
    {
        if (Interlocked.Exchange(ref _closed, 1) == 1) return;
        try { _ch?.SendText("{\"t\":\"bye\"}"); } catch { }
        _cts.Cancel();
        _ch?.Receiver.Drop();
        _ch?.Closed();
        _dropReady?.TrySetResult("");
        _dropDone?.TrySetResult((0, ""));
        try { _pc.close(); } catch { }
        Closed?.Invoke();
    }

    public void Dispose()
    {
        Close();
        _cts.Dispose();
    }
}
