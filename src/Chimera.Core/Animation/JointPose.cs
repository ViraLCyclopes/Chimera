using System.Numerics;
using Chimera.Core.Models;

namespace Chimera.Core.Animation;

/// <summary>How a joint sits on its parent at a moment of an animation. In the game's own space, as <see cref="Rest"/>.</summary>
public readonly record struct JointPose(Quaternion Turn, Vector3 Place, Vector3 Size)
{
    public static JointPose Of(Rest rest) => new(rest.Turn, rest.Place, Vector3.One);

    public static JointPose Between(in JointPose a, in JointPose b, float t) =>
        new(Quaternion.Normalize(Quaternion.Slerp(a.Turn, b.Turn, t)), Vector3.Lerp(a.Place, b.Place, t), Vector3.Lerp(a.Size, b.Size, t));

    /// <summary>Too little apart to see.</summary>
    public static bool Alike(in JointPose a, in JointPose b) => 1 - MathF.Abs(Quaternion.Dot(a.Turn, b.Turn)) < 4e-6f
        && Vector3.Distance(a.Place, b.Place) < 0.002f && Vector3.Distance(a.Size, b.Size) < 0.002f;

    public Matrix4x4 ToMatrix() => Matrix4x4.CreateScale(Size) * Matrix4x4.CreateFromQuaternion(Quaternion.Normalize(Turn)) * Matrix4x4.CreateTranslation(Place);
}
