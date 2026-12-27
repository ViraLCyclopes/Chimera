using Chimera.Core.Library;

namespace Chimera.Core.Tests;

public sealed class ImportTests : IDisposable
{
    static readonly string Data = GameFolder.DataOf(GameFolder.Find()!);
    readonly string temp = Directory.CreateTempSubdirectory("chimera_import_").FullName;

    public void Dispose() => Directory.Delete(temp, true);

    [Fact]
    public void Every_dinosaur_of_the_game_is_found_once_with_its_files()
    {
        var all = GameFolder.Dinosaurs(Data);
        Assert.Equal(all.Count, all.Select(d => d.Entry.ModelId).Distinct().Count());
        Assert.All(all, d => Assert.Contains(d.Archive, d.Files));
        var male = all.Single(d => d.Entry.ModelId == "content0/dinosaurs/land/albertosaurus/male/albertosaurus_male");
        Assert.Equal(("Albertosaurus — Male", "Albertosaurus", "Male", "Content0"), (male.Entry.DisplayName, male.Entry.Species, male.Entry.Sex, male.Entry.Pack));
        Assert.Equal(male.Files.Sum(f => new FileInfo(f).Length), male.Entry.SourceSize);
        Assert.Contains(male.Files, f => f.EndsWith(".aux", StringComparison.OrdinalIgnoreCase));
    }

    [Fact]
    public void The_game_is_found_in_any_of_Steams_folders()
    {
        var other = Path.Combine(temp, "other drive");
        var game = Path.Combine(other, "steamapps", "common", "Jurassic World Evolution 3");
        Directory.CreateDirectory(Path.Combine(temp, "steam", "steamapps"));
        Assert.Null(GameFolder.Find(Path.Combine(temp, "steam")));
        File.WriteAllText(Path.Combine(temp, "steam", "steamapps", "libraryfolders.vdf"), $"\"0\" {{ \"path\"  \"{other.Replace("\\", "\\\\")}\" }}");
        Directory.CreateDirectory(GameFolder.DataOf(game));
        Assert.Equal(game, GameFolder.Find(Path.Combine(temp, "steam")));
    }

    [Fact]
    public void A_dinosaur_is_new_then_ready_and_changed_once_the_game_has_another()
    {
        var one = GameFolder.Dinosaurs(Data).First(d => d.Entry.Species == "Dreadnoughtus");
        var library = new DinosaurLibrary(temp);
        Assert.Equal(ImportState.New, Importer.StateOf(one, null, library));
        var imported = one.Entry with { ReaderVersion = Importer.ReaderVersion };
        Assert.Equal(ImportState.Ready, Importer.StateOf(one, imported, library));
        Assert.Equal(ImportState.Changed, Importer.StateOf(one, imported with { SourceSize = 5 }, library));
        Assert.Equal(ImportState.Changed, Importer.StateOf(one, imported with { SourceNewestWriteUtc = DateTime.UtcNow }, library));
    }

    [Theory]
    [InlineData("Dreadnoughtus", ImportState.Ready)]
    [InlineData("Yutyrannus", ImportState.Incomplete)]
    public void Only_dinosaurs_with_feathers_need_another_import_since_those_are_read(string species, ImportState expected)
    {
        var one = GameFolder.Dinosaurs(Data).First(d => d.Entry.Species == species);
        var library = new DinosaurLibrary(temp);
        var folder = Directory.CreateDirectory(library.FolderOf(one.Entry.ModelId)).FullName;
        var pieces = """{"extras":{"skin":true}}""" + (species == "Yutyrannus" ? """,{"extras":{"skin":false}}""" : "");
        var head = System.Text.Encoding.UTF8.GetBytes($$"""{"meshes":[{"primitives":[{{pieces}}]}]}""");
        File.WriteAllBytes(Path.Combine(folder, DinosaurLibrary.BodyFile), [.. "glTF"u8, .. BitConverter.GetBytes(2), .. BitConverter.GetBytes(20 + head.Length),
            .. BitConverter.GetBytes(head.Length), .. "JSON"u8, .. head]);
        Assert.Equal(expected, Importer.StateOf(one, one.Entry with { ReaderVersion = 1 }, library));
        Assert.Equal(ImportState.Ready, Importer.StateOf(one, one.Entry with { ReaderVersion = Importer.ReaderVersion }, library));
    }

    [Fact]
    public async Task Importing_fills_the_library_and_one_broken_archive_only_costs_itself()
    {
        var all = GameFolder.Dinosaurs(Data);
        var good = all.First(d => d.Entry.Species == "Dreadnoughtus");
        var broken = Path.Combine(temp, "Broken.ovl");
        File.WriteAllText(broken, "not an archive");
        var bad = good with { Entry = good.Entry with { ModelId = "content0/dinosaurs/land/broken/broken", DisplayName = "Broken" }, Archive = broken, Files = [broken] };

        var (library, before) = (Path.Combine(temp, "library"), good.Files.Select(f => new FileInfo(f).LastWriteTimeUtc).ToList());
        var steps = new List<ImportStep>();
        await foreach (var step in new Importer(library, Places.Reader).Run([bad, good], all, TestContext.Current.CancellationToken)) steps.Add(step);

        Assert.Equal(["Broken", "Dreadnoughtus"], steps.Select(s => s.Name).Order());
        Assert.Equal((2, 2), (steps[^1].Done, steps[^1].Total));
        Assert.NotNull(steps.Single(s => s.Name == "Broken").Problem);
        Assert.Null(steps.Single(s => s.Name == "Dreadnoughtus").Problem);
        var made = new DinosaurLibrary(library);
        Assert.Equal(ImportState.Ready, Importer.StateOf(good, Assert.Single(made.List()), made));
        Assert.True(made.Load(good.Entry.ModelId).Skeleton.Names.Length > 50);
        Assert.NotNull(made.LoadSkin(good.Entry.ModelId));
        Assert.Equal(before, good.Files.Select(f => new FileInfo(f).LastWriteTimeUtc));
        Assert.Equal([made.FolderOf(good.Entry.ModelId)], Directory.EnumerateDirectories(library));      // nothing unfinished is left
    }

    [Fact]
    public async Task A_second_import_at_the_same_time_is_refused_and_does_not_disturb_the_first()
    {
        var all = GameFolder.Dinosaurs(Data);
        var importer = new Importer(Path.Combine(temp, "library"), Places.Reader);
        await using var first = importer.Run([all.First(d => d.Entry.Species == "Dreadnoughtus")], all, TestContext.Current.CancellationToken)
            .GetAsyncEnumerator(TestContext.Current.CancellationToken);
        var running = first.MoveNextAsync();
        await Assert.ThrowsAsync<ImportException>(async () => { await foreach (var _ in importer.Run([all[0]], all, TestContext.Current.CancellationToken)) { } });
        Assert.True(await running);
        Assert.Null(first.Current.Problem);
    }

    [Fact]
    public async Task Stopping_an_import_ends_its_processes_and_leaves_only_whole_dinosaurs()
    {
        var all = GameFolder.Dinosaurs(Data);
        var library = Path.Combine(temp, "library");
        using var stop = new CancellationTokenSource();
        await Assert.ThrowsAnyAsync<OperationCanceledException>(async () =>
        {
            await foreach (var _ in new Importer(library, Places.Reader).Run([.. all.Take(12)], all, stop.Token)) stop.Cancel();
        });
        Assert.InRange(new DinosaurLibrary(library).List().Count, 1, 8);
        await Task.Delay(1500, TestContext.Current.CancellationToken);
        var (count, still) = (Directory.GetFileSystemEntries(library, "*", SearchOption.AllDirectories).Length, 0);
        await Task.Delay(1500, TestContext.Current.CancellationToken);
        still = Directory.GetFileSystemEntries(library, "*", SearchOption.AllDirectories).Length;
        Assert.Equal(count, still);
    }
}
