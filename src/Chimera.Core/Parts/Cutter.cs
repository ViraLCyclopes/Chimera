using System.Numerics;

namespace Chimera.Core.Parts;

/// <summary>Cuts a part off a body, along the line where the skin starts to follow the part's joints more than the body's.</summary>
static class Cutter
{
    /// <summary>How much of a cutting line may be missing, where the skin has a hole.</summary>
    const float MostOpen = 0.25f;

    /// <summary>A line between part and body, as the pairs of points it passes between. The lower number always comes first.</summary>
    sealed record Line(List<(int U, int V)> Crossings, bool IsClosed);

    /// <summary>Which points of a skin belong to the part, and where the line between part and body runs.</summary>
    sealed record Division(WeldedPoints Points, List<WeldedTriangle> Triangles, float[] Share, bool[] InPart)
    {
        public Line Line { get; set; } = new([], true);

        /// <summary>Further closed lines, around spots of the part inside the body or the other way round.</summary>
        public List<Line> Others { get; set; } = [];

        /// <summary>How far on the way from U to V the line passes.</summary>
        public float Crossing((int U, int V) pair)
        {
            var (u, v) = (Share[pair.U], Share[pair.V]);
            return Math.Clamp((u - 0.5f) * (v - 0.5f) < 0 ? (0.5f - u) / (v - u) : 0.5f, 0.001f, 0.999f);
        }

        public Vector3 Place((int U, int V) pair) => Vector3.Lerp(Points.Places[pair.U], Points.Places[pair.V], Crossing(pair));
    }

    /// <summary>Cuts the skin in two. Both sides get an edge with the same points.</summary>
    public static (Skin Body, Skin Part) Cut(Skin skin, JointSet joints, BodyPart part, int side)
    {
        var found = Divide(skin, joints);
        var points = found.Points;
        var builder = new SkinBuilder(skin);
        var made = new Dictionary<(int, int), int>();               // the new vertex between two others
        var onLine = new Dictionary<(int, int), List<int>>();       // all new vertices between two points
        List<int> bodySide = [], partSide = [];

        foreach (var triangle in found.Triangles)
        {
            var (a, b, c) = (found.InPart[triangle.A], found.InPart[triangle.B], found.InPart[triangle.C]);
            if (a == b && b == c)
            {
                (a ? partSide : bodySide).AddRange([triangle.Va, triangle.Vb, triangle.Vc]);
                continue;
            }
            var t = a == b ? triangle.FromC : b == c ? triangle : triangle.FromB;       // A is now the corner that is alone
            var (ab, ca) = (Split(t.Va, t.Vb), Split(t.Vc, t.Va));
            var (alone, others) = found.InPart[t.A] ? (partSide, bodySide) : (bodySide, partSide);
            alone.AddRange([t.Va, ab, ca]);
            others.AddRange([ab, t.Vb, t.Vc, ab, t.Vc, ca]);
        }
        foreach (var line in found.Others)      // close the holes these leave on both sides
        {
            int[] ring = [.. line.Crossings.Select(c => onLine[c][0])];
            var middle = builder.AddMiddle(ring);
            for (var i = 0; i < ring.Length; i++)
            {
                var (from, to) = (ring[i], ring[(i + 1) % ring.Length]);
                bodySide.AddRange([from, to, middle]);
                partSide.AddRange([to, from, middle]);
            }
        }
        var edge = new CutEdge(part, side, [.. found.Line.Crossings.Select(found.Place)], [.. found.Line.Crossings.Select(c => onLine[c].ToArray())]);
        return (builder.Take(bodySide, skin.Edges, edge), builder.Take(partSide, skin.Edges, edge));

        int Split(int a, int b)
        {
            if (points.Of(a) > points.Of(b)) (a, b) = (b, a);
            if (made.TryGetValue((a, b), out var known)) return known;
            var pair = (points.Of(a), points.Of(b));
            var vertex = builder.AddBetween(a, b, found.Crossing(pair), found.Place(pair));
            if (!onLine.TryGetValue(pair, out var at)) onLine[pair] = at = [];
            at.Add(vertex);
            return made[(a, b)] = vertex;
        }
    }

    /// <summary>Where the part would be cut off, and which vertices belong to it.</summary>
    public static (Vector3[] Line, bool[] IsInPart) FindLine(Skin skin, JointSet joints)
    {
        var found = Divide(skin, joints);
        return ([.. found.Line.Crossings.Select(found.Place)], [.. Enumerable.Range(0, skin.Count).Select(v => found.InPart[found.Points.Of(v)])]);
    }

    static Division Divide(Skin skin, JointSet joints)
    {
        var points = new WeldedPoints(skin.Positions);
        var triangles = points.Triangles(skin.Triangles);
        var share = Shares(skin, joints, points);
        bool[] inPart = [.. share.Select(s => s >= 0.5f)];
        List<int> earlier = [.. skin.Edges.SelectMany(e => e.Vertices).SelectMany(v => v).Select(points.Of).Distinct()];
        foreach (var point in earlier) inPart[point] = false;       // an earlier cut stays with the body

        var island = points.Islands(triangles);
        var home = LargestCrossed(triangles, island, inPart);
        GiveWholeIslands(island, home, share, inPart);              // claws, teeth and eyes go to one side as a whole

        var skinOnly = triangles.Where(t => island[t.A] == home).ToList();
        List<int> corners = [.. skinOnly.SelectMany(t => new[] { t.A, t.B, t.C }).Distinct()];
        KeepAreas(skinOnly, inPart, areas => LargestAreas(corners, areas, inPart, earlier));
        var found = new Division(points, triangles, share, inPart);
        found.Line = Longest(Lines(skinOnly, inPart), found.Place) ?? throw new CannotJoinException("There is no closed line to cut along.");
        KeepAreas(skinOnly, inPart, areas => found.Line.Crossings.SelectMany(c => new[] { areas.Of(c.U), areas.Of(c.V) }));
        var passed = found.Line.Crossings.ToHashSet();
        found.Others = [.. Lines(skinOnly, inPart).Where(l => l.IsClosed && !l.Crossings.Any(passed.Contains))];
        return found;
    }

    /// <summary>How much of each point follows the joints, 0 to 1, but never exactly half: that would be on the line.</summary>
    static float[] Shares(Skin skin, JointSet joints, WeldedPoints points)
    {
        var share = new float[points.Count];
        var vertices = new int[points.Count];
        for (var v = 0; v < skin.Count; v++)
        {
            for (var k = v * 4; k < v * 4 + 4; k++)
                if (joints.Contains(skin.Joints[k])) share[points.Of(v)] += skin.Weights[k];
            vertices[points.Of(v)]++;
        }
        for (var p = 0; p < share.Length; p++)
        {
            share[p] /= vertices[p];
            if (Math.Abs(share[p] - 0.5f) < 0.0001f) share[p] = 0.5001f;
        }
        return share;
    }

    /// <summary>Of the islands that lie partly in the part, the one with the most triangles: the skin itself.</summary>
    static int LargestCrossed(List<WeldedTriangle> triangles, int[] island, bool[] inPart)
    {
        var size = triangles.CountBy(t => island[t.A]).ToDictionary();
        List<int> crossed = [.. triangles.Where(t => inPart[t.A] != inPart[t.B] || inPart[t.B] != inPart[t.C]).Select(t => island[t.A]).Distinct()];
        if (crossed.Count == 0) throw new CannotJoinException("The skin doesn't show where the part begins.");
        return crossed.MaxBy(i => size[i]);
    }

    static void GiveWholeIslands(int[] island, int home, float[] share, bool[] inPart)
    {
        var (sum, count) = (new double[island.Length], new int[island.Length]);
        for (var p = 0; p < island.Length; p++)
        {
            sum[island[p]] += share[p];
            count[island[p]]++;
        }
        for (var p = 0; p < island.Length; p++)
            if (island[p] != home) inPart[p] = sum[island[p]] / count[island[p]] >= 0.5;
    }

    /// <summary>The largest area on either side. On the body's side an area with an earlier cut goes first.</summary>
    static IEnumerable<int> LargestAreas(List<int> corners, Groups areas, bool[] inPart, List<int> earlier)
    {
        var cut = earlier.Select(areas.Of).ToHashSet();
        return from area in corners.GroupBy(areas.Of)
               group area by inPart[area.Key] into side
               select ((side.Key ? null : side.FirstOrDefault(a => cut.Contains(a.Key))) ?? side.MaxBy(a => a.Count())!).Key;
    }

    /// <summary>Hands every area to the other side, except the chosen ones. That can leave new small areas, so it repeats a few times.</summary>
    static void KeepAreas(List<WeldedTriangle> triangles, bool[] inPart, Func<Groups, IEnumerable<int>> choose)
    {
        HashSet<int>? chosen = null;
        for (var round = 0; round < 8; round++)
        {
            var areas = new Groups(inPart.Length);
            foreach (var t in triangles)
                for (var k = 0; k < 3; k++)
                    if (inPart[t.Point(k)] == inPart[t.Point((k + 1) % 3)]) areas.Join(t.Point(k), t.Point((k + 1) % 3));
            chosen ??= [.. choose(areas)];
            var keep = chosen.Select(areas.Of).ToHashSet();
            var others = new HashSet<int>();
            foreach (var t in triangles)
                for (var k = 0; k < 3; k++)
                    if (!keep.Contains(areas.Of(t.Point(k)))) others.Add(t.Point(k));
            if (others.Count == 0) return;
            foreach (var point in others) inPart[point] = !inPart[point];
        }
    }

    /// <summary>All lines between part and body, each followed from triangle to triangle.</summary>
    static List<Line> Lines(List<WeldedTriangle> triangles, bool[] inPart)
    {
        var onward = new Dictionary<(int, int), Queue<(int, int)>>();
        var entered = new HashSet<(int, int)>();
        foreach (var t in triangles)
        {
            if (inPart[t.A] == inPart[t.B] && inPart[t.B] == inPart[t.C]) continue;
            (int, int) leaves = default, enters = default;
            for (var k = 0; k < 3; k++)
            {
                var (u, v) = (t.Point(k), t.Point((k + 1) % 3));
                if (inPart[u] == inPart[v]) continue;
                if (inPart[u]) leaves = (Math.Min(u, v), Math.Max(u, v));
                else enters = (Math.Min(u, v), Math.Max(u, v));
            }
            if (!onward.TryGetValue(leaves, out var next)) onward[leaves] = next = new();
            next.Enqueue(enters);
            entered.Add(enters);
        }

        var lines = new List<Line>();
        foreach (var start in onward.Keys.Where(c => !entered.Contains(c)).Concat(onward.Keys).ToList())       // open lines from their beginning
            while (onward[start].Count > 0)
            {
                var line = new List<(int, int)> { start };
                var now = start;
                while (onward.TryGetValue(now, out var next) && next.Count > 0)
                {
                    now = next.Dequeue();
                    if (now == start) break;
                    line.Add(now);
                }
                if (line.Count > 2) lines.Add(new(line, now == start));
            }
        return lines;
    }

    /// <summary>The longest closed line. Open ones are first strung together, and count if only little is missing.</summary>
    static Line? Longest(List<Line> lines, Func<(int, int), Vector3> place)
    {
        var closed = lines.Where(l => l.IsClosed).ToList();
        var open = lines.Where(l => !l.IsClosed).OrderByDescending(l => Length(l, place)).ToList();
        if (open.Count > 0)
        {
            List<(int, int)> strung = [.. open[0].Crossings];
            open.RemoveAt(0);
            var missing = 0f;
            while (true)
            {
                var end = place(strung[^1]);
                float Gap(Line l) => Vector3.Distance(end, place(l.Crossings[0]));
                var home = Vector3.Distance(end, place(strung[0]));
                if (open.MinBy(Gap) is not { } nearest || Gap(nearest) >= home)
                {
                    missing += home;
                    break;
                }
                missing += Gap(nearest);
                strung.AddRange(nearest.Crossings);
                open.Remove(nearest);
            }
            var whole = new Line(strung, true);
            if (missing <= MostOpen * Length(whole, place)) closed.Add(whole);
        }
        return closed.MaxBy(l => Length(l, place));
    }

    static float Length(Line line, Func<(int, int), Vector3> place)
    {
        Vector3[] at = [.. line.Crossings.Select(place)];
        var length = 0d;
        for (var i = 0; i < (line.IsClosed ? at.Length : at.Length - 1); i++) length += Vector3.Distance(at[i], at[(i + 1) % at.Length]);
        return (float)length;
    }
}
