using System.Buffers.Binary;
using System.Text.Json.Serialization;
using OlympKlass.Core.Protocol;

namespace OlympKlass.Core.Ipc;

public static class IpcTypes
{
    // Service → helper.
    public const string Lock = "lock";
    public const string Message = "message";
    public const string Clipboard = "clipboard";
    public const string Thumb = "thumb";
    public const string Frame = "frame";
    public const string Input = "input";
    public const string Drop = "drop";
    /// <summary>The folder under a point of the screen (w, h = x, y): an Explorer window's or the desktop.</summary>
    public const string Folder = "folder";
    /// <summary>Put text, a picture (payload, PNG) or files into the pupil's clipboard.</summary>
    public const string ClipSet = "clipset";
    // Helper → service: the pupil's clipboard changed (text, payload PNG, files).
    public const string ClipNote = "clipnote";
    // Helper → service.
    public const string Status = "status";
    public const string Reply = "reply";
}

/// <summary>One message on the pipe between the service and the helper.</summary>
public sealed class IpcMessage
{
    [JsonPropertyName("type")] public string Type { get; set; } = "";
    [JsonPropertyName("id")] public int Id { get; set; }
    [JsonPropertyName("on")] public bool On { get; set; }
    [JsonPropertyName("text")] public string? Text { get; set; }
    [JsonPropertyName("full")] public bool Full { get; set; }
    /// <summary>Frames: whose tiles (each viewer keeps its own last frame) and the JPEG quality.</summary>
    [JsonPropertyName("stream")] public string? Stream { get; set; }
    [JsonPropertyName("q")] public int Quality { get; set; }
    [JsonPropertyName("w")] public int Width { get; set; }
    [JsonPropertyName("h")] public int Height { get; set; }
    [JsonPropertyName("locked")] public bool Locked { get; set; }
    [JsonPropertyName("count")] public int Count { get; set; }
    [JsonPropertyName("error")] public string? Error { get; set; }
    [JsonPropertyName("events")] public List<InputEvent>? Events { get; set; }
    [JsonPropertyName("files")] public List<string>? Files { get; set; }

    /// <summary>Binary payload: JPEG for thumb, tile records for frame.</summary>
    [JsonIgnore] public byte[] Payload { get; set; } = [];
}

/// <summary>
/// Framing: uint32 LE JSON length, JSON, uint32 LE payload length, payload.
/// </summary>
public static class IpcFraming
{
    public const int MaxJson = 1 << 20;
    public const int MaxPayload = 64 << 20;

    public static async Task WriteAsync(Stream stream, IpcMessage msg, CancellationToken ct = default)
    {
        byte[] json = Json.SerializeToUtf8(msg);
        if (json.Length > MaxJson) throw new InvalidDataException("IPC message too big.");
        if (msg.Payload.Length > MaxPayload) throw new InvalidDataException("IPC payload too big.");
        var buf = new byte[8 + json.Length + msg.Payload.Length];
        BinaryPrimitives.WriteUInt32LittleEndian(buf, (uint)json.Length);
        json.CopyTo(buf, 4);
        BinaryPrimitives.WriteUInt32LittleEndian(buf.AsSpan(4 + json.Length), (uint)msg.Payload.Length);
        msg.Payload.CopyTo(buf, 8 + json.Length);
        await stream.WriteAsync(buf, ct).ConfigureAwait(false);
        await stream.FlushAsync(ct).ConfigureAwait(false);
    }

    /// <summary>Null at a clean end of stream.</summary>
    public static async Task<IpcMessage?> ReadAsync(Stream stream, CancellationToken ct = default)
    {
        var len = new byte[4];
        if (!await ReadExactAsync(stream, len, allowEof: true, ct).ConfigureAwait(false)) return null;
        uint jsonLen = BinaryPrimitives.ReadUInt32LittleEndian(len);
        if (jsonLen == 0 || jsonLen > MaxJson) throw new InvalidDataException("Bad IPC JSON length.");
        var json = new byte[jsonLen];
        await ReadExactAsync(stream, json, allowEof: false, ct).ConfigureAwait(false);
        await ReadExactAsync(stream, len, allowEof: false, ct).ConfigureAwait(false);
        uint payloadLen = BinaryPrimitives.ReadUInt32LittleEndian(len);
        if (payloadLen > MaxPayload) throw new InvalidDataException("Bad IPC payload length.");
        var payload = payloadLen == 0 ? [] : new byte[payloadLen];
        if (payloadLen > 0) await ReadExactAsync(stream, payload, allowEof: false, ct).ConfigureAwait(false);
        var msg = Json.Deserialize<IpcMessage>(json) ?? throw new InvalidDataException("Bad IPC JSON.");
        msg.Payload = payload;
        return msg;
    }

    private static async Task<bool> ReadExactAsync(Stream s, byte[] buf, bool allowEof, CancellationToken ct)
    {
        int read = 0;
        while (read < buf.Length)
        {
            int n = await s.ReadAsync(buf.AsMemory(read), ct).ConfigureAwait(false);
            if (n == 0)
            {
                if (allowEof && read == 0) return false;
                throw new EndOfStreamException();
            }
            read += n;
        }
        return true;
    }
}
