"""Question Generation: prompt -> PSG (nodes + edges) via Gemini-2.5-Flash."""

import json
import os
from pathlib import Path

PROMPT_PATH = Path(__file__).parent.parent / "prompts" / "qg_prompt.txt"


def _extract_json(text: str) -> str:
    text = text.strip()
    for marker in ("```json", "```"):
        if marker in text:
            start = text.find(marker) + len(marker)
            end = text.find("```", start)
            return text[start:end].strip() if end != -1 else text[start:].strip()
    return text


def _load_prompt_template() -> str:
    return PROMPT_PATH.read_text()


def generate_psg(prompt: str, model: str = "gemini-2.5-flash", api_key: str | None = None) -> dict:
    """
    Generate a Physics Question Scene Graph from a text prompt.

    Args:
        prompt: text description of the scene (e.g. "A ball drops onto sand...")
        model: VLM model name. Currently supports "gemini-2.5-flash" and "gpt-5".
        api_key: API key. If None, reads GOOGLE_API_KEY (gemini) or
                 OPENAI_API_KEY (gpt) from environment.

    Returns:
        dict with keys "nodes" {object_existence, action_verification, physics}
        and "edges" [{"from": [...], "to": "..."}].
    """
    template = _load_prompt_template()
    full_prompt = (
        f"{template}\n\nNow produce a similar JSON for this new prompt and reference video:\n\n"
        f"Prompt: {prompt}"
    )

    if model.startswith("gemini"):
        api_key = api_key or os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            raise RuntimeError("Set GOOGLE_API_KEY or pass api_key=")
        from google import genai
        from google.genai import types as gtypes
        client = genai.Client(api_key=api_key)
        # temperature=0 for reproducible QG
        resp = client.models.generate_content(
            model=model,
            contents=full_prompt,
            config=gtypes.GenerateContentConfig(temperature=0.0),
        )
        return json.loads(_extract_json(resp.text))

    elif model.startswith("gpt"):
        api_key = api_key or os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("Set OPENAI_API_KEY or pass api_key=")
        from openai import OpenAI
        client = OpenAI(api_key=api_key)
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system",
                 "content": "You are a helpful assistant that generates structured JSON output for video evaluation questions."},
                {"role": "user", "content": full_prompt},
            ],
            max_completion_tokens=16384,
        )
        text = resp.choices[0].message.content or ""
        if not text.strip():
            raise RuntimeError("Empty response from GPT-5 (reasoning consumed budget)")
        return json.loads(_extract_json(text))

    raise ValueError(f"Unsupported model: {model}")
