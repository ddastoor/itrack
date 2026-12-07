"""Playwright Web UI E2E parity test for the v1.8.0 Terminal TUI preview panel."""

from __future__ import annotations

from playwright.sync_api import expect

from tests.ui_e2e.conftest import LiveUIEnv


def test_web_ui_features_modal_renders_live_tui_snapshot_preview(ui_env: LiveUIEnv) -> None:
    page = ui_env.page

    r1 = ui_env.cli.run(
        "create",
        "--summary",
        "Verify TUI Web Preview",
        "--description",
        "Ensure Web UI Features modal renders live TUI snapshots.",
        "--type",
        "feature",
        "--priority",
        "high",
        "--status",
        "in_progress",
        "--json",
    )
    assert r1.returncode == 0

    r_sp = ui_env.cli.run(
        "comment",
        "sync",
        "1",
        "--body",
        "TUI preview ready for inspection.",
        "--json",
    )
    assert r_sp.returncode == 0

    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda exc: page_errors.append(str(exc)))

    page.goto(ui_env.base_url, wait_until="networkidle")
    page.get_by_test_id("nav-features").click()
    expect(page.get_by_test_id("features-view")).to_be_visible()
    expect(page.get_by_test_id("features-tui-panel")).to_be_visible()

    preview = page.get_by_test_id("tui-snapshot-preview")
    expect(preview).to_contain_text("Verify TUI Web Preview")
    expect(preview).to_contain_text("[1:Resume]")

    page.get_by_test_id("tui-preview-view-select").select_option("board")
    expect(preview).to_contain_text("[3:Board]")
    expect(preview).to_contain_text("IN_PROGRESS (1)")

    page.get_by_test_id("tui-preview-view-select").select_option("comments")
    expect(preview).to_contain_text("[5:Comments]")
    expect(preview).to_contain_text("C-1")

    page.get_by_test_id("tui-preview-view-select").select_option("ops")
    expect(preview).to_contain_text("[6:Ops]")
    expect(preview).to_contain_text("Workspace Operations & Health Overview")

    assert console_errors == []
    assert page_errors == []
