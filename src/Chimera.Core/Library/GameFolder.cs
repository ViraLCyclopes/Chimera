using System.Text;
using System.Text.RegularExpressions;
using Microsoft.Win32;

namespace Chimera.Core.Library;

/// <summary>A dinosaur as the game has it.</summary>
/// <param name="Entry">What the library will say about it.</param>
/// <param name="Files">The archive and the files that belong to it.</param>
public sealed record GameDinosaur(Entry Entry, string Archive, IReadOnlyList<string> Files);

/// <summary>Finds the game, and the dinosaurs in it. Nothing is opened: names and sizes are enough.</summary>
public static class GameFolder
{
    const string Game = "Jurassic World Evolution 3";

    /// <summary>The game's folder, by way of Steam. Null if it isn't installed.</summary>
    public static string? Find() => Registry.GetValue(@"HKEY_CURRENT_USER\Software\Valve\Steam", "SteamPath", null) is string steam ? Find(steam) : null;

    public static string? Find(string steam)
    {
        var known = Path.Combine(steam, "steamapps", "libraryfolders.vdf");
        var more = File.Exists(known) ? Regex.Matches(File.ReadAllText(known), "\"path\"\\s+\"([^\"]+)\"").Select(m => m.Groups[1].Value.Replace(@"\\", @"\")) : [];
        return more.Prepend(steam).Select(f => Path.GetFullPath(Path.Combine(f, "steamapps", "common", Game))).FirstOrDefault(IsGame);
    }

    public static bool IsGame(string folder) => Directory.Exists(DataOf(folder));

    /// <summary>Where a game's archives are.</summary>
    public static string DataOf(string game) => Path.Combine(game, "Win64", "ovldata");

    /// <summary>Every dinosaur in the game and its mods, by name. A species is one folder, or has one for each sex.</summary>
    public static IReadOnlyList<GameDinosaur> Dinosaurs(string data)
    {
        var found = from pack in Directory.EnumerateDirectories(data)
                    from habitat in new[] { "Land", "Air", "Water" }
                    let all = Path.Combine(pack, "Dinosaurs", habitat)
                    where Directory.Exists(all)
                    from species in Directory.EnumerateDirectories(all)
                    let name = Path.GetFileName(species)
                    where !name.Equals("Shared", StringComparison.OrdinalIgnoreCase)
                    from place in SexesOf(species)
                    from archive in ArchivesOf(place.Folder, name)
                    select Describe(data, archive, name, place.Sex, Path.GetFileName(pack));
        return [.. found.OrderBy(d => d.Entry.DisplayName, StringComparer.CurrentCultureIgnoreCase)];
    }

    static IEnumerable<(string? Sex, string Folder)> SexesOf(string species)
    {
        (string? Sex, string Folder)[] own = [.. new[] { "Male", "Female" }.Select(s => (s, Path.Combine(species, s))).Where(s => Directory.Exists(s.Item2))];
        return own.Length > 0 ? own : [(null, species)];
    }

    /// <summary>The archives named after the species, or all if none is.</summary>
    static string[] ArchivesOf(string folder, string species)
    {
        var all = Directory.GetFiles(folder, "*.ovl");
        string[] own = [.. all.Where(a => Path.GetFileName(a).StartsWith(species, StringComparison.OrdinalIgnoreCase))];
        return own.Length > 0 ? own : all;
    }

    static GameDinosaur Describe(string data, string archive, string species, string? sex, string pack)
    {
        var streams = Path.GetFileNameWithoutExtension(archive) + ".ovs.";
        FileInfo[] files = [.. Directory.EnumerateFiles(Path.GetDirectoryName(archive)!)
            .Where(f => f.Equals(archive, StringComparison.OrdinalIgnoreCase) || Path.GetExtension(f).Equals(".aux", StringComparison.OrdinalIgnoreCase)
                || Path.GetFileName(f).StartsWith(streams, StringComparison.OrdinalIgnoreCase))
            .Order(StringComparer.OrdinalIgnoreCase).Select(f => new FileInfo(f))];
        var id = Path.ChangeExtension(Path.GetRelativePath(data, archive), null).Replace('\\', '/').ToLowerInvariant();
        return new(new(id, SplitWords(species) + (sex is null ? "" : $" — {sex}"), species, sex, pack, files.Sum(f => f.Length), files.Max(f => f.LastWriteTimeUtc)),
            archive, [.. files.Select(f => f.FullName)]);
    }

    /// <summary>"IndominusRex" as "Indominus Rex".</summary>
    static string SplitWords(string name)
    {
        var text = new StringBuilder();
        for (var i = 0; i < name.Length; i++)
        {
            if (i > 0 && (char.IsUpper(name[i]) && char.IsLower(name[i - 1]) || char.IsDigit(name[i]) && char.IsLetter(name[i - 1]))) text.Append(' ');
            text.Append(name[i] == '_' ? ' ' : name[i]);
        }
        return text.ToString().Trim();
    }
}
