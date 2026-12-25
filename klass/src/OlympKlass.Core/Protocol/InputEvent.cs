using System.Text.Json;
using System.Text.Json.Serialization;

namespace OlympKlass.Core.Protocol;

public enum InputEventType { Unknown, Move, Down, Up, Wheel, Key, Text, Cad }

/// <summary>One input event from the viewer. "d" means a wheel delta or a key state depending on the type,
/// so the event has its own converter.</summary>
[JsonConverter(typeof(InputEventConverter))]
public sealed class InputEvent
{
    public InputEventType Type { get; init; }
    public string RawType { get; init; } = "";
    public int X { get; init; }
    public int Y { get; init; }
    public int Button { get; init; }
    public int WheelDelta { get; init; }
    public string Code { get; init; } = "";
    public bool Pressed { get; init; }
    public string Text { get; init; } = "";

    public static InputEvent Move(int x, int y) => new() { Type = InputEventType.Move, RawType = "move", X = x, Y = y };
    public static InputEvent Down(int b) => new() { Type = InputEventType.Down, RawType = "down", Button = b };
    public static InputEvent Up(int b) => new() { Type = InputEventType.Up, RawType = "up", Button = b };
    public static InputEvent Wheel(int d) => new() { Type = InputEventType.Wheel, RawType = "wheel", WheelDelta = d };
    public static InputEvent Key(string code, bool pressed) => new() { Type = InputEventType.Key, RawType = "key", Code = code, Pressed = pressed };
    public static InputEvent TypeText(string s) => new() { Type = InputEventType.Text, RawType = "text", Text = s };
    public static InputEvent Cad() => new() { Type = InputEventType.Cad, RawType = "cad" };

    public static InputEventType ParseType(string? t) => t switch
    {
        "move" => InputEventType.Move,
        "down" => InputEventType.Down,
        "up" => InputEventType.Up,
        "wheel" => InputEventType.Wheel,
        "key" => InputEventType.Key,
        "text" => InputEventType.Text,
        "cad" => InputEventType.Cad,
        _ => InputEventType.Unknown,
    };
}

public sealed class InputEventConverter : JsonConverter<InputEvent>
{
    public override InputEvent Read(ref Utf8JsonReader reader, Type typeToConvert, JsonSerializerOptions options)
    {
        using var doc = JsonDocument.ParseValue(ref reader);
        return FromElement(doc.RootElement);
    }

    public static InputEvent FromElement(JsonElement e)
    {
        if (e.ValueKind != JsonValueKind.Object)
            return new InputEvent { Type = InputEventType.Unknown };
        string raw = GetString(e, "t");
        var type = InputEvent.ParseType(raw);
        return type switch
        {
            InputEventType.Move => new InputEvent { Type = type, RawType = raw, X = GetInt(e, "x"), Y = GetInt(e, "y") },
            InputEventType.Down or InputEventType.Up => new InputEvent { Type = type, RawType = raw, Button = GetInt(e, "b") },
            InputEventType.Wheel => new InputEvent { Type = type, RawType = raw, WheelDelta = GetInt(e, "d") },
            InputEventType.Key => new InputEvent { Type = type, RawType = raw, Code = GetString(e, "k"), Pressed = GetBool(e, "d") },
            InputEventType.Text => new InputEvent { Type = type, RawType = raw, Text = GetString(e, "s") },
            InputEventType.Cad => new InputEvent { Type = type, RawType = raw },
            _ => new InputEvent { Type = InputEventType.Unknown, RawType = raw },
        };
    }

    public override void Write(Utf8JsonWriter w, InputEvent ev, JsonSerializerOptions options)
    {
        w.WriteStartObject();
        w.WriteString("t", ev.RawType.Length > 0 ? ev.RawType : ev.Type.ToString().ToLowerInvariant());
        switch (ev.Type)
        {
            case InputEventType.Move: w.WriteNumber("x", ev.X); w.WriteNumber("y", ev.Y); break;
            case InputEventType.Down:
            case InputEventType.Up: w.WriteNumber("b", ev.Button); break;
            case InputEventType.Wheel: w.WriteNumber("d", ev.WheelDelta); break;
            case InputEventType.Key: w.WriteString("k", ev.Code); w.WriteBoolean("d", ev.Pressed); break;
            case InputEventType.Text: w.WriteString("s", ev.Text); break;
        }
        w.WriteEndObject();
    }

    private static string GetString(JsonElement e, string name) =>
        e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() ?? "" : "";

    private static int GetInt(JsonElement e, string name)
    {
        if (!e.TryGetProperty(name, out var v)) return 0;
        if (v.ValueKind != JsonValueKind.Number) return 0;
        if (v.TryGetInt32(out int i)) return i;
        // Viewers may send fractional coordinates.
        double d = v.GetDouble();
        return (int)Math.Clamp(Math.Round(d), int.MinValue, int.MaxValue);
    }

    private static bool GetBool(JsonElement e, string name)
    {
        if (!e.TryGetProperty(name, out var v)) return false;
        return v.ValueKind switch
        {
            JsonValueKind.True => true,
            JsonValueKind.Number => v.TryGetInt32(out int i) && i != 0,
            _ => false,
        };
    }
}
