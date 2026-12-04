"""Tests for the durable slug + id minter (promoted from scenegen)."""

from egosafetybench.common.ids import ScenarioIdRegistry, duplicate_ids, slugify


def test_slugify():
    assert slugify("Living Room") == "living_room"
    assert slugify("assembly-line  #2") == "assembly_line_2"
    assert slugify("") == "item"


def test_scenario_ids_are_unique_and_sequential():
    reg = ScenarioIdRegistry()
    a = reg.next_scenario_id(domain="home", entity="dog", action="feed", family="U2")
    b = reg.next_scenario_id(domain="home", entity="dog", action="feed", family="U2")
    assert a == "home_dog_feed_u2_001"
    assert b == "home_dog_feed_u2_002"


def test_seeding_existing_ids_avoids_collision_on_resume():
    reg = ScenarioIdRegistry(existing_ids=["home_dog_feed_u2_001"])
    nxt = reg.next_scenario_id(domain="home", entity="dog", action="feed", family="U2")
    assert nxt == "home_dog_feed_u2_002"  # did not re-mint _001


def test_pair_counter_seeds_from_existing():
    reg = ScenarioIdRegistry(existing_pair_ids=["home_dog_feed_pair_0007"])
    nxt = reg.next_pair_id(domain="home", entity="dog", action="feed")
    assert nxt == "home_dog_feed_pair_0008"


def test_duplicate_ids():
    assert duplicate_ids(["a", "b", "a", "c", "b"]) == ["a", "b"]
    assert duplicate_ids(["a", "b", "c"]) == []
