# iTrack v2.3.1 — Installation & Two-Mode Agent Bootstrap Guide

This bundle (`itrack-v2.3.1.zip`) provides a self-contained, local-first issue tracker (**iTrack**) with **100% three-way feature parity** across its headless CLI (`itrack.py`), zero-dependency stdlib curses Terminal TUI (`itrack.py tui`), built-in stdio MCP server (`itrack.py mcp`), REST API, and optional Web UI (`itrack-server.py`).

iTrack operates in **two modes**:
- **Mode 1 — Bootstrap Mode (First-Time Drop-In):** Unpack `itrack-v2.3.1.zip` into `./itrack/` in your host project, start by running **`python3 itrack/itrack.py` with zero arguments** to walk the self-discovery ladder (`itrack.py` -> `--help` -> `--self-learn`), run `python3 itrack/itrack.py --init --json`, install host-repo Continuation Mode instructions (`python3 itrack/itrack.py onboard install --json`), migrate any existing legacy trackers (`TODO.md`, `POTENTIAL.md`, `TASKS.md`, `ROADMAP.md`, `SYNCPOINT.md`) into iTrack, initialize the ever-open singleton `repo` Captain's Log (`python3 itrack/itrack.py repo --ensure --json`), and **check BOTH `./itrack/` and `./itrack-issues/` into the host project's Git repository**.
- **Mode 2 — Continuation Mode (Every New Agent, New Session, or New Machine):** The host repository already contains `./itrack/itrack.py`, `./itrack-issues/`, and fenced Continuation Mode instructions in `AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`, `GEMINI.md`, and `.cursor/rules/itrack.mdc`. Any fresh agent inspecting the repo runs **`python3 itrack/itrack.py` with zero arguments first** (`itrack.py` -> `--help` -> `--self-learn`, or `--self-learn --compact` in tight-stdout shells), runs `python3 itrack/itrack.py resume --json` to scan active issues & `[SYNC-POINT]` handoffs, keeps `./itrack/` strictly immutable, and commits updated `./itrack-issues/` state to Git whenever issues/comments/data change.

---

## Bundle Contents (`itrack/`)

| Path | Purpose |
| :--- | :--- |
| `itrack/INSTALLATION-INSTRUCTIONS.md` | This agent & human bootstrap guide |
| `itrack/itrack.py` | CLI entrypoint (automatically loads `itrack_core-*.egg` and runs on Python stdlib) |
| `itrack/itrack-server.py` | Local Web UI & REST API HTTP server entrypoint |
| `itrack/itrack-requirements.txt` | Optional runtime packages for Web UI / HTTP server mode |
| `itrack/itrack_core-2.3.1-py3.12.egg` | Precompiled sourceless `.pyc` bytecode `.egg` bundle of `itrack_core` (loaded automatically via Python `zipimport`) |

---

## Prerequisites

- **Python `3.10`–`3.13`** (with standard-library `sqlite3` / FTS5 enabled). The bundle ships a precompiled `.egg` (`itrack_core-2.3.1-py3.12.egg` / matching host Python tag) **plus** an embedded `EGG-INFO/universal_core.zlib` fallback loader (`_UniversalEggFinder`), so `itrack.py` and `itrack-server.py` run seamlessly across Python `3.10`, `3.11`, `3.12`, and `3.13` on **Linux, macOS, and Windows**.
- Zero external databases, cloud credentials, or network access required.

---

## Mode 1 — Bootstrap Procedure (6 Steps)

### Step 1 — Unpack Into the Target Project & Keep Tracked in Git
Download `itrack-v2.3.1.zip` from `ddastoor/itrack` Releases (**do NOT `git clone ddastoor/itrack` into `./itrack/`**) and extract it in the target project's root directory (this creates `./itrack/`):

```bash
# Option A (with GitHub CLI `gh`):
gh release download --repo ddastoor/itrack --pattern 'itrack-v*.zip' --dir .
unzip -o itrack-v2.3.1.zip
rm -f itrack-v2.3.1.zip

# Option B (without `gh` — pure curl + python3 stdlib):
URL=$(curl -fsSL https://api.github.com/repos/ddastoor/itrack/releases/latest | python3 -c "import json,sys; print(next(a['browser_download_url'] for a in json.load(sys.stdin)['assets'] if a['name'].endswith('.zip')))")
curl -fsSL -o itrack-latest.zip "$URL" && unzip -o itrack-latest.zip && rm -f itrack-latest.zip
```

**Important Checked-In Repo Philosophy:** Once dropped into a host project, **BOTH `./itrack/` AND `./itrack-issues/` MUST be checked into the host project's Git repository** as part of the project so every teammate, machine, and future AI agent session inherits the exact tracker runtime and database. Do **not** add `itrack/` or `itrack-issues/` to the host repo's `.gitignore` (only ignore optional `.venv-itrack/`; ephemeral server/WAL runtime files inside `itrack-issues/` are automatically ignored by `itrack-issues/.gitignore` created during `--init`).

---

### Step 2 — Choose Python Environment (Headless CLI vs. Full Web UI)

1. **Immediate Headless CLI & Interactive Terminal TUI Mode (Zero `pip install` Required):**
   Self-discovery (`itrack.py`, `--help`, `--options`, `--self-learn`), workspace initialization (`--init`), repo onboarding (`onboard`), headless CLI issue operations & unified search, the **zero-dep stdlib curses Terminal TUI (`itrack.py tui` across 7 full-parity views: `Resume`, `Issues`, `Board`, `Detail`, `Comments`, `Ops`, `Search`, plus `--snapshot`)**, and the built-in stdio MCP server (`itrack.py mcp`) run out-of-the-box on Python `3.10`–`3.13` standard library alone. Jump straight to **Step 3** using `python3 itrack/itrack.py`.

2. **Full CLI + Web UI HTTP Server Mode (Recommended When Humans Need the Browser UI):**
   Create a dedicated virtual environment (or reuse the target project's existing `.venv`, keeping `.venv-itrack/` gitignored) and install `itrack-requirements.txt` (`fastapi`, `uvicorn`, `pydantic`, `python-multipart`, `httpx`, `markdown-it-py`):

   ```bash
   python3 -m venv .venv-itrack
   .venv-itrack/bin/pip install -r itrack/itrack-requirements.txt
   ```

   From this point onward, invoke `.venv-itrack/bin/python itrack/itrack.py ...` (or activate `.venv-itrack`).

---

### Step 3 — Run the Zero-Argument Self-Discovery & Self-Learning Ladder (Mandatory)

From the target project's root directory, **always start with zero arguments** (`python3 itrack/itrack.py`) and walk the discovery ladder to learn all commands, JSON contracts, and rules:

```bash
# 1. Zero-argument entry point (prints next step, writes nothing to disk)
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

# 3A. AI Agents — read the truncation-safe autonomous operating prompt (~20 KB):
python3 itrack/itrack.py --self-learn
# Tight-stdout shell? Emit the ultra-dense ~5 KB core contract:
python3 itrack/itrack.py --self-learn --compact
# Want the exhaustive --options manual appended as well?
python3 itrack/itrack.py --self-learn --full
# (Or add --json for structured programmatic parsing)
python3 itrack/itrack.py --self-learn --json

# 3B. Humans — view the exhaustive CLI reference manual:
python3 itrack/itrack.py --options

# 3C. Optional MCP Client Configs (.mcp.json, .vscode/mcp.json, Claude Code & Codex CLI):
python3 itrack/itrack.py mcp --config
```

---

### Step 4 — Initialize & Verify the Git-Safe Project Issue Store (`--init`)

Run `--init` from the target project's working directory to create and verify the backing store (defaults to `./itrack-issues`, or override via `--data-dir <PATH>` / `ITRACK_DATA_DIR=<PATH>`):

```bash
python3 itrack/itrack.py --init --json
```

Verify the JSON response reports `"ok": true`, `"initialized": true`, and `"verified": true`.

- **Important:** `--init` is an **option flag** (`itrack.py --init`), **not** a positional subcommand (omitting `--` exits `1`).
- **Git-Safe Store Hygiene:** `--init` automatically writes `itrack-issues/.gitignore` ignoring **only** ephemeral runtime & transient SQLite journal files (`server.pid`, `server.json`, `server.log`, `server.lock`, `itrack.db-wal`, `itrack.db-shm`, `itrack.db-journal`), while `IssueStore.close()` runs `PRAGMA wal_checkpoint(TRUNCATE)` so `itrack.db`, `.itrack-marker.json`, and `assets/` are always clean and complete for `git commit`.
- **Ownership Provenance Guard:** `--init` writes `.itrack-marker.json` and SQLite `itrack_meta` ownership records. Re-running `--init` on an existing iTrack workspace is safe and idempotent (`"already_initialized": true`). If the target directory is already non-empty and was **not** created by iTrack, iTrack rejects it cleanly with `ConflictError` (`exit_code = 1`, `"error": "foreign_directory"`) without modifying files—pass a clean `--data-dir <PATH>` instead.

---

### Step 5 — Wire Continuation Mode Repo Instructions (`onboard install`) & Check Into Git

Install the non-destructive fenced Continuation Mode instructions into the host repository (`AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`, `GEMINI.md`, and `.cursor/rules/itrack.mdc` by default; pass `--files` to customize):

```bash
python3 itrack/itrack.py onboard install --json
python3 itrack/itrack.py onboard status --json
```

Then commit the entire dropped-in iTrack system into the host repo so future sessions and machines enter **Continuation Mode** automatically:

```bash
git add itrack/ itrack-issues/ AGENTS.md CLAUDE.md .github/copilot-instructions.md GEMINI.md .cursor/rules/itrack.mdc
git commit -m "Bootstrap iTrack issue tracker and Continuation Mode instructions"
```

---

### Step 6 — Verify Readiness, Resume Check & Optional Background Web UI Server

Verify headless listing and workspace resume scanning work:

```bash
python3 itrack/itrack.py list --json
python3 itrack/itrack.py resume --json
```

If Web UI dependencies were installed in Step 2, you can start, inspect, and stop the local Web UI server directly from `itrack.py`:

```bash
.venv-itrack/bin/python itrack/itrack.py server start --host 127.0.0.1 --port 8000 --json
.venv-itrack/bin/python itrack/itrack.py server status --json
.venv-itrack/bin/python itrack/itrack.py server stop --json
```

Use `--port 0` on `server start` to automatically bind an available ephemeral port and read the assigned `"url"` from the JSON output.

---

## Mode 2 — Continuation Mode (Every Subsequent Session or New Machine)

When a new AI agent opens a repository that already has `./itrack/itrack.py` and `./itrack-issues/` checked in:
1. Run `python3 itrack/itrack.py` with **zero arguments** -> `--help` -> `--self-learn`.
2. Immediately run `python3 itrack/itrack.py resume --json` to scan all active issues and `[SYNC-POINT]` resume instructions, present a concise resume briefing (`#N`, `Status`, `C-<ID>`, timestamp, Git SHA, next step), and confirm with the user before resuming work.
3. Whenever any issue, comment, attachment, checklist, or status changes, stage and commit the updated `./itrack-issues/` files into the host repository so every machine stays synchronized.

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
- **Context-Aware Comment & Embedded-Image Viewing:** Every image/attachment in JSON outputs includes `local_path`, `file_url` (`file:///...`), and live `http_url` (when the Web UI server is running). Pass `--display auto|cli|markdown|ide` and `--open-images` on `show`, `context`, `resume`, `comment list`, and `comment show`, or run `itrack.py asset open <ASSET_ID>` to open an image in the OS viewer/browser; in the Web UI, click any embedded image to open the click-to-zoom lightbox viewer.
- **Workspace Resume, Onboarding, Board, Dependency DAG, Saved Views, Git Traceability, Stats, Events & MCP:** Use `resume [--all]` to scan active issues & `[SYNC-POINT]` resume handoffs, `onboard status|install|remove` to manage Continuation Mode instructions in `AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`, and `GEMINI.md`, `board [--group-by priority|milestone|assignee]` for Kanban views, `graph <N>` for dependency DAGs, `view list|create|edit|show|run|delete` for saved presets, `git-sync` / `git-hook install|status|remove` / `commit list|link|unlink` for commit traceability (`Refs #N`, `Fixes #N`, `Closes #N`), `stats` for lead/cycle-time & actor throughput analytics, `events` for live workspace events, and `mcp [--manifest]` for the built-in zero-dependency stdio JSON-RPC 2.0 MCP server.
- **Search, context & sync-point commands:** Use `find [<QUERY>] [filters...]` to check existing issues, `context <N>` to load issue state plus extracted `[SYNC-POINT]` handoff comments, `comment append <N> <CID>` (or `comment edit --append`) to append logs/evidence, and `comment sync <N>` (or `comment add|edit --sync-point [--status <STATUS>]`) to maintain `[SYNC-POINT]` handoffs.
- **Subcommand help:** Run `python3 itrack/itrack.py <subcommand> --help` for exact flags on any individual command.

### AI Agent Operating Protocol (Mandatory Single Source of Truth Going Forward)

1. **Two-Mode Persistence & Checked-In Git Tracking:** In **Bootstrap Mode**, unpack `itrack/` into the host repo, start from zero-arg `python3 itrack/itrack.py`, run `--init --json` and `onboard install --json`, and check BOTH `itrack/` and `itrack-issues/` into Git. In **Continuation Mode** (every new session/machine), always start by running zero-arg `python3 itrack/itrack.py` -> `--help` -> `--self-learn`, immediately run `resume --json`, and commit updated `itrack-issues/` files whenever issue tracker data changes.
2. **All Project Work Lives in iTrack Going Forward (No Parallel Trackers):** Once bootstrapped, **ALL** work in the host project—every to-do item (`todo`), bug fix/hotfix/regression (`bug`), epic (`epic`), user story (`story`), subtask (`subtask`), feature (`feature`), improvement (`improvement`), engineering task (`task`), acceptance checklist, dependency, and agent-discovered follow-up—MUST be tracked, updated, and closed in iTrack. Do **not** maintain parallel `TODO.md`, `TASKS.md`, `ROADMAP.md`, or chat-only task lists.
3. **Triage First & Wait for Explicit User Go-Ahead:** Whenever the user submits a new change request, modifies an existing change, or adds a follow-up to an existing issue, FIRST create or update the matching issue(s) in iTrack (leaving queued work in `open` or updated), clearly report on screen which issue(s) were added or updated (with `#N`, type, status, priority, second-precision timestamp, and summary), and **pause to ask the user for go-ahead BEFORE starting implementation**. Once the user approves, move the issue(s) to `in_progress`, execute the work, record progress, and close them.
4. **Serve as the Human's Conversational Interface & Context-Aware Visual Comment Rendering:** When the human asks natural-language questions or wants to go through issues or comments, always run live `itrack.py ... --json` commands and display clean, structured results directly on screen (always including the issue `Status` column, second-precision UTC timestamps, and unique `C-<ID>` badges). When displaying comments in an Agentic IDE (Antigravity, Claude Code, Cursor, etc.), render structured Markdown comment cards and display embedded images visually where supported PLUS clickable `[View image: <alt>](file:///abs/path)` links; on plain terminals use clickable `file://` / OSC-8 links or `itrack.py asset open <ID>`; in the Web UI embedded images open in the click-to-zoom lightbox.
5. **Check Existing Issues, Exercise Full Discretion Over Issue Types & Decomposition, and Update Status Lifecycle First:** Whenever the user asks for any work—starting new work, planning/breaking down epics/stories/subtasks, or continuing existing work—or when you discover a bug/follow-up mid-task, search and list existing issues first (`find`, `search`, `list`, `todo list`, `next`, `resume`) and **first appropriately update the issue tracker status lifecycle**:
   - **Full Discretion Over Type & Breakdown:** The agent has **full discretion** on every change request to pick the most fitting issue type (`epic`, `story`, `subtask`, `bug`, `feature`, `improvement`, `task`, or `todo`) and decide whether to track it as a single focused ticket (with optional `checklist` items) or break larger work into an `epic` containing child `story`/issue sub-issues and granular `subtask` breakdowns (`subissue add` / `--parent <N>` + `link add` dependencies) as it sees fit.
   - **New work:** First create the chosen issue(s) in `open`, then once approved move active work to `in_progress` (`itrack.py status <N> in_progress --json`, `claim <N>`, or `comment add ... --status in_progress`).
   - **Continuing work:** Load the connected issue (`context <N>` / `show <N>`) and transition its lifecycle status to `in_progress` before performing work.
6. **Mandatory Creation Fields:** Issue numbers (`#1`, `#2`, ...) are always self-generated. A single-line `--summary` is mandatory and `--description` must be non-blank (or include an embedded `--image` / `--image-url`).
7. **Update Progress via Comments, Checklists, Commits & Ticket Lifecycle Status:** Keep every active ticket accurate by checking off `checklist` items, linking Git commits (`Refs #N` / `Fixes #N` / `Closes #N` + `git-sync`), adding/editing/appending progress comments (`comment add`, `comment edit`, `comment append`) with logs, screenshots, or files (`--attach`, `--image`, `attachment add`) as needed, AND transitioning the ticket's lifecycle status (`open`, `in_progress`, `in_review`, `blocked`, `on_hold`, `resolved`, `closed`, `canceled`) via `status`, `close`, `reopen`, or `--status`.
8. **Respect Disk Space Constraints & Exercise Proper Discretion:** Do **not** go overboard adding excessive progress comments, screenshots, or attachments that consume unnecessary disk space. Exercise proper discretion on when to add a new comment vs. edit/append an existing comment vs. skip commenting, when to upload screenshots or attachments, and which issue type best fits the work.
9. **Post-Release Extreme Traceability (GitHub, GitLab & Any VCS), Abrupt Interruption `[SYNC-POINT]` & Next-Session `resume`:** **After every release** on GitHub, GitLab, Bitbucket, Codeberg/Gitea/Forgejo, or any other VCS/release hosting system, post a **new chronological release comment** on every shipped issue recording the exact release version/tag (`--release-tag vX.Y.Z`), `--release-status released`, direct clickable release URL (`--release-url`, auto-derived by `--auto-git` for GitHub/GitLab/Bitbucket/Codeberg/Gitea or supplied explicitly for custom hosts), and exact full 40-char commit SHA/branch/commit URL. Likewise, whenever a meaningful sync point is reached OR ongoing work is paused/interrupted (stopping for the day, machine restart, handoff), post a new chronological `[SYNC-POINT]` comment capturing completed work, modified files & Git SHA/branch, verification state, exact next step, and blockers; keep ongoing issues `in_progress` (or `on_hold` only if explicitly parked); and commit `itrack-issues/` cleanly. On the next session, immediately run `itrack.py resume --json` to scan all active issues & `[SYNC-POINT]` comments, present a resume briefing, and confirm before resuming.
10. **Persist Caveats, Known Limitations & Forward-Looking Notes as Issue Comments:** Anything noteworthy you tell the human user in chat—caveats, known limitations, non-obvious edge cases, config/environment gotchas, design trade-offs, or hints for taking the work forward—MUST also be persisted as a comment on that issue (bundled under `### Caveats, Known Limitations & Notes for Future Work` inside the milestone/`[SYNC-POINT]` comment or as a concise mid-task comment; skip boilerplate when no caveats exist).
11. **Host-Project Testing Tooling:** When onboarding onto a host project, detect its stack (Web/browser, Android, Python, Node/TS, etc.), identify missing unit/UI/platform testing tools, and prompt the user with a concise setup plan (or install automatically when pre-authorized / lightweight project-local dev deps), tracking the harness setup in iTrack.
12. **Do NOT Modify iTrack Source Code At All:** Never change, edit, patch, or touch any source code, entrypoints (`itrack.py`, `itrack-server.py`), or packaged `itrack_core` files of this iTrack system at all—treat iTrack strictly as an immutable tool and interact with it only via `itrack.py` CLI commands.

---

## Maintainer Release Build (From Source Repo)

To regenerate the compiled `.egg` release archive from the source repository:

```bash
python3 scripts/build_release.py
# Outputs dist/itrack-v1.8.0.zip with itrack_core compiled to sourceless .pyc inside itrack_core-1.8.0-py3.12.egg
# Pass --publish --repo ddastoor/itrack to upload to GitHub Releases.
```
