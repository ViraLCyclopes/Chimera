using System.Text.RegularExpressions;

namespace Chimera.Core.Animation;

/// <summary>Names of animations for people: "standidle01" is "Stand idle 1", among those for resting.</summary>
/// <param name="animals">The names of species, as the game writes them. They turn up in the names of fights and hunts.</param>
public sealed partial class ClipNames(IEnumerable<string> animals)
{
    // Every word the game's names are made of, apart from single letters, numbers and species.
    const string Words = """
        aggressive airlift alert alt ambush ankylo attack back bait bank bindpose breach breathe calm carcass cc ceratopsian ceratopsid ceratopsidae chase climb collapse
        damaged death defend die dive down drink drop eat egg end enter exit fail fall fast feed fence fight finish fish flank flap flee fly forward from gain glide gliding goat
        graze ground gunner hadrosaur hadrosauridae hatch hatchery heli herbivore high hop hover huge human hunt hurt idle in injured inspect interact interaction investigate jump
        juvenile jw jwr kill killed land large leap left lie live loop low lunge medium mid move nest off on out pachycephalosaur pachycephalosauridae pack panic partial paw peck
        plus pounce preen prey pterosaur ragdoll react rest reverse right roar roll run sauropod scratch shake sick side sit sleep slide slow small sniff social spot stagger stalk
        stand start static stegosauridae step stomp stop strafe struggle success surface swim swipe tail take taunt territory theropod throw thrown thyreo tiny to tuna turn
        up var vehicle vertical wade wake walk water winch
        """;

    const string Other = "Other";

    /// <summary>What an animation is about, in the order for a list.</summary>
    public static readonly IReadOnlyList<string> Groups = ["Resting", "Moving", "Swimming", "Eating and drinking", "Social", "Fighting", "Hunting", Other];

    /// <summary>The first of these with one of its words in the name.</summary>
    static readonly (string Group, string[] Words)[] About =
    [
        ("Social", ["social"]), ("Hunting", ["hunt", "pounce", "stalk", "jump"]), ("Fighting", ["fight", "attack", "defend", "struggle"]),
        ("Eating and drinking", ["eat", "drink", "feed", "graze"]), ("Swimming", ["swim", "dive", "breach"]),
        ("Moving", ["walk", "run", "fly", "turn", "climb"]), ("Resting", ["stand", "rest", "sleep", "idle", "preen"]),
    ];

    readonly Dictionary<string, string> known = Words.Split((char[])[' ', '\r', '\n'], StringSplitOptions.RemoveEmptyEntries).ToDictionary(w => w)
        .Concat(animals.DistinctBy(a => a.ToLowerInvariant()).Select(a => new KeyValuePair<string, string>(a.ToLowerInvariant(), a)))
        .DistinctBy(w => w.Key).ToDictionary();

    public (string Label, string Group) Of(string name)
    {
        var parts = name.Split('_', StringSplitOptions.RemoveEmptyEntries).Select(Split).ToList();
        var words = parts.OfType<string[]>().SelectMany(w => w).ToHashSet();
        var group = About.FirstOrDefault(g => g.Words.Any(words.Contains), (Other, [])).Group;
        if (parts.Contains(null) || parts.Count == 0) return (name, group);
        var label = string.Join(", ", parts.Select(p => string.Join(' ', p!.Select(Show))));
        return (char.ToUpperInvariant(label[0]) + label[1..], group);
    }

    string Show(string word) => word.Length == 1 && char.IsLetter(word[0]) ? word.ToUpperInvariant() : known.GetValueOrDefault(word, word.TrimStart('0'));

    /// <summary>As few words as possible. Null if there is something in it that is none.</summary>
    string[]? Split(string text)
    {
        var best = new string[]?[text.Length + 1];
        best[0] = [];
        for (var from = 0; from < text.Length; from++)
        {
            if (best[from] is not { } before) continue;
            foreach (var length in Lengths(text, from))
                if (best[from + length] is not { } other || other.Length > before.Length + 1) best[from + length] = [.. before, text.Substring(from, length)];
        }
        return best[^1];
    }

    IEnumerable<int> Lengths(string text, int from)
    {
        if (Number().Match(text, from) is { Success: true } number) return [number.Length];
        return Enumerable.Range(1, text.Length - from).Where(n => n == 1 ? from > 0 : known.ContainsKey(text.Substring(from, n)));
    }

    [GeneratedRegex(@"\G\d+")] private static partial Regex Number();
}
