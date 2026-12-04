using System.Text.Json;

namespace Scrimmage.Inventor.Common;

/// <summary>Where Scrimmage is, for the add-in (Send to Scrimmage is on the ribbon only when this finds it, and starts
/// it): the "scrimmage" path in settings.json beside the add-in DLL (written by `scrimmage inventor install`), else
/// scrimmage.exe on PATH. Never throws: anything it can't read means "not found".</summary>
public static class ScrimmageExe
{
    public const string Settings = "settings.json";

    /// <summary>The scrimmage executable: settings.json's "scrimmage" in <paramref name="addinDir"/> when that file
    /// exists, else scrimmage.exe on PATH; null when neither. Not a scrimmage.cmd or .bat: cmd.exe would mis-quote
    /// paths like R&amp;D.</summary>
    public static string? Find(string? addinDir)
    {
        try
        {
            string? configured = FromSettings(addinDir);
            if (configured != null && File.Exists(configured))
                return configured;
            return OnPath();
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException
                                      or NotSupportedException or InvalidOperationException)
        {
            return null;
        }
    }

    private static string? FromSettings(string? addinDir)
    {
        if (string.IsNullOrEmpty(addinDir))
            return null;
        string file = Path.Combine(addinDir, Settings);
        try
        {
            using var doc = JsonDocument.Parse(File.ReadAllText(file));
            return doc.RootElement.ValueKind == JsonValueKind.Object   // [], "x", null: not settings
                   && doc.RootElement.TryGetProperty("scrimmage", out var v) && v.ValueKind == JsonValueKind.String
                ? v.GetString()
                : null;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException)
        {
            return null;
        }
    }

    private static string? OnPath()
    {
        string path = Environment.GetEnvironmentVariable("PATH") ?? "";
        foreach (string dir in path.Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries))
        {
            try
            {
                string candidate = Path.Combine(dir.Trim('"'), "scrimmage.exe");
                if (File.Exists(candidate))
                    return candidate;
            }
            catch (ArgumentException)
            {
                // a malformed PATH entry
            }
        }
        return null;
    }
}
