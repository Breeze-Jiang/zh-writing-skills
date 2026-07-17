# zh-writing Context Reduction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make ordinary learning-summary requests lightweight while retaining the full writing workflow only for prompts that explicitly ask to write an article.

**Architecture:** Reduce `SKILL.md` to intent routing, a short summary path, and an explicitly deferred article path. Keep existing references and scripts available, but load them only after the user requests the relevant stage.

**Tech Stack:** Markdown Skill instructions, existing Python scripts, existing fixtures.

## Global Constraints

- “总结” without article intent generates only a learning summary and stops.
- Any explicit article intent enters the writing workflow.
- Do not remove privacy, factuality, or static-code constraints; defer their detailed references until needed.
- Synchronize the final distributable files to Codex, Claude Code, and Trae.

---

### Task 1: Reduce initial Skill loading and make routing explicit

**Files:**

- Modify: `D:\zh-writing\SKILL.md`
- Modify: `D:\zh-writing\agents\openai.yaml`

**Interfaces:**

- Consumes: a path/material reference plus user intent.
- Produces: `summary-only` for summary intent, `full-pipeline` for explicit article intent, and `platform-adaptation` for existing-draft adaptation.

- [ ] **Step 1: Replace the frontmatter description and body with the compact router.**

Keep only the trigger boundary, the three routing rules, a three-step summary workflow, a four-step article workflow, and a direct reference-loading table. The summary path must read only `references/learning-summary.md`; the article path may then read article strategy, quality gates, target platform, and visuals references.

- [ ] **Step 2: Verify the compact entry contract.**

Run:

```powershell
(Get-Content D:\zh-writing\SKILL.md).Count
Select-String -Path D:\zh-writing\SKILL.md -Pattern '总结写文章|summary-only|full-pipeline'
```

Expected: body stays under 80 lines and includes all three exact routing names.

### Task 2: Forward-test both entry paths and synchronize globals

**Files:**

- Modify: `D:\zh-writing\tests\trigger-cases.json`
- Synchronize: `C:\Users\38335\.codex\skills\zh-writing`
- Synchronize: `C:\Users\38335\.agents\skills\zh-writing`
- Synchronize: `C:\Users\38335\.claude\skills\zh-writing`
- Synchronize: `C:\Users\38335\.trae\skills\zh-writing`

**Interfaces:**

- Consumes: the compact entry and `learning-known-answer` fixture.
- Produces: one summary-only simulation, one full-pipeline simulation, and matching global Skill copies.

- [ ] **Step 1: Add exact intent fixtures.**

Ensure `tests/trigger-cases.json` contains:

```json
{"id":"summary-only","prompt":"D:\\learning\\rag，总结一下","expected":"summary-only"}
{"id":"full-over-summary","prompt":"D:\\learning\\rag，请你总结写文章","expected":"full-pipeline"}
```

- [ ] **Step 2: Run deterministic checks and inspect the two simulated conversations.**

Run:

```powershell
<bundled-python> -m unittest tests.test_scan_sources tests.test_validate_article -v
```

Then use the compact Skill once with the summary-only fixture and once with the explicit writing fixture. Confirm the first conversation does not load article/platform/image instructions and the second loads them only after entering the writing branch.

- [ ] **Step 3: Synchronize the distributable files and verify hashes.**

Copy `SKILL.md`, `agents/`, `references/`, and the two Python scripts to each global target. Compare SHA-256 hashes of every installed `SKILL.md` with `D:\zh-writing\SKILL.md`.

- [ ] **Step 4: Commit the source revision.**

```powershell
git add SKILL.md agents/openai.yaml tests/trigger-cases.json docs/superpowers/plans/2026-07-14-zh-writing-context-reduction.md
git commit -m "fix: reduce zh-writing context usage"
```
