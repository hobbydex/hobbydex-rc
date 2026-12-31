"""No entry twice in one record's lists: what a UNIQUE index on (record, entry) would refuse."""


def test_list_entry_unique(hard):
    """No entry twice in a record's documents, aliases, numbers, former_ids, former_numbers, listed_as, releases,
    kits, parts or requires (aliases ignore case)."""
    hard("""SELECT owner AS record, field || ' lists ' || min(value) || ' ' || count(*) || ' times' AS problem
        FROM list_values GROUP BY owner, field, CASE WHEN field = 'aliases' THEN lower(value) ELSE value END
        HAVING count(*) > 1""")


def test_link_url_unique(hard):
    """No page twice in a record's links (scheme, www., trailing slash, fragment and the encoding of its letters
    ignored): keep one row, with the
    fields of both."""
    hard("""SELECT owner AS record, 'links lists ' || min(url) || ' ' || count(*) || ' times' AS problem
        FROM links WHERE nurl IS NOT NULL GROUP BY owner, nurl HAVING count(*) > 1""")


def test_fits_row_unique(hard):
    """No two fits rows of a part that make the same claim (the same kit, type, releases, car and replaced part):
    one row, the other sources in notes."""
    hard("""SELECT owner AS record, 'fits names ' || json_extract(row, '$.kit') || ' (' ||
        coalesce(json_extract(row, '$.type'), '-') || ') ' || count(*) || ' times' AS problem
        FROM list_rows WHERE field = 'fits'
        GROUP BY owner, json_extract(row, '$.kit'), json_extract(row, '$.type'), json_extract(row, '$.releases'),
          json_extract(row, '$.car'), json_extract(row, '$.replaces') HAVING count(*) > 1""")


def test_includes_item_unique(ratchet):
    """No part or spec twice in a part's includes with the same notes: one row, its qty the total."""
    ratchet("includes-item-unique", """SELECT owner AS record, 'includes lists ' || coalesce(json_extract(row, '$.part'), json_extract(row, '$.spec'))
        || ' ' || count(*) || ' times' AS problem
        FROM list_rows WHERE field = 'includes' AND coalesce(json_extract(row, '$.part'), json_extract(row, '$.spec')) IS NOT NULL
        GROUP BY owner, json_extract(row, '$.part'), json_extract(row, '$.spec'), json_extract(row, '$.notes')
        HAVING count(*) > 1""")


def test_contains_one_role(ratchet):
    """A part has one role on a release: in the box (kit), an option, or only named (listed). hobbydex-tools
    tools/contains_rows.py one_role keeps it on every write; where two papers of the car give kit and option it leaves
    both rows and names them, and they show up here for a person to settle. A listed row whose notes give a reason may
    stand beside another role. The baseline is the Inferno GT3 (33010), whose list has IF482 and IF489 under both
    headings."""
    ratchet("contains-one-role", """SELECT owner AS record, 'contains ' || json_extract(row, '$.part') || ' as ' ||
        group_concat(DISTINCT json_extract(row, '$.role')) AS problem
        FROM list_rows WHERE field = 'contains' AND NOT (json_extract(row, '$.role') = 'listed' AND json_extract(row, '$.notes') IS NOT NULL)
        GROUP BY owner, json_extract(row, '$.part') HAVING count(DISTINCT json_extract(row, '$.role')) > 1""")


def test_contains_one_paper(ratchet):
    """A part that has its role from one paper has no second row with the same role from another: the second paper adds
    nothing (hobbydex-tools tools/contains_rows.py collapse). Rows of one paper for different steps are fine."""
    ratchet("contains-one-paper", """SELECT owner AS record, 'contains ' || json_extract(row, '$.part') || ' as ' ||
        json_extract(row, '$.role') || ' from ' || count(DISTINCT coalesce(json_extract(row, '$.source'), '-')) || ' papers' AS problem
        FROM list_rows WHERE field = 'contains'
        GROUP BY owner, json_extract(row, '$.part'), json_extract(row, '$.role')
        HAVING count(DISTINCT coalesce(json_extract(row, '$.source'), '-')) > 1""")


def test_contains_row_unique(ratchet):
    """No part twice in a release's contains with the same role, source and step: one row per part and source, its
    qty summed over the steps (docs/schema.md "release")."""
    ratchet("contains-row-unique", """SELECT owner AS record, 'contains lists ' || json_extract(row, '$.part') || ' (' ||
        json_extract(row, '$.role') || ', ' || coalesce(json_extract(row, '$.source'), '-') || ') ' || count(*) || ' times' AS problem
        FROM list_rows WHERE field = 'contains'
        GROUP BY owner, json_extract(row, '$.part'), json_extract(row, '$.role'), json_extract(row, '$.source'),
          json_extract(row, '$.step') HAVING count(*) > 1""")
