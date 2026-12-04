using System.Drawing;
using System.Windows.Forms;
using Scrimmage.Inventor.Common;

namespace Scrimmage.Inventor.AddIn;

/// <summary>The Scrimmage settings dialog: this computer's team CAD folder (<see cref="CadFolderPanel"/>) and where
/// the active assembly's export goes with it. OK writes folders.json; Cancel writes nothing. Uses no Inventor type:
/// the caller passes the active assembly's file.</summary>
internal sealed class SettingsDialog : Form
{
    private readonly CadFolderPanel _cad = new() { Dock = DockStyle.Fill };
    private readonly Label _place = new()
    {
        AutoSize = true, MaximumSize = new Size(480, 0), Margin = new Padding(6), UseMnemonic = false,
    };
    private readonly string? _assembly;

    /// <param name="assemblyFile">The active assembly's file, or null when no saved assembly is active.</param>
    public SettingsDialog(string? assemblyFile)
    {
        _assembly = assemblyFile;
        Text = "Scrimmage settings";
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        MinimizeBox = false;
        ShowInTaskbar = false;
        StartPosition = FormStartPosition.CenterParent;
        AutoScaleMode = AutoScaleMode.Font;
        AutoSize = true;
        AutoSizeMode = AutoSizeMode.GrowAndShrink;
        Padding = new Padding(8);

        var ok = new Button { Text = "OK", AutoSize = true, DialogResult = DialogResult.None };
        var cancel = new Button { Text = "Cancel", AutoSize = true, DialogResult = DialogResult.Cancel };
        var buttons = new FlowLayoutPanel
        {
            FlowDirection = FlowDirection.RightToLeft,
            AutoSize = true,
            AutoSizeMode = AutoSizeMode.GrowAndShrink,
            Dock = DockStyle.Fill,
        };
        buttons.Controls.Add(cancel);
        buttons.Controls.Add(ok);

        var layout = new TableLayoutPanel
        {
            ColumnCount = 1,
            AutoSize = true,
            AutoSizeMode = AutoSizeMode.GrowAndShrink,
        };
        layout.Controls.Add(_cad);
        layout.Controls.Add(_place);
        layout.Controls.Add(buttons);
        Controls.Add(layout);
        AcceptButton = ok;
        CancelButton = cancel;

        _place.Visible = _assembly != null;
        _cad.FolderChanged += (_, _) => ShowPlace();
        ok.Click += (_, _) => Save();
        ShowPlace();
    }

    private void ShowPlace()
    {
        if (_assembly == null)
            return;
        string name = System.IO.Path.GetFileName(_assembly);
        try
        {
            var (folder, kind) = ExportPlace.For(_assembly, _cad.Folder);
            _place.Text = kind switch
            {
                PlaceKind.Cad => $"{name}'s export will go in the CAD folder:\n{folder}",
                PlaceKind.CadMissing => $"The CAD folder isn't there now. Exporting {name} will ask whether to " +
                                        $"export beside it instead:\n{folder}",
                _ => _cad.Folder == null
                    ? $"No CAD folder: {name}'s export will go beside it:\n{folder}"
                    : $"{name} is in the CAD folder, so its export will go beside it:\n{folder}",
            };
        }
        catch (Exception e) when (e is ArgumentException or NotSupportedException or System.IO.PathTooLongException)
        {
            _place.Text = "";
        }
    }

    private void Save()
    {
        try
        {
            _cad.Save();
            DialogResult = DialogResult.OK;
        }
        catch (Exception e) when (e is System.IO.IOException or UnauthorizedAccessException)
        {
            MessageBox.Show(this, $"The CAD folder could not be saved in {TeamFolders.Store()}:\n{e.Message}",
                AddInServer.Title, MessageBoxButtons.OK, MessageBoxIcon.Warning);
        }
    }
}
