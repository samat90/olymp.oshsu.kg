namespace OlympKlass.Core.Screen;

public readonly record struct TileRect(int X, int Y, int W, int H)
{
    public override string ToString() => $"{X},{Y} {W}x{H}";
}

public readonly record struct TileRecord(TileRect Rect, byte[] Data);
