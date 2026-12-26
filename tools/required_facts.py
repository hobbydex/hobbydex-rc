"""The required facts of a part category (data/required-facts.toml): which a part has, which it lacks, which its source
does not state. Read by the invariants (tests/invariants/test_required_facts.py) and imported by hobbydex-tools (the
daily metrics, the importers and the descriptor engine), so the rules live in one place.

    import required_facts as rf
    reg = rf.load()                          # {category: Category}
    rf.missing(part, reg, specs)             # fact ids the part lacks and marks neither unstated nor unchecked
    rf.mark_unstated(part, source, reg, specs)   # set `unstated` for every fact the part lacks: the page that was read
                                             # (an https URL or a doc id; brand=: an http-only maker site) states none
    rf.mark_unchecked(part, source, reg, specs)  # set `unchecked`: the part's page, not yet looked at for the facts
    rf.confirm_unstated(part, facts)         # a check of the cited page found no value: unchecked becomes unstated
    rf.drop_stale(part, reg, specs)          # a writer that fills a fact, or takes the part out of its scope, drops
                                             # its marker (either kind)

`specs` maps a spec id to its record (the specs a part is `equivalent_to` are read for its facts); pass {} when there
are none at hand, and a fact that only a spec gives is then counted as missing.
"""
import os, re, tomllib, urllib.parse
from dataclasses import dataclass, field

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTRY = os.path.join("data", "required-facts.toml")
FACT_ID = re.compile(r"^[a-z][a-z0-9-]*$")


@dataclass
class Fact:
    fact: str
    label: str
    any: list
    when: dict = field(default_factory=dict)


@dataclass
class Category:
    category: str
    facts: list
    exclude_name: object = None   # a compiled regex, or None
    when: dict = field(default_factory=dict)
    include_name: object = None   # a compiled regex, or None: the item itself although exclude_name matches
    marks: list = field(default_factory=list)   # fields only this category's parts carry (the importer contract)

    def fact(self, fid):
        return next((f for f in self.facts if f.fact == fid), None)


def _name_regex(cat, t, key):
    """The compiled regex of a category's exclude_name or include_name, None without one."""
    try:
        return re.compile(t[key]) if t.get(key) is not None else None
    except (re.error, TypeError):
        raise ValueError(f"[{cat}] {key} is not a valid regex") from None


def parse(doc):
    """The registry from its parsed TOML; the first malformed entry raises ValueError with what is wrong (validate.py
    prints it; the Rust validator of hobbydex-tools has the same messages)."""
    reg = {}
    for cat, t in doc.items():
        if not isinstance(t, dict) or not isinstance(t.get("facts"), list) or not t["facts"]:
            raise ValueError(f"[{cat}] needs a non-empty facts list")
        ex, inc = (_name_regex(cat, t, key) for key in ("exclude_name", "include_name"))
        when = _when(cat, "", t.get("when"))
        facts = []
        for f in t["facts"]:
            if not isinstance(f, dict):
                raise ValueError(f"[{cat}] a fact is not a table")
            fid = f.get("fact")
            if not isinstance(fid, str) or not FACT_ID.match(fid):
                raise ValueError(f"[{cat}] a fact needs an id of lower-case letters, digits and hyphens")
            if not isinstance(f.get("any"), list) or not f["any"] or not all(isinstance(a, str) and a for a in f["any"]):
                raise ValueError(f"[{cat}] {fid}: any must be a non-empty list of field names or spec/<kind>/")
            if any(x.fact == fid for x in facts):
                raise ValueError(f"[{cat}] {fid} is listed twice")
            label = f.get("label") if isinstance(f.get("label"), str) and f.get("label") else fid
            facts.append(Fact(fid, label, list(f["any"]), _when(cat, fid, f.get("when"))))
        marks = t.get("marks", [])
        if not isinstance(marks, list) or not all(isinstance(m, str) and m for m in marks):
            raise ValueError(f"[{cat}] marks must be a list of field names")
        reg[cat] = Category(cat, facts, exclude_name=ex, include_name=inc, when=when, marks=list(marks))
    return reg


def _when(cat, fid, w):
    if w is None:
        return {}
    if not isinstance(w, dict) or not w or not all(isinstance(v, list) and v for v in w.values()):
        raise ValueError(f"[{cat}]{' ' + fid if fid else ''}: when maps a field to a non-empty list of values")
    return w


def load(root=ROOT):
    """The registry of the checkout at root ({} when the file is not there: an older commit)."""
    path = os.path.join(root, REGISTRY)
    if not os.path.exists(path):
        return {}
    with open(path, "rb") as f:
        try:
            doc = tomllib.load(f)
        except tomllib.TOMLDecodeError as e:
            raise ValueError(f"parse error: {e}") from None
    return parse(doc)


def stated(v):
    """A value that states something: not missing, not an empty string, list or table (false and 0 are stated)."""
    return v is not None and v != "" and v != [] and v != {}


def linked_specs(part):
    """The spec ids the part names in `equivalent_to` and `includes`."""
    out = []
    for key in ("equivalent_to", "includes"):
        for r in part.get(key) or []:
            if isinstance(r, dict) and isinstance(r.get("spec"), str):
                out.append(r["spec"])
    return out


def value(part, name, specs):
    """A field of the part, else of the first spec it is `equivalent_to` that has it."""
    if stated(part.get(name)):
        return part[name]
    for r in part.get("equivalent_to") or []:
        s = specs.get(r.get("spec")) if isinstance(r, dict) else None
        if s and stated(s.get(name)):
            return s[name]
    return None


def has(part, fact, specs):
    for a in fact.any:
        if a.startswith("spec/"):
            if any(s.startswith(a) for s in linked_specs(part)):
                return True
        elif stated(value(part, a, specs)):
            return True
    return False


def _holds(part, when, specs):
    return all(value(part, k, specs) in vs for k, vs in when.items())


def in_scope(part, cat):
    """The part is the item of its category itself (not an accessory its name names; include_name names the item sold with
    one) and meets the category's `when`."""
    name = part.get("name") if isinstance(part.get("name"), str) else ""
    if cat.exclude_name and cat.exclude_name.search(name) and not (cat.include_name and cat.include_name.search(name)):
        return False
    return _holds(part, cat.when, {}) if cat.when else True


def applicable(part, reg, specs):
    """The facts that apply to the part ([] when its category has none, or the part is out of scope)."""
    cat = reg.get(part.get("category"))
    if not cat or not in_scope(part, cat):
        return []
    return [f for f in cat.facts if not f.when or _holds(part, f.when, specs)]


MARKERS = ("unstated", "unchecked")

# the pack count of hardware: no fact of the registry (the invariant hw-no-pack-count counts it), but a part whose own
# page states none marks it the same way, unstated = { pack-count = "<page>" }
PACK_COUNT = "pack-count"
# hardware bought in packs: the pack tools' categories (tools/link_pack_qty.py PAGE_HARDWARE) and the name words of
# a bag of small items or a set (packqty SMALL, set, kit, pack, pair). A single turnbuckle or rod end needs no count.
PACK_SOLD_CATS = {"bearing", "screw", "nut", "washer-shim", "clip", "pin", "ball-end", "o-ring-seal", "turnbuckle", "rod-end"}
PACK_SOLD_NAME = re.compile(r"(?i)screw|bolt|clip|\bpins?\b|shim|washer|\bnuts?\b|locknut|\bballs?\b|bearing|bushing|sleeve"
                            r"|\bo[- ]?rings?\b|\be-?rings?\b|\bc-?rings?\b|rivet|spacer|collar|\bstuds?\b|\b(?:button|truss|countersunk|tapping|philips|grub)\b"
                            r"|\bsets?\b|\bkits?\b|\bpacks?\b|\bpairs?\b|\bbags?\b|\bassort\w*|\bcombo\b")


def sold_in_packs(part):
    """True when a hardware part is one of the small items sold in packs: its category and a name word of a bag or set."""
    return part.get("category") in PACK_SOLD_CATS and PACK_SOLD_NAME.search(part.get("name") or "") is not None


def lacks_pack_count(part):
    """The part is hardware sold in packs with no count (pack_qty), no contents (includes) and no marker for it."""
    return (sold_in_packs(part) and part.get("pack_qty") is None and not part.get("includes")
            and PACK_COUNT not in unstated(part) and PACK_COUNT not in unchecked(part))


def unstated(part):
    u = part.get("unstated")
    return u if isinstance(u, dict) else {}


def unchecked(part):
    """The `unchecked` table: facts a part lacks whose page nobody has looked at for them yet (the refresh net writes
    it); the facts-on-pages sweep reads the page and the marker becomes `unstated` when the page states no value."""
    u = part.get("unchecked")
    return u if isinstance(u, dict) else {}


def status(part, reg, specs):
    """{fact id: "have" | "unstated" | "unchecked" | "missing"} for every fact that applies to the part."""
    marks, open_ = unstated(part), unchecked(part)
    out = {}
    for f in applicable(part, reg, specs):
        out[f.fact] = ("have" if has(part, f, specs) else "unstated" if f.fact in marks
                       else "unchecked" if f.fact in open_ else "missing")
    return out


def missing(part, reg, specs):
    return [k for k, v in status(part, reg, specs).items() if v == "missing"]


def _host(url):
    return (urllib.parse.urlsplit(url).hostname or "").lower().removeprefix("www.")


def http_only_host(brand):
    """The host of the brand's own website when the brand records it as served over http only (`website_http_only =
    true` beside an http:// `website`, docs/schema.md "brand"), else None."""
    if not isinstance(brand, dict) or brand.get("website_http_only") is not True:
        return None
    w = brand.get("website")
    return _host(w) or None if isinstance(w, str) and w.startswith("http://") else None


def valid_source(s, brand=None):
    """A marker's source: an https URL or a doc id; an http URL only on the host of the part's brand's own website when
    that site is http only (`brand` is the brand record), never on another host."""
    if not isinstance(s, str):
        return False
    if s.startswith("https://") or s.startswith("doc/"):
        return True
    h = http_only_host(brand)
    return bool(h) and s.startswith("http://") and _host(s) == h


SOURCE_RULE = "an https URL, a doc id or a page of the brand's http-only website"


def marker_problems(part, reg, specs, brands=None):
    """What is wrong with a part's `unstated` or `unchecked` table: not a table, a fact its category does not list, a
    source that is no valid_source (brands: {brand id: brand record}, for an http-only maker site), or a fact in both
    tables. (A marker beside a fact that is set is stale, not wrong: stale_markers.)"""
    cat = reg.get(part.get("category"))
    brand = (brands or {}).get(part.get("brand"))
    out = []
    for key in MARKERS:
        u = part.get(key)
        if u is None:
            continue
        if not isinstance(u, dict) or not u:
            out.append(f"{key} is not a table of fact = source")
            continue
        for fid, src in sorted(u.items()):
            if fid == PACK_COUNT and part.get("category") in PACK_SOLD_CATS:
                if not valid_source(src, brand):
                    out.append(f"{key} {fid}: source {src!r} is not {SOURCE_RULE}")
            elif not (cat and cat.fact(fid)):
                out.append(f"{key} {fid}: not a required fact of category {part.get('category')}")
            elif not valid_source(src, brand):
                out.append(f"{key} {fid}: source {src!r} is not {SOURCE_RULE}")
    out += [f"unchecked {fid}: also marked unstated" for fid in sorted(set(unstated(part)) & set(unchecked(part)))]
    return out


def stale_markers(part, reg, specs):
    """The facts the part marks (unstated or unchecked) that it has after all (a later source filled them) or that no
    longer apply to it (a shock part that is no longer a complete shock has no length to state): drop_stale removes
    them. A marker of a fact its category does not list is wrong, not stale (marker_problems)."""
    cat = reg.get(part.get("category"))
    marked = set(unstated(part)) | set(unchecked(part))
    if not marked:
        return []
    if PACK_COUNT in marked and part.get("category") in PACK_SOLD_CATS and (
            part.get("pack_qty") is not None or part.get("includes") or not sold_in_packs(part)):
        pack = [PACK_COUNT]
    else:
        pack = []
    if not cat:
        return pack
    apply = {f.fact for f in applicable(part, reg, specs)}
    return pack + sorted(fid for fid in marked if cat.fact(fid) and (fid not in apply or has(part, cat.fact(fid), specs)))


def _drop(part, key, facts):
    table = part.get(key) if isinstance(part.get(key), dict) else {}
    left = {k: v for k, v in table.items() if k not in facts}
    if left:
        part[key] = left
    else:
        part.pop(key, None)


def drop_stale(part, reg, specs):
    """Remove the markers (both kinds) of facts the part has or that no longer apply to it, in place (a table goes when it is empty); returns the
    facts."""
    gone = stale_markers(part, reg, specs)
    if gone:
        for key in MARKERS:
            if key in part:
                _drop(part, key, gone)
    return gone


def mark_unstated(part, source, reg, specs, facts=None, brand=None):
    """Mark the facts the part lacks as not stated by `source` (an https URL or a doc id; an http page of the brand's
    own site when `brand`, the part's brand record, says it is http only), in place; only the given facts when `facts`
    is a list. A marker already there is kept; an `unchecked` marker of the fact becomes this one (the page was read
    now). Returns the facts marked now."""
    if not valid_source(source, brand):
        raise ValueError(f"unstated source {source!r} is not {SOURCE_RULE}")
    want = [k for k, v in status(part, reg, specs).items() if v in ("missing", "unchecked")]
    if facts is not None and PACK_COUNT in facts and lacks_pack_count(part):   # only when asked for: it is no registry fact
        want.append(PACK_COUNT)
    if facts is not None:
        want = [f for f in want if f in facts]
    if want:
        part["unstated"] = {**unstated(part), **{f: source for f in want}}
        if "unchecked" in part:
            _drop(part, "unchecked", want)
    return want


def mark_unchecked(part, source, reg, specs, facts=None, brand=None):
    """Mark the facts the part lacks as not yet looked for on `source` (the part's own page: as for mark_unstated), in
    place; only the given facts when `facts` is a list. A marker of either kind already there is kept. The ratchets
    count the fact as marked, the facts-on-pages sweep still looks for it. Returns the facts marked now."""
    if not valid_source(source, brand):
        raise ValueError(f"unchecked source {source!r} is not {SOURCE_RULE}")
    want = missing(part, reg, specs)
    if facts is not None:
        want = [f for f in want if f in facts]
    if want:
        part["unchecked"] = {**unchecked(part), **{f: source for f in want}}
    return want


def confirm_unstated(part, facts, source=None):
    """A check of the cited page found no value for `facts`: their `unchecked` markers become `unstated` with the same
    page, in place (only those citing `source` when it is given). Returns the facts moved."""
    open_ = unchecked(part)
    moved = [f for f in facts if f in open_ and (source is None or open_[f] == source)]
    if moved:
        part["unstated"] = {**unstated(part), **{f: open_[f] for f in moved}}
        _drop(part, "unchecked", moved)
    return moved
