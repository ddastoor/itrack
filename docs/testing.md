# iTrack Testing & Zero-Bug Quality Strategy

iTrack uses a layered verification architecture designed to keep CLI, REST API, SQLite/FTS5 storage, stdio MCP server, Web UI, and multi-Python sourceless `.egg` releases bug-free.

## Testing & Quality Stack (`requirements-dev.txt` + `pyproject.toml`)

| Layer | Tool | Scope |
| :--- | :--- | :--- |
| **Lint & Py3.10 Syntax** | `ruff` (`target-version = "py310"`) | Dead code, bugbear, unused imports, and Python 3.10 syntax safety for universal `.egg` loading |
| **Static Type Safety** | `mypy` | Full static typing across `itrack.py`, `itrack-server.py`, `itrack_core/`, and `scripts/` |
| **Security Audit** | `bandit` | Static vulnerability audit (`-lll` zero High-severity gate) |
| **Unit, Domain & CLI Parity** | `pytest` + `pytest-xdist` | 160+ spec-anchored unit, REST API, CLI, server lifecycle, MCP, and twin-store parity tests |
| **Property Fuzzing & WAL Stress** | `hypothesis` + `ThreadPoolExecutor` | Adversarial XSS/Markdown fuzzing (CommonMark + stdlib fallback), validator contract fuzzing, stateful SQLite/FTS5/export-import state machine (`PRAGMA integrity_check` + `foreign_key_check`), MCP framing fuzzing, and 8-worker WAL atomic claim stress |
| **Code Coverage** | `coverage` + `pytest-cov` | Line & branch coverage across `itrack_core/` (enforced `--cov-fail-under=65` in-process; core domain/storage/API/richtext modules sit at `75%–100%` while `cli.py` is additionally exercised via subprocess CLI runs) |
| **Browser E2E, Responsive & A11y** | `playwright` (Chromium) | 33 end-to-end tests covering every Web UI flow, CLI↔UI live parity, SSE sync, Desktop/Tablet/Mobile × Light/Dark layout/screenshot audit, browser back/forward history, zero console/HTTP errors, and accessibility invariants |
| **Release Packaging Verification** | `scripts/build_release.py` | End-to-end verification of sourceless `.egg` (`zipimport`), `_UniversalEggFinder` fallback, bare stdlib CLI (`python3 -s`), and live background server |
| **Continuous Integration** | `.github/workflows/ci.yml` | Automated matrix across Python `3.10`, `3.11`, `3.12`, and `3.13` + Playwright Chromium E2E on every push/PR |

## Commands

```bash
# 1. Install dev/testing tools
pip install -r requirements-dev.txt
python -m playwright install chromium

# 2. Run the full local zero-bug verification gate (lint + types + security + parallel unit/fuzz/coverage + UI E2E + .egg build)
python scripts/verify_all.py

# 3. Fast inner-loop gate (skips Playwright browser E2E & .egg packaging)
python scripts/verify_all.py --quick

# 4. Individual targeted layers
ruff check itrack.py itrack-server.py itrack_core scripts
mypy
bandit -c pyproject.toml -r itrack.py itrack-server.py itrack_core scripts -lll -q
python -B -m pytest -p no:cacheprovider -n auto --cov=itrack_core --cov-report=term-missing tests/unit_and_cli
python -B -m pytest -p no:cacheprovider tests/unit_and_cli/test_property_fuzz_and_stress.py -v
python -B -m pytest -p no:cacheprovider tests/ui_e2e -v
python -B -m pytest -p no:cacheprovider tests/ui_e2e/test_responsive_a11y_and_visual_e2e.py -v
```
