using System.Diagnostics;
using System.Runtime.InteropServices;

namespace OlympKlass.Teacher;

/// <summary>
/// While the teacher controls a computer: Win, Alt+Tab, Alt+Esc and Ctrl+Esc go to the pupil's computer,
/// not to the teacher's Windows. Only these keys are taken; everything else reaches the window as usual.
/// </summary>
internal sealed class KeyboardHook : IDisposable
{
    private const int WH_KEYBOARD_LL = 13;
    private const int WM_KEYDOWN = 0x100, WM_KEYUP = 0x101, WM_SYSKEYDOWN = 0x104, WM_SYSKEYUP = 0x105;
    private const int LLKHF_EXTENDED = 0x01, LLKHF_ALTDOWN = 0x20, LLKHF_INJECTED = 0x10;
    private const int VK_TAB = 0x09, VK_ESCAPE = 0x1B, VK_LWIN = 0x5B, VK_RWIN = 0x5C, VK_CONTROL = 0x11, VK_MENU = 0x12;

    [StructLayout(LayoutKind.Sequential)]
    private struct KBDLLHOOKSTRUCT
    {
        public int vkCode, scanCode, flags, time;
        public IntPtr dwExtraInfo;
    }

    private delegate IntPtr HookProc(int nCode, IntPtr wParam, IntPtr lParam);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern IntPtr SetWindowsHookEx(int idHook, HookProc lpfn, IntPtr hMod, uint dwThreadId);
    [DllImport("user32.dll")] private static extern bool UnhookWindowsHookEx(IntPtr hhk);
    [DllImport("user32.dll")] private static extern IntPtr CallNextHookEx(IntPtr hhk, int nCode, IntPtr wParam, IntPtr lParam);
    [DllImport("user32.dll")] private static extern short GetAsyncKeyState(int vKey);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] private static extern IntPtr GetModuleHandle(string? name);

    private readonly HookProc _proc;
    private readonly Func<int, bool, bool, bool> _key;
    private readonly IntPtr _hook;
    private readonly HashSet<int> _held = [];

    /// <param name="key">vk, extended, down → true when the key was sent to the pupil and must stop here.</param>
    public KeyboardHook(Func<int, bool, bool, bool> key)
    {
        _key = key;
        _proc = Callback;
        using var module = Process.GetCurrentProcess().MainModule;
        _hook = SetWindowsHookEx(WH_KEYBOARD_LL, _proc, GetModuleHandle(module?.ModuleName), 0);
    }

    private IntPtr Callback(int nCode, IntPtr wParam, IntPtr lParam)
    {
        if (nCode >= 0)
        {
            var k = Marshal.PtrToStructure<KBDLLHOOKSTRUCT>(lParam);
            int msg = (int)wParam;
            bool down = msg is WM_KEYDOWN or WM_SYSKEYDOWN;
            bool up = msg is WM_KEYUP or WM_SYSKEYUP;
            if ((k.flags & LLKHF_INJECTED) == 0 && (down || up) && Wanted(k, down))
            {
                if (down) _held.Add(k.vkCode); else _held.Remove(k.vkCode);
                if (_key(k.vkCode, (k.flags & LLKHF_EXTENDED) != 0, down)) return 1;
            }
        }
        return CallNextHookEx(_hook, nCode, wParam, lParam);
    }

    private bool Wanted(KBDLLHOOKSTRUCT k, bool down)
    {
        if (k.vkCode is VK_LWIN or VK_RWIN) return true;
        // A key that went down through us comes up through us too.
        if (!down && _held.Contains(k.vkCode)) return true;
        bool alt = (k.flags & LLKHF_ALTDOWN) != 0;
        bool ctrl = (GetAsyncKeyState(VK_CONTROL) & 0x8000) != 0;
        return (k.vkCode == VK_TAB && alt) || (k.vkCode == VK_ESCAPE && (alt || ctrl));
    }

    public void Dispose()
    {
        if (_hook != IntPtr.Zero) UnhookWindowsHookEx(_hook);
    }
}
