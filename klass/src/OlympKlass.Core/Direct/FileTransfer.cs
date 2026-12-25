using System.Text.Json;
using OlympKlass.Core.Util;

namespace OlympKlass.Core.Direct;

/// <summary>Where received files go: "drop" (the folder under the teacher's cursor), "clip" (for the clipboard),
/// or nothing (the «От учителя» folder).</summary>
public static class FileTargets
{
    public const string Drop = "drop";
    public const string Clip = "clip";
}

/// <summary>
/// Files and folders over the channel, both ways: {"t":"file","name":"Папка/a.txt","size":N,"to":"drop"}, then
/// pieces [3][bytes], then {"t":"file-end"}; the receiver answers {"t":"file-ok"} or {"t":"file-error"}.
/// {"t":"mkdir","name":"Папка/пустая","to":…} makes an empty folder. A batch keeps its top folders together and
/// gives an existing name « (2)».
/// </summary>
public sealed class FileReceiver(Func<string?, string?> directoryFor, Action<object> reply)
{
    public const long MaxBatch = 4L << 30;

    private readonly Dictionary<string, string> _tops = new(StringComparer.OrdinalIgnoreCase);
    private readonly List<string> _saved = [];
    private FileStream? _file;
    private string? _part;
    private string? _dest;
    private long _size;
    private long _got;
    private long _batch;

    /// <summary>Full paths of the top-level files and folders received since <see cref="NewBatch"/>.</summary>
    public IReadOnlyList<string> Saved => _saved;
    public int Files { get; private set; }

    public void NewBatch()
    {
        _tops.Clear();
        _saved.Clear();
        Files = 0;
        _batch = 0;
    }

    /// <summary>Handles the file messages; false for anything else.</summary>
    public bool Handle(string type, JsonElement msg)
    {
        switch (type)
        {
            case "file":
                Start(Str(msg, "name"), msg.TryGetProperty("size", out var s) && s.TryGetInt64(out long size) ? size : -1, Str(msg, "to"));
                return true;
            case "mkdir":
                MakeDirectory(Str(msg, "name"), Str(msg, "to"));
                return true;
            case "file-end":
                End();
                return true;
            case "file-cancel":
                Drop();
                return true;
        }
        return false;
    }

    public void Chunk(ReadOnlySpan<byte> data)
    {
        if (_file is null) return;
        if (_got + data.Length > _size)
        {
            Drop();
            reply(new { t = "file-error", error = "size" });
            return;
        }
        _file.Write(data);
        _got += data.Length;
    }

    private void Start(string? name, long size, string? to)
    {
        Drop();
        _batch += Math.Max(0, size);
        if (size < 0 || size > DirectProtocol.MaxFile || _batch > MaxBatch)
        {
            reply(new { t = "file-error", error = "size" });
            return;
        }
        string? dest = Resolve(name, to, directory: false);
        if (dest is null)
        {
            reply(new { t = "file-error", error = "name" });
            return;
        }
        Directory.CreateDirectory(Path.GetDirectoryName(dest)!);
        _part = Path.Combine(Path.GetDirectoryName(dest)!, $"~olympklass-{Guid.NewGuid():N}.part");
        _file = new FileStream(_part, FileMode.CreateNew, FileAccess.Write, FileShare.None);
        try { File.SetAttributes(_part, FileAttributes.Hidden); } catch { }
        _dest = dest;
        _size = size;
        _got = 0;
    }

    private void End()
    {
        if (_file is null || _part is null || _dest is null) return;
        _file.Dispose();
        _file = null;
        if (_got != _size)
        {
            Drop();
            reply(new { t = "file-error", error = "size" });
            return;
        }
        string dest = File.Exists(_dest) || Directory.Exists(_dest)
            ? FileNames.UniquePath(Path.GetDirectoryName(_dest)!, Path.GetFileName(_dest))
            : _dest;
        File.Move(_part, dest);
        try { File.SetAttributes(dest, FileAttributes.Normal); } catch { }
        _part = null;
        _dest = null;
        Files++;
        reply(new { t = "file-ok", name = Path.GetFileName(dest) });
    }

    private void MakeDirectory(string? name, string? to)
    {
        string? dir = Resolve(name, to, directory: true);
        if (dir is not null) Directory.CreateDirectory(dir);
    }

    /// <summary>The full path for a relative name, inside the target folder only; null when the name is empty.</summary>
    private string? Resolve(string? name, string? to, bool directory)
    {
        string? root = directoryFor(to);
        if (string.IsNullOrEmpty(root)) return null;
        var parts = (name ?? "").Split(['/', '\\'], StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
            .Where(p => p is not ("." or "..")).Select(FileNames.Sanitize).Where(p => p.Length > 0).ToList();
        if (parts.Count == 0) return null;
        Directory.CreateDirectory(root);
        // The first part is a file or a folder of the batch: a new name when it is already there.
        if (!_tops.TryGetValue(parts[0], out var top))
        {
            bool single = parts.Count == 1 && !directory;
            top = single ? parts[0] : Path.GetFileName(FileNames.UniquePath(root, parts[0]));
            _tops[parts[0]] = top;
            if (!single) _saved.Add(Path.Combine(root, top));
        }
        parts[0] = top;
        string full = Path.GetFullPath(Path.Combine([root, .. parts]));
        string rootFull = Path.GetFullPath(root).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
        if (!full.StartsWith(rootFull, StringComparison.OrdinalIgnoreCase)) return null;
        if (parts.Count == 1 && !directory)
        {
            // A single file of the batch: its final name is known only at the end (« (2)»).
            string final = File.Exists(full) || Directory.Exists(full) ? FileNames.UniquePath(root, parts[0]) : full;
            _saved.Add(final);
            return final;
        }
        return full;
    }

    public void Drop()
    {
        _file?.Dispose();
        _file = null;
        if (_part is not null)
        {
            try { File.Delete(_part); } catch { }
            _part = null;
        }
        _dest = null;
    }

    private static string? Str(JsonElement e, string name) =>
        e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() : null;
}

/// <summary>What a batch of paths turns into on the channel: files with names relative to their parent folder,
/// empty folders as mkdir.</summary>
public static class FileTree
{
    public sealed record Entry(string FullPath, string Name, long Size, bool Directory);

    public static List<Entry> Expand(IEnumerable<string> paths, int maxEntries = 20000)
    {
        var list = new List<Entry>();
        foreach (string raw in paths)
        {
            string path = Path.GetFullPath(raw).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            if (File.Exists(path))
            {
                list.Add(new Entry(path, Path.GetFileName(path), new FileInfo(path).Length, false));
            }
            else if (Directory.Exists(path))
            {
                string parent = Path.GetDirectoryName(path) ?? path;
                Walk(path, parent, list, maxEntries);
            }
            if (list.Count > maxEntries) throw new InvalidOperationException("too many files");
        }
        return list;
    }

    private static void Walk(string dir, string parent, List<Entry> list, int max)
    {
        string Rel(string p) => Path.GetRelativePath(parent, p).Replace('\\', '/');
        var files = SafeFiles(dir);
        var dirs = SafeDirs(dir);
        if (files.Length == 0 && dirs.Length == 0) list.Add(new Entry(dir, Rel(dir), 0, true));
        foreach (var f in files)
        {
            try { list.Add(new Entry(f, Rel(f), new FileInfo(f).Length, false)); } catch { }
            if (list.Count > max) return;
        }
        foreach (var d in dirs)
        {
            // Links can loop; a folder link is copied as an empty folder.
            if (new DirectoryInfo(d).Attributes.HasFlag(FileAttributes.ReparsePoint)) { list.Add(new Entry(d, Rel(d), 0, true)); continue; }
            Walk(d, parent, list, max);
            if (list.Count > max) return;
        }
    }

    private static string[] SafeFiles(string d) { try { return Directory.GetFiles(d); } catch { return []; } }
    private static string[] SafeDirs(string d) { try { return Directory.GetDirectories(d); } catch { return []; } }
}
