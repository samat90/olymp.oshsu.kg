namespace OlympKlass.Core.Agent;

/// <summary>
/// Keeps commands from running twice. The server repeats a command until its id comes back in "done", so an id
/// stays known after it ran, and stays in the pending list until a poll carrying it succeeds.
/// </summary>
public sealed class CommandTracker
{
    private const int RememberLimit = 1000;

    private readonly object _lock = new();
    private readonly HashSet<int> _running = [];
    private readonly HashSet<int> _executed = [];
    private readonly Queue<int> _executedOrder = new();
    private readonly List<int> _pendingDone = [];

    /// <summary>True when the caller should run the command now.</summary>
    public bool TryBegin(int id)
    {
        lock (_lock)
        {
            if (_running.Contains(id) || _executed.Contains(id)) return false;
            _running.Add(id);
            return true;
        }
    }

    /// <summary>The command finished (or was skipped on purpose); report it in the next poll.</summary>
    public void Complete(int id)
    {
        lock (_lock)
        {
            _running.Remove(id);
            if (_executed.Add(id))
            {
                _executedOrder.Enqueue(id);
                while (_executedOrder.Count > RememberLimit) _executed.Remove(_executedOrder.Dequeue());
            }
            if (!_pendingDone.Contains(id)) _pendingDone.Add(id);
        }
    }

    /// <summary>The command could not run now; let a later poll try again.</summary>
    public void Abandon(int id)
    {
        lock (_lock) _running.Remove(id);
    }

    public List<int> PendingDone()
    {
        lock (_lock) return [.. _pendingDone];
    }

    /// <summary>Call after a poll carrying these ids succeeded.</summary>
    public void Acknowledge(IEnumerable<int> sent)
    {
        lock (_lock)
            foreach (int id in sent) _pendingDone.Remove(id);
    }

    public bool IsRunning(int id)
    {
        lock (_lock) return _running.Contains(id);
    }

    public void Clear()
    {
        lock (_lock)
        {
            _running.Clear();
            _executed.Clear();
            _executedOrder.Clear();
            _pendingDone.Clear();
        }
    }
}
