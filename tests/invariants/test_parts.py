"""Parts: names and categories (the data-only checks of the daily audit, under their audit names)."""
import collections, itertools, json, os, re, tomllib

from snapshot import RC
from rules import (BATTERY_PACK, has_maker_page, is_aircraft_part, item_scales_contradict, kit_words, part_scales_contradict,
                   PLUG_FIELDS, plug_specs, scale_divisor, scaled_name_scales, servo_name_gaps, small_line, stated_part_scales, spec_dump_problem,
                   SPEC_RADIO_UNITS, led_by_own_number, tamiya_maker_linked, twin_class, twin_pairs, two_fit_types, unbalanced)


def test_name_unbalanced_bracket(ratchet, db):
    """A part name whose brackets do not pair up was cut inside a bracket: restore the full name from the maker's
    source (its count goes to pack_qty). A name the maker prints unbalanced is kept (name_source manufacturer or
    manual, and notes saying "kept as printed by the maker")."""
    rows = db.execute("""SELECT id, json_extract(data, '$.name') FROM records WHERE kind = 'part'
        AND json_extract(data, '$.name') REGEXP '[()（）]'
        AND NOT (json_extract(data, '$.name_source') IN ('manufacturer', 'manual')
          AND instr(coalesce(json_extract(data, '$.notes'), ''), 'kept as printed by the maker') > 0)""")
    ratchet("name-unbalanced-bracket", [(pid, f"name {name!r}") for pid, name in rows if unbalanced(name)])


def test_part_name_led_by_number_suffix(hard, db):
    """A Kyosho part's name does not start with the end of another part's number ("01 Shock Cap" as the name of IFW140
    while IFW140-01 exists): Kyosho prints the suffix on a second line under the number, and the name is the
    sub-item's. Name the part from Kyosho's page or list, or retire it into the sub-items the list prints."""
    rows = db.execute("""SELECT id, json_extract(data, '$.number'), json_extract(data, '$.name') FROM records
        WHERE kind = 'part' AND id LIKE 'part/kyosho/%'""").fetchall()
    numbers = {number for _, number, _ in rows}
    out = []
    for pid, number, name in rows:
        m = re.match(r"(\d{1,3}[A-Z]{0,2})\s+\D", name or "")
        if m and f"{number}-{m[1]}" in numbers:
            out.append((pid, f"name {name!r} belongs to {number}-{m[1]}"))
    hard(out, name="part-name-led-by-number-suffix")


def test_part_name_own_number(hard, db):
    """A part's name does not start with the part's own number ("02107 Clutch bell" of 004-02107): the site prints the
    number beside the name. Held for the makers whose sites print it there; for others the number can be the model name."""
    rows = db.execute("""SELECT id, json_extract(data, '$.number'), json_extract(data, '$.name') FROM records
        WHERE kind = 'part'""").fetchall()
    hard([(pid, f"name {name!r}") for pid, number, name in rows if led_by_own_number(pid.split("/")[1], number or "", name)],
         name="part-name-own-number")


def test_part_notes_spec_dump(hard, db):
    """A part's notes hold no spec dump: three or more "Label: value" clauses, or a clause that only repeats a field
    the part has ("Weight: 39.9 g" where weight_g = 39.9). What a field holds is a field; the rest is on the maker's
    page the part links (owner, 2026-11-24). Parts with no maker page keep their text; transmitters, receivers and
    sets are read by hobbydex-tools tools/data/linkers/radio_specs.toml. Fix: extend
    tools/data/linkers/spec_text.toml (a head, a read, a repeat), never copy spec text into notes."""
    rows = db.execute("""SELECT id, data FROM records WHERE kind = 'part' AND json_extract(data, '$.notes') REGEXP '[:：]|\\d'""")
    out = []
    for pid, data in rows:
        d = json.loads(data)
        if d.get("category") == "radio" and d.get("radio_unit") in SPEC_RADIO_UNITS or not has_maker_page(d.get("links")):
            continue
        why = spec_dump_problem(d.get("notes"), d)
        if why:
            out.append((pid, why))
    hard(out, name="part-notes-spec-dump")


def test_bearing_rebuild_kit(ratchet):
    """A part in category bearing is a bearing, not a rebuild or service kit (a set of parts)."""
    ratchet("bearing-rebuild-kit", """SELECT id AS record, 'bearing named ' || json_extract(data, '$.name') AS problem
        FROM records WHERE kind = 'part' AND json_extract(data, '$.category') = 'bearing'
          AND json_extract(data, '$.name') REGEXP '(?i)\\b(rebuild|service|overhaul|repair)\\b'""")


def test_part_category_fallback(ratchet):
    """Parts with no category: the fallback (misc with category_source fallback) that no classifier rule or maker
    source places. Misc itself is a category and never counts (owner 2026-11-18). Blocking: a change that adds
    fallback parts fails; extend the classifier rules (hobbydex-tools tools/data/classify_parts.toml) for the names
    listed, never write a guessed category."""
    ratchet("part-category-fallback", """SELECT id AS record,
          'no category (fallback): ' || coalesce(json_extract(data, '$.name'), '(no name)') AS problem FROM records
        WHERE kind = 'part' AND json_extract(data, '$.category_source') = 'fallback'""")


def test_part_named_by_number(ratchet):
    """Parts whose name is their item number: the name comes from the maker's parts list. Reported, not blocking:
    importers add parts a manual names by number only (code as name)."""
    ratchet("part-named-by-number", """SELECT id AS record, 'named by its number' AS problem FROM records
        WHERE kind = 'part' AND json_extract(data, '$.name') = json_extract(data, '$.number')
          AND json_type(data, '$.name') = json_type(data, '$.number')""", blocking=False)


def test_part_ocr_number_only(ratchet):
    """Parts whose only evidence is an OCR read of their number: named by the number (name_source ocr, or the note
    "Named by its number only"), one document, and no link, barcode, web sighting or fits row of another source. Such a
    number may be lettering inside a drawing or a misread (Kyosho's "OT227 2900098" on a pictured belt became C0227);
    an importer takes a new number only from a printed list row (a name or a count beside it). Each one left was checked
    against a lossless crop of its page by the vision model (2026-11-18); a new one is a fault of the importer."""
    ratchet("part-ocr-number-only", """SELECT id AS record, 'number read by OCR only, from ' ||
            json_extract(data, '$.documents[0]') AS problem FROM records
        WHERE kind = 'part' AND json_extract(data, '$.name') = json_extract(data, '$.number')
          AND (json_extract(data, '$.name_source') = 'ocr'
               OR coalesce(json_extract(data, '$.notes'), '') LIKE 'Named by its number only%')
          AND json_array_length(json_extract(data, '$.documents')) = 1
          AND json_extract(data, '$.links') IS NULL AND json_extract(data, '$.gtin') IS NULL
          AND coalesce(json_extract(data, '$.seen_by_source'), '') NOT LIKE 'http%'
          AND NOT EXISTS (SELECT 1 FROM json_each(json_extract(data, '$.fits')) f
                          WHERE json_extract(f.value, '$.source') IS NOT json_extract(data, '$.documents[0]'))""")


def test_part_named_by_hardware_code(ratchet):
    """Parts whose only name is a bearing code with a seal suffix (MR106RS, R168-2RS) or a metric screw size (M3X8) in
    their number: the size the code stands for names them (name_source "spec", tools/name_hardware_codes.py in
    hobbydex-tools). The ones left are codes that read two ways or contradict their pack; the count may only fall."""
    ratchet("part-named-by-hardware-code", r"""SELECT id AS record, 'named by a hardware code only' AS problem FROM records
        WHERE kind = 'part' AND json_extract(data, '$.name') = json_extract(data, '$.number')
          AND json_type(data, '$.name') = 'text'
          AND json_extract(data, '$.number') REGEXP '(?i)^(?:[A-Z]{1,3}-?)?(?:F|MF|MR|R)?\d{2,4}-?(?:ZZ|2RS|RS|RZ)(?:-\w+)?$|M\d(?:[.-]\d)?X\d{1,2}$'""")


def test_spec_name_links_spec(hard):
    """A part named from a standard size (name_source "spec") links the generic spec of that size in equivalent_to."""
    hard("""SELECT id AS record, 'named from a spec but links no spec' AS problem FROM records
        WHERE kind = 'part' AND json_extract(data, '$.name_source') = 'spec'
          AND NOT EXISTS (SELECT 1 FROM json_each(data, '$.equivalent_to') e WHERE json_extract(e.value, '$.spec') IS NOT NULL)""")


def test_part_no_car_link(ratchet, db):
    """Parts of a car-specific category with no fits row and no release that contains them: the linking queue (a fits
    row, or the release that contains it). Parts of any-car categories (any_car in data/categories), universal parts
    and aircraft parts are left out. Reported, not blocking: importers add parts before their cars are linked."""
    any_car = {i.split("/")[-1] for (i,) in db.execute("""SELECT id FROM records WHERE kind = 'category'
        AND truthy(json_extract(data, '$.any_car'))""")}
    in_box = {p for (p,) in db.execute("SELECT DISTINCT json_extract(row, '$.part') FROM list_rows WHERE field = 'contains'")}
    rows = []
    for pid, brand, number, cat, universal, applies in db.execute("""SELECT id, json_extract(data, '$.brand'),
            json_extract(data, '$.number'), json_extract(data, '$.category'), json_type(data, '$.universal'),
            truthy(json_extract(data, '$.applies_to')) FROM records WHERE kind = 'part'
            AND NOT truthy(json_extract(data, '$.fits')) AND truthy(json_extract(data, '$.category'))"""):
        if pid in in_box or universal == "true" or (cat in any_car and not applies) or is_aircraft_part(brand, number):
            continue
        rows.append((pid, f"{cat}: no fits row, in no release"))
    ratchet("part-no-car-link", rows, blocking=False)


def test_fits_kit_no_release(ratchet):
    """A fits row names a kit that has releases (a family kit, family = true, owes none): add the kit's release, or
    remove the row. Reported, not blocking: parts importers name parts-only kits before their releases are added."""
    ratchet("fits-kit-no-release", """SELECT l.owner AS record, 'fits ' || k.id || ', which has no release' AS problem
        FROM list_rows l JOIN records k ON k.id = json_extract(l.row, '$.kit') AND k.kind = 'kit'
        WHERE l.field = 'fits' AND NOT truthy(json_extract(k.data, '$.family'))
          AND k.id NOT IN (SELECT json_extract(data, '$.kit') FROM records WHERE kind = 'release'
            AND json_extract(data, '$.kit') IS NOT NULL)""", blocking=False)


def test_fits_scale_contradicts_kit(ratchet, db):
    """A fits row whose listing names the car at another scale than the kit's: the part's applies_to or the row's
    notes state a scale for every car they list and none is the kit's ("1/18 Ruckus 4WD" fitted to the 1/10 Ruckus
    4WD); or the part's name, applies_to or notes put a scale right before the name of a kit that states none, while
    the brand holds a kit of that scale and that name ("1/16 Mini Slash" fitted to the Mini Slash 4X4, not the 1/16
    Slash). Move the row to the kit of the listed scale (the importer's car alias), or remove it; a fit the maker itself
    states on that kit carries cross_scale = true."""
    kits = {kid: (json.loads(d) if d else {}) for kid, d in db.execute("SELECT id, data FROM records WHERE kind = 'kit'")}
    brand_names = {bid: (json.loads(d) or {}).get("name", "") for bid, d in db.execute(
        "SELECT id, data FROM records WHERE kind = 'brand'")}
    scaled = collections.defaultdict(list)   # brand -> [(kit id, scale, name words)]
    for kid, k in kits.items():
        if k.get("scale") and kit_words(k.get("name")):
            scaled[k.get("brand")].append((kid, k["scale"], kit_words(k.get("name"))))
    rows = []
    for pid, name, applies, row in db.execute("""SELECT r.id, json_extract(r.data, '$.name'),
            json_extract(r.data, '$.applies_to'), l.row FROM list_rows l JOIN records r ON r.id = l.owner
            WHERE l.field = 'fits' AND r.kind = 'part'"""):
        row = json.loads(row)
        k = kits.get(row.get("kit"))
        if not k:
            continue
        if row.get("cross_scale") is True:   # the maker states the fit at the kit's scale
            continue
        notes = row.get("notes") or ""
        listed = " ; ".join(x for x in (applies if isinstance(applies, str) else "", notes) if x)
        if k.get("scale"):
            if item_scales_contradict(applies if isinstance(applies, str) else "", k["scale"]) or (
                    item_scales_contradict(notes, k["scale"])):
                rows.append((pid, f"fits {row['kit']} ({k['scale']}), listed as {listed!r}"))
            continue
        text = (name or "") + " ; " + listed
        at = scaled_name_scales(text, k.get("name"), brand_names.get(k.get("brand"), ""))
        other = [kid for kid, sc, words in scaled.get(k.get("brand"), [])
                 if sc in at and words <= kit_words(k.get("name")) and kid != row["kit"]]
        if other:
            rows.append((pid, f"fits {row['kit']} (no scale), listed at {'/'.join(sorted(at))}: {other[0]}"))
    ratchet("fits-scale-contradicts-kit", rows)


def _fits_with_kit_scale(db):
    """(part id, part, fits row, kit scale) of every fits row whose kit states a scale."""
    kit_scale = {kid: s for kid, s in db.execute(
        "SELECT id, json_extract(data, '$.scale') FROM records WHERE kind = 'kit' AND json_extract(data, '$.scale') IS NOT NULL")}
    for pid, data, row in db.execute("""SELECT r.id, r.data, l.row FROM list_rows l JOIN records r ON r.id = l.owner
            WHERE l.field = 'fits' AND r.kind = 'part'"""):
        row = json.loads(row)
        if row.get("kit") in kit_scale:
            yield pid, json.loads(data), row, kit_scale[row["kit"]]


def test_fits_one_type(hard, db):
    """A part fits a car in one way: two `fits` rows on one kit for the same cars (or with no cars named) and with
    different types (`direct` and `replaces`) contradict each other. Keep the row of the car's own paper: an ordinary
    part of its box, drawing or parts list is `direct`, an option or an upgrade is `replaces`."""
    hard([(pid, f"fits {kit} as {' and as '.join(types)}") for pid, data in db.execute("""SELECT id, data FROM records
            WHERE kind = 'part' AND json_array_length(data, '$.fits') > 1""") for kit, types in two_fit_types(json.loads(data))])


def test_fits_small_line_to_large_kit(hard, db):
    """A part of a small-scale line (its number: Kyosho MZ and MD are Mini-Z, DN is dNaNo; or its name says Mini-Z or
    dNaNo) fits a kit of a larger scale than the line has (a Mini-Z body fitted to a 1/10 kit by its car's name). Move
    the row to the line's kit or remove it; a part made for any car (oil, tools) is not bound to its line."""
    rows = []
    for pid, p, row, scale in _fits_with_kit_scale(db):
        line = small_line(p.get("brand"), p.get("number"), p.get("name"), p.get("category"))
        d = scale_divisor(scale)
        if line and d and d < line[1]:
            rows.append((pid, f"{line[0]} part fits {row['kit']} ({scale}), source {row.get('source', '-')}"))
    hard(rows)


def test_fits_part_scale_contradicts_kit(ratchet, db):
    """A part that states its scale (scale or scales, else the one scale its name states: "1/10 Atlas - GRILLE") fits a kit of another size class (1/18 against 1/10; 1/10 and
    1/12 or 1/24 and 1/27 share parts and pass): the fits row names the wrong kit, or the part's scale is wrong. Fix the
    side the maker's page contradicts; a fit the maker itself states across sizes carries cross_scale = true."""
    rows = []
    for pid, p, row, scale in _fits_with_kit_scale(db):
        if row.get("cross_scale") is True:
            continue
        stated = stated_part_scales(p)
        if part_scales_contradict(stated, scale):
            rows.append((pid, f"part {', '.join(stated)} fits {row['kit']} ({scale}), source {row.get('source', '-')}"))
    ratchet("fits-part-scale-contradicts-kit", rows)


def test_spec_unlinked(ratchet, db):
    """Every spec is used by a part: by a link (equivalent_to, includes or protocols), or, for a connector, by a plug
    field, which the site links to the plug's spec (docs/schema.md; rules.plug_specs)."""
    used = {s for (s,) in db.execute("""
          SELECT json_extract(j.value, '$.spec') FROM records r, json_each(r.data, '$.equivalent_to') j
            WHERE r.kind = 'part' AND json_type(r.data, '$.equivalent_to') = 'array' AND j.type = 'object'
          UNION SELECT json_extract(row, '$.spec') FROM list_rows WHERE field = 'includes' AND json_type(row) = 'object'
          UNION SELECT j.value FROM records r, json_each(r.data, '$.protocols') j
            WHERE r.kind = 'part' AND json_type(r.data, '$.protocols') = 'array' AND j.type = 'text'""")}
    plugs = " OR ".join(f"json_type(data, '$.{f}') IS NOT NULL" for f in PLUG_FIELDS)
    for (data,) in db.execute(f"SELECT data FROM records WHERE kind = 'part' AND ({plugs})"):
        used |= plug_specs(json.loads(data))
    ratchet("spec-unlinked", [(s, "no part uses it") for (s,) in db.execute("SELECT id FROM records WHERE kind = 'spec' ORDER BY id")
                              if s not in used])


def _tamiya_parts(db):
    for pid, number, name_source, links in db.execute("""SELECT id, json_extract(data, '$.number'),
            json_extract(data, '$.name_source'), json_extract(data, '$.links') FROM records
            WHERE kind = 'part' AND json_extract(data, '$.brand') = 'brand/tamiya'"""):
        yield pid, "" if number is None else str(number), name_source, json.loads(links) if links else []


def test_tamiya_spare_no_link(ratchet, db):
    """Tamiya 8-digit spares with no maker link (Tamiya USA's spare page, tamiya.de, or a capture of a gone tamiya.com
    page); a spare named by OCR of a manual is counted in tamiya-spare-label-only. Reported, not blocking."""
    ratchet("tamiya-spare-no-link", [(pid, "no maker link" + (" (dealer link only)" if any(l.get("kind") == "dealer" for l in links) else ""))
                                     for pid, num, src, links in _tamiya_parts(db)
                                     if re.fullmatch(r"\d{8}", num) and not tamiya_maker_linked(links) and src != "ocr"],
            blocking=False)


def test_tamiya_spare_label_only(ratchet, db):
    """Tamiya 8-digit spares named by OCR of a manual (a bag or parts-tree label) with no maker page: the maker sells
    no spare page for such a number (informational, not blocking)."""
    ratchet("tamiya-spare-label-only", [(pid, "named by OCR, no maker page") for pid, num, src, links in _tamiya_parts(db)
                                        if re.fullmatch(r"\d{8}", num) and not tamiya_maker_linked(links) and src == "ocr"],
            blocking=False)


def test_tamiya_item_no_link(ratchet, db):
    """Tamiya 5-digit item numbers with no maker product page and no dealer link: a maker link (tamiya.com page), a
    manual or a fan-site source. Reported, not blocking."""
    ratchet("tamiya-item-no-link", [(pid, "no maker link") for pid, num, src, links in _tamiya_parts(db)
                                    if re.fullmatch(r"\d{5}", num) and not tamiya_maker_linked(links)
                                    and not any(l.get("kind") == "dealer" for l in links)], blocking=False)


# the shop of one record gives another maker's record the same barcode; the maker's own number is not settled
SHOP_NUMBER_REVIEWED = {frozenset(("part/agama/7207", "part/agama/27207"))}


def shop_number_twins(parts):
    """[(id, id)] of the parts, of any brand, with one barcode whose numbers are equal, or equal but for a prefix
    (SEHREEFS07 and REEFS07, CSE010006506 and 010-0065-06). `parts`: (id, number, barcode) rows."""
    by_code = {}
    for pid, number, gtin in parts:
        by_code.setdefault(gtin, []).append((re.sub(r"[^A-Z0-9]", "", str(number).upper()), pid))
    out = []
    for rows in by_code.values():
        for (a, i), (b, j) in itertools.combinations(sorted(rows, key=lambda r: (len(r[0]), r)), 2):
            if a and b.endswith(a) and frozenset((i, j)) not in SHOP_NUMBER_REVIEWED:
                out.append((i, j))
    return out


def test_shop_number_twin(hard, db):
    """One part held twice: under the maker's number and under a shop's spelling of it (Horizon's SEH, CSE and ASC), or
    under two brands of one maker. The record of the maker's number stays, with the shop's number in `numbers` and the
    other id in `former_ids`. A barcode a maker uses for several numbers is no fault here."""
    rows = db.execute("""SELECT id, json_extract(data, '$.number'), json_extract(data, '$.gtin') FROM records
        WHERE kind = 'part' AND truthy(json_extract(data, '$.number')) AND truthy(json_extract(data, '$.gtin'))""").fetchall()
    assert shop_number_twins([("a", "SEHREEFS07", "1"), ("b", "REEFS07", "1"), ("c", "REEFS08", "1"), ("d", "REEFS07", "2")]) == [("b", "a")]
    hard([(j, f"the same part as {i}") for i, j in shop_number_twins(rows)], name="shop-number-twin")


def test_twin_parts(ratchet, db):
    """The same part number and name under two brands is shared only when the brands are related and each record
    cites its own brand's source (or one names the other in rebrand_of, or they state different measures). A copy
    (a record cites the other brand's site or document) moves to the brand that makes it; an unclear pair needs both
    brands' sources checked. Two different parts of unrelated brands whose numbers and names happen to match are listed
    in data/confirmed-distinct.toml [[pair]] with each maker's document."""
    with open(os.path.join(RC, "data", "confirmed-distinct.toml"), "rb") as f:
        distinct = {frozenset(p["parts"]) for p in tomllib.load(f).get("pair", [])}
    pairs = twin_pairs([{"id": i, "brand": b, "name": n, "number": num} for i, b, n, num in db.execute("""SELECT id,
        json_extract(data, '$.brand'), json_extract(data, '$.name'), json_extract(data, '$.number') FROM records
        WHERE kind = 'part' AND truthy(json_extract(data, '$.number')) AND json_type(data, '$.name') = 'text'""")])
    ids = sorted({x["id"] for pair in pairs for x in pair})
    full = {}
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        for rid, data in db.execute(f"SELECT id, data FROM records WHERE kind = 'part' AND id IN ({','.join('?' * len(chunk))})", chunk):
            full[rid] = json.loads(data)
    brands = {i: json.loads(d) for i, d in db.execute("SELECT id, data FROM records WHERE kind = 'brand'")}
    companies = {i: json.loads(d) for i, d in db.execute("SELECT id, data FROM records WHERE kind = 'company'")}
    docs = {i: {"brand": b} for i, b in db.execute("SELECT id, json_extract(data, '$.brand') FROM records WHERE kind = 'doc'")}
    rows = []
    for a, b in pairs:
        if frozenset((a["id"], b["id"])) in distinct:
            continue
        cls = twin_class(full[a["id"]], full[b["id"]], brands, companies, docs)
        if cls != "shared":
            rows += [(a["id"], f"{cls} twin of {b['id']}"), (b["id"], f"{cls} twin of {a['id']}")]
    ratchet("twin-parts", rows)



with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tamiya-number-twins.toml"), "rb") as _f:
    TAMIYA_TWINS = {frozenset(pair) for pair in tomllib.load(_f)["pairs"]}


def test_tamiya_number_twin(hard, db):
    """A Tamiya spare has one record: 9805629 and 19805629 are the number an older and a newer list print for it. Put the
    rows on the record that is held and the printed number in its `numbers` (hobbydex-tools: tools/tamiya_numbers.py).
    Two records of the very same number are the matter of numbers-used-twice.toml.
    The pairs held before 2026-12-27 are in tamiya-number-twins.toml; a pair that is gone leaves that list."""
    by_seven = collections.defaultdict(set)
    for (number,) in db.execute("""SELECT json_extract(data, '$.number') FROM records WHERE kind = 'part'
            AND id LIKE 'part/tamiya/%' AND json_extract(data, '$.number') REGEXP '^[01]?[0-9]{7}$'"""):
        by_seven[number[-7:]].add(number)
    pairs = {frozenset(p) for v in by_seven.values() for p in itertools.combinations(v, 2)}
    rows = []
    for pair in sorted(map(sorted, pairs - TAMIYA_TWINS)):
        rows += [(f"part/tamiya/{pair[0]}", f"the same number as {pair[1]}"), (f"part/tamiya/{pair[1]}", f"the same number as {pair[0]}")]
    rows += [(f"part/tamiya/{p[0]}", f"no longer beside {p[1]}: remove the row from tamiya-number-twins.toml")
             for p in sorted(map(sorted, TAMIYA_TWINS - pairs))]
    hard(rows, name="tamiya-number-twin")


def test_tamiya_number_blurred_eight(hard, db):
    """No Tamiya number begins 1960 or 1990: it is a 1980 number whose 8 was read as 6 or 9. Take the printed number."""
    hard([(pid, f"no Tamiya number begins {number[:4]}: look for 1980{number[4:]} on the card") for pid, number in db.execute(
        """SELECT id, json_extract(data, '$.number') FROM records WHERE kind = 'part' AND id LIKE 'part/tamiya/%'
           AND (json_extract(data, '$.number') LIKE '1960____' OR json_extract(data, '$.number') LIKE '1990____')""")],
        name="tamiya-number-blurred-eight")


with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "near-number-folds.toml"), "rb") as _f:
    NEAR_FOLDS = tomllib.load(_f)["folds"]

# names that every car's list has under a number of its own
COMMON_NAME = re.compile(
    r"(?i)^(?:(?:front|rear|upper|lower|left|right|main|inner|outer|\d+|[a-z]{1,2}) )*(?:[a-z]{1,2}\d? parts?|parts? [a-z]{1,2}|"
    r"body(?: (?:set|shell|parts))?|chassis(?: setting guide)?|deck|(?:screw|metal(?: parts)?|press(?: parts)?|gear|parts?|decal|"
    r"hardware) bag(?: [a-z])?|(?:masking )?(?:stickers?|decals?|seal)|instructions?(?: manual)?|(?:operation |instruction )?manual|"
    r"wheels?|ty?i?res?|screws?|shaft|spring|spacer|washer|gears?)$")


def near_number(a, b):
    """Two numbers of one length that differ in one or two places, not only in the first (Tamiya's leading 0 or 1)."""
    a, b = a.lower(), b.lower()
    return len(a) == len(b) and 1 <= sum(x != y for x, y in zip(a, b)) <= 2 and a[1:] != b[1:]


def common_name(name):
    return bool(COMMON_NAME.match(re.sub(r"\s*[(,].*$", "", name or "").strip()))


def test_near_number_fold(hard, db):
    """A number folded into a part (its former_ids, or replaced_by in retired.toml) one or two figures off is a misreading only
    when something other than the name shows it: every car has its own Body, H Parts, Screw Bag B and Instructions. Look at the
    page that prints the number: when it prints the fold's number, the two are different parts (data/confirmed-distinct.toml);
    when it prints the other one, say so in near-number-folds.toml. A number in the part's `numbers` is no misreading."""
    parts = {}
    folds = set()
    for pid, number, name, former, numbers in db.execute("""SELECT id, json_extract(data, '$.number'), json_extract(data, '$.name'),
            json_extract(data, '$.former_ids'), json_extract(data, '$.numbers') FROM records WHERE kind = 'part'"""):
        parts[pid] = (str(number or ""), name, json.loads(numbers or "[]"))
        folds |= {(old, pid) for old in json.loads(former or "[]")}
    with open(os.path.join(RC, "data", "retired.toml"), "rb") as fh:
        folds |= {(r["id"], r["replaced_by"]) for r in tomllib.load(fh).get("retired", []) if isinstance(r.get("replaced_by"), str)}
    rows, seen = [], set()
    for old, pid in sorted(folds):
        if pid not in parts or not old.startswith(pid.rsplit("/", 1)[0] + "/"):
            continue
        number, name, numbers = parts[pid]
        was = old.rsplit("/", 1)[1]
        if near_number(was, number) and common_name(name) and was not in numbers:
            seen.add(old)
            if not NEAR_FOLDS.get(old):
                rows.append((pid, f"{old} is folded into it by the name {name!r} alone: look at the page that prints it"))
    rows += [(old, "is no such fold any more: remove its row from near-number-folds.toml") for old in sorted(set(NEAR_FOLDS) - seen)]
    hard(rows, name="near-number-fold")


PAGE_STEM = re.compile(r"/([^/?#]+?)(?:\.(?:html?|php|aspx))?/?(?:[?#].*)?$")


def test_part_page_of_namesake(ratchet, db):
    """A part that links the page named after another item number of its brand (/products/G0447.html) and carries
    that item's name or barcode took the page's own item for its own (#3583: G0448 named and barcoded as G0447):
    take the name, category and barcode from the part's own row on the page. Two parts that one page sells as variants
    may share a name: a part whose own barcode, pack count or car (applies_to) differs from the other's is its own row
    (Kyosho IFW332-01B beside IFW332-01, Reve D DT-AS-012 2 pcs beside DT-AS-014 4 pcs)."""
    parts = db.execute("""SELECT id, json_extract(data, '$.brand'), upper(json_extract(data, '$.number')),
          json_extract(data, '$.name'), json_extract(data, '$.gtin'), json_extract(data, '$.pack_qty'),
          json_extract(data, '$.applies_to') FROM records
        WHERE kind = 'part' AND truthy(json_extract(data, '$.number'))""").fetchall()
    by_number = {(brand, num): (pid, name, gtin, pack, applies) for pid, brand, num, name, gtin, pack, applies in parts}
    own = {pid: (brand, name, gtin, pack, applies) for pid, brand, _, name, gtin, pack, applies in parts}
    def told_apart(a, b):
        return any(x is not None and y is not None and x != y for x, y in zip(a, b))
    rows = set()
    for pid, url in db.execute("SELECT owner, url FROM links WHERE owner_kind = 'part' AND url IS NOT NULL"):
        m = PAGE_STEM.search(url)
        if not m or pid not in own:
            continue
        brand, name, gtin, pack, applies = own[pid]
        other = by_number.get((brand, m.group(1).upper()))
        if not other or other[0] == pid:
            continue
        if name is not None and name == other[1] and not told_apart((gtin, pack, applies), other[2:]):
            rows.add((pid, f"named as {other[0]}, whose page it links ({url})"))
        elif gtin and gtin == other[2]:
            rows.add((pid, f"barcode of {other[0]}, whose page it links ({url})"))
    ratchet("part-page-of-namesake", sorted(rows))


# a part of category servo that is a servo itself (not a horn, saver, case, gear set or mount): the name says servo and
# no accessory word, or it states a figure (torque, speed or performance)
SERVO_ACCESSORY = re.compile(r"(?i)horn|saver|\barm\b|case|gear|mount|tape|holder|plate|bracket|cover|screw|extension|lead|"
                             r"cable|wire|protector|guard|stay|link|spacer|grommet|post|tester|programm|card|box|set\b|parts?\b|"
                             r"heat ?sink|cap\b|seal")


def _servos(db):
    rows = db.execute("""SELECT id, json_extract(data, '$.name'), json_extract(data, '$.torque_kgcm'),
          json_extract(data, '$.speed_s'), json_extract(data, '$.performance'), json_extract(data, '$.equivalent_to'),
          json_extract(data, '$.unstated')
        FROM records WHERE kind = 'part' AND json_extract(data, '$.category') = 'servo'""")
    out = []
    for pid, name, tq, sp, pf, eq, none in rows:
        none = json.loads(none) if none else {}   # facts the maker's page was read for and does not state
        pf = json.loads(pf) if pf else []
        figures = tq is not None or sp is not None or pf
        if figures or (re.search(r"(?i)\bservo\b", name or "") and not SERVO_ACCESSORY.search(name or "")):
            out.append((pid, name, "torque" in none or tq is not None or any("torque_kgcm" in r for r in pf),
                        "speed" in none or sp is not None or any("speed_s" in r for r in pf),
                        "size" in none or any(str(e.get("spec", "")).startswith("spec/servo/") for e in json.loads(eq or "[]"))))
    return out


def test_servo_no_speed(ratchet, db):
    """A servo with no speed (s/60 degrees) stated, top-level or in performance, and no `unstated` marker of it: read it from the maker's page
    (hobbydex-link run link_servo_pages.py, tools/servo_performance.py for a new page layout). Reported, not
    blocking: importers add servos from sources that state no figures."""
    ratchet("servo-no-speed", [(pid, f"no speed: {name}") for pid, name, _, sp, _ in _servos(db) if not sp], blocking=False)


def test_servo_no_torque(ratchet, db):
    """A servo with no torque (kg-cm) stated, top-level or in performance: as servo-no-speed."""
    ratchet("servo-no-torque", [(pid, f"no torque: {name}") for pid, name, tq, _, _ in _servos(db) if not tq], blocking=False)


def test_servo_no_size_spec(ratchet, db):
    """A servo linked to no spec/servo size spec: the maker states no size class, and its dimensions fit no size range
    or no spline is stated (hobbydex-link run link_servo_pages.py counts each reason)."""
    ratchet("servo-no-size-spec", [(pid, f"no size spec: {name}") for pid, name, _, _, spec in _servos(db) if not spec],
            blocking=False)


def test_servo_figure_out_of_range(hard):
    """A servo whose headline speed_s is not seconds per 60 degrees (0.005 to 2) or whose torque_kgcm is not kg-cm (0.05 to
    500; a 1.7 g micro servo has 0.075): a misread figure (".10 sec" read as 0, ".062 sec" as 2, ".07sec" as 7). Fix the reader (hobbydex-tools
    tools/horizon_specs.py, tools/servo_performance.py) and the value from the maker's page, as performance rows are
    checked by tools/validate.py."""
    hard("""SELECT id AS record, 'speed_s ' || coalesce(json_extract(data, '$.speed_s'), '-')
            || ', torque_kgcm ' || coalesce(json_extract(data, '$.torque_kgcm'), '-') AS problem FROM records
        WHERE kind = 'part' AND json_extract(data, '$.category') = 'servo'
          AND (json_extract(data, '$.speed_s') NOT BETWEEN 0.005 AND 2
               OR json_extract(data, '$.torque_kgcm') NOT BETWEEN 0.05 AND 500)""", "servo-figure-out-of-range")


def test_servo_case_oversize(hard):
    """A servo whose dimensions_mm has a side of 90 mm or more: no car servo case is that large (a 1/5-scale one is about
    66 x 30 x 58 mm), so it is the package size a shop lists as the product size (Horizon's 102 x 51 x 14 mm for a mini
    servo). The importer refuses such a size for a servo (hobbydex-tools tools/sources/rules/horizon-specs.tsv)."""
    hard("""SELECT id AS record, 'dimensions_mm ' || json_extract(data, '$.dimensions_mm') AS problem
        FROM records WHERE kind = 'part' AND json_extract(data, '$.category') = 'servo'
          AND EXISTS (SELECT 1 FROM json_each(json_extract(records.data, '$.dimensions_mm')) d WHERE d.value >= 90)""",
         "servo-case-oversize")


def test_servo_name_figure_missing(hard, db):
    """A servo whose name states its stall torque ("11kg", "21KG@7.4V") or rated voltage ("8.4v") has the figure:
    torque_kgcm and voltage where the name's figure joins the part's headline (no torque, speed or voltage yet, or the
    name states one the part has), and never the fact marked unstated (tests/invariants/rules.py servo_name_gaps). Fix:
    hobbydex-tools fills them from the name on every part write and in the daily derive's name fields step; extend
    its patterns and this rule together."""
    rows = db.execute("""SELECT id, data FROM records WHERE kind = 'part' AND json_extract(data, '$.category') = 'servo'
        AND json_extract(data, '$.name') REGEXP '(?i)\\d\\s?(kg|v)'""")
    out = []
    for pid, data in rows:
        p = json.loads(data)
        out += [(pid, f"{problem}: {p.get('name', '')}") for _, problem in servo_name_gaps(p)]
    hard(out, name="servo-name-figure-missing")


def test_battery_pack_material(hard, db):
    """A battery pack has no one material: "Carbon" in the name of an Orion pack is its series. A battery holder, strap
    or connector keeps the material its name states."""
    hard([(rid, f"material {mat!r} on the pack {name!r}") for rid, name, mat in db.execute(
        """SELECT id, json_extract(data, '$.name'), json_extract(data, '$.material') FROM records
        WHERE kind = 'part' AND json_extract(data, '$.category') = 'battery'
          AND truthy(json_extract(data, '$.material'))""") if BATTERY_PACK.search(name or "")], name="battery-pack-material")


def test_material_grade_model_year(hard):
    """A model year in a name ("XRAY XB2 2024 Body") is no aluminium alloy: the grade is 2024 only where the name gives
    the temper (2024-T3), which the grade then carries."""
    hard("""SELECT id AS record, 'material_grade 2024 from ' || json_extract(data, '$.name') AS problem
        FROM records WHERE kind = 'part' AND json_extract(data, '$.material_grade') = '2024'""", name="material-grade-model-year")


def test_part_weight_of_shared_page(hard):
    """Five or more parts of three or more categories link one page and have the same weight: the page is a list of
    products or the page of another product, and the weight is one row's of it (KO Propo's discontinued products: 312
    parts of 42 g, the page's counter weight). Take the weight off the parts whose own text or row does not state it,
    and keep the reader off the page (hobbydex-tools tools/data/linkers/name_values.toml list_page)."""
    hard("""WITH w AS (SELECT id, json_extract(data, '$.weight_g') AS g, json_extract(data, '$.category') AS cat
          FROM records WHERE kind = 'part' AND json_extract(data, '$.weight_g') IS NOT NULL),
        p AS (SELECT DISTINCT w.id, w.g, w.cat, l.nurl FROM w JOIN links l ON l.owner = w.id
          WHERE l.nurl IS NOT NULL AND coalesce(l.kind, '') != 'dealer'),
        s AS (SELECT nurl, g FROM p GROUP BY nurl, g HAVING count(*) >= 5 AND count(DISTINCT cat) >= 3)
        SELECT p.id AS record, 'weight_g ' || p.g || ' shared on ' || p.nurl AS problem
        FROM p JOIN s ON s.nurl = p.nurl AND s.g = p.g""", "part-weight-of-shared-page")
