using System.Globalization;
using System.Text;

namespace OlympKlass.Core.Util;

/// <summary>Appends lines to a file; past maxBytes the file becomes "name.1.ext" and a new one starts.</summary>
public sealed class RotatingLog(string path, long maxBytes = 1024 * 1024)
{
    private readonly object _lock = new();

    public string Path { get; } = path;
    public string OldPath => System.IO.Path.ChangeExtension(Path, null) + ".1" + System.IO.Path.GetExtension(Path);
    public Func<DateTime> Clock { get; set; } = () => DateTime.Now;

    public void Write(string message)
    {
        string line = Clock().ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture) + " " + message + Environment.NewLine;
        lock (_lock)
        {
            try
            {
                var fi = new FileInfo(Path);
                if (fi.Exists && fi.Length + Encoding.UTF8.GetByteCount(line) > maxBytes)
                    File.Move(Path, OldPath, overwrite: true);
                File.AppendAllText(Path, line, Encoding.UTF8);
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
    }
}
