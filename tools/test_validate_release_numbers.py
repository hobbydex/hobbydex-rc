"""python3 -I -m unittest discover -s tools -p test_validate_release_numbers.py (from the repository root)

A release's numbers are the other item numbers the same car is sold under: a list, none of them its own number or a
number of another release of the brand, and no part is held under one.
"""
import contextlib, io, os, shutil, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import validate

BRAND = 'id = "brand/kyosho"\nname = "Kyosho"\nstatus = "active"\n'
KIT = 'id = "kit/kyosho/at12"\nname = "@12"\nbrand = "brand/kyosho"\ncategory = "touring"\n'


def release(number, extra=""):
    return (f'id = "release/kyosho/{number.lower()}"\nkit = "kit/kyosho/at12"\nbrand = "brand/kyosho"\nnumber = "{number}"\n'
            f'name = "Car {number}"\nstatus = "released"\n{extra}')


class ReleaseNumbers(unittest.TestCase):
    def errors_for(self, files):
        tmp = tempfile.mkdtemp(prefix="release-numbers-")
        self.addCleanup(shutil.rmtree, tmp)
        for rel, text in {"brands/kyosho.toml": BRAND, "kits/kyosho/at12.toml": KIT, **files}.items():
            path = os.path.join(tmp, "data", rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
        cwd, old_root, out = os.getcwd(), validate.ROOT, io.StringIO()
        os.chdir(tmp)
        validate.ROOT = "data"
        try:
            with contextlib.redirect_stdout(out), contextlib.suppress(SystemExit):
                validate.main()
        finally:
            os.chdir(cwd)
            validate.ROOT = old_root
        self.assertIn("entities:", out.getvalue())
        return [l for l in out.getvalue().splitlines() if "number" in l]

    def test_another_number_of_the_same_car(self):
        self.assertEqual(self.errors_for({"releases/kyosho/30551r-b.toml": release("30551R-B", 'numbers = ["KYOD49"]\n')}), [])

    def test_a_number_names_one_release(self):
        errors = self.errors_for({"releases/kyosho/30551r-b.toml": release("30551R-B", 'numbers = ["30551y-b"]\n'),
                                  "releases/kyosho/30551y-b.toml": release("30551Y-B")})
        self.assertEqual(len(errors), 1)
        self.assertIn("number 30551y-b is also release/kyosho/30551y-b: a number names one release", errors[0])

    def test_its_own_number_an_empty_list_and_a_text(self):
        for extra in ('numbers = ["30551R-B"]\n', "numbers = []\n", 'numbers = "KYOD49"\n', 'numbers = ["KYO D49"]\n'):
            self.assertEqual(len(self.errors_for({"releases/kyosho/30551r-b.toml": release("30551R-B", extra)})), 1, extra)

    def test_a_part_of_the_other_number_is_the_car(self):
        errors = self.errors_for({"releases/kyosho/30551r-b.toml": release("30551R-B", 'numbers = ["KYOD49"]\n'),
                                  "parts/kyosho/KY/KYOD49.toml": 'id = "part/kyosho/KYOD49"\nbrand = "brand/kyosho"\nnumber = "KYOD49"\nname = "Car"\ncategory = "misc"\n'})
        self.assertTrue(any("part/kyosho/KYOD49 has a release of its number" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
