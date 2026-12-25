using OlympKlass.Win;

namespace OlympKlass.UI;

/// <summary>What a pupil computer shows when someone opens the program: who it belongs to.</summary>
internal sealed class StatusForm : Form
{
    public StatusForm()
    {
        Ui.Window(this);
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        ClientSize = new Size(400, 232);

        var (owner, name) = InstallInfo.Read();
        var panel = new Panel { Dock = DockStyle.Fill, Padding = new Padding(28, 24, 28, 20) };
        var ownerLabel = new Label
        {
            Text = owner.Length > 0 ? "Привязан: " + owner : "Не привязан",
            Dock = DockStyle.Top, Height = 32, Font = Ui.Big,
        };
        var nameLabel = new Label { Text = "Компьютер: " + name, Dock = DockStyle.Top, Height = 32, ForeColor = Color.DimGray };
        var change = Ui.Secondary("Изменить");
        change.Dock = DockStyle.Bottom;
        change.Click += (_, _) =>
        {
            // Only an administrator may unpair; UAC asks for the password.
            var p = Elevation.RunElevated(["--uninstall", "--again"]);
            if (p is null) return;
            p.Dispose();
            Close();
        };
        var about = new LinkLabel
        {
            Text = "О программе", Dock = DockStyle.Bottom, Height = 32, TextAlign = ContentAlignment.MiddleCenter,
            LinkColor = Ui.Muted, ActiveLinkColor = Ui.Accent, LinkBehavior = LinkBehavior.HoverUnderline,
        };
        about.LinkClicked += (_, _) => AboutForm.ShowFor(this);
        panel.Controls.Add(about);
        panel.Controls.Add(change);
        panel.Controls.Add(nameLabel);
        panel.Controls.Add(ownerLabel);
        Controls.Add(panel);
    }
}
