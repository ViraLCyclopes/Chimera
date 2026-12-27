using Chimera.Core.Hybrids;

namespace Chimera.App;

/// <summary>A colour as people look for one. All values go from 0 to 1.</summary>
public readonly record struct Hsv(double Hue, double Saturation, double Value)
{
    public static Hsv Of(Rgb c)
    {
        double most = Math.Max(c.R, Math.Max(c.G, c.B)), span = most - Math.Min(c.R, Math.Min(c.G, c.B));
        if (span == 0) return new(0, 0, most / 255);
        var sixth = most == c.R ? (c.G - c.B) / span : most == c.G ? 2 + (c.B - c.R) / span : 4 + (c.R - c.G) / span;
        return new((sixth + 6) % 6 / 6, span / most, most / 255);
    }

    public Rgb ToRgb()
    {
        var (hue, saturation, value) = this;
        return new(Channel(5), Channel(3), Channel(1));

        byte Channel(int n)
        {
            var k = (n + hue * 6) % 6;
            return (byte)Math.Round(255 * value * (1 - saturation * Math.Clamp(Math.Min(k, 4 - k), 0, 1)));
        }
    }
}
