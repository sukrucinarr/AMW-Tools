/**
 * El diario de guardia.
 *
 * Cada cacería deja una línea en un archivo real del Sprite (journal.txt,
 * junto al acta). No es decoración: es persistencia de verdad, y la web la
 * lee tal cual. El gato lleva su bitácora como se llevan los diarios de
 * guardia serios: una línea, cero adjetivos, un quip.
 */
import fs from "node:fs/promises";
import path from "node:path";

export interface JournalEntry {
  at: string;
  line: string;
}

export class Journal {
  constructor(
    private readonly file: string,
    private readonly nowIso: () => string = () => new Date().toISOString(),
  ) {}

  async append(line: string): Promise<void> {
    await fs.mkdir(path.dirname(this.file), { recursive: true });
    await fs.appendFile(this.file, `${this.nowIso()}\t${line}\n`, "utf8");
  }

  /** Las últimas n entradas, la más nueva primero. */
  async recent(n = 8): Promise<JournalEntry[]> {
    let raw = "";
    try {
      raw = await fs.readFile(this.file, "utf8");
    } catch {
      return []; // el diario aún no existe: la primera patrulla lo funda.
    }
    return raw
      .trim()
      .split("\n")
      .filter(Boolean)
      .slice(-n)
      .reverse()
      .map((l) => {
        const i = l.indexOf("\t");
        return { at: i === -1 ? "" : l.slice(0, i), line: i === -1 ? l : l.slice(i + 1) };
      });
  }
}

/** Los quips del turno. Rota por número de ronda: determinista y probado. */
const QUIPS = [
  "the leaf remains superior.",
  "port 22 knocked. nobody was home.",
  "gerald is still dead. good.",
  "the fridge hums on schedule.",
  "the tofu aged another day. respect.",
  "no boxes were sat in. a sacrifice.",
];

/** La línea de guardia de una ronda de cacería. */
export function journalLine(hunts: number, found: number, gifts: number): string {
  const quip = QUIPS[hunts % QUIPS.length] ?? QUIPS[0]!;
  return `night ${hunts} — ${found} finding${found === 1 ? "" : "s"} in the dark, ${gifts} brought home. ${quip}`;
}
