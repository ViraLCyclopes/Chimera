using System.Buffers.Binary;
using System.Numerics;
using System.Runtime.InteropServices;
using System.Text.Json;
using Chimera.Core.Models;

namespace Chimera.Core.Library;

/// <summary>Reads the glTF files the importer writes. Not a reader for every glTF file: it knows only the kinds of data used there.</summary>
static class GlbFile
{
    const uint Magic = 0x46546C67, JsonChunk = 0x4E4F534A;
    const int HeadAt = 20, Byte = 5121, Short = 5123, Int = 5125, Float = 5126;

    static readonly string[] Coats = ["_Quills", "_Feathers", "_Fur"];

    public static IReadOnlyList<Piece> Read(string path)
    {
        try
        {
            var file = File.ReadAllBytes(path);
            var headLength = (int)Number(file, 12);
            if (Number(file, 0) != Magic || Number(file, 16) != JsonChunk) throw new InvalidDataException("It isn't a .glb file.");
            using var head = JsonDocument.Parse(file.AsMemory(HeadAt, headLength));
            return SkinFirst(new Reader(head.RootElement, file.AsMemory(HeadAt + headLength + 8)).Pieces());
        }
        catch (Exception e) when (e is JsonException or KeyNotFoundException or ArgumentException or InvalidOperationException or IndexOutOfRangeException)
        {
            throw new InvalidDataException($"The 3D model couldn't be read: {e.Message}", e);
        }
    }

    /// <summary>Whether a model has pieces that are not skin. Reads only the start of the file.</summary>
    public static bool HasOtherPieces(string path)
    {
        using var file = File.OpenRead(path);
        var start = new byte[HeadAt];
        file.ReadExactly(start);
        var text = new byte[Number(start, 12)];
        file.ReadExactly(text);
        using var head = JsonDocument.Parse(text);
        return head.RootElement.GetProperty("meshes").EnumerateArray().SelectMany(m => m.GetProperty("primitives").EnumerateArray()).Any(p => !IsSkin(p));
    }

    static bool IsSkin(JsonElement piece) => piece.TryGetProperty("extras", out var extras) && extras.TryGetProperty("skin", out var skin) && skin.GetBoolean();

    static uint Number(byte[] file, int at) => BinaryPrimitives.ReadUInt32LittleEndian(file.AsSpan(at));

    /// <summary>Some models list feathers or quills before the body. The skin is the first piece that is neither.</summary>
    static IReadOnlyList<Piece> SkinFirst(Piece[] pieces)
    {
        static bool IsCoat(Piece p) => Coats.Any(c => p.Material.EndsWith(c, StringComparison.OrdinalIgnoreCase));
        return pieces.FirstOrDefault(p => p.IsSkin) is { } marked && IsCoat(marked) && pieces.FirstOrDefault(p => !p.IsSkin && !IsCoat(p)) is { } real
            ? [.. pieces.Select(p => p with { IsSkin = p.Material == real.Material })] : pieces;
    }

    sealed class Reader(JsonElement head, ReadOnlyMemory<byte> data)
    {
        public Piece[] Pieces() => [.. from mesh in head.GetProperty("meshes").EnumerateArray()
                                       from p in mesh.GetProperty("primitives").EnumerateArray() select Piece(p)];

        Piece Piece(JsonElement p)
        {
            var values = p.GetProperty("attributes");
            int At(string name) => values.GetProperty(name).GetInt32();
            var material = head.GetProperty("materials")[p.GetProperty("material").GetInt32()].GetProperty("name").GetString() ?? "";
            return new(material, IsSkin(p), Array<Vector3>(At("POSITION"), Float), Array<Vector3>(At("NORMAL"), Float), Array<Vector2>(At("TEXCOORD_0"), Float),
                [.. Whole(p.GetProperty("indices").GetInt32(), 1)], [.. Whole(At("JOINTS_0"), 4).Select(j => (ushort)j)], Array<float>(At("WEIGHTS_0"), Float, 4))
            {
                Cards = values.TryGetProperty("TEXCOORD_1", out var cards) ? Array<Vector2>(cards.GetInt32(), Float) : null,
            };
        }

        IEnumerable<int> Whole(int accessor, int columns) => Kind(accessor) switch
        {
            Byte => Array<byte>(accessor, Byte, columns).Select(x => (int)x),
            Short => Array<ushort>(accessor, Short, columns).Select(x => (int)x),
            _ => Array<int>(accessor, Int, columns),
        };

        int Kind(int accessor) => head.GetProperty("accessors")[accessor].GetProperty("componentType").GetInt32();

        T[] Array<T>(int accessor, int kind, int columns = 1) where T : struct
        {
            var about = head.GetProperty("accessors")[accessor];
            var view = head.GetProperty("bufferViews")[about.GetProperty("bufferView").GetInt32()];
            if (Kind(accessor) != kind || view.TryGetProperty("byteStride", out _)) throw new InvalidDataException("The 3D model has data of an unknown kind.");
            int Offset(JsonElement e) => e.TryGetProperty("byteOffset", out var at) ? at.GetInt32() : 0;
            var length = about.GetProperty("count").GetInt32() * columns * Marshal.SizeOf<T>();
            return MemoryMarshal.Cast<byte, T>(data.Span.Slice(Offset(view) + Offset(about), length)).ToArray();
        }
    }
}
