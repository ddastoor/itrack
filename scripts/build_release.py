#!/usr/bin/env python3
"""Automated release builder for iTrack: compiles itrack_core/*.py into a sourceless .egg
inside dist/itrack-v<version>.zip, verifies the extracted bundle end-to-end, and optionally
publishes/updates the GitHub Release via `gh`.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import marshal
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
import zlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXED_ZIP_DATE_TIME = (2026, 11, 29, 0, 0, 0)
FIXED_PYC_MTIME = 1732838400  # 2024-11-29T00:00:00Z


def read_version() -> str:
    models_text = (REPO_ROOT / "itrack_core" / "models.py").read_text(encoding="utf-8")
    match = re.search(r'^VERSION:\s*str\s*=\s*"([^"]+)"', models_text, flags=re.MULTILINE)
    if not match:
        raise RuntimeError("Could not locate VERSION in itrack_core/models.py")
    return match.group(1)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_zip_entry(zf: zipfile.ZipFile, arcname: str, data: bytes, mode: int = 0o644) -> None:
    info = zipfile.ZipInfo(arcname, date_time=FIXED_ZIP_DATE_TIME)
    info.create_system = 3  # Unix permissions
    info.external_attr = (0o100000 | mode) << 16
    zf.writestr(info, data)


def build_compiled_egg(egg_path: Path, version: str) -> list[str]:
    """Compile all itrack_core/*.py modules into sourceless .pyc entries inside an .egg archive."""
    core_dir = REPO_ROOT / "itrack_core"
    py_files = sorted(core_dir.glob("*.py"))
    if not py_files:
        raise RuntimeError(f"No Python files found in {core_dir}")

    pyc_names: list[str] = []
    sources_entries: list[str] = []
    universal_sources: dict[str, str] = {}

    egg_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(egg_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for py_file in py_files:
            src_bytes = py_file.read_bytes()
            src_text = src_bytes.decode("utf-8")
            universal_sources[py_file.stem] = src_text
            rel_mod_path = f"itrack_core/{py_file.name}"
            code_obj = compile(src_text, rel_mod_path, "exec", dont_inherit=True)
            header = importlib.util.MAGIC_NUMBER + struct.pack(
                "<III",
                0,  # timestamp-based .pyc (portable & deterministic)
                FIXED_PYC_MTIME,
                len(src_bytes) & 0xFFFFFFFF,
            )
            pyc_bytes = header + marshal.dumps(code_obj)
            pyc_arcname = f"itrack_core/{py_file.stem}.pyc"
            _write_zip_entry(zf, pyc_arcname, pyc_bytes, mode=0o644)
            pyc_names.append(pyc_arcname)
            sources_entries.append(pyc_arcname)

        universal_blob = zlib.compress(
            json.dumps(universal_sources, sort_keys=True, ensure_ascii=False).encode("utf-8"),
            level=9,
        )
        _write_zip_entry(zf, "EGG-INFO/universal_core.zlib", universal_blob, mode=0o644)

        pkg_info = (
            "Metadata-Version: 2.1\n"
            "Name: itrack-core\n"
            f"Version: {version}\n"
            "Summary: Compiled core package for the iTrack CLI and Web UI issue tracker\n"
            "Requires-Python: >=3.10,<3.14\n"
        ).encode()
        _write_zip_entry(zf, "EGG-INFO/PKG-INFO", pkg_info, mode=0o644)
        _write_zip_entry(zf, "EGG-INFO/top_level.txt", b"itrack_core\n", mode=0o644)
        _write_zip_entry(zf, "EGG-INFO/zip-safe", b"\n", mode=0o644)
        _write_zip_entry(
            zf,
            "EGG-INFO/SOURCES.txt",
            (
                "\n".join(
                    [
                        *sources_entries,
                        "EGG-INFO/PKG-INFO",
                        "EGG-INFO/top_level.txt",
                        "EGG-INFO/zip-safe",
                        "EGG-INFO/universal_core.zlib",
                    ]
                )
                + "\n"
            ).encode("utf-8"),
            mode=0o644,
        )

    return pyc_names


def _compile_extra_host_egg(py_exe: str, egg_path: Path, version: str) -> bool:
    """Compile a bytecode .egg using another installed host Python 3.10-3.13 interpreter if present."""
    core_dir = REPO_ROOT / "itrack_core"
    helper = (
        "import importlib.util, json, marshal, pathlib, struct, sys, zipfile, zlib\n"
        f"core_dir = pathlib.Path({str(core_dir)!r})\n"
        f"egg_path = pathlib.Path({str(egg_path)!r})\n"
        f"version = {version!r}\n"
        "py_files = sorted(core_dir.glob('*.py'))\n"
        "universal_sources = {}\n"
        "sources_entries = []\n"
        "with zipfile.ZipFile(egg_path, 'w', compression=zipfile.ZIP_DEFLATED) as zf:\n"
        "    for pf in py_files:\n"
        "        sb = pf.read_bytes()\n"
        "        st = sb.decode('utf-8')\n"
        "        universal_sources[pf.stem] = st\n"
        "        co = compile(st, f'itrack_core/{pf.name}', 'exec', dont_inherit=True)\n"
        "        hdr = importlib.util.MAGIC_NUMBER + struct.pack('<III', 0, 1732838400, len(sb) & 0xFFFFFFFF)\n"
        "        arc = f'itrack_core/{pf.stem}.pyc'\n"
        "        info = zipfile.ZipInfo(arc, date_time=(2026, 11, 29, 0, 0, 0))\n"
        "        zf.writestr(info, hdr + marshal.dumps(co))\n"
        "        sources_entries.append(arc)\n"
        "    ub = zlib.compress(json.dumps(universal_sources, sort_keys=True).encode('utf-8'), 9)\n"
        "    zf.writestr(zipfile.ZipInfo('EGG-INFO/universal_core.zlib', date_time=(2026, 11, 29, 0, 0, 0)), ub)\n"
        "    zf.writestr(zipfile.ZipInfo('EGG-INFO/PKG-INFO', date_time=(2026, 11, 29, 0, 0, 0)), (\n"
        "        f'Metadata-Version: 2.1\\nName: itrack-core\\nVersion: {version}\\nRequires-Python: >=3.10,<3.14\\n'\n"
        "    ).encode('utf-8'))\n"
        "    zf.writestr(zipfile.ZipInfo('EGG-INFO/top_level.txt', date_time=(2026, 11, 29, 0, 0, 0)), b'itrack_core\\n')\n"
        "    zf.writestr(zipfile.ZipInfo('EGG-INFO/zip-safe', date_time=(2026, 11, 29, 0, 0, 0)), b'\\n')\n"
        "    zf.writestr(zipfile.ZipInfo('EGG-INFO/SOURCES.txt', date_time=(2026, 11, 29, 0, 0, 0)), (\n"
        "        '\\n'.join([*sources_entries, 'EGG-INFO/PKG-INFO', 'EGG-INFO/top_level.txt', 'EGG-INFO/zip-safe', 'EGG-INFO/universal_core.zlib']) + '\\n'\n"
        "    ).encode('utf-8'))\n"
    )
    proc = subprocess.run([py_exe, "-B", "-c", helper], capture_output=True, text=True, check=False)
    return proc.returncode == 0 and egg_path.is_file()


def build_release_bundle(output_dir: Path) -> tuple[Path, Path, str, str]:
    """Build dist/itrack-v<version>.zip containing the compiled .egg(s) with universal Python 3.10-3.13 fallback."""
    version = read_version()
    py_tag = f"py{sys.version_info.major}.{sys.version_info.minor}"
    egg_filename = f"itrack_core-{version}-{py_tag}.egg"
    zip_filename = f"itrack-v{version}.zip"

    output_dir.mkdir(parents=True, exist_ok=True)
    zip_path = output_dir / zip_filename

    with tempfile.TemporaryDirectory(prefix="itrack_rel_build_") as tmp_str:
        tmp_dir = Path(tmp_str)
        egg_path = tmp_dir / egg_filename
        build_compiled_egg(egg_path, version)

        outer_files: list[tuple[str, Path, int]] = [
            ("itrack/INSTALLATION-INSTRUCTIONS.md", REPO_ROOT / "INSTALLATION-INSTRUCTIONS.md", 0o644),
            ("itrack/itrack.py", REPO_ROOT / "itrack.py", 0o755),
            ("itrack/itrack-server.py", REPO_ROOT / "itrack-server.py", 0o755),
            ("itrack/itrack-requirements.txt", REPO_ROOT / "itrack-requirements.txt", 0o644),
            (f"itrack/{egg_filename}", egg_path, 0o644),
        ]

        for minor in (10, 11, 12, 13):
            cand_tag = f"py3.{minor}"
            if cand_tag == py_tag:
                continue
            exe = shutil.which(f"python3.{minor}")
            if exe:
                extra_name = f"itrack_core-{version}-{cand_tag}.egg"
                extra_path = tmp_dir / extra_name
                if _compile_extra_host_egg(exe, extra_path, version):
                    outer_files.append((f"itrack/{extra_name}", extra_path, 0o644))

        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for arcname, src_path, mode in outer_files:
                if not src_path.is_file():
                    raise RuntimeError(f"Required release file missing: {src_path}")
                _write_zip_entry(zf, arcname, src_path.read_bytes(), mode=mode)

    digest = sha256_file(zip_path)
    return zip_path, Path(egg_filename), version, digest


def verify_release_bundle(zip_path: Path, egg_filename: str) -> None:
    """Verify structure (zero .py inside itrack_core), zipimport, _UniversalEggFinder fallback, bare CLI, and server lifecycle."""
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
        required_base = {
            "itrack/INSTALLATION-INSTRUCTIONS.md",
            "itrack/itrack.py",
            "itrack/itrack-server.py",
            "itrack/itrack-requirements.txt",
            f"itrack/{egg_filename}",
        }
        missing_base = required_base - set(names)
        if missing_base:
            raise AssertionError(f"Missing required outer zip entries: {sorted(missing_base)} in {names}")
        if any("itrack_core/" in n and n.endswith(".py") for n in names):
            raise AssertionError(f"Found raw itrack_core .py source in outer zip: {names}")
        egg_entries = [n for n in names if n.startswith("itrack/itrack_core-") and n.endswith(".egg")]
        if not egg_entries:
            raise AssertionError(f"No .egg entries found in outer zip: {names}")

    with tempfile.TemporaryDirectory(prefix="itrack_rel_verify_") as tmp_str:
        tmp_dir = Path(tmp_str)
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(tmp_dir)

        extracted_egg = tmp_dir / "itrack" / egg_filename
        with zipfile.ZipFile(extracted_egg, "r") as ezf:
            egg_names = ezf.namelist()
            if any(n.endswith(".py") for n in egg_names):
                raise AssertionError(f"Found .py source file inside compiled egg: {egg_names}")
            expected_pycs = {f"itrack_core/{p.stem}.pyc" for p in (REPO_ROOT / "itrack_core").glob("*.py")}
            missing_pycs = expected_pycs - set(egg_names)
            if missing_pycs:
                raise AssertionError(f"Missing compiled .pyc modules in egg: {sorted(missing_pycs)}")
            for req_meta in ("EGG-INFO/PKG-INFO", "EGG-INFO/top_level.txt", "EGG-INFO/universal_core.zlib"):
                if req_meta not in egg_names:
                    raise AssertionError(f"Missing {req_meta} in egg: {egg_names}")

        # Verify _UniversalEggFinder fallback when only a non-matching Python tag .egg is present
        fallback_dir = tmp_dir / "fallback_test"
        fallback_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(tmp_dir / "itrack" / "itrack.py", fallback_dir / "itrack.py")
        shutil.copy2(extracted_egg, fallback_dir / f"itrack_core-{read_version()}-py3.11.egg")
        fb_ver = subprocess.run(
            [sys.executable, "-B", "-S", str(fallback_dir / "itrack.py"), "--version"],
            cwd=str(fallback_dir),
            capture_output=True,
            text=True,
            check=True,
        )
        assert fb_ver.stdout.strip().startswith("itrack "), f"Unexpected fallback version output: {fb_ver.stdout}"

        # Verify zipimport loads itrack_core from the .egg (.pyc)
        imp_check = subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                (
                    "import pathlib, sys; "
                    f"sys.path.insert(0, {str(extracted_egg)!r}); "
                    "import itrack_core; "
                    "print(itrack_core.__file__)"
                ),
            ],
            cwd=str(tmp_dir),
            capture_output=True,
            text=True,
            check=True,
        )
        if f"{egg_filename}/itrack_core/__init__.pyc" not in imp_check.stdout:
            raise AssertionError(f"itrack_core did not load from .egg .pyc: {imp_check.stdout}")

        # Test interpreters: current Python plus bare /usr/bin/python3 -s if matching major.minor
        py_runners: list[list[str]] = [[sys.executable, "-B"]]
        sys_py = Path("/usr/bin/python3")
        if sys_py.exists():
            ver_out = subprocess.run(
                [str(sys_py), "-s", "-c", "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"],
                capture_output=True,
                text=True,
            )
            if ver_out.returncode == 0 and ver_out.stdout.strip() == f"{sys.version_info.major}.{sys.version_info.minor}":
                py_runners.append([str(sys_py), "-s", "-B"])

        for idx, runner in enumerate(py_runners):
            work_dir = tmp_dir / f"work_{idx}"
            work_dir.mkdir(parents=True, exist_ok=True)
            itrack_cli = str(tmp_dir / "itrack" / "itrack.py")

            r0 = subprocess.run([*runner, itrack_cli], cwd=str(work_dir), capture_output=True, text=True, check=True)
            assert "itrack.py --help" in r0.stdout

            r_help = subprocess.run([*runner, itrack_cli, "--help"], cwd=str(work_dir), capture_output=True, text=True, check=True)
            assert "--options" in r_help.stdout and "--self-learn" in r_help.stdout

            r_sl = subprocess.run([*runner, itrack_cli, "--self-learn"], cwd=str(work_dir), capture_output=True, text=True, check=True)
            assert "itrack.py --init" in r_sl.stdout
            assert "DO NOT MODIFY iTrack SOURCE CODE AT ALL" in r_sl.stdout
            assert "todo add" in r_sl.stdout

            r_opt = subprocess.run([*runner, itrack_cli, "--options"], cwd=str(work_dir), capture_output=True, text=True, check=True)
            assert "itrack.py --init" in r_opt.stdout

            r_init = subprocess.run([*runner, itrack_cli, "--init", "--json"], cwd=str(work_dir), capture_output=True, text=True, check=True)
            init_data = json.loads(r_init.stdout)
            assert init_data["ok"] is True and init_data["verified"] is True
            assert (work_dir / "itrack-issues" / ".gitignore").is_file()

            # Verify onboard install/status and resume scanner from compiled .egg
            r_ob = subprocess.run(
                [*runner, itrack_cli, "onboard", "install", "--repo", str(work_dir), "--json"],
                cwd=str(work_dir),
                capture_output=True,
                text=True,
                check=True,
            )
            ob_data = json.loads(r_ob.stdout)
            assert ob_data["installed"] is True
            assert (work_dir / "AGENTS.md").is_file()
            assert (work_dir / "CLAUDE.md").is_file()
            assert (work_dir / ".github" / "copilot-instructions.md").is_file()
            assert (work_dir / "GEMINI.md").is_file()

            r_res = subprocess.run([*runner, itrack_cli, "resume", "--json"], cwd=str(work_dir), capture_output=True, text=True, check=True)
            res_data = json.loads(r_res.stdout)
            assert res_data["ok"] is True and res_data["total"] == 0

            r_create = subprocess.run(
                [
                    *runner,
                    itrack_cli,
                    "create",
                    "--summary",
                    "Compiled egg verification issue",
                    "--description",
                    "**Verified** markdown + [link](https://example.com)",
                    "--json",
                ],
                cwd=str(work_dir),
                capture_output=True,
                text=True,
                check=True,
            )
            issue = json.loads(r_create.stdout)
            assert issue["number"] == 1 and "<strong>Verified</strong>" in issue["description"]

            r_todo = subprocess.run(
                [
                    *runner,
                    itrack_cli,
                    "todo",
                    "add",
                    "--summary",
                    "Compiled egg todo check",
                    "--description",
                    "Verify todo type in egg",
                    "--json",
                ],
                cwd=str(work_dir),
                capture_output=True,
                text=True,
                check=True,
            )
            todo_issue = json.loads(r_todo.stdout)
            assert todo_issue["number"] == 2 and todo_issue["issue_type"] == "todo"

            # Verify `git-hook install` from compiled .egg writes a valid path to `itrack.py` (never `.egg/itrack.py`)
            if idx == 0:
                subprocess.run(["git", "init"], cwd=str(work_dir), check=True, capture_output=True)
                r_hook = subprocess.run(
                    [*runner, itrack_cli, "git-hook", "install", "--repo", str(work_dir), "--json"],
                    cwd=str(work_dir),
                    capture_output=True,
                    text=True,
                    check=True,
                )
                hook_info = json.loads(r_hook.stdout)
                assert hook_info["installed"] is True
                hook_text = Path(hook_info["hook_path"]).read_text(encoding="utf-8")
                assert ".egg/itrack.py" not in hook_text, f"Broken .egg path in post-commit hook: {hook_text}"
                assert str(Path(itrack_cli).resolve()) in hook_text, f"Expected real itrack.py path in hook: {hook_text}"

                r_tui = subprocess.run(
                    [*runner, itrack_cli, "tui", "--snapshot", "--view", "resume", "--width", "100", "--height", "22", "--json"],
                    cwd=str(work_dir),
                    capture_output=True,
                    text=True,
                    check=True,
                )
                tui_snap = json.loads(r_tui.stdout)
                assert tui_snap["ok"] is True and tui_snap["view"] == "resume" and len(tui_snap["lines"]) == 22

        # Verify background server lifecycle if fastapi, python-multipart & uvicorn are installed in sys.executable
        has_server_deps = subprocess.run(
            [sys.executable, "-c", "import fastapi, multipart, uvicorn"],
            capture_output=True,
            text=True,
        ).returncode == 0
        if has_server_deps:
            srv_work = tmp_dir / "work_0"
            itrack_cli = str(tmp_dir / "itrack" / "itrack.py")
            try:
                r_start = subprocess.run(
                    [sys.executable, "-B", itrack_cli, "server", "start", "--host", "127.0.0.1", "--port", "0", "--json"],
                    cwd=str(srv_work),
                    capture_output=True,
                    text=True,
                    check=True,
                )
                srv_info = json.loads(r_start.stdout)
                assert srv_info["running"] is True and srv_info["healthy"] is True
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(f"{srv_info['url']}/api/issues", timeout=5) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                    assert payload["total"] == 2
            finally:
                subprocess.run(
                    [sys.executable, "-B", itrack_cli, "server", "stop", "--json"],
                    cwd=str(srv_work),
                    capture_output=True,
                    text=True,
                    check=False,
                )


def render_release_notes(version: str, egg_filename: str, zip_filename: str, sha256: str) -> str:
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}"
    return f"""## iTrack v{version} — Self-Discoverable CLI & Web UI Issue Tracker

A self-contained, drop-in issue tracker designed for **both AI agents and humans** with 100% feature parity between headless CLI mode (`itrack.py`) and the local Web UI (`itrack-server.py`).

### Release Asset
- **`{zip_filename}`** (5 files under `itrack/`, with `itrack_core` precompiled into sourceless `.pyc` bytecode inside `{egg_filename}`)
- **SHA-256:** `{sha256}`

#### Included Files (`itrack/`)
- `itrack/INSTALLATION-INSTRUCTIONS.md` — Step-by-step agent & human bootstrap instructions
- `itrack/itrack.py` — CLI entrypoint (auto-loads `{egg_filename}`; zero-dependency Python {py_ver} stdlib self-discovery & headless CLI)
- `itrack/itrack-server.py` — Web UI & REST API HTTP server entrypoint
- `itrack/itrack-requirements.txt` — Optional runtime dependencies for the Web UI / HTTP server
- `itrack/{egg_filename}` — Precompiled sourceless `.pyc` bytecode `.egg` bundle of `itrack_core` (loaded automatically via Python `zipimport`)

---

### Quick Drop-In Usage in Another Project

1. **Extract into your project and read `itrack/INSTALLATION-INSTRUCTIONS.md`:**
   ```bash
   unzip {zip_filename}
   cat itrack/INSTALLATION-INSTRUCTIONS.md
   ```

2. **Start the self-discovery ladder (works out-of-the-box on Python {py_ver} stdlib, zero `pip install` required):**
   ```bash
   python3 itrack/itrack.py
   # -> Run: itrack.py --help

   python3 itrack/itrack.py --help
   # -> Run
   #        - itrack.py --options      ;; if you are a human
   #        - itrack.py --self-learn   ;; if you are an agent.
   ```

3. **For AI Agents (Autonomous Headless CLI):**
   ```bash
   python3 itrack/itrack.py --self-learn        # Full AI agent training prompt (or add --json)
   python3 itrack/itrack.py --init --json       # Safely initializes & verifies ./itrack-issues
   ```

4. **For Humans & Web UI Mode (Optional Server Dependencies):**
   ```bash
   python3 itrack/itrack.py --options           # Exhaustive CLI reference manual
   pip install -r itrack/itrack-requirements.txt
   python3 itrack/itrack.py server start --host 127.0.0.1 --port 8000
   python3 itrack/itrack.py server stop
   ```

### What's New in v{version}
- **Comprehensive Full-Codebase Bug Hunt Sweep & Hardening Release (Fixes #41, Fixes #42, Fixes #43, Fixes #44, Fixes #45):**
  1. **Security, Git, Secrets Guard, Upgrader, Hooks & Remote Sync (`#42`):**
     - Blocked leading `-` / whitespace option injection and added `--` argument terminators to `git diff`/`git show` in `git_tracker.py`; fixed SSH port URL normalization (`ssh://git@host:2222/...`, `ssh.github.com:443`, `git@github.com:/owner/repo.git`), custom `--data-dir` pre-commit hook paths, and pre-commit WAL checkpoint + `itrack.db` re-staging.
     - Fixed `secrets_guard.py` to redact full multi-line PEM private key bodies through `-----END ... PRIVATE KEY-----`, scan raw HTML attributes (`href`/`src`) for leaked tokens, and accurately count scanned comments vs. issues.
     - Hardened `upgrader.py` against path-traversal `asset_name`, backslash zip-slip, and network/corrupt-zip exceptions (clean `ValidationError` instead of HTTP 500); added `--` guard and real returncode reporting in `hooks.py`; fixed `remote_sync.py` malformed payload handling, active local status preservation, and empty label clearing.
  2. **Storage, Backups, GC, 3-Way Merge/Ledger, Lossless JSON Import, `repo` Guardrails & FTS5 (`#43`):**
     - Hardened `backups.py` to validate target backup integrity in read-only URI mode before snapshotting and never prune the restore target during pre-restore snapshot.
     - Fixed `maintenance.py` GC TOCTOU & live-asset deletion when an older unreferenced orphan shares a SHA-256 hash, protected template-referenced assets & path-traversal storage names, and reordered `doctor --fix` so immediate re-checks report clean `sqlite_wal: ok` and `jsonl_ledger: ok`.
     - Fixed `ledger.py` 3-way merge to collapse independent dual `repo` tickets (including same-number `#1` collisions), remap `parent_number`/`cloned_from` across all `theirs` issues and `issue_attachments.comment_id`, avoid surrogate PK collisions on natural-key tables, preserve `ours`'s `workspace_id`, and preserve `activity_log` & monotonic counters.
     - Closed all 7 singleton `repo` guardrail bypasses, synced FTS5 across `close`/`reopen`/`bulk_update`/`claim`/`reap-stale`, fixed punctuated label matching in `list_issues(search=...)`, hardened `expected_updated_at` / `If-Match` parsing, and restored full v2.0+ lossless JSON export/import (`file_scopes`, claim leases, reviews, verifications, remote links, comment tags, saved views, cycle validation).
  3. **Search Engine, Analytics, REST API & MCP Server (`#44`):**
     - Fixed `analytics.py` cycle-safe critical-path memoization, excluded singleton `repo` from milestone rollups, and unified archived-blocker handling across `list --ready`, `next`, `inbox`, `search is:ready`, and `analytics`.
     - Fixed `search_engine.py` `-scope:`, `-sha:`, `-milestone:none`, `assignee:none,alice`, literal `/api/issues` path tokens, `in:<field>` excluding implicit `#N` segment, `mode="hits"` sorting, and `#1` vs `#10` snippet highlight boundaries.
     - Eliminated 6 HTTP 500 type-coercion bugs in `api.py`, forwarded `file_scopes`/`template`/secret flags on subissue creation, returned truthful `deleted` status on `DELETE /api/assets/{id}`, pre-validated status transitions before inserting comments in REST & MCP, preserved traceability in `itrack_sync_comment`, fixed MCP header-order & multi-byte UTF-8 `_TextToBinaryIn` framing, and synced `MCP_TOOLS_CATALOG`.
  4. **CLI, Terminal TUI, Server Lifecycle, Onboarding & 14 Web UI SPA Fixes (`#45`):**
     - Squashed 4 TUI crashes (Detail Edit `set_labels`, Search invalid-regex + mode toggle `KeyError`, Issues invalid search poisoning `refresh()`, Saved View CSV filter `ValueError`), plus non-UTF-8 import and Ops onboarding `data_dir`.
     - Added `/proc/<pid>/cmdline` recycled-PID verification in `server_ctl.py`, orphan-daemon cleanup on `start_server` exceptions, lock serialization on `stop_server`, and Windows `msvcrt`/`os.kill` hardening.
     - Fixed CLI `verify run` git `commit_sha`, `review status`/`show` actor fields, `export`/`board` dropped filters, `changelog --output` whitespace/OSError, `NaN` timeouts, metadata-only `comment edit`/`sync --replace-latest`, and `search --save-view` full filters; line-anchored `onboarding.py` fence regex and fixed empty `.mdc` frontmatter + non-UTF-8 handling.
     - Squashed 14 Web UI SPA bugs: preserved `409` error banners on inline/Kanban reloads, gated `commit_url`/`release_url`/`remote_link.url` through `isSafeClientHref`, fixed `+ New Issue`/`Clone` view isolation & URL hash routing, excluded `repo` from Select-All Bulk & disabled `repo` Detail actions, cleared stale bulk selections after Bulk Apply/Saved View, preserved `If-Match` & dirty fields in open Edit/Comment/Scopes/Kanban views, fixed Compact Search `Repack`, preserved Ops `doctor --fix` report, fixed double-escaped `•`, and subscribed to all live SSE events.

### Previous Release (`v2.4.0`)
- **Expanded Testing Stack (`axe-core`, `schemathesis`, `vulture`, `pip-audit`, `pytest-timeout`, PTY TUI, Multi-Process WAL & Drop-In E2E) + 38 WCAG 2.1 AA & Dark-Mode UI Bugs Squashed (Fixes #40):**
  1. **WCAG 2.1 AA Web UI Accessibility & Dark-Mode Fixes (`itrack_core/ui.py`):**
     - Eliminated all **38** `axe-core` WCAG 2.1 AA violation groups across all 10 primary Web UI views & modals in both Light and Dark themes (`0` violations verified by `tests/ui_e2e/test_axe_accessibility_e2e.py`).
     - Fixed dark-mode unreadable `[SYNC-POINT]` banners (`.sync-banner`, `.comment-card.comment-sync`), `.bulk-bar`, `.error-banner`, `.success-banner`, `.comment-uid-badge`, `.btn-primary`/`.btn-danger`, `.search-mark`, and default `<a>` links (`1.18:1`–`3.67:1` raised to `4.8:1`–`10.5:1`), plus light-mode `--muted` and `.status-canceled` contrast.
     - Added accessible `aria-label` names across 50 unlabeled `<select>`/`<input>` controls and `role="region" tabindex="0"` keyboard scroll access to scrollable `<pre>`/`<div>` panels.
     - Fixed global `Escape` key handler so pressing `Escape` cleanly closes `create-issue-modal` (discarding staged draft uploads), `features-view`, and `confirm-delete-modal`.
  2. **New Verification Tools & Bug-Hunting Harnesses (`requirements-dev.txt`, `pyproject.toml`, `scripts/verify_all.py`, `docs/testing.md`, `.github/workflows/ci.yml`):**
     - Added **`axe-playwright-python`** (`tests/ui_e2e/test_axe_accessibility_e2e.py`), **`schemathesis`** OpenAPI REST fuzzing + adversarial negative-input suite (`tests/unit_and_cli/test_openapi_fuzz_schemathesis.py` — `0` HTTP 5xx across 40+ routes), **`vulture`** (`--min-confidence 80`), **`pip-audit`** (`0` known CVEs), and **`pytest-timeout`** (`timeout = 120s`).
     - Added real-environment harnesses (`tests/unit_and_cli/test_pty_tui_multiproc_and_dropin.py`): live Linux **PTY (`pty.openpty()`) interactive curses TUI** keystroke test across all 8 views, **6-process concurrent SQLite WAL** atomic-claim/FTS5/ledger contention test, and **bare-stdlib (`python3 -s`) compiled zip drop-in Bootstrap → Continuation** E2E test.

### Previous Patch (`v2.3.1`)
- **Upstream PR Path, Ubiquitous/Fungible Zero-Sidecar-File Mandate & `curl` Bootstrap Hardening (Fixes #39):**
  1. **Upstream Repository Origin & PR Contribution Path (`https://github.com/ddastoor/itrack`):** Updated `--self-learn` (default, `--compact`, `--full`, `--json` rules) and fenced Continuation Mode onboarding (`itrack_core/onboarding.py`) to clearly identify iTrack's upstream repository `https://github.com/ddastoor/itrack` — reinforcing that agents must **never** modify local dropped-in `./itrack/` files in a host repo, while inviting agents that spot a useful fix or improvement for iTrack itself to open a **Pull Request against `https://github.com/ddastoor/itrack`** with detailed plain-English instructions, reasoning, and rationale.
  2. **Ubiquitous, Fungible & Universal Zero-Sidecar-File Handoff Mandate:** Strongly emphasized across `--self-learn` and Continuation Mode onboarding that iTrack is the ubiquitous, fungible, universal state and handoff layer across all agents, vendors, and environments — so whenever a user requests a sync point, a server/session crashes, or an agent creates any temporary planning/handoff state (`TODO.md`, `POTENTIAL.md`/`POTENTIALS.md`, `HANDOFF.md`, `SYNCPOINT.md`, `syncpoint-*.md`, `TASKS.md`, `ROADMAP.md`, or scratchpad files), that entire state and handoff MUST be stored inside the relevant iTrack work ticket(s) and/or the ever-open singleton `repo` Captain's Log ticket (`[SYNC-POINT]`) and checked into Git via `./itrack-issues/` so any new agent in any new environment can pick up seamlessly.
  3. **Zero-`gh` Bootstrap Hardening in `README.md` & `INSTALLATION-INSTRUCTIONS.md`:** Added an explicit **"Do NOT `git clone ddastoor/itrack`"** callout and a copy-paste pure `curl` + Python stdlib one-liner fallback alongside `gh release download` so agents on machines without `gh` always pull the clean compiled `.egg` release zip.

### Previous Minor Release (`v2.3.0`)
- **Cross-Vendor AI Agent Ergonomics (Claude Code, OpenAI Codex, GitHub Copilot, Cursor, Gemini / Antigravity) (Fixes #38):**
  1. **Truncation-Proof `--self-learn` + `--compact` & `--full` Modes:** Streamlined the default `itrack.py --self-learn` operating prompt from ~59 KB (~14.8k tokens) down to **~20 KB (~5k tokens)** — preserving 100% of every operating rule, command, flag, enum, and anti-pitfall while fitting cleanly inside strict shell stdout truncation limits across Claude Code, Codex, Copilot, and Cursor. Added `itrack.py --self-learn --compact` (**~5.3 KB / ~1.3k tokens** ultra-dense core contract for tight-stdout shells) and `itrack.py --self-learn --full` (appending the exhaustive `--options` manual), with matching `--json` `mode` metadata.
  2. **Cursor Rule Auto-Onboarding (`.cursor/rules/itrack.mdc`):** Added `.cursor/rules/itrack.mdc` to `DEFAULT_ONBOARD_FILES` alongside `AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`, and `GEMINI.md`, automatically writing Cursor's `alwaysApply: true` YAML frontmatter when creating new `.mdc` rule files (and preserving frontmatter on `onboard remove`).
  3. **Drop-In MCP Client Config Generator (`itrack.py mcp --config`):** Added `itrack.py mcp --config [--script-path itrack/itrack.py] [--json]`, REST `GET /api/mcp/config`, and a copyable `.mcp.json` snippet inside the Web UI Features modal (`mcp-config-snippet` + `btn-copy-mcp-config`), emitting ready-to-drop `.mcp.json` (Claude Code / Cursor), `.vscode/mcp.json` (VS Code / GitHub Copilot), `claude mcp add ...`, and `codex mcp add ...` commands.

### Previous Patches (`v2.2.2` / `v2.2.1`)
- **v2.2.2 — Preserve User-Supplied Prompt Attachments in `--self-learn` & Continuation Onboarding (Fixes #36):**
  - Added `rules.preserve_user_prompt_attachments`, Section `7.1` guidance, Section `9` Anti-Pitfall Checklist rule in `itrack_core/discovery.py`, and reinforced host-repo Continuation Mode instructions in `itrack_core/onboarding.py` so AI agents automatically attach or embed any user-supplied prompt/change-request attachments (screenshots, mockups, logs, specs, PDFs, files) onto the newly created issue (`create --attach` / `--image`) or matching existing issue (`edit --attach`, `attachment add`, or `comment add --attach` / `--image`, with `--redact-secrets` on raw logs if needed) for 100% traceability.
- **v2.2.1 — Top-of-Prompt iTrack Immutability Banner in `--self-learn` & Continuation Onboarding (Fixes #37):**
  - Added a prominent top-of-prompt warning banner immediately before Section 1 of `itrack.py --self-learn`, sharpened `rules.never_modify_itrack_source`, Section `7.9`, Section `9`, and the fenced host-repo Continuation Mode instructions in `itrack_core/onboarding.py` to make it unmistakable that AI agents must **never** edit, patch, or modify any file inside `itrack/` — **even if they encounter a bug, edge case, or missing feature in iTrack itself** — and must only **use** iTrack via CLI/MCP while reporting any iTrack defect to the user.

### Previous Milestone (`v2.2.0`)
- **Production Hardening & Human/Agent Polish Suite (Items 1–8) — 100% Three-Way CLI ↔ Web GUI ↔ TUI Parity (+ REST API, MCP & `--self-learn`) (Fixes #32, Fixes #33, Fixes #34, Fixes #35):**
  1. **Secret / Credential Leak Guard (`#33`):** Blocks high-confidence secrets (AWS, GitHub, GitLab, OpenAI, Anthropic, Stripe, Slack, Google API keys, PEM private keys, DB URLs with passwords, Bearer JWTs) **by default** on `create`, `edit`, `comment add|edit|append|sync`, `verify record|run`, and UTF-8 text attachments (`ValidationError(code="secret_detected")`), with explicit `--redact-secrets` (`[REDACTED:<KIND>]`) and `--allow-secrets` flags, `secrets scan`, `doctor` secrets audit, Web UI Ops card, TUI Ops `S`, REST `GET /api/secrets/scan`, and MCP `itrack_secrets_scan`.
  2. **Pre-Commit WAL + Ledger + Secret Guard Git Hook (`#33`):** `git-hook install` now installs BOTH fenced `.git/hooks/post-commit` (`git-sync`) AND fenced `.git/hooks/pre-commit` (opt-out via `--no-pre-commit`) running `pre-commit-check --stage-ledger` to checkpoint SQLite WAL, sync & stage `ledger.jsonl`, verify SQLite integrity, and block commits with leaked secrets or corruption when `itrack-issues/` is staged.
  3. **Rolling Auto-Backups & Safe Restore (`#33`):** Consistent SQLite online backups (`Connection.backup()`) into gitignored `itrack-issues/.backups/` (keeping last `15`) automatically snapshotted before destructive operations (`bulk delete`, `import`, `gc`, `ledger rebuild`, and `backup restore`), plus manual `backup create|list|restore|prune`, REST `/api/backups`, MCP `itrack_backups`, Web UI Ops card, and TUI Ops `B`/`K`.
  4. **Optimistic Concurrency Guard (`#33`):** Automatic `If-Match` / `ETag` (`expected_updated_at`) protection across Web UI Edit Form, Issues Inline Quick-Edit, Kanban drags, and TUI Edit/Quick-Edit (HTTP `409 Conflict`, `code="stale_version"` with **Reload Latest** / **Force Overwrite** recovery banner in Web UI), plus opt-in `--expected-updated-at` in CLI / `If-Match` in REST / `expected_updated_at` in MCP (100% backward-compatible for stateless scripts).
  5. **"Needs My Attention" Inbox (`#34`):** Dedicated top-nav **`Inbox`** tab (`#/inbox`) with live attention-count badge in Web UI, dedicated **`8:Inbox`** view in TUI (`itrack.py tui --view inbox`), CLI `itrack.py inbox [--for <ACTOR>] [--limit 50]`, REST `GET /api/inbox`, and MCP `itrack_inbox` — unifying pending reviews, failed verifications, stale claims, `@mentions`, and blocked issues with inline **Approve / Request Changes / Reap / Open** actions.
  6. **Milestone Critical Path & Time-in-Status Bottleneck Analytics (`#34`):** Enriched `stats`, `milestone list`, Web UI `#/stats`, TUI `6:Ops`, and MCP `itrack_stats` with longest open blocking DAG **Critical Path** chains (`head_blocker` + nodes) and **Time-in-Status** bottleneck breakdowns (`avg_hours`, `p90_hours`, `max_hours`, `samples`, `bottleneck_status` reconstructed from `activity_log`).
  7. **Web UI Inline Quick-Edit Table & Kanban Polish (`#35`):** Compact inline Status (protecting singleton `repo`), Priority, and Assignee quick-edit controls directly in the Web UI Issues table (sending `If-Match`), Kanban drag-over visual highlight + inline priority selects + `If-Match` drop guards, and matching TUI Issues `Q` quick-edit hotkey.
  8. **Security-First Machine-Local Event Hooks / Notifications (`#35`):** Stored strictly in gitignored machine-local `itrack-issues/local-hooks.json` (NEVER committed to Git so cloning untrusted repos can never auto-execute commands), supporting `desktop_notify`, `log_file`, and `command` (`shell=False` + `shlex.split` + `ITRACK_EVENT_*` env vars) dispatched post-commit outside SQLite locks via `hook list|add|remove|test`, REST `/api/hooks`, MCP `itrack_hooks`, Web UI Ops card, and TUI Ops `h`.
  - **Complete `--self-learn` & Onboarding Coverage:** Every single v2.2.0 feature, command, flag, MCP tool, TUI view, and anti-pitfall is documented in `--self-learn`, `--options`, and fenced Continuation Mode instructions.

### Previous Releases (`v2.1.1` / `v2.1.0`)
- **v2.1.1 — Sharpened `--self-learn` & Continuation Onboarding Guidance for Live `repo` State & Agent Discretion (Fixes #31):**
  - Updated Section `0b` and `rules.singleton_repo_issue` in `itrack_core/discovery.py` plus the fenced Continuation Mode snippet in `itrack_core/onboarding.py` to explicitly train AI agents that they may use **any** iTrack features at their discretion and can also maintain a **live repo-wide operational status & current-focus log** (what they are currently working on across the repo and latest updated state) on the ever-open singleton `repo` Captain's Log ticket alongside releases, migrations, decisions, and caveats.
- **v2.1.0 — Awesome Unified Full-Workspace Search Across All 3 Interfaces + REST API + MCP + `--self-learn` (Fixes #30):**
  - **Expanded Live-Synced 12-Column FTS5 Index:** Now indexes issues (`#N`, summary, description, labels, file scopes, milestone, assignee, reporter, remote link), comments (with tags, commit SHA & release metadata), acceptance checklists, linked Git commits (SHA, branch, author, subject, files), verification runs (command, status, excerpt), review notes, attachments, and the singleton `repo` Captain's Log — automatically re-synced on every sub-entity mutation.
  - **Rich GitHub/Linear Query DSL + Boolean + Regex + Fuzzy + Automatic "Did you mean?":** Supports `status:`, `-status:`, `type:`, `priority:`, `label:`, `assignee:me|none`, `reporter:`, `milestone:`, `tag:`, `scope:<glob>`, `sha:/commit:`, `review:`, `verify:`, `has:`, `is:`, `created:/updated:/due:` (relative `>7d`/`>24h` & ISO dates), `in:`, `entity:`, `sort:`, `"exact phrase"`, `OR`, `-negation`, inline `/regex/` or `--regex`, typo-tolerant `--fuzzy`, and automatic `"Did you mean?"` suggestions on zero hits — all zero-dependency stdlib + SQLite FTS5.
  - **Weighted BM25 Ranking, Highlighted Snippets, Live Facets, Flat Cross-Entity Hits & Agent Token Packing:** Returns weighted relevance scores with exact `#N`/SHA/phrase/recency boosts, matched-field attribution (`matched_fields`, `matches[]`) with centered highlighted snippets, both issue-grouped (`--mode grouped`) and flat cross-entity (`--mode hits`) modes, live facet counts (`by_status`, `by_type`, `by_priority`, `by_entity`, `by_label`, `by_tag`), `--compact --max-tokens` LLM packing, `--explain` score/query debugging, and workspace-local SQLite search history (excluded from `ledger.jsonl`).
  - **100% Three-Way Interface Parity + MCP:**
    - **Web UI:** New dedicated **`Search`** top-nav tab (`#/search`) with query bar, Grouped/Flat-Hits/Regex/Fuzzy/Explain toggles, entity pills, clickable qualifier & facet chips, XSS-safe `<mark>` snippets, `"Did you mean?"` recovery, Compact LLM modal, Save-as-View, and recent search history; **upgraded `Ctrl/Cmd+K` Command Palette** with live instant workspace search & snippet previews; and full DSL support + `Deep Search` shortcut in the Issues search bar.
    - **Terminal TUI:** New dedicated **`7:Search`** view (`itrack.py tui --view search`) with query prompt (`/`), mode/regex/fuzzy/explain/entity toggles (`m`/`x`/`z`/`E`/`t`), facet bar, snippet previews, apply-suggestion (`a`), history (`H`/`C`), Save-as-View (`V`), and `Enter` to open the matched issue.
    - **CLI, REST & MCP:** Upgraded `itrack.py search` (+ full DSL in `list`/`board`/`todo list`), new REST routes `GET /api/search`, `GET|DELETE /api/search/history`, `GET /api/search/help`, and new MCP tools `itrack_search` & `itrack_search_history`.
  - **Prescriptive AI Agent Search Playbook in `--self-learn` & Onboarding:** Teaches agents to search before creating duplicates, search institutional memory (`tag:decision`, `tag:caveat`, `scope:<path>`, `in:commits`, `type:repo`) before refactoring unfamiliar areas, and use `--compact --max-tokens`, `--mode hits`, `--regex`, and `--fuzzy` cleanly.

### Previous Milestone (`v2.0.0`)
- **Complete v2.0.0 Agentic Superpowers Suite — 100% Three-Way CLI ↔ Web GUI ↔ TUI Parity (+ REST API & MCP) (Fixes #19, #20, #21, #22, #23, #24, #26, #27, #28):**
  - **Git & Multi-Worktree Superpowers (`#20`):**
    - Deterministic human-diffable JSONL ledger (`itrack-issues/ledger.jsonl` via `ledger status|sync|rebuild`) and zero-conflict 3-way Git merge driver (`merge-driver status|install|remove|run`) that cleanly merges concurrent branches and renumbers colliding issue IDs.
    - Content-addressed SHA-256 asset deduplication, orphan pruning, disk-budget reporting, and SQLite `VACUUM` (`gc [--dry-run] [--budget-mb N]`).
    - One-command SHA-256-verified drop-in self-upgrader (`upgrade --check|--zip|--sha256`) that swaps `./itrack/` without touching `./itrack-issues/`, runs SQLite migrations, and refreshes Continuation Mode onboarding fences.
  - **Multi-Agent & Swarm Coordination (`#21`):**
    - Timed claim leases (`claim --ttl 30m`), heartbeats (`heartbeat <N>`), and stale-claim recovery (`reap-stale [--dry-run]`).
    - Declared file/path ownership globs (`--scope`, `scope list|set|add|remove|check`) with live overlap warnings, `next --avoid-scope-conflicts`, and `claim --strict-scopes`.
    - Lightweight human approval / review gates (`review request|approve|changes-requested|status|list`) with audit history and optional `--require-approved` close gate.
  - **Proof-of-Work & Visual Evidence (`#22`):**
    - Structured verification ledger (`verify record|run|list`) + optional close gates (`--require-checklist-complete`, `--require-green-verify`, `--require-approved`).
    - Automatic `git diff --numstat` summary tables embedded on sync-point/progress comments (`--diff-stat` / Web UI checkbox / TUI prompt).
    - Interactive **Before/After Visual Comparison Slider** (plus Side-by-Side mode) inside the Web UI Image Lightbox, auto-paired from `Before` / `After` image alt text.
  - **LLM Context & Institutional Memory (`#23`):**
    - Token-budgeted HTML-free Compact Context Packer (`context <N> --compact --max-tokens 1500`, REST `?compact=true`, MCP `itrack_compact_context`, TUI `x`, Web UI `Compact Context` modal).
    - First-class typed comment tags (`--tag decision|caveat|blocker|release|sync-point|verification|review`) with workspace/issue filtering and automatic surfacing in `context` & `resume`.
    - Smart FTS5 BM25 + token Jaccard duplicate & related-issue detector (`similar "<query>"`, `create --check-duplicates` / `--fail-on-duplicate`, live Web UI duplicate strip, TUI `F`).
  - **Automation, Diagnostics & Remote Bridge (`#24`):**
    - Workspace Health & Integrity Auditor (`doctor [--fix]`) checking SQLite integrity, WAL, `.gitignore`, ledger, assets, stale claims, onboarding, and Git hooks.
    - Automatic grouped Markdown & JSON Release Changelog Generator (`changelog --since <TAG|DATE> [--milestone ...] [--output ...]`).
    - Reusable project issue templates/blueprints (`template seed|list|show|create|delete` + 4 built-ins: `bug-report`, `cli-ui-parity-feature`, `security-audit`, `release-checklist`, applied via `create --template`).
    - Optional opt-in GitHub & GitLab Remote Issue Bridge (`remote status|link|pull|push`, zero background network calls).
  - **Ever-Open Singleton `repo` Captain's Log (`#28`) & Bootstrap Legacy Migration (`#27`):**
    - Added protected singleton `issue_type="repo"` (`itrack.py repo [--ensure]`, pinned in `resume`, Ops tab & TUI `R`), permanently guarded against close/cancel/resolve/archive/delete/bulk-mutate and excluded from work queues and lead-time metrics.
    - Added thorough Bootstrap Mode legacy-tracker migration guidance (`TODO.md`, `POTENTIAL.md`, `TASKS.md`, `ROADMAP.md`, `SYNCPOINT.md` -> iTrack) and complete, detailed `--self-learn` instructions for **every single v2.0.0 feature** (`#26`).
  - **New Web UI Ops Tab (`#/ops`) & Expanded 6-View TUI (`itrack.py tui`) + 15 New MCP Tools:** Every single v2.0.0 capability is directly operable from CLI, Web GUI, Terminal TUI, REST API, and stdio MCP.

### Highlights
- **Precompiled `.egg` Core:** `itrack_core` is compiled to sourceless `.pyc` bytecode inside `{egg_filename}` and loaded automatically by `itrack.py` and `itrack-server.py` via `zipimport`.
- **Agent Bootstrap Guide:** `itrack/INSTALLATION-INSTRUCTIONS.md` walks AI agents and humans through unpacking, optional virtualenv setup, `--self-learn`, `--init`, and verification.
- **Self-Discovery Ladder:** Progressive `itrack.py` -> `--help` -> `--options` (human manual) / `--self-learn` (AI agent prompt).
- **Safe Workspace Initialization (`--init`):** Creates `./itrack-issues` (or `--data-dir` / `ITRACK_DATA_DIR`) with `.itrack-marker.json` + SQLite `itrack_meta` provenance, rejecting unrelated non-empty foreign directories safely.
- **Full CLI <-> Web UI Parity:** Sequential auto-numbered issues, mandatory single-line summary & rich-text description, rich-text comments (add/edit/delete, bold/italic/underline/strike/code/lists/links/embedded images + XSS sanitization), first-class binary/image/document attachments (add/list/download/remove), bidirectional relationships, global labels, clone/archive/restore/bulk operations, pagination, multi-criteria filtering, SQLite FTS5 search, sorting, activity audit history, JSON/CSV/Markdown export & lossless JSON import, and detached background server lifecycle control.
"""


def publish_release(zip_path: Path, version: str, egg_filename: str, sha256: str, repo: str) -> str:
    tag = f"v{version}"
    title = f"iTrack {tag} — Self-Discoverable CLI & Web UI Issue Tracker"
    notes = render_release_notes(version, egg_filename, zip_path.name, sha256)

    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".md", delete=False) as tf:
        tf.write(notes)
        notes_path = Path(tf.name)

    try:
        exists = subprocess.run(
            ["gh", "release", "view", tag, "--repo", repo],
            capture_output=True,
            text=True,
        ).returncode == 0
        if exists:
            subprocess.run(
                ["gh", "release", "upload", tag, str(zip_path), "--clobber", "--repo", repo],
                check=True,
            )
            subprocess.run(
                ["gh", "release", "edit", tag, "--target", "main", "--title", title, "--notes-file", str(notes_path), "--repo", repo],
                check=True,
            )
        else:
            subprocess.run(
                ["gh", "release", "create", tag, str(zip_path), "--target", "main", "--title", title, "--notes-file", str(notes_path), "--repo", repo],
                check=True,
            )
        view_res = subprocess.run(
            ["gh", "release", "view", tag, "--repo", repo, "--json", "url,tagName,assets"],
            capture_output=True,
            text=True,
            check=True,
        )
        return view_res.stdout.strip()
    finally:
        notes_path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build and verify iTrack compiled .egg release zip.")
    parser.add_argument("--output-dir", default=str(REPO_ROOT / "dist"), help="Directory for output zip (default: ./dist).")
    parser.add_argument("--no-verify", action="store_true", help="Skip end-to-end verification of the built zip.")
    parser.add_argument("--publish", action="store_true", help="Create or update the GitHub Release via gh.")
    parser.add_argument("--repo", default="ddastoor/itrack", help="GitHub repository (default: ddastoor/itrack).")
    parser.add_argument("--copy-to", default=None, help="Optional extra file path to copy the built zip to.")
    args = parser.parse_args()

    zip_path, egg_rel, version, digest = build_release_bundle(Path(args.output_dir).resolve())
    egg_filename = egg_rel.name
    print(f"Built {zip_path} (version={version}, egg={egg_filename}, sha256={digest})")

    if not args.no_verify:
        verify_release_bundle(zip_path, egg_filename)
        print("Verified compiled .egg zipimport, zero .py core files, bare CLI discovery/CRUD, and server lifecycle.")

    if args.copy_to:
        copy_target = Path(args.copy_to).expanduser().resolve()
        copy_target.parent.mkdir(parents=True, exist_ok=True)
        if copy_target != zip_path.resolve():
            shutil.copy2(zip_path, copy_target)
        print(f"Copied release zip to {copy_target}")

    if args.publish:
        rel_json = publish_release(zip_path, version, egg_filename, digest, args.repo)
        print(rel_json)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
