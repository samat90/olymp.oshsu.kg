using System.ServiceProcess;
using OlympKlass.Win;

namespace OlympKlass.Service;

internal sealed class AgentService : ServiceBase
{
    private CancellationTokenSource? _cts;
    private Task? _task;

    public AgentService()
    {
        ServiceName = AppPaths.ServiceName;
        CanStop = true;
        CanShutdown = true;
        AutoLog = false;
    }

    protected override void OnStart(string[] args)
    {
        _cts = new CancellationTokenSource();
        var token = _cts.Token;
        _task = Task.Run(async () =>
        {
            using var agent = new Agent();
            try
            {
                await agent.RunAsync(token).ConfigureAwait(false);
            }
            catch (Exception e)
            {
                AppLog.Error("agent crashed", e);
                // Let the service manager restart us (recovery: restart after 5 s).
                Environment.Exit(1);
            }
        });
    }

    protected override void OnStop()
    {
        _cts?.Cancel();
        try { _task?.Wait(TimeSpan.FromSeconds(10)); } catch { }
    }

    protected override void OnShutdown() => OnStop();
}
