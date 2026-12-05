# n8n-nodes-seedance3 — Seedance 3.0 API Node for n8n

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Powered by MuAPI](https://img.shields.io/badge/Powered%20by-MuAPI-6366f1?style=flat-square)](https://muapi.ai)

n8n community node for the **Seedance 3.0 API (Seedance 3 API)** via [MuAPI](https://muapi.ai/seedance-3). Automate Seedance 3.0 text-to-video, image-to-video and reference-to-video inside n8n workflows. Create a key at [muapi.ai/access-keys](https://muapi.ai/access-keys).

## Operations

| Category | Endpoint | Inputs |
| --- | --- | --- |
| Text to Video | `seedance-3-text-to-video` | prompt |
| Image to Video | `seedance-3-image-to-video` | prompt, image URL |
| Reference to Video | `seedance-3-reference-to-video` | prompt, image/video/audio reference URLs |

All operations take resolution (`1080p`, `720p`, `480p`), aspect ratio and duration, then submit and poll until the result is ready. The node outputs the completed MuAPI prediction (including the video URL). Max wait and poll interval are configurable under **Options**.

## Installation

In n8n: **Settings → Community Nodes → Install** and enter `n8n-nodes-seedance3`. Or build from source:

```bash
git clone https://github.com/Anil-matcha/n8n-nodes-seedance3.git
cd n8n-nodes-seedance3
npm install && npm run build
```

Add a **Seedance 3.0 API** credential with your MuAPI key (sent as `x-api-key`).

## Related projects

- [Seedance-3-API](https://github.com/Anil-matcha/Seedance-3-API) — Python SDK and guide
- [seedance-3-mcp](https://github.com/Anil-matcha/seedance-3-mcp) — MCP server
- [seedance3-comfyui](https://github.com/Anil-matcha/seedance3-comfyui) — ComfyUI nodes
- [n8n-nodes-muapi](https://github.com/SamurAIGPT/n8n-nodes-muapi) — 60+ MuAPI models in n8n
- [n8n-nodes-seedance2](https://github.com/Anil-matcha/n8n-nodes-seedance2) — Seedance 2.0 node

> ⚠️ Output must comply with MuAPI's and the underlying provider's terms and applicable law.

<sub>Keywords: Seedance 3.0 n8n, Seedance 3 n8n, Seedance 3.0 API, Seedance 3 API, Seedance 3.0 automation, n8n AI video.</sub>

## License

MIT
