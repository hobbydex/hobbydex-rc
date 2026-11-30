"""audit.maker_page_checks: maker-page-unlinked and maker-link-page-gone come from the maker link writer's dry run
(hobbydex-tools cache/bin/hobbydex-linkmaker --dry-run --json); a missing binary or a failed run gives no count.

    python3 -I tools/test_audit_maker_pages.py
"""
import atexit
import json
import os
import shutil
import stat
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audit  # noqa: E402

REPORT = {"brands": {"brand/acme": {"parts": 15, "linked": 2}, "brand/bolt": {"parts": 1, "linked": 0}},
          "gone": {"brand/acme": 3}, "archived": {}, "kinded": {}, "files": [], "ambiguous": [],
          "sample": [["brand/acme", "AC-1", "Thing", "AC-1 Thing", "https://acme.example/p/ac-1", "data/parts/acme/ac-1.toml"],
                     ["brand/acme", "AC-2", "Other", "AC-2 Other", "https://acme.example/p/ac-2", "data/parts/acme/ac-2.toml"]]}


def tools_with(script):
    root = tempfile.mkdtemp(prefix="audit-maker-pages-")
    atexit.register(shutil.rmtree, root, True)
    os.makedirs(os.path.join(root, "cache", "bin"))
    if script is not None:
        path = os.path.join(root, "cache", "bin", "hobbydex-linkmaker")
        with open(path, "w") as f:
            f.write("#!/bin/sh\n" + script)
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
    return root


def test_counts_from_the_dry_run():
    out = json.dumps(REPORT).replace("'", "'\\''")
    got = audit.maker_page_checks(tools_with(f"test \"$1 $2\" = '--dry-run --json' || exit 9\necho '{out}'\n"), 1)
    unlinked, gone = got["maker-page-unlinked"], got["maker-link-page-gone"]
    assert unlinked["count"] == 2, unlinked
    assert unlinked["examples"] == [{"id": "AC-1", "url": "https://acme.example/p/ac-1"}]
    assert unlinked["all"] == ["AC-1", "AC-2"]
    assert unlinked["per_brand"] == [("brand/acme", 2)]
    assert gone["count"] == 3 and gone["per_brand"] == [("brand/acme", 3)]


def test_missing_binary_gives_no_count():
    got = audit.maker_page_checks(tools_with(None), 5)
    for name in ("maker-page-unlinked", "maker-link-page-gone"):
        assert got[name]["count"] is None and "not found" in got[name]["fix"] and "error" not in got[name]


def test_failed_run_gives_no_count():
    got = audit.maker_page_checks(tools_with("echo 'linkmaker: no crawl queue' >&2\nexit 1\n"), 5)
    for name in ("maker-page-unlinked", "maker-link-page-gone"):
        assert got[name]["count"] is None
        assert "failed (exit 1): linkmaker: no crawl queue" in got[name]["fix"]
        assert "failed (exit 1)" in got[name]["error"]   # an error of the run (exit 1), not a skip


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
