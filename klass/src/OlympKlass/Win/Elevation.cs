using System.ComponentModel;
using System.Diagnostics;
using System.Security.Principal;
using OlympKlass.Core.Util;

namespace OlympKlass.Win;

internal static class Elevation
{
    public static bool IsElevated()
    {
        using var id = WindowsIdentity.GetCurrent();
        return new WindowsPrincipal(id).IsInRole(WindowsBuiltInRole.Administrator);
    }

    /// <summary>Starts this exe through UAC. Null when the person cancelled the prompt.</summary>
    public static Process? RunElevated(IEnumerable<string> args)
    {
        var psi = new ProcessStartInfo(AppPaths.SelfExe, CommandLine.Join(args))
        {
            UseShellExecute = true,
            Verb = "runas",
        };
        try
        {
            return Process.Start(psi);
        }
        catch (Win32Exception e) when (e.NativeErrorCode == 1223) // ERROR_CANCELLED
        {
            return null;
        }
    }
}
