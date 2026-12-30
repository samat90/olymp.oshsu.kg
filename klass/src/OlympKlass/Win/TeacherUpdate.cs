using System.Diagnostics;
using OlympKlass.Core.Agent;
using OlympKlass.Core.Protocol;
using OlympKlass.Service;

namespace OlympKlass.Win;

/// <summary>The installed teacher's copy replaces itself with a newer release; the new one runs after a restart.</summary>
internal static class TeacherUpdate
{
    public static async Task<bool> RunAsync(CancellationToken ct)
    {
        if (!TeacherSetup.RunningInstalled) return false;
        try
        {
            Updater.CleanUp(TeacherSetup.Exe);
            TeacherSetup.WriteEntry();
            using var http = Http.Create();
            var offer = await new ApiClient(http, AppPaths.DefaultServer, AppPaths.Version).LatestAsync(ct);
            if (!Updates.ShouldStart(offer, AppPaths.Version, live: false, lastTry: null, DateTime.UtcNow)) return false;
            return await Updater.InstallAsync(http, offer!, TeacherSetup.Exe);
        }
        catch (Exception e)
        {
            AppLog.Error("teacher update", e);
            return false;
        }
    }

    public static void Restart()
    {
        try { Process.Start(new ProcessStartInfo(TeacherSetup.Exe) { UseShellExecute = false })?.Dispose(); }
        catch { return; }
        System.Windows.Application.Current?.Shutdown();
    }
}
