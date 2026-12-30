using System.Net.Http;
using System.IO;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using OlympKlass.Core.Direct;
using OlympKlass.Core.Teacher;

namespace OlympKlass.Teacher;

/// <summary>
/// Small screenshots of the open group: a direct link to every computer that has one (the site only introduces
/// them), the site's copy for the others. Links are made a few at a time and closed when the group changes.
/// </summary>
internal sealed class ThumbHub(TeacherApi api, Dispatcher ui) : IDisposable
{
    private const int Interval = 3;
    private const int Connecting = 6;
    private static readonly TimeSpan RetryDirect = TimeSpan.FromMinutes(2);

    private readonly Dictionary<int, DirectClient> _links = [];
    private readonly Dictionary<int, DateTime> _failed = [];
    private readonly Dictionary<int, long> _relayVersion = [];
    private readonly HashSet<int> _pending = [];
    private readonly SemaphoreSlim _slots = new(Connecting);
    private readonly CancellationTokenSource _cts = new();
    private Dictionary<int, PcTile> _shown = [];

    public void Show(List<PcTile> tiles)
    {
        if (_cts.IsCancellationRequested) return;
        _shown = tiles.ToDictionary(t => t.Id);
        foreach (var id in _links.Keys.Where(id => !_shown.TryGetValue(id, out var t) || !t.Online).ToList())
        {
            _links[id].Dispose();
            _links.Remove(id);
        }
        foreach (var tile in tiles)
        {
            if (!tile.Online)
            {
                tile.Direct = false;
                continue;
            }
            if (_links.ContainsKey(tile.Id))
            {
                tile.Direct = true;
                continue;
            }
            tile.Direct = false;
            bool recentlyFailed = _failed.TryGetValue(tile.Id, out var when) && DateTime.UtcNow - when < RetryDirect;
            if (!recentlyFailed && _pending.Add(tile.Id)) _ = ConnectAsync(tile.Id);
            // Until (or instead of) the direct link: the site's copy when it changed.
            if (tile.Info.Thumb > 0 && (!_relayVersion.TryGetValue(tile.Id, out long v) || v != tile.Info.Thumb))
            {
                _relayVersion[tile.Id] = tile.Info.Thumb;
                _ = RelayAsync(tile.Id);
            }
        }
    }

    private async Task ConnectAsync(int id)
    {
        var ct = _cts.Token;
        try
        {
            await _slots.WaitAsync(ct);
            try
            {
                if (!_shown.ContainsKey(id)) return;
                var link = await DirectClient.ConnectAsync(api.Signal(id, "thumb"), ct: ct);
                if (link is null)
                {
                    _failed[id] = DateTime.UtcNow;
                    return;
                }
                await ui.InvokeAsync(() =>
                {
                    if (_cts.IsCancellationRequested || !_shown.TryGetValue(id, out var tile) || !tile.Online)
                    {
                        link.Dispose();
                        return;
                    }
                    _links[id] = link;
                    tile.Direct = true;
                    link.Thumb += jpeg => SetImage(id, jpeg);
                    link.Closed += () => ui.BeginInvoke(() =>
                    {
                        if (_links.TryGetValue(id, out var l) && ReferenceEquals(l, link)) _links.Remove(id);
                        if (_shown.TryGetValue(id, out var t)) t.Direct = false;
                    });
                    link.SetThumbs(Interval);
                });
            }
            finally
            {
                _slots.Release();
            }
        }
        catch (OperationCanceledException) { }
        catch
        {
            _failed[id] = DateTime.UtcNow;
        }
        finally
        {
            await ui.InvokeAsync(() => _pending.Remove(id));
        }
    }

    private async Task RelayAsync(int id)
    {
        try
        {
            var jpeg = await api.ThumbAsync(id, _cts.Token);
            if (jpeg is not null) SetImage(id, jpeg);
        }
        catch { }
    }

    private void SetImage(int id, byte[] jpeg)
    {
        var image = Decode(jpeg);
        if (image is null) return;
        ui.BeginInvoke(() =>
        {
            if (_shown.TryGetValue(id, out var tile)) tile.Thumb = image;
        });
    }

    internal static BitmapSource? Decode(byte[] jpeg)
    {
        try
        {
            var img = new BitmapImage();
            img.BeginInit();
            img.CacheOption = BitmapCacheOption.OnLoad;
            img.StreamSource = new MemoryStream(jpeg);
            img.EndInit();
            img.Freeze();
            return img;
        }
        catch
        {
            return null;
        }
    }

    /// <summary>Sends a file over the direct link of this computer; false when there is none (use the site).</summary>
    public async Task<bool> SendFileAsync(int id, FileInfo file)
    {
        if (!_links.TryGetValue(id, out var link) || !link.Open) return false;
        try
        {
            await using var fs = file.OpenRead();
            return await link.SendFileAsync(fs, file.Name, file.Length) is null;
        }
        catch
        {
            return false;
        }
    }

    public void Dispose()
    {
        _cts.Cancel();
        foreach (var l in _links.Values) l.Dispose();
        _links.Clear();
    }
}
