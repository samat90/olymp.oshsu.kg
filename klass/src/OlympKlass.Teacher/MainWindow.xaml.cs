using OlympKlass.Core.Util;
using System.Collections.ObjectModel;
using System.Globalization;
using System.IO;
using System.Net.Http;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Data;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Threading;
using OlympKlass.Core.Teacher;

namespace OlympKlass.Teacher;

public sealed class InverseVisibility : IValueConverter
{
    public object Convert(object value, Type t, object p, CultureInfo c) => value is true ? Visibility.Collapsed : Visibility.Visible;
    public object ConvertBack(object value, Type t, object p, CultureInfo c) => throw new NotSupportedException();
}

/// <summary>Groups on the left, the computers of the open group as tiles, menus of the right button.</summary>
public partial class MainWindow : Window, IToastHost
{
    private const string DragFormat = "OlympKlass.Computers";
    private readonly ObservableCollection<RoomItem> _rooms = [];
    private readonly ObservableCollection<PcTile> _tiles = [];
    private readonly Dictionary<int, PcTile> _byId = [];
    private readonly DispatcherTimer _refresh = new() { Interval = TimeSpan.FromSeconds(2) };
    private readonly DispatcherTimer _watch = new() { Interval = TimeSpan.FromSeconds(10) };
    private readonly DispatcherTimer _toast = new() { Interval = TimeSpan.FromSeconds(3) };
    private readonly ThumbHub _thumbs;
    private readonly string _roomFile = Path.Combine(TeacherApp.Host.DataDir, "room");
    private TeacherState? _state;
    private string _room = "all";
    private bool _loading;
    private bool _detached;
    private int _failures;
    private Point? _press;
    private PcTile? _pressTile;
    private bool _banding;

    internal TeacherApi Api => TeacherApp.Api;

    public MainWindow()
    {
        InitializeComponent();
        if (TeacherApp.Icon is not null) { Icon = TeacherApp.Icon; Logo.Source = TeacherApp.Icon; }
        Rooms.ItemsSource = _rooms;
        Tiles.ItemsSource = _tiles;
        _thumbs = new ThumbHub(Api, Dispatcher);
        try { if (File.Exists(_roomFile)) _room = File.ReadAllText(_roomFile).Trim(); } catch { }
        _refresh.Tick += async (_, _) => await RefreshAsync();
        _watch.Tick += async (_, _) => await WatchAsync();
        _toast.Tick += (_, _) => { ToastBox.Visibility = Visibility.Collapsed; _toast.Stop(); };
        Loaded += async (_, _) => await StartAsync();
        Closed += (_, _) => Detach();
        StateChanged += (_, _) => { if (WindowState == WindowState.Minimized) Pause(); else Resume(); };
        AddCommands();
    }

    internal void Detach()
    {
        if (_detached) return;
        _detached = true;
        _refresh.Stop();
        _watch.Stop();
        _thumbs.Dispose();
        Unwatch(_room, wait: true);
    }

    private bool _paused;

    /// <summary>Minimized: nothing on screen to keep fresh, so the computers sleep until the window comes back.</summary>
    private void Pause()
    {
        if (_paused || _detached) return;
        _paused = true;
        _refresh.Stop();
        _watch.Stop();
        _thumbs.Show([]);
        Unwatch(_room);
    }

    private async void Resume()
    {
        if (!_paused || _detached) return;
        _paused = false;
        await WatchAsync();
        await RefreshAsync();
        _refresh.Start();
        _watch.Start();
    }

    private void Unwatch(string room, bool wait = false)
    {
        var task = Task.Run(async () =>
        {
            try { await Api.UnwatchAsync(room); }
            catch { }
        });
        if (wait) task.Wait(TimeSpan.FromSeconds(2));
    }

    private async Task StartAsync()
    {
        try
        {
            var me = await Api.MeAsync();
            Teacher.Text = me.Name;
            Title = "Олимп Класс — " + me.Name;
        }
        catch (TeacherUnauthorizedException)
        {
            TeacherApp.SignedOut();
            return;
        }
        catch { }
        await WatchAsync();
        await RefreshAsync();
        _refresh.Start();
        _watch.Start();
        Tiles.Focus();
        _ = UpdateSelfAsync();
    }

    private async Task UpdateSelfAsync()
    {
        if (TeacherApp.Host.UpdateSelf is null) return;
        try
        {
            if (await TeacherApp.Host.UpdateSelf(CancellationToken.None)) RestartButton.Visibility = Visibility.Visible;
        }
        catch { }
    }

    private async Task WatchAsync()
    {
        try { await Api.WatchAsync(_room); }
        catch (TeacherUnauthorizedException) { TeacherApp.SignedOut(); }
        catch { }
    }

    // ---- loading ----

    internal async Task RefreshAsync()
    {
        if (_loading || _detached) return;
        // Do not redraw under a field the teacher is typing in.
        if (_tiles.Any(t => t.Editing) || _rooms.Any(r => r.Editing)) return;
        _loading = true;
        try
        {
            var state = await Api.StateAsync(_room);
            _failures = 0;
            _state = state;
            if (state.Room != _room)
            {
                _room = state.Room;
                SaveRoom();
            }
            ApplyRooms(state);
            ApplyTiles();
        }
        catch (TeacherUnauthorizedException)
        {
            TeacherApp.SignedOut();
        }
        catch (Exception e) when (e is HttpRequestException or TaskCanceledException)
        {
            if (++_failures == 2) Summary.Text = "Нет связи с сайтом";
        }
        catch (TeacherApiException e)
        {
            Summary.Text = e.Message;
        }
        finally
        {
            _loading = false;
        }
    }

    private void ApplyRooms(TeacherState state)
    {
        var wanted = new List<(string Key, string Name, string Count, GroupInfo? Group)>
        {
            ("all", "Все", PcList.Count(state.Online, state.Total), null),
            ("none", "Без группы", PcList.Count(state.None.Online, state.None.Total), null),
        };
        wanted.AddRange(state.Groups.Select(g => (g.Id.ToString(), g.Name, PcList.Count(g.Online, g.Total), (GroupInfo?)g)));
        // Keep the items (and the selection) that are still there.
        for (int i = _rooms.Count - 1; i >= 0; i--)
            if (!wanted.Any(w => w.Key == _rooms[i].Key)) _rooms.RemoveAt(i);
        for (int i = 0; i < wanted.Count; i++)
        {
            var w = wanted[i];
            var item = _rooms.FirstOrDefault(r => r.Key == w.Key);
            if (item is null)
            {
                item = new RoomItem(w.Key);
                _rooms.Insert(Math.Min(i, _rooms.Count), item);
            }
            else if (_rooms.IndexOf(item) != i)
            {
                _rooms.Move(_rooms.IndexOf(item), i);
            }
            item.Name = w.Name;
            item.Count = w.Count;
            if (w.Group is not null)
            {
                item.Shared = w.Group.Shared;
                item.Owner = w.Group.Owner;
                item.Share = w.Group.Share;
            }
        }
        var selected = _rooms.FirstOrDefault(r => r.Key == _room);
        if (selected is not null && !ReferenceEquals(Rooms.SelectedItem, selected))
        {
            _quietRoom = true;
            Rooms.SelectedItem = selected;
            _quietRoom = false;
        }
    }

    private bool _quietRoom;

    private void ApplyTiles()
    {
        if (_state is null) return;
        var view = PcList.View(_state.Computers, Search.Text);
        var ids = view.Select(p => p.Id).ToHashSet();
        foreach (var gone in _byId.Keys.Where(id => !_state.Computers.Any(c => c.Id == id)).ToList()) _byId.Remove(gone);
        for (int i = _tiles.Count - 1; i >= 0; i--)
            if (!ids.Contains(_tiles[i].Id)) _tiles.RemoveAt(i);
        for (int i = 0; i < view.Count; i++)
        {
            var pc = view[i];
            if (!_byId.TryGetValue(pc.Id, out var tile))
            {
                tile = new PcTile(pc);
                _byId[pc.Id] = tile;
            }
            else
            {
                tile.Info = pc;
            }
            int at = _tiles.IndexOf(tile);
            if (at < 0) _tiles.Insert(i, tile);
            else if (at != i) _tiles.Move(at, i);
        }
        int online = view.Count(p => p.Online);
        Summary.Text = view.Count == 0 ? "" : $"В сети {online} из {view.Count}";
        Empty.Visibility = view.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
        Empty.Text = string.IsNullOrWhiteSpace(Search.Text) ? "Компьютеров нет" : "Ничего не найдено";
        _thumbs.Show(_tiles.ToList());
    }

    private void SaveRoom()
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(_roomFile)!);
            File.WriteAllText(_roomFile, _room);
        }
        catch { }
    }

    private async void OpenRoom(string key)
    {
        if (key == _room) return;
        Unwatch(_room);
        _room = key;
        SaveRoom();
        _tiles.Clear();
        _thumbs.Show([]);
        await WatchAsync();
        await RefreshAsync();
    }

    private void Search_TextChanged(object sender, TextChangedEventArgs e) => ApplyTiles();

    // ---- selection helpers ----

    private List<PcTile> Selection() => Tiles.SelectedItems.Cast<PcTile>().ToList();

    private static T? Up<T>(DependencyObject? d) where T : DependencyObject
    {
        while (d is not null and not T) d = d is Visual or System.Windows.Media.Media3D.Visual3D ? VisualTreeHelper.GetParent(d) : LogicalTreeHelper.GetParent(d);
        return d as T;
    }

    private PcTile? TileAt(object source) => (Up<ListBoxItem>(source as DependencyObject)?.DataContext) as PcTile;

    // ---- menus ----

    /// <summary>The action runs once the menu has closed and given the focus back, so a field it opens keeps the focus.</summary>
    private MenuItem Item(string text, Action action, string? key = null, bool enabled = true)
    {
        var m = new MenuItem { Header = text, InputGestureText = key ?? "", IsEnabled = enabled };
        m.Click += (_, _) => Dispatcher.BeginInvoke(DispatcherPriority.ApplicationIdle, action);
        return m;
    }

    private void Tiles_RightDown(object sender, MouseButtonEventArgs e)
    {
        var tile = TileAt(e.OriginalSource);
        if (tile is not null && !Tiles.SelectedItems.Contains(tile))
        {
            Tiles.SelectedItems.Clear();
            Tiles.SelectedItems.Add(tile);
        }
        e.Handled = true;
        var menu = tile is null ? SpaceMenu() : ComputerMenu(Selection());
        menu.PlacementTarget = Tiles;
        menu.IsOpen = true;
    }

    private ContextMenu ComputerMenu(List<PcTile> sel)
    {
        var menu = new ContextMenu();
        bool one = sel.Count == 1;
        bool mine = sel.All(t => t.Mine);
        if (one) menu.Items.Add(Item("Открыть", () => Open(sel[0]), "Enter", sel[0].Online));
        bool anyLocked = sel.Any(t => t.Locked), anyFree = sel.Any(t => !t.Locked);
        if (anyFree) menu.Items.Add(Item("Заблокировать", () => _ = Act("lock", sel), "Ctrl+L"));
        if (anyLocked) menu.Items.Add(Item("Разблокировать", () => _ = Act("unlock", sel), "Ctrl+Shift+L"));
        menu.Items.Add(new Separator());
        var on = sel.Where(t => t.Online).ToList();
        var off = sel.Where(t => !t.Online).ToList();
        if (on.Count > 0)
        {
            menu.Items.Add(Item(Counted("Перезагрузить", on.Count, sel.Count), () => _ = PowerAsync("restart", on)));
            menu.Items.Add(Item(Counted("Выключить", on.Count, sel.Count), () => _ = PowerAsync("shutdown", on)));
        }
        if (off.Count > 0) menu.Items.Add(Item(Counted("Включить", off.Count, sel.Count), () => _ = WakeAsync(off)));
        menu.Items.Add(new Separator());
        menu.Items.Add(Item("Сообщение…", () => _ = Message(sel), "Ctrl+M"));
        menu.Items.Add(Item("Отправить файл…", () => _ = PickFile(sel)));
        menu.Items.Add(Item("Текст в буфер…", () => _ = ClipboardText(sel)));
        if (mine)
        {
            menu.Items.Add(new Separator());
            if (one) menu.Items.Add(Item("Переименовать", () => StartRename(sel[0]), "F2"));
            var move = new MenuItem { Header = "Переместить в группу" };
            move.Items.Add(Item("Без группы", () => _ = Move(sel, "none")));
            foreach (var r in _rooms.Where(r => r.Own)) move.Items.Add(Item(r.Name, () => _ = Move(sel, r.Key)));
            menu.Items.Add(move);
            menu.Items.Add(Item("Удалить", () => _ = Delete(sel), "Delete"));
        }
        return menu;
    }

    private ContextMenu SpaceMenu()
    {
        var menu = new ContextMenu();
        var on = _tiles.Where(t => t.Online).ToList();
        var off = _tiles.Where(t => !t.Online).ToList();
        if (on.Count > 0)
        {
            menu.Items.Add(Item("Перезагрузить всех", () => _ = PowerAsync("restart", on)));
            menu.Items.Add(Item("Выключить всех", () => _ = PowerAsync("shutdown", on)));
        }
        if (off.Count > 0) menu.Items.Add(Item("Включить всех", () => _ = WakeAsync(off)));
        if (_tiles.Count > 0) menu.Items.Add(new Separator());
        menu.Items.Add(Item("Новая группа", NewRoom));
        menu.Items.Add(Item("Выделить всё", () => Tiles.SelectAll(), "Ctrl+A", _tiles.Count > 0));
        return menu;
    }

    private void Rooms_RightDown(object sender, MouseButtonEventArgs e)
    {
        e.Handled = true;
        var room = (Up<ListBoxItem>(e.OriginalSource as DependencyObject)?.DataContext) as RoomItem;
        var menu = new ContextMenu();
        if (room is null)
        {
            menu.Items.Add(Item("Новая группа", NewRoom));
        }
        else
        {
            menu.Items.Add(Item("Открыть", () => Rooms.SelectedItem = room));
            if (room.Own)
            {
                menu.Items.Add(Item("Переименовать", () => room.Editing = true, "F2"));
                menu.Items.Add(Item("Доступ…", () => { ShareWindow.Show(this, Api, room); _ = RefreshAsync(); }));
                menu.Items.Add(new Separator());
                menu.Items.Add(Item("Удалить", () => _ = DeleteRoom(room)));
            }
            menu.Items.Add(new Separator());
            menu.Items.Add(Item("Новая группа", NewRoom));
        }
        menu.PlacementTarget = Rooms;
        menu.IsOpen = true;
    }

    private void Menu_Click(object sender, RoutedEventArgs e)
    {
        var menu = new ContextMenu();
        menu.Items.Add(Item("Код для подключения…", () => _ = ShowCode()));
        menu.Items.Add(Item("Обновить", () => _ = RefreshAsync(), "F5"));
        menu.Items.Add(Item("О программе", () => AboutWindow.Show(this, TeacherApp.Host.Version)));
        if (TeacherApp.Host.ChangeMode is not null) menu.Items.Add(Item("Сменить режим", () => { TeacherApp.Host.ChangeMode(); }));
        menu.Items.Add(new Separator());
        menu.Items.Add(Item("Выйти", () => _ = SignOut()));
        menu.PlacementTarget = MenuButton;
        menu.Placement = PlacementMode.Top;
        menu.IsOpen = true;
    }

    private async Task ShowCode()
    {
        try
        {
            var me = await Api.MeAsync();
            CodeWindow.Show(this, Api, me.Code);
        }
        catch (Exception e) { ShowToast(e.Message, true); }
    }

    private async Task SignOut()
    {
        if (!Confirm.Ask(this, "Выйти из программы?", "Выйти", danger: false)) return;
        try { await Api.LogoutAsync(); } catch { }
        TeacherApp.SignedOut();
    }

    private void Restart_Click(object sender, RoutedEventArgs e) => TeacherApp.Host.Restart?.Invoke();

    // ---- actions ----

    internal async Task Act(string action, IReadOnlyCollection<PcTile> sel, string? text = null, bool full = false)
    {
        if (sel.Count == 0) return;
        try
        {
            await Api.ActionAsync(action, sel.Select(t => t.Id), text: text, full: full);
            await RefreshAsync();
        }
        catch (TeacherUnauthorizedException) { TeacherApp.SignedOut(); }
        catch (Exception e) { ShowToast(Message(e), true); }
    }

    private static string Message(Exception e) => e is HttpRequestException or TaskCanceledException ? "Нет связи с сайтом" : e.Message;

    private async Task Message(List<PcTile> sel)
    {
        var (text, full) = Ask.Text(this, "Сообщение", "Текст сообщения", multiline: true, check: "На весь экран");
        if (text is not null) await Act("message", sel, text, full);
    }

    private async Task ClipboardText(List<PcTile> sel)
    {
        string current = "";
        try { if (Clipboard.ContainsText()) current = Clipboard.GetText(); } catch { }
        var (text, _) = Ask.Text(this, "Текст в буфер", "Текст", current, multiline: true);
        if (text is not null) await Act("clipboard", sel, text);
    }

    private async Task PickFile(List<PcTile> sel)
    {
        var dlg = new Microsoft.Win32.OpenFileDialog { Multiselect = true };
        if (dlg.ShowDialog(this) == true) await SendFiles(sel, dlg.FileNames);
    }

    /// <summary>Straight to the computers that have a direct link, through the site to the others (up to 50 MB).</summary>
    internal async Task SendFiles(List<PcTile> sel, IEnumerable<string> paths)
    {
        foreach (string path in paths)
        {
            var info = new FileInfo(path);
            if (!info.Exists) continue;
            ShowToast("Отправка: " + info.Name);
            var viaSite = new List<PcTile>();
            int sent = 0;
            foreach (var t in sel)
            {
                if (await _thumbs.SendFileAsync(t.Id, info)) sent++;
                else viaSite.Add(t);
            }
            if (viaSite.Count > 0)
            {
                if (info.Length > 50L << 20)
                {
                    ShowToast("Через сайт можно до 50 МБ: " + info.Name, true);
                    continue;
                }
                try
                {
                    await using var fs = info.OpenRead();
                    sent += await Api.SendFileAsync(viaSite.Select(t => t.Id), fs, info.Name);
                }
                catch (Exception e)
                {
                    ShowToast(Message(e), true);
                    continue;
                }
            }
            ShowToast($"{info.Name}: отправлено на {sent}");
        }
    }

    private async Task Move(List<PcTile> sel, string to)
    {
        try
        {
            await Api.ActionAsync("move", sel.Select(t => t.Id), to: to);
            await RefreshAsync();
        }
        catch (Exception e) { ShowToast(Message(e), true); }
    }

    private static string Counted(string label, int n, int selected) => selected > 1 ? $"{label} ({n})" : label;

    private async Task PowerAsync(string mode, List<PcTile> sel)
    {
        string what = mode == "shutdown" ? "Выключить" : "Перезагрузить";
        string text = (sel.Count == 1 ? $"{what} «{sel[0].Name}»?" : $"{what} компьютеры: {sel.Count}?")
                      + " Несохранённая работа учеников пропадёт.";
        if (!Confirm.Ask(this, text, what)) return;
        try
        {
            await Api.ActionAsync(mode, sel.Select(t => t.Id));
            ShowToast(mode == "shutdown" ? "Выключаются через 15 секунд" : "Перезагружаются через 15 секунд");
        }
        catch (TeacherUnauthorizedException) { TeacherApp.SignedOut(); }
        catch (Exception e) { ShowToast(Message(e), true); }
    }

    /// <summary>«Включить»: magic packets from this computer (it may be in the same network) and through a computer
    /// that is on next to them.</summary>
    private async Task WakeAsync(List<PcTile> sel)
    {
        foreach (var net in sel.Where(t => t.Info.Mac.Length > 0).GroupBy(t => t.Info.Net))
            _ = WakeOnLan.SendAsync(net.Select(t => t.Info.Mac).ToList(), net.Key);
        try
        {
            var (_, noPath) = await Api.WakeAsync(sel.Select(t => t.Id));
            bool here = sel.Any(t => SameNetwork(t.Info.Net));
            if (noPath.Count > 0 && !here) ShowToast("Нет включённого компьютера в той же сети: " + string.Join(", ", noPath), true);
            else ShowToast("Включаются, это займёт до минуты");
        }
        catch (TeacherUnauthorizedException) { TeacherApp.SignedOut(); }
        catch (Exception e) { ShowToast(Message(e), true); }
    }

    private static bool SameNetwork(string net)
    {
        if (net.Length == 0) return false;
        var mine = LanAddress.Details();
        return mine.Net == net;
    }

    private async Task Delete(List<PcTile> sel)
    {
        if (sel.Count == 0 || !sel.All(t => t.Mine)) return;
        string text = sel.Count == 1 ? $"Удалить «{sel[0].Name}»?" : $"Удалить компьютеры: {sel.Count}?";
        if (!Confirm.Ask(this, text)) return;
        try
        {
            await Api.ActionAsync("delete", sel.Select(t => t.Id));
            await RefreshAsync();
        }
        catch (Exception e) { ShowToast(Message(e), true); }
    }

    private void Open(PcTile tile)
    {
        if (!tile.Online) return;
        var existing = Application.Current.Windows.OfType<ViewerWindow>().FirstOrDefault(v => v.ComputerId == tile.Id);
        if (existing is not null)
        {
            existing.Activate();
            return;
        }
        new ViewerWindow(tile.Info, this).Show();
    }

    // ---- inline rename ----

    private void StartRename(PcTile tile)
    {
        if (!tile.Mine) return;
        foreach (var t in _tiles) t.Editing = false;
        tile.Editing = true;
    }

    private void Editor_IsVisibleChanged(object sender, DependencyPropertyChangedEventArgs e)
    {
        if (e.NewValue is not true || sender is not TextBox box) return;
        void Take()
        {
            if (!box.IsVisible || box.IsKeyboardFocused) return;
            if (!IsActive) Activate();
            box.Focus();
            Keyboard.Focus(box);
            box.SelectAll();
        }
        Dispatcher.BeginInvoke(Take, DispatcherPriority.Input);
        // A closing menu or the list taking its new item can pull focus back; take it again once things settle.
        Dispatcher.BeginInvoke(Take, DispatcherPriority.ApplicationIdle);
        var again = new DispatcherTimer(DispatcherPriority.Normal, Dispatcher) { Interval = TimeSpan.FromMilliseconds(250) };
        again.Tick += (_, _) => { again.Stop(); Take(); };
        again.Start();
    }

    private void TileEditor_KeyDown(object sender, KeyEventArgs e)
    {
        if (sender is not TextBox { DataContext: PcTile tile } box) return;
        if (e.Key == Key.Enter) { e.Handled = true; _ = FinishRename(tile, box.Text); }
        else if (e.Key == Key.Escape) { e.Handled = true; tile.Editing = false; box.Text = tile.Name; Tiles.Focus(); }
    }

    private void TileEditor_LostFocus(object sender, KeyboardFocusChangedEventArgs e)
    {
        if (sender is TextBox { DataContext: PcTile { Editing: true } tile } box) _ = FinishRename(tile, box.Text);
    }

    private async Task FinishRename(PcTile tile, string text)
    {
        if (!tile.Editing) return;
        tile.Editing = false;
        string name = text.Trim();
        Tiles.Focus();
        if (name.Length == 0 || name == tile.Name) return;
        try
        {
            await Api.ActionAsync("rename", [tile.Id], name: name);
        }
        catch (Exception e) { ShowToast(Message(e), true); }
        await RefreshAsync();
    }

    private void NewRoom()
    {
        if (_rooms.Any(r => r.Key == "new")) return;
        var item = new RoomItem("new") { Name = "", Editing = true };
        _rooms.Add(item);
        Rooms.ScrollIntoView(item);
        // A new row's field is visible from the start, so focus it once its row exists.
        Dispatcher.BeginInvoke(() => FocusEditorOf(Rooms, item), DispatcherPriority.Loaded);
        Dispatcher.BeginInvoke(() => FocusEditorOf(Rooms, item), DispatcherPriority.ApplicationIdle);
    }

    private void FocusEditorOf(ItemsControl list, object item)
    {
        if (list.ItemContainerGenerator.ContainerFromItem(item) is not DependencyObject row) return;
        var box = Descendant<TextBox>(row);
        if (box is null || !box.IsVisible || box.IsKeyboardFocused) return;
        if (!IsActive) Activate();
        box.Focus();
        Keyboard.Focus(box);
        box.SelectAll();
    }

    private static T? Descendant<T>(DependencyObject d) where T : DependencyObject
    {
        for (int i = 0; i < VisualTreeHelper.GetChildrenCount(d); i++)
        {
            var c = VisualTreeHelper.GetChild(d, i);
            if (c is T t && (c is not UIElement u || u.IsVisible)) return t;
            if (Descendant<T>(c) is { } found) return found;
        }
        return null;
    }

    private void RoomEditor_KeyDown(object sender, KeyEventArgs e)
    {
        if (sender is not TextBox { DataContext: RoomItem room } box) return;
        if (e.Key == Key.Enter) { e.Handled = true; _ = FinishRoom(room, box.Text); }
        else if (e.Key == Key.Escape) { e.Handled = true; CancelRoom(room, box); }
    }

    private void RoomEditor_LostFocus(object sender, KeyboardFocusChangedEventArgs e)
    {
        if (sender is TextBox { DataContext: RoomItem { Editing: true } room } box) _ = FinishRoom(room, box.Text);
    }

    private void CancelRoom(RoomItem room, TextBox box)
    {
        room.Editing = false;
        if (room.Key == "new") _rooms.Remove(room);
        else box.Text = room.Name;
    }

    private async Task FinishRoom(RoomItem room, string text)
    {
        if (!room.Editing) return;
        room.Editing = false;
        string name = text.Trim();
        if (room.Key == "new")
        {
            _rooms.Remove(room);
            if (name.Length == 0) return;
            try
            {
                int id = await Api.GroupAsync(null, name);
                await RefreshAsync();
                var created = _rooms.FirstOrDefault(r => r.Key == id.ToString());
                if (created is not null) Rooms.SelectedItem = created;
            }
            catch (Exception e) { ShowToast(Message(e), true); }
            return;
        }
        if (name.Length == 0 || name == room.Name || room.GroupId is null) return;
        try
        {
            await Api.GroupAsync(room.GroupId, name);
            room.Name = name;
        }
        catch (Exception e) { ShowToast(Message(e), true); }
        await RefreshAsync();
    }

    private async Task DeleteRoom(RoomItem room)
    {
        if (!room.Own || !Confirm.Ask(this, $"Удалить группу «{room.Name}»? Компьютеры останутся без группы.")) return;
        try
        {
            await Api.GroupAsync(room.GroupId, null, delete: true);
            if (_room == room.Key) OpenRoom("all");
            await RefreshAsync();
        }
        catch (Exception e) { ShowToast(Message(e), true); }
    }

    private void Rooms_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (_quietRoom || Rooms.SelectedItem is not RoomItem room || room.Key == "new") return;
        OpenRoom(room.Key);
    }

    private void Rooms_KeyDown(object sender, KeyEventArgs e)
    {
        if (Rooms.SelectedItem is not RoomItem room || room.Editing) return;
        if (e.Key == Key.F2 && room.Own) { room.Editing = true; e.Handled = true; }
        else if (e.Key == Key.Delete && room.Own) { _ = DeleteRoom(room); e.Handled = true; }
    }

    // ---- keyboard ----

    private void AddCommands()
    {
        void Bind(Key key, ModifierKeys mods, Action action)
        {
            var cmd = new RoutedCommand();
            CommandBindings.Add(new CommandBinding(cmd, (_, _) => action()));
            InputBindings.Add(new KeyBinding(cmd, key, mods));
        }
        Bind(Key.F5, ModifierKeys.None, () => _ = RefreshAsync());
        Bind(Key.F, ModifierKeys.Control, () => { Search.Focus(); Search.SelectAll(); });
        Bind(Key.L, ModifierKeys.Control, () => _ = Act("lock", Selection()));
        Bind(Key.L, ModifierKeys.Control | ModifierKeys.Shift, () => _ = Act("unlock", Selection()));
        Bind(Key.M, ModifierKeys.Control, () => { var s = Selection(); if (s.Count > 0) _ = Message(s); });
    }

    private void Tiles_KeyDown(object sender, KeyEventArgs e)
    {
        if (e.OriginalSource is TextBox) return;
        var sel = Selection();
        switch (e.Key)
        {
            case Key.Enter when sel.Count == 1:
                Open(sel[0]);
                e.Handled = true;
                break;
            case Key.F2 when sel.Count == 1:
                StartRename(sel[0]);
                e.Handled = true;
                break;
            case Key.Delete when sel.Count > 0:
                _ = Delete(sel);
                e.Handled = true;
                break;
        }
    }

    private void Tiles_DoubleClick(object sender, MouseButtonEventArgs e)
    {
        if (e.OriginalSource is TextBox) return;
        var tile = TileAt(e.OriginalSource);
        if (tile is not null) Open(tile);
    }

    // ---- dragging tiles to a group, the selection frame, files from Explorer ----

    private void Tiles_LeftDown(object sender, MouseButtonEventArgs e)
    {
        if (e.OriginalSource is TextBox) return;
        _press = e.GetPosition(Tiles);
        _pressTile = TileAt(e.OriginalSource);
        if (_pressTile is null && e.OriginalSource is not ScrollBar && Up<ScrollBar>(e.OriginalSource as DependencyObject) is null)
        {
            _banding = true;
            if (!Keyboard.Modifiers.HasFlag(ModifierKeys.Control)) Tiles.SelectedItems.Clear();
            Tiles.Focus();
            Tiles.CaptureMouse();
            e.Handled = true;
        }
    }

    private void Tiles_MouseMove(object sender, MouseEventArgs e)
    {
        if (_press is null || e.LeftButton != MouseButtonState.Pressed) return;
        var pos = e.GetPosition(Tiles);
        if (_banding)
        {
            var r = new Rect(_press.Value, pos);
            Canvas.SetLeft(BandRect, r.X);
            Canvas.SetTop(BandRect, r.Y);
            BandRect.Width = r.Width;
            BandRect.Height = r.Height;
            BandRect.Visibility = Visibility.Visible;
            foreach (var tile in _tiles)
            {
                if (Tiles.ItemContainerGenerator.ContainerFromItem(tile) is not ListBoxItem item) continue;
                var box = item.TransformToAncestor(Tiles).TransformBounds(new Rect(item.RenderSize));
                bool hit = r.IntersectsWith(box);
                if (hit && !item.IsSelected) item.IsSelected = true;
                else if (!hit && item.IsSelected && !Keyboard.Modifiers.HasFlag(ModifierKeys.Control)) item.IsSelected = false;
            }
            return;
        }
        if (_pressTile is null || !_pressTile.Mine) return;
        if (Math.Abs(pos.X - _press.Value.X) < SystemParameters.MinimumHorizontalDragDistance &&
            Math.Abs(pos.Y - _press.Value.Y) < SystemParameters.MinimumVerticalDragDistance) return;
        if (!Tiles.SelectedItems.Contains(_pressTile))
        {
            Tiles.SelectedItems.Clear();
            Tiles.SelectedItems.Add(_pressTile);
        }
        var ids = Selection().Where(t => t.Mine).Select(t => t.Id).ToArray();
        _press = null;
        DragDrop.DoDragDrop(Tiles, new DataObject(DragFormat, ids), DragDropEffects.Move);
    }

    private void Tiles_LeftUp(object sender, MouseButtonEventArgs e)
    {
        if (_banding)
        {
            _banding = false;
            Tiles.ReleaseMouseCapture();
            BandRect.Visibility = Visibility.Collapsed;
        }
        _press = null;
        _pressTile = null;
    }

    private void Rooms_DragOver(object sender, DragEventArgs e)
    {
        var room = (Up<ListBoxItem>(e.OriginalSource as DependencyObject)?.DataContext) as RoomItem;
        e.Effects = e.Data.GetDataPresent(DragFormat) && room is not null && (room.Own || room.Key == "none") ? DragDropEffects.Move : DragDropEffects.None;
        e.Handled = true;
    }

    private async void Rooms_Drop(object sender, DragEventArgs e)
    {
        var room = (Up<ListBoxItem>(e.OriginalSource as DependencyObject)?.DataContext) as RoomItem;
        if (room is null || !(room.Own || room.Key == "none") || e.Data.GetData(DragFormat) is not int[] ids) return;
        var sel = ids.Where(_byId.ContainsKey).Select(id => _byId[id]).ToList();
        await Move(sel, room.Key);
    }

    private void Tiles_DragOver(object sender, DragEventArgs e)
    {
        e.Effects = e.Data.GetDataPresent(DataFormats.FileDrop) && TileAt(e.OriginalSource) is not null ? DragDropEffects.Copy : DragDropEffects.None;
        e.Handled = true;
    }

    private async void Tiles_Drop(object sender, DragEventArgs e)
    {
        var tile = TileAt(e.OriginalSource);
        if (tile is null || e.Data.GetData(DataFormats.FileDrop) is not string[] files) return;
        var sel = Tiles.SelectedItems.Contains(tile) ? Selection() : [tile];
        await SendFiles(sel, files);
    }

    public void ShowToast(string text, bool error = false)
    {
        ToastText.Text = text;
        ToastBox.Background = error ? Ui.Brush("Danger") : Ui.Brush("Ink");
        ToastBox.Visibility = Visibility.Visible;
        _toast.Stop();
        _toast.Start();
    }
}
