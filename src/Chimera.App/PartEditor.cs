using Chimera.Core.Hybrids;
using Chimera.Core.Parts;
using CommunityToolkit.Mvvm.ComponentModel;

namespace Chimera.App;

/// <summary>One part of the hybrid: whose it is and its sliders.</summary>
public sealed partial class PartEditor(BodyPart part, Action changed) : ObservableObject
{
    public BodyPart Part => part;

    [ObservableProperty] public partial string Label { get; private set; } = part.ToString();
    [ObservableProperty] public partial bool IsThere { get; private set; }
    [ObservableProperty] public partial IReadOnlyList<DinosaurChoice> Choices { get; private set; } = [];

    /// <summary>Null for the body's own.</summary>
    [ObservableProperty] public partial DinosaurChoice? From { get; set; }
    [ObservableProperty] public partial int Size { get; set; } = 100;
    [ObservableProperty] public partial int Length { get; set; } = 100;
    [ObservableProperty] public partial int Thickness { get; set; } = 100;

    /// <summary>Why the chosen part can't go on this body.</summary>
    [ObservableProperty] public partial string? Problem { get; set; }

    public PartChoice Choice => new PartChoice(From is null ? null : new(From.ModelId, From.Name), Size, Length, Thickness).Clamped;

    internal void Fill(DinosaurChoice? from, PartChoice choice) => (From, Size, Length, Thickness) = (from, choice.Size, choice.Length, choice.Thickness);

    /// <summary>Lists the dinosaurs whose part fits on this body.</summary>
    internal void Offer(DinosaurChoice? body, IReadOnlyList<DinosaurChoice> all)
    {
        var plan = body?.Plan;
        IsThere = plan?.Has(part) ?? false;
        Label = plan is null ? part.ToString() : plan.Label(part);
        Choices = plan is null ? [] : [.. all.Where(d => d != body && d.Plan is { } donor && plan.Fits(part, donor))];
    }

    partial void OnFromChanged(DinosaurChoice? value) => changed();
    partial void OnSizeChanged(int value) => changed();
    partial void OnLengthChanged(int value) => changed();
    partial void OnThicknessChanged(int value) => changed();
}
