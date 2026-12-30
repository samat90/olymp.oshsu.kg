using System.Net.Http;
using System.Diagnostics;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using OlympKlass.Core.Teacher;
using OlympKlass.Core.Util;

namespace OlympKlass.Teacher;

/// <summary>The program's own small windows: no MessageBox, the same look as the rest.</summary>
internal static class Ui
{
    public static Brush Brush(string key) => (Brush)Application.Current.Resources[key];
    public static Style Style(string key) => (Style)Application.Current.Resources[key];

    public static Window Dialog(Window? owner, string title, double width)
    {
        var w = new Window
        {
            Title = title,
            Width = width,
            SizeToContent = SizeToContent.Height,
            ResizeMode = ResizeMode.NoResize,
            WindowStartupLocation = owner is null ? WindowStartupLocation.CenterScreen : WindowStartupLocation.CenterOwner,
            Owner = owner,
            ShowInTaskbar = owner is null,
            Style = Style("Base"),
        };
        if (TeacherApp.Icon is not null) w.Icon = TeacherApp.Icon;
        return w;
    }

    public static TextBlock Text(string text, double size = 14, Brush? color = null, FontWeight? weight = null) => new()
    {
        Text = text,
        FontSize = size,
        Foreground = color ?? Brush("Ink"),
        FontWeight = weight ?? FontWeights.Normal,
        TextWrapping = TextWrapping.Wrap,
    };

    public static Button Button(string text, string style = "Primary") => new() { Content = text, Style = Style(style), MinWidth = 96 };

    public static StackPanel Buttons(params UIElement[] buttons)
    {
        var row = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 20, 0, 0) };
        foreach (var b in buttons)
        {
            if (b is FrameworkElement f) f.Margin = new Thickness(8, 0, 0, 0);
            row.Children.Add(b);
        }
        return row;
    }

    public static TextBox Field(string hint, string value = "", bool multiline = false) => new()
    {
        Style = Style("Field"),
        Tag = hint,
        Text = value,
        AcceptsReturn = multiline,
        TextWrapping = multiline ? TextWrapping.Wrap : TextWrapping.NoWrap,
        MinHeight = multiline ? 96 : 0,
        MaxHeight = multiline ? 240 : double.PositiveInfinity,
        VerticalScrollBarVisibility = multiline ? ScrollBarVisibility.Auto : ScrollBarVisibility.Hidden,
        VerticalContentAlignment = multiline ? VerticalAlignment.Top : VerticalAlignment.Center,
    };
}

internal static class Confirm
{
    /// <summary>A question with a red or a plain «yes» button. Enter answers yes, Esc no.</summary>
    public static bool Ask(Window? owner, string text, string yes = "Удалить", bool danger = true)
    {
        var w = Ui.Dialog(owner, "Олимп Класс", 420);
        var ok = Ui.Button(yes, danger ? "DangerButton" : "Primary");
        ok.IsDefault = true;
        var no = Ui.Button("Отмена", "Ghost");
        no.IsCancel = true;
        bool result = false;
        ok.Click += (_, _) => { result = true; w.Close(); };
        var panel = new StackPanel { Margin = new Thickness(24) };
        panel.Children.Add(Ui.Text(text, 15));
        panel.Children.Add(Ui.Buttons(no, ok));
        w.Content = panel;
        w.ShowDialog();
        return result;
    }
}

internal static class Ask
{
    /// <summary>A text from the teacher; null when cancelled. <paramref name="check"/> adds a box, e.g. «На весь экран».</summary>
    public static (string? Text, bool Checked) Text(Window? owner, string title, string hint, string value = "",
        bool multiline = false, string? check = null, string yes = "Отправить", int max = 2000)
    {
        var w = Ui.Dialog(owner, title, multiline ? 480 : 400);
        var field = Ui.Field(hint, value, multiline);
        field.MaxLength = max;
        var box = check is null ? null : new CheckBox { Content = check, Margin = new Thickness(0, 12, 0, 0) };
        var ok = Ui.Button(yes);
        ok.IsDefault = !multiline;
        var no = Ui.Button("Отмена", "Ghost");
        no.IsCancel = true;
        string? result = null;
        void Accept()
        {
            if (string.IsNullOrWhiteSpace(field.Text)) return;
            result = field.Text.Trim();
            w.Close();
        }
        ok.Click += (_, _) => Accept();
        // In a long text Enter starts a new line; Ctrl+Enter sends.
        field.PreviewKeyDown += (_, e) =>
        {
            if (e.Key == Key.Enter && (!multiline || Keyboard.Modifiers.HasFlag(ModifierKeys.Control)))
            {
                e.Handled = true;
                Accept();
            }
        };
        var panel = new StackPanel { Margin = new Thickness(24) };
        panel.Children.Add(field);
        if (box is not null) panel.Children.Add(box);
        panel.Children.Add(Ui.Buttons(no, ok));
        w.Content = panel;
        w.Loaded += (_, _) => { field.Focus(); field.SelectAll(); };
        w.ShowDialog();
        return (result, box?.IsChecked == true);
    }
}

internal static class CodeWindow
{
    /// <summary>The 6-digit code the pupil's computers are paired with; «Сменить» gives a new one.</summary>
    public static void Show(Window owner, TeacherApi api, string code)
    {
        var w = Ui.Dialog(owner, "Код для подключения", 360);
        var big = Ui.Text(code, 40, Ui.Brush("Navy"), FontWeights.SemiBold);
        big.HorizontalAlignment = HorizontalAlignment.Center;
        big.FontFamily = new FontFamily("Consolas, Segoe UI");
        var copy = Ui.Button("Копировать", "Ghost");
        copy.Click += (_, _) => { try { Clipboard.SetText(big.Text); } catch { } };
        var change = Ui.Button("Сменить", "Ghost");
        change.ToolTip = "Привязанные компьютеры продолжат работать";
        change.Click += async (_, _) =>
        {
            change.IsEnabled = false;
            try { big.Text = await api.NewCodeAsync(); }
            catch (Exception e) { Toast.Error(w, e.Message); }
            change.IsEnabled = true;
        };
        var close = Ui.Button("Готово");
        close.IsDefault = close.IsCancel = true;
        close.Click += (_, _) => w.Close();
        var panel = new StackPanel { Margin = new Thickness(24) };
        panel.Children.Add(big);
        panel.Children.Add(Ui.Buttons(copy, change, close));
        w.Content = panel;
        w.ShowDialog();
    }
}

internal static class ShareWindow
{
    /// <summary>Other teachers with «Управление компьютерами» who may use the computers of this group.</summary>
    public static void Show(Window owner, TeacherApi api, RoomItem room)
    {
        var w = Ui.Dialog(owner, "Доступ: " + room.Name, 420);
        var list = new StackPanel();
        var error = Ui.Text("", 13, Ui.Brush("Danger"));
        var field = Ui.Field("Логин учителя");
        var add = Ui.Button("Добавить");
        add.IsDefault = true;

        void Fill(List<ShareInfo> share)
        {
            room.Share = share;
            list.Children.Clear();
            if (share.Count == 0) list.Children.Add(Ui.Text("Доступа ни у кого нет", 14, Ui.Brush("Muted")));
            foreach (var s in share)
            {
                var row = new DockPanel { Margin = new Thickness(0, 4, 0, 4) };
                var remove = new Button { Content = "\uE711", FontFamily = (FontFamily)Application.Current.Resources["Icons"], Style = Ui.Style("Ghost"), ToolTip = "Убрать доступ" };
                DockPanel.SetDock(remove, Dock.Right);
                remove.Click += async (_, _) => await Change(s.Username, true);
                row.Children.Add(remove);
                var name = Ui.Text(s.Name + "  ", 14);
                name.Inlines.Add(new System.Windows.Documents.Run(s.Username) { Foreground = Ui.Brush("Muted"), FontSize = 12 });
                name.VerticalAlignment = VerticalAlignment.Center;
                row.Children.Add(name);
                list.Children.Add(row);
            }
        }

        async Task Change(string username, bool remove)
        {
            error.Text = "";
            try
            {
                Fill(await api.ShareAsync(room.GroupId!.Value, username, remove));
                if (!remove) field.Text = "";
            }
            catch (Exception e)
            {
                error.Text = e.Message;
            }
        }

        add.Click += async (_, _) =>
        {
            if (!string.IsNullOrWhiteSpace(field.Text)) await Change(field.Text.Trim(), false);
        };
        var row = new DockPanel { Margin = new Thickness(0, 16, 0, 0) };
        DockPanel.SetDock(add, Dock.Right);
        add.Margin = new Thickness(8, 0, 0, 0);
        row.Children.Add(add);
        row.Children.Add(field);
        var close = Ui.Button("Готово", "Ghost");
        close.IsCancel = true;
        close.Click += (_, _) => w.Close();
        var panel = new StackPanel { Margin = new Thickness(24) };
        panel.Children.Add(list);
        panel.Children.Add(row);
        panel.Children.Add(error);
        panel.Children.Add(Ui.Buttons(close));
        w.Content = panel;
        Fill(room.Share);
        w.Loaded += (_, _) => field.Focus();
        w.ShowDialog();
    }
}

internal static class AboutWindow
{
    public static void Show(Window? owner, string version)
    {
        var w = Ui.Dialog(owner, "О программе", 440);
        var panel = new StackPanel { Margin = new Thickness(28) };
        if (TeacherApp.Icon is not null)
            panel.Children.Add(new System.Windows.Controls.Image { Source = TeacherApp.Icon, Width = 56, Height = 56, HorizontalAlignment = HorizontalAlignment.Left });
        panel.Children.Add(new TextBlock { Text = AppInfo.Name, FontSize = 22, FontWeight = FontWeights.SemiBold, Margin = new Thickness(0, 12, 0, 0), Foreground = Ui.Brush("Navy") });
        panel.Children.Add(Ui.Text("Версия " + version, 13, Ui.Brush("Muted")));
        panel.Children.Add(new Border { Height = 2, Width = 48, Background = Ui.Brush("Gold"), HorizontalAlignment = HorizontalAlignment.Left, Margin = new Thickness(0, 14, 0, 14) });
        panel.Children.Add(Ui.Text("Автор: " + AppInfo.Author));
        panel.Children.Add(Ui.Text(AppInfo.Publisher, 14, Ui.Brush("Muted")));
        panel.Children.Add(Ui.Text(AppInfo.Department, 14, Ui.Brush("Muted")));
        var link = new TextBlock { Margin = new Thickness(0, 12, 0, 0) };
        var hyper = new System.Windows.Documents.Hyperlink(new System.Windows.Documents.Run(AppInfo.Site.Replace("https://", ""))) { Foreground = Ui.Brush("Navy") };
        hyper.Click += (_, _) => { try { Process.Start(new ProcessStartInfo(AppInfo.Site) { UseShellExecute = true })?.Dispose(); } catch { } };
        link.Inlines.Add(hyper);
        panel.Children.Add(link);
        var close = Ui.Button("Закрыть");
        close.IsDefault = close.IsCancel = true;
        close.Click += (_, _) => w.Close();
        panel.Children.Add(Ui.Buttons(close));
        w.Content = panel;
        w.ShowDialog();
    }
}

/// <summary>A short notice at the bottom of a window that goes away by itself.</summary>
internal static class Toast
{
    public static void Show(Window owner, string text, bool error = false)
    {
        if (owner is not IToastHost host) return;
        host.ShowToast(text, error);
    }

    public static void Error(Window owner, string text) => Show(owner, text, true);
}

internal interface IToastHost
{
    void ShowToast(string text, bool error);
}
