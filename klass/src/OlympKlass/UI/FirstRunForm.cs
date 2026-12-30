using System.Diagnostics;
using OlympKlass.Core.Util;
using OlympKlass.Win;

namespace OlympKlass.UI;

/// <summary>
/// The setup wizard: welcome, licence, pupil's or teacher's computer, then either pairing with the teacher's code
/// (the service is installed with administrator rights) or the teacher's copy for this user.
/// </summary>
internal sealed class FirstRunForm : Form
{
    private enum Step { Welcome, License, Mode, Pupil, Teacher, Working, Done }

    private static readonly Font TitleFont = new("Segoe UI Semibold", 15f);
    private static readonly Font TextFont = new("Segoe UI", 10.5f);
    private static readonly Color Ink = Color.FromArgb(17, 24, 39);

    private readonly Label _title = new() { Dock = DockStyle.Top, Height = 64, Font = TitleFont, ForeColor = Ink, AutoEllipsis = true };
    private readonly Panel _body = new() { Dock = DockStyle.Fill };
    private readonly Button _back = FooterButton("Назад", primary: false);
    private readonly Button _next = FooterButton("Далее", primary: true);
    private readonly Button _cancel = FooterButton("Отмена", primary: false);

    private readonly Panel _welcome = Page();
    private readonly Panel _license = Page();
    private readonly CheckBox _accept = new() { Text = "Я принимаю условия соглашения", Dock = DockStyle.Bottom, Height = 36, Font = TextFont };
    private readonly Panel _mode = Page();
    private readonly RadioButton _asPupil = Choice("Компьютер ученика");
    private readonly RadioButton _asTeacher = Choice("Компьютер преподавателя");
    private readonly Panel _pupil = Page();
    private readonly TextBox _code = Ui.Field("Код преподавателя, 6 цифр", 6);
    private readonly TextBox _name = Ui.Field("Имя компьютера", Pairing.MaxNameLength);
    private readonly Label _error = new() { Dock = DockStyle.Top, Height = 44, ForeColor = Ui.Error, Font = TextFont, TextAlign = ContentAlignment.MiddleLeft };
    private readonly Panel _teacher = Page();
    private readonly CheckBox _desktop = new() { Text = "Ярлык на рабочем столе", Checked = true, Dock = DockStyle.Top, Height = 36, Font = TextFont };
    private readonly Panel _working = Page();
    private readonly Panel _done = Page();
    private readonly Label _doneText = TextLabel("");
    private readonly CheckBox _launch = new() { Text = "Запустить «Олимп Класс»", Checked = true, Dock = DockStyle.Top, Height = 36, Font = TextFont };

    private Step _step = Step.Welcome;
    private bool _installedTeacher;

    public FirstRunForm()
    {
        Ui.Window(this, "Установка «Олимп Класс»");
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        ClientSize = new Size(760, 470);

        Controls.Add(Content());
        Controls.Add(Footer());
        Controls.Add(Brand());

        BuildWelcome();
        BuildLicense();
        BuildMode();
        BuildPupil();
        BuildTeacher();
        BuildWorking();
        BuildDone();

        _back.Click += (_, _) => Back();
        _next.Click += async (_, _) => await NextAsync();
        _cancel.Click += (_, _) => Close();
        FormClosing += (_, e) =>
        {
            if (_step is Step.Done or Step.Welcome) return;
            if (_step == Step.Working ||
                MessageBox.Show(this, "Прервать установку?", Text, MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes)
                e.Cancel = true;
        };
        AcceptButton = _next;
        Go(Step.Welcome);
    }

    // ---- layout ----

    private static Panel Brand()
    {
        var side = new Panel { Dock = DockStyle.Left, Width = 210, BackColor = Ui.Accent, Padding = new Padding(20, 44, 20, 20) };
        var logo = new PictureBox { Image = AppIcon.Image(96), SizeMode = PictureBoxSizeMode.CenterImage, Dock = DockStyle.Top, Height = 110 };
        var name = new Label
        {
            Text = AppInfo.Name, Dock = DockStyle.Top, Height = 44, ForeColor = Color.White,
            Font = new Font("Segoe UI Semibold", 15f), TextAlign = ContentAlignment.MiddleCenter,
        };
        var line = new Panel { Dock = DockStyle.Top, Height = 3, BackColor = Ui.Gold, Margin = new Padding(40, 0, 40, 0) };
        var lineBox = new Panel { Dock = DockStyle.Top, Height = 3, Padding = new Padding(62, 0, 62, 0) };
        lineBox.Controls.Add(line);
        line.Dock = DockStyle.Fill;
        var version = new Label
        {
            Text = "Версия " + AppPaths.Version, Dock = DockStyle.Bottom, Height = 24,
            ForeColor = Color.FromArgb(180, 196, 216), Font = new Font("Segoe UI", 9f), TextAlign = ContentAlignment.MiddleCenter,
        };
        side.Controls.Add(lineBox);
        side.Controls.Add(name);
        side.Controls.Add(logo);
        side.Controls.Add(version);
        return side;
    }

    private Panel Content()
    {
        var content = new Panel { Dock = DockStyle.Fill, Padding = new Padding(32, 20, 32, 8) };
        content.Controls.Add(_body);
        content.Controls.Add(_title);
        foreach (var page in new[] { _welcome, _license, _mode, _pupil, _teacher, _working, _done })
            _body.Controls.Add(page);
        return content;
    }

    private Panel Footer()
    {
        var footer = new Panel { Dock = DockStyle.Bottom, Height = 64, BackColor = Ui.Soft };
        footer.Paint += (_, e) => { using var pen = new Pen(Ui.Line); e.Graphics.DrawLine(pen, 0, 0, footer.Width, 0); };
        var buttons = new FlowLayoutPanel
        {
            Dock = DockStyle.Right, FlowDirection = FlowDirection.RightToLeft, Width = 380,
            Padding = new Padding(0, 13, 16, 0), WrapContents = false, BackColor = Color.Transparent,
        };
        buttons.Controls.Add(_cancel);
        buttons.Controls.Add(_next);
        buttons.Controls.Add(_back);
        var about = new LinkLabel
        {
            Text = "О программе", AutoSize = true, Location = new Point(24, 22), Font = TextFont,
            LinkColor = Ui.Muted, ActiveLinkColor = Ui.Accent, LinkBehavior = LinkBehavior.HoverUnderline,
        };
        about.LinkClicked += (_, _) => AboutForm.ShowFor(this);
        footer.Controls.Add(buttons);
        footer.Controls.Add(about);
        return footer;
    }

    private static Button FooterButton(string text, bool primary)
    {
        var b = primary ? Ui.Primary(text) : Ui.Secondary(text);
        b.Dock = DockStyle.None;
        b.Font = new Font("Segoe UI", 10.5f, primary ? FontStyle.Bold : FontStyle.Regular);
        b.Size = new Size(116, 38);
        b.Margin = new Padding(8, 0, 0, 0);
        if (!primary)
        {
            b.FlatAppearance.BorderSize = 1;
            b.FlatAppearance.BorderColor = Ui.Line;
            b.BackColor = Color.White;
        }
        return b;
    }

    private static Panel Page() => new() { Dock = DockStyle.Fill, Visible = false };

    private static Label TextLabel(string text) => new()
    {
        Text = text, Dock = DockStyle.Top, Font = TextFont, ForeColor = Color.FromArgb(51, 65, 85), AutoSize = false,
        Height = 24,
    };

    private static Label Paragraph(string text, int height) => new()
    {
        Text = text, Dock = DockStyle.Top, Height = height, Font = TextFont, ForeColor = Color.FromArgb(51, 65, 85),
    };

    private static RadioButton Choice(string text) => new()
    {
        Text = text, Dock = DockStyle.Top, Height = 34, Font = new Font("Segoe UI Semibold", 11.5f), ForeColor = Ink,
    };

    private static Label Hint(string text) => new()
    {
        Text = text, Dock = DockStyle.Top, Height = 42, Font = new Font("Segoe UI", 9.5f), ForeColor = Ui.Muted,
        Padding = new Padding(22, 0, 0, 0),
    };

    // ---- pages ----

    private void BuildWelcome()
    {
        _welcome.Controls.Add(Paragraph("Нажмите «Далее», чтобы продолжить.", 40));
        _welcome.Controls.Add(Paragraph(
            "Преподаватель через сайт olymp.oshsu.kg блокирует компьютеры класса, отправляет сообщения и файлы, " +
            "видит экраны и может управлять любым из них.", 92));
        _welcome.Controls.Add(Paragraph("Мастер установит «Олимп Класс» на этот компьютер.", 40));
    }

    private void BuildLicense()
    {
        var box = new TextBox
        {
            Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Vertical, Dock = DockStyle.Fill,
            Text = AppInfo.License.Replace("\r\n", "\n").Replace("\n", "\r\n"), BackColor = Color.White,
            Font = new Font("Segoe UI", 9.5f), BorderStyle = BorderStyle.FixedSingle, TabStop = false,
        };
        box.Select(0, 0);
        _accept.CheckedChanged += (_, _) => UpdateButtons();
        _license.Controls.Add(box);
        _license.Controls.Add(_accept);
    }

    private void BuildMode()
    {
        _asPupil.Checked = true;
        _mode.Controls.Add(Hint("Управляет компьютерами класса. Вход по логину сайта, права администратора не нужны."));
        _mode.Controls.Add(_asTeacher);
        _mode.Controls.Add(new Panel { Dock = DockStyle.Top, Height = 10 });
        _mode.Controls.Add(Hint("Программа работает в фоне и запускается с Windows. Нужны права администратора."));
        _mode.Controls.Add(_asPupil);
    }

    private void BuildPupil()
    {
        _name.Text = Environment.MachineName;
        _code.KeyPress += (_, e) => { if (!char.IsControl(e.KeyChar) && !char.IsAsciiDigit(e.KeyChar)) e.Handled = true; };
        _code.TextChanged += (_, _) => _error.Text = "";
        _name.TextChanged += (_, _) => _error.Text = "";
        _pupil.Controls.Add(_error);
        _pupil.Controls.Add(Hint("Код и список компьютеров — на сайте в разделе «Мои компьютеры»."));
        _pupil.Controls.Add(_name);
        _pupil.Controls.Add(new Panel { Dock = DockStyle.Top, Height = 12 });
        _pupil.Controls.Add(_code);
    }

    private void BuildTeacher()
    {
        _teacher.Controls.Add(_desktop);
        _teacher.Controls.Add(new Panel { Dock = DockStyle.Top, Height = 8 });
        _teacher.Controls.Add(Paragraph("Ярлык появится в меню «Пуск». Программа обновляется сама.", 30));
        _teacher.Controls.Add(Paragraph("Папка: " + TeacherSetup.Dir, 48));
    }

    private void BuildWorking()
    {
        var bar = new ProgressBar { Style = ProgressBarStyle.Marquee, Dock = DockStyle.Top, Height = 8, MarqueeAnimationSpeed = 25 };
        _working.Controls.Add(bar);
        _working.Controls.Add(new Panel { Dock = DockStyle.Top, Height = 16 });
        _working.Controls.Add(Paragraph("Подождите, это займёт несколько секунд.", 30));
    }

    private void BuildDone()
    {
        _doneText.Height = 96;
        _done.Controls.Add(_launch);
        _done.Controls.Add(_doneText);
    }

    // ---- navigation ----

    private void Go(Step step)
    {
        _step = step;
        _title.Text = step switch
        {
            Step.Welcome => "Вас приветствует мастер установки «Олимп Класс»",
            Step.License => "Лицензионное соглашение",
            Step.Mode => "Как будет работать этот компьютер?",
            Step.Pupil => "Привязка к преподавателю",
            Step.Teacher => "Установка для преподавателя",
            Step.Working => "Установка…",
            _ => "Готово",
        };
        var page = step switch
        {
            Step.Welcome => _welcome,
            Step.License => _license,
            Step.Mode => _mode,
            Step.Pupil => _pupil,
            Step.Teacher => _teacher,
            Step.Working => _working,
            _ => _done,
        };
        foreach (Control c in _body.Controls) c.Visible = ReferenceEquals(c, page);
        _next.Text = step switch
        {
            Step.Pupil or Step.Teacher => "Установить",
            Step.Done => "Готово",
            _ => "Далее",
        };
        _back.Visible = step is Step.License or Step.Mode or Step.Pupil or Step.Teacher;
        _cancel.Visible = step != Step.Done;
        UpdateButtons();
        if (step == Step.Pupil) _code.Focus();
        else _next.Focus();
    }

    private void UpdateButtons()
    {
        _next.Enabled = _step switch
        {
            Step.License => _accept.Checked,
            Step.Working => false,
            _ => true,
        };
        _cancel.Enabled = _step != Step.Working;
    }

    private void Back() => Go(_step switch
    {
        Step.License => Step.Welcome,
        Step.Mode => Step.License,
        _ => Step.Mode,
    });

    private async Task NextAsync()
    {
        switch (_step)
        {
            case Step.Welcome: Go(Step.License); break;
            case Step.License: Go(Step.Mode); break;
            case Step.Mode: Go(_asPupil.Checked ? Step.Pupil : Step.Teacher); break;
            case Step.Pupil: await InstallPupilAsync(); break;
            case Step.Teacher: await InstallTeacherAsync(); break;
            case Step.Done: Finish(); break;
        }
    }

    private async Task InstallPupilAsync()
    {
        string? error = Pairing.Validate(_code.Text, _name.Text, out string code, out string name);
        if (error is not null)
        {
            _error.Text = error;
            return;
        }
        Go(Step.Working);
        var (ok, message) = Elevation.IsElevated()
            ? await InstallHereAsync(code, name)
            : await InstallElevatedAsync(code, name);
        if (message is null || !ok)
        {
            // UAC cancelled (no message) or the site refused: back to the code.
            Go(Step.Pupil);
            _error.Text = message ?? "Нужны права администратора";
            return;
        }
        var (owner, computer) = InstallInfo.Read();
        _doneText.Text = $"Компьютер «{computer}» привязан" + (owner.Length > 0 ? $" к преподавателю {owner}." : ".") +
                         "\r\n\r\nПрограмма работает в фоне и запускается вместе с Windows.";
        _launch.Visible = false;
        Go(Step.Done);
    }

    private async Task InstallTeacherAsync()
    {
        Go(Step.Working);
        bool desktop = _desktop.Checked;
        try
        {
            await Task.Run(() => TeacherSetup.Install(desktop));
        }
        catch (Exception e)
        {
            AppLog.Error("teacher install", e);
            Go(Step.Teacher);
            MessageBox.Show(this, "Не удалось установить: " + e.Message, Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return;
        }
        _installedTeacher = true;
        _doneText.Text = "«Олимп Класс» установлен. Вход через сайт olymp.oshsu.kg: программа откроет его в браузере.";
        _launch.Visible = true;
        Go(Step.Done);
    }

    private void Finish()
    {
        if (_installedTeacher && _launch.Checked)
        {
            try { Process.Start(new ProcessStartInfo(TeacherSetup.Exe) { UseShellExecute = false })?.Dispose(); }
            catch (Exception e) { AppLog.Error("start teacher copy", e); }
        }
        Close();
    }

    // ---- pupil install, the elevated half ----

    private static async Task<(bool, string?)> InstallHereAsync(string code, string name)
    {
        var r = await Task.Run(() => Installer.InstallAsync(code, name, null));
        return (r.Ok, r.Message);
    }

    private static async Task<(bool, string?)> InstallElevatedAsync(string code, string name)
    {
        // The elevated copy may run as another (admin) account, so the answer comes back through a file.
        string result = Path.Combine(Path.GetTempPath(), $"olympklass-{Guid.NewGuid():N}.txt");
        var p = Elevation.RunElevated(["--install", "--code", code, "--name", name, "--result", result]);
        if (p is null) return (false, null);
        using (p)
        {
            await p.WaitForExitAsync();
            string message = "";
            try
            {
                if (File.Exists(result)) message = File.ReadAllText(result).Trim();
                File.Delete(result);
            }
            catch { }
            bool ok = p.ExitCode == Installer.ExitOk;
            if (message.Length == 0) message = ok ? "Готово" : $"Ошибка ({p.ExitCode})";
            return (ok, message);
        }
    }
}
