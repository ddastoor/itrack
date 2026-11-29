"""Playwright Browser UI E2E and twin-store differential parity tests for 'todo', sync-points, and multi-agent handoff."""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from playwright.sync_api import Browser, Page, expect

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests.parity_helpers import (  # noqa: E402
    LiveServerContext,
    TwinStoreEnv,
    assert_twin_stores_equal,
    assert_ui_detail_matches_cli,
    assert_ui_list_matches_cli,
    canonicalize_csv_export,
    canonicalize_json_export,
    canonicalize_markdown_export,
    make_png_bytes,
)
from tests.ui_e2e.conftest import LiveUIEnv  # noqa: E402
from tests.unit_and_cli.conftest import CLIRunner  # noqa: E402


@pytest.fixture
def twin_env(tmp_path: Path, browser_instance: Browser) -> Iterator[TwinStoreEnv]:
    """Isolated UI-first + CLI-second twin stores with live ephemeral server cleanup."""
    ui_dir = tmp_path / "ui_twin_store"
    cli_dir = tmp_path / "cli_twin_store"
    png = make_png_bytes()
    with LiveServerContext(ui_dir, browser_instance, png_bytes=png) as srv:
        assert srv.page is not None and srv.context is not None
        env = TwinStoreEnv(
            ui_data_dir=ui_dir,
            cli_data_dir=cli_dir,
            base_url=srv.base_url,
            page=srv.page,
            context=srv.context,
            cli=CLIRunner(cli_dir),
            page_errors=srv.page_errors,
            server_5xx_errors=srv.server_5xx_errors,
            console_errors=srv.console_errors,
        )
        yield env
        assert not env.page_errors, f"Uncaught page errors / native dialogs: {env.page_errors}"
        assert not env.server_5xx_errors, f"Unexpected HTTP 5xx responses: {env.server_5xx_errors}"
        assert not env.console_errors, f"Unexpected browser console errors: {env.console_errors}"


def _set_source_html(page: Page, prefix: str, html_val: str) -> None:
    html_box = page.get_by_test_id(f"{prefix}-html-input")
    if not html_box.is_visible():
        page.get_by_test_id(f"{prefix}-btn-source").click()
        expect(html_box).to_be_visible()
    html_box.fill(html_val)


class TestTodoAndSyncPointBrowserE2E:
    """Browser UI E2E coverage for 'todo' issue type, sync-point UI controls, and CLI <-> UI parity."""

    def test_ui_todo_create_filter_badge_inline_edit_bulk_and_export_parity(
        self, ui_env: LiveUIEnv
    ) -> None:
        page = ui_env.page

        # 0. Features modal reflects 'todo', '+ Todo', new CLI commands, and [SYNC-POINT] across 20 cards
        page.get_by_test_id("nav-features").click()
        expect(page.get_by_test_id("features-view")).to_be_visible()
        expect(page.locator('[data-testid^="feature-item-"]')).to_have_count(20)
        expect(page.get_by_test_id("feature-item-issue-creation")).to_contain_text("+ Todo")
        expect(page.get_by_test_id("feature-item-issue-creation")).to_contain_text("todo add")
        expect(page.get_by_test_id("feature-item-multi-field-filtering")).to_contain_text("todo")
        expect(page.get_by_test_id("feature-item-multi-field-filtering")).to_contain_text("todo list")
        expect(page.get_by_test_id("feature-item-multi-field-filtering")).to_contain_text("find")
        expect(page.get_by_test_id("feature-item-issue-detail-and-lookup")).to_contain_text("[SYNC-POINT]")
        expect(page.get_by_test_id("feature-item-issue-detail-and-lookup")).to_contain_text("context")
        expect(page.get_by_test_id("feature-item-edit-and-workflow")).to_contain_text("Type")
        expect(page.get_by_test_id("feature-item-edit-and-workflow")).to_contain_text("type <N> <TYPE>")
        expect(page.get_by_test_id("feature-item-bulk-operations")).to_contain_text("issue type")
        expect(page.get_by_test_id("feature-item-bulk-operations")).to_contain_text("--type")
        expect(page.get_by_test_id("feature-item-rich-text-comments")).to_contain_text("Append, Sync")
        expect(page.get_by_test_id("feature-item-rich-text-comments")).to_contain_text("append|sync")
        page.get_by_test_id("btn-close-features").click()
        expect(page.get_by_test_id("features-view")).to_be_hidden()

        # 1. Verify + New Issue defaults to 'task' while + Todo defaults to 'todo'
        page.get_by_test_id("btn-new-issue").click()
        expect(page.get_by_test_id("create-issue-modal")).to_be_visible()
        expect(page.get_by_test_id("create-type-select")).to_have_value("task")
        page.get_by_test_id("btn-create-cancel").click()
        expect(page.get_by_test_id("create-issue-modal")).to_be_hidden()

        page.get_by_test_id("btn-new-todo").click()
        expect(page.get_by_test_id("create-issue-modal")).to_be_visible()
        expect(page.get_by_test_id("create-type-select")).to_have_value("todo")
        page.get_by_test_id("create-summary-input").fill("UI Quick Todo #1")
        _set_source_html(page, "create-desc", "<p>Actionable <strong>todo</strong> checklist.</p>")
        page.get_by_test_id("btn-create-submit").click()
        expect(page.get_by_test_id("create-issue-modal")).to_be_hidden()

        # Verify detail badge, CSS class, inline selector, and CLI parity
        expect(page.get_by_test_id("detail-number")).to_have_text("#1")
        expect(page.get_by_test_id("detail-type")).to_have_text("todo")
        assert "type-todo" in (page.get_by_test_id("detail-type").get_attribute("class") or "")
        expect(page.get_by_test_id("detail-type-select")).to_have_value("todo")
        assert ui_env.cli.run_json("show", "1")["issue_type"] == "todo"

        # 2. Seed #2 (task) and #3 (bug) via CLI -> verify list badges and filter-type='todo'
        ui_env.cli.run_json("create", "--summary", "Task Two", "--description", "<p>Task body</p>", "--type", "task")
        ui_env.cli.run_json("create", "--summary", "Bug Three", "--description", "<p>Bug body</p>", "--type", "bug")

        page.get_by_test_id("btn-back-to-list").click()
        expect(page.get_by_test_id("issue-type-1")).to_have_text("todo")
        assert "type-todo" in (page.get_by_test_id("issue-type-1").get_attribute("class") or "")
        todo_bg = page.get_by_test_id("issue-type-1").evaluate("el => getComputedStyle(el).backgroundColor")
        task_bg = page.get_by_test_id("issue-type-2").evaluate("el => getComputedStyle(el).backgroundColor")
        assert todo_bg != task_bg

        page.get_by_test_id("filter-type").select_option("todo")
        expect(page.get_by_test_id("issue-row-1")).to_be_visible()
        expect(page.get_by_test_id("issue-row-2")).to_have_count(0)
        expect(page.get_by_test_id("issue-row-3")).to_have_count(0)
        cli_todo_list = ui_env.cli.run_json("todo", "list")
        assert [i["number"] for i in cli_todo_list["items"]] == [1]
        assert [i["number"] for i in ui_env.cli.run_json("list", "--type", "todo")["items"]] == [1]

        # 3. Inline detail-type-select transitions task -> todo, error revert, and edit-type-select todo -> improvement
        page.get_by_test_id("btn-reset-filters").click()
        expect(page.get_by_test_id("issue-row-2")).to_be_visible()
        page.get_by_test_id("issue-summary-2").click()
        expect(page.get_by_test_id("detail-type-select")).to_have_value("task")

        page.get_by_test_id("detail-type-select").select_option("todo")
        expect(page.get_by_test_id("detail-type")).to_have_text("todo")
        assert "type-todo" in (page.get_by_test_id("detail-type").get_attribute("class") or "")
        assert ui_env.cli.run_json("show", "2")["issue_type"] == "todo"

        # One-shot PATCH 400 error reverts detail-type-select back to 'todo'
        def _fail_type_patch(route):
            route.fulfill(
                status=400,
                content_type="application/json",
                body=json.dumps({"error": "validation_error", "message": "Simulated type error"}),
            )
            page.unroute("**/api/issues/2", _fail_type_patch)

        page.route("**/api/issues/2", _fail_type_patch)
        page.get_by_test_id("detail-type-select").select_option("bug")
        expect(page.get_by_test_id("global-error-banner")).to_be_visible()
        expect(page.get_by_test_id("detail-type-select")).to_have_value("todo")
        page.locator("#btn-dismiss-global-error").click()

        # Transition from todo -> improvement via Edit form
        page.get_by_test_id("btn-edit-issue").click()
        page.get_by_test_id("edit-type-select").select_option("improvement")
        page.get_by_test_id("btn-edit-save").click()
        expect(page.get_by_test_id("detail-type")).to_have_text("improvement")
        expect(page.get_by_test_id("detail-type-select")).to_have_value("improvement")
        assert ui_env.cli.run_json("show", "2")["issue_type"] == "improvement"

        # 4. Bulk type update in UI (#2 and #3 -> todo) + CLI parity
        page.get_by_test_id("btn-back-to-list").click()
        page.get_by_test_id("issue-checkbox-2").check()
        page.get_by_test_id("issue-checkbox-3").check()
        expect(page.get_by_test_id("bulk-actions-bar")).to_be_visible()
        page.get_by_test_id("bulk-type-select").select_option("todo")
        page.get_by_test_id("btn-bulk-apply").click()

        expect(page.get_by_test_id("bulk-type-select")).to_have_value("")
        expect(page.get_by_test_id("issue-type-2")).to_have_text("todo")
        expect(page.get_by_test_id("issue-type-3")).to_have_text("todo")
        assert [i["number"] for i in ui_env.cli.run_json("todo", "list")["items"]] == [1, 2, 3]

        # 5. Export filtered 'todo' issues in UI (Markdown) matches CLI export
        page.get_by_test_id("filter-type").select_option("todo")
        expect(page.get_by_test_id("pagination-total-count")).to_have_text("3")
        page.get_by_test_id("nav-export-import").click()
        page.get_by_test_id("export-scope-select").select_option("filtered")
        page.get_by_test_id("export-format-select").select_option("markdown")
        page.get_by_test_id("btn-export-submit").click()
        preview = page.get_by_test_id("export-preview-output")
        expect(preview).to_have_value(re.compile(r"^# iTrack Issues Export", re.S))
        ui_md = preview.input_value()
        cli_md = ui_env.cli.run_ok("export", "--format", "markdown", "--type", "todo", "--exclude-archived").stdout
        assert canonicalize_markdown_export(ui_md) == canonicalize_markdown_export(cli_md)
        assert "**Type:** `todo`" in ui_md

    def test_ui_sync_point_banner_template_checkbox_and_multi_agent_ui_handoff(
        self, tmp_path: Path, ui_env: LiveUIEnv
    ) -> None:
        page = ui_env.page
        trace_log = tmp_path / "agent_a_trace.log"
        trace_log.write_text("TRACE line 1\n", encoding="utf-8")

        # Agent A seeds 'todo' #1 with attachment and a normal progress comment
        ui_env.cli.run_json(
            "--actor",
            "agent-alpha",
            "todo",
            "add",
            "--summary",
            "Sync-point UI handoff test",
            "--description",
            "<p>Check UI sync-point banner and badges.</p>",
            "--attach",
            str(trace_log),
        )
        ui_env.cli.run_json(
            "--actor",
            "agent-alpha",
            "comment",
            "add",
            "1",
            "--body",
            "<p>Normal progress update without sync marker.</p>",
        )

        page.reload(wait_until="networkidle")
        page.get_by_test_id("issue-summary-1").click()

        # Banner hidden when no [SYNC-POINT] exists
        expect(page.get_by_test_id("detail-sync-point-banner")).to_be_hidden()
        expect(page.get_by_test_id("comment-sync-badge-1")).to_have_count(0)

        # Insert [SYNC-POINT] template auto-checks checkbox & posts sync-point comment #2
        page.get_by_test_id("comment-author-input").fill("ui-reviewer")
        page.get_by_test_id("btn-insert-sync-template").click()
        expect(page.get_by_test_id("comment-sync-point-checkbox")).to_be_checked()
        expect(page.get_by_test_id("new-comment-editor")).to_contain_text("[SYNC-POINT]")
        page.get_by_test_id("btn-add-comment").click()

        expect(page.get_by_test_id("comment-sync-point-checkbox")).not_to_be_checked()
        expect(page.get_by_test_id("comment-item-2")).to_be_visible()
        expect(page.get_by_test_id("comment-sync-badge-2")).to_be_visible()
        assert "comment-sync" in (page.get_by_test_id("comment-item-2").get_attribute("class") or "")
        expect(page.get_by_test_id("detail-sync-point-banner")).to_be_visible()
        expect(page.get_by_test_id("detail-sync-point-meta")).to_contain_text("Comment #2 by ui-reviewer")

        # Checking comment-sync-point-checkbox without typing [SYNC-POINT] triggers /comments/sync
        _set_source_html(page, "new-comment", "<p>Second handoff without manual tag</p>")
        page.get_by_test_id("comment-sync-point-checkbox").check()
        page.get_by_test_id("btn-add-comment").click()

        expect(page.get_by_test_id("comment-sync-badge-3")).to_be_visible()
        expect(page.get_by_test_id("detail-sync-point-meta")).to_contain_text("Comment #3")
        expect(page.get_by_test_id("detail-sync-point-body")).to_contain_text("Second handoff without manual tag")

        # CLI `comment sync --replace-latest --status resolved` updates #3 -> UI reload & CLI context agree 100%
        ui_env.cli.run_json(
            "--actor",
            "agent-beta",
            "comment",
            "sync",
            "1",
            "--replace-latest",
            "--body",
            "<p>Agent B resumed and resolved #1 cleanly.</p>",
            "--status",
            "resolved",
        )
        page.reload(wait_until="networkidle")
        page.get_by_test_id("issue-summary-1").click()
        expect(page.get_by_test_id("detail-status")).to_have_text("resolved")
        expect(page.get_by_test_id("detail-sync-point-meta")).to_contain_text("Comment #3")
        expect(page.get_by_test_id("detail-sync-point-body")).to_contain_text("Agent B resumed and resolved #1 cleanly.")
        expect(page.get_by_test_id("comment-edited-indicator-3")).to_be_visible()

        ctx = ui_env.cli.run_json("context", "1")
        assert ctx["sync_point_count"] == 2
        assert ctx["latest_sync_point"]["id"] == 3
        assert "Agent B resumed" in ctx["latest_sync_point"]["body_text"]

    def test_twin_store_differential_parity_todo_and_sync_points(
        self, tmp_path: Path, twin_env: TwinStoreEnv
    ) -> None:
        page = twin_env.page

        # 1. Create #1 via + Todo (UI) vs `todo add` (CLI)
        page.get_by_test_id("btn-new-todo").click()
        page.get_by_test_id("create-summary-input").fill("Twin Todo 1")
        _set_source_html(page, "create-desc", "<p>Todo twin body</p>")
        page.get_by_test_id("btn-create-submit").click()
        expect(page.get_by_test_id("issue-detail-view")).to_be_visible()

        cli_1 = twin_env.cli.run_json(
            "todo", "add", "--summary", "Twin Todo 1", "--description", "<p>Todo twin body</p>"
        )
        assert_ui_detail_matches_cli(page, cli_1)
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="twin-todo-create-1")

        # 2. Create #2 as default task via + New Issue (UI) vs `create` (CLI)
        page.get_by_test_id("btn-back-to-list").click()
        page.get_by_test_id("btn-new-issue").click()
        page.get_by_test_id("create-summary-input").fill("Twin Task 2")
        _set_source_html(page, "create-desc", "<p>Task twin body</p>")
        page.get_by_test_id("btn-create-submit").click()
        expect(page.get_by_test_id("issue-detail-view")).to_be_visible()

        cli_2 = twin_env.cli.run_json(
            "create", "--summary", "Twin Task 2", "--description", "<p>Task twin body</p>"
        )
        assert_ui_detail_matches_cli(page, cli_2)
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="twin-task-create-2")

        # 3. Filter type='todo' (UI) vs `todo list` (CLI)
        page.get_by_test_id("btn-back-to-list").click()
        page.get_by_test_id("filter-type").select_option("todo")
        assert_ui_list_matches_cli(page, twin_env.cli.run_json("todo", "list"))
        page.get_by_test_id("btn-reset-filters").click()

        # 4. Inline detail-type-select (UI) vs `type 2 todo` (CLI)
        page.get_by_test_id("issue-summary-2").click()
        page.get_by_test_id("detail-type-select").select_option("todo")
        expect(page.get_by_test_id("detail-type")).to_have_text("todo")
        assert_ui_detail_matches_cli(page, twin_env.cli.run_json("type", "2", "todo"))
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="twin-inline-type-2")

        # 5. Edit form edit-type-select (UI) vs `edit 2 --type improvement` (CLI)
        page.get_by_test_id("btn-edit-issue").click()
        page.get_by_test_id("edit-type-select").select_option("improvement")
        page.get_by_test_id("btn-edit-save").click()
        expect(page.get_by_test_id("detail-type")).to_have_text("improvement")
        assert_ui_detail_matches_cli(page, twin_env.cli.run_json("edit", "2", "--type", "improvement"))
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="twin-edit-type-2")

        # 6. Bulk type update (UI) vs `bulk update 1 2 --type todo` (CLI)
        page.get_by_test_id("btn-back-to-list").click()
        page.get_by_test_id("issue-checkbox-1").check()
        page.get_by_test_id("issue-checkbox-2").check()
        page.get_by_test_id("bulk-type-select").select_option("todo")
        page.get_by_test_id("btn-bulk-apply").click()
        expect(page.get_by_test_id("issue-type-2")).to_have_text("todo")
        twin_env.cli.run_json("bulk", "update", "1", "2", "--type", "todo")
        assert_ui_list_matches_cli(page, twin_env.cli.run_json("list"))
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="twin-bulk-type-todo")

        # 7. Sync-point comment via UI checkbox vs `comment sync 1` (CLI)
        page.get_by_test_id("issue-summary-1").click()
        _set_source_html(page, "new-comment", "<p>Handoff state verified</p>")
        page.get_by_test_id("comment-sync-point-checkbox").check()
        page.get_by_test_id("btn-add-comment").click()
        expect(page.get_by_test_id("detail-sync-point-banner")).to_be_visible()

        twin_env.cli.run_json("comment", "sync", "1", "--body", "<p>Handoff state verified</p>")
        assert_ui_detail_matches_cli(page, twin_env.cli.run_json("show", "1"))
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="twin-sync-point-comment")

        # 8. Export JSON/CSV/Markdown parity for 'todo' + [SYNC-POINT]
        page.get_by_test_id("nav-export-import").click()
        page.get_by_test_id("export-scope-select").select_option("all")
        preview = page.get_by_test_id("export-preview-output")
        for fmt in ("json", "csv", "markdown"):
            page.get_by_test_id("export-format-select").select_option(fmt)
            with page.expect_download():
                page.get_by_test_id("btn-export-submit").click()
            expect(preview).to_have_value(re.compile(r"\S+", re.S))
            ui_out = preview.input_value()
            cli_out = twin_env.cli.run_ok("export", "--format", fmt).stdout
            if fmt == "json":
                assert canonicalize_json_export(ui_out) == canonicalize_json_export(cli_out)
            elif fmt == "csv":
                assert canonicalize_csv_export(ui_out) == canonicalize_csv_export(cli_out)
            else:
                assert canonicalize_markdown_export(ui_out) == canonicalize_markdown_export(cli_out)
