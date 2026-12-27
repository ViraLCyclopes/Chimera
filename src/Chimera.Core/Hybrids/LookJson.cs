using System.Text.Json.Nodes;
using Chimera.Core.Parts;

namespace Chimera.Core.Hybrids;

/// <summary>The "looks" of a hybrid's file, in version 3 of the format. Whatever is odd or missing reads as not chosen.</summary>
public static class LookJson
{
    const int Version = 3, VersionWithoutParts = 2;

    public static Look Read(JsonObject looks)
    {
        var parts = new Dictionary<BodyPart, PartChoice>();
        foreach (var part in BodyParts.All)
            if (ReadPart(looks["parts"], part) is { } choice) parts[part] = choice;
        return new(ReadDinosaur(looks["body"]), parts, ReadColours("female"), ReadColours("male"));

        // Older files have one set of colours for both.
        Colours ReadColours(string sex)
        {
            Rgb? Colour(string name) => Rgb.Parse(Text(looks[sex] as JsonObject, name)) ?? Rgb.Parse(Text(looks["colours"] as JsonObject, name));
            return new(Colour("base"), Colour("pattern"), Colour("accent"), (looks[sex] as JsonObject)?["patternOff"] is JsonValue off && off.TryGetValue<bool>(out var isOff) && isOff);
        }
    }

    /// <summary>Puts a look into the "looks" of a file. Only what changed is touched, so anything unknown in there stays.</summary>
    /// <remarks>A colour that is null for one sex reads back as the shown sex's, so choose all colours of both to keep them apart.</remarks>
    /// <param name="shown">The sex whose colours are also written for programs that know only one set.</param>
    public static void Write(JsonObject looks, Look look, Sex shown)
    {
        foreach (var part in BodyParts.All) WritePart(looks, part, look.Parts.GetValueOrDefault(part)?.Clamped is { IsChanged: true } choice ? choice : null);
        if (looks["parts"] is JsonObject { Count: 0 }) looks.Remove("parts");
        if (looks["version"] is not JsonValue v || !v.TryGetValue<int>(out var version) || version <= Version)
            looks["version"] = looks.ContainsKey("parts") ? Version : VersionWithoutParts;

        if (look.Body is null) looks.Remove("body");
        else looks["body"] = WithDinosaur(looks["body"], look.Body);
        WriteColours(looks, "female", look.Female);
        WriteColours(looks, "male", look.Male);
        WriteColours(looks, "colours", look.For(shown));
    }

    static PartChoice? ReadPart(JsonNode? parts, BodyPart part) => (parts as JsonObject)?[Key(part)] is JsonObject at
        && new PartChoice(ReadDinosaur(at), Percent(at["size"]), Percent(at["length"]), Percent(at["thickness"])).Clamped is { IsChanged: true } choice ? choice : null;

    static void WritePart(JsonObject looks, BodyPart part, PartChoice? choice)
    {
        if (ReadPart(looks["parts"], part) == choice) return;
        if (looks["parts"] is not JsonObject parts) looks["parts"] = parts = [];
        if (choice is null)
        {
            parts.Remove(Key(part));
            return;
        }
        var at = parts[Key(part)] is JsonObject old && ReadDinosaur(old)?.ModelId == choice.From?.ModelId ? old : [];
        if (choice.From is { } from) (at["modelId"], at["name"]) = (from.ModelId, from.Name);
        foreach (var (name, percent) in new[] { ("size", choice.Size), ("length", choice.Length), ("thickness", choice.Thickness) })
            if (percent == 100) at.Remove(name);
            else at[name] = percent;
        parts[Key(part)] = at;
    }

    static DinosaurRef? ReadDinosaur(JsonNode? node) =>
        Text(node as JsonObject, "modelId") is { } id && !string.IsNullOrWhiteSpace(id) ? new(id, Text(node as JsonObject, "name") ?? id) : null;

    static JsonObject WithDinosaur(JsonNode? old, DinosaurRef dinosaur)
    {
        var at = ReadDinosaur(old)?.ModelId == dinosaur.ModelId ? (JsonObject)old! : [];
        (at["modelId"], at["name"]) = (dinosaur.ModelId, dinosaur.Name);
        return at;
    }

    static void WriteColours(JsonObject looks, string key, Colours colours)
    {
        var at = looks[key] as JsonObject ?? [];
        foreach (var (name, colour) in new[] { ("base", colours.Base), ("pattern", colours.Pattern), ("accent", colours.Accent) })
            if (colour is { } c) at[name] = c.ToHex();
            else at.Remove(name);
        if (colours.NoPattern) at["patternOff"] = true;
        else at.Remove("patternOff");
        looks[key] = at;
    }

    static string Key(BodyPart part) => part.ToString().ToLowerInvariant();

    static string? Text(JsonObject? at, string name) => at?[name] is JsonValue value && value.TryGetValue<string>(out var text) ? text : null;

    static int Percent(JsonNode? node)
    {
        if (node is not JsonValue value) return 100;
        if (value.TryGetValue<int>(out var whole)) return whole;
        return value.TryGetValue<double>(out var number) && double.IsFinite(number) ? (int)Math.Round(Math.Clamp(number, 0, 1000)) : 100;
    }
}
