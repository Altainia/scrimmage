using System.Runtime.InteropServices;
using Inventor;

namespace Scrimmage.Inventor.Core;

/// <summary>Inventor geometry (cm) as the export's geometry dicts (m): <c>{"kind": "plane", "point", "normal"}</c>,
/// <c>line {point, direction}</c>, <c>cylinder {point, direction, radius}</c>, <c>circle {point, normal, radius}</c>,
/// <c>point {point}</c>, <c>cone {point, direction, radius, half_angle}</c>, <c>sphere {point, radius}</c>, else
/// <c>{"kind": "unknown"}</c>. Directions are unit vectors.</summary>
public static class Geometry
{
    private const double Cm = 0.01;

    /// <summary>A shape in Inventor's cm, before it is moved into the top assembly's space.</summary>
    public sealed record Shape(string Kind, double[] Point, double[]? Dir = null, double? Radius = null,
        double? HalfAngle = null)
    {
        public bool Directed => Kind is "plane" or "line" or "cylinder" or "circle" or "cone";

        /// <summary>This shape moved by <paramref name="m"/> (4x4 row-major; a rigid placement, possibly mirrored).</summary>
        public Shape Moved(double[]? m) =>
            m == null ? this : this with { Point = Apply(m, Point, 1), Dir = Dir == null ? null : Unit(Apply(m, Dir, 0)) };

        public Dictionary<string, object> ToDict()
        {
            var d = new Dictionary<string, object> { ["kind"] = Kind, ["point"] = Point.Select(v => Clean(v * Cm)).ToArray() };
            if (Dir != null)
                d[Kind is "plane" or "circle" ? "normal" : "direction"] = Dir.Select(Clean).ToArray();
            if (Radius != null)
                d["radius"] = Clean(Radius.Value * Cm);
            if (HalfAngle != null)
                d["half_angle"] = Clean(HalfAngle.Value);
            return d;
        }
    }

    public static Dictionary<string, object> Unknown() => new() { ["kind"] = "unknown" };

    /// <summary>A transient geometry object (as <c>AssemblyConstraint.GeometryOne</c>, <c>Face.Geometry</c> or
    /// <c>Edge.Geometry</c> give it) as a shape; null for anything else.</summary>
    public static Shape? Of(object? g)
    {
        try
        {
            switch (g)
            {
                case Plane p:
                    return new Shape("plane", P(p.RootPoint), Unit(V(p.Normal)));
                case Line l:
                    return new Shape("line", P(l.RootPoint), Unit(V(l.Direction)));
                case LineSegment s:
                    return new Shape("line", P(s.StartPoint), Unit(Sub(P(s.EndPoint), P(s.StartPoint))));
                case Circle c:
                    return new Shape("circle", P(c.Center), Unit(V(c.Normal)), c.Radius);
                case Arc3d a:
                    return new Shape("circle", P(a.Center), Unit(V(a.Normal)), a.Radius);
                case Cylinder c:
                    return new Shape("cylinder", P(c.BasePoint), Unit(V(c.AxisVector)), c.Radius);
                case Cone c:
                    return new Shape("cone", P(c.BasePoint), Unit(V(c.AxisVector)), c.Radius, c.HalfAngle);
                case Sphere s:
                    return new Shape("sphere", P(s.CenterPoint), null, s.Radius);
                case Point p:
                    return new Shape("point", P(p));
            }
        }
        catch (Exception e) when (e is COMException or InvalidCastException)
        {
        }
        return null;
    }

    /// <summary>The geometry of a constrained entity (a face, edge, vertex or work feature, or a proxy of one, whose
    /// geometry is then in the assembly's space). A planar face's normal is the surface's, which need not point
    /// out of the part.</summary>
    public static Shape? OfEntity(object? entity)
    {
        try
        {
            return entity switch
            {
                Face f => Of(f.Geometry),
                Edge e => Of(e.Geometry),
                Vertex v => Of(v.Point),
                WorkPlane w => Of(w.Plane),
                WorkAxis w => Of(w.Line),
                WorkPoint w => Of(w.Point),
                _ => null,
            };
        }
        catch (Exception e) when (e is COMException or InvalidCastException)
        {
            return null;
        }
    }

    /// <summary>A constraint end: <paramref name="geometry"/> (the constraint's GeometryOne / GeometryTwo, which
    /// already faces the way the constraint uses it), or, where that is only a direction (Rotate-Rotate,
    /// Rotate-Translate), the entity's own geometry turned to that direction.</summary>
    public static Shape? End(object? geometry, Func<object?> entity)
    {
        var shape = Of(geometry);
        if (shape != null)
            return shape;
        double[]? dir = geometry switch
        {
            Vector v => Unit(V(v)),
            UnitVector u => Unit(V(u)),
            _ => null,
        };
        shape = OfEntity(entity());
        if (shape != null && dir != null && shape.Directed)
            shape = shape with { Dir = dir };
        return shape;
    }

    public static double[] P(Point p) => new[] { p.X, p.Y, p.Z };
    public static double[] V(Vector v) => new[] { v.X, v.Y, v.Z };
    public static double[] V(UnitVector v) => new[] { v.X, v.Y, v.Z };
    private static double[] Sub(double[] a, double[] b) => new[] { a[0] - b[0], a[1] - b[1], a[2] - b[2] };

    public static double[] Unit(double[] v)
    {
        double n = Math.Sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]);
        return n > 1e-12 && double.IsFinite(n) ? new[] { v[0] / n, v[1] / n, v[2] / n } : new double[] { 0, 0, 1 };
    }

    /// <summary><paramref name="m"/> applied to a point (w = 1) or a direction (w = 0).</summary>
    public static double[] Apply(Matrix m, double[] v, double w)
    {
        var r = new double[3];
        for (int i = 0; i < 3; i++)
            r[i] = m.get_Cell(i + 1, 1) * v[0] + m.get_Cell(i + 1, 2) * v[1] + m.get_Cell(i + 1, 3) * v[2]
                   + m.get_Cell(i + 1, 4) * w;
        return r;
    }

    /// <summary><paramref name="m"/> (4x4 row-major) applied to a point (w = 1) or a direction (w = 0).</summary>
    public static double[] Apply(double[] m, double[] v, double w)
    {
        var r = new double[3];
        for (int i = 0; i < 3; i++)
            r[i] = m[4 * i] * v[0] + m[4 * i + 1] * v[1] + m[4 * i + 2] * v[2] + m[4 * i + 3] * w;
        return r;
    }

    /// <summary>An Inventor matrix as 16 numbers, row-major.</summary>
    public static double[] Of(Matrix m)
    {
        var t = new double[16];
        for (int r = 0; r < 4; r++)
            for (int c = 0; c < 4; c++)
                t[4 * r + c] = m.get_Cell(r + 1, c + 1);
        return t;
    }

    /// <summary>a * b (4x4 row-major).</summary>
    public static double[] Mul(double[] a, double[] b)
    {
        var t = new double[16];
        for (int r = 0; r < 4; r++)
            for (int c = 0; c < 4; c++)
                for (int k = 0; k < 4; k++)
                    t[4 * r + c] += a[4 * r + k] * b[4 * k + c];
        return t;
    }

    /// <summary>The inverse of an affine 4x4 (row-major; last row 0 0 0 1); its 3x3 part may be any invertible one.</summary>
    public static double[] Inverse(double[] m)
    {
        double a = m[0], b = m[1], c = m[2], d = m[4], e = m[5], f = m[6], g = m[8], h = m[9], i = m[10];
        double det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g);
        if (Math.Abs(det) < 1e-12)
            throw new InvalidCastException("a placement that cannot be inverted");
        var r = new[]
        {
            (e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det,
            (f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det,
            (d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det,
        };
        var t = new double[16];
        for (int row = 0; row < 3; row++)
        {
            for (int col = 0; col < 3; col++)
                t[4 * row + col] = r[3 * row + col];
            t[4 * row + 3] = -(r[3 * row] * m[3] + r[3 * row + 1] * m[7] + r[3 * row + 2] * m[11]);
        }
        t[15] = 1;
        return t;
    }

    /// <summary>Finite, and without the -0 and 1e-17 noise Inventor's solver leaves.</summary>
    public static double Clean(double v)
    {
        if (!double.IsFinite(v))
            return 0.0;
        double r = Math.Round(v, 12);
        return r == 0 ? 0.0 : r;
    }
}
