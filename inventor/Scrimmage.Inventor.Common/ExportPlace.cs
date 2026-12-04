using System.Text.Json;

namespace Scrimmage.Inventor.Common;

public enum PlaceKind
{
    /// <summary>Beside the assembly: no CAD folder is set, or the assembly is inside it (so already shared).</summary>
    Beside,
    /// <summary>In the CAD folder's Inventor folder: the assembly is outside the CAD folder.</summary>
    Cad,
    /// <summary>A CAD folder is set but isn't there (unplugged drive, sync not running, or not a path Windows can
    /// read); Folder is the beside one, to offer instead.</summary>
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
        string root;
        try
        {
            root = AssemblyIdentity.FullPath(cad);
        }
        catch (Exception e) when (e is ArgumentException or NotSupportedException or PathTooLongException)
        {
            return (beside, PlaceKind.CadMissing);   // a CAD folder Windows can't read as a path isn't there either
        }
        if (!Directory.Exists(root))
            return (beside, PlaceKind.CadMissing);
        return (Path.Combine(root, CadSubfolder, name), PlaceKind.Cad);
    }

    /// <summary>Whose export <paramref name="folder"/> already holds. Same when the identity its inventor.json
    /// records (<c>assembly.identity</c>; an older export without one: the identity of its <c>assembly.file</c>, taken
    /// with <paramref name="cad"/>) is <paramref name="assemblyFile"/>'s; else Other, with its <c>assembly.file</c>
    /// (null when it names none). An export that records neither an identity nor a full path, or whose inventor.json
    /// can't be read, is Other too: whose it is can't be told. Free when there's no inventor.json (a folder that holds
    /// other things is left to ExportWriter.CheckTarget).</summary>
    public static (OccupantKind Kind, string? Other) Occupant(string folder, string assemblyFile, string? cad)
    {
        string json = Path.Combine(folder, ExportFile);
        if (!File.Exists(json))
            return (OccupantKind.Free, null);
        var (file, identity) = Recorded(json);
        string? other = string.IsNullOrEmpty(file) ? null : file;
        if (string.IsNullOrEmpty(identity) && other != null && Path.IsPathFullyQualified(other))
        {
            try
            {
                identity = AssemblyIdentity.Of(other, cad);
            }
            catch (Exception e) when (e is ArgumentException or NotSupportedException or PathTooLongException)
            {
                identity = null;
            }
        }
        if (string.IsNullOrEmpty(identity))
            return (OccupantKind.Other, other);
        return identity.ToLowerInvariant() == AssemblyIdentity.Of(assemblyFile, cad)
            ? (OccupantKind.Same, null)
            : (OccupantKind.Other, other);
    }

    /// <summary>inventor.json's <c>assembly.file</c> and <c>assembly.identity</c> (each null when absent or not a
    /// string, both when the file can't be read).</summary>
    private static (string? File, string? Identity) Recorded(string json)
    {
        try
        {
            using var doc = JsonDocument.Parse(File.ReadAllText(json));
            if (doc.RootElement.ValueKind != JsonValueKind.Object
                || !doc.RootElement.TryGetProperty("assembly", out var asm) || asm.ValueKind != JsonValueKind.Object)
                return (null, null);
            return (Text(asm, "file"), Text(asm, "identity"));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException
                                      or ArgumentException or NotSupportedException)
        {
            return (null, null);
        }
    }

    private static string? Text(JsonElement obj, string key) =>
        obj.TryGetProperty(key, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() : null;
}
