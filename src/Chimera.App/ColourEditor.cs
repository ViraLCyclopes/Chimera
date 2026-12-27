using Chimera.Core.Hybrids;
using CommunityToolkit.Mvvm.ComponentModel;

namespace Chimera.App;

/// <summary>One of the three colours, for the sex that is shown.</summary>
public sealed class ColourEditor(HybridEditor editor, string label, Func<Colours, Rgb?> get, Func<Colours, Rgb?, Colours> set,
    Func<(Rgb Base, Rgb Pattern, Rgb Accent), Rgb> own) : ObservableObject
{
    internal static IEnumerable<ColourEditor> All(HybridEditor editor) =>
    [
        new(editor, "Skin", c => c.Base, (c, v) => c with { Base = v }, c => c.Base),
        new(editor, "Pattern", c => c.Pattern, (c, v) => c with { Pattern = v }, c => c.Pattern),
        new(editor, "Pale areas", c => c.Accent, (c, v) => c with { Accent = v }, c => c.Accent),
    ];

    public string Label => label;

    /// <summary>Null leaves the skin's own.</summary>
    public Rgb? Chosen
    {
        get => editor.Chosen(get);
        set
        {
            if (value != Chosen) editor.Choose(c => set(c, value));
        }
    }

    public Rgb Shown => Chosen ?? (editor.Shown?.Own is { } colours ? own(colours) : new(128, 128, 128));

    public bool IsChosen => Chosen is not null;

    /// <summary>False for the pattern's colour while there is no pattern.</summary>
    public bool IsUsed => editor.HasPattern || label != "Pattern";

    internal void Refresh() => OnPropertyChanged("");
}
