using Chimera.App;
using Chimera.Core.Hybrids;
using Chimera.Core.Library;
using Chimera.Core.Parts;

namespace Chimera.Core.Tests;

public sealed class EditorTests : IDisposable
{
    const string Land = "content0/dinosaurs/land/";
    static readonly DinosaurLibrary Library = new(Places.Library);
    static readonly string Saved = Path.Combine(AppContext.BaseDirectory, "new_hybrid.hybrid.json");
    readonly string temp = Directory.CreateTempSubdirectory("chimera_editor_").FullName;
    readonly Answers answers = new();

    public void Dispose() => Directory.Delete(temp, true);

    /// <summary>Stands in for the file windows and questions.</summary>
    sealed class Answers : IDialogs
    {
        public string? Save;
        public bool Discard;
        public int Asked;
        public string? AskOpen() => null;
        public string? AskSave(string name) => Save;
        public bool MayDiscard(string name) { Asked++; return Discard; }
    }

    async Task<HybridEditor> Editor(string? open = null)
    {
        var editor = new HybridEditor(Library, answers);
        await editor.Reload();
        if (open is not null) editor.Open(open);
        await editor.Settled;
        return editor;
    }

    [Fact]
    public Task A_saved_hybrid_opens_with_its_parts_and_a_model() => WindowThread.Run(async () =>
    {
        var editor = await Editor(Saved);
        Assert.Equal(("New hybrid", "Ankylodocus"), (editor.Name, editor.Body?.Name));
        Assert.Equal(["Albertosaurus", "Diplodocus", "Brachiosaurus", "Dreadnoughtus", "Dimetrodon"], editor.Parts.Select(p => p.From?.Name));
        Assert.Equal(6, editor.Shown!.Hybrid.Sources.Count);
        Assert.False(editor.IsChanged);
        Assert.Null(editor.Problem);
    });

    [Fact]
    public Task A_slider_changes_the_model_and_leaves_the_file_unsaved() => WindowThread.Run(async () =>
    {
        var editor = await Editor(Saved);
        var before = Length(editor);
        editor.Parts[(int)BodyPart.Tail].Length = 150;
        await editor.Settled;
        Assert.True(Length(editor) > before + 1);
        Assert.True(editor.IsChanged);

        static float Length(HybridEditor e) => e.Shown!.Hybrid.Body.Pieces.Max(p => p.Positions.Max(v => v.Y)) - e.Shown.Hybrid.Body.Pieces.Min(p => p.Positions.Min(v => v.Y));
    });

    [Fact]
    public Task Only_dinosaurs_whose_part_fits_are_offered() => WindowThread.Run(async () =>
    {
        var editor = await Editor();
        editor.Body = editor.Dinosaurs.First(d => d.ModelId.StartsWith(Land + "albertosaurus/"));
        await editor.Settled;
        var body = Library.Load(editor.Body.ModelId).Plan;
        foreach (var part in editor.Parts)
        {
            Assert.InRange(part.Choices.Count, 10, editor.Dinosaurs.Count - 1);
            Assert.All(part.Choices.Take(15), c => Assert.True(body.Fits(part.Part, Library.Load(c.ModelId).Plan)));
        }
        Assert.DoesNotContain(editor.Parts[(int)BodyPart.Arms].Choices, c => c.ModelId.StartsWith(Land + "brachiosaurus/"));
        Assert.DoesNotContain(editor.Parts[(int)BodyPart.Head].Choices, c => c == editor.Body);
    });

    [Fact]
    public Task Each_species_is_listed_once_whatever_sexes_it_has() => WindowThread.Run(async () =>
    {
        var editor = await Editor();
        Assert.Single(editor.Dinosaurs, d => d.ModelId.StartsWith(Land + "albertosaurus/"));
        Assert.Equal("Albertosaurus", editor.Dinosaurs.First(d => d.ModelId.StartsWith(Land + "albertosaurus/")).Name);
    });

    [Fact]
    public Task Saving_keeps_each_sexs_own_colours() => WindowThread.Run(async () =>
    {
        var editor = await Editor(Saved);
        editor.Sex = Sex.Female;
        editor.Colours[0].Chosen = new Rgb(10, 20, 30);
        editor.Sex = Sex.Male;
        await editor.Settled;
        var male = editor.Colours[1].Shown;
        answers.Save = Path.Combine(temp, "mine.hybrid.json");
        await editor.SaveAs();
        Assert.False(editor.IsChanged);

        var look = HybridFile.Open(answers.Save).Look;
        Assert.Equal(new Rgb(10, 20, 30), look.Female.Base);
        Assert.NotEqual(new Rgb(10, 20, 30), look.Male.Base);
        Assert.Equal(male, look.Male.Pattern);
    });

    [Fact]
    public Task A_colour_can_be_put_back_to_the_skins_own() => WindowThread.Run(async () =>
    {
        var editor = await Editor(Saved);
        var own = Library.LoadSkin(editor.Body!.ModelId)!.Own.Base;
        editor.Colours[0].Chosen = new Rgb(200, 0, 0);
        await editor.Settled;
        Assert.Equal(new Rgb(200, 0, 0), editor.Colours[0].Shown);
        editor.Colours[0].Chosen = null;
        await editor.Settled;
        Assert.Equal(own, editor.Colours[0].Shown);
    });

    [Fact]
    public Task The_pattern_can_be_switched_off_and_on_for_one_sex() => WindowThread.Run(async () =>
    {
        var editor = await Editor(Saved);
        editor.Sex = Sex.Female;
        editor.Colours[1].Chosen = new Rgb(200, 0, 0);
        await editor.Settled;
        var with = editor.Shown!.Skins;
        editor.HasPattern = false;
        await editor.Settled;
        Assert.True(editor.IsChanged);
        Assert.Equal((false, true), (editor.Colours[1].IsUsed, editor.Colours[0].IsUsed));
        Assert.Contains(with.Zip(editor.Shown.Skins), s => !s.First!.SequenceEqual(s.Second!));
        editor.Sex = Sex.Male;
        Assert.True(editor.HasPattern);

        answers.Save = Path.Combine(temp, "plain.hybrid.json");
        await editor.SaveAs();
        editor.Open(answers.Save);
        editor.Sex = Sex.Female;
        Assert.Equal((false, new Rgb(200, 0, 0)), (editor.HasPattern, editor.Colours[1].Chosen));
        editor.HasPattern = true;
        await editor.Settled;
        Assert.All(with.Zip(editor.Shown.Skins), s => Assert.Equal(s.First, s.Second));
    });

    [Fact]
    public Task A_dinosaur_that_is_not_imported_is_named_and_the_choice_is_kept() => WindowThread.Run(async () =>
    {
        var file = Path.Combine(temp, "missing.hybrid.json");
        File.WriteAllText(file, File.ReadAllText(Saved).Replace("albertosaurus", "nosuchosaurus").Replace("Albertosaurus", "Nosuchosaurus"));
        var editor = await Editor(file);
        Assert.Contains("Nosuchosaurus", editor.Problem);
        Assert.Equal("Nosuchosaurus", editor.Parts[(int)BodyPart.Head].From?.Name);
    });

    [Fact]
    public Task Unsaved_work_is_only_left_behind_after_asking() => WindowThread.Run(async () =>
    {
        var editor = await Editor(Saved);
        editor.New();
        Assert.Equal((0, "", null), (answers.Asked, editor.Name, editor.Body));
        editor.Open(Saved);
        editor.Name = "Changed";
        editor.New();
        Assert.Equal((1, "Changed"), (answers.Asked, editor.Name));
        answers.Discard = true;
        editor.New();
        Assert.Equal((2, ""), (answers.Asked, editor.Name));
    });

    [Fact]
    public Task A_file_that_is_no_hybrid_leaves_everything_as_it_was() => WindowThread.Run(async () =>
    {
        var editor = await Editor(Saved);
        var bad = Path.Combine(temp, "bad.hybrid.json");
        File.WriteAllText(bad, "[1, 2");
        editor.Open(bad);
        Assert.Contains("isn't a hybrid", editor.Problem);
        Assert.Equal("New hybrid", editor.Name);
    });
}
