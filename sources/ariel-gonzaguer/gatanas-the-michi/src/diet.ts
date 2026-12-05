/**
 * La dieta de Gatanás: cómo decide qué regalo merece tu hallazgo.
 *
 * Regla de oro felina:
 *  - Algo útil de verdad → **una GPU** (el regalo que sabe que quieres).
 *  - Nada digno de ti → **una hoja de árbol** (inútil, pero es el gesto).
 *  - Algo que huele a problema pero aún se salva → **tofu fermentado**
 *    (un manjar con carácter, nunca algo asqueroso).
 *
 * La heurística decide sin gastar un token. El modelo solo entra si la
 * heurística duda, o para ponerle prosa felina al veredicto.
 */
import type { Prey } from "./prey.js";
import type { GiftKind } from "./prey.js";
import type { Judge } from "./typesafe.js";
import { jevCost } from "./typesafe.js";

export interface DietInput {
  prey: Prey;
  /** Cuántos servicios hay vivos en el Sprite ahora mismo. */
  liveServices: number;
  /** Cuántas vidas le quedan al gato. */
  livesRemaining: number;
  /** Nivel de café del humano (0-10). Solo afecta el tono, no el regalo. */
  humanCoffee?: number;
  /** Si el humano rechazó un regalo de este mismo tipo antes. */
  rejectedKinds?: GiftKind[];
}

export interface DietVerdict {
  kind: GiftKind;
  /** 0..1. Cuánto confía el gato en su juicio. */
  confidence: number;
  /** Por qué, en clave felina y breve. */
  reason: string;
  /** Qué regalo de verdad sugiere, si es GPU o tofu. */
  practical: string;
}

const GPU = (practical: string, reason: string, confidence = 0.9): DietVerdict => ({
  kind: "gpu",
  confidence,
  reason,
  practical,
});
const LEAF = (reason: string, confidence = 0.85): DietVerdict => ({
  kind: "leaf",
  confidence,
  reason,
  practical: "Nothing to fix. The Sprite is fine.",
});
const TOFU = (practical: string, reason: string, confidence = 0.85): DietVerdict => ({
  kind: "tofu",
  confidence,
  reason,
  practical,
});

/**
 * Heurística: rápida, determinista y sin tokens. Devuelve `null` cuando no
 * sabe (y entonces el gato consulta a su oráculo).
 */
export function judgeHeuristic(input: DietInput): DietVerdict | null {
  const { prey, liveServices, livesRemaining } = input;
  const sightings = prey.sightings;

  if (prey.category === "process") {
    if (/zombi/.test(prey.title)) {
      return sightings >= 3
        ? TOFU("Kill the parent or restart the service that spawned them.", "Zombies several nights running. I aged this one for you: a strong tofu, best enjoyed with the jar closed.")
        : LEAF("A newborn zombie is not a gift: it's your fridge.");
    }
    return LEAF("Long-running processes are normal in a sleeping Sprite.");
  }

  if (prey.category === "disk") {
    if (/disk at (\d+(\.\d+)?)%/.test(prey.title)) {
      const pct = Number(prey.title.match(/disk at (\d+(\.\d+)?)%/)![1]);
      if (pct >= 92) return GPU("Clean /tmp, logs and old checkpoints; then reboot.", "Almost homeless. This is a real gift.", 0.95);
      if (pct >= 80) return sightings >= 2 ? TOFU("Move cold data or delete checkpoints.", "It grows every night. I'm aging this one for you: still a delicacy if you act today.") : LEAF("There's still room.");
    }
    return LEAF("No rush.");
  }

  if (prey.category === "service") {
    if (/stopped/.test(prey.title)) {
      return livesRemaining >= 1
        ? GPU("Restart the service with `sprite-env services restart <name>`.", "A fallen service is a mouse that got away.")
        : TOFU("Decide whether that service should exist.", "Stopped or dead? I have no lives left to find out.", 0.6);
    }
    return LEAF("Service alive.");
  }

  if (prey.category === "log") {
    if (/huge/.test(prey.title)) {
      return sightings >= 2 ? TOFU("Truncate the log and check for an error in a loop.", "Fatter every night: it's fermenting nicely, but don't let it fill your box.") : LEAF("It was just fat, nothing more.");
    }
    if (/fresh errors/.test(prey.title)) {
      // 3 errores son ruido; muchos, un regalo.
      const matches = prey.evidence.match(/\b(error|fatal|panic|traceback|exception)\b/gi);
      const count = matches ? matches.length : 0;
      if (count >= 8) return GPU("Find the stack in the log and fix the throw.", `I heard ${count} screams in the same wall. That's not noise: it's a trapped cat.`, 0.95);
      if (count >= 3) return TOFU("Check whether the log repeats the same error: it may be a retry loop.", "It repeats the same cry every night. An acquired taste: savor it, then break the loop.");
    }
    return LEAF("A normal log is a boring log. Perfect.");
  }

  if (prey.category === "arena") {
    return GPU("Empty /tmp (`find /tmp -type f -mtime +1 -delete`).", "A full litter box. The most disgusting and the most valuable thing: I bring it to you with all the disgust.");
  }

  return null;
}

/**
 * Elige el regalo final mezclando heurística, memoria de rechazos y vidas.
 * Es una función pura: la usan tanto el motor real como las pruebas.
 */
export function chooseGift(input: DietInput, heuristic: DietVerdict | null): DietVerdict {
  const base = heuristic ?? judgeHeuristic(input) ?? LEAF("Nothing to see here.");
  const rejected = input.rejectedKinds ?? [];
  // Un gato que te dio tofu tres veces y lo rechazaste pasa a la hoja.
  if (base.kind === "tofu" && rejected.filter((k) => k === "tofu").length >= 2) {
    return { ...base, kind: "leaf", confidence: Math.max(0.4, base.confidence - 0.3) };
  }
  // GPU sin vidas: el gato no puede comprometerse a cuidar nada.
  if (base.kind === "gpu" && input.livesRemaining === 0) {
    return { ...base, kind: "tofu", reason: `${base.reason} But I have no lives left to take care of it.` };
  }
  return base;
}

/**
 * El Sistema Uno en acción: cuando el reflejo duda, Jev opina. UNA sola
 * llamada con tres preguntas sobre la misma presa (regalo, valía y peligro),
 * que se evalúan en paralelo. La respuesta la trata el gato como cualquier
 * otro veredicto: `chooseGift` le aplica sus reglas de rechazos y vidas.
 *
 * Umbrales con criterio (la docs de TypeSafe lo pide):
 *  - Noul < 0.3 → hoja: ni siquiera vale un regalo.
 *  - Score ≥ 1.5 con hoja → tofu: peligro creciente merece atención humana.
 *  - Un `choice` fuera de las tres opciones → null (jamás se confía a ciegas).
 *
 * Devuelve el veredicto más tokens/costo para la billetera, o null si el
 * juez no respondió (y entonces manda el reflejo puro).
 */
export async function judgeWithJev(
  judge: Judge | null | undefined,
  input: DietInput,
): Promise<{ verdict: DietVerdict; tokens: number; cost: number } | null> {
  if (!judge) return null;
  const { prey } = input;
  const res = await judge.ask(
    {
      prey: {
        title: prey.title,
        category: prey.category,
        evidence: prey.evidence.slice(0, 1500),
        sightings: prey.sightings,
      },
      liveServices: input.liveServices,
      livesRemaining: input.livesRemaining,
    },
    {
      gift: {
        type: "choice",
        instructions:
          "Which gift should the cat bring the human for this finding? Judge usefulness and urgency, not cuteness.",
        criteria: {
          gpu: "Genuinely valuable: a fallen or stopped service, a disk almost full (92%+), many repeated errors in a log, or a full litter box (/tmp). Worth fixing today.",
          tofu: "Going wrong but still saveable: disk growing (80%+), a log fermenting with a few repeated errors, a zombie process several nights old. A problem worth attention soon.",
          leaf: "Nothing worthy: healthy processes, disk with room, normal logs, a newborn zombie. The gesture is the gift.",
        },
      },
      worth: {
        type: "noul",
        instructions: "Does `prey` represent something the human would actually want to know about today?",
      },
      danger: {
        type: "score",
        instructions: "How urgent is the problem in `prey`, judging by the evidence and the sightings?",
        criteria: ["healthy: nothing to act on", "warning: growing or repeating, act soon", "critical: act today or the Sprite suffers"],
      },
    },
  );
  if (!res) return null;

  const gift = res.answers.gift;
  const worth = res.answers.worth;
  const danger = res.answers.danger;
  if (!gift || gift.type !== "choice") return null;
  const kinds: GiftKind[] = ["gpu", "tofu", "leaf"];
  if (!kinds.includes(gift.choice as GiftKind)) return null;
  const picked = gift.choice as GiftKind;
  const prob = gift.probabilities[picked] ?? gift.confidence;

  const worthP = worth && worth.type === "noul" ? worth.noul : 1;
  const dangerN = danger && danger.type === "score" ? danger.score : 0;
  const kind: GiftKind = worthP < 0.3 ? "leaf" : picked === "leaf" && dangerN >= 1.5 ? "tofu" : picked;
  const practical =
    kind === "gpu"
      ? "Find the root cause in the evidence and fix it today."
      : kind === "tofu"
        ? "Act on it before it grows."
        : "Nothing to fix. The Sprite is fine.";

  return {
    verdict: {
      kind,
      confidence: prob,
      reason: `My System One reflex fired: ${gift.choice} at p=${prob.toFixed(2)}, worth ${worthP.toFixed(2)}, danger ${dangerN}/2.`,
      practical,
    },
    tokens: (res.usage?.input_tokens ?? 0) + (res.usage?.output_tokens ?? 0),
    cost: jevCost(res),
  };
}
