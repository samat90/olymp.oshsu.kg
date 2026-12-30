namespace OlympKlass.Win;

/// <summary>The program's icon (app.ico, also the icon of the exe), at the size each place needs.</summary>
internal static class AppIcon
{
    private static readonly Dictionary<int, Icon> Cache = [];

    public static Icon Get(int size = 32)
    {
        lock (Cache)
        {
            if (Cache.TryGetValue(size, out var icon)) return icon;
            using var stream = typeof(AppIcon).Assembly.GetManifestResourceStream("OlympKlass.app.ico")!;
            icon = new Icon(stream, size, size);
            Cache[size] = icon;
            return icon;
        }
    }

    public static Bitmap Image(int size)
    {
        using var big = Get(256).ToBitmap();
        var bmp = new Bitmap(size, size);
        using var g = Graphics.FromImage(bmp);
        g.InterpolationMode = System.Drawing.Drawing2D.InterpolationMode.HighQualityBicubic;
        g.DrawImage(big, 0, 0, size, size);
        return bmp;
    }
}
