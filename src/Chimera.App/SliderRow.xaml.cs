using System.Globalization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using Chimera.Core.Hybrids;

namespace Chimera.App;

/// <summary>A slider in percent, with its name and a box to type the value in.</summary>
public partial class SliderRow : UserControl
{
    public static readonly DependencyProperty LabelProperty = DependencyProperty.Register(nameof(Label), typeof(string), typeof(SliderRow));
    public static readonly DependencyProperty ValueProperty = DependencyProperty.Register(nameof(Value), typeof(int), typeof(SliderRow),
        new FrameworkPropertyMetadata(100, FrameworkPropertyMetadataOptions.BindsTwoWayByDefault, (row, _) => ((SliderRow)row).Show()));

    bool isTyping;
    int before = 100;

    public SliderRow() => InitializeComponent();

    public string Label { get => (string)GetValue(LabelProperty); set => SetValue(LabelProperty, value); }
    public int Value { get => (int)GetValue(ValueProperty); set => SetValue(ValueProperty, value); }

    /// <summary>Takes what was typed as far as the slider goes. What is no number changes nothing.</summary>
    public void Finish()
    {
        if (Typed is { } value) Change((int)Math.Clamp(value, PartChoice.Least, PartChoice.Most));
        Show();
    }

    double? Typed => double.TryParse(Box.Text.Replace('%', ' ').Replace(',', '.'), NumberStyles.AllowDecimalPoint | NumberStyles.AllowLeadingWhite | NumberStyles.AllowTrailingWhite,
        CultureInfo.InvariantCulture, out var value) ? Math.Round(value) : null;

    /// <summary>Not by setting Value: the box gets its first text before the window connects this row to its part, and a value that was set goes before the connection.</summary>
    void Change(int value) => SetCurrentValue(ValueProperty, value);

    void Show()
    {
        if (!isTyping) Box.Text = $"{Value} %";
    }

    /// <summary>A value that is within reach counts at once. Others may be half typed.</summary>
    void OnTyped(object sender, TextChangedEventArgs e)
    {
        if (Typed is not { } value || value < PartChoice.Least || value > PartChoice.Most) return;
        isTyping = true;
        Change((int)value);
        isTyping = false;
    }

    void OnKey(object sender, KeyEventArgs e)
    {
        if (e.Key is not (Key.Enter or Key.Escape)) return;
        if (e.Key == Key.Escape) Box.Text = $"{before} %";
        Finish();
        Box.SelectAll();
        e.Handled = true;
    }

    /// <summary>The first click selects everything, so that typing replaces it.</summary>
    void OnClick(object sender, MouseButtonEventArgs e)
    {
        if (Box.IsKeyboardFocusWithin) return;
        Box.Focus();
        e.Handled = true;
    }

    void OnEnter(object sender, KeyboardFocusChangedEventArgs e)
    {
        before = Value;
        Box.SelectAll();
    }

    void OnLeave(object sender, KeyboardFocusChangedEventArgs e) => Finish();
    void OnReset(object sender, MouseButtonEventArgs e) => Change(100);
}
