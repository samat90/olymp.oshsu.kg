namespace OlympKlass.Core.Util;

/// <summary>Turns a name from the server into a safe Windows file name and avoids overwriting files.</summary>
public static class FileNames
{
    public const string Fallback = "файл";
    public const int MaxLength = 120;

    private static readonly HashSet<string> Reserved = new(StringComparer.OrdinalIgnoreCase)
    {
        "CON", "PRN", "AUX", "NUL",
        "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
        "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
    };

    // Fixed list instead of Path.GetInvalidFileNameChars(), which differs between Linux and Windows.
    private const string Invalid = "<>:\"/\\|?*";

    public static string Sanitize(string? name)
    {
        string s = name ?? "";
        // Drop any directory part the server might have sent.
        int slash = s.LastIndexOfAny(['/', '\\']);
        if (slash >= 0) s = s[(slash + 1)..];

        var chars = s.ToCharArray();
        for (int i = 0; i < chars.Length; i++)
            if (chars[i] < 32 || chars[i] == 127 || Invalid.Contains(chars[i])) chars[i] = '_';
        s = new string(chars).Trim().TrimEnd('.', ' ');

        if (s.Length == 0) s = Fallback;

        string stem = s.Split('.')[0].TrimEnd(' ');
        if (Reserved.Contains(stem)) s = "_" + s;

        if (s.Length > MaxLength)
        {
            string ext = Path.GetExtension(s);
            if (ext.Length > 20) ext = "";
            s = s[..(MaxLength - ext.Length)].TrimEnd('.', ' ') + ext;
        }
        return s;
    }

    /// <summary>"name.ext", then "name (2).ext", "name (3).ext"… until exists() says no.</summary>
    public static string Unique(string name, Func<string, bool> exists)
    {
        if (!exists(name)) return name;
        string ext = Path.GetExtension(name);
        string stem = name[..^ext.Length];
        if (stem.Length == 0) { stem = name; ext = ""; }
        for (int n = 2; ; n++)
        {
            string candidate = $"{stem} ({n}){ext}";
            if (!exists(candidate)) return candidate;
        }
    }

    public static string UniquePath(string directory, string? rawName)
    {
        string name = Unique(Sanitize(rawName), n =>
        {
            string p = Path.Combine(directory, n);
            return File.Exists(p) || Directory.Exists(p);
        });
        return Path.Combine(directory, name);
    }
}
