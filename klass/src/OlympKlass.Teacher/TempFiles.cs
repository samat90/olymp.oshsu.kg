using System.IO;

namespace OlympKlass.Teacher;

/// <summary>%TEMP%\OlympKlass: files copied from pupils and folders packed for the site. A viewer removes its own
/// folder when it closes; whatever a crash left behind goes at the next start once it is a day old.</summary>
internal static class TempFiles
{
    public static string Root => Path.Combine(Path.GetTempPath(), "OlympKlass");

    public static void Remove(string path)
    {
        try
        {
            if (Directory.Exists(path)) Directory.Delete(path, true);
            else if (File.Exists(path)) File.Delete(path);
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }

    public static void CleanOld(TimeSpan age)
    {
        try
        {
            if (!Directory.Exists(Root)) return;
            var limit = DateTime.UtcNow - age;
            foreach (var entry in new DirectoryInfo(Root).EnumerateFileSystemInfos("*", SearchOption.AllDirectories)
                         .OfType<FileInfo>().Where(f => f.LastWriteTimeUtc < limit).ToList())
                try { entry.Delete(); } catch { }
            foreach (var dir in new DirectoryInfo(Root).EnumerateDirectories("*", SearchOption.AllDirectories)
                         .OrderByDescending(d => d.FullName.Length).ToList())
                try { if (!dir.EnumerateFileSystemInfos().Any()) dir.Delete(); } catch { }
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }
}
