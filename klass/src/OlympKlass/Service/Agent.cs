using System.Net;
using System.Security.AccessControl;
using System.Security.Principal;
using OlympKlass.Core.Agent;
using OlympKlass.Core.Ipc;
using OlympKlass.Core.Protocol;
using OlympKlass.Core.Util;
using OlympKlass.Win;

namespace OlympKlass.Service;

/// <summary>The service's work: poll the site, keep the lock, run commands, feed thumbnails and live control.</summary>
internal sealed class Agent : IDisposable
{
    private readonly object _gate = new();
    private readonly ConfigStore _store = new(AppPaths.ConfigPath, new DpapiProtector());
    private readonly HttpClient _http = Http.Create();
    private readonly CommandTracker _tracker = new();
    private readonly PollScheduler _scheduler = new();
    private readonly HelperLauncher _launcher = new();
    private readonly Updater _updater;
    private bool _cleaned;
    private readonly SemaphoreSlim _wake = new(0, int.MaxValue);
    private readonly string _os = SystemInfo.OsName();
    private readonly IpcServer _ipc;
    private AgentConfig _cfg = new();
    private ApiClient _api = null!;
    private ThumbSender _thumbs = null!;
    private LiveSession? _live;
    private string? _endedSession;
    private DirectLinks _direct = null!;
    private CancellationToken _ct;

    public Agent()
    {
        _ipc = new IpcServer(() => _launcher.HelperPid);
        _updater = new Updater(_http);
    }

    public async Task RunAsync(CancellationToken ct)
    {
        _ct = ct;
        _cfg = _store.Load() ?? new AgentConfig();
        _api = new ApiClient(_http, _cfg.Server, AppPaths.Version) { Token = _cfg.Token };
        _direct = new DirectLinks(_api, _ipc, PrepareDownloadDir);
        _thumbs = new ThumbSender(_api, _ipc, () => _live is not null || _direct.AnyThumbs);
        _thumbs.Unpaired += Unpair;
        _ipc.Connected += OnHelperConnected;
        _ipc.StatusChanged += () => _ = PushLockAsync();

        AppLog.Info($"service started, version {AppPaths.Version}, paired: {_cfg.Paired}, locked: {_cfg.Locked}");
        var background = new[]
        {
            Task.Run(() => _ipc.RunAsync(ct)),
            Task.Run(() => _launcher.RunAsync(ct)),
            Task.Run(() => _thumbs.RunAsync(ct)),
        };

        try
        {
            while (!ct.IsCancellationRequested)
            {
                if (!_cfg.Paired)
                {
                    // Removed on the site or never paired: stay installed and quiet.
                    await Task.Delay(Timeout.Infinite, ct).ConfigureAwait(false);
                    break;
                }
                TimeSpan delay = await PollOnceAsync(ct).ConfigureAwait(false);
                await WaitAsync(delay, ct).ConfigureAwait(false);
            }
        }
        catch (OperationCanceledException) when (ct.IsCancellationRequested) { }
        finally
        {
            _live?.Stop();
            _direct.CloseAll();
            try { await Task.WhenAll(background).WaitAsync(TimeSpan.FromSeconds(5)).ConfigureAwait(false); } catch { }
            _launcher.Kill();
            AppLog.Info("service stopped");
        }
    }

    private async Task<TimeSpan> PollOnceAsync(CancellationToken ct)
    {
        var done = _tracker.PendingDone();
        var lan = LanAddress.Details();
        var req = new PollRequest
        {
            User = SystemInfo.ConsoleUser(),
            Os = _os,
            Version = AppPaths.Version,
            Lan = lan.Ip.Length > 0 ? lan.Ip : LanAddress.Current(),
            Mac = lan.Mac,
            Net = lan.Net,
            UpdateError = _updater.LastError,
            Screen = [_ipc.ScreenWidth, _ipc.ScreenHeight],
            Locked = _ipc.IsConnected && _ipc.HelperLocked,
            Done = done,
        };
        try
        {
            var resp = await _api.PollAsync(req, ct).ConfigureAwait(false);
            if (_scheduler.Failures > 0) AppLog.Info("connection restored");
            _tracker.Acknowledge(done);
            ApplyLocked(resp.Locked);
            _thumbs.Interval = resp.Thumb;
            ApplyLive(resp.Live);
            foreach (var offer in resp.Rtc) _direct.Offer(offer, ct);
            foreach (var cmd in resp.Commands) Handle(cmd);
            if (!_cleaned)
            {
                // This version reached the site: the exe it replaced is no longer needed.
                _cleaned = true;
                Updater.CleanUp();
                _direct.CleanUp();
                Installer.WriteEntry();
                Installer.EnsureFirewall();
                Power.EnsureWakeOnLan();
            }
            _updater.Offer(resp.Update, _live is not null || _direct.AnyLive, Restart);
            return _scheduler.OnSuccess(resp.Interval);
        }
        catch (UnpairedException)
        {
            Unpair();
            return TimeSpan.Zero;
        }
        catch (Exception e) when (e is not OperationCanceledException || !ct.IsCancellationRequested)
        {
            var delay = _scheduler.OnFailure();
            if (_scheduler.Failures == 2)
            {
                // Offline: nobody can be watching through the site, so stop thumbnails.
                _thumbs.Interval = 0;
            }
            if (_scheduler.Failures == 1 || _scheduler.Failures % 30 == 0) AppLog.Error($"poll (try {_scheduler.Failures})", e);
            return delay;
        }
    }

    private async Task WaitAsync(TimeSpan delay, CancellationToken ct)
    {
        if (delay <= TimeSpan.Zero) return;
        await _wake.WaitAsync(delay, ct).ConfigureAwait(false);
        while (_wake.CurrentCount > 0) _wake.Wait(0, CancellationToken.None);
    }

    // ---- lock ----

    private void ApplyLocked(bool desired)
    {
        if (_cfg.Locked != desired)
        {
            _cfg.Locked = desired;
            Save();
            AppLog.Info(desired ? "locked" : "unlocked");
        }
        _ = PushLockAsync();
    }

    private async Task PushLockAsync()
    {
        if (!_ipc.IsConnected) return;
        bool desired = _cfg.Locked && _cfg.Paired;
        if (_ipc.HelperLocked != desired)
            await _ipc.SendAsync(new IpcMessage { Type = IpcTypes.Lock, On = desired }).ConfigureAwait(false);
    }

    private void OnHelperConnected()
    {
        bool locked = _cfg.Locked && _cfg.Paired;
        _ = _ipc.SendAsync(new IpcMessage { Type = IpcTypes.Lock, On = locked });
        _wake.Release();
    }

    // ---- live control through the site ----

    private void ApplyLive(LiveInfo? live)
    {
        lock (_gate)
        {
            if (live is null || string.IsNullOrEmpty(live.Session))
            {
                _endedSession = null;
                StopLive();
                return;
            }
            // The server already said live:false for this one; wait until the poll stops naming it.
            if (live.Session == _endedSession) return;
            if (_live is not null && _live.Id == live.Session && _live.Fps == live.Fps) return;
            StopLive();
            var s = new LiveSession(live.Session, live.Fps, _api, _ipc, OnLiveEnded, _ct);
            s.Unpaired += Unpair;
            _live = s;
        }
    }

    private void OnLiveEnded(LiveSession s, bool byServer)
    {
        lock (_gate)
        {
            if (_live != s) return;
            _live = null;
            _endedSession = s.Id;
        }
        _wake.Release();
    }

    private void StopLive()
    {
        _live?.Stop();
        _live = null;
    }

    // ---- commands ----

    private void Handle(Command cmd)
    {
        if (!_tracker.TryBegin(cmd.Id)) return;
        switch (cmd.Kind)
        {
            case CommandKinds.Message:
                _ = ToHelperAsync(cmd, new IpcMessage { Type = IpcTypes.Message, Text = cmd.Text ?? "", Full = cmd.Full });
                break;
            case CommandKinds.Clipboard:
                _ = ToHelperAsync(cmd, new IpcMessage { Type = IpcTypes.Clipboard, Text = cmd.Text ?? "" });
                break;
            case CommandKinds.File:
                _ = Task.Run(() => DownloadAsync(cmd));
                break;
            case CommandKinds.Power:
                _tracker.Complete(cmd.Id);
                Power.Run(cmd.Mode);
                break;
            case CommandKinds.Wake:
                _tracker.Complete(cmd.Id);
                _ = Task.Run(async () =>
                {
                    try
                    {
                        int n = await WakeOnLan.SendAsync(cmd.Macs ?? [], cmd.Net, _ct).ConfigureAwait(false);
                        AppLog.Info($"wake: {n} sent into {cmd.Net}");
                    }
                    catch (Exception e) { AppLog.Error("wake", e); }
                });
                break;
            default:
                // Newer site, older program: acknowledge and move on.
                _tracker.Complete(cmd.Id);
                break;
        }
    }

    private async Task ToHelperAsync(Command cmd, IpcMessage msg)
    {
        var reply = await _ipc.RequestAsync(msg, TimeSpan.FromSeconds(10), _ct).ConfigureAwait(false);
        // Nobody at the console yet: leave it for a later poll.
        if (reply is null) _tracker.Abandon(cmd.Id);
        else _tracker.Complete(cmd.Id);
    }

    private async Task DownloadAsync(Command cmd)
    {
        string? part = null;
        try
        {
            string dir = PrepareDownloadDir();
            part = Path.Combine(dir, $"~olympklass-{cmd.Id}.part");
            await using (var fs = new FileStream(part, FileMode.Create, FileAccess.Write, FileShare.None))
            {
                File.SetAttributes(part, FileAttributes.Hidden);
                await _api.DownloadFileAsync(cmd.File, fs, _ct).ConfigureAwait(false);
            }
            string dest = FileNames.UniquePath(dir, cmd.Name);
            File.Move(part, dest);
            File.SetAttributes(dest, FileAttributes.Normal);
            part = null;
            AppLog.Info($"file {cmd.File} saved");
            _tracker.Complete(cmd.Id);
        }
        catch (ApiException e) when (e.Status == HttpStatusCode.NotFound)
        {
            // Not meant for this computer: asking again will not help.
            _tracker.Complete(cmd.Id);
        }
        catch (UnpairedException)
        {
            _tracker.Abandon(cmd.Id);
            Unpair();
        }
        catch (Exception e)
        {
            AppLog.Error($"file {cmd.File}", e);
            _tracker.Abandon(cmd.Id);
        }
        finally
        {
            if (part is not null) try { File.Delete(part); } catch { }
        }
    }

    /// <summary>Folder on the shared desktop; pupils may change and delete what lands there.</summary>
    internal static string PrepareDownloadDir()
    {
        string dir = AppPaths.DownloadDir;
        if (Directory.Exists(dir)) return dir;
        var info = Directory.CreateDirectory(dir);
        try
        {
            var sec = info.GetAccessControl();
            sec.AddAccessRule(new FileSystemAccessRule(new SecurityIdentifier(WellKnownSidType.BuiltinUsersSid, null),
                FileSystemRights.Modify, InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit,
                PropagationFlags.None, AccessControlType.Allow));
            info.SetAccessControl(sec);
        }
        catch (Exception e)
        {
            AppLog.Error("download folder acl", e);
        }
        return dir;
    }

    // ---- pairing state ----

    private void Unpair()
    {
        lock (_gate)
        {
            if (!_cfg.Paired) return;
            AppLog.Info("removed on the site, token dropped");
            _cfg.Token = null;
            _cfg.Locked = false;
            _api.Token = null;
            StopLive();
        }
        _direct.CloseAll();
        Save();
        InstallInfo.MarkUnpaired();
        _thumbs.Interval = 0;
        _tracker.Clear();
        _ = _ipc.SendAsync(new IpcMessage { Type = IpcTypes.Lock, On = false });
        _wake.Release();
    }

    /// <summary>After an update: end the helper (it runs from the old exe) and let the service manager start us again.</summary>
    private void Restart()
    {
        lock (_gate) StopLive();
        _direct.CloseAll();
        _launcher.Kill();
        Updater.KillOld();
        Environment.Exit(3);
    }

    private void Save()
    {
        try { _store.Save(_cfg); }
        catch (Exception e) { AppLog.Error("save config", e); }
    }

    public void Dispose()
    {
        _http.Dispose();
        _wake.Dispose();
    }
}
