#!/usr/bin/env python3
"""itrack.py — Thin CLI entrypoint for the unified iTrack issue tracker."""

from __future__ import annotations

from pathlib import Path
import sys

_APP_DIR = Path(__file__).resolve().parent
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))
for _egg in sorted(_APP_DIR.glob("itrack_core*.egg"), reverse=True):
    if str(_egg) not in sys.path:
        sys.path.insert(0, str(_egg))

try:
    from itrack_core.cli import run_cli
except ImportError as _exc:
    sys.stderr.write(
        f"Error: Failed to load iTrack core ({_exc}). "
        f"Ensure your Python version matches the compiled itrack_core .egg (running Python {sys.version_info.major}.{sys.version_info.minor}).\n"
    )
    sys.exit(1)


def main() -> int:
    return run_cli()


if __name__ == "__main__":
    sys.exit(main())
