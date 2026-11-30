<!-- spec-baseline-commit: c1e250dcaef12cc061691a4eb9318bcf3d33d223 -->
# iTrack v1.1.5 — Exhaustive System Architecture & Technical Specification (`SPEC.md`)

> **Document Scope & Verification Basis:** This specification documents the exact "as-is" implementation of **iTrack `v1.1.5`** across `itrack.py`, `itrack-server.py`, `itrack_core/` (13 modules), `scripts/build_release.py`, `INSTALLATION-INSTRUCTIONS.md`, `itrack-requirements.txt`, `.agents/rules/auto-commit-push-release.md`, `AGENTS.md`, `SYNCPOINT.md`, `.syncpoint/`, `tests/unit_and_cli/`, and `tests/ui_e2e/` at baseline commit `c1e250dcaef12cc061691a4eb9318bcf3d33d223`. All symbols, SQLite tables, API routes, CLI commands, MCP tools, SPA `data-testid` hooks, environment variables, and constraints below were verified directly from source code.

## Table of Contents
- [1. System Overview & Purpose](#1-system-overview--purpose)
- [2. Tech Stack, Runtime & Dependencies](#2-tech-stack-runtime--dependencies)
- [3. Repository Structure & Module Inventory](#3-repository-structure--module-inventory)
- [4. System Architecture & Execution Lifecycle](#4-system-architecture--execution-lifecycle)
- [5. Data Architecture, Schemas & State Management](#5-data-architecture-schemas--state-management)
- [6. Interfaces, APIs, Routes, CLI & UI Surface](#6-interfaces-apis-routes-cli--ui-surface)
- [7. Core Domain Logic, Algorithms & Workflows](#7-core-domain-logic-algorithms--workflows)
- [8. Authentication, Authorization & Security Controls](#8-authentication-authorization--security-controls)
- [9. External Integrations & Third-Party Services](#9-external-integrations--third-party-services)
- [10. Configuration, Environment Variables & Feature Flags](#10-configuration-environment-variables--feature-flags)
- [11. Error Handling, Resilience & Observability](#11-error-handling-resilience--observability)
- [12. Build, Tooling, Testing & CI/CD Pipeline](#12-build-tooling-testing--cicd-pipeline)
- [13. Known Constraints, Quirk Behaviors & Technical Debt](#13-known-constraints-quirk-behaviors--technical-debt)

---

## 1. System Overview & Purpose

**iTrack** (`VERSION = "1.1.5"`) is a local-first, air-gapped SQLite + FTS5 + local-asset issue tracker designed for dual operation by human developers and autonomous AI coding agents with 100% behavioral parity between its headless CLI (`itrack.py`), built-in stdio MCP server (`itrack.py mcp`), FastAPI REST + SSE API (`itrack_core/api.py`), and zero-CDN single-document Web UI SPA (`itrack_core/ui.py`).

### Primary Capabilities & System Boundaries
- **Zero-Dependency Headless CLI & Built-In MCP Server:** `itrack.py` executes workspace initialization, self-discovery, issue CRUD, dependency-aware ready queue (`next`), atomic issue claiming (`claim`), cycle-safe blocking & parent/sub-issue hierarchies (`link`, `subissue`, `milestone`), ordered acceptance checklists (`checklist`, `check`), rich-text comments & `[SYNC-POINT]` handoffs, binary/image attachments, Saved Views (`view`), local Git commit & fenced `post-commit` hook traceability (`git-sync`, `git-hook`, `commit`), Workspace Pulse & cycle-time analytics (`stats`), Kanban board projections (`board`), dependency DAG queries (`graph`), live event polling/streaming (`events`), JSON/CSV/Markdown portability, and a zero-dependency stdio JSON-RPC 2.0 MCP server (`mcp`, exposing 20 typed tools) using Python's standard library alone (`markdown_it` and `httpx` enhance CommonMark parsing and loopback health polling when installed, with stdlib fallbacks when absent).
- **Optional Local Web UI, SSE & REST Daemon:** `itrack-server.py` (or `itrack.py server start` / `ui`) exposes the browser SPA, FastAPI HTTP API, and live `GET /api/events` Server-Sent Events stream over local loopback (`127.0.0.1:8000` by default or ephemeral `--port 0`), managed in background mode via PID/metadata files and cross-platform file locking (`fcntl.flock` on POSIX, `msvcrt.locking` on Windows).
- **Self-Discovery Ladder & Autonomous AI Agent Onboarding:** A progressive three-step CLI ladder (`itrack.py` -> `itrack.py --help` -> `itrack.py --options` / `itrack.py --self-learn`, each with `--json` contracts) teaches both humans and agents every command, MCP tool schema, constraint, ready-queue/atomic-claim protocol, `[SYNC-POINT]` handoff convention, status-lifecycle rule, and iTrack source-immutability rule.
- **Workspace Ownership Provenance:** Workspaces default to `./itrack-issues` (overrideable via `--data-dir` or `ITRACK_DATA_DIR`) and carry explicit `.itrack-marker.json` and SQLite `itrack_meta` ownership records so non-empty foreign folders are rejected non-destructively (`ConflictError`, exit `1`, HTTP `409`).
- **Multi-Python Portable Compiled Release Packaging:** `scripts/build_release.py` compiles all 13 `itrack_core/*.py` modules into sourceless `.pyc` bytecode inside `itrack_core-1.1.5-py3.12.egg` (plus extra host `python3.10`–`python3.13` eggs when installed) alongside compressed `EGG-INFO/universal_core.zlib` inside `dist/itrack-v1.1.5.zip`, loaded transparently across Python `3.10`–`3.13` by `itrack.py` and `itrack-server.py` via `zipimport` and `_UniversalEggFinder`.

### Target Runtime Environment
- **Operating Systems:** Linux, macOS, and Windows (POSIX uses `fcntl.flock` and `SIGTERM`/`SIGKILL`; Windows uses `msvcrt.locking` fallback in `itrack_core/server_ctl.py` and `CREATE_NEW_PROCESS_GROUP` / `DETACHED_PROCESS` when spawning detached servers; macOS/BSD falls back to `ps -p <pid> -o stat=` when `/proc` is absent).
- **Python Runtime:** CPython `3.10` through `3.13` both when running from the source checkout and when executing `dist/itrack-v1.1.5.zip` (`zipimport` for matching `-py3.<minor>.egg`, or `_UniversalEggFinder` meta-path fallback reading `EGG-INFO/universal_core.zlib` with zero `.py` files under `itrack_core/`).

---

## 2. Tech Stack, Runtime & Dependencies

### 2.1 Core Standard-Library Capabilities (Headless CLI & Stdio MCP Mode)
All headless CLI commands and `itrack.py mcp` run with zero third-party packages using CPython standard-library modules:
- `sqlite3` (with `ENABLE_FTS5` compiled in) for ACID relational persistence and FTS5 prefix full-text indexing.
- `argparse` (`_ITrackArgumentParser` with `allow_abbrev=False`), `sys`, `os`, `pathlib`, `json`, `csv`, `re`, `base64`, `hashlib`, `shlex`, `uuid`, `datetime` for CLI parsing, JSON envelopes, JSON-RPC 2.0 MCP framing, CSV/Markdown export, Git parsing, and deterministic timestamps.
- `html`, `html.parser` (`HTMLParser`) for strict allowlist HTML/XSS sanitization and ANSI-free terminal rich-text rendering.
- `fcntl` (POSIX) / `msvcrt` (Windows fallback), `signal`, `socket`, `subprocess`, `tempfile`, `threading`, `asyncio`, `urllib.request`, `webbrowser` for locking, ephemeral socket probing, detached daemon control, local `git` invocation, and proxy-bypassed `/api/health` checks.
- `zipimport`, `zipfile`, `zlib`, `importlib.abc`, `importlib.machinery`, `importlib.util`, `marshal` for sourceless `.egg` execution, universal Python `3.10`–`3.13` fallback loading, and deterministic release bundles.

### 2.2 Optional Server & Rich-Text Dependencies (`itrack-requirements.txt`)
| Package | Declared Constraint (`itrack-requirements.txt`) | Verified `.venvs/itrack` Version | Concrete Role & Absent-Dependency Behavior |
|---|---|---|---|
| `fastapi` | `>=0.110.0` | `0.165.0` (`starlette` `1.10.0`) | HTTP & SSE routing (`FastAPI`, `Request`, `Header`, `Query`, `Form`, `File`, `UploadFile`, `HTMLResponse`, `JSONResponse`, `Response`, `FileResponse`, `StreamingResponse`), `RequestValidationError` & `ITrackError` handlers in `itrack_core/api.py`. When absent, `itrack_core/__init__.py` provides a fallback `create_app()` raising `ServerError(message, code="missing_server_dependencies")`. |
| `uvicorn` | `>=0.29.0` | `0.54.0` | ASGI server invoked via `uvicorn.run(app, host=eff_host, port=eff_port, log_level="info")` in `itrack-server.py` and `itrack_core/cli.py`. Required only for HTTP server mode. |
| `pydantic` | `>=2.6.0` | `2.14.4` (`pydantic_core` `2.50.5`) | Required FastAPI core dependency installed with `itrack-requirements.txt` (`itrack_core/api.py` performs explicit dict/query decoding rather than custom `BaseModel` subclasses). |
| `python-multipart` | `>=0.0.9` | `0.0.34` | Required by Starlette/FastAPI `await request.form()` / `UploadFile` for `POST /api/assets` and `POST /api/issues/{number}/attachments`; explicitly checked at startup by `import multipart` in `itrack-server.py` and `itrack_core/cli.py`. |
| `httpx` | `>=0.27.0` | `0.28.1` | Used by `itrack_core/server_ctl.py` (`httpx.Client(trust_env=False, timeout=timeout)`) when installed and by FastAPI `TestClient` in tests. When absent in stdlib mode, `server_ctl.py` falls back seamlessly to `urllib.request.build_opener(urllib.request.ProxyHandler({}))`. |
| `markdown-it-py` | `>=3.0.0` | `4.3.0` (`mdurl` `0.1.2`) | Powers `MarkdownIt("commonmark", {"html": True, "breaks": True})` with `strikethrough` enabled and `code`/`reference` rules disabled in `itrack_core/richtext.py`. When absent, `richtext.py` falls back to its pure-stdlib line/inline parser `_fallback_markdown_to_html()`. |

### 2.3 Verification, Packaging & Tooling Dependencies (`.venvs/itrack`)
- `pytest` (`9.2.0`), `anyio` (`4.16.0`), `hypothesis` (`6.170.17`), `pluggy` (`1.7.0`): Test execution framework running `tests/unit_and_cli/` and `tests/ui_e2e/`.
- `playwright` (`1.65.2`, `greenlet` `3.5.6`): Headless Chromium browser automation (`playwright.sync_api`) for `tests/ui_e2e/`.
- `coverage` (`7.17.5`), `bandit` (`1.9.4`), `rich` (`15.0.0`), `PyYAML` (`6.0.4`), `opentelemetry-api` (`1.45.2`): Installed inside `.venvs/itrack` (note: `coverage` and `rich` are used only by retained legacy `tests/run_all.py` and `tests/test_01..test_09`, not imported anywhere by `itrack_core/`).
- `gh` (GitHub CLI) and `git`: `git` powers `itrack_core/git_tracker.py` (`git-sync`, `git-hook`, `commit inspect`); `gh` is used exclusively by `scripts/build_release.py --publish --repo ddastoor/itrack` to publish GitHub Releases.

---

## 3. Repository Structure & Module Inventory

### 3.1 Complete Tracked Repository Tree (68 Tracked Files)
```text
itrack/
├── .agents/
│   └── rules/
│       └── auto-commit-push-release.md   # (30 lines) Always-on workspace rule automating test/bump/release
├── .env.example                          # (102 lines) Retained v2.0.0 env template (partially stale vs v1.1.5)
├── .syncpoint/                           # EOD syncpoint handoff snapshot and continuity artifacts
│   ├── runtime-snapshot.txt              # (165 lines) Captures sanitized host/git/runtime state at checkpoint
│   └── artifacts/
│       ├── change-code-plan.md           # (284 lines) Architecture & acceptance checklist artifact
│       ├── feature-spec.md               # (30 lines) Feature specification artifact
│       ├── implementation_plan.md        # (35 lines) Historical release plan artifact
│       ├── locked-tests.json             # (29 lines) Locked active test manifest (25 test/helper paths)
│       └── orchestrate.py                # (812 lines) Workflow orchestration script artifact
├── AGENTS.md                             # (41 lines) Repository-root rule automating v1.1.x verification & releases
├── INSTALLATION-INSTRUCTIONS.md          # (160 lines) Agent & human 5-step bootstrap guide bundled in release zip
├── SPEC.md                               # Exhaustive "as-is" system specification (this document)
├── SYNCPOINT.md                          # (129 lines) Committed EOD syncpoint handoff record
├── itrack-requirements.txt               # (6 lines) Optional Web UI & Markdown runtime dependencies
├── itrack-server.py                      # (150 lines) HTTP server entrypoint with .egg/_UniversalEggFinder & Uvicorn
├── itrack.py                             # (108 lines) Headless CLI entrypoint with .egg/_UniversalEggFinder -> run_cli()
├── todo.md                               # (298 lines) Retained pre-refactor v2.0.0 engineering backlog
├── itrack_core/                          # (13 modules, 19,483 lines total; compiled into sourceless .egg)
│   ├── __init__.py                       # (175 lines) Public package facade exporting 78 symbols in __all__
│   ├── analytics.py                      # (382 lines) Workspace pulse, lead/cycle/blocked time & actor throughput engine
│   ├── api.py                            # (1,065 lines) FastAPI app factory, signal-chained lifespan, REST API & SSE /api/events
│   ├── cli.py                            # (2,920 lines) argparse subcommands, validation guards & stdout/JSON renderers
│   ├── discovery.py                      # (949 lines) Discovery ladder, --options manual & exhaustive --self-learn training
│   ├── exporter.py                       # (471 lines) Portable JSON/CSV/Markdown exporter & atomic two-pass JSON importer
│   ├── git_tracker.py                    # (347 lines) Local git commit scanner (Refs/Fixes/Closes #N) & fenced post-commit hook
│   ├── mcp_server.py                     # (649 lines) Zero-dependency JSON-RPC 2.0 stdio MCP server & 20-tool catalog
│   ├── models.py                         # (570 lines) VERSION="1.1.5", enums, errors, validators & 20 FEATURES_CATALOG cards
│   ├── richtext.py                       # (626 lines) CommonMark/stdlib renderer, XSS sanitizer & CLI formatter
│   ├── server_ctl.py                     # (845 lines) Detached daemon manager with fcntl/msvcrt lock & /proc/ps liveness fallbacks
│   ├── storage.py                        # (5,714 lines) Provenance guard, SQLite WAL+FTS5 engine, ready/claim/cycles/views/events
│   └── ui.py                             # (4,770 lines) Zero-CDN SPA (Table, Board, SVG DAG, Stats, Palette, Saved Views & SSE)
├── scripts/
│   └── build_release.py                  # (527 lines) Deterministic .egg + universal_core.zlib compiler, verifier & gh publisher
└── tests/
    ├── parity_helpers.py                 # (1,067 lines) Active shared twin-store canonicalizer & UI-CLI parity harness
    ├── unit_and_cli/                     # Active unit, storage, REST API, MCP, git & CLI suite (156 tests)
    │   ├── conftest.py                                        # (158 lines) Active CLIRunner, IssueStore & TestClient fixtures
    │   ├── test_attachments_and_bugfixes.py                   # (418 lines, 7 tests)
    │   ├── test_bug_hunt_regressions.py                       # (494 lines, 14 tests)
    │   ├── test_bug_hunt_round2_regressions.py                # (581 lines, 16 tests)
    │   ├── test_checklists_views_git_stats_mcp_events.py      # (771 lines, 9 tests)
    │   ├── test_cli_and_parity.py                             # (537 lines, 7 tests)
    │   ├── test_discovery_complete_onboarding.py              # (278 lines, 3 tests)
    │   ├── test_domain_richtext_and_storage.py                # (849 lines, 51 tests)
    │   ├── test_ready_claim_cycles_and_hierarchy.py           # (567 lines, 8 tests)
    │   ├── test_self_discovery_and_init.py                    # (1,111 lines, 9 tests)
    │   ├── test_server_lifecycle.py                           # (1,000 lines, 11 tests)
    │   ├── test_spec_matrix_lifecycle_and_parity.py           # (1,003 lines, 9 tests)
    │   ├── test_todo_cli_context_and_handoff.py               # (548 lines, 4 tests)
    │   └── test_twin_store_parity_unit.py                     # (265 lines, 8 tests)
    ├── ui_e2e/                           # Active Playwright Chromium UI E2E suite (31 tests)
    │   ├── conftest.py                                        # (190 lines) Ephemeral server subprocess + headless Chromium fixture
    │   ├── test_attachments_and_regressions_e2e.py            # (194 lines, 2 tests)
    │   ├── test_background_server_ui_e2e.py                   # (211 lines, 2 tests)
    │   ├── test_bug_hunt_round2_ui_e2e.py                     # (235 lines, 2 tests)
    │   ├── test_bug_hunt_ui_regressions_e2e.py                # (124 lines, 1 test)
    │   ├── test_new_features_and_parity_e2e.py                # (494 lines, 4 tests)
    │   ├── test_self_discovery_and_init_e2e.py                # (212 lines, 1 test)
    │   ├── test_spec_matrix_browser_e2e.py                    # (633 lines, 5 tests)
    │   ├── test_todo_sync_point_and_parity_e2e.py             # (372 lines, 3 tests)
    │   ├── test_ui_e2e_and_cli_parity.py                      # (728 lines, 6 tests)
    │   └── test_ui_first_twin_store_differential_parity_e2e.py  # (1,294 lines, 5 tests)
    ├── conftest.py                       # (252 lines) Legacy pre-adc7222 v2.0.0 pytest fixtures
    ├── helpers.py                        # (1,767 lines) Legacy pre-adc7222 v2.0.0 helper harness
    ├── run_all.py                        # (875 lines) Legacy pre-adc7222 v2.0.0 coverage orchestrator
    ├── test_01_guardrails_config_server_and_manual.py           # (1,886 lines, 17 legacy tests)
    ├── test_02_issue_crud_every_field_set_edit_and_clear.py     # (1,303 lines, 14 legacy tests)
    ├── test_03_folder_renames_with_spaces.py                    # (756 lines, 5 legacy tests)
    ├── test_04_rich_comments_embeds_and_attachments_matrix.py   # (1,204 lines, 9 legacy tests)
    ├── test_05_hierarchy_links_search_pagination_and_agile.py   # (2,539 lines, 27 legacy tests)
    ├── test_06_real_world_human_and_agent_workflows.py          # (1,025 lines, 3 legacy tests)
    ├── test_07_playwright_full_web_ui_every_feature.py          # (1,511 lines, 5 legacy tests)
    ├── test_08_bidirectional_cli_ui_parity_and_100pct_gate.py   # (1,457 lines, 3 legacy tests)
    └── test_09_concurrent_agent_stress_and_self_healing.py      # (708 lines, 5 legacy tests)
```
*(Local non-tracked workspace artifacts excluded via `.git/info/exclude`: `dist/`, `.workflow/`, `__pycache__/`, `.pytest_cache/`, `itrack-issues/`, and `.itrack_data/`.)*

### 3.2 Module-by-Module Responsibility Inventory (Core & Tooling)
| Path | Lines | Exact Responsibility |
|---|---|---|
| `itrack.py` | 108 | Thin CLI launcher: loads compatible `.egg` via `zipimport` or `_UniversalEggFinder` when `itrack_core/__init__.py` is absent, then invokes `itrack_core.cli.run_cli()`. |
| `itrack-server.py` | 150 | Thin Web UI/API server launcher: loads `.egg` / `_UniversalEggFinder`, checks `multipart`/`uvicorn`/`fastapi`, rejects empty/whitespace `--data-dir`, validates `--host`/`--port`/`--data-dir`, creates FastAPI app, runs `uvicorn.run`. |
| `itrack_core/__init__.py` | 175 | Package facade re-exporting all 78 public symbols in `__all__` with stdlib-safe `create_app` fallback when FastAPI is uninstalled. |
| `itrack_core/models.py` | 570 | Single source of truth for `VERSION = "1.1.5"`, `MAX_SQLITE_INT`, canonical enums, sort ranks, `ITrackError` hierarchy, 18 validators/normalizers, and enriched 20-card `FEATURES_CATALOG`. |
| `itrack_core/richtext.py` | 626 | `_MD_ENGINE` (`markdown-it-py` CommonMark with `reference` & `code` disabled) + stdlib fallback, allowlist `_SanitizingHTMLParser`, `_TextAndImageExtractor`, `validate_mandatory_rich_text`, and `_CliRichRenderer`. |
| `itrack_core/storage.py` | 5,714 | Provenance verification/initialization, 15-table SQLite WAL + FTS5 schema & auto-migrations, cycle-safe links & parent hierarchies, Ready Queue & atomic claiming, checklists, milestones, Kanban board & DAG queries, Saved Views, commits, `workspace_events` cursor store, and orphan cleanup. |
| `itrack_core/exporter.py` | 471 | Filtered/single/full `export_issues` (`json` with base64 assets + `saved_views` + checklists/commits/claims/parents, 23-column `csv`, `markdown`) and single-transaction `import_issues_json` with URL rewriting and two-pass `cloned_from`/`parent_number` remapping. |
| `itrack_core/git_tracker.py` | 347 | Pure-stdlib local `git` commit scanner (`parse_issue_refs`, `scan_git_commits`, `inspect_git_commit`, `sync_repo_commits`) for `Refs #N`/`Fixes #N`/`Closes #N` and fenced `.git/hooks/post-commit` hook manager (`install_git_hook`, `get_git_hook_status`, `remove_git_hook`). |
| `itrack_core/analytics.py` | 382 | Computes `compute_milestone_rollups` and `compute_workspace_stats` (status/priority/type/label distributions, lead/cycle/blocked hours, checklist burnup, and human-vs-agent throughput via `classify_actor_kind`). |
| `itrack_core/mcp_server.py` | 649 | Zero-dependency stdio JSON-RPC 2.0 MCP server (`run_mcp_stdio_server`) supporting both `Content-Length` and NDJSON framing plus `MCP_TOOLS_CATALOG` (`20` tools, `MCP_PROTOCOL_VERSION = "2024-11-05"`). |
| `itrack_core/server_ctl.py` | 845 | Detached daemon lifecycle manager (`start_server`, `stop_server`, `get_server_status`, `restart_server`) using `fcntl` / `msvcrt` lock fallback, `/proc` / `ps` liveness fallback, Windows process-group detach, and proxy-free `/api/health` verification. |
| `itrack_core/discovery.py` | 949 | `ZERO_ARG_TEXT`, `TOP_LEVEL_HELP_TEXT`, `--options` manual & structured payload, and comprehensive `--self-learn` AI training prompt & 16-rule JSON specification covering 100% of capabilities. |
| `itrack_core/cli.py` | 2,920 | `_ITrackArgumentParser` (`allow_abbrev=False`), position-independent global flags, leading `--help` rewriter, 48 top-level commands, orphan-asset rollback guards, and human/JSON renderers. |
| `itrack_core/api.py` | 1,065 | FastAPI `create_app`, signal-chained `lifespan` (`shutdown_event` + `stop_flag`), `_decode_json_bytes`, `_resolve_comment_actors`, 75 OpenAPI/app routes, and SSE `GET /api/events`. |
| `itrack_core/ui.py` | 4,770 | Air-gapped `_SPA_HTML`: `#list-view` (Ready Queue, Saved Views, inline Claim), `#board-view` (drag-and-drop Kanban + swimlanes), `#stats-view` (Pulse Dashboard), `#detail-view` (SVG DAG, Checklists, Sub-issues, Git commits, WYSIWYG comments), `Cmd/Ctrl+K` palette, shortcuts, Dark/Light theme, hash routing, MCP panel, and `EventSource` live sync. |
| `scripts/build_release.py` | 527 | Builds primary `.egg` (compiling all 13 modules into sourceless `.pyc` + `EGG-INFO/universal_core.zlib`) plus optional host Python `3.10`–`3.13` eggs inside `dist/itrack-v1.1.5.zip`, verifies native `zipimport` & `_UniversalEggFinder`, and publishes via `gh`. |
| `INSTALLATION-INSTRUCTIONS.md` | 160 | Self-contained 5-step agent & human setup guide documenting Python `3.10`–`3.13`, Linux/macOS/Windows runtime, `--self-learn` bootstrap, and MCP mode. |
| `SYNCPOINT.md` & `.syncpoint/` | 129 / 6 files | Committed EOD checkpoint narrative plus archived workflow artifacts and runtime snapshot from pre-release handoff. |
| `AGENTS.md` & `.agents/rules/auto-commit-push-release.md` | 41 / 30 | Repository-local Antigravity agent rules automating test verification, version bump, `.egg` bundle verification, commit, tag, push, and `gh` release publishing after code edits. |

### 3.3 Target Runtime Workspace On-Disk Layout (`<data_dir>/`, Default `./itrack-issues/`)
```text
<data_dir>/                              # Resolved via --data-dir -> $ITRACK_DATA_DIR -> ./itrack-issues
├── .itrack-marker.json                  # Ownership marker (app="itrack", marker="itrack-data-dir", schema_version=1)
├── itrack.db                            # Canonical SQLite database (WAL mode, foreign_keys=ON)
├── itrack.db-wal                        # SQLite WAL log file (when open/active)
├── itrack.db-shm                        # SQLite WAL shared-memory index (when open/active)
├── assets/                              # Binary attachments & embedded image files
│   └── <uuid4_hex><safe_ext>            # Content blobs referenced by assets.asset_id
├── server.pid                           # Background daemon PID (present only while server running)
├── server.json                          # Runtime metadata (pid, host, port, url, data_dir, command, started_at)
├── server.log                           # Combined stdout/stderr output from detached itrack-server.py
└── server.lock                          # File serialized via fcntl.flock (POSIX) or msvcrt.locking (Windows)
```

---

## 4. System Architecture & Execution Lifecycle

### 4.1 Entrypoint `.egg` & Universal Multi-Python Bootstrap (`itrack.py:15-100`, `itrack-server.py:16-103`)
Both `itrack.py` and `itrack-server.py` execute identical bootstrap code before importing `itrack_core`:
1. Resolve `_APP_DIR = Path(__file__).resolve().parent` and prepend it to `sys.path` if missing.
2. Check whether `(_APP_DIR / "itrack_core" / "__init__.py").is_file()`:
   - **Source checkout mode (`True`):** Skips `.egg` discovery and imports `itrack_core` directly from source `.py` files.
   - **Compiled bundle mode (`False`):**
     - Computes `_PY_TAG = f"-py{sys.version_info.major}.{sys.version_info.minor}.egg"` and scans `_APP_DIR.glob("itrack_core*.egg")`.
     - `_egg_sort_key(p: Path)` returns `(py_match, ver_tuple, p.name)` where `py_match = 1` if `p.name.endswith(_PY_TAG)`, `0` if `"-py" not in p.name`, and `-1` otherwise; `ver_tuple` parses `itrack_core-(\d+(?:\.\d+)*)` into integers.
     - Filters `[e for e in _all_eggs if _egg_sort_key(e)[0] >= 0]`, iterates `sorted(_valid_eggs, key=_egg_sort_key)` **ascending**, and inserts each at `sys.path[0]` so the highest `(py_match, ver_tuple, name)` takes top precedence for native `zipimport`.
     - When `_all_eggs` is non-empty, appends `_UniversalEggFinder(_all_eggs)` (`importlib.abc.MetaPathFinder` + `_UniversalEggLoader`) to the tail of `sys.meta_path` so if no native bytecode `.egg` matches the host interpreter (Python `3.10`, `3.11`, `3.12`, or `3.13`), Python loads `EGG-INFO/universal_core.zlib` directly from the highest-sorted `.egg` cleanly without shipping raw `.py` files under `itrack_core/`.
3. Wraps core imports in `try` / `except ImportError`: if loading fails, writes diagnostics to `sys.stderr` and exits `1`.

### 4.2 High-Level Component Topology
```mermaid
flowchart TD
    subgraph Clients["Callers and Operators"]
        AgentCLI["AI Coding Agent (--json CLI)"]
        HumanCLI["Human Operator (CLI Terminal)"]
        MCPClient["MCP Client (JSON-RPC 2.0 Stdio)"]
        Browser["Web Browser (Zero-CDN SPA + SSE)"]
    end

    subgraph CLILayer["itrack.py and itrack_core.cli"]
        EggLoaderCLI["Egg + Universal Loader (itrack.py)"]
        PreParse["Zero-Arg / Help Rewriter / --json Hint"]
        Parser["_ITrackArgumentParser (allow_abbrev=False)"]
        Handlers["CLI Command Handlers and Rollback Guards"]
        MCPServer["itrack_core.mcp_server (20 Tools)"]
    end

    subgraph ServerLayer["itrack-server.py and Server Control"]
        EggLoaderSrv["Egg + Universal Loader (itrack-server.py)"]
        ServerCtl["server_ctl (fcntl/msvcrt lock, /proc/ps check)"]
        FastAPI["itrack_core.api (create_app, 71 app routes + SSE)"]
        SPA["itrack_core.ui (_SPA_HTML)"]
    end

    subgraph CoreEngine["Core Domain, Analytics, Git and Storage"]
        Models["itrack_core.models (Enums, Validators, Errors)"]
        RichText["itrack_core.richtext (MarkdownIt / Stdlib + Sanitizer)"]
        GitTracker["itrack_core.git_tracker (scan, refs, post-commit hook)"]
        Analytics["itrack_core.analytics (stats, cycle/lead, milestones)"]
        Exporter["itrack_core.exporter (JSON / CSV / MD + Bundle Import)"]
        Store["IssueStore (RLock + BEGIN IMMEDIATE Transactions)"]
    end

    subgraph Disk["Workspace and Local Git"]
        Marker[".itrack-marker.json (Provenance)"]
        DB["itrack.db (15 Tables, SQLite WAL + FTS5)"]
        Assets["assets/ (UUID Binary Blobs)"]
        Runtime["server.pid / server.json / server.log / server.lock"]
        GitRepo["Local Git Repo (.git history and hooks/post-commit)"]
    end

    AgentCLI --> EggLoaderCLI
    HumanCLI --> EggLoaderCLI
    MCPClient -->|"Stdio JSON-RPC 2.0"| EggLoaderCLI
    EggLoaderCLI --> PreParse
    PreParse --> Parser
    Parser --> Handlers
    Handlers --> Store
    Handlers --> MCPServer
    Handlers --> GitTracker
    Handlers --> Analytics
    Handlers --> Exporter
    Handlers --> ServerCtl
    MCPServer --> Store
    MCPServer --> GitTracker
    MCPServer --> Analytics
    Browser -->|"HTTP Loopback + SSE /api/events"| FastAPI
    FastAPI --> SPA
    FastAPI --> Store
    FastAPI --> GitTracker
    FastAPI --> Analytics
    FastAPI --> MCPServer
    FastAPI --> Exporter
    ServerCtl -->|"Spawns / Probes /api/health"| EggLoaderSrv
    EggLoaderSrv --> FastAPI
    ServerCtl --> Runtime
    Store --> Models
    Store --> RichText
    Exporter --> RichText
    Exporter --> Store
    Analytics --> Models
    GitTracker --> GitRepo
    Store <--> DB
    Store <--> Marker
    Store <--> Assets
```

### 4.3 Startup, Concurrency & Execution Sequences
- **CLI Direct Execution & Stdio MCP Mode:** Mutating/query subcommands resolve `data_dir`, instantiate `IssueStore(data_dir)` directly against SQLite WAL (running `ensure_itrack_directory` -> `verify_itrack_directory`), execute inside a single `BEGIN IMMEDIATE` through `COMMIT` transaction, close the store in `finally`, and print JSON or plain text. Under `itrack.py mcp` (without `--manifest`), `run_mcp_stdio_server(store)` reads `Content-Length` or NDJSON JSON-RPC 2.0 frames on stdin until EOF while reserving `stdout` strictly for JSON-RPC responses.
- **HTTP Server Startup, Concurrency & Fast SSE Shutdown:**
  - `create_app(data_dir)` opens `IssueStore(data_dir)` synchronously at startup (`ConflictError` on foreign directories) and creates paired `shutdown_event = asyncio.Event()` and `stop_flag = threading.Event()`.
  - FastAPI's `_lifespan` context manager chains `signal.SIGINT` and `signal.SIGTERM` handlers onto Uvicorn's main-thread signal handlers so incoming termination signals immediately set `stop_flag` and wake `shutdown_event`, closing active `/api/events` SSE streams in `<100ms` instead of deadlocking Uvicorn graceful shutdown.
  - Multi-thread synchronization uses per-workspace `threading.RLock` (`_WORKSPACE_LOCKS`) inside each process; multi-process synchronization uses SQLite `WAL` + `PRAGMA busy_timeout=10000` + `BEGIN IMMEDIATE`; daemon lifecycle (`start`, `stop`, `restart`) serializes via `_server_lock` (`fcntl.flock` / `msvcrt.locking`) on `<data_dir>/server.lock`.
  - In the Web UI, stale async fetches are discarded via `state.listReqSeq` and `state.detailReqSeq`, and `EventSource("/api/events")` debounces refreshes (`120ms`) while skipping detail DOM re-renders whenever inline issue, comment, or checklist editors are active.

```mermaid
sequenceDiagram
    participant Caller as "Agent or User"
    participant CLI as "itrack.py (server_ctl)"
    participant Lock as "server.lock (fcntl/msvcrt)"
    participant Daemon as "itrack-server.py (FastAPI)"
    participant Store as "IssueStore (RLock + SQLite WAL)"

    Caller->>CLI: "itrack.py server start --host 127.0.0.1 --port 0 --json"
    CLI->>Store: "ensure_itrack_directory(data_dir)"
    alt "Non-empty dir without valid .itrack-marker.json or legacy DB"
        Store-->>Caller: "Exit 1 (ConflictError: foreign_directory) before server.lock"
    end
    CLI->>Lock: "Acquire exclusive server.lock"
    CLI->>Daemon: "Allocate ephemeral free port and spawn detached child"
    Daemon->>Store: "create_app(data_dir) -> verify provenance and run DB migrations"
    loop "Poll until timeout (default 15.0s, 50ms interval)"
        CLI->>Daemon: "GET /api/health (proxies bypassed)"
        Daemon-->>CLI: "200 OK (status=ok, data_dir, pid)"
    end
    CLI->>CLI: "Atomic write server.pid and server.json"
    CLI->>Lock: "Release server.lock"
    CLI-->>Caller: "JSON result with url, pid, data_dir, log_file"
```

---

## 5. Data Architecture, Schemas & State Management

### 5.1 SQLite Connection Settings, Migrations & Entity-Relationship Diagram
Every `IssueStore` opens `itrack.db` with `check_same_thread=False`, `isolation_level=None` (explicit manual transaction control), `timeout=15.0`, `row_factory = sqlite3.Row`, and executes:
```sql
PRAGMA busy_timeout=10000;
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
```
**Idempotent Schema & FTS5 Migrations (`_init_db_once`):** On initialization:
1. Executes `CREATE TABLE IF NOT EXISTS` for all 14 regular tables and creates `issues_fts` (`fts5`) if missing.
2. Inspects `PRAGMA table_info(issues);` and automatically appends missing columns on pre-`v1.1.4` databases: `parent_number INTEGER REFERENCES issues(number) ON DELETE SET NULL`, `claimed_by TEXT`, and `claimed_at TEXT`, followed by `CREATE INDEX IF NOT EXISTS idx_issues_parent ON issues(parent_number);`.
3. Inspects `PRAGMA table_info(issues_fts);` and if `"attachments_text"` is absent, drops `issues_fts`, recreates it with `attachments_text`, and backfills all existing issues ordered by `number ASC`.

```mermaid
erDiagram
    COUNTERS {
        TEXT name PK
        INTEGER value
    }
    ITRACK_META {
        TEXT key PK
        TEXT value
    }
    SAVED_VIEWS {
        INTEGER id PK
        TEXT name
        TEXT view_mode
        TEXT sort_by
        TEXT sort_order
    }
    WORKSPACE_EVENTS {
        INTEGER id PK
        TEXT event_type
        INTEGER issue_number
        TEXT actor
        TEXT created_at
    }
    ISSUES {
        INTEGER number PK
        TEXT summary
        TEXT status
        TEXT priority
        TEXT issue_type
        INTEGER archived
        INTEGER cloned_from
        INTEGER parent_number FK
        TEXT claimed_by
        TEXT claimed_at
        TEXT created_at
        TEXT updated_at
        TEXT closed_at
    }
    LABELS {
        TEXT name PK
        TEXT color
        TEXT created_at
    }
    ISSUE_LABELS {
        INTEGER issue_number PK
        TEXT label_name PK
    }
    ISSUE_RELATIONSHIPS {
        INTEGER id PK
        INTEGER source_number FK
        TEXT relation_type
        INTEGER target_number FK
        TEXT created_at
    }
    ISSUE_CHECKLISTS {
        INTEGER id PK
        INTEGER issue_number FK
        INTEGER position
        TEXT title
        INTEGER completed
    }
    ISSUE_COMMITS {
        INTEGER id PK
        INTEGER issue_number FK
        TEXT sha
        TEXT link_kind
        TEXT committed_at
    }
    COMMENTS {
        INTEGER id PK
        INTEGER issue_number FK
        TEXT author
        TEXT body
        INTEGER is_edited
        TEXT created_at
        TEXT updated_at
    }
    ACTIVITY_LOG {
        INTEGER id PK
        INTEGER issue_number FK
        TEXT event_type
        TEXT actor
        TEXT summary
        TEXT created_at
    }
    ASSETS {
        TEXT asset_id PK
        TEXT original_filename
        TEXT mime_type
        INTEGER size_bytes
        TEXT sha256
        TEXT created_at
    }
    ISSUE_ATTACHMENTS {
        INTEGER id PK
        INTEGER issue_number FK
        INTEGER comment_id FK
        TEXT asset_id FK
        TEXT filename
        TEXT uploaded_by
        TEXT created_at
    }

    ISSUES o|--o{ ISSUES : "parent_of"
    ISSUES ||--o{ ISSUE_LABELS : "tagged_with"
    LABELS ||--o{ ISSUE_LABELS : "applied_to"
    ISSUES ||--o{ ISSUE_RELATIONSHIPS : "source_for"
    ISSUES ||--o{ ISSUE_RELATIONSHIPS : "target_of"
    ISSUES ||--o{ ISSUE_CHECKLISTS : "tracks"
    ISSUES ||--o{ ISSUE_COMMITS : "linked_commits"
    ISSUES ||--o{ COMMENTS : "has"
    ISSUES ||--o{ ACTIVITY_LOG : "audits"
    ISSUES ||--o{ ISSUE_ATTACHMENTS : "owns"
    COMMENTS ||--o{ ISSUE_ATTACHMENTS : "scopes"
    ASSETS ||--o{ ISSUE_ATTACHMENTS : "backed_by"
```

### 5.2 Complete SQLite Table & Index Specification (15 Tables, 17 Indexes)

| # | Table / Virtual Table | Columns (`name : type : nullability : default : constraint`) | Purpose & Notes |
|---|---|---|---|
| 1 | `itrack_meta` | `key TEXT PRIMARY KEY`, `value TEXT NOT NULL` | Stores `app` (`"itrack"`), `marker` (`"itrack-data-dir"`), `schema_version` (`"1"`), `workspace_id`, `created_at`, `app_version` (`"1.1.5"`). |
| 2 | `counters` | `name TEXT PRIMARY KEY`, `value INTEGER NOT NULL` | Seeded with `('issue_number', 0)`; monotonically incremented on issue creation/clone/import and never decremented on delete. |
| 3 | `issues` | `number INTEGER PRIMARY KEY`, `summary TEXT NOT NULL`, `description TEXT NOT NULL`, `description_text TEXT NOT NULL`, `description_images_json TEXT NOT NULL DEFAULT '[]'`, `status TEXT NOT NULL DEFAULT 'open'`, `priority TEXT NOT NULL DEFAULT 'medium'`, `issue_type TEXT NOT NULL DEFAULT 'task'`, `assignee TEXT NULL`, `reporter TEXT NULL`, `milestone TEXT NULL`, `due_date TEXT NULL`, `archived INTEGER NOT NULL DEFAULT 0`, `cloned_from INTEGER NULL`, `parent_number INTEGER NULL REFERENCES issues(number) ON DELETE SET NULL`, `claimed_by TEXT NULL`, `claimed_at TEXT NULL`, `created_at TEXT NOT NULL`, `updated_at TEXT NOT NULL`, `closed_at TEXT NULL` | Core issue table (`cloned_from` omits FK intentionally; `parent_number` self-references `issues(number)` and clears on parent deletion; `claimed_by`/`claimed_at` track atomic agent claims). |
| 4 | `labels` | `name TEXT PRIMARY KEY`, `color TEXT NOT NULL DEFAULT '#3b82f6'`, `created_at TEXT NOT NULL` | Global workspace label definitions; exact-case `PRIMARY KEY` lookup. |
| 5 | `issue_labels` | `issue_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE`, `label_name TEXT NOT NULL REFERENCES labels(name) ON UPDATE CASCADE ON DELETE CASCADE`, `PRIMARY KEY (issue_number, label_name)` | Join table syncing label renames (`ON UPDATE CASCADE`) and deletions (`ON DELETE CASCADE`). |
| 6 | `issue_relationships` | `id INTEGER PRIMARY KEY AUTOINCREMENT`, `source_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE`, `relation_type TEXT NOT NULL`, `target_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE`, `created_at TEXT NOT NULL`, `UNIQUE (source_number, relation_type, target_number)` | Directed edge storage projected symmetrically via `INVERSE_RELATIONSHIP_MAP`; `blocks`/`blocked_by` edges are cycle-checked transitively. |
| 7 | `comments` | `id INTEGER PRIMARY KEY AUTOINCREMENT`, `issue_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE`, `author TEXT NOT NULL`, `body TEXT NOT NULL`, `body_text TEXT NOT NULL`, `images_json TEXT NOT NULL DEFAULT '[]'`, `is_edited INTEGER NOT NULL DEFAULT 0`, `created_at TEXT NOT NULL`, `updated_at TEXT NOT NULL` | Chronological issue comments supporting `[SYNC-POINT]` handoff markers and inline images. |
| 8 | `activity_log` | `id INTEGER PRIMARY KEY AUTOINCREMENT`, `issue_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE`, `event_type TEXT NOT NULL`, `actor TEXT NOT NULL`, `summary TEXT NOT NULL`, `changes_json TEXT NOT NULL DEFAULT '[]'`, `created_at TEXT NOT NULL` | Immutable chronological audit log recording `{field, old, new}` diffs; also drives lead/cycle/blocked timing and actor throughput in `analytics.py`. |
| 9 | `assets` | `asset_id TEXT PRIMARY KEY`, `original_filename TEXT NOT NULL`, `mime_type TEXT NOT NULL`, `size_bytes INTEGER NOT NULL`, `sha256 TEXT NOT NULL`, `alt TEXT NOT NULL DEFAULT ''`, `created_at TEXT NOT NULL` | Metadata registry for on-disk blobs in `assets/<asset_id>`. |
| 10 | `issue_attachments` | `id INTEGER PRIMARY KEY AUTOINCREMENT`, `issue_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE`, `comment_id INTEGER NULL REFERENCES comments(id) ON DELETE CASCADE`, `asset_id TEXT NOT NULL REFERENCES assets(asset_id)`, `filename TEXT NOT NULL`, `mime_type TEXT NOT NULL`, `size_bytes INTEGER NOT NULL`, `sha256 TEXT NOT NULL`, `description TEXT NOT NULL DEFAULT ''`, `uploaded_by TEXT NOT NULL DEFAULT 'anonymous'`, `created_at TEXT NOT NULL` | Issue-scoped (`comment_id IS NULL`) or comment-scoped (`comment_id IS NOT NULL`) file attachment links (`assets` row lacks `ON DELETE CASCADE` so orphan cleanup runs explicitly across inline images and attachments). |
| 11 | `issues_fts` | Virtual FTS5 table: `issue_number UNINDEXED`, `number_text`, `summary`, `description_text`, `comments_text`, `attachments_text` | Synchronized per issue mutation via `_sync_fts()`. `attachments_text` indexes attachment filenames, descriptions, image `alt` texts, and inline asset `original_filename`s. |
| 12 | `issue_checklists` | `id INTEGER PRIMARY KEY AUTOINCREMENT`, `issue_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE`, `position INTEGER NOT NULL`, `title TEXT NOT NULL`, `completed INTEGER NOT NULL DEFAULT 0`, `created_by TEXT NOT NULL DEFAULT 'anonymous'`, `completed_by TEXT NULL`, `created_at TEXT NOT NULL`, `updated_at TEXT NOT NULL`, `completed_at TEXT NULL` | First-class ordered acceptance checklist items per issue; contributes `checklist_progress` (`done`, `total`, `pct`) to list/detail/board/milestone responses. |
| 13 | `issue_commits` | `id INTEGER PRIMARY KEY AUTOINCREMENT`, `issue_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE`, `sha TEXT NOT NULL`, `short_sha TEXT NOT NULL`, `branch TEXT NOT NULL DEFAULT ''`, `author TEXT NOT NULL DEFAULT ''`, `committed_at TEXT NOT NULL`, `subject TEXT NOT NULL`, `files_json TEXT NOT NULL DEFAULT '[]'`, `link_kind TEXT NOT NULL DEFAULT 'refs'`, `created_at TEXT NOT NULL`, `UNIQUE (issue_number, sha)` | Linked local Git commits per issue from `git-sync` or manual linking (`refs`, `fixes`, `closes`). |
| 14 | `saved_views` | `id INTEGER PRIMARY KEY AUTOINCREMENT`, `name TEXT NOT NULL UNIQUE`, `description TEXT NOT NULL DEFAULT ''`, `filters_json TEXT NOT NULL DEFAULT '{}'`, `sort_by TEXT NOT NULL DEFAULT 'number'`, `sort_order TEXT NOT NULL DEFAULT 'asc'`, `view_mode TEXT NOT NULL DEFAULT 'table'`, `group_by TEXT NULL`, `created_by TEXT NOT NULL DEFAULT 'anonymous'`, `created_at TEXT NOT NULL`, `updated_at TEXT NOT NULL` | Named workspace query/layout presets supporting both `table` and `board` execution across CLI, REST API, and Web UI. |
| 15 | `workspace_events` | `id INTEGER PRIMARY KEY AUTOINCREMENT`, `event_type TEXT NOT NULL`, `issue_number INTEGER NULL`, `actor TEXT NOT NULL DEFAULT 'anonymous'`, `summary TEXT NOT NULL DEFAULT ''`, `payload_json TEXT NOT NULL DEFAULT '{}'`, `created_at TEXT NOT NULL` | Ordered monotonic workspace event stream polled by `GET /api/events` SSE and `itrack.py events`. |

**All 17 Non-Unique B-Tree Indexes:** `idx_issues_status ON issues(status)`, `idx_issues_priority ON issues(priority)`, `idx_issues_type ON issues(issue_type)`, `idx_issues_assignee ON issues(assignee)`, `idx_issues_archived ON issues(archived)`, `idx_issues_parent ON issues(parent_number)`, `idx_comments_issue ON comments(issue_number, id)`, `idx_activity_issue ON activity_log(issue_number, id)`, `idx_rel_source ON issue_relationships(source_number)`, `idx_rel_target ON issue_relationships(target_number)`, `idx_att_issue ON issue_attachments(issue_number, id)`, `idx_att_comment ON issue_attachments(comment_id, id)`, `idx_att_asset ON issue_attachments(asset_id)`, `idx_checklist_issue ON issue_checklists(issue_number, position, id)`, `idx_commits_issue ON issue_commits(issue_number, committed_at, id)`, `idx_commits_sha ON issue_commits(sha)`, `idx_workspace_events_id ON workspace_events(id)`.

### 5.3 Provenance, Server Runtime & JSON Schemas
- **`.itrack-marker.json`**:
  `{"app": "itrack", "marker": "itrack-data-dir", "schema_version": 1, "app_version": "1.1.5", "workspace_id": "<uuid4_hex>", "created_at": "<utc_iso>", "created_by": "itrack", "data_dir_name": "<dir_name>"}`
- **`server.json`**:
  `{"pid": int, "host": str, "port": int, "url": str, "data_dir": str, "pid_file": str, "meta_file": str, "log_file": str, "started_at": str, "command": [str]}`
- **Web UI Client `state` Store (`itrack_core/ui.py`):**
  `page` (`1`), `per_page` (`10`), `sort_by` (`"number"`), `sort_order` (`"asc"`), `lastTotalPages`, `search` (`""`), `status` (`""`), `priority` (`""`), `issue_type` (`""`), `label` (`""`), `assignee` (`""`), `reporter` (`""`), `milestone` (`""`), `created_from` (`""`), `created_to` (`""`), `updated_from` (`""`), `updated_to` (`""`), `archived` (`"exclude"`), `ready_only` (`false`), `parent_number` (`""`), `activeView` (`"list"`), `boardGroupBy` (`"none"`), `savedViews` (`Array`), `activeRowIdx` (`-1`), `selectedNumbers` (`Set`), `currentItems` (`Array`), `currentIssue` (`Object | null`), `editingCommentId` (`number | null`), `pendingDeleteAction` (`Function | null`), `stagedCreateAttachments` (`Array`), `stagedCommentAttachments` (`Array`), `editMarkedRemoveAttachmentIds` (`Set`), `editCommentMarkedRemoveIds` (`Set`), `listReqSeq` (`0`), `detailReqSeq` (`0`), `eventSource` (`EventSource | null`), `sseRefreshTimer` (`number | null`). Theme preference persists in `localStorage` under `"itrack-theme"` (`"light"` default or `"dark"`).

### 5.4 Canonical Domain Constants, Enums & Validators (`itrack_core/models.py`)
- **Constants & Enums:**
  - `VERSION = "1.1.5"`, `MAX_SQLITE_INT = (1 << 63) - 1` (`9223372036854775807`), `SYNC_POINT_MARKER = "[SYNC-POINT]"`.
  - `VALID_STATUSES = ("open", "in_progress", "blocked", "resolved", "closed")` (`DEFAULT_STATUS = "open"`; `STATUS_SORT_RANK`: `open=1`, `in_progress=2`, `blocked=3`, `resolved=4`, `closed=5`).
  - `VALID_PRIORITIES = ("low", "medium", "high", "critical")` (`DEFAULT_PRIORITY = "medium"`; `PRIORITY_SORT_RANK`: `low=1`, `medium=2`, `high=3`, `critical=4`).
  - `VALID_ISSUE_TYPES = ("bug", "feature", "task", "improvement", "todo")` (`DEFAULT_ISSUE_TYPE = "task"`).
  - `VALID_RELATIONSHIP_TYPES = ("blocks", "blocked_by", "relates_to", "duplicates")`; `INVERSE_RELATIONSHIP_MAP = {"blocks": "blocked_by", "blocked_by": "blocks", "relates_to": "relates_to", "duplicates": "duplicated_by", "duplicated_by": "duplicates"}`.
  - `VALID_SORT_FIELDS = ("number", "created_at", "updated_at", "priority", "status", "summary")`; `SORT_FIELD_ALIASES` maps `"id" -> "number"`, `"created" -> "created_at"`, `"updated" -> "updated_at"`, plus identity mappings.
  - `VALID_SORT_ORDERS = ("asc", "desc")`; `VALID_EXPORT_FORMATS = ("json", "csv", "markdown")`; `VALID_ATTACHMENT_SCOPES = ("issue", "comment")`.
  - `VALID_VIEW_MODES = ("table", "board")`; `VALID_BOARD_GROUP_BY = ("priority", "milestone", "assignee")`; `VALID_COMMIT_LINK_KINDS = ("refs", "fixes", "closes")`.
  - `VALID_EVENT_TYPES` (31 canonical events): `issue_created`, `issue_updated`, `issue_closed`, `issue_reopened`, `issue_claimed`, `issue_cloned`, `issue_archived`, `issue_restored`, `issue_deleted`, `comment_added`, `comment_updated`, `comment_deleted`, `relationship_added`, `relationship_removed`, `checklist_added`, `checklist_updated`, `checklist_deleted`, `subissue_created`, `commit_linked`, `commit_unlinked`, `git_synced`, `view_created`, `view_deleted`, `attachment_added`, `attachment_removed`, `label_created`, `label_renamed`, `label_deleted`, `bulk_updated`, `bulk_deleted`, `imported`.
- **Validators (`itrack_core/models.py`):**
  - `utc_now_iso()`, `parse_issue_number(raw)` (rejects `bool`, Unicode digits, non-positive, `> MAX_SQLITE_INT`; strips leading `#`), `parse_positive_int(raw, field_name="id")`, `validate_summary(raw)`, `validate_iso_date(raw, field_name="due_date")`, `normalize_timestamp_utc(raw, field_name="timestamp", default=None)` and `normalize_filter_bound(raw, *, is_upper, field_name)` (both catch `(ValueError, OverflowError)` across parsing and `.astimezone()` conversion), `validate_enum`, `validate_sort_by`, `validate_sort_order`, `validate_optional_text`, `validate_label_name`, `validate_hex_color(raw, default="#3b82f6")`, `normalize_label_list`, `sanitize_attachment_filename`, `validate_view_name` (single-line, non-empty, `<= 100` chars), `validate_checklist_text` (single-line, non-empty), `validate_git_sha` (`^[0-9a-fA-F]{7,64}$`, normalized lowercase).
- **Features Catalog (`FEATURES_CATALOG`, 20 entries updated across descriptions/commands):** `issue-creation`, `paginated-listing`, `multi-field-filtering`, `full-text-search`, `multi-field-sorting`, `issue-detail-and-lookup`, `edit-and-workflow`, `relationships`, `labels-management`, `clone-archive-delete`, `bulk-operations`, `rich-text-and-images`, `rich-text-comments`, `activity-audit-log`, `export-and-import`, `features-discovery`, `background-server-management`, `attachments`, `cli-self-discovery-ladder`, `workspace-init-provenance`.

---

## 6. Interfaces, APIs, Routes, CLI & UI Surface

### 6.1 FastAPI REST API & SSE (`itrack_core/api.py`, 71 App Route Paths / 75 OpenAPI Routes)
No authentication, CORS middleware, CSP header, or `X-Actor` header exists; actor/author identity is accepted per JSON body, multipart form field, or query parameter. `_resolve_comment_actors` pre-validates optional `author` and `actor` strings via `validate_optional_text` prior to DB writes on comment mutation endpoints. `RequestValidationError` is remapped from HTTP `422` to HTTP `400`.

| Method & Path | Parameters (`Path` / `Query` / `Form` / `Header` / `JSON`) | Success Response | Error Statuses |
|---|---|---|---|
| `GET /`, `GET /ui` | None | `200 OK` `text/html; charset=utf-8` (`render_spa_html()`) | `500` |
| `GET /api/health` | None | `200 OK`: `{"status": "ok", "data_dir", "pid", "version", "workspace_id", "provenance_verified": true}` | `409`, `500` |
| `GET /api/features` | None | `200 OK`: `{"features": list, "total": 20}` | `500` |
| `GET /api/meta` | None | `200 OK`: enums, labels, distinct milestones/assignees/reporters, workspace info | `500` |
| `POST /api/assets` | Multipart `file` (required), `alt: str = ""` | `201 Created`: `{"asset_id", "url", "original_filename", "mime_type", "size_bytes", "sha256", "alt"}` | `400` |
| `GET /api/assets/{asset_id}` | Path `asset_id` | `200 OK` `FileResponse` (`media_type=meta["mime_type"]`, `filename=meta["original_filename"]`) | `400`, `404` |
| `DELETE /api/assets/{asset_id}` | Path `asset_id` | `200 OK`: `{"deleted": true, "asset_id": str}` (orphan-only cleanup) | `400` |
| `GET /api/issues` | Query: `page=1`, `per_page=10`, `page_size`, `status`, `priority`, `issue_type`/`type`, `label`, `assignee`, `reporter`, `milestone`, `created_from`, `created_to`, `updated_from`, `updated_to`, `search`/`q`, `sort_by="number"`, `sort_order="asc"`, `include_archived=false`, `archived_only=false`, `ready_only=false`, `parent_number` | `200 OK`: `{"items", "issues", "total", "page", "per_page", "total_pages", "has_next", "has_prev", "first_page", "prev_page", "next_page", "last_page"}` | `400` |
| `GET /api/issues/ready` | Query: `page=1`, `per_page=10`, `page_size`, `limit`, `issue_type`/`type`, `priority`, `label`, `assignee`, `reporter`, `milestone`, `search`/`q` | `200 OK`: paginated ready unblocked `open` issues sorted by priority + downstream fan-out | `400` |
| `POST /api/issues/claim-next` | Optional JSON: `actor`, `issue_type`/`type`, `priority`, `labels`, `milestone` | `200 OK`: atomically claimed top ready issue detail (`status="in_progress"`, `claimed_by`, `claimed_at`) | `400`, `404` |
| `POST /api/issues` | JSON: `summary`, `description`, `status`, `priority`, `issue_type`/`type`, `labels`, `assignee`, `reporter`, `milestone`, `due_date`, `parent_number`, `checklist`, `relationships`, `actor` | `201 Created`: full issue detail object | `400`, `404`, `409` |
| `POST /api/issues/bulk` | JSON: `action` (`"update"` or `"delete"`), `issue_numbers`, `actor`, plus update modifiers (`status`, `priority`, `issue_type`/`type` rejecting explicit `null`, `assignee`, `unassign`, `add_labels`, `remove_labels`, `set_labels`) | `200 OK`: `{"action", "affected_count", "issue_numbers"}` | `400`, `404` |
| `GET /api/issues/{number}` | Path `number` (`N` or `#N`) | `200 OK`: full issue detail object (includes `parent_number`, `claimed_by`, `claimed_at`, `is_ready`, `checklist`, `checklist_progress`, `subissues`, `subissue_progress`, `commits`) | `400`, `404` |
| `GET /api/issues/{number}/context` | Path `number` | `200 OK`: `{"issue", "sync_points", "latest_sync_point", "latest_comment", "sync_point_count", "comment_count", "attachment_count", "relationship_count"}` | `400`, `404` |
| `PATCH /api/issues/{number}` | Path `number`. JSON: `summary`, `description`, `status`, `priority`, `issue_type`/`type`, `assignee`/`unassign`, `reporter`/`clear_reporter`, `milestone`/`clear_milestone`, `due_date`/`clear_due_date`, `parent_number`/`clear_parent`, `set_labels`, `add_labels`, `remove_labels`, `actor` | `200 OK`: full updated issue detail object | `400`, `404`, `409` |
| `POST /api/issues/{number}/claim` | Path `number`. Optional JSON: `actor`, `force=false` | `200 OK`: claimed issue detail object | `400`, `404`, `409` |
| `GET /api/issues/{number}/graph` | Path `number` | `200 OK`: dependency DAG (`issue_number`, `nodes`, `edges`, `upstream`, `downstream`) | `400`, `404` |
| `GET /api/issues/{number}/checklist` | Path `number` | `200 OK`: `{"issue_number", "checklist", "progress"}` | `400`, `404` |
| `POST /api/issues/{number}/checklist` | Path `number`. JSON: `title`, `completed=false`, `position`, `actor` | `201 Created`: created checklist item object | `400`, `404` |
| `PATCH /api/issues/{number}/checklist/{item_id}` | Path `number`, `item_id`. JSON: `title`, `completed`, `position`, `actor` | `200 OK`: updated checklist item object | `400`, `404` |
| `POST /api/issues/{number}/checklist/{item_id}/toggle` | Path `number`, `item_id`. Optional JSON: `actor` | `200 OK`: toggled checklist item object | `400`, `404` |
| `DELETE /api/issues/{number}/checklist/{item_id}` | Path `number`, `item_id`. Query/optional JSON: `actor` | `200 OK`: `{"deleted": true, "id", "issue_number"}` | `400`, `404` |
| `GET /api/issues/{number}/subissues` | Path `number` | `200 OK`: `{"parent_number", "subissues", "progress"}` | `400`, `404` |
| `POST /api/issues/{number}/subissues` | Path `number`. JSON: child issue payload (`summary`, `description`, `actor`, metadata) | `201 Created`: created sub-issue detail object | `400`, `404`, `409` |
| `GET /api/issues/{number}/commits` | Path `number` | `200 OK`: `{"issue_number", "commits"}` | `400`, `404` |
| `POST /api/issues/{number}/commits` | Path `number`. JSON: `sha`, optional `repo_path`, `subject`, `branch`, `author`, `committed_at`, `files`, `link_kind="refs"`, `actor` | `201 Created`: linked commit object | `400`, `404` |
| `DELETE /api/issues/{number}/commits/{commit_id}` | Path `number`, `commit_id` (`id` or `sha`). Query/optional JSON: `actor` | `200 OK`: `{"deleted": true, "id", "issue_number"}` | `400`, `404` |
| `POST /api/issues/{number}/close` | Path `number`. Optional JSON: `actor` | `200 OK`: updated issue detail (`status="closed"`) | `400`, `404` |
| `POST /api/issues/{number}/reopen` | Path `number`. Optional JSON: `actor` | `200 OK`: updated issue detail (`status="open"`, `closed_at=null`) | `400`, `404` |
| `POST /api/issues/{number}/clone` | Path `number`. Optional JSON: `summary`, `actor` | `201 Created`: cloned issue detail object | `400`, `404` |
| `POST /api/issues/{number}/archive` | Path `number`. Optional JSON: `actor` | `200 OK`: updated issue detail (`archived=true`) | `400`, `404` |
| `POST /api/issues/{number}/restore` | Path `number`. Optional JSON: `actor` | `200 OK`: updated issue detail (`archived=false`) | `400`, `404` |
| `DELETE /api/issues/{number}` | Path `number` | `200 OK`: `{"deleted": true, "number": int}` | `400`, `404` |
| `GET /api/issues/{number}/relationships` | Path `number` | `200 OK`: `{"issue_number": int, "relationships": list}` | `400`, `404` |
| `POST /api/issues/{number}/relationships` | Path `number`. JSON: `relation_type`, `target_number`, `actor` | `201 Created`: outbound relationship object | `400`, `404`, `409` |
| `DELETE /api/issues/{number}/relationships/{relationship_id}` | Path `number`, `relationship_id: int` | `200 OK`: `{"deleted": true, "id": int}` | `400`, `404` |
| `GET /api/issues/{number}/comments` | Path `number` | `200 OK`: `{"issue_number": int, "comments": list}` | `400`, `404` |
| `POST /api/issues/{number}/comments` | Path `number`. JSON: `body`, `author`, `status` (optional), `actor` | `201 Created`: created comment object | `400`, `404` |
| `POST /api/issues/{number}/comments/sync` | Path `number`. JSON: `body` (optional if `comment_id` set), `comment_id`, `replace_latest`, `author`, `actor`, `status` | `200 OK` (if edited) or `201 Created` (if inserted): `[SYNC-POINT]` comment object | `400`, `404` |
| `GET /api/issues/{number}/comments/{comment_id}` | Path `number`, `comment_id` | `200 OK`: comment object | `400`, `404` |
| `PATCH /api/issues/{number}/comments/{comment_id}` | Path `number`, `comment_id`. JSON: `body` (optional if `status` set; explicit `body: null` or `{}` rejected with `400`), `actor`, `author`, `status` | `200 OK`: updated comment object (`is_edited` preserved on status-only calls) | `400`, `404` |
| `POST /api/issues/{number}/comments/{comment_id}/append` | Path `number`, `comment_id`. JSON: `body`, `as_sync_point=false`, `actor`, `author`, `status` | `200 OK`: appended comment object | `400`, `404` |
| `DELETE /api/issues/{number}/comments/{comment_id}` | Path `number`, `comment_id` | `200 OK`: `{"deleted": true, "id": int, "issue_number": int}` | `400`, `404` |
| `GET /api/issues/{number}/attachments` | Path `number`. Query: `comment_id` | `200 OK`: `{"issue_number": int, "attachments": list}` | `400`, `404` |
| `POST /api/issues/{number}/attachments` | Path `number`. Multipart: `file`, `description=""`, `comment_id`, `actor` | `201 Created`: attachment metadata object | `400`, `404` |
| `GET /api/issues/{number}/attachments/{attachment_id}` | Path `number`, `attachment_id` | `200 OK`: attachment metadata object | `400`, `404` |
| `GET /api/issues/{number}/attachments/{attachment_id}/download` | Path `number`, `attachment_id` | `200 OK` `FileResponse` (`content_disposition_type="attachment"`, `filename=meta["filename"]`) | `400`, `404` |
| `DELETE /api/issues/{number}/attachments/{attachment_id}` | Path `number`, `attachment_id`. Query/JSON: `actor`, `comment_id` | `200 OK`: `{"deleted": true, "id": int, "issue_number": int, "asset_id": str, "filename": str}` | `400`, `404` |
| `GET /api/issues/{number}/history` | Path `number` | `200 OK`: `{"issue_number": int, "activity": list}` | `400`, `404` |
| `GET /api/labels` | None | `200 OK`: `{"labels": list}` | `500` |
| `POST /api/labels` | JSON: `name`, `color="#3b82f6"` | `201 Created`: label object | `400`, `409` |
| `PATCH /api/labels/{label_name:path}` | Path `label_name`. JSON: `new_name`, `color`, `actor` | `200 OK`: updated label object | `400`, `404`, `409` |
| `DELETE /api/labels/{label_name:path}` | Path `label_name` | `200 OK`: `{"deleted": true, "name": str}` | `400`, `404` |
| `GET /api/export` | Query: `format="json"`, `issue`, plus all `/api/issues` filters/sorts | `200 OK` `Response` (`Content-Disposition: attachment; filename="itrack-export.<ext>"`, where `<ext>` is `json`, `csv`, or `md`) | `400`, `404` |
| `POST /api/import` | Raw UTF-8 JSON object/list or `{"data": <payload>, "actor": <str>}` | `201 Created`: `{"imported": true, "imported_count": int, "imported_numbers": list, "number_map": dict}` | `400` |
| `GET /api/board` | Query: `group_by`, `ready_only`, `status`, `priority`, `issue_type`/`type`, `label`, `assignee`, `reporter`, `milestone`, `search`/`q`, `include_archived`, `archived_only` | `200 OK`: `{"statuses", "columns", "group_by", "swimlanes", "total"}` | `400` |
| `GET /api/milestones` | Query: `include_archived=false` | `200 OK`: `{"milestones": list}` | `400` |
| `GET /api/views` | None | `200 OK`: `{"views": list}` | `500` |
| `POST /api/views` | JSON: `name`, `description=""`, `filters={}`, `sort_by="number"`, `sort_order="asc"`, `view_mode="table"`, `group_by`, `actor` | `201 Created`: saved view object | `400`, `409` |
| `GET /api/views/{view_ref}` | Path `view_ref` (name or numeric id) | `200 OK`: saved view object | `400`, `404` |
| `PATCH /api/views/{view_ref}` | Path `view_ref`. JSON: `new_name`/`name`, `description`, `filters`, `sort_by`, `sort_order`, `view_mode`, `group_by`, `actor` | `200 OK`: updated saved view object | `400`, `404`, `409` |
| `GET`/`POST /api/views/{view_ref}/run` | Path `view_ref`. Query: `page=1`, `per_page=10` | `200 OK`: `{"view", "results"}` (table list or board projection) | `400`, `404` |
| `DELETE /api/views/{view_ref}` | Path `view_ref`. Query: `actor` | `200 OK`: `{"deleted": true, "id", "name"}` | `400`, `404` |
| `GET /api/stats` | Query: `milestone`, `include_archived=false` | `200 OK`: pulse counts, lead/cycle/blocked averages, checklist summary, milestones, and actor throughput | `400` |
| `POST /api/git-sync` | Optional JSON: `repo_path`, `since`, `limit=100`, `actor` | `200 OK`: synced/skipped commit summary and repo path | `400` |
| `GET /api/git-hook` | Query: `repo_path` | `200 OK`: `{"installed", "hook_path", "repo_root", "has_other_hooks"}` | `400` |
| `POST /api/git-hook` | JSON: `action` (`"install"` or `"remove"`), `repo_path` | `200 OK`: hook installation/removal status | `400` |
| `GET /api/mcp/tools` | None | `200 OK`: `{"protocol": "mcp-jsonrpc-2.0", "protocol_version": "2024-11-05", "command": "itrack.py mcp", "tools": list, "total": 20}` | `500` |
| `GET /api/events` | Query: `since_id`, `once=false`, `limit`; Header: `Last-Event-ID` | `200 OK` `text/event-stream`: immediate `event: connected`, followed by `workspace_events` frames until disconnect / `?once=true` / `?limit=N` / server signal shutdown | `400` |

### 6.2 CLI Entrypoints, Command Reference (`48` Top-Level Commands) & Stdio MCP Tools (`20`)
- **Position-Independent Global Flags on `itrack.py` (prior to `--`):** `--data-dir <PATH>`, `--json`, `--actor <NAME>`, `-h`/`--help`. Empty `--data-dir` raises `ValidationError`. All argparse usage errors raise `ValidationError(code="usage_error")` (exit `1`).
- **Actor Precedence (`cli.py:1423`):** `--actor <NAME>` -> `ITRACK_USER` -> `"anonymous"` (or `None` as `explicit_actor` on `create`, `todo add`, `clone`, `import`). On comments, `_resolve_comment_actor` strips whitespace from `--author` so blank values fall back to `actor`.
- **Exit Codes & Error Contract:** `0` = success; `1` = `ValidationError` / `ConflictError` / `ServerError`; `2` = `NotFoundError`. Errors write `Error: <message>` to `stderr`, and when `--json` is passed write `{"ok": false, "error": "<code>", "message": "<msg>", "exit_code": <1|2>}` to `stdout`.

| Command / Entrypoint | Arguments & Option Flags (with Defaults) | Behavior & Validation Rules |
|---|---|---|
| `itrack.py` (0 args) | None | Prints `Run:\n    itrack.py --help` and exits `0` without disk access. |
| `itrack.py --help` / `-h` | `[--json]` (global flags only; no subcommand) | Discovery router (`--options` for humans, `--self-learn` for agents); leading `-h`/`--help` before a subcommand rewrites to subcommand help. |
| `itrack.py --options` | `[--json]` (exclusive of discovery/init flags & subcommands) | Prints 8-section manual or structured schema from `discovery.py`. |
| `itrack.py --self-learn` | `[--json]` (exclusive of discovery/init flags & subcommands) | Prints 9-section autonomous AI agent prompt or JSON (`rules` with 16 keys including `ready_queue_and_atomic_claim`, `checklists_and_subissues`, `git_traceability_and_views`, `mcp_server_mode`, `status_lifecycle_first`, `never_modify_itrack_source`; `enums`, `command_groups`). |
| `itrack.py --init` | `[--data-dir <PATH>]`, `[--json]` (positional `init` is rejected) | Runs `init_workspace()`; creates/verifies `.itrack-marker.json` and SQLite `itrack_meta`. |
| `itrack.py -V` / `--version`, `features`, `help` | `[--json]` | Prints version (`1.1.5`), all 20 `FEATURES_CATALOG` items, or full parser overview. |
| `create` / `issue create` | `--summary <STR>` (req), `--description` or `--description-file` or `--description-stdin`, `--status` (`open`), `--priority` (`medium`), `--type` (`task`), `--parent <N>`, `--checklist <TITLE>` (rep), `--label` (rep), `--labels <CSV>`, `--assignee`, `--reporter`, `--milestone`, `--due-date`, `--link <TYPE:N>` (rep), `--image` (rep), `--image-alt` (rep), `--image-url` (rep), `--attach` (rep) | Mandatory single-line summary and non-empty rich text or image; validates parent chain; creates initial checklist items; pre-validates readable non-empty files; rolls back orphan assets on failure. |
| `todo add` / `todo list` | Same as `create` / `list` except `--type` is fixed to `todo`. | Convenience namespace for `'todo'` issue type. |
| `list` / `issue list`, `search <QUERY>`, `find [<QUERY>]` | `--page` (`1`), `--per-page`/`--page-size` (`10`), `--status`, `--priority`, `--type`, `--label`, `--assignee`, `--reporter`, `--milestone`, `--created-from`, `--created-to`, `--updated-from`, `--updated-to`, `--search`, `--sort-by` (`number`), `--sort-order` (`asc`), `--include-archived`, `--archived-only`, `--ready`, `--parent <N>` | Multi-value filtering, date bounds, hybrid FTS5/LIKE search, ready-queue filter, parent filter, sorting, and archive modes (`search` requires `<QUERY>`; `find` accepts optional `<QUERY>` or `--search`). |
| `show` / `view [<N>]`, `context` (+ `issue` aliases) | `<N>` (`N` or `#N`) | Displays full issue (`show` / numeric backward-compatible alias `view <N>`) or issue + `[SYNC-POINT]` context (`context`). |
| `next` | `[--limit N]`, `[--page 1]`, `[--per-page 10]`, `[--type]`, `[--priority]`, `[--label]`, `[--milestone]`, `[--assignee]`, `[--search]` | Lists dependency-unblocked `open` issues sorted by priority + downstream `blocks` fan-out. |
| `claim` | `[<N> or --next]`, `[--force]`, `[--type]`, `[--priority]`, `[--label]`, `[--milestone]` | Atomically sets `status="in_progress"`, `assignee=<actor>`, `claimed_by=<actor>`, `claimed_at` inside `BEGIN IMMEDIATE`. |
| `edit` / `issue edit <N>` | Field update flags plus `--parent <N>`, `--clear-parent`, `--unassign`, `--clear-reporter`, `--clear-milestone`, `--clear-due-date`, `--set-labels`, `--clear-labels`, `--add-label`, `--remove-label`, `--image`, `--image-alt`, `--image-url`, `--attach`, `--remove-attachment` | Rejects contradictory set+clear flag pairs and parent hierarchy cycles; deduplicates `--remove-attachment` IDs; orphan-asset rollback on error. |
| `status`, `type`, `close`, `reopen`, `clone`, `archive`, `restore`/`unarchive`, `delete <N> --yes` | Positionals `<N>` (and enum target); `delete` requires `--yes`/`-y`. | Workflow transitions, cloning, archiving/restoring, and permanent deletion clearing children's `parent_number` and cleaning orphan assets. |
| `checklist`, `check` | `checklist list <N>`; `checklist add <N> <TITLE> [--checked]`; `checklist check`/`uncheck`/`toggle <N> <ITEM_ID>`; `checklist edit <N> <ITEM_ID> [--title] [--checked/--unchecked] [--position N]`; `checklist remove <N> <ITEM_ID> [--yes]`; `check <N> <ITEM_ID> [--uncheck]` | Ordered acceptance checklist CRUD (`checklist remove` accepts optional `--yes`). |
| `subissue`, `milestone` | `subissue list <N>`; `subissue add <PARENT_N> --summary <TEXT> [create flags]`; `milestone list [--include-archived]` | Parent/sub-issue hierarchy management and milestone progress rollups. |
| `board`, `graph`, `stats` | `board [--group-by priority/milestone/assignee] [--ready] [list filters]`; `graph <N>`; `stats [--milestone M] [--include-archived]` | Kanban board projection, upstream/downstream dependency DAG, and workspace pulse/cycle-time analytics. |
| `view` (Saved Views) | `view list`; `view create <NAME> [--description] [--view-mode table/board] [--group-by] [--ready] [filters]`; `view show <NAME_OR_ID>`; `view run <NAME_OR_ID> [--page N] [--per-page N]`; `view delete <NAME_OR_ID> --yes`; legacy positional `view <N>` alias | Saved View CRUD & execution (`view delete` requires `--yes`/`-y`; bare numeric/hash `view <N>` preserves `show <N>` compatibility). |
| `git-sync`, `git-hook`, `commit` | `git-sync [--repo PATH] [--since REF_OR_DATE] [--limit 100]`; `git-hook install`/`status`/`remove [--repo PATH]`; `commit list <N>`; `commit link <N> <SHA> [--repo] [--subject] [--branch] [--author] [--kind refs/fixes/closes]`; `commit unlink <N> <ID_OR_SHA>` | Scans local Git commits (`Refs #N`/`Fixes #N`/`Closes #N`), manages non-destructive fenced `.git/hooks/post-commit`, and links/unlinks commits. |
| `events`, `mcp` | `events [--since-id N] [--limit 50] [--follow] [--poll-interval 0.5] [--timeout SEC]`; `mcp [--manifest]` | Polls or follows `workspace_events` (`--follow` streams NDJSON frames or human lines); `mcp` serves JSON-RPC 2.0 on stdin/stdout or outputs the 20-tool manifest. |
| `comment`, `attachment`, `link`, `label`, `bulk`, `history`, `export`, `import` | Same core subcommands & flags; `export` includes archived by default + `saved_views`/checklists/commits/claims/`parent_number` in JSON; `delete`/`comment delete`/`label delete`/`bulk delete` require `--yes`/`-y`. | Full comment/[SYNC-POINT], attachment, relationship cycle detection, label, bulk update/delete, audit history, and portable bundle round-trip. |
| `server` (`start`, `stop`, `status`, `restart`), `start`, `stop`, `ui`, `serve` | `server start`/`start`: `--host 127.0.0.1`, `--port 8000`, `--timeout 15.0`, `--open-browser`, `--foreground`; `stop`: `--timeout 5.0`, `--force`; `restart`; `ui`/`serve`: `-d`/`--detach`/`--background`. | Foreground Uvicorn execution or detached daemon control via `itrack_core/server_ctl.py`. |

**Stdio MCP Tool Catalog (`itrack_core/mcp_server.py`, protocol `"mcp-jsonrpc-2.0"`, `"2024-11-05"`, 20 Tools):**
`itrack_list_issues`, `itrack_ready_issues`, `itrack_get_issue`, `itrack_get_context`, `itrack_create_issue`, `itrack_update_issue`, `itrack_claim_issue`, `itrack_claim_next`, `itrack_add_comment`, `itrack_sync_comment`, `itrack_checklist_add`, `itrack_checklist_toggle`, `itrack_link_issues`, `itrack_get_graph`, `itrack_board`, `itrack_list_views`, `itrack_run_view`, `itrack_list_milestones`, `itrack_git_sync`, `itrack_stats` (dispatched over JSON-RPC methods `initialize`, `notifications/initialized`, `ping`, `tools/list`, and `tools/call`).

### 6.3 Embedded Zero-CDN Web UI SPA (`itrack_core/ui.py`, `4,770` lines, `319` `data-testid` hooks/templates)
`render_spa_html()` returns a self-contained HTML5/CSS3/ES2020 single-page document with zero external network assets:
- **Sticky Header (`app-header`):** Navigation (`nav-issues`, `nav-board`, `nav-stats`, `nav-labels`, `nav-export-import`, `nav-features`), SSE connection badge (`live-sync-status`), Command Palette (`btn-open-command-palette`, `Cmd/Ctrl+K`), Dark/Light theme toggle (`btn-theme-toggle`), quick actions (`btn-git-sync-header`, `btn-claim-next`), issue jump (`issue-jump-input`, `btn-issue-jump`), and creators (`btn-new-todo`, `btn-new-issue`).
- **List View (`#list-view`, default `/` view):** Saved Views bar (`saved-views-bar`, `saved-view-select`, `btn-save-current-view`, `saved-view-chips`, `saved-view-chip-<name>`, `btn-delete-saved-view-<name>`), search (`search-input`, `btn-search-submit`, `btn-search-clear`), filter controls (including `filter-ready-only`, `filter-parent`, `filter-status`, `filter-priority`, `filter-type`, `filter-label`, `filter-assignee`, `filter-reporter`, `filter-milestone`, date bounds, and `filter-archived`), sort controls, `bulk-actions-bar`, table (`issue-row-<N>`, ready/checklist/parent badges, inline `btn-claim-issue-<N>`), and pagination bar (`5/10/20/50/100`).
- **Kanban Board View (`#board-view`, `kanban-board-view`):** Toggleable via `nav-board` or `#/board`; renders `open`, `in_progress`, `blocked`, `resolved`, `closed` columns (`board-column-<status>`), optional swimlanes (`board-group-by-select`: `none`, `priority`, `milestone`, `assignee`), HTML5 drag-and-drop card status updates, per-card Claim buttons (`board-card-claim-<N>`), checklist badges, and quick status dropdowns.
- **Workspace Pulse Dashboard (`#stats-view`, `stats-view`):** Toggleable via `nav-stats` or `#/stats`; displays `stats-total-issues`, `stats-ready-count`, `stats-blocked-count`, `stats-avg-lead-time`, `stats-avg-cycle-time`, `stats-checklist-progress`, status/priority/type bars, milestone rollups (`stats-milestone-row-<name>`), human-vs-agent throughput (`stats-actor-row-<actor>`), and milestone filtering (`stats-milestone-filter`, `btn-refresh-stats`).
- **Detail View (`#detail-view` / `issue-detail-view`):** Ready badge (`detail-ready-badge`), Claim button (`btn-claim-issue`), `detail-claimed-by`/`detail-claimed-at`, parent link (`detail-parent-link`), `edit-parent-input`, `issue-checklist-section` (progress bar, checkboxes, inline add/edit/save/delete), `issue-subissues-section` (progress count, clickable sub-issue links, quick add form), `dependency-graph-section` (inline SVG DAG with clickable `graph-node-<N>` and `graph-edge-<from>-<to>` lines), `issue-commits-section` (`btn-git-sync`, manual commit link/unlink), `[SYNC-POINT]` banner, WYSIWYG rich-text editor, attachments, relationships, comments (preserving `edit-comment-error-<id>`, drafts, and sync checkbox across refreshes), and activity log.
- **Modals, Palette, Shortcuts & Permalinks:** `create-issue-modal` (includes `create-parent-input`), `save-view-modal`, `command-palette-modal` (`Cmd/Ctrl+K`, searches actions, Saved Views, `#N` jumps, loaded issues), `labels-manager`, `export-import-panel`, `features-view` (20 cards + `features-mcp-panel` listing all 20 MCP tools from `/api/mcp/tools`), and `confirm-delete-modal`. Input-guarded global shortcuts (`j`/`k`/`Enter` row navigation, `/` search focus, `c` create modal) ignore `<input>`, `<textarea>`, `<select>`, and `[contenteditable]`; browser reloads (`navigation` type `"reload"`) reset to `#/` list view cleanly while direct hash navigation opens `#/issues/<N>`, `#/board`, and `#/stats`.

### 6.4 Public Python Package Surface (`itrack_core/__init__.py`)
`itrack_core.__all__` exports **78 symbols**:
- **`models` (34):** `VERSION`, `ITrackError`, `ValidationError`, `ConflictError`, `NotFoundError`, `ServerError`, `VALID_STATUSES`, `DEFAULT_STATUS`, `STATUS_SORT_RANK`, `VALID_PRIORITIES`, `DEFAULT_PRIORITY`, `PRIORITY_SORT_RANK`, `VALID_ISSUE_TYPES`, `DEFAULT_ISSUE_TYPE`, `SYNC_POINT_MARKER`, `VALID_RELATIONSHIP_TYPES`, `INVERSE_RELATIONSHIP_MAP`, `VALID_SORT_FIELDS`, `SORT_FIELD_ALIASES`, `VALID_SORT_ORDERS`, `VALID_EXPORT_FORMATS`, `VALID_ATTACHMENT_SCOPES`, `VALID_VIEW_MODES`, `VALID_BOARD_GROUP_BY`, `VALID_COMMIT_LINK_KINDS`, `VALID_EVENT_TYPES`, `FEATURES_CATALOG`, `parse_issue_number`, `validate_summary`, `validate_iso_date`, `sanitize_attachment_filename`, `validate_view_name`, `validate_checklist_text`, `validate_git_sha`.
- **`analytics` (2):** `compute_milestone_rollups`, `compute_workspace_stats`.
- **`git_tracker` (7):** `parse_issue_refs`, `scan_git_commits`, `inspect_git_commit`, `install_git_hook`, `get_git_hook_status`, `remove_git_hook`, `sync_repo_commits`.
- **`mcp_server` (3):** `MCP_TOOLS_CATALOG`, `get_mcp_tools_manifest`, `run_mcp_stdio_server`.
- **`richtext` (7):** `ALLOWED_TAGS`, `sanitize_rich_html`, `markdown_or_html_to_safe_html`, `extract_visible_text_and_images`, `has_meaningful_rich_content`, `validate_mandatory_rich_text`, `render_rich_html_for_cli`.
- **`storage` (8):** `DEFAULT_REPO_ROOT`, `DEFAULT_DATA_DIR_NAME`, `PROVENANCE_MARKER_FILENAME`, `resolve_data_dir`, `verify_itrack_directory`, `ensure_itrack_directory`, `init_workspace`, `IssueStore`.
- **`discovery` (6):** `ZERO_ARG_TEXT`, `TOP_LEVEL_HELP_TEXT`, `build_options_payload`, `render_options_manual`, `build_self_learn_payload`, `render_self_learn_prompt`.
- **`exporter` (2):** `export_issues`, `import_issues_json`.
- **`api` (1):** `create_app`.
- **`cli` (2):** `build_parser`, `run_cli`.
- **`server_ctl` (6):** `ServerPaths`, `get_server_paths`, `start_server`, `stop_server`, `get_server_status`, `restart_server`.

---

## 7. Core Domain Logic, Algorithms & Workflows

### 7.1 Issue Workflow State Machine & Lifecycle Invariants (`itrack_core/storage.py`)
- Issues transition freely across `open`, `in_progress`, `blocked`, `resolved`, `closed` via `update_issue()`, `close_issue()`, `reopen_issue()`, `claim_issue()`, `claim_next_issue()`, `bulk_update()`, or comment `--status` transitions.
- **`closed_at` Invariant:** Transitioning into `"closed"` from any non-closed state sets `closed_at = utc_now_iso()` (preserving non-null `closed_at` when already closed); transitioning out of `"closed"` clears `closed_at = NULL`.
- **Orthogonal `archived` State:** `archive_issue()` (`archived = 1`) and `restore_issue()` (`archived = 0`) leave `status` and `closed_at` unchanged.

```mermaid
stateDiagram-v2
    [*] --> open : "create_issue / todo add / clone_issue / subissue"
    open --> in_progress : "Agent starts or runs claim / claim --next"
    in_progress --> blocked : "External blocker encountered"
    blocked --> in_progress : "Blocker cleared"
    in_progress --> resolved : "Work implemented and verified"
    open --> closed : "close_issue / status closed (sets closed_at)"
    in_progress --> closed : "close_issue / status closed (sets closed_at)"
    blocked --> closed : "close_issue / status closed (sets closed_at)"
    resolved --> closed : "close_issue / status closed (sets closed_at)"
    closed --> open : "reopen_issue / status open (clears closed_at)"
    closed --> in_progress : "Resume closed issue (clears closed_at)"
```

### 7.2 Rich-Text & CommonMark Sanitization Pipeline (`itrack_core/richtext.py`)
1. **Input Detection:** Inputs starting with block/media HTML tags bypass Markdown conversion into `sanitize_rich_html()`; all other text converts through `_MD_ENGINE` (`MarkdownIt("commonmark", {"html": True, "breaks": True}).enable("strikethrough").disable(["code", "reference"])`) or pure-stdlib `_fallback_markdown_to_html()` (checking `^#{1,6}\s+.+$` so `#1`/`#tag`/`##` parse as paragraphs without hanging).
2. **Allowlist Sanitization (`_SanitizingHTMLParser`):** 27 `ALLOWED_TAGS`, `_CANONICAL_TAG_MAP` (`b->strong`, `i->em`, `strike->s`, `del->s`), `_DROP_CONTENT_TAGS` (`script`, `style`, `iframe`, `object`, `svg`, `math`, `noscript`, `template`), and `_HTML_VOID_TAGS` tracking so void children do not truncate subsequent content.
3. **Mandatory Rich-Text & Image Extraction:** Strips `\u200b` / normalizes `\xa0`, classifies `/api/assets/<id>` (`_ASSET_PATH_RE`), `data:image/*`, and external URLs separately so untrusted URLs never attribute `asset_id`, and indexes both visible text and non-empty `img[alt]`.
4. **CLI Rendering (`render_rich_html_for_cli`):** Emits ANSI-free Markdown-like text without spurious blank `>` prefix lines on CommonMark blockquotes.

### 7.3 Hybrid FTS5 Search, Ready Queue, Dependency Cycles & Claiming (`itrack_core/storage.py`)
- **Hybrid Search & Pagination (`list_issues`):** Enforces `page >= 1`, `1 <= per_page <= 500`, clamps stale pages to `total_pages`, supports multi-value `IN` filters, universal-AND labels, `ready_only`, `parent_number`, FTS5 prefix + `LIKE` + non-pure-word accuracy guard (for `#1`, `alpha_beta`), and deterministic `i.number ASC` tie-breaking.
- **Blocking Cycle Detection & DAG (`_check_blocking_cycle_cur`, `get_dependency_graph`):** `blocks`/`blocked_by` relationships normalize as directed `blocker -> blocked` edges and run BFS reachability before insert, raising `ConflictError(message, code="dependency_cycle")` on circular dependencies. `get_dependency_graph` traverses upstream blockers and downstream blocked tickets into layered DAG `nodes` and `edges`.
- **Dependency-Aware Ready Queue & Atomic Claiming (`list_ready_issues`, `claim_issue`, `claim_next_issue`):** Ready issues must have `archived = 0`, `status = 'open'`, and zero blockers outside `('resolved', 'closed')`, ordered by `PRIORITY_SORT_RANK DESC`, downstream `blocks` fan-out `DESC`, and `number ASC`. `claim_issue` and `claim_next_issue` execute inside `BEGIN IMMEDIATE`, rejecting non-open (`already_claimed`), archived, or blocked issues (`issue_blocked` unless `force=True`) with `ConflictError` (or `NotFoundError(code="no_ready_issues")` when the ready queue is empty), setting `status='in_progress'`, `assignee`, `claimed_by`, `claimed_at`, `closed_at=NULL`, activity log, and `workspace_events`.

### 7.4 Checklists, Sub-Issue Hierarchy, Saved Views & Analytics (`storage.py`, `analytics.py`)
- **Checklists (`issue_checklists`):** `add_checklist_item`, `update_checklist_item`, `toggle_checklist_item`, and `delete_checklist_item` manage sequential `position` items, record `completed_by`/`completed_at`, log activity, and emit `workspace_events`.
- **Parent Hierarchy (`_validate_parent_assignment_cur`) & Milestones:** Enforces parent existence (`NotFoundError`), rejects self-parenting and ancestor cycles (`ConflictError(message, code="hierarchy_cycle")`), computes recursive rollup progress, and aggregates per-milestone readiness and checklist completion via `compute_milestone_rollups`.
- **Analytics (`compute_workspace_stats`):** Computes breakdowns by status/priority/type/label, average lead time (`created_at -> closed_at`), cycle time (`first in_progress or claimed_at or created_at -> closed_at`), blocked transitions/hours (including currently active blocks), checklist completion percentages, and actor throughput classified as `"agent"` (`_AGENT_HINTS`: `agent`, `bot`, `claude`, `gpt`, `gemini`, `codex`, `copilot`, `cursor`, `llm`, `ai-`, `-ai`, `mcp`, `autogpt`, `devin`) vs `"human"`.

### 7.5 Git Traceability, Comments & Stdio MCP Server (`git_tracker.py`, `storage.py`, `mcp_server.py`)
- **Git Traceability (`git_tracker.py`):** `parse_issue_refs` extracts case-insensitive `Refs #N`, `Fixes #N`, and `Closes #N` references with precedence `closes > fixes > refs`. `scan_git_commits` and `inspect_git_commit` invoke local `git` (`show`, `diff-tree`, `log`, `branch --contains`) and persist unique `(issue_number, sha)` records plus touched `files_json`. `install_git_hook` / `remove_git_hook` manage only text between `# >>> ITRACK GIT-SYNC HOOK START >>>` and `# <<< ITRACK GIT-SYNC HOOK END <<<` inside `.git/hooks/post-commit`, preserving existing hooks.
- **Comments & `[SYNC-POINT]` Handoffs (`storage.py`):** Preserves `append_comment`, `sync_comment` (`comment_id` or `replace_latest`), and `get_issue_context`.
- **Stdio MCP Server (`mcp_server.py`):** Reads binary/text streams via `_read_next_message` supporting both `Content-Length: <N>` LSP-style framing and newline-delimited JSON, replies using matching framing via `_write_message`, handles `initialize`, `notifications/initialized`, `ping`, `tools/list`, and `tools/call` across all 20 tools, and returns `isError: true` structured JSON payloads on `ITrackError`.

### 7.6 Workspace Provenance Verification & Atomic Export/Import
- **Provenance Verification (`verify_itrack_directory`, `ensure_itrack_directory`, `init_workspace`):** Verifies `.itrack-marker.json` schema and read-only SQLite ownership, rejecting foreign non-empty directories (`ConflictError(code="foreign_directory")`) before writing locks or files.
- **Export & Atomic Import (`exporter.py` + `IssueStore.import_issues_bundle`):** Exports JSON bundles (`issues`, `assets`, `labels`, `saved_views`), 23-column CSV, and Markdown (rendering checklists, parent links, and commit references when present). `import_issues_json` pre-validates base64 assets and schemas, rewrites local asset URLs (`_ASSET_URL_RE`), restores normalized timestamps, runs two-pass `cloned_from` and `parent_number` remapping (`pending_cloned_from`, `pending_parent`), restores checklists/commits/saved views safely, and rolls back created DB rows and asset files on any failure.

### 7.7 Cross-Platform Background Server Control (`itrack_core/server_ctl.py`)
- Uses `fcntl.flock` when available (`POSIX`) or `msvcrt.locking(fd, msvcrt.LK_LOCK, 1)` on Windows; uses `/proc/<pid>/stat` on Linux, `ps -p <pid> -o stat=` on macOS/BSD, and Windows handle fallback when checking `_is_pid_alive()`; uses `start_new_session=True` on POSIX and `CREATE_NEW_PROCESS_GROUP | DETACHED_PROCESS` on Windows; validates IPv4/IPv6 hosts (`_validate_host`, `_format_url`) and probes `/api/health` bypassing proxies.

---

## 8. Authentication, Authorization & Security Controls

### 8.1 Local Loopback Trust Model (No HTTP Auth or Multi-Tenant RBAC)
- **Authentication / Authorization / TLS:** Not implemented (`itrack_core/api.py` and `itrack-server.py` have no login flows, JWT/OAuth/session cookies, API keys, RBAC checks, CSRF tokens, CORS middleware, CSP headers, rate limiters, or TLS termination). Default binding is local loopback (`127.0.0.1`).
- **Actor Attribution:** `--actor`, `ITRACK_USER`, or JSON/form/query `actor` / `author` fields are trust-based audit identities (`"anonymous"` default).

### 8.2 XSS, HTML, URL & MIME Sanitization
- **Server (`richtext.py`):** Dual CommonMark `validateLink` + HTML allowlist sanitization blocks `on*`, `style`, `srcdoc`, `formaction`, `_DROP_CONTENT_TAGS`, unsafe href/img schemes (after control-char stripping), and adds `rel="noopener noreferrer"` on `target="_blank"`.
- **Client (`ui.py`):** Mirrors server allowlists via `sanitizeClientNode()`, `isSafeClientHref()`, `isSafeClientImgSrc()`, `escapeHtml()`, and clipboard paste sanitization.

### 8.3 Attachment, Path-Traversal, Git, Database & Directory Controls
- **Path & Git Flag Injection Prevention:** `sanitize_attachment_filename()` rejects empty / `.` / `..` names; `_ASSET_ID_SAFE_RE` validates `^[A-Za-z0-9._-]+$`; attachment downloads force `content_disposition_type="attachment"`; `git_tracker.py` rejects `--since` and SHA refs starting with `'-'`.
- **SQL Injection & Encoding Guards:** All dynamic SQL binds `?` parameters (`LIKE` escapes `\`, `%`, `_`); `api.py:_decode_json_bytes` rejects invalid UTF-8 bytes and lone UTF-16 surrogates with HTTP `400`.
- **Foreign Directory Protection:** `verify_itrack_directory()` rejects non-empty foreign directories before writing any metadata, SQLite database, asset blob, or lock file.

---

## 9. External Integrations & Third-Party Services

**Not Applicable — Strict Air-Gapped / Zero-Cloud Runtime:** iTrack makes zero outbound network calls to SaaS APIs, remote databases, cloud storage buckets, email/SMS gateways, LLM APIs, or public CDNs (`ui.py` embeds all CSS and JavaScript inline).
- **Proxy Isolation:** `itrack_core/server_ctl.py` and `scripts/build_release.py` bypass proxy environment variables (`httpx.Client(trust_env=False)`, `urllib.request.ProxyHandler({})`) on local `/api/health` and `/api/issues` checks.
- **Local Tool Invocations:** `git_tracker.py` executes local `git` CLI subprocesses against local repositories only; `--open-browser` invokes `webbrowser.open(url)` locally; maintainer script `scripts/build_release.py --publish --repo ddastoor/itrack` invokes `gh` CLI only when manually triggered to publish releases.

---

## 10. Configuration, Environment Variables & Feature Flags

**Feature Flags:** None exist in the codebase (`FEATURES_CATALOG` and `MCP_TOOLS_CATALOG` are static capability catalogs, not toggle flags).

### 10.1 Active Runtime Environment Variables & `.env.example` Drift Reconciliation
*(iTrack reads process environment variables directly via `os.environ`; `python-dotenv` is not used, and no `.env` file loader exists.)*

| Name | Source / Locations Read (`path:line`) | Type | Required | Default Value | Exact Runtime Effect |
|---|---|---|---|---|---|
| `ITRACK_DATA_DIR` | Read: `itrack_core/storage.py:164` (`resolve_data_dir`); Set on daemon child: `itrack_core/server_ctl.py:537` | Path string | No | `./itrack-issues` (in CWD) | Overrides backing workspace directory when CLI `--data-dir` is omitted. |
| `ITRACK_USER` | Read: `itrack_core/cli.py:1423` (`run_cli`) | String | No | `"anonymous"` | Fallback actor/reporter/author identity on CLI mutations when `--actor` is omitted or blank. Not read by `itrack-server.py` or `api.py`. |
| `ITRACK_SERVER_SCRIPT` | Read: `itrack_core/server_ctl.py:375` (`_resolve_server_script`) | File path | No | `<DEFAULT_REPO_ROOT>/itrack-server.py` | Overrides server script launched by `start_server()` / `restart_server()`; raises `ServerError(code="server_script_missing")` if missing. |
| `PYTHONDONTWRITEBYTECODE` | Set on daemon child: `itrack_core/server_ctl.py:535`; Active test harnesses | Flag string (`"1"`) | No | `"1"` on daemon child | Prevents CPython from writing `__pycache__/` or `.pyc` files on disk. |
| `PYTHONUNBUFFERED` | Set on daemon child: `itrack_core/server_ctl.py:536` | Flag string (`"1"`) | No | `"1"` on daemon child | Forces unbuffered `stdout`/`stderr` streaming from detached `itrack-server.py` into `server.log`. |
| `BROWSER` | CPython `webbrowser.open()` called by `itrack_core/cli.py:1199, 1506, 1525, 1561` | Executable | No | OS default browser | Selects browser when `--open-browser` is passed to `ui`, `server start`, or `server restart`. |
| `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY` | Bypassed at `itrack_core/server_ctl.py:331, 337` and `scripts/build_release.py:369` | URL string | No | Ignored | Bypassed via `trust_env=False` / `ProxyHandler({})` on all local HTTP checks. |

**Retained Legacy Variables in `.env.example` (Unused in `v1.1.5` Runtime):** `.env.example` (from `v2.0.0`) documents `ITRACK_ROOT`, `ITRACK_AGENT`, `ITRACK_SURFACE_LOG`, `NO_COLOR`, `COLUMNS`, and `TERM`, none of which are read by active runtime modules, and omits `ITRACK_DATA_DIR`.

### 10.2 Runtime CLI & Server Config Options (`itrack_core/models.py`, `itrack_core/server_ctl.py`)
- Server defaults: `DEFAULT_SERVER_HOST = "127.0.0.1"`, `DEFAULT_SERVER_PORT = 8000`, `DEFAULT_START_TIMEOUT = 15.0`s, `DEFAULT_STOP_TIMEOUT = 5.0`s.
- Storage/UI defaults: `DEFAULT_DATA_DIR_NAME = "itrack-issues"`, `DEFAULT_STATUS = "open"`, `DEFAULT_PRIORITY = "medium"`, `DEFAULT_ISSUE_TYPE = "task"`, `per_page = 10` (bounds `1..500`), `sort_by = "number"`, `sort_order = "asc"`, default label color `#3b82f6`, `events` CLI default `--limit 50` and `--poll-interval 0.5`s, `git-sync` default `--limit 100`.

---

## 11. Error Handling, Resilience & Observability

### 11.1 Domain Error Hierarchy & Protocol Mapping (`itrack_core/models.py`, `cli.py`, `api.py`)
| Exception Class | Default `code` & Alternate Error Codes | CLI `exit_code` | HTTP Status |
|---|---|---|---|
| `ITrackError` (base) | `"itrack_error"` | `1` (configurable) | `400` (configurable) |
| `ValidationError` | `"validation_error"`, `"usage_error"` (argparse errors), `"invalid_data_dir"`, `"invalid_repo_path"`, `"git_error"`, `"git_not_available"`, `"unknown_tool"` | `1` | `400` (includes `RequestValidationError` override) |
| `ConflictError` | `"conflict_error"`, `"foreign_directory"`, `"invalid_provenance"`, `"server_already_running"`, `"dependency_cycle"`, `"hierarchy_cycle"`, `"already_claimed"`, `"issue_blocked"` | `1` | `409` |
| `NotFoundError` | `"not_found"`, `"no_ready_issues"` | `2` | `404` |
| `ServerError` | `"server_error"`, `"missing_server_dependencies"`, `"server_script_missing"`, `"server_start_failed"`, `"server_start_timeout"`, `"server_stop_failed"`, `"permission_denied"` | `1` | `500` |

- **CLI Error Envelope (`--json`):** Always prints `Error: <message>` to `stderr` and `{"ok": false, "error": "<code>", "message": "<msg>", "exit_code": <1|2>}` to `stdout`.
- **REST API Error Envelope (`api.py`):** Returns `{"error": "<code>", "message": "<msg>", "detail": "<msg>"}`.
- **MCP Error Envelope (`mcp_server.py`):** `tools/call` catches `ITrackError` / `KeyError` / `TypeError` / `ValueError` and returns `isError: true` with `{"ok": false, "error": code, "message": msg}`; malformed JSON-RPC requests return standard `-32700` / `-32600` / `-32601` / `-32602` error objects.

### 11.2 Transaction Resilience & Orphan Asset Cleanup
- Every mutating `IssueStore` operation runs inside explicit `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK` blocks under `threading.RLock`, writing asset bytes strictly inside the lock and transaction `try` block and unlinking newly written files immediately on failure (`save_asset`, `add_attachment`, `import_issues_bundle`).
- Both `cli.py` and `ui.py` (`uploadedAssetIds` -> `commitUploads`/`discardUploads`) clean up orphaned pre-uploaded assets if mutations fail or are canceled.

### 11.3 Observability, Events Stream & Health Readiness
- **Per-Issue Audit Trail (`activity_log`) & Workspace Events (`workspace_events`):** Mutations write both per-issue `activity_log` diffs and sequential `workspace_events` rows (`31` canonical types in `VALID_EVENT_TYPES`) consumed by `GET /api/events` SSE and `itrack.py events`.
- **Health Readiness Probe (`GET /api/health`):** Calls `store.provenance_info()` on every request and returns `{"status": "ok", "data_dir": str, "pid": os.getpid(), "version": VERSION, "workspace_id": str, "provenance_verified": true}` (`409` if tampered).
- **Daemon Logs (`<data_dir>/server.log`):** Captures unbuffered child server logs; `start_server` includes the trailing `2000` characters (`_read_log_tail`) in timeout/failure diagnostics.

---

## 12. Build, Tooling, Testing & CI/CD Pipeline

### 12.1 Release Build & Bundle Verification (`scripts/build_release.py`)
Running `/home/dastoor/.venvs/itrack/bin/python scripts/build_release.py` executes:
1. Reads `VERSION` from `itrack_core/models.py` (`"1.1.5"`).
2. Compiles all `13` `itrack_core/*.py` files into sourceless `.pyc` bytecode with fixed header timestamp `FIXED_PYC_MTIME = 1732838400` and fixed ZIP timestamp `FIXED_ZIP_DATE_TIME = (2026, 11, 29, 0, 0, 0)` inside `itrack_core-1.1.5-py3.12.egg`, embeds `EGG-INFO/universal_core.zlib` (zlib-compressed UTF-8 module map for `_UniversalEggFinder`), writes `EGG-INFO/PKG-INFO` with `Requires-Python: >=3.10,<3.14`, and compiles extra host `python3.10`–`python3.13` eggs when present on `PATH`.
3. Packages `dist/itrack-v1.1.5.zip` containing `itrack/INSTALLATION-INSTRUCTIONS.md`, `itrack/itrack.py`, `itrack/itrack-server.py`, `itrack/itrack-requirements.txt`, and `itrack/itrack_core-1.1.5-py3.12.egg` (plus any extra host Python minor eggs).
4. Runs `verify_release_bundle()`: confirms zero `.py` files under `itrack_core/` inside both outer zip and inner `.egg`, verifies `EGG-INFO/universal_core.zlib` fallback under a simulated non-matching `itrack_core-1.1.5-py3.11.egg` (`-B -S` mode), checks `zipimport`, runs CLI discovery/CRUD on both venv and `/usr/bin/python3 -s -B`, boots `server start --port 0`, verifies `GET /api/issues`, and stops cleanly.
5. Passing `--publish --repo ddastoor/itrack` creates or updates the GitHub Release via `gh release`.

### 12.2 CI/CD Pipelines & Project-Local Agent Automation
- **Cloud CI/CD & Containers:** **Not Applicable** — zero `.github/workflows/`, `.gitlab-ci.yml`, `Makefile`, `pyproject.toml`, `setup.py`, `Dockerfile`, or `.gitignore` files exist in the repository. Verification and release publishing run locally.
- **Repository-Scoped Agent Rules (`AGENTS.md`, `.agents/rules/auto-commit-push-release.md`):** Instruct Antigravity sessions in `/home/dastoor/Projects/itrack` to run `tests/unit_and_cli` (and `tests/ui_e2e` on behavior changes), bump `VERSION`, update `INSTALLATION-INSTRUCTIONS.md` and `scripts/build_release.py`, build/verify the zip, commit explicit paths, tag `v<VERSION>`, push `main` + tag, and publish via `scripts/build_release.py --publish --repo ddastoor/itrack` (overridden strictly on `/update-spec` and `/make-syncpoint` runs).

### 12.3 Test Suite Architecture (187 Active Tests + 88 Retained Legacy Tests)
- **Active Suites Must Be Invoked Explicitly by Directory** (running bare `pytest` picks up incompatible pre-`adc7222` legacy tests):
  - **Unit, Storage, REST API, MCP, Git & CLI Suite (`156` collected tests across 13 files):**
    `/home/dastoor/.venvs/itrack/bin/python -B -m pytest -p no:cacheprovider tests/unit_and_cli -v`
    - `test_attachments_and_bugfixes.py` (7), `test_bug_hunt_regressions.py` (14), `test_bug_hunt_round2_regressions.py` (16), `test_checklists_views_git_stats_mcp_events.py` (9: checklists, board swimlanes, dependency graph, saved views, real git repo commit scanning & fenced `post-commit` hooks, analytics, stdio MCP server & manifest, SSE `/api/events` & `<100ms` Uvicorn SIGTERM teardown, Windows `msvcrt` / macOS `ps` fallbacks, `_UniversalEggFinder`), `test_cli_and_parity.py` (7), `test_discovery_complete_onboarding.py` (3: zero-arg -> `--help` -> `--options` -> `--self-learn` & `INSTALLATION-INSTRUCTIONS.md` completeness + `build_parser()` coverage parity), `test_domain_richtext_and_storage.py` (51), `test_ready_claim_cycles_and_hierarchy.py` (8: blocking cycles, fan-out ready queue ordering, concurrent atomic claiming, parent/sub-issue cycles, milestone rollups, JSON export/import portability), `test_self_discovery_and_init.py` (9), `test_server_lifecycle.py` (11), `test_spec_matrix_lifecycle_and_parity.py` (9), `test_todo_cli_context_and_handoff.py` (4), `test_twin_store_parity_unit.py` (8), backed by `tests/unit_and_cli/conftest.py` and `tests/parity_helpers.py`.
  - **Playwright Chromium Web UI E2E Suite (`31` collected tests across 10 files):**
    `/home/dastoor/.venvs/itrack/bin/python -B -m pytest -p no:cacheprovider tests/ui_e2e -v`
    - `test_attachments_and_regressions_e2e.py` (2), `test_background_server_ui_e2e.py` (2), `test_bug_hunt_round2_ui_e2e.py` (2), `test_bug_hunt_ui_regressions_e2e.py` (1), `test_new_features_and_parity_e2e.py` (4: Ready Queue, Claim/Claim Next, checklists, sub-issues, SVG DAG node clicks, Kanban drag-and-drop & swimlanes, Saved Views bar/modal, `#stats-view`, `Cmd/Ctrl+K` palette, `j`/`k`/`c`/`/` input-guarded shortcuts, Dark/Light theme persistence, hash routing, MCP panel in `features-view`, SSE live sync, and real temp git repo sync), `test_self_discovery_and_init_e2e.py` (1), `test_spec_matrix_browser_e2e.py` (5), `test_todo_sync_point_and_parity_e2e.py` (3), `test_ui_e2e_and_cli_parity.py` (6), `test_ui_first_twin_store_differential_parity_e2e.py` (5), backed by `tests/ui_e2e/conftest.py`.
  - **Retained Pre-`adc7222` Legacy Test Files (12 files, `88` incompatible tests):** `tests/conftest.py`, `tests/helpers.py`, `tests/run_all.py`, and `tests/test_01_guardrails_config_server_and_manual.py` through `tests/test_09_concurrent_agent_stress_and_self_healing.py` target the removed `v2.0.0` monolithic architecture and fail if executed against `v1.1.5`.

---

## 13. Known Constraints, Quirk Behaviors & Technical Debt

### 13.1 Platform Constraints & Hardcoded Operational Limits
- **Multi-Python Bytecode & Universal Loader Fallback:** Native `zipimport` handles `Python 3.12` (and any extra host `3.10`–`3.13` eggs built during packaging); other `3.10`–`3.13` minor versions import transparently via `_UniversalEggFinder` reading `EGG-INFO/universal_core.zlib` without raw `.py` files inside `itrack_core/`.
- **Cross-Platform Process Control:** File locking supports both `fcntl` (POSIX) and `msvcrt` (Windows); `_is_pid_alive()` uses `/proc/<pid>/stat` (Linux) with `ps -p <pid> -o stat=` fallback on macOS/BSD.
- **SQLite FTS5 Build Requirement & Limits:** Requires SQLite built with `ENABLE_FTS5`. Integer IDs are bounded at `MAX_SQLITE_INT` (`9223372036854775807`); pagination `per_page` is capped at `500`; `0`-byte uploads are rejected while non-empty uploads/exports buffer whole payloads in memory.
- **Ephemeral Port Allocation Window:** `server start --port 0` binds and closes port `0` before launching `itrack-server.py`, verified afterward via `/api/health` `pid` + `data_dir`.
- **Subtle CLI / UI / Markdown Differences:**
  - `itrack.py view <N>` routes to `show <N>` when given an issue reference, whereas `itrack.py view <list|create|show|run|delete>` operates on Saved Views.
  - `itrack.py attachment remove` accepts `--yes`/`-y` optionally without requiring it (unlike issue, comment, label, saved-view, and bulk deletes).
  - `GET /api/assets/{asset_id}` returns stored `image/svg+xml` directly on direct browser navigation while SPA `<img>` rendering keeps scripts inert.

### 13.2 Repository Technical Debt & Active Code-Comment Marker Inventory
- **Retained Legacy Pre-Refactor Artifacts:** Twelve legacy test files (`tests/conftest.py`, `tests/helpers.py`, `tests/run_all.py`, `tests/test_01_*.py` through `tests/test_09_*.py`), `.env.example` (`v2.0.0` env keys), and `todo.md` (`v2.0.0` backlog) remain tracked at the repo root alongside `SYNCPOINT.md` and `.syncpoint/` checkpoint artifacts from `v1.1.4` preparation.
- **Unversioned `.gitignore`:** No `.gitignore` file is committed; `dist/`, `.workflow/`, `__pycache__/`, `.pytest_cache/`, `.itrack_data/`, and `itrack-issues/` rely on local `.git/info/exclude`, requiring explicit `git add <path>` staging.
- **Test Dependency Deprecation Warnings:** Running pytest under `fastapi==0.165.0` / `starlette==1.10.0` emits `StarletteDeprecationWarning` (`Using httpx with starlette.testclient is deprecated; install httpx2 instead`) and `PendingDeprecationWarning` on `import multipart` in `itrack_core/cli.py`.
- **Active Technical-Debt Comment Markers:** No active technical-debt marker comments (`FIXME`, `HACK`, `XXX`, or task-debt markers) exist anywhere in the Python or JavaScript source tree (`0` occurrences observed across `tokenize.COMMENT` inspection and embedded SPA `<script>` scanning).
