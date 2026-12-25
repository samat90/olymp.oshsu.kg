using System.Diagnostics;
using OlympKlass.Core.Agent;
using OlympKlass.Core.Direct;
using OlympKlass.Core.Ipc;
using OlympKlass.Core.Protocol;
using OlympKlass.Win;

namespace OlympKlass.Service;

/// <summary>One live control session: screen tiles up, input events down, one request in flight.</summary>
internal sealed class LiveSession
{
    private const int MaxFailures = 15;

    private readonly ApiClient _api;
    private readonly IpcServer _ipc;
    private readonly CancellationTokenSource _cts;
    private readonly Action<LiveSession, bool> _ended;
    private readonly Task _task;

    /// <param name="ended">Called once when the session stops by itself; the flag says the server ended it.</param>
    public LiveSession(string id, int fps, ApiClient api, IpcServer ipc, Action<LiveSession, bool> ended, CancellationToken parent)
    {
        Id = id;
        Fps = fps;
        _api = api;
        _ipc = ipc;
        _ended = ended;
        _cts = CancellationTokenSource.CreateLinkedTokenSource(parent);
        _task = Task.Run(() => RunAsync(_cts.Token));
    }

    public string Id { get; }
    public int Fps { get; }
    public event Action? Unpaired;

    public void Stop()
    {
        _cts.Cancel();
    }

    private async Task RunAsync(CancellationToken ct)
    {
        var pacer = new LivePacer(Fps);
        var clock = Stopwatch.StartNew();
        TimeSpan lastCapture = TimeSpan.FromDays(-1);
        TimeSpan lastSend = TimeSpan.FromDays(-1);
        bool full = true, first = true, serverEnded = false;
        int failures = 0;
        AppLog.Info($"live {Id} started, {pacer.Fps} fps");
        try
        {
            while (!ct.IsCancellationRequested)
            {
                var wait = pacer.DelayBeforeCapture(clock.Elapsed - lastCapture);
                if (wait > TimeSpan.Zero) await Task.Delay(wait, ct).ConfigureAwait(false);
                lastCapture = clock.Elapsed;

                var frame = await _ipc.RequestAsync(new IpcMessage { Type = IpcTypes.Frame, Full = full, Stream = "site", Quality = DirectProtocol.RelayQuality },
                    TimeSpan.FromSeconds(5), ct).ConfigureAwait(false);
                if (frame is null || frame.Width <= 0)
                {
                    // No helper (nobody at the console or it is restarting): nothing to show yet.
                    full = true;
                    await Task.Delay(500, ct).ConfigureAwait(false);
                    continue;
                }
                full = false;
                if (!pacer.ShouldSend(frame.Count, clock.Elapsed - lastSend, first)) continue;
                first = false;
                lastSend = clock.Elapsed;

                FrameResponse resp;
                try
                {
                    resp = await _api.PostFrameAsync(Id, frame.Width, frame.Height, frame.Payload, ct).ConfigureAwait(false);
                    failures = 0;
                }
                catch (UnpairedException)
                {
                    Unpaired?.Invoke();
                    return;
                }
                catch (Exception e) when (e is not OperationCanceledException || !ct.IsCancellationRequested)
                {
                    // The tiles of this frame were lost: send everything next time.
                    full = true;
                    if (++failures >= MaxFailures)
                    {
                        AppLog.Error($"live {Id} gave up", e);
                        return;
                    }
                    await Task.Delay(1000, ct).ConfigureAwait(false);
                    continue;
                }

                if (!resp.Live)
                {
                    serverEnded = true;
                    return;
                }
                if (resp.Key) full = true;
                if (resp.Events.Count > 0) await DispatchAsync(resp.Events, ct).ConfigureAwait(false);
            }
        }
        catch (OperationCanceledException) when (ct.IsCancellationRequested) { }
        catch (Exception e)
        {
            AppLog.Error($"live {Id}", e);
        }
        finally
        {
            AppLog.Info($"live {Id} ended");
            if (!ct.IsCancellationRequested) _ended(this, serverEnded);
        }
    }

    private async Task DispatchAsync(List<InputEvent> events, CancellationToken ct)
    {
        var batch = new List<InputEvent>();
        foreach (var e in events)
        {
            if (e.Type == InputEventType.Cad)
            {
                if (batch.Count > 0) { await _ipc.SendAsync(new IpcMessage { Type = IpcTypes.Input, Events = batch }, ct).ConfigureAwait(false); batch = []; }
                SendCtrlAltDel();
            }
            else if (e.Type != InputEventType.Unknown)
            {
                batch.Add(e);
            }
        }
        if (batch.Count > 0)
            await _ipc.SendAsync(new IpcMessage { Type = IpcTypes.Input, Events = batch }, ct).ConfigureAwait(false);
    }

    private static void SendCtrlAltDel()
    {
        try { Native.SendSAS(false); }
        catch (Exception e) { AppLog.Error("SendSAS", e); }
    }
}
