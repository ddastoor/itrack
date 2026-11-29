"""Round 2 Playwright Chromium E2E regression tests covering Web UI SPA fixes (Bug 12)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from playwright.sync_api import Route, expect

from tests.ui_e2e.conftest import LiveUIEnv


def test_ui_open_edit_form_sync_and_create_cancel_staged_cleanup(
    tmp_path: Path, ui_env: LiveUIEnv
) -> None:
    page = ui_env.page

    file_a = tmp_path / "staged_a.txt"
    file_a.write_text("payload a", encoding="utf-8")
    file_b = tmp_path / "uploaded_b.txt"
    file_b.write_text("payload b", encoding="utf-8")

    # 1. Cancelling create modal clears staged attachments immediately
    page.get_by_test_id("btn-new-issue").click()
    expect(page.get_by_test_id("create-issue-modal")).to_be_visible()
    page.get_by_test_id("create-attachments-input").set_input_files(str(file_a))
    expect(page.get_by_test_id("create-staged-attachment-0")).to_be_visible()

    page.get_by_test_id("btn-create-cancel").click()
    expect(page.get_by_test_id("create-issue-modal")).to_be_hidden()
    expect(page.locator('[data-testid="create-attachments-list"] > *')).to_have_count(0)
    assert page.get_by_test_id("create-attachments-input").input_value() == ""

    # Creating an issue afterwards must not carry over cancelled staged attachments
    page.get_by_test_id("btn-new-issue").click()
    expect(page.locator('[data-testid="create-attachments-list"] > *')).to_have_count(0)
    page.get_by_test_id("create-summary-input").fill("Edit sync host")
    page.get_by_test_id("create-desc-editor").fill("Initial body")
    page.get_by_test_id("btn-create-submit").click()
    expect(page.get_by_test_id("detail-number")).to_have_text("#1")
    assert ui_env.cli.run_json("show", "1")["attachment_count"] == 0

    # Seed attachment #1 and label 'alpha' via CLI, then reload detail view
    ui_env.cli.run_json("edit", "1", "--attach", str(file_a), "--add-label", "alpha")
    page.reload(wait_until="networkidle")
    page.get_by_test_id("issue-number-1").click()
    expect(page.get_by_test_id("detail-number")).to_have_text("#1")
    expect(page.get_by_test_id("attachment-item-1")).to_be_visible()
    expect(page.get_by_test_id("detail-label-chip-alpha")).to_be_visible()

    # 2. Open edit-issue-form and mark attachment #1 for removal
    page.get_by_test_id("btn-edit-issue").click()
    expect(page.get_by_test_id("edit-issue-form")).to_be_visible()
    expect(page.get_by_test_id("edit-labels-input")).to_have_value("alpha")
    page.get_by_test_id("btn-edit-remove-attachment-1").click()
    expect(page.get_by_test_id("btn-edit-remove-attachment-1")).to_have_text("Undo")

    # While edit form stays open: upload attachment #2 from detail panel
    page.get_by_test_id("attachment-file-input").set_input_files(str(file_b))
    page.get_by_test_id("btn-upload-attachment").click()
    expect(page.get_by_test_id("attachment-item-2")).to_be_visible()
    expect(page.get_by_test_id("edit-attachment-item-1")).to_be_visible()
    expect(page.get_by_test_id("btn-edit-remove-attachment-1")).to_have_text("Undo")
    expect(page.get_by_test_id("edit-attachment-item-2")).to_be_visible()

    # While edit form stays open: delete attachment #1 from detail panel (prunes stale marked ID)
    page.get_by_test_id("btn-remove-attachment-1").click()
    expect(page.get_by_test_id("attachment-item-1")).to_have_count(0)
    expect(page.get_by_test_id("edit-attachment-item-1")).to_have_count(0)

    # While edit form stays open: remove label 'alpha' chip and add 'beta'
    page.get_by_test_id("btn-remove-issue-label-alpha").click()
    expect(page.get_by_test_id("detail-label-chip-alpha")).to_have_count(0)
    expect(page.get_by_test_id("edit-labels-input")).to_have_value("")

    page.get_by_test_id("detail-add-label-input").fill("beta")
    page.get_by_test_id("btn-add-issue-label").click()
    expect(page.get_by_test_id("detail-label-chip-beta")).to_be_visible()
    expect(page.get_by_test_id("edit-labels-input")).to_have_value("beta")

    # Saving edit form succeeds cleanly without 404 on pruned attachment #1 or resurrecting 'alpha'
    page.get_by_test_id("edit-summary-input").fill("Edit sync updated")
    page.get_by_test_id("btn-edit-save").click()
    expect(page.get_by_test_id("edit-issue-form")).to_be_hidden()
    expect(page.get_by_test_id("edit-validation-error")).to_be_hidden()
    expect(page.get_by_test_id("detail-summary")).to_have_text("Edit sync updated")
    expect(page.get_by_test_id("detail-label-chip-beta")).to_be_visible()
    expect(page.get_by_test_id("detail-label-chip-alpha")).to_have_count(0)

    assert ui_env.page_errors == []
    assert ui_env.server_5xx_errors == []


def test_ui_incremental_attachment_retry_and_comment_delete_asset_cleanup(
    tmp_path: Path, ui_env: LiveUIEnv, ui_png_file: Path
) -> None:
    page = ui_env.page
    assets_dir = ui_env.data_dir / "assets"

    att1 = tmp_path / "att1.txt"
    att2 = tmp_path / "att2.txt"
    catt1 = tmp_path / "catt1.txt"
    catt2 = tmp_path / "catt2.txt"
    for p, content in ((att1, "one"), (att2, "two"), (catt1, "c-one"), (catt2, "c-two")):
        p.write_text(content, encoding="utf-8")

    ui_env.cli.run_json(
        "create",
        "--summary",
        "Retry host",
        "--description",
        "<p>Body</p>",
        "--attach",
        str(att1),
        "--attach",
        str(att2),
    )
    ui_env.cli.run_json(
        "comment",
        "add",
        "1",
        "--body",
        "<p>Comment with two attachments</p>",
        "--attach",
        str(catt1),
        "--attach",
        str(catt2),
    )
    ui_env.cli.run_json("comment", "add", "1", "--body", "<p>Comment to delete while editing</p>")

    issue_data = ui_env.cli.run_json("show", "1")
    iss_atts = [a["id"] for a in issue_data["attachments"] if a["comment_id"] is None]
    cmt_atts = [a["id"] for a in issue_data["comments"][0]["attachments"]]
    assert len(iss_atts) == 2
    assert len(cmt_atts) == 2

    page.reload(wait_until="networkidle")
    page.get_by_test_id("issue-number-1").click()
    expect(page.get_by_test_id("detail-number")).to_have_text("#1")

    # 1. Issue edit incremental attachment deletion retry (no 404 on already-deleted attachment)
    page.get_by_test_id("btn-edit-issue").click()
    page.get_by_test_id("edit-summary-input").fill("Retried issue summary")
    page.get_by_test_id(f"btn-edit-remove-attachment-{iss_atts[0]}").click()
    page.get_by_test_id(f"btn-edit-remove-attachment-{iss_atts[1]}").click()

    delete_calls: list[str] = []
    fail_second_once = {"armed": True, "seen": 0}

    def _issue_att_delete_route(route: Route) -> None:
        if route.request.method == "DELETE":
            delete_calls.append(route.request.url)
            fail_second_once["seen"] += 1
            if fail_second_once["armed"] and fail_second_once["seen"] == 2:
                fail_second_once["armed"] = False
                route.fulfill(
                    status=409,
                    content_type="application/json",
                    body='{"detail": "Simulated attachment delete conflict"}',
                )
                return
        route.continue_()

    page.route("**/api/issues/1/attachments/*", _issue_att_delete_route)

    page.get_by_test_id("btn-edit-save").click()
    expect(page.get_by_test_id("edit-validation-error")).to_be_visible()
    expect(page.get_by_test_id("detail-summary")).to_have_text("Retried issue summary")
    expect(page.get_by_test_id(f"edit-attachment-item-{iss_atts[0]}")).to_have_count(0)
    expect(page.get_by_test_id(f"edit-attachment-item-{iss_atts[1]}")).to_be_visible()
    expect(page.get_by_test_id(f"btn-edit-remove-attachment-{iss_atts[1]}")).to_have_text("Undo")

    delete_calls.clear()
    page.get_by_test_id("btn-edit-save").click()
    expect(page.get_by_test_id("edit-issue-form")).to_be_hidden()
    expect(page.get_by_test_id("edit-validation-error")).to_be_hidden()
    expect(page.get_by_test_id(f"attachment-item-{iss_atts[1]}")).to_have_count(0)
    assert all(f"/attachments/{iss_atts[0]}" not in u for u in delete_calls)

    page.unroute("**/api/issues/1/attachments/*")

    # 2. Comment edit incremental attachment deletion retry (no 404 on already-deleted attachment)
    page.get_by_test_id("btn-edit-comment-1").click()
    page.get_by_test_id("edit-comment-1-editor").fill("Edited comment after retry")
    page.get_by_test_id("edit-comment-1-editor").dispatch_event("input")
    page.get_by_test_id(f"btn-edit-comment-remove-attachment-{cmt_atts[0]}").click()
    page.get_by_test_id(f"btn-edit-comment-remove-attachment-{cmt_atts[1]}").click()

    cmt_delete_calls: list[str] = []
    cmt_fail_once = {"armed": True, "seen": 0}

    def _cmt_att_delete_route(route: Route) -> None:
        if route.request.method == "DELETE":
            cmt_delete_calls.append(route.request.url)
            cmt_fail_once["seen"] += 1
            if cmt_fail_once["armed"] and cmt_fail_once["seen"] == 2:
                cmt_fail_once["armed"] = False
                route.fulfill(
                    status=409,
                    content_type="application/json",
                    body='{"detail": "Simulated comment attachment conflict"}',
                )
                return
        route.continue_()

    page.route("**/api/issues/1/attachments/*", _cmt_att_delete_route)

    page.get_by_test_id("btn-save-comment-1").click()
    expect(page.get_by_test_id("edit-comment-error-1")).to_be_visible()
    expect(page.get_by_test_id(f"btn-edit-comment-remove-attachment-{cmt_atts[0]}")).to_have_count(0)
    expect(page.get_by_test_id(f"btn-edit-comment-remove-attachment-{cmt_atts[1]}")).to_have_text("Undo")

    cmt_delete_calls.clear()
    page.get_by_test_id("btn-save-comment-1").click()
    expect(page.get_by_test_id("edit-comment-1-editor")).to_have_count(0)
    expect(page.get_by_test_id("comment-body-1")).to_contain_text("Edited comment after retry")
    expect(page.get_by_test_id(f"comment-attachment-item-{cmt_atts[1]}")).to_have_count(0)
    assert all(f"/attachments/{cmt_atts[0]}" not in u for u in cmt_delete_calls)

    page.unroute("**/api/issues/1/attachments/*")

    # 3. Deleting a comment while editing it discards unsaved inline image uploads in assets/
    page.get_by_test_id("btn-edit-comment-2").click()
    page.get_by_test_id("edit-comment-2-btn-image").click()
    page.get_by_test_id("edit-comment-2-image-file").set_input_files(str(ui_png_file))
    expect(page.locator('[data-testid="edit-comment-2-editor"] img')).to_have_count(1)
    assert len(list(assets_dir.glob("*"))) == 1

    with page.expect_response(lambda r: "/api/assets/" in r.url and r.request.method == "DELETE" and r.status == 200):
        page.get_by_test_id("btn-delete-comment-2").click()
    expect(page.get_by_test_id("comment-item-2")).to_have_count(0)
    assert list(assets_dir.glob("*")) == []

    assert ui_env.page_errors == []
    assert ui_env.server_5xx_errors == []
