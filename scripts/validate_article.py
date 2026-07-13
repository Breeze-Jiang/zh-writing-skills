from __future__ import annotations

import argparse
import json
import ntpath
import re
import struct
import sys
import xml.etree.ElementTree as ElementTree
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


SCHEMA_VERSION = "zh-writing.validate/v1"
PLATFORM_SCHEMA_VERSION = "zh-writing.platform/v1"
EXIT_CODES = {"pass": 0, "fail": 10, "input_error": 20, "internal_error": 30}
PLATFORM_SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,62}\Z")
FENCED_JSON = re.compile(r"(?ms)^```json[ \t]*\r?\n(.*?)^```[ \t]*$")
HEADING = re.compile(r"^(#{1,6})[ \t]+\S")
FENCE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})(.*)$")
IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
URL = re.compile(r'https?://[^\s)>"]+', re.IGNORECASE)
NUMBER_OR_VERSION = re.compile(r"(?<![\w.])v?\d+(?:\.\d+){0,3}(?![\w.])", re.IGNORECASE)
SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    re.compile(r"-----BEGIN(?: [A-Z]+)? PRIVATE KEY-----"),
    re.compile(r"(?i)\b(?:api[_-]?key|authorization|token)\s*[:=]\s*(?:bearer\s+)?[A-Za-z0-9_./+=-]{20,}"),
)
PLACEHOLDER = re.compile(r"(?i)\b(?:TODO|TBD|FIXME|XXX)\b|\{\{[^{}]+\}\}|\[\s*(?:insert|placeholder)[^\]]*\]")
ABSOLUTIST = re.compile(r"(?i)\b(?:always|never|guaranteed|best|all cases?)\b|一定|永远|绝对|百分之百")


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: str
    path: str | None
    line: int | None
    column: int | None
    message: str


def load_policy(rules_file: Path, platform: str) -> dict[str, Any]:
    """Load the only machine-readable policy block from a platform reference."""
    try:
        source = rules_file.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ValueError("rules file cannot be read") from exc
    blocks = FENCED_JSON.findall(source)
    if len(blocks) != 1:
        raise ValueError("rules file must contain exactly one fenced JSON block")
    try:
        policy = json.loads(blocks[0])
    except json.JSONDecodeError as exc:
        raise ValueError("policy JSON is invalid") from exc
    if not isinstance(policy, dict):
        raise ValueError("policy must be a JSON object")
    if policy.get("schema_version") != PLATFORM_SCHEMA_VERSION:
        raise ValueError("policy schema version is invalid")
    if policy.get("platform") != platform:
        raise ValueError("policy platform does not match")
    rules = policy.get("rules")
    if not isinstance(rules, dict):
        raise ValueError("policy rules must be an object")
    unknown = set(rules) - {"toc", "tags", "code", "forbidden_literals"}
    if unknown:
        raise ValueError("policy contains unsupported rules")

    toc = rules.get("toc")
    if toc is not None:
        if not isinstance(toc, dict) or set(toc) != {"heading_level", "max_major_items"}:
            raise ValueError("policy toc is invalid")
        level, maximum = toc["heading_level"], toc["max_major_items"]
        if isinstance(level, bool) or not isinstance(level, int) or not 1 <= level <= 6:
            raise ValueError("policy toc heading_level is invalid")
        if isinstance(maximum, bool) or not isinstance(maximum, int) or maximum < 0:
            raise ValueError("policy toc max_major_items is invalid")

    tags = rules.get("tags")
    if tags is not None:
        if not isinstance(tags, dict) or set(tags) != {"min", "max"}:
            raise ValueError("policy tags is invalid")
        minimum, maximum = tags["min"], tags["max"]
        if any(isinstance(value, bool) or not isinstance(value, int) or value < 0 for value in (minimum, maximum)):
            raise ValueError("policy tags bounds are invalid")
        if minimum > maximum:
            raise ValueError("policy tags min exceeds max")

    code = rules.get("code")
    if code is not None:
        if not isinstance(code, dict) or set(code) != {"warn_lines"}:
            raise ValueError("policy code is invalid")
        lines = code["warn_lines"]
        if isinstance(lines, bool) or not isinstance(lines, int) or lines < 0:
            raise ValueError("policy code warn_lines is invalid")

    literals = rules.get("forbidden_literals")
    if literals is not None and (not isinstance(literals, list) or not all(isinstance(item, str) for item in literals)):
        raise ValueError("policy forbidden_literals is invalid")
    return policy


def probe_local_image(path: Path) -> tuple[bool, str | None, tuple[int, int] | None]:
    """Perform a small, dependency-free structural probe for supported image formats."""
    try:
        data = path.read_bytes()
    except OSError:
        return False, "unreadable", None
    suffix = path.suffix.casefold()
    if suffix == ".png":
        if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
            return False, "malformed_png", None
        if struct.unpack(">I", data[8:12])[0] != 13:
            return False, "malformed_png", None
        width, height = struct.unpack(">II", data[16:24])
        if not width or not height:
            return False, "malformed_png", None
        return True, None, (width, height)
    if suffix in {".jpg", ".jpeg"}:
        if len(data) < 4 or data[:2] != b"\xff\xd8":
            return False, "malformed_jpeg", None
        position = 2
        while position + 9 <= len(data):
            if data[position] != 0xFF:
                position += 1
                continue
            while position < len(data) and data[position] == 0xFF:
                position += 1
            if position >= len(data):
                break
            marker = data[position]
            position += 1
            if marker in {0xD8, 0xD9} or 0xD0 <= marker <= 0xD7:
                continue
            if position + 2 > len(data):
                break
            length = struct.unpack(">H", data[position:position + 2])[0]
            if length < 2 or position + length > len(data):
                break
            if marker in {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}:
                if length < 7:
                    break
                height, width = struct.unpack(">HH", data[position + 3:position + 7])
                if width and height:
                    return True, None, (width, height)
                break
            position += length
        return False, "malformed_jpeg", None
    if suffix == ".svg":
        try:
            root = ElementTree.fromstring(data)
        except (ElementTree.ParseError, UnicodeError):
            return False, "malformed_svg", None
        if root.tag.rsplit("}", 1)[-1] != "svg":
            return False, "malformed_svg", None
        return True, None, None
    return False, "unsupported_image_type", None


def validate_peer(article: str, peer: str, path: str, peer_path: str) -> list[Finding]:
    if article == peer:
        return [Finding("peer.identical", "error", path, 1, 1, "peer article is byte-identical")]
    findings: list[Finding] = []
    article_blocks = re.findall(r"(?ms)^(`{3,}|~{3,}).*?^\1[ \t]*$", article)
    peer_blocks = re.findall(r"(?ms)^(`{3,}|~{3,}).*?^\1[ \t]*$", peer)
    # Re-run with a capture for content; the concise expression above only records delimiters.
    article_blocks = re.findall(r"(?ms)^((?:`{3,}|~{3,})[^\n]*\n.*?^(?:`{3,}|~{3,})[ \t]*$)", article)
    peer_blocks = re.findall(r"(?ms)^((?:`{3,}|~{3,})[^\n]*\n.*?^(?:`{3,}|~{3,})[ \t]*$)", peer)
    if article_blocks != peer_blocks:
        findings.append(Finding("peer.code_drift", "warning", path, None, None, "fenced code blocks differ from peer article"))
    if NUMBER_OR_VERSION.findall(article) != NUMBER_OR_VERSION.findall(peer) or URL.findall(article) != URL.findall(peer):
        findings.append(Finding("peer.number_drift", "warning", path, None, None, "numeric, version, or URL tokens differ from peer article"))
    return findings


def _finding_sort_key(finding: Finding) -> tuple[str, int, int, str]:
    return (finding.path or "", finding.line if finding.line is not None else -1, finding.column if finding.column is not None else -1, finding.rule_id)


def _skip_sort_key(item: dict[str, str]) -> tuple[str, str]:
    return (item["check_id"], item["reason"])


def _response(
    status: str,
    platform: str | None,
    article: str | None,
    errors: list[Finding] | None = None,
    warnings: list[Finding] | None = None,
    checks_skipped: list[dict[str, str]] | None = None,
    metrics: dict[str, int] | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "platform": platform,
        "article": article,
        "errors": [asdict(item) for item in sorted(errors or [], key=_finding_sort_key)],
        "warnings": [asdict(item) for item in sorted(warnings or [], key=_finding_sort_key)],
        "checks_skipped": sorted(checks_skipped or [], key=_skip_sort_key),
        "metrics": metrics or {"toc_major_items": 0, "max_code_block_lines": 0, "local_images": 0},
    }


def _input_error(rule_id: str, message: str, platform: str | None, article: str | None) -> dict[str, Any]:
    return _response("error", platform, article, [Finding(rule_id, "error", article, None, None, message)])


def _relative_inside(path: Path, root: Path) -> tuple[Path, str] | None:
    try:
        resolved = path.resolve()
        relative = resolved.relative_to(root.resolve())
    except (OSError, RuntimeError, ValueError):
        return None
    return resolved, relative.as_posix()


def _extract_destination(raw: str) -> str:
    destination = raw.strip()
    if destination.startswith("<") and ">" in destination:
        return destination[1:destination.index(">")]
    return destination.split(maxsplit=1)[0].strip("<>")


def _tag_count(text: str) -> int:
    frontmatter = re.search(r"\A---\s*\n(.*?)\n---\s*$", text, re.MULTILINE | re.DOTALL)
    if frontmatter:
        matched = re.search(r"(?m)^tags:\s*\[([^]]*)\]\s*$", frontmatter.group(1))
        if matched:
            return len([item for item in matched.group(1).split(",") if item.strip()])
    for line in text.splitlines():
        matched = re.match(r"(?i)^\s*(?:tags?|标签)\s*[:：]\s*(.+)$", line)
        if matched:
            return len([item for item in re.split(r"[,，]", matched.group(1)) if item.strip()])
    return 0


def validate_article(
    article_path: Path,
    task_root: Path,
    platform: str,
    rules_file: Path | None,
    peer_article: Path | None,
) -> dict[str, Any]:
    if not PLATFORM_SLUG.fullmatch(platform):
        return _input_error("cli.invalid_platform", "platform slug is invalid", None, None)
    if not task_root.exists() or not task_root.is_dir():
        return _input_error("cli.invalid_task_root", "task root is not a directory", platform, None)
    article_location = _relative_inside(article_path, task_root)
    if article_location is None:
        return _input_error("cli.article_outside_task_root", "article must be inside task root", platform, None)
    article_resolved, article_display = article_location
    if not article_resolved.is_file():
        return _input_error("cli.article_not_found", "article file cannot be read", platform, None)
    try:
        article_text = article_resolved.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return _input_error("cli.article_unreadable", "article file cannot be read as UTF-8", platform, None)

    policy: dict[str, Any] | None = None
    if rules_file is not None:
        try:
            policy = load_policy(rules_file, platform)
        except ValueError:
            return _input_error("cli.invalid_policy", "rules file is invalid", platform, article_display)

    peer_text: str | None = None
    peer_display: str | None = None
    if peer_article is not None:
        peer_location = _relative_inside(peer_article, task_root)
        if peer_location is None:
            return _input_error("cli.peer_outside_task_root", "peer article must be inside task root", platform, article_display)
        peer_resolved, peer_display = peer_location
        if not peer_resolved.is_file():
            return _input_error("cli.peer_not_found", "peer article file cannot be read", platform, article_display)
        try:
            peer_text = peer_resolved.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            return _input_error("cli.peer_unreadable", "peer article file cannot be read as UTF-8", platform, article_display)

    errors: list[Finding] = []
    warnings: list[Finding] = []
    skipped: list[dict[str, str]] = []
    lines = article_text.splitlines()
    headings: list[tuple[int, int]] = []
    max_code_block_lines = 0
    in_fence: tuple[str, int, int] | None = None
    code_lines = 0

    successful_local_images = 0
    for number, line in enumerate(lines, start=1):
        matched_fence = FENCE.match(line)
        if matched_fence:
            marker = matched_fence.group(1)
            if in_fence is None:
                in_fence = (marker[0], len(marker), number)
                code_lines = 0
                if not matched_fence.group(2).strip():
                    warnings.append(Finding("markdown.fence", "warning", article_display, number, 1, "code fence has no language label"))
            elif marker[0] == in_fence[0] and len(marker) >= in_fence[1] and not matched_fence.group(2).strip():
                max_code_block_lines = max(max_code_block_lines, code_lines)
                in_fence = None
            else:
                code_lines += 1
            continue
        if in_fence is not None:
            code_lines += 1
            continue
        matched_heading = HEADING.match(line)
        if matched_heading:
            headings.append((len(matched_heading.group(1)), number))

    if in_fence is not None:
        errors.append(Finding("markdown.fence", "error", article_display, in_fence[2], 1, "fenced code block is not closed"))
        max_code_block_lines = max(max_code_block_lines, code_lines)

    previous_level: int | None = None
    for level, number in headings:
        if previous_level is not None and level > previous_level + 1:
            errors.append(Finding("markdown.heading", "error", article_display, number, 1, "heading level skips a level"))
        previous_level = level

    for number, line in enumerate(lines, start=1):
        for matched in IMAGE.finditer(line):
            alt, destination = matched.group(1), _extract_destination(matched.group(2))
            column = matched.start() + 1
            if not alt.strip():
                errors.append(Finding("image.alt", "error", article_display, number, column, "image alternative text is missing"))
            parsed = urlparse(destination)
            if parsed.scheme.casefold() in {"http", "https"}:
                skipped.append({"check_id": "remote_image_reachability", "reason": "network check was not requested"})
                continue
            if parsed.scheme or Path(destination).is_absolute() or ntpath.isabs(destination):
                errors.append(Finding("image.path_escape", "error", article_display, number, column, "local image destination is absolute or unsafe"))
                continue
            image_location = _relative_inside(article_resolved.parent / destination, task_root)
            if image_location is None:
                errors.append(Finding("image.path_escape", "error", article_display, number, column, "local image destination escapes task root"))
                continue
            image_path, _ = image_location
            if not image_path.is_file():
                errors.append(Finding("image.missing", "error", article_display, number, column, "local image file is missing"))
                continue
            valid, _, _ = probe_local_image(image_path)
            if not valid:
                errors.append(Finding("image.invalid", "error", article_display, number, column, "local image file is invalid"))
            else:
                successful_local_images += 1

    for number, line in enumerate(lines, start=1):
        placeholder = PLACEHOLDER.search(line)
        if placeholder:
            errors.append(Finding("placeholder.present", "error", article_display, number, placeholder.start() + 1, "unfinished placeholder text is present"))
        if any(pattern.search(line) for pattern in SECRET_PATTERNS):
            errors.append(Finding("secret.high_confidence", "error", article_display, number, 1, "high-confidence credential pattern is present"))
        absolute = ABSOLUTIST.search(line)
        if absolute:
            warnings.append(Finding("wording.absolute", "warning", article_display, number, absolute.start() + 1, "absolute wording should be supported or softened"))

    toc_major_items = 0
    local_images = successful_local_images

    if policy is None:
        skipped.append({"check_id": "platform_policy", "reason": "no rules file was supplied"})
    else:
        rules = policy["rules"]
        toc = rules.get("toc")
        if toc is None:
            skipped.append({"check_id": "platform.toc", "reason": "policy field is absent"})
        else:
            toc_major_items = sum(1 for level, _ in headings if level == toc["heading_level"])
            if toc_major_items > toc["max_major_items"]:
                errors.append(Finding("platform.toc", "error", article_display, None, None, "major table-of-contents item limit is exceeded"))
        tags = rules.get("tags")
        if tags is None:
            skipped.append({"check_id": "platform.tags", "reason": "policy field is absent"})
        else:
            count = _tag_count(article_text)
            if not tags["min"] <= count <= tags["max"]:
                errors.append(Finding("platform.tags", "error", article_display, None, None, "tag count is outside policy bounds"))
        code = rules.get("code")
        if code is None:
            skipped.append({"check_id": "platform.code", "reason": "policy field is absent"})
        elif max_code_block_lines > code["warn_lines"]:
            warnings.append(Finding("platform.code", "warning", article_display, None, None, "code block exceeds policy warning length"))
        literals = rules.get("forbidden_literals")
        if literals is None:
            skipped.append({"check_id": "platform.forbidden_literals", "reason": "policy field is absent"})
        else:
            for literal in literals:
                position = article_text.find(literal)
                if literal and position >= 0:
                    line_number = article_text.count("\n", 0, position) + 1
                    errors.append(Finding("platform.forbidden_literals", "error", article_display, line_number, None, "forbidden platform literal is present"))

    if peer_text is None:
        skipped.append({"check_id": "peer_comparison", "reason": "no peer article was supplied"})
    else:
        peer_findings = validate_peer(article_text, peer_text, article_display, peer_display or "")
        errors.extend(finding for finding in peer_findings if finding.severity == "error")
        warnings.extend(finding for finding in peer_findings if finding.severity == "warning")
        skipped.append({"check_id": "peer.semantic_fact_validation", "reason": "semantic fact validation is not deterministic"})

    metrics = {"toc_major_items": toc_major_items, "max_code_block_lines": max_code_block_lines, "local_images": local_images}
    return _response("fail" if errors else "pass", platform, article_display, errors, warnings, skipped, metrics)


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise ValueError(message)


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(prog="validate_article.py", add_help=True)
    parser.add_argument("article", nargs="?")
    parser.add_argument("--platform")
    parser.add_argument("--task-root")
    parser.add_argument("--rules-file")
    parser.add_argument("--peer-article")
    try:
        args = parser.parse_args(argv)
        if not args.article or not args.platform or not args.task_root:
            raise ValueError("article, --platform, and --task-root are required")
        result = validate_article(Path(args.article), Path(args.task_root), args.platform, Path(args.rules_file) if args.rules_file else None, Path(args.peer_article) if args.peer_article else None)
        code = EXIT_CODES["input_error"] if result["status"] == "error" else EXIT_CODES[result["status"]]
    except (ValueError, OSError) as exc:
        result = _input_error("cli.arguments", "command arguments are invalid", None, None)
        code = EXIT_CODES["input_error"]
    except Exception:
        result = _response("error", None, None, [Finding("internal.error", "error", None, None, None, "validator encountered an internal error")])
        code = EXIT_CODES["internal_error"]
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
