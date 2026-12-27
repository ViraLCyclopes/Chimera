using System.Numerics;
using Chimera.Core.Models;

namespace Chimera.Core.Parts;

/// <summary>A skeleton with every joint placed in the model instead of on its parent, so that joints can be moved and exchanged.</summary>
sealed class PlacedJoints
{
    public List<string> Names { get; } = [];
    public List<int> Parents { get; } = [];

    /// <summary>In the game's space, as in the skeleton itself.</summary>
    public List<Quaternion> Turns { get; } = [];

    /// <summary>In the model's space.</summary>
    public List<Vector3> Places { get; } = [];
    public List<bool> FromDonor { get; } = [];

    public PlacedJoints() { }

    public PlacedJoints(Skeleton skeleton)
    {
        for (var i = 0; i < skeleton.Names.Length; i++)
        {
            var (parent, turn, place) = (skeleton.Parents[i], Quaternion.Normalize(skeleton.Rest[i].Turn), skeleton.Rest[i].Place);
            if (parent < 0) Add(skeleton.Names[i], parent, turn, ToModel(place), skeleton.FromDonor[i]);
            else Add(skeleton.Names[i], parent, Turns[parent] * turn, Places[parent] + ToModel(Vector3.Transform(place, Turns[parent])), skeleton.FromDonor[i]);
        }
    }

    public int Add(string name, int parent, Quaternion turn, Vector3 place, bool fromDonor)
    {
        Names.Add(name);
        Parents.Add(parent);
        Turns.Add(turn);
        Places.Add(place);
        FromDonor.Add(fromDonor);
        return Names.Count - 1;
    }

    public Skeleton ToSkeleton() => new([.. Names], [.. Parents], [.. Parents.Select((parent, i) =>
    {
        var above = parent < 0 ? Quaternion.Identity : Quaternion.Conjugate(Turns[parent]);
        var origin = parent < 0 ? Vector3.Zero : Places[parent];
        return new Rest(Quaternion.Normalize(above * Turns[i]), Vector3.Transform(ToGame(Places[i] - origin), above));
    })], [.. FromDonor]);

    public static Vector3 ToModel(Vector3 p) => new(-p.X, -p.Z, p.Y);

    public static Vector3 ToGame(Vector3 p) => new(-p.X, p.Z, -p.Y);

    public static Quaternion ToGame(Quaternion turn) => new(-ToGame(new Vector3(turn.X, turn.Y, turn.Z)), turn.W);
}
