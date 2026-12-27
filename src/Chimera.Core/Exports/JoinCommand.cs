using Chimera.Core.Hybrids;
using Chimera.Core.Library;

namespace Chimera.Core.Exports;

/// <summary>Joins a saved hybrid and writes it as a plain folder. The export scripts call this.</summary>
public static class JoinCommand
{
    const string Usage = "Usage: <hybrid.json> <out folder> <female|male> <all|thickness> [library folder]";

    /// <returns>The exit code: 0 if it went well.</returns>
    public static int Run(string[] args)
    {
        if (args.Length < 4)
        {
            Console.Error.WriteLine(Usage);
            return 2;
        }
        try
        {
            var library = args.Length > 4 ? args[4] : Places.Library;
            var (file, sex) = (HybridFile.Open(args[0]), args[2] == "male" ? Sex.Male : Sex.Female);
            Bundle.Write(args[1], file, new HybridBuilder(new DinosaurLibrary(library)).Build(file.Look, sex, args[3] == "thickness"), sex);
            return 0;
        }
        catch (Exception e) when (e is HybridException or InvalidDataException or IOException or UnauthorizedAccessException)
        {
            Console.Error.WriteLine(e.Message);
            return 1;
        }
    }
}
