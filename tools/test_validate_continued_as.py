"""python3 -I tools/test_validate_continued_as.py (from the repository root)

A brand's continued_as names another existing brand, and a chain of them never loops (docs/schema.md "brand").
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import validate  # noqa: E402


def errors_for(**continued_as):
    """The errors for brands a, b and c with these continued_as values."""
    docs = [(f"data/brands/{b}.toml", "brand", {"id": f"brand/{b}", **({"continued_as": continued_as[b]} if b in continued_as else {})})
            for b in "abc"]
    errors = []
    validate.check_continued_as(docs, errors)
    return errors


class ContinuedAs(unittest.TestCase):
    def test_another_brand_or_a_chain_is_valid(self):
        self.assertEqual(errors_for(), [])
        self.assertEqual(errors_for(a="brand/b", b="brand/c"), [])

    def test_the_target_is_an_existing_brand(self):
        self.assertEqual(errors_for(a="brand/nope"), ["data/brands/a.toml: continued_as -> brand/nope does not exist"])
        for bad in ("company/b", "b", ["brand/b"]):
            self.assertEqual(errors_for(a=bad), [f"data/brands/a.toml: continued_as = {bad!r} should be a brand id"])

    def test_not_the_brand_itself(self):
        self.assertEqual(errors_for(a="brand/a"), ["data/brands/a.toml: continued_as is the brand itself"])

    def test_a_cycle_is_reported_once(self):
        self.assertEqual(errors_for(a="brand/b", b="brand/c", c="brand/a"),
                         ["brand continued_as cycle: brand/a -> brand/b -> brand/c -> brand/a"])


if __name__ == "__main__":
    unittest.main()
