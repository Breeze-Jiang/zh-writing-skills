from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.scan_sources import ScanConfig, scan_root


class ScanSourcesTests(unittest.TestCase):
    def test_directory_scan_is_sorted_and_hashes_small_text(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "b.md").write_text("# B\n", encoding="utf-8")
            (root / "a.py").write_text("print('a')\n", encoding="utf-8")

            result = scan_root(root, ScanConfig())

            self.assertEqual(result["schema_version"], "zh-writing.scan/v1")
            self.assertEqual(result["status"], "complete")
            self.assertEqual([item["path"] for item in result["files"]], ["a.py", "b.md"])
            self.assertTrue(all(len(item["sha256"]) == 64 for item in result["files"]))

    def test_single_file_never_scans_siblings(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            chosen = root / "chosen.md"
            chosen.write_text("chosen", encoding="utf-8")
            (root / "secret-sibling.txt").write_text("sk-live-secret", encoding="utf-8")

            result = scan_root(chosen, ScanConfig())

            self.assertEqual(result["root"], {"kind": "file", "display": ".", "selection": "chosen.md"})
            self.assertEqual([item["path"] for item in result["files"]], ["chosen.md"])

    def test_default_exclusion_can_be_explicitly_restored(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".git").mkdir()
            (root / ".git" / "config").write_text("[core]\n", encoding="utf-8")

            excluded = scan_root(root, ScanConfig())
            restored = scan_root(root, ScanConfig(include_excluded=frozenset({".git"})))

            self.assertEqual(excluded["files"], [])
            self.assertIn(".git", {item["path"] for item in excluded["exclusions"]})
            self.assertEqual([item["path"] for item in restored["files"]], [".git/config"])

    def test_output_root_is_excluded_without_excluding_same_named_source(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output_root = root / "nested" / "task-output"
            output_root.mkdir(parents=True)
            (output_root / "generated.md").write_text("generated", encoding="utf-8")
            source_dir = root / "elsewhere" / "task-output"
            source_dir.mkdir(parents=True)
            (source_dir / "source.md").write_text("source", encoding="utf-8")

            result = scan_root(root, ScanConfig(output_root=output_root))

            self.assertIn("nested/task-output", {item["path"] for item in result["exclusions"]})
            self.assertIn("elsewhere/task-output/source.md", {item["path"] for item in result["files"]})

    def test_invalid_root_uses_error_envelope(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = scan_root(Path(directory) / "missing", ScanConfig())

            self.assertEqual(result["status"], "error")
            self.assertIsNone(result["root"])
            self.assertEqual(result["errors"][0]["code"], "invalid_root")

    def test_binary_encoding_and_non_utf8_text_are_reported(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "binary.dat").write_bytes(b"\x00\x01\x02")
            (root / "latin.txt").write_bytes("café".encode("latin-1"))

            result = scan_root(root, ScanConfig())
            files = {item["path"]: item for item in result["files"]}

            self.assertEqual(files["binary.dat"]["encoding"]["status"], "binary")
            self.assertEqual(files["latin.txt"]["encoding"]["status"], "text")
            self.assertEqual(files["latin.txt"]["encoding"]["name"], "latin-1")

    def test_limits_and_sensitive_findings_are_sanitized(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "a.txt").write_text("api_key = sk-abcdefghijklmnopqrstuvwxyz123456\n", encoding="utf-8")
            (root / "b.txt").write_text("second", encoding="utf-8")

            limited = scan_root(root, ScanConfig(max_files=1, max_hash_bytes=1))
            finding = limited["files"][0]["sensitive_findings"][0]

            self.assertEqual(limited["status"], "partial")
            self.assertEqual(limited["files"][0]["hash_status"], "skipped_size")
            self.assertEqual(finding["kind"], "secret.api_key")
            self.assertEqual(finding["confidence"], "high")
            self.assertNotIn("abcdefghijklmnopqrstuvwxyz", json.dumps(limited))
            self.assertIn("file_limit", {item["code"] for item in limited["errors"]})

    def test_cli_emits_only_json_and_exit_codes(self) -> None:
        root = Path(__file__).parent / "fixtures" / "learning-known-answer" / "input"
        completed = subprocess.run(
            [sys.executable, "scripts/scan_sources.py", str(root)],
            cwd=Path(__file__).parents[1],
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(completed.returncode, 0)
        payload = json.loads(completed.stdout)
        self.assertEqual(payload["schema_version"], "zh-writing.scan/v1")
        self.assertEqual(completed.stderr, "")


if __name__ == "__main__":
    unittest.main()
