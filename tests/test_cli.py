"""Exercise the same zero-install command that people run from a ZIP."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "examples/codex.toml"
VS = ROOT / "examples/vscode.json"
CC = ROOT / "examples/claude.json"


def invoke(*args):
    return subprocess.run(
        [sys.executable, "-I", "-B", str(ROOT / "preflight.py"), *map(str, args)],
        capture_output=True, timeout=25, encoding="utf-8", check=False,
    )


class CliTests(unittest.TestCase):
    def test_equivalent_clients(self):
        run = invoke(SRC, CC, "--strict", "--json")
        self.assertEqual(run.returncode, 0, run.stderr)
        rows = json.loads(run.stdout)["servers"]
        self.assertEqual([r["state"] for r in rows], ["unchanged"] * 3)
        self.assertFalse(any(r["findings"] for r in rows))

    def test_migration_report(self):
        run = invoke(SRC, VS, "--lang", "zh")
        self.assertEqual(run.returncode, 1)
        self.assertIn("#1 -> #2", run.stdout)
        self.assertIn("#3 -> -", run.stdout)
        self.assertIn("占位符", run.stdout)
        self.assertIn("server_removed", run.stdout)
        for value in ("demo-tools", "example.invalid", "DEMO_MODE", "archive"):
            self.assertNotIn(value, run.stdout + run.stderr)

    def test_entire_section_disappeared(self):
        new = ROOT / "examples/after-update.toml"
        self.assertEqual(invoke(SRC, new).returncode, 2)
        run = invoke(SRC, new, "--target-format", "codex", "--json")
        self.assertEqual(run.returncode, 1)
        self.assertEqual([s["state"] for s in json.loads(run.stdout)["servers"]], ["removed"] * 3)

    def test_warning_is_optional_and_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "private_fixture.json"
            path.write_text('{"mcpServers":{"private_fixture":{"command":"not_run",'
                            '"env":{"API_KEY":"${PRIVATE_VARIABLE}"}}}}', encoding="utf-8")
            for flags, expected in (([], 0), (["--strict"], 1)):
                run = invoke(path, path, "--json", *flags)
                self.assertEqual(run.returncode, expected)
                self.assertIn("placeholder_review", run.stdout)
                for marker in ("private_fixture", "not_run", "PRIVATE_VARIABLE", "API_KEY"):
                    self.assertNotIn(marker, run.stdout + run.stderr)

    def test_bad_input_cannot_leak(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "private_fixture.json"
            for content in (None, b'{"private_fixture":', b"\xff", b"x" * (1024 * 1024 + 1)):
                if content is not None:
                    path.write_bytes(content)
                run = invoke(SRC, path, "--json")
                self.assertEqual(run.returncode, 2)
                self.assertEqual(run.stdout, "")
                self.assertNotIn("private_fixture", run.stderr)
                self.assertNotIn("Traceback", run.stderr)

    def test_bad_option_and_non_file(self):
        for bad in (["--private_fixture"], [SRC, ROOT], [SRC, r"\\example.invalid\share\private_fixture"]):
            run = invoke(*bad)
            self.assertEqual(run.returncode, 2)
            self.assertNotIn("private_fixture", run.stderr)
            self.assertNotIn("Traceback", run.stderr)

    def test_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            link = Path(tmp) / "private_fixture"
            try:
                link.symlink_to(SRC)
            except OSError:
                self.skipTest("Local account cannot create symlinks")
            run = invoke(SRC, link)
            self.assertEqual(run.returncode, 2)
            self.assertNotIn("private_fixture", run.stderr)


if __name__ == "__main__":
    unittest.main()
