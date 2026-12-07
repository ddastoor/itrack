#!/usr/bin/env python3
"""Unified local zero-bug verification gate for iTrack.

Runs:
  1. Ruff lint & Python 3.10 syntax compatibility check
  2. Mypy static type analysis
  3. Bandit static security scan (zero High-severity issues)
  4. Vulture high-confidence dead-code check (--min-confidence 80)
  5. Optional pip-audit dependency CVE scan (skip offline via --skip-audit)
  6. Parallel Unit, CLI, Hypothesis/Schemathesis Fuzz, PTY TUI & Multi-Process WAL tests with coverage
  7. Playwright Web UI E2E, Responsive, Dual-Theme & axe-core WCAG 2.1 AA audit suite
  8. Compiled sourceless .egg release bundle self-verification
"""

from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys
import time

REPO_ROOT = Path(__file__).resolve().parent.parent


def _bin(name: str) -> str:
    cand = Path(sys.executable).parent / name
    return str(cand) if cand.is_file() else name


def _run_step(title: str, cmd: list[str]) -> None:
    print(f"\n==> [{title}] {' '.join(cmd)}", flush=True)
    t0 = time.monotonic()
    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), check=False)
    elapsed = time.monotonic() - t0
    if proc.returncode != 0:
        raise SystemExit(f"FAILED [{title}] (exit {proc.returncode}, {elapsed:.1f}s)")
    print(f"PASSED [{title}] ({elapsed:.1f}s)", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run iTrack full quality & verification gate.")
    parser.add_argument("--quick", action="store_true", help="Skip Playwright browser E2E and release bundle build.")
    parser.add_argument("--skip-audit", action="store_true", help="Skip online pip-audit dependency CVE check.")
    parser.add_argument("--no-parallel", action="store_true", help="Run unit/CLI pytest sequentially instead of -n auto.")
    parser.add_argument("--min-cov", type=float, default=65.0, help="Minimum in-process branch/line coverage percentage (default: 65; CLI tests run via subprocess).")
    args = parser.parse_args()

    py = sys.executable
    _run_step("Ruff Lint & Py3.10 Syntax", [_bin("ruff"), "check", "itrack.py", "itrack-server.py", "itrack_core", "scripts"])
    _run_step("Mypy Static Types", [_bin("mypy")])
    _run_step(
        "Bandit Security Audit",
        [_bin("bandit"), "-c", "pyproject.toml", "-r", "itrack.py", "itrack-server.py", "itrack_core", "scripts", "-lll", "-q"],
    )
    _run_step(
        "Vulture Dead-Code Scan",
        [_bin("vulture"), "itrack.py", "itrack-server.py", "itrack_core", "scripts", "--min-confidence", "80"],
    )
    if not args.skip_audit:
        _run_step("Pip-Audit Dependency CVEs", [_bin("pip-audit")])

    unit_cmd = [
        py,
        "-B",
        "-m",
        "pytest",
        "-p",
        "no:cacheprovider",
        "--cov=itrack_core",
        "--cov-report=term-missing:skip-covered",
        f"--cov-fail-under={args.min_cov}",
        "tests/unit_and_cli",
    ]
    if not args.no_parallel:
        unit_cmd.insert(6, "auto")
        unit_cmd.insert(6, "-n")
    _run_step("Unit, CLI, Fuzz & Coverage", unit_cmd)

    if not args.quick:
        _run_step(
            "Playwright Web UI E2E & A11y",
            [py, "-B", "-m", "pytest", "-p", "no:cacheprovider", "tests/ui_e2e", "-v"],
        )
        _run_step("Release .egg Bundle Verification", [py, "-B", "scripts/build_release.py"])

    print("\nALL VERIFICATION GATES PASSED.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
