using System.Runtime.InteropServices;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Chimera.Core.Hybrids;
using Chimera.Core.Models;
using Chimera.Core.Painting;

namespace Chimera.Core.Exports;

/// <summary>
/// Writes a hybrid as a plain folder for the export scripts: bundle.json says what is where in data.bin, painted/ has the skins and coats/ the feathers.
/// core/bundle.py reads it.
/// </summary>
public sealed class Bundle
{
    readonly MemoryStream data = new();

    Bundle() { }

    /// <param name="folder">Must not exist yet. It only appears once everything is written.</param>
    public static void Write(string folder, HybridFile file, BuiltHybrid hybrid, Sex sex)
    {
        var unfinished = folder + ".partial";
        if (Directory.Exists(unfinished)) Directory.Delete(unfinished, true);
        Directory.CreateDirectory(unfinished);
        try
        {
            new Bundle().WriteAll(unfinished, file, hybrid, sex);
            Directory.Move(unfinished, folder);
        }
        catch
        {
            Directory.Delete(unfinished, true);
            throw;
        }
    }

    void WriteAll(string folder, HybridFile file, BuiltHybrid hybrid, Sex sex)
    {
        var chosen = file.Look.For(sex);
        for (var i = 0; i < hybrid.Sources.Count; i++)
        {
            if (hybrid.Paint(i, chosen) is not { } pixels) continue;
            Directory.CreateDirectory(Path.Combine(folder, "painted"));
            WritePng(Path.Combine(folder, "painted", $"{i}.png"), hybrid.Sources[i].Skin!, pixels);
        }
        var coats = new JsonArray();
        foreach (var piece in hybrid.Body.Pieces.Where(p => !p.IsSkin))
            if (hybrid.PaintCoat(piece.Source, piece.Material, chosen) is { } pixels)
                coats.Add(Coat(folder, piece, hybrid.Sources[piece.Source].Coats[piece.Material], pixels));
        var (plain, main) = (hybrid.Complete(chosen)?.Base ?? default, hybrid.Main.Dinosaur);
        var about = new JsonObject
        {
            ["name"] = file.Name.Length > 0 ? file.Name : "Hybrid",
            ["sex"] = sex.ToString().ToLowerInvariant(),
            ["sources"] = Texts(hybrid.Sources.Select(s => s.Entry.ModelId)),
            ["labels"] = Texts(hybrid.Sources.Select(s => s.Entry.DisplayName)),
            ["plain"] = new JsonArray(plain.R, plain.G, plain.B), ["pattern"] = !chosen.NoPattern, ["coats"] = coats,
            ["problems"] = new JsonObject(hybrid.Body.Problems.Select(p => KeyValuePair.Create(Key(p.Key), (JsonNode?)p.Value))),
            ["parts"] = new JsonObject(file.Look.Parts.OrderBy(p => p.Key).Select(p => KeyValuePair.Create(Key(p.Key), (JsonNode?)new JsonObject
            {
                ["from"] = hybrid.Donors.GetValueOrDefault(p.Key)?.Entry.ModelId,
                ["size"] = p.Value.Size, ["length"] = p.Value.Length, ["thickness"] = p.Value.Thickness,
            }))),
            ["pieces"] = Pieces(hybrid.Body.Pieces), ["skeleton"] = Joints(hybrid.Body.Skeleton),
            ["base_pieces"] = Pieces(main.Pieces), ["base_skeleton"] = Joints(main.Skeleton),
            ["own"] = new JsonArray([.. hybrid.Sources.Select(s => Pieces(s.Dinosaur.Pieces))]),
        };
        File.WriteAllBytes(Path.Combine(folder, "data.bin"), data.ToArray());
        File.WriteAllText(Path.Combine(folder, "bundle.json"), about.ToJsonString(new JsonSerializerOptions { WriteIndented = true }));
    }

    static JsonObject Coat(string folder, Piece piece, Coat coat, byte[] pixels)
    {
        var name = $"coats/{piece.Source} {piece.Material}";
        Directory.CreateDirectory(Path.Combine(folder, "coats"));
        WritePng(Path.Combine(folder, name + ".colour.png"), coat.Colour, coat.Colour.Diffuse);
        WritePng(Path.Combine(folder, name + ".painted.png"), coat.Colour, pixels);
        if (coat.Cards is not null) File.Copy(coat.Cards, Path.Combine(folder, name + ".cards.png"));
        return new()
        {
            ["source"] = piece.Source, ["material"] = piece.Material, ["colour"] = name + ".colour.png", ["painted"] = name + ".painted.png",
            ["cards"] = coat.Cards is null ? null : name + ".cards.png",
        };
    }

    JsonArray Pieces(IEnumerable<Piece> pieces) => new([.. pieces.Select(p => new JsonObject
    {
        ["material"] = p.Material, ["is_skin"] = p.IsSkin, ["source"] = p.Source,
        ["positions"] = Store(p.Positions, "f4", 3), ["normals"] = Store(p.Normals, "f4", 3), ["uvs"] = Store(p.Uvs, "f4", 2),
        ["triangles"] = Store(p.Triangles, "i4", 3), ["joints"] = Store(p.Joints, "u2", 4), ["weights"] = Store(p.Weights, "f4", 4),
        ["seam"] = Store(p.Seam ?? new float[p.Positions.Length], "f4", 1), ["cards"] = p.Cards is null ? null : Store(p.Cards, "f4", 2),
    })]);

    JsonObject Joints(Skeleton s) => new()
    {
        ["names"] = Texts(s.Names), ["parents"] = Store(s.Parents, "i4", 1),
        ["rest"] = Store([.. s.Rest.SelectMany(r => new[] { r.Turn.X, r.Turn.Y, r.Turn.Z, r.Turn.W, r.Place.X, r.Place.Y, r.Place.Z, 1, 1, 1 })], "f4", 10),
        ["from_donor"] = Store([.. s.FromDonor.Select(b => b ? (byte)1 : (byte)0)], "u1", 1),
    };

    /// <summary>Where the values start, their kind as numpy calls it, and how many rows and columns.</summary>
    JsonArray Store<T>(T[] values, string kind, int columns) where T : struct
    {
        while (data.Length % 4 != 0) data.WriteByte(0);
        var at = data.Length;
        var bytes = MemoryMarshal.AsBytes(values.AsSpan());
        data.Write(bytes);
        return new(at, kind, bytes.Length / (kind[1] - '0') / columns, columns);
    }

    static void WritePng(string path, SkinImages skin, byte[] pixels)
    {
        var encoder = new PngBitmapEncoder();
        encoder.Frames.Add(BitmapFrame.Create(BitmapSource.Create(skin.Width, skin.Height, 96, 96, PixelFormats.Bgr32, null, pixels, skin.Width * 4)));
        using var file = File.Create(path);
        encoder.Save(file);
    }

    static string Key(Parts.BodyPart part) => part.ToString().ToLowerInvariant();

    static JsonArray Texts(IEnumerable<string> values) => new([.. values.Select(v => JsonValue.Create(v))]);
}
