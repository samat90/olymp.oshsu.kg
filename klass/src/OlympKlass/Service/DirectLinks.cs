using System.Collections.Concurrent;
using OlympKlass.Core.Direct;
using OlympKlass.Core.Ipc;
using OlympKlass.Core.Protocol;
using OlympKlass.Win;

namespace OlympKlass.Service;

/// <summary>The direct links of this computer: answers the offers that come in the poll and keeps the sessions.</summary>
internal sealed class DirectLinks : IDirectHost
{
    private readonly ApiClient api;
    private readonly IpcServer ipc;
    private readonly Func<string> downloadDir;

    public DirectLinks(ApiClient api, IpcServer ipc, Func<string> downloadDir)
    {
        this.api = api;
        this.ipc = ipc;
        this.downloadDir = downloadDir;
        ipc.ClipboardChanged += msg =>
        {
            if (_sessions.IsEmpty) return;
            ClipboardChanged?.Invoke(new ClipContent(msg.Text, msg.Payload.Length > 0 ? msg.Payload : null, msg.Files));
        };
    }

    public const int MaxSessions = 6;

    private readonly ConcurrentDictionary<string, DirectSession> _sessions = new();
    private readonly ConcurrentDictionary<string, byte> _seen = new();

    /// <summary>A direct viewer takes small screenshots itself: the site does not need them then.</summary>
    public bool AnyThumbs => _sessions.Values.Any(s => s.Thumbs);
    public bool AnyLive => _sessions.Values.Any(s => s.Live);

    public void Offer(RtcOffer offer, CancellationToken ct)
    {
        if (string.IsNullOrEmpty(offer.Id) || !_seen.TryAdd(offer.Id, 0)) return;
        if (_seen.Count > 200) _seen.Clear();
        _ = Task.Run(() => AcceptAsync(offer, ct), ct);
    }

    private async Task AcceptAsync(RtcOffer offer, CancellationToken ct)
    {
        string? error = null;
        DirectSession? session = null;
        string? answer = null;
        try
        {
            if (_sessions.Count >= MaxSessions) error = "busy";
            else
            {
                (session, answer) = await DirectSession.AcceptAsync(offer.Id, offer.Sdp, this, AppLog.Info, ct).ConfigureAwait(false);
                if (session is null) error = "offer";
            }
        }
        catch (Exception e) when (e is not OperationCanceledException)
        {
            AppLog.Error("direct offer", e);
            error = "failed";
        }
        if (session is not null)
        {
            _sessions[session.Id] = session;
            session.Closed += s => _sessions.TryRemove(s.Id, out _);
        }
        try
        {
            await api.PostRtcAnswerAsync(offer.Id, answer, error, ct).ConfigureAwait(false);
        }
        catch (Exception e) when (e is not OperationCanceledException)
        {
            AppLog.Error("direct answer", e);
            session?.Dispose();
        }
    }

    public void CloseAll()
    {
        foreach (var s in _sessions.Values) s.Dispose();
        _sessions.Clear();
    }

    // ---- IDirectHost: the helper on the pupil's desktop does the work ----

    public async Task<DirectFrame?> CaptureFrameAsync(string stream, bool full, int quality, CancellationToken ct)
    {
        var reply = await ipc.RequestAsync(new IpcMessage { Type = IpcTypes.Frame, Full = full, Stream = stream, Quality = quality },
            TimeSpan.FromSeconds(5), ct).ConfigureAwait(false);
        if (reply is null || reply.Width <= 0) return null;
        return new DirectFrame(reply.Width, reply.Height, reply.Count, reply.Payload);
    }

    public void DropStream(string stream) => _ = ipc.SendAsync(new IpcMessage { Type = IpcTypes.Drop, Stream = stream });

    public async Task<byte[]?> CaptureThumbAsync(CancellationToken ct)
    {
        var reply = await ipc.RequestAsync(new IpcMessage { Type = IpcTypes.Thumb }, TimeSpan.FromSeconds(10), ct).ConfigureAwait(false);
        return reply?.Payload;
    }

    public Task SendInputAsync(IReadOnlyList<InputEvent> events, CancellationToken ct) =>
        ipc.SendAsync(new IpcMessage { Type = IpcTypes.Input, Events = [.. events] }, ct);

    public void CtrlAltDel()
    {
        try { Native.SendSAS(false); }
        catch (Exception e) { AppLog.Error("SendSAS", e); }
    }

    public string DownloadDirectory() => downloadDir();

    public (int Width, int Height) ScreenSize => (ipc.ScreenWidth, ipc.ScreenHeight);

    public async Task<string?> DropFolderAsync(int x, int y, CancellationToken ct)
    {
        var reply = await ipc.RequestAsync(new IpcMessage { Type = IpcTypes.Folder, Width = x, Height = y }, TimeSpan.FromSeconds(5), ct).ConfigureAwait(false);
        return string.IsNullOrEmpty(reply?.Text) ? null : reply.Text;
    }

    /// <summary>C:\Users\Public\Documents\Олимп Класс\Буфер обмена: files the teacher copied, emptied on the next copy.</summary>
    public string ClipDirectory()
    {
        string dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonDocuments), "Олимп Класс", "Буфер обмена");
        Directory.CreateDirectory(dir);
        return dir;
    }

    /// <summary>At start: files the teacher copied a day ago or more, and pieces of transfers a crash cut off.</summary>
    public void CleanUp()
    {
        var limit = DateTime.UtcNow.AddDays(-1);
        try
        {
            var clip = new DirectoryInfo(ClipDirectory());
            if (clip.LastWriteTimeUtc < limit) DirectSession.Empty(clip.FullName);
        }
        catch (Exception e) { AppLog.Info("clip cleanup: " + e.Message); }
        try
        {
            var dir = new DirectoryInfo(downloadDir());
            if (dir.Exists)
                foreach (var f in dir.EnumerateFiles("~olympklass-*.part").Where(f => f.LastWriteTimeUtc < limit))
                    try { f.Delete(); } catch { }
        }
        catch (Exception e) { AppLog.Info("part cleanup: " + e.Message); }
    }

    public async Task SetClipboardAsync(ClipContent content, CancellationToken ct)
    {
        await ipc.RequestAsync(new IpcMessage
        {
            Type = IpcTypes.ClipSet,
            Text = content.Text,
            Payload = content.Png ?? [],
            Files = content.Files?.ToList(),
        }, TimeSpan.FromSeconds(10), ct).ConfigureAwait(false);
    }

    public event Action<ClipContent>? ClipboardChanged;
}
