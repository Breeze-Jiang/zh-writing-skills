from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from typing import Any


@dataclass(frozen=True)
class ScanConfig:
    exclude_names: frozenset[str] = frozenset()
    exclude_paths: frozenset[str] = frozenset()
    include_excluded: frozenset[str] = frozenset()
    output_root: Path | None = None
    max_files: int = 20_000
    max_hash_bytes: int = 536_870_912
    sample_bytes: int = 1_048_576


DEFAULT_EXCLUDE_NAMES = frozenset({
    ".git", "node_modules", "vendor", "dist", "build", "target",
    ".next", "coverage", ".cache", "__pycache__", ".venv", "venv",
})
EXIT_CODES = {"complete": 0, "partial": 10, "input_error": 20, "internal_error": 30}

_KIND_BY_SUFFIX = {
    ".py": "source", ".js": "source", ".ts": "source", ".tsx": "source",
    ".jsx": "source", ".java": "source", ".go": "source", ".rs": "source",
    ".c": "source", ".h": "source", ".cpp": "source", ".cs": "source",
    ".rb": "source", ".php": "source", ".swift": "source", ".kt": "source",
    ".md": "markdown", ".mdx": "markdown", ".rst": "markdown",
    ".toml": "config", ".ini": "config", ".cfg": "config", ".conf": "config",
    ".yaml": "config", ".yml": "config", ".xml": "config", ".env": "config",
    ".log": "log", ".json": "data", ".csv": "data", ".tsv": "data",
    ".jsonl": "data", ".sqlite": "data", ".db": "data", ".ipynb": "notebook",
    ".html": "html", ".htm": "html", ".pdf": "pdf", ".docx": "docx",
    ".png": "image", ".jpg": "image", ".jpeg": "image", ".gif": "image",
    ".webp": "image", ".svg": "image", ".zip": "archive", ".tar": "archive",
    ".gz": "archive", ".bz2": "archive", ".xz": "archive", ".7z": "archive",
    ".mp3": "media", ".wav": "media", ".mp4": "media", ".mov": "media",
    ".avi": "media", ".mkv": "media", ".txt": "text", ".text": "text",
}
_SECRET_PATTERNS = (
    ("secret.api_key", re.compile(rb"(?<![A-Za-z0-9_-])(?:sk|rk|pk)-[A-Za-z0-9_-]{20,}(?![A-Za-z0-9_-])")),
    ("secret.aws_access_key", re.compile(rb"(?<![A-Za-z0-9])AKIA[0-9A-Z]{16}(?![A-Za-z0-9])")),
    ("secret.github_token", re.compile(rb"(?<![A-Za-z0-9_])gh[pousr]_[A-Za-z0-9]{20,}(?![A-Za-z0-9_])")),
)


def classify_path(path: Path) -> str:
    """Return the stable material kind inferred from a path's suffix."""
    if path.is_symlink():
        return "symlink"
    return _KIND_BY_SUFFIX.get(path.suffix.casefold(), "unknown")


def build_response(status: str, root: dict[str, Any] | None, config: ScanConfig) -> dict[str, Any]:
    """Build the versioned response envelope used by every scanner outcome."""
    return {
        "schema_version": "zh-writing.scan/v1",
        "status": status,
        "root": root,
        "limits": {
            "max_files": config.max_files,
            "max_hash_bytes": config.max_hash_bytes,
            "sample_bytes": config.sample_bytes,
        },
        "summary": {"discovered": 0, "scanned": 0, "skipped": 0, "excluded": 0, "failed": 0},
        "files": [],
        "exclusions": [],
        "errors": [],
    }


def _sort_key(item: dict[str, Any], field: str = "path") -> tuple[str, str, str]:
    value = item.get(field) or ""
    tie_breaker = item.get("rule") or item.get("code") or ""
    return (value.casefold(), value, tie_breaker)


def _normalise_relative(value: str) -> str:
    candidate = Path(value.replace("\\", "/"))
    if candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError("exclusion paths must be root-relative")
    normalised = candidate.as_posix().strip("/")
    if not normalised or normalised == ".":
        raise ValueError("exclusion paths must name an item below the root")
    return normalised


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _utc_timestamp(stat_result: os.stat_result) -> str:
    return datetime.fromtimestamp(stat_result.st_mtime, timezone.utc).isoformat().replace("+00:00", "Z")


def _encoding_for(sample: bytes) -> dict[str, str | None]:
    if b"\x00" in sample:
        return {"status": "binary", "name": None}
    for name in ("utf-8", "utf-8-sig"):
        try:
            sample.decode(name)
            return {"status": "text", "name": name}
        except UnicodeDecodeError:
            pass
    if sample.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            sample.decode("utf-16")
            return {"status": "text", "name": "utf-16"}
        except UnicodeDecodeError:
            return {"status": "unknown", "name": None}
    return {"status": "text", "name": "latin-1"}


def _sensitive_findings(sample: bytes) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for rule_id, pattern in _SECRET_PATTERNS:
        for match in pattern.finditer(sample):
            offset = match.start()
            findings.append({
                "kind": rule_id,
                "confidence": "high",
                "location": {"line": sample.count(b"\n", 0, offset) + 1, "offset": offset},
            })
    return sorted(findings, key=lambda item: (item["location"]["offset"], item["kind"]))


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _record_for_file(path: Path, relative_path: str, config: ScanConfig) -> tuple[dict[str, Any], bool]:
    """Scan one readable file and return its record plus a partial-status flag."""
    try:
        stat_result = path.stat()
    except PermissionError:
        return _error_record(relative_path, "permission_denied"), True
    except OSError:
        return _error_record(relative_path, "unreadable"), True

    record: dict[str, Any] = {
        "path": relative_path,
        "kind": classify_path(path),
        "size_bytes": stat_result.st_size,
        "modified_at": _utc_timestamp(stat_result),
        "sha256": None,
        "hash_status": "not_applicable",
        "scan_status": "scanned",
        "encoding": {"status": "unknown", "name": None},
        "sensitive_findings": [],
        "reason": None,
    }
    try:
        with path.open("rb") as handle:
            sample = handle.read(config.sample_bytes)
        record["encoding"] = _encoding_for(sample)
        if record["kind"] == "unknown" and record["encoding"]["status"] == "binary":
            record["kind"] = "binary"
        record["sensitive_findings"] = _sensitive_findings(sample)
        if stat_result.st_size > config.max_hash_bytes:
            record["hash_status"] = "skipped_size"
            record["reason"] = "size_limit"
            return record, True
        record["sha256"] = _hash_file(path)
        record["hash_status"] = "complete"
        return record, False
    except PermissionError:
        return _error_record(relative_path, "permission_denied", stat_result), True
    except OSError:
        return _error_record(relative_path, "unreadable", stat_result), True


def _error_record(relative_path: str, reason: str, stat_result: os.stat_result | None = None) -> dict[str, Any]:
    return {
        "path": relative_path,
        "kind": "unknown",
        "size_bytes": stat_result.st_size if stat_result else 0,
        "modified_at": _utc_timestamp(stat_result) if stat_result else None,
        "sha256": None,
        "hash_status": "unreadable",
        "scan_status": "error",
        "encoding": {"status": "unknown", "name": None},
        "sensitive_findings": [],
        "reason": reason,
    }


def _skipped_symlink(relative_path: str, reason: str) -> dict[str, Any]:
    return {
        "path": relative_path,
        "kind": "symlink",
        "size_bytes": 0,
        "modified_at": None,
        "sha256": None,
        "hash_status": "not_applicable",
        "scan_status": "skipped",
        "encoding": {"status": "unknown", "name": None},
        "sensitive_findings": [],
        "reason": reason,
    }


def scan_root(root: Path, config: ScanConfig) -> dict[str, Any]:
    """Discover, classify and lightly inspect one file or recursively scan one directory."""
    try:
        if config.max_files < 0 or config.max_hash_bytes < 0 or config.sample_bytes < 0:
            raise ValueError("scan limits must be non-negative")
        exclude_paths = frozenset(_normalise_relative(item) for item in config.exclude_paths)
        include_paths = frozenset(_normalise_relative(item) for item in config.include_excluded)
    except ValueError as error:
        response = build_response("error", None, config)
        response["errors"].append({"code": "invalid_argument", "path": None, "message": str(error)})
        return response

    root = Path(root)
    try:
        if not root.exists() or not (root.is_file() or root.is_dir()):
            raise ValueError("root must be an existing regular file or directory")
        root_resolved = root.resolve(strict=True)
    except (OSError, ValueError) as error:
        response = build_response("error", None, config)
        response["errors"].append({"code": "invalid_root", "path": None, "message": "input root is unavailable or invalid"})
        return response

    is_file_root = root.is_file()
    logical_root = root.parent if is_file_root else root
    allowed_root = logical_root.resolve()
    root_info = {
        "kind": "file" if is_file_root else "directory",
        "display": ".",
        "selection": root.name if is_file_root else None,
    }
    response = build_response("complete", root_info, config)

    forced_output_path: str | None = None
    if not is_file_root and config.output_root is not None:
        try:
            output_root = config.output_root.resolve()
            if _is_relative_to(output_root, root_resolved):
                forced_output_path = output_root.relative_to(root_resolved).as_posix()
        except OSError:
            pass

    def included(relative_path: str) -> bool:
        return any(relative_path == item or relative_path.startswith(item + "/") for item in include_paths)

    def excluded(relative_path: str, name: str) -> str | None:
        if forced_output_path and (relative_path == forced_output_path or relative_path.startswith(forced_output_path + "/")):
            return "output_root"
        if relative_path in exclude_paths:
            return "exclude_path"
        if name in DEFAULT_EXCLUDE_NAMES or name in config.exclude_names:
            return None if included(relative_path) else "exclude_name"
        return None

    candidates: list[tuple[Path, str]] = []
    if is_file_root:
        candidates.append((root, root.name))
    else:
        try:
            for current, directories, filenames in os.walk(root, topdown=True, followlinks=False):
                current_path = Path(current)
                for directory_name in sorted(directories, key=lambda item: (item.casefold(), item)):
                    directory_path = current_path / directory_name
                    relative_path = directory_path.relative_to(root).as_posix()
                    rule = excluded(relative_path, directory_name)
                    if rule:
                        response["exclusions"].append({"path": relative_path, "rule": rule})
                    elif directory_path.is_symlink():
                        candidates.append((directory_path, relative_path))
                directories[:] = [
                    name for name in directories
                    if not excluded((current_path / name).relative_to(root).as_posix(), name)
                    and not (current_path / name).is_symlink()
                ]
                for filename in sorted(filenames, key=lambda item: (item.casefold(), item)):
                    file_path = current_path / filename
                    relative_path = file_path.relative_to(root).as_posix()
                    rule = excluded(relative_path, filename)
                    if rule:
                        response["exclusions"].append({"path": relative_path, "rule": rule})
                    else:
                        candidates.append((file_path, relative_path))
        except OSError as error:
            response["errors"].append({"code": "permission_denied", "path": None, "message": "directory traversal was denied"})

    seen_targets: set[Path] = set()
    limit_reached = False
    for path, relative_path in candidates:
        if len(response["files"]) >= config.max_files:
            limit_reached = True
            break
        if path.is_symlink():
            try:
                target = path.resolve(strict=True)
            except OSError:
                response["files"].append(_skipped_symlink(relative_path, "symlink"))
                continue
            if not _is_relative_to(target, allowed_root):
                response["files"].append(_skipped_symlink(relative_path, "outside_root"))
                continue
            if target in seen_targets:
                response["files"].append(_skipped_symlink(relative_path, "duplicate"))
                continue
            seen_targets.add(target)
            record, partial = _record_for_file(path, relative_path, config)
        else:
            try:
                resolved_path = path.resolve(strict=True)
            except OSError:
                resolved_path = path
            if resolved_path in seen_targets:
                response["files"].append(_skipped_symlink(relative_path, "duplicate"))
                continue
            seen_targets.add(resolved_path)
            record, partial = _record_for_file(path, relative_path, config)
        response["files"].append(record)
        if record["scan_status"] == "error":
            response["errors"].append({"code": record["reason"], "path": relative_path, "message": "file could not be scanned"})
        if partial:
            response["status"] = "partial"

    if limit_reached:
        response["status"] = "partial"
        response["errors"].append({"code": "file_limit", "path": None, "message": "maximum file count reached"})

    summary = response["summary"]
    summary["scanned"] = sum(item["scan_status"] == "scanned" for item in response["files"])
    summary["skipped"] = sum(item["scan_status"] == "skipped" for item in response["files"])
    summary["failed"] = sum(item["scan_status"] == "error" for item in response["files"])
    summary["discovered"] = summary["scanned"] + summary["skipped"] + summary["failed"]
    summary["excluded"] = len(response["exclusions"])
    if summary["skipped"] or summary["failed"] or response["errors"]:
        response["status"] = "partial"
    response["files"].sort(key=_sort_key)
    response["exclusions"].sort(key=_sort_key)
    response["errors"].sort(key=_sort_key)
    return response


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Scan local source material without reading project code.")
    parser.add_argument("root", metavar="ROOT", type=Path)
    parser.add_argument("--exclude-name", action="append", default=[])
    parser.add_argument("--exclude-path", action="append", default=[])
    parser.add_argument("--include-excluded", action="append", default=[])
    parser.add_argument("--output-root", type=Path)
    parser.add_argument("--max-files", type=int, default=20_000)
    parser.add_argument("--max-hash-bytes", type=int, default=536_870_912)
    parser.add_argument("--sample-bytes", type=int, default=1_048_576)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    try:
        arguments = parser.parse_args(argv)
        config = ScanConfig(
            exclude_names=frozenset(arguments.exclude_name),
            exclude_paths=frozenset(arguments.exclude_path),
            include_excluded=frozenset(arguments.include_excluded),
            output_root=arguments.output_root,
            max_files=arguments.max_files,
            max_hash_bytes=arguments.max_hash_bytes,
            sample_bytes=arguments.sample_bytes,
        )
        response = scan_root(arguments.root, config)
        code = EXIT_CODES["complete"] if response["status"] == "complete" else (
            EXIT_CODES["partial"] if response["status"] == "partial" else EXIT_CODES["input_error"]
        )
    except (OSError, ValueError) as error:
        response = build_response("error", None, ScanConfig())
        response["errors"].append({"code": "invalid_argument", "path": None, "message": "invalid scanner arguments"})
        code = EXIT_CODES["input_error"]
    except SystemExit:
        response = build_response("error", None, ScanConfig())
        response["errors"].append({"code": "invalid_argument", "path": None, "message": "invalid arguments"})
        code = EXIT_CODES["input_error"]
    except Exception:
        response = build_response("error", None, ScanConfig())
        response["errors"].append({"code": "unexpected_error", "path": None, "message": "unexpected scanner failure"})
        code = EXIT_CODES["internal_error"]
    sys.stdout.write(json.dumps(response, ensure_ascii=False, sort_keys=True) + "\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
