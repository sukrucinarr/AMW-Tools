using System;
using System.Globalization;
using System.Windows;
using System.Windows.Controls;
using GameLagReducer.Models;

namespace GameLagReducer;

/// <summary>
/// Modal editor for a Profile's name, description, and Tweaks.
/// Phase 7: replaces the Phase 1 stub in EditProfile_Click.
///
/// The editor edits a working copy (clone) of the profile. On Save, the clone
/// is committed back to the library. On Cancel, the clone is discarded.
/// Presets are read-only (caller checks before opening).
/// </summary>
public partial class ProfileEditorWindow : Window
{
    private readonly Profile _profile;
    private readonly Action<Profile> _onSave;

    /// <summary>Opens the editor for `profile`. `onSave` is invoked on Save.</summary>
    public ProfileEditorWindow(Profile profile, Action<Profile> onSave)
    {
        InitializeComponent();
        _profile = profile;
        _onSave = onSave;
        LoadFromProfile();
    }

    private void LoadFromProfile()
    {
        NameBox.Text = _profile.Name;
        DescBox.Text = _profile.Description;
        var t = _profile.Tweaks;

        // Render scale mode combo (select by Tag string)
        for (int i = 0; i < RenderScaleModeBox.Items.Count; i++)
        {
            if (RenderScaleModeBox.Items[i] is ComboBoxItem item
                && item.Tag is string tag && tag == t.RenderScaleMode.ToString())
            {
                RenderScaleModeBox.SelectedIndex = i;
                break;
            }
        }

        RenderScaleSlider.Value = t.RenderScale;
        UpdateRenderScaleLabel();
        CustomWidthBox.Text = t.CustomWidth.ToString(CultureInfo.InvariantCulture);
        CustomHeightBox.Text = t.CustomHeight.ToString(CultureInfo.InvariantCulture);
        FpsCapBox.Text = t.FpsCap.ToString(CultureInfo.InvariantCulture);

        SimplifyVsBox.IsChecked = t.SimplifyVertexShaders;
        SimplifyPsBox.IsChecked = t.SimplifyPixelShaders;
        SkipComputeBox.IsChecked = t.SkipComputeShaders;
        DisableTessBox.IsChecked = t.DisableTessellation;
        DisablePostBox.IsChecked = t.DisablePostProcessing;

        LodBiasBox.Text = t.LodBias.ToString(CultureInfo.InvariantCulture);
        MaxMipBox.Text = t.MaxTextureMipLevel.ToString(CultureInfo.InvariantCulture);

        DisableGsBox.IsChecked = t.DisableGeometryShader;
        MsaaOffBox.IsChecked = t.MsaaOff;
        SkipSmallDrawsBox.IsChecked = t.SkipSmallDraws;
        SmallDrawThresholdBox.Text = t.SkipSmallDrawThreshold.ToString(CultureInfo.InvariantCulture);

        UpdatePanelVisibility();
        UpdateSmallDrawVisibility();
    }

    private bool SaveToProfile()
    {
        _profile.Name = string.IsNullOrWhiteSpace(NameBox.Text) ? "Untitled" : NameBox.Text.Trim();
        _profile.Description = DescBox.Text ?? string.Empty;

        var t = _profile.Tweaks;

        // Render scale mode
        if (RenderScaleModeBox.SelectedItem is ComboBoxItem modeItem && modeItem.Tag is string modeTag)
        {
            t.RenderScaleMode = Enum.Parse<RenderScaleMode>(modeTag);
        }

        t.RenderScale = RenderScaleSlider.Value;
        if (!int.TryParse(CustomWidthBox.Text, NumberStyles.Integer, CultureInfo.InvariantCulture, out int cw) || cw < 1)
        {
            MessageBox.Show("Custom width must be a positive integer.", "Invalid", MessageBoxButton.OK, MessageBoxImage.Warning);
            return false;
        }
        t.CustomWidth = cw;
        if (!int.TryParse(CustomHeightBox.Text, NumberStyles.Integer, CultureInfo.InvariantCulture, out int ch) || ch < 1)
        {
            MessageBox.Show("Custom height must be a positive integer.", "Invalid", MessageBoxButton.OK, MessageBoxImage.Warning);
            return false;
        }
        t.CustomHeight = ch;

        if (!int.TryParse(FpsCapBox.Text, NumberStyles.Integer, CultureInfo.InvariantCulture, out int fps) || fps < 0)
        {
            MessageBox.Show("FPS cap must be 0 or a positive integer.", "Invalid", MessageBoxButton.OK, MessageBoxImage.Warning);
            return false;
        }
        t.FpsCap = fps;

        t.SimplifyVertexShaders = SimplifyVsBox.IsChecked == true;
        t.SimplifyPixelShaders = SimplifyPsBox.IsChecked == true;
        t.SkipComputeShaders = SkipComputeBox.IsChecked == true;
        t.DisableTessellation = DisableTessBox.IsChecked == true;
        t.DisablePostProcessing = DisablePostBox.IsChecked == true;

        if (!double.TryParse(LodBiasBox.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out double lod))
        {
            MessageBox.Show("LOD bias must be a number.", "Invalid", MessageBoxButton.OK, MessageBoxImage.Warning);
            return false;
        }
        t.LodBias = lod;

        if (!int.TryParse(MaxMipBox.Text, NumberStyles.Integer, CultureInfo.InvariantCulture, out int mip) || mip < 0)
        {
            MessageBox.Show("Max texture mip level must be 0 or a positive integer.", "Invalid", MessageBoxButton.OK, MessageBoxImage.Warning);
            return false;
        }
        t.MaxTextureMipLevel = mip;

        t.DisableGeometryShader = DisableGsBox.IsChecked == true;
        t.MsaaOff = MsaaOffBox.IsChecked == true;
        t.SkipSmallDraws = SkipSmallDrawsBox.IsChecked == true;
        if (!int.TryParse(SmallDrawThresholdBox.Text, NumberStyles.Integer, CultureInfo.InvariantCulture, out int threshold) || threshold < 1)
        {
            MessageBox.Show("Small-draw threshold must be a positive integer.", "Invalid", MessageBoxButton.OK, MessageBoxImage.Warning);
            return false;
        }
        t.SkipSmallDrawThreshold = threshold;

        return true;
    }

    private void UpdatePanelVisibility()
    {
        if (RenderScaleModeBox.SelectedItem is ComboBoxItem item && item.Tag is string tag)
        {
            ScalePanel.Visibility = tag == "Scale" ? Visibility.Visible : Visibility.Collapsed;
            CustomPanel.Visibility = tag == "Custom" ? Visibility.Visible : Visibility.Collapsed;
        }
    }

    private void UpdateSmallDrawVisibility()
    {
        if (SmallDrawThresholdPanel == null) return;
        SmallDrawThresholdPanel.Visibility = SkipSmallDrawsBox.IsChecked == true ? Visibility.Visible : Visibility.Collapsed;
    }

    private void SkipSmallDraws_Changed(object sender, RoutedEventArgs e)
    {
        UpdateSmallDrawVisibility();
    }

    private void UpdateRenderScaleLabel()
    {
        RenderScaleLabel.Text = $"{RenderScaleSlider.Value:0.00}x";
    }

    private void RenderScaleMode_Changed(object sender, SelectionChangedEventArgs e)
    {
        // Fires during Load too; guard against null panels (not yet built).
        if (ScalePanel == null) return;
        UpdatePanelVisibility();
    }

    private void RenderScale_Changed(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (RenderScaleLabel == null) return;
        UpdateRenderScaleLabel();
    }

    private void Save_Click(object sender, RoutedEventArgs e)
    {
        if (!SaveToProfile()) return;  // validation failed, keep dialog open
        _onSave(_profile);
        DialogResult = true;
        Close();
    }

    private void Cancel_Click(object sender, RoutedEventArgs e)
    {
        DialogResult = false;
        Close();
    }
}
