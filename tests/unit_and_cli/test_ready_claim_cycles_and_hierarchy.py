"""Spec-anchored unit, integration, concurrency, and parity tests for ready queue, atomic claiming, cycles, hierarchy, milestones, and export/import."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from itrack_core import (  # noqa: E402
    ConflictError,
    IssueStore,
    NotFoundError,
    ValidationError,
    export_issues,
    import_issues_json,
)
from tests.unit_and_cli.conftest import CLIRunner, ITRACK_CLI, PYTHON_BIN  # noqa: E402


class TestDependencyCycleDetection:
    """Verify cycle rejection on `blocks` and `blocked_by` across Store, CLI, and REST API."""

    def test_self_two_node_three_node_and_mixed_cycles_rejected(
        self, store: IssueStore, api_client: TestClient, cli_runner: CLIRunner
    ) -> None:
        i1 = store.create_issue("Issue 1", "<p>One</p>")
        i2 = store.create_issue("Issue 2", "<p>Two</p>")
        i3 = store.create_issue("Issue 3", "<p>Three</p>")

        # Self-link rejected
        with pytest.raises(ConflictError):
            store.add_relationship(i1["number"], "blocks", i1["number"])

        # 1 -> 2 -> 3 chain
        rel12 = store.add_relationship(i1["number"], "blocks", i2["number"])
        store.add_relationship(i3["number"], "blocked_by", i2["number"])

        # Direct 2-node cycle via store (2 blocks 1 or 1 blocked_by 2)
        with pytest.raises(ConflictError) as exc2:
            store.add_relationship(i2["number"], "blocks", i1["number"])
        assert exc2.value.code == "dependency_cycle"

        # Transitive 3-node cycle via CLI (3 blocks 1 and 1 blocked_by 3)
        cli_cyc1 = cli_runner.run("link", "add", "3", "blocks", "1", "--json")
        assert cli_cyc1.returncode == 1
        assert cli_cyc1.json()["error"] == "dependency_cycle"

        cli_cyc2 = cli_runner.run("link", "add", "1", "blocked_by", "3", "--json")
        assert cli_cyc2.returncode == 1
        assert cli_cyc2.json()["error"] == "dependency_cycle"

        # Transitive 3-node cycle via REST API returns 409
        resp = api_client.post(
            f"/api/issues/{i3['number']}/relationships",
            json={"relation_type": "blocks", "target_number": i1["number"]},
        )
        assert resp.status_code == 409
        assert resp.json()["error"] == "dependency_cycle"

        # Non-blocking relationships allow bidirectional/parallel links without cycle error
        store.add_relationship(i1["number"], "relates_to", i3["number"])
        store.add_relationship(i3["number"], "duplicates", i1["number"])

        # Removing blocking edge breaks chain so reverse link succeeds
        store.remove_relationship(i1["number"], rel12["id"])
        rev = store.add_relationship(i2["number"], "blocks", i1["number"])
        assert rev["relation_type"] == "blocks"


class TestReadyQueueOrderingAndUnblocking:
    """Verify dependency-aware Ready Queue filtering, fan-out ordering, and dynamic unblocking."""

    def test_ready_queue_excludes_blocked_non_open_archived_and_orders_by_priority_and_fanout(
        self, store: IssueStore, api_client: TestClient, cli_runner: CLIRunner
    ) -> None:
        # #1: high, blocks 2 downstream (#4, #5) -> fan-out 2
        i1 = store.create_issue("High fanout blocker", "<p>Blocks two</p>", priority="high", milestone="M1", labels=["core"])
        # #2: high, blocks 0 downstream -> fan-out 0
        i2 = store.create_issue("High standalone", "<p>Blocks none</p>", priority="high", milestone="M1", labels=["core"])
        # #3: critical, unblocked -> top priority
        i3 = store.create_issue("Critical ready", "<p>Top</p>", priority="critical", issue_type="bug", milestone="M1")
        # #4: critical, blocked by #1 -> NOT ready
        i4 = store.create_issue("Critical blocked", "<p>Blocked</p>", priority="critical", milestone="M1")
        # #5: medium, blocked by #1 -> NOT ready
        i5 = store.create_issue("Medium blocked", "<p>Blocked</p>", priority="medium", milestone="M1")
        # #6: low, in_progress -> NOT ready
        i6 = store.create_issue("In progress", "<p>Working</p>", priority="low", status="in_progress")
        # #7: critical, archived -> NOT ready
        i7 = store.create_issue("Archived critical", "<p>Old</p>", priority="critical")
        store.archive_issue(i7["number"])

        store.add_relationship(i1["number"], "blocks", i4["number"])
        store.add_relationship(i5["number"], "blocked_by", i1["number"])

        # Store ready queue ordering: #3 (critical), #1 (high, fan-out 2), #2 (high, fan-out 0)
        ready_store = store.list_ready_issues(per_page=20)
        assert [it["number"] for it in ready_store["items"]] == [i3["number"], i1["number"], i2["number"]]
        assert all(it["is_ready"] is True for it in ready_store["items"])

        # CLI `next` orders by priority + fan-out; `list --ready` filters ready issues with default number asc sort
        cli_next = cli_runner.run_json("next")
        cli_list_ready = cli_runner.run_json("list", "--ready")
        assert [it["number"] for it in cli_next["items"]] == [i3["number"], i1["number"], i2["number"]]
        assert [it["number"] for it in cli_list_ready["items"]] == [i1["number"], i2["number"], i3["number"]]

        # REST GET /api/issues/ready and GET /api/issues?ready_only=true parity
        api_ready = api_client.get("/api/issues/ready").json()
        api_list_ready = api_client.get("/api/issues", params={"ready_only": "true"}).json()
        assert [it["number"] for it in api_ready["items"]] == [i3["number"], i1["number"], i2["number"]]
        assert [it["number"] for it in api_list_ready["items"]] == [i1["number"], i2["number"], i3["number"]]

        # Blocked issue reports is_ready=False on detail
        assert store.get_issue(i4["number"])["is_ready"] is False
        assert api_client.get(f"/api/issues/{i4['number']}").json()["is_ready"] is False

        # Filter parity on ready queue
        filtered_cli = cli_runner.run_json("next", "--priority", "high", "--label", "core", "--milestone", "M1", "--limit", "1")
        filtered_api = api_client.get(
            "/api/issues/ready",
            params={"priority": "high", "label": "core", "milestone": "M1", "limit": 1},
        ).json()
        assert [it["number"] for it in filtered_cli["items"]] == [i1["number"]]
        assert [it["number"] for it in filtered_api["items"]] == [i1["number"]]

        # Dynamic unblocking: resolving #1 unlocks #4 (critical) and #5 (medium)
        store.update_issue(i1["number"], status="resolved")
        unblocked_nums = [it["number"] for it in store.list_ready_issues(per_page=20)["items"]]
        assert unblocked_nums == [i3["number"], i4["number"], i2["number"], i5["number"]]

        # Reopening #1 re-blocks #4 and #5
        store.update_issue(i1["number"], status="in_progress")
        reblocked_nums = [it["number"] for it in store.list_ready_issues(per_page=20)["items"]]
        assert reblocked_nums == [i3["number"], i2["number"]]


class TestAtomicClaimingAndConcurrency:
    """Verify atomic issue claiming semantics and collision-free thread/process races."""

    def test_claim_and_claim_next_validation_and_conflicts(
        self, store: IssueStore, api_client: TestClient, cli_runner: CLIRunner
    ) -> None:
        i1 = store.create_issue("Blocker", "<p>Blocks #2</p>", priority="medium")
        i2 = store.create_issue("Blocked high", "<p>Waiting</p>", priority="critical")
        i3 = store.create_issue("Ready bug", "<p>Fix me</p>", priority="high", issue_type="bug", milestone="v1")
        store.add_relationship(i1["number"], "blocks", i2["number"])

        # Claiming blocked issue without force fails with issue_blocked (409 / exit 1)
        with pytest.raises(ConflictError) as exc_blk:
            store.claim_issue(i2["number"], actor="agent-a")
        assert exc_blk.value.code == "issue_blocked"

        cli_blk = cli_runner.run("--actor", "agent-a", "claim", str(i2["number"]), "--json")
        assert cli_blk.returncode == 1
        assert cli_blk.json()["error"] == "issue_blocked"

        resp_blk = api_client.post(f"/api/issues/{i2['number']}/claim", json={"actor": "agent-a"})
        assert resp_blk.status_code == 409
        assert resp_blk.json()["error"] == "issue_blocked"

        # Claiming next skips blocked #2 and claims #3 (highest ready)
        claimed3 = cli_runner.run_json("--actor", "agent-alpha", "claim", "--next", "--type", "bug", "--milestone", "v1")
        assert claimed3["number"] == i3["number"]
        assert claimed3["status"] == "in_progress"
        assert claimed3["assignee"] == "agent-alpha"
        assert claimed3["claimed_by"] == "agent-alpha"
        assert claimed3["claimed_at"] is not None
        assert claimed3["closed_at"] is None
        assert any(ev["event_type"] == "issue_claimed" for ev in claimed3["activity"])

        # Double-claiming #3 fails with already_claimed (409 / exit 1)
        resp_dup = api_client.post(f"/api/issues/{i3['number']}/claim", json={"actor": "agent-beta"})
        assert resp_dup.status_code == 409
        assert resp_dup.json()["error"] == "already_claimed"

        # Force claim on blocked #2 succeeds via REST API
        forced = api_client.post(f"/api/issues/{i2['number']}/claim", json={"actor": "agent-beta", "force": True})
        assert forced.status_code == 200
        assert forced.json()["claimed_by"] == "agent-beta"
        assert forced.json()["status"] == "in_progress"

        # Claiming #1 via claim-next REST endpoint leaves zero ready issues
        claimed1 = api_client.post("/api/issues/claim-next", json={"actor": "agent-gamma"})
        assert claimed1.status_code == 200
        assert claimed1.json()["number"] == i1["number"]

        none_left = api_client.post("/api/issues/claim-next", json={"actor": "agent-delta"})
        assert none_left.status_code == 404
        assert none_left.json()["error"] == "no_ready_issues"

        cli_none = cli_runner.run("claim", "--next", "--json")
        assert cli_none.returncode == 2
        assert cli_none.json()["error"] == "no_ready_issues"

        # CLI validation errors
        assert cli_runner.run("claim", "--json").returncode == 1
        assert cli_runner.run("claim", "1", "--next", "--json").returncode == 1
        assert cli_runner.run("claim", "--next", "--force", "--json").returncode == 1

    def test_concurrent_thread_claim_single_and_claim_next_races(self, data_dir: Path) -> None:
        # 1) 6 threads race to claim 1 open issue -> exactly 1 winner
        setup = IssueStore(data_dir)
        try:
            target = setup.create_issue("Contested ticket", "<p>Single winner</p>")
        finally:
            setup.close()

        barrier1 = threading.Barrier(6)

        def _worker_single(idx: int) -> tuple[str, Any]:
            s = IssueStore(data_dir)
            try:
                barrier1.wait(timeout=5)
                res = s.claim_issue(target["number"], actor=f"thread-agent-{idx}")
                return ("ok", res["claimed_by"])
            except ConflictError as exc:
                return ("conflict", exc.code)
            finally:
                s.close()

        with ThreadPoolExecutor(max_workers=6) as pool:
            outcomes = list(pool.map(_worker_single, range(6)))

        winners = [val for kind, val in outcomes if kind == "ok"]
        conflicts = [val for kind, val in outcomes if kind == "conflict"]
        assert len(winners) == 1
        assert len(conflicts) == 5
        assert all(c == "already_claimed" for c in conflicts)

        # 2) 6 threads race claim_next_issue across 4 ready tickets -> 4 distinct claims, 2 NotFoundError
        setup2 = IssueStore(data_dir)
        try:
            ready_ids = [
                setup2.create_issue(f"Ready #{k}", "<p>Work</p>")["number"]
                for k in range(4)
            ]
        finally:
            setup2.close()

        barrier2 = threading.Barrier(6)

        def _worker_next(idx: int) -> tuple[str, Any]:
            s = IssueStore(data_dir)
            try:
                barrier2.wait(timeout=5)
                res = s.claim_next_issue(actor=f"pool-agent-{idx}")
                return ("ok", res["number"])
            except NotFoundError as exc:
                return ("empty", exc.code)
            finally:
                s.close()

        with ThreadPoolExecutor(max_workers=6) as pool:
            next_outcomes = list(pool.map(_worker_next, range(6)))

        claimed_nums = [val for kind, val in next_outcomes if kind == "ok"]
        empty_errs = [val for kind, val in next_outcomes if kind == "empty"]
        assert sorted(claimed_nums) == sorted(ready_ids)
        assert len(set(claimed_nums)) == 4
        assert len(empty_errs) == 2
        assert all(c == "no_ready_issues" for c in empty_errs)

    def test_concurrent_subprocess_cli_claim_races(self, tmp_path: Path) -> None:
        ws = tmp_path / "proc_race_ws"
        cli = CLIRunner(ws)
        cli.run_json("--init")
        t1 = cli.run_json("create", "--summary", "Process contested", "--description", "<p>Body</p>")

        def _spawn_claim(args: list[str]) -> subprocess.Popen[str]:
            env = os.environ.copy()
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            env["ITRACK_DATA_DIR"] = str(ws)
            return subprocess.Popen(
                [PYTHON_BIN, "-B", str(ITRACK_CLI), *args],
                cwd=str(REPO_ROOT),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )

        # Race 4 subprocesses on single issue
        procs = [
            _spawn_claim(["--actor", f"proc-{i}", "claim", str(t1["number"]), "--json"])
            for i in range(4)
        ]
        results = [(p.wait(timeout=20), *p.communicate(timeout=5)) for p in procs]
        oks = [json.loads(out) for rc, out, _ in results if rc == 0]
        errs = [json.loads(out) for rc, out, _ in results if rc == 1]
        assert len(oks) == 1
        assert len(errs) == 3
        assert all(e["error"] == "already_claimed" for e in errs)

        # Race 4 subprocesses with `claim --next` on 2 ready issues
        r_a = cli.run_json("create", "--summary", "Next A", "--description", "<p>A</p>")["number"]
        r_b = cli.run_json("create", "--summary", "Next B", "--description", "<p>B</p>")["number"]
        next_procs = [
            _spawn_claim(["--actor", f"next-proc-{i}", "claim", "--next", "--json"])
            for i in range(4)
        ]
        next_res = [(p.wait(timeout=20), *p.communicate(timeout=5)) for p in next_procs]
        claimed = [json.loads(out)["number"] for rc, out, _ in next_res if rc == 0]
        misses = [json.loads(out)["error"] for rc, out, _ in next_res if rc == 2]
        assert sorted(claimed) == sorted([r_a, r_b])
        assert misses == ["no_ready_issues", "no_ready_issues"]


class TestParentSubissuesMilestonesAndPortability:
    """Verify parent/sub-issue hierarchy cycles, milestone rollups, legacy migrations, and export/import."""

    def test_parent_subissues_cycle_rejection_progress_and_parent_deletion(
        self, store: IssueStore, api_client: TestClient, cli_runner: CLIRunner
    ) -> None:
        epic = cli_runner.run_json("create", "--summary", "Epic", "--description", "<p>Parent</p>")
        child1 = cli_runner.run_json(
            "subissue", "add", str(epic["number"]), "--summary", "Child 1", "--description", "<p>C1</p>"
        )
        child2 = api_client.post(
            f"/api/issues/{epic['number']}/subissues",
            json={"summary": "Child 2", "description": "<p>C2</p>", "status": "resolved"},
        ).json()
        grandchild = store.create_issue("Grandchild", "<p>GC</p>", parent_number=child1["number"])

        assert child1["parent_number"] == epic["number"]
        assert grandchild["parent_number"] == child1["number"]

        # Self-parent rejected
        with pytest.raises(ConflictError) as exc_self:
            store.update_issue(epic["number"], parent_number=epic["number"])
        assert exc_self.value.code == "hierarchy_cycle"

        # Multi-hop cycle (epic -> child1 -> grandchild, setting epic.parent = grandchild) rejected
        with pytest.raises(ConflictError) as exc_cyc:
            store.update_issue(epic["number"], parent_number=grandchild["number"])
        assert exc_cyc.value.code == "hierarchy_cycle"

        resp_cyc = api_client.patch(f"/api/issues/{epic['number']}", json={"parent_number": grandchild["number"]})
        assert resp_cyc.status_code == 409
        assert resp_cyc.json()["error"] == "hierarchy_cycle"

        cli_cyc = cli_runner.run("edit", str(epic["number"]), "--parent", str(grandchild["number"]), "--json")
        assert cli_cyc.returncode == 1
        assert cli_cyc.json()["error"] == "hierarchy_cycle"

        # Missing parent rejected with NotFoundError (404 / exit 2)
        assert api_client.patch(f"/api/issues/{epic['number']}", json={"parent_number": 9999}).status_code == 404
        assert cli_runner.run("create", "--summary", "Bad", "--description", "<p>X</p>", "--parent", "9999", "--json").returncode == 2

        # Rollup progress & filtering by --parent
        sub_cli = cli_runner.run_json("subissue", "list", str(epic["number"]))
        sub_api = api_client.get(f"/api/issues/{epic['number']}/subissues").json()
        assert sub_cli == sub_api
        assert sub_cli["progress"]["total"] == 2
        assert sub_cli["progress"]["done"] == 1
        assert sub_cli["progress"]["pct"] == 50.0

        list_by_parent_cli = cli_runner.run_json("list", "--parent", str(epic["number"]))
        list_by_parent_api = api_client.get("/api/issues", params={"parent_number": str(epic["number"])}).json()
        assert [i["number"] for i in list_by_parent_cli["items"]] == [child1["number"], child2["number"]]
        assert [i["number"] for i in list_by_parent_api["items"]] == [child1["number"], child2["number"]]

        # Clear parent via CLI and API
        cli_runner.run_json("edit", str(grandchild["number"]), "--clear-parent")
        assert store.get_issue(grandchild["number"])["parent_number"] is None
        api_client.patch(f"/api/issues/{grandchild['number']}", json={"parent_number": child1["number"]})
        assert store.get_issue(grandchild["number"])["parent_number"] == child1["number"]
        api_client.patch(f"/api/issues/{grandchild['number']}", json={"clear_parent": True})
        assert store.get_issue(grandchild["number"])["parent_number"] is None

        # Deleting parent clears parent_number on children cleanly
        store.delete_issue(epic["number"])
        assert store.get_issue(child1["number"])["parent_number"] is None
        assert store.get_issue(child2["number"])["parent_number"] is None

    def test_milestone_rollups_cli_and_api_parity(
        self, store: IssueStore, api_client: TestClient, cli_runner: CLIRunner
    ) -> None:
        m1_open = store.create_issue(
            "M1 open", "<p>A</p>", milestone="v2.0", checklist=["Check 1", "Check 2"]
        )
        store.toggle_checklist_item(m1_open["number"], m1_open["checklist"][0]["id"])
        store.create_issue("M1 closed", "<p>B</p>", milestone="v2.0", status="closed")
        m1_arch = store.create_issue("M1 archived", "<p>C</p>", milestone="v2.0", status="resolved")
        store.archive_issue(m1_arch["number"])
        store.create_issue("M2 blocked", "<p>D</p>", milestone="v3.0", status="blocked")

        cli_ms = cli_runner.run_json("milestone", "list")
        api_ms = api_client.get("/api/milestones").json()
        assert cli_ms == api_ms
        by_name = {m["milestone"]: m for m in cli_ms["milestones"]}
        assert by_name["v2.0"]["total"] == 2
        assert by_name["v2.0"]["open"] == 1
        assert by_name["v2.0"]["closed"] == 1
        assert by_name["v2.0"]["ready"] == 1
        assert by_name["v2.0"]["completed_issues"] == 1
        assert by_name["v2.0"]["completion_pct"] == 50.0
        assert by_name["v2.0"]["checklist_total"] == 2
        assert by_name["v2.0"]["checklist_done"] == 1
        assert by_name["v2.0"]["checklist_completion_pct"] == 50.0

        cli_inc = cli_runner.run_json("milestone", "list", "--include-archived")
        api_inc = api_client.get("/api/milestones", params={"include_archived": "true"}).json()
        assert cli_inc == api_inc
        by_name_inc = {m["milestone"]: m for m in cli_inc["milestones"]}
        assert by_name_inc["v2.0"]["total"] == 3
        assert by_name_inc["v2.0"]["completed_issues"] == 2

    def test_legacy_sqlite_auto_migration_and_full_json_roundtrip_portability(
        self, tmp_path: Path
    ) -> None:
        # 1) Legacy pre-v1.1.4 schema auto-migration
        legacy_dir = tmp_path / "legacy_ws"
        legacy_dir.mkdir(parents=True, exist_ok=True)
        (legacy_dir / ".itrack-marker.json").write_text(
            json.dumps(
                {
                    "app": "itrack",
                    "marker": "itrack-data-dir",
                    "schema_version": 1,
                    "workspace_id": "legacy-test-ws",
                    "created_at": "2026-01-01T00:00:00.000000Z",
                }
            ),
            encoding="utf-8",
        )
        conn = sqlite3.connect(legacy_dir / "itrack.db")
        try:
            conn.executescript(
                """
                CREATE TABLE itrack_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                INSERT INTO itrack_meta (key, value) VALUES ('app', 'itrack'), ('workspace_id', 'legacy-test-ws');
                CREATE TABLE counters (name TEXT PRIMARY KEY, value INTEGER NOT NULL);
                INSERT INTO counters (name, value) VALUES ('issue_number', 1);
                CREATE TABLE issues (
                    number INTEGER PRIMARY KEY,
                    summary TEXT NOT NULL,
                    description TEXT NOT NULL,
                    description_text TEXT NOT NULL,
                    description_images_json TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'open',
                    priority TEXT NOT NULL DEFAULT 'medium',
                    issue_type TEXT NOT NULL DEFAULT 'task',
                    assignee TEXT,
                    reporter TEXT,
                    milestone TEXT,
                    due_date TEXT,
                    archived INTEGER NOT NULL DEFAULT 0,
                    cloned_from INTEGER,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    closed_at TEXT
                );
                INSERT INTO issues (
                    number, summary, description, description_text, status, priority, issue_type,
                    created_at, updated_at
                ) VALUES (
                    1, 'Legacy issue', '<p>Legacy body</p>', 'Legacy body', 'open', 'medium', 'task',
                    '2026-01-01T00:00:00.000000Z', '2026-01-01T00:00:00.000000Z'
                );
                """
            )
            conn.commit()
        finally:
            conn.close()

        migrated = IssueStore(legacy_dir)
        try:
            cols = {
                r["name"]
                for r in migrated._conn.execute("PRAGMA table_info(issues);").fetchall()
            }
            assert {"parent_number", "claimed_by", "claimed_at"}.issubset(cols)
            tables = {
                r["name"]
                for r in migrated._conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table';"
                ).fetchall()
            }
            assert {"issue_checklists", "issue_commits", "saved_views", "workspace_events"}.issubset(tables)
            legacy_iss = migrated.get_issue(1)
            assert legacy_iss["summary"] == "Legacy issue"
            assert legacy_iss["parent_number"] is None
            assert legacy_iss["claimed_by"] is None
            migrated.add_checklist_item(1, "Post-migration check")
            assert len(migrated.list_checklist(1)) == 1
        finally:
            migrated.close()

        # 2) Full JSON export/import round-trip (descending order so child precedes parent)
        src_dir = tmp_path / "src_export_ws"
        src_cli = CLIRunner(src_dir)
        src_cli.run_json("--init")
        parent = src_cli.run_json(
            "create",
            "--summary",
            "Parent Epic",
            "--description",
            "<p>Parent</p>",
            "--checklist",
            "Item A",
            "--checklist",
            "Item B",
        )
        src_cli.run_json("check", str(parent["number"]), str(parent["checklist"][0]["id"]))
        claimed_parent = src_cli.run_json("--actor", "agent-rt", "claim", str(parent["number"]))
        child = src_cli.run_json(
            "subissue", "add", str(parent["number"]), "--summary", "Child Task", "--description", "<p>Child</p>"
        )
        src_cli.run_json(
            "commit", "link", str(child["number"]), "deadbeef1234", "--subject", "Wire child", "--kind", "fixes"
        )
        src_cli.run_json("view", "create", "ready-open", "--ready", "--view-mode", "board", "--group-by", "priority")

        # Export descending so Child (#2) comes before Parent (#1)
        desc_bundle = src_cli.run_ok("export", "--format", "json", "--sort-by", "number", "--sort-order", "desc").stdout
        parsed_bundle = json.loads(desc_bundle)
        assert [i["number"] for i in parsed_bundle["issues"]] == [2, 1]
        assert len(parsed_bundle["saved_views"]) == 1

        dest_dir = tmp_path / "dest_import_ws"
        dest_cli = CLIRunner(dest_dir)
        dest_cli.run_json("--init")
        # Seed a dummy issue so imported numbers shift (+1 offset)
        dest_cli.run_json("create", "--summary", "Preexisting", "--description", "<p>Zero</p>")
        imp_res = dest_cli.run_json("import", "--stdin", stdin_text=desc_bundle)
        assert imp_res["imported_count"] == 2
        # Child became #2, Parent became #3
        imp_child = dest_cli.run_json("show", "2")
        imp_parent = dest_cli.run_json("show", "3")
        assert imp_child["parent_number"] == 3
        assert len(imp_child["commits"]) == 1
        assert imp_child["commits"][0]["short_sha"] == "deadbee"
        assert imp_child["commits"][0]["link_kind"] == "fixes"
        assert imp_parent["claimed_by"] == "agent-rt"
        assert imp_parent["claimed_at"] == claimed_parent["claimed_at"]
        assert [c["title"] for c in imp_parent["checklist"]] == ["Item A", "Item B"]
        assert [c["completed"] for c in imp_parent["checklist"]] == [True, False]
        views = dest_cli.run_json("view", "list")["views"]
        assert [v["name"] for v in views] == ["ready-open"]
        assert views[0]["view_mode"] == "board"
        assert views[0]["group_by"] == "priority"
        assert views[0]["filters"].get("ready_only") is True

        # Also verify REST /api/export + /api/import round-trip on clean store
        rest_dir = tmp_path / "rest_rt_ws"
        from itrack_core.api import create_app

        with TestClient(create_app(rest_dir)) as client:
            r_imp = client.post("/api/import", json=parsed_bundle)
            assert r_imp.status_code == 201
            assert r_imp.json()["imported_count"] == 2
            r_exp = client.get("/api/export", params={"format": "json"})
            assert r_exp.status_code == 200
            assert r_exp.json()["count"] == 2
            assert len(r_exp.json()["saved_views"]) == 1
