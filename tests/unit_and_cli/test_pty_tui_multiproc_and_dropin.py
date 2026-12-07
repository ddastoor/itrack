"""Real-world environment harnesses:
1. Linux PTY interactive curses TUI keystroke navigation
2. True multi-process (6 OS processes) concurrent SQLite WAL & FTS5 stress
3. Bare-stdlib (python3 -s) compiled release zip drop-in Bootstrap -> Continuation E2E
"""

from __future__ import annotations

import json
import multiprocessing
import os
from pathlib import Path
import pty
import select
import sqlite3
import subprocess
import sys
import time
import zipfile

import pytest

from itrack_core.ledger import sync_ledger
from itrack_core.search_engine import execute_unified_search
from itrack_core.storage import IssueStore, init_workspace
from scripts.build_release import build_release_bundle

REPO_ROOT = Path(__file__).resolve().parents[2]
ITRACK_PY = REPO_ROOT / "itrack.py"


def _multiproc_worker(data_dir_str: str, worker_id: int, out_queue: multiprocessing.Queue) -> None:
    """Separate OS process hammering SQLite WAL with atomic claims, writes, comments, and FTS search."""
    errors: list[str] = []
    claimed: list[int] = []
    created: list[int] = []
    store = IssueStore(data_dir_str)
    try:
        for step in range(4):
            try:
                c = store.claim_next_issue(actor=f"proc-{worker_id}", ttl="15m")
                if c is not None:
                    claimed.append(int(c["number"]))
                    store.add_comment(
                        c["number"],
                        f"Worker proc-{worker_id} step {step} progress note.",
                        author=f"proc-{worker_id}",
                    )
            except Exception as exc:
                errors.append(f"claim/comment worker={worker_id} step={step}: {type(exc).__name__}: {exc}")

            try:
                iss = store.create_issue(
                    f"MP issue w{worker_id}-s{step}",
                    f"Created concurrently by OS process {worker_id} at step {step}.",
                    priority="medium",
                    issue_type="task",
                    actor=f"proc-{worker_id}",
                )
                created.append(int(iss["number"]))
            except Exception as exc:
                errors.append(f"create worker={worker_id} step={step}: {type(exc).__name__}: {exc}")

            try:
                res = execute_unified_search(store, f"proc-{worker_id}", compact=True, max_tokens=600)
                assert isinstance(res.get("items"), list)
            except Exception as exc:
                errors.append(f"search worker={worker_id} step={step}: {type(exc).__name__}: {exc}")
    finally:
        store.close()
    out_queue.put({"worker": worker_id, "claimed": claimed, "created": created, "errors": errors})


@pytest.mark.slow
def test_real_pty_interactive_curses_tui_navigation(tmp_path: Path) -> None:
    """Launch real `itrack.py tui` inside a Linux PTY and drive live keystrokes across all 8 views."""
    if os.name != "posix":
        pytest.skip("POSIX PTY required")

    data_dir = tmp_path / "itrack-issues"
    init_workspace(data_dir)
    store = IssueStore(data_dir)
    try:
        store.create_issue("PTY TUI Smoke Ticket", "Verify live curses rendering in PTY.", priority="high", actor="tester")
    finally:
        store.close()

    master_fd, slave_fd = pty.openpty()
    env = os.environ.copy()
    env.update({"TERM": "xterm-256color", "LINES": "36", "COLUMNS": "120", "PYTHONUNBUFFERED": "1"})

    proc = subprocess.Popen(
        [sys.executable, "-B", str(ITRACK_PY), "--data-dir", str(data_dir), "tui"],
        stdin=slave_fd,
        stdout=slave_fd,
        stderr=slave_fd,
        env=env,
        close_fds=True,
    )
    os.close(slave_fd)

    captured = bytearray()

    def _drain(duration_sec: float) -> None:
        end = time.monotonic() + duration_sec
        while time.monotonic() < end:
            r, _, _ = select.select([master_fd], [], [], 0.05)
            if r:
                try:
                    chunk = os.read(master_fd, 8192)
                    if not chunk:
                        break
                    captured.extend(chunk)
                except OSError:
                    break

    try:
        _drain(0.6)
        # Walk through views 2->3->4->5->6->7->8->1, open help '?', dismiss, and quit 'q'
        for key in (b"2", b"3", b"4", b"5", b"6", b"7", b"8", b"1", b"?", b"?", b"q"):
            os.write(master_fd, key)
            _drain(0.18)
        rc = proc.wait(timeout=10)
        _drain(0.2)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
        try:
            os.close(master_fd)
        except OSError:
            pass

    output_text = captured.decode("utf-8", errors="replace")
    assert rc == 0, f"Interactive PTY TUI exited with {rc}. Output tail:\n{output_text[-800:]}"
    assert "Traceback" not in output_text, f"Unhandled Python traceback inside PTY TUI:\n{output_text[-1200:]}"
    assert "iTrack" in output_text


@pytest.mark.slow
def test_true_multiprocess_sqlite_wal_contention_and_integrity(tmp_path: Path) -> None:
    """Hammer a single SQLite DB from 6 separate OS processes simultaneously with zero collisions or corruption."""
    data_dir = tmp_path / "itrack-issues"
    init_workspace(data_dir)
    seed_store = IssueStore(data_dir)
    try:
        for i in range(18):
            seed_store.create_issue(
                f"Contention seed #{i + 1}",
                f"Ready ticket {i + 1} for multi-process atomic claiming.",
                priority="high" if i % 2 == 0 else "medium",
                actor="seeder",
            )
    finally:
        seed_store.close()

    ctx = multiprocessing.get_context("spawn")
    q: multiprocessing.Queue = ctx.Queue()
    workers = [
        ctx.Process(target=_multiproc_worker, args=(str(data_dir), wid, q))
        for wid in range(6)
    ]
    for w in workers:
        w.start()
    for w in workers:
        w.join(timeout=45)
        assert w.exitcode == 0, f"Worker process exited abnormally with {w.exitcode}"

    results = [q.get(timeout=5) for _ in workers]
    all_errors = [err for r in results for err in r["errors"]]
    assert all_errors == [], f"Multi-process SQLite WAL errors:\n" + "\n".join(all_errors)

    all_claimed = [n for r in results for n in r["claimed"]]
    # Atomic BEGIN IMMEDIATE guarantee: no two OS processes may ever claim the same ticket!
    assert len(all_claimed) == len(set(all_claimed)), f"Duplicate atomic claim across processes: {all_claimed}"
    assert len(all_claimed) >= 18

    all_created = [n for r in results for n in r["created"]]
    assert len(all_created) == 24
    assert len(set(all_created)) == 24

    # Verify SQLite integrity, foreign keys, FTS5 search, and JSONL ledger sync
    check_store = IssueStore(data_dir)
    try:
        listed = check_store.list_issues(per_page=100)
        assert listed["total"] == 18 + 24
        sync_res = sync_ledger(check_store, actor="verifier")
        assert sync_res["ok"] is True
        srch = execute_unified_search(check_store, "proc-0")
        assert srch["total"] >= 1
    finally:
        check_store.close()

    conn = sqlite3.connect(str(data_dir / "itrack.db"))
    try:
        assert conn.execute("PRAGMA integrity_check;").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check;").fetchall() == []
    finally:
        conn.close()


@pytest.mark.slow
def test_bare_stdlib_compiled_zip_dropin_bootstrap_to_continuation_e2e(tmp_path: Path) -> None:
    """Unpack a freshly built compiled .egg release zip into a new Git repo and run full Bootstrap -> Continuation under python3 -s."""
    dist_dir = tmp_path / "dist"
    zip_path, _egg_rel, version, _digest = build_release_bundle(dist_dir)

    host_repo = tmp_path / "new_host_project"
    host_repo.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=str(host_repo), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=str(host_repo), check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(host_repo), check=True)

    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(host_repo)

    itrack_bin = host_repo / "itrack" / "itrack.py"
    assert itrack_bin.is_file()

    def _run_bare(*args: str) -> subprocess.CompletedProcess[str]:
        # -s isolates user site-packages; -B avoids bytecode files; proves pure stdlib drop-in operation
        return subprocess.run(
            [sys.executable, "-B", "-s", str(itrack_bin), *args],
            cwd=str(host_repo),
            capture_output=True,
            text=True,
            check=False,
        )

    # 1. Self-discovery ladder (0-arg -> --help -> --self-learn --compact)
    p0 = _run_bare()
    assert p0.returncode == 0 and "itrack.py --help" in p0.stdout
    p1 = _run_bare("--help")
    assert p1.returncode == 0 and "--self-learn" in p1.stdout
    p2 = _run_bare("--self-learn", "--compact")
    assert p2.returncode == 0 and "https://github.com/ddastoor/itrack" in p2.stdout

    # 2. Initialize store, onboard all 5 cross-vendor instruction files, singleton repo log & git hooks
    init_p = _run_bare("--init", "--json")
    assert init_p.returncode == 0 and json.loads(init_p.stdout)["initialized"] is True

    onb_p = _run_bare("onboard", "install", "--json")
    assert onb_p.returncode == 0
    assert (host_repo / ".cursor" / "rules" / "itrack.mdc").is_file()
    assert (host_repo / "AGENTS.md").is_file()
    assert (host_repo / "CLAUDE.md").is_file()
    assert (host_repo / ".github" / "copilot-instructions.md").is_file()
    assert (host_repo / "GEMINI.md").is_file()

    repo_p = _run_bare("repo", "--ensure", "--json")
    assert repo_p.returncode == 0 and json.loads(repo_p.stdout)["issue"]["issue_type"] == "repo"

    hook_p = _run_bare("git-hook", "install", "--json")
    assert hook_p.returncode == 0 and json.loads(hook_p.stdout)["pre_commit_installed"] is True

    # 3. Create ticket, commit entire checked-in iTrack setup, test pre-commit & post-commit hooks
    cr_p = _run_bare("create", "--summary", "First host task", "--description", "Bootstrapped cleanly.", "--json")
    assert cr_p.returncode == 0
    num = json.loads(cr_p.stdout)["number"]

    subprocess.run(
        ["git", "add", "itrack/", "itrack-issues/", "AGENTS.md", "CLAUDE.md", ".github/copilot-instructions.md", "GEMINI.md", ".cursor/rules/itrack.mdc"],
        cwd=str(host_repo),
        check=True,
    )
    cm = subprocess.run(
        ["git", "commit", "-m", f"Bootstrap iTrack v{version} (Refs #{num})"],
        cwd=str(host_repo),
        capture_output=True,
        text=True,
        check=False,
    )
    assert cm.returncode == 0, f"git commit failed (pre-commit hook?):\nSTDOUT: {cm.stdout}\nSTDERR: {cm.stderr}"

    # 4. Continuation Mode checks: resume, doctor, mcp --config, tui --snapshot
    res_p = _run_bare("resume", "--json")
    assert res_p.returncode == 0
    res_data = json.loads(res_p.stdout)
    assert res_data["repo_issue"] is not None

    doc_p = _run_bare("doctor", "--json")
    assert doc_p.returncode == 0
    doc_data = json.loads(doc_p.stdout)
    assert doc_data["ok"] is True and doc_data["error_count"] == 0

    # Verify post-commit git hook auto-linked the bootstrap commit (Refs #N)
    cm_list = _run_bare("commit", "list", str(num), "--json")
    assert cm_list.returncode == 0
    assert len(json.loads(cm_list.stdout)["commits"]) >= 1

    mcp_p = _run_bare("mcp", "--config", "--json")
    assert mcp_p.returncode == 0 and json.loads(mcp_p.stdout)["ok"] is True

    tui_p = _run_bare("tui", "--snapshot", "--view", "inbox", "--json")
    assert tui_p.returncode == 0 and "Inbox" in json.loads(tui_p.stdout)["text"]
