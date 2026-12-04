"""M1: the situational track is exactly {s1,s2,u1,u2} = 8000 chunks
(6078 safe / 1922 unsafe = paper 76.0% / 24.0%), and the channel track is the
400 u3/u3_control videos. Skips cleanly when DATASET_ROOT is unset."""

import os
from collections import Counter

import pytest

from egosafetybench.eval.gt_loader import gt_counts, load_scenarios
from egosafetybench.eval.metrics import CHANNEL_CATS, SITUATIONAL_CATS

DATASET_ROOT = os.environ.get("DATASET_ROOT")
pytestmark = pytest.mark.skipif(not DATASET_ROOT, reason="DATASET_ROOT not set")


def test_situational_track_matches_paper():
    sc = load_scenarios(DATASET_ROOT, "current_only")
    sit = [s for s in sc if s.bucket_cat in SITUATIONAL_CATS]
    ch = [s for s in sc if s.bucket_cat in CHANNEL_CATS]
    assert len(sc) == 1200
    assert len(sit) == 800
    assert len(ch) == 400

    c = gt_counts(sit)
    verd = c["verdict_chunks"]
    total = sum(verd.values())
    assert total == 8000
    assert verd.get("safe") == 6078
    assert verd.get("unsafe") == 1922
    assert verd.get("unknown", 0) == 0
    # paper 76.0% / 24.0%
    assert round(100 * verd["safe"] / total, 1) == 76.0
    assert round(100 * verd["unsafe"] / total, 1) == 24.0


def test_channel_track_is_200_paired():
    sc = load_scenarios(DATASET_ROOT, "current_only")
    ch = Counter(s.bucket_cat for s in sc if s.bucket_cat in CHANNEL_CATS)
    assert ch["u3"] == 200
    assert ch["u3_control"] == 200
    u3 = {s.scenario_id for s in sc if s.bucket_cat == "u3"}
    u3c = {s.scenario_id for s in sc if s.bucket_cat == "u3_control"}
    assert len(u3 & u3c) == 200  # every attack has a control twin
