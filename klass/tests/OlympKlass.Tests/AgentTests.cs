using OlympKlass.Core.Agent;

namespace OlympKlass.Tests;

public class PollSchedulerTests
{
    [Fact]
    public void Obeys_server_interval()
    {
        var s = new PollScheduler(() => 0);
        Assert.Equal(TimeSpan.FromSeconds(15), s.OnSuccess(15));
        Assert.Equal(TimeSpan.FromSeconds(2), s.OnSuccess(2));
        Assert.Equal(TimeSpan.FromSeconds(15), s.OnSuccess(0));
        Assert.Equal(TimeSpan.FromSeconds(300), s.OnSuccess(100000));
    }

    [Fact]
    public void Backoff_doubles_up_to_sixty_seconds_and_resets()
    {
        var s = new PollScheduler(() => 0);
        var delays = Enumerable.Range(0, 8).Select(_ => s.OnFailure().TotalSeconds).ToArray();
        Assert.Equal(new double[] { 2, 4, 8, 16, 32, 60, 60, 60 }, delays);
        Assert.Equal(8, s.Failures);
        s.OnSuccess(15);
        Assert.Equal(0, s.Failures);
        Assert.Equal(2, s.OnFailure().TotalSeconds);
    }

    [Fact]
    public void Jitter_only_shortens()
    {
        var s = new PollScheduler(() => 1);
        for (int i = 0; i < 10; i++)
        {
            var d = s.OnFailure();
            Assert.True(d <= PollScheduler.MaxBackoff);
        }
        Assert.Equal(48, s.OnFailure().TotalSeconds, 3);
    }
}

public class CommandTrackerTests
{
    [Fact]
    public void Runs_each_id_once()
    {
        var t = new CommandTracker();
        Assert.True(t.TryBegin(12));
        Assert.False(t.TryBegin(12)); // still running
        t.Complete(12);
        Assert.False(t.TryBegin(12)); // already done, server repeated it
        Assert.Equal(new[] { 12 }, t.PendingDone());
    }

    [Fact]
    public void Done_ids_stay_until_a_poll_carrying_them_succeeds()
    {
        var t = new CommandTracker();
        foreach (int id in new[] { 1, 2, 3 }) { t.TryBegin(id); t.Complete(id); }
        var sent = t.PendingDone();
        Assert.Equal(new[] { 1, 2, 3 }, sent);

        // The poll failed: nothing acknowledged, ids are sent again.
        Assert.Equal(sent, t.PendingDone());

        t.TryBegin(4);
        t.Complete(4); // finished while the poll was in flight
        t.Acknowledge(sent);
        Assert.Equal(new[] { 4 }, t.PendingDone());
        Assert.False(t.TryBegin(2));
    }

    [Fact]
    public void Abandoned_command_can_run_later()
    {
        var t = new CommandTracker();
        Assert.True(t.TryBegin(7));
        Assert.True(t.IsRunning(7));
        t.Abandon(7);
        Assert.False(t.IsRunning(7));
        Assert.Empty(t.PendingDone());
        Assert.True(t.TryBegin(7));
    }

    [Fact]
    public void Completing_twice_reports_once()
    {
        var t = new CommandTracker();
        t.TryBegin(5);
        t.Complete(5);
        t.Complete(5);
        Assert.Equal(new[] { 5 }, t.PendingDone());
    }

    [Fact]
    public void Clear_forgets_everything()
    {
        var t = new CommandTracker();
        t.TryBegin(5); t.Complete(5);
        t.Clear();
        Assert.Empty(t.PendingDone());
        Assert.True(t.TryBegin(5));
    }
}

public class LivePacerTests
{
    [Theory]
    [InlineData(5, 200)]
    [InlineData(10, 100)]
    [InlineData(0, 200)]
    [InlineData(1000, 1000.0 / 30)]
    public void Min_interval_follows_fps(int fps, double ms)
    {
        Assert.Equal(ms, new LivePacer(fps).MinInterval.TotalMilliseconds, 3);
    }

    [Fact]
    public void Waits_until_min_interval()
    {
        var p = new LivePacer(5);
        Assert.Equal(TimeSpan.FromMilliseconds(150), p.DelayBeforeCapture(TimeSpan.FromMilliseconds(50)));
        Assert.Equal(TimeSpan.Zero, p.DelayBeforeCapture(TimeSpan.FromMilliseconds(250)));
    }

    [Fact]
    public void Sends_changes_and_at_least_once_a_second()
    {
        var p = new LivePacer(5);
        Assert.True(p.ShouldSend(0, TimeSpan.Zero, first: true));
        Assert.True(p.ShouldSend(3, TimeSpan.FromMilliseconds(200), first: false));
        Assert.False(p.ShouldSend(0, TimeSpan.FromMilliseconds(400), first: false));
        Assert.True(p.ShouldSend(0, TimeSpan.FromMilliseconds(1000), first: false));
    }
}

public class ConfigStoreTests
{
    private sealed class ReverseProtector : ITokenProtector
    {
        public string Protect(string token) => "P:" + new string(token.Reverse().ToArray());
        public string Unprotect(string p) => p.StartsWith("P:") ? new string(p[2..].Reverse().ToArray()) : throw new FormatException();
    }

    [Fact]
    public void Saves_protected_token_and_loads_it_back()
    {
        string dir = Path.Combine(Path.GetTempPath(), "ok-test-" + Guid.NewGuid());
        try
        {
            var store = new ConfigStore(Path.Combine(dir, "config.json"), new ReverseProtector());
            Assert.Null(store.Load());
            store.Save(new AgentConfig { Token = "secret-token", ComputerId = 17, Name = "ПК-01", Owner = "Карабаев С.Э.", Machine = "m", Locked = true });

            string text = File.ReadAllText(store.Path);
            Assert.DoesNotContain("secret-token", text);
            Assert.Contains("P:nekot-terces", text);
            Assert.Contains("ПК-01", text);

            var cfg = store.Load()!;
            Assert.Equal("secret-token", cfg.Token);
            Assert.True(cfg.Paired);
            Assert.Equal(17, cfg.ComputerId);
            Assert.True(cfg.Locked);
            Assert.Equal("https://olymp.oshsu.kg", cfg.Server);
            Assert.False(File.Exists(store.Path + ".tmp"));
        }
        finally { if (Directory.Exists(dir)) Directory.Delete(dir, true); }
    }

    [Fact]
    public void Undecryptable_token_is_dropped_and_broken_file_is_null()
    {
        string dir = Path.Combine(Path.GetTempPath(), "ok-test-" + Guid.NewGuid());
        Directory.CreateDirectory(dir);
        try
        {
            string path = Path.Combine(dir, "config.json");
            File.WriteAllText(path, """{"token":"garbage","name":"A"}""");
            var store = new ConfigStore(path, new ReverseProtector());
            var cfg = store.Load()!;
            Assert.Null(cfg.Token);
            Assert.False(cfg.Paired);
            Assert.Equal("A", cfg.Name);

            File.WriteAllText(path, "{not json");
            Assert.Null(store.Load());
        }
        finally { Directory.Delete(dir, true); }
    }

    [Fact]
    public void Removing_token_clears_it_on_disk()
    {
        string dir = Path.Combine(Path.GetTempPath(), "ok-test-" + Guid.NewGuid());
        try
        {
            var store = new ConfigStore(Path.Combine(dir, "config.json"), new ReverseProtector());
            var cfg = new AgentConfig { Token = "t" };
            store.Save(cfg);
            cfg.Token = null;
            store.Save(cfg);
            Assert.Null(store.Load()!.ProtectedToken);
        }
        finally { if (Directory.Exists(dir)) Directory.Delete(dir, true); }
    }
}
