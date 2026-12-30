namespace OlympKlass.Core.Agent;

/// <summary>Frame pacing of live control: at most fps frames a second, at least one a second.</summary>
public sealed class LivePacer
{
    public const int MaxFps = 30;
    public static readonly TimeSpan MaxGap = TimeSpan.FromSeconds(1);

    public LivePacer(int fps)
    {
        Fps = Math.Clamp(fps <= 0 ? 5 : fps, 1, MaxFps);
        MinInterval = TimeSpan.FromMilliseconds(1000.0 / Fps);
    }

    public int Fps { get; }
    public TimeSpan MinInterval { get; }

    /// <summary>How long to wait before the next capture, measured from the start of the last sent frame.</summary>
    public TimeSpan DelayBeforeCapture(TimeSpan sinceLastSend) =>
        sinceLastSend >= MinInterval ? TimeSpan.Zero : MinInterval - sinceLastSend;

    public bool ShouldSend(int changedTiles, TimeSpan sinceLastSend, bool first) =>
        first || changedTiles > 0 || sinceLastSend >= MaxGap;
}
