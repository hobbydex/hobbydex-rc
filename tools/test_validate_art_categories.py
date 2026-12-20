"""python3 -I tools/test_validate_art_categories.py (from the repository root)

Part art (art/parts/<brand>/<number>.svg) is allowed on a body and on a body accessory (a part fixed to a body:
a roof rack, mud flaps, a snorkel); any other part category is refused.
"""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import validate

SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 24"><path d="M0 0L10 10Z"/></svg>\n'


def part(number, category):
    return ("data/parts/acme/x.toml", "part", {"id": f"part/acme/{number}", "category": category})


class ArtCategories(unittest.TestCase):
    def run_check(self, docs):
        old = validate.ART_ROOT
        with tempfile.TemporaryDirectory() as root:
            for _, _, d in docs:
                os.makedirs(os.path.join(root, "parts", "acme"), exist_ok=True)
                with open(os.path.join(root, "parts", "acme", d["id"].rsplit("/", 1)[1] + ".svg"), "w") as f:
                    f.write(SVG)
            validate.ART_ROOT = root
            try:
                errors = []
                validate.check_art({d["id"] for _, _, d in docs}, errors, validate.art_parts(docs))
                return [e.split(": ", 1)[1] for e in errors]
            finally:
                validate.ART_ROOT = old

    def test_body_and_body_accessory_may_have_art(self):
        self.assertEqual(self.run_check([part("1", "body"), part("2", "body-accessory")]), [])

    def test_other_categories_are_refused(self):
        self.assertEqual(self.run_check([part("3", "scale-accessory"), part("4", "misc")]),
                         ["art is for body parts only, and part/acme/3 is not of category body or body-accessory",
                          "art is for body parts only, and part/acme/4 is not of category body or body-accessory"])


if __name__ == "__main__":
    unittest.main()
