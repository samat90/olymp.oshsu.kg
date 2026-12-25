using System.Diagnostics;
using OlympKlass.Core.Util;
using OlympKlass.Win;

namespace OlympKlass.UI;

/// <summary>«О программе»: name, version, author.</summary>
internal sealed class AboutForm : Form
{
    public AboutForm()
    {
        Ui.Window(this, "О программе");
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = MinimizeBox = false;
        ShowInTaskbar = false;
        StartPosition = FormStartPosition.CenterParent;
        ClientSize = new Size(420, 350);

        var logo = new PictureBox
        {
            Image = AppIcon.Image(72), SizeMode = PictureBoxSizeMode.CenterImage,
            Dock = DockStyle.Top, Height = 96,
        };
        var name = Line(AppInfo.Name, new Font("Segoe UI Semibold", 16f), Color.FromArgb(17, 24, 39), 36);
        var version = Line("Версия " + AppPaths.Version, Ui.Base, Ui.Muted, 26);
        var author = Line("Автор: " + AppInfo.Author, Ui.Base, Color.FromArgb(17, 24, 39), 30);
        var org = Line(AppInfo.Publisher, new Font("Segoe UI", 9.5f), Ui.Muted, 22);
        var dept = Line(AppInfo.Department, new Font("Segoe UI", 9.5f), Ui.Muted, 22);
        var site = new LinkLabel
        {
            Text = "olymp.oshsu.kg", Dock = DockStyle.Top, Height = 30, TextAlign = ContentAlignment.MiddleCenter,
            LinkColor = Ui.Accent, ActiveLinkColor = Ui.Accent, LinkBehavior = LinkBehavior.HoverUnderline,
        };
        site.LinkClicked += (_, _) => Open(AppInfo.Site);
        var ok = Ui.Primary("Закрыть");
        ok.Dock = DockStyle.Bottom;
        ok.Height = 40;
        ok.Click += (_, _) => Close();
        AcceptButton = CancelButton = ok;

        var panel = new Panel { Dock = DockStyle.Fill, Padding = new Padding(24, 12, 24, 20) };
        panel.Controls.Add(site);
        panel.Controls.Add(dept);
        panel.Controls.Add(org);
        panel.Controls.Add(author);
        panel.Controls.Add(version);
        panel.Controls.Add(name);
        panel.Controls.Add(logo);
        panel.Controls.Add(new Panel { Dock = DockStyle.Bottom, Height = 14 });
        panel.Controls.Add(ok);
        Controls.Add(panel);
    }

    private static Label Line(string text, Font font, Color color, int height) => new()
    {
        Text = text, Font = font, ForeColor = color, Dock = DockStyle.Top, Height = height,
        TextAlign = ContentAlignment.MiddleCenter, AutoEllipsis = true,
    };

    private static void Open(string url)
    {
        try { Process.Start(new ProcessStartInfo(url) { UseShellExecute = true })?.Dispose(); }
        catch { }
    }

    public static void ShowFor(IWin32Window? owner)
    {
        using var f = new AboutForm();
        f.ShowDialog(owner);
    }
}
