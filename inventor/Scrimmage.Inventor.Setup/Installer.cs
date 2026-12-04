using System.Diagnostics;
using System.Reflection;
using System.Xml.Linq;
using Microsoft.Win32;
using Scrimmage.Inventor.Common;

namespace Scrimmage.Inventor.Setup;

/// <summary>Where the setup installs: the ApplicationPlugins folder the bundle goes in, the Apps-list key under
/// HKCU\...\Uninstall, and the folder the setup copies itself to (the Apps list runs that copy with /remove). Tests
/// pass their own; the defaults are the real ones.</summary>
internal sealed record Place(string To, string Key, string Home)
{
    public const string DefaultKey = "ScrimmageInventor";

    /// <summary>%APPDATA%\Autodesk\ApplicationPlugins (as scrimmage/inventor_tools.py's plugins_dir: the APPDATA
    /// variable first), %LOCALAPPDATA%\Programs\ScrimmageInventor (Windows' per-user programs place). Never a
    /// folder under %LOCALAPPDATA%\scrimmage: one there makes Scrimmage stop reading an earlier Scrimmage's
    /// ~/.cache/scrimmage (its team folders) - see TeamFolders.CacheDir.</summary>
    public static Place Default() => new(
        Path.Combine(Folder("APPDATA", Environment.SpecialFolder.ApplicationData), "Autodesk", "ApplicationPlugins"),
        DefaultKey,
        Path.Combine(Folder("LOCALAPPDATA", Environment.SpecialFolder.LocalApplicationData), "Programs",
                     "ScrimmageInventor"));

    public string Bundle => Path.Combine(To, Installer.BundleName);

    public string HomeExe => Path.Combine(Home, Installer.ExeName);

    private static string Folder(string variable, Environment.SpecialFolder fallback)
    {
        string? env = Environment.GetEnvironmentVariable(variable);
        return string.IsNullOrEmpty(env) ? Environment.GetFolderPath(fallback) : env;
    }
}

/// <summary>Thrown when Inventor is running: nothing was changed.</summary>
internal sealed class InventorRunningException : Exception
{
    public InventorRunningException() : base(Installer.CloseInventor) { }
}

/// <summary>Installs, updates and removes the add-in bundle (embedded in this exe) and its Apps-list entry. The bundle
/// is replaced as scrimmage/inventor_tools.py's install does: built beside it as <c>.Scrimmage.bundle.new-*</c>,
/// the old one moved aside, the new one renamed in, the old one put back if that fails. An existing
/// <c>Contents\settings.json</c> (a full-Scrimmage install saying where Scrimmage is) is kept.</summary>
internal static class Installer
{
    public const string BundleName = "Scrimmage.bundle";
    public const string ExeName = "ScrimmageInventorSetup.exe";
    public const string DisplayName = "Scrimmage for Inventor";
    public const string Publisher = "Scrimmage";
    public const string AppsList = @"Software\Microsoft\Windows\CurrentVersion\Uninstall";
    public const string CloseInventor = "Close Inventor first: Windows won't replace or remove an add-in Inventor has "
                                        + "loaded. Nothing was changed.";
    private const string Resources = "bundle/";
    private const string Package = "PackageContents.xml";
    private const string Settings = "settings.json";

    /// <summary>Whether an Inventor (process name <c>Inventor</c>) is running. For tests only, the environment
    /// variable <c>SCRIMMAGE_SETUP_FAKE_RUNNING</c> answers instead: <c>1</c> running, <c>0</c> not running
    /// (whatever is really running on the computer).</summary>
    public static bool InventorRunning()
    {
        string? fake = Environment.GetEnvironmentVariable("SCRIMMAGE_SETUP_FAKE_RUNNING");
        if (fake == "1")
            return true;
        if (fake == "0")
            return false;
        Process[] found = Process.GetProcessesByName("Inventor");
        foreach (Process p in found)
            p.Dispose();
        return found.Length > 0;
    }

    /// <summary>The version this setup installs (its embedded PackageContents.xml's AppVersion).</summary>
    public static string? ThisVersion()
    {
        using Stream? s = Assembly.GetExecutingAssembly().GetManifestResourceStream(Resources + Package);
        return s == null ? null : VersionOf(XDocument.Load(s));
    }

    /// <summary>Whether a bundle is installed in <paramref name="to"/>, and its version (null when its
    /// PackageContents.xml can't be read).</summary>
    public static (bool Installed, string? Version) Status(string to)
    {
        string bundle = Path.Combine(to, BundleName);
        if (!Directory.Exists(bundle))
            return (false, null);
        try
        {
            return (true, VersionOf(XDocument.Load(Path.Combine(bundle, Package))));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or System.Xml.XmlException)
        {
            return (true, null);
        }
    }

    /// <summary>Installs or updates the bundle, copies this setup to <see cref="Place.Home"/> and registers the
    /// Apps-list entry. Throws <see cref="InventorRunningException"/> (nothing changed) when Inventor is running,
    /// IOException/UnauthorizedAccessException when a write fails.</summary>
    public static void Install(Place place)
    {
        if (InventorRunning())
            throw new InventorRunningException();
        _pendingSelfDelete = null;
        CopySelf(place);
        string bundle = place.Bundle;
        string version = WriteBundle(place.To, bundle);
        Register(place, bundle, version);
    }

    /// <summary>Removes the bundle, the Apps-list entry and this setup's copy in <see cref="Place.Home"/>; never
    /// folders.json (Scrimmage shares it). Removing what isn't there is fine. Throws as <see cref="Install"/>.</summary>
    public static void Remove(Place place)
    {
        if (InventorRunning())
            throw new InventorRunningException();
        string bundle = place.Bundle;
        if (Directory.Exists(bundle))
        {
            // renamed away first, so a file that can't be deleted leaves no half bundle for Inventor to load
            string old = Path.Combine(place.To, $".{BundleName}.old-{Guid.NewGuid().ToString("N")[..8]}");
            Directory.Move(bundle, old);
            TryDelete(old);
        }
        Registry.CurrentUser.DeleteSubKeyTree(AppsList + "\\" + place.Key, throwOnMissingSubKey: false);
        RemoveSelfCopy(place);
    }

    private static string? VersionOf(XDocument doc) => doc.Root?.Attribute("AppVersion")?.Value;

    private static string WriteBundle(string to, string bundle)
    {
        Directory.CreateDirectory(to);
        string id = Guid.NewGuid().ToString("N")[..8];
        string tmp = Path.Combine(to, $".{BundleName}.new-{id}");
        string old = Path.Combine(to, $".{BundleName}.old-{id}");
        try
        {
            Assembly me = Assembly.GetExecutingAssembly();
            foreach (string name in me.GetManifestResourceNames())
            {
                if (!name.StartsWith(Resources, StringComparison.Ordinal))
                    continue;
                string file = Path.Combine(tmp, name[Resources.Length..].Replace('/', Path.DirectorySeparatorChar));
                Directory.CreateDirectory(Path.GetDirectoryName(file)!);
                using Stream from = me.GetManifestResourceStream(name)!;
                using FileStream into = File.Create(file);
                from.CopyTo(into);
            }
            string kept = Path.Combine(bundle, "Contents", Settings);
            if (File.Exists(kept))
                File.Copy(kept, Path.Combine(tmp, "Contents", Settings));
            string version = VersionOf(XDocument.Load(Path.Combine(tmp, Package)))
                             ?? throw new IOException("the embedded PackageContents.xml has no AppVersion");

            bool moved = false;
            try
            {
                if (Directory.Exists(bundle))
                {
                    Directory.Move(bundle, old);
                    moved = true;
                }
                Directory.Move(tmp, bundle);
            }
            catch (Exception) when (moved)
            {
                Directory.Move(old, bundle);
                throw;
            }
            return version;
        }
        finally
        {
            TryDelete(tmp);
            TryDelete(old);
        }
    }

    private static void Register(Place place, string bundle, string version)
    {
        using RegistryKey key = Registry.CurrentUser.CreateSubKey(AppsList + "\\" + place.Key, writable: true);
        key.SetValue("DisplayName", DisplayName);
        key.SetValue("DisplayVersion", version);
        key.SetValue("Publisher", Publisher);
        key.SetValue("UninstallString", $"\"{place.HomeExe}\" /remove");
        key.SetValue("DisplayIcon", place.HomeExe);
        key.SetValue("InstallLocation", bundle);
        key.SetValue("NoModify", 1, RegistryValueKind.DWord);
        key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
    }

    // the Apps list runs this copy with /remove, so it must outlive the download
    private static void CopySelf(Place place)
    {
        string self = Environment.ProcessPath ?? throw new IOException("can't tell where this setup is");
        string home = place.HomeExe;
        if (SamePath(self, home))
            return;
        Directory.CreateDirectory(place.Home);
        string tmp = Path.Combine(place.Home, $"{ExeName}.{Guid.NewGuid():N}.tmp");
        try
        {
            File.Copy(self, tmp);
            File.Move(tmp, home, overwrite: true);
        }
        finally
        {
            TryDelete(tmp);
        }
    }

    private static void RemoveSelfCopy(Place place)
    {
        string home = place.HomeExe;
        if (!File.Exists(home))
            return;
        string? self = Environment.ProcessPath;
        if (self != null && SamePath(self, home))
        {
            // run from the Apps list (or the window opened from this copy): a running exe can't delete itself, so
            // Program starts the deletion as its very last step (StartPendingSelfDelete)
            _pendingSelfDelete = place;
            return;
        }
        File.Delete(home);
        try
        {
            if (!Directory.EnumerateFileSystemEntries(place.Home).Any())
                Directory.Delete(place.Home);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    // the Home copy Remove found this process running from; cleared by a later Install (the copy is wanted again)
    private static Place? _pendingSelfDelete;

    /// <summary>Call as the last thing before this process exits (after any message box): when Remove ran from the
    /// setup's own copy in <see cref="Place.Home"/>, starts a hidden cmd that deletes that copy, retrying for up to
    /// ~30 s until this process has let go of it, then removes the Home folder if it is empty (<c>rd</c> without /s).
    /// Deletes nothing else; does nothing when no such Remove happened (e.g. the downloaded or dist exe).</summary>
    public static void StartPendingSelfDelete()
    {
        Place? place = _pendingSelfDelete;
        _pendingSelfDelete = null;
        if (place == null)
            return;
        string exe = Path.GetFullPath(place.HomeExe), dir = Path.GetFullPath(place.Home);
        if (exe.Contains('"') || dir.Contains('"') || exe.Contains('%') || dir.Contains('%'))
            return;     // can't be quoted safely for cmd; leave the copy
        string retry = $"(for /l %i in (1,1,30) do @if exist \"{exe}\" (del /f /q \"{exe}\" >nul 2>&1 & "
                       + $"if exist \"{exe}\" ping -n 2 127.0.0.1 >nul))";
        try
        {
            Process.Start(new ProcessStartInfo("cmd.exe", $"/d /c \"{retry} & rd \"{dir}\" >nul 2>&1\"")
            {
                // through the shell, so cmd inherits none of this process's handles (a caller waiting on our
                // stdout/stderr isn't kept waiting for the cleanup); hidden window
                UseShellExecute = true, WindowStyle = ProcessWindowStyle.Hidden,
                WorkingDirectory = Path.GetTempPath(),
            })?.Dispose();
        }
        catch (Exception e) when (e is System.ComponentModel.Win32Exception or InvalidOperationException) { }
    }

    private static bool SamePath(string a, string b) =>
        string.Equals(Path.GetFullPath(a), Path.GetFullPath(b), StringComparison.OrdinalIgnoreCase);

    private static void TryDelete(string path)
    {
        try
        {
            if (Directory.Exists(path))
                Directory.Delete(path, recursive: true);
            else if (File.Exists(path))
                File.Delete(path);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    /// <summary>Sets the team's CAD folder as Scrimmage does (<see cref="TeamFolders.SetCad"/>; empty forgets it).</summary>
    public static void SetCad(string path) => TeamFolders.SetCad(path);
}
