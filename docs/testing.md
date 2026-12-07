# iTrack Testing & Zero-Bug Quality Strategy

iTrack uses a layered verification architecture designed to keep CLI, REST API, SQLite/FTS5 storage, stdio MCP server, Web UI, and multi-Python sourceless `.egg` releases bug-free.

## Testing & Quality Stack (`requirements-dev.txt` + `pyproject.toml`)

| Layer | Tool | Scope |
| :--- | :--- | :--- |
| **Lint & Py3.10 Syntax** | `ruff` (`target-version = "py310"`) | Dead code, bugbear, unused imports, and Python 3.10 syntax safety for universal `.egg` loading |
| **Static Type Safety** | `mypy` | Full static typing across `itrack.py`, `itrack-server.py`, `itrack_core/`, and `scripts/` |
| **Security & CVE Audits** | `bandit` + `pip-audit` | Static vulnerability audit (`-lll` zero High-severity gate) + OSV/PyPI dependency CVE scanning |
| **Dead-Code Analysis** | `vulture` (`--min-confidence 80`) | High-confidence unreachable / unused code detection across `itrack_core/` and `scripts/` |
| **Unit, Domain, CLI & Timeout Guard** | `pytest` + `pytest-xdist` + `pytest-timeout` | 225+ spec-anchored unit, REST API, CLI, server lifecycle, MCP, twin-store parity, real Linux PTY curses TUI, 6-process concurrent SQLite WAL stress, and bare-stdlib (`python3 -s`) drop-in zip E2E tests (`timeout = 120s`) |
| **Property, OpenAPI & WAL Fuzzing** | `hypothesis` + `schemathesis` | Adversarial XSS/Markdown fuzzing, validator contract fuzzing, stateful SQLite/FTS5/export-import state machine, MCP framing fuzzing, OpenAPI-driven FastAPI REST endpoint fuzzing (`0` HTTP 5xx), and multi-thread / multi-process WAL contention |
| **Code Coverage** | `coverage` + `pytest-cov` | Line & branch coverage across `itrack_core/` (`72%+` in-process, enforced `--cov-fail-under=65`; core domain/storage/API/richtext modules sit at `75%–100%` while `cli.py` is additionally exercised via subprocess CLI runs) |
| **Browser E2E, Responsive & WCAG 2.1 AA** | `playwright` (Chromium) + `axe-playwright-python` (`axe-core`) | 42 end-to-end tests covering every Web UI flow, CLI↔UI live parity, SSE sync, Desktop/Tablet/Mobile × Light/Dark layout audit, real `axe-core` WCAG 2.1 AA accessibility across all 10 screens & modals in Light & Dark themes (`0` violations), browser history, and zero console/HTTP errors |
| **Release Packaging Verification** | `scripts/build_release.py` | End-to-end verification of sourceless `.egg` (`zipimport`), `_UniversalEggFinder` fallback, bare stdlib CLI (`python3 -s`), and live background server |
| **Continuous Integration** | `.github/workflows/ci.yml` | Automated matrix across Python `3.10`, `3.11`, `3.12`, and `3.13` + Playwright Chromium E2E & `axe-core` WCAG 2.1 AA on every push/PR |

## Commands

```bash
# 1. Install dev/testing tools
pip install -r requirements-dev.txt
python -m playwright install chromium

# 2. Run the full local zero-bug verification gate (lint + types + security + dead-code + CVEs + parallel unit/fuzz/coverage + UI E2E/axe + .egg build)
python scripts/verify_all.py

# 3. Fast inner-loop gate (skips Playwright browser E2E & .egg packaging; add --skip-audit when offline)
python scripts/verify_all.py --quick

# 4. Individual targeted layers
ruff check itrack.py itrack-server.py itrack_core scripts
mypy
bandit -c pyproject.toml -r itrack.py itrack-server.py itrack_core scripts -lll -q
vulture itrack.py itrack-server.py itrack_core scripts --min-confidence 80
pip-audit
python -B -m pytest -p no:cacheprovider -n auto --cov=itrack_core --cov-report=term-missing tests/unit_and_cli
python -B -m pytest -p no:cacheprovider tests/unit_and_cli/test_openapi_fuzz_schemathesis.py tests/unit_and_cli/test_pty_tui_multiproc_and_dropin.py -v
python -B -m pytest -p no:cacheprovider tests/ui_e2e -v
python -B -m pytest -p no:cacheprovider tests/ui_e2e/test_axe_accessibility_e2e.py tests/ui_e2e/test_responsive_a11y_and_visual_e2e.py -v
```
