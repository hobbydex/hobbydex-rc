"""Documents: one record per product page and per video, and the fields every document needs."""
import json

from rules import (NON_ENGLISH, OWN_LANGUAGE_FILES, fits_another_car, foreign_kits, paper_words, placeholder_title,
                   same_number_cars)



def test_doc_has_url_or_page(ratchet):
    """A document names where it is: a url or a page (a document with neither cannot be checked or linked). An owner
    report (docs/schema.md "Owner reports") is its own source and has no page, and neither has the owner's own scan or
    copy of a paper that is not online (owner_copy)."""
    ratchet("doc-no-url-or-page", """SELECT id AS record, 'no url and no page' AS problem FROM records
        WHERE kind = 'doc' AND json_extract(data, '$.url') IS NULL AND json_extract(data, '$.page') IS NULL
          AND json_extract(data, '$.kind') IS NOT 'owner_report' AND NOT truthy(json_extract(data, '$.owner_copy'))""")


def test_product_page_url_unique(ratchet):
    """One product_page document per page: documents of kind product_page whose url is the same page (scheme, www.,
    trailing slash and fragment ignored) are one document that lists every release, kit and part it shows; merge them
    (the other ids in former_ids) and keep every field. Files listed on one downloads page share its url, so other
    kinds are not held to this."""
    ratchet("product-page-url-unique", """SELECT min(id) AS record,
        count(*) || ' product_page documents share the url ' || nurl || ': ' || group_concat(id, ', ') AS problem
        FROM docs WHERE kind = 'product_page' AND nurl IS NOT NULL GROUP BY nurl HAVING count(*) > 1""")


def test_video_id_unique(hard):
    """One document per YouTube video: two documents that point to the same video id are one document (merge them,
    the other id in former_ids, and keep every field)."""
    hard("""SELECT min(id) AS record, count(*) || ' documents are the video ' || video || ': ' || group_concat(id, ', ') AS problem
        FROM docs WHERE video IS NOT NULL AND kind = 'video' GROUP BY video HAVING count(*) > 1""")


def test_doc_placeholder_title(ratchet, db):
    """A document title is not only item numbers and does not repeat one ("Tamiya 43501 43501"): the importer's
    placeholder; the name comes from a maker page (title_source), or the number stays once."""
    rows = db.execute("""SELECT id, json_extract(data, '$.title') FROM records WHERE kind = 'doc'
        AND json_extract(data, '$.title') REGEXP '\\d'""")
    ratchet("doc-placeholder-title", [(d, f"title {t!r}") for d, t in rows if placeholder_title(t)])


def test_manual_shared_through_unknown_kit(hard):
    """Releases of a catch-all kit (kit/<brand>/unknown-...) share no chassis: a manual listed by a fan site goes to the
    one release it is for, never to the others of that kit."""
    # both sides first: a planner that joins the release by its kind reads every release for every listed row
    hard("""WITH unknown AS MATERIALIZED (SELECT id, json_extract(data, '$.kit') AS kit FROM records
            WHERE kind = 'release' AND json_extract(data, '$.kit') LIKE 'kit/%/unknown%'),
          listed AS MATERIALIZED (SELECT d.id AS doc, e.value AS release FROM records d, json_each(d.data, '$.releases') e
            WHERE d.kind = 'doc' AND json_extract(d.data, '$.publisher') = 'company/rcscrapyard')
        SELECT doc AS record, count(*) || ' releases of ' || kit || ' share it' AS problem
        FROM listed JOIN unknown ON unknown.id = listed.release GROUP BY doc, kit HAVING count(*) > 1""", name="manual-shared-through-unknown-kit")


def test_manual_kit_of_no_release(hard, db):
    """A manual or exploded view that lists releases names no kit that is foreign to it: a kit of `kits` is the kit of one
    of its releases, or the document's title, id, file or address says the kit's name or a number of it. A parts list
    may cover a brand's whole range and is not held to this."""
    kits = dict(db.execute("SELECT id, coalesce(json_extract(data, '$.name'), '') FROM records WHERE kind = 'kit'"))
    kit_of, numbers, own = {}, {}, {}
    for rid, kit, number, docs in db.execute("""SELECT id, json_extract(data, '$.kit'), json_extract(data, '$.number'),
            json_extract(data, '$.documents') FROM records WHERE kind = 'release'"""):
        kit_of[rid] = kit
        if number:
            numbers.setdefault(kit, set()).add(number)
        for d in json.loads(docs or "[]"):
            own.setdefault(d, set()).add(kit)
    rows = []
    for did, data in db.execute("""SELECT id, data FROM records WHERE kind = 'doc' AND json_extract(data, '$.kits') IS NOT NULL
            AND json_extract(data, '$.kind') IN ('manual', 'exploded_view', 'supplement')"""):
        doc = json.loads(data)
        mine = own.get(did, set()) | {kit_of.get(r) for r in doc.get("releases") or []}
        if mine - {None}:
            rows += [(did, f"names {k}, which none of its releases has") for k in foreign_kits(doc, mine, kits, numbers)]
    hard(rows, name="manual-kit-of-no-release")


def test_document_of_another_car(hard, db):
    """Two cars of one brand on different platforms can carry the same number (Team Associated's 7038 is the RC10T3 Team
    Kit and the SC10.2). A document and the release it is linked to, on either record, are such a mix-up when the
    document's title, file, page or address names the other car better. Take the link off both records, and add the pair
    to tools/data/manual_release_rejects.tsv of hobbydex-tools, or the nightly linker puts it back."""
    platforms = dict(db.execute("SELECT id, json_extract(data, '$.name') FROM records WHERE kind = 'kit'"))
    cars = {i: json.loads(d) for i, d in db.execute("SELECT id, data FROM records WHERE kind = 'release'")}
    twins = same_number_cars(cars, platforms)
    docs = {i: json.loads(d) for i, d in db.execute("SELECT id, data FROM records WHERE kind = 'doc'")}
    pairs = {(d, r) for d, doc in docs.items() for r in doc.get("releases") or [] if r in twins}
    pairs |= {(d, r) for r in twins for d in cars[r].get("documents") or [] if d in docs}
    rows = [(d, f"is linked to {r}, but names {other}, a car of the same number") for d, r in sorted(pairs)
            if (other := fits_another_car(twins, r, paper_words(docs[d])))]
    hard(rows, name="document-of-another-car")


def test_manual_and_car_name_each_other(hard):
    """A manual, parts list or exploded view that lists a car in `releases` stands in that car's `documents`, and the other way
    round: the contents of a car are read from its own documents, so a link on one side only leaves the car empty."""
    hard("""WITH papers AS MATERIALIZED (SELECT id FROM records WHERE kind = 'doc'
              AND json_extract(data, '$.kind') IN ('manual', 'part_list', 'exploded_view')),
          named AS MATERIALIZED (SELECT v.owner AS doc, v.value AS car FROM list_values v JOIN papers p ON p.id = v.owner WHERE v.field = 'releases'),
          listed AS MATERIALIZED (SELECT v.value AS doc, v.owner AS car FROM list_values v JOIN papers p ON p.id = v.value
              WHERE v.field = 'documents' AND v.owner LIKE 'release/%')
        SELECT doc AS record, 'names ' || car || ', which does not list it' AS problem FROM (SELECT * FROM named EXCEPT SELECT * FROM listed)
        UNION ALL
        SELECT car AS record, 'lists ' || doc || ', which does not name it' AS problem FROM (SELECT * FROM listed EXCEPT SELECT * FROM named)""",
         name="manual-car-one-way")


def test_horizon_doc_no_page(ratchet):
    """A document of a Horizon Hobby brand names the maker page that lists it (page). A product_page or owner_report
    is itself the page, a video has none, and a catalog is a site-level record."""
    ratchet("horizon-doc-no-page", """SELECT d.id AS record, 'no page' AS problem FROM records d
        JOIN records b ON b.id = json_extract(d.data, '$.brand') AND b.kind = 'brand'
        WHERE d.kind = 'doc' AND json_extract(b.data, '$.owner') = 'company/horizon-hobby'
          AND NOT truthy(json_extract(d.data, '$.page'))
          AND coalesce(json_extract(d.data, '$.kind'), '') NOT IN ('product_page', 'owner_report', 'video', 'catalog')""")


def test_no_shorts_address(hard):
    """No YouTube Short enters the data (owner, 2026-11-18: "No short should enter our database"): no record names a
    youtube.com/shorts/ address (a video document's url, an announced_source or seen_by_source, any field). A Short is a
    video the channel published as a Short (owner, 2026-11-20: "the short portrait videos that are specific in the
    youtube app. Not a short normal video"); whether a watch?v= video is one is decided by the tools
    (import_brand_videos.short_signal: the channel's Shorts and long-form playlists first, then the watch page, then a
    #shorts tag), which never write one. Neither a length nor a #shorts tag in a title of a long-form upload makes a
    Short, so neither is checked here."""
    hard("""SELECT id AS record, 'names a YouTube Shorts address' AS problem FROM records
        WHERE data LIKE '%youtube.com/shorts/%'""", name="video-shorts-url")


def test_video_has_date(hard):
    """Every video document has the date the video was published (from the channel page)."""
    hard("""SELECT id AS record, 'video with no date' AS problem FROM records WHERE kind = 'doc'
        AND json_extract(data, '$.kind') = 'video' AND NOT truthy(json_extract(data, '$.date'))""", name="video-no-date")


def test_title_language(ratchet):
    """A document title is English: one with Dutch, French, Spanish or German words is renamed from an English source
    copy (never translated on a guess). A maker's file in its own language (manual, setup sheet ...) keeps its
    printed name."""
    ratchet("title-language", f"""SELECT id AS record, 'title ' || json_extract(data, '$.title') AS problem
        FROM records WHERE kind = 'doc' AND coalesce(json_extract(data, '$.kind'), '') NOT IN {OWN_LANGUAGE_FILES!r}
          AND json_extract(data, '$.title') REGEXP '{NON_ENGLISH}'""")
