namespace OlympKlass.Core.Screen;

public static class ImageFit
{
    public const int ThumbMaxWidth = 320;
    public const int ThumbMaxBytes = 40 * 1024;
    public const int ThumbQuality = 55;

    /// <summary>Size that keeps the aspect ratio and is at most maxWidth wide. Never upscales.</summary>
    public static (int W, int H) ScaleToWidth(int width, int height, int maxWidth)
    {
        if (width <= 0 || height <= 0) return (0, 0);
        if (width <= maxWidth) return (width, height);
        int h = (int)Math.Max(1, Math.Round((double)height * maxWidth / width));
        return (maxWidth, h);
    }

    /// <summary>
    /// Encodes at falling quality until the result fits. Returns null when even the lowest quality is too big.
    /// </summary>
    public static byte[]? FitJpeg(Func<int, byte[]> encode, int maxBytes, int startQuality = 70, int minQuality = 10, int step = 10)
    {
        for (int q = startQuality; q >= minQuality; q -= step)
        {
            var bytes = encode(q);
            if (bytes.Length <= maxBytes) return bytes;
        }
        return null;
    }
}
