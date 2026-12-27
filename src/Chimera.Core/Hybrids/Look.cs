using System.Globalization;
using Chimera.Core.Parts;

namespace Chimera.Core.Hybrids;

public enum Sex { Female, Male }

/// <summary>A dinosaur as a hybrid's file refers to it.</summary>
public sealed record DinosaurRef(string ModelId, string Name);

/// <summary>What is changed about one part. The sliders are in percent.</summary>
/// <param name="From">The dinosaur the part is taken from; null for the body's own.</param>
public sealed record PartChoice(DinosaurRef? From, int Size = 100, int Length = 100, int Thickness = 100)
{
    public const int Least = 50, Most = 200;

    public bool IsChanged => From is not null || Size != 100 || Length != 100 || Thickness != 100;

    public PartChoice Clamped => this with
    {
        Size = Math.Clamp(Size, Least, Most), Length = Math.Clamp(Length, Least, Most), Thickness = Math.Clamp(Thickness, Least, Most),
    };

    public PartShape Shape => new(Size / 100f, Length / 100f, Thickness / 100f);
}

public readonly record struct Rgb(byte R, byte G, byte B)
{
    /// <summary>Reads "#RRGGBB". Null for anything else.</summary>
    public static Rgb? Parse(string? hex) => hex is ['#', _, _, _, _, _, _]
        && uint.TryParse(hex.AsSpan(1), NumberStyles.AllowHexSpecifier, CultureInfo.InvariantCulture, out var n) ? new((byte)(n >> 16), (byte)(n >> 8), (byte)n) : null;

    public string ToHex() => $"#{R:X2}{G:X2}{B:X2}";
}

/// <summary>The colours chosen for one sex. Null leaves what the skin has.</summary>
/// <param name="NoPattern">The pattern is not shown. Its colour is only kept for when it is switched on again.</param>
public sealed record Colours(Rgb? Base = null, Rgb? Pattern = null, Rgb? Accent = null, bool NoPattern = false);

/// <summary>How a hybrid looks: whose body, which parts, which colours.</summary>
public sealed record Look(DinosaurRef? Body, IReadOnlyDictionary<BodyPart, PartChoice> Parts, Colours Female, Colours Male)
{
    public Colours For(Sex sex) => sex == Sex.Male ? Male : Female;
}
