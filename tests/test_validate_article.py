from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.validate_article import load_policy, validate_article


class ValidateArticleTests(unittest.TestCase):
    def write_article(self, root: Path, text: str, name: str = "articles/csdn.md") -> Path:
        article = root / name
        article.parent.mkdir(parents=True, exist_ok=True)
        article.write_text(text, encoding="utf-8")
        return article

    def write_policy(self, root: Path, platform: str = "csdn", rules: dict | None = None) -> Path:
        policy = {
            "schema_version": "zh-writing.platform/v1",
            "platform": platform,
            "rules": rules or {"toc": {"heading_level": 2, "max_major_items": 12}},
        }
        path = root / "rules.md"
        path.write_text("```json\n" + json.dumps(policy) + "\n```\n", encoding="utf-8")
        return path

    def test_policy_is_loaded_from_one_fenced_json_block(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            rules = Path(directory) / "platform-csdn.md"
            rules.write_text(
                "```json\n"
                '{"schema_version":"zh-writing.platform/v1","platform":"csdn",'
                '"rules":{"toc":{"heading_level":2,"max_major_items":12}}}\n'
                "```\n",
                encoding="utf-8",
            )
            self.assertEqual(load_policy(rules, "csdn")["rules"]["toc"]["max_major_items"], 12)

    def test_invalid_and_duplicate_policy_blocks_raise_value_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rules.md"
            path.write_text("```json\n{}\n```\n```json\n{}\n```\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_policy(path, "csdn")

    def test_article_outside_task_root_returns_error_envelope(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            task_root = root / "task"
            task_root.mkdir()
            outside = root / "outside.md"
            outside.write_text("# outside\n", encoding="utf-8")
            result = validate_article(outside, task_root, "csdn", None, None)
            self.assertEqual(result["status"], "error")
            self.assertIsNone(result["article"])
            self.assertEqual(result["errors"][0]["rule_id"], "cli.article_outside_task_root")

    def test_local_image_escape_is_blocking(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            task_root = Path(directory) / "task"
            task_root.mkdir()
            article = self.write_article(task_root, "![x](../../secret.png)\n")
            result = validate_article(article, task_root, "csdn", None, None)
            self.assertEqual(result["status"], "fail")
            self.assertEqual({item["rule_id"] for item in result["errors"]}, {"image.path_escape"})

    def test_peer_identical_is_blocking(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "task"
            root.mkdir()
            csdn = self.write_article(root, "# Same\n")
            juejin = self.write_article(root, "# Same\n", "articles/juejin.md")
            result = validate_article(csdn, root, "csdn", None, juejin)
            self.assertIn("peer.identical", {item["rule_id"] for item in result["errors"]})

    def test_arbitrary_slug_without_policy_runs_generic_checks(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "task"
            root.mkdir()
            article = self.write_article(root, "# Valid\n")
            result = validate_article(article, root, "dev-to", None, None)
            self.assertEqual(result["status"], "pass")
            self.assertEqual(result["platform"], "dev-to")
            self.assertIn("platform_policy", {item["check_id"] for item in result["checks_skipped"]})

    def test_synthetic_policy_applies_platform_rules(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "task"
            root.mkdir()
            article = self.write_article(root, "# H1\n## One\n## Two\n")
            rules = self.write_policy(root, "third-platform", {"toc": {"heading_level": 2, "max_major_items": 1}})
            result = validate_article(article, root, "third-platform", rules, None)
            self.assertIn("platform.toc", {item["rule_id"] for item in result["errors"]})

    def test_local_images_are_probed_and_remote_images_are_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "task"
            root.mkdir()
            image = root / "images" / "cover.png"
            image.parent.mkdir()
            # PNG signature + IHDR width/height; the validator only promises basic structure probing.
            image.write_bytes(
                b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + (1200).to_bytes(4, "big")
                + (675).to_bytes(4, "big") + b"\x08\x02\x00\x00\x00" + b"\x00\x00\x00\x00"
            )
            article = self.write_article(root, "![cover](../images/cover.png)\n![remote](https://example.com/a.png)\n")
            result = validate_article(article, root, "csdn", None, None)
            self.assertEqual(result["status"], "pass")
            self.assertEqual(result["metrics"]["local_images"], 1)
            self.assertIn("remote_image_reachability", {item["check_id"] for item in result["checks_skipped"]})

    def test_malformed_image_and_secret_are_blocking_without_leaking_value(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "task"
            root.mkdir()
            image = root / "images" / "bad.png"
            image.parent.mkdir()
            image.write_bytes(b"not a png")
            secret = "sk-abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJK"
            article = self.write_article(root, f"![x](../images/bad.png)\n{secret}\n")
            result = validate_article(article, root, "csdn", None, None)
            ids = {item["rule_id"] for item in result["errors"]}
            self.assertEqual(ids, {"image.invalid", "secret.high_confidence"})
            self.assertNotIn(secret, json.dumps(result))

    def test_warnings_do_not_change_exit_status(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "task"
            root.mkdir()
            article = self.write_article(root, "# All cases are always easy\n")
            result = validate_article(article, root, "csdn", None, None)
            self.assertEqual(result["status"], "pass")
            self.assertIn("wording.absolute", {item["rule_id"] for item in result["warnings"]})

    def test_peer_drift_is_reported_as_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "task"
            root.mkdir()
            article = self.write_article(root, "# A\n```py\nprint(1)\n```\nVersion 1.2\nhttps://a.example\n")
            peer = self.write_article(root, "# B\n```py\nprint(2)\n```\nVersion 2.0\nhttps://b.example\n", "articles/peer.md")
            result = validate_article(article, root, "csdn", None, peer)
            warning_ids = {item["rule_id"] for item in result["warnings"]}
            self.assertTrue({"peer.code_drift", "peer.number_drift"}.issubset(warning_ids))
            self.assertIn("peer.semantic_fact_validation", {item["check_id"] for item in result["checks_skipped"]})

    def test_cli_input_errors_use_exit_code_20_and_null_fields(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            article = root / "article.md"
            article.write_text("# A\n", encoding="utf-8")
            command = [sys.executable, "scripts/validate_article.py", str(article), "--platform", "Bad", "--task-root", str(root)]
            completed = subprocess.run(command, cwd=Path.cwd(), text=True, capture_output=True, check=False)
            payload = json.loads(completed.stdout)
            self.assertEqual(completed.returncode, 20)
            self.assertEqual(payload["status"], "error")
            self.assertIsNone(payload["platform"])
            self.assertIsNone(payload["article"])

    def test_other_input_errors_keep_only_verified_identity_fields(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            article = root / "article.md"
            article.write_text("# A\n", encoding="utf-8")
            missing_root = validate_article(article, root / "missing", "csdn", None, None)
            self.assertEqual(missing_root["status"], "error")
            self.assertEqual(missing_root["platform"], "csdn")
            self.assertIsNone(missing_root["article"])
            invalid_rules = root / "rules.md"
            invalid_rules.write_text("no policy", encoding="utf-8")
            invalid_policy = validate_article(article, root, "csdn", invalid_rules, None)
            self.assertEqual(invalid_policy["status"], "error")
            self.assertEqual(invalid_policy["article"], "article.md")

    def test_cli_pass_and_fail_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            article = root / "article.md"
            article.write_text("# A\n", encoding="utf-8")
            command = [sys.executable, "scripts/validate_article.py", str(article), "--platform", "csdn", "--task-root", str(root)]
            passed = subprocess.run(command, cwd=Path.cwd(), text=True, capture_output=True, check=False)
            self.assertEqual(passed.returncode, 0)
            article.write_text("![x](../outside.png)\n", encoding="utf-8")
            failed = subprocess.run(command, cwd=Path.cwd(), text=True, capture_output=True, check=False)
            self.assertEqual(failed.returncode, 10)
            self.assertEqual(json.loads(failed.stdout)["status"], "fail")


if __name__ == "__main__":
    unittest.main()
