namespace Scrimmage.Inventor.Common;

/// <summary>Which assembly an export is, so two teammates exporting the same synced assembly from their own sync
/// paths agree: <c>{cad}/sub/arm.iam</c> (relative to the CAD folder, <c>/</c> separators) when the file is inside the
/// CAD folder, else its full path with <c>\</c>; lower-cased either way (ToLowerInvariant; Python: str.lower()).</summary>
public static class AssemblyIdentity
{
    public const string CadPrefix = "{cad}/";

    public static string Of(string assemblyFile, string? cad)
    {
        string full = FullPath(assemblyFile);
        string? rel = cad == null ? null : Inside(full, cad);
        return (rel != null ? CadPrefix + rel.Replace('\\', '/') : full).ToLowerInvariant();
    }

    /// <summary><paramref name="path"/> as a full path with <c>\</c> separators, <c>~</c> expanded, and no trailing
    /// separator (except a drive's root, <c>C:\</c>).</summary>
    public static string FullPath(string path) =>
        Path.TrimEndingDirectorySeparator(Path.GetFullPath(TeamFolders.ExpandHome(path)));

    /// <summary><paramref name="fullFile"/> (a <see cref="FullPath"/>) relative to <paramref name="cad"/> when it is
    /// inside it (at any depth, compared case-insensitively), else null. The CAD folder itself is not inside.</summary>
    public static string? Inside(string fullFile, string cad)
    {
        if (string.IsNullOrEmpty(cad))
            return null;
        string root;
        try
        {
            root = FullPath(cad);
        }
        catch (Exception e) when (e is ArgumentException or NotSupportedException or PathTooLongException)
        {
            return null;
        }
        if (!Path.EndsInDirectorySeparator(root))
            root += Path.DirectorySeparatorChar;
        return fullFile.Length > root.Length && fullFile.StartsWith(root, StringComparison.OrdinalIgnoreCase)
            ? fullFile[root.Length..]
            : null;
    }
}
