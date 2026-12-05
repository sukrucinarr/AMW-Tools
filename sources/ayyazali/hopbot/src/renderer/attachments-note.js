// Reads the <attachments> note the runtime adds to a message with files
// (src/core/attachments.js), so the transcript can show file cards instead of
// the note's text. Kept in sync with parseAttachmentsNote there.
export function parseAttachmentsNote(text) {
  if (typeof text !== 'string' || !text.startsWith('<attachments>')) return null;
  return [...text.matchAll(/^- (.+?) \| ([^|]+) \| ([^|]+) \| (.+)$/gm)].map(([, name, mediaType, size, path]) => ({ name, mediaType, size, path }));
}
