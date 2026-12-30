using System.Net;
using System.Net.Sockets;

namespace OlympKlass.Core.Util;

public static class OsInfo
{
    /// <summary>
    /// "Windows 11 Pro 23H2". Windows 11 still reports "Windows 10" as ProductName, so the build number decides.
    /// </summary>
    public static string Compose(string? productName, string? displayVersion, int build)
    {
        string name = string.IsNullOrWhiteSpace(productName) ? "Windows" : productName.Trim();
        if (build >= 22000 && name.StartsWith("Windows 10", StringComparison.OrdinalIgnoreCase))
            name = "Windows 11" + name["Windows 10".Length..];
        return string.IsNullOrWhiteSpace(displayVersion) ? name : $"{name} {displayVersion.Trim()}";
    }
}

public sealed record NetInterface(bool Up, bool Loopback, bool HasGateway, IReadOnlyList<IPAddress> Addresses);

public sealed record LanInfo(string Ip, string Mac, string Net);

public static class LanAddress
{
    /// <summary>"192.168.1.37" with prefix 24 → "192.168.1.0/24".</summary>
    public static string Network(IPAddress ip, int prefix)
    {
        if (ip.AddressFamily != AddressFamily.InterNetwork || prefix is < 1 or > 32) return "";
        uint a = (uint)IPAddress.NetworkToHostOrder(BitConverter.ToInt32(ip.GetAddressBytes(), 0));
        uint mask = uint.MaxValue << (32 - prefix);
        var net = new IPAddress(BitConverter.GetBytes(IPAddress.HostToNetworkOrder((int)(a & mask))));
        return $"{net}/{prefix}";
    }

    /// <summary>Six bytes → "AA:BB:CC:DD:EE:FF"; "" for anything else.</summary>
    public static string Mac(byte[]? bytes) =>
        bytes is { Length: 6 } && !bytes.All(b => b == 0) ? string.Join(":", bytes.Select(b => b.ToString("X2"))) : "";

    /// <summary>The address <see cref="Current"/> picks, with its card's MAC and its network.</summary>
    public static LanInfo Details()
    {
        try
        {
            foreach (var n in System.Net.NetworkInformation.NetworkInterface.GetAllNetworkInterfaces())
            {
                if (n.OperationalStatus != System.Net.NetworkInformation.OperationalStatus.Up
                    || n.NetworkInterfaceType == System.Net.NetworkInformation.NetworkInterfaceType.Loopback) continue;
                var p = n.GetIPProperties();
                if (!p.GatewayAddresses.Any(g => g.Address.AddressFamily == AddressFamily.InterNetwork && !g.Address.Equals(IPAddress.Any))) continue;
                foreach (var u in p.UnicastAddresses)
                {
                    var a = u.Address;
                    if (a.AddressFamily != AddressFamily.InterNetwork || IPAddress.IsLoopback(a)) continue;
                    var b = a.GetAddressBytes();
                    if (b[0] == 169 && b[1] == 254) continue;
                    return new LanInfo(a.ToString(), Mac(n.GetPhysicalAddress().GetAddressBytes()), Network(a, u.PrefixLength));
                }
            }
        }
        catch
        {
        }
        return new LanInfo("", "", "");
    }

    /// <summary>First IPv4 of an up, non-loopback interface that has a gateway; "" when none.</summary>
    public static string Pick(IEnumerable<NetInterface> interfaces)
    {
        foreach (var ni in interfaces)
        {
            if (!ni.Up || ni.Loopback || !ni.HasGateway) continue;
            foreach (var a in ni.Addresses)
            {
                if (a.AddressFamily != AddressFamily.InterNetwork || IPAddress.IsLoopback(a)) continue;
                // Skip link-local 169.254.x.x: no DHCP answer, useless for the teacher.
                var b = a.GetAddressBytes();
                if (b[0] == 169 && b[1] == 254) continue;
                return a.ToString();
            }
        }
        return "";
    }

    public static string Current()
    {
        try
        {
            var list = System.Net.NetworkInformation.NetworkInterface.GetAllNetworkInterfaces().Select(n =>
            {
                var p = n.GetIPProperties();
                bool gw = p.GatewayAddresses.Any(g => g.Address.AddressFamily == AddressFamily.InterNetwork && !g.Address.Equals(IPAddress.Any));
                return new NetInterface(
                    n.OperationalStatus == System.Net.NetworkInformation.OperationalStatus.Up,
                    n.NetworkInterfaceType == System.Net.NetworkInformation.NetworkInterfaceType.Loopback,
                    gw,
                    p.UnicastAddresses.Select(u => u.Address).ToList());
            });
            return Pick(list);
        }
        catch
        {
            return "";
        }
    }
}
