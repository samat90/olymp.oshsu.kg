using System.Diagnostics;
using Microsoft.Win32;
using OlympKlass.Core.Util;

namespace OlympKlass.Win;

/// <summary>
/// The teacher's copy: installed for the current user, no administrator needed. Program files of the user,
/// a shortcut in «Пуск» (and on the desktop if chosen), an entry in «Приложения» to remove it.
/// </summary>
internal static class TeacherSetup
{
    public static string Dir => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "OlympKlass");
    public static string Exe => Path.Combine(Dir, "OlympKlass.exe");
    private static string StartMenuLink => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.Programs), AppInfo.Name + ".lnk");
    private static string DesktopLink => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), AppInfo.Name + ".lnk");

    public static bool RunningInstalled =>
        string.Equals(Path.GetFullPath(AppPaths.SelfExe), Path.GetFullPath(Exe), StringComparison.OrdinalIgnoreCase);

    public static void Install(bool desktopShortcut)
    {
        Directory.CreateDirectory(Dir);
        if (!RunningInstalled)
        {
            for (int i = 0; ; i++)
            {
                try { File.Copy(AppPaths.SelfExe, Exe, overwrite: true); break; }
                catch (IOException) when (i < 10) { Thread.Sleep(500); }
            }
        }
        Shortcut(StartMenuLink);
        if (desktopShortcut) Shortcut(DesktopLink);
        WriteEntry();
        Directory.CreateDirectory(Path.GetDirectoryName(AppPaths.ModeFile)!);
        File.WriteAllText(AppPaths.ModeFile, "teacher");
    }

    /// <summary>The entry in «Приложения»; written again after an update so it shows the new version.</summary>
    public static void WriteEntry()
    {
        long size = File.Exists(Exe) ? new FileInfo(Exe).Length : 0;
        using var key = Registry.CurrentUser.CreateSubKey(AppInfo.UninstallKey);
        foreach (var (name, value) in AppInfo.UninstallValues(AppPaths.Version, Exe, teacher: true, size))
            key.SetValue(name, value, value is int ? RegistryValueKind.DWord : RegistryValueKind.String);
    }

    public static void Uninstall()
    {
        foreach (string link in new[] { StartMenuLink, DesktopLink })
            try { if (File.Exists(link)) File.Delete(link); } catch { }
        try { Registry.CurrentUser.DeleteSubKeyTree(AppInfo.UninstallKey, throwOnMissingSubKey: false); } catch { }
        try { File.Delete(AppPaths.ModeFile); } catch { }
        if (!Directory.Exists(Dir)) return;
        if (RunningInstalled)
        {
            // A running exe cannot delete itself: a hidden command removes the folder after this process ends.
            var psi = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "cmd.exe"),
                $"/c ping 127.0.0.1 -n 3 > nul & rmdir /s /q \"{Dir}\"")
            {
                UseShellExecute = false,
                CreateNoWindow = true,
                WorkingDirectory = Path.GetTempPath(),
            };
            try { Process.Start(psi)?.Dispose(); } catch { }
        }
        else
        {
            try { Directory.Delete(Dir, recursive: true); } catch { }
        }
    }

    private static void Shortcut(string path)
    {
        try
        {
            var type = Type.GetTypeFromProgID("WScript.Shell");
            if (type is null) return;
            dynamic shell = Activator.CreateInstance(type)!;
            dynamic link = shell.CreateShortcut(path);
            link.TargetPath = Exe;
            link.WorkingDirectory = Dir;
            link.IconLocation = Exe + ",0";
            link.Description = "Управление компьютерами класса";
            link.Save();
        }
        catch (Exception e)
        {
            AppLog.Error("shortcut", e);
        }
    }
}
