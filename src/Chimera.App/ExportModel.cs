using System.Diagnostics;
using Chimera.Core.Exports;
using Chimera.Core.Hybrids;
using Chimera.Core.Library;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace Chimera.App;

/// <summary>The card with the exports.</summary>
public sealed partial class ExportModel : ObservableObject
{
    readonly HybridEditor editor;
    readonly Func<string?> askFolder;
    CancellationTokenSource? running;

    public ExportModel(HybridEditor editor, Func<string?> askFolder)
    {
        (this.editor, this.askFolder) = (editor, askFolder);
        editor.PropertyChanged += (_, e) =>
        {
            if (e.PropertyName == nameof(editor.Body)) StartCommand.NotifyCanExecuteChanged();
        };
    }

    /// <summary>On the game's own rig, instead of exactly as it is shown.</summary>
    [ObservableProperty] public partial bool OnRig { get; set; } = true;

    /// <summary>Also make a copy with one UV map and one set of textures.</summary>
    [ObservableProperty] public partial bool AlsoCombine { get; set; } = true;
    [ObservableProperty] public partial bool IsRunning { get; private set; }
    [ObservableProperty] public partial string Status { get; private set; } = "";

    /// <summary>The folder that was made last.</summary>
    [ObservableProperty] public partial string? Made { get; private set; }

    public static string Folder => Places.Setting("exports") ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "Chimera", "Exports");

    static Exporter Exporter => new(Places.Reader.Python, Places.ExportScript);

    bool HasBody => editor.Body is not null;

    [RelayCommand(CanExecute = nameof(HasBody))]
    public Task Start() => Run(async stop =>
    {
        var file = Path.Combine(Path.GetTempPath(), $"chimera_{Guid.NewGuid():N}{HybridFile.Suffix}");
        try
        {
            await editor.Write(file);
            Directory.CreateDirectory(Folder);
            Status = "Making the model…";
            Made = await Exporter.Export(OnRig ? ExportKind.Rig : ExportKind.Preview, file, editor.Sex, Folder, stop);
        }
        finally
        {
            File.Delete(file);
        }
        if (AlsoCombine) await Combine(Made, stop);
    });

    /// <summary>For an export that was made before, and perhaps changed in Blender since.</summary>
    [RelayCommand]
    public Task CombineOther() => askFolder() is { } export ? Run(stop => Combine(export, stop)) : Task.CompletedTask;

    async Task Combine(string export, CancellationToken stop)
    {
        Status = "Combining the textures…";
        Made = await Exporter.Combine(export, stop);
    }

    async Task Run(Func<CancellationToken, Task> work)
    {
        if (IsRunning) return;
        using var stop = running = new();
        (IsRunning, Made) = (true, null);
        try
        {
            await work(stop.Token);
            Status = "Done: " + Path.GetFileName(Made);
        }
        catch (OperationCanceledException)
        {
            Status = "Stopped.";
        }
        catch (Exception e) when (e is ExportException or IOException or UnauthorizedAccessException)
        {
            Status = e.Message;
        }
        (IsRunning, running) = (false, null);
    }

    [RelayCommand]
    public void Stop() => running?.Cancel();

    [RelayCommand]
    void OpenFolder()
    {
        if (Directory.Exists(Made)) Process.Start(new ProcessStartInfo(Made) { UseShellExecute = true });
    }
}
