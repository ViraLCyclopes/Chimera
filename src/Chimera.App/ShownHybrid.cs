using Chimera.Core.Hybrids;
using Chimera.Core.Models;
using HelixToolkit.SharpDX.Core;
using SharpDX;

namespace Chimera.App;

/// <summary>A piece of the model, ready for the graphics card.</summary>
/// <param name="Source">Whose skin it has; null for a piece that isn't skin.</param>
/// <param name="Coat">For a piece that isn't skin: whose it is, and its material.</param>
public sealed record ShownPiece(BoneSkinnedMeshGeometry3D Geometry, int? Source, (int Source, string Material) Coat = default);

/// <summary>A hybrid as the 3D view needs it.</summary>
/// <param name="Skins">For each source its painted skin, or null if it has none.</param>
/// <param name="Coats">The same for its feathers and such, as far as they have pictures.</param>
/// <param name="Own">The colours it would have if none were chosen.</param>
public sealed record ShownHybrid(BuiltHybrid Hybrid, Look Look, Sex Sex, IReadOnlyList<ShownPiece> Pieces, IReadOnlyList<byte[]?> Skins,
    IReadOnlyDictionary<(int Source, string Material), byte[]> Coats, (Rgb Base, Rgb Pattern, Rgb Accent)? Own)
{
    /// <summary>Changes with the skin of pieces that have no texture.</summary>
    public Rgb Plain => Own is null ? new(120, 116, 110) : Look.For(Sex).Base ?? Own.Value.Base;

    /// <param name="before">What was shown last: whatever didn't change is taken from it.</param>
    public static ShownHybrid Make(HybridBuilder builder, Look look, Sex sex, ShownHybrid? before)
    {
        var sameShape = before is not null && before.Sex == sex && before.Look.Body == look.Body
            && before.Look.Parts.OrderBy(p => p.Key).SequenceEqual(look.Parts.OrderBy(p => p.Key));
        var hybrid = sameShape ? before!.Hybrid : builder.Build(look, sex);
        var sameSkins = before is not null && before.Hybrid.SeamMasks == hybrid.SeamMasks && before.Look.For(before.Sex) == look.For(sex);
        return new(hybrid, look, sex, sameShape ? before!.Pieces : [.. hybrid.Body.Pieces.AsParallel().AsOrdered().Select(Piece)],
            sameSkins ? before!.Skins : Paint(hybrid, look.For(sex)), sameSkins ? before!.Coats : PaintCoats(hybrid, look.For(sex)), hybrid.Complete(new()));
    }

    static byte[]?[] Paint(BuiltHybrid hybrid, Colours chosen) => [.. Enumerable.Range(0, hybrid.Sources.Count).AsParallel().AsOrdered().Select(i => hybrid.Paint(i, chosen))];

    static Dictionary<(int, string), byte[]> PaintCoats(BuiltHybrid hybrid, Colours chosen) => hybrid.Body.Pieces.Where(p => !p.IsSkin).AsParallel()
        .Select(p => (Key: (p.Source, p.Material), Pixels: hybrid.PaintCoat(p.Source, p.Material, chosen))).Where(c => c.Pixels is not null).ToDictionary(c => c.Key, c => c.Pixels!);

    static ShownPiece Piece(Piece piece)
    {
        var geometry = new BoneSkinnedMeshGeometry3D
        {
            Positions = [.. piece.Positions.Select(p => new Vector3(p.X, p.Y, p.Z))],
            Normals = [.. piece.Normals.Select(n => new Vector3(n.X, n.Y, n.Z))],
            TextureCoordinates = [.. piece.Uvs.Select(u => new Vector2(u.X, u.Y))],
            Indices = [.. piece.Triangles],
            VertexBoneIds = [.. Enumerable.Range(0, piece.Positions.Length).Select(v => Follows(piece, v * 4))],
        };
        if (!piece.IsSkin)
        {
            if (piece.Cards is not { } cards) return new(geometry, null, (piece.Source, piece.Material));
            geometry.Colors = [.. piece.Uvs.Select(u => new Color4(u.X, u.Y, 0, 1))];       // Mesh.hlsl finds the second place there
            geometry.TextureCoordinates = [.. cards.Select(c => new Vector2(c.X, c.Y))];
            return new(geometry, null, (piece.Source, piece.Material));
        }
        MeshBuilder.ComputeTangents(geometry.Positions, geometry.Normals, geometry.TextureCoordinates, geometry.Indices, out var along, out var across);
        (geometry.Tangents, geometry.BiTangents) = (Finite(along), Finite(across));
        return new(geometry, piece.Source);
    }

    static BoneIds Follows(Piece piece, int at) => new()
    {
        Bone1 = piece.Joints[at], Bone2 = piece.Joints[at + 1], Bone3 = piece.Joints[at + 2], Bone4 = piece.Joints[at + 3],
        Weights = new(piece.Weights[at], piece.Weights[at + 1], piece.Weights[at + 2], piece.Weights[at + 3]),
    };

    /// <summary>A triangle without any size on the texture has no direction there, and would leave a black patch.</summary>
    static Vector3Collection Finite(Vector3Collection directions) =>
        [.. directions.Select(d => float.IsFinite(d.X + d.Y + d.Z) && d.LengthSquared() > 1e-12f ? d : Vector3.UnitX)];
}
