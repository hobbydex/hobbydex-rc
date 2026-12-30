"""Releases: names, dates and categories (the data-only checks of the daily audit, under their audit names)."""
import collections, functools, glob, json, os, pathlib, re, tomllib

from rules import HW, LIVERY_MARKET_DAYS, MARKET_DAYS, complete_diff, edition_pair, market_bucket, is_body_set_doc, is_page_of_another_number, is_service_pack, norm_name, number_relation, same_product_record
from snapshot import RC


def test_date_marker_question(hard):
    """No *_doubt field on a release: the ? sits in the date column of a narrow table; shorten the reason into the
    release notes and confirm the date."""
    hard("""SELECT id AS record, 'has a *_doubt field' AS problem FROM records WHERE kind = 'release'
        AND (json_type(data, '$.year_doubt') IS NOT NULL OR json_type(data, '$.released_doubt') IS NOT NULL
          OR json_type(data, '$.announced_doubt') IS NOT NULL)""", name="date-marker-question")


def broken_numbers(root):
    """The release files under root whose `numbers` list goes on over the next line."""
    return [f for f in sorted(glob.glob(os.path.join(root, "data", "releases", "*", "*.toml")))
            if re.search(r"(?m)^numbers\s*=\s*\[[^\]\n]*$", pathlib.Path(f).read_text(encoding="utf-8"))]


def test_release_numbers_on_one_line(hard):
    """A release's `numbers` stand on one line: hobbydex-tools looks a number up in the files line by line (launch_leads.py)."""
    hard([("release/" + "/".join(f[:-len(".toml")].split(os.sep)[-2:]), "numbers goes on over more lines: write it on one") for f in broken_numbers(RC)])


def test_release_numbers_on_one_line_finds_a_broken_list(tmp_path):
    for name, text in {"a": 'numbers = ["1", "2"]\n', "b": 'numbers = [\n  "1",\n]\n', "c": 'numbers = ["1",\n  "2"]\n'}.items():
        (tmp_path / "data" / "releases" / "x").mkdir(parents=True, exist_ok=True)
        (tmp_path / "data" / "releases" / "x" / f"{name}.toml").write_text(text)
    assert [os.path.basename(f) for f in broken_numbers(str(tmp_path))] == ["b.toml", "c.toml"]


def test_duplicate_release_name(hard, db):
    """No two releases of one brand with the same name and the same item number: a duplicate (releases with distinct
    item numbers are distinct releases)."""
    groups = collections.defaultdict(list)
    for rid, brand, name, number in db.execute("""SELECT id, json_extract(data, '$.brand'), json_extract(data, '$.name'),
            json_extract(data, '$.number') FROM records WHERE kind = 'release'"""):
        if name and brand and isinstance(name, str):
            groups[(brand, " ".join(name.split()).casefold(), norm_name("" if number is None else str(number)))].append(rid)
    hard([(rid, "same name and number as " + ", ".join(i for i in g if i != rid))
          for g in groups.values() if len(g) > 1 for rid in g], name="duplicate-release-name")


TAMIYA_PART_NAME = re.compile(r"\b(shafts?|joints?|casings?|uprights?|(?:upper|lower) decks?|spacers?|stoppers?|wrench|turnbuckles?|bushings?"
                              r"|knuckles?|pinions?|stabilizers?|screws?|bearings?|springs?|stickers?|decals?)\b", re.I)


def test_tamiya_part_as_release(hard, db):
    """A Tamiya release is a car: a name that says shaft, joint, upright, deck, spacer or tool and names no chassis or
    kit is an option part (Tamiya's genres 206020 and 206030). Hold it under data/parts and retire the release onto it."""
    rows = [(rid, f"named as a part: {name}") for rid, name in db.execute("""SELECT id, json_extract(data, '$.name') FROM records
            WHERE kind = 'release' AND id LIKE 'release/tamiya/%'""")
            if TAMIYA_PART_NAME.search(name) and not re.search(r"\b(chassis|kit)\b", name, re.I)]
    hard(rows, name="tamiya-part-as-release")


def test_tamiya_car_as_part(hard):
    """A Tamiya item number is a car or a part, never both: no part stands beside a release of its number, also not by
    a row in data/release-twins.toml."""
    hard("""SELECT p.id AS record, 'the same number as ' || r.id AS problem FROM records p JOIN records r
        ON r.kind = 'release' AND r.id = 'release/tamiya/' || json_extract(p.data, '$.number')
        WHERE p.kind = 'part' AND p.id LIKE 'part/tamiya/%'""", name="tamiya-car-as-part")


def test_service_pack_in_box(ratchet, db):
    """No Traxxas service, rebuild or upgrade pack as a kit row of a release's contains: such a pack is not in the box
    (role option or listed)."""
    rows = db.execute("""SELECT l.owner, json_extract(l.row, '$.part'), json_extract(p.data, '$.name')
        FROM list_rows l JOIN records r ON r.id = l.owner AND r.kind = 'release'
        LEFT JOIN records p ON p.id = json_extract(l.row, '$.part')
        WHERE l.field = 'contains' AND json_extract(l.row, '$.role') = 'kit'
          AND json_extract(r.data, '$.brand') = 'brand/traxxas'""")
    ratchet("service-pack-in-box", [(rid, f"kit row {pid} is a service pack") for rid, pid, name in rows
                                    if is_service_pack(name if isinstance(name, str) else "")])


def test_body_manual_only(ratchet, db):
    """A release whose contents come only from a body-set manual while its kit has a kit manual: source the contents
    from the kit manual (or mark the body manual's parts as listed only)."""
    docs = {i: (k, t if isinstance(t, str) else "") for i, k, t in db.execute("""SELECT id, json_extract(data, '$.kind'),
        json_extract(data, '$.title') FROM records WHERE kind = 'doc'""")}

    def body(d):
        kind, title = docs.get(d, (None, ""))   # a truck's product page may name its body set too: no body-set manual
        return kind == "manual" and is_body_set_doc(title, d)

    srcs = collections.defaultdict(set)
    for owner, src in db.execute("""SELECT owner, json_extract(row, '$.source') FROM list_rows WHERE field = 'contains'
            AND truthy(json_extract(row, '$.source'))"""):
        srcs[owner].add(src)
    kit_of, rel_docs = {}, collections.defaultdict(list)
    for rid, kit in db.execute("SELECT id, json_extract(data, '$.kit') FROM records WHERE kind = 'release'"):
        kit_of[rid] = kit
    for owner, d in db.execute("""SELECT v.owner, v.value FROM list_values v JOIN records r ON r.id = v.owner
            AND r.kind = 'release' WHERE v.field = 'documents'"""):
        rel_docs[kit_of[owner]].append(d)
    rows = []
    for rid, ss in srcs.items():
        if rid not in kit_of or not all(body(s) for s in ss):
            continue
        if any(docs.get(d, (None,))[0] == "manual" and not body(d) for d in rel_docs.get(kit_of[rid], [])):
            rows.append((rid, "contents only from a body-set manual"))
    ratchet("body-manual-only", rows)


def test_copyright_year(hard):
    """No release year from a copyright line: a copyright line is an on-sale bound (seen_by, year precision), not a
    release year."""
    hard("""SELECT id AS record, 'year ' || json_extract(data, '$.year') || ' from a copyright line' AS problem
        FROM records WHERE kind = 'release' AND truthy(json_extract(data, '$.year'))
          AND NOT truthy(json_extract(data, '$.released'))
          AND json_extract(data, '$.notes') REGEXP '(?i)copyright|\\(c\\)|©'""", name="copyright-year")


def test_release_named_by_number(ratchet):
    """A release named only by its item number: give it the product name from the maker's page (a model code the
    maker's own page uses as the title is fine when sources.name holds that page)."""
    ratchet("release-named-by-number", """SELECT id AS record, 'named ' || json_extract(data, '$.name') AS problem
        FROM records WHERE kind = 'release' AND json_extract(data, '$.name') REGEXP '\\A[\\w-]*\\d[\\w-]*\\Z'
          AND (json_type(data, '$.number') IS NULL OR json_extract(data, '$.number') = json_extract(data, '$.name'))
          AND NOT truthy(json_extract(data, '$.sources.name'))""", blocking=False)


def test_release_no_date(ratchet):
    """Releases with no date at all (released, year, announced or a seen_by bound). Reported, not blocking: importers
    add releases a source names without a date."""
    ratchet("release-no-date", """SELECT id AS record, 'no date' AS problem FROM records WHERE kind = 'release'
        AND NOT truthy(json_extract(data, '$.released')) AND NOT truthy(json_extract(data, '$.year'))
        AND NOT truthy(json_extract(data, '$.announced')) AND NOT truthy(json_extract(data, '$.seen_by'))""",
            blocking=False)


def test_date_without_source(ratchet):
    """A release year or release date names its source (released_source: the page URL or its doc/ id); with none,
    the date goes (a printed manual date stays as seen_by)."""
    ratchet("date-without-source", """SELECT id AS record, 'year or released with no released_source' AS problem
        FROM records WHERE kind = 'release' AND (json_type(data, '$.year') IS NOT NULL
          OR truthy(json_extract(data, '$.released'))) AND NOT truthy(json_extract(data, '$.released_source'))""")


def test_announced_after_seen_by(hard):
    """No announced day later than the seen_by bound (on a release or a part): its source is wrong; remove announced
    and announced_source (the bound stays)."""
    hard("""SELECT id AS record, 'announced ' || a || ' after seen_by ' || b AS problem FROM (
          SELECT id, CAST(json_extract(data, '$.announced') AS TEXT) AS a, CAST(json_extract(data, '$.seen_by') AS TEXT) AS b
          FROM records WHERE kind IN ('release', 'part') AND truthy(json_extract(data, '$.announced'))
            AND truthy(json_extract(data, '$.seen_by')))
        WHERE substr(a, 1, length(b)) > b""", name="announced-after-seen-by")


def test_release_category_redundant(hard):
    """A release's category differs from its kit's: the same category is the kit's to state (remove it)."""
    hard("""SELECT r.id AS record, 'category ' || json_extract(r.data, '$.category') || ' is the kit''s' AS problem
        FROM records r JOIN records k ON k.id = json_extract(r.data, '$.kit') AND k.kind = 'kit'
        WHERE r.kind = 'release' AND truthy(json_extract(r.data, '$.category'))
          AND json_extract(r.data, '$.category') = json_extract(k.data, '$.category')""",
         name="release-category-redundant")


def test_depicts_no_model(hard):
    """A release that depicts a real vehicle names its model (depicts.model; make is optional)."""
    hard("""SELECT id AS record, 'depicts with no model' AS problem FROM records WHERE kind = 'release'
        AND truthy(json_extract(data, '$.depicts')) AND NOT truthy(json_extract(data, '$.depicts.model'))""",
         name="depicts-no-model")


def test_release_no_product_page(ratchet):
    """Releases with no maker product page: no product_page document and no link other than a fan site. Reported,
    not blocking: importers add releases a manual or catalogue names before their page is found."""
    ratchet("release-no-product-page", """SELECT r.id AS record, 'no product page' AS problem FROM records r
        WHERE r.kind = 'release'
          AND NOT EXISTS (SELECT 1 FROM list_values v JOIN docs d ON d.id = v.value
            WHERE v.owner = r.id AND v.field = 'documents' AND d.kind = 'product_page')
          AND NOT EXISTS (SELECT 1 FROM links l WHERE l.owner = r.id AND coalesce(l.kind, '') != 'fan-site')""",
            blocking=False)


def test_release_typed_other_cars(ratchet):
    """Releases typed car, the catch-all (no category on the release or its kit): the kit's type comes from the maker's
    product page or manual. Reported, not blocking: a kit with no source stays car."""
    ratchet("release-typed-other-cars", """SELECT r.id AS record, 'typed car (no category)' AS problem FROM records r
        LEFT JOIN records k ON k.id = json_extract(r.data, '$.kit') AND +k.kind = 'kit'
        WHERE r.kind = 'release' AND CASE WHEN truthy(json_extract(r.data, '$.category')) THEN json_extract(r.data, '$.category')
          WHEN truthy(json_extract(k.data, '$.category')) THEN json_extract(k.data, '$.category') ELSE 'car' END = 'car'""",
            blocking=False)


def test_release_no_contents(ratchet):
    """Releases with no contents yet: the release's parts list goes into contains (or a note that there is none).
    Reported, not blocking: importers add releases before their parts list is read."""
    ratchet("release-no-contents", """SELECT id AS record, 'no contents' AS problem FROM records
        WHERE kind = 'release' AND NOT truthy(json_extract(data, '$.contains'))""", blocking=False)


def test_announced_long_after_print(ratchet):
    """No announced day more than a year after the print of a manual, exploded view or parts list that lists only this
    release (a print that states only a year counts as its December): the date is of a later video or post, or the
    sheet is of an older car. Remove the date, or put the sheet on the car it belongs to."""
    months = "CAST(substr({0}, 1, 4) AS INTEGER) * 12 + CASE WHEN length({0}) >= 7 THEN CAST(substr({0}, 6, 2) AS INTEGER) ELSE 12 END"
    ratchet("announced-long-after-print", f"""SELECT r AS record, 'announced ' || a || ', ' || d || ' is printed ' || p AS problem FROM (
          SELECT rel.id AS r, doc.id AS d, CAST(json_extract(rel.data, '$.announced') AS TEXT) AS a,
            CAST(json_extract(doc.data, '$.printed') AS TEXT) AS p
          FROM records AS doc JOIN records AS rel ON rel.id = json_extract(doc.data, '$.releases[0]')
          WHERE doc.kind = 'doc' AND json_extract(doc.data, '$.kind') IN ('manual', 'exploded_view', 'part_list')
            AND truthy(json_extract(doc.data, '$.printed')) AND json_array_length(doc.data, '$.releases') = 1
            AND truthy(json_extract(rel.data, '$.announced')))
        WHERE {months.format('a')} - ({months.format('p')}) > 12 GROUP BY r""")


def test_announced_video_is_linked(hard, db):
    """A release dated by a YouTube video (announced_source) is listed by that video's document (kind video), so the
    site can embed it; a Short or a video that names the model only in hashtags dates nothing. A video whose document
    was retired as no longer public on YouTube keeps the day it dated (the maker published it then); it has no
    document to list it."""
    with open(os.path.join(RC, "data", "retired.toml"), "rb") as fh:
        pulled = {r["id"].rsplit("/youtube-", 1)[1] for r in tomllib.load(fh).get("retired", [])
                  if "/youtube-" in r["id"] and str(r.get("reason", "")).startswith("the video is no longer public")}
    def watch_id(url):
        m = re.search(r"[?&]v=([\w-]+)", str(url or ""))
        return m.group(1) if m and "youtube.com" in str(url) else None
    linked = collections.defaultdict(set)
    for url, rels in db.execute("""SELECT json_extract(data, '$.url'), json_extract(data, '$.releases') FROM records
            WHERE kind = 'doc' AND json_extract(data, '$.kind') = 'video' AND json_type(data, '$.releases') = 'array'"""):
        vid = watch_id(url)
        for rid in json.loads(rels) if vid else []:
            linked[rid].add(vid)
    rows = []
    for rid, src in db.execute("""SELECT id, json_extract(data, '$.announced_source') FROM records WHERE kind = 'release'
            AND truthy(json_extract(data, '$.announced'))"""):
        vid = watch_id(src)
        if vid and vid not in linked.get(rid, set()) and vid not in pulled:
            rows.append((rid, f"announced by video {vid}, which no video document lists"))
    hard(rows, name="announced-video-not-linked")


def test_release_two_gear_pitches(hard):
    """A release's box (kit rows) holds no two pinions, or two spurs, of different pitches: the release's own parts
    list says which one is in the box; the other is option or listed."""
    hard("""SELECT l.owner AS record, json_extract(p.data, '$.category') || ' pitches ' ||
          group_concat(DISTINCT json_extract(p.data, '$.pitch_dp')) AS problem
        FROM list_rows l JOIN records p ON p.id = json_extract(l.row, '$.part')
        WHERE l.field = 'contains' AND json_extract(l.row, '$.role') = 'kit'
          AND json_extract(p.data, '$.category') IN ('pinion', 'spur') AND truthy(json_extract(p.data, '$.pitch_dp'))
        GROUP BY l.owner, json_extract(p.data, '$.category')
        HAVING count(DISTINCT json_extract(p.data, '$.pitch_dp')) > 1""", name="release-two-gear-pitches")


def test_too_many_diffs(ratchet, db):
    """A release's box holds at most three complete differential assemblies (each kit row counted with its qty): the
    extra ones are spares or options, or the part is a case, gear or cup set."""
    n = collections.Counter()
    for owner, qty, cat, name in db.execute("""SELECT l.owner, json_extract(l.row, '$.qty'), json_extract(p.data, '$.category'),
            json_extract(p.data, '$.name') FROM list_rows l JOIN records p ON p.id = json_extract(l.row, '$.part')
            WHERE l.field = 'contains' AND json_extract(l.row, '$.role') = 'kit'
              AND json_extract(p.data, '$.category') = 'differential'"""):
        if complete_diff(cat, name):
            n[owner] += int(1 if qty is None else qty)
    ratchet("too-many-diffs", [(rid, f"{c} complete differentials in the box") for rid, c in n.items() if c > 3])


def test_kit_box_few_hardware(ratchet):
    """A kit release with a manual or exploded view holds at least 10 hardware rows (role kit or listed) in its
    contains: read the box's hardware from the manual. Reported, not blocking: contents are read over time."""
    hw = ", ".join(f"'{c}'" for c in HW)
    ratchet("kit-box-few-hardware", f"""WITH cand AS (SELECT DISTINCT r.id FROM records r
          JOIN list_values v ON v.owner = r.id AND v.field = 'documents' JOIN docs d ON d.id = v.value
          WHERE r.kind = 'release' AND json_extract(r.data, '$.kind') = 'kit' AND d.kind IN ('manual', 'exploded_view')),
        n AS (SELECT c.id, (SELECT count(*) FROM list_rows l JOIN records p ON p.id = json_extract(l.row, '$.part')
          WHERE l.owner = c.id AND l.field = 'contains' AND json_extract(l.row, '$.role') IN ('kit', 'listed')
            AND json_extract(p.data, '$.category') IN ({hw})) AS hw FROM cand c)
        SELECT id AS record, hw || ' hardware rows' AS problem FROM n WHERE hw < 10""", blocking=False)


def test_release_suffix_twin(hard, db):
    """No two releases of one brand whose item numbers differ only by a suffix (34902 / 34902D) and that name one
    product (the same barcode, or the same maker page and no other barcode): fold one into the other, or list the
    pair in data/confirmed-distinct.toml [[release_pair]] when the maker sells them apart."""
    with open(os.path.join(RC, "data", "confirmed-distinct.toml"), "rb") as f:
        reviewed = {frozenset(p["releases"]) for p in tomllib.load(f).get("release_pair", [])}
    groups = collections.defaultdict(list)
    for rid, brand, number, gtin, src in db.execute("""SELECT id, json_extract(data, '$.brand'), json_extract(data, '$.number'),
            json_extract(data, '$.gtin'), json_extract(data, '$.released_source') FROM records WHERE kind = 'release'
            AND truthy(json_extract(data, '$.brand')) AND truthy(json_extract(data, '$.number'))"""):
        groups[(brand, str(number)[:5])].append({"id": rid, "number": number, "gtin": gtin, "released_source": src})
    rows = []
    for g in groups.values():
        for i, a in enumerate(g):
            for b in g[i + 1:]:
                if (number_relation(a["number"], b["number"]) and same_product_record(a, b)
                        and frozenset((a["id"], b["id"])) not in reviewed):
                    rows += [(a["id"], f"one product with {b['id']}"), (b["id"], f"one product with {a['id']}")]
    hard(rows, name="release-suffix-twin")


def edition_pairs(db, unnumbered=False):
    """(a, b, why, bucket) of every pair of releases of one brand, kit, kind and scale that read as editions of one
    range by name and item number (rules.edition_pair), with how they came to market (rules.market_bucket). With
    unnumbered, releases with no item number too (colour pairs of two such releases)."""
    groups = collections.defaultdict(list)
    for rid, d in db.execute("""SELECT id, json_object('name', json_extract(data, '$.name'),
            'number', json_extract(data, '$.number'), 'range', json_extract(data, '$.range'), 'color', json_extract(data, '$.color'),
            'depicts', json_extract(data, '$.depicts'), 'year', json_extract(data, '$.year'),
            'released', json_extract(data, '$.released'), 'announced', json_extract(data, '$.announced'),
            'seen_by', json_extract(data, '$.seen_by'), 'supersedes', json_extract(data, '$.supersedes'),
            'related', json_extract(data, '$.related'), 'key', json_array(json_extract(data, '$.brand'),
              json_extract(data, '$.kit'), json_extract(data, '$.kind'), coalesce(json_extract(data, '$.scale'), '')))
            FROM records WHERE kind = 'release' AND truthy(json_extract(data, '$.kit'))
              AND (? OR truthy(json_extract(data, '$.number'))) AND json_type(data, '$.name') = 'text'""",
            (int(unnumbered),)):
        d = json.loads(d)
        d["id"] = rid
        for f in ("depicts", "related"):
            if isinstance(d.get(f), str):
                d[f] = json.loads(d[f])
        groups[tuple(d.pop("key"))].append(d)
    with open(os.path.join(RC, "data", "confirmed-distinct.toml"), "rb") as f:
        apart = {frozenset(p["releases"]) for p in tomllib.load(f).get("release_pair", [])}
    for g in groups.values():
        for i, a in enumerate(g):
            for b in g[i + 1:]:
                why = edition_pair(a, b)
                if why:
                    yield a, b, why, ("apart" if frozenset((a["id"], b["id"])) in apart else market_bucket(
                        a, b, LIVERY_MARKET_DAYS if why[0] == "livery" else MARKET_DAYS))


def test_release_editions_not_grouped(ratchet, db):
    """Colour, livery and named editions of one kit that came to market together share a `range`: releases of one
    brand, kit, kind and scale whose names differ only in a colour clause (also two with no item number), an "<X>
    Edition" or a race-number livery, with close item numbers and dates (month precision) at most 90 days apart (365 for race-number liveries). Start hobbydex-link run
    link_release_ranges.py for the brand, or give the pair one range. Re-releases (a reissue word, a rerelease-of or
    supersedes link) never count; pairs far apart in time are a person's call, not this check's."""
    found = collections.defaultdict(list)
    for a, b, why, bucket in edition_pairs(db, unnumbered=True):
        if bucket == "together" and not (a.get("range") and a.get("range") == b.get("range")):
            found[a["id"]].append(f"{why[0]} {why[1]!r} of {b['id']} ({why[2]!r})")
            found[b["id"]].append(f"{why[0]} {why[2]!r} of {a['id']} ({why[1]!r})")
    ratchet("release-editions-not-grouped", [(rid, "launched together, no shared range: " + "; ".join(ps[:3])
                                              + (f"; {len(ps) - 3} more" if len(ps) > 3 else ""))
                                             for rid, ps in sorted(found.items())])


def test_dormant_brand_released(hard):
    """No release with status released of a dormant brand whose own site no longer works (no website, or one with a
    website_archive) and that no other brand continues (continued_as): nobody sells it new, so it is discontinued
    (docs/schema.md, launched and ended). A release that a successor still sells names that shop's page in sources.status;
    a brand that sells again gets its status and website corrected."""
    hard("""SELECT r.id AS record, 'released, but ' || b.id || ' is dormant and its own site is gone: discontinued' AS problem
        FROM records r JOIN records b ON b.kind = 'brand' AND b.id = json_extract(r.data, '$.brand')
        WHERE r.kind = 'release' AND json_extract(r.data, '$.status') = 'released'
            AND json_extract(r.data, '$.sources.status') IS NULL
            AND json_extract(b.data, '$.status') = 'dormant' AND json_extract(b.data, '$.continued_as') IS NULL
            AND (json_extract(b.data, '$.website') IS NULL OR json_extract(b.data, '$.website_archive') IS NOT NULL)
        ORDER BY r.id""")


def test_release_editions_review(ratchet, db):
    """Releases that read as colours or editions of one kit by name and item number but did not come to market
    together (dates more than 90 days apart, 365 for race-number liveries, or a year only) and share no range: decide "same range" (give both
    the range) or "separate releases" (list the pair in data/confirmed-distinct.toml [[release_pair]] with the
    reason). Reported, not blocking: the linker never decides these."""
    found = collections.defaultdict(list)
    for a, b, why, bucket in edition_pairs(db):
        if bucket == "review" and not (a.get("range") and a.get("range") == b.get("range")):
            found[a["id"]].append(b["id"])
            found[b["id"]].append(a["id"])
    ratchet("release-editions-review", [(rid, "same range or separate releases? " + ", ".join(ps[:3])
                                         + (f" and {len(ps) - 3} more" if len(ps) > 3 else ""))
                                        for rid, ps in sorted(found.items())], blocking=False)


LISTING_PHRASE = re.compile(r"(?i)(?<![\w.])(?:HorizonHobby\.com Exclusive|HH\.com Exclusive|Online Exclusive|Limited Edition|Exclusive)!?(?![\w.])")


def test_variant_listing_phrase(hard, db):
    """No release name with a shop or marketing phrase ("Limited Edition", "HH.com Exclusive") that none of its
    sibling variants (one master number with T codes) on the same maker product page carry: the store's variant title, not the product's name. The
    importers take it off (hobbydex-tools names.drop_listing_phrases); a sold-only-there fact goes in the notes."""
    pages = {i for (i,) in db.execute("SELECT id FROM records WHERE kind = 'doc' AND json_extract(data, '$.kind') = 'product_page'")}
    names, stem = {}, {}
    for rid, n, num in db.execute("""SELECT id, json_extract(data, '$.name'), json_extract(data, '$.number') FROM records
            WHERE kind = 'release'"""):
        m = re.fullmatch(r"(.+\d)T\d", str(num or ""), re.I)   # a variant number: the master's number and a T code (ARA4437T3)
        if isinstance(n, str) and m:
            names[rid], stem[rid] = n, m.group(1).upper()
    on_page = collections.defaultdict(list)
    for owner, d in db.execute("SELECT owner, value FROM list_values WHERE field = 'documents'"):
        if d in pages and owner in names:
            on_page[(d, stem[owner])].append(owner)
    rows = []
    for (d, _), rids in on_page.items():
        if len(rids) < 2:
            continue
        for rid in rids:
            for m in LISTING_PHRASE.finditer(names[rid]):
                if not any(LISTING_PHRASE.search(names[o]) and m.group(0).lower().rstrip("!") in names[o].lower() for o in rids if o != rid):
                    rows.append((rid, f"name carries {m.group(0)!r}, which no other variant on {d} has"))
                    break
    hard(rows, name="variant-listing-phrase")


# words that name a brand besides its own name and slug: Team Losi Racing's titles say Losi or TLR for either brand
BRAND_ALIASES = {"brand/tlr": {"losi", "team losi"}, "brand/losi": {"tlr"}}
# a brand named as the maker of the radio the car is used with ("How To Bind the 1/10 Strike to your Spektrum
# Transmitter") is not whose car the video shows; {} is the brand's word (hobbydex-tools tools/video_brands.py, the same rule)
RADIO_OF = r" (?:to|with|using)(?: an?| the| your| any)? {}(?: [a-z0-9]+){{0,2}} (?:transmitter|receiver|radio|remote)s?(?= )"


def test_video_names_another_brand(hard, db):
    """A video document lists a release (it dates it or shows it) while its title names another brand that shares a
    YouTube channel with the release's brand (both brands' youtube lists name it) and not the release's own brand: Horizon's
    channel serves ARRMA and Duratrax, and ARRMA's Vendetta video was put on the 2005 Duratrax Vendetta. Remove the
    release from the document, and the date the video gave (the video dating in hobbydex-tools refuses such a title by
    the same rule, other_brand). A title names a brand by its name, its id or an @handle that starts with it; a brand
    named only as the maker of the radio (RADIO_OF) is not whose car it shows. A video
    the maker's product page embeds (the document's page) shows the release and passes, unless it dates it."""
    def norm(s):
        return " " + re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip() + " "
    words, channels = {}, {}
    for bid, data in db.execute("SELECT id, data FROM records WHERE kind = 'brand'"):
        d = json.loads(data)
        name, slug = norm(d.get("name")), norm(bid.split("/", 1)[1])
        words[bid] = {name, slug, " " + slug.replace(" ", "") + " "} | {f" {a} " for a in BRAND_ALIASES.get(bid, ())}
        yt = d.get("youtube") or []
        channels[bid] = {str(u).lower().rstrip("/") for u in (yt if isinstance(yt, list) else [yt])}
    mates = {b: {o for o in channels if o != b and channels[o] & channels[b]} for b in channels if channels[b]}
    brand_of, dated_by = {}, {}
    for rid, b, a, sb in db.execute("""SELECT id, json_extract(data, '$.brand'), json_extract(data, '$.announced_source'),
            json_extract(data, '$.seen_by_source') FROM records WHERE kind = 'release'"""):
        brand_of[rid], dated_by[rid] = b, {str(a or ""), str(sb or "")}
    rows = []
    for did, title, url, page, rels in db.execute("""SELECT id, json_extract(data, '$.title'), json_extract(data, '$.url'),
            json_extract(data, '$.page'), json_extract(data, '$.releases') FROM records
            WHERE kind = 'doc' AND json_extract(data, '$.kind') = 'video' AND json_type(data, '$.releases') = 'array'"""):
        handles = " ".join(re.findall(r"@(\w+)", title or ""))
        t = norm(re.sub(r"[#@]\w+", " ", title or ""))
        h = norm(handles)
        def names(b, but=None):
            return any(w in (re.sub(but.format(re.escape(w.strip())), " ", t) if but else t) for w in words[b]) or any(f" {w.strip()}" in h for w in words[b] if w.strip())
        for rid in json.loads(rels):
            own = brand_of.get(rid)
            if not own or own not in mates or names(own) or (page and url not in dated_by[rid]):
                continue
            other = sorted(b for b in mates[own] if names(b, RADIO_OF))
            if other:
                rows.append((rid, f"{did} {title!r} names {', '.join(other)}, not {own}"))
    hard(rows)


# the manual of a radio, receiver, ESC or charger, by its title, or by FlySky's codes in its title or id
COMPONENT_MANUAL = re.compile(r"(?i)\b(?:receiver|transmitter|radio(?: system)?|esc|gyro|telemetry)s?\s*-?\s*(?:user'?s?\s+|operating\s+)?"
                              r"(?:manual|instructions?|guide|quick start)|\b(?:fly-?sky|fs-[gr]\d)")
# Horizon Hobby's hyphen numbers came in 2023: TLR-1053 is not the TLR1053 of a 2011 manual
HORIZON_HYPHEN = re.compile(r"(?:ARA|AXI|DYN|ECX|LOS|PRO|SPM|TLR)-\d{3,5}(?!\d)", re.I)


def test_seen_by_from_a_component_manual(hard, db):
    """No release with a seen_by from the manual of a radio, receiver, ESC or charger: that manual dates its own product,
    not the car it came with. Take the car's own manual, press release or page."""
    title = {i: t for i, t in db.execute("SELECT id, json_extract(data, '$.title') FROM records WHERE kind = 'doc'")}
    hard([(rid, f"seen_by from {src} ({title.get(src)})") for rid, src in db.execute("""SELECT id,
              json_extract(data, '$.seen_by_source') FROM records WHERE kind = 'release'
              AND json_extract(data, '$.seen_by_source') LIKE 'doc/%'""")
          if COMPONENT_MANUAL.search(title.get(src) or "") or re.search(r"(?i)\b(?:flysky|fs-[gr]\d)", src)], name="seen-by-component-manual")


def test_seen_by_of_a_horizon_hyphen_number(hard, db):
    """No release or part with one of Horizon's hyphen numbers (TLR-1053, LOS-4138) seen before 2023: the source shows the
    older item whose number has the same letters and digits without the hyphen (TLR1053)."""
    hard([(rid, f"{num} seen by {sb} from {src}") for rid, num, sb, src in db.execute("""SELECT id, json_extract(data, '$.number'),
              CAST(json_extract(data, '$.seen_by') AS TEXT), json_extract(data, '$.seen_by_source') FROM records
              WHERE kind IN ('release', 'part') AND json_extract(data, '$.seen_by') < '2023'""")
          if HORIZON_HYPHEN.match(str(num or ""))], name="seen-by-horizon-hyphen")


MODEL_YEAR_TAG = re.compile(r"[A-Za-z0-9]['\u2019](\d\d)(?!\d)")   # X12'21


def test_video_of_another_model_year(hard, db):
    """A video whose title names one model year of a car (XRAY "X12'21 Exclusive Pre-Release") lists a release named
    for another one (X12'22, X12'23). Take the release off the video, and the video off the release: the video importer
    of hobbydex-tools does so on every run (import_brand_videos.not_meant)."""
    names = dict(db.execute("SELECT id, json_extract(data, '$.name') FROM records WHERE kind = 'release'"))
    rows = []
    for did, title, rels in db.execute("""SELECT id, json_extract(data, '$.title'), json_extract(data, '$.releases') FROM records
            WHERE kind = 'doc' AND json_extract(data, '$.kind') = 'video' AND json_type(data, '$.releases') = 'array'"""):
        want = set(MODEL_YEAR_TAG.findall(title or ""))
        for rid in json.loads(rels) if want else ():
            got = set(MODEL_YEAR_TAG.findall(names.get(rid) or ""))
            if got and not got & want:
                rows.append((did, f"{title!r} lists {rid} ({names[rid]})"))
    hard(rows, name="video-of-another-model-year")


def test_fan_page_of_a_longer_number(db, hard):
    """The RC Scrapyard page a release links or takes its year from is not the page of another item number:
    hpi-cup-racer-datsun-510-100595.htm is not a page of HPI 10059. The colour pages of a Thunder Tiger car are its own
    (rules.is_page_of_another_number)."""
    rows = db.execute("""SELECT r.id, json_extract(r.data, '$.number'), json_extract(r.data, '$.numbers'), json_extract(r.data, '$.brand'), t.value
        FROM records r, json_tree(r.data) t
        WHERE r.kind = 'release' AND t.type = 'text' AND t.value LIKE 'https://www.rcscrapyard.net/%'
          AND json_extract(r.data, '$.number') IS NOT NULL""")
    hard([(rid, "page of another number: " + url) for rid, number, numbers, brand, url in rows
          if is_page_of_another_number(url, number, json.loads(numbers or "[]"), brand)], name="fan-page-longer-number")


PAPERS = ("manual", "part_list", "exploded_view")
MODEL = re.compile(r"(?<![a-z0-9])[a-z]{1,4}[- ]?\d+(?:\.\d+)?[a-z0-9]*", re.I)
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "reviewed-papers.toml"), "rb") as _f:
    REVIEWED_PAPERS = {(r["document"], c) for r in tomllib.load(_f)["reviewed"] for c in r["releases"]}


def _key(text):
    return re.sub(r"[^a-z0-9]", "", text.lower())


COLOUR_TYPE = re.compile(r"([a-z]*\d{4,})t\d{1,2}")   # LOS03010T2, 34703T1: a colour of LOS03010, of 34703


def _model_number(number, suffix=""):
    """The number a maker's paper prints for all colours of a car: los03010 of LOS03010T2, 78086-4 of 78086-4-BLUE by the
    brand's `colour_suffix`; "" when it has none."""
    plain = re.sub(f"(?:{suffix})$", "", number) if suffix else number
    m = COLOUR_TYPE.fullmatch(_key(number))
    return _key(plain) if plain != number else m[1] if m else ""


def test_model_number():
    colour = "-[A-Z][A-Z0-9]{2,3}"
    assert _model_number("LOS03010T2") == "los03010" and _model_number("34703T1", "") == "34703"
    assert _model_number("78086-4-BLUE", colour) == "780864" == _model_number("78086-4-A51", colour)
    assert _model_number("78086-4", colour) == _model_number("78086-4-BLUE") == ""


def _models(text):
    """The model words of a name or title (RD2.0, YZ-4SF, B6.1), "TT-01 Type-E" read as TT-01E, RC10B6.1 as B6.1."""
    return {re.sub(r"^rc10(?=[a-z])", "", _key(m)) for m in MODEL.findall(re.sub(r"(?i)\s*type[- ]([a-z])\b", r"\1", text))}


def _paper_words(doc_id, doc):
    text = " ".join([doc.get("title") or "", os.path.splitext(doc.get("file") or "")[0].replace("_", " "),
                     re.sub(r"[-_]", " ", doc_id.rsplit("/", 1)[-1])])
    return {_key(w) for w in re.findall(r"[A-Za-z0-9-]+", text)}


def test_contents_of_another_car(ratchet, db):
    """A release whose contents come only from papers that name another car of its platform (by item number or model)
    and not this one: read the paper, then take the car's own, or list the paper in reviewed-papers.toml with what
    states that it covers the platform's cars. A paper that prints the number without the colour type (LOS03010 for
    LOS03010T1 and T2, 78086-4 for 78086-4-BLUE) names every colour. A wrong parts list is worse than none."""
    docs = {i: json.loads(d) for i, d in db.execute("SELECT id, data FROM records WHERE kind = 'doc'")}
    cars = {i: json.loads(d) for i, d in db.execute("SELECT id, data FROM records WHERE kind = 'release'")}
    sources, platform = collections.defaultdict(set), collections.defaultdict(list)
    for owner, src in db.execute("""SELECT DISTINCT owner, json_extract(row, '$.source') FROM list_rows
            WHERE field = 'contains' AND json_extract(row, '$.role') IN ('kit', 'listed')"""):
        sources[owner].add(src)
    suffix = dict(db.execute("SELECT id, json_extract(data, '$.colour_suffix') FROM records WHERE kind = 'brand'"))
    words = functools.cache(lambda d: _paper_words(d, docs[d]))
    models = functools.cache(lambda d: _models(docs[d].get("title") or ""))
    number = functools.cache(lambda r: _key(str(cars[r].get("number") or "")))
    named = functools.cache(lambda r: _models(cars[r].get("name") or ""))

    def names(d, r):
        n = number(r)
        base = _model_number(str(cars[r].get("number") or ""), suffix.get(cars[r].get("brand")) or "")
        return bool(base and base in words(d) or n and (n in words(d) or re.fullmatch(r"[a-z]+\d{4,}", n) and n.lstrip("abcdefghijklmnopqrstuvwxyz") in words(d) or len(n) >= 5 and any(w.startswith(n) for w in words(d)))
                    or models(d) & named(r))

    for r, car in cars.items():
        platform[car.get("kit")].append(r)
    rows = []
    for r, papers in sources.items():
        if r not in cars or any(d not in docs or docs[d].get("kind") not in PAPERS or (d, r) in REVIEWED_PAPERS
                                or names(d, r) for d in papers):
            continue
        printed, titled = set().union(*map(words, papers)), set().union(*map(models, papers))
        other = next((x for x in platform[cars[r].get("kit")] if x != r and (
            len(number(x)) >= 4 and number(x) in printed
            or named(r) and named(x) & titled - named(r)
            and not any(a.startswith(b) or b.startswith(a) for a in titled for b in named(r)))), None)
        if other:
            rows.append((r, f"contents only from {', '.join(sorted(papers))}, a paper of {other}"))
    ratchet("contents-of-another-car", rows)


def test_parts_list_without_rows(ratchet, db):
    """A release without contents whose own parts list is held and read: at least five parts of its platform cite the
    list (a fit or `documents`), so the rows were left behind. A list for the cars of several platforms (a price or
    option list of the brand, a compatibility table) does not say what one car holds and is no part of this."""
    ratchet("parts-list-without-rows", [(r, f"no contents, but {n} parts of its platform cite {doc}") for r, doc, n in db.execute("""
        WITH own AS (
            SELECT v.owner AS doc, r.id AS release, json_extract(r.data, '$.kit') AS kit, truthy(json_extract(r.data, '$.contains')) AS has
            FROM docs d JOIN list_values v ON v.owner = d.id AND v.field = 'releases' JOIN records r ON r.id = v.value
            WHERE d.kind = 'part_list'),
        one AS (SELECT doc, MIN(kit) AS kit FROM own GROUP BY doc HAVING COUNT(DISTINCT kit) = 1 AND MIN(has) = 0),
        cited AS (
            SELECT owner AS part, json_extract(row, '$.source') AS doc FROM list_rows WHERE field = 'fits'
            UNION SELECT v.owner, v.value FROM list_values v JOIN records p ON p.id = v.owner AND p.kind = 'part' WHERE v.field = 'documents'),
        fit AS (SELECT DISTINCT owner AS part, json_extract(row, '$.kit') AS kit FROM list_rows WHERE field = 'fits'),
        n AS (SELECT one.doc, COUNT(*) AS n FROM one JOIN cited ON cited.doc = one.doc
            JOIN fit ON fit.part = cited.part AND fit.kit = one.kit GROUP BY one.doc HAVING COUNT(*) >= 5)
        SELECT own.release, n.doc, n.n FROM n JOIN own ON own.doc = n.doc AND NOT own.has ORDER BY 1, 2""")])


# Numbers in the makers' own addresses, printed on nearly every manual, that are numbers of real parts too: the address
# and the platforms the part is for. A list, as the data holds no printed lines; "Portal drive" and OCR noise ("ME 51604")
# read like addresses too.
ADDRESS_NUMBERS = {
    "part/hpi/92610": ("Foothill Ranch, CA 92610", set()),
    "part/hpi/92618": ("Irvine, CA 92618", set()),
    "part/team-associated/92630": ("Lake Forest, CA 92630", {"rc10b7", "rc10b71", "rc10sc7", "rc10t7"}),
    "part/team-associated/21062": ("21062 Bake Parkway", {"rc18b", "rc18t"}),
    "part/traxxas/6250": ("6250 Traxxas Way", {"trx-4m"}),
}


def test_address_number_as_part(hard, db):
    """A line of the maker's address is no part of the car: the ZIP code of "Lake Forest, CA 92630" is also the number
    of the RC10B7.1's steering block arms, and stood on 18 other cars. Neither `contains` nor `fits` takes such a number
    outside the part's own platforms."""
    marks = ",".join("?" * len(ADDRESS_NUMBERS))
    held = db.execute(f"""SELECT l.owner, json_extract(l.row, '$.part'), json_extract(r.data, '$.kit') FROM list_rows l
        JOIN records r ON r.id = l.owner WHERE l.field = 'contains' AND json_extract(l.row, '$.part') IN ({marks})""",
                      list(ADDRESS_NUMBERS)).fetchall()
    held += db.execute(f"""SELECT owner, owner, json_extract(row, '$.kit') FROM list_rows
        WHERE field = 'fits' AND owner IN ({marks})""", list(ADDRESS_NUMBERS)).fetchall()
    hard([(owner, f"{part} on {kit}: the maker's address there is \"{ADDRESS_NUMBERS[part][0]}\"")
          for owner, part, kit in held if (kit or "").split("/")[-1] not in ADDRESS_NUMBERS[part][1]],
         name="address-number-as-part")


def test_miniz_body_as_release(hard):
    """Kyosho's MZ numbers (MZP, MZN, MZG, MZB...) are Mini-Z bodies and parts: "a spare body set and cannot be run".
    Such an item is held under data/parts/kyosho, never as a release."""
    hard("""SELECT id AS record, 'a Mini-Z body or part number: ' || json_extract(data, '$.number') AS problem FROM records
        WHERE kind = 'release' AND id LIKE 'release/kyosho/%' AND json_extract(data, '$.number') LIKE 'MZ%'""",
         name="miniz-body-as-release")


with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "misread-card-rows.toml"), "rb") as _f:
    MISREAD_ROWS = tomllib.load(_f)["rows"]


def test_misread_card_row(hard, db):
    """A contents row takes no number that was read wrongly on its paper (misread-card-rows.toml: the page was looked at
    and prints another number). Take the printed number; a part a car has under both numbers keeps the printed one."""
    prints = {(r["paper"], r["not"]): r for r in MISREAD_ROWS}
    rows = []
    for owner, paper, part in db.execute("""SELECT owner, json_extract(row, '$.source'), json_extract(row, '$.part')
            FROM list_rows WHERE field = 'contains'
            AND json_extract(row, '$.source') IN (SELECT value FROM json_each(?))""", (json.dumps(sorted({r["paper"] for r in MISREAD_ROWS})),)):
        r = prints.get((paper, part))
        if r:
            rows.append((owner, f"contains {part} from {paper}, whose page {r['page']} prints {r['prints']}"))
    hard(rows, name="misread-card-row")


def test_a_count_is_at_least_one(hard, db):
    """A contents row says how many of the part the car takes, or has no `qty`: a 0 says nothing. Leave `qty` out."""
    hard("""SELECT owner AS record, json_extract(row, '$.part') || ' has qty ' || json_extract(row, '$.qty') AS problem
        FROM list_rows WHERE field = 'contains' AND json_extract(row, '$.qty') < 1""", name="contents-count-zero")


ELECTRIC = re.compile(r"(?i)\d[a-z]*e\b|\belectric\b|\beco\b")
NITRO_STEP = re.compile(r"(?i)\(([^)]*\bnitro\b[^)]*)\)")


def test_nitro_step_on_an_electric_car(hard, db):
    """A manual for the nitro and the electric version marks the steps of one of them ("Step 1 (RC8T4 Nitro)"). Those
    steps are not the electric car's: no kit row of a release that its name (RC8T4e, Electric, ECO) or its `power`
    states as electric may name one. A mark that names the electric version too is fine."""
    rows = []
    for rid, name, power, part, step in db.execute("""
            SELECT r.id, json_extract(r.data, '$.name'), json_extract(r.data, '$.power'), json_extract(l.row, '$.part'), json_extract(l.row, '$.step')
            FROM list_rows l JOIN records r ON r.id = l.owner AND r.kind = 'release'
            WHERE l.field = 'contains' AND json_extract(l.row, '$.role') = 'kit' AND json_extract(l.row, '$.step') LIKE '%nitro%'"""):
        if power in ("brushed", "brushless") or power not in ("nitro", "gas") and ELECTRIC.search(name or "") or re.search(r"\d[a-z]*e\b", name or ""):
            other = [m for m in NITRO_STEP.findall(step) if not ELECTRIC.search(m)]
            if other:
                rows.append((rid, f"{part} comes from a step of the nitro car ({other[0]})"))
    hard(rows, name="nitro-step-on-electric-car")
