namespace OlympKlass.Core.Agent;

/// <summary>Decides when to poll next: the server's interval after a good answer, growing backoff after errors.</summary>
public sealed class PollScheduler
{
    public static readonly TimeSpan MaxBackoff = TimeSpan.FromSeconds(60);
    public const int DefaultIntervalSeconds = 15;
    public const int MaxIntervalSeconds = 300;

    private readonly Func<double> _jitter;
    private int _failures;

    /// <param name="jitter">Returns 0..1; spreads retries of many computers after an outage.</param>
    public PollScheduler(Func<double>? jitter = null)
    {
        _jitter = jitter ?? (() => Random.Shared.NextDouble());
    }

    public int Failures => _failures;

    public TimeSpan OnSuccess(int serverInterval)
    {
        _failures = 0;
        int s = serverInterval <= 0 ? DefaultIntervalSeconds : Math.Min(serverInterval, MaxIntervalSeconds);
        return TimeSpan.FromSeconds(s);
    }

    public TimeSpan OnFailure()
    {
        _failures++;
        double seconds = Math.Pow(2, Math.Min(_failures, 10));
        seconds = Math.Min(seconds, MaxBackoff.TotalSeconds);
        // Up to 20% shorter, never longer than the cap.
        seconds *= 1 - 0.2 * Math.Clamp(_jitter(), 0, 1);
        return TimeSpan.FromSeconds(seconds);
    }
}
