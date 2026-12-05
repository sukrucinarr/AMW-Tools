import io
import itertools
import json
import os
import unittest
from unittest.mock import patch

import numpy as np

from causalgrade import judge_edges, score_candidates
from causalgrade import _cdfm, _jev


class ScoringTests(unittest.TestCase):
    def test_scores_preserve_orientation_and_ties(self):
        q = [[float("nan"), 0.8], [0.2, float("nan")]]
        forward = [[0, 1], [0, 0]]
        reverse = [[0, 0], [1, 0]]
        empty = [[0, 0], [0, 0]]
        scores = score_candidates([reverse, forward, empty, forward], q)
        np.testing.assert_allclose(scores, [0.4, 1.6, 1.0, 1.6])

    def test_rejects_invalid_candidates(self):
        q = [[0, 0.7], [0.3, 0]]
        for invalid in ([], [[[0, 1], [1, 0]]], [[[1, 0], [0, 0]]], [[[0, 0.2], [0, 0]]]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                score_candidates(invalid, q)

    def test_rejects_invalid_edge_probabilities(self):
        candidate = [[[0, 1], [0, 0]]]
        for invalid in ([[0, 1.1], [0.3, 0]], [[0, float("nan")], [0.3, 0]], [[0, 0.7]]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                score_candidates(candidate, invalid)


class EvidenceTests(unittest.TestCase):
    def test_judge_batches_and_reassembles_directed_answers(self):
        from causalgrade import _statistics

        size = 8
        observations = np.random.default_rng(5).normal(size=(40, size))
        p = np.arange(size**2, dtype=float).reshape(size, size) / size**2
        np.fill_diagonal(p, 0)
        q = p.T.copy()
        observed_questions = []

        def fake_kci(x, jobs):
            np.testing.assert_array_equal(x, observations)
            return [{"p": 0.4, "normalized_strength": 0.1} for _ in jobs]

        def respond(request, timeout):
            self.assertEqual(request.full_url, _jev.ENDPOINT)
            payload = json.loads(request.data)
            self.assertEqual(payload["model"], _jev.MODEL)
            state = payload["state"]
            np.testing.assert_array_equal(state["cdfm_probability_matrix_source_by_target"], p)
            self.assertEqual(state["matrix_variables"], [f"X{i + 1}" for i in range(size)])
            report = state["statistical_report"]
            self.assertEqual(len(report["directions"]), len(payload["questions"]))
            self.assertEqual(len(report["pairs"]) * 2, len(payload["questions"]))
            observed_questions.extend(payload["questions"])
            answers = {
                f"X{i+1}_to_X{j+1}": {"type": "noul", "noul": q[i, j]}
                for i, j in itertools.permutations(range(size), 2)
                if f"X{i+1}_to_X{j+1}" in payload["questions"]
            }
            return io.BytesIO(json.dumps({"model": _jev.MODEL, "answers": answers}).encode())

        with (
            patch.dict(os.environ, {"TYPESAFE_API_KEY": "unit-test-placeholder"}),
            patch.object(_statistics, "local_kci", side_effect=fake_kci),
            patch.object(_cdfm, "predict_probabilities", return_value=p) as predict,
            patch.object(_jev, "MAX_STATE_BYTES", 12_000),
            patch.object(_jev, "urlopen", side_effect=respond) as transport,
        ):
            actual = judge_edges(observations, checkpoint="local-checkpoint")

        predict.assert_called_once()
        self.assertGreater(transport.call_count, 1)
        self.assertEqual(len(set(observed_questions)), size * (size - 1))
        self.assertEqual(len(observed_questions), len(set(observed_questions)))
        np.testing.assert_array_equal(actual, q)

    def test_missing_judgment_is_rejected(self):
        response = {"model": _jev.MODEL, "answers": {}}
        payload = {"questions": {"X1_to_X2": {"type": "noul"}}}
        with self.assertRaisesRegex(ValueError, "Missing or extra"):
            _jev.parse_batch(response, payload)

    def test_invalid_observations_fail_before_processing(self):
        for invalid in (np.ones((4, 3)), np.ones((5, 2)), np.ones((5, 3))):
            with self.subTest(shape=invalid.shape), self.assertRaises(ValueError):
                judge_edges(invalid, checkpoint="local-checkpoint")
