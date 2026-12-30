using System.Runtime.InteropServices;
using Microsoft.Win32;
using OlympKlass.Core.Util;

namespace OlympKlass.Win;

internal static class SystemInfo
{
    public static string OsName()
    {
        try
        {
            using var k = Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Microsoft\Windows NT\CurrentVersion");
            string? product = k?.GetValue("ProductName") as string;
            string? display = k?.GetValue("DisplayVersion") as string ?? k?.GetValue("ReleaseId") as string;
            int.TryParse(k?.GetValue("CurrentBuildNumber") as string ?? k?.GetValue("CurrentBuild") as string, out int build);
            return OsInfo.Compose(product, display, build);
        }
        catch
        {
            return "Windows";
        }
    }

    /// <summary>Stable id of this Windows install, so pairing again keeps the same computer record.</summary>
    public static string MachineId()
    {
        try
        {
            using var k = Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Microsoft\Cryptography");
            if (k?.GetValue("MachineGuid") is string g && g.Length > 0) return g;
        }
        catch { }
        return Environment.MachineName;
    }

    /// <summary>User signed in at the console, "" when nobody is.</summary>
    public static string ConsoleUser()
    {
        uint session = Native.WTSGetActiveConsoleSessionId();
        if (session == Native.InvalidSessionId) return "";
        if (!Native.WTSQuerySessionInformation(IntPtr.Zero, session, Native.WTSUserName, out IntPtr buf, out _))
            return "";
        try
        {
            return Marshal.PtrToStringUni(buf) ?? "";
        }
        finally
        {
            Native.WTSFreeMemory(buf);
        }
    }
}
