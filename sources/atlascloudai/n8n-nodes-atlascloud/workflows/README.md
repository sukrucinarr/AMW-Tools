# Importable Workflows

Ready-to-import n8n workflows using the Atlas Cloud community nodes. In n8n:
**Workflows → ⋯ → Import from File** (or paste the JSON), then:

1. Open each Atlas Cloud node and select your **Atlas Cloud API** credential
   ([create one](#) from your [API key](https://www.atlascloud.ai/console/api-keys?utm_source=github&utm_campaign=n8n-nodes-atlascloud)).
2. For Task Submit, confirm **Category** + **Model** from the dropdowns (they load live from the API).
3. Click **Test workflow**.

| File | Flow | What it does |
|------|------|--------------|
| [`01-chatbot.json`](01-chatbot.json) | Manual Trigger → AtlasCloud Chat | One LLM call (OpenAI-compatible) — swap in any chat model. |
| [`02-text-to-image.json`](02-text-to-image.json) | Manual Trigger → Task Submit *(Wait)* | Generate an image and get the URL back in one step. |
| [`03-async-video.json`](03-async-video.json) | Manual Trigger → Task Submit *(Submit)* → Task Status *(Wait)* | Submit a video job, then poll until it's done — the pattern for long-running generations. |

> These are templates: the credential id is intentionally blank, and Category/Model are pre-filled with sensible defaults you can change. Model dropdowns load live, so any value resolves against the current catalog.
