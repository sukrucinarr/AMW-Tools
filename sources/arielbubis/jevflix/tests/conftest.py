from __future__ import annotations

import json
from typing import Callable

import httpx
import pytest

from movie_rec.config import PROJECT_ROOT
from movie_rec.data_loader import Movie, load_movies
from movie_rec.jev_client import JevClient
from movie_rec.vector_index import HashingEmbedder, MovieVectorIndex


@pytest.fixture(scope="session")
def catalog() -> list[Movie]:
    movies_csv = PROJECT_ROOT / "dateset" / "tmdb_5000_movies.csv"
    credits_csv = PROJECT_ROOT / "dateset" / "tmdb_5000_credits.csv"
    if not (movies_csv.exists() and credits_csv.exists()):
        pytest.skip("TMDB 5000 CSVs not present in dateset/ (see dateset/README.md)")
    return load_movies(movies_csv, credits_csv)


@pytest.fixture(scope="session")
def small_catalog(catalog) -> list[Movie]:
    return catalog[:300]


@pytest.fixture(scope="session")
def index(small_catalog) -> MovieVectorIndex:
    return MovieVectorIndex(small_catalog, HashingEmbedder()).build()


class FakeJev:
    """Records every request and answers using a pluggable responder."""

    def __init__(self, responder: Callable[[dict], dict]):
        self.responder = responder
        self.requests: list[dict] = []
        self.status_sequence: list[int] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/systemone"
        assert request.headers["authorization"].startswith("Bearer ")
        body = json.loads(request.content)
        self.requests.append(body)
        if self.status_sequence:
            status = self.status_sequence.pop(0)
            if status >= 400:
                return httpx.Response(status, json={"error": f"forced {status}"})
        return httpx.Response(200, json=self.responder(body))


def default_responder(body: dict) -> dict:
    """Answer every question with something schema-valid; choice picks first option at 0.9."""
    answers = {}
    for key, q in body["questions"].items():
        if q["type"] == "choice":
            labels = list(q["criteria"])
            probs = {lbl: 0.0 for lbl in labels}
            probs[labels[0]] = 0.9
            if len(labels) > 1:
                probs[labels[1]] = 0.1
            answers[key] = {"type": "choice", "choice": labels[0], "confidence": 0.9, "probabilities": probs}
        elif q["type"] == "noul":
            answers[key] = {"type": "noul", "noul": 0.2}
        else:
            answers[key] = {"type": "score", "score": 1.0, "confidence": 0.8, "legend": {}, "probabilities": {}}
    return {"model": body["model"], "answers": answers, "usage": {"input_tokens": 10, "output_tokens": 1}}


@pytest.fixture
def make_jev():
    def _make(responder=default_responder) -> tuple[JevClient, FakeJev]:
        fake = FakeJev(responder)
        client = JevClient(api_key="test-key", transport=httpx.MockTransport(fake.handler), max_retries=2)
        return client, fake

    return _make
