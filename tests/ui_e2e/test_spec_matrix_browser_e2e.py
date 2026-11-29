"""Exhaustive spec-anchored Playwright Browser UI E2E and CLI parity matrix."""

from __future__ import annotations

import base64
import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import Locator, Page, expect

from tests.ui_e2e.conftest import LiveUIEnv


def _wait_img_loaded(img_locator: Locator) -> int:
    width = img_locator.evaluate(
        """(img) => new Promise((resolve) => {
            if (img.complete && img.naturalWidth > 0) {
                resolve(img.naturalWidth);
                return;
            }
            const finish = () => resolve(img.naturalWidth || 0);
            img.addEventListener('load', finish, { once: true });
            img.addEventListener('error', finish, { once: true });
            if (img.complete) resolve(img.naturalWidth || 0);
        })"""
    )
    return int(width)


def _set_source_html(page: Page, prefix: str, html_val: str) -> None:
    html_box = page.get_by_test_id(f"{prefix}-html-input")
    if not html_box.is_visible():
        page.get_by_test_id(f"{prefix}-btn-source").click()
        expect(html_box).to_be_visible()
    html_box.fill(html_val)


def _download_and_read_bytes(page: Page, locator: Locator, dest_dir: Path, name: str) -> bytes:
    with page.expect_download() as dl_info:
        locator.click()
    download = dl_info.value
    target = dest_dir / name
    download.save_as(str(target))
    return target.read_bytes()


class TestSpecMatrixBrowserUIE2E:
    """End-to-end Browser UI verification covering every spec requirement and live CLI parity."""

    def test_ui_create_all_types_priorities_statuses_richtext_toolbar_and_attachments(
        self, tmp_path: Path, ui_env: LiveUIEnv, ui_png_file: Path, png_bytes: bytes
    ) -> None:
        page = ui_env.page

        bin_bytes = b"\x00\x01\xfe\xffbinary-payload"
        bin_file = tmp_path / "telemetry.bin"
        bin_file.write_bytes(bin_bytes)
        txt_bytes = b"Architecture spec text"
        txt_file = tmp_path / "spec.txt"
        txt_file.write_bytes(txt_bytes)

        # Invalid date rejected by server API
        bad_date_status = page.evaluate(
            """async () => {
                const r = await fetch('/api/issues', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ summary: 'Bad date', description: '<p>ok</p>', due_date: '2026-02-30' })
                });
                return r.status;
            }"""
        )
        assert bad_date_status == 400

        # Create 5 issues covering all 5 types, all 4 priorities, and all 5 initial statuses
        combos = [
            ("bug", "low", "open", "UI Matrix 1"),
            ("feature", "medium", "in_progress", "UI Matrix 2"),
            ("task", "high", "blocked", "UI Matrix 3"),
            ("improvement", "critical", "resolved", "UI Matrix 4"),
            ("todo", "critical", "closed", "UI Matrix 5"),
        ]
        for idx, (itype, prio, st, summary) in enumerate(combos, start=1):
            if page.get_by_test_id("issue-detail-view").is_visible():
                page.get_by_test_id("btn-back-to-list").click()
            page.get_by_test_id("btn-new-issue").click()
            expect(page.get_by_test_id("create-issue-modal")).to_be_visible()

            page.get_by_test_id("create-summary-input").fill(summary)
            page.get_by_test_id("create-type-select").select_option(itype)
            page.get_by_test_id("create-priority-select").select_option(prio)
            page.get_by_test_id("create-status-select").select_option(st)
            page.get_by_test_id("create-due-date-input").fill("2026-12-20")

            if idx == 1:
                # Exercise full WYSIWYG toolbar (bold, italic, underline, strike, code, codeblock, heading, quote, ul, ol, link, image)
                ed = page.get_by_test_id("create-desc-editor")
                ed.click()
                page.get_by_test_id("create-desc-heading-level").select_option("h1")
                page.get_by_test_id("create-desc-btn-heading").click()
                page.keyboard.press("Enter")
                page.keyboard.type("Styled ")
                page.get_by_test_id("create-desc-btn-bold").click()
                page.keyboard.type("Bold ")
                page.get_by_test_id("create-desc-btn-bold").click()
                page.get_by_test_id("create-desc-btn-italic").click()
                page.keyboard.type("Italic ")
                page.get_by_test_id("create-desc-btn-italic").click()
                page.get_by_test_id("create-desc-btn-underline").click()
                page.keyboard.type("Under ")
                page.get_by_test_id("create-desc-btn-underline").click()
                page.get_by_test_id("create-desc-btn-strike").click()
                page.keyboard.type("Strike ")
                page.get_by_test_id("create-desc-btn-strike").click()
                page.get_by_test_id("create-desc-btn-code").click()
                page.keyboard.press("Enter")
                page.get_by_test_id("create-desc-btn-codeblock").click()
                page.keyboard.press("Enter")
                page.get_by_test_id("create-desc-btn-quote").click()
                page.keyboard.press("Enter")
                page.keyboard.press("Enter")
                page.get_by_test_id("create-desc-btn-ul").click()
                page.keyboard.type("Bullet one")
                page.keyboard.press("Enter")
                page.keyboard.press("Enter")
                page.get_by_test_id("create-desc-btn-ol").click()
                page.keyboard.type("Ordered one")
                page.keyboard.press("Enter")
                page.keyboard.press("Enter")

                page.get_by_test_id("create-desc-btn-link").click()
                page.get_by_test_id("create-desc-link-text").fill("Toolbar Docs")
                page.get_by_test_id("create-desc-link-url").fill("https://example.com/tb")
                page.get_by_test_id("create-desc-link-insert").click()

                page.get_by_test_id("create-desc-btn-image").click()
                page.get_by_test_id("create-desc-image-alt").fill("Uploaded UI Shot")
                page.get_by_test_id("create-desc-image-file").set_input_files(str(ui_png_file))
                expect(ed.locator("img")).to_have_count(1)

                # Stage 3 attachments (txt, bin, png) and remove txt (index 0)
                page.get_by_test_id("create-attachments-input").set_input_files(
                    [str(txt_file), str(bin_file), str(ui_png_file)]
                )
                expect(page.get_by_test_id("create-staged-attachment-2")).to_be_visible()
                page.get_by_test_id("btn-remove-staged-attachment-0").click()
                expect(page.get_by_test_id("create-staged-attachment-0")).to_contain_text("telemetry.bin")
                expect(page.get_by_test_id("create-staged-attachment-1")).to_contain_text(ui_png_file.name)
            else:
                page.get_by_test_id("create-desc-editor").fill(f"Description for {summary}")

            page.get_by_test_id("btn-create-submit").click()
            expect(page.get_by_test_id("create-issue-modal")).to_be_hidden()
            expect(page.get_by_test_id("detail-number")).to_have_text(f"#{idx}")
            expect(page.get_by_test_id("detail-type")).to_have_text(itype)
            expect(page.get_by_test_id("detail-priority")).to_have_text(prio)
            expect(page.get_by_test_id("detail-status")).to_have_text(st)
            if st == "closed":
                assert page.get_by_test_id("detail-closed-at").inner_text().strip() != "-"
            else:
                expect(page.get_by_test_id("detail-closed-at")).to_have_text("-")

            if idx == 1:
                desc_html = page.get_by_test_id("detail-description").inner_html()
                assert "<h1>" in desc_html
                assert "<code>" in desc_html and "<pre>" in desc_html
                assert "<blockquote>" in desc_html
                assert "<ul>" in desc_html and "<ol>" in desc_html
                assert 'href="https://example.com/tb"' in desc_html
                assert _wait_img_loaded(page.get_by_test_id("detail-description").locator("img").first) > 0

                # Attachments section: 2 items (bin without preview img, png with preview img)
                expect(page.get_by_test_id("attachment-item-1")).to_be_visible()
                expect(page.get_by_test_id("attachment-item-2")).to_be_visible()
                expect(page.get_by_test_id("attachment-preview-1")).to_have_count(0)
                expect(page.get_by_test_id("attachment-preview-2")).to_be_visible()
                assert _wait_img_loaded(page.get_by_test_id("attachment-preview-2")) > 0

                dl_dir = tmp_path / "ui_dl"
                dl_dir.mkdir()
                got_bin = _download_and_read_bytes(
                    page, page.get_by_test_id("btn-download-attachment-1"), dl_dir, "got.bin"
                )
                got_png = _download_and_read_bytes(
                    page, page.get_by_test_id("btn-download-attachment-2"), dl_dir, "got.png"
                )
                assert got_bin == bin_bytes
                assert got_png == png_bytes

        # Delete #2 via UI and verify next created issue gets #6 (immutable sequential numbering)
        page.get_by_test_id("btn-back-to-list").click()
        page.get_by_test_id("issue-summary-2").click()
        page.get_by_test_id("btn-delete-issue").click()
        page.get_by_test_id("btn-confirm-delete").click()
        expect(page.get_by_test_id("issue-list-table")).to_be_visible()

        page.get_by_test_id("btn-new-issue").click()
        page.get_by_test_id("create-summary-input").fill("Sequential #6")
        page.get_by_test_id("create-desc-editor").fill("Should be #6")
        page.get_by_test_id("btn-create-submit").click()
        expect(page.get_by_test_id("detail-number")).to_have_text("#6")

    def test_ui_workflow_state_machine_field_clearing_labels_clone_and_relationships(
        self, tmp_path: Path, ui_env: LiveUIEnv
    ) -> None:
        page = ui_env.page
        doc = tmp_path / "shared_clone_doc.txt"
        doc.write_text("Shared attachment across clone", encoding="utf-8")

        ui_env.cli.run_json(
            "create",
            "--summary",
            "Workflow Host",
            "--description",
            "<p>Initial rich body</p>",
            "--assignee",
            "alice",
            "--reporter",
            "bob",
            "--milestone",
            "M1",
            "--due-date",
            "2026-12-10",
            "--label",
            "triage",
            "--attach",
            str(doc),
        )
        ui_env.cli.run_json("create", "--summary", "Target Two", "--description", "<p>Two</p>")
        ui_env.cli.run_json("create", "--summary", "Target Three", "--description", "<p>Three</p>")
        page.reload(wait_until="networkidle")
        page.get_by_test_id("issue-summary-1").click()

        # Full workflow state machine: open -> in_progress -> blocked -> in_progress -> resolved -> closed -> reopen -> open
        page.get_by_test_id("detail-status-select").select_option("in_progress")
        expect(page.get_by_test_id("detail-status")).to_have_text("in_progress")
        expect(page.get_by_test_id("detail-closed-at")).to_have_text("-")

        page.get_by_test_id("detail-status-select").select_option("blocked")
        expect(page.get_by_test_id("detail-status")).to_have_text("blocked")

        page.get_by_test_id("btn-edit-issue").click()
        page.get_by_test_id("edit-status-select").select_option("in_progress")
        page.get_by_test_id("btn-edit-save").click()
        expect(page.get_by_test_id("detail-status")).to_have_text("in_progress")

        page.get_by_test_id("detail-status-select").select_option("resolved")
        expect(page.get_by_test_id("detail-status")).to_have_text("resolved")

        page.get_by_test_id("btn-close-issue").click()
        expect(page.get_by_test_id("detail-status")).to_have_text("closed")
        assert page.get_by_test_id("detail-closed-at").inner_text().strip() != "-"

        page.get_by_test_id("btn-reopen-issue").click()
        expect(page.get_by_test_id("detail-status")).to_have_text("open")
        expect(page.get_by_test_id("detail-closed-at")).to_have_text("-")

        # Verify detail-status-select reverts when PATCH fails (one-shot 400 route)
        def _fail_once(route):
            route.fulfill(
                status=400,
                content_type="application/json",
                body=json.dumps({"error": "validation_error", "message": "Simulated rejection"}),
            )
            page.unroute("**/api/issues/1", _fail_once)

        page.route("**/api/issues/1", _fail_once)
        page.get_by_test_id("detail-status-select").select_option("blocked")
        expect(page.get_by_test_id("global-error-banner")).to_be_visible()
        expect(page.get_by_test_id("detail-status-select")).to_have_value("open")
        page.locator("#btn-dismiss-global-error").click()

        # Clear assignee, reporter, milestone, due_date via edit form
        page.get_by_test_id("btn-edit-issue").click()
        page.get_by_test_id("edit-assignee-input").fill("")
        page.get_by_test_id("edit-reporter-input").fill("")
        page.get_by_test_id("edit-milestone-input").fill("")
        page.get_by_test_id("edit-due-date-input").fill("")
        page.get_by_test_id("btn-edit-save").click()
        expect(page.get_by_test_id("detail-assignee")).to_have_text("unassigned")
        expect(page.get_by_test_id("detail-reporter")).to_have_text("unknown")
        expect(page.get_by_test_id("detail-milestone")).to_have_text("none")
        expect(page.get_by_test_id("detail-due-date")).to_have_text("none")

        # Global label delete syncs filter-label in list view
        page.get_by_test_id("btn-back-to-list").click()
        page.get_by_test_id("filter-label").fill("triage")
        page.get_by_test_id("btn-apply-filters").click()
        expect(page.get_by_test_id("issue-row-1")).to_be_visible()

        page.get_by_test_id("nav-labels").click()
        page.get_by_test_id("btn-label-delete-triage").click()
        expect(page.get_by_test_id("label-item-triage")).to_have_count(0)
        page.locator("#btn-close-labels-manager").click()
        expect(page.get_by_test_id("filter-label")).to_have_value("")

        # Relationships across types + self/duplicate error handling + navigation resets edit form
        page.get_by_test_id("issue-summary-1").click()
        page.get_by_test_id("relationship-type-select").select_option("blocks")
        page.get_by_test_id("relationship-target-input").fill("2")
        page.get_by_test_id("btn-add-relationship").click()
        expect(page.get_by_test_id("relationships-list")).to_contain_text("blocks #2")

        page.get_by_test_id("relationship-type-select").select_option("relates_to")
        page.get_by_test_id("relationship-target-input").fill("3")
        page.get_by_test_id("btn-add-relationship").click()
        expect(page.get_by_test_id("relationships-list")).to_contain_text("relates_to #3")

        # Self-link rejected via UI error banner
        page.get_by_test_id("relationship-type-select").select_option("blocks")
        page.get_by_test_id("relationship-target-input").fill("1")
        page.get_by_test_id("btn-add-relationship").click()
        expect(page.get_by_test_id("global-error-banner")).to_be_visible()
        page.locator("#btn-dismiss-global-error").click()

        # Open edit form then click relationship target -> navigates & resets edit form
        page.get_by_test_id("btn-edit-issue").click()
        expect(page.get_by_test_id("edit-issue-form")).to_be_visible()
        rel_1_2 = ui_env.cli.run_json("show", "1")["relationships"][0]["id"]
        page.get_by_test_id(f"relationship-target-{rel_1_2}").click()
        expect(page.get_by_test_id("detail-number")).to_have_text("#2")
        expect(page.get_by_test_id("edit-issue-form")).to_be_hidden()
        expect(page.get_by_test_id("relationships-list")).to_contain_text("blocked_by #1")

        # Clone #1 -> #4 inherits shared_clone_doc.txt; delete #1 -> #4 attachment still downloads
        page.get_by_test_id("issue-jump-input").fill("1")
        page.get_by_test_id("btn-issue-jump").click()
        page.get_by_test_id("btn-clone-issue").click()
        expect(page.get_by_test_id("detail-number")).to_have_text("#4")
        expect(page.get_by_test_id("attachment-name-2")).to_have_text("shared_clone_doc.txt")
        assert ui_env.cli.run_json("show", "4")["cloned_from"] == 1

        # Evolve clone independently & delete original
        page.get_by_test_id("btn-close-issue").click()
        assert ui_env.cli.run_json("show", "1")["status"] == "open"
        ui_env.cli.run_json("delete", "1", "--yes")

        dl_dir = tmp_path / "clone_dl"
        dl_dir.mkdir()
        got = _download_and_read_bytes(page, page.get_by_test_id("btn-download-attachment-2"), dl_dir, "clone.txt")
        assert got == b"Shared attachment across clone"

    def test_ui_multi_comment_edits_attachments_fts_scrub_and_audit(
        self, tmp_path: Path, ui_env: LiveUIEnv, ui_png_file: Path
    ) -> None:
        page = ui_env.page
        f1 = tmp_path / "cmt_old_token.txt"
        f1.write_text("Old attachment bytes", encoding="utf-8")
        f2 = tmp_path / "cmt_new_token.bin"
        f2.write_bytes(b"\x09\x08\x07newbin")

        ui_env.cli.run_json("create", "--summary", "Comment Matrix Issue", "--description", "<p>Body</p>")
        page.reload(wait_until="networkidle")
        page.get_by_test_id("issue-summary-1").click()

        # Comment 1 with staged attachments (stage 2, remove 1)
        page.get_by_test_id("comment-author-input").fill("alice")
        _set_source_html(page, "new-comment", "<p>First comment <strong>amber_v1</strong></p>")
        page.get_by_test_id("comment-attachments-input").set_input_files([str(f2), str(f1)])
        expect(page.get_by_test_id("comment-staged-attachment-1")).to_be_visible()
        page.get_by_test_id("btn-remove-comment-staged-attachment-0").click()
        page.get_by_test_id("btn-add-comment").click()
        expect(page.get_by_test_id("comment-item-1")).to_be_visible()
        expect(page.get_by_test_id("comment-attachment-item-1")).to_contain_text("cmt_old_token.txt")

        # Comment 2
        _set_source_html(page, "new-comment", "<p>Second comment <code>kept_comment_token</code></p>")
        page.get_by_test_id("btn-add-comment").click()
        expect(page.get_by_test_id("comment-item-2")).to_be_visible()

        # Download comment 1 attachment in Browser UI
        dl_dir = tmp_path / "cmt_dl"
        dl_dir.mkdir()
        got_old = _download_and_read_bytes(
            page, page.get_by_test_id("btn-download-comment-attachment-1"), dl_dir, "old.txt"
        )
        assert got_old == b"Old attachment bytes"

        # Edit comment 1: empty edit rejected, then valid multi-edit replacing text + swapping attachment
        page.get_by_test_id("btn-edit-comment-1").click()
        _set_source_html(page, "edit-comment-1", "<p>   </p>")
        page.get_by_test_id("btn-save-comment-1").click()
        expect(page.get_by_test_id("edit-comment-error-1")).to_be_visible()

        _set_source_html(
            page,
            "edit-comment-1",
            "<p><u>Edited comment</u> <s>old</s> <strong>cobalt_v2</strong></p>"
            '<script>window.__xss_executed = true;</script>'
            '<a href="https://example.com/c1">C1</a>',
        )
        page.get_by_test_id("btn-edit-comment-remove-attachment-1").click()
        page.get_by_test_id("edit-comment-attachments-input-1").set_input_files(str(f2))
        page.get_by_test_id("btn-save-comment-1").click()
        expect(page.get_by_test_id("comment-edited-indicator-1")).to_be_visible()
        expect(page.get_by_test_id("comment-attachment-item-1")).to_have_count(0)
        expect(page.get_by_test_id("comment-attachment-item-2")).to_be_visible()
        assert page.evaluate("() => Boolean(window.__xss_executed)") is False

        # Edit comment 1 a second time via WYSIWYG mode + embedded PNG
        page.get_by_test_id("btn-edit-comment-1").click()
        _set_source_html(page, "edit-comment-1", "<p>Second edit <b>crimson_v3</b></p>")
        page.get_by_test_id("btn-save-comment-1").click()
        expect(page.get_by_test_id("comment-body-1")).to_contain_text("crimson_v3")

        # UI search matches crimson_v3 and cmt_new_token, NOT amber_v1 or cmt_old_token
        page.get_by_test_id("btn-back-to-list").click()
        expect(page.get_by_test_id("issue-comments-count-1")).to_have_text("2")
        for stale in ("amber_v1", "cobalt_v2", "cmt_old_token"):
            page.get_by_test_id("search-input").fill(stale)
            page.get_by_test_id("btn-search-submit").click()
            expect(page.get_by_test_id("issue-list-empty")).to_be_visible()

        page.get_by_test_id("search-input").fill("cmt_new_token")
        page.get_by_test_id("btn-search-submit").click()
        expect(page.get_by_test_id("issue-row-1")).to_be_visible()

        # Delete comment 1 -> comment 2 kept, crimson_v3 & cmt_new_token scrubbed from search, audit intact
        page.get_by_test_id("issue-summary-1").click()
        page.get_by_test_id("btn-delete-comment-1").click()
        expect(page.get_by_test_id("comment-item-1")).to_have_count(0)
        expect(page.get_by_test_id("comment-item-2")).to_be_visible()
        expect(page.get_by_test_id("activity-history-list")).to_contain_text("comment_deleted")

        page.get_by_test_id("btn-back-to-list").click()
        # Active search for cmt_new_token now yields 0 issues (deleted comment attachment scrubbed!)
        expect(page.get_by_test_id("issue-list-empty")).to_be_visible()

        page.get_by_test_id("btn-search-clear").click()
        expect(page.get_by_test_id("issue-comments-count-1")).to_have_text("1")
        page.get_by_test_id("search-input").fill("crimson_v3")
        page.get_by_test_id("btn-search-submit").click()
        expect(page.get_by_test_id("issue-list-empty")).to_be_visible()

        page.get_by_test_id("search-input").fill("kept_comment_token")
        page.get_by_test_id("btn-search-submit").click()
        expect(page.get_by_test_id("issue-row-1")).to_be_visible()

    def test_ui_pagination_boundary_clamping_all_sorts_combined_filters_and_export_import(
        self, tmp_path: Path, ui_env: LiveUIEnv
    ) -> None:
        page = ui_env.page
        expect(page.get_by_test_id("issue-list-empty")).to_be_visible()

        att_file = tmp_path / "export_blob.bin"
        att_bytes = b"\xaa\xbb\xcc\xddexport"
        att_file.write_bytes(att_bytes)

        # Seed 6 issues with distinct values and created_at order
        rows = [
            ("Charlie 1", "<p>B1</p>", "blocked", "low", "bug", "l1,shared", "alice", "rep1", "M1"),
            ("Alpha 2", "<p>B2</p>", "open", "critical", "feature", "l2,shared", "bob", "rep2", "M2"),
            ("Echo 3", "<p>B3</p>", "resolved", "high", "task", "l1", "alice", "rep1", "M1"),
            ("Bravo 4", "<p>B4</p>", "in_progress", "medium", "improvement", "l2", "bob", "rep1", "M1"),
            ("Delta 5", "<p>B5</p>", "closed", "high", "bug", "l1", "carol", "rep2", "M2"),
            ("Foxtrot 6", "<p>B6</p>", "open", "low", "task", "l3", "carol", "rep2", "M2"),
        ]
        for summary, desc, st, prio, tp, lbls, asg, rep, ms in rows:
            time.sleep(0.002)
            ui_env.cli.run_json(
                "create",
                "--summary",
                summary,
                "--description",
                desc,
                "--status",
                st,
                "--priority",
                prio,
                "--type",
                tp,
                "--labels",
                lbls,
                "--assignee",
                asg,
                "--reporter",
                rep,
                "--milestone",
                ms,
            )

        # Update #2 last so updated_at differs from created_at; attach binary & edited comment to #2
        time.sleep(0.003)
        ui_env.cli.run_json("edit", "2", "--summary", "Alpha 2 updated", "--attach", str(att_file))
        c = ui_env.cli.run_json("comment", "add", "2", "--body", "<p>Cmt orig</p>")
        ui_env.cli.run_json("comment", "edit", "2", str(c["id"]), "--body", "<p>Cmt edited portable</p>")

        page.reload(wait_until="networkidle")

        # Verify sorting asc & desc across ALL 6 columns
        expected_asc = {
            "number": ["1", "2", "3", "4", "5", "6"],
            "created_at": ["1", "2", "3", "4", "5", "6"],
            "updated_at": ["1", "3", "4", "5", "6", "2"],
            "priority": ["1", "6", "4", "3", "5", "2"],
            "status": ["2", "6", "4", "1", "3", "5"],
            "summary": ["2", "4", "1", "5", "3", "6"],
        }
        for col, asc_ids in expected_asc.items():
            if page.get_by_test_id("sort-order-select").input_value() != "asc":
                with page.expect_response(lambda r: "/api/issues?" in r.url and "sort_order=asc" in r.url):
                    page.get_by_test_id("sort-order-select").select_option("asc")
            with page.expect_response(lambda r: "/api/issues?" in r.url and f"sort_by={col}" in r.url and "sort_order=asc" in r.url):
                page.get_by_test_id("sort-by-select").select_option(col)
            expect(page.get_by_test_id("issue-list-table").locator("tbody tr")).to_have_count(6)
            got_asc = page.get_by_test_id("issue-list-table").locator("tbody tr").evaluate_all(
                "trs => trs.map(tr => tr.getAttribute('data-testid').replace('issue-row-', ''))"
            )
            assert got_asc == asc_ids, f"UI sort asc mismatch for {col}: {got_asc} vs {asc_ids}"

            with page.expect_response(lambda r: "/api/issues?" in r.url and f"sort_by={col}" in r.url and "sort_order=desc" in r.url):
                page.get_by_test_id("sort-order-select").select_option("desc")
            expect(page.get_by_test_id("issue-list-table").locator("tbody tr")).to_have_count(6)
            got_desc = page.get_by_test_id("issue-list-table").locator("tbody tr").evaluate_all(
                "trs => trs.map(tr => tr.getAttribute('data-testid').replace('issue-row-', ''))"
            )
            if col in ("number", "created_at", "updated_at", "summary"):
                assert got_desc == list(reversed(asc_ids))
            else:
                assert got_desc[0] != got_asc[0]

        # Reset & test combined filters + updated date range
        page.get_by_test_id("btn-reset-filters").click()
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        future = (datetime.now(timezone.utc) + timedelta(days=3)).strftime("%Y-%m-%d")
        page.get_by_test_id("filter-status").select_option("open")
        page.get_by_test_id("filter-priority").select_option("critical")
        page.get_by_test_id("filter-type").select_option("feature")
        page.get_by_test_id("filter-label").fill("l2,shared")
        page.get_by_test_id("filter-assignee").fill("bob")
        page.get_by_test_id("filter-reporter").fill("rep2")
        page.get_by_test_id("filter-milestone").fill("M2")
        page.get_by_test_id("filter-created-from").fill(today)
        page.get_by_test_id("filter-created-to").fill(today)
        page.get_by_test_id("filter-updated-from").fill(today)
        page.get_by_test_id("filter-updated-to").fill(today)
        page.get_by_test_id("search-input").fill("Alpha 2 updated")
        page.get_by_test_id("btn-apply-filters").click()
        expect(page.get_by_test_id("pagination-total-count")).to_have_text("1")
        expect(page.get_by_test_id("issue-row-2")).to_be_visible()

        page.get_by_test_id("filter-updated-from").fill(future)
        page.get_by_test_id("btn-apply-filters").click()
        expect(page.get_by_test_id("issue-list-empty")).to_be_visible()

        # Dynamic per-page resize & page 2 deletion clamping to page 1
        page.get_by_test_id("btn-reset-filters").click()
        page.get_by_test_id("pagination-per-page").select_option("5")
        expect(page.get_by_test_id("pagination-info")).to_have_text("Page 1 of 2")
        page.get_by_test_id("pagination-next").click()
        expect(page.get_by_test_id("pagination-info")).to_have_text("Page 2 of 2")
        expect(page.get_by_test_id("issue-row-6")).to_be_visible()
        page.get_by_test_id("issue-summary-6").click()
        page.get_by_test_id("btn-delete-issue").click()
        page.get_by_test_id("btn-confirm-delete").click()
        expect(page.get_by_test_id("pagination-info")).to_have_text("Page 1 of 1")
        expect(page.get_by_test_id("issue-row-1")).to_be_visible()

        # Export single issue #2 JSON -> file -> import via import-file-input -> verify attachments & is_edited restored
        page.get_by_test_id("nav-export-import").click()
        page.get_by_test_id("export-scope-select").select_option("single")
        page.get_by_test_id("export-issue-number-input").fill("2")
        page.get_by_test_id("export-format-select").select_option("json")
        page.get_by_test_id("btn-export-submit").click()
        preview = page.get_by_test_id("export-preview-output")
        expect(preview).to_have_value(re.compile(r'"Alpha 2 updated"'))

        bundle_file = tmp_path / "ui_bundle.json"
        bundle_file.write_text(preview.input_value(), encoding="utf-8")
        page.get_by_test_id("import-file-input").set_input_files(str(bundle_file))
        expect(page.get_by_test_id("import-json-textarea")).to_have_value(re.compile(r'"Alpha 2 updated"'))
        page.get_by_test_id("btn-import-submit").click()
        expect(page.get_by_test_id("import-result-message")).to_contain_text("#7")
        page.locator("#btn-close-export-import").click()

        page.get_by_test_id("pagination-per-page").select_option("10")
        page.get_by_test_id("issue-summary-7").click()
        expect(page.get_by_test_id("attachment-name-2")).to_have_text("export_blob.bin")
        expect(page.get_by_test_id("comment-edited-indicator-2")).to_be_visible()
        dl_dir = tmp_path / "imp_dl"
        dl_dir.mkdir()
        assert _download_and_read_bytes(
            page, page.get_by_test_id("btn-download-attachment-2"), dl_dir, "imp.bin"
        ) == att_bytes

    def test_ui_cli_bidirectional_attachment_and_lifecycle_live_parity(
        self, tmp_path: Path, ui_env: LiveUIEnv, ui_png_file: Path
    ) -> None:
        page = ui_env.page
        cli_bin = tmp_path / "cli_blob.bin"
        cli_bytes = b"\x01\x03\x05\x07cli-bytes"
        cli_bin.write_bytes(cli_bytes)

        ui_doc = tmp_path / "ui_uploaded.txt"
        ui_doc.write_text("Uploaded from live browser", encoding="utf-8")

        # 1. Seed issue + attachments in CLI
        ui_env.cli.run_json(
            "create", "--summary", "Live Parity Attachments", "--description", "<p>Body</p>", "--attach", str(cli_bin)
        )
        ui_env.cli.run_json("attachment", "add", "1", str(ui_png_file), "--description", "CLI PNG")

        page.reload(wait_until="networkidle")
        expect(page.get_by_test_id("issue-attachments-count-1")).to_have_text("2")
        page.get_by_test_id("issue-summary-1").click()
        expect(page.get_by_test_id("attachment-item-1")).to_be_visible()
        expect(page.get_by_test_id("attachment-preview-2")).to_be_visible()
        assert _wait_img_loaded(page.get_by_test_id("attachment-preview-2")) > 0

        dl_dir = tmp_path / "live_dl"
        dl_dir.mkdir()
        assert _download_and_read_bytes(
            page, page.get_by_test_id("btn-download-attachment-1"), dl_dir, "cli_blob.bin"
        ) == cli_bytes

        # 2. Mutate attachments in UI (remove #1, upload ui_doc) -> verify CLI reads exact changes
        page.get_by_test_id("btn-remove-attachment-1").click()
        expect(page.get_by_test_id("attachment-item-1")).to_have_count(0)
        page.get_by_test_id("attachment-file-input").set_input_files(str(ui_doc))
        page.get_by_test_id("attachment-description-input").fill("UI note")
        page.get_by_test_id("btn-upload-attachment").click()
        expect(page.get_by_test_id("attachment-item-3")).to_be_visible()

        cli_atts = ui_env.cli.run_json("attachment", "list", "1")["attachments"]
        assert [a["filename"] for a in cli_atts] == [ui_png_file.name, "ui_uploaded.txt"]
        assert ui_env.cli.run_json("search", "cli_blob")["total"] == 0
        assert ui_env.cli.run_json("search", "ui_uploaded")["total"] == 1

        dl_res = ui_env.cli.run_json("attachment", "download", "1", "3", "--output", str(dl_dir / "from_ui.txt"))
        assert Path(dl_res["output"]).read_bytes() == b"Uploaded from live browser"
