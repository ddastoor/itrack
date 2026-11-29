#!/usr/bin/env python3
"""itrack.py — Thin CLI entrypoint for the unified iTrack issue tracker."""

from __future__ import annotations

import importlib.abc
import importlib.machinery
import json
from pathlib import Path
import re
import sys
import zipfile
import zlib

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

    _all_eggs = list(_APP_DIR.glob("itrack_core*.egg"))
    _valid_eggs = [e for e in _all_eggs if _egg_sort_key(e)[0] >= 0]
    for _egg in sorted(_valid_eggs, key=_egg_sort_key):  # ascending + insert(0) => highest at sys.path[0]
        if str(_egg) not in sys.path:
            sys.path.insert(0, str(_egg))

    class _UniversalEggLoader(importlib.abc.Loader):
        def __init__(self, egg_path: Path, mod_name: str, source_text: str, is_pkg: bool) -> None:
            self._egg_path = egg_path
            self._mod_name = mod_name
            self._source_text = source_text
            self._is_pkg = is_pkg

        def create_module(self, spec: importlib.machinery.ModuleSpec):
            return None

        def exec_module(self, module) -> None:
            if self._is_pkg:
                module.__path__ = [str(self._egg_path / "itrack_core")]
            rel = f"{self._egg_path}/{'itrack_core/__init__.py' if self._is_pkg else self._mod_name.replace('.', '/') + '.py'}"
            code_obj = compile(self._source_text, rel, "exec", dont_inherit=True)
            exec(code_obj, module.__dict__)

    class _UniversalEggFinder(importlib.abc.MetaPathFinder):
        def __init__(self, eggs: list[Path]) -> None:
            self._eggs = sorted(eggs, key=_egg_sort_key, reverse=True)
            self._cache: tuple[Path, dict[str, str]] | None = None

        def _load_bundle(self) -> tuple[Path, dict[str, str]] | None:
            if self._cache is not None:
                return self._cache
            for egg in self._eggs:
                try:
                    with zipfile.ZipFile(egg, "r") as zf:
                        if "EGG-INFO/universal_core.zlib" in zf.namelist():
                            raw = zlib.decompress(zf.read("EGG-INFO/universal_core.zlib"))
                            mapping = json.loads(raw.decode("utf-8"))
                            if isinstance(mapping, dict):
                                self._cache = (egg, mapping)
                                return self._cache
                except Exception:
                    continue
            return None

        def find_spec(self, fullname: str, path=None, target=None):
            if fullname != "itrack_core" and not fullname.startswith("itrack_core."):
                return None
            loaded = self._load_bundle()
            if loaded is None:
                return None
            egg_path, mapping = loaded
            is_pkg = fullname == "itrack_core"
            key = "__init__" if is_pkg else fullname.split(".", 1)[1]
            if key not in mapping:
                return None
            loader = _UniversalEggLoader(egg_path, fullname, mapping[key], is_pkg)
            return importlib.machinery.ModuleSpec(
                fullname,
                loader,
                origin=str(egg_path / "itrack_core" / f"{key}.pyc"),
                is_package=is_pkg,
            )

    if _all_eggs and not any(isinstance(f, _UniversalEggFinder) for f in sys.meta_path):
        sys.meta_path.append(_UniversalEggFinder(_all_eggs))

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
