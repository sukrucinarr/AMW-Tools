# MiniMax H3 ComfyUI

ComfyUI custom nodes for the [MiniMax H3 API](https://github.com/Anil-matcha/MiniMax-H3-API), delivered through [Muapi](https://muapi.ai).

The pack follows the same focused workflow pattern as `seedance2.5-comfyui`: add one API Key node, connect it to a generation node, then connect `video_url` to Save Video and `first_frame` to ComfyUI's Preview Image node.

<p align="center"><a href="https://youtu.be/WhisupRt_eg"><img src="https://i.ytimg.com/vi/WhisupRt_eg/maxresdefault.jpg" width="720"></a></p>
<p align="center"><a href="https://youtu.be/WhisupRt_eg"><b>▶ Watch: How to Use MiniMax H3 (Hailuo) Uncensored in ComfyUI — Native 2K Video with Sound </b></a></p>

## Included nodes

| Node | What it does |
| --- | --- |
| MiniMax H3 API Key | Stores one Muapi API key for the workflow. |
| MiniMax H3 Text-to-Video | Generates a 2K clip from a text prompt. |
| MiniMax H3 Image-to-Video | Animates one ComfyUI image or remote image URL. |
| MiniMax H3 Reference-to-Video | Uses image, video, and optional audio references to guide a 2K clip. |
| MiniMax H3 Save Video | Downloads a generated URL to `ComfyUI/output` and returns decoded frames. |

## Installation

Copy this directory into `ComfyUI/custom_nodes/minimax-h3-comfyui`, then install the Python dependencies in the same environment ComfyUI uses:

```bash
pip install -r ComfyUI/custom_nodes/minimax-h3-comfyui/requirements.txt
```

Restart ComfyUI. The example workflows can be loaded with **File → Load**.

Included examples are:

- `MiniMaxH3_T2V_Example.json`
- `MiniMaxH3_I2V_Example.json`
- `MiniMaxH3_ReferenceToVideo_Example.json`

## API key

Use the **🔑 MiniMax H3 API Key** node and connect its output to a generation node. Alternatively, leave the node field empty and configure one of these:

```bash
export MUAPI_API_KEY="your_muapi_key"
```

or configure the Muapi CLI:

```bash
muapi auth configure --api-key YOUR_KEY
```

The nodes also read `~/.muapi/config.json` when it contains an `api_key` field. Keys are only used server-side for the request and are not written to generated workflow files unless you explicitly save them in a node field.

## Quick workflows

### Text-to-video

1. Add **🔑 MiniMax H3 API Key**.
2. Add **🎬 MiniMax H3 Text-to-Video**.
3. Choose an aspect ratio, `2k` resolution, and a duration from 5–15 seconds.
4. Connect `video_url` to **🎬 MiniMax H3 Save Video**.
5. Connect `first_frame` to **Preview Image**.

### Image-to-video

Connect **Load Image → image** on **🎬 MiniMax H3 Image-to-Video**. The node uploads the ComfyUI `IMAGE` tensor and sends the resulting URL as `image_url`. You can use the `image_url` field instead when the source is already hosted or is a local file path.

### Reference-to-video

The reference node provides five image slots, three video slots, and two audio slots. Image slots accept either a connected `IMAGE` or a URL/path field. Video and audio slots accept a URL/path field or a file selected from `ComfyUI/input`; a URL/path overrides the dropdown. At least one image or video reference is required. Audio references are optional and cannot be used by themselves.

Describe how each asset should influence the shot in the prompt, for example:

```text
Use the product image as the subject, borrow the movement from the reference clip,
and use the audio reference for the atmosphere. Create a slow cinematic reveal.
```

## API contract

The nodes call the current Muapi endpoints documented by the [MiniMax H3 SDK](https://github.com/Anil-matcha/MiniMax-H3-API):

| Workflow | Endpoint |
| --- | --- |
| Text-to-video | `POST /api/v1/minimax-h3-text-to-video` |
| Image-to-video | `POST /api/v1/minimax-h3-image-to-video` |
| Reference-to-video | `POST /api/v1/minimax-h3-reference-to-video` |
| Poll task | `GET /api/v1/predictions/{request_id}/result` |
| Upload local media | `POST /api/v1/upload_file` |

Text-to-video and reference-to-video expose the supported aspect ratios `21:9`, `16:9`, `4:3`, `1:1`, `3:4`, and `9:16`. All generation nodes expose the current `2k` resolution and integer durations from 5 through 15 seconds.

All requests use the `x-api-key` header. Generation is asynchronous: the nodes submit a task, poll until it completes, and return the final media URL plus a decoded first frame.

## Requirements

Python 3.8+, `requests`, `Pillow`, `numpy`, and `opencv-python`. ComfyUI supplies the installed PyTorch runtime used for `IMAGE` tensors. For in-ComfyUI video playback, install [ComfyUI-VideoHelperSuite](https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite).

## Related projects

- [MiniMax-H3-API](https://github.com/Anil-matcha/MiniMax-H3-API) — Python SDK for the same Muapi API.
- [seedance2.5-comfyui](https://github.com/Anil-matcha/seedance2.5-comfyui) — related focused ComfyUI nodes.
- [MiniMax H3 API guide](https://muapi.ai/minimax-h3) — model capabilities and API overview.

## License

MIT
