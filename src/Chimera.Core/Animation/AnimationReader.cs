using System.ComponentModel;
using Chimera.Core.Library;

namespace Chimera.Core.Animation;

/// <summary>Why a body can't be animated, in words for the user.</summary>
public sealed class AnimationException(string message) : Exception(message);

/// <summary>Finds the animations of a body. read_animations.py takes them out of the game the first time; from then on they are kept.</summary>
/// <param name="gameData">Where the game's archives are; null if it isn't known.</param>
public sealed class AnimationReader(string folder, ReaderProgram reader, string? gameData)
{
    public async Task<BodyClips> Read(string modelId, CancellationToken stop)
    {
        var place = Path.Combine(folder, modelId.Replace("/", "__"));
        if (await Task.Run(() => Kept(place), stop) is { } kept) return kept;
        if (gameData is null) throw new AnimationException("The game wasn't found. Choose its folder in the settings.");
        try
        {
            var (worked, _, problem) = await PythonProgram.Run(reader, [modelId, place], stop);
            if (!worked) throw new AnimationException(problem.Trim().Split('\n')[^1].Trim());
            return await Task.Run(() => BodyClips.Open(place), stop);
        }
        catch (Exception e) when (e is Win32Exception or IOException or InvalidDataException or UnauthorizedAccessException)
        {
            throw new AnimationException($"The animations couldn't be read. {e.Message}");
        }
    }

    /// <summary>Those that were read before, unless the game has other ones by now.</summary>
    BodyClips? Kept(string place)
    {
        try
        {
            var kept = BodyClips.Open(place);
            var archive = gameData is null ? null : new FileInfo(Path.Combine(gameData, kept.Owner.ModelId + ".ovl"));
            return archive is null || archive.Exists && archive.Length == kept.Owner.ArchiveSize ? kept : null;
        }
        catch (Exception e) when (e is IOException or InvalidDataException or UnauthorizedAccessException)
        {
            return null;
        }
    }
}
