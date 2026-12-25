using System.Runtime.InteropServices;
using Microsoft.Win32;
using OlympKlass.Win;

namespace OlympKlass.Helper;

/// <summary>Covers every monitor with a topmost form and swallows the pupil's keystrokes while locked.</summary>
internal sealed class LockScreen : IDisposable
{
    private readonly List<LockForm> _forms = [];
    private readonly System.Windows.Forms.Timer _timer = new() { Interval = 500 };
    private readonly Native.LowLevelKeyboardProc _proc;
    private IntPtr _hook;

    public LockScreen()
    {
        _proc = HookProc;
        _timer.Tick += (_, _) => Reassert();
        SystemEvents.DisplaySettingsChanged += OnDisplayChanged;
    }

    public bool IsLocked { get; private set; }
    public event Action? Changed;

    public void Set(bool locked)
    {
        if (locked == IsLocked) return;
        IsLocked = locked;
        if (locked)
        {
            ShowForms();
            _hook = Native.SetWindowsHookEx(Native.WH_KEYBOARD_LL, _proc, Native.GetModuleHandle(null), 0);
            _timer.Start();
        }
        else
        {
            _timer.Stop();
            if (_hook != IntPtr.Zero) Native.UnhookWindowsHookEx(_hook);
            _hook = IntPtr.Zero;
            CloseForms();
        }
        Changed?.Invoke();
    }

    private void ShowForms()
    {
        foreach (var screen in Screen.AllScreens)
        {
            var f = new LockForm(screen.Bounds);
            _forms.Add(f);
            f.Show();
        }
        _forms.FirstOrDefault()?.Activate();
    }

    private void CloseForms()
    {
        foreach (var f in _forms)
        {
            f.AllowClose = true;
            f.Close();
            f.Dispose();
        }
        _forms.Clear();
    }

    private void Reassert()
    {
        foreach (var f in _forms)
        {
            if (f.IsDisposed) continue;
            Native.SetWindowPos(f.Handle, Native.HWND_TOPMOST, 0, 0, 0, 0,
                Native.SWP_NOMOVE | Native.SWP_NOSIZE | Native.SWP_SHOWWINDOW);
        }
        if (_forms.Count > 0 && !_forms.Any(f => f.ContainsFocus))
            Native.SetForegroundWindow(_forms[0].Handle);
    }

    private void OnDisplayChanged(object? sender, EventArgs e)
    {
        if (!IsLocked) return;
        // Monitors came or went: rebuild the covers.
        CloseForms();
        ShowForms();
    }

    /// <summary>
    /// Swallows every real keystroke while locked (Win, Alt+Tab, Alt+Esc, Ctrl+Esc, Alt+F4 and the rest).
    /// Injected keys pass so the teacher can still type during live control. Ctrl+Alt+Del cannot be hooked.
    /// </summary>
    private IntPtr HookProc(int code, IntPtr wParam, IntPtr lParam)
    {
        if (code >= 0 && IsLocked)
        {
            var k = Marshal.PtrToStructure<Native.KBDLLHOOKSTRUCT>(lParam);
            if ((k.flags & Native.LLKHF_INJECTED) == 0) return 1;
        }
        return Native.CallNextHookEx(_hook, code, wParam, lParam);
    }

    public void Dispose()
    {
        SystemEvents.DisplaySettingsChanged -= OnDisplayChanged;
        Set(false);
        _timer.Dispose();
    }

    private sealed class LockForm : Form
    {
        public bool AllowClose;

        public LockForm(Rectangle bounds)
        {
            FormBorderStyle = FormBorderStyle.None;
            StartPosition = FormStartPosition.Manual;
            Bounds = bounds;
            TopMost = true;
            ShowInTaskbar = false;
            BackColor = Color.FromArgb(15, 31, 51);
            Text = "Олимп Класс";
            Icon = AppIcon.Get();
            // Icon, the words and a line under them, in the middle of the screen.
            var box = new TableLayoutPanel { ColumnCount = 1, RowCount = 4, AutoSize = true, BackColor = Color.Transparent };
            var logo = new PictureBox { Image = AppIcon.Image(112), Size = new Size(112, 112), Anchor = AnchorStyles.None, Margin = new Padding(0, 0, 0, 28) };
            var title = new Label
            {
                Text = "Компьютер заблокирован", AutoSize = true, Anchor = AnchorStyles.None, ForeColor = Color.White,
                Font = new Font("Segoe UI Semibold", 30f), Margin = new Padding(0, 0, 0, 14),
            };
            var gold = new Panel { Size = new Size(72, 4), BackColor = Color.FromArgb(245, 179, 1), Anchor = AnchorStyles.None, Margin = new Padding(0, 0, 0, 18) };
            var note = new Label
            {
                Text = "Преподаватель разблокирует его, когда будет нужно", AutoSize = true, Anchor = AnchorStyles.None,
                ForeColor = Color.FromArgb(180, 196, 216), Font = new Font("Segoe UI", 14f),
            };
            box.Controls.Add(logo, 0, 0);
            box.Controls.Add(title, 0, 1);
            box.Controls.Add(gold, 0, 2);
            box.Controls.Add(note, 0, 3);
            Controls.Add(box);
            void Center() => box.Location = new Point((ClientSize.Width - box.Width) / 2, (ClientSize.Height - box.Height) / 2 - 30);
            Layout += (_, _) => Center();
            box.SizeChanged += (_, _) => Center();
        }

        protected override CreateParams CreateParams
        {
            get
            {
                var cp = base.CreateParams;
                cp.ExStyle |= Native.WS_EX_TOOLWINDOW | Native.WS_EX_TOPMOST;
                return cp;
            }
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            if (!AllowClose) e.Cancel = true;
            base.OnFormClosing(e);
        }
    }
}
