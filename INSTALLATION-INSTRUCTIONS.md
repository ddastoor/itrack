# iTrack v1.5.0 — Installation & Agent Bootstrap Instructions

This bundle (`itrack-v1.5.0.zip`) provides a self-contained, local-first issue tracker (**iTrack**) with 100% feature parity between its headless CLI (`itrack.py`) and optional Web UI (`itrack-server.py`).

If you are an **AI agent** setting up iTrack in another project, follow Steps 1–5 below in order. You do **not** need external databases, cloud APIs, or pre-existing documentation—iTrack teaches you its full command set via `itrack.py --self-learn`.

---

## Bundle Contents (`itrack/`)

| Path | Purpose |
| :--- | :--- |
| `itrack/INSTALLATION-INSTRUCTIONS.md` | This agent & human bootstrap guide |
| `itrack/itrack.py` | CLI entrypoint (automatically loads `itrack_core-*.egg` and runs on Python stdlib) |
| `itrack/itrack-server.py` | Local Web UI & REST API HTTP server entrypoint |
| `itrack/itrack-requirements.txt` | Optional runtime packages for Web UI / HTTP server mode |
| `itrack/itrack_core-<version>-py3.12.egg` | Precompiled sourceless `.pyc` bytecode `.egg` bundle of `itrack_core` (loaded automatically via Python `zipimport`) |

---

## Prerequisites

- **Python `3.10`–`3.13`** (with standard-library `sqlite3` / FTS5 enabled). The bundle ships a precompiled `.egg` (`itrack_core-1.5.0-py3.12.egg` / matching host Python tag) **plus** an embedded `EGG-INFO/universal_core.zlib` fallback loader (`_UniversalEggFinder`), so `itrack.py` and `itrack-server.py` run seamlessly across Python `3.10`, `3.11`, `3.12`, and `3.13` on **Linux, macOS, and Windows**.
- Zero external databases, cloud credentials, or network access required.

---

## Agent & Human Bootstrap Procedure (5 Steps)

### Step 1 — Unpack Into the Target Project
Extract `itrack-v1.5.0.zip` in the target project's root directory (this creates `./itrack/`):

```bash
unzip itrack-v1.5.0.zip
```

*(Optional)* If you do not want generated issue data or the vendored `itrack/` folder tracked in the target project's Git repository, add `itrack-issues/` (and optionally `itrack/` and `.venv-itrack/`) to `.gitignore` or `.git/info/exclude`.

---

### Step 2 — Choose Python Environment (Headless CLI vs. Full Web UI)

1. **Immediate Headless CLI Mode (Zero `pip install` Required):**
   Self-discovery (`--help`, `--options`, `--self-learn`), workspace initialization (`--init`), headless CLI issue operations, and the built-in stdio MCP server (`itrack.py mcp`) run out-of-the-box on Python `3.10`–`3.13` standard library alone (using native `zipimport` when a matching `.egg` is present or the embedded universal fallback loader otherwise). You can jump straight to **Step 3** using `python3 itrack/itrack.py`.

2. **Full CLI + Web UI HTTP Server Mode (Recommended When Humans Need the Browser UI):**
   Create a dedicated virtual environment (or reuse the target project's existing `.venv`) and install `itrack-requirements.txt` (`fastapi`, `uvicorn`, `pydantic`, `python-multipart`, `httpx`, `markdown-it-py`):

   ```bash
   python3 -m venv .venv-itrack
   .venv-itrack/bin/pip install -r itrack/itrack-requirements.txt
   ```

   From this point onward, invoke `.venv-itrack/bin/python itrack/itrack.py ...` (or activate `.venv-itrack`).

---

### Step 3 — Run the Self-Discovery & Self-Learning Ladder (Mandatory)

From the target project's root directory, walk the discovery ladder to learn all commands, JSON contracts, and rules:

```bash
# 1. Zero-argument check (prints next step, writes nothing to disk)
python3 itrack/itrack.py
# Output:
#   Run:
#       itrack.py --help

# 2. Top-level help router
python3 itrack/itrack.py --help
# Output:
#   Run
#       - itrack.py --options      ;; if you are a human
#       - itrack.py --self-learn   ;; if you are an agent.

# 3A. AI Agents — read the complete autonomous operating prompt:
python3 itrack/itrack.py --self-learn
# (Or structured JSON for programmatic parsing:)
python3 itrack/itrack.py --self-learn --json

# 3B. Humans — view the exhaustive CLI reference manual:
python3 itrack/itrack.py --options
```

---

### Step 4 — Initialize & Verify the Project Issue Store (`--init`)

Run `--init` from the target project's working directory to create and verify the backing store (defaults to `./itrack-issues`, or override via `--data-dir <PATH>` / `ITRACK_DATA_DIR=<PATH>`):

```bash
python3 itrack/itrack.py --init --json
```

Verify the JSON response reports `"ok": true`, `"initialized": true`, and `"verified": true`.

- **Important:** `--init` is an **option flag** (`itrack.py --init`), **not** a positional subcommand (omitting `--` exits `1`).
- **Ownership Provenance Guard:** `--init` writes `.itrack-marker.json` and SQLite `itrack_meta` ownership records. Re-running `--init` on an existing iTrack workspace is safe and idempotent (`"already_initialized": true`). If the target directory is already non-empty and was **not** created by iTrack, iTrack rejects it cleanly with `ConflictError` (`exit_code = 1`, `"error": "foreign_directory"`) without modifying files—pass a clean `--data-dir <PATH>` instead.

---

### Step 5 — Verify Readiness & Optional Background Web UI Server

Verify headless issue listing works:

```bash
python3 itrack/itrack.py list --json
```

If Web UI dependencies were installed in Step 2, you can start, inspect, and stop the local Web UI server directly from `itrack.py`:

```bash
.venv-itrack/bin/python itrack/itrack.py server start --host 127.0.0.1 --port 8000 --json
.venv-itrack/bin/python itrack/itrack.py server status --json
.venv-itrack/bin/python itrack/itrack.py server stop --json
```

Use `--port 0` on `server start` to automatically bind an available ephemeral port and read the assigned `"url"` from the JSON output.

---

## Environment Variables & Agent Best Practices

| Variable | Purpose | Default |
| :--- | :--- | :--- |
| `ITRACK_DATA_DIR` | Override backing workspace directory | `./itrack-issues` (in CWD) |
| `ITRACK_USER` | Default actor/author identity in audit logs (`history`) | `anonymous` (or pass `--actor <NAME>`) |
| `ITRACK_SERVER_SCRIPT` | Explicit path to `itrack-server.py` | `<dir of itrack.py>/itrack-server.py` |
| `ITRACK_EDITOR` | Optional external editor command for human opt-in `--editor` rich-text editing | Falls back to `VISUAL` / `EDITOR` |

- **Always pass `--json`** in automated agent runs for deterministic structured output and error envelopes (`{"ok": false, "error": "...", "message": "...", "exit_code": 1|2}`).
- **Exit codes:** `0` = success, `1` = validation / conflict / server error, `2` = resource not found.
- **Non-interactive flags:** Pass `--yes` (`-y`) on `delete`, `comment delete`, `label delete`, `view delete`, and `bulk delete`. Pass `--description-file` / `--description-stdin` (`create`, `edit`, `todo add`, `subissue add`) and `--body-file` / `--stdin` (`comment add`, `comment edit`, `comment append`, `comment sync`) for multi-line rich text (Markdown or HTML). Humans on the terminal can also pass opt-in `--editor` (with `--editor-cmd` or `ITRACK_EDITOR` / `VISUAL` / `EDITOR`) to compose or edit rich text in their preferred text editor (AI agents must never pass `--editor`).
- **Issue types (`--type`):** `bug`, `feature`, `task` (default), `improvement`, `todo`, `epic`, `story`, and `subtask` (with convenience commands `todo add` / `todo list`, `subissue add` / `subissue list`, inline `type <N> <TYPE>`, and `bulk update <N...> --type <TYPE>`).
- **Ready Queue, Atomic Claiming, Checklists & Hierarchy:** Use `next` to list dependency-unblocked open tickets ordered by priority + downstream fan-out, `claim [<N> | --next]` to atomically claim work (`status=in_progress`, `claimed_by`), `checklist add|list|check|uncheck|toggle|edit|remove` (or `check <N> <ITEM_ID>`) for acceptance checklists, `--parent <N>` / `subissue list|add` for epic -> story -> subtask hierarchies, and `milestone list` for milestone rollups.
- **Board, Dependency DAG, Saved Views, Git Traceability, Stats, Events & MCP:** Use `board [--group-by priority|milestone|assignee]` for Kanban views, `graph <N>` for dependency DAGs, `view list|create|edit|show|run|delete` for saved presets, `git-sync` / `git-hook install|status|remove` / `commit list|link|unlink` for commit traceability (`Refs #N`, `Fixes #N`, `Closes #N`), `stats` for lead/cycle-time & actor throughput analytics, `events` for live workspace events, and `mcp [--manifest]` for the built-in zero-dependency stdio JSON-RPC 2.0 MCP server.
- **Search, context & sync-point commands:** Use `find [<QUERY>] [filters...]` to check existing issues, `context <N>` to load issue state plus extracted `[SYNC-POINT]` handoff comments, `comment append <N> <CID>` (or `comment edit --append`) to append logs/evidence, and `comment sync <N>` (or `comment add|edit --sync-point [--status <STATUS>]`) to maintain `[SYNC-POINT]` handoffs.
- **Subcommand help:** Run `python3 itrack/itrack.py <subcommand> --help` for exact flags on any individual command.

### AI Agent Operating Protocol (Mandatory Single Source of Truth Going Forward)

1. **All Project Work Lives in iTrack Going Forward (No Parallel Trackers):** Once bootstrapped, **ALL** work in the host project—every to-do item (`todo`), bug fix/hotfix/regression (`bug`), epic (`epic`), user story (`story`), subtask (`subtask`), feature (`feature`), improvement (`improvement`), engineering task (`task`), acceptance checklist, dependency, and agent-discovered follow-up—MUST be tracked, updated, and closed in iTrack. Do **not** maintain parallel `TODO.md`, `TASKS.md`, `ROADMAP.md`, or chat-only task lists.
2. **Triage First & Wait for Explicit User Go-Ahead:** Whenever the user submits a new change request, modifies an existing change, or adds a follow-up to an existing issue, FIRST create or update the matching issue(s) in iTrack (leaving queued work in `open` or updated), clearly report on screen which issue(s) were added or updated (with `#N`, type, status, priority, second-precision timestamp, and summary), and **pause to ask the user for go-ahead BEFORE starting implementation**. Once the user approves, move the issue(s) to `in_progress`, execute the work, record progress, and close them.
3. **Serve as the Human's Conversational Interface & Display Results Clearly on Screen:** When the human asks natural-language questions or gives instructions (e.g., *"List out the open issues"*, *"Add this as a new issue"*, *"Show me #5"*, *"List all comments"*, *"Show comment C-4"*, *"Mark #3 as resolved"*, *"What's next?"*), always run the corresponding `itrack.py ... --json` command(s) live (never answer from memory or ask the human to run CLI commands) and display clean, human-readable tables, lists (always including the issue `Status` column even on status-filtered lists, second-precision timestamps, and unique `C-<ID>` badges on comments), or confirmations directly on screen.
4. **Check Existing Issues & Update Status Lifecycle First:** Whenever the user asks for any work—starting new work, planning/breaking down epics/stories/subtasks, or continuing existing work—or when you discover a bug/follow-up mid-task, search and list existing issues first (`find`, `search`, `list`, `todo list`, `next`) and **first appropriately update the issue tracker status lifecycle**:
   - **New work:** First create the appropriate issue type (`epic`, `story`, `subtask`, `bug`, `feature`, `improvement`, `task`, or `todo`) in `open` (decomposing epics into stories/subtasks with `subissue add` / `--parent` and `checklist add`), then once the user gives the go-ahead move active work to `in_progress` (`itrack.py status <N> in_progress --json`, `claim <N>`, or `comment add ... --status in_progress`).
   - **Continuing work:** Load the connected issue (`context <N>` / `show <N>`) and transition its lifecycle status to `in_progress` (`itrack.py status <N> in_progress --json`, reopening with `reopen <N>` if closed, or passing `--status in_progress` on `comment add`/`comment append`) before performing work.
5. **Mandatory Creation Fields:** Issue numbers (`#1`, `#2`, ...) are always self-generated. A single-line `--summary` is mandatory and `--description` must be non-blank (or include an embedded `--image` / `--image-url`).
6. **Update Progress via Comments, Checklists, Commits & Ticket Lifecycle Status:** Keep every active ticket accurate by checking off `checklist` items, linking Git commits (`Refs #N` / `Fixes #N` / `Closes #N` + `git-sync`), adding/editing/appending progress comments (`comment add`, `comment edit`, `comment append`) with logs, screenshots, or files (`--attach`, `--image`, `attachment add`) as needed, AND transitioning the ticket's lifecycle status (`open`, `in_progress`, `in_review`, `blocked`, `on_hold`, `resolved`, `closed`, `canceled`) via `status`, `close`, `reopen`, or `--status`.
7. **Respect Disk Space Constraints & Exercise Proper Discretion:** Do **not** go overboard adding excessive progress comments, screenshots, or attachments that consume unnecessary disk space. Exercise proper discretion on when to add a new comment vs. edit/append an existing comment vs. skip commenting, when to upload screenshots or attachments, and which issue type best fits the work.
8. **Chronological `[SYNC-POINT]`, Exact Git Commit Hash & GitHub Release Traceability on Comments:** Whenever a change finishes or a meaningful sync point is reached, post a new chronological comment (preserving older checkpoints) combining a clear plain-English repo state summary with the exact full 40-char commit SHA, branch, and GitHub release tag/status (`comment add|sync ... --auto-git --release-tag vX.Y.Z --release-status released`) so another agent can automatically read issues (`context` / `show`) and resume seamlessly. When onboarding iTrack into a host project (with user alignment), record a standing note in `AGENTS.md` / `CLAUDE.md` directing future sessions to bootstrap via `itrack.py --self-learn` and track all work exclusively in iTrack.
9. **Host-Project Testing Tooling:** When onboarding onto a host project, detect its stack (Web/browser, Android, Python, Node/TS, etc.), identify missing unit/UI/platform testing tools, and prompt the user with a concise setup plan (or install automatically when pre-authorized / lightweight project-local dev deps), tracking the harness setup in iTrack.
10. **Do NOT Modify iTrack Source Code At All:** Never change, edit, patch, or touch any source code, entrypoints (`itrack.py`, `itrack-server.py`), or packaged `itrack_core` files of this iTrack system at all—treat iTrack strictly as an immutable tool and interact with it only via `itrack.py` CLI commands.

---

## Maintainer Release Build (From Source Repo)

To regenerate the compiled `.egg` release archive from the source repository:

```bash
python3 scripts/build_release.py
# Outputs dist/itrack-v1.5.0.zip with itrack_core compiled to sourceless .pyc inside itrack_core-1.5.0-py3.12.egg
# Pass --publish --repo ddastoor/itrack to upload to GitHub Releases.
```
