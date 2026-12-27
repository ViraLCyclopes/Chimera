using System.Globalization;
using System.Windows.Data;

namespace Chimera.App;

/// <summary>Turns a yes into a no, for bindings.</summary>
public sealed class Not : IValueConverter
{
    public static readonly Not Converter = new();
    public object Convert(object value, Type targetType, object parameter, CultureInfo culture) => value is not true;
    public object ConvertBack(object value, Type targetType, object parameter, CultureInfo culture) => value is not true;
}
