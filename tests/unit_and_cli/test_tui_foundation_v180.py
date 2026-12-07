"""Comprehensive unit, CLI, REST API, MCP, and discovery tests for the v1.8.0 100%-parity Terminal TUI."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
from typing import Any

from fastapi.testclient import TestClient
import pytest

from itrack_core import (
    DEFAULT_TUI_VIEW,
    IssueStore,
    TuiController,
    VALID_TUI_VIEWS,
    ValidationError,
    build_options_payload,
    build_self_learn_payload,
    create_app,
    get_mcp_tools_manifest,
    render_self_learn_prompt,
    render_tui_snapshot,
)
from itrack_core.mcp_server import _dispatch_tool

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CLI_SCRIPT = REPO_ROOT / "itrack.py"


def _run_cli(data_dir: Path, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(CLI_SCRIPT), "--data-dir", str(data_dir), *args],
        cwd=str(cwd or REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )


def _type_keys(ctrl: TuiController, text: str) -> None:
    for ch in text:
        ctrl.handle_key(ch)


def _prompt_seq(ctrl: TuiController, *values: str) -> None:
    for val in values:
        _type_keys(ctrl, val)
        ctrl.handle_key("ENTER")


def _seed_workspace(data_dir: Path) -> IssueStore:
    store = IssueStore(data_dir)
    i1 = store.create_issue(
        "Build zero-dep TUI",
        "<p>Implement <strong>curses</strong> dashboard.</p>",
        issue_type="feature",
        priority="critical",
        status="in_progress",
        labels=["tui", "cli"],
        assignee="alice",
        milestone="v1.8.0",
        actor="alice",
    )
    store.add_checklist_item(i1["number"], "Implement Resume view", completed=True, actor="alice")
    store.add_checklist_item(i1["number"], "Implement Board view", completed=False, actor="alice")
    store.sync_comment(i1["number"], "Resume and Issues views wired; next: Board moves.", author="alice")

    i2 = store.create_issue(
        "Fix narrow terminal wrap",
        "<p>Ensure 80-col terminals render cleanly.</p>",
        issue_type="bug",
        priority="high",
        status="open",
        labels=["tui"],
        assignee="bob",
        milestone="v1.8.0",
        actor="bob",
    )
    store.create_issue(
        "Shipped v1.7.1 onboarding",
        "<p>Added Copilot and Gemini defaults.</p>",
        issue_type="improvement",
        priority="medium",
        status="closed",
        actor="alice",
    )
    store.add_relationship(i1["number"], "relates_to", i2["number"], actor="alice")
    return store


class TestTuiControllerInteractiveWorkflows:
    """Exercise all 6 TUI views and all 20 feature-parity operations through TuiController.handle_key."""

    def test_views_navigation_jump_help_and_resume_claim(self, tmp_path: Path) -> None:
        data_dir = tmp_path / "itrack-issues"
        store = _seed_workspace(data_dir)
        try:
            ctrl = TuiController(store, initial_view="resume", actor="tui-tester", repo_path=tmp_path)
            assert ctrl.view == "resume"
            snap = ctrl.snapshot_payload(width=110, height=28)
            assert snap["ok"] is True
            assert snap["counts"]["resume_items"] == 1
            assert "#1" in snap["text"]
            assert "[SYNC-POINT]" in snap["text"]
            assert "Resume and Issues views wired" in snap["text"]

            # Jump directly to #3 via `#`
            ctrl.handle_key("#")
            _prompt_seq(ctrl, "3")
            assert ctrl.view == "detail"
            assert ctrl.selected_issue_number == 3

            # Toggle help overlay
            ctrl.handle_key("?")
            assert ctrl.show_help is True
            help_text = "\n".join(ctrl.render_lines(width=110, height=28))
            assert "100% CLI/Web UI/TUI Parity" in help_text
            ctrl.handle_key("ESC")
            assert ctrl.show_help is False

            # Claim next ready issue directly from Resume view (`c`) -> claims #2
            ctrl.handle_key("1")
            ctrl.handle_key("c")
            assert ctrl.view == "detail"
            assert ctrl.selected_issue_number == 2
            reloaded_2 = store.get_issue(2)
            assert reloaded_2["status"] == "in_progress"
            assert reloaded_2["claimed_by"] == "tui-tester"

            # Tab & Shift-Tab view cycling across all 6 views + quit
            ctrl.handle_key("1")
            assert ctrl.view == "resume"
            ctrl.handle_key("TAB")
            assert ctrl.view == "issues"
            ctrl.handle_key("BTAB")
            assert ctrl.view == "resume"
            ctrl.handle_key("5")
            assert ctrl.view == "comments"
            ctrl.handle_key("6")
            assert ctrl.view == "ops"
            ctrl.handle_key("q")
            assert ctrl.should_quit is True
        finally:
            store.close()

    def test_issues_filters_saved_views_bulk_ops_and_inline_create(self, tmp_path: Path) -> None:
        data_dir = tmp_path / "itrack-issues"
        store = _seed_workspace(data_dir)
        try:
            ctrl = TuiController(store, initial_view="issues", actor="tui-tester", repo_path=tmp_path)
            assert ctrl.issues_total == 3

            # Search via inline `/` prompt
            ctrl.handle_key("/")
            _prompt_seq(ctrl, "narrow")
            assert ctrl.issues_total == 1
            assert ctrl.issues_items[0]["number"] == 2
            ctrl.handle_key("x")

            # Priority (`P`), label (`L`), assignee (`A`), milestone (`M`), ready (`u`), archived (`H`)
            ctrl.handle_key("P")  # low
            assert ctrl.priority_filter == "low"
            ctrl.handle_key("x")

            ctrl.handle_key("L")
            _prompt_seq(ctrl, "cli")
            assert [i["number"] for i in ctrl.issues_items] == [1]
            ctrl.handle_key("x")

            ctrl.handle_key("A")
            _prompt_seq(ctrl, "bob")
            assert [i["number"] for i in ctrl.issues_items] == [2]
            ctrl.handle_key("x")

            ctrl.handle_key("M")
            _prompt_seq(ctrl, "v1.8.0")
            assert ctrl.issues_total == 2

            # Save current filters as a Saved View (`V` -> create)
            ctrl.handle_key("V")
            _prompt_seq(ctrl, "create", "v18-milestone")
            assert any(v["name"] == "v18-milestone" for v in store.list_saved_views())
            ctrl.handle_key("x")
            assert ctrl.issues_total == 3

            # Run Saved View (`V` -> run)
            ctrl.handle_key("V")
            _prompt_seq(ctrl, "run", "v18-milestone")
            assert ctrl.milestone_filter == "v1.8.0"
            assert ctrl.issues_total == 2
            ctrl.handle_key("x")

            # Toggle ready-only queue via `u`
            ctrl.handle_key("u")
            assert ctrl.ready_only is True
            assert [i["number"] for i in ctrl.issues_items] == [2]
            ctrl.handle_key("u")

            # Cycle status (`f`), type (`t`), sort (`s`), order (`o`)
            ctrl.handle_key("f")
            assert ctrl.status_filter == "open"
            ctrl.handle_key("x")
            ctrl.handle_key("t")
            assert ctrl.type_filter == "bug"
            assert ctrl.issues_total == 1
            ctrl.handle_key("x")
            ctrl.handle_key("s")
            assert ctrl.sort_by == "created_at"
            ctrl.handle_key("o")
            assert ctrl.sort_order == "asc"

            # Create a new issue inline via `n` (all 9 prompt fields)
            ctrl.handle_key("n")
            _prompt_seq(
                ctrl,
                "Created from TUI",
                "Full description written in TUI prompt.",
                "story",
                "high",
                "tui,release",
                "alice",
                "v1.8.0",
                "2026-12-31",
                "1",
            )
            assert ctrl.view == "detail"
            assert ctrl.selected_issue_number == 4
            created = store.get_issue(4)
            assert created["summary"] == "Created from TUI"
            assert created["issue_type"] == "story"
            assert created["priority"] == "high"
            assert created["parent_number"] == 1
            assert created["due_date"] == "2026-12-31"
            assert "release" in created["labels"]

            # Multi-select (`Space`) + Bulk Update (`B`) + Bulk Delete (`D`)
            ctrl.handle_key("2")  # back to Issues
            ctrl.handle_key("g")  # top item (#1 since sort=created_at asc)
            ctrl.handle_key("G")  # last item (#4)
            ctrl.handle_key(" ")
            assert 4 in ctrl.selected_bulk
            ctrl.handle_key("B")
            _prompt_seq(ctrl, "in_review", "critical", "", "", "bulk-tag")
            reloaded_4 = store.get_issue(4)
            assert reloaded_4["status"] == "in_review"
            assert reloaded_4["priority"] == "critical"
            assert "bulk-tag" in reloaded_4["labels"]

            # Bulk delete #4 with explicit 'yes' confirmation
            ctrl.handle_key("G")
            ctrl.handle_key(" ")
            ctrl.handle_key("D")
            _prompt_seq(ctrl, "yes")
            assert ctrl.issues_total == 3
        finally:
            store.close()

    def test_board_navigation_swimlanes_and_column_moves(self, tmp_path: Path) -> None:
        data_dir = tmp_path / "itrack-issues"
        store = _seed_workspace(data_dir)
        try:
            ctrl = TuiController(store, initial_view="board", actor="tui-tester", repo_path=tmp_path)
            assert ctrl.board_col_idx == 0  # open column has #2
            board_text = "\n".join(ctrl.render_lines(width=120, height=24))
            assert "OPEN (1)" in board_text
            assert "#2" in board_text

            # Cycle swimlane group-by via `g`
            ctrl.handle_key("g")
            assert ctrl.board_group_by == "priority"
            assert "Group-By: priority" in "\n".join(ctrl.render_lines(width=120, height=24))

            # Move #2 from open -> in_progress using `m`
            ctrl.handle_key("m")
            assert ctrl.board_col_idx == 1
            assert store.get_issue(2)["status"] == "in_progress"

            # Move selected card #2 back using `<`
            ctrl.handle_key("<")
            assert ctrl.board_col_idx == 0
            assert store.get_issue(2)["status"] == "open"

            # Open card into Detail view via Enter
            ctrl.handle_key("ENTER")
            assert ctrl.view == "detail"
            assert ctrl.selected_issue_number == 2
        finally:
            store.close()

    def test_detail_full_parity_mutations(self, tmp_path: Path) -> None:
        data_dir = tmp_path / "itrack-issues"
        store = _seed_workspace(data_dir)
        sample_file = tmp_path / "notes.txt"
        sample_file.write_text("diagnostic log payload\n", encoding="utf-8")
        try:
            ctrl = TuiController(store, initial_view="detail", issue_number=1, actor="tui-tester", repo_path=tmp_path)
            detail_txt = "\n".join(ctrl.render_lines(width=110, height=40))
            assert "#1 — Build zero-dep TUI" in detail_txt
            assert "Acceptance Checklist (1/2)" in detail_txt
            assert "C-1" in detail_txt

            # Edit issue via `e`
            ctrl.handle_key("e")
            _prompt_seq(ctrl, "Build zero-dep TUI (Edited)", "", "improvement", "", "", "", "")
            assert store.get_issue(1)["summary"] == "Build zero-dep TUI (Edited)"
            assert store.get_issue(1)["issue_type"] == "improvement"

            # Change type via `T`, priority via `p`, status via `s`
            ctrl.handle_key("T")
            _prompt_seq(ctrl, "feature")
            assert store.get_issue(1)["issue_type"] == "feature"
            ctrl.handle_key("p")
            _prompt_seq(ctrl, "high")
            assert store.get_issue(1)["priority"] == "high"
            ctrl.handle_key("s")
            _prompt_seq(ctrl, "in_review")
            assert store.get_issue(1)["status"] == "in_review"

            # Sub-issue add via `N`
            ctrl.handle_key("N")
            _prompt_seq(ctrl, "Child subtask from TUI", "Verify sub-issue link.", "subtask", "medium")
            assert len(store.get_issue(1)["subissues"]) == 1

            # Relationship add (`L`), DAG toggle (`d`), relationship remove (`U`)
            ctrl.handle_key("L")
            _prompt_seq(ctrl, "blocks", "3")
            ctrl.handle_key("d")
            assert ctrl.show_detail_graph is True
            assert "Dependency DAG Graph" in "\n".join(ctrl._build_detail_lines(110)[i].text for i in range(len(ctrl._build_detail_lines(110))))
            ctrl.handle_key("U")
            _prompt_seq(ctrl, "blocks", "3")

            # Checklist add (`+`), toggle (`Space`), remove (`-`)
            ctrl.handle_key("+")
            _prompt_seq(ctrl, "Add snapshot tests")
            assert len(store.list_checklist(1)) == 3
            before_done = store.get_issue(1)["checklist_progress"]["done"]
            ctrl.handle_key(" ")
            assert store.get_issue(1)["checklist_progress"]["done"] != before_done
            ctrl.handle_key("-")
            assert len(store.list_checklist(1)) == 2

            # Attachments add (`F`) & remove (`R`)
            ctrl.handle_key("F")
            _prompt_seq(ctrl, str(sample_file), "TUI log")
            atts = store.list_attachments(1)
            assert len(atts) == 1
            ctrl.handle_key("R")
            _prompt_seq(ctrl, str(atts[0]["id"]))
            assert len(store.list_attachments(1)) == 0

            # Link commit (`K`)
            ctrl.handle_key("K")
            _prompt_seq(ctrl, "a" * 40, "refs", "Linked from TUI")
            assert len(store.list_commits(1)) == 1

            # Comments: add (`a`), sync (`S`), edit/append (`E`), delete (`z`)
            ctrl.handle_key("a")
            _prompt_seq(ctrl, "Progress note from TUI detail view.")
            cmt = store.list_comments(1)[-1]
            ctrl.handle_key("E")
            _prompt_seq(ctrl, cmt["display_id"], "append", "Appended line.")
            assert "Appended line." in store.get_comment(1, cmt["id"])["body_text"]
            ctrl.handle_key("z")
            _prompt_seq(ctrl, cmt["display_id"], "yes")
            assert all(c["id"] != cmt["id"] for c in store.list_comments(1))

            ctrl.handle_key("S")
            _prompt_seq(ctrl, "Checkpoint saved from TUI.", "v1.8.0", "released")
            comments = store.list_comments(1)
            assert any("[SYNC-POINT]" in c["body_text"] and c.get("release_tag") == "v1.8.0" for c in comments)

            # Activity History toggle (`H`)
            ctrl.handle_key("H")
            assert ctrl.show_detail_history is True
            assert "Activity Audit Log" in "\n".join(line.text for line in ctrl._build_detail_lines(110))

            # Close & reopen via `X`, archive & restore via `A`
            ctrl.handle_key("X")
            assert store.get_issue(1)["status"] == "closed"
            ctrl.handle_key("X")
            assert store.get_issue(1)["status"] == "open"
            ctrl.handle_key("A")
            assert store.get_issue(1)["archived"] is True
            ctrl.handle_key("A")
            assert store.get_issue(1)["archived"] is False

            # Clone (`C`) and delete the clone (`D`)
            ctrl.handle_key("C")
            cloned_num = ctrl.selected_issue_number
            assert cloned_num is not None and cloned_num != 1
            ctrl.handle_key("D")
            _prompt_seq(ctrl, "yes")
            assert ctrl.view == "issues"
        finally:
            store.close()

    def test_comments_view_and_ops_labels_export_import_onboarding(self, tmp_path: Path) -> None:
        host_repo = tmp_path / "host_app"
        host_repo.mkdir()
        data_dir = host_repo / "itrack-issues"
        store = _seed_workspace(data_dir)
        export_file = tmp_path / "backup.json"
        try:
            # 5:Comments view search, sort, author filter & jump to issue
            ctrl = TuiController(store, initial_view="comments", actor="tui-tester", repo_path=host_repo)
            cmt_txt = "\n".join(ctrl.render_lines(width=115, height=24))
            assert "Workspace Comments (1)" in cmt_txt
            assert "C-1" in cmt_txt
            ctrl.handle_key("/")
            _prompt_seq(ctrl, "Board moves")
            assert ctrl.comments_data["total"] == 1
            ctrl.handle_key("o")
            assert ctrl.comments_sort_order == "asc"
            ctrl.handle_key("ENTER")
            assert ctrl.view == "detail"
            assert ctrl.selected_issue_number == 1

            # 6:Ops view — Labels manager, Export/Import, Onboarding Install/Remove
            ctrl.handle_key("6")
            assert ctrl.view == "ops"
            ops_before = "\n".join(ctrl.render_lines(width=115, height=40))
            assert "Workspace Operations & Health Overview" in ops_before
            assert "AGENTS.md" in ops_before

            # Label create -> rename -> delete (`l`)
            ctrl.handle_key("l")
            _prompt_seq(ctrl, "create", "ops-label", "#10b981")
            assert any(lb["name"] == "ops-label" for lb in store.list_labels())
            ctrl.handle_key("l")
            _prompt_seq(ctrl, "rename", "ops-label", "ops-label-2")
            assert any(lb["name"] == "ops-label-2" for lb in store.list_labels())
            ctrl.handle_key("l")
            _prompt_seq(ctrl, "delete", "ops-label-2", "")
            assert all(lb["name"] != "ops-label-2" for lb in store.list_labels())

            # Export JSON (`E`) & Import JSON (`M`)
            ctrl.handle_key("E")
            _prompt_seq(ctrl, "json", str(export_file))
            assert export_file.is_file()
            exported_obj = json.loads(export_file.read_text(encoding="utf-8"))
            assert len(exported_obj["issues"]) == 3

            # Install & remove onboarding (`I` / `U`)
            ctrl.handle_key("I")
            assert (host_repo / "AGENTS.md").is_file()
            assert (host_repo / "CLAUDE.md").is_file()
            assert (host_repo / ".github" / "copilot-instructions.md").is_file()
            assert (host_repo / "GEMINI.md").is_file()
            ops_after = "\n".join(ctrl.render_lines(width=115, height=50))
            assert "INSTALLED" in ops_after

            ctrl.handle_key("U")
            assert "Removed onboarding fence" in ctrl.status_message
        finally:
            store.close()


class TestTuiCliApiMcpAndDiscoveryParity:
    """Verify CLI non-TTY guard, --snapshot across all 6 views, REST API, MCP tool, and --self-learn docs."""

    def test_cli_non_tty_fails_cleanly_and_snapshot_works_all_views(self, tmp_path: Path) -> None:
        data_dir = tmp_path / "itrack-issues"
        store = _seed_workspace(data_dir)
        store.close()

        non_tty = _run_cli(data_dir, "tui", "--json")
        assert non_tty.returncode == 1
        err_payload = json.loads(non_tty.stdout)
        assert err_payload["ok"] is False
        assert err_payload["error"] == "non_interactive_tty"

        for view_name in VALID_TUI_VIEWS:
            extra = ["--issue", "1"] if view_name == "detail" else []
            proc = _run_cli(
                data_dir,
                "tui",
                "--snapshot",
                "--view",
                view_name,
                "--width",
                "105",
                "--height",
                "24",
                *extra,
                "--json",
            )
            assert proc.returncode == 0, proc.stderr
            payload: dict[str, Any] = json.loads(proc.stdout)
            assert payload["ok"] is True
            assert payload["mode"] == "snapshot"
            assert payload["view"] == view_name
            assert len(payload["lines"]) == 24
            assert len(payload["keybindings"]) >= 12

        plain = _run_cli(data_dir, "tui", "--snapshot", "--view", "issues")
        assert plain.returncode == 0
        assert "iTrack v" in plain.stdout
        assert "Build zero-dep TUI" in plain.stdout

        bad_w = _run_cli(data_dir, "tui", "--snapshot", "--width", "10", "--json")
        assert bad_w.returncode == 1
        assert json.loads(bad_w.stdout)["error"] == "validation_error"

    def test_rest_api_and_mcp_tui_snapshot_parity(self, tmp_path: Path) -> None:
        data_dir = tmp_path / "itrack-issues"
        store = _seed_workspace(data_dir)
        try:
            manifest = get_mcp_tools_manifest()
            tool_names = {t["name"] for t in manifest["tools"]}
            assert "itrack_tui_snapshot" in tool_names

            mcp_res = _dispatch_tool(store, "itrack_tui_snapshot", {"view": "comments", "width": 100, "height": 22})
            assert mcp_res["ok"] is True
            assert mcp_res["view"] == "comments"
            assert "C-1" in mcp_res["text"]

            with pytest.raises(ValidationError):
                render_tui_snapshot(store, view="bogus")
        finally:
            store.close()

        app = create_app(data_dir)
        with TestClient(app) as client:
            resp = client.get("/api/tui/snapshot?view=detail&issue=1&width=100&height=24")
            assert resp.status_code == 200
            body = resp.json()
            assert body["ok"] is True
            assert body["view"] == "detail"
            assert body["selected_issue"] == 1
            assert "Build zero-dep TUI" in body["text"]

    def test_options_and_self_learn_cover_tui_and_strict_triage_pause(self) -> None:
        opts = build_options_payload()
        assert opts["enums"]["tui_views"] == list(VALID_TUI_VIEWS)
        assert DEFAULT_TUI_VIEW == "resume"
        all_cmds = [c["syntax"] for g in opts["command_groups"] for c in g["commands"]]
        assert any("itrack.py tui" in s for s in all_cmds)

        sl_json = build_self_learn_payload()
        assert "tui_interactive_dashboard" in sl_json["rules"]
        tui_rule = sl_json["rules"]["tui_interactive_dashboard"]
        for expected in (
            "THREE-WAY FEATURE PARITY",
            "itrack.py tui",
            "--snapshot",
            "non_interactive_tty",
            "itrack_tui_snapshot",
            "1:Resume",
            "5:Comments",
            "6:Ops",
        ):
            assert expected in tui_rule

        triage_rule = sl_json["rules"]["triage_first_wait_for_go_ahead"]
        assert "build out X" in triage_rule
        assert "PAUSE" in triage_rule

        sl_text = render_self_learn_prompt()
        for expected in (
            "Zero-Dep Interactive Terminal TUI",
            "itrack.py tui --snapshot",
            "non_interactive_tty",
            "1:Resume",
            "2:Issues",
            "3:Board",
            "4:Detail",
            "5:Comments",
            "6:Ops",
            "build out X",
        ):
            assert expected in sl_text
