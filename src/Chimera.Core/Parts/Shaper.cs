using System.Numerics;
using Chimera.Core.Library;
using Chimera.Core.Models;

namespace Chimera.Core.Parts;

/// <summary>Changes the size, length and thickness of a body's parts, and stands it back on the ground afterwards.</summary>
sealed class Shaper
{
    /// <summary>Arms this close to the ground are front legs. Relative to the animal's height.</summary>
    const float NearGround = 0.03f;

    /// <summary>The furthest the body tilts to get all feet on the ground.</summary>
    const float MostTilt = MathF.PI / 6;

    const int MostRounds = 6;

    /// <summary>How everything on one joint is stretched: along the bone, and across it.</summary>
    readonly record struct Pull(Vector3 From, Vector3 To, Vector3 Direction, float Along, float Across)
    {
        public Movement Move(Vector3 p)
        {
            var (offset, step) = (p - From, To - From);
            var (far, stepFar) = (Vector3.Dot(offset, Direction), Vector3.Dot(step, Direction));
            return new(Direction * (far * (Along - 1) + stepFar), (offset - Direction * far) * (Across - 1) + step - Direction * stepFar);
        }

        public Vector3 Shift(Vector3 p)
        {
            var (along, across) = Move(p);
            return along + across;
        }

        public Vector3 TurnNormal(Vector3 normal)
        {
            var straight = Vector3.Dot(normal, Direction) * Direction;
            return straight / Along + (normal - straight) / Across;
        }
    }

    readonly record struct Movement(Vector3 Along, Vector3 Across);

    /// <summary>Where a part begins: the ring where it was sewn on, or where it would be cut off.</summary>
    /// <param name="InSkin">Which vertices of the skin belong to the part.</param>
    /// <param name="InLoose">Which vertices of the loose pieces do.</param>
    sealed record Beginning(Vector3[] Line, bool[] InSkin, bool[] InLoose)
    {
        readonly float reach = Line.Max(p => Vector3.Distance(p, Ring.Centre(Line)));

        public Vector3 Centre { get; } = Ring.Centre(Line);
        public float Radius { get; } = Math.Max(Ring.Radius(Line), 1e-6f);

        /// <summary>How far a place is from the ring, in radiuses, but no more than this.</summary>
        public float Away(Vector3 p, float most) => Vector3.Distance(p, Centre) >= reach + Radius * most ? most
            : Math.Min(MathF.Sqrt(Ring.NearestSquared(Line, p)) / Radius, most);
    }

    /// <summary>Another part that hangs on the one being stretched. It is carried along without being changed itself.</summary>
    sealed record Hanging(Beginning Beginning, JointSet Joints, Vector3 Direction, Vector3 Shift);

    sealed record Sewn(BodyPart Part, int Side, int[] Vertices);

    readonly JoinedBody body;
    readonly BodyPlan plan;
    readonly PlacedJoints joints;
    readonly Skin skin;
    readonly Skin? loose;
    readonly List<Piece> skinPieces, loosePieces;
    readonly List<Sewn> seams;

    public Shaper(JoinedBody body, BodyPlan plan)
    {
        (this.body, this.plan, joints) = (body, plan, new(body.Skeleton));
        skinPieces = [.. body.Pieces.Where(p => p.IsSkin)];
        loosePieces = [.. body.Pieces.Where(p => !p.IsSkin && p.Triangles.Length > 0)];
        skin = Whole(skinPieces) ?? throw new CannotJoinException("The body has no skin.");
        loose = Whole(loosePieces);

        var at = new Dictionary<Vector3, int>();
        for (var v = 0; v < skin.Count; v++) at.TryAdd(skin.Positions[v], v);
        seams = [.. body.Seams.Select(s => new Sewn(s.Part, s.Side, [.. s.Points.Where(at.ContainsKey).Select(p => at[p])]))];

        Skin? Whole(List<Piece> pieces) => pieces.Count == 0 ? null : Skin.Merge([.. pieces.Select(p => Skin.Of(p, joints.Names.Count))]);
    }

    IEnumerable<Skin> Skins => loose is null ? [skin] : [skin, loose];

    public JoinedBody Result(IReadOnlyDictionary<BodyPart, string> problems)
    {
        var done = new Dictionary<Piece, Piece>(ReferenceEqualityComparer.Instance);
        Take(skin, skinPieces);
        if (loose is not null) Take(loose, loosePieces);
        return body with
        {
            Pieces = [.. body.Pieces.Select(p => done.GetValueOrDefault(p, p))], Skeleton = joints.ToSkeleton(), Problems = problems,
            Seams = [.. seams.Select(s => new Seam(s.Part, s.Side, [.. s.Vertices.Select(v => skin.Positions[v])]))],
        };

        void Take(Skin whole, List<Piece> pieces)
        {
            var start = 0;
            foreach (var piece in pieces)
            {
                var end = start + piece.Positions.Length;
                done[piece] = piece with { Positions = whole.Positions[start..end], Normals = whole.Normals[start..end] };
                start = end;
            }
        }
    }

    public void Stretch(BodyPart part, PartShape shape) => Stretch(part, _ => shape, null);

    /// <param name="shape">The shape to give it, once it is known where the part begins.</param>
    /// <param name="only">Stretch in this direction instead of along the bones.</param>
    void Stretch(BodyPart part, Func<Beginning, PartShape> shape, Vector3? only)
    {
        // Measure both sides before changing either.
        foreach (var run in plan.Roots(part).Select((_, side) => Prepare(part, side, shape, only)).ToList()) run();
    }

    Action Prepare(BodyPart part, int side, Func<Beginning, PartShape> chooseShape, Vector3? only)
    {
        var (own, root) = (plan.Joints(part, side), plan.Roots(part)[side]);
        var hanging = (from p in BodyParts.All where plan.HangsOn(p) == part
                       from s in Enumerable.Range(0, plan.Roots(p).Count) where own.Contains(joints.Parents[plan.Roots(p)[s]])
                       select (Root: plan.Roots(p)[s], Joints: plan.Joints(p, s), Beginning: Find(p, s, plan.Joints(p, s)))).ToList();
        var region = own.With(hanging.Select(h => h.Joints));
        var beginning = Find(part, side, region);
        var shape = chooseShape(beginning);
        Vector3[] inside = [.. skin.Positions.Where((_, v) => beginning.InSkin[v])];

        // The new thickness comes in gradually. If the part is too short for that, it gets less thick.
        var half = (hanging.Count > 0 ? hanging.Max(h => Vector3.Distance(h.Beginning.Centre, beginning.Centre))
            : inside.Length > 0 ? inside.Max(p => Vector3.Distance(p, beginning.Centre)) : 0) / beginning.Radius / 2;
        var needed = 1.5f * Math.Abs(shape.Across - 1) / shape.Along;
        var room = Math.Clamp(needed, 1, Math.Max(half, 1));
        var across = hanging.Count > 0 && needed > half ? 1 + (shape.Across - 1) * half / needed : shape.Across;

        var ahead = only ?? Direction(beginning.Centre, inside.Length > 0 ? Ring.Centre(inside) : joints.Places[root], Vector3.UnitZ);
        var pulls = Pulls(own, root, only is not null || part == BodyPart.Head ? [] : MainBones(region, root, beginning.Radius),
            new(beginning.Centre, beginning.Centre, ahead, shape.Along, across));
        List<Hanging> ends = [.. hanging.Select(h =>
            new Hanging(h.Beginning, h.Joints, pulls[joints.Parents[h.Root]].Direction, pulls[joints.Parents[h.Root]].Shift(h.Beginning.Centre)))];

        return () =>
        {
            foreach (var (i, place) in own.Where(i => i != root).Select(i =>
                (i, joints.Places[i] + Blend(joints.Places[i], pulls[joints.Parents[i]].Move(joints.Places[i])))).ToList()) joints.Places[i] = place;
            foreach (var end in ends)
                foreach (var i in end.Joints) joints.Places[i] += end.Shift;
            MovePoints(skin, b => b.InSkin);
            if (loose is not null) MovePoints(loose, b => b.InLoose);
        };

        // The full movement, fading in from where the part begins and out to where another part hangs.
        Vector3 Blend(Vector3 p, Movement by)
        {
            var away = beginning.Away(p, room);
            var shift = by.Along * Quick(away) + by.Across * Soft(away / room);
            foreach (var end in ends)
            {
                away = end.Beginning.Away(p, room);
                var extra = shift - end.Shift;
                var straight = Vector3.Dot(extra, end.Direction) * end.Direction;
                shift = end.Shift + straight * Quick(away) + (extra - straight) * Soft(away / room);
            }
            return shift;
        }

        void MovePoints(Skin piece, Func<Beginning, bool[]> membersOf)
        {
            var members = membersOf(beginning);
            bool[][] onEnd = [.. ends.Select(e => membersOf(e.Beginning))];
            var points = new WeldedPoints(piece.Positions);
            var shifts = new Vector3?[points.Count];        // by point, so that UV seams don't open
            for (var v = 0; v < piece.Count; v++)
            {
                if (!members[v]) continue;
                ref var shift = ref shifts[points.Of(v)];
                var end = Array.FindIndex(onEnd, m => m[v]);
                if (end >= 0)
                {
                    shift ??= ends[end].Shift;
                    continue;
                }
                var p = points.Places[points.Of(v)];
                var (movement, normal) = Mixed(piece, v, p);
                shift ??= Blend(p, movement);
                var near = beginning.Away(p, room);
                foreach (var other in ends) near = Math.Min(near, other.Beginning.Away(p, room));
                normal = Vector3.Lerp(piece.Normals[v], normal, near / room);
                if (normal.Length() > 1e-6f) piece.Normals[v] = Vector3.Normalize(normal);
            }
            for (var v = 0; v < piece.Count; v++)
                if (shifts[points.Of(v)] is { } by) piece.Positions[v] = points.Places[points.Of(v)] + by;
        }

        // A vertex moves as all its joints together want it to.
        (Movement, Vector3 Normal) Mixed(Skin piece, int v, Vector3 p)
        {
            Vector3 along = default, across = default, normal = default;
            var total = 0f;
            for (var k = v * 4; k < v * 4 + 4; k++)
                if (piece.Weights[k] > 0 && pulls.TryGetValue(piece.Joints[k], out var pull)) Add(pull, piece.Weights[k]);
            if (total == 0) Add(pulls[root], 1);
            return (new(along / total, across / total), normal / total);

            void Add(Pull pull, float weight)
            {
                var by = pull.Move(p);
                along += by.Along * weight;
                across += by.Across * weight;
                normal += pull.TurnNormal(piece.Normals[v]) * weight;
                total += weight;
            }
        }
    }

    /// <summary>For each joint, which of its children the bone runs on to: the one that carries the most skin.</summary>
    Dictionary<int, int> MainBones(JointSet region, int root, float size)
    {
        var carries = new float[joints.Names.Count];
        for (var k = 0; k < skin.Joints.Length; k++) carries[skin.Joints[k]] += skin.Weights[k];
        for (var i = carries.Length - 1; i > 0; i--)
            if (joints.Parents[i] >= 0) carries[joints.Parents[i]] += carries[i];

        var next = new Dictionary<int, int>();
        foreach (var i in region.Where(i => i != root && carries[i] > 0))
        {
            var parent = joints.Parents[i];
            if (Vector3.Distance(joints.Places[i], joints.Places[parent]) > size * 0.05f && (!next.TryGetValue(parent, out var other) || carries[i] > carries[other]))
                next[parent] = i;
        }
        return next;
    }

    /// <summary>How each joint of a part is pulled. Joints without a next bone move with the one above them.</summary>
    Dictionary<int, Pull> Pulls(JointSet own, int root, Dictionary<int, int> nextBone, Pull first)
    {
        var pulls = new Dictionary<int, Pull>();
        foreach (var i in own)
        {
            var here = joints.Places[i];
            var above = i == root ? first : pulls[joints.Parents[i]];
            pulls[i] = !nextBone.TryGetValue(i, out var next) ? above
                : i == root ? first with { Direction = Direction(here, joints.Places[next], first.Direction) }
                : above with { From = here, To = here + above.Shift(here), Direction = Direction(here, joints.Places[next], above.Direction) };
        }
        return pulls;
    }

    Beginning Find(BodyPart part, int side, JointSet region)
    {
        var inLoose = loose is null ? [] : ByIsland(loose, region, []);
        if (seams.Find(s => s.Part == part && s.Side == side) is { Vertices.Length: > 2 } sewn)
            return new([.. sewn.Vertices.Select(v => skin.Positions[v])], ByIsland(skin, region, sewn.Vertices), inLoose);
        var (line, inSkin) = Cutter.FindLine(skin, region);
        return new(line, inSkin, inLoose);
    }

    /// <summary>Which vertices belong to a part, decided for everything that hangs together at once. The seam itself separates.</summary>
    static bool[] ByIsland(Skin piece, JointSet region, int[] seam)
    {
        var points = new WeldedPoints(piece.Positions);
        var isSeam = new bool[points.Count];
        foreach (var v in seam) isSeam[points.Of(v)] = true;
        var islands = new Groups(points.Count);
        foreach (var t in points.Triangles(piece.Triangles))
            for (var k = 0; k < 3; k++)
                if (!isSeam[t.Point(k)] && !isSeam[t.Point((k + 1) % 3)]) islands.Join(t.Point(k), t.Point((k + 1) % 3));

        var (share, count) = (new double[points.Count], new int[points.Count]);
        for (var v = 0; v < piece.Count; v++)
        {
            var island = islands.Of(points.Of(v));
            for (var k = v * 4; k < v * 4 + 4; k++)
                if (region.Contains(piece.Joints[k])) share[island] += piece.Weights[k];
            count[island]++;
        }
        return [.. Enumerable.Range(0, piece.Count).Select(v =>
        {
            var island = islands.Of(points.Of(v));
            return !isSeam[points.Of(v)] && share[island] >= count[island] * 0.5;
        })];
    }

    /// <summary>Puts the feet back on the ground. If front and back legs changed differently, the body tilts a little and the shorter pair grows.</summary>
    public void Stand(Dinosaur main)
    {
        List<Skin> before = [.. main.Pieces.Where(p => p.Triangles.Length > 0).Select(p => Skin.Of(p, main.Skeleton.Names.Length))];
        if (Lowest(before, main.Plan, BodyPart.Legs) is not { } ground || Lowest(Skins, plan, BodyPart.Legs) is not { } feet) return;
        var hips = Middle(BodyPart.Legs);
        var (tilt, up) = (Quaternion.Identity, ground - feet);
        var height = before.Max(s => s.Positions.Max(p => p.Z)) - before.Min(s => s.Positions.Min(p => p.Z));
        if (Lowest(before, main.Plan, BodyPart.Arms) is { } front && Math.Abs(front - ground) <= NearGround * height
            && Lowest(Skins, plan, BodyPart.Arms) is { } hands)
            (tilt, up) = Level(ground, feet, front, hands, Middle(BodyPart.Arms) - hips);
        MoveAll(hips, tilt, up);

        Vector3 Middle(BodyPart part) => (joints.Places[plan.Roots(part)[0]] + joints.Places[plan.Roots(part)[1]]) / 2;
    }

    /// <summary>Finds the tilt and the height at which all four feet are on the ground, making legs longer where tilting isn't enough.</summary>
    /// <param name="spine">From the hips to the shoulders.</param>
    (Quaternion Tilt, float Up) Level(float ground, float feet, float front, float hands, Vector3 spine)
    {
        var up = ground - feet;
        var length = MathF.Sqrt(spine.Y * spine.Y + spine.Z * spine.Z);
        if (!(length > 1e-5f)) return (Quaternion.Identity, up);
        var slope = MathF.Atan2(spine.Z, -spine.Y);
        for (var round = 0; ; round++)
        {
            var angle = MathF.Asin(Math.Clamp((spine.Z + front - hands - up) / length, -1, 1));
            angle = Math.Clamp(angle, slope - MostTilt, slope + MostTilt);
            var tilt = Quaternion.CreateFromAxisAngle(Vector3.UnitX, slope - angle);
            var gap = hands + up + length * MathF.Sin(angle) - spine.Z - front;     // how far the front feet are off the ground
            if (round == MostRounds || Math.Abs(gap) <= length * 0.001f) return (tilt, up);

            var (part, lowest) = gap > 0 ? (BodyPart.Arms, hands) : (BodyPart.Legs, feet);
            Stretch(part, b => new(1, 1 + Math.Abs(gap) / Math.Max(b.Centre.Z - lowest, b.Radius), 1), -Vector3.UnitZ);
            if (Lowest(Skins, plan, part) is not { } now) return (tilt, up);
            if (gap > 0) hands = now;
            else (feet, up) = (now, ground - now);
        }
    }

    /// <summary>Tilts the body around the hips and lifts it. The parts on it move along but stay upright.</summary>
    void MoveAll(Vector3 hips, Quaternion tilt, float up)
    {
        var carried = new Vector3?[joints.Names.Count];     // how far each joint of a part moves; null on the body itself
        foreach (var i in BodyParts.All.Where(p => plan.HangsOn(p) is null).SelectMany(plan.Roots)) carried[i] = Turned(joints.Places[i]) - joints.Places[i];
        for (var i = 0; i < carried.Length; i++)
            if (joints.Parents[i] >= 0) carried[i] = carried[joints.Parents[i]] ?? carried[i];

        foreach (var piece in Skins)
        {
            var points = new WeldedPoints(piece.Positions);
            var places = new Vector3?[points.Count];
            for (var v = 0; v < piece.Count; v++)
            {
                var p = points.Places[points.Of(v)];
                var (place, normal) = (Vector3.Zero, Vector3.Zero);
                for (var k = v * 4; k < v * 4 + 4; k++)
                {
                    var shift = carried[piece.Joints[k]];
                    place += (shift is { } by ? p + by : Turned(p)) * piece.Weights[k];
                    normal += (shift is null ? Vector3.Transform(piece.Normals[v], tilt) : piece.Normals[v]) * piece.Weights[k];
                }
                piece.Positions[v] = places[points.Of(v)] ??= place;
                if (normal.Length() > 1e-6f) piece.Normals[v] = Vector3.Normalize(normal);
            }
        }
        var turn = PlacedJoints.ToGame(tilt);
        for (var i = 0; i < carried.Length; i++)
        {
            if (carried[i] is { } by) joints.Places[i] += by;
            else (joints.Places[i], joints.Turns[i]) = (Turned(joints.Places[i]), turn * joints.Turns[i]);
            var parent = joints.Parents[i];
            if (!tilt.IsIdentity && (parent < 0 || (carried[i] is not null && carried[parent] is null))) joints.FromDonor[i] = true;
        }

        Vector3 Turned(Vector3 p) => hips + Vector3.Transform(p - hips, tilt) + Vector3.UnitZ * up;
    }

    /// <summary>The lowest point of the skin that follows a part almost entirely. Null if there is none.</summary>
    static float? Lowest(IEnumerable<Skin> skins, BodyPlan plan, BodyPart part)
    {
        var own = plan.Joints(part);
        float? lowest = null;
        foreach (var skin in skins)
            for (var v = 0; v < skin.Count; v++)
                if (!(skin.Positions[v].Z >= lowest) && skin.ShareOf(v, own) > 0.95f) lowest = skin.Positions[v].Z;
        return lowest;
    }

    static Vector3 Direction(Vector3 from, Vector3 to, Vector3 otherwise) => Vector3.Distance(from, to) > 1e-5f ? Vector3.Normalize(to - from) : otherwise;

    /// <summary>From 0 to 1, fast at first.</summary>
    static float Quick(float t) => t >= 1 ? 1 : 1 - (1 - t) * (1 - t) * (1 - t);

    /// <summary>From 0 to 1, level at both ends.</summary>
    static float Soft(float t) => t >= 1 ? 1 : t * t * (3 - 2 * t);
}
