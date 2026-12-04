using System.Text;

namespace Scrimmage.Inventor.Core;

/// <summary>A triangle mesh in meters, built from Inventor's facets (cm, 1-based indices), written as binary STL.</summary>
public sealed class Mesh
{
    private readonly List<double> _xyz = new();     // meters
    private readonly List<int> _tri = new();        // 0-based

    public int VertexCount => _xyz.Count / 3;
    public int TriangleCount => _tri.Count / 3;

    /// <summary>Adds one body's facets as SurfaceBody.CalculateFacets returns them: coordinates in cm, x y z per
    /// vertex; indices 1-based, three per facet.</summary>
    public void AddFacets(double[] coordinatesCm, int[] indices)
    {
        if (coordinatesCm.Length % 3 != 0 || indices.Length % 3 != 0)
            throw new ArgumentException("facet arrays must hold whole points and triangles");
        int offset = VertexCount, n = coordinatesCm.Length / 3;
        foreach (double c in coordinatesCm)
            _xyz.Add(c * 0.01);
        foreach (int i in indices)
        {
            if (i < 1 || i > n)
                throw new ArgumentException($"facet index {i} is outside 1..{n}");
            _tri.Add(offset + i - 1);
        }
    }

    public void WriteStl(Stream stream, string header = "Scrimmage Inventor export")
    {
        using var w = new BinaryWriter(stream, Encoding.ASCII, leaveOpen: true);
        var head = new byte[80];
        Encoding.ASCII.GetBytes(header, 0, Math.Min(header.Length, 80), head, 0);
        w.Write(head);
        w.Write((uint)TriangleCount);
        for (int t = 0; t < _tri.Count; t += 3)
        {
            int a = _tri[t] * 3, b = _tri[t + 1] * 3, c = _tri[t + 2] * 3;
            double ux = _xyz[b] - _xyz[a], uy = _xyz[b + 1] - _xyz[a + 1], uz = _xyz[b + 2] - _xyz[a + 2];
            double vx = _xyz[c] - _xyz[a], vy = _xyz[c + 1] - _xyz[a + 1], vz = _xyz[c + 2] - _xyz[a + 2];
            double nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
            double len = Math.Sqrt(nx * nx + ny * ny + nz * nz);
            if (len > 0) { nx /= len; ny /= len; nz /= len; }
            w.Write((float)nx); w.Write((float)ny); w.Write((float)nz);
            foreach (int v in new[] { a, b, c })
            {
                w.Write((float)_xyz[v]); w.Write((float)_xyz[v + 1]); w.Write((float)_xyz[v + 2]);
            }
            w.Write((ushort)0);
        }
    }
}
