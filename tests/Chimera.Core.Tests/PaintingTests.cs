using Chimera.Core.Hybrids;
using Chimera.Core.Library;
using Chimera.Core.Painting;
using Chimera.Core.Parts;

namespace Chimera.Core.Tests;

public class PaintingTests
{
    static readonly DinosaurLibrary Library = new(Places.Library);
    const string Ankylodocus = "content0/dinosaurs/land/ankylodocus/ankylodocus", Diplodocus = "content0/dinosaurs/land/diplodocus/female/diplodocus_female";

    [Fact]
    public void Painting_with_its_own_colours_leaves_a_skin_nearly_as_it_was()
    {
        var skin = Library.LoadSkin(Ankylodocus)!;
        var painted = SkinPainter.Paint(skin, skin.Own.Base, skin.Own.Pattern, skin.Own.Accent);
        Assert.True(painted.Zip(skin.Diffuse).Where((_, i) => i % 4 != 3).All(p => Math.Abs(p.First - p.Second) <= 1));
    }

    [Fact]
    public void Each_colour_goes_where_its_mask_is()
    {
        byte[] grey = [.. Enumerable.Repeat((byte)128, 4 * 4)];
        var skin = new SkinImages(4, 1, grey, new(4, 1, [0, 255, 0, 0]), new(4, 1, [0, 0, 255, 0]));
        var painted = SkinPainter.Paint(skin, new(200, 0, 0), new(0, 200, 0), new(0, 0, 200));
        Assert.Equal(['r', 'g', 'b', 'r'], painted.Chunk(4).Select(p => p[2] > p[1] && p[2] > p[0] ? 'r' : p[1] > p[0] ? 'g' : 'b'));
    }

    [Fact]
    public void A_pattern_that_is_off_is_painted_like_the_skin_around_it()
    {
        var look = HybridFile.Open(Path.Combine(AppContext.BaseDirectory, "new_hybrid.hybrid.json")).Look;
        var hybrid = new HybridBuilder(Library).Build(look, Sex.Female);
        Assert.Contains(hybrid.Sources, s => s.Skin?.Pattern is not null);
        var chosen = new Colours(new(120, 90, 60), new(255, 0, 0), new(200, 200, 200));
        for (var i = 0; i < hybrid.Sources.Count; i++)
        {
            Assert.Equal(hybrid.Paint(i, chosen with { Pattern = chosen.Base }), hybrid.Paint(i, chosen with { NoPattern = true }));
            if (hybrid.Sources[i].Skin!.Pattern is not null) Assert.NotEqual(hybrid.Paint(i, chosen), hybrid.Paint(i, chosen with { NoPattern = true }));
        }
    }

    [Fact]
    public void Joins_are_drawn_on_the_skins_that_meet_there()
    {
        var main = Library.Load(Ankylodocus);
        var joined = BodyAssembler.Join(main, new Dictionary<BodyPart, Dinosaur> { [BodyPart.Tail] = Library.Load(Diplodocus) });
        for (var source = 0; source < 2; source++)
            Assert.InRange(SeamMask.Draw(joined.Pieces, source, 512, 512)!.Count(x => x > 0), 50, 512 * 512 / 4);
        Assert.Null(SeamMask.Draw(main.Pieces, 0, 64, 64));
    }
}
