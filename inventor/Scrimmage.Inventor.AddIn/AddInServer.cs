using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using Inventor;
using Scrimmage.Inventor.Common;
using Scrimmage.Inventor.Core;
using IOPath = System.IO.Path;
using IOFile = System.IO.File;

namespace Scrimmage.Inventor.AddIn;

/// <summary>The Scrimmage panel on the Assembly tab: <b>Send to Scrimmage</b> (export the active assembly, then start
/// `scrimmage edit` on it; only when Scrimmage is found as Inventor starts), <b>Export for Scrimmage</b> (export only)
/// and <b>Scrimmage settings</b> (the team's CAD folder). The export goes where <see cref="ExportPlace.For"/> says: the
/// CAD folder's Inventor folder when this computer has one set and the assembly is outside it, else beside the
/// assembly. The buttons only read the document: nothing is saved, changed or closed.</summary>
[ComVisible(true)]
[Guid("51522835-59ab-4455-8aa1-e3a18e29ac78")]
public sealed class AddInServer : ApplicationAddInServer
{
    public const string ClientId = "{51522835-59AB-4455-8AA1-E3A18E29AC78}";
    private const string SendName = "Scrimmage.SendToScrimmage";
    private const string ExportName = "Scrimmage.ExportForScrimmage";
    private const string SettingsName = "Scrimmage.Settings";
    private const string PanelName = "Scrimmage.Panel";
    internal const string Title = "Scrimmage";
    private const string SendTitle = "Send to Scrimmage";
    private const string ExportTitle = "Export for Scrimmage";
    private const string SettingsTitle = "Scrimmage settings";

    private global::Inventor.Application? _app;
    private ButtonDefinition? _send;
    private ButtonDefinition? _export;
    private ButtonDefinition? _settings;
    private ApplicationEvents? _events;

    public void Activate(ApplicationAddInSite addInSiteObject, bool firstTime)
    {
        // First, before any Scrimmage.Inventor.Core type is touched: Core asks for the Inventor interop it was built
        // against, which may be newer than the one this Inventor has loaded (InteropResolver). Everything that uses
        // Core is in NoInlining methods, so their references are bound only when they first run.
        InteropResolver.Hook();
        try
        {
            Start(addInSiteObject);
        }
        catch (Exception e) when (e is COMException or InvalidCastException or ArgumentException)
        {
            // a ribbon Inventor doesn't have, say: the add-in stays loaded without its buttons rather than failing
            System.Diagnostics.Trace.WriteLine($"Scrimmage add-in: the buttons could not be added: {e.Message}");
        }
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    private void Start(ApplicationAddInSite site)
    {
        _app = site.Application;
        var defs = _app.CommandManager.ControlDefinitions;
        // Send only where it can start Scrimmage: an add-in-only install (no Scrimmage) shows Export and Settings
        bool scrimmage;
        try
        {
            scrimmage = Launch.Find(Launch.AddInDir()) != null;
        }
        catch (Exception)   // whatever goes wrong looking: no Send, but Export and Settings still load
        {
            scrimmage = false;
        }
        if (scrimmage)
        {
            _send = Existing(defs, SendName) ?? defs.AddButtonDefinition(
                "Send to\nScrimmage", SendName, CommandTypesEnum.kQueryOnlyCmdType, ClientId,
                "Exports this assembly and opens it in Scrimmage's Part tab. The export goes in the team's CAD " +
                "folder when this computer has one set (Scrimmage settings), else beside the assembly. " +
                "Open an assembly to use it.",
                SendTitle, Icons.Small("send"), Icons.Large("send"), ButtonDisplayEnum.kAlwaysDisplayText);
            _send.OnExecute += OnSend;
        }
        _export = Existing(defs, ExportName) ?? defs.AddButtonDefinition(
            "Export for\nScrimmage", ExportName, CommandTypesEnum.kQueryOnlyCmdType, ClientId,
            "Exports this assembly for Scrimmage without starting it: into the team's CAD folder when this " +
            "computer has one set (Scrimmage settings), else beside the assembly. Open an assembly to use it.",
            ExportTitle, Icons.Small("export"), Icons.Large("export"), ButtonDisplayEnum.kAlwaysDisplayText);
        _export.OnExecute += OnExport;
        _settings = Existing(defs, SettingsName) ?? defs.AddButtonDefinition(
            "Scrimmage\nsettings", SettingsName, CommandTypesEnum.kQueryOnlyCmdType, ClientId,
            "This computer's team CAD folder: where Export for Scrimmage and Send to Scrimmage put the export.",
            SettingsTitle, Icons.Small("settings"), Icons.Large("settings"), ButtonDisplayEnum.kAlwaysDisplayText);
        _settings.OnExecute += OnSettings;

        var tab = _app.UserInterfaceManager.Ribbons["Assembly"].RibbonTabs["id_TabAssemble"];
        RibbonPanel? panel = null;
        foreach (RibbonPanel p in tab.RibbonPanels)
        {
            if (p.InternalName == PanelName)
                panel = p;
        }
        panel ??= tab.RibbonPanels.Add("Scrimmage", PanelName, ClientId);
        var placed = new Dictionary<string, CommandControl>();
        foreach (CommandControl c in panel.CommandControls)
            placed[c.InternalName] = c;
        if (_send == null && placed.TryGetValue(SendName, out var stale))
        {
            try
            {
                stale.Delete();   // left from a load when Scrimmage was found
            }
            catch (COMException e)
            {
                // a stale Send left on the ribbon must not keep Export and Settings off it
                System.Diagnostics.Trace.WriteLine($"Scrimmage add-in: the old Send button could not be removed: "
                                                   + e.Message);
            }
        }
        if (_send != null && !placed.ContainsKey(SendName))
            panel.CommandControls.AddButton(_send, true);
        if (!placed.ContainsKey(ExportName))
            panel.CommandControls.AddButton(_export, true);
        if (!placed.ContainsKey(SettingsName))
            panel.CommandControls.AddButton(_settings, false);

        _events = _app.ApplicationEvents;
        _events.OnActivateDocument += OnDocumentChanged;
        _events.OnDeactivateDocument += OnDocumentChanged;
        UpdateEnabled();
    }

    private static ButtonDefinition? Existing(ControlDefinitions defs, string name)
    {
        foreach (ControlDefinition d in defs)
        {
            if (d.InternalName == name && d is ButtonDefinition b)
                return b;
        }
        return null;
    }

    private void OnDocumentChanged(_Document documentObject, EventTimingEnum beforeOrAfter, NameValueMap context,
        out HandlingCodeEnum handlingCode)
    {
        handlingCode = HandlingCodeEnum.kEventNotHandled;
        if (beforeOrAfter == EventTimingEnum.kAfter)
            UpdateEnabled();
    }

    /// <summary>Send and Export need an active assembly; Settings is always enabled.</summary>
    private void UpdateEnabled()
    {
        if (_app == null)
            return;
        try
        {
            var doc = _app.ActiveDocument;
            bool assembly = doc != null && doc.DocumentType == DocumentTypeEnum.kAssemblyDocumentObject;
            if (_send != null)
                _send.Enabled = assembly;
            if (_export != null)
                _export.Enabled = assembly;
        }
        catch (COMException)
        {
            // Inventor is busy or shutting down: leave the buttons as they are
        }
    }

    private void OnSend(NameValueMap context) => Run(SendTitle, Send);

    private void OnExport(NameValueMap context) => Run(ExportTitle, ExportOnly);

    private void OnSettings(NameValueMap context) => Run(SettingsTitle, Settings);

    private void Run(string title, Action<global::Inventor.Application> action)
    {
        if (_app == null)
            return;
        try
        {
            action(_app);
        }
        catch (Exception e)   // nothing may escape into Inventor
        {
            Message.Show(_app, $"{title} failed: {e.GetType().Name}: {e.Message}", warning: true);
        }
    }

    /// <summary>Send to Scrimmage: export, then start Scrimmage on the export (not waited for).</summary>
    private static void Send(global::Inventor.Application app)
    {
        if (!Export(app, SendTitle, out string? folder))
            return;
        IntPtr owner = Message.Hwnd(app);   // read here: Inventor's objects are for this thread only
        string? problem = Launch.Edit(folder, failure => Message.Show(owner, failure));
        if (problem != null)
            Message.Show(app, problem, warning: true);
    }

    /// <summary>Export for Scrimmage: export, then offer to open the folder in Explorer. Starts nothing else.</summary>
    private static void ExportOnly(global::Inventor.Application app)
    {
        if (!Export(app, ExportTitle, out string? folder))
            return;
        if (!Message.Ask(app, $"Exported to\n{folder}\n\nOpen the folder?"))
            return;
        try
        {
            // quoted whatever it holds: explorer.exe splits an unquoted path at commas
            using var p = System.Diagnostics.Process.Start("explorer.exe", "\"" + folder + "\"");
        }
        catch (Exception e) when (e is System.ComponentModel.Win32Exception or InvalidOperationException)
        {
            Message.Show(app, $"The export is in\n{folder}\n\nbut Explorer could not be opened: {e.Message}",
                warning: true);
        }
    }

    /// <summary>Scrimmage settings: the CAD-folder dialog, showing where the active assembly's export goes.</summary>
    private static void Settings(global::Inventor.Application app)
    {
        string? assembly = null;
        try
        {
            var doc = app.ActiveDocument;
            if (doc != null && doc.DocumentType == DocumentTypeEnum.kAssemblyDocumentObject
                && !string.IsNullOrEmpty(doc.FullFileName))
                assembly = doc.FullFileName;
        }
        catch (COMException)
        {
            // no place line, then
        }
        using var dialog = new SettingsDialog(assembly);
        dialog.ShowDialog(Message.Owner(app));
    }

    /// <summary>Writes the active assembly's export where <see cref="ExportPlace.For"/> says, asking first when the
    /// CAD folder is missing or the folder holds another assembly's export. True with the folder when it was written;
    /// false when nothing was (the student was told why, or said No). Runs on Inventor's UI thread for as long as the
    /// export takes (Inventor's API is single-threaded), with Inventor's progress bar titled
    /// <paramref name="title"/>.</summary>
    [MethodImpl(MethodImplOptions.NoInlining)]
    private static bool Export(global::Inventor.Application app, string title,
        [System.Diagnostics.CodeAnalysis.NotNullWhen(true)] out string? folder)
    {
        folder = null;
        var doc = app.ActiveDocument;
        if (doc == null || doc.DocumentType != DocumentTypeEnum.kAssemblyDocumentObject)
        {
            Message.Show(app, $"Open an assembly (.iam), then press {title}.");
            return false;
        }
        var asm = (AssemblyDocument)doc;
        string file = asm.FullFileName;
        if (string.IsNullOrEmpty(file))
        {
            Message.Show(app, "Save the assembly first: Scrimmage names the export after it.");
            return false;
        }
        string? cad = TeamFolders.Cad();
        var (target, kind) = ExportPlace.For(file, cad);
        if (kind == PlaceKind.CadMissing
            && !Message.Ask(app, $"The CAD folder {cad} isn't there. Is the drive connected?\n\n" +
                                 "Export beside the assembly instead?"))
            return false;
        var (occupant, other) = ExportPlace.Occupant(target, file, cad);
        if (occupant == OccupantKind.Other)
        {
            string question = other != null
                ? $"{target} holds the export of {other}.\n\nReplace it with {file}?"
                : $"{target} holds an export Scrimmage can't read.\n\nReplace it with {file}?";
            if (!Message.Ask(app, question))
            {
                Message.Show(app, "Nothing was written. Rename the assembly to export it.");
                return false;
            }
        }
        try
        {
            ExportWriter.CheckTarget(target);   // refuse a foreign folder before the slow part
            ExportModel model;
            using (var progress = new Progress(app, title))
                model = Extract.Run(asm, progress.Report);
            ExportWriter.Write(model, target);
        }
        catch (ExportFolderException e)
        {
            Message.Show(app, e.Message, warning: true);
            return false;
        }
        folder = target;
        return true;
    }

    public void Deactivate()
    {
        if (_events != null)
        {
            _events.OnActivateDocument -= OnDocumentChanged;
            _events.OnDeactivateDocument -= OnDocumentChanged;
        }
        if (_send != null)
            _send.OnExecute -= OnSend;
        if (_export != null)
            _export.OnExecute -= OnExport;
        if (_settings != null)
            _settings.OnExecute -= OnSettings;
        _events = null;
        _send = null;
        _export = null;
        _settings = null;
        _app = null;
        GC.Collect();
        GC.WaitForPendingFinalizers();
    }

    public void ExecuteCommand(int commandID)
    {
        // obsolete in Inventor's API; commands go through the buttons
    }

    public object? Automation => null;
}

/// <summary>Inventor's progress bar for an export (Extract.Run reports 0..100), else the status bar text.</summary>
internal sealed class Progress : IDisposable
{
    private readonly global::Inventor.Application _app;
    private readonly ProgressBar? _bar;
    private readonly string _title;
    private int _at;

    public Progress(global::Inventor.Application app, string title)
    {
        _app = app;
        _title = title;
        try
        {
            _bar = app.CreateProgressBar(false, 100, title, false, 0);
        }
        catch (COMException)
        {
            _bar = null;
        }
    }

    public void Report(string what, int pct)
    {
        try
        {
            if (_bar != null)
            {
                _bar.Message = what;
                for (; _at < Math.Min(pct, 100); _at++)
                    _bar.UpdateProgress();
            }
            else
            {
                _app.StatusBarText = $"{_title}: {pct}% {what}";
            }
        }
        catch (COMException)
        {
            // progress is only a display
        }
    }

    public void Dispose()
    {
        try
        {
            _bar?.Close();
            _app.StatusBarText = "";
        }
        catch (COMException)
        {
        }
    }
}

internal static class Message
{
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int MessageBoxW(IntPtr owner, string text, string caption, uint type);

    private const uint Ok = 0x0, YesNo = 0x4, Warning = 0x30, Question = 0x20, Information = 0x40;
    private const int IdYes = 6;

    public static void Show(global::Inventor.Application app, string text, bool warning = false) =>
        MessageBoxW(Hwnd(app), text, AddInServer.Title, Ok | (warning ? Warning : Information));

    /// <summary>A warning owned by the window <paramref name="owner"/>, from any thread.</summary>
    public static void Show(IntPtr owner, string text) =>
        MessageBoxW(owner, text, AddInServer.Title, Ok | Warning);

    /// <summary>A Yes/No question; true for Yes.</summary>
    public static bool Ask(global::Inventor.Application app, string text) =>
        MessageBoxW(Hwnd(app), text, AddInServer.Title, YesNo | Question) == IdYes;

    /// <summary>Inventor's main window, as a WinForms dialog's owner.</summary>
    public static System.Windows.Forms.IWin32Window? Owner(global::Inventor.Application app)
    {
        IntPtr h = Hwnd(app);
        return h == IntPtr.Zero ? null : new Window(h);
    }

    public static IntPtr Hwnd(global::Inventor.Application app)
    {
        try
        {
            return new IntPtr(app.MainFrameHWND);
        }
        catch (COMException)
        {
            return IntPtr.Zero;
        }
    }

    private sealed class Window(IntPtr handle) : System.Windows.Forms.IWin32Window
    {
        public IntPtr Handle { get; } = handle;
    }
}

/// <summary>The buttons' icons (Resources/&lt;name&gt;16.png and 32.png, embedded) as the IPictureDisp Inventor
/// wants.</summary>
internal static class Icons
{
    public static object? Small(string name) => Load(name + "16.png");
    public static object? Large(string name) => Load(name + "32.png");

    private static object? Load(string name)
    {
        try
        {
            using var s = typeof(Icons).Assembly.GetManifestResourceStream(name);
            if (s == null)
                return null;
            using var bmp = new System.Drawing.Bitmap(s);
            return PictureConverter.ToPicture(new System.Drawing.Bitmap(bmp));
        }
        catch (Exception e) when (e is ArgumentException or ExternalException)
        {
            return null;   // a button without an icon still works
        }
    }

    private sealed class PictureConverter : System.Windows.Forms.AxHost
    {
        private PictureConverter() : base("") { }

        public static object? ToPicture(System.Drawing.Image image) => GetIPictureDispFromPicture(image);
    }
}

/// <summary>Lets the add-in run on an Inventor whose interop is older than the one it was built against.
///
/// Inventor has its own Autodesk.Inventor.Interop loaded when it loads the add-in; .NET refuses to bind a reference
/// to a higher version than the one loaded, so on Inventor 2025 or 2026 a build against 2027's interop would fail
/// with FileLoadException. This hands back the interop Inventor already loaded (and Scrimmage.Inventor.Core and
/// .Common from beside the add-in, should Inventor's loader not find them). Hooked by the module initializer and
/// again at the top of Activate; it touches no Inventor type itself.</summary>
internal static class InteropResolver
{
    private const string Interop = "Autodesk.Inventor.Interop";
    private const string Core = "Scrimmage.Inventor.Core";
    private const string Common = "Scrimmage.Inventor.Common";
    private static int _hooked;

#pragma warning disable CA2255   // on purpose: hooked before Inventor first calls into the add-in
    [ModuleInitializer]
    internal static void Init() => Hook();
#pragma warning restore CA2255

    public static void Hook()
    {
        if (Interlocked.Exchange(ref _hooked, 1) == 1)
            return;
        AppDomain.CurrentDomain.AssemblyResolve += Resolve;
    }

    private static Assembly? Resolve(object? sender, ResolveEventArgs args)
    {
        string? name = new AssemblyName(args.Name).Name;
        if (name == Interop)
        {
            return AppDomain.CurrentDomain.GetAssemblies()
                .Where(a => a.GetName().Name == Interop)
                .OrderByDescending(a => a.GetName().Version)
                .FirstOrDefault();
        }
        if (name is Core or Common)
        {
            string? dir = IOPath.GetDirectoryName(typeof(InteropResolver).Assembly.Location);
            string dll = IOPath.Combine(dir ?? "", name + ".dll");
            if (!string.IsNullOrEmpty(dir) && IOFile.Exists(dll))
                return Assembly.LoadFrom(dll);
        }
        return null;
    }
}
