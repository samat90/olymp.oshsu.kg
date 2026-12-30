using System.Security.Cryptography;
using System.Text;
using OlympKlass.Core.Agent;

namespace OlympKlass.Win;

/// <summary>DPAPI with the machine key: only processes on this computer can read the token back,
/// and the folder ACL keeps ordinary users from reading the file at all.</summary>
internal sealed class DpapiProtector : ITokenProtector
{
    private static readonly byte[] Entropy = Encoding.UTF8.GetBytes("OlympKlass.token.v1");

    public string Protect(string token) =>
        Convert.ToBase64String(ProtectedData.Protect(Encoding.UTF8.GetBytes(token), Entropy, DataProtectionScope.LocalMachine));

    public string Unprotect(string protectedToken) =>
        Encoding.UTF8.GetString(ProtectedData.Unprotect(Convert.FromBase64String(protectedToken), Entropy, DataProtectionScope.LocalMachine));
}
