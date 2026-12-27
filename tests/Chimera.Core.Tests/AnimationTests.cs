using System.Numerics;
using Chimera.Core.Animation;
using Chimera.Core.Hybrids;
using Chimera.Core.Library;
using Chimera.Core.Models;

namespace Chimera.Core.Tests;

/// <summary>A hybrid and the animations of its body, read from the game once for all tests here.</summary>
public sealed class AnimatedHybrid : IAsyncLifetime
{
    public string Folder { get; } = Directory.CreateTempSubdirectory("chimera_clips_").FullName;
    public string ModelId { get; private set; } = "";
    public Skeleton Body { get; private set; } = null!;
    public BodyClips Clips { get; private set; } = null!;

    public AnimationReader Reader(string python = "python") => new(Folder, Places.AnimationReader with { Python = python }, GameFolder.DataOf(GameFolder.Find()!));

    public PlayedClip Clip(string name)
    {
        var clip = Clips.Clips.Single(c => c.Name == name);
        return new(clip, Clips.Skeleton, Clips.Unpack(clip, Places.Decoder));
    }

    public async ValueTask InitializeAsync()
    {
        var look = HybridFile.Open(Path.Combine(AppContext.BaseDirectory, "new_hybrid.hybrid.json")).Look;
        var hybrid = new HybridBuilder(new DinosaurLibrary(Places.Library)).Build(look, Sex.Female);
        (ModelId, Body) = (hybrid.Main.Entry.ModelId, hybrid.Body.Skeleton);
        Clips = await Reader().Read(ModelId, CancellationToken.None);
    }

    public ValueTask DisposeAsync()
    {
        Directory.Delete(Folder, true);
        return default;
    }
}

public class AnimationTests(AnimatedHybrid hybrid) : IClassFixture<AnimatedHybrid>
{
    const float Close = 1e-3f;

    [Fact]
    public async Task Animations_are_read_from_the_game_only_once()
    {
        var again = await hybrid.Reader("no such program").Read(hybrid.ModelId, TestContext.Current.CancellationToken);
        Assert.Equal(hybrid.Clips.Clips, again.Clips);
        Assert.True(again.Clips.Count > 50);
    }

    [Fact]
    public async Task They_are_read_again_when_the_game_has_others()
    {
        var other = Path.Combine(hybrid.Folder, "other");
        Directory.CreateDirectory(other);
        var about = await File.ReadAllTextAsync(Path.Combine(hybrid.Folder, hybrid.ModelId.Replace("/", "__"), "clips.json"), TestContext.Current.CancellationToken);
        await File.WriteAllTextAsync(Path.Combine(other, "clips.json"), about.Replace("\"ownerSize\": ", "\"ownerSize\": 1"), TestContext.Current.CancellationToken);
        await Assert.ThrowsAsync<AnimationException>(() => hybrid.Reader("no such program").Read("other", TestContext.Current.CancellationToken));
    }

    [Fact]
    public void Standing_still_nothing_leaves_its_place()
    {
        var player = new Player();
        player.Show(hybrid.Body);
        Assert.True(player.Step(0));
        Assert.All(player.Joints, j => Assert.True(Apart(j, Matrix4x4.Identity) < Close));
        Assert.False(player.Step(0.02f));           // nothing to draw again
    }

    [Fact]
    public void Its_own_joints_turn_as_in_the_animation_and_those_of_new_parts_by_as_much()
    {
        var walk = hybrid.Clip("walk");
        var pose = Pose(walk, 0.4f);
        var checkedOwn = 0;
        var checkedNew = 0;
        for (var i = 0; i < pose.Length; i++)
        {
            var name = hybrid.Body.Names[i];
            var track = walk.Motion.Joints.ToList().IndexOf(name);
            var theirs = Array.IndexOf(walk.Owner.Names, name);
            if (track < 0 || theirs < 0) continue;
            var turn = walk.Motion.At(track, 0.4f, JointPose.Of(walk.Owner.Rest[theirs])).Turn;
            if (!hybrid.Body.FromDonor[i])
            {
                Assert.True(Angle(turn, pose[i].Turn) < 0.1f, name);
                checkedOwn++;
            }
            else if (name.StartsWith("def_"))
            {
                Assert.Equal(Angle(walk.Owner.Rest[theirs].Turn, turn), Angle(hybrid.Body.Rest[i].Turn, pose[i].Turn), 0.2f);
                checkedNew++;
            }
        }
        Assert.True(checkedOwn > 10 && checkedNew > 50, $"{checkedOwn} own, {checkedNew} new");
    }

    [Fact]
    public void It_walks_on_the_spot_with_its_feet_moving()
    {
        var walk = hybrid.Clip("walk");
        var player = new Player();
        player.Show(hybrid.Body);
        player.Play(walk);
        var hips = Array.IndexOf(hybrid.Body.Names, "def_c_hips_joint");
        var foot = Enumerable.Range(0, hybrid.Body.Names.Length).First(i => hybrid.Body.Names[i].StartsWith("def_l_rearFoot") || hybrid.Body.Names[i].StartsWith("def_l_rearToe"));
        var start = Standing(hybrid.Body)[foot];
        var (hipsWent, footWent) = (0f, 0f);
        for (var t = 0f; t < walk.Motion.Seconds; t += 0.05f)
        {
            Assert.True(player.Step(0.05f));
            hipsWent = Math.Max(hipsWent, Vector3.Distance(Vector3.Transform(Standing(hybrid.Body)[hips], player.Joints[hips]), Standing(hybrid.Body)[hips]));
            footWent = Math.Max(footWent, Vector3.Distance(Vector3.Transform(start, player.Joints[foot]), start));
        }
        Assert.InRange(hipsWent, 0, 0.8f);
        Assert.InRange(footWent, 0.2f, 4);
    }

    [Theory]
    [InlineData("walk"), InlineData("standidle01"), InlineData("run")]
    public void The_end_of_every_animation_meets_its_beginning(string name)
    {
        var clip = hybrid.Clip(name);
        var (start, end) = (Pose(clip, 0), Pose(clip, clip.Motion.Seconds));
        for (var i = 0; i < start.Length; i++) Assert.True(JointPose.Alike(start[i], end[i]), hybrid.Body.Names[i]);
    }

    [Fact]
    public void One_that_ends_elsewhere_goes_back_without_a_jump()
    {
        var clip = hybrid.Clip("walktorest");
        var (start, end, almost) = (Pose(clip, 0), Pose(clip, clip.Motion.Seconds), Pose(clip, clip.Motion.Seconds - 0.01f));
        for (var i = 0; i < start.Length; i++)
        {
            Assert.True(JointPose.Alike(start[i], end[i]));
            Assert.True(Angle(almost[i].Turn, end[i].Turn) < 6, hybrid.Body.Names[i]);
        }
    }

    [Fact]
    public void Switching_starts_from_where_the_body_is()
    {
        var player = new Player();
        player.Show(hybrid.Body);
        player.Play(hybrid.Clip("run"));
        for (var i = 0; i < 12; i++) player.Step(0.05f);
        Matrix4x4[] running = [.. player.Joints];
        player.Play(null);
        player.Step(0.02f);
        Assert.True(Furthest(player.Joints, running) < Close);
        player.Step(0.1f);
        Assert.True(Furthest(player.Joints, running) > 0.05f);
        for (var i = 0; i < 5; i++) player.Step(0.1f);
        Assert.All(player.Joints, j => Assert.True(Apart(j, Matrix4x4.Identity) < Close));
        Assert.False(player.Step(0.02f));
    }

    [Fact]
    public void Paused_it_stays_as_it_is()
    {
        var player = new Player();
        player.Show(hybrid.Body);
        player.Play(hybrid.Clip("walk"));
        for (var i = 0; i < 12; i++) player.Step(0.05f);
        Matrix4x4[] then = [.. player.Joints];
        player.IsPaused = true;
        Assert.False(player.Step(0.05f));
        player.Show(hybrid.Body with { Rest = [.. hybrid.Body.Rest] });         // a slider was moved
        Assert.True(player.Step(0.05f));
        Assert.True(Furthest(player.Joints, then) < Close);
    }

    JointPose[] Pose(PlayedClip clip, float seconds)
    {
        var pose = new JointPose[hybrid.Body.Names.Length];
        new Poser(hybrid.Body, clip.Owner, clip.Motion).Pose(seconds, pose);
        return pose;
    }

    /// <summary>Where the joints are in the default pose, in the space of the pieces.</summary>
    static Vector3[] Standing(Skeleton body)
    {
        var places = new Matrix4x4[body.Names.Length];
        for (var i = 0; i < places.Length; i++)
            places[i] = body.Parents[i] < 0 ? JointPose.Of(body.Rest[i]).ToMatrix() : JointPose.Of(body.Rest[i]).ToMatrix() * places[body.Parents[i]];
        return [.. places.Select(p => new Vector3(-p.M41, -p.M43, p.M42))];
    }

    static float Angle(Quaternion a, Quaternion b) => 2 * MathF.Acos(Math.Min(1, MathF.Abs(Quaternion.Dot(Quaternion.Normalize(a), Quaternion.Normalize(b))))) * 180 / MathF.PI;

    static float Furthest(Matrix4x4[] a, Matrix4x4[] b) => a.Zip(b, Apart).Max();

    static float Apart(Matrix4x4 a, Matrix4x4 b)
    {
        var d = a - b;
        return Enumerable.Range(0, 16).Max(i => MathF.Abs(d[i / 4, i % 4]));
    }
}
