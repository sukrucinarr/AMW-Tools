import type { AnswerData, Citation } from "@/components/docpilot/types";
import type { ApiCitation, QueryResponse } from "@/lib/docpilot-api";

/** A chunk ID in square brackets, as the API writes it: [NVDA-2026-7-0012]. */
const CHUNK_REF = /\[([A-Za-z0-9_-]+)\]/g;

/**
 * Turns a finished API response into the shape the UI renders. Citations are
 * numbered in the order they first appear, and every [chunk_id] in the text is
 * replaced by its number. Any marker without a matching citation is dropped.
 */
export function toAnswerData(response: QueryResponse): AnswerData {
  const numberOf = new Map<string, number>();
  const citations: Citation[] = [];

  for (const cite of response.citations) {
    if (numberOf.has(cite.chunk_id)) continue;
    const index = numberOf.size + 1;
    numberOf.set(cite.chunk_id, index);
    citations.push(toCitation(cite, index));
  }

  const text = response.answer
    .replace(CHUNK_REF, (_match, chunkId: string) => {
      const index = numberOf.get(chunkId);
      return index ? `[${index}]` : "";
    })
    .replace(/[ \t]+/g, " ")
    .trim();

  return {
    text,
    citations,
    grounded: response.grounded,
    latencyMs: response.latency_ms,
    costUsd: response.cost_usd,
    mode:
      response.mode === "irrelevant"
        ? "irrelevant"
        : response.mode === "agent"
          ? "agent"
          : "rag",
    trace: response.trace,
  };
}

function toCitation(cite: ApiCitation, index: number): Citation {
  return {
    index,
    chunkId: cite.chunk_id,
    ticker: cite.ticker,
    fiscalYear: cite.fiscal_year,
    item: cite.item,
    text: cite.text || cite.snippet,
    url: cite.source_url,
  };
}
