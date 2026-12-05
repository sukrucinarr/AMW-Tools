import { build, transform } from "esbuild";
import { readFile } from "node:fs/promises";

// Herdr's JS host has no Web Encoding API. Run the TS shim before the bundled Effect code.
const shimSource = await readFile("src/utf8-shim.ts", "utf8");
const shim = await transform(shimSource, { loader: "ts", target: "es2022" });

await build({ entryPoints: ["src/main.ts"], outfile: "mods/lineardr/main.js", bundle: true, format: "esm", platform: "neutral", target: "es2022", external: ["herdr", "gpui-kit", "gpui-base"], minify: true, legalComments: "none", banner: { js: shim.code } });
await build({ entryPoints: ["src/tabs.ts"], outfile: "examples/lineardr-tabs/main.js", bundle: true, format: "esm", platform: "neutral", target: "es2022", external: ["herdr", "gpui-kit", "gpui-base"], legalComments: "none" });
