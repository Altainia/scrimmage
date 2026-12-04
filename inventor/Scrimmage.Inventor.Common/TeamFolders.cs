using System.Text.Json;
using System.Text.Json.Nodes;

namespace Scrimmage.Inventor.Common;

/// <summary>The team's CAD folder on this computer, read and written as Scrimmage does (scrimmage/teamfolders.py and
/// settings.py:cache_dir): <c>SCRIMMAGE_CAD</c> wins, else <c>"cad"</c> in folders.json in the cache folder
/// (<c>SCRIMMAGE_FOLDERS</c> names that file instead).</summary>
public static class TeamFolders
{
    private const string Key = "cad";

    /// <summary>The folder for this computer's state: <c>SCRIMMAGE_CACHE</c>, else an earlier Scrimmage's
    /// <c>~/.cache/scrimmage</c> while there's no <c>%LOCALAPPDATA%\scrimmage</c>, else
    /// <c>%LOCALAPPDATA%\scrimmage</c>.</summary>
    public static string CacheDir()
    {
        string? env = Environment.GetEnvironmentVariable("SCRIMMAGE_CACHE");
        if (!string.IsNullOrEmpty(env))
            return env;
        string old = Path.Combine(Home(), ".cache", "scrimmage");
        string? local = Environment.GetEnvironmentVariable("LOCALAPPDATA");
        string baseDir = string.IsNullOrEmpty(local) ? Path.Combine(Home(), "AppData", "Local") : local;
        string fresh = Path.Combine(baseDir, "scrimmage");
        return Directory.Exists(old) && !Path.Exists(fresh) ? old : fresh;
    }

    /// <summary>The folders.json file: <c>SCRIMMAGE_FOLDERS</c>, else folders.json in <see cref="CacheDir"/>.</summary>
    public static string Store()
    {
        string? env = Environment.GetEnvironmentVariable("SCRIMMAGE_FOLDERS");
        return string.IsNullOrEmpty(env) ? Path.Combine(CacheDir(), "folders.json") : env;
    }

    /// <summary>Whether <see cref="Cad"/> comes from <c>SCRIMMAGE_CAD</c> (so setting it here changes nothing).</summary>
    public static bool CadFromEnvironment => !string.IsNullOrEmpty(Environment.GetEnvironmentVariable("SCRIMMAGE_CAD"));

    /// <summary>The CAD folder (<c>~</c> expanded), or null when it isn't set or folders.json is missing or bad.</summary>
    public static string? Cad()
    {
        string? value = Environment.GetEnvironmentVariable("SCRIMMAGE_CAD");
        if (string.IsNullOrEmpty(value))
            value = Read().TryGetPropertyValue(Key, out JsonNode? n) && n is JsonValue v
                    && v.TryGetValue(out string? s) ? s : null;
        return string.IsNullOrEmpty(value) ? null : ExpandHome(value);
    }

    /// <summary>Remembers (null or empty: forgets) the CAD folder, keeping folders.json's other folders. The file is
    /// written beside itself first, then renamed over, so a failed write leaves the old one.</summary>
    public static void SetCad(string? path)
    {
        var data = new JsonObject();
        foreach (var (k, node) in Read())
            if (node is JsonValue v && v.TryGetValue(out string? s))
                data[k] = s;
        if (string.IsNullOrEmpty(path))
            data.Remove(Key);
        else
            data[Key] = path;

        string store = Path.GetFullPath(Store());
        string dir = Path.GetDirectoryName(store)!;
        Directory.CreateDirectory(dir);
        string tmp = Path.Combine(dir, $"folders.{Guid.NewGuid():N}.tmp");
        try
        {
            File.WriteAllText(tmp, data.ToJsonString(new JsonSerializerOptions { WriteIndented = true }));
            File.Move(tmp, store, overwrite: true);
        }
        finally
        {
            try { File.Delete(tmp); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
        }
    }

    /// <summary><paramref name="path"/> with a leading <c>~</c> (alone or before a separator) as the home folder.</summary>
    public static string ExpandHome(string path)
    {
        if (path == "~")
            return Home();
        if (path.Length > 1 && path[0] == '~' && (path[1] == '\\' || path[1] == '/'))
            return Path.Combine(Home(), path[2..]);
        return path;
    }

    // as Python's Path.home() on Windows: %USERPROFILE%
    private static string Home()
    {
        string? env = Environment.GetEnvironmentVariable("USERPROFILE");
        return string.IsNullOrEmpty(env) ? Environment.GetFolderPath(Environment.SpecialFolder.UserProfile) : env;
    }

    private static JsonObject Read()
    {
        try
        {
            var data = JsonNode.Parse(File.ReadAllText(Store())) as JsonObject ?? new JsonObject();
            _ = data.Count;     // a repeated key throws here, not later
            return data;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException
                                      or ArgumentException or NotSupportedException)
        {
            return new JsonObject();
        }
    }
}
