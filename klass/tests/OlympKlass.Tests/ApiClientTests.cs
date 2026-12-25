using System.Net;
using System.Text;
using System.Text.Json;
using OlympKlass.Core.Protocol;

namespace OlympKlass.Tests;

public class ApiClientTests
{
    private static (ApiClient, FakeHandler) Make(string? token = "tok-1", string baseUrl = "https://example.test/")
    {
        var h = new FakeHandler();
        var api = new ApiClient(new HttpClient(h), baseUrl, "1.0.0") { Token = token };
        return (api, h);
    }

    [Fact]
    public void Default_base_url_is_the_site()
    {
        var api = new ApiClient(new HttpClient(new FakeHandler()));
        Assert.Equal("https://olymp.oshsu.kg/", api.BaseUri.ToString());
    }

    [Fact]
    public async Task Pair_sends_json_without_auth_and_parses_answer()
    {
        var (api, h) = Make(token: null, baseUrl: "https://example.test");
        h.Respond = _ => FakeHandler.Json(HttpStatusCode.OK, """{"token":"abc","id":17,"name":"ПК-01","owner":"Карабаев С.Э."}""");

        var r = await api.PairAsync(new PairRequest { Code = "123456", Name = "ПК-01", Machine = "m-1", Os = "Windows 11 Pro 23H2", Version = "1.0.0" });

        Assert.True(r.Ok);
        Assert.Equal("abc", r.Response!.Token);
        Assert.Equal(17, r.Response.Id);
        Assert.Equal("Карабаев С.Э.", r.Response.Owner);

        var req = Assert.Single(h.Requests);
        Assert.Equal(HttpMethod.Post, req.Method);
        Assert.Equal("https://example.test/pc/api/pair", req.Uri.ToString());
        Assert.Null(req.Auth);
        Assert.StartsWith("application/json", req.ContentType);
        Assert.Contains("OlympKlass/1.0.0", req.UserAgent);

        using var doc = JsonDocument.Parse(req.Body);
        var root = doc.RootElement;
        Assert.Equal("123456", root.GetProperty("code").GetString());
        Assert.Equal("ПК-01", root.GetProperty("name").GetString());
        Assert.Equal("m-1", root.GetProperty("machine").GetString());
        Assert.Equal("Windows 11 Pro 23H2", root.GetProperty("os").GetString());
        Assert.Equal("1.0.0", root.GetProperty("version").GetString());
        Assert.Equal(5, root.EnumerateObject().Count());
    }

    [Theory]
    [InlineData(400, """{"error":"Неверный код"}""", "Неверный код")]
    [InlineData(429, """{"error":"Слишком много попыток. Подождите минуту."}""", "Слишком много попыток. Подождите минуту.")]
    [InlineData(500, "oops", "Ошибка сервера (500)")]
    public async Task Pair_error_text_comes_as_is(int code, string body, string expected)
    {
        var (api, h) = Make(token: null);
        h.Respond = _ => FakeHandler.Json((HttpStatusCode)code, body);
        var r = await api.PairAsync(new PairRequest { Code = "000000", Name = "x" });
        Assert.False(r.Ok);
        Assert.Equal(expected, r.Error);
        Assert.Equal(code, r.StatusCode);
        Assert.False(r.NetworkError);
    }

    [Fact]
    public async Task Pair_network_failure_is_reported()
    {
        var (api, h) = Make(token: null);
        h.Respond = _ => throw new HttpRequestException("down");
        var r = await api.PairAsync(new PairRequest());
        Assert.False(r.Ok);
        Assert.True(r.NetworkError);
        Assert.Equal("Нет связи с сервером", r.Error);
    }

    [Fact]
    public async Task Poll_sends_bearer_and_body_and_parses_commands()
    {
        var (api, h) = Make();
        h.Respond = _ => FakeHandler.Json(HttpStatusCode.OK, """
            {"interval": 2, "watched": true, "thumb": 3, "live": {"session": "a1b2c3", "fps": 5}, "locked": true,
             "commands": [
               {"id": 12, "kind": "message", "text": "Привет", "full": true},
               {"id": 13, "kind": "clipboard", "text": "x=1"},
               {"id": 14, "kind": "file", "file": 5, "name": "задание.docx", "size": 12345},
               {"id": 15, "kind": "future-thing"}
             ]}
            """);

        var resp = await api.PollAsync(new PollRequest
        {
            User = "ivanov", Os = "Windows 11 Pro 23H2", Version = "1.0.0", Lan = "192.168.1.23",
            Screen = [1920, 1080], Locked = true, Done = [12, 13],
        });

        var req = Assert.Single(h.Requests);
        Assert.Equal("https://example.test/pc/api/poll", req.Uri.ToString());
        Assert.Equal("Bearer tok-1", req.Auth);
        using var doc = JsonDocument.Parse(req.Body);
        var root = doc.RootElement;
        Assert.Equal("ivanov", root.GetProperty("user").GetString());
        Assert.Equal("192.168.1.23", root.GetProperty("lan").GetString());
        Assert.Equal(1920, root.GetProperty("screen")[0].GetInt32());
        Assert.Equal(1080, root.GetProperty("screen")[1].GetInt32());
        Assert.True(root.GetProperty("locked").GetBoolean());
        Assert.Equal(new[] { 12, 13 }, root.GetProperty("done").EnumerateArray().Select(e => e.GetInt32()));
        Assert.Equal(9, root.EnumerateObject().Count());   // with mac and net

        Assert.Equal(2, resp.Interval);
        Assert.True(resp.Watched);
        Assert.Equal(3, resp.Thumb);
        Assert.Equal("a1b2c3", resp.Live!.Session);
        Assert.Equal(5, resp.Live.Fps);
        Assert.True(resp.Locked);
        Assert.Equal(4, resp.Commands.Count);
        Assert.Equal("message", resp.Commands[0].Kind);
        Assert.True(resp.Commands[0].Full);
        Assert.Equal("Привет", resp.Commands[0].Text);
        Assert.Equal(5, resp.Commands[2].File);
        Assert.Equal("задание.docx", resp.Commands[2].Name);
        Assert.Equal(12345, resp.Commands[2].Size);
        Assert.Equal("future-thing", resp.Commands[3].Kind);
    }

    [Fact]
    public async Task Poll_with_null_live_and_defaults()
    {
        var (api, h) = Make();
        h.Respond = _ => FakeHandler.Json(HttpStatusCode.OK, """{"interval": 15, "watched": false, "thumb": 0, "live": null, "locked": false, "commands": []}""");
        var resp = await api.PollAsync(new PollRequest());
        Assert.Null(resp.Live);
        Assert.Equal(15, resp.Interval);
        Assert.Empty(resp.Commands);
    }

    [Fact]
    public async Task Poll_401_throws_unpaired()
    {
        var (api, h) = Make();
        h.Respond = _ => FakeHandler.Json(HttpStatusCode.Unauthorized, """{"error":"unpaired"}""");
        await Assert.ThrowsAsync<UnpairedException>(() => api.PollAsync(new PollRequest()));
    }

    [Fact]
    public async Task Poll_500_throws_api_exception()
    {
        var (api, h) = Make();
        h.Respond = _ => FakeHandler.Json(HttpStatusCode.BadGateway, "<html>");
        var e = await Assert.ThrowsAsync<ApiException>(() => api.PollAsync(new PollRequest()));
        Assert.Equal(HttpStatusCode.BadGateway, e.Status);
    }

    [Fact]
    public async Task Calls_without_token_do_not_reach_the_network()
    {
        var (api, h) = Make(token: null);
        await Assert.ThrowsAsync<UnpairedException>(() => api.PollAsync(new PollRequest()));
        Assert.Empty(h.Requests);
    }

    [Fact]
    public async Task Thumb_posts_jpeg()
    {
        var (api, h) = Make();
        h.Respond = _ => new HttpResponseMessage(HttpStatusCode.NoContent);
        byte[] jpeg = [0xFF, 0xD8, 1, 2, 3, 0xFF, 0xD9];
        await api.PostThumbAsync(jpeg);
        var req = Assert.Single(h.Requests);
        Assert.Equal(HttpMethod.Post, req.Method);
        Assert.Equal("https://example.test/pc/api/thumb", req.Uri.ToString());
        Assert.Equal("image/jpeg", req.ContentType);
        Assert.Equal("Bearer tok-1", req.Auth);
        Assert.Equal(jpeg, req.Body);
    }

    [Fact]
    public async Task Thumb_401_throws_unpaired()
    {
        var (api, h) = Make();
        h.Respond = _ => FakeHandler.Json(HttpStatusCode.Unauthorized, """{"error":"unpaired"}""");
        await Assert.ThrowsAsync<UnpairedException>(() => api.PostThumbAsync([1]));
    }

    [Fact]
    public async Task File_download_copies_bytes()
    {
        var (api, h) = Make();
        var data = Encoding.UTF8.GetBytes(new string('z', 200_000));
        h.Respond = _ => new HttpResponseMessage(HttpStatusCode.OK) { Content = new ByteArrayContent(data) };
        using var ms = new MemoryStream();
        await api.DownloadFileAsync(5, ms);
        Assert.Equal(data, ms.ToArray());
        var req = Assert.Single(h.Requests);
        Assert.Equal(HttpMethod.Get, req.Method);
        Assert.Equal("https://example.test/pc/api/file/5", req.Uri.ToString());
        Assert.Equal("Bearer tok-1", req.Auth);
    }

    [Fact]
    public async Task File_404_and_401()
    {
        var (api, h) = Make();
        h.Respond = _ => new HttpResponseMessage(HttpStatusCode.NotFound);
        var e = await Assert.ThrowsAsync<ApiException>(() => api.DownloadFileAsync(9, new MemoryStream()));
        Assert.Equal(HttpStatusCode.NotFound, e.Status);

        h.Respond = _ => FakeHandler.Json(HttpStatusCode.Unauthorized, """{"error":"unpaired"}""");
        await Assert.ThrowsAsync<UnpairedException>(() => api.DownloadFileAsync(9, new MemoryStream()));
    }

    [Fact]
    public async Task Frame_posts_tiles_with_query_and_parses_events()
    {
        var (api, h) = Make();
        h.Respond = _ => FakeHandler.Json(HttpStatusCode.OK, """
            {"live": true, "key": true, "events": [
              {"t":"move","x":100,"y":200},{"t":"down","b":2},{"t":"up","b":0},{"t":"wheel","d":-120},
              {"t":"key","k":"KeyA","d":true},{"t":"text","s":"Привет"},{"t":"cad"},{"t":"zoom"}]}
            """);
        byte[] body = [1, 2, 3];
        var resp = await api.PostFrameAsync("a1 b/2", 1920, 1080, body);

        var req = Assert.Single(h.Requests);
        Assert.Equal("/pc/api/frame", req.Uri.AbsolutePath);
        Assert.Equal("?session=a1%20b%2F2&w=1920&h=1080", req.Uri.Query);
        Assert.Equal("application/octet-stream", req.ContentType);
        Assert.Equal(body, req.Body);
        Assert.Equal("Bearer tok-1", req.Auth);

        Assert.True(resp.Live);
        Assert.True(resp.Key);
        Assert.Equal(8, resp.Events.Count);
        Assert.Equal(InputEventType.Move, resp.Events[0].Type);
        Assert.Equal((100, 200), (resp.Events[0].X, resp.Events[0].Y));
        Assert.Equal(2, resp.Events[1].Button);
        Assert.Equal(InputEventType.Up, resp.Events[2].Type);
        Assert.Equal(-120, resp.Events[3].WheelDelta);
        Assert.Equal("KeyA", resp.Events[4].Code);
        Assert.True(resp.Events[4].Pressed);
        Assert.Equal("Привет", resp.Events[5].Text);
        Assert.Equal(InputEventType.Cad, resp.Events[6].Type);
        Assert.Equal(InputEventType.Unknown, resp.Events[7].Type);
    }

    [Fact]
    public async Task Frame_live_false_ends_and_401_throws()
    {
        var (api, h) = Make();
        h.Respond = _ => FakeHandler.Json(HttpStatusCode.OK, """{"live": false}""");
        var resp = await api.PostFrameAsync("s", 10, 10, []);
        Assert.False(resp.Live);
        Assert.Empty(resp.Events);

        h.Respond = _ => FakeHandler.Json(HttpStatusCode.Unauthorized, """{"error":"unpaired"}""");
        await Assert.ThrowsAsync<UnpairedException>(() => api.PostFrameAsync("s", 10, 10, []));
    }
}
