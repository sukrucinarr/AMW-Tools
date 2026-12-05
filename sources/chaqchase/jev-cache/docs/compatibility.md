# Launch compatibility

| Request or response                                 | Behavior                                                            |
| --------------------------------------------------- | ------------------------------------------------------------------- |
| Single-choice plain text, non-streaming             | Exact and Jev-verified semantic cache                               |
| Single-choice plain text, streaming                 | Forward incrementally; cache after complete successful stream       |
| Streamed request for a JSON-cached answer           | Replay valid Chat Completions SSE                                   |
| JSON request for a stream-cached answer             | Return a standard Chat Completions object                           |
| Different conversation histories                    | Compare full histories and cached answer within compatible scope    |
| `response_format` JSON formats                      | Exact-only; generation configuration is part of the identity        |
| Tools/functions, tool-history messages              | Forward, bypass caching                                             |
| Images, audio, multimodal content arrays            | Forward, bypass caching                                             |
| Multiple choices or logprobs                        | Forward, bypass caching                                             |
| Unsupported provider parameters/extensions          | Forward, bypass caching                                             |
| Refusal, `length`, `content_filter`, or tool finish | Forward, never admit to cache                                       |
| Interrupted/malformed/oversized stream              | Forward available data; never admit incomplete answers              |
| Provider HTTP error                                 | Preserve status, body, content type, retry-after, and request ID    |
| Upstream transport error before response            | Return 502                                                          |
| Transport error after streaming begins              | Terminate stream; do not restart generation or substitute an answer |

SSE replay emits an assistant-role chunk, content chunks split by Unicode code points, a terminal finish chunk, optional usage, and `[DONE]`. Chunk boundaries/timing need not match the original stream. It preserves answer content, not original transport frames. Cache hits get new IDs and timestamps; usage reports zero new upstream generation tokens. Embedding and verifier usage are separate.

The official Node OpenAI client and the included Node TypeScript SDK are covered by integration tests. Other OpenAI-compatible providers may emit extensions that require additional admission rules. Forwarding an unknown request is supported; caching every provider-specific response shape is not promised.

Native Responses and Anthropic Messages APIs, arbitrary tool execution caching, semantic multimodal reuse, and browser-direct SDK use are outside this release. The core and SDK target Node.js 22.
