using System.Numerics;
using Chimera.Core.Models;

namespace Chimera.Core.Animation;

/// <summary>
/// Lets a body move like the dinosaur an animation was made for. Joints belong together by name. The body's own joints turn exactly as in the animation;
/// those of parts from other dinosaurs, which stand differently, turn as far from their own default pose as the animation goes from its dinosaur's.
/// </summary>
public sealed class Poser
{
    /// <summary>An animation that doesn't end the way it began goes back to its beginning in this time.</summary>
    const float ReturnSeconds = 0.25f;

    /// <param name="Track">Of the animation; -1 if it leaves this joint as it is.</param>
    /// <param name="Reach">How long the body is here, compared to the animation's dinosaur.</param>
    readonly record struct Link(int Track, JointPose Theirs, float Reach);

    readonly Skeleton body;
    readonly Motion motion;
    readonly Link?[] links;
    readonly JointPose[] first;
    readonly float returning;

    public Poser(Skeleton body, Skeleton owner, Motion motion)
    {
        (this.body, this.motion) = (body, motion);
        var (joints, tracks) = (Places(owner.Names), Places(motion.Joints));
        links = [.. body.Names.Select((name, i) => (!body.FromDonor[i] || name.StartsWith("def_")) && joints.TryGetValue(name, out var j)
            ? new Link(tracks.GetValueOrDefault(name, -1), JointPose.Of(owner.Rest[j]), Reach(body.Rest[i].Place.Length(), owner.Rest[j].Place.Length())) : (Link?)null)];

        var last = new JointPose[links.Length];
        Follow(0, first = new JointPose[links.Length]);
        Follow(motion.Seconds, last);
        if (first.Where((pose, i) => !JointPose.Alike(pose, last[i])).Any()) returning = Math.Min(ReturnSeconds, motion.Seconds / 2);
    }

    /// <summary>How every joint of the body sits at a time of the animation.</summary>
    public void Pose(float seconds, JointPose[] into)
    {
        seconds = Math.Clamp(seconds, 0, motion.Seconds);
        Follow(seconds, into);
        var since = seconds - (motion.Seconds - returning);
        if (returning <= 0 || since <= 0) return;
        var t = since / returning;
        for (var i = 0; i < into.Length; i++) into[i] = JointPose.Between(into[i], first[i], t * t * (3 - 2 * t));
    }

    void Follow(float seconds, JointPose[] into)
    {
        for (var i = 0; i < links.Length; i++)
        {
            var mine = into[i] = JointPose.Of(body.Rest[i]);
            if (links[i] is not { } link) continue;
            var now = link.Track < 0 ? link.Theirs : motion.At(link.Track, seconds, link.Theirs);
            var moved = (now.Place - link.Theirs.Place) * link.Reach;
            if (body.Parents[i] < 0) moved = new(0, moved.Y, 0);            // it may go up and down, but stays where it is
            into[i] = new(body.FromDonor[i] ? Quaternion.Normalize(now.Turn * Quaternion.Inverse(link.Theirs.Turn) * mine.Turn) : now.Turn, mine.Place + moved, now.Size);
        }
    }

    static float Reach(float mine, float theirs) => theirs < 0.001f ? 1 : mine / theirs;

    static Dictionary<string, int> Places(IReadOnlyList<string> names)
    {
        var places = new Dictionary<string, int>();
        for (var i = 0; i < names.Count; i++) places.TryAdd(names[i], i);
        return places;
    }
}
