using System.Net;
using System.Text;
using OlympKlass.Core.Protocol;
using OlympKlass.Core.Teacher;
using OlympKlass.Core.Util;

namespace OlympKlass.Tests;

public class TeacherTests
{
    [Fact]
    public void Computers_sort_like_a_class_reads_them()
    {
        var names = new[] { "ПК-10", "ПК-2", "пк-1", "Учитель", "ПК-02b" };
        var sorted = names.OrderBy(n => n, Comparer<string>.Create(PcList.NaturalCompare)).ToArray();
        Assert.Equal(["пк-1", "ПК-2", "ПК-02b", "ПК-10", "Учитель"], sorted);
    }

    [Fact]
    public void Search_finds_by_name_pupil_and_address()
    {
        var pcs = new[]
        {
            new PcInfo { Id = 1, Name = "ПК-1", User = "Айгерим", Lan = "192.168.1.11" },
            new PcInfo { Id = 2, Name = "ПК-2", User = "Бакыт", Lan = "192.168.1.12" },
        };
        Assert.Equal([2], PcList.View(pcs, "бак").Select(p => p.Id));
        Assert.Equal([1], PcList.View(pcs, "1.11").Select(p => p.Id));
        Assert.Equal([1], PcList.View(pcs, "пк айг").Select(p => p.Id));
        Assert.Equal(2, PcList.View(pcs, "  ").Count);
    }

    [Fact]
    public void Tile_note_says_who_locked_or_watches()
    {
        Assert.Equal("заблокировал Иванов", PcList.Note(new PcInfo { Online = true, LockedBy = "Иванов", LiveBy = "Петров" }));
        Assert.Equal("смотрит Петров", PcList.Note(new PcInfo { Online = true, LiveBy = "Петров" }));
        Assert.Equal("не в сети", PcList.Note(new PcInfo { Online = false, User = "x" }));
        Assert.Equal("x", PcList.Note(new PcInfo { Online = true, User = "x" }));
    }

    [Theory]
    [InlineData(0x41, false, "KeyA")]
    [InlineData(0x0D, false, "Enter")]
    [InlineData(0x0D, true, "NumpadEnter")]
    [InlineData(0x5B, true, "MetaLeft")]
    [InlineData(0xA3, true, "ControlRight")]
    [InlineData(0x25, true, "ArrowLeft")]
    [InlineData(0x2E, true, "Delete")]
    [InlineData(0x11, false, "ControlLeft")]
    public void Keys_map_back_to_browser_codes(int vk, bool extended, string code)
    {
        Assert.Equal(code, KeyMap.CodeFor(vk, extended));
        if (code != "ControlLeft" || vk != 0x11)
        {
            Assert.True(KeyMap.TryGet(code, out var k));
            Assert.Equal(vk, k.Vk);
        }
    }

    private sealed class Queue : HttpMessageHandler
    {
        private readonly Queue<HttpResponseMessage> _answers = new();
        public readonly List<(Uri Uri, string? Scheme, string? Parameter)> Seen = [];
        public readonly List<string> Bodies = [];

        public void Respond(HttpStatusCode code, string json) =>
            _answers.Enqueue(new HttpResponseMessage(code) { Content = new StringContent(json, Encoding.UTF8, "application/json") });

        public void Enqueue(HttpResponseMessage r) => _answers.Enqueue(r);

        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct)
        {
            Seen.Add((request.RequestUri!, request.Headers.Authorization?.Scheme, request.Headers.Authorization?.Parameter));
            Bodies.Add(request.Content is null ? "" : await request.Content.ReadAsStringAsync(ct));
            return _answers.Dequeue();
        }
    }

    private static (TeacherApi Api, Queue Handler) Api()
    {
        var h = new Queue();
        var api = new TeacherApi(new HttpClient(h), "https://olymp.example/", "1.0.5") { Token = "tok" };
        return (api, h);
    }

    [Fact]
    public async Task Sign_in_waits_then_gets_the_key_once()
    {
        var (api, h) = Api();
        h.Respond(HttpStatusCode.OK, "{\"code\":\"ABCD-EFGH\",\"secret\":\"s1\",\"url\":\"https://olymp.example/pc/app/allow/ABCD-EFGH\",\"interval\":2,\"expires\":600}");
        var start = await api.StartLoginAsync("NOTEBOOK");
        Assert.Equal("ABCD-EFGH", start.Code);
        Assert.Null(h.Seen[^1].Scheme);
        Assert.Contains("\"name\":\"NOTEBOOK\"", h.Bodies[^1]);

        h.Respond(HttpStatusCode.Accepted, "{\"wait\":true}");
        Assert.Equal(LoginState.Waiting, (await api.PollLoginAsync("s1")).State);
        h.Respond(HttpStatusCode.OK, "{\"token\":\"T\",\"username\":\"samat\",\"name\":\"Самат\"}");
        var done = await api.PollLoginAsync("s1");
        Assert.Equal((LoginState.Done, "T", "Самат"), (done.State, done.Token, done.Name));
        h.Respond(HttpStatusCode.Gone, "{\"error\":\"Код устарел\"}");
        var gone = await api.PollLoginAsync("s1");
        Assert.Equal((LoginState.Gone, "Код устарел"), (gone.State, gone.Error));
    }

    [Fact]
    public async Task Calls_carry_the_teacher_key_and_read_the_state()
    {
        var (api, h) = Api();
        h.Respond(HttpStatusCode.OK, "{\"room\":\"5\",\"computers\":[{\"id\":3,\"name\":\"ПК-3\",\"group\":5,\"online\":true,\"mine\":false,\"locked_by\":\"Иванов\"}],\"groups\":[{\"id\":5,\"name\":\"9А\",\"total\":1,\"online\":1,\"shared\":true,\"owner\":\"Иванов\"}],\"total\":7,\"online\":2,\"none\":{\"total\":1,\"online\":0}}");
        var state = await api.StateAsync("5");
        Assert.Equal("Teacher", h.Seen[^1].Scheme);
        Assert.Equal("tok", h.Seen[^1].Parameter);
        Assert.EndsWith("/pc/state?room=5", h.Seen[^1].Uri.ToString());
        Assert.False(state.Computers[0].Mine);
        Assert.Equal("Иванов", state.Computers[0].LockedBy);
        Assert.True(state.Groups[0].Shared);
        Assert.Equal(7, state.Total);
    }

    [Fact]
    public async Task Actions_send_json_and_errors_carry_the_sites_text()
    {
        var (api, h) = Api();
        h.Respond(HttpStatusCode.OK, "{\"ok\":true,\"count\":2}");
        Assert.Equal(2, await api.ActionAsync("message", [1, 2], text: "Тест", full: true));
        Assert.Contains("\"action\":\"message\"", h.Bodies[^1]);
        Assert.Contains("\"ids\":[1,2]", h.Bodies[^1]);
        Assert.Contains("\"full\":true", h.Bodies[^1]);

        h.Respond(HttpStatusCode.BadRequest, "{\"error\":\"Компьютеры не выбраны\"}");
        var e = await Assert.ThrowsAsync<TeacherApiException>(() => api.ActionAsync("lock", []));
        Assert.Equal("Компьютеры не выбраны", e.Message);

        h.Respond(HttpStatusCode.Unauthorized, "{\"error\":\"unauthorized\"}");
        await Assert.ThrowsAsync<TeacherUnauthorizedException>(() => api.StateAsync("all"));
    }

    [Fact]
    public async Task Groups_and_access_use_form_fields()
    {
        var (api, h) = Api();
        h.Respond(HttpStatusCode.OK, "{\"ok\":true,\"id\":9,\"name\":\"9Б\"}");
        Assert.Equal(9, await api.GroupAsync(null, "9Б"));
        Assert.Equal("name=9%D0%91", h.Bodies[^1]);
        h.Respond(HttpStatusCode.OK, "{\"ok\":true,\"share\":[{\"username\":\"aibek\",\"name\":\"Айбек\"}]}");
        var share = await api.ShareAsync(9, "aibek");
        Assert.Equal("Айбек", share.Single().Name);
        Assert.Equal("id=9&username=aibek", h.Bodies[^1]);
    }

    [Fact]
    public async Task Relay_frame_reads_its_headers()
    {
        var (api, h) = Api();
        var resp = new HttpResponseMessage(HttpStatusCode.OK) { Content = new ByteArrayContent([1, 2, 3]) };
        resp.Headers.Add("X-Seq", "42");
        resp.Headers.Add("X-Screen", "1920x1080");
        resp.Headers.Add("X-Online", "1");
        h.Enqueue(resp);
        var f = await api.FrameAsync(3, 0);
        Assert.Equal((42L, 1920, 1080, true, 3), (f.Seq, f.Width, f.Height, f.Online, f.Tiles.Length));
    }

    [Fact]
    public async Task Signal_waits_for_the_answer_and_gives_up_on_an_error()
    {
        var (api, h) = Api();
        h.Respond(HttpStatusCode.OK, "{\"id\":\"abc\"}");
        h.Respond(HttpStatusCode.NoContent, "");
        h.Respond(HttpStatusCode.OK, "{\"sdp\":\"ANSWER\"}");
        Assert.Equal("ANSWER", await api.Signal(3, "live")("OFFER", CancellationToken.None));
        Assert.Contains("\"kind\":\"live\"", h.Bodies[0]);

        h.Respond(HttpStatusCode.OK, "{\"id\":\"abd\"}");
        h.Respond(HttpStatusCode.OK, "{\"error\":\"busy\"}");
        Assert.Null(await api.Signal(3, "thumb")("OFFER", CancellationToken.None));
    }
}
