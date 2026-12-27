using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using Chimera.App;

namespace Chimera.Core.Tests;

public sealed class SliderRowTests
{
    [Theory]
    [InlineData("120", 120)]
    [InlineData(" 85 % ", 85)]
    [InlineData("99,6%", 100)]
    [InlineData("7", 50)]                   // as far as the slider goes
    [InlineData("1000", 200)]
    [InlineData("", 130)]                   // nothing to go by, so it stays
    [InlineData("wide", 130)]
    [InlineData("-60", 130)]
    public Task A_typed_percentage_counts_when_it_is_done(string typed, int expected) => WindowThread.Run(() =>
    {
        var (row, box) = Row(130);
        Assert.Equal("130 %", box.Text);
        box.Text = typed;
        row.Finish();
        Assert.Equal((expected, $"{expected} %"), (row.Value, box.Text));
        return Task.CompletedTask;
    });

    [Fact]
    public Task The_hybrid_follows_while_it_is_typed() => WindowThread.Run(() =>
    {
        var (row, box) = Row(130);
        foreach (var (typed, expected) in new[] { ("1", 130), ("15", 130), ("150", 150), ("15", 150) })
        {
            box.Text = typed;
            Assert.Equal((expected, typed), (row.Value, box.Text));         // and what is being typed stays as it is
        }
        return Task.CompletedTask;
    });

    [Fact]
    public Task The_box_follows_the_slider() => WindowThread.Run(() =>
    {
        var (row, box) = Row(130);
        row.Value = 64;
        Assert.Equal("64 %", box.Text);
        return Task.CompletedTask;
    });

    [Theory]
    [InlineData(Key.Enter, 170)]
    [InlineData(Key.Escape, 130)]           // back to what it was
    public Task Enter_keeps_it_and_Escape_does_not(Key key, int expected) => WindowThread.Run(() =>
    {
        var (row, box) = Row(130);
        using var window = new HwndSource(0, 0, 0, 0, 0, "", 0) { RootVisual = row };
        box.RaiseEvent(new KeyboardFocusChangedEventArgs(Keyboard.PrimaryDevice, 0, null, box) { RoutedEvent = Keyboard.GotKeyboardFocusEvent });
        box.Text = "170";
        box.RaiseEvent(new KeyEventArgs(Keyboard.PrimaryDevice, window, 0, key) { RoutedEvent = Keyboard.KeyDownEvent });
        Assert.Equal((expected, $"{expected} %", box.Text.Length), (row.Value, box.Text, box.SelectionLength));
        return Task.CompletedTask;
    });

    static (SliderRow Row, TextBox Box) Row(int value)
    {
        var row = new SliderRow { Label = "Size", Value = value };
        return (row, (TextBox)row.FindName("Box"));
    }
}
