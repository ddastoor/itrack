"""UI-First Twin-Store Differential Parity Playwright + CLI test suite (Spec Sections 1-7)."""

from __future__ import annotations

import base64
import json
import re
import sys
import time
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Browser, Locator, Page, expect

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
    make_binary_bytes,
    make_pdf_bytes,
    make_png_bytes,
    normalize_snapshot_for_reimport,
    snapshot_store,
    wait_img_loaded,
)
from tests.unit_and_cli.conftest import CLIRunner  # noqa: E402


@pytest.fixture
def twin_env(tmp_path: Path, browser_instance: Browser) -> Iterator[TwinStoreEnv]:
    """Yield isolated UI-first + CLI-second twin stores with live server cleanup."""
    ui_dir = tmp_path / "ui_data_dir"
    cli_dir = tmp_path / "cli_data_dir"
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


def _download_via_click(page: Page, locator: Locator, dest: Path) -> bytes:
    with page.expect_download() as dl_info:
        locator.click()
    dl_info.value.save_as(str(dest))
    return dest.read_bytes()


def _create_issue_ui_first_then_cli(
    env: TwinStoreEnv,
    *,
    summary: str,
    description_html_or_md: str,
    status: str = "open",
    priority: str = "medium",
    issue_type: str = "task",
    labels: str = "",
    assignee: str = "",
    reporter: str = "",
    milestone: str = "",
    due_date: str = "",
    rel_type: str = "",
    rel_target: str = "",
) -> dict[str, Any]:
    """Create a deterministic issue in UI first via HTML source mode, then mirror via CLI."""
    page = env.page
    if page.get_by_test_id("issue-detail-view").is_visible():
        page.get_by_test_id("btn-back-to-list").click()
        expect(page.get_by_test_id("issue-list-table")).to_be_visible()

    page.get_by_test_id("btn-new-issue").click()
    expect(page.get_by_test_id("create-issue-modal")).to_be_visible()
    page.get_by_test_id("create-summary-input").fill(summary)
    page.get_by_test_id("create-status-select").select_option(status)
    page.get_by_test_id("create-priority-select").select_option(priority)
    page.get_by_test_id("create-type-select").select_option(issue_type)
    if labels:
        page.get_by_test_id("create-labels-input").fill(labels)
    if assignee:
        page.get_by_test_id("create-assignee-input").fill(assignee)
    if reporter:
        page.get_by_test_id("create-reporter-input").fill(reporter)
    if milestone:
        page.get_by_test_id("create-milestone-input").fill(milestone)
    if due_date:
        page.get_by_test_id("create-due-date-input").fill(due_date)
    if rel_type and rel_target:
        page.get_by_test_id("create-rel-type-select").select_option(rel_type)
        page.get_by_test_id("create-rel-target-input").fill(rel_target)

    _set_source_html(page, "create-desc", description_html_or_md)
    page.get_by_test_id("btn-create-submit").click()
    expect(page.get_by_test_id("create-issue-modal")).to_be_hidden()
    expect(page.get_by_test_id("issue-detail-view")).to_be_visible()

    cli_args: list[str] = [
        "create",
        "--summary",
        summary,
        "--description",
        description_html_or_md,
        "--status",
        status,
        "--priority",
        priority,
        "--type",
        issue_type,
    ]
    if labels:
        cli_args.extend(["--labels", labels])
    if assignee:
        cli_args.extend(["--assignee", assignee])
    if reporter:
        cli_args.extend(["--reporter", reporter])
    if milestone:
        cli_args.extend(["--milestone", milestone])
    if due_date:
        cli_args.extend(["--due-date", due_date])
    if rel_type and rel_target:
        cli_args.extend(["--link", f"{rel_type}:{rel_target}"])

    return env.cli.run_json(*cli_args)


class TestUIFirstTwinStoreDifferentialParity:
    """Comprehensive UI-First -> CLI-Second differential parity suite across Spec Sections 1-7."""

    def test_twin_store_issue_creation_richtext_attachments_and_validation_parity(
        self, tmp_path: Path, twin_env: TwinStoreEnv
    ) -> None:
        page = twin_env.page
        png_bytes = make_png_bytes()
        png_file = tmp_path / "inline_shot.png"
        png_file.write_bytes(png_bytes)
        txt_file = tmp_path / "discarded.txt"
        txt_file.write_text("Discard before submit", encoding="utf-8")
        pdf_bytes = make_pdf_bytes("Design Doc")
        pdf_file = tmp_path / "design.pdf"
        pdf_file.write_bytes(pdf_bytes)
        bin_bytes = make_binary_bytes(7)
        bin_file = tmp_path / "trace.bin"
        bin_file.write_bytes(bin_bytes)

        # 1. Validation failures parity (UI first, then CLI)
        page.get_by_test_id("btn-new-issue").click()
        expect(page.get_by_test_id("create-issue-modal")).to_be_visible()

        for bad_summary in ("", "    "):
            page.get_by_test_id("create-summary-input").fill(bad_summary)
            _set_source_html(page, "create-desc", "<p>Valid body</p>")
            page.get_by_test_id("btn-create-submit").click()
            expect(page.get_by_test_id("create-validation-error")).to_be_visible()
            assert twin_env.cli.run("create", "--summary", bad_summary, "--description", "<p>Valid body</p>", "--json").returncode == 1
            assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step=f"bad-summary-{bad_summary!r}")

        for bad_desc in ("", "   ", "<p>   </p>", "<script>alert(1)</script>"):
            page.get_by_test_id("create-summary-input").fill("Valid summary")
            _set_source_html(page, "create-desc", bad_desc)
            page.get_by_test_id("btn-create-submit").click()
            expect(page.get_by_test_id("create-validation-error")).to_be_visible()
            assert twin_env.cli.run("create", "--summary", "Valid summary", "--description", bad_desc, "--json").returncode == 1
            assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step=f"bad-desc-{bad_desc!r}")

        page.get_by_test_id("btn-create-cancel").click()
        expect(page.get_by_test_id("create-issue-modal")).to_be_hidden()

        # 2. Issue #1: Minimal mandatory fields only (task, medium, open; reporter=None)
        page.get_by_test_id("btn-new-issue").click()
        page.get_by_test_id("create-summary-input").fill("Minimal mandatory issue")
        page.get_by_test_id("create-desc-editor").fill("Plain mandatory body")
        page.get_by_test_id("btn-create-submit").click()
        expect(page.get_by_test_id("create-issue-modal")).to_be_hidden()

        cli_1 = twin_env.cli.run_json("create", "--summary", "Minimal mandatory issue", "--description", "Plain mandatory body")
        assert cli_1["reporter"] is None
        assert cli_1["activity"][0]["actor"] == "anonymous"
        assert_ui_detail_matches_cli(page, cli_1)
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="create-issue-1-minimal")

        # 3. Issue #2: HTML source mode + XSS neutralization (feature, high, blocked)
        source_html_payload = (
            "<h2>Source Heading</h2>"
            "<p><strong>B</strong> <em>I</em> <u>U</u> <s>S</s> <code>x=1</code></p>"
            "<pre><code>def ok():\n    return 1</code></pre>"
            "<blockquote>Quoted source</blockquote>"
            "<ul><li>U1</li></ul><ol><li>O1</li></ol>"
            '<p><a href="mailto:eng@example.com">Mail</a> '
            '<a href="javascript:window.__xss=1">BadJS</a></p>'
            "<script>window.__xss=1;</script>"
            '<img src="bad" onerror="window.__xss=1" />'
        )
        cli_2_src = _create_issue_ui_first_then_cli(
            twin_env,
            summary="HTML source and XSS parity",
            description_html_or_md=source_html_payload,
            status="blocked",
            priority="high",
            issue_type="feature",
        )
        assert page.evaluate("() => Boolean(window.__xss)") is False
        assert_ui_detail_matches_cli(page, cli_2_src)
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="create-issue-2-html-source-xss")

        # 4. Issue #3: WYSIWYG Code Block button (improvement, low, resolved)
        page.get_by_test_id("btn-back-to-list").click()
        page.get_by_test_id("btn-new-issue").click()
        page.get_by_test_id("create-summary-input").fill("WYSIWYG codeblock issue")
        page.get_by_test_id("create-type-select").select_option("improvement")
        page.get_by_test_id("create-priority-select").select_option("low")
        page.get_by_test_id("create-status-select").select_option("resolved")
        page.get_by_test_id("create-desc-editor").click()
        page.get_by_test_id("create-desc-btn-codeblock").click()
        page.get_by_test_id("btn-create-submit").click()
        expect(page.get_by_test_id("create-issue-modal")).to_be_hidden()

        cli_3_cb = twin_env.cli.run_json(
            "create",
            "--summary",
            "WYSIWYG codeblock issue",
            "--description",
            "```\ncode block\n```",
            "--type",
            "improvement",
            "--priority",
            "low",
            "--status",
            "resolved",
        )
        assert_ui_detail_matches_cli(page, cli_3_cb)
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="create-issue-3-codeblock")

        # 5. Issue #4: WYSIWYG Blockquote button + initial closed status (bug, medium, closed)
        page.get_by_test_id("btn-back-to-list").click()
        page.get_by_test_id("btn-new-issue").click()
        page.get_by_test_id("create-summary-input").fill("Initially closed quote issue")
        page.get_by_test_id("create-type-select").select_option("bug")
        page.get_by_test_id("create-priority-select").select_option("medium")
        page.get_by_test_id("create-status-select").select_option("closed")
        page.get_by_test_id("create-desc-editor").click()
        page.get_by_test_id("create-desc-btn-quote").click()
        page.keyboard.type("Quoted block")
        page.get_by_test_id("btn-create-submit").click()
        expect(page.get_by_test_id("create-issue-modal")).to_be_hidden()

        cli_4_qt = twin_env.cli.run_json(
            "create",
            "--summary",
            "Initially closed quote issue",
            "--description",
            "> Quoted block",
            "--type",
            "bug",
            "--priority",
            "medium",
            "--status",
            "closed",
        )
        assert cli_4_qt["closed_at"] is not None
        assert_ui_detail_matches_cli(page, cli_4_qt)
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="create-issue-4-closed-quote")

        # 6. Issue #5: Full metadata + WYSIWYG toolbar + link/image popovers + staged attachments (3 -> remove 1 -> submit 2)
        page.get_by_test_id("btn-back-to-list").click()
        page.get_by_test_id("btn-new-issue").click()
        page.get_by_test_id("create-summary-input").fill("Full WYSIWYG and attachments")
        page.get_by_test_id("create-status-select").select_option("in_progress")
        page.get_by_test_id("create-priority-select").select_option("critical")
        page.get_by_test_id("create-type-select").select_option("bug")
        page.get_by_test_id("create-labels-input").fill("backend, auth")
        page.get_by_test_id("create-assignee-input").fill("alice")
        page.get_by_test_id("create-reporter-input").fill("bob")
        page.get_by_test_id("create-milestone-input").fill("M1")
        page.get_by_test_id("create-due-date-input").fill("2026-12-20")
        page.get_by_test_id("create-rel-type-select").select_option("blocks")
        page.get_by_test_id("create-rel-target-input").fill("1")

        ed = page.get_by_test_id("create-desc-editor")
        ed.click()
        page.get_by_test_id("create-desc-heading-level").select_option("h1")
        page.get_by_test_id("create-desc-btn-heading").click()
        page.keyboard.type("Toolbar Heading")
        page.keyboard.press("Enter")

        page.get_by_test_id("create-desc-btn-ul").click()
        page.keyboard.type("Bullet one")
        page.keyboard.press("Enter")
        page.keyboard.press("Enter")

        page.get_by_test_id("create-desc-btn-ol").click()
        page.keyboard.type("Ordered one")
        page.keyboard.press("Enter")
        page.keyboard.press("Enter")

        page.get_by_test_id("create-desc-btn-bold").click()
        page.keyboard.type("Bold")
        page.get_by_test_id("create-desc-btn-bold").click()
        page.keyboard.type(" ")
        page.get_by_test_id("create-desc-btn-italic").click()
        page.keyboard.type("Italic")
        page.get_by_test_id("create-desc-btn-italic").click()
        page.keyboard.type(" ")
        page.get_by_test_id("create-desc-btn-underline").click()
        page.keyboard.type("Under")
        page.get_by_test_id("create-desc-btn-underline").click()
        page.keyboard.type(" ")
        page.get_by_test_id("create-desc-btn-strike").click()
        page.keyboard.type("Strike")
        page.get_by_test_id("create-desc-btn-strike").click()
        page.keyboard.type(" ")
        page.keyboard.type("inline_fn()")
        for _ in range(11):
            page.keyboard.press("Shift+ArrowLeft")
        page.get_by_test_id("create-desc-btn-code").click()
        page.keyboard.type(".")
        page.keyboard.press("Enter")

        page.get_by_test_id("create-desc-btn-link").click()
        page.get_by_test_id("create-desc-link-text").fill("Spec Link")
        page.get_by_test_id("create-desc-link-url").fill("https://example.com/spec")
        page.get_by_test_id("create-desc-link-insert").click()
        page.keyboard.press("Enter")

        # Uploaded inline image
        page.get_by_test_id("create-desc-btn-image").click()
        page.get_by_test_id("create-desc-image-alt").fill("Uploaded PNG")
        page.get_by_test_id("create-desc-image-file").set_input_files(str(png_file))
        expect(ed.locator("img")).to_have_count(1)
        page.keyboard.press("Enter")

        # Data-URI inline image
        b64_uri = f"data:image/png;base64,{base64.b64encode(png_bytes).decode('ascii')}"
        page.get_by_test_id("create-desc-btn-image").click()
        page.get_by_test_id("create-desc-image-src").fill(b64_uri)
        page.get_by_test_id("create-desc-image-alt").fill("Data URI Icon")
        page.get_by_test_id("create-desc-image-insert").click()
        expect(ed.locator("img")).to_have_count(2)
        page.keyboard.press("Enter")

        # URL inline image with blank alt
        page.get_by_test_id("create-desc-btn-image").click()
        page.get_by_test_id("create-desc-image-src").fill("https://example.com/chart.png")
        page.get_by_test_id("create-desc-image-alt").fill("")
        page.get_by_test_id("create-desc-image-insert").click()
        expect(ed.locator("img")).to_have_count(3)

        # Stage 3 attachments, remove txt_file (index 0) prior to submit
        page.get_by_test_id("create-attachments-input").set_input_files([str(txt_file), str(pdf_file), str(bin_file)])
        expect(page.get_by_test_id("create-staged-attachment-2")).to_be_visible()
        page.get_by_test_id("btn-remove-staged-attachment-0").click()
        expect(page.get_by_test_id("create-staged-attachment-0")).to_contain_text("design.pdf")
        expect(page.get_by_test_id("create-staged-attachment-1")).to_contain_text("trace.bin")
        expect(page.get_by_test_id("create-staged-attachment-2")).to_have_count(0)

        page.get_by_test_id("btn-create-submit").click()
        expect(page.get_by_test_id("create-issue-modal")).to_be_hidden()

        cli_5_wy = twin_env.cli.run_json(
            "create",
            "--summary",
            "Full WYSIWYG and attachments",
            "--description",
            "# Toolbar Heading\n\n"
            "- Bullet one\n\n"
            "1. Ordered one\n\n"
            "**Bold** *Italic* <u>Under</u> ~~Strike~~ `inline_fn()`.\n\n"
            "[Spec Link](https://example.com/spec)",
            "--status",
            "in_progress",
            "--priority",
            "critical",
            "--type",
            "bug",
            "--labels",
            "backend, auth",
            "--assignee",
            "alice",
            "--reporter",
            "bob",
            "--milestone",
            "M1",
            "--due-date",
            "2026-12-20",
            "--link",
            "blocks:1",
            "--image",
            str(png_file),
            "--image-alt",
            "Uploaded PNG",
            "--image-url",
            b64_uri,
            "--image-alt",
            "Data URI Icon",
            "--image-url",
            "https://example.com/chart.png",
            "--attach",
            str(pdf_file),
            "--attach",
            str(bin_file),
        )
        assert_ui_detail_matches_cli(page, cli_5_wy)
        assert wait_img_loaded(page.get_by_test_id("detail-description").locator("img").first) > 0
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="create-issue-5-wysiwyg")

        # Verify byte-identical downloads of staged attachments (UI vs CLI)
        dl_dir = tmp_path / "dl_create"
        dl_dir.mkdir()
        ui_pdf = _download_via_click(page, page.get_by_test_id("btn-download-attachment-1"), dl_dir / "ui.pdf")
        ui_bin = _download_via_click(page, page.get_by_test_id("btn-download-attachment-2"), dl_dir / "ui.bin")
        twin_env.cli.run_json("attachment", "download", "5", "1", "--output", str(dl_dir / "cli.pdf"))
        twin_env.cli.run_json("attachment", "download", "5", "2", "--output", str(dl_dir / "cli.bin"))
        assert ui_pdf == (dl_dir / "cli.pdf").read_bytes() == pdf_bytes
        assert ui_bin == (dl_dir / "cli.bin").read_bytes() == bin_bytes

    def test_twin_store_selection_edit_clearing_workflow_labels_and_attachments_parity(
        self, tmp_path: Path, twin_env: TwinStoreEnv
    ) -> None:
        page = twin_env.page
        png_bytes = make_png_bytes(rgb=(37, 99, 235))
        png_file = tmp_path / "diagram.png"
        png_file.write_bytes(png_bytes)
        pdf_bytes = make_pdf_bytes("Architecture")
        pdf_file = tmp_path / "spec.pdf"
        pdf_file.write_bytes(pdf_bytes)
        txt_bytes = b"Initial attachment notes"
        txt_file = tmp_path / "notes.txt"
        txt_file.write_bytes(txt_bytes)
        bin_bytes = make_binary_bytes(19)
        bin_file = tmp_path / "telemetry.bin"
        bin_file.write_bytes(bin_bytes)
        extra_txt = tmp_path / "replacement.txt"
        extra_txt.write_bytes(b"Replacement attachment")

        _create_issue_ui_first_then_cli(
            twin_env,
            summary="Lifecycle Host",
            description_html_or_md="<p>Initial body</p>",
            labels="init",
            assignee="alice",
            reporter="bob",
            milestone="M1",
            due_date="2026-12-01",
        )
        _create_issue_ui_first_then_cli(
            twin_env,
            summary="Secondary Target",
            description_html_or_md="<p>Second body</p>",
        )
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="seed-lifecycle")

        # 1. Selection via list table link, #N jump, and #999 not-found error parity
        page.get_by_test_id("btn-back-to-list").click()
        page.get_by_test_id("issue-summary-2").click()
        assert_ui_detail_matches_cli(page, twin_env.cli.run_json("show", "2"))

        page.get_by_test_id("issue-jump-input").fill("999")
        page.get_by_test_id("btn-issue-jump").click()
        expect(page.get_by_test_id("issue-not-found-error")).to_be_visible()
        assert twin_env.cli.run("show", "999", "--json").returncode == 2
        page.locator("#btn-dismiss-not-found").click()

        page.get_by_test_id("issue-jump-input").fill("#1")
        page.get_by_test_id("btn-issue-jump").click()
        assert_ui_detail_matches_cli(page, twin_env.cli.run_json("show", "1"))

        # 2. Inline Edit Form: edit every field + replace description with inline uploaded image
        page.get_by_test_id("btn-edit-issue").click()
        expect(page.get_by_test_id("edit-issue-form")).to_be_visible()
        page.get_by_test_id("edit-summary-input").fill("Lifecycle Host Edited")
        page.get_by_test_id("edit-status-select").select_option("in_progress")
        page.get_by_test_id("edit-priority-select").select_option("critical")
        page.get_by_test_id("edit-type-select").select_option("feature")
        page.get_by_test_id("edit-assignee-input").fill("dana")
        page.get_by_test_id("edit-reporter-input").fill("carol")
        page.get_by_test_id("edit-milestone-input").fill("M2")
        page.get_by_test_id("edit-due-date-input").fill("2026-12-31")
        page.get_by_test_id("edit-labels-input").fill("zeta, alpha")

        edit_ed = page.get_by_test_id("edit-desc-editor")
        edit_ed.evaluate("el => { el.innerHTML = ''; }")
        page.get_by_test_id("edit-desc-btn-image").click()
        page.get_by_test_id("edit-desc-image-alt").fill("Edited Inline Shot")
        page.get_by_test_id("edit-desc-image-file").set_input_files(str(png_file))
        expect(edit_ed.locator("img")).to_have_count(1)
        page.get_by_test_id("edit-desc-btn-source").click()
        img_tag = page.get_by_test_id("edit-desc-html-input").input_value()
        page.get_by_test_id("edit-desc-html-input").fill(f"<p>Edited <strong>rich</strong> body</p><p>{img_tag}</p>")

        page.get_by_test_id("btn-edit-save").click()
        expect(page.get_by_test_id("edit-issue-form")).to_be_hidden()

        cli_upd = twin_env.cli.run_json(
            "edit",
            "1",
            "--summary",
            "Lifecycle Host Edited",
            "--description",
            "<p>Edited <strong>rich</strong> body</p>",
            "--image",
            str(png_file),
            "--image-alt",
            "Edited Inline Shot",
            "--status",
            "in_progress",
            "--priority",
            "critical",
            "--type",
            "feature",
            "--assignee",
            "dana",
            "--reporter",
            "carol",
            "--milestone",
            "M2",
            "--due-date",
            "2026-12-31",
            "--set-labels",
            "zeta, alpha",
        )
        assert_ui_detail_matches_cli(page, cli_upd)
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="inline-edit-all-fields")

        # 3. Clear optional fields in UI Inline Edit Form -> mirror CLI clear flags
        page.get_by_test_id("btn-edit-issue").click()
        page.get_by_test_id("edit-assignee-input").fill("")
        page.get_by_test_id("edit-reporter-input").fill("")
        page.get_by_test_id("edit-milestone-input").fill("")
        page.get_by_test_id("edit-due-date-input").fill("")
        page.get_by_test_id("edit-labels-input").fill("")
        page.get_by_test_id("btn-edit-save").click()
        expect(page.get_by_test_id("edit-issue-form")).to_be_hidden()

        cli_clr = twin_env.cli.run_json(
            "edit",
            "1",
            "--unassign",
            "--clear-reporter",
            "--clear-milestone",
            "--clear-due-date",
            "--clear-labels",
        )
        assert_ui_detail_matches_cli(page, cli_clr)
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="clear-optional-fields")

        # 4. Status transitions via detail-status-select, Close, Reopen, and quick + Label / chip x
        for st in ("open", "in_progress", "blocked", "resolved"):
            page.get_by_test_id("detail-status-select").select_option(st)
            expect(page.get_by_test_id("detail-status")).to_have_text(st)
            cli_st = twin_env.cli.run_json("status", "1", st)
            assert_ui_detail_matches_cli(page, cli_st)
            assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step=f"status-{st}")

        page.get_by_test_id("btn-close-issue").click()
        expect(page.get_by_test_id("detail-status")).to_have_text("closed")
        assert_ui_detail_matches_cli(page, twin_env.cli.run_json("close", "1"))
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="close-issue")

        page.get_by_test_id("btn-reopen-issue").click()
        expect(page.get_by_test_id("detail-status")).to_have_text("open")
        assert_ui_detail_matches_cli(page, twin_env.cli.run_json("reopen", "1"))
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="reopen-issue")

        for lbl in ("urgent", "backend"):
            page.get_by_test_id("detail-add-label-input").fill(lbl)
            page.get_by_test_id("btn-add-issue-label").click()
            expect(page.get_by_test_id(f"detail-label-chip-{lbl}")).to_be_visible()
            assert_ui_detail_matches_cli(page, twin_env.cli.run_json("edit", "1", "--add-label", lbl))
            assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step=f"quick-add-label-{lbl}")

        page.get_by_test_id("btn-remove-issue-label-urgent").click()
        expect(page.get_by_test_id("detail-label-chip-urgent")).to_have_count(0)
        assert_ui_detail_matches_cli(page, twin_env.cli.run_json("edit", "1", "--remove-label", "urgent"))
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="chip-remove-label")

        # 5. Section 4: Detail Attachments Upload (binary, PDF, text, image with descriptions) + byte downloads
        uploads = [
            (bin_file, bin_bytes, "Binary telemetry dump"),
            (pdf_file, pdf_bytes, "Architecture PDF"),
            (txt_file, txt_bytes, "Release notes text"),
            (png_file, png_bytes, "Diagram PNG"),
        ]
        for idx, (fpath, _raw, desc) in enumerate(uploads, start=1):
            page.get_by_test_id("attachment-file-input").set_input_files(str(fpath))
            page.get_by_test_id("attachment-description-input").fill(desc)
            page.get_by_test_id("btn-upload-attachment").click()
            expect(page.get_by_test_id(f"attachment-item-{idx}")).to_be_visible()
            twin_env.cli.run_json("attachment", "add", "1", str(fpath), "--description", desc)
            assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step=f"upload-{fpath.name}")

        dl_dir = tmp_path / "dl_detail"
        dl_dir.mkdir()
        for idx, (fpath, expected_bytes, _desc) in enumerate(uploads, start=1):
            ui_got = _download_via_click(page, page.get_by_test_id(f"btn-download-attachment-{idx}"), dl_dir / f"ui_{idx}")
            cli_dl = twin_env.cli.run_json("attachment", "download", "1", str(idx), "--output", str(dl_dir / f"cli_{idx}"))
            assert ui_got == Path(cli_dl["output"]).read_bytes() == expected_bytes

        # FTS5 search hit for attachment filename
        assert twin_env.cli.run_json("search", "telemetry")["total"] == 1
        page.get_by_test_id("btn-back-to-list").click()
        page.get_by_test_id("search-input").fill("telemetry")
        page.get_by_test_id("btn-search-submit").click()
        assert_ui_list_matches_cli(page, twin_env.cli.run_json("search", "telemetry"))
        page.get_by_test_id("btn-search-clear").click()

        # 6. Inline Edit Form attachment removal (#3 notes.txt) + addition (replacement.txt)
        page.get_by_test_id("issue-summary-1").click()
        page.get_by_test_id("btn-edit-issue").click()
        page.get_by_test_id("btn-edit-remove-attachment-3").click()
        page.get_by_test_id("edit-attachments-input").set_input_files(str(extra_txt))
        page.get_by_test_id("btn-edit-save").click()
        expect(page.get_by_test_id("attachment-item-3")).to_have_count(0)
        expect(page.get_by_test_id("attachment-item-5")).to_be_visible()

        cli_after_edit_att = twin_env.cli.run_json("edit", "1", "--remove-attachment", "3", "--attach", str(extra_txt))
        assert_ui_detail_matches_cli(page, cli_after_edit_att)
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="edit-form-attachments")

        # 7. Detail Remove button on #1 (telemetry.bin) -> FTS5 scrub & orphan asset cleanup
        page.get_by_test_id("btn-remove-attachment-1").click()
        expect(page.get_by_test_id("attachment-item-1")).to_have_count(0)
        twin_env.cli.run_json("attachment", "remove", "1", "1", "--yes")
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="detail-remove-attachment")

        assert twin_env.cli.run_json("search", "telemetry")["total"] == 0
        page.get_by_test_id("btn-back-to-list").click()
        page.get_by_test_id("search-input").fill("telemetry")
        page.get_by_test_id("btn-search-submit").click()
        assert_ui_list_matches_cli(page, twin_env.cli.run_json("search", "telemetry"))

    def test_twin_store_comments_lifecycle_attachments_edit_delete_parity(
        self, tmp_path: Path, twin_env: TwinStoreEnv
    ) -> None:
        page = twin_env.page
        png_bytes = make_png_bytes(rgb=(220, 38, 38))
        png_file = tmp_path / "cmt_img.png"
        png_file.write_bytes(png_bytes)
        png_alt_file = tmp_path / "cmt_img_v2.png"
        png_alt_file.write_bytes(make_png_bytes(rgb=(5, 150, 105)))
        att_discard = tmp_path / "cmt_discard.txt"
        att_discard.write_text("Discard", encoding="utf-8")
        att_keep = tmp_path / "cmt_keep.txt"
        att_keep.write_text("Keep attachment", encoding="utf-8")
        att_pdf = tmp_path / "cmt_doc.pdf"
        att_pdf.write_bytes(make_pdf_bytes("Comment PDF"))
        att_new = tmp_path / "cmt_added.bin"
        att_new.write_bytes(make_binary_bytes(31))
        att_only = tmp_path / "cmt_only_edit.txt"
        att_only.write_text("Attachment-only edit", encoding="utf-8")

        _create_issue_ui_first_then_cli(
            twin_env,
            summary="Comments Parity Host",
            description_html_or_md="<p>Host issue</p>",
        )

        # 1. Comment 1: default author (blank), WYSIWYG codeblock + staged attachments (2 -> remove 1)
        page.get_by_test_id("new-comment-editor").click()
        page.get_by_test_id("new-comment-btn-codeblock").click()
        page.get_by_test_id("comment-attachments-input").set_input_files([str(att_discard), str(att_keep)])
        expect(page.get_by_test_id("comment-staged-attachment-1")).to_be_visible()
        page.get_by_test_id("btn-remove-comment-staged-attachment-0").click()
        expect(page.get_by_test_id("comment-staged-attachment-0")).to_contain_text("cmt_keep.txt")
        page.get_by_test_id("btn-add-comment").click()
        expect(page.get_by_test_id("comment-item-1")).to_be_visible()

        twin_env.cli.run_json("comment", "add", "1", "--body", "```\ncode block\n```", "--attach", str(att_keep))
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="comment-1-default-author")

        # 2. Comment 2: explicit author 'qa_engineer', rich formatting, links, uploaded + data-URI images, staged PDF
        b64_uri = f"data:image/png;base64,{base64.b64encode(png_bytes).decode('ascii')}"
        page.get_by_test_id("comment-author-input").fill("qa_engineer")
        ed = page.get_by_test_id("new-comment-editor")
        page.get_by_test_id("new-comment-btn-image").click()
        page.get_by_test_id("new-comment-image-alt").fill("Uploaded Comment Img")
        page.get_by_test_id("new-comment-image-file").set_input_files(str(png_file))
        expect(ed.locator("img")).to_have_count(1)
        page.get_by_test_id("new-comment-btn-source").click()
        cmt_img_tag = page.get_by_test_id("new-comment-html-input").input_value()
        page.get_by_test_id("new-comment-html-input").fill(
            "<ul><li>List item</li></ul>"
            "<ol><li>Num item</li></ol>"
            "<p><strong>Bold</strong> <em>Italic</em> <u>Under</u> <s>Strike</s> <code>fn()</code>.</p>"
            "<blockquote>Quote line</blockquote>"
            '<p><a href="https://example.com/rb">Runbook</a></p>'
            f"<p>{cmt_img_tag}</p>"
            f'<p><img src="{b64_uri}" alt="Data Comment Img" /></p>'
        )

        page.get_by_test_id("comment-attachments-input").set_input_files(str(att_pdf))
        page.get_by_test_id("btn-add-comment").click()
        expect(page.get_by_test_id("comment-item-2")).to_be_visible()

        twin_env.cli.run_json(
            "comment",
            "add",
            "1",
            "--author",
            "qa_engineer",
            "--body",
            "- List item\n\n"
            "1. Num item\n\n"
            "**Bold** *Italic* <u>Under</u> ~~Strike~~ `fn()`.\n\n"
            "> Quote line\n\n"
            "[Runbook](https://example.com/rb)",
            "--image",
            str(png_file),
            "--image-alt",
            "Uploaded Comment Img",
            "--image-url",
            b64_uri,
            "--image-alt",
            "Data Comment Img",
            "--attach",
            str(att_pdf),
        )
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="comment-2-explicit-author")

        # 3. Multi-pass inline edit on Comment 2: empty edit rejection -> rich-text/attachment swap -> attachment-only edit
        page.get_by_test_id("btn-edit-comment-2").click()
        _set_source_html(page, "edit-comment-2", "<p>   </p>")
        page.get_by_test_id("btn-save-comment-2").click()
        expect(page.get_by_test_id("edit-comment-error-2")).to_be_visible()
        assert twin_env.cli.run("comment", "edit", "1", "2", "--body", "<p>   </p>", "--json").returncode == 1
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="comment-2-empty-edit-rejected")

        # Pass 1: replace rich text + link + new image + remove PDF (#2) + attach binary
        edit_cmt_ed = page.get_by_test_id("edit-comment-2-editor")
        page.get_by_test_id("edit-comment-2-btn-source").click()
        edit_cmt_ed.evaluate("el => { el.innerHTML = ''; }")
        page.get_by_test_id("edit-comment-2-btn-image").click()
        page.get_by_test_id("edit-comment-2-image-alt").fill("Edited Img V2")
        page.get_by_test_id("edit-comment-2-image-file").set_input_files(str(png_alt_file))
        expect(edit_cmt_ed.locator("img")).to_have_count(1)
        page.get_by_test_id("edit-comment-2-btn-source").click()
        edit_img_tag = page.get_by_test_id("edit-comment-2-html-input").input_value()
        page.get_by_test_id("edit-comment-2-html-input").fill(
            '<p>Edited <strong>cobalt_v2</strong> <u>underline</u> <a href="mailto:qa@example.com">MailQA</a></p>'
            f"<p>{edit_img_tag}</p>"
        )
        page.get_by_test_id("btn-edit-comment-remove-attachment-2").click()
        page.get_by_test_id("edit-comment-attachments-input-2").set_input_files(str(att_new))
        page.get_by_test_id("btn-save-comment-2").click()
        expect(page.get_by_test_id("comment-edited-indicator-2")).to_be_visible()

        twin_env.cli.run_json(
            "comment",
            "edit",
            "1",
            "2",
            "--body",
            '<p>Edited <strong>cobalt_v2</strong> <u>underline</u> <a href="mailto:qa@example.com">MailQA</a></p>',
            "--image",
            str(png_alt_file),
            "--image-alt",
            "Edited Img V2",
            "--remove-attachment",
            "2",
            "--attach",
            str(att_new),
        )
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="comment-2-edit-pass1")

        # Pass 2: attachment-only edit without altering rich-text body
        page.get_by_test_id("btn-edit-comment-2").click()
        page.get_by_test_id("edit-comment-attachments-input-2").set_input_files(str(att_only))
        page.get_by_test_id("btn-save-comment-2").click()
        expect(page.get_by_test_id("comment-attachment-item-4")).to_be_visible()

        twin_env.cli.run_json("comment", "edit", "1", "2", "--attach", str(att_only))
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="comment-2-attachment-only-edit")

        # 4. Delete Comment 2 -> verify FTS scrub & orphan cleanup
        page.get_by_test_id("btn-delete-comment-2").click()
        expect(page.get_by_test_id("comment-item-2")).to_have_count(0)
        twin_env.cli.run_json("comment", "delete", "1", "2", "--yes")
        assert_ui_detail_matches_cli(page, twin_env.cli.run_json("show", "1"))
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="comment-2-deleted")
        assert twin_env.cli.run_json("search", "cobalt_v2")["total"] == 0
        assert twin_env.cli.run_json("search", "cmt_added")["total"] == 0

    def test_twin_store_relationships_labels_clone_archive_bulk_delete_parity(
        self, tmp_path: Path, twin_env: TwinStoreEnv
    ) -> None:
        page = twin_env.page
        shared_file = tmp_path / "shared_clone.txt"
        shared_file.write_text("Shared clone attachment", encoding="utf-8")
        png_file = tmp_path / "clone_inline.png"
        png_file.write_bytes(make_png_bytes(rgb=(99, 102, 241)))

        # Seed 5 issues via UI-first -> CLI-second
        _create_issue_ui_first_then_cli(
            twin_env,
            summary="Source Host",
            description_html_or_md="<p>Source host</p>",
            labels="init",
            reporter="alice",
        )
        page.get_by_test_id("attachment-file-input").set_input_files(str(shared_file))
        page.get_by_test_id("btn-upload-attachment").click()
        expect(page.get_by_test_id("attachment-item-1")).to_be_visible()
        twin_env.cli.run_json("attachment", "add", "1", str(shared_file))
        page.get_by_test_id("btn-edit-issue").click()
        rel_ed = page.get_by_test_id("edit-desc-editor")
        rel_ed.evaluate("el => { el.innerHTML = ''; }")
        page.get_by_test_id("edit-desc-btn-image").click()
        page.get_by_test_id("edit-desc-image-alt").fill("Clone Inline")
        page.get_by_test_id("edit-desc-image-file").set_input_files(str(png_file))
        expect(rel_ed.locator("img")).to_have_count(1)
        page.get_by_test_id("edit-desc-btn-source").click()
        img_tag = page.get_by_test_id("edit-desc-html-input").input_value()
        page.get_by_test_id("edit-desc-html-input").fill(f"<p>Source host</p><p>{img_tag}</p>")
        page.get_by_test_id("btn-edit-save").click()
        twin_env.cli.run_json(
            "edit", "1", "--description", "<p>Source host</p>", "--image", str(png_file), "--image-alt", "Clone Inline"
        )

        for idx in range(2, 6):
            _create_issue_ui_first_then_cli(
                twin_env,
                summary=f"Partner {idx}",
                description_html_or_md=f"<p>Partner body {idx}</p>",
            )
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="seed-5-issues")

        # 1. All 4 relationship types + self/duplicate error handling + removal
        rel_ops = [
            (1, "blocks", 2),
            (2, "blocked_by", 3),
            (3, "relates_to", 4),
            (4, "duplicates", 5),
        ]
        for src, rt, tgt in rel_ops:
            page.get_by_test_id("issue-jump-input").fill(str(src))
            page.get_by_test_id("btn-issue-jump").click()
            expect(page.get_by_test_id("detail-number")).to_have_text(f"#{src}")
            page.get_by_test_id("relationship-type-select").select_option(rt)
            page.get_by_test_id("relationship-target-input").fill(str(tgt))
            page.get_by_test_id("btn-add-relationship").click()
            expect(page.get_by_test_id("relationships-list")).to_contain_text(f"#{tgt}")
            twin_env.cli.run_json("link", "add", str(src), rt, str(tgt))
            assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step=f"link-{src}-{rt}-{tgt}")

        # Self-link & duplicate/inverse-duplicate errors
        page.get_by_test_id("issue-jump-input").fill("1")
        page.get_by_test_id("btn-issue-jump").click()
        expect(page.get_by_test_id("detail-number")).to_have_text("#1")
        for rt, tgt in (("blocks", "1"), ("blocks", "2")):
            page.get_by_test_id("relationship-type-select").select_option(rt)
            page.get_by_test_id("relationship-target-input").fill(tgt)
            page.get_by_test_id("btn-add-relationship").click()
            expect(page.get_by_test_id("global-error-banner")).to_be_visible()
            page.locator("#btn-dismiss-global-error").click()
            assert twin_env.cli.run("link", "add", "1", rt, tgt, "--json").returncode == 1
            assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step=f"link-err-{rt}-{tgt}")

        page.get_by_test_id("issue-jump-input").fill("2")
        page.get_by_test_id("btn-issue-jump").click()
        expect(page.get_by_test_id("detail-number")).to_have_text("#2")
        page.get_by_test_id("relationship-type-select").select_option("blocked_by")
        page.get_by_test_id("relationship-target-input").fill("1")
        page.get_by_test_id("btn-add-relationship").click()
        expect(page.get_by_test_id("global-error-banner")).to_be_visible()
        page.locator("#btn-dismiss-global-error").click()
        assert twin_env.cli.run("link", "add", "2", "blocked_by", "1", "--json").returncode == 1

        # Remove relates_to (#3 <-> #4, relationship id 3)
        page.get_by_test_id("issue-jump-input").fill("3")
        page.get_by_test_id("btn-issue-jump").click()
        expect(page.get_by_test_id("detail-number")).to_have_text("#3")
        page.get_by_test_id("btn-remove-relationship-3").click()
        expect(page.get_by_test_id("relationship-item-3")).to_have_count(0)
        twin_env.cli.run_json("link", "remove", "3", "3")
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="link-remove")

        # 2. Global Labels Manager modal: create with custom color, rename, delete
        page.get_by_test_id("nav-labels").click()
        expect(page.get_by_test_id("labels-manager")).to_be_visible()
        for name, color in (("urgent", "#ef4444"), ("platform", "#10b981")):
            page.get_by_test_id("label-create-name").fill(name)
            page.get_by_test_id("label-create-color").fill(color)
            page.get_by_test_id("btn-label-create").click()
            expect(page.get_by_test_id(f"label-item-{name}")).to_be_visible()
            twin_env.cli.run_json("label", "create", name, "--color", color)
            assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step=f"label-create-{name}")

        page.get_by_test_id("label-rename-input-init").fill("core-init")
        page.get_by_test_id("btn-label-rename-init").click()
        expect(page.get_by_test_id("label-item-core-init")).to_be_visible()
        twin_env.cli.run_json("label", "rename", "init", "core-init")
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="label-rename")

        page.get_by_test_id("btn-label-delete-platform").click()
        expect(page.get_by_test_id("label-item-platform")).to_have_count(0)
        twin_env.cli.run_json("label", "delete", "platform", "--yes")
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="label-delete")
        page.get_by_test_id("btn-close-labels-manager").click()

        # 3. Clone #1 -> #6, Archive #6, Restore #6
        page.get_by_test_id("issue-jump-input").fill("1")
        page.get_by_test_id("btn-issue-jump").click()
        expect(page.get_by_test_id("detail-number")).to_have_text("#1")
        page.get_by_test_id("btn-clone-issue").click()
        expect(page.get_by_test_id("detail-number")).to_have_text("#6")
        cli_6 = twin_env.cli.run_json("clone", "1")
        assert_ui_detail_matches_cli(page, cli_6)
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="clone-issue-1")

        page.get_by_test_id("btn-archive-issue").click()
        expect(page.get_by_test_id("detail-archived-badge")).to_be_visible()
        twin_env.cli.run_json("archive", "6")
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="archive-6")

        page.get_by_test_id("btn-restore-issue").click()
        expect(page.get_by_test_id("detail-archived-badge")).to_be_hidden()
        twin_env.cli.run_json("restore", "6")
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="restore-6")

        # 4. Bulk operations from list view: status, priority, assignee, +labels, unassign, -labels, delete
        page.get_by_test_id("btn-back-to-list").click()
        for n in (2, 3, 4):
            page.get_by_test_id(f"issue-checkbox-{n}").check()
        page.get_by_test_id("bulk-status-select").select_option("in_progress")
        page.get_by_test_id("bulk-priority-select").select_option("high")
        page.get_by_test_id("bulk-assignee-input").fill("bulk_dev")
        page.get_by_test_id("bulk-add-labels-input").fill("triage,ops")
        page.get_by_test_id("btn-bulk-apply").click()
        expect(page.get_by_test_id("issue-status-2")).to_have_text("in_progress")
        twin_env.cli.run_json(
            "bulk", "update", "2", "3", "4",
            "--status", "in_progress",
            "--priority", "high",
            "--assignee", "bulk_owner" if False else "bulk_dev",
            "--add-label", "triage,ops",
        )
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="bulk-update-apply")

        # Bulk Unassign + Bulk -labels on #2, #3 (clear selection on #4 first)
        page.get_by_test_id("issue-checkbox-4").uncheck()
        page.get_by_test_id("bulk-clear-assignee").check()
        page.get_by_test_id("bulk-remove-labels-input").fill("ops")
        page.get_by_test_id("btn-bulk-apply").click()
        expect(page.get_by_test_id("issue-assignee-2")).to_have_text("-")
        twin_env.cli.run_json("bulk", "update", "2", "3", "--unassign", "--remove-label", "ops")
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="bulk-unassign-remove-labels")

        # Bulk Delete #4, #5
        page.get_by_test_id("issue-checkbox-2").uncheck()
        page.get_by_test_id("issue-checkbox-3").uncheck()
        page.get_by_test_id("issue-checkbox-4").check()
        page.get_by_test_id("issue-checkbox-5").check()
        page.get_by_test_id("btn-bulk-delete").click()
        expect(page.get_by_test_id("confirm-delete-modal")).to_be_visible()
        page.get_by_test_id("btn-confirm-delete").click()
        expect(page.get_by_test_id("issue-row-4")).to_have_count(0)
        twin_env.cli.run_json("bulk", "delete", "4", "5", "--yes")
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="bulk-delete-4-5")

        # 5. Single-issue confirmed delete on #6 (cancel first, then confirm)
        page.get_by_test_id("issue-summary-6").click()
        page.get_by_test_id("btn-delete-issue").click()
        expect(page.get_by_test_id("confirm-delete-modal")).to_be_visible()
        page.get_by_test_id("btn-cancel-delete").click()
        expect(page.get_by_test_id("detail-number")).to_have_text("#6")

        page.get_by_test_id("btn-delete-issue").click()
        page.get_by_test_id("btn-confirm-delete").click()
        expect(page.get_by_test_id("issue-list-table")).to_be_visible()
        twin_env.cli.run_json("delete", "6", "--yes")
        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="single-delete-6")

    def test_twin_store_pagination_filters_search_sort_features_export_import_parity(
        self, tmp_path: Path, twin_env: TwinStoreEnv, browser_instance: Browser
    ) -> None:
        page = twin_env.page
        att_file = tmp_path / "bundle_spec.txt"
        att_file.write_text("Portable attachment content", encoding="utf-8")

        # Create custom label color first
        page.get_by_test_id("nav-labels").click()
        page.get_by_test_id("label-create-name").fill("custom_color")
        page.get_by_test_id("label-create-color").fill("#9333ea")
        page.get_by_test_id("btn-label-create").click()
        expect(page.get_by_test_id("label-item-custom_color")).to_be_visible()
        twin_env.cli.run_json("label", "create", "custom_color", "--color", "#9333ea")
        page.get_by_test_id("btn-close-labels-manager").click()

        # Seed 11 issues via UI-first -> CLI-second + 1 clone (#12 from #2), preserving distinct timestamps
        seed_rows = [
            ("Charlie 01", "<p>Cache layer timeout</p>", "blocked", "low", "bug", "core,custom_color", "alice", "", "M1"),
            ("Alpha 02", "<p>OAuth token refresh</p>", "open", "critical", "feature", "auth,custom_color", "bob", "rep2", "M2"),
            ("Echo 03", "<p>Webhook retry worker</p>", "resolved", "high", "task", "core", "alice", "rep1", "M1"),
            ("Bravo 04", "<p>CSV column alignment</p>", "in_progress", "medium", "improvement", "export", "bob", "rep1", "M1"),
            ("Delta 05", "<p>Cookie samesite flag</p>", "closed", "high", "bug", "auth", "carol", "rep2", "M2"),
            ("Foxtrot 06", "<p>Keyboard navigation</p>", "open", "low", "task", "ui", "carol", "rep2", "M3"),
            ("Golf 07", "<p>WAL checkpoint tune</p>", "in_progress", "medium", "task", "db", "alice", "rep1", "M3"),
            ("Hotel 08", "<p>Fenced code parser</p>", "open", "high", "bug", "richtext", "bob", "rep2", "M2"),
            ("India 09", "<p>Bulk action badge</p>", "resolved", "low", "improvement", "ui", "carol", "rep1", "M3"),
            ("Juliet 10", "<p>Asset dedup check</p>", "open", "medium", "task", "storage", "alice", "rep2", "M1"),
            ("Kilo 11", "<p>Archived sprint item</p>", "blocked", "critical", "feature", "archive_tag", "bob", "rep2", "M2"),
        ]
        for summary, desc, st, prio, tp, lbls, asg, rep, ms in seed_rows:
            time.sleep(0.002)
            _create_issue_ui_first_then_cli(
                twin_env,
                summary=summary,
                description_html_or_md=desc,
                status=st,
                priority=prio,
                issue_type=tp,
                labels=lbls,
                assignee=asg,
                reporter=rep,
                milestone=ms,
            )

        # Clone #2 -> #12, link #2 blocks #12, archive #11 only so #12 stays visible in filtered/desc test
        page.get_by_test_id("issue-jump-input").fill("2")
        page.get_by_test_id("btn-issue-jump").click()
        expect(page.get_by_test_id("detail-number")).to_have_text("#2")
        page.get_by_test_id("btn-clone-issue").click()
        expect(page.get_by_test_id("detail-number")).to_have_text("#12")
        twin_env.cli.run_json("clone", "2")

        page.get_by_test_id("relationship-type-select").select_option("blocked_by")
        page.get_by_test_id("relationship-target-input").fill("2")
        page.get_by_test_id("btn-add-relationship").click()
        expect(page.get_by_test_id("relationships-list")).to_contain_text("#2")
        twin_env.cli.run_json("link", "add", "12", "blocked_by", "2")

        # Attach file to #4, add & edit comment on #7, archive #11, and edit #2 last (for updated_at sort)
        page.get_by_test_id("issue-jump-input").fill("4")
        page.get_by_test_id("btn-issue-jump").click()
        expect(page.get_by_test_id("detail-number")).to_have_text("#4")
        page.get_by_test_id("attachment-file-input").set_input_files(str(att_file))
        page.get_by_test_id("btn-upload-attachment").click()
        expect(page.get_by_test_id("attachment-item-1")).to_be_visible()
        twin_env.cli.run_json("attachment", "add", "4", str(att_file))

        page.get_by_test_id("issue-jump-input").fill("7")
        page.get_by_test_id("btn-issue-jump").click()
        expect(page.get_by_test_id("detail-number")).to_have_text("#7")
        _set_source_html(page, "new-comment", "<p>Original stale_cmt_term</p>")
        page.get_by_test_id("btn-add-comment").click()
        expect(page.get_by_test_id("comment-item-1")).to_be_visible()
        twin_env.cli.run_json("comment", "add", "7", "--body", "<p>Original stale_cmt_term</p>")

        page.get_by_test_id("btn-edit-comment-1").click()
        _set_source_html(page, "edit-comment-1", "<p>Edited <strong>beacon_cmt_term</strong></p>")
        page.get_by_test_id("btn-save-comment-1").click()
        expect(page.get_by_test_id("comment-edited-indicator-1")).to_be_visible()
        twin_env.cli.run_json("comment", "edit", "7", "1", "--body", "<p>Edited <strong>beacon_cmt_term</strong></p>")

        page.get_by_test_id("issue-jump-input").fill("11")
        page.get_by_test_id("btn-issue-jump").click()
        expect(page.get_by_test_id("detail-number")).to_have_text("#11")
        page.get_by_test_id("btn-archive-issue").click()
        expect(page.get_by_test_id("detail-archived-badge")).to_be_visible()
        twin_env.cli.run_json("archive", "11")

        time.sleep(0.003)
        page.get_by_test_id("issue-jump-input").fill("2")
        page.get_by_test_id("btn-issue-jump").click()
        expect(page.get_by_test_id("detail-number")).to_have_text("#2")
        page.get_by_test_id("btn-edit-issue").click()
        page.get_by_test_id("edit-summary-input").fill("Alpha 02 Updated")
        page.get_by_test_id("btn-edit-save").click()
        expect(page.get_by_test_id("detail-summary")).to_have_text("Alpha 02 Updated")
        twin_env.cli.run_json("edit", "2", "--summary", "Alpha 02 Updated")

        assert_twin_stores_equal(twin_env.ui_data_dir, twin_env.cli_data_dir, step="seed-section-7")

        # 1. Pagination parity: per_page 5, 10, 20 and First/Prev/Next/Last (11 active issues)
        page.get_by_test_id("btn-back-to-list").click()
        for per_page in (5, 10, 20):
            page.get_by_test_id("pagination-per-page").select_option(str(per_page))
            assert_ui_list_matches_cli(page, twin_env.cli.run_json("list", "--page", "1", "--per-page", str(per_page)))

        page.get_by_test_id("pagination-per-page").select_option("5")
        page.get_by_test_id("pagination-next").click()
        assert_ui_list_matches_cli(page, twin_env.cli.run_json("list", "--page", "2", "--per-page", "5"))
        page.get_by_test_id("pagination-last").click()
        assert_ui_list_matches_cli(page, twin_env.cli.run_json("list", "--page", "3", "--per-page", "5"))
        page.get_by_test_id("pagination-prev").click()
        assert_ui_list_matches_cli(page, twin_env.cli.run_json("list", "--page", "2", "--per-page", "5"))
        page.get_by_test_id("pagination-first").click()
        assert_ui_list_matches_cli(page, twin_env.cli.run_json("list", "--page", "1", "--per-page", "5"))

        # 2. Filters + Date Ranges + Archive modes (exclude/include/only)
        page.get_by_test_id("pagination-per-page").select_option("20")
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        future = (datetime.now(timezone.utc) + timedelta(days=5)).strftime("%Y-%m-%d")

        page.get_by_test_id("filter-status").select_option("open")
        page.get_by_test_id("filter-priority").select_option("critical")
        page.get_by_test_id("filter-type").select_option("feature")
        page.get_by_test_id("filter-label").fill("auth,custom_color")
        page.get_by_test_id("filter-assignee").fill("bob")
        page.get_by_test_id("filter-reporter").fill("rep2")
        page.get_by_test_id("filter-milestone").fill("M2")
        page.get_by_test_id("filter-created-from").fill(today)
        page.get_by_test_id("filter-created-to").fill(today)
        page.get_by_test_id("filter-updated-from").fill(today)
        page.get_by_test_id("filter-updated-to").fill(today)
        page.get_by_test_id("btn-apply-filters").click()
        assert_ui_list_matches_cli(
            page,
            twin_env.cli.run_json(
                "list", "--per-page", "20",
                "--status", "open", "--priority", "critical", "--type", "feature",
                "--label", "auth,custom_color", "--assignee", "bob", "--reporter", "rep2", "--milestone", "M2",
                "--created-from", today, "--created-to", today, "--updated-from", today, "--updated-to", today,
            ),
        )

        page.get_by_test_id("filter-created-from").fill(future)
        page.get_by_test_id("btn-apply-filters").click()
        assert_ui_list_matches_cli(page, twin_env.cli.run_json("list", "--created-from", future))

        page.get_by_test_id("btn-reset-filters").click()
        page.get_by_test_id("pagination-per-page").select_option("20")
        page.get_by_test_id("filter-archived").select_option("include")
        assert_ui_list_matches_cli(page, twin_env.cli.run_json("list", "--per-page", "20", "--include-archived"))

        page.get_by_test_id("filter-archived").select_option("only")
        assert_ui_list_matches_cli(page, twin_env.cli.run_json("list", "--per-page", "20", "--archived-only"))

        page.get_by_test_id("btn-reset-filters").click()
        page.get_by_test_id("pagination-per-page").select_option("20")

        # 3. FTS5 Searches (summary, description, edited comment, attachment filename, and stale-term non-match)
        for query in ("Alpha 02 Updated", "checkpoint", "beacon_cmt_term", "bundle_spec", "stale_cmt_term"):
            page.get_by_test_id("search-input").fill(query)
            page.get_by_test_id("btn-search-submit").click()
            assert_ui_list_matches_cli(page, twin_env.cli.run_json("search", query, "--per-page", "20"))
        page.get_by_test_id("btn-search-clear").click()

        # 4. Sorting asc & desc across all 6 columns
        for col in ("number", "created_at", "updated_at", "priority", "status", "summary"):
            for direction in ("asc", "desc"):
                page.get_by_test_id("sort-by-select").select_option(col)
                page.get_by_test_id("sort-order-select").select_option(direction)
                assert_ui_list_matches_cli(
                    page,
                    twin_env.cli.run_json("list", "--per-page", "20", "--sort-by", col, "--sort-order", direction),
                )

        page.get_by_test_id("btn-reset-filters").click()
        page.get_by_test_id("pagination-per-page").select_option("20")

        # 5. Features / Help 1:1 comparison against `itrack.py features --json`
        page.get_by_test_id("nav-features").click()
        expect(page.get_by_test_id("features-view")).to_be_visible()
        cli_features = twin_env.cli.run_json("features")["features"]
        expect(page.locator('[data-testid^="feature-item-"]')).to_have_count(len(cli_features))
        for feat in cli_features:
            card = page.get_by_test_id(f"feature-item-{feat['slug']}")
            expect(card).to_be_visible()
            expect(card).to_contain_text(feat["title"])
            expect(card).to_contain_text(feat["description"])
            expect(card).to_contain_text(feat["ui_location"])
            expect(card).to_contain_text(feat["cli_command"])
        page.get_by_test_id("btn-close-features").click()

        # 6. Export / Import parity across scopes (all, filtered, single) and formats (json, csv, markdown)
        page.get_by_test_id("filter-status").select_option("open")
        page.get_by_test_id("btn-apply-filters").click()

        page.get_by_test_id("nav-export-import").click()
        expect(page.get_by_test_id("export-import-panel")).to_be_visible()

        # Empty single issue number shows export-error-banner
        page.get_by_test_id("export-scope-select").select_option("single")
        page.get_by_test_id("export-issue-number-input").fill("")
        page.get_by_test_id("btn-export-submit").click()
        expect(page.get_by_test_id("export-error-banner")).to_be_visible()

        exp_dir = tmp_path / "exports"
        exp_dir.mkdir()
        saved_all_ui_json = ""
        saved_all_cli_json = ""

        for scope in ("all", "filtered", "single"):
            for fmt in ("json", "csv", "markdown"):
                page.get_by_test_id("export-scope-select").select_option(scope)
                if scope == "single":
                    page.get_by_test_id("export-issue-number-input").fill("2")
                else:
                    page.get_by_test_id("export-issue-number-input").fill("")
                page.get_by_test_id("export-format-select").select_option(fmt)

                dl_bytes = _download_via_click(page, page.get_by_test_id("btn-export-submit"), exp_dir / f"ui_{scope}.{fmt}")
                ui_text = dl_bytes.decode("utf-8")
                assert page.get_by_test_id("export-preview-output").input_value().replace("\r\n", "\n") == ui_text.replace("\r\n", "\n")

                cli_exp_args = ["export", "--format", fmt]
                if scope == "filtered":
                    cli_exp_args.extend(["--status", "open", "--exclude-archived"])
                elif scope == "single":
                    cli_exp_args.extend(["--issue", "2"])
                cli_text = twin_env.cli.run_ok(*cli_exp_args).stdout

                if fmt == "json":
                    assert canonicalize_json_export(ui_text) == canonicalize_json_export(cli_text)
                    if scope == "all":
                        saved_all_ui_json = ui_text
                        saved_all_cli_json = cli_text
                elif fmt == "csv":
                    assert canonicalize_csv_export(ui_text) == canonicalize_csv_export(cli_text)
                else:
                    assert canonicalize_markdown_export(ui_text) == canonicalize_markdown_export(cli_text)

        page.get_by_test_id("btn-close-export-import").click()

        # 7. Re-import exported JSON via UI Import (ui_reimport_dir) vs `itrack.py import` (cli_reimport_dir)
        ui_reimport_dir = tmp_path / "ui_reimport_dir"
        cli_reimport_dir = tmp_path / "cli_reimport_dir"
        ui_export_file = exp_dir / "ui_all.json"
        cli_export_file = exp_dir / "cli_all.json"
        ui_export_file.write_text(saved_all_ui_json, encoding="utf-8")
        cli_export_file.write_text(saved_all_cli_json, encoding="utf-8")

        with LiveServerContext(ui_reimport_dir, browser_instance) as re_srv:
            assert re_srv.page is not None
            re_page = re_srv.page
            re_page.get_by_test_id("nav-export-import").click()
            re_page.get_by_test_id("import-file-input").set_input_files(str(ui_export_file))
            expect(re_page.get_by_test_id("import-json-textarea")).to_have_value(re.compile(r'"Alpha 02 Updated"'))
            re_page.get_by_test_id("btn-import-submit").click()
            expect(re_page.get_by_test_id("import-result-message")).to_contain_text("12")

        CLIRunner(cli_reimport_dir).run_json("import", str(cli_export_file))
        re_ui_snap, _ = assert_twin_stores_equal(ui_reimport_dir, cli_reimport_dir, step="reimport-all-parity")
        source_snap = snapshot_store(twin_env.ui_data_dir)
        assert normalize_snapshot_for_reimport(re_ui_snap) == normalize_snapshot_for_reimport(source_snap)

        # 8. Reverse-sorted filtered export (#12 clone before #2 source) re-import parity
        page.get_by_test_id("btn-reset-filters").click()
        page.get_by_test_id("sort-by-select").select_option("number")
        page.get_by_test_id("sort-order-select").select_option("desc")
        page.get_by_test_id("nav-export-import").click()
        page.get_by_test_id("export-scope-select").select_option("filtered")
        page.get_by_test_id("export-format-select").select_option("json")
        desc_ui_bytes = _download_via_click(page, page.get_by_test_id("btn-export-submit"), exp_dir / "ui_desc.json")
        desc_cli_text = twin_env.cli.run_ok(
            "export", "--format", "json", "--exclude-archived", "--sort-by", "number", "--sort-order", "desc"
        ).stdout
        desc_cli_file = exp_dir / "cli_desc.json"
        desc_cli_file.write_text(desc_cli_text, encoding="utf-8")
        assert canonicalize_json_export(desc_ui_bytes.decode("utf-8")) == canonicalize_json_export(desc_cli_text)

        ui_desc_reimport = tmp_path / "ui_desc_reimport"
        cli_desc_reimport = tmp_path / "cli_desc_reimport"
        with LiveServerContext(ui_desc_reimport, browser_instance) as desc_srv:
            assert desc_srv.page is not None
            dp = desc_srv.page
            dp.get_by_test_id("nav-export-import").click()
            dp.get_by_test_id("import-file-input").set_input_files(str(exp_dir / "ui_desc.json"))
            dp.get_by_test_id("btn-import-submit").click()
            expect(dp.get_by_test_id("import-result-message")).to_contain_text("11")
        CLIRunner(cli_desc_reimport).run_json("import", str(desc_cli_file))
        desc_snap, _ = assert_twin_stores_equal(ui_desc_reimport, cli_desc_reimport, step="reimport-desc-clone-order")
        # In descending export, #12 (clone of #2) is imported first (#1) and #2 (source) is imported at #10
        assert desc_snap["issues"][0]["cloned_from"] == 10
