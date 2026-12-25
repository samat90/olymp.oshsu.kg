using System.ServiceProcess;
using OlympKlass.Core.Util;
using OlympKlass.Helper;
using OlympKlass.Service;
using OlympKlass.UI;
using OlympKlass.Win;

namespace OlympKlass;

internal static class Program
{
    [STAThread]
    private static int Main(string[] args)
    {
        var opt = CommandLine.Parse(args);
        switch (opt.Mode)
        {
            case LaunchMode.Service:
                AppLog.Init(AppPaths.LogPath);
                ServiceBase.Run(new AgentService());
                return 0;

            case LaunchMode.Helper:
                AppLog.Init(AppPaths.HelperLogPath);
                ApplicationConfiguration.Initialize();
                Application.Run(new HelperApp());
                return 0;

            case LaunchMode.SilentStudent:
                return Silent(opt);

            case LaunchMode.Install:
                return InstallElevated(opt);

            case LaunchMode.Uninstall:
                return Uninstall(args.Contains("--again"));

            case LaunchMode.UninstallTeacher:
                ApplicationConfiguration.Initialize();
                if (MessageBox.Show("Удалить «Олимп Класс»?", "Олимп Класс", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes)
                    return 0;
                AppLog.Init(Path.Combine(Path.GetTempPath(), "olympklass.txt"));
                TeacherSetup.Uninstall();
                MessageBox.Show("«Олимп Класс» удалён", "Олимп Класс", MessageBoxButtons.OK, MessageBoxIcon.Information);
                return 0;

            default:
                if (!InstallInfo.IsInstalled() && (IsTeacherMode() || args.Contains("--teacher"))) return RunTeacher();
                ApplicationConfiguration.Initialize();
                RunUi(StartForm());
                return 0;
        }
    }

    /// <summary>OlympKlass.exe /student CODE=123456 [NAME=PC-01]: no windows, exit code only.</summary>
    private static int Silent(LaunchOptions opt)
    {
        if (!Elevation.IsElevated()) return Installer.ExitNotElevated;
        AppLog.Init(AppPaths.LogPath);
        var r = Installer.InstallAsync(opt.Code, opt.Name, opt.Server).GetAwaiter().GetResult();
        if (!r.Ok) AppLog.Info("silent install failed: " + r.Message);
        return r.ExitCode;
    }

    /// <summary>The elevated half of «Привязать»: the window that started it shows the result.</summary>
    private static int InstallElevated(LaunchOptions opt)
    {
        AppLog.Init(AppPaths.LogPath);
        var r = Installer.InstallAsync(opt.Code, opt.Name, opt.Server).GetAwaiter().GetResult();
        if (!string.IsNullOrEmpty(opt.ResultPath))
        {
            try { File.WriteAllText(opt.ResultPath, r.Message); }
            catch { }
        }
        else
        {
            ApplicationConfiguration.Initialize();
            MessageBox.Show(r.Message, "Олимп Класс", MessageBoxButtons.OK, r.Ok ? MessageBoxIcon.Information : MessageBoxIcon.Warning);
        }
        return r.ExitCode;
    }

    /// <summary>--uninstall from «Приложения»; --uninstall --again from «Изменить» opens the wizard afterwards.</summary>
    private static int Uninstall(bool again)
    {
        ApplicationConfiguration.Initialize();
        if (!Elevation.IsElevated())
        {
            Elevation.RunElevated(again ? ["--uninstall", "--again"] : ["--uninstall"])?.Dispose();
            return 0;
        }
        var r = Installer.Uninstall();
        if (!r.Ok)
        {
            MessageBox.Show(r.Message, "Олимп Класс", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return r.ExitCode;
        }
        if (!again)
        {
            MessageBox.Show("«Олимп Класс» удалён", "Олимп Класс", MessageBoxButtons.OK, MessageBoxIcon.Information);
            return 0;
        }
        RunUi(new FirstRunForm());
        return 0;
    }

    private static Form StartForm() => InstallInfo.IsInstalled() ? new StatusForm() : new FirstRunForm();

    /// <summary>Teacher mode: the WPF window; the site only signs in, gives the data and introduces the computers.</summary>
    private static int RunTeacher()
    {
        AppLog.Init(Path.Combine(AppPaths.TeacherDataDir, "teacher.txt"));
        string server = AppPaths.DefaultServer;
        bool local = Uri.TryCreate(server, UriKind.Absolute, out var uri) && uri.IsLoopback;
        return Teacher.TeacherApp.Run(new Teacher.TeacherHost
        {
            Server = server,
            Version = AppPaths.Version,
            DataDir = local && Environment.GetEnvironmentVariable("OLYMPKLASS_TEACHER_DIR") is { Length: > 0 } dir ? dir : AppPaths.TeacherDataDir,
            Icon = () => typeof(Program).Assembly.GetManifestResourceStream("OlympKlass.app.ico")!,
            UpdateSelf = TeacherUpdate.RunAsync,
            Restart = TeacherUpdate.Restart,
            ChangeMode = ChangeMode,
            // Tests against a site on this computer only.
            PresetToken = local ? Environment.GetEnvironmentVariable("OLYMPKLASS_TEACHER_TOKEN") : null,
            NoBrowser = local && Environment.GetEnvironmentVariable("OLYMPKLASS_NO_BROWSER") == "1",
        });
    }

    private static void ChangeMode()
    {
        try { File.Delete(AppPaths.ModeFile); } catch { }
        try { System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(AppPaths.SelfExe) { UseShellExecute = false })?.Dispose(); }
        catch { }
        System.Windows.Application.Current?.Shutdown();
    }

    private static bool IsTeacherMode()
    {
        try
        {
            return File.Exists(AppPaths.ModeFile) &&
                   File.ReadAllText(AppPaths.ModeFile).Trim().Equals("teacher", StringComparison.OrdinalIgnoreCase);
        }
        catch
        {
            return false;
        }
    }

    private static void RunUi(Form first)
    {
        var router = new Router(first);
        Router.Current = router;
        Application.Run(router);
    }
}
