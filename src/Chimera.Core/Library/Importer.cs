using System.ComponentModel;
using System.Diagnostics;
using System.Runtime.CompilerServices;
using System.Text;
using System.Text.Json;

namespace Chimera.Core.Library;

/// <summary>Incomplete: an earlier version of Chimera imported it, without its feathers.</summary>
public enum ImportState { New, Incomplete, Changed, Ready }

/// <summary>One dinosaur is finished, or could not be read.</summary>
public sealed record ImportStep(string ModelId, string Name, int Done, int Total, string? Problem);

/// <summary>The whole import could not go on.</summary>
public sealed class ImportException(string message) : Exception(message);

/// <summary>Brings dinosaurs from the game into the library. import_dinosaurs.py does the reading, in a process of its own.</summary>
public sealed class Importer(string library, ReaderProgram reader)
{
    /// <summary>Goes up when import_dinosaurs.py starts to write something else.</summary>
    public const int ReaderVersion = 2;

    /// <summary>The first version that keeps what feathers look like.</summary>
    internal const int WithFeathers = 2;

    static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

    public static ImportState StateOf(GameDinosaur game, Entry? imported, DinosaurLibrary library) => imported is null ? ImportState.New
        : (imported.SourceSize, imported.SourceNewestWriteUtc) != (game.Entry.SourceSize, game.Entry.SourceNewestWriteUtc) ? ImportState.Changed
        : library.LacksFeathers(imported) ? ImportState.Incomplete : ImportState.Ready;

    /// <param name="all">Every dinosaur of the game: one without a skin of its own gets the other sex's.</param>
    public async IAsyncEnumerable<ImportStep> Run(IReadOnlyList<GameDinosaur> chosen, IReadOnlyList<GameDinosaur> all, [EnumeratorCancellation] CancellationToken stop)
    {
        if (chosen.Count == 0) yield break;
        using var alone = OnlyOne();
        var unfinished = Path.Combine(library, ".unfinished");
        CleanUp(unfinished);        // of an import that was cut off
        var job = Path.Combine(Directory.CreateDirectory(unfinished).FullName, "job.json");
        await File.WriteAllTextAsync(job, JsonSerializer.Serialize(new
        {
            library,
            dinosaurs = chosen.Select(d => new { entry = d.Entry with { ReaderVersion = ReaderVersion }, d.Archive, d.Files, otherSex = OtherSex(d, all)?.Files }),
        }, Json), stop);
        using var process = Start(job);
        var said = new StringBuilder();
        process.ErrorDataReceived += (_, line) => { lock (said) said.AppendLine(line.Data); };
        process.BeginErrorReadLine();
        try
        {
            var done = 0;
            while (await process.StandardOutput.ReadLineAsync(stop) is { } line)
                if (JsonSerializer.Deserialize<Message>(line, Json) is { } message)
                    yield return new(message.ModelId, message.Name, ++done, chosen.Count, message.Problem);
            await process.WaitForExitAsync(stop);
            if (process.ExitCode != 0) throw new ImportException("Reading the game's files stopped: " + LastLines(said));
        }
        finally
        {
            if (!process.HasExited)
            {
                process.Kill(entireProcessTree: true);
                process.WaitForExit(5000);
            }
            CleanUp(unfinished);
        }
    }

    sealed record Message(string ModelId, string Name, string? Problem);

    static GameDinosaur? OtherSex(GameDinosaur one, IReadOnlyList<GameDinosaur> all) => one.Entry.Sex is null ? null
        : all.FirstOrDefault(d => d.Entry.Pack == one.Entry.Pack && d.Entry.Species == one.Entry.Species && d.Entry.Sex is not null && d.Entry.Sex != one.Entry.Sex);

    Process Start(string job)
    {
        var how = new ProcessStartInfo(reader.Python, ["-I", reader.Script, job])
        {
            UseShellExecute = false, CreateNoWindow = true, StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8,
            RedirectStandardOutput = true, RedirectStandardError = true, RedirectStandardInput = true,       // it stops by itself when its input closes
        };
        try
        {
            return Process.Start(how)!;
        }
        catch (Win32Exception e)
        {
            throw new ImportException($"The part that reads the game's files did not start. An antivirus may be blocking it. {e.Message}");
        }
    }

    /// <summary>Holds a file open for as long as an import runs, so that a second one can't start.</summary>
    FileStream OnlyOne()
    {
        Directory.CreateDirectory(library);
        try
        {
            return new(Path.Combine(library, ".importing"), FileMode.Create, FileAccess.Write, FileShare.None, 1, FileOptions.DeleteOnClose);
        }
        catch (IOException)
        {
            throw new ImportException("Another Chimera window is importing already.");
        }
    }

    static void CleanUp(string unfinished)
    {
        try
        {
            if (Directory.Exists(unfinished)) Directory.Delete(unfinished, true);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            // Something still looks at a file in there. The next import tries again.
        }
    }

    static string LastLines(StringBuilder said)
    {
        lock (said) return string.Join(Environment.NewLine, said.ToString().Split('\n', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries).TakeLast(8));
    }
}
