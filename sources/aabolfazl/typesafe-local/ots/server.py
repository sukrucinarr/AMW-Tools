"""HTTP server, wire-compatible with the TypeSafe System One API.

Deliberately the same request and response shape as TypeSafe's hosted API, so
code written against one runs against the other by changing a base URL. The
extra `debug` block on each answer is ours and is safe to ignore.

Run:  .venv/bin/python -m ots.server
Then: curl -s localhost:8000/v1/systemone -H 'content-type: application/json' -d @examples/support_ticket.json
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from ots import PROJECT_ROOT
from ots.engine import (
    DEFAULT_MODEL,
    MAX_SCORE_LEVELS,
    Calibration,
    SystemOneEngine,
    question_from_dict,
)

CALIBRATION_PATH = PROJECT_ROOT / "calibration.json"

_state: dict[str, Any] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    calibration = Calibration.load(CALIBRATION_PATH)
    print(f"loading {DEFAULT_MODEL} ...")
    print(f"calibration: {calibration}")
    if calibration == Calibration():
        print("  (identity - raw model. run `python -m ots.calibration` to fit one.)")
    _state["engine"] = SystemOneEngine(DEFAULT_MODEL, calibration=calibration)
    print("ready on http://127.0.0.1:8000")
    yield
    _state.clear()


app = FastAPI(title="typesafe-local", version="0.1.0", lifespan=lifespan)


class SystemOneRequest(BaseModel):
    state: Any = Field(..., description="String, object or array to evaluate.")
    questions: dict[str, dict[str, Any]] = Field(..., description="Typed questions, keyed by an id you choose.")
    model: str | None = Field(None, description="Ignored; this server serves one model.")


@app.get("/health")
def health() -> dict[str, Any]:
    return {"ok": "engine" in _state, "model": DEFAULT_MODEL}


@app.get("/v1/models")
def models() -> dict[str, Any]:
    return {
        "models": [{
            "name": DEFAULT_MODEL,
            "description": "typesafe-local engine",
            "limits": {
                "max_choice_options": _state["engine"].max_choice_options if "engine" in _state else None,
                "max_score_levels": MAX_SCORE_LEVELS,
            },
        }]
    }


@app.post("/v1/systemone")
def system_one(request: SystemOneRequest) -> dict[str, Any]:
    engine: SystemOneEngine | None = _state.get("engine")
    if engine is None:
        raise HTTPException(status_code=503, detail="engine still loading")

    if not request.questions:
        raise HTTPException(status_code=422, detail="at least one question is required")

    try:
        questions = {qid: question_from_dict(q) for qid, q in request.questions.items()}
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        # Everything reachable from a malformed body is the client's fault.
        # Without TypeError/AttributeError here, `"criteria": 3` and a noul
        # whose criteria is a list both escaped as 500s.
        raise HTTPException(status_code=422, detail=str(exc)) from None

    try:
        return engine.evaluate(request.state, questions)
    except ValueError as exc:
        # Past parsing, only ValueError is a request-shape problem (budgets,
        # option counts, level counts). Anything else is ours, and should
        # surface as a 5xx rather than be laundered as a client error.
        raise HTTPException(status_code=422, detail=str(exc)) from None


def main() -> None:
    """Entry point for `ots-server` and `python -m ots.server`."""
    import uvicorn

    uvicorn.run(
        app,
        host=os.environ.get("OTS_HOST", "127.0.0.1"),
        port=int(os.environ.get("OTS_PORT", 8000)),
        log_level="info",
    )


if __name__ == "__main__":
    main()
