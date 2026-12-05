using System.Text.Json.Serialization;

namespace GameLagReducer.Models;

/// <summary>
/// Render-scale mode. Controls how the backbuffer is resized relative to the display.
/// </summary>
public enum RenderScaleMode
{
    /// <summary>No scaling. Game renders at native resolution.</summary>
    Off,
    /// <summary>Fixed scale factor (e.g. 0.75 = 75% of native). GPU upscaling handles the rest.</summary>
    Scale,
    /// <summary>Fixed custom resolution (e.g. 1280x720). Bypasses native entirely.</summary>
    Custom,
}

/// <summary>
/// All tweak knobs applied at runtime via GPU hooks. Each maps to a hook behavior.
/// Values are conservative defaults; users override per-game via Profile.
/// </summary>
public class Tweaks
{
    /// <summary>Render-scale mode. Off = no change.</summary>
    public RenderScaleMode RenderScaleMode { get; set; } = RenderScaleMode.Off;

    /// <summary>Scale factor (0.5 - 1.0). Only used when RenderScaleMode = Scale.</summary>
    public double RenderScale { get; set; } = 0.75;

    /// <summary>Custom render width in pixels. Only used when RenderScaleMode = Custom.</summary>
    public int CustomWidth { get; set; } = 1280;

    /// <summary>Custom render height in pixels. Only used when RenderScaleMode = Custom.</summary>
    public int CustomHeight { get; set; } = 720;

    /// <summary>Target FPS cap. 0 = uncapped. Throttles Present() to hit target frame time.</summary>
    public int FpsCap { get; set; } = 0;

    /// <summary>Simplify vertex shaders (skip non-essential lighting/transform). Reduces GPU vertex load.</summary>
    public bool SimplifyVertexShaders { get; set; } = false;

    /// <summary>Simplify pixel/fragment shaders (skip post-processing: bloom, blur, DoF).</summary>
    public bool SimplifyPixelShaders { get; set; } = false;

    /// <summary>Skip compute shaders (no-op). Heavy compute like GI/particle sim gets disabled.</summary>
    public bool SkipComputeShaders { get; set; } = false;

    /// <summary>LOD bias. Positive = use lower-detail mips sooner. 0 = no change.</summary>
    public double LodBias { get; set; } = 0.0;

    /// <summary>Disable tessellation. Saves GPU on high-poly terrain/character meshes.</summary>
    public bool DisableTessellation { get; set; } = false;

    /// <summary>Disable post-processing entirely (replace post-process shaders with pass-through).</summary>
    public bool DisablePostProcessing { get; set; } = false;

    /// <summary>Maximum texture mip level. Higher = lower texture detail. 0 = no limit.</summary>
    public int MaxTextureMipLevel { get; set; } = 0;

    /// <summary>Disable geometry shaders (E_FAIL on D3D11 CreateGeometryShader; strip GS stage from VK pipelines).</summary>
    public bool DisableGeometryShader { get; set; } = false;

    /// <summary>Force MSAA off (D3D11 SampleDesc.Count=1; glDisable(GL_MULTISAMPLE); VK rasterizerSamples=1).</summary>
    public bool MsaaOff { get; set; } = false;

    /// <summary>EXPERIMENTAL: drop draw calls below the threshold (D3D11 only). Off by default — can hide UI.</summary>
    public bool SkipSmallDraws { get; set; } = false;

    /// <summary>Draw-call IndexCount*InstanceCount threshold for SkipSmallDraws.</summary>
    public int SkipSmallDrawThreshold { get; set; } = 256;

    /// <summary>Returns true if any tweak is non-default (i.e. would actually do something).</summary>
    [JsonIgnore]
    public bool HasAnyTweak =>
        RenderScaleMode != RenderScaleMode.Off ||
        FpsCap > 0 ||
        SimplifyVertexShaders ||
        SimplifyPixelShaders ||
        SkipComputeShaders ||
        LodBias != 0.0 ||
        DisableTessellation ||
        DisablePostProcessing ||
        MaxTextureMipLevel > 0 ||
        DisableGeometryShader ||
        MsaaOff ||
        SkipSmallDraws;
}
