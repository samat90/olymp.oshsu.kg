using OlympKlass.Core.Ipc;
using OlympKlass.Core.Protocol;
using OlympKlass.Win;

namespace OlympKlass.Service;

/// <summary>Sends small screenshots every "thumb" seconds while the teacher's page is open and the picture changed.</summary>
internal sealed class ThumbSender(ApiClient api, IpcServer ipc, Func<bool> paused)
{
    private volatile int _interval;
    private int _errors;

    public int Interval
    {
        get => _interval;
        set => _interval = Math.Max(0, value);
    }

    public event Action? Unpaired;

    public async Task RunAsync(CancellationToken ct)
    {
        DateTime last = DateTime.MinValue, lastSent = DateTime.MinValue;
        byte[]? lastHash = null;
        try
        {
            while (!ct.IsCancellationRequested)
            {
                await Task.Delay(250, ct).ConfigureAwait(false);
                int interval = _interval;
                if (interval <= 0 || paused() || !ipc.IsConnected || string.IsNullOrEmpty(api.Token)) continue;
                if (DateTime.UtcNow - last < TimeSpan.FromSeconds(interval)) continue;
                last = DateTime.UtcNow;
                try
                {
                    var reply = await ipc.RequestAsync(new IpcMessage { Type = IpcTypes.Thumb }, TimeSpan.FromSeconds(10), ct).ConfigureAwait(false);
                    if (reply is null || reply.Payload.Length == 0) continue;
                    // The same picture again costs the site nothing but a reminder every half a minute.
                    var hash = System.Security.Cryptography.SHA256.HashData(reply.Payload);
                    if (lastHash is not null && hash.AsSpan().SequenceEqual(lastHash) && DateTime.UtcNow - lastSent < TimeSpan.FromSeconds(30)) continue;
                    await api.PostThumbAsync(reply.Payload, ct).ConfigureAwait(false);
                    lastHash = hash;
                    lastSent = DateTime.UtcNow;
                    _errors = 0;
                }
                catch (UnpairedException)
                {
                    Unpaired?.Invoke();
                }
                catch (Exception e) when (e is not OperationCanceledException || !ct.IsCancellationRequested)
                {
                    if (_errors++ % 20 == 0) AppLog.Error("thumb", e);
                }
            }
        }
        catch (OperationCanceledException) { }
    }
}
