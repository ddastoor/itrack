"""Comprehensive regression tests for the v2.5.0 bug-hunt sweep (Epic #41, #42-#45)."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any
import zipfile

from fastapi.testclient import TestClient
import pytest

from itrack_core import (
    analytics,
    backups,
    git_tracker,
    hooks,
    ledger,
    maintenance,
    mcp_server,
    onboarding,
    remote_sync,
    search_engine,
    secrets_guard,
    server_ctl,
    upgrader,
)
from itrack_core.api import create_app
from itrack_core.cli import run_cli
from itrack_core.exporter import export_issues, import_issues_json
from itrack_core.models import ConflictError, ValidationError
from itrack_core.storage import IssueStore
from itrack_core.tui import TuiController


# ---------------------------------------------------------------------------
# Ticket #42: Security, Git, Secrets, Upgrader, Hooks & Remote Sync
# ---------------------------------------------------------------------------


class TestTicket42SecurityGitSecretsUpgraderHooksRemote:
    def test_git_diff_stat_and_ref_timestamp_block_option_injection(self, tmp_path: Path) -> None:
        repo = tmp_path / "repo"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
        out_probe = tmp_path / "pwned.txt"
        with pytest.raises(ValidationError):
            git_tracker.inspect_git_diff_stat(repo_path=repo, commit_sha=f"--output={out_probe}")
        with pytest.raises(ValidationError):
            git_tracker.inspect_git_diff_stat(repo_path=repo, base_ref=f"--output={out_probe}")
        assert git_tracker.resolve_git_ref_timestamp(f"--output={out_probe}", repo_path=repo) is None
        assert not out_probe.exists()

    def test_vcs_remote_url_normalization_with_explicit_ssh_ports(self) -> None:
        prov, base = git_tracker.parse_vcs_repo_url("ssh://git@gitlab.example.com:2222/team/sub/proj.git")
        assert base == "https://gitlab.example.com/team/sub/proj"
        assert prov == "gitlab"

        prov_gh, base_gh = git_tracker.parse_vcs_repo_url("ssh://git@ssh.github.com:443/ddastoor/itrack.git")
        assert base_gh == "https://github.com/ddastoor/itrack"
        assert prov_gh == "github"

        prov_scp, base_scp = git_tracker.parse_vcs_repo_url("git@github.com:/ddastoor/itrack.git")
        assert base_scp == "https://github.com/ddastoor/itrack"
        assert prov_scp == "github"

    def test_git_hook_uses_actual_custom_data_dir_in_pre_commit_script(self, tmp_path: Path) -> None:
        repo = tmp_path / "repo"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
        custom_data = repo / "custom-tracker-dir"
        store = IssueStore(custom_data)
        store.close()
        res = git_tracker.install_git_hook(repo_path=repo, data_dir=custom_data)
        assert res["pre_commit_installed"] is True
        pre_hook = (repo / ".git" / "hooks" / "pre-commit").read_text(encoding="utf-8")
        assert "custom-tracker-dir/" in pre_hook
        assert '"itrack-issues/"' not in pre_hook

    def test_secrets_guard_redacts_full_pem_block_and_scans_raw_html_attrs(self, tmp_path: Path) -> None:
        fake_pem = (
            "-----BEGIN RSA PRIVATE KEY-----\n"
            "MIIEowIBAAKCAQEAnotarealkeybodyline11111111111111\n"
            "MIIEowIBAAKCAQEAnotarealkeybodyline22222222222222\n"
            "-----END RSA PRIVATE KEY-----"
        )
        redacted, findings = secrets_guard.redact_secrets_in_text(f"Key:\n{fake_pem}\nDone")
        assert findings
        assert "notarealkeybodyline1" not in redacted
        assert "BEGIN RSA PRIVATE KEY" not in redacted
        assert "END RSA PRIVATE KEY" not in redacted

        store = IssueStore(tmp_path / "ws")
        try:
            fake_ghp = "ghp_" + "A" * 36
            iss = store.create_issue(
                summary="HTML attr secret scan",
                description=f'<p><a href="https://example.com/?token={fake_ghp}">click</a></p>',
                allow_secrets=True,
                actor="tester",
            )
            store.add_comment(iss["number"], "Clean comment", author="tester")
            scan = secrets_guard.scan_workspace_for_secrets(store)
            assert scan["findings_count"] >= 1
            assert any(f["entity"] == "issue" and f["kind"] == "github_token" for f in scan["findings"])
            assert scan["scanned"]["issues"] == 1
            assert scan["scanned"]["comments"] == 1
        finally:
            store.close()

    def test_upgrader_rejects_path_traversal_backslash_zip_slip_and_corrupt_zip(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # 1. Malicious asset_name sanitized in check_for_upgrade
        class _FakeResp:
            def __enter__(self) -> _FakeResp:
                return self

            def __exit__(self, *a: Any) -> None:
                return None

            def read(self) -> bytes:
                return json.dumps(
                    {
                        "tag_name": "v9.9.9",
                        "html_url": "https://github.com/ddastoor/itrack/releases/tag/v9.9.9",
                        "assets": [
                            {
                                "name": "../../evil.zip",
                                "browser_download_url": "https://github.com/ddastoor/itrack/releases/download/v9.9.9/evil.zip",
                            }
                        ],
                    }
                ).encode("utf-8")

        monkeypatch.setattr(upgrader.urllib.request, "urlopen", lambda *a, **kw: _FakeResp())
        chk = upgrader.check_for_upgrade(repo="ddastoor/itrack")
        assert chk["asset_name"] is None
        assert chk["download_url"] is None

        # 2. Backslash zip-slip rejected
        target_dir = tmp_path / "itrack"
        target_dir.mkdir()
        (target_dir / "itrack.py").write_text("# old\n", encoding="utf-8")
        bad_zip = tmp_path / "slip.zip"
        with zipfile.ZipFile(bad_zip, "w") as zf:
            zf.writestr("itrack/itrack.py", "# ok\n")
            zf.writestr("itrack/itrack_core-9.9.9-py3.12.egg", "egg")
            zf.writestr("itrack\\..\\..\\escape.txt", "evil")
        with pytest.raises(ValidationError, match="Unsafe path"):
            upgrader.apply_upgrade(zip_path=bad_zip, target_dir=target_dir)

        # 3. Corrupt zip raises ValidationError (not BadZipFile 500)
        corrupt_zip = tmp_path / "corrupt.zip"
        corrupt_zip.write_bytes(b"not a zip archive")
        with pytest.raises(ValidationError, match="not a zip"):
            upgrader.apply_upgrade(zip_path=corrupt_zip, target_dir=target_dir)

    def test_hooks_notify_send_uses_option_guard_and_reports_returncode(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        captured: list[list[str]] = []

        def _fake_run(argv: list[str], **kw: Any) -> subprocess.CompletedProcess[bytes]:
            captured.append(argv)
            return subprocess.CompletedProcess(argv, returncode=1)

        monkeypatch.setattr(hooks.sys, "platform", "linux")
        monkeypatch.setattr(hooks.shutil, "which", lambda name: "/usr/bin/notify-send" if name == "notify-send" else None)
        monkeypatch.setattr(hooks.subprocess, "run", _fake_run)

        res = hooks._run_single_hook(
            {"id": "h1", "name": "desktop", "action": "desktop_notify", "target": "notify"},
            event_type="issue_created",
            issue_number=1,
            actor="a",
            summary="-u critical",
            payload={"event_type": "issue_created"},
        )
        assert captured and captured[0][:2] == ["notify-send", "--"]
        assert res["dispatched"] is False

    def test_remote_sync_malformed_payload_preserves_active_status_and_clears_labels(
        self, tmp_path: Path
    ) -> None:
        store = IssueStore(tmp_path / "ws")
        try:
            # Malformed remote payload missing `number` -> ValidationError (no KeyError 500)
            with pytest.raises(ValidationError):
                remote_sync.pull_remote_issues(
                    store,
                    provider="github",
                    repo="owner/repo",
                    transport=lambda *_a, **_kw: [{"title": "Missing num"}],
                )

            # Pull #10 with label, move locally to in_progress, then pull open remote with labels=[]
            r1 = remote_sync.pull_remote_issues(
                store,
                provider="github",
                repo="owner/repo",
                transport=lambda *_a, **_kw: [
                    {
                        "number": 10,
                        "title": "Remote task",
                        "body": "Initial body",
                        "state": "open",
                        "labels": [{"name": "backend"}],
                        "html_url": "https://github.com/owner/repo/issues/10",
                    }
                ],
            )
            local_num = r1["created"][0]["number"]
            store.update_issue(local_num, status="in_progress", actor="dev")

            remote_sync.pull_remote_issues(
                store,
                provider="github",
                repo="owner/repo",
                transport=lambda *_a, **_kw: [
                    {
                        "number": 10,
                        "title": "Remote task updated",
                        "body": "Updated body",
                        "state": "open",
                        "labels": [],
                        "html_url": "https://github.com/owner/repo/issues/10",
                    }
                ],
            )
            iss = store.get_issue(local_num)
            assert iss["status"] == "in_progress"
            assert iss["labels"] == []
        finally:
            store.close()


# ---------------------------------------------------------------------------
# Ticket #43: Storage, Backups, GC, Ledger 3-Way Merge, Import, Repo & FTS5
# ---------------------------------------------------------------------------


class TestTicket43StorageBackupsGcLedgerMergeAndRepo:
    def test_restore_backup_does_not_prune_oldest_target_and_validates_first(self, tmp_path: Path) -> None:
        store = IssueStore(tmp_path / "ws")
        try:
            store.create_issue(summary="Original issue", description="Snapshot 1", actor="t")
            b1 = backups.create_backup(store, reason="first", keep=50)
            b1_id = b1["backup"]["backup_id"]
            # Create 18 newer backups so b1 would have been pruned if restore called keep=15
            for idx in range(18):
                backups.create_backup(store, reason=f"extra-{idx}", keep=50)
            store.create_issue(summary="Later issue", description="After b1", actor="t")
            restored = backups.restore_backup(store, b1_id, actor="t")
            assert restored["ok"] is True
            assert store.list_issues(per_page=50)["total"] == 1

            # Corrupt backup fails BEFORE creating a safety snapshot
            corrupt_stem = "itrack-20260101T000000Z-corrupt"
            corrupt_path = store.data_dir / ".backups" / f"{corrupt_stem}.db"
            corrupt_path.write_bytes(b"corrupted sqlite bytes")
            before_count = backups.list_backups(store)["total"]
            with pytest.raises(ValidationError):
                backups.restore_backup(store, corrupt_stem, actor="t")
            after_count = backups.list_backups(store)["total"]
            assert after_count == before_count
        finally:
            store.close()

    def test_gc_preserves_referenced_duplicate_and_doctor_fix_leaves_clean_state(self, tmp_path: Path) -> None:
        store = IssueStore(tmp_path / "ws")
        try:
            payload = b"\x89PNG\r\n\x1a\n" + b"identical-image-payload-bytes" * 4
            # Older unreferenced orphan asset inserted first
            orphan = store.save_asset(payload, filename="orphan.png", mime_type="image/png")
            # Newer asset with same SHA-256 referenced by an issue
            live = store.save_asset(payload, filename="live.png", mime_type="image/png")
            iss = store.create_issue(
                summary="Uses live asset",
                description=f'<p><img src="/api/assets/{live["asset_id"]}" data-asset-id="{live["asset_id"]}" alt="live" /></p>',
                actor="t",
            )
            gc_res = maintenance.run_workspace_gc(store, dry_run=False, dedupe=True, prune_orphans=True, vacuum=True)
            assert gc_res["ok"] is True
            reloaded = store.get_issue(iss["number"])
            # Referenced image must still resolve to an existing file on disk
            used_aid = reloaded["description_images"][0]["asset_id"]
            fp, _ = store.get_asset(used_aid)
            assert fp.is_file()
            assert orphan["asset_id"] != live["asset_id"]

            # doctor --fix must leave both sqlite_wal and jsonl_ledger ok on immediate re-check
            doc_fix = maintenance.run_workspace_doctor(store, fix=True, actor="t")
            assert doc_fix["ok"] is True
            doc_recheck = maintenance.run_workspace_doctor(store, fix=False, actor="t")
            checks_by_name = {c["name"]: c["status"] for c in doc_recheck["checks"]}
            assert checks_by_name["sqlite_wal"] == "ok"
            assert checks_by_name["jsonl_ledger"] == "ok"
        finally:
            store.close()

    def test_ledger_three_way_merge_dual_repo_parent_remap_and_workspace_id(self, tmp_path: Path) -> None:
        base_dir = tmp_path / "base"
        ours_dir = tmp_path / "ours"
        theirs_dir = tmp_path / "theirs"
        for d in (base_dir, ours_dir, theirs_dir):
            s = IssueStore(d)
            s.close()

        # Give ours a distinct workspace_id and create independent repo + task #2
        s_ours = IssueStore(ours_dir)
        s_ours.ensure_repo_issue(actor="ours")
        s_ours.create_issue(summary="Ours #2", description="Ours task", actor="ours")
        ours_wid = s_ours._conn.execute("SELECT value FROM itrack_meta WHERE key = 'workspace_id';").fetchone()[0]
        s_ours.create_saved_view("shared-view-a", filters={"status": ["open"]}, actor="ours")
        s_ours.close()

        # In theirs, create independent repo #1, parent #2, child #3 (parent_number=2), comment + attachment
        s_theirs = IssueStore(theirs_dir)
        s_theirs.ensure_repo_issue(actor="theirs")
        p_t = s_theirs.create_issue(summary="Theirs Parent", description="Parent", actor="theirs")
        c_t = s_theirs.create_issue(
            summary="Theirs Child",
            description="Child",
            parent_number=p_t["number"],
            actor="theirs",
        )
        cmt_t = s_theirs.add_comment(c_t["number"], "Theirs comment", author="theirs")
        s_theirs.add_attachment(c_t["number"], b"att-bytes", "note.txt", comment_id=cmt_t["id"], actor="theirs")
        s_theirs.create_saved_view("theirs-view-b", filters={"status": ["open"]}, actor="theirs")
        s_theirs.close()

        merge_res = ledger.run_three_way_merge(
            base_dir / "itrack.db",
            ours_dir / "itrack.db",
            theirs_dir / "itrack.db",
        )
        assert merge_res["ok"] is True

        merged = IssueStore(ours_dir)
        try:
            merged_wid = merged._conn.execute("SELECT value FROM itrack_meta WHERE key = 'workspace_id';").fetchone()[0]
            assert merged_wid == ours_wid
            all_iss = merged.list_issues(per_page=50, include_archived=True)["items"]
            repo_issues = [i for i in all_iss if i["issue_type"] == "repo"]
            assert len(repo_issues) == 1
            by_sum = {i["summary"]: i for i in all_iss}
            assert "Theirs Parent" in by_sum and "Theirs Child" in by_sum
            assert by_sum["Theirs Child"]["parent_number"] == by_sum["Theirs Parent"]["number"]
            child_full = merged.get_issue(by_sum["Theirs Child"]["number"])
            assert len(child_full["comments"]) == 1
            assert len(child_full["comments"][0]["attachments"]) == 1
            view_names = {v["name"] for v in merged.list_saved_views()}
            assert {"shared-view-a", "theirs-view-b"}.issubset(view_names)
        finally:
            merged.close()

    def test_repo_guardrails_etag_fts5_and_lossless_json_import(self, tmp_path: Path) -> None:
        store = IssueStore(tmp_path / "ws")
        try:
            repo_iss = store.ensure_repo_issue(actor="t")["issue"]
            # Repo guardrails: cannot demote, clone, bulk-close, heartbeat, or reap
            with pytest.raises((ValidationError, ConflictError)):
                store.update_issue(repo_iss["number"], issue_type="task", actor="t")
            with pytest.raises(ValidationError):
                store.clone_issue(repo_iss["number"], actor="t")
            with pytest.raises(ValidationError):
                store.bulk_update([repo_iss["number"]], status="closed", actor="t")
            with pytest.raises(ValidationError):
                store.heartbeat_issue(repo_iss["number"], actor="t")

            # Optimistic concurrency ETag edge cases
            t1 = store.create_issue(summary="Concurrency & FTS target", description="Initial desc", actor="t")
            with pytest.raises(ValidationError):
                store.update_issue(t1["number"], summary="Bad empty etag", expected_updated_at="")
            # Wildcard `*`, weak ETag `w/"..."`, comma-separated ETags, and +00:00 offset
            u1 = store.update_issue(t1["number"], priority="high", expected_updated_at="*")
            weak_etag = f'w/"{u1["updated_at"]}"'
            u2 = store.update_issue(t1["number"], priority="critical", expected_updated_at=f'"stale", {weak_etag}')
            plus_zero = u2["updated_at"].replace("Z", "+00:00")
            u3 = store.update_issue(t1["number"], priority="medium", expected_updated_at=plus_zero)
            assert u3["priority"] == "medium"

            # FTS5 sync across claim, close, reopen, bulk_update
            store.claim_issue(t1["number"], actor="agent-alpha", ttl="30m")
            store.close_issue(t1["number"], actor="agent-alpha")
            store.reopen_issue(t1["number"], actor="agent-alpha")
            store.bulk_update([t1["number"]], add_labels=["v2.5-fts-label"], actor="agent-alpha")
            fts_hit = store.list_issues(search="v2.5-fts-label", per_page=20)["items"]
            assert any(i["number"] == t1["number"] for i in fts_hit)

            # Lossless JSON export/import of v2.0+ fields & tables
            store.set_issue_scopes(t1["number"], ["itrack_core/storage.py"], actor="agent-alpha")
            store.request_review(t1["number"], note="Please review", actor="agent-alpha")
            store.record_verification(t1["number"], command="pytest -q", exit_code=0, excerpt="all green", actor="agent-alpha")
            store.add_comment(t1["number"], "Decision logged", author="agent-alpha", tags=["decision"])
            store.set_remote_link(
                t1["number"],
                provider="github",
                repo="ddastoor/itrack",
                remote_issue_number=99,
                remote_url="https://github.com/ddastoor/itrack/issues/99",
            )
            store.create_saved_view("parent-view", filters={"parent_number": t1["number"]}, actor="agent-alpha")

            exported_json = export_issues(store, fmt="json", filter_kwargs={"include_archived": True})
            store2 = IssueStore(tmp_path / "ws2")
            try:
                imp = import_issues_json(store2, exported_json, actor="importer")
                assert imp["imported_count"] >= 2
                imported_t1 = [
                    i
                    for i in store2.list_issues(per_page=50, include_archived=True)["items"]
                    if i["summary"] == "Concurrency & FTS target"
                ][0]
                full_t1 = store2.get_issue(imported_t1["number"])
                assert full_t1["file_scopes"] == ["itrack_core/storage.py"]
                assert full_t1["review_state"] == "pending"
                assert len(full_t1["reviews"]) == 1
                assert len(full_t1["verifications"]) == 1
                assert full_t1["remote_link"]["repo"] == "ddastoor/itrack"
                assert full_t1["comments"][0]["tags"] == ["decision"]

                # Cycle injection in JSON import must be rejected
                cyclic_bundle = json.dumps(
                    {
                        "format": "itrack-json-v1",
                        "issues": [
                            {
                                "number": 10,
                                "summary": "A",
                                "description": "A",
                                "relationships": [{"relation_type": "blocks", "target_number": 11}],
                            },
                            {
                                "number": 11,
                                "summary": "B",
                                "description": "B",
                                "relationships": [{"relation_type": "blocks", "target_number": 10}],
                            },
                        ],
                    }
                )
                with pytest.raises(ConflictError):
                    import_issues_json(store2, cyclic_bundle, actor="importer")
            finally:
                store2.close()
        finally:
            store.close()


# ---------------------------------------------------------------------------
# Ticket #44: Search Engine, Analytics, REST API & MCP Server
# ---------------------------------------------------------------------------


class TestTicket44SearchAnalyticsApiAndMcp:
    def test_analytics_critical_path_cycle_safety_milestone_excludes_repo_and_archived_blocker(
        self, tmp_path: Path
    ) -> None:
        store = IssueStore(tmp_path / "ws")
        try:
            repo_iss = store.ensure_repo_issue(actor="t")["issue"]
            store.update_issue(repo_iss["number"], milestone="M1", actor="t")
            a = store.create_issue(summary="A", description="A", milestone="M1", actor="t")
            b = store.create_issue(summary="B", description="B", milestone="M1", actor="t")
            c = store.create_issue(summary="C", description="C", milestone="M1", actor="t")
            # Archived open blocker must NOT block C across list/ready/analytics/search
            store.add_relationship(a["number"], "blocks", c["number"], actor="t")
            store.archive_issue(a["number"], actor="t")
            ready_nums = {i["number"] for i in store.list_issues(ready_only=True)["items"]}
            assert c["number"] in ready_nums
            search_ready = {
                i["number"]
                for i in search_engine.execute_unified_search(store, "is:ready")["items"]
            }
            assert c["number"] in search_ready

            # Milestone rollups exclude singleton repo
            stats = analytics.compute_workspace_stats(store)
            m1 = [m for m in stats["milestones"] if m["milestone"] == "M1"][0]
            assert m1["total"] == 2  # b and c (a is archived, repo excluded)

            # Force a raw cyclic edge in DB to verify _compute_critical_path doesn't poison memoization
            with store._lock:
                store._conn.execute(
                    "INSERT INTO issue_relationships (source_number, relation_type, target_number, created_at) VALUES (?, 'blocks', ?, '2026-01-01T00:00:00Z');",
                    (b["number"], c["number"]),
                )
                store._conn.execute(
                    "INSERT INTO issue_relationships (source_number, relation_type, target_number, created_at) VALUES (?, 'blocks', ?, '2026-01-01T00:00:00Z');",
                    (c["number"], b["number"]),
                )
                store._conn.commit()
                cp = analytics._compute_critical_path(store._conn.cursor(), {b["number"], c["number"]})
            assert cp["length"] == 2
        finally:
            store.close()

    def test_search_engine_negations_paths_assignee_none_hits_sort_and_id_boundary(self, tmp_path: Path) -> None:
        store = IssueStore(tmp_path / "ws")
        try:
            i1 = store.create_issue(
                summary="Endpoint /api/issues check #10",
                description="Mentions #10 and #1 separately",
                assignee="alice",
                milestone="v2.5",
                file_scopes=["itrack_core/api.py"],
                actor="t",
            )
            i2 = store.create_issue(
                summary="Unassigned no-milestone item",
                description="Mentions #1 only",
                file_scopes=["itrack_core/tui.py"],
                actor="t",
            )
            store.link_commit(i1["number"], "abcdef1234567890", subject="fix api", actor="t")

            # 1. Literal path `/api/issues` must NOT be parsed as regex `/api/i` + `ssues`
            r_path = search_engine.execute_unified_search(store, "/api/issues")
            assert [it["number"] for it in r_path["items"]] == [i1["number"]]

            # 2. Negated -scope:, -sha:, -milestone:none
            r_neg_scope = search_engine.execute_unified_search(store, "-scope:itrack_core/api.py")
            assert [it["number"] for it in r_neg_scope["items"]] == [i2["number"]]
            r_neg_sha = search_engine.execute_unified_search(store, "-sha:abcdef1")
            assert [it["number"] for it in r_neg_sha["items"]] == [i2["number"]]
            r_neg_ms_none = search_engine.execute_unified_search(store, "-milestone:none")
            assert [it["number"] for it in r_neg_ms_none["items"]] == [i1["number"]]

            # 3. assignee:none,alice matches BOTH unassigned AND alice
            r_asg = search_engine.execute_unified_search(store, "assignee:none,alice")
            assert {it["number"] for it in r_asg["items"]} == {i1["number"], i2["number"]}

            # 4. in:summary must NOT match issue number `#2` when `#2` isn't in summary
            r_in_sum = search_engine.execute_unified_search(store, f"in:summary #{i2['number']}")
            assert r_in_sum["items"] == []

            # 5. mode="hits" honors sort=number asc vs desc
            hits_asc = search_engine.execute_unified_search(store, "#1", mode="hits", sort="number", sort_order="asc")
            hits_desc = search_engine.execute_unified_search(store, "#1", mode="hits", sort="number", sort_order="desc")
            assert hits_asc["items"][0]["issue_number"] <= hits_asc["items"][-1]["issue_number"]
            assert hits_desc["items"][0]["issue_number"] >= hits_desc["items"][-1]["issue_number"]

            # 6. Snippet highlight for `#1` must NOT highlight `#1` inside `#10`
            snip, _hl, marked = search_engine._make_snippet("Compare #10 against #1 here", [(20, 22, "#1")])
            assert "[[#1]]0" not in marked
            assert "[[#1]]" in marked
        finally:
            store.close()

    def test_rest_api_400_validation_subissue_scopes_asset_delete_and_atomic_comment_status(
        self, tmp_path: Path
    ) -> None:
        ws = tmp_path / "ws"
        store = IssueStore(ws)
        app = create_app(ws)
        try:
            with TestClient(app) as client:
                repo_iss = store.ensure_repo_issue(actor="t")["issue"]
                parent = store.create_issue(summary="Parent", description="Parent desc", actor="t")

                # Previously 500 endpoints now cleanly return 400
                assert client.post(f"/api/issues/{parent['number']}/verifications", json={"command": "x", "exit_code": "nope"}).status_code == 400
                assert client.post("/api/remote/pull", json={"provider": "github", "repo": "a/b", "limit": "bad"}).status_code == 400
                assert client.post("/api/backups", json={"keep": "bad"}).status_code == 400
                assert client.post("/api/backups/prune", json={"keep": "bad"}).status_code == 400
                assert client.post("/api/hooks", json={"name": "h", "events": 123, "action": "command", "target": "echo"}).status_code == 400
                assert client.post("/api/git-sync", json={"repo_path": 123}).status_code == 400

                # Subissue forwards file_scopes
                r_sub = client.post(
                    f"/api/issues/{parent['number']}/subissues",
                    json={"summary": "Sub", "description": "Sub desc", "file_scopes": ["itrack_core/api.py"]},
                )
                assert r_sub.status_code == 201
                assert r_sub.json()["file_scopes"] == ["itrack_core/api.py"]

                # PATCH with explicit empty expected_updated_at returns 400
                assert client.patch(
                    f"/api/issues/{parent['number']}",
                    json={"summary": "X", "expected_updated_at": ""},
                ).status_code == 400

                # DELETE /api/assets/{id} reports truthful `deleted` boolean
                assert client.delete("/api/assets/nonexistent.png").json()["deleted"] is False
                asset = store.save_asset(b"\x89PNG\r\n\x1a\n1234", filename="a.png", mime_type="image/png")
                store.create_issue(
                    summary="Refs asset",
                    description=f'<p><img src="/api/assets/{asset["asset_id"]}" /></p>',
                    actor="t",
                )
                assert client.delete(f"/api/assets/{asset['asset_id']}").json()["deleted"] is False

                # Comment + invalid repo status transition must fail BEFORE adding comment
                r_repo_cmt = client.post(
                    f"/api/issues/{repo_iss['number']}/comments",
                    json={"body": "Should not persist", "status": "closed"},
                )
                assert r_repo_cmt.status_code == 400
                assert store.get_issue(repo_iss["number"])["comments"] == []
        finally:
            store.close()

    def test_mcp_sync_preserves_traceability_header_order_utf8_and_schema_parity(self, tmp_path: Path) -> None:
        store = IssueStore(tmp_path / "ws")
        try:
            iss = store.create_issue(summary="MCP test", description="Desc", actor="t")
            repo_iss = store.ensure_repo_issue(actor="t")["issue"]

            # Pre-validate repo status before persisting comment
            with pytest.raises(ValidationError):
                mcp_server._dispatch_tool(
                    store,
                    "itrack_add_comment",
                    {"issue_number": repo_iss["number"], "body": "Orphan?", "status": "closed"},
                )
            assert store.get_issue(repo_iss["number"])["comments"] == []

            # sync_comment with replace_latest preserves existing commit_sha/release_tag when omitted
            c1 = mcp_server._dispatch_tool(
                store,
                "itrack_sync_comment",
                {
                    "issue_number": iss["number"],
                    "body": "Initial sync",
                    "commit_sha": "deadbeef12345678",
                    "release_tag": "v2.5.0",
                },
            )
            c2 = mcp_server._dispatch_tool(
                store,
                "itrack_sync_comment",
                {
                    "issue_number": iss["number"],
                    "body": "Updated sync body only",
                    "replace_latest": True,
                },
            )
            assert c2["id"] == c1["id"]
            assert c2["commit_sha"] == "deadbeef12345678"
            assert c2["release_tag"] == "v2.5.0"

            # Content-Type before Content-Length + multi-byte UTF-8 via _TextToBinaryIn
            req_obj = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"note": "🚀 café 日本語"}}
            body_bytes = json.dumps(req_obj, ensure_ascii=False).encode("utf-8")
            wire = f"Content-Type: application/vscode-jsonrpc; charset=utf-8\r\nContent-Length: {len(body_bytes)}\r\n\r\n" + body_bytes.decode("utf-8")
            in_txt = io.StringIO(wire)
            out_txt = io.StringIO()
            rc = mcp_server.run_mcp_stdio_server(store, stdin=in_txt, stdout=out_txt)
            assert rc == 0
            assert "itrack_search" in out_txt.getvalue()

            # Schema parity check
            tools_by_name = {t["name"]: t for t in mcp_server.MCP_TOOLS_CATALOG}
            tui_views = tools_by_name["itrack_tui_snapshot"]["inputSchema"]["properties"]["view"]["enum"]
            assert "search" in tui_views and "inbox" in tui_views
            upd_props = tools_by_name["itrack_update_issue"]["inputSchema"]["properties"]
            assert {"set_labels", "add_labels", "remove_labels", "expected_updated_at"}.issubset(upd_props)
            assert "tags" in tools_by_name["itrack_list_comments"]["inputSchema"]["properties"]
        finally:
            store.close()


# ---------------------------------------------------------------------------
# Ticket #45: TUI, Server Lifecycle, CLI & Onboarding
# ---------------------------------------------------------------------------


class TestTicket45TuiServerCliAndOnboarding:
    def test_tui_four_crash_fixes_and_import_utf8_guard(self, tmp_path: Path) -> None:
        store = IssueStore(tmp_path / "ws")
        try:
            iss = store.create_issue(summary="TUI crash regression", description="Body", labels=["old"], actor="t")
            store.create_saved_view("multi-status", filters={"status": ["open", "in_progress"]}, actor="t")
            app = TuiController(store, initial_view="detail", issue_number=iss["number"], actor="tester")

            # 1. Detail edit (`e`) updating labels must use set_labels (no TypeError)
            app.handle_key("e")
            assert app.prompt is not None
            app.prompt.values = {
                "summary": "TUI edited",
                "description": "",
                "issue_type": "",
                "assignee": "",
                "milestone": "",
                "due_date": "",
                "labels": "alpha, beta",
            }
            finished = app.prompt
            app.prompt = None
            app._complete_prompt(finished)
            assert store.get_issue(iss["number"])["labels"] == ["alpha", "beta"]

            # 2. Search view invalid regex + toggle mode `m` must NOT raise KeyError
            app.switch_view("search")
            app.uni_search_query = "[unclosed"
            app.uni_search_regex = True
            app._refresh_unified_search()
            app.handle_key("m")
            lines = app.render_styled_lines(100, 30)
            assert lines

            # 3. Saved view CSV filter + press `f`/`P`/`t`/`s` must NOT raise ValueError
            app.switch_view("issues")
            app.status_filter = "open,in_progress"
            app.priority_filter = "high,critical"
            app.type_filter = "bug,task"
            for key in ("f", "P", "t"):
                app.handle_key(key)
            app.sort_by = "unknown_sort"
            app.handle_key("s")

            # 4. Non-UTF8 import file handled cleanly without crash
            bad_file = tmp_path / "bad.json"
            bad_file.write_bytes(b"\xff\xfe\xfd")
            app._start_prompt("import_workspace", [("path", "Path", "")])
            assert app.prompt is not None
            app.prompt.values = {"path": str(bad_file)}
            fin_imp = app.prompt
            app.prompt = None
            app._complete_prompt(fin_imp)
            assert "error" in app.status_level
        finally:
            store.close()

    def test_server_ctl_detects_recycled_pid_via_cmdline(self, tmp_path: Path) -> None:
        ws = tmp_path / "ws"
        ws.mkdir()
        paths = server_ctl.get_server_paths(ws)
        # Point pid_file & server.json at OUR OWN live pytest process while metadata says itrack-server.py
        my_pid = os.getpid()
        paths.pid_file.write_text(f"{my_pid}\n", encoding="utf-8")
        paths.meta_file.write_text(
            json.dumps(
                {
                    "pid": my_pid,
                    "host": "127.0.0.1",
                    "port": 18080,
                    "command": [sys.executable, "-B", "itrack-server.py"],
                }
            ),
            encoding="utf-8",
        )
        st = server_ctl.get_server_status(ws)
        assert st["running"] is False
        assert st["stale_cleaned"] is True
        assert not paths.pid_file.exists()

    def test_cli_verify_review_export_board_changelog_nan_comment_and_save_view(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        ws = tmp_path / "ws"
        rc = run_cli(["--data-dir", str(ws), "--init", "--json"])
        assert rc == 0
        capsys.readouterr()

        # Create parent & child
        assert run_cli(["--data-dir", str(ws), "create", "--summary", "Parent CLI", "--description", "P", "--json"]) == 0
        p_num = json.loads(capsys.readouterr().out)["number"]
        assert run_cli(["--data-dir", str(ws), "create", "--summary", "Child CLI", "--description", "C", "--parent", str(p_num), "--json"]) == 0
        c_num = json.loads(capsys.readouterr().out)["number"]

        # verify run records git commit_sha when run inside this git repo
        rc_v = run_cli(["--data-dir", str(ws), "verify", "run", str(c_num), "--cmd", f"{sys.executable} -c 'print(1)'", "--json"])
        assert rc_v == 0
        v_rec = json.loads(capsys.readouterr().out)
        assert v_rec["commit_sha"] is not None and len(v_rec["commit_sha"]) >= 7

        # review request & status exposes reviewed_by / review_requested_by / review_updated_by
        assert run_cli(["--data-dir", str(ws), "--actor", "alice", "review", "request", str(c_num), "--note", "Check", "--json"]) == 0
        capsys.readouterr()
        assert run_cli(["--data-dir", str(ws), "review", "status", str(c_num), "--json"]) == 0
        rev_st = json.loads(capsys.readouterr().out)
        assert rev_st["review_updated_by"] == "alice"

        # board --parent filters cleanly
        assert run_cli(["--data-dir", str(ws), "board", "--parent", str(p_num), "--json"]) == 0
        brd = json.loads(capsys.readouterr().out)
        assert brd["total"] == 1

        # changelog --output whitespace-only rejected cleanly
        rc_cl = run_cli(["--data-dir", str(ws), "changelog", "--output", "   ", "--json"])
        assert rc_cl != 0
        capsys.readouterr()

        # NaN timeout / poll-interval rejected cleanly
        rc_nan1 = run_cli(["--data-dir", str(ws), "verify", "run", str(c_num), "--cmd", "echo ok", "--timeout", "nan", "--json"])
        assert rc_nan1 != 0
        capsys.readouterr()
        rc_nan2 = run_cli(["--data-dir", str(ws), "events", "--follow", "--poll-interval", "nan", "--json"])
        assert rc_nan2 != 0
        capsys.readouterr()

        # comment edit metadata-only (--tag) on a secret-containing comment does NOT fail secret guard
        fake_ghp = "ghp_" + "B" * 36
        assert run_cli(["--data-dir", str(ws), "comment", "add", str(c_num), "--body", f"Token {fake_ghp}", "--allow-secrets", "--json"]) == 0
        cmt_id = json.loads(capsys.readouterr().out)["id"]
        assert run_cli(["--data-dir", str(ws), "comment", "edit", str(c_num), str(cmt_id), "--tag", "caveat", "--json"]) == 0
        edited_cmt = json.loads(capsys.readouterr().out)
        assert edited_cmt["tags"] == ["caveat"]

        # comment sync --replace-latest --tag without --body updates latest sync-point cleanly
        assert run_cli(["--data-dir", str(ws), "comment", "sync", str(c_num), "--body", "Handoff v1", "--json"]) == 0
        sc1 = json.loads(capsys.readouterr().out)
        assert run_cli(["--data-dir", str(ws), "comment", "sync", str(c_num), "--replace-latest", "--tag", "decision", "--json"]) == 0
        sc2 = json.loads(capsys.readouterr().out)
        assert sc2["id"] == sc1["id"]
        assert "decision" in sc2["tags"]

        # search --save-view preserves assignee/milestone/ready_only/parent
        assert run_cli(
            [
                "--data-dir",
                str(ws),
                "search",
                "Child",
                "--parent",
                str(p_num),
                "--ready",
                "--save-view",
                "saved-child-view",
                "--json",
            ]
        ) == 0
        sv_out = json.loads(capsys.readouterr().out)
        assert sv_out["saved_view"]["filters"]["ready_only"] is True
        assert sv_out["saved_view"]["filters"]["parent_number"] == p_num

    def test_onboarding_inline_marker_prose_safety_empty_mdc_and_invalid_utf8(self, tmp_path: Path) -> None:
        repo = tmp_path / "host-repo"
        repo.mkdir()
        prose_file = repo / "AGENTS.md"
        prose_content = (
            "# Team Guide\n\n"
            f"Do not manually edit lines between `{onboarding.ONBOARD_BEGIN_MARKER}` and `{onboarding.ONBOARD_END_MARKER}`.\n"
        )
        prose_file.write_text(prose_content, encoding="utf-8")

        onboarding.install_repo_onboarding(repo_path=repo, files=["AGENTS.md"])
        after_install = prose_file.read_text(encoding="utf-8")
        assert "Do not manually edit lines between" in after_install
        assert after_install.count(onboarding.ONBOARD_BEGIN_MARKER) == 2

        onboarding.remove_repo_onboarding(repo_path=repo, files=["AGENTS.md"])
        after_remove = prose_file.read_text(encoding="utf-8")
        assert "Do not manually edit lines between" in after_remove

        # Empty existing .mdc file receives Cursor YAML frontmatter on install
        mdc_file = repo / ".cursor" / "rules" / "itrack.mdc"
        mdc_file.parent.mkdir(parents=True)
        mdc_file.write_text("", encoding="utf-8")
        onboarding.install_repo_onboarding(repo_path=repo, files=[".cursor/rules/itrack.mdc"])
        mdc_text = mdc_file.read_text(encoding="utf-8")
        assert "alwaysApply: true" in mdc_text

        # Non-UTF8 file raises ValidationError cleanly
        bad_md = repo / "BAD.md"
        bad_md.write_bytes(b"\xff\xfe\x00\x80")
        with pytest.raises(ValidationError):
            onboarding.install_repo_onboarding(repo_path=repo, files=["BAD.md"])
