using System.ComponentModel;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using Chimera.Core.Hybrids;

namespace Chimera.App;

/// <summary>Shows one of the hybrid's colours and lets the user choose another.</summary>
public partial class ColourPicker : UserControl
{
    Hsv at;
    bool showing;

    public ColourPicker()
    {
        InitializeComponent();
        DataContextChanged += (_, e) =>
        {
            if (e.OldValue is ColourEditor before) before.PropertyChanged -= OnChanged;
            if (e.NewValue is ColourEditor now) now.PropertyChanged += OnChanged;
            ShowColour();
        };
    }

    ColourEditor? Colour => DataContext as ColourEditor;

    void OnChanged(object? sender, PropertyChangedEventArgs e) => ShowColour();

    void ShowColour()
    {
        if (Colour is not { Shown: var colour } editor) return;
        // Grey has no hue and black no saturation, so keep the ones that were picked.
        if (at.ToRgb() != colour) at = Hsv.Of(colour);
        showing = true;
        Swatch.Color = Media(colour);
        Code.Text = editor.IsChosen ? colour.ToHex() : "own";
        Pure.Color = Media(new Hsv(at.Hue, 1, 1).ToRgb());
        Own.IsEnabled = editor.IsChosen;
        if (Rgb.Parse(Hex.Text) != colour) Hex.Text = colour.ToHex();
        Canvas.SetLeft(Spot, at.Saturation * SquareWidth);
        Canvas.SetTop(Spot, (1 - at.Value) * Square.Height);
        Canvas.SetLeft(Mark, at.Hue * SquareWidth);
        showing = false;
    }

    const double SquareWidth = 244 - 2 * 12 - 2;        // the floating panel without its edges

    void OnGrab(object sender, MouseButtonEventArgs e)
    {
        ((UIElement)sender).CaptureMouse();
        Pick((FrameworkElement)sender, e.GetPosition((IInputElement)sender));
    }

    void OnDrag(object sender, MouseEventArgs e)
    {
        if (((UIElement)sender).IsMouseCaptured) Pick((FrameworkElement)sender, e.GetPosition((IInputElement)sender));
    }

    void OnRelease(object sender, MouseButtonEventArgs e) => ((UIElement)sender).ReleaseMouseCapture();

    void Pick(FrameworkElement on, Point place)
    {
        var (x, y) = (Math.Clamp(place.X / on.ActualWidth, 0, 1), Math.Clamp(place.Y / on.ActualHeight, 0, 1));
        at = on == Square ? at with { Saturation = x, Value = 1 - y } : at with { Hue = Math.Min(x, 0.9999) };
        if (Colour is { } editor) editor.Chosen = at.ToRgb();
        ShowColour();
    }

    void OnHex(object sender, TextChangedEventArgs e)
    {
        var text = Hex.Text.StartsWith('#') ? Hex.Text : "#" + Hex.Text;
        if (!showing && Colour is { } editor && Rgb.Parse(text) is { } colour) editor.Chosen = colour;
    }

    void OnOwn(object sender, RoutedEventArgs e)
    {
        if (Colour is { } editor) editor.Chosen = null;
    }

    static Color Media(Rgb c) => Color.FromRgb(c.R, c.G, c.B);
}
