using System.Numerics;

namespace Chimera.Core.Parts;

/// <summary>A closed line of points. A place on it is given as a share of the way around, 0 to 1.</summary>
sealed class Ring
{
    readonly Vector3[] points;

    public Ring(Vector3[] points)
    {
        this.points = points;
        var before = new double[points.Length];
        var length = 0d;
        for (var i = 0; i < points.Length; i++)
        {
            before[i] = length;
            length += Vector3.Distance(points[i], points[(i + 1) % points.Length]);
        }
        if (!(length > 0)) throw new CannotJoinException("The edge has no length.");
        Shares = [.. before.Select(l => (float)(l / length))];
    }

    /// <summary>Where each point is on the way around.</summary>
    public float[] Shares { get; }

    public Vector3 At(float share)
    {
        var i = Array.BinarySearch(Shares, share);
        if (i < 0) i = Math.Max(~i - 1, 0);
        var (from, to) = (Shares[i], i + 1 < Shares.Length ? Shares[i + 1] : 1);
        return Vector3.Lerp(points[i], points[(i + 1) % points.Length], to > from ? Math.Clamp((share - from) / (to - from), 0, 1) : 0);
    }

    /// <summary>The shorter way between two places.</summary>
    public static float Apart(float a, float b)
    {
        var gap = Math.Abs(a - b);
        return Math.Min(gap, 1 - gap);
    }

    public static Vector3 Centre(Vector3[] points) => points.Aggregate(Vector3.Zero, (sum, p) => sum + p) / points.Length;

    public static float Radius(Vector3[] points)
    {
        var centre = Centre(points);
        return MathF.Sqrt(points.Sum(p => Vector3.DistanceSquared(p, centre)) / points.Length);
    }

    /// <summary>The way the ring faces.</summary>
    public static Vector3 Facing(Vector3[] points)
    {
        var centre = Centre(points);
        var sum = Vector3.Zero;
        for (var i = 0; i < points.Length; i++) sum += Vector3.Cross(points[i] - centre, points[(i + 1) % points.Length] - centre);
        return sum.Length() > 0 ? Vector3.Normalize(sum) : Vector3.UnitZ;
    }

    public static float NearestSquared(Vector3[] points, Vector3 p)
    {
        var nearest = float.MaxValue;
        foreach (var q in points) nearest = Math.Min(nearest, Vector3.DistanceSquared(p, q));
        return nearest;
    }
}
