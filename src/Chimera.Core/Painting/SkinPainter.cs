using Chimera.Core.Hybrids;

namespace Chimera.Core.Painting;

/// <summary>Gives a skin other colours. Every pixel keeps its own light and dark, and how it differs from the skin's usual colour there.</summary>
public static class SkinPainter
{
    /// <summary>How much of a pixel is plain skin, pattern and pale area. Together one.</summary>
    readonly record struct Mix(double Base, double Pattern, double Accent)
    {
        public double Of(byte skin, byte pattern, byte accent) => Base * skin + Pattern * pattern + Accent * accent;
    }

    /// <param name="seam">How close each pixel is to a join, 0 to 255. There the skin fades to one plain colour, the same on both sides.</param>
    /// <returns>Four bytes for each pixel: blue, green, red, 255.</returns>
    public static byte[] Paint(SkinImages skin, Rgb main, Rgb pattern, Rgb accent, byte[]? seam = null, Rgb plain = default)
    {
        var (from, own, painted) = (skin.Diffuse, skin.Own, new byte[skin.Width * skin.Height * 4]);
        Parallel.For(0, skin.Height, y =>
        {
            for (var x = 0; x < skin.Width; x++)
            {
                var at = (y * skin.Width + x) * 4;
                var mix = MixAt(skin.Pattern, skin.Accent, (x + 0.5) / skin.Width, (y + 0.5) / skin.Height);
                var (r, g, b) = (mix.Of(own.Base.R, own.Pattern.R, own.Accent.R), mix.Of(own.Base.G, own.Pattern.G, own.Accent.G),
                    mix.Of(own.Base.B, own.Pattern.B, own.Accent.B));
                var shade = Brightness(from[at + 2], from[at + 1], from[at]) / Math.Max(Brightness(r, g, b), 1);
                painted[at] = Channel(from[at], b, mix.Of(main.B, pattern.B, accent.B), shade);
                painted[at + 1] = Channel(from[at + 1], g, mix.Of(main.G, pattern.G, accent.G), shade);
                painted[at + 2] = Channel(from[at + 2], r, mix.Of(main.R, pattern.R, accent.R), shade);
                painted[at + 3] = 255;
                if (seam is not null) Fade(painted.AsSpan(at, 3), seam[at / 4], plain);
            }
        });
        return painted;
    }

    /// <summary>The average colour of the plain skin, the pattern and the pale areas. A skin without one of them has the plain colour there.</summary>
    internal static (Rgb Base, Rgb Pattern, Rgb Accent) OwnColours(int width, int height, byte[] diffuse, GrayImage? pattern, GrayImage? accent)
    {
        double[] main = new double[4], marks = new double[4], pale = new double[4];         // red, green, blue, and how many pixels
        for (var y = 0; y < height; y++)
            for (var x = 0; x < width; x++)
            {
                var at = (y * width + x) * 4;
                var mix = MixAt(pattern, accent, (x + 0.5) / width, (y + 0.5) / height);
                Add(main, mix.Base, at);
                Add(marks, mix.Pattern, at);
                Add(pale, mix.Accent, at);
            }
        var usual = Average(main) ?? Average(marks) ?? Average(pale) ?? default;
        return (usual, Average(marks) ?? usual, Average(pale) ?? usual);

        void Add(double[] sums, double share, int at)
        {
            if (!(share > 0)) return;
            for (var c = 0; c < 3; c++) sums[c] += share * diffuse[at + 2 - c];
            sums[3] += share;
        }

        static Rgb? Average(double[] sums) => sums[3] < 0.5 ? null
            : new((byte)Math.Round(sums[0] / sums[3]), (byte)Math.Round(sums[1] / sums[3]), (byte)Math.Round(sums[2] / sums[3]));
    }

    static Mix MixAt(GrayImage? pattern, GrayImage? accent, double u, double v)
    {
        var marks = (pattern?.At(u, v) ?? 0) / 255.0;
        var pale = (accent?.At(u, v) ?? 0) / 255.0 * (1 - marks);
        return new(1 - marks - pale, marks, pale);
    }

    static double Brightness(double r, double g, double b) => 0.2126 * r + 0.7152 * g + 0.0722 * b;

    static byte Channel(byte pixel, double own, double wanted, double shade) => (byte)Math.Clamp(Math.Round(wanted * shade + (pixel - own * shade)), 0, 255);

    static void Fade(Span<byte> pixel, byte share, Rgb plain)
    {
        if (share == 0) return;
        (pixel[0], pixel[1], pixel[2]) = (Between(pixel[0], plain.B), Between(pixel[1], plain.G), Between(pixel[2], plain.R));

        byte Between(byte own, byte other) => (byte)((own * (255 - share) + other * share + 127) / 255);
    }
}
