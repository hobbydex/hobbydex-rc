"""Gap audit: what the data and the site get wrong or leave out, ranked.

Reads data/ directly (TOML) plus the caches the checks need in hobbydex-tools
(the downloaded manuals, the art photo sources, the part classifier). The checks
that read only the data are the data invariants (tests/invariants, docs/invariants.md). Each
check prints a count, five example ids with their hobbydex.com page, and the
fix. The full list of one check: --list NAME. JSON for scripts: --json FILE.

    python3 -I tools/audit.py                    # ranked summary
    python3 -I tools/audit.py --list manual-unlinked
    python3 -I tools/audit.py --json work/audit.json
    python3 -I tools/audit.py --tools ../hobbydex-tools --site ../hobbydex

Exit code 0 when every check ran: this is a to-do list. Exit 1 when a check could not run because something failed (a
hobbydex-tools module that is there but does not load, a tool that crashed): its entry has no count and an "error", and
stderr names it. A check whose input is absent (no --tools checkout) is skipped, not failed. Runs in well under five minutes.
"""
import argparse, collections, csv, importlib.util, json, os, re, subprocess, sys, tomllib, urllib.parse

SITE = "https://hobbydex.com"
HERE = os.path.dirname(os.path.abspath(__file__))
RC = os.path.dirname(HERE)
CONFUSABLE = [frozenset(p) for p in (("5", "6"), ("3", "8"), ("0", "8"), ("1", "7"))]


# the folders every real data checkout has records in: an empty one is a wrong or half-present checkout, never "no holes"
REQUIRED_FOLDERS = ("brands", "kits", "releases", "parts", "documents")


def _raise(err):
    raise err


def walk(top):
    """os.walk that fails on a folder it cannot list (os.walk skips it silently). A top folder that does not exist is
    empty, as before; any other error, at the top or below it, raises."""
    if not os.path.isdir(top):
        if os.path.lexists(top):
            raise NotADirectoryError(f"{top}: not a folder")
        return iter(())
    return os.walk(top, onerror=_raise)


def load(root):
    data = os.path.join(root, "data")
    if not os.path.isdir(data):
        raise SystemExit(f"audit: {data} is not a folder: --rc (or HOBBYDEX_RC) must name a data checkout")
    db = collections.defaultdict(list)
    for folder in ("brands", "kits", "releases", "parts", "documents", "specs", "categories", "companies", "makes", "standards"):
        for dp, _, fs in walk(os.path.join(data, folder)):
            for fn in sorted(fs):
                if fn.endswith(".toml"):
                    path = os.path.join(dp, fn)
                    with open(path, "rb") as f:
                        d = tomllib.load(f)
                    d["_path"] = os.path.relpath(path, root)
                    db[folder].append(d)
    empty = [f for f in REQUIRED_FOLDERS if not db[f]]
    if empty:
        raise SystemExit(f"audit: no records in data/{', data/'.join(empty)} of {root}: a wrong or half-present data "
                         f"checkout, not one without holes")
    return db


def url_for(item):
    i = item["id"]
    kind, _, rest = i.partition("/")
    if kind == "release":
        return f"{SITE}/rc/releases/{rest}/"
    if kind == "kit":
        return f"{SITE}/rc/platforms/{rest}/"
    if kind == "part":
        return f"{SITE}/rc/parts/{rest}/"
    if kind == "doc":
        b = item.get("brand", "").split("/")[-1]
        return f"{SITE}/rc/brands/{b}/" if b else SITE + "/rc/"
    if kind == "brand":
        return f"{SITE}/rc/brands/{rest}/"
    return SITE + "/rc/"


# the per-host English addresses of the maker links: hobbydex-tools tools/data/english_variants.toml (read by link_language_variants.py too)
ENGLISH_MISSING = "hobbydex-tools tools/data/english_variants.toml not found (--tools): the English addresses of the maker links are read from it"
ENGLISH_LINK = re.compile(r"https?://[^\s\"'<>)\]]+")
ERROR_RX = re.compile(r"Fatal error|Call to (?:a )?member function|Parse error:|Uncaught (?:Exception|Error)")   # a PHP error page (the English shop answers so)


# a name read from an English page ("https://rc.kyosho.com/en/32629w.html"): its German-looking words are the maker's
ENGLISH_PAGE = re.compile(r"/en(?:[-_][a-z]{2})?(?:/|\.html?|$)|[?&](?:lang|language)=en\b", re.I)


def german_names(records, german_words):
    """[(record, German words)] of the parts and releases whose name still has German words (german_words:
    hobbydex-tools translate_de.german_words). A name whose source (sources.name) is an English page is the maker's
    English and is not listed (Kyosho's "V.specII Nür")."""
    out = []
    for r in records:
        if not isinstance(r.get("name"), str):
            continue
        src = (r.get("sources") or {}).get("name") if isinstance(r.get("sources"), dict) else None
        if isinstance(src, str) and ENGLISH_PAGE.search(src):
            continue
        words = german_words(r["name"])
        if words:
            out.append((r, words))
    return out


def english_swaps(path):
    """{host: (from, to)} of the swap rules in the English table at path: a maker link under `from` has its English
    address under `to`."""
    with open(path, "rb") as fh:
        hosts = tomllib.load(fh)["hosts"]
    return {r["host"]: (r["from"], r["to"]) for r in hosts if r.get("how") == "swap"}


def non_english(url, swaps):
    """Whether url is a maker link of a host with a swap rule that is not under the English address."""
    host = urllib.parse.urlsplit(url).hostname or ""
    rule = swaps.get(host)
    if not rule:
        return False
    u = url if url.count("/") > 2 else url + "/"
    return u.startswith(rule[0]) and not u.startswith(rule[1])


def english_twin(url, swaps):
    """The English address of a maker link under a swap rule, or None."""
    rule = swaps.get(urllib.parse.urlsplit(url).hostname or "")
    return rule[1] + url[len(rule[0]):] if rule and url.startswith(rule[0]) else None


def has_foreign_link(text, swaps, gone=frozenset(), unavailable=None):
    """Whether a record's text has a non-English maker link with no English twin beside it in the same record.
    A twin the crawl found gone (gone: the URLs the queue marks gone) is no switch: the maker has no such page.
    unavailable(twin, url, text) -> True for a twin that is no English page of the item (the English page failed in the
    crawl, answers with an error, or names none of the record's item numbers): the link stays and is not listed."""
    links = [u for line in text.splitlines() if not line.lstrip().startswith("notes") for u in ENGLISH_LINK.findall(line)]
    here = set(links)
    for u in links:
        twin = english_twin(u, swaps)
        if non_english(u, swaps) and twin not in here and twin not in gone:
            if unavailable and unavailable(twin, u, text):
                continue
            return True
    return False


def english_state(cache, swaps):
    """{url: (status, path)} of the queue rows that are done or failed on the English hosts of the swap rules (read-only)."""
    hosts = sorted({urllib.parse.urlsplit(to).hostname or "" for _, to in swaps.values()})
    crawl = (os.environ.get("HOBBYDEX_CRAWL_DB") or os.path.join(cache, "crawl.db")) if cache else ""   # the daily audit's copy
    if not hosts or not crawl or not os.path.exists(crawl):
        return {}
    import sqlite3
    con = sqlite3.connect("file:%s?mode=ro" % crawl, uri=True)
    try:
        rows = con.execute("select url, status, path from queue where status in ('done', 'failed') and host in (%s)" % ",".join("?" * len(hosts)), hosts).fetchall()
    finally:
        con.close()
    return {u: (s, p) for u, s, p in rows}


def record_numbers(text, url):
    """The item numbers a record's link names: its `number`, the 5-plus digit runs of its id, and of the maker link."""
    nums = set(re.findall(r"(?<!\d)(\d{5,})(?!\d)", url))
    m = re.search(r'^number = "([^"]+)"', text, re.M)
    if m:
        nums.add(m.group(1))
    i = re.search(r'^id = "(.*)"', text, re.M)
    if i:
        nums.update(re.findall(r"(?<!\d)(\d{5,})(?!\d)", i.group(1).rsplit("/", 1)[-1]))
    return nums


def english_unavailable(english):
    """The unavailable() of has_foreign_link for the English addresses in english (url -> (status, path))."""
    def check(twin, url, text):
        st = english.get(twin)
        if st is None:
            return False
        status, path = st
        if status == "failed":
            return True   # the crawl gave up: the maker's English page answers with a server error
        if not path or not os.path.exists(path):
            return False
        page = open(path, "rb").read().decode("utf-8", "replace")
        if ERROR_RX.search(page):
            return True   # a PHP error page in place of the product
        nums = record_numbers(text, url)
        return bool(nums) and not any(re.search(r"(?<!\d)" + re.escape(n) + r"(?!\d)", page) for n in nums)
    return check


def gone_urls(cache, swaps):
    """The URLs the crawl queue marks gone on the English hosts of the swap rules (read-only; empty without a queue)."""
    hosts = sorted({urllib.parse.urlsplit(to).hostname or "" for _, to in swaps.values()})
    crawl = (os.environ.get("HOBBYDEX_CRAWL_DB") or os.path.join(cache, "crawl.db")) if cache else ""   # the daily audit's copy
    if not hosts or not crawl or not os.path.exists(crawl):
        return frozenset()
    import sqlite3
    con = sqlite3.connect("file:%s?mode=ro" % crawl, uri=True)
    try:
        rows = con.execute("select url from queue where status='gone' and host in (%s)" % ",".join("?" * len(hosts)), hosts).fetchall()
    finally:
        con.close()
    return frozenset(u for (u,) in rows)


def near_local(a, b):
    """b is a's number with one or two digits off, each off digit a confusable pair (same length)."""
    if len(a) != len(b) or a == b:
        return False
    diff = [frozenset((x, y)) for x, y in zip(a, b) if x != y]
    return len(diff) <= 2 and all(p in CONFUSABLE for p in diff)


# A cached PDF whose name states no manual kind is a non-manual only when its name says what it is (paint
# safety sheets, battery and safety notices, press releases, product sheets, declarations of conformity). Any other name with no kind
# word (a car-named file such as "300012657_Ducati_Gabel-Set.pdf") is "kind unknown" and stays a gap.
NOT_MANUAL_NAME = re.compile(r"msds|sicherheit|safety|warning|hinweis|akku|battery|lipo|press|news|video|product|"
                             r"datenblatt|data ?sheet|spruehfarbe|paint|flyer|leaflet|declaration|conformity|konformit|"
                             r"catalog|katalog|preis|price|compatib|required.?separately|setting.?sheet|"
                             r"spezifikation|specification|leistungsmerkmale|\u898f\u683c\u66f8|\u89c4\u683c\u4e66|\u304a\u77e5\u3089\u305b|"
                             r"^od\d{4}[a-z]?-20\d{6}-|_qc_20\d{6}[-_](?:doc|reach)|-kd\d+-r\d+-.*box", re.I)
# The \u escapes are Japanese and Chinese words for a spec sheet and a notice (規格書, 规格书, お知らせ). The last pattern is
# Overdose's shop notice ("OD2500-20250922-OD2491-OD3889-o": an item, the date, the items it names): a one-page image
# of "商品に関するお知らせ" (delivery dates of the named parts), never a manual.


def name_slug(path):
    """The file name of a path or address without its extension, lower case, letters and digits only."""
    base = os.path.basename(urllib.parse.unquote(urllib.parse.urlsplit(path).path))
    return re.sub(r"[^a-z0-9]", "", re.sub(r"(?i)\.pdf$", "", base).lower())


def archive_files(docs, resolve):
    """{real path of a cached PDF: [documents]} for the archive documents that carry no file or url of their own (RC
    Documents, Valkyrie): their file is the PDF their listing page links, which resolve(id, doc) returns as (path, why)
    (tools/archive_pdf.py). A document whose PDF is not cached maps nothing; resolve None maps nothing."""
    out = collections.defaultdict(list)
    if resolve is None:
        return out
    for did, d in docs.items():
        if d.get("page") and not d.get("url") and not d.get("file"):
            path = resolve(did, d)[0]
            if path:
                out[os.path.realpath(path)].append(d)
    return out


TRUNCATED = re.compile(r"(?i)^(.*)\.truncated-\d{4}-\d\d-\d\d\.pdf$")


def truncated_full(rel):
    """The path of the complete file of a PDF the crawl set aside as cut short (hobbydex-tools tools/crawl.py
    truncated_aside: <name>.truncated-<YYYY-MM-DD>.pdf), or None for any other file."""
    m = TRUNCATED.match(rel)
    return m.group(1) + ".pdf" if m else None


def archive_copy_of_maker_manual(rel, held):
    """True for an archive scan (manuals/rcscrapyard/<brand>/<name>.pdf) whose name holds the item number of a release of
    that brand that lists the maker's manual (hobbydex-tools tools/import_manual_archives.py: the maker wins, the archive
    copy gets no document); held is the set of (brand slug, number in upper case) of those releases."""
    seg = rel.split("/")
    if len(seg) != 4 or seg[:2] != ["manuals", "rcscrapyard"]:
        return False
    stem = re.sub(r"(?i)\.pdf$", "", seg[3])
    return any((seg[2], t.upper()) in held for t in re.split(r"[^A-Za-z0-9]+", stem) if len(t) >= 4 and re.search(r"\d", t))


def drop_copies_of_linked(cache, unlinked, linked_files):
    """The unlinked cached files (paths relative to the cache) that are not a byte-identical copy of a linked file of the
    same brand (second path part): same size first, then the SHA-256."""
    import hashlib
    def brand(rel):
        return rel.split("/")[1]
    def sha(rel):
        h = hashlib.sha256()
        with open(os.path.join(cache, rel), "rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                h.update(block)
        return h.hexdigest()
    sizes = collections.defaultdict(list)
    for rel in linked_files:
        try:
            sizes[brand(rel), os.path.getsize(os.path.join(cache, rel))].append(rel)
        except OSError:
            pass
    out, known = [], {}
    for rel in unlinked:
        try:
            cands = sizes.get((brand(rel), os.path.getsize(os.path.join(cache, rel))))
            if cands:
                digest = sha(rel)
                if any(known.setdefault(c, sha(c)) == digest for c in cands):
                    continue
        except OSError:
            pass
        out.append(rel)
    return out


def not_manual_name(stem):
    """True when a file name identifies a non-manual (safety sheet, battery notice, press release, product sheet)."""
    return NOT_MANUAL_NAME.search(stem) is not None


# Tamiya item numbers of static kits and other items that are not RC: plastic kits, figures and military (10000-39999),
# aircraft and dinosaur kits (60000-61999), airbrushes, tools, paints, putty, ships (74000-89999). The shop's article
# is 3000 + the item number (cache/manuals/tamiya-de/<article>). Option parts (40000-56999), RC cars and tanks (56-58xxx),
# the 70xxx crawlers and every number the data has as a Tamiya release or part stay in the check.
TAMIYA_STATIC = ((10000, 39999), (60000, 61999), (74000, 89999))


HORIZON_LIST_KINDS = ("exploded_view", "part_list", "manual", "supplement")   # documents that list parts, not pages that sell them
IMAGE_URL = re.compile(r"\.(?:jpe?g|png|gif)$", re.I)


def horizon_no_page(part, docs, gone):
    """True when a Horizon part has no maker page to link: every document that names it is an exploded view, a parts
    list, a manual or a supplement, its seen_by_source is such a document (or a captured product image), and its item
    page answers 404 in the cache (gone: the item numbers with a cached horizon-items/<number>-item.html.http404.txt)."""
    if part.get("number") not in gone or not part.get("documents"):
        return False
    if any(docs.get(d, {}).get("kind") not in HORIZON_LIST_KINDS for d in part["documents"]):
        return False
    src = part.get("seen_by_source")
    if not src or src in docs:
        return not src or docs[src].get("kind") in HORIZON_LIST_KINDS
    return bool(IMAGE_URL.search(src))


def horizon_gone_items(tools):
    """Item numbers whose Horizon item page answered 404 (cache/notes/horizon-items/<number>-item.html.http404.txt)."""
    d = os.path.join(tools, "cache", "notes", "horizon-items")
    suffix = "-item.html.http404.txt"
    return {n[:-len(suffix)] for n in os.listdir(d) if n.endswith(suffix)} if os.path.isdir(d) else set()


def no_car_table(tools_dir):
    """{document id: reason} of hobbydex-tools tools/data/manual_no_car.tsv: manual records that belong to no car or part
    (a charger, a body, a boat). Empty without the file; a row without a reason is an error (rust/hobbydex-audit
    manuals.rs no_car_table reads the same)."""
    path = os.path.join(tools_dir, "tools", "data", "manual_no_car.tsv")
    if not os.path.isfile(path):
        return {}
    out = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh.read().splitlines():
            if not line or line.startswith("#"):
                continue
            cols = line.split("\t")
            if len(cols) < 2 or not cols[1]:
                raise ValueError(f"{path}: no reason in row {line!r}")
            out[cols[0]] = cols[1]
    return out


def tamiya_static_non_rc(rel_path, tamiya_numbers):
    """True when a cached tamiya-de file (rel_path relative to cache/) is a static kit, paint or tool: its item number
    is in TAMIYA_STATIC and no Tamiya release or part of the data has that number, so no release can take the manual."""
    seg = rel_path.replace(os.sep, "/").split("/")
    if len(seg) < 4 or seg[0] != "manuals" or seg[1] != "tamiya-de":
        return False
    m = re.fullmatch(r"3000(\d{5})", seg[2])
    if m is None or m.group(1) in tamiya_numbers:
        return False
    return any(lo <= int(m.group(1)) <= hi for lo, hi in TAMIYA_STATIC)


# what the audit says when cache/gtin_sweep_holes.json is absent: the file is written by `report`, which reads the index `scan` builds
GTIN_HOLES_MISSING = ("hobbydex-tools cache/gtin_sweep_holes.json not found: it is written by tools/gtin_sweep.py report, which needs "
                      "the index: run python3 -I tools/gtin_sweep.py scan, then python3 -I tools/gtin_sweep.py report")


def load_gtin_holes(tools):
    """{record id: [code, label, cached file]} of the barcodes the cache states for a record (hobbydex-tools
    tools/gtin_sweep.py report writes cache/gtin_sweep_holes.json); None when the file is absent."""
    p = os.path.join(tools, "cache", "gtin_sweep_holes.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f).get("holes", {})
    except (OSError, ValueError):
        return None


def load_linker_drift(tools):
    """[(step, files)] of the last daily derive's verify pass (hobbydex-tools tools/derive_fields.py writes
    cache/notes/linker-drift.tsv: step, files changed on a second run over the data it had just derived, date);
    None when the file is absent."""
    p = os.path.join(tools, "cache", "notes", "linker-drift.tsv")
    try:
        with open(p, encoding="utf-8") as f:
            rows = [ln.rstrip("\n").split("\t") for ln in f if ln.strip() and not ln.startswith("step\t")]
    except OSError:
        return None
    return [(r[0], int(r[1])) for r in rows if len(r) >= 2 and r[1].isdigit()]


CHILD_TIMEOUT = 3600   # seconds a tool the audit runs may take; past it the check says "child timed out" and the audit goes on.
# A cold maker link dry run (hobbydex-linkmaker) took about 21 minutes in Python; the limit leaves room.


def run_child(args, timeout=CHILD_TIMEOUT, **kw):
    """subprocess.run for a tool the audit runs: the captured result, or None when the tool runs past timeout
    (subprocess kills it). A hung child must not hang the audit: the check reports the timeout instead."""
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout, **kw)
    except subprocess.TimeoutExpired:
        names = [os.path.basename(a) for a in args if a.endswith(".py")]
        print(f"child timed out after {timeout} s: {' '.join(names)}", file=sys.stderr)
        return None


def linkers_that_would_change(drift):
    """Lines "<step>: <n> files" for each wired linker that changed data when run again over derived data (it should change none)."""
    return [f"{step}: {n} files" for step, n in drift if n]


def gtin_in_cache_not_stored(holes, by_id):
    """Ids of the records the sweep found a barcode for in the cache that still have no gtin."""
    return sorted(i for i in holes if i in by_id and not by_id[i].get("gtin"))


def check_spans(tools, environ=None):
    """A recorder of the checks as spans (hobbydex-tools docs/observability.md, Traces): each check() call ends the
    span "check <name>" that began where the previous one ended (the work between two checks is the next check's),
    under the span TRACEPARENT names (the audit job's "python audit" part). None without TRACEPARENT or tools/otel.py:
    then nothing is recorded."""
    e = os.environ if environ is None else environ
    m = re.fullmatch(r"[0-9a-f]{2}-([0-9a-f]{32})-([0-9a-f]{16})-[0-9a-f]{2}", (e.get("TRACEPARENT") or "").strip())
    path = os.path.join(tools, "tools", "otel.py")
    if not m or not os.path.isfile(path):
        return None
    spec = importlib.util.spec_from_file_location("otel", path)
    otel = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(otel)
    import secrets, time
    trace, parent = m.group(1), m.group(2)
    last = [time.time()]

    def record(name, count):
        now = time.time()
        otel.span(trace, secrets.token_hex(8), parent, f"check {name}", last[0], now, {"check": name, "count": count},
                  service="hobbydex-audit")
        last[0] = now
    record.otel = otel   # the module that sends them (tests read what it was given)
    return record


def load_tool_module(tools, name, errors):
    """hobbydex-tools tools/<name>.py as a module, with tools/ on the import path while it loads. None when the file is
    absent (a checkout without it: the checks that need it say so). A file that is there and fails to load is an error:
    errors[name] gets "<type>: <message>", and the audit reports the checks that need it as failed and exits 1, never a
    count from a fallback rule."""
    tdir = os.path.join(tools, "tools")
    path = os.path.join(tdir, name + ".py")
    if not os.path.exists(path):
        return None
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, tdir)
    try:
        spec.loader.exec_module(mod)
        return mod
    except Exception as e:
        errors[name] = f"{type(e).__name__}: {e}"
        print(f"error: hobbydex-tools tools/{name}.py failed to load ({errors[name]}); the checks that need it fail",
              file=sys.stderr)
        return None
    finally:
        sys.path.remove(tdir)


def load_failed(tools, *names):
    """The fix line of a check that cannot run because a module it needs failed to load (load_tool_module), or None."""
    bad = [f"tools/{n}.py ({tools['load_errors'][n]})" for n in names if n in tools.get("load_errors", {})]
    return f"not run: hobbydex-tools {', '.join(bad)} failed to load" if bad else None


def failed_result(why):
    """A check that could not run: no count, and an error the run reports (exit 1)."""
    return {"fix": why, "count": None, "examples": [], "all": [], "error": why}


def load_tools(tools):
    """The modules and cache files of hobbydex-tools the Python checks read (None when absent). load_errors names each
    module that is there but failed to load, with its error."""
    out = {"cache": None, "near": None, "english_table": None, "load_errors": {}}
    errors = out["load_errors"]
    english = os.path.join(tools, "tools", "data", "english_variants.toml")
    if os.path.isfile(english):
        out["english_table"] = english
    os.environ.setdefault("HOBBYDEX_RC", RC)   # the tools' paths.py (manual_link_rules, translate_de import it) reads the data checkout
    out["doc_links"] = load_tool_module(tools, "sync_doc_links", errors)   # the holds and pairs: one definition for both
    # the kind a manual's file name states (tools/manual_link_rules.py): None for safety sheets, press releases, gear
    # tables; file_url: a cached copy's address by its name (the linker's rule)
    out["manual_mod"] = load_tool_module(tools, "manual_link_rules", errors)
    out["manual_kind"] = out["manual_mod"].kind_from_name if out["manual_mod"] else None
    for mname in ("name_shop", "translate_de"):   # the shop-text cleaner and the German glossary the importers use
        out[mname] = load_tool_module(tools, mname, errors)
    ocr = load_tool_module(tools, "ocr_numbers", errors)   # absent: the local rule (near_local) is used instead
    out["near"] = ocr.near if ocr else None
    # the PDFs a maker's product page lists, held against the data (tools/maker_page_docs.py)
    out["maker_page_docs"] = load_tool_module(tools, "maker_page_docs", errors)
    out["text_layer"] = os.path.join(tools, "cache", "notes", "tamiya", "text-layer-numbers.tsv")
    out["gtin_holes"] = load_gtin_holes(tools)
    out["linker_drift"] = load_linker_drift(tools)
    cache = os.path.realpath(os.path.join(tools, "cache"))   # the queue's paths are real paths
    if os.path.isdir(os.path.join(cache, "manuals")):
        out["cache"] = cache
    # the PDF an archive document's listing page links (RC Documents, Valkyrie: tools/archive_pdf.py resolve)
    ap = load_tool_module(tools, "archive_pdf", errors)
    out["archive_resolve"] = ap.resolve if ap else None
    return out


def text_layer_numbers(path):
    """The numbers a maker text layer prints: the first column of cache/notes/<brand>/text-layer-numbers.tsv
    (written by tools/ocr_numbers.py --build-text). A missing file gives none."""
    if not path or not os.path.exists(path):
        return set()
    out = set()
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("#") or line.startswith("number\t") or not line.strip():
                continue
            out.add(line.split("\t")[0])
    return out


def reviewed_distinct(path):
    """The Tamiya numbers reviewed as two different parts (data/reviewed-distinct.toml: a [[reviewed]] table per
    number, with its name, manual and page). A missing file gives none."""
    if not os.path.exists(path):
        return set()
    with open(path, "rb") as fh:
        return {r["number"] for r in tomllib.load(fh).get("reviewed", [])}


def usa_spare_reviewed(path):
    """The (part, Tamiya USA page) pairs checked by eye (data/usa-spare-reviewed.toml: a [[reviewed]] table per pair
    with its verdict and evidence). A missing file gives none."""
    if not os.path.exists(path):
        return set()
    with open(path, "rb") as fh:
        return {(r["part"], r["usa"]) for r in tomllib.load(fh).get("reviewed", [])}


def both_reviewed(a, b, reviewed):
    """Both numbers of a pair are reviewed as two different parts (reviewed_distinct): not a misread of each other."""
    return str(a["number"]) in reviewed and str(b["number"]) in reviewed


def printed_pair(a, b, printed):
    """Both numbers of a twin pair are printed in a maker text layer: two parts, not one misread number."""
    return str(a["number"]) in printed and str(b["number"]) in printed


def maker_page_checks(tools_root, examples):
    """maker-page-unlinked and maker-link-page-gone from the maker link writer's dry run (hobbydex-tools
    cache/bin/hobbydex-linkmaker --dry-run --json, the services' build; the daily derive step links or prunes them).
    A missing binary, a failed run or a timeout gives both checks no count and says why; a failed run or a timeout is an
    error of the run (failed_result)."""
    lmp = os.path.join(tools_root, "cache", "bin", "hobbydex-linkmaker")
    def none(why, failed=False):   # failed: the run broke (an error the audit reports), not an absent input
        return {name: failed_result(why) if failed else {"fix": why, "count": None, "examples": [], "all": []}
                for name in ("maker-page-unlinked", "maker-link-page-gone")}
    if not os.path.exists(lmp):
        return none("hobbydex-tools cache/bin/hobbydex-linkmaker not found (--tools: the services' build of the maker link writer)")
    run = run_child([lmp, "--dry-run", "--json", "--rc", RC, "--tools", tools_root], cwd=tools_root)
    if run is None:   # the child timed out: no counts, and the check says so
        return none("child timed out (hobbydex-linkmaker --dry-run)", failed=True)
    if run.returncode != 0:   # a failed dry run is no count of 0
        return none(f"hobbydex-linkmaker --dry-run failed (exit {run.returncode}): {run.stderr.strip()[-300:]}", failed=True)
    report = json.loads(run.stdout)
    unlinked = {b: c["linked"] for b, c in report["brands"].items() if c["linked"]}
    pruned = dict(report["gone"])
    flagged = [{"id": r[1], "url": r[4]} for r in report["sample"]]   # brand, number, name, title, url, file
    return {
        "maker-page-unlinked": {
            "fix": "run hobbydex-linkmaker --apply (the daily derive step does it); a cached 200 page that names the part gives it the link",
            "count": sum(unlinked.values()), "examples": flagged[:examples],
            "all": sorted({r["id"] for r in flagged}), "per_brand": sorted(unlinked.items(), key=lambda x: -x[1])},
        "maker-link-page-gone": {
            "fix": "the crawl has the page as 404 on a recheck; the daily derive step marks the link gone (hobbydex-linkmaker) and an archive link follows once a capture is cached",
            "count": sum(pruned.values()), "examples": [], "all": [], "per_brand": sorted(pruned.items(), key=lambda x: -x[1])},
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tools", default=os.path.join(RC, "..", "hobbydex-tools"))
    ap.add_argument("--site", default=os.path.join(RC, "..", "hobbydex"), help="the site checkout (unused here: spec-no-bag-drawing, which reads its hardware drawings, is the Rust audit's; the daily job passes it to both)")
    ap.add_argument("--list", metavar="CHECK", help="every id one check flags")
    ap.add_argument("--json", metavar="FILE", help="write the full result as JSON")
    ap.add_argument("--examples", type=int, default=5)
    args = ap.parse_args()
    sys.stdout.reconfigure(errors="backslashreplace")
    os.chdir(RC)
    tools = load_tools(os.path.abspath(args.tools))   # before the records: the classifier's workers fork from a small heap
    db = load(RC)
    by_id = {}
    for k in db:
        for d in db[k]:
            if "id" in d:
                by_id[d["id"]] = d
    kits = {d["id"]: d for d in db["kits"]}
    rels = db["releases"]
    parts = db["parts"]
    docs = {d["id"]: d for d in db["documents"]}
    brands = {d["id"]: d for d in db["brands"]}
    rels_of_kit = collections.defaultdict(list)
    for r in rels:
        rels_of_kit[r.get("kit")].append(r)
    doc_rels = collections.defaultdict(set)   # doc id -> release ids that list it
    for r in rels:
        for dd in r.get("documents", []):
            doc_rels[dd].add(r["id"])
    horizon = {b["id"] for b in brands.values() if b.get("owner") == "company/horizon-hobby"}
    results = {}
    spans = check_spans(os.path.abspath(args.tools))

    def check(name, fix, items, count=None, **extra):
        """items: a list of records (or ids) flagged; count defaults to len(items)."""
        ids = [x if isinstance(x, str) else x["id"] for x in items]
        recs = [{"id": i, "url": url_for(by_id.get(i, {"id": i}))} for i in sorted(set(ids))]
        results[name] = {"fix": fix, "count": len(set(ids)) if count is None else count, "examples": recs[:args.examples], "all": sorted(set(ids)), **extra}
        if spans:
            spans(name, results[name]["count"])

    # 6. downloaded manuals (hobbydex-tools cache/manuals) not linked to a release
    manual_failed = load_failed(tools, "manual_link_rules", "archive_pdf")   # their rules decide which files are gaps
    if tools["cache"] and manual_failed:
        results["manual-unlinked"] = failed_result(manual_failed)
    elif tools["cache"] and not tools["manual_mod"]:   # without the rules every file would count: no count instead
        results["manual-unlinked"] = {"fix": "hobbydex-tools tools/manual_link_rules.py not found (--tools)", "count": None,
                                      "examples": [], "all": []}
    elif tools["cache"]:
        # cache/manuals/** and cache/notes/<brand>/pdf/**; paths are relative to cache/
        pdf_dirs = [os.path.join(tools["cache"], "manuals")]
        notes = os.path.join(tools["cache"], "notes")
        if os.path.isdir(notes):
            pdf_dirs += [os.path.join(notes, b, "pdf") for b in sorted(os.listdir(notes)) if os.path.isdir(os.path.join(notes, b, "pdf"))]
        cached = []
        for top in pdf_dirs:
            for dp, _, fs in walk(top):
                for fn in fs:
                    if fn.lower().endswith(".pdf"):
                        cached.append(os.path.relpath(os.path.join(dp, fn), tools["cache"]))
        # a doc is linked when a release or a part lists it, or when it lists a kit (a maker's manual of the platform:
        # docs/schema.md "kits")
        on_part = {dd for p in parts for dd in p.get("documents", [])}
        linked_docs = set(doc_rels) | on_part | {d["id"] for d in docs.values() if d.get("kits")}
        no_car, no_car_counts = no_car_table(os.path.abspath(args.tools)), collections.Counter()
        # the crawl queue maps each cached file to the URL it came from
        url_of = {}
        crawl = os.environ.get("HOBBYDEX_CRAWL_DB") or os.path.join(tools["cache"], "crawl.db")   # the daily audit's copy
        if os.path.exists(crawl):
            import sqlite3
            con = sqlite3.connect("file:%s?mode=ro" % crawl, uri=True)
            for path, url in con.execute("select path, url from queue where kind='pdf'"):
                url_of.setdefault(os.path.relpath(path, tools["cache"]) if path.startswith(tools["cache"]) else path, url)
            con.close()
        # a copy cached under another item's number has no crawl row of its own: its address is the row of its name
        # (tools/manual_link_rules.py file_url), so a document linked through one copy links every copy
        lmn = tools["manual_mod"]
        urls_by_name = lmn.queue_urls_by_name(tools["cache"]) if lmn and hasattr(lmn, "file_url") else {}
        # a record's file name and its URL's file name match a cached copy whatever the case: the maker's own copy of a
        # manual is named "BD8_Manual_English.pdf" on the CDN and "bd8-manual-english.pdf" in the cache
        by_name = collections.defaultdict(list)
        by_url = collections.defaultdict(list)       # the full address, as before
        by_url_name = collections.defaultdict(list)  # the address's file name, the same brand only
        by_slug = collections.defaultdict(list)      # (brand, file name in letters and digits only): the cache writes
        # "dp-yd4-160612.pdf" for the maker's "dp_yd4_160612.pdf"
        for d in docs.values():
            if d.get("file"):
                by_name[os.path.basename(d["file"]).lower()].append(d)
                by_slug[d.get("brand"), name_slug(d["file"])].append(d)
            if d.get("url"):
                by_url[d["url"]].append(d)
                by_url_name[os.path.basename(urllib.parse.urlsplit(d["url"]).path).lower()].append(d)
                by_slug[d.get("brand"), name_slug(urllib.parse.urlsplit(d["url"]).path)].append(d)
        # a linked archive document (no file of its own) is linked to the PDF its listing page gives it
        arch_by_path = archive_files({i: d for i, d in docs.items() if i in linked_docs}, tools["archive_resolve"])
        unlinked = []
        linked_files = []    # cached files a linked document matches (by name or address): their copies count as linked
        via_archive = 0      # cached files a linked archive document's listing page gives as its file
        not_manuals = 0      # the name says it is a safety sheet, battery notice, press release or product sheet
        not_rc = 0           # a static kit, paint or tool of Tamiya that no release or part of the data has (tamiya_static_non_rc)
        kind_unknown = 0     # the name states no manual kind and says nothing else: still a gap, counted apart
        tamiya_numbers = {str(x.get("number")) for x in rels + parts if x.get("brand") == "brand/tamiya" and x.get("number")}
        truncated = truncated_no_full = 0   # PDFs the crawl set aside as cut short (tools/crawl.py truncated_aside)
        archive_maker_held = 0   # RC Scrapyard scans of a release that lists the maker's manual (the maker wins)
        maker_held = {(r["brand"].split("/", 1)[1], str(r["number"]).upper()) for r in rels
                      if r.get("number") and str(r.get("brand", "")).startswith("brand/")
                      and any(docs.get(d, {}).get("kind") == "manual" and str(docs.get(d, {}).get("publisher", "")).startswith("brand/")
                              for d in r.get("documents", []))}
        for rel_path in cached:
            full = truncated_full(rel_path)
            if full:
                truncated += 1
                if not os.path.isfile(os.path.join(tools["cache"], full)):
                    truncated_no_full += 1
                continue
            name = os.path.basename(rel_path)
            url = url_of.get(rel_path) or (lmn.file_url(os.path.join(tools["cache"], rel_path), {}, urls_by_name)
                                           if lmn and hasattr(lmn, "file_url") else None)
            # a URL's file name counts within the cached file's brand only: "manual.pdf" is a name of many makers
            mine = "brand/" + rel_path.split("/")[1]
            same_brand_url = [d for d in by_url_name.get(os.path.basename(urllib.parse.urlsplit(url).path).lower(), [])
                              if d.get("brand") == mine] if url else []
            ds = by_name.get(name.lower(), []) + (by_url.get(url, []) if url else []) + same_brand_url
            if len(name_slug(name)) >= 8:
                ds = ds + [d for d in by_slug.get((mine, name_slug(name)), []) if d not in ds]
            arch = arch_by_path.get(os.path.realpath(os.path.join(tools["cache"], rel_path)), [])
            if arch:
                via_archive += 1
                ds = ds + [d for d in arch if d not in ds]
            if not ds and archive_copy_of_maker_manual(rel_path, maker_held):
                archive_maker_held += 1
                continue
            stem = re.sub(r"(?i)\.pdf$", "", name)
            if not any(d["id"] in linked_docs for d in ds):
                if why := next((no_car[d["id"]] for d in ds if d["id"] in no_car), None):
                    no_car_counts[why] += 1   # a record that belongs to no car or part: counted by its reason
                    continue
                # the linker leaves a file with no kind word alone; only a file named as a non-manual is not a gap
                if not ds and tamiya_static_non_rc(rel_path, tamiya_numbers):
                    not_rc += 1
                    continue
                if not ds and tools["manual_kind"] and tools["manual_kind"](stem) is None:
                    if not_manual_name(stem):
                        not_manuals += 1
                        continue
                    kind_unknown += 1
                unlinked.append(rel_path)
            else:
                linked_files.append(rel_path)
        # a byte-identical copy (same brand, size and checksum) of a linked document's file is linked too: the cache keeps
        # copies under other names ("b6d-2016-thielke-jc-spring.pdf" next to "90012-B6D_2016_Thielke_JC_Spring.pdf")
        n_before = len(unlinked)
        unlinked = drop_copies_of_linked(tools["cache"], unlinked, linked_files)
        copies = n_before - len(unlinked)
        check("manual-unlinked", "add the cached manual as a document (file, page, url) and list it in its release's documents; a document listed by a part or matched by its URL counts as linked, and so does the PDF a linked archive document's listing page gives",
              [{"id": u} for u in unlinked], count=len(unlinked), _unlinked_ids=unlinked[:5],
              detail=f"{kind_unknown} of them name no manual kind (kind unknown: read the cover or the name); "
                     f"{not_manuals} cached PDFs named as safety sheets, notices, press releases or product sheets are left out; "
                     f"{not_rc} cached Tamiya manuals of static kits, paints and tools (not RC: no Tamiya release or part has the number) are left out; "
                     f"{copies} byte-identical copies of a linked document's file (same brand, size and checksum) count as linked; "
                     f"{via_archive} cached PDFs are the file a linked archive document's listing page gives (counted as linked); "
                     f"{truncated} PDFs the crawl set aside as cut short (.truncated-<date>.pdf) are left out, {truncated_no_full} of "
                     f"them with no complete copy cached (fetch again); {archive_maker_held} RC Scrapyard scans of a release that "
                     f"lists the maker's manual are left out (the maker wins)"
                     + (f"; files of records that belong to no car (tools/data/manual_no_car.tsv) are left out: "
                        + ", ".join(f"{n} {why}" for why, n in sorted(no_car_counts.items())) if no_car_counts else ""))
        # keep the list ids as paths; url points at the brand
        res = results["manual-unlinked"]
        res["examples"] = [{"id": u, "url": SITE + "/rc/brands/" + u.split("/")[1] + "/"} for u in unlinked[:args.examples]]
    else:
        results["manual-unlinked"] = {"fix": "hobbydex-tools cache not found (--tools)", "count": None, "examples": [], "all": []}

    # 10. parts with a cached maker product page but no maker link, and maker links to pages the crawl has as 404
    results.update(maker_page_checks(os.path.abspath(args.tools), args.examples))

    # 9b. barcodes the cache states for a record that has no gtin (tools/gtin_sweep.py in hobbydex-tools finds them)
    if tools["gtin_holes"] is not None:
        miss = gtin_in_cache_not_stored(tools["gtin_holes"], by_id)
        check("gtin-in-cache-not-stored", "rerun the barcode linker in hobbydex-tools (hobbydex-link run link_gtin.py; a barcode a cached page states for exactly this number); if it does not take it, the importer misses that page format: fix the class (tools/gtin_sweep.py report writes the file it lists)",
              miss)
        results["gtin-in-cache-not-stored"]["examples"] = [{"id": i, "url": url_for(by_id[i]), "gtin": tools["gtin_holes"][i][0], "file": tools["gtin_holes"][i][2]} for i in miss[:args.examples]]
    else:
        results["gtin-in-cache-not-stored"] = {"fix": GTIN_HOLES_MISSING, "count": None, "examples": [], "all": []}

    # 9c. a wired linker that would change data (the daily derive runs each one twice; the second run must change nothing)
    if tools["linker_drift"] is not None:
        drift = linkers_that_would_change(tools["linker_drift"])
        check("linker-would-change", "a linker in hobbydex-tools tools/derive_fields.py changed data on its second run over the same data (cache/notes/linker-drift.tsv): it is not idempotent; fix it to write only empty fields, or take it out of the derive",
              drift)
        results["linker-would-change"]["examples"] = [{"id": d, "url": ""} for d in drift[:args.examples]]
    else:
        results["linker-would-change"] = {"fix": "hobbydex-tools cache/notes/linker-drift.tsv not found (written by the daily derive)", "count": None, "examples": [], "all": []}

    # 9d. a document a maker's product page lists (manual, parts list, exploded view; a part page's manual) that the page's
    # record does not link, or a car page whose item number is no release (hobbydex-tools tools/maker_page_docs.py; Associated
    # Electrics so far). Needs the cache: it runs here, in the PC audit.
    MPD_FIX = ("run the brand's importer (sources.py run associated-electrics-com in hobbydex-tools, into an rc worktree): it makes the "
               "document from the page and links it; a PDF not queued or not landed waits for tools/fetch_associated.py (the crawl job "
               "associated); what the importer still leaves out is a class to fix in it (tools/maker_page_docs.py lists every PDF by class)")
    if load_failed(tools, "maker_page_docs"):
        results["maker-page-doc-unlinked"] = failed_result(load_failed(tools, "maker_page_docs"))
    elif tools.get("maker_page_docs") and tools["cache"]:
        try:
            holes = tools["maker_page_docs"].holes(RC, tools["cache"])
        except Exception as e:  # reported as not run, never as zero
            print(f"maker-page-doc-unlinked: not run ({type(e).__name__}: {e})", file=sys.stderr)
            results["maker-page-doc-unlinked"] = failed_result(f"tools/maker_page_docs.py failed: {type(e).__name__}: {e}")
        else:
            check("maker-page-doc-unlinked", MPD_FIX, [h[0] for h in holes], count=len(holes),
                  per_class=sorted(collections.Counter(h[3] for h in holes).items()))
            results["maker-page-doc-unlinked"]["examples"] = [{"id": h[0], "url": h[1], "pdf": h[2], "class": h[3]} for h in holes[:args.examples]]
    else:
        results["maker-page-doc-unlinked"] = {"fix": "hobbydex-tools tools/maker_page_docs.py or its cache not found (--tools)",
                                              "count": None, "examples": [], "all": []}

    # multi-item-whole-part, name-count-no-pack-qty, name-callout-or-count, colour-word-no-color, hw-no-material,
    # derive-not-landed, tmp-inodes, hw-size-no-spec and its five hw-size-* sub-classes, cached-manual-no-record,
    # art-missing-photo, pack-photo-disagrees, pack-wrong-photo, pack-photo-brand-below-bar, classifier-drift,
    # with-fasteners-category, ocr-kind-vs-dealer, spec-no-bag-drawing, hw-photo-unread and video-gallery-unattached are
    # counted by the Rust audit only
    # (hobbydex-tools rust/hobbydex-audit, checks::PYTHON_RETIRED): the daily job publishes its records for them
    # 19. release lists a document that does not list the release back
    # both sides: a release lists a document that does not list it, or a document lists a release that does not list it
    rel_by_id = {r["id"]: r for r in rels}
    one_sided = [r["id"] for r in rels for d in r.get("documents", []) if d in docs and r["id"] not in (docs[d].get("releases") or [])]
    one_sided += [rid for d in docs.values() for rid in (d.get("releases") or []) if rid in rel_by_id and d["id"] not in (rel_by_id[rid].get("documents") or [])]
    if tools["doc_links"]:   # the pairs sync_doc_links.py would sync: its held documents (catalogues, shared pages, dealer listings) are not gaps
        dl = tools["doc_links"]
        held = dl.holds_for(rel_by_id, docs)
        one_sided = sorted({p[1] for p in dl.pairs(rel_by_id, docs) if p[2] not in held})
    check("doc-not-back-linked", "run tools/sync_doc_links.py --write in hobbydex-tools (adds the missing side; catalogues, shared shop pages and dealer listings it holds are not gaps)",
          one_sided)
    if load_failed(tools, "sync_doc_links"):   # its holds decide which pairs are gaps: no count without them
        results["doc-not-back-linked"] = failed_result(load_failed(tools, "sync_doc_links"))

    # 24. maker links that have an English address the record does not use
    foreign = []
    swaps = english_swaps(tools["english_table"]) if tools["english_table"] else None   # None: the table is not there
    if swaps is None:
        swaps = {}
    gone = gone_urls(tools["cache"], swaps)
    unavailable = english_unavailable(english_state(tools["cache"], swaps))
    for path in sorted({d["_path"] for k in db for d in db[k]}) if tools["english_table"] else []:
        with open(os.path.join(RC, path), encoding="utf-8") as f:
            text = f.read()
        if has_foreign_link(text, swaps, gone, unavailable):
            foreign.append(path)
    if tools["english_table"]:
        check("non-english-link", "switch the link to the maker's English address once the maker has it (hobbydex-link run link_language_variants.py in hobbydex-tools; the hosts are in tools/data/english_variants.toml); a link the maker never translated is listed here until its host rule is narrowed (a link whose English address the crawl found gone, failed, answers with an error page, or names none of the record's item numbers is not listed)",
              [{"id": p} for p in foreign], count=len(foreign))
    else:
        results["non-english-link"] = {"fix": ENGLISH_MISSING, "count": None, "examples": [], "all": []}

    usa_tsv = os.path.join(args.tools, "cache", "notes", "tamiya", "tamiya-usa-spares.tsv")
    usa_rows = []
    if os.path.exists(usa_tsv):
        with open(usa_tsv, encoding="utf-8") as fh:
            usa_rows = [{"id": row["part"], "reason": row["reason"], "usa": row["usa_names"], "url": row["usa_urls"]}
                        for row in csv.DictReader(fh, delimiter="\t")]
    reviewed_usa = usa_spare_reviewed(os.path.join(RC, "data", "usa-spare-reviewed.toml"))   # checked by eye: leaves the class
    usa_rows = [r for r in usa_rows if (r["id"], r["url"]) not in reviewed_usa]
    check("tamiya-usa-spare-mismatch", "a Tamiya USA spare page that names another part (name or size differs) or several pages: check the two names in cache/notes/tamiya/tamiya-usa-spares.tsv and link by hand or leave unlinked; pairs checked by eye are in data/usa-spare-reviewed.toml",
          usa_rows, count=len(usa_rows))
    tsv = os.path.join(args.tools, "cache", "notes", "tamiya", "tamico-spares.tsv")
    conflicts = []
    if os.path.exists(tsv):
        with open(tsv, encoding="utf-8") as fh:
            for row in csv.DictReader(fh, delimiter="\t"):
                if row["status"].startswith("conflict"):
                    conflicts.append({"id": row["part"]})
    check("tamico-pack-conflict", "no pack_qty from the dealers: the dealers' counts differ or the part's name states another count; set the count from the part's own source or leave it unset (the tamico_spares linker lists the rows in cache/notes/tamiya/tamico-spares.tsv)",
          conflicts, count=len(conflicts))

    # 29-38. names
    brand_of = lambda x: x.get("brand", "").split("/")[-1]
    per_brand = lambda items: collections.Counter(brand_of(x) for x in items).most_common()

    ns = tools.get("name_shop")
    shop = [p for p in parts if ns is not None and ns.has_shop_text(p.get("name", "") or "")]
    check("name-shop-text", "strip the shop's price, stock or button text from the name (tools/name_shop.py clean; the maker's name is what is left)",
          shop, per_brand=per_brand(shop))
    if ns is None:   # no cleaner: no count, never 0
        results["name-shop-text"] = (failed_result(load_failed(tools, "name_shop")) if load_failed(tools, "name_shop") else
                                     {"fix": "hobbydex-tools tools/name_shop.py not found (--tools)", "count": None, "examples": [], "all": []})

    # names with German words left (German makers' manuals and listings, German dealers; tools/translate_de.py and its
    # glossary give them English on write): a word missing from the glossary, or a name no importer rewrote since
    gw = getattr(tools.get("translate_de"), "german_words", None)   # None: a tools checkout older than the check
    german_de = german_names(parts + rels, gw) if gw is not None else []
    check("name-german", "give the name English: the maker's English name for the number (its English page; Tamiya: "
          "tools/name_numbered_parts.py tamiya --apply), else the missing words in hobbydex-tools tools/glossary_de.toml "
          "and tools/translate_de.py --brand <brand> (the German stays as name_de); a German proper name goes in its keep_phrases",
          [x for x, _ in german_de], per_brand=per_brand([x for x, _ in german_de]))
    results["name-german"]["examples"] = [{"id": f"{x['id']} ({x.get('name')!r}: {', '.join(w)})", "url": url_for(x)}
                                          for x, w in german_de[:args.examples]]
    if gw is None:   # no glossary: no count, never 0
        results["name-german"] = (failed_result(load_failed(tools, "translate_de")) if load_failed(tools, "translate_de") else
                                  {"fix": "hobbydex-tools tools/translate_de.py (german_words) not found (--tools)", "count": None, "examples": [], "all": []})

    near = tools["near"] or near_local
    by_name = collections.defaultdict(list)   # (brand, name) of OCR-named parts -> parts
    for p in parts:
        if p.get("name_source") == "ocr" and p.get("number"):
            by_name[(brand_of(p), p["name"].strip().lower())].append(p)
    # pairs confirmed as two parts (data/confirmed-distinct.toml: each number printed in a manual) are not twins,
    # nor are pairs whose both numbers a maker text layer prints (the text-layer index, tools/ocr_numbers.py), nor
    # pairs whose both numbers are reviewed as two parts (data/reviewed-distinct.toml)
    confirmed = set()
    cd = os.path.join(RC, "data", "confirmed-distinct.toml")
    if os.path.exists(cd):
        with open(cd, "rb") as fh:
            confirmed = {frozenset(p["parts"]) for p in tomllib.load(fh).get("pair", [])}
    printed = text_layer_numbers(tools["text_layer"])
    reviewed = reviewed_distinct(os.path.join(RC, "data", "reviewed-distinct.toml"))   # both numbers reviewed: two parts
    twins = []
    for group in by_name.values():
        for i, a in enumerate(group):
            for b in group[i + 1:]:
                if near(str(a["number"]), str(b["number"])) and frozenset((a["id"], b["id"])) not in confirmed \
                        and not printed_pair(a, b, printed) \
                        and not both_reviewed(a, b, reviewed):
                    twins.append((a, b))
    check("ocr-number-twins", "settle the number: the scan's digit may be misread (5/6, 3/8, 0/8, 1/7); check the maker's page and fold the wrong one into the right one",
          [x["id"] for pair in twins for x in pair], count=len(twins), per_brand=per_brand([a for a, _ in twins]))
    results["ocr-number-twins"]["examples"] = [{"id": f"{a['id']} ~ {b['id']}", "url": url_for(a)} for a, b in twins[:args.examples]]
    if load_failed(tools, "ocr_numbers"):   # the tools' rule failed to load: no count from the local one
        results["ocr-number-twins"] = failed_result(load_failed(tools, "ocr_numbers"))

    # Horizon-owned brands: parts with no maker link (the Horizon page linker of hobbydex-tools links the item's page; a part Horizon does not list stays unlinked)
    hz = [p for p in parts if p.get("brand") in horizon and not any(l.get("kind") not in ("dealer", "fan-site") for l in p.get("links", []))]
    hz_brands = collections.Counter(p["brand"].split("/")[-1] for p in hz)
    gone_items = horizon_gone_items(os.path.abspath(args.tools))
    hz_nopage = [p for p in hz if horizon_no_page(p, docs, gone_items)]
    hz_nopage_ids = {p["id"] for p in hz_nopage}
    hz = [p for p in hz if p["id"] not in hz_nopage_ids]
    hz_brands = collections.Counter(p["brand"].split("/")[-1] for p in hz)
    check("horizon-part-no-maker-link", "run the Horizon page linker in hobbydex-tools: hobbydex-link run link_horizon_pages.py (the crawl planner horizon-items queues the item's Horizon page first; a part Horizon lists nowhere stays unlinked)",
          hz, per_brand=hz_brands.most_common())
    check("horizon-part-no-maker-page", "no maker page exists: the part is named only by exploded views, parts lists or manuals, and its Horizon item page answers 404 (informational)",
          hz_nopage, count=len(hz_nopage), per_brand=collections.Counter(p["brand"].split("/")[-1] for p in hz_nopage).most_common(), info=True)

    # kits no release names, with a page of the maker's site that names the car (tools/parts_only_leads.py in hobbydex-tools writes the leads)
    leads_tsv = os.path.join(os.path.abspath(args.tools), "cache", "notes", "parts-only-leads.tsv")
    open_leads = set()
    if os.path.exists(leads_tsv):
        with open(leads_tsv, encoding="utf-8") as fh:
            for ln in list(fh)[1:]:
                kid = ln.split("\t", 1)[0]
                if kid in kits and not rels_of_kit.get(kid):
                    open_leads.add(kid)
    check("parts-only-lead", "a page of the maker's site names this car (cache/notes/parts-only-leads.tsv: kit, brand, url, why): have the brand's importer read the page and add the release, with its manual and parts list",
          sorted(open_leads))
    ranked = sorted((n for n in results if results[n]["count"] and not results[n].get("info")), key=lambda n: -results[n]["count"])
    info = [n for n in results if results[n]["count"] and results[n].get("info")]
    failed = [n for n in results if results[n].get("error")]
    skipped = [n for n in results if results[n]["count"] is None and n not in failed]
    if args.list:
        if args.list not in results:   # no empty list for it: that reads as nothing left to do
            print(f"{args.list}: no check of this script (the Rust audit counts it: hobbydex-audit --rc . --tools DIR --site DIR "
                  f"--json FILE, or the name is wrong)", file=sys.stderr)
            return 1
        res = results[args.list]
        kit_of = res.get("kit_of", {})
        for i in res.get("all", []):
            print(f"{i}\t{kit_of[i]}" if kit_of else i)
        return report_failures(results, failed)
    print(f"{'check':34} {'count':>7}  examples (hobbydex.com)  ->  fix")
    for n in ranked:
        r = results[n]
        print(f"{n:34} {r['count']:>7}  " + "  ".join(e["id"] for e in r["examples"]))
        if r.get("detail"):
            print(f"{'':34} {'':>7}    {r['detail']}")
        if r.get("breakdown"):
            label, rows = r["breakdown"]
            print(f"{'':34} {'':>7}    by {label}: " + "; ".join(rows[:15]))
        if r.get("per_brand"):
            print(f"{'':34} {'':>7}    per brand: " + ", ".join(f"{b} {c}" for b, c in r["per_brand"][:15]))
        for e in r["examples"][:args.examples]:
            if e["url"]:
                print(f"{'':34} {'':>7}    {e['url']}")
            else:
                print(f"{'':34} {'':>7}    {e['id']}")
        print(f"{'':34} {'':>7}    fix: {r['fix']}")
        if n == "classifier-drift":
            for k, v in results[n]["transitions"]:
                print(f"{'':34} {'':>7}    {k}: {v}")
        if n == "electronics-field-rare":
            for row in r["all"]:
                print(f"{'':34} {'':>7}    {row}")
    for n in info:
        print(f"{n:34} {results[n]['count']:>7}  (informational) per brand: " + ", ".join(f"{b} {c}" for b, c in results[n]["per_brand"][:15]))
        print(f"{'':34} {'':>7}    fix: {results[n]['fix']}")
    for n in [n for n in results if results[n]["count"] == 0 and results[n].get("detail")]:
        print(f"{n:34} {'ok':>7}  {results[n]['detail']}")
    for n in skipped:
        print(f"{n:34} {'skipped':>7}  {results[n]['fix']}")
    for n in failed:
        print(f"{n:34} {'FAILED':>7}  {results[n]['error']}")
    if args.json:
        out = {n: {k: v for k, v in r.items() if k != "all"} | {"all": r.get("all", [])} for n, r in results.items()}
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=1, default=str)
    return report_failures(results, failed)


def report_failures(results, failed):
    """Exit status of the run: 1, with one stderr line per check, when a check failed (its "error"); else 0."""
    for n in failed:
        print(f"error: check {n} failed: {results[n]['error']}", file=sys.stderr)
    if failed:
        print(f"error: {len(failed)} checks failed and have no count: {', '.join(failed)}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    os.nice(19)   # a run from a terminal yields the CPU to the owner's other work
    sys.exit(main())
