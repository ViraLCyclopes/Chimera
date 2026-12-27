using System.Numerics;
using Chimera.Core.Library;
using Chimera.Core.Models;

namespace Chimera.Core.Parts;

/// <summary>Where a part was sewn on.</summary>
public sealed record Seam(BodyPart Part, int Side, Vector3[] Points);

/// <summary>A hybrid's model. The skin comes first, the body's own before the parts'.</summary>
/// <param name="Sources">The dinosaurs it is made of, the body first. <see cref="Piece.Source"/> counts in here.</param>
/// <param name="Problems">Parts that are still the body's own, and why.</param>
public sealed record JoinedBody(IReadOnlyList<Piece> Pieces, Skeleton Skeleton, IReadOnlyList<string> Sources,
    IReadOnlyDictionary<BodyPart, string> Problems, IReadOnlyList<Seam> Seams);

/// <summary>
/// Puts other dinosaurs' parts on a body: cut the skin where it starts to follow the part's joints,
/// size the new part to fit the hole, and sew the edges together.
/// </summary>
public static class BodyAssembler
{
    /// <summary>A part cut out of its dinosaur, on its way to the new body.</summary>
    /// <param name="On">The part it hangs on; null for the body itself.</param>
    sealed record CutPart(BodyPart Part, int Side, Dinosaur From, Skin Skin, List<LoosePiece> Loose, BodyPart? On)
    {
        /// <summary>The new number of each of its dinosaur's joints; -1 for those that don't come along.</summary>
        public int[] Joints { get; set; } = [];

        public IEnumerable<Skin> Skins => Loose.Select(l => l.Skin).Prepend(Skin);
    }

    /// <summary>Something that is not skin, such as eyes and quills.</summary>
    sealed record LoosePiece(Skin Skin, string Material);

    /// <summary>The body with the donors' parts. A part that can't be joined stays the body's own.</summary>
    public static JoinedBody Join(Dinosaur main, IReadOnlyDictionary<BodyPart, Dinosaur> donors)
    {
        var problems = new Dictionary<BodyPart, string>();
        var wanted = donors.ToDictionary();
        foreach (var part in BodyParts.JoinOrder.Where(p => wanted.TryGetValue(p, out var donor) && !main.Plan.Fits(p, donor.Plan)))
            Refuse(part, "It doesn't fit this body.");
        while (wanted.Count > 0)
        {
            var working = BodyParts.JoinOrder[0];
            try
            {
                return Build(main, wanted, problems, ref working);
            }
            catch (CannotJoinException e)
            {
                Refuse(wanted.ContainsKey(working) ? working : wanted.Keys.First(), e.Message);
            }
        }
        return new(main.Pieces, main.Skeleton, [main.ModelId], problems, []);

        void Refuse(BodyPart part, string why)
        {
            problems[part] = why;
            wanted.Remove(part);
        }
    }

    /// <summary>The joined body with its parts resized.</summary>
    /// <param name="main">The body before anything was exchanged, for how it stands on the ground.</param>
    public static JoinedBody Shape(JoinedBody body, Dinosaur main, IReadOnlyDictionary<BodyPart, PartShape> shapes)
    {
        var plan = new BodyPlan(main.ModelId, body.Skeleton);
        var resized = BodyParts.JoinOrder.Where(p => plan.Has(p) && shapes.TryGetValue(p, out var s) && s.Changes).ToList();
        var mustStand = plan.Kind is BodyKind.TwoLegged or BodyKind.FourLegged && (resized.Exists(p => p.IsLimb()) || body.Seams.Any(s => s.Part.IsLimb()));
        if (resized.Count == 0 && !mustStand) return body;

        var problems = body.Problems.ToDictionary();
        try
        {
            var shaper = new Shaper(body, plan);
            foreach (var part in resized)
                try
                {
                    shaper.Stretch(part, shapes[part]);
                }
                catch (CannotJoinException e)
                {
                    problems[part] = e.Message;
                }
            if (mustStand) shaper.Stand(main);
            return shaper.Result(problems);
        }
        catch (CannotJoinException e)
        {
            foreach (var part in resized) problems[part] = e.Message;
            return body with { Problems = problems };
        }
    }

    /// <param name="working">Set to the part being worked on, so that the right one can be blamed when it fails.</param>
    static JoinedBody Build(Dinosaur main, Dictionary<BodyPart, Dinosaur> donors, Dictionary<BodyPart, string> problems, ref BodyPart working)
    {
        var (body, parts) = CutAll(main, donors, ref working);
        var (joints, kept) = NewSkeleton(main, donors.Keys, parts);

        var named = new Dictionary<string, int>();
        for (var i = 0; i < joints.Names.Count; i++)
            if (joints.Names[i].StartsWith("def_")) named.TryAdd(joints.Names[i], i);

        var stays = new JointSet(kept.Length);
        for (var i = 0; i < kept.Length; i++)
            if (kept[i] >= 0) stays.Add(i);
        var loose = LooseOn(main, stays);
        Follow(loose.Select(l => l.Skin).Prepend(body), kept, main.Skeleton, named);

        var seams = new List<Seam>();
        foreach (var part in parts)
        {
            working = donors.ContainsKey(part.Part) ? part.Part : part.On!.Value;
            Follow(part.Skins, part.Joints, part.From.Skeleton, named);
            var under = part.On is { } on ? parts.First(p => p.Part == on).Skin : body;
            PutInPlace(part, under.Edge(part.Part, part.Side), joints);
            Joiner.Join(under, under.Edge(part.Part, part.Side), part.Skin, part.Skin.Edge(part.Part, part.Side), part.Loose.Select(l => l.Skin));
            seams.Add(new(part.Part, part.Side, under.Edge(part.Part, part.Side).Points));
        }

        string[] sources = [.. parts.Select(p => p.From.ModelId).Prepend(main.ModelId).Distinct()];
        return new(Collect(main, body, loose, parts, sources), joints.ToSkeleton(), sources, problems, seams);
    }

    /// <summary>The body with holes where new parts go, and those parts, in the order they are put on.</summary>
    static (Skin Body, List<CutPart> Parts) CutAll(Dinosaur main, Dictionary<BodyPart, Dinosaur> donors, ref BodyPart working)
    {
        var body = SkinOf(main);
        var parts = new List<CutPart>();
        foreach (var part in BodyParts.JoinOrder.Where(donors.ContainsKey))
        {
            working = part;
            var donor = donors[part];
            BodyPart? on = main.Plan.HangsOn(part) is { } other && donors.ContainsKey(other) ? other : null;
            var hanging = main.Plan.HangingOn(part).ToList();
            var donorHanging = donor.Plan.HangingOn(part).ToList();
            if (hanging.Except(donorHanging).Any()) throw new CannotJoinException("The new part has no place for what hangs on the old one.");
            for (var side = 0; side < main.Plan.Roots(part).Count; side++)
            {
                if (on is null)
                {
                    (body, var old) = Cutter.Cut(body, main.Plan.Region(part, side), part, side);
                    foreach (var kept in hanging.Where(p => !donors.ContainsKey(p)))        // a new neck keeps the old head
                        for (var s = 0; s < main.Plan.Roots(kept).Count; s++)
                        {
                            (old, var piece) = Cutter.Cut(old, main.Plan.Joints(kept, s), kept, s);
                            parts.Add(new(kept, s, main, piece, LooseOn(main, main.Plan.Joints(kept, s)), part));
                        }
                }
                var skin = Cutter.Cut(SkinOf(donor), donor.Plan.Region(part, side), part, side).Part;
                foreach (var extra in donorHanging)
                    for (var s = 0; s < donor.Plan.Roots(extra).Count; s++)
                    {
                        skin = Cutter.Cut(skin, donor.Plan.Joints(extra, s), extra, s).Body;
                        if (!hanging.Contains(extra)) skin.Close(skin.Edges[^1]);
                    }
                parts.Add(new(part, side, donor, skin, LooseOn(donor, donor.Plan.Joints(part, side)), on));
            }
        }
        return (body, [.. parts.OrderBy(p => Array.IndexOf(BodyParts.JoinOrder, p.Part))]);
    }

    /// <summary>The body's joints without the replaced ones, followed by the parts'. Also returns the new numbers of the body's own, -1 if gone.</summary>
    static (PlacedJoints Joints, int[] Kept) NewSkeleton(Dinosaur main, IEnumerable<BodyPart> replaced, List<CutPart> parts)
    {
        var old = new PlacedJoints(main.Skeleton);
        var gone = new JointSet(old.Names.Count).With(replaced.SelectMany(p => main.Plan.Roots(p).Select((_, side) => main.Plan.Region(p, side))));
        var joints = new PlacedJoints();
        var kept = new int[old.Names.Count];
        for (var i = 0; i < kept.Length; i++)
            kept[i] = gone.Contains(i) ? -1 : joints.Add(old.Names[i], old.Parents[i] < 0 ? -1 : kept[old.Parents[i]], old.Turns[i], old.Places[i], old.FromDonor[i]);

        foreach (var part in parts)
        {
            var theirs = new PlacedJoints(part.From.Skeleton);
            var root = part.From.Plan.Roots(part.Part)[part.Side];
            var above = parts.Find(p => p.Part == part.On) is { } on
                ? on.Joints[on.From.Skeleton.Parents[on.From.Plan.Roots(part.Part)[part.Side]]]
                : kept[old.Parents[main.Plan.Roots(part.Part)[part.Side]]];
            part.Joints = new int[theirs.Names.Count];
            Array.Fill(part.Joints, -1);
            foreach (var i in part.From.Plan.Joints(part.Part, part.Side))
                part.Joints[i] = joints.Add(theirs.Names[i], i == root ? above : part.Joints[theirs.Parents[i]], theirs.Turns[i], theirs.Places[i], true);
        }
        return (joints, kept);
    }

    /// <summary>
    /// Lets skin follow the new skeleton. Where a joint didn't come along, its skin goes to the nearest one above it that did,
    /// or that the new skeleton has under the same name.
    /// </summary>
    static void Follow(IEnumerable<Skin> skins, int[] newNumbers, Skeleton from, Dictionary<string, int> named)
    {
        ushort[] to = [.. newNumbers.Select((number, i) =>
        {
            for (var at = i; at >= 0 && number < 0; at = from.Parents[at])
                number = newNumbers[at] >= 0 ? newNumbers[at] : named.GetValueOrDefault(from.Names[at], -1);
            return (ushort)Math.Max(number, 0);
        })];
        foreach (var skin in skins)
            for (var k = 0; k < skin.Joints.Length; k++) skin.Joints[k] = to[skin.Joints[k]];
    }

    /// <summary>Sizes, turns and moves a part with its joints so that it sits on this edge.</summary>
    static void PutInPlace(CutPart part, CutEdge edge, PlacedJoints joints)
    {
        var place = Placement.Between(part.Skin.Edge(part.Part, part.Side).Points, edge.Points, !part.Part.IsLimb());
        foreach (var skin in part.Skins) place.Move(skin);
        var turn = PlacedJoints.ToGame(place.Turn);
        foreach (var i in part.Joints.Where(i => i >= 0))
            (joints.Places[i], joints.Turns[i]) = (place.Apply(joints.Places[i]), turn * joints.Turns[i]);
    }

    /// <summary>One piece for each material of each dinosaur.</summary>
    static List<Piece> Collect(Dinosaur main, Skin body, List<LoosePiece> loose, List<CutPart> parts, string[] sources)
    {
        var all = new List<(int Source, bool IsSkin, string Material, Skin Skin)> { (0, true, SkinPiece(main).Material, body) };
        all.AddRange(loose.Select(l => (0, false, l.Material, l.Skin)));
        foreach (var part in parts)
        {
            var source = Array.IndexOf(sources, part.From.ModelId);
            all.Add((source, true, SkinPiece(part.From).Material, part.Skin));
            all.AddRange(part.Loose.Select(l => (source, false, l.Material, l.Skin)));
        }
        return [.. from piece in all
                   group piece.Skin by (piece.Source, piece.IsSkin, piece.Material) into same
                   orderby !same.Key.IsSkin, same.Key.Source
                   let skin = Skin.Merge([.. same])
                   select new Piece(same.Key.Material, same.Key.IsSkin, skin.Positions, skin.Normals, skin.Uvs, skin.Triangles, skin.Joints, skin.Weights)
                   {
                       Cards = skin.Cards, Source = same.Key.Source, Seam = same.Key.IsSkin ? skin.Seam : null,
                   }];
    }

    static Piece SkinPiece(Dinosaur dinosaur) => dinosaur.Pieces.FirstOrDefault(p => p.IsSkin) ?? throw new CannotJoinException("The body has no skin.");

    static Skin SkinOf(Dinosaur dinosaur) => Skin.Of(SkinPiece(dinosaur), dinosaur.Skeleton.Names.Length);

    /// <summary>The triangles that are not skin and follow these joints for at least half.</summary>
    static List<LoosePiece> LooseOn(Dinosaur dinosaur, JointSet joints)
    {
        var found = new List<LoosePiece>();
        foreach (var piece in dinosaur.Pieces.Where(p => !p.IsSkin && p.Triangles.Length > 0))
        {
            var whole = Skin.Of(piece, dinosaur.Skeleton.Names.Length);
            var mine = new List<int>();
            foreach (var t in whole.Triangles.Chunk(3))
                if (Share(t[0]) + Share(t[1]) + Share(t[2]) >= 1.5f) mine.AddRange(t);
            if (mine.Count > 0) found.Add(new(new SkinBuilder(whole).Take(mine, []), piece.Material));

            float Share(int v) => (float)Enumerable.Range(v * 4, 4).Where(k => joints.Contains(whole.Joints[k])).Sum(k => (double)whole.Weights[k]);
        }
        return found;
    }
}
