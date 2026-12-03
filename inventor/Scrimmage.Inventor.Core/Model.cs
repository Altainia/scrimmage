using System.Text.Json.Serialization;

namespace Scrimmage.Inventor.Core;

// The export (inventor.json), mirroring scrimmage/cad/inventor_export.py: JSON keys are the Python field names.
// Meters, kilograms, kg m^2, in the top assembly's space; a mesh is in its part's own coordinates.

public sealed class ExportModel
{
    public const int CurrentFormat = 1;

    [JsonPropertyName("format")] public int Format { get; set; } = CurrentFormat;
    [JsonPropertyName("inventor_version")] public string InventorVersion { get; set; } = "";
    [JsonPropertyName("assembly")] public ExportAssembly Assembly { get; set; } = new();
    [JsonPropertyName("units_note")] public string UnitsNote { get; set; } = "meters, kilograms, kg m^2";
    [JsonPropertyName("pieces")] public List<ExportPiece> Pieces { get; set; } = new();
    [JsonPropertyName("groups")] public List<ExportGroup> Groups { get; set; } = new();
    [JsonPropertyName("constraints")] public List<object> Constraints { get; set; } = new();
    [JsonPropertyName("joints")] public List<object> Joints { get; set; } = new();
    [JsonPropertyName("dof")] public List<object> Dof { get; set; } = new();
    [JsonPropertyName("problems")] public List<string> Problems { get; set; } = new();

    /// <summary>The meshes to write under meshes/, by file name (ExportPiece.Mesh).</summary>
    [JsonIgnore] public Dictionary<string, Mesh> Meshes { get; } = new(StringComparer.OrdinalIgnoreCase);
}

public sealed class ExportAssembly
{
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("file")] public string File { get; set; } = "";
}

public sealed class ExportPiece
{
    [JsonPropertyName("key")] public string Key { get; set; } = "";
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("part_file")] public string PartFile { get; set; } = "";
    /// <summary>Keys of the enclosing subassemblies, outermost first.</summary>
    [JsonPropertyName("group")] public List<string> Group { get; set; } = new();
    /// <summary>4x4, row-major, translation in meters.</summary>
    [JsonPropertyName("transform")] public double[] Transform { get; set; } = Identity();
    [JsonPropertyName("mesh")] public string? Mesh { get; set; }
    [JsonPropertyName("material")] public string? Material { get; set; }
    /// <summary>kg/m^3.</summary>
    [JsonPropertyName("density")] public double? Density { get; set; }
    [JsonPropertyName("mass")] public double Mass { get; set; }
    [JsonPropertyName("com")] public double[] Com { get; set; } = new double[3];
    /// <summary>xx, yy, zz, xy, xz, yz (the tensor's entries) about the center of mass, assembly axes.</summary>
    [JsonPropertyName("inertia")] public double[] Inertia { get; set; } = new double[6];
    [JsonPropertyName("mass_overridden")] public bool MassOverridden { get; set; }
    [JsonPropertyName("grounded")] public bool Grounded { get; set; }
    [JsonPropertyName("suppressed")] public bool Suppressed { get; set; }
    [JsonPropertyName("content_center")] public bool ContentCenter { get; set; }

    public static double[] Identity() => new double[] { 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1 };
}

public sealed class ExportGroup
{
    [JsonPropertyName("key")] public string Key { get; set; } = "";
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("flexible")] public bool Flexible { get; set; }
    [JsonPropertyName("grounded")] public bool Grounded { get; set; }
}
