using Chimera.Core.Library;
using Chimera.Core.Painting;
using Chimera.Core.Parts;

namespace Chimera.Core.Hybrids;

/// <summary>Why a hybrid can't be shown or exported, in words for the user.</summary>
public sealed class HybridException(string message) : Exception(message);

/// <summary>One dinosaur of a hybrid, with its textures.</summary>
/// <param name="NormalMap">The file with its fine relief, if it has one.</param>
/// <param name="Coats">For its pieces that are not skin, by the name of their material.</param>
public sealed record Ingredient(Entry Entry, Dinosaur Dinosaur, SkinImages? Skin, string? NormalMap, IReadOnlyDictionary<string, Coat> Coats);

/// <summary>A hybrid's finished model.</summary>
/// <param name="Donors">Where the exchanged parts come from.</param>
/// <param name="Sources">The dinosaurs it is made of, as <see cref="Models.Piece.Source"/> counts them.</param>
/// <param name="SeamMasks">For each source, how close its skin is to a join. Null if it isn't joined to anything.</param>
public sealed record BuiltHybrid(JoinedBody Body, Ingredient Main, IReadOnlyDictionary<BodyPart, Ingredient> Donors,
    IReadOnlyList<Ingredient> Sources, IReadOnlyList<byte[]?> SeamMasks)
{
    /// <summary>These colours, with the ones not chosen taken from the skins: the first that has a pattern gives the pattern's, and so on.</summary>
    public (Rgb Base, Rgb Pattern, Rgb Accent)? Complete(Colours chosen)
    {
        if (Sources[0].Skin is not { } first) return null;
        SkinImages From(Func<SkinImages, bool> has) => Sources.Select(s => s.Skin).OfType<SkinImages>().FirstOrDefault(has) ?? first;
        return (chosen.Base ?? first.Own.Base, chosen.Pattern ?? From(s => s.Pattern is not null).Own.Pattern, chosen.Accent ?? From(s => s.Accent is not null).Own.Accent);
    }

    /// <summary>A source's skin in these colours. Null if it has no textures.</summary>
    public byte[]? Paint(int source, Colours chosen) => Sources[source].Skin is not { } skin || Complete(chosen) is not var (main, pattern, accent) ? null
        : SkinPainter.Paint(skin, main, chosen.NoPattern ? main : pattern, accent, SeamMasks[source], main);

    /// <summary>
    /// Feathers or another piece that isn't skin, in the skin's colour. As long as none is chosen, the body's own keep theirs, like its skin.
    /// Null if they have no textures.
    /// </summary>
    public byte[]? PaintCoat(int source, string material, Colours chosen) => Sources[source].Coats.GetValueOrDefault(material) is not { } coat ? null
        : (source == 0 ? chosen.Base : Complete(chosen)?.Base) is { } main ? SkinPainter.Paint(coat.Colour, main, main, main) : coat.Colour.Diffuse;
}

/// <summary>Makes a hybrid's model from the dinosaurs in the library. Keeps what it loaded and joined, so that a change only redoes what it has to.</summary>
public sealed class HybridBuilder(DinosaurLibrary library)
{
    /// <summary>How many dinosaurs stay loaded: enough for a body and five parts, of both sexes.</summary>
    public const int Kept = 12;

    readonly Dictionary<string, Ingredient> loaded = [];
    readonly List<string> recent = [];          // the ones that are loaded, the last used at the end
    readonly Dictionary<(string ModelId, Sex), Entry> found = [];
    (Ingredient Main, Dictionary<BodyPart, Ingredient> Donors, JoinedBody Body, Ingredient[] Sources, byte[]?[] Masks)? last;

    /// <param name="onlyThickness">Leaves out the size and length sliders.</param>
    public BuiltHybrid Build(Look look, Sex sex, bool onlyThickness = false)
    {
        var main = Load(look.Body ?? throw new HybridException("This hybrid has no body yet."), sex);
        var donors = new Dictionary<BodyPart, Ingredient>();
        foreach (var part in BodyParts.All)
            if (look.Parts.GetValueOrDefault(part)?.From is { } from && Load(from, sex) is var donor && donor.Dinosaur.ModelId != main.Dinosaur.ModelId)
                donors[part] = donor;

        if (last is not { } known || known.Main != main || !known.Donors.ToHashSet().SetEquals(donors)) last = known = Join(main, donors);
        var shapes = look.Parts.ToDictionary(p => p.Key, p => onlyThickness ? new PartShape(1, 1, p.Value.Shape.Thickness) : p.Value.Shape);
        return new(BodyAssembler.Shape(known.Body, main.Dinosaur, shapes), main, donors, known.Sources, known.Masks);
    }

    /// <summary>The look with every colour of both sexes filled in, if any is chosen. In a file, one that is left out would become the other sex's.</summary>
    public Look WithAllColours(Look look)
    {
        var none = new Colours();
        if (look.Body is null || look.Female == none && look.Male == none) return look;
        return look with { Female = Full(Sex.Female), Male = Full(Sex.Male) };

        Colours Full(Sex sex) => Build(look, sex).Complete(look.For(sex)) is var (main, pattern, accent)
            ? new(main, pattern, accent, look.For(sex).NoPattern) : look.For(sex);
    }

    static (Ingredient, Dictionary<BodyPart, Ingredient>, JoinedBody, Ingredient[], byte[]?[]) Join(Ingredient main, Dictionary<BodyPart, Ingredient> donors)
    {
        var body = BodyAssembler.Join(main.Dinosaur, donors.ToDictionary(d => d.Key, d => d.Value.Dinosaur));
        Ingredient[] sources = [.. body.Sources.Select(id => donors.Values.Prepend(main).First(i => i.Dinosaur.ModelId == id))];
        return (main, donors, body, sources, [.. sources.Select((s, i) =>
            sources.Length > 1 && s.Skin is { } skin ? SeamMask.Draw(body.Pieces, i, skin.Width, skin.Height) : null)]);
    }

    Ingredient Load(DinosaurRef dinosaur, Sex sex)
    {
        if (!found.TryGetValue((dinosaur.ModelId, sex), out var entry))         // looking it up reads the whole library
            found[(dinosaur.ModelId, sex)] = entry = library.ForSex(dinosaur.ModelId, sex)
                ?? throw new HybridException($"{dinosaur.Name} ({dinosaur.ModelId}) isn't imported yet. Import it, then try again.");
        if (!loaded.TryGetValue(entry.ModelId, out var ingredient))
            loaded[entry.ModelId] = ingredient = new(entry, library.Load(entry.ModelId), library.LoadSkin(entry.ModelId), library.NormalMapOf(entry.ModelId),
                library.LoadCoats(entry.ModelId));
        recent.Remove(entry.ModelId);
        recent.Add(entry.ModelId);
        if (recent.Count > Kept)
        {
            loaded.Remove(recent[0]);
            recent.RemoveAt(0);
        }
        return ingredient;
    }
}
