"""Question Answering: video + PSG -> per-question yes/no answers.

Two-step batched QA: one open-ended pass, then one yes/no pass.
"""

import base64
import json
import os
from typing import Any

# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _flatten_questions(psg: dict) -> tuple[list[str], dict[str, dict]]:
    all_qs: list[str] = []
    q_map: dict[str, dict] = {}
    for cat_key, qs in psg["nodes"].items():
        for qid, qtext in qs.items():
            all_qs.append(qid)
            q_map[qid] = {"text": qtext, "category": cat_key}
    return all_qs, q_map


def _parse_initial(text: str, all_qs: list[str]) -> dict[str, str]:
    out = {qid: "" for qid in all_qs}
    cur_qid = None
    cur_lines: list[str] = []
    for line in text.split("\n"):
        found = None
        for qid in all_qs:
            if f"[{qid}]" in line or line.strip().startswith(f"{qid}:"):
                found = qid
                break
        if found:
            if cur_qid:
                out[cur_qid] = "\n".join(cur_lines).strip()
            cur_qid = found
            cur_lines = [line]
        elif cur_qid:
            cur_lines.append(line)
    if cur_qid:
        out[cur_qid] = "\n".join(cur_lines).strip()
    return out


def _parse_yesno(text: str, all_qs: list[str]) -> dict[str, str]:
    out = {qid: "no" for qid in all_qs}
    for line in text.lower().split("\n"):
        line = line.strip()
        for qid in all_qs:
            if f"[{qid.lower()}]" in line or line.startswith(f"{qid.lower()}:"):
                if "yes" in line and "no" not in line:
                    out[qid] = "yes"
                elif line.endswith("yes"):
                    out[qid] = "yes"
                break
    return out


def _build_answers_dict(
    all_qs: list[str], q_map: dict, initial: dict, yesno: dict
) -> tuple[dict, float]:
    answers: dict = {}
    correct = 0
    for qid in all_qs:
        cat = q_map[qid]["category"]
        ans = yesno.get(qid, "no")
        is_correct = ans == "yes"
        if is_correct:
            correct += 1
        answers.setdefault(cat, {})[qid] = {
            "question": q_map[qid]["text"],
            "initial_response": initial.get(qid, ""),
            "final_answer": ans,
            "is_correct": is_correct,
            "score": 1 if is_correct else 0,
        }
    score = correct / len(all_qs) if all_qs else 0.0
    return answers, score


# ------------------------------------------------------------------
# Gemini (native video input)
# ------------------------------------------------------------------

def answer_psg_gemini(
    video_path: str,
    psg: dict,
    model: str = "gemini-2.5-flash",
    fps: int = 24,
    api_key: str | None = None,
) -> dict:
    """Answer a PSG over a video using Gemini's native video input.

    Returns dict with keys 'answers' (per-category nested) and 'score' (float).
    """
    api_key = api_key or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("Set GOOGLE_API_KEY or pass api_key=")
    from google import genai
    from google.genai import types

    all_qs, q_map = _flatten_questions(psg)
    if not all_qs:
        return {"answers": {}, "score": 0.0}

    questions_text = "".join(
        f"{i+1}. [{qid}] {q_map[qid]['text']}\n" for i, qid in enumerate(all_qs)
    )

    with open(video_path, "rb") as f:
        video_bytes = f.read()
    ext = os.path.splitext(video_path)[1].lower()
    mime = {".mp4": "video/mp4", ".mov": "video/quicktime",
            ".webm": "video/webm", ".avi": "video/x-msvideo"}.get(ext, "video/mp4")

    video_part = types.Part(
        inline_data=types.Blob(data=video_bytes, mime_type=mime),
        video_metadata=types.VideoMetadata(fps=fps),
    )
    client = genai.Client(api_key=api_key)

    step1_prompt = (
        "You are a verifier for AI-generated videos. Given a list of questions and a video, "
        "verify whether the video satisfies each question.\n\n"
        f"QUESTIONS:\n{questions_text}\n"
        "Provide your answer for each question in the format:\n"
        "[Question ID]: Your detailed reasoning here\n\nAnswer each question completely."
    )
    r1 = client.models.generate_content(
        model=model,
        contents=types.Content(parts=[video_part, types.Part(text=step1_prompt)]),
        config=types.GenerateContentConfig(temperature=0.0),
    )
    initial_text = "".join(p.text for p in r1.candidates[0].content.parts if hasattr(p, "text") and p.text).strip()
    initial = _parse_initial(initial_text, all_qs)

    followup = (
        f"Based on your previous answers, give a yes/no for each question.\n"
        "Respond ONE per line:\n[Question ID]: yes  or  [Question ID]: no\n"
        f"Provide answers for all {len(all_qs)} questions."
    )
    r2 = client.models.generate_content(
        model=model,
        contents=types.Content(parts=[
            video_part,
            types.Part(text=step1_prompt),
            types.Part(text=f"Assistant response:\n{initial_text}"),
            types.Part(text=followup),
        ]),
        config=types.GenerateContentConfig(temperature=0.0),
    )
    final_text = "".join(p.text for p in r2.candidates[0].content.parts if hasattr(p, "text") and p.text).strip()
    yesno = _parse_yesno(final_text, all_qs)

    answers, score = _build_answers_dict(all_qs, q_map, initial, yesno)
    return {"answers": answers, "score": score}


# ------------------------------------------------------------------
# GPT-5 (frame extraction with OpenCV)
# ------------------------------------------------------------------

def _extract_frames(video_path: str, fps: int = 2, jpeg_quality: int = 70) -> list[str]:
    import cv2  # imported lazily so user only needs it if running GPT path
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open {video_path}")
    video_fps = cap.get(cv2.CAP_PROP_FPS) or 30
    interval = max(1, int(video_fps / fps))
    frames: list[str] = []
    count = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if count % interval == 0:
            ok2, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, jpeg_quality])
            if ok2:
                frames.append(base64.b64encode(buf).decode("utf-8"))
        count += 1
    cap.release()
    return frames


def answer_psg_gpt5(
    video_path: str,
    psg: dict,
    model: str = "gpt-5",
    fps: int = 2,
    api_key: str | None = None,
) -> dict:
    """Answer a PSG over a video using GPT-5 vision (frame-based)."""
    api_key = api_key or os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("Set OPENAI_API_KEY or pass api_key=")
    from openai import OpenAI

    all_qs, q_map = _flatten_questions(psg)
    if not all_qs:
        return {"answers": {}, "score": 0.0}

    frames = _extract_frames(video_path, fps=fps)
    if not frames:
        raise RuntimeError(f"No frames extracted from {video_path}")

    client = OpenAI(api_key=api_key)
    questions_text = "".join(
        f"{i+1}. [{qid}] {q_map[qid]['text']}\n" for i, qid in enumerate(all_qs)
    )
    step1_prompt = (
        "You are a verifier for AI-generated videos. Given a list of questions and a sequence "
        "of video frames, verify whether the video satisfies each question.\n\n"
        f"QUESTIONS:\n{questions_text}\n"
        "Format: [Question ID]: detailed reasoning. Answer each question completely."
    )
    parts: list[Any] = [{"type": "text", "text": step1_prompt}]
    for fb in frames:
        parts.append({"type": "image_url",
                      "image_url": {"url": f"data:image/jpeg;base64,{fb}", "detail": "low"}})
    messages = [{"role": "user", "content": parts}]

    r1 = client.chat.completions.create(model=model, messages=messages, max_completion_tokens=16384)
    initial_text = (r1.choices[0].message.content or "").strip()
    if not initial_text:
        raise RuntimeError("Empty Step 1 response from GPT-5 (reasoning consumed budget)")
    initial = _parse_initial(initial_text, all_qs)

    followup = (
        "Based on your previous answers, give a yes/no for each question. "
        "Respond ONE per line: [Question ID]: yes OR [Question ID]: no. "
        f"Answer all {len(all_qs)} questions."
    )
    followup_msgs = [
        {"role": "user", "content": parts},
        {"role": "assistant", "content": initial_text},
        {"role": "user", "content": followup},
    ]
    r2 = client.chat.completions.create(model=model, messages=followup_msgs, max_completion_tokens=8192)
    final_text = (r2.choices[0].message.content or "").strip()
    yesno = _parse_yesno(final_text, all_qs) if final_text else {q: "no" for q in all_qs}

    answers, score = _build_answers_dict(all_qs, q_map, initial, yesno)
    return {"answers": answers, "score": score}
