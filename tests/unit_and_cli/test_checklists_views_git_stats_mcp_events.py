"""Spec-anchored tests for checklists, board/graph, saved views, git-sync/hooks, stats, MCP stdio, SSE events, cross-platform fallbacks, and universal egg packaging."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import itrack_core.server_ctl as server_ctl  # noqa: E402
from itrack_core import (  # noqa: E402
    MCP_TOOLS_CATALOG,
    VERSION,
    IssueStore,
    compute_workspace_stats,
    get_git_hook_status,
    get_mcp_tools_manifest,
    inspect_git_commit,
    install_git_hook,
    parse_issue_refs,
    remove_git_hook,
    scan_git_commits,
)
from scripts.build_release import build_compiled_egg  # noqa: E402
from tests.unit_and_cli.conftest import CLIRunner, ITRACK_CLI, PYTHON_BIN  # noqa: E402

SERVER_ENTRY = REPO_ROOT / "itrack-server.py"


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class TestChecklistsBoardGraphAndViews:
    """Verify checklists, Kanban board, dependency DAG, and saved views across CLI & REST."""

    def test_checklist_crud_shorthand_and_validation_parity(
        self, api_client: TestClient, cli_runner: CLIRunner
    ) -> None:
        issue = cli_runner.run_json(
            "create",
            "--summary",
            "Checklist host",
            "--description",
            "<p>Check items</p>",
            "--checklist",
            "Alpha",
            "--checklist",
            "Beta",
        )
        n = issue["number"]
        assert [c["title"] for c in issue["checklist"]] == ["Alpha", "Beta"]
        assert issue["checklist_progress"] == {"done": 0, "total": 2, "pct": 0.0}

        # Add pre-checked via CLI & check/uncheck/toggle/edit/remove
        c3 = cli_runner.run_json("checklist", "add", str(n), "Gamma", "--checked")
        assert c3["completed"] is True
        c1_id = issue["checklist"][0]["id"]
        c2_id = issue["checklist"][1]["id"]

        # Shorthand `check` and `--uncheck`
        chk = cli_runner.run_json("check", str(n), str(c1_id))
        assert chk["completed"] is True
        unchk = cli_runner.run_json("check", str(n), str(c1_id), "--uncheck")
        assert unchk["completed"] is False

        # CLI `checklist check|uncheck|toggle|edit`
        assert cli_runner.run_json("checklist", "check", str(n), str(c1_id))["completed"] is True
        assert cli_runner.run_json("checklist", "uncheck", str(n), str(c1_id))["completed"] is False
        assert cli_runner.run_json("checklist", "toggle", str(n), str(c2_id))["completed"] is True

        edited = cli_runner.run_json(
            "checklist", "edit", str(n), str(c1_id), "--title", "Alpha Revised", "--checked", "--position", "1"
        )
        assert edited["title"] == "Alpha Revised"
        assert edited["completed"] is True

        # REST API parity
        api_list = api_client.get(f"/api/issues/{n}/checklist")
        assert api_list.status_code == 200
        cli_list = cli_runner.run_json("checklist", "list", str(n))
        assert api_list.json() == cli_list
        assert cli_list["progress"] == {"done": 3, "total": 3, "pct": 100.0}

        api_add = api_client.post(f"/api/issues/{n}/checklist", json={"title": "Delta"})
        assert api_add.status_code == 201
        d_id = api_add.json()["id"]
        assert api_client.post(f"/api/issues/{n}/checklist/{d_id}/toggle").json()["completed"] is True
        assert api_client.patch(f"/api/issues/{n}/checklist/{d_id}", json={"completed": False}).json()["completed"] is False
        del_resp = api_client.delete(f"/api/issues/{n}/checklist/{d_id}")
        assert del_resp.status_code == 200
        assert del_resp.json()["deleted"] is True

        cli_runner.run_json("checklist", "remove", str(n), str(c3["id"]), "--yes")
        assert len(cli_runner.run_json("checklist", "list", str(n))["checklist"]) == 2

        # Validation & NotFound checks
        assert cli_runner.run("checklist", "add", str(n), "   ", "--json").returncode == 1
        assert cli_runner.run("checklist", "edit", str(n), str(c1_id), "--checked", "--unchecked", "--json").returncode == 1
        assert api_client.post(f"/api/issues/{n}/checklist", json={"title": "line1\nline2"}).status_code == 400
        assert api_client.delete(f"/api/issues/{n}/checklist/99999").status_code == 404

    def test_board_swimlanes_and_dependency_graph_cli_and_api_parity(
        self, store: IssueStore, api_client: TestClient, cli_runner: CLIRunner
    ) -> None:
        i1 = store.create_issue("Upstream", "<p>U</p>", priority="high", milestone="M1", assignee="alice")
        i2 = store.create_issue("Middle", "<p>M</p>", priority="medium", milestone="M1", assignee="bob", status="blocked")
        i3 = store.create_issue("Downstream", "<p>D</p>", priority="low", milestone="M2", status="closed")
        i4 = store.create_issue("Isolated", "<p>I</p>", priority="low", status="in_progress")
        store.add_relationship(i1["number"], "blocks", i2["number"])
        store.add_relationship(i2["number"], "blocks", i3["number"])

        # Board parity (plain + group_by + ready_only)
        cli_board = cli_runner.run_json("board")
        api_board = api_client.get("/api/board").json()
        assert cli_board == api_board
        assert set(cli_board["columns"].keys()) == {
            "open",
            "in_progress",
            "in_review",
            "blocked",
            "on_hold",
            "resolved",
            "closed",
            "canceled",
        }
        assert [x["number"] for x in cli_board["columns"]["open"]] == [i1["number"]]
        assert [x["number"] for x in cli_board["columns"]["blocked"]] == [i2["number"]]
        assert [x["number"] for x in cli_board["columns"]["closed"]] == [i3["number"]]
        assert [x["number"] for x in cli_board["columns"]["in_progress"]] == [i4["number"]]

        for gb in ("priority", "milestone", "assignee"):
            c_gb = cli_runner.run_json("board", "--group-by", gb)
            a_gb = api_client.get("/api/board", params={"group_by": gb}).json()
            assert c_gb == a_gb
            assert c_gb["group_by"] == gb
            assert len(c_gb["swimlanes"]) >= 2

        assert cli_runner.run("board", "--group-by", "invalid", "--json").returncode == 1
        assert api_client.get("/api/board", params={"group_by": "invalid"}).status_code == 400

        # Dependency DAG graph parity
        cli_graph = cli_runner.run_json("graph", str(i2["number"]))
        api_graph = api_client.get(f"/api/issues/{i2['number']}/graph").json()
        assert cli_graph == api_graph
        assert cli_graph["root_number"] == i2["number"]
        layers = {n["number"]: n["layer"] for n in cli_graph["nodes"]}
        assert layers == {i1["number"]: -1, i2["number"]: 0, i3["number"]: 1}
        edges = {(e["from"], e["to"]) for e in cli_graph["edges"]}
        assert edges == {(i1["number"], i2["number"]), (i2["number"], i3["number"])}

        iso_graph = api_client.get(f"/api/issues/{i4['number']}/graph").json()
        assert iso_graph["node_count"] == 1
        assert iso_graph["edge_count"] == 0
        assert api_client.get("/api/issues/9999/graph").status_code == 404

    def test_saved_views_crud_run_conflict_and_legacy_view_alias(
        self, store: IssueStore, api_client: TestClient, cli_runner: CLIRunner
    ) -> None:
        store.create_issue("Bug 1", "<p>B1</p>", issue_type="bug", priority="high", labels=["auth"])
        store.create_issue("Task 2", "<p>T2</p>", issue_type="task", priority="low")

        # Create table view via CLI
        v1 = cli_runner.run_json(
            "view",
            "create",
            "ready-bugs",
            "--description",
            "Actionable bugs",
            "--type",
            "bug",
            "--ready",
            "--sort-by",
            "priority",
            "--sort-order",
            "desc",
        )
        assert v1["name"] == "ready-bugs"
        assert v1["view_mode"] == "table"
        assert v1["filters"]["ready_only"] is True

        # Duplicate name conflict (CLI exit 1 & REST 409)
        dup_cli = cli_runner.run("view", "create", "ready-bugs", "--json")
        assert dup_cli.returncode == 1
        assert dup_cli.json()["error"] == "duplicate_view"
        assert api_client.post("/api/views", json={"name": "ready-bugs"}).status_code == 409

        # Create board view via REST & update via PATCH
        v2_resp = api_client.post(
            "/api/views",
            json={
                "name": "board-high",
                "view_mode": "board",
                "group_by": "priority",
                "filters": {"priority": ["high"]},
            },
        )
        assert v2_resp.status_code == 201
        v2_id = v2_resp.json()["id"]
        assert api_client.patch(f"/api/views/{v2_id}", json={"description": "High prio board"}).status_code == 200

        # Run by name (CLI + REST GET/POST) and by numeric ID
        run_cli = cli_runner.run_json("view", "run", "ready-bugs")
        run_api_get = api_client.get("/api/views/ready-bugs/run").json()
        run_api_post = api_client.post(f"/api/views/{v1['id']}/run").json()
        assert run_cli == run_api_get == run_api_post
        assert [i["number"] for i in run_cli["results"]["items"]] == [1]

        board_run = cli_runner.run_json("view", "run", str(v2_id))
        assert board_run["results"]["total"] == 1
        assert board_run["results"]["group_by"] == "priority"

        # Legacy `itrack.py view <N>` alias compatibility
        legacy_show = cli_runner.run_json("view", "1")
        assert legacy_show["number"] == 1
        legacy_hash = cli_runner.run_json("view", "#1")
        assert legacy_hash["number"] == 1

        # List, show, delete (--yes required)
        assert len(cli_runner.run_json("view", "list")["views"]) == 2
        assert cli_runner.run_json("view", "show", "ready-bugs")["id"] == v1["id"]
        assert cli_runner.run("view", "delete", "ready-bugs", "--json").returncode == 1
        del_res = cli_runner.run_json("view", "delete", "ready-bugs", "--yes")
        assert del_res["deleted"] is True
        assert api_client.delete(f"/api/views/{v2_id}").status_code == 200
        assert api_client.get("/api/views/missing").status_code == 404


class TestGitTraceabilityHooksAndAnalytics:
    """Verify git-sync, fenced post-commit hooks, manual commit links, and workspace stats."""

    def test_git_sync_commit_linking_and_fenced_post_commit_hook(
        self, tmp_path: Path, data_dir: Path, api_client: TestClient, cli_runner: CLIRunner
    ) -> None:
        i1 = cli_runner.run_json("create", "--summary", "Auth bug", "--description", "<p>Fix token</p>")
        i2 = cli_runner.run_json("create", "--summary", "Cache task", "--description", "<p>Warm cache</p>")

        repo = tmp_path / "sample_git_repo"
        repo.mkdir()
        _git(repo, "init")
        _git(repo, "config", "user.name", "Ada Lovelace")
        _git(repo, "config", "user.email", "ada@example.com")

        (repo / "app.py").write_text("print('v1')\n", encoding="utf-8")
        _git(repo, "add", "app.py")
        _git(repo, "-c", "commit.gpgsign=false", "commit", "-m", "chore: initial unrelated commit")

        (repo / "auth.py").write_text("TOKEN = 1\n", encoding="utf-8")
        _git(repo, "add", "auth.py")
        _git(repo, "-c", "commit.gpgsign=false", "commit", "-m", "Refs #1: scaffold auth module")
        sha1 = _git(repo, "rev-parse", "HEAD").strip()

        (repo / "cache.py").write_text("CACHE = {}\n", encoding="utf-8")
        _git(repo, "add", "cache.py")
        _git(
            repo,
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-m",
            "fixes #1 and CLOSES #2, refs #999",
        )
        sha2 = _git(repo, "rev-parse", "HEAD").strip()

        # Unit parser & scanner verification
        assert parse_issue_refs("Refs #1, fixes #1, CLOSES #2") == [(1, "fixes"), (2, "closes")]
        scanned = scan_git_commits(repo_path=repo, limit=50)
        assert len(scanned) == 2
        inspected = inspect_git_commit(sha1, repo_path=repo)
        assert inspected["sha"] == sha1
        assert "auth.py" in inspected["files"]

        # CLI git-sync
        sync_res = cli_runner.run_json("git-sync", "--repo", str(repo))
        assert sync_res["linked_count"] == 3
        assert sync_res["missing_issues"] == [999]
        assert sync_res["skipped_existing"] == 0

        # Idempotent second sync via REST
        resync = api_client.post("/api/git-sync", json={"repo_path": str(repo), "since": sha1})
        assert resync.status_code == 200
        assert resync.json()["linked_count"] == 0
        assert resync.json()["skipped_existing"] >= 2

        c1_cli = cli_runner.run_json("commit", "list", str(i1["number"]))
        c1_api = api_client.get(f"/api/issues/{i1['number']}/commits").json()
        assert c1_cli == c1_api
        assert {c["sha"] for c in c1_cli["commits"]} == {sha1, sha2}

        # Manual commit link & unlink + duplicate conflict
        manual = cli_runner.run_json(
            "commit", "link", str(i1["number"]), "abcdef123456", "--subject", "Hotfix patch", "--kind", "fixes"
        )
        assert manual["short_sha"] == "abcdef1"
        assert cli_runner.run("commit", "link", str(i1["number"]), "abcdef123456", "--json").returncode == 1
        assert api_client.post(f"/api/issues/{i1['number']}/commits", json={"sha": "abcdef123456"}).status_code == 409
        cli_runner.run_json("commit", "unlink", str(i1["number"]), "abcdef1")
        assert len(cli_runner.run_json("commit", "list", str(i1["number"]))["commits"]) == 2

        # Non-destructive fenced post-commit hook preserving pre-existing custom hook
        hook_file = repo / ".git" / "hooks" / "post-commit"
        hook_file.parent.mkdir(parents=True, exist_ok=True)
        marker_out = tmp_path / "custom_hook_ran.txt"
        hook_file.write_text(f"#!/bin/sh\necho 'custom-ok' > '{marker_out}'\n", encoding="utf-8")
        os.chmod(hook_file, 0o755)

        inst = cli_runner.run_json("git-hook", "install", "--repo", str(repo))
        assert inst["installed"] is True
        assert inst["has_other_hooks"] is True
        st = cli_runner.run_json("git-hook", "status", "--repo", str(repo))
        assert st["installed"] is True
        assert st["has_other_hooks"] is True

        # Make real git commit -> both custom hook AND iTrack git-sync run automatically
        (repo / "hook_file.py").write_text("HOOK = True\n", encoding="utf-8")
        _git(repo, "add", "hook_file.py")
        _git(repo, "-c", "commit.gpgsign=false", "commit", "-m", "Closes #2 via post-commit hook")
        sha3 = _git(repo, "rev-parse", "HEAD").strip()

        assert marker_out.read_text(encoding="utf-8").strip() == "custom-ok"
        c2_after = cli_runner.run_json("commit", "list", str(i2["number"]))["commits"]
        assert any(c["sha"] == sha3 for c in c2_after)

        # Remove fenced block -> custom hook survives
        rem = cli_runner.run_json("git-hook", "remove", "--repo", str(repo))
        assert rem["installed"] is False
        assert rem["removed"] is True
        assert rem["has_other_hooks"] is True
        remaining_text = hook_file.read_text(encoding="utf-8")
        assert "custom-ok" in remaining_text
        assert "ITRACK GIT-SYNC HOOK" not in remaining_text

    def test_workspace_pulse_cycle_time_blocked_and_actor_throughput_stats(
        self, store: IssueStore, api_client: TestClient, cli_runner: CLIRunner
    ) -> None:
        # Issue 1: claimed by agent, blocked then closed -> contributes lead, cycle, blocked, agent throughput
        i1 = store.create_issue(
            "Agent fixed bug",
            "<p>Bug</p>",
            priority="high",
            issue_type="bug",
            milestone="M1",
            labels=["backend"],
            checklist=["Unit test", "Verify"],
            actor="alice",
        )
        store.toggle_checklist_item(i1["number"], i1["checklist"][0]["id"], actor="claude-agent")
        store.claim_issue(i1["number"], actor="claude-agent")
        store.update_issue(i1["number"], status="blocked", actor="claude-agent")
        store.update_issue(i1["number"], status="in_progress", actor="claude-agent")
        store.close_issue(i1["number"], actor="claude-agent")

        # Issue 2: open ready in M1
        store.create_issue("Ready M1", "<p>Ready</p>", priority="medium", milestone="M1", actor="alice")
        # Issue 3: blocked in M2
        store.create_issue("Blocked M2", "<p>Stuck</p>", priority="low", status="blocked", milestone="M2", actor="bob")
        # Issue 4: archived in M1
        i4 = store.create_issue("Archived M1", "<p>Old</p>", milestone="M1", actor="alice")
        store.archive_issue(i4["number"], actor="alice")

        cli_stats = cli_runner.run_json("stats")
        api_stats = api_client.get("/api/stats").json()
        assert cli_stats == api_stats
        assert cli_stats["total_issues"] == 3
        assert cli_stats["archived_count"] == 1
        assert cli_stats["ready_count"] == 1
        assert cli_stats["blocked_count"] == 1
        assert cli_stats["blocked_transitions_count"] >= 1
        assert cli_stats["status_counts"]["closed"] == 1
        assert cli_stats["status_counts"]["open"] == 1
        assert cli_stats["status_counts"]["blocked"] == 1
        assert cli_stats["avg_lead_time_hours"] is not None
        assert cli_stats["avg_cycle_time_hours"] is not None
        assert cli_stats["avg_blocked_hours"] is not None
        assert cli_stats["checklist_summary"] == {"total": 2, "completed": 1, "completion_pct": 50.0}
        tp = cli_stats["actor_throughput"]
        assert tp["human_events"] >= 3
        assert tp["agent_events"] >= 4
        assert tp["agent_closed"] == 1

        # Milestone & include_archived filters
        m1_stats = cli_runner.run_json("stats", "--milestone", "M1")
        assert m1_stats["total_issues"] == 2
        assert [m["milestone"] for m in m1_stats["milestones"]] == ["M1"]
        inc_stats = api_client.get("/api/stats", params={"include_archived": "true"}).json()
        assert inc_stats["total_issues"] == 4


class TestStdioMCPAndLiveEvents:
    """Verify zero-dependency stdio MCP JSON-RPC server and SSE /api/events + shutdown."""

    def test_mcp_manifest_parity_and_stdio_ndjson_and_content_length_protocols(
        self, tmp_path: Path, api_client: TestClient, cli_runner: CLIRunner
    ) -> None:
        cli_manifest = cli_runner.run_json("mcp", "--manifest")
        api_manifest = api_client.get("/api/mcp/tools").json()
        assert cli_manifest == api_manifest
        assert cli_manifest["protocol"] == "mcp-jsonrpc-2.0"
        assert cli_manifest["total"] == len(MCP_TOOLS_CATALOG)
        tool_names = {t["name"] for t in cli_manifest["tools"]}
        assert {
            "itrack_list_issues",
            "itrack_ready_issues",
            "itrack_create_issue",
            "itrack_claim_next",
            "itrack_sync_comment",
            "itrack_checklist_add",
            "itrack_checklist_toggle",
            "itrack_board",
            "itrack_get_graph",
            "itrack_git_sync",
            "itrack_stats",
        }.issubset(tool_names)

        # 1) Newline-delimited JSON-RPC 2.0 in `-B -S` (stdlib-only) mode
        ws = tmp_path / "mcp_ws"
        cli_runner_ws = CLIRunner(ws)
        cli_runner_ws.run_json("--init")

        ndjson_reqs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"clientInfo": {"name": "test"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "ping"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "itrack_create_issue",
                    "arguments": {"summary": "MCP ticket", "description": "<p>Created via MCP</p>", "actor": "mcp-bot"},
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "itrack_checklist_add", "arguments": {"issue_number": 1, "title": "MCP step"}},
            },
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {"name": "itrack_claim_next", "arguments": {"actor": "mcp-worker"}},
            },
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {"name": "itrack_sync_comment", "arguments": {"issue_number": 1, "body": "Current state: claimed"}},
            },
            {
                "jsonrpc": "2.0",
                "id": 8,
                "method": "tools/call",
                "params": {"name": "itrack_get_context", "arguments": {"issue_number": 1}},
            },
            {
                "jsonrpc": "2.0",
                "id": 9,
                "method": "tools/call",
                "params": {"name": "itrack_get_issue", "arguments": {"issue_number": 9999}},
            },
            {"jsonrpc": "2.0", "id": 10, "method": "unknown/method"},
        ]
        stdin_payload = "".join(json.dumps(r) + "\n" for r in ndjson_reqs)
        proc = subprocess.run(
            [PYTHON_BIN, "-B", "-S", str(ITRACK_CLI), "--data-dir", str(ws), "mcp"],
            cwd=str(REPO_ROOT),
            input=stdin_payload,
            text=True,
            capture_output=True,
            timeout=20,
        )
        assert proc.returncode == 0, f"STDERR:\n{proc.stderr}"
        assert proc.stderr == ""
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        assert len(lines) == 10  # notification produces no response
        resps = {json.loads(ln)["id"]: json.loads(ln) for ln in lines}
        assert resps[1]["result"]["serverInfo"]["name"] == "itrack-mcp"
        assert resps[2]["result"] == {}
        assert len(resps[3]["result"]["tools"]) == len(MCP_TOOLS_CATALOG)
        assert json.loads(resps[4]["result"]["content"][0]["text"])["number"] == 1
        assert json.loads(resps[6]["result"]["content"][0]["text"])["claimed_by"] == "mcp-worker"
        ctx = json.loads(resps[8]["result"]["content"][0]["text"])
        assert ctx["sync_point_count"] == 1
        assert resps[9]["result"]["isError"] is True
        assert resps[10]["error"]["code"] == -32601

        # 2) Content-Length framing mode
        def _frame(obj: dict[str, Any]) -> bytes:
            raw = json.dumps(obj).encode("utf-8")
            return f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii") + raw

        cl_input = (
            _frame({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
            + _frame({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "itrack_board", "arguments": {}}})
        )
        proc2 = subprocess.run(
            [PYTHON_BIN, "-B", "-S", str(ITRACK_CLI), "--data-dir", str(ws), "mcp"],
            cwd=str(REPO_ROOT),
            input=cl_input,
            capture_output=True,
            timeout=20,
        )
        assert proc2.returncode == 0
        out_bytes = proc2.stdout
        decoded_frames: list[dict[str, Any]] = []
        idx = 0
        while idx < len(out_bytes):
            sep = out_bytes.find(b"\r\n\r\n", idx)
            assert sep != -1
            hdr = out_bytes[idx:sep].decode("ascii")
            length = int(hdr.split(":", 1)[1].strip())
            body_start = sep + 4
            decoded_frames.append(json.loads(out_bytes[body_start : body_start + length].decode("utf-8")))
            idx = body_start + length
        assert len(decoded_frames) == 2
        assert decoded_frames[0]["id"] == 1
        assert json.loads(decoded_frames[1]["result"]["content"][0]["text"])["total"] == 1

    def test_cli_events_and_sse_api_events_with_fast_uvicorn_shutdown(
        self, tmp_path: Path, api_client: TestClient, cli_runner: CLIRunner
    ) -> None:
        # 1) CLI events & REST SSE ?once=true / ?limit=N / Last-Event-ID
        i1 = cli_runner.run_json("create", "--summary", "Event 1", "--description", "<p>E1</p>")
        cli_runner.run_json("claim", str(i1["number"]))

        ev_cli = cli_runner.run_json("events", "--since-id", "0", "--limit", "10")
        assert ev_cli["count"] >= 2
        assert [e["event_type"] for e in ev_cli["events"][:2]] == ["issue_created", "issue_claimed"]

        follow_res = cli_runner.run_ok("events", "--since-id", "0", "--follow", "--poll-interval", "0.05", "--timeout", "0.2", "--json")
        streamed_lines = [json.loads(ln) for ln in follow_res.stdout.splitlines() if ln.strip()]
        assert len(streamed_lines) >= 2

        sse_once = api_client.get("/api/events", params={"since_id": 0, "once": "true", "limit": 1})
        assert sse_once.status_code == 200
        assert sse_once.headers["content-type"].startswith("text/event-stream")
        assert "event: connected" in sse_once.text
        assert "event: issue_created" in sse_once.text

        first_id = ev_cli["events"][0]["id"]
        sse_hdr = api_client.get("/api/events", params={"once": "true"}, headers={"Last-Event-ID": str(first_id)})
        assert "event: issue_claimed" in sse_hdr.text
        assert "event: issue_created" not in sse_hdr.text

        # 2) Live uvicorn server streaming SSE + <100ms shutdown_event teardown on SIGTERM
        live_ws = tmp_path / "sse_live_ws"
        live_cli = CLIRunner(live_ws)
        live_cli.run_json("--init")
        port = _find_free_port()
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["ITRACK_DATA_DIR"] = str(live_ws)
        proc = subprocess.Popen(
            [
                PYTHON_BIN,
                "-B",
                str(SERVER_ENTRY),
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--data-dir",
                str(live_ws),
            ],
            cwd=str(REPO_ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline:
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1.0) as r:
                        if r.status == 200:
                            break
                except Exception:
                    time.sleep(0.08)
            else:
                raise AssertionError("Live SSE server failed to start")

            seen_lines: list[str] = []
            stop_reader = threading.Event()

            def _reader() -> None:
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/events?since_id=0", timeout=5.0) as resp:
                        while not stop_reader.is_set():
                            line = resp.readline()
                            if not line:
                                break
                            seen_lines.append(line.decode("utf-8", errors="replace").strip())
                except Exception:
                    pass

            t = threading.Thread(target=_reader, daemon=True)
            t.start()

            wait_conn = time.monotonic() + 3.0
            while time.monotonic() < wait_conn and not any("event: connected" in ln for ln in seen_lines):
                time.sleep(0.05)
            assert any("event: connected" in ln for ln in seen_lines)

            live_cli.run_json("create", "--summary", "Streamed over SSE", "--description", "<p>Live</p>")
            wait_ev = time.monotonic() + 3.0
            while time.monotonic() < wait_ev and not any("event: issue_created" in ln for ln in seen_lines):
                time.sleep(0.05)
            assert any("event: issue_created" in ln for ln in seen_lines)

            # SIGTERM while SSE stream is actively open must exit quickly (<1.5s)
            t0 = time.monotonic()
            proc.terminate()
            rc = proc.wait(timeout=2.0)
            elapsed = time.monotonic() - t0
            assert rc in (0, -15)
            assert elapsed < 1.5, f"SSE server shutdown took too long: {elapsed:.2f}s"
        finally:
            stop_reader.set()
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=2)


class TestCrossPlatformFallbacksAndUniversalEggPackaging:
    """Verify Windows msvcrt / macOS ps fallbacks and multi-Python _UniversalEggFinder."""

    def test_server_lock_msvcrt_fallback_and_pid_alive_ps_fallback(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[tuple[int, int]] = []

        class _FakeMsvcrt:
            LK_LOCK = 1
            LK_UNLCK = 2

            @staticmethod
            def locking(fd: int, mode: int, nbytes: int) -> None:
                calls.append((mode, nbytes))

        monkeypatch.setattr(server_ctl, "fcntl", None)
        monkeypatch.setattr(server_ctl, "msvcrt", _FakeMsvcrt)
        lock_path = tmp_path / "server.lock"
        with server_ctl._server_lock(lock_path):
            pass
        assert calls == [(1, 1), (2, 1)]

        # Simulate macOS/BSD where /proc does not exist
        orig_exists = Path.exists

        def _fake_exists(self_path: Path) -> bool:
            if str(self_path).startswith("/proc"):
                return False
            return orig_exists(self_path)

        monkeypatch.setattr(server_ctl.os, "name", "posix")
        monkeypatch.setattr(server_ctl.os, "kill", lambda pid, sig: None)
        monkeypatch.setattr(Path, "exists", _fake_exists)

        monkeypatch.setattr(
            server_ctl.subprocess,
            "run",
            lambda *a, **kw: SimpleNamespace(returncode=0, stdout="S+\n"),
        )
        assert server_ctl._is_pid_alive(12345) is True

        monkeypatch.setattr(
            server_ctl.subprocess,
            "run",
            lambda *a, **kw: SimpleNamespace(returncode=0, stdout="Z+\n"),
        )
        assert server_ctl._is_pid_alive(12345) is False

        monkeypatch.setattr(
            server_ctl.subprocess,
            "run",
            lambda *a, **kw: SimpleNamespace(returncode=1, stdout=""),
        )
        assert server_ctl._is_pid_alive(12345) is False

    def test_universal_egg_finder_under_non_matching_python_tag_and_requires_python(
        self, tmp_path: Path
    ) -> None:
        other_minor = 11 if sys.version_info.minor != 11 else 10
        bundle_dir = tmp_path / "universal_bundle"
        bundle_dir.mkdir()
        shutil.copy2(REPO_ROOT / "itrack.py", bundle_dir / "itrack.py")
        shutil.copy2(REPO_ROOT / "itrack-server.py", bundle_dir / "itrack-server.py")

        egg_path = bundle_dir / f"itrack_core-{VERSION}-py3.{other_minor}.egg"
        build_compiled_egg(egg_path, VERSION)

        with zipfile.ZipFile(egg_path, "r") as zf:
            names = zf.namelist()
            assert not any(n.endswith(".py") for n in names)
            assert "EGG-INFO/universal_core.zlib" in names
            pkg_info = zf.read("EGG-INFO/PKG-INFO").decode("utf-8")
            assert "Requires-Python: >=3.10,<3.14" in pkg_info

        # Execute with -B -S (site disabled) in clean directory with no itrack_core/ source tree
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        env.pop("ITRACK_DATA_DIR", None)
        ver_proc = subprocess.run(
            [PYTHON_BIN, "-B", "-S", str(bundle_dir / "itrack.py"), "--version"],
            cwd=str(bundle_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert ver_proc.returncode == 0, f"STDERR={ver_proc.stderr}"
        assert ver_proc.stdout.strip() == f"itrack {VERSION}"

        sl_proc = subprocess.run(
            [PYTHON_BIN, "-B", "-S", str(bundle_dir / "itrack.py"), "--self-learn", "--json"],
            cwd=str(bundle_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert sl_proc.returncode == 0, f"STDERR={sl_proc.stderr}"
        assert json.loads(sl_proc.stdout)["ok"] is True

        ws_dir = tmp_path / "universal_ws"
        init_proc = subprocess.run(
            [PYTHON_BIN, "-B", "-S", str(bundle_dir / "itrack.py"), "--init", "--data-dir", str(ws_dir), "--json"],
            cwd=str(bundle_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert init_proc.returncode == 0, f"STDERR={init_proc.stderr}"
        assert json.loads(init_proc.stdout)["verified"] is True

        # itrack-server.py --help also resolves via _UniversalEggFinder without errors
        srv_help = subprocess.run(
            [PYTHON_BIN, "-B", "-S", str(bundle_dir / "itrack-server.py"), "--help"],
            cwd=str(bundle_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert srv_help.returncode == 0, f"STDERR={srv_help.stderr}"
        assert "--data-dir" in srv_help.stdout
