using Chimera.Core.Hybrids;
using Chimera.Core.Library;
using Chimera.Core.Parts;

namespace Chimera.Core.Tests;

public class LibraryTests
{
    static readonly DinosaurLibrary Library = new(Places.Library);

    [Fact]
    public void Every_imported_dinosaur_is_sound() => Parallel.ForEach(Library.List(), new() { MaxDegreeOfParallelism = 6 }, entry =>
    {
        var dinosaur = Library.Load(entry.ModelId);
        Assert.Contains(dinosaur.Pieces, p => p.IsSkin);
        foreach (var piece in dinosaur.Pieces)
        {
            Assert.All(piece.Triangles, t => Assert.InRange(t, 0, piece.Positions.Length - 1));
            Assert.All(piece.Joints, j => Assert.True(j < dinosaur.Skeleton.Names.Length));
            Assert.All(piece.Weights.Chunk(4), w => Assert.Equal(1, w.Sum(), 1e-4));
        }
    });

    [Fact]
    public void The_sex_picks_the_matching_model_and_falls_back_to_the_only_one()
    {
        const string albertosaurus = "content0/dinosaurs/land/albertosaurus/", ankylodocus = "content0/dinosaurs/land/ankylodocus/ankylodocus";
        Assert.Equal(albertosaurus + "male/albertosaurus_male", Library.ForSex(albertosaurus + "female/albertosaurus_female", Sex.Male)?.ModelId);
        Assert.Equal(albertosaurus + "female/albertosaurus_female", Library.ForSex(albertosaurus + "male/albertosaurus_male", Sex.Female)?.ModelId);
        Assert.Equal(ankylodocus, Library.ForSex(ankylodocus, Sex.Male)?.ModelId);
        Assert.Null(Library.ForSex("content0/dinosaurs/land/nothing/nothing", Sex.Male));
    }

    [Fact]
    public void A_dinosaur_that_was_used_once_is_not_looked_up_again()
    {
        const string ankylodocus = "content0/dinosaurs/land/ankylodocus/ankylodocus";
        var folder = Directory.CreateTempSubdirectory("chimera_library_").FullName;
        try
        {
            var small = new DinosaurLibrary(folder);
            Directory.CreateDirectory(small.FolderOf(ankylodocus));
            foreach (var file in Directory.GetFiles(Library.FolderOf(ankylodocus))) File.Copy(file, Path.Combine(small.FolderOf(ankylodocus), Path.GetFileName(file)));
            var builder = new HybridBuilder(small);
            var look = new Look(new(ankylodocus, "Ankylodocus"), new Dictionary<BodyPart, PartChoice>(), new(), new());
            builder.Build(look, Sex.Female);
            Directory.Delete(small.FolderOf(ankylodocus), true);
            var longer = builder.Build(look with { Parts = new Dictionary<BodyPart, PartChoice> { [BodyPart.Tail] = new(null, Length: 150) } }, Sex.Female);
            Assert.NotEmpty(longer.Body.Pieces);
        }
        finally
        {
            Directory.Delete(folder, true);
        }
    }
}
