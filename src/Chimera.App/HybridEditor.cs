using System.Collections.ObjectModel;
using Chimera.Core.Hybrids;
using Chimera.Core.Library;
using Chimera.Core.Parts;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace Chimera.App;

/// <summary>A species to choose. It stands for both sexes.</summary>
/// <param name="Plan">Null if it isn't imported.</param>
public sealed record DinosaurChoice(string ModelId, string Name, string Pack = "", BodyPlan? Plan = null) : IChoice
{
    /// <summary>Which mod it is from; empty for the game's own.</summary>
    public string From => Pack.StartsWith("Content", StringComparison.OrdinalIgnoreCase) ? "" : Pack;

    public bool Equals(DinosaurChoice? other) => other?.ModelId == ModelId;
    public override int GetHashCode() => ModelId.GetHashCode();
}

/// <summary>The windows that ask the user something.</summary>
public interface IDialogs
{
    string? AskOpen();
    string? AskSave(string name);
    bool MayDiscard(string name);
}

/// <summary>The hybrid being worked on. Every change is joined and painted in the background; only the newest matters.</summary>
public sealed partial class HybridEditor : ObservableObject
{
    readonly DinosaurLibrary library;
    readonly IDialogs dialogs;
    readonly Dictionary<Sex, Colours> colours = new() { [Sex.Female] = new(), [Sex.Male] = new() };
    HybridBuilder builder;
    HybridFile file = new();
    (Look Look, Sex Sex)? wanted;
    Dictionary<string, DinosaurChoice> byModel = [];
    bool filling;

    public HybridEditor(DinosaurLibrary library, IDialogs dialogs)
    {
        (this.library, this.dialogs, builder) = (library, dialogs, new(library));
        Parts = [.. BodyParts.All.Select(p => new PartEditor(p, Changed))];
        Colours = [.. ColourEditor.All(this)];
    }

    public IReadOnlyList<PartEditor> Parts { get; }
    public IReadOnlyList<ColourEditor> Colours { get; }

    [ObservableProperty] public partial IReadOnlyList<DinosaurChoice> Dinosaurs { get; private set; } = [];
    [ObservableProperty] public partial string Name { get; set; } = "";
    [ObservableProperty] public partial DinosaurChoice? Body { get; set; }
    [ObservableProperty] public partial Sex Sex { get; set; }
    /// <summary>Whether the shown sex has its pattern.</summary>
    public bool HasPattern
    {
        get => !colours[Sex].NoPattern;
        set
        {
            if (value != HasPattern) Choose(c => c with { NoPattern = !value });
        }
    }

    [ObservableProperty] public partial ShownHybrid? Shown { get; private set; }
    [ObservableProperty] public partial string? Problem { get; set; }
    [ObservableProperty] public partial bool IsBusy { get; private set; }
    [ObservableProperty] public partial bool IsChanged { get; private set; }

    /// <summary>Where the hybrid is saved; null if it isn't yet.</summary>
    [ObservableProperty] public partial string? SavedAs { get; private set; }

    /// <summary>Done once the newest change can be seen.</summary>
    public Task Settled { get; private set; } = Task.CompletedTask;

    public Look Look => new(Body is null ? null : new(Body.ModelId, Body.Name),
        Parts.Where(p => p.Choice.IsChanged).ToDictionary(p => p.Part, p => p.Choice), colours[Sex.Female], colours[Sex.Male]);

    /// <summary>Reads again which dinosaurs are imported.</summary>
    public async Task Reload()
    {
        await Settled;
        var found = await Task.Run(() => library.List().GroupBy(e => (e.Pack, e.Species.Length > 0 ? e.Species : e.ModelId)).Select(Species).ToList());
        byModel = found.SelectMany(f => f.Models.Select(m => (m, f.Choice))).ToDictionary(f => f.m, f => f.Choice);
        builder = new(library);
        Fill(() =>
        {
            Dinosaurs = [.. found.Select(f => f.Choice).OrderBy(c => c.Name, StringComparer.CurrentCultureIgnoreCase)];
            if (Body is not null) Body = Known(new(Body.ModelId, Body.Name));
            foreach (var part in Parts) part.From = part.From is { } from ? Known(new(from.ModelId, from.Name)) : null;
        });
    }

    (DinosaurChoice Choice, string[] Models) Species(IEnumerable<Entry> sexes)
    {
        var all = sexes.OrderBy(e => e.Sex != "Female").ToArray();
        BodyPlan? plan = null;
        try
        {
            plan = library.LoadPlan(all[0].ModelId);
        }
        catch (Exception e) when (e is IOException or InvalidDataException or System.Text.Json.JsonException)
        {
            // It is listed, and choosing it says what is wrong.
        }
        var name = all[0].Sex is { } sex && all[0].DisplayName.EndsWith(sex, StringComparison.Ordinal) ? all[0].DisplayName[..^sex.Length].TrimEnd(' ', '—') : all[0].DisplayName;
        return (new(all[0].ModelId, name, all[0].Pack, plan), [.. all.Select(e => e.ModelId)]);
    }

    DinosaurChoice Known(DinosaurRef dinosaur) => byModel.GetValueOrDefault(dinosaur.ModelId) ?? new(dinosaur.ModelId, dinosaur.Name);

    [RelayCommand]
    public void New()
    {
        if (MayLeave()) Show(new(), null);
    }

    [RelayCommand]
    void OpenOther()
    {
        if (dialogs.AskOpen() is { } path) Open(path);
    }

    public void Open(string path)
    {
        if (!MayLeave()) return;
        try
        {
            Show(HybridFile.Open(path), path);
        }
        catch (Exception e) when (e is IOException or InvalidDataException or UnauthorizedAccessException)
        {
            Problem = $"{Path.GetFileName(path)} can't be opened. {e.Message}";
        }
    }

    [RelayCommand]
    public Task Save() => SavedAs is null ? SaveAs() : SaveTo(SavedAs);

    [RelayCommand]
    public async Task SaveAs()
    {
        if (dialogs.AskSave(Name.Length > 0 ? Name : "Hybrid") is { } path) await SaveTo(path);
    }

    async Task SaveTo(string path)
    {
        try
        {
            await Write(path);
            (SavedAs, IsChanged, Problem) = (path, false, null);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            Problem = $"{Path.GetFileName(path)} can't be saved. {e.Message}";
        }
    }

    /// <summary>Writes the hybrid as it is now, without counting it as saved.</summary>
    public async Task Write(string path)
    {
        await Settled;
        var (look, sex) = (Look, Sex);
        (file.Name, file.Look) = (Name, await Task.Run(() =>
        {
            try
            {
                return builder.WithAllColours(look);
            }
            catch (HybridException)
            {
                return look;        // a dinosaur isn't imported, so its own colours aren't known
            }
        }));
        file.Save(path, sex);
    }

    public bool MayLeave() => !IsChanged || dialogs.MayDiscard(Name.Length > 0 ? Name : "The new hybrid");

    void Show(HybridFile opened, string? path)
    {
        Fill(() =>
        {
            (file, SavedAs, Name, Problem) = (opened, path, opened.Name, null);
            (colours[Sex.Female], colours[Sex.Male]) = (opened.Look.Female, opened.Look.Male);
            Body = opened.Look.Body is { } body ? Known(body) : null;
            foreach (var part in Parts)
            {
                var choice = opened.Look.Parts.GetValueOrDefault(part.Part) ?? new(null);
                part.Fill(choice.From is { } from ? Known(from) : null, choice);
            }
        });
        IsChanged = false;
    }

    /// <summary>Changes many things at once, and only then looks at the result.</summary>
    void Fill(Action change)
    {
        filling = true;
        change();
        filling = false;
        OfferFittingParts();
        Update();
    }

    partial void OnNameChanged(string value) => IsChanged |= !filling;
    partial void OnSexChanged(Sex value) => Update();
    partial void OnBodyChanged(DinosaurChoice? value)
    {
        if (!filling) OfferFittingParts();
        Changed();
    }

    void OfferFittingParts()
    {
        foreach (var part in Parts) part.Offer(Body, Dinosaurs);
    }

    void Changed()
    {
        if (filling) return;
        IsChanged = true;
        Update();
    }

    internal Rgb? Chosen(Func<Colours, Rgb?> which) => which(colours[Sex]);

    internal void Choose(Func<Colours, Colours> change)
    {
        colours[Sex] = change(colours[Sex]);
        Changed();
    }

    void Update()
    {
        if (filling) return;
        wanted = (Look, Sex);
        OnPropertyChanged(nameof(HasPattern));
        foreach (var colour in Colours) colour.Refresh();
        if (Settled.IsCompleted) Settled = Work();
    }

    async Task Work()
    {
        IsBusy = true;
        while (wanted is var (look, sex))
        {
            wanted = null;
            var (with, before) = (builder, Shown);
            try
            {
                Shown = look.Body is null ? null : await Task.Run(() => ShownHybrid.Make(with, look, sex, before));
                Problem = null;
            }
            catch (Exception e) when (e is HybridException or IOException or InvalidDataException or UnauthorizedAccessException)
            {
                Problem = e.Message;
            }
            foreach (var part in Parts) part.Problem = Shown?.Hybrid.Body.Problems.GetValueOrDefault(part.Part);
            foreach (var colour in Colours) colour.Refresh();
        }
        IsBusy = false;
    }
}
