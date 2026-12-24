"""Cases for rules.rim_size_as_offset: a wheel whose offset_mm is the rim width or diameter of its name is flagged.

    python3 -I tools/test_invariant_rim_size_as_offset.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "invariants"))
import rules  # noqa: E402


def why(name, offset):
    return rules.rim_size_as_offset({"id": "part/x/1", "category": "wheel", "name": name, "offset_mm": offset})


def test_the_rims_figure_before_the_offset_is_flagged():
    assert why("10 Spoke Alloy Wheel Set (4) for 1/10 Drift Racing W=26mm Offset 4.5mm, Black", 26)
    assert why("Front Rim 20mm OFFSET 3 (TYPE 1)", 20)
    assert why("Jud threaded carbon fiber reinforced evo flanged rear wheels for mini z red r11 offset 1", 11)


def test_the_offset_itself_is_fine():
    assert why("Front Rim 20mm OFFSET 3 (TYPE 1)", 3) is None
    assert why("Kansei Astro Wheels White 3mm Offset 26mm (Pr)", 3) is None
    assert why("F-11 +3 offset 2.2/3.0 Black Wheels", 3) is None
    assert why("+4mm Offset 8 Mesh Chrome Plated Deep Rim 1/10 RC Drift", 4) is None
    assert why("Front Rim 20mm OFFSET 3 (TYPE 1)", None) is None


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
