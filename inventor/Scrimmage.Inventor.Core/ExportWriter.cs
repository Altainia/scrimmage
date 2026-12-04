using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;

namespace Scrimmage.Inventor.Core;

/// <summary>The export folder can't be written (it holds something that isn't an export, or the disk said no).</summary>
public sealed class ExportFolderException : Exception
{
    public ExportFolderException(string message, Exception? inner = null) : base(message, inner) { }
}

public static class ExportWriter
{
    public const string ExportFile = "inventor.json";
    public const string MeshDir = "meshes";

    private static readonly JsonSerializerOptions Json = new()
    {
        WriteIndented = true,
        Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping,   // keys like "Träger:1" stay readable
    };

    public static string ToJson(ExportModel model) => JsonSerializer.Serialize(model, Json);

    /// <summary>Throws <see cref="ExportFolderException"/> when <paramref name="outDir"/> may not be written: a file,
    /// or a folder holding anything without an inventor.json. Returns the full path.</summary>
    public static string CheckTarget(string outDir)
    {
        string dir;
        try
        {
            dir = Path.GetFullPath(outDir).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            if (Path.GetDirectoryName(dir) == null)
                throw new ExportFolderException($"{dir} has no parent folder; nothing was written");
            if (File.Exists(dir))
                throw new ExportFolderException($"{dir} is a file, not an export folder; nothing was written");
            if (Directory.Exists(dir) && !File.Exists(Path.Combine(dir, ExportFile))
                && Directory.EnumerateFileSystemEntries(dir).Any())
                throw new ExportFolderException(
                    $"{dir} holds files but is not a Scrimmage export (no {ExportFile}); nothing was written");
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException)
        {
            throw new ExportFolderException($"{outDir} could not be checked ({e.Message.Trim()})", e);
        }
        return dir;
    }

    /// <summary>Writes the export into <paramref name="outDir"/> (the `*.scrimmage-inventor` folder itself): into a
    /// temporary folder beside it first, then renamed in, so a failed send leaves the last good export. Refuses to
    /// replace a folder that holds anything but has no inventor.json.</summary>
    public static void Write(ExportModel model, string outDir)
    {
        string dir = CheckTarget(outDir);
        string parent = Path.GetDirectoryName(dir)!;
        string name = Path.GetFileName(dir);
        bool exists = Directory.Exists(dir);

        string json = ToJson(model);     // before touching the disk: a bad number fails here
        string tmp = Path.Combine(parent, $"{name}.tmp-{Guid.NewGuid():N}");
        try
        {
            Directory.CreateDirectory(Path.Combine(tmp, MeshDir));
            foreach (var (file, mesh) in model.Meshes)
            {
                using var s = File.Create(Path.Combine(tmp, MeshDir, file));
                mesh.WriteStl(s);
            }
            File.WriteAllText(Path.Combine(tmp, ExportFile), json, new UTF8Encoding(false));
            if (!exists)
            {
                Directory.Move(tmp, dir);
                return;
            }
            string old = Path.Combine(parent, $"{name}.old-{Guid.NewGuid():N}");
            Directory.Move(dir, old);
            try
            {
                Directory.Move(tmp, dir);
            }
            catch
            {
                Directory.Move(old, dir);   // put the last export back
                throw;
            }
            TryDelete(old);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            TryDelete(tmp);
            throw new ExportFolderException($"{dir} could not be written ({e.Message.Trim()})", e);
        }
        catch
        {
            TryDelete(tmp);
            throw;
        }
    }

    private static void TryDelete(string dir)
    {
        try
        {
            if (Directory.Exists(dir))
                Directory.Delete(dir, recursive: true);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            // a leftover temporary folder is harmless; the export itself is in place
        }
    }
}
