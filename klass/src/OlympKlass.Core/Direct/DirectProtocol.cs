using System.Buffers.Binary;
using System.Text.Json;
using System.Text.Json.Serialization;
using OlympKlass.Core.Protocol;
using OlympKlass.Core.Screen;

namespace OlympKlass.Core.Direct;

/// <summary>
/// The direct link between the teacher's page and a pupil's computer inside one school network (PROTOCOL.md,
/// «Direct link»): a WebRTC data channel named "pc". The site only passes the offer and the answer; screens,
/// thumbnails, input and files then go over the local network.
///
/// Text messages are JSON with "t". Binary messages start with a type byte:
/// 1 = screen tiles ([1][uint16 w][uint16 h][tile records]), 2 = small screenshot ([2][JPEG]),
/// 3 = a piece of the file being sent ([3][bytes]).
/// </summary>
public static class DirectProtocol
{
    public const string Channel = "pc";
    public const byte FrameType = 1;
    public const byte ThumbType = 2;
    public const byte FileType = 3;
    /// <summary>A picture of the clipboard: [4][PNG].</summary>
    public const byte ImageType = 4;
    /// <summary>What the clipboard may carry as files: more goes by dragging.</summary>
    public const long MaxClipFiles = 500L << 20;
    public const int MaxClipImage = 16 << 20;
    public const int MaxMessage = 200 * 1024;       // below the 256 KB that browsers accept in one message
    public const long MaxFile = 2L << 30;
    public const int MaxOfferBytes = 16 * 1024;
    public static readonly TimeSpan IdleTimeout = TimeSpan.FromSeconds(60);

    /// <summary>The tiles of one frame in messages small enough for the channel; each message keeps whole tiles.</summary>
    public static List<byte[]> FrameMessages(int width, int height, byte[] tiles, int maxMessage = MaxMessage)
    {
        var list = new List<byte[]>();
        var records = TileCodec.Decode(tiles);
        var current = new MemoryStream();
        void Flush()
        {
            if (current.Length == 0) return;
            var msg = new byte[5 + current.Length];
            msg[0] = FrameType;
            BinaryPrimitives.WriteUInt16LittleEndian(msg.AsSpan(1), (ushort)Math.Min(width, ushort.MaxValue));
            BinaryPrimitives.WriteUInt16LittleEndian(msg.AsSpan(3), (ushort)Math.Min(height, ushort.MaxValue));
            current.Position = 0;
            current.Read(msg, 5, (int)current.Length);
            list.Add(msg);
            current = new MemoryStream();
        }
        foreach (var r in records)
        {
            int size = TileCodec.HeaderSize + r.Data.Length;
            if (current.Length > 0 && 5 + current.Length + size > maxMessage) Flush();
            TileCodec.Write(current, r.Rect, r.Data);
        }
        Flush();
        return list;
    }

    /// <summary>Reads a type-1 message: the screen size and the tile records after them.</summary>
    public static bool TryParseFrame(ReadOnlySpan<byte> msg, out int width, out int height, out List<TileRecord> tiles)
    {
        width = height = 0;
        tiles = [];
        if (msg.Length < 5 || msg[0] != FrameType) return false;
        width = BinaryPrimitives.ReadUInt16LittleEndian(msg[1..]);
        height = BinaryPrimitives.ReadUInt16LittleEndian(msg[3..]);
        try
        {
            tiles = TileCodec.Decode(msg[5..]);
            return true;
        }
        catch (FormatException)
        {
            return false;
        }
    }

    public static byte[] FileChunk(ReadOnlySpan<byte> data)
    {
        var msg = new byte[1 + data.Length];
        msg[0] = FileType;
        data.CopyTo(msg.AsSpan(1));
        return msg;
    }

    public const int FileChunkSize = 64 * 1024;
    public const int DirectQuality = 70;
    public const int RelayQuality = 45;

    public static byte[] ThumbMessage(byte[] jpeg)
    {
        var msg = new byte[1 + jpeg.Length];
        msg[0] = ThumbType;
        jpeg.CopyTo(msg, 1);
        return msg;
    }

    public static DirectCommand? ParseCommand(string text)
    {
        if (text.Length > 1 << 20) return null;
        try
        {
            return JsonSerializer.Deserialize<DirectCommand>(text, Options);
        }
        catch (JsonException)
        {
            return null;
        }
    }

    public static string Message(object value) => JsonSerializer.Serialize(value, Options);

    public static readonly JsonSerializerOptions Options = new()
    {
        DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull,
        Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
    };
}

/// <summary>What the teacher's page asks over the channel.</summary>
public sealed class DirectCommand
{
    [JsonPropertyName("t")] public string Type { get; set; } = "";
    [JsonPropertyName("on")] public bool On { get; set; }
    [JsonPropertyName("fps")] public int Fps { get; set; }
    [JsonPropertyName("interval")] public int Interval { get; set; }
    [JsonPropertyName("events")] public List<InputEvent>? Events { get; set; }
    [JsonPropertyName("name")] public string? Name { get; set; }
    [JsonPropertyName("size")] public long Size { get; set; }
}

public sealed record DirectFrame(int Width, int Height, int Count, byte[] Tiles);

/// <summary>What the computer gives the direct link: the screen, input, and where files go.</summary>
public interface IDirectHost
{
    /// <summary>Changed tiles since this stream's last frame (each viewer has its own stream).</summary>
    Task<DirectFrame?> CaptureFrameAsync(string stream, bool full, int quality, CancellationToken ct);
    void DropStream(string stream);
    Task<byte[]?> CaptureThumbAsync(CancellationToken ct);
    Task SendInputAsync(IReadOnlyList<InputEvent> events, CancellationToken ct);
    void CtrlAltDel();
    string DownloadDirectory();
    (int Width, int Height) ScreenSize { get; }

    /// <summary>The folder under this point of the screen: an Explorer window's folder, the desktop, or null.</summary>
    Task<string?> DropFolderAsync(int x, int y, CancellationToken ct);
    /// <summary>A folder for files that go into the clipboard; emptied before every new batch.</summary>
    string ClipDirectory();
    Task SetClipboardAsync(ClipContent content, CancellationToken ct);
    /// <summary>The pupil's clipboard changed (not by <see cref="SetClipboardAsync"/>).</summary>
    event Action<ClipContent>? ClipboardChanged;
}

/// <summary>What a clipboard holds that goes over the link: text, a picture (PNG) or files and folders.</summary>
public sealed record ClipContent(string? Text = null, byte[]? Png = null, IReadOnlyList<string>? Files = null)
{
    public bool Empty => Text is null && Png is null && (Files is null || Files.Count == 0);
}

public static class Firewall
{
    /// <summary>Who may reach the program over the direct link: the private networks of schools and universities.</summary>
    public const string PrivateRanges = "LocalSubnet,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16";
}
