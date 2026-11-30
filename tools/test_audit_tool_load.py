"""A hobbydex-tools module that is there but fails to load makes the checks that need it fail, never fall back.

The audit runs on a small data tree with a stand-in tools checkout: its tools/manual_link_rules.py raises on import
(as it did with "No module named 'layout'"). manual-unlinked then has no count and an error, the run exits 1 and stderr
names the module; the same tree with a working module counts the cached file and exits 0. An absent module is a skip.

    python3 -I tools/test_audit_tool_load.py
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("audit", os.path.join(HERE, "audit.py"))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)

RECORDS = {
    "brands/acme.toml": 'id = "brand/acme"\nname = "Acme"\n',
    "kits/acme-k1.toml": 'id = "kit/acme-k1"\nname = "K1"\nbrand = "brand/acme"\n',
    "releases/acme-100.toml": 'id = "release/acme-100"\nname = "K1"\nbrand = "brand/acme"\nkit = "kit/acme-k1"\nnumber = "100"\n',
    "parts/acme-200.toml": 'id = "part/acme-200"\nname = "Screw"\nbrand = "brand/acme"\nnumber = "200"\n',
    "documents/acme-other.toml": 'id = "doc/acme-other"\ntitle = "Other"\nbrand = "brand/acme"\nkind = "manual"\n',
}
BROKEN = "raise ModuleNotFoundError(\"No module named 'layout'\")\n"
WORKING = "def kind_from_name(stem):\n    return 'manual'\n"


def tree(tmp, rules):
    """A data tree (tools/ links to this checkout's tools, so the audit's RC is tmp) and a tools checkout whose
    manual_link_rules.py is `rules` (None: absent), with one cached manual. Returns the tools root."""
    for rel, text in RECORDS.items():
        os.makedirs(os.path.dirname(os.path.join(tmp, "data", rel)), exist_ok=True)
        with open(os.path.join(tmp, "data", rel), "w", encoding="utf-8") as fh:
            fh.write(text)
    os.symlink(HERE, os.path.join(tmp, "tools"))
    root = os.path.join(tmp, "hobbytools")
    os.makedirs(os.path.join(root, "tools"))
    os.makedirs(os.path.join(root, "cache", "manuals", "acme"))
    with open(os.path.join(root, "cache", "manuals", "acme", "100-manual.pdf"), "wb") as fh:
        fh.write(b"%PDF-1.4 stand-in")
    if rules is not None:
        with open(os.path.join(root, "tools", "manual_link_rules.py"), "w", encoding="utf-8") as fh:
            fh.write(rules)
    return root


def run(rules):
    with tempfile.TemporaryDirectory() as tmp:
        root = tree(tmp, rules)
        out = os.path.join(tmp, "audit.json")
        env = {k: v for k, v in os.environ.items() if k not in ("HOBBYDEX_RC", "TRACEPARENT", "HOBBYDEX_CRAWL_DB")}
        proc = subprocess.run([sys.executable, "-I", os.path.join(tmp, "tools", "audit.py"), "--tools", root,
                               "--json", out], capture_output=True, text=True, env=env, timeout=600)
        with open(out, encoding="utf-8") as fh:
            return proc, json.load(fh)


def test_load_failure_fails_the_check():
    proc, res = run(BROKEN)
    assert proc.returncode == 1, (proc.returncode, proc.stderr[-2000:])
    got = res["manual-unlinked"]
    assert got["count"] is None and got["all"] == [], got
    assert "tools/manual_link_rules.py (ModuleNotFoundError: No module named 'layout') failed to load" in got["error"], got
    assert "error: check manual-unlinked failed" in proc.stderr, proc.stderr[-2000:]
    assert "manual-unlinked" in proc.stdout and "FAILED" in proc.stdout


def test_working_module_counts():
    proc, res = run(WORKING)
    assert proc.returncode == 0, (proc.returncode, proc.stderr[-2000:])
    got = res["manual-unlinked"]
    assert got["count"] == 1 and got["all"] == ["manuals/acme/100-manual.pdf"] and "error" not in got, got


def test_absent_module_skips_the_check():
    proc, res = run(None)
    assert proc.returncode == 0, (proc.returncode, proc.stderr[-2000:])
    got = res["manual-unlinked"]
    assert got["count"] is None and "not found" in got["fix"] and "error" not in got, got


def test_load_tool_module_records_the_error():
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "tools"))
        with open(os.path.join(tmp, "tools", "broken.py"), "w", encoding="utf-8") as fh:
            fh.write(BROKEN)
        errors = {}
        assert audit.load_tool_module(tmp, "broken", errors) is None
        assert errors == {"broken": "ModuleNotFoundError: No module named 'layout'"}
        assert audit.load_tool_module(tmp, "absent", errors) is None and "absent" not in errors   # absent: a skip
        assert os.path.join(tmp, "tools") not in sys.path
        assert audit.load_failed({"load_errors": errors}, "absent") is None
        assert "tools/broken.py" in audit.load_failed({"load_errors": errors}, "absent", "broken")


if __name__ == "__main__":
    test_load_tool_module_records_the_error()
    test_load_failure_fails_the_check()
    test_working_module_counts()
    test_absent_module_skips_the_check()
    print("ok")
