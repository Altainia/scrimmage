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
    [JsonPropertyName("constraints")] public List<ExportConstraint> Constraints { get; set; } = new();
    [JsonPropertyName("joints")] public List<ExportJoint> Joints { get; set; } = new();
    [JsonPropertyName("dof")] public List<ExportDof> Dof { get; set; } = new();
    [JsonPropertyName("problems")] public List<string> Problems { get; set; } = new();

    /// <summary>The meshes to write under meshes/, by file name (ExportPiece.Mesh).</summary>
    [JsonIgnore] public Dictionary<string, Mesh> Meshes { get; } = new(StringComparer.OrdinalIgnoreCase);
}

public sealed class ExportAssembly
{
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("file")] public string File { get; set; } = "";
    /// <summary>Which assembly this is (Scrimmage.Inventor.Common.AssemblyIdentity), taken with the exporting
    /// computer's CAD folder, so a teammate's export of the same synced assembly is known as the same.</summary>
    [JsonPropertyName("identity")] public string Identity { get; set; } = "";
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

/// <summary>An assembly constraint at any level. <c>a</c> / <c>b</c> are piece keys, a subassembly's key for its own
/// origin and work features, or "@ground" for the top assembly's own.</summary>
public sealed class ExportConstraint
{
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    /// <summary>mate flush angle tangent insert rotate_rotate rotate_translate other.</summary>
    [JsonPropertyName("type")] public string Type { get; set; } = "other";
    [JsonPropertyName("a")] public string A { get; set; } = "";
    [JsonPropertyName("b")] public string B { get; set; } = "";
    /// <summary>See <see cref="Geometry"/>: {"kind": ..., "point", "normal" | "direction", "radius"}.</summary>
    [JsonPropertyName("geom_a")] public Dictionary<string, object> GeomA { get; set; } = Geometry.Unknown();
    [JsonPropertyName("geom_b")] public Dictionary<string, object> GeomB { get; set; } = Geometry.Unknown();
    /// <summary>m (mate, flush, tangent, insert).</summary>
    [JsonPropertyName("offset")] public double? Offset { get; set; }
    /// <summary>rad (angle).</summary>
    [JsonPropertyName("angle")] public double? Angle { get; set; }
    /// <summary>mate (a mate with no direction choice), flush, opposed, aligned.</summary>
    [JsonPropertyName("solution")] public string? Solution { get; set; }
    [JsonPropertyName("suppressed")] public bool Suppressed { get; set; }
    /// <summary>rotate_rotate: turns of b per turn of a.</summary>
    [JsonPropertyName("ratio")] public double? Ratio { get; set; }
    /// <summary>rotate_translate: m of travel per turn.</summary>
    [JsonPropertyName("distance")] public double? Distance { get; set; }
    /// <summary>rotate_rotate / rotate_translate: Inventor's Reverse solution (ForwardDirection false).</summary>
    [JsonPropertyName("reverse")] public bool Reverse { get; set; }
    /// <summary>What is wrong when Inventor marks it sick (<see cref="Extract.Sick"/>), else null (#299).</summary>
    [JsonPropertyName("sick")] public string? Sick { get; set; }
}

/// <summary>An Inventor (assembly) Joint at any level; origin in m, axis a unit vector, top-assembly space.</summary>
public sealed class ExportJoint
{
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    /// <summary>rigid rotational slider cylindrical planar ball.</summary>
    [JsonPropertyName("type")] public string Type { get; set; } = "";
    [JsonPropertyName("a")] public string A { get; set; } = "";
    [JsonPropertyName("b")] public string B { get; set; } = "";
    [JsonPropertyName("origin")] public double[] Origin { get; set; } = new double[3];
    /// <summary>The turning axis (rotational, cylindrical), the sliding direction (slider, cylindrical), the plane's
    /// normal (planar); (0, 0, 1) when the joint has none.</summary>
    [JsonPropertyName("axis")] public double[] Axis { get; set; } = { 0, 0, 1 };
    /// <summary>rad (rotational) or m (slider, cylindrical), when both ends are limited.</summary>
    [JsonPropertyName("limits")] public double[]? Limits { get; set; }
    /// <summary>Where the joint is now, measured as its limits are (from the joint's zero): rad (rotational) or m
    /// (slider, cylindrical); null when Inventor didn't say. The CAD shows the parts at this position.</summary>
    [JsonPropertyName("position")] public double? Position { get; set; }
    [JsonPropertyName("suppressed")] public bool Suppressed { get; set; }
    /// <summary>Locked in Inventor (the joint's Lock command): held still for now.</summary>
    [JsonPropertyName("locked")] public bool Locked { get; set; }
    /// <summary>As <see cref="ExportConstraint.Sick"/>.</summary>
    [JsonPropertyName("sick")] public string? Sick { get; set; }
}

/// <summary>Inventor's own count of an occurrence's remaining freedoms (unit vectors, top-assembly space).</summary>
public sealed class ExportDof
{
    [JsonPropertyName("key")] public string Key { get; set; } = "";
    [JsonPropertyName("translations")] public List<double[]> Translations { get; set; } = new();
    [JsonPropertyName("rotations")] public List<double[]> Rotations { get; set; } = new();
    /// <summary>m.</summary>
    [JsonPropertyName("center")] public double[] Center { get; set; } = new double[3];
}
