using System.Runtime.CompilerServices;
using Chimera.Core.Hybrids;
using Chimera.Core.Library;

namespace Chimera.Core.Tests;

public sealed class MemoryTests
{
    readonly DinosaurLibrary library = new(Places.Library);

    [Fact]
    public void Looking_at_many_dinosaurs_does_not_keep_them_all()
    {
        var builder = new HybridBuilder(library);
        var seen = library.List().Take(60).Select(e => LookAt(builder, e.ModelId)).ToList();
        GC.Collect();
        GC.WaitForPendingFinalizers();
        GC.Collect();
        Assert.InRange(seen.Select(s => s.Target).OfType<Ingredient>().Distinct().Count(), 1, HybridBuilder.Kept);      // both sexes can share one
        GC.KeepAlive(builder);
    }

    [Fact]
    public void Going_back_to_one_does_not_load_it_again()
    {
        var builder = new HybridBuilder(library);
        var ids = library.List().Take(HybridBuilder.Kept - 1).Select(e => e.ModelId).ToList();
        var first = Of(builder, ids[0]);
        foreach (var id in ids) Of(builder, id);
        Assert.Same(first, Of(builder, ids[0]));
    }

    static Ingredient Of(HybridBuilder builder, string modelId) => builder.Build(new Look(new(modelId, modelId), new Dictionary<Parts.BodyPart, PartChoice>(), new(), new()), Sex.Female).Main;

    [MethodImpl(MethodImplOptions.NoInlining)]          // or the test itself would hold on to it
    static WeakReference LookAt(HybridBuilder builder, string modelId) => new(Of(builder, modelId));
}
