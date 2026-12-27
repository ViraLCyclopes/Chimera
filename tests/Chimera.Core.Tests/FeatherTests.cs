using System.Numerics;
using System.Text.Json.Nodes;
using Chimera.App;
using Chimera.Core.Exports;
using Chimera.Core.Hybrids;
using Chimera.Core.Library;
using Chimera.Core.Parts;

namespace Chimera.Core.Tests;

/// <summary>A dinosaur with feathers, one with quills, and a library of only those two.</summary>
public sealed class FeatheredLibrary : IAsyncLifetime
{
    public const string Feathers = "contentpdlc1/dinosaurs/land/austroraptor/female/austroraptor_female", Quills = "content0/dinosaurs/land/atrociraptor/male/atrociraptor_male";
    readonly string temp = Directory.CreateTempSubdirectory("chimera_feathers_").FullName;

    public string Temp => temp;
    public DinosaurLibrary Library => new(Path.Combine(temp, "library"));

    public async ValueTask InitializeAsync()
    {
        var all = GameFolder.Dinosaurs(GameFolder.DataOf(GameFolder.Find()!));
        await foreach (var step in new Importer(Path.Combine(temp, "library"), Places.Reader).Run([.. all.Where(d => d.Entry.ModelId is Feathers or Quills)], all, default))
            Assert.Null(step.Problem);
    }

    public ValueTask DisposeAsync()
    {
        Directory.Delete(temp, true);
        return default;
    }
}

public class FeatherTests(FeatheredLibrary feathered) : IClassFixture<FeatheredLibrary>
{
    static Look Look(string body, Rgb? colour = null, params (BodyPart Part, string From)[] parts) =>
        new(new(body, ""), parts.ToDictionary(p => p.Part, p => new PartChoice(new(p.From, ""))), new(colour), new(colour));

    BuiltHybrid Build(Look look) => new HybridBuilder(feathered.Library).Build(look, Sex.Female);

    [Fact]
    public void Feathers_stay_on_their_cards_when_parts_are_exchanged()
    {
        var hybrid = Build(Look(FeatheredLibrary.Feathers, null, (BodyPart.Head, FeatheredLibrary.Quills), (BodyPart.Tail, FeatheredLibrary.Quills)));
        Assert.Equal(2, hybrid.Sources.Count);
        var loose = hybrid.Body.Pieces.Where(p => !p.IsSkin).ToList();
        Assert.Contains(loose, p => p.Source == 0);
        Assert.Contains(loose, p => p.Source == 1);
        foreach (var piece in loose)
        {
            var before = hybrid.Sources[piece.Source].Dinosaur.Pieces.Single(p => p.Material == piece.Material);
            Assert.Equal(piece.Uvs.Length, piece.Cards!.Length);
            Assert.Subset(before.Uvs.Zip(before.Cards!).ToHashSet(), piece.Uvs.Zip(piece.Cards).ToHashSet());
        }
        Assert.All(hybrid.Body.Pieces.Where(p => p.IsSkin), p => Assert.Null(p.Cards));
    }

    [Fact]
    public void Feathers_keep_their_colours_until_one_is_chosen()
    {
        var hybrid = Build(Look(FeatheredLibrary.Feathers));
        var coat = Assert.Single(hybrid.Sources[0].Coats);
        Assert.Equal("Austroraptor_Feathers", coat.Key, ignoreCase: true);
        Assert.True(File.Exists(coat.Value.Cards));
        var own = hybrid.PaintCoat(0, "Austroraptor_Feathers", new());
        Assert.Equal(coat.Value.Colour.Diffuse, own);
        var green = hybrid.PaintCoat(0, "Austroraptor_Feathers", new(new Rgb(20, 160, 40)))!;
        Assert.InRange(Enumerable.Range(0, green.Length / 4).Average(i => green[i * 4 + 1] - green[i * 4 + 2]), 60, 200);
        Assert.Null(hybrid.PaintCoat(0, "Something else", new()));
    }

    [Fact]
    public void Feathers_of_another_dinosaur_take_the_hybrids_colour_like_its_skin()
    {
        var hybrid = Build(Look(FeatheredLibrary.Feathers, null, (BodyPart.Head, FeatheredLibrary.Quills)));
        const string quills = "Atrociraptor_Male_Quills";
        var (own, usual) = (hybrid.Sources[1].Coats[quills].Colour, hybrid.Complete(new())!.Value.Base);
        Assert.Equal(Painting.SkinPainter.Paint(own, usual, usual, usual), hybrid.PaintCoat(1, quills, new()));
    }

    [Fact]
    public void The_window_gets_the_colours_and_the_cards()
    {
        var shown = ShownHybrid.Make(new(feathered.Library), Look(FeatheredLibrary.Feathers), Sex.Female, null);
        var piece = Assert.Single(shown.Pieces, p => p.Source is null);
        var from = shown.Hybrid.Body.Pieces.Single(p => !p.IsSkin);
        Assert.Equal((0, from.Material), piece.Coat);
        Assert.Equal(from.Cards![5], new Vector2(piece.Geometry.TextureCoordinates[5].X, piece.Geometry.TextureCoordinates[5].Y));
        Assert.Equal(from.Uvs[5], new Vector2(piece.Geometry.Colors[5].Red, piece.Geometry.Colors[5].Green));
        Assert.Equal(shown.Hybrid.Sources[0].Coats[from.Material].Colour.Diffuse, shown.Coats[(0, from.Material)]);
        var painted = ShownHybrid.Make(new(feathered.Library), Look(FeatheredLibrary.Feathers, new Rgb(200, 20, 20)), Sex.Female, shown);
        Assert.NotEqual(shown.Coats[(0, from.Material)], painted.Coats[(0, from.Material)]);
    }

    [Fact]
    public void An_export_gets_every_picture()
    {
        var folder = Path.Combine(feathered.Temp, "bundle");
        var look = Look(FeatheredLibrary.Feathers, new Rgb(20, 160, 40));
        Bundle.Write(folder, new HybridFile { Name = "Feathered", Look = look }, Build(look), Sex.Female);
        var about = JsonNode.Parse(File.ReadAllText(Path.Combine(folder, "bundle.json")))!;
        var coat = Assert.Single(about["coats"]!.AsArray())!;
        Assert.Equal((0, "Austroraptor_Feathers"), ((int)coat["source"]!, (string)coat["material"]!));
        Assert.All(["colour", "painted", "cards"], kind => Assert.True(File.Exists(Path.Combine(folder, (string)coat[kind]!))));
        Assert.NotEqual(File.ReadAllBytes(Path.Combine(folder, (string)coat["colour"]!)), File.ReadAllBytes(Path.Combine(folder, (string)coat["painted"]!)));
        var pieces = about["pieces"]!.AsArray();
        Assert.Equal([true, false], pieces.Select(p => p!["cards"] is null));
    }
}
