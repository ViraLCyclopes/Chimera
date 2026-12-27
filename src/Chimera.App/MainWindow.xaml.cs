using System.ComponentModel;
using System.Windows;
using Chimera.Core.Animation;
using Chimera.Core.Hybrids;
using Chimera.Core.Library;
using CommunityToolkit.Mvvm.ComponentModel;

namespace Chimera.App;

/// <summary>What the window shows.</summary>
public sealed class MainModel : ObservableObject
{
    public MainModel(IDialogs dialogs, Func<string?> askExport)
    {
        Editor = new(new(Places.Library), dialogs);
        Animation = new(Editor, () => new(Places.Animations, Places.AnimationReader, Places.Setting("game") is { } game ? GameFolder.DataOf(game) : null), Places.Decoder);
        Export = new(Editor, askExport);
        Import = new(Places.Library, Places.Reader, Editor.Reload);
        Editor.PropertyChanged += (_, e) =>
        {
            if (e.PropertyName == nameof(Editor.Sex)) OnPropertyChanged("");
            if (e.PropertyName == nameof(Editor.Problem)) OnPropertyChanged(nameof(HasProblem));
        };
        Export.PropertyChanged += (_, _) => OnPropertyChanged(nameof(HasExport));
        Animation.PropertyChanged += (_, _) =>
        {
            foreach (var name in new[] { nameof(HasAnimations), nameof(IsAnimated), nameof(PauseIcon), nameof(PauseText) }) OnPropertyChanged(name);
        };
    }

    public HybridEditor Editor { get; }
    public AnimationModel Animation { get; }
    public ExportModel Export { get; }
    public ImportModel Import { get; }
    public bool HasProblem => Editor.Problem is not null;
    public bool HasAnimations => Animation.Choices.Count > 0;
    public bool IsAnimated => Animation.Selected is not null;
    public string PauseIcon => Animation.IsPaused ? "\uE768" : "\uE769";
    public string PauseText => Animation.IsPaused ? "Play" : "Pause";
    public bool HasExport => Export.Made is not null && !Export.IsRunning;
    public bool IsFemale { get => Editor.Sex == Sex.Female; set => Editor.Sex = value ? Sex.Female : Sex.Male; }
    public bool IsMale { get => !IsFemale; set => IsFemale = !value; }
}

public partial class MainWindow : Window
{
    readonly MainModel model;

    public MainWindow()
    {
        model = new(new Dialogs(this), () => Dialogs.AskFolder("Choose the folder of an export", ExportModel.Folder));
        DataContext = model;
        InitializeComponent();
        model.Editor.PropertyChanged += (_, e) =>
        {
            if (e.PropertyName is nameof(HybridEditor.Dinosaurs) or nameof(HybridEditor.Body)) ShowEmpty();
            if (e.PropertyName is nameof(HybridEditor.Name) or nameof(HybridEditor.IsChanged)) Title = TitleOf(model.Editor);
        };
        Loaded += async (_, _) => await Begin();
    }

    /// <summary>Fills in the places that can be found, reads the library, and opens the file the program was started with.</summary>
    public async Task Begin(string? file = null)
    {
        if (Places.Setting("game") is null && GameFolder.Find() is { } game) Places.Set("game", game);
        if (Places.Setting("blender") is null && BlenderFinder.Find() is { } blender) Places.Set("blender", blender);
        await model.Editor.Reload();
        ShowEmpty();
        file ??= Environment.GetCommandLineArgs().Skip(1).FirstOrDefault(a => a.EndsWith(HybridFile.Suffix, StringComparison.OrdinalIgnoreCase));
        if (file is not null) model.Editor.Open(file);
    }

    static string TitleOf(HybridEditor editor) => (editor.Name.Length > 0 ? $"{editor.Name}{(editor.IsChanged ? " (not saved)" : "")} - " : "") + "Chimera";

    void ShowEmpty()
    {
        var none = model.Editor.Dinosaurs.Count == 0;
        Empty.Visibility = none || model.Editor.Body is null ? Visibility.Visible : Visibility.Collapsed;
        EmptyButton.Visibility = none ? Visibility.Visible : Visibility.Collapsed;
        (EmptyTitle.Text, EmptyText.Text) = none ? ("No dinosaurs yet", "Chimera makes hybrids out of the dinosaurs in your game. Bring them in first; the game's files are only read.")
            : ("Choose a body", "Pick the dinosaur your hybrid stands on, on the left. Then give it parts of others.");
    }

    async void OnImport(object sender, RoutedEventArgs e)
    {
        ShowOverlay(ImportScreen);
        await model.Import.Look(Places.Setting("game") is { } game ? GameFolder.DataOf(game) : null);
    }

    void OnSettings(object sender, RoutedEventArgs e)
    {
        SettingsScreen.Read();
        ShowOverlay(SettingsScreen);
    }

    void ShowOverlay(UIElement screen)
    {
        foreach (var one in new UIElement[] { ImportScreen, SettingsScreen }) one.Visibility = one == screen ? Visibility.Visible : Visibility.Collapsed;
        Overlay.Visibility = Visibility.Visible;
    }

    void OnCloseOverlay(object? sender, EventArgs e) => Overlay.Visibility = Visibility.Collapsed;

    void OnResetView(object sender, RoutedEventArgs e) => View.ResetView();

    protected override void OnClosing(CancelEventArgs e)
    {
        e.Cancel = !model.Editor.MayLeave();
        if (!e.Cancel)
        {
            model.Import.Stop();
            model.Export.Stop();
        }
        base.OnClosing(e);
    }
}
