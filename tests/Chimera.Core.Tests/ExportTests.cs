using Chimera.App;
using Chimera.Core.Exports;
using Chimera.Core.Hybrids;
using Chimera.Core.Library;

namespace Chimera.Core.Tests;

public sealed class ExportTests : IDisposable
{
    static readonly string Saved = Path.Combine(AppContext.BaseDirectory, "new_hybrid.hybrid.json");
    static CancellationToken Stop => TestContext.Current.CancellationToken;
    readonly string temp = Directory.CreateTempSubdirectory("chimera export é ").FullName;

    public void Dispose() => Directory.Delete(temp, true);

    [Fact]
    public async Task A_hybrid_is_exported_and_its_folder_named()
    {
        var folder = await new Exporter(Places.Reader.Python, Places.ExportScript).Export(ExportKind.Preview, Saved, Sex.Female, temp, Stop);
        Assert.Equal(Path.Combine(temp, "New hybrid"), folder);
        Assert.True(File.Exists(Path.Combine(folder, "New hybrid.fbx")));
    }

    [Fact]
    public async Task What_is_missing_is_said_in_words()
    {
        var file = Path.Combine(temp, "missing.hybrid.json");
        File.WriteAllText(file, File.ReadAllText(Saved).Replace("albertosaurus", "nosuchosaurus").Replace("Albertosaurus", "Nosuchosaurus"));
        var why = await Assert.ThrowsAsync<ExportException>(() => new Exporter(Places.Reader.Python, Places.ExportScript).Export(ExportKind.Rig, file, Sex.Male, temp, Stop));
        Assert.StartsWith("Nosuchosaurus", why.Message);
        Assert.Equal([file], Directory.EnumerateFileSystemEntries(temp));
    }

    [Fact]
    public async Task Stopping_ends_the_script()
    {
        var (script, sign) = (Path.Combine(temp, "slow.py"), Path.Combine(temp, "sign"));
        File.WriteAllText(script, $"import time\nopen(r'{sign}', 'w').close()\ntime.sleep(60)\n");
        using var stop = CancellationTokenSource.CreateLinkedTokenSource(Stop);
        var running = new Exporter(Places.Reader.Python, script).Combine("x", stop.Token);
        while (!File.Exists(sign)) await Task.Delay(50, Stop);
        stop.Cancel();
        await Assert.ThrowsAnyAsync<OperationCanceledException>(() => running);
        File.Delete(script);
    }

    /// <summary>No window asks anything here.</summary>
    sealed class NoDialogs : IDialogs
    {
        public string? AskOpen() => null;
        public string? AskSave(string name) => null;
        public bool MayDiscard(string name) => true;
    }

    [Fact]
    public Task The_buttons_make_the_rig_version_and_combine_it() => WindowThread.Run(async () =>
    {
        var editor = new HybridEditor(new DinosaurLibrary(Places.Library), new NoDialogs());
        var export = new ExportModel(editor, () => null);
        Environment.SetEnvironmentVariable("CHIMERA_EXPORTS", temp);
        await editor.Reload();
        Assert.False(export.StartCommand.CanExecute(null));                 // there is nothing to export yet

        editor.Open(Saved);
        await editor.Settled;
        Assert.True(export.StartCommand.CanExecute(null));
        await export.Start();
        Assert.Equal(("Done: New hybrid on Ankylodocus rig combined", false), (export.Status, export.IsRunning));
        Assert.Equal(Path.Combine(temp, "New hybrid on Ankylodocus rig combined"), export.Made);
        Assert.NotEmpty(Directory.GetFiles(Path.Combine(export.Made!, "layer files")));
        Assert.False(editor.IsChanged);
    });
}
