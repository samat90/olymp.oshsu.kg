using System.Collections.Specialized;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
using System.Text;
using OlympKlass.Core.Direct;
using OlympKlass.Win;

namespace OlympKlass.Helper;

/// <summary>
/// The pupil's clipboard and folders for the teacher who controls the screen: what is copied goes to the service
/// (it sends it on only while a teacher has the screen open), what the teacher copies is put in here, and the
/// folder under a point tells where dropped files go. Lives on the helper's UI thread (the clipboard needs STA).
/// </summary>
internal sealed class ClipboardBridge : NativeWindow, IDisposable
{
    private const int WM_CLIPBOARDUPDATE = 0x031D;
    private const uint GA_ROOT = 2;
    private const int MaxText = 1 << 20;

    [DllImport("user32.dll", SetLastError = true)] private static extern bool AddClipboardFormatListener(IntPtr hwnd);
    [DllImport("user32.dll", SetLastError = true)] private static extern bool RemoveClipboardFormatListener(IntPtr hwnd);
    [DllImport("user32.dll")] private static extern uint GetClipboardSequenceNumber();
    [DllImport("user32.dll")] private static extern IntPtr WindowFromPoint(Native.POINT p);
    [DllImport("user32.dll")] private static extern IntPtr GetAncestor(IntPtr hwnd, uint flags);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetClassName(IntPtr hwnd, StringBuilder name, int max);

    private readonly Action<ClipContent> _changed;
    private readonly System.Windows.Forms.Timer _debounce = new() { Interval = 300 };
    private uint _ours;

    public ClipboardBridge(Action<ClipContent> changed)
    {
        _changed = changed;
        CreateHandle(new CreateParams { Parent = new IntPtr(-3) }); // a message-only window
        AddClipboardFormatListener(Handle);
        _debounce.Tick += (_, _) => { _debounce.Stop(); Read(); };
    }

    protected override void WndProc(ref Message m)
    {
        if (m.Msg == WM_CLIPBOARDUPDATE && GetClipboardSequenceNumber() != _ours)
        {
            // Programs often write the clipboard several times in a row.
            _debounce.Stop();
            _debounce.Start();
        }
        base.WndProc(ref m);
    }

    private void Read()
    {
        if (GetClipboardSequenceNumber() == _ours) return;
        try
        {
            if (Clipboard.ContainsFileDropList())
            {
                var files = Clipboard.GetFileDropList().Cast<string>().Where(p => File.Exists(p) || Directory.Exists(p)).ToList();
                if (files.Count > 0) _changed(new ClipContent(Files: files));
            }
            else if (Clipboard.ContainsImage())
            {
                using var img = Clipboard.GetImage();
                if (img is null) return;
                using var ms = new MemoryStream();
                img.Save(ms, ImageFormat.Png);
                if (ms.Length < DirectProtocol.MaxClipImage) _changed(new ClipContent(Png: ms.ToArray()));
            }
            else if (Clipboard.ContainsText())
            {
                string text = Clipboard.GetText();
                if (text.Length <= MaxText) _changed(new ClipContent(Text: text));
            }
        }
        catch (Exception e) when (e is ExternalException or ThreadStateException or IOException)
        {
            // Another program holds the clipboard: this copy is skipped.
        }
    }

    /// <summary>What the teacher copied; it does not come back as the pupil's own copy.</summary>
    public void Set(string? text, byte[]? png, IReadOnlyList<string>? files)
    {
        var data = new DataObject();
        if (files is { Count: > 0 })
        {
            var list = new StringCollection();
            list.AddRange([.. files]);
            data.SetFileDropList(list);
        }
        else if (png is { Length: > 0 })
        {
            using var ms = new MemoryStream(png);
            using var img = Image.FromStream(ms);
            data.SetImage(new Bitmap(img));
            data.SetData("PNG", new MemoryStream(png));
        }
        else if (text is not null)
        {
            data.SetText(text, TextDataFormat.UnicodeText);
        }
        else
        {
            return;
        }
        Clipboard.SetDataObject(data, true, 10, 100);
        _ours = GetClipboardSequenceNumber();
    }

    /// <summary>The folder under (x, y): an Explorer window's, the desktop, or null for anything else.</summary>
    public static string? FolderAt(int x, int y)
    {
        IntPtr hwnd = WindowFromPoint(new Native.POINT { X = x, Y = y });
        if (hwnd == IntPtr.Zero) return null;
        IntPtr root = GetAncestor(hwnd, GA_ROOT);
        var cls = new StringBuilder(64);
        GetClassName(root, cls, cls.Capacity);
        string name = cls.ToString();
        if (name is "Progman" or "WorkerW") return Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
        if (name is not ("CabinetWClass" or "ExploreWClass")) return null;
        try
        {
            var type = Type.GetTypeFromProgID("Shell.Application");
            if (type is null) return null;
            dynamic shell = Activator.CreateInstance(type)!;
            try
            {
                foreach (dynamic w in shell.Windows())
                {
                    try
                    {
                        if (new IntPtr((long)w.HWND) != root) continue;
                        string? path = w.Document?.Folder?.Self?.Path;
                        if (!string.IsNullOrEmpty(path) && Directory.Exists(path)) return path;
                    }
                    catch { }
                }
            }
            finally
            {
                Marshal.FinalReleaseComObject(shell);
            }
        }
        catch { }
        return null;
    }

    public void Dispose()
    {
        _debounce.Dispose();
        if (Handle != IntPtr.Zero)
        {
            RemoveClipboardFormatListener(Handle);
            DestroyHandle();
        }
    }
}
