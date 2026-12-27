using System.Windows;
using Chimera.Core.Hybrids;
using Microsoft.Win32;

namespace Chimera.App;

/// <summary>Windows' own windows for files and questions.</summary>
sealed class Dialogs(Window owner) : IDialogs
{
    const string Kind = "Hybrid (*.hybrid.json)|*.hybrid.json";

    static string Folder => Directory.CreateDirectory(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "Chimera")).FullName;

    public string? AskOpen()
    {
        var ask = new OpenFileDialog { Filter = Kind, InitialDirectory = Folder };
        return ask.ShowDialog(owner) == true ? ask.FileName : null;
    }

    public string? AskSave(string name)
    {
        var clean = string.Concat(name.Select(c => Path.GetInvalidFileNameChars().Contains(c) ? '_' : c));
        var ask = new SaveFileDialog { Filter = Kind, InitialDirectory = Folder, FileName = clean + HybridFile.Suffix };
        return ask.ShowDialog(owner) == true ? ask.FileName : null;
    }

    public bool MayDiscard(string name) =>
        MessageBox.Show(owner, $"{name} has changes that aren't saved. Go on without saving them?", "Chimera", MessageBoxButton.YesNo, MessageBoxImage.Question, MessageBoxResult.No) == MessageBoxResult.Yes;

    public static string? AskFolder(string title, string? at = null)
    {
        var ask = new OpenFolderDialog { Title = title, InitialDirectory = Directory.Exists(at) ? at : "" };
        return ask.ShowDialog() == true ? ask.FolderName : null;
    }
}
