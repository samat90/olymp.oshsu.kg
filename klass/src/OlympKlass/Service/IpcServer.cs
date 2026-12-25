using System.Collections.Concurrent;
using System.IO.Pipes;
using System.Security.AccessControl;
using System.Security.Principal;
using OlympKlass.Core.Ipc;
using OlympKlass.Win;

namespace OlympKlass.Service;

/// <summary>Service end of the pipe to the helper. One helper at a time; only SYSTEM may open the pipe.</summary>
internal sealed class IpcServer(Func<int> expectedClientPid)
{
    private readonly SemaphoreSlim _write = new(1, 1);
    private readonly ConcurrentDictionary<int, TaskCompletionSource<IpcMessage?>> _pending = new();
    private NamedPipeServerStream? _pipe;
    private int _nextId;

    public event Action? Connected;
    public event Action? StatusChanged;
    /// <summary>The pupil copied something (text, a PNG in the payload, or files).</summary>
    public event Action<IpcMessage>? ClipboardChanged;

    public bool IsConnected { get; private set; }
    public int ScreenWidth { get; private set; }
    public int ScreenHeight { get; private set; }
    public bool HelperLocked { get; private set; }

    public async Task RunAsync(CancellationToken ct)
    {
        while (!ct.IsCancellationRequested)
        {
            NamedPipeServerStream? pipe = null;
            try
            {
                pipe = CreatePipe();
                await pipe.WaitForConnectionAsync(ct).ConfigureAwait(false);
                if (!Native.GetNamedPipeClientProcessId(pipe.SafePipeHandle, out uint pid) || pid != expectedClientPid())
                {
                    AppLog.Info($"pipe client {pid} rejected");
                    continue;
                }
                _pipe = pipe;
                IsConnected = true;
                Connected?.Invoke();
                await ReadLoopAsync(pipe, ct).ConfigureAwait(false);
            }
            catch (OperationCanceledException) when (ct.IsCancellationRequested)
            {
                break;
            }
            catch (Exception e)
            {
                // A helper that exits or restarts breaks the pipe; that is routine.
                if (e is not IOException) AppLog.Error("pipe", e);
                try { await Task.Delay(500, ct).ConfigureAwait(false); } catch (OperationCanceledException) { break; }
            }
            finally
            {
                IsConnected = false;
                _pipe = null;
                ScreenWidth = ScreenHeight = 0;
                HelperLocked = false;
                foreach (var kv in _pending)
                    if (_pending.TryRemove(kv.Key, out var tcs)) tcs.TrySetResult(null);
                pipe?.Dispose();
            }
        }
    }

    private static NamedPipeServerStream CreatePipe()
    {
        var sec = new PipeSecurity();
        sec.AddAccessRule(new PipeAccessRule(new SecurityIdentifier(WellKnownSidType.LocalSystemSid, null),
            PipeAccessRights.FullControl, AccessControlType.Allow));
        return NamedPipeServerStreamAcl.Create(AppPaths.PipeName, PipeDirection.InOut, 1, PipeTransmissionMode.Byte,
            PipeOptions.Asynchronous, 1 << 16, 1 << 16, sec);
    }

    private async Task ReadLoopAsync(NamedPipeServerStream pipe, CancellationToken ct)
    {
        while (!ct.IsCancellationRequested)
        {
            var msg = await IpcFraming.ReadAsync(pipe, ct).ConfigureAwait(false);
            if (msg is null) return;
            if (msg.Type == IpcTypes.Status)
            {
                bool changed = msg.Width != ScreenWidth || msg.Height != ScreenHeight || msg.Locked != HelperLocked;
                ScreenWidth = msg.Width;
                ScreenHeight = msg.Height;
                HelperLocked = msg.Locked;
                if (changed) StatusChanged?.Invoke();
            }
            else if (msg.Type == IpcTypes.ClipNote)
            {
                ClipboardChanged?.Invoke(msg);
            }
            else if (msg.Type == IpcTypes.Reply && _pending.TryRemove(msg.Id, out var tcs))
            {
                tcs.TrySetResult(msg);
            }
        }
    }

    /// <summary>Fire and forget. False when no helper is connected or the write failed.</summary>
    public async Task<bool> SendAsync(IpcMessage msg, CancellationToken ct = default)
    {
        var pipe = _pipe;
        if (pipe is null || !IsConnected) return false;
        await _write.WaitAsync(ct).ConfigureAwait(false);
        try
        {
            await IpcFraming.WriteAsync(pipe, msg, ct).ConfigureAwait(false);
            return true;
        }
        catch (Exception e) when (e is IOException or ObjectDisposedException or InvalidOperationException)
        {
            return false;
        }
        finally
        {
            _write.Release();
        }
    }

    /// <summary>Sends and waits for the helper's reply. Null on timeout, disconnect or error reply.</summary>
    public async Task<IpcMessage?> RequestAsync(IpcMessage msg, TimeSpan timeout, CancellationToken ct = default)
    {
        int id = Interlocked.Increment(ref _nextId);
        msg.Id = id;
        var tcs = new TaskCompletionSource<IpcMessage?>(TaskCreationOptions.RunContinuationsAsynchronously);
        _pending[id] = tcs;
        try
        {
            if (!await SendAsync(msg, ct).ConfigureAwait(false)) return null;
            var done = await Task.WhenAny(tcs.Task, Task.Delay(timeout, ct)).ConfigureAwait(false);
            if (done != tcs.Task) return null;
            var reply = await tcs.Task.ConfigureAwait(false);
            if (reply?.Error is { } err)
            {
                AppLog.Info($"helper {msg.Type}: {err}");
                return null;
            }
            return reply;
        }
        finally
        {
            _pending.TryRemove(id, out _);
        }
    }
}
