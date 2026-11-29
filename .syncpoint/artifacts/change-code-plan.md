# iTrack Feature Parity & Multi-Platform Upgrade Plan (`.workflow/change-code-plan.md`)

> **Scope:** Complete, 100%-parity, backward-compatible architecture for all **11** capabilities in `.workflow/feature-spec.md`, preserving every existing CLI command/JSON envelope, SQLite column/table, REST route, `parity_helpers.py` canonicalization rule, `test_self_discovery_and_init.py` contract, `_egg_sort_key` precedence test, and all 27 existing Playwright E2E selectors.
> **Workflow Constraint:** Hold ALL `VERSION` bumps, `git commit`, `git tag`, `git push`, and GitHub Release publishing during intermediate phases; the outer coordinator performs release publishing after all suites pass.

---

## 1. Scoped Architecture & Minimal File Change List

### New Modular Subsystems (`itrack_core/*.py`)
Because `scripts/build_release.py` automatically compiles `sorted(CORE_DIR.glob("*.py"))`, placing new domain engines in dedicated modules keeps `storage.py`, `cli.py`, `api.py`, and `ui.py` clean, cohesive, and bounded:

1. **`itrack_core/git_tracker.py`** — Local git commit & diff traceability:
   - Pure-stdlib `subprocess` wrappers (`scan_git_commits`, `inspect_git_commit`, `parse_issue_refs`, `sync_repo_commits`) matching `Refs #N`, `Fixes #N`, `Closes #N` (case-insensitive, 64-bit integer safe via `parse_issue_number`).
   - Local `.git/hooks/post-commit` manager (`install_git_hook`, `get_git_hook_status`, `remove_git_hook`) using fenced `# >>> ITRACK GIT-SYNC HOOK START >>>` / `# <<< ITRACK GIT-SYNC HOOK END <<<` blocks so pre-existing user hooks are preserved non-destructively.
2. **`itrack_core/analytics.py`** — Workspace pulse & cycle-time analytics engine:
   - Pure SQLite/Python aggregation (`compute_workspace_stats`, `compute_milestone_rollups`, `classify_actor_kind`) computing status/priority/type/label breakdowns, lead time (`created_at -> closed_at`), cycle time (first `in_progress` transition or `claimed_at` -> `closed_at`), blocked counts & blocked durations from `activity_log`, checklist & milestone burnup, and human-vs-agent actor throughput.
3. **`itrack_core/mcp_server.py`** — Built-in zero-dependency stdio MCP server:
   - Pure-stdlib JSON-RPC 2.0 server (`run_mcp_stdio_server`) supporting both newline-delimited JSON-RPC and `Content-Length:` framing, lifecycle (`initialize`, `notifications/initialized`, `ping`, `tools/list`, `tools/call`), and `MCP_TOOLS_CATALOG` / `get_mcp_tools_manifest()` covering every iTrack capability. Reserves `stdout` strictly for JSON-RPC 2.0 frames.

### Modified Source & Doc Files (Phase 2 Implementation)
- **`itrack_core/models.py`**: New validation helpers (`validate_view_name`, `validate_checklist_text`, `validate_git_sha`), new canonical enum tuples (`VALID_VIEW_MODES`, `VALID_BOARD_GROUP_BY`, `VALID_COMMIT_LINK_KINDS`, `VALID_EVENT_TYPES`), and enriched `FEATURES_CATALOG` (preserving all **20** canonical slugs and legacy test tokens).
- **`itrack_core/storage.py`**: Safe `itrack.db` auto-migrations (`issues.parent_number`, `issues.claimed_by`, `issues.claimed_at`), new tables (`issue_checklists`, `issue_commits`, `saved_views`, `workspace_events`), relationship & parent-hierarchy cycle detection, dependency-aware ready queue (`list_ready_issues`), atomic `BEGIN IMMEDIATE` claiming (`claim_issue`, `claim_next_issue`), checklist CRUD, sub-issue & milestone rollups, board & DAG graph queries, saved views CRUD/run, commit linking/sync, and workspace event cursor querying (`list_events_since`, `get_latest_event_id`).
- **`itrack_core/exporter.py`**: JSON export/import portability for `parent_number` (two-pass remap), `claimed_by`, `claimed_at`, `checklist`, `commits`, and optional `saved_views` while keeping all existing 23 CSV columns and JSON/Markdown shapes backward-compatible.
- **`itrack_core/server_ctl.py`**: Windows `msvcrt` lock fallback when `fcntl` is unavailable, macOS/BSD `ps -p <pid> -o stat=` fallback when `/proc` is absent, and Windows `SIGTERM`/detached-process safety without altering any server lifecycle JSON keys.
- **`itrack_core/discovery.py`**: Exhaustive updates to `_build_command_groups()`, `build_options_payload()`, `render_options_manual()`, `build_self_learn_payload()`, and `render_self_learn_prompt()` teaching 100% of old and new features, protocols, examples, and guardrails (preserving `ZERO_ARG_TEXT` and `TOP_LEVEL_HELP_TEXT` verbatim and never emitting `"itrack.py init"`).
- **`itrack_core/cli.py`**: New subcommands (`next`, `claim`, `mcp`, `git-sync`, `git-hook`, `commit`, `events`, `board`, `graph`, `view`, `checklist`, `check`, `subissue`, `milestone`, `stats`) and new flags (`--ready`, `--parent`, `--clear-parent`, `--checklist`).
- **`itrack_core/api.py`**: FastAPI `lifespan` `shutdown_event` (`asyncio.Event`) for `<100ms` SSE shutdown, deterministic `GET /api/events` (`?once=true`, `?limit=N`, `Last-Event-ID`), and REST endpoints for all 11 spec items.
- **`itrack_core/ui.py`**: Zero-CDN SPA additions — Ready Queue filter & Claim/Claim Next controls, Kanban Board (`#board-view`) with drag-and-drop & swimlanes, inline SVG Dependency DAG on `#detail-view`, `Cmd/Ctrl+K` Command Palette, guarded `j`/`k`/`c`/`/` shortcuts, Dark/Light theme toggle, URL hash routing (`#/issues/<N>`, `#/board`, `#/stats`), Saved Views bar/modal, Interactive Checklists + badges, Parent/Sub-issues + Milestones, Git Commits section + Sync, `#stats-view` Pulse Dashboard, MCP tools panel in `features-view`, and `EventSource` live sync with `pagehide`/`beforeunload` cleanup.
- **`itrack_core/__init__.py`**: Export new public symbols in `__all__` alongside all 59 existing exports.
- **`itrack.py` & `itrack-server.py`**: Preserve `_egg_sort_key` precedence while adding a trailing `importlib.abc.MetaPathFinder` (`_UniversalEggFinder`) to load `EGG-INFO/universal_core.zlib` when no `-py3.<minor>.egg` matches (supporting Python `3.10`–`3.13`, including `-S` mode).
- **`scripts/build_release.py`**: Compile primary `.egg` + `EGG-INFO/universal_core.zlib` sourceless universal fallback (with `Requires-Python: >=3.10,<3.14`), optionally compile extra installed host `3.10`–`3.13` `.egg`s, and verify both native `zipimport` and fallback `MetaPathFinder` in `verify_release_bundle()`.
- **`INSTALLATION-INSTRUCTIONS.md`**: Document Python `3.10`–`3.13` support, Linux/macOS/Windows support, and all new CLI/MCP/workflow capabilities while preserving all existing discovery test assertions.

### New Test Files (Phase 3 Test-Writing)
- **`tests/unit_and_cli/test_ready_claim_cycles_and_hierarchy.py`**
- **`tests/unit_and_cli/test_checklists_views_git_stats_mcp_events.py`**
- **`tests/unit_and_cli/test_discovery_complete_onboarding.py`**
- **`tests/ui_e2e/test_new_features_and_parity_e2e.py`**

*(Retained legacy pre-refactor files `tests/test_01..test_09`, `tests/conftest.py`, `tests/helpers.py`, `tests/run_all.py`, `.env.example`, and `todo.md` are never inspected or modified.)*

---

## 2. Exact Schemas, Exports, CLI Commands & REST API Contracts

### 2.1 SQLite Schema Additions & Safe Auto-Migrations (`itrack_core/storage.py`)
In `_init_db_once()`, after existing table creation, inspect `PRAGMA table_info(issues)` and apply idempotent migrations:
- **Migrated columns on `issues`**:
  - `parent_number INTEGER REFERENCES issues(number) ON DELETE SET NULL` (via `ALTER TABLE issues ADD COLUMN parent_number INTEGER;` on legacy DBs)
  - `claimed_by TEXT`
  - `claimed_at TEXT`
  - Index: `CREATE INDEX IF NOT EXISTS idx_issues_parent ON issues(parent_number);`
- **New Table `issue_checklists`**:
  - `id INTEGER PRIMARY KEY AUTOINCREMENT`, `issue_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE`, `position INTEGER NOT NULL`, `title TEXT NOT NULL`, `completed INTEGER NOT NULL DEFAULT 0`, `created_by TEXT NOT NULL DEFAULT 'anonymous'`, `completed_by TEXT`, `created_at TEXT NOT NULL`, `updated_at TEXT NOT NULL`, `completed_at TEXT`
  - Index: `idx_checklist_issue ON issue_checklists(issue_number, position, id)`
- **New Table `issue_commits`**:
  - `id INTEGER PRIMARY KEY AUTOINCREMENT`, `issue_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE`, `sha TEXT NOT NULL`, `short_sha TEXT NOT NULL`, `branch TEXT NOT NULL DEFAULT ''`, `author TEXT NOT NULL DEFAULT ''`, `committed_at TEXT NOT NULL`, `subject TEXT NOT NULL`, `files_json TEXT NOT NULL DEFAULT '[]'`, `link_kind TEXT NOT NULL DEFAULT 'refs'`, `created_at TEXT NOT NULL`
  - Constraint: `UNIQUE (issue_number, sha)`
  - Indexes: `idx_commits_issue ON issue_commits(issue_number, committed_at, id)`, `idx_commits_sha ON issue_commits(sha)`
- **New Table `saved_views`**:
  - `id INTEGER PRIMARY KEY AUTOINCREMENT`, `name TEXT NOT NULL UNIQUE`, `description TEXT NOT NULL DEFAULT ''`, `filters_json TEXT NOT NULL DEFAULT '{}'`, `sort_by TEXT NOT NULL DEFAULT 'number'`, `sort_order TEXT NOT NULL DEFAULT 'asc'`, `view_mode TEXT NOT NULL DEFAULT 'table'`, `group_by TEXT`, `created_by TEXT NOT NULL DEFAULT 'anonymous'`, `created_at TEXT NOT NULL`, `updated_at TEXT NOT NULL`
- **New Table `workspace_events`**:
  - `id INTEGER PRIMARY KEY AUTOINCREMENT`, `event_type TEXT NOT NULL`, `issue_number INTEGER`, `actor TEXT NOT NULL DEFAULT 'anonymous'`, `summary TEXT NOT NULL DEFAULT ''`, `payload_json TEXT NOT NULL DEFAULT '{}'`, `created_at TEXT NOT NULL`
  - Index: `idx_workspace_events_id ON workspace_events(id)`

### 2.2 Public Package Exports (`itrack_core/__init__.py`)
Preserve all 59 existing symbols in `__all__` and add:
- From `models`: `VALID_VIEW_MODES`, `VALID_BOARD_GROUP_BY`, `VALID_COMMIT_LINK_KINDS`, `VALID_EVENT_TYPES`, `validate_view_name`, `validate_checklist_text`, `validate_git_sha`
- From `git_tracker`: `parse_issue_refs`, `scan_git_commits`, `inspect_git_commit`, `install_git_hook`, `get_git_hook_status`, `remove_git_hook`, `sync_repo_commits`
- From `analytics`: `compute_workspace_stats`, `compute_milestone_rollups`
- From `mcp_server`: `MCP_TOOLS_CATALOG`, `get_mcp_tools_manifest`, `run_mcp_stdio_server`

### 2.3 `IssueStore` & Subsystem Methods
- **Cycle-Safe Links & Hierarchy (`storage.py`)**:
  - `add_relationship`: BFS/DFS over blocking edges (`blocks` / `blocked_by`); raises `ConflictError(..., code="dependency_cycle")` when adding a blocking edge creates a cycle.
  - `create_issue(..., parent_number=None, checklist=None)` and `update_issue(..., parent_number=...)`: validates parent existence (`NotFoundError`), prevents self-parent (`ConflictError`), walks parent chain to reject hierarchy cycles (`ConflictError(..., code="hierarchy_cycle")`).
  - `delete_issue` & `bulk_delete`: clears `parent_number = NULL` on children before deleting parent.
- **Ready Queue & Atomic Claiming (`storage.py`)**:
  - `list_ready_issues(*, page=1, per_page=10, issue_type=None, priority=None, labels=None, assignee=None, reporter=None, milestone=None, search=None) -> dict[str, Any]`
    - Returns `archived = 0`, `status = 'open'`, zero unresolved blocking edges (`blocker.status NOT IN ('resolved', 'closed')`), ordered by `(PRIORITY_SORT_RANK[priority] DESC, downstream_fanout DESC, number ASC)`.
  - `list_issues(..., ready_only=False, parent_number=None)`
  - `claim_issue(number, *, actor=None, force=False) -> dict[str, Any]`: single `BEGIN IMMEDIATE` transaction checking `archived == 0`, `status == 'open'` (else `ConflictError(code="already_claimed")`), and zero unresolved blockers unless `force=True` (else `ConflictError(code="issue_blocked")`), updating `status='in_progress'`, `assignee=actor`, `claimed_by=actor`, `claimed_at=now`, `updated_at=now`, `closed_at=NULL`, logging `issue_claimed` to `activity_log` and `workspace_events`.
  - `claim_next_issue(*, actor=None, issue_type=None, priority=None, labels=None, milestone=None) -> dict[str, Any]`: single `BEGIN IMMEDIATE` selecting top ready issue matching optional filters (or raising `NotFoundError(code="no_ready_issues")`) and atomically claiming it.
- **Checklists (`storage.py`)**:
  - `list_checklist(issue_number) -> list[dict[str, Any]]`
  - `add_checklist_item(issue_number, title, *, completed=False, position=None, actor=None) -> dict[str, Any]`
  - `update_checklist_item(issue_number, item_id, *, title=None, completed=None, position=None, actor=None) -> dict[str, Any]`
  - `toggle_checklist_item(issue_number, item_id, *, actor=None) -> dict[str, Any]`
  - `delete_checklist_item(issue_number, item_id, *, actor=None) -> dict[str, Any]`
- **Sub-Issues & Milestones (`storage.py`)**:
  - `list_subissues(parent_number) -> dict[str, Any]` (`{"parent_number", "subissues", "progress"}`)
  - `create_subissue(parent_number, summary, description, **kwargs) -> dict[str, Any]`
  - `list_milestones(*, include_archived=False) -> list[dict[str, Any]]`
- **Board, Graph, Saved Views, Commits & Events (`storage.py`)**:
  - `get_board_data(*, group_by=None, status=None, priority=None, issue_type=None, labels=None, assignee=None, reporter=None, milestone=None, search=None, ready_only=False, include_archived=False, archived_only=False) -> dict[str, Any]`
  - `get_dependency_graph(number) -> dict[str, Any]` (BFS upstream `blocked_by` + downstream `blocks` with layer depth, nodes, edges)
  - `list_saved_views()`, `create_saved_view(...)`, `get_saved_view(ref)`, `update_saved_view(...)`, `run_saved_view(ref, *, page=1, per_page=10)`, `delete_saved_view(ref, *, actor=None)`
  - `list_commits(issue_number)`, `link_commit(...)`, `unlink_commit(issue_number, commit_id_or_sha, *, actor=None)`, `sync_git_commits(commits, *, actor=None)`
  - `get_latest_event_id() -> int`, `list_events_since(since_id=0, *, limit=100) -> list[dict[str, Any]]`

### 2.4 CLI Commands & Flags (`itrack_core/cli.py`)
All new commands inherit `_build_global_parent()` (`--data-dir`, `--json`, `--actor`), support `--help`, and exit `0`/`1`/`2` consistently:
- **Updated issue flags**:
  - `create` / `todo add`: `--parent <N>`, `--checklist <TITLE>` (repeatable)
  - `edit`: `--parent <N>`, `--clear-parent`
  - `list` / `find` / `search` / `todo list`: `--ready`, `--parent <N>`
- **Ready Queue & Claiming**:
  - `itrack.py next [--limit N] [--page N] [--per-page N] [--type T] [--priority P] [--label L] [--milestone M] [--assignee U] [--search Q]`
  - `itrack.py claim [<N> | --next] [--force] [--type T] [--priority P] [--label L] [--milestone M]`
- **Checklists**:
  - `itrack.py checklist list <N>`
  - `itrack.py checklist add <N> <TITLE> [--checked]`
  - `itrack.py checklist check <N> <ITEM_ID>`
  - `itrack.py checklist uncheck <N> <ITEM_ID>`
  - `itrack.py checklist toggle <N> <ITEM_ID>`
  - `itrack.py checklist edit <N> <ITEM_ID> [--title <TEXT>] [--checked | --unchecked] [--position N]`
  - `itrack.py checklist remove <N> <ITEM_ID> [--yes]`
  - `itrack.py check <N> <ITEM_ID> [--uncheck]`
- **Sub-Issues & Milestones**:
  - `itrack.py subissue list <N>`
  - `itrack.py subissue add <PARENT_N> --summary <TEXT> (--description ... | --description-file ... | --description-stdin | --image ... | --image-url ...) [create flags...]`
  - `itrack.py milestone list [--include-archived]`
- **Board, Dependency Graph, Saved Views & Stats**:
  - `itrack.py board [--group-by priority|milestone|assignee] [--ready] [list filters...]`
  - `itrack.py graph <N>`
  - `itrack.py view list`
  - `itrack.py view create <NAME> [--description <TEXT>] [--view-mode table|board] [--group-by priority|milestone|assignee] [--ready] [list filter/sort flags...]`
  - `itrack.py view show <NAME_OR_ID>`
  - `itrack.py view run <NAME_OR_ID> [--page N] [--per-page N]`
  - `itrack.py view delete <NAME_OR_ID> --yes`
  - `itrack.py stats [--milestone <NAME>] [--include-archived]`
- **Git Traceability & Hooks**:
  - `itrack.py git-sync [--repo <PATH>] [--since <REF_OR_DATE>] [--limit N]`
  - `itrack.py git-hook install|status|remove [--repo <PATH>]`
  - `itrack.py commit list <N>`
  - `itrack.py commit link <N> <SHA> [--repo <PATH>] [--subject <TEXT>] [--branch <NAME>] [--author <NAME>] [--kind refs|fixes|closes]`
  - `itrack.py commit unlink <N> <COMMIT_ID_OR_SHA>`
- **Live Events & MCP**:
  - `itrack.py events [--since-id N] [--limit N] [--follow] [--poll-interval SEC] [--timeout SEC]`
  - `itrack.py mcp [--manifest]`

### 2.5 REST API Endpoints (`itrack_core/api.py`)
Register `/api/issues/ready` and `/api/issues/claim-next` BEFORE `/api/issues/{number}`:
- `GET /api/issues` — add query params `ready_only: bool = False`, `parent_number: str | None = None`
- `POST /api/issues` — accept optional `parent_number`, `checklist`
- `PATCH /api/issues/{number}` — accept optional `parent_number`, `clear_parent: bool = False`
- `GET /api/issues/ready` — query params: `page`, `per_page`, `page_size`, `issue_type`/`type`, `priority`, `label`, `assignee`, `reporter`, `milestone`, `search`/`q`, `limit`
- `POST /api/issues/claim-next` — JSON optional: `actor`, `issue_type`/`type`, `priority`, `labels`, `milestone` -> `200 OK` claimed issue detail (`404` if none ready)
- `POST /api/issues/{number}/claim` — JSON optional: `actor`, `force: bool = False` -> `200 OK` claimed issue detail (`409` if not open / blocked / archived)
- `GET /api/issues/{number}/graph` -> `200 OK` DAG nodes & edges
- `GET /api/issues/{number}/checklist` -> `200 OK` `{"issue_number", "checklist", "progress"}`
- `POST /api/issues/{number}/checklist` -> `201 Created` item
- `PATCH /api/issues/{number}/checklist/{item_id}` -> `200 OK` item
- `POST /api/issues/{number}/checklist/{item_id}/toggle` -> `200 OK` item
- `DELETE /api/issues/{number}/checklist/{item_id}` -> `200 OK` `{"deleted": true, "id", "issue_number"}`
- `GET /api/issues/{number}/subissues` -> `200 OK` `{"parent_number", "subissues", "progress"}`
- `POST /api/issues/{number}/subissues` -> `201 Created` child issue detail
- `GET /api/issues/{number}/commits` -> `200 OK` `{"issue_number", "commits"}`
- `POST /api/issues/{number}/commits` -> `201 Created` linked commit record
- `DELETE /api/issues/{number}/commits/{commit_id}` -> `200 OK` `{"deleted": true, "id", "issue_number"}`
- `GET /api/board` — query params: `group_by`, `ready_only`, `status`, `priority`, `issue_type`/`type`, `label`, `assignee`, `reporter`, `milestone`, `search`/`q`, `include_archived`, `archived_only`
- `GET /api/milestones` — query: `include_archived: bool = False`
- `GET /api/views` -> `{"views": [...]}`
- `POST /api/views` -> `201 Created` saved view
- `GET /api/views/{view_ref}` -> `200 OK` saved view
- `GET /api/views/{view_ref}/run`, `POST /api/views/{view_ref}/run` -> `200 OK` `{"view", "results"}`
- `DELETE /api/views/{view_ref}` -> `200 OK` `{"deleted": true, "id", "name"}`
- `GET /api/stats` — query: `milestone: str | None = None`, `include_archived: bool = False`
- `POST /api/git-sync` — JSON optional: `repo_path`, `since`, `limit`, `actor`
- `GET /api/git-hook` (`repo_path`), `POST /api/git-hook` (`action: install|remove`, `repo_path`)
- `GET /api/mcp/tools` -> `{"protocol": "mcp-jsonrpc-2.0", "command": "itrack.py mcp", "tools": [...], "total": int}`
- `GET /api/events` — SSE `text/event-stream` (`since_id`, `once: bool = False`, `limit: int | None = None`, `Last-Event-ID` header), immediately yields `event: connected` frame and exits `<100ms` when `app.state.shutdown_event` is set by FastAPI `lifespan`.

---

## 3. Web UI `data-testid` Selectors (`itrack_core/ui.py`)

All existing selectors keep their exact behavior and element text contracts (`#list-view` table mode remains default on `/`).

### Header, Theme, Live Sync & Navigation
- `nav-board`, `nav-stats` (alongside `nav-issues`, `nav-labels`, `nav-export-import`, `nav-features`)
- `btn-open-command-palette` (opens Command Palette; also bound to `Cmd/Ctrl+K`)
- `btn-theme-toggle` (toggles `data-theme="dark" | "light"` on `<html>`)
- `live-sync-status` (`data-state="connected|connecting|disconnected"`)
- `btn-claim-next` (claims top ready unblocked issue and opens detail view)
- `btn-git-sync-header` (or `btn-git-sync` in detail/toolbar)

### List View Enhancements (`#list-view`)
- `filter-ready-only` (checkbox toggling `ready_only=true`)
- `filter-parent` (input filtering by `parent_number`)
- `saved-views-bar`, `saved-view-select`, `btn-save-current-view`, `saved-view-chips`
- `saved-view-chip-<name>`, `btn-delete-saved-view-<name>`
- `save-view-modal`, `save-view-name-input`, `save-view-desc-input`, `save-view-mode-select`, `save-view-error`, `btn-save-view-submit`, `btn-save-view-cancel`
- Table row additions (strictly outside existing `issue-summary-${n}` / `issue-status-${n}` text spans):
  - `issue-ready-badge-${n}`, `issue-checklist-progress-${n}`, `issue-parent-badge-${n}`, `btn-claim-issue-${n}`

### Kanban Board View (`#board-view`)
- `kanban-board-view` (section `#board-view`)
- `board-group-by-select` (`none`, `priority`, `milestone`, `assignee`)
- `board-column-<status>` (`open`, `in_progress`, `blocked`, `resolved`, `closed`)
- `board-column-count-<status>`
- `board-swimlane-<laneKey>` (when `group_by` active)
- `board-card-<N>`, `board-card-open-<N>`, `board-card-claim-<N>`, `board-card-checklist-<N>`, `board-card-status-select-<N>`

### Stats / Workspace Pulse View (`#stats-view`)
- `stats-view`, `stats-milestone-filter`, `btn-refresh-stats`
- `stats-total-issues`, `stats-ready-count`, `stats-avg-lead-time`, `stats-avg-cycle-time`, `stats-blocked-count`, `stats-checklist-progress`
- `stats-status-bars`, `stats-priority-bars`, `stats-type-bars`
- `stats-milestones-list`, `stats-milestone-row-<name>`
- `stats-actor-throughput`, `stats-actor-row-<actor>`

### Detail View Additions (`#detail-view`)
- Claim & Hierarchy controls: `btn-claim-issue`, `detail-ready-badge`, `detail-claimed-by`, `detail-claimed-at`, `detail-parent`, `detail-parent-link`
- Create / Edit form fields: `create-parent-input`, `edit-parent-input`
- Inline SVG Dependency DAG: `dependency-graph-section`, `dependency-graph-svg`, `dependency-graph-empty`, `graph-node-<N>`, `graph-edge-<from>-<to>`
- Acceptance Checklists: `issue-checklist-section`, `checklist-progress-label`, `checklist-progress-bar`, `checklist-items-list`, `checklist-item-<id>`, `checklist-checkbox-<id>`, `checklist-title-<id>`, `btn-edit-checklist-<id>`, `checklist-edit-input-<id>`, `btn-save-checklist-<id>`, `btn-delete-checklist-<id>`, `checklist-add-input`, `btn-add-checklist-item`
- Sub-Issues: `issue-subissues-section`, `subissues-progress`, `subissues-list`, `subissue-item-<N>`, `subissue-link-<N>`, `subissue-summary-input`, `subissue-desc-input`, `btn-add-subissue`
- Git Commits: `issue-commits-section`, `btn-git-sync`, `commits-list`, `commit-item-<id>`, `commit-sha-input`, `commit-subject-input`, `commit-kind-select`, `btn-link-commit`, `btn-unlink-commit-<id>`

### Command Palette & MCP Reference
- `command-palette-modal`, `command-palette-input`, `command-palette-results`, `command-palette-item-<idx>`
- `features-mcp-panel`, `mcp-tools-list`, `mcp-tool-item-<name>`

---

## 4. Verified Command Manifest

```json
{
  "fast_build_cmd": "/home/dastoor/.venvs/itrack/bin/python -B -c \"import ast, pathlib; files = [pathlib.Path('itrack.py'), pathlib.Path('itrack-server.py'), *sorted(pathlib.Path('itrack_core').glob('*.py')), pathlib.Path('scripts/build_release.py')]; [ast.parse(p.read_text(encoding='utf-8'), filename=str(p)) for p in files]; import itrack_core; itrack_core.build_parser(); print('syntax_ok:', itrack_core.VERSION)\"",
  "test_suites": [
    {
      "name": "unit_and_cli",
      "cmd": "/home/dastoor/.venvs/itrack/bin/python -B -m pytest -p no:cacheprovider tests/unit_and_cli -v",
      "timeout": 1800
    },
    {
      "name": "ui_e2e",
      "cmd": "/home/dastoor/.venvs/itrack/bin/python -B -m pytest -p no:cacheprovider tests/ui_e2e -v",
      "timeout": 1800
    },
    {
      "name": "release_bundle",
      "cmd": "/home/dastoor/.venvs/itrack/bin/python scripts/build_release.py",
      "timeout": 600
    }
  ],
  "requires_live_browser_agent": false
}
```

---

## 5. Critical Engineering Pitfalls & Compatibility Guardrails
- **Preserve `FEATURES_CATALOG` count = 20 and checked card tokens**: `test_self_discovery_and_init.py`, `test_server_lifecycle.py`, `test_cli_and_parity.py`, `test_todo_cli_context_and_handoff.py`, `test_todo_sync_point_and_parity_e2e.py`, and `test_self_discovery_and_init_e2e.py` assert `len(FEATURES_CATALOG) == 20`, `total == 20`, `feature-item-*` count == 20, and exact tokens (`+ Todo`, `todo add`, `[SYNC-POINT]`, `context`, `Type`, `type <N> <TYPE>`, `issue type`, `--type`, `Append, Sync`, `append|sync`, `itrack.py --init [--data-dir <PATH>] [--json]`). Keep the 20 slugs and render MCP tools in `[data-testid="features-mcp-panel"]` (`mcp-tool-item-<name>`).
- **Preserve discovery & `server_ctl` invariants**: Never emit `"itrack.py init"` anywhere in `discovery.py`, `models.py`, or `INSTALLATION-INSTRUCTIONS.md`; ensure every command registered on `build_parser()` appears in `render_options_manual()`; do not alter `STATUS_JSON_KEYS` / `START_JSON_KEYS` / `STOP_JSON_KEYS` / `RESTART_JSON_KEYS` / `META_FILE_KEYS`.
- **Preserve `parity_helpers.py` exact-text selectors**: Keep `issue-summary-${n}`, `detail-summary`, `issue-status-${n}`, etc. free of nested badge text, and never emit spurious `activity_log` rows during normal CRUD/edit flows.
- **SSE & Playwright `networkidle` + `SIGTERM` safety**: Yield `event: connected` immediately on `/api/events`, exit loop via `asyncio.wait_for(shutdown_event.wait(), timeout=0.35)` on FastAPI `lifespan` teardown (`<100ms`), and close `EventSource` on `pagehide`/`beforeunload`.
- **Multi-Python `.egg` precedence & Python 3.10 compat**: Append `_UniversalEggFinder` at the end of `sys.meta_path` so matching `-py3.<minor>.egg` wins (`TestEggPackagingPrecedence` passes even with `9.9.9-py3.99.egg` present), use `dt.timezone.utc` (not `dt.UTC`), and ensure `-S` (`site` disabled) works cleanly.

---

## 6. Acceptance Checklist (Phase 2 Implementation vs. Phase 3 Test-Writing)

### Phase 2 — Implementation Checklist
- [x] **P2-1 (Models & Constants — `itrack_core/models.py`, `__init__.py`)**: Add validators/constants for saved views, checklists, git commits, and events; enrich all 20 `FEATURES_CATALOG` cards (keeping exact count `20` and legacy test tokens); export all new symbols in `itrack_core/__init__.py`.
- [x] **P2-2 (Schema Migrations & Ready/Claim/Cycles — `itrack_core/storage.py`)**: Add idempotent `issues` column migrations (`parent_number`, `claimed_by`, `claimed_at`) and tables (`issue_checklists`, `issue_commits`, `saved_views`, `workspace_events`); enforce `blocks`/`blocked_by` cycle rejection (`ConflictError`); implement `list_ready_issues`, `claim_issue`, and `claim_next_issue` inside `BEGIN IMMEDIATE`.
- [x] **P2-3 (Checklists, Sub-Issues, Milestones, Saved Views, Board, Graph & Events — `itrack_core/storage.py`)**: Implement checklist CRUD, cycle-safe `parent_number` hierarchy & `create_subissue` / `list_subissues` / `list_milestones`, `get_board_data`, `get_dependency_graph`, `saved_views` CRUD/run, commit link/sync persistence, and `workspace_events` cursor helpers across all mutating operations.
- [x] **P2-4 (Git Traceability — `itrack_core/git_tracker.py`)**: Implement `Refs #N` / `Fixes #N` / `Closes #N` commit scanner, single-commit SHA inspector, and safe fenced `post-commit` git hook `install|status|remove`.
- [x] **P2-5 (Analytics Engine — `itrack_core/analytics.py`)**: Implement lead time, cycle time, blocked count/duration, status/priority/type/label breakdowns, checklist & milestone burnup, and human-vs-agent throughput analytics.
- [x] **P2-6 (Stdio MCP Server — `itrack_core/mcp_server.py`)**: Implement zero-dependency JSON-RPC 2.0 stdio MCP server (`initialize`, `ping`, `tools/list`, `tools/call`) with typed tool schemas and clean EOF exit, reserving `stdout` strictly for JSON-RPC frames.
- [x] **P2-7 (Portable Export/Import — `itrack_core/exporter.py`)**: Export and atomically import `parent_number` (two-pass remap), `claimed_by`, `claimed_at`, `checklist`, `commits`, and `saved_views` while maintaining 100% backward compatibility with existing JSON/CSV/Markdown consumers.
- [x] **P2-8 (Cross-Platform Server Control — `itrack_core/server_ctl.py`)**: Add `msvcrt` lock fallback when `fcntl` is unavailable and `ps` fallback when `/proc` is absent without changing any status/start/stop/restart JSON keys.
- [x] **P2-9 (CLI Parity — `itrack_core/cli.py`)**: Add `next`, `claim`, `mcp`, `git-sync`, `git-hook`, `commit`, `events`, `board`, `graph`, `view`, `checklist`, `check`, `subissue`, `milestone`, `stats`, plus `--ready`, `--parent`, `--clear-parent`, `--checklist` flags.
- [x] **P2-10 (REST API & Shutdown-Safe SSE — `itrack_core/api.py`)**: Wire FastAPI `lifespan` `shutdown_event` (`<100ms` SSE exit on `SIGTERM`), `GET /api/events` (`?once=true`, `?limit=N`, `Last-Event-ID`), `/api/issues/ready`, `/api/issues/claim-next`, `/api/issues/{number}/claim`, `/api/issues/{number}/graph`, `/api/issues/{number}/checklist*`, `/api/issues/{number}/subissues`, `/api/issues/{number}/commits*`, `/api/board`, `/api/milestones`, `/api/views*`, `/api/stats`, `/api/git-sync`, `/api/git-hook`, and `/api/mcp/tools`.
- [x] **P2-11 (Zero-CDN SPA Web UI — `itrack_core/ui.py`)**: Add Ready Queue filter & Claim buttons, Kanban Board (`#board-view`) with drag-and-drop & swimlanes, inline SVG Dependency Graph, `Cmd/Ctrl+K` Command Palette, guarded `j`/`k`/`c`/`/` shortcuts, Dark/Light theme toggle, URL hash routing (`#/issues/<N>`, `#/board`, `#/stats`), Saved Views bar/modal, Checklists + progress badges, Parent/Sub-issues + Milestones, Git Commits section + sync, `#stats-view` dashboard, MCP panel in `features-view`, and `EventSource` live sync with `pagehide`/`beforeunload` cleanup.
- [x] **P2-12 (Multi-Python Packaging & AI Self-Learn Onboarding — `itrack.py`, `itrack-server.py`, `scripts/build_release.py`, `itrack_core/discovery.py`, `INSTALLATION-INSTRUCTIONS.md`)**: Implement `EGG-INFO/universal_core.zlib` + `_UniversalEggFinder` (`3.10`–`3.13`, zero `.py` files under `itrack_core/`), update `discovery.py` (`--options` & `--self-learn`) and `INSTALLATION-INSTRUCTIONS.md` with complete onboarding, and confirm all 163 existing tests + `build_release.py` pass with zero regressions (holding `VERSION` bump & git release).

### Phase 3 — Test-Writing Checklist
- [x] **P3-1 (`tests/unit_and_cli/test_ready_claim_cycles_and_hierarchy.py`)**: Test dependency cycle rejection (`ConflictError`/409/exit 1), ready-queue fan-out ordering & blocker unblocking, concurrent atomic `claim` / `claim --next` thread/process races, parent/sub-issue hierarchy cycles, milestone rollups, and JSON export/import round-trip portability across CLI & REST API.
- [x] **P3-2 (`tests/unit_and_cli/test_checklists_views_git_stats_mcp_events.py`)**: Test checklist CRUD & `check` shorthand, saved views CRUD/run/conflict, real temp git repo commit scanning (`Refs #N`, `Fixes #N`, `Closes #N`), hook install/status/remove preserving existing hooks, pulse/cycle-time/blocked analytics, MCP stdio JSON-RPC `initialize`/`tools/list`/`tools/call` & manifest parity, SSE `/api/events` `?once=true`/`?limit=N` & `<100ms` shutdown under uvicorn, `itrack.py events`, cross-platform `msvcrt`/`ps` fallbacks, and `_UniversalEggFinder` import under simulated non-matching Python tag (`-py3.11.egg`).
- [x] **P3-3 (`tests/unit_and_cli/test_discovery_complete_onboarding.py`)**: Verify `itrack.py` (0-arg) -> `--help` -> `--options [--json]` -> `--self-learn [--json]` and `INSTALLATION-INSTRUCTIONS.md` document 100% of new commands, flags, MCP mode, lifecycle/claiming/sync-point protocols, and guardrails with zero `"itrack.py init"` regressions.
- [x] **P3-4 (`tests/ui_e2e/test_new_features_and_parity_e2e.py`)**: Playwright Chromium E2E testing default `#list-view` preservation, Ready Queue toggle + Claim Next, Kanban drag-and-drop & swimlanes, SVG Dependency Graph node click navigation, `Cmd/Ctrl+K` command palette, `j`/`k`/`c`/`/` shortcuts (plus `<input>`/`<textarea>`/`[contenteditable]` ignore guard), dark/light theme persistence, URL hash routing (`#/issues/<N>`, `#/board`, `#/stats`), Saved Views bar/modal, interactive Checklists & badges, Parent/Sub-issues, Git Commits link/sync, `#stats-view` metrics, MCP reference panel in `features-view`, live SSE auto-refresh from CLI mutations, and 100% CLI<->UI parity.
