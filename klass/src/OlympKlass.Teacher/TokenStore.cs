using System.IO;
using System.Security.Cryptography;
using System.Text;

namespace OlympKlass.Teacher;

/// <summary>The teacher's key, readable only by this Windows account.</summary>
internal sealed class TokenStore(string path)
{
    private static readonly byte[] Entropy = Encoding.UTF8.GetBytes("OlympKlass.Teacher");

    public string? Load()
    {
        try
        {
            if (!File.Exists(path)) return null;
            var data = ProtectedData.Unprotect(File.ReadAllBytes(path), Entropy, DataProtectionScope.CurrentUser);
            return Encoding.UTF8.GetString(data);
        }
        catch
        {
            return null;
        }
    }

    public void Save(string token)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        File.WriteAllBytes(path, ProtectedData.Protect(Encoding.UTF8.GetBytes(token), Entropy, DataProtectionScope.CurrentUser));
    }

    public void Delete()
    {
        try { File.Delete(path); } catch { }
    }
}
