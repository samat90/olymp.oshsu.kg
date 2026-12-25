using System.Diagnostics;
using FlaUI.Core;
using FlaUI.Core.AutomationElements;
using FlaUI.Core.Capturing;
using FlaUI.Core.Definitions;
using FlaUI.Core.Input;
using FlaUI.Core.Tools;
using FlaUI.Core.WindowsAPI;
using FlaUI.UIA3;

namespace OlympKlass.UiTests;

/// <summary>
/// The real exe in teacher mode against <see cref="FakeSite"/>: signing in, the groups and tiles, the menus, renaming
/// in place, deleting with the program's own window, and the screen of a computer directly and through the site.
/// Screenshots go to $OLYMPKLASS_SCREENS for a look at the result. Runs only where OLYMPKLASS_EXE is set (Windows CI).
/// </summary>
public sealed class TeacherWindowTests : IDisposable
{
    private static readonly TimeSpan Wait = TimeSpan.FromSeconds(20);
    private readonly string? _exe = Environment.GetEnvironmentVariable("OLYMPKLASS_EXE");
    private readonly string _screens = Environment.GetEnvironmentVariable("OLYMPKLASS_SCREENS") ?? Path.Combine(Path.GetTempPath(), "olymp-screens");
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "olymp-teacher-" + Guid.NewGuid().ToString("N"));
    private readonly FakeSite _site = new();
    private readonly UIA3Automation _automation = new();
    private Application? _app;

    private Application Launch(bool signedIn)
    {
        var psi = new ProcessStartInfo(_exe!, "--teacher") { UseShellExecute = false };
        psi.Environment["OLYMPKLASS_SERVER"] = _site.Url;
        psi.Environment["OLYMPKLASS_TEACHER_DIR"] = _dir;
        psi.Environment["OLYMPKLASS_NO_BROWSER"] = "1";
        if (signedIn) psi.Environment["OLYMPKLASS_TEACHER_TOKEN"] = "test-token";
        _app = Application.Launch(psi);
        return _app;
    }

    private Window Window(string titleStart)
    {
        var w = Retry.WhileNull(() => _app!.GetAllTopLevelWindows(_automation).FirstOrDefault(x => x.Title.StartsWith(titleStart)), Wait).Result;
        Assert.NotNull(w);
        w!.SetForeground();
        return w;
    }

    private static AutomationElement Find(AutomationElement root, string name, ControlType? type = null)
    {
        var e = Retry.WhileNull(() => root.FindFirstDescendant(cf =>
        {
            var c = cf.ByName(name);
            return type is null ? c : c.And(cf.ByControlType(type.Value));
        }), Wait).Result;
        Assert.True(e is not null, "not found: " + name);
        return e!;
    }

    private static void Until(Func<bool> condition, string what)
    {
        Assert.True(Retry.WhileFalse(condition, Wait).Result, what);
    }

    private void Shot(AutomationElement e, string name)
    {
        Directory.CreateDirectory(_screens);
        Thread.Sleep(400);
        using var image = Capture.Element(e);
        image.ToFile(Path.Combine(_screens, name + ".png"));
        // A small copy the CI log can carry (see ci.yml).
        var b = image.Bitmap;
        using var small = new System.Drawing.Bitmap(b, Math.Max(1, b.Width * 6 / 10), Math.Max(1, b.Height * 6 / 10));
        small.Save(Path.Combine(_screens, name + ".jpg"), System.Drawing.Imaging.ImageFormat.Jpeg);
    }

    private bool Ready => _exe is not null && File.Exists(_exe);

    [Fact]
    public void Signing_in_through_the_site_opens_the_main_window()
    {
        if (!Ready) return;
        Launch(signedIn: false);
        var login = Window("Олимп Класс");
        Shot(login, "1-login");
        Find(login, "Войти через сайт", ControlType.Button).AsButton().Invoke();
        Find(login, "TEST-CODE");
        Shot(login, "2-login-code");
        var main = Window("Олимп Класс — Учитель Тест");
        Assert.NotNull(main);
        Assert.True(File.Exists(Path.Combine(_dir, "teacher.key")));
    }

    [Fact]
    public void Groups_tiles_menus_rename_and_delete()
    {
        if (!Ready) return;
        Launch(signedIn: true);
        var main = Window("Олимп Класс — Учитель Тест");
        main.Patterns.Window.Pattern.SetWindowVisualState(WindowVisualState.Maximized);
        foreach (var room in new[] { "Все", "Без группы", "9А", "Информатика 8", "Кабинет 204" }) Find(main, room, ControlType.ListItem);
        var tiles = Find(main, "ПК-1", ControlType.ListItem).Parent;
        Until(() => tiles.FindAllChildren().Length == 3, "three tiles");
        Assert.Equal(["ПК-1", "ПК-2", "ПК-10"], tiles.FindAllChildren().Select(c => c.Name));
        Thread.Sleep(1500);
        Shot(main, "3-main");

        // Live search.
        var search = Find(main, "Поиск", ControlType.Edit).AsTextBox();
        search.Text = "10";
        Until(() => tiles.FindAllChildren().Length == 1, "search leaves one");
        search.Text = "";
        Until(() => tiles.FindAllChildren().Length == 3, "search cleared");

        // The menu of the right button.
        var pc1 = Find(main, "ПК-1", ControlType.ListItem);
        pc1.RightClick();
        var menu = Retry.WhileNull(() => _automation.GetDesktop().FindFirstDescendant(cf => cf.ByControlType(ControlType.Menu)), Wait).Result;
        Assert.NotNull(menu);
        foreach (var item in new[] { "Открыть", "Заблокировать", "Сообщение…", "Отправить файл…", "Текст в буфер…", "Переименовать", "Переместить в группу", "Удалить" })
            Find(menu!, item, ControlType.MenuItem);
        Shot(main, "4-menu");
        Keyboard.Press(VirtualKeyShort.ESCAPE);

        // The shared computer has no rename, move or delete.
        var pc10 = Find(main, "ПК-10", ControlType.ListItem);
        pc10.RightClick();
        var menu2 = Retry.WhileNull(() => _automation.GetDesktop().FindFirstDescendant(cf => cf.ByControlType(ControlType.Menu)), Wait).Result!;
        Find(menu2, "Сообщение…", ControlType.MenuItem);
        Assert.Null(menu2.FindFirstDescendant(cf => cf.ByName("Удалить")));
        Keyboard.Press(VirtualKeyShort.ESCAPE);

        // Rename in place: F2, type, Enter.
        pc1.Click();
        Keyboard.Press(VirtualKeyShort.F2);
        var editor = Find(main, "Имя компьютера", ControlType.Edit).AsTextBox();
        Shot(main, "5-rename");
        Keyboard.TypeSimultaneously(VirtualKeyShort.CONTROL, VirtualKeyShort.KEY_A);
        Keyboard.Type("ПК-01");
        Keyboard.Press(VirtualKeyShort.ENTER);
        Until(() => _site.Actions.Any(a => a.Contains("\"rename\"") && a.Contains("ПК-01")), "rename sent");
        Find(main, "ПК-01", ControlType.ListItem);

        // Delete asks in the program's own window.
        Find(main, "ПК-2", ControlType.ListItem).Click();
        Keyboard.Press(VirtualKeyShort.DELETE);
        var confirm = Retry.WhileNull(() => _app!.GetAllTopLevelWindows(_automation).FirstOrDefault(w => w.FindFirstDescendant(cf => cf.ByName("Удалить «ПК-2»?")) is not null), Wait).Result;
        Assert.NotNull(confirm);
        Shot(confirm!, "6-confirm");
        Find(confirm!, "Удалить", ControlType.Button).AsButton().Invoke();
        Until(() => _site.Actions.Any(a => a.Contains("\"delete\"")), "delete sent");
        Until(() => tiles.FindAllChildren().Length == 2, "two tiles left");

        // A new group starts as a field in the list.
        var rooms = Find(main, "Все", ControlType.ListItem).Parent;
        rooms.RightClick();
        var menu3 = Retry.WhileNull(() => _automation.GetDesktop().FindFirstDescendant(cf => cf.ByControlType(ControlType.Menu)), Wait).Result!;
        Find(menu3, "Новая группа", ControlType.MenuItem).AsMenuItem().Invoke();
        var groupName = Find(main, "Название группы", ControlType.Edit);
        Shot(main, "6-new-group");
        Until(() => groupName.Properties.HasKeyboardFocus.ValueOrDefault, "new-group field has the focus");
        Keyboard.Type("10Б");
        Keyboard.Press(VirtualKeyShort.ENTER);
        Until(() => _site.Actions.Any(a => a.StartsWith("group ") && a.Contains("name=10")), "group created");
    }

    [Fact]
    public void Screen_goes_directly_and_takes_the_mouse()
    {
        if (!Ready) return;
        Launch(signedIn: true);
        var main = Window("Олимп Класс — Учитель Тест");
        Find(main, "ПК-1", ControlType.ListItem).DoubleClick();
        var viewer = Window("ПК-1 — Олимп Класс");
        Until(() => viewer.FindFirstDescendant(cf => cf.ByName("Напрямую · ", PropertyConditionFlags.MatchSubstring)) is not null, "direct path");
        Thread.Sleep(1500);
        Shot(viewer, "7-viewer-direct");
        Find(viewer, "Управлять").Click();
        var screen = Find(viewer, "Экран", ControlType.Image);
        screen.Click();
        Until(() => _site.Input.Any(e => e.Type == Core.Protocol.InputEventType.Down), "mouse reached the pupil's side");
        Keyboard.Type("a");
        Until(() => _site.Input.Any(e => e.Type == Core.Protocol.InputEventType.Key && e.Code == "KeyA"), "key reached the pupil's side");

        // The clipboard both ways while controlling.
        _site.Copy(new Core.Direct.ClipContent(Text: "с компьютера ученика"));
        Until(() => Sta(() => System.Windows.Clipboard.ContainsText() ? System.Windows.Clipboard.GetText() : "") == "с компьютера ученика", "pupil's copy reached the teacher");
        Sta(() => { System.Windows.Clipboard.SetText("от учителя"); return ""; });
        Until(() => _site.Clips.Any(c => c.Text == "от учителя"), "teacher's copy reached the pupil");

        // A folder dragged from the teacher's desktop onto the screen.
        string src = Path.Combine(_dir, "drag", "Задание");
        Directory.CreateDirectory(Path.Combine(src, "Картинки"));
        File.WriteAllText(Path.Combine(src, "readme.txt"), "условие");
        File.WriteAllBytes(Path.Combine(src, "Картинки", "a.png"), new byte[300_000]);
        try { Directory.Delete(_site.Explorer, true); } catch { }
        DragFiles([src], screen);
        Until(() => File.Exists(Path.Combine(_site.Explorer, "Задание", "Картинки", "a.png"))
            && new FileInfo(Path.Combine(_site.Explorer, "Задание", "Картинки", "a.png")).Length == 300_000, "dropped folder copied");
        Assert.Equal("условие", File.ReadAllText(Path.Combine(_site.Explorer, "Задание", "readme.txt")));
        Until(() => viewer.FindFirstDescendant(cf => cf.ByName("Скопировано в", PropertyConditionFlags.MatchSubstring)) is not null, "copy toast");
        Shot(viewer, "9-viewer-dropped");
        viewer.Close();
    }

    private static T Sta<T>(Func<T> f)
    {
        T result = default!;
        Exception? error = null;
        var t = new Thread(() => { try { result = f(); } catch (Exception e) { error = e; } });
        t.SetApartmentState(ApartmentState.STA);
        t.Start();
        t.Join();
        if (error is System.Runtime.InteropServices.COMException) return default!;
        if (error is not null) throw error;
        return result;
    }

    /// <summary>A real OLE drag, as from Explorer: a small window of this process starts it, the mouse carries it.</summary>
    private void DragFiles(string[] paths, AutomationElement target)
    {
        var ready = new ManualResetEventSlim();
        System.Windows.Point at = default;
        System.Windows.Window? source = null;
        var t = new Thread(() =>
        {
            source = new System.Windows.Window
            {
                Title = "drag-source", Width = 120, Height = 120, Left = 20, Top = 20, Topmost = true,
                WindowStyle = System.Windows.WindowStyle.ToolWindow, ShowActivated = true,
            };
            source.PreviewMouseLeftButtonDown += (_, _) =>
            {
                var data = new System.Windows.DataObject(System.Windows.DataFormats.FileDrop, paths);
                System.Windows.DragDrop.DoDragDrop(source, data, System.Windows.DragDropEffects.Copy);
            };
            source.Loaded += (_, _) => { at = source.PointToScreen(new System.Windows.Point(60, 60)); ready.Set(); };
            source.Show();
            System.Windows.Threading.Dispatcher.Run();
        });
        t.SetApartmentState(ApartmentState.STA);
        t.IsBackground = true;
        t.Start();
        Assert.True(ready.Wait(Wait));
        var dest = target.BoundingRectangle.Center();
        Mouse.MoveTo((int)at.X, (int)at.Y);
        Mouse.Down(MouseButton.Left);
        Thread.Sleep(300);
        for (int i = 1; i <= 20; i++)
        {
            Mouse.MoveTo((int)(at.X + (dest.X - at.X) * i / 20.0), (int)(at.Y + (dest.Y - at.Y) * i / 20.0));
            Thread.Sleep(40);
        }
        Thread.Sleep(400);
        Mouse.Up(MouseButton.Left);
        Thread.Sleep(500);
        source?.Dispatcher.InvokeShutdown();
    }

    [Fact]
    public void Screen_through_the_site_when_there_is_no_direct_path()
    {
        if (!Ready) return;
        Launch(signedIn: true);
        var main = Window("Олимп Класс — Учитель Тест");
        Find(main, "ПК-2", ControlType.ListItem).DoubleClick();
        var viewer = Window("ПК-2 — Олимп Класс");
        Until(() => viewer.FindFirstDescendant(cf => cf.ByName("Через сайт · ", PropertyConditionFlags.MatchSubstring)) is not null, "site path");
        Thread.Sleep(1500);
        Shot(viewer, "8-viewer-site");
        Find(viewer, "Управлять").Click();
        Find(viewer, "Экран", ControlType.Image).Click();
        Until(() => _site.RelayInput.Any(b => b.Contains("\"down\"")), "mouse through the site");
        viewer.Close();
    }

    public void Dispose()
    {
        try { _app?.Close(); } catch { }
        try { if (_app is { HasExited: false }) _app.Kill(); } catch { }
        _app?.Dispose();
        _automation.Dispose();
        _site.Dispose();
        try { Directory.Delete(_dir, true); } catch { }
    }
}
