using System.Text.Json;
using System.Text.Json.Nodes;

namespace Chimera.Core.Hybrids;

/// <summary>A saved hybrid. Other programs use these files too, so whatever Chimera doesn't know in there, such as traits, is kept.</summary>
public sealed class HybridFile
{
    public const string Suffix = ".hybrid.json";

    static readonly JsonSerializerOptions Indented = new() { WriteIndented = true };

    readonly JsonObject content;

    public HybridFile() : this(new JsonObject
    {
        ["formatVersion"] = 1, ["id"] = Guid.NewGuid(), ["name"] = "", ["description"] = "", ["parents"] = new JsonArray(), ["values"] = new JsonObject(),
        ["traitSnapshot"] = new JsonArray(), ["created"] = DateTimeOffset.Now, ["modified"] = DateTimeOffset.Now, ["looks"] = new JsonObject(),
    })
    { }

    HybridFile(JsonObject content)
    {
        this.content = content;
        Name = content["name"] is JsonValue name && name.TryGetValue<string>(out var text) ? text : "";
        Look = LookJson.Read(content["looks"] as JsonObject ?? []);
    }

    public string Name { get; set; }

    public Look Look { get; set; }

    public static HybridFile Open(string path)
    {
        try
        {
            return JsonNode.Parse(File.ReadAllText(path)) is JsonObject content ? new(content) : throw new InvalidDataException("The file isn't a hybrid.");
        }
        catch (JsonException e)
        {
            throw new InvalidDataException($"The file isn't a hybrid: {e.Message}", e);
        }
    }

    /// <param name="shown">The sex that was last looked at.</param>
    public void Save(string path, Sex shown = Sex.Female)
    {
        if (content["looks"] is not JsonObject looks) content["looks"] = looks = [];
        LookJson.Write(looks, Look, shown);
        (content["name"], content["modified"]) = (Name, DateTimeOffset.Now);
        var unfinished = path + ".tmp";         // so that a crash never leaves half a file
        File.WriteAllText(unfinished, content.ToJsonString(Indented));
        File.Move(unfinished, path, true);
    }
}
