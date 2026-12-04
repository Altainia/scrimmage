using System.Text.Json;

namespace Scrimmage.Inventor.Common;

public enum PlaceKind
{
    /// <summary>Beside the assembly: no CAD folder is set, or the assembly is inside it (so already shared).</summary>
    Beside,
    /// <summary>In the CAD folder's Inventor folder: the assembly is outside the CAD folder.</summary>
    Cad,
    /// <summary>A CAD folder is set but isn't there (unplugged drive, sync not running); Folder is the beside one,
    /// to offer instead.</summary>
    CadMissing,
}

public enum OccupantKind
{
    /// <summary>Nothing there, or not an export (left to ExportWriter.CheckTarget to refuse).</summary>
    Free,
    /// <summary>An export of the same assembly: replaced without asking.</summary>
    Same,
    /// <summary>An export of a different assembly: ask before replacing.</summary>
    Other,
}

/// <summary>Where an assembly's export goes (both Inventor buttons): beside the assembly as
/// <c>&lt;name&gt;.scrimmage-inventor</c>, or <c>&lt;CAD folder&gt;\Inventor\&lt;name&gt;.scrimmage-inventor</c>
/// when a CAD folder is set and the assembly is outside it.</summary>
public static class ExportPlace
{
    public const string Suffix = ".scrimmage-inventor";
    public const string CadSubfolder = "Inventor";
    private const string ExportFile = "inventor.json";     // ExportWriter.ExportFile, without Core

    public static (string Folder, PlaceKind Kind) For(string assemblyFile, string? cad)
    {
        string full = AssemblyIdentity.FullPath(assemblyFile);
        string name = Path.GetFileNameWithoutExtension(full) + Suffix;
        string beside = Path.Combine(Path.GetDirectoryName(full) ?? full, name);
        if (string.IsNullOrEmpty(cad) || AssemblyIdentity.Inside(full, cad) != null)
            return (beside, PlaceKind.Beside);
        string root = AssemblyIdentity.FullPath(cad);
        if (!Directory.Exists(root))
            return (beside, PlaceKind.CadMissing);
        return (Path.Combine(root, CadSubfolder, name), PlaceKind.Cad);
    }

    /// <summary>Whose export <paramref name="folder"/> already holds, by its inventor.json's <c>assembly.file</c>.
    /// Other (with that file) when its identity differs from <paramref name="assemblyFile"/>'s; Free when there's no
    /// readable inventor.json naming a file.</summary>
    public static (OccupantKind Kind, string? Other) Occupant(string folder, string assemblyFile, string? cad)
    {
        string? other = RecordedFile(Path.Combine(folder, ExportFile));
        if (other == null)
            return (OccupantKind.Free, null);
        string mine = AssemblyIdentity.Of(assemblyFile, cad);
        string theirs;
        try
        {
            theirs = AssemblyIdentity.Of(other, cad);
        }
        catch (Exception e) when (e is ArgumentException or NotSupportedException or PathTooLongException)
        {
            theirs = other.ToLowerInvariant();
        }
        return theirs == mine ? (OccupantKind.Same, null) : (OccupantKind.Other, other);
    }

    private static string? RecordedFile(string json)
    {
        try
        {
            using var doc = JsonDocument.Parse(File.ReadAllText(json));
            if (doc.RootElement.ValueKind == JsonValueKind.Object
                && doc.RootElement.TryGetProperty("assembly", out var asm) && asm.ValueKind == JsonValueKind.Object
                && asm.TryGetProperty("file", out var file) && file.ValueKind == JsonValueKind.String)
            {
                string? s = file.GetString();
                return string.IsNullOrEmpty(s) ? null : s;
            }
            return null;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException
                                      or ArgumentException or NotSupportedException)
        {
            return null;
        }
    }
}
