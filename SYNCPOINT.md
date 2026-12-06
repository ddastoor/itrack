# iTrack End-of-Session Syncpoint & Next-Day Handoff (`SYNCPOINT.md`)

---

## 1. Syncpoint Metadata

- **Local Timestamp:** `2026-12-07T00:07:49+05:30` (IST)
- **Workspace Path:** `/home/dastoor/Projects/itrack`
- **Antigravity Session Link:** [cc3d5127-6f4c-428c-a34c-f16a7b2ce99f](conversation://cc3d5127-6f4c-428c-a34c-f16a7b2ce99f)
- **Branch & Remote:** `main` tracking `origin/main` (`https://github.com/ddastoor/itrack.git`)
- **Latest Released Version / Tag:** `v1.3.0` (`abc5570`, published on GitHub Releases with `itrack-v1.3.0.zip`)
- **User Note:** *"Make a note of this. I will continue tomorrow. Commit, check in, and push."*

---

## 2. Accomplished Today (All Verified & Released)

1. **`v1.2.0` (`e4e346a`) — Agile Taxonomy, Full CLI↔Web UI Parity, Human `--editor` & Single-Source-of-Truth `--self-learn`:**
   - Added native `epic`, `story`, and `subtask` issue types (`bug`, `feature`, `task`, `improvement`, `todo`, `epic`, `story`, `subtask`).
   - Upgraded `itrack.py --self-learn` (plain text + `--json`) and `INSTALLATION-INSTRUCTIONS.md` to declare iTrack the mandatory, exclusive single source of truth going forward (banning parallel `TODO.md`/chat-only trackers) with explicit Agile hierarchy mapping and cross-session continuity guidance (`AGENTS.md` / `CLAUDE.md`).
   - Closed remaining CLI↔Web UI parity gaps: `itrack.py view edit`, MCP `itrack_update_view`, Web UI Saved View editing, Web UI Git Post-Commit Hook status/install/remove controls, Web UI inline Comment Append & Comment status transitions, Sub-Issue type selector, opt-in human CLI `--editor` (`ITRACK_EDITOR`/`VISUAL`/`EDITOR`), and SSE live-refresh error-banner race fix.
2. **`v1.2.1` (`ce6f2a3`) — Zero-Bug QA & Testing Stack:**
   - Added `pyproject.toml`, `requirements-dev.txt`, `scripts/verify_all.py`, `.github/workflows/ci.yml` (Python `3.10`–`3.13` + Playwright Chromium), and `docs/testing.md` (linked from `AGENTS.md`).
   - Added `tests/unit_and_cli/test_property_fuzz_and_stress.py` (Python 3.10 AST gate, Hypothesis XSS/Markdown/validator/MCP fuzzers, stateful `IssueStore` SQLite integrity/FTS5/export-import state machine, 8-thread WAL concurrency stress) and `tests/ui_e2e/test_responsive_a11y_and_visual_e2e.py` (Desktop/Tablet/Mobile × Light/Dark layout, a11y, screenshots, back/forward history).
   - Caught and fixed a real Python 3.10/3.11 f-string `SyntaxError` in `itrack_core/richtext.py` and browser Back/Forward routing (`pushState` + `popstate`) in `itrack_core/ui.py`, plus resolved all 48 Mypy errors and 30 Ruff findings to zero.
3. **`v1.3.0` (`abc5570`) — Expanded 8-State Workflow Lifecycle:**
   - Expanded `VALID_STATUSES` from 5 to 8 states: `open`, `in_progress`, `in_review`, `blocked`, `on_hold`, `resolved`, `closed`, `canceled` (with shared `TERMINAL_STATUSES = ("closed", "canceled")` and `DONE_STATUSES = ("resolved", "closed", "canceled")`).
   - Updated SQLite sorting (`STATUS_SORT_RANK`), `closed_at` stamping/clearing, Ready Queue dependency unblocking, sub-issue & milestone rollups, stats, CLI/API/MCP/docs, and horizontally scrollable 8-column Web UI Kanban board.
   - Verified with full 6-stage `scripts/verify_all.py`: Ruff `0`, Mypy `0` (17 files), Bandit `-lll` `0`, **170 passed** unit/CLI/fuzz/stress tests, **33 passed** Playwright E2E/responsive/a11y tests, and `.egg` bundle self-verification.

---

## 3. Next Session Goal — Dogfooding iTrack on `/home/dastoor/Projects/itrack`

`iTrack v1.3.0` is functionally ready to dogfood on itself. Before initializing dogfooding in this repo, complete these **4 concrete setup steps** (captured from end-of-session analysis):

1. **Resolve the `AGENTS.md` / `.agents/rules/auto-commit-push-release.md` Conflict:**
   - Currently both files instruct agents to remove any root `itrack-issues/` directory before release. Update both rules so agents:
     - Never delete the live dogfood database,
     - Track all ongoing `itrack` work (epics, stories, subtasks, bug fixes, to-dos) inside the dogfood iTrack workspace, and
     - Clarify the repo-specific exception to `--self-learn`'s immutability rule (modifying `itrack_core/` is forbidden in *host* projects, whereas in `ddastoor/itrack` it is the actual product work).
2. **Add a Proper Root `.gitignore`:**
   - The repo root currently has no `.gitignore`. Ignore `itrack-issues/`, `.itrack-dogfood/`, `dist/`, `__pycache__/`, `.coverage*`, and `.pytest_cache/` so SQLite WAL files and daemon runtime files (`server.pid`, `server.lock`, `server.log`) are never accidentally committed.
   - Optionally use periodic `itrack.py export --format json` snapshots if cross-machine Git backup of issues is desired.
3. **Use a Pinned Release Bundle for Dogfooding (Recommended Safety Pattern):**
   - Unpack the verified `dist/itrack-v1.3.0.zip` into a gitignored folder (e.g., `.itrack-dogfood/itrack/`) and point it at the chosen dogfood `--data-dir`.
   - Benefits: (a) half-finished edits to `itrack_core/` can never break the active issue tracker or corrupt the live dogfood SQLite DB, and (b) we continuously dogfood the exact sourceless `.egg` drop-in bundle shipped to other projects, upgrading `.itrack-dogfood/` only after verified releases.
4. **Retire Legacy `todo.md` & Enable Git Commit Traceability:**
   - Either remove/archive legacy root `todo.md` or migrate any still-relevant items into iTrack as real `epic`/`story`/`task` tickets so iTrack is genuinely the single source of truth.
   - Run `git-hook install` so future commits containing `Refs #N` / `Fixes #N` / `Closes #N` auto-link to dogfood tickets.

### Open Preferences to Confirm Tomorrow Before Executing
1. **Dogfood data directory location:** Gitignored `./itrack-issues/` inside `/home/dastoor/Projects/itrack` vs. outside the repo (e.g., `~/.local/share/itrack-dogfood/`).
2. **Legacy `todo.md` disposition:** Retire/delete it, archive it, or import still-relevant backlog items into iTrack first.

---

## 4. Quick Resume Command Tomorrow

Tell the next session:
> *"Continue with SYNCPOINT.md — set up dogfooding iTrack on itself (data dir: `<choice>`, todo.md: `<choice>`)."*
