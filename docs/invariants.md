# Data invariants

`tests/invariants` holds the constraints a database would enforce on the data: one record per key (a product page,
a video), no entry twice in a record's list, references that resolve, fields that may not be empty. Each one is a
test; it passes when it finds no offending record.

```sh
python3 -m pip install pytest pytest-xdist     # once
python3 -m pytest tests/invariants -n auto      # on any checkout of this repository
```

The data tree is parsed once per run into an SQLite snapshot (`tests/invariants/snapshot.py`, about 30 s with four
processes, about 700 MB under `~/.cache`, or `INVARIANTS_TMP`; removed after the run); every test worker opens that file read-only, so each check is one query. `records(id, kind, path, data)`
holds every record file, `data` the record as JSON (`json_extract`, `json_each`); the tables `docs`, `links`,
`list_values` (the plain string lists) and `list_rows` (fits, contains and includes rows) are built from it with
their indexes. `norm_url(u)` compares pages without scheme, `www.`, fragment or trailing slash, and with their
letters in one encoding (`%C3%A9` and the letter itself are one page); `video_id(u)` gives
the YouTube id of a URL; `truthy(v)` is Python's truth of a field (no field, `false`, 0, `""` and an empty list are
false); `text REGEXP 'pattern'` is Python's `re.search` (so `(?i)`, `\b` and lookarounds work). The word lists and
small rules the checks share (what a name, title or date may look like) are in `tests/invariants/rules.py`, with their
cases in `tools/test_invariant_rules.py`.

The checks of the daily audit that read only the data live here, under their audit names (`release-no-date`,
`part-named-by-number`, ...); the audit of hobbydex-tools keeps the checks that read its cache (cached pages, manuals,
photos, the crawl queue). `--audit-json FILE` writes every invariant's offending records in the audit's format
(`{name: {fix, count, kind, examples, all}}`), which the PC's daily audit publishes beside its own checks.

CI runs the suite on every push and pull request and once a day on main (`.github/workflows/invariants.yml`).

## Two kinds

- **hard** (`hard(sql, name=None)`): any offending record fails the run. Duplicates, broken references and missing required
  fields: the data holds none, and a change may not bring one in.
- **ratchet** (`ratchet(name, sql)`): a known gap (product pages still split per release, kits with no scale). Its
  count is kept in `tests/invariants/baseline.toml`; the run fails when the count is higher than the baseline. A
  change that fixes some lowers the baseline in the same change (`--update-baselines` writes the lower counts); the
  daily run lists the baselines that can go down. With `blocking=False` a higher count is a warning only. A failing
  ratchet lists first, in full, the offending records of the data files the change touches (against
  `INVARIANTS_BASE`, a pull request's base, or the merge base with origin/main).

Misc is a category; a part with no category is the fallback (misc with `category_source = "fallback"`, owner
2026-11-18). `part-has-category` (hard) keeps every part with a category; `part-category-fallback` (blocking ratchet)
fails a change that adds fallback parts and lists them by id and name, so the classifier rules can be extended.
Genuine misc parts never count.

Required facts (`test_required_facts.py`): per part category and fact of data/required-facts.toml, a blocking
ratchet `fact-<category>-<fact>` counts the parts that lack the fact and mark it neither `unstated` nor `unchecked` (docs/schema.md
"Required facts"); `required-fact-unstated-valid` (hard) checks the markers. A new category or fact in the file needs
its count in baseline.toml (the run names it).

Kit of no release (`test_documents.py`, hard): `manual-kit-of-no-release` fails a manual, supplement or exploded view that
lists releases and names in `kits` a kit that is not the kit of one of them, unless the document's title, id, file, address
or notes say the kit's name or a number of it. Remove the kit, or add the release the paper is also for.

Document of another car (`test_documents.py`, hard): `document-of-another-car` fails a document linked to a release, on
either record, when a car of the same brand and number on another platform fits the document's title, file, page and
address better (Team Associated's 7038 is the RC10T3 Team Kit and the SC10.2). Take the link off both records and add the
pair to `tools/data/manual_release_rejects.tsv` of hobbydex-tools: that file keeps the nightly linker from adding it again.

A parts list without rows (`test_releases.py`, ratchet): `parts-list-without-rows` lists a release with no `contains`
although at least five parts of its platform cite its own parts list. Write the rows from the list: `kit` and `option`
where the list is the car's own and parts the two, else `listed`. A list for cars of several platforms is not counted.

Contents of another car (`test_releases.py`, ratchet): `contents-of-another-car` lists a release whose contents come
only from papers that name another car of its platform by item number or model (an RD1.0 with the RD2.0 manual) and
not this one. Read the paper: give the car its own, or list the paper in `tests/invariants/reviewed-papers.toml` with
the cars it covers and what states that. A paper that prints
the number without the colour type (LOS03010 for LOS03010T1 and T2) is the paper of every colour. A paper that names no item
number or model of the platform is not seen.

Own numbers (`test_parts.py`, hard): `part-name-own-number` fails a part whose name starts with its own number ("02107 Clutch bell" of 004-02107), for the makers of `rules.OWN_NUMBER_IN_FRONT`.

Shop numbers (`test_parts.py`, hard): `shop-number-twin` fails two parts with one barcode whose numbers are equal but for a
prefix (SEHREEFS07 and REEFS07). The maker's number is the id, the shop's goes in `numbers`, the old id in `former_ids`.

Tamiya's two number forms (`test_parts.py`, hard): `tamiya-number-twin` fails a spare held twice, as 9805629 and as
19805629. The pairs held before 2026-12-27 are listed in `tests/invariants/tamiya-number-twins.toml`, which only gets shorter.

Retired records (`test_records.py`, hard): `retired-once` fails an id with more than one entry in `data/retired.toml`.
Blurred numbers (`test_parts.py`, hard): `tamiya-number-blurred-eight` fails a Tamiya part whose 8-digit number begins 1960
or 1990. No such number exists; the card prints 1980.

Folds by a near number (`test_parts.py`, hard): `near-number-fold` fails a number folded into a part one or two figures off
(`former_ids`, or `replaced_by` in `data/retired.toml`) when the name is one every car has (Body, H Parts, Screw Bag B,
Instructions). Look at the page: two real numbers go to `data/confirmed-distinct.toml` as two parts; a misreading gets a row in
`tests/invariants/near-number-folds.toml` that says which page prints what.

The maker's address read as parts (`test_releases.py`, hard): `address-number-as-part` fails a `contains` or `fits` row with a
number of the address that the maker prints on its manuals (HPI 92610 and 92618, Associated 92630 and 21062, Traxxas 6250) outside the platforms that the
real part of that number is for (`ADDRESS_NUMBERS`).

Numbers misread on a card (`test_releases.py`, hard): `misread-card-row` fails a contents row with a number that its paper
does not print, for the readings in `tests/invariants/misread-card-rows.toml` (paper, page, the number read, the number printed).
A reading that turns out wrong gets its row there with the data fix, so the next import cannot bring it back.

Counts in a car's contents (`test_releases.py`, hard): `contents-count-zero` fails a contents row with a `qty` below 1.

Steps of the nitro car (`test_releases.py`, hard): `nitro-step-on-electric-car` fails a kit row of an electric car
(its name says so, "RC8T4e", or its `power` is brushed or brushless) whose step is marked for the nitro version only
("Step 1 (RC8T4 Nitro)").

Number suffixes (`test_parts.py`, hard): `part-name-led-by-number-suffix` fails a Kyosho part whose name starts with the
end of a sub-item's number ("01 Shock Cap" on IFW140 while IFW140-01 exists).

Spec text (`test_parts.py`, hard): `part-notes-spec-dump` fails a part whose notes hold the maker's spec text (three
or more "Label: value" clauses or comma items) or a clause that only repeats one of its fields ("Weight: 39.9 g" where
`weight_g = 39.9`, "Waterproof" where `waterproof = true`, a servo's "Stall torque 11.82 kg.cm at 6 V, 13.56 kg.cm at
8.4 V" or "speed ... s/60deg at ... V" whose pairs its `performance` rows hold), when the part links a maker page (owner 2026-11-24: "Extract to standardized fields, the rest the
user can look up by going to the page of the manufacturer"). Transmitters, receivers and radio sets are left to
hobbydex-tools tools/data/linkers/radio_specs.toml; the rules are in `tests/invariants/rules.py` (`spec_dump_problem`).

Servo names (`test_parts.py`, hard): `servo-name-figure-missing` fails a servo whose name states its stall torque
("11kg", "6.5kg-cm", "21KG@7.4V") or rated voltage ("8.4v") and that marks the fact `unstated`, or lacks the field
where the name's figure joins its headline (no torque, speed or voltage yet, or the name states one of them as the part
has it). A name with two torques or voltages counts only when "<kg>@<V>" pairs tie them (the pair at the highest
voltage); a voltage range, a "kg" glued to a code and names that are no servo of their own (BEC, regulator, reverser,
charger, pack, axle) state none; a name figure beside a headline at another voltage is left. hobbydex-tools fills the
fields from the name on every part write and in the daily derive's name fields step; the rules are in
`tests/invariants/rules.py` (`servo_name_figures`, `servo_name_gaps`).

Weights of a shared page (`test_parts.py`, hard): `part-weight-of-shared-page` fails five or more parts of three or more
categories that link one page and have the same `weight_g`: the weight is that of one product on a list, or of the
product whose page the parts link. A weight a list states in the part's own row differs from its neighbours'.

Battery packs (`test_parts.py`, hard): `battery-pack-material` fails a battery pack (a voltage, capacity or discharge
rate in its name) with a `material`: "Carbon" is the series of the pack. Holders, straps and connectors keep theirs.

Material grades (`test_parts.py`, hard): `material-grade-model-year` fails a part with `material_grade = "2024"`: 2024 alone in a
name is a model year; the alloy is named with its temper (2024-T3).

Fit types (`test_parts.py`, hard): `fits-one-type` fails a part with two `fits` rows of different types (`direct` and
`replaces`) on one kit for the same cars, or where one of the rows names no cars. Keep one row: `direct` for an ordinary
part of the car's box, drawing or parts list, `replaces` for an option or an upgrade; the car's own paper goes before a
dealer's page. Rows that name different cars pass.

Fit scales (`test_parts.py`): `fits-small-line-to-large-kit` (hard) fails a fits row that puts a part of a small-scale
line (Kyosho MZ/MD Mini-Z, DN dNaNo by number, or Mini-Z/dNaNo in the name of a part not made for any car) on a kit of
1/18 or larger; `fits-part-scale-contradicts-kit` (blocking ratchet) counts fits rows whose part states a scale
(`scale`, `scales`, else the one vehicle scale its name states: "1/10 Atlas - GRILLE", not "1/48 Pitch", "1/8 shaft",
"1/4 x 3/8" or "1/17 Ratio"; `name_scales`) of another size class than the kit's (1/18 against 1/10; 1/10 and 1/12 or
1/24 and 1/27 pass); `fits-scale-contradicts-kit` (blocking ratchet) counts fits rows whose part's applies_to or
row notes name the car at another scale than the kit's ("1/24 4WD Temper" on the 1/18 Temper). A row marked
`cross_scale = true` (the maker states that fit, docs/schema.md "fits") passes both. The importers and car linkers of
hobbydex-tools, and the record writers they share, refuse such a fit by the same ratio and the same name rule
(tools/scale_class.py).

Marker sources (`test_required_facts.py`, hard): `marker-cites-a-sitemap` fails an `unstated` or `unchecked` marker whose
source is a sitemap file.

Motor specs (`test_hardware.py`, hard): `motor-spec-of-another-type` fails a brushless motor linked to a brushed motor's
spec, and the reverse.

Wheel offsets (`test_hardware.py`, hard): `offset-is-the-rim-size` fails a wheel whose `offset_mm` is the rim width or
diameter its name gives before the offset ("W=26mm Offset 3.5mm", "Rim 20mm OFFSET 3").

Video dates (`test_releases.py`, hard): `video-names-another-brand` fails a video document that lists a release while
its title names another brand that shares a YouTube channel with the release's brand (their `youtube` lists) and not
the release's own ("ARRMA VENDETTA 4X4 3S BLX" on the 2005 Duratrax Vendetta); a brand named only as the maker of the
radio ("to your Spektrum Transmitter") does not count, and a video the maker's product page embeds
(its `page`) and that dates nothing passes. The video dating of hobbydex-tools refuses such a title. The lines are
`SMALL_LINES` in `tests/invariants/rules.py`.

Video model years (`test_releases.py`, hard): `video-of-another-model-year` fails a video document whose title names one
model year of a car ("X12'21 Exclusive Pre-Release") and that lists a release named for another ("X12'22").

Vehicle models (`test_kits.py`, hard): `depicts-model-listing-text` fails a release or part whose `depicts.model`
holds shop listing text instead of the real vehicle's model: a dealer's "serie <item number>", an item number, a
percentage, a size in mm, a body material (ABS, hard plastic, Lexan), the RC platform or chassis code it is sold on
(FCX24M, SCX24, MR-015MM-N, Mini-Z, "/Inferno GT"), "licensed", a trademark glued to the word ("CorvetteTM"), a scale written with a
space ("1 10"), a wheelbase ("wb 240"), "full metal", "bodyshell", "cab-only", "toy" or what follows a colon. The
vehicles linker of hobbydex-tools stops a model at the same words and cuts a stated model at them on every run, and its
make list (tools/vehicle_makes.toml `model_forms`) gives each model one spelling (Land Rover "Series II", "Defender 90",
Nissan "Silvia S13", "Skyline GT-R R34"), also to the models records already state. The words are
`DEPICTS_LISTING_TEXT` in `tests/invariants/rules.py`.

Vehicle models (`test_kits.py`, hard): `depicts-model-slug` fails a release or part whose `depicts.model` has two or
more words all in lower case, as a shop address writes them ("s13 silvia pandem v3"); the vehicles linker gives such
words the spelling they have in other models ("Silvia S13 Pandem V3").

Vehicle models (`test_kits.py`, hard): `depicts-model-respelled` fails two `depicts.model` of one make that are the same
words in another order, spacing, hyphen, accent or capitals ("JLU Wrangler" and "Wrangler JLU", "C-10" and "C10"). The car
maker's own spelling stays (the Wikipedia title where the record has one). Give the other spelling a `model_forms` row in
hobbydex-tools `tools/vehicle_makes.toml`, and its page a line in the site's `src/lib/vehicle-moves.ts`. Two real cars that
only look alike (Toyota "86 GT" and "GT86", Corvette "ZR-1" and "ZR1") stand in `RESPELLED_KEPT` in `tests/invariants/rules.py`.

Model-number kits (`test_kits.py`, blocking ratchet): `kit-model-number-twin` fails a kit whose name prints the model
number of a kit of its brand that is named by it (kit/heng-long/3818, 3888A, 3818-1-6), at the same scale or with a scale
missing ("Tank German Tiger I 3818" beside kit/heng-long/3818). The new-cars importer of hobbydex-tools puts a release whose
title prints such a number under that kit. The rules are `kit_model_code` and `model_numbers` in `tests/invariants/rules.py`.

Brand descriptions (`test_records.py`, blocking ratchet): `brand-notes-research-wording` fails a brand whose `notes`
say how a fact was found ("best-supported value", "Country from ...", "no site was found", "read 2026-11-18", "its
About page") instead of describing the brand; the site shows them to visitors (docs/schema.md "brand"). The words are
`BRAND_RESEARCH` in `tests/invariants/rules.py`.

Printed notes (`test_records.py`, blocking ratchet): `record-notes-research-wording` fails a part, kit, release, standard or make whose `notes`,
or a fits or includes row whose notes, say how, where or when a fact was found (a sitemap, the crawl queue, the cache, an archive capture, a store's
listing title, the day a store was read, a fan-site list, a record id, an owner decision); that
goes in `provenance`. The words are `RECORD_RESEARCH` and `ROW_RESEARCH` in `tests/invariants/rules.py`.

Scales in names (`test_records.py`, hard): `name-scale-without-slash` fails a part, kit, release or document (no video) whose
name or title has a scale without its slash before a vehicle word ("1 10 rc drift"). The pattern is `SPACED_SCALE` in `tests/invariants/rules.py`.

First-seen days (`test_records.py`, hard): `first-seen-maker-page` fails a `first_seen` that is not a day up to today, sits on a
record other than a release or part, or whose `seen_by` of the same day cites anything but one of the record's own maker
pages (a link without kind or a `sources` page; never a dealer link, an archive capture or a video) or a sitemap file on the
host of one of them; an earlier `seen_by` may cite anything (the maker sitemap's lastmod day of a page new in it, or a bound
that replaced the first one); a `seen_by` after it,
or none without a stated date, fails too (docs/schema.md "first_seen").

Wrong evidence for a bound (`test_releases.py`, hard): `seen-by-component-manual` fails a release whose `seen_by` comes from the
manual of a radio, receiver, ESC or charger (it dates its own product); `seen-by-horizon-hyphen` fails a release or part with one
of Horizon's hyphen numbers (`TLR-1053`) seen before 2023 (the source shows the older `TLR1053`).

## Adding an invariant

A class of data bug we fix gets an invariant, so it cannot come back.

1. Write the query: it returns the offending rows as `record` (the record id) and `problem` (one line that says what
   is wrong). A rule that is easier in Python reads the columns it needs with one query and passes the offending
   `(record, problem)` pairs instead of SQL. Join on indexed columns (`records.id`, `records.kind`, `records.path`, `docs.nurl`, `links.owner`,
   ...); never scan a table once per row. If the query needs a list the snapshot does not have yet, add it to
   `TABLES` in snapshot.py with its index.
2. Add a test function to the file of its entity (`test_documents.py`, `test_kits.py`, `test_lists.py`,
   `test_parts.py`, `test_records.py`, `test_releases.py`), its
   docstring the one-line rule that the failure prints:

   ```python
   def test_doc_has_kind(hard):
       """Every document has a kind."""
       hard("""SELECT id AS record, 'no kind' AS problem FROM records
           WHERE kind = 'doc' AND json_extract(data, '$.kind') IS NULL""")
   ```

3. Run it. No hit: keep it hard. Hits that the same change cannot fix: make it a ratchet and put its count in
   baseline.toml.

Budget: the whole run takes about a minute on the full tree; it warns over 120 s and fails over 300 s, when
both the clock and the computing time (the run and its workers together) are over it: a busy computer does not fail it.
`--durations=5` names the slow tests.
