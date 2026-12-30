using System.Text.Json.Serialization;
using OlympKlass.Core.Protocol;

namespace OlympKlass.Core.Agent;

public interface ITokenProtector
{
    string Protect(string token);
    string Unprotect(string protectedToken);
}

/// <summary>Stored settings of a pupil computer. The token is kept only in protected form on disk.</summary>
public sealed class AgentConfig
{
    [JsonPropertyName("server")] public string Server { get; set; } = ApiClient.DefaultBaseUrl;
    [JsonPropertyName("token")] public string? ProtectedToken { get; set; }
    [JsonPropertyName("id")] public int ComputerId { get; set; }
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("owner")] public string Owner { get; set; } = "";
    [JsonPropertyName("machine")] public string Machine { get; set; } = "";
    [JsonPropertyName("locked")] public bool Locked { get; set; }

    [JsonIgnore] public string? Token { get; set; }
    [JsonIgnore] public bool Paired => !string.IsNullOrEmpty(Token);
}

public sealed class ConfigStore(string path, ITokenProtector protector)
{
    public string Path { get; } = path;

    public bool Exists => File.Exists(Path);

    /// <summary>Null when the file is missing or unreadable. A token that cannot be decrypted is dropped.</summary>
    public AgentConfig? Load()
    {
        try
        {
            if (!File.Exists(Path)) return null;
            var cfg = Json.Deserialize<AgentConfig>(File.ReadAllText(Path));
            if (cfg is null) return null;
            if (!string.IsNullOrEmpty(cfg.ProtectedToken))
            {
                try { cfg.Token = protector.Unprotect(cfg.ProtectedToken); }
                catch { cfg.Token = null; }
            }
            return cfg;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or System.Text.Json.JsonException)
        {
            return null;
        }
    }

    public void Save(AgentConfig cfg)
    {
        cfg.ProtectedToken = string.IsNullOrEmpty(cfg.Token) ? null : protector.Protect(cfg.Token);
        string? dir = System.IO.Path.GetDirectoryName(Path);
        if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
        // Write then rename so a power cut never leaves half a file.
        string tmp = Path + ".tmp";
        File.WriteAllText(tmp, Json.Serialize(cfg));
        File.Move(tmp, Path, overwrite: true);
    }
}
