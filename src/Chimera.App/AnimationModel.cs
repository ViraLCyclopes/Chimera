using Chimera.Core.Animation;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace Chimera.App;

/// <summary>An animation to choose.</summary>
public sealed record ClipChoice(Clip Clip, string Name, string From) : IChoice;

/// <summary>The bar under the 3D view: what the hybrid does there. It has the animations that its body has in the game.</summary>
public sealed partial class AnimationModel : ObservableObject
{
    /// <summary>What a body does until something else is chosen: the first of these it has.</summary>
    static readonly string[] AtFirst = ["standidle", "swimidle", "surfaceswimidle", "swimforward", "flyhover"];

    readonly HybridEditor editor;
    readonly Func<AnimationReader> reader;
    readonly string decoder;
    CancellationTokenSource? reading;
    BodyClips? clips;
    string? body, chosen;
    bool filling, standsStill;

    public AnimationModel(HybridEditor editor, Func<AnimationReader> reader, string decoder)
    {
        (this.editor, this.reader, this.decoder) = (editor, reader, decoder);
        editor.PropertyChanged += (_, e) =>
        {
            if (e.PropertyName == nameof(editor.Shown) && editor.Shown?.Hybrid.Main.Entry.ModelId != body) Settled = Read();
        };
    }

    /// <summary>By what they are about, then by name.</summary>
    [ObservableProperty] public partial IReadOnlyList<ClipChoice> Choices { get; private set; } = [];

    /// <summary>Null for the default pose.</summary>
    [ObservableProperty] public partial ClipChoice? Selected { get; set; }
    [ObservableProperty] public partial PlayedClip? Playing { get; private set; }
    [ObservableProperty] public partial bool IsPaused { get; private set; }
    [ObservableProperty] public partial string? Status { get; private set; }

    /// <summary>Done once the newest choice can be seen.</summary>
    public Task Settled { get; private set; } = Task.CompletedTask;

    [RelayCommand]
    public void Pause() => IsPaused = !IsPaused;

    async Task Read()
    {
        reading?.Cancel();
        var mine = reading = new();
        body = editor.Shown?.Hybrid.Main.Entry.ModelId;
        Fill(null);
        if (body is null) return;
        Status = "Reading its animations from the game…";
        try
        {
            var found = await reader().Read(body, mine.Token);
            var names = new ClipNames(editor.Dinosaurs.Select(d => d.Name.Replace(" ", "")));
            if (mine.IsCancellationRequested) return;
            Fill(found, names);
            Status = null;
            await Unpack();
        }
        catch (OperationCanceledException)
        {
            // Another body was chosen meanwhile.
        }
        catch (AnimationException e)
        {
            if (!mine.IsCancellationRequested) Status = e.Message;
        }
    }

    void Fill(BodyClips? found, ClipNames? names = null)
    {
        filling = true;
        (clips, Playing) = (found, null);
        Choices = found is null ? [] : [.. from clip in found.Clips
                                           let name = names!.Of(clip.Name)
                                           orderby ClipNames.Groups.ToList().IndexOf(name.Group), name.Label
                                           select new ClipChoice(clip, name.Label, name.Group)];
        Selected = standsStill ? null : Choices.FirstOrDefault(c => c.Clip.Name == chosen)
            ?? AtFirst.Select(start => Choices.Where(c => c.Clip.Name.StartsWith(start)).MinBy(c => c.Clip.Name.Length)).FirstOrDefault(c => c is not null);
        filling = false;
    }

    partial void OnSelectedChanged(ClipChoice? value)
    {
        if (filling) return;
        (chosen, standsStill, IsPaused) = (value?.Clip.Name, value is null, false);
        Settled = Unpack();
    }

    async Task Unpack()
    {
        if (Selected is not { } wanted || clips is not { } from)
        {
            Playing = null;
            return;
        }
        try
        {
            var motion = await Task.Run(() => from.Unpack(wanted.Clip, decoder));
            if (wanted == Selected && from == clips) (Playing, Status) = (new(wanted.Clip, from.Skeleton, motion), null);
        }
        catch (Exception e) when (e is IOException or InvalidDataException or UnauthorizedAccessException)
        {
            if (wanted == Selected && from == clips) (Playing, Status) = (null, e.Message);
        }
    }
}
