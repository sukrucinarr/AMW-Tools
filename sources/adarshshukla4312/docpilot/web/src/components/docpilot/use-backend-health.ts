import { useEffect, useState } from "react";

/** `checkedAt` is set on every poll, so the UI can animate each successful check. */
export type BackendHealth =
  | { state: "checking" }
  | { state: "offline"; checkedAt: number }
  | { state: "degraded"; indexChunks: number; model: string; checkedAt: number }
  | { state: "online"; indexChunks: number; model: string; checkedAt: number };

/**
 * Polls GET /health through the Vite proxy. "degraded" means the API is up but
 * the retrieval index is missing, so /query would return 503.
 */
export function useBackendHealth(intervalMs = 15_000): BackendHealth {
  const [health, setHealth] = useState<BackendHealth>({ state: "checking" });

  useEffect(() => {
    let cancelled = false;
    const controller = new AbortController();

    const check = async () => {
      try {
        const res = await fetch("/health", { signal: controller.signal });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const body = (await res.json()) as {
          status: "ok" | "degraded" | "not_ready";
          index_chunks: number;
          model: string;
        };
        if (cancelled) return;
        const checkedAt = Date.now();
        setHealth(
          body.status === "ok"
            ? { state: "online", indexChunks: body.index_chunks, model: body.model, checkedAt }
            : { state: "degraded", indexChunks: body.index_chunks, model: body.model, checkedAt },
        );
      } catch {
        if (!cancelled) setHealth({ state: "offline", checkedAt: Date.now() });
      }
    };

    void check();
    const timer = window.setInterval(check, intervalMs);
    return () => {
      cancelled = true;
      controller.abort();
      window.clearInterval(timer);
    };
  }, [intervalMs]);

  return health;
}
