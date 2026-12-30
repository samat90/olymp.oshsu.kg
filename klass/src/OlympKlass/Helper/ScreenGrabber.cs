using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
using OlympKlass.Core.Screen;
using OlympKlass.Win;

namespace OlympKlass.Helper;

/// <summary>Captures the primary screen and turns it into thumbnails or changed JPEG tiles. Used on one thread.</summary>
internal sealed class ScreenGrabber : IDisposable
{
    public const int TileQuality = 60;
    private static readonly TimeSpan StreamIdle = TimeSpan.FromSeconds(60);

    private static readonly ImageCodecInfo Jpeg = ImageCodecInfo.GetImageEncoders().First(c => c.FormatID == ImageFormat.Jpeg.Guid);
    private readonly Dictionary<string, (TileDiffer Differ, DateTime Used)> _streams = [];
    private Bitmap? _screen;

    public static (int W, int H) PrimarySize() =>
        (Native.GetSystemMetrics(Native.SM_CXSCREEN), Native.GetSystemMetrics(Native.SM_CYSCREEN));

    public sealed record Frame(int Width, int Height, int Count, byte[] Payload);

    /// <summary>Tiles changed since this stream's last frame: the site and every direct viewer have their own.</summary>
    public Frame CaptureTiles(string stream, bool full, int quality)
    {
        var bmp = Capture();
        var now = DateTime.UtcNow;
        foreach (var old in _streams.Where(p => now - p.Value.Used > StreamIdle).Select(p => p.Key).ToList()) _streams.Remove(old);
        if (!_streams.TryGetValue(stream, out var entry))
        {
            entry = (new TileDiffer(), now);
            full = true;
        }
        _streams[stream] = (entry.Differ, now);
        var _differ = entry.Differ;
        if (quality is < 10 or > 95) quality = TileQuality;
        if (full) _differ.ForceFull();
        var rect = new Rectangle(0, 0, bmp.Width, bmp.Height);
        var data = bmp.LockBits(rect, ImageLockMode.ReadOnly, PixelFormat.Format32bppRgb);
        try
        {
            List<TileRect> changed;
            unsafe
            {
                var span = new ReadOnlySpan<byte>((void*)data.Scan0, data.Stride * data.Height);
                changed = _differ.Diff(span, bmp.Width, bmp.Height, data.Stride);
            }
            using var ms = new MemoryStream();
            foreach (var t in changed)
            {
                IntPtr start = data.Scan0 + t.Y * data.Stride + t.X * 4;
                using var tile = new Bitmap(t.W, t.H, data.Stride, PixelFormat.Format32bppRgb, start);
                TileCodec.Write(ms, t, Encode(tile, quality));
            }
            return new Frame(bmp.Width, bmp.Height, changed.Count, ms.ToArray());
        }
        finally
        {
            bmp.UnlockBits(data);
        }
    }

    public void Drop(string stream) => _streams.Remove(stream);

    public byte[] CaptureThumb()
    {
        var bmp = Capture();
        var (w, h) = ImageFit.ScaleToWidth(bmp.Width, bmp.Height, ImageFit.ThumbMaxWidth);
        for (int attempt = 0; attempt < 4 && w > 16; attempt++)
        {
            using var small = new Bitmap(w, h, PixelFormat.Format24bppRgb);
            using (var g = Graphics.FromImage(small))
            {
                g.InterpolationMode = InterpolationMode.HighQualityBilinear;
                g.PixelOffsetMode = PixelOffsetMode.HighQuality;
                g.DrawImage(bmp, 0, 0, w, h);
            }
            var bytes = ImageFit.FitJpeg(q => Encode(small, q), ImageFit.ThumbMaxBytes, ImageFit.ThumbQuality);
            if (bytes is not null) return bytes;
            w = w * 3 / 4;
            h = Math.Max(1, h * 3 / 4);
        }
        return [];
    }

    private Bitmap Capture()
    {
        var (w, h) = PrimarySize();
        if (w <= 0 || h <= 0) throw new InvalidOperationException("No screen.");
        if (_screen is null || _screen.Width != w || _screen.Height != h)
        {
            _screen?.Dispose();
            _screen = new Bitmap(w, h, PixelFormat.Format32bppRgb);
        }
        using var g = Graphics.FromImage(_screen);
        IntPtr dst = g.GetHdc();
        IntPtr src = Native.GetDC(IntPtr.Zero);
        try
        {
            if (!Native.BitBlt(dst, 0, 0, w, h, src, 0, 0, Native.SRCCOPY))
            {
                // Secure desktop or a desktop switch in progress: show black rather than stale pixels.
                g.ReleaseHdc(dst);
                dst = IntPtr.Zero;
                g.Clear(Color.Black);
            }
            else
            {
                DrawCursor(dst);
            }
        }
        finally
        {
            if (dst != IntPtr.Zero) g.ReleaseHdc(dst);
            Native.ReleaseDC(IntPtr.Zero, src);
        }
        return _screen;
    }

    /// <summary>BitBlt leaves the mouse pointer out; the viewer needs to see it.</summary>
    private static void DrawCursor(IntPtr dc)
    {
        var ci = new Native.CURSORINFO { cbSize = Marshal.SizeOf<Native.CURSORINFO>() };
        if (!Native.GetCursorInfo(ref ci) || (ci.flags & Native.CURSOR_SHOWING) == 0 || ci.hCursor == IntPtr.Zero) return;
        int hx = 0, hy = 0;
        if (Native.GetIconInfo(ci.hCursor, out var info))
        {
            hx = info.xHotspot;
            hy = info.yHotspot;
            if (info.hbmMask != IntPtr.Zero) Native.DeleteObject(info.hbmMask);
            if (info.hbmColor != IntPtr.Zero) Native.DeleteObject(info.hbmColor);
        }
        Native.DrawIconEx(dc, ci.ptScreenPos.X - hx, ci.ptScreenPos.Y - hy, ci.hCursor, 0, 0, 0, IntPtr.Zero, Native.DI_NORMAL);
    }

    private static byte[] Encode(Bitmap bmp, int quality)
    {
        using var ms = new MemoryStream();
        using var p = new EncoderParameters(1);
        p.Param[0] = new EncoderParameter(System.Drawing.Imaging.Encoder.Quality, (long)quality);
        bmp.Save(ms, Jpeg, p);
        return ms.ToArray();
    }

    public void Dispose() => _screen?.Dispose();
}
