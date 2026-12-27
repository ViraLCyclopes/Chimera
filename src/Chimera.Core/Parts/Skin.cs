using System.Numerics;
using Chimera.Core.Models;

namespace Chimera.Core.Parts;

/// <summary>Where skin was cut: a closed ring of points, and the vertices on each. UV seams put several vertices on a point.</summary>
sealed record CutEdge(BodyPart Part, int Side, Vector3[] Points, int[][] Vertices);

/// <summary>A copy of a piece of a model, to cut, join and move.</summary>
sealed class Skin
{
    public required Vector3[] Positions { get; set; }
    public required Vector3[] Normals { get; set; }
    public required Vector2[] Uvs { get; set; }
    /// <summary>Only feathers have them, and those are never cut, only taken along.</summary>
    public Vector2[]? Cards { get; init; }
    public required int[] Triangles { get; set; }
    public required ushort[] Joints { get; set; }
    public required float[] Weights { get; set; }
    public required float[] Seam { get; set; }
    public List<CutEdge> Edges { get; } = [];

    public int Count => Positions.Length;

    public static Skin Of(Piece piece, int jointCount)
    {
        var count = piece.Positions.Length;
        if (count == 0 || piece.Normals.Length != count || piece.Uvs.Length != count || piece.Cards is { } cards && cards.Length != count || piece.Joints.Length != count * 4 || piece.Weights.Length != count * 4
            || piece.Triangles.Any(v => v < 0 || v >= count) || !piece.Positions.All(p => float.IsFinite(p.X) && float.IsFinite(p.Y) && float.IsFinite(p.Z)))
            throw new CannotJoinException("The skin is damaged.");
        var tidy = piece.WithTidyWeights(jointCount);
        return new()
        {
            Positions = [.. piece.Positions], Normals = [.. piece.Normals], Uvs = [.. piece.Uvs], Cards = piece.Cards, Triangles = [.. piece.Triangles],
            Joints = tidy.Joints, Weights = tidy.Weights, Seam = new float[count],
        };
    }

    /// <summary>Several pieces as one, their vertices one after the other.</summary>
    public static Skin Merge(IReadOnlyList<Skin> skins)
    {
        var triangles = new List<int>();
        var start = 0;
        foreach (var skin in skins)
        {
            foreach (var v in skin.Triangles) triangles.Add(v + start);
            start += skin.Count;
        }
        return new()
        {
            Positions = [.. skins.SelectMany(s => s.Positions)], Normals = [.. skins.SelectMany(s => s.Normals)], Uvs = [.. skins.SelectMany(s => s.Uvs)],
            Joints = [.. skins.SelectMany(s => s.Joints)], Weights = [.. skins.SelectMany(s => s.Weights)], Seam = [.. skins.SelectMany(s => s.Seam)],
            Cards = skins.All(s => s.Cards is not null) ? [.. skins.SelectMany(s => s.Cards!)] : null, Triangles = [.. triangles],
        };
    }

    public CutEdge Edge(BodyPart part, int side) =>
        Edges.Find(e => e.Part == part && e.Side == side) ?? throw new CannotJoinException("The cuts lie across each other.");

    /// <summary>How much of a vertex follows one of these joints, 0 to 1.</summary>
    public float ShareOf(int vertex, JointSet joints)
    {
        var share = 0f;
        for (var k = vertex * 4; k < vertex * 4 + 4; k++)
            if (joints.Contains(Joints[k])) share += Weights[k];
        return share;
    }

    /// <summary>Fills the hole behind a cut.</summary>
    public void Close(CutEdge edge)
    {
        int[] ring = [.. edge.Vertices.Where(v => v.Length > 0).Select(v => v[0])];
        var builder = new SkinBuilder(this);
        var middle = builder.AddMiddle(ring);
        builder.WriteTo(this, [.. Triangles, .. ring.SelectMany((v, i) => new[] { v, ring[(i + 1) % ring.Length], middle })]);
        Edges.Remove(edge);
    }
}
