using System.Net;

namespace OlympKlass.Win;

internal static class Http
{
    public static HttpClient Create() => new(new SocketsHttpHandler
    {
        ConnectTimeout = TimeSpan.FromSeconds(15),
        PooledConnectionLifetime = TimeSpan.FromMinutes(5),
        AutomaticDecompression = DecompressionMethods.All,
    })
    {
        // Per-call timeouts live in ApiClient.
        Timeout = Timeout.InfiniteTimeSpan,
    };
}
