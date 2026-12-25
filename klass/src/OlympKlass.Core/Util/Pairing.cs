namespace OlympKlass.Core.Util;

public static class Pairing
{
    public const int MaxNameLength = 64;
    public const string CodeError = "Код — 6 цифр";
    public const string NameError = "Имя компьютера — от 1 до 64 символов";

    /// <summary>Checks the teacher code and the computer name. Returns null when both are fine.</summary>
    public static string? Validate(string? code, string? name, out string cleanCode, out string cleanName)
    {
        cleanCode = (code ?? "").Trim();
        cleanName = (name ?? "").Trim();
        if (cleanCode.Length != 6 || !cleanCode.All(char.IsAsciiDigit)) return CodeError;
        if (cleanName.Length < 1 || cleanName.Length > MaxNameLength) return NameError;
        if (cleanName.Any(char.IsControl)) return NameError;
        return null;
    }
}
