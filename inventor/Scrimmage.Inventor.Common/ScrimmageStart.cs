using System.Diagnostics;
using System.Text;

namespace Scrimmage.Inventor.Common;

/// <summary>Starting Scrimmage in a console window of its own and saying why when it stops at once (#300). The window
/// closes when Scrimmage ends, taking its message with it, so Scrimmage is told (in
/// <see cref="FailureFileEnv"/>) to also write the end of what it printed on stderr to a file when it stops with an
/// error; <see cref="Failure"/> reads it back into the message the add-in shows.</summary>
public static class ScrimmageStart
{
    /// <summary>scrimmage/__main__.py's FAILURE_FILE_ENV.</summary>
    public const string FailureFileEnv = "SCRIMMAGE_FAILURE_FILE";

    /// <summary>How long Send to Scrimmage watches for Scrimmage stopping: a failure to start comes well within it,
    /// and after it a stop is someone closing the window.</summary>
    public static readonly TimeSpan Watch = TimeSpan.FromSeconds(60);

    /// <summary>The most lines of Scrimmage's message a message box shows.</summary>
    public const int ShownLines = 15;

    /// <summary>Exit codes that mean someone stopped it, not a failure: the console window closed
    /// (STATUS_CONTROL_C_EXIT) and Ctrl+C.</summary>
    private static readonly HashSet<int> Stopped = new() { unchecked((int)0xC000013A), 130 };

    /// <summary>A new file name in the temp folder for one start's failure text (not created).</summary>
    public static string NewFailureFile() =>
        Path.Combine(Path.GetTempPath(), $"scrimmage-send-{Guid.NewGuid():N}.txt");

    /// <summary>Starts <paramref name="exe"/> with <paramref name="args"/> in its own console window, telling it to
    /// write its failure to <paramref name="failureFile"/>. Throws as Process.Start does.</summary>
    public static Process Start(string exe, IEnumerable<string> args, string? workingDirectory, string failureFile)
    {
        var start = new ProcessStartInfo(exe)
        {
            UseShellExecute = false,   // a console program: Windows gives it its own console window
            WorkingDirectory = workingDirectory ?? "",
        };
        foreach (string a in args)
            start.ArgumentList.Add(a);
        start.Environment[FailureFileEnv] = failureFile;
        return Process.Start(start) ?? throw new InvalidOperationException("the process didn't start");
    }

    /// <summary>Waits up to <paramref name="watch"/> for <paramref name="p"/> to end. The message to show when it
    /// ended with an error in that time, else null (still running, it succeeded, or someone stopped it). The failure
    /// file is deleted either way. <paramref name="rerun"/> is the command that shows the message again.</summary>
    public static string? Failure(Process p, string failureFile, TimeSpan watch, string rerun, string exportFolder)
    {
        try
        {
            if (!p.WaitForExit(watch))
                return null;
            int code = p.ExitCode;
            if (code == 0 || Stopped.Contains(code))
                return null;
            string said = Said(failureFile);
            var text = new StringBuilder($"Scrimmage stopped as it started (exit code {code}).");
            text.Append(said.Length > 0
                ? $" It said:\n\n{said}\n\n"
                : " It didn't say why before its window closed.\n\n");
            text.Append($"The export is in\n{exportFolder}\n\nTo see Scrimmage's message again, run this in a " +
                        $"terminal:\n{rerun}");
            return text.ToString();
        }
        finally
        {
            try
            {
                File.Delete(failureFile);
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException)
            {
            }
        }
    }

    /// <summary>The last <see cref="ShownLines"/> lines of the failure file ("" when there is none).</summary>
    private static string Said(string failureFile)
    {
        try
        {
            if (!File.Exists(failureFile))
                return "";
            string[] lines = File.ReadAllText(failureFile, Encoding.UTF8).TrimEnd().Split('\n');
            return string.Join("\n", lines.Skip(Math.Max(0, lines.Length - ShownLines))).Replace("\r", "");
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            return "";
        }
    }

    /// <summary>A command line for a terminal: each part quoted when it needs it.</summary>
    public static string CommandLine(string exe, IEnumerable<string> args) =>
        string.Join(" ", new[] { exe }.Concat(args).Select(a => a.Length == 0 || a.Any(char.IsWhiteSpace) ||
                                                                 a.Contains('&') ? $"\"{a}\"" : a));
}
