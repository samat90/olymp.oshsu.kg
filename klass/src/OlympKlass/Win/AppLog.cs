using OlympKlass.Core.Util;

namespace OlympKlass.Win;

/// <summary>Process-wide log. Never pass the token here.</summary>
internal static class AppLog
{
    private static RotatingLog? _log;

    public static void Init(string path)
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(path)!);
            _log = new RotatingLog(path);
        }
        catch
        {
            _log = null;
        }
    }

    public static void Info(string message) => _log?.Write(message);

    public static void Error(string what, Exception e) => _log?.Write($"{what}: {e.GetType().Name}: {e.Message}");
}
