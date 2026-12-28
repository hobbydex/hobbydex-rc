#!/usr/bin/env python3
"""Compare the data/ of a change with its base and report what it removes or changes.

tools/check_ids.py guards ids; this check guards values. Every record (a TOML file
under data/) is compared at the base revision and at the head revision, per field
and, inside a list of tables, per row. The values added, removed and changed are
counted by entity type and by field. A removed or changed value is a regression
when a source stated it:

- a record removed, unless data/retired.toml lists it with replaced_by, or a record
  of the head names it in former_ids (a rename);
- a field removed or changed while it is sourced: links, fits, includes, material,
  color, former_names, name_de, name_fr, name_ja, documents, contains, notes, applies_to; category with
  category_source = "curated"; pack_qty with a stated pack_qty_basis (name, page,
  maker, distributor, owner, includes, photos); any field with a <field>_source beside it or a
  key in `sources`; equivalent_to rows that carry a source;
- an equivalent_to row removed, with a source or without: a spec linker writes its rows without one and its --prune
  takes them away when its rule reads the value no longer, so a rule that got worse shows here and nowhere else. No
  loss: another spec of the same kind takes its place, the spec is retired with replaced_by, or the battery pack
  states another chemistry, cell count, capacity or voltage now (SPEC_BASIS), or the row was read from the name
  ("Hex size from the name") and the name no longer gives the numbers it gave;
- a free-text value changed (name, notes, description, also the notes of a fit or link row) is a regression
  whatever its source, unless the old value was an importer placeholder (the number as name, or its digits without the letter prefix, or a note that is only
  "Named by its number only: ..." read-failure clauses), a note whose new text keeps the whole old text and adds to
  it, a note that loses only its read-failure clauses and keeps every other clause, or a name that stays in the
  record (former_names, the same name in canonical form with its pack count kept). "Shown by number only in the
  manual" is a stated clause: a note that drops it is a regression;
- a link removed or changed, unless its page is known gone (a document of the head
  with gone set and that page) or a document of the record names its page. Marking a
  link gone (`gone = "<date>"` added, the link kept) is not a regression. A dealer
  link dropped because a maker link now stands beside it is a regression too: the
  change needs its "Regressions: expected" line.

A part that was named by its number and now has another name needs a name_source (class "name-without-source",
NAME_WITHOUT_SOURCE below): the change must say where the name comes from.

A part (data/parts) added or changed by the change with no documents, links or sources
is a regression too: its values have no provenance. Parts the change does not touch do not
count. The fix is the same for each: run
HOBBYDEX_RC=<worktree> hobbydex-link run link_part_sources.py --tools <tools>
on the branch first (the reason printed says so).

Not regressions: values added; values that only differ in form (TOML layout,
whitespace, letter form of a URL: https, no www, no trailing slash); a convention
value (pack_qty without a stated basis, material "unknown") replaced by any value;
a row that keeps every value and only gains some (a releases list that grows); a
contains row folded into another row of the same part that the base had too, one paper
in place of two, while the record keeps the other paper in documents and no count or
note is lost (see folded_into); and
a replaces row of fits that link_upgrades.py derives (see derive_upgrades): it is
recomputed from the stock and option rows, so it is a loss only when the head
does not derive it and the basis is lost, which the stock and option rows show.

    python3 -I tools/regression_check.py                      # origin/main against HEAD
    python3 -I tools/regression_check.py --base origin/main --head HEAD \\
        --body pr-body.md --report report.txt --json result.json --markdown summary.md

--body: a PR description. A line "Regressions: expected" with the reason on the
same line or on the next non-empty line lets the change through; the reason is
printed. --report writes every removed and changed value, flagged or not.
--json writes the result for tools that act on it (tools/local_loop.py): its "result" is
"clean" (no regressions), "expected" (regressions, all let through by the body) or
"regressions" (regressions to judge).

Exit: 0 no regressions, or all expected; 3 (EXIT_REGRESSIONS) regressions to judge;
2 the check could not run; any other code (1: an uncaught error) is a failure of the
check itself. A caller that judges regressions (the local loop's derive) treats 3 as an
answer, not a failure; CI and ship_pr fail on any non-zero code.
A base file that does not parse (a broken main being repaired) is not compared: it is
printed as a note. A head file that does not parse stops the check (exit 2).
Run from the repository root.
"""
import argparse, collections, datetime, json, os, re, subprocess, sys, tomllib, unicodedata, urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_ids import id_of

RETIRED = "data/retired.toml"
SOURCED_FIELDS = {"links", "fits", "includes", "material", "color", "former_names", "name_de", "name_fr", "name_ja",
                 "documents", "contains", "notes", "applies_to"}   # list rows and notes: each is some tool's provenance
STATED_PACK_BASIS = {"maker", "page", "name", "manual", "distributor", "owner", "includes", "photos"}   # pack_qty_basis; "photo" is the weakest, not stated
CONVENTION = {"material": {"unknown"}}   # placeholder values, never a stated fact
# an importer's own note that a read for the name failed: it describes the placeholder, so it goes when a maker names
# the part. Only these clauses are placeholders: "Shown by number only in the manual" is what the manual states
READ_FAILED_NOTES = ("Named by its number only", "Name not yet from a Primal source", "Name not yet read from a source")
# free-text values: a change is a loss unless the new text keeps the whole old text (or the old value was a placeholder)
FREE_TEXT = {"name", "notes", "note", "description", "name_de", "name_fr", "name_ja"}
# keys that name a row, in the order they are tried; rows are paired by them when their content changed
IDENT_KEYS = ("url", "kit", "spec", "part", "release", "doc", "brand", "item", "site", "name", "text", "role", "relation")
MISSING = object()
# kind of spec -> the part's own facts its row is read from: a row goes with them when one of them changed
SPEC_BASIS = {"battery": ("chemistry", "cells", "capacity_mah", "voltage")}


def bound_end(v):
    """The last month a seen_by allows: a bare year counts as its December."""
    return v[:7] if len(v) >= 7 else v[:4] + "-12"

# link_upgrades.py (hobbydex-tools) derives a fits row {kit, type = "replaces", replaces, source, notes = LINK_NOTE}
# for an upgrade part; the rules below are copied from it and must stay the same
LINK_NOTE = "Same part in another material (link_upgrades.py)"
LINK_STRIP = re.compile(r"\b(alu(minium|minum)?\.?|7075|6061|t6|composite|graphite|carbon( fiber| fibre)?|titanium|steel|stainless|hardened|brass|plastic|nylon|delrin|pom|swiss|cnc|machined|lightweight|light weight|hard|soft|medium|black|blue|red|gold|silver|orange|green|grey|gray|purple|pink|anodi[sz]ed|v\d|\d(\.\d)?\s?mm)\b")
LINK_SKIP = {None, "radio", "light", "cooling", "wire", "screw", "bearing", "nut", "washer-shim", "decal", "body", "tire", "wheel", "manual", "parts-tree", "oil-grease", "glue", "tool", "battery", "electronics"}
LINK_BETTER = {"aluminium": {None, "plastic"}, "carbon": {None, "plastic"}, "steel": {None, "plastic"}, "titanium": {None, "plastic", "steel", "aluminium"}}
FIELD_ROWS_LOG = 60    # field rows printed to stdout; the report file has all


def git(*args, check=True):
    """stdout of a git command; a failure raises, unless check is False (grep finds nothing: exit 1)."""
    r = subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def blobs(rev, paths):
    """The bytes of rev:path for each path (None when the path is absent), in one git cat-file call."""
    if not paths:
        return {}
    inp = "\n".join(f"{rev}:{p}" for p in paths) + "\n"
    r = subprocess.run(["git", "cat-file", "--batch"], input=inp.encode("utf-8"), capture_output=True, check=True)
    out, pos, res = r.stdout, 0, {}
    for p in paths:
        nl = out.index(b"\n", pos)
        head = out[pos:nl].decode("utf-8", "replace").split()
        pos = nl + 1
        if len(head) < 3:   # "<spec> missing"
            res[p] = None
            continue
        size = int(head[2])
        res[p] = out[pos:pos + size]
        pos += size + 1
    return res


def parse(data, path):
    try:
        return tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        raise RuntimeError(f"{path}: does not parse: {e}")


def normalize_url(u):
    p = urllib.parse.urlsplit(u.strip())
    host = p.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return urllib.parse.urlunsplit(("https", host, p.path.rstrip("/"), p.query, ""))


def normalize(v):
    if isinstance(v, str):
        if v.startswith(("http://", "https://")):
            return normalize_url(v)
        return re.sub(r"\s+", " ", unicodedata.normalize("NFC", v)).strip()
    if isinstance(v, bool):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, (datetime.date, datetime.datetime)):
        return v.isoformat()
    if isinstance(v, dict):
        return {k: normalize(x) for k, x in v.items()}
    if isinstance(v, list):
        return [normalize(x) for x in v]
    return v


def canon(v):
    if v is MISSING:
        return "<absent>"
    return json.dumps(normalize(v), sort_keys=True, ensure_ascii=True, separators=(",", ":"))


def show(v):
    if v is MISSING:
        return "-"
    s = canon(v)
    return s if len(s) <= 160 else s[:157] + "..."


def ident(row):
    if isinstance(row, dict):
        for key in IDENT_KEYS:
            if key in row:
                return (key, canon(normalize_url(row[key]) if key == "url" else row[key]))
        return ("canon", canon(row))
    return ("value", canon(row))


def values(v):
    return len(v) if isinstance(v, list) else 1


def clauses(note):
    return [c.strip() for c in note.split("; ") if c.strip()]


def is_read_failed(clause):
    return clause.startswith(READ_FAILED_NOTES)


def is_number_name(name, number):
    """True when `name` is only the part's number: the number itself, or its digits without the maker's letter
    prefix ("300085" for SK-300085). A name with letters ("A3" for FS-A3) is a model name, not the number."""
    if not isinstance(name, str) or not number:
        return False
    m = isinstance(number, str) and re.fullmatch(r"[A-Za-z]+-(\d+(?:-\d+)?)", number)
    return name == number or bool(m and name == m.group(1))


def is_placeholder(field, val, rec):
    """An importer's stand-in for a missing name or note: the part's number as its name, or a note that is only read
    failure clauses (READ_FAILED_NOTES). A placeholder may be replaced by any stated value."""
    if not isinstance(val, str):
        return False
    if field == "name":
        return is_number_name(val, rec.get("number"))
    if field in ("notes", "note"):
        return all(is_read_failed(c) for c in clauses(val))
    return False


def pack_count_of(name):
    """The pack count a name ends with ("(10)", " x10", " 10pcs"), None when it has none."""
    m = re.search(PACK_COUNT, name.strip())
    d = re.search(r"\d+", m.group(0)) if m else None
    return int(d.group(0)) if d else None


# a single word that a part name is written as when the maker's name is not known: a fragment of a part name
GENERIC_NAMES = {"right", "left", "front", "rear", "upper", "lower", "chassis", "eyelet", "spacer", "collet", "wing",
                 "washer", "diff", "decal", "screw", "bolt", "nut", "pin", "kingpin", "steering", "manifold", "upright",
                 "bushing", "bearing", "shaft", "wheel", "hub", "arm", "mount", "pcs", "stk", "rod", "clip", "spring",
                 "gear", "link", "axle", "tire", "tyre", "body", "plate", "cap"}


def name_is_fragment(name):
    """A name cut short: brackets left open, or a dangling "&", "/", "," or "-" at its end."""
    return name.count("(") != name.count(")") or name.count("[") != name.count("]") or name.rstrip()[-1:] in "(&,/-"


def name_placeholder(old, rec, new):
    """Class (a) of a name change: the record's own code (its number, or the last part of a release's id), one
    generic word, or a cut fragment, replaced by a name of two or more words. Nothing else is a placeholder."""
    if not isinstance(old, str) or not isinstance(new, str) or len(new.split()) < 2:
        return False
    code = str(rec.get("id", "")).split("/")[-1]
    if old == rec.get("number") or (code and old.casefold() == code.casefold()):
        return True
    if " " not in old.strip() and old.strip().lower() in GENERIC_NAMES:
        return True
    return name_is_fragment(old)


def text_change_ok(field, old, new, rec, new_rec):
    """Why a changed free-text value is not a loss, None when it is one. Allowed: the old value was a placeholder;
    a note whose new text keeps the whole old text and adds to it; a note that loses only its read-failed clauses
    and keeps every other clause; a name kept as a former_names entry of the record; a name that is the same in
    canonical form and keeps its pack count (in the name or as pack_qty)."""
    if not (isinstance(old, str) and isinstance(new, str)):
        return None
    if is_placeholder(field, old, rec):
        return "placeholder replaced"
    if field == "name" and name_placeholder(old, rec, new):
        return "placeholder name replaced (code, generic word or fragment)"
    if field != "name" and old.rstrip(". ") in new:
        return "note kept, text added"   # prose only: a name with a qualifier added is another name
    if field in ("notes", "note") and any(is_read_failed(c) for c in clauses(old)):
        stated = [c for c in clauses(old) if not is_read_failed(c)]
        if all(c in new for c in stated):
            return "read-failed clause removed, stated text kept"
    if field == "name" and old in (new_rec.get("former_names") or []):
        return "former name kept in former_names"
    if field == "name" and name_key(old, rec.get("brand")) == name_key(new, new_rec.get("brand")):
        pc = pack_count_of(old)
        if pc is None or pc == pack_count_of(new) or pc == new_rec.get("pack_qty"):
            return "same name in canonical form (brand, pack count)"
    return None


def field_sourced(rec, k, val=MISSING):
    if val is not MISSING and isinstance(val, str) and val in CONVENTION.get(k, ()):
        return False
    if k in ("notes", "note") and is_placeholder(k, val, rec):
        return False
    if k == "category":
        return rec.get("category_source") in ("curated", "manual-section")
    if k == "pack_qty":
        return rec.get("pack_qty_basis") in STATED_PACK_BASIS
    if k in SOURCED_FIELDS or f"{k}_source" in rec:
        return True
    return k in (rec.get("sources") or {})


FROM_NAME = re.compile(r"\bfrom the name\b", re.I)   # an equivalent_to row a linker read from the name ("Hex size from the name")
NUMBERS = re.compile(r"\d+(?:\.\d+)?")


def element_sourced(rec, k, row):
    if k == "equivalent_to":
        return isinstance(row, dict) and "source" in row
    return field_sourced(rec, k)


class Check:
    def __init__(self, base, head):
        self.base, self.head = base, head
        self.events = []                       # every removed or changed value and every removed record
        self.counts = collections.defaultdict(collections.Counter)   # (kind, field) -> added/removed/changed/regressions
        self.recs = collections.defaultdict(collections.Counter)     # kind -> records added/removed/changed
        self._former = self._gone = self._replaced = self._docs = self._supersedes = self._derived = None
        self.notes = []                        # base files that do not parse: not compared (a broken main being fixed)

    def count(self, kind, field, what, n=1):
        self.counts[(kind, field)][what] += n

    def event(self, kind, rid, field, change, old, new, regression, reason):
        self.events.append(dict(kind=kind, id=rid, field=field, change=change, old=show(old), new=show(new),
                                regression=regression, reason=reason))
        if regression:
            self.count(kind, field, "regressions")

    # lookups in the head, made only when a record is removed or a link goes
    def derived_upgrades(self):
        """part id -> the replaces rows link_upgrades.py derives on the head. Read once, and only when a derived row
        is removed or changed."""
        if self._derived is None:
            paths = [p for p in git("ls-tree", "-r", "--name-only", self.head, "--", "data/parts", "data/releases").split("\n")
                     if p.endswith(".toml")]
            docs = blobs(self.head, paths)
            parts, releases = {}, []
            for p in paths:
                if docs.get(p) is None:
                    continue
                d = parse(docs[p], p)
                if p.startswith("data/parts/"):
                    parts[d["id"]] = d
                else:
                    releases.append(d)
            self._derived = derive_upgrades(parts, releases)
        return self._derived

    def retired_replaced(self):
        if self._replaced is None:
            blob = blobs(self.head, [RETIRED])[RETIRED]
            rows = parse(blob, RETIRED).get("retired", []) if blob else []
            self._replaced = {r["id"] for r in rows if r.get("replaced_by")}
        return self._replaced

    def former_map(self):
        if self._former is None:
            self._former = {}
            for p, b in blobs(self.head, self._grep("former_ids", "data")).items():
                for f in (parse(b, p).get("former_ids", []) if b else []):
                    self._former[f] = id_of(p)
        return self._former

    def supersedes_map(self):
        """old part id -> the part of the head that supersedes it (its `supersedes` field)."""
        if self._supersedes is None:
            self._supersedes = {}
            for p, b in blobs(self.head, self._grep("supersedes = ", "data/parts")).items():
                d = parse(b, p) if b else {}
                if isinstance(d.get("supersedes"), str):
                    self._supersedes[d["supersedes"]] = id_of(p)
        return self._supersedes

    def doc_pages(self):
        """normalized page URL -> the doc ids whose page it is (documents of the head)."""
        if self._docs is None:
            self._docs = collections.defaultdict(set)
            for line in git("grep", "-e", "^page = ", self.head, "--", "data/documents", check=False).splitlines():
                path_part, _, value = line[len(self.head) + 1:].partition(":")
                m = re.match(r'page = "(.*)"\s*$', value)
                if m and path_part.endswith(".toml"):
                    self._docs[normalize_url(m.group(1))].add(id_of(path_part))
        return self._docs

    def gone_pages(self):
        if self._gone is None:
            self._gone = set()
            for p, b in blobs(self.head, self._grep("^gone = ", "data/documents", regex=True)).items():
                d = parse(b, p) if b else {}
                if "gone" in d:
                    self._gone |= {normalize_url(d[k]) for k in ("page", "url") if isinstance(d.get(k), str)}
        return self._gone

    def _grep(self, pattern, where, regex=False):
        args = ["grep", "-l"] + ([] if regex else ["-F"]) + ["-e", pattern, self.head, "--", where]
        out = git(*args, check=False)
        return [line[len(self.head) + 1:] for line in out.splitlines() if line.startswith(self.head + ":")]

    def run(self):
        changes = []
        toks = git("diff", "--no-renames", "--name-status", "-z", self.base, self.head, "--", "data").split("\0")
        for i in range(0, len(toks) - 1, 2):
            status, path = toks[i], toks[i + 1]
            rid = id_of(path) if path.endswith(".toml") else None
            if rid:
                changes.append((status[:1], path, rid))
        old = blobs(self.base, [p for s, p, _ in changes if s in "DMT"])
        new = blobs(self.head, [p for s, p, _ in changes if s in "AMT"])
        for status, path, rid in changes:
            kind = rid.split("/", 1)[0]
            o = None
            if status in "DMT" and old.get(path) is not None:
                try:
                    o = parse(old[path], path)
                except RuntimeError as e:   # the base is broken (invalid TOML on main): nothing to compare it with
                    self.notes.append(f"base {e}; not compared")
            n = parse(new[path], path) if status in "AMT" and new.get(path) is not None else None
            if o is None and n is None:
                continue
            if kind == "part" and n is not None and (o is None or canon(o) != canon(n)) and not has_provenance(n):
                self.event(kind, rid, "(record)", "added" if o is None else "changed", MISSING, MISSING, True, UNSOURCED_PART)
            if kind == "part" and o is not None and n is not None and gained_name_without_source(o, n):
                self.event(kind, rid, "name", "changed", MISSING, MISSING, True, NAME_WITHOUT_SOURCE)
            if o is None:
                self.recs[kind]["added"] += 1
                for k, v in n.items():
                    self.count(kind, k, "added", values(v))
            elif n is None:
                self.removed_record(kind, rid, o)
            elif canon(o) != canon(n):
                self.compare(kind, rid, o, n)
        return self

    def removed_record(self, kind, rid, o):
        self.recs[kind]["removed"] += 1
        for k, v in o.items():
            self.count(kind, k, "removed", values(v))
        if rid in self.retired_replaced():
            self.event(kind, rid, "(record)", "removed", MISSING, MISSING, False, "listed in retired.toml with replaced_by")
        elif rid in self.former_map():
            self.event(kind, rid, "(record)", "removed", MISSING, MISSING, False, f"renamed: former_ids of {self.former_map()[rid]}")
        else:
            self.event(kind, rid, "(record)", "removed", MISSING, MISSING, True, "record removed; not retired with replaced_by and no successor names it")

    def compare(self, kind, rid, o, n):
        changed = False
        for k in sorted(set(o) | set(n)):
            ov, nv = o.get(k, MISSING), n.get(k, MISSING)
            if ov is MISSING:
                self.count(kind, k, "added", values(nv))
                changed = True
                continue
            if nv is MISSING:
                self.count(kind, k, "removed", values(ov))
                self.drop(kind, rid, o, n, k, ov)
                changed = True
                continue
            if isinstance(ov, list) and isinstance(nv, list):
                if canon(ov) != canon(nv):
                    changed = True
                    self.list_diff(kind, rid, o, n, k, ov, nv)
            elif canon(ov) != canon(nv):
                changed = True
                self.count(kind, k, "changed")
                why = text_change_ok(k, ov, nv, o, n)
                if why:
                    self.event(kind, rid, k, "changed", ov, nv, False, why)
                    continue
                if k in FREE_TEXT and isinstance(ov, str) and isinstance(nv, str):
                    self.event(kind, rid, k, "changed", ov, nv, True, "stated text changed")
                    continue
                if k == "seen_by" and isinstance(ov, str) and isinstance(nv, str) and (nv < ov or bound_end(nv) < bound_end(ov)
                                                                                     or (len(ov) == 7 and len(nv) == 10 and nv.startswith(ov + "-"))):
                    # (a year refined to a month of that year is an earlier bound too, and a month refined to a day of it)
                    # seen_by is the first day the maker had the item on its pages: an earlier capture lowers it (user,
                    # 2026-10-28: "any time we go to archive.org we should adjust all first seen dates"); never a loss
                    self.event(kind, rid, k, "changed", ov, nv, False, "seen_by lowered: an earlier first sighting")
                    continue
                reg = field_sourced(o, k, ov)
                self.event(kind, rid, k, "changed", ov, nv, reg, "stated value changed" if reg else "not stated")
        if changed:
            self.recs[kind]["changed"] += 1

    def drop(self, kind, rid, o, n, k, ov):
        if isinstance(ov, list):
            for row in ov:
                self.removed_row(kind, rid, o, n, k, row)
            return
        why = canonical_removal(o, n, k, ov)
        if why:
            self.event(kind, rid, k, "removed", ov, MISSING, False, why)
            return
        reg = field_sourced(o, k, ov)
        self.event(kind, rid, k, "removed", ov, MISSING, reg, "stated field removed" if reg else "not stated")

    def lost_spec(self, o, n, row):
        """(regression, reason) for an equivalent_to row the head no longer has."""
        spec = str(row.get("spec", ""))
        family = spec.split("/")[1] if spec.count("/") >= 2 else spec
        had = {r.get("spec") for r in o.get("equivalent_to", []) if isinstance(r, dict)}
        for r in n.get("equivalent_to", []):
            s = str(r.get("spec", "")) if isinstance(r, dict) else ""
            if s not in had and s.startswith(f"spec/{family}/"):
                return False, f"{s} took the place of {spec}"
        if spec in self.retired_replaced():
            return False, f"{spec} is listed in retired.toml with replaced_by"
        moved = [f for f in SPEC_BASIS.get(family, ()) if f in o and f in n and canon(o[f]) != canon(n[f])]
        if moved:
            return False, f"{', '.join(moved)} of the part changed, which {spec} was read from"
        was, now = (set(NUMBERS.findall(str(x.get("name", "")))) for x in (o, n))
        if FROM_NAME.search(str(row.get("notes", ""))) and not was <= now:
            return False, f"the name changed, which {spec} was read from"
        return True, f"lost {spec}: no other {family} spec took its place and no fact it was read from changed"

    def removed_row(self, kind, rid, o, n, k, row):
        if k == "equivalent_to" and isinstance(row, dict) and "source" not in row and "spec" in row:
            reg, why = self.lost_spec(o, n, row)
            self.event(kind, rid, k, "removed", row, MISSING, reg, why)
            return
        if not element_sourced(o, k, row):
            self.event(kind, rid, k, "removed", row, MISSING, False, "not stated")
            return
        why = canonical_removal(o, n, k, row)
        if why:
            self.event(kind, rid, k, "removed", row, MISSING, False, why)
            return
        if k == "contains" and isinstance(row, dict):
            new_id = repointed(row, n.get(k, []), self.supersedes_map())
            if new_id:
                self.event(kind, rid, k, "removed", row, MISSING, False, f"repointed to {new_id}, which supersedes it")
                return
        if derived_row(row) and canon(row) not in self.derived_upgrades().get(rid, ()):
            self.event(kind, rid, k, "removed", row, MISSING, False, "derived by link_upgrades.py, not derived on this head")
            return
        if k == "links":
            url = normalize_url(row.get("url", ""))
            if url in self.gone_pages():
                self.event(kind, rid, k, "removed", row, MISSING, False, "link page known gone")
                return
            if set(n.get("documents", [])) & self.doc_pages().get(url, set()):
                self.event(kind, rid, k, "removed", row, MISSING, False, "page kept as a document of the record")
                return
            twin = english_twin(row.get("url", ""))
            if twin and any(isinstance(x, dict) and normalize_url(x.get("url", "")) == normalize_url(twin) for x in n.get(k, [])):
                self.event(kind, rid, k, "removed", row, MISSING, False, "same maker page in English (link_tamiya_english)")
                return
        self.event(kind, rid, k, "removed", row, MISSING, True, "stated link removed" if k == "links" else f"stated {k} row removed")

    def list_diff(self, kind, rid, o, n, k, ov, nv):
        left = collections.Counter(canon(x) for x in ov)
        right = collections.Counter(canon(x) for x in nv)
        removed, added = [], []
        for x in ov:
            c = canon(x)
            if right[c] > 0:
                right[c] -= 1
            else:
                removed.append(x)
        for x in nv:
            c = canon(x)
            if left[c] > 0:
                left[c] -= 1
            else:
                added.append(x)
        if k == "contains":
            into = [(r, folded_into(r, ov, nv, n.get("documents", []))) for r in removed]
            for r, src in into:
                if src:
                    self.count(kind, k, "removed")
                    self.event(kind, rid, k, "removed", r, MISSING, False, f"folded into the part's row of {src}")
            removed = [r for r, src in into if not src]
        used = [False] * len(added)
        pure = []
        for r in removed:
            hit = next((j for j, a in enumerate(added) if not used[j] and ident(a) == ident(r)), None)
            if hit is None:
                pure.append(r)
                continue
            used[hit] = True
            self.count(kind, k, "changed")
            a = added[hit]
            if isinstance(r, dict) and isinstance(a, dict) and differs_only_in_provenance(r, a, o, n):
                self.event(kind, rid, k, "changed", r, a, False, "source or note only")
                continue
            if derived_row(r) and derived_row(a) and canon(a) in self.derived_upgrades().get(rid, ()):
                self.event(kind, rid, k, "changed", r, a, False, "derived by link_upgrades.py, recomputed")
                continue
            if gained_only(r, a):
                self.event(kind, rid, k, "changed", r, a, False, "row kept every value and gained some")
                continue
            if k == "links" and isinstance(r, dict) and isinstance(a, dict) and "gone" in a and \
                    all(canon(r[x]) == canon(a.get(x, MISSING)) for x in r if x != "gone"):
                self.event(kind, rid, k, "changed", r, a, False, "page marked gone (link kept)")
                continue
            if isinstance(r, dict) and isinstance(a, dict) and all(canon(r[x]) == canon(a.get(x, MISSING)) for x in r):
                self.event(kind, rid, k, "changed", r, a, False, "key added, nothing lost")
                continue
            reg = element_sourced(o, k, r)
            self.event(kind, rid, k, "changed", r, a, reg, "stated row changed" if reg else "not stated")
        for j, a in enumerate(added):
            if not used[j]:
                self.count(kind, k, "added")
        for r in pure:
            self.count(kind, k, "removed")
            self.removed_row(kind, rid, o, n, k, r)


def derived_row(row):
    """A replaces row link_upgrades.py writes on a fits row (see derive_upgrades)."""
    return isinstance(row, dict) and row.get("type") == "replaces" and row.get("notes") == LINK_NOTE


def gained_only(old, new):
    """True when the new row keeps every value of the old one and only adds to a list value (a releases list that
    grows). Same keys, scalars equal, lists whose old items are all still there."""
    if not (isinstance(old, dict) and isinstance(new, dict)) or set(old) != set(new):
        return False
    grew = False
    for k in old:
        a, b = old[k], new[k]
        if a == b:
            continue
        if isinstance(a, list) and isinstance(b, list) and all(x in b for x in a):
            grew = True
            continue
        return False
    return grew


def link_base(name):
    """A part name without material, colour, hardness and version words, as link_upgrades.py compares names."""
    b = LINK_STRIP.sub(" ", name.lower())
    return re.sub(r"[^a-z0-9]+", " ", b).strip()


def maybe_derive(fits, kit, in_box):
    """Mirror of link_upgrades.maybe_upgrade_row: no replaces row beside X's maker-stated direct or modification row
    for kit, whether or not X is in the kit's box (in_box is kept for the signature)."""
    return not any(f.get("kit") == kit and f.get("notes") != LINK_NOTE and f.get("type") in ("direct", "modification")
                   for f in fits)


def other_boxes(fits, kit, holds, boxed):
    """True when X has rows of its own for kit and each names releases whose recorded box lacks the stock part (holds:
    the releases with it in the box; boxed: the releases with a recorded box)."""
    own = [f for f in fits if f.get("kit") == kit and f.get("notes") != LINK_NOTE]
    return bool(own) and all(f.get("releases") and all(x in boxed and x not in holds for x in f["releases"]) for f in own)


def derive_upgrades(parts, releases):
    """part id -> {canon(row)}: the replaces rows link_upgrades.py derives. An upgrade X of a stock part S (same brand
    and base name, X aluminium, carbon, steel or titanium, S plastic or no material, or steel for titanium) gets a row
    for each kit K that holds S in its box and that X fits or is an option of, unless X's maker-stated direct or
    modification row for K stands (maybe_derive), a row of X that is not derived names S for K (the linker puts S on the
    maker's own replaces row where that names no part) or X's own rows for K are of other boxes (other_boxes). parts: id -> record; releases: the release records. Same rules as
    hobbydex-tools rust/hobbydex-link upgrades.rs: change both together."""
    stock_in, option_in, box_in = collections.defaultdict(set), collections.defaultdict(dict), collections.defaultdict(set)
    holds, boxed = collections.defaultdict(set), set()
    for r in releases:
        for c in r.get("contains", []):
            if c.get("role") in ("kit", "listed"):
                box_in[c.get("part")].add(r.get("kit"))
            if c.get("role") == "kit":
                stock_in[c.get("part")].add(r.get("kit"))
                holds[c.get("part")].add(r.get("id"))
                boxed.add(r.get("id"))
            elif c.get("role") == "option":
                option_in[c.get("part")].setdefault(r.get("kit"), c.get("source"))
    groups = collections.defaultdict(list)
    for pid, d in parts.items():
        if d.get("category") in LINK_SKIP:
            continue
        b = link_base(d.get("name") or "")
        if len(b) > 8:
            groups[(d.get("brand"), b)].append(pid)
    out = collections.defaultdict(set)
    for ids in groups.values():
        if len(ids) < 2:
            continue
        for x in ids:
            mx = parts[x].get("material")
            if mx not in LINK_BETTER:
                continue
            kits_x = {f["kit"]: f.get("source") for f in parts[x].get("fits", [])
                      if f.get("kit") and f.get("note") != LINK_NOTE and f.get("notes") != LINK_NOTE}
            for k, src in option_in[x].items():
                kits_x.setdefault(k, src)
            for s in ids:
                if s == x or parts[s].get("material") not in LINK_BETTER[mx]:
                    continue
                for k in sorted(stock_in[s] & set(kits_x)):
                    if any(f.get("kit") == k and f.get("replaces") == s and f.get("notes") != LINK_NOTE
                           for f in parts[x].get("fits", [])) or other_boxes(parts[x].get("fits", []), k, holds[s], boxed):
                        continue
                    if kits_x[k] and maybe_derive(parts[x].get("fits", []), k, k in box_in[x]):
                        out[x].add(canon(dict(kit=k, type="replaces", replaces=s, source=kits_x[k], notes=LINK_NOTE)))
    return out


def repointed(row, rows, supersedes):
    """The part a removed contains row was repointed to: a row of the same role and source in rows names the part
    that supersedes the removed row's part (the old part record is kept). None when there is no such row."""
    new_id = supersedes.get(row.get("part"))
    if new_id and any(isinstance(x, dict) and x.get("part") == new_id and x.get("role") == row.get("role")
                      and x.get("source") == row.get("source") for x in rows):
        return new_id
    return None


def folded_into(row, old_rows, new_rows, documents):
    """The source of the row that a removed contains row was folded into (hobbydex-tools tools/contains_rows.py), or
    None when the removal is a loss. The row that stays names the same part, was in the old rows with its role and
    source, and is of another paper in the same role, or an option or kit row where the removed one was listed. The
    removed row's paper stays with the record, and its count and note are those of the rows that stay. A step is the
    numbering of its own paper and goes with it."""
    if not isinstance(row, dict) or not row.get("part") or not row.get("source"):
        return None
    part, role, src = row["part"], row.get("role"), row["source"]
    old = [x for x in old_rows if isinstance(x, dict) and x.get("part") == part]
    new = [x for x in new_rows if isinstance(x, dict) and x.get("part") == part]
    if any((x.get("role"), x.get("source")) == (role, src) for x in new):
        return None   # the paper still has a row: one of its own went
    if src not in documents and not any(x.get("listed_in") == src for x in new):
        return None
    held = {(x.get("role"), x.get("source")) for x in old}
    qty = _qty([x for x in old if (x.get("role"), x.get("source")) == (role, src)])
    for x in new:
        if not x.get("source") or (x.get("role"), x["source"]) not in held:
            continue
        if x.get("role") != role and not (role == "listed" and x.get("role") in ("kit", "option")):
            continue
        stay = [y for y in new if (y.get("role"), y.get("source")) == (x.get("role"), x["source"])]
        if qty is not None and qty != _qty(stay):
            continue
        if row.get("notes") and row["notes"] not in {y.get("notes") for y in stay}:
            continue
        if row.get("listed_in") and not {y.get("listed_in") for y in stay} | {y["source"] for y in stay} >= {row["listed_in"]}:
            continue
        if set(row) - {"part", "role", "source", "qty", "step", "notes", "listed_in"}:
            continue
        return x["source"]
    return None


def _qty(rows):
    """The count one paper gives for a part over its rows; None when no row states one."""
    counts = [x["qty"] for x in rows if "qty" in x]
    return sum(counts) if counts else None


PROVENANCE = {"source", "sources"}


def differs_only_in_provenance(a, b, rec, new_rec):
    """True when a row and its new form differ only in source keys, or in a free-text key (notes) whose change
    text_change_ok allows. A changed note that loses text is not provenance."""
    keys = set(a) | set(b)
    diff = {x for x in keys if canon(a.get(x, MISSING)) != canon(b.get(x, MISSING))}
    if not diff:
        return False
    for x in diff:
        if x in FREE_TEXT:
            if text_change_ok(x, a.get(x), b.get(x), rec, new_rec) is None:
                return False
        elif not (x in PROVENANCE or x.endswith("_source")):
            return False
    return True


# a pack count or bag callout at the end of a name: "(10)", "(2pcs.)", "(BBS x10)", " x10", " 10pcs"
PACK_COUNT = r"(\s*/\s*\d+\s*pcs?\.?\)|\s*\((?:[A-Za-z ]{0,12}x\s?)?\d+\s*(?:pcs?\.?|pieces)?\)|\s+x\s?\d+|\s+\d+\s*pcs\.?)\s*$"


def name_key(name, brand):
    """A name as the schema writes it: no brand in front, no trailing pack count or bag callout, no punctuation."""
    if not isinstance(name, str):
        return None
    s = re.sub(PACK_COUNT, "", name.strip()).strip()
    if isinstance(brand, str):
        slug = brand.split("/")[-1].replace("-", " ")
        if s.casefold().startswith(slug.casefold()):
            s = s[len(slug):]
    return re.sub(r"[^0-9a-z]", "", unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().casefold())


LISTING = re.compile(r"\(\s*\d+\s*\)|\bx\s?\d+\b|\b\d+\s?pcs\b|\b\d{5,}\b", re.I)


TAMIYA_JA = re.compile(r"^(https?://(?:www\.)?tamiya\.com)/japan/products/([^/?#]+/index\.html?)$")


def english_twin(url):
    """The English address of a Tamiya Japanese item page (/japan/products/<n>/index.html -> /english/products/...), else None.
    The tools' link_tamiya_english points a link at the English page of the same item where one is cached: no loss."""
    m = TAMIYA_JA.match(url or "")
    return f"{m.group(1)}/english/products/{m.group(2)}" if m else None


def canonical_removal(o, n, k, row):
    """Why a removed value is not a loss: the schema moved it or wrote it another way. None when it is a loss."""
    c = canon(row)
    if k in ("seen_by", "seen_by_source") and any(f in n for f in ("released", "year", "announced")):
        return "seen_by dropped: a real date now stands"
    if k == "former_names" and isinstance(row, str):   # before "moved": the current name of the head is the same value
        if name_key(row, o.get("brand")) == name_key(n.get("name"), n.get("brand")):
            return "former name is the current name"
        if LISTING.search(row):
            return "listing line, never a former name"
    for k2, v2 in n.items():   # moved: the other field gained the value (it did not hold it before)
        if k2 == k:
            continue
        had = o.get(k2, MISSING)
        if (canon(v2) == c or (isinstance(v2, list) and any(canon(x) == c for x in v2))) and \
                not (canon(had) == c or (isinstance(had, list) and any(canon(x) == c for x in had))):
            return f"moved to {k2}"
    return None


UNSOURCED_PART = ("part added or changed with no documents, links or sources; run "
                  "HOBBYDEX_RC=<worktree> hobbydex-link run link_part_sources.py --tools <tools> first")


NAME_WITHOUT_SOURCE = ("part named by its number now has a real name but no name_source (manufacturer, manual, dealer, ocr "
                       "or owner): say where the name comes from")


def gained_name_without_source(o, n):
    """A part stored with its number as the name (or none) that now has another name and no name_source."""
    num = n.get("number")
    if not num or n.get("name") is None or is_number_name(n.get("name"), num) or n.get("name_source"):
        return False
    return o.get("name") is None or is_number_name(o.get("name"), o.get("number")) or is_number_name(o.get("name"), num)


def has_provenance(rec):
    """A record names a document, a link or a source: where its values come from."""
    return any(rec.get(k) for k in ("documents", "links", "sources"))


def kind_rows(ck):
    """One row per entity type: records and values by change, and the regressions."""
    rows = []
    for kind in sorted({k for k, _ in ck.counts} | set(ck.recs)):
        vals = collections.Counter()
        for (kk, f), c in ck.counts.items():
            if kk == kind and f != "(record)":
                vals.update(c)
        r = ck.recs[kind]
        rows.append(dict(kind=kind, rec_added=r["added"], rec_removed=r["removed"], rec_changed=r["changed"],
                         added=vals["added"], removed=vals["removed"], changed=vals["changed"],
                         regressions=sum(c["regressions"] for (kk, _), c in ck.counts.items() if kk == kind)))
    return rows


def kind_table(rows):
    out = [f"  {'entity':<10} {'records +':>10} {'-':>8} {'~':>8} | {'values +':>10} {'-':>9} {'~':>9} | {'regressions':>11}"]
    for r in rows:
        out.append(f"  {r['kind']:<10} {r['rec_added']:>10} {r['rec_removed']:>8} {r['rec_changed']:>8} |"
                   f" {r['added']:>10} {r['removed']:>9} {r['changed']:>9} | {r['regressions']:>11}")
    return out


def field_rows(ck):
    """Fields with any change, regressions first, then the most removed or changed."""
    rows = [(k, c) for k, c in ck.counts.items() if c["added"] or c["removed"] or c["changed"] or c["regressions"]]
    return sorted(rows, key=lambda kv: (-kv[1]["regressions"], -(kv[1]["removed"] + kv[1]["changed"]), kv[0]))


EXIT_REGRESSIONS = 3   # regressions to judge: an answer, kept apart from 1 (a crash) and 2 (could not run)


def result_word(regs, expected):
    """The JSON "result": clean, expected or regressions."""
    if not regs:
        return "clean"
    return "expected" if expected is not None else "regressions"


def verdict(ck, expected):
    regs = [e for e in ck.events if e["regression"]]
    if not regs:
        return "no regressions"
    if expected is not None:
        return f"{len(regs)} regressions, expected: {expected}"
    return f"{len(regs)} regressions"


def body_reason(path):
    """The reason of a 'Regressions: expected' line, "" when the line has none, None when there is no such line."""
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^\s*Regressions:\s*expected\b[\s:.\-]*(.*?)\s*$", line)
        if m:
            reason = m.group(1)
            if not reason:
                reason = next((x.strip() for x in lines[i + 1:] if x.strip()), "")
            return reason
    return None


def write_markdown(ck, path, base, head, verdict_text):
    cell = lambda x: str(x).replace("|", "\\|").replace("\n", " ")
    md = ["### Data regression check", "",
          f"`{base[:10]}` to `{head[:10]}`: **{cell(verdict_text)}**", "",
          *[f"Note: {cell(n)}" for n in ck.notes], *([""] if ck.notes else []),
          "| entity | records added | removed | changed | values added | removed | changed | regressions |",
          "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for r in kind_rows(ck):
        md.append(f"| {r['kind']} | {r['rec_added']} | {r['rec_removed']} | {r['rec_changed']} | {r['added']} | "
                  f"{r['removed']} | {r['changed']} | {r['regressions']} |")
    regs = [e for e in ck.events if e["regression"]]
    if regs:
        md += ["", "| record | field | change | old | new | why |", "|---|---|---|---|---|---|"]
        for e in regs[:100]:
            md.append(f"| {cell(e['id'])} | {cell(e['field'])} | {e['change']} | {cell(e['old'])} | "
                      f"{cell(e['new'])} | {cell(e['reason'])} |")
        if len(regs) > 100:
            md.append(f"\n{len(regs) - 100} more in the job log.")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")


def main():
    ap = argparse.ArgumentParser(description="Data regression check of a change to data/ (see the module docstring).")
    ap.add_argument("--base", default="origin/main", help="the revision the change is based on (its merge base is used)")
    ap.add_argument("--head", default="HEAD", help="the revision with the change")
    ap.add_argument("--body", help="file with the PR description (a 'Regressions: expected' line lets regressions through)")
    ap.add_argument("--report", help="write every removed and changed value to this file")
    ap.add_argument("--json", help="write the result as JSON to this file")
    ap.add_argument("--markdown", help="write a summary in Markdown (for the job summary)")
    args = ap.parse_args()
    try:
        head = git("rev-parse", "--verify", "-q", args.head + "^{commit}").strip()
        base = git("merge-base", args.base, head).strip()
        ck = Check(base, head).run()
    except RuntimeError as e:
        print(f"regression check could not run: {e}", file=sys.stderr)
        sys.exit(2)
    expected = None
    if args.body:
        reason = body_reason(args.body)
        if reason:
            expected = reason
        elif reason == "":
            print("'Regressions: expected' has no reason; the regressions still fail the check.")
    regs = [e for e in ck.events if e["regression"]]
    text = verdict(ck, expected)
    print(f"Data regression check: base {base[:10]}, head {head[:10]}")
    print("\n".join(kind_table(kind_rows(ck))))
    for note in ck.notes:
        print(f"Note: {note}")
    rows = field_rows(ck)
    if rows:
        print(f"\nFields with changes ({len(rows)}; the report file has all)")
        print(f"  {'entity/field':<30} {'added':>7} {'removed':>8} {'changed':>8} {'regressions':>12}")
        for (kind, f), c in rows[:FIELD_ROWS_LOG]:
            print(f"  {kind + '/' + f:<30} {c['added']:>7} {c['removed']:>8} {c['changed']:>8} {c['regressions']:>12}")
    if regs:
        print(f"\nRegressions ({len(regs)}):")
        for e in regs:
            print(f"  {e['id']} {e['field']} {e['change']}: {e['old']} -> {e['new']} ({e['reason']})")
    others = [e for e in ck.events if not e["regression"]]
    if others:
        print(f"\nRemoved or changed, not regressions: {len(others)} (the report file lists them)")
        for e in others[:25]:
            print(f"  {e['id']} {e['field']} {e['change']}: {e['old']} -> {e['new']} ({e['reason']})")
    print(f"\nResult: {text}")
    if regs and expected is None:
        print("To let these through, add a line 'Regressions: expected' with the reason to the PR description.")
    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            for e in ck.events:
                f.write("\t".join(["REGRESSION" if e["regression"] else "ok", e["kind"], e["id"], e["field"],
                                   e["change"], e["old"], e["new"], e["reason"]]) + "\n")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(dict(base=base, head=head, result=result_word(regs, expected), regressions=regs, expected=expected, notes=ck.notes,
                           counts={f"{k}/{f}": dict(c) for (k, f), c in ck.counts.items()}),
                      f, indent=1, ensure_ascii=True)
    if args.markdown:
        write_markdown(ck, args.markdown, base, head, text)
    from check_ids import done   # the counts of the unit's end line (the tools' joblog, HOBBYDEX_TOOLS)
    done(regressions=len(regs), changes=len(ck.events), expected=int(expected is not None))
    sys.exit(EXIT_REGRESSIONS if regs and expected is None else 0)


if __name__ == "__main__":
    main()
