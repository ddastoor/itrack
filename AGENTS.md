# iTrack Workspace Rules (`itrack` Repository Only)

These rules apply **strictly to the `/home/dastoor/Projects/itrack` repository**.

## Dogfooding iTrack on This Repository (Single Source of Truth)

This repository dogfoods **iTrack** to track all of its own work (epics, stories, subtasks, bugs, features, improvements, tasks, and to-dos):

- **Pinned Dogfood Runner & Store:** Always operate the live dogfood workspace (`./itrack-issues/`) via the gitignored pinned release runner:
  `/home/dastoor/.venvs/itrack/bin/python -B .itrack-dogfood/itrack/itrack.py ... --json`
  *(If `.itrack-dogfood/` is missing on a fresh clone, unpack the latest `dist/itrack-v<VERSION>.zip` into `.itrack-dogfood/` and run `--init --json` + `git-hook install --json`.)*
- **NEVER Delete or Stage Dogfood Data:** `./itrack-issues/` and `.itrack-dogfood/` are intentional, live local directories ignored in `.gitignore`. NEVER delete them and NEVER `git add` them.
- **Track Every Change, Wait for Go-Ahead & Link Commits:** Whenever the user requests a new change, modifies an existing change, or adds a follow-up, first search existing issues (`find`/`list`/`next`), create or update the matching ticket(s) in `./itrack-issues/`, report on screen which issue(s) were added or updated (with `#N`, status, priority, timestamp, and summary), and **pause to ask for explicit user go-ahead before starting implementation** (unless the user already explicitly told you to go ahead). Once approved, move ticket(s) to `in_progress`, check off checklist items, post chronological milestone/`[SYNC-POINT]` comments with plain-English state + exact full commit SHA & GitHub release status (`--auto-git` / `--release-tag` / `--release-status`), transition status (`in_review`/`resolved`/`closed`), and reference `Refs #N` / `Fixes #N` / `Closes #N` in commit messages so `.git/hooks/post-commit` auto-links commits.
- **Immutability Exception (This Repo Only):** `--self-learn` forbids editing iTrack source files when dropped into *external host projects*. Inside *this* repository (`ddastoor/itrack`), modifying `itrack_core/`, `itrack.py`, `itrack-server.py`, and `scripts/` is the product work — still NEVER edit files inside `.itrack-dogfood/itrack/` directly; refresh `.itrack-dogfood/` from `dist/itrack-v<VERSION>.zip` after cutting a verified release.

## 100% CLI <-> Web UI <-> TUI Feature Parity (Hard Invariant)

- Every existing and new feature, command, filter, display field, or workflow change MUST maintain **100% three-way feature parity** across:
  1. Backing storage (`itrack_core/storage.py`) and canonical constants/validators (`itrack_core/models.py`),
  2. Local REST API (`itrack_core/api.py`) and MCP server (`itrack_core/mcp_server.py` where applicable),
  3. Headless CLI (`itrack_core/cli.py`, both `--json` and human-readable output),
  4. Browser Web UI (`itrack_core/ui.py`),
  5. Zero-Dependency Terminal TUI (`itrack_core/tui.py`),
  6. Self-discovery (`itrack_core/discovery.py`: `--options`, `--self-learn`, `FEATURES_CATALOG`), and
  7. Unit/CLI/TUI tests (`tests/unit_and_cli/`) plus Playwright E2E parity tests (`tests/ui_e2e/`).
- Never ship a CLI-only, Web-UI-only, or TUI-only user-facing capability without its matching counterparts across all three interfaces (except strictly terminal-only `--editor` which corresponds to the Web UI's rich-text editor and TUI inline input).

## Auto-Commit, Push, and Publish GitHub Release After Every Change

Whenever you finish making any change in this repository (code, documentation, tests, scripts, or project-local customizations), automatically verify, bump version, commit, push, and create a new GitHub Release before concluding the task.

Only skip this workflow when a turn is strictly read-only Q&A with zero repository modifications, or when the user explicitly tells you not to commit/release yet.

### Required Release Steps

1. **Run Verification Tests (`0` failures required)**
   - See [docs/testing.md](docs/testing.md) for the full quality stack (`ruff`, `mypy`, `bandit`, Hypothesis fuzzing, coverage, Playwright responsive/a11y E2E, and `scripts/verify_all.py`).
   - Always run the full unit & CLI test suite:
     `/home/dastoor/.venvs/itrack/bin/python -B -m pytest -p no:cacheprovider tests/unit_and_cli -v`
   - Also run the Playwright Web UI E2E suite whenever UI, REST API, server, storage, or CLI behavior changes:
     `/home/dastoor/.venvs/itrack/bin/python -B -m pytest -p no:cacheprovider tests/ui_e2e -v`

2. **Bump Version & Update Release Docs**
   - Bump `VERSION` in `itrack_core/models.py` (default: patch bump `X.Y.Z` -> `X.Y.(Z+1)` unless minor/major is requested).
   - Update matching `v<VERSION>`, `itrack-v<VERSION>.zip`, and `itrack_core-<VERSION>-py3.12.egg` references in `INSTALLATION-INSTRUCTIONS.md`.
   - Update `render_release_notes()` in `scripts/build_release.py` to summarize the changes in `v<VERSION>`.

3. **Build & Verify Release Bundle**
   - Run `/home/dastoor/.venvs/itrack/bin/python scripts/build_release.py` and confirm clean exit `0`.

4. **Stage Only Intentional Files**
   - Keep `./itrack-issues/` and `.itrack-dogfood/` intact and untracked (ignored via `.gitignore`).
   - Run `git add <explicit-paths>` naming ONLY intentional changed/added files (NEVER run `git add .` or `git add -A`, and NEVER stage `dist/`, `.workflow/`, `__pycache__/`, `itrack-issues/`, `.itrack-dogfood/`, or `.itrack_data/`).
   - Verify clean staging with `git status -s`.

5. **Commit, Tag, Push & Publish GitHub Release**
   - Commit to `main` (including `Refs #N` / `Fixes #N` / `Closes #N` when linked to dogfood tickets), create an annotated tag `v<VERSION>`, push `main` and `v<VERSION>`, and publish via `scripts/build_release.py`:
     ```bash
     git commit -m "<concise message> (v<VERSION>)" && \
     git tag -a v<VERSION> -m "iTrack v<VERSION>" && \
     git push origin main && \
     git push origin v<VERSION> && \
     /home/dastoor/.venvs/itrack/bin/python scripts/build_release.py --publish --repo ddastoor/itrack
     ```
   - Refresh `.itrack-dogfood/` from `dist/itrack-v<VERSION>.zip` and reinstall `git-hook` if needed so dogfooding stays pinned to the latest verified release.
   - Verify the live GitHub Release and clean working tree with `git status -s`, `git log -n 1 --decorate --oneline`, and `gh release list --repo ddastoor/itrack`.
