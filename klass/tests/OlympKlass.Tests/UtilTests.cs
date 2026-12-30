using System.Net;
using System.Text.Json;
using OlympKlass.Core.Ipc;
using OlympKlass.Core.Protocol;
using OlympKlass.Core.Util;

namespace OlympKlass.Tests;

public class KeyMapTests
{
    [Theory]
    [InlineData("KeyA", 0x41, false)]
    [InlineData("KeyZ", 0x5A, false)]
    [InlineData("Digit0", 0x30, false)]
    [InlineData("Digit9", 0x39, false)]
    [InlineData("F1", 0x70, false)]
    [InlineData("F12", 0x7B, false)]
    [InlineData("ArrowLeft", 0x25, true)]
    [InlineData("ArrowDown", 0x28, true)]
    [InlineData("Enter", 0x0D, false)]
    [InlineData("NumpadEnter", 0x0D, true)]
    [InlineData("Escape", 0x1B, false)]
    [InlineData("Backspace", 0x08, false)]
    [InlineData("Tab", 0x09, false)]
    [InlineData("Space", 0x20, false)]
    [InlineData("ShiftLeft", 0xA0, false)]
    [InlineData("ShiftRight", 0xA1, false)]
    [InlineData("ControlLeft", 0xA2, false)]
    [InlineData("ControlRight", 0xA3, true)]
    [InlineData("AltLeft", 0xA4, false)]
    [InlineData("AltRight", 0xA5, true)]
    [InlineData("MetaLeft", 0x5B, true)]
    [InlineData("MetaRight", 0x5C, true)]
    [InlineData("Delete", 0x2E, true)]
    [InlineData("Insert", 0x2D, true)]
    [InlineData("Home", 0x24, true)]
    [InlineData("End", 0x23, true)]
    [InlineData("PageUp", 0x21, true)]
    [InlineData("PageDown", 0x22, true)]
    [InlineData("CapsLock", 0x14, false)]
    [InlineData("Minus", 0xBD, false)]
    [InlineData("Equal", 0xBB, false)]
    [InlineData("BracketLeft", 0xDB, false)]
    [InlineData("BracketRight", 0xDD, false)]
    [InlineData("Backslash", 0xDC, false)]
    [InlineData("Semicolon", 0xBA, false)]
    [InlineData("Quote", 0xDE, false)]
    [InlineData("Comma", 0xBC, false)]
    [InlineData("Period", 0xBE, false)]
    [InlineData("Slash", 0xBF, false)]
    [InlineData("Backquote", 0xC0, false)]
    [InlineData("Numpad0", 0x60, false)]
    [InlineData("Numpad9", 0x69, false)]
    [InlineData("NumpadAdd", 0x6B, false)]
    [InlineData("NumpadDivide", 0x6F, true)]
    public void Maps_codes(string code, int vk, bool extended)
    {
        Assert.True(KeyMap.TryGet(code, out var key));
        Assert.Equal(vk, key.Vk);
        Assert.Equal(extended, key.Extended);
    }

    [Theory]
    [InlineData("")]
    [InlineData(null)]
    [InlineData("keya")]
    [InlineData("Fn")]
    public void Unknown_codes_are_rejected(string? code)
    {
        Assert.False(KeyMap.TryGet(code, out _));
    }

    [Fact]
    public void Table_has_all_letters_digits_and_function_keys()
    {
        for (char c = 'A'; c <= 'Z'; c++) Assert.True(KeyMap.TryGet("Key" + c, out _));
        for (int i = 1; i <= 12; i++) Assert.True(KeyMap.TryGet("F" + i, out _));
        Assert.True(KeyMap.Count > 100);
    }
}

public class InputMathTests
{
    [Theory]
    [InlineData(0, 1920, 0)]
    [InlineData(1919, 1920, 65535)]
    [InlineData(5000, 1920, 65535)]
    [InlineData(-5, 1920, 0)]
    [InlineData(540, 1081, 32768)]
    public void Normalizes(int px, int size, int expected)
    {
        Assert.Equal(expected, InputMath.ToAbsolute(px, size));
    }
}

public class InputEventJsonTests
{
    [Fact]
    public void Round_trips_every_kind()
    {
        var events = new List<InputEvent>
        {
            InputEvent.Move(1, 2), InputEvent.Down(1), InputEvent.Up(2), InputEvent.Wheel(-120),
            InputEvent.Key("KeyQ", true), InputEvent.Key("KeyQ", false), InputEvent.TypeText("ы\"\n"), InputEvent.Cad(),
        };
        string json = Json.Serialize(events);
        Assert.Contains("\"t\":\"move\"", json);
        Assert.Contains("{\"t\":\"key\",\"k\":\"KeyQ\",\"d\":true}", json);
        var back = Json.Deserialize<List<InputEvent>>(json)!;
        Assert.Equal(events.Count, back.Count);
        for (int i = 0; i < events.Count; i++)
        {
            Assert.Equal(events[i].Type, back[i].Type);
            Assert.Equal(events[i].X, back[i].X);
            Assert.Equal(events[i].Y, back[i].Y);
            Assert.Equal(events[i].Button, back[i].Button);
            Assert.Equal(events[i].WheelDelta, back[i].WheelDelta);
            Assert.Equal(events[i].Code, back[i].Code);
            Assert.Equal(events[i].Pressed, back[i].Pressed);
            Assert.Equal(events[i].Text, back[i].Text);
        }
    }

    [Fact]
    public void Tolerates_odd_values()
    {
        var e = Json.Deserialize<List<InputEvent>>("""[{"t":"move","x":10.6,"y":"bad"},{"x":1},{"t":"key","k":"KeyA","d":1}, 5]""")!;
        Assert.Equal(11, e[0].X);
        Assert.Equal(0, e[0].Y);
        Assert.Equal(InputEventType.Unknown, e[1].Type);
        Assert.True(e[2].Pressed);
        Assert.Equal(InputEventType.Unknown, e[3].Type);
    }
}

public class FileNamesTests
{
    [Theory]
    [InlineData("задание.docx", "задание.docx")]
    [InlineData("a<b>c:d\"e|f?g*h.txt", "a_b_c_d_e_f_g_h.txt")]
    [InlineData("..\\..\\Windows\\evil.exe", "evil.exe")]
    [InlineData("../etc/passwd", "passwd")]
    [InlineData("  name.txt  ", "name.txt")]
    [InlineData("trailing...", "trailing")]
    [InlineData("", "файл")]
    [InlineData(null, "файл")]
    [InlineData("...", "файл")]
    [InlineData("CON", "_CON")]
    [InlineData("nul.txt", "_nul.txt")]
    [InlineData("com1.tar.gz", "_com1.tar.gz")]
    [InlineData("console.txt", "console.txt")]
    [InlineData("tab\there.txt", "tab_here.txt")]
    public void Sanitizes(string? input, string expected)
    {
        Assert.Equal(expected, FileNames.Sanitize(input));
    }

    [Fact]
    public void Long_names_keep_extension()
    {
        string s = FileNames.Sanitize(new string('a', 300) + ".pdf");
        Assert.Equal(FileNames.MaxLength, s.Length);
        Assert.EndsWith(".pdf", s);
    }

    [Fact]
    public void Unique_adds_counter_before_extension()
    {
        var existing = new HashSet<string> { "a.txt", "a (2).txt", "noext", "x.tar.gz" };
        Assert.Equal("b.txt", FileNames.Unique("b.txt", existing.Contains));
        Assert.Equal("a (3).txt", FileNames.Unique("a.txt", existing.Contains));
        Assert.Equal("noext (2)", FileNames.Unique("noext", existing.Contains));
        Assert.Equal("x.tar (2).gz", FileNames.Unique("x.tar.gz", existing.Contains));
    }

    [Fact]
    public void UniquePath_uses_the_disk()
    {
        string dir = Path.Combine(Path.GetTempPath(), "ok-files-" + Guid.NewGuid());
        Directory.CreateDirectory(dir);
        try
        {
            string p1 = FileNames.UniquePath(dir, "задание.docx");
            Assert.Equal(Path.Combine(dir, "задание.docx"), p1);
            File.WriteAllText(p1, "1");
            string p2 = FileNames.UniquePath(dir, "задание.docx");
            Assert.Equal(Path.Combine(dir, "задание (2).docx"), p2);
            File.WriteAllText(p2, "2");
            Assert.Equal(Path.Combine(dir, "задание (3).docx"), FileNames.UniquePath(dir, "задание.docx"));
        }
        finally { Directory.Delete(dir, true); }
    }
}

public class PairingTests
{
    [Theory]
    [InlineData("123456", "ПК-01", null)]
    [InlineData(" 123456 ", " ПК-01 ", null)]
    [InlineData("12345", "ПК", Pairing.CodeError)]
    [InlineData("1234567", "ПК", Pairing.CodeError)]
    [InlineData("12a456", "ПК", Pairing.CodeError)]
    [InlineData("１２３４５６", "ПК", Pairing.CodeError)] // full-width digits
    [InlineData("", "ПК", Pairing.CodeError)]
    [InlineData(null, "ПК", Pairing.CodeError)]
    [InlineData("123456", "", Pairing.NameError)]
    [InlineData("123456", "   ", Pairing.NameError)]
    [InlineData("123456", null, Pairing.NameError)]
    [InlineData("123456", "a\tb", Pairing.NameError)]
    public void Validates(string? code, string? name, string? error)
    {
        Assert.Equal(error, Pairing.Validate(code, name, out _, out _));
    }

    [Fact]
    public void Trims_and_limits_name_length()
    {
        Assert.Null(Pairing.Validate("000000", "  " + new string('x', 64) + "  ", out var c, out var n));
        Assert.Equal("000000", c);
        Assert.Equal(64, n.Length);
        Assert.Equal(Pairing.NameError, Pairing.Validate("000000", new string('x', 65), out _, out _));
    }
}

public class CommandLineTests
{
    [Fact]
    public void Parses_modes()
    {
        Assert.Equal(LaunchMode.Interactive, CommandLine.Parse([]).Mode);
        Assert.Equal(LaunchMode.Service, CommandLine.Parse(["--service"]).Mode);
        Assert.Equal(LaunchMode.Helper, CommandLine.Parse(["--helper"]).Mode);
        Assert.Equal(LaunchMode.Uninstall, CommandLine.Parse(["--uninstall"]).Mode);
        Assert.Equal(LaunchMode.Interactive, CommandLine.Parse(["--whatever"]).Mode);
    }

    [Fact]
    public void Parses_install()
    {
        var o = CommandLine.Parse(["--install", "--code", "123456", "--name", "ПК 01", "--result", @"C:\t\r.txt"]);
        Assert.Equal(LaunchMode.Install, o.Mode);
        Assert.Equal("123456", o.Code);
        Assert.Equal("ПК 01", o.Name);
        Assert.Equal(@"C:\t\r.txt", o.ResultPath);
        Assert.Null(o.Server);
    }

    [Fact]
    public void Parses_silent_student()
    {
        var o = CommandLine.Parse(["/student", "CODE=123456", "NAME=PC-01"]);
        Assert.Equal(LaunchMode.SilentStudent, o.Mode);
        Assert.Equal("123456", o.Code);
        Assert.Equal("PC-01", o.Name);

        var o2 = CommandLine.Parse(["/STUDENT", "code=654321"]);
        Assert.Equal("654321", o2.Code);
        Assert.Null(o2.Name);
    }

    [Theory]
    [InlineData("plain", "plain")]
    [InlineData("two words", "\"two words\"")]
    [InlineData("", "\"\"")]
    [InlineData("say \"hi\"", "\"say \\\"hi\\\"\"")]
    [InlineData(@"C:\Program Files\", "\"C:\\Program Files\\\\\"")]
    public void Quotes_arguments(string arg, string expected)
    {
        Assert.Equal(expected, CommandLine.Quote(arg));
    }
}

public class OsInfoTests
{
    [Theory]
    [InlineData("Windows 10 Pro", "23H2", 22631, "Windows 11 Pro 23H2")]
    [InlineData("Windows 10 Pro", "22H2", 19045, "Windows 10 Pro 22H2")]
    [InlineData("Windows 10 Education", "", 26100, "Windows 11 Education")]
    [InlineData(null, null, 0, "Windows")]
    public void Composes_name(string? product, string? display, int build, string expected)
    {
        Assert.Equal(expected, OsInfo.Compose(product, display, build));
    }

    [Fact]
    public void Picks_lan_address()
    {
        var list = new[]
        {
            new NetInterface(true, true, false, [IPAddress.Loopback]),
            new NetInterface(false, false, true, [IPAddress.Parse("10.0.0.5")]),
            new NetInterface(true, false, false, [IPAddress.Parse("172.16.0.2")]),
            new NetInterface(true, false, true, [IPAddress.Parse("fe80::1"), IPAddress.Parse("169.254.3.4"), IPAddress.Parse("192.168.1.23")]),
            new NetInterface(true, false, true, [IPAddress.Parse("192.168.2.2")]),
        };
        Assert.Equal("192.168.1.23", LanAddress.Pick(list));
        Assert.Equal("", LanAddress.Pick([]));
    }
}

public class RotatingLogTests
{
    [Fact]
    public void Rotates_past_the_limit()
    {
        string dir = Path.Combine(Path.GetTempPath(), "ok-log-" + Guid.NewGuid());
        Directory.CreateDirectory(dir);
        try
        {
            var log = new RotatingLog(Path.Combine(dir, "log.txt"), maxBytes: 200)
            {
                Clock = () => new DateTime(2026, 12, 24, 10, 0, 0),
            };
            Assert.Equal(Path.Combine(dir, "log.1.txt"), log.OldPath);
            for (int i = 0; i < 10; i++) log.Write("line " + i + new string('.', 20));
            Assert.True(File.Exists(log.OldPath));
            Assert.True(new FileInfo(log.Path).Length <= 200);
            Assert.StartsWith("2026-12-24 10:00:00 line", File.ReadAllText(log.Path));
            Assert.Contains("line 9", File.ReadAllText(log.Path));
        }
        finally { Directory.Delete(dir, true); }
    }
}

public class IpcFramingTests
{
    [Fact]
    public async Task Round_trips_messages_with_payload()
    {
        using var ms = new MemoryStream();
        var a = new IpcMessage { Type = IpcTypes.Message, Id = 3, Text = "Тест", Full = true };
        var b = new IpcMessage { Type = IpcTypes.Reply, Id = 4, Width = 1920, Height = 1080, Count = 2, Payload = [1, 2, 3, 4, 5] };
        var c = new IpcMessage { Type = IpcTypes.Input, Events = [InputEvent.Move(5, 6), InputEvent.Key("Enter", true)] };
        await IpcFraming.WriteAsync(ms, a);
        await IpcFraming.WriteAsync(ms, b);
        await IpcFraming.WriteAsync(ms, c);
        ms.Position = 0;

        var ra = await IpcFraming.ReadAsync(ms);
        var rb = await IpcFraming.ReadAsync(ms);
        var rc = await IpcFraming.ReadAsync(ms);
        Assert.Null(await IpcFraming.ReadAsync(ms));

        Assert.Equal("Тест", ra!.Text);
        Assert.True(ra.Full);
        Assert.Empty(ra.Payload);
        Assert.Equal(new byte[] { 1, 2, 3, 4, 5 }, rb!.Payload);
        Assert.Equal((1920, 1080, 2), (rb.Width, rb.Height, rb.Count));
        Assert.Equal(2, rc!.Events!.Count);
        Assert.Equal("Enter", rc.Events[1].Code);
    }

    [Fact]
    public async Task Truncated_stream_throws()
    {
        using var ms = new MemoryStream();
        await IpcFraming.WriteAsync(ms, new IpcMessage { Type = "x", Payload = [1, 2, 3] });
        var cut = new MemoryStream(ms.ToArray()[..^1]);
        await Assert.ThrowsAsync<EndOfStreamException>(() => IpcFraming.ReadAsync(cut));
    }

    [Fact]
    public async Task Absurd_length_is_rejected()
    {
        var ms = new MemoryStream([0xFF, 0xFF, 0xFF, 0x7F]);
        await Assert.ThrowsAsync<InvalidDataException>(() => IpcFraming.ReadAsync(ms));
    }

    [Fact]
    public void Message_json_uses_short_names()
    {
        string json = Json.Serialize(new IpcMessage { Type = "lock", On = true });
        using var doc = JsonDocument.Parse(json);
        Assert.True(doc.RootElement.GetProperty("on").GetBoolean());
        Assert.Equal("lock", doc.RootElement.GetProperty("type").GetString());
    }
}
