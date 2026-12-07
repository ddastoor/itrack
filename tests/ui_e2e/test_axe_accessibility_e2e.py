"""Playwright + axe-core WCAG 2.1 AA accessibility audit across all Web UI views & modals (Light + Dark)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Page, expect
import pytest

from tests.ui_e2e.conftest import LiveUIEnv

WCAG_AXE_OPTIONS: dict[str, Any] = {
    "runOnly": {
        "type": "tag",
        "values": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"],
    },
    "resultTypes": ["violations"],
}


def _run_axe_check(page: Page, screen_label: str) -> list[dict[str, Any]]:
    results = Axe().run(page, options=WCAG_AXE_OPTIONS)
    violations: list[dict[str, Any]] = list(results.response.get("violations", []))
    formatted: list[dict[str, Any]] = []
    for v in violations:
        nodes_preview = [
            {
                "target": n.get("target"),
                "html": str(n.get("html", ""))[:180],
                "failureSummary": n.get("failureSummary", ""),
            }
            for n in (v.get("nodes") or [])[:5]
        ]
        formatted.append(
            {
                "screen": screen_label,
                "id": v.get("id"),
                "impact": v.get("impact"),
                "help": v.get("help"),
                "nodes_count": len(v.get("nodes") or []),
                "nodes": nodes_preview,
            }
        )
    return formatted


@pytest.mark.e2e
def test_axe_wcag21_aa_across_all_views_and_themes(ui_env: LiveUIEnv, ui_png_file: Path) -> None:
    """Audit every primary Web UI view and modal in both Light and Dark themes with real axe-core WCAG 2.1 AA."""
    page = ui_env.page
    cli = ui_env.cli

    # Seed realistic workspace so every screen renders non-empty interactive controls
    i1 = cli.run_json(
        "create",
        "--type",
        "epic",
        "--priority",
        "high",
        "--milestone",
        "v2.4",
        "--summary",
        "Accessibility Audit Epic",
        "--description",
        "Verify **WCAG 2.1 AA** across every Web UI screen.",
        "--image",
        str(ui_png_file),
        "--image-alt",
        "Audit Diagram",
        "--checklist",
        "Light mode contrast green",
        "--checklist",
        "Dark mode contrast green",
    )
    i2 = cli.run_json(
        "create",
        "--type",
        "bug",
        "--priority",
        "critical",
        "--status",
        "in_progress",
        "--summary",
        "Blocked downstream bug",
        "--description",
        "Waiting on epic completion.",
        "--link",
        f"blocked_by:{i1['number']}",
    )
    cli.run_json("review", "request", str(i1["number"]), "--note", "Please review")
    cli.run_json(
        "comment",
        "sync",
        str(i2["number"]),
        "--body",
        "In progress; verifying axe-core rules.",
        "--tag",
        "decision",
    )
    cli.run_json("repo", "--ensure")

    page.set_viewport_size({"width": 1280, "height": 860})
    page.goto(ui_env.base_url, wait_until="networkidle")
    expect(page.get_by_test_id("issue-list-table")).to_be_visible()

    all_violations: list[dict[str, Any]] = []

    for theme in ("light", "dark"):
        page.evaluate(
            """(t) => {
                document.documentElement.setAttribute('data-theme', t);
                localStorage.setItem('itrack_theme', t);
            }""",
            theme,
        )
        page.wait_for_timeout(120)

        # 1. Issues List
        page.get_by_test_id("nav-issues").click()
        expect(page.get_by_test_id("issue-list-table")).to_be_visible()
        all_violations.extend(_run_axe_check(page, f"{theme}:issues"))

        # 2. Kanban Board
        page.get_by_test_id("nav-board").click()
        expect(page.get_by_test_id("kanban-board-view")).to_be_visible()
        all_violations.extend(_run_axe_check(page, f"{theme}:board"))

        # 3. Inbox
        page.get_by_test_id("nav-inbox").click()
        expect(page.get_by_test_id("inbox-view")).to_be_visible()
        all_violations.extend(_run_axe_check(page, f"{theme}:inbox"))

        # 4. Search
        page.get_by_test_id("nav-search").click()
        expect(page.get_by_test_id("search-view")).to_be_visible()
        all_violations.extend(_run_axe_check(page, f"{theme}:search"))

        # 5. Stats
        page.get_by_test_id("nav-stats").click()
        expect(page.get_by_test_id("stats-view")).to_be_visible()
        all_violations.extend(_run_axe_check(page, f"{theme}:stats"))

        # 6. Ops
        page.get_by_test_id("nav-ops").click()
        expect(page.get_by_test_id("ops-view")).to_be_visible()
        all_violations.extend(_run_axe_check(page, f"{theme}:ops"))

        # 7. Resume
        page.get_by_test_id("nav-resume").click()
        expect(page.get_by_test_id("resume-view")).to_be_visible()
        all_violations.extend(_run_axe_check(page, f"{theme}:resume"))

        # 8. Issue Detail
        page.get_by_test_id("nav-issues").click()
        expect(page.get_by_test_id("issue-list-table")).to_be_visible()
        page.get_by_test_id(f"issue-row-{i1['number']}").get_by_text("Accessibility Audit Epic").click()
        expect(page.get_by_test_id("detail-summary")).to_be_visible()
        all_violations.extend(_run_axe_check(page, f"{theme}:detail"))

        # 9. Features Modal (also verify Escape closes modal)
        page.get_by_test_id("nav-features").click()
        expect(page.get_by_test_id("features-view")).to_be_visible()
        all_violations.extend(_run_axe_check(page, f"{theme}:features_modal"))
        page.keyboard.press("Escape")
        expect(page.get_by_test_id("features-view")).to_be_hidden()

        # 10. Create Issue Modal (also verify Escape closes modal)
        page.get_by_test_id("btn-new-issue").click()
        expect(page.get_by_test_id("create-issue-modal")).to_be_visible()
        all_violations.extend(_run_axe_check(page, f"{theme}:create_modal"))
        page.keyboard.press("Escape")
        expect(page.get_by_test_id("create-issue-modal")).to_be_hidden()

    if all_violations:
        lines = [f"Found {len(all_violations)} WCAG 2.1 AA axe-core violation group(s):"]
        for v in all_violations:
            lines.append(
                f"  - [{v['screen']}] ({v['impact']}) {v['id']}: {v['help']} "
                f"(nodes={v['nodes_count']}, first={v['nodes'][0] if v['nodes'] else None})"
            )
        pytest.fail("\n".join(lines))
