"""Playwright Browser E2E tests for attachments lifecycle, CLI<->UI parity, and UI bug regressions."""

from __future__ import annotations

import json
from pathlib import Path
import re

from playwright.sync_api import expect

from tests.ui_e2e.conftest import LiveUIEnv


class TestBrowserUIAttachmentsAndRegressions:
    """Verify Browser UI attachments on create/detail/edit/comments, CLI parity, and UI bug fixes."""

    def test_full_ui_attachment_lifecycle_cli_parity_and_fts_scrub(
        self, tmp_path: Path, ui_env: LiveUIEnv, ui_png_file: Path
    ) -> None:
        page = ui_env.page

        doc_file = tmp_path / "design_spec.txt"
        doc_file.write_text("Attachment text payload", encoding="utf-8")
        bin_file = tmp_path / "telemetry.bin"
        bin_file.write_bytes(b"\x01\x02\x03\x04binary")

        # 1. Create modal: stage multiple files, remove one, submit
        page.get_by_test_id("btn-new-issue").click()
        page.get_by_test_id("create-summary-input").fill("UI attachment lifecycle issue")
        page.get_by_test_id("create-reporter-input").fill("alice")
        page.get_by_test_id("create-desc-editor").fill("Issue with staged attachments")
        page.get_by_test_id("create-attachments-input").set_input_files([str(doc_file), str(ui_png_file)])
        expect(page.get_by_test_id("create-staged-attachment-0")).to_be_visible()
        expect(page.get_by_test_id("create-staged-attachment-1")).to_be_visible()
        page.get_by_test_id("btn-remove-staged-attachment-0").click()
        expect(page.get_by_test_id("create-staged-attachment-0")).to_contain_text(ui_png_file.name)

        page.get_by_test_id("btn-create-submit").click()
        expect(page.get_by_test_id("issue-detail-view")).to_be_visible()
        expect(page.get_by_test_id("issue-attachments-section")).to_be_visible()
        expect(page.get_by_test_id("attachment-item-1")).to_be_visible()
        expect(page.get_by_test_id("attachment-preview-1")).to_be_visible()

        # Verify download link works via HTTP fetch
        dl_href = page.get_by_test_id("btn-download-attachment-1").get_attribute("href")
        assert dl_href == "/api/issues/1/attachments/1/download"
        dl_resp = page.request.get(f"{ui_env.base_url}{dl_href}")
        assert dl_resp.status == 200
        assert dl_resp.body() == ui_png_file.read_bytes()

        # List table shows attachment count
        page.get_by_test_id("btn-back-to-list").click()
        expect(page.get_by_test_id("issue-attachments-count-1")).to_have_text("1")

        # 2. Detail view upload & edit form status/reporter clear/attachments
        page.get_by_test_id("issue-summary-1").click()
        page.get_by_test_id("attachment-file-input").set_input_files(str(doc_file))
        page.get_by_test_id("attachment-description-input").fill("Uploaded from detail")
        page.get_by_test_id("btn-upload-attachment").click()
        expect(page.get_by_test_id("attachment-item-2")).to_be_visible()
        expect(page.get_by_test_id("attachment-meta-2")).to_contain_text("Uploaded from detail")

        # Inline Edit form: change status via edit-status-select, clear reporter, remove att 1, attach bin_file
        page.get_by_test_id("btn-edit-issue").click()
        page.get_by_test_id("edit-status-select").select_option("in_progress")
        page.get_by_test_id("edit-reporter-input").fill("")
        page.get_by_test_id("btn-edit-remove-attachment-1").click()
        page.get_by_test_id("edit-attachments-input").set_input_files(str(bin_file))
        page.get_by_test_id("btn-edit-save").click()

        expect(page.get_by_test_id("detail-status")).to_have_text("in_progress")
        expect(page.get_by_test_id("detail-reporter")).to_have_text("unknown")
        expect(page.get_by_test_id("attachment-item-1")).to_have_count(0)
        expect(page.get_by_test_id("attachment-name-3")).to_have_text("telemetry.bin")

        # 3. Comment composer staged attachment + inline comment edit attachment replacement
        page.get_by_test_id("new-comment-editor").fill("Comment with staged file")
        page.get_by_test_id("comment-attachments-input").set_input_files(str(doc_file))
        expect(page.get_by_test_id("comment-staged-attachment-0")).to_be_visible()
        page.get_by_test_id("btn-add-comment").click()
        expect(page.get_by_test_id("comment-item-1")).to_be_visible()
        expect(page.get_by_test_id("comment-attachment-item-4")).to_be_visible()

        page.get_by_test_id("btn-edit-comment-1").click()
        page.get_by_test_id("btn-edit-comment-remove-attachment-4").click()
        page.get_by_test_id("edit-comment-attachments-input-1").set_input_files(str(ui_png_file))
        page.get_by_test_id("btn-save-comment-1").click()
        expect(page.get_by_test_id("comment-attachment-item-4")).to_have_count(0)
        expect(page.get_by_test_id("comment-attachment-item-5")).to_be_visible()

        # Verify CLI sees exact state & FTS5 search matches attachment filename
        cli_show = ui_env.cli.run_json("show", "1")
        assert cli_show["status"] == "in_progress"
        assert cli_show["reporter"] is None
        assert [a["filename"] for a in cli_show["attachments"]] == [
            "design_spec.txt",
            "telemetry.bin",
            ui_png_file.name,
        ]
        assert ui_env.cli.run_json("search", "telemetry")["total"] == 1

        # Remove telemetry.bin in UI -> scrubbed from FTS5 and returns 404
        page.get_by_test_id("btn-remove-attachment-3").click()
        expect(page.get_by_test_id("attachment-item-3")).to_have_count(0)
        assert ui_env.cli.run_json("search", "telemetry")["total"] == 0
        assert page.request.get(f"{ui_env.base_url}/api/issues/1/attachments/3/download").status == 404

    def test_ui_pagination_clamping_transient_reset_and_modal_error_regressions(
        self, ui_env: LiveUIEnv
    ) -> None:
        page = ui_env.page

        # Seed 6 issues via CLI (per-page 5 -> page 2 has 1 issue #6)
        for idx in range(1, 7):
            ui_env.cli.run_json(
                "create",
                "--summary",
                f"Regression issue {idx}",
                "--description",
                f"<p>Body {idx}</p>",
                "--label",
                "triage" if idx <= 2 else "other",
            )
        ui_env.cli.run_json("archive", "6")

        page.reload(wait_until="networkidle")
        page.get_by_test_id("pagination-per-page").select_option("5")
        expect(page.get_by_test_id("pagination-info")).to_have_text("Page 1 of 1")

        # Include archived -> 6 items -> 2 pages; navigate to page 2
        page.get_by_test_id("filter-archived").select_option("include")
        expect(page.get_by_test_id("pagination-info")).to_have_text("Page 1 of 2")
        page.get_by_test_id("pagination-next").click()
        expect(page.get_by_test_id("pagination-info")).to_have_text("Page 2 of 2")

        # Delete #6 via CLI, then reload/change filter or delete in UI: switching to exclude clamps to page 1
        page.get_by_test_id("filter-archived").select_option("exclude")
        expect(page.get_by_test_id("pagination-info")).to_have_text("Page 1 of 1")

        # Select-all updates bulk bar without extra reload and clears on filter reset
        page.get_by_test_id("select-all-issues").check()
        expect(page.get_by_test_id("bulk-selected-count")).to_have_text("5 selected")
        page.get_by_test_id("btn-reset-filters").click()
        expect(page.get_by_test_id("bulk-actions-bar")).to_be_hidden()

        # Modal error banners visible inside labels-manager & export-import-panel
        page.get_by_test_id("nav-labels").click()
        page.get_by_test_id("label-rename-input-triage").fill("")
        page.get_by_test_id("btn-label-rename-triage").click()
        expect(page.get_by_test_id("labels-error-banner")).to_be_visible()

        # Global rename syncs filter-label when active
        page.locator("#btn-close-labels-manager").click()
        page.get_by_test_id("filter-label").fill("triage")
        page.get_by_test_id("btn-apply-filters").click()
        page.get_by_test_id("nav-labels").click()
        page.get_by_test_id("label-rename-input-triage").fill("triaged")
        page.get_by_test_id("btn-label-rename-triage").click()
        expect(page.get_by_test_id("label-item-triaged")).to_be_visible()
        page.locator("#btn-close-labels-manager").click()
        expect(page.get_by_test_id("filter-label")).to_have_value("triaged")

        # Export modal: All issues includes archived #6 (6 issues), Filtered with Exclude archived excludes #6 (5 issues)
        page.get_by_test_id("btn-reset-filters").click()
        page.get_by_test_id("nav-export-import").click()
        preview = page.get_by_test_id("export-preview-output")
        page.get_by_test_id("export-scope-select").select_option("all")
        page.get_by_test_id("export-format-select").select_option("json")
        page.get_by_test_id("btn-export-submit").click()
        expect(preview).to_have_value(re.compile(r'"count":\s*6'))
        all_exported = json.loads(preview.input_value())
        assert all_exported["count"] == 6

        page.get_by_test_id("export-scope-select").select_option("filtered")
        page.get_by_test_id("btn-export-submit").click()
        expect(preview).to_have_value(re.compile(r'"count":\s*5'))
        filtered_exported = json.loads(preview.input_value())
        assert filtered_exported["count"] == 5

        # Single export with non-existent issue shows export-error-banner inside modal
        page.get_by_test_id("export-scope-select").select_option("single")
        page.get_by_test_id("export-issue-number-input").fill("999")
        page.get_by_test_id("btn-export-submit").click()
        expect(page.get_by_test_id("export-error-banner")).to_be_visible()
        page.locator("#btn-close-export-import").click()

        # Transient detail state reset when jumping to another issue
        page.get_by_test_id("issue-summary-1").click()
        page.get_by_test_id("btn-edit-issue").click()
        expect(page.get_by_test_id("edit-issue-form")).to_be_visible()
        page.get_by_test_id("issue-jump-input").fill("#2")
        page.get_by_test_id("btn-issue-jump").click()
        expect(page.get_by_test_id("detail-number")).to_have_text("#2")
        expect(page.get_by_test_id("edit-issue-form")).to_be_hidden()
