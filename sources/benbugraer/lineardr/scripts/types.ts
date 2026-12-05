import { copyFile, mkdir, readFile, writeFile } from "node:fs/promises";
import { homedir } from "node:os";
import { join } from "node:path";
const root = join(homedir(), ".config/herdr-app");
await mkdir(".types", { recursive: true });
for (const name of ["gpui-kit.d.ts", "herdr.d.ts"]) await copyFile(join(root, name), join(".types", name));
const herdr = await readFile(".types/herdr.d.ts", "utf8");
await writeFile(".types/herdr.d.ts", `declare module "herdr" {\n${herdr}\n}\n`);
