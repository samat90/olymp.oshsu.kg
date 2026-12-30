using System.Net;
using System.Net.NetworkInformation;
using System.Net.Sockets;

namespace OlympKlass.Core.Util;

/// <summary>
/// «Включить»: a magic packet (6 × FF, then the MAC 16 times) sent to UDP 9 and 7 at the network's broadcast
/// address and at 255.255.255.255. The network card listens for it while the computer is off.
/// </summary>
public static class WakeOnLan
{
    public static byte[]? Packet(string mac)
    {
        var bytes = ParseMac(mac);
        if (bytes is null) return null;
        var packet = new byte[102];
        for (int i = 0; i < 6; i++) packet[i] = 0xFF;
        for (int i = 0; i < 16; i++) Buffer.BlockCopy(bytes, 0, packet, 6 + i * 6, 6);
        return packet;
    }

    public static byte[]? ParseMac(string? mac)
    {
        var parts = (mac ?? "").Trim().Split(':', '-');
        if (parts.Length != 6) return null;
        var bytes = new byte[6];
        for (int i = 0; i < 6; i++)
            if (parts[i].Length != 2 || !byte.TryParse(parts[i], System.Globalization.NumberStyles.HexNumber, null, out bytes[i])) return null;
        return bytes.All(b => b == 0) || bytes.All(b => b == 0xFF) ? null : bytes;
    }

    /// <summary>"192.168.1.0/24" → 192.168.1.255; null for anything else.</summary>
    public static IPAddress? Broadcast(string? net)
    {
        var parts = (net ?? "").Split('/');
        if (parts.Length != 2 || !IPAddress.TryParse(parts[0], out var ip) || ip.AddressFamily != AddressFamily.InterNetwork
            || !int.TryParse(parts[1], out int prefix) || prefix is < 8 or > 30) return null;
        uint a = (uint)IPAddress.NetworkToHostOrder(BitConverter.ToInt32(ip.GetAddressBytes(), 0));
        uint mask = prefix == 0 ? 0 : uint.MaxValue << (32 - prefix);
        uint b = (a & mask) | ~mask;
        return new IPAddress(BitConverter.GetBytes(IPAddress.HostToNetworkOrder((int)b)));
    }

    /// <summary>Sends each packet three times to every target. Returns how many MACs were valid.</summary>
    public static async Task<int> SendAsync(IEnumerable<string> macs, string? net, CancellationToken ct = default)
    {
        var packets = macs.Select(Packet).OfType<byte[]>().ToList();
        if (packets.Count == 0) return 0;
        var targets = new List<IPAddress> { IPAddress.Broadcast };
        if (Broadcast(net) is { } b) targets.Insert(0, b);
        using var udp = new UdpClient(AddressFamily.InterNetwork) { EnableBroadcast = true };
        for (int round = 0; round < 3; round++)
        {
            foreach (var p in packets)
                foreach (var t in targets)
                    foreach (int port in new[] { 9, 7 })
                        try { await udp.SendAsync(p, new IPEndPoint(t, port), ct).ConfigureAwait(false); }
                        catch (SocketException) { }
            await Task.Delay(100, ct).ConfigureAwait(false);
        }
        return packets.Count;
    }
}
