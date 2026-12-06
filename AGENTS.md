# iTrack Workspace Rules (`itrack` Repository Only)

These rules apply **strictly to the `/home/dastoor/Projects/itrack` repository**.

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
   - Ensure stray test/data artifacts (e.g., `itrack-issues/`) do not exist in the repo root.
   - Run `git add <explicit-paths>` naming ONLY intentional changed/added files (NEVER run `git add .` or `git add -A`, and NEVER stage `dist/`, `.workflow/`, `__pycache__/`, `itrack-issues/`, or `.itrack_data/`).
   - Verify clean staging with `git status -s`.

5. **Commit, Tag, Push & Publish GitHub Release**
   - Commit to `main`, create an annotated tag `v<VERSION>`, push `main` and `v<VERSION>`, and publish via `scripts/build_release.py`:
     ```bash
     git commit -m "<concise message> (v<VERSION>)" && \
     git tag -a v<VERSION> -m "iTrack v<VERSION>" && \
     git push origin main && \
     git push origin v<VERSION> && \
     /home/dastoor/.venvs/itrack/bin/python scripts/build_release.py --publish --repo ddastoor/itrack
     ```
   - Verify the live GitHub Release and clean working tree with `git status -s`, `git log -n 1 --decorate --oneline`, and `gh release list --repo ddastoor/itrack`.
