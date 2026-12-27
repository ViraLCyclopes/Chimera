using System.Numerics;

namespace Chimera.Core.Parts;

/// <summary>
/// Moves a part's edge onto the body's and bends the skin near it along. The even part of the movement reaches far,
/// so that the part's shape stays whole; the small dents of the body's edge only reach a little.
/// </summary>
sealed class Easing
{
    // All in radiuses of the join.
    const float EvenReach = 1.5f, DentReach = 0.3f, EvenBlur = 0.25f;

    /// <summary>How far along the ring the movement is evened out, as a share of the way around.</summary>
    const float EvenOut = 0.125f;

    readonly Vector3[] start, even, dents;
    readonly float radius;

    /// <param name="start">The part's edge.</param>
    /// <param name="target">The body's edge, point for point.</param>
    public Easing(Vector3[] start, Vector3[] target, float radius)
    {
        (this.start, this.radius) = (start, radius);
        Vector3[] moves = [.. start.Select((p, i) => target[i] - p)];
        even = Evened(moves, new Ring(start).Shares);
        dents = [.. moves.Select((m, i) => m - Nearby(start[i], even, radius * EvenBlur, Ring.NearestSquared(start, start[i])))];
    }

    /// <param name="edge">The part's vertices at each point of its edge.</param>
    public void Bend(Skin part, int[][] edge, IEnumerable<Skin> loose)
    {
        var points = new WeldedPoints(part.Positions);
        var triangles = points.Triangles(part.Triangles);
        var shifts = Shifts(points, points.Islands(triangles), edge);
        var before = Directions(points.Places, triangles);
        var after = Directions([.. points.Places.Select((p, i) => p + shifts[i])], triangles);
        for (var v = 0; v < part.Count; v++)
        {
            var p = points.Of(v);
            if (shifts[p] == Vector3.Zero && before[p] == after[p]) continue;
            part.Positions[v] += shifts[p];
            var normal = part.Normals[v] + after[p] - before[p];
            if (normal.Length() > 0.001f) part.Normals[v] = Vector3.Normalize(normal);
        }
        for (var e = 0; e < part.Edges.Count; e++)
        {
            var moved = part.Edges[e] = part.Edges[e] with { Points = [.. part.Edges[e].Points.Select(p => p + Shift(p))] };
            for (var i = 0; i < moved.Points.Length; i++)
                foreach (var v in moved.Vertices[i]) part.Positions[v] = moved.Points[i];
        }
        foreach (var skin in loose)
            for (var v = 0; v < skin.Count; v++) skin.Positions[v] += Shift(skin.Positions[v]);
    }

    /// <summary>How far each point moves. What isn't connected to the edge, such as claws and teeth, moves as a whole.</summary>
    Vector3[] Shifts(WeldedPoints points, int[] island, int[][] edge)
    {
        var connected = edge.SelectMany(v => v).Select(v => island[points.Of(v)]).ToHashSet();
        var shifts = new Vector3[points.Count];
        Parallel.For(0, shifts.Length, i =>
        {
            if (connected.Contains(island[i])) shifts[i] = Shift(points.Places[i]);
        });
        foreach (var piece in Enumerable.Range(0, shifts.Length).Where(i => !connected.Contains(island[i])).GroupBy(i => island[i]))
        {
            var shift = Shift(points.Places[piece.MinBy(i => Ring.NearestSquared(start, points.Places[i]))]);
            foreach (var i in piece) shifts[i] = shift;
        }
        return shifts;
    }

    Vector3 Shift(Vector3 p)
    {
        var nearest = Ring.NearestSquared(start, p);
        var away = MathF.Sqrt(nearest);
        if (away >= radius * EvenReach) return Vector3.Zero;
        var shift = Nearby(p, even, radius * EvenBlur, nearest) * Joiner.Fade(away / (radius * EvenReach));
        if (away < radius * DentReach) shift += Nearby(p, dents, away * 0.5f + radius * 0.001f, nearest) * Joiner.Fade(away / (radius * DentReach));
        return shift;
    }

    /// <summary>The edge's values as felt at a place: mostly those of the nearest points.</summary>
    Vector3 Nearby(Vector3 p, Vector3[] values, float blur, float nearest)
    {
        var (sum, total, wide) = (Vector3.Zero, 0f, blur * blur);
        for (var i = 0; i < start.Length; i++)
        {
            var weight = MathF.Exp(-(Vector3.DistanceSquared(p, start[i]) - nearest) / wide);
            sum += values[i] * weight;
            total += weight;
        }
        return sum / total;
    }

    static Vector3[] Evened(Vector3[] values, float[] shares)
    {
        var n = values.Length;
        var evened = new Vector3[n];
        for (var i = 0; i < n; i++)
        {
            var (sum, total) = (Vector3.Zero, 0f);
            for (var k = 0; k < n; k++)
            {
                var width = (Ring.Apart(shares[k], shares[(k + 1) % n]) + Ring.Apart(shares[k], shares[(k + n - 1) % n])) / 2;
                var weight = MathF.Exp(-MathF.Pow(Ring.Apart(shares[i], shares[k]) / EvenOut, 2)) * width;
                sum += values[k] * weight;
                total += weight;
            }
            evened[i] = total > 0 ? sum / total : values[i];
        }
        return evened;
    }

    /// <summary>The way the surface faces at each point. Large triangles count for more.</summary>
    static Vector3[] Directions(List<Vector3> places, List<WeldedTriangle> triangles)
    {
        var sums = new Vector3[places.Count];
        foreach (var t in triangles)
        {
            var facing = Vector3.Cross(places[t.B] - places[t.A], places[t.C] - places[t.A]);
            sums[t.A] += facing;
            sums[t.B] += facing;
            sums[t.C] += facing;
        }
        return [.. sums.Select(s => s.Length() > 1e-12f ? Vector3.Normalize(s) : Vector3.Zero)];
    }
}
