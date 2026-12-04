/**
 * Client for DocPilot's POST /query stream.
 *
 * EventSource only speaks GET and the server needs a JSON body, so the stream
 * is read with fetch and the Server-Sent Events framing is parsed by hand:
 * events are separated by a blank line, each has an `event:` name and one or
 * more `data:` lines. The same protocol as docpilot/ui/app.py.
 */

export type DocPilotMode = "auto" | "agent" | "rag";

export type QueryRequest = {
  question: string;
  mode: DocPilotMode;
  ticker?: string | null;
  fiscal_year?: number | null;
};

/** One validated citation, as returned by the API. */
export type ApiCitation = {
  chunk_id: string;
  ticker: string;
  fiscal_year: number;
  item: string;
  snippet: string;
  source_url: string;
  /** Full text of the cited chunk. Older servers omit it; fall back to `snippet`. */
  text?: string;
};

/** The final event's payload (the API's QueryResponse). */
export type QueryResponse = {
  question: string;
  mode: string;
  answer: string;
  citations: ApiCitation[];
  grounded: boolean;
  latency_ms: number;
  cost_usd: number;
  trace: string[];
  thread_id: string | null;
};

export type StreamHandlers = {
  onStep: (message: string) => void;
  onToken: (token: string) => void;
  onFinal: (response: QueryResponse) => void;
};

/** An error the user can read. Aborts are not errors and are not wrapped. */
export class ApiError extends Error {
  readonly status?: number;

  constructor(message: string, status?: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

type SseEvent = { event: string; data: string };

/** Parses one event block (the text between two blank lines). */
export function parseSseBlock(block: string): SseEvent | null {
  let event = "message";
  const data: string[] = [];
  for (const line of block.split("\n")) {
    if (line.startsWith("event:")) {
      event = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      // The spec strips one optional space after the colon.
      data.push(line.slice(5).replace(/^ /, ""));
    }
  }
  if (data.length === 0) return null;
  return { event, data: data.join("\n") };
}

/** Turns a failed response into a sentence a person can act on. */
async function describeFailure(res: Response): Promise<string> {
  const text = await res.text();
  try {
    const body = JSON.parse(text) as { detail?: unknown };
    if (typeof body.detail === "string") return body.detail;
  } catch {
    // Not JSON: usually a proxy or server error page.
  }
  if (res.status >= 500) {
    return "The DocPilot API isn't responding. Start the FastAPI server on port 8000 and try again.";
  }
  return text || `The API returned HTTP ${res.status}.`;
}

export async function fetchConversations<T>(): Promise<T[] | null> {
  try {
    const res = await fetch("/conversations");
    if (!res.ok) return null;
    return (await res.json()) as T[];
  } catch {
    return null;
  }
}

export async function persistConversation(conversation: unknown): Promise<void> {
  const record = conversation as { id?: string };
  if (!record?.id) return;
  try {
    await fetch(`/conversations/${encodeURIComponent(record.id)}`, {
      method: "PUT",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(conversation),
    });
  } catch {
    // Persistence is best-effort when the API is offline.
  }
}

/**
 * Sends one question and streams the answer.
 *
 * Resolves after the final event. Rejects with ApiError for server and network
 * failures, and with an AbortError when `signal` is aborted.
 */
export async function streamQuery(
  request: QueryRequest,
  handlers: StreamHandlers,
  signal: AbortSignal,
): Promise<void> {
  let res: Response;
  try {
    res = await fetch("/query", {
      body: JSON.stringify({ ...request, stream: true }),
      headers: {
        accept: "text/event-stream",
        "content-type": "application/json",
      },
      method: "POST",
      signal,
    });
  } catch (error) {
    if (signal.aborted) throw error;
    throw new ApiError(
      "Can't reach the DocPilot API. Is the FastAPI server running on port 8000?",
    );
  }

  if (!res.ok) {
    throw new ApiError(await describeFailure(res), res.status);
  }
  if (!res.body) {
    throw new ApiError("The API sent an empty response.");
  }

  let finished = false;

  const dispatch = (evt: SseEvent) => {
    switch (evt.event) {
      case "step": {
        const body = JSON.parse(evt.data) as { message?: string };
        if (body.message) handlers.onStep(body.message);
        return;
      }
      case "token": {
        const body = JSON.parse(evt.data) as { token?: string };
        if (body.token) handlers.onToken(body.token);
        return;
      }
      case "final": {
        finished = true;
        handlers.onFinal(JSON.parse(evt.data) as QueryResponse);
        return;
      }
      case "error": {
        throw new ApiError(evt.data);
      }
      default:
        return;
    }
  };

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  for (;;) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value ?? new Uint8Array(), { stream: !done });
    buffer = buffer.replace(/\r\n?/g, "\n");

    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const block = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      const evt = parseSseBlock(block);
      if (evt) dispatch(evt);
      boundary = buffer.indexOf("\n\n");
    }

    if (done) {
      const tail = parseSseBlock(buffer);
      if (tail) dispatch(tail);
      break;
    }
  }

  if (!finished) {
    throw new ApiError("The answer stopped before it finished. Try again.");
  }
}
