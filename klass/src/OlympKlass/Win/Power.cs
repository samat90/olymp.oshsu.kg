using System.Diagnostics;
using System.Text;
using Microsoft.Win32;

namespace OlympKlass.Win;

/// <summary>«Выключить», «Перезагрузить» and getting ready for «Включить» (Wake-on-LAN).</summary>
internal static class Power
{
    /// <summary>Windows shows its own notice with the teacher's reason, then closes programs and switches off.</summary>
    public static void Run(string? mode)
    {
        string flag = mode == "restart" ? "/r" : mode == "shutdown" ? "/s" : "";
        if (flag.Length == 0) return;
        string text = mode == "restart" ? "Учитель перезагружает компьютер" : "Учитель выключает компьютер";
        try
        {
            var psi = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "shutdown.exe"))
            {
                UseShellExecute = false,
                CreateNoWindow = true,
            };
            foreach (var a in new[] { flag, "/f", "/t", "15", "/d", "p:0:0", "/c", text }) psi.ArgumentList.Add(a);
            Process.Start(psi)?.Dispose();
            AppLog.Info("power: " + mode);
        }
        catch (Exception e)
        {
            AppLog.Error("power " + mode, e);
        }
    }

    private const string Script = """
        $ErrorActionPreference = 'SilentlyContinue'
        Get-NetAdapter -Physical | Where-Object { $_.MediaType -ne 'Native 802.11' } | ForEach-Object {
          $n = $_.Name
          $p = Get-NetAdapterPowerManagement -Name $n
          if ($p -and "$($p.WakeOnMagicPacket)" -ne 'Enabled') { Set-NetAdapterPowerManagement -Name $n -WakeOnMagicPacket Enabled -NoRestart }
          $a = Get-NetAdapterAdvancedProperty -Name $n -RegistryKeyword '*WakeOnMagicPacket'
          if ($a -and "$($a.RegistryValue)" -ne '1') { Set-NetAdapterAdvancedProperty -Name $n -RegistryKeyword '*WakeOnMagicPacket' -RegistryValue 1 -NoRestart }
          powercfg /deviceenablewake "$($_.InterfaceDescription)" | Out-Null
        }
        """;

    /// <summary>
    /// Once per computer: the wired network cards listen for the magic packet and may wake the computer, and fast
    /// startup is off (with it, Windows half-sleeps instead of switching off and many cards stop listening).
    /// Applies from the next start, so the network does not drop now. BIOS settings stay with the school's IT.
    /// </summary>
    public static void EnsureWakeOnLan()
    {
        string marker = Path.Combine(AppPaths.DataDir, "wol-1");
        if (File.Exists(marker)) return;
        _ = Task.Run(() =>
        {
            try
            {
                using (var key = Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Control\Session Manager\Power", true))
                    key?.SetValue("HiberbootEnabled", 0, RegistryValueKind.DWord);
                var psi = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe"))
                {
                    UseShellExecute = false,
                    CreateNoWindow = true,
                };
                foreach (var a in new[] { "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand",
                             Convert.ToBase64String(Encoding.Unicode.GetBytes(Script)) }) psi.ArgumentList.Add(a);
                using var p = Process.Start(psi);
                if (p is not null && !p.WaitForExit(120_000)) p.Kill();
                File.WriteAllText(marker, DateTime.UtcNow.ToString("O"));
                AppLog.Info("wake-on-lan prepared");
            }
            catch (Exception e)
            {
                AppLog.Error("wake-on-lan", e);
            }
        });
    }
}
