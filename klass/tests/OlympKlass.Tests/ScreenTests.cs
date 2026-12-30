using OlympKlass.Core.Screen;

namespace OlympKlass.Tests;

public class TileDifferTests
{
    private static byte[] Frame(int w, int h, int stride, byte fill = 10)
    {
        var b = new byte[stride * h];
        Array.Fill(b, fill);
        return b;
    }

    [Fact]
    public void First_frame_reports_all_tiles_including_smaller_edge_tiles()
    {
        int w = 300, h = 200, stride = w * 4;
        var d = new TileDiffer();
        var tiles = d.Diff(Frame(w, h, stride), w, h, stride);

        Assert.Equal(6, tiles.Count); // 3 columns × 2 rows
        Assert.Equal(new TileRect(0, 0, 128, 128), tiles[0]);
        Assert.Equal(new TileRect(128, 0, 128, 128), tiles[1]);
        Assert.Equal(new TileRect(256, 0, 44, 128), tiles[2]);
        Assert.Equal(new TileRect(0, 128, 128, 72), tiles[3]);
        Assert.Equal(new TileRect(256, 128, 44, 72), tiles[5]);
        Assert.Equal(TileDiffer.AllTiles(w, h), tiles);
        Assert.Equal(w * h, tiles.Sum(t => t.W * t.H));
    }

    [Fact]
    public void Unchanged_frame_reports_nothing()
    {
        int w = 256, h = 256, stride = w * 4;
        var d = new TileDiffer();
        var f = Frame(w, h, stride);
        d.Diff(f, w, h, stride);
        Assert.Empty(d.Diff(f, w, h, stride));
        Assert.Empty(d.Diff((byte[])f.Clone(), w, h, stride));
    }

    [Theory]
    [InlineData(0, 0, 0, 0)]
    [InlineData(127, 127, 0, 0)]
    [InlineData(128, 0, 128, 0)]
    [InlineData(299, 199, 256, 128)]
    [InlineData(130, 150, 128, 128)]
    public void One_pixel_change_reports_exactly_its_tile(int px, int py, int tx, int ty)
    {
        int w = 300, h = 200, stride = w * 4 + 16; // padded rows
        var d = new TileDiffer();
        var f = Frame(w, h, stride);
        d.Diff(f, w, h, stride);
        f[py * stride + px * 4 + 1] ^= 0xFF;
        var tiles = d.Diff(f, w, h, stride);
        var t = Assert.Single(tiles);
        Assert.Equal(tx, t.X);
        Assert.Equal(ty, t.Y);
        Assert.Equal(Math.Min(128, w - tx), t.W);
        Assert.Equal(Math.Min(128, h - ty), t.H);
    }

    [Fact]
    public void Padding_bytes_are_ignored()
    {
        int w = 100, h = 100, stride = w * 4 + 32;
        var d = new TileDiffer();
        var f = Frame(w, h, stride);
        d.Diff(f, w, h, stride);
        f[5 * stride + w * 4 + 3] = 99; // padding after row 5
        Assert.Empty(d.Diff(f, w, h, stride));
    }

    [Fact]
    public void ForceFull_and_size_change_report_all_tiles()
    {
        int w = 256, h = 128, stride = w * 4;
        var d = new TileDiffer();
        var f = Frame(w, h, stride);
        d.Diff(f, w, h, stride);
        d.ForceFull();
        Assert.Equal(2, d.Diff(f, w, h, stride).Count);
        Assert.Empty(d.Diff(f, w, h, stride));

        int w2 = 130, h2 = 140, stride2 = w2 * 4;
        Assert.Equal(4, d.Diff(Frame(w2, h2, stride2), w2, h2, stride2).Count);
    }

    [Fact]
    public void Rejects_short_buffer()
    {
        var d = new TileDiffer();
        Assert.Throws<ArgumentException>(() => d.Diff(new byte[10], 10, 10, 40));
        Assert.Throws<ArgumentOutOfRangeException>(() => d.Diff(new byte[400], 10, 10, 20));
    }

    [Fact]
    public void CopyTile_extracts_rows()
    {
        int w = 4, h = 3, stride = 20;
        var f = new byte[stride * h];
        for (int y = 0; y < h; y++)
            for (int x = 0; x < w; x++)
                for (int c = 0; c < 4; c++) f[y * stride + x * 4 + c] = (byte)(y * 16 + x * 4 + c);
        var t = TileDiffer.CopyTile(f, stride, new TileRect(1, 1, 2, 2));
        Assert.Equal(16, t.Length);
        Assert.Equal(new byte[] { 20, 21, 22, 23, 24, 25, 26, 27, 36, 37, 38, 39, 40, 41, 42, 43 }, t);
    }
}

public class TileCodecTests
{
    [Fact]
    public void Encodes_exact_little_endian_layout()
    {
        var bytes = TileCodec.Encode([new TileRecord(new TileRect(0x0102, 0x0304, 128, 72), [0xAA, 0xBB, 0xCC])]);
        Assert.Equal(new byte[]
        {
            0x02, 0x01, 0x04, 0x03, 0x80, 0x00, 0x48, 0x00, // x, y, w, h
            0x03, 0x00, 0x00, 0x00,                         // length
            0xAA, 0xBB, 0xCC,
        }, bytes);
    }

    [Fact]
    public void Round_trip_of_many_tiles()
    {
        var rnd = new Random(1);
        var tiles = Enumerable.Range(0, 20).Select(i =>
        {
            var data = new byte[rnd.Next(0, 5000)];
            rnd.NextBytes(data);
            return new TileRecord(new TileRect(i * 128, 65535 - i, 128, 1 + i), data);
        }).ToList();
        var decoded = TileCodec.Decode(TileCodec.Encode(tiles));
        Assert.Equal(tiles.Count, decoded.Count);
        for (int i = 0; i < tiles.Count; i++)
        {
            Assert.Equal(tiles[i].Rect, decoded[i].Rect);
            Assert.Equal(tiles[i].Data, decoded[i].Data);
        }
    }

    [Fact]
    public void Empty_body_means_no_tiles()
    {
        Assert.Empty(TileCodec.Encode([]));
        Assert.Empty(TileCodec.Decode([]));
    }

    [Fact]
    public void Truncated_input_is_rejected()
    {
        var bytes = TileCodec.Encode([new TileRecord(new TileRect(1, 2, 3, 4), [1, 2, 3, 4])]);
        Assert.Throws<FormatException>(() => TileCodec.Decode(bytes.AsSpan(0, 5)));
        Assert.Throws<FormatException>(() => TileCodec.Decode(bytes.AsSpan(0, bytes.Length - 1)));
    }

    [Fact]
    public void Out_of_range_coordinates_are_rejected()
    {
        Assert.Throws<ArgumentOutOfRangeException>(() =>
            TileCodec.Encode([new TileRecord(new TileRect(70000, 0, 1, 1), [])]));
    }
}

public class ImageFitTests
{
    [Theory]
    [InlineData(1920, 1080, 320, 180)]
    [InlineData(1366, 768, 320, 180)]
    [InlineData(1280, 1024, 320, 256)]
    [InlineData(200, 100, 200, 100)]
    public void Scales_to_width(int w, int h, int ew, int eh)
    {
        Assert.Equal((ew, eh), ImageFit.ScaleToWidth(w, h, 320));
    }

    [Fact]
    public void FitJpeg_lowers_quality_until_it_fits()
    {
        var tried = new List<int>();
        var r = ImageFit.FitJpeg(q => { tried.Add(q); return new byte[q * 1000]; }, 45_000);
        Assert.Equal(new[] { 70, 60, 50, 40 }, tried);
        Assert.Equal(40_000, r!.Length);
    }

    [Fact]
    public void FitJpeg_gives_null_when_nothing_fits()
    {
        Assert.Null(ImageFit.FitJpeg(q => new byte[100_000], ImageFit.ThumbMaxBytes));
    }
}
