#!/usr/bin/env python3
"""itrack-server.py — Thin HTTP & Web UI server entrypoint for iTrack."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

_APP_DIR = Path(__file__).resolve().parent
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))
if not (_APP_DIR / "itrack_core" / "__init__.py").is_file():
    _PY_TAG = f"-py{sys.version_info.major}.{sys.version_info.minor}.egg"

    def _egg_sort_key(p: Path) -> tuple[int, tuple[int, ...], str]:
        m = re.search(r"itrack_core-(\d+(?:\.\d+)*)", p.name)
        ver = tuple(int(x) for x in m.group(1).split(".")) if m else (0,)
        py_match = 1 if p.name.endswith(_PY_TAG) else (0 if "-py" not in p.name else -1)
        return (py_match, ver, p.name)

    _valid_eggs = [e for e in _APP_DIR.glob("itrack_core*.egg") if _egg_sort_key(e)[0] >= 0]
    for _egg in sorted(_valid_eggs, key=_egg_sort_key):  # ascending + insert(0) => highest at sys.path[0]
        if str(_egg) not in sys.path:
            sys.path.insert(0, str(_egg))

try:
    from itrack_core.models import ITrackError, VERSION, ValidationError
    from itrack_core.server_ctl import _validate_host, _validate_port
    from itrack_core.storage import resolve_data_dir
except ImportError as _exc:
    sys.stderr.write(
        f"Error: Failed to load iTrack core ({_exc}). "
        f"Ensure your Python version matches the compiled itrack_core .egg (running Python {sys.version_info.major}.{sys.version_info.minor}).\n"
    )
    sys.exit(1)


def build_server_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="itrack-server.py",
        description="iTrack Unified Web UI & REST API Server",
    )
    parser.add_argument(
        "--data-dir",
        default=None,
        help="Override backing data directory (default: ITRACK_DATA_DIR or ./itrack-issues).",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1).")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000).")
    parser.add_argument("-V", "--version", action="version", version=f"itrack-server {VERSION}")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_server_parser()
    args = parser.parse_args(argv)
    try:
        import multipart  # noqa: F401
        import uvicorn

        from itrack_core.api import create_app
    except ModuleNotFoundError:
        sys.stderr.write(
            "Error: Web UI server dependencies are not installed. Run: pip install -r itrack-requirements.txt\n"
        )
        return 1
    try:
        if args.data_dir is not None and not str(args.data_dir).strip():
            raise ValidationError("--data-dir cannot be empty or whitespace-only.")
        eff_host = _validate_host(args.host)
        eff_port = _validate_port(args.port)
        data_dir = resolve_data_dir(args.data_dir)
        app = create_app(data_dir)
    except ITrackError as exc:
        sys.stderr.write(f"Error: {exc.message}\n")
        return exc.exit_code
    uvicorn.run(app, host=eff_host, port=eff_port, log_level="info")
    return 0


if __name__ == "__main__":
    sys.exit(main())
