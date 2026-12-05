// Herdr's embedded JS runtime has no Web Encoding API. Effect uses TextEncoder at module initialization.
// This shim supplies UTF-8 bytes without Node or DOM dependencies.
// SAFETY: This runs only inside Herdr's JS host, before Effect loads. This build-banner boundary
// intentionally implements only the Web Encoding methods used by the bundled Effect runtime.
const host = globalThis as { TextEncoder?: new () => { encode(text?: string): Uint8Array }; TextDecoder?: new () => { decode(bytes?: ArrayLike<number>): string } };
if (typeof host.TextEncoder === "undefined") {
  host.TextEncoder = class TextEncoder {
    encode(text = "") {
      const bytes: number[] = [];
      for (const char of String(text)) {
        const cp = char.codePointAt(0) ?? 0;
        if (cp < 128) bytes.push(cp);
        else if (cp < 2048) bytes.push(192 | cp >> 6, 128 | cp & 63);
        else if (cp < 65536) bytes.push(224 | cp >> 12, 128 | cp >> 6 & 63, 128 | cp & 63);
        else bytes.push(240 | cp >> 18, 128 | cp >> 12 & 63, 128 | cp >> 6 & 63, 128 | cp & 63);
      }
      return Uint8Array.from(bytes);
    }
  };
}
if (typeof host.TextDecoder === "undefined") {
  host.TextDecoder = class TextDecoder {
    decode(bytes = new Uint8Array()) {
      let escaped = "";
      for (const byte of bytes) escaped += `%${byte.toString(16).padStart(2, "0")}`;
      try { return decodeURIComponent(escaped); } catch { return ""; }
    }
  };
}
