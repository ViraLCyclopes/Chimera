using System.Windows.Media;
using System.Windows.Media.Imaging;
using Chimera.Core.Hybrids;

namespace Chimera.Core.Painting;

/// <summary>A picture with one value for each pixel.</summary>
public sealed record GrayImage(int Width, int Height, byte[] Pixels)
{
    /// <summary>The pixel at this place, 0 to 1 across and down.</summary>
    public byte At(double u, double v) =>
        Pixels[Math.Clamp((int)(v * Height), 0, Height - 1) * Width + Math.Clamp((int)(u * Width), 0, Width - 1)];
}

/// <summary>How feathers and other pieces that are not skin look.</summary>
/// <param name="Cards">The file with the pictures of single feathers. Its opacity cuts them out. Null for a piece that has none.</param>
public sealed record Coat(SkinImages Colour, string? Cards);

/// <summary>A dinosaur's skin, and where it has its pattern and its pale areas.</summary>
/// <param name="diffuse">Four bytes for each pixel: blue, green, red, and one that isn't used.</param>
public sealed class SkinImages(int width, int height, byte[] diffuse, GrayImage? pattern, GrayImage? accent)
{
    readonly Lazy<(Rgb Base, Rgb Pattern, Rgb Accent)> own = new(() => SkinPainter.OwnColours(width, height, diffuse, pattern, accent));

    public int Width => width;
    public int Height => height;
    public byte[] Diffuse => diffuse;
    public GrayImage? Pattern => pattern;
    public GrayImage? Accent => accent;

    /// <summary>The colours the skin has by itself.</summary>
    public (Rgb Base, Rgb Pattern, Rgb Accent) Own => own.Value;

    /// <summary>Null if the dinosaur came without a skin texture.</summary>
    public static SkinImages? Load(string folder)
    {
        if (Read(Path.Combine(folder, "diffuse.png"), PixelFormats.Bgra32) is not var (width, height, pixels)) return null;
        return new(width, height, pixels, Mask("pattern.png"), Mask("accent.png"));

        GrayImage? Mask(string name) => Read(Path.Combine(folder, name), PixelFormats.Gray8) is var (w, h, p) ? new(w, h, p) : null;
    }

    /// <summary>What the import has kept for the pieces that are not skin, by the name of their material.</summary>
    public static IReadOnlyDictionary<string, Coat> LoadCoats(string folder)
    {
        const string colour = ".colour.png", cards = ".cards.png";
        var coats = new Dictionary<string, Coat>(StringComparer.OrdinalIgnoreCase);
        foreach (var file in Directory.EnumerateFiles(folder, "*" + colour))
            if (LoadPicture(file) is { } picture)
                coats[Path.GetFileName(file)[..^colour.Length]] = new(picture, file[..^colour.Length] + cards is var own && File.Exists(own) ? own : null);
        return coats;
    }

    /// <summary>A picture alone, without masks. The fourth byte of its pixels is how solid they are.</summary>
    public static SkinImages? LoadPicture(string file) => Read(file, PixelFormats.Bgra32) is var (width, height, pixels) ? new(width, height, pixels, null, null) : null;

    static (int Width, int Height, byte[] Pixels)? Read(string path, PixelFormat format)
    {
        if (!File.Exists(path)) return null;
        try
        {
            using var file = File.OpenRead(path);
            var image = new FormatConvertedBitmap(BitmapFrame.Create(file, BitmapCreateOptions.PreservePixelFormat | BitmapCreateOptions.IgnoreColorProfile,
                BitmapCacheOption.OnLoad), format, null, 0);
            var stride = image.PixelWidth * format.BitsPerPixel / 8;
            var pixels = new byte[stride * image.PixelHeight];
            image.CopyPixels(pixels, stride, 0);
            return (image.PixelWidth, image.PixelHeight, pixels);
        }
        catch (Exception e) when (e is NotSupportedException or FileFormatException or ArgumentException or OverflowException)
        {
            throw new InvalidDataException($"{Path.GetFileName(path)} couldn't be read: {e.Message}", e);
        }
    }
}
