namespace Scrimmage.Inventor.Common;

/// <summary>The team's CAD folder as a form shows it (the add-in's Scrimmage settings and the installer): the folder,
/// or "not set", with <b>Browse...</b> and <b>Clear</b>. When <c>SCRIMMAGE_CAD</c> is set it shows that folder,
/// read-only, and says the environment variable wins. Nothing is written until <see cref="Save"/>.</summary>
public sealed class CadFolderPanel : UserControl
{
    public const string NotSet = "not set";

    private readonly TextBox _shown;
    private readonly Button _browse;
    private readonly Button _clear;
    private string? _folder;

    /// <summary>The folder chosen here (null: none); <c>SCRIMMAGE_CAD</c>'s when that is set.</summary>
    public string? Folder => _folder;

    /// <summary>Whether Browse or Clear changed the folder since the panel was made.</summary>
    public bool Changed { get; private set; }

    /// <summary>Raised when Browse or Clear changes <see cref="Folder"/>.</summary>
    public event EventHandler? FolderChanged;

    public CadFolderPanel()
    {
        _folder = TeamFolders.Cad();
        bool fromEnv = TeamFolders.CadFromEnvironment;

        AutoSize = true;
        AutoSizeMode = AutoSizeMode.GrowAndShrink;
        var grid = new TableLayoutPanel
        {
            ColumnCount = 3,
            AutoSize = true,
            AutoSizeMode = AutoSizeMode.GrowAndShrink,
        };
        grid.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        grid.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        grid.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));

        var label = new Label { Text = "CAD folder:", AutoSize = true, Margin = new Padding(3, 3, 3, 0) };
        grid.Controls.Add(label, 0, 0);
        grid.SetColumnSpan(label, 3);
        _shown = new TextBox
        {
            ReadOnly = true, Dock = DockStyle.Fill, MinimumSize = new Size(360, 0), TabStop = false,
        };
        _browse = new Button { Text = "Browse...", AutoSize = true, Enabled = !fromEnv };
        _clear = new Button { Text = "Clear", AutoSize = true, Enabled = !fromEnv };
        grid.Controls.Add(_shown, 0, 1);
        grid.Controls.Add(_browse, 1, 1);
        grid.Controls.Add(_clear, 2, 1);
        if (fromEnv)
        {
            var env = new Label
            {
                Text = "Set by the SCRIMMAGE_CAD environment variable, which wins over a folder chosen here.",
                AutoSize = true,
                MaximumSize = new Size(480, 0),
            };
            grid.Controls.Add(env, 0, 2);
            grid.SetColumnSpan(env, 3);
        }
        Controls.Add(grid);

        _browse.Click += (_, _) => Browse();
        _clear.Click += (_, _) => Set(null);
        ShowFolder();
    }

    /// <summary>Writes the chosen folder to folders.json (<see cref="TeamFolders.SetCad"/>: other folders kept, the
    /// file replaced in one step) when it changed here and <c>SCRIMMAGE_CAD</c> isn't set; otherwise writes
    /// nothing. Throws IOException or UnauthorizedAccessException when the file can't be written.</summary>
    public void Save()
    {
        if (Changed && !TeamFolders.CadFromEnvironment)
            TeamFolders.SetCad(_folder);
    }

    private void Browse()
    {
        using var dialog = new FolderBrowserDialog
        {
            Description = "The team's CAD folder (the shared or synced folder the team's CAD is in)",
            UseDescriptionForTitle = true,
            ShowNewFolderButton = true,
        };
        if (_folder != null && Directory.Exists(_folder))
            dialog.InitialDirectory = _folder;
        if (dialog.ShowDialog(FindForm()) == DialogResult.OK && !string.IsNullOrEmpty(dialog.SelectedPath))
            Set(dialog.SelectedPath);
    }

    private void Set(string? folder)
    {
        if (folder == _folder)
            return;
        _folder = folder;
        Changed = true;
        ShowFolder();
        FolderChanged?.Invoke(this, EventArgs.Empty);
    }

    private void ShowFolder()
    {
        _shown.Text = _folder ?? NotSet;
        _shown.ForeColor = _folder == null ? SystemColors.GrayText : SystemColors.WindowText;
        _clear.Enabled = _folder != null && !TeamFolders.CadFromEnvironment;
    }
}
