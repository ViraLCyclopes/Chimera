using Chimera.App;
using Chimera.Core.Animation;
using Chimera.Core.Hybrids;
using Chimera.Core.Library;

namespace Chimera.Core.Tests;

/// <summary>The bar under the 3D view.</summary>
public class AnimationModelTests(AnimatedHybrid hybrid) : IClassFixture<AnimatedHybrid>
{
    sealed class NoDialogs : IDialogs
    {
        public string? AskOpen() => null;
        public string? AskSave(string name) => null;
        public bool MayDiscard(string name) => true;
    }

    async Task<(HybridEditor, AnimationModel)> Opened(string python = "python")
    {
        var editor = new HybridEditor(new(Places.Library), new NoDialogs());
        var animation = new AnimationModel(editor, () => hybrid.Reader(python), Places.Decoder);
        await editor.Reload();
        editor.Open(Path.Combine(AppContext.BaseDirectory, "new_hybrid.hybrid.json"));
        await editor.Settled;
        await animation.Settled;
        return (editor, animation);
    }

    [Fact]
    public Task A_hybrid_that_is_opened_stands_there_breathing() => WindowThread.Run(async () =>
    {
        var (_, animation) = await Opened();
        Assert.Null(animation.Status);
        Assert.Equal("standidle01", animation.Playing?.Clip.Name);
        Assert.Equal("Stand idle 1", animation.Selected?.Name);
        Assert.Equal(hybrid.Clips.Clips.Count, animation.Choices.Count);
        Assert.Equal("Resting", animation.Choices[0].From);
    });

    [Fact]
    public Task What_was_chosen_stays_when_the_hybrid_changes() => WindowThread.Run(async () =>
    {
        var (editor, animation) = await Opened();
        animation.Selected = animation.Choices.Single(c => c.Clip.Name == "walk");
        await animation.Settled;
        Assert.Equal("walk", animation.Playing?.Clip.Name);
        editor.Parts[0].From = null;
        await editor.Settled;
        await animation.Settled;
        Assert.Equal("walk", animation.Playing?.Clip.Name);
        editor.Sex = Sex.Male;                      // the same body for both
        await editor.Settled;
        await animation.Settled;
        Assert.Equal("walk", animation.Playing?.Clip.Name);
    });

    [Fact]
    public Task Without_an_animation_it_takes_its_default_pose() => WindowThread.Run(async () =>
    {
        var (_, animation) = await Opened();
        animation.PauseCommand.Execute(null);
        Assert.True(animation.IsPaused);
        animation.Selected = null;
        await animation.Settled;
        Assert.Null(animation.Playing);
        Assert.False(animation.IsPaused);
    });

    [Fact]
    public Task A_body_that_can_not_be_read_says_why_and_is_still_shown() => WindowThread.Run(async () =>
    {
        var (editor, animation) = await Opened("no such program");
        editor.Body = editor.Dinosaurs.First(d => d.Name == "Albertosaurus");
        await editor.Settled;
        await animation.Settled;
        Assert.NotNull(editor.Shown);
        Assert.StartsWith("The animations couldn't be read.", animation.Status);
        Assert.Empty(animation.Choices);
    });
}
