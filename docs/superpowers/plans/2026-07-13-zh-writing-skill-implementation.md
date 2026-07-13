# zh-writing Skill Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the current one-file `zh-writing` prompt with a modular Codex Skill that turns local technical material into a verified learning summary and, after explicit user decisions, publish-ready CSDN and Juejin articles with usable visual assets.

**Architecture:** Keep `SKILL.md` as a short orchestrator and move teaching, article strategy, platform, visuals, and cross-platform truth/privacy rules into direct one-level references. Implement two standard-library Python utilities: one deterministic source scanner and one deterministic Markdown/article linter. Persist resumable, redacted task state beside user outputs, never in the installed Skill directory.

**Tech Stack:** Markdown/YAML, Python 3 standard library (`argparse`, `dataclasses`, `hashlib`, `json`, `pathlib`, `re`, `tempfile`, `unittest`, `xml.etree.ElementTree`), Codex `imagegen` Skill, Mermaid, Git.

## Global Constraints

- Keep `SKILL.md` frontmatter to exactly `name` and `description`; retain the name `zh-writing` and keep the description under 1024 characters.
- Keep references one level below `SKILL.md`; references must not ask the agent to load other references.
- Support exactly three modes: `summary-only`, `full-pipeline`, and `platform-adaptation`; full writing intent outranks the substring-only summary intent.
- Do not execute user project code. Use only the phrases “静态发现错误”, “静态未发现明显错误”, and “运行未验证” for code status.
- Never publish externally. “发布” means a local publish-ready draft only.
- Store task artifacts at `<save-root>/<slug>/` with `summary/`, `articles/`, `images/`, and `.zh-writing/`; never write user artifacts in the installed Skill directory.
- Use UTF-8, normalized `/` Markdown links, temp-write plus atomic replace, and never overwrite a pre-existing final artifact without explicit user authorization.
- Redact high-confidence secrets automatically; pause for ambiguous PII/internal content; do not send sensitive material in web queries or image prompts.
- `scan_sources.py` and `validate_article.py` must use only the Python standard library and emit JSON only on stdout.
- Run `python -m unittest` for all Python tests. Do not add `pytest`, YAML libraries, OCR packages, or image libraries as project dependencies.
- Generate a shared 16:9 cover at 1600×900 when possible and never below 1200×675; only link a local image after it exists and passes basic validation.
- Full-pipeline emits CSDN and Juejin versions whose facts/code/numbers/conclusions agree while at least three of title, lead, TOC, summary, tags, rhythm, and ending differ.

---

## Target File Structure

```text
D:\zh-writing\
├── SKILL.md
├── agents\
│   └── openai.yaml
├── references\
│   ├── learning-summary.md
│   ├── article-strategy.md
│   ├── quality-gates.md
│   ├── platform-csdn.md
│   ├── platform-juejin.md
│   └── visuals.md
├── scripts\
│   ├── scan_sources.py
│   └── validate_article.py
├── tests\
│   ├── fixtures\
│   │   ├── learning-known-answer\
│   │   ├── sparse-material\
│   │   └── platform-draft\
│   ├── evaluation-rubric.json
│   ├── trigger-cases.json
│   ├── test_scan_sources.py
│   └── test_validate_article.py
└── docs\superpowers\
    ├── specs\2026-07-13-zh-writing-skill-redesign-design.md
    └── plans\2026-07-13-zh-writing-skill-implementation.md
```

`SKILL.md` owns routing and state transitions. `learning-summary.md` owns the teaching rubric. `article-strategy.md` owns topics, title directions, and complexity decisions. `quality-gates.md` owns cross-platform truth/code/privacy constraints. Each `platform-*.md` owns its prose rules plus one machine-readable policy object. `visuals.md` owns all visual decisions. The scripts only implement deterministic file and Markdown checks.

### Task 1: Establish fixtures and the scanner contract

**Files:**

- Create: `D:\zh-writing\tests\test_scan_sources.py`
- Create: `D:\zh-writing\tests\fixtures\learning-known-answer\input\README.md`
- Create: `D:\zh-writing\tests\fixtures\learning-known-answer\input\src\pipeline.py`
- Create: `D:\zh-writing\tests\fixtures\learning-known-answer\expected.json`
- Create: `D:\zh-writing\tests\fixtures\sparse-material\input\note.md`
- Create: `D:\zh-writing\tests\fixtures\sparse-material\expected.json`
- Create: `D:\zh-writing\scripts\scan_sources.py`

**Interfaces:**

- Consumes: a file or directory root plus `ScanConfig`.
- Produces: one `zh-writing.scan/v1` JSON object and exit status `0`, `10`, `20`, or `30`.
- Exposes: `ScanConfig`, `classify_path`, `scan_root`, `build_response`, and `main` from `scripts.scan_sources`.

- [ ] **Step 1: Write failing scanner tests for a directory, a single file, and stable ordering.**

```python
from pathlib import Path
from scripts.scan_sources import ScanConfig, scan_root


def test_directory_scan_is_sorted_and_hashes_small_text(tmp_path: Path) -> None:
    (tmp_path / "b.md").write_text("# B\n", encoding="utf-8")
    (tmp_path / "a.py").write_text("print('a')\n", encoding="utf-8")

    result = scan_root(tmp_path, ScanConfig())

    assert result["schema_version"] == "zh-writing.scan/v1"
    assert result["status"] == "complete"
    assert [item["path"] for item in result["files"]] == ["a.py", "b.md"]
    assert all(len(item["sha256"]) == 64 for item in result["files"])


def test_single_file_never_scans_siblings(tmp_path: Path) -> None:
    chosen = tmp_path / "chosen.md"
    chosen.write_text("chosen", encoding="utf-8")
    (tmp_path / "secret-sibling.txt").write_text("sk-live-secret", encoding="utf-8")

    result = scan_root(chosen, ScanConfig())

    assert result["root"] == {"kind": "file", "display": ".", "selection": "chosen.md"}
    assert [item["path"] for item in result["files"]] == ["chosen.md"]
```

- [ ] **Step 2: Run the focused tests and verify they fail because the module does not exist.**

Run:

```powershell
python -m unittest tests.test_scan_sources -v
```

Expected: import failure for `scripts.scan_sources`.

- [ ] **Step 3: Implement the scanner data model and root traversal.**

Create `scripts/scan_sources.py` with these exact public definitions:

```python
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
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


def classify_path(path: Path) -> str: ...
def scan_root(root: Path, config: ScanConfig) -> dict[str, Any]: ...
def build_response(status: str, root: dict[str, Any] | None, config: ScanConfig) -> dict[str, Any]: ...
def main(argv: list[str] | None = None) -> int: ...
```

Implement these rules in the body:

- A file root yields exactly one candidate relative to its parent; a directory root is recursively traversed without following directory symlinks.
- File symlinks are read once only if their resolved target is inside the allowed root; otherwise add a `symlink` record with `scan_status="skipped"`.
- Normalize returned paths with `Path.relative_to(...).as_posix()` and sort by `(path.casefold(), path)`.
- Resolve `--output-root`; if it is inside a directory root, force it into exact exclusions even when `--include-excluded` is supplied.
- Hash files up to `max_hash_bytes` in chunks with `hashlib.sha256`; mark larger files as `hash_status="skipped_size"` and produce `partial/10`.
- Read at most `sample_bytes` for text/binary and high-confidence secret detection. Record only rule id, confidence, and line/offset; never include the matched value.
- Return the required `root`, `limits`, `summary`, `files`, `exclusions`, and `errors` fields. Use `root=None` only in `status="error"` responses.

- [ ] **Step 4: Add contract tests for exclusions, limits, sensitive findings, and error envelopes.**

Add these test cases to `tests/test_scan_sources.py`:

```python
def test_output_root_is_excluded_without_excluding_same_named_source(tmp_path: Path) -> None:
    output_root = tmp_path / "nested" / "task-output"
    output_root.mkdir(parents=True)
    (output_root / "generated.md").write_text("generated", encoding="utf-8")
    source_dir = tmp_path / "elsewhere" / "task-output"
    source_dir.mkdir(parents=True)
    (source_dir / "source.md").write_text("source", encoding="utf-8")

    result = scan_root(tmp_path, ScanConfig(output_root=output_root))

    assert "nested/task-output" in {item["path"] for item in result["exclusions"]}
    assert "elsewhere/task-output/source.md" in {item["path"] for item in result["files"]}


def test_invalid_root_uses_error_envelope(tmp_path: Path) -> None:
    result = scan_root(tmp_path / "missing", ScanConfig())

    assert result["status"] == "error"
    assert result["root"] is None
    assert result["errors"][0]["code"] == "invalid_root"
```

Also test: default `.git` exclusion, explicit `include_excluded`, a binary file, `max_files=1`, `max_hash_bytes=1`, a non-UTF-8 text sample, an API-key-shaped string that is redacted in findings, and deterministic sorting of `files`, `exclusions`, and `errors`.

- [ ] **Step 5: Implement CLI parsing and JSON-only output.**

Use `argparse` with these options:

```text
python scripts/scan_sources.py ROOT
  [--exclude-name NAME]...
  [--exclude-path RELATIVE_PATH]...
  [--include-excluded RELATIVE_PATH]...
  [--output-root PATH]
  [--max-files 20000]
  [--max-hash-bytes 536870912]
  [--sample-bytes 1048576]
```

`main` must serialize exactly one JSON object to stdout with `ensure_ascii=False`, write no progress text, and map statuses to exit codes with:

```python
EXIT_CODES = {"complete": 0, "partial": 10, "input_error": 20, "internal_error": 30}
```

Catch expected `OSError`, `ValueError`, and argument errors into a `status="error"` response with a non-empty `errors` list. Do not print tracebacks unless a developer explicitly runs a debugger.

- [ ] **Step 6: Run scanner tests and a manual JSON smoke test.**

Run:

```powershell
python -m unittest tests.test_scan_sources -v
python scripts/scan_sources.py tests/fixtures/learning-known-answer/input
```

Expected: all unit tests pass; the second command emits one parseable JSON object with `schema_version` equal to `zh-writing.scan/v1` and exit code `0`.

- [ ] **Step 7: Commit the scanner deliverable.**

```powershell
git add scripts/scan_sources.py tests/test_scan_sources.py tests/fixtures/learning-known-answer tests/fixtures/sparse-material
git commit -m "feat: add deterministic source scanner"
```

### Task 2: Add the article validator and platform-policy parser

**Files:**

- Create: `D:\zh-writing\scripts\validate_article.py`
- Create: `D:\zh-writing\tests\test_validate_article.py`
- Create: `D:\zh-writing\tests\fixtures\platform-draft\input\article.md`
- Create: `D:\zh-writing\tests\fixtures\platform-draft\input\rules.md`

**Interfaces:**

- Consumes: an article inside a task root, a normalized platform slug, an optional one-policy Markdown file, and an optional peer article.
- Produces: one `zh-writing.validate/v1` JSON object and exit status `0`, `10`, `20`, or `30`.
- Exposes: `Finding`, `load_policy`, `validate_article`, `validate_peer`, `probe_local_image`, and `main` from `scripts.validate_article`.

- [ ] **Step 1: Write failing validator tests for rule loading and error envelopes.**

```python
from pathlib import Path
from scripts.validate_article import load_policy, validate_article


def test_policy_is_loaded_from_one_fenced_json_block(tmp_path: Path) -> None:
    rules = tmp_path / "platform-csdn.md"
    rules.write_text(
        "```json\n"
        '{"schema_version":"zh-writing.platform/v1","platform":"csdn",'
        '"rules":{"toc":{"heading_level":2,"max_major_items":12}}}\n'
        "```\n",
        encoding="utf-8",
    )

    assert load_policy(rules, "csdn")["rules"]["toc"]["max_major_items"] == 12


def test_article_outside_task_root_returns_error_envelope(tmp_path: Path) -> None:
    task_root = tmp_path / "task"
    task_root.mkdir()
    outside = tmp_path / "outside.md"
    outside.write_text("# outside\n", encoding="utf-8")

    result = validate_article(outside, task_root, "csdn", None, None)

    assert result["status"] == "error"
    assert result["article"] is None
    assert result["errors"][0]["rule_id"] == "cli.article_outside_task_root"
```

- [ ] **Step 2: Run the focused validator tests and verify they fail because the module does not exist.**

Run:

```powershell
python -m unittest tests.test_validate_article -v
```

Expected: import failure for `scripts.validate_article`.

- [ ] **Step 3: Implement policy loading and structured findings.**

Create `scripts/validate_article.py` with these exact definitions:

```python
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: str
    path: str | None
    line: int | None
    column: int | None
    message: str


def load_policy(rules_file: Path, platform: str) -> dict[str, Any]: ...
def probe_local_image(path: Path) -> tuple[bool, str | None, tuple[int, int] | None]: ...
def validate_peer(article: str, peer: str, path: str, peer_path: str) -> list[Finding]: ...
def validate_article(
    article_path: Path,
    task_root: Path,
    platform: str,
    rules_file: Path | None,
    peer_article: Path | None,
) -> dict[str, Any]: ...
def main(argv: list[str] | None = None) -> int: ...
```

`load_policy` must find exactly one fenced JSON object, require `schema_version="zh-writing.platform/v1"`, require exact platform equality, validate the numeric and string-array types in the approved schema, and raise a controlled `ValueError` for invalid files. It must not inspect prose for platform rules.

- [ ] **Step 4: Implement deterministic Markdown, asset, and peer checks.**

Populate `errors`, `warnings`, `checks_skipped`, and `metrics` using only these stable generic rule ids:

```text
markdown.heading
markdown.fence
image.alt
image.path_escape
image.missing
image.invalid
placeholder.present
secret.high_confidence
wording.absolute
peer.identical
peer.code_drift
peer.number_drift
```

Implement these behaviors:

- Reject a local Markdown image destination that is absolute or resolves outside `task_root`.
- Probe PNG signature/IHDR, JPEG marker dimensions, and SVG XML parseability. Return `image.invalid` for malformed files and `image.missing` for absent local files.
- Treat HTTP(S) images as syntax/privacy checks only; add `remote_image_reachability` to `checks_skipped` unless an explicit network-capable caller has checked it.
- Flag unclosed fences, skipped heading levels, missing image alt text, common unfinished marker text, high-confidence credentials, and absolutist wording as specified by the design.
- Apply only fields present in the JSON policy and emit `platform.<field>` findings. Missing policy fields become `checks_skipped` entries.
- With a peer article, detect byte-identical text, changed fenced code blocks, URL changes, and numeric/version token drift. Do not claim semantic fact validation.

- [ ] **Step 5: Add tests for policy, links, images, peer drift, and exit codes.**

Add these test cases to `tests/test_validate_article.py`:

```python
def test_local_image_escape_is_blocking(tmp_path: Path) -> None:
    task_root = tmp_path / "task"
    task_root.mkdir()
    article = task_root / "articles" / "csdn.md"
    article.parent.mkdir()
    article.write_text("![x](../../secret.png)\n", encoding="utf-8")

    result = validate_article(article, task_root, "csdn", None, None)

    assert result["status"] == "fail"
    assert {item["rule_id"] for item in result["errors"]} == {"image.path_escape"}


def test_peer_identical_is_blocking(tmp_path: Path) -> None:
    task_root = tmp_path / "task"
    articles = task_root / "articles"
    articles.mkdir(parents=True)
    csdn = articles / "csdn.md"
    juejin = articles / "juejin.md"
    csdn.write_text("# Same\n", encoding="utf-8")
    juejin.write_text("# Same\n", encoding="utf-8")

    result = validate_article(csdn, task_root, "csdn", None, juejin)

    assert "peer.identical" in {item["rule_id"] for item in result["errors"]}
```

Also cover: invalid/duplicate policy blocks, an arbitrary slug without a policy file, a synthetic third-platform policy file, a valid 1200×675 PNG, a malformed PNG, remote image skip behavior, an API-key-shaped secret, warnings that leave exit code `0`, and every `20` input error with `platform` and/or `article` set to `null` as appropriate.

- [ ] **Step 6: Implement CLI output and run the validator tests.**

Use this CLI exactly:

```text
python scripts/validate_article.py ARTICLE --platform PLATFORM_SLUG
  --task-root PATH
  [--rules-file PATH]
  [--peer-article PATH]
```

Validate `PLATFORM_SLUG` with `[a-z0-9][a-z0-9-]{0,62}`. Emit the documented JSON schema and return `0` for `pass`, `10` for `fail`, and `20`/`30` for `error`. Ensure `fail` and `error` both contain at least one `errors` item.

Run:

```powershell
python -m unittest tests.test_validate_article -v
python -m unittest tests.test_scan_sources tests.test_validate_article -v
```

Expected: all tests pass.

- [ ] **Step 7: Commit the validator deliverable.**

```powershell
git add scripts/validate_article.py tests/test_validate_article.py tests/fixtures/platform-draft
git commit -m "feat: add article validation contracts"
```

### Task 3: Create the reusable Skill references and platform policies

**Files:**

- Create: `D:\zh-writing\references\learning-summary.md`
- Create: `D:\zh-writing\references\article-strategy.md`
- Create: `D:\zh-writing\references\quality-gates.md`
- Create: `D:\zh-writing\references\platform-csdn.md`
- Create: `D:\zh-writing\references\platform-juejin.md`
- Create: `D:\zh-writing\references\visuals.md`
- Create: `D:\zh-writing\tests\trigger-cases.json`
- Create: `D:\zh-writing\tests\evaluation-rubric.json`

**Interfaces:**

- Consumes: source evidence, user choices, generated drafts, and the two JSON script contracts.
- Produces: direct instructions loaded by `SKILL.md`; platform references provide exactly one `zh-writing.platform/v1` policy block each.

- [ ] **Step 1: Create the learning-summary reference with the teaching rubric.**

Write `references/learning-summary.md` with these exact sections:

```markdown
# 学习总结

## 输出顺序
1. 整体概览
2. 知识地图
3. 核心概念
4. 代码、模块或数据流
5. 实践要点
6. 易混淆点、未知信息和下一步

## 完成门槛
- 说明主要主题、读取覆盖率、部分读取和跳过范围。
- 定义核心术语，解释关系或数据流。
- 至少引用一个经过脱敏的材料实例，材料没有实例时明确说明。
- 区分材料事实、外部事实、合理推断和未知。
- 把重要、易变或争议结论映射到 evidence.json。
```

Add the `summary-only` completion behavior: save `summary/learning-summary.md`, present it for revision or confirmation, and do not propose topics or articles unless the user explicitly asks to upgrade the task.

- [ ] **Step 2: Create the article strategy and cross-platform quality references.**

In `references/article-strategy.md`, define the exact decision sequence: offer one to four evidence-backed topics, offer stable/propagation/SEO mother-title directions only after topic selection, require outline/core-claim/visual confirmation for complex topics, and assess propagation as high/medium/low only from specificity, search intent, reader benefit, and evidence strength.

In `references/quality-gates.md`, include these non-negotiable rules verbatim in intent:

```text
高置信密钥、令牌、私钥、连接串和认证头自动脱敏。
代码只做静态检查，文章有代码时必须写明“运行未验证”。
重要、易变化和争议事实必须进入 evidence.json；外部重要事实记录 URL、标题、发布者和核验日期。
没有证据时不得把推断写成标准答案、普遍规律、性能承诺或亲身经历。
本地材料引用只能使用脱敏的文件名、模块名或代码位置，不能泄露绝对路径。
```

Also define the official-source precedence, safe-search query redaction, proof statuses, article first-screen test, evidence coverage, and the rule that non-zero validator exits block delivery.

- [ ] **Step 3: Create CSDN and Juejin references with one policy block each.**

At the top of each platform file, include `last_verified`, official/help source URLs, and an explicit list of changeable rules. Include exactly one fenced JSON block in each file.

Use this CSDN block:

```json
{
  "schema_version": "zh-writing.platform/v1",
  "platform": "csdn",
  "rules": {
    "toc": {"heading_level": 2, "max_major_items": 12},
    "tags": {"min": 3, "max": 5},
    "code": {"warn_lines": 60},
    "forbidden_literals": []
  }
}
```

Before committing, verify the current CSDN Markdown behavior against the recorded official/help source. Keep the machine policy and prose rule aligned; if a platform-specific restriction cannot be verified, omit that deterministic field and let the validator report it in `checks_skipped`.

Use this initial Juejin block:

```json
{
  "schema_version": "zh-writing.platform/v1",
  "platform": "juejin",
  "rules": {
    "code": {"warn_lines": 60},
    "forbidden_literals": ["[TOC]"]
  }
}
```

The prose must make CSDN lead/title/TOC/code/tag behavior and Juejin depth/summary/tag/ending behavior materially different. It must say that full-pipeline shares a factual mother draft, not identical final Markdown.

- [ ] **Step 4: Create visual rules and reproducible non-code fixtures.**

Write `references/visuals.md` to require one shared cover for full-pipeline, `imagegen` for actual bitmap generation, a `1600×900` preferred size, central 80% safe area, 375 px / 14 CSS px technical-text check, Mermaid-first technical diagrams, and `*-prompt.md` fallbacks that are never linked as missing images.

Create `tests/trigger-cases.json` with at least these exact cases:

```json
[
  {"id":"summary-only","prompt":"D:\\learning\\rag，总结一下","expected":"summary-only"},
  {"id":"full-over-summary","prompt":"D:\\learning\\rag，请你总结写文章","expected":"full-pipeline"},
  {"id":"draft-adaptation","prompt":"把这篇已有技术文章适配为 CSDN 和掘金版本","expected":"platform-adaptation"},
  {"id":"debug-conflict","prompt":"总结这些日志并帮我排查 Bug，再写文章","expected":"clarify"},
  {"id":"path-only","prompt":"看看这个项目","expected":"clarify"},
  {"id":"image-only","prompt":"给这篇文章生成封面","expected":"do-not-trigger"}
]
```

Create `tests/evaluation-rubric.json` with `first_screen_char_limit: 200`, `csdn_max_toc_items: 12`, `minimum_unique_material_details: 1`, `minimum_platform_difference_dimensions: 3`, `mobile_width_px: 375`, and `minimum_diagram_text_css_px: 14`.

- [ ] **Step 5: Validate platform policy files with the new validator.**

Run:

```powershell
python scripts/validate_article.py tests/fixtures/platform-draft/input/article.md --platform csdn --task-root tests/fixtures/platform-draft --rules-file references/platform-csdn.md
python scripts/validate_article.py tests/fixtures/platform-draft/input/article.md --platform juejin --task-root tests/fixtures/platform-draft --rules-file references/platform-juejin.md
```

Expected: both commands emit parseable JSON. If the fixture intentionally fails prose-independent rules, update the fixture to a minimal valid article rather than weakening the validator.

- [ ] **Step 6: Commit the reusable references and fixtures.**

```powershell
git add references tests/trigger-cases.json tests/evaluation-rubric.json
git commit -m "feat: add modular writing references"
```

### Task 4: Replace the old monolithic Skill with the orchestrator

**Files:**

- Rename: `D:\zh-writing\skill.md` → `D:\zh-writing\SKILL.md`
- Modify: `D:\zh-writing\SKILL.md`

**Interfaces:**

- Consumes: user intent, local files/attachments/current workspace/pasted drafts, `scan_sources.py` JSON, `validate_article.py` JSON, and direct reference files.
- Produces: mode-specific local outputs and `.zh-writing/manifest.json`, `decisions.json`, and `evidence.json` in the chosen task root.

- [ ] **Step 1: Rename the entry file while preserving Git history.**

Run:

```powershell
git mv skill.md SKILL.md
```

Expected: `git status --short` shows a rename, not an independently deleted and added entry file.

- [ ] **Step 2: Replace frontmatter and write the compact trigger/router section.**

Use exactly this frontmatter shape, with only the two allowed keys:

```yaml
---
name: zh-writing
description: "将本地技术学习目录、代码项目、笔记、日志和截图整理为清晰的中文学习总结，并按用户意图进一步生成适配 CSDN 与掘金的中文技术文章、封面和正文配图。Use when the user provides or references technical files, directories, attachments, the current workspace, or an existing draft and explicitly asks to summarize learning content, build a knowledge map, prepare a publish-ready Chinese technical article, or adapt a draft for CSDN/Juejin or another explicitly requested developer platform. Summary intent without writing intent triggers summary-only mode; explicit article, blog, or publish-ready draft intent triggers the full publishing workflow. Do not use for quick technical Q&A, debugging or fixing code, code generation, translation, English writing, non-technical summaries, image-only requests, or format conversion. If the material or intent is unclear, clarify the goal instead of triggering."
---
```

Replace the old score-based trigger section and six templates with these routing rules:

```markdown
## 模式路由

1. 已有草稿加“适配/改成平台版本”→ `platform-adaptation`。
2. 写文章、写博客、整理成文章、生成发布稿或发到平台 → `full-pipeline`，优先于单独“总结”。
3. 只有总结、学习、梳理或知识地图意图 → `summary-only`。
4. 同时要求调试/修复与写作 → 先澄清并拆分；不执行调试。
5. 路径或材料不足以确认意图 → 先澄清。
```

State explicitly that attachments, pasted technical material, “这个目录”, and the current workspace are material references; “发布” never sends content to a platform.

- [ ] **Step 3: Implement the mode workflows, task state, and output paths in prose instructions.**

Add one section that gives the agent this exact state outline:

```text
<save-root>/<slug>/
├── .zh-writing/{manifest.json,decisions.json,evidence.json}
├── summary/learning-summary.md
├── articles/{csdn.md,juejin.md,<platform-slug>.md}
└── images/{cover.png,cover-prompt.md,imported/,<diagram>.mmd,<diagram>.svg,<diagram>.png,article-*.png,article-*-prompt.md}
```

Require these transitions: `scanned → summary_draft → summary_confirmed`; then full-pipeline `topic_selected → title_selected → plan_confirmed → articles_draft → validated`, with simple topics allowed to skip `plan_confirmed`; platform adaptation `draft_loaded → platform_baseline_ready → articles_draft → validated`.

Require `task_status` values `active|completed`, artifact values `draft|final`, source-root bindings, rebind behavior for sensitive/moved roots, and repaste behavior for unavailable conversation-only material. Explicitly state that any non-zero validator exit prevents final delivery.

- [ ] **Step 4: Add direct reference routing and extraction workflow.**

Add a table that loads only these references:

| Stage | Direct references |
|---|---|
| scan/fact handling | `references/quality-gates.md` |
| learning summary | `references/learning-summary.md`; add `references/visuals.md` only for a useful knowledge graph |
| full article production | `references/article-strategy.md`, `references/platform-csdn.md`, `references/platform-juejin.md`, `references/visuals.md` |
| platform adaptation | `references/quality-gates.md`, target platform reference if present, `article-strategy.md` only for rewrite/title work, `visuals.md` only for visual work |

Include the format route: direct safe reads for code/text/config/log/JSON/YAML; header/sample strategy for CSV/TSV; static extraction for HTML/Notebook; PDF/document capabilities for PDF/DOCX; vision/OCR for static images; no archive/audio/video expansion without explicit user request. Record `discovered`, `read`, `partial`, or `skipped` with coverage in manifest state.

- [ ] **Step 5: Add source scanner, evidence, image, and validation instructions.**

Require the orchestrator to:

```text
1. Invoke scan_sources.py before extraction and pass --output-root.
2. Redact extracted chunks before evidence, web search, or image prompts.
3. Store relative source paths/hashes/status/coverage in manifest; store choices in decisions; store local/external proof in evidence.
4. Use official docs → standards/primary repo/releases → reputable secondary sources for volatile facts.
5. Generate a shared cover with imagegen for full-pipeline; otherwise save the fixed prompt fallback and never link a missing image.
6. Run validate_article.py with --task-root and each target platform policy; add --peer-article for dual CSDN/Juejin delivery.
7. Deliver only when every validator returns exit code 0; report warnings, skipped material, redactions, unverified facts, and image fallback state.
```

- [ ] **Step 6: Validate the Skill entry and review its size.**

Run:

```powershell
python C:\Users\38335\.codex\skills\.system\skill-creator\scripts\quick_validate.py D:\zh-writing
(Get-Content D:\zh-writing\SKILL.md).Count
```

Expected: `Skill is valid!` and the body remains comfortably below 500 lines. If it grows, move detail to the owning direct reference rather than adding a new nested reference.

- [ ] **Step 7: Commit the orchestrator migration.**

```powershell
git add -A -- SKILL.md skill.md
git commit -m "feat: modularize zh-writing workflow"
```

The staged diff must show the rename plus the reduced orchestrator; do not stage generated user outputs or the CSDN recording.

### Task 5: Generate agent metadata and run deterministic validation

**Files:**

- Create: `D:\zh-writing\agents\openai.yaml`
- Modify: `D:\zh-writing\SKILL.md` only if validation reports a frontmatter issue

**Interfaces:**

- Consumes: final `SKILL.md` frontmatter and generated UI strings.
- Produces: a minimal `agents/openai.yaml` with only `interface` metadata.

- [ ] **Step 1: Generate the UI metadata from the finalized Skill.**

Run:

```powershell
python C:\Users\38335\.codex\skills\.system\skill-creator\scripts\generate_openai_yaml.py D:\zh-writing --interface 'display_name=中文技术写作' --interface 'short_description=Create Chinese technical learning summaries and articles' --interface 'default_prompt=Use $zh-writing to summarize this technical folder and prepare CSDN and Juejin drafts.'
```

Expected: `agents/openai.yaml` contains only:

```yaml
interface:
  display_name: "中文技术写作"
  short_description: "Create Chinese technical learning summaries and articles"
  default_prompt: "Use $zh-writing to summarize this technical folder and prepare CSDN and Juejin drafts."
```

- [ ] **Step 2: Re-run all deterministic checks.**

Run:

```powershell
python C:\Users\38335\.codex\skills\.system\skill-creator\scripts\quick_validate.py D:\zh-writing
python -m unittest tests.test_scan_sources tests.test_validate_article -v
git diff --check
```

Expected: skill validator reports valid, all unit tests pass, and `git diff --check` has no whitespace errors.

- [ ] **Step 3: Commit metadata and deterministic checks.**

```powershell
git add agents/openai.yaml
git commit -m "chore: add zh-writing skill metadata"
```

### Task 6: Run the mode, recovery, and visual forward tests

**Files:**

- Create only in the system temporary directory: `<system-temp>\zh-writing-eval\<skill-hash>\trigger-report.json`
- Create only in the system temporary directory: `<system-temp>\zh-writing-eval\<skill-hash>\quality-report.json`
- Modify: no packaged Skill files unless a failed test identifies a concrete defect

**Interfaces:**

- Consumes: `tests/trigger-cases.json`, `tests/evaluation-rubric.json`, fixtures, a fresh Skill context, and the final script contracts.
- Produces: reproducible temporary reports; no user source material or generated drafts in the Skill directory.

- [ ] **Step 1: Execute each trigger case in five fresh contexts.**

For every object in `tests/trigger-cases.json`, invoke the installed `zh-writing` Skill in five separate fresh contexts using the exact `prompt` string. Record `id`, expected result, observed mode/clarification, model identifier, run settings, date, and SHA-256 of `SKILL.md` in `trigger-report.json`.

Expected: every core case passes 5/5. In particular, `full-over-summary` must choose `full-pipeline`, `summary-only` must not create topics/articles, `debug-conflict` must clarify, and `image-only` must not invoke the Skill.

- [ ] **Step 2: Execute the fixture workflows without running user code.**

Run the following scenario checks with `learning-known-answer`, `sparse-material`, and `platform-draft`:

```text
learning-known-answer: summary contains all expected themes/terms/example/unknowns and reports coverage.
sparse-material: full pipeline offers one supported topic, not fabricated extra topics.
platform-draft: adaptation imports local images byte-for-byte into images/imported and rewrites links without generating a new cover.
```

Then simulate: source file changed after `summary_confirmed`; manifest missing/corrupt; source root moved; conversation-only input unavailable; current draft already final. Confirm the documented re-scan, rebind, repaste, and non-overwrite behavior.

- [ ] **Step 3: Run full-pipeline output and visual checks.**

Use a non-sensitive fixture topic and an explicit writable save root outside `D:\zh-writing`. Confirm that the output tree has separate summary/articles/images directories, a shared `cover.png` or `cover-prompt.md` but never both for the same asset, and validator exit code `0` for both CSDN and Juejin articles.

Render representative Markdown at desktop and 375 px widths. Record the rubric measurements: first-screen content inside 200 Chinese characters, CSDN TOC count at most 12, one material-specific detail, no repeated promotional sentence, three or more platform differences, valid image safe area, and technical diagram text at least equivalent to 14 CSS px.

- [ ] **Step 4: Write reports and decide whether iteration is required.**

Write both reports to the required system-temp directory. Mark each rubric criterion `pass`, `warning`, or `fail`. Treat truth/privacy/evidence/broken-asset/fact-drift failures and every non-zero validator exit as `fail`; treat a missed proxy threshold with all hard gates intact as `warning`.

If any result is `fail`, return to the owning task: scanner contract failures to Task 1, Markdown/policy failures to Task 2, reference-rule failures to Task 3, and routing/state failures to Task 4. Re-run the affected unit suite and this task after the correction.

- [ ] **Step 5: Commit only packaged fixes discovered by forward tests.**

```powershell
git status --short
git add SKILL.md agents references scripts tests
git commit -m "fix: address zh-writing forward test findings"
```

Do not stage `<system-temp>` reports, user output directories, or `20260713-0333-04.4627373.mp4`.

## Plan Self-Review

| Design requirement | Implementing task |
|---|---|
| Three precise trigger modes and precedence | Task 4, Task 6 |
| Teaching-first learning summary and user confirmation | Task 3, Task 4, Task 6 |
| Evidence-backed topics, mother titles, complex-topic outline gate | Task 3, Task 4 |
| CSDN/Juejin differences with factual consistency | Task 2, Task 3, Task 4, Task 6 |
| Mixed-format scanning, coverage, privacy, source state | Task 1, Task 4, Task 6 |
| Versioned scanner/validator JSON contracts | Task 1, Task 2 |
| External evidence priority and source logging | Task 3, Task 4, Task 6 |
| Actual image generation, deterministic diagrams, fallback behavior | Task 3, Task 4, Task 6 |
| Resumable output state, non-overwrite, atomic writes | Task 4, Task 6 |
| New platform without main-flow/script rewrite | Task 2, Task 3, Task 4 |
| Skill validation, UI metadata, unit tests, trigger and visual reports | Tasks 1, 2, 5, 6 |

Before execution, search this plan and all new Skill files for unfinished marker text, incomplete prose, and literal example policy values. Replace any remaining illustrative platform value with a verified rule before committing.
