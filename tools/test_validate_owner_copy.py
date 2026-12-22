"""python3 -I -m unittest discover -s tools -p test_validate_owner_copy.py (from the repository root)

A document that is the owner's own paper with no copy online says owner_copy = true and has no url and no page.
"""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import validate


class OwnerCopy(unittest.TestCase):
    def test_no_field_or_a_paper_with_no_link_passes(self):
        for doc in ({}, {"url": "https://www.tamiya.com/x.pdf"}, {"owner_copy": True, "file": "47402.pdf"}):
            self.assertIsNone(validate.owner_copy_problem(doc), doc)

    def test_a_linked_document_or_another_value_is_an_error(self):
        for doc in ({"owner_copy": True, "url": "https://www.tamiya.com/x.pdf"}, {"owner_copy": True, "page": "https://www.tamiya.com/x"},
                    {"owner_copy": False}, {"owner_copy": "yes"}):
            self.assertTrue(validate.owner_copy_problem(doc), doc)


if __name__ == "__main__":
    unittest.main()
