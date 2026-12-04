using System.Security;
using Scrimmage.Inventor.Common;

namespace Scrimmage.Inventor.Setup;

/// <summary>The setup window: what's installed, the team's CAD folder (<see cref="CadFolderPanel"/>, shared with the
/// add-in's Scrimmage settings), <b>Install</b>/<b>Update</b>, <b>Remove</b> (when installed) and <b>Close</b>. While
/// Inventor is running, Install and Remove wait: "Close Inventor first" and <b>Try again</b>. The CAD folder is
/// written when Install/Update is pressed, not before.</summary>
internal sealed class SetupForm : Form
{
    private readonly Place _place;
    private readonly Label _status = NewLabel();
    private readonly Label _done = NewLabel();
    private readonly Label _running = NewLabel();
    private readonly CadFolderPanel _cad = new() { Dock = DockStyle.Fill };
    private readonly Button _install = new() { AutoSize = true };
    private readonly Button _remove = new() { Text = "Remove", AutoSize = true };
    private readonly Button _retry = new() { Text = "Try again", AutoSize = true };
    private readonly Button _close = new() { Text = "Close", AutoSize = true, DialogResult = DialogResult.Cancel };

    public SetupForm(Place place)
    {
        _place = place;
        Text = $"{Installer.DisplayName} setup";
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        AutoScaleMode = AutoScaleMode.Font;
        AutoSize = true;
        AutoSizeMode = AutoSizeMode.GrowAndShrink;
        Padding = new Padding(8);

        var intro = NewLabel();
        intro.Text = "Adds the Scrimmage panel to Inventor 2025 and later (Assemble tab): Export for Scrimmage writes "
                     + "an assembly's export into the team's CAD folder, for Scrimmage to open. Installs for you "
                     + "only; no administrator needed.";
        _running.Text = "Close Inventor first: Windows won't replace or remove an add-in Inventor has loaded.";
        _running.ForeColor = Color.Firebrick;

        var runningRow = Row(FlowDirection.LeftToRight);
        runningRow.Controls.Add(_running);
        runningRow.Controls.Add(_retry);
        var buttons = Row(FlowDirection.RightToLeft);
        buttons.Controls.Add(_close);
        buttons.Controls.Add(_remove);
        buttons.Controls.Add(_install);

        var layout = new TableLayoutPanel { ColumnCount = 1, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink };
        layout.Controls.Add(intro);
        layout.Controls.Add(_status);
        layout.Controls.Add(_cad);
        layout.Controls.Add(runningRow);
        layout.Controls.Add(_done);
        layout.Controls.Add(buttons);
        Controls.Add(layout);
        CancelButton = _close;
        AcceptButton = _install;

        _install.Click += (_, _) => Act(install: true);
        _remove.Click += (_, _) => Act(install: false);
        _retry.Click += (_, _) => Refresh();
        _close.Click += (_, _) => Close();
        Refresh();
    }

    private new void Refresh()
    {
        var (installed, version) = Installer.Status(_place.To);
        string mine = Installer.ThisVersion() ?? "?";
        _status.Text = installed
            ? $"Installed: version {version ?? "unknown"}. This setup has version {mine}."
            : $"Not installed. This setup installs version {mine}.";
        _install.Text = installed ? "Update" : "Install";
        _remove.Visible = installed;
        bool running = Installer.InventorRunning();
        _running.Parent!.Visible = running;
        _install.Enabled = !running;
        _remove.Enabled = !running;
        _done.Visible = _done.Text.Length > 0;
    }

    private void Act(bool install)
    {
        _done.Text = "";
        try
        {
            if (install)
            {
                Installer.Install(_place);
                _done.Text = "Installed. Start Inventor (restart it if it was open) and approve the add-in when "
                             + "Inventor asks: it isn't signed. The buttons are on the Assemble tab, in the "
                             + "Scrimmage panel.";
                try
                {
                    _cad.Save();
                }
                catch (Exception e) when (e is IOException or UnauthorizedAccessException)
                {
                    _done.Text += $"\n\nThe CAD folder couldn't be saved ({e.Message}). Set it later with "
                                  + "Scrimmage settings in Inventor.";
                }
            }
            else
            {
                Installer.Remove(_place);
                _done.Text = "Removed. The CAD folder setting is kept (Scrimmage uses it too).";
            }
        }
        catch (InventorRunningException)
        {
            // Refresh shows "Close Inventor first" and Try again
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or SecurityException
                                      or ArgumentException or NotSupportedException)
        {
            MessageBox.Show(this, $"{(install ? "Install" : "Remove")} failed: {e.Message}", Text,
                            MessageBoxButtons.OK, MessageBoxIcon.Warning);
        }
        Refresh();
    }

    private static Label NewLabel() => new()
    {
        AutoSize = true, MaximumSize = new Size(520, 0), Margin = new Padding(6), UseMnemonic = false,
    };

    private static FlowLayoutPanel Row(FlowDirection direction) => new()
    {
        FlowDirection = direction, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, Dock = DockStyle.Fill,
        WrapContents = false,
    };
}
