using System.Text.Json.Serialization;

namespace GameLagReducer.Models;

/// <summary>
/// Profile kind. Presets are built-in defaults; Custom profiles are user-created per-game.
/// </summary>
public enum ProfileKind
{
    /// <summary>Built-in preset (Low/Medium/Balanced/Flat). Cannot be deleted, only overridden per-game.</summary>
    Preset,
    /// <summary>User-created profile. Can be assigned to any game, exported/imported.</summary>
    Custom,
}

/// <summary>
/// A tweak profile. Presets ship with the launcher; custom profiles are user-defined.
/// Games reference a profile by Id; per-game overrides merge on top of the base profile.
/// </summary>
public class Profile
{
    /// <summary>Stable unique id. Built-in presets use fixed ids ("preset-low", etc.).</summary>
    public string Id { get; set; } = Guid.NewGuid().ToString("N");

    /// <summary>User-facing display name.</summary>
    public string Name { get; set; } = string.Empty;

    /// <summary>Profile kind. Presets are read-only defaults.</summary>
    public ProfileKind Kind { get; set; } = ProfileKind.Custom;

    /// <summary>Optional description shown in UI.</summary>
    public string Description { get; set; } = string.Empty;

    /// <summary>The tweak settings this profile applies.</summary>
    public Tweaks Tweaks { get; set; } = new();

    /// <summary>True if this is a built-in preset (cannot be deleted by user).</summary>
    [JsonIgnore]
    public bool IsPreset => Kind == ProfileKind.Preset;

    /// <summary>Creates the built-in presets (Low/Medium/Balanced/Flat).</summary>
    public static IEnumerable<Profile> CreateBuiltInPresets() => new[]
    {
        new Profile
        {
            Id = "preset-low",
            Name = "Low (Max FPS)",
            Kind = ProfileKind.Preset,
            Description = "Aggressive tweaks for maximum FPS. Visual quality reduced significantly.",
            Tweaks = new Tweaks
            {
                RenderScaleMode = RenderScaleMode.Scale,
                RenderScale = 0.5,
                FpsCap = 0,
                SimplifyVertexShaders = true,
                SimplifyPixelShaders = true,
                SkipComputeShaders = true,
                LodBias = 2.0,
                DisableTessellation = true,
                DisablePostProcessing = true,
                MaxTextureMipLevel = 3,
            },
        },
        new Profile
        {
            Id = "preset-medium",
            Name = "Medium (Balanced)",
            Kind = ProfileKind.Preset,
            Description = "Balanced tweaks. Noticeable FPS gain with acceptable visual quality.",
            Tweaks = new Tweaks
            {
                RenderScaleMode = RenderScaleMode.Scale,
                RenderScale = 0.75,
                FpsCap = 0,
                SimplifyPixelShaders = true,
                SkipComputeShaders = false,
                LodBias = 1.0,
                DisableTessellation = true,
                DisablePostProcessing = true,
                MaxTextureMipLevel = 1,
            },
        },
        new Profile
        {
            Id = "preset-balanced",
            Name = "Balanced (Light)",
            Kind = ProfileKind.Preset,
            Description = "Light tweaks. Small FPS gain, minimal visual impact.",
            Tweaks = new Tweaks
            {
                RenderScaleMode = RenderScaleMode.Off,
                FpsCap = 0,
                SimplifyPixelShaders = false,
                LodBias = 0.5,
                DisableTessellation = false,
                DisablePostProcessing = false,
                MaxTextureMipLevel = 0,
            },
        },
        new Profile
        {
            Id = "preset-flat",
            Name = "Flat (Max FPS)",
            Kind = ProfileKind.Preset,
            Description = "Max-FPS tier: flat pixel shaders, compute/tessellation/geometry shaders off, MSAA off, low mips. Keeps vertex shader (correct silhouette). Visuals break intentionally.",
            Tweaks = new Tweaks
            {
                RenderScaleMode = RenderScaleMode.Scale,
                RenderScale = 0.5,
                FpsCap = 0,
                SimplifyVertexShaders = false,
                SimplifyPixelShaders = true,
                SkipComputeShaders = true,
                LodBias = 2.0,
                DisableTessellation = true,
                DisablePostProcessing = true,
                MaxTextureMipLevel = 8,
                DisableGeometryShader = true,
                MsaaOff = true,
                SkipSmallDraws = false,
            },
        },
    };
}
