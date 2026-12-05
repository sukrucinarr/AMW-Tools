/**
 * El padrón de procesos.
 *
 * Un `ps` real del Sprite, leído como censo burocrático: cuántos vecinos hay
 * en la casa, cuántos muertos siguen sentados (los zombies; el gato asegura
 * que uno se llama gerald) y quién lleva más tiempo en el edificio (el elder).
 * No inventa nada: si ps no contesta, el censo declara que el encargado fue
 * mordido y se va.
 */
import { execFile } from "node:child_process";
import { promisify } from "node:util";

const run = promisify(execFile);

export interface Census {
  total: number;
  zombies: number;
  elder: { pid: string; comm: string; up: string } | null;
  note?: string;
}

/** Segundos → "4 days" / "3 h" / "12 min" / "59 s". */
export function formatUp(sec: number): string {
  if (sec < 60) return `${sec} s`;
  if (sec < 3600) return `${Math.floor(sec / 60)} min`;
  if (sec < 86400) return `${Math.floor(sec / 3600)} h`;
  const d = Math.floor(sec / 86400);
  return `${d} day${d === 1 ? "" : "s"}`;
}

/** Parsea la salida de `ps -eo pid=,etimes=,stat=,comm=`. */
export function parsePs(out: string): Census {
  const rows = out
    .trim()
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean)
    .map((l) => {
      const parts = l.split(/\s+/);
      const pid = parts[0] ?? "?";
      const etimes = Number.parseInt(parts[1] ?? "0", 10) || 0;
      const stat = parts[2] ?? "";
      const comm = parts.slice(3).join(" ") || "unknown";
      return { pid, etimes, stat, comm };
    });

  let zombies = 0;
  for (const r of rows) {
    if (r.stat.includes("Z")) zombies += 1;
  }
  // El elder: quien más tiempo lleva (ps no ordena por edad).
  const oldest = rows.reduce<{ pid: string; comm: string; etimes: number } | null>((acc, r) => {
    if (!acc || r.etimes > acc.etimes) return { pid: r.pid, comm: r.comm, etimes: r.etimes };
    return acc;
  }, null);
  const elder: Census["elder"] = oldest
    ? { pid: oldest.pid, comm: oldest.comm, up: formatUp(oldest.etimes) }
    : null;

  return { total: rows.length, zombies, elder };
}

export async function realCensus(): Promise<Census> {
  try {
    const { stdout } = await run("ps", ["-eo", "pid=,etimes=,stat=,comm="], { timeout: 4_000 });
    return parsePs(stdout);
  } catch {
    return { total: 0, zombies: 0, elder: null, note: "the census taker was bitten." };
  }
}
