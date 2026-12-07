---
trigger: always_on
description: Auto-commit, push to origin/main, and publish a new GitHub Release whenever finishing a change in the iTrack repository.
---

# iTrack Auto-Commit, Push & GitHub Release Rule

This rule applies **only to this project** (`/home/dastoor/Projects/itrack`).

Whenever you finish making any repository change (code, docs, tests, scripts, or workspace customizations), automatically complete the full verification and GitHub Release workflow before giving your final answer (skip only on purely read-only Q&A turns with no repository modifications, or when the user explicitly requests holding commits/releases):

1. **Verify Tests (`0` failures required):**
   - Run `/home/dastoor/.venvs/itrack/bin/python -B -m pytest -p no:cacheprovider tests/unit_and_cli -v`.
   - Also run `/home/dastoor/.venvs/itrack/bin/python -B -m pytest -p no:cacheprovider tests/ui_e2e -v` whenever UI, REST API, server, storage, or CLI behavior changes.
2. **Bump Version & Update Release Notes:**
   - Bump `VERSION` in `itrack_core/models.py` (patch bump `X.Y.Z` -> `X.Y.(Z+1)` unless otherwise requested).
   - Update version/bundle strings in `INSTALLATION-INSTRUCTIONS.md`.
   - Update `render_release_notes()` in `scripts/build_release.py`.
3. **Build & Verify Release Bundle:**
   - Run `/home/dastoor/.venvs/itrack/bin/python scripts/build_release.py`.
4. **Stage Explicitly & Verify Tree:**
   - Keep `./itrack-issues/` and `.itrack-dogfood/` intact and untracked (ignored in `.gitignore`; never delete or stage them).
   - Run `git add <explicit-paths>` (never `git add .` / `git add -A`; never stage `dist/`, `.workflow/`, `__pycache__/`, `itrack-issues/`, `.itrack-dogfood/`, or `.itrack_data/`).
   - Confirm staged set via `git status -s`.
5. **Commit, Tag, Push & Publish Release:**
   - `git commit -m "<message> (v<VERSION>)"` (include `Refs #N` / `Fixes #N` / `Closes #N` for tracked dogfood tickets)
   - `git tag -a v<VERSION> -m "iTrack v<VERSION>"`
   - `git push origin main && git push origin v<VERSION>`
   - `/home/dastoor/.venvs/itrack/bin/python scripts/build_release.py --publish --repo ddastoor/itrack`
   - Refresh `.itrack-dogfood/` from `dist/itrack-v<VERSION>.zip` when releasing new versions.
   - Confirm via `git status -s`, `git log -n 1 --decorate --oneline`, and `gh release list --repo ddastoor/itrack`.
