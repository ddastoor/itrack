# iTrack — Self-Discoverable Drop-In Issue Tracker for AI Agents & Humans

**iTrack** (`ddastoor/itrack`) is a self-contained, local-first SQLite + FTS5 + local-asset issue tracker built for **both AI coding agents and humans**, with **100% feature parity** across its headless CLI (`itrack.py`), zero-dependency stdlib curses Terminal TUI (`itrack.py tui`), built-in stdio MCP server (`itrack.py mcp`), REST API, and local Web UI (`itrack-server.py`).

---

## Core Philosophy: Two Modes (Bootstrap Mode & Continuation Mode)

iTrack is designed to live **inside** your project's Git repository once dropped in, operating cleanly in two modes:

### Mode 1 — Bootstrap Mode (First-Time Drop-In Into a Host Project)

When a user tells an AI agent in a brand-new project:
> *"From now on, use the issue tracker at `ddastoor/itrack`."*

The agent executes **Bootstrap Mode** once:

1. **Download and unpack the latest release bundle (`itrack-v2.4.0.zip`) into `./itrack/` at the host project root:**
   > **Important — Do NOT `git clone ddastoor/itrack` into `./itrack/`.** Always download the compiled release zip (`itrack-v*.zip`) from GitHub Releases so you drop in the clean, sourceless `.egg` runtime bundle without nested `.git` history or test suites.

   ```bash
   # Option A (with GitHub CLI `gh`):
   gh release download --repo ddastoor/itrack --pattern 'itrack-v*.zip' --dir .
   unzip -o itrack-v*.zip
   rm -f itrack-v*.zip

   # Option B (without `gh` — pure curl + python3 stdlib):
   URL=$(curl -fsSL https://api.github.com/repos/ddastoor/itrack/releases/latest | python3 -c "import json,sys; print(next(a['browser_download_url'] for a in json.load(sys.stdin)['assets'] if a['name'].endswith('.zip')))")
   curl -fsSL -o itrack-latest.zip "$URL" && unzip -o itrack-latest.zip && rm -f itrack-latest.zip
   ```

2. **Bootstrap self-learning by running `itrack.py` with ZERO arguments FIRST (Mandatory):**
   ```bash
   python3 itrack/itrack.py
   # -> Run:
   #        itrack.py --help

   python3 itrack/itrack.py --help
   # -> Run
   #        - itrack.py --options      ;; if you are a human
   #        - itrack.py --self-learn   ;; if you are an agent.

   python3 itrack/itrack.py --self-learn           # Truncation-safe ~20 KB full playbook (or --compact ~5 KB / --full)
   ```
   *(Zero `pip install` needed — self-discovery, full headless CLI, Terminal TUI, and stdio MCP run out-of-the-box on Python 3.10–3.13 stdlib. Need MCP client setup? Run `python3 itrack/itrack.py mcp --config` for ready-to-drop `.mcp.json`, `.vscode/mcp.json`, Claude Code, and Codex CLI snippets.)*

3. **Initialize the Git-safe project issue store (`./itrack-issues/`):**
   ```bash
   python3 itrack/itrack.py --init --json
   ```
   This creates `./itrack-issues/` with `.itrack-marker.json`, `itrack.db`, `assets/`, and a Git-safe `itrack-issues/.gitignore` that ignores **only** ephemeral server/WAL sidecar files (`server.pid`, `server.json`, `server.log`, `server.lock`, `itrack.db-wal`, `itrack.db-shm`, `itrack.db-journal`) while keeping `itrack.db`, `.itrack-marker.json`, and `assets/` cleanly tracked in Git.

4. **Install Continuation Mode instructions, migrate legacy tracking files & initialize the singleton `repo` Captain's Log:**
   ```bash
   python3 itrack/itrack.py onboard install --json
   python3 itrack/itrack.py repo --ensure --json
   ```
   This non-destructively adds a fenced Continuation Mode block (`<!-- BEGIN ITRACK CONTINUATION INSTRUCTIONS --> ... <!-- END ITRACK CONTINUATION INSTRUCTIONS -->`) into `AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`, `GEMINI.md`, and `.cursor/rules/itrack.mdc` (with `alwaysApply: true` YAML frontmatter) by default — covering Antigravity, Claude Code, Codex, OpenCode, Windsurf, GitHub Copilot, Gemini CLI, and Cursor (configurable via `--files`). During first-time Bootstrap Mode, the agent also scans and migrates any existing `TODO.md`, `POTENTIAL.md`, `TASKS.md`, `ROADMAP.md`, or `SYNCPOINT.md` files into iTrack and uses iTrack exclusively going forward.

5. **Check the ENTIRE dropped-in iTrack system into the host project's Git repository:**
   ```bash
   git add itrack/ itrack-issues/ AGENTS.md CLAUDE.md .github/copilot-instructions.md GEMINI.md .cursor/rules/itrack.mdc
   git commit -m "Bootstrap iTrack issue tracker and Continuation Mode instructions"
   ```
   Once dropped in, `itrack/` (`itrack.py`, `itrack-server.py`, `itrack_core-*.egg`, `itrack-requirements.txt`, `INSTALLATION-INSTRUCTIONS.md`) and `itrack-issues/` become a versioned part of the host project. **Do NOT add `itrack/` or `itrack-issues/` to the host repo's `.gitignore`** (only `.venv-itrack/` if you create a local venv for the Web UI).

---

### Mode 2 — Continuation Mode (Every New Agent, New Session, or New Machine)

Whenever any new agent opens the host repository later — on a fresh session or a completely different machine — the checked-in `AGENTS.md` / `CLAUDE.md` / `.github/copilot-instructions.md` / `GEMINI.md` / `.cursor/rules/itrack.mdc` instructions immediately tell it:

1. **iTrack is already here:** `./itrack/itrack.py` and `./itrack-issues/` are already checked into the repo. Do **not** re-download iTrack and **never** modify any file inside `./itrack/`.
2. **Always run `python3 itrack/itrack.py` with zero arguments first** (`itrack.py` -> `--help` -> `--self-learn`) to learn the exact commands, JSON contracts, and operating rules.
3. **Run `python3 itrack/itrack.py resume --json` right after self-learning** to scan all active issues and surface any `[SYNC-POINT]` interruption/handoff resume instructions before continuing work.
4. **Commit updated `itrack-issues/` state on every change:** Whenever issues, comments, checklists, attachments, or statuses are added, updated, or deleted, commit the updated `./itrack-issues/` files into the host repo so every session and machine stays in sync.
5. **Post a chronological `[SYNC-POINT]` resume comment on pause/interruption** (with exact Git commit SHA via `--auto-git`, modified files, verification state, and next steps) and commit `itrack-issues/` before stopping.

---

## Zero-Dependency Terminal TUI (Instant SSH/tmux Dashboard)

Launch the interactive 6-view stdlib `curses` dashboard (`1:Resume`, `2:Issues`, `3:Board`, `4:Detail`, `5:Comments`, `6:Ops`) with **100% CLI ↔ Web GUI ↔ TUI feature parity** without installing any extra packages or starting an HTTP server:

```bash
python3 itrack/itrack.py tui
python3 itrack/itrack.py tui --view board
python3 itrack/itrack.py tui --issue 1
# Non-interactive snapshot (safe for pipes, CI, and AI agents):
python3 itrack/itrack.py tui --snapshot --view resume --json
```

---

## v2.0 Agentic Superpowers (100% CLI ↔ Web GUI ↔ TUI Parity)

- **Singleton Ever-Open `repo` Captain's Log (`repo --ensure`)**: Protected ever-open repository status/release log pinned in `resume` and excluded from work queues/lead-time stats.
- **Git & Multi-Worktree Superpowers**: Human-diffable JSONL ledger (`ledger sync|status|rebuild`), zero-conflict 3-way Git merge driver (`merge-driver install|run`), SHA-256 asset dedup & disk-budget GC (`gc`), and SHA-256-verified self-upgrader (`upgrade --check|--zip`).
- **Multi-Agent & Swarm Coordination**: Timed claim leases (`claim --ttl`), heartbeats (`heartbeat`), stale-claim recovery (`reap-stale`), declared file ownership globs (`--scope`, `scope`, `next --avoid-scope-conflicts`, `claim --strict-scopes`), and human review gates (`review request|approve|changes-requested`).
- **Proof-of-Work & Visual Evidence**: Structured verification ledger (`verify record|run|list`), optional close gates (`--require-checklist-complete`, `--require-green-verify`, `--require-approved`), auto `git diff --stat` on comments (`--diff-stat`), and interactive Before/After Comparison Slider in the Web UI lightbox.
- **LLM Context & Institutional Memory**: Token-budgeted compact context packer (`context <N> --compact --max-tokens 1500`), first-class typed comment tags (`--tag decision|caveat|blocker|release|sync-point|verification|review`), and FTS5 + Jaccard duplicate/similar detector (`similar`, `create --check-duplicates`).
- **Automation, Diagnostics & Remote Bridge**: Workspace health doctor (`doctor [--fix]`), release changelog generator (`changelog --since ...`), reusable issue templates (`template seed|create`, `create --template`), and opt-in GitHub/GitLab remote bridge (`remote status|link|pull|push`).

---

## Optional Local Web UI (100% CLI ↔ TUI ↔ Web UI Feature Parity)

```bash
python3 -m venv .venv-itrack
.venv-itrack/bin/pip install -r itrack/itrack-requirements.txt
.venv-itrack/bin/python itrack/itrack.py server start --host 127.0.0.1 --port 8000 --json
```

See [INSTALLATION-INSTRUCTIONS.md](INSTALLATION-INSTRUCTIONS.md) for the complete drop-in installation guide and [SPEC.md](SPEC.md) for the full technical specification.
