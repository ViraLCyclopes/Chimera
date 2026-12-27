using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using Chimera.App;

namespace Chimera.Core.Tests;

/// <summary>Whether the controls of the real window are connected to what they are for.</summary>
public sealed class WindowTests
{
    [Fact]
    public Task Every_slider_and_its_box_reach_their_part() => WindowThread.Run(() =>
    {
        var window = new MainWindow();
        var content = (FrameworkElement)window.Content;
        content.Measure(new(1360, 860));
        content.Arrange(new(0, 0, 1360, 860));
        content.UpdateLayout();
        var parts = ((MainModel)window.DataContext).Editor.Parts;
        var rows = Within<SliderRow>(content).ToList();
        Assert.Equal(parts.Count * 3, rows.Count);

        for (var i = 0; i < rows.Count; i++)
        {
            var part = parts[i / 3];
            int Now() => (i % 3) switch { 0 => part.Size, 1 => part.Length, _ => part.Thickness };
            Within<Slider>(rows[i]).Single().Value = 151;
            Assert.Equal(151, Now());
            Within<TextBox>(rows[i]).Single().Text = "72";
            Assert.Equal(72, Now());
        }
        parts[0].Size = 95;                                         // as when a hybrid is opened
        Assert.Equal(95, rows[0].Value);
        return Task.CompletedTask;
    });

    static IEnumerable<T> Within<T>(DependencyObject parent) where T : DependencyObject
    {
        for (var i = 0; i < VisualTreeHelper.GetChildrenCount(parent); i++)
        {
            var child = VisualTreeHelper.GetChild(parent, i);
            if (child is T found) yield return found;
            foreach (var deeper in Within<T>(child)) yield return deeper;
        }
    }
}
