using System.IO.Hashing;

namespace OlympKlass.Core.Screen;

/// <summary>
/// Cuts a 32-bit screen buffer into square tiles and reports the ones whose pixels changed since the last call.
/// Tiles are compared by a 64-bit hash of their bytes, so only one ulong per tile is kept between frames.
/// </summary>
public sealed class TileDiffer
{
    public const int DefaultTileSize = 128;
    private const int BytesPerPixel = 4;

    private readonly XxHash3 _hasher = new();
    private ulong[] _hashes = [];
    private int _width, _height;
    private bool _full = true;

    public TileDiffer(int tileSize = DefaultTileSize)
    {
        if (tileSize < 8 || tileSize > 4096) throw new ArgumentOutOfRangeException(nameof(tileSize));
        TileSize = tileSize;
    }

    public int TileSize { get; }

    /// <summary>The next call reports every tile.</summary>
    public void ForceFull() => _full = true;

    public List<TileRect> Diff(ReadOnlySpan<byte> pixels, int width, int height, int stride)
    {
        if (width <= 0 || height <= 0) throw new ArgumentOutOfRangeException(nameof(width));
        if (stride < width * BytesPerPixel) throw new ArgumentOutOfRangeException(nameof(stride));
        long needed = (long)stride * (height - 1) + (long)width * BytesPerPixel;
        if (pixels.Length < needed) throw new ArgumentException("Buffer is smaller than the frame.", nameof(pixels));

        int cols = (width + TileSize - 1) / TileSize;
        int rows = (height + TileSize - 1) / TileSize;
        if (width != _width || height != _height || _hashes.Length != cols * rows)
        {
            _width = width;
            _height = height;
            _hashes = new ulong[cols * rows];
            _full = true;
        }

        var changed = new List<TileRect>();
        for (int ty = 0; ty < rows; ty++)
        {
            int y = ty * TileSize;
            int h = Math.Min(TileSize, height - y);
            for (int tx = 0; tx < cols; tx++)
            {
                int x = tx * TileSize;
                int w = Math.Min(TileSize, width - x);
                ulong hash = HashTile(pixels, stride, x, y, w, h);
                int i = ty * cols + tx;
                if (_full || _hashes[i] != hash)
                {
                    changed.Add(new TileRect(x, y, w, h));
                    _hashes[i] = hash;
                }
            }
        }
        _full = false;
        return changed;
    }

    private ulong HashTile(ReadOnlySpan<byte> pixels, int stride, int x, int y, int w, int h)
    {
        _hasher.Reset();
        int rowBytes = w * BytesPerPixel;
        for (int r = 0; r < h; r++)
            _hasher.Append(pixels.Slice((y + r) * stride + x * BytesPerPixel, rowBytes));
        return _hasher.GetCurrentHashAsUInt64();
    }

    public static List<TileRect> AllTiles(int width, int height, int tileSize = DefaultTileSize)
    {
        var list = new List<TileRect>();
        for (int y = 0; y < height; y += tileSize)
            for (int x = 0; x < width; x += tileSize)
                list.Add(new TileRect(x, y, Math.Min(tileSize, width - x), Math.Min(tileSize, height - y)));
        return list;
    }

    /// <summary>Copies one tile out of a frame into a tightly packed buffer.</summary>
    public static byte[] CopyTile(ReadOnlySpan<byte> pixels, int stride, TileRect r)
    {
        int rowBytes = r.W * BytesPerPixel;
        var dst = new byte[rowBytes * r.H];
        for (int row = 0; row < r.H; row++)
            pixels.Slice((r.Y + row) * stride + r.X * BytesPerPixel, rowBytes).CopyTo(dst.AsSpan(row * rowBytes));
        return dst;
    }
}
