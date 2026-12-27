using System.Numerics;
using System.Text.Json;
using Chimera.Core.Models;

namespace Chimera.Core.Library;

/// <summary>Reads the skeleton.json the importer writes.</summary>
static class SkeletonFileReader
{
    record Joint(string Name, int Parent, float[] Rotation, float[] Position);

    record Stored(Joint[] Joints);

    static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

    public static Skeleton Read(string path)
    {
        Joint[]? joints;
        try
        {
            joints = JsonSerializer.Deserialize<Stored>(File.ReadAllText(path), Json)?.Joints;
        }
        catch (JsonException e)
        {
            throw new InvalidDataException($"The skeleton couldn't be read: {e.Message}", e);
        }
        if (joints is not { Length: > 0 } || joints.Where((j, i) => !IsWhole(j, i)).Any()) throw new InvalidDataException("The skeleton is damaged.");
        return new(joints.Select(j => j.Name).ToArray(), joints.Select(j => j.Parent).ToArray(), joints.Select(j => new Rest(
            new Quaternion(j.Rotation[0], j.Rotation[1], j.Rotation[2], j.Rotation[3]), new Vector3(j.Position))).ToArray(), new bool[joints.Length]);
    }

    static bool IsWhole(Joint? j, int place) => j is { Name: not null, Rotation.Length: 4, Position.Length: 3 }
        && j.Parent >= -1 && j.Parent < place && j.Rotation.Concat(j.Position).All(float.IsFinite);
}
