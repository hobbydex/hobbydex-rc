"""Cases for rules.name_number_as_count: a number in a part's name that is no pack count is flagged.

    python3 -I tools/test_invariant_pack_qty_name.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "invariants"))
import rules  # noqa: E402

NO_COUNT = [
    (35, "Super Front Tire (35)", "tire"),
    (9, "Servo Saver (9) Hard", "steering"),
    (10, "Servo Savor (10)", "steering"),
    (4, "FBC-19B(4) Wall Charger", "charger"),
    (11, "K(11) Parts", "misc"),
    (9, "Damper Spring M1.1 x 31 (9) Color- White For Sakura D3", "shock-spring"),
    (695, "5X13MM Ceramic Ball Bearing - 695 Ball Bearing", "bearing"),
]
COUNT = [
    (2, "Low Profile Tire (2)", "tire"),
    (8, "Inner Tire Sponge (Small) (8)", "tire"),
    (12, "Speed Tune Spring Set (12) for Axial 1/10 Wraith 2.2", "shock-spring"),
    (20, "Tire Inserts (20 pcs)", "tire"),
    (45, "Titanium Screw Kit (45) (Upper)", "screw"),
    (2, "Servo Saver (2)", "steering"),
]


def why(q, name, category, basis="name"):
    return rules.name_number_as_count(dict(pack_qty=q, pack_qty_basis=basis, name=name, category=category))


def test_a_number_of_the_item_is_flagged():
    for case in NO_COUNT:
        assert why(*case), case


def test_a_count_is_fine():
    for case in COUNT:
        assert why(*case) is None, case


def test_a_count_from_a_page_is_not_judged_by_the_name():
    assert why(*NO_COUNT[0], basis="page") is None


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
