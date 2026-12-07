"""Spec-anchored tests for Agile types (epic/story/subtask), total self-learn mandate, view edit, and human --editor."""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from itrack_core import (
    DONE_STATUSES,
    TERMINAL_STATUSES,
    VALID_ISSUE_TYPES,
    VALID_STATUSES,
    build_self_learn_payload,
    render_options_manual,
    render_self_learn_prompt,
)
from itrack_core.exporter import export_issues, import_issues_json
from itrack_core.mcp_server import _handle_jsonrpc_request
from itrack_core.storage import IssueStore
from tests.unit_and_cli.conftest import CLIRunner, PYTHON_BIN


def _make_fake_editor(tmp_path: Path, name: str, script_body: str) -> Path:
    """Create a deterministic fake external editor executable script for testing `--editor`."""
    script = tmp_path / name
    script.write_text(f"#!{PYTHON_BIN}\n{script_body}\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


class TestSelfLearnSingleSourceOfTruthAndAgileTypes:
    """Verify --self-learn enforces total work tracking in iTrack and documents epic/story/subtask/view edit/--editor."""

    def test_self_learn_mandates_total_work_tracking_and_agile_mapping(self) -> None:
        sl_text = render_self_learn_prompt()
        sl_payload = build_self_learn_payload()
        opts_text = render_options_manual()

        rules = sl_payload["rules"]
        for key in (
            "single_source_of_truth",
            "conversational_human_interface",
            "agile_hierarchy_mapping",
            "cross_session_persistence",
            "non_interactive",
            "never_modify_itrack_source",
            "change_first_check_existing",
            "status_lifecycle_first",
            "checklists_and_subissues",
            "git_traceability_and_views",
            "sync_point_handoff",
        ):
            assert key in rules and isinstance(rules[key], str) and rules[key].strip()

        # Explicit going-forward single source of truth & no parallel trackers
        for phrase in (
            "MANDATORY SINGLE SOURCE OF TRUTH FOR ALL PROJECT WORK",
            "CONVERSATIONAL INTERFACE FOR THE HUMAN USER",
            "Serve Natural-Language Human Queries & Display Results Clearly on Screen",
            "List out the open issues",
            "Add this as a new issue",
            "NEVER answer human issue-tracker questions from memory",
            "DO NOT MAINTAIN PARALLEL TASK TRACKERS",
            "TODO.md",
            "CROSS-SESSION CONTINUITY",
            "AGENTS.md",
            "`epic`",
            "`story`",
            "`subtask`",
            "`bug`",
            "`todo`",
            "subissue add <PARENT_N> --type subtask",
            "subissue add <EPIC_N> --type story",
            "view edit",
            "NEVER pass `--editor`",
        ):
            assert phrase in sl_text, f"Missing '{phrase}' in --self-learn prompt"

        # --options documents new types, view edit, and human --editor / ITRACK_EDITOR
        for opt_phrase in ("epic", "story", "subtask", "view edit", "--editor", "--editor-cmd", "ITRACK_EDITOR"):
            assert opt_phrase in opts_text, f"Missing '{opt_phrase}' in --options manual"

    def test_epic_story_subtask_hierarchy_cli_api_export_and_stats(
        self, cli_runner: CLIRunner, api_client: TestClient
    ) -> None:
        assert {"epic", "story", "subtask"}.issubset(set(VALID_ISSUE_TYPES))

        epic = cli_runner.run_json(
            "create",
            "--type",
            "epic",
            "--summary",
            "Platform Auth Epic",
            "--description",
            "## Scope\nDeliver OAuth2 + PKCE.",
            "--milestone",
            "v2.0",
        )
        assert epic["issue_type"] == "epic"

        story = cli_runner.run_json(
            "subissue",
            "add",
            str(epic["number"]),
            "--type",
            "story",
            "--summary",
            "PKCE Login Story",
            "--description",
            "Implement code verifier exchange.",
        )
        assert story["issue_type"] == "story"
        assert story["parent_number"] == epic["number"]

        subtask = cli_runner.run_json(
            "subissue",
            "add",
            str(story["number"]),
            "--type",
            "subtask",
            "--summary",
            "Add refresh token rotation",
            "--description",
            "Handle 401 refresh rotation cleanly.",
        )
        assert subtask["issue_type"] == "subtask"
        assert subtask["parent_number"] == story["number"]

        # Filter & type transition parity across CLI and API
        assert [i["number"] for i in cli_runner.run_json("list", "--type", "epic")["items"]] == [epic["number"]]
        assert [i["number"] for i in api_client.get("/api/issues?issue_type=story").json()["items"]] == [story["number"]]
        assert [i["number"] for i in api_client.get("/api/issues?issue_type=subtask").json()["items"]] == [subtask["number"]]

        # Stats include new types cleanly
        stats = cli_runner.run_json("stats")
        assert stats["type_counts"]["epic"] == 1
        assert stats["type_counts"]["story"] == 1
        assert stats["type_counts"]["subtask"] == 1

        # Lossless JSON export/import preserves epic/story/subtask + hierarchy
        exported = cli_runner.run_json("export", "--format", "json")
        imported_types = {iss["number"]: iss["issue_type"] for iss in exported["issues"]}
        assert imported_types == {epic["number"]: "epic", story["number"]: "story", subtask["number"]: "subtask"}


class TestSavedViewEditParityAndMCP:
    """Verify `itrack.py view edit`, REST PATCH /api/views/<ref>, and MCP `itrack_update_view` parity."""

    def test_cli_view_edit_preserves_and_updates_filters_mode_and_name(
        self, cli_runner: CLIRunner, api_client: TestClient, store: IssueStore
    ) -> None:
        cli_runner.run_json("create", "--type", "bug", "--priority", "high", "--summary", "High bug", "--description", "b")
        cli_runner.run_json("create", "--type", "epic", "--priority", "low", "--summary", "Low epic", "--description", "e")

        created = cli_runner.run_json(
            "view", "create", "triage-bugs", "--description", "Initial", "--type", "bug", "--priority", "high"
        )
        assert created["name"] == "triage-bugs"
        assert created["filters"]["issue_type"] == ["bug"]

        # Updating only metadata preserves existing filters
        edited_meta = cli_runner.run_json(
            "view", "edit", "triage-bugs", "--description", "Updated desc", "--view-mode", "board", "--group-by", "priority"
        )
        assert edited_meta["description"] == "Updated desc"
        assert edited_meta["view_mode"] == "board"
        assert edited_meta["group_by"] == "priority"
        assert edited_meta["filters"]["issue_type"] == ["bug"]

        # Rename, clear group-by, and replace filters
        edited_full = cli_runner.run_json(
            "view",
            "edit",
            "triage-bugs",
            "--name",
            "epics-board",
            "--clear-group-by",
            "--type",
            "epic",
            "--view-mode",
            "table",
        )
        assert edited_full["name"] == "epics-board"
        assert edited_full["group_by"] is None
        assert edited_full["filters"] == {"issue_type": ["epic"]}

        run_res = cli_runner.run_json("view", "run", "epics-board")
        assert [i["number"] for i in run_res["results"]["items"]] == [2]

        # Clear filters resets filters to {}
        cleared = cli_runner.run_json("view", "edit", "epics-board", "--clear-filters")
        assert cleared["filters"] == {}

        # Validation errors: no fields, conflicting flags
        assert cli_runner.run("view", "edit", "epics-board", "--json").returncode == 1
        assert cli_runner.run("view", "edit", "epics-board", "--clear-filters", "--type", "bug", "--json").returncode == 1
        assert cli_runner.run("view", "edit", "epics-board", "--clear-group-by", "--group-by", "priority", "--json").returncode == 1

        # Legacy `view <N>` alias still works alongside `view edit`
        shown = cli_runner.run_json("view", "1")
        assert shown["number"] == 1

        # MCP `itrack_update_view` parity
        mcp_resp = _handle_jsonrpc_request(
            store,
            {
                "jsonrpc": "2.0",
                "id": 99,
                "method": "tools/call",
                "params": {
                    "name": "itrack_update_view",
                    "arguments": {"view": "epics-board", "description": "MCP updated", "actor": "mcp-bot"},
                },
            },
        )
        assert mcp_resp is not None and mcp_resp["result"]["isError"] is False
        mcp_view = json.loads(mcp_resp["result"]["content"][0]["text"])
        assert mcp_view["description"] == "MCP updated"
        assert api_client.get("/api/views/epics-board").json()["description"] == "MCP updated"


class TestHumanExternalEditorOption:
    """Verify opt-in human `--editor` rich-text composition and editing across issues and comments."""

    def test_editor_for_create_edit_and_rich_text_comment_edit_append_sync(
        self, tmp_path: Path, cli_runner: CLIRunner
    ) -> None:
        # Fake editor 1: writes rich Markdown on create
        ed_create = _make_fake_editor(
            tmp_path,
            "ed_create.py",
            (
                "import pathlib, sys\n"
                "p = pathlib.Path(sys.argv[1])\n"
                "p.write_text('## Initial\\n**Created** via editor with `code`.', encoding='utf-8')\n"
            ),
        )
        issue = cli_runner.run_json(
            "create",
            "--summary",
            "Editor created issue",
            "--editor",
            "--editor-cmd",
            f"{PYTHON_BIN} {ed_create}",
        )
        assert "<strong>Created</strong>" in issue["description"]
        assert "<code>code</code>" in issue["description"]

        # Fake editor 2: verifies existing rich text was pre-populated and appends a line
        capture_file = tmp_path / "captured_initial.txt"
        ed_edit = _make_fake_editor(
            tmp_path,
            "ed_edit.py",
            (
                "import pathlib, sys\n"
                "p = pathlib.Path(sys.argv[1])\n"
                "existing = p.read_text(encoding='utf-8')\n"
                f"pathlib.Path({str(capture_file)!r}).write_text(existing, encoding='utf-8')\n"
                "p.write_text(existing + '\\n\\n**Edited** with <u>underline</u>.', encoding='utf-8')\n"
            ),
        )
        edited_issue = cli_runner.run_json(
            "edit",
            str(issue["number"]),
            "--editor",
            "--editor-cmd",
            f"{PYTHON_BIN} {ed_edit}",
        )
        assert "Created" in capture_file.read_text(encoding="utf-8")
        assert "<strong>Edited</strong>" in edited_issue["description"]
        assert "<u>underline</u>" in edited_issue["description"]

        # Add rich-text comment, then edit it via `--editor` using ITRACK_EDITOR env var
        cmt = cli_runner.run_json(
            "comment",
            "add",
            str(issue["number"]),
            "--body",
            "**Original** comment body with [docs](https://example.com).",
        )
        cmt_capture = tmp_path / "captured_cmt.txt"
        ed_cmt = _make_fake_editor(
            tmp_path,
            "ed_cmt.py",
            (
                "import pathlib, sys\n"
                "p = pathlib.Path(sys.argv[1])\n"
                "existing = p.read_text(encoding='utf-8')\n"
                f"pathlib.Path({str(cmt_capture)!r}).write_text(existing, encoding='utf-8')\n"
                "p.write_text('### Revised Comment\\n- **Bold** item\\n- *Italic* item', encoding='utf-8')\n"
            ),
        )
        env = os.environ.copy()
        env["ITRACK_EDITOR"] = f"{PYTHON_BIN} {ed_cmt}"
        edited_cmt_res = cli_runner.run(
            "comment",
            "edit",
            str(issue["number"]),
            str(cmt["id"]),
            "--editor",
            "--status",
            "in_progress",
            "--json",
            env_overrides={"ITRACK_EDITOR": env["ITRACK_EDITOR"]},
        )
        assert edited_cmt_res.returncode == 0, edited_cmt_res.stderr
        edited_cmt = edited_cmt_res.json()
        assert "Original" in cmt_capture.read_text(encoding="utf-8")
        assert edited_cmt["is_edited"] is True
        assert "<h3>Revised Comment</h3>" in edited_cmt["body"]
        assert "<strong>Bold</strong>" in edited_cmt["body"]
        assert "<em>Italic</em>" in edited_cmt["body"]
        assert cli_runner.run_json("show", str(issue["number"]))["status"] == "in_progress"

        # Mutual exclusivity & failing editor exit code
        assert (
            cli_runner.run(
                "comment", "edit", str(issue["number"]), str(cmt["id"]), "--body", "inline", "--editor", "--json"
            ).returncode
            == 1
        )
        ed_fail = _make_fake_editor(tmp_path, "ed_fail.py", "import sys; sys.exit(2)")
        fail_res = cli_runner.run(
            "comment",
            "edit",
            str(issue["number"]),
            str(cmt["id"]),
            "--editor",
            "--editor-cmd",
            f"{PYTHON_BIN} {ed_fail}",
            "--json",
        )
        assert fail_res.returncode == 1
        assert "non-zero status" in fail_res.json()["message"]


class TestExtendedWorkflowStates:
    """Verify 8-state lifecycle (in_review, on_hold, canceled): sort rank, closed_at, blocking, rollups, and export."""

    def test_eight_states_sort_closed_at_unblocking_rollups_and_export(
        self, tmp_path: Path, cli_runner: CLIRunner, api_client: TestClient
    ) -> None:
        assert VALID_STATUSES == (
            "open",
            "in_progress",
            "in_review",
            "blocked",
            "on_hold",
            "resolved",
            "closed",
            "canceled",
        )
        assert TERMINAL_STATUSES == ("closed", "canceled")
        assert DONE_STATUSES == ("resolved", "closed", "canceled")

        # Reject non-canonical British spelling 'cancelled'
        assert (
            cli_runner.run(
                "create", "--summary", "Bad spelling", "--description", "desc", "--status", "cancelled", "--json"
            ).returncode
            == 1
        )

        # Create one issue per status (in reverse order) to verify SQLite STATUS_SORT_RANK sorting
        created_by_status: dict[str, dict[str, Any]] = {}
        for st in reversed(VALID_STATUSES):
            iss = cli_runner.run_json(
                "create",
                "--summary",
                f"State {st}",
                "--description",
                f"Body for {st}",
                "--status",
                st,
                "--milestone",
                "M-States",
            )
            created_by_status[st] = iss
            if st in TERMINAL_STATUSES:
                assert iss["closed_at"] is not None
            else:
                assert iss["closed_at"] is None

        sorted_asc = cli_runner.run_json("list", "--sort-by", "status", "--sort-order", "asc", "--per-page", "20")
        assert [i["status"] for i in sorted_asc["items"]] == list(VALID_STATUSES)
        sorted_desc = cli_runner.run_json("list", "--sort-by", "status", "--sort-order", "desc", "--per-page", "20")
        assert [i["status"] for i in sorted_desc["items"]] == list(reversed(VALID_STATUSES))

        # Dependency unblocking: blocker in_review/on_hold keeps target blocked; canceled unblocks target
        blocker = cli_runner.run_json("create", "--summary", "Upstream Blocker", "--description", "Blocks downstream")
        target = cli_runner.run_json("create", "--summary", "Downstream Ready Target", "--description", "Waiting")
        cli_runner.run_json("link", "add", str(blocker["number"]), "blocks", str(target["number"]))

        for still_blocking_state in ("in_review", "on_hold"):
            upd = cli_runner.run_json("status", str(blocker["number"]), still_blocking_state)
            assert upd["closed_at"] is None
            ready_nums = [i["number"] for i in cli_runner.run_json("next")["items"]]
            assert target["number"] not in ready_nums

        canceled_blocker = cli_runner.run_json("status", str(blocker["number"]), "canceled")
        assert canceled_blocker["closed_at"] is not None
        ready_after_cancel = [i["number"] for i in cli_runner.run_json("next")["items"]]
        assert target["number"] in ready_after_cancel

        # Reopening or moving canceled -> on_hold clears closed_at; closed -> canceled preserves closed_at
        reopened_on_hold = cli_runner.run_json("status", str(blocker["number"]), "on_hold")
        assert reopened_on_hold["closed_at"] is None
        closed_first = cli_runner.run_json("close", str(blocker["number"]))
        orig_closed_at = closed_first["closed_at"]
        assert orig_closed_at is not None
        switched_to_canceled = cli_runner.run_json("status", str(blocker["number"]), "canceled")
        assert switched_to_canceled["closed_at"] == orig_closed_at

        # Bulk update to canceled stamps closed_at, and bulk update to in_review clears it
        cli_runner.run_json("bulk", "update", str(target["number"]), "--status", "canceled")
        assert cli_runner.run_json("show", str(target["number"]))["closed_at"] is not None
        cli_runner.run_json("bulk", "update", str(target["number"]), "--status", "in_review")
        assert cli_runner.run_json("show", str(target["number"]))["closed_at"] is None

        # Sub-issue progress counts canceled as done, while in_review/on_hold remain incomplete
        parent = cli_runner.run_json("create", "--type", "epic", "--summary", "State Epic", "--description", "Parent")
        c1 = cli_runner.run_json("subissue", "add", str(parent["number"]), "--summary", "S1", "--description", "d", "--status", "in_review")
        c2 = cli_runner.run_json("subissue", "add", str(parent["number"]), "--summary", "S2", "--description", "d", "--status", "on_hold")
        c3 = cli_runner.run_json("subissue", "add", str(parent["number"]), "--summary", "S3", "--description", "d", "--status", "canceled")
        assert c1["status"] == "in_review" and c2["status"] == "on_hold" and c3["status"] == "canceled"
        sub_list = cli_runner.run_json("subissue", "list", str(parent["number"]))
        assert sub_list["progress"]["done"] == 1 and sub_list["progress"]["total"] == 3

        # Milestone rollup includes all 8 status keys and counts resolved + closed + canceled as completed
        milestones = api_client.get("/api/milestones").json()["milestones"]
        m_states = next(m for m in milestones if m["milestone"] == "M-States")
        assert m_states["total"] == 8
        assert m_states["in_review"] == 1
        assert m_states["on_hold"] == 1
        assert m_states["canceled"] == 1
        assert m_states["completed_issues"] == 3  # resolved + closed + canceled

        # Stats & lossless JSON export -> re-import preserve all 8 states & canceled closed_at
        stats = cli_runner.run_json("stats")
        for st in VALID_STATUSES:
            assert st in stats["status_counts"]
        exported_str = export_issues(IssueStore(cli_runner.default_data_dir), fmt="json")
        fresh_store = IssueStore(tmp_path / "reimport_8states")
        try:
            import_issues_json(fresh_store, exported_str, actor="tester")
            reimported = fresh_store.list_issues(per_page=100)["items"]
            canceled_reimported = [i for i in reimported if i["status"] == "canceled"]
            assert canceled_reimported and all(i["closed_at"] is not None for i in canceled_reimported)
            assert any(i["status"] == "in_review" and i["closed_at"] is None for i in reimported)
            assert any(i["status"] == "on_hold" and i["closed_at"] is None for i in reimported)
        finally:
            fresh_store.close()
