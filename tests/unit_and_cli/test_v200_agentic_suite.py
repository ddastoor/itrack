"""Comprehensive v2.0.0 test suite covering all 16 Agentic Superpowers + #27 Bootstrap Migration + #28 Singleton 'repo' Log
across Storage, CLI (--json & human), REST API, MCP, TUI, and --self-learn / --options completeness.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
import subprocess
import sys
import zipfile
from typing import Any

from fastapi.testclient import TestClient
import pytest

from itrack_core.changelog import generate_changelog
from itrack_core.context_packer import pack_compact_issue_context
from itrack_core.discovery import build_options_payload, build_self_learn_payload, render_self_learn_prompt
from itrack_core.ledger import (
    get_ledger_status,
    get_merge_driver_status,
    install_merge_driver,
    rebuild_from_ledger,
    remove_merge_driver,
    run_three_way_merge,
    sync_ledger,
)
from itrack_core.maintenance import inspect_gc_report, run_workspace_doctor, run_workspace_gc
from itrack_core.mcp_server import _handle_jsonrpc_request, get_mcp_tools_manifest
from itrack_core.models import ConflictError, ValidationError, detect_before_after_pairs
from itrack_core.onboarding import render_continuation_instructions
from itrack_core.remote_sync import pull_remote_issues, push_remote_issue
from itrack_core.storage import IssueStore
from itrack_core.tui import TuiController, render_tui_snapshot
from itrack_core.upgrader import apply_upgrade, check_for_upgrade, sha256_file
from tests.unit_and_cli.conftest import CLIRunner

_TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _prompt_seq(ctrl: TuiController, *values: str) -> None:
    for val in values:
        for ch in val:
            ctrl.handle_key(ch)
        ctrl.handle_key("ENTER")


def _init_git_repo(repo_dir: Path) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "iTrack Tester"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "tester@example.com"], cwd=str(repo_dir), check=True, capture_output=True)
    (repo_dir / "README.md").write_text("# Test Repo\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "Initial commit"], cwd=str(repo_dir), check=True, capture_output=True)


class TestSingletonRepoCaptainLog:
    """Feature #28: Ever-open singleton 'repo' issue across Storage, CLI, REST, MCP, and TUI."""

    def test_singleton_repo_lifecycle_and_guardrails(
        self, cli_runner: CLIRunner, api_client: TestClient, data_dir: Path
    ) -> None:
        # Initially absent
        r0 = cli_runner.run_json("repo")
        assert r0["exists"] is False
        assert r0["issue"] is None

        # Ensure creates idempotently
        r1 = cli_runner.run_json("repo", "--ensure", "--actor", "captain")
        assert r1["exists"] is True and r1["created"] is True
        repo_num = r1["issue"]["number"]
        assert r1["issue"]["issue_type"] == "repo"
        assert r1["issue"]["status"] == "open"

        r2 = cli_runner.run_json("repo", "--ensure")
        assert r2["created"] is False and r2["issue"]["number"] == repo_num

        # Duplicate 'repo' creation rejected
        dup = cli_runner.run("create", "--type", "repo", "--summary", "Second repo log", "--description", "Nope", "--json")
        assert dup.returncode == 1
        assert dup.json()["error"] == "duplicate_repo_issue"

        # Protected against close, cancel, resolve, archive, delete, bulk update/delete
        for bad_cmd in (
            ("close", str(repo_num), "--json"),
            ("status", str(repo_num), "closed", "--json"),
            ("status", str(repo_num), "canceled", "--json"),
            ("status", str(repo_num), "resolved", "--json"),
            ("archive", str(repo_num), "--json"),
            ("delete", str(repo_num), "--yes", "--json"),
            ("bulk", "update", str(repo_num), "--priority", "high", "--json"),
            ("bulk", "delete", str(repo_num), "--yes", "--json"),
        ):
            res = cli_runner.run(*bad_cmd)
            assert res.returncode == 1, f"Expected protection failure for {bad_cmd}"

        # Allowed: in_progress transition + posting release comments
        upd = cli_runner.run_json("status", str(repo_num), "in_progress")
        assert upd["status"] == "in_progress"
        cmt = cli_runner.run_json(
            "comment", "add", str(repo_num),
            "--body", "Shipped v2.0.0!",
            "--tag", "release",
            "--release-tag", "v2.0.0",
            "--release-status", "released",
        )
        assert "release" in cmt["tags"]

        # Excluded from ready queue, board, and stats total_issues; pinned in resume
        nxt = cli_runner.run_json("next")
        assert all(it["number"] != repo_num for it in nxt["items"])
        brd = cli_runner.run_json("board")
        assert brd["total"] == 0
        st = cli_runner.run_json("stats")
        assert st["total_issues"] == 0 and st["repo_issue_number"] == repo_num
        res_b = cli_runner.run_json("resume")
        assert res_b["repo_issue"]["number"] == repo_num

        # REST API & MCP parity
        assert api_client.get("/api/repo").json()["issue"]["number"] == repo_num
        assert api_client.post("/api/repo/ensure", json={}).json()["created"] is False

        store = IssueStore(data_dir)
        try:
            mcp_resp = _handle_jsonrpc_request(
                store,
                {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "itrack_repo_issue", "arguments": {"ensure": True}}},
            )
            assert mcp_resp is not None
            payload = json.loads(mcp_resp["result"]["content"][0]["text"])
            assert payload["issue"]["number"] == repo_num

            # TUI R opens pinned repo log cleanly
            ctrl = TuiController(store, initial_view="resume", actor="tui-user")
            assert "[REPO LOG]" in "\n".join(ctrl.render_lines(120, 36))
            ctrl.handle_key("R")
            assert ctrl.view == "detail" and ctrl.selected_issue_number == repo_num
        finally:
            store.close()


class TestJsonlLedgerMergeDriverGCAndDoctor:
    """Features #1, #2, #13: JSONL Ledger, 3-Way Git Merge Driver, Asset Dedup GC, and Health Doctor."""

    def test_ledger_sync_rebuild_and_three_way_merge(self, tmp_path: Path, cli_runner: CLIRunner, data_dir: Path) -> None:
        cli_runner.run_json("create", "--summary", "Base issue", "--description", "Base body")
        synced = cli_runner.run_json("ledger", "sync")
        assert synced["ok"] is True and synced["records"] >= 1
        st = cli_runner.run_json("ledger", "status")
        assert st["exists"] is True and st["in_sync"] is True

        # Rebuild from ledger.jsonl cleanly
        rebuilt = cli_runner.run_json("ledger", "rebuild")
        assert rebuilt["ok"] is True and rebuilt["rebuilt_counts"]["issues"] == 1

        # 3-way merge of colliding new issue #2 created independently on two branches (both JSONL and SQLite!)
        base_dir = tmp_path / "m_base"
        ours_dir = tmp_path / "m_ours"
        theirs_dir = tmp_path / "m_theirs"
        for d in (base_dir, ours_dir, theirs_dir):
            s = IssueStore(d)
            s.create_issue("Shared #1", "Shared desc")
            sync_ledger(s)
            s.close()

        s_ours = IssueStore(ours_dir)
        s_ours.create_issue("Ours branch #2", "Ours body")
        sync_ledger(s_ours)
        s_ours.close()

        s_theirs = IssueStore(theirs_dir)
        s_theirs.create_issue("Theirs branch #2", "Theirs body")
        sync_ledger(s_theirs)
        s_theirs.close()

        # JSONL merge
        m_jsonl = run_three_way_merge(
            base_dir / "ledger.jsonl",
            ours_dir / "ledger.jsonl",
            theirs_dir / "ledger.jsonl",
        )
        assert m_jsonl["ok"] is True and m_jsonl["renumbered_conflicts"] == 1
        assert m_jsonl["merged_issues"] == 3

        # SQLite merge
        m_db = run_three_way_merge(
            base_dir / "itrack.db",
            ours_dir / "itrack.db",
            theirs_dir / "itrack.db",
        )
        assert m_db["ok"] is True and m_db["mode"] == "sqlite" and m_db["renumbered_conflicts"] == 1
        s_check = IssueStore(ours_dir)
        try:
            all_iss = s_check.list_issues(per_page=20)["items"]
            assert len(all_iss) == 3
            summaries = {i["summary"] for i in all_iss}
            assert summaries == {"Shared #1", "Ours branch #2", "Theirs branch #2"}
        finally:
            s_check.close()

        # Git merge driver install/status/remove
        repo_dir = tmp_path / "git_md_repo"
        repo_dir.mkdir()
        _init_git_repo(repo_dir)
        inst = install_merge_driver(repo_path=repo_dir)
        assert inst["installed"] is True
        assert get_merge_driver_status(repo_path=repo_dir)["installed"] is True
        rem = remove_merge_driver(repo_path=repo_dir)
        assert rem["installed"] is False

    def test_asset_dedup_gc_and_doctor_autofix(
        self, tmp_path: Path, cli_runner: CLIRunner, api_client: TestClient, data_dir: Path
    ) -> None:
        img_a = tmp_path / "shot_a.png"
        img_b = tmp_path / "shot_b.png"
        img_a.write_bytes(_TINY_PNG)
        img_b.write_bytes(_TINY_PNG)

        cli_runner.run_json("create", "--summary", "Visual A", "--description", "Shot A", "--image", str(img_a))
        cli_runner.run_json("create", "--summary", "Visual B", "--description", "Shot B", "--image", str(img_b))
        # Drop an unreferenced orphan file into assets/
        (data_dir / "assets" / "orphan_junk.bin").write_bytes(b"0123456789" * 50)

        dry = cli_runner.run_json("gc", "--dry-run", "--budget-mb", "0.0001")
        assert dry["dry_run"] is True
        assert dry["deduped_count"] >= 1
        assert dry["pruned_orphan_count"] >= 1
        assert dry["before"]["budget"]["within_budget"] is False

        ran = cli_runner.run_json("gc")
        assert ran["dry_run"] is False
        assert ran["deduped_count"] >= 1
        assert ran["pruned_orphan_count"] >= 1
        assert ran["vacuumed"] is True
        assert not (data_dir / "assets" / "orphan_junk.bin").exists()

        # Verify both issues still reference the surviving canonical asset cleanly
        i1 = cli_runner.run_json("show", "1")
        i2 = cli_runner.run_json("show", "2")
        assert i1["description_images"][0]["asset_id"] == i2["description_images"][0]["asset_id"]

        # Remove .gitignore and test doctor + doctor --fix
        gi = data_dir / ".gitignore"
        if gi.exists():
            gi.unlink()
        doc1 = cli_runner.run("doctor", "--repo", str(tmp_path), "--json").json()
        assert any(c["name"] == "data_dir_gitignore" and c["status"] != "ok" for c in doc1["checks"])

        doc2 = cli_runner.run_json("doctor", "--repo", str(tmp_path), "--fix")
        assert gi.is_file()
        assert (data_dir / "ledger.jsonl").is_file()
        assert len(doc2["fixes_applied"]) >= 1

        # REST API parity
        assert api_client.get("/api/gc/report").status_code == 200
        assert api_client.get("/api/doctor").status_code == 200


class TestDropInSelfUpgrader:
    """Feature #3: SHA-256 verified drop-in self-upgrader."""

    def test_check_and_apply_upgrade_preserves_issue_data(self, tmp_path: Path) -> None:
        # Mock release check payload
        chk = check_for_upgrade(
            repo="ddastoor/itrack",
            current_version="1.8.0",
            release_payload={
                "tag_name": "v2.0.0",
                "html_url": "https://github.com/ddastoor/itrack/releases/tag/v2.0.0",
                "body": "SHA-256: " + ("a" * 64),
                "assets": [{"name": "itrack-v2.0.0.zip", "browser_download_url": "https://example.com/itrack-v2.0.0.zip"}],
            },
        )
        assert chk["update_available"] is True
        assert chk["latest_version"] == "2.0.0"
        assert chk["expected_sha256"] == "a" * 64

        # Create a mock host project with existing data + valid mock release zip
        host_repo = tmp_path / "host_proj"
        host_repo.mkdir()
        old_itrack = host_repo / "itrack"
        old_itrack.mkdir()
        (old_itrack / "itrack.py").write_text("# old v1.8.0\n", encoding="utf-8")
        store = IssueStore(host_repo / "itrack-issues")
        store.create_issue("Keep my issue safe", "Must survive upgrade untouched")
        store.close()

        bundle_zip = tmp_path / "itrack-v2.0.0.zip"
        with zipfile.ZipFile(bundle_zip, "w") as zf:
            zf.writestr("itrack/itrack.py", "# new v2.0.0\n")
            zf.writestr("itrack/itrack-server.py", "# server\n")
            zf.writestr("itrack/itrack_core-2.0.0-py3.12.egg", b"egg-bytes")
            zf.writestr("itrack/INSTALLATION-INSTRUCTIONS.md", "# v2.0.0\n")

        good_sha = sha256_file(bundle_zip)

        # Bad SHA rejected cleanly
        with pytest.raises(ValidationError) as exc_info:
            apply_upgrade(
                target_dir=old_itrack,
                data_dir=host_repo / "itrack-issues",
                zip_path=bundle_zip,
                expected_sha256="0" * 64,
                repo_path=host_repo,
                refresh_onboard=False,
            )
        assert exc_info.value.code == "sha256_mismatch"

        # Good SHA upgrades cleanly without touching itrack-issues/
        res = apply_upgrade(
            target_dir=old_itrack,
            data_dir=host_repo / "itrack-issues",
            zip_path=bundle_zip,
            expected_sha256=good_sha,
            repo_path=host_repo,
            refresh_onboard=False,
        )
        assert res["upgraded"] is True and res["sha256_verified"] is True and res["sqlite_migrated"] is True
        assert "# new v2.0.0" in (old_itrack / "itrack.py").read_text(encoding="utf-8")

        store2 = IssueStore(host_repo / "itrack-issues")
        try:
            assert store2.get_issue(1)["summary"] == "Keep my issue safe"
        finally:
            store2.close()


class TestCoordinationProofOfWorkMemoryAndAutomation:
    """Features #4–#12, #14–#16 across CLI, REST API, MCP, and TUI."""

    def test_leases_scopes_review_verify_close_gates_compact_tags_duplicates_templates_changelog_remote(
        self, tmp_path: Path, cli_runner: CLIRunner, api_client: TestClient, data_dir: Path
    ) -> None:
        # 1. Templates (#15)
        seeded = cli_runner.run_json("template", "seed")
        assert len(seeded["created"]) == 4
        cli_runner.run_json(
            "template", "create",
            "--name", "auth-fix",
            "--type", "bug",
            "--priority", "high",
            "--labels", "auth,security",
            "--summary-prefix", "[Auth] ",
            "--body", "Template body for auth fix.",
            "--checklist", "Write regression test",
            "--scope", "src/auth/**",
        )
        i1 = cli_runner.run_json(
            "create",
            "--template", "auth-fix",
            "--summary", "Token refresh race condition",
            "--actor", "agent-a",
        )
        assert i1["summary"] == "[Auth] Token refresh race condition"
        assert i1["issue_type"] == "bug" and i1["priority"] == "high"
        assert i1["file_scopes"] == ["src/auth/**"]
        assert len(i1["checklist"]) == 1

        # 2. Duplicate / Similar detector (#12)
        sim = cli_runner.run_json("similar", "Token refresh race condition")
        assert sim["total"] >= 1 and sim["matches"][0]["number"] == 1
        dup_fail = cli_runner.run(
            "create",
            "--summary", "Token refresh race condition",
            "--description", "Duplicate report for token refresh race condition",
            "--fail-on-duplicate",
            "--json",
        )
        assert dup_fail.returncode == 1 and dup_fail.json()["error"] == "likely_duplicate"

        i2 = cli_runner.run_json(
            "create",
            "--summary", "Add OAuth PKCE handler",
            "--description", "Implement PKCE inside src/auth/pkce.py",
            "--scope", "src/auth/pkce.py",
            "--check-duplicates",
        )
        assert "similar_issues" in i2

        i3 = cli_runner.run_json(
            "create",
            "--summary", "Update billing invoice PDF",
            "--description", "Completely separate billing module",
            "--scope", "src/billing/**",
        )

        # 3. Timed Claim Leases (#4) + File Ownership Scopes (#5)
        claimed1 = cli_runner.run_json("claim", "1", "--ttl", "30m", "--actor", "agent-a")
        assert claimed1["claim_expires_at"] is not None
        hb1 = cli_runner.run_json("heartbeat", "1", "--ttl", "1h", "--actor", "agent-a")
        assert hb1["claim_expires_at"] is not None

        # Scope overlap detection: #2 overlaps active #1 (src/auth/** vs src/auth/pkce.py)
        conf = cli_runner.run_json("scope", "check", "2")
        assert conf["has_conflicts"] is True and conf["conflict_count"] == 1
        nxt_safe = cli_runner.run_json("next", "--avoid-scope-conflicts")
        assert [it["number"] for it in nxt_safe["items"]] == [3]
        strict_fail = cli_runner.run("claim", "2", "--strict-scopes", "--actor", "agent-b", "--json")
        assert strict_fail.returncode == 1

        # Simulate expired lease and reap it cleanly
        store = IssueStore(data_dir)
        try:
            with store._lock:
                store._conn.execute(
                    "UPDATE issues SET claim_expires_at = '2020-01-01T00:00:00Z' WHERE number = 1;"
                )
                store._conn.commit()
        finally:
            store.close()
        reap_dry = cli_runner.run_json("reap-stale", "--dry-run")
        assert reap_dry["stale_count"] == 1 and reap_dry["reaped_count"] == 0
        reaped = cli_runner.run_json("reap-stale")
        assert reaped["reaped_count"] == 1
        assert cli_runner.run_json("show", "1")["status"] == "open"

        # 4. Typed Comment Tags (#11) + Compact Context (#10)
        cli_runner.run_json(
            "comment", "add", "1",
            "--body", "Decided to use atomic mutex around token refresh.",
            "--tag", "decision",
            "--tag", "caveat",
        )
        cli_runner.run_json(
            "comment", "sync", "1",
            "--body", "Implemented mutex; next: run full suite.",
            "--tag", "sync-point",
        )
        tagged_list = cli_runner.run_json("comment", "list", "--all", "--tag", "decision")
        assert tagged_list["total"] == 1 and "decision" in tagged_list["items"][0]["tags"]

        compact = cli_runner.run_json("context", "1", "--compact", "--max-tokens", "600")
        assert compact["estimated_tokens"] <= 600
        assert "atomic mutex" in compact["markdown"]
        assert "Token refresh race condition" in compact["markdown"]

        # 5. Human Review Gate (#6) + Verification Ledger & Close Gates (#7)
        # Close gates block when checklist/verify/approval not satisfied
        g1 = cli_runner.run("close", "1", "--require-checklist-complete", "--json")
        assert g1.returncode == 1 and g1.json()["error"] == "close_gate_checklist_incomplete"
        g2 = cli_runner.run("close", "1", "--require-green-verify", "--json")
        assert g2.returncode == 1 and g2.json()["error"] == "close_gate_verification_missing"
        g3 = cli_runner.run("close", "1", "--require-approved", "--json")
        assert g3.returncode == 1 and g3.json()["error"] == "close_gate_review_not_approved"

        # Satisfy checklist, run real verification command, and approve review gate
        cl_id = i1["checklist"][0]["id"]
        cli_runner.run_json("check", "1", str(cl_id))
        vrec = cli_runner.run_json("verify", "run", "1", "--cmd", f"{sys.executable} -c \"print('ok-verify')\"")
        assert vrec["exit_code"] == 0 and vrec["status"] == "passed"
        assert "ok-verify" in vrec["excerpt"]
        assert cli_runner.run_json("verify", "list", "1")["total"] == 1

        rev1 = cli_runner.run_json("review", "request", "1", "--note", "Ready for review")
        assert rev1["status"] == "in_review" and rev1["review_state"] == "pending"
        rev2 = cli_runner.run_json("review", "changes-requested", "1", "--note", "Add docstring", "--move-to-in-progress")
        assert rev2["status"] == "in_progress" and rev2["review_state"] == "changes_requested"
        rev3 = cli_runner.run_json("review", "approve", "1", "--note", "LGTM!", "--actor", "reviewer")
        assert rev3["review_state"] == "approved"

        closed1 = cli_runner.run_json(
            "close", "1",
            "--require-checklist-complete",
            "--require-green-verify",
            "--require-approved",
        )
        assert closed1["status"] == "closed"

        # 6. Auto git diff --stat (#8) & Before/After Visual Pairs (#9)
        git_repo = tmp_path / "diff_repo"
        git_repo.mkdir()
        _init_git_repo(git_repo)
        (git_repo / "README.md").write_text("# Test Repo\nUpdated line 1\nUpdated line 2\n", encoding="utf-8")
        diff_cmt = cli_runner.run_json(
            "comment", "sync", "2",
            "--auto-git", "--diff-stat", "--repo", str(git_repo),
            "--body", "Working tree changes attached.",
        )
        assert "README.md" in diff_cmt["body"]

        b_png = tmp_path / "before_ui.png"
        a_png = tmp_path / "after_ui.png"
        b_png.write_bytes(_TINY_PNG)
        a_png.write_bytes(_TINY_PNG)
        cli_runner.run_json(
            "comment", "add", "2",
            "--body", "Visual comparison screenshots.",
            "--image", str(b_png), "--image-alt", "Before Login Card",
            "--image", str(a_png), "--image-alt", "After Login Card",
        )
        detail2 = cli_runner.run_json("show", "2")
        assert len(detail2["before_after_pairs"]) == 1
        assert detail2["before_after_pairs"][0]["label"] == "login card"

        # 7. Release Changelog Generator (#14)
        chg_path = tmp_path / "CHANGELOG.md"
        chg = cli_runner.run_json("changelog", "--title", "v2.0.0 Notes", "--output", str(chg_path))
        assert chg["total_issues"] == 1
        assert "Token refresh race condition" in chg["markdown"]
        assert chg_path.is_file()

        # 8. Optional Remote Bridge (#16) — link + offline mocked pull/push
        linked = cli_runner.run_json(
            "remote", "link", "3",
            "--provider", "github",
            "--repo", "ddastoor/demo",
            "--remote-number", "77",
        )
        assert linked["remote_link"]["provider"] == "github" and linked["remote_link"]["remote_issue_number"] == 77
        assert cli_runner.run_json("remote", "status")["linked_count"] == 1

        store = IssueStore(data_dir)
        try:
            def _fake_github(method: str, url: str, headers: dict[str, str], payload: dict[str, Any] | None) -> Any:
                if method == "GET":
                    return [
                        {
                            "number": 88,
                            "title": "Remote GH Issue",
                            "body": "Pulled from GitHub API",
                            "state": "open",
                            "html_url": "https://github.com/ddastoor/demo/issues/88",
                            "labels": [{"name": "bug"}],
                        }
                    ]
                return {"number": 99, "html_url": "https://github.com/ddastoor/demo/issues/99"}

            pulled = pull_remote_issues(store, provider="github", repo="ddastoor/demo", transport=_fake_github)
            assert len(pulled["created"]) == 1
            pushed = push_remote_issue(store, 2, provider="github", repo="ddastoor/demo", transport=_fake_github)
            assert pushed["action"] == "created" and pushed["remote_issue_number"] == 99

            # 9. MCP manifest & TUI parity verification
            manifest = get_mcp_tools_manifest()
            tool_names = {t["name"] for t in manifest["tools"]}
            for req_tool in (
                "itrack_repo_issue",
                "itrack_compact_context",
                "itrack_find_similar_issues",
                "itrack_heartbeat_issue",
                "itrack_reap_stale_claims",
                "itrack_set_file_scopes",
                "itrack_review_issue",
                "itrack_record_verification",
                "itrack_doctor",
                "itrack_generate_changelog",
                "itrack_templates",
                "itrack_ledger_and_merge_driver",
                "itrack_gc",
                "itrack_upgrade",
                "itrack_remote_sync",
            ):
                assert req_tool in tool_names

            # TUI controller exercises new v2.0.0 views & shortcuts cleanly
            ctrl = TuiController(store, initial_view="detail", issue_number=2, actor="tui-agent", repo_path=tmp_path)
            ctrl.handle_key("x")  # Compact context overlay
            assert ctrl.info_overlay_title is not None and "Compact Context" in ctrl.info_overlay_title
            ctrl.handle_key("ESC")
            ctrl.switch_view("ops")
            ops_text = "\n".join(ctrl.render_lines(120, 42))
            assert "Repo Log" in ops_text and "Doctor" in ops_text and "Ledger/Merge" in ops_text
            ctrl.handle_key("P")  # Changelog overlay
            assert ctrl.info_overlay_title is not None and "Changelog" in ctrl.info_overlay_title
            ctrl.handle_key("ESC")
            snap = render_tui_snapshot(store, view="ops", width=120, height=36, repo_path=tmp_path)
            assert snap["ok"] is True
        finally:
            store.close()

        # 10. REST API parity checks
        assert api_client.get("/api/issues/1/context?compact=true&max_tokens=500").status_code == 200
        assert api_client.get("/api/issues/similar?q=Token+refresh").json()["total"] >= 1
        assert api_client.get("/api/templates").json()["total"] >= 5
        assert api_client.get("/api/changelog").json()["total_issues"] >= 1
        assert api_client.get("/api/remote/status").json()["linked_count"] >= 2


class TestSelfLearnAndOnboardingCompleteness:
    """Verify #26 & #27 & #28: exhaustive --self-learn & --options instructions for EVERY new feature."""

    def test_self_learn_covers_every_v200_feature_and_bootstrap_migration(self) -> None:
        payload = build_self_learn_payload()
        prompt = render_self_learn_prompt()
        opts = build_options_payload()
        onboard_block = render_continuation_instructions()

        expected_rule_keys = (
            "bootstrap_legacy_migration",
            "singleton_repo_issue",
            "jsonl_ledger_and_merge_driver",
            "asset_dedup_and_gc",
            "drop_in_self_upgrader",
            "timed_claim_leases_and_heartbeats",
            "file_ownership_scopes",
            "human_review_gates",
            "verification_ledger_and_close_gates",
            "auto_diff_stat_sync_points",
            "before_after_visual_comparison",
            "compact_context_packer",
            "typed_comment_tags",
            "duplicate_and_similar_detector",
            "workspace_health_doctor",
            "release_changelog_generator",
            "reusable_issue_templates",
            "remote_issue_bridge",
        )
        for rk in expected_rule_keys:
            assert rk in payload["rules"], f"Missing rule '{rk}' in --self-learn --json"
            assert len(payload["rules"][rk]) > 80

        for needle in (
            "TODO.md",
            "POTENTIAL.md",
            "SYNCPOINT.md",
            "itrack.py repo --ensure",
            "context <N> --compact --max-tokens 1500",
            "itrack.py similar",
            "--check-duplicates",
            "--tag decision",
            "--diff-stat",
            "Before",
            "After",
            "--ttl 30m",
            "heartbeat",
            "reap-stale",
            "--avoid-scope-conflicts",
            "--strict-scopes",
            "review request",
            "verify record",
            "verify run",
            "--require-checklist-complete",
            "--require-green-verify",
            "--require-approved",
            "template seed",
            "changelog --since",
            "ledger sync",
            "merge-driver install",
            "itrack.py gc",
            "itrack.py doctor",
            "itrack.py upgrade",
            "itrack.py remote status",
        ):
            assert needle in prompt, f"Missing '{needle}' in render_self_learn_prompt()"

        assert "repo" in opts["enums"]["issue_types"]
        assert "decision" in opts["enums"]["comment_tags"]
        assert "repo --ensure" in onboard_block
        assert "context <N> --compact" in onboard_block
        assert detect_before_after_pairs(
            [{"alt": "Before Header", "src": "/a.png"}, {"alt": "After Header", "src": "/b.png"}]
        )


class TestInProcessCliApiMcpAndTuiCoverage:
    """In-process end-to-end verification of CLI (human + JSON), REST API, all 15 new MCP tools, and TUI shortcuts."""

    def test_in_process_cli_human_and_json_plus_all_new_mcp_api_tui_paths(
        self, tmp_path: Path, data_dir: Path, api_client: TestClient, capsys: pytest.CaptureFixture[str]
    ) -> None:
        from itrack_core.cli import run_cli

        dd = str(data_dir)

        def _cli(*argv: str) -> tuple[int, str, str]:
            rc = run_cli(["--data-dir", dd, *argv])
            cap = capsys.readouterr()
            return rc, cap.out, cap.err

        # Init & human + JSON paths for Repo Log, Templates, Create, Similar, Scopes, Lease, Review, Verify, Context, Comments, Doctor, Ledger, GC, Changelog, Remote
        assert _cli("repo")[0] == 0
        assert _cli("repo", "--ensure")[0] == 0
        assert _cli("template", "seed")[0] == 0
        assert _cli("template", "list")[0] == 0
        assert _cli("template", "show", "bug-report")[0] == 0
        assert _cli("template", "create", "--name", "custom-tpl", "--description", "Custom", "--type", "feature")[0] == 0
        assert _cli("template", "delete", "custom-tpl", "--yes")[0] == 0

        assert _cli(
            "create", "--template", "bug-report", "--summary", "In-process auth bug",
            "--scope", "src/auth/**", "--check-duplicates",
        )[0] == 0
        assert _cli("create", "--summary", "In-process billing task", "--description", "Billing body", "--scope", "src/billing/**")[0] == 0
        assert _cli("similar", "In-process auth bug")[0] == 0
        assert _cli("claim", "2", "--ttl", "30m", "--actor", "inproc-agent")[0] == 0
        assert _cli("heartbeat", "2", "--ttl", "45m", "--actor", "inproc-agent")[0] == 0
        assert _cli("reap-stale", "--dry-run")[0] == 0
        assert _cli("scope", "list", "2")[0] == 0
        assert _cli("scope", "add", "2", "tests/auth/**")[0] == 0
        assert _cli("scope", "remove", "2", "tests/auth/**")[0] == 0
        assert _cli("scope", "check", "--scope", "src/auth/login.py")[0] == 0
        assert _cli("review", "request", "2", "--note", "Please review")[0] == 0
        assert _cli("review", "status", "2")[0] == 0
        assert _cli("review", "list", "--state", "pending")[0] == 0
        assert _cli("review", "changes-requested", "2", "--note", "Add test", "--move-to-in-progress")[0] == 0
        assert _cli("review", "approve", "2", "--note", "Approved")[0] == 0
        assert _cli("verify", "record", "2", "--cmd", "pytest -q", "--exit", "0", "--passed", "10", "--duration-ms", "200")[0] == 0
        assert _cli("verify", "list", "2")[0] == 0
        assert _cli("comment", "add", "2", "--body", "Arch decision recorded", "--tag", "decision")[0] == 0
        assert _cli("comment", "sync", "2", "--body", "Sync checkpoint", "--tag", "caveat")[0] == 0
        assert _cli("comment", "list", "--all", "--tag", "decision")[0] == 0
        assert _cli("context", "2", "--compact", "--max-tokens", "800")[0] == 0
        assert _cli("show", "2")[0] == 0
        assert _cli("resume")[0] == 0
        assert _cli("close", "2", "--require-green-verify", "--require-approved")[0] == 0
        assert _cli("changelog", "--title", "InProc Notes")[0] == 0
        assert _cli("ledger", "sync")[0] == 0
        assert _cli("ledger", "status")[0] == 0
        assert _cli("ledger", "rebuild")[0] == 0
        assert _cli("gc", "--dry-run")[0] == 0
        assert _cli("gc")[0] == 0
        assert _cli("doctor", "--repo", str(tmp_path))[0] in (0, 1)
        assert _cli("doctor", "--repo", str(tmp_path), "--fix")[0] in (0, 1)
        assert _cli("remote", "link", "3", "--provider", "gitlab", "--repo", "grp/sub/proj", "--remote-number", "12")[0] == 0
        assert _cli("remote", "status")[0] == 0

        # Git merge-driver CLI human paths
        git_repo = tmp_path / "md_cli_repo"
        git_repo.mkdir()
        _init_git_repo(git_repo)
        assert _cli("merge-driver", "status", "--repo", str(git_repo))[0] == 0
        assert _cli("merge-driver", "install", "--repo", str(git_repo))[0] == 0
        assert _cli("merge-driver", "remove", "--repo", str(git_repo))[0] == 0

        # All new REST API endpoints in-process
        assert api_client.post("/api/issues/3/claim", json={"ttl": "30m", "actor": "api-bot"}).status_code == 200
        assert api_client.post("/api/issues/3/heartbeat", json={"ttl": "1h", "actor": "api-bot"}).status_code == 200
        assert api_client.get("/api/claims/stale").status_code == 200
        assert api_client.post("/api/claims/reap-stale", json={"dry_run": True}).status_code == 200
        assert api_client.put("/api/issues/3/scopes", json={"mode": "set", "file_scopes": ["src/billing/**"]}).status_code == 200
        assert api_client.get("/api/issues/3/scope-conflicts").status_code == 200
        assert api_client.post("/api/issues/3/review", json={"action": "request", "note": "Review me"}).status_code == 200
        assert api_client.get("/api/issues/3/reviews").status_code == 200
        assert api_client.get("/api/reviews?state=pending").status_code == 200
        assert api_client.post("/api/issues/3/verifications", json={"command": "ruff check", "exit_code": 0}).status_code == 201
        assert api_client.get("/api/issues/3/verifications").status_code == 200
        assert api_client.post("/api/ledger/sync", json={}).status_code == 200
        assert api_client.get("/api/ledger/status").status_code == 200
        assert api_client.post("/api/ledger/rebuild").status_code == 200
        assert api_client.post("/api/gc/run", json={"dry_run": True}).status_code == 200
        assert api_client.post("/api/doctor/fix", json={"repo_path": str(tmp_path)}).status_code == 200
        assert api_client.post("/api/templates", json={"name": "api-tpl", "issue_type": "task", "priority": "low"}).status_code == 201
        assert api_client.get("/api/templates/api-tpl").status_code == 200
        assert api_client.delete("/api/templates/api-tpl").status_code == 200
        assert api_client.post("/api/remote/link", json={"issue_number": 3, "provider": "github", "repo": "ddastoor/test", "remote_issue_number": 5}).status_code == 200

        # All 15 new MCP tools in-process
        store = IssueStore(data_dir)
        try:
            def _mcp(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
                resp = _handle_jsonrpc_request(
                    store,
                    {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}},
                )
                assert resp is not None and not resp["result"].get("isError"), resp
                return json.loads(resp["result"]["content"][0]["text"])

            assert _mcp("itrack_repo_issue", {"ensure": True})["issue"]["issue_type"] == "repo"
            assert _mcp("itrack_compact_context", {"issue_number": 2, "max_tokens": 500})["compact"] is True
            assert _mcp("itrack_find_similar_issues", {"query": "In-process auth bug"})["total"] >= 1
            assert _mcp(
                "itrack_review_issue",
                {"issue_number": 3, "action": "changes_requested", "note": "Need tweak", "move_to_in_progress": True},
            )["review_state"] == "changes_requested"
            assert _mcp("itrack_heartbeat_issue", {"issue_number": 3, "ttl": "20m"})["number"] == 3
            assert _mcp("itrack_reap_stale_claims", {"dry_run": True})["ok"] is True
            assert _mcp("itrack_set_file_scopes", {"issue_number": 3, "action": "check"})["ok"] is True
            assert _mcp("itrack_review_issue", {"issue_number": 3, "action": "approve", "note": "MCP ok"})["review_state"] == "approved"
            assert _mcp("itrack_record_verification", {"issue_number": 3, "command": "mypy", "exit_code": 0})["status"] == "passed"
            assert _mcp("itrack_doctor", {"repo_path": str(tmp_path), "fix": False})["checks"]
            assert _mcp("itrack_generate_changelog", {"include_open": True})["total_issues"] >= 1
            assert _mcp("itrack_templates", {"action": "list"})["count"] >= 4
            assert _mcp("itrack_ledger_and_merge_driver", {"action": "ledger_status"})["exists"] is True
            assert _mcp("itrack_gc", {"dry_run": True})["ok"] is True
            assert _mcp("itrack_remote_sync", {"action": "status"})["linked_count"] >= 1

            # Exercise TUI interactive shortcuts across all new v2.0.0 views & prompts
            ctrl = TuiController(store, initial_view="resume", actor="tui-cov", repo_path=tmp_path)
            ctrl.handle_key("Z")  # Reap stale
            ctrl.switch_view("issues")
            ctrl.handle_key("F")
            _prompt_seq(ctrl, "In-process auth bug")
            assert ctrl.info_overlay_title is not None
            ctrl.handle_key("ESC")
            ctrl.handle_key("W")  # Create from template
            _prompt_seq(ctrl, "bug-report", "Template TUI bug", "", "src/tui/**")
            assert ctrl.view == "detail"
            ctrl.handle_key("O")  # Edit scopes
            _prompt_seq(ctrl, "set", "src/tui/**,tests/tui/**")
            ctrl.handle_key("v")  # Review gate
            _prompt_seq(ctrl, "request", "TUI review")
            ctrl.handle_key("V")  # Record verification
            _prompt_seq(ctrl, "pytest tests/tui", "0", "all green")
            ctrl.handle_key("M")  # Tagged comment
            _prompt_seq(ctrl, "TUI decision note", "decision", "n", "n")
            ctrl.handle_key("t")  # Cycle detail comment tag filter
            ctrl.switch_view("comments")
            ctrl.handle_key("t")  # Cycle workspace comment tag filter
            ctrl.switch_view("ops")
            ctrl.handle_key("d")  # Doctor overlay
            ctrl.handle_key("ESC")
            ctrl.handle_key("y")  # Sync ledger
            ctrl.handle_key("c")  # GC dry-run
            ctrl.handle_key("T")  # Seed templates
            _prompt_seq(ctrl, "seed", "", "", "task", "medium")
            ctrl.handle_key("b")  # Remote link
            _prompt_seq(ctrl, "3", "github", "ddastoor/tui", "101")
        finally:
            store.close()

