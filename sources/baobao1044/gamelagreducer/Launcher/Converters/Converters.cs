using System.Globalization;
using System.Windows;
using System.Windows.Data;

namespace GameLagReducer.Converters;

/// <summary>
/// Converts a boolean to Visibility. True → Visible, False → Collapsed.
/// Inverts if Parameter="invert".
/// </summary>
public class BoolToVisibilityConverter : IValueConverter
{
    public object Convert(object value, System.Type targetType, object parameter, CultureInfo culture)
    {
        var b = value is bool b1 && b1;
        if (parameter is string s && s == "invert") b = !b;
        return b ? Visibility.Visible : Visibility.Collapsed;
    }

    public object ConvertBack(object value, System.Type targetType, object parameter, CultureInfo culture)
    {
        var v = value is Visibility vis && vis == Visibility.Visible;
        if (parameter is string s && s == "invert") v = !v;
        return v;
    }
}

/// <summary>
/// Converts a string to Visibility. Non-empty → Visible, empty/null → Collapsed.
/// </summary>
public class StringToVisibilityConverter : IValueConverter
{
    public object Convert(object value, System.Type targetType, object parameter, CultureInfo culture)
    {
        var s = value as string;
        return !string.IsNullOrEmpty(s) ? Visibility.Visible : Visibility.Collapsed;
    }

    public object ConvertBack(object value, System.Type targetType, object parameter, CultureInfo culture)
        => throw new System.NotImplementedException();
}
