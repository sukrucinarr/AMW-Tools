// Smoke test: verifies the Flat (Max FPS) preset is seeded by
// Profile.CreateBuiltInPresets() with the correct 4 new tweak fields and the
// intended max-FPS values. No GUI / no GPU needed.
//
//   dotnet run --project Launcher.SmokeTests
// Exits 0 on pass, 1 on any assertion failure.

using System;
using System.Linq;
using System.Text.Json;
using GameLagReducer.Models;

int failures = 0;
void CK(bool cond, string name) { if (!cond) { Console.WriteLine($"FAIL: {name}"); failures++; } }

var presets = Profile.CreateBuiltInPresets().ToList();
CK(presets.Any(p => p.Id == "preset-flat"), "preset-flat exists in CreateBuiltInPresets");
CK(presets.Count() == 4, "4 built-in presets (Low/Medium/Balanced/Flat)");

var flat = presets.First(p => p.Id == "preset-flat");
CK(flat.Kind == ProfileKind.Preset, "preset-flat is a Preset (read-only, badges in UI)");
var t = flat.Tweaks;

// The 4 new fields are present and have the expected defaults/preset values.
CK(t.DisableGeometryShader == true, "DisableGeometryShader = true");
CK(t.MsaaOff == true, "MsaaOff = true");
CK(t.SkipSmallDraws == false, "SkipSmallDraws = false (off even in preset)");
CK(t.SkipSmallDrawThreshold == 256, "SkipSmallDrawThreshold = 256 (default)");

// Flatness is achieved via pixel shader, NOT vertex (keep silhouette).
CK(t.SimplifyVertexShaders == false, "SimplifyVertexShaders = false (keep VS -> silhouette)");
CK(t.SimplifyPixelShaders == true, "SimplifyPixelShaders = true (flat)");
CK(t.SkipComputeShaders == true, "SkipComputeShaders = true");
CK(t.DisableTessellation == true, "DisableTessellation = true");
CK(t.DisablePostProcessing == true, "DisablePostProcessing = true");
CK(t.MaxTextureMipLevel == 8, "MaxTextureMipLevel = 8");
CK(Math.Abs(t.LodBias - 2.0) < 1e-9, "LodBias = 2.0");
CK(t.RenderScaleMode == RenderScaleMode.Scale && Math.Abs(t.RenderScale - 0.5) < 1e-9, "RenderScale Scale 0.5");

// HasAnyTweak must report true (exercises the new-field additions to it).
CK(t.HasAnyTweak, "HasAnyTweak = true");

// Round-trip via the same System.Text.Json options the launcher uses for
// export/import + persistence + IPC. The 4 new fields must serialize under
// camelCase and survive a deserialize round-trip.
var opts = new JsonSerializerOptions { PropertyNamingPolicy = JsonNamingPolicy.CamelCase };
string json = JsonSerializer.Serialize(flat, opts);
CK(json.Contains("\"disableGeometryShader\":true"), "JSON serializes disableGeometryShader");
CK(json.Contains("\"msaaOff\":true"), "JSON serializes msaaOff");
CK(json.Contains("\"skipSmallDraws\":false"), "JSON serializes skipSmallDraws");
CK(json.Contains("\"skipSmallDrawThreshold\":256"), "JSON serializes skipSmallDrawThreshold");

var roundTrip = JsonSerializer.Deserialize<Profile>(json, opts);
CK(roundTrip != null && roundTrip!.Tweaks.DisableGeometryShader == true
   && roundTrip.Tweaks.MsaaOff == true
   && roundTrip.Tweaks.SkipSmallDraws == false
   && roundTrip.Tweaks.SkipSmallDrawThreshold == 256,
   "Round-trip preserves the 4 new fields");

if (failures == 0)
{
    Console.WriteLine("ALL PASS (Launcher.SmokeTests)");
    Console.WriteLine("--- preset-flat JSON ---");
    Console.WriteLine(json);
    return 0;
}
Console.WriteLine($"{failures} FAILURES");
return 1;
