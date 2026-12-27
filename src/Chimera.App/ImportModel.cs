using Chimera.Core.Library;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace Chimera.App;

/// <summary>A species of the game in the list of what can be imported.</summary>
public sealed partial class ImportRow(string name, string from, IReadOnlyList<GameDinosaur> dinosaurs) : ObservableObject
{
    public string Name => name;
    public string From => from;

    /// <summary>One for each sex, or a single one for both.</summary>
    public IReadOnlyList<GameDinosaur> Dinosaurs => dinosaurs;

    [ObservableProperty] public partial bool IsChosen { get; set; }
    [ObservableProperty, NotifyPropertyChangedFor(nameof(StateText))] public partial ImportState State { get; set; }
    [ObservableProperty, NotifyPropertyChangedFor(nameof(StateText))] public partial string? Problem { get; set; }

    public string StateText => Problem ?? State switch { ImportState.New => "New", ImportState.Incomplete => "Import again to get its feathers", ImportState.Changed => "Changed in the game", _ => "Imported" };
}

/// <summary>The screen that brings dinosaurs from the game into the library.</summary>
public sealed partial class ImportModel(string library, ReaderProgram reader, Func<Task> imported) : ObservableObject
{
    IReadOnlyList<GameDinosaur> all = [];
    CancellationTokenSource? running;

    [ObservableProperty] public partial IReadOnlyList<ImportRow> Rows { get; private set; } = [];
    [ObservableProperty] public partial bool IsRunning { get; private set; }
    [ObservableProperty] public partial int Done { get; private set; }
    [ObservableProperty] public partial int Total { get; private set; }
    [ObservableProperty] public partial string Status { get; private set; } = "";

    /// <summary>Only rows with this in them are shown, and chosen by "All" and "None".</summary>
    [ObservableProperty] public partial string Search { get; set; } = "";

    public bool Shows(ImportRow row) => row.Name.Contains(Search.Trim(), StringComparison.CurrentCultureIgnoreCase)
        || row.From.Contains(Search.Trim(), StringComparison.CurrentCultureIgnoreCase);

    /// <summary>Lists what the game has. New species are chosen already, and those that lack their feathers; one that changed may have been replaced by a mod, so that is up to the user.</summary>
    public async Task Look(string? data)
    {
        if (IsRunning) return;
        if (data is null || !Directory.Exists(data))
        {
            (Rows, Status) = ([], "The game wasn't found. Choose its folder in the settings.");
            return;
        }
        Status = "Looking in the game…";
        (all, Rows) = await Task.Run(() =>
        {
            var found = GameFolder.Dinosaurs(data);
            var here = new DinosaurLibrary(library);
            var known = here.List().ToDictionary(e => e.ModelId);
            return (found, (IReadOnlyList<ImportRow>)[.. found.GroupBy(d => (d.Entry.Pack, d.Entry.Species)).Select(g => Row([.. g], known, here))]);
        });
        var fresh = Rows.Where(r => r.IsChosen).Sum(r => r.Dinosaurs.Count);
        Status = fresh == 0 ? "Nothing new in the game." : Count(fresh, "to import");
    }

    static ImportRow Row(GameDinosaur[] sexes, Dictionary<string, Entry> known, DinosaurLibrary library)
    {
        var first = sexes[0].Entry;
        var name = first.Sex is null ? first.DisplayName : first.DisplayName[..^first.Sex.Length].TrimEnd(' ', '—');
        var state = sexes.Min(d => Importer.StateOf(d, known.GetValueOrDefault(d.Entry.ModelId), library));
        return new(name, new DinosaurChoice("", "", first.Pack).From, sexes) { State = state, IsChosen = state is ImportState.New or ImportState.Incomplete };
    }

    [RelayCommand]
    public void ChooseAll() => Choose(true);

    [RelayCommand]
    public void ChooseNone() => Choose(false);

    void Choose(bool chosen)
    {
        foreach (var row in Rows.Where(Shows)) row.IsChosen = chosen;
    }

    [RelayCommand]
    public async Task Start()
    {
        var chosen = Rows.Where(r => r.IsChosen).ToList();
        if (chosen.Count == 0 || IsRunning) return;
        using var stop = running = new();
        (IsRunning, Done, Total, Status) = (true, 0, chosen.Sum(r => r.Dinosaurs.Count), "Starting…");
        var left = chosen.ToDictionary(r => r, r => r.Dinosaurs.Count);
        var failed = 0;
        foreach (var row in chosen) row.Problem = null;
        try
        {
            await foreach (var step in new Importer(library, reader).Run([.. chosen.SelectMany(r => r.Dinosaurs)], all, stop.Token))
            {
                (Done, Status) = (step.Done, $"{step.Done} of {step.Total}: {step.Name}");
                var row = chosen.First(r => r.Dinosaurs.Any(d => d.Entry.ModelId == step.ModelId));
                if (step.Problem is not null) (row.Problem, failed) = (step.Problem, failed + 1);
                if (--left[row] == 0 && row.Problem is null) (row.State, row.IsChosen) = (ImportState.Ready, false);
            }
            Status = Count(Done - failed, "imported") + (failed > 0 ? $", {failed} could not be read" : "");
        }
        catch (OperationCanceledException)
        {
            Status = "Stopped. " + Count(Done - failed, "imported");
        }
        catch (Exception e) when (e is ImportException or IOException or UnauthorizedAccessException)
        {
            Status = e.Message;
        }
        (IsRunning, running) = (false, null);
        await imported();
    }

    [RelayCommand]
    public void Stop() => running?.Cancel();

    static string Count(int n, string what) => n == 1 ? $"1 dinosaur {what}" : $"{n} dinosaurs {what}";
}
