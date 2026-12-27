using System.Text.Json;
using Chimera.Core.Hybrids;
using Chimera.Core.Painting;
using Chimera.Core.Parts;

namespace Chimera.Core.Library;

/// <summary>What is known about an imported dinosaur without loading it.</summary>
/// <param name="SourceSize">Of the game's files it was made from, together with the next to notice when the game has others.</param>
/// <param name="ReaderVersion">Of the import that made it.</param>
public sealed record Entry(string ModelId, string DisplayName = "", string Species = "", string? Sex = null, string Pack = "",
    long SourceSize = 0, DateTime SourceNewestWriteUtc = default, int ReaderVersion = 0)
{
    internal string Group => Species.Length > 0 ? Species : ModelId;
}

/// <summary>The dinosaurs imported from the game, one folder for each.</summary>
public sealed class DinosaurLibrary(string folder)
{
    public const string EntryFile = "entry.json", BodyFile = "body.glb", SkeletonFile = "skeleton.json";

    static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

    /// <summary>Every dinosaur that was imported completely, by name.</summary>
    public IReadOnlyList<Entry> List() => !Directory.Exists(folder) ? [] :
        [.. Directory.EnumerateDirectories(folder).Select(Read).OfType<Entry>().OrderBy(e => e.DisplayName, StringComparer.CurrentCultureIgnoreCase)];

    public string FolderOf(string modelId) => Path.Combine(folder, modelId.Replace("/", "__"));

    /// <summary>The model to show for a sex: that sex's own, else the one for both, else the female. Null if it isn't imported.</summary>
    public Entry? ForSex(string modelId, Sex sex)
    {
        if (Read(FolderOf(modelId)) is not { } named) return null;
        var same = List().Where(e => e.Pack == named.Pack && e.Group == named.Group).ToList();
        return same.Find(e => e.Sex == sex.ToString()) ?? same.Find(e => e.Sex is not ("Female" or "Male")) ?? same.Find(e => e.Sex == "Female") ?? named;
    }

    public Dinosaur Load(string modelId)
    {
        var at = FolderOf(modelId);
        var skeleton = SkeletonFileReader.Read(Path.Combine(at, SkeletonFile));
        var pieces = GlbFile.Read(Path.Combine(at, BodyFile)).Select(p => p.WithTidyWeights(skeleton.Names.Length)).ToArray();
        return new(modelId, pieces, skeleton);
    }

    /// <summary>Only which parts a dinosaur has and how it stands, which is much quicker than loading it.</summary>
    public BodyPlan LoadPlan(string modelId) => new(modelId, SkeletonFileReader.Read(Path.Combine(FolderOf(modelId), SkeletonFile)));

    /// <summary>The dinosaur's textures. Null if it came without any.</summary>
    public SkinImages? LoadSkin(string modelId) => SkinImages.Load(FolderOf(modelId));

    /// <summary>What feathers and such look like, by the name of their material.</summary>
    public IReadOnlyDictionary<string, Coat> LoadCoats(string modelId) => SkinImages.LoadCoats(FolderOf(modelId));

    /// <summary>Whether a dinosaur was imported before imports kept what feathers look like, and has some.</summary>
    public bool LacksFeathers(Entry imported)
    {
        if (imported.ReaderVersion >= Importer.WithFeathers) return false;
        try
        {
            return GlbFile.HasOtherPieces(Path.Combine(FolderOf(imported.ModelId), BodyFile));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException or KeyNotFoundException or InvalidOperationException)
        {
            return true;        // damaged, so another import can only help
        }
    }

    public string? NormalMapOf(string modelId) => Path.Combine(FolderOf(modelId), "normal.png") is var file && File.Exists(file) ? file : null;

    static Entry? Read(string folder)
    {
        try
        {
            if (!File.Exists(Path.Combine(folder, BodyFile))) return null;
            var entry = JsonSerializer.Deserialize<Entry>(File.ReadAllText(Path.Combine(folder, EntryFile)), Json);
            return string.IsNullOrWhiteSpace(entry?.ModelId) ? null : entry;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException)
        {
            return null;        // half imported, or not a dinosaur at all
        }
    }
}
