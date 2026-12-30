using System.ComponentModel;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using OlympKlass.Win;

namespace OlympKlass.Service;

/// <summary>
/// Keeps one helper process running as SYSTEM in the active console session, so it can draw the lock screen,
/// capture the screen and inject input on the pupil's desktop.
/// </summary>
internal sealed class HelperLauncher
{
    private IntPtr _process;
    private uint _session = Native.InvalidSessionId;
    private volatile int _pid;
    private DateTime _nextTry = DateTime.MinValue;

    public int HelperPid => _pid;

    public async Task RunAsync(CancellationToken ct)
    {
        KillStrayHelpers();
        try
        {
            while (!ct.IsCancellationRequested)
            {
                try { Tick(); }
                catch (Exception e) { AppLog.Error("helper launcher", e); }
                await Task.Delay(1000, ct).ConfigureAwait(false);
            }
        }
        catch (OperationCanceledException) { }
        finally
        {
            Kill();
        }
    }

    private void Tick()
    {
        uint session = Native.WTSGetActiveConsoleSessionId();
        if (session == Native.InvalidSessionId || session == 0)
        {
            Kill();
            return;
        }
        if (_process != IntPtr.Zero && _session == session && IsAlive()) return;
        Kill();
        if (DateTime.UtcNow < _nextTry) return;
        try
        {
            Start(session);
        }
        catch (Exception e)
        {
            AppLog.Error($"start helper in session {session}", e);
            _nextTry = DateTime.UtcNow.AddSeconds(5);
        }
    }

    private bool IsAlive() =>
        Native.GetExitCodeProcess(_process, out uint code) && code == Native.StillActive;

    private void Start(uint session)
    {
        IntPtr own = IntPtr.Zero, dup = IntPtr.Zero, env = IntPtr.Zero;
        try
        {
            const uint access = Native.TOKEN_DUPLICATE | Native.TOKEN_QUERY | Native.TOKEN_ASSIGN_PRIMARY |
                                Native.TOKEN_ADJUST_DEFAULT | Native.TOKEN_ADJUST_SESSIONID;
            if (!Native.OpenProcessToken(Native.GetCurrentProcess(), access, out own)) throw new Win32Exception();
            if (!Native.DuplicateTokenEx(own, Native.MAXIMUM_ALLOWED, IntPtr.Zero, Native.SecurityImpersonation,
                    Native.TokenPrimary, out dup)) throw new Win32Exception();
            uint sid = session;
            if (!Native.SetTokenInformation(dup, Native.TokenSessionId, ref sid, sizeof(uint))) throw new Win32Exception();
            if (!Native.CreateEnvironmentBlock(out env, dup, false)) env = IntPtr.Zero;

            string exe = AppPaths.SelfExe;
            var cmd = new StringBuilder($"\"{exe}\" --helper");
            var si = new Native.STARTUPINFO
            {
                cb = Marshal.SizeOf<Native.STARTUPINFO>(),
                lpDesktop = @"winsta0\default",
            };
            uint flags = Native.CREATE_NO_WINDOW | Native.NORMAL_PRIORITY_CLASS |
                         (env != IntPtr.Zero ? Native.CREATE_UNICODE_ENVIRONMENT : 0);
            if (!Native.CreateProcessAsUser(dup, exe, cmd, IntPtr.Zero, IntPtr.Zero, false, flags, env,
                    Path.GetDirectoryName(exe), ref si, out var pi)) throw new Win32Exception();
            Native.CloseHandle(pi.hThread);
            _process = pi.hProcess;
            _pid = pi.dwProcessId;
            _session = session;
            AppLog.Info($"helper {pi.dwProcessId} started in session {session}");
        }
        finally
        {
            if (env != IntPtr.Zero) Native.DestroyEnvironmentBlock(env);
            if (dup != IntPtr.Zero) Native.CloseHandle(dup);
            if (own != IntPtr.Zero) Native.CloseHandle(own);
        }
    }

    public void Kill()
    {
        if (_process == IntPtr.Zero) return;
        if (IsAlive()) Native.TerminateProcess(_process, 0);
        Native.CloseHandle(_process);
        _process = IntPtr.Zero;
        _pid = 0;
        _session = Native.InvalidSessionId;
    }

    /// <summary>Helpers left over from a crashed service instance would otherwise draw a second tray icon.</summary>
    private static void KillStrayHelpers()
    {
        int self = Environment.ProcessId;
        string exe = AppPaths.SelfExe;
        foreach (var p in Process.GetProcessesByName(Path.GetFileNameWithoutExtension(exe)))
        {
            using (p)
            {
                try
                {
                    if (p.Id == self || p.SessionId == 0) continue;
                    if (!string.Equals(p.MainModule?.FileName, exe, StringComparison.OrdinalIgnoreCase)) continue;
                    p.Kill();
                }
                catch { }
            }
        }
    }
}
