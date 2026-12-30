using System.Text;
using System.Text.Json;
using SIPSorcery.Net;

namespace OlympKlass.Core.Direct;

/// <summary>
/// The data channel of a direct link, the same on both sides: JSON and binary messages, files and folders both
/// ways (<see cref="FileReceiver"/>), one send of files at a time.
/// </summary>
public sealed class DirectChannel
{
    private const ulong MaxBuffered = 4UL << 20;
    private readonly RTCDataChannel _dc;
    private readonly SemaphoreSlim _sending = new(1, 1);
    private TaskCompletionSource<string?>? _fileResult;

    public DirectChannel(RTCDataChannel dc, Func<string?, string?> directoryFor)
    {
        _dc = dc;
        Receiver = new FileReceiver(directoryFor, Send);
        dc.onmessage += OnMessage;
    }

    public FileReceiver Receiver { get; }
    public bool Open => _dc.readyState == RTCDataChannelState.open;
    public ulong Buffered => _dc.bufferedAmount;

    /// <summary>A JSON message that is not about files: its "t" and the whole message (on a network thread).</summary>
    public event Action<string, JsonElement>? Message;
    /// <summary>A binary message that is not a piece of a file: its type byte and the bytes after it.</summary>
    public event Action<byte, byte[]>? Binary;
    public event Action<Exception>? Error;

    private void OnMessage(RTCDataChannel dc, DataChannelPayloadProtocols protocol, byte[] data)
    {
        try
        {
            if (protocol is DataChannelPayloadProtocols.WebRTC_String or DataChannelPayloadProtocols.WebRTC_String_Empty)
            {
                if (data.Length > 1 << 20) return;
                using var doc = JsonDocument.Parse(data);
                var root = doc.RootElement;
                if (root.ValueKind != JsonValueKind.Object) return;
                string t = root.TryGetProperty("t", out var tv) && tv.ValueKind == JsonValueKind.String ? tv.GetString() ?? "" : "";
                if (t is "file-ok") { _fileResult?.TrySetResult(null); return; }
                if (t is "file-error") { _fileResult?.TrySetResult(root.TryGetProperty("error", out var e) ? e.GetString() ?? "error" : "error"); return; }
                if (Receiver.Handle(t, root)) return;
                Message?.Invoke(t, root.Clone());
                return;
            }
            if (data.Length == 0) return;
            if (data[0] == DirectProtocol.FileType) Receiver.Chunk(data.AsSpan(1));
            else Binary?.Invoke(data[0], data);
        }
        catch (JsonException) { }
        catch (Exception e)
        {
            Error?.Invoke(e);
        }
    }

    public void Send(object value)
    {
        try
        {
            if (Open) _dc.send(JsonSerializer.Serialize(value, DirectProtocol.Options));
        }
        catch { }
    }

    public bool SendBinary(byte[] data)
    {
        try
        {
            if (!Open) return false;
            _dc.send(data);
            return true;
        }
        catch
        {
            return false;
        }
    }

    public void SendText(string json)
    {
        try { if (Open) _dc.send(json); } catch { }
    }

    /// <summary>One file; null when the other side saved it, otherwise why not.</summary>
    public async Task<string?> SendFileAsync(Stream data, string name, long size, string? to = null,
        IProgress<long>? progress = null, CancellationToken ct = default)
    {
        await _sending.WaitAsync(ct).ConfigureAwait(false);
        try
        {
            return await SendOneAsync(data, name, size, to, n => progress?.Report(n), ct).ConfigureAwait(false);
        }
        finally
        {
            _sending.Release();
        }
    }

    /// <summary>Files and folders with their structure. Returns how many files went and the first error.</summary>
    public async Task<(int Files, string? Error)> SendTreeAsync(IReadOnlyList<FileTree.Entry> entries, string? to,
        IProgress<(long Done, long Total)>? progress = null, CancellationToken ct = default)
    {
        long total = entries.Sum(e => e.Size), done = 0;
        int files = 0;
        await _sending.WaitAsync(ct).ConfigureAwait(false);
        try
        {
            foreach (var e in entries)
            {
                if (!Open) return (files, "closed");
                if (e.Directory)
                {
                    Send(new { t = "mkdir", name = e.Name, to });
                    continue;
                }
                FileStream fs;
                try { fs = new FileStream(e.FullPath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete); }
                catch { continue; }
                string? error;
                long start = done;
                await using (fs)
                    error = await SendOneAsync(fs, e.Name, fs.Length, to, sent => progress?.Report((start + sent, total)), ct).ConfigureAwait(false);
                done = start + e.Size;
                if (error is not null) return (files, error);
                files++;
            }
            return (files, null);
        }
        finally
        {
            _sending.Release();
        }
    }

    private async Task<string?> SendOneAsync(Stream data, string name, long size, string? to, Action<long>? onSent, CancellationToken ct)
    {
        if (!Open) return "closed";
        _fileResult = new TaskCompletionSource<string?>(TaskCreationOptions.RunContinuationsAsynchronously);
        Send(new { t = "file", name, size, to });
        var buf = new byte[DirectProtocol.FileChunkSize];
        long sent = 0;
        try
        {
            while (true)
            {
                int n = await data.ReadAsync(buf, ct).ConfigureAwait(false);
                if (n == 0) break;
                while (Open && _dc.bufferedAmount > MaxBuffered) await Task.Delay(5, ct).ConfigureAwait(false);
                if (!Open) return "closed";
                if (_fileResult.Task.IsCompleted) return _fileResult.Task.Result ?? "error";
                _dc.send(DirectProtocol.FileChunk(buf.AsSpan(0, n)));
                sent += n;
                onSent?.Invoke(sent);
            }
            Send(new { t = "file-end" });
            var done = await Task.WhenAny(_fileResult.Task, Task.Delay(TimeSpan.FromSeconds(60), ct)).ConfigureAwait(false);
            return done == _fileResult.Task ? _fileResult.Task.Result : "timeout";
        }
        catch (OperationCanceledException)
        {
            Send(new { t = "file-cancel" });
            throw;
        }
    }

    public void Closed() => _fileResult?.TrySetResult("closed");

    public static string Utf8(byte[] data) => Encoding.UTF8.GetString(data);
}
