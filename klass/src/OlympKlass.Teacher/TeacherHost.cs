using System.IO;

namespace OlympKlass.Teacher;

/// <summary>What the exe gives the teacher's window: where the site is, the version, the icon, updates.</summary>
public sealed class TeacherHost
{
    public required string Server { get; init; }
    public required string Version { get; init; }
    /// <summary>%LocalAppData%\OlympKlass: the teacher's key lives here.</summary>
    public required string DataDir { get; init; }
    public Func<Stream>? Icon { get; init; }
    /// <summary>Downloads a newer program; true when it is ready to run after a restart.</summary>
    public Func<CancellationToken, Task<bool>>? UpdateSelf { get; init; }
    public Action? Restart { get; init; }
    public Action? ChangeMode { get; init; }
    /// <summary>Tests: a key given instead of signing in (only with a server on this computer).</summary>
    public string? PresetToken { get; init; }
    /// <summary>Tests: do not open the browser for signing in.</summary>
    public bool NoBrowser { get; init; }
}
