// Web search and web fetch: Anthropic's server-side tools. Claude runs them on
// Anthropic's side within the same request, so HopBot only declares them; the
// results come back as server_tool_use / web_*_tool_result blocks in the
// assistant message. A long server-side loop can end with stop_reason
// "pause_turn", which the agent loop resumes by sending the request again.

// Models that take the dynamic-filtering versions (Claude filters results with
// code before they reach the context). Others get the basic versions.
const DYNAMIC_FILTERING = new Set(['claude-opus-5-5', 'claude-sonnet-5-5', 'claude-fable-5-1']);

export const WEB_TOOL_NAMES = new Set(['web_search', 'web_fetch']);

/** The web tool definitions for a model. */
export function webTools(model) {
  const dynamic = !model || DYNAMIC_FILTERING.has(model);
  return [
    { type: dynamic ? 'web_search_20260209' : 'web_search_20250305', name: 'web_search', max_uses: 10 },
    { type: dynamic ? 'web_fetch_20260209' : 'web_fetch_20250910', name: 'web_fetch', max_uses: 10, max_content_tokens: 60_000 },
  ];
}
