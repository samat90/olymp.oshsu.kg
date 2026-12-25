namespace OlympKlass.Win;

internal static class AppPaths
{
    public const string ServiceName = "OlympKlass";
    public const string ServiceDisplayName = "Олимп Класс";
    public const string PipeName = "OlympKlass";
    public const string RegistryKey = @"SOFTWARE\OlympKlass";
    public const string ServiceRegistryKey = @"SYSTEM\CurrentControlSet\Services\OlympKlass";
    public const string DownloadFolderName = "От учителя";

    public static string DataDir =>
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData), "OlympKlass");
    public static string ConfigPath => Path.Combine(DataDir, "config.json");
    public static string LogPath => Path.Combine(DataDir, "log.txt");
    public static string HelperLogPath => Path.Combine(DataDir, "helper.txt");

    public static string InstallDir =>
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "OlympKlass");
    public static string InstallExe => Path.Combine(InstallDir, "OlympKlass.exe");

    public static string ModeFile =>
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "OlympKlass", "mode");
    public static string TeacherDataDir =>
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "OlympKlass");

    public static string DownloadDir
    {
        get
        {
            string desktop = Environment.GetFolderPath(Environment.SpecialFolder.CommonDesktopDirectory);
            if (string.IsNullOrEmpty(desktop)) desktop = @"C:\Users\Public\Desktop";
            return Path.Combine(desktop, DownloadFolderName);
        }
    }

    public static string SelfExe => Environment.ProcessPath ?? Application.ExecutablePath;

    /// <summary>Server address: OLYMPKLASS_SERVER overrides the default, for testing against another site.</summary>
    public static string DefaultServer
    {
        get
        {
            string? env = Environment.GetEnvironmentVariable("OLYMPKLASS_SERVER");
            return string.IsNullOrWhiteSpace(env) ? Core.Protocol.ApiClient.DefaultBaseUrl : env.Trim().TrimEnd('/');
        }
    }

    public static string Version =>
        typeof(AppPaths).Assembly.GetName().Version is { } v ? $"{v.Major}.{v.Minor}.{v.Build}" : "1.0.0";
}
