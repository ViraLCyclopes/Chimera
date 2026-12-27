using System.ComponentModel;
using System.Diagnostics;
using System.Text.Json;
using Chimera.Core.Library;
using Chimera.Core.Models;

namespace Chimera.Core.Animation;

/// <summary>An animation in the list of a body.</summary>
public sealed record Clip(string Name, float Seconds, int Layout, int Database, long Offset, int Size);

/// <summary>The animations of a body as read_animations.py wrote them, still packed.</summary>
public sealed class BodyClips
{
    const string About = "clips.json", Data = "clips.bin";

    record Range(long Offset, int Size);

    record Stored(string Owner, long OwnerSize, string[][] Layouts, Range[] Databases, Clip[] Clips);

    static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

    readonly string folder;
    readonly Stored stored;

    BodyClips(string folder, Stored stored, Skeleton skeleton) => (this.folder, this.stored, Skeleton) = (folder, stored, skeleton);

    public static BodyClips Open(string folder)
    {
        var file = Path.Combine(folder, About);
        try
        {
            var stored = JsonSerializer.Deserialize<Stored>(File.ReadAllText(file), Json);
            if (stored is not { Owner: not null, Layouts: not null, Databases: not null, Clips: not null }) throw new InvalidDataException("The list of animations is damaged.");
            return new(folder, stored, SkeletonFileReader.Read(file));
        }
        catch (JsonException e)
        {
            throw new InvalidDataException("The list of animations is damaged.", e);
        }
    }

    /// <summary>The dinosaur they were made for, and the size of its archive in the game then.</summary>
    public (string ModelId, long ArchiveSize) Owner => (stored.Owner, stored.OwnerSize);
    public Skeleton Skeleton { get; }
    public IReadOnlyList<Clip> Clips => stored.Clips;

    /// <summary>Unpacks an animation.</summary>
    /// <param name="decoder">cobra-tools' program for that. It takes a file with one animation and the database it belongs to.</param>
    public Motion Unpack(Clip clip, string decoder)
    {
        var work = Directory.CreateTempSubdirectory("chimera_clip_").FullName;
        try
        {
            var packed = Path.Combine(work, "clip.bin");
            var database = stored.Databases[clip.Database];
            File.WriteAllBytes(packed, [.. Take(clip.Offset, clip.Size), .. Take(database.Offset, database.Size)]);
            using var process = Process.Start(new ProcessStartInfo(decoder, [packed, Path.Combine(work, "clip")]) { UseShellExecute = false, CreateNoWindow = true })!;
            process.WaitForExit();
            var unpacked = Path.Combine(work, "clip.0.jacl");
            if (process.ExitCode != 0 || !File.Exists(unpacked)) throw new InvalidDataException("The animation couldn't be unpacked.");
            return Motion.Read(File.ReadAllBytes(unpacked), clip.Seconds, stored.Layouts[clip.Layout]);
        }
        catch (Win32Exception e)
        {
            throw new InvalidDataException($"The part that unpacks animations did not start. An antivirus may be blocking it. {e.Message}", e);
        }
        finally
        {
            Directory.Delete(work, true);
        }
    }

    byte[] Take(long offset, int size)
    {
        var part = new byte[size];
        using var data = File.OpenRead(Path.Combine(folder, Data));
        data.Position = offset;
        data.ReadExactly(part);
        return part;
    }
}
