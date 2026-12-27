"""Cases for no_car_table in tools/audit.py: the manual records that belong to no car or part, with their reason.

    python3 -I tools/test_audit_no_car.py
"""
import importlib.util
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("audit", os.path.join(HERE, "audit.py"))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class NoCarTable(unittest.TestCase):
    def table(self, text):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        if text is not None:
            os.makedirs(os.path.join(tmp.name, "tools", "data"))
            with open(os.path.join(tmp.name, "tools", "data", "manual_no_car.tsv"), "w", encoding="utf-8") as fh:
                fh.write(text)
        return audit.no_car_table(tmp.name)

    def test_a_row_gives_the_reason_of_its_document(self):
        self.assertEqual(self.table("# comment\ndoc/tekin/rsx\telectronics\tTekin RSX manual\n"), {"doc/tekin/rsx": "electronics"})

    def test_no_table_leaves_nothing_out(self):
        self.assertEqual(self.table(None), {})

    def test_a_row_without_a_reason_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "no reason"):
            self.table("doc/tekin/rsx\n")


if __name__ == "__main__":
    unittest.main()
