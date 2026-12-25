using System.Security.Cryptography;
using OlympKlass.Core.Direct;
using OlympKlass.Core.Protocol;
using OlympKlass.Core.Screen;

namespace OlympKlass.Tests;

public class DirectTests
{
    private sealed class FakeHost : IDirectHost
    {
        public readonly List<InputEvent> Input = [];
        public readonly List<string> Dropped = [];
        public int Cad;
        public string Dir = Path.Combine(Path.GetTempPath(), "olymp-direct-" + Guid.NewGuid().ToString("N"));
        public readonly byte[] Tile = [0xFF, 0xD8, 1, 2, 3, 0xFF, 0xD9];

        public Task<DirectFrame?> CaptureFrameAsync(string stream, bool full, int quality, CancellationToken ct)
        {
            Assert.StartsWith("d:", stream);
            Assert.Equal(DirectProtocol.DirectQuality, quality);
            var tiles = full
                ? TileCodec.Encode([new TileRecord(new TileRect(0, 0, 128, 128), Tile), new TileRecord(new TileRect(128, 0, 128, 128), Tile)])
                : [];
            return Task.FromResult<DirectFrame?>(new DirectFrame(256, 128, full ? 2 : 0, tiles));
        }

        public void DropStream(string stream) { lock (Dropped) Dropped.Add(stream); }
        public Task<byte[]?> CaptureThumbAsync(CancellationToken ct) => Task.FromResult<byte[]?>([0xFF, 0xD8, 9, 0xFF, 0xD9]);
        public Task SendInputAsync(IReadOnlyList<InputEvent> events, CancellationToken ct)
        {
            lock (Input) Input.AddRange(events);
            return Task.CompletedTask;
        }
        public void CtrlAltDel() => Interlocked.Increment(ref Cad);
        public string DownloadDirectory() => Dir;
        public (int Width, int Height) ScreenSize => (256, 128);

        public string Explorer = Path.Combine(Path.GetTempPath(), "olymp-explorer-" + Guid.NewGuid().ToString("N"));
        public (int X, int Y)? DroppedAt;
        public Task<string?> DropFolderAsync(int x, int y, CancellationToken ct)
        {
            DroppedAt = (x, y);
            Directory.CreateDirectory(Explorer);
            return Task.FromResult<string?>(x > 100 ? Explorer : null);
        }

        public string Clip = Path.Combine(Path.GetTempPath(), "olymp-clip-" + Guid.NewGuid().ToString("N"));
        public string ClipDirectory() { Directory.CreateDirectory(Clip); return Clip; }
        public readonly List<ClipContent> SetClips = [];
        public Task SetClipboardAsync(ClipContent content, CancellationToken ct)
        {
            lock (SetClips) SetClips.Add(content);
            return Task.CompletedTask;
        }
        public event Action<ClipContent>? ClipboardChanged;
        public void Copy(ClipContent c) => ClipboardChanged?.Invoke(c);

        public void Clean()
        {
            foreach (var d in new[] { Dir, Explorer, Clip }) try { Directory.Delete(d, true); } catch { }
        }
    }

    private static async Task<(DirectClient Client, DirectSession Session, FakeHost Host)> Connect()
    {
        var host = new FakeHost();
        DirectSession? session = null;
        var client = await DirectClient.ConnectAsync(async (offer, ct) =>
        {
            var (s, answer) = await DirectSession.AcceptAsync("t1", offer, host, null, ct);
            session = s;
            return answer;
        }, TimeSpan.FromSeconds(10));
        Assert.NotNull(client);
        Assert.NotNull(session);
        return (client!, session!, host);
    }

    private static async Task Until(Func<bool> condition, int ms = 8000)
    {
        var end = DateTime.UtcNow.AddMilliseconds(ms);
        while (!condition() && DateTime.UtcNow < end) await Task.Delay(20);
        Assert.True(condition());
    }

    [Fact]
    public async Task Screen_input_and_files_go_over_the_channel()
    {
        var (client, session, host) = await Connect();
        try
        {
            await Until(() => client.ScreenWidth == 256);
            List<TileRecord>? got = null;
            client.Frame += (w, h, tiles) => { if (tiles.Count > 0) got = tiles; };
            client.StartLive(15);
            await Until(() => got is not null);
            Assert.Equal(2, got!.Count);
            Assert.Equal(host.Tile, got[0].Data);
            Assert.True(session.Live);

            client.SendInput([InputEvent.Move(10, 20), InputEvent.Down(0), InputEvent.Up(0), InputEvent.Cad()]);
            await Until(() => { lock (host.Input) return host.Input.Count == 3; });
            Assert.Equal(1, host.Cad);

            byte[]? thumb = null;
            client.Thumb += j => thumb = j;
            client.SetThumbs(1);
            await Until(() => thumb is not null);
            Assert.Equal(0xD8, thumb![1]);

            var data = RandomNumberGenerator.GetBytes(300_000);
            var error = await client.SendFileAsync(new MemoryStream(data), "../отчёт.docx", data.Length);
            Assert.Null(error);
            var saved = Directory.GetFiles(host.Dir);
            Assert.Single(saved);
            Assert.Equal("отчёт.docx", Path.GetFileName(saved[0]));
            Assert.Equal(data, File.ReadAllBytes(saved[0]));
        }
        finally
        {
            client.Dispose();
            await Until(() => !session.Open);
            Assert.Contains("d:t1", host.Dropped);
            host.Clean();
        }
    }

    private static string Tree()
    {
        string root = Path.Combine(Path.GetTempPath(), "olymp-src-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(Path.Combine(root, "Задание", "Картинки"));
        Directory.CreateDirectory(Path.Combine(root, "Задание", "Пустая"));
        File.WriteAllText(Path.Combine(root, "Задание", "readme.txt"), "условие");
        File.WriteAllBytes(Path.Combine(root, "Задание", "Картинки", "a.png"), RandomNumberGenerator.GetBytes(200_000));
        File.WriteAllText(Path.Combine(root, "список.txt"), "1, 2, 3");
        return root;
    }

    [Fact]
    public async Task Files_and_folders_dropped_on_the_screen_land_in_the_folder_under_the_cursor()
    {
        var (client, session, host) = await Connect();
        string src = Tree();
        try
        {
            Directory.CreateDirectory(host.Explorer);
            Directory.CreateDirectory(Path.Combine(host.Explorer, "Задание"));
            var (files, dir, error) = await client.DropAsync(500, 300,
                [Path.Combine(src, "Задание"), Path.Combine(src, "список.txt")]);
            Assert.Null(error);
            Assert.Equal(3, files);
            Assert.Equal((500, 300), host.DroppedAt);
            Assert.Equal(Path.GetFileName(host.Explorer), dir);
            // The folder that was already there stays; the new one gets « (2)».
            string got = Path.Combine(host.Explorer, "Задание (2)");
            Assert.Equal("условие", File.ReadAllText(Path.Combine(got, "readme.txt")));
            Assert.Equal(File.ReadAllBytes(Path.Combine(src, "Задание", "Картинки", "a.png")), File.ReadAllBytes(Path.Combine(got, "Картинки", "a.png")));
            Assert.True(Directory.Exists(Path.Combine(got, "Пустая")));
            Assert.Equal("1, 2, 3", File.ReadAllText(Path.Combine(host.Explorer, "список.txt")));

            // Off any Explorer window: the «От учителя» folder.
            var (files2, _, error2) = await client.DropAsync(10, 10, [Path.Combine(src, "список.txt")]);
            Assert.Null(error2);
            Assert.Equal(1, files2);
            Assert.True(File.Exists(Path.Combine(host.Dir, "список.txt")));
        }
        finally
        {
            client.Dispose();
            session.Dispose();
            host.Clean();
            Directory.Delete(src, true);
        }
    }

    [Fact]
    public async Task The_clipboard_goes_both_ways_with_text_pictures_and_files()
    {
        var (client, session, host) = await Connect();
        string src = Tree();
        string teacherClip = Path.Combine(Path.GetTempPath(), "olymp-tclip-" + Guid.NewGuid().ToString("N"));
        try
        {
            // Teacher → pupil.
            Assert.Null(await client.SendClipboardAsync(new ClipContent(Text: "print('Салам')")));
            Assert.Null(await client.SendClipboardAsync(new ClipContent(Png: [0x89, 0x50, 0x4E, 0x47, 1, 2, 3])));
            Assert.Null(await client.SendClipboardAsync(new ClipContent(Files: [Path.Combine(src, "Задание"), Path.Combine(src, "список.txt")])));
            await Until(() => { lock (host.SetClips) return host.SetClips.Count == 3; });
            Assert.Equal("print('Салам')", host.SetClips[0].Text);
            Assert.Equal(0x89, host.SetClips[1].Png![0]);
            var files = host.SetClips[2].Files!;
            Assert.Equal(2, files.Count);
            Assert.All(files, f => Assert.StartsWith(host.Clip, f));
            Assert.True(File.Exists(Path.Combine(host.Clip, "Задание", "Картинки", "a.png")));

            // Pupil → teacher only while the teacher controls the screen and asked for it.
            var got = new List<ClipContent>();
            client.Clipboard += c => { lock (got) got.Add(c); };
            host.Copy(new ClipContent(Text: "не должно уйти"));
            client.StartLive();
            client.SetClipboardSync(true);
            await Until(() => session.Live);
            await Task.Delay(200);
            host.Copy(new ClipContent(Text: "ответ"));
            host.Copy(new ClipContent(Files: [Path.Combine(src, "Задание")]));
            await Until(() => { lock (got) return got.Count == 2; });
            Assert.Equal("ответ", got[0].Text);
            Assert.Single(got[1].Files!);
            Assert.True(File.Exists(Path.Combine(got[1].Files![0], "Картинки", "a.png")));
        }
        finally
        {
            client.Dispose();
            session.Dispose();
            host.Clean();
            Directory.Delete(src, true);
        }
    }

    [Fact]
    public void Names_cannot_leave_the_target_folder()
    {
        string root = Path.Combine(Path.GetTempPath(), "olymp-recv-" + Guid.NewGuid().ToString("N"));
        var replies = new List<string>();
        var r = new FileReceiver(_ => root, o => replies.Add(System.Text.Json.JsonSerializer.Serialize(o)));
        try
        {
            using (var doc = System.Text.Json.JsonDocument.Parse("{\"t\":\"file\",\"name\":\"../../evil.txt\",\"size\":3,\"to\":\"drop\"}"))
                r.Handle("file", doc.RootElement);
            r.Chunk([1, 2, 3]);
            using (var doc = System.Text.Json.JsonDocument.Parse("{\"t\":\"file-end\"}"))
                r.Handle("file-end", doc.RootElement);
            Assert.Contains(replies, x => x.Contains("file-ok"));
            Assert.False(File.Exists(Path.Combine(Path.GetTempPath(), "evil.txt")));
            Assert.Single(Directory.GetFiles(root, "*", SearchOption.AllDirectories));
            Assert.StartsWith(root, Directory.GetFiles(root, "*", SearchOption.AllDirectories)[0]);
        }
        finally
        {
            try { Directory.Delete(root, true); } catch { }
        }
    }

    [Fact]
    public async Task A_wrong_size_drops_the_file()
    {
        var (client, session, host) = await Connect();
        try
        {
            var error = await client.SendFileAsync(new MemoryStream(new byte[10]), "a.txt", 5);
            Assert.NotNull(error);
            Assert.False(Directory.Exists(host.Dir) && Directory.GetFiles(host.Dir).Length > 0);
        }
        finally
        {
            client.Dispose();
            session.Dispose();
            host.Clean();
        }
    }

    [Fact]
    public async Task No_answer_means_no_direct_link()
    {
        var client = await DirectClient.ConnectAsync((_, _) => Task.FromResult<string?>(null), TimeSpan.FromSeconds(2));
        Assert.Null(client);
    }

    [Fact]
    public async Task Not_a_data_channel_offer_is_refused()
    {
        var (s, answer) = await DirectSession.AcceptAsync("x", "v=0\r\n", new FakeHost());
        Assert.Null(s);
        Assert.Null(answer);
    }

    [Fact]
    public void Frames_split_into_messages_with_whole_tiles()
    {
        var big = new byte[90_000];
        var tiles = TileCodec.Encode(Enumerable.Range(0, 5).Select(i => new TileRecord(new TileRect(i * 128, 0, 128, 128), big)));
        var msgs = DirectProtocol.FrameMessages(1920, 1080, tiles);
        Assert.Equal(3, msgs.Count);
        int count = 0;
        foreach (var m in msgs)
        {
            Assert.True(m.Length <= DirectProtocol.MaxMessage);
            Assert.True(DirectProtocol.TryParseFrame(m, out int w, out int h, out var t));
            Assert.Equal((1920, 1080), (w, h));
            count += t.Count;
        }
        Assert.Equal(5, count);
    }
}
