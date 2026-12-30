# Data schema (v0, draft)

One TOML file per entity under `data/`. IDs are `<kind>/<brand>/<key>` and are
the identity; the file path is derived from the id by `tools/layout.py`, the
only place that knows the layout. The validator in `tools/validate.py`
enforces placement, required fields, references and enums. Consumers never
read the tree directly; they read the export (`tools/export.py`).

| Kind | Path | Required |
|---|---|---|
| brand | `data/brands/<brand>.toml` | id, name, status |
| kit | `data/kits/<brand>/<slug>.toml` | id, brand, name, category |
| release | `data/releases/<brand>/<number-or-slug>.toml` | id, kit, brand, name, status (`kind` and `year` optional: left out when no source states them) |
| part | `data/parts/<brand>/<prefix>/<number>.toml` | id, brand, number (unless the brand has `item_numbers = false`), name |
| doc | `data/documents/<brand>/<slug>.toml` | id, kind, title |
| spec | `data/specs/<category>/<slug>.toml` | id, category |
| category | `data/categories/<slug>.toml` | id, name |
| shop | `data/shops/<country>/<slug>.toml` | id, name, status (not used yet) |
| company | `data/companies/<slug>.toml` | id, name |
| make | `data/makes/<slug>.toml` | id, name, country, notes |

`<prefix>` is the first two characters of the part number, upper-cased
(`part/gens-ace/Gens-EC5-P` -> `data/parts/gens-ace/GE/Gens-EC5-P.toml`), so
that no directory holds more than a few hundred files (GitHub lists at most
1000). The file name keeps the number as written. No two paths may differ only
in case: a checkout on a case-insensitive filesystem (macOS, Windows) cannot
hold both, so `Ge/` next to `GE/` is not allowed, and neither are two part
numbers of one brand that differ only in case (`SG-M3x8` and `SG-M3X8` are one
part: keep one spelling and list the other id in `former_ids`). validate.py
checks both. Changing the layout later means editing `layout.py` and moving
files; ids do not change.


## A release is not a part

A car, kit or RTR sold under a number is a release, never a part of the same brand and number. A part record that shares its brand and number with a release (or whose id is the release's id) is retired in data/retired.toml with `replaced_by` the release. The parts that stay beside such a release are listed in data/release-twins.toml with the reason they are a separate product: a conversion part (a frame, cage or chassis that replaces the car's), a body set, a spare that fits other kits or that another kit's contents name, or a number that names another product. validate.py refuses a part that shares a number with a release and is not listed, and a release whose `contains` names its own number, unless the row in data/release-twins.toml says `in_box = true` (the part is in the box of the car of its number: MJX 16210).

## Ids are permanent

Every record's `id` is also its address: the site builds the page URL from
it (`part/traxxas/6890` -> hobbydex.com/rc/parts/traxxas/6890/), and people,
forums and search engines link to those pages. So:

- An id is never reused for something else.
- When a record's id has to change (a renamed kit slug, a part number
  corrected after an OCR misread, two records merged), the record keeps the
  old id in `former_ids = ["part/tamiya/19805186"]`. The site serves a
  redirect at every former id.
- A record removed with no successor (a misread number that was never a real
  part) goes in data/retired.toml with a `reason` and, when there is one, a
  `replaced_by`.

A kit or release that changes id takes its art file along (art/ follows the
id, see "Art" below); the validator reports art left at the old name as an
orphan.

The validator rejects a former or retired id that is live again or claimed
twice, and CI runs tools/check_ids.py, which fails a change that drops an id
without either trace.

## brand

```toml
id = "brand/xray"
name = "XRAY"
legal_name = "XRAY Model Racing Cars"   # optional
country = "SK"                           # ISO 3166-1 alpha-2
website = "https://www.teamxray.com"
website_fallback = "https://www.rochobbies.com"   # optional: a second site of the maker, used when the first has no page for a part
website_archive = "https://web.archive.org/web/20190216185048/http://www.ofna.com:80/index.php"   # only when the website's domain is no longer the maker's
website_note = "domain now parked, archived copy"   # required with website_archive
website_http_only = true                 # optional: the maker's own site is served over http only (website is http://)
aliases = ["..."]                       # optional: other names the brand is stated under (see below)
youtube = ["https://www.youtube.com/@XRAYracing"]   # optional: the maker's official channels, its own first
kind = "manufacturer"                    # manufacturer | aftermarket | designer | retailer
status = "active"                        # active | dormant | gone
launched = "1993"                        # optional: when the brand launched, ISO date at the source's precision
launched_source = "https://..."          # required with launched: the page URL or doc/ id that states it
ended = "2016-06"                        # only for a gone brand: when it stopped
ended_source = "https://..."             # required with ended
continued_as = "brand/hb-racing"         # optional: the brand it was renamed to or continues as
notes = "..."                            # the brand's description on the site (see below)
```

`notes`: the brand's description, shown to visitors on its page, in one to three sentences: what the brand makes, where it is based, history worth knowing, item number prefixes that help to recognise a part, and which similarly named brand it is not. Never how a fact was found (the source of the country or website, dates pages were read, what was searched and not found, what is not imported): that evidence goes in hobbydex-tools docs/brand-research.md. The invariant `brand-notes-research-wording` (docs/invariants.md) keeps the notes free of it.

`website_fallback` (optional): a second web address of the maker, used for product links only when `website` has no page for the part (ROC Hobby: fmshobby.com first, rochobbies.com as fallback). Its pages link only where a structured product SKU names the part (tools/link_maker_pages.py, mode structured).

`website_archive` and `website_note` (set together): when the website's domain is no longer the maker's (parked, for sale, reused by someone else, or gone from DNS), `website` keeps the maker's domain, which tools use to recognise its pages and archive captures, and `website_archive` is the Wayback capture of its last official page: `https://web.archive.org/web/<14-digit timestamp>/<URL on the website's host>`, the timestamp of the last capture in the cached CDX that is still the maker's. `website_note` is "domain now parked, archived copy" (or for sale, reused, gone). The site links the capture as "archived site" and never the domain itself; what the domain shows now, and when that was read, goes in hobbydex-tools docs/brand-research.md.

`website_http_only` (optional, true only): the maker's own site serves no https at all (no https answer, a certificate that does not verify: another site's, expired or self-signed, or an error for pages its http:// address gives), so `website` is its `http://` address. A part of the brand may then cite a page on that host (with or without `www.`) as the source of an `unstated` or `unchecked` marker (Required facts); an http page of any other host never is. How the site was found to be http only goes in hobbydex-tools docs/brand-research.md.

`aliases` (optional): other names the brand is stated under on a page or in a store that its name and legal name do not cover: a store's vendor name (Team Losi Racing for TLR, Zapglue for Pacer, Genspow for Gens ace), or the line name a page uses (Carisma Racing). Tools that read a stated brand resolve it through these names as well; a name two brands share resolves to neither.

`wikidata` and `wikipedia` (optional, set together): the brand's Wikidata item (`Q` and digits, Wikidata is CC0) and the title of its English Wikipedia article, after redirects, spaces and no URL or `#`. Set by tools/link_brand_wikipedia.py only when the article is titled as the brand's name or one of its aliases, is not a disambiguation page, is about an RC, model or hobby company, is not a person, and states no other country than `country`; a brand's article of another name (the founder's, a parent company's) is never linked. The site links `https://en.wikipedia.org/wiki/<title>` from the brand page. Nothing else of the brand is taken from the article, except that its founding year and country, where they differ, are listed for review and not changed.

`youtube`: a list of the maker's YouTube channels as `https://www.youtube.com/@<handle>`, the brand's own channel first. Only official channels, the ones the maker's own site links (home page, footer, about page); never a fan's, a shop's or a racer's channel. A channel shared by a parent company (Horizon Hobby's, for ARRMA, Axial, Losi...) follows the brand's own. Filled by tools/link_brand_youtube.py.

A date we keep but doubt gets `<field>_doubt` next to it, a short reason (`launched_doubt = "uncited on Wikipedia"`, `released_doubt = "year from the catalogue edition"`): for `launched` and `ended` on a brand, `released`, `year` and `announced` on a release. The site marks such a date with "?" and shows the reason. Not for `seen_by`, which is a bound, not a claim.

`launched` and `ended`: when the brand started and when it died, as ISO date strings at the precision the source gives ("2016", "2016-06", "2016-06-01"), each with `<field>_source` (the URL of the page, or the `doc/` id of the document, that states it). Never guessed from the oldest or newest product. `ended` goes with status `gone` and is required for it. Every release and part of a gone brand has status `discontinued`. A dormant brand whose own site no longer works (no `website`, or one with a `website_archive`) and that no other brand continues (`continued_as`) sells nothing either: its releases are `discontinued` too, never `released` (the invariant `dormant-brand-released`; a rule of the coordinator, 2026-12-26, not an owner decision). What counts is what the brand record says, not whether a site answers today. A release that a successor of the maker still sells stays `released` with the page of that shop as `sources.status`. The rule does not touch a dormant brand with a `website` and no `website_archive`.

`continued_as` (optional): the brand this one was renamed to or continues as (Hot Bodies: `brand/hb-racing`), set only when a source states it: another `brand/` id, and a chain of them never loops. Not for a new owner that keeps the name. The site links the two brand pages to each other.

`owner`: the company that owns the brand, a `company/` id, set only when a
page of the brand (about, imprint, footer, copyright line, "a division of")
or of the owning company states it. `owner_source` is that page's URL, or the
`doc/` id of a document of the brand that states it (a manual's "ARRMA ...
are trademarks or registered trademarks of Horizon Hobby, LLC"); it is
required with `owner`. `owner_since` (a year) only when a source states it.
Only a company with an identity of its own gets a record: a group,
distributor or retailer that owns the brand, or the maker of several brands
here. A maker that is its own company (Kyosho, Tamiya), or whose legal entity
owns nothing else (RC4WD's MNA, Inc.), gets no owner: its `legal_name` says
it. `legal_name` stays the legal entity as the brand's own site writes it.

```toml
owner = "company/horizon-hobby"
owner_source = "doc/arrma/ara2304-manual-ml"
```

`item_numbers = false` marks a maker that prints no item numbers (Acer
Racing): its parts leave out `number`, and the id's last segment is a slug
from the source (the store's product handle) instead. The site then shows no
number and builds the part URL from that slug. Left out, it means true and
every part of the brand needs a `number`.

`colour_suffix` (optional) is the end of the brand's item numbers that codes the colour of one vehicle sold in several colours, as a regular expression (ARRMA, Losi, Axial, ECX and Vaterra: `"T[1-9]"` for ARA4437T1, T2, T3; Team Corally: `"-[A-Z]"` for C-00231-G, -O, -R). The number without it is the base number. The site shows releases of one kit, kind and status that share a base number and differ in colour as one colourway group (hobbydex src/lib/colourways.ts), even where their names differ by more than the colour; a different version (V2 vs V3) never groups. Set only for a brand whose own numbering uses the code for colours.

`pack_counts = false` marks a maker whose product pages state no exact piece count for a kit (RCScrewZ gives "180+ pieces" or nothing). Its hardware kits without a `pack_qty` or `includes` are counted by audit "hw-pack-count-unstated" instead of "hw-no-pack-count", which then lists only the kits a count can fill. A kit whose notes start with a minimum ("180+ pieces.") is counted the same way without the marker. Left out, the maker's counts are exact.

## company

A company that owns one or more brands. It is not a brand itself: it has no
kits or parts of its own; its brands point at it with `owner`, and the site
lists them as sister brands. One record per owning company, so several brands
share it.

```toml
id = "company/horizon-hobby"
name = "Horizon Hobby"
legal_name = "Horizon Hobby, LLC"      # optional
country = "US"                         # ISO 3166-1 alpha-2
website = "https://www.horizonhobby.com"
status = "active"                      # optional: active | dormant | gone
brand = "brand/..."                    # optional: the brand that carries the company's own range (company/associated-electrics: brand/team-associated)
parent = "company/..."                 # optional: the company that owns this one, with a source in notes
notes = "..."
```

## kit

A model line, independent of year or edition. `category` is the kit type:
buggy | truggy | stadium-truck | short-course | monster | desert-truck |
truck | tractor-truck | tractor | race-truck | crawler | touring | gt | on-road | formula | pan-car | rally |
street-basher | drift | drag | lowrider | oval | speed-run | kart | motorcycle |
snowmobile | tank | construction | trailer | boat, or car for a car that fits none of
them. snowmobile is a snow vehicle on drive tracks. gt is a GT-body racing car on a buggy-style chassis (1/8 GT class).
on-road is an on-road racer with independent suspension that is not a touring
car (1/8 nitro or electric on-road). Scale is never in the type name; it is
its own field. trailer is a standalone trailer or dolly, with no `drive` or `power`
(a rigid truck sold with its trailer stays truck). tractor-truck is a semi tractor unit (Sattelzugmaschine, tractor unit or tractor truck by the maker's name, or a hauler with a fifth wheel and no body, such as Tamiya's hauler series), with or without a trailer it is sold with (Arocs Sattelzug mit Kippauflieger); rigid bodies (tippers, dump trucks, hook lifts, cranes, Unimog) are truck. Race trucks stay race-truck. tractor is a farm tractor (Tamiya's R/C Tractor Kumamon Version and Farm King Wheelie, the Zetors of 3DTLAC), never a road tractor unit, which is tractor-truck or truck. drag is a straight-line drag
racer (no prep drag cars, drag trucks); lowrider a
hopping lowrider on hydraulics or servo-lifted suspension. `scale` as "1/10". `name` does not repeat the brand: the site prints the brand in front, so "Hosim 16207 RTR" is stored as "16207 RTR" (validate.py checks it).
`drive`: 2wd | 4wd | 6wd | 8wd (driven wheels), fwd (front-wheel drive) or
tracks for a tracked vehicle (tanks, tracked excavators, dozers and loaders,
tracked conversions sold as their own kit). A half-track (tracks at the rear,
skis or wheels in front) is tracks too, with a short note in `notes`. Track
conversion sets for a wheeled car stay parts and do not change the kit.

```toml
id = "kit/xray/xb2"
brand = "brand/xray"
name = "XB2"
category = "buggy"
scale = "1/10"
drive = "2wd"        # 2wd | 4wd | 6wd | 8wd | fwd | tracks
power = "electric"   # electric | nitro | petrol
```

`family = true` (optional, on a kit): a platform or family label that parts fit; no single car was sold under it. Parts may fit it, but it takes no release, and audit `fits-kit-no-release` skips it.

`power` is left out on a kit sold both ways: when its releases include both electric and nitro or gas ones (HPI WR8, Savage X, Baja 5B), each release shows its own power and the kit shows none.

Optional on a kit: `rebrand_of`, the kits this one is the same car as under
another name, and `same_platform_as`, kits that share a chassis platform without
being the same car. Each entry names the kit, `parts` (interchangeable |
partly | unknown) and a `source` document or `notes` saying where the claim
comes from. The relation is recorded once, on the rebranded kit; the site
shows it from both sides.

```toml
rebrand_of = [
  { kit = "kit/ftx/vantage", parts = "interchangeable", notes = "Same car sold by HobbyKing under its Quanum brand" },
]
```

`certainty` (optional on any `rebrand_of` row, kit, release or part): `"likely"` marks a rebrand backed only by matching specs or looks, not by a maker statement, matching part numbers or an owner's statement. Absent means confirmed. Rebranders never name the original maker, so spec matching is normal evidence; the site shows a likely row as "Likely rebrand of X" (and "Likely rebranded as Y" on the other side). A release may carry `rebrand_of` too, with `release` as the target (`{ release = "release/yikong/yk41015-...", certainty = "likely", source = "doc/..." }`), where one kit is sold in bodies that match different originals.

`supersedes` (optional, on the newer kit): the kit this platform replaces, a kit id of the same brand, one predecessor per kit. Two sources: the maker says so (cited in `notes`), or the kits are numbered generations of one line with the same category, scale and drive: `<line><n>` is replaced by the next number of that line that exists (BD7 -> BD8; BD5 -> BD7 when there is no BD6). Variant suffixes (BD10LC, TA07 PRO) are a line of their own and take no link. Numbers that are model codes rather than generations take none. The releases stay on the kit they were sold for; the site shows "Replaces" and "Replaced by" on the platform page.

```toml
supersedes = "kit/yokomo/bd7"
```

A model the maker publishes with its own manual and parts list is its own
platform: its own kit file, linked to the platform it follows with
`same_platform_as` and, on the newer release, `supersedes`. The same chassis
in another box (RTR or kit, colour, limited edition, team kit or factory-lite
trim) is a release of that platform, not a kit of its own.

A manual the maker publishes for the platform itself (Tamiya's chassis manuals, Yokomo's B-MAX2 manual) is a document of kind `manual` that lists the platform in its `kits`; the maker's page for a platform (a category, series or technical page, or a product page of a platform sold only as one release) is a `links` row on the kit with `kind = "maker"`. A platform with either, or with a manual or product page on one of its releases, has a manual or page for the audit (platform-no-manual-or-page).

### Dimensions

`dimensions` (optional, on a kit and on a release) is the car's size and weight as the maker states them, in millimetres
and grams. It sits on the kit (the chassis) when the figures hold for the platform; a release carries its own table
where the maker states other figures for it (another body, an RTR weight). The site shows a release's own figure and
falls back to the kit's for each measure.

- `wheelbase_mm` and the track width (`track_mm` when the maker gives one figure for both axles, else `track_front_mm`
  and `track_rear_mm`) are the main measures: they decide which bodies fit.
- `length_mm`, `width_mm`, `height_mm`, `ground_clearance_mm` and `weight_g` as stated.
- Each length is a number, a range `{ min = 256, max = 262 }` for a continuously adjustable or "256-262 mm" figure, or,
  for the wheelbase and the tracks, a list of the configurable values `[{ mm = 239, label = "L" }, { mm = 225, label = "M" }]`
  with the maker's label for each (Tamiya's M-chassis S/M/L wheelbases, a TT-02's options).
- `source` (required): the https URL of the maker page that states the figures, or the id of that page's document.
- `stated` (optional): the value as printed, for each figure that was converted (`weight_g = "6.8 lb"`,
  `wheelbase_mm = "12.8 in"`). Inches and pounds or ounces are converted and rounded to whole millimetres and grams; a
  metric figure keeps its own precision (171.5).

Only figures the maker prints are written, under a label that names them ("Wheelbase", "Radstand", "Empattement",
"Length", "Gewicht"); a figure is never derived from another or from a body. tools/validate.py checks the forms and the
source; the invariants (docs/invariants.md, `dimension-plausible`) check that the figures fit the scale.

```toml
dimensions = { length_mm = 388, width_mm = 171, wheelbase_mm = [{ mm = 239, label = "L" }, { mm = 225, label = "M" }, { mm = 210, label = "S" }], track_front_mm = 148, track_rear_mm = 148, weight_g = 1200, source = "https://www.tamiya.com/english/products/58700/index.html" }
```

## release

One sold product: a yearly edition, a Carpet or Dirt version, an RTR, a
re-release. Keyed by manufacturer item number when there is one, otherwise by a
slug (`xb4-2013`, `xb8e-2021`). `status` is
announced | released | discontinued. A release whose `released` (or `year`) is still to come is `announced`, never `released`: validate.py checks it at year, month and day precision. Nothing flips the status by hand when the day passes: the site shows an announced release as released once the last day of its `released` period is over (hobbydex src/lib/data.ts statusOf, computed at build time by the daily deploy); the TOML is corrected on the next import. `name` does not repeat the brand: the site prints the brand in front, so "Hosim 16207 RTR" is stored as "16207 RTR" (validate.py checks it).

`numbers` (optional): the other item numbers the same car is sold under, when the maker or its importer gives it a second one (Kyosho 30551R-B is KYOD49 in the USA). Only from a paper or page that says it is the same car: the same box in another country, a list that prints both numbers, a car the maker sells on unchanged under a new number. A colour, a build or another content is a release of its own; a version that differs only in the battery pack, the charger, the plug or the country is not: its number goes in `numbers`, and `notes` says what differs (58034-5 is 58034-1 with an AC charger). `number` is the one the maker's own list prints. No number names two releases of a brand, and none of them is a part (validate.py checks). `notes` says who uses which number. The list stands on one line.

```toml
number = "30551R-B"
numbers = ["KYOD49"]
```

`kind` (optional: left out when no source states the build) is the build the buyer gets, one of kit | rtr | arr | roller | print:

- `kit`: built by the buyer; the electronics are usually bought separately.
- `rtr` (ready to run): built and complete, radio included, often battery and charger.
- `arr` (almost ready to run): built, without radio and sometimes without battery. PNP (plug and play) is `arr`.
- `roller`: a built chassis without electronics (and usually without body), as some makers sell it (Axial, Element, Losi, Team Associated "roller" or "rolling chassis").
- `print` (3D print): the maker sells files you print yourself (a printable set, 3D Sets); the buyer supplies the printer, and the electronics, screws and tyres are usually bought separately. A hardware set sold for a printed car stays its own part or release.

tools/validate.py rejects any other value.

The basis of a `kind` is recorded where it is not Tamiya's or the maker's own page: `sources.kind` is the https page that states it (an assembly manual's maker page, a store product page); `kind_source = "numbering"` (only with `kind`) marks a Tamiya car kit whose number is a kit number (58xxx, 84xxx special editions, 47xxx RC special projects, 49xxx) when no page and no manual states the build and the name does not say pre-built (XB, Expert Built, Full Option, RTR, assembled, finished). Tamiya 46xxx and 57xxx are pre-built and take no kind from a number or a manual. Set by tools/kind_from_pages.py, which never removes a kind.

`power` (optional: left out when nothing states it) is the power system the buyer gets with the release: brushed | brushless | nitro | gas | none. Electric releases are brushed or brushless by the motor in the box (an RTR, or a kit or roller that includes its motor); nitro is a glow-plug engine, gas a petrol engine, none a release sold without motor or engine (a roller). A kit sold without its motor has no `power` unless the maker's name says which system it is built for or its kit is a nitro or petrol car (the engine class is the car's). `power_source` (required with `power`, and only with it) names what states it: the id of a motor, ESC or engine part among the release's `contains` rows with role kit (`part/hpi/161065`, from its `motor_type`, `fuel` or `engine_class`); the id of a document of the release whose title says brushed or brushless (HPI's "Flux ... RTR setup" sheet); `name` for the maker's own wording in the release name ("Brushless", "VXL", "BLX", "Flux", "Nitro", "Gas"); `kit` when the kit's `power` is nitro (nitro) or petrol (gas); `kind` for a roller (power none); `curated` for a value set by hand, which tools/link_release_power.py never changes. Where two releases differ only by power system the names stay as the maker has them; the site prints the system next to the kind. Set by tools/link_release_power.py; tools/validate.py checks the values.

```toml
power = "brushless"
power_source = "part/hpi/161065"
```

`color` (optional) is the colour the release is sold in, in plain words from the same palette as a part's `color` ("red"; two or three colours as "blue/black", "green/black/white"), read from the name's colour clause by link_release_colours.py; left out when the name names none. `color_source = "owner"` marks a colour the name does not give and the owner states (the owner's word for a release whose name and page name no colour); it needs `color` and is never set on a colour read from the name.

`range` (optional) groups the versions of one car that differ only in colour or livery, as it does for a part's colour versions: releases sharing a range have the same brand, kit and kind, and the range is `<brand slug>/<slug>-colours`, e.g. "hpi/vectr4-ford-escort-rs-cosworth-colours" on HPI 161300 and 161301. The site treats them as colourways (one row on the home page, a switch on each release page) even where the item numbers carry no colour code. Set by tools/link_release_ranges.py, only where the names are equal up to a short colour or livery clause and the item numbers are close; at least two releases hold a range. `livery` (optional, only with a `range`) is the livery or variant name that sets a version apart ("Rally Sanremo", "Warsteiner"), as the name states it; the site prints it as a text label next to the swatch, or alone where no `color` is known. `color` is set from the clause when it names a colour ("Imperial Blue" -> "blue"), never from a livery.

`scale` (optional) overrides the kit's scale for this release, in the kit's "1/10" format. Set only where the release's scale differs from its kit's and a source states it (Tamiya's CW-01 Lunch Box is 1/12 while the 1/10 Montero Wheelie and Unimog sit on the same chassis); the release's own product page or manual title is the source, and the release notes say which (for Tamiya's Tamtech and Quick Drive series, TamiyaBase's model page gives the scale and the notes say so). Left out when it matches the kit.

```toml
scale = "1/12"
```

`series` (optional): the maker's car line that runs across chassis and editions, as a string ("Lunch Box": the CW-01 and SW-01 Lunch Box, its Evo. and Red, Gold and Blue editions). Set only when the maker's own release names show the same car (the series name appears in the names) on more than one platform, never for a generic word. Releases of one brand with the same `series` form the group; the site links them from each release ("Lunch Box series") and from the platform page.

```toml
series = "Lunch Box"
```

`category` (optional) overrides the kit's type for this release, where a car on a shared chassis is another type than the chassis kit: Tamiya's race trucks are releases of the TT-01 Type-E kit (a touring car) with category "race-truck". race-truck is the on-road racing semi truck (tractor-unit body, Tamiya TT-01 race trucks); an off-road "race truck" or "TT" by name is a truggy.

`year` is the calendar year the release came out, only from a dated source. `model_year` is the year in the maker's edition name when the maker names editions by model year (XRAY's XB2'26 is on sale from late 2025): it is not a release year, and a release can be on sale before its model year.

`requires` (a release that is not a car on its own: a conversion or upgrade kit): the cars it needs, as kit or release ids, any one of which completes it, from the maker's wording ("a 1RC Racing 1/18 Sprint Car (1RC1095, 1RC1096 or 1RC1097) is required"). A release id when the maker names item numbers, else the kit. The site shows "Needs" on the release and, on the base kit and release, the conversion kits made for it.

`surface` (race kits only): the track surface the maker built this version for, as a list of carpet | astro | clay | dirt | asphalt | high-grip, when the maker sells surface-specific versions or says what the car is for ("Carpet Edition", "for clay tracks"). Set only from the maker's own wording, never guessed from the car type; on a kit when the whole line is for one surface.

`depicts` (optional): the real vehicle the release depicts, for scale replicas of real makes (Tamiya's Porsche 911, Traxxas's TRX-4 Ford Bronco, ScaleArt's Mercedes-Benz Arocs). `model` is required. `make` is one of the curated makes in tools/validate.py `VEHICLE_MAKES` (add a make there first), spelled as the make spells itself, and may be left out when several makers built the vehicle (Tamiya's M4 Sherman, KV-1 and Centurion tanks: `depicts = { model = "M4 Sherman" }`); aliases are folded into it ("VW" is Volkswagen, "Chevy" Chevrolet, "Mercedes-AMG GT3" is Mercedes-Benz "AMG GT3"). `model` is the model as the RC maker names it, lightly normalised (no chassis code, colour, race number, kit or RTR wording, and no trailing RC, except where RC is the model's own name as in Toyota's Celica GT-Four RC). The model names the car, so sponsor, driver, team and event names are dropped ("Impreza WRX STI Team Arai" is "Impreza WRX STI", "Impreza WRC Monte Carlo" is "Impreza WRC"). Racing classes and tuners stay ("WRX STI GRC", "Ballade Sports Mugen CR-X PRO", "Zakspeed Capri Turbo"), as do the car's version words (GT3, Evo, R32, Type R, AMG, NISMO, Abarth, Rally), Mini's edition "Cooper Monte-Carlo", and a word that is unclear. A model that only dropped words would leave empty is kept for a decision by hand. A model is never only a colour or finish word (validate refuses "Red" or "Satin White"; the colour goes in `color`), and a car the name gives before the make is read there: Kyosho's "Enzo Ferrari Red" is Ferrari "Enzo", "La Ferrari Yellow" Ferrari "LaFerrari". Make is not changed ("Abarth" stays under Fiat). `year` only when the name states it ("1979 Ford Bronco"), never a re-release year. `licensed = true` only where the RC maker says so itself: a trademark sign on the make or model in its own product name, or "licensed model" on its page; left out otherwise, which does not mean unlicensed. Names only: no logos. How the depicts was found, when not from the release's own name: `basis = "page"` with `source` (an https page about the release that names the make with its model code, "Elefant FAUN SLT-56"), a stated value; or `match = "likely"` (owner 2026-11-19) for a release whose name gives only a model code, with `basis = "shared-code"` and `via` (the release that states the same code; its stated depicts names this make and model: LXY's "3348" truck is likely the Mercedes-Benz "Arocs 3348" of Tamiya's kit) or `basis = "model-code"` and `source` (the make's own model page for that designation: MODO's "D7" bulldozer is likely the Caterpillar "D7"; only a code that is the make's designation itself, spaces, hyphens and case aside, so "LR926" is not Liebherr's R 926). A likely depicts is shown as likely, apart from a stated one; a code several machines share ("3363": Actros 3363 and Arocs 3363) gets none. link_vehicles sets the likely ones for the brands its `likely_brands` lists, from the stated depicts and its `[[machine]]` rows (hobbydex-tools tools/vehicle_makes.toml). Read from release names by link_vehicles; fictional cars (Tamiya's Clod Buster, Lunch Box, Hornet) have none. `vehiclesdb` (optional, with `make`): the car's page on VehiclesDB, `https://vehiclesdb.com/<kind>/<make slug>/<model slug>` (kind cars, trucks, motorcycles, mopeds, vans or buses), set by tools/link_vehiclesdb.py when exactly one VehiclesDB model fits `model` and the make has a `vehiclesdb` link; the kind is the one the kit category selects when the model has several kinds, else unlinked.
 `wikidata` and `wikipedia` (optional, set together): the Wikidata item of the depicted car (`Q` and digits, Wikidata is CC0) and the title of its English Wikipedia article, after redirects. Set by tools/link_wikidata.py only when the article titled "<make> <model>" is a car, truck or motorcycle article that belongs to the make and is not a disambiguation page; the site links the article from the release page.

```toml
depicts = { make = "Porsche", model = "911 Carrera RSR 2.8", year = 1973 }
```

A likely one (MODO's D7 bulldozer):

```toml
depicts = { make = "Caterpillar", model = "D7", match = "likely", basis = "model-code", source = "https://www.cat.com/en_US/products/new/equipment/dozers/medium-dozers/102647.html" }
```

The same field is allowed on a body shell (a part of category `body`) whose name names a real car ("Toyota Alphard MK1 Body"), never on body posts, mounts, decals or other body parts. It is not a part's `vehicle`, which is the vehicle type a tyre or wheel is for.

`documents` lists the docs that describe this release. `contains` lists the
parts the release's documents associate with it. It is generated by an importer
from the documents it names and should not be edited by hand while the importer
owns it.

```toml
contains = [
  { part = "part/xray/303122", role = "kit", source = "doc/xray/xb2-2026-part-list" },
]
```

`role`:

- `kit`: ticked for this edition in the manufacturer's parts list, so it is in the box.
- `option`: listed as an option or upgrade for this release.
- `listed`: appears in the release's parts list without a kit or option mark
  (tools, consumables, related products, or lists that have no such marks).

`listed_in` (optional, only with role `kit`): the document that listed the
part before a maker manual showed it in the box. A row stored as `listed` (from
the maker's store or spares list) whose part a maker manual shows in the box
(a bag or step table, a quantity label, a part-list drawing) becomes `kit` with
the manual as `source`, and the earlier source moves to `listed_in`, so no
evidence is lost. Only a row from the maker's own list (store, spares list
or manual of the same brand) changes so; a row from another maker's or a
dealer's document stays `listed`. `listed_in` is an existing document other than `source` (the store or spares list the row was read from need not be among the release's `documents`).
A `kit` or `option` row is never changed by a manual, and a row is never
downgraded to `listed`, with one exception for every brand: `kit` from a page of
a shop only is lowered to `listed` when no paper of the car has it (its printed
parts list, drawings, building steps, bag lists or a page that names what is in
the box). A shop's spare parts page grows with later parts, so it gives
`listed`; the car's own paper decides `kit` and `option` in both directions.

Rows read from a build manual also carry `qty`, the number of pieces the car
uses (summed over the steps that use the part), and `step`, the manual's
reference ("Bag 4 - Step 2"). Rows read from a parts list carry `qty` only when the list prints the per-kit count of the part (a quantity column, "x2", "each N"), and never a `step`.

`needs` (optional) lists what a buyer must get separately to complete the release: paints for a Tamiya kit, the radio, servo, ESC, motor, battery, charger, pinion, tyres or body for another maker's kit. It is not `contains` (what is in the box) and not `requires` (another kit or release this one needs). Each entry has exactly one of `part` (an existing part id, when the item is a part the data holds) or `item` (a generic word from the fixed list: radio, receiver, servo, esc, motor, engine, battery, charger, pinion, tyres, wheels, body, paint, glue, fuel, glow-starter, tools), plus `source` (the doc that names the need, from the maker's wording) and optionally `qty` (an int of 1 or more, when more than one is needed) and `note` (a short string).

```toml
needs = [
  { part = "part/tamiya/85001", source = "doc/tamiya/58661-product-page" },
  { item = "radio", source = "doc/kyosho/xxx", qty = 1 },
]
```

`year` is the year the release came out. Leave it out when it is unknown: a
document's date (a later scan, a reprinted manual) or the day a shop was read
is not a release year. The site shows such releases as year unknown and leaves
them out of the by-date lists.

`supersedes` (optional, on the newer release): the release this one replaces, a release id. Two sources. A yearly edition of one kit whose name differs from the previous one only by the year marker and keeps the same variant (XRAY's XB8'22 -> XB8'23, X4'24 Alu Flex -> X4'25 Alu Flex, XB4C'25 -> XB4C'26) takes the directly previous year of that variant, or the nearest earlier one when a year is missing; EU and US twins of one year are not successors of each other, and releases that are different bodies or editions of one kit (Tamiya's TT-02 bodies) take none. A version marker works the same way, within one kit: names that differ only by a version marker and keep the same variant (SO1.0 -> SO2.0 -> SO3.0, YZ-2 DTM -> DTM2 -> DTM3, YZ-2 CAL2 -> CAL3 -> CAL3.1, DEX410R -> DEX410Rv3). A marker is a decimal (3.1), V<n>, Ver.<n>, Mk <roman> or Gen <n>, or a number glued to a line of two or more letters (DTM2, TKI3); a name without one is version 1. Evo, Pro, SE and R are variants, not versions, and a letter after the item number (SOR-020D, SOR-030LM) is a variant too: a release takes a predecessor only of its own variant. A -1 revision is neither: releases of one version are not linked to each other. The predecessor is the nearest lower version, and it is left unlinked when two releases share that version or the newer one is dated before it. The other source is the maker saying so: "Replaced by" on its product page, cited in `notes` with the page's prod_id. One predecessor per release. The site shows "Replaced by" on the older release and "Replaces" on the newer one. The maker's statement can also join releases of different kits (XRAY's T1 -> T1 EVO2).

```toml
supersedes = "release/xray/xb8-2022"
```

`related` (optional): links from a release to another release of the same brand, one row per link: `{ release, relation, source }`. The only relation so far is `rerelease-of`: the release is a re-release of the original (its first release), and `release` names that original, never a previous re-release of it (Tamiya's Grasshopper 58346 of 2005 and 47522 of 2025 both point to 58043 of 1984). Set only where the maker says so (its product page: "re-released and updated version of X, the original of which was first released in 1987"), else where TamiyaBase's model page names the original; a same name on the same kit alone counts only when it is unambiguous, with `source = "same name and platform"`. `source` names that page: a document id (`doc/tamiya/58742-product-page`) or the URL. The original must be the same brand and older (its date is earlier than the re-release's `released` or `year`). A colour or body variant that TamiyaBase lists as a reissue of a kit is linked too; factory-built RTR versions of a kit (TamiyaBase's 23xxx numbers) are not re-releases and take no link. The site shows "Re-release of <original> (<year>)" on the re-release and "Re-released as" on the original.

```toml
related = [{ release = "release/tamiya/58043", relation = "rerelease-of", source = "https://www.tamiyabase.com/tamiya-models/58346" }]
```

`released`: the release date as precise as a source states it, `YYYY-MM-DD`
or `YYYY-MM` (Tamiya's monthly new-items list gives the month; a full date
from another source in that month is kept). It must agree with `year`. Never
a document's date (a parts list's revision); the exception is a maker's
`news` post that announces the item as new or available (see doc). For
an announced release it is the planned date.

A manual's printed date is never `released`: a print month from a manual (Traxxas R00 code, Horizon "Created MM/YY") or a copyright year becomes `seen_by` (below). Traxxas owner's manuals print a code `YYMMDD <doc>-R00` (R00 is the first print; a later revision is a reprint and is never used); Horizon brands' manuals print `Created MM/YY`. The bound's `notes` line names the code or stamp. A print can precede the announcement, so an `announced` date keeps its place and the print month goes in `notes` only.

`released_source` (required with `released` or `year`; audit `date-without-source` lists the releases without it): what states the date. The maker's page that shows it (the https URL; Kyosho's "Sale date", Tamiya's Japanese product page, a store's release tag), a dated news post or the monthly new-items list as a `doc/` id, or `"TamiyaBase"` for a Tamiya release dated from TamiyaBase (its owner allowed it) when Tamiya's own pages give no first-release day, with the model's TamiyaBase link in `links` (kind `fan-site`). The maker's own date wins when both exist. A year that comes from a manual's date or a shop's listing day is not a release year: remove it and keep the date as `seen_by`.

`announced` (optional, `YYYY`, `YYYY-MM` or `YYYY-MM-DD`, at the precision the source gives): the day the maker announced the release: its news, press or new-product page, or the earliest video the brand posts that shows the product (any video type; a video showing a model without colour applies to that model's releases). `announced_source` is required with `announced` and never without it: the https URL that day comes from, the maker's news or press post, product page or video, or a post of a news site we read (Big Squid RC, Red RC, CompetitionX, Circus RC, LiveRC) when no maker page gives the day (`links` then carries it as kind `press`, a courtesy link and the source of that day only, never of `released`). The maker's page is also among the release's documents. Precedence everywhere: `released` or `year` (a date a source states as the release), then `announced`, then `seen_by`. An announced date is not after `released` when both exist. An announced day is never after the release's `seen_by` bound (the car was on sale by then): a source dated later than the bound is not the announcement (audit `announced-after-seen-by`). The site shows an announced-only release as "announced Mar 2019" with no asterisk, and names the source next to it.

`announced_source` (with `announced`): the https URL of the page or video the day comes from, a maker's video (`https://www.youtube.com/watch?v=<id>`) or announcement page; the video is also among the release's documents. A maker whose own site serves http only (its brand's `website` is http://) is cited by its http page. Set with every `announced` a maker source gives; the validator checks the form only.

`seen_by` (optional, `YYYY`, `YYYY-MM` or `YYYY-MM-DD`, at the precision its source gives: a capture or a page we saw gives the month, the day a maker's own shop published the product gives the day) is an upper bound for a release no source dates: the first Internet Archive capture of a maker page or file that names exactly this release (its item number in the URL, or its own product page). The release was on sale no later than that month. The maker's own page that names the release also gives it, when we saw that page on the maker's site before the capture: the earlier of the two counts, so `seen_by` is the month of whichever is earlier. It is not a release date: never set it on a release that has `released`, `year` or `announced`, and the site marks it as not the release date. The importer only sets it on releases with no date; when a real date (released, year or announced) is found later, `seen_by` and `seen_by_source` are removed in the same change, and the site shows the real date whenever one exists.

A capture of any page that shows the item (its number is on the page, a listing or a related-products block included) gives `seen_by` at the capture day: the earliest such capture wins, and a later date is never written over an earlier one (decisions, 2026-10-28).

`seen_by_source` (with `seen_by`, and only with it): the capture the month comes from, `https://web.archive.org/web/<14-digit timestamp>/<original URL>`; or, when the bound is the day a maker's own video from its channel's first 60 days was uploaded (back catalogue, not a launch), the video's `https://www.youtube.com/watch?v=<id>`; or, when the bound is the day the maker's own Shopify shop published the product (its products.json `published_at`; `seen_by` then carries the day, `YYYY-MM-DD`, and a day inside a stored month replaces that month), the maker's product page `https://<host>/products/<handle>`; or, when the month is the earliest customer review on the maker's own product page (the review's JSON-LD datePublished: a review proves the product was on sale that day), the product page `https://<host>/products/<handle>`; or, when the month is the day we first saw the maker's own page that names the release (one of its links without kind, sources, the url of a product-page document or non-catalogue document pages), that page's https URL; or, when the bound is a manual's printed date (a copyright line, a print code, a Created stamp), the maker's page or file for that release's own manual, the `page` or `url` of the manual document in the release's `documents`. Or, when the bound is the printed date of a document the release or part lists (manual, supplement, parts list, exploded view, setup sheet, catalogue), the document's id `doc/...`; its `printed` equals `seen_by`, year or year-month as printed. This is the lowest rung: it only sets a `seen_by` that is missing or later. or, when the bound is the `<lastmod>` day of the maker's product sitemap that lists the record's own page exactly (its link, source, product page or document page), that sitemap's https URL (`https://<host>/....xml`, a host of the brand or of the record's links; `seen_by` then carries the day, `YYYY-MM-DD`). Or, when the bound is the day a maker's own news post (`https://<brand host>/news_info.php?sn=N`, on the brand's own site, for a release) was up and the post names the release by its item number, `seen_by` at month or day precision (the post's day); the importer sets it only when the number is in the post's text, and it is never raised, and never sets `released`, `year` or `announced`. Or, for a year bound (`seen_by` = `YYYY`), the RC Scrapyard model page (https://www.rcscrapyard.net/....htm) that states "introduced ... in YYYY"; the release lists that page as a `fan-site` link. It never replaces a maker-stated date or an earlier capture, and never sets `released` (decisions, 2026-10-30). Or, when the bound is the version timestamp of a maker's Shopify file that a document the release lists has as its `url` (`https://cdn.shopify.com/s/files/...?v=<unix seconds>`; a repeated `?v=` counts its smallest), the UTC day of that timestamp (`seen_by` = `YYYY-MM-DD`), and `seen_by_source` is the file's URL (decisions, 2026-11-06). The file existed by that day: a lower bound for the product, never a release date, never moved later, and only a bound that is later than that day is replaced. Set both or neither, never together with `released` or `year`.

A manual's date is an on-sale bound, not a release year (decisions.md, 2026-10-20). A copyright year gives `seen_by` at year precision, a print month (Traxxas R00 code, Horizon "Created MM/YY") at month precision, and the release's `notes` say where it came from ("on sale by: the manual's copyright line (c) 2023"). The earliest bound wins: an earlier Wayback capture or shop date replaces a later `seen_by`, never the reverse. A release with `announced` keeps the announced date and gets no `seen_by`.

`first_seen` (optional, `YYYY-MM-DD`, a release or part): the day the record was first seen on its maker's own site as a new product, the day the maker page it was made from was first fetched. It is written only on a record that a source run adds after that source's initial run is complete (never on the run that first reads a site, never on a stored record, never from a dealer, shop, fan or archive page), together with `seen_by` (the same day) and `seen_by_source` (that maker page, one of its links without kind or a `sources` page), and only when the record has no `released`, `year`, `announced` or earlier `seen_by` (decisions, 2026-12-09). One earlier `seen_by` does not stop it: the `<lastmod>` day of the maker's own sitemap (`seen_by_source` a sitemap file on the host of the record's maker pages) when that page was new in the brand's weekly sitemap diff; then `first_seen` is the later day the page was first fetched (no later than the day the record was added) and `seen_by` stays the sitemap day (decisions, 2026-12-14). A `seen_by` of the same day as `first_seen` may also cite such a sitemap. It marks that bound as a first sighting on the maker's site, not an archive or shop bound: the site's Latest list counts it as a date like a maker news post's day, listed by `seen_by` when that is a full day on or before `first_seen`, else by `first_seen`. It stays when an earlier bound later replaces `seen_by` (then `seen_by` is before it) or a stated date replaces the bound. The hard invariant `first-seen-maker-page` holds it to these rules.

## part

A branded, numbered product. `number` is exactly as the manufacturer prints it,
including variant suffixes (`368014-S`, `362280-K`). `name` is the description
from the newest source, verbatim apart from trademark glyphs and quote
normalisation; the trailing pack count `(10)` is moved into `pack_qty`. Older
differing descriptions go to `former_names` so a rename or a spec change
(`PIN 2x10` to `PIN 2x9.8` under the same number) stays visible. `former_names` holds only the names a maker published: a product it renamed, on its own site or in its catalogue. A former name is a different name the maker published for the same part. It is not the part's current name again once a pack count (`(10)`, `x10`, `10pcs`), a part or set number (five or more digits), punctuation, the brand word in front (`HUDY PIN` for `Pin`) and a store's catalogue number of three to six digits in front (`1625 Parts Screws` for `1621 Parts Screws`) are removed, and it is not listed twice (case and spacing ignored); validate.py rejects both, and an importer's `former_names.store()` drops them (the pack count of a dropped entry becomes `pack_qty` when the part has none). A listing line such as `HEX SCREW SH M3x14 (10) 107841` is therefore never a former name. A name read by OCR from a manual or a scan is not one: it goes to `ocr_names`, and a manual's bag callout (`(BBS x10)`) is no name at all. `name` does not repeat the brand: the site prints the brand in front, so "Hosim 16207 RTR" is stored as "16207 RTR" (validate.py checks it).

```toml
id = "part/xray/362250"
brand = "brand/xray"
number = "362250"
name = "COMPOSITE STEERING BLOCK - MEDIUM - V2"
pack_qty = 2
former_names = ["COMPOSITE STEERING BLOCK"]
```

A name is never qualifiers only: a side, colour, hardness, size or "Set" with no noun ("Soft", "Front Lower", "Orange+Grey", "HARD (BLUE)", "2 pcs") is the cut-off part of a longer name ("Rear Tire/Soft/2pcs (Dirt Hog)", "Front Lower Suspension Arms"). The part takes the full name its maker page or its own parts-list row prints; when no source gives one, it keeps its number as its name. A paint (named by its colour) and a body (by its model) are not held to this. tools/validate.py checks it (qualifier_only_name, with QUALIFIER_NAME_EXCEPTIONS for the few maker names made of such words).

`ocr_names` (optional, a list of strings): the names OCR read from a manual or a scan for this part, kept only for the matching tools. The site never shows them and the search index does not hold them (`export.py` writes them with the rest of the record). A reading that has no letters, runs over 60 characters (several names in one) or is a single word is dropped (`former_names.ocr_clean()`). A reading that is the maker's own product page title for the part stays a former name.

`universal` (optional, `true` or left out) with `universal_basis`: the part is sold for any car of a kind, not for a named model, so it does not count as unlinked (audit part-no-car-link, the Linked column of the statistics page). Basis `maker`: the maker or listing says universal or for all models (or sells its whole range by function for one scale of truck, as WEDICO does); `category`: the category is inherently universal (paint, decals, tools); `size`: sold by size or spec (a tyre or wheel by scale, diameter or hex, a scale accessory by scale); `engine`: a bearing, screw, gasket or part set of one engine (Picco .21, OS .21 RG, Thunder Tiger Pro .46, Traxxas TRX 2.5, FTX Force FC.18), named by the maker's page with no car; it keeps `applies_to` (the engine) and is the one basis that may. Basis `size` may also keep an `applies_to` that names only a vehicle class (buggy, truggy, short course, monster truck, crawler, touring, on-road, stadium truck, rally ...) with the scale stated by the part or its maker (owner decision 2026-11-03); never a named car, brand + model or chassis (the class words are `VEHICLE_CLASS_WORDS` in tools/validate.py). Never set because no car was found; a part with `applies_to` is never universal, except basis `engine` and that class-only `size` case. tools/link_universal.py in hobbydex-tools sets it. A part may still carry `fits` rows.

`pack_qty` counts the units of the part as sold. A unit is one copy of the part together with the small pieces that belong to it and are useless on their own: the O-ring in a shock collar, the grub screw in a pinion, the clip on a ball stud, the nut on a wheel hub. 4 shock collars, each with its rubber ring, is 4. A set is different parts that are each a part in their own right, sold together: hinge pins plus E-clips, a pinion plus a hex key, shims of three sizes. A set has no single count: it is recorded as `includes` rows, one per kind with its own count, and on a review card it is "mixed". The same part in different sizes (screws of several lengths) is a set too.

`pack_qty_basis` (optional, only with `pack_qty`): where the count came from, written right after it. `name`: the maker's part name states it (`(10)`, `10pcs`). `page`: the maker's (or a dealer's) product page states it. `includes`: the sum of the part's `includes` quantities (a bearing kit). `manual`: the count is printed in the maker's manual or parts list, the document is among the part's documents/sources (a line with the part's number and the count, `(10)` or `10pcs`). `photo`: counted on one product photo, which does not always show the whole pack, so this is the weakest basis; the site says so. `photos`: two or more independent photos of the item number gave the same count. `distributor`: a dealer's listing or product page states the count (RC Race Shop, RC Visions): a fallback basis, not the maker's. `owner`: checked by the project owner on the pack. A text basis (`name`, `page`, `includes`, `manual`, `distributor`) always wins over a photo count; a photo count that disagrees with a text count is never written (audit "pack-photo-disagrees"). A `pack_qty` with no basis was written before the basis existed and its source is not known (audit "pack-qty-no-basis").

A part of a brand with `item_numbers = false` has no `number`: never put a
store handle or SKU there to fill it. Its id keeps a slug
(`part/acer-racing/bandit-ball-bearing-kit`), which also names its file.

Optional, generated when the source states it: `released`, the date the
brand lists the part as released, `YYYY-MM-DD` or `YYYY-MM` (HUDY's product
list gives a day per item, Tamiya's monthly new-items list a month),
`announced` (`YYYY-MM-DD`) with `announced_source`, the https URL it comes
from, as for a release (the brand's news post, product page or video, or a
Big Squid RC post naming the part by its number or exact name), and `applies_to`, the models the
brand lists the part for, verbatim (TLR writes "Description (pack): 22X-4 2.0").
A brand that names the car only in the part's name (RW Racing: "Supalite Spurs
48DP for Xray 008/009 73T") gives the car's words from the name, "Xray 008/009".

`seen_by` (`YYYY-MM-DD`) with `seen_by_source`, as for a release (below): the
first day the maker had the part on its own pages, never a release date. It is
set on a part with no `released` or `announced`, from the day the maker's own
Shopify shop published the product (`seen_by_source` is its
`https://<host>/products/<handle>` page) or the day a maker page the part links
was first fetched (from 2026-10-27 on; `seen_by_source` is that page). Days on
which a shop published, or we first fetched, dozens of parts at once (a
migration or a first sweep) are not used. The site's Latest list shows it as
"seen by".
A part new to a source run after the source's initial run also gets
`first_seen`, as for a release; the Latest list counts that day.

`category`: what kind of part it is, one of the categories in `data/categories` (see category below): `ball-end`, `battery`, `bearing`, `body`, `body-accessory`, `bumper-guard`, `charger`, `chassis`, `clip`, `cooling`, `decal`, `differential`, `drivetrain`, `electronics`, `engine-fuel`, `esc`, `gear`, `glue`, `hardware-set`, `light`, `manual`, `merchandise`, `misc`, `motor`, `nut`, `o-ring-seal`, `oil-grease`, `paint`, `parts-tree`, `pin`, `pinion`, `radio`, `rod-end`, `scale-accessory`, `screw`, `servo`, `shock`, `shock-spring`, `spur-gear`, `steering`, `suspension`, `tire`, `tool`, `turnbuckle`, `washer-shim`, `wheel`, `wing`, `wire`. It is derived
from the name by a classifier and recomputed when the rules improve; set
`category_source = "curated"` to fix a category by hand. The same mark is set on a category the maker states (a section of its parts list or a collection on its site, from the importer or tools/link_maker_sections.py) and the classifier keeps it. Every part has one. A part no rule places (its name is bare, a number, or unknown to the classifier) gets the fallback: `category = "misc"` with `category_source = "fallback"`, so it stays findable and a later rule or maker section replaces it (the replacement drops `category_source`). A fallback part can also be placed from the maker's own documents or from its photo: `category_source = "manual-section"` is a category taken from the section of a cached manual, parts list or exploded view that prints the part's number (tools/link_manual_sections.py; the section titles that map are a reviewed table); `category_source = "photo"` is a category a local vision model read from the part's product photo with high confidence (only after it agreed with known categories on a calibration set). `category_source = "llm"` is a category a text model chose from the part's name, brand and the cars it fits, with high confidence (only after it agreed with name-rule categories on a calibration set); a name rule or a curated mark replaces it like a photo one. A name rule or a curated mark replaces either; none is ever set on a part that has a real category. `misc` also holds the named leftovers: springs other than shock springs, retracts, tape, velcro, silicone tubing and adjusters whose purpose the name states.

```toml
name = "Shock Spring, Internal, 1.6lb"
category = "shock-spring"
```

Optional, hand-curated (the importer preserves them when it regenerates the
file): `material` (steel | stainless | titanium | aluminium | brass | bronze | plastic |
carbon | ceramic | carbide | unknown; carbon is carbon fibre, which brands also
call graphite; plastic covers composite, nylon and POM; for a bearing, the
balls: ceramic is a hybrid bearing), `material_grade` (the alloy as named:
"7075-T6", "6061"; tools/link_material.py reads both from names and leaves
a name with two materials unset), `seal` and `lubricant` for bearings (see below), `strength_class` ("12.9", "A2-70"), `finish` ("black oxide"),
`thread_type` (machine | self-tapping), for self-tapping screws `point` (cone | flat | rounded | blunt: the shape of the end; flat as ISO 7049-F, cut off flat after the thread, as on Tamiya's tapping screws in its product photos; blunt is a longer taper to a flat end; drawings use cone when it is not set), for shocks `shock_part` (complete | body |
shaft | piston | cap | rebuild-kit | rod-end | spring-cup), `length_mm`, `bore_mm`
and `shaft_mm` (shaft diameter), `name_source` (`ocr`: the name was read by OCR from a scanned document and not checked yet; `manufacturer`: corrected from the manufacturer's own product page; `manual`: copied from a maker's manual as printed, read by eye; `dealer`: taken from a dealer's or importer's product page because the maker's own pages do not name the number, with a link of kind `dealer`; `owner`: the owner's correction of a dealer's name, a thickness or a car the dealer's name states wrongly, which no import replaces; `spec`: a part whose number is a standard size code (a bearing code such as MR106RS or FR168ZZ, a brand's documented screw code such as Team Saxo SG-M2-5X8) and that has no other name, named from the size the code stands for ("Ball bearing 6x10x3 (rubber sealed)"), with that size's spec in `equivalent_to`; tools/name_hardware_codes.py in hobbydex-tools, its codes and sources in tools/data/hardware_size_codes.toml there), `range` (colour versions of one part share a range ending in `-colours`, e.g. "team-corally/c-00180-1055-colours" for a body in clear and four painted colours, set by tools/link_colour_variants.py; tools/link_part_colours.py then gives each version its `color` in plain words when the name states one colour of the part itself ("(blue-anodized)" -> "blue"); otherwise a shared id such as "rc4wd/540-crawler-brushed-motor" for the
parts of one product range that differ only in wind, kV or a similar rating;
the site lists the other versions on each part page), for ball studs, rod ends and ball cups `ball_mm` (the ball
diameter both must share) and for balls `ball_type` (stud: has its own thread |
nut: threaded inside, on a separate screw | through-hole: bored through, a screw
passes through it | set-screw: has its own set screw that clamps it on an
anti-roll bar wire or link bar), and `equivalent_to`:

```toml
material = "steel"
equivalent_to = [
  { spec = "spec/screw/m3x10-countersunk-hex", match = "functional", source = "doc/xray/xb2-2026-part-list", notes = "..." },
]
```

A part is only `equivalent_to` a spec of its own kind: a bearing spec for a part in category bearing, a screw spec for a screw, a nut spec for a nut, a washer spec for a washer, shim or spacer, and so on (wheel-hex specs also for wheels, tyres, hubs and axles that carry the hex). A part that comes with bearings, screws or a battery (a clutch bell with its bearings, a screw kit with washers, a battery with a charger) lists them in `includes` instead. tools/validate.py checks this.

`match` is exact (same standard, stated by the brand), functional
(interchangeable in practice) or close (check before use). Geometry lives on
the spec; material, grade and finish live on the part, because that is what
differs between a kit screw and its replacement.

Bearings work the same way: the size is on the spec, the variant on the part.
An inch bearing (all three sizes 64ths of an inch to the three decimals of the
mm fields, 7.938 = 5/16, or an R-series designation such as R1810) has an id
that spells its inch size, `spec/bearing/5-16x1-2x5-32-in` (`flanged-` and
`thrust-` as for metric ones; R3's odd width as a decimal inch,
`3-16x1-2x0.196-in`), and a name with the inch size first, "5/16 x 1/2 x 5/32
in ball bearing (R1810)". The mm fields keep the exact conversion; the
millimetre id is in `former_ids`. Part-metric sizes (6.35x9.525x3) stay
metric. Invariant `bearing-inch-id` holds the ids to this rule.
A ceramic 5x10x4 and a steel one link to the same spec and differ in
`material`; `seal` is open | metal (shields, ZZ) | rubber (2RS) |
rubber-metal, `lubricant` is oil | grease.

```toml
name = "BALL-BEARING 13x19x4 RUBBER & STEEL SEALED - GREASE"
equivalent_to = [{ spec = "spec/bearing/13x19x4", match = "functional" }]
material = "steel"
seal = "rubber-metal"
lubricant = "grease"
```

Silicone oils link to `spec/oil/silicone-<cSt>cst` only when the brand states
the viscosity in cSt. The "wt" and "K" scales differ between brands, so a
brand's wt goes on the part as `viscosity_wt`, never on a spec. `volume_ml` is
the bottle size.
Brands that grade by their own number without a unit
(Tamiya #400) link with match "close" and say so in the notes. A set of
oils lists its bottles with `includes`, one row per spec:

```toml
name = "Silicone Damper Oil Soft Set (#200, #300, #400)"
includes = [{ spec = "spec/oil/silicone-200cst", qty = 1, notes = "Tamiya #200" }, ...]
```

```toml
name = "Oil, shock (30 wt, 350 cSt, 60cc) (silicone)"
equivalent_to = [{ spec = "spec/oil/silicone-350cst", match = "functional" }]
volume_ml = 60
viscosity_wt = 30
```

Glues (category `glue`: CA and tyre glue, epoxy, kickers, debonders,
threadlockers, glue tips and applicators) give their grade as `viscosity`
(thin | medium | thick, as the brand names it; a gel counts as thick) and
the bottle size as `volume_ml` when the brand states it in ml or fl oz.
Parts sold "with threadlock" or "with glue" are not glues.

Paints (category `paint`) carry, as the brand states them: `paint_role`
(paint | clear: a clear coat | primer | thinner: also retarders |
cleaner | masking: tape, sheets and fluid for masking), `paint_type`
(polycarbonate: for clear bodies, sprayed on the inside | lacquer |
acrylic | enamel; for a thinner or cleaner, the paint it is made for),
`application` for paints, clear coats and primers (spray-can | airbrush:
ready to spray from an airbrush | brush | marker: a paint pen), or a list when
the brand names several (["airbrush", "brush"]), `finish` (gloss | flat |
semi-gloss | metallic | pearl | fluorescent | translucent | clear |
chrome | flake: glitter, lame or metal flake in the paint; only what the brand says, left out otherwise), `color` in plain
colour words ("white", "dark green", "purple/green"; the brand's own
colour name stays in `name`) and `volume_ml`, the can or bottle size.
`swatch` is an approximate colour as a lowercase hex value ("#e81c24"),
sampled from the middle of the colour chip on the manufacturer's own
colour chart. It is a guide, not a match: the chart is printed ink, and
screens and photos shift colours; metallic, pearl and fluorescent paints
are a flat sample of a chip that shines in real life.
Brushes and other painting tools are category `tool`. A kit whose
manual names a paint or a tool to use (Tamiya: "PS-1", "ITEM 74005")
lists it in `contains` with role `listed`, the manual as source and the
pages in the notes.

```toml
number = "86001"
name = "PS-1 White"
category = "paint"
paint_role = "paint"
paint_type = "polycarbonate"
application = "spray-can"
color = "white"
swatch = "#ffffff"
volume_ml = 100
```

`includes`: what a set holds, as parts or specs with a count, when the brand
lists the contents (a bearing set, a screw kit):

```toml
includes = [
  { spec = "spec/bearing/5x10x4", qty = 8, source = "doc/xray/..." },
  { part = "part/xray/940512", qty = 4 },
]
```

`includes_qty` (optional, part): `"unstated"` when the source lists what a set holds
but gives no count for the items, so the rows have no `qty`. The amount is unknown:
never derive it from the wording (a "plus one spare of each size" bearing kit does not
get qty 2). `includes_qty_note` (optional, only with `includes_qty`) quotes what the
source does say about the amounts ("plus one spare of each size"). The marker needs
`includes` and at least one row without `qty`; rows that do have a `qty` keep it, and
the kit's `pack_qty` is not set from rows. The site shows "unknown amount" for such a
row and the note once; audit "kit-includes-no-qty" does not count marked kits.

```toml
includes_qty = "unstated"
includes_qty_note = "plus one spare of each size"
includes = [{ spec = "spec/bearing/5x10x4" }, { spec = "spec/bearing/5x11x4" }]
```

`fits`: the kits a part is sold for, from the brand's own fitment data (option
parts catalogs, matching lists, product pages). Distinct from `contains`,
which says what comes in a release's box.

```toml
fits = [
  { kit = "kit/tamiya/dt-03", type = "direct", source = "doc/tamiya/option-parts-matching-list-2025-10" },
  { kit = "kit/tamiya/tt-02", type = "modification", source = "doc/tamiya/option-parts-matching-list-2025-10", notes = "Matching list comment #2" },
]
```

`type` is direct (bolt-on), replaces (replaces a stock part) or modification
(needs changes or extra parts; see notes). `cross_scale = true` (optional) marks a
row whose kit is of another scale than the part's own (its `scale`, else the one its
name states; 1.5 times or more apart: a 1/16 tyre on the 1/10 Savage XS) or than the
car its applies_to names ("1/24 All" on a 1/10 AMP) where the maker states that fit
itself; the row's `source` is that maker document and its notes may quote it. Without the
mark such a row is a data error (invariants fits-part-scale-contradicts-kit and
fits-scale-contradicts-kit). `family` is the less certain fit: the
part's name (or its applies_to) names the brand and one car family ("Arrma Kraton",
"Traxxas Slash") and no model of it, so the part fits every kit of that family that
shares its size (tools/link_car_kits.py --family). Only a part with no other fit gets
it, and the notes say which family was named; the site can show these as likely fits. A `replaces` row may name the stock
part it replaces, `replaces = "part/lc-racing/L6045"`; the site then shows the
upgrade on both parts.

A row may narrow the kit to the releases the maker lists the part for, with
`releases`: a per-car set (a bearing or screw kit sold for one car, such as
"Tamiya TT-02 2020 Ford GT Mk II (#58689) Screw Kit") fits that car, not
every car built on the chassis. Every id must be a release of the row's kit.
A row without `releases` fits every release of the kit.

One row per claim: rows that name the same kit with the same `releases` and `car` are one row. When
they list the part from two documents, the first row keeps its `source` and the other documents are
named in `notes` ("Also listed by doc/..."). Rows that differ in `type` or `replaces` stay apart.

```toml
fits = [
  { kit = "kit/tamiya/tt-02", releases = ["release/tamiya/58689"], type = "direct", source = "doc/rcscrewz/store", notes = "Listed for the Tamiya TT-02 2020 Ford GT Mk II (#58689)" },
]
```

When the maker lists the part for a car that is none of the kit's releases
(a car not in the data yet), the row says which car with `car`, the car as
the maker names it, in place of `releases`; the part then fits that car only,
not the other releases of the kit:

```toml
fits = [
  { kit = "kit/tamiya/tt-02", car = "Ferrari 458 Challenge XB", type = "direct", source = "doc/fast-eddy/store", notes = "Listed for the Ferrari 458 Challenge XB TT-02" },
]
```

A row with neither fits the whole kit: a set that names only the chassis
("Tamiya TT-02 Chassis Bearing Kit"). The site lists a per-car set on a
release page only when its row names that release or neither field; the
others go into one collapsed line of sets made for other cars of the kit.

tools/link_car_kits.py in hobbydex-tools sets both from the set's name: an
item number of a release first, then the car's name against the names of
the kit's releases (the XB and the kit of one car, and its colour editions,
all match; shop shorthand such as "Sub" or "Alpha Romeo" is read as the
maker). `car` is set only for the shops that sell a set per car (Fast
Eddy, RCScrewZ, Avid RC, Acer Racing ...) on kits sold under many bodies
(Tamiya's chassis, platforms such as the SCX24 or Fazer Mk2); elsewhere the
kit is the car.

`documents`: the part's own documents, such as a radio's user manual (a list of `doc/` ids). A part has no singular `source` field: the site does not read it, so tools/validate.py rejects it; the docs the part came from go in `documents`. Radios
and receivers also carry `channels`, `protocol` (AFHDS 3, ANT, DSMR), `protocols` (its protocol specs, see "Protocol specs") and
`weight_g`; their model code is the part number (FS-NB4+, so a number may
contain `+`).

`radio_unit` says what a radio part is: `transmitter` (the transmitter as the
maker lists it, with no receiver named as part of it), `receiver` (a
receiver, also an ESC or a car's control board with a receiver built in),
`set` (a transmitter sold with its receiver under one number) or `gyro` (a
steering gyro or gyro module, sold on its own or built into a receiver only
when the name says the receiver part is secondary; a receiver with a built-in
gyro stays `receiver`; a gyro mount, plate, case or cable is not a gyro and
has no `radio_unit`). On a transmitter or a set, `dimensions_mm` and
`weight_g` are the transmitter's; on a receiver they are the receiver's. A set lists its receiver in
`includes` when the receiver is a part of its own; when it is not, the
receiver's size and weight go in `notes` as "Receiver: 35 x 21 x 12 mm,
11 g". The field is left out where the maker does not make clear what the
part is. tools/validate.py checks the values and that the part is in
category radio, or esc for an ESC with a receiver.

### Spec fields

A category file (data/categories/<slug>.toml) may define the spec of its parts once, in `spec_fields`: one entry per
field with `field`, `label`, `type` and, where they apply, `unit`, `min`, `max`, `values` (the allowed values of an
enum), `labels` (how the site shows a value that is not shown as written: `labels = { lipo = "LiPo", liion = "Li-ion" }`), `at` (the field a figure is stated at, shown in its row: a servo's torque `at = "voltage"` reads "13.56 kg·cm at 8.4 V", and the field has no row of its own), `when` (the parts it applies to, as field = [values]: `{ radio_unit = ["receiver"] }`) and `cite`. The types:
`int`, `number`, `range` (a number, or `[min, max]` for a stated from-to), `numbers` (a list, such as selectable
settings), `bool`, `enum` (one of `values`), `enums` (a list of `values`), `parts` (a list of rows, each
`{ part = "part/..." }` for a model the data has or `{ name = "T16D" }` with the maker's model code for one it
has not, and an optional `note` with what the maker writes in brackets after the model: `{ name = "T8S", note = "BT" }`,
`{ part = "part/radiolink/RC4GS", note = "version with P.D AFTER 180101" }`), `string` and `dims`. A field with `cite = true` names the page
that states it in the part's `sources` table (`sources.range_m = "https://..."`); a field without it is stated by the
maker's page the part links, and is type-checked when its entry gives bounds (`min`, `max`); the others are older
fields with their own rules, listed so the spec is complete. tools/validate.py checks every part of the category against its
category's entries, and the site shows them as the part's spec table, in the category's order.

The maker's spec text is not copied into `notes` (owner, 2026-11-24): what a field holds is a field, and the rest is
on the maker's page, which the part links. A note may keep a short plain sentence a field cannot hold (where the record
comes from, the maker's statement of its status), never a spec list.

Chargers, servos, motors, ESCs, batteries, engines and wires define their spec the same way (data/categories/<slug>.toml),
and so do the categories whose parts the maker gives only a weight and size for (electronics, tools, gears, steering,
screws, chassis, wheels, drivetrain, hydraulics, tires: `weight_g` and `dimensions_mm`). New fields: a charger's
`discharge_current_a`, `discharge_power_w` and `balance_current_ma` (per cell or channel, as the maker states it), a
motor's `max_rpm`. hobbydex-tools tools/data/linkers/spec_text.toml reads them from the maker's spec text an importer
copied into `notes` ("Specifications: ...", "KO Propo specifications: ...", "TechSpec: ...") and then takes that text
out of the notes, with any clause that only repeats a field the part has ("Weight: 39.9 g"); the clauses that say
where the record comes from, its status, the shop's SKU or what comes in the box stay. A part with no maker page keeps
its text. The invariant `part-notes-spec-dump` (docs/invariants.md) keeps the notes free of them.

Radios (data/categories/radio.toml) define a transmitter's and a receiver's spec: `channels`, `protocol`,
`frequency_band` ("2.4GHz", "27MHz", ...), `range_m` (the control distance on the ground; a range in the air is not
read), `latency_ms` (the response latencies a transmitter offers, `[3, 4, 14]`), `model_memory`, `operating_v`
(`[min, max]` volts), `battery` (the cells or packs it takes: "18650", "AA", "AAA", "NiMH", "LiFe", "LiPo", "Li-ion")
with `battery_included`, `outputs` (a receiver's signal outputs, or on a transmitter the ones its system supports: PWM,
PPM, S.BUS, S.BUS2, i-BUS, i-BUS2, CRSF, SRXL2, XBUS), `gyro`, `telemetry` ("model-voltage", "rssi", ...),
`antenna` (built-in, single, dual) with `antenna_mm`, `compatible_receivers` on a transmitter or set and
`compatible_transmitters` on a receiver, `weight_g` and `dimensions_mm`. hobbydex-tools
tools/data/linkers/radio_specs.toml reads them from the maker's spec text the importers write and takes that text out
of the notes; the lists of compatible radios also from the part's own cached maker pages, and they only grow.

```toml
radio_unit = "set"
latency_ms = [3, 4, 14]
operating_v = [3.4, 4.2]
battery = ["18650"]
battery_included = true
compatible_receivers = [{ part = "part/radiolink/R8FG", note = "Standard" }, { name = "R16SM" }]

[sources]
latency_ms = "https://www.radiolink.com/comparison_of_surface_transmitters"
```

`gtin`: the product barcode (UPC-A, EAN-13 or another GTIN) as a string of
digits, as printed by the brand; the validator checks length and check digit.
Releases can carry a `gtin` too, the barcode on the kit's box.

`links`: pages about this part, release or kit elsewhere, as `{ site, url }`
(https only); the site shows them as buttons next to the web search.
A maker address in a language the maker also publishes in is the English page of the same item when that page is cached and is a real page (not a server error): the English address replaces the other-language one in `url` and `page`, and is added beside it in `links` (the other-language entry stays: links only grow). A `_source` field (`seen_by_source`, `announced_source`) keeps the page its date was read from, as captured (tools/link_language_variants.py in hobbydex-tools).
`kind = "press"` marks a news or press site's post about the release or part (Big Squid RC, Red RC, CompetitionX, Circus RC, LiveRC); see `announced`.
`kind = "dealer"` marks a retailer's or distributor's product page for this release or part, when the maker has none for it. It is a shop's page, never the maker's: the site shows it as "Dealer page: <host>", never as the product page. A release or part keeps a dealer link only when it has no maker product page (a maker link or a `product_page` document of the maker); a release has one, a part one per shop, each its own product page on the shop; tools/validate.py fails a release or part with a dealer link beside a maker link or product page. A shop's listing page that names several releases is a document of kind `catalog`, never a release's link.
`kind = "maker"` marks a page of the brand's own shop or site that is not its product page (the Tamiya USA spare page of an 8-digit Tamiya spare, `{ site = "Tamiya USA", url = "https://www.tamiyausa.com/shop/7-digit-spare-parts/...", kind = "maker" }`); the site shows it as a maker page. A part with a maker-kind link keeps its dealer links (user, 2026-10-24), and tools/validate.py counts only a link with no kind as the maker product link for the dealer rule.
`kind = "archive"` marks a Wayback Machine capture, `https://web.archive.org/web/<14-digit timestamp>/<original URL>`, of the maker's product page when that page is gone: the brand's own site is gone (a defunct maker such as Team Durango, or Hot Bodies' old hotbodiesonline.com pages for HB Racing parts the current site does not have), or the part's own page now answers 404 or 410. A part whose maker page is live links that page (no kind), never a capture of it. The site shows an archive link as "archived page".
`gone` (optional, `"YYYY-MM-DD"`) on a link: the day the page answered 404 or 410 on a recheck. The link is kept, not removed, so the record says where the page was; the site hides it, a maker product link marked gone no longer counts as the product page (the part may get a dealer or archive link), and tools/regression_check.py does not count marking a link gone as a regression. Set by tools/link_maker_pages.py in hobbydex-tools.
`kind = "fan-site"` marks a link to a fan or community site (such as
TamiyaBase): it is a courtesy link for readers, not a source for any value in
Hobbydex, and the site shows it apart from the brand's own pages.

```toml
links = [{ site = "TamiyaBase", url = "https://www.tamiyabase.com/parts/13934-10004255", kind = "fan-site" }]
```

`listed_as` (optional, a list of text strings): the exact forms a maker or a shop prints for this part when they are not part numbers: a store SKU with a space, slash or # ("STK-Bearing Set", "On/Off Switch", "#364-BK"), or a shop's own code ("RAR-RER01638"). `number` stays a valid part number (the cleaned form when the SKU has a space, slash or #). Each string is printable text with no line break; validate.py checks only that. The site search finds a part by these strings as it does by `number`. Set by tools/sources/sites/redcatracing-com.toml (store SKUs) and by an owner's statement in tools/sources/rules/redcat-owner-*.tsv (dated in notes). On a release it holds a dealer's own order number of a car whose maker numbers it otherwise or states no number (Kawada's "M2100" for CARTEN's M210), with the dealer's page as a link of kind `dealer`; it is never the release's `number`.

```toml
id = "part/redcat/STK-Bearing-Set"
number = "STK-Bearing-Set"
listed_as = ["STK-Bearing Set"]
```

`options` (optional, a list of tables): the dropdowns of the maker's shop page whose choices have no part number of their own (owner decision 2026-12-02): the part is one record and its choices are listed, never split into invented parts. Each table has `name`, the dropdown's title as the maker writes it (an obvious typo fixed: "Wheel Face Deisgn" is "Wheel Face Design"), and `choices`, two or more choices verbatim, none twice. A choice that has its own SKU is a part of its own, not an option. validate.py checks the shape. Set by the Wix store descriptor of The Stainless RC (tools/sources/sites/thestainlessrc-com.toml, the page's product options).

```toml
id = "part/stainless-rc/SRC-WHL-1.9"
number = "SRC-WHL-1.9"
options = [{ name = "Wheel Face Design", choices = ["Circles", "Flower", "Ladies"] }]
```

`numbers`: the part's other numbers, when one part is printed or sold under
more than one (Tamiya's 7-digit spare number, 8-digit SKU and X-number). One
part is one record: it is keyed by the number the part is sold under, and a
record written earlier under another of its numbers is folded in, its id kept
in `former_ids`. No number of a brand may be a second part's `number` or
`numbers` (validate.py checks). ARRMA: the manuals print the maker's number
AR + 6 digits; Horizon sells it as ARA + the same digits (ARA330550 is
AR330550), or, for older parts, under a store number such as ARAC9098 whose
page states the maker's number (AR330538) as "Manufacturer #".

```toml
id = "part/arrma/ARAC9098"
number = "ARAC9098"
name = "Front Shock Spring"
former_ids = ["part/arrma/AR330538"]
numbers = ["AR330538"]
```

Tamiya's 8-digit numbers: Tamiya's own German article list (article 309804392, tools/data/tamiya_article_codes.tsv in hobbydex-tools) decides the number a part is keyed by, 09804392. Older service cards print it as 9804392 and newer ones as 19804392: these forms are entries of `numbers`, never records of their own.

Renumber or revision (decided by the owner, 2026-11-09: "there is a difference between a part revision and a renumber"). A renumber is the same physical part under a new number: one record. Its current alternative numbers stay in `numbers` (the site: "also sold as"). A number the maker no longer uses goes in `former_numbers`. A revision is a changed part (material, design, "V2", "improved") whose old version may still exist or fit other cars: two records, each with its own facts and fits, and the newer one carries `supersedes`. Never merge a revision into one record, and never treat a printed old number as a revision without the maker's statement.

`former_numbers` (optional): the numbers the maker no longer uses for this same part, a list of part numbers. Evidence is required: the maker prints the number as this part's old number (Himoto's "Old NO.: 82909" beside the current number) or says it was renumbered. The maker's own older paper counts too when it prints the old number beside this part's words: a name, tooth count or size that agrees (Schumacher's "U229L (95t)" is U229, 95T Whisper Gear). A number is never joined by its likeness alone: U1300V is a carbon fibre suspension mount and U1300 axle grease, U1301W a tube of diff grease and U1301 a pot of diff lube, so each is a part of its own. Cite the maker page that states it in `sources.former_numbers` (https). The site shows "formerly 82909" after the part number, search finds the old number, and `/rc/parts/<brand>/<old>/` redirects to the part, as for `numbers`. validate.py refuses a former number that is the part's own number or one of its `numbers`, a number another part of the brand is sold under (a revision or a duplicate: report it), a retired id (data/retired.toml: a misread number is neither), a former id of another part, and a number listed twice.

```toml
id = "part/himoto/282018"
number = "282018"
former_numbers = ["82909"]
sources = { former_numbers = "https://himoto.example/manual/hi4192.pdf" }
```

`supersedes` on a part (the revision): the one part this one replaces, of the same brand, with the maker's statement cited in `sources.supersedes` (https). One predecessor per part, no cycles (validate.py). The old part keeps its own facts and fits. Parts that predate this rule and have no source are listed in data/legacy-part-supersedes.toml until their source is found or they are reviewed as renumbers.

`rebrand_of`: the part this one is the same product as under another brand
(a radio HobbyKing sold as Turnigy), with a `source` or `notes`. Recorded once,
on the rebranded part; the site shows it from both sides.

```toml
rebrand_of = [{ part = "part/flysky/FS-GT5", source = "doc/community/2026-10-10-turnigy-gt5-is-flysky-gt5" }]
```

`name_de`: the brand's German name, kept when `name` is an English translation of it (ScaleART kit names, translated with a fixed glossary).

`name_ja`: the brand's Japanese name, kept when the English `name` is a
translation (Yokomo, ABC Hobby, Wrap-Up Next, EXceed and O.S. Engines publish Japanese-only names;
tools/translate_ja.py gives them the English name, with a note).

`name_fr`: the brand's French name, kept when the English `name` is a
translation (T2M and Hobbytech publish French-only names; tools/translate_fr.py
gives them the English name from tools/data/translate_fr_names.tsv, with a note).

`related`: other parts of the same brand this part goes with, as the brand's
name or page says: `[{ part, relation }]` with relation requires (needs the
other part: Tekno "requires TKR9057B"), fits (made to fit that part: Corally
"fits part C-00180-022"), use-with, for (an accessory made for it: HUDY
"Ejector for 106000"), replaces, same-part (the same part under two item numbers or names, as Traxxas lists some colours twice: 6855-RED and 6855R; recorded once, the site shows it from both sides) or same-colour (a paint the brand's own colour
matching list gives as the same colour in another range, though the shade
may differ slightly: Tamiya LP-1 Black, X-1 Black and TS-14 Black; recorded
on each of the paints). Others are recorded on the citing part; the site
shows it from both sides. tools/link_part_refs.py reads them from names.
An aftermarket part (GPM, Hot Racing, RPM, Treal ...) that its maker page says replaces an original ("Replaces Traxxas stock TRA6832", "replaces stock ARRMA #AR330543", GPM "Manual number: 8550" under a name that says Traxxas) carries `replaces` to that part of the original's brand, so `related` may point across brands for this relation. The original's brand must be named next to the number and the number must be a part of that brand.
A wheel nut that states its hex (17, 23 or 24 mm) is `use-with` each wheel hex or axle of the same brand that shares a release with it and, where both state a size, the same size; the row sits on the nut only, and the site shows "Used with" on the other part.

`supersedes`: the part this one replaces, when the brand has replaced it with
an upgraded version (`supersedes = "part/team-corally/C-00180-194"` on
C-00180-714). The site shows it on both parts.

`status` (optional): `discontinued` or `available`, the same words a release uses for being out of production. Set only where the maker or a shop states it: a note such as "Discontinued: ..." or "Listed in KO Propo's Discontinued Products Table", the store's DISC.. marker, a Kyosho product page filed under discontinued or with a discontinued buy box, or a name carrying "(Discontinued)", or a Horizon Hobby product page whose newest cached copy states availability Discontinued (tools/link_horizon_status.py; a page never clears a stored discontinued). Left out when not stated; age never decides it. tools/link_part_status.py sets it from those statements and reruns after the importers. A successor the maker names in the discontinued part's notes carries `supersedes` back to the old part, unless two old parts name it.

### Required facts

data/required-facts.toml lists, per part category, the facts every part of it should carry: a servo its torque,
speed, rated voltage, voltage range and size spec; a motor brushed or brushless, kV or turns, can size and (brushless)
sensored; a battery chemistry, cells, capacity, C rating and connector; an ESC current, cell range and battery
connector; a tyre rim size and compound; a wheel rim size, hex and offset; a pinion teeth, pitch and bore; a spur gear
teeth and pitch; a bearing its size spec; a complete shock its length. Each fact is one or more fields of the part (or
of a spec it is `equivalent_to`), or a link to a spec of a kind. Parts that are accessories of the category (a servo
case, a motor rotor: the file's `exclude_name`) carry none; a servo sold with its horn or mount is the item itself
(`include_name`).

`unstated` (optional, part) records a required fact the part's source does not state: a table of fact id to the https
page or the doc id that was read (an http page only on the part's brand's own website when the brand is
`website_http_only`), `unstated = { torque = "https://maker.example/servo-1", speed = "https://maker.example/servo-1" }`.
Importers set it when the page they read gives no value (tools/required_facts.py `mark_unstated(part, page, ...)`, or
the descriptor's `[required_facts]` in hobbydex-tools). It names only facts of the part's category (required-fact-unstated-valid);
whoever fills a fact, or takes the part out of the fact's scope (a shock part that is no longer a complete shock has
no length to state), drops its marker (`drop_stale`; a stale one is reported as required-fact-unstated-stale).

`unchecked` (optional, part) records a required fact a part lacks whose page nobody has looked at for it yet: the same
table of fact id to the part's own page, `unchecked = { offset = "https://maker.example/wheel-1" }`. The refresh's
required-facts net in hobbydex-tools writes it (`mark_unchecked`) for a fact a run left without value or marker, so the
refresh stays green without claiming the page states nothing. The facts-on-pages sweep still looks the fact up on the
page: a value there is an importer gap to fix (a fact-unmapped item); a page read for the category that gives no value
turns the marker into `unstated` with the same page (`confirm_unstated`, applied by the next refresh of the brand), and
so does an importer that reads the page and marks the fact (`mark_unstated`). A fact is never in both tables
(required-fact-unstated-valid); a filled fact drops it like an `unstated` one.

`pack-count` is the one marker that is not a category's required fact: a hardware part (bearing, screw, washer, nut,
pin, ...) without `pack_qty` or `includes` whose own page, read for the count, gives none:
`unstated = { pack-count = "https://maker.example/bearing-1" }`. Audit "hw-pack-count-unstated" counts it instead of
"hw-no-pack-count". A `pack_qty` drops it.

The last step of the daily derive in hobbydex-tools (tools/mark_unstated_facts.py) writes the markers the facts-on-pages
sweep found: the part's own page is cached and neither it nor the part's name mentions the fact.

The invariants count, per category and fact, the parts that lack the fact and have neither marker (docs/invariants.md);
a change may only lower those counts.

## spec

A generic, brand-independent specification. Category-specific fields; for
screws: `thread`, `length_mm`, `head` (countersunk | socket-cap | button |
pan | flanged-socket-cap | flanged-button | flanged-pan | low-head | set | truss | hex (a hexagon head, with no socket: Tamiya's hex head screws, whose drive is jis); the brand names each code in [brand-hardware-names.md](brand-hardware-names.md)), `drive` (hex | torx | phillips | jis | slot; jis is the JIS B 1012 cross recess Tamiya uses, which takes a JIS driver, not a Phillips one), `standards`. No material:
the same geometry exists in many materials.

Inch screws (UNC and UNF threads, as the makers name them: "4-40", "2-56", "5-40", "8-32", "10-32") have `thread` as written ("4-40"), `thread_standard` ("UNC" or "UNF") and `length_in`, the length in inches as a reduced fraction in the form the names use ("1/2", "1 1/4", "2"). A decimal name ("1.25", ".625") is written as the same fraction. An inch spec has no `length_mm` and no metric conversion. `head` and `drive` are as for metric screws. Id: `spec/screw/unc-4-40x1-2in-button-hex` (standard, thread, then the length: "1-2in", "1_1-4in" for 1 1/4, "2in"), with `-tapping` for a self-tapping screw. A screw spec with `length_in` gets no drawing. tools/validate.py checks these (inch_screw_problems); tools/link_screw_specs.py writes them.

```toml
id = "spec/screw/unc-4-40x1-2in-button-hex"
category = "screw"
name = "4-40 UNC x 1/2 in button head screw, hex socket"
thread = "4-40"
thread_standard = "UNC"
length_in = "1/2"
head = "button"
drive = "hex"
```

```toml
id = "spec/screw/m3x10-countersunk-hex"
category = "screw"
name = "M3x10 countersunk screw, hex socket"
thread = "M3"
length_mm = 10
head = "countersunk"
drive = "hex"
standards = ["ISO 10642", "DIN 7991"]
```

Bearings: `type` (radial-ball | flanged | thrust), `bore_mm`, `outer_mm`, `width_mm`
and, for standard sizes, the ISO `designation` (MR105, 6700; flanged MF105,
F685). Ids are `spec/bearing/<bore>x<outer>x<width>`, flanged bearings
`spec/bearing/flanged-...`, thrust bearings `spec/bearing/thrust-...`. A
flanged bearing has a collar on its outer ring, so it does not replace a
plain one of the same size (and the other way round).

```toml
id = "spec/bearing/5x10x4"
category = "bearing"
name = "5x10x4mm ball bearing (MR105)"
type = "radial-ball"
bore_mm = 5
outer_mm = 10
width_mm = 4
designation = "MR105"
```

Inch bearings take the maker's R series (R168 for 1/4x3/8x1/8 in) when all three
sizes match it exactly; a size written in rounded millimetres is folded into the
exact spec (former_ids). A flanged bearing takes the flanged designation of its
series (MF105, F6700, FR168 for inch) only when a maker table confirms it.

A flanged bearing may give its collar: `flange_mm` (flange outer diameter, larger
than `outer_mm`), `flange_width_mm` (flange thickness) and `flange_source`, the
URL of the maker's catalogue page the figures come from. A size missing from the
catalogue gets none of the three.


Oils: `base` (silicone) and `viscosity_cst`; id `spec/oil/silicone-350cst`.

Pinions: the meshing geometry, `teeth` and either `pitch_dp` (diametral
pitch, 48) or `module` (0.5, 1); id `spec/pinion/48dp-20t` or
`spec/pinion/mod0.5-20t`. The bore is on the part (`bore_mm`), with the
material, because one geometry is sold for several shaft sizes and brands
often leave the bore out.

Ring and pinion specs: the two gears of a differential or axle set, one spec
per gear. `type` is `ring` or `pinion`, `teeth` the tooth count (5 to 100),
and `pitch_dp` (32, 48 or 64) or `module` only where the name or page states
it; id `spec/ring-pinion/ring-39t` or `spec/ring-pinion/pinion-13t`, with
`-32dp` or `-mod1` appended when a pitch is stated. A set named with both
tooth counts ("Ring and Pinion Set, 37T/15T", "Ring Gear 39T & Pinion 14T")
lists both in `includes`, qty 1 each, via tools/link_ring_pinion_specs.py in
hobbydex-tools. The counts come only from the name, a maker page or a manual: a role-labelled count
gives that gear, two unlabelled counts give the larger to the ring. A set with
no stated counts, or one count, gets no rows. These are bevel, helical and hypoid
differential gears, not motor pinions (those are Pinions above).

Spur gears carry `teeth` and either `pitch_dp` or `module` on the part
itself, read from the name. They get no generic spec: spurs of one
pitch and tooth count mesh the same pinions but mount differently.

`teeth` (an integer from 5 to 300) is the tooth count a part's name or page states, on spur gears and pinions (above), on pulleys (`19T pulley`) and on servo horns when the count is a tooth count. A servo horn's "25T" is usually its spline, which is `spline_teeth` (see Servos), so a horn names no `teeth` unless its maker gives a tooth count apart from the spline. A name with several counts (`13 to 35 teeth`, `72T/76T`) gets none.

`weight_g` (a number of grams above 0 and up to 50000, such as `69` or `4.2`) is set on any part whose source states its weight: "Weight 70g", "70 g", "(70g)", "Gewicht: 70 g", "Poids : 70 g". A weight the source gives in ounces is converted and rounded to whole grams. A figure that is a capacity or a load is never a weight: "70kg servo" is torque, "holds 5 kg" is a load. Parts of any category carry it; the radio, battery, servo, motor, ESC and engine sections above say what else their weight means.

Chargers are parts with category charger and, when stated, `power_w`.
A charger also carries, only where the maker states it (page, manual or the part name for the mains plug):

```toml
charges = ["lipo", "lihv", "life", "liion", "nimh", "nicd", "pb"]   # chemistries it charges; also "nizn"
lipo_cells = [1, 6]            # LiPo/LiHV/LiFe/Li-ion cells; nimh_cells = [1, 15] for NiMH/NiCd
power_ac_w = 100               # charge power from the mains; power_dc_w from the DC input; power_w keeps the single figure
power_dc_w = 200
charge_current_a = 10          # maximum charge current
channels = 2                   # outputs that charge at the same time
ac_input_v = [100, 240]        # mains range; dc_input_v = [11, 18]
mains_plug = "EU"              # EU | UK | US | AU
mains_plug_basis = "name"      # "maker" (page or manual) or "name" (the part name says "(EU)")
dc_input_connector = "XT60"    # plug name as in `connector` of batteries (validate.py PLUG_SPEC)
output_connector = ["XT60", "Deans"]   # plugs of the charge leads or sockets, same names
balance_ports = ["JST-XH"]     # JST-XH | JST-EH | XHP | TP | FP | EHR | Hyperion
charger_source = "doc/skyrc/sk-100008-manual"   # doc id or the maker's page URL the values come from
```

`charger_source` is required with any of these (except a lone `mains_plug` with basis "name"). A mains plug is
written only when the page, manual or name states it; a "(EU)" in the name is the plug, never a guess from the
maker's country. A DC input that is a barrel jack or a socket without a connector spec gets `dc_input_v` only.
tools/link_charger_specs.py reads the values; tools/validate.py checks them.

Batteries: the electrical group, `chemistry` (lipo | lihv | life | nimh | nicd | liion),
`cells`, `capacity_mah` and `nominal_v`; id `spec/battery/lipo-2s-5000mah`.
The part's own `voltage` is the nominal volts its name or maker page states (7.4 for
"7.4V"), set by tools/name_fields.py; the spec's `nominal_v` is what a spec row is matched on.
Maker spec dumps in notes ("Battery Type Li-Po; Cells 2; ...", "Li-Ion pack, 7.4V") are read into
these fields when the part is written, and the note keeps only what no field takes.
Whether a pack fits a car depends on the part's `c_rating`, `case` (hard |
soft | shorty), `dimensions_mm` ([length, width, height]), `weight_g` and
`connector` (XT60, EC5, Deans, ...), so those stay on the part.
`c_rating` is the continuous discharge rating; a pack named with two ("120C/60C",
"30/60C") takes the lower one, the other is the burst rating.
`balance_connector` is the balance lead, in the same plug vocabulary as
`connector` ("JST-XH" only, for now): the maker states it, and no cell count
alone sets it. Its pin count follows from `cells` (pins = cells + 1), so the
site links a pack with `cells = 3` and `balance_connector = "JST-XH"` to
`spec/connector/jst-xh-4`. A pack that states another balance plug (EHR, TP,
Hyperion) takes no value until a spec for it exists. A Traxxas iD pack takes
none either: its balance runs through the iD main plug, and no balance value
names that plug (user, 2026-10-24).
NiMH and Li-Ion packs have none (a maker's own statement of a lead still counts).
`balance_connector` is the battery's secondary plug, not its main `connector`
(the power plug): the site shows the two as separate rows, and a connector spec
lists a battery under its balance section, never as its main plug.
`balance_connector_basis` says where the value comes from: `"maker"` when the
maker's text names JST-XH, `"convention"` when nothing is stated and the pack is
a LiPo, LiHV or LiFe of 2S to 8S (the usual balance lead; the site says it is not
stated by the maker). Set by `tools/link_part_connectors.py --category battery
--balance`, which never changes a maker value and recomputes a convention value on every run (a maker statement of JST-XH relabels it "maker"; another plug or an exclusion clears it); a pack whose maker or name states
another balance system (EHR, G-Tech, TP, Hyperion, XHP), a Traxxas iD pack (its own page claims the iD plug and sells no iD charging port for it), a Spektrum
Smart pack, a 1S pack, a pack without `chemistry` or `cells`, and NiMH packs get
none. `chemistry` is set from the name when the name states it (LiPo, LiHV, LiFe, NiMH; tools/name_fields.py), so a pack without a stated chemistry gets none.

```toml
name = "1100mAh 3S 60C 11.4V(HV) Lipo Battery | XT30 Plug"
equivalent_to = [{ spec = "spec/battery/lihv-3s-1100mah", match = "functional" }]
c_rating = 60
connector = "XT30"
dimensions_mm = [61, 26, 21]
weight_g = 69
```

Servos: `size_class` (micro | mini | midi | standard | low-profile | jumbo |
wing) and `spline_teeth`; id `spec/servo/standard-25t`. Two servos of one
spec can still differ in case size and mounting holes, so the part keeps
`dimensions_mm`, `weight_g`, `torque_kgcm` and `speed_s` (seconds per 60
degrees) at `voltage`, `voltage_range`, `gear_material`, `motor` (brushless |
coreless | cored), `connector` and `rotation_deg` (the throw, when the brand states it).

A servo's size spec row says why it was linked: `basis = "maker"` when the
maker's page states the size class (Horizon's "Servo Size Category", with its
"Spline Count"), `basis = "dimensions"` when the case `dimensions_mm` fall in one
size range and the name or the maker's page states the spline. Both are match
"close" with the maker page's document as `source` where the page stated it.
A servo whose case fits no range, or that states no spline, is not linked
(the data invariant servo-no-size-spec counts them); nor is one whose maker
class contradicts its case (Horizon's "Standard" for a 59.5 x 39 mm case),
except a "Standard" case 30 mm tall or less, a low-profile one on the same
footprint, which takes the maker's class. A side of 90 mm or more is a
package size, not a case (servo-case-oversize).

`performance` lists the torque and speed the maker states at each voltage, one
row per voltage in ascending order:

```toml
torque_kgcm = 7.2
voltage = 6
speed_s = 0.11
performance = [
  { voltage = 6, torque_kgcm = 7.2, torque_ozin = 100, speed_s = 0.11, source = "doc/spektrum/product-pages-horizonhobby-com" },
  { voltage = 7.4, torque_kgcm = 8.6, torque_ozin = 120, speed_s = 0.1, source = "doc/spektrum/product-pages-horizonhobby-com" },
  { voltage = 8.4, torque_kgcm = 9.3, source = "doc/spektrum/product-pages-horizonhobby-com" },
]
```

A row has `voltage` (3 to 30), at least one of `torque_kgcm` (kg-cm) and
`speed_s` (seconds per 60 degrees), and `source` (the document that states
them). `torque_ozin` is the figure as stated when the maker gives oz-in; when
the maker gives only oz-in, `torque_kgcm` is converted exactly (1 oz-in =
0.0720077887 kg-cm, rounded to 2 decimals). Dynamic, peak and holding torque
are not stall torque and are not rows.

The top-level `torque_kgcm`, `speed_s` and `voltage` are the servo's headline
figures, shown in lists and comparisons: one row of `performance`. Which row is
the first source's: an importer that fixed `voltage` keeps it (Horizon's first
stated voltage, Savox's and Hitec's highest), and a servo that had none takes
the highest voltage the maker gives both figures for. A headline at `voltage`
agrees with the row at that voltage (a torque converted from oz-in may be
rounded to one decimal); tools/validate.py checks it. Set by
tools/link_servo_pages.py in hobbydex-tools, which never changes a stated value.
Bearings and PWM: `bearings` (an int count of 1 to 10, when the maker states one: "2 ball bearings" and "dual bearings" both give 2),
`bearing_kind` ("ball" | "bushing", when the maker names it; it can be set without a count), `dead_band_us` (whole microseconds)
and `frequency_hz` (the PWM rate in hz: one figure, or `[low, high]` when the maker gives a range; a figure the maker gives only as
an upper limit is recorded as that figure). Each is set only from the maker's own statement; a field the maker does not state is left out.

Motors: the can and the shaft, which decide whether a motor drops into a
motor mount and takes the pinion: `motor_type` (brushed | brushless), `can`
(the industry's size name, a string), `diameter_mm` and `length_mm` (the can
rounded to whole millimetres) and `shaft_mm`; id
`spec/motor/<motor_type>-<can>-<shaft>mm`. Brushless cans are named
diameter then length, `3652` for 36 x 52 mm; the brand's own can number is
used when its name has one that fits the dimensions (QuicRun 3650SD at 36 x
52.8 mm is a 3650), otherwise the measured O.D. and length are rounded to
whole millimetres (35.8 x 51.5 mm is a 3652). Brushed motors keep their can
class from the name (540, 555) and have no `diameter_mm` or `length_mm` on
the spec.

```toml
id = "spec/motor/brushless-3652-3.175mm"
category = "motor"
name = "Brushless motor, 3652 can, 3.175 mm shaft"
motor_type = "brushless"
can = "3652"
diameter_mm = 36
length_mm = 52
shaft_mm = 3.175
```

The motor part keeps what differs between motors of one can: `kv`, `turns`
(13.5 for a 13.5T stock motor; with `winds` the number of parallel wires of each turn, 2 for LRP's "10x2T"), `lipo_cells` ([min, max] LiPo cells, also on
ESCs), the measured `diameter_mm`, `length_mm` and `shaft_mm`, and
`weight_g`, and `sensored` (true for a brushless motor with Hall sensors,
false for a sensorless one, as the maker states; a brushed motor has no
sensors and carries no field). Bearing sizes go in `notes` (a motor is not
a set, so no `includes`).

`motor_type` is set by tools/link_esc_props.py, for motors and ESCs alike, from the first source that gives one
clear answer: the name and notes (and a maker model code, such as Hobbywing's "BL", which is brushless), the part's
own manuals (text layer, else OCR), the brand's own product page (dealer pages are never read), and last the
`sensored` field, which implies brushless. Turns and kV never decide it.

`mount_holes` gives the motor's mounting holes on its shaft end, as the
maker states them: a list of hole patterns, each
`{ thread = "M3", count = 2, circle_mm = 25 }`. `circle_mm` is the
centre-to-centre distance of opposite holes, which is the bolt-circle
diameter when there are more than two; `count` is 2, 3, 4, 6, 8 or 12,
spaced evenly on that circle, and is left out when the maker gives the
thread and spacing but not how many holes (Tekin's "M3 @ 25.4mm"): the
site then draws the pattern dotted. A motor with two sets of holes (two at 25 mm and
two at 30 mm) lists both. Set it only from the maker's own drawing or
specification, never from the can size.

```toml
name = "XeRun V10 G5 13.5T"
kv = 4050
turns = 13.5
lipo_cells = [1, 3]
diameter_mm = 35.8
length_mm = 51.5
shaft_mm = 3.175
weight_g = 138
mount_holes = [{ thread = "M3", count = 2, circle_mm = 25 }]
notes = "Bearings (Hobbywing's specifications): front 4x9x4, rear 3x8x4"
equivalent_to = [{ spec = "spec/motor/brushless-3652-3.175mm", match = "functional", notes = "Derived from Hobbywing's dimensions (...)" }]
```

Motor heat sinks and motor fan mounts that clamp on the can fit any brand's
motor of that diameter: `motor_can_mm` gives the can diameter they take (36
for a 540 or 550 can and 36 mm brushless motors, 28 for 380, 42 for a 1/8
4268 or 4274, 40 for 4074, 56 ...). Set it only from the maker's own
wording, in the name, the product page or its spec table ("for 540 motors",
"Dia 42mm", "fits 36mm motors", "Motor Heatsink 4074"): "540" or "550" is
36, "380" is 28, a can number is its diameter (4074 is 40) and a stated mm
wins. Never from the car it comes with; a fan size ("30x30mm") or a heat
sink's height is not a can size. Heat sinks made for one car or motor
("TT-02 Aluminum Motor Heat Sink") and motor plates with fins fit through
`fits` and carry no `motor_can_mm`. Category cooling (or chassis for a
fan mount), set by tools/link_heatsinks.py in hobbydex-tools.

```toml
name = "Alu Dual Motor Fan Mount Dia 42mm (2x30mm / 2x40mm)"
category = "chassis"
motor_can_mm = 42
```

ESCs are parts with category esc and, when stated, `current_a` and
`peak_current_a` (continuous and burst amps), `lipo_cells`, `dimensions_mm`,
`weight_g` and `sensored` (true when the ESC has a sensor port and runs
sensored motors, false when it is sensorless only). A motor and ESC combo lists its components with `includes`. A combo or a 2-in-1 unit is one part that carries the facts of both halves where its maker states them (a set filed as `esc` takes the motor's `kv`, a unit filed as `motor` the ESC's `current_a` and `lipo_cells`); the required facts it is judged on are those of the category it is filed under (most combos are `esc`).

ESC properties, all set only from the maker's own wording in the name or notes
(tools/link_esc_props.py fills them; a value a part already has is never
changed): `motor_type` (brushed | brushless | both, when the maker names
both, "Brushed/Brushless"; the sources are as for motors, above, and `sensored`
implies brushless); `bec_v` (the BEC output voltage: one figure, or a
list of two or more when the maker says it is switchable, "6.0/7.4 V
switchable" gives [6.0, 7.4]; a range such as "6.0-7.4 V" is not a list and
is left out); `bec_a` (the BEC's continuous current in A, "BEC 6V/3A" gives
3, "500 mA" gives 0.5); `motor_limit_t` (the lowest
motor turns the maker allows, "Motor limit 20T" gives 20, a limit that
depends on the cell count or a class of turns is left out) and
`motor_limit_kv` (an int kV limit the maker states without a cell count);
`nimh_cells` ([min, max] NiMH cells, like `lipo_cells`); `programming` (a
list of how the ESC is set up: card (program card), box (program box), app,
bluetooth, wifi, buttons, transmitter); and `resistance_mohm` (the internal
resistance in milliohms, "resistance 0.0014 ohm" gives 1.4). All are
ESC-only (category esc), except on a 2-in-1 motor (category motor, with its ESC built in: the Furitek UNITY, Spektrum Firma units), which keeps the ESC fields the maker states. Example:

```toml
name = "Viper Auto Sport 20, speed controller, waterproof"
category = "esc"
motor_type = "brushed"
bec_a = 1.5
waterproof = true
motor_limit_t = 20
nimh_cells = [4, 8]
```

`waterproof` (true when the maker says waterproof, false only for an explicit
"not waterproof") is set from the maker's wording on esc, motor, servo and
radio parts (receivers included), in the name, the notes or a spec table
row; an IP rating goes in `notes`, not in the field. Partly waterproof
("Partially WP") is left out.

`motor_connector` is the plug on an ESC's motor wires, or on a motor's
leads, in the same plug vocabulary as `connector` (bullets: "3.5mm bullet",
"4mm bullet" ...; the spec is spec/connector/bullet-<mm>mm). It is set on esc
and motor parts only, from the maker's spec table. A plug the maker names
that has no spec (6.5 mm bullets) takes no value.

`receiver_connector` is the servo plug on the lead that goes to the receiver
(the throttle lead of an ESC, the lead of a light controller): "JR", "Futaba"
or "JR/Futaba" (one plug sold for both radios), the servo plug names `connector`
uses, mapped to spec/connector/servo-jr and servo-futaba. It is set on esc and
light parts only, from the maker's wording on that lead ("the receiver lead is
the JR type"). The maker's programming cables (JR plugs at both ends), USB and
program-box interfaces, transmitters, telemetry and sensor leads are not the
receiver lead; a plug the maker does not name gives no value. tools/validate.py
checks the name and its spec.

`scales` (a list of scales, ["1/10", "1/12"]) is the vehicle scales the maker
designates an electronic part for ("Scale 1/16th, 1/18th" in the spec table,
or "Applications: 1/10 touring, 1/12 ..."). It is set on esc, motor, servo and
battery parts only, from the maker's wording. The single `scale` on other
parts keeps its meaning and is not converted to a list: `scale` is the one
scale a part is for, `scales` the list a maker names for an electronic part.

Engines (nitro and gas) are parts with category engine-fuel. A complete
engine carries, when the maker states them: `displacement_cc`,
`engine_class` (the class the maker names, ".12", ".21", ".28", as a string;
or the stated cubic inches cut to two decimals, 0.213 cu.in is ".21"; never
worked out from cc alone), `bore_mm` and `stroke_mm`, `output_hp` (in hp:
the stated hp, or stated PS converted at 1 PS = 0.98632 hp, rounded to
0.01) at `output_rpm` (the rpm the output is stated at), `rpm_range`
([min, max], the practical rpm range), `fuel` (nitro: glow fuel, for glow
plug engines | gasoline: petrol two-strokes of large scale cars) and
`weight_g`. Engine parts, exhausts and clutches in the same category carry
none of these. tools/link_engine_specs.py fills them from
the maker's product pages and the importers' notes.

```toml
name = "O.S.SPEED R2106"
category = "engine-fuel"
weight_g = 345
displacement_cc = 3.49
engine_class = ".21"
bore_mm = 16.08
stroke_mm = 17.2
output_hp = 2.76
output_rpm = 35000
rpm_range = [4000, 45000]
```

"Which kits use this screw" is derived: release -> contains -> part ->
equivalent_to -> spec. Specs are never linked from a release directly.

Bodies carry, when the brand states them, `wheelbase_mm` (the wheelbase
the body is made for, Killerbody's "Long Wheelbase: 313 mm"), the track it
is made for (`track_mm`, or `track_front_mm` and `track_rear_mm`) and
`width_mm` (the body's width), with `scale`. The wheelbase and tracks take the
forms of a kit's dimensions (a number, a range `{ min, max }` or a list of
`{ mm, label }` options). The site lists, on a kit, the bodies whose wheelbase
matches the kit's (equal, or inside the stated range) and whose width or track
agrees where both state one. The chassis a body is made for
go into `fits` like any other part.

`chassis_source` (optional, a document id) on a body whose `scale` differs from the scale of the kit it fits: the maker's own
document names the chassis the body is made for (Tamiya's race truck bodies, 1/14, "can be used with TT-01 Type-E and TT-02 chassis",
doc/tamiya/spb-51606-manual). tools/check_body_scale.py leaves such a body out of its scale rows.

`width_mm` on a body is the body width; touring and on-road bodies are sold
by width class (190, 195, 200 mm), which is the number the name states
("Touring Car Body 190mm", "(200mm)"). A number marked as wheelbase (WB,
"260mm WB") is `wheelbase_mm`, never the width. `width_basis` (name | page
| manual | flyer | owner) says where a width came from when it was read from the
name; older widths have none.

Shells (category `body` and `wing`; `body-accessory` when the part is itself
a cut or lexan sheet) carry `thickness_mm`: the thickness of the polycarbonate
(lexan) in millimetres, 0.1 to 5, as the maker states it ("0.7mm", "Light
weight 0.5mm", "Polycarbonate 0.8 mm thick"). `thickness_basis` is `name`
(the part's name states it), `page` (the maker's product page, also when
the notes quote it), `manual`, `flyer` (the maker's printed flyer for the
item, as an owner's copy) or `owner`. Never read from a variant suffix
alone ("-07").

```toml
name = "1/10 Jeep Gladiator Rubicon Hard Body Kit"
category = "body"
scale = "1/10"
wheelbase_mm = 313
width_mm = 193
thickness_mm = 0.8
thickness_basis = "page"
```

Parts fixed to or holding a body (mirrors, door locks, body posts and
mounts, clips, pins, magnets, savers, light buckets without LEDs, grilles,
interiors, roof and bed racks, wipers, handles, antennas) are category
`body-accessory`, not `body`: the body category lists only shells. They
carry no body fields (`wheelbase_mm`, `width_mm`, `depicts`).

Tyres carry, when the brand states them: `compound` (the brand's name for
it, "Super Soft Long Wear"), `scale` ("1/8"), `vehicle` (buggy | truggy |
short-course | stadium-truck), `position` (front | rear | front-rear |
front-2wd | front-4wd), `wheel_size` (the rim diameter as written,
`2.2"`, `2.2"/3.0"`), `insert` (closed-cell; included: the tyre comes with
its insert, "w/Inserts", Kyosho's "with Inner", type not stated) and `mounting` (unmounted:
tyres and inserts only | wheels-included: wheels in the box, to be mounted |
pre-mounted | pre-mounted-not-glued) and `hardness` (the rubber or foam
hardness in Shore A, a whole number from 5 to 100) with `hardness_source`
(the https URL of the page that states it, required with it). `hardness` is
filled only from a stated shore figure ("32Sh", "35 shore"; "28deg" where the
brand's own texts say shore, Sweep), never from compound words (soft, hard) and
never from a list of figures or a figure that belongs to another item; a
degree sign alone (Kyosho, Atomic RC) is not stored. A tyre on a wheel links to
the wheel hex spec like a wheel.

Shock springs carry, when the name states them: `rate` (the brand's word
with its step: soft | medium | hard, "super soft", "2x hard", "xx-hard",
"medium soft"; none when the name lists several), `rate_n_mm` (XRAY's C=0.86),
`rate_lb_in` (3.95 lb), `wire_mm` and `free_length_mm` (a number, or a range
as written, "75-77"). A bare 12, 13 or 14 mm is the bore of the shock
the spring is for and is not stored. Rates are kept as stated, never
converted. A brand's series of springs that differ only in those values
shares a `range`
("team-corally/shock-spring-free-rate-wire-c-00180-springs"), set by
tools/link_spring_props.py.

Wheels carry the same `scale`, `vehicle`, `position` and `wheel_size`, and
when stated `beadlock` (true), `offset_mm` (as written, +2 or -0.75) and
`width_mm`, and `color` as named ("black/blue": a black wheel with blue
beadlock rings); a pre-mounted tyre carries its wheel's colour as
`wheel_color`. `vehicle` also takes monster, crawler, touring, on-road,
drift, rally, formula and pan-car. Short course wheels and tyres are
`2.2"/3.0"`. tools/link_wheel_props.py fills these from names; values an
importer read from the manufacturer's specs win.

```toml
name = "Reverb 1/8 Buggy Pre-Mounted Tires (White) (Super Soft - Long Wear) w/EVO Wheels"
compound = "Super Soft Long Wear"
scale = "1/8"
vehicle = "buggy"
position = "front-rear"
mounting = "pre-mounted"
```

### Pin specs

`spec/pin/<d>x<L>` (category "pin", `diameter_mm`, `length_mm`) is a plain
parallel pin, with standards ISO 2338 and ISO 8734 when the size is in
their tables (RC makers also use odd lengths such as 2x9.8): drive-shaft cross pins,
wheel hex drive pins, diff pins. Parts link with match "functional" (size
from the name; hardness and tolerance seldom stated). Hinge, pivot, body,
king, roll and spring pins and grooved pins get no pin spec.

Screw pins (a smooth pin with a head, hex socket or cross, and only a short
thread right under the head; the rest of the shank is smooth, as on a hinge
pin that screws in) use `spec/pin/<d>x<L>-screw` with `type = "screw"`,
`diameter_mm`, `length_mm` and `thread`, e.g. `spec/pin/3x25-screw` ("M3").
`thread` is the metric size of the diameter (M3 for 3 mm) for 2, 2.5, 3, 4, 5
and 6 mm pins, or the size the name states; other diameters get no thread.
Parts link with match "functional" from the size in their name, and only
when the name gives one size: sets and bags of mixed sizes, and screw pins
inside an assembly, get none. Screw pins are category pin.

### Spring pin specs

`spec/spring-pin/<d>x<L>` (category "spring-pin", `diameter_mm`, `length_mm`) is a spring pin: a slotted or coiled straight pin. `type` is `slotted` (ISO 8752, id `spec/spring-pin/slotted-2x10`, `standards = ["ISO 8752"]`) or `coiled` (ISO 8750, id `spec/spring-pin/coiled-2x10`, `standards = ["ISO 8750"]`) when the name says which; a name that says only spring pin, roll pin or Spannstift gets no type, id `spec/spring-pin/2x10`, and no standard. The diameter is one of the nominal sizes of the two standards that RC names use (1, 1.5, 2, 2.5, 3, 4, 5 and 6 mm, `SPRING_PIN_DIAMETERS` in tools/validate.py); a size outside that list gets no spec. Parts link with match "functional" from the size in their name, and only when the name gives one size. Body, king, threaded and grooved pins get no spring pin spec. tools/validate.py checks these; tools/link_pin_specs.py writes them.

### Washer specs

`spec/washer/<bore>x<outer>x<thickness>` (category "washer", `bore_mm`,
`outer_mm`, `thickness_mm`, in millimetres as the brands write them:
3x6x0.5, 5x8x0.2, 3x6x1) is a plain ring: a shim, washer or spacer
(a thick one is a tube, so 3x6x6 is a spacer). The name says shim under 1
mm, washer from 1 mm and spacer from 3 mm ("3x6x0.5mm shim", "3x6x1mm
washer", "3x6x6mm spacer"). `shape` is flat (the default, left out),
countersunk (a countersunk bore for a countersunk screw head) or conical
(cone or dish), only where the name says so; a countersunk or conical
washer does not replace a flat one, so it has its own spec with the shape
in the id (`spec/washer/countersunk-3x9x1`). No material: aluminium, steel,
brass and plastic shims of one size share the spec and differ in the
part's `material`. Parts in category washer-shim link with match
"functional" (size from the name). Sets of several sizes ("3x5 shim set
0.1/0.2/0.3mm") list one `includes` row per spec, with `qty` where the name
gives it. Lock, spring, serrated, wedge and flanged washers, flanged and
crush tubes and rubber or foam body-mount spacers get no washer spec.

A washer spec that a published standard fixes cites it in `standards` (`standards = ["DIN 125"]`, with a `data/standards` entry). A maker that cites no standard for its washer links it to the closest such spec with match "close": the closest by outer diameter, only within 0.3 mm, and the part's notes give the measured outer diameter and the manual it was measured from (doc/tamiya/56376-manual).

```toml
id = "spec/washer/3x6x0.5"
category = "washer"
name = "3x6x0.5mm shim"
bore_mm = 3
outer_mm = 6
thickness_mm = 0.5
```

Tube specs (`spec/tube/<bore>x<outer>[x<length>]`, category "tube") use the same `shape` field with `flanged` or `crush` where the maker's name says a flanged or crush tube; such a tube does not replace a plain one, so the shape is in the id (`spec/tube/flanged-3x6x5`).

### E-clip specs

`spec/eclip/<shaft>mm` (category "eclip", `shaft_mm`): an E-clip (E-ring, DIN
6799 type) named by the shaft it fits, as the RC makers name them ("3 mm
E-ring" on a 3 mm shaft). A part that states a thickness links to
`spec/eclip/<shaft>mm-<thickness>` (`thickness_mm`, and `outer_mm` where the
name gives one); a part that states none links to the standard spec. Bowed
(wave) E-rings are `spec/eclip/<shaft>mm-bowed` (`variant = "bowed"`). Parts
link with match "functional" (size from the name); thin and HD versions link
"close". A pack of several shafts lists one `includes` row per spec. A spec
whose shaft fits a DIN 6799 size (the size whose shaft range covers it, from
`data/standards/din-6799.toml`) carries `standards = ["DIN 6799"]`, `groove_mm`
(the DIN size, its nominal groove diameter), `din_outer_mm` and
`din_thickness_mm`. A thickness variant carries them only when its thickness
equals the DIN thickness; the others are non-standard and carry none. A name
that gives only a DIN size links to the spec of the smallest shaft that size fits.

```toml
id = "spec/eclip/3mm"
category = "eclip"
name = "3mm E-clip"
shaft_mm = 3
```

### Ball-end specs

`spec/ball-end/<ball>mm-<type>[-<thread>][-h<height>]` (category "ball-end"):
`ball_mm` (the ball diameter, 3 to 14 mm), `type` (stud | nut | through-hole |
set-screw) and, where the name states them, `thread` ("M3", a metric diameter
from M2 to M6) and `height_mm` (the ball's height from "H=8.7"). The type is
read as tools/link_ball_size.py reads it; a name with a stated thread that is
no nut, hole or set screw is a stud. The ball size is one size in the name:
"D=4.9" when the name gives it, otherwise the one size a ball word follows.
Length ("L=6") and the drive size ("2mm Hex") are not in the spec. Parts link
with match "functional" (set by tools/link_ball_end_specs.py). Turnbuckles,
links, rod ends, cups and sets are not ball ends.

```toml
id = "spec/ball-end/4.9mm-stud-m3"
category = "ball-end"
name = "4.9mm ball stud, M3 thread"
ball_mm = 4.9
type = "stud"
thread = "M3"
```

### O-ring specs

`spec/o-ring/<inner>x<cross>` (category "o-ring"): `inner_mm` (the inside
diameter) and `cross_mm` (the cross section), both as the maker writes them in
the name: "O-RING 10 x 1.5" is spec/o-ring/10x1.5. The cross section is always
thinner than the inside diameter. Parts link with match "functional"
(tools/link_oring_specs.py). X-rings, gaskets, bladders, boots and sets of
several sizes are not O-rings for this purpose.

```toml
id = "spec/o-ring/10x1.5"
category = "o-ring"
name = "10 x 1.5mm O-ring"
inner_mm = 10
cross_mm = 1.5
```

### Circlip specs

`spec/circlip/<shaft>mm[-<thickness>]` (category "circlip"): a C-clip, Seger
clip or circlip named by the shaft it fits (`shaft_mm`), with `thickness_mm`
when the name gives one ("Seger clip 12x1.0" is spec/circlip/12mm-1). Circlips
are a different standard from E-clips, so they have their own category and no
DIN 6799 fields. Parts link with match "functional", or "close" when the name
says thin or HD (tools/link_circlip_specs.py). Body clips are sized by their
post, not a shaft, and get no spec.

Size specs of the three kinds above are written only when the size occurs on
at least two parts; a size on one part stays unlinked until a second part
shows it.

### Protocol specs

`spec/protocol/<maker>-<name>` (category "protocol"): one radio protocol as its
maker names it (Sanwa FH5, Futaba T-FHSS, FlySky AFHDS 3, Spektrum DSMR,
Traxxas TQi, Kyosho Syncro, ...). The id starts with the maker, because
makers reuse names ("FHSS" is Futaba's, Radiolink's, Carson's, KO Propo's and
Absima's own system, and not one protocol). Fields: `name`, `brand` (the maker,
when one owns it), `aliases` (other spellings the same maker uses for the same
protocol, written only where the maker's pages use both: Sanwa's receivers say
"2.4 GHz FHSS5" for FH5), `links` (a maker page) and `compatible`: rows
`{ spec, via, url }` saying a device of this protocol can also run the
`spec` protocol, because the maker lists both modes on the parts in `via`
(Sanwa "RF modes FH5, FH4, FH3", Futaba "systems: T-FHSS, S-FHSS"); `url` is
the maker's page of the first `via` part.

A radio part (transmitter, receiver or set) lists `protocols`, the protocol
spec ids it names, in the order the maker gives them (the first is its own
`protocol` value; a transmitter that lists several modes runs receivers of
each). `protocol` stays the maker's wording; a part with no `protocol` gets
one from a statement in its name or notes ("DSMR Transmitter", "2.4GHz
Protocol: ANT"). Accessories named after a protocol (telemetry sensors,
modules, antennas) are not linked. tools/link_protocol_specs.py writes both
(definitions in hobbydex-tools tools/protocol_specs.toml).

### Connector specs

`spec/connector/<slug>` (category "connector"): one connector family and
size, as the makers name them: XT30, XT60, XT60H and XT90-S (anti-spark),
XT90, XT150, AS150 and QS8 (anti-spark), EC2, EC3, EC5, EC8, IC2, IC3 and IC5
(EC-compatible), Kyosho S-plug (Kyosho's 2-pin plug, named "S-plug" and "Super Plug"), Deans (T-plug; the value "T-Plug" is the same spec, see PLUG_SPEC), Traxxas iD, Traxxas high-current, Tamiya,
mini Tamiya, JST-RCY, JST-XH (`jst-xh`, and `jst-xh-3` to `jst-xh-9` for the
2S to 8S balance lead, pins = cells + 1), the two servo plugs (`servo-jr`
with two bevelled corners and `servo-futaba`, the Futaba J plug with a lip;
they plug into each other but are two shapes), bullets by diameter
(`bullet-4mm`, `bullet-3.5mm`), `banana-4mm`, LRP's `us-style` ("US style", no size stated) and `p5`
("P5", LRP's 5 mm power plug), and Amass's own families from its product pages: MT30, MT60, AS120 (2+4, anti-spark), AS250, XT90H, XT120 (2+2 and 2+4), MR30, MR60 and ICM 3+7 (no current for MR30 and MR60, whose two Amass pages disagree), plus `bullet-5.5mm` (Horizon's Dynamite page). Fields: `family`, `pins`
(the contact count, when a family has one), `pitch_mm` (contact spacing),
`contact_mm` (pin or bullet diameter), `anti_spark` and `polarized`
(booleans), and `polarization` (how the housing keys, in words). A current is set
only from a source: `current_a` (continuous) and `burst_a` (when stated),
each with `<field>_source`, the maker's own page; the wire gauge the rating
depends on goes in `notes`.

A wire part is either the plug itself or a lead, and only the plug is
equivalent to a connector spec. A part that is just the plug (a plug or plug
pair, with or without a short tail of wire sold as "connector") has one
`equivalent_to` row per connector its name gives, match "functional" (or
"close" for XT30U). A lead, adapter, charge lead, extension, harness or any
other part that is not just a plug has no connector-spec row. It lists its
plugs in `connectors`, in the order its name gives them, using the plug names
of the battery `connector` field:

```toml
id = "part/beez2b/BEEC1056"
name = "XT60 Charge lead : TRX 2019 4S"
category = "wire"
connectors = ["XT60", "Traxxas iD"]
```

BEEC1056 is a lead, so it lists its two plugs (XT60, and Traxxas iD for
"TRX 2019") and is not equivalent to the XT60 spec; its plug pair from the
same maker, BEEC2034F "Connector : XT60 Female plug", is equivalent to
`spec/connector/xt60`. Plug names map to specs in tools/validate.py
(`PLUG_SPEC`), the same table as tools/link_connector_specs.py (`PLUG_NAME`).
A servo plug is named "JR" or "Futaba" as the name gives it; "JR/Futaba" is
one plug sold as fitting both (a charge lead or switch harness named for both
radios) and links to both specs.
tools/validate.py checks that each entry maps to an existing connector spec,
that `connectors` is only on wire parts, and that a part has not both
`connectors` and a connector-spec row.

A battery or ESC is not equivalent to its plug either: it names its plug in
`connector` (the site links that field to the spec) and has no `equivalent_to`
row to a connector spec.

A wire part of Amass (brand/amass) whose name gives no plug takes the family of its own model number ("MR30PB-F-M" is MR30, "XT120-2+4-F-M" is XT120); the number is the maker's own model, not a title.

A wire part whose name gives no plug (a bare "Connector") takes the plug of a title on its brand's own page, in the field right before its item number ("Spektrum Connector: IC3 Battery (2) Spektrum - SPMXCA302"). Horizon Hobby's pages count for Spektrum, ARRMA, ECX, Axial, Losi and Dynamite. Stored rows are never removed or changed by the linker (tools/link_connector_specs.py).

```toml
id = "spec/connector/ec5"
category = "connector"
name = "EC5"
family = "EC"
pins = 2
anti_spark = false
polarized = true
current_a = 120
current_a_source = "https://www.horizonhobby.com/product/connector-ec5-device-2/EFLAEC501.html"
notes = "More than 120 A continuous with 10 AWG wire, as the maker states it."
```

A screw spec's head comes from the brand's code table (docs/brand-hardware-names.md):
the same words map the same way for every brand (see [brand-hardware-names.md](brand-hardware-names.md)). Flanged heads have no ISO standard for
a flanged socket cap, so their spec cites none.

### Nut specs

`spec/nut/<thread>-<type>[-thin|-regular]` (category "nut"): `thread`
("M3"; a fine thread as "M5x0.5"), `type` and, where a standard fixes
them, `across_flats_mm`, `height_mm` and `standards`. Types:

- `hex`: plain hex nut. `profile` regular (DIN 934 / ISO 4032) or thin
  (jam nut, DIN 439 B / ISO 4035); without `profile` the height is not stated.
- `nylon-lock`: nylon insert lock nut (nyloc, nylstop). `profile` thin is
  the low form DIN 985 / ISO 10511, regular the high form DIN 982 / ISO
  7040; without `profile` the height is not stated.
- `metal-lock`: all-metal prevailing-torque lock nut (deformed or oval top,
  "stover"), ISO 7042 / DIN 980.
- `lock`: a lock nut whose brand does not say how it locks. Never read as
  nylon without the brand's word for it.
- `flanged`, `flanged-lock` (locking kind not stated), `flanged-nylon-lock`,
  `serrated-flange` (the serrations bite and lock the nut),
  `serrated-flange-nylon-lock`.
- `dome` and `flanged-dome` (acorn or cap nut), `square`, `knurled` (thumb
  nut), `wing`, and `wheel` (a wheel nut whose name gives the thread but
  not its shape; a 17 mm hex is in the id: `m12x1-wheel-17mm`).

A big-bore wheel nut (1/8 and 1/5 scale: M12 or M12x1, a 17 mm or 24 mm
wrench hex) is a wheel nut in shape too: the hex sits outside the wheel, and
a long threaded collar protrudes from it into the wheel's hex bore, often
with a flange or serrations and sometimes a closed cap. Length and collar
dimensions are recorded only where the maker states them; none are invented.
Standard serrated flange and flanged lock nuts of smaller cars link to the
generic nut specs.

`profile` is only on hex and lock nuts. The across flats is on the spec
only where the ISO/DIN tables fix it for that type and size (M3: 5.5 mm,
M4: 7 mm); flanged nuts get none, because flange and hex vary between
brands. The notes name the standard and give the standard heights per
size. Parts link "functional" (thread and type from the name), or "exact"
when the brand cites the standard (Wedico's "STOPPMUTTER M3 DIN 985").
Special nuts (shock, servo saver, clutch, flywheel, diff, ball and
adjusting nuts, splined or brand-specific wheel nuts) get no nut spec.

```toml
id = "spec/nut/m3-nylon-lock-thin"
category = "nut"
name = "M3 thin nylon insert lock nut"
thread = "M3"
type = "nylon-lock"
profile = "thin"
across_flats_mm = 5.5
standards = ["DIN 985", "ISO 10511"]
```

### Wheel hex specs

`spec/wheel-hex/<size>mm` (category "wheel-hex", `hex_mm`) is the hex a wheel
mounts on. Wheels and wheel hexes link to it: match "exact" when the part's
name states the size ("WITH 12MM HEX"), "close" when the wheels of a release
take the size of that release's wheel hexes (the notes say which release).
Other mounts (pin drive, centre lock) are not modelled yet.

## Makes

`data/makes/<slug>.toml`: one record per real vehicle make that a release or
body shell depicts (`depicts.make`, below). The make list is curated in
`VEHICLE_MAKES` in tools/validate.py, and the validator requires one file per
entry. `name` is the make as it spells itself and must be an entry of that
list; `id` is `make/` and the site's slug of the name (`make/mercedes-benz`,
`make/land-rover`). The site's make page shows `notes` and `country`.

- `wikidata` (optional): the make's Wikidata item id, `Q` and digits (Wikidata is CC0). Set by tools/link_wikidata.py
  only when the make's English Wikipedia article (its exact name, redirects followed) is not a disambiguation page, has
  a Wikidata item and is a vehicle maker, brand or marque by its categories.
- `wikipedia` (optional, with `wikidata`): the English Wikipedia article's title, after redirects, spaces and no URL or
  `#`. The site links `https://en.wikipedia.org/wiki/<title>` from the make page.

- `vehiclesdb` (optional): the make's page on VehiclesDB, `https://vehiclesdb.com/makes/<slug>`, with the slug their
  site uses. Set by tools/link_vehiclesdb.py only when the make's name equals one VehiclesDB make's name (case,
  accents and punctuation aside); the site links it from the make page.

- `country`: ISO 3166-1 alpha-2 code of the make's home country, the country
  it is from (Ducati: IT, though Audi owns it).
- `notes`: one or two plain sentences on what the make is and builds. No
  founding years or other dates unless a source states them, and no marketing
  words. The validator rejects a year.

```toml
id = "make/bmw"
name = "BMW"
country = "DE"
notes = "German maker of cars and motorcycles, based in Munich."
```

## category

`data/categories/<slug>.toml`: the part categories. A part's `category` must be
one of them. `name` is the label; `summary` is a one-line description for the
category overview (a few words, no full stop); `description` is the longer text
shown on the category's own page; `spec_type` names the generic spec type the
category's parts link to; `key_fields` are the properties that matter when
choosing such a part, in display order, each read from the part itself or from
its linked spec (`from = "part" | "spec"`), with an optional `unit` and
`format` ("cells": a [min, max] LiPo range shown as 1-3S; "range": a [min, max] shown as 4000-45000; "volts": a voltage shown as 6 V, or a list of them as 6/7.4 V; "yesno": true or false). `compare_only = true`
keeps a field out of the parts table and shows it only when parts are
compared side by side.

`any_car = true` (optional) marks a category whose parts are not made for one
car: tools, radios, chargers, batteries, motors, ESCs, servos, wires, lights,
paint, engine parts and generic hardware (screws, nuts, bearings, pins, clips,
pinions). Such a part with no `fits` row and no release naming it is not
counted as unlinked: the audit check part-no-car-link and the Linked column of
the statistics page leave it out of the denominator. A part that names the model it is for (`applies_to`) is always counted, whatever its
category. A part of such a category
that does have a fits row or a release is linked as before. Leave the flag off
for a category whose parts belong to a car (arms, hubs, chassis plates, bodies,
wheels, tyres).

```toml
id = "category/servo"
name = "Servos"
spec_type = "servo"
key_fields = [
  { field = "size_class", label = "Size", from = "spec" },
  { field = "torque_kgcm", label = "Torque", from = "part", unit = "kg·cm" },
]
```

### Wire specs

`spec/wire/<n>awg` (category "wire"): one AWG gauge from 8 to 30 (`awg`), its
nominal solid round copper conductor (`conductor_mm`, the diameter,
`conductor_in`, the same in inches, and `cross_section_mm2`) from the AWG
formula of ASTM B258, which is defined in inches: 0.005 in x 92^((36 - n)/39)
(`standards = ["ASTM B258"]`, the standard's notes give the formula). Wire
parts with a gauge link to it with match "functional"; a lead with two gauges
links both. Only the gauge is in the spec: insulation and strands are the
part's own.

Part fields on wires (category wire; set by tools/link_wire_specs.py from the
maker's wording, never overwritten):
- `wire_awg`: the gauge (int, 4 to 32), or a list of two for a lead with two
  gauges ("12+14AWG").
- `insulation`: "silicone", "pvc" or "teflon", as the name says.
- `strands`: the strand count, when stated ("1000 strands").
- `length_mm`: the length the part is sold in. Inside brackets the first length
  wins, so a sensor cable "(200mm (7.9"))" is 200; a list of sizes without a
  bracketed one, or a sum "50+50mm", is no length.
- `color`: as on other parts (plain words; "red/black" for a pair, "fluorescent
  pink" with "fluorescence" in the name).

Heat shrink (category wire, name says heat shrink, shrink tube or
Schrumpfschlauch): `diameter_mm` (the supplied inner diameter; a list for an
assortment), `shrink_ratio` (the ratio as a number, 2:1 is 2), `flat_width_mm`
(a flat battery wrap, only when the name says flat) and `length_mm`. The site
shows "Shrinks to" as diameter / ratio, only when the ratio is stated.


## standard

`data/standards/<slug>.toml`: a published standard that specs cite in their
`standards` list, matched by `code`. `title` is the standard's own title,
`url` its public page (title, scope and edition; the text itself is sold),
`replaced_by` the standard that superseded a withdrawn one (DIN 912 -> ISO 4762).

```toml
id = "standard/din-912"
code = "DIN 912"
title = "Hexagon socket head cap screws"
replaced_by = "standard/iso-4762"
```

## doc

A manufacturer document used as a source. Only facts and the links; the PDF
itself is not stored in git (`file` is the name in the local `work/manuals/`
tree). `kind` is manual | part_list | exploded_view | supplement | catalog |
setup_sheet | product_page | news | video (see "Videos"). Two links: `page` is the maker's own web page
where the document is listed (the support or downloads page, stable and
readable), `url` the file itself as the maker serves it, which may be a CDN
(Tamiya's CloudFront) or the maker's own Drive or Dropbox share (Redcat,
Absima). Give `page` whenever the maker has one; a file uploaded by someone
else (a forum, a fan site, a shop's own copy) is never the `url`. The site
links the page first and the file as "PDF". `printed` (optional, `YYYY` or `YYYY-MM`, any manual, supplement, part_list, exploded_view, setup_sheet or catalog document) with `printed_source` (what the document's own text says, ASCII, e.g. `text layer: tamiya-code: 1110 (c)2010 TAMIYA`): the date the document prints on itself: a copyright line, "Printed in Japan 2010", a date code on the cover or back (Tamiya "1110 (c)2010 TAMIYA", Kyosho "61920803-1 PRINTED IN JAPAN", Traxxas "YYMMDD <doc>-R00", Horizon "Created MM/YY"), a revision or "Stand" line. Read from the document's text (the OCR of a scan), never from the file's date or the URL; the month only when the document states it; a document whose readings name different years has none. It is the fallback `seen_by` of the releases and parts that list the document (`seen_by_source` is the document's id, `seen_by` equal to `printed`). It holds for documents with a `page` too (a distributor's listing that names the file). The file is not linked from the parts. `gone` (optional, `YYYY-MM-DD`) is the date the file behind `url` was found no longer to exist (a Drive file deleted or trashed by the maker): `url` is then removed with it, the page stays, and the site shows no PDF. `manual_no` (optional) is the maker's manual number as the file prints it in its footer (Tamiya: "(11053802)"), kept per file because a reprint may print another number. A setup_sheet is a maker's setup sheet (blank
or a driver's setup for a track) or a setup reference chart (gear ratios,
toe angles), linked to the releases of the car it is for.

`publisher` is the brand that issued the document (`brand/`). A distributor's copy of a maker's manual, found on the distributor's own listing, names the distributor instead: a `company/` id (`company/cml-distribution`), used only where no brand record of the distributor exists; the maker's values are never replaced by it (decision 2026-10-29 in hobbydex-tools).

A `product_page` is the maker's own page for the release. A shop's page of the maker's product (a dealer, distributor or retailer) is a `catalog` document, never a `product_page`: a release that has no maker page may link that shop page as a release link of kind `dealer`.

A `news` document is one dated post or press release on the maker's own site
(news page, blog, newsroom) that announces releases as new or available:
`page` is the post, `date` the date the post states, `releases` the releases
it names. A release takes its `released` from the post's date (or the date
or month the post itself gives) only when the post says the item is new,
out or available; a "coming soon" or pre-order post dates an announced
release as planned, never a released one. A post on a news site that reprints
the maker's text is not a maker document.

```toml
id = "doc/traxxas/news-2024-03-12-new-slash"
brand = "brand/traxxas"
kind = "news"
title = "Traxxas news: the new Slash 2WD is here"
date = "2024-03-12"
publisher = "brand/traxxas"
page = "https://traxxas.com/news/..."
releases = ["release/traxxas/58076-74"]
```

```toml
id = "doc/xray/xb2-2026-part-list"
brand = "brand/xray"
kind = "part_list"
title = "XRAY XB2'26 spare parts list"
version = "25.01"
date = "2025-10-21"
publisher = "brand/xray"
page = "https://www.teamxray.com/teamxray/support/manuals/xb2-26"
url = "https://www.teamxray.com/downloads/xb2-26-part-list.pdf"
file = "xb2-2026-part-list.pdf"
releases = ["release/xray/320020", "release/xray/320021"]
```

`owner_copy = true` (optional): the document is the project owner's own paper or scan (a box insert, a flyer, a manual) and no copy of it is online, so it has neither `url` nor `page`. The invariant `doc-no-url-or-page` skips it. When a public copy turns up, its page replaces the field.

`title_source` (optional, with `title`): where a title that repeats the item number ("Tamiya 43501 43501: ...") was corrected from. The https URL of the maker page that names the item, when the title takes the name from it (the release's `sources.name`); "none: ..." when no maker page names it and the item number stands alone as the name; or the document's own title with a repeated token removed. The audit check `doc-placeholder-title` lists titles that still repeat a token or are only numbers.

## Videos

A maker's own video about a kit, release or part, from the maker's
official YouTube channel (never a fan's or a shop's channel), is a document
of kind `video` under the brand of what it shows. Only facts about the
video are kept: its title as the channel gives it, the channel's name, the
day it was published when a source states it, its length when known, and
its link. Nothing of the video is stored; the site shows YouTube's own
thumbnail from i.ytimg.com next to the link.

```toml
id = "doc/arrma/youtube-abcDEF12345"
brand = "brand/arrma"
kind = "video"
title = "ARRMA KRATON 6S BLX EXB RTR"
channel = "ARRMA RC"                      # the YouTube channel's name
date = "2024-05-02"                       # optional: when published
duration_s = 154                          # optional: the length in seconds
publisher = "brand/arrma"
url = "https://www.youtube.com/watch?v=abcDEF12345"
page = "https://www.horizonhobby.com/product/..."   # the maker's page that embeds it, when found there
releases = ["release/arrma/ara8707"]
kits = ["kit/arrma/kraton-6s"]            # a video of the whole kit (no one release named)
parts = ["part/arrma/ARA390290"]          # a video of a part
```

The id is `doc/<brand>/youtube-<video id>`, the `url` exactly
`https://www.youtube.com/watch?v=<video id>`. A video is linked only where
it is certain: from the maker's product page that embeds it (that page's
release), or from its title when the title names the kit or release
strictly (the matching of tools/car_releases.py: a TT-02 Type-S video only
on that release), or from the brand's own item number, model name or model
code in its title when that names exactly one kit.
A brand video names no single product (a build team, a workshop, a product
line, a model we do not hold): it has no `releases`, `kits` or `parts`, its
`brand` is its `publisher`, and it shows on that brand's page only. It is
an official, long-form video like any other: never a YouTube Short, and it
has its `date`.
A video of a kit whose title names releases of it (an item number, car or edition words, "chassis kit") also lists
those `releases`, next to `kits`: it shows on those release pages. Only a video that names no release of its kit
stays platform-level (tools/narrow_video_releases.py).

## Owner reports

Knowledge that exists in no manufacturer document, such as two cars being the
same, parts that fit although no brand says so, or a known weak part, is
recorded as a document of kind `owner_report` under
`data/documents/community/`, and cited as the `source` like any manual. It
keeps who reported it, when, on what basis, and the statement in their words.

```toml
id = "doc/community/2026-10-09-quanum-vandal-is-ftx-vantage"
kind = "owner_report"
title = "Quanum Vandal is a rebranded FTX Vantage"
date = "2026-10-09"
reported_by = "francisdb"
statement = "The FTX Vantage and the Quanum Vandal are the same car; ..."
basis = "Owner of both cars"
```

## Art

A kit or release may have an outline of its own: a flat silhouette traced
from the maker's photos, drawn by us.

```
art/kits/<brand>/<slug>.svg         for kit/<brand>/<slug>
art/releases/<brand>/<key>.svg      for release/<brand>/<key>
art/parts/<brand>/<number>.svg      for part/<brand>/<number> of category body
```

A body part (category `body`, a shell or a painted body) may have art of its
own, the car it shows as an outline; no other part may. The file name is the
id's last part, as for kits and releases.

The file name is the id's last part exactly (same case). Each file is one line:

```
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 24"><path d="M..."/></svg>
```

One or more `<path>` elements with only a `d` that starts with an absolute
`M`; no fill, style, class, transform or title, at most 4 KB. The front of
the car faces left. The site sets the fill from the release's colours.

The export gives such a kit or release `art`: the path data of its file
(the `d` attributes joined with a space), to be drawn in a `0 0 48 24`
viewBox. The site draws a release with its own art, else the kit type's icon; it
never borrows the kit's or another release's, which may show another car.
A body part with art shows it on its part page.
Releases of one body (colour, kit/RTR and equipment variants) each carry
the same file.

## sources

`sources` (optional, on a kit, release or part): an inline table of the page each fact came from, when that page is not the record's main source: a fan site such as TamiyaBase, or a download page whose title gives a name. Keys are the record's own field names (`name`, `category`, `kind`, `kit`, `scale`, `drive` ...), each present on the record; values are https URLs. Dates are not keys: `released`, `announced`, `year`, `model_year`, `seen_by` and the brand's dates keep their own `*_source` fields. Set a key only for a value the page gave; the notes say where the rest came from. `material` is set with a material only the maker's page states (its name does not), also when that page is the record's own link, so a stated material is told from a default (invariant bearing-default-material); the site prints no source that is the part's own page.

```toml
sources = { name = "https://www.tamiyabase.com/downloads/download-categories/download/32-46xxx-quick-drive-qd-series-pdf/88122-manual-46015", kind = "https://www.tamiyabase.com/tamiya-models/46015" }
```

The site shows a small source note next to each sourced fact, labelled with the host ("TamiyaBase", else the maker's host) and linked to the URL.

## Conventions

- `notes` of a part, kit, release, standard or make are printed on the site: only what a visitor can use, a plain source or a
  warning ("verify before relying on exact wording") included. How a fact was found (a sitemap, an archived or cached
  page, an OCR vote, a record id, an owner decision) goes in `provenance` (optional, text), which the site's export leaves
  out (the monthly release files keep it). The
  invariant `record-notes-research-wording` keeps the notes free of it.
- Brand attribution of HUDY items inside XRAY lists is a heuristic in the
  importer (name starts with HUDY, or number in the 1xxxxx/2xxxxx HUDY ranges).
- Dates are ISO `YYYY-MM-DD`. Document dates come from the PDF metadata.
- No prices, stock, images or copied text. (The outlines in art/ are our own
  drawings, not the maker's images.)

## Tools

Public, in `tools/`:

```
python3 -I tools/validate.py               # checks everything under data/ (runs in CI)
python3 -I tools/export.py [out.json]      # one JSON export for the website build
```

The importers that generate parts and release contents from manufacturer PDFs
are not published. They live with the downloaded manuals in the local `work/`
tree. Generated fields are identified by the `source` on each `contains` row
and by the document records, so a regenerated file can be checked against the
named document.
