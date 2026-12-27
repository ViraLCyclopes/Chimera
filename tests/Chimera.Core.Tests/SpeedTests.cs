using System.Diagnostics;
using Chimera.Core.Hybrids;
using Chimera.Core.Library;
using Chimera.Core.Parts;

namespace Chimera.Core.Tests;

public class SpeedTests
{
    /// <summary>What the window asks for while someone works on a hybrid. The limits are generous: they only catch something going badly wrong.</summary>
    [Fact]
    public void Changes_to_a_hybrid_of_five_parts_are_quick()
    {
        var look = HybridFile.Open(Path.Combine(AppContext.BaseDirectory, "new_hybrid.hybrid.json")).Look;
        var builder = new HybridBuilder(new DinosaurLibrary(Places.Library));
        var first = Time(1, () => builder.Build(look, Sex.Female));
        var percent = 100;
        var slider = Time(12, () => builder.Build(With(BodyPart.Tail, c => c with { Length = percent++ }), Sex.Female));
        var tail = look.Parts[BodyPart.Tail].From;
        var takeOff = false;
        var swap = Time(12, () => builder.Build(With(BodyPart.Tail, c => c with { From = (takeOff = !takeOff) ? null : tail }), Sex.Female));
        var hybrid = builder.Build(look, Sex.Female);
        var colours = Time(12, () =>
        {
            for (var i = 0; i < hybrid.Sources.Count; i++) hybrid.Paint(i, look.Female);
        });
        TestContext.Current.SendDiagnosticMessage($"opening {first:0} ms, exchanging a part {swap:0} ms, a slider {slider:0} ms, a colour on all {hybrid.Sources.Count} skins {colours:0} ms");
        Assert.True(first < 5000 && swap < 1500 && slider < 500 && colours < 500);

        Look With(BodyPart part, Func<PartChoice, PartChoice> change) => look with { Parts = new Dictionary<BodyPart, PartChoice>(look.Parts) { [part] = change(look.Parts[part]) } };
    }

    static double Time(int times, Action action)
    {
        var all = new List<double>();
        for (var i = 0; i < times; i++)
        {
            var watch = Stopwatch.StartNew();
            action();
            all.Add(watch.Elapsed.TotalMilliseconds);
        }
        return all.Order().ElementAt(times / 2);
    }
}
