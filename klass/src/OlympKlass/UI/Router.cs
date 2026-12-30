namespace OlympKlass.UI;

/// <summary>Keeps the app alive while one window replaces another; exits when the current one closes.</summary>
internal sealed class Router : ApplicationContext
{
    private Form? _current;

    public Router(Form first) => Show(first);

    public void Show(Form next)
    {
        var old = _current;
        _current = next;
        next.FormClosed += (s, _) =>
        {
            if (ReferenceEquals(s, _current)) ExitThread();
        };
        next.Show();
        old?.Close();
    }

    public static Router? Current { get; set; }
}

internal static class Ui
{
    public static readonly Font Base = new("Segoe UI", 11f);
    public static readonly Font Big = new("Segoe UI", 13f);
    // The colours of olymp.oshsu.kg.
    public static readonly Color Accent = Color.FromArgb(30, 58, 95);
    public static readonly Color Gold = Color.FromArgb(245, 179, 1);
    public static readonly Color Muted = Color.FromArgb(100, 116, 139);
    public static readonly Color Line = Color.FromArgb(226, 232, 240);
    public static readonly Color Soft = Color.FromArgb(243, 246, 250);
    public static readonly Color Error = Color.FromArgb(185, 28, 28);

    public static void Window(Form f, string title = "Олимп Класс")
    {
        f.Text = title;
        f.Icon = Win.AppIcon.Get();
        f.Font = Base;
        f.AutoScaleMode = AutoScaleMode.Dpi;
        f.StartPosition = FormStartPosition.CenterScreen;
        f.BackColor = Color.White;
    }

    public static Button Primary(string text) => new()
    {
        Text = text,
        Font = Big,
        FlatStyle = FlatStyle.Flat,
        BackColor = Accent,
        ForeColor = Color.White,
        Height = 48,
        Dock = DockStyle.Top,
        Cursor = Cursors.Hand,
        FlatAppearance = { BorderSize = 0 },
    };

    public static Button Secondary(string text) => new()
    {
        Text = text,
        Font = Big,
        FlatStyle = FlatStyle.Flat,
        BackColor = Soft,
        ForeColor = Color.FromArgb(17, 24, 39),
        Height = 48,
        Dock = DockStyle.Top,
        Cursor = Cursors.Hand,
        FlatAppearance = { BorderSize = 0 },
    };

    public static TextBox Field(string placeholder, int maxLength) => new()
    {
        PlaceholderText = placeholder,
        MaxLength = maxLength,
        Font = Big,
        Dock = DockStyle.Top,
        BorderStyle = BorderStyle.FixedSingle,
    };

    public static Control Gap(int height) => new Panel { Height = height, Dock = DockStyle.Top };
}
