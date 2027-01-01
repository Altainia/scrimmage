using System.Diagnostics;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using System.Text.Json;
using Scrimmage.Inventor.Common;
using Scrimmage.Inventor.Core;

namespace Scrimmage.Inventor.Export;

/// <summary>A user-facing failure: one line on stderr, exit 2.</summary>
internal sealed class UserError : Exception
{
    public UserError(string message) : base(message) { }
}

/// <summary>ScrimmageInventorExport.exe &lt;assembly.iam&gt; &lt;out_dir&gt;: exports an assembly through the
/// running Inventor, as the add-in's button does. Opens the file only if it isn't open already, and closes (unsaved)
/// only what it opened.
/// Hidden subcommands (`--cad`, ...: <see cref="Subcommands"/>) answer the shared export rule without Inventor.</summary>
internal static class Program
{
    [STAThread]
    private static int Main(string[] args)
    {
        if (args.Length > 0 && args[0].StartsWith("--", StringComparison.Ordinal))
            return Subcommands.Run(args);    // before InteropResolver: these never load Inventor's interop
        if (args.Length != 2)
        {
            Console.Error.WriteLine("usage: ScrimmageInventorExport <assembly.iam> <out_dir>");
            return 2;
        }
        AppDomain.CurrentDomain.AssemblyResolve += InteropResolver.Resolve;
        try
        {
            Exporter.Run(args[0], args[1]);
            return 0;
        }
        catch (UserError e)
        {
            Console.Error.WriteLine(e.Message);
            return 2;
        }
        catch (ExportFolderException e)
        {
            Console.Error.WriteLine(e.Message);
            return 2;
        }
        catch (Exception e)
        {
            Console.Error.WriteLine($"export failed: {e.GetType().Name}: {e.Message.ReplaceLineEndings(" ")}");
            return 1;
        }
    }
}

/// <summary>The exporter's hidden subcommands, for the tests (and Scrimmage) to check the rule both Inventor buttons
/// share (Scrimmage.Inventor.Common) without Inventor. Each prints one JSON object and exits 0; bad use is one line on
/// stderr and exit 2. The CAD folder is the one this computer has set (TeamFolders.Cad).
/// <list type="bullet">
/// <item><c>--cad</c>: <c>{"cad": str|null, "env": bool}</c></item>
/// <item><c>--set-cad PATH</c> (empty clears): <c>{"cad": str|null}</c>, the value now in folders.json</item>
/// <item><c>--identity FILE</c>: <c>{"identity": str}</c></item>
/// <item><c>--place FILE</c>: <c>{"folder": str, "kind": "beside"|"cad"|"cad-missing", "identity": str}</c></item>
/// <item><c>--occupant FOLDER FILE</c>: <c>{"kind": "free"|"same"|"other", "other": str|null}</c></item>
/// <item><c>--find-scrimmage ADDIN_DIR</c>: <c>{"scrimmage": str|null}</c>, the Scrimmage the add-in in that folder
/// would start (ScrimmageExe.Find)</item>
/// <item><c>--send-check SECONDS EXE ARG...</c>: <c>{"message": str|null}</c>, what Send to Scrimmage would say
/// after starting EXE as it starts Scrimmage (ScrimmageStart), watching it for SECONDS; EXE is killed if it is still
/// running then</item>
/// </list></summary>
internal static class Subcommands
{
    public static int Run(string[] args)
    {
        Console.OutputEncoding = System.Text.Encoding.UTF8;
        string cmd = args[0];
        if (cmd == "--send-check")
            return SendCheck(args);
        int want = cmd switch
        {
            "--cad" => 0,
            "--set-cad" or "--identity" or "--place" or "--find-scrimmage" => 1,
            "--occupant" => 2,
            _ => -1,
        };
        if (want < 0)
            return Usage($"unknown option {cmd}");
        if (args.Length != want + 1)
            return Usage(cmd switch
            {
                "--cad" => "usage: ScrimmageInventorExport --cad",
                "--set-cad" => "usage: ScrimmageInventorExport --set-cad <folder> (\"\" forgets it)",
                "--occupant" => "usage: ScrimmageInventorExport --occupant <export folder> <assembly.iam>",
                "--find-scrimmage" => "usage: ScrimmageInventorExport --find-scrimmage <add-in folder>",
                _ => $"usage: ScrimmageInventorExport {cmd} <assembly.iam>",
            });
        try
        {
            Console.WriteLine(JsonSerializer.Serialize(Answer(cmd, args)));
            return 0;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException
                                      or NotSupportedException)
        {
            Console.Error.WriteLine($"{cmd} failed: {e.Message.ReplaceLineEndings(" ")}");
            return 1;
        }
    }

    private static int SendCheck(string[] args)
    {
        if (args.Length < 3 || !double.TryParse(args[1], System.Globalization.NumberStyles.Float,
                                                System.Globalization.CultureInfo.InvariantCulture, out double seconds))
            return Usage("usage: ScrimmageInventorExport --send-check <seconds> <program> [<argument>...]");
        string[] rest = args[3..];
        string failureFile = ScrimmageStart.NewFailureFile();
        using var p = ScrimmageStart.Start(args[2], rest, null, failureFile);
        string? message = ScrimmageStart.Failure(p, failureFile, TimeSpan.FromSeconds(seconds),
                                                 ScrimmageStart.CommandLine(args[2], rest), "(the export folder)");
        if (!p.HasExited)
            p.Kill(entireProcessTree: true);
        Console.WriteLine(JsonSerializer.Serialize(new Dictionary<string, object?> { ["message"] = message }));
        return 0;
    }

    private static Dictionary<string, object?> Answer(string cmd, string[] args)
    {
        switch (cmd)
        {
            case "--cad":
                return new() { ["cad"] = TeamFolders.Cad(), ["env"] = TeamFolders.CadFromEnvironment };
            case "--set-cad":
                TeamFolders.SetCad(args[1]);
                return new() { ["cad"] = string.IsNullOrEmpty(args[1]) ? null : args[1] };
            case "--find-scrimmage":
                return new() { ["scrimmage"] = ScrimmageExe.Find(args[1]) };
            case "--identity":
                return new() { ["identity"] = AssemblyIdentity.Of(args[1], TeamFolders.Cad()) };
            case "--place":
            {
                string? cad = TeamFolders.Cad();
                var (folder, kind) = ExportPlace.For(args[1], cad);
                return new()
                {
                    ["folder"] = folder,
                    ["kind"] = kind switch
                    {
                        PlaceKind.Beside => "beside",
                        PlaceKind.Cad => "cad",
                        _ => "cad-missing",
                    },
                    ["identity"] = AssemblyIdentity.Of(args[1], cad),
                };
            }
            default:    // --occupant
            {
                var (kind, other) = ExportPlace.Occupant(args[1], args[2], TeamFolders.Cad());
                return new() { ["kind"] = kind.ToString().ToLowerInvariant(), ["other"] = other };
            }
        }
    }

    private static int Usage(string line)
    {
        Console.Error.WriteLine(line);
        return 2;
    }
}

/// <summary>Autodesk.Inventor.Interop.dll isn't shipped beside the exe: it is loaded from the running Inventor's
/// install (Bin\Public Assemblies), else the newest Inventor 20xx under Program Files.</summary>
internal static class InteropResolver
{
    private const string Interop = "Autodesk.Inventor.Interop";

    public static Assembly? Resolve(object? sender, ResolveEventArgs args)
    {
        if (new AssemblyName(args.Name).Name != Interop)
            return null;
        foreach (string dir in Candidates())
        {
            string dll = Path.Combine(dir, Interop + ".dll");
            if (File.Exists(dll))
                return Assembly.LoadFrom(dll);
        }
        return null;
    }

    private static IEnumerable<string> Candidates()
    {
        foreach (var p in Process.GetProcessesByName("Inventor"))
        {
            string? exe = null;
            try { exe = p.MainModule?.FileName; }
            catch (Exception e) when (e is System.ComponentModel.Win32Exception or InvalidOperationException) { }
            if (exe != null)
                yield return Path.Combine(Path.GetDirectoryName(exe)!, "Public Assemblies");
        }
        string pf = Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles);
        string autodesk = Path.Combine(pf, "Autodesk");
        if (!Directory.Exists(autodesk))
            yield break;
        foreach (string d in Directory.GetDirectories(autodesk, "Inventor 20??").OrderByDescending(d => d))
            yield return Path.Combine(d, "Bin", "Public Assemblies");
    }
}

internal static class Exporter
{
    [DllImport("ole32.dll", CharSet = CharSet.Unicode)]
    private static extern int CLSIDFromProgID(string progId, out Guid clsid);

    [DllImport("oleaut32.dll")]
    private static extern int GetActiveObject(ref Guid clsid, IntPtr reserved,
        [MarshalAs(UnmanagedType.IUnknown)] out object? unknown);

    // NoInlining: Inventor types are touched only after Main has hooked up InteropResolver
    [MethodImpl(MethodImplOptions.NoInlining)]
    public static void Run(string iamArg, string outArg)
    {
        string iam = Path.GetFullPath(iamArg), outDir = Path.GetFullPath(outArg);
        if (!File.Exists(iam))
            throw new UserError($"{iam} was not found");
        if (!string.Equals(Path.GetExtension(iam), ".iam", StringComparison.OrdinalIgnoreCase))
            throw new UserError($"{iam} is not an assembly (.iam)");
        ExportWriter.CheckTarget(outDir);   // refuse a foreign folder before the slow part

        var app = Attach();
        global::Inventor.Document? doc = null;
        foreach (global::Inventor.Document d in app.Documents)
        {
            if (SamePath(d.FullFileName, iam))
            {
                doc = d;
                break;
            }
        }
        bool opened = doc == null;
        doc ??= app.Documents.Open(iam, false);
        ExportModel model;
        try
        {
            if (doc.DocumentType != global::Inventor.DocumentTypeEnum.kAssemblyDocumentObject)
                throw new UserError($"{iam} is not an assembly");
            model = Extract.Run((global::Inventor.AssemblyDocument)doc,
                (what, pct) => Console.WriteLine($"{pct,3}% {what}"));
        }
        finally
        {
            if (opened)
                doc.Close(true);   // skip save: we only read it
        }
        ExportWriter.Write(model, outDir);
        Console.WriteLine($"wrote {model.Pieces.Count} pieces to {outDir}");
    }

    private static global::Inventor.Application Attach()
    {
        if (CLSIDFromProgID("Inventor.Application", out Guid clsid) < 0)
            throw new UserError("Inventor is not installed (no Inventor.Application registered)");
        if (GetActiveObject(ref clsid, IntPtr.Zero, out object? o) < 0 || o == null)
            throw new UserError("Inventor is not running: open Inventor, then export again");
        return (global::Inventor.Application)o;
    }

    private static bool SamePath(string a, string b)
    {
        if (string.IsNullOrEmpty(a))
            return false;
        try
        {
            return string.Equals(Path.GetFullPath(a), b, StringComparison.OrdinalIgnoreCase);
        }
        catch (Exception e) when (e is ArgumentException or NotSupportedException or PathTooLongException)
        {
            return false;
        }
    }
}
