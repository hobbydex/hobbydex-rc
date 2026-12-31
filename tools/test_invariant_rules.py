"""Cases for the word rules of the data invariants (tests/invariants/rules.py), which the suite runs on the real tree.

    python3 -I tools/test_invariant_rules.py
"""
import os, re, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "invariants"))
import rules  # noqa: E402


class KitModelNumber(unittest.TestCase):
    """kit-model-number-twin: kits named by a model number and the numbers a name prints."""

    def test_kit_ids_that_are_model_numbers(self):
        for kid, code in (("kit/heng-long/3818", "3818"), ("kit/heng-long/3888A", "3888A"), ("kit/heng-long/3818-1-6", "3818-1-6"),
                          ("kit/wltoys/10428-b2", "10428-b2"), ("kit/heng-long/tank-german-tiger-i-3818", None), ("kit/arrma/kraton", None)):
            self.assertEqual(rules.kit_model_code(kid), code, kid)

    def test_numbers_a_name_prints(self):
        self.assertEqual(rules.model_numbers("1/16 RC Tank German King Tiger 3888A - BB, 3000mAh"), {"3888"})
        self.assertEqual(rules.model_numbers("HL-3818-1-Pro, TH17244-UK, 2.4G 7.0"), {"3818"})


class SameNumberCars(unittest.TestCase):
    """document-of-another-car: one number on two cars of a brand, and the papers of each."""
    CARS = {"t3": {"brand": "ae", "number": "7038", "name": "RC10T3 Team Kit", "kit": "rc10t3"},
            "sc": {"brand": "ae", "number": "7038", "name": "SC10.2 Factory Team Kit", "kit": "sc10-2"},
            "sc-c": {"brand": "ae", "number": "7037", "numbers": ["7038"], "name": "SC10.2 Kit", "kit": "sc10-2"},
            "other brand": {"brand": "x", "number": "7038", "name": "Buggy", "kit": "b"},
            "alone": {"brand": "ae", "number": "7039", "name": "SC10.2", "kit": "sc10-2"}}

    def setUp(self):
        self.twins = rules.same_number_cars(self.CARS, {"rc10t3": "RC10T3", "sc10-2": "SC10.2"})

    def fits(self, car, **doc):
        return rules.fits_another_car(self.twins, car, rules.paper_words(doc))

    def test_only_cars_of_one_brand_on_two_platforms(self):
        self.assertEqual({r: set(o) for r, (_, o) in self.twins.items()}, {"t3": {"sc", "sc-c"}, "sc": {"t3"}, "sc-c": {"t3"}})

    def test_paper_of_the_other_car(self):
        self.assertEqual(self.fits("t3", title="SC10.2 Factory Team: Manual", file="7038-manual.pdf"), "sc")
        self.assertEqual(self.fits("sc", title="7038", url="https://example.com/RC10T3/rc10t3_manual.pdf"), "t3")

    def test_own_paper_and_a_paper_that_names_no_car(self):
        self.assertIsNone(self.fits("sc", title="SC10.2 Factory Team: Manual"))
        self.assertIsNone(self.fits("t3", title="7038 instruction manual"))
        self.assertIsNone(self.fits("t3", title="RC10T3 and SC10.2 parts list"))
        self.assertIsNone(self.fits("alone", title="RC10T3 manual"))


class DepictsListingText(unittest.TestCase):
    """depicts-model-listing-text: listing words in a depicts model."""

    def test_listing_words_are_found(self):
        for model in ["serie 11043", "serie 11043RSYL", "Defender 100%", "Range Rover 285mm Custom Wide",
                      "Range Rover ABS Hard Plastic", "D90 FCX24M", "Ranger SCX24 6.1", "Land Cruiser Prado UCX1802PRO",
                      "Estima MR-015MM-N", "504 pick-up 313mm licensed", "CorvetteTM C7.R", "Impreza/Inferno GT", "Impreza WRC /DRX"]:
            self.assertTrue(rules.depicts_listing_text(model), model)

    def test_real_models_pass(self):
        for model in ["Series IIA", "Defender 90", "Actros 3363 GigaSpace", "2002 Turbo", "Countach LP500S", "GT-One TS020",
                      "Mustang Mach-E 1400", "Impreza WRC2008", "Skyline 2000GT-R", "TRX", "NSX", "C7.R"]:
            self.assertEqual(rules.depicts_listing_text(model), [], model)


class BatteryPack(unittest.TestCase):
    """battery-pack-material: a pack by its name, not a holder."""

    def test_packs_and_holders(self):
        for name in ["CarbonProLiPo5500mAh", "Carbon Power LiFe 3800 V2 (Square/Tubes)", "Carbon Pro Shorty 4000mAh 90C (7.4V)"]:
            self.assertTrue(rules.BATTERY_PACK.search(name), name)
        for name in ["Lipo-battery-holder carbon 411", "DT-03 Aluminum Battery Bar", "Aluminium LiPo connectors 5 mm",
                     "Composite LiPo Battery Pack Conversion for #104400"]:
            self.assertFalse(rules.BATTERY_PACK.search(name), name)


class SpecDump(unittest.TestCase):
    """part-notes-spec-dump: the maker's spec text in notes, or a clause that only repeats a field."""

    def test_a_spec_text_is_flagged(self):
        self.assertTrue(rules.spec_dump_problem("Specifications: Input voltage: DC 6~28V; Heating wattage: Max 50W; "
                                                "Type-C output: Max 20W; Shop SKU TK43100", {}))
        self.assertTrue(rules.spec_dump_problem("TechSpec: Input Signal: PWM, Operating Voltage: 4.8V-7.4V, "
                                                "Operating Current: 20mA @ 6V", {}))

    def test_a_repeated_field_is_flagged(self):
        self.assertTrue(rules.spec_dump_problem("Discontinued. Weight: 39.9 g.", {"weight_g": 39.9}))
        self.assertTrue(rules.spec_dump_problem("Size: 41x31.8x21 mm", {"dimensions_mm": [41, 21, 31.8]}))

    def test_torque_and_speed_per_voltage_are_flagged(self):
        part = {"performance": [{"voltage": 6, "torque_kgcm": 11.82, "speed_s": 0.13}, {"voltage": 8.4, "torque_kgcm": 13.56, "speed_s": 0.11}]}
        self.assertTrue(rules.spec_dump_problem("JX files it under Low Profile servo; Stall torque 11.82 kg.cm at 6 V, 13.56 kg.cm at 8.4 V", part))
        self.assertTrue(rules.spec_dump_problem("Speed 0.13 s/60deg at 6 V, 0.11 s/60deg at 8.4 V.", part))
        self.assertTrue(rules.spec_dump_problem("Torque 9 kg.cm at 6 V", {"torque_kgcm": 9, "voltage": 6}))
        self.assertIsNone(rules.spec_dump_problem("Product page adds: 6.8V 20.3 kg-cm, 0.14 s/60deg.", part))
        self.assertIsNone(rules.spec_dump_problem("Stall torque 12 kg.cm at 7.4 V", part))   # a voltage no row holds
        self.assertIsNone(rules.spec_dump_problem("speed 50 rpm at 6 V (continuous rotation)", part))
        self.assertTrue(rules.spec_dump_problem("Low Profile servo; waterproof (stated in the features).", {"waterproof": True}))
        self.assertIsNone(rules.spec_dump_problem("Low Profile servo; waterproof (stated in the features).", {}))

    def test_prose_and_other_figures_are_not(self):
        self.assertIsNone(rules.spec_dump_problem("Weight 70 g with wires.", {"weight_g": 70}))
        self.assertIsNone(rules.spec_dump_problem("Weight: 40 g.", {"weight_g": 39.9}))
        self.assertIsNone(rules.spec_dump_problem("Thrust A8 ECO sensorless 1:8 brushless ESC, waterproof: BEC 6 V; "
                                                  "no longer on absima.shop (2026-10-12): discontinued", {}))
        self.assertIsNone(rules.spec_dump_problem("Discontinued (no longer in the shop; manuals: still up; a: b)", {}))


class PlaceholderTitle(unittest.TestCase):
    """doc-placeholder-title: a title of item numbers only, or one that repeats a token."""

    def test_repeated_item_number_is_flagged(self):
        self.assertTrue(rules.placeholder_title("Tamiya 43501 43501: instruction manual (tamiyausa.com, archived)"))
        self.assertTrue(rules.placeholder_title("Tamiya 58449 58449: supplement"))
        self.assertTrue(rules.placeholder_title("Kyosho KF01 KF01 Type 3: instructions"))
        self.assertTrue(rules.placeholder_title("PR Racing product page: 2023 2023 PR SB401-R"))

    def test_number_only_title_is_flagged(self):
        self.assertTrue(rules.placeholder_title("43501"))
        self.assertTrue(rules.placeholder_title("43501 43502"))

    def test_single_number_and_names_are_not_flagged(self):
        self.assertFalse(rules.placeholder_title("Tamiya 43501: instruction manual"))
        self.assertFalse(rules.placeholder_title("Tamiya 22007 Silicone Oil #5000: product page"))
        self.assertFalse(rules.placeholder_title("XRAY XB9 2026 spare parts list"))
        self.assertFalse(rules.placeholder_title("BD11"))   # a genuine video title: a model code, not a number
        self.assertFalse(rules.placeholder_title(""))
        self.assertFalse(rules.placeholder_title(None))


class ServicePack(unittest.TestCase):
    """service-pack-in-box: a service, rebuild or upgrade pack, not a part that names the kit it works with."""

    def test_service_pack(self):
        self.assertTrue(rules.is_service_pack("Rebuild kit, front differential"))
        self.assertTrue(rules.is_service_pack("Service pack, driveshafts"))
        self.assertTrue(rules.is_service_pack("Upgrade kit, extreme heavy duty"))

    def test_compat_clause_is_no_pack(self):
        self.assertFalse(rules.is_service_pack("Shock tower, front, extreme heavy duty, gray (for use with #9080 upgrade kit)"))
        self.assertFalse(rules.is_service_pack("Carriers, stub axle (for use with #9180, 9181, 9182 upgrade kit)"))

    def test_plain_part(self):
        self.assertFalse(rules.is_service_pack("Hinge pin set"))
        self.assertFalse(rules.is_service_pack(""))


class BodySet(unittest.TestCase):
    """body-manual-only: the manual of a body set sold apart, not a car's manual that names its body."""

    def test_body_set_manual(self):
        self.assertTrue(rules.is_body_set_doc("Tamiya 51578 body parts set: assembly manual", "doc/tamiya/spb-51578-manual"))

    def test_whole_car_manual_naming_its_body(self):
        self.assertFalse(rules.is_body_set_doc("RC4WD Gelande II RTR Truck Kit w/D90 Body Set instruction manual", "doc/rc4wd/z-rtr0031manuals"))
        self.assertFalse(rules.is_body_set_doc("Tamiya 47481 Super Avante (Painted Body) (TD4 Chassis): instruction manual", "doc/tamiya/47481-manual-de"))
        self.assertFalse(rules.is_body_set_doc("Carson 1:5 Chassis 100% RTR incl. Porsche Body: instruction manual", "doc/carson/x"))
        self.assertFalse(rules.is_body_set_doc("1/9 GP 4WD KIT DRX wo/Body: parts list", "doc/kyosho/31047-drx-parts-list-v01"))

    def test_missing_title(self):
        self.assertFalse(rules.is_body_set_doc(None, "doc/none"))


class TitleLanguage(unittest.TestCase):
    """title-language: Dutch, French, Spanish or German words in a title."""

    def test_localised_title_is_listed(self):
        self.assertTrue(re.search(rules.NON_ENGLISH, "Bekijk onze nieuwe buggy"))
        self.assertTrue(re.search(rules.NON_ENGLISH, "Guide de référence BX8SL"))

    def test_english_title(self):
        self.assertFalse(re.search(rules.NON_ENGLISH, "The new buggy"))
        self.assertFalse(re.search(rules.NON_ENGLISH, "Monster Van"))

    def test_own_language_files_keep_their_title(self):
        self.assertIn("manual", rules.OWN_LANGUAGE_FILES)
        self.assertIn("setup_sheet", rules.OWN_LANGUAGE_FILES)
        self.assertIn("video", rules.OWN_LANGUAGE_FILES)
        self.assertNotIn("product_page", rules.OWN_LANGUAGE_FILES)


class OwnNumber(unittest.TestCase):
    """part-name-own-number."""

    def test_led_by_own_number(self):
        self.assertTrue(rules.led_by_own_number("amewi", "004-02107", "02107 Clutch bell"))
        self.assertTrue(rules.led_by_own_number("sweep", "SWP-MN33PG", "SWP-MN33PG mini pre-glued tires"))
        self.assertFalse(rules.led_by_own_number("amewi", "004-02107", "Clutch bell"))
        self.assertFalse(rules.led_by_own_number("amewi", "004-02107", "004-02107"))
        self.assertFalse(rules.led_by_own_number("toolkitrc", "ADP100", "ADP100 power supply"))


class Brackets(unittest.TestCase):
    """name-unbalanced-bracket."""

    def test_unbalanced(self):
        self.assertTrue(rules.unbalanced("Shock Oil (500"))
        self.assertTrue(rules.unbalanced("Shock Oil 500)"))
        self.assertTrue(rules.unbalanced("Shock Oil （500"))
        self.assertFalse(rules.unbalanced("Shock Oil (500)"))
        self.assertFalse(rules.unbalanced("Shock Oil"))


def part(pid, brand, name, number=None, category="differential", **extra):
    return {"id": pid, "brand": brand, "name": name, "number": number or pid.split("/")[-1], "category": category, **extra}


class CompleteDiff(unittest.TestCase):
    """too-many-diffs: a whole differential assembly by its name."""

    def test_whole_assemblies_count(self):
        for name in ("Differential Assembly", "Diff Set Complete", "Complete Differential", "Assembled Differential",
                     "Front Complete Diff", "Differential complete", "Zorro Brushless Complete Centre Differential Unit",
                     "Center Differential Assembly", "Assembled Front/Rear Differential Set", "Diff. Assembly"):
            with self.subTest(name=name):
                self.assertTrue(rules.complete_diff("differential", name))

    def test_cases_gears_cups_and_other_components_do_not(self):
        for name in ("Gear Differential Unit Cup Joint Set", "Differential Case Set", "Differential Gear Set",
                     "Diff Gear Set", "Complete Differential (Steel Gears/Diff. Cups)", "Diff Cup Joint Complete",
                     "Complete Diff Gasket Set", "Complete Diff Shim Pack", "Complete Diff O-Ring Set",
                     "Differential Set", "Diff. Unit", "Differential Housing For F113",
                     "TA06 Gear Differential Unit Cup Joint Set"):
            with self.subTest(name=name):
                self.assertFalse(rules.complete_diff("differential", name))

    def test_category_must_be_differential(self):
        self.assertFalse(rules.complete_diff("screw", "Complete Differential"))


class SuffixTwins(unittest.TestCase):
    """release-suffix-twin: one item number the other plus a suffix, and one product."""

    def test_number_relation_suffix_either_way_only(self):
        self.assertTrue(rules.number_relation("34902", "34902D"))
        self.assertTrue(rules.number_relation("34902D", "34902"))
        self.assertTrue(rules.number_relation("10428", "10428-2"))
        self.assertFalse(rules.number_relation("34902", "34902"))
        self.assertFalse(rules.number_relation("34902", "34903D"))
        self.assertFalse(rules.number_relation("1234", "1234D"))

    def test_same_product(self):
        self.assertTrue(rules.same_product_record({"gtin": "4950344"}, {"gtin": "4950344"}))
        self.assertFalse(rules.same_product_record({"gtin": "4950344", "released_source": "https://x/p"},
                                                   {"gtin": "4950345", "released_source": "https://x/p"}))
        self.assertTrue(rules.same_product_record({"released_source": "https://x/p/"}, {"released_source": "https://X/p"}))
        self.assertFalse(rules.same_product_record({}, {}))


class Aircraft(unittest.TestCase):
    """part-no-car-link leaves aircraft, helicopter and drone parts out."""

    def test_aircraft(self):
        self.assertTrue(rules.is_aircraft_part("brand/t2m", "T5190-01"))
        self.assertTrue(rules.is_aircraft_part("brand/t2m", "T620-01"))
        self.assertFalse(rules.is_aircraft_part("brand/t2m", "T4919-01"))
        self.assertFalse(rules.is_aircraft_part("brand/t2m", "T4900-6"))
        self.assertFalse(rules.is_aircraft_part("brand/t2m", "T62"))
        self.assertFalse(rules.is_aircraft_part("brand/t2m", "T6200-1"))
        self.assertFalse(rules.is_aircraft_part("brand/xray", "T5190-01"))


class TamiyaMakerLink(unittest.TestCase):
    """tamiya-*-no-link: what counts as the maker's page."""

    def test_maker_links(self):
        capture = "https://web.archive.org/web/20150101000000/http://www.tamiyausa.com/items/radio-control-kits-30/x"
        self.assertTrue(rules.tamiya_maker_linked([{"site": "Tamiya USA (Internet Archive)", "url": capture, "kind": "archive"}]))
        self.assertTrue(rules.tamiya_maker_linked([{"site": "Tamiya", "url": "https://www.tamiya.com/japan/products/51331/index.html"}]))
        self.assertTrue(rules.tamiya_maker_linked([{"site": "Tamiya USA", "url": "https://www.tamiyausa.com/shop/x", "kind": "maker"}]))

    def test_other_links_do_not_count(self):
        self.assertFalse(rules.tamiya_maker_linked([{"site": "TamiyaBase", "url": "https://www.tamiyabase.com/parts/7619-51331", "kind": "fan-site"}]))
        self.assertFalse(rules.tamiya_maker_linked([{"site": "tamico.de", "url": "https://tamico.de/x", "kind": "dealer"}]))
        self.assertFalse(rules.tamiya_maker_linked([{"site": "RC", "url": "https://web.archive.org/web/20100101000000/https://www.example.com/x", "kind": "archive"}]))
        self.assertFalse(rules.tamiya_maker_linked([]))


class TwinParts(unittest.TestCase):
    """twin-parts: shared, copy or unclear."""
    brands = {
        "brand/hpi": {"id": "brand/hpi", "website": "https://www.hpiracing.com", "owner": None},
        "brand/maverick": {"id": "brand/maverick", "website": "https://www.maverick-rc.com", "owner": "company/hpi-racing"},
        "brand/other": {"id": "brand/other", "website": "https://www.other-rc.com", "owner": None},
        "brand/blackzon": {"id": "brand/blackzon", "website": "https://www.blackzon.de", "owner": "company/hpi-racing"},
    }
    companies = {"company/hpi-racing": {"id": "company/hpi-racing", "brand": "brand/hpi"}}
    docs = {"doc/hpi/list": {"brand": "brand/hpi"}, "doc/maverick/list": {"brand": "brand/maverick"},
            "doc/other/list": {"brand": "brand/other"}}

    def cls(self, a, b):
        return rules.twin_class(a, b, self.brands, self.companies, self.docs)

    def test_related_brands_each_citing_own_source_are_shared(self):
        self.assertEqual(self.cls(part("part/hpi/1", "brand/hpi", "LOCK NUT M2.5", documents=["doc/hpi/list"]),
                                  part("part/maverick/1", "brand/maverick", "LOCK NUT M2.5", documents=["doc/maverick/list"])), "shared")
        self.assertEqual(self.cls(part("part/hpi/1", "brand/hpi", "LOCK NUT", links=[{"url": "https://hpiracing.com/x"}]),
                                  part("part/maverick/1", "brand/maverick", "LOCK NUT", links=[{"url": "https://www.maverick-rc.com/p"}])), "shared")

    def test_unrelated_brands_are_unclear(self):
        self.assertEqual(self.cls(part("part/other/1", "brand/other", "25605", documents=["doc/other/list"]),
                                  part("part/hpi/1", "brand/hpi", "25605", documents=["doc/hpi/list"])), "unclear")

    def test_other_brands_source_is_a_copy(self):
        self.assertEqual(self.cls(part("part/blackzon/1", "brand/blackzon", "Diff Shaft", links=[{"url": "https://www.maverick-rc.com/x"}]),
                                  part("part/maverick/1", "brand/maverick", "Diff Shaft", documents=["doc/maverick/list"])), "copy")
        self.assertEqual(self.cls(part("part/other/1", "brand/other", "25605", documents=["doc/hpi/list"]),
                                  part("part/hpi/1", "brand/hpi", "25605", documents=["doc/hpi/list"])), "copy")

    def test_same_site_pair_is_shared(self):
        site = "https://www.team-titan.com.tw/"
        brands = {"brand/blitz": {"website": site, "owner": "company/team-titan"}, "brand/team-titan": {"website": site}}
        companies = {"company/team-titan": {"id": "company/team-titan", "brand": "brand/team-titan"}}
        link = [{"site": "Team Titan", "url": site + "products_class101.php?cid=28", "kind": "maker"}]
        a = part("part/blitz/60419-1", "brand/blitz", "TS050 Body Stiffener 0.5mm", links=link)
        b = part("part/team-titan/60419-1", "brand/team-titan", "TS050 Body Stiffener 0.5mm", links=link)
        self.assertEqual(rules.twin_class(a, b, brands, companies, {}), "shared")

    def test_rebrand_of_and_measures(self):
        a = part("part/other/3", "brand/other", "Motor")
        b = part("part/hpi/3", "brand/hpi", "Motor")
        self.assertEqual(self.cls(a, b), "unclear")
        a["power_w"], b["power_w"] = 650, 1000
        self.assertEqual(self.cls(a, b), "shared")   # two products
        b["power_w"] = 650
        a["rebrand_of"] = [{"part": "part/hpi/3", "certainty": "likely"}]
        self.assertEqual(self.cls(a, b), "shared")
        self.assertEqual(self.cls(b, a), "shared")

    def test_number_only_names_never_pair(self):
        self.assertEqual(rules.twin_pairs([part("part/a/11202", "brand/a", "11202"), part("part/b/11202", "brand/b", "11202")]), [])

    def test_pairs_need_one_number_and_one_name(self):
        same = [part("part/hpi/1", "brand/hpi", "Lock Nut"), part("part/maverick/1", "brand/maverick", "lock-nut")]
        other_name = [part("part/hpi/2", "brand/hpi", "Lock Nut"), part("part/maverick/2", "brand/maverick", "Nut")]
        other_number = [part("part/hpi/3", "brand/hpi", "Lock Nut"), part("part/maverick/4", "brand/maverick", "Lock Nut", number="4")]
        self.assertEqual(len(rules.twin_pairs(same + other_name + other_number)), 1)


def rel(rid, number, name, **dates):
    return dict(id=f"release/{rid}", number=number, name=name, **dates)


class EditionsNotGrouped(unittest.TestCase):
    """release-editions-not-grouped: editions of one kit launched together share a range; re-releases never pair."""

    def test_furitek_named_editions(self):
        a = rel("furitek/fur-2878", "FUR-2878", "TITAN U4 ULTIMATE 24 Nebula Edition ARTR w/ MicroFlex PRO 4WS TX/RX, "
                "TRI-UNITY PRO Sensored & Micro Tesla DigiBoard", seen_by="2026-11-12")
        b = rel("furitek/fur-2879", "FUR-2879", "TITAN U4 ULTIMATE 24 Supernova Edition ARTR w/ MicroFlex PRO 4WS TX/RX, "
                "TRI-UNITY PRO Sensored & Micro Tesla DigiBoard", seen_by="2026-11-12")
        self.assertEqual(rules.edition_pair(a, b), ("edition", "nebula edition", "supernova edition"))
        self.assertEqual(rules.market_bucket(a, b), "together")

    def test_furitek_colour_editions(self):
        tail = "ARTR with TRI-UNITY30 Next-Gen FOC Drivetrain - {} Edition"
        a = rel("furitek/fur-2863", "FUR-2863", "KRAWL 30 FULLRANGE TRAIL PRO PICKUP " + tail.format("White"), seen_by="2026-10-26")
        b = rel("furitek/fur-2864", "FUR-2864", "KRAWL 30 FULLRANGE TRAIL PRO PICKUP " + tail.format("Yellow"), seen_by="2026-10-26")
        self.assertEqual(rules.edition_pair(a, b)[0], "edition")
        self.assertEqual(rules.market_bucket(a, b), "together")

    def test_race_liveries_launch_over_a_year(self):
        base = "MINI-Z RWD MR-04 readyset JAGUAR XJR-14 "
        a = rel("kyosho/32369le", "32369LE", base + "No.4 LM 1991", released="2026-02")
        b = rel("kyosho/32369s17", "32369S17", base + "No.17 SUGO 1991", released="2026-12")
        self.assertEqual(rules.edition_pair(a, b)[0], "livery")
        self.assertEqual(rules.market_bucket(a, b), "review")
        self.assertEqual(rules.market_bucket(a, b, rules.LIVERY_MARKET_DAYS), "together")

    def test_other_products_are_no_edition(self):
        for word in ("Limited", "Founder's", "Graphite", "Carpet", "Dirt", "Alu"):
            a = rel("x/1", "X-100", f"Titan U4 {word} Edition ARTR")
            b = rel("x/2", "X-101", "Titan U4 Nebula Edition ARTR")
            self.assertIsNone(rules.edition_pair(a, b), word)

    def test_colours_without_item_numbers(self):
        a = rel("mato/gray", None, "German Tiger I 1220 BB metal, Gray", seen_by="2026-12-09")
        b = rel("mato/yellow", None, "German Tiger I 1220 BB metal, Yellow", seen_by="2026-12-09")
        self.assertEqual(rules.edition_pair(a, b), ("colour", "gray", "yellow"))
        self.assertEqual(rules.market_bucket(a, b), "together")
        # a release with a number and one without never pair; nor two without a colour clause
        self.assertIsNone(rules.edition_pair(dict(a, number="1220"), b))
        self.assertIsNone(rules.edition_pair(a, rel("mato/m", None, "German Tiger I 1220 BB metal, Metallic Color")))
        self.assertIsNone(rules.edition_pair(rel("x/a", None, "Tank300 V2 IFS"), rel("x/b", None, "Tank300 HS IFS")))

    def test_colour_clause(self):
        a = rel("maverick/150870", "150870", "Microbe Flux 1/24th Buggy - Blue", seen_by="2026-10")
        b = rel("maverick/150871", "150871", "Microbe Flux 1/24th Buggy - Yellow", seen_by="2026-10")
        self.assertEqual(rules.edition_pair(a, b), ("colour", "blue", "yellow"))
        self.assertEqual(rules.market_bucket(a, b), "together")
        # a colour code the site reads from the item number (30615C / 30615R) pairs there without a range
        self.assertIsNone(rules.edition_pair(rel("k/1", "30615C", "Inferno Red"), rel("k/2", "30615R", "Inferno Blue")))
        # one name's colour shared by the other ("blue/silver" / "silver"): the colour fields name both sides
        bs = rel("redcat/bs", "VOLCANOEPPRO-94111PRO-BS", "Volcano EPX Pro RTR, blue/silver", color="blue/silver")
        sbr = rel("redcat/sbr", "VOLCANOEPPRO-94111PRO-SBR", "Volcano EPX Pro RTR, silver", color="silver")
        self.assertIsNone(rules.edition_pair(bs, sbr))
        self.assertEqual(rules.edition_pair(bs, dict(sbr, color=None))[0], "colour")
        # not a colour: another product
        self.assertIsNone(rules.edition_pair(rel("x/1", "100", "Buggy RTR Brushless"), rel("x/2", "101", "Buggy RTR")))

    def test_race_number_livery(self):
        a = rel("kyosho/32369s17", "32369S17", "MINI-Z RWD MR-04 readyset Jaguar XJR-14 No.17 SUGO 1991")
        b = rel("kyosho/32369s18", "32369S18", "MINI-Z RWD MR-04 readyset Jaguar XJR-14 No.18 SUGO 1991")
        self.assertEqual(rules.edition_pair(a, b)[0], "livery")

    def test_tamiya_reissue_editions_stay_apart(self):
        black = rel("tamiya/47432", "47432", "Super Clod Buster Black Edition", released="2020-05")
        chrome = rel("tamiya/58423", "58423", "Super Clod Buster Chrome Edition", released="2008-12-20")
        gray = rel("tamiya/92437", "92437", "Super Clod Buster Gray Edition", seen_by="2022-03")
        for a, b in ((black, chrome), (black, gray), (chrome, gray)):
            self.assertIsNone(rules.edition_pair(a, b))   # item numbers far apart
            self.assertNotEqual(rules.market_bucket(a, b), "together")   # years apart
        red = rel("tamiya/47402", "47402", 'Customized Monster Van for Racing & Show Lunch Box "Red Edition" (CW-01)',
                  released="2019-06-15")
        gold = rel("tamiya/49459", "49459", 'Customized Monster Van for Racing & Show Lunch Box "Gold Edition" (CW-01)',
                   released="2011-09-17")
        self.assertIsNone(rules.edition_pair(red, gold))
        self.assertNotEqual(rules.market_bucket(red, gold), "together")

    def test_reissue_markers_keep_apart(self):
        javelin = rel("kyosho/30618", "30618", "Javelin re-release kit", announced="2017-08-28")
        legendary = rel("kyosho/30618c", "30618C", "Legendary Series Javelin", released="2024-05")
        self.assertEqual(rules.market_bucket(javelin, legendary), "apart")
        clod = rel("tamiya/58065", "58065", "Clod Buster", released="1987-09-21")
        self.assertEqual(rules.market_bucket(clod, rel("tamiya/58762", "58762", "Clod Buster (2026)", released="2026-09-19")),
                         "apart")
        original = rel("tamiya/58410", "58410", "Golf GTI", released="2009-03")
        again = rel("tamiya/84060", "84060", "Golf GTI, red", released="2009-03",
                    related=[{"release": "release/tamiya/58410", "relation": "rerelease-of"}])
        self.assertEqual(rules.market_bucket(original, again), "apart")

    def test_far_apart_or_undated_is_a_review(self):
        a = rel("blackzon/1", "540230", "Slyder ST - Red", seen_by="2023-12")
        self.assertEqual(rules.market_bucket(a, rel("blackzon/2", "540231", "Slyder ST - Blue", seen_by="2024-05")), "review")
        self.assertEqual(rules.market_bucket(rel("x/1", "1", "A B red"), rel("x/2", "2", "A B blue")), "review")
        # a year alone does not show a launch together
        self.assertEqual(rules.market_bucket(rel("x/1", "1", "A B red", year=2024), rel("x/2", "2", "A B blue", year=2024)),
                         "review")



class FitsScale(unittest.TestCase):
    """fits-scale-contradicts-kit: the scale a listing states for the car of a fits row."""

    def test_listed_scales(self):
        self.assertEqual(rules.listed_scales("RPM Front A-arm Set For 1:16 Slash"), {"1/16"})
        self.assertEqual(rules.listed_scales("Rockslide 1/8th"), {"1/8"})
        self.assertEqual(rules.listed_scales('1/8" bearing, 1/8 in shaft, 5/16 nut'), set())

    def test_every_item_must_state_another_scale(self):
        self.assertTrue(rules.item_scales_contradict("1/18 Ruckus 4WD", "1/10"))
        self.assertFalse(rules.item_scales_contradict("1/10 Ruckus 4WD", "1/10"))
        self.assertFalse(rules.item_scales_contradict("1/18 4WD Temper, 1.9 Barrage Kit/RTR", "1/12"))   # Barrage: no scale
        self.assertFalse(rules.item_scales_contradict("Ruckus 4WD", "1/10"))
        self.assertFalse(rules.item_scales_contradict("1/18 Ruckus 4WD", ""))

    def test_a_scale_before_the_name_of_a_kit_with_none(self):
        self.assertEqual(rules.scaled_name_scales("1/16 Mini Slash", "Mini Slash", "Traxxas"), {"1/16"})
        self.assertEqual(rules.scaled_name_scales("For 1:16 scale Traxxas Mini Slash", "Mini Slash", "Traxxas"), {"1/16"})
        self.assertEqual(rules.scaled_name_scales("Mini Slash 4X4", "Mini Slash", "Traxxas"), set())
        self.assertEqual(rules.scaled_name_scales("1/16 Mini Slash", "Slash", "Traxxas"), set())   # "Mini" is not the brand
        self.assertEqual(rules.kit_words("1/16 Slash 4X4"), {"slash"})
        self.assertLessEqual(rules.kit_words("1/16 Slash 4X4"), rules.kit_words("Mini Slash"))


class FitsPartScale(unittest.TestCase):
    """fits-small-line-to-large-kit and fits-part-scale-contradicts-kit: the scale or line a part states itself."""

    def test_kyosho_mini_z_and_dnano_by_number(self):
        self.assertEqual(rules.small_line("brand/kyosho", "MZN24", "Lamborghini Jota SVR", "body"), ("Mini-Z", 24))
        self.assertEqual(rules.small_line("brand/kyosho", "DNX304", "Ferrari F40", "body"), ("dNaNo", 24))
        self.assertEqual(rules.small_line("brand/kyosho", "MD001", "Front Main Chassis Set", "chassis")[0], "Mini-Z")
        self.assertIsNone(rules.small_line("brand/kyosho", "IF101", "Inferno arm", "suspension"))
        self.assertIsNone(rules.small_line("brand/mst", "MZ001", "Arm", "suspension"))   # the prefix is Kyosho's

    def test_a_name_states_the_line_unless_the_part_is_for_any_car(self):
        self.assertEqual(rules.small_line("brand/pn-racing", "MR3001", "Mini-Z MR03 Motor Mount", "chassis")[0], "Mini-Z")
        self.assertIsNone(rules.small_line("brand/kyosho", "96177", "Mini-Z Low Friction Spray MF-One", "oil-grease"))

    def test_scales_of_another_size_class(self):
        self.assertTrue(rules.part_scales_contradict(["1/27"], "1/10"))
        self.assertTrue(rules.part_scales_contradict(["1/18"], "1/10"))
        self.assertFalse(rules.part_scales_contradict(["1/12"], "1/10"))
        self.assertFalse(rules.part_scales_contradict(["1/24"], "1/27"))
        self.assertFalse(rules.part_scales_contradict(["1/18", "1/10"], "1/10"))
        self.assertFalse(rules.part_scales_contradict([], "1/10"))
        self.assertFalse(rules.part_scales_contradict(["1/27"], None))
        self.assertEqual(rules.scale_divisor("1/14.5"), 14.5)

    def test_the_vehicle_scale_a_name_states(self):
        # the same cases as hobbydex-tools tests/fixtures/scale_class_stated.tsv
        for name, want in [("ARRMA 1/18 MOJAVE Upgrade", ["1/18"]), ("for SCX10 III TRX4 D90 1:10 RC Cars", ["1/10"]),
                           ("Fits: 1/16th E-Revo", ["1/16"]), ("1/14.5 Q-Series", ["1/14.5"]),
                           ("Slash 4x4 1/10", ["1/10"]), ("1/18 - 1/12 - Utility trailer", ["1/18", "1/12"]),
                           ('1/8 in hex, 1/8" shaft, 11/10', []), ("Steel Pinion Gear (24T) 1/48 Pitch", []),
                           ("Pro Ball Bearings 1/4 x 3/8 x 1/8 Fl", []), ("Ceramic Bearing 1/8x5/16x9/64", []),
                           ("FT Aluminum Pinion Gear, 17T 48P, 1/8 shaft", []), ("FT Chassis Weights, 1/4 oz", []),
                           ("Steel Ball For 1/8 Differential Washer", []), ("Diff balls. 1/8 ceramic", []),
                           ("Metal 1/17 Ratio Planetary", []), ("Axle Gears (1/14 Underdrive 43%)", []),
                           ("Gears (1/12T Gears (Underdrive 33%))", []), ("Axle Gears (1/10 (-20%))", []),
                           ("PILOT NUT 1/4-28x8.5mm", []), ("Hardware, 1/2 x 3/4 Bearing", [])]:
            self.assertEqual(rules.name_scales(name), want, name)
        self.assertEqual(rules.stated_part_scales({"name": "1/10 Atlas - GRILLE"}), ["1/10"])
        self.assertEqual(rules.stated_part_scales({"scale": "1/18", "name": "1/10 x"}), ["1/18"])
        self.assertEqual(rules.stated_part_scales({"name": "for 1/18 and 1/24 crawlers"}), [])

class DimensionPlausible(unittest.TestCase):
    """dimension-plausible: figures times the scale divisor are full-size figures in bounds."""

    def test_plausible_cars_pass(self):
        self.assertEqual(rules.dimension_problems({"wheelbase_mm": 257, "track_mm": 170, "length_mm": 420, "width_mm": 190,
                                                   "weight_g": 1400}, "1/10"), [])
        self.assertEqual(rules.dimension_problems({"wheelbase_mm": [{"mm": 239}, {"mm": 210}], "weight_g": 170}, "1/28"), [])
        self.assertEqual(rules.dimension_problems({"wheelbase_mm": {"min": 560, "max": 580}, "weight_g": 11000}, "1/5"), [])

    def test_wrong_unit_or_digit_is_flagged(self):
        self.assertTrue(rules.dimension_problems({"wheelbase_mm": 2000}, "1/10"))
        self.assertTrue(rules.dimension_problems({"weight_g": 3}, "1/10"))           # kilograms written as grams
        self.assertTrue(rules.dimension_problems({"wheelbase_mm": 400, "length_mm": 300}, None))
        self.assertTrue(rules.dimension_problems({"track_front_mm": 250, "width_mm": 190}, None))
        self.assertEqual(rules.dimension_problems({"track_front_mm": 99.5, "width_mm": 99}, None), [])   # over the tyres

    def test_no_scale_checks_only_the_ratios(self):
        self.assertEqual(rules.dimension_problems({"wheelbase_mm": 2000}, None), [])


class BearingInchIdTest(unittest.TestCase):
    def test_fractions_within_the_data_rounding(self):
        self.assertEqual(rules.inch_fraction(7.938), "5/16")
        self.assertEqual(rules.inch_fraction(2.778), "7/64")
        self.assertEqual(rules.inch_fraction(31.75), "1 1/4")
        for mm in (3, 5, 7.93, 3.96, 13):
            self.assertIsNone(rules.inch_fraction(mm), mm)

    def test_inch_ids(self):
        b = lambda **k: dict(dict(type="radial-ball"), **k)
        self.assertEqual(rules.bearing_inch_id(b(bore_mm=7.938, outer_mm=12.7, width_mm=3.969)), "spec/bearing/5-16x1-2x5-32-in")
        self.assertEqual(rules.bearing_inch_id(b(type="flanged", bore_mm=3.175, outer_mm=7.938, width_mm=2.778)),
                         "spec/bearing/flanged-1-8x5-16x7-64-in")
        self.assertEqual(rules.bearing_inch_id(b(bore_mm=4.762, outer_mm=12.7, width_mm=4.978, designation="R3")),
                         "spec/bearing/3-16x1-2x0.196-in")
        self.assertIsNone(rules.bearing_inch_id(b(bore_mm=6.35, outer_mm=9.525, width_mm=3)))   # part metric
        self.assertIsNone(rules.bearing_inch_id(b(bore_mm=5, outer_mm=10, width_mm=4, designation="MR105")))


class ServoNameFigure(unittest.TestCase):
    """servo-name-figure-missing: the torque and voltage a servo's name states."""

    def part(self, **kw):
        return {"category": "servo", "name": "SRC 11kg 8.4v Servo", **kw}

    def test_figures(self):
        self.assertEqual(rules.servo_name_figures("SRC 11kg 8.4v Servo"), {"torque_kgcm": 11, "voltage": 8.4})
        self.assertEqual(rules.servo_name_figures("HPI SF-10 SERVO(4.5kg-cm6.0V)"), {"torque_kgcm": 4.5, "voltage": 6})
        self.assertEqual(rules.servo_name_figures("Servo (3.2kg@ 4.8v \u2013 4.1kg @6.0v)"), {"torque_kgcm": 4.1, "voltage": 6})
        self.assertEqual(rules.servo_name_figures("SS602 Super Speed Low Profile Servo A10 V2"), {})
        self.assertEqual(rules.servo_name_figures("8.4V Dual Servo E-Z BEC"), {})
        self.assertEqual(rules.servo_name_figures("Servo Supports 8.4V/12.5KG 8.4V/8.5KG"), {})
        self.assertEqual(rules.servo_name_figures("V4 Monster Truck Assembled Front Axle with 130kg Servos"), {})
        self.assertEqual(rules.servo_name_figures("Servo 4.8-8.4V"), {})

    def test_gaps(self):
        self.assertEqual([f for f, _ in rules.servo_name_gaps(self.part())], ["torque_kgcm", "voltage"])
        self.assertEqual(rules.servo_name_gaps(self.part(torque_kgcm=11, voltage=8.4)), [])
        marked = self.part(torque_kgcm=11, voltage=8.4, unstated={"voltage": "https://x.example/p"})
        self.assertEqual([f for f, _ in rules.servo_name_gaps(marked)], ["voltage"])
        # a headline at another voltage: the name's torque is at an unknown voltage, not flagged
        self.assertEqual(rules.servo_name_gaps(self.part(voltage=6, speed_s=0.12)), [])
        self.assertEqual([f for f, _ in rules.servo_name_gaps(self.part(voltage=8.4))], ["torque_kgcm"])
        self.assertEqual(rules.servo_name_gaps(self.part(category="servo-horn")), [])


class BrandResearchWording(unittest.TestCase):
    """brand-notes-research-wording: how a fact was found, in a brand's description."""

    def test_research_is_flagged(self):
        for notes in ["Country is the best-supported value.", "Status dormant: the news found is from 2014-2017 only.",
                      "No site of the maker's own was found.", "Records are from rcMart's listings (a Hong Kong dealer).",
                      "Website: www.alpha-rc.com, named in RUDDOG's GPSR line.", "Based in Denver, Colorado (its site footer).",
                      "Founded in 2013 (its About page).", "Country CN from the maker's address.", "A sister brand of brand/smj.",
                      "Parts are keyed by the store's product handle.", "The site links the archived copy of its home page."]:
            self.assertTrue(rules.brand_research_wording(notes), notes)

    def test_descriptions_pass(self):
        for notes in [None, "Based in Taichung, Taiwan. Not InTech Engine, the Italian maker of nitro engines.",
                      "Micro crawler parts for 1/24 competition crawling. Prints no item numbers.",
                      "1080RC (France) announced on 2026-03-31 that it had acquired the brand.",
                      "Founded in 1994 in a workshop in Istanbul, Turkey; closed on 13 June 2016.",
                      "It shares its site with T2M, a French RC company.", "Part numbers are the SKUs of WPL's own store."]:
            self.assertEqual(rules.brand_research_wording(notes), [], notes)


class RecordNotes(unittest.TestCase):
    def test_research_wording_is_found(self):
        for notes in ["Name read from the words of a shop's product address (its sitemap gives no title for it).",
                      "Scale from the maker's list; the car has no page of the maker in the cache.", "Power from the cover (doc/kyosho/x-m)",
                      "Merged from part/kyosho/MBO11 (owner decision 2026-11-06).", "Name read from a parts list; the OCR engines agree",
                      "Colour read from the maker's product photo.", "Contents not recorded: the description lists no sizes."]:
            self.assertTrue(rules.record_research_wording(notes), notes)

    def test_visitor_notes_pass(self):
        for notes in [None, "Name read by OCR from a scanned Amewi manual; verify before relying on exact wording",
                      "Colour options: Burnt Blue, Stealth Black.", "The name may differ from the maker's.",
                      "Body set MZC15 as listed in the data table of the parts list", "Soft tyre inserts for 1/10 RC crawlers",
                      "Known from spare parts only (no car release yet): named by 3 parts, first part/a/1 (source doc/a/store)."]:
            self.assertEqual(rules.record_research_wording(notes), [], notes)


class ScaleWithoutSlash(unittest.TestCase):
    def test_a_lost_slash_is_found(self):
        for name in ["Clear body set for 1 10 rc drift", "Turnbuckles for 1 24 1 28 rc car", "ESC for 1_10 Car", "Brushless 1 10th Scale ESC"]:
            self.assertTrue(rules.SPACED_SCALE.search(name), name)

    def test_other_numbers_pass(self):
        for name in ["Clear body for 1/10 rc drift", "Adj offset 0 5 0 5 1 5 2 5", "1 9 inch tires for rc crawler", "BHC-1 1/14 2WD Buggy",
                     "Inserts for 1 9 crawler tires", "HS-1 18th Crawler Body", "Gearbox Supplement 1 16 2025"]:
            self.assertFalse(rules.SPACED_SCALE.search(name), name)


class PlugSpecs(unittest.TestCase):
    """spec-unlinked: the connector specs a part's plug fields stand for."""

    def test_plug_fields_name_their_spec(self):
        self.assertEqual(rules.plug_specs({"connector": "P5"}), {"spec/connector/p5"})
        self.assertEqual(rules.plug_specs({"connectors": ["JST-RCY", "XT60"]}), {"spec/connector/jst-rcy", "spec/connector/xt60"})
        self.assertEqual(rules.plug_specs({"receiver_connector": "JR/Futaba"}),
                         {"spec/connector/servo-jr", "spec/connector/servo-futaba"})

    def test_balance_lead_follows_the_cells(self):
        self.assertEqual(rules.plug_specs({"balance_connector": "JST-XH", "cells": 3}), {"spec/connector/jst-xh-4"})
        for part in ({"balance_connector": "JST-XH"}, {"balance_connector": "JST-XH", "cells": 1},
                     {"balance_connector": "JST-XHR", "cells": 3}, {"cells": 3}, {"connector": "no such plug"}):
            self.assertEqual(rules.plug_specs(part), set(), part)


if __name__ == "__main__":
    unittest.main()
