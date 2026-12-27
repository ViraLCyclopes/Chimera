namespace Chimera.Core.Parts;

public enum BodyPart { Head, Neck, Arms, Legs, Tail }

public static class BodyParts
{
    public static readonly IReadOnlyList<BodyPart> All = Enum.GetValues<BodyPart>();

    /// <summary>The order parts are put on in: what others hang on comes first.</summary>
    internal static readonly BodyPart[] JoinOrder = [BodyPart.Neck, BodyPart.Head, BodyPart.Tail, BodyPart.Legs, BodyPart.Arms];

    public static bool IsLimb(this BodyPart part) => part is BodyPart.Arms or BodyPart.Legs;
}

/// <summary>Why a part can't go on this body, in words for the user.</summary>
public sealed class CannotJoinException(string message) : Exception(message);

/// <summary>How much a part is resized; 1 leaves it as it is.</summary>
public readonly record struct PartShape(float Size, float Length, float Thickness)
{
    public static readonly PartShape None = new(1, 1, 1);

    internal float Along => Size * Length;
    internal float Across => Size * Thickness;
    internal bool Changes => Along != 1 || Across != 1;
}
