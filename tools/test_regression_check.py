"""python3 -I -m unittest discover -s tools -p test_regression_check.py (from the repository root)"""
import os, shutil, subprocess, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import regression_check as rc


class Repointed(unittest.TestCase):
    old = {"part": "part/arrma/ARA330200", "role": "listed", "source": "doc/arrma/ara8406-manual"}

    def test_superseding_part_in_same_release_is_a_repoint(self):
        rows = [{"part": "part/arrma/ARAC9074", "role": "listed", "source": "doc/arrma/ara8406-manual"}]
        self.assertEqual(rc.repointed(self.old, rows, {"part/arrma/ARA330200": "part/arrma/ARAC9074"}), "part/arrma/ARAC9074")

    def test_no_supersedes_is_a_removal(self):
        rows = [{"part": "part/arrma/ARAC9074", "role": "listed", "source": "doc/arrma/ara8406-manual"}]
        self.assertIsNone(rc.repointed(self.old, rows, {}))

    def test_superseding_part_without_row_is_a_removal(self):
        self.assertIsNone(rc.repointed(self.old, [], {"part/arrma/ARA330200": "part/arrma/ARAC9074"}))

    def test_other_role_or_source_is_a_removal(self):
        rows = [{"part": "part/arrma/ARAC9074", "role": "kit", "source": "doc/arrma/ara8406-manual"}]
        self.assertIsNone(rc.repointed(self.old, rows, {"part/arrma/ARA330200": "part/arrma/ARAC9074"}))


class Folded(unittest.TestCase):
    """A contains row folded into the part's row of another paper."""
    en = {"part": "part/losi/LOS1", "role": "kit", "source": "doc/losi/x-manual-en"}
    de = {"part": "part/losi/LOS1", "role": "kit", "source": "doc/losi/x-manual-de"}
    docs = ["doc/losi/x-manual-en", "doc/losi/x-manual-de"]

    def into(self, old, new, docs=None):
        """The reason of each removed row, by the check itself: (source, regression)."""
        rec = {"id": "release/losi/x", "contains": old, "documents": self.docs}
        ck = rc.Check.__new__(rc.Check)
        ck.events, ck.counts = [], None
        ck.count = lambda *a, **k: None
        ck.event = lambda kind, rid, k, change, o, n, reg, why: ck.events.append((o["source"], reg))
        ck.supersedes_map = dict
        ck.derived_upgrades = dict
        ck.list_diff("release", rec["id"], rec, dict(rec, contains=new, documents=self.docs if docs is None else docs), "contains", old, new)
        return ck.events

    def test_other_language_is_folded(self):
        self.assertEqual(self.into([self.de, self.en], [self.en]), [(self.de["source"], False)])

    def test_the_row_that_stays_may_gain_the_listing(self):
        old = [dict(self.de, listed_in="doc/losi/shop"), self.en]
        self.assertFalse(any(reg for _, reg in self.into(old, [dict(self.en, listed_in="doc/losi/shop")])))

    def test_listed_beside_option_is_folded(self):
        option = dict(self.en, role="option")
        self.assertEqual(self.into([dict(self.de, role="listed"), option], [option]), [(self.de["source"], False)])

    def test_a_loss_stays_a_loss(self):
        other = dict(self.en, part="part/losi/LOS2")
        for name, old, new, docs in (
                ("no other row", [self.de, other], [other], None),
                ("the paper left the record", [self.de, self.en], [self.en], [self.en["source"]]),
                ("another count", [dict(self.de, qty=2), dict(self.en, qty=1)], [dict(self.en, qty=1)], None),
                ("the count is lost", [dict(self.de, qty=2), self.en], [self.en], None),
                ("a note is lost", [dict(self.de, notes="Rear only"), self.en], [self.en], None),
                ("kit beside option", [self.de, dict(self.en, role="option")], [dict(self.en, role="option")], None),
                ("one step of the same paper", [dict(self.de, step="A"), dict(self.de, step="B"), self.en], [dict(self.de, step="A"), self.en], None)):
            with self.subTest(name):
                self.assertEqual(self.into(old, new, docs), [(self.de["source"], True)])

    def test_a_paper_that_counts_in_one_of_its_steps_is_no_fold(self):
        old = [dict(self.de, step="A", qty=2), dict(self.de, step="B"), self.en]
        self.assertEqual(self.into(old, [self.en]), [(self.de["source"], True)] * 2)

    def test_a_role_that_changes_is_no_fold(self):
        events = self.into([dict(self.de, role="listed")], [dict(self.en, role="option")])
        self.assertEqual(events, [(self.de["source"], True)])


class SeenBy(unittest.TestCase):
    """seen_by is the first day the maker had an item on its pages: an earlier capture lowers it (no loss), a later date does not."""

    def events(self, old, new):
        ck = rc.Check("a", "b")
        ck.compare("release", "release/x/1", {"id": "release/x/1", "seen_by": old, "seen_by_source": "https://x.test/p"},
                   {"id": "release/x/1", "seen_by": new, "seen_by_source": "https://web.archive.org/web/2020/https://x.test/p"})
        return [e for e in ck.events if e["field"] == "seen_by"]

    def test_earlier_first_sighting_is_not_a_regression(self):
        for old, new in (("2023-03", "2023-02"), ("2019-07-07", "2019-05"), ("2026-10", "2022-04-18"), ("2022", "2022-03"),
                         ("2026-12", "2026-12-02"), ("2026-12", "2026-12-31")):
            ev = self.events(old, new)
            self.assertEqual([e["regression"] for e in ev], [False], (old, new))

    def test_later_date_is_a_regression(self):
        self.assertEqual([e["regression"] for e in self.events("2023-03", "2024-09")], [True])


def upgrade_fixture():
    parts = {
        "part/a/S1": {"id": "part/a/S1", "brand": "brand/a", "name": "Wheel Hex Adapter", "category": "suspension", "material": "plastic"},
        "part/a/X1": {"id": "part/a/X1", "brand": "brand/a", "name": "Wheel Hex Adapter - Alu.", "category": "suspension", "material": "aluminium"},
    }
    releases = [{"kit": "kit/a/k", "contains": [{"part": "part/a/S1", "role": "kit", "source": "doc/a/m"},
                                                {"part": "part/a/X1", "role": "option", "source": "doc/a/m"}]}]
    return parts, releases


class Derived(unittest.TestCase):
    def test_upgrade_of_a_stock_part_is_derived(self):
        parts, releases = upgrade_fixture()
        row = dict(kit="kit/a/k", type="replaces", replaces="part/a/S1", source="doc/a/m", notes=rc.LINK_NOTE)
        self.assertIn(rc.canon(row), rc.derive_upgrades(parts, releases)["part/a/X1"])

    def test_no_stock_part_in_the_kit_is_no_upgrade(self):
        parts, releases = upgrade_fixture()
        releases[0]["contains"] = [c for c in releases[0]["contains"] if c["role"] != "kit"]
        self.assertEqual(rc.derive_upgrades(parts, releases), {})

    def test_material_must_be_an_upgrade(self):
        parts, releases = upgrade_fixture()
        parts["part/a/S1"]["material"] = "aluminium"
        self.assertEqual(rc.derive_upgrades(parts, releases), {})

    def test_maker_direct_row_outside_the_box_derives_no_replaces_row(self):
        parts, releases = upgrade_fixture()
        parts["part/a/X1"]["fits"] = [{"kit": "kit/a/k", "type": "direct", "source": "doc/a/store"}]
        self.assertEqual(rc.derive_upgrades(parts, releases), {})

    def test_maker_direct_row_inside_the_box_derives_no_replaces_row(self):
        """link_upgrades (hobbydex/hobbydex-tools#1142): the maker's row for the kit stands in the box or not."""
        parts, releases = upgrade_fixture()
        parts["part/a/X1"]["fits"] = [{"kit": "kit/a/k", "type": "direct", "source": "doc/a/store"}]
        releases[0]["contains"][1]["role"] = "listed"
        self.assertEqual(rc.derive_upgrades(parts, releases), {})

    def test_the_makers_row_that_names_the_stock_part_derives_no_second_row(self):
        parts, releases = upgrade_fixture()
        own = {"kit": "kit/a/k", "type": "replaces", "source": "doc/a/store"}
        parts["part/a/X1"]["fits"] = [own]
        self.assertEqual(len(rc.derive_upgrades(parts, releases)["part/a/X1"]), 1)
        parts["part/a/X1"]["fits"] = [dict(own, replaces="part/a/S1")]
        self.assertEqual(rc.derive_upgrades(parts, releases), {})

    def test_a_row_for_a_release_without_the_stock_part_in_its_box_derives_none(self):
        parts, releases = upgrade_fixture()
        for i, r in enumerate(releases):
            r["id"] = f"release/a/{i}"
        releases.append({"id": "release/a/other", "kit": "kit/a/k", "contains": [{"part": "part/a/Z", "role": "kit"}]})
        for named, rows in ((["release/a/other"], 0), (["release/a/no-contents"], 1), (["release/a/other", "release/a/0"], 1)):
            parts["part/a/X1"]["fits"] = [{"kit": "kit/a/k", "type": "replaces", "releases": named, "source": "doc/a/store"}]
            self.assertEqual(len(rc.derive_upgrades(parts, releases).get("part/a/X1", [])), rows, named)

    def test_gained_only(self):
        self.assertTrue(rc.gained_only({"k": 1, "releases": ["a"]}, {"k": 1, "releases": ["a", "b"]}))
        self.assertFalse(rc.gained_only({"k": 1, "releases": ["a"]}, {"k": 2, "releases": ["a", "b"]}))
        self.assertFalse(rc.gained_only({"k": 1, "releases": ["a", "b"]}, {"k": 1, "releases": ["a"]}))


class FormerNames(unittest.TestCase):
    def test_former_name_equal_to_the_current_name_is_dropped(self):
        o = {"name": "C-Hubs: 4x4 BLX 4S", "brand": "brand/arrma", "former_names": ["C-Hubs"]}
        n = {"name": "C-Hubs", "brand": "brand/arrma"}
        self.assertEqual(rc.canonical_removal(o, n, "former_names", "C-Hubs"), "former name is the current name")

    def test_listing_line_is_dropped(self):
        o = {"name": "Shock Shaft 4x59.5mm", "brand": "brand/arrma", "former_names": ["Shock Shaft 4x59.5mm (2)"]}
        n = {"name": "Shock Shaft 4x61mm", "brand": "brand/arrma"}
        self.assertEqual(rc.canonical_removal(o, n, "former_names", "Shock Shaft 4x59.5mm (2)"), "listing line, never a former name")

    def test_former_name_that_is_not_the_current_name_is_a_loss(self):
        o = {"name": "Gear 48P 36T", "brand": "brand/a", "former_names": ["Gear 32P 40T"]}
        n = {"name": "Gear 48P 36T 3mm", "brand": "brand/a"}
        self.assertIsNone(rc.canonical_removal(o, n, "former_names", "Gear 32P 40T"))


class Repository(unittest.TestCase):
    """Check() on two commits of a small data tree: a derived fits row is explained only when the head no longer
    derives it."""

    NOTE = rc.LINK_NOTE

    def commit(self, root, files, message):
        subprocess.run(["git", "-C", root, "rm", "-rq", "--ignore-unmatch", "data"], check=True)
        for path, text in files.items():
            full = os.path.join(root, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as f:
                f.write(text)
        subprocess.run(["git", "-C", root, "add", "-A", "data"], check=True)
        subprocess.run(["git", "-C", root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", message], check=True)
        return subprocess.run(["git", "-C", root, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()

    def files(self, stock_name, derived_row):
        fits = f"fits = [ {derived_row} ]\n" if derived_row else ""
        return {
            "data/parts/a/S1.toml": 'id = "part/a/S1"\nbrand = "brand/a"\nname = "%s"\ncategory = "suspension"\nmaterial = "plastic"\n'
                                    'documents = [ "doc/a/m" ]\n' % stock_name,
            "data/parts/a/X1.toml": 'id = "part/a/X1"\nbrand = "brand/a"\nname = "Wheel Hex Adapter - Alu."\ncategory = "suspension"\nmaterial = "aluminium"\n'
                                      'documents = [ "doc/a/m" ]\n' + fits,
            "data/releases/a/k.toml": 'kit = "kit/a/k"\nname = "Kit"\ncontains = [\n'
                                      '  { part = "part/a/S1", role = "kit", source = "doc/a/m" },\n'
                                      '  { part = "part/a/X1", role = "option", source = "doc/a/m" },\n]\n',
        }

    def check(self, base_files, head_files):
        root = tempfile.mkdtemp()
        cwd = os.getcwd()
        try:
            subprocess.run(["git", "-C", root, "init", "-q"], check=True)
            os.chdir(root)
            base = self.commit(root, base_files, "base")
            head = self.commit(root, head_files, "head")
            return rc.Check(base, head).run()
        finally:
            os.chdir(cwd)
            shutil.rmtree(root, ignore_errors=True)

    def test_derived_row_the_head_still_derives_is_a_regression(self):
        row = f'{{ kit = "kit/a/k", type = "replaces", replaces = "part/a/S1", source = "doc/a/m", notes = "{self.NOTE}" }}'
        ck = self.check(self.files("Wheel Hex Adapter", row), self.files("Wheel Hex Adapter", None))
        regs = [e for e in ck.events if e["regression"]]
        self.assertEqual([e["field"] for e in regs], ["fits"])

    def test_derived_row_the_head_does_not_derive_is_explained(self):
        row = f'{{ kit = "kit/a/k", type = "replaces", replaces = "part/a/S1", source = "doc/a/m", notes = "{self.NOTE}" }}'
        ck = self.check(self.files("Wheel Hex Adapter", row), self.files("Wheel Hex Adapter Set", None))
        # the stock part's renamed: that change is a regression of its own (a stated name changed); the fits row is not
        self.assertEqual([(e["id"], e["field"]) for e in ck.events if e["regression"]], [("part/a/S1", "name")])
        self.assertTrue(any(e["field"] == "fits" and "not derived" in e["reason"] for e in ck.events))

    def test_the_stock_part_put_on_the_makers_own_row_is_no_loss(self):
        own = '{ kit = "kit/a/k", type = "replaces", source = "doc/a/m", notes = "Listed by the maker" }'
        derived = f'{{ kit = "kit/a/k", type = "replaces", replaces = "part/a/S1", source = "doc/a/m", notes = "{self.NOTE}" }}'
        named = own.replace('"replaces",', '"replaces", replaces = "part/a/S1",')
        for before in (own, f"{own}, {derived}"):
            ck = self.check(self.files("Wheel Hex Adapter", before), self.files("Wheel Hex Adapter", named))
            self.assertEqual([e for e in ck.events if e["regression"]], [], before)

    PART = 'id = "part/a/P1"\nbrand = "brand/a"\nname = "ESC"\nlinks = [ { url = "https://maker.example/p/1" } ]\n'

    def test_base_file_that_does_not_parse_is_a_note(self):
        # a broken main (a key twice, from two PRs merged apart) is repaired by a PR: its base cannot be compared
        broken = {"data/parts/a/P1.toml": self.PART + "current_a = 60\ncurrent_a = 60\n"}
        fixed = {"data/parts/a/P1.toml": self.PART + "current_a = 60\n"}
        ck = self.check(broken, fixed)
        self.assertEqual(len(ck.notes), 1)
        self.assertIn("data/parts/a/P1.toml", ck.notes[0])
        self.assertEqual([e for e in ck.events if e["regression"]], [])

    def test_head_file_that_does_not_parse_still_stops_the_check(self):
        ok = {"data/parts/a/P1.toml": self.PART + "current_a = 60\n"}
        broken = {"data/parts/a/P1.toml": self.PART + "current_a = 60\ncurrent_a = 60\n"}
        with self.assertRaisesRegex(RuntimeError, "does not parse"):
            self.check(ok, broken)



class Removals(unittest.TestCase):
    """A removed or changed list row or string field of a part counts when the source stated it."""

    commit, check = Repository.commit, Repository.check

    MAKER = 'https://maker.example/p/1'
    DEALER = 'https://shop.example/cat/1'

    def part(self, extra):
        return {"data/parts/a/P1.toml": 'id = "part/a/P1"\nbrand = "brand/a"\nname = "Wing Mount"\n'
                                        'category = "suspension"\nmaterial = "plastic"\ndocuments = [ "doc/a/m" ]\n' + extra,
                "data/releases/a/k.toml": 'kit = "kit/a/k"\nname = "Kit"\ncontains = [\n'
                                          '  { part = "part/a/P1", role = "kit", source = "doc/a/m" },\n]\n'}

    def regs(self, ck):
        return [(e["field"], e["reason"]) for e in ck.events if e["regression"]]

    def test_note_with_text_added_is_not_a_regression(self):
        base = self.part('notes = "The shop lists it as P-1"\n')
        head = self.part('notes = "The shop lists it as P-1. Colour read from the maker\'s product photo."\n')
        self.assertEqual(self.regs(self.check(base, head)), [])

    def test_rewritten_note_is_a_regression(self):
        base = self.part('notes = "The shop lists it as P-1"\n')
        head = self.part('notes = "Colour read from the maker\'s product photo."\n')
        self.assertEqual([f for f, _ in self.regs(self.check(base, head))], ["notes"])

    def test_placeholder_note_removed_is_not_a_regression(self):
        base = self.part('notes = "Named by its number only: the name on the scanned x manual page was not clear enough to take"\n')
        head = self.part('')
        self.assertEqual(self.regs(self.check(base, head)), [])

    def test_number_name_to_real_name_needs_a_name_source(self):
        base = self.part('number = "P1"\n').copy()
        base = {k: v.replace('name = "Wing Mount"', 'name = "P1"') for k, v in base.items()}
        head = self.part('number = "P1"\n')
        self.assertEqual(self.regs(self.check(base, head)), [("name", rc.NAME_WITHOUT_SOURCE)])
        head = self.part('number = "P1"\nname_source = "manufacturer"\n')
        self.assertEqual(self.regs(self.check(base, head)), [])

    def test_number_digits_name_to_real_name_needs_a_name_source(self):
        base = {k: v.replace('name = "Wing Mount"', 'name = "300085"') for k, v in self.part('number = "SK-300085"\n').items()}
        head = self.part('number = "SK-300085"\n')
        self.assertEqual(self.regs(self.check(base, head)), [("name", rc.NAME_WITHOUT_SOURCE)])
        head = self.part('number = "SK-300085"\nname_source = "manufacturer"\n')
        self.assertEqual(self.regs(self.check(base, head)), [])

    def test_a_letter_model_name_is_not_the_number(self):
        self.assertFalse(rc.is_number_name("A3", "FS-A3"))
        self.assertFalse(rc.is_number_name("Wing", 1234))
        self.assertTrue(rc.is_number_name("300085", "SK-300085"))
        self.assertTrue(rc.is_number_name("SK-300085", "SK-300085"))

    def test_removed_maker_link_is_a_regression(self):
        base = self.part('links = [ { url = "%s" } ]\n' % self.MAKER)
        head = self.part('links = []\n')
        self.assertEqual(self.regs(self.check(base, head)), [("links", "stated link removed")])

    def test_dealer_link_dropped_beside_a_maker_link_is_a_regression(self):
        base = self.part('links = [ { url = "%s", kind = "dealer", site = "shop" } ]\n' % self.DEALER)
        head = self.part('links = [ { url = "%s" } ]\n' % self.MAKER)
        self.assertEqual([f for f, _ in self.regs(self.check(base, head))], ["links"])

    def test_tamiya_japanese_page_replaced_by_its_english_page_is_not_a_regression(self):
        ja, en = "https://www.tamiya.com/japan/products/10327/index.html", "https://www.tamiya.com/english/products/10327/index.html"
        base = self.part('links = [ { site = "Tamiya", url = "%s" } ]\n' % ja)
        head = self.part('links = [ { site = "Tamiya", url = "%s" } ]\n' % en)
        self.assertEqual(self.regs(self.check(base, head)), [])
        other = self.part('links = [ { site = "Tamiya", url = "%s" } ]\n' % en.replace("10327", "10328"))
        self.assertEqual(self.regs(self.check(base, other)), [("links", "stated link removed")])

    def test_link_whose_page_is_gone_is_not_a_regression(self):
        base = self.part('links = [ { url = "%s" }, { url = "%s" } ]\n' % (self.MAKER, self.DEALER))
        head = self.part('links = [ { url = "%s" } ]\n' % self.MAKER)
        head["data/documents/shop/gone.toml"] = 'id = "doc/shop/gone"\npage = "%s"\ngone = "2026-10-20"\n' % self.DEALER
        self.assertEqual(self.regs(self.check(base, head)), [])

    def test_link_whose_page_is_a_document_of_the_record_is_not_a_regression(self):
        base = self.part('links = [ { url = "%s" } ]\n' % self.MAKER)
        head = self.part('links = []\n')
        head["data/documents/a/m.toml"] = 'id = "doc/a/m"\npage = "%s"\n' % self.MAKER
        self.assertEqual(self.regs(self.check(base, head)), [])

    def test_removed_applies_to_is_a_regression(self):
        base = self.part('applies_to = "ARRMA Granite"\n')
        head = self.part('')
        self.assertEqual([f for f, _ in self.regs(self.check(base, head))], ["applies_to"])

    def test_changed_applies_to_is_a_regression(self):
        base = self.part('applies_to = "ARRMA Granite"\n')
        head = self.part('applies_to = "ARRMA Senton"\n')
        self.assertEqual([f for f, _ in self.regs(self.check(base, head))], ["applies_to"])

    def test_removed_sourced_equivalent_to_row_is_a_regression(self):
        row = '{ spec = "spec/screw/m3", match = "functional", source = "doc/a/m" }'
        base = self.part('equivalent_to = [ %s ]\n' % row)
        head = self.part('')
        self.assertEqual([f for f, _ in self.regs(self.check(base, head))], ["equivalent_to"])

    def lost(self, base, head):
        ck = rc.Check("a", "b")
        ck._replaced = {"spec/bearing/old"}
        ck.compare("part", "part/a/p", {"id": "part/a/p", **base}, {"id": "part/a/p", **head})
        return [(e["regression"], e["reason"]) for e in ck.events if e["field"] == "equivalent_to"]

    def test_a_spec_row_a_linker_wrote_is_a_regression_by_name_when_it_goes(self):
        hexa = [{"spec": "spec/wheel-hex/12mm", "match": "exact", "notes": "Hex size from the name"}]
        (reg, why), = self.lost({"equivalent_to": hexa}, {"fits": [{"kit": "kit/a/k"}]})
        self.assertTrue(reg and "spec/wheel-hex/12mm" in why, why)
        pack = {"name": "Speedpack2 7.2V", "cells": 6, "equivalent_to": [{"spec": "spec/battery/nimh-6s-3300mah", "match": "exact"}]}
        self.assertEqual([x[0] for x in self.lost(pack, {"name": "Speedpack2 7.2V", "cells": 6})], [True])
        self.assertEqual([x[0] for x in self.lost(pack, {"name": "Speedpack2 7.2V"})], [True])   # the fact went too: still a loss

    def test_a_spec_row_that_is_corrected_is_no_regression(self):
        pack = {"chemistry": "lipo", "equivalent_to": [{"spec": "spec/battery/lipo-1s-10500mah", "match": "exact"}]}
        self.assertEqual([x[0] for x in self.lost(pack, {"chemistry": "li-ion"})], [False])
        old = {"equivalent_to": [{"spec": "spec/bearing/5x10x4", "match": "exact"}, {"spec": "spec/pinion/m1", "match": "exact"}]}
        new = {"equivalent_to": [{"spec": "spec/bearing/5x11x4", "match": "exact"}]}
        self.assertEqual(sorted(x[0] for x in self.lost(old, new)), [False, True])   # the bearing size corrected, the pinion lost
        self.assertEqual([x[0] for x in self.lost({"equivalent_to": [{"spec": "spec/bearing/old", "match": "exact"}]}, {})], [False])

    def test_a_row_read_from_an_unchanged_name_is_a_regression_when_removed(self):
        hexrow = '{ spec = "spec/wheel-hex/%dmm", match = "exact", notes = "Hex size from the name" }'
        base = self.part('equivalent_to = [ %s ]\n' % (hexrow % 12))
        self.assertEqual([f for f, _ in self.regs(self.check(base, self.part('')))], ["equivalent_to"])
        # another size of the same kind of spec takes its place: a correction, no loss
        self.assertEqual(self.regs(self.check(base, self.part('equivalent_to = [ %s ]\n' % (hexrow % 17)))), [])

    def test_a_row_read_from_a_name_that_changed_is_no_regression_when_removed(self):
        row = {"spec": "spec/wheel-hex/12mm", "match": "exact", "notes": "Hex size from the name"}
        old = {"name": "Hex 12mm", "equivalent_to": [row]}
        self.assertEqual([x[0] for x in self.lost(old, {"name": "Wheel nut"})], [False])
        self.assertEqual([x[0] for x in self.lost(old, {"name": "Hex 12mm"})], [True])
        self.assertEqual([x[0] for x in self.lost(old, {"name": "Wheel hex, 12mm"})], [True])   # reworded, the size is still there

    def test_removed_fits_row_is_a_regression(self):
        row = '{ kit = "kit/a/k", type = "fits", source = "doc/a/m" }'
        base = self.part('fits = [ %s ]\n' % row)
        head = self.part('')
        self.assertEqual([f for f, _ in self.regs(self.check(base, head))], ["fits"])


class PartProvenance(unittest.TestCase):
    """A part added or changed by the change needs a document, a link or a source; untouched parts do not count."""

    commit, check = Repository.commit, Repository.check

    def other(self):
        """A part the changes do not touch; it keeps a base commit non-empty."""
        return {"data/parts/a/Z.toml": 'id = "part/a/Z"\nbrand = "brand/a"\nname = "Other"\n'
                                       'category = "suspension"\nmaterial = "plastic"\ndocuments = [ "doc/a/m" ]\n'}

    def tree(self, p1, p2=None):
        files = self.other()
        files["data/parts/a/P1.toml"] = 'id = "part/a/P1"\nbrand = "brand/a"\nname = "Wing Mount"\n' \
                                        'category = "suspension"\nmaterial = "plastic"\n' + p1
        if p2 is not None:
            files["data/parts/a/P2.toml"] = 'id = "part/a/P2"\nbrand = "brand/a"\nname = "Hinge Pin"\n' \
                                            'category = "suspension"\nmaterial = "plastic"\n' + p2
        return files

    def unsourced(self, base, head):
        ck = self.check(base, head)
        return [(e["id"], e["change"]) for e in ck.events if e["regression"] and e["reason"] == rc.UNSOURCED_PART]

    def test_added_part_without_provenance_is_a_regression(self):
        self.assertEqual(self.unsourced(self.other(), self.tree("", "")), [("part/a/P1", "added"), ("part/a/P2", "added")])

    def test_added_part_with_a_document_link_or_source_is_not_a_regression(self):
        for extra in ('documents = [ "doc/a/m" ]\n', 'links = [ { url = "https://maker.example/p/1" } ]\n',
                      'sources = { name = "doc/a/m" }\n'):
            self.assertEqual(self.unsourced(self.other(), self.tree(extra)), [], extra)

    def test_empty_provenance_does_not_count(self):
        self.assertEqual(self.unsourced(self.other(), self.tree('links = []\ndocuments = []\n')),
                         [("part/a/P1", "added")])

    def test_changed_part_without_provenance_is_a_regression(self):
        base = self.tree('notes = "old"\n')
        head = self.tree('notes = "new"\n')
        self.assertEqual(self.unsourced(base, head), [("part/a/P1", "changed")])

    def test_changed_part_that_gained_a_link_is_not_a_regression(self):
        base = self.tree('')
        head = self.tree('links = [ { url = "https://maker.example/p/1" } ]\n')
        self.assertEqual(self.unsourced(base, head), [])

    def test_untouched_sourceless_part_does_not_block(self):
        base = self.tree('', '')
        head = self.tree('', 'notes = "touched, still no source"\n')
        self.assertEqual(self.unsourced(base, head), [("part/a/P2", "changed")])


if __name__ == "__main__":
    unittest.main()
