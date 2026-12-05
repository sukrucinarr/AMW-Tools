/**
 * El juez System One: Jev, de TypeSafe, a través del conector del gateway.
 *
 * Jev no redacta: decide. Recibe un `state` (la presa y su contexto) y
 * preguntas tipadas —Choice, Score, Noul— y devuelve, por cada una, una
 * respuesta estructurada con probabilidades calibradas. Es el Sistema 1 del
 * gato: reflejo rápido y barato. El Sistema 2 (el LLM de OpenRouter) solo
 * entra después, a ponerle prosa felina al veredicto.
 *
 * Cero dependencias: `fetch` de Node y nada más. El gateway del Sprite
 * autentica por identidad y adjunta la llave — la API key de TypeSafe nunca
 * toca el Sprite. Cualquier fallo (red, HTTP, respuesta con forma rara)
 * devuelve `null` y la heurística manda: el gato nunca se queda sin regalo
 * por un juez caído.
 */

export interface JevChoiceQuestion {
  type: "choice";
  instructions: string;
  /** Opción → descripción. Los nombres viajan al modelo: que se expliquen solos. */
  criteria: Record<string, string>;
}

export interface JevScoreQuestion {
  type: "score";
  instructions: string;
  /** Niveles ordenados de la escala, del menor al mayor. */
  criteria: string[];
}

export interface JevNoulQuestion {
  type: "noul";
  instructions: string;
}

export type JevQuestion = JevChoiceQuestion | JevScoreQuestion | JevNoulQuestion;

export interface JevChoiceAnswer {
  type: "choice";
  choice: string;
  /** 0..1: qué tan-picuda está la distribución (no "qué tan correcta"). */
  confidence: number;
  probabilities: Record<string, number>;
}

export interface JevScoreAnswer {
  type: "score";
  score: number;
  confidence: number;
  legend?: Record<string, string>;
  probabilities?: Record<string, number>;
}

export interface JevNoulAnswer {
  type: "noul";
  noul: number;
}

export type JevAnswer = JevChoiceAnswer | JevScoreAnswer | JevNoulAnswer;

export interface JevResponse {
  /** El ID versionado que respondió (p. ej. "jev-1.14.0"). Se loguea siempre. */
  model: string;
  answers: Record<string, JevAnswer>;
  usage?: { input_tokens?: number; output_tokens?: number };
}

/** Precio de Jev: 42 USD por mil millones de tokens de entrada; salida gratis. */
export const JEV_USD_PER_INPUT_TOKEN = 42e-9;

export function jevCost(res: JevResponse): number {
  return (res.usage?.input_tokens ?? 0) * JEV_USD_PER_INPUT_TOKEN;
}

/** El subconjunto de `fetch` que el juez necesita (para dobles en pruebas). */
export type FetchLike = (
  url: string,
  init: { method: string; headers: Record<string, string>; body: string; signal: AbortSignal },
) => Promise<{ status: number; json: () => Promise<unknown> }>;

/**
 * El juez. Una instancia viva durante todo el proceso; `ask` es lo único
 * que importa: un `state`, las preguntas, y respuestas tipadas o null.
 */
export class Judge {
  private readonly url: string;
  private readonly fetchImpl: FetchLike;

  constructor(
    gatewayBase: string,
    private readonly connectionId: string,
    private readonly model: string,
    private readonly timeoutMs: number,
    private readonly log: (m: string) => void = () => {},
    fetchImpl?: FetchLike,
  ) {
    // Misma forma que el conector de OpenRouter: /<proveedor>/<conexión>/<ruta>.
    this.url = `${gatewayBase}/typesafe/${connectionId}/v1/systemone`;
    this.fetchImpl = fetchImpl ?? (fetch as unknown as FetchLike);
  }

  /** Pregunta al modelo System One. `null` = el reflejo decide solo. */
  async ask(state: unknown, questions: Record<string, JevQuestion>): Promise<JevResponse | null> {
    try {
      const res = await this.fetchImpl(this.url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ model: this.model, state, questions }),
        signal: AbortSignal.timeout(this.timeoutMs),
      });
      if (res.status !== 200) {
        this.log(`the System One judge went quiet (HTTP ${res.status}). The reflex decides.`);
        return null;
      }
      const raw: unknown = await res.json();
      if (!isJevResponse(raw)) {
        this.log("the System One judge spoke nonsense. The reflex decides.");
        return null;
      }
      // La docs lo piden explícito: loguear qué versión dictó sentencia.
      this.log(`the System One judge ruled (${raw.model}, ${raw.usage?.input_tokens ?? 0} tokens in).`);
      return raw;
    } catch (e) {
      this.log(`the System One judge is unreachable (${e instanceof Error ? e.message : "unknown"}). The reflex decides.`);
      return null;
    }
  }
}

function isJevResponse(v: unknown): v is JevResponse {
  if (typeof v !== "object" || v === null) return false;
  const r = v as JevResponse;
  if (typeof r.model !== "string" || r.model === "") return false;
  if (typeof r.answers !== "object" || r.answers === null) return false;
  return Object.values(r.answers).every(isJevAnswer);
}

function isJevAnswer(a: unknown): a is JevAnswer {
  if (typeof a !== "object" || a === null) return false;
  const t = (a as JevAnswer).type;
  if (t === "choice") {
    const c = a as JevChoiceAnswer;
    return typeof c.choice === "string" && typeof c.confidence === "number"
      && typeof c.probabilities === "object" && c.probabilities !== null;
  }
  if (t === "score") return typeof (a as JevScoreAnswer).score === "number";
  if (t === "noul") return typeof (a as JevNoulAnswer).noul === "number";
  return false;
}
