using OlympKlass.Win;

namespace OlympKlass.Helper;

/// <summary>Teacher's message: a small window, or the whole primary screen.</summary>
internal sealed class MessageForm : Form
{
    public MessageForm(string text, bool full)
    {
        Text = "Олимп Класс";
        Icon = AppIcon.Get();
        TopMost = true;
        ShowInTaskbar = true;
        AutoScaleMode = AutoScaleMode.Dpi;
        var ok = new Button
        {
            Text = "OK", AutoSize = true, MinimumSize = new Size(120, 40), DialogResult = DialogResult.OK,
            FlatStyle = FlatStyle.Flat, BackColor = Color.FromArgb(30, 58, 95), ForeColor = Color.White,
            Font = new Font("Segoe UI", 11f, FontStyle.Bold), Cursor = Cursors.Hand, FlatAppearance = { BorderSize = 0 },
        };
        ok.Click += (_, _) => Close();
        AcceptButton = ok;

        if (full)
        {
            FormBorderStyle = FormBorderStyle.None;
            StartPosition = FormStartPosition.Manual;
            Bounds = Screen.PrimaryScreen?.Bounds ?? new Rectangle(0, 0, 1024, 768);
            BackColor = Color.FromArgb(15, 31, 51);
            var label = new Label
            {
                Dock = DockStyle.Fill,
                Text = text,
                ForeColor = Color.White,
                Font = new Font("Segoe UI", 32f),
                TextAlign = ContentAlignment.MiddleCenter,
                Padding = new Padding(60),
            };
            ok.Font = new Font("Segoe UI", 14f, FontStyle.Bold);
            ok.BackColor = Color.White;
            ok.ForeColor = Color.FromArgb(30, 58, 95);
            var bottom = new FlowLayoutPanel { Dock = DockStyle.Bottom, Height = 120, FlowDirection = FlowDirection.RightToLeft, Padding = new Padding(0, 30, 60, 0) };
            bottom.Controls.Add(ok);
            Controls.Add(label);
            Controls.Add(bottom);
        }
        else
        {
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            MinimizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            AutoSize = true;
            AutoSizeMode = AutoSizeMode.GrowAndShrink;
            Font = new Font("Segoe UI", 12f);
            BackColor = Color.White;
            var layout = new TableLayoutPanel { AutoSize = true, ColumnCount = 1, Padding = new Padding(28, 22, 28, 20) };
            var from = new Label
            {
                Text = "Сообщение от преподавателя", AutoSize = true, ForeColor = Color.FromArgb(100, 116, 139),
                Font = new Font("Segoe UI", 10f), Margin = new Padding(0, 0, 0, 8),
            };
            var label = new Label
            {
                Text = text, AutoSize = true, MaximumSize = new Size(560, 0), MinimumSize = new Size(320, 0),
                Font = new Font("Segoe UI", 14f), ForeColor = Color.FromArgb(17, 24, 39), Margin = new Padding(0, 0, 0, 22),
            };
            ok.Anchor = AnchorStyles.Right;
            layout.Controls.Add(from);
            layout.Controls.Add(label);
            layout.Controls.Add(ok);
            Controls.Add(layout);
        }
    }

    protected override void OnShown(EventArgs e)
    {
        base.OnShown(e);
        Activate();
        Win.Native.SetForegroundWindow(Handle);
    }
}
