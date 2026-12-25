using System.Collections.Concurrent;
using System.ComponentModel;
using System.Runtime.InteropServices;
using OlympKlass.Win;

namespace OlympKlass.Helper;

/// <summary>
/// Capture and SendInput follow the input desktop: the normal desktop, the Yes/No window of Windows (UAC shows it
/// on the secure desktop), the lock and sign-in screens after Ctrl+Alt+Del. The helper runs as SYSTEM in the
/// pupil's session, which may open those desktops; UAC itself stays as it is.
/// <para>
/// SetThreadDesktop refuses a thread that owns any window or hook, and a single-threaded COM apartment owns a hidden
/// one. So the work runs on a plain thread with no windows; when it cannot move, a fresh thread takes over the
/// queue and moves first.
/// </para>
/// </summary>
internal sealed class DesktopWorker : IDisposable
{
    private readonly BlockingCollection<Action> _queue = new();
    private readonly Action<string>? _log;
    private int _generation;

    /// <summary>The desktop the work last ran on ("Default", "Winlogon", …).</summary>
    public string Desktop { get; private set; } = "";

    public DesktopWorker(Action<string>? log = null)
    {
        _log = log;
        StartThread(IntPtr.Zero, "");
    }

    public Task<T> Run<T>(Func<T> work)
    {
        var tcs = new TaskCompletionSource<T>(TaskCreationOptions.RunContinuationsAsynchronously);
        _queue.Add(() =>
        {
            try { tcs.SetResult(work()); }
            catch (Exception e) { tcs.SetException(e); }
        });
        return tcs.Task;
    }

    private void StartThread(IntPtr desktop, string name)
    {
        int generation = Interlocked.Increment(ref _generation);
        var t = new Thread(() => Loop(generation, desktop, name)) { IsBackground = true, Name = "desktop " + generation };
        // MTA on purpose: an STA thread gets a hidden COM window and can never change desktops.
        t.SetApartmentState(ApartmentState.MTA);
        t.Start();
    }

    private void Loop(int generation, IntPtr desktop, string name)
    {
        if (desktop != IntPtr.Zero)
        {
            if (Native.SetThreadDesktop(desktop)) Desktop = name;
            else _log?.Invoke($"desktop {name}: {new Win32Exception(Marshal.GetLastWin32Error()).Message}");
        }
        IntPtr current = desktop;
        try
        {
            foreach (var work in _queue.GetConsumingEnumerable())
            {
                var (h, next) = InputDesktop();
                if (h != IntPtr.Zero)
                {
                    if (next == Desktop || next.Length == 0)
                    {
                        Native.CloseDesktop(h);
                    }
                    else if (Native.SetThreadDesktop(h))
                    {
                        if (current != IntPtr.Zero) Native.CloseDesktop(current);
                        current = h;
                        Desktop = next;
                    }
                    else
                    {
                        // This thread is stuck where it is: hand the queue and this piece of work to a fresh one.
                        _queue.Add(work);
                        StartThread(h, next);
                        return;
                    }
                }
                if (generation != Volatile.Read(ref _generation)) { _queue.Add(work); return; }
                work();
            }
        }
        finally
        {
            if (current != IntPtr.Zero && current != desktop) Native.CloseDesktop(current);
        }
    }

    private static (IntPtr Handle, string Name) InputDesktop()
    {
        // DESKTOP_READOBJECTS | CREATEWINDOW | ENUMERATE | WRITEOBJECTS | SWITCHDESKTOP | JOURNALPLAYBACK | READ_CONTROL.
        IntPtr h = Native.OpenInputDesktop(0, false, Native.GENERIC_ALL);
        if (h == IntPtr.Zero) return (IntPtr.Zero, "");
        return (h, NameOf(h));
    }

    public static string NameOf(IntPtr h)
    {
        var buf = new char[256];
        return Native.GetUserObjectInformation(h, Native.UOI_NAME, buf, buf.Length * 2, out _)
            ? new string(buf).TrimEnd('\0')
            : "";
    }

    public void Dispose() => _queue.CompleteAdding();
}
