using System.Numerics;

namespace Chimera.Core.Parts;

/// <summary>A triangle by its points (A, B, C) and by its vertices (Va, Vb, Vc).</summary>
readonly record struct WeldedTriangle(int A, int B, int C, int Va, int Vb, int Vc)
{
    public int Point(int corner) => corner switch { 0 => A, 1 => B, _ => C };

    /// <summary>The same triangle, starting at its second corner.</summary>
    public WeldedTriangle FromB => new(B, C, A, Vb, Vc, Va);

    /// <summary>The same triangle, starting at its third corner.</summary>
    public WeldedTriangle FromC => new(C, A, B, Vc, Va, Vb);
}

/// <summary>
/// A model's vertices as points. Along the seams of its UV map a model has several vertices in one place;
/// here they count as one, so that the surface hangs together.
/// </summary>
sealed class WeldedPoints
{
    const float StepsPerMetre = 100000;     // closer than a hundredth of a millimetre is the same place

    readonly int[] pointOf;

    public WeldedPoints(Vector3[] positions)
    {
        pointOf = new int[positions.Length];
        var known = new Dictionary<(int, int, int), int>(positions.Length);
        for (var v = 0; v < positions.Length; v++)
        {
            var key = (Step(positions[v].X), Step(positions[v].Y), Step(positions[v].Z));
            if (!known.TryGetValue(key, out pointOf[v]))
            {
                known[key] = pointOf[v] = Places.Count;
                Places.Add(positions[v]);
            }
        }

        static int Step(float x) => (int)MathF.Round(x * StepsPerMetre);
    }

    public List<Vector3> Places { get; } = [];

    public int Count => Places.Count;

    /// <summary>The point a vertex lies on.</summary>
    public int Of(int vertex) => pointOf[vertex];

    /// <summary>The triangles that still have three different corners.</summary>
    public List<WeldedTriangle> Triangles(int[] triangles)
    {
        var all = new List<WeldedTriangle>(triangles.Length / 3);
        for (var i = 0; i + 2 < triangles.Length; i += 3)
        {
            var (a, b, c) = (triangles[i], triangles[i + 1], triangles[i + 2]);
            var t = new WeldedTriangle(pointOf[a], pointOf[b], pointOf[c], a, b, c);
            if (t.A != t.B && t.B != t.C && t.C != t.A) all.Add(t);
        }
        return all;
    }

    /// <summary>A number for each point, the same for all that hang together.</summary>
    public int[] Islands(List<WeldedTriangle> triangles)
    {
        var groups = new Groups(Count);
        foreach (var t in triangles)
        {
            groups.Join(t.A, t.B);
            groups.Join(t.B, t.C);
        }
        return [.. Enumerable.Range(0, Count).Select(groups.Of)];
    }
}

/// <summary>Things that are joined in pairs, and which of them end up together.</summary>
sealed class Groups(int count)
{
    readonly int[] above = [.. Enumerable.Range(0, count)];

    /// <summary>The one member that stands for the whole group.</summary>
    public int Of(int member)
    {
        while (above[member] != member) member = above[member] = above[above[member]];
        return member;
    }

    public void Join(int a, int b) => above[Of(a)] = Of(b);
}
