using System.Net;
using System.Security.Cryptography;
using OlympKlass.Core.Agent;
using OlympKlass.Core.Protocol;

namespace OlympKlass.Tests;

public class UpdateTests
{
    private const string Url = "https://github.com/samat90/olymp.oshsu.kg/releases/download/klass-1.0.5/OlympKlass.exe";
    private static readonly DateTime Now = new(2027, 1, 10, 9, 0, 0, DateTimeKind.Utc);

    private static byte[] Exe(int size = 4096)
    {
        var data = new byte[size];
        new Random(7).NextBytes(data);
        data[0] = (byte)'M';
        data[1] = (byte)'Z';
        return data;
    }

    private static UpdateInfo OfferFor(byte[] data, string version = "1.0.5") => new()
    {
        Version = version, Url = Url, Size = data.Length,
        Sha256 = Convert.ToHexStringLower(SHA256.HashData(data)),
    };

    [Theory]
    [InlineData("1.0.5", "1.0.4", true)]
    [InlineData("1.0.10", "1.0.9", true)]
    [InlineData("1.1.0", "1.0.99", true)]
    [InlineData("1.0.4", "1.0.4", false)]
    [InlineData("1.0.3", "1.0.4", false)]
    [InlineData("v1.0.5", "1.0.4", true)]
    [InlineData("klass-8ce9eb913", "1.0.0", false)]
    [InlineData("", "1.0.0", false)]
    [InlineData("1.0", "1.0.0", false)]
    public void Only_a_higher_version_is_newer(string remote, string local, bool newer)
    {
        Assert.Equal(newer, Updates.IsNewer(remote, local));
    }

    [Theory]
    [InlineData(Url, true)]
    [InlineData("http://github.com/samat90/olymp.oshsu.kg/releases/download/x/OlympKlass.exe", false)]
    [InlineData("https://github.com/someone/else/releases/download/x/OlympKlass.exe", false)]
    [InlineData("https://github.com.evil.test/samat90/olymp.oshsu.kg/releases/download/x/a.exe", false)]
    [InlineData("https://github.com/samat90/olymp.oshsu.kg/releases/download/../../x.exe", false)]
    [InlineData("https://olymp.oshsu.kg/media/OlympKlass.exe", false)]
    [InlineData("", false)]
    public void The_file_comes_only_from_the_releases_of_the_program(string url, bool allowed)
    {
        Assert.Equal(allowed, Updates.UrlAllowed(url));
    }

    [Fact]
    public void An_offer_is_taken_when_newer_and_described()
    {
        var offer = OfferFor(Exe());
        Assert.True(Updates.ShouldStart(offer, "1.0.4", live: false, lastTry: null, Now));
    }

    [Fact]
    public void No_update_while_the_teacher_controls_the_screen()
    {
        Assert.False(Updates.ShouldStart(OfferFor(Exe()), "1.0.4", live: true, lastTry: null, Now));
    }

    [Fact]
    public void No_update_without_offer_or_to_the_same_version()
    {
        Assert.False(Updates.ShouldStart(null, "1.0.4", false, null, Now));
        Assert.False(Updates.ShouldStart(OfferFor(Exe(), "1.0.4"), "1.0.4", false, null, Now));
    }

    [Fact]
    public void A_failed_try_waits_ten_minutes()
    {
        var offer = OfferFor(Exe());
        Assert.False(Updates.ShouldStart(offer, "1.0.4", false, Now.AddMinutes(-5), Now));
        Assert.True(Updates.ShouldStart(offer, "1.0.4", false, Now.AddMinutes(-11), Now));
    }

    [Fact]
    public void A_failed_update_says_why_in_the_teachers_words()
    {
        Assert.Equal("нет доступа к GitHub", Updates.Describe(new HttpRequestException("x")));
        Assert.Equal("GitHub ответил 403",
            Updates.Describe(new HttpRequestException("x", null, System.Net.HttpStatusCode.Forbidden)));
    }

    [Fact]
    public void An_offer_without_hash_or_size_is_refused()
    {
        var offer = OfferFor(Exe());
        offer.Sha256 = "abc";
        Assert.False(Updates.ShouldStart(offer, "1.0.4", false, null, Now));
        offer = OfferFor(Exe());
        offer.Sha256 = offer.Sha256.ToUpperInvariant();
        Assert.False(Updates.ShouldStart(offer, "1.0.4", false, null, Now));
        offer = OfferFor(Exe());
        offer.Size = 0;
        Assert.False(Updates.ShouldStart(offer, "1.0.4", false, null, Now));
        offer.Size = Updates.MaxSize + 1;
        Assert.False(Updates.ShouldStart(offer, "1.0.4", false, null, Now));
    }

    [Fact]
    public void The_downloaded_file_must_match_size_hash_and_be_a_program()
    {
        var data = Exe();
        var offer = OfferFor(data);
        Assert.True(Updates.FileMatches(new MemoryStream(data), offer));

        var changed = (byte[])data.Clone();
        changed[100] ^= 1;
        Assert.False(Updates.FileMatches(new MemoryStream(changed), offer));

        Assert.False(Updates.FileMatches(new MemoryStream(data[..^1]), offer));

        var text = (byte[])data.Clone();
        text[0] = (byte)'#';
        Assert.False(Updates.FileMatches(new MemoryStream(text), OfferFor(text)));
    }

    [Fact]
    public async Task The_poll_answer_carries_the_offer()
    {
        var h = new FakeHandler();
        var api = new ApiClient(new HttpClient(h), "https://example.test/", "1.0.4") { Token = "t" };
        h.Respond = _ => FakeHandler.Json(HttpStatusCode.OK,
            "{\"interval\":15,\"locked\":false,\"commands\":[],\"update\":{\"version\":\"1.0.5\",\"url\":\"" + Url +
            "\",\"sha256\":\"" + new string('a', 64) + "\",\"size\":123}}");
        var resp = await api.PollAsync(new PollRequest());
        Assert.NotNull(resp.Update);
        Assert.Equal("1.0.5", resp.Update!.Version);
        Assert.Equal(Url, resp.Update.Url);
        Assert.Equal(123, resp.Update.Size);
    }

    [Fact]
    public async Task No_offer_in_a_plain_poll_answer()
    {
        var h = new FakeHandler();
        var api = new ApiClient(new HttpClient(h), "https://example.test/", "1.0.4") { Token = "t" };
        h.Respond = _ => FakeHandler.Json(HttpStatusCode.OK, "{\"interval\":15,\"commands\":[]}");
        Assert.Null((await api.PollAsync(new PollRequest())).Update);
    }
}

public class AppInfoTests
{
    [Fact]
    public void Entry_in_windows_apps_names_the_program_and_its_removal()
    {
        var v = OlympKlass.Core.Util.AppInfo.UninstallValues("1.0.5", @"C:\Program Files\OlympKlass\OlympKlass.exe", teacher: false, 50L << 20);
        Assert.Equal("Олимп Класс", v["DisplayName"]);
        Assert.Equal("1.0.5", v["DisplayVersion"]);
        Assert.Equal("Ошский государственный университет", v["Publisher"]);
        Assert.Equal("\"C:\\Program Files\\OlympKlass\\OlympKlass.exe\" --uninstall", v["UninstallString"]);
        Assert.Equal(@"C:\Program Files\OlympKlass", v["InstallLocation"]);
        Assert.Equal(51200, v["EstimatedSize"]);
        var t = OlympKlass.Core.Util.AppInfo.UninstallValues("1.0.5", @"C:\Users\t\AppData\Local\Programs\OlympKlass\OlympKlass.exe", teacher: true, 1);
        Assert.EndsWith("--uninstall-teacher", (string)t["UninstallString"]);
        Assert.Equal("Олимп Класс (преподаватель)", t["DisplayName"]);
    }

    [Fact]
    public void Author_and_license_are_in_place()
    {
        Assert.Equal("Карабаев Самат", OlympKlass.Core.Util.AppInfo.Author);
        Assert.Contains("AGPL", OlympKlass.Core.Util.AppInfo.License);
        Assert.Contains("Карабаев Самат", OlympKlass.Core.Util.AppInfo.License);
    }

    [Fact]
    public void Teacher_copy_is_removed_by_its_own_switch()
    {
        Assert.Equal(OlympKlass.Core.Util.LaunchMode.UninstallTeacher,
            OlympKlass.Core.Util.CommandLine.Parse(["--uninstall-teacher"]).Mode);
        Assert.Equal(OlympKlass.Core.Util.LaunchMode.Uninstall,
            OlympKlass.Core.Util.CommandLine.Parse(["--uninstall", "--again"]).Mode);
    }

    [Fact]
    public async Task Latest_version_is_asked_without_token()
    {
        var h = new FakeHandler();
        var api = new ApiClient(new HttpClient(h), "https://example.test/", "1.0.4");
        HttpRequestMessage? seen = null;
        h.Respond = r => { seen = r; return FakeHandler.Json(HttpStatusCode.OK, "{\"version\":\"1.0.6\",\"url\":\"u\",\"sha256\":\"s\",\"size\":1}"); };
        var info = await api.LatestAsync();
        Assert.Equal("1.0.6", info!.Version);
        Assert.Equal("https://example.test/pc/api/version", seen!.RequestUri!.ToString());
        Assert.Null(seen.Headers.Authorization);
        h.Respond = _ => FakeHandler.Json(HttpStatusCode.OK, "{}");
        Assert.Null(await api.LatestAsync());
    }
}
