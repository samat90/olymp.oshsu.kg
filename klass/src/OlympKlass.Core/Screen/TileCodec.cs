using System.Buffers.Binary;

namespace OlympKlass.Core.Screen;

/// <summary>
/// Tile record of PROTOCOL.md: x, y, w, h as uint16 LE, length as uint32 LE, then the JPEG bytes.
/// </summary>
public static class TileCodec
{
    public const int HeaderSize = 12;

    public static void WriteHeader(Span<byte> dst, TileRect r, int length)
    {
        Check(r.X, nameof(r.X)); Check(r.Y, nameof(r.Y)); Check(r.W, nameof(r.W)); Check(r.H, nameof(r.H));
        if (length < 0) throw new ArgumentOutOfRangeException(nameof(length));
        BinaryPrimitives.WriteUInt16LittleEndian(dst, (ushort)r.X);
        BinaryPrimitives.WriteUInt16LittleEndian(dst[2..], (ushort)r.Y);
        BinaryPrimitives.WriteUInt16LittleEndian(dst[4..], (ushort)r.W);
        BinaryPrimitives.WriteUInt16LittleEndian(dst[6..], (ushort)r.H);
        BinaryPrimitives.WriteUInt32LittleEndian(dst[8..], (uint)length);
    }

    public static void Write(Stream stream, TileRect r, ReadOnlySpan<byte> data)
    {
        Span<byte> header = stackalloc byte[HeaderSize];
        WriteHeader(header, r, data.Length);
        stream.Write(header);
        stream.Write(data);
    }

    public static byte[] Encode(IEnumerable<TileRecord> tiles)
    {
        using var ms = new MemoryStream();
        foreach (var t in tiles) Write(ms, t.Rect, t.Data);
        return ms.ToArray();
    }

    public static List<TileRecord> Decode(ReadOnlySpan<byte> data)
    {
        var list = new List<TileRecord>();
        int pos = 0;
        while (pos < data.Length)
        {
            if (data.Length - pos < HeaderSize) throw new FormatException("Truncated tile header.");
            var h = data.Slice(pos, HeaderSize);
            var rect = new TileRect(
                BinaryPrimitives.ReadUInt16LittleEndian(h),
                BinaryPrimitives.ReadUInt16LittleEndian(h[2..]),
                BinaryPrimitives.ReadUInt16LittleEndian(h[4..]),
                BinaryPrimitives.ReadUInt16LittleEndian(h[6..]));
            uint len = BinaryPrimitives.ReadUInt32LittleEndian(h[8..]);
            pos += HeaderSize;
            if (len > (uint)(data.Length - pos)) throw new FormatException("Truncated tile data.");
            list.Add(new TileRecord(rect, data.Slice(pos, (int)len).ToArray()));
            pos += (int)len;
        }
        return list;
    }

    private static void Check(int v, string name)
    {
        if (v < 0 || v > ushort.MaxValue) throw new ArgumentOutOfRangeException(name);
    }
}
