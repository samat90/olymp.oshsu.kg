using System.Diagnostics;
using System.Security.AccessControl;
using System.Security.Principal;
using System.ServiceProcess;
using Microsoft.Win32;
using OlympKlass.Core.Agent;
using OlympKlass.Core.Protocol;
using OlympKlass.Core.Util;

namespace OlympKlass.Win;

/// <summary>Pupil-mode install and removal. Runs elevated.</summary>
internal static class Installer
{
    public const int ExitOk = 0;
    public const int ExitInvalid = 1;
    public const int ExitRefused = 2;
    public const int ExitNetwork = 3;
    public const int ExitFailed = 4;
    public const int ExitNotElevated = 5;

    public sealed record Result(int ExitCode, string Message)
    {
        public bool Ok => ExitCode == ExitOk;
    }

    private const string SasPolicyKey = @"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System";
    private const string SasFlag = "SasPolicySet";

    public static async Task<Result> InstallAsync(string? code, string? name, string? server)
    {
        string? error = Pairing.Validate(code, string.IsNullOrWhiteSpace(name) ? Environment.MachineName : name,
            out string cleanCode, out string cleanName);
        if (error is not null) return new Result(ExitInvalid, error);
        if (!Elevation.IsElevated()) return new Result(ExitNotElevated, "Нужны права администратора");

        string baseUrl = string.IsNullOrWhiteSpace(server) ? AppPaths.DefaultServer : server.Trim().TrimEnd('/');
        string os = SystemInfo.OsName();
        string machine = SystemInfo.MachineId();

        using var http = Http.Create();
        var api = new ApiClient(http, baseUrl, AppPaths.Version);
        var pair = await api.PairAsync(new PairRequest
        {
            Code = cleanCode, Name = cleanName, Machine = machine, Os = os, Version = AppPaths.Version,
        }).ConfigureAwait(false);
        if (!pair.Ok)
            return new Result(pair.NetworkError ? ExitNetwork : ExitRefused, pair.Error ?? "Ошибка");
        var p = pair.Response!;

        try
        {
            StopService();
            KillOthers(AppPaths.InstallExe);
            CopySelf();
            PrepareDataDir();
            var store = new ConfigStore(AppPaths.ConfigPath, new DpapiProtector());
            store.Save(new AgentConfig
            {
                Server = baseUrl,
                Token = p.Token,
                ComputerId = p.Id,
                Name = string.IsNullOrEmpty(p.Name) ? cleanName : p.Name,
                Owner = p.Owner,
                Machine = machine,
                Locked = false,
            });
            InstallInfo.Write(p.Owner, string.IsNullOrEmpty(p.Name) ? cleanName : p.Name, p.Id);
            EnableSoftwareSas();
            RegisterService();
            WriteEntry();
            EnsureFirewall();
            StartService();
            AppLog.Info($"installed, computer {p.Id}");
            return new Result(ExitOk, "Готово");
        }
        catch (Exception e)
        {
            AppLog.Error("install", e);
            return new Result(ExitFailed, "Не удалось установить: " + e.Message);
        }
    }

    public static Result Uninstall()
    {
        if (!Elevation.IsElevated()) return new Result(ExitNotElevated, "Нужны права администратора");
        try
        {
            StopService();
            if (ServiceExists()) Sc("delete", AppPaths.ServiceName);
            KillOthers(AppPaths.InstallExe);
            RestoreSoftwareSas();
            RemoveFirewall();
            try { Registry.LocalMachine.DeleteSubKeyTree(AppInfo.UninstallKey, throwOnMissingSubKey: false); } catch { }
            InstallInfo.Delete();
            DeleteDirectory(AppPaths.DataDir);
            RemoveInstalledExe();
            return new Result(ExitOk, "Готово");
        }
        catch (Exception e)
        {
            return new Result(ExitFailed, "Не удалось удалить: " + e.Message);
        }
    }

    /// <summary>The entry in «Приложения» (removal needs an administrator); the service writes it again after an update.</summary>
    public static void WriteEntry()
    {
        try
        {
            long size = File.Exists(AppPaths.InstallExe) ? new FileInfo(AppPaths.InstallExe).Length : 0;
            using var key = Registry.LocalMachine.CreateSubKey(AppInfo.UninstallKey);
            foreach (var (name, value) in AppInfo.UninstallValues(AppPaths.Version, AppPaths.InstallExe, teacher: false, size))
                key.SetValue(name, value, value is int ? RegistryValueKind.DWord : RegistryValueKind.String);
        }
        catch (Exception e)
        {
            AppLog.Error("uninstall entry", e);
        }
    }

    private static void CopySelf()
    {
        string src = AppPaths.SelfExe;
        string dst = AppPaths.InstallExe;
        Directory.CreateDirectory(AppPaths.InstallDir);
        if (string.Equals(Path.GetFullPath(src), Path.GetFullPath(dst), StringComparison.OrdinalIgnoreCase)) return;
        // The old copy may still be held for a moment after its processes ended.
        for (int i = 0; ; i++)
        {
            try
            {
                File.Copy(src, dst, overwrite: true);
                return;
            }
            catch (IOException) when (i < 10)
            {
                Thread.Sleep(500);
            }
        }
    }

    /// <summary>Config folder: SYSTEM and Administrators only, nothing inherited, so pupils cannot read the token.</summary>
    private static void PrepareDataDir()
    {
        var system = new SecurityIdentifier(WellKnownSidType.LocalSystemSid, null);
        var admins = new SecurityIdentifier(WellKnownSidType.BuiltinAdministratorsSid, null);
        // Users may create folders in ProgramData; one made by a pupil in advance is thrown away.
        var existing = new DirectoryInfo(AppPaths.DataDir);
        if (existing.Exists)
        {
            var owner = existing.GetAccessControl().GetOwner(typeof(SecurityIdentifier));
            if (owner is not null && !owner.Equals(system) && !owner.Equals(admins))
                existing.Delete(recursive: true);
        }
        var dir = Directory.CreateDirectory(AppPaths.DataDir);
        var sec = new DirectorySecurity();
        sec.SetAccessRuleProtection(isProtected: true, preserveInheritance: false);
        const InheritanceFlags inherit = InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit;
        sec.AddAccessRule(new FileSystemAccessRule(system, FileSystemRights.FullControl, inherit, PropagationFlags.None, AccessControlType.Allow));
        sec.AddAccessRule(new FileSystemAccessRule(admins, FileSystemRights.FullControl, inherit, PropagationFlags.None, AccessControlType.Allow));
        sec.SetOwner(admins);
        dir.SetAccessControl(sec);
    }

    /// <summary>SendSAS from a service needs this policy; remember that we set it so removal can undo it.</summary>
    private static void EnableSoftwareSas()
    {
        try
        {
            using var k = Registry.LocalMachine.CreateSubKey(SasPolicyKey);
            if (k.GetValue("SoftwareSASGeneration") is int v && (v & 1) != 0) return;
            k.SetValue("SoftwareSASGeneration", 1, RegistryValueKind.DWord);
            InstallInfo.SetFlag(SasFlag);
        }
        catch (Exception e)
        {
            AppLog.Error("sas policy", e);
        }
    }

    private static void RestoreSoftwareSas()
    {
        if (!InstallInfo.GetFlag(SasFlag)) return;
        try
        {
            using var k = Registry.LocalMachine.OpenSubKey(SasPolicyKey, writable: true);
            k?.DeleteValue("SoftwareSASGeneration", throwOnMissingValue: false);
        }
        catch { }
    }

    private static void RegisterService()
    {
        string binPath = $"\"{AppPaths.InstallExe}\" --service";
        if (ServiceExists())
            Sc("config", AppPaths.ServiceName, "binPath=", binPath, "start=", "auto", "obj=", "LocalSystem",
                "DisplayName=", AppPaths.ServiceDisplayName);
        else
            Sc("create", AppPaths.ServiceName, "binPath=", binPath, "start=", "auto", "obj=", "LocalSystem",
                "DisplayName=", AppPaths.ServiceDisplayName);
        Sc("description", AppPaths.ServiceName, "Олимп Класс: управление компьютером класса");
        // Restart 5 s after every failure; the counter resets after a day.
        Sc("failure", AppPaths.ServiceName, "reset=", "86400", "actions=", "restart/5000/restart/5000/restart/5000");
        Sc("failureflag", AppPaths.ServiceName, "1");
    }

    private static bool ServiceExists()
    {
        try
        {
            using var sc = new ServiceController(AppPaths.ServiceName);
            _ = sc.Status;
            return true;
        }
        catch (InvalidOperationException)
        {
            return false;
        }
    }

    private static void StartService()
    {
        using var sc = new ServiceController(AppPaths.ServiceName);
        if (sc.Status != ServiceControllerStatus.Running)
        {
            sc.Start();
            sc.WaitForStatus(ServiceControllerStatus.Running, TimeSpan.FromSeconds(30));
        }
    }

    private static void StopService()
    {
        if (!ServiceExists()) return;
        try
        {
            using var sc = new ServiceController(AppPaths.ServiceName);
            if (sc.Status is ServiceControllerStatus.Stopped) return;
            if (sc.Status != ServiceControllerStatus.StopPending) sc.Stop();
            sc.WaitForStatus(ServiceControllerStatus.Stopped, TimeSpan.FromSeconds(30));
        }
        catch (Exception e)
        {
            AppLog.Error("stop service", e);
        }
    }

    /// <summary>Ends other processes started from the installed exe (helpers, status windows).</summary>
    private static void KillOthers(string exePath)
    {
        int self = Environment.ProcessId;
        foreach (var p in Process.GetProcessesByName("OlympKlass"))
        {
            using (p)
            {
                if (p.Id == self) continue;
                try
                {
                    string? path = p.MainModule?.FileName;
                    if (path is null || !string.Equals(path, exePath, StringComparison.OrdinalIgnoreCase)) continue;
                    p.Kill();
                    p.WaitForExit(5000);
                }
                catch { }
            }
        }
    }

    private static void RemoveInstalledExe()
    {
        string exe = AppPaths.InstallExe;
        bool running = string.Equals(Path.GetFullPath(AppPaths.SelfExe), Path.GetFullPath(exe), StringComparison.OrdinalIgnoreCase);
        if (running)
        {
            Native.MoveFileEx(exe, null, Native.MOVEFILE_DELAY_UNTIL_REBOOT);
            Native.MoveFileEx(AppPaths.InstallDir, null, Native.MOVEFILE_DELAY_UNTIL_REBOOT);
            return;
        }
        try { if (File.Exists(exe)) File.Delete(exe); }
        catch { Native.MoveFileEx(exe, null, Native.MOVEFILE_DELAY_UNTIL_REBOOT); }
        DeleteDirectory(AppPaths.InstallDir);
    }

    private static void DeleteDirectory(string dir)
    {
        try { if (Directory.Exists(dir)) Directory.Delete(dir, recursive: true); }
        catch (Exception e) { AppLog.Error("delete " + dir, e); }
    }

    public const string FirewallRule = "Олимп Класс";

    /// <summary>The direct link: incoming UDP to this program only, from private addresses only. The service
    /// calls it after every update too, so computers installed before the direct link get the rule.</summary>
    public static void EnsureFirewall()
    {
        try
        {
            Netsh("delete", "rule", "name=" + FirewallRule);
            Netsh("add", "rule", "name=" + FirewallRule, "dir=in", "action=allow", "protocol=UDP",
                "program=" + AppPaths.InstallExe, "remoteip=" + Core.Direct.Firewall.PrivateRanges, "profile=any", "enable=yes");
        }
        catch (Exception e)
        {
            AppLog.Error("firewall", e);
        }
    }

    private static void RemoveFirewall()
    {
        try { Netsh("delete", "rule", "name=" + FirewallRule); }
        catch (Exception e) { AppLog.Error("firewall", e); }
    }

    private static int Netsh(params string[] args)
    {
        var psi = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "netsh.exe"))
        {
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
        };
        psi.ArgumentList.Add("advfirewall");
        psi.ArgumentList.Add("firewall");
        foreach (var a in args) psi.ArgumentList.Add(a);
        using var p = Process.Start(psi) ?? throw new InvalidOperationException("netsh.exe");
        p.StandardOutput.ReadToEnd();
        p.WaitForExit(30000);
        return p.ExitCode;
    }

    private static void Sc(params string[] args)
    {
        var psi = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "sc.exe"))
        {
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
        };
        foreach (var a in args) psi.ArgumentList.Add(a);
        using var p = Process.Start(psi) ?? throw new InvalidOperationException("sc.exe");
        string output = p.StandardOutput.ReadToEnd();
        p.WaitForExit(30000);
        if (p.ExitCode != 0)
            throw new InvalidOperationException($"sc {args[0]}: {p.ExitCode} {output.Trim()}");
    }
}
