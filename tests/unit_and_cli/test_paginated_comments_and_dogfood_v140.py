"""Spec-anchored tests for v1.4.0: paginated comments, globally unique C-IDs, listing status, agent heuristics, and git-hook actor."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from itrack_core import (
    ValidationError,
    build_self_learn_payload,
    format_comment_display_id,
    parse_comment_id,
    render_options_manual,
    render_self_learn_prompt,
)
from itrack_core.analytics import classify_actor_kind
from itrack_core.git_tracker import install_git_hook
from itrack_core.mcp_server import _handle_jsonrpc_request
from itrack_core.storage import IssueStore
from tests.unit_and_cli.conftest import CLIRunner


class TestCommentIdsAndPagination:
    """Verify globally unique C-<ID> comment IDs and per-issue + workspace-wide pagination across CLI, API, and MCP."""

    def test_parse_and_format_comment_id(self) -> None:
        assert format_comment_display_id(1) == "C-1"
        assert format_comment_display_id(42) == "C-42"
        for raw, expected in (
            (7, 7),
            ("7", 7),
            ("#7", 7),
            ("C-7", 7),
            ("c-7", 7),
            ("c7", 7),
            ("comment-7", 7),
            ("#2#c7", 7),
            ("#2-c7", 7),
            (" 2#C-7 ", 7),
        ):
            assert parse_comment_id(raw) == expected

        for bad in (0, -1, True, "", "C-0", "C-abc", "foo", "#5#x7"):
            with pytest.raises(ValidationError):
                parse_comment_id(bad)  # type: ignore[arg-type]

    def test_paginated_comments_and_unique_id_lookup_cli_api_and_mcp(
        self, cli_runner: CLIRunner, api_client: TestClient, store: IssueStore
    ) -> None:
        cli_runner.run_json("create", "--summary", "Alpha Issue", "--description", "First issue", "--status", "in_progress")
        cli_runner.run_json("create", "--summary", "Beta Issue", "--description", "Second issue", "--status", "blocked")
        cli_runner.run_json("create", "--summary", "Archived Issue", "--description", "Old issue")

        # Seed 7 comments on #1, 4 comments on #2, 1 comment on #3 (archived)
        cids_1: list[int] = []
        for idx in range(1, 8):
            c = cli_runner.run_json(
                "comment",
                "add",
                "1",
                "--author",
                "alice" if idx % 2 else "antigravity",
                "--body",
                f"Alpha comment {idx}",
            )
            assert c["display_id"] == f"C-{c['id']}"
            assert c["permalink"] == f"#/issues/1#comment-{c['id']}"
            cids_1.append(c["id"])

        cids_2: list[int] = []
        for idx in range(1, 5):
            c = cli_runner.run_json(
                "comment",
                "add",
                "2",
                "--author",
                "bob",
                "--body",
                f"Beta comment {idx}",
            )
            assert c["display_id"] == f"C-{c['id']}"
            cids_2.append(c["id"])

        c_arch = cli_runner.run_json("comment", "add", "3", "--author", "carol", "--body", "Archived note")
        cli_runner.run_json("archive", "3")

        # 1. Per-issue paginated CLI & API parity
        cli_p1 = cli_runner.run_json("comment", "list", "1", "--page", "1", "--per-page", "3")
        cli_p2 = cli_runner.run_json("comment", "list", "1", "--page", "2", "--per-page", "3")
        cli_p3 = cli_runner.run_json("comment", "list", "1", "--page", "99", "--per-page", "3")
        assert cli_p1["total"] == 7 and cli_p1["total_pages"] == 3 and cli_p1["page"] == 1
        assert [c["id"] for c in cli_p1["items"]] == cids_1[:3]
        assert [c["id"] for c in cli_p2["items"]] == cids_1[3:6]
        assert cli_p3["page"] == 3 and [c["id"] for c in cli_p3["items"]] == cids_1[6:]

        api_p2 = api_client.get("/api/issues/1/comments", params={"page": 2, "per_page": 3})
        assert api_p2.status_code == 200
        assert [c["id"] for c in api_p2.json()["items"]] == cids_1[3:6]
        assert api_p2.json()["total"] == 7

        # 2. Workspace-wide paginated All Comments CLI & API parity (excludes archived by default)
        all_p1 = cli_runner.run_json("comment", "list", "--all", "--page", "1", "--per-page", "5")
        assert all_p1["total"] == 11
        assert all_p1["total_pages"] == 3
        assert len(all_p1["items"]) == 5
        # Default workspace sort order is newest first (desc)
        assert all_p1["items"][0]["id"] == cids_2[-1]
        assert all_p1["items"][0]["display_id"] == f"C-{cids_2[-1]}"
        assert all_p1["items"][0]["issue_status"] == "blocked"
        assert all_p1["items"][0]["issue_display_id"] == "#2"

        api_all = api_client.get("/api/comments", params={"page": 1, "per_page": 5})
        assert api_all.status_code == 200
        assert [c["id"] for c in api_all.json()["items"]] == [c["id"] for c in all_p1["items"]]

        # Including archived issues brings total to 12
        all_inc = cli_runner.run_json("comment", "list", "--page", "1", "--per-page", "20", "--include-archived")
        assert all_inc["total"] == 12
        assert any(c["id"] == c_arch["id"] for c in all_inc["items"])

        # Search by globally unique C-<ID> & author filter
        target_uid = f"C-{cids_2[1]}"
        by_uid_search = cli_runner.run_json("comment", "list", "--all", "--search", target_uid)
        assert [c["display_id"] for c in by_uid_search["items"]] == [target_uid]

        by_author = cli_runner.run_json("comment", "list", "--all", "--author", "bob", "--sort-order", "asc")
        assert [c["id"] for c in by_author["items"]] == cids_2

        # 3. Direct lookup by globally unique C-<ID> (1-arg CLI, 2-arg CLI, REST API, edit/append)
        shown_1arg = cli_runner.run_json("comment", "show", target_uid)
        assert shown_1arg["id"] == cids_2[1]
        assert shown_1arg["display_id"] == target_uid
        assert shown_1arg["issue_number"] == 2
        assert shown_1arg["issue_status"] == "blocked"

        shown_2arg = cli_runner.run_json("comment", "show", "2", target_uid)
        assert shown_2arg["id"] == cids_2[1]

        api_by_id = api_client.get(f"/api/comments/{target_uid}")
        assert api_by_id.status_code == 200
        assert api_by_id.json()["id"] == cids_2[1]
        assert api_by_id.json()["issue_status"] == "blocked"

        edited = cli_runner.run_json("comment", "edit", "2", target_uid, "--body", "Updated via C-ID")
        assert edited["body_text"] == "Updated via C-ID"

        # Human output shows C-<ID> and issue status
        human_all = cli_runner.run_ok("comment", "list", "--all", "--page", "1", "--per-page", "5").stdout
        assert target_uid in human_all
        assert "[blocked]" in human_all

        human_show = cli_runner.run_ok("comment", "show", target_uid).stdout
        assert f"[{target_uid}]" in human_show
        assert "[blocked]" in human_show

        # 4. MCP tools parity (itrack_list_comments + itrack_get_comment)
        mcp_list = _handle_jsonrpc_request(
            store,
            {
                "jsonrpc": "2.0",
                "id": 10,
                "method": "tools/call",
                "params": {"name": "itrack_list_comments", "arguments": {"page": 1, "per_page": 4}},
            },
        )
        assert mcp_list is not None and not mcp_list["result"].get("isError")
        mcp_get = _handle_jsonrpc_request(
            store,
            {
                "jsonrpc": "2.0",
                "id": 11,
                "method": "tools/call",
                "params": {"name": "itrack_get_comment", "arguments": {"comment_id": target_uid}},
            },
        )
        assert mcp_get is not None and target_uid in mcp_get["result"]["content"][0]["text"]


class TestDogfoodImprovementsAndListingStatus:
    """Verify #3 (agent heuristics), #4 (git-hook actor), #6 (status in listings), and --self-learn updates."""

    def test_agent_actor_classification_includes_antigravity_and_common_agents(self) -> None:
        for agent_name in ("antigravity", "Antigravity-Bot", "windsurf", "aider", "cline", "jules", "claude", "codex"):
            assert classify_actor_kind(agent_name) == "agent", f"Expected {agent_name} to classify as agent"
        for human_name in ("alice", "ddastoor", "git-hook", "anonymous", ""):
            assert classify_actor_kind(human_name) == "human", f"Expected {human_name} to classify as human"

    def test_git_hook_install_attributes_actor_to_git_hook(self, tmp_path: Path) -> None:
        repo = tmp_path / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", str(repo)], check=True, capture_output=True)
        res = install_git_hook(repo_path=repo)
        assert res["installed"] is True
        hook_text = Path(res["hook_path"]).read_text(encoding="utf-8")
        assert "--actor git-hook" in hook_text

    def test_board_and_list_human_output_include_status_and_self_learn_mandates_it(self, cli_runner: CLIRunner) -> None:
        cli_runner.run_json("create", "--summary", "Board item", "--description", "Check status display", "--status", "in_review")
        list_out = cli_runner.run_ok("list", "--status", "in_review").stdout
        assert "in_review" in list_out
        board_out = cli_runner.run_ok("board").stdout
        assert "[in_review | medium]" in board_out

        sl_text = render_self_learn_prompt()
        sl_rules = build_self_learn_payload()["rules"]
        opts_text = render_options_manual()

        assert "even when filtered to a single status" in sl_text
        assert "comment list --all" in sl_text
        assert "C-<ID>" in sl_text
        assert "disk space" in sl_text
        assert "screenshots" in sl_rules["space_discretion_and_discipline"]
        assert "disk space" in sl_rules["space_discretion_and_discipline"]
        assert "C-<ID>" in opts_text
