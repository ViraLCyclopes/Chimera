using System.Numerics;
using System.Text.Json;
using Chimera.Core.Library;
using Chimera.Core.Models;
using Chimera.Core.Parts;

namespace Chimera.Core.Tests;

public class JoiningTests
{
    const string Land = "content0/dinosaurs/land/";
    static readonly DinosaurLibrary Library = new(Places.Library);
    static readonly Dictionary<BodyPart, PartShape> NoSliders = [];

    /// <summary>A hybrid whose result was checked and written down.</summary>
    sealed record Recorded(string Body, Dictionary<BodyPart, string> Donors, Dictionary<BodyPart, float[]> Sliders, Shape? Shape);

    /// <summary>Enough about a model to notice any change, but not a last digit.</summary>
    sealed record Shape(int Points, int Triangles, int Joints, float[] Low, float[] High, double Spread, int[] SeamPoints, string[] Refused);

    static JoinedBody Join(string body, Dictionary<BodyPart, string> donors, Dictionary<BodyPart, PartShape> shapes)
    {
        var main = Library.Load(body);
        return BodyAssembler.Shape(BodyAssembler.Join(main, donors.ToDictionary(d => d.Key, d => Library.Load(d.Value))), main, shapes);
    }

    static Shape Describe(JoinedBody body)
    {
        var points = body.Pieces.SelectMany(p => p.Positions).ToArray();
        float[] Corner(Func<Vector3, Vector3, Vector3> pick) => points.Aggregate(pick) is var c ? [MathF.Round(c.X, 3), MathF.Round(c.Y, 3), MathF.Round(c.Z, 3)] : [];
        return new(points.Length, body.Pieces.Sum(p => p.Triangles.Length / 3), body.Skeleton.Names.Length, Corner(Vector3.Min), Corner(Vector3.Max),
            Math.Round(points.Average(p => (double)p.Length()), 4), [.. body.Seams.Select(s => s.Points.Length)], [.. body.Problems.Keys.Order().Select(p => p.ToString())]);
    }

    /// <summary>tests/fixtures/joined.json has hybrids of every kind of body. CHIMERA_RECORD=1 writes their results again, after a change that is meant.</summary>
    [Fact]
    public void Hybrids_come_out_as_they_were_written_down()
    {
        var file = Path.Combine(Places.Home, "tests", "fixtures", "joined.json");
        var all = JsonSerializer.Deserialize<Recorded[]>(File.ReadAllText(file))!;
        var made = all.AsParallel().AsOrdered().WithDegreeOfParallelism(6)
            .Select(r => r with { Shape = Describe(Join(r.Body, r.Donors, r.Sliders.ToDictionary(s => s.Key, s => new PartShape(s.Value[0], s.Value[1], s.Value[2])))) }).ToArray();
        if (Environment.GetEnvironmentVariable("CHIMERA_RECORD") == "1") File.WriteAllText(file, JsonSerializer.Serialize(made, new JsonSerializerOptions { WriteIndented = true }));
        Assert.True(all.Length >= 15);
        foreach (var (before, now) in all.Zip(made))
        {
            var (a, b) = (before.Shape!, now.Shape!);
            Assert.Equal((a.Points, a.Triangles, a.Joints), (b.Points, b.Triangles, b.Joints));
            Assert.Equal(a.SeamPoints, b.SeamPoints);
            Assert.Equal(a.Refused, b.Refused);
            Assert.All(a.Low.Concat(a.High).Zip(b.Low.Concat(b.High)), c => Assert.Equal(c.First, c.Second, 0.002f));
            Assert.Equal(a.Spread, b.Spread, 0.001);
        }
    }

    [Fact]
    public void An_unchanged_body_stays_as_it_is()
    {
        var main = Library.Load(Land + "ankylodocus/ankylodocus");
        var joined = BodyAssembler.Shape(BodyAssembler.Join(main, new Dictionary<BodyPart, Dinosaur>()), main, NoSliders);
        Assert.Same(main.Pieces, joined.Pieces);
        Assert.Same(main.Skeleton, joined.Skeleton);
    }

    [Fact]
    public void Limbs_of_another_kind_of_body_are_refused() => Assert.Equal([BodyPart.Arms, BodyPart.Legs], Join(Land + "ankylodocus/ankylodocus", new()
    {
        [BodyPart.Arms] = Land + "albertosaurus/female/albertosaurus_female",
        [BodyPart.Legs] = Land + "albertosaurus/female/albertosaurus_female",
    }, NoSliders).Problems.Keys.Order());
}
