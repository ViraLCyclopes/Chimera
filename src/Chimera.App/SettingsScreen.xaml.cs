using System.Windows;
using System.Windows.Controls;
using Chimera.Core.Library;
using CommunityToolkit.Mvvm.ComponentModel;
using Microsoft.Win32;

namespace Chimera.App;

/// <summary>One place that Chimera needs to know.</summary>
public sealed partial class PlaceSetting(string key, string title, string about, Func<string, bool> isRight, string wrong, bool isFile = false) : ObservableObject
{
    public string Title => title;
    public string About => about;
    public string Value => Places.Setting(key) ?? "";
    [ObservableProperty] public partial string? Problem { get; private set; }

    public void Choose()
    {
        if (isFile)
        {
            var ask = new OpenFileDialog { Title = title, Filter = "blender.exe|blender.exe" };
            if (ask.ShowDialog() == true) Take(ask.FileName);
        }
        else if (Dialogs.AskFolder(title, Value) is { } folder) Take(folder);
    }

    public void Take(string chosen)
    {
        Problem = isRight(chosen) ? null : wrong;
        if (Problem is null) Places.Set(key, chosen);
        OnPropertyChanged(nameof(Value));
    }
}

public partial class SettingsScreen : UserControl
{
    public SettingsScreen() => InitializeComponent();

    public event EventHandler? CloseWanted;

    public void Read() => Rows.ItemsSource = new PlaceSetting[]
    {
        new("game", "Game", "The folder of Jurassic World Evolution 3.", GameFolder.IsGame, "That folder doesn't have the game in it."),
        new("blender", "Blender", "Used for the exports.", File.Exists, "That isn't Blender.", isFile: true),
        new("exports", "Exports", "Where exported hybrids go. Without a choice that is Documents\\Chimera\\Exports.", Directory.Exists, "That folder doesn't exist."),
        new("originals", "Original dinosaurs", "Only if a mod replaced a dinosaur's files in the game: a folder with a copy of the original files.", Directory.Exists, "That folder doesn't exist."),
    };

    void OnChoose(object sender, RoutedEventArgs e) => ((PlaceSetting)((FrameworkElement)sender).DataContext).Choose();

    void OnClose(object sender, RoutedEventArgs e) => CloseWanted?.Invoke(this, EventArgs.Empty);
}
