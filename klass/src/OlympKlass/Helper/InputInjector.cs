using System.Runtime.InteropServices;
using OlympKlass.Core.Protocol;
using OlympKlass.Core.Util;
using OlympKlass.Win;

namespace OlympKlass.Helper;

/// <summary>Replays the viewer's events through SendInput. Coordinates are pixels of the primary screen.</summary>
internal static class InputInjector
{
    private static readonly int Size = Marshal.SizeOf<Native.INPUT>();

    public static void Apply(IEnumerable<InputEvent> events)
    {
        var (w, h) = ScreenGrabber.PrimarySize();
        var list = new List<Native.INPUT>();
        foreach (var e in events)
        {
            switch (e.Type)
            {
                case InputEventType.Move:
                    list.Add(Mouse(Native.MOUSEEVENTF_MOVE | Native.MOUSEEVENTF_ABSOLUTE,
                        InputMath.ToAbsolute(e.X, w), InputMath.ToAbsolute(e.Y, h), 0));
                    break;
                case InputEventType.Down:
                case InputEventType.Up:
                    list.Add(Mouse(ButtonFlag(e.Button, e.Type == InputEventType.Down), 0, 0, 0));
                    break;
                case InputEventType.Wheel:
                    list.Add(Mouse(Native.MOUSEEVENTF_WHEEL, 0, 0, unchecked((uint)e.WheelDelta)));
                    break;
                case InputEventType.Key:
                    if (KeyMap.TryGet(e.Code, out var key))
                    {
                        uint flags = (e.Pressed ? 0 : Native.KEYEVENTF_KEYUP) | (key.Extended ? Native.KEYEVENTF_EXTENDEDKEY : 0);
                        ushort scan = (ushort)Native.MapVirtualKey(key.Vk, Native.MAPVK_VK_TO_VSC);
                        list.Add(Keyboard(key.Vk, scan, flags));
                    }
                    break;
                case InputEventType.Text:
                    foreach (char c in e.Text)
                    {
                        list.Add(Keyboard(0, c, Native.KEYEVENTF_UNICODE));
                        list.Add(Keyboard(0, c, Native.KEYEVENTF_UNICODE | Native.KEYEVENTF_KEYUP));
                    }
                    break;
            }
        }
        if (list.Count > 0) Native.SendInput((uint)list.Count, list.ToArray(), Size);
    }

    private static uint ButtonFlag(int button, bool down) => button switch
    {
        1 => down ? Native.MOUSEEVENTF_MIDDLEDOWN : Native.MOUSEEVENTF_MIDDLEUP,
        2 => down ? Native.MOUSEEVENTF_RIGHTDOWN : Native.MOUSEEVENTF_RIGHTUP,
        _ => down ? Native.MOUSEEVENTF_LEFTDOWN : Native.MOUSEEVENTF_LEFTUP,
    };

    private static Native.INPUT Mouse(uint flags, int dx, int dy, uint data) => new()
    {
        type = Native.INPUT_MOUSE,
        u = new Native.InputUnion { mi = new Native.MOUSEINPUT { dx = dx, dy = dy, mouseData = data, dwFlags = flags } },
    };

    private static Native.INPUT Keyboard(ushort vk, ushort scan, uint flags) => new()
    {
        type = Native.INPUT_KEYBOARD,
        u = new Native.InputUnion { ki = new Native.KEYBDINPUT { wVk = vk, wScan = scan, dwFlags = flags } },
    };
}
