"""Playwright responsive layout, accessibility (a11y), dual-theme, deep-link, and zero-console-error audit suite."""

from __future__ import annotations

from pathlib import Path

from playwright.sync_api import expect
import pytest

from tests.ui_e2e.conftest import LiveUIEnv


def _assert_dom_and_a11y_invariants(page, *, check_desktop_overflow: bool = False) -> None:
    """Assert zero duplicate IDs, zero broken images, accessible button names, and optional overflow check."""
    audit = page.evaluate(
        """() => {
            const ids = Array.from(document.querySelectorAll('[id]')).map((el) => el.id).filter(Boolean);
            const seen = new Set();
            const duplicateIds = [];
            for (const id of ids) {
                if (seen.has(id)) duplicateIds.push(id);
                seen.add(id);
            }

            const brokenImages = [];
            for (const img of document.querySelectorAll('img')) {
                const style = window.getComputedStyle(img);
                if (style.display === 'none' || style.visibility === 'hidden') continue;
                if (!img.complete || img.naturalWidth === 0) {
                    brokenImages.push(img.getAttribute('src') || '(no src)');
                }
            }

            const unnamedButtons = [];
            for (const btn of document.querySelectorAll('button')) {
                const rect = btn.getBoundingClientRect();
                if (rect.width === 0 && rect.height === 0) continue;
                const label = (
                    btn.innerText ||
                    btn.textContent ||
                    btn.getAttribute('aria-label') ||
                    btn.getAttribute('title') ||
                    ''
                ).trim();
                if (!label) {
                    unnamedButtons.push(btn.outerHTML.slice(0, 120));
                }
            }

            return {
                duplicateIds,
                brokenImages,
                unnamedButtons,
                scrollWidth: document.documentElement.scrollWidth,
                clientWidth: document.documentElement.clientWidth,
            };
        }"""
    )
    assert audit["duplicateIds"] == [], f"Duplicate DOM IDs found: {audit['duplicateIds']}"
    assert audit["brokenImages"] == [], f"Broken visible images found: {audit['brokenImages']}"
    assert audit["unnamedButtons"] == [], f"Visible buttons missing accessible names: {audit['unnamedButtons']}"
    if check_desktop_overflow:
        assert audit["scrollWidth"] <= audit["clientWidth"] + 2, (
            f"Unexpected horizontal overflow on desktop: scrollWidth={audit['scrollWidth']} > clientWidth={audit['clientWidth']}"
        )


@pytest.mark.e2e
def test_responsive_dual_theme_a11y_visual_and_zero_console_error_audit(
    ui_env: LiveUIEnv, tmp_path: Path, ui_png_file: Path
) -> None:
    """Audit all primary Web UI views across Desktop/Tablet/Mobile and Light/Dark themes for zero errors, a11y, and screenshots."""
    page = ui_env.page
    cli = ui_env.cli

    console_errors: list[str] = []
    http_errors: list[str] = []
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("response", lambda resp: http_errors.append(f"{resp.status} {resp.url}") if resp.status >= 400 else None)

    # Seed representative Agile workspace: epic -> story -> subtask + bug + blocking link + checklist + image + [SYNC-POINT]
    epic = cli.run_json(
        "create",
        "--type",
        "epic",
        "--priority",
        "high",
        "--milestone",
        "v2.0",
        "--summary",
        "Zero-Bug Quality Initiative",
        "--description",
        "## Overview\nTrack **quality** across CLI and Web UI.",
        "--image",
        str(ui_png_file),
        "--image-alt",
        "Architecture Diagram",
        "--checklist",
        "Unit coverage green",
        "--checklist",
        "Playwright audit green",
    )
    story = cli.run_json(
        "subissue",
        "add",
        str(epic["number"]),
        "--type",
        "story",
        "--priority",
        "high",
        "--summary",
        "Responsive layout & a11y audit",
        "--description",
        "Verify desktop, tablet, and mobile viewports.",
    )
    bug = cli.run_json(
        "create",
        "--type",
        "bug",
        "--priority",
        "critical",
        "--summary",
        "Fix edge-case flicker",
        "--description",
        "Reproduced on mobile viewport.",
    )
    cli.run_json("link", "add", str(bug["number"]), "blocks", str(epic["number"]))
    cli.run_json(
        "comment",
        "sync",
        str(epic["number"]),
        "--body",
        "Current state: seeded; Next: verify all viewports.",
        "--status",
        "in_progress",
    )

    shots_dir = tmp_path / "visual_audit_shots"
    shots_dir.mkdir()

    viewports = [
        ("desktop", {"width": 1440, "height": 900}, True),
        ("tablet", {"width": 768, "height": 1024}, False),
        ("mobile", {"width": 390, "height": 844}, False),
    ]
    routes = [
        ("list", "#/", "issue-list-table"),
        ("detail", f"#/issues/{epic['number']}", "detail-summary"),
        ("board", "#/board", "kanban-board-view"),
        ("stats", "#/stats", "stats-view"),
    ]

    for theme in ("light", "dark"):
        page.set_viewport_size({"width": 1440, "height": 900})
        page.goto(f"{ui_env.base_url}/#/", wait_until="networkidle")
        cur_theme = page.evaluate("() => document.documentElement.getAttribute('data-theme') || 'light'")
        if cur_theme != theme:
            page.get_by_test_id("btn-theme-toggle").click()
            expect(page.locator("html")).to_have_attribute("data-theme", theme)

        for vp_name, vp_size, check_overflow in viewports:
            page.set_viewport_size(vp_size)
            for route_name, hash_route, ready_testid in routes:
                page.goto(f"{ui_env.base_url}/{hash_route}", wait_until="networkidle")
                expect(page.get_by_test_id(ready_testid)).to_be_visible(timeout=5000)
                _assert_dom_and_a11y_invariants(page, check_desktop_overflow=check_overflow)
                if vp_name in ("desktop", "mobile"):
                    shot_path = shots_dir / f"{theme}_{vp_name}_{route_name}.png"
                    page.screenshot(path=str(shot_path), full_page=False)
                    assert shot_path.is_file() and shot_path.stat().st_size > 1000

    # Verify browser back/forward navigation & keyboard command palette
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(f"{ui_env.base_url}/#/", wait_until="networkidle")
    page.get_by_test_id(f"issue-summary-{story['number']}").click()
    expect(page.get_by_test_id("detail-number")).to_have_text(f"#{story['number']}", timeout=5000)
    page.go_back()
    expect(page.get_by_test_id("issue-list-table")).to_be_visible(timeout=5000)
    page.go_forward()
    expect(page.get_by_test_id("detail-number")).to_have_text(f"#{story['number']}", timeout=5000)

    # Command palette open + Escape close
    page.keyboard.press("Control+k")
    expect(page.get_by_test_id("command-palette-modal")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_test_id("command-palette-modal")).to_be_hidden()

    assert not console_errors, f"Console errors encountered: {console_errors}"
    assert not http_errors, f"Unexpected HTTP >=400 responses: {http_errors}"
