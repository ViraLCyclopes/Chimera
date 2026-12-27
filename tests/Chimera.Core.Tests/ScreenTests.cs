using Chimera.App;
using Chimera.Core.Hybrids;
using Chimera.Core.Library;

namespace Chimera.Core.Tests;

public sealed class ScreenTests : IDisposable
{
    readonly string temp = Directory.CreateTempSubdirectory("chimera_screen_").FullName;

    public void Dispose() => Directory.Delete(temp, true);

    [Fact]
    public void Every_colour_survives_the_picker()
    {
        for (var r = 0; r < 256; r += 5)
            for (var g = 0; g < 256; g += 5)
                for (var b = 0; b < 256; b += 5)
                    Assert.Equal(new Rgb((byte)r, (byte)g, (byte)b), Hsv.Of(new((byte)r, (byte)g, (byte)b)).ToRgb());
    }

    [Fact]
    public Task Importing_a_species_brings_both_sexes_and_then_it_is_ready() => WindowThread.Run(async () =>
    {
        var reloaded = 0;
        var import = new ImportModel(Path.Combine(temp, "library"), Places.Reader, () => { reloaded++; return Task.CompletedTask; });
        await import.Look(GameFolder.DataOf(GameFolder.Find()!));
        Assert.True(import.Rows.Count > 150);
        Assert.All(import.Rows, r => Assert.True(r.IsChosen && r.State == ImportState.New));

        import.ChooseNone();
        var one = import.Rows.First(r => r.Name == "Albertosaurus");
        Assert.Equal(2, one.Dinosaurs.Count);
        one.IsChosen = true;
        await import.Start();
        Assert.Equal((ImportState.Ready, null, false), (one.State, one.Problem, one.IsChosen));
        Assert.Equal((2, 2, 1, false), (import.Done, import.Total, reloaded, import.IsRunning));
        Assert.Equal(2, new DinosaurLibrary(Path.Combine(temp, "library")).List().Count);
    });

    [Fact]
    public Task A_dinosaur_the_game_has_another_version_of_is_shown_but_not_chosen() => WindowThread.Run(async () =>
    {
        var import = new ImportModel(Places.Library, Places.Reader, () => Task.CompletedTask);
        await import.Look(GameFolder.DataOf(GameFolder.Find()!));
        var replaced = import.Rows.Single(r => r.Name == "Ankylodocus");        // a hybrid is installed over it on this PC
        Assert.Equal((ImportState.Changed, false), (replaced.State, replaced.IsChosen));
    });

    [Fact]
    public void Blender_is_found_with_the_newest_first()
    {
        foreach (var name in new[] { "Blender 4.5", "Blender 5.2", "Blender 5.10" })
            File.WriteAllText(Path.Combine(Directory.CreateDirectory(Path.Combine(temp, name)).FullName, "blender.exe"), "");
        Directory.CreateDirectory(Path.Combine(temp, "Blender 6.0"));       // taken off again, only the folder is left
        Assert.Equal(Path.Combine(temp, "Blender 5.10", "blender.exe"), BlenderFinder.Newest(BlenderFinder.In(temp)));
    }

    [Fact]
    public void The_newest_Blender_counts_wherever_it_is_installed()
    {
        var all = BlenderFinder.All().ToList();
        Assert.NotEmpty(all);
        Assert.All(all, b => Assert.True(BlenderFinder.VersionOf(BlenderFinder.Find()!) >= BlenderFinder.VersionOf(b)));
    }

    [Fact]
    public Task Choosing_all_or_none_leaves_out_what_the_search_hides() => WindowThread.Run(async () =>
    {
        var import = new ImportModel(Path.Combine(temp, "library"), Places.Reader, () => Task.CompletedTask);
        await import.Look(GameFolder.DataOf(GameFolder.Find()!));
        import.ChooseNone();
        import.Search = " allosaurus ";
        import.ChooseAll();
        var chosen = import.Rows.Where(r => r.IsChosen).Select(r => r.Name).ToList();
        Assert.Contains("Allosaurus", chosen);
        Assert.All(chosen, n => Assert.Contains("allosaurus", n, StringComparison.OrdinalIgnoreCase));
    });
}
