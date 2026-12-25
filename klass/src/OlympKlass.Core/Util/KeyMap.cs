namespace OlympKlass.Core.Util;

/// <summary>Browser KeyboardEvent.code → Windows virtual-key code, with the "extended key" flag SendInput needs.</summary>
public static class KeyMap
{
    public readonly record struct Key(ushort Vk, bool Extended);

    private static readonly Dictionary<string, Key> Map = Build();

    public static int Count => Map.Count;

    public static bool TryGet(string? code, out Key key)
    {
        if (code is not null && Map.TryGetValue(code, out key)) return true;
        key = default;
        return false;
    }

    private static readonly Dictionary<(ushort, bool), string> Reverse = BuildReverse();

    /// <summary>The teacher's program: a Windows virtual key back to the browser's code the pupil's side expects.</summary>
    public static string? CodeFor(int vk, bool extended)
    {
        if (Reverse.TryGetValue(((ushort)vk, extended), out var code)) return code;
        return Reverse.TryGetValue(((ushort)vk, !extended), out code) ? code : null;
    }

    private static Dictionary<(ushort, bool), string> BuildReverse()
    {
        var r = new Dictionary<(ushort, bool), string>();
        foreach (var (code, key) in Map)
        {
            if (code.StartsWith("OS", StringComparison.Ordinal)) continue;
            r.TryAdd((key.Vk, key.Extended), code);
        }
        // Generic Shift/Ctrl/Alt from some keyboards: the left one.
        r.TryAdd((0x10, false), "ShiftLeft");
        r.TryAdd((0x11, false), "ControlLeft");
        r.TryAdd((0x12, false), "AltLeft");
        return r;
    }

    private static Dictionary<string, Key> Build()
    {
        var m = new Dictionary<string, Key>(StringComparer.Ordinal);
        void N(string code, int vk) => m[code] = new Key((ushort)vk, false);
        void E(string code, int vk) => m[code] = new Key((ushort)vk, true);

        for (char c = 'A'; c <= 'Z'; c++) N("Key" + c, c);
        for (int d = 0; d <= 9; d++) N("Digit" + d, 0x30 + d);
        for (int f = 1; f <= 24; f++) N("F" + f, 0x6F + f);
        for (int d = 0; d <= 9; d++) N("Numpad" + d, 0x60 + d);

        E("ArrowLeft", 0x25); E("ArrowUp", 0x26); E("ArrowRight", 0x27); E("ArrowDown", 0x28);
        N("Enter", 0x0D); N("Escape", 0x1B); N("Backspace", 0x08); N("Tab", 0x09); N("Space", 0x20);
        N("ShiftLeft", 0xA0); N("ShiftRight", 0xA1);
        N("ControlLeft", 0xA2); E("ControlRight", 0xA3);
        N("AltLeft", 0xA4); E("AltRight", 0xA5);
        E("MetaLeft", 0x5B); E("MetaRight", 0x5C);
        E("OSLeft", 0x5B); E("OSRight", 0x5C);
        E("ContextMenu", 0x5D);
        E("Insert", 0x2D); E("Delete", 0x2E); E("Home", 0x24); E("End", 0x23);
        E("PageUp", 0x21); E("PageDown", 0x22);
        N("CapsLock", 0x14); E("NumLock", 0x90); N("ScrollLock", 0x91); N("Pause", 0x13); E("PrintScreen", 0x2C);

        N("Minus", 0xBD); N("Equal", 0xBB); N("BracketLeft", 0xDB); N("BracketRight", 0xDD);
        N("Backslash", 0xDC); N("Semicolon", 0xBA); N("Quote", 0xDE); N("Comma", 0xBC);
        N("Period", 0xBE); N("Slash", 0xBF); N("Backquote", 0xC0); N("IntlBackslash", 0xE2);

        N("NumpadMultiply", 0x6A); N("NumpadAdd", 0x6B); N("NumpadSubtract", 0x6D);
        N("NumpadDecimal", 0x6E); E("NumpadDivide", 0x6F); E("NumpadEnter", 0x0D);
        return m;
    }
}
