using System.Windows;
using System.Windows.Controls;
using System.Windows.Data;

namespace Chimera.App;

/// <summary>The list of the game's dinosaurs, to import them from.</summary>
public partial class ImportScreen : UserControl
{
    public ImportScreen()
    {
        InitializeComponent();
        DataContextChanged += (_, e) =>
        {
            if (e.NewValue is ImportModel model) model.PropertyChanged += (_, c) => Show(model, c.PropertyName);
        };
    }

    public event EventHandler? CloseWanted;

    void Show(ImportModel model, string? changed)
    {
        if (changed == nameof(ImportModel.Rows))
        {
            List.ItemsSource = model.Rows;
            CollectionViewSource.GetDefaultView(model.Rows).Filter = r => r is ImportRow row && model.Shows(row);
        }
        else if (changed == nameof(ImportModel.Search) && List.ItemsSource is not null) CollectionViewSource.GetDefaultView(model.Rows).Refresh();
    }

    void OnClose(object sender, RoutedEventArgs e) => CloseWanted?.Invoke(this, EventArgs.Empty);
}
