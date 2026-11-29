<!-- spec-baseline-commit: 16afec739d97a671261800ea5be6f3669366e20b -->
# iTrack v1.1.3 — Exhaustive System Architecture & Technical Specification (`SPEC.md`)

> **Document Scope & Verification Basis:** This specification documents the exact "as-is" implementation of **iTrack `v1.1.3`** across `itrack.py`, `itrack-server.py`, `itrack_core/` (10 modules), `scripts/build_release.py`, `INSTALLATION-INSTRUCTIONS.md`, `itrack-requirements.txt`, `.agents/rules/auto-commit-push-release.md`, `AGENTS.md`, `tests/unit_and_cli/`, and `tests/ui_e2e/` at baseline commit `16afec739d97a671261800ea5be6f3669366e20b`. All symbols, SQLite tables, API routes, CLI commands, SPA `data-testid` hooks, environment variables, and constraints below were verified directly from source code.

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

**iTrack** (`VERSION = "1.1.3"`) is a local-first, air-gapped SQLite + FTS5 + local-asset issue tracker designed for dual operation by human developers and autonomous AI coding agents with 100% behavioral parity between its headless CLI (`itrack.py`), FastAPI REST API (`itrack_core/api.py`), and zero-CDN single-document Web UI SPA (`itrack_core/ui.py`).

### Primary Capabilities & System Boundaries
- **Zero-Dependency Headless CLI:** `itrack.py` executes workspace initialization, self-discovery, issue CRUD, rich-text comments, binary/image attachments, relationships, labels, bulk updates, FTS5 search, audit history, and JSON/CSV/Markdown portability using Python's standard library alone (`markdown_it` and `httpx` enhance CommonMark parsing and loopback health polling when installed, with stdlib fallbacks when absent).
- **Optional Local Web UI & REST Daemon:** `itrack-server.py` (or `itrack.py server start` / `ui`) exposes the browser SPA and FastAPI HTTP API over local loopback (`127.0.0.1:8000` by default or ephemeral `--port 0`), managed in background mode via PID/metadata files and POSIX `fcntl` locking.
- **Self-Discovery Ladder & Autonomous AI Agent Onboarding:** A progressive three-step CLI ladder (`itrack.py` -> `itrack.py --help` -> `itrack.py --options` / `itrack.py --self-learn`, each with `--json` contracts) teaches both humans and agents every command, constraint, sync-point handoff convention, issue status-lifecycle workflow, and iTrack source-immutability rule.
- **Workspace Ownership Provenance:** Workspaces default to `./itrack-issues` (overrideable via `--data-dir` or `ITRACK_DATA_DIR`) and carry explicit `.itrack-marker.json` and SQLite `itrack_meta` ownership records so non-empty foreign folders are rejected non-destructively (`ConflictError`, exit `1`, HTTP `409`).
- **Portable Compiled Release Packaging:** `scripts/build_release.py` compiles all 10 `itrack_core/*.py` modules into sourceless `.pyc` bytecode inside `itrack_core-1.1.3-py3.12.egg` within `dist/itrack-v1.1.3.zip`, loaded automatically by `itrack.py` and `itrack-server.py` via `zipimport`.

### Target Runtime Environment
- **Operating Systems:** POSIX platforms (Linux and macOS, plus WSL2 on Windows). Native Windows (`nt`) is unsupported because `itrack_core/server_ctl.py` imports POSIX-only `fcntl` at module load and uses `signal.SIGKILL` and `start_new_session=True`.
- **Python Runtime:** CPython `>= 3.10` when running from the source checkout; CPython `3.12.*` specifically when executing the precompiled `itrack_core-1.1.3-py3.12.egg` bundle without source `.py` files (`.pyc` magic-number coupling verified in `scripts/build_release.py` and the entrypoint `.egg` filters).

---

## 2. Tech Stack, Runtime & Dependencies

### 2.1 Core Standard-Library Capabilities (Headless CLI Mode)
All headless CLI commands in `itrack.py` run with zero third-party packages using CPython standard-library modules:
- `sqlite3` (with `ENABLE_FTS5` compiled in) for ACID relational persistence and FTS5 prefix full-text indexing.
- `argparse` (custom `_ITrackArgumentParser` with `allow_abbrev=False`), `sys`, `os`, `pathlib`, `json`, `csv`, `re`, `base64`, `hashlib`, `uuid`, `datetime` for CLI parsing, JSON envelopes, CSV/Markdown export, and deterministic timestamps.
- `html`, `html.parser` (`HTMLParser`) for strict allowlist HTML/XSS sanitization and ANSI-free terminal rich-text rendering.
- `fcntl`, `signal`, `socket`, `subprocess`, `tempfile`, `threading`, `urllib.request`, `webbrowser` for POSIX locking, ephemeral socket probing, detached server orchestration, and proxy-bypassed `/api/health` checks.
- `zipimport`, `zipfile`, `importlib.util`, `marshal` for sourceless `.egg` execution and deterministic release bundle creation.

### 2.2 Optional Server & Rich-Text Dependencies (`itrack-requirements.txt`)
| Package | Declared Constraint (`itrack-requirements.txt`) | Verified `.venvs/itrack` Version | Concrete Role & Absent-Dependency Behavior |
|---|---|---|---|
| `fastapi` | `>=0.110.0` | `0.165.0` (`starlette` `1.10.0`) | HTTP routing (`FastAPI`, `Request`, `Query`, `Form`, `File`, `UploadFile`, `HTMLResponse`, `JSONResponse`, `Response`, `FileResponse`), `RequestValidationError` & `ITrackError` exception handlers in `itrack_core/api.py`. When absent, `itrack_core/__init__.py` provides a fallback `create_app()` raising `ServerError(message, code="missing_server_dependencies")`. |
| `uvicorn` | `>=0.29.0` | `0.54.0` | ASGI server invoked via `uvicorn.run(app, host=eff_host, port=eff_port, log_level="info")` in `itrack-server.py` and `itrack_core/cli.py`. Required only for HTTP server mode. |
| `pydantic` | `>=2.6.0` | `2.14.4` (`pydantic_core` `2.50.5`) | Required FastAPI core dependency installed with `itrack-requirements.txt` (`itrack_core/api.py` performs explicit dict/query decoding rather than defining custom `BaseModel` schemas). |
| `python-multipart` | `>=0.0.9` | `0.0.34` | Required by Starlette/FastAPI `await request.form()` / `UploadFile` for `POST /api/assets` and `POST /api/issues/{number}/attachments`; explicitly checked at startup by `import multipart` in `itrack-server.py` and `itrack_core/cli.py`. |
| `httpx` | `>=0.27.0` | `0.28.1` | Used by `itrack_core/server_ctl.py` (`httpx.Client(trust_env=False, timeout=timeout)`) when installed and by FastAPI `TestClient` in tests. When absent in stdlib mode, `server_ctl.py` falls back seamlessly to `urllib.request.build_opener(urllib.request.ProxyHandler({}))`. |
| `markdown-it-py` | `>=3.0.0` | `4.3.0` (`mdurl` `0.1.2`) | Powers `MarkdownIt("commonmark", {"html": True, "breaks": True})` with `strikethrough` enabled and `code`/`reference` rules disabled in `itrack_core/richtext.py`. When absent, `richtext.py` falls back to its pure-stdlib line/inline parser `_fallback_markdown_to_html()`. |

### 2.3 Verification, Packaging & Tooling Dependencies (`.venvs/itrack`)
- `pytest` (`9.2.0`), `anyio` (`4.16.0`), `hypothesis` (`6.170.17`), `pluggy` (`1.7.0`): Test execution framework running `tests/unit_and_cli/` and `tests/ui_e2e/`.
- `playwright` (`1.65.2`, `greenlet` `3.5.6`): Headless Chromium browser automation (`playwright.sync_api`) for `tests/ui_e2e/`.
- `coverage` (`7.17.5`), `bandit` (`1.9.4`), `rich` (`15.0.0`), `PyYAML` (`6.0.4`), `opentelemetry-api` (`1.45.2`): Installed inside `.venvs/itrack` (note: `coverage` and `rich` are used only by retained legacy `tests/run_all.py` and legacy `tests/test_01..test_09`, not imported anywhere by `itrack_core/`).
- `gh` (GitHub CLI): Used exclusively by `scripts/build_release.py --publish --repo ddastoor/itrack` to create or update GitHub Releases and upload `dist/itrack-v<version>.zip`.

---

## 3. Repository Structure & Module Inventory

### 3.1 Complete Tracked Repository Tree (54 Tracked Files)
```text
itrack/
├── .agents/
│   └── rules/
│       └── auto-commit-push-release.md   # (30 lines) Always-on workspace rule automating test/bump/release
├── .env.example                          # (102 lines) Retained v2.0.0 env template (partially stale vs v1.1.3)
├── AGENTS.md                             # (41 lines) Repository-root rule automating v1.1.x verification & releases
├── INSTALLATION-INSTRUCTIONS.md          # (158 lines) Agent & human 5-step bootstrap guide bundled in release zip
├── SPEC.md                               # Exhaustive "as-is" system specification (this document)
├── itrack-requirements.txt               # (6 lines) Optional Web UI & Markdown runtime dependencies
├── itrack-server.py                      # (84 lines) HTTP server entrypoint with .egg loader & Uvicorn launch
├── itrack.py                             # (42 lines) Headless CLI entrypoint with .egg loader -> run_cli()
├── todo.md                               # (298 lines) Retained pre-refactor v2.0.0 engineering backlog
├── itrack_core/                          # (10 modules, 13,230 lines total; compiled into sourceless .egg)
│   ├── __init__.py                       # (138 lines) Public package facade exporting 59 symbols in __all__
│   ├── models.py                         # (497 lines) Version, canonical enums, exceptions, validators & 20 features
│   ├── richtext.py                       # (626 lines) CommonMark/stdlib renderer, XSS sanitizer & CLI formatter
│   ├── storage.py                        # (3,715 lines) Provenance guard, SQLite/FTS5 engine, assets & sync points
│   ├── exporter.py                       # (456 lines) Portable JSON/CSV/Markdown exporter & atomic JSON importer
│   ├── server_ctl.py                     # (787 lines) Detached daemon lifecycle manager, fcntl locking & health checks
│   ├── discovery.py                      # (808 lines) Discovery ladder texts, --options manual & --self-learn prompt
│   ├── cli.py                            # (2,121 lines) argparse subcommands, validation guards & stdout/JSON formatting
│   ├── api.py                            # (622 lines) FastAPI app factory, error mappers & REST endpoints
│   └── ui.py                             # (3,460 lines) Zero-CDN single-document HTML/CSS/JS SPA & WYSIWYG editor
├── scripts/
│   └── build_release.py                  # (444 lines) Deterministic .egg compiler, verifier & gh release publisher
└── tests/
    ├── parity_helpers.py                 # (1,067 lines) Active shared twin-store canonicalizer & UI-CLI parity harness
    ├── unit_and_cli/                     # Active unit, storage, REST API & CLI test suite (136 tests)
    │   ├── conftest.py                   # (158 lines) Active CLIRunner, IssueStore & TestClient fixtures
    │   ├── test_attachments_and_bugfixes.py          # (418 lines, 7 tests)
    │   ├── test_bug_hunt_regressions.py              # (494 lines, 14 tests)
    │   ├── test_bug_hunt_round2_regressions.py       # (581 lines, 16 tests)
    │   ├── test_cli_and_parity.py                    # (537 lines, 7 tests)
    │   ├── test_domain_richtext_and_storage.py       # (849 lines, 51 tests)
    │   ├── test_self_discovery_and_init.py           # (1,111 lines, 9 tests)
    │   ├── test_server_lifecycle.py                  # (1,000 lines, 11 tests)
    │   ├── test_spec_matrix_lifecycle_and_parity.py  # (1,003 lines, 9 tests)
    │   ├── test_todo_cli_context_and_handoff.py      # (548 lines, 4 tests)
    │   └── test_twin_store_parity_unit.py            # (265 lines, 8 tests)
    ├── ui_e2e/                           # Active Playwright Chromium UI E2E suite (27 tests)
    │   ├── conftest.py                   # (190 lines) Ephemeral server subprocess + headless Chromium fixture
    │   ├── test_attachments_and_regressions_e2e.py   # (194 lines, 2 tests)
    │   ├── test_background_server_ui_e2e.py          # (211 lines, 2 tests)
    │   ├── test_bug_hunt_round2_ui_e2e.py            # (235 lines, 2 tests)
    │   ├── test_bug_hunt_ui_regressions_e2e.py       # (124 lines, 1 test)
    │   ├── test_self_discovery_and_init_e2e.py       # (212 lines, 1 test)
    │   ├── test_spec_matrix_browser_e2e.py           # (633 lines, 5 tests)
    │   ├── test_todo_sync_point_and_parity_e2e.py    # (372 lines, 3 tests)
    │   ├── test_ui_e2e_and_cli_parity.py             # (728 lines, 6 tests)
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
*(Local non-tracked workspace artifacts excluded via `.git/info/exclude`: `dist/`, `.workflow/`, and `__pycache__/`.)*

### 3.2 Module-by-Module Responsibility Inventory (Core & Tooling)
| Path | Lines | Exact Responsibility |
|---|---|---|
| `itrack.py` | 42 | Thin CLI launcher: locates compatible `itrack_core*.egg` when `itrack_core/__init__.py` is absent, invokes `itrack_core.cli.run_cli()`. |
| `itrack-server.py` | 84 | Thin Web UI/API server launcher: loads `.egg` if unbundled, checks `multipart`/`uvicorn`/`fastapi`, rejects explicit empty/whitespace `--data-dir`, validates `--host`/`--port`/`--data-dir`, creates FastAPI app via `create_app`, runs `uvicorn.run`. |
| `itrack_core/__init__.py` | 138 | Package facade re-exporting all 59 public symbols with stdlib-safe `create_app` fallback when FastAPI is uninstalled. |
| `itrack_core/models.py` | 497 | Single source of truth for `VERSION = "1.1.3"`, `MAX_SQLITE_INT`, canonical enums, sort ranks, `ITrackError` hierarchy, 15 input validators/normalizers, and `FEATURES_CATALOG` (20 entries). |
| `itrack_core/richtext.py` | 626 | `_MD_ENGINE` (`markdown-it-py` CommonMark with `reference` & `code` disabled) + stdlib fallback, allowlist `_SanitizingHTMLParser`, `_TextAndImageExtractor`, `validate_mandatory_rich_text`, and `_CliRichRenderer`. |
| `itrack_core/storage.py` | 3,715 | `resolve_data_dir`, `.itrack-marker.json` & SQLite `itrack_meta` provenance verification/initialization, 11-table SQLite WAL + FTS5 schema & auto-migration, `assets/` blob store with orphan cleanup, and transactional `IssueStore`. |
| `itrack_core/exporter.py` | 456 | Filtered/single/full `export_issues` (`json` with base64 portable assets, 23-column `csv`, `markdown`) and single-transaction `import_issues_json` with URL rewriting and two-pass `cloned_from` remapping. |
| `itrack_core/server_ctl.py` | 787 | POSIX `fcntl` locking (`server.lock`), host/IPv6/port/timeout validators, `/api/health` readiness/PID verification, `start_server`, `stop_server` (`SIGTERM` -> `SIGKILL`), `get_server_status`, and `restart_server`. |
| `itrack_core/discovery.py` | 808 | `ZERO_ARG_TEXT`, `TOP_LEVEL_HELP_TEXT`, structured `--options` payload & manual renderer, and `--self-learn` AI agent operating prompt (including status-lifecycle rules, `[SYNC-POINT]` protocol, and strict source-immutability mandate). |
| `itrack_core/cli.py` | 2,121 | `_ITrackArgumentParser` (`allow_abbrev=False`), position-independent global flags, leading `--help` rewriter, mutual-exclusion checks, subcommands across issues/todos/comments/attachments/links/labels/bulk/history/export/import/server, orphan-asset rollback, and human/JSON renderers. |
| `itrack_core/api.py` | 622 | FastAPI `create_app`, UTF-8/lone-surrogate JSON decoder (`_decode_json_bytes`), `_resolve_comment_actors` pre-validation, `ITrackError`/`RequestValidationError` exception mappers, and 33 REST route bindings mirroring `IssueStore` + `exporter`. |
| `itrack_core/ui.py` | 3,460 | Air-gapped `_SPA_HTML` (`render_spa_html()`): inline styles, header/list/detail/modals HTML with `data-testid` hooks, async race & import-file guards, custom WYSIWYG `createRichEditor`, client-side XSS sanitization, and `uploadedAssetIds` orphan cleanup. |
| `scripts/build_release.py` | 444 | Builds deterministic `itrack_core-<version>-py<major>.<minor>.egg` (sourceless `.pyc`), packages 5-entry `dist/itrack-v<version>.zip`, runs E2E zip verification (`zipimport`, stdlib Python `3.12`, HTTP API probe), and publishes via `gh release`. |
| `INSTALLATION-INSTRUCTIONS.md` | 158 | Self-contained 5-step agent & human setup guide shipped inside `itrack-v1.1.3.zip`. |
| `AGENTS.md` & `.agents/rules/auto-commit-push-release.md` | 41 / 30 | Repository-local Antigravity agent rules automating test verification, version bump, `.egg` bundle verification, commit, tag, push, and `gh` release publishing after edits in `/home/dastoor/Projects/itrack`. |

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
└── server.lock                          # POSIX fcntl.flock file serializing start/stop/restart calls
```

---

## 4. System Architecture & Execution Lifecycle

### 4.1 Entrypoint `.egg` Bootstrap & Import Resolution (`itrack.py:10-42`, `itrack-server.py:11-37`)
Both `itrack.py` and `itrack-server.py` execute identical bootstrap code before importing `itrack_core`:
1. Resolve `_APP_DIR = Path(__file__).resolve().parent` and prepend it to `sys.path` if missing.
2. Check whether `(_APP_DIR / "itrack_core" / "__init__.py").is_file()`:
   - **Source checkout mode (`True`):** Skips `.egg` discovery and imports `itrack_core` directly from source `.py` files.
   - **Compiled bundle mode (`False`):** Computes `_PY_TAG = f"-py{sys.version_info.major}.{sys.version_info.minor}.egg"` (`"-py3.12.egg"` on Python 3.12) and scans `_APP_DIR.glob("itrack_core*.egg")`.
     - `_egg_sort_key(p: Path)` returns `(py_match, ver_tuple, p.name)` where `py_match = 1` if `p.name.endswith(_PY_TAG)`, `0` if `"-py" not in p.name`, and `-1` otherwise; `ver_tuple` parses `itrack_core-(\d+(?:\.\d+)*)` into integers.
     - Filters `[e for e in _APP_DIR.glob("itrack_core*.egg") if _egg_sort_key(e)[0] >= 0]`, iterates `sorted(_valid_eggs, key=_egg_sort_key)` **ascending**, and calls `sys.path.insert(0, str(_egg))` for each so the highest `(py_match, ver_tuple, name)` occupies `sys.path[0]`.
3. Wraps core imports in `try` / `except ImportError`: on mismatching Python version or missing `.egg`, writes diagnostic error to `sys.stderr` and exits `1`.

### 4.2 High-Level Component Topology
```mermaid
flowchart TD
    subgraph Clients["Callers and Operators"]
        AgentCLI["AI Coding Agent (--json CLI)"]
        HumanCLI["Human Operator (CLI Terminal)"]
        Browser["Web Browser (Zero-CDN SPA)"]
    end

    subgraph CLILayer["itrack.py and itrack_core.cli"]
        EggLoaderCLI["Egg Bootstrap (itrack.py)"]
        PreParse["Zero-Arg / Help Rewriter / --json Hint"]
        Parser["_ITrackArgumentParser (allow_abbrev=False)"]
        Handlers["CLI Command Handlers and Rollback Guards"]
    end

    subgraph ServerLayer["itrack-server.py and Server Control"]
        EggLoaderSrv["Egg Bootstrap (itrack-server.py)"]
        ServerCtl["server_ctl (fcntl lock, health poll, SIGTERM/SIGKILL)"]
        FastAPI["itrack_core.api (create_app, 33 routes)"]
        SPA["itrack_core.ui (_SPA_HTML)"]
    end

    subgraph CoreEngine["Core Domain and Storage Engine"]
        Models["itrack_core.models (Enums, Validators, Errors)"]
        RichText["itrack_core.richtext (MarkdownIt / Stdlib + Sanitizer)"]
        Exporter["itrack_core.exporter (JSON / CSV / MD + Bundle Import)"]
        Store["IssueStore (RLock + BEGIN IMMEDIATE Transactions)"]
    end

    subgraph Disk["Workspace Directory (./itrack-issues or --data-dir)"]
        Marker[".itrack-marker.json (Provenance)"]
        DB["itrack.db (SQLite WAL + FTS5)"]
        Assets["assets/ (UUID Binary Blobs)"]
        Runtime["server.pid / server.json / server.log / server.lock"]
    end

    AgentCLI --> EggLoaderCLI
    HumanCLI --> EggLoaderCLI
    EggLoaderCLI --> PreParse
    PreParse --> Parser
    Parser --> Handlers
    Handlers --> Store
    Handlers --> Exporter
    Handlers --> ServerCtl
    Browser -->|"HTTP Loopback (127.0.0.1)"| FastAPI
    FastAPI --> SPA
    FastAPI --> Store
    FastAPI --> Exporter
    ServerCtl -->|"Spawns / Probes /api/health"| EggLoaderSrv
    EggLoaderSrv --> FastAPI
    ServerCtl --> Runtime
    Store --> Models
    Store --> RichText
    Exporter --> RichText
    Exporter --> Store
    Store <--> DB
    Store <--> Marker
    Store <--> Assets
```

### 4.3 Startup, Concurrency & Execution Sequences
- **CLI Direct Execution:** Every data-mutating or query CLI subcommand resolves `data_dir` via `resolve_data_dir`, opens `IssueStore(data_dir)` directly against SQLite WAL (which calls `ensure_itrack_directory` -> `verify_itrack_directory`), executes its operation inside a single `BEGIN IMMEDIATE` through `COMMIT` transaction, closes the store in a `finally` block, and prints JSON or plain text. No HTTP daemon is needed for CLI commands.
- **HTTP Server Startup & Concurrency:**
  - `create_app(data_dir)` instantiates `IssueStore(data_dir)` synchronously at startup, failing immediately with `ConflictError` (`conflict_error` / `foreign_directory` / `invalid_provenance`) if the target directory fails provenance checks.
  - Multi-thread synchronization uses per-workspace `threading.RLock` (`_WORKSPACE_LOCKS`) inside each process; multi-process synchronization uses SQLite `WAL` + `PRAGMA busy_timeout=10000` + `BEGIN IMMEDIATE` (SQLite write serialization); detached daemon lifecycle (`start`, `stop`, `restart`) is serialized by exclusive `fcntl.flock(LOCK_EX)` on `<data_dir>/server.lock`.
  - In the Web UI, stale async fetches are discarded via monotonically incrementing `state.listReqSeq` and `state.detailReqSeq` counters.

```mermaid
sequenceDiagram
    participant Caller as "Agent or User"
    participant CLI as "itrack.py (server_ctl)"
    participant Lock as "server.lock (fcntl.flock)"
    participant Daemon as "itrack-server.py (FastAPI)"
    participant Store as "IssueStore (RLock + SQLite WAL)"

    Caller->>CLI: "itrack.py server start --host 127.0.0.1 --port 0 --json"
    CLI->>Store: "ensure_itrack_directory(data_dir)"
    alt "Non-empty dir without valid .itrack-marker.json or legacy DB"
        Store-->>Caller: "Exit 1 (ConflictError: foreign_directory) before server.lock"
    end
    CLI->>Lock: "flock(LOCK_EX)"
    CLI->>Daemon: "Allocate ephemeral free port and Popen detached child"
    Daemon->>Store: "create_app(data_dir) -> verify provenance and migrate FTS5"
    loop "Poll until timeout (default 15.0s, 50ms interval)"
        CLI->>Daemon: "GET /api/health (proxies bypassed)"
        Daemon-->>CLI: "200 OK (status=ok, data_dir, pid)"
    end
    CLI->>CLI: "Atomic write server.pid and server.json"
    CLI->>Lock: "flock(LOCK_UN)"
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
**Automatic FTS5 Schema Migration (`_init_db_once`):** On startup, `IssueStore` inspects `PRAGMA table_info(issues_fts);`. If `"attachments_text"` is absent from column names (databases created before attachment search indexing was added), it drops `issues_fts`, recreates it with `attachments_text`, and backfills all existing issues ordered by `number ASC`.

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
    ISSUES {
        INTEGER number PK
        TEXT summary
        TEXT status
        TEXT priority
        TEXT issue_type
        INTEGER archived
        INTEGER cloned_from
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

    ISSUES ||--o{ ISSUE_LABELS : "tagged_with"
    LABELS ||--o{ ISSUE_LABELS : "applied_to"
    ISSUES ||--o{ ISSUE_RELATIONSHIPS : "source_for"
    ISSUES ||--o{ ISSUE_RELATIONSHIPS : "target_of"
    ISSUES ||--o{ COMMENTS : "has"
    ISSUES ||--o{ ACTIVITY_LOG : "audits"
    ISSUES ||--o{ ISSUE_ATTACHMENTS : "owns"
    COMMENTS ||--o{ ISSUE_ATTACHMENTS : "scopes"
    ASSETS ||--o{ ISSUE_ATTACHMENTS : "backed_by"
```

### 5.2 Complete SQLite Table & Index Specification (11 Tables, 12 Indexes)

| # | Table / Virtual Table | Columns (`name : type : nullability : default : constraint`) | Purpose & Notes |
|---|---|---|---|
| 1 | `itrack_meta` | `key TEXT PRIMARY KEY`, `value TEXT NOT NULL` | Stores `app` (`"itrack"`), `marker` (`"itrack-data-dir"`), `schema_version` (`"1"`), `workspace_id`, `created_at`, `app_version` (`"1.1.3"`). |
| 2 | `counters` | `name TEXT PRIMARY KEY`, `value INTEGER NOT NULL` | Seeded with `('issue_number', 0)`; monotonically incremented on issue creation/clone/import and never decremented on delete. |
| 3 | `issues` | `number INTEGER PRIMARY KEY`, `summary TEXT NOT NULL`, `description TEXT NOT NULL`, `description_text TEXT NOT NULL`, `description_images_json TEXT NOT NULL DEFAULT '[]'`, `status TEXT NOT NULL DEFAULT 'open'`, `priority TEXT NOT NULL DEFAULT 'medium'`, `issue_type TEXT NOT NULL DEFAULT 'task'`, `assignee TEXT NULL`, `reporter TEXT NULL`, `milestone TEXT NULL`, `due_date TEXT NULL`, `archived INTEGER NOT NULL DEFAULT 0`, `cloned_from INTEGER NULL`, `created_at TEXT NOT NULL`, `updated_at TEXT NOT NULL`, `closed_at TEXT NULL` | Core issue table (`cloned_from` intentionally omits FK so deleting a source issue does not fail or null out clones unless missing on import). |
| 4 | `labels` | `name TEXT PRIMARY KEY`, `color TEXT NOT NULL DEFAULT '#3b82f6'`, `created_at TEXT NOT NULL` | Global workspace label definitions; exact-case `PRIMARY KEY` lookup. |
| 5 | `issue_labels` | `issue_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE`, `label_name TEXT NOT NULL REFERENCES labels(name) ON UPDATE CASCADE ON DELETE CASCADE`, `PRIMARY KEY (issue_number, label_name)` | Join table syncing label renames (`ON UPDATE CASCADE`) and deletions (`ON DELETE CASCADE`). |
| 6 | `issue_relationships` | `id INTEGER PRIMARY KEY AUTOINCREMENT`, `source_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE`, `relation_type TEXT NOT NULL`, `target_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE`, `created_at TEXT NOT NULL`, `UNIQUE (source_number, relation_type, target_number)` | Directed edge storage projected symmetrically via `INVERSE_RELATIONSHIP_MAP`. |
| 7 | `comments` | `id INTEGER PRIMARY KEY AUTOINCREMENT`, `issue_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE`, `author TEXT NOT NULL`, `body TEXT NOT NULL`, `body_text TEXT NOT NULL`, `images_json TEXT NOT NULL DEFAULT '[]'`, `is_edited INTEGER NOT NULL DEFAULT 0`, `created_at TEXT NOT NULL`, `updated_at TEXT NOT NULL` | Chronological issue comments supporting `[SYNC-POINT]` handoff markers and inline images. |
| 8 | `activity_log` | `id INTEGER PRIMARY KEY AUTOINCREMENT`, `issue_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE`, `event_type TEXT NOT NULL`, `actor TEXT NOT NULL`, `summary TEXT NOT NULL`, `changes_json TEXT NOT NULL DEFAULT '[]'`, `created_at TEXT NOT NULL` | Immutable chronological audit log recording `{field, old, new}` diffs. |
| 9 | `assets` | `asset_id TEXT PRIMARY KEY`, `original_filename TEXT NOT NULL`, `mime_type TEXT NOT NULL`, `size_bytes INTEGER NOT NULL`, `sha256 TEXT NOT NULL`, `alt TEXT NOT NULL DEFAULT ''`, `created_at TEXT NOT NULL` | Metadata registry for on-disk blobs in `assets/<asset_id>`. |
| 10 | `issue_attachments` | `id INTEGER PRIMARY KEY AUTOINCREMENT`, `issue_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE`, `comment_id INTEGER NULL REFERENCES comments(id) ON DELETE CASCADE`, `asset_id TEXT NOT NULL REFERENCES assets(asset_id)`, `filename TEXT NOT NULL`, `mime_type TEXT NOT NULL`, `size_bytes INTEGER NOT NULL`, `sha256 TEXT NOT NULL`, `description TEXT NOT NULL DEFAULT ''`, `uploaded_by TEXT NOT NULL DEFAULT 'anonymous'`, `created_at TEXT NOT NULL` | Issue-scoped (`comment_id IS NULL`) or comment-scoped (`comment_id IS NOT NULL`) file attachment links (`assets` row lacks `ON DELETE CASCADE` so orphan cleanup runs explicitly across both inline images and attachment links). |
| 11 | `issues_fts` | Virtual FTS5 table: `issue_number UNINDEXED`, `number_text`, `summary`, `description_text`, `comments_text`, `attachments_text` | Synchronized per issue mutation via `_sync_fts()`. `attachments_text` indexes attachment filenames, attachment descriptions, image `alt` texts, and inline asset `original_filename`s. |

**All 12 Non-Unique B-Tree Indexes:** `idx_issues_status ON issues(status)`, `idx_issues_priority ON issues(priority)`, `idx_issues_type ON issues(issue_type)`, `idx_issues_assignee ON issues(assignee)`, `idx_issues_archived ON issues(archived)`, `idx_comments_issue ON comments(issue_number, id)`, `idx_activity_issue ON activity_log(issue_number, id)`, `idx_rel_source ON issue_relationships(source_number)`, `idx_rel_target ON issue_relationships(target_number)`, `idx_att_issue ON issue_attachments(issue_number, id)`, `idx_att_comment ON issue_attachments(comment_id, id)`, `idx_att_asset ON issue_attachments(asset_id)`.

### 5.3 Provenance, Server Runtime & JSON Schemas
- **`.itrack-marker.json`**:
  `{"app": "itrack", "marker": "itrack-data-dir", "schema_version": 1, "app_version": "1.1.3", "workspace_id": "<uuid4_hex>", "created_at": "<utc_iso>", "created_by": "itrack", "data_dir_name": "<dir_name>"}`
- **`server.json`**:
  `{"pid": int, "host": str, "port": int, "url": str, "data_dir": str, "pid_file": str, "meta_file": str, "log_file": str, "started_at": str, "command": [str]}`
- **Web UI Client `state` Store (`itrack_core/ui.py:1072-1101, 2078`):**
  `page` (`1`), `per_page` (`10`), `sort_by` (`"number"`), `sort_order` (`"asc"`), `lastTotalPages`, `search` (`""`), `status` (`""`), `priority` (`""`), `issue_type` (`""`), `label` (`""`), `assignee` (`""`), `reporter` (`""`), `milestone` (`""`), `created_from` (`""`), `created_to` (`""`), `updated_from` (`""`), `updated_to` (`""`), `archived` (`"exclude"`), `selectedNumbers` (`Set`), `currentItems` (`Array`), `currentIssue` (`Object | null`), `editingCommentId` (`number | null`), `pendingDeleteAction` (`Function | null`), `stagedCreateAttachments` (`Array`), `stagedCommentAttachments` (`Array`), `editMarkedRemoveAttachmentIds` (`Set`), `editCommentMarkedRemoveIds` (`Set`), `listReqSeq` (`0`), `detailReqSeq` (`0`).

### 5.4 Canonical Domain Constants, Enums & Validators (`itrack_core/models.py`)
- **Constants & Enums:**
  - `VERSION = "1.1.3"`, `MAX_SQLITE_INT = (1 << 63) - 1` (`9223372036854775807`), `SYNC_POINT_MARKER = "[SYNC-POINT]"`.
  - `VALID_STATUSES = ("open", "in_progress", "blocked", "resolved", "closed")` (`DEFAULT_STATUS = "open"`; `STATUS_SORT_RANK`: `open=1`, `in_progress=2`, `blocked=3`, `resolved=4`, `closed=5`).
  - `VALID_PRIORITIES = ("low", "medium", "high", "critical")` (`DEFAULT_PRIORITY = "medium"`; `PRIORITY_SORT_RANK`: `low=1`, `medium=2`, `high=3`, `critical=4`).
  - `VALID_ISSUE_TYPES = ("bug", "feature", "task", "improvement", "todo")` (`DEFAULT_ISSUE_TYPE = "task"`).
  - `VALID_RELATIONSHIP_TYPES = ("blocks", "blocked_by", "relates_to", "duplicates")`; `INVERSE_RELATIONSHIP_MAP = {"blocks": "blocked_by", "blocked_by": "blocks", "relates_to": "relates_to", "duplicates": "duplicated_by", "duplicated_by": "duplicates"}`.
  - `VALID_SORT_FIELDS = ("number", "created_at", "updated_at", "priority", "status", "summary")`; `SORT_FIELD_ALIASES` maps `"id" -> "number"`, `"created" -> "created_at"`, `"updated" -> "updated_at"`, plus identity mappings.
  - `VALID_SORT_ORDERS = ("asc", "desc")`; `VALID_EXPORT_FORMATS = ("json", "csv", "markdown")`; `VALID_ATTACHMENT_SCOPES = ("issue", "comment")`.
- **Validators (`itrack_core/models.py`):**
  - `utc_now_iso()`, `parse_issue_number(raw)` (rejects `bool`, Unicode digits, non-positive, `> MAX_SQLITE_INT`; strips leading `#`), `parse_positive_int(raw, field_name="id")`, `validate_summary(raw)` (rejects `None`, `\n`, `\r`, whitespace-only), `validate_iso_date(raw, field_name="due_date")` (`""`/`"none"`/`"clear"` -> `None`, else `YYYY-MM-DD` calendar check), `normalize_timestamp_utc(raw, field_name="timestamp", default=None)` and `normalize_filter_bound(raw, *, is_upper, field_name)` (`YYYY-MM-DD` expands to `00:00:00.000000Z` / `23:59:59.999999Z`; both catch `(ValueError, OverflowError)` across parsing and UTC `.astimezone()` conversion so extreme timezone offsets at year `0001`/`9999` raise `ValidationError` rather than `OverflowError`), `validate_enum`, `validate_sort_by`, `validate_sort_order`, `validate_optional_text`, `validate_label_name` (single-line, non-empty, no `,`), `validate_hex_color(raw, default="#3b82f6")` (`#RGB` or `#RRGGBB` lowercase), `normalize_label_list` (splits comma strings or string containers, preserves first-seen exact-case order), `sanitize_attachment_filename` (normalizes `\` -> `/`, strips directory components & ASCII control chars, rejects empty / `.` / `..`).
- **Features Catalog (`FEATURES_CATALOG`, all 20 slugs):** `issue-creation`, `paginated-listing`, `multi-field-filtering`, `full-text-search`, `multi-field-sorting`, `issue-detail-and-lookup`, `edit-and-workflow`, `relationships`, `labels-management`, `clone-archive-delete`, `bulk-operations`, `rich-text-and-images`, `rich-text-comments`, `activity-audit-log`, `export-and-import`, `features-discovery`, `background-server-management`, `attachments`, `cli-self-discovery-ladder`, `workspace-init-provenance`.

---

## 6. Interfaces, APIs, Routes, CLI & UI Surface

### 6.1 FastAPI REST API (`itrack_core/api.py`, 33 Route Paths / 32 Endpoints)
No authentication, CORS middleware, CSP header, or `X-Actor` header exists; actor/author identity is accepted per JSON body, multipart form field, or query parameter. `_resolve_comment_actors` pre-validates optional `author` and `actor` strings via `validate_optional_text` prior to any DB write on all comment mutation endpoints so invalid actor types cannot leave partial comment+status commits. `RequestValidationError` is remapped from HTTP `422` to HTTP `400`.

| Method & Path | Parameters (`Path` / `Query` / `Form` / `JSON`) | Success Response | Error Statuses |
|---|---|---|---|
| `GET /`, `GET /ui` | None | `200 OK` `text/html; charset=utf-8` (`render_spa_html()`) | `500` |
| `GET /api/health` | None | `200 OK`: `{"status": "ok", "data_dir": str, "pid": int, "version": str, "workspace_id": str, "provenance_verified": true}` | `409`, `500` |
| `GET /api/features` | None | `200 OK`: `{"features": list, "total": 20}` | `500` |
| `GET /api/meta` | None | `200 OK`: enums, labels, distinct milestones/assignees/reporters, workspace info | `500` |
| `POST /api/assets` | Multipart `file` (required), `alt: str = ""` | `201 Created`: `{"asset_id", "url", "original_filename", "mime_type", "size_bytes", "sha256", "alt"}` | `400` |
| `GET /api/assets/{asset_id}` | Path `asset_id` | `200 OK` `FileResponse` (`media_type=meta["mime_type"]`, `filename=meta["original_filename"]`) | `400`, `404` |
| `DELETE /api/assets/{asset_id}` | Path `asset_id` | `200 OK`: `{"deleted": true, "asset_id": str}` (orphan-only cleanup) | `400` |
| `GET /api/issues` | Query: `page=1`, `per_page=10`, `page_size`, `status`, `priority`, `issue_type` / `type`, `label`, `assignee`, `reporter`, `milestone`, `created_from`, `created_to`, `updated_from`, `updated_to`, `search` / `q`, `sort_by="number"`, `sort_order="asc"`, `include_archived=false`, `archived_only=false` | `200 OK`: `{"items", "issues", "total", "page", "per_page", "total_pages", "has_next", "has_prev", "first_page", "prev_page", "next_page", "last_page"}` | `400` |
| `POST /api/issues` | JSON: `summary`, `description`, `status`, `priority`, `issue_type`/`type`, `labels`, `assignee`, `reporter`, `milestone`, `due_date`, `relationships`, `actor` | `201 Created`: full issue detail object | `400`, `404`, `409` |
| `POST /api/issues/bulk` | JSON: `action` (`"update"` or `"delete"`), `issue_numbers` (list), `actor`, plus update modifiers (`status`, `priority`, `issue_type`/`type` — explicit `null` on any of those raises `400`, `assignee`, `unassign`, `add_labels`, `remove_labels`, `set_labels`) | `200 OK`: `{"action", "affected_count", "issue_numbers"}` | `400`, `404` |
| `GET /api/issues/{number}` | Path `number` (`N` or `#N`) | `200 OK`: full issue detail object | `400`, `404` |
| `GET /api/issues/{number}/context` | Path `number` | `200 OK`: `{"issue", "sync_points", "latest_sync_point", "latest_comment", "sync_point_count", "comment_count", "attachment_count", "relationship_count"}` | `400`, `404` |
| `PATCH /api/issues/{number}` | Path `number`. JSON: `summary`, `description`, `status`, `priority`, `issue_type`/`type` (non-null when present), `assignee`/`unassign`, `reporter`/`clear_reporter`, `milestone`/`clear_milestone`, `due_date`/`clear_due_date`, `set_labels`, `add_labels`, `remove_labels`, `actor` | `200 OK`: full updated issue detail object | `400`, `404` |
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
| `POST /api/issues/{number}/comments/sync` | Path `number`. JSON: `body` (optional if `comment_id` set), `comment_id`, `replace_latest`, `author`, `actor`, `status` | `200 OK` (if existing edited) or `201 Created` (if newly inserted): `[SYNC-POINT]` comment object | `400`, `404` |
| `GET /api/issues/{number}/comments/{comment_id}` | Path `number`, `comment_id` | `200 OK`: comment object | `400`, `404` |
| `PATCH /api/issues/{number}/comments/{comment_id}` | Path `number`, `comment_id`. JSON: `body` (optional if `status` provided; explicit `body: null` or `{}` rejected with `400`), `actor`, `author`, `status` | `200 OK`: updated comment object (`is_edited` preserved on status-only calls) | `400`, `404` |
| `POST /api/issues/{number}/comments/{comment_id}/append` | Path `number`, `comment_id`. JSON: `body`, `as_sync_point=false`, `actor`, `author`, `status` | `200 OK`: appended comment object | `400`, `404` |
| `DELETE /api/issues/{number}/comments/{comment_id}` | Path `number`, `comment_id` | `200 OK`: `{"deleted": true, "id": int, "issue_number": int}` | `400`, `404` |
| `GET /api/issues/{number}/attachments` | Path `number`. Query: `comment_id` | `200 OK`: `{"issue_number": int, "attachments": list}` | `400`, `404` |
| `POST /api/issues/{number}/attachments` | Path `number`. Multipart: `file`, `description=""`, `comment_id`, `actor` | `201 Created`: attachment metadata object | `400`, `404` |
| `GET /api/issues/{number}/attachments/{attachment_id}` | Path `number`, `attachment_id` | `200 OK`: attachment metadata object | `400`, `404` |
| `GET /api/issues/{number}/attachments/{attachment_id}/download` | Path `number`, `attachment_id` | `200 OK` `FileResponse` (`content_disposition_type="attachment"`, `filename=meta["filename"]`) | `400`, `404` |
| `DELETE /api/issues/{number}/attachments/{attachment_id}` | Path `number`, `attachment_id`. Query or optional JSON: `actor`, `comment_id` | `200 OK`: `{"deleted": true, "id": int, "issue_number": int, "asset_id": str, "filename": str}` | `400`, `404` |
| `GET /api/issues/{number}/history` | Path `number` | `200 OK`: `{"issue_number": int, "activity": list}` | `400`, `404` |
| `GET /api/labels` | None | `200 OK`: `{"labels": list}` | `500` |
| `POST /api/labels` | JSON: `name`, `color="#3b82f6"` | `201 Created`: label object | `400`, `409` |
| `PATCH /api/labels/{label_name:path}` | Path `label_name` (`:path` matches `/`). JSON: `new_name`, `color`, `actor` | `200 OK`: updated label object | `400`, `404`, `409` |
| `DELETE /api/labels/{label_name:path}` | Path `label_name` (`:path` matches `/`) | `200 OK`: `{"deleted": true, "name": str}` | `400`, `404` |
| `GET /api/export` | Query: `format="json"`, `issue`, plus all `/api/issues` filters/sorts | `200 OK` `Response` (`Content-Disposition: attachment; filename="itrack-export.<ext>"`, where `<ext>` is `json`, `csv`, or `md`) | `400`, `404` |
| `POST /api/import` | Raw UTF-8 JSON object/list or `{"data": <payload>, "actor": <str>}` | `201 Created`: `{"imported": true, "imported_count": int, "imported_numbers": list, "number_map": dict}` | `400` |

### 6.2 CLI Entrypoints & Command Reference (`itrack.py`, `itrack-server.py`, `scripts/build_release.py`)
- **Position-Independent Global Flags on `itrack.py` (prior to `--`):** `--data-dir <PATH>`, `--json`, `--actor <NAME>`, `-h`/`--help`. Empty `--data-dir` raises `ValidationError`. All argparse usage errors raise `ValidationError(code="usage_error")` (exit `1`, NOT argparse's default `2`).
- **Actor Precedence (`cli.py:1114-1121`):** `--actor <NAME>` -> `ITRACK_USER` -> `"anonymous"` (or `None` as `explicit_actor` on `create`, `todo add`, `clone`, `import`). On comments, `_resolve_comment_actor` strips whitespace from `--author` so blank values fall back to `actor`.
- **Exit Codes & Error Contract:** `0` = success; `1` = `ValidationError` / `ConflictError` / `ServerError`; `2` = `NotFoundError`. Errors always write `Error: <message>` to `stderr`, and when `--json` is passed write `{"ok": false, "error": "<code>", "message": "<msg>", "exit_code": <1|2>}` to `stdout`.

| Command / Entrypoint | Arguments & Option Flags (with Defaults) | Behavior & Validation Rules |
|---|---|---|
| `itrack.py` (0 args) | None | Prints `Run:\n    itrack.py --help` and exits `0` without disk access. |
| `itrack.py --help` / `-h` | `[--json]` (global flags only; no subcommand) | Human discovery router (`--options` for humans, `--self-learn` for agents); leading `-h`/`--help` before a subcommand rewrites to subcommand help. |
| `itrack.py --options` | `[--json]` (cannot combine with `--self-learn`, `--init`, `--help`, `-V`, or subcommand) | Prints 8-section manual or structured schema from `discovery.py`. |
| `itrack.py --self-learn` | `[--json]` (cannot combine with `--options`, `--init`, `--help`, `-V`, or subcommand) | Prints 9-section autonomous AI agent prompt or JSON (`rules` with 12 keys, `enums`, `command_groups`). |
| `itrack.py --init` | `[--data-dir <PATH>]`, `[--json]` (exclusive of discovery flags & subcommands; positional `init` is rejected) | Runs `init_workspace()`; creates/verifies `.itrack-marker.json` and SQLite `itrack_meta`. |
| `itrack.py -V` / `--version`, `features`, `help` | `[--json]` | Prints version (`1.1.3`), all 20 `FEATURES_CATALOG` items, or full parser overview. |
| `create` / `issue create` | `--summary <STR>` (req), `--description` or `--description-file` or `--description-stdin`, `--status` (`open`), `--priority` (`medium`), `--type` (`task`), `--label` (rep), `--labels <CSV>`, `--assignee`, `--reporter`, `--milestone`, `--due-date`, `--link <TYPE:N>` (rep), `--image` (rep), `--image-alt` (rep), `--image-url` (rep), `--attach` (rep) | Mandatory single-line summary and non-empty rich text or image; single description source; pre-validates readable non-empty files; rolls back orphan assets on failure. |
| `todo add` / `todo list` | Same as `create` / `list` except `--type` is absent (fixed to `todo`). | Convenience namespace for `'todo'` issue type. |
| `list` / `issue list` | `--page` (`1`), `--per-page`/`--page-size` (`10`), `--status` (rep/CSV), `--priority` (rep/CSV), `--type` (rep/CSV), `--label` (rep/CSV), `--assignee`, `--reporter`, `--milestone`, `--created-from`, `--created-to`, `--updated-from`, `--updated-to`, `--search`, `--sort-by` (`number`), `--sort-order` (`asc`), `--include-archived`, `--archived-only` | Supports multi-value filtering, date bounds, hybrid FTS5/LIKE search, sorting, and archive modes. |
| `search <QUERY>`, `find [<QUERY>]` | Shared list filter flags; `find` also accepts `--search <QUERY>` (exclusive with positional `<QUERY>`). | Full-text search (`search` requires `<QUERY>`; `find` makes it optional). |
| `show` / `view`, `context` (+ `issue` aliases) | `<N>` (`N` or `#N`) | Displays full issue (`show`) or issue + `[SYNC-POINT]` summary (`context`). |
| `edit` / `issue edit <N>` | Field update flags plus `--unassign`, `--clear-reporter`, `--clear-milestone`, `--clear-due-date`, `--set-labels`, `--clear-labels`, `--add-label`, `--remove-label`, `--image`, `--image-alt`, `--image-url`, `--attach`, `--remove-attachment` | Rejects contradictory set+clear flag pairs; deduplicates repeated `--remove-attachment` IDs via `_parse_unique_attachment_ids` and pre-verifies existence; appends new inline images when no description flag is given; orphan-asset rollback on error. |
| `status <N> <S>`, `type <N> <T>`, `close <N>`, `reopen <N>`, `clone <N> [--summary]`, `archive <N>`, `restore`/`unarchive <N>`, `delete <N> --yes` | Positionals `<N>` (and enum target); `delete` requires `--yes`/`-y`. | Workflow transitions, cloning, archiving, and permanent deletion with orphan asset cleanup. |
| `comment` (`add`, `list`, `show`, `edit`, `append`, `sync`, `delete`) | `add`: body source / image / `--attach` / `--author` / `--sync-point` / `--status`. `edit`: adds `--remove-attachment`, `--append`. `append`: shares append logic without `--remove-attachment`. `sync <N>`: `[--comment-id <ID> or --replace-latest]`, `--status`, body/media/`--attach`/`--remove-attachment`. `delete`: requires `--yes`/`-y`. | Requires at least one mutation on `edit`/`append`; deduplicates and pre-validates comment attachment removals; `_resolve_comment_actor` falls back blank `--author` to resolved actor; rolls back newly saved assets on any failure. |
| `attachment` (`add`, `list`, `download`, `remove`) | `add <N> <FILE> [--description] [--comment-id]`; `list <N> [--comment-id]`; `download <N> <ATT_ID> [--output]`; `remove <N> <ATT_ID> [--yes]` | Rejects empty `0`-byte files and invalid output directories (`--yes` is optional on `attachment remove`). |
| `link`, `label`, `bulk`, `history` | `link add <N> <TYPE> <TARGET>`; `link list <N>`; `link remove <N> [<REL_ID>] [--type --target]`; `label list`; `label create <NAME> [--color #3b82f6]`; `label rename <OLD> <NEW> [--color]`; `label delete <NAME> --yes`; `bulk update <N1> [<N2>]`; `bulk delete <N1> [<N2>] --yes`; `history <N>` | `label delete` and `bulk delete` require `--yes`/`-y`; bulk operations are single-transaction across all target issue numbers. |
| `export`, `import` | `export [--format json/csv/markdown] [--output] [--issue <N>] [--exclude-archived / --include-archived / --archived-only] [filters]`; `import [<PATH> or --stdin]` | `export` normalizes `--format` case-insensitively via `validate_enum(args.fmt, VALID_EXPORT_FORMATS, "format")` before checking JSON wrapping and includes archived by default unless excluded; `import` rejects providing both or neither of `<PATH>` and `--stdin`. |
| `server` (`start`, `stop`, `status`, `restart`), `start`, `stop`, `ui`, `serve` | `server start`/`start`: `--host 127.0.0.1`, `--port 8000`, `--timeout 15.0`, `--open-browser`, `--foreground`. `stop`: `--timeout 5.0`, `--force`. `restart`: `--host`, `--port`, `--timeout 15.0`, `--stop-timeout 5.0`, `--open-browser`. `ui`/`serve`: foreground default or `-d`/`--detach`/`--background`. | Foreground mode validates `multipart` + `uvicorn` + `fastapi`; detached mode delegates to `itrack_core/server_ctl.py`. |
| `itrack-server.py` | `--data-dir <PATH>`, `--host 127.0.0.1`, `--port 8000`, `-V`/`--version` | Validates `multipart`, `uvicorn`, `fastapi`, rejects empty/whitespace `--data-dir` (`ValidationError`, exit `1`), validates host/port/data_dir, then runs `uvicorn.run`. |
| `scripts/build_release.py` | `--output-dir ./dist`, `--no-verify`, `--publish`, `--repo ddastoor/itrack`, `--copy-to <PATH>` | Builds sourceless `.egg` + release zip, runs E2E zip verification, and publishes/edits GitHub Release via `gh`. |

### 6.3 Embedded Zero-CDN Web UI SPA (`itrack_core/ui.py`)
`render_spa_html()` returns a self-contained HTML5/CSS3/ES2020 single-page document with zero external network assets:
- **Sticky Header (`app-header`):** Navigation (`nav-issues`, `nav-labels`, `nav-export-import`, `nav-features`), issue jump (`issue-jump-input`, `btn-issue-jump`), and creators (`btn-new-todo`, `btn-new-issue`).
- **List View (`#list-view`):** Search (`search-input`, `btn-search-submit`, `btn-search-clear`), 12 filter controls (`filter-status`, `filter-priority`, `filter-type`, `filter-label`, `filter-assignee`, `filter-reporter`, `filter-milestone`, `filter-created-from`, `filter-created-to`, `filter-updated-from`, `filter-updated-to`, `filter-archived` with `exclude`/`include`/`only`), sort controls (`sort-by-select`, `sort-order-select`), dynamic `bulk-actions-bar` (update fields/labels + bulk delete), issues table (`issue-row-<N>`, per-cell `data-testid`s), and 5/10/20/50/100 `pagination-bar`.
- **Detail View (`#detail-view` / `issue-detail-view`):** Quick status/type `<select>`s (`detail-status-select`, `detail-type-select`), Close/Reopen/Edit/Clone/Archive/Restore/Delete buttons, metadata grid & inline label chips, inline `edit-issue-form` (kept synchronized via `pruneStaleMarkedAttachments(issue)` + `syncOpenEditForm(issue)` on same-issue reloads and label chip removals without clobbering unsaved text, plus incremental removal from `editMarkedRemoveAttachmentIds` / `editCommentMarkedRemoveIds` and post-`PATCH` state refresh on partial attachment failures), amber `detail-sync-point-banner` showing the latest `[SYNC-POINT]` comment, `detail-description`, `issue-attachments-section` with image thumbnails & multi-file upload, `relationships-list` linker, chronological comments with inline `edit-comment-box-<id>` (including `edit-comment-sync-checkbox-<id>`, draft preservation across same-issue reloads, and `discardUploads()` cleanup if `btn-delete-comment-<id>` deletes a comment currently open for editing), new comment composer with `btn-insert-sync-template` & `comment-sync-point-checkbox`, and `activity-history-list`.
- **5 Modal Dialogs:** `create-issue-modal` (`clearCreateDraftAttachments()` resets `stagedCreateAttachments` and file input on `btn-create-cancel`), `labels-manager` (create/rename/live color-picker recolor via `label-color-input-<name>`/delete with `filter-label` sync), `export-import-panel` (scoped export + file/paste import synchronized via `pendingImportFileRead` promise and direct `file.text()` fallback on `btn-import-submit`), `features-view` (`/api/features` + `/api/health` workspace provenance header), and `confirm-delete-modal` (used on issue/bulk/label deletes).
- **Custom WYSIWYG Editor (`createRichEditor`):** Supports `bold`, `italic`, `underline`, `strike`, inline `code` (inserts `\u200b` exit sentinel cleanly stripped by `normalizeWysiwygHtml()`), `pre`/`code` blocks, headings (`h1`–`h3`), `blockquote`, `ul`, `ol`, link popover, image popover (immediate upload to `POST /api/assets` tracked in `uploadedAssetIds`, data-URI/URL insertion), clipboard `text/html` paste sanitization, raw HTML source toggle, `Enter` line-break blocking on single-line summary textareas (`bindSingleLineGuard`), and automatic `DELETE /api/assets/<id>` cleanup via `commitUploads` / `discardUploads`.

### 6.4 Public Python Package Surface (`itrack_core/__init__.py`)
`itrack_core.__all__` exports **59 symbols**:
- **`models` (27):** `VERSION`, `ITrackError`, `ValidationError`, `ConflictError`, `NotFoundError`, `ServerError`, `VALID_STATUSES`, `DEFAULT_STATUS`, `STATUS_SORT_RANK`, `VALID_PRIORITIES`, `DEFAULT_PRIORITY`, `PRIORITY_SORT_RANK`, `VALID_ISSUE_TYPES`, `DEFAULT_ISSUE_TYPE`, `SYNC_POINT_MARKER`, `VALID_RELATIONSHIP_TYPES`, `INVERSE_RELATIONSHIP_MAP`, `VALID_SORT_FIELDS`, `SORT_FIELD_ALIASES`, `VALID_SORT_ORDERS`, `VALID_EXPORT_FORMATS`, `VALID_ATTACHMENT_SCOPES`, `FEATURES_CATALOG`, `parse_issue_number`, `validate_summary`, `validate_iso_date`, `sanitize_attachment_filename`.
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
- Issues move freely across all 5 canonical statuses (`open`, `in_progress`, `blocked`, `resolved`, `closed`) via `update_issue()`, `close_issue()`, `reopen_issue()`, `bulk_update()`, `comment add/edit/append/sync` (`status` transition), or Web UI `detail-status-select` / buttons.
- **`closed_at` Invariant (`update_issue`, `close_issue`, `reopen_issue`):**
  - Transitioning into `"closed"` from any non-closed state sets `closed_at = utc_now_iso()`. Updating fields while already `"closed"` preserves the existing non-null `closed_at`.
  - Transitioning out of `"closed"` into `"open"`, `"in_progress"`, `"blocked"`, or `"resolved"` sets `closed_at = NULL`.
- **Orthogonal `archived` State:** `archive_issue()` (`archived = 1`) and `restore_issue()` (`archived = 0`) toggle archive visibility orthogonally without changing `status` or `closed_at`. Default `list_issues()` excludes archived items (`archived = 0`); `export_issues()` includes them unless excluded.

```mermaid
stateDiagram-v2
    [*] --> open : "create_issue / todo add / clone_issue"
    open --> in_progress : "Agent starts or resumes work (status in_progress)"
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
1. **Input Detection (`_looks_like_full_html` & Stdlib Fallback):** Inputs whose left-trimmed text starts with `<p>`, `<p `, `<div>`, `<div `, `<h1`–`<h6`, `<ul>`, `<ul `, `<ol>`, `<ol `, `<blockquote>`, `<blockquote `, `<pre>`, `<pre `, `<hr`, `<img `, `<img>`, or `<br` bypass Markdown conversion and flow straight into `sanitize_rich_html()`. All other text first renders through `_MD_ENGINE` (`MarkdownIt("commonmark", {"html": True, "breaks": True}).enable("strikethrough").disable(["code", "reference"])`) or the pure-stdlib `_fallback_markdown_to_html()` when `markdown_it` is uninstalled. Disabling `reference` prevents CommonMark from folding `[SYNC-POINT]: <token>` lines into link reference definitions, disabling `code` prevents 4-space indented text from turning into code blocks unexpectedly, and `_fallback_markdown_to_html()` checks `^#{1,6}\s+.+$` consistently so non-heading `#` lines (`#1`, `#tag`, `##`, `#######`) parse as paragraphs without infinite looping.
2. **Allowlist Sanitization (`_SanitizingHTMLParser`):**
   - `ALLOWED_TAGS` (27): `p`, `br`, `hr`, `div`, `span`, `strong`, `b`, `em`, `i`, `u`, `s`, `del`, `strike`, `code`, `pre`, `h1`–`h6`, `blockquote`, `ul`, `ol`, `li`, `a`, `img`.
   - `_CANONICAL_TAG_MAP`: normalizes `b -> strong`, `i -> em`, `strike -> s`, `del -> s` on opening, self-closing, and closing tags.
   - `_DROP_CONTENT_TAGS` (`script`, `style`, `iframe`, `object`, `svg`, `math`, `noscript`, `template`) drops the element and its entire nested subtree; `_HTML_VOID_TAGS` (including `embed`, `img`, `br`, `hr`, `input`, `link`, `meta`) prevents void children inside dropped blocks from corrupting `_drop_stack`. Unrecognized tags outside `_DROP_CONTENT_TAGS` strip only their markup while escaping text nodes (`html.escape(data, quote=False)`).
3. **Mandatory Rich-Text & Image Extraction (`validate_mandatory_rich_text`, `extract_visible_text_and_images`):**
   - Normalizes `\xa0` to space and strips `\u200b` zero-width spaces so whitespace-only HTML, empty tags, or `<script>`-only payloads fail validation cleanly (`ValidationError`).
   - Images matching anchored `_ASSET_PATH_RE` (`^/api/assets/([A-Za-z0-9._-]+)$`) classify as `kind="asset"` with `asset_id` extracted from URL; `data:image/*` classifies as `kind="data_uri"` (`asset_id = None`); HTTP(S) and external URLs (even if ending in `/api/assets/<id>` or carrying spoofed `data-asset-id`) classify as `kind="url"` with `asset_id = None`. Both visible text and non-empty `img[alt]` contribute to `search_text`.
4. **CLI Plain-Text Rendering (`render_rich_html_for_cli`):** Converts headings (`#`), formatting markers (`**`, `*`, `__`, `~~`), fenced code blocks, indented/multi-paragraph blockquotes (`> `, using `_bq_after_br` and structural newline filtering so CommonMark blockquotes do not emit spurious blank `>` prefix lines), nested `<ul>`/`<ol>` lists, `text <href>` links, and `[Image: alt (src)]` markers into ANSI-free text.

### 7.3 Hybrid FTS5 Search, Sorting & Pagination Algorithm (`IssueStore.list_issues`)
- **Pagination Validation:** Enforces `page >= 1`, `1 <= per_page <= 500`, and `not (include_archived and archived_only)`. Clamps requested `page` above `total_pages` to `total_pages = max(1, ceil(total / per_page))` so stale out-of-range page numbers return the final page cleanly.
- **Multi-Field Filters:** Supports `IN (<values>)` multi-value sets for `status`, `priority`, and `issue_type`; universal **AND** containment (`COUNT(DISTINCT label_name) = N`) across `labels`; exact match on `assignee`, `reporter`, and `milestone`; UTC ISO bounds on `created_at` and `updated_at`; and archive scoping (`0`, `1`, or unrestricted).
- **Hybrid Search:** For a non-empty `search` query:
  1. Extracts `#N` / positive integer numbers (capped by `MAX_SQLITE_INT`) for direct `i.number = ?` lookup.
  2. Builds an FTS5 prefix expression joining `\w+` tokens (`'"tok1"* "tok2"*'`) against `issues_fts` (which indexes `number_text`, `summary`, `description_text`, `comments_text`, `attachments_text`).
  3. Combines FTS5 match `OR` per-word escaped `LIKE <pattern> ESCAPE '\'` across `summary`, `description_text`, comment bodies, attachment filenames/descriptions, and inline image `original_filename`s.
  4. When `is_pure_word` (`re.fullmatch(r"[^\W_]+", w)`) is false—covering tokens with `_` (such as `alpha_beta`), `#` prefixes (such as `#1`), or punctuation—adds an explicit `AND` substring / `i.number = ?` filter so SQLite FTS5 `unicode61` splitting or prefix matching never causes false positives (`#1` matching `#10`, or `alpha_beta` matching `alpha beta`).
- **Deterministic Tie-Breaking Sort:** Orders by requested column (`number`, `created_at`, `updated_at`, `priority` via `CASE` `1..4`, `status` via `CASE` `1..5`, or `(LOWER(summary), summary)`) with secondary `i.number ASC` tie-breaker on all non-`number` fields.

### 7.4 Bidirectional Relationships & Global Labels
- **Relationships (`add_relationship`, `remove_relationship`, `list_relationships`):** Stored once in `issue_relationships(source_number, relation_type, target_number)` using `VALID_RELATIONSHIP_TYPES` (`blocks`, `blocked_by`, `relates_to`, `duplicates`). `list_relationships` merges outbound edges and inbound edges mapped through `INVERSE_RELATIONSHIP_MAP` (mapping `"duplicates"` inbound to `"duplicated_by"`). `add_relationship` rejects self-links, exact duplicates, and inverse-equivalent duplicates (`ConflictError`) while writing `"relationship_added"` activity entries on both issues. `remove_relationship` accepts either `relationship_id` or `(relation_type, target_number)` (including `"duplicated_by"`).
- **Labels (`create_label`, `rename_label`, `delete_label`, `list_labels`):** Exact-case primary key `labels.name` with default color `#3b82f6` (`_HEX_COLOR_RE` normalized lowercase `#rrggbb` / `#rgb`). Renaming leverages `ON UPDATE CASCADE` on `issue_labels` and appends `"label_renamed"` activity logs to attached issues.

### 7.5 Comments, `[SYNC-POINT]` Handoffs & AI Agent Status-Lifecycle Protocol
- **`append_comment(issue_number, comment_id, body, *, actor=None, mark_edited=True, as_sync_point=False)`:** Sanitizes appended Markdown/HTML, concatenates onto `existing["body"]`, optionally prepends `<p><strong>[SYNC-POINT]</strong></p>\n` when `as_sync_point=True` and `"[sync-point]"` is absent from both existing and appended text, validates concatenated HTML with `allow_markdown=False`, updates FTS5, and cleans up orphaned assets.
- **`sync_comment(issue_number, body=None, *, comment_id=None, replace_latest=False, author=None)`:** Rejects combining `comment_id` + `replace_latest`, and rejects omitting both `body` and `comment_id`. When `body is None` and `comment_id` is provided, promotes that existing comment to `[SYNC-POINT]` in-place (`mark_edited=True`). When `replace_latest=True`, locates the latest comment on the issue whose lowercase `body_text` matches `'%[sync-point]%'`, editing it in place or creating a new `[SYNC-POINT]` comment if none exists.
- **`get_issue_context(number)`:** Returns the full `issue` dict alongside extracted `sync_points`, `latest_sync_point`, `latest_comment`, `sync_point_count`, `comment_count`, `attachment_count`, and `relationship_count`.
- **AI Agent Self-Learn Protocol (`discovery.py` + `INSTALLATION-INSTRUCTIONS.md`):** Instructs AI agents to:
  1. Check existing issues first (`find`, `list`, `todo list`) and **first update the issue tracker status lifecycle** — creating new change issues in `open` (`bug | feature | task | improvement | todo`) and immediately transitioning to `in_progress` (`status <N> in_progress` or `--status in_progress`) when starting or continuing work.
  2. Maintain progress concisely via comments, logs/screenshots/attachments, and ticket status lifecycle transitions (`open`, `in_progress`, `blocked`, `resolved`, `closed`) while respecting space constraints.
  3. Keep `[SYNC-POINT]` handoff comments current for cross-agent resumption and **never modify iTrack source code or `.egg` files**.

### 7.6 Workspace Provenance Verification & Atomic Export/Import
- **Provenance Verification (`verify_itrack_directory`, `_inspect_sqlite_provenance`, `ensure_itrack_directory`, `init_workspace`):**
  - `_inspect_sqlite_provenance` retries up to 10 times (`20ms` sleep) opening SQLite in read-only mode (`<file_uri>?mode=ro`), accepting databases with `itrack_meta.app == "itrack"` or legacy `(counters, issues, issues_fts)` schema.
  - `verify_itrack_directory` validates `.itrack-marker.json` schema (`app`, `marker`, integer `schema_version >= 1`, `workspace_id`, `created_at`), checks `itrack.db` if non-empty, or rejects any unexpected entry outside `ITRACK_KNOWN_DATA_DIR_ENTRIES` (`ConflictError(code="foreign_directory")`) before writing any file. Invalid `server.json` fails closed as `foreign_directory`.
  - `ensure_itrack_directory` atomically writes `.itrack-marker.json.tmp.<pid>.<hex>`, `fsync()`s, and publishes via `os.link()`.
- **Export & Atomic Import (`exporter.py` + `IssueStore.import_issues_bundle`):**
  - `export_issues`: supports `"json"` (version `1` bundle with inline base64 `assets` and used/all `labels`), 23-column `"csv"` (`number`, `display_id`, `summary`, `status`, `priority`, `issue_type`, `labels`, `assignee`, `reporter`, `milestone`, `due_date`, `archived`, `cloned_from`, `comment_count`, `attachment_count`, `created_at`, `updated_at`, `closed_at`, `description_text`, `description_html`, `comments_json`, `attachments_json`, `relationships_json`), and `"markdown"`.
  - `import_issues_json`: pre-validates JSON structure, strict `base64.b64decode(raw_b64, validate=True)`, non-empty assets, integer IDs, and relationship types before calling `store.import_issues_bundle()` inside a single `BEGIN IMMEDIATE` through `COMMIT` transaction. Uses `_ASSET_URL_RE` (`(?<![A-Za-z0-9._:/-])/api/assets/([A-Za-z0-9._-]+)`) so external URLs ending in `/api/assets/<id>` never bundle or rewrite local workspace assets. Rewrites `data-asset-id` (single or double quotes) and local `/api/assets/<id>` URLs across descriptions and comments, allocates fresh sequential `#N` IDs, deduplicates comment attachments across issue/comment lists, runs a two-pass `cloned_from` remap (`pending_cloned_from`), restores normalized UTC timestamps and activity events verbatim, deduplicates outbound relationships, and unlinks newly written asset files on `ROLLBACK`.

### 7.7 Background Server Control (`itrack_core/server_ctl.py`)
- `_validate_host()` rejects non-strings, whitespace, `/` characters, and invalid IPv6 literals, stripping outer `[` `]` from bracketed IPv6 hosts (`[::1]` -> `::1`).
- `_validate_port()` accepts `0..65535`; `_allocate_free_port()` probes `AF_INET` / `AF_INET6` port `0` when `port == 0`; `_format_url()` formats IPv6 hosts in brackets (`http://[::1]:<port>`) and maps wildcard bind hosts (`0.0.0.0` -> `127.0.0.1`, `::` -> `::1`).
- `start_server()` calls `ensure_itrack_directory()` before acquiring `server.lock` (`fcntl.flock`), rejects duplicate running instances (`server_already_running`), spawns detached `itrack-server.py` (`start_new_session=True`, `close_fds=True`, `PYTHONDONTWRITEBYTECODE=1`, `PYTHONUNBUFFERED=1`, `ITRACK_DATA_DIR`), polls `/api/health` bypassing proxies until HTTP `200` with matching `status=="ok"`, `data_dir`, and `pid`, then writes `server.pid` + `server.json` atomically.
- `stop_server()` sends `SIGTERM` (or `SIGKILL` immediately on `--force`), polls `/proc/<pid>/stat` (treating `Z`/`X`/`x` states as dead) and `os.kill(pid, 0)` up to `timeout` (default `5.0s`), escalates to `SIGKILL` (additional `2.0s` wait), and removes stale `server.pid` + `server.json`.

---

## 8. Authentication, Authorization & Security Controls

### 8.1 Local Loopback Trust Model (No HTTP Auth or Multi-Tenant RBAC)
- **Authentication / Authorization / TLS:** Not implemented (`itrack_core/api.py` and `itrack-server.py` have zero login flows, JWT/OAuth/session cookies, API keys, RBAC checks, CSRF tokens, CORS middleware, CSP response headers, rate limiters, or TLS termination). Access is secured by default local loopback binding (`127.0.0.1`). Binding public interfaces (`--host 0.0.0.0` or `::`) exposes unauthenticated HTTP endpoints directly on the network interface.
- **Actor Attribution:** `--actor`, `ITRACK_USER`, or JSON/form/query `actor` / `author` fields are trust-based self-reported audit identities (`"anonymous"` default).

### 8.2 XSS, HTML, URL & MIME Sanitization
- **Server-Side (`itrack_core/richtext.py`):** Dual CommonMark (`validateLink`) + HTML parser (`ALLOWED_TAGS`) sanitization blocks `on*` event attributes, `style`, `srcdoc`, `formaction`, dropped subtree tags (`_DROP_CONTENT_TAGS`), `<a href>` schemes outside `http://` / `https://` / `mailto:` (stripping ASCII control chars `\x00-\x1f\x7f` and `\x00-\x20` before scheme prefix checks), adds `rel="noopener noreferrer"` on `target="_blank"` anchors with valid `href`, and restricts `<img src>` to `http://`, `https://`, `/api/assets/<asset_id>`, and base64 `data:image/(png|jpeg|jpg|gif|webp|bmp|svg+xml)`.
- **Client-Side (`itrack_core/ui.py`):** DOM-node `sanitizeClientNode()` mirrors server allowlists (plus dropping `form`), enforces `isSafeClientHref()` and `isSafeClientImgSrc()`, escapes dynamic HTML renders via `escapeHtml()`, and sanitizes clipboard `text/html` paste events.

### 8.3 Attachment, Path-Traversal, Database & Directory Controls
- **Path Traversal & File Downloads:** `sanitize_attachment_filename()` normalizes separators, takes `Path.name`, strips ASCII control chars, and rejects empty / `.` / `..`. Stored asset IDs are UUID hex + validated `.ext` (`_ASSET_ID_SAFE_RE`: `^[A-Za-z0-9._-]+$`). Issue attachment downloads (`GET /api/issues/{number}/attachments/{attachment_id}/download`) enforce `content_disposition_type="attachment"`. Note: `GET /api/assets/{asset_id}` serves stored `image/*` files (including `image/svg+xml` if uploaded) directly with `FileResponse(path, media_type=mime, filename=orig_name)` without a custom `Content-Security-Policy` header or forced attachment disposition.
- **SQL Injection Prevention:** Every dynamic SQL query in `itrack_core/storage.py` binds parameters via `?` placeholders; `LIKE` patterns escape `\`, `%`, `_` via `_escape_like()` with `ESCAPE '\'`.
- **JSON Encoding Guard (`api.py:_decode_json_bytes`):** Rejects invalid UTF-8 bytes, malformed JSON syntax, and lone UTF-16 surrogates (`\uD800`–`\uDFFF` re-encode check) with HTTP `400`.
- **Foreign Directory Protection:** `verify_itrack_directory()` rejects unrelated non-empty target directories with `ConflictError` before writing `.itrack-marker.json`, `itrack.db`, `assets/`, or `server.lock`.

---

## 9. External Integrations & Third-Party Services

**Not Applicable — Strict Air-Gapped / Zero-Cloud Runtime:** iTrack makes zero outbound calls to external SaaS APIs, databases, cloud storage buckets, email/SMS gateways, LLM APIs, telemetry collectors, webhooks, or public CDNs at runtime (`ui.py` embeds all CSS and JavaScript inline).
- **Proxy Isolation:** `itrack_core/server_ctl.py` and `scripts/build_release.py` explicitly disable environment proxy interception (`httpx.Client(trust_env=False)` and `urllib.request.ProxyHandler({})`) when probing `http://127.0.0.1:<port>/api/health` or `/api/issues`.
- **Optional Local Browser Launch:** Passing `--open-browser` to `itrack.py ui` or `server start|restart` invokes stdlib `webbrowser.open(url)` against the OS default browser.
- **Maintainer Release Publishing Only:** `scripts/build_release.py --publish --repo ddastoor/itrack` invokes the external `gh` CLI (`gh release view|create|upload|edit`) to publish GitHub Releases; `itrack.py` and `itrack-server.py` never shell out to `gh`.

---

## 10. Configuration, Environment Variables & Feature Flags

**Feature Flags:** None exist in the codebase (`FEATURES_CATALOG` is a static capability metadata tuple, not a toggle system).

### 10.1 Active Runtime Environment Variables & `.env.example` Drift Reconciliation
*(iTrack reads process environment variables directly via `os.environ`; `python-dotenv` is not used, and no `.env` file loader exists.)*

| Name | Source / Locations Read (`path:line`) | Type | Required | Default Value | Exact Runtime Effect |
|---|---|---|---|---|---|
| `ITRACK_DATA_DIR` | Read: `itrack_core/storage.py:158` (`resolve_data_dir`); Set on daemon child: `itrack_core/server_ctl.py:485` | Path string | No | `./itrack-issues` (in CWD) | Overrides backing workspace directory when CLI `--data-dir` is omitted. |
| `ITRACK_USER` | Read: `itrack_core/cli.py:1115` (`run_cli`) | String | No | `"anonymous"` | Fallback actor/reporter/author identity on CLI mutations when `--actor` is omitted or blank. Not read by `itrack-server.py` or `api.py`. |
| `ITRACK_SERVER_SCRIPT` | Read: `itrack_core/server_ctl.py:323` (`_resolve_server_script`) | File path | No | `<DEFAULT_REPO_ROOT>/itrack-server.py` | Overrides server script launched by `start_server()` / `restart_server()`; raises `ServerError(code="server_script_missing")` if missing. |
| `PYTHONDONTWRITEBYTECODE` | Set on daemon child: `itrack_core/server_ctl.py:483`; Active test harnesses | Flag string (`"1"`) | No | `"1"` on daemon child | Prevents CPython from writing `__pycache__/` or `.pyc` files on disk. |
| `PYTHONUNBUFFERED` | Set on daemon child: `itrack_core/server_ctl.py:484` | Flag string (`"1"`) | No | `"1"` on daemon child | Forces unbuffered `stdout`/`stderr` streaming from detached `itrack-server.py` into `server.log`. |
| `BROWSER` | CPython `webbrowser.open()` called by `itrack_core/cli.py:927, 1183, 1202, 1238` | Executable | No | OS default browser | Selects browser when `--open-browser` is passed to `ui`, `server start`, or `server restart`. |
| `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY` | Explicitly bypassed at `server_ctl.py:279, 285` and `build_release.py:282` | URL string | No | Ignored | Bypassed via `trust_env=False` / `ProxyHandler({})` on all local `/api/health` HTTP checks. |

**Retained Legacy Variables in `.env.example` (Unused in `v1.1.3` Runtime):** `.env.example` (from `v2.0.0`) documents `ITRACK_ROOT`, `ITRACK_AGENT`, `ITRACK_SURFACE_LOG`, `NO_COLOR`, `COLUMNS`, and `TERM`, none of which are read by `itrack.py`, `itrack-server.py`, or `itrack_core/`, and omits `ITRACK_DATA_DIR`.

### 10.2 Runtime CLI & Server Config Options (`itrack_core/models.py`, `itrack_core/server_ctl.py`)
- Server defaults: `DEFAULT_SERVER_HOST = "127.0.0.1"`, `DEFAULT_SERVER_PORT = 8000`, `DEFAULT_START_TIMEOUT = 15.0`s, `DEFAULT_STOP_TIMEOUT = 5.0`s.
- Storage/UI defaults: `DEFAULT_DATA_DIR_NAME = "itrack-issues"`, `DEFAULT_STATUS = "open"`, `DEFAULT_PRIORITY = "medium"`, `DEFAULT_ISSUE_TYPE = "task"`, `per_page = 10` (bounds `1..500`), `sort_by = "number"`, `sort_order = "asc"`, default label color `#3b82f6`.

---

## 11. Error Handling, Resilience & Observability

### 11.1 Domain Error Hierarchy & Protocol Mapping (`itrack_core/models.py`, `cli.py`, `api.py`)
| Exception Class | Default `code` & Alternate Error Codes | CLI `exit_code` | HTTP Status |
|---|---|---|---|
| `ITrackError` (base) | `"itrack_error"` | `1` (configurable) | `400` (configurable) |
| `ValidationError` | `"validation_error"`, `"usage_error"` (argparse errors), `"invalid_data_dir"` | `1` | `400` (includes `RequestValidationError` override) |
| `ConflictError` | `"conflict_error"`, `"foreign_directory"`, `"invalid_provenance"`, `"server_already_running"` | `1` | `409` |
| `NotFoundError` | `"not_found"` | `2` | `404` |
| `ServerError` | `"server_error"`, `"missing_server_dependencies"`, `"server_script_missing"`, `"server_start_failed"`, `"server_start_timeout"`, `"server_stop_failed"`, `"permission_denied"` | `1` | `500` |

- **CLI Error Envelope (`--json`):** Always prints `Error: <message>` to `stderr` and `{"ok": false, "error": "<code>", "message": "<msg>", "exit_code": <1|2>}` to `stdout`.
- **REST API Error Envelope (`api.py`):** Returns `{"error": "<code>", "message": "<msg>", "detail": "<msg>"}`. Unhandled exceptions outside `ITrackError` fall through to Starlette's `500` handler.

### 11.2 Transaction Resilience & Orphan Asset Cleanup
- Every mutating `IssueStore` operation runs inside explicit `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK` blocks under `threading.RLock`, writing asset bytes strictly inside the lock and transaction `try` block and removing newly written `assets/<id>` files immediately if lock acquisition, SQL execution, or transaction commit fails (`save_asset`, `add_attachment`, `import_issues_bundle`).
- Both `cli.py` (`create`, `edit`, `comment add`, `comment edit`, `comment append`, `comment sync`) and `ui.py` (`uploadedAssetIds` -> `commitUploads`/`discardUploads` calling `DELETE /api/assets/{asset_id}`) track pre-uploaded inline images and purge unreferenced blobs when an operation fails or is canceled.

### 11.3 Observability & Health Readiness
- **Per-Issue Audit Trail (`activity_log`):** Records `issue_created`, `issue_updated`, `issue_closed`, `issue_reopened`, `issue_cloned`, `issue_archived`, `issue_restored`, `relationship_added`, `relationship_removed`, `label_renamed`, `label_deleted`, `bulk_updated`, `attachment_added`, `attachment_removed`, `comment_added`, `comment_edited`, `comment_deleted` with actor, summary, UTC timestamp, and field diffs.
- **Health Readiness Probe (`GET /api/health`):** Calls `store.provenance_info()` on every request and returns `{"status": "ok", "data_dir": str, "pid": os.getpid(), "version": VERSION, "workspace_id": str, "provenance_verified": true}` (`409` if workspace marker/provenance was tampered with on disk).
- **Daemon Logs (`<data_dir>/server.log`):** Captures background server stdout/stderr unbuffered; `start_server` includes the trailing `2000` characters (`_read_log_tail`) in startup failure/timeout messages.

---

## 12. Build, Tooling, Testing & CI/CD Pipeline

### 12.1 Release Build & Bundle Verification (`scripts/build_release.py`)
Running `/home/dastoor/.venvs/itrack/bin/python scripts/build_release.py` executes:
1. Reads `VERSION` from `itrack_core/models.py` (`"1.1.3"`).
2. Compiles all 10 `itrack_core/*.py` files into sourceless `.pyc` bytecode with fixed header timestamp `FIXED_PYC_MTIME = 1732838400` and fixed ZIP timestamp `FIXED_ZIP_DATE_TIME = (2026, 11, 29, 0, 0, 0)` inside `itrack_core-1.1.3-py3.12.egg` (writing `EGG-INFO/PKG-INFO` with `Requires-Python: ==3.12.*`, `top_level.txt`, `zip-safe`, `SOURCES.txt`).
3. Packages `dist/itrack-v1.1.3.zip` containing strictly 5 entries: `itrack/INSTALLATION-INSTRUCTIONS.md`, `itrack/itrack.py`, `itrack/itrack-server.py`, `itrack/itrack-requirements.txt`, and `itrack/itrack_core-1.1.3-py3.12.egg` (`AGENTS.md` and `.agents/` are never bundled).
4. Runs `verify_release_bundle()`: verifies zero `.py` files under `itrack_core/` inside both outer ZIP and inner `.egg`, tests `zipimport`, runs isolated CLI discovery/CRUD using both venv Python and stdlib `/usr/bin/python3 -s -B`, and (when `fastapi`, `multipart`, `uvicorn` are installed) boots `server start --port 0`, verifies `GET /api/issues`, and stops cleanly.
5. Passing `--publish --repo ddastoor/itrack` creates or updates the GitHub Release via `gh release`.

### 12.2 CI/CD Pipelines & Project-Local Agent Automation
- **Cloud CI/CD & Containers:** **Not Applicable** — zero `.github/workflows/`, `.gitlab-ci.yml`, `Makefile`, `pyproject.toml`, `setup.py`, `Dockerfile`, or `.gitignore` files exist in the repository. Verification and release publishing are executed locally by the developer or agent.
- **Repository-Scoped Agent Rules (`AGENTS.md`, `.agents/rules/auto-commit-push-release.md`):** Instruct Antigravity sessions working in `/home/dastoor/Projects/itrack` to automatically run `tests/unit_and_cli` (and `tests/ui_e2e` on behavior changes), bump `VERSION`, update `INSTALLATION-INSTRUCTIONS.md` and `scripts/build_release.py`, build & verify the release zip, commit explicit paths, tag `v<VERSION>`, push `main` + tag, and publish via `scripts/build_release.py --publish --repo ddastoor/itrack` (overridden strictly on `/update-spec` runs, which commit and push only `SPEC.md`).

### 12.3 Test Suite Architecture (163 Active Tests + 88 Retained Legacy Tests)
- **Active Suites Must Be Invoked Explicitly by Directory** (running bare `pytest` picks up incompatible pre-`adc7222` legacy tests):
  - **Unit, Storage, REST API & CLI Suite (`136` collected tests across 10 files):**
    `/home/dastoor/.venvs/itrack/bin/python -B -m pytest -p no:cacheprovider tests/unit_and_cli -v`
    - `test_attachments_and_bugfixes.py` (7): Attachment CRUD, FTS5 migration, orphan rollback, pagination/LIKE/export-import fixes.
    - `test_bug_hunt_regressions.py` (14): Egg semver/py-tag precedence, CommonMark `[SYNC-POINT]:` & drop-tag hardening, Unicode/64-bit bounds, `duplicated_by` unlinking, SQLite URI `#`/`?`/`%`, atomic import rollback, IPv6 health, UTF-8/surrogate API guards.
    - `test_bug_hunt_round2_regressions.py` (16): Fallback Markdown `#` lines, CommonMark blockquote CLI rendering, external `/api/assets/<id>` isolation, timestamp `OverflowError` handling, `save_asset` orphan-free failure, underscore/`#N` search precision, comment `PATCH` status-only & actor atomicity, bulk `null` enum guards, empty server `--data-dir`, and CLI duplicate attachment removal / blank `--author` / case-insensitive export format.
    - `test_cli_and_parity.py` (7): Subprocess `itrack.py` subcommands, global flag positions, exit codes, and CLI-API shared-store parity.
    - `test_domain_richtext_and_storage.py` (51): Models, validators, rich-text XSS sanitizer, `IssueStore` lifecycle/search/sort, exports/imports, `'todo'` type, `append_comment`, `sync_comment`, `get_issue_context`.
    - `test_self_discovery_and_init.py` (9): Zero-arg -> `--help` -> `--options` / `--self-learn` contracts, `INSTALLATION-INSTRUCTIONS.md` alignment, `--init` provenance & foreign-dir safety.
    - `test_server_lifecycle.py` (11): Detached daemon start/status/stop/restart, proxy bypass, zombie/stale recovery, `SIGKILL` escalation, `ITRACK_SERVER_SCRIPT`, `--foreground`/`--open-browser`.
    - `test_spec_matrix_lifecycle_and_parity.py` (9): Cross-product CLI vs API parity matrix across all enums, state transitions, FTS5 comment scrub, links, clones, archive/delete, sorts, and offset import.
    - `test_todo_cli_context_and_handoff.py` (4): `'todo'` lifecycle, `find`/`type`/`context`/`comment sync`/`comment append`, and Agent A -> Agent B handoff simulation.
    - `test_twin_store_parity_unit.py` (8): Unit verification for shared harness `tests/parity_helpers.py`.
    - Shared fixtures & twin-store helper: `tests/unit_and_cli/conftest.py` (`CLIRunner`, `IssueStore`, `TestClient`) and `tests/parity_helpers.py`.
  - **Playwright Chromium Web UI E2E Suite (`27` collected tests across 9 files):**
    `/home/dastoor/.venvs/itrack/bin/python -B -m pytest -p no:cacheprovider tests/ui_e2e -v`
    - `test_attachments_and_regressions_e2e.py` (2), `test_background_server_ui_e2e.py` (2), `test_bug_hunt_round2_ui_e2e.py` (2), `test_bug_hunt_ui_regressions_e2e.py` (1), `test_self_discovery_and_init_e2e.py` (1), `test_spec_matrix_browser_e2e.py` (5), `test_todo_sync_point_and_parity_e2e.py` (3), `test_ui_e2e_and_cli_parity.py` (6), `test_ui_first_twin_store_differential_parity_e2e.py` (5), backed by `tests/ui_e2e/conftest.py` (ephemeral server subprocess, route interception for offline isolation, pageerror/5xx assertions, no-dialog assertions).
  - **Retained Pre-`adc7222` Legacy Test Files (12 files, `88` incompatible tests):** `tests/conftest.py`, `tests/helpers.py`, `tests/run_all.py`, and `tests/test_01_guardrails_config_server_and_manual.py` through `tests/test_09_concurrent_agent_stress_and_self_healing.py` target the removed `v2.0.0` monolithic architecture (`ITR-1` folders, `/api/v1/*`, `iQL`, `rich`) and fail if executed against `v1.1.3`.

---

## 13. Known Constraints, Quirk Behaviors & Technical Debt

### 13.1 Platform Constraints & Hardcoded Operational Limits
- **Python `3.12.*` Coupling for Compiled `.egg` Releases:** Precompiled `itrack_core/*.pyc` inside `itrack_core-1.1.3-py3.12.egg` embeds Python `3.12`'s bytecode magic number (`Requires-Python: ==3.12.*`) and fails with exit `1` under other CPython minor versions unless running from source (`3.10+`).
- **POSIX-Only Process Control:** `itrack_core/server_ctl.py` imports `fcntl` unconditionally at module top level and uses `signal.SIGKILL` / `start_new_session=True`; native Windows is unsupported without WSL2. On macOS (lacking `/proc/<pid>/stat`), `_is_pid_alive()` relies solely on `os.kill(pid, 0)`.
- **SQLite FTS5 Build Requirement & Limits:** Requires SQLite built with `ENABLE_FTS5`. Integer IDs are bounded at `MAX_SQLITE_INT` (`9223372036854775807`) with ASCII digits only; pagination `per_page` is capped at `500` (`default=10`); zero-byte (`0` B) uploads are rejected while non-empty uploads/JSON exports buffer whole payloads in memory with no hard upper size limit.
- **Ephemeral Port Allocation Window:** In detached `server start --port 0`, `_allocate_free_port()` binds and closes port `0` before passing that port number to `itrack-server.py`, verified afterward by polling `/api/health` for matching `pid` and `data_dir`.
- **Subtle CLI / UI / Markdown Differences:**
  - Bare stdlib CLI mode without `markdown-it-py` falls back to `_fallback_markdown_to_html()`, which handles core block/inline Markdown syntax rather than full CommonMark nesting.
  - `itrack.py attachment remove` accepts `--yes`/`-y` optionally without requiring it (unlike `delete`, `comment delete`, `label delete`, and `bulk delete`).
  - `GET /api/assets/{asset_id}` returns stored `image/svg+xml` directly on direct browser navigation (while `<img src>` tags in the SPA remain script-inert and attachment downloads force `Content-Disposition: attachment`).

### 13.2 Repository Technical Debt & Active Code-Comment Marker Inventory
- **Retained Legacy Pre-Refactor Artifacts:** Twelve legacy test files (`tests/conftest.py`, `tests/helpers.py`, `tests/run_all.py`, `tests/test_01_*.py`–`tests/test_09_*.py`), `.env.example` (still referencing removed `v2.0.0` `ITRACK_ROOT`/`ITRACK_AGENT`/`ITRACK_SURFACE_LOG` and omitting `ITRACK_DATA_DIR`), and `todo.md` (`v2.0.0` roadmap) remain tracked at the repo root.
- **Unversioned `.gitignore`:** No `.gitignore` file is committed; `dist/`, `.workflow/`, `__pycache__/`, `.itrack_data/`, and `itrack-issues/` rely on local `.git/info/exclude`, requiring explicit `git add <path>` staging.
- **Test Dependency Deprecation Warning:** Running `tests/unit_and_cli` under `starlette==1.10.0` / `fastapi==0.165.0` emits `StarletteDeprecationWarning` from `fastapi/testclient.py:1` (`Using httpx with starlette.testclient is deprecated; install httpx2 instead`), plus 1 `PendingDeprecationWarning` on `import multipart` in `itrack_core/cli.py`.
- **Active Technical-Debt Comment Markers:** No active technical-debt marker comments (`FIXME`, `HACK`, `XXX`, or task-debt markers) exist anywhere in the Python or JavaScript source tree (`0` occurrences observed across `tokenize.COMMENT` inspection and embedded SPA `<script>` scanning; lowercase `'todo'` occurrences refer exclusively to the first-class `'todo'` issue type and `itrack.py todo <add|list>` CLI subcommands).
