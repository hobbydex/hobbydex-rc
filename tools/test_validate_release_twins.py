"""python3 -I tools/test_validate_release_twins.py (from the repository root)

A release never lists its own number in contains, unless data/release-twins.toml says that part is in its box
(docs/schema.md "part").
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import validate  # noqa: E402

PART = {"id": "part/mjx/16210", "brand": "brand/mjx", "number": "16210"}
CAR = {"id": "release/mjx/16210", "brand": "brand/mjx", "number": "16210",
       "contains": [{"part": "part/mjx/16210", "role": "kit"}]}
OWN = "car.toml: contains lists its own number part/mjx/16210: a release is not a part (remove the row)"


def errors_for(**twin):
    """The errors for a car that lists the part of its own number, with this row in release-twins.toml."""
    errors = []
    with mock.patch.object(validate, "twin_list", lambda: [{"id": "part/mjx/16210", "reason": "the front upper arms", **twin}]):
        validate.check_release_twins([("part.toml", "part", PART), ("car.toml", "release", CAR)], {}, errors)
    return errors


class ReleaseTwins(unittest.TestCase):
    def test_own_number_is_refused(self):
        self.assertEqual(errors_for(), [OWN])
        self.assertEqual(errors_for(in_box=False), [OWN])
        self.assertEqual(errors_for(in_box="true"), [OWN])

    def test_part_in_the_box_of_its_car_is_valid(self):
        self.assertEqual(errors_for(in_box=True), [])


if __name__ == "__main__":
    unittest.main()
