using System.Runtime.InteropServices;
using System.Security;
using System.Text.Json;

namespace Scrimmage.Inventor.Setup;

/// <summary>ScrimmageInventorSetup.exe. With no arguments it opens the setup window. The command line is for Windows'
/// Apps list (which runs <c>/remove</c>) and tests:
/// <code>
/// /install [--to DIR] [--key NAME] [--home DIR] [--cad PATH]
/// /remove  [--to DIR] [--key NAME] [--home DIR]
/// /status  --out FILE [--to DIR]          writes {"installed": bool, "version": str|null}
/// </code>
/// Exit 0 done, 3 Inventor running (nothing changed), 2 bad use or a failed write. Messages go to stderr/stdout when
/// the caller gave the process those handles, else (run from the Apps list or Explorer) to a message box.
/// <c>SCRIMMAGE_SETUP_FAKE_RUNNING</c> (1 or 0, tests only) answers "is Inventor running?" instead of looking.</summary>
internal static class Program
{
    private const int Done = 0, BadUse = 2, Running = 3;

    private static readonly Dictionary<string, string[]> Options = new(StringComparer.OrdinalIgnoreCase)
    {
        ["/install"] = new[] { "--to", "--key", "--home", "--cad" },
        ["/remove"] = new[] { "--to", "--key", "--home" },
        ["/status"] = new[] { "--out", "--to" },
    };

    [STAThread]
    private static int Main(string[] args)
    {
        if (args.Length == 0)
        {
            ApplicationConfiguration.Initialize();
            Application.Run(new SetupForm(Place.Default()));
            Installer.StartPendingSelfDelete();      // last: the window has closed
            return Done;
        }
        int code = Command(args);
        Installer.StartPendingSelfDelete();          // last: after any message box, just before this process exits
        return code;
    }

    private static int Command(string[] args)
    {
        string command = args[0];
        if (!Options.TryGetValue(command, out string[]? allowed))
            return Usage($"unknown command {command}");
        var given = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        for (int i = 1; i < args.Length; i += 2)
        {
            if (!allowed.Contains(args[i], StringComparer.OrdinalIgnoreCase))
                return Usage($"{command} doesn't take {args[i]}");
            if (i + 1 >= args.Length)
                return Usage($"{args[i]} needs a value");
            if (!given.TryAdd(args[i], args[i + 1]))
                return Usage($"{args[i]} given twice");
        }
        Place place = Place.Default();
        if (given.TryGetValue("--to", out string? to))
            place = place with { To = to };
        if (given.TryGetValue("--home", out string? home))
            place = place with { Home = home };
        if (given.TryGetValue("--key", out string? key))
        {
            if (key.Length == 0 || key.IndexOfAny(new[] { '\\', '/' }) >= 0)
                return Usage("--key must be a plain name");
            place = place with { Key = key };
        }
        if (place.To.Length == 0 || place.Home.Length == 0)
            return Usage("--to and --home need a folder");

        try
        {
            switch (command.ToLowerInvariant())
            {
                case "/install":
                    Installer.Install(place);
                    if (given.TryGetValue("--cad", out string? cad))
                        Installer.SetCad(cad);
                    Say($"{Installer.DisplayName} {Installer.ThisVersion()} is installed in {place.Bundle}. "
                        + "Restart Inventor and approve the add-in once.", error: false);
                    return Done;
                case "/remove":
                    Installer.Remove(place);
                    Say($"{Installer.DisplayName} was removed.", error: false);
                    return Done;
                default:
                    if (!given.TryGetValue("--out", out string? outFile))
                        return Usage("/status needs --out FILE");
                    var (installed, version) = Installer.Status(place.To);
                    File.WriteAllText(outFile, JsonSerializer.Serialize(new { installed, version }));
                    return Done;
            }
        }
        catch (InventorRunningException e)
        {
            Say(e.Message, error: true);
            return Running;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or SecurityException
                                      or ArgumentException or NotSupportedException)
        {
            Say($"{Installer.DisplayName}: {command} failed: {e.Message}", error: true);
            return BadUse;
        }
    }

    private static int Usage(string why)
    {
        Say($"ScrimmageInventorSetup: {why}. Usage: /install [--to DIR] [--key NAME] [--home DIR] [--cad PATH] | "
            + "/remove [--to DIR] [--key NAME] [--home DIR] | /status --out FILE [--to DIR]; "
            + "no arguments opens the setup window.", error: true);
        return BadUse;
    }

    // a windowed exe has standard handles only when its caller passed them (a test, a redirected shell)
    private static void Say(string message, bool error)
    {
        IntPtr handle = GetStdHandle(error ? StdError : StdOutput);
        if (handle != IntPtr.Zero && handle != new IntPtr(-1))
        {
            TextWriter w = error ? Console.Error : Console.Out;
            w.WriteLine(message);
            w.Flush();
            return;
        }
        MessageBox.Show(message, Installer.DisplayName, MessageBoxButtons.OK,
                        error ? MessageBoxIcon.Warning : MessageBoxIcon.Information);
    }

    private const int StdOutput = -11, StdError = -12;

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern IntPtr GetStdHandle(int which);
}
