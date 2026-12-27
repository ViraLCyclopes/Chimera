using Chimera.Core.Models;

namespace Chimera.Core.Parts;

/// <summary>How an animal stands or swims. Limbs only fit bodies of the same kind.</summary>
public enum BodyKind { TwoLegged, FourLegged, Flyer, Swimmer, LeggedSwimmer, Other }

/// <summary>Which joints of a skeleton belong to which part of the body, going by the names the game gives them.</summary>
public sealed class BodyPlan
{
    static readonly string[] FrontLimbs = ["armUpr", "frontLegUpr", "wingUpr", "frontFin1"];
    static readonly string[] RearLimbs = ["legUpr", "rearLegUpr", "rearFin1"];

    readonly Dictionary<BodyPart, int[]> roots = [];
    readonly Dictionary<BodyPart, JointSet[]> joints = [];
    readonly Dictionary<BodyPart, BodyPart> hangsOn = [];
    readonly int jointCount;

    public BodyPlan(string modelId, Skeleton skeleton)
    {
        jointCount = skeleton.Names.Length;
        var places = new Dictionary<string, int>();
        for (var i = 0; i < jointCount; i++) places.TryAdd(skeleton.Names[i], i);

        foreach (var (part, name) in new[] { (BodyPart.Head, "head"), (BodyPart.Neck, "neck1"), (BodyPart.Tail, "tail1") })
            if (places.TryGetValue($"def_c_{name}_joint", out var root)) roots[part] = [root];
        Kind = KindOf(FindLimbs(BodyPart.Arms, FrontLimbs), FindLimbs(BodyPart.Legs, RearLimbs),
            modelId.Split('/', '\\').Contains("water", StringComparer.OrdinalIgnoreCase));
        GiveJointsToParts(skeleton.Parents);

        string? FindLimbs(BodyPart part, string[] names)
        {
            foreach (var name in names)
                if (places.TryGetValue($"def_l_{name}_joint", out var left) && places.TryGetValue($"def_r_{name}_joint", out var right))
                {
                    roots[part] = [left, right];
                    return name;
                }
            return null;
        }
    }

    public BodyKind Kind { get; }

    public bool Has(BodyPart part) => roots.ContainsKey(part);

    /// <summary>The first joint of a part, one for each side.</summary>
    public IReadOnlyList<int> Roots(BodyPart part) => roots.GetValueOrDefault(part) ?? [];

    public JointSet Joints(BodyPart part, int side) => joints[part][side];

    public JointSet Joints(BodyPart part) => new JointSet(jointCount).With(joints.GetValueOrDefault(part) ?? []);

    /// <summary>The part this one hangs on, as a head hangs on a neck. Null if that is the body itself.</summary>
    public BodyPart? HangsOn(BodyPart part) => hangsOn.TryGetValue(part, out var on) ? on : null;

    internal IEnumerable<BodyPart> HangingOn(BodyPart part) => BodyParts.JoinOrder.Where(p => HangsOn(p) == part);

    /// <summary>The joints of a part with everything that hangs on it.</summary>
    internal JointSet Region(BodyPart part, int side) => Joints(part, side).With(HangingOn(part).Select(p => Joints(p)));

    public bool Fits(BodyPart part, BodyPlan donor) => Has(part) && donor.Has(part)
        && (!part.IsLimb() || (Kind == donor.Kind && Kind != BodyKind.Other));

    /// <summary>What to call a part on this body.</summary>
    public string Label(BodyPart part) => (part, Kind) switch
    {
        (BodyPart.Arms, BodyKind.FourLegged or BodyKind.LeggedSwimmer) => "Front legs",
        (BodyPart.Arms, BodyKind.Flyer) => "Wings",
        (BodyPart.Arms, BodyKind.Swimmer) => "Fins",
        (BodyPart.Legs, BodyKind.Swimmer) => "Rear fins",
        _ => part.ToString(),
    };

    static BodyKind KindOf(string? front, string? rear, bool inWater) => (front, rear) switch
    {
        ("armUpr", "legUpr") when !inWater => BodyKind.TwoLegged,
        ("frontLegUpr", "rearLegUpr") => inWater ? BodyKind.LeggedSwimmer : BodyKind.FourLegged,
        ("wingUpr", "legUpr") => BodyKind.Flyer,
        ("frontFin1", "rearFin1" or null) => BodyKind.Swimmer,
        _ => BodyKind.Other,
    };

    /// <summary>Every joint belongs to the part its parent belongs to, unless another part begins there.</summary>
    void GiveJointsToParts(int[] parents)
    {
        var owner = new (BodyPart Part, int Side)?[jointCount];
        foreach (var (part, starts) in roots)
        {
            joints[part] = [.. starts.Select(_ => new JointSet(jointCount))];
            for (var side = 0; side < starts.Length; side++) owner[starts[side]] = (part, side);
        }
        for (var i = 0; i < jointCount; i++)
        {
            var above = parents[i] >= 0 ? owner[parents[i]] : null;
            if (owner[i] is { } own && above is { } other && other.Part != own.Part) hangsOn[own.Part] = other.Part;
            owner[i] ??= above;
            if (owner[i] is { } to) joints[to.Part][to.Side].Add(i);
        }
    }
}
