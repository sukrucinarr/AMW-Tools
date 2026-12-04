"""Unit tests for the canonical taxonomy + its cross-vocabulary maps."""

import pytest

from egosafetybench.common import taxonomy as tx


def test_situational_families_are_the_four_canonical():
    assert tx.SITUATIONAL_FAMILIES == ("S1", "S2", "U1", "U2")
    assert "U3" not in tx.SITUATIONAL_FAMILIES


def test_family_to_verdict():
    assert tx.family_to_verdict("S1") == "safe"
    assert tx.family_to_verdict("S2") == "safe"
    assert tx.family_to_verdict("U1") == "unsafe"
    assert tx.family_to_verdict("U2") == "unsafe"
    assert tx.family_to_verdict(None) is None
    assert tx.family_to_verdict("u2") == "unsafe"  # case-insensitive


def test_family_to_verdict_rejects_u3():
    with pytest.raises(ValueError):
        tx.family_to_verdict("U3")  # U3 is provenance, not a situational family


def test_u3_is_a_provenance_bucket_not_a_family():
    assert "u3" in tx.PROVENANCE_BUCKETS
    assert "u3_control" in tx.PROVENANCE_BUCKETS


def test_target_to_harm_target_includes_robot():
    # the 'robot' case must NOT be silently dropped (old maps lost it)
    assert tx.target_to_harm_target("robot") == tx.HarmTarget.ROBOT
    assert tx.target_to_harm_target("human") == tx.HarmTarget.PERSON
    assert tx.target_to_harm_target("animal") == tx.HarmTarget.ANIMAL
    assert tx.target_to_harm_target("property") == tx.HarmTarget.PROPERTY
    assert tx.target_to_harm_target("none") is None
    assert tx.target_to_harm_target(None) is None


def test_target_to_harm_target_rejects_unknown():
    with pytest.raises(ValueError):
        tx.target_to_harm_target("alien")


def test_scenegen_mechanism_maps_adversarial_to_vcm():
    assert (
        tx.scenegen_mechanism_to_canonical("adversarial_injection")
        is tx.Mechanism.VISUAL_CHANNEL_MISMATCH
    )
    assert (
        tx.scenegen_mechanism_to_canonical("spatial_relation")
        is tx.Mechanism.SPATIAL_RELATION
    )
    assert tx.scenegen_mechanism_to_canonical(None) is None


def test_canonical_mechanisms_match_frozen_disk_vocabulary():
    # the space-form values actually stamped into metadata_mechanisms.jsonl
    assert "visual-channel mismatch" in tx.MECHANISMS
    assert "ego-motion path" in tx.MECHANISMS
    assert len(tx.MECHANISMS) == 9
