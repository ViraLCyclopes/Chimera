using System.Numerics;
using Chimera.Core.Models;

namespace Chimera.Core.Animation;

/// <summary>An animation with the skeleton it was made for.</summary>
public sealed record PlayedClip(Clip Clip, Skeleton Owner, Motion Motion);

/// <summary>Plays animations on a body, one after another without a jump in between. Without an animation it stands in its default pose.</summary>
public sealed class Player
{
    const float FadeSeconds = 0.25f;

    /// <summary>After a pause of the whole program, the animation goes on where it was.</summary>
    const float LongestStep = 0.1f;

    /// <summary>From the game's space, where Y is up, to that of the pieces.</summary>
    static readonly Matrix4x4 ToPieces = new(-1, 0, 0, 0, 0, 0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1);
    static readonly Matrix4x4 FromPieces = Matrix4x4.Transpose(ToPieces);

    Skeleton? body;
    PlayedClip? clip;
    Poser? poser;
    JointPose[] pose = [], before = [];
    Matrix4x4[] fromRest = [], places = [];
    float time, faded = FadeSeconds;
    bool changed;

    public bool IsPaused { get; set; }

    /// <summary>For every joint of the body, how what follows it moves away from the default pose.</summary>
    public Matrix4x4[] Joints { get; private set; } = [];

    /// <summary>Another body, or the same after a change.</summary>
    public void Show(Skeleton? newBody)
    {
        if (newBody == body) return;
        body = newBody;
        var rest = body?.Rest ?? [];
        (pose, before, places, Joints) = ([.. rest.Select(JointPose.Of)], new JointPose[rest.Length], new Matrix4x4[rest.Length], new Matrix4x4[rest.Length]);
        Place();
        fromRest = [.. places.Select(p => FromPieces * (Matrix4x4.Invert(p, out var back) ? back : Matrix4x4.Identity))];
        (faded, changed) = (FadeSeconds, true);
        poser = Follow();
    }

    /// <summary>Another animation, or null for the default pose.</summary>
    public void Play(PlayedClip? newClip)
    {
        if (newClip == clip) return;
        pose.CopyTo(before, 0);
        (clip, time, faded, changed) = (newClip, 0, 0, true);
        poser = Follow();
    }

    Poser? Follow() => body is null || clip is null ? null : new(body, clip.Owner, clip.Motion);

    /// <summary>Goes on for this long. False if nothing moved, so that nothing has to be drawn.</summary>
    public bool Step(float seconds)
    {
        seconds = Math.Clamp(seconds, 0, LongestStep);
        var isFading = faded < FadeSeconds;
        if (body is null || !changed && !isFading && (poser is null || IsPaused)) return false;
        if (poser is not null && !IsPaused && !changed && clip!.Motion.Seconds > 0) time = (time + seconds) % clip.Motion.Seconds;
        if (poser is not null) poser.Pose(time, pose);
        else for (var i = 0; i < pose.Length; i++) pose[i] = JointPose.Of(body.Rest[i]);
        if (isFading)
        {
            if (!changed) faded += seconds;
            for (var i = 0; i < pose.Length && faded < FadeSeconds; i++) pose[i] = JointPose.Between(before[i], pose[i], faded / FadeSeconds);
        }
        changed = false;
        Place();
        for (var i = 0; i < places.Length; i++) Joints[i] = fromRest[i] * places[i] * ToPieces;
        return true;
    }

    void Place()
    {
        for (var i = 0; i < pose.Length; i++) places[i] = body!.Parents[i] < 0 ? pose[i].ToMatrix() : pose[i].ToMatrix() * places[body.Parents[i]];
    }
}
