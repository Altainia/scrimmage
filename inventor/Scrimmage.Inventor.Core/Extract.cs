using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using Inventor;

namespace Scrimmage.Inventor.Core;

/// <summary>Reads facts out of an open assembly into an <see cref="ExportModel"/>. Reads only: nothing in the
/// document is changed. Inventor's API is cm / kg / rad; the model is m / kg / kg m^2.</summary>
public static class Extract
{
    /// <summary>Chord tolerance for meshes, in cm (Inventor's unit).</summary>
    public const double FacetToleranceCm = 0.05;

    private const double Cm = 0.01, Cm2 = 1e-4;
    private static readonly Regex Instance = new(@":\d+$");

    public static ExportModel Run(AssemblyDocument doc, Action<string, int>? progress = null)
    {
        var model = new ExportModel
        {
            InventorVersion = Version(doc),
            Assembly = new ExportAssembly
            {
                Name = System.IO.Path.GetFileNameWithoutExtension(doc.FullFileName),
                File = doc.FullFileName,
            },
        };
        progress?.Invoke("Reading the assembly", 0);
        var leaves = new List<(ComponentOccurrence occ, string key, List<string> group)>();
        Walk(doc.ComponentDefinition.Occurrences, "", new List<string>(), leaves, model);

        var meshes = new Dictionary<string, string?>(StringComparer.OrdinalIgnoreCase);   // part document -> mesh
        for (int i = 0; i < leaves.Count; i++)
        {
            var (occ, key, group) = leaves[i];
            progress?.Invoke($"Reading {key}", (int)(100.0 * i / Math.Max(1, leaves.Count)));
            try
            {
                var piece = Piece(occ, key, group, meshes, model);
                if (piece != null)
                    model.Pieces.Add(piece);
            }
            catch (Exception e) when (e is COMException or InvalidCastException)
            {
                model.Problems.Add($"{key} could not be read ({e.Message.Trim()}), so it is not in the export");
            }
        }
        progress?.Invoke("Done", 100);
        return model;
    }

    private static string Version(AssemblyDocument doc)
    {
        try
        {
            return ((Application)doc.Parent).SoftwareVersion.DisplayVersion;
        }
        catch (Exception e) when (e is COMException or InvalidCastException)
        {
            return "";
        }
    }

    private static string DisplayName(string occurrenceName) => Instance.Replace(occurrenceName, "");

    private static void Walk(System.Collections.IEnumerable occurrences, string prefix, List<string> group,
        List<(ComponentOccurrence, string, List<string>)> leaves, ExportModel model)
    {
        foreach (ComponentOccurrence occ in occurrences)
        {
            string key = prefix + occ.Name;
            bool assembly;
            try
            {
                assembly = occ.DefinitionDocumentType == DocumentTypeEnum.kAssemblyDocumentObject;
            }
            catch (COMException e)
            {
                model.Problems.Add($"{key} could not be read ({e.Message.Trim()}), so it is not in the export");
                continue;
            }
            if (!assembly)
            {
                leaves.Add((occ, key, group));
                continue;
            }
            model.Groups.Add(new ExportGroup
            {
                Key = key, Name = DisplayName(occ.Name), Flexible = occ.Flexible, Grounded = occ.Grounded,
            });
            if (occ.Suppressed)
            {
                model.Problems.Add($"{key} is suppressed, so its parts are not in the export");
                continue;
            }
            if (Missing(occ))
            {
                model.Problems.Add($"{key}: its file {occ.ReferencedDocumentDescriptor.FullDocumentName} is "
                                   + "missing, so its parts are not in the export");
                continue;
            }
            Walk(occ.SubOccurrences, key + "/", new List<string>(group) { key }, leaves, model);
        }
    }

    private static bool Missing(ComponentOccurrence occ)
    {
        try
        {
            return occ.ReferencedDocumentDescriptor.ReferenceMissing;
        }
        catch (COMException)
        {
            return false;   // no descriptor (a virtual component): nothing to be missing
        }
    }

    private static ExportPiece? Piece(ComponentOccurrence occ, string key, List<string> group,
        Dictionary<string, string?> meshes, ExportModel model)
    {
        var piece = new ExportPiece
        {
            Key = key, Name = DisplayName(occ.Name), Group = group, Transform = Transform(occ.Transformation),
            Grounded = occ.Grounded, Suppressed = occ.Suppressed,
        };
        if (occ.Suppressed)
        {
            try { piece.PartFile = occ.ReferencedDocumentDescriptor.FullDocumentName; }
            catch (COMException) { }
            return piece;   // Inventor has nothing loaded for it: no mass, no mesh
        }
        if (Missing(occ))
        {
            model.Problems.Add($"{key}: its file {occ.ReferencedDocumentDescriptor.FullDocumentName} is missing, "
                               + "so it is not in the export");
            return null;
        }

        if (occ.Definition is not PartComponentDefinition pcd)
        {
            model.Problems.Add($"{key} is not a part with geometry (a virtual component?), so it has no mesh");
            ReadMass(occ, piece, key, model, quiet: false);
            return piece;
        }
        var part = (PartDocument)pcd.Document;
        piece.PartFile = part.FullFileName;
        piece.ContentCenter = pcd.IsContentMember;
        (piece.Material, piece.Density) = Material(part, pcd);

        string docKey = part.FullDocumentName;   // differs per model state
        if (!meshes.TryGetValue(docKey, out string? meshName))
        {
            meshName = null;
            var mesh = BodyMesh(pcd);
            if (mesh != null)
            {
                meshName = UniqueName(System.IO.Path.GetFileNameWithoutExtension(part.FullFileName), model);
                model.Meshes[meshName] = mesh;
            }
            meshes[docKey] = meshName;
        }
        piece.Mesh = meshName;
        if (meshName == null)
            model.Problems.Add($"{key} ({System.IO.Path.GetFileName(part.FullFileName)}) has no solid body, so it "
                               + "has no mesh");
        try { piece.MassOverridden = pcd.MassProperties.MassOverridden; }
        catch (COMException) { }
        // a part with no body has no mass properties (Inventor says E_FAIL): mass 0, already in problems
        ReadMass(occ, piece, key, model, quiet: meshName == null);
        return piece;
    }

    /// <summary>Mass, center of mass and inertia from the occurrence's MassProperties (assembly space).</summary>
    private static void ReadMass(ComponentOccurrence occ, ExportPiece piece, string key, ExportModel model, bool quiet)
    {
        try
        {
            MassProperties mp = occ.MassProperties;
            double mass = mp.Mass;
            Point com = mp.CenterOfMass;
            // Inventor gives the tensor's entries (products already negated) about the center of mass, assembly axes
            mp.XYZMomentsOfInertia(out double ixx, out double iyy, out double izz, out double ixy, out double iyz,
                out double ixz);
            piece.Mass = Finite(mass);
            piece.Com = new[] { Finite(com.X * Cm), Finite(com.Y * Cm), Finite(com.Z * Cm) };
            piece.Inertia = new[] { ixx, iyy, izz, ixy, ixz, iyz }.Select(v => Finite(v * Cm2)).ToArray();
        }
        catch (COMException e)
        {
            if (!quiet)
                model.Problems.Add($"{key}: Inventor could not work out its mass ({e.Message.Trim()}), so it is 0");
        }
    }

    private static (string?, double?) Material(PartDocument part, PartComponentDefinition pcd)
    {
        string? name = null;
        double? density = null;
        try { name = part.ActiveMaterial.DisplayName; }
        catch (COMException) { }
        try
        {
            double d = pcd.Material.Density * 1000.0;   // g/cm^3 -> kg/m^3
            if (double.IsFinite(d) && d > 0)
                density = d;
        }
        catch (COMException) { }
        return (name, density);
    }

    private static Mesh? BodyMesh(PartComponentDefinition pcd)
    {
        var mesh = new Mesh();
        foreach (SurfaceBody body in pcd.SurfaceBodies)
        {
            if (!body.IsSolid)
                continue;
            // SurfaceBody is called through IDispatch: the arrays must go in as typed (empty) arrays, not null, or
            // Inventor answers DISP_E_TYPEMISMATCH
            int vertexCount = 0, facetCount = 0;
            double[] coords = Array.Empty<double>(), normals = Array.Empty<double>();
            int[] indices = Array.Empty<int>();
            body.CalculateFacets(FacetToleranceCm, out vertexCount, out facetCount, out coords, out normals,
                out indices);
            mesh.AddFacets(coords, indices);
        }
        return mesh.TriangleCount > 0 ? mesh : null;
    }

    private static string UniqueName(string stem, ExportModel model)
    {
        foreach (char c in System.IO.Path.GetInvalidFileNameChars())
            stem = stem.Replace(c, '_');
        string name = stem + ".stl";
        for (int n = 2; model.Meshes.ContainsKey(name); n++)
            name = $"{stem}-{n}.stl";
        return name;
    }

    private static double[] Transform(Matrix m)
    {
        var t = new double[16];
        for (int r = 0; r < 4; r++)
            for (int c = 0; c < 4; c++)
                t[4 * r + c] = Finite(m.get_Cell(r + 1, c + 1) * (c == 3 && r < 3 ? Cm : 1.0));
        return t;
    }

    private static double Finite(double v) => double.IsFinite(v) ? v : 0.0;
}
