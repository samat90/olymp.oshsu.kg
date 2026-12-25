using System.Text.Json.Serialization;

namespace OlympKlass.Core.Protocol;

public sealed class PairRequest
{
    [JsonPropertyName("code")] public string Code { get; set; } = "";
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("machine")] public string Machine { get; set; } = "";
    [JsonPropertyName("os")] public string Os { get; set; } = "";
    [JsonPropertyName("version")] public string Version { get; set; } = "";
}

public sealed class PairResponse
{
    [JsonPropertyName("token")] public string Token { get; set; } = "";
    [JsonPropertyName("id")] public int Id { get; set; }
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("owner")] public string Owner { get; set; } = "";
}

public sealed class ErrorResponse
{
    [JsonPropertyName("error")] public string? Error { get; set; }
}

public sealed class PollRequest
{
    [JsonPropertyName("user")] public string User { get; set; } = "";
    [JsonPropertyName("os")] public string Os { get; set; } = "";
    [JsonPropertyName("version")] public string Version { get; set; } = "";
    [JsonPropertyName("lan")] public string Lan { get; set; } = "";
    /// <summary>The network card behind <see cref="Lan"/> and its network, for «Включить» (Wake-on-LAN).</summary>
    [JsonPropertyName("mac")] public string Mac { get; set; } = "";
    [JsonPropertyName("net")] public string Net { get; set; } = "";
    /// <summary>Why the last update failed; sent only when one did.</summary>
    [JsonPropertyName("update_error"), JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public string? UpdateError { get; set; }
    [JsonPropertyName("screen")] public int[] Screen { get; set; } = [0, 0];
    [JsonPropertyName("locked")] public bool Locked { get; set; }
    [JsonPropertyName("done")] public List<int> Done { get; set; } = [];
}

public sealed class LiveInfo
{
    [JsonPropertyName("session")] public string Session { get; set; } = "";
    [JsonPropertyName("fps")] public int Fps { get; set; } = 5;
}

public sealed class PollResponse
{
    [JsonPropertyName("interval")] public int Interval { get; set; } = 15;
    [JsonPropertyName("watched")] public bool Watched { get; set; }
    [JsonPropertyName("thumb")] public int Thumb { get; set; }
    [JsonPropertyName("live")] public LiveInfo? Live { get; set; }
    [JsonPropertyName("locked")] public bool Locked { get; set; }
    [JsonPropertyName("commands")] public List<Command> Commands { get; set; } = [];
    [JsonPropertyName("update")] public UpdateInfo? Update { get; set; }
    /// <summary>Offers of a direct link from teachers' programs or pages (PROTOCOL.md, «Direct link»).</summary>
    [JsonPropertyName("rtc")] public List<RtcOffer> Rtc { get; set; } = [];
}

public sealed class RtcOffer
{
    [JsonPropertyName("id")] public string Id { get; set; } = "";
    [JsonPropertyName("sdp")] public string Sdp { get; set; } = "";
}

/// <summary>A newer program than the one that polled: where to get it and its SHA-256.</summary>
public sealed class UpdateInfo
{
    [JsonPropertyName("version")] public string Version { get; set; } = "";
    [JsonPropertyName("url")] public string Url { get; set; } = "";
    [JsonPropertyName("sha256")] public string Sha256 { get; set; } = "";
    [JsonPropertyName("size")] public long Size { get; set; }
}

public static class CommandKinds
{
    public const string Message = "message";
    public const string Clipboard = "clipboard";
    public const string File = "file";
    /// <summary>mode: shutdown | restart.</summary>
    public const string Power = "power";
    /// <summary>Send magic packets for macs into net: a neighbour that is off asked to be turned on.</summary>
    public const string Wake = "wake";
}

public sealed class Command
{
    [JsonPropertyName("id")] public int Id { get; set; }
    [JsonPropertyName("kind")] public string Kind { get; set; } = "";
    [JsonPropertyName("text")] public string? Text { get; set; }
    [JsonPropertyName("full")] public bool Full { get; set; }
    [JsonPropertyName("file")] public int File { get; set; }
    [JsonPropertyName("name")] public string? Name { get; set; }
    [JsonPropertyName("size")] public long Size { get; set; }
    [JsonPropertyName("mode")] public string? Mode { get; set; }
    [JsonPropertyName("macs")] public List<string>? Macs { get; set; }
    [JsonPropertyName("net")] public string? Net { get; set; }
}

public sealed class FrameResponse
{
    // Only an explicit false ends the session.
    [JsonPropertyName("live")] public bool Live { get; set; } = true;
    [JsonPropertyName("key")] public bool Key { get; set; }
    [JsonPropertyName("events")] public List<InputEvent> Events { get; set; } = [];
}
