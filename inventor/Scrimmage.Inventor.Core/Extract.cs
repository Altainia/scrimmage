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
                Identity = Scrimmage.Inventor.Common.AssemblyIdentity.Of(doc.FullFileName,
                    Scrimmage.Inventor.Common.TeamFolders.Cad()),
            },
        };
        progress?.Invoke("Reading the assembly", 0);
        var leaves = new List<(ComponentOccurrence occ, string key, List<string> group)>();
        var levels = new List<Level> { new(doc.ComponentDefinition, "", null) };
        var placed = new Dictionary<string, ComponentOccurrence>();     // key -> occurrence in the top assembly
        Walk(doc.ComponentDefinition.Occurrences, "", new List<string>(), leaves, levels, placed, model);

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
        progress?.Invoke("Reading constraints and joints", 100);
        var ends = new HashSet<string>(model.Pieces.Select(p => p.Key).Concat(model.Groups.Select(g => g.Key)));
        var app = Application(doc);
        foreach (var level in levels)
        {
            Constraints(level, ends, placed, model);
            Joints(level, ends, placed, app, model);
        }
        progress?.Invoke("Reading degrees of freedom", 100);
        var pieces = new HashSet<string>(model.Pieces.Where(p => !p.Suppressed).Select(p => p.Key));
        foreach (var (occ, key, _) in leaves)
            if (pieces.Contains(key))
                Dof(occ, key, model);
        progress?.Invoke("Done", 100);
        return model;
    }

    /// <summary>An assembly whose constraints and joints are read: the top one, or a subassembly occurrence
    /// (<paramref name="Key"/>, placed in the top assembly by <paramref name="ToTop"/>, 4x4 row-major).</summary>
    private sealed record Level(AssemblyComponentDefinition Definition, string Key, double[]? ToTop);

    /// <summary>A constraint or joint end: its key, and the matrix taking the level's space to the top
    /// assembly's for geometry on it (null: none needed).</summary>
    private sealed record EndRef(string Key, double[]? ToTop);

    private static Application? Application(AssemblyDocument doc)
    {
        try
        {
            return (Application)doc.Parent;
        }
        catch (Exception e) when (e is COMException or InvalidCastException)
        {
            return null;
        }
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
        List<(ComponentOccurrence, string, List<string>)> leaves, List<Level> levels,
        Dictionary<string, ComponentOccurrence> placed, ExportModel model)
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
            placed[key] = occ;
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
            if (occ.Definition is AssemblyComponentDefinition sub)
                levels.Add(new Level(sub, key, Geometry.Of(occ.Transformation)));
            Walk(occ.SubOccurrences, key + "/", new List<string>(group) { key }, leaves, levels, placed, model);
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

    // ---- constraints, joints and degrees of freedom ---------------------------------------------------------------

    /// <summary>The end of a constraint or joint on the top assembly's own origin or work features (the loader's
    /// GROUND).</summary>
    public const string Ground = "@ground";

    private static readonly Dictionary<ObjectTypeEnum, string> ConstraintTypes = new()
    {
        [ObjectTypeEnum.kMateConstraintObject] = "mate",
        [ObjectTypeEnum.kFlushConstraintObject] = "flush",
        [ObjectTypeEnum.kAngleConstraintObject] = "angle",
        [ObjectTypeEnum.kTangentConstraintObject] = "tangent",
        [ObjectTypeEnum.kInsertConstraintObject] = "insert",
        [ObjectTypeEnum.kRotateRotateConstraintObject] = "rotate_rotate",
        [ObjectTypeEnum.kRotateTranslateConstraintObject] = "rotate_translate",
    };

    private static readonly Dictionary<AssemblyJointTypeEnum, string> JointTypes = new()
    {
        [AssemblyJointTypeEnum.kRigidJointType] = "rigid",
        [AssemblyJointTypeEnum.kRotationalJointType] = "rotational",
        [AssemblyJointTypeEnum.kSlideJointType] = "slider",
        [AssemblyJointTypeEnum.kCylindricalJointType] = "cylindrical",
        [AssemblyJointTypeEnum.kPlanarJointType] = "planar",
        [AssemblyJointTypeEnum.kBallJointType] = "ball",
    };

    /// <summary>The level's constraints. A constraint inside a subassembly is named "subassembly key/name"; its
    /// ends are keys of pieces inside it, or the subassembly's own key for its own origin and work features.</summary>
    private static void Constraints(Level level, HashSet<string> ends, Dictionary<string, ComponentOccurrence> placed,
        ExportModel model)
    {
        AssemblyConstraints all;
        try { all = level.Definition.Constraints; }
        catch (COMException e)
        {
            model.Problems.Add($"{Where(level)}: its constraints could not be read ({e.Message.Trim()})");
            return;
        }
        foreach (AssemblyConstraint con in all)
        {
            string name = Named(level, Safe(() => con.Name) ?? "?");
            try
            {
                var c = Constraint(con, name);
                var a = EndOf(Safe(() => con.EntityOne), Safe(() => con.OccurrenceOne), level, placed);
                var b = EndOf(Safe(() => con.EntityTwo), Safe(() => con.OccurrenceTwo), level, placed);
                if (!Ends(name, a.Key, b.Key, ends, model))
                    continue;
                (c.A, c.B) = (a.Key, b.Key);
                if (c.Type != "other")    // custom, symmetry, transitional, ...: its name and ends, no geometry
                {
                    c.GeomA = End(() => con.GeometryOne, () => con.EntityOne, a);
                    c.GeomB = End(() => con.GeometryTwo, () => con.EntityTwo, b);
                }
                model.Constraints.Add(c);
            }
            catch (Exception e) when (e is COMException or InvalidCastException)
            {
                model.Problems.Add($"Constraint {name} could not be read ({e.Message.Trim()}), so it is not in the export");
            }
        }
    }

    private static ExportConstraint Constraint(AssemblyConstraint con, string name)
    {
        var c = new ExportConstraint
        {
            Name = name, Suppressed = con.Suppressed, Sick = Sick(() => con.HealthStatus),
            Type = ConstraintTypes.TryGetValue(con.Type, out string? t) ? t : "other",
        };
        switch (c.Type)
        {
            case "mate":
                var mate = (MateConstraint)con;
                c.Offset = Length(mate.Offset);
                c.Solution = mate.SolutionType switch
                {
                    MateConstraintSolutionTypeEnum.kOpposedSolutionType => "opposed",
                    MateConstraintSolutionTypeEnum.kAlignedSolutionType => "aligned",
                    _ => "mate",
                };
                break;
            case "flush":
                c.Offset = Length(((FlushConstraint)con).Offset);
                c.Solution = "flush";
                break;
            case "insert":
                var insert = (InsertConstraint)con;
                c.Offset = Length(insert.Distance);
                c.Solution = insert.AxesOpposed ? "opposed" : "aligned";
                break;
            case "angle":
                c.Angle = Value(((AngleConstraint)con).Angle);
                break;
            case "tangent":
                c.Offset = Length(((TangentConstraint)con).Offset);
                break;
            case "rotate_rotate":
                var rr = (RotateRotateConstraint)con;
                c.Ratio = Value(rr.Ratio);
                c.Reverse = !rr.ForwardDirection;
                break;
            case "rotate_translate":
                var rt = (RotateTranslateConstraint)con;
                c.Distance = Length(rt.Distance);
                c.Reverse = !rt.ForwardDirection;
                break;
        }
        return c;
    }

    /// <summary>The geometry of a constraint end (the level's space), moved into the top assembly's.</summary>
    private static Dictionary<string, object> End(Func<object> geometry, Func<object> entity, EndRef end)
    {
        var shape = Geometry.End(Safe(geometry), () => Safe(entity));
        return shape?.Moved(end.ToTop).ToDict() ?? Geometry.Unknown();
    }

    /// <summary>The piece or subassembly a constraint or joint end is on: the occurrence holding the entity (a
    /// proxy's ContainingOccurrence), else <paramref name="occurrence"/>, else the level itself (its own origin and
    /// work features): <see cref="Ground"/> for the top assembly's.
    /// Inside a subassembly, geometry on a piece is moved to where that piece is in the top assembly (its
    /// occurrence there, through the top's proxy), not by the subassembly's placement alone: in a flexible
    /// subassembly the pieces sit differently than in the subassembly's own file.</summary>
    private static EndRef EndOf(object? entity, ComponentOccurrence? occurrence, Level level,
        Dictionary<string, ComponentOccurrence> placed)
    {
        var occ = Containing(entity) ?? occurrence;
        if (occ == null)
            return new EndRef(level.Key == "" ? Ground : level.Key, level.ToTop);
        var names = new List<string>();
        foreach (ComponentOccurrence o in occ.OccurrencePath)
            names.Add(o.Name);
        string path = string.Join("/", names);
        if (level.Key == "")
            return new EndRef(path, null);
        string key = $"{level.Key}/{path}";
        double[]? toTop = level.ToTop;
        if (placed.TryGetValue(key, out var top))
        {
            try
            {
                // level space -> the piece's own -> top assembly
                toTop = Geometry.Mul(Geometry.Of(top.Transformation), Geometry.Inverse(Geometry.Of(occ.Transformation)));
            }
            catch (Exception e) when (e is COMException or InvalidCastException)
            {
            }
        }
        return new EndRef(key, toTop);
    }

    private static ComponentOccurrence? Containing(object? entity)
    {
        try
        {
            return entity switch
            {
                FaceProxy p => p.ContainingOccurrence,
                EdgeProxy p => p.ContainingOccurrence,
                VertexProxy p => p.ContainingOccurrence,
                WorkPlaneProxy p => p.ContainingOccurrence,
                WorkAxisProxy p => p.ContainingOccurrence,
                WorkPointProxy p => p.ContainingOccurrence,
                _ => null,
            };
        }
        catch (Exception e) when (e is COMException or InvalidCastException)
        {
            return null;
        }
    }

    /// <summary>Whether both ends are pieces or subassemblies in the export; says why not in problems.</summary>
    private static bool Ends(string name, string a, string b, HashSet<string> ends, ExportModel model)
    {
        foreach (string end in new[] { a, b })
            if (end != Ground && !ends.Contains(end))
            {
                model.Problems.Add($"{name} is on {end}, which is not in the export, so it is not either");
                return false;
            }
        return true;
    }

    /// <summary>The level's Inventor Joints. Where the joint's axis is comes from Inventor's own rigid body
    /// analysis (a slider slides along a direction of the joint, not its origin's normal); failing that, from the
    /// joint's origin geometry.</summary>
    private static void Joints(Level level, HashSet<string> ends, Dictionary<string, ComponentOccurrence> placed,
        Application? app, ExportModel model)
    {
        AssemblyJoints joints;
        try
        {
            joints = level.Definition.Joints;
            if (joints.Count == 0)
                return;
        }
        catch (COMException)
        {
            return;   // no joints to read (an older document)
        }
        var solved = SolvedJoints(level.Definition, app);
        foreach (AssemblyJoint joint in joints)
        {
            string name = Named(level, Safe(() => joint.Name) ?? "?");
            try
            {
                var d = joint.Definition;
                if (!JointTypes.TryGetValue(d.JointType, out string? type))
                {
                    model.Problems.Add($"Joint {name} is of a kind the export does not know, so it is not in it");
                    continue;
                }
                var a = EndOf(null, Safe(() => joint.OccurrenceOne), level, placed);
                var b = EndOf(null, Safe(() => joint.OccurrenceTwo), level, placed);
                if (!Ends(name, a.Key, b.Key, ends, model))
                    continue;
                // the analysis' line or circle is fixed to both ends; it is moved with the second (the one the
                // first moves on); the fallback's origin is on the first
                Geometry.Shape? at = solved.TryGetValue(joint.Name, out var s) ? s.Moved(b.ToTop) : null;
                if (at == null)
                {
                    at = JointOrigin(d, joint)?.Moved(a.ToTop);
                    if (at != null && type is "slider" or "cylindrical" or "planar")
                        model.Problems.Add($"Joint {name}: Inventor did not say which way it moves, so its {type} "
                                           + "axis is a guess (the normal at its origin); check it in the Part tab");
                }
                if (at == null)
                {
                    model.Problems.Add($"Joint {name}: where it is could not be read, so it is not in the export");
                    continue;
                }
                model.Joints.Add(new ExportJoint
                {
                    Name = name, Type = type, A = a.Key, B = b.Key, Suppressed = joint.Suppressed,
                    Origin = at.Point.Select(v => Geometry.Clean(v * Cm)).ToArray(),
                    Axis = (at.Dir ?? new double[] { 0, 0, 1 }).Select(Geometry.Clean).ToArray(),
                    Limits = Limits(d, type),
                    Position = Position(d, type),
                    Locked = Flag(() => joint.Locked),
                    Sick = Sick(() => joint.HealthStatus),
                });
            }
            catch (Exception e) when (e is COMException or InvalidCastException)
            {
                model.Problems.Add($"Joint {name} could not be read ({e.Message.Trim()}), so it is not in the export");
            }
        }
    }

    /// <summary>What is wrong with a constraint or joint Inventor marks sick, or null: up to date, suppressed, only
    /// waiting for an update, or its health unreadable.</summary>
    public static string? Sick(Func<HealthStatusEnum> health)
    {
        HealthStatusEnum h;
        try { h = health(); }
        catch (COMException) { return null; }
        return h switch
        {
            HealthStatusEnum.kDriverLostHealth => "lost",
            HealthStatusEnum.kInErrorHealth => "error",
            HealthStatusEnum.kInconsistentHealth => "inconsistent",
            HealthStatusEnum.kCannotComputeHealth => "cannot compute",
            HealthStatusEnum.kRedundantHealth => "redundant",
            HealthStatusEnum.kInvalidLimitsHealth => "invalid limits",
            HealthStatusEnum.kDeletedHealth => "deleted",
            _ => null,
        };
    }

    /// <summary>Set to 1, the rigid body analysis is skipped (tests use it to check the fallback).</summary>
    public const string NoAnalysis = "SCRIMMAGE_INVENTOR_NO_JOINT_ANALYSIS";

    /// <summary>Joint name -> its line, circle or plane as Inventor's rigid body analysis solves it (the level's
    /// space), for the analysis' joints that come from exactly one Inventor Joint.</summary>
    private static Dictionary<string, Geometry.Shape> SolvedJoints(AssemblyComponentDefinition def, Application? app)
    {
        var map = new Dictionary<string, Geometry.Shape>();
        if (app == null || System.Environment.GetEnvironmentVariable(NoAnalysis) == "1")
            return map;
        try
        {
            var results = def.RigidBodyAnalysis(app.TransientObjects.CreateNameValueMap(), Type.Missing, Type.Missing);
            foreach (RigidBodyJoint rj in results.RigidBodyJoints)
            {
                var joints = rj.Joints;
                if (joints == null || joints.Count != 1 || (rj.Constraints?.Count ?? 0) != 0)
                    continue;
                rj.GetJointData(out object g1, out object g2, out NameValueMap _);
                var shape = Geometry.Of(g1) ?? Geometry.Of(g2);
                if (shape != null)
                    map.TryAdd(joints[1].Name, shape);
            }
        }
        catch (Exception e) when (e is COMException or InvalidCastException)
        {
            // no analysis: each joint's own origin is read instead
        }
        return map;
    }

    /// <summary>The joint's first origin (the level's space): its geometry's axis or normal (the origin's Z), at the
    /// origin point. Right for a rotational joint's axis; a slider's direction is not its origin's Z.</summary>
    private static Geometry.Shape? JointOrigin(AssemblyJointDefinition d, AssemblyJoint joint)
    {
        var intent = Safe(() => d.OriginOne);
        if (intent == null)
            return null;
        var shape = Geometry.OfEntity(Safe(() => intent.Geometry));
        var point = Safe(() => intent.Point);
        var occ = Safe(() => joint.OccurrenceOne);
        if (shape == null || point == null)
            return shape;
        // the intent's point is in its occurrence's own coordinates (probed: the arm's bore edge, placed 1 cm up,
        // gives z 0), unlike the proxy geometry, which is in the level's
        var p = Geometry.P(point);
        return shape with { Point = occ == null ? p : Geometry.Apply(occ.Transformation, p, 1) };
    }

    private static double[]? Limits(AssemblyJointDefinition d, string type)
    {
        try
        {
            if (type == "rotational" && d.HasAngularPositionLimits)
                return new[] { Value(d.AngularPositionStartLimit), Value(d.AngularPositionEndLimit) };
            if (type is "slider" or "cylindrical" && d.HasLinearPositionStartLimit && d.HasLinearPositionEndLimit)
                return new[] { Length(d.LinearPositionStartLimit), Length(d.LinearPositionEndLimit) };
        }
        catch (Exception e) when (e is COMException or InvalidCastException)
        {
        }
        return null;
    }

    /// <summary>Where the joint is now, measured from its zero as its limits are: rad (rotational) or m (slider,
    /// cylindrical); null for the other kinds or when it can't be read.</summary>
    private static double? Position(AssemblyJointDefinition d, string type)
    {
        try
        {
            if (type == "rotational")
                return Value(d.AngularPosition);
            if (type is "slider" or "cylindrical")
                return Length(d.LinearPosition);
        }
        catch (Exception e) when (e is COMException or InvalidCastException)
        {
        }
        return null;
    }

    /// <summary>A yes/no property that may fail to read (then no).</summary>
    private static bool Flag(Func<bool> get)
    {
        try
        {
            return get();
        }
        catch (Exception e) when (e is COMException or InvalidCastException)
        {
            return false;
        }
    }

    /// <summary>Inventor's own count of the occurrence's remaining freedoms.</summary>
    private static void Dof(ComponentOccurrence occ, string key, ExportModel model)
    {
        try
        {
            occ.GetDegreesOfFreedom(out int _, out ObjectsEnumerator translations, out int _,
                out ObjectsEnumerator rotations, out Point center);
            var dof = new ExportDof
            {
                Key = key,
                Center = center == null ? new double[3] : Geometry.P(center).Select(v => Geometry.Clean(v * Cm)).ToArray(),
            };
            foreach (var (vectors, into) in new[] { (translations, dof.Translations), (rotations, dof.Rotations) })
                if (vectors != null)
                    foreach (Vector v in vectors)
                        into.Add(Geometry.Unit(Geometry.V(v)).Select(Geometry.Clean).ToArray());
            model.Dof.Add(dof);
        }
        catch (Exception e) when (e is COMException or InvalidCastException)
        {
            model.Problems.Add($"{key}: Inventor could not say how it can move ({e.Message.Trim()})");
        }
    }

    private static string Where(Level level) => level.Key == "" ? "The assembly" : level.Key;

    private static string Named(Level level, string name) => level.Key == "" ? name : $"{level.Key}/{name}";

    private static double Value(object parameter) => Finite(Convert.ToDouble(((Parameter)parameter).Value));

    private static double Length(object parameter) => Geometry.Clean(Value(parameter) * Cm);

    private static T? Safe<T>(Func<T> get) where T : class
    {
        try
        {
            return get();
        }
        catch (Exception e) when (e is COMException or InvalidCastException)
        {
            return null;
        }
    }
}
