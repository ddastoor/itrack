import hashlib
import json
import os
import pathlib
import re
import shutil
import signal
import subprocess
import tarfile
import tempfile

# ---------------------------------------------------------------------------
# Configuration & Model Tier Routing
# ---------------------------------------------------------------------------
ROOT = pathlib.Path(WORKSPACES[0]).resolve() if WORKSPACES else pathlib.Path.cwd().resolve()
WORKFLOW_DIR = ROOT / ".workflow"
SPEC_PATH = WORKFLOW_DIR / "feature-spec.md"
PLAN_PATH = WORKFLOW_DIR / "change-code-plan.md"
LOCKED_TESTS_PATH = WORKFLOW_DIR / "locked-tests.json"
FAILURES_DIR = WORKFLOW_DIR / "failures"
BLOCKED_REPORT_PATH = WORKFLOW_DIR / "blocked-report.md"

# Active session does not run on gemini-4-carbon-high -> MODEL_HIGH maps to "pro"
MODEL_HIGH = "pro"
MODEL_CODER = "flash"
MODEL_LOW = "flash_lite"

RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"type": "string"},
        "summary": {"type": "string"},
    },
    "required": ["status", "summary"],
}

DEFAULT_FAST_BUILD_CMD = (
    "/home/dastoor/.venvs/itrack/bin/python -B -c "
    '"import ast, pathlib; '
    "files = [pathlib.Path('itrack.py'), pathlib.Path('itrack-server.py'), "
    "*sorted(pathlib.Path('itrack_core').glob('*.py')), pathlib.Path('scripts/build_release.py')]; "
    "[ast.parse(p.read_text(encoding='utf-8'), filename=str(p)) for p in files]; "
    "import itrack_core; itrack_core.build_parser(); print('syntax_ok:', itrack_core.VERSION)\""
)

DEFAULT_CMD_MANIFEST = {
    "fast_build_cmd": DEFAULT_FAST_BUILD_CMD,
    "test_suites": [
        {
            "name": "unit_and_cli",
            "cmd": "/home/dastoor/.venvs/itrack/bin/python -B -m pytest -p no:cacheprovider tests/unit_and_cli -v",
            "timeout": 1800,
        },
        {
            "name": "ui_e2e",
            "cmd": "/home/dastoor/.venvs/itrack/bin/python -B -m pytest -p no:cacheprovider tests/ui_e2e -v",
            "timeout": 1800,
        },
        {
            "name": "release_bundle",
            "cmd": "/home/dastoor/.venvs/itrack/bin/python scripts/build_release.py",
            "timeout": 600,
        },
    ],
    "requires_live_browser_agent": False,
}

EXCLUDED_SNAPSHOT_NAMES = {
    ".workflow",
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "itrack-issues",
    ".itrack_data",
    "dist",
}


# ---------------------------------------------------------------------------
# Subprocess, Hash, Checkpoint & Locked-Test Helpers
# ---------------------------------------------------------------------------
def cleanup_stray_data_dirs() -> None:
    """Remove accidental root itrack-issues/ or .itrack_data/ created during ad-hoc test commands."""
    for name in ("itrack-issues", ".itrack_data"):
        candidate = ROOT / name
        if candidate.is_dir():
            shutil.rmtree(candidate, ignore_errors=True)
        elif candidate.exists() or candidate.is_symlink():
            candidate.unlink(missing_ok=True)


def run_cmd(cmd: str, timeout: int = 1800) -> tuple[int, str, str]:
    """Run a shell command in ROOT with process-group cleanup on timeout."""
    proc = subprocess.Popen(
        cmd,
        shell=True,
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
        return proc.returncode, stdout or "", stderr or ""
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            proc.kill()
        stdout, stderr = proc.communicate()
        timeout_msg = f"\n[TIMEOUT] Command exceeded {timeout}s and was terminated: {cmd}\n"
        return 124, stdout or "", (stderr or "") + timeout_msg


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def normalize_rel_path(path_str: str) -> str:
    p = pathlib.Path(path_str)
    if p.is_absolute():
        return os.path.relpath(str(p.resolve()), str(ROOT))
    return os.path.relpath(str((ROOT / p).resolve()), str(ROOT))


def snapshot_locked_tests() -> tuple[bytes, dict[str, bytes]]:
    """Capture raw bytes of locked-tests.json and every listed locked test file."""
    if not LOCKED_TESTS_PATH.exists():
        raise RuntimeError(f"Missing {LOCKED_TESTS_PATH} after Phase 3.")
    raw_manifest = LOCKED_TESTS_PATH.read_bytes()
    data = json.loads(raw_manifest.decode("utf-8"))
    paths = data.get("locked_tests", [])
    if not isinstance(paths, list) or not paths:
        raise RuntimeError(f"{LOCKED_TESTS_PATH} must contain a non-empty 'locked_tests' list.")

    files_map: dict[str, bytes] = {}
    for p in paths:
        rel = normalize_rel_path(p)
        if rel.startswith(".."):
            raise RuntimeError(f"Locked test path escapes workspace root: {p}")
        abs_p = ROOT / rel
        if not abs_p.exists():
            raise RuntimeError(f"Locked test file listed in locked-tests.json does not exist: {rel}")
        files_map[rel] = abs_p.read_bytes()
    return raw_manifest, files_map


def enforce_locked_tests(manifest_bytes: bytes, files_map: dict[str, bytes]) -> list[str]:
    """Check git diff and SHA-256 hashes for locked tests; auto-revert unauthorized edits."""
    reverted: list[str] = []

    if not LOCKED_TESTS_PATH.exists() or LOCKED_TESTS_PATH.read_bytes() != manifest_bytes:
        LOCKED_TESTS_PATH.parent.mkdir(parents=True, exist_ok=True)
        LOCKED_TESTS_PATH.write_bytes(manifest_bytes)
        reverted.append(".workflow/locked-tests.json")

    if (ROOT / ".git").exists() and files_map:
        quoted = " ".join(f'"{rel}"' for rel in sorted(files_map.keys()))
        rc, diff_out, _ = run_cmd(f"git diff --name-only -- {quoted}", timeout=30)
        if rc == 0 and diff_out.strip():
            log(f"git diff detected edits on locked test paths: {diff_out.strip().splitlines()}")

    for rel, expected_bytes in files_map.items():
        abs_p = ROOT / rel
        if not abs_p.exists() or sha256_bytes(abs_p.read_bytes()) != sha256_bytes(expected_bytes):
            abs_p.parent.mkdir(parents=True, exist_ok=True)
            abs_p.write_bytes(expected_bytes)
            reverted.append(rel)

    if reverted:
        log(f"Auto-reverted unauthorized locked-test edits: {reverted}")
    return reverted


def maybe_git_write_tree() -> str | None:
    """Create a non-destructive git tree snapshot excluding .workflow/ when .git exists."""
    if not (ROOT / ".git").exists():
        return None
    with tempfile.NamedTemporaryFile(prefix="itrack_git_idx_", delete=False) as tmp:
        idx_path = tmp.name
    try:
        idx_copy = ROOT / ".git" / "index"
        if idx_copy.exists():
            shutil.copy2(idx_copy, idx_path)
        else:
            os.unlink(idx_path)
        env = os.environ.copy()
        env["GIT_INDEX_FILE"] = idx_path
        subprocess.run(["git", "add", "-A"], cwd=str(ROOT), env=env, capture_output=True)
        subprocess.run(["git", "reset", "-q", "--", ".workflow"], cwd=str(ROOT), env=env, capture_output=True)
        res = subprocess.run(["git", "write-tree"], cwd=str(ROOT), env=env, capture_output=True, text=True)
        if res.returncode == 0:
            return res.stdout.strip()
        return None
    finally:
        if os.path.exists(idx_path):
            os.unlink(idx_path)


def save_checkpoint(ckpt_root: pathlib.Path, name: str) -> dict:
    """Save a non-destructive workspace snapshot (excluding .workflow/ and build/cache dirs)."""
    tar_path = ckpt_root / f"{name}.tar.gz"
    failures_backup = ckpt_root / f"{name}_failures"

    def _filter(tarinfo: tarfile.TarInfo):
        parts = pathlib.Path(tarinfo.name).parts
        if any(part in EXCLUDED_SNAPSHOT_NAMES for part in parts):
            return None
        return tarinfo

    with tarfile.open(tar_path, "w:gz") as tf:
        for item in ROOT.iterdir():
            if item.name in EXCLUDED_SNAPSHOT_NAMES:
                continue
            tf.add(str(item), arcname=item.name, filter=_filter)

    if failures_backup.exists():
        shutil.rmtree(failures_backup)
    if FAILURES_DIR.exists():
        shutil.copytree(FAILURES_DIR, failures_backup)

    git_tree = maybe_git_write_tree()
    log(f"Saved checkpoint '{name}'" + (f" (git tree {git_tree[:12]})" if git_tree else ""))
    return {"name": name, "tar_path": tar_path, "failures_backup": failures_backup, "git_tree": git_tree}


def restore_checkpoint(ckpt: dict) -> None:
    """Revert workspace files (excluding .workflow/ and preserved caches) to checkpoint."""
    tar_path: pathlib.Path = ckpt["tar_path"]
    failures_backup: pathlib.Path = ckpt["failures_backup"]

    for item in list(ROOT.iterdir()):
        if item.name in EXCLUDED_SNAPSHOT_NAMES:
            continue
        if item.is_dir() and not item.is_symlink():
            shutil.rmtree(item)
        else:
            item.unlink()

    with tarfile.open(tar_path, "r:gz") as tf:
        tf.extractall(path=str(ROOT))

    if FAILURES_DIR.exists():
        shutil.rmtree(FAILURES_DIR)
    if failures_backup.exists():
        shutil.copytree(failures_backup, FAILURES_DIR)
    else:
        FAILURES_DIR.mkdir(parents=True, exist_ok=True)

    git_tree = ckpt.get("git_tree")
    log(f"Restored workspace to checkpoint '{ckpt['name']}'" + (f" (git tree {git_tree[:12]})" if git_tree else ""))


# ---------------------------------------------------------------------------
# Plan & Command Manifest Parsing
# ---------------------------------------------------------------------------
def parse_plan_commands() -> dict:
    """Extract build and test commands recorded in .workflow/change-code-plan.md."""
    if PLAN_PATH.exists():
        content = PLAN_PATH.read_text(encoding="utf-8")
        for match in re.finditer(r"```json\s*(\{.*?\})\s*```", content, flags=re.DOTALL):
            try:
                obj = json.loads(match.group(1))
                if isinstance(obj, dict) and ("fast_build_cmd" in obj or "test_suites" in obj):
                    return obj
            except json.JSONDecodeError:
                continue
    return dict(DEFAULT_CMD_MANIFEST)


def inspect_plan_checklist() -> tuple[int, list[str]]:
    """Return (checked_count, unchecked_lines) from .workflow/change-code-plan.md."""
    if not PLAN_PATH.exists():
        return 0, ["Missing .workflow/change-code-plan.md"]
    content = PLAN_PATH.read_text(encoding="utf-8")
    main_body = re.split(r"^##\s+Pending Fixes\b", content, maxsplit=1, flags=re.MULTILINE)[0]
    checked = re.findall(r"^\s*-\s*\[[xX]\]\s+(.+)$", main_body, flags=re.MULTILINE)
    unchecked = re.findall(r"^\s*-\s*\[ \]\s+(.+)$", main_body, flags=re.MULTILINE)
    return len(checked), unchecked


def inspect_phase2_non_test_unchecked() -> list[str]:
    """Identify unchecked non-test implementation items before Phase 3."""
    _, unchecked = inspect_plan_checklist()
    return [
        item
        for item in unchecked
        if not re.search(r"\b(phase\s*3|test suite|unit_and_cli|ui_e2e|write .* tests?)\b", item, flags=re.I)
    ]


def estimate_failure_count(output: str, returncode: int) -> int:
    """Parse pytest/script failure counts; guarantee >= 1 whenever returncode != 0."""
    if returncode == 0:
        return 0

    tail = "\n".join(output.splitlines()[-60:])
    total = 0

    for m in re.finditer(r"(\d+)\s+(?:failed|errors?)\b", tail, flags=re.IGNORECASE):
        total += int(m.group(1))

    if total == 0:
        fail_lines = re.findall(r"(?:^FAIL[:\s]|^FAILED\s|^ERROR[:\s]|AssertionError)", output, flags=re.MULTILINE)
        total = len(fail_lines)

    return max(1, total)


async def run_phase_agent(prompt: str, role: str, model: str) -> dict:
    """Invoke a fresh single-use agent in a clean context with mandatory finish schema."""
    wrapped_prompt = (
        f"{prompt.strip()}\n\n"
        "IMPORTANT WORKFLOW & RELEASE RULES:\n"
        "1. Hold ALL `VERSION` bumps, `git commit`, `git tag`, `git push`, and GitHub Release publishing during "
        "intermediate workflow phases; the outer coordinator handles version bump & release publishing after the workflow completes.\n"
        "2. Never run bare `pytest` at repository root (retained legacy `tests/test_01..test_09` target an incompatible "
        "v2.0.0 architecture); always target `tests/unit_and_cli` and `tests/ui_e2e` explicitly.\n"
        "3. Never inspect or modify retained legacy pre-refactor files (`tests/test_01..test_09`, `tests/conftest.py`, "
        "`tests/helpers.py`, `tests/run_all.py`, `.env.example`, `todo.md`).\n"
        "4. When finished with this phase, you MUST call your `finish` tool with JSON matching "
        '`{"status": "ok", "summary": "<concise summary of what you completed>"}`.'
    )
    return await agent(
        prompt=wrapped_prompt,
        schema=RESULT_SCHEMA,
        role=role,
        type_name="self",
        workspace="inherit",
        model=model,
    )


async def execute_phase_4(attempt: int, cmd_cfg: dict) -> tuple[int, list[str]]:
    """Run 0-token subprocess build + test suites (+ optional flash_lite browser check)."""
    phase(f"Phase 4: Test Execution #{attempt}")

    if FAILURES_DIR.exists():
        shutil.rmtree(FAILURES_DIR)
    FAILURES_DIR.mkdir(parents=True, exist_ok=True)
    cleanup_stray_data_dirs()

    failing_test_count = 0
    failure_files: list[str] = []

    fast_build_cmd = (cmd_cfg.get("fast_build_cmd") or "").strip()
    if fast_build_cmd:
        log(f"Running fast syntax/build check: {fast_build_cmd}")
        rc, out, err = run_cmd(fast_build_cmd, timeout=300)
        if rc != 0:
            combined = f"COMMAND: {fast_build_cmd}\nEXIT_CODE: {rc}\n\n--- STDOUT ---\n{out}\n\n--- STDERR ---\n{err}\n"
            (FAILURES_DIR / "build.log").write_text(combined, encoding="utf-8")
            cnt = max(5, estimate_failure_count(out + "\n" + err, rc))
            failing_test_count += cnt
            failure_files.append("build.log")
            log(f"Fast build FAILED (exit {rc}, counted {cnt} failures)")
        else:
            log("Fast syntax/build check passed.")

    suites = cmd_cfg.get("test_suites") or []
    if not suites:
        (FAILURES_DIR / "config.log").write_text("No test_suites configured in .workflow/change-code-plan.md!\n", encoding="utf-8")
        failing_test_count += 10
        failure_files.append("config.log")

    for idx, suite in enumerate(suites):
        raw_name = suite.get("name") or f"suite_{idx + 1}"
        safe_name = re.sub(r"[^a-zA-Z0-9_.-]+", "_", raw_name).strip("_") or f"suite_{idx + 1}"
        cmd = (suite.get("cmd") or "").strip()
        if not cmd:
            continue
        default_timeout = 600 if "release" in safe_name else 1800
        suite_timeout = int(suite.get("timeout") or default_timeout)
        log(f"Running CLI suite '{safe_name}' (timeout={suite_timeout}s): {cmd}")
        rc, out, err = run_cmd(cmd, timeout=suite_timeout)
        if rc != 0:
            combined = f"SUITE: {safe_name}\nCOMMAND: {cmd}\nEXIT_CODE: {rc}\n\n--- STDOUT ---\n{out}\n\n--- STDERR ---\n{err}\n"
            (FAILURES_DIR / f"{safe_name}.log").write_text(combined, encoding="utf-8")
            cnt = estimate_failure_count(out + "\n" + err, rc)
            failing_test_count += cnt
            failure_files.append(f"{safe_name}.log")
            log(f"Suite '{safe_name}' FAILED (exit {rc}, counted {cnt} failures)")
        else:
            log(f"Suite '{safe_name}' PASSED.")

    if cmd_cfg.get("requires_live_browser_agent", False):
        browser_instructions = cmd_cfg.get("live_browser_instructions") or (
            "Start the UI server locally, verify UI fixes against .workflow/change-code-plan.md without editing files, "
            "stop the server, and write any failure trace verbatim to .workflow/failures/browser.log."
        )
        log("Running optional live browser verification via MODEL_LOW ('flash_lite')...")
        res = await run_phase_agent(
            prompt=(
                "Execute live browser verification ONLY as specified in `.workflow/change-code-plan.md`.\n"
                f"Instructions: {browser_instructions}\n"
                "- Do NOT modify any source or test files.\n"
                "- If ANY check fails, write verbatim failure trace into `.workflow/failures/browser.log` and finish status='failed'.\n"
                "- If ALL checks pass, ensure `.workflow/failures/browser.log` does not exist and finish status='ok'."
            ),
            role=f"Live Browser Check #{attempt}",
            model=MODEL_LOW,
        )
        browser_log = FAILURES_DIR / "browser.log"
        if browser_log.exists() and browser_log.read_text(encoding="utf-8").strip():
            failing_test_count += 1
            failure_files.append("browser.log")
        elif str(res.get("status", "")).lower() not in ("ok", "pass", "passed", "success"):
            browser_log.write_text(f"Browser verification non-ok: {json.dumps(res)}\n", encoding="utf-8")
            failing_test_count += 1
            failure_files.append("browser.log")

    checked_count, unchecked_items = inspect_plan_checklist()
    if checked_count == 0 and not unchecked_items:
        (FAILURES_DIR / "checklist.log").write_text(
            "No acceptance checklist items (`- [ ]` / `- [x]`) found in .workflow/change-code-plan.md.\n",
            encoding="utf-8",
        )
        failing_test_count += 1
        failure_files.append("checklist.log")
    elif unchecked_items:
        body = "Unchecked acceptance checklist items remain in .workflow/change-code-plan.md:\n" + "\n".join(
            f"- [ ] {item}" for item in unchecked_items
        ) + "\n"
        (FAILURES_DIR / "checklist.log").write_text(body, encoding="utf-8")
        failing_test_count += len(unchecked_items)
        failure_files.append("checklist.log")
        log(f"{len(unchecked_items)} checklist item(s) remain unchecked.")

    cleanup_stray_data_dirs()
    actual_logs = [p.name for p in sorted(FAILURES_DIR.iterdir()) if p.is_file() and p.stat().st_size > 0]
    if actual_logs and failing_test_count == 0:
        failing_test_count = len(actual_logs)

    log(f"Phase 4 #{attempt} summary: failing_test_count={failing_test_count}, failure_logs={actual_logs}")
    return failing_test_count, actual_logs


def write_blocked_report(best_failures: int, fixes_tried: list[str], reason: str) -> None:
    excerpts: list[str] = []
    if FAILURES_DIR.exists():
        for p in sorted(FAILURES_DIR.iterdir()):
            if p.is_file():
                txt = p.read_text(encoding="utf-8", errors="replace")
                snippet = txt[-4000:] if len(txt) > 4000 else txt
                excerpts.append(f"### `{p.name}`\n```text\n{snippet}\n```")

    fixes_md = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(fixes_tried)) or "- None recorded"
    excerpts_md = "\n\n".join(excerpts) or "No failure log files captured."

    report = (
        "# Workflow Blocked Report\n\n"
        f"## Termination Reason\n{reason}\n\n"
        f"## Remaining Failure Count (Best Checkpoint)\n`{best_failures}`\n\n"
        f"## Fixes Tried\n{fixes_md}\n\n"
        f"## Verbatim Stack Trace Excerpts\n{excerpts_md}\n\n"
        "## Recommended Manual Resolution\n"
        "1. Inspect `.workflow/failures/` logs and `.workflow/change-code-plan.md` (`## Pending Fixes`).\n"
        "2. Verify locked spec assertions in `.workflow/locked-tests.json` against `.workflow/change-code-plan.md`.\n"
        "3. Apply targeted implementation fixes and re-run tests.\n"
    )
    BLOCKED_REPORT_PATH.write_text(report, encoding="utf-8")
    log(f"Wrote blocked report to {BLOCKED_REPORT_PATH}")


# ---------------------------------------------------------------------------
# Main Orchestration Pipeline (Phases 1 -> 6 + Circuit Breaker)
# ---------------------------------------------------------------------------
async def main():
    WORKFLOW_DIR.mkdir(parents=True, exist_ok=True)
    for stale in (PLAN_PATH, LOCKED_TESTS_PATH, BLOCKED_REPORT_PATH):
        if stale.exists():
            stale.unlink()
    if FAILURES_DIR.exists():
        shutil.rmtree(FAILURES_DIR)
    cleanup_stray_data_dirs()

    ckpt_root = pathlib.Path(tempfile.mkdtemp(prefix="itrack_wf_ckpts_"))
    log(f"Starting 10-feature + AI self-learn workflow in {ROOT}")

    try:
        # ===================================================================
        # PHASE 1: Scoped Architecture Plan (MODEL_HIGH)
        # ===================================================================
        phase("Phase 1: Scoped Architecture Plan")
        manifest_json = json.dumps(DEFAULT_CMD_MANIFEST, indent=2)
        p1_res = await run_phase_agent(
            prompt=(
                "Read `.workflow/feature-spec.md` and `SPEC.md`, then inspect ONLY the directly relevant active files:\n"
                "- `itrack.py`, `itrack-server.py`, `itrack_core/__init__.py`, `itrack_core/models.py`, "
                "`itrack_core/storage.py`, `itrack_core/exporter.py`, `itrack_core/server_ctl.py`, "
                "`itrack_core/discovery.py`, `itrack_core/cli.py`, `itrack_core/api.py`, `itrack_core/ui.py`\n"
                "- `scripts/build_release.py`, `INSTALLATION-INSTRUCTIONS.md`\n"
                "- `tests/parity_helpers.py`, `tests/unit_and_cli/test_self_discovery_and_init.py`, "
                "`tests/unit_and_cli/test_bug_hunt_regressions.py`, `tests/ui_e2e/conftest.py`\n\n"
                "Do NOT modify any source or test files in Phase 1.\n\n"
                "Design a clean, backward-compatible, 100%-parity architecture for ALL 11 items in `.workflow/feature-spec.md`, "
                "honoring these hard engineering invariants:\n"
                "- **Modular New Subsystems**: Keep new subsystems cleanly modular inside `itrack_core/` (e.g., "
                "`itrack_core/mcp_server.py`, `itrack_core/git_tracker.py`, `itrack_core/analytics.py`; remember "
                "`scripts/build_release.py` compiles `sorted(CORE_DIR.glob('*.py'))` automatically) so edits to "
                "`storage.py`, `cli.py`, `api.py`, and `ui.py` remain bounded and cohesive.\n"
                "- **100% Backward Compatibility**: Preserve all existing CLI commands/JSON envelopes, SQLite columns/tables "
                "(auto-migrating any new tables/columns safely on existing `itrack.db` files), REST endpoints, "
                "`parity_helpers.py` canonicalization, `test_self_discovery_and_init.py` contracts, `_egg_sort_key` tests, "
                "and all 27 existing Playwright E2E selectors (`/` still loads `#list-view` table mode by default; "
                "single-key shortcuts `j`/`k`/`c`/`/` ignore `<input>`, `<textarea>`, `<select>`, `[contenteditable]`, "
                "and modifier keys other than `Cmd/Ctrl+K`).\n"
                "- **Shutdown-Safe & Test-Safe SSE (`GET /api/events`)**: Support `?once=true` / `?limit=N` for deterministic "
                "CLI/TestClient consumption, wire a FastAPI `lifespan` `shutdown_event` (`asyncio.Event`) so open SSE streams "
                "exit in `<100ms` on `SIGTERM` (never hanging `uvicorn` shutdown in Playwright fixtures), and close "
                "`EventSource` cleanly in `ui.py` on `pagehide`/`beforeunload`.\n"
                "- **Multi-Python (`3.10`–`3.13`) Sourceless Packaging + Cross-Platform `server_ctl.py`**: Update "
                "`scripts/build_release.py`, `itrack.py`, and `itrack-server.py` so compiled `.egg` works on Python `3.12` "
                "(and any installed host `3.10`–`3.13`) PLUS bundles a sourceless universal fallback archive inside "
                "`EGG-INFO/` loaded by a small `importlib.abc.MetaPathFinder` when no `-py3.<minor>.egg` matches — with ZERO "
                "`.py` files under `itrack_core/` inside both the outer zip and `.egg` so existing `verify_release_bundle()` "
                "sourcelessness checks pass while Python `3.10`–`3.13` all import cleanly. Add `msvcrt` lock fallback when "
                "`fcntl` is absent (Windows) and `ps` fallback when `/proc` is absent (macOS) in `itrack_core/server_ctl.py`.\n"
                "- **Comprehensive Zero-Arg AI Self-Learn Onboarding**: Ensure `python3 itrack.py` (0 args) -> `--help` -> "
                "`--self-learn [--json]` & `--options [--json]` teaches a brand-new AI agent 100% of old + new features "
                "(ready queue, atomic claiming, dependency cycles, checklists, sub-issues/milestones, git-sync/hooks, "
                "saved views, board/graph/stats, live events, stdio MCP mode, `[SYNC-POINT]` handoffs, lifecycle rules, "
                "and strict guardrails).\n\n"
                "Write `.workflow/change-code-plan.md` containing:\n"
                "1. Scoped architecture plan and minimal file change list (including any new `itrack_core/*.py` modules).\n"
                "2. Exact file paths, SQLite migrations/tables, module exports (`itrack_core/__init__.py`), CLI commands/flags, "
                "and REST API signatures across all 11 spec items.\n"
                "3. Exact Web UI `data-testid` selectors for every new control/view/modal.\n"
                "4. A fenced ```json block with the verified command manifest (preserve timeouts >= 1800 for pytest suites):\n"
                f"```json\n{manifest_json}\n```\n"
                "5. An itemized `- [ ]` acceptance checklist mapped 1:1 to every spec requirement, separating Phase 2 "
                "implementation items from Phase 3 test-writing items cleanly."
            ),
            role="Phase 1: Scoped Architecture Plan",
            model=MODEL_HIGH,
        )
        log(f"Phase 1 complete: {p1_res.get('summary', '')}")
        cmd_cfg = parse_plan_commands()

        # ===================================================================
        # PHASE 2: Initial Implementation (MODEL_CODER)
        # ===================================================================
        phase("Phase 2: Initial Implementation")
        p2_res = await run_phase_agent(
            prompt=(
                "Read `.workflow/change-code-plan.md` and `.workflow/feature-spec.md` completely.\n"
                "Tasks:\n"
                "1. Implement every planned module, SQLite schema/migration, CLI command, REST endpoint, zero-CDN Web UI "
                "feature/`data-testid`, Multi-Python (`3.10`–`3.13`) release packaging/loader, `server_ctl.py` fallbacks, "
                "`FEATURES_CATALOG`, `discovery.py` (`ZERO_ARG_TEXT`, `--help`, `--options`, and exhaustive `--self-learn`), "
                "and `INSTALLATION-INSTRUCTIONS.md` strictly according to `.workflow/change-code-plan.md`.\n"
                "2. Maintain 100% backward compatibility with existing schemas, CLI commands, API routes, and SPA selectors.\n"
                "3. Do NOT modify files under `tests/`, and do NOT bump `VERSION` yet.\n"
                "4. Mark every implemented non-test `- [ ]` checklist item `[x]` in `.workflow/change-code-plan.md` "
                "(leave Phase 3 test-writing items unchecked for Phase 3).\n"
                f"5. Run the fast syntax/build check (`{cmd_cfg.get('fast_build_cmd')}`) and fix any error before calling `finish`."
            ),
            role="Phase 2: Initial Implementation",
            model=MODEL_CODER,
        )
        log(f"Phase 2 complete: {p2_res.get('summary', '')}")

        remaining_p2 = inspect_phase2_non_test_unchecked()
        if remaining_p2:
            phase("Phase 2b: Complete Remaining Implementation Items")
            log(f"Completing {len(remaining_p2)} unchecked implementation item(s) before Phase 3...")
            p2b_res = await run_phase_agent(
                prompt=(
                    "Read `.workflow/change-code-plan.md` and `.workflow/feature-spec.md`.\n"
                    f"These non-test implementation checklist items are still unchecked: {json.dumps(remaining_p2)}\n"
                    "Tasks:\n"
                    "1. Complete ALL remaining implementation items cleanly without breaking already-implemented features.\n"
                    "2. Do NOT modify files under `tests/`, and do NOT bump `VERSION` yet.\n"
                    "3. Mark every completed non-test `- [ ]` item `[x]` in `.workflow/change-code-plan.md`.\n"
                    f"4. Run `{cmd_cfg.get('fast_build_cmd')}` and verify clean exit 0 before calling `finish`."
                ),
                role="Phase 2b: Complete Implementation",
                model=MODEL_CODER,
            )
            log(f"Phase 2b complete: {p2b_res.get('summary', '')}")

        # ===================================================================
        # PHASE 3: Spec-Anchored Test Suite (MODEL_HIGH)
        # ===================================================================
        phase("Phase 3: Spec-Anchored Test Suite")
        p3_res = await run_phase_agent(
            prompt=(
                "Read `.workflow/feature-spec.md` and `.workflow/change-code-plan.md`.\n"
                "Tasks:\n"
                "1. Write comprehensive spec-anchored unit, functional, edge-case, integration, CLI-API-UI parity, "
                "stdio MCP, git-sync, multi-Python/cross-platform packaging, AI zero-arg -> `--self-learn` onboarding, "
                "and Playwright Chromium E2E tests under `tests/unit_and_cli/` (e.g. `tests/unit_and_cli/test_v114_features_and_parity.py`) "
                "and `tests/ui_e2e/` (e.g. `tests/ui_e2e/test_v114_board_graph_sse_stats_e2e.py`).\n"
                "2. Anchor tests strictly to `.workflow/feature-spec.md` and `.workflow/change-code-plan.md` contracts; "
                "do NOT copy implementation quirks or add load/stress tests.\n"
                "3. Do NOT modify application source files under `itrack_core/`, `itrack.py`, `itrack-server.py`, or `scripts/build_release.py`.\n"
                "4. Update `tests/parity_helpers.py` only if needed for canonical twin-store normalization of new fields/entities, "
                "and include ALL active test files under `tests/unit_and_cli/` and `tests/ui_e2e/` (plus `tests/parity_helpers.py` if touched) "
                'in `.workflow/locked-tests.json` as `{"locked_tests": [...]}` (never include retained legacy `tests/test_01..test_09`).\n'
                "5. Mark the Phase 3 test checklist items `[x]` in `.workflow/change-code-plan.md`, check `python3 -m py_compile` "
                f"on every new/edited test file, and run `{cmd_cfg.get('fast_build_cmd')}` before calling `finish`."
            ),
            role="Phase 3: Spec-Anchored Test Suite",
            model=MODEL_HIGH,
        )
        log(f"Phase 3 complete: {p3_res.get('summary', '')}")

        cmd_cfg = parse_plan_commands()
        cleanup_stray_data_dirs()
        locked_manifest_bytes, locked_files_map = snapshot_locked_tests()
        log(f"Locked {len(locked_files_map)} test file(s): {sorted(locked_files_map.keys())}")
        save_checkpoint(ckpt_root, "initial_post_phase3")

        # ===================================================================
        # PHASE 4-6: Bounded Repair Loop + Anti-Infinite-Loop Circuit Breaker
        # ===================================================================
        attempt = 1
        failing_test_count, failure_logs = await execute_phase_4(attempt, cmd_cfg)

        if failing_test_count == 0 and not failure_logs:
            log("ALL SUITES AND ACCEPTANCE CHECKLIST ITEMS PASSED ON ATTEMPT #1! Immediate green exit.")
            return {"status": "completed", "attempts": attempt, "failing_test_count": 0}

        best_failures = failing_test_count
        best_checkpoint = save_checkpoint(ckpt_root, f"best_attempt_{attempt}")
        best_locked_manifest = locked_manifest_bytes
        best_locked_files = dict(locked_files_map)

        max_retries = 4
        retries_used = 0
        stalled_coder_passes = 0
        last_reference_failures = failing_test_count
        escalation_used = False
        fixes_tried: list[str] = []

        while retries_used < max_retries:
            retries_used += 1
            log(
                f"Entering repair retry #{retries_used}/{max_retries} "
                f"(current failures={failing_test_count}, best_failures={best_failures})"
            )

            # ---------------------------------------------------------------
            # PHASE 5: Failure Triage (MODEL_HIGH)
            # ---------------------------------------------------------------
            phase(f"Phase 5: Failure Triage #{retries_used}")
            triage_res = await run_phase_agent(
                prompt=(
                    f"Repair Retry #{retries_used}: Read `.workflow/failures/*`, `.workflow/change-code-plan.md`, "
                    "`.workflow/feature-spec.md`, and ONLY the implicated source/test lines.\n"
                    "Tasks:\n"
                    "1. Mark genuinely passing acceptance checklist items `[x]` in `.workflow/change-code-plan.md`.\n"
                    "2. Write or replace a concise, actionable `## Pending Fixes` section at the end of `.workflow/change-code-plan.md` "
                    "with root causes, target source files/functions, and concrete code deltas.\n"
                    "3. Do NOT edit application source files in Phase 5.\n"
                    "4. Do NOT edit any file in `.workflow/locked-tests.json` UNLESS 100% certain a test assertion "
                    "directly contradicts `.workflow/feature-spec.md` or `.workflow/change-code-plan.md`."
                ),
                role=f"Phase 5: Failure Triage #{retries_used}",
                model=MODEL_HIGH,
            )
            log(f"Phase 5 #{retries_used} complete: {triage_res.get('summary', '')}")

            new_manifest_bytes, new_files_map = snapshot_locked_tests()
            if new_files_map != locked_files_map or new_manifest_bytes != locked_manifest_bytes:
                log("Phase 5 updated locked test snapshot (legitimate contract fix); refreshing snapshot.")
                locked_manifest_bytes = new_manifest_bytes
                locked_files_map = new_files_map
            cmd_cfg = parse_plan_commands()

            # ---------------------------------------------------------------
            # PHASE 6: Targeted Fix (MODEL_CODER)
            # ---------------------------------------------------------------
            phase(f"Phase 6: Targeted Fix #{retries_used}")
            fix_res = await run_phase_agent(
                prompt=(
                    f"Repair Retry #{retries_used}: Read `## Pending Fixes` in `.workflow/change-code-plan.md`.\n"
                    "Tasks:\n"
                    "1. Implement ONLY the fixes listed in `## Pending Fixes`.\n"
                    "2. NEVER modify, delete, or touch any path in `.workflow/locked-tests.json` (or `.workflow/locked-tests.json` itself).\n"
                    "3. Mark satisfied checklist items `[x]` in `.workflow/change-code-plan.md`.\n"
                    f"4. Run `{cmd_cfg.get('fast_build_cmd')}` and verify syntax/build succeeds before calling `finish`."
                ),
                role=f"Phase 6: Targeted Fix #{retries_used}",
                model=MODEL_CODER,
            )
            fix_summary = fix_res.get("summary", "")
            fixes_tried.append(f"Retry #{retries_used} (MODEL_CODER): {fix_summary}")
            log(f"Phase 6 #{retries_used} complete: {fix_summary}")

            enforce_locked_tests(locked_manifest_bytes, locked_files_map)
            fast_build_cmd = (cmd_cfg.get("fast_build_cmd") or "").strip()
            if fast_build_cmd:
                b_rc, _, b_err = run_cmd(fast_build_cmd, timeout=300)
                if b_rc != 0:
                    log(f"Post-Phase-6 fast build returned non-zero ({b_rc}): {b_err[:400]}")

            attempt += 1
            failing_test_count, failure_logs = await execute_phase_4(attempt, cmd_cfg)

            if failing_test_count == 0 and not failure_logs:
                log(f"ALL SUITES PASSED ON ATTEMPT #{attempt}! Immediate green exit.")
                return {"status": "completed", "attempts": attempt, "failing_test_count": 0}

            if failing_test_count < best_failures:
                log(f"Strict improvement: failures decreased {best_failures} -> {failing_test_count}.")
                best_failures = failing_test_count
                best_checkpoint = save_checkpoint(ckpt_root, f"best_attempt_{attempt}")
                best_locked_manifest = locked_manifest_bytes
                best_locked_files = dict(locked_files_map)
                stalled_coder_passes = 0
                last_reference_failures = failing_test_count
                if retries_used >= max_retries and max_retries < 8:
                    max_retries = min(8, retries_used + 1)
                    log(f"Extended max_retries to {max_retries} due to strict failure reduction.")
                continue

            if failing_test_count == last_reference_failures:
                stalled_coder_passes += 1
                log(f"MODEL_CODER stalled on {failing_test_count} (consecutive={stalled_coder_passes}).")
            elif failing_test_count > best_failures:
                log(f"Regression ({failing_test_count} > {best_failures}): restoring best_checkpoint.")
                restore_checkpoint(best_checkpoint)
                locked_manifest_bytes = best_locked_manifest
                locked_files_map = dict(best_locked_files)
                enforce_locked_tests(locked_manifest_bytes, locked_files_map)
                failing_test_count = best_failures
                last_reference_failures = best_failures
                stalled_coder_passes += 1
            else:
                last_reference_failures = failing_test_count
                stalled_coder_passes = 1

            if stalled_coder_passes >= 2 and not escalation_used:
                escalation_used = True
                phase("Stall Escalation: Direct Fix (MODEL_HIGH)")
                esc_res = await run_phase_agent(
                    prompt=(
                        "SINGLE STALL ESCALATION PASS: `MODEL_CODER` stalled twice on the same failure count.\n"
                        "Read `.workflow/failures/*`, `.workflow/change-code-plan.md`, `.workflow/feature-spec.md`, "
                        "and implicated source files.\n"
                        "Tasks:\n"
                        "1. Directly implement root-cause fixes across the application files.\n"
                        "2. Strictly preserve `.workflow/locked-tests.json` — do NOT edit any locked test file.\n"
                        "3. Mark satisfied checklist items `[x]` in `.workflow/change-code-plan.md`.\n"
                        f"4. Run `{cmd_cfg.get('fast_build_cmd')}` and verify syntax/build succeeds before finishing."
                    ),
                    role="Single Stall Escalation (MODEL_HIGH)",
                    model=MODEL_HIGH,
                )
                esc_summary = esc_res.get("summary", "")
                fixes_tried.append(f"Single Stall Escalation (MODEL_HIGH): {esc_summary}")
                log(f"Escalation pass complete: {esc_summary}")

                enforce_locked_tests(locked_manifest_bytes, locked_files_map)
                if fast_build_cmd:
                    run_cmd(fast_build_cmd, timeout=300)

                attempt += 1
                failing_test_count, failure_logs = await execute_phase_4(attempt, cmd_cfg)

                if failing_test_count == 0 and not failure_logs:
                    log(f"ALL SUITES PASSED AFTER STALL ESCALATION (Attempt #{attempt})!")
                    return {"status": "completed", "attempts": attempt, "failing_test_count": 0}

                if failing_test_count < best_failures:
                    best_failures = failing_test_count
                    best_checkpoint = save_checkpoint(ckpt_root, f"best_attempt_{attempt}")
                    best_locked_manifest = locked_manifest_bytes
                    best_locked_files = dict(locked_files_map)
                    stalled_coder_passes = 0
                    last_reference_failures = failing_test_count
                    if retries_used >= max_retries and max_retries < 8:
                        max_retries = min(8, retries_used + 1)
                else:
                    if failing_test_count > best_failures:
                        restore_checkpoint(best_checkpoint)
                        enforce_locked_tests(best_locked_manifest, best_locked_files)
                    write_blocked_report(
                        best_failures=best_failures,
                        fixes_tried=fixes_tried,
                        reason=(
                            f"Single MODEL_HIGH stall escalation failed to reduce failures "
                            f"(post-escalation={failing_test_count}, best={best_failures})."
                        ),
                    )
                    return {"status": "blocked", "attempts": attempt, "best_failures": best_failures}

        if failing_test_count > best_failures:
            restore_checkpoint(best_checkpoint)
            enforce_locked_tests(best_locked_manifest, best_locked_files)
        write_blocked_report(
            best_failures=best_failures,
            fixes_tried=fixes_tried,
            reason=f"Retry budget exhausted ({retries_used}/{max_retries} retries) with {best_failures} remaining failure(s).",
        )
        return {"status": "blocked", "attempts": attempt, "best_failures": best_failures}
    finally:
        cleanup_stray_data_dirs()
        if ckpt_root.exists():
            shutil.rmtree(ckpt_root, ignore_errors=True)


result = await main()
log(f"Workflow finished with result: {json.dumps(result)}")
result
