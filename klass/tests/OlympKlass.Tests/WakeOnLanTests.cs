using System.Net;
using OlympKlass.Core.Protocol;
using OlympKlass.Core.Util;

namespace OlympKlass.Tests;

public class WakeOnLanTests
{
    [Fact]
    public void A_magic_packet_is_six_FF_and_the_card_sixteen_times()
    {
        var p = WakeOnLan.Packet("00-1A-2b-3C-4d-5E")!;
        Assert.Equal(102, p.Length);
        Assert.All(p[..6], b => Assert.Equal(0xFF, b));
        for (int i = 0; i < 16; i++) Assert.Equal(new byte[] { 0x00, 0x1A, 0x2B, 0x3C, 0x4D, 0x5E }, p[(6 + i * 6)..(12 + i * 6)]);
        foreach (var bad in new[] { "", "00:1A:2B:3C:4D", "00:00:00:00:00:00", "FF:FF:FF:FF:FF:FF", "0g:1A:2B:3C:4D:5E", "001A2B3C4D5E" })
            Assert.Null(WakeOnLan.Packet(bad));
    }

    [Theory]
    [InlineData("192.168.1.0/24", "192.168.1.255")]
    [InlineData("10.20.0.0/16", "10.20.255.255")]
    [InlineData("172.16.4.0/22", "172.16.7.255")]
    public void The_broadcast_of_a_network(string net, string expected) =>
        Assert.Equal(IPAddress.Parse(expected), WakeOnLan.Broadcast(net));

    [Theory]
    [InlineData("")]
    [InlineData("192.168.1.0")]
    [InlineData("192.168.1.0/31")]
    [InlineData("fe80::1/64")]
    public void No_broadcast_for_anything_else(string net) => Assert.Null(WakeOnLan.Broadcast(net));

    [Fact]
    public void The_network_and_card_of_this_computer_are_written_as_the_site_reads_them()
    {
        Assert.Equal("192.168.1.0/24", LanAddress.Network(IPAddress.Parse("192.168.1.37"), 24));
        Assert.Equal("10.0.0.0/8", LanAddress.Network(IPAddress.Parse("10.4.5.6"), 8));
        Assert.Equal("172.16.4.0/22", LanAddress.Network(IPAddress.Parse("172.16.6.9"), 22));
        Assert.Equal("AA:0B:CC:0D:EE:0F", LanAddress.Mac([0xAA, 0x0B, 0xCC, 0x0D, 0xEE, 0x0F]));
        Assert.Equal("", LanAddress.Mac([0, 0, 0, 0, 0, 0]));
        Assert.Equal("", LanAddress.Mac(null));
        var me = LanAddress.Details();
        if (me.Ip.Length > 0) Assert.Matches(@"^\d+\.\d+\.\d+\.\d+/\d+$", me.Net);
    }

    [Fact]
    public async Task Packets_go_out_for_valid_cards_only()
    {
        Assert.Equal(1, await WakeOnLan.SendAsync(["00:1A:2B:3C:4D:5E", "nonsense"], "127.0.0.0/8"));
        Assert.Equal(0, await WakeOnLan.SendAsync([], null));
    }

    [Fact]
    public void Power_and_wake_orders_are_read_from_the_poll()
    {
        var cmd = System.Text.Json.JsonSerializer.Deserialize<Command>("""{"id":7,"kind":"wake","macs":["AA:BB:CC:DD:EE:01"],"net":"192.168.1.0/24"}""")!;
        Assert.Equal(CommandKinds.Wake, cmd.Kind);
        Assert.Equal("192.168.1.0/24", cmd.Net);
        Assert.Single(cmd.Macs!);
        Assert.Equal("restart", System.Text.Json.JsonSerializer.Deserialize<Command>("""{"id":8,"kind":"power","mode":"restart"}""")!.Mode);
        var req = System.Text.Json.JsonSerializer.Serialize(new PollRequest { Mac = "AA:BB:CC:DD:EE:01", Net = "10.0.0.0/8" });
        Assert.Contains("\"mac\":\"AA:BB:CC:DD:EE:01\"", req);
        Assert.Contains("\"net\":\"10.0.0.0/8\"", req);
    }
}
