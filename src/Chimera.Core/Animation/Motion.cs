using System.Numerics;
using System.Runtime.InteropServices;

namespace Chimera.Core.Animation;

/// <summary>An unpacked animation: where each of its tracks has its joint, at even moments in time.</summary>
public sealed class Motion
{
    const int Header = 28, JointTracks = 12, PerJoint = 10;         // a turn, a place and a size
    static ReadOnlySpan<byte> Mark => "JACL"u8;

    readonly float[] values;
    readonly int samples;
    readonly float rate;

    Motion(float[] values, int samples, float rate, float seconds, IReadOnlyList<string> joints) =>
        (this.values, this.samples, this.rate, Seconds, Joints) = (values, samples, rate, seconds, joints);

    public float Seconds { get; }

    /// <summary>The name of the joint that each track moves; empty for a track that moves none.</summary>
    public IReadOnlyList<string> Joints { get; }

    /// <summary>Reads what cobra-tools' decoder writes.</summary>
    public static Motion Read(ReadOnlySpan<byte> file, float seconds, IReadOnlyList<string> joints)
    {
        if (file.Length < Header || !file[..4].SequenceEqual(Mark)) throw new InvalidDataException("The animation couldn't be unpacked.");
        var about = MemoryMarshal.Cast<byte, int>(file[4..Header]);
        var (kind, tracks, samples, size, rate) = (about[1], about[2], about[3], about[4], MemoryMarshal.Read<float>(file[24..]));
        if (kind != JointTracks || size != PerJoint || tracks != joints.Count || samples < 1 || !(rate > 0) || file.Length != Header + 4L * samples * tracks * PerJoint)
            throw new InvalidDataException("The animation doesn't fit its joints.");
        return new(MemoryMarshal.Cast<byte, float>(file[Header..]).ToArray(), samples, rate, seconds, joints);
    }

    /// <summary>Where a track has its joint at a time.</summary>
    /// <param name="open">For whatever the track says nothing about.</param>
    public JointPose At(int track, float seconds, in JointPose open)
    {
        var at = Math.Clamp(seconds, 0, Seconds) * rate;
        var before = Math.Min((int)at, samples - 1);
        // An animation that goes round ends one moment after its last sample, where it is back at the first.
        var after = before + 1 < samples ? before + 1 : samples < Seconds * rate + 0.5f ? 0 : before;
        var a = Sample(track, before);
        var b = Sample(track, after);
        var t = Math.Min(at - before, 1);
        return new(float.IsNaN(a[0]) ? open.Turn : Quaternion.Lerp(new(a[0], a[1], a[2], a[3]), new(b[0], b[1], b[2], b[3]), t),
            float.IsNaN(a[4]) ? open.Place : Vector3.Lerp(new(a[4..7]), new(b[4..7]), t),
            float.IsNaN(a[7]) ? open.Size : Vector3.Lerp(new(a[7..10]), new(b[7..10]), t));
    }

    ReadOnlySpan<float> Sample(int track, int number) => values.AsSpan((number * Joints.Count + track) * PerJoint, PerJoint);
}
