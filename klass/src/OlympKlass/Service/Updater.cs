using System.Diagnostics;
using OlympKlass.Core.Agent;
using OlympKlass.Core.Protocol;
using OlympKlass.Win;

namespace OlympKlass.Service;

/// <summary>
/// Automatic update of an installed pupil computer. The site names a newer release in the poll answer; the file
/// comes from the GitHub release of the program, must match the size and SHA-256 the site gave, and replaces the
/// installed exe (a running exe can be renamed, not overwritten). The service then exits with an error code and
/// the service manager starts it again 5 s later from the new file (recovery set by the installer).
/// </summary>
internal sealed class Updater
{
    private readonly HttpClient _http;
    private DateTime? _lastTry;
    private int _busy;

    /// <summary>Why the last try failed, for the teacher's tile; null when nothing failed.</summary>
    public string? LastError { get; private set; }

    public Updater(HttpClient http) => _http = http;

    public static string NewExe => NewNextTo(AppPaths.InstallExe);
    public static string OldExe => OldNextTo(AppPaths.InstallExe);
    public static string NewNextTo(string exe) => Path.Combine(Path.GetDirectoryName(exe)!, "OlympKlass.new.exe");
    public static string OldNextTo(string exe) => Path.Combine(Path.GetDirectoryName(exe)!, "OlympKlass.old.exe");

    private static bool RunningInstalled =>
        string.Equals(Path.GetFullPath(AppPaths.SelfExe), Path.GetFullPath(AppPaths.InstallExe), StringComparison.OrdinalIgnoreCase);

    /// <summary>The previous exe and an unfinished download, left by the last update.</summary>
    public static void CleanUp() => CleanUp(AppPaths.InstallExe);

    public static void CleanUp(string exe)
    {
        foreach (string path in new[] { OldNextTo(exe), NewNextTo(exe) })
        {
            try { if (File.Exists(path)) File.Delete(path); }
            catch { Native.MoveFileEx(path, null, Native.MOVEFILE_DELAY_UNTIL_REBOOT); }
        }
    }

    public void Offer(UpdateInfo? offer, bool live, Action restart)
    {
        if (!RunningInstalled) return;
        if (!Updates.ShouldStart(offer, AppPaths.Version, live, _lastTry, DateTime.UtcNow)) return;
        if (Interlocked.Exchange(ref _busy, 1) == 1) return;
        _lastTry = DateTime.UtcNow;
        _ = Task.Run(async () =>
        {
            try
            {
                if (await InstallAsync(_http, offer!, AppPaths.InstallExe).ConfigureAwait(false))
                {
                    LastError = null;
                    restart();
                }
                else
                {
                    LastError = "скачанный файл не совпал";
                }
            }
            catch (Exception e)
            {
                AppLog.Error($"update to {offer!.Version}", e);
                LastError = Updates.Describe(e);
                try { if (File.Exists(NewExe)) File.Delete(NewExe); } catch { }
            }
            finally
            {
                Interlocked.Exchange(ref _busy, 0);
            }
        });
    }

    /// <summary>Downloads the offer next to `exe`, checks it, and puts it in place of `exe`. True when replaced.</summary>
    public static async Task<bool> InstallAsync(HttpClient http, UpdateInfo offer, string exe)
    {
        string newExe = NewNextTo(exe), oldExe = OldNextTo(exe);
        AppLog.Info($"update {AppPaths.Version} -> {offer.Version}: downloading");
        using var cts = new CancellationTokenSource(TimeSpan.FromMinutes(15));
        using (var resp = await http.GetAsync(offer.Url, HttpCompletionOption.ResponseHeadersRead, cts.Token).ConfigureAwait(false))
        {
            resp.EnsureSuccessStatusCode();
            var final = resp.RequestMessage?.RequestUri;
            if (final is null || final.Scheme != Uri.UriSchemeHttps ||
                !(final.Host == "github.com" || final.Host.EndsWith(".githubusercontent.com", StringComparison.Ordinal)))
                throw new InvalidOperationException("unexpected download host " + final?.Host);
            await using var body = await resp.Content.ReadAsStreamAsync(cts.Token).ConfigureAwait(false);
            await using var fs = new FileStream(newExe, FileMode.Create, FileAccess.Write, FileShare.None);
            var buffer = new byte[81920];
            long total = 0;
            int n;
            while ((n = await body.ReadAsync(buffer, cts.Token).ConfigureAwait(false)) > 0)
            {
                total += n;
                if (total > Updates.MaxSize) throw new InvalidOperationException("download too large");
                await fs.WriteAsync(buffer.AsMemory(0, n), cts.Token).ConfigureAwait(false);
            }
        }
        bool ok;
        using (var check = new FileStream(newExe, FileMode.Open, FileAccess.Read, FileShare.None))
            ok = Updates.FileMatches(check, offer);
        if (!ok)
        {
            AppLog.Info($"update {offer.Version}: file does not match, dropped");
            File.Delete(newExe);
            return false;
        }

        try { if (File.Exists(oldExe)) File.Delete(oldExe); }
        catch (Exception e) { AppLog.Error("old exe", e); return false; }
        File.Move(exe, oldExe);
        try
        {
            File.Move(newExe, exe);
        }
        catch
        {
            File.Move(oldExe, exe);
            throw;
        }
        AppLog.Info($"updated to {offer.Version}, restarting");
        return true;
    }

    /// <summary>Other processes still running from the replaced exe (a status window of a teacher).</summary>
    public static void KillOld()
    {
        int self = Environment.ProcessId;
        foreach (var p in Process.GetProcessesByName("OlympKlass"))
        {
            using (p)
            {
                try
                {
                    if (p.Id == self) continue;
                    if (!string.Equals(p.MainModule?.FileName, OldExe, StringComparison.OrdinalIgnoreCase)) continue;
                    p.Kill();
                }
                catch { }
            }
        }
    }
}
