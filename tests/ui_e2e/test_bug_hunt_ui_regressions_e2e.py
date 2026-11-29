"""Playwright Chromium E2E regression tests covering all v1.1.1 Web UI bug-hunt fixes."""

from __future__ import annotations

from pathlib import Path

from playwright.sync_api import expect

from tests.ui_e2e.conftest import LiveUIEnv


def test_ui_zwsp_orphan_asset_archive_selection_and_parity_regressions(
    ui_env: LiveUIEnv, ui_png_file: Path
) -> None:
    page = ui_env.page
    assets_dir = ui_env.data_dir / "assets"

    # 1. Zero-width space sentinel alone in WYSIWYG editor must fail validation (not bypass mandatory check)
    page.get_by_test_id("btn-new-issue").click()
    page.get_by_test_id("create-summary-input").fill("ZWSP validation check")
    page.get_by_test_id("create-desc-editor").evaluate("el => { el.innerHTML = '\\u200b'; }")
    page.get_by_test_id("btn-create-submit").click()
    expect(page.get_by_test_id("create-validation-error")).to_be_visible()
    assert ui_env.cli.run_json("list")["total"] == 0

    # 2. Inline image uploaded into create modal and then cancelled must NOT leak an orphan file in assets/
    page.get_by_test_id("create-desc-btn-image").click()
    page.get_by_test_id("create-desc-image-file").set_input_files(str(ui_png_file))
    expect(page.locator('[data-testid="create-desc-editor"] img')).to_have_count(1)
    assert len(list(assets_dir.glob("*"))) == 1
    with page.expect_response(lambda r: "/api/assets/" in r.url and r.request.method == "DELETE" and r.status == 200):
        page.get_by_test_id("btn-create-cancel").click()
    expect(page.get_by_test_id("create-issue-modal")).to_be_hidden()
    expect(page.locator('[data-testid="create-desc-editor"] img')).to_have_count(0)
    assert list(assets_dir.glob("*")) == []

    # Seed two issues via CLI (plus a label for recolor check)
    ui_env.cli.run_json(
        "create",
        "--summary",
        "Primary issue for selection & sync tests",
        "--description",
        "<p>Initial description</p>",
    )
    ui_env.cli.run_json(
        "create",
        "--summary",
        "Second visible issue",
        "--description",
        "<p>Second body</p>",
    )
    ui_env.cli.run_json(
        "comment",
        "add",
        "1",
        "--image-url",
        "https://example.com/[sync-point].png",
    )
    ui_env.cli.run_json(
        "comment",
        "add",
        "1",
        "--body",
        "<p>Plain comment to edit and promote</p>",
    )

    page.reload(wait_until="domcontentloaded")
    expect(page.get_by_test_id("issue-row-1")).to_be_visible()

    # 3. Archiving selected issue #1 while archived='exclude' clears #1 from selectedNumbers
    page.get_by_test_id("issue-checkbox-1").check()
    expect(page.get_by_test_id("bulk-actions-bar")).to_be_visible()
    page.get_by_test_id("issue-number-1").click()
    expect(page.get_by_test_id("detail-number")).to_have_text("#1")
    page.get_by_test_id("btn-archive-issue").click()
    expect(page.get_by_test_id("detail-archived-badge")).to_be_visible()
    page.get_by_test_id("btn-back-to-list").click()
    expect(page.get_by_test_id("issue-row-2")).to_be_visible()
    expect(page.get_by_test_id("bulk-actions-bar")).to_be_hidden()

    # Unarchive #1 via CLI and reopen #1 in UI
    ui_env.cli.run_json("restore", "1")
    page.get_by_test_id("issue-jump-input").fill("1")
    page.get_by_test_id("btn-issue-jump").click()
    expect(page.get_by_test_id("detail-number")).to_have_text("#1")

    # 4. Image URL containing `[sync-point]` must NOT trigger false-positive sync banner/badge
    expect(page.get_by_test_id("detail-sync-point-banner")).to_be_hidden()
    expect(page.get_by_test_id("comment-sync-badge-1")).to_have_count(0)

    # 5. Unsaved comment edit draft is preserved across header type change, and sync checkbox promotes comment #2
    page.get_by_test_id("btn-edit-comment-2").click()
    page.get_by_test_id("edit-comment-2-editor").fill("Unsaved draft still here")
    page.get_by_test_id("edit-comment-2-editor").dispatch_event("input")
    page.get_by_test_id("detail-type-select").select_option("todo")
    expect(page.get_by_test_id("detail-type")).to_have_text("todo")
    expect(page.get_by_test_id("edit-comment-2-editor")).to_contain_text("Unsaved draft still here")

    page.get_by_test_id("edit-comment-sync-checkbox-2").check()
    page.get_by_test_id("btn-save-comment-2").click()
    expect(page.get_by_test_id("comment-sync-badge-2")).to_be_visible()
    expect(page.get_by_test_id("detail-sync-point-banner")).to_be_visible()
    expect(page.get_by_test_id("detail-sync-point-body")).to_contain_text("Unsaved draft still here")

    # 6. `btn-insert-sync-template` is idempotent on repeated clicks
    page.get_by_test_id("btn-insert-sync-template").click()
    page.get_by_test_id("btn-insert-sync-template").click()
    tpl_html = page.get_by_test_id("new-comment-editor").inner_html()
    assert tpl_html.lower().count("[sync-point]") == 1

    # 7. Label recoloring via labels-manager updates label hex color
    page.get_by_test_id("nav-labels").click()
    page.get_by_test_id("label-create-name").fill("triage")
    page.get_by_test_id("label-create-color").fill("#ef4444")
    page.get_by_test_id("btn-label-create").click()
    expect(page.get_by_test_id("label-item-triage")).to_be_visible()
    page.get_by_test_id("label-color-input-triage").fill("#10b981")
    page.get_by_test_id("btn-label-rename-triage").click()
    expect(page.get_by_test_id("label-color-input-triage")).to_have_value("#10b981")
    labels_after = ui_env.cli.run_json("label", "list")["labels"]
    assert any(l["name"] == "triage" and l["color"] == "#10b981" for l in labels_after)

    assert ui_env.page_errors == []
    assert ui_env.server_5xx_errors == []
