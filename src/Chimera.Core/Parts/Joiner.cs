using System.Numerics;

namespace Chimera.Core.Parts;

/// <summary>Sews a part that is already in its place onto a body: both edges get the same points, and the part bends to meet the body.</summary>
static class Joiner
{
    /// <summary>How far the colours blend, in radiuses of the join.</summary>
    const float SeamReach = 0.35f;

    /// <summary>Points of the two edges closer than this share of the way around become one.</summary>
    const float SamePlace = 0.002f;

    /// <summary>A place on the shared edge, with the numbers of the points there. -1 where only the other edge has one.</summary>
    record struct Mark(float Share, int Body, int Part);

    /// <param name="loose">Pieces that come with the part, such as eyes and quills. They bend along.</param>
    public static void Join(Skin body, CutEdge bodyEdge, Skin part, CutEdge partEdge, IEnumerable<Skin> loose)
    {
        var radius = Ring.Radius(bodyEdge.Points);
        Ring bodyRing = new(bodyEdge.Points), partRing = new(partEdge.Points);
        var offset = BestOffset(bodyRing, partRing);
        float OnPart(Mark m) => (m.Share + offset) % 1;
        var marks = SharedMarks(bodyRing, partRing, offset);

        Vector3[] target = [.. marks.Select(m => m.Body < 0 ? bodyRing.At(m.Share) : bodyEdge.Points[m.Body])];
        Vector3[] start = [.. marks.Select(m => m.Part < 0 ? partRing.At(OnPart(m)) : partEdge.Points[m.Part])];
        var onBody = Refine(body, bodyEdge, [.. marks.Select(m => (m.Body, m.Share))], bodyRing, target);
        var onPart = Refine(part, partEdge, [.. marks.Select(m => (m.Part, OnPart(m)))], partRing, start);

        new Easing(start, target, radius).Bend(part, onPart, loose);
        Weld(body, onBody, part, onPart, target);
        MarkSeam(body, target, radius * SeamReach);
        MarkSeam(part, target, radius * SeamReach);
        body.Edges[body.Edges.FindIndex(e => IsSame(e, bodyEdge))] = bodyEdge with { Points = target, Vertices = onBody };
        part.Edges[part.Edges.FindIndex(e => IsSame(e, partEdge))] = partEdge with { Points = target, Vertices = onPart };

        static bool IsSame(CutEdge a, CutEdge b) => a.Part == b.Part && a.Side == b.Side;
    }

    /// <summary>From 1 at the join to 0 at the end of its reach, level at both ends.</summary>
    public static float Fade(float x)
    {
        x = Math.Clamp(x, 0, 1);
        return 1 - x * x * (3 - 2 * x);
    }

    /// <summary>Where on the part's ring to start, so that both rings run as close as possible: 64 tries, then finer ones around the best.</summary>
    static float BestOffset(Ring body, Ring part)
    {
        const int tries = 64;
        Vector3[] points = [.. Enumerable.Range(0, tries).Select(i => body.At((float)i / tries))];
        float Distance(float offset) => points.Select((p, i) => Vector3.DistanceSquared(p, part.At(((float)i / tries + offset) % 1))).Sum();
        var best = Enumerable.Range(0, tries).Select(i => (float)i / tries).MinBy(Distance);
        return Enumerable.Range(-8, 17).Select(i => (best + i / 512f + 1) % 1).MinBy(Distance);
    }

    static List<Mark> SharedMarks(Ring body, Ring part, float offset)
    {
        float[] partShares = [.. part.Shares.Select(s => (s - offset + 1) % 1)];
        var taken = new bool[partShares.Length];
        var marks = new List<Mark>();
        for (var i = 0; i < body.Shares.Length; i++)
        {
            var share = body.Shares[i];
            var nearest = Enumerable.Range(0, partShares.Length).MinBy(p => Ring.Apart(partShares[p], share));
            if (taken[nearest] || Ring.Apart(partShares[nearest], share) >= SamePlace) nearest = -1;
            else taken[nearest] = true;
            marks.Add(new(share, i, nearest));
        }
        for (var i = 0; i < partShares.Length; i++)
            if (!taken[i]) marks.Add(new(partShares[i], -1, i));
        marks.Sort((a, b) => a.Share.CompareTo(b.Share));
        return marks;
    }

    /// <summary>
    /// Gives an edge a vertex at every mark, by splitting the triangles along it. Returns the vertices at each mark.
    /// </summary>
    /// <param name="marks">For each: the number of the edge's own point there or -1, and its place on the ring.</param>
    static int[][] Refine(Skin skin, CutEdge edge, (int Own, float Share)[] marks, Ring ring, Vector3[] places)
    {
        var builder = new SkinBuilder(skin);
        List<int> triangles = [.. skin.Triangles];
        var onEdge = edge.Vertices.SelectMany(v => v).ToHashSet();
        var along = new Dictionary<(int, int), int>();      // where the triangle starts that has this side
        for (var t = 0; t < triangles.Count; t += 3) Note(t);

        List<int>[] at = [.. marks.Select(m => m.Own < 0 ? new List<int>() : [.. edge.Vertices[m.Own]])];
        var first = Array.FindIndex(marks, m => m.Own >= 0);
        for (var step = 0; step < marks.Length;)
        {
            var from = (first + step) % marks.Length;
            var gap = 1;
            while (marks[(from + gap) % marks.Length].Own < 0) gap++;
            step += gap;
            if (gap == 1) continue;     // nothing new between these two points

            var (here, next) = (marks[from].Own, (marks[from].Own + 1) % edge.Points.Length);
            var (begin, width) = (ring.Shares[here], (ring.Shares[next] - ring.Shares[here] + 1) % 1);
            foreach (var a in edge.Vertices[here])
                foreach (var b in edge.Vertices[next])
                    if (along.TryGetValue((a, b), out var t)) Split(t, a, b, true);
                    else if (along.TryGetValue((b, a), out t)) Split(t, a, b, false);

            void Split(int t, int a, int b, bool isForward)
            {
                var corner = triangles.IndexOf(isForward ? a : b, t, 3) - t;
                var opposite = triangles[t + (corner + 2) % 3];
                List<int> row = [a];
                for (var k = 1; k < gap; k++)
                {
                    var mark = (from + k) % marks.Length;
                    var way = width > 0 ? Math.Clamp((marks[mark].Share - begin + 1) % 1 / width, 0, 1) : 0.5f;
                    var vertex = builder.AddBetween(a, b, way, places[mark]);
                    at[mark].Add(vertex);
                    onEdge.Add(vertex);
                    row.Add(vertex);
                }
                row.Add(b);
                for (var k = 0; k + 1 < row.Count; k++)
                {
                    var to = t;                             // the first takes the old triangle's place
                    if (k > 0)
                    {
                        to = triangles.Count;
                        triangles.AddRange([0, 0, 0]);
                    }
                    (triangles[to], triangles[to + 1]) = isForward ? (row[k], row[k + 1]) : (row[k + 1], row[k]);
                    triangles[to + 2] = opposite;
                    Note(to);
                }
            }
        }
        builder.WriteTo(skin, triangles);
        return [.. at.Select(v => v.ToArray())];

        void Note(int t)
        {
            for (var k = 0; k < 3; k++)
            {
                var (a, b) = (triangles[t + k], triangles[t + (k + 1) % 3]);
                if (onEdge.Contains(a) && onEdge.Contains(b)) along[(a, b)] = t;
            }
        }
    }

    /// <summary>The two edges now have the same points. Give the vertices there the same place, normal and joints too.</summary>
    static void Weld(Skin body, int[][] onBody, Skin part, int[][] onPart, Vector3[] target)
    {
        for (var i = 0; i < target.Length; i++)
        {
            List<(Skin Skin, int Vertex, int Copies)> here =
                [.. onBody[i].Select(v => (body, v, onBody[i].Length)), .. onPart[i].Select(v => (part, v, onPart[i].Length))];
            if (here.Count == 0) continue;
            var normal = Normal(body, onBody[i]) + Normal(part, onPart[i]);
            normal = normal.Length() > 0.0001f ? Vector3.Normalize(normal) : here[0].Skin.Normals[here[0].Vertex];
            var influences = SkinBuilder.Strongest(from h in here from k in Enumerable.Range(h.Vertex * 4, 4)
                                                   select new Influence(h.Skin.Joints[k], h.Skin.Weights[k] / h.Copies));
            foreach (var (skin, v, _) in here)
            {
                (skin.Positions[v], skin.Normals[v]) = (target[i], normal);
                for (var k = 0; k < 4; k++) (skin.Joints[v * 4 + k], skin.Weights[v * 4 + k]) = (influences[k].Joint, influences[k].Weight);
            }
        }

        static Vector3 Normal(Skin skin, int[] vertices)
        {
            var sum = vertices.Aggregate(Vector3.Zero, (s, v) => s + skin.Normals[v]);
            return sum.Length() > 0.0001f ? Vector3.Normalize(sum) : Vector3.Zero;
        }
    }

    static void MarkSeam(Skin skin, Vector3[] join, float reach) => Parallel.For(0, skin.Count, v =>
    {
        var away = Ring.NearestSquared(join, skin.Positions[v]);
        if (away < reach * reach) skin.Seam[v] = Math.Max(skin.Seam[v], Fade(MathF.Sqrt(away) / reach));
    });
}
