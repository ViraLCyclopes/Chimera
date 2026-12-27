using System.Numerics;
using Chimera.Core.Models;

namespace Chimera.Core.Painting;

/// <summary>Draws on a skin's UV map how close each spot is to a join.</summary>
public static class SeamMask
{
    /// <summary>How many pixels it is drawn over the edge, so that no line shows where the UV map is cut.</summary>
    const int Border = 2;

    /// <summary>One value for each pixel, 255 right at a join. Null if this skin isn't joined to anything.</summary>
    public static byte[]? Draw(IEnumerable<Piece> pieces, int source, int width, int height)
    {
        var joined = pieces.Where(p => p.IsSkin && p.Source == source && p.Seam is { } seam && seam.Any(x => x > 0)).ToList();
        if (joined.Count == 0) return null;
        var mask = new byte[width * height];
        var drawn = new HashSet<int>();
        foreach (var piece in joined)
            for (var t = 0; t + 2 < piece.Triangles.Length; t += 3) Fill(piece, piece.Triangles[t], piece.Triangles[t + 1], piece.Triangles[t + 2]);
        for (var i = 0; i < Border; i++) Grow();
        return mask;

        void Fill(Piece piece, int va, int vb, int vc)
        {
            var (near, uvs) = (piece.Seam!, piece.Uvs);
            if (!(near[va] > 0 || near[vb] > 0 || near[vc] > 0)) return;
            var size = new Vector2(width, height);
            var (a, b, c) = (uvs[va] * size, uvs[vb] * size, uvs[vc] * size);
            var (low, high) = (Vector2.Min(a, Vector2.Min(b, c)), Vector2.Max(a, Vector2.Max(b, c)));
            if (!(high.X - low.X <= width * 2f && high.Y - low.Y <= height * 2f && Math.Abs(low.X) < 1e6f && Math.Abs(low.Y) < 1e6f)) return;
            var area = (b.X - a.X) * (c.Y - a.Y) - (c.X - a.X) * (b.Y - a.Y);
            if (Math.Abs(area) < 1e-9f) return;
            for (var y = (int)MathF.Floor(low.Y); y <= high.Y; y++)
                for (var x = (int)MathF.Floor(low.X); x <= high.X; x++)
                {
                    var (px, py) = (x + 0.5f, y + 0.5f);
                    var toB = ((px - a.X) * (c.Y - a.Y) - (c.X - a.X) * (py - a.Y)) / area;
                    var toC = ((b.X - a.X) * (py - a.Y) - (px - a.X) * (b.Y - a.Y)) / area;
                    var toA = 1 - toB - toC;
                    if (toA < 0 || toB < 0 || toC < 0) continue;
                    var at = Wrap(y, height) * width + Wrap(x, width);
                    var value = (byte)Math.Clamp(MathF.Round((near[va] * toA + near[vb] * toB + near[vc] * toC) * 255), 0, 255);
                    mask[at] = Math.Max(mask[at], value);
                    drawn.Add(at);
                }
        }

        void Grow()
        {
            var added = new Dictionary<int, byte>();
            foreach (var at in drawn)
            {
                var (x, y) = (at % width, at / width);
                Add(y * width + Wrap(x - 1, width), mask[at]);
                Add(y * width + Wrap(x + 1, width), mask[at]);
                Add(Wrap(y - 1, height) * width + x, mask[at]);
                Add(Wrap(y + 1, height) * width + x, mask[at]);
            }
            foreach (var (at, value) in added) mask[at] = value;
            drawn.UnionWith(added.Keys);

            void Add(int at, byte value)
            {
                if (!drawn.Contains(at)) added[at] = Math.Max(added.GetValueOrDefault(at), value);
            }
        }
    }

    static int Wrap(int i, int size) => (i % size + size) % size;
}
