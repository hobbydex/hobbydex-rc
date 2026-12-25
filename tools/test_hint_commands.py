"""The checks of this repository tell people which file or command of hobbydex-tools to use ("run ... first", "fix the
reader (hobbydex-tools tools/x.py)"): each one they name exists. A linker is run as `hobbydex-link run <script>`.

Reads the hobbydex-tools checkout HOBBYDEX_TOOLS names (its ship_pr.py sets it); without one that part is skipped.

    HOBBYDEX_TOOLS=<tools> python3 -I tools/test_hint_commands.py
"""
import glob
import os
import re
import tomllib
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.environ.get("HOBBYDEX_TOOLS", "")
GAP = r"[\s#\"']+"   # a line end within a comment, a docstring or a string in parts
FILE = re.compile(rf"(?:<tools>/|\bhobbydex-tools{GAP})((?:tools|tests|rust|docs|deploy)/[\w./-]*\w)")
COMMAND = re.compile(rf"\bhobbydex-link{GAP}run{GAP}(\w+(?:\.py)?)")


def named(text):
    """([file of hobbydex-tools], [linker]) a source text names."""
    return FILE.findall(text), COMMAND.findall(text)


def linkers():
    """Every name `hobbydex-link run` takes: the script a rule file stands for, or the rule file's own name."""
    out = set()
    for path in glob.glob(os.path.join(TOOLS, "tools", "data", "linkers", "*.toml")):
        with open(path, "rb") as f:
            script = tomllib.load(f).get("linker", {}).get("script")
        out |= {os.path.basename(path)[:-len(".toml")]} | ({script} if script else set())
    return out


class HintCommands(unittest.TestCase):
    def test_what_is_read_as_a_hint(self):
        self.assertEqual(named('run "\n  "python3 -I <tools>' + '/tools/link_x.py first"'), (["tools/link_x.py"], []))
        self.assertEqual(named("(hobbydex-tools" + "\n    tools/a_b.py, or c)"), (["tools/a_b.py"], []))
        self.assertEqual(named("Start hobbydex-link" + " run\n    link_x.py for the brand"), ([], ["link_x.py"]))

    @unittest.skipUnless(os.path.isdir(os.path.join(TOOLS, "tools", "data", "linkers")), "HOBBYDEX_TOOLS names no hobbydex-tools checkout")
    def test_every_file_and_linker_the_checks_name_exists(self):
        known, gone, seen = linkers(), [], 0
        for path in sorted(glob.glob(os.path.join(ROOT, "tools", "*.py")) + glob.glob(os.path.join(ROOT, "tests", "invariants", "*.py"))):
            if os.path.samefile(path, __file__):
                continue
            with open(path, encoding="utf-8") as f:
                files, commands = named(f.read())
            seen += len(files) + len(commands)
            where = os.path.relpath(path, ROOT)
            gone += [f"{where}: {p}" for p in files if not os.path.exists(os.path.join(TOOLS, p))]
            gone += [f"{where}: hobbydex-link run {c}" for c in commands if c not in known]
        self.assertGreater(seen, 0)
        self.assertEqual(gone, [])


if __name__ == "__main__":
    unittest.main()
