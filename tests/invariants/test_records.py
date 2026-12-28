"""Fields a record may not leave empty (NOT NULL), and the known gaps that may only shrink."""
import collections, datetime, json, os, re, tomllib

from rules import BANNED_HOSTS, LOCAL_PATH, SCRAP_IMG, TAMICO_OWNER_DOCS, ROW_RESEARCH, SPACED_SCALE, brand_research_wording, record_research_wording, walk_strings, without_own_website
from snapshot import RC


def test_part_has_category(hard):
    """Every part has a category (misc is one; a part no rule places has the fallback, counted by
    part-category-fallback)."""
    hard("""SELECT id AS record, 'no category' AS problem FROM records
        WHERE kind = 'part' AND coalesce(trim(json_extract(data, '$.category')), '') = ''""")


def test_part_has_number(hard):
    """Every part of a brand that prints item numbers has its number."""
    hard("""SELECT p.id AS record, 'no number' AS problem FROM records p
        LEFT JOIN records b ON b.id = json_extract(p.data, '$.brand')
        WHERE p.kind = 'part' AND json_extract(p.data, '$.number') IS NULL
          AND coalesce(json_extract(b.data, '$.item_numbers'), 1) != 0""")


with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "numbers-used-twice.toml"), "rb") as _f:
    USED_TWICE = {tuple(sorted(r["parts"])): r["number"] for r in tomllib.load(_f)["numbers"]}


def number_rows(held, used_twice):
    """The problems of {(brand, number): ids of the parts that carry it} beside {sorted ids of a named pair: number}."""
    rows = [(min(ids), f"{brand} number {num} is on {','.join(sorted(ids))}") for (brand, num), ids in sorted(held.items())
            if len(ids) > 1 and used_twice.get(tuple(sorted(ids))) != num]
    return rows + [(ids[0], f"number {num} is no longer on {' and '.join(ids)}: remove the row from numbers-used-twice.toml")
                   for ids, num in sorted(used_twice.items()) if not any(k[1] == num and v == set(ids) for k, v in held.items())]


def test_part_number_unique(hard, db):
    """No two parts of one brand under one number (a number, or one of numbers). A number that the maker printed for two
    different parts has its records in numbers-used-twice.toml, with the papers; a pair that is gone leaves that list."""
    held = collections.defaultdict(set)
    for pid, brand, num in db.execute("""SELECT id, json_extract(data, '$.brand'), json_extract(data, '$.number') FROM records
            WHERE kind = 'part' AND json_extract(data, '$.number') IS NOT NULL
          UNION ALL SELECT r.id, json_extract(r.data, '$.brand'), j.value FROM records r, json_each(r.data, '$.numbers') j
            WHERE r.kind = 'part' AND json_type(r.data, '$.numbers') = 'array'"""):
        held[brand, str(num)].add(pid)
    hard(number_rows(held, USED_TWICE), name="part-number-unique")


def test_number_used_twice_covers_its_own_pair_only():
    """numbers-used-twice.toml lets the named pair pass and nothing else: another shared number, a third part on the
    number and a row whose pair is gone are all reported."""
    named = {("part/b/1", "part/b/1-bumper"): "1"}
    pair = {("brand/b", "1"): {"part/b/1", "part/b/1-bumper"}}
    assert number_rows(pair, named) == []
    assert [r[0] for r in number_rows({**pair, ("brand/b", "2"): {"part/b/2", "part/b/x"}}, named)] == ["part/b/2"]
    assert len(number_rows({("brand/b", "1"): {"part/b/1", "part/b/1-bumper", "part/b/3"}}, named)) == 2
    assert "remove the row" in number_rows({("brand/b", "1"): {"part/b/1"}}, named)[0][1]


def retired_rows(rows):
    """The ids that stand more than once in the rows of retired.toml, with their count and successors."""
    held = collections.defaultdict(list)
    for r in rows:
        held[r["id"]].append(r.get("replaced_by"))
    return [(i, f"stands {len(to)} times in data/retired.toml (replaced_by {', '.join(sorted({str(t) for t in to}))}): keep one entry")
            for i, to in sorted(held.items()) if len(to) > 1]


def test_retired_once(hard):
    """One entry per id in data/retired.toml: two branches that retire one record, or a union merge, leave it twice."""
    with open(os.path.join(RC, "data", "retired.toml"), "rb") as fh:
        hard(retired_rows(tomllib.load(fh).get("retired", [])), name="retired-once")


def test_retired_rows_finds_the_double_only():
    one, two = {"id": "part/b/1", "replaced_by": "part/b/2"}, {"id": "part/b/3"}
    assert retired_rows([one, two]) == []
    assert [r[0] for r in retired_rows([one, two, one])] == ["part/b/1"]
    assert "part/b/2, part/b/4" in retired_rows([one, {"id": "part/b/1", "replaced_by": "part/b/4"}])[0][1]


def test_release_has_kit(hard):
    """Every release names its kit, and the kit exists and is of the same brand."""
    hard("""SELECT r.id AS record, CASE WHEN k.id IS NULL THEN 'kit ' || coalesce(json_extract(r.data, '$.kit'), '(none)') || ' does not exist'
          ELSE 'kit ' || k.id || ' is of ' || json_extract(k.data, '$.brand') END AS problem
        FROM records r LEFT JOIN records k ON k.id = json_extract(r.data, '$.kit') AND +k.kind = 'kit'
        WHERE r.kind = 'release' AND (k.id IS NULL OR json_extract(k.data, '$.brand') != json_extract(r.data, '$.brand'))""")


def test_release_has_number(ratchet):
    """Releases of a brand that prints item numbers but with no number yet. Reported, not blocking: importers still add
    releases a source names without a number (partial records are kept)."""
    ratchet("release-no-number", """SELECT r.id AS record, 'no number' AS problem FROM records r
        LEFT JOIN records b ON b.id = json_extract(r.data, '$.brand')
        WHERE r.kind = 'release' AND json_extract(r.data, '$.number') IS NULL
          AND coalesce(json_extract(b.data, '$.item_numbers'), 1) != 0""", blocking=False)


def test_kit_has_category(hard):
    """Every kit (platform) has a category."""
    hard("""SELECT id AS record, 'no category' AS problem FROM records
        WHERE kind = 'kit' AND json_extract(data, '$.category') IS NULL""")


def test_kit_has_scale(ratchet):
    """Kits with no scale yet (a family kit takes none). Reported, not blocking: a scale is set only when a source
    states it, and new kits often come without one."""
    ratchet("kit-no-scale", """SELECT k.id AS record, 'no scale' AS problem FROM records k
        WHERE k.kind = 'kit' AND json_extract(k.data, '$.scale') IS NULL AND coalesce(json_extract(k.data, '$.family'), 0) = 0""", blocking=False)


def test_doc_has_kind(hard):
    """Every document has a kind."""
    hard("""SELECT id AS record, 'no kind' AS problem FROM records WHERE kind = 'doc' AND json_extract(data, '$.kind') IS NULL""")


def test_reference_lists_resolve(hard):
    """Every id in a record's documents, releases, kits and parts lists is a record of that kind."""
    hard("""SELECT v.owner AS record, v.field || ' -> ' || v.value || ' does not exist' AS problem
        FROM list_values v LEFT JOIN records t ON t.id = v.value
        WHERE v.field IN ('documents', 'releases', 'kits', 'parts') AND t.id IS NULL""")


def test_banned_host(hard, db):
    """No record links House of RC or Tamico, or an rcscrapyard image address. A tamico.de dealer link is allowed for
    a Tamiya spare with no maker page, and Xtra Speed's Tamico listing documents keep their address (no maker page).
    Tamico's own brand record has tamico.de as its website (owner, 2026-12-04), in that field only."""
    rows = []
    for rid, path, data in db.execute("""SELECT id, path, data FROM records
            WHERE data LIKE '%houseofrc%' OR data LIKE '%tamico%' OR data LIKE '%rcscrapyard%'"""):
        d = without_own_website(rid, json.loads(data))
        links = [l for l in d.get("links", []) if not (isinstance(l, dict) and set(l) == {"site", "url", "kind"}
                                                        and l["site"] == "tamico.de" and l["kind"] == "dealer")]
        text = "\n".join(walk_strings({**d, "links": links} if isinstance(d.get("links"), list) else d))
        if BANNED_HOSTS.search(text) and not path.startswith(TAMICO_OWNER_DOCS):
            rows.append((rid or path, "links " + BANNED_HOSTS.search(text).group(0)))
        if SCRAP_IMG.search(text):
            rows.append((rid or path, "links the image " + SCRAP_IMG.search(text).group(0)))
    hard(rows, name="banned-host")


def test_banned_host_own_website():
    """tamico.de passes as the website of brand/tamico, and nowhere else."""
    site = {"website": "https://www.tamico.de"}
    assert without_own_website("brand/tamico", site) == {}
    for rid, d in (("brand/fanrc", site), ("brand/tamico", {"owner_source": "https://www.tamico.de/about"}),
                   ("brand/tamico", {"website": "https://www.houseofrc.com"})):
        assert BANNED_HOSTS.search("\n".join(walk_strings(without_own_website(rid, d))))


def test_tamico_doc_reference(ratchet):
    """A record cites the maker's own listing, not the Tamico dealer catalogue (doc/tamiya/tamico-dealer-parts)."""
    ratchet("tamico-doc-reference", """SELECT coalesce(id, path) AS record, 'cites the Tamico dealer catalogue' AS problem
        FROM records WHERE instr(data, 'doc/tamiya/tamico-dealer-parts') > 0
          AND path != 'data/documents/tamiya/tamico-dealer-parts.toml'""")


def test_local_path(ratchet, db):
    """No local path (/home/, /tmp/, file://, C:\\, work/manuals/, cache/) in a record: the source's URL instead."""
    rows = []
    for rid, path, data in db.execute(r"""SELECT id, path, data FROM records WHERE data LIKE '%/home/%' OR data LIKE '%/Users/%'
            OR data LIKE '%/tmp/%' OR data LIKE '%file://%' OR data LIKE '%:\%' OR data LIKE '%work/manuals/%'
            OR data LIKE '%cache/%'"""):
        hit = next((s for s in walk_strings(json.loads(data)) if LOCAL_PATH.search(s)), None)
        if hit:
            rows.append((rid or path, "local path in " + repr(hit[:80])))
    ratchet("local-path", rows)


def test_dimension_plausible(hard, db):
    """A car's dimensions fit its scale (a 1/10 car has no 2,000 mm wheelbase): every figure times the scale divisor
    is a plausible full-size figure, the wheelbase is not longer than the car and the track not more than 5 % wider. A body's stated
    wheelbase and track are checked the same way. Fix the figure or the unit from the maker page in dimensions.source."""
    from rules import dimension_problems
    kit_scale = dict(db.execute("SELECT id, json_extract(data, '$.scale') FROM records WHERE kind = 'kit'"))
    rows = []
    for rid, kind, data in db.execute("""SELECT id, kind, data FROM records WHERE
            (kind IN ('kit', 'release') AND json_extract(data, '$.dimensions') IS NOT NULL)
            OR (kind = 'part' AND json_extract(data, '$.category') IN ('body', 'body-accessory')
                AND (json_extract(data, '$.wheelbase_mm') IS NOT NULL OR json_extract(data, '$.track_mm') IS NOT NULL
                     OR json_extract(data, '$.track_front_mm') IS NOT NULL OR json_extract(data, '$.track_rear_mm') IS NOT NULL))"""):
        d = json.loads(data)
        if kind == "part":
            dims = {k: d[k] for k in ("wheelbase_mm", "track_mm", "track_front_mm", "track_rear_mm") if k in d}
            scale = d.get("scale")
        else:
            dims = d.get("dimensions") if isinstance(d.get("dimensions"), dict) else {}
            scale = d.get("scale") or kit_scale.get(d.get("kit") if kind == "release" else rid)
        rows += [(rid, p) for p in dimension_problems(dims, scale)]
    hard(rows, name="dimension-plausible")


def test_brand_notes_research_wording(ratchet, db):
    """A brand's notes are its description on the site: what it makes, where it is based, its history; never how we
    found that (the evidence goes in hobbydex-tools docs/brand-research.md)."""
    rows = []
    for rid, notes in db.execute("SELECT id, json_extract(data, '$.notes') FROM records WHERE kind = 'brand'"):
        found = brand_research_wording(notes)
        if found:
            rows.append((rid, "research wording: " + ", ".join(repr(f) for f in found[:3])))
    ratchet("brand-notes-research-wording", rows)


def test_record_notes_research_wording(ratchet, db):
    """The notes of a part, kit, release, standard or make, and of a fits or includes row, are printed on the site: they
    never say how, where or when we found a fact (a sitemap, the crawl queue, the cache, an archive capture, a store's
    listing title, the day a page was read, a record id, an owner decision). That goes in the record's `provenance`
    (docs/schema.md "Conventions")."""
    rows = []
    for rid, notes in db.execute("""SELECT id, json_extract(data, '$.notes') FROM records
            WHERE kind IN ('part', 'kit', 'release', 'standard', 'make') AND json_extract(data, '$.notes') IS NOT NULL"""):
        found = record_research_wording(notes)
        if found:
            rows.append((rid, "research wording in notes: " + ", ".join(repr(f) for f in found[:3])))
    for rid, field, notes in db.execute("""SELECT owner, field, json_extract(row, '$.notes') FROM list_rows
            WHERE field IN ('fits', 'includes') AND json_extract(row, '$.notes') IS NOT NULL"""):
        m = ROW_RESEARCH.search(notes)
        if m:
            rows.append((rid, f"research wording in a {field} row's notes: {m.group(0)!r}"))
    ratchet("record-notes-research-wording", rows)


def test_name_scale_without_slash(hard, db):
    """A name or title writes a scale with its slash: "1/10 rc drift", never "1 10 rc drift" (a video's title is its maker's
    own wording)."""
    rows = []
    for rid, text in db.execute("""SELECT id, COALESCE(json_extract(data, '$.name'), json_extract(data, '$.title')) FROM records
            WHERE kind IN ('part', 'kit', 'release', 'doc') AND COALESCE(json_extract(data, '$.kind'), '') <> 'video'"""):
        m = SPACED_SCALE.search(text or "")
        if m:
            rows.append((rid, f"a scale without its slash: {m.group(0)!r}"))
    hard(rows, name="name-scale-without-slash")


def test_first_seen_maker_page(hard, db):
    """first_seen (a release or part first seen on its maker's site, docs/schema.md) is a day not in the future; the
    seen_by it came with is that day from one of the record's own maker pages (a link without kind or a sources page;
    never a dealer, archive or video page) or from a sitemap file on the host of one of them, or an earlier bound (the
    maker sitemap's lastmod day of a page new in it, or a bound that replaced it), or gone for a stated date."""
    today = datetime.date.today().isoformat()
    rows = []
    for rid, kind, data in db.execute("""SELECT id, kind, data FROM records
            WHERE json_type(data, '$.first_seen') IS NOT NULL"""):
        d = json.loads(data)
        fs, sb, ss = d.get("first_seen"), d.get("seen_by"), d.get("seen_by_source")
        if kind not in ("release", "part"):
            rows.append((rid, f"first_seen on a {kind}: only a release or part has one"))
        elif not (isinstance(fs, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", fs) and fs <= today):
            rows.append((rid, f"first_seen {fs!r} is not a day up to today"))
        elif sb is None:
            if not any(k in d for k in ("released", "year", "announced")):
                rows.append((rid, "first_seen with no seen_by and no stated date"))
        elif str(sb) == fs:
            own = {l.get("url") for l in d.get("links") or [] if isinstance(l, dict) and "kind" not in l}
            own |= set((d.get("sources") or {}).values()) if isinstance(d.get("sources"), dict) else set()
            hosts = {re.sub(r"^www\.", "", u.split("/")[2].lower()) for u in own if isinstance(u, str) and u.startswith("https://")}
            m = re.fullmatch(r"https://(?:www\.)?([^/]+)/[^?#]*\.xml(?:\.gz)?", ss, re.I) if isinstance(ss, str) else None
            sitemap = bool(m) and m.group(1).lower() in hosts   # the maker's own sitemap, on the host of its pages
            if not (isinstance(ss, str) and ss.startswith("https://") and (ss in own or sitemap)
                    and not re.match(r"https://(web\.archive\.org|www\.youtube\.com|youtu\.be)/", ss)):
                rows.append((rid, f"first_seen {fs} from {ss!r}, not one of its own maker pages"))
        elif str(sb)[:len(fs)] > fs[:len(str(sb))]:
            rows.append((rid, f"seen_by {sb} after first_seen {fs}"))
    hard(rows, name="first-seen-maker-page")
