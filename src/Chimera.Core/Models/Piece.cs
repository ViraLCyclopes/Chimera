using System.Numerics;

namespace Chimera.Core.Models;

/// <summary>
/// The part of a model that has one material. Z is up and the animal looks along -Y, as in Blender.
/// Every vertex follows four joints: <see cref="Joints"/> and <see cref="Weights"/> have four values for each.
/// </summary>
public sealed record Piece(string Material, bool IsSkin, Vector3[] Positions, Vector3[] Normals, Vector2[] Uvs,
    int[] Triangles, ushort[] Joints, float[] Weights)
{
    /// <summary>For feathers: where each vertex lies on the cards, the pictures of single feathers that give them their shape.</summary>
    public Vector2[]? Cards { get; init; }

    /// <summary>Which dinosaur it comes from, as a place in the hybrid's list of sources.</summary>
    public int Source { get; init; }

    /// <summary>For skin of a hybrid: how close each vertex is to a join, 0 to 1.</summary>
    public float[]? Seam { get; init; }

    /// <summary>The same with weights that add up to one, on joints the skeleton really has.</summary>
    public Piece WithTidyWeights(int jointCount)
    {
        var joints = (ushort[])Joints.Clone();
        var weights = (float[])Weights.Clone();
        for (var v = 0; v < joints.Length; v += 4)
        {
            var sum = 0f;
            for (var k = v; k < v + 4; k++)
            {
                if (joints[k] >= jointCount || !(weights[k] > 0) || !float.IsFinite(weights[k])) (joints[k], weights[k]) = (0, 0);
                sum += weights[k];
            }
            if (sum <= 0) sum = weights[v] = 1;
            for (var k = v; k < v + 4; k++) weights[k] /= sum;
        }
        return this with { Joints = joints, Weights = weights };
    }
}
