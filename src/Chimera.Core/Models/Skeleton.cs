using System.Numerics;

namespace Chimera.Core.Models;

/// <summary>How a joint sits on its parent in the default pose. In the game's own space, where Y is up.</summary>
public readonly record struct Rest(Quaternion Turn, Vector3 Place);

/// <summary>The joints of a model. A parent always comes before its children; -1 means no parent.</summary>
/// <param name="FromDonor">Which joints a hybrid did not get from its own body.</param>
public sealed record Skeleton(string[] Names, int[] Parents, Rest[] Rest, bool[] FromDonor);
