using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;

namespace Chimera.App;

/// <summary>Something to choose from a list.</summary>
public interface IChoice
{
    string Name { get; }

    /// <summary>What else to say about it, such as the mod it is from.</summary>
    string From { get; }
}

/// <summary>A button that opens a list to search in.</summary>
public partial class Picker : UserControl
{
    sealed record Nothing(string Name) : IChoice
    {
        public string From => "";
    }

    public static readonly DependencyProperty ChoicesProperty = DependencyProperty.Register(nameof(Choices), typeof(IReadOnlyList<IChoice>), typeof(Picker), new(null));
    public static readonly DependencyProperty SelectedProperty = DependencyProperty.Register(nameof(Selected), typeof(IChoice), typeof(Picker),
        new FrameworkPropertyMetadata(null, FrameworkPropertyMetadataOptions.BindsTwoWayByDefault, (d, _) => ((Picker)d).ShowCurrent()));
    public static readonly DependencyProperty NoneTextProperty = DependencyProperty.Register(nameof(NoneText), typeof(string), typeof(Picker), new("", (d, _) => ((Picker)d).ShowCurrent()));
    public static readonly DependencyProperty CanBeNoneProperty = DependencyProperty.Register(nameof(CanBeNone), typeof(bool), typeof(Picker), new(false));

    public Picker() => InitializeComponent();

    public IReadOnlyList<IChoice>? Choices { get => (IReadOnlyList<IChoice>?)GetValue(ChoicesProperty); set => SetValue(ChoicesProperty, value); }
    public IChoice? Selected { get => (IChoice?)GetValue(SelectedProperty); set => SetValue(SelectedProperty, value); }

    /// <summary>What to say when nothing is selected.</summary>
    public string NoneText { get => (string)GetValue(NoneTextProperty); set => SetValue(NoneTextProperty, value); }
    public bool CanBeNone { get => (bool)GetValue(CanBeNoneProperty); set => SetValue(CanBeNoneProperty, value); }

    void ShowCurrent()
    {
        Current.Text = Selected?.Name ?? NoneText;
        Current.Opacity = Selected is null ? 0.6 : 1;
    }

    void OnOpened(object? sender, EventArgs e)
    {
        Search.Text = "";
        Fill();
        Found.SelectedItem = Selected;
        if (Selected is not null) Found.ScrollIntoView(Selected);
        Search.Focus();
    }

    void OnSearch(object sender, TextChangedEventArgs e) => Fill();

    void Fill()
    {
        var found = (Choices ?? []).Where(c => c.Name.Contains(Search.Text.Trim(), StringComparison.CurrentCultureIgnoreCase) || c.From.Contains(Search.Text.Trim(), StringComparison.CurrentCultureIgnoreCase));
        Found.ItemsSource = (CanBeNone && Search.Text.Length == 0 ? found.Prepend(new Nothing(NoneText)) : found).ToList();
        if (Search.Text.Length > 0) Found.SelectedIndex = 0;
    }

    void OnSearchKey(object sender, KeyEventArgs e)
    {
        if (e.Key is Key.Down or Key.Up && Found.Items.Count > 0)
        {
            Found.SelectedIndex = Math.Clamp(Found.SelectedIndex + (e.Key == Key.Down ? 1 : -1), 0, Found.Items.Count - 1);
            Found.ScrollIntoView(Found.SelectedItem);
            e.Handled = true;
        }
        else OnListKey(sender, e);
    }

    void OnListKey(object sender, KeyEventArgs e)
    {
        if (e.Key == Key.Enter) Take();
        if (e.Key == Key.Escape) Close();
        e.Handled = e.Key is Key.Enter or Key.Escape;
    }

    void OnClick(object sender, MouseButtonEventArgs e)
    {
        if (ItemsControl.ContainerFromElement(Found, (DependencyObject)e.OriginalSource) is ListBoxItem) Take();
    }

    void Take()
    {
        if (Found.SelectedItem is IChoice choice) Selected = choice is Nothing ? null : choice;
        Close();
    }

    void Close()
    {
        Opener.IsChecked = false;
        Opener.Focus();
    }
}
