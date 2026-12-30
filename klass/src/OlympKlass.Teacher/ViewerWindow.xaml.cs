using System.Collections.Specialized;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Runtime.InteropServices;
using System.Net.Http;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using OlympKlass.Core.Direct;
using OlympKlass.Core.Protocol;
using OlympKlass.Core.Screen;
using OlympKlass.Core.Teacher;
using OlympKlass.Core.Util;

namespace OlympKlass.Teacher;

/// <summary>
/// One computer's screen. Straight over the school network when a direct link opens, through the site
/// otherwise. «Только смотреть» by default; «Управлять» (F8) sends the mouse and the keyboard.
/// </summary>
public partial class ViewerWindow : Window, IToastHost
{
    private readonly PcInfo _pc;
    private readonly MainWindow _main;
    private readonly CancellationTokenSource _cts = new();
    private readonly DispatcherTimer _toast = new() { Interval = TimeSpan.FromSeconds(3) };
    private readonly DispatcherTimer _tick = new() { Interval = TimeSpan.FromSeconds(1) };
    private readonly List<InputEvent> _queue = [];
    private InputEvent? _lastMove;
    private WriteableBitmap? _bitmap;
    private DirectClient? _direct;
    private CancellationTokenSource? _relay;
    private KeyboardHook? _hook;
    private bool _locked;
    private int _frames;
    private bool _full;
    private WindowState _beforeFull;

    public ViewerWindow(PcInfo pc, MainWindow main)
    {
        InitializeComponent();
        _pc = pc;
        _main = main;
        _locked = pc.Locked;
        Owner = null;
        Title = pc.Name + " — Олимп Класс";
        if (TeacherApp.Icon is not null) Icon = TeacherApp.Icon;
        ShowLock();
        _toast.Tick += (_, _) => { ToastBox.Visibility = Visibility.Collapsed; _toast.Stop(); };
        _tick.Tick += (_, _) => ShowPath();
        Loaded += (_, _) => _ = StartAsync();
        Closed += (_, _) => Stop();
        PreviewKeyDown += OnKeyDown;
        PreviewKeyUp += OnKeyUp;
        Activated += (_, _) => UpdateHook();
        Deactivated += (_, _) => UpdateHook();
        CompositionTarget.Rendering += FlushInput;
    }

    public int ComputerId => _pc.Id;
    private TeacherApi Api => TeacherApp.Api;
    private bool Controlling => Control.IsChecked == true && _bitmap is not null;

    // ---- connecting: direct first, the site meanwhile and instead ----

    private async Task StartAsync()
    {
        _tick.Start();
        var ct = _cts.Token;
        var connect = DirectClient.ConnectAsync(Api.Signal(_pc.Id, "live"), ct: ct, clipDirectory: ClipFolder());
        // Three seconds without a direct link: show the screen through the site until it opens.
        var first = await Task.WhenAny(connect, Task.Delay(3000, ct));
        if (first != connect) StartRelay();
        DirectClient? link;
        try { link = await connect; }
        catch (OperationCanceledException) { return; }
        if (ct.IsCancellationRequested) { link?.Dispose(); return; }
        if (link is null)
        {
            if (_relay is null) StartRelay();
            return;
        }
        UseDirect(link);
    }

    private void UseDirect(DirectClient link)
    {
        _direct = link;
        if (_relay is not null)
        {
            _relay.Cancel();
            _relay = null;
            _ = Quiet(() => Api.StopAsync(_pc.Id));
        }
        link.Hello += (w, h) => Dispatcher.BeginInvoke(() => EnsureBitmap(w, h));
        link.Clipboard += c => Dispatcher.BeginInvoke(() => FromPupil(c));
        link.ClipboardTooBig += size => Dispatcher.BeginInvoke(() => ShowToast($"Скопировано больше 500 МБ ({size >> 20} МБ): перетащите файлы", true));
        link.Frame += (w, h, tiles) => Draw(w, h, tiles);
        link.Closed += () => Dispatcher.BeginInvoke(() =>
        {
            if (_cts.IsCancellationRequested || !ReferenceEquals(_direct, link)) return;
            _direct = null;
            StartRelay();
        });
        link.StartLive(15);
        link.RequestKey();
        if (Control.IsChecked == true) link.SetClipboardSync(true);
        _ = AliveAsync(link);
        ShowPath();
    }

    private async Task AliveAsync(DirectClient link)
    {
        while (!_cts.IsCancellationRequested && link.Open)
        {
            await Quiet(() => Api.RtcAliveAsync(_pc.Id));
            try { await Task.Delay(TimeSpan.FromSeconds(15), _cts.Token); } catch (OperationCanceledException) { return; }
        }
    }

    private void StartRelay()
    {
        if (_relay is not null || _cts.IsCancellationRequested) return;
        _relay = CancellationTokenSource.CreateLinkedTokenSource(_cts.Token);
        _ = RelayLoopAsync(_relay.Token);
        ShowPath();
    }

    private async Task RelayLoopAsync(CancellationToken ct)
    {
        long seq = 0;
        while (!ct.IsCancellationRequested)
        {
            try
            {
                var f = await Api.FrameAsync(_pc.Id, seq, ct);
                seq = f.Seq < seq ? 0 : f.Seq;
                if (f.Tiles.Length > 0 && f.Width > 0)
                {
                    Draw(f.Width, f.Height, TileCodec.Decode(f.Tiles));
                    continue;
                }
                if (f.Width > 0) EnsureBitmap(f.Width, f.Height);
            }
            catch (OperationCanceledException) { return; }
            catch (TeacherUnauthorizedException) { TeacherApp.SignedOut(); return; }
            catch { await Delay(1000, ct); continue; }
            await Delay(150, ct);
        }
    }

    private static async Task Delay(int ms, CancellationToken ct)
    {
        try { await Task.Delay(ms, ct); } catch (OperationCanceledException) { }
    }

    private static async Task Quiet(Func<Task> call)
    {
        try { await call(); } catch { }
    }

    private void Stop()
    {
        CompositionTarget.Rendering -= FlushInput;
        _tick.Stop();
        _hook?.Dispose();
        _hook = null;
        _cts.Cancel();
        _direct?.Dispose();
        if (_relay is not null) _ = Quiet(() => Api.StopAsync(_pc.Id));
        // Files copied from the pupil stay only while the clipboard still points at them.
        if (GetClipboardSequenceNumber() != _ourClip || _ourClip == 0) TempFiles.Remove(ClipFolder());
    }

    // ---- drawing ----

    private void EnsureBitmap(int w, int h)
    {
        if (w <= 0 || h <= 0) return;
        if (_bitmap is not null && _bitmap.PixelWidth == w && _bitmap.PixelHeight == h) return;
        _bitmap = new WriteableBitmap(w, h, 96, 96, PixelFormats.Bgr32, null);
        Screen.Source = _bitmap;
        Wait.Visibility = Visibility.Collapsed;
        // A new size: everything again.
        _direct?.RequestKey();
    }

    /// <summary>JPEGs are decoded off the window's thread; the pixels go into the picture on it.</summary>
    private void Draw(int w, int h, List<TileRecord> tiles)
    {
        if (tiles.Count == 0) return;
        var decoded = new List<(TileRect Rect, byte[] Pixels, int Width, int Height)>(tiles.Count);
        foreach (var t in tiles)
        {
            var px = DecodeTile(t.Data, out int tw, out int th);
            if (px is not null) decoded.Add((t.Rect, px, tw, th));
        }
        Dispatcher.BeginInvoke(DispatcherPriority.Render, () =>
        {
            EnsureBitmap(w, h);
            if (_bitmap is null) return;
            _bitmap.Lock();
            try
            {
                foreach (var (r, px, tw, th) in decoded)
                {
                    int cw = Math.Min(tw, _bitmap.PixelWidth - r.X), ch = Math.Min(th, _bitmap.PixelHeight - r.Y);
                    if (cw <= 0 || ch <= 0) continue;
                    _bitmap.WritePixels(new Int32Rect(r.X, r.Y, cw, ch), px, tw * 4, 0);
                }
            }
            finally
            {
                _bitmap.Unlock();
            }
            _frames++;
        });
    }

    private static byte[]? DecodeTile(byte[] jpeg, out int w, out int h)
    {
        w = h = 0;
        try
        {
            var dec = new JpegBitmapDecoder(new MemoryStream(jpeg), BitmapCreateOptions.PreservePixelFormat, BitmapCacheOption.OnLoad);
            BitmapSource src = dec.Frames[0];
            if (src.Format != PixelFormats.Bgr32) src = new FormatConvertedBitmap(src, PixelFormats.Bgr32, null, 0);
            w = src.PixelWidth;
            h = src.PixelHeight;
            var px = new byte[w * h * 4];
            src.CopyPixels(px, w * 4, 0);
            return px;
        }
        catch
        {
            return null;
        }
    }

    private void ShowPath()
    {
        string path = _direct is { Open: true } ? "Напрямую" : _relay is not null ? "Через сайт" : "Подключение";
        PathText.Text = _bitmap is null ? path : $"{path} · {_frames} к/с";
        _frames = 0;
    }

    // ---- input ----

    private void Control_Changed(object sender, RoutedEventArgs e)
    {
        bool on = Control.IsChecked == true;
        if (on) Screen.Focus();
        UpdateHook();
        _direct?.SetClipboardSync(on);
    }

    private void UpdateHook()
    {
        bool want = Control.IsChecked == true && IsActive;
        if (want && _hook is null)
        {
            _hook = new KeyboardHook(OnHookKey);
        }
        else if (!want && _hook is not null)
        {
            _hook.Dispose();
            _hook = null;
        }
    }

    /// <summary>Win, Alt+Tab and the like never reach the window: the hook catches them for the pupil's computer.</summary>
    private bool OnHookKey(int vk, bool extended, bool down)
    {
        if (!Controlling) return false;
        string? code = KeyMap.CodeFor(vk, extended);
        if (code is null) return false;
        Queue(InputEvent.Key(code, down));
        return true;
    }

    private (int X, int Y)? Point(MouseEventArgs e)
    {
        if (_bitmap is null || Screen.ActualWidth <= 0 || Screen.ActualHeight <= 0) return null;
        var p = e.GetPosition(Screen);
        int x = (int)Math.Round(p.X * _bitmap.PixelWidth / Screen.ActualWidth);
        int y = (int)Math.Round(p.Y * _bitmap.PixelHeight / Screen.ActualHeight);
        return (Math.Clamp(x, 0, _bitmap.PixelWidth - 1), Math.Clamp(y, 0, _bitmap.PixelHeight - 1));
    }

    private static int ButtonOf(MouseButton b) => b switch
    {
        MouseButton.Left => 0,
        MouseButton.Middle => 1,
        MouseButton.Right => 2,
        MouseButton.XButton1 => 3,
        _ => 4,
    };

    private void Screen_MouseMove(object sender, MouseEventArgs e)
    {
        if (!Controlling || Point(e) is not { } p) return;
        lock (_queue) _lastMove = InputEvent.Move(p.X, p.Y);
    }

    private void Screen_MouseDown(object sender, MouseButtonEventArgs e)
    {
        if (!Controlling || Point(e) is not { } p) return;
        e.Handled = true;
        Screen.Focus();
        Screen.CaptureMouse();
        lock (_queue) _lastMove = null;
        Queue(InputEvent.Move(p.X, p.Y), InputEvent.Down(ButtonOf(e.ChangedButton)));
    }

    private void Screen_MouseUp(object sender, MouseButtonEventArgs e)
    {
        if (!Controlling) return;
        e.Handled = true;
        if (Mouse.LeftButton == MouseButtonState.Released && Mouse.RightButton == MouseButtonState.Released) Screen.ReleaseMouseCapture();
        if (Point(e) is { } p) Queue(InputEvent.Move(p.X, p.Y));
        Queue(InputEvent.Up(ButtonOf(e.ChangedButton)));
    }

    private void Screen_MouseWheel(object sender, MouseWheelEventArgs e)
    {
        if (!Controlling) return;
        e.Handled = true;
        Queue(InputEvent.Wheel(e.Delta));
    }

    private void OnKeyDown(object sender, KeyEventArgs e)
    {
        if (e.Key == Key.F8) { Control.IsChecked = Control.IsChecked != true; e.Handled = true; return; }
        if (!Controlling)
        {
            if (e.Key == Key.F11) { Full_Click(this, e); e.Handled = true; }
            return;
        }
        SendKey(e, true);
    }

    private void OnKeyUp(object sender, KeyEventArgs e)
    {
        if (e.Key == Key.F8 || !Controlling) return;
        SendKey(e, false);
    }

    private void SendKey(KeyEventArgs e, bool down)
    {
        var key = e.Key == Key.System ? e.SystemKey : e.Key == Key.ImeProcessed ? e.ImeProcessedKey : e.Key;
        int vk = KeyInterop.VirtualKeyFromKey(key);
        bool extended = key is Key.RightCtrl or Key.RightAlt or Key.Insert or Key.Delete or Key.Home or Key.End or Key.PageUp
            or Key.PageDown or Key.Left or Key.Right or Key.Up or Key.Down or Key.LWin or Key.RWin or Key.Apps or Key.Divide;
        string? code = KeyMap.CodeFor(vk, extended);
        e.Handled = true;
        if (code is not null) Queue(InputEvent.Key(code, down));
    }

    private void Queue(params InputEvent[] events)
    {
        lock (_queue)
        {
            if (_lastMove is not null) { _queue.Add(_lastMove); _lastMove = null; }
            _queue.AddRange(events);
        }
    }

    private DateTime _lastRelaySend;

    /// <summary>Once a screen refresh over the direct link; every 80 ms through the site.</summary>
    private void FlushInput(object? sender, EventArgs e)
    {
        bool direct = _direct is { Open: true };
        if (!direct && DateTime.UtcNow - _lastRelaySend < TimeSpan.FromMilliseconds(80)) return;
        List<InputEvent> batch;
        lock (_queue)
        {
            if (_lastMove is not null) { _queue.Add(_lastMove); _lastMove = null; }
            if (_queue.Count == 0) return;
            batch = [.. _queue];
            _queue.Clear();
        }
        if (direct)
        {
            _direct!.SendInput(batch);
        }
        else if (_relay is not null)
        {
            _lastRelaySend = DateTime.UtcNow;
            _ = Quiet(() => Api.InputAsync(_pc.Id, batch));
        }
    }

    private void Cad_Click(object sender, RoutedEventArgs e)
    {
        Queue(InputEvent.Cad());
        Screen.Focus();
    }

    // ---- files dropped on the screen, the clipboard both ways ----

    private string ClipFolder() => Path.Combine(TempFiles.Root, "clip", _pc.Id.ToString());

    private void Screen_DragOver(object sender, DragEventArgs e)
    {
        e.Effects = e.Data.GetDataPresent(DataFormats.FileDrop) && _bitmap is not null ? DragDropEffects.Copy : DragDropEffects.None;
        e.Handled = true;
    }

    /// <summary>Files and folders from the teacher's desktop or Explorer: straight into the folder under the cursor
    /// on the pupil's screen; through the site (folders packed into a zip) when there is no direct link.</summary>
    private async void Screen_Drop(object sender, DragEventArgs e)
    {
        if (e.Data.GetData(DataFormats.FileDrop) is not string[] paths || paths.Length == 0 || _bitmap is null) return;
        var p = e.GetPosition(Screen);
        int x = (int)Math.Clamp(p.X * _bitmap.PixelWidth / Math.Max(1, Screen.ActualWidth), 0, _bitmap.PixelWidth - 1);
        int y = (int)Math.Clamp(p.Y * _bitmap.PixelHeight / Math.Max(1, Screen.ActualHeight), 0, _bitmap.PixelHeight - 1);
        string what = paths.Length == 1 ? Path.GetFileName(paths[0].TrimEnd('\\')) : $"{paths.Length} шт.";
        try
        {
            if (_direct is { Open: true } link)
            {
                ShowProgress("Копирование: " + what, 0);
                var progress = new Progress<(long Done, long Total)>(v => ShowProgress("Копирование: " + what, v.Total == 0 ? 1 : (double)v.Done / v.Total));
                var (files, dir, error) = await link.DropAsync(x, y, paths, progress, _cts.Token);
                if (error is null) ShowToast($"Скопировано в «{dir}»: {files}");
                else ShowToast(error == "closed" ? "Связь прервалась" : "Не удалось скопировать", true);
                return;
            }
            ShowProgress("Отправка через сайт: " + what, 0);
            int sent = 0;
            foreach (string path in paths)
            {
                string file = path, temp = "";
                if (Directory.Exists(path))
                {
                    temp = Path.Combine(TempFiles.Root, Path.GetFileName(path.TrimEnd('\\')) + ".zip");
                    Directory.CreateDirectory(Path.GetDirectoryName(temp)!);
                    if (File.Exists(temp)) File.Delete(temp);
                    await Task.Run(() => ZipFile.CreateFromDirectory(path, temp, CompressionLevel.Optimal, includeBaseDirectory: true));
                    file = temp;
                }
                var info = new FileInfo(file);
                try
                {
                    if (!info.Exists) continue;
                    if (info.Length > 50L << 20) { ShowToast("Через сайт можно до 50 МБ: " + info.Name, true); continue; }
                    await using var fs = info.OpenRead();
                    sent += await Api.SendFileAsync([_pc.Id], fs, info.Name);
                }
                finally
                {
                    if (temp.Length > 0) try { File.Delete(temp); } catch { }
                }
            }
            if (sent > 0) ShowToast("Отправлено в «От учителя»: " + what);
        }
        catch (OperationCanceledException) { }
        catch (Exception ex) { ShowToast(ex is HttpRequestException ? "Нет связи с сайтом" : ex.Message, true); }
    }

    private const int WM_CLIPBOARDUPDATE = 0x031D;
    [DllImport("user32.dll")] private static extern bool AddClipboardFormatListener(IntPtr hwnd);
    [DllImport("user32.dll")] private static extern bool RemoveClipboardFormatListener(IntPtr hwnd);
    [DllImport("user32.dll")] private static extern uint GetClipboardSequenceNumber();
    private uint _ourClip;
    private DispatcherTimer? _clipDebounce;

    protected override void OnSourceInitialized(EventArgs e)
    {
        base.OnSourceInitialized(e);
        var hwnd = new WindowInteropHelper(this).Handle;
        AddClipboardFormatListener(hwnd);
        HwndSource.FromHwnd(hwnd)?.AddHook(ClipHook);
        Closed += (_, _) => RemoveClipboardFormatListener(hwnd);
    }

    private IntPtr ClipHook(IntPtr hwnd, int msg, IntPtr w, IntPtr l, ref bool handled)
    {
        if (msg == WM_CLIPBOARDUPDATE && GetClipboardSequenceNumber() != _ourClip)
        {
            _clipDebounce ??= new DispatcherTimer(TimeSpan.FromMilliseconds(300), DispatcherPriority.Normal, (_, _) => { _clipDebounce!.Stop(); _ = ToPupilAsync(); }, Dispatcher);
            _clipDebounce.Stop();
            _clipDebounce.Start();
        }
        return IntPtr.Zero;
    }

    /// <summary>What the teacher copies while controlling goes into the pupil's clipboard: text, a picture, files.</summary>
    private async Task ToPupilAsync()
    {
        if (Control.IsChecked != true || GetClipboardSequenceNumber() == _ourClip) return;
        ClipContent? c = null;
        try
        {
            if (Clipboard.ContainsFileDropList()) c = new ClipContent(Files: Clipboard.GetFileDropList().Cast<string>().ToList());
            else if (Clipboard.ContainsImage() && Clipboard.GetImage() is { } img)
            {
                var enc = new PngBitmapEncoder();
                enc.Frames.Add(BitmapFrame.Create(img));
                using var ms = new MemoryStream();
                enc.Save(ms);
                c = new ClipContent(Png: ms.ToArray());
            }
            else if (Clipboard.ContainsText()) c = new ClipContent(Text: Clipboard.GetText());
        }
        catch (COMException) { return; }
        if (c is null || c.Empty) return;
        if (_direct is { Open: true } link)
        {
            if (c.Files is { Count: > 0 }) ShowProgress("Копирование в буфер ученика", 0);
            string? error = await link.SendClipboardAsync(c, _cts.Token);
            if (error == "big") ShowToast("Больше 500 МБ: перетащите файлы на экран", true);
            else if (c.Files is { Count: > 0 }) ShowToast(error is null ? "В буфере ученика" : "Не удалось скопировать", error is not null);
        }
        else if (c.Text is not null)
        {
            // Through the site only text.
            await Quiet(() => Api.ActionAsync("clipboard", [_pc.Id], text: c.Text));
        }
    }

    /// <summary>What the pupil copied, into the teacher's clipboard (Ctrl+V on the teacher's computer).</summary>
    private void FromPupil(ClipContent c)
    {
        try
        {
            var data = new DataObject();
            if (c.Files is { Count: > 0 })
            {
                var list = new StringCollection();
                list.AddRange([.. c.Files]);
                data.SetFileDropList(list);
            }
            else if (c.Png is { Length: > 0 })
            {
                var image = ThumbHub.Decode(c.Png);
                if (image is null) return;
                data.SetImage(image);
            }
            else if (c.Text is not null)
            {
                data.SetText(c.Text, TextDataFormat.UnicodeText);
            }
            else return;
            Clipboard.SetDataObject(data, true);
            _ourClip = GetClipboardSequenceNumber();
            if (c.Files is { Count: > 0 }) ShowToast($"Скопировано с компьютера: {c.Files.Count}, вставьте Ctrl+V");
        }
        catch (COMException) { }
    }

    private void ShowProgress(string text, double value)
    {
        ToastText.Text = text;
        ToastBox.Background = Ui.Brush("Ink");
        Progress.Visibility = Visibility.Visible;
        Progress.Value = value;
        ToastBox.Visibility = Visibility.Visible;
        _toast.Stop();
    }

    // ---- toolbar ----

    private void ShowLock() => LockButton.Content = _locked ? "Разблокировать" : "Заблокировать";

    private async void Lock_Click(object sender, RoutedEventArgs e)
    {
        try
        {
            await Api.ActionAsync(_locked ? "unlock" : "lock", [_pc.Id]);
            _locked = !_locked;
            ShowLock();
            _ = _main.RefreshAsync();
        }
        catch (Exception ex) { ShowToast(ex is HttpRequestException ? "Нет связи с сайтом" : ex.Message, true); }
    }

    private async void File_Click(object sender, RoutedEventArgs e)
    {
        var dlg = new Microsoft.Win32.OpenFileDialog();
        if (dlg.ShowDialog(this) != true) return;
        var info = new FileInfo(dlg.FileName);
        ShowToast("Отправка: " + info.Name);
        try
        {
            if (_direct is { Open: true } link)
            {
                await using var fs = info.OpenRead();
                string? error = await link.SendFileAsync(fs, info.Name, info.Length);
                if (error is null) { ShowToast("Отправлено: " + info.Name); return; }
            }
            if (info.Length > 50L << 20) { ShowToast("Через сайт можно до 50 МБ", true); return; }
            await using (var fs = info.OpenRead()) await Api.SendFileAsync([_pc.Id], fs, info.Name);
            ShowToast("Отправлено: " + info.Name);
        }
        catch (Exception ex) { ShowToast(ex is HttpRequestException ? "Нет связи с сайтом" : ex.Message, true); }
    }

    private async void Clipboard_Click(object sender, RoutedEventArgs e)
    {
        string current = "";
        try { if (Clipboard.ContainsText()) current = Clipboard.GetText(); } catch { }
        var (text, _) = Ask.Text(this, "Текст в буфер", "Текст", current, multiline: true);
        if (text is null) return;
        try
        {
            await Api.ActionAsync("clipboard", [_pc.Id], text: text);
            ShowToast("Текст в буфере");
        }
        catch (Exception ex) { ShowToast(ex.Message, true); }
    }

    private void Snapshot_Click(object sender, RoutedEventArgs e)
    {
        if (_bitmap is null) return;
        var dlg = new Microsoft.Win32.SaveFileDialog
        {
            FileName = $"{FileNames.Sanitize(_pc.Name)} {DateTime.Now:yyyy-MM-dd HH-mm}.png",
            Filter = "PNG|*.png",
            InitialDirectory = Environment.GetFolderPath(Environment.SpecialFolder.MyPictures),
        };
        if (dlg.ShowDialog(this) != true) return;
        var enc = new PngBitmapEncoder();
        enc.Frames.Add(BitmapFrame.Create(_bitmap.Clone()));
        using var fs = File.Create(dlg.FileName);
        enc.Save(fs);
        ShowToast("Сохранено");
    }

    private void Actual_Changed(object sender, RoutedEventArgs e)
    {
        bool actual = Actual.IsChecked == true;
        Screen.Stretch = actual ? Stretch.None : Stretch.Uniform;
        Scroll.HorizontalScrollBarVisibility = actual ? ScrollBarVisibility.Auto : ScrollBarVisibility.Disabled;
        Scroll.VerticalScrollBarVisibility = actual ? ScrollBarVisibility.Auto : ScrollBarVisibility.Disabled;
    }

    private void Full_Click(object sender, RoutedEventArgs e)
    {
        _full = !_full;
        if (_full)
        {
            _beforeFull = WindowState;
            WindowStyle = WindowStyle.None;
            WindowState = WindowState.Normal;
            WindowState = WindowState.Maximized;
        }
        else
        {
            WindowStyle = WindowStyle.SingleBorderWindow;
            WindowState = _beforeFull;
        }
    }

    public void ShowToast(string text, bool error = false)
    {
        Progress.Visibility = Visibility.Collapsed;
        ToastText.Text = text;
        ToastBox.Background = error ? Ui.Brush("Danger") : Ui.Brush("Ink");
        ToastBox.Visibility = Visibility.Visible;
        _toast.Stop();
        _toast.Start();
    }
}
