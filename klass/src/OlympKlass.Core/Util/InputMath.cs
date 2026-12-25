namespace OlympKlass.Core.Util;

public static class InputMath
{
    /// <summary>Screen pixel → 0..65535 absolute coordinate of SendInput.</summary>
    public static int ToAbsolute(int pixel, int size)
    {
        if (size <= 1) return 0;
        int p = Math.Clamp(pixel, 0, size - 1);
        return (int)(((long)p * 65535 + (size - 1) / 2) / (size - 1));
    }
}
