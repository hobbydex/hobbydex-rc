"""Validate every TOML file under data/.

Checks: file parses, the file is where tools/layout.py puts its id, required
fields per entity kind, every reference resolves, no duplicate ids, no two paths
that differ only in case. Also the art under art/ (see check_art). Exit code 1 on any error.

Run from the repo root: python3 -I tools/validate.py
"""
import datetime, os, re, sys, tomllib, unicodedata, urllib.parse
from fractions import Fraction
import xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from layout import ART_KINDS, DIRS, art_path, path_for

ROOT = "data"
ART_ROOT = "art"
ART_MAX = 4096   # bytes per art file
ART_PART_CATEGORIES = ("body", "body-accessory")   # the part categories that may have art: a shell, or a part fixed to one
SVG_NS = "http://www.w3.org/2000/svg"
GTIN_PLACEHOLDERS = {"1234567890128", "0000000000000", "1111111111116", "9876543210987"}   # passes the check digit, never printed
GTIN_ASCENDING, GTIN_DESCENDING = "0123456789" * 3, "9876543210" * 3
PATH_DATA = re.compile(r"[MmLlHhVvCcSsQqTtAaZz0-9.,+\-eE ]+")
REQUIRED = {
    "brand": ["id", "name", "status"],
    "kit": ["id", "brand", "name", "category"],
    "release": ["id", "kit", "brand", "name", "status"],   # kind and year: optional, left out when no source states them
    "part": ["id", "brand", "name"],   # number: required unless the brand has item_numbers = false
    "spec": ["id", "category"],
    "doc": ["id", "kind", "title"],
    "shop": ["id", "name", "status"],
    "category": ["id", "name"],
    "standard": ["id", "code", "title"],
    "company": ["id", "name"],
    "make": ["id", "name", "country", "notes"],   # a real vehicle make (docs/schema.md "Makes"); one file per VEHICLE_MAKES entry
}
KINDS = {k: dict(dir=DIRS[k], required=REQUIRED[k]) for k in REQUIRED}
REFS = {  # field -> expected id prefix
    "brand": "brand/", "kit": "kit/", "part": "part/", "spec": "spec/", "source": "doc/", "listed_in": "doc/",
    "publisher": ("brand/", "company/"), "replaces": "part/", "supersedes": "part/", "replaced_by": "standard/",
    "owner": "company/", "parent": "company/",
    "release": "release/",   # a rebrand_of row on a release names the release it is a rebrand of
}
LIST_REFS = {"documents": "doc/", "releases": "release/", "requires": "", "kits": "kit/", "parts": "part/"}   # requires: kit or release ids, checked above
# colour and finish words: a depicts model made only of these is a colour read as the car ("La Ferrari Red" -> "Red")
DEPICTS_COLOUR_WORDS = {
    "red", "blue", "green", "yellow", "white", "black", "silver", "grey", "gray", "orange", "purple", "pink", "gold", "brown",
    "beige", "bronze", "copper", "metallic", "pearl", "matt", "matte", "gloss", "satin", "chrome", "gunmetal", "turquoise",
    "violet", "navy", "maroon", "light", "dark",
}
# real vehicle makes a release or body shell may depict (docs/schema.md "release", depicts); curated, add a make here first
VEHICLE_MAKES = {
    "Abarth", "Acura", "Alfa Romeo", "Alpine", "Aston Martin", "Audi", "BMW", "Bentley", "Bugatti", "Buggyra", "Buick", "Cadillac",
    "Can-Am", "Caterpillar", "Chevrolet", "Citroen", "DAF", "Daihatsu", "Datsun", "DeLorean", "Dodge", "Ducati", "Faun", "Fendt", "Ferrari", "Fiat", "Ford",
    "Freightliner", "GMC", "Hino", "Hitachi", "Honda", "Hummer", "Hyundai", "International", "Isuzu", "Iveco", "Jaguar", "Jeep", "KTM",
    "Kawasaki", "Kenworth", "Komatsu", "Lamborghini", "Lancia", "Land Rover", "Lexus", "Liebherr", "Lotus", "MAN", "Mack",
    "Maserati", "Mazda", "McLaren", "Mercedes-Benz", "Mini", "Mitsubishi", "Nissan", "Opel", "Pagani", "Peterbilt", "Peugeot",
    "Plymouth", "Polaris", "Pontiac", "Porsche", "Ram", "Renault", "Scania", "Seat", "Shelby", "Skoda", "Subaru", "Suzuki",
    "Toyota", "Tyrrell", "UAZ", "Vauxhall", "Volkswagen", "Volvo", "Willys", "Yamaha",
    "Allison", "General Dynamics", "Henschel", "Krauss-Maffei", "Krupp", "MIAG", "Mitsubishi Heavy Industries",  # military vehicle makers (decisions.md 2026-10-20)
}
SOURCE_DATE_FIELDS = {"released", "announced", "year", "model_year", "seen_by", "launched", "ended", "owner", "owner_since"}   # dates and dated facts keep their own *_source fields
SURFACES = {"carpet", "astro", "clay", "dirt", "asphalt", "high-grip"}   # the track surface a race kit is built for

DOUBTABLE = {"release": ("released", "year", "announced"), "brand": ("launched", "ended")}   # dates that may carry <field>_doubt

# scale as a fraction of the real vehicle: "1/10", "1/13.5" (docs/schema.md "kit", "release")
SCALE_RE = re.compile(r"1/\d+(\.\d+)?")
PRINTED_KINDS = {"manual", "supplement", "part_list", "exploded_view", "setup_sheet", "catalog"}
# links: kind (none = the maker's product page); archive = a Wayback capture of a page that is gone (docs/schema.md "links")
LINK_KINDS = {"fan-site", "press", "dealer", "maker", "archive"}
ARCHIVE_URL = re.compile(r"https://web\.archive\.org/web/\d{14}/https?://.+")
YOUTUBE_CHANNEL = re.compile(r"https://www\.youtube\.com/@[A-Za-z0-9._-]+")

ENUMS = {
    "release.status": {"announced", "released", "discontinued"},
    "release.kind": {"kit", "rtr", "arr", "roller", "print"},
    "release.kind_source": {"numbering"},   # the basis of a kind no page states: Tamiya's car-kit numbering (docs/schema.md "release", kind)
    "release.color_source": {"owner"},   # who states a colour the name does not give (docs/schema.md "release", color)
    # kit types (docs/schema.md "kit"); the site gives each a label and an icon (hobbydex src/lib/kitTypes.ts)
    "kit.category": {"buggy", "truggy", "stadium-truck", "short-course", "monster", "desert-truck", "truck", "tractor-truck", "tractor", "race-truck",
                     "crawler", "touring", "formula", "pan-car", "rally", "street-basher", "drift", "drag", "lowrider", "trailer",
                     "speed-run", "kart", "motorcycle", "snowmobile", "tank", "construction", "car", "boat", "oval", "gt", "on-road"},
    # kit drive (docs/schema.md "kit"); tracks: tanks and other tracked vehicles, half-tracks included
    "kit.drive": {"2wd", "4wd", "6wd", "8wd", "fwd", "tracks"},
    "brand.status": {"active", "dormant", "gone"},
    "company.status": {"active", "dormant", "gone"},
    "contains.role": {"kit", "option", "listed"},
    # generic items a release needs from outside the box (docs/schema.md "release", needs); a part is named by part instead
    "needs.item": {"radio", "receiver", "servo", "esc", "motor", "engine", "battery", "charger", "pinion", "tyres", "wheels", "body", "paint", "glue", "fuel", "glow-starter", "tools"},
    "doc.kind": {"manual", "part_list", "exploded_view", "supplement", "catalog", "setup_sheet", "product_page", "news", "owner_report", "video"},
    "equivalent_to.match": {"exact", "functional", "close"},
    "equivalent_to.basis": {"maker", "dimensions"},   # why a servo links its size spec (docs/schema.md "Servos")
    "fits.type": {"direct", "replaces", "modification", "family"},
    "rebrand_of.parts": {"interchangeable", "partly", "unknown"},
    "rebrand_of.certainty": {"likely"},   # absent = confirmed (maker statement, matching part numbers or an owner's statement); likely = specs or looks only (docs/schema.md "rebrand_of")
    "related.relation": {"requires", "fits", "use-with", "for", "replaces", "same-colour", "same-part"},
    "same_platform_as.parts": {"interchangeable", "partly", "unknown"},
    "part.material": {"steel", "stainless", "titanium", "aluminium", "brass", "bronze", "plastic", "carbon", "ceramic", "carbide", "unknown"},
    # where a pack_qty came from (docs/schema.md "part"); photo and photos are lower confidence than the text bases
    "part.pack_qty_basis": {"name", "page", "includes", "manual", "distributor", "photo", "photos", "owner"},   # distributor: a dealer's listing states the count (docs/schema.md "part")
    # where a shell's thickness_mm or a body's width_mm came from (docs/schema.md, bodies)
    # why a part is universal (docs/schema.md "part", universal): the maker says so; the category is inherently universal; sold by size or spec; a set of one engine
    "part.universal_basis": {"maker", "category", "size", "engine"},
    "part.thickness_basis": {"name", "page", "manual", "flyer", "owner"},
    "part.width_basis": {"name", "page", "manual", "flyer", "owner"},
    "part.status": {"available", "discontinued"},   # docs/schema.md "part"; set only where the maker or a shop states it
    "part.category_source": {"curated", "fallback", "manual-section", "photo", "llm"},   # fallback: misc, a part no rule places; manual-section: a section of the maker's manual; photo: read from its product photo; llm: read from its name by a text model (docs/schema.md "category")
    "part.seal": {"open", "metal", "rubber", "rubber-metal"},
    "part.insulation": {"silicone", "pvc", "teflon"},   # wire parts (docs/schema.md "Wires")
    "part.lubricant": {"oil", "grease"},
    "part.viscosity": {"thin", "medium", "thick"},
    "spec.profile": {"regular", "thin"},
    "spec.shape": {"flat", "countersunk", "conical", "flanged", "crush"},   # washer specs (docs/schema.md "Washer specs"); flanged and crush: tube specs (a flanged tube or a crush tube is not a plain one)
    "spec.variant": {"bowed"},   # e-clip specs (docs/schema.md "E-clip specs")
    "spec.motor_type": {"brushed", "brushless"},
    "part.motor_type": {"brushed", "brushless", "both"},   # ESCs (docs/schema.md "ESCs")
    "spec.chemistry": {"lipo", "lihv", "life", "nimh"},
    "part.chemistry": {"lipo", "lihv", "life", "nimh", "liion", "nicd"},
    "part.case": {"hard", "soft", "shorty"},
    "part.name_source": {"ocr", "manufacturer", "manual", "dealer", "owner", "spec"},
    "part.ball_type": {"stud", "nut", "through-hole", "set-screw"},
    "part.paint_type": {"polycarbonate", "lacquer", "acrylic", "enamel"},
    "part.application": {"spray-can", "airbrush", "brush", "marker"},
    "part.paint_role": {"paint", "clear", "primer", "thinner", "cleaner", "masking"},
    "part.fuel": {"nitro", "gasoline"},
    # what a radio part is (docs/schema.md "documents"): set = a transmitter sold with its receiver
    "part.radio_unit": {"transmitter", "receiver", "set", "gyro"},
    "part.shock_part": {"complete", "body", "shaft", "piston", "cap", "rebuild-kit", "rod-end", "spring-cup"},
}
ENUMS["release.category"] = ENUMS["kit.category"]   # a release's kit type override (docs/schema.md "release", category)
# engine fields (docs/schema.md "Engines"): only on engine-fuel parts, numbers in these ranges
# servo spec fields (docs/schema.md "Servos"): bearings, bearing_kind, dead_band_us, frequency_hz
SERVO_FIELDS = ("bearings", "bearing_kind", "dead_band_us", "frequency_hz")
SERVO_BEARING_KIND = {"ball", "bushing"}
PERFORMANCE_KEYS = {"voltage", "torque_kgcm", "torque_ozin", "speed_s", "source"}   # a servo's figures at one voltage (docs/schema.md "Servos")


def check_performance(path, d):
    """A servo's performance rows: one per voltage (3..30 V, ascending), a torque (kg-cm) or a speed (s per 60 degrees)
    each, the document that states them; the top-level torque_kgcm and speed_s agree with the row at `voltage` (a torque to 0.05:
    a headline torque converted from oz-in may be rounded to one decimal)."""
    out = []
    pf = d.get("performance")
    if pf is None:
        return out
    if d.get("category") != "servo":
        return [f"{path}: performance only on servos (category servo)"]
    num = lambda x, lo, hi: isinstance(x, (int, float)) and not isinstance(x, bool) and lo <= x <= hi
    if not (isinstance(pf, list) and pf and all(isinstance(r, dict) for r in pf)):
        return [f"{path}: performance should be a non-empty list of {{ voltage, torque_kgcm, torque_ozin, speed_s, source }}"]
    volts = []
    for i, r in enumerate(pf):
        extra = sorted(set(r) - PERFORMANCE_KEYS)
        if extra:
            out.append(f"{path}: performance[{i}] has {', '.join(extra)}; a row holds only {', '.join(sorted(PERFORMANCE_KEYS))}")
        if not num(r.get("voltage"), 3, 30):
            out.append(f"{path}: performance[{i}].voltage {r.get('voltage')!r} should be the volts the figures are stated at (3..30)")
        else:
            volts.append(r["voltage"])
        if "torque_kgcm" not in r and "speed_s" not in r:
            out.append(f"{path}: performance[{i}] needs torque_kgcm or speed_s")
        if "torque_kgcm" in r and not num(r["torque_kgcm"], 0.05, 500):
            out.append(f"{path}: performance[{i}].torque_kgcm {r['torque_kgcm']!r} should be kg-cm (0.05..500)")
        if "torque_ozin" in r and not (num(r["torque_ozin"], 1, 7000) and "torque_kgcm" in r):
            out.append(f"{path}: performance[{i}].torque_ozin {r['torque_ozin']!r} should be the stated oz-in (1..7000), beside torque_kgcm")
        if "speed_s" in r and not num(r["speed_s"], 0.005, 2):
            out.append(f"{path}: performance[{i}].speed_s {r['speed_s']!r} should be seconds per 60 degrees (0.005..2)")
        if not isinstance(r.get("source"), str):
            out.append(f"{path}: performance[{i}] needs source, the document that states the figures")
    if volts != sorted(set(volts)):
        out.append(f"{path}: performance rows should have one voltage each, in ascending order")
    at = next((r for r in pf if r.get("voltage") == d["voltage"]), None) if d.get("voltage") is not None else None
    for f in ("torque_kgcm", "speed_s"):
        if at and f in at and f in d and not (num(d[f], 0, 1e9) and num(at[f], 0, 1e9) and abs(d[f] - at[f]) <= (0.0501 if f == "torque_kgcm" else 1e-9)):   # a torque rounded to 0.1
            out.append(f"{path}: {f} {d[f]!r} differs from the performance row at {d['voltage']} V ({at[f]!r})")
    return out
ESC_PROP_FIELDS = ("motor_type", "bec_v", "bec_a", "motor_limit_t", "motor_limit_kv", "nimh_cells", "programming", "resistance_mohm")   # docs/schema.md "ESCs"
# waterproof: the maker's wording on these categories; scales: the vehicle scales a maker names for an electronic part (docs/schema.md "scales")
WATERPROOF_CATEGORIES = ("esc", "motor", "servo", "radio")
SCALES_CATEGORIES = ("esc", "motor", "servo", "battery")
# receiver_connector: the servo plug on an ESC or light controller's lead to the receiver (docs/schema.md "ESCs")
RECEIVER_CATEGORIES = ("esc", "light")
RECEIVER_PLUGS = {"JR", "Futaba", "JR/Futaba"}
ESC_PROGRAMMING = {"card", "box", "app", "bluetooth", "wifi", "buttons", "transmitter"}
ENGINE_NUM = {"displacement_cc": (0.5, 120), "bore_mm": (5, 60), "stroke_mm": (5, 60), "output_hp": (0.05, 20), "output_rpm": (1000, 60000)}
ENGINE_FIELDS = set(ENGINE_NUM) | {"engine_class", "rpm_range", "fuel"}   # bore_mm is also a shock's bore: checked on engines only
PAINT_FINISH = {"gloss", "flat", "semi-gloss", "metallic", "pearl", "fluorescent", "translucent", "clear", "chrome", "flake"}   # part.finish of a paint; other parts' finish ("black oxide") is free

# spec.type per spec category (docs/schema.md: bearing types, nut types)
SPEC_TYPES = {
    "bearing": {"radial-ball", "flanged", "thrust"},
    "pin": {"screw"},   # screw pins: a smooth pin with a head and a short thread (docs/schema.md "Pin specs")
    "nut": {"hex", "nylon-lock", "metal-lock", "lock", "flanged", "flanged-lock", "flanged-nylon-lock", "serrated-flange",
            "serrated-flange-nylon-lock", "dome", "flanged-dome", "square", "knurled", "wing", "wheel"},
    "ball-end": {"stud", "nut", "through-hole", "set-screw"},   # docs/schema.md "Ball-end specs"
    "ring-pinion": {"ring", "pinion"},   # docs/schema.md "Ring and pinion specs"
    "spring-pin": {"slotted", "coiled"},   # docs/schema.md "Spring pin specs"; no type when the name does not say
}
# spring pin specs: the nominal diameters of ISO 8752 (slotted) and ISO 8750 (coiled) that RC names state
SPRING_PIN_DIAMETERS = {1, 1.5, 2, 2.5, 3, 4, 5, 6}
SPRING_PIN_STANDARDS = {"slotted": ["ISO 8752"], "coiled": ["ISO 8750"]}
NUT_PROFILED = {"hex", "nylon-lock", "metal-lock", "lock"}   # the types that come in a regular and a thin height

# which part categories may be `equivalent_to` a spec of each kind
SPEC_PART_CATS = {
    "bearing": {"bearing"}, "screw": {"screw"}, "pin": {"pin"}, "pinion": {"pinion"}, "oil": {"oil-grease"},
    "battery": {"battery"}, "motor": {"motor"}, "servo": {"servo"}, "nut": {"nut"},
    "washer": {"washer-shim"}, "eclip": {"clip"}, "wire": {"wire"}, "circlip": {"clip"},
    "ball-end": {"ball-end"}, "o-ring": {"o-ring-seal"},
    "wheel-hex": {"drivetrain", "wheel", "tire", "suspension"},   # hexes, wheels and tyres with a hex, hubs and axles
    "spring-pin": {"pin"},
}

SIZE_SPEC_CATS = {"ball-end", "o-ring", "circlip"}   # specs keyed by one size, written by tools/link_*_specs.py


# words of a vehicle class (never a named car): a universal part of basis size may keep an applies_to made of these
# and a scale only (docs/schema.md "part", universal)
VEHICLE_CLASS_WORDS = {"buggy", "buggies", "truggy", "truggies", "short", "course", "sc", "sct", "monster", "truck", "trucks",
                       "crawler", "crawlers", "rock", "touring", "car", "cars", "on-road", "onroad", "off-road", "offroad",
                       "road", "on", "off", "stadium", "rally", "drift", "racing", "scale", "scaler", "scalers"}
CLASS_FILLER = {"rc", "fit", "fits", "for", "and", "the", "all", "a", "an", "of"}

def shopify_file_day(url):
    """The UTC day of the smallest ?v= timestamp of a Shopify file URL (a repeated ?v= counts its smallest), or None."""
    vs = [int(v) for v in re.findall(r"[?&]v=(\d{9,11})(?!\d)", url or "")]
    if not vs:
        return None
    return datetime.datetime.fromtimestamp(min(vs), datetime.timezone.utc).date().isoformat()


def class_only_applies_to(value):
    """True when applies_to names only a vehicle class and maybe a scale ("Buggy", "Fit for 1/10 RC Touring Car")."""
    text = re.sub(r"\b1\s?[/:]\s?\d+(?:th)?\b", " ", str(value).lower())
    words = [w for w in re.split(r"[\s,/&+]+", text) if w]
    return bool(words) and all(w in VEHICLE_CLASS_WORDS or w in CLASS_FILLER for w in words) and any(w in VEHICLE_CLASS_WORDS for w in words)

def size_spec_problems(path, d):
    """Problems with a ball-end, O-ring or circlip spec: its size fields, and the id they are keyed by."""
    cat, out = d["category"], []
    if cat == "ball-end":
        b, t = d.get("ball_mm"), d.get("type")
        if not isinstance(b, (int, float)) or isinstance(b, bool) or not 3 <= b <= 14:
            return [f"{path}: ball-end spec needs ball_mm, the ball diameter (3 to 14 mm)"]
        if t not in SPEC_TYPES["ball-end"]:
            return [f"{path}: ball-end spec needs type, one of {sorted(SPEC_TYPES['ball-end'])}"]
        sid = f"spec/ball-end/{g(b)}mm-{t}" + (f"-{d['thread'].lower()}" if "thread" in d else "") + (f"-h{g(d['height_mm'])}" if "height_mm" in d else "")
        if d["id"] != sid:
            out.append(f"{path}: ball-end spec id should be {sid} (ball, type, then thread and height)")
        if "thread" in d and not re.fullmatch(r"M[2-6](\.\d)?", str(d["thread"])):
            out.append(f"{path}: ball-end thread {d['thread']!r} should be M2 to M6 (a metric diameter)")
    elif cat == "o-ring":
        i, c = d.get("inner_mm"), d.get("cross_mm")
        if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (i, c)) or not 0 < c < i:
            return [f"{path}: o-ring spec needs inner_mm and cross_mm, the section thinner than the inner diameter"]
        if d["id"] != f"spec/o-ring/{g(i)}x{g(c)}":
            out.append(f"{path}: o-ring spec id should be spec/o-ring/{g(i)}x{g(c)} (inner, then cross section)")
    elif cat == "circlip":
        s_, t = d.get("shaft_mm"), d.get("thickness_mm")
        if not isinstance(s_, (int, float)) or isinstance(s_, bool) or not 1 <= s_ <= 30:
            return [f"{path}: circlip spec needs shaft_mm (1 to 30 mm)"]
        sid = f"spec/circlip/{g(s_)}mm" + (f"-{g(t)}" if t is not None else "")
        if d["id"] != sid:
            out.append(f"{path}: circlip spec id should be {sid} (shaft, then thickness)")
    return out


INCH_DRIVES = {"hex", "torx", "phillips", "jis", "slot"}


def inch_text(value):
    """An inch length as a reduced fraction in the names' form: "1/2", "1 1/4", "2"."""
    whole, rest = divmod(value, 1)
    if not rest:
        return str(whole)
    frac = f"{rest.numerator}/{rest.denominator}"
    return frac if not whole else f"{whole} {frac}"


def spring_pin_problems(path, d):
    """A spring pin spec: a nominal diameter of ISO 8752 / ISO 8750, a length from 2 to 100 mm, the id and the standard its type gives."""
    dm, lm, t = d.get("diameter_mm"), d.get("length_mm"), d.get("type")
    if dm not in SPRING_PIN_DIAMETERS or isinstance(dm, bool) or not isinstance(lm, (int, float)) or isinstance(lm, bool) or not 2 <= lm <= 100:
        return [f"{path}: spring pin spec needs diameter_mm from {sorted(SPRING_PIN_DIAMETERS)} and length_mm from 2 to 100"]
    errors = []
    if d.get("id") != f"spec/spring-pin/{t + '-' if t else ''}{dm:g}x{lm:g}":
        errors.append(f"{path}: spring pin spec id should be spec/spring-pin/{'<type>-' if t else ''}{dm:g}x{lm:g}")
    if d.get("standards", []) != SPRING_PIN_STANDARDS.get(t, []):
        errors.append(f"{path}: spring pin spec standards should be {SPRING_PIN_STANDARDS.get(t, [])} (its type)")
    return errors


def inch_screw_problems(path, d):
    """Problems with an inch screw spec: a UNC or UNF thread, length_in as a reduced inch fraction (never mm), and the id they are keyed by.

    The id is spec/screw/<standard>-<thread>x<length>in-<head>-<drive> (the length's whole part and fraction joined by "_"
    and "-": "1_1-4in"), with -tapping for a self-tapping screw (docs/schema.md "spec").
    """
    if d.get("category") != "screw":
        return [f"{path}: length_in is only for screw specs"]
    out = []
    if "length_mm" in d:
        out.append(f"{path}: an inch screw spec states length_in and no length_mm (the length is never converted to metric)")
    thread, std, L = d.get("thread"), d.get("thread_standard"), d.get("length_in")
    if not isinstance(thread, str) or not re.fullmatch(r"\d{1,2}-\d{1,2}", thread) or std not in ("UNC", "UNF"):
        return out + [f"{path}: inch screw spec needs thread like \"4-40\" and thread_standard UNC or UNF"]
    value = None
    if isinstance(L, str) and re.fullmatch(r"(\d+ )?\d+(/\d+)?|\d*\.\d+", L):
        try:
            parts = L.split()
            value = int(parts[0]) + Fraction(parts[1]) if len(parts) == 2 else Fraction(L)
        except (ValueError, ZeroDivisionError):
            value = None
    if value is None or value <= 0 or value.denominator not in (1, 2, 4, 8, 16, 32, 64) or inch_text(value) != L:
        out.append(f"{path}: length_in {L!r} should be the length in inches as a reduced fraction (\"1/2\", \"1 1/4\", \"2\")")
        return out
    whole, _, frac = L.rpartition(" ")
    token = (f"{whole}_" if whole else "") + (frac.replace("/", "-") if frac else L) + "in"
    if d.get("drive") not in INCH_DRIVES:
        out.append(f"{path}: inch screw spec needs drive, one of {sorted(INCH_DRIVES)}")
    sid = f"spec/screw/{std.lower()}-{thread}x{token}-{d.get('head')}-{d.get('drive')}" + ("-tapping" if d.get("thread_type") == "self-tapping" else "")
    if d.get("id") != sid:
        out.append(f"{path}: inch screw spec id should be {sid}")
    return out


def gtin_problem(text):
    """None for a barcode of 8, 12, 13 or 14 digits with a valid GS1 check digit that is not a placeholder, else the reason.
    Placeholders pass the check digit: 1234567890128 is the example code dealer pages print for items with no barcode.
    Same rule as hobbydex-tools tools/gtin_codes.py."""
    code = str(text)
    if not (code.isascii() and code.isdigit()) or len(code) not in (8, 12, 13, 14):
        return "is not 8, 12, 13 or 14 digits"
    digits = [int(c) for c in code]
    if (10 - sum(x * (3 if i % 2 == 0 else 1) for i, x in enumerate(reversed(digits[:-1]))) % 10) % 10 != digits[-1]:
        return "has no valid GS1 check digit"
    if code in GTIN_PLACEHOLDERS or len(set(code)) <= 2 or len(code.lstrip("0")) < 7:
        return "is a placeholder code"
    body = code[:-1]
    if len(body) >= 7 and (body in GTIN_ASCENDING or body in GTIN_DESCENDING):
        return "is a placeholder code (counted digits)"
    return None


def g(v):
    """A size as the spec ids write it: 4.0 is 4."""
    return str(int(v)) if float(v).is_integer() else f"{float(v):g}"


def categories():
    """Part categories are the files in data/categories (category/<slug>)."""
    d = os.path.join(ROOT, "categories")
    return {f[:-5] for f in os.listdir(d) if f.endswith(".toml")} if os.path.isdir(d) else set()

def check_required_facts(errors):
    """data/required-facts.toml (docs/schema.md "Required facts"): it parses, and names part categories that exist."""
    import required_facts
    try:
        reg = required_facts.load(os.path.dirname(ROOT))
    except ValueError as e:
        errors.append(f"{os.path.join(ROOT, 'required-facts.toml')}: {e}")
        return
    for cat in sorted(set(reg) - categories()):
        errors.append(f"{os.path.join(ROOT, 'required-facts.toml')}: [{cat}] is not a part category (data/categories)")


def check_case_clashes(errors):
    """Two paths under data/ or art/ that differ only in case (GE/ and Ge/, SG-M3x8 and
    SG-M3X8) cannot both exist in a checkout on a case-insensitive filesystem (macOS, Windows)."""
    seen = {}
    for top in (ROOT, ART_ROOT):
        for dirpath, dirs, files in os.walk(top):
            for name in dirs + files:
                path = os.path.join(dirpath, name)
                other = seen.setdefault(path.lower(), path)
                if other != path:
                    errors.append(f"{path}: differs only in case from {other}; a case-insensitive filesystem cannot hold both")

def make_slug(name):
    """The site's makeSlug (hobbydex src/lib/data.ts): the make's name as a URL part."""
    return re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", name.lower())).strip("-")

RELEASE_RELATIONS = {"rerelease-of"}   # release `related` relations; more are added as needed (docs/schema.md "related")


def _release_date(d):
    """(year, month, day) of a release from `released` (YYYY, YYYY-MM or YYYY-MM-DD) or `year`; None when neither is set."""
    r = d.get("released")
    if isinstance(r, str) and re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?)?", r):
        p = [int(x) for x in r.split("-")]
        return tuple(p + [0] * (3 - len(p)))
    if isinstance(d.get("year"), int):
        return (d["year"], 0, 0)
    return None


def release_own_part(d):
    """The part id a release's own number names (part/<brand>/<number>), or None without a number."""
    brand, num = d.get("brand"), d.get("number")
    if not isinstance(brand, str) or not isinstance(num, str) or not brand.startswith("brand/"):
        return None
    return f"part/{brand[len('brand/'):]}/{num}"


def twin_list(root=None):
    """data/release-twins.toml: the parts that stay parts with a release of their number (reason each)."""
    path = os.path.join(ROOT, "release-twins.toml")
    if not os.path.exists(path):
        return []
    with open(path, "rb") as f:
        return tomllib.load(f).get("twin", [])


def check_release_twins(docs, ids, errors):
    """A release is not a part: no part shares its brand and number with a release unless data/release-twins.toml
    lists it with the reason it is a separate product; the release's own number never appears in its contains,
    unless that row says in_box = true (MJX 16210: a car, and its front upper arms)."""
    parts = {d["id"]: (path, d) for path, kind, d in docs if kind == "part"}
    in_box = {row.get("id") for row in twin_list() if row.get("in_box") is True}
    own = {}
    for path, kind, d in docs:
        if kind == "release":
            # the part a release is: its brand and number, or the part of its id (a number a brand prints with a prefix)
            pids = {release_own_part(d), "part/" + d["id"][len("release/"):]} - {None}
            if isinstance(d.get("numbers"), list) and str(d.get("brand", "")).startswith("brand/"):
                pids |= {f"part/{d['brand'][len('brand/'):]}/{n}" for n in d["numbers"] if isinstance(n, str)}
            for pid in pids:
                own.setdefault(pid, path)
            for row in d.get("contains", []) or []:
                if isinstance(row, dict) and row.get("part") in pids - in_box:
                    errors.append(f"{path}: contains lists its own number {row.get('part')}: a release is not a part (remove the row)")
    twins = {}
    for row in twin_list():
        tid = row.get("id")
        if not isinstance(row.get("reason"), str) or not row["reason"].strip():
            errors.append(f"{os.path.join(ROOT, 'release-twins.toml')}: {tid} needs a reason")
        if tid in twins:
            errors.append(f"{os.path.join(ROOT, 'release-twins.toml')}: {tid} is listed twice")
        twins[tid] = row
        if tid not in parts:
            errors.append(f"{os.path.join(ROOT, 'release-twins.toml')}: {tid} is not a part (remove the entry)")
        elif tid not in own:
            errors.append(f"{os.path.join(ROOT, 'release-twins.toml')}: {tid} has no release of its number (remove the entry)")
    for pid, (path, d) in parts.items():
        if pid in own and pid not in twins:
            errors.append(f"{path}: part {pid} has a release of its number ({own[pid]}): a release is not a part; retire the part (data/retired.toml, replaced_by the release) or list it in data/release-twins.toml with its reason")


def check_release_related(docs, errors):
    rels = {d["id"]: d for _, kind, d in docs if kind == "release"}
    for path, kind, d in docs:
        if kind != "release" or "related" not in d:
            continue
        rows = d["related"]
        if not isinstance(rows, list) or not rows:
            errors.append(f"{path}: related should be a non-empty list")
            continue
        for i, row in enumerate(rows):
            if not isinstance(row, dict) or set(row) != {"release", "relation", "source"}:
                errors.append(f"{path}: related[{i}] should have exactly release, relation and source")
                continue
            if row["relation"] not in RELEASE_RELATIONS:
                errors.append(f"{path}: related[{i}].relation {row['relation']!r} not in {sorted(RELEASE_RELATIONS)}")
            tgt = row["release"]
            if not isinstance(tgt, str) or not tgt.startswith("release/"):
                errors.append(f"{path}: related[{i}].release {tgt!r} should be a release id")
            elif tgt == d.get("id"):
                errors.append(f"{path}: related[{i}] links the release to itself")
            elif tgt not in rels:
                errors.append(f"{path}: related[{i}].release -> {tgt} does not exist")
            else:
                t = rels[tgt]
                if t.get("brand") != d.get("brand"):
                    errors.append(f"{path}: related[{i}] points to another brand ({t.get('brand')})")
                a, b = _release_date(d), _release_date(t)
                if a and b and not b < a:
                    errors.append(f"{path}: related[{i}] -> {tgt} is not older ({'-'.join(map(str, b))} vs {'-'.join(map(str, a))})")
            if not isinstance(row["source"], str) or not row["source"].strip():
                errors.append(f"{path}: related[{i}].source should name the page that says so (doc id or URL)")


def check_release_ranges(docs, errors):
    """Releases sharing a `range` are one car in versions that differ in colour or livery: same brand, kit and
    kind, at least two of them (docs/schema.md "release")."""
    by = {}
    for path, kind, d in docs:
        if kind == "release" and isinstance(d.get("range"), str):
            by.setdefault(d["range"], []).append((path, d))
    for rg, rows in by.items():
        if len(rows) < 2:
            errors.append(f"{rows[0][0]}: range {rg!r} holds only this release")
        for path, d in rows:
            for f in ("brand", "kit", "kind"):
                if d.get(f) != rows[0][1].get(f):
                    errors.append(f"{path}: range {rg!r} mixes {f} {d.get(f)!r} with {rows[0][1].get(f)!r}")

POWERS = ("brushed", "brushless", "nitro", "gas", "none")
POWER_SOURCES = ("name", "kit", "kind", "curated")

def check_release_power(docs, ids, errors):
    """A release's `power` is one of POWERS and comes with `power_source`: "name" (the maker's wording in the release
    name), "kit" (the kit's power), "kind" (a roller has none), "curated", or the id of the part or document that
    states it (docs/schema.md "release")."""
    for path, kind, d in docs:
        if kind != "release" or ("power" not in d and "power_source" not in d):
            continue
        p, s = d.get("power"), d.get("power_source")
        if p not in POWERS:
            errors.append(f"{path}: power = {p!r} not in {list(POWERS)}")
        if not (isinstance(s, str) and (s in POWER_SOURCES or (s.startswith(("part/", "doc/")) and s in ids))):
            errors.append(f"{path}: power_source = {s!r} should be one of {list(POWER_SOURCES)} or an existing part or doc id")
        elif p in ("brushed", "brushless", "nitro", "gas") and s == "kind":
            errors.append(f"{path}: power_source kind only gives power none")

def check_makes(docs, errors):
    """data/makes/<slug>.toml: one record per VEHICLE_MAKES entry, named as the make spells itself. country is the
    ISO 3166 alpha-2 code of the make's home country; notes describe the make with no dates (docs/schema.md "Makes")."""
    seen = set()
    for path, kind, d in docs:
        if kind != "make":
            continue
        name = d.get("name")
        seen.add(name)
        if name not in VEHICLE_MAKES:
            errors.append(f"{path}: make {name!r} is not in VEHICLE_MAKES (add it there first)")
        elif d.get("id") != f"make/{make_slug(name)}":
            errors.append(f"{path}: id should be make/{make_slug(name)} for {name!r}")
        if not (isinstance(d.get("country"), str) and re.fullmatch(r"[A-Z]{2}", d["country"])):
            errors.append(f"{path}: country {d.get('country')!r} should be an ISO 3166 alpha-2 code, such as DE")
        notes = d.get("notes")
        if not (isinstance(notes, str) and notes.strip() == notes and notes):
            errors.append(f"{path}: notes should be one or two sentences")
        elif re.search(r"\b(1[5-9]|20)\d\d(s)?\b|\b\d{1,2}(st|nd|rd|th) century\b", notes):
            errors.append(f"{path}: notes give a date; years need a source, so leave them out")
    for name in sorted(VEHICLE_MAKES - seen):
        errors.append(f"data/makes: no make file for {name!r}")

VEHICLEDB_MAKE = re.compile(r"https://vehiclesdb\.com/makes/([a-z0-9-]+)")
VEHICLEDB_CAR = re.compile(r"https://vehiclesdb\.com/(cars|trucks|motorcycles|mopeds|vans|buses)/([a-z0-9-]+)/([a-z0-9.-]+)")

def check_vehiclesdb(docs, errors):
    """VehiclesDB links (docs/schema.md "Makes", depicts): a make's `vehiclesdb` is its make page; a depicts
    `vehiclesdb` is a car page of the depicted make, and the make is one that has a VehiclesDB link."""
    makes = {d.get("name"): (path, d) for path, kind, d in docs if kind == "make"}
    for path, kind, d in docs:
        if kind == "make" and "vehiclesdb" in d:
            m = VEHICLEDB_MAKE.fullmatch(str(d["vehiclesdb"]))
            if not m:
                errors.append(f"{path}: vehiclesdb should be https://vehiclesdb.com/makes/<slug>, got {d['vehiclesdb']!r}")
        dp = d.get("depicts") if kind in ("release", "part") else None
        if not (isinstance(dp, dict) and "vehiclesdb" in dp):
            continue
        m = VEHICLEDB_CAR.fullmatch(str(dp["vehiclesdb"]))
        if not m:
            errors.append(f"{path}: depicts.vehiclesdb should be https://vehiclesdb.com/<cars|trucks|motorcycles|mopeds|vans|buses>/<make>/<model>, got {dp['vehiclesdb']!r}")
            continue
        make = dp.get("make")
        if make not in makes:
            errors.append(f"{path}: depicts.vehiclesdb needs depicts.make, a make with a VehiclesDB link")
            continue
        link = VEHICLEDB_MAKE.fullmatch(str(makes[make][1].get("vehiclesdb", "")))
        if not link:
            errors.append(f"{path}: depicts.vehiclesdb of {make!r}, whose make has no vehiclesdb link")
        elif link.group(1) != m.group(2):
            errors.append(f"{path}: depicts.vehiclesdb names make {m.group(2)!r}, the make's VehiclesDB make is {link.group(1)!r}")

DEPICTS_BASES = {"page", "shared-code", "model-code"}

def check_depicts_basis(docs, errors):
    """How a depicts was found (docs/schema.md "release", depicts): basis "page" (a page about the release names the make
    with its model code; source = that page) is stated; match "likely" goes with basis "shared-code" (via = a release that
    states the same make and model) or "model-code" (source = the make's own model page). Owner 2026-11-19."""
    depicts = {d.get("id"): d.get("depicts") for _, kind, d in docs if kind == "release"}
    for path, kind, d in docs:
        dp = d.get("depicts") if kind in ("release", "part") else None
        if not isinstance(dp, dict) or not ({"match", "basis", "via", "source"} & set(dp)):
            continue
        match, basis = dp.get("match"), dp.get("basis")
        if match not in (None, "likely") or basis not in DEPICTS_BASES or (match == "likely") != (basis != "page"):
            errors.append(f"{path}: depicts.basis should be \"page\" (stated, no match) or, with match = \"likely\", \"shared-code\" or \"model-code\"; got match {match!r}, basis {basis!r}")
            continue
        src, via = dp.get("source"), dp.get("via")
        if basis in ("page", "model-code") and not (isinstance(src, str) and src.startswith("https://") and via is None):
            errors.append(f"{path}: depicts basis {basis!r} needs source, the https page that names the {'make with the code' if basis == 'page' else 'model'}, and no via")
        elif basis == "shared-code":
            other = depicts.get(via) if isinstance(via, str) else None
            if src is not None or not isinstance(other, dict) or other.get("match") or (other.get("make"), other.get("model")) != (dp.get("make"), dp.get("model")):
                errors.append(f"{path}: depicts basis \"shared-code\" needs via, a release whose stated depicts names the same make and model, and no source; got via {via!r}")

WEBSITE_ARCHIVE = re.compile(r"https://web\.archive\.org/web/(\d{14})/(https?://\S+)")
WEBSITE_NOTE = re.compile(r"domain now (parked|for sale|reused|gone), archived copy")

def _site_host(url):
    """A site's host for comparison: lower case, no port, no www."""
    return (urllib.parse.urlsplit(url).hostname or "").lower().removeprefix("www.")

def check_website_archive(docs, errors):
    """A brand whose website's domain is no longer the maker's (parked, for sale, reused by someone else, or gone)
    keeps `website` and adds `website_archive`, the Wayback capture of its last official page
    (https://web.archive.org/web/<14-digit timestamp>/<URL on the website's host>), with `website_note`
    "domain now <parked|for sale|reused|gone>, archived copy" (docs/schema.md "brand"). The site links the capture,
    never the domain."""
    for path, kind, d in docs:
        if kind != "brand" or not ({"website_archive", "website_note"} & set(d)):
            continue
        arch, note = d.get("website_archive"), d.get("website_note")
        if not d.get("website"):
            errors.append(f"{path}: website_archive and website_note need the website they replace")
        m = WEBSITE_ARCHIVE.fullmatch(arch) if isinstance(arch, str) else None
        if not m:
            errors.append(f"{path}: website_archive should be https://web.archive.org/web/<14-digit timestamp>/<URL>, got {arch!r}")
        elif d.get("website") and _site_host(m.group(2)) != _site_host(str(d["website"])):
            errors.append(f"{path}: website_archive {arch} is not a capture of the website's host {_site_host(str(d['website']))}")
        if not (isinstance(note, str) and WEBSITE_NOTE.fullmatch(note)):
            errors.append(f"{path}: website_note should be \"domain now <parked|for sale|reused|gone>, archived copy\" "
                          f"with website_archive, got {note!r}")

def check_continued_as(docs, errors):
    """A brand's continued_as: the brand it was renamed to or continues as, another one; no cycles (docs/schema.md "brand")."""
    brands = {d.get("id") for _, kind, d in docs if kind == "brand"}
    succ = {}
    for path, kind, d in docs:
        if kind != "brand" or "continued_as" not in d:
            continue
        v = d["continued_as"]
        if not (isinstance(v, str) and v.startswith("brand/")):
            errors.append(f"{path}: continued_as = {v!r} should be a brand id")
        elif v == d.get("id"):
            errors.append(f"{path}: continued_as is the brand itself")
        elif v not in brands:
            errors.append(f"{path}: continued_as -> {v} does not exist")
        else:
            succ[d["id"]] = v
    looped = set()
    for start in succ:
        seen, cur = [], start
        while cur in succ:
            if cur in seen:
                if cur not in looped:
                    errors.append(f"brand continued_as cycle: {' -> '.join(seen[seen.index(cur):] + [cur])}")
                    looped.update(seen)
                break
            seen.append(cur)
            cur = succ[cur]

def check_website_http_only(docs, errors):
    """`website_http_only` (docs/schema.md "brand") is true only, beside an http:// website: the maker's own site
    serves no https, so its pages may be the source of a required-fact marker."""
    for path, kind, d in docs:
        if kind != "brand" or "website_http_only" not in d:
            continue
        if d["website_http_only"] is not True:
            errors.append(f"{path}: website_http_only is true or left out, got {d['website_http_only']!r}")
        elif not str(d.get("website") or "").startswith("http://"):
            errors.append(f"{path}: website_http_only needs an http:// website, got {d.get('website')!r}")

WIKIDATA_ID = re.compile(r"Q[1-9][0-9]*")

def check_wikidata(docs, errors):
    """Wikidata links (docs/schema.md "Makes", "brand", depicts): `wikidata` is the item's Q id, `wikipedia` the English
    Wikipedia article's title as Wikidata's enwiki sitelink gives it, and is only set with `wikidata`. A brand's pair is
    set together, and its article title is its name or one of its aliases (case and spaces aside)."""
    for path, kind, d in docs:
        targets = [("", d)] if kind in ("make", "brand") else []
        dp = d.get("depicts") if kind in ("release", "part") else None
        if isinstance(dp, dict):
            targets.append(("depicts ", dp))
        for label, t in targets:
            if "wikidata" not in t and "wikipedia" not in t:
                continue
            if kind == "brand" and not {"wikidata", "wikipedia"} <= set(t):
                errors.append(f"{path}: wikidata and wikipedia are set together on a brand")
            if not (isinstance(t.get("wikidata"), str) and WIKIDATA_ID.fullmatch(t["wikidata"])):
                errors.append(f"{path}: {label}wikidata should be a Wikidata item id such as Q36, got {t.get('wikidata')!r}")
            title = t.get("wikipedia")
            if "wikipedia" in t and not (isinstance(title, str) and title.strip() == title and title and "\n" not in title
                                         and "#" not in title and "|" not in title and "://" not in title):
                errors.append(f"{path}: {label}wikipedia should be the English article title (spaces, no #), got {title!r}")
            elif kind == "brand" and isinstance(title, str):
                names = [d.get("name", "")] + list(d.get("aliases", []) or [])
                if " ".join(title.replace("_", " ").split()).casefold() not in {" ".join(str(n).split()).casefold() for n in names} \
                        and NON_NAME_ARTICLES.get(d.get("id")) != title:
                    errors.append(f"{path}: wikipedia {title!r} is not the brand's name or one of its aliases {names}, "
                                  f"nor a listed NON_NAME_ARTICLES title")

NON_NAME_ARTICLES = {   # a brand whose article title is not its name: the article's lead names the brand (tools/link_brand_wikipedia.py)
    "brand/futaba": "Futaba Corporation",
    "brand/schumacher": "Schumacher Racing Products",
    "brand/serpent": "Serpent Model Racing Cars",
    "brand/spektrum": "Spektrum RC",
    "brand/tamiya": "Tamiya Corporation",
    "brand/team-associated": "Associated Electrics",
}

NAME_BRAND_EXCEPTIONS = {   # a name that starts with its brand's name on purpose (docs/schema.md "release", "kit", "part")
    "release/kyosho/30645",   # KYOSHO AMERICA: the maker's US company, not a repeat of the brand
    "release/team-associated/9064", "release/team-associated/9065",   # "Team Associated / Yokomo": a shared kit
    "part/fms/FMSC2051", "part/fms/FMSC2139",   # "FMS / ROC": shared with ROC
}

def check_kit_supersedes(docs, errors):
    """A kit's supersedes: the kit it replaces, same brand, one predecessor per kit, no cycles (docs/schema.md "kit")."""
    kits = {d["id"]: d for _, kind, d in docs if kind == "kit"}
    succ = {}
    for path, kind, d in docs:
        if kind != "kit" or "supersedes" not in d:
            continue
        v = d["supersedes"]
        if not (isinstance(v, str) and v.startswith("kit/")):
            errors.append(f"{path}: supersedes = {v!r} should be a kit id")
            continue
        if v == d.get("id"):
            errors.append(f"{path}: supersedes itself")
            continue
        if v not in kits:
            errors.append(f"{path}: supersedes -> {v} does not exist")
            continue
        if kits[v].get("brand") != d.get("brand"):
            errors.append(f"{path}: supersedes -> {v} is of another brand")
        succ[d["id"]] = v
    looped = set()
    for start in succ:   # a chain of kits that replace each other must end, never loop
        seen, cur = [], start
        while cur in succ:
            if cur in seen:
                if cur not in looped:
                    errors.append(f"kit supersedes cycle: {' -> '.join(seen[seen.index(cur):] + [cur])}")
                    looped.update(seen)
                break
            seen.append(cur)
            cur = succ[cur]


PART_NUMBER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+\-]*$")


def check_part_renumbers(docs, errors, retired_ids=(), legacy=(), http_hosts=frozenset()):
    """A part's former_numbers (a renumber: the same part under a number the maker no longer uses) and supersedes (a
    revision: a separate record that replaces this one, one predecessor of the same brand, no cycles). docs/schema.md
    "Renumber or revision". legacy: part ids whose supersedes predates the source rule (data/legacy-part-supersedes.toml).
    http_hosts: the hosts of brands whose own site is http only; their pages may be cited over http, as sources are."""
    def citable(v):
        return isinstance(v, str) and (v.startswith("https://") or (v.startswith("http://") and urllib.parse.urlsplit(v).hostname in http_hosts))
    parts = {d["id"]: d for _, k, d in docs if k == "part"}
    sold_as = {}   # (brand, NUMBER) -> the part id it is sold under (its number or one of its numbers)
    former_ids = {}   # a former id -> the part that holds it
    for pid, d in parts.items():
        for n in [d.get("number"), *(x for x in d.get("numbers") or [] if isinstance(x, str))]:
            if isinstance(n, str):
                sold_as.setdefault((d.get("brand"), n.upper()), pid)
        for f in d.get("former_ids") or []:
            former_ids.setdefault(f, pid)
    claimed = {}   # (brand, NUMBER) -> the part whose former_numbers holds it
    for path, kind, d in docs:
        if kind != "part" or "former_numbers" not in d:
            continue
        fn = d["former_numbers"]
        if not isinstance(fn, list) or not fn or not all(isinstance(n, str) and PART_NUMBER_RE.match(n) for n in fn):
            errors.append(f"{path}: former_numbers should be a non-empty list of part numbers")
            continue
        src = (d.get("sources") or {}).get("former_numbers")
        if not citable(src):
            errors.append(f"{path}: former_numbers needs sources.former_numbers, the https page of the maker that prints the number as this part's old one (docs/schema.md \"Renumber or revision\")")
        if len({n.upper() for n in fn}) != len(fn):
            errors.append(f"{path}: former_numbers repeats a number")
        slug = str(d.get("brand", "")).split("/", 1)[-1]
        own = {x.upper() for x in [d.get("number"), *(d.get("numbers") or [])] if isinstance(x, str)}
        for n in fn:
            key = (d.get("brand"), n.upper())
            if n.upper() in own:
                errors.append(f"{path}: former number {n} is the part's own number or one of its numbers")
                continue
            live = sold_as.get(key)
            if live and live != d.get("id"):
                errors.append(f"{path}: former number {n} is a live number of {live}: a revision or a duplicate, not a renumber (docs/schema.md \"Renumber or revision\")")
                continue
            fid = f"part/{slug}/{n}"
            if fid in retired_ids:
                errors.append(f"{path}: former number {n} is a retired id (data/retired.toml): a misread or retired number is neither a renumber nor a revision")
                continue
            if former_ids.get(fid) not in (None, d.get("id")):
                errors.append(f"{path}: former number {n} is a former id of {former_ids[fid]}")
                continue
            other = claimed.setdefault(key, d.get("id"))
            if other != d.get("id"):
                errors.append(f"{path}: former number {n} is also a former number of {other}")
    succ = {}
    for path, kind, d in docs:
        if kind != "part" or "supersedes" not in d:
            continue
        v = d["supersedes"]
        if not (isinstance(v, str) and v.startswith("part/")):
            errors.append(f"{path}: supersedes = {v!r} should be a part id")
            continue
        if v == d.get("id"):
            errors.append(f"{path}: supersedes itself")
            continue
        if v not in parts:
            errors.append(f"{path}: supersedes -> {v} does not exist")
            continue
        if parts[v].get("brand") != d.get("brand"):
            errors.append(f"{path}: supersedes -> {v} is of another brand")
        src = (d.get("sources") or {}).get("supersedes")
        if not citable(src) and d.get("id") not in legacy:
            errors.append(f"{path}: supersedes -> {v} needs sources.supersedes, the https page of the maker that says it replaces this part (docs/schema.md \"Renumber or revision\")")
        succ[d["id"]] = v
    looped = set()
    for start in succ:
        seen, cur = [], start
        while cur in succ:
            if cur in seen:
                if cur not in looped:
                    errors.append(f"part supersedes cycle: {' -> '.join(seen[seen.index(cur):] + [cur])}")
                    looped.update(seen)
                break
            seen.append(cur)
            cur = succ[cur]


def legacy_ids(path):
    """The ids of data/legacy-part-supersedes.toml (ids = [...]), or none when the file is absent."""
    if not os.path.exists(path):
        return set()
    with open(path, "rb") as f:
        return set(tomllib.load(f).get("ids", []))


def check_names_no_brand(docs, errors):
    """A release, kit or part name does not repeat its brand: the site prints the brand in front."""
    brand_names = {d.get("id"): d.get("name", "") for _, k, d in docs if k == "brand"}
    for path, kind, d in docs:
        if kind not in ("release", "kit", "part") or d.get("id") in NAME_BRAND_EXCEPTIONS:
            continue
        bn, name = brand_names.get(d.get("brand"), ""), d.get("name", "")
        if bn and isinstance(name, str) and re.match(re.escape(bn) + " ", name, re.I):
            errors.append(f"{path}: name {name!r} repeats the brand {bn!r}; the site prints it in front (docs/schema.md \"{kind}\")")

# A part name of qualifiers only ("Soft", "Front Lower", "Orange+Grey", "HARD (BLUE)", "2 pcs"): the side, colour,
# hardness, size or "Set" of a longer name that a parser cut. Mirrors tools/name_qualifiers.py in hobbydex-tools and
# rust/hobbydex-validate (the same words and token rules in all three).
QUALIFIER_WORDS = frozenset("""
black white red blue green yellow orange pink purple violet grey gray silver gold golden clear smoke smoked
transparent translucent chrome brown beige navy cyan magenta gunmetal bronze copper matte matt metallic
fluorescent fluo dark lime olive khaki tan cream ivory shiny gloss glossy satin anodized anodised
titanium carbon aluminium aluminum alloy steel brass plastic
soft super medium hard extra ultra firm xsoft xhard
front rear left right upper lower under top bottom center centre middle side both
small large big long short wide narrow thin thick mini standard regular normal
set type pair pairs pcs pc pieces piece and or with w the of for no version ver
""".split())
QUALIFIER_SIZE = re.compile(r"(?i)m?\d+(?:\.\d+)?(?:x\d+(?:\.\d+)?)+(?:mm|cm)?|m\d(?:\.\d+)?|\d+(?:\.\d+)?(?:mm|cm|in|inch|deg|g|pcs|pc|p)"
                            r"|\d+\.\d+|\d{1,2}")
QUALIFIER_SPLIT = re.compile(r"[^0-9A-Za-z.\-]+")
QUALIFIER_NAME_EXCEPTIONS = {   # the maker's own name is made of such words
    "part/losi/LOS-3986",   # "Lower Side Set, Black" (horizonhobby.com)
    "part/schumacher/G331L", "part/schumacher/G331M",   # "T Blue - Large": a T-shirt (Schumacher's spares list)
}

def qualifier_only_name(name, number=None, category=None):
    """True when name is qualifier words (QUALIFIER_WORDS, single letters) and sizes only, with one word at least,
    and is not the number; a paint (named by its colour) or a body (by its model) never."""
    if not isinstance(name, str) or category in ("paint", "body"):
        return False
    if isinstance(number, (str, int)) and not isinstance(number, bool) and name.strip().lower() == str(number).strip().lower():
        return False
    if any(c.isalpha() and ord(c) > 127 and c not in "\u00d8\u00f8" for c in name):
        return False
    words = 0
    for tok in QUALIFIER_SPLIT.split(name):
        tok = tok.strip(".-")
        if not tok:
            continue
        if tok.replace("-", "").isalpha():
            if len(tok) == 1 or tok.lower() in QUALIFIER_WORDS:
                words += 1
                continue
            return False
        if not QUALIFIER_SIZE.fullmatch(tok):
            return False
    return words > 0

def check_qualifier_names(docs, errors):
    """A part's name is not qualifiers only: it names the part, or the part keeps its number (docs/schema.md "part")."""
    for path, kind, d in docs:
        if kind != "part" or d.get("id") in QUALIFIER_NAME_EXCEPTIONS:
            continue
        name, cat = d.get("name"), d.get("category")
        if qualifier_only_name(name, d.get("number"), cat if isinstance(cat, str) else None):
            errors.append(f"{path}: name {name!r} is only qualifiers (a side, colour, hardness, size or set) with no noun; "
                          f"write the full name a source prints, or the number (docs/schema.md \"part\")")

# A pack count, a set or part number and punctuation are not part of a name (former_names_problems)
NAME_COUNT = re.compile(r"\(\s*\d+\s*(?:pcs?\.?|pieces?|ea)?\s*\)|\b\d+\s*(?:pcs?\.?|pieces?|ea)\b|(?<![a-z0-9])x\d+\b", re.I)
NAME_NUMBER = re.compile(r"\b\d{5,}\b")
NAME_CATALOGUE = re.compile(r"^\d{3,6} ")   # a store's catalogue number in front of a name

def name_key(name):
    s = NAME_COUNT.sub(" ", name.lower())
    return re.sub(r"[^a-z0-9]+", " ", NAME_NUMBER.sub(" ", s)).strip()

def restate_key(name, brand=""):
    """name_key() without the brand word (brand: the brand's display name) and a catalogue
    number in front, either one or both, in any order. Mirrors former_names._norm in hobbydex-tools."""
    k, bk = name_key(name), name_key(brand)
    while True:
        prev = k
        if bk and k.startswith(bk + " "):
            k = k[len(bk) + 1:]
        k = NAME_CATALOGUE.sub("", k + " ", count=1).strip()
        if k == prev:
            return k

def former_names_problems(part, brand=""):
    """The former_names entries a part may not keep: the part's own name again once counts, numbers,
    the brand word and a catalogue number go, and a repeat of an earlier entry (case and spacing
    ignored). docs/schema.md "part"."""
    cur = restate_key(part.get("name", "") or "", brand)
    seen, bad = set(), []
    for n in part.get("former_names", []) or []:
        if not isinstance(n, str):
            continue
        norm = re.sub(r"\s+", " ", n).strip().lower()
        # a number the current name carries is part of it: an entry without it is a different name the maker printed
        lost = set(re.findall(r"\b\d{6}\b", part.get("name", "") or "")) - set(re.findall(r"\b\d{6}\b", n))
        if (cur and restate_key(n, brand) == cur and not lost) or norm in seen:
            bad.append(n)
        seen.add(norm)
    return bad

def check_former_names(docs, errors):
    brand_names = {d.get("id"): d.get("name", "") for _, k, d in docs if k == "brand"}
    for path, kind, d in docs:
        if kind == "part":
            for n in former_names_problems(d, brand_names.get(d.get("brand"), "")):
                errors.append(f"{path}: former name {n!r} is the part's name again (a pack count, a set number, the brand word or a catalogue number) or listed twice; a former name is a different name the maker published (docs/schema.md \"part\")")

def check_part_category(docs, errors):
    """Every part has a category (docs/schema.md "category"); a part no rule places is the fallback: misc with category_source "fallback"."""
    for path, kind, d in docs:
        if kind != "part":
            continue
        if not d.get("category"):
            errors.append(f"{path}: a part has no category; every part needs one (a part no rule places is misc with category_source = \"fallback\")")
        elif d.get("category_source") == "fallback" and d["category"] != "misc":
            errors.append(f"{path}: category_source \"fallback\" goes with category misc, not {d['category']}")
        elif d.get("category_source") in ("manual-section", "photo", "llm") and d["category"] == "misc":
            errors.append(f"{path}: category_source \"{d['category_source']}\" places a part in a real category, not misc")

def check_dealer_links(docs, errors):
    """A dealer link (a links entry with kind "dealer", a reseller's product page) is a fallback: a release or part
    with a dealer link has no maker product link (a links entry with no kind) and no maker product page (a
    document of kind product_page), so no dealer page is shown as the official one (docs/schema.md "Links")."""
    doc_kind = {d.get("id"): d.get("kind") for _, k, d in docs if k == "doc"}
    for path, kind, d in docs:
        if kind not in ("release", "part"):
            continue
        links = [l for l in d.get("links", []) if isinstance(l, dict)]
        if not any(l.get("kind") == "dealer" for l in links):
            continue
        maker = [l.get("site") for l in links if "kind" not in l and "gone" not in l]   # a page marked gone is no product page
        pages = [x for x in d.get("documents", []) + [d.get("source")] if doc_kind.get(x) == "product_page"]
        if maker:
            errors.append(f"{path}: dealer link beside a maker product link ({', '.join(map(str, maker))}); drop the dealer link")
        if pages:
            errors.append(f"{path}: dealer link beside a maker product page ({', '.join(pages)}); drop the dealer link")

def art_parts(docs):
    """The ids of the parts that may have art: category body or body-accessory (ART_PART_CATEGORIES)."""
    return {d.get("id") for _, kind, d in docs if kind == "part" and d.get("category") in ART_PART_CATEGORIES}

def check_art(ids, errors, body_parts=frozenset()):
    """art/<kits|releases|parts>/<brand>/<key>.svg: our own outline of a kit, release or body part (category
    body, or body-accessory: a part fixed to a body; art_parts), drawn by the site in its colours. One line:
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 24"> with one or more <path d="..."/> and nothing else
    (no fill, style, transform, class or title), at most ART_MAX bytes, named after a kit, release or body part
    that exists. Returns the number of art files."""
    lower = {i.lower(): i for i in ids if isinstance(i, str)}
    dirs = {DIRS[k]: k for k in ART_KINDS}
    n = 0
    for dirpath, _, files in os.walk(ART_ROOT):
        for fn in sorted(files):
            path = os.path.join(dirpath, fn)
            parts = os.path.relpath(path, ART_ROOT).split(os.sep)
            if len(parts) != 3 or parts[0] not in dirs or not fn.endswith(".svg"):
                errors.append(f"{path}: art goes in {ART_ROOT}/kits/<brand>/<slug>.svg, {ART_ROOT}/releases/<brand>/<key>.svg or {ART_ROOT}/parts/<brand>/<number>.svg")
                continue
            n += 1
            errors.extend(unsafe_name_problems(path))
            eid = f"{dirs[parts[0]]}/{parts[1]}/{fn[:-4]}"
            if os.path.normpath(art_path(eid, ART_ROOT)) != os.path.normpath(path):
                errors.append(f"{path}: art for {eid} belongs at {art_path(eid, ART_ROOT)}")
            if eid not in ids:
                hint = f" (the id is {lower[eid.lower()]}: names match the id exactly)" if eid.lower() in lower else ""
                errors.append(f"{path}: orphan art, no {eid}{hint}")
            elif eid.startswith("part/") and eid not in body_parts:
                errors.append(f"{path}: art is for body parts only, and {eid} is not of category body or body-accessory")
            elif parts[1] != parts[1].lower():
                errors.append(f"{path}: brand directory must be lowercase")
            size = os.path.getsize(path)
            if size > ART_MAX:
                errors.append(f"{path}: {size} bytes, art is at most {ART_MAX}")
                continue
            with open(path, "rb") as f:
                raw = f.read()
            text = raw.decode("utf-8", "replace")
            if not text.startswith("<svg") or "\n" in text.rstrip("\n") or "\r" in text:
                errors.append(f"{path}: art is one line starting with <svg (no XML declaration, doctype or line breaks)")
                continue
            try:
                root = ET.fromstring(raw)
            except ET.ParseError as e:
                errors.append(f"{path}: not well-formed XML: {e}")
                continue
            if root.tag != f"{{{SVG_NS}}}svg":
                errors.append(f"{path}: root must be <svg xmlns=\"{SVG_NS}\">, got {root.tag}")
                continue
            if root.get("viewBox") != "0 0 48 24":
                errors.append(f"{path}: viewBox must be \"0 0 48 24\", got {root.get('viewBox')!r}")
            extra = sorted(set(root.attrib) - {"viewBox"})
            if extra:
                errors.append(f"{path}: <svg> takes only xmlns and viewBox, not {', '.join(extra)}")
            if (root.text or "").strip():
                errors.append(f"{path}: text inside <svg>")
            if not len(root):
                errors.append(f"{path}: no <path>")
            for el in root:
                tag = el.tag.split("}")[-1]
                if el.tag != f"{{{SVG_NS}}}path":
                    errors.append(f"{path}: only <path> elements, found <{tag}>")
                    continue
                if not el.get("d"):
                    errors.append(f"{path}: <path> without d")
                elif not PATH_DATA.fullmatch(el.get("d")):
                    errors.append(f"{path}: <path> d holds characters that are not path data")
                elif not el.get("d").lstrip().startswith("M"):
                    errors.append(f"{path}: <path> d must start with an absolute M (the export joins the paths into one)")
                extra = sorted(set(el.attrib) - {"d"})
                if extra:
                    errors.append(f"{path}: <path> takes only d (the site sets the fill), not {', '.join(extra)}")
                if len(el) or (el.text or "").strip() or (el.tail or "").strip():
                    errors.append(f"{path}: <path> must be empty")
    return n

def owner_copy_problem(doc):
    """Why a document's owner_copy is wrong, or None: true, on a document with no url and no page."""
    if "owner_copy" in doc and (doc["owner_copy"] is not True or doc.get("url") or doc.get("page")):
        return "owner_copy = true is for the owner's paper that is not online: no url and no page"
    return None


# the plug names of a wire part's `connectors` and of the battery and ESC `connector` field (tools/link_connector_specs.py PLUG_NAME);
# "JR/Futaba" is one plug sold as fitting both servo plugs, so it names both specs; "T-Plug" is the Deans Ultra plug
# under another maker's name (data/specs/connector/deans.toml: "called T-plug or T-connector when other makers build it")
PLUG_SPEC = {
    "XT30": "xt30", "XT60": "xt60", "XT60H": "xt60h", "XT90": "xt90", "XT90-S": "xt90s", "XT150": "xt150",
    "AS150": "as150", "QS8": "qs8", "EC2": "ec2", "EC3": "ec3", "EC5": "ec5", "EC8": "ec8", "IC2": "ic2", "IC3": "ic3", "IC5": "ic5",
    "Deans": "deans", "T-Plug": "deans", "Tamiya": "tamiya", "Mini Tamiya": "tamiya-mini", "JST-RCY": "jst-rcy", "JST-XH": "jst-xh",
    "US style": "us-style", "P5": "p5", "Kyosho S-plug": "kyosho-s-plug",
    "JR": "servo-jr", "Futaba": "servo-futaba", "JR/Futaba": ("servo-jr", "servo-futaba"), "Traxxas iD": "traxxas-trx-id", "Traxxas high-current": "traxxas-high-current",
    "2mm bullet": "bullet-2mm", "3.5mm bullet": "bullet-3.5mm", "4mm bullet": "bullet-4mm", "5mm bullet": "bullet-5mm",
    "6mm bullet": "bullet-6mm", "6.5mm bullet": "bullet-6.5mm", "8mm bullet": "bullet-8mm", "4mm banana": "banana-4mm",
    "5.5mm bullet": "bullet-5.5mm", "MT30": "mt30", "MT60": "mt60", "AS120": "as120", "AS250": "as250", "XT120": "xt120",
    "XT90H": "xt90h", "MR30": "mr30", "MR60": "mr60", "ICM 3+7": "icm-3-7",
}

# charger fields (docs/schema.md "Chargers"): what a charger charges and with which plugs, each stated by the maker
CHARGER_FIELDS = ("charges", "power_ac_w", "power_dc_w", "charge_current_a", "ac_input_v", "mains_plug", "mains_plug_basis",
                  "dc_input_v", "dc_input_connector", "output_connector", "balance_ports", "charger_source")
CHARGES = {"lipo", "lihv", "life", "liion", "nimh", "nicd", "pb", "nizn"}
MAINS_PLUGS = {"EU", "UK", "US", "AU"}
BALANCE_PORTS = {"JST-XH", "JST-EH", "XHP", "TP", "FP", "EHR", "Hyperion"}


def check_charger(path, d):
    errors = []

    def num(x, lo, hi):
        return isinstance(x, (int, float)) and not isinstance(x, bool) and lo <= x <= hi

    def rng(x, lo, hi):
        return isinstance(x, list) and len(x) == 2 and all(num(v, lo, hi) for v in x) and x[0] <= x[1]

    def plug(x):
        return isinstance(x, str) and x in PLUG_SPEC
    ch = d.get("charges")
    if ch is not None and not (isinstance(ch, list) and ch and len(set(ch)) == len(ch) and all(c in CHARGES for c in ch)):
        errors.append(f"{path}: charges {ch!r} should be a list of {sorted(CHARGES)}")
    for k, hi in (("power_ac_w", 3000), ("power_dc_w", 6000), ("charge_current_a", 200)):
        if k in d and not num(d[k], 0.1, hi):
            errors.append(f"{path}: {k} {d[k]!r} should be a number up to {hi}")
    if "ac_input_v" in d and not rng(d["ac_input_v"], 90, 260):
        errors.append(f"{path}: ac_input_v {d['ac_input_v']!r} should be [min, max] volts (90..260)")
    if "dc_input_v" in d and not rng(d["dc_input_v"], 3, 60):
        errors.append(f"{path}: dc_input_v {d['dc_input_v']!r} should be [min, max] volts (3..60)")
    mp, mb = d.get("mains_plug"), d.get("mains_plug_basis")
    if mp is not None and mp not in MAINS_PLUGS:
        errors.append(f"{path}: mains_plug {mp!r} should be one of {sorted(MAINS_PLUGS)}")
    if (mp is None) != (mb is None) or (mb is not None and mb not in ("maker", "name")):
        errors.append(f"{path}: mains_plug_basis is \"maker\" (page or manual) or \"name\" (the part name says EU/UK/US/AU), and goes with mains_plug")
    dc = d.get("dc_input_connector")
    if dc is not None and not plug(dc):
        errors.append(f"{path}: dc_input_connector {dc!r} is not a plug name (validate.py PLUG_SPEC)")
    oc = d.get("output_connector")
    if oc is not None and not (isinstance(oc, list) and oc and len(set(oc)) == len(oc) and all(plug(x) for x in oc)):
        errors.append(f"{path}: output_connector {oc!r} should be a list of plug names (validate.py PLUG_SPEC)")
    bp = d.get("balance_ports")
    if bp is not None and not (isinstance(bp, list) and bp and len(set(bp)) == len(bp) and all(x in BALANCE_PORTS for x in bp)):
        errors.append(f"{path}: balance_ports {bp!r} should be a list of {sorted(BALANCE_PORTS)}")
    nc = d.get("nimh_cells")
    if nc is not None and not (isinstance(nc, list) and len(nc) == 2 and all(isinstance(x, int) and not isinstance(x, bool) for x in nc) and 0 < nc[0] <= nc[1]):
        errors.append(f"{path}: nimh_cells {nc!r} should be [min, max] cell counts")
    cn = d.get("channels")
    if cn is not None and not (isinstance(cn, int) and not isinstance(cn, bool) and 1 <= cn <= 12):
        errors.append(f"{path}: channels {cn!r} should be a count of 1 to 12 outputs")
    src = d.get("charger_source")
    stated = [k for k in CHARGER_FIELDS + ("channels", "nimh_cells") if k in d and k not in ("charger_source", "mains_plug_basis")]
    needs = bool(stated) and not (stated == ["mains_plug"] and mb == "name")
    if needs and not (isinstance(src, str) and (src.startswith("doc/") or src.startswith("http"))):
        errors.append(f"{path}: charger fields need charger_source (a doc/ id or the maker's page URL)")
    if src is not None and not stated:
        errors.append(f"{path}: charger_source without a charger field")
    return errors


# spec fields (docs/schema.md "Spec fields"): a category's `spec_fields` table is the spec of its parts, one entry per
# field with its type; a field with `cite` names its page in the part's `sources`
SPEC_FIELD_TYPES = {"int", "number", "range", "numbers", "bool", "enum", "enums", "parts", "string", "dims"}


def spec_field_def_problems(path, d):
    """The `spec_fields` of a category file: each entry a field, label and type, enums with their values and labels."""
    errors = []
    seen = set()
    for e in d.get("spec_fields", []):
        if not (isinstance(e, dict) and isinstance(e.get("field"), str) and isinstance(e.get("label"), str) and e.get("type") in SPEC_FIELD_TYPES):
            errors.append(f"{path}: spec_fields entry {e!r} needs field, label and type ({', '.join(sorted(SPEC_FIELD_TYPES))})")
            continue
        if e["field"] in seen:
            errors.append(f"{path}: spec_fields lists {e['field']} twice")
        seen.add(e["field"])
        if (e["type"] in ("enum", "enums")) != bool(e.get("values")):
            errors.append(f"{path}: spec_fields {e['field']}: values go with type enum or enums, and only with them")
        if not isinstance(e.get("cite", False), bool):
            errors.append(f"{path}: spec_fields {e['field']}: cite is true or false")
        if "at" in e and not (isinstance(e["at"], str) and e["at"] != e["field"] and any(isinstance(o, dict) and o.get("field") == e["at"] for o in d.get("spec_fields", []))):
            errors.append(f"{path}: spec_fields {e['field']}: at names another field of spec_fields")
        labels = e.get("labels", {})
        if not (isinstance(labels, dict) and all(isinstance(v, str) and v for v in labels.values())) or not set(labels) <= set(e.get("values") or []):
            errors.append(f"{path}: spec_fields {e['field']}: labels is a table of value = \"display label\" for values it lists")
        w = e.get("when", {})
        if not (isinstance(w, dict) and all(isinstance(v, list) and v for v in w.values())):
            errors.append(f"{path}: spec_fields {e['field']}: when is a table of field = [values]")
    return errors


def spec_field_problems(path, d, fields, ids):
    """A part's values of its category's spec fields: the type, range and values each entry sets, only on the parts its
    `when` names, and a `sources` page for each cited value. A field without `cite` is checked when its entry gives
    bounds (min, max); the others are older fields with their own checks, only their place in the spec is declared."""
    errors = []

    def num(x, lo, hi):
        return isinstance(x, (int, float)) and not isinstance(x, bool) and lo <= x <= hi

    srcs = d.get("sources") or {}
    for e in fields:
        f = e["field"]
        if f not in d or not (e.get("cite") or "min" in e or "max" in e):
            continue
        v, t = d[f], e["type"]
        lo, hi = e.get("min", float("-inf")), e.get("max", float("inf"))
        if any(d.get(k) not in vals for k, vals in e.get("when", {}).items()):
            errors.append(f"{path}: {f} only on parts with " + " and ".join(f"{k} in {vals}" for k, vals in e["when"].items()))
        ok = {
            "int": lambda: isinstance(v, int) and num(v, lo, hi),
            "number": lambda: num(v, lo, hi),
            "range": lambda: num(v, lo, hi) or (isinstance(v, list) and len(v) == 2 and all(num(x, lo, hi) for x in v) and v[0] < v[1]),
            "numbers": lambda: isinstance(v, list) and v and len(set(v)) == len(v) and all(num(x, lo, hi) for x in v),
            "bool": lambda: isinstance(v, bool),
            "enum": lambda: v in e["values"],
            "enums": lambda: isinstance(v, list) and v and len(set(v)) == len(v) and all(x in e["values"] for x in v),
            "parts": lambda: isinstance(v, list) and v and all(
                isinstance(x, dict) and set(x) <= {"part", "name", "note"} and (("part" in x) != ("name" in x))
                and (x.get("part") in ids if "part" in x else isinstance(x["name"], str) and x["name"].strip() == x["name"] != "" and "," not in x["name"])
                and (isinstance(x.get("note", ""), str) and x.get("note", "x").strip() != "") for x in v)
                and len({(x.get("part") or x.get("name"), x.get("note")) for x in v if isinstance(x, dict)}) == len(v),
            "string": lambda: isinstance(v, str) and v.strip() != "",
            "dims": lambda: isinstance(v, list) and 2 <= len(v) <= 3 and all(num(x, 0.01, 10000) for x in v),
        }[t]()
        if not ok:
            hint = {"range": "a number or [min, max]", "numbers": "a list of numbers", "enum": f"one of {e.get('values')}",
                    "enums": f"a list of {e.get('values')}", "parts": "a list of rows { part = <existing part id> } or { name = <the maker's model code> }, each with an optional note"}.get(t, t)
            bounds = f" ({lo}..{hi})" if "min" in e or "max" in e else ""
            errors.append(f"{path}: {f} {v!r} should be {hint}{bounds}")
        if e.get("cite") and f not in srcs:
            errors.append(f"{path}: {f} needs sources.{f}, the maker's page that states it")
    return errors


def check_connectors(docs, ids, errors):
    """A wire part lists the plugs of a lead, adapter or harness in `connectors`, each a plug name with a connector
    spec; a part that is the plug itself is equivalent_to its connector spec instead, so it never has both
    (docs/schema.md "Connector specs")."""
    for path, kind, d in docs:
        if kind != "part" or "connectors" not in d:
            continue
        if d.get("category") != "wire":
            errors.append(f"{path}: connectors is for wire parts (leads, adapters, harnesses), not a {d.get('category')}")
        names = d["connectors"]
        if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names):
            errors.append(f"{path}: connectors should be a non-empty list of plug names, got {names!r}")
            continue
        for n in names:
            if n not in PLUG_SPEC:
                errors.append(f"{path}: connectors {n!r} is not a plug name (validate.py PLUG_SPEC)")
            else:
                for slug in (PLUG_SPEC[n],) if isinstance(PLUG_SPEC[n], str) else PLUG_SPEC[n]:
                    if f"spec/connector/{slug}" not in ids:
                        errors.append(f"{path}: connectors {n!r} has no connector spec spec/connector/{slug}")
        if len(set(names)) != len(names):
            errors.append(f"{path}: connectors lists a plug twice: {names!r}")
        if any(str(e.get("spec", "")).startswith("spec/connector/") for e in d.get("equivalent_to", []) if isinstance(e, dict)):
            errors.append(f"{path}: has connectors and an equivalent_to connector spec; a lead lists its plugs only in connectors")

def check_protocols(docs, ids, errors):
    """A radio part's `protocols` lists protocol specs (spec/protocol/..., category protocol); a protocol spec's
    `compatible` rows name other protocol specs and the radio parts (`via`) that list both (docs/schema.md "Protocol specs")."""
    protocol_ids = {d["id"] for _, kind, d in docs if kind == "spec" and d.get("category") == "protocol"}
    part_ids = {d["id"] for _, kind, d in docs if kind == "part"}
    for path, kind, d in docs:
        if kind == "part" and "protocols" in d:
            names = d["protocols"]
            if d.get("category") != "radio":
                errors.append(f"{path}: protocols only on radio parts, not {d.get('category')}")
            if not isinstance(names, list) or not names or any(n not in protocol_ids for n in names):
                errors.append(f"{path}: protocols should be a non-empty list of protocol spec ids, got {names!r}")
            elif len(set(names)) != len(names):
                errors.append(f"{path}: protocols lists a protocol twice: {names!r}")
        if kind == "spec" and d.get("category") == "protocol":
            if not d["id"].startswith("spec/protocol/"):
                errors.append(f"{path}: a protocol spec id starts with spec/protocol/")
            for row in d.get("compatible", []):
                if not isinstance(row, dict) or row.get("spec") not in protocol_ids or row.get("spec") == d["id"]:
                    errors.append(f"{path}: compatible row {row!r} should name another protocol spec")
                    continue
                for v in row.get("via", []):
                    if v not in part_ids:
                        errors.append(f"{path}: compatible via {v} is not a part")

def check_plugs(docs, ids, errors):
    """`motor_connector` (the plug on an ESC's motor wires, or on a motor's leads) names a PLUG_SPEC plug that has its
    connector spec, and is on esc and motor parts only (docs/schema.md "ESCs"). The battery-side `connector` is not
    checked yet: some values predate PLUG_SPEC (JST-SYP, TRX) and are to be cleaned up first."""
    for path, kind, d in docs:
        if kind != "part" or "motor_connector" not in d:
            continue
        n = d["motor_connector"]
        if d.get("category") not in ("esc", "motor"):
            errors.append(f"{path}: motor_connector only on esc and motor parts, not {d.get('category')}")
        if not isinstance(n, str) or n not in PLUG_SPEC:
            errors.append(f"{path}: motor_connector {n!r} is not a plug name (validate.py PLUG_SPEC)")
            continue
        for slug in (PLUG_SPEC[n],) if isinstance(PLUG_SPEC[n], str) else PLUG_SPEC[n]:
            if f"spec/connector/{slug}" not in ids:
                errors.append(f"{path}: motor_connector {n!r} has no connector spec spec/connector/{slug}")

def check_receiver_plugs(docs, ids, errors):
    """`receiver_connector` (the servo plug on a lead to the receiver: JR, Futaba or JR/Futaba) is on esc and light parts
    only, and names one of those plugs with its servo connector spec (docs/schema.md "ESCs")."""
    for path, kind, d in docs:
        if kind != "part" or "receiver_connector" not in d:
            continue
        n = d["receiver_connector"]
        if d.get("category") not in RECEIVER_CATEGORIES:
            errors.append(f"{path}: receiver_connector only on {', '.join(RECEIVER_CATEGORIES)} parts, not {d.get('category')}")
        if n not in RECEIVER_PLUGS:
            errors.append(f"{path}: receiver_connector {n!r} is not JR, Futaba or JR/Futaba")
            continue
        for slug in (PLUG_SPEC[n],) if isinstance(PLUG_SPEC[n], str) else PLUG_SPEC[n]:
            if f"spec/connector/{slug}" not in ids:
                errors.append(f"{path}: receiver_connector {n!r} has no connector spec spec/connector/{slug}")

SAFE_NAME_CHARS = "A-Za-z0-9._+-"   # file names and id segments: no '*', spaces or other characters a host or archive may refuse

def unsafe_name_problems(path, ident=None):
    """A data or art file name and the segments of a record's id use only SAFE_NAME_CHARS (docs/schema.md "Ids are
    permanent"). Kaggle refused the repository over a file named with '*', and a space breaks links and archives on other
    hosts. Numbers keep the case they are printed with. A former_ids or retired.toml entry is a string, never a file, so it
    may keep the old spelling; it is not checked here."""
    problems = []
    stem = os.path.splitext(os.path.basename(path))[0]
    bad = sorted({c for c in stem if not re.fullmatch(f"[{SAFE_NAME_CHARS}]", c)})
    if bad:
        problems.append(f"{path}: file name has characters outside {SAFE_NAME_CHARS} ({''.join(bad)}); rename it to a safe id")
    if ident is not None:
        bad = sorted({c for c in str(ident) if c != "/" and not re.fullmatch(f"[{SAFE_NAME_CHARS}]", c)})
        if bad:
            problems.append(f"{path}: id {ident!r} has characters outside {SAFE_NAME_CHARS} ({''.join(bad)}); give it a safe id and keep the old one in former_ids")
    return problems

# dimensions on a kit or release (docs/schema.md "Dimensions"): millimetres and grams as the maker states them, with the page
DIM_LENGTHS = ("length_mm", "width_mm", "height_mm", "wheelbase_mm", "track_mm", "track_front_mm", "track_rear_mm", "ground_clearance_mm")
DIM_OPTIONS = ("wheelbase_mm", "track_mm", "track_front_mm", "track_rear_mm")   # may be a list of configurable { mm, label } values
DIM_MEASURES = DIM_LENGTHS + ("weight_g",)
BODY_DIMS = ("wheelbase_mm", "track_mm", "track_front_mm", "track_rear_mm")


def _dim_num(x, hi):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and 0 < x <= hi


def dim_value_ok(v, options, hi=10000):
    """A length: a number of mm above 0, a range { min, max } (min below max), or, where options is true, a list of
    two or more configurable values { mm, label (optional) } with distinct mm."""
    if _dim_num(v, hi):
        return True
    if isinstance(v, dict):
        return set(v) == {"min", "max"} and _dim_num(v["min"], hi) and _dim_num(v["max"], hi) and v["min"] < v["max"]
    if options and isinstance(v, list) and len(v) >= 2:
        ok = all(isinstance(o, dict) and set(o) <= {"mm", "label"} and _dim_num(o.get("mm"), hi)
                 and (("label" not in o) or (isinstance(o["label"], str) and o["label"].strip() == o["label"] and o["label"]))
                 for o in v)
        return ok and len({o["mm"] for o in v}) == len(v)
    return False


def dimension_problems(path, kind, d, ids, http_hosts=frozenset()):
    """The dimensions table of a kit or release, and the wheelbase and track a body states."""
    out = []
    if kind == "part" and any(k in d for k in BODY_DIMS[1:]) and d.get("category") not in ("body", "body-accessory"):
        out.append(f"{path}: track_mm, track_front_mm and track_rear_mm only on a body or body-accessory part (the track the body is made for)")
    if kind == "part" and d.get("category") in ("body", "body-accessory"):
        for k in BODY_DIMS:
            if k in d and not dim_value_ok(d[k], True):
                out.append(f"{path}: {k} should be a number of millimetres above 0, a range {{ min, max }} or a list of {{ mm, label }} options")
        if "track_mm" in d and ("track_front_mm" in d or "track_rear_mm" in d):
            out.append(f"{path}: track_mm is the one track the maker gives; it does not go with track_front_mm or track_rear_mm")
    if "dimensions" not in d:
        return out
    dm = d["dimensions"]
    if kind not in ("kit", "release"):
        out.append(f"{path}: dimensions only on a kit or release")
        return out
    if not isinstance(dm, dict):
        out.append(f"{path}: dimensions should be a table of measures with their source")
        return out
    for k in dm:
        if k not in DIM_MEASURES and k not in ("source", "stated"):
            out.append(f"{path}: dimensions.{k} is not a dimension field ({', '.join(DIM_MEASURES)}, source, stated)")
    if not any(k in dm for k in DIM_MEASURES):
        out.append(f"{path}: dimensions needs at least one measure")
    src = dm.get("source")
    if not (isinstance(src, str) and (src.startswith("https://") or (src.startswith("http://") and urllib.parse.urlsplit(src).hostname in http_hosts)
                                      or (src.startswith("doc/") and src in ids))):
        out.append(f"{path}: dimensions.source should be the https URL or the doc id of the maker page that states the figures")
    for k in DIM_LENGTHS:
        if k in dm and not dim_value_ok(dm[k], k in DIM_OPTIONS):
            extra = " or a list of { mm, label } options" if k in DIM_OPTIONS else ""
            out.append(f"{path}: dimensions.{k} should be a number of millimetres above 0 or a range {{ min, max }}{extra}")
    if "weight_g" in dm and not _dim_num(dm["weight_g"], 100000):
        out.append(f"{path}: dimensions.weight_g should be a number of grams above 0 and up to 100000")
    if "track_mm" in dm and ("track_front_mm" in dm or "track_rear_mm" in dm):
        out.append(f"{path}: dimensions.track_mm is the one track the maker gives; it does not go with track_front_mm or track_rear_mm")
    st = dm.get("stated")
    if st is not None and not (isinstance(st, dict) and st and all(k in DIM_MEASURES and k in dm and isinstance(v, str) and v.strip() for k, v in st.items())):
        out.append(f"{path}: dimensions.stated should be a table of measure field = the value as printed, for measures the table has")
    return out


def options_problems(opts):
    """What is wrong with a part's `options` (docs/schema.md "options"): a non-empty list of tables, each with only a `name`
    (printable text) and `choices` (two or more distinct printable texts)."""
    def text_ok(x):
        return isinstance(x, str) and x.strip() != "" and x.isprintable()
    if not isinstance(opts, list) or not opts:
        return ["options should be a non-empty list of { name, choices } tables"]
    out = []
    for i, o in enumerate(opts):
        if not isinstance(o, dict) or set(o) != {"name", "choices"}:
            out.append(f"options[{i}] should have exactly the keys name and choices")
            continue
        if not text_ok(o["name"]):
            out.append(f"options[{i}].name should be printable text")
        ch = o["choices"]
        if not isinstance(ch, list) or len(ch) < 2 or not all(text_ok(c) for c in ch):
            out.append(f"options[{i}].choices should be a list of two or more printable text strings")
        elif len({c.strip().lower() for c in ch}) != len(ch):
            out.append(f"options[{i}].choices repeats a choice")
    return out


def main():
    ENUMS["part.category"] = categories()
    errors, ids, docs = [], {}, []
    for dirpath, _, files in os.walk(ROOT):
        for fn in sorted(files):
            if not fn.endswith(".toml"):
                continue
            path = os.path.join(dirpath, fn)
            try:
                with open(path, "rb") as f:
                    d = tomllib.load(f)
            except Exception as e:
                errors.append(f"{path}: parse error: {e}")
                continue
            rel = os.path.relpath(path, ROOT)
            if rel in ("retired.toml", "confirmed-distinct.toml", "reviewed-distinct.toml", "usa-spare-reviewed.toml", "legacy-part-supersedes.toml", "release-twins.toml", "required-facts.toml"):
                continue   # retired ids and confirmed pairs, checked below; reviewed numbers are audit-only (audit.py)
            top = rel.split(os.sep)[0]
            kind = next((k for k, v in KINDS.items() if v["dir"] == top), None)
            if kind is None:
                errors.append(f"{path}: unknown entity directory {top}")
                continue
            try:
                expected_path = path_for(str(d.get("id", "")), ROOT)
            except ValueError as e:
                expected_path = None
                errors.append(f"{path}: {e}")
            if expected_path and os.path.normpath(expected_path) != os.path.normpath(path):
                errors.append(f"{path}: id {d.get('id')!r} belongs at {expected_path}")
            if not str(d.get("id", "")).startswith(f"{kind}/"):
                errors.append(f"{path}: id {d.get('id')!r} is not a {kind} id")
            errors.extend(unsafe_name_problems(path, d.get("id", "")))
            if d.get("id") in ids:
                errors.append(f"{path}: duplicate id {d['id']} (also {ids[d['id']]})")
            ids[d.get("id")] = path
            for r in KINDS[kind]["required"]:
                if r not in d:
                    errors.append(f"{path}: missing required field {r}")
            docs.append((path, kind, d))
    gone_brands = {d.get("id") for _, k, d in docs if k == "brand" and d.get("status") == "gone"}   # defunct: everything discontinued
    # hosts of brands whose own site serves http only (website = "http://..."): their maker pages may be linked over http
    http_hosts = {urllib.parse.urlsplit(d["website"]).hostname for _, k, d in docs
                  if k == "brand" and str(d.get("website", "")).startswith("http://")}
    brand_site = {d.get("id"): urllib.parse.urlsplit(d["website"]).hostname for _, k, d in docs if k == "brand" and d.get("website")}
    # an https URL, or an http page of such a brand's own site (a source the maker gives only over http)
    maker_url = lambda u: isinstance(u, str) and (u.startswith("https://") or (u.startswith("http://") and urllib.parse.urlsplit(u).hostname in http_hosts))
    # stable ids: an id is never reused; a changed id stays as former_ids on its successor or in retired.toml
    claimed = {}
    for path, kind, d in docs:
        for old in d.get("former_ids", []):
            if not isinstance(old, str) or not old.startswith(f"{kind}/"):
                errors.append(f"{path}: former_ids entry {old!r} is not a {kind} id")
            elif old in ids:
                errors.append(f"{path}: former id {old} is a live id again ({ids[old]})")
            elif old in claimed:
                errors.append(f"{path}: former id {old} is also claimed by {claimed[old]}")
            claimed[old] = path
    retired_path = os.path.join(ROOT, "retired.toml")
    if os.path.exists(retired_path):
        with open(retired_path, "rb") as f:
            for r in tomllib.load(f).get("retired", []):
                rid = r.get("id")
                if rid in ids:
                    errors.append(f"{retired_path}: retired id {rid} is a live id again ({ids[rid]})")
                if rid in claimed:
                    errors.append(f"{retired_path}: retired id {rid} is also a former id of {claimed[rid]}")
                if not r.get("reason"):
                    errors.append(f"{retired_path}: retired id {rid} needs a reason")
                if r.get("replaced_by") and r["replaced_by"] not in ids:
                    errors.append(f"{retired_path}: {rid} replaced_by {r['replaced_by']} does not exist")
    distinct_path = os.path.join(ROOT, "confirmed-distinct.toml")
    if os.path.exists(distinct_path):   # pairs of parts confirmed as two parts (the audit's ocr-number-twins skips them)
        with open(distinct_path, "rb") as f:
            doc_ids = {d.get("id") for _, kind, d in docs if kind == "doc"}
            seen_pairs = set()
            distinct_doc = tomllib.load(f)
            for p in distinct_doc.get("pair", []):
                pair = frozenset(p.get("parts", []))
                if len(pair) != 2 or any(x not in ids for x in pair):
                    errors.append(f"{distinct_path}: pair {sorted(pair)} needs two live parts")
                elif pair in seen_pairs:
                    errors.append(f"{distinct_path}: pair {sorted(pair)} listed twice")
                seen_pairs.add(pair)
                if not p.get("evidence"):
                    errors.append(f"{distinct_path}: pair {sorted(pair)} needs evidence (a manual that prints each number)")
                for e in p.get("evidence", []):
                    if e not in doc_ids:
                        errors.append(f"{distinct_path}: evidence {e} is not a document")
            # releases whose item numbers differ by a suffix and that the maker sells apart (the audit's release-suffix-twin skips them)
            seen_rel_pairs = set()
            for p in distinct_doc.get("release_pair", []):
                pair = frozenset(p.get("releases", []))
                if len(pair) != 2 or any(x not in ids or not x.startswith("release/") for x in pair):
                    errors.append(f"{distinct_path}: release pair {sorted(pair)} needs two live releases")
                elif pair in seen_rel_pairs:
                    errors.append(f"{distinct_path}: release pair {sorted(pair)} listed twice")
                seen_rel_pairs.add(pair)
                if not p.get("reason"):
                    errors.append(f"{distinct_path}: release pair {sorted(pair)} needs a reason (why the maker sells them apart)")
    codes = {d.get("code") for _, kind, d in docs if kind == "standard"}
    no_numbers = {d.get("id"): d.get("item_numbers") is False for _, kind, d in docs if kind == "brand"}   # makers that print no item numbers
    release_kit = {d.get("id"): d.get("kit") for _, kind, d in docs if kind == "release"}
    manual_links = {d.get("id"): {d[k] for k in ("url", "page") if d.get(k)} for _, kind, d in docs if kind == "doc" and d.get("kind") == "manual"}
    # a document's file url (a maker's Shopify file carries its version timestamp, ?v=, the day it existed; decisions, 2026-11-06)
    doc_urls = {d.get("id"): d["url"] for _, kind, d in docs if kind == "doc" and isinstance(d.get("url"), str)}
    # a dated catalogue or manual document whose printed year bounds a part's seen_by (docs/schema.md, seen_by_source)
    printed_docs = {d.get("id"): str(d["printed"]) for _, kind, d in docs if kind == "doc" and d.get("kind") in PRINTED_KINDS and d.get("printed")}   # any document with a printed date (YYYY or YYYY-MM)
    doc_pages = {d.get("id"): d["page"] for _, kind, d in docs if kind == "doc" and d.get("kind") != "catalog" and d.get("page")}   # a non-catalogue document's maker page
    product_urls = {d.get("id"): d["url"] for _, kind, d in docs if kind == "doc" and d.get("kind") == "product_page" and d.get("url")}   # a product page document's url
    placeholder_kits = {d.get("id") for _, kind, d in docs if kind == "kit" and d.get("placeholder") is True}
    kit_scale = {d.get("id"): d.get("scale") for _, kind, d in docs if kind == "kit"}
    spec_defs = {str(d.get("id", "")).removeprefix("category/"): [e for e in d.get("spec_fields", []) if isinstance(e, dict) and e.get("type") in SPEC_FIELD_TYPES and isinstance(e.get("field"), str)]
                 for _, kind, d in docs if kind == "category"}
    for path, kind, d in docs:
        if kind == "category":
            errors.extend(spec_field_def_problems(path, d))
        if kind == "part" and spec_defs.get(d.get("category")):
            errors.extend(spec_field_problems(path, d, spec_defs[d.get("category")], ids))
        if kind in ("kit", "release") and "scale" in d and not (isinstance(d["scale"], str) and SCALE_RE.fullmatch(d["scale"])):
            errors.append(f"{path}: scale {d['scale']!r} should be a fraction like \"1/10\"")
        if kind == "release" and "scale" in d and d["scale"] == kit_scale.get(d.get("kit")):
            errors.append(f"{path}: scale {d['scale']!r} repeats its kit's; leave it out (docs/schema.md \"release\")")
        if kind == "kit" and "placeholder" in d and not isinstance(d["placeholder"], bool):
            errors.append(f"{path}: placeholder should be true (a group for releases whose chassis no source names yet)")
        if kind == "kit" and "family" in d and not isinstance(d["family"], bool):
            errors.append(f"{path}: family should be true (docs/schema.md \"kit\"): a platform or family label that parts fit; no single car was sold under it")
        if kind == "category" and "terms" in d:   # glossary on the category page (docs/schema.md "category")
            ts = d["terms"]
            if not isinstance(ts, list) or not ts or not all(isinstance(t, dict) and set(t) == {"term", "text"} and all(
                    isinstance(t[k], str) and t[k].strip() == t[k] and t[k] for k in ("term", "text")) for t in ts):
                errors.append(f"{path}: terms should be a list of {{ term, text }} strings")
        if kind == "part" and "source" in d:   # the site reads documents, links and sources on a part, not a single source (docs/schema.md "part")
            errors.append(f"{path}: part has a singular source = {d['source']!r}; put it in documents (a list) instead")
        # a placeholder kit (its chassis unknown) takes a fits row only for the releases the set names (releases, checked
        # below against the kit): a whole-kit fit would put the set on cars of unknown chassis (decision 2026-10-28)
        if kind == "part" and any(isinstance(f, dict) and f.get("kit") in placeholder_kits and not f.get("releases") for f in d.get("fits", []) or []):
            errors.append(f"{path}: fits a placeholder kit without releases; a placeholder takes a part only for the releases it names")
        def check_ref(field, value, where):
            prefix = REFS.get(field)
            if prefix is None:
                return
            if not isinstance(value, str) or not value.startswith(prefix):
                errors.append(f"{path}: {where}{field} = {value!r} should start with {prefix}")
            elif value not in ids:
                errors.append(f"{path}: {where}{field} -> {value} does not exist")
        for k, v in d.items():
            if kind == "release" and k == "related":   # checked with the other releases in check_release_related
                continue
            if kind == "kit" and k == "supersedes":   # checked in check_kit_supersedes
                continue
            if kind == "part" and k == "supersedes":   # checked in check_part_renumbers
                continue
            if kind == "release" and k == "supersedes":   # the release this one replaces (docs/schema.md "release")
                if not (isinstance(v, str) and v.startswith("release/")):
                    errors.append(f"{path}: supersedes = {v!r} should be a release id")
                elif v == d.get("id"):
                    errors.append(f"{path}: supersedes itself")
                elif v not in ids:
                    errors.append(f"{path}: supersedes -> {v} does not exist")
            elif kind == "release" and k == "range":   # versions of one car that differ only in colour or livery (docs/schema.md "release")
                brand_slug = str(d.get("brand", "")).split("/")[-1]
                if not (isinstance(v, str) and re.fullmatch(r"[a-z0-9.-]+/[a-z0-9.-]+-colours", v) and v.split("/")[0] == brand_slug):
                    errors.append(f"{path}: range {v!r} should be <brand slug>/<slug>-colours of the release's own brand")
            elif kind == "release" and k == "kind_source":
                if "kind" not in d:
                    errors.append(f"{path}: kind_source without kind; it says what the kind rests on")
            elif kind == "release" and k == "color_source":
                if "color" not in d:
                    errors.append(f"{path}: color_source without color; it says who states the colour")
            elif kind == "release" and k == "livery":
                if not (isinstance(v, str) and v.strip() == v and v):
                    errors.append(f"{path}: livery {v!r} should be a non-empty string without edge spaces")
                elif "range" not in d:
                    errors.append(f"{path}: livery without a range; it names what sets a version apart within its range")
            elif k in REFS:
                check_ref(k, v, "")
            elif k in LIST_REFS and isinstance(v, list):
                for x in v:
                    if k == "documents" and not (isinstance(x, str) and x.startswith("doc/")):
                        errors.append(f"{path}: documents holds {x!r}, which is not a document id")
                    elif x not in ids:
                        errors.append(f"{path}: {k} -> {x} does not exist")
            elif isinstance(v, list) and v and isinstance(v[0], dict):
                for i, row in enumerate(v):
                    for kk, vv in row.items():
                        check_ref(kk, vv, f"{k}[{i}].")
                        key = f"{k}.{kk}"
                        if key in ENUMS and vv not in ENUMS[key]:
                            errors.append(f"{path}: {key} = {vv!r} not in {sorted(ENUMS[key])}")
            key = f"{kind}.{k}"
            if key == "release.kind" and v not in ENUMS[key]:
                errors.append(f"{path}: release kind {v!r} is not kit, rtr, arr or roller (docs/schema.md \"release\")")
            elif key in ENUMS and v not in ENUMS[key]:
                errors.append(f"{path}: {key} = {v!r} not in {sorted(ENUMS[key])}")
        # a contains row names a part; one upgraded from listed to kit by a maker manual keeps the listing that held it (docs/schema.md "release", contains)
        for i, row in enumerate(d.get("contains", []) if kind == "release" else []):
            if isinstance(row, dict) and not isinstance(row.get("part"), str):
                errors.append(f"{path}: contains[{i}] names no part")
            if isinstance(row, dict) and "listed_in" in row:
                if row.get("role") != "kit":
                    errors.append(f"{path}: contains[{i}].listed_in only goes with role kit (the listing a manual upgraded)")
                if row["listed_in"] == row.get("source"):
                    errors.append(f"{path}: contains[{i}].listed_in is the row's own source; it names the earlier listing")
        # a fit narrowed to the releases the maker lists the part for (releases of that kit, at least one), or to a car
        for i, f in enumerate(d.get("fits", []) if kind == "part" else []):
            if not isinstance(f.get("kit", f.get("part")), str):
                errors.append(f"{path}: fits[{i}] names no kit or part")
            if "cross_scale" in f and (f["cross_scale"] is not True or not f.get("source")):
                errors.append(f"{path}: fits[{i}].cross_scale is only true, on a row whose source is the maker document that states the fit")
            if "car" in f:   # the car the maker lists the part for, when none of the kit's releases is that car
                if not (isinstance(f["car"], str) and f["car"].strip()):
                    errors.append(f"{path}: fits[{i}].car should be the car's name as the maker lists it")
                if "releases" in f:
                    errors.append(f"{path}: fits[{i}] has both car and releases (car is only for a car none of the releases is)")
            if "releases" not in f:
                continue
            rs = f["releases"]
            if not (isinstance(rs, list) and rs and len(set(rs)) == len(rs)):
                errors.append(f"{path}: fits[{i}].releases should be a non-empty list of distinct release ids")
                continue
            for r in rs:
                if r not in release_kit:
                    errors.append(f"{path}: fits[{i}].releases -> {r} does not exist")
                elif release_kit[r] != f.get("kit"):
                    errors.append(f"{path}: fits[{i}].releases -> {r} is a release of {release_kit[r]}, not of {f.get('kit')}")
        # a date we keep but doubt (docs/schema.md "Dates"): <field>_doubt says why, next to the date it doubts
        for k in [k for k in d if k.endswith("_doubt")]:
            base = k[:-len("_doubt")]
            if base not in DOUBTABLE.get(kind, ()):
                errors.append(f"{path}: {k}: only {', '.join(f'{f}_doubt' for f in DOUBTABLE.get(kind, ())) or 'no doubt field'} on a {kind}")
            elif base not in d:
                errors.append(f"{path}: {k} needs {base}")
            elif not (isinstance(d[k], str) and d[k].strip()):
                errors.append(f"{path}: {k} must say why the date is in doubt")
        if kind in ("part", "release") and d.get("brand") in gone_brands and d.get("status") != "discontinued":
            errors.append(f"{path}: {d['brand']} is gone, so status must be discontinued")
        if kind in ("part", "release") and "gtin" in d:
            why = gtin_problem(d["gtin"])
            if why:
                errors.append(f"{path}: gtin {d['gtin']!r} {why}: a gtin is 8, 12, 13 or 14 digits with a valid check digit, not a placeholder")
        if kind == "doc" and d.get("kind") == "video":
            # a maker's own YouTube video (docs/schema.md "Videos")
            vid = str(d.get("id", "")).rsplit("/", 1)[-1].removeprefix("youtube-")
            if not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid) or not str(d.get("id", "")).rsplit("/", 1)[-1].startswith("youtube-"):
                errors.append(f"{path}: a video's id should be doc/<brand>/youtube-<11-character video id>")
            elif d.get("url") != f"https://www.youtube.com/watch?v={vid}":
                errors.append(f"{path}: url should be https://www.youtube.com/watch?v={vid}")
            if not d.get("publisher") or not d.get("channel"):
                errors.append(f"{path}: a video needs its publisher (the maker) and channel")
            if not any(d.get(k) for k in ("releases", "kits", "parts")) and (not d.get("publisher") or d.get("brand") != d.get("publisher")):
                # a brand video (no release, kit or part) is the publisher's own: it shows on that brand's page
                errors.append(f"{path}: a video that shows no release, kit or part is a brand video: its brand is its publisher")
            if "date" in d and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(d["date"])):
                errors.append(f"{path}: date {d['date']!r} should be YYYY-MM-DD")
            if "duration_s" in d and not (isinstance(d["duration_s"], int) and d["duration_s"] > 0):
                errors.append(f"{path}: duration_s should be a whole number of seconds")
        if kind == "doc" and ("printed" in d or "printed_source" in d):
            pr, ps = d.get("printed"), d.get("printed_source")
            if d.get("kind") not in PRINTED_KINDS:
                errors.append(f"{path}: printed is only for a manual, supplement, part_list, exploded_view, setup_sheet or catalog document")
            if not (isinstance(pr, str) and re.fullmatch(r"(19[6-9]\d|20[0-3]\d)(-(0[1-9]|1[0-2]))?", pr) and int(pr[:4]) <= datetime.date.today().year):
                errors.append(f"{path}: printed {pr!r} should be YYYY or YYYY-MM (the date the document itself prints)")
            if ("printed_source" in d and "printed" not in d) or ("printed_source" in d and not (isinstance(ps, str) and ps.strip())):
                errors.append(f"{path}: printed_source (what the document's text says) goes with printed")
        if kind == "doc":
            for f in ("url", "page"):
                if f in d and not str(d[f]).startswith(("https://", "http://")):
                    errors.append(f"{path}: {f} must be a web link, got {d[f]!r}")
            if owner_copy_problem(d):
                errors.append(f"{path}: {owner_copy_problem(d)}")
            if "manual_no" in d and not (isinstance(d["manual_no"], str) and d["manual_no"].strip()):
                errors.append(f"{path}: manual_no must be a non-empty string, got {d['manual_no']!r}")
        for l in d.get("links", []) if kind in ("part", "release", "kit") else []:
            u = str(l.get("url", "")) if isinstance(l, dict) else ""
            if not (isinstance(l, dict) and l.get("site") and (u.startswith("https://") or
                    (u.startswith("http://") and urllib.parse.urlsplit(u).hostname in http_hosts))):
                errors.append(f"{path}: link {l!r} needs a site and an https url (http only for a maker site that has no https)")
            elif "kind" in l and l["kind"] not in LINK_KINDS:
                errors.append(f"{path}: link kind = {l['kind']!r} not in {sorted(LINK_KINDS)}")
            elif "kind" not in l and urllib.parse.urlsplit(u).hostname == "web.archive.org":
                errors.append(f"{path}: link {u!r} is a Wayback capture: kind = \"archive\" (the maker product link is the live page)")
            elif l.get("kind") == "archive" and not ARCHIVE_URL.fullmatch(u):
                errors.append(f"{path}: archive link {u!r} should be https://web.archive.org/web/<14-digit timestamp>/<original URL>")
            if isinstance(l, dict) and "gone" in l and not (isinstance(l["gone"], str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", l["gone"])):
                errors.append(f"{path}: link gone = {l['gone']!r} should be the day the page answered 404 or 410, \"YYYY-MM-DD\"")
        if kind == "part" and ("universal" in d or "universal_basis" in d):
            if d.get("universal") is not True:
                errors.append(f"{path}: universal is true or left out")
            elif "universal_basis" not in d:
                errors.append(f"{path}: universal needs a universal_basis (maker, category, size or engine)")
            elif d.get("applies_to") and d.get("universal_basis") not in ("engine", "size"):
                errors.append(f"{path}: a part that names the model it is for (applies_to) is not universal")
            elif d.get("applies_to") and d.get("universal_basis") == "size" and not class_only_applies_to(d["applies_to"]):
                errors.append(f"{path}: a part that names the model it is for (applies_to) is not universal")
        if kind == "part" and ("includes_qty" in d or "includes_qty_note" in d):
            rows = d.get("includes") or []
            if d.get("includes_qty") != "unstated":
                errors.append(f"{path}: includes_qty must be \"unstated\" (and includes_qty_note needs includes_qty)")
            elif not rows:
                errors.append(f"{path}: includes_qty needs includes")
            elif all(isinstance(r.get("qty"), int) for r in rows):
                errors.append(f"{path}: includes_qty = \"unstated\" but every includes row has a qty")
            if "includes_qty_note" in d and not (isinstance(d["includes_qty_note"], str) and d["includes_qty_note"].strip()):
                errors.append(f"{path}: includes_qty_note must be a non-empty string")
        if kind == "part" and "pack_qty_basis" in d and not (isinstance(d.get("pack_qty"), int) and d["pack_qty"] >= 1):
            errors.append(f"{path}: pack_qty_basis needs a pack_qty (a whole number, 1 or more)")
        if kind == "part" and d.get("category") == "paint" and "finish" in d and d["finish"] not in PAINT_FINISH:
            errors.append(f"{path}: paint finish = {d['finish']!r} not in {sorted(PAINT_FINISH)}")
        if kind in ("release", "part"):
            if "announced" in d and "announced_source" not in d:
                errors.append(f"{path}: announced needs announced_source (the https URL the date comes from)")
            if "announced_source" in d and ("announced" not in d or not maker_url(d["announced_source"])):
                errors.append(f"{path}: announced_source needs announced and an https URL, got {d['announced_source']!r}")
            if kind == "part" and "announced" in d and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(d["announced"])):
                errors.append(f"{path}: announced {d['announced']!r} on a part should be YYYY-MM-DD")
        # a part is equivalent only to a spec of its own kind; a part that comes with bearings, screws or a battery lists them in `includes`
        if kind == "part" and d.get("category"):
            for e in d.get("equivalent_to", []):
                sk = str(e.get("spec", "")).split("/")[1] if str(e.get("spec", "")).count("/") >= 2 else None
                if sk in SPEC_PART_CATS and d["category"] not in SPEC_PART_CATS[sk]:
                    errors.append(f"{path}: equivalent_to {e['spec']} is a {sk} spec, but the part is a {d['category']} (list it in includes if the part comes with one)")
        sw = d.get("swatch") if kind == "part" else None
        if sw is not None and not (isinstance(sw, str) and re.fullmatch(r"#[0-9a-f]{6}", sw)):
            errors.append(f"{path}: swatch {sw!r} should be a lowercase hex colour \"#rrggbb\"")
        rg = d.get("range") if kind == "part" else None
        if rg is not None and not (isinstance(rg, str) and re.fullmatch(r"[a-z0-9-]+/[a-z0-9.-]+", rg) and rg.split("/")[0] == d["brand"].split("/")[1]):
            errors.append(f"{path}: range {rg!r} should be <brand slug>/<slug> of the part's own brand")
        on = d.get("ocr_names") if kind == "part" else None
        if on is not None and not (isinstance(on, list) and all(isinstance(x, str) and x and x == x.strip() for x in on)):
            errors.append(f"{path}: ocr_names should be a list of strings (names read by OCR, hidden from the site, kept for the matchers)")
        if kind == "release":
            this_year = datetime.date.today().year
            if isinstance(d.get("year"), int) and d["year"] > this_year and d.get("status") == "released":
                errors.append(f"{path}: year {d['year']} is in the future, so status cannot be released (announced; a model year label goes in model_year)")
            rel = str(d.get("released", ""))
            if re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?)?", rel) and d.get("status") == "released":
                y, mo, *dd = (int(x) for x in rel.split("-"))
                if datetime.date(y, mo if rel[4:] else 1, dd[0] if dd else 1) > datetime.date.today():
                    errors.append(f"{path}: released {rel} is still to come, so status cannot be released (announced)")
            my = d.get("model_year")
            if my is not None and not (isinstance(my, int) and 1970 <= my <= this_year + 3):
                errors.append(f"{path}: model_year {my!r} should be a year")
            if "announced" in d:
                an = str(d["announced"])
                if not re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?)?", an):
                    errors.append(f"{path}: announced {an!r} should be YYYY, YYYY-MM or YYYY-MM-DD")
                elif "released" in d and an > str(d["released"]):
                    errors.append(f"{path}: announced {an} is after released {d['released']}")
            ans = d.get("announced_source")
            if ans is not None and ("announced" not in d or not maker_url(ans)):
                errors.append(f"{path}: announced_source is an https URL that comes with announced (the video or page that gives the day), got {ans!r}")
        if kind in ("release", "part"):
            this_year = datetime.date.today().year
            has_seen = "seen_by" in d or "seen_by_source" in d
            if has_seen:
                sb, ss = d.get("seen_by"), d.get("seen_by_source")
                if not (isinstance(sb, str) and re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?)?", sb) and int(sb[:4]) <= this_year and (len(sb) < 7 or 1 <= int(sb[5:7]) <= 12)):
                    errors.append(f"{path}: seen_by {sb!r} should be YYYY, YYYY-MM or YYYY-MM-DD (not after this year)")
                archive = isinstance(ss, str) and re.fullmatch(r"https://web\.archive\.org/web/\d{14}/https?://.+", ss)
                shop = isinstance(ss, str) and re.fullmatch(r"https://[^/\s]+/products/[^/\s]+", ss)
                manual = isinstance(ss, str) and any(ss in manual_links.get(x, ()) for x in d.get("documents", []))
                own_urls = {l.get("url") for l in d.get("links", []) if isinstance(l, dict) and "kind" not in l}
                own_urls |= set((d.get("sources") or {}).values())
                own_urls |= {doc_pages[x] for x in d.get("documents", []) if x in doc_pages}
                own_urls |= {product_urls[x] for x in d.get("documents", []) if x in product_urls}
                own_page = isinstance(ss, str) and ss in own_urls   # the maker's page we fetched first (the day it was on its site)
                video = isinstance(ss, str) and re.fullmatch(r"https://www\.youtube\.com/watch\?v=[\w-]+", ss)   # a back-catalogue video (the bound is its upload day)
                printed = isinstance(ss, str) and ss in printed_docs and isinstance(sb, str) and sb == printed_docs[ss]   # the document's printed date, as precise as printed
                # the maker's product sitemap that lists the record's page, its <lastmod> the day (on a host of the brand or of its links)
                maker_hosts = {urllib.parse.urlsplit(u).hostname for u in own_urls if isinstance(u, str) and u.startswith("https://")} | {brand_site.get(d.get("brand"))}
                sitemap = isinstance(ss, str) and re.fullmatch(r"https://[^\s/]+/\S+\.xml(\.gz)?", ss) and urllib.parse.urlsplit(ss).hostname in maker_hosts
                # an RC Scrapyard model page that states the introduction year: the year (YYYY) bound, the page a fan-site link of the release
                scrapyard = (isinstance(ss, str) and isinstance(sb, str) and re.fullmatch(r"\d{4}", sb) and re.fullmatch(r"https://www\.rcscrapyard\.net/[\w./-]+\.htm", ss)
                             and any(isinstance(l, dict) and l.get("url") == ss and l.get("kind") == "fan-site" for l in d.get("links", [])))
                # a dated post of the brand's own news (news_info.php?sn=N) that names the release by its number: the day the post was up
                news = (isinstance(ss, str) and kind == "release" and isinstance(sb, str) and re.fullmatch(r"\d{4}-\d{2}(-\d{2})?", sb)
                        and re.fullmatch(r"https://[^\s/]+/news_info\.php\?sn=\d+", ss)
                        and urllib.parse.urlsplit(ss).hostname in {brand_site.get(d.get("brand")), (brand_site.get(d.get("brand")) or "").removeprefix("www.")}
                        and "/news_info.php" == urllib.parse.urlsplit(ss).path)
                # a maker's Shopify file the release lists: seen_by is the UTC day of its smallest ?v= timestamp
                shopfile = (isinstance(ss, str) and re.fullmatch(r"https://cdn\.shopify\.com/s/files/\S+", ss) and ss in {doc_urls[x] for x in d.get("documents", []) if x in doc_urls}
                            and isinstance(sb, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", sb) and sb == shopify_file_day(ss))
                if not (archive or shop or manual or own_page or video or printed or sitemap or scrapyard or news or shopfile):
                    errors.append(f"{path}: seen_by_source {ss!r} should be https://web.archive.org/web/<14-digit timestamp>/<original URL>, the maker's shop product page https://<host>/products/<handle>, the url or page of the release's own manual, the maker's page the release declares (its link, source, product page or document page), the maker's YouTube video of its first 60 days, or the maker's product sitemap (https://<host>/....xml) that lists the page, or an RC Scrapyard model page (a fan-site link of the release) for a year, or the brand's own news post (news_info.php?sn=N) that names the release by its number, dated by the post's day, or the file URL of a document the release lists when it is a maker's Shopify file (https://cdn.shopify.com/s/files/...?v=) and seen_by is the UTC day of its ?v= timestamp")
                elif archive and not manual and isinstance(sb, str) and ss[len("https://web.archive.org/web/"):][:len(sb.replace("-", ""))] != sb.replace("-", ""):
                    errors.append(f"{path}: seen_by_source {ss} is not a capture of {sb}")
                if "released" in d or "year" in d or "announced" in d:
                    errors.append(f"{path}: seen_by is only for a release or part with no released, year or announced (a date a source states)")
        srcs = d.get("sources")
        if srcs is not None:
            if kind not in ("kit", "release", "part"):
                errors.append(f"{path}: sources is only for a kit, release or part")
            elif not (isinstance(srcs, dict) and srcs):
                errors.append(f"{path}: sources should be a non-empty table of field = https URL")
            else:
                for k, v in srcs.items():
                    if k in SOURCE_DATE_FIELDS:
                        errors.append(f"{path}: sources.{k} is not allowed: a date keeps its own {k}_source field")
                    elif k not in d:
                        errors.append(f"{path}: sources.{k} names a field the record does not have")
                    elif not (isinstance(v, str) and (v.startswith("https://") or
                              (v.startswith("http://") and urllib.parse.urlsplit(v).hostname in http_hosts))):
                        errors.append(f"{path}: sources.{k} should be an https URL (http only for a maker site that has no https), got {v!r}")
        errors.extend(dimension_problems(path, kind, d, ids, http_hosts))
        ve = d.get("depicts") if kind in ("release", "part") else None
        if ve is not None:
            if kind == "part" and d.get("category") != "body":
                errors.append(f"{path}: depicts only on a release or a body shell (category body)")
            elif not (isinstance(ve, dict) and set(ve) <= {"make", "model", "year", "licensed", "vehiclesdb", "wikidata", "wikipedia", "match", "basis", "via", "source"}
                      and ("make" not in ve or ve["make"] in VEHICLE_MAKES)
                      and isinstance(ve.get("model"), str) and ve["model"].strip() == ve["model"] and ve["model"]
                      and (("year" not in ve) or (isinstance(ve["year"], int) and not isinstance(ve["year"], bool) and 1885 <= ve["year"] <= datetime.date.today().year + 1))
                      and ve.get("licensed", True) is True):
                errors.append(f"{path}: depicts should be {{ make = <one of VEHICLE_MAKES> (optional when model is set), model = \"...\", year = 1885.. (optional), licensed = true (optional) }}, got {ve!r}")
            elif (mw := [w for w in re.split(r"[\s/-]+", ve["model"].lower()) if w]) and all(w in DEPICTS_COLOUR_WORDS for w in mw):
                errors.append(f"{path}: depicts.model {ve['model']!r} is only a colour or finish word: the model names the car, the colour goes in color")
        rq = d.get("requires") if kind == "release" else None
        if rq is not None and not (isinstance(rq, list) and rq and all(isinstance(x, str) and x.startswith(("kit/", "release/")) for x in rq)):
            errors.append(f"{path}: requires should be a list of kit or release ids (the car the release needs, one of them)")
        nd = d.get("needs")
        if nd is not None and kind != "release":
            errors.append(f"{path}: needs only on a release")
        elif nd is not None:
            if not (isinstance(nd, list) and nd):
                errors.append(f"{path}: needs should be a non-empty list of {{ part = \"part/...\" or item = \"...\", source = \"doc/...\", qty = 1.. (optional), note = \"...\" (optional) }}")
            for i, n in enumerate(nd if isinstance(nd, list) else []):
                if not isinstance(n, dict) or not (set(n) <= {"part", "item", "source", "qty", "note"}) or ("part" in n) == ("item" in n) or "source" not in n:
                    errors.append(f"{path}: needs[{i}] should have exactly one of part or item, and a source")
                    continue
                if "qty" in n and not (isinstance(n["qty"], int) and not isinstance(n["qty"], bool) and n["qty"] >= 1):
                    errors.append(f"{path}: needs[{i}].qty {n['qty']!r} should be an int of 1 or more")
                if "note" in n and not (isinstance(n["note"], str) and n["note"].strip()):
                    errors.append(f"{path}: needs[{i}].note should be a short string")
        se_ = d.get("series") if kind == "release" else None   # the car line a release belongs to (docs/schema.md "release")
        if se_ is not None and not (isinstance(se_, str) and se_.strip() and se_.strip() == se_):
            errors.append(f"{path}: series {se_!r} should be a non-empty string naming the car line")
        su = d.get("surface") if kind in ("release", "kit") else None
        if su is not None and not (isinstance(su, list) and su and all(x in SURFACES for x in su)):
            errors.append(f"{path}: surface {su!r} should be a list of {sorted(SURFACES)}")
        mh = d.get("mount_holes") if kind == "part" else None
        if mh is not None and (d.get("category") != "motor" or not isinstance(mh, list) or not mh or not all(
                isinstance(h, dict) and set(h) <= {"thread", "count", "circle_mm"} and {"thread", "circle_mm"} <= set(h)
                and isinstance(h["thread"], str) and re.fullmatch(r"M\d+(\.\d+)?", h["thread"])
                and h.get("count", 2) in (2, 3, 4, 6, 8, 12) and not isinstance(h.get("count"), bool) and isinstance(h["circle_mm"], (int, float)) and not isinstance(h["circle_mm"], bool)
                and 5 <= h["circle_mm"] <= 80 for h in mh)):
            errors.append(f"{path}: mount_holes should be a list of {{ thread = \"M3\", count = 2|3|4|6|8|12 (optional), circle_mm = 5..80 }} on a motor")
        mc = d.get("motor_can_mm") if kind == "part" else None
        if mc is not None and (isinstance(mc, bool) or not isinstance(mc, (int, float)) or not 15 <= mc <= 80
                               or d.get("category") not in ("motor", "cooling", "electronics", "chassis")):
            errors.append(f"{path}: motor_can_mm should be the can diameter 15..80 (mm) on a motor heat sink or fan mount (category cooling, motor, electronics or chassis)")
        lc = d.get("lipo_cells") if kind == "part" else None
        if lc is not None and not (isinstance(lc, list) and len(lc) == 2 and all(isinstance(x, int) for x in lc) and 0 < lc[0] <= lc[1]):
            errors.append(f"{path}: lipo_cells {lc!r} should be [min, max] cell counts")
        bc = d.get("balance_connector") if kind == "part" else None
        if bc is not None:
            nc = d.get("cells")
            if d.get("category") != "battery" or not isinstance(bc, str) or not bc.strip():
                errors.append(f"{path}: balance_connector only on batteries, as a plug name (JST-XH)")
            elif bc == "JST-XH" and not (isinstance(nc, int) and not isinstance(nc, bool) and 1 <= nc <= 8
                                         and os.path.exists(os.path.join(ROOT, "specs", "connector", f"jst-xh-{nc + 1}.toml"))):
                errors.append(f"{path}: balance_connector JST-XH needs cells 1..8 (the spec jst-xh-<cells+1> must exist)")
        bb = d.get("balance_connector_basis") if kind == "part" else None
        if bb is not None or (bc is not None and kind == "part"):
            if bc is None or bb not in ("maker", "convention"):
                errors.append(f"{path}: balance_connector_basis is \"maker\" (the maker's text names the plug) or \"convention\" (LiPo, LiHV or LiFe 2S to 8S, no statement), and only with balance_connector")
        se = d.get("sensored") if kind == "part" else None
        if se is not None and (not isinstance(se, bool) or d.get("category") not in ("motor", "esc", "electronics")):
            errors.append(f"{path}: sensored should be true or false, on a motor or an ESC (category esc; motor and electronics systems too)")
        if kind == "part" and d.get("category") == "motor" and d.get("motor_type") == "both":
            errors.append(f"{path}: motor_type both is for ESCs only (a motor is brushed or brushless)")
        if kind == "part" and any(k in d for k in ESC_PROP_FIELDS if k not in ("motor_type", "nimh_cells")) and d.get("category") not in ("esc", "motor"):
            errors.append(f"{path}: {', '.join(k for k in ESC_PROP_FIELDS if k in d and k not in ('motor_type', 'nimh_cells'))} only on ESCs (category esc) or 2-in-1 motors (category motor, ESC built in)")
        if kind == "part" and "motor_type" in d and d.get("category") not in ("esc", "motor"):
            errors.append(f"{path}: motor_type only on ESCs and motors (category esc or motor)")
        if kind == "part" and "waterproof" in d:
            if d.get("category") not in WATERPROOF_CATEGORIES:
                errors.append(f"{path}: waterproof only on {', '.join(WATERPROOF_CATEGORIES)} parts (docs/schema.md \"ESCs\")")
            elif not isinstance(d["waterproof"], bool):
                errors.append(f"{path}: waterproof should be true or false")
        if kind == "part" and "scales" in d:
            sc = d["scales"]
            if d.get("category") not in SCALES_CATEGORIES:
                errors.append(f"{path}: scales only on {', '.join(SCALES_CATEGORIES)} parts (docs/schema.md \"scales\")")
            elif not (isinstance(sc, list) and sc and len(set(sc)) == len(sc) and all(isinstance(x, str) and SCALE_RE.fullmatch(x) for x in sc)):
                errors.append(f"{path}: scales {sc!r} should be a list of scales like [\"1/10\", \"1/12\"]")
        if kind == "part" and "nimh_cells" in d and d.get("category") not in ("esc", "motor", "charger"):
            errors.append(f"{path}: nimh_cells only on ESCs, 2-in-1 motors (ESC built in) and chargers")
        if kind == "part" and d.get("category") == "esc":
            def _isnum(x, lo, hi):
                return isinstance(x, (int, float)) and not isinstance(x, bool) and lo <= x <= hi
            bv = d.get("bec_v")
            if bv is not None and not (_isnum(bv, 1, 24) or (isinstance(bv, list) and len(bv) >= 2 and len(set(bv)) == len(bv) and all(_isnum(x, 1, 24) for x in bv))):
                errors.append(f"{path}: bec_v {bv!r} should be a voltage (1..24) or a list of two or more when switchable")
            ba = d.get("bec_a")
            if ba is not None and not _isnum(ba, 0.1, 50):
                errors.append(f"{path}: bec_a {ba!r} should be the BEC current in A (0.1..50)")
            mlt = d.get("motor_limit_t")
            if mlt is not None and not _isnum(mlt, 1, 80):
                errors.append(f"{path}: motor_limit_t {mlt!r} should be the lowest motor turns allowed (1..80)")
            mlk = d.get("motor_limit_kv")
            if mlk is not None and not (isinstance(mlk, int) and not isinstance(mlk, bool) and 500 <= mlk <= 20000):
                errors.append(f"{path}: motor_limit_kv {mlk!r} should be a kV figure (int, 500..20000)")
            nc = d.get("nimh_cells")
            if nc is not None and not (isinstance(nc, list) and len(nc) == 2 and all(isinstance(x, int) and not isinstance(x, bool) for x in nc) and 0 < nc[0] <= nc[1]):
                errors.append(f"{path}: nimh_cells {nc!r} should be [min, max] cell counts")
            pg = d.get("programming")
            if pg is not None and not (isinstance(pg, list) and pg and len(set(pg)) == len(pg) and all(x in ESC_PROGRAMMING for x in pg)):
                errors.append(f"{path}: programming {pg!r} should be a list of {sorted(ESC_PROGRAMMING)}")
            rm = d.get("resistance_mohm")
            if rm is not None and not _isnum(rm, 0.01, 100):
                errors.append(f"{path}: resistance_mohm {rm!r} should be the internal resistance in milliohms (0.01..100)")
        if kind == "part":
            present = [k for k in CHARGER_FIELDS if k in d]
            if present and d.get("category") != "charger":
                errors.append(f"{path}: {', '.join(present)} only on chargers (category charger)")
            if d.get("category") == "charger":
                errors.extend(check_charger(path, d))
        if kind == "part" and any(k in d for k in SERVO_FIELDS) and d.get("category") != "servo":
            errors.append(f"{path}: {', '.join(k for k in SERVO_FIELDS if k in d)} only on servos (category servo)")
        if kind == "part":
            errors.extend(check_performance(path, d))
        if kind == "part" and d.get("category") == "servo":
            bn, bk, db, fq = (d.get(k) for k in SERVO_FIELDS)
            if bn is not None and not (isinstance(bn, int) and not isinstance(bn, bool) and 1 <= bn <= 10):
                errors.append(f"{path}: bearings {bn!r} should be a count of 1 to 10")
            if bk is not None and bk not in SERVO_BEARING_KIND:
                errors.append(f"{path}: bearing_kind {bk!r} should be one of {sorted(SERVO_BEARING_KIND)}")
            if db is not None and not (isinstance(db, int) and not isinstance(db, bool) and 1 <= db <= 100):
                errors.append(f"{path}: dead_band_us {db!r} should be whole microseconds, 1 to 100")
            if fq is not None:
                one = isinstance(fq, int) and not isinstance(fq, bool) and 30 <= fq <= 5000
                rng = isinstance(fq, list) and len(fq) == 2 and all(isinstance(x, int) and not isinstance(x, bool) for x in fq) \
                    and 30 <= fq[0] < fq[1] <= 5000
                if not (one or rng):
                    errors.append(f"{path}: frequency_hz {fq!r} should be an int (hz) or [low, high] in hz, 30 to 5000")
        if kind == "spec" and d.get("category") == "wire":
            awg = d.get("awg")
            if not (isinstance(awg, int) and not isinstance(awg, bool) and 8 <= awg <= 30):
                errors.append(f"{path}: wire spec needs awg, the gauge from 8 to 30")
            elif d["id"] != f"spec/wire/{awg}awg":
                errors.append(f"{path}: wire spec id should be spec/wire/{awg}awg")
            for k in ("conductor_mm", "conductor_in", "cross_section_mm2"):
                if not (isinstance(d.get(k), (int, float)) and not isinstance(d.get(k), bool) and d[k] > 0):
                    errors.append(f"{path}: wire spec needs {k} > 0")
        if kind == "part" and ("thickness_mm" in d or "thickness_basis" in d):
            tm = d.get("thickness_mm")
            if d.get("category") not in ("body", "wing", "body-accessory"):
                errors.append(f"{path}: thickness_mm only on a body, wing or body-accessory part (the shell's thickness)")
            elif not (isinstance(tm, (int, float)) and not isinstance(tm, bool) and 0.1 <= tm <= 5):
                errors.append(f"{path}: thickness_mm {tm!r} should be the shell thickness in mm, 0.1 to 5")
            if "thickness_basis" in d and "thickness_mm" not in d:
                errors.append(f"{path}: thickness_basis needs thickness_mm")
        if kind == "part" and "width_basis" in d and not (d.get("category") == "body" and isinstance(d.get("width_mm"), (int, float))):
            errors.append(f"{path}: width_basis needs width_mm on a body")
        WIRE_ONLY = ("wire_awg", "insulation", "strands", "shrink_ratio", "flat_width_mm")
        if kind == "part" and any(k in d for k in WIRE_ONLY) and d.get("category") != "wire":
            errors.append(f"{path}: {', '.join(k for k in WIRE_ONLY if k in d)} only on wires (category wire)")
        if kind == "part" and d.get("category") == "wire":
            wa = d.get("wire_awg")
            if wa is not None:
                ok_one = isinstance(wa, int) and not isinstance(wa, bool) and 4 <= wa <= 32
                ok_two = isinstance(wa, list) and len(wa) == 2 and all(isinstance(x, int) and not isinstance(x, bool) and 4 <= x <= 32 for x in wa) and wa[0] != wa[1]
                if not (ok_one or ok_two):
                    errors.append(f"{path}: wire_awg {wa!r} should be a gauge from 4 to 32, or two gauges as a list")
            st = d.get("strands")
            if st is not None and not (isinstance(st, int) and not isinstance(st, bool) and 2 <= st <= 100000):
                errors.append(f"{path}: strands {st!r} should be a count of 2 or more")
            sr = d.get("shrink_ratio")
            if sr is not None and not (isinstance(sr, (int, float)) and not isinstance(sr, bool) and 1 <= sr <= 10):
                errors.append(f"{path}: shrink_ratio {sr!r} should be the ratio as a number (2:1 is 2), 1 to 10")
            fw = d.get("flat_width_mm")
            if fw is not None and not (isinstance(fw, (int, float)) and not isinstance(fw, bool) and fw > 0):
                errors.append(f"{path}: flat_width_mm {fw!r} should be a width in mm")
            dm = d.get("diameter_mm")
            if dm is not None:
                vals = dm if isinstance(dm, list) else [dm]
                if not (vals and all(isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0 for x in vals)):
                    errors.append(f"{path}: diameter_mm {dm!r} should be a size in mm, or a list of sizes")
        if kind == "part" and "radio_unit" in d and d.get("category") not in ("radio", "esc"):
            errors.append(f"{path}: radio_unit only on radios and receivers (category radio, or esc for an ESC with a receiver)")
        # weight_g and teeth on any part (docs/schema.md "part"): grams as a number, a tooth count as an integer
        if kind == "part" and "weight_g" in d:
            w = d["weight_g"]
            if isinstance(w, bool) or not isinstance(w, (int, float)) or not 0 < w <= 50000:
                errors.append(f"{path}: weight_g {w!r} should be grams above 0 and up to 50000")
        if kind == "part" and "teeth" in d:
            t = d["teeth"]
            if isinstance(t, bool) or not isinstance(t, int) or not 5 <= t <= 300:
                errors.append(f"{path}: teeth {t!r} should be a whole tooth count from 5 to 300")
        if kind == "part" and ("hardness" in d or "hardness_source" in d):
            h, hs = d.get("hardness"), d.get("hardness_source")
            if d.get("category") != "tire":
                errors.append(f"{path}: hardness only on tyres (category tire)")
            elif isinstance(h, bool) or not isinstance(h, int) or not 5 <= h <= 100:
                errors.append(f"{path}: hardness {h!r} should be a whole Shore A figure from 5 to 100")
            if not isinstance(hs, str) or not hs.startswith("https://"):
                errors.append(f"{path}: hardness needs hardness_source, the https URL of the maker or dealer page that states it")
        eng = ENGINE_FIELDS & d.keys() if kind == "part" else set()
        if eng - {"bore_mm"} and d.get("category") != "engine-fuel":
            errors.append(f"{path}: {', '.join(sorted(eng - {'bore_mm'}))} only on engine parts (category engine-fuel)")
        if d.get("category") != "engine-fuel":
            eng = set()
        for k in eng & set(ENGINE_NUM):
            lo, hi = ENGINE_NUM[k]
            if isinstance(d[k], bool) or not isinstance(d[k], (int, float)) or not lo <= d[k] <= hi or (k == "output_rpm" and not isinstance(d[k], int)):
                errors.append(f"{path}: {k} {d[k]!r} should be a number from {lo} to {hi}")
        if "engine_class" in eng and not (isinstance(d["engine_class"], str) and re.fullmatch(r"\.\d\d", d["engine_class"])):
            errors.append(f"{path}: engine_class {d['engine_class']!r} should be a class like \".21\"")
        rr = d.get("rpm_range") if "rpm_range" in eng else None
        if rr is not None and not (isinstance(rr, list) and len(rr) == 2 and all(isinstance(x, int) and 500 <= x <= 60000 for x in rr) and rr[0] < rr[1]):
            errors.append(f"{path}: rpm_range {rr!r} should be [min, max] rpm")
        if kind == "spec" and "type" in d:
            allowed = SPEC_TYPES.get(d.get("category"), set())
            if d["type"] not in allowed:
                errors.append(f"{path}: spec.type = {d['type']!r} not in {sorted(allowed)} for a {d.get('category')} spec")
        if kind == "spec" and "length_in" in d:
            errors.extend(inch_screw_problems(path, d))
        elif kind == "spec" and d.get("category") in ("screw", "pin"):
            lm = d.get("length_mm")
            if not isinstance(lm, (int, float)) or isinstance(lm, bool) or lm <= 0:
                errors.append(f"{path}: {d['category']} spec needs length_mm above 0 (a pitch or an OCR zero is not a length)")
        if kind == "spec" and d.get("category") == "nut":
            if not re.fullmatch(r"M\d{1,2}(\.\d)?(x\d(\.\d{1,2})?)?", str(d.get("thread", ""))):
                errors.append(f"{path}: nut spec needs a thread like \"M3\" or \"M5x0.5\"")
            if "type" not in d:
                errors.append(f"{path}: nut spec needs a type")
            if "profile" in d and d.get("type") not in NUT_PROFILED:
                errors.append(f"{path}: profile only on {sorted(NUT_PROFILED)} nuts")
            for k in ("across_flats_mm", "height_mm"):
                if k in d and not (isinstance(d[k], (int, float)) and 0.5 <= d[k] <= 40):
                    errors.append(f"{path}: {k} {d[k]!r} should be millimetres")
        if kind == "spec" and d.get("category") == "washer":
            b, o, t = (d.get(k) for k in ("bore_mm", "outer_mm", "thickness_mm"))
            if not all(isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0 for x in (b, o, t)) or not b < o:
                errors.append(f"{path}: washer spec needs bore_mm, outer_mm and thickness_mm in millimetres, the bore under the outer")
            else:
                sid = f"spec/washer/{d['shape'] + '-' if d.get('shape') not in (None, 'flat') else ''}{b}x{o}x{t}"
                if d["id"] != sid:
                    errors.append(f"{path}: washer spec id should be {sid} (shape prefix, then bore x outer x thickness)")
        if kind == "spec" and d.get("category") == "pin" and d.get("type") == "screw":
            dm, lm = d.get("diameter_mm"), d.get("length_mm")
            if not all(isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0 for x in (dm, lm)):
                errors.append(f"{path}: screw pin spec needs diameter_mm and length_mm in millimetres")
            elif d["id"] != f"spec/pin/{dm:g}x{lm:g}-screw":
                errors.append(f"{path}: screw pin spec id should be spec/pin/{dm:g}x{lm:g}-screw")
            if "thread" in d and d["thread"] != f"M{dm:g}":
                errors.append(f"{path}: screw pin thread {d['thread']!r} should be M{dm:g} (the diameter) unless the name states another, which is not yet in the data")
        elif kind == "spec" and d.get("category") == "pin" and "thread" in d:
            errors.append(f"{path}: thread only on screw pin specs (type screw)")
        if kind == "spec" and d.get("category") == "spring-pin":
            errors.extend(spring_pin_problems(path, d))
        if kind == "spec" and d.get("category") == "bearing":
            fields = [k for k in ("flange_mm", "flange_width_mm", "flange_source") if k in d]
            if fields and d.get("type") != "flanged":
                errors.append(f"{path}: {', '.join(fields)} only on flanged bearings")
            if d.get("type") == "flanged" and fields:
                fm, fw = d.get("flange_mm"), d.get("flange_width_mm")
                if not all(isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0 for x in (fm, fw)):
                    errors.append(f"{path}: flange_mm and flange_width_mm need numbers in millimetres")
                elif not fm > d.get("outer_mm", 0):
                    errors.append(f"{path}: flange_mm {fm} should be larger than outer_mm")
                if not str(d.get("flange_source", "")).startswith("https://"):
                    errors.append(f"{path}: flange_source should be the catalogue page URL")
        if kind == "spec" and d.get("category") in SIZE_SPEC_CATS:
            errors.extend(size_spec_problems(path, d))
        if kind == "spec" and d.get("category") == "ring-pinion":
            t, tt = d.get("type"), d.get("teeth")
            if not isinstance(tt, int) or isinstance(tt, bool) or not 5 <= tt <= 100:
                errors.append(f"{path}: ring-pinion spec needs teeth, a whole tooth count from 5 to 100")
            elif "pitch_dp" in d and "module" in d:
                errors.append(f"{path}: ring-pinion spec has pitch_dp or module, not both")
            else:
                pitch = f"-{d['pitch_dp']}dp" if "pitch_dp" in d else f"-mod{d['module']:g}" if "module" in d else ""
                if d["id"] != f"spec/ring-pinion/{t}-{tt}t{pitch}":
                    errors.append(f"{path}: ring-pinion spec id should be spec/ring-pinion/{t}-{tt}t{pitch} (type, teeth, then the pitch when stated)")
            if "pitch_dp" in d and d["pitch_dp"] not in (32, 48, 64):
                errors.append(f"{path}: ring-pinion pitch_dp {d['pitch_dp']!r} should be 32, 48 or 64")
        if kind == "spec" and d.get("category") == "eclip":
            s = d.get("shaft_mm")
            if not isinstance(s, (int, float)) or isinstance(s, bool) or not 1 <= s <= 12:
                errors.append(f"{path}: e-clip spec needs shaft_mm, the shaft it fits (1 to 12 mm)")
            else:
                suffix = "-bowed" if d.get("variant") == "bowed" else f"-{d['thickness_mm']}" if "thickness_mm" in d else ""
                sid = f"spec/eclip/{s}mm{suffix}"
                if d["id"] != sid:
                    errors.append(f"{path}: e-clip spec id should be {sid} (shaft, then thickness or bowed)")
        if kind == "spec":
            for code in d.get("standards", []):
                if code not in codes:
                    errors.append(f"{path}: standard {code!r} has no data/standards entry (code = {code!r})")
        if kind == "release" and "released" in d:
            rd = str(d["released"])
            if not re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?)?", rd):
                errors.append(f"{path}: released {rd!r} is not YYYY, YYYY-MM or YYYY-MM-DD")
            elif "year" in d and int(rd[:4]) != d["year"]:
                errors.append(f"{path}: released {rd} does not match year {d['year']}")
        if kind == "category":
            if "any_car" in d and d["any_car"] is not True:
                errors.append(f"{path}: any_car is true or left out")
            for kf in d.get("key_fields", []):
                if not kf.get("field") or not kf.get("label") or kf.get("from") not in ("part", "spec"):
                    errors.append(f"{path}: key_fields entry {kf!r} needs field, label and from = part|spec")
                elif not all(isinstance(kf.get(k, False), bool) for k in ("compare_only", "multi", "plug", "pick")):
                    errors.append(f"{path}: key_fields compare_only, multi, plug and pick must be true or false")
                elif kf.get("filter", "range") != "range":
                    errors.append(f"{path}: key_fields filter is \"range\" (a from-to box on the column's largest number)")
                elif kf["from"] == "spec" and not d.get("spec_type"):
                    errors.append(f"{path}: key field {kf['field']} comes from the spec, but the category names no spec")
        # when a brand launched and ended (docs/schema.md "brand"): ISO dates at the precision the source gives, each with its source
        if kind == "brand":
            for f in ("launched", "ended"):
                if f not in d:
                    if f"{f}_source" in d:
                        errors.append(f"{path}: {f}_source needs {f}")
                    continue
                if not (isinstance(d[f], str) and re.fullmatch(r"\d{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?)?", d[f])):
                    errors.append(f"{path}: {f} {d[f]!r} must be an ISO date string: \"2016\", \"2016-03\" or \"2016-03-01\"")
                src = str(d.get(f"{f}_source", ""))
                if not (src.startswith(("https://", "http://")) or src in ids):
                    errors.append(f"{path}: {f} needs {f}_source: the URL of the page, or the doc/ id of the document, that states it")
            if d.get("status") == "gone" and "ended" not in d:
                errors.append(f"{path}: a gone brand needs ended (when it stopped), with ended_source")
            if "ended" in d and d.get("status") != "gone":
                errors.append(f"{path}: ended is set, so status must be gone")
            if "launched" in d and "ended" in d and d["ended"][:len(d["launched"])] < d["launched"][:len(d["ended"])]:
                errors.append(f"{path}: ended {d['ended']} is before launched {d['launched']}")
        # a brand's official YouTube channels (docs/schema.md "brand"): a list of channel URLs
        if kind == "brand" and "youtube" in d:
            if not (isinstance(d["youtube"], list) and d["youtube"]
                    and all(isinstance(u, str) and YOUTUBE_CHANNEL.fullmatch(u) for u in d["youtube"])):
                errors.append(f"{path}: youtube should be a list of https://www.youtube.com/@<handle> URLs")
        # other names a brand is stated under (docs/schema.md "brand"): a list of non-empty names, none of them its own
        if kind == "brand" and "aliases" in d:
            al = d["aliases"]
            if not (isinstance(al, list) and al and all(isinstance(a, str) and a.strip() for a in al)):
                errors.append(f"{path}: aliases should be a list of names")
            elif any(re.sub(r"[^a-z0-9]", "", a.lower()) == re.sub(r"[^a-z0-9]", "", str(d.get("name", "")).lower()) for a in al):
                errors.append(f"{path}: an alias repeats the brand's own name")
        # the company that owns a brand (docs/schema.md "company"): stated on a page of the brand or the company
        if kind == "brand" and ("owner_source" in d or "owner_since" in d) and "owner" not in d:
            errors.append(f"{path}: owner_source and owner_since need an owner")
        if kind == "brand" and "owner" in d:
            src = str(d.get("owner_source", ""))
            if src.startswith("doc/"):
                if src not in ids:
                    errors.append(f"{path}: owner_source -> {src} does not exist")
            elif not src.startswith(("https://", "http://")):
                errors.append(f"{path}: owner needs owner_source: the URL of the page, or the doc/ id of the document, that states it")
        if kind == "brand" and "owner_since" in d and not (isinstance(d["owner_since"], int) and 1900 <= d["owner_since"] <= datetime.date.today().year):
            errors.append(f"{path}: owner_since should be a year")
        if kind == "company":
            if d.get("parent") == d.get("id"):
                errors.append(f"{path}: a company cannot be its own parent")
            if "website" in d and not str(d["website"]).startswith(("https://", "http://")):
                errors.append(f"{path}: website should be a URL")
        if kind == "brand" and not isinstance(d.get("item_numbers", True), bool):
            errors.append(f"{path}: item_numbers must be true or false")
        if kind == "brand" and "colour_suffix" in d:
            try:
                re.compile(str(d["colour_suffix"]))
                if not isinstance(d["colour_suffix"], str) or not d["colour_suffix"]:
                    raise re.error("empty")
            except re.error as e:
                errors.append(f"{path}: colour_suffix should be a regular expression for the colour code at the end of an item number ({e})")
        if kind == "brand" and "pack_counts" in d and d["pack_counts"] is not False:
            errors.append(f"{path}: pack_counts, when set, is false (the maker states no exact piece count)")
        if kind == "part" and "number" not in d:
            if not no_numbers.get(d.get("brand")):
                errors.append(f"{path}: missing required field number (only parts of a brand with item_numbers = false go without)")
        elif kind == "part" and not re.match(r"^[A-Za-z0-9][A-Za-z0-9.+\-]*$", str(d.get("number", ""))):
            errors.append(f"{path}: odd part number {d.get('number')!r}")
    # numbers: the part's other numbers (the maker's number of a part sold under a store number); one record per part
    claimed = {}
    for path, kind, d in docs:
        if kind == "part" and d.get("number"):
            claimed[(d.get("brand"), str(d["number"]).upper())] = d.get("id")
    for path, kind, d in docs:   # listed_as: the forms a maker or shop prints (docs/schema.md "listed_as"), loosely checked
        if kind == "part" and "listed_as" in d:
            la = d["listed_as"]
            if not isinstance(la, list) or not la or not all(isinstance(x, str) and x.strip() and x.isprintable() for x in la):
                errors.append(f"{path}: listed_as should be a non-empty list of printable text strings")
    for path, kind, d in docs:   # options: a shop dropdown whose choices have no part number of their own (docs/schema.md "options")
        if kind == "part" and "options" in d:
            errors.extend(f"{path}: {p}" for p in options_problems(d["options"]))
    for path, kind, d in docs:
        if kind != "part" or "numbers" not in d:
            continue
        nums = d["numbers"]
        if not isinstance(nums, list) or not nums or not all(isinstance(n, str) and re.match(r"^[A-Za-z0-9][A-Za-z0-9.+\-]*$", n) for n in nums):
            errors.append(f"{path}: numbers should be a non-empty list of part numbers")
            continue
        if len(set(nums)) != len(nums) or d.get("number") in nums:
            errors.append(f"{path}: numbers repeats a number or the part's own number")
        for n in nums:
            other = claimed.setdefault((d.get("brand"), n.upper()), d.get("id"))
            if other != d.get("id"):
                errors.append(f"{path}: number {n} is also {other}: one record per part")
    # numbers of a release: the other numbers the same car is sold under (docs/schema.md "numbers of a release")
    sold = {}
    for path, kind, d in docs:
        if kind == "release" and d.get("number"):
            sold.setdefault((d.get("brand"), str(d["number"]).upper()), d.get("id"))
    for path, kind, d in docs:
        if kind != "release" or "numbers" not in d:
            continue
        nums = d["numbers"]
        if not isinstance(nums, list) or not nums or not all(isinstance(n, str) and re.match(r"^[A-Za-z0-9][A-Za-z0-9.+\-]*$", n) for n in nums):
            errors.append(f"{path}: numbers should be a non-empty list of item numbers")
            continue
        if not d.get("number"):
            errors.append(f"{path}: numbers needs number, the one the release is known by")
        if len({n.upper() for n in nums}) != len(nums) or str(d.get("number", "")).upper() in {n.upper() for n in nums}:
            errors.append(f"{path}: numbers repeats a number or the release's own number")
        for n in nums:
            other = sold.setdefault((d.get("brand"), n.upper()), d.get("id"))
            if other != d.get("id"):
                errors.append(f"{path}: number {n} is also {other}: a number names one release")
    counts = {}
    for _, kind, _ in docs:
        counts[kind] = counts.get(kind, 0) + 1
    supersedes = {d["id"]: d["supersedes"] for _, kind, d in docs if kind == "release" and isinstance(d.get("supersedes"), str)}
    for start in supersedes:   # a chain of releases that replace each other must end, never loop
        seen, cur = [], start
        while cur in supersedes:
            if cur in seen:
                errors.append(f"supersedes cycle: {' -> '.join(seen[seen.index(cur):] + [cur])}")
                break
            seen.append(cur)
            cur = supersedes[cur]
    body_parts = art_parts(docs)
    counts["art"] = check_art(ids, errors, body_parts)
    check_release_related(docs, errors)
    check_release_ranges(docs, errors)
    check_release_power(docs, ids, errors)
    check_kit_supersedes(docs, errors)
    retired_path = os.path.join(ROOT, "retired.toml")
    retired_ids = set()
    if os.path.exists(retired_path):
        with open(retired_path, "rb") as f:
            retired_ids = {r.get("id") for r in tomllib.load(f).get("retired", [])}
    check_part_renumbers(docs, errors, retired_ids, legacy_ids(os.path.join(ROOT, "legacy-part-supersedes.toml")), http_hosts)
    check_makes(docs, errors)
    check_vehiclesdb(docs, errors)
    check_wikidata(docs, errors)
    check_depicts_basis(docs, errors)
    check_website_archive(docs, errors)
    check_website_http_only(docs, errors)
    check_continued_as(docs, errors)
    check_dealer_links(docs, errors)
    check_connectors(docs, ids, errors)
    check_protocols(docs, ids, errors)
    check_plugs(docs, ids, errors)
    check_receiver_plugs(docs, ids, errors)
    check_names_no_brand(docs, errors)
    check_qualifier_names(docs, errors)
    check_former_names(docs, errors)
    check_part_category(docs, errors)
    check_release_twins(docs, ids, errors)
    check_required_facts(errors)
    check_case_clashes(errors)
    print("entities:", ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    if errors:
        print(f"{len(errors)} error(s):")
        for e in errors[:200]:
            print(" ", e)
        sys.exit(1)
    print("ok")

if __name__ == "__main__":
    main()
