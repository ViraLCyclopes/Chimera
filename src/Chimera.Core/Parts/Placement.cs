using System.Numerics;

namespace Chimera.Core.Parts;

/// <summary>How a part is sized, turned and moved so that its edge sits on the body's.</summary>
readonly record struct Placement(float Scale, Quaternion Turn, Vector3 From, Vector3 To)
{
    /// <summary>A part may stand this much askew before it is turned towards the body.</summary>
    const float FreeTilt = MathF.PI / 9;

    public static Placement Between(Vector3[] part, Vector3[] body, bool mayTurn)
    {
        var size = Ring.Radius(part);
        if (!(size > 1e-6f)) throw new CannotJoinException("The part's edge has no size.");
        var (partFacing, bodyFacing) = (Ring.Facing(part), Ring.Facing(body));
        var tooMuch = MathF.Acos(Math.Clamp(Vector3.Dot(partFacing, bodyFacing), -1, 1)) - FreeTilt;
        var axis = Vector3.Cross(partFacing, bodyFacing);
        var turn = mayTurn && tooMuch > 0 && axis.Length() > 0.0001f ? Quaternion.CreateFromAxisAngle(Vector3.Normalize(axis), tooMuch) : Quaternion.Identity;
        return new(Ring.Radius(body) / size, turn, Ring.Centre(part), Ring.Centre(body));
    }

    public Vector3 Apply(Vector3 p) => To + Vector3.Transform((p - From) * Scale, Turn);

    public void Move(Skin skin)
    {
        for (var v = 0; v < skin.Count; v++)
        {
            skin.Positions[v] = Apply(skin.Positions[v]);
            skin.Normals[v] = Vector3.Transform(skin.Normals[v], Turn);
        }
        for (var e = 0; e < skin.Edges.Count; e++) skin.Edges[e] = skin.Edges[e] with { Points = [.. skin.Edges[e].Points.Select(Apply)] };
    }
}
