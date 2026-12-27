using System.Text.Json.Nodes;
using Chimera.Core.Hybrids;
using Chimera.Core.Parts;

namespace Chimera.Core.Tests;

public sealed class HybridFileTests : IDisposable
{
    readonly string folder = Directory.CreateTempSubdirectory("chimera_").FullName;

    public void Dispose() => Directory.Delete(folder, true);

    static string Fixture => Path.Combine(AppContext.BaseDirectory, "new_hybrid.hybrid.json");

    static Look Read(string json) => LookJson.Read(Parse(json));

    [Fact]
    public void Odd_and_missing_values_are_put_right()
    {
        Assert.Null(Read("{}").Body);
        Assert.Null(Read("""{"body":{"modelId":"  "}}""").Body);
        Assert.Null(Read("""{"body":"a/b"}""").Body);
        var parts = Read("""{"parts":{"head":{"size":250,"length":10,"thickness":100.6},"neck":{"size":"120"},"arms":5,"legs":{"size":100}}}""").Parts;
        Assert.Equal([BodyPart.Head], parts.Keys);
        Assert.Equal((200, 50), (parts[BodyPart.Head].Size, parts[BodyPart.Head].Length));
        Assert.Equal(new Colours(), Read("""{"female":{"base":"102030","pattern":"#12345","accent":"#GG0000"}}""").Female);
    }

    [Fact]
    public void A_sex_without_colours_of_its_own_has_the_shared_ones()
    {
        var look = Read("""{"colours":{"base":"#102030","accent":"#ABCDEF"},"male":{"base":"#000001"}}""");
        Assert.Equal(new(new(16, 32, 48), null, new(0xAB, 0xCD, 0xEF)), look.Female);
        Assert.Equal(new(new(0, 0, 1), null, new(0xAB, 0xCD, 0xEF)), look.Male);
    }

    [Fact]
    public void What_is_saved_is_opened_again()
    {
        var look = new Look(new("a/b", "B"), new Dictionary<BodyPart, PartChoice> { [BodyPart.Head] = new(new("c/d", "D"), 120), [BodyPart.Tail] = new(null, 80, 150, 70) },
            new(new(1, 2, 3), new(4, 5, 6), new(7, 8, 9)), new(new(9, 9, 9), new(8, 8, 8), new(7, 7, 7)));
        var path = Path.Combine(folder, "Made here.hybrid.json");
        new HybridFile { Name = "Made here", Look = look }.Save(path, Sex.Male);
        var opened = HybridFile.Open(path);
        Assert.Equal(("Made here", look.Body, look.Female, look.Male), (opened.Name, opened.Look.Body, opened.Look.Female, opened.Look.Male));
        Assert.Equal(look.Parts.OrderBy(p => p.Key), opened.Look.Parts.OrderBy(p => p.Key));
        Assert.Equal([path], Directory.GetFiles(folder));
    }

    [Fact]
    public void A_pattern_that_is_off_is_off_for_its_own_sex_and_keeps_its_colour()
    {
        var colours = new Colours(new(1, 2, 3), new(4, 5, 6), new(7, 8, 9));
        var path = Path.Combine(folder, "plain.hybrid.json");
        new HybridFile { Look = new(null, new Dictionary<BodyPart, PartChoice>(), colours with { NoPattern = true }, colours) }.Save(path, Sex.Female);
        var look = HybridFile.Open(path).Look;
        Assert.Equal((colours with { NoPattern = true }, colours), (look.Female, look.Male));

        var again = HybridFile.Open(path);
        again.Look = look with { Female = colours };
        again.Save(path, Sex.Female);
        Assert.DoesNotContain("patternOff", File.ReadAllText(path));
    }

    [Fact]
    public void Saving_keeps_everything_Chimera_does_not_know()
    {
        var before = Parse(File.ReadAllText(Fixture));
        before["description"] = "Grüße";
        before["values"] = new JsonObject { ["trait"] = 5 };
        before["looks"]!["later"] = "kept";
        var path = Path.Combine(folder, "a.hybrid.json");
        File.WriteAllText(path, before.ToJsonString());
        HybridFile.Open(path).Save(path);
        var after = Parse(File.ReadAllText(path));
        before.Remove("modified");
        Assert.True(after.Remove("modified"));
        Assert.Equal(before.ToJsonString(), after.ToJsonString());
    }

    [Theory, InlineData(""), InlineData("[1]"), InlineData("{\"looks\":"), InlineData("null")]
    public void A_file_that_is_no_hybrid_is_refused(string content)
    {
        var path = Path.Combine(folder, "bad.hybrid.json");
        File.WriteAllText(path, content);
        Assert.Throws<InvalidDataException>(() => HybridFile.Open(path));
    }

    static JsonObject Parse(string json) => (JsonObject)JsonNode.Parse(json)!;
}
