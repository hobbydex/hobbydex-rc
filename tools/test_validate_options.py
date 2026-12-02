"""python3 -I tools/test_validate_options.py (from the repository root)

A part's `options` (docs/schema.md "options"): the dropdowns of a maker's shop page whose choices have no part number of
their own, as a non-empty list of { name, choices } tables with two or more distinct printable choices each.
"""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import validate


class OptionsProblems(unittest.TestCase):
    def test_a_dropdown_passes(self):
        self.assertEqual(validate.options_problems([{"name": "Wheel Face Design", "choices": ["Circles", "Flower"]}]), [])

    def test_shape_errors(self):
        self.assertEqual(validate.options_problems([]), ["options should be a non-empty list of { name, choices } tables"])
        self.assertEqual(validate.options_problems("Circles"), ["options should be a non-empty list of { name, choices } tables"])
        self.assertEqual(validate.options_problems([{"title": "X", "choices": ["a", "b"]}]),
                         ["options[0] should have exactly the keys name and choices"])
        self.assertEqual(validate.options_problems([{"name": " ", "choices": ["a"]}]),
                         ["options[0].name should be printable text",
                          "options[0].choices should be a list of two or more printable text strings"])

    def test_a_repeated_choice_is_refused(self):
        self.assertEqual(validate.options_problems([{"name": "Colour", "choices": ["Red", "red"]}]),
                         ["options[0].choices repeats a choice"])


if __name__ == "__main__":
    unittest.main()
