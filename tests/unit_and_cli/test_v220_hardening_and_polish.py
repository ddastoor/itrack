"""Comprehensive unit, CLI, REST API, MCP, TUI & self-learn tests for iTrack v2.2.0 (Items 1-8)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient
import pytest

from itrack_core.api import create_app
from itrack_core.backups import create_backup, list_backups, prune_backups, restore_backup
from itrack_core.cli import run_cli as cli_main
from itrack_core.discovery import (
    build_options_payload,
    build_self_learn_payload,
    render_self_learn_prompt,
)
from itrack_core.git_tracker import get_git_hook_status, install_git_hook, remove_git_hook, run_pre_commit_check
from itrack_core.hooks import (
    LOCAL_HOOKS_FILENAME,
    add_local_hook,
    list_local_hooks,
    remove_local_hook,
    test_local_hook as run_local_hook_test,
)
from itrack_core.maintenance import run_workspace_doctor, run_workspace_gc
from itrack_core.mcp_server import _dispatch_tool, get_mcp_tools_manifest
from itrack_core.models import ConflictError, VALID_TUI_VIEWS, ValidationError
from itrack_core.secrets_guard import scan_workspace_for_secrets
from itrack_core.storage import IssueStore, init_workspace
from itrack_core.tui import TuiController, render_tui_snapshot


def _run_cli(data_dir: Path, *argv: str, extra_args: tuple[str, ...] = ()) -> tuple[int, str, str]:
    """Run cli_main in-process capturing stdout/stderr cleanly."""
    import io
    from contextlib import redirect_stderr, redirect_stdout

    out_buf = io.StringIO()
    err_buf = io.StringIO()
    full_argv = ["--data-dir", str(data_dir), *argv, *extra_args]
    with redirect_stdout(out_buf), redirect_stderr(err_buf):
        rc = cli_main(full_argv)
    return rc, out_buf.getvalue(), err_buf.getvalue()


def _init_temp_git_repo(repo_dir: Path) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "iTrack Tester"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "tester@example.com"], cwd=str(repo_dir), check=True, capture_output=True)
    (repo_dir / "README.md").write_text("# Demo\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "Initial commit"], cwd=str(repo_dir), check=True, capture_output=True)


FAKE_AWS_KEY = "AKIA" + "IOSFODNN7EXAMPLE"
FAKE_GH_TOKEN = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
FAKE_DB_URL = "postgres://admin:supersecretpassword99@db.example.internal:5432/prod"


class TestV220Feature1SecretLeakGuard:
    def test_blocks_redacts_allows_and_scans_across_cli_api_mcp_and_doctor(self, tmp_path: Path) -> None:
        data_dir = tmp_path / "itrack-issues"
        init_workspace(data_dir)
        store = IssueStore(data_dir)
        try:
            # 1. Blocked by default on create
            with pytest.raises(ValidationError) as exc_info:
                store.create_issue(
                    summary="Rotate leaked key",
                    description=f"Key was {FAKE_AWS_KEY} in logs",
                    actor="alice",
                )
            assert exc_info.value.code == "secret_detected"

            # 2. Auto-redaction saves cleanly with [REDACTED:...]
            redacted_iss = store.create_issue(
                summary="Sanitized key incident",
                description=f"Found {FAKE_AWS_KEY} and {FAKE_DB_URL}",
                redact_secrets=True,
                actor="alice",
            )
            assert FAKE_AWS_KEY not in redacted_iss["description"]
            assert "[REDACTED:aws_access_key]" in redacted_iss["description"]
            assert "[REDACTED:database_url_password]" in redacted_iss["description"]

            # 3. Comment, verification & UTF-8 text attachment all enforce default block + redact
            with pytest.raises(ValidationError) as c_exc:
                store.add_comment(redacted_iss["number"], f"Token: {FAKE_GH_TOKEN}", author="alice")
            assert c_exc.value.code == "secret_detected"

            cmt = store.add_comment(
                redacted_iss["number"],
                f"Token: {FAKE_GH_TOKEN}",
                redact_secrets=True,
                author="alice",
            )
            assert FAKE_GH_TOKEN not in cmt["body"]
            assert "[REDACTED:github_token]" in cmt["body"]

            with pytest.raises(ValidationError) as v_exc:
                store.record_verification(
                    redacted_iss["number"],
                    command="pytest",
                    exit_code=1,
                    excerpt=f"Auth failed with {FAKE_GH_TOKEN}",
                )
            assert v_exc.value.code == "secret_detected"

            ver = store.record_verification(
                redacted_iss["number"],
                command="pytest",
                exit_code=0,
                excerpt=f"Auth redacted {FAKE_GH_TOKEN}",
                redact_secrets=True,
            )
            assert "[REDACTED:github_token]" in ver["excerpt"]

            with pytest.raises(ValidationError) as a_exc:
                store.add_attachment(
                    redacted_iss["number"],
                    f"AWS_KEY={FAKE_AWS_KEY}\n".encode(),
                    "leak.env",
                )
            assert a_exc.value.code == "secret_detected"

            att = store.add_attachment(
                redacted_iss["number"],
                f"AWS_KEY={FAKE_AWS_KEY}\n".encode(),
                "clean.env",
                redact_secrets=True,
            )
            att_path, _ = store.get_attachment(redacted_iss["number"], att["id"])
            assert "[REDACTED:aws_access_key]" in att_path.read_text(encoding="utf-8")

            # Clean scan right now
            clean_scan = scan_workspace_for_secrets(store)
            assert clean_scan["clean"] is True
            assert clean_scan["findings_count"] == 0

            # 4. Explicit allow_secrets persists, then secrets scan + doctor + REST + MCP detect it
            store.add_comment(
                redacted_iss["number"],
                f"Intentional fixture {FAKE_AWS_KEY}",
                allow_secrets=True,
                author="alice",
            )
            dirty_scan = scan_workspace_for_secrets(store)
            assert dirty_scan["clean"] is False
            assert dirty_scan["findings_count"] >= 1
            assert any(f["kind"] == "aws_access_key" for f in dirty_scan["findings"])

            doc = run_workspace_doctor(store, repo_path=tmp_path)
            sec_chk = next(c for c in doc["checks"] if c["name"] == "secrets_audit")
            assert sec_chk["status"] == "error"

            mcp_scan = _dispatch_tool(store, "itrack_secrets_scan", {})
            assert mcp_scan["clean"] is False
        finally:
            store.close()

        # CLI & REST parity
        rc, out, _ = _run_cli(data_dir, "secrets", "scan", "--json")
        assert rc == 1
        payload = json.loads(out)
        assert payload["clean"] is False

        client = TestClient(create_app(data_dir))
        r = client.get("/api/secrets/scan")
        assert r.status_code == 200
        assert r.json()["clean"] is False
        r_block = client.post(
            "/api/issues",
            json={"summary": "Blocked REST", "description": f"Bad {FAKE_GH_TOKEN}"},
        )
        assert r_block.status_code == 400
        assert r_block.json()["error"] == "secret_detected"


class TestV220Feature2PreCommitHook:
    def test_installs_fenced_post_and_pre_commit_and_runs_pre_commit_check(self, tmp_path: Path) -> None:
        repo = tmp_path / "repo"
        _init_temp_git_repo(repo)
        data_dir = repo / "itrack-issues"
        init_workspace(data_dir)

        # Preserve pre-existing custom pre-commit hook content
        hooks_dir = repo / ".git" / "hooks"
        hooks_dir.mkdir(parents=True, exist_ok=True)
        pre_hook = hooks_dir / "pre-commit"
        pre_hook.write_text("#!/usr/bin/env sh\necho custom-pre-hook\n", encoding="utf-8")

        res = install_git_hook(repo_path=repo, data_dir=data_dir, include_pre_commit=True)
        assert res["installed"] is True
        assert res["pre_commit_installed"] is True
        pre_text = pre_hook.read_text(encoding="utf-8")
        assert "echo custom-pre-hook" in pre_text
        assert "pre-commit-check" in pre_text and "--stage-ledger" in pre_text

        st = get_git_hook_status(repo_path=repo)
        assert st["installed"] is True
        assert st["pre_commit_installed"] is True

        # Stage itrack-issues/ and run pre-commit-check
        store = IssueStore(data_dir)
        try:
            iss = store.create_issue("Track pre-commit", "Ensure WAL + ledger sync cleanly.")
            subprocess.run(["git", "add", "itrack-issues"], cwd=str(repo), check=True, capture_output=True)
            check_ok = run_pre_commit_check(store, repo_path=repo, stage_ledger=True, check_secrets=True)
            assert check_ok["ok"] is True
            assert check_ok["integrity_ok"] is True
            assert check_ok["ledger_synced"] is True
            assert (data_dir / "ledger.jsonl").is_file()

            # Inject secret via allow_secrets and confirm pre-commit-check aborts with ok=False / CLI exit 1
            store.add_comment(iss["number"], f"Leaked {FAKE_AWS_KEY}", allow_secrets=True)
            check_fail = run_pre_commit_check(store, repo_path=repo, stage_ledger=False, check_secrets=True)
            assert check_fail["ok"] is False
            assert check_fail["secrets"]["findings_count"] >= 1
        finally:
            store.close()

        rc_fail, out_fail, _ = _run_cli(data_dir, "pre-commit-check", "--repo", str(repo), "--json")
        assert rc_fail == 1
        assert json.loads(out_fail)["ok"] is False

        # Removing git hooks strips both fenced blocks while keeping custom hook lines
        rem = remove_git_hook(repo_path=repo)
        assert rem["removed"] is True
        assert rem["pre_commit_removed"] is True
        assert "echo custom-pre-hook" in pre_hook.read_text(encoding="utf-8")
        assert "pre-commit-check" not in pre_hook.read_text(encoding="utf-8")

        # Opt-out --no-pre-commit installs post-commit only
        res_post_only = install_git_hook(repo_path=repo, data_dir=data_dir, include_pre_commit=False)
        assert res_post_only["installed"] is True
        assert res_post_only["pre_commit_installed"] is False


class TestV220Feature3RollingBackupsAndRestore:
    def test_auto_backups_gitignore_and_restore_recover_deleted_issue(self, tmp_path: Path) -> None:
        data_dir = tmp_path / "itrack-issues"
        init_workspace(data_dir)
        gitignore_text = (data_dir / ".gitignore").read_text(encoding="utf-8")
        assert ".backups/" in gitignore_text
        assert LOCAL_HOOKS_FILENAME in gitignore_text

        store = IssueStore(data_dir)
        try:
            i1 = store.create_issue("Critical data", "Must survive accidental bulk delete.")
            i2 = store.create_issue("Scratch ticket", "Disposable.")

            # Manual backup + retention check
            b1 = create_backup(store, reason="manual-1", keep=15)
            assert Path(b1["path"]).is_file()

            # Destructive bulk_delete automatically creates pre-bulk-delete backup
            store.bulk_delete([i1["number"], i2["number"]], actor="alice")
            assert store.list_issues()["total"] == 0

            listed = list_backups(store)
            assert any(b["reason"] == "pre-bulk-delete" for b in listed["backups"])

            # Restore latest (which is pre-bulk-delete) -> recovers both issues + creates pre-restore safety snapshot
            restored = restore_backup(store, "latest", actor="alice")
            assert restored["ok"] is True
            assert restored["safety_backup"]["reason"] == "pre-restore"
            assert store.list_issues()["total"] == 2
            assert store.get_issue(i1["number"])["summary"] == "Critical data"

            # GC also creates pre-gc backup
            run_workspace_gc(store, dry_run=False)
            listed2 = list_backups(store)
            assert any(b["reason"] == "pre-gc" for b in listed2["backups"])

            # Prune down to 2
            pruned = prune_backups(store, keep=2)
            assert pruned["remaining_count"] == 2

            # MCP parity
            mcp_b = _dispatch_tool(store, "itrack_backups", {"action": "create", "reason": "mcp-test"})
            assert mcp_b["ok"] is True
        finally:
            store.close()

        # CLI & REST parity
        rc_ls, out_ls, _ = _run_cli(data_dir, "backup", "list", "--json")
        assert rc_ls == 0
        assert json.loads(out_ls)["count"] >= 2

        client = TestClient(create_app(data_dir))
        r_cr = client.post("/api/backups", json={"reason": "rest-test"})
        assert r_cr.status_code == 201
        assert client.get("/api/backups").json()["count"] >= 3


class TestV220Feature4OptimisticConcurrency:
    def test_expected_updated_at_and_if_match_enforce_409_stale_version(self, tmp_path: Path) -> None:
        data_dir = tmp_path / "itrack-issues"
        init_workspace(data_dir)
        store = IssueStore(data_dir)
        try:
            iss = store.create_issue("Concurrent ticket", "Initial body.", actor="alice")
            orig_ts = iss["updated_at"]

            # Stateless edit without expected_updated_at still works (100% backward compatible)
            updated1 = store.update_issue(iss["number"], summary="Updated by agent-1", actor="agent-1")
            new_ts = updated1["updated_at"]
            assert new_ts >= orig_ts

            # Force distinct stale timestamp
            stale_ts = "2020-01-01T00:00:00.000000Z"
            with pytest.raises(ConflictError) as exc_info:
                store.update_issue(
                    iss["number"],
                    summary="Stale overwrite",
                    expected_updated_at=stale_ts,
                    actor="agent-2",
                )
            assert exc_info.value.code == "stale_version"

            # Fresh expected_updated_at succeeds
            updated2 = store.update_issue(
                iss["number"],
                summary="Fresh guarded edit",
                expected_updated_at=new_ts,
                actor="agent-2",
            )
            assert updated2["summary"] == "Fresh guarded edit"

            # MCP parity
            with pytest.raises(ConflictError) as mcp_exc:
                _dispatch_tool(
                    store,
                    "itrack_update_issue",
                    {"issue_number": iss["number"], "summary": "Stale MCP", "expected_updated_at": stale_ts},
                )
            assert mcp_exc.value.code == "stale_version"
        finally:
            store.close()

        # CLI --expected-updated-at parity
        rc_stale, out_stale, _ = _run_cli(
            data_dir, "edit", "1", "--summary", "Stale CLI", "--expected-updated-at", "2020-01-01T00:00:00Z", "--json"
        )
        assert rc_stale == 1
        assert json.loads(out_stale)["error"] == "stale_version"

        # REST ETag + If-Match parity
        client = TestClient(create_app(data_dir))
        r_get = client.get("/api/issues/1")
        assert r_get.status_code == 200
        etag = r_get.headers.get("etag")
        assert etag

        r_409 = client.patch(
            "/api/issues/1",
            headers={"If-Match": '"2020-01-01T00:00:00Z"'},
            json={"priority": "critical"},
        )
        assert r_409.status_code == 409
        assert r_409.json()["error"] == "stale_version"

        r_ok = client.patch(
            "/api/issues/1",
            headers={"If-Match": etag},
            json={"priority": "high"},
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["priority"] == "high"


class TestV220Feature5And6InboxCriticalPathAndTimeInStatus:
    def test_inbox_all_5_categories_critical_path_and_time_in_status(self, tmp_path: Path) -> None:
        data_dir = tmp_path / "itrack-issues"
        init_workspace(data_dir)
        store = IssueStore(data_dir)
        try:
            # 3-issue blocking chain in milestone v2.2: A blocks B blocks C
            a = store.create_issue("Head blocker A", "Root blocker", milestone="v2.2", priority="high", actor="alice")
            b = store.create_issue("Middle B", "Depends on A", milestone="v2.2", priority="high", actor="alice")
            c = store.create_issue("Leaf C", "Depends on B", milestone="v2.2", priority="medium", actor="alice")
            store.add_relationship(a["number"], "blocks", b["number"], actor="alice")
            store.add_relationship(b["number"], "blocks", c["number"], actor="alice")

            # Pending review on A
            store.request_review(a["number"], note="Ready for signoff", actor="agent-1")
            # Failed verification on B
            store.record_verification(b["number"], command="pytest -q", exit_code=1, failed_count=2, excerpt="2 failed")
            # Mention @alice on C + mark C blocked
            store.update_issue(c["number"], status="blocked", actor="agent-1")
            store.add_comment(c["number"], "Hey @alice please review the schema tradeoff.", author="agent-1")
            # Stale claim on D
            d = store.create_issue("Expired lease D", "Agent crashed", actor="alice")
            store.claim_issue(d["number"], actor="crashed-bot", ttl="1m")
            with store._lock:
                store._conn.execute(
                    "UPDATE issues SET claim_expires_at = '2020-01-01T00:00:00.000000Z' WHERE number = ?",
                    (d["number"],),
                )
                store._conn.commit()

            # Inbox feed contains all 5 categories
            feed = store.get_inbox_feed(actor="alice")
            assert feed["counts"]["pending_reviews"] == 1
            assert feed["counts"]["failed_verifications"] == 1
            assert feed["counts"]["stale_claims"] == 1
            assert feed["counts"]["mentions"] == 1
            assert feed["counts"]["blocked_issues"] >= 1
            assert feed["total_attention"] >= 5

            # Critical Path on milestone v2.2 and workspace
            stats = _dispatch_tool(store, "itrack_stats", {})
            wcp = stats["workspace_critical_path"]
            assert wcp["length"] == 3
            assert wcp["head_blocker"]["number"] == a["number"]
            assert [n["number"] for n in wcp["nodes"]] == [a["number"], b["number"], c["number"]]

            ms = store.list_milestones()
            ms_v22 = next(m for m in ms if m["milestone"] == "v2.2")
            assert ms_v22["critical_path"]["length"] == 3
            assert ms_v22["critical_path"]["head_blocker"]["number"] == a["number"]

            # Time-in-status reconstructed from activity_log
            tis = stats["time_in_status"]
            assert isinstance(tis["by_status"], dict)
            assert "open" in tis["by_status"]
            assert tis["bottleneck_status"] is not None

            # TUI 8:Inbox snapshot & interactive keys (Approve Review + Reap Stale)
            assert "inbox" in VALID_TUI_VIEWS
            snap = render_tui_snapshot(store, view="inbox", width=120, height=30, actor="alice")
            assert snap["view"] == "inbox"
            assert snap["counts"]["inbox_total"] >= 5
            assert "Needs My Attention Inbox" in snap["text"]

            ctrl = TuiController(store, initial_view="inbox", actor="alice")
            # First prioritized item is pending_review -> press 'A' to approve!
            assert ctrl.handle_key("A") is True
            assert store.get_issue(a["number"])["review_state"] == "approved"
            # Press 'Z' to reap stale claims!
            assert ctrl.handle_key("Z") is True
            assert store.get_issue(d["number"])["status"] == "open"

            # TUI 'Q' quick-edit on Issues view
            ctrl.switch_view("issues")
            assert ctrl.handle_key("Q") is True
            assert ctrl.prompt is not None and ctrl.prompt.kind == "quick_edit_issue"

            # MCP inbox tool parity
            mcp_in = _dispatch_tool(store, "itrack_inbox", {"actor": "alice"})
            assert mcp_in["ok"] is True
        finally:
            store.close()

        # CLI & REST parity
        rc_in, out_in, _ = _run_cli(data_dir, "inbox", "--for", "alice", "--json")
        assert rc_in == 0
        assert json.loads(out_in)["ok"] is True

        client = TestClient(create_app(data_dir))
        assert client.get("/api/inbox?actor=alice").status_code == 200
        assert client.get("/api/stats").json()["workspace_critical_path"]["length"] == 3


class TestV220Feature8LocalHooksAndSelfLearnParity:
    def test_gitignored_local_hooks_dispatch_log_and_command_and_self_learn_coverage(self, tmp_path: Path) -> None:
        data_dir = tmp_path / "itrack-issues"
        init_workspace(data_dir)
        log_file = tmp_path / "events.jsonl"
        cmd_out = tmp_path / "cmd-hook.txt"

        # Add log_file hook and shell=False command hook
        h1 = add_local_hook(
            data_dir,
            name="audit-log",
            events=["issue_created", "verification_failed", "review_requested"],
            action="log_file",
            target=str(log_file),
        )
        assert h1["ok"] is True

        # Command hook writes ITRACK_EVENT_TYPE and ITRACK_EVENT_ISSUE_NUMBER via python -c (shell=False)
        py_cmd = (
            f'"{sys.executable}" -c "import os; open(r\'{cmd_out}\', \'a\').write('
            f"os.environ.get('ITRACK_EVENT_TYPE','') + ':' + os.environ.get('ITRACK_EVENT_ISSUE_NUMBER','') + '\\n')\""
        )
        h2 = add_local_hook(
            data_dir,
            name="cmd-recorder",
            events=["issue_created", "verification_failed"],
            action="command",
            target=py_cmd,
        )
        assert h2["ok"] is True

        # Test synthetic dry-run & real dispatch
        t_res = run_local_hook_test(data_dir, h1["hook"]["id"], dry_run=True)
        assert t_res["ok"] is True

        store = IssueStore(data_dir)
        try:
            iss = store.create_issue("Hook trigger ticket", "Verify post-commit local hooks fire safely.", actor="alice")
            store.request_review(iss["number"], note="Please check", actor="alice")
            store.record_verification(iss["number"], command="pytest", exit_code=1, excerpt="boom", actor="alice")

            # Verify log_file received all 3 events
            lines = [json.loads(ln) for ln in log_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
            ev_types = [ln["event_type"] for ln in lines]
            assert "issue_created" in ev_types
            assert "review_requested" in ev_types
            assert "verification_failed" in ev_types

            # Verify command hook ran with ITRACK_EVENT_* env vars (shell=False)
            cmd_lines = cmd_out.read_text(encoding="utf-8").splitlines()
            assert f"issue_created:{iss['number']}" in cmd_lines
            assert f"verification_failed:{iss['number']}" in cmd_lines

            # MCP parity
            mcp_hks = _dispatch_tool(store, "itrack_hooks", {"action": "list"})
            assert mcp_hks["count"] == 2
        finally:
            store.close()

        # CLI & REST parity
        rc_hl, out_hl, _ = _run_cli(data_dir, "hook", "list", "--json")
        assert rc_hl == 0
        assert json.loads(out_hl)["count"] == 2

        client = TestClient(create_app(data_dir))
        assert client.get("/api/hooks").json()["count"] == 2
        r_del = client.delete(f"/api/hooks/{h2['hook']['id']}")
        assert r_del.status_code == 200
        assert list_local_hooks(data_dir)["count"] == 1
        remove_local_hook(data_dir, h1["hook"]["id"])
        assert list_local_hooks(data_dir)["count"] == 0

        # Verify --self-learn, --options & MCP manifest document all 8 v2.2.0 features
        sl_payload = build_self_learn_payload()
        for rule_key in (
            "secret_leak_guard",
            "pre_commit_wal_ledger_hook",
            "rolling_auto_backups",
            "optimistic_concurrency_guard",
            "needs_my_attention_inbox",
            "critical_path_and_time_in_status",
            "inline_quick_edit_and_board_polish",
            "local_event_hooks_security",
        ):
            assert rule_key in sl_payload["rules"], f"Missing self-learn rule: {rule_key}"

        prompt = render_self_learn_prompt()
        for snippet in ("pre-commit-check", "secrets scan", "backup restore", "local-hooks.json", "itrack.py inbox", "--expected-updated-at"):
            assert snippet in prompt

        # Top-of-prompt immutability banner appears BEFORE Section 1 and explicitly forbids patching even on bugs
        banner_idx = prompt.index("CRITICAL — DO NOT MODIFY iTrack SOURCE CODE AT ALL (USE ONLY)")
        sec1_idx = prompt.index("## 1. Mission")
        assert banner_idx < sec1_idx
        assert "even if you encounter a bug" in prompt.lower()
        assert "even if you encounter a bug" in sl_payload["rules"]["never_modify_itrack_source"].lower()
        from itrack_core.onboarding import render_continuation_instructions

        cont = render_continuation_instructions()
        assert "even if you encounter a bug" in cont.lower()

        # User-supplied prompt attachment traceability guidance (#36)
        assert "preserve_user_prompt_attachments" in sl_payload["rules"]
        assert "100%" in sl_payload["rules"]["preserve_user_prompt_attachments"]
        assert "Preserve User-Supplied Prompt Attachments" in prompt
        assert "user-supplied prompt attachments" in prompt.lower()
        assert "preserve user prompt attachments" in cont.lower()

        opts = build_options_payload()
        assert "inbox" in opts["enums"]["tui_views"]
        assert "desktop_notify" in opts["enums"]["hook_actions"]

        mcp_names = {t["name"] for t in get_mcp_tools_manifest()["tools"]}
        assert {"itrack_inbox", "itrack_secrets_scan", "itrack_backups", "itrack_hooks"}.issubset(mcp_names)


class TestCrossVendorAgentErgonomicsV230:
    """v2.3.0 (#38): Truncation-proof --self-learn (--compact/--full), Cursor .mdc onboarding & mcp --config."""

    def test_self_learn_sizes_modes_validation_and_no_subcommand_flag_collision(
        self, cli_runner: CLIRunner, store: IssueStore
    ) -> None:
        default_prompt = render_self_learn_prompt()
        compact_prompt = render_self_learn_prompt(compact=True)
        full_prompt = render_self_learn_prompt(full=True)

        # Truncation-safe budgets for cross-vendor agent shells (Claude Code, Codex, Copilot, Cursor, Gemini)
        assert len(default_prompt) < 25_000, f"Default --self-learn too large ({len(default_prompt)} chars)"
        assert len(compact_prompt) < 7_000, f"Compact --self-learn too large ({len(compact_prompt)} chars)"
        assert len(full_prompt) > len(default_prompt) + 20_000

        # Compact retains critical top banner & core workflow rules
        assert "CRITICAL — DO NOT MODIFY iTrack SOURCE CODE AT ALL" in compact_prompt
        assert "TRIAGE FIRST & WAIT FOR USER GO-AHEAD" in compact_prompt
        assert "Preserve User-Supplied Prompt Attachments" in compact_prompt

        # CLI --self-learn --compact / --full (text + JSON)
        rc_c = cli_runner.run("--self-learn", "--compact")
        assert rc_c.returncode == 0
        assert rc_c.stdout == compact_prompt

        rc_cj = cli_runner.run("--self-learn", "--compact", "--json")
        assert rc_cj.returncode == 0
        cj = rc_cj.json()
        assert cj["mode"] == "compact"
        assert cj["prompt"] == compact_prompt

        rc_fj = cli_runner.run("--self-learn", "--full", "--json")
        assert rc_fj.returncode == 0
        fj = rc_fj.json()
        assert fj["mode"] == "full"
        assert fj["prompt"] == full_prompt

        # Invalid combinations exit 1 cleanly
        assert cli_runner.run("--compact", "--json").returncode == 1
        assert cli_runner.run("--full", "--json").returncode == 1
        assert cli_runner.run("--self-learn", "--compact", "--full", "--json").returncode == 1

        # Subcommands with their own --compact flag must NOT collide with top-level --compact
        created = store.create_issue("Compact collision check", "Verify context and search compact work", actor="tester")
        ctx_res = cli_runner.run("context", str(created["number"]), "--compact", "--json")
        assert ctx_res.returncode == 0
        assert ctx_res.json()["compact"] is True

        srch_res = cli_runner.run("search", "collision", "--compact", "--json")
        assert srch_res.returncode == 0
        assert "compact_text" in srch_res.json()

    def test_mcp_config_cli_and_rest_api(self, cli_runner: CLIRunner, api_client: TestClient) -> None:
        # CLI human + JSON
        human = cli_runner.run("mcp", "--config")
        assert human.returncode == 0
        assert ".mcp.json" in human.stdout
        assert ".vscode/mcp.json" in human.stdout
        assert "claude mcp add itrack" in human.stdout
        assert "codex mcp add itrack" in human.stdout

        js = cli_runner.run("mcp", "--config", "--script-path", "tools/itrack/itrack.py", "--json")
        assert js.returncode == 0
        data = js.json()
        assert data["ok"] is True
        assert data["script_path"] == "tools/itrack/itrack.py"
        assert data["mcp_json"]["mcpServers"]["itrack"]["args"] == ["tools/itrack/itrack.py", "mcp"]
        assert data["vscode_mcp_json"]["servers"]["itrack"]["type"] == "stdio"
        assert "tools/itrack/itrack.py" in data["claude_cli_command"]
        assert "tools/itrack/itrack.py" in data["codex_cli_command"]

        # Cannot combine --manifest and --config
        bad = cli_runner.run("mcp", "--manifest", "--config", "--json")
        assert bad.returncode == 1

        # REST GET /api/mcp/config
        resp = api_client.get("/api/mcp/config?script_path=custom/itrack.py")
        assert resp.status_code == 200
        body = resp.json()
        assert body["ok"] is True
        assert body["mcp_json"]["mcpServers"]["itrack"]["args"] == ["custom/itrack.py", "mcp"]

    def test_cursor_mdc_default_onboarding_frontmatter(self, tmp_path: Path) -> None:
        from itrack_core.onboarding import install_repo_onboarding, remove_repo_onboarding

        repo = tmp_path / "cursor_host"
        repo.mkdir()
        res = install_repo_onboarding(repo_path=repo, data_dir=repo / "itrack-issues")
        assert res["installed"] is True
        mdc = repo / ".cursor" / "rules" / "itrack.mdc"
        assert mdc.is_file()
        txt = mdc.read_text(encoding="utf-8")
        assert txt.startswith("---\n")
        assert "alwaysApply: true" in txt
        assert "--self-learn --compact" in txt

        # Removing onboarding keeps the Cursor YAML frontmatter clean
        rem = remove_repo_onboarding(repo_path=repo, data_dir=repo / "itrack-issues")
        assert rem["installed"] is False
        after = mdc.read_text(encoding="utf-8")
        assert "alwaysApply: true" in after
        assert "BEGIN ITRACK CONTINUATION INSTRUCTIONS" not in after

    def test_upstream_pr_guidance_ubiquitous_fungible_mandate_and_readme_no_clone_v231(self) -> None:
        from itrack_core.onboarding import render_continuation_instructions

        sl_payload = build_self_learn_payload()
        default_prompt = render_self_learn_prompt()
        compact_prompt = render_self_learn_prompt(compact=True)
        cont = render_continuation_instructions()

        # 1. Upstream repository origin & PR contribution path with English rationale
        assert "upstream_repo_and_pr_contributions" in sl_payload["rules"]
        assert "https://github.com/ddastoor/itrack" in sl_payload["rules"]["upstream_repo_and_pr_contributions"]
        assert "pull request" in sl_payload["rules"]["upstream_repo_and_pr_contributions"].lower()
        assert "rationale" in sl_payload["rules"]["upstream_repo_and_pr_contributions"].lower()
        for text in (default_prompt, compact_prompt, cont):
            assert "https://github.com/ddastoor/itrack" in text
            assert "pull request" in text.lower()
            assert "rationale" in text.lower()

        # 2. Ubiquitous, fungible, universal zero-sidecar-file handoff mandate
        assert "ubiquitous_fungible_universal_handoff" in sl_payload["rules"]
        uf_rule = sl_payload["rules"]["ubiquitous_fungible_universal_handoff"].lower()
        for kw in ("ubiquitous", "fungible", "universal", "handoff.md", "potentials.md", "syncpoint.md", "todo.md", "crash"):
            assert kw in uf_rule, f"Missing '{kw}' in ubiquitous_fungible_universal_handoff rule"
        for text in (default_prompt, compact_prompt, cont):
            low = text.lower()
            for kw in ("ubiquitous", "fungible", "universal", "handoff.md", "potentials.md", "syncpoint.md", "todo.md", "crash"):
                assert kw in low, f"Missing '{kw}' in prompt/onboarding text"

        # 3. README.md & INSTALLATION-INSTRUCTIONS.md prevent git clone and provide curl fallback
        repo_root = Path(__file__).resolve().parents[2]
        for doc_name in ("README.md", "INSTALLATION-INSTRUCTIONS.md"):
            doc_txt = (repo_root / doc_name).read_text(encoding="utf-8")
            assert "do not `git clone ddastoor/itrack`" in doc_txt.lower()
            assert "api.github.com/repos/ddastoor/itrack/releases/latest" in doc_txt
