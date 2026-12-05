import type { CacheEntry, ChatRequest } from '@chaqchase/jev-cache-core';
import { compactJevState } from './compact.js';

/** Only factor long repeated spans: short reference indirections cost tokens and can hurt recall.
 * Factor repeated answer text into references, preserving every character and message field. */
export function shareAnswerText(input: { request: ChatRequest; candidates: CacheEntry[] }) {
  const state = compactJevState(input);
  const contents = [
    ...state.shared_prefix.map((m) => m.content),
    ...state.incoming_request.messages.map((m) => m.content),
    ...state.candidates.flatMap((c) => [
      ...c.request.messages.map((m) => m.content),
      c.response.content,
    ]),
  ];
  const texts = [...new Set(state.candidates.map((c) => c.response.content))]
    .filter((text): text is string => typeof text === 'string' && text.length >= 1024)
    .filter(
      (text) =>
        contents.reduce<number>(
          (n, content) => n + (typeof content === 'string' ? content.split(text).length - 1 : 0),
          0,
        ) > 1,
    )
    .sort((a, b) => b.length - a.length || a.localeCompare(b));
  const shared_text = Object.fromEntries(texts.map((text, index) => [`text_${index}`, text]));
  const encode = (value: unknown): unknown => {
    if (typeof value !== 'string' || !texts.length) return value;
    const parts: (string | { text_ref: string })[] = [];
    let offset = 0;
    while (offset < value.length) {
      let start = -1,
        selected = -1;
      for (let i = 0; i < texts.length; i++) {
        const position = value.indexOf(texts[i], offset);
        if (position >= 0 && (start < 0 || position < start)) {
          start = position;
          selected = i;
        }
      }
      if (start < 0) {
        parts.push(value.slice(offset));
        break;
      }
      if (start > offset) parts.push(value.slice(offset, start));
      parts.push({ text_ref: `text_${selected}` });
      offset = start + texts[selected].length;
    }

    return parts.some((p) => typeof p !== 'string') ? { concat: parts } : value;
  };
  const message = <T extends { content: unknown }>(m: T) => ({ ...m, content: encode(m.content) });
  const result = {
    shared_text,
    shared_prefix: state.shared_prefix.map(message),
    incoming_request: {
      ...state.incoming_request,
      messages: state.incoming_request.messages.map(message),
    },
    candidates: state.candidates.map((c) => ({
      request: { ...c.request, messages: c.request.messages.map(message) },
      response: message(c.response),
    })),
  };

  return JSON.stringify(result).length < JSON.stringify(state).length ? result : state;
}
