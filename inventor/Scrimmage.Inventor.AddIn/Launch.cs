using System.Diagnostics;
using Scrimmage.Inventor.Common;

namespace Scrimmage.Inventor.AddIn;

/// <summary>Starting `scrimmage edit` on an export folder. Scrimmage is the "scrimmage" path in settings.json beside
/// the add-in DLL (written by `scrimmage inventor install`), else `scrimmage` on PATH. The Send to Scrimmage button
/// is put on the ribbon only when <see cref="Find"/> finds it as Inventor starts.</summary>
internal static class Launch
{
    /// <summary>Starts Scrimmage on <paramref name="exportFolder"/> in its own console window (where it prints the
    /// Part tab's address; closing the window stops it) and returns at once. Returns null when it started, else the
    /// message to show; the export folder is kept either way.</summary>
    public static string? Edit(string exportFolder)
    {
        string? scrimmage = Find(AddInDir());
        if (scrimmage == null)
        {
            return "The export is in\n" + exportFolder + "\n\nbut Scrimmage wasn't found. Install it, then run " +
                   "\"scrimmage inventor install\" once from Scrimmage (see docs/inventor.md), restart Inventor " +
                   "and press Send to Scrimmage again.";
        }
        var start = new ProcessStartInfo(scrimmage)
        {
            UseShellExecute = false,   // a console program: Windows gives it its own console window
            WorkingDirectory = System.IO.Path.GetDirectoryName(exportFolder) ?? "",
        };
        start.ArgumentList.Add("edit");
        start.ArgumentList.Add(exportFolder);
        try
        {
            using var p = Process.Start(start);   // not waited for
            return null;
        }
        catch (Exception e) when (e is System.ComponentModel.Win32Exception or InvalidOperationException)
        {
            return $"The export is in\n{exportFolder}\n\nbut Scrimmage ({scrimmage}) could not be started: " +
                   $"{e.Message}\nRun \"scrimmage inventor install\" again from Scrimmage (see docs/inventor.md).";
        }
    }

    /// <summary>The folder the add-in DLL is in (where `scrimmage inventor install` puts settings.json).</summary>
    public static string? AddInDir() => System.IO.Path.GetDirectoryName(typeof(Launch).Assembly.Location);

    /// <summary>The scrimmage executable (<see cref="ScrimmageExe.Find"/>), or null; never throws.</summary>
    public static string? Find(string? addinDir) => ScrimmageExe.Find(addinDir);
}
