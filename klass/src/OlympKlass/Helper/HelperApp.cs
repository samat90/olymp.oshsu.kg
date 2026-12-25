using System.IO.Pipes;
using OlympKlass.Core.Ipc;
using OlympKlass.Win;

namespace OlympKlass.Helper;

/// <summary>
/// The part that lives on the pupil's desktop: tray icon, lock screen, messages, clipboard, capture and input.
/// It only obeys the service over the pipe and exits when the service goes away.
/// </summary>
internal sealed class HelperApp : ApplicationContext
{
    private const string TrayText = "Олимп Класс";

    private readonly Control _ui = new();
    private readonly NotifyIcon _tray;
    private readonly LockScreen _lock = new();
    private readonly DesktopWorker _desktop = new(AppLog.Info);
    private readonly ScreenGrabber _grabber = new();
    private readonly SemaphoreSlim _write = new(1, 1);
    private readonly CancellationTokenSource _cts = new();
    private NamedPipeClientStream? _pipe;
    private (int W, int H) _lastSize;
    private readonly ClipboardBridge _clip;

    public HelperApp()
    {
        _ = _ui.Handle; // marshalling target for work from the pipe thread
        _clip = new ClipboardBridge(c => _ = WriteAsync(new IpcMessage
        {
            Type = IpcTypes.ClipNote, Text = c.Text, Payload = c.Png ?? [], Files = c.Files?.ToList(),
        }));
        _tray = new NotifyIcon { Icon = AppIcon.Get(SystemInformation.SmallIconSize.Width), Text = TrayText, Visible = true };
        _lock.Changed += () => _ = SendStatusAsync();
        Microsoft.Win32.SystemEvents.DisplaySettingsChanged += (_, _) => _ = SendStatusAsync();
        _ = Task.Run(() => PipeLoopAsync(_cts.Token));
    }

    private async Task PipeLoopAsync(CancellationToken ct)
    {
        DateTime lastContact = DateTime.UtcNow;
        bool everConnected = false;
        while (!ct.IsCancellationRequested)
        {
            try
            {
                using var pipe = new NamedPipeClientStream(".", AppPaths.PipeName, PipeDirection.InOut, PipeOptions.Asynchronous);
                await pipe.ConnectAsync(2000, ct).ConfigureAwait(false);
                // Only a server in session 0 is a service; anything else is somebody pretending.
                if (!Native.GetNamedPipeServerSessionId(pipe.SafePipeHandle, out uint session) || session != 0)
                {
                    AppLog.Info("pipe server outside session 0, ignored");
                    await Task.Delay(1000, ct).ConfigureAwait(false);
                    continue;
                }
                _pipe = pipe;
                await SendStatusAsync().ConfigureAwait(false);
                while (!ct.IsCancellationRequested)
                {
                    var msg = await IpcFraming.ReadAsync(pipe, ct).ConfigureAwait(false);
                    if (msg is null) break;
                    // The service always sends the lock state first; a server that says nothing is not ours.
                    everConnected = true;
                    _ = HandleAsync(msg);
                }
            }
            catch (OperationCanceledException) when (ct.IsCancellationRequested) { break; }
            catch (Exception e) when (e is TimeoutException or IOException or InvalidDataException or UnauthorizedAccessException)
            {
                if (e is not TimeoutException) AppLog.Error("helper pipe", e);
            }
            finally
            {
                _pipe = null;
            }
            if (everConnected) lastContact = DateTime.UtcNow;
            everConnected = false;
            // The service starts a fresh helper; this one leaves when the service is gone for a few seconds.
            if (DateTime.UtcNow - lastContact > TimeSpan.FromSeconds(5))
            {
                _ui.BeginInvoke(ExitThread);
                return;
            }
            try { await Task.Delay(500, ct).ConfigureAwait(false); } catch (OperationCanceledException) { break; }
        }
    }

    private async Task HandleAsync(IpcMessage msg)
    {
        IpcMessage? reply = null;
        try
        {
            switch (msg.Type)
            {
                case IpcTypes.Lock:
                    OnUi(() => _lock.Set(msg.On));
                    break;
                case IpcTypes.Message:
                    OnUi(() => new MessageForm(msg.Text ?? "", msg.Full).Show());
                    reply = new IpcMessage();
                    break;
                case IpcTypes.Clipboard:
                    // The UI thread is STA, which the clipboard requires.
                    OnUi(() => Clipboard.SetDataObject(msg.Text ?? "", true, 10, 100));
                    reply = new IpcMessage();
                    break;
                case IpcTypes.ClipSet:
                    OnUi(() => _clip.Set(msg.Text, msg.Payload.Length > 0 ? msg.Payload : null, msg.Files));
                    reply = new IpcMessage();
                    break;
                case IpcTypes.Folder:
                    string? folder = null;
                    OnUi(() => folder = ClipboardBridge.FolderAt(msg.Width, msg.Height));
                    reply = new IpcMessage { Text = folder };
                    break;
                case IpcTypes.Thumb:
                    reply = new IpcMessage { Payload = await _desktop.Run(_grabber.CaptureThumb).ConfigureAwait(false) };
                    break;
                case IpcTypes.Frame:
                    string stream = string.IsNullOrEmpty(msg.Stream) ? "site" : msg.Stream;
                    var f = await _desktop.Run(() => _grabber.CaptureTiles(stream, msg.Full, msg.Quality)).ConfigureAwait(false);
                    reply = new IpcMessage { Width = f.Width, Height = f.Height, Count = f.Count, Payload = f.Payload };
                    if ((f.Width, f.Height) != _lastSize) _ = SendStatusAsync();
                    break;
                case IpcTypes.Drop when !string.IsNullOrEmpty(msg.Stream):
                    await _desktop.Run(() => { _grabber.Drop(msg.Stream); return true; }).ConfigureAwait(false);
                    break;
                case IpcTypes.Input:
                    if (msg.Events is { Count: > 0 } events)
                        await _desktop.Run(() => { InputInjector.Apply(events); return true; }).ConfigureAwait(false);
                    break;
            }
        }
        catch (Exception e)
        {
            AppLog.Error("helper " + msg.Type, e);
            reply = new IpcMessage { Error = e.Message };
        }
        if (reply is not null && msg.Id != 0)
        {
            reply.Type = IpcTypes.Reply;
            reply.Id = msg.Id;
            await WriteAsync(reply).ConfigureAwait(false);
        }
    }

    private void OnUi(Action action)
    {
        if (_ui.IsDisposed) return;
        _ui.Invoke(action);
    }

    private async Task SendStatusAsync()
    {
        var size = ScreenGrabber.PrimarySize();
        _lastSize = size;
        await WriteAsync(new IpcMessage
        {
            Type = IpcTypes.Status,
            Width = size.W,
            Height = size.H,
            Locked = _lock.IsLocked,
        }).ConfigureAwait(false);
    }

    private async Task WriteAsync(IpcMessage msg)
    {
        var pipe = _pipe;
        if (pipe is null) return;
        await _write.WaitAsync().ConfigureAwait(false);
        try
        {
            await IpcFraming.WriteAsync(pipe, msg).ConfigureAwait(false);
        }
        catch (Exception e) when (e is IOException or ObjectDisposedException or InvalidOperationException) { }
        finally
        {
            _write.Release();
        }
    }

    protected override void ExitThreadCore()
    {
        _cts.Cancel();
        _tray.Visible = false;
        _tray.Dispose();
        _lock.Dispose();
        _clip.Dispose();
        _desktop.Dispose();
        base.ExitThreadCore();
    }
}
