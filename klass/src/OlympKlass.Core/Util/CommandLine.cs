namespace OlympKlass.Core.Util;

public enum LaunchMode { Interactive, Service, Helper, Install, Uninstall, SilentStudent, UninstallTeacher }

public sealed class LaunchOptions
{
    public LaunchMode Mode { get; init; }
    public string? Code { get; init; }
    public string? Name { get; init; }
    public string? Server { get; init; }
    public string? ResultPath { get; init; }
}

/// <summary>
/// Arguments: none | --service | --helper | --install --code C --name N [--server U] [--result F] | --uninstall |
/// --uninstall-teacher |
/// /student CODE=123456 [NAME=PC-01] [SERVER=https://…]
/// </summary>
public static class CommandLine
{
    public static LaunchOptions Parse(IReadOnlyList<string> args)
    {
        if (args.Count == 0) return new LaunchOptions { Mode = LaunchMode.Interactive };
        string first = args[0].Trim();

        if (Is(first, "/student") || Is(first, "--student") || Is(first, "-student"))
        {
            string? code = null, name = null, server = null;
            for (int i = 1; i < args.Count; i++)
            {
                string a = args[i].TrimStart('/', '-');
                int eq = a.IndexOf('=');
                if (eq <= 0) continue;
                string key = a[..eq].Trim();
                string val = a[(eq + 1)..].Trim().Trim('"');
                if (Is(key, "CODE")) code = val;
                else if (Is(key, "NAME")) name = val;
                else if (Is(key, "SERVER")) server = val;
            }
            return new LaunchOptions { Mode = LaunchMode.SilentStudent, Code = code, Name = name, Server = server };
        }

        if (Is(first, "--service")) return new LaunchOptions { Mode = LaunchMode.Service };
        if (Is(first, "--helper")) return new LaunchOptions { Mode = LaunchMode.Helper };
        if (Is(first, "--uninstall")) return new LaunchOptions { Mode = LaunchMode.Uninstall };
        if (Is(first, "--uninstall-teacher")) return new LaunchOptions { Mode = LaunchMode.UninstallTeacher };
        if (Is(first, "--install"))
        {
            return new LaunchOptions
            {
                Mode = LaunchMode.Install,
                Code = Value(args, "--code"),
                Name = Value(args, "--name"),
                Server = Value(args, "--server"),
                ResultPath = Value(args, "--result"),
            };
        }
        return new LaunchOptions { Mode = LaunchMode.Interactive };
    }

    /// <summary>Quotes one argument the way CommandLineToArgvW reads it back.</summary>
    public static string Quote(string arg)
    {
        if (arg.Length > 0 && arg.IndexOfAny([' ', '\t', '"']) < 0) return arg;
        var sb = new System.Text.StringBuilder("\"");
        int backslashes = 0;
        foreach (char c in arg)
        {
            if (c == '\\') { backslashes++; continue; }
            if (c == '"') { sb.Append('\\', backslashes * 2 + 1); sb.Append('"'); }
            else { sb.Append('\\', backslashes); sb.Append(c); }
            backslashes = 0;
        }
        sb.Append('\\', backslashes * 2);
        sb.Append('"');
        return sb.ToString();
    }

    public static string Join(IEnumerable<string> args) => string.Join(" ", args.Select(Quote));

    private static string? Value(IReadOnlyList<string> args, string key)
    {
        for (int i = 0; i < args.Count - 1; i++)
            if (Is(args[i], key)) return args[i + 1];
        return null;
    }

    private static bool Is(string a, string b) => string.Equals(a, b, StringComparison.OrdinalIgnoreCase);
}
