"""Cases for rules.two_fit_types: a part with two contradicting `fits` types on one kit is flagged.

    python3 -I tools/test_invariant_fit_types.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "invariants"))
import rules  # noqa: E402


def types(*rows):
    return rules.two_fit_types({"id": "part/x/1", "fits": [{"kit": "kit/x/a", **r} for r in rows]})


def test_two_types_on_one_kit_are_flagged():
    assert types({"type": "direct"}, {"type": "replaces"}) == [("kit/x/a", ["direct", "replaces"])]
    assert types({"type": "direct"}, {}) == [("kit/x/a", ["direct", "no type"])]


def test_a_row_for_the_whole_kit_overlaps_every_car():
    assert types({"type": "direct"}, {"type": "replaces", "releases": ["release/x/1"]})
    assert types({"type": "direct", "releases": ["release/x/1", "release/x/2"]}, {"type": "replaces", "releases": ["release/x/1"]})


def test_different_cars_or_kits_are_fine():
    assert not types({"type": "direct", "releases": ["release/x/1"]}, {"type": "replaces", "releases": ["release/x/2"]})
    assert not types({"type": "direct", "car": "A"}, {"type": "replaces", "car": "B"})
    assert not types({"type": "direct"}, {"type": "replaces", "kit": "kit/x/b"})


def test_one_type_from_two_sources_is_fine():
    assert not types({"type": "direct", "source": "doc/x/1"}, {"type": "direct", "source": "doc/x/2"})


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
