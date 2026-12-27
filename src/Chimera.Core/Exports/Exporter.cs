using System.ComponentModel;
using Chimera.Core.Hybrids;
using Chimera.Core.Library;

namespace Chimera.Core.Exports;

/// <summary>Why an export didn't work, in words for the user.</summary>
public sealed class ExportException(string message) : Exception(message);

public enum ExportKind { Preview, Rig }

/// <summary>Runs chimera.py, which makes the exports.</summary>
public sealed class Exporter(string python, string script)
{
    /// <summary>The hybrid as a model. Returns the folder it is in.</summary>
    public Task<string> Export(ExportKind kind, string hybrid, Sex sex, string into, CancellationToken stop) =>
        Run([kind.ToString().ToLowerInvariant(), hybrid, "--sex", sex.ToString().ToLowerInvariant(), "--out", into], stop);

    /// <summary>A copy of an export with one UV map and one set of textures. Returns its folder.</summary>
    public Task<string> Combine(string export, CancellationToken stop) => Run(["combine", export], stop);

    async Task<string> Run(string[] what, CancellationToken stop)
    {
        try
        {
            var (worked, said, problem) = await PythonProgram.Run(new(python, script), what, stop);
            return worked ? said.Split('\n').Select(l => l.Trim()).Last(l => l.StartsWith(Done, StringComparison.Ordinal))[Done.Length..] : throw new ExportException(Reason(problem));
        }
        catch (Win32Exception e)
        {
            throw new ExportException($"The export did not start. An antivirus may be blocking it. {e.Message}");
        }
    }

    const string Done = "Written to ";

    /// <summary>The script's own message, or the last lines if something unexpected went wrong.</summary>
    static string Reason(string said) => said.Contains("Traceback") ? "Something unexpected went wrong:\n" + string.Join('\n', said.Trim().Split('\n').TakeLast(6)) : said.Trim();
}
