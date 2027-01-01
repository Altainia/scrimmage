using System.Diagnostics;
using Scrimmage.Inventor.Common;

namespace Scrimmage.Inventor.AddIn;

/// <summary>Starting `scrimmage edit` on an export folder. Scrimmage is the "scrimmage" path in settings.json beside
/// the add-in DLL (written by `scrimmage inventor install`), else `scrimmage` on PATH. The Send to Scrimmage button
/// is put on the ribbon only when <see cref="Find"/> finds it as Inventor starts.</summary>
internal static class Launch
{
    /// <summary>Where the add-in's messages send people.</summary>
    private const string Docs = "docs/guide/inventor.md";

    /// <summary>Starts Scrimmage on <paramref name="exportFolder"/> in its own console window (where it prints the
    /// Part tab's address; closing the window stops it) and returns at once. Returns null when it started, else the
    /// message to show; the export folder is kept either way. When Scrimmage stops with an error in its first
    /// <see cref="ScrimmageStart.Watch"/> (its window closing with its message, #300), <paramref name="stopped"/> is
    /// called with the message to show, on a background thread.</summary>
    public static string? Edit(string exportFolder, Action<string> stopped)
    {
        string? scrimmage = Find(AddInDir());
        if (scrimmage == null)
        {
            return "The export is in\n" + exportFolder + "\n\nbut Scrimmage wasn't found. Install it, then run " +
                   "\"scrimmage inventor install\" once from Scrimmage (see " + Docs + "), restart Inventor " +
                   "and press Send to Scrimmage again.";
        }
        string[] args = { "edit", exportFolder };
        string failureFile = ScrimmageStart.NewFailureFile();
        Process p;
        try
        {
            p = ScrimmageStart.Start(scrimmage, args, System.IO.Path.GetDirectoryName(exportFolder), failureFile);
        }
        catch (Exception e) when (e is System.ComponentModel.Win32Exception or InvalidOperationException)
        {
            return $"The export is in\n{exportFolder}\n\nbut Scrimmage ({scrimmage}) could not be started: " +
                   $"{e.Message}\nRun \"scrimmage inventor install\" again from Scrimmage (see {Docs}).";
        }
        string rerun = ScrimmageStart.CommandLine(scrimmage, args);
        var watch = new Thread(() =>
        {
            try
            {
                using (p)
                {
                    string? failure = ScrimmageStart.Failure(p, failureFile, ScrimmageStart.Watch, rerun,
                                                             exportFolder);
                    if (failure != null)
                        stopped(failure);
                    else
                        ScrimmageStart.Forget(p, failureFile);   // still running: delete its file when it ends
                }
            }
            catch (Exception)   // nothing may escape into Inventor
            {
            }
        }) { IsBackground = true, Name = "Scrimmage start watch" };
        watch.Start();
        return null;
    }

    /// <summary>The folder the add-in DLL is in (where `scrimmage inventor install` puts settings.json).</summary>
    public static string? AddInDir() => System.IO.Path.GetDirectoryName(typeof(Launch).Assembly.Location);

    /// <summary>The scrimmage executable (<see cref="ScrimmageExe.Find"/>), or null; never throws.</summary>
    public static string? Find(string? addinDir) => ScrimmageExe.Find(addinDir);
}
