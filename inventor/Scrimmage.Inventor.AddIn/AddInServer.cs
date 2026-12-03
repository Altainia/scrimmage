using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using Inventor;
using Scrimmage.Inventor.Core;
using IOPath = System.IO.Path;
using IOFile = System.IO.File;

namespace Scrimmage.Inventor.AddIn;

/// <summary>The Send to Scrimmage button: on a Scrimmage panel of the Assembly tab, it exports the active assembly
/// to &lt;assembly folder&gt;\&lt;name&gt;.scrimmage-inventor\ and starts `scrimmage edit` on it. It only reads the
/// document: nothing is saved, changed or closed.</summary>
[ComVisible(true)]
[Guid("51522835-59ab-4455-8aa1-e3a18e29ac78")]
public sealed class AddInServer : ApplicationAddInServer
{
    public const string ClientId = "{51522835-59AB-4455-8AA1-E3A18E29AC78}";
    private const string ButtonName = "Scrimmage.SendToScrimmage";
    private const string PanelName = "Scrimmage.Panel";
    internal const string Title = "Scrimmage";

    private global::Inventor.Application? _app;
    private ButtonDefinition? _button;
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
            // a ribbon Inventor doesn't have, say: the add-in stays loaded without its button rather than failing
            System.Diagnostics.Trace.WriteLine($"Scrimmage add-in: the button could not be added: {e.Message}");
        }
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    private void Start(ApplicationAddInSite site)
    {
        _app = site.Application;
        var defs = _app.CommandManager.ControlDefinitions;
        _button = Existing(defs) ?? defs.AddButtonDefinition(
            "Send to\nScrimmage", ButtonName, CommandTypesEnum.kQueryOnlyCmdType, ClientId,
            "Opens this assembly in Scrimmage's Part tab (writes <assembly>.scrimmage-inventor beside it). " +
            "Open an assembly to use it.",
            "Send to Scrimmage", Icons.Small(), Icons.Large(), ButtonDisplayEnum.kAlwaysDisplayText);
        _button.OnExecute += OnExecute;

        var tab = _app.UserInterfaceManager.Ribbons["Assembly"].RibbonTabs["id_TabAssemble"];
        RibbonPanel? panel = null;
        foreach (RibbonPanel p in tab.RibbonPanels)
        {
            if (p.InternalName == PanelName)
                panel = p;
        }
        panel ??= tab.RibbonPanels.Add("Scrimmage", PanelName, ClientId);
        bool placed = false;
        foreach (CommandControl c in panel.CommandControls)
        {
            if (c.InternalName == ButtonName)
                placed = true;
        }
        if (!placed)
            panel.CommandControls.AddButton(_button, true);

        _events = _app.ApplicationEvents;
        _events.OnActivateDocument += OnDocumentChanged;
        _events.OnDeactivateDocument += OnDocumentChanged;
        UpdateEnabled();
    }

    private static ButtonDefinition? Existing(ControlDefinitions defs)
    {
        foreach (ControlDefinition d in defs)
        {
            if (d.InternalName == ButtonName && d is ButtonDefinition b)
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

    private void UpdateEnabled()
    {
        if (_app == null || _button == null)
            return;
        try
        {
            var doc = _app.ActiveDocument;
            _button.Enabled = doc != null && doc.DocumentType == DocumentTypeEnum.kAssemblyDocumentObject;
        }
        catch (COMException)
        {
            // Inventor is busy or shutting down: leave the button as it is
        }
    }

    private void OnExecute(NameValueMap context)
    {
        if (_app == null)
            return;
        try
        {
            Send(_app);
        }
        catch (Exception e)   // nothing may escape into Inventor
        {
            Message.Show(_app, $"Send to Scrimmage failed: {e.GetType().Name}: {e.Message}", warning: true);
        }
    }

    /// <summary>Export the active assembly, then start Scrimmage on it. Runs on Inventor's UI thread for as long as
    /// the export takes (Inventor's API is single-threaded), with Inventor's progress bar; starting Scrimmage doesn't
    /// wait for it.</summary>
    [MethodImpl(MethodImplOptions.NoInlining)]
    private static void Send(global::Inventor.Application app)
    {
        var doc = app.ActiveDocument;
        if (doc == null || doc.DocumentType != DocumentTypeEnum.kAssemblyDocumentObject)
        {
            Message.Show(app, "Open an assembly (.iam), then press Send to Scrimmage.");
            return;
        }
        var asm = (AssemblyDocument)doc;
        string file = asm.FullFileName;
        if (string.IsNullOrEmpty(file))
        {
            Message.Show(app, "Save the assembly first: the export goes in a folder beside it.");
            return;
        }
        string outDir = IOPath.Combine(IOPath.GetDirectoryName(file)!,
            IOPath.GetFileNameWithoutExtension(file) + ".scrimmage-inventor");
        try
        {
            ExportWriter.CheckTarget(outDir);   // refuse a foreign folder before the slow part
            ExportModel model;
            using (var progress = new Progress(app))
                model = Extract.Run(asm, progress.Report);
            ExportWriter.Write(model, outDir);
        }
        catch (ExportFolderException e)
        {
            Message.Show(app, e.Message, warning: true);
            return;
        }
        string? problem = Launch.Edit(outDir);
        if (problem != null)
            Message.Show(app, problem, warning: true);
    }

    public void Deactivate()
    {
        if (_events != null)
        {
            _events.OnActivateDocument -= OnDocumentChanged;
            _events.OnDeactivateDocument -= OnDocumentChanged;
        }
        if (_button != null)
            _button.OnExecute -= OnExecute;
        _events = null;
        _button = null;
        _app = null;
        GC.Collect();
        GC.WaitForPendingFinalizers();
    }

    public void ExecuteCommand(int commandID)
    {
        // obsolete in Inventor's API; commands go through the button
    }

    public object? Automation => null;
}

/// <summary>Inventor's progress bar for an export (Extract.Run reports 0..100), else the status bar text.</summary>
internal sealed class Progress : IDisposable
{
    private readonly global::Inventor.Application _app;
    private readonly ProgressBar? _bar;
    private int _at;

    public Progress(global::Inventor.Application app)
    {
        _app = app;
        try
        {
            _bar = app.CreateProgressBar(false, 100, "Send to Scrimmage", false, 0);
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
                _app.StatusBarText = $"Send to Scrimmage: {pct}% {what}";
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

    private const uint Ok = 0x0, Warning = 0x30, Information = 0x40;

    public static void Show(global::Inventor.Application app, string text, bool warning = false)
    {
        IntPtr owner = IntPtr.Zero;
        try
        {
            owner = new IntPtr(app.MainFrameHWND);
        }
        catch (COMException)
        {
        }
        MessageBoxW(owner, text, AddInServer.Title, Ok | (warning ? Warning : Information));
    }
}

/// <summary>The button's icons (Resources/*.png, embedded) as the IPictureDisp Inventor wants.</summary>
internal static class Icons
{
    public static object? Small() => Load("send16.png");
    public static object? Large() => Load("send32.png");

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
/// with FileLoadException. This hands back the interop Inventor already loaded (and Scrimmage.Inventor.Core from
/// beside the add-in, should Inventor's loader not find it). Hooked by the module initializer and again at the top
/// of Activate; it touches no Inventor type itself.</summary>
internal static class InteropResolver
{
    private const string Interop = "Autodesk.Inventor.Interop";
    private const string Core = "Scrimmage.Inventor.Core";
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
        if (name == Core)
        {
            string? dir = IOPath.GetDirectoryName(typeof(InteropResolver).Assembly.Location);
            string dll = IOPath.Combine(dir ?? "", Core + ".dll");
            if (!string.IsNullOrEmpty(dir) && IOFile.Exists(dll))
                return Assembly.LoadFrom(dll);
        }
        return null;
    }
}
