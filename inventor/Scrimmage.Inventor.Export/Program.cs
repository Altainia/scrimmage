using System.Diagnostics;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using Scrimmage.Inventor.Core;

namespace Scrimmage.Inventor.Export;

/// <summary>A user-facing failure: one line on stderr, exit 2.</summary>
internal sealed class UserError : Exception
{
    public UserError(string message) : base(message) { }
}

/// <summary>ScrimmageInventorExport.exe &lt;assembly.iam&gt; &lt;out_dir&gt;: exports an assembly through the
/// running Inventor, as the add-in's button does. Opens the file only if it isn't open already, and closes (unsaved)
/// only what it opened.</summary>
internal static class Program
{
    [STAThread]
    private static int Main(string[] args)
    {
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
