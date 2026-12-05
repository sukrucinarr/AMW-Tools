# MiniMax Music 3.0 ComfyUI

ComfyUI custom nodes for [MiniMax Music 3.0](https://github.com/SamurAIGPT/minimax-music-3-api), delivered through [MuAPI](https://muapi.ai).

The pack follows the same focused workflow pattern as `suno-comfyui` and `minimax-h3-comfyui`: add one API Key node, connect it to the generation node, then connect `audio_url` to Save Audio and the resulting `AUDIO` output to ComfyUI's native Preview Audio node.

## Included nodes

| Node | What it does |
| --- | --- |
| MiniMax Music 3.0 API Key | Stores one MuAPI API key for the workflow. |
| MiniMax Music 3.0 Generate | Generates a fully mixed song (or its instrumental twin) from a style prompt and lyrics. |
| MiniMax Music 3.0 Save Audio | Downloads a generated URL to `ComfyUI/output` and returns a decoded `AUDIO` tensor. |

## Installation

Copy this directory into `ComfyUI/custom_nodes/minimax-music-3-comfyui`, then install the Python dependencies in the same environment ComfyUI uses:

```bash
pip install -r ComfyUI/custom_nodes/minimax-music-3-comfyui/requirements.txt
```

Restart ComfyUI. The example workflows can be loaded with **File → Load**.

Included examples are:

- `MiniMaxMusic3_TextToMusic_Example.json` — vocal song generation
- `MiniMaxMusic3_Instrumental_Example.json` — instrumental-only generation

## API key

Use the **🔑 MiniMax Music 3.0 API Key** node and connect its output to the generation node. Alternatively, leave the node field empty and configure one of these:

```bash
export MUAPI_API_KEY="your_muapi_key"
```

or configure the MuAPI CLI:

```bash
muapi auth configure --api-key YOUR_KEY
```

The nodes also read `~/.muapi/config.json` when it contains an `api_key` field. Keys are only used server-side for the request and are not written to generated workflow files unless you explicitly save them in a node field.

## Quick workflow

1. Add **🔑 MiniMax Music 3.0 API Key**.
2. Add **🎵 MiniMax Music 3.0 Generate**.
3. Write a style `prompt` (genre, mood, tempo, instrumentation) and formatted `lyrics`.
4. Choose `is_instrumental`, `bitrate`, and `sample_rate`.
5. Connect `audio_url` to **🎵 MiniMax Music 3.0 Save Audio**.
6. Connect the saver's `audio` output to ComfyUI's native **Preview Audio** node.

### Writing `lyrics`

The `lyrics` field (10–3000 characters) uses lightweight structural formatting:

- a single newline starts a new line within a section;
- a double newline inserts a pause / section break;
- `##` marks a point where instrumental accompaniment should be layered in (e.g. right before a chorus).

```text
[Verse]
Walking through the city lights

##
[Chorus]
We are shining, we are free
```

For a fully instrumental result, keep this structure in place (even a placeholder section) and set `is_instrumental` to `True` rather than emptying the field — the model still uses it to shape phrasing and timing.

## API contract

The nodes call the current MuAPI endpoint documented by the [MiniMax Music 3.0 SDK](https://github.com/SamurAIGPT/minimax-music-3-api):

| Workflow | Endpoint |
| --- | --- |
| Text to Music | `POST /api/v1/minimax-music-3.0` |
| Poll task | `GET /api/v1/predictions/{request_id}/result` |

Request fields: `prompt` (string, required), `lyrics` (string, 10–3000 chars, required), `is_instrumental` (boolean, default `false`), `bitrate` (`60000` / `32000` / `64000` / `128000` / `256000`, default `256000`), `sample_rate` (`16000` / `24000` / `32000` / `44100`, default `44100`).

All requests use the `x-api-key` header. Generation is asynchronous: the node submits a task, polls until it completes, and returns the final audio URL plus the request ID.

## Requirements

Python 3.8+, `requests`, `torch`, `torchaudio`. ComfyUI supplies the installed PyTorch runtime used for the `AUDIO` tensor type.

## Related Projects

- [minimax-music-3-api](https://github.com/SamurAIGPT/minimax-music-3-api) — Python SDK for the same MuAPI endpoint.
- [suno-api](https://github.com/Anil-matcha/suno-api) — Python SDK for Suno music, audio, and voice workflows.
- [awesome-minimax-music-3-prompts](https://github.com/Anil-matcha/awesome-minimax-music-3-prompts) — curated prompt library and lyrics-formatting guide.
- [suno-comfyui](https://github.com/Anil-matcha/suno-comfyui) — related music-generation ComfyUI nodes.
- [minimax-h3-comfyui](https://github.com/Anil-matcha/minimax-h3-comfyui) — MiniMax's H3 video model ComfyUI nodes.
- [muapi-comfyui](https://github.com/SamurAIGPT/muapi-comfyui) — ComfyUI custom nodes for 100+ MuAPI models.
- [MiniMax Music 3.0 on MuAPI](https://muapi.ai/minimax-music-3.0) — model capabilities and API overview.

## License

MIT
