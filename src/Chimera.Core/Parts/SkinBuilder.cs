using System.Numerics;

namespace Chimera.Core.Parts;

readonly record struct Influence(ushort Joint, float Weight);

/// <summary>A skin that new vertices are added to.</summary>
sealed class SkinBuilder(Skin skin)
{
    readonly List<Vector3> positions = [.. skin.Positions];
    readonly List<Vector3> normals = [.. skin.Normals];
    readonly List<Vector2> uvs = [.. skin.Uvs];
    readonly List<ushort> joints = [.. skin.Joints];
    readonly List<float> weights = [.. skin.Weights];
    readonly List<float> seam = [.. skin.Seam];

    /// <summary>A new vertex at this place, with everything else taken from the way from vertex a to vertex b. Returns its number.</summary>
    public int AddBetween(int a, int b, float t, Vector3 place) => Add(place, Vector3.Lerp(normals[a], normals[b], t), Vector2.Lerp(uvs[a], uvs[b], t),
        seam[a] + (seam[b] - seam[a]) * t, [.. Influences(a, 1 - t), .. Influences(b, t)]);

    /// <summary>A new vertex in the middle of a ring of others. Returns its number.</summary>
    public int AddMiddle(int[] ring)
    {
        var part = 1f / ring.Length;
        return Add(ring.Aggregate(Vector3.Zero, (sum, v) => sum + positions[v] * part), ring.Aggregate(Vector3.Zero, (sum, v) => sum + normals[v]),
            uvs[ring[0]], ring.Max(v => seam[v]), ring.SelectMany(v => Influences(v, part)));
    }

    /// <summary>
    /// The four joints with the most weight, together weighing one. The game allows no more than four.
    /// Always returns four; unused ones have no weight.
    /// </summary>
    public static Influence[] Strongest(IEnumerable<Influence> all)
    {
        var sums = new List<(ushort Joint, double Weight)>();
        foreach (var (joint, weight) in all)
        {
            var known = sums.FindIndex(s => s.Joint == joint);
            if (known < 0) sums.Add((joint, weight));
            else sums[known] = (joint, sums[known].Weight + weight);
        }
        var best = sums.Select(s => new Influence(s.Joint, (float)s.Weight)).Where(i => i.Weight > 0)
            .OrderByDescending(i => i.Weight).ThenBy(i => i.Joint).Take(4).ToList();
        var total = best.Sum(i => i.Weight);
        var four = new Influence[4];
        for (var k = 0; k < best.Count; k++) four[k] = best[k] with { Weight = best[k].Weight / total };
        if (best.Count == 0) four[0] = new(0, 1);
        return four;
    }

    /// <summary>Puts the result back into the skin, with these triangles.</summary>
    public void WriteTo(Skin target, List<int> triangles)
    {
        (target.Positions, target.Normals, target.Uvs) = ([.. positions], [.. normals], [.. uvs]);
        (target.Joints, target.Weights, target.Seam) = ([.. joints], [.. weights], [.. seam]);
        target.Triangles = [.. triangles];
    }

    /// <summary>These triangles as a skin of their own, with the edges along them: earlier cuts, and new ones.</summary>
    public Skin Take(List<int> triangles, IEnumerable<CutEdge> earlier, params CutEdge[] added)
    {
        if (triangles.Count == 0) throw new CannotJoinException("Nothing would be left of the skin.");
        var place = new int[positions.Count];
        Array.Fill(place, -1);
        var used = new List<int>();
        var renumbered = new int[triangles.Count];
        for (var i = 0; i < renumbered.Length; i++)
        {
            ref var to = ref place[triangles[i]];
            if (to < 0)
            {
                to = used.Count;
                used.Add(triangles[i]);
            }
            renumbered[i] = to;
        }
        var taken = new Skin
        {
            Positions = [.. used.Select(v => positions[v])], Normals = [.. used.Select(v => normals[v])], Uvs = [.. used.Select(v => uvs[v])],
            Joints = [.. used.SelectMany(v => joints.GetRange(v * 4, 4))], Weights = [.. used.SelectMany(v => weights.GetRange(v * 4, 4))],
            Cards = skin.Cards is { } cards ? [.. used.Select(v => cards[v])] : null, Seam = [.. used.Select(v => seam[v])], Triangles = renumbered,
        };
        foreach (var edge in earlier)
        {
            int[][] left = [.. edge.Vertices.Select(at => at.Where(v => place[v] >= 0).Select(v => place[v]).ToArray())];
            if (left.All(at => at.Length == 0)) continue;       // the edge went with the other side
            if (left.Where((at, i) => at.Length < edge.Vertices[i].Length).Any()) throw new CannotJoinException("Two cuts would cross.");
            taken.Edges.Add(edge with { Vertices = left });
        }
        taken.Edges.AddRange(added.Select(e => e with { Vertices = [.. e.Vertices.Select(at => at.Select(v => place[v]).ToArray())] }));
        return taken;
    }

    int Add(Vector3 place, Vector3 normal, Vector2 uv, float nearSeam, IEnumerable<Influence> influences)
    {
        positions.Add(place);
        normals.Add(normal.Length() > 1e-6f ? Vector3.Normalize(normal) : Vector3.UnitZ);
        uvs.Add(uv);
        seam.Add(nearSeam);
        foreach (var (joint, weight) in Strongest(influences))
        {
            joints.Add(joint);
            weights.Add(weight);
        }
        return positions.Count - 1;
    }

    IEnumerable<Influence> Influences(int vertex, float part)
    {
        for (var k = vertex * 4; k < vertex * 4 + 4; k++) yield return new(joints[k], weights[k] * part);
    }
}
