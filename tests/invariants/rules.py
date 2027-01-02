"""The word rules and small helpers the invariants share: data-shape rules (what a name, title or date may look like),
nothing about fetching. Each pattern says which invariant reads it."""
import collections, itertools, os, re, sys, tomllib, unicodedata, urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
from required_facts import PACK_COUNT, sold_in_packs, unstated  # noqa: E402,F401 (sold_in_packs: read from here by the tests)
from validate import PLUG_SPEC  # noqa: E402

# platform-year-name: a year in a name (1950 to 2049)
YEAR = re.compile(r"(?<!\d)(19[5-9]\d|20[0-4]\d)(?!\d)")

# doc-placeholder-title: a title that is only item numbers, or repeats one token (the placeholder an importer wrote
# when no name was known: "Tamiya 43501 43501: instruction manual")
PLACEHOLDER_TITLE = re.compile(r"(?<![\w.'/-])(\S*?\d[\w.'/-]*) \1(?![\w.'/-])")
NUMBERS_ONLY_TITLE = re.compile(r"\d[\d.'/-]*(?: \d[\d.'/-]*)*")

# title-language: words of another language in a title: Dutch (YouTube's localised titles), and French, Spanish and
# German cues; English words, even "van" (Monster Van), are not listed
NON_ENGLISH = (r"(?i)(?<![A-Za-z])(het|een|voor|met|handleiding|nieuwe|nieuw|frisse|kies|gloednieuwe|garantie|"
               r"gebruikvoorzorgen|instructies|lijnen|onze|jouw|bekijk|guide de|fiche de|de référence|"
               r"réglage|instrucciones|démonstration|manual de|bedienungsanleitung|anleitung)(?![A-Za-z])")
# the document kinds that are a file the maker published in its own language: its title is that file's printed name;
# a maker's video keeps its own title (the English one where the maker gave one: the video importer asks for it)
OWN_LANGUAGE_FILES = ("manual", "supplement", "setup_sheet", "part_list", "exploded_view", "catalog_pdf", "datasheet",
                      "video")

# service-pack-in-box: a service, rebuild or upgrade pack; a "(for use with #9080 upgrade kit)" clause names the kit
# the part works with, so it is no pack
SERVICE_PACK = re.compile(r"\b(service|rebuild|upgrade)\b.*\b(pack|kit|set)\b", re.I)
COMPAT_CLAUSE = re.compile(r"\(?\bfor use with\b[^()]*\)?|\bfits?\b.*$", re.I)

# body-manual-only: the manual of a body set sold apart from a chassis (Tamiya "51578 body parts set")
BODY_SET_DOC = re.compile(r"\bbody parts set\b|\bbody set\b|\bbody only\b|/spb-", re.I)

# the Horizon document kinds that are their own page (horizon-doc-no-page)
HORIZON_PAGE_KINDS = ("product_page", "owner_report", "video", "catalog")


def placeholder_title(title):
    t = (title or "").strip()
    return bool(PLACEHOLDER_TITLE.search(t)) or bool(NUMBERS_ONLY_TITLE.fullmatch(t))


def is_service_pack(name):
    return bool(SERVICE_PACK.search(COMPAT_CLAUSE.sub(" ", name or "")))


def is_body_set_doc(title, doc_id=""):
    title = re.sub(r"\bw/.*?\bbody set\b", " ", title or "", flags=re.I)   # a truck sold "w/D90 Body Set" (RC4WD Z-RTR0031)
    return bool(BODY_SET_DOC.search(title + " " + doc_id))


# makers whose sites print the article number in front of a part's name (hobbydex-tools tools/names.py OWN_NUMBER_IN_FRONT)
OWN_NUMBER_IN_FRONT = {
    "3racing", "amewi", "atomic-rc", "cen", "fenix-racing", "gens-ace", "haiboxing", "hong-nor", "hot-racing", "koswork",
    "lesu", "rcscrewz", "redcat", "reedy", "reflex-racing", "serpent", "spektrum", "superrad", "sweep", "t-works",
    "team-titan", "tekno", "tractionhobby", "xbility",
}


def led_by_own_number(brand, number, name):
    """True when the name repeats the part's own number in front of a word ("02107 Clutch bell" of 004-02107, where
    "004-" is the shop's group). A name that is only the number is another gap (part-named-by-number)."""
    lead, _, rest = (name or "").partition(" ")
    if brand not in OWN_NUMBER_IN_FRONT or not re.search(r"\d", lead) or not re.search(r"[^\W\d_]{3}", rest):
        return False
    flat = [re.sub("[^a-z0-9]", "", x.lower()) for x in (lead, number, re.sub(r"^\d{3}-", "", number))]
    return flat[0] in flat[1:]


def unbalanced(s):
    """True when a name's brackets do not pair up (full-width brackets count): it was cut inside a bracket."""
    depth = 0
    for ch in s.replace("（", "(").replace("）", ")"):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return True
    return depth != 0


# document-of-another-car: words of a car's name or a paper's title and address that tell no car from another. The
# linkers of hobbydex-tools compare the same way (car_words_left_out in tools/data/manual_link_tables.toml)
CAR_WORDS_LEFT_OUT = frozenset(
    "and assembly associated brushed brushless buggy car chassis combo com edition electric exploded factory for http "
    "https instruction instructions kit list manual manuals nitro of parts pdf plus pro race ready rtr run scale set "
    "setup sheet sheets spec sport team the to truck view with www 2wd 4wd".split())
CAR_WORD = re.compile(r"[a-z0-9]+(?:\.[0-9][a-z0-9]*)*")   # "rc10t3" and "sc10.2" are one word each


def car_words(text):
    """The words of a name, title or address that can tell one car from another ("SC10.2", "t3", "lett")."""
    return {w for w in CAR_WORD.findall(re.sub(r"[-_/]", " ", text.lower())) if len(w) > 1 and w not in CAR_WORDS_LEFT_OUT}


def paper_words(doc):
    """What a document record says it is about: the words of its title, file, page and address."""
    return car_words(" ".join(str(doc.get(k) or "") for k in ("title", "file", "page", "url")))


def same_number_cars(cars, platforms):
    """{release id: (its words, {other release id: its words})} for the numbers that cars of two platforms of one brand
    carry (Team Associated's 7038 is the RC10T3 Team Kit and the SC10.2). The words are those of the car's name and its
    platform's name, the shared number left out."""
    by_number, out = collections.defaultdict(set), {}
    for rid, car in cars.items():
        for n in [car.get("number"), *(car.get("numbers") or [])]:
            if n and car.get("brand"):
                by_number[car["brand"], re.sub(r"[^a-z0-9]", "", str(n).lower())].add(rid)
    for (_, number), ids in by_number.items():
        if len({cars[i].get("kit") for i in ids}) < 2:
            continue
        words = {i: {w for w in car_words(f"{cars[i].get('name') or ''} {platforms.get(cars[i].get('kit')) or ''}")
                     if re.sub(r"[^a-z0-9]", "", w) != number} for i in ids}
        for i in ids:
            others = {j: words[j] for j in ids if cars[j].get("kit") != cars[i].get("kit")}
            if others:
                out.setdefault(i, (words[i], {}))[1].update(others)
    return out


def fits_another_car(twins, release, paper):
    """The other car of the release's number that the paper's words name better, or None."""
    own, others = twins.get(release, (set(), {}))
    return next((o for o, words in sorted(others.items()) if len(words & paper) > len(own & paper)), None)


def norm_name(name):
    """A name or number in lower-case letters and digits, one space between the words."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", name.lower()).split())



# part-no-car-link: parts of brands that also sell aircraft, helicopters and drones (out of scope: no car to link).
# T2M's spare-part numbers start with the item code of the model ("T5190-01" is a part of T5190); each prefix is an
# aircraft, helicopter or drone item.
AIRCRAFT_PREFIXES = {"brand/t2m": frozenset(
    "T4511 T4515 T4516 T4517 T4518 T4519 T4520 T4521 T4522 T4523 T4524 T4531 T4540 T4549 T4578 T4588 T4591 T4594 T4599 "
    "T5120 T5130 T5146 T5157 T5158 T5161 T5166 T5167 T5170 T5172 T5175 T5176 T5180 T5181 T5184 T5187 T5188 T5189 T5190 "
    "T5191 T5192 T5194 T5195 T5196 T5197 T620 T621 T622 T624 T625".split())}


def is_aircraft_part(brand, number):
    """True for a part of an aircraft, helicopter or drone item (AIRCRAFT_PREFIXES)."""
    prefixes = AIRCRAFT_PREFIXES.get(brand)
    return bool(prefixes) and str("" if number is None else number).split("-")[0].upper() in prefixes


# near-duplicate-model: a real vehicle's model under two names in one make: the name without these words is the same
# (Actros 3363 and Actros 3363 GigaSpace). Colour, decoration and body words, chassis and kit codes are not the vehicle.
NEAR_DUP_WORDS = re.compile(r"\b(gigaspace|streamspace|classicspace|rtr|body|decoration|non[\s-]?deco|nondecoration|"
                            r"pick[\s-]?up|truck|190mm|tough[\s-]color|fcx\d*\w*|fsc\d*\w*|crc)\b")
# pairs that stay apart on purpose: the pick-up body of a model that also has its own name
NEAR_DUP_KEPT = {("Nissan", "sunny"), ("Toyota", "fj45"), ("Toyota", "landcruiser40")}


def near_dup_key(model):
    return re.sub(r"[^a-z0-9]+", "", NEAR_DUP_WORDS.sub(" ", model.lower()))


# depicts-model-respelled: names of one make that are the same words and still two cars: "86 GT" is the GT grade of the
# Japanese Toyota 86, "GT86" the car's European name; the "Corvette ZR-1" is of 1990, the "Corvette ZR1" of 2009 and later.
# Each entry is one of the two keys of respelled_keys.
RESPELLED_KEPT = {("Toyota", "86gt"), ("Chevrolet", "corvettezr1"), ("Chevrolet", "1corvettezr")}


def respelled_keys(model):
    """What stays the same when a name is only written another way: (its letters and digits in a row, its words sorted),
    accents, capitals, spaces and punctuation aside. "JLU Wrangler" and "Wrangler JLU" share the second, "C-10" and "C10" both."""
    plain = unicodedata.normalize("NFKD", model).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", plain), "".join(sorted(re.findall(r"[a-z]+|[0-9]+", plain)))


# release-suffix-twin: the tail that makes one item number the other plus a suffix (34902 / 34902D, 10428 / 10428-2)
SUFFIX_TAIL = re.compile(r"-\d{1,2}|-?[A-Za-z][A-Za-z0-9]{0,3}")


def number_relation(a, b):
    """True when one item number is the other plus a suffix (34902 / 34902D, 10428 / 10428-2)."""
    a, b = str(a or "").strip().upper(), str(b or "").strip().upper()
    if len(a) == len(b) or not a or not b:
        return False
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    return (len(short) >= 5 and short[:5].isdigit() and long_.startswith(short)
            and SUFFIX_TAIL.fullmatch(long_[len(short):]) is not None)


def same_product_record(a, b):
    """Whether two release records name one product: the same barcode, or the same maker page with no other barcode."""
    if a.get("gtin") and b.get("gtin"):
        return str(a["gtin"]) == str(b["gtin"])
    sa, sb = a.get("released_source"), b.get("released_source")
    return bool(sa and sb and sa.lower().rstrip("/") == sb.lower().rstrip("/"))


# kit-model-number-twin: a brand that names a kit by its model number (kit/heng-long/3818, 3888A, 3818-1-6, kit/wltoys/10428-b)
# holds no second kit whose name prints that number at the same scale ("Tank German Tiger I 3818" beside kit/heng-long/3818).
KIT_CODE = re.compile(r"\d{4,5}[a-z]?(?:-(?:\d{1,2}|[a-z]\d?))*", re.I)
MODEL_NUMBER = re.compile(r"(?<![\w.])(\d{4,5})(?=[A-Za-z]?(?![\w.]))")   # 3818, 3888A, 3818-1; not 3000mAh


def kit_model_code(kit_id):
    """The model number a kit's id is (kit/heng-long/3888A -> 3888A), or None."""
    tail = str(kit_id).rsplit("/", 1)[-1]
    return tail if KIT_CODE.fullmatch(tail) else None


def model_numbers(name):
    """The four- or five-digit model numbers a name prints ("Tiger I 3818 Pro" -> {"3818"}, "3888A" -> {"3888"})."""
    return set(MODEL_NUMBER.findall(str(name or "")))


# tamiya-*-no-link: a Tamiya record links its maker's page: the Tamiya product link (no kind), a kind maker link, or a
# kind archive capture of a tamiya.com or tamiyausa.com page. Dealer and fan-site links never count.
TAMIYA_CAPTURE = re.compile(r"^https?://web\.archive\.org/web/\d{14}\w*/https?://(?:www\.)?tamiya(?:usa)?\.com(?::\d+)?/")


def tamiya_maker_linked(links):
    for link in links or []:
        kind = link.get("kind")
        if (kind is None and link.get("site") == "Tamiya") or kind == "maker":
            return True
        if kind == "archive" and TAMIYA_CAPTURE.match(link.get("url", "")):
            return True
    return False


# hardware part categories (kit-box-few-hardware, the pack counts)
HW = ("bearing", "screw", "nut", "washer-shim", "clip", "pin", "ball-end", "o-ring-seal", "turnbuckle", "rod-end")

# too-many-diffs: a differential part that is a whole assembly by its name, not one of its cases, gears or cups
COMPLETE_DIFF = re.compile(r"\b(complete|assembled|assy|assembly|unit set)\b", re.I)
DIFF_PARTS = re.compile(r"\b(cases?|gears?|gearbox|cups?|joints?|gaskets?|shims?|o-?rings?)\b", re.I)


def complete_diff(category, name):
    return category == "differential" and bool(COMPLETE_DIFF.search(name or "")) and not DIFF_PARTS.search(name or "")


def twin_pairs(parts):
    """Records with the same number and the same normalised name under two different brands (part dicts with id,
    brand, name and number). A name that is only the number is no name, so such records never pair."""
    by_number = collections.defaultdict(list)
    for p in parts:
        if p.get("number") and p.get("name") and norm_name(p["name"]) != norm_name(str(p["number"])):
            by_number[p["number"]].append(p)
    out = []
    for ps in by_number.values():
        for i, a in enumerate(ps):
            for b in ps[i + 1:]:
                if a["brand"] != b["brand"] and norm_name(a["name"]) == norm_name(b["name"]):
                    out.append((a, b))
    return out


def _host(url):
    host = urllib.parse.urlsplit(url or "").hostname or ""
    return host[4:] if host.startswith("www.") else host


# twin-parts: a pair that states different values for one of these measures is two products
TWIN_MEASURES = ("power_w", "weight_g", "dimensions_mm", "teeth", "kv", "diameter_mm", "length_mm", "width_mm", "shaft_mm")


def twin_class(a, b, brands, companies, docs):
    """shared: the brands are related (same owner, or one owns the other) and each record cites its own brand's source;
    also a pair where one record names the other in rebrand_of, or one that states different values for a measure.
    copy: a record's source or link is the other brand's site or one of its documents. unclear: anything else."""
    def sources(p):
        return list(p.get("documents", [])) + [e.get("source") for e in p.get("fits", []) + p.get("equivalent_to", [])]

    def cites(p, brand):
        site = _host(brands.get(brand, {}).get("website", ""))
        if any(docs.get(d, {}).get("brand") == brand for d in sources(p) if d):
            return True
        return bool(site) and any(_host(link.get("url")) == site for link in p.get("links", []))

    def related(x, y):
        ox, oy = brands.get(x, {}).get("owner"), brands.get(y, {}).get("owner")
        if ox and ox == oy:
            return True
        return any(companies.get(o, {}).get("brand") == other for o, other in ((ox, y), (oy, x)) if o)

    if any(r.get("part") in (a["id"], b["id"]) for x in (a, b) for r in x.get("rebrand_of", [])):
        return "shared"
    if any(k in a and k in b and a[k] != b[k] for k in TWIN_MEASURES):
        return "shared"
    if a["brand"] != b["brand"] and ((cites(a, b["brand"]) and not cites(a, a["brand"]))
                                     or (cites(b, a["brand"]) and not cites(b, b["brand"]))):
        return "copy"
    if related(a["brand"], b["brand"]) and cites(a, a["brand"]) and cites(b, b["brand"]):
        return "shared"
    return "unclear"


# spec-mismatch: a spec link (equivalent_to, or includes) whose spec family the part's category or name does not carry.
# A family's words are the ones a name uses for that kind of item; a link with a source (a page the maker or a store
# gave) is checked by its category only. A part's includes row for a family its category takes as an accessory is fine
# (a pinion with its set screws, a differential with its pins); any other family needs the name to name it.
SPEC_FAMILY_WORDS = {
    "bearing": r"bearings?|bush(?:ings?|es)?|busings?", "screw": r"screws?|bolts?|cap ?heads?|button ?heads?",
    "nut": r"nuts?", "washer": r"washers?|shims?|spacers?|collars?", "pin": r"pins?|shafts?|dowels?",
    "pinion": r"pinions?|gears?", "eclip": r"e-?clips?|e-?rings?|din ?6799", "circlip": r"c-?clips?|circlips?|seger|snap rings?",
    "ball-end": r"balls?|studs?|ball ?ends?|ball ?joints?", "o-ring": r"o-?rings?|gaskets?", "motor": r"motors?",
    "battery": r"batter(?:y|ies)|lipo|li-?po|nimh|packs?", "servo": r"servos?", "oil": r"oils?|grease|silicone",
    "wire": r"wires?|cables?|leads?", "connector": r"connectors?|plugs?|jst|xt\d*|ec\d|deans|bullets?|t-?plugs?|banana|xh|jr",
    "wheel-hex": r"hex(?:es)?|wheels?|tyres?|tires?|hubs?|axles?|rims?",
}
# the spec families a part of each category may hold as includes (its accessories); every other family needs its name
SPEC_INCLUDE_ACCESSORIES = {
    "gear": {"bearing", "pin", "screw", "washer", "nut", "o-ring", "eclip", "circlip"},
    "spur-gear": {"pin", "screw", "washer", "nut", "bearing"}, "pinion": {"screw", "pin", "washer"},
    "differential": {"bearing", "pin", "screw", "washer", "nut", "o-ring", "eclip", "circlip", "oil"},
    "drivetrain": {"bearing", "pin", "screw", "nut", "washer", "o-ring", "eclip", "circlip", "oil"},
    "steering": {"bearing", "screw", "nut", "washer", "ball-end", "pin", "eclip"},
    "bumper-guard": {"bearing", "screw", "nut", "washer"}, "body": {"screw", "nut", "washer", "pin", "eclip", "o-ring", "wire", "connector"},
    "body-accessory": {"screw", "nut", "washer", "pin", "eclip", "o-ring"}, "wing": {"screw", "nut", "washer"},
    "screw": {"washer", "nut"}, "nut": {"screw", "washer"}, "pin": {"screw"}, "washer-shim": {"screw", "nut", "pin", "washer"},
    "ball-end": {"nut", "screw", "washer", "ball-end"}, "clip": {"eclip", "circlip", "screw", "washer"},
    "shock": {"screw", "nut", "washer", "o-ring", "ball-end", "oil"}, "motor": {"screw", "wire", "connector", "pinion", "washer", "nut", "o-ring"},
    "esc": {"connector", "wire", "screw"}, "servo": {"screw", "connector", "wire", "washer", "nut", "pinion"},
    "charger": {"connector", "wire", "screw"}, "battery": {"connector", "wire", "screw"}, "radio": {"battery", "connector", "wire", "screw"},
    "chassis": {"bearing", "screw", "nut", "washer", "pin", "o-ring", "eclip", "circlip", "ball-end"},
    "suspension": {"bearing", "screw", "nut", "washer", "pin", "o-ring", "eclip", "circlip", "ball-end", "oil"},
    "wheel": {"bearing", "screw", "nut", "washer", "wheel-hex"}, "tire": {"screw", "nut", "washer", "wheel-hex"},
    "light": {"screw", "wire", "connector", "washer", "nut"}, "cooling": {"screw", "nut", "washer", "wire", "connector"},
}
# a fastener or small part the name itself lists ("Pins & M4 Nuts") may be an include on any category; a motor, battery or servo may not
SPEC_NAMED_HARDWARE = {"screw", "nut", "washer", "pin", "o-ring", "eclip", "circlip", "ball-end", "bearing"}
SPEC_DEFAULT_ACCESSORIES = {"screw", "nut", "washer"}   # any other category: fasteners it comes with
# the spec families a part of each category may be equivalent_to (validate.py's SPEC_PART_CATS, by family)
SPEC_EQUIVALENT_CATS = {
    "bearing": {"bearing"}, "screw": {"screw"}, "pin": {"pin"}, "pinion": {"pinion"}, "oil": {"oil-grease"},
    "battery": {"battery"}, "motor": {"motor"}, "servo": {"servo"}, "nut": {"nut"},
    "washer": {"washer-shim"}, "eclip": {"clip"}, "wire": {"wire"}, "circlip": {"clip"},
    "ball-end": {"ball-end"}, "o-ring": {"o-ring-seal"},
    "wheel-hex": {"drivetrain", "wheel", "tire", "suspension"},
}


GEAR_CATS = {"gear", "pinion", "spur-gear"}
GEAR_SET_NAME = re.compile(r"(?i)\b(gears|pinions|sets?)\b")   # "Pinion Gears 13T + Screws (2P)": several pieces, a count
PITCH_IN_NAME = re.compile(r"(?i)(?<![\w.])(\d{1,3})\s*(?:p|dp|pitch)\b")   # "(48P)", "48DP", "48 Pitch"


def gear_pitch_as_count(p):
    """Why a gear's pack_qty is its pitch, or None: the count equals the part's pitch_dp, or the pitch printed in its
    name ("90T SPUR GEAR (48P)"). A gear set's name ("Gears", "Set") states a count, so its printed number is no pitch.
    A pitch in a name is normal; only a count that equals it is the bug (tools#590 read "(48P)" as a count)."""
    pq = p.get("pack_qty")
    if pq is None or p.get("category") not in GEAR_CATS: return None
    if p.get("pitch_dp") == pq: return f"pack_qty {pq} is the pitch_dp"
    name = p.get("name") or ""
    if not GEAR_SET_NAME.search(name) and any(int(m.group(1)) == pq for m in PITCH_IN_NAME.finditer(name)):
        return f"pack_qty {pq} is the pitch printed in the name"
    return None


# parts sold in ones, twos and fours: a bare number above a dozen in their name is a hardness, a length or a code
FEW_PER_PACK = {"body", "shock-spring", "steering", "tire", "wheel", "wing"}
# "Servo Saver (9)", "FBC-19B(4) Wall Charger", "K(11) Parts", "Spring M1.1 x 31 (9)": the item's own code or figure
OWN_NUMBER = re.compile(r"(?i:\bservo sav[eo]r\s*\(\s*(9|1\d)\s*\))|(?<![A-Za-z0-9])[A-Z]{2,}-\d+[A-Z]\(\s*(\d{1,3})\s*\)"
                        r"|(?<![A-Za-z0-9])[A-Z]\(\s*(\d{1,3})\s*\)\s*Parts\b"
                        r"|(?i:\bspring M\d(?:\.\d+)?\s*[x*]\s*\d+(?:\.\d+)?\s*\(\s*(\d{1,2})\s*\))")


def name_number_as_count(p):
    """Why a pack_qty with the basis "name" is another number of the name, or None: a hardness ("Super Front Tire (35)"),
    the item's own code or figure (OWN_NUMBER), or a bearing's type ("5X13MM Ceramic Ball Bearing - 695 Ball Bearing").
    A count the name states in words ("(35 pcs)") is never one."""
    pq, name = p.get("pack_qty"), p.get("name") or ""
    if pq is None or p.get("pack_qty_basis") != "name" or re.search(rf"(?i)(?<!\d){pq}\s*-?\s*(?:pcs?|pieces?|pk|pack)\b|\bx\s?{pq}\b", name):
        return None
    if any(int(g) == pq for m in OWN_NUMBER.finditer(name) for g in m.groups() if g):
        return f"pack_qty {pq} is the item's own number in {name!r}"
    if pq > 12 and p.get("category") in FEW_PER_PACK and re.search(rf"\(\s*{pq}\s*\)", name):
        return f"pack_qty {pq} is a hardness, length or code in {name!r}"
    if p.get("category") == "bearing" and 600 <= pq <= 699:
        return f"pack_qty {pq} is the bearing's type in {name!r}"
    return None


# "W=26mm Offset 3.5mm", "Rim 20mm OFFSET 3 (TYPE 1)", "red r11 offset 1": the rim's own figure, then the offset
RIM_THEN_OFFSET = re.compile(r"(?i)(?:\bW=|\b[fr]|\s)(\d{1,2})\s?(?:mm)? offset (\d+(?:\.\d+)?)(?![\d./])(?!\s?mm \(pr\))")


def two_fit_types(p):
    """[(kit, types)] for the kits a part has `fits` rows of different types on for the same car: rows that both name
    cars (releases or car) and share none are about different cars and pass; a row without a type counts as one."""
    def apart(a, b):
        return bool(a.get("releases") and b.get("releases") and not set(a["releases"]) & set(b["releases"])) or bool(
            a.get("car") and b.get("car") and a["car"] != b["car"])
    out = {}
    for a, b in itertools.combinations(p.get("fits", []), 2):
        if a.get("kit") and a.get("kit") == b.get("kit") and a.get("type") != b.get("type") and not apart(a, b):
            out.setdefault(a["kit"], set()).update(str(r.get("type", "no type")) for r in (a, b))
    return [(kit, sorted(types)) for kit, types in sorted(out.items())]


def rim_size_as_offset(p):
    """Why a wheel's offset_mm is its rim width or diameter, or None: the name gives a figure before the word offset and
    another one after it, and the part holds the first ("3mm Offset 26mm (Pr)" of HPI is the other way round)."""
    off = p.get("offset_mm")
    m = RIM_THEN_OFFSET.search(p.get("name") or "")
    if off is None or not m or float(m.group(1)) != off or float(m.group(2)) == off: return None
    return f"offset_mm {off} is the rim's figure, the name's offset is {m.group(2)}"


SPEC_KIT_NAME = re.compile(r"\b(?:rebuild|repair|maintenance|conversion)\b")


def count_unstated(p, brands):
    """True when the maker states no exact count: a minimum (the importer's "180+ pieces." note), none for any kit (its
    brand has pack_counts = false), or none on the part's own page (unstated = { pack-count = <page> })."""
    return PACK_COUNT in unstated(p) or re.match(r"\d+\+ pieces?\b", p.get("notes", "")) is not None or brands.get(p.get("brand"), {}).get("pack_counts") is False


def spec_mismatches(parts):
    """[(part id, field, spec id, reason)] for the spec links the part's category or name does not carry.

    equivalent_to: the family must be one the category holds (validate.py), and a rebuild or repair kit (its name
    says kit, set, rebuild) is never equivalent to the spec of the motor, screw or bearing it works on. includes: the
    family must be the part's own kind or an accessory its category comes with (a pinion with its set screws, a
    differential with its pins); a name that names another kind (a "MOTOR" on a decal) fails the category. A row with
    a source is checked by category only: the maker or store said it.
    """
    out = []
    for p in parts:
        name, cat = (p.get("name") or "").lower(), p.get("category")
        for field in ("equivalent_to", "includes"):
            for row in p.get(field) or []:
                bits = str(row.get("spec", "")).split("/")
                fam = bits[1] if len(bits) >= 3 else None
                if fam is None or cat is None or fam not in SPEC_FAMILY_WORDS or (field == "equivalent_to" and fam not in SPEC_EQUIVALENT_CATS):
                    continue
                own = cat in SPEC_EQUIVALENT_CATS.get(fam, ())
                named = re.search(r"(?<![a-z])(?:%s)(?![a-z])" % SPEC_FAMILY_WORDS[fam], name) is not None
                if field == "equivalent_to":
                    if not own:
                        out.append((p["id"], field, row["spec"], f"a {fam} spec on a {cat}"))
                    elif "source" not in row and SPEC_KIT_NAME.search(name) and not named:
                        out.append((p["id"], field, row["spec"], f"a {fam} spec on a kit that is not a {fam}"))
                elif not own and not (named and fam in SPEC_NAMED_HARDWARE) and "source" not in row and fam not in SPEC_INCLUDE_ACCESSORIES.get(cat, SPEC_DEFAULT_ACCESSORIES):
                    out.append((p["id"], field, row["spec"], f"a {fam} include on a {cat}"))
    return out


# wire-plug-no-connectors: a plug word in a lead's name
PLUG = re.compile(r"\b(plug|connector|bullet|xt\d*|deans|jr|t-plug|banana|jst|xh|ec\d)\b", re.I)
# battery-balance-name-no-connector: a battery name that states the JST-XH balance lead
BALANCE_NAME = re.compile(r"\bbalanc\w*[^,;|()]{0,30}\bjst[- ]?xhr?\b|\bjst[- ]?xhr?\b[^,;|()]{0,30}\bbalanc\w*", re.I)
# battery-accessory-name: an accessory (tape, lid, clasp ...) or a device named with its battery, filed as battery
BATTERY_ACCESSORY = re.compile(r"\b(tapes?|lids?|clasp|cups?|straps?|holders?|trays?|covers?|clamps?|plates?|mounts?|boosters?)\b", re.I)
# a "booster battery" is the cell itself (Tamiya 41004, the 1.5 V cell of a glow starter), a "battery booster" the device
BATTERY_ITSELF = re.compile(r"lipo|li-?po|nimh|li-?ion|\bpack\b|\d{3,5} ?mah|\bbooster batter(y|ies)\b", re.I)
# bearing-default-material: the name words of each bearing material
MAT_WORDS = {"steel": r"steel|chrom|hardened", "ceramic": r"ceramic", "stainless": r"stainless", "titanium": r"titan",
             "aluminium": r"alumin", "carbide": r"carbide", "brass": r"brass", "bronze": r"bronze",
             "plastic": r"plastic|nylon|delrin"}
# electronics-field-rare: the electronics fields the schema defines for each category
ELEC_FIELDS = {
    "motor": "motor_type kv turns lipo_cells diameter_mm length_mm shaft_mm weight_g sensored mount_holes motor_connector waterproof scales",
    "esc": "motor_type bec_v bec_a motor_limit_t motor_limit_kv nimh_cells programming resistance_mohm lipo_cells current_a peak_current_a "
           "dimensions_mm weight_g sensored motor_connector receiver_connector waterproof scales",
    "servo": "connector size_class spline_teeth torque_kgcm speed_s voltage_range gear_material motor rotation_deg bearings bearing_kind "
             "dead_band_us frequency_hz dimensions_mm weight_g waterproof scales",
    "battery": "chemistry cells capacity_mah nominal_v c_rating connector balance_connector case dimensions_mm weight_g scales",
}


# servo-name-figure-missing: a servo's stall torque ("11kg", "6.5kg-cm", "21KG@7.4V") and rated voltage ("8.4v") as
# its name states them. A name that is no servo of its own (BEC, regulator, reverser, charger, pack) states none; a
# voltage at the end of a range ("4.8-8.4V") is the voltage range; two torques or voltages count only when "<kg>@<V>"
# pairs tie them together, and then the pair at the highest voltage; a "kg" glued to a code ("B-05kg") or with a
# leading zero is no figure
SERVO_NAME_NOT_SERVO = re.compile(r"(?i)\bbec\b|regulator|eliminator|revers|\bmodule\b|charger|\d\s?mah\b|tester|\bgyro\b|\baxles?\b")
SERVO_NAME_KG = re.compile(r"(?i)(?<![\w.,])(?!0\d)(\d{1,3}(?:[.,]\d{1,2})?)\s?kgf?(?:\s?[-./]?\s?cm)?(?![a-z])")
SERVO_NAME_V = re.compile(r"(?i)(?:(?<=cm)|(?<![\w.,]))(\d{1,2}(?:[.,]\d{1,2})?)\s?v(?:olts?)?(?![a-z\d])")
SERVO_NAME_PAIR = re.compile(r"(?i)(?<![\w.,])(\d{1,3}(?:[.,]\d{1,2})?)\s?kgf?(?:\s?[-./]?\s?cm)?\s?@\s?(\d{1,2}(?:[.,]\d{1,2})?)\s?v(?![a-z])")
SERVO_NAME_SEC = re.compile(r"(?i)(?<![\w.,])(\d?[.,]\d{1,3})\s?s(?:ec)?(?![a-z])")
SERVO_NAME_RANGE_AFTER = re.compile(r"(?i)^\s?(?:-|~|\u2013|to)\s?\d{1,2}(?:[.,]\d{1,2})?\s?v")
SERVO_NAME_RANGE_BEFORE = re.compile(r"(?i)\d\s?v?\s?(?:-|~|\u2013|to)\s?$")


def _fl(s):
    return float(s.replace(",", "."))


def servo_name_figures(name):
    """{torque_kgcm, voltage, speed_s} a servo's name states (each only when stated), {} when none can be told."""
    if not name or SERVO_NAME_NOT_SERVO.search(name):
        return {}
    kg = {v for v in (_fl(m.group(1)) for m in SERVO_NAME_KG.finditer(name)) if 0.5 <= v <= 200}
    volts = {_fl(m.group(1)) for m in SERVO_NAME_V.finditer(name)
             if not SERVO_NAME_RANGE_AFTER.match(name[m.end():]) and not SERVO_NAME_RANGE_BEFORE.search(name[:m.start()])}
    volts = {v for v in volts if 3 <= v <= 16}
    if len(kg) > 1 or len(volts) > 1:
        pairs = {}
        for m in SERVO_NAME_PAIR.finditer(name):
            t, v = _fl(m.group(1)), _fl(m.group(2))
            if pairs.get(v, t) != t:
                return {}
            pairs[v] = t
        if not pairs or set(pairs.values()) != kg or set(pairs) != volts:
            return {}
        kg, volts = {pairs[max(pairs)]}, {max(pairs)}
    out = {}
    if kg:
        out["torque_kgcm"] = kg.pop()
    if volts:
        out["voltage"] = volts.pop()
    secs = {v for v in (_fl(m.group(1)) for m in SERVO_NAME_SEC.finditer(name)) if 0.01 <= v <= 2}
    if len(secs) == 1:
        out["speed_s"] = secs.pop()
    return out


SERVO_NAME_FACTS = {"torque_kgcm": "torque", "voltage": "voltage"}


def servo_name_gaps(p):
    """[(field, problem)] of a servo whose name states its torque or voltage (servo_name_figures): the fact marked
    unstated, or the field missing where the name's figure joins the part's headline (the part has no torque, speed
    or voltage yet, or the name states one of them as the part has it) and no performance row at that voltage states
    another torque. A name figure beside a headline at another voltage is left: it is not known at which voltage the
    name's torque is."""
    if p.get("category") != "servo":
        return []
    fig = servo_name_figures(p.get("name"))
    out = []
    unstated = p.get("unstated") if isinstance(p.get("unstated"), dict) else {}
    for field, fact in SERVO_NAME_FACTS.items():
        if field in fig and fact in unstated:
            out.append((field, f"marks {fact} unstated, but the name states {fig[field]:g}"))
    head = {k: p.get(k) for k in ("torque_kgcm", "voltage", "speed_s") if p.get(k) is not None}
    tied = any(k in fig and float(v) == fig[k] for k, v in head.items())
    if head and not tied:
        return out
    at = head.get("voltage", fig.get("voltage"))
    rows = [r for r in p.get("performance") or [] if isinstance(r, dict)]
    clash = "torque_kgcm" in fig and at is not None and any(
        r.get("voltage") is not None and float(r["voltage"]) == float(at) and r.get("torque_kgcm") is not None
        and float(r["torque_kgcm"]) != fig["torque_kgcm"] for r in rows)
    if "torque_kgcm" in fig and "torque_kgcm" not in head and not clash and not any(f == "torque_kgcm" for f, _ in out):
        out.append(("torque_kgcm", f"no torque, but the name states {fig['torque_kgcm']:g} kg-cm"))
    if "voltage" in fig and "voltage" not in head and not clash and not any(f == "voltage" for f, _ in out):
        out.append(("voltage", f"no voltage, but the name states {fig['voltage']:g} V"))
    return out


def servo_plugs(p):
    """The servo plugs a part is linked to (its connector specs and plug names): JR, Futaba or both."""
    eq = {str(e.get("spec", "")) for e in p.get("equivalent_to", []) if isinstance(e, dict)}
    names = set(p.get("connectors", [])) | ({p["connector"]} if isinstance(p.get("connector"), str) else set())
    return (({"JR"} if "spec/connector/servo-jr" in eq or "JR" in names else set())
            | ({"Futaba"} if "spec/connector/servo-futaba" in eq or "Futaba" in names else set()))


def servo_named(p):
    """The one servo plug a part's name gives (Futaba, or a Futaba servo; JR, Hitec or universal), else None. A radio
    the part is for ("6.6v fits Futaba 10PX") names no plug."""
    n = re.sub(r"\bfits? futaba \d+[A-Z]+\b", "", p.get("name", ""), flags=re.I)
    fut = bool(re.search(r"futaba|\bJ[- ]?plug", n, re.I)) or (p.get("brand") == "brand/futaba" and p.get("category") == "servo")
    jr = bool(re.search(r"\bJR\b|hitec|universal", n, re.I))
    return "Futaba" if fut and not jr else "JR" if jr and not fut else None


def kit_sum(p):
    """The sum of the includes qty of a hardware kit, or None when a row has no integer qty."""
    rows = p.get("includes") or []
    qtys = [r.get("qty") for r in rows]
    return sum(qtys) if rows and all(type(q) is int and q > 0 for q in qtys) else None


# banned-host: hosts never linked (House of RC, Tamico), and rcscrapyard image addresses; a tamico.de dealer link is
# allowed for Tamiya spares with no maker page, and Xtra Speed's two Tamico listing documents keep their address
BANNED_HOSTS = re.compile(r"https?://[^\s\"')]*(houseofrc|tamico)[^\s\"')]*", re.I)
SCRAP_IMG = re.compile(r"https?://[^\s\"')]*rcscrapyard[^\s\"')]*\.(jpe?g|png|gif|webp)", re.I)
TAMICO_OWNER_DOCS = "data/documents/xtra-speed/tamico-"
OWN_WEBSITE = {"brand/tamico": "https://www.tamico.de"}   # the one record a banned host is the website of (owner, 2026-12-04)
# local-path: a path on someone's computer or in the tools cache in place of a source's address
LOCAL_PATH = re.compile(r"(^|[\s\"'(=])(/home/|/Users/|/tmp/|file://|[A-Za-z]:\\|work/manuals/|cache/)")


def walk_strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from walk_strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from walk_strings(x)


# release-editions-not-grouped: colour, livery and named editions of one kit that share no `range`. The word lists
# and the edition, number and race-number rules are copied from hobbydex-tools tools/data/linkers/release_ranges.toml (and the
# colour words from its tools/data/name_words.toml), the linker that writes the ranges; keep them in step.
EDITION_WORD = re.compile(r"[^\W_]+(?:[.][^\W_]+)*")
EDITION_RANGE_STOP = {
    "flux", "drift", "sport", "rtr", "arr", "kit", "brushless", "brushed", "combo", "lipo", "nimh", "evo", "pro", "v2",
    "v3", "v4", "ver", "version", "2wd", "4wd", "waterproof", "w", "with", "and", "bundle", "set", "pack", "edition",
    "limited", "special", "spec", "late", "early", "model", "type", "tuned", "mk", "gen", "body", "chassis", "wheels",
    "tires", "tyres", "tire", "radio", "battery", "charger", "readyset", "ready", "to", "run", "upgrade", "upgraded",
    "hop", "up"}
# editions that are another product (a chassis material, surface, class or a limited run), not a colour or livery
EDITION_STOP = {
    "limited", "special", "anniversary", "launch", "collector", "collectors", "deluxe", "standard", "premium", "first",
    "signature", "classic", "ultimate", "pro", "race", "racing", "competition", "comp", "trail", "elite", "champion",
    "championship", "tour", "team", "factory", "founder", "founders", "owner", "owners", "debut", "carbon",
    "graphite", "alu", "aluminium", "aluminum", "flex", "solid", "carpet", "dirt", "clay", "turf", "astro", "asphalt",
    "offroad", "onroad", "street", "track", "short", "long", "lwb", "swb", "lite", "light", "heavy", "max", "plus",
    "mini", "micro", "big", "small", "wide", "narrow", "lowered", "lifted", "scale", "basic", "starter", "beginner",
    "kids"}
EDITION_NUMBER_GAP = 50
EDITION_DAYS = 400
# colour words (name_words.toml [colour] base and material, link_release_ranges EXTRA_COLOURS) and the paint-name
# words around them (modifier, link_release_colours EXTRA_MOD and TRAIL)
RANGE_COLOURS = {
    "black", "white", "red", "blue", "green", "orange", "yellow", "pink", "purple", "violet", "grey", "gray", "silver",
    "gold", "golden", "gunmetal", "chrome", "clear", "silvery", "transparent", "smoke", "brown", "olive", "khaki",
    "tan", "turquoise", "magenta", "teal", "navy", "lime", "cyan", "cerulean", "bronze", "copper", "titanium"}
RANGE_COLOUR_MODS = {
    "light", "dark", "matte", "matt", "fluorescent", "fluo", "neon", "charcoal", "army", "sky", "metallic", "pearl",
    "gloss", "satin", "flat", "bright", "deep", "racing", "candy", "bahama", "lightning", "classic", "electric",
    "magic", "emerald", "daytona", "boost", "sunlight", "emotional", "platinum", "mint", "burnt", "slate", "iconic",
    "grayish", "greyish", "mica", "galaxy", "dust", "ii", "seafoam", "aqua", "gun", "metal"}
RACE_NUMBER = re.compile(r"^(?P<head>.*?)[\s,\-]*(?P<livery>(?:No\.?\s*\d+|#\s*\d+)(?!\w).*)$", re.I)
RACE_YEAR = re.compile(r"(?:19|20)\d\d")


def range_words(name):
    return [m.group().lower() for m in EDITION_WORD.finditer(name or "")]


def colour_clause(ws):
    """True when the words are a colour clause and nothing else: up to five colour and paint-name words (with "and"
    between colours), at least one a colour ("Imperial Blue", "black and red", "Matte Gun Metal")."""
    return (0 < len(ws) <= 5 and any(w in RANGE_COLOURS for w in ws)
            and all(w in RANGE_COLOURS or w in RANGE_COLOUR_MODS or w == "and" for w in ws))


def range_number(n):
    m = re.fullmatch(r"(.*?)(\d+)([A-Za-z]{0,2})", str(n or "").strip())
    return (m.group(1), int(m.group(2)), m.group(3), len(m.group(2))) if m else None


def colour_numbers_near(a, b):
    """Item numbers of one colour range (link_release_ranges near): one pattern and up to 10 apart (161300 /
    161301), the same number with another colour code (30615C / 30615R), or one stem with letter tails of up to
    four (118N02BDBK / 118N02BDGY)."""
    a, b = str(a or "").strip(), str(b or "").strip()
    pa, pb = range_number(a), range_number(b)
    if pa and pb:
        return pa[0] == pb[0] and pa[3] == pb[3] and (pa[1] == pb[1] or (pa[2] == pb[2] and abs(pa[1] - pb[1]) <= 10))
    n = 0
    while n < min(len(a), len(b)) and a[n] == b[n]:
        n += 1
    ta, tb = a[n:], b[n:]
    return (n >= 6 and any(c.isdigit() for c in a[:n]) and ta.isalpha() and tb.isalpha() and len(ta) <= 4
            and len(tb) <= 4 and ta != tb)


def site_colour_code(n):
    """(pattern, stem) of an item number whose colour code the site's colour-sibling rule reads
    (hobbydex src/lib/colourSiblings.ts numberParts): BRS-YW, 34118T1S, 30615C; else None."""
    n = str(n or "").replace(" ", "").upper()
    for pattern, rx in (("dash", r"(.*[A-Z0-9])-[A-Z]{2,3}"), ("type", r"(.*\d)T\dS?"), ("letter", r"(.*\d)[A-Z]{1,2}")):
        m = re.fullmatch(rx, n)
        if m:
            return pattern, m.group(1)
    return None


def colour_diff(a, b):
    """The colour clauses of two names that are equal but for one colour clause each (or one name without it:
    the base release), or None. The names must share at least two words."""
    wa, wb = range_words(a), range_words(b)
    n = 0
    while n < min(len(wa), len(wb)) and wa[n] == wb[n]:
        n += 1
    m = 0
    while m < min(len(wa), len(wb)) - n and wa[-1 - m] == wb[-1 - m]:
        m += 1
    da, db = wa[n:len(wa) - m], wb[n:len(wb) - m]
    if n + m < 2 or da == db or not (da or db):
        return None
    if not all(colour_clause(d) for d in (da, db) if d):
        return None
    return " ".join(da), " ".join(db)


def edition_diff(a, b):
    """The edition texts of two names that differ only in the one or two words before their one "Edition"
    (link_release_ranges edition_diff: Nebula / Supernova Edition), or None; Limited, Founder's, Graphite and the
    other EDITION_STOP editions are other products."""
    wa, wb = range_words(a), range_words(b)
    ia = [i for i, w in enumerate(wa) if w == "edition"]
    ib = [i for i, w in enumerate(wb) if w == "edition"]
    if len(ia) != 1 or len(ib) != 1 or not ia[0] or not ib[0]:
        return None
    ia, ib = ia[0], ib[0]
    if wa[ia:] != wb[ib:]:
        return None
    n = 0
    while n < min(ia, ib) and wa[n] == wb[n]:
        n += 1
    da, db = wa[n:ia], wb[n:ib]
    if not (1 <= len(da) <= 2 and 1 <= len(db) <= 2) or da == db or n < 2:
        return None
    if any(w in EDITION_RANGE_STOP or w in EDITION_STOP or re.search(r"\d", w) for w in da + db):
        return None
    return " ".join(da) + " edition", " ".join(db) + " edition"


def race_split(name):
    """(head words, livery) of a race-numbered name ("... Jaguar XJR-14 No.17 SUGO 1991"), or None
    (link_release_ranges race_split: the race number plus up to four event, year or result words)."""
    m = RACE_NUMBER.match((name or "").strip())
    if not m or re.search(r"[()\"]", m.group("head")):
        return None
    head, livery = range_words(m.group("head")), m.group("livery").strip(" -,")
    tail = range_words(re.sub(r"^(?:No\.?\s*\d+|#\s*\d+)", "", livery, flags=re.I))
    if (len(head) < 2 or len(tail) > 4 or re.search(r"[()\"]", livery)
            or any(w in EDITION_RANGE_STOP or (re.search(r"\d", w) and not RACE_YEAR.fullmatch(w)) for w in tail)):
        return None
    return head, livery


def race_diff(a, b):
    """The liveries of two race-numbered names with the same words before the race number, or None."""
    ra, rb = race_split(a), race_split(b)
    if not ra or not rb or ra[0] != rb[0] or ra[1].lower() == rb[1].lower():
        return None
    ya, yb = ({int(w) for w in range_words(r[1]) if RACE_YEAR.fullmatch(w)} for r in (ra, rb))
    return None if ya and yb and ya != yb else (ra[1], rb[1])


def stem_close(a, b):
    """Item numbers sharing a stem of five or more characters (three digits) that add up to three each:
    32369S17 / 32369LE."""
    a, b = str(a or "").strip().upper(), str(b or "").strip().upper()
    n = 0
    while n < min(len(a), len(b)) and a[n] == b[n]:
        n += 1
    return a != b and n >= 5 and sum(c.isdigit() for c in a[:n]) >= 3 and len(a) - n <= 3 and len(b) - n <= 3


# reissue markers: a name with one of these words (or a year in brackets, "(2026)") that the other name lacks is a
# re-release, never a launch variant (Kyosho Javelin 30618 vs Legendary Series Javelin 30618C)
REISSUE_WORD = re.compile(r"(?i)\bre-?releases?d?\b|\bre-?issues?d?\b|\blegendary\b|\bclassic\b|\banniversary\b"
                          r"|\bvintage\b|\brevival\b|\(\s*(?:19|20)\d\d\s*\)")
# variants come to market together (one announcement, one listing): dates of month or day precision this close
MARKET_DAYS = 90
# race-numbered liveries of one car come out over a year (Kyosho XJR-14 1991: February and December 2026): one range
# (owner, 2026-11-18; hobbydex-tools link_release_ranges RACE_MARKET_DAYS)
LIVERY_MARKET_DAYS = 365


def range_day(r):
    """(day number, precise) of a release's first date (released, announced, seen_by, then year): precise when it
    names the month."""
    for f in ("released", "announced", "seen_by", "year"):
        m = re.match(r"(\d{4})(?:-(\d\d))?(?:-(\d\d))?", str(r.get(f) or ""))
        if m:
            day = (int(m.group(1)) * 12 + int(m.group(2) or 7) - 1) * 30.44 + int(m.group(3) or 1)
            return day, m.group(2) is not None
    return None


def reissue_marks(name):
    return {m.group().lower().replace("-", "") for m in REISSUE_WORD.finditer(name or "")}


def rerelease_targets(r):
    rel = r.get("related") or []
    return {x.get("release") for x in rel if isinstance(x, dict) and x.get("relation") == "rerelease-of"}


def market_bucket(a, b, days=MARKET_DAYS):
    """How two name-matched releases came to market: "together" (dates of month precision at most `days`
    apart: one launch, so one range), "apart" (a re-release: a reissue word or bracketed year only one name has,
    a supersedes or rerelease-of link between them, or re-releases of different originals) or "review" (dates far apart or unknown, no reissue marker: a
    person decides)."""
    if reissue_marks(a.get("name")) != reissue_marks(b.get("name")):
        return "apart"
    ra, rb = rerelease_targets(a), rerelease_targets(b)
    if (a.get("supersedes") in (b.get("id"),) or b.get("supersedes") in (a.get("id"),) or b.get("id") in ra
            or a.get("id") in rb or bool(ra) != bool(rb) or ra != rb):
        return "apart"
    da, db = range_day(a), range_day(b)
    if da and db and da[1] and db[1] and abs(da[0] - db[0]) <= days:
        return "together"
    return "review"


def edition_pair(a, b):
    """Why two releases of one brand, kit, kind and scale read as editions of one range by name and item number
    ("colour", "edition" or "livery" with the two texts), or None. a and b are dicts with name, number and
    depicts. Whether they came to market together is market_bucket's. Two releases with no item number read only
    as colours ("German Tiger I 1220 BB metal, Gray" / "..., Yellow"); one with a number and one without never pair."""
    da, db = a.get("depicts") or {}, b.get("depicts") or {}
    if any(da.get(f) and db.get(f) and str(da[f]).lower() != str(db[f]).lower() for f in ("make", "model")):
        return None
    if not a.get("number") and not b.get("number"):
        c = colour_diff(a["name"], b["name"])
        return ("colour",) + c if c else None
    if not a.get("number") or not b.get("number") or str(a["number"]).strip() == str(b["number"]).strip():
        return None
    e = edition_diff(a["name"], b["name"])
    if e:
        pa, pb = range_number(a["number"]), range_number(b["number"])
        if (pa and pb and pa[0] == pb[0] and pa[3] == pb[3] and pa[2] == pb[2]
                and abs(pa[1] - pb[1]) <= EDITION_NUMBER_GAP):
            return ("edition",) + e
        return None
    r = race_diff(a["name"], b["name"])
    if r:
        return ("livery",) + r if stem_close(a["number"], b["number"]) else None
    c = colour_diff(a["name"], b["name"])
    if not c or not colour_numbers_near(a["number"], b["number"]):
        return None
    sa, sb = site_colour_code(a["number"]), site_colour_code(b["number"])
    if sa and sa == sb and all(x or d.get("color") for x, d in zip(c, (a, b))):
        # the site pairs these by item number and name already (colourSiblings.ts): a colour on both sides, from the
        # name's clause or the colour field ("Volcano EPX Pro RTR, blue/silver" / "..., silver")
        return None
    return ("colour",) + c


# fits-scale-contradicts-kit: a vehicle scale a listing states ("1/16", "1:16", "1/12th"); an inch size ("1/8 in",
# '1/8"') is no scale
LISTED_SCALE = re.compile(r'(?<![\d./])1\s*[/:]\s*(5|6|7|8|10|12|14|16|18|24|28|32|35|36|43)(?:th)?(?![\d"]|\s*(?:in|inch)\b)', re.I)
# the items of a listed car list ("1/18 4WD Temper, 1.9 Barrage"): each item may name a car of its own scale
LISTED_ITEM = re.compile(r"\s*(?:,|;|&|\band\b|/(?!\d))\s*", re.I)
# drive, power and package words a kit name carries beside the car's own name ("1/16 Slash 4X4" is the Slash)
KIT_TRIM = re.compile(r"\b(?:4x4|4wd|2wd|vxl|brushless|brushed|rtr|edition)\b", re.I)


def listed_scales(text):
    """The scales a listing states, as "1/N"."""
    return {"1/" + m for m in LISTED_SCALE.findall(text or "")}


def item_scales_contradict(text, kit_scale):
    """True when every item of a listed car text states a scale and none of them is the kit's ("1/18 Ruckus 4WD" for
    a 1/10 kit). An item with no scale may be the kit's car, so it contradicts nothing."""
    per = [listed_scales(x) for x in LISTED_ITEM.split(text or "") if x.strip()]
    return bool(kit_scale) and bool(per) and all(per) and kit_scale not in set().union(*per)


def scale_divisor(scale):
    """The divisor of a "1/N" scale (1/14.5 is 14.5), or None."""
    m = re.fullmatch(r"1/(\d+(?:\.\d+)?)", scale or "")
    return float(m.group(1)) if m else None


# fits-part-scale-contradicts-kit: scales this far apart are another size class (1/10 and 1/16, not 1/10 and 1/12 or
# 1/24 and 1/27, which share parts)
SCALE_CLASS_RATIO = 1.5


# fits-part-scale-contradicts-kit: the vehicle scale a part's name states ("1/10", "1:10", "1/10th", divisor 5 to 43).
# Not a scale: an inch or other measure ("1/8 in", '1/8"', "1/4 oz", "1/48 Pitch", "1/8 shaft", "1/4 x 3/8",
# "1/8x5/16", "1/4-28"), a ball size ("1/8 Ball", "Diff balls 1/8"), a gear ratio or gear ("1/17 Ratio",
# "1/14 Underdrive", "1/12T", "1/10 (-20%)"), a fraction inside a number ("11/10"). The same rule as hobbydex-tools
# tools/scale_class.py stated(), which the importers and linkers ask before they write a fit.
NAME_SCALE = re.compile(
    r"(?<![\d./])(?<![\d\s][x*]\s)(?<![\d\s][x*])1\s*[/:]\s*(\d{1,2}(?:\.\d)?)(?:th)?"
    r"(?![\d.]?\d|[\"\u201d\u2033'\u2019]|-\d|\s*[x*]\s*\d|\s*\(?[-+]\d+\s*%"
    r"|\s*(?:in|inch|inches|oz|pitch|p|mm|t|balls?|shaft|bore|ratio|underdrive|overdrive)\b)", re.I)
NAME_SCALE_BALL = re.compile(r"\bballs?\b[.\s]*(?:\w+\s+)?$", re.I)


def name_scales(text):
    """The vehicle scales a name states, as "1/N", in order, each once (NAME_SCALE)."""
    text = (text or "").replace("\u00d7", "x")
    out = []
    for m in NAME_SCALE.finditer(text):
        n = m.group(1)
        if not 5 <= float(n) <= 43 or NAME_SCALE_BALL.search(text[max(0, m.start() - 24):m.start()]):
            continue
        s = "1/" + (n[:-2] if n.endswith(".0") else n)
        if s not in out:
            out.append(s)
    return out


# name-scale-without-slash: a scale whose slash an address or a file name dropped ("for 1 10 rc drift", "1_10 Car"). Only with
# a vehicle word after it, so an offset ("0 5 1 5"), a size ("1 9 inch") or a quantity is never one. hobbydex-tools
# tools/scale_class.py slashed() puts the slash back when a record is written.
SPACED_SCALE = re.compile(
    r"(?<![\w.,/-])1[ _](?:5|6|7|8|10|12|14|16|18|24|27|28|30|32|35|36|43)(?:th)? "
    r"(?:scale|rc|car|crawler|buggy|truggy|truck|tractor|touring|drift|motorcycle)s?\b", re.I)


def stated_part_scales(part):
    """The scales a part states: its scale, else its scales, else the one scale its name states."""
    if part.get("scale"):
        return [part["scale"]]
    if part.get("scales"):
        return list(part["scales"])
    named = name_scales(part.get("name"))
    return named if len(named) == 1 else []


def part_scales_contradict(part_scales, kit_scale):
    """True when a part states its scales and every one is another size class than the kit's stated scale."""
    k = scale_divisor(kit_scale)
    ds = [d for d in map(scale_divisor, part_scales or ()) if d]
    return bool(k) and bool(ds) and all(max(d, k) / min(d, k) >= SCALE_CLASS_RATIO for d in ds)


# fits-small-line-to-large-kit: the small-scale product lines a part states by its number (the maker's prefix) or by
# its name, and the largest scale (smallest divisor) a kit of the line has. Kyosho: MZ and MD are Mini-Z (1/24 to
# 1/28), DN is dNaNo (1/43; its screws also fit the 1/24 Mini-Z Buggy).
SMALL_LINES = (
    ("Mini-Z", {"brand/kyosho": ("MZ", "MD")}, re.compile(r"(?i)\bmini-z\b"), 24),
    ("dNaNo", {"brand/kyosho": ("DN",)}, re.compile(r"(?i)\bdnano\b"), 24),
)
# categories made for any car, whatever line the name names (Kyosho's "Mini-Z Low Friction Spray" is for any car)
ANY_SCALE_CATEGORIES = frozenset({"oil-grease", "tool", "glue", "paint", "merchandise", "charger"})


def small_line(brand, number, name, category):
    """(line, smallest kit divisor) of the small-scale line a part states by its number or name, or None."""
    for line, prefixes, word, divisor in SMALL_LINES:
        if (number or "").upper().startswith(prefixes.get(brand, ())):
            return line, divisor
        if category not in ANY_SCALE_CATEGORIES and word.search(name or ""):
            return line, divisor
    return None


def kit_words(name):
    """The words of a kit's name without its scale and its drive, power and package words."""
    return set(re.findall(r"[a-z0-9]+", KIT_TRIM.sub(" ", re.sub(r"^\d+/\d+\s+", "", name or "")).lower()))


def scaled_name_scales(text, kit_name, brand=""):
    """The scales the text states right before a kit's whole name ("1/16 Mini Slash", "1:16 scale Traxxas Mini
    Slash", the brand word optional): the text names that car at that scale."""
    words = (kit_name or "").split()
    if not words:
        return set()
    name = r"[\s-]+".join(map(re.escape, words))
    make = r"(?:" + r"[\s-]+".join(map(re.escape, brand.split())) + r"\s+)?" if brand.strip() else ""
    rx = r"(?<![\d./])1\s*[/:]\s*(\d+)(?:th)?\s+(?:scale\s+)?" + make + name + r"(?![a-z0-9])"
    return {"1/" + m.group(1) for m in re.finditer(rx, text or "", re.I)}


# dimension-plausible: a car's figures times its scale divisor give the full-size figure, which lies in these bounds
# (millimetres; weight in grams times the divisor cubed), kept in tests/invariants/dimension-bounds.toml, which the
# tools' dimension linker reads too.
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dimension-bounds.toml"), "rb") as _f:
    DIM_FULL_SIZE = {k: (lo, hi) for k, lo, hi in tomllib.load(_f)["full_size"]}


def dim_values(v):
    """The numbers of a dimension value: a number, a range { min, max } or a list of { mm, label } options."""
    if isinstance(v, bool):
        return []
    if isinstance(v, (int, float)):
        return [v]
    if isinstance(v, dict):
        return [x for x in (v.get("min"), v.get("max")) if isinstance(x, (int, float))]
    if isinstance(v, list):
        return [o["mm"] for o in v if isinstance(o, dict) and isinstance(o.get("mm"), (int, float))]
    return []


def scale_divisor(scale):
    m = re.fullmatch(r"1/(\d+(?:\.\d+)?)", str(scale or "").strip())
    return float(m.group(1)) if m else None


def dimension_problems(dims, scale):
    """What is implausible in a dimensions table (or a body's wheelbase and track) for a car of this scale: a figure
    whose full-size equivalent is out of DIM_FULL_SIZE, a wheelbase longer than the car, a track more than 5 % wider than the car."""
    out = []
    n = scale_divisor(scale)
    for k, (lo, hi) in DIM_FULL_SIZE.items():
        for x in dim_values(dims.get(k)):
            full = x * (n ** 3 if k == "weight_g" else n) if n else None
            if full is not None and not lo <= full <= hi:
                out.append(f"{k} {x:g} at {scale} is {full:g} full size, outside {lo:g}..{hi:g}")
    wb, ln, wd = dim_values(dims.get("wheelbase_mm")), dim_values(dims.get("length_mm")), dim_values(dims.get("width_mm"))
    if wb and ln and min(wb) > max(ln):
        out.append(f"wheelbase {min(wb):g} mm longer than the length {max(ln):g} mm")
    tracks = [x for k in ("track_mm", "track_front_mm", "track_rear_mm") for x in dim_values(dims.get(k))]
    if tracks and wd and min(tracks) > 1.05 * max(wd):   # a track measured over the tyres may equal the width
        out.append(f"track {min(tracks):g} mm wider than the width {max(wd):g} mm")
    return out


# part-notes-spec-dump: the maker's spec text copied into a part's notes (owner, 2026-11-24: "Extract to standardized
# fields, the rest the user can look up by going to the page of the manufacturer"). The notes split into clauses at
# ";", "|" and a sentence end (never inside brackets or quotes); a spec dump is three or more clauses or comma items
# that are "Label: value", or a clause that is only a labelled figure the part holds in a field ("Weight: 39.9 g" where
# weight_g = 39.9), with or without the colon, or a servo's torque or speed at each voltage its `performance` rows hold
# ("Stall torque 11.82 kg.cm at 6 V, 13.56 kg.cm at 8.4 V"). hobbydex-tools tools/data/linkers/spec_text.toml takes
# them out.
SPEC_CLAUSE_SPLIT = re.compile(r"\s*[;|]\s*|(?<=[^\s.])\.\s+(?=[A-Z0-9\"])")
SPEC_ITEM_SPLIT = re.compile(r",\s+(?=[A-Za-z][^,:：]{0,40}[:：])")
SPEC_LABELLED = re.compile(r"^[A-Za-z][\w .()/&+-]{0,40}?(?:(?<!\d)\s*[:：]|\s*[:：](?!\d))\s*\S")   # not a ratio ("1:8")
_NUM = r"(\d+(?:[.,]\d+)?)"
SPEC_REPEATS = {   # field: the whole clause, group 1 the value
    "weight_g": re.compile(r"(?i)^(?:net\s+)?weight\s*[:：]?\s*(?:about\s+)?" + _NUM + r"\s*g\.?$"),
    "torque_kgcm": re.compile(r"(?i)^torque\s*[:：]?\s*" + _NUM + r"\s*kg[・·.\s-]*cm\.?$"),
    "speed_s": re.compile(r"(?i)^speed\s*[:：]?\s*" + _NUM + r"\s*s(?:ec)?\s*/\s*60\s*(?:°|deg)\.?$"),
    "capacity_mah": re.compile(r"(?i)^capacity\s*[:：]?\s*(\d+)\s*mAh\.?$"),
    "kv": re.compile(r"(?i)^kv\s*[:：]?\s*(\d+)\.?$"),
    "displacement_cc": re.compile(r"(?i)^displacement\s*[:：]?\s*" + _NUM + r"\s*cc\.?$"),
    "bore_mm": re.compile(r"(?i)^bore\s*[:：]?\s*" + _NUM + r"\s*mm\.?$"),
    "stroke_mm": re.compile(r"(?i)^stroke\s*[:：]?\s*" + _NUM + r"\s*mm\.?$"),
}
SPEC_REPEAT_DIMS = re.compile(r"(?i)^(?:dimensions?|size)\s*[:：]?\s*" + _NUM + r"\s*(?:mm)?\s*[x×*]\s*" + _NUM
                              + r"\s*(?:mm)?\s*(?:[x×*]\s*" + _NUM + r")?\s*mm\.?$")
# a servo's torque or speed as a list of "<figure> <unit> at <volts> V", each pair one of its performance rows (or its
# torque_kgcm or speed_s at its voltage)
_AT_V = r"\s*(?:at|@)\s*" + _NUM + r"\s*V"
SPEC_PER_VOLTAGE = {
    "torque_kgcm": (re.compile(r"(?i)^(?:stall\s+)?torque\s*[:：]?\s*(.+?)\.?$"), re.compile(r"(?i)^" + _NUM + r"\s*kg[・·.\s-]*cm" + _AT_V + r"$")),
    "speed_s": (re.compile(r"(?i)^speed\s*[:：]?\s*(.+?)\.?$"), re.compile(r"(?i)^" + _NUM + r"\s*s(?:ec)?\s*/\s*60\s*(?:°|deg)" + _AT_V + r"$")),
}
SPEC_WATERPROOF = re.compile(r"(?i)^waterproof(?:\s*\(stated in the features\))?\.?$")   # the part's waterproof = true
SPEC_RADIO_UNITS = ("transmitter", "receiver", "set")   # read by radio_specs.toml, which keeps a text it cannot place


def spec_clauses(notes):
    """The clauses of a part's notes: split at ";", "|" and a sentence end, never inside brackets or quotes."""
    inside, depth, quote = [], 0, False
    for ch in notes:
        if ch in "(（[":
            depth += 1
        elif ch in ")）]":
            depth = max(0, depth - 1)
        elif ch == '"':
            quote = not quote
        inside.append(depth > 0 or quote)
    out, last = [], 0
    for m in SPEC_CLAUSE_SPLIT.finditer(notes):
        if m.end() > m.start() and not inside[m.start()]:
            out.append(notes[last:m.start()].strip())
            last = m.end()
    out.append(notes[last:].strip())
    return [c for c in out if c]


def _figure(x):
    return float(x.replace(",", "."))


def spec_dump_problem(notes, part):
    """Why a part's notes are a spec dump (see SPEC_CLAUSE_SPLIT), or None."""
    clauses = spec_clauses(notes or "")
    items = [i for c in clauses for i in SPEC_ITEM_SPLIT.split(c)]
    labelled = [i for i in items if SPEC_LABELLED.match(i.strip())]
    if len(labelled) >= 3:
        return f"{len(labelled)} 'Label: value' clauses in notes ({labelled[0][:40]!r}, ...)"
    for c in clauses:
        for field, rx in SPEC_REPEATS.items():
            m = rx.match(c)
            v = part.get(field)
            if m and isinstance(v, (int, float)) and not isinstance(v, bool) and abs(_figure(m.group(1)) - v) < 1e-9:
                return f"notes repeat {field} = {v!r}: {c!r}"
        for field, (head, item) in SPEC_PER_VOLTAGE.items():
            m = head.match(c)
            held = {(float(r["voltage"]), float(r[field])) for r in part.get("performance") or []
                    if isinstance(r, dict) and isinstance(r.get("voltage"), (int, float)) and isinstance(r.get(field), (int, float))}
            if isinstance(part.get(field), (int, float)) and isinstance(part.get("voltage"), (int, float)):
                held.add((float(part["voltage"]), float(part[field])))
            pairs = [item.match(x.strip()) for x in m.group(1).split(",")] if m else []
            if pairs and all(pairs) and all((_figure(p.group(2)), _figure(p.group(1))) in held for p in pairs):
                return f"notes repeat {field} per voltage: {c!r}"
        if part.get("waterproof") is True and SPEC_WATERPROOF.match(c):
            return f"notes repeat waterproof = true: {c!r}"
        m = SPEC_REPEAT_DIMS.match(c)
        dims = part.get("dimensions_mm")
        if m and isinstance(dims, list) and sorted(_figure(x) for x in m.groups() if x) == sorted(float(x) for x in dims):
            return f"notes repeat dimensions_mm = {dims!r}: {c!r}"
    return None


def has_maker_page(links):
    """A link of the part's own (no kind), or of kind maker or archive: the page the rest of the spec is on."""
    return any(isinstance(l, dict) and l.get("kind") in (None, "maker", "archive") for l in links or [])


# spec-unlinked: the fields that name a plug (docs/schema.md); the site links each to the plug's connector spec
PLUG_FIELDS = ("connector", "connectors", "motor_connector", "receiver_connector", "output_connector", "dc_input_connector",
               "balance_connector")


def plug_specs(part):
    """The connector specs a part's plug fields stand for (validate.py PLUG_SPEC). A JST-XH balance lead is the plug
    with one pin more than the pack has cells (docs/schema.md "Batteries"); without a cell count it names none."""
    out = set()
    for f in PLUG_FIELDS[:-1]:
        v = part.get(f)
        for name in v if isinstance(v, list) else [v]:
            s = PLUG_SPEC.get(name) if isinstance(name, str) else None
            out |= {f"spec/connector/{x}" for x in ((s,) if isinstance(s, str) else s or ())}
    cells = part.get("cells")
    if part.get("balance_connector") == "JST-XH" and type(cells) is int and 2 <= cells <= 8:
        out.add(f"spec/connector/jst-xh-{cells + 1}")
    return out


# Inch bearings (hobbydex-tools tools/bearing_sizes.py, the same rules): a bearing whose three sizes are 64ths of an
# inch to the data's three decimals (7.938 = 5/16) or that carries an R-series designation is an inch bearing. Its id
# spells the inch size (spec/bearing/5-16x1-2x5-32-in, flanged-..., thrust-...; R3's odd width as 0.196).
INCH_TOL = 0.0011
R_SERIES = re.compile(r"R\d+(?:-\d+)?")
BEARING_PREFIX = {"thrust": "thrust-", "flanged": "flanged-", "radial-ball": ""}


def inch_fraction(mm):
    """'5/16' for 7.938 mm, '1 1/4' for 31.75, '1' for 25.4: the 64th of an inch within INCH_TOL, else None."""
    if isinstance(mm, bool) or not isinstance(mm, (int, float)) or mm <= 0:
        return None
    n = round(mm / 25.4 * 64)
    if n == 0 or abs(n * 25.4 / 64 - mm) > INCH_TOL:
        return None
    whole, rest = divmod(n, 64)
    if rest == 0:
        return str(whole)
    g = 64
    while rest % 2 == 0 and g > 1:
        rest, g = rest // 2, g // 2
    return f"{whole} {rest}/{g}" if whole else f"{rest}/{g}"


def bearing_inch_id(spec):
    """The id an inch bearing spec must have, or None for a metric (or part-metric) bearing."""
    dims = [spec.get(k) for k in ("bore_mm", "outer_mm", "width_mm")]
    f = [inch_fraction(v) for v in dims]
    if not all(f):
        if not (spec.get("designation") and R_SERIES.fullmatch(str(spec["designation"])) and all(isinstance(v, (int, float)) for v in dims)):
            return None
        f = [x or f"{v / 25.4:.3f}" for x, v in zip(f, dims)]
    key = "x".join(s.replace(" ", "_").replace("/", "-") for s in f) + "-in"
    return f"spec/bearing/{BEARING_PREFIX.get(spec.get('type'), '')}{key}"


# depicts-model-listing-text: words of a shop listing, never of a real vehicle's model: a dealer's "serie <item
# number>", an item number (five or more digits), a percentage, a size in mm, a body material, the RC platform or
# chassis code the car is sold on (FCX24M, SCX24, UCX1802PRO, TRX-4, Mini-Z MR-015MM-N), "licensed", a trademark
# written out on the word ("CorvetteTM"), a scale written with a space ("1 10"), a wheelbase ("wb 240"), "full metal",
# "bodyshell", "cab-only", "toy" and what follows a colon. The vehicles linker of hobbydex-tools stops a model at the
# same words and cuts a stated model at them (tools/data/linkers/vehicles.toml, patterns.stop and patterns.listing).
DEPICTS_LISTING_TEXT = re.compile(r"""(?ix)
    \bserie\s+\d | (?<![\w.])\d{5,}[a-z]*\b | % | \b\d+(?:\.\d+)?\s?mm\b
  | \b(?:abs|hard\s+plastic|plastic|lexan|polycarbonate|resin|full\s+metal)\b | \blicensed\b
  | \b(?:fcx|scx|ucx|utb)\d+\w* | \btrx-?\d+\w* | \bm[a-z]-0\d{1,2}\w* | \bmini-z\b | (?-i:[a-z]TM\b)
  | \b1\s(?:5|6|8|10|12|14|16|18|24|28|32|43)\b | \bwb\s?\d{3}\b | \bbodyshell\b | \bcab-only\b | \btoy\b | :\s
  | \s*/\s*(?:inferno|drx)\b
""")


def depicts_listing_text(model):
    """The listing words in a depicts model (a list of the matches), or [] for a clean model."""
    return [m.group(0) for m in DEPICTS_LISTING_TEXT.finditer(model or "")]


# battery-pack-material: a battery pack by its name (a voltage, a capacity, a discharge rate, or its chemistry with a
# capacity), not a battery holder, strap or connector. "Carbon Pro LiPo 5500mAh" is a pack of Team Orion's Carbon series.
BATTERY_PACK = re.compile(r"(?i)\d(?:\.\d+)? ?v\b|\d ?mah|\b\d+ ?c\b|\blithium\b|\bli(?:-?po|fe) ?\d{3,}")


def depicts_slug_model(model):
    """True for a depicts model of two or more words written all in lower case, a shop address's words
    ("s13 silvia pandem v3"): the vehicles linker gives such a model the spelling its words have elsewhere."""
    model = model or ""
    return len(model.split()) > 1 and model == model.lower() and any(c.isalpha() for c in model)


# brand-notes-research-wording: how a fact was found, in a brand's notes; the site shows them to visitors as the brand's
# description (owner, 2026-12-03). The evidence goes in hobbydex-tools docs/brand-research.md.
BRAND_RESEARCH = re.compile(r"""(?ix)
    \bbest[ -](?:supported|guess)\b | \bstatus[ ](?:active|dormant|gone)\b | \b(?:country|website|official[ ]site):
  | \bcountry[ ](?:is|from|not|none|stated|given)\b | \bno[ ]country\b | (?-i:\bCountry[ ][A-Z]{2}\b)
  | \b(?:not|never|is|are)[ ]stated\b | \bstated[ ]by\b
  | \b(?:read|checked|rechecked|seen|live|captures?|reported|found)\b[^.;]{0,30}\b20\d\d-\d\d
  | \bread[ ](?:through|via|from)\b | \b(?:data|records?)[ ](?:is|are|comes?)[ ](?:read[ ])?from\b
  | \bweb[ ]search | \bcrawl[ ]queue\b | \bcdx\b | \bsitemap | \brobots\.txt | \bcloudflare\b | \bgpsr\b | \bproduct[ -]safety\b
  | \bwayback\b | \binternet[ ]archive\b | \barchived?[ ](?:cop|capture|hold|page) | \bno[ ]longer[ ]resolves\b | \bparked\b
  | \bno[ ](?:official[ ]|maker[ ])?(?:web)?site\b | \bnot[ ]imported\b | \bimported:
  | \bper[ ](?:its|the|their|retailers)\b | \b(?:about(?:[ ]us)?|contacts?|home|history)[ ]page\b | \b(?:site|shop|store)(?:'s)?[ ]footer\b
  | \bproduct[ ]handle | \bsku[ ]prefix | \b(?:shopify|shopline|woocommerce|wix)\b
  | \b(?:brand|company|doc|kit|part|release)/[a-z0-9]""")


def brand_research_wording(notes):
    """The research wording in a brand's notes, in the order it is said."""
    return [m.group(0) for m in BRAND_RESEARCH.finditer(notes or "")]


# record-notes-research-wording: how a fact was found, in the notes the site prints on the pages of parts, kits,
# releases, standards and makes (owner, 2026-12-03). It goes in the record's `provenance`, which no page shows; the writer of
# hobbydex-tools moves it there (tools/provenance.py). A plain source ("Name from the maker's manual") and a warning
# ("verify before relying on exact wording") stay in the notes.
PROCESS = r"""
    \bsitemaps?\b | \bcrawl(?:ed|[ ]queue)\b | \bqueued\b | \b(?:un|not[ ])?cached\b | \bin[ ]the[ ]cache\b | \bcdx\b | \bwayback\b
  | \binternet[ ]archive\b | \bproduct[ ](?:url|handle)\b | \b(?:page|product)(?:'s)?[ ]address\b | \baddress[ ]of[ ]its\b
  | \bweb[ ]search\b | \brobots\.txt | \bgpsr\b | \bbest-supported\b | \bhttp[ ][45]\d\d\b"""
RECORD_RESEARCH = re.compile(r"(?ix)" + PROCESS + r"""
  | \bmaker[ ]page[ ]on[ ]record\b | \bpartial[ ]record\b | \b(?:in|from)[ ](?:the|our)[ ]data\b(?![ ]table)
  | \b(?:read|checked|archived)\b[^.;]{0,30}\b20\d\d-\d\d | \barchived[ ]shop[ ]page[ ]of\b
  | \b(?:colour|piece[ ]count)[ ](?:read[ ]from|as[ ]shown[ ]on)[^.;]{0,30}[ ]product[ ]photo\b | \bcontents[ ]not[ ]recorded\b
  | \bocr[ ]engines?\b | \bengines[ ](?:dis)?agree | \btext[ ]layer\b | \bvector[ ]pdf\b
  | \bwhen[ ]read\b | \bread[ ]20\d\d | \bas[ ]archived[ ]on\b | \bcaptur(?:e|ed)\b | \bstore[ ](?:title|skus?): | \brc[ ]?scrapyard\b
  | \bproducts\.json\b | \bstd\.csv\b | \bpublished_at\b | \bper[ ]brand[ ]record\b | \bnot[ ]re-checked\b | \b(?:page|pages)[ ]we[ ]hold\b
  | \bowner's[ ]list\b | \bas[ ]the[ ]owner[ ]gave\b
  | \btools/data\b | [a-z_]+\.py\b | \b(?:owner|coordinator)(?:'s)?[ ](?:decision|fact|correction|report)\b | \b(?:confirmed|given)[ ]by[ ]the[ ](?:user|owner)\b
  | (?-i:\b(?:brand|company|doc|kit|part|release|spec|standard)/[a-z0-9][\w-]*/?)""")
KNOWN_FROM_PARTS = re.compile(r"Known from spare parts only.*", re.S)   # the platform page shows a label instead


def record_research_wording(notes):
    """The research wording in a part's, kit's, release's, standard's or make's notes, in the order it is said."""
    return [m.group(0) for m in RECORD_RESEARCH.finditer(KNOWN_FROM_PARTS.sub("", notes or ""))]


ROW_RESEARCH = re.compile(r"(?ix)" + PROCESS)   # fits and includes rows: the linkers' ids and markers stay, the site hides them


def without_own_website(rid, d):
    """Record d of id rid without its website field when that is the address OWN_WEBSITE allows it, else d as it is."""
    return {k: v for k, v in d.items() if not (k == "website" and rid in OWN_WEBSITE and v == OWN_WEBSITE[rid])}


def foreign_kits(doc, own, kits, numbers):
    """The kits a car manual names that none of its releases has and that its own words do not name: the kit's name, id
    or a release's number, spelled without spaces and hyphens ("M-04M" in "Tamiya M04M chassis")."""
    plain = lambda s: re.sub(r"[^a-z0-9]", "", str(s).lower())   # noqa: E731
    text = " ".join(str(doc.get(k) or "") for k in ("title", "id", "file", "url", "page", "notes"))
    words, whole = set(re.findall(r"[a-z0-9]{2,}", text.lower())), plain(text)
    out = []
    for k in doc.get("kits") or []:
        name, tail = kits.get(k, ""), k.rsplit("/", 1)[-1]
        if k in own or {w for w in re.findall(r"[a-z0-9]{2,}", f"{name} {tail}".lower())} & words:
            continue
        if any(len(p) >= 3 and p in whole for p in (plain(name), plain(tail), *map(plain, numbers.get(k, ())))):
            continue
        out.append(k)
    return out


# fan-page-longer-number: the RC Scrapyard page of another item number. Thunder Tiger writes the colour of a car as digits
# after "-F" (6580-F281 is the red 6580-F); any other letters there (-K10, -A281, -ACF4, -S) are another version.
def is_page_of_another_number(url, number, numbers=(), brand=""):
    """True when the RC Scrapyard page `url` is of a longer item number than `number`: digits go on after it, or, at
    Thunder Tiger, a version code that is not one of the car's own `numbers`."""
    if not url.startswith("https://www.rcscrapyard.net/") or len(number) < (4 if brand == "brand/thunder-tiger" else 5):
        return False
    slug, number = url.lower(), number.lower()
    if any(re.search(f"-{re.escape(n.lower())}(?![0-9a-z])", slug) for n in numbers):
        return False
    if re.search(f"-{re.escape(number)}[0-9]", slug):
        return not (brand == "brand/thunder-tiger" and number.endswith("-f"))
    return brand == "brand/thunder-tiger" and re.search(f"-{re.escape(number)}-(?!f(?![a-z]))[a-z]+[0-9]*(?=[.]htm)", slug) is not None
