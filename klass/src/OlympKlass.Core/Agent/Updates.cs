using System.Security.Cryptography;
using OlympKlass.Core.Protocol;

namespace OlympKlass.Core.Agent;

/// <summary>
/// Rules of the automatic update: which offer to take, where the file may come from, and whether the downloaded
/// file is the one the site described. The service applies it (OlympKlass/Service/Updater.cs).
/// </summary>
public static class Updates
{
    /// <summary>Releases of the program on GitHub; the download goes nowhere else first.</summary>
    public const string ReleasePrefix = "https://github.com/samat90/olymp.oshsu.kg/releases/download/";
    public const long MaxSize = 200L << 20;
    public static readonly TimeSpan RetryAfter = TimeSpan.FromMinutes(10);

    /// <summary>"1.0.12" → 1.0.12; anything else → null.</summary>
    public static Version? Parse(string? text)
    {
        if (string.IsNullOrWhiteSpace(text)) return null;
        string t = text.Trim();
        if (t.StartsWith('v') || t.StartsWith('V')) t = t[1..];
        if (!System.Version.TryParse(t, out var v) || v.Build < 0) return null;
        return new Version(v.Major, v.Minor, v.Build);
    }

    public static bool IsNewer(string? remote, string? local)
    {
        var r = Parse(remote);
        var l = Parse(local);
        return r is not null && l is not null && r > l;
    }

    public static bool UrlAllowed(string? url) =>
        !string.IsNullOrEmpty(url) && url.StartsWith(ReleasePrefix, StringComparison.Ordinal) &&
        Uri.TryCreate(url, UriKind.Absolute, out var u) && u.Host == "github.com" && !url.Contains("..");

    public static bool HashValid(string? sha256) =>
        sha256 is { Length: 64 } && sha256.All(c => c is >= '0' and <= '9' or >= 'a' and <= 'f');

    /// <summary>Whether to start downloading this offer now.</summary>
    public static bool ShouldStart(UpdateInfo? offer, string localVersion, bool live, DateTime? lastTry, DateTime now)
    {
        if (offer is null || live) return false;
        if (!IsNewer(offer.Version, localVersion)) return false;
        if (!UrlAllowed(offer.Url) || !HashValid(offer.Sha256)) return false;
        if (offer.Size <= 0 || offer.Size > MaxSize) return false;
        return lastTry is null || now - lastTry.Value >= RetryAfter;
    }

    /// <summary>The downloaded file is a Windows program of the described size and SHA-256.</summary>
    public static bool FileMatches(Stream file, UpdateInfo offer)
    {
        if (file.Length != offer.Size) return false;
        file.Position = 0;
        int m = file.ReadByte(), z = file.ReadByte();
        if (m != 'M' || z != 'Z') return false;
        file.Position = 0;
        string hash = Convert.ToHexStringLower(SHA256.HashData(file));
        return CryptographicOperations.FixedTimeEquals(
            System.Text.Encoding.ASCII.GetBytes(hash), System.Text.Encoding.ASCII.GetBytes(offer.Sha256));
    }

    /// <summary>A short reason in the teacher's words: what blocked the download.</summary>
    public static string Describe(Exception e) => e switch
    {
        HttpRequestException { StatusCode: { } code } => $"GitHub ответил {(int)code}",
        HttpRequestException => "нет доступа к GitHub",
        TaskCanceledException or OperationCanceledException => "скачивание не успело за 15 минут",
        IOException or UnauthorizedAccessException => "нельзя заменить файл программы",
        _ => e.Message.Length > 100 ? e.Message[..100] : e.Message,
    };
}
