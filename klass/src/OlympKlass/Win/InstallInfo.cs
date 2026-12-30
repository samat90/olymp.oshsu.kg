using Microsoft.Win32;

namespace OlympKlass.Win;

/// <summary>
/// Non-secret facts about the pupil install in HKLM, readable by ordinary users, because the config folder itself
/// is closed to them.
/// </summary>
internal static class InstallInfo
{
    public static bool IsInstalled()
    {
        try
        {
            using var k = Registry.LocalMachine.OpenSubKey(AppPaths.ServiceRegistryKey);
            if (k is not null) return true;
        }
        catch { }
        try { return File.Exists(AppPaths.ConfigPath); }
        catch { return false; }
    }

    public static (string Owner, string Name) Read()
    {
        try
        {
            using var k = Registry.LocalMachine.OpenSubKey(AppPaths.RegistryKey);
            return (k?.GetValue("Owner") as string ?? "", k?.GetValue("Name") as string ?? Environment.MachineName);
        }
        catch
        {
            return ("", Environment.MachineName);
        }
    }

    public static void Write(string owner, string name, int id)
    {
        using var k = Registry.LocalMachine.CreateSubKey(AppPaths.RegistryKey);
        k.SetValue("Owner", owner);
        k.SetValue("Name", name);
        k.SetValue("Id", id, RegistryValueKind.DWord);
        k.SetValue("Version", AppPaths.Version);
    }

    public static void MarkUnpaired()
    {
        try
        {
            using var k = Registry.LocalMachine.CreateSubKey(AppPaths.RegistryKey);
            k.SetValue("Owner", "");
        }
        catch { }
    }

    public static bool GetFlag(string name)
    {
        try
        {
            using var k = Registry.LocalMachine.OpenSubKey(AppPaths.RegistryKey);
            return k?.GetValue(name) is int v && v != 0;
        }
        catch { return false; }
    }

    public static void SetFlag(string name)
    {
        using var k = Registry.LocalMachine.CreateSubKey(AppPaths.RegistryKey);
        k.SetValue(name, 1, RegistryValueKind.DWord);
    }

    public static void Delete()
    {
        try { Registry.LocalMachine.DeleteSubKeyTree(AppPaths.RegistryKey, throwOnMissingSubKey: false); }
        catch { }
    }
}
