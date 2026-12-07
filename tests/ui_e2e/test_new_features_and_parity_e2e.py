"""Playwright Chromium E2E and CLI-UI parity tests for all v1.1.4 Web UI capabilities."""

from __future__ import annotations

import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Browser, BrowserContext, expect

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests.ui_e2e.conftest import LiveUIEnv  # noqa: E402
from tests.unit_and_cli.conftest import CLIRunner  # noqa: E402

PYTHON_BIN = sys.executable
SERVER_ENTRY = REPO_ROOT / "itrack-server.py"


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_health(base_url: str, proc: subprocess.Popen[str]) -> None:
    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            out, err = proc.communicate(timeout=2)
            raise RuntimeError(f"Server exited prematurely ({proc.returncode}):\n{out}\n{err}")
        try:
            with urllib.request.urlopen(f"{base_url}/api/health", timeout=1.0) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.08)
    raise TimeoutError(f"Server at {base_url} did not become healthy")


def test_list_ready_queue_claim_checklists_subissues_graph_and_manual_commits_e2e(
    ui_env: LiveUIEnv,
) -> None:
    page = ui_env.page
    cli = ui_env.cli

    # Default `/` renders #list-view, hides #board-view and #stats-view, connects SSE live sync
    expect(page.get_by_test_id("issue-list-table")).to_be_visible()
    expect(page.get_by_test_id("kanban-board-view")).to_be_hidden()
    expect(page.get_by_test_id("stats-view")).to_be_hidden()
    expect(page.get_by_test_id("live-sync-status")).to_have_attribute("data-state", "connected", timeout=5000)

    # Seed issues via CLI: #1 (high, checklist 0/2, blocks #2), #2 (critical, blocked), #3 (low, child of #1)
    i1 = cli.run_json(
        "create",
        "--summary",
        "Blocker Epic",
        "--description",
        "<p>Epic root</p>",
        "--priority",
        "high",
        "--checklist",
        "Step A",
        "--checklist",
        "Step B",
    )
    i2 = cli.run_json(
        "create",
        "--summary",
        "Blocked Critical",
        "--description",
        "<p>Blocked task</p>",
        "--priority",
        "critical",
        "--milestone",
        "v2.0",
        "--link",
        f"blocked_by:{i1['number']}",
    )
    i3 = cli.run_json(
        "create",
        "--summary",
        "Subtask Child",
        "--description",
        "<p>Child task</p>",
        "--priority",
        "low",
        "--parent",
        str(i1["number"]),
    )

    # Wait for SSE refresh on list view
    expect(page.get_by_test_id(f"issue-row-{i3['number']}")).to_be_visible(timeout=6000)
    expect(page.get_by_test_id(f"issue-ready-badge-{i1['number']}")).to_be_visible()
    expect(page.get_by_test_id(f"issue-ready-badge-{i2['number']}")).to_have_count(0)
    expect(page.get_by_test_id(f"issue-checklist-progress-{i1['number']}")).to_have_text("0/2")
    expect(page.get_by_test_id(f"issue-parent-badge-{i3['number']}")).to_have_text(f"parent:#{i1['number']}")

    # Ready Queue filter toggle & Parent filter
    page.get_by_test_id("filter-ready-only").check()
    expect(page.get_by_test_id(f"issue-row-{i2['number']}")).to_have_count(0)
    expect(page.get_by_test_id(f"issue-row-{i1['number']}")).to_be_visible()
    expect(page.get_by_test_id(f"issue-row-{i3['number']}")).to_be_visible()
    page.get_by_test_id("filter-ready-only").uncheck()
    expect(page.get_by_test_id(f"issue-row-{i2['number']}")).to_be_visible()

    page.get_by_test_id("filter-parent").fill(str(i1["number"]))
    page.get_by_test_id("btn-apply-filters").click()
    expect(page.get_by_test_id("issue-list-table").locator("tbody tr")).to_have_count(1)
    expect(page.get_by_test_id(f"issue-row-{i3['number']}")).to_be_visible()
    page.get_by_test_id("btn-reset-filters").click()
    expect(page.get_by_test_id("issue-list-table").locator("tbody tr")).to_have_count(3)

    # Claim Next claims #1 (highest ready unblocked) and opens detail view
    page.get_by_test_id("btn-claim-next").click()
    expect(page.get_by_test_id("issue-detail-view")).to_be_visible()
    expect(page.get_by_test_id("detail-number")).to_have_text(f"#{i1['number']}")
    expect(page.get_by_test_id("detail-status")).to_have_text("in_progress")
    assert page.get_by_test_id("detail-claimed-by").inner_text().strip() != "-"
    assert page.get_by_test_id("detail-claimed-at").inner_text().strip() != "-"
    cli_show1 = cli.run_json("show", str(i1["number"]))
    assert cli_show1["status"] == "in_progress"
    assert cli_show1["claimed_by"] == page.get_by_test_id("detail-claimed-by").inner_text().strip()

    # Interactive checklists: toggle, add, edit, delete + CLI parity
    c1_id = i1["checklist"][0]["id"]
    c2_id = i1["checklist"][1]["id"]
    page.get_by_test_id(f"checklist-checkbox-{c1_id}").click()
    expect(page.get_by_test_id("checklist-progress-label")).to_have_text("1/2")

    page.get_by_test_id("checklist-add-input").fill("Step C")
    page.get_by_test_id("btn-add-checklist-item").click()
    expect(page.get_by_test_id("checklist-progress-label")).to_have_text("1/3")

    page.get_by_test_id(f"btn-edit-checklist-{c2_id}").click()
    page.get_by_test_id(f"checklist-edit-input-{c2_id}").fill("Step B Updated")
    page.get_by_test_id(f"btn-save-checklist-{c2_id}").click()
    expect(page.get_by_test_id(f"checklist-title-{c2_id}")).to_have_text("Step B Updated")

    # Delete newly added Step C (3rd item)
    cli_cl = cli.run_json("checklist", "list", str(i1["number"]))
    c3_id = [it["id"] for it in cli_cl["checklist"] if it["title"] == "Step C"][0]
    page.get_by_test_id(f"btn-delete-checklist-{c3_id}").click()
    expect(page.get_by_test_id("checklist-progress-label")).to_have_text("1/2")
    assert len(cli.run_json("checklist", "list", str(i1["number"]))["checklist"]) == 2

    # Sub-issues section: verify child #3, add child #4, navigate child <-> parent
    expect(page.get_by_test_id(f"subissue-item-{i3['number']}")).to_be_visible()
    expect(page.get_by_test_id("subissues-progress")).to_have_text("0/1")
    page.get_by_test_id("subissue-summary-input").fill("UI Child Two")
    page.get_by_test_id("subissue-desc-input").fill("Added from parent detail")
    page.get_by_test_id("btn-add-subissue").click()
    expect(page.get_by_test_id("subissues-progress")).to_have_text("0/2")

    page.get_by_test_id(f"subissue-link-{i3['number']}").click()
    expect(page.get_by_test_id("detail-number")).to_have_text(f"#{i3['number']}")
    expect(page.get_by_test_id("detail-parent-link")).to_have_text(f"#{i1['number']}")
    page.get_by_test_id("detail-parent-link").click()
    expect(page.get_by_test_id("detail-number")).to_have_text(f"#{i1['number']}")

    # Manual commit link & unlink on #1
    page.get_by_test_id("commit-sha-input").fill("a1b2c3d4")
    page.get_by_test_id("commit-subject-input").fill("Manual UI link")
    page.get_by_test_id("commit-kind-select").select_option("fixes")
    page.get_by_test_id("btn-link-commit").click()
    expect(page.locator('[data-testid^="commit-item-"]')).to_have_count(1)
    cli_commits = cli.run_json("commit", "list", str(i1["number"]))["commits"]
    assert len(cli_commits) == 1 and cli_commits[0]["short_sha"] == "a1b2c3d"
    page.get_by_test_id(f"btn-unlink-commit-{cli_commits[0]['id']}").click()
    expect(page.locator('[data-testid^="commit-item-"]')).to_have_count(0)

    # Inline SVG Dependency Graph on #2 and click-navigation back to #1
    page.get_by_test_id("issue-jump-input").fill(str(i2["number"]))
    page.get_by_test_id("btn-issue-jump").click()
    expect(page.get_by_test_id("detail-number")).to_have_text(f"#{i2['number']}")
    expect(page.get_by_test_id("dependency-graph-svg")).to_be_visible()
    expect(page.get_by_test_id(f"graph-node-{i1['number']}")).to_be_visible()
    expect(page.get_by_test_id(f"graph-node-{i2['number']}")).to_be_visible()
    expect(page.get_by_test_id(f"graph-edge-{i1['number']}-{i2['number']}")).to_be_attached()
    page.get_by_test_id(f"graph-node-{i1['number']}").click()
    expect(page.get_by_test_id("detail-number")).to_have_text(f"#{i1['number']}")


def test_kanban_board_drag_drop_swimlanes_saved_views_and_stats_e2e(
    ui_env: LiveUIEnv,
) -> None:
    page = ui_env.page
    cli = ui_env.cli

    i1 = cli.run_json(
        "--actor",
        "alice",
        "create",
        "--summary",
        "High ready card",
        "--description",
        "<p>High</p>",
        "--priority",
        "high",
        "--milestone",
        "M1",
        "--checklist",
        "Verify board",
    )
    i2 = cli.run_json(
        "--actor",
        "claude-agent",
        "create",
        "--summary",
        "Low blocked card",
        "--description",
        "<p>Blocked</p>",
        "--priority",
        "low",
        "--status",
        "blocked",
        "--milestone",
        "M2",
    )
    i3 = cli.run_json(
        "--actor",
        "claude-agent",
        "create",
        "--summary",
        "Closed M1 card",
        "--description",
        "<p>Done</p>",
        "--priority",
        "high",
        "--milestone",
        "M1",
    )
    cli.run_json("--actor", "claude-agent", "claim", str(i3["number"]))
    cli.run_json("--actor", "claude-agent", "close", str(i3["number"]))

    # Navigate to Kanban Board
    page.get_by_test_id("nav-board").click()
    expect(page.get_by_test_id("kanban-board-view")).to_be_visible()
    assert page.url.endswith("#/board")

    cli_board = cli.run_json("board")
    for st in ("open", "in_progress", "in_review", "blocked", "on_hold", "resolved", "closed", "canceled"):
        expect(page.get_by_test_id(f"board-column-{st}")).to_be_visible()
        expect(page.get_by_test_id(f"board-column-count-{st}")).to_have_text(str(len(cli_board["columns"][st])))

    expect(page.get_by_test_id(f"board-card-checklist-{i1['number']}")).to_have_text("0/1")
    expect(page.get_by_test_id(f"board-card-claim-{i1['number']}")).to_be_visible()

    # Drag-and-drop open card #1 -> in_progress column
    page.get_by_test_id(f"board-card-{i1['number']}").drag_to(page.get_by_test_id("board-column-in_progress"))
    expect(page.get_by_test_id("board-column-count-in_progress")).to_have_text("1", timeout=5000)
    expect(page.get_by_test_id("board-column-count-open")).to_have_text("0")
    assert cli.run_json("show", str(i1["number"]))["status"] == "in_progress"

    # Swimlanes by priority and milestone
    page.get_by_test_id("board-group-by-select").select_option("priority")
    expect(page.get_by_test_id("board-swimlane-high")).to_be_visible()
    expect(page.get_by_test_id("board-swimlane-low")).to_be_visible()
    page.get_by_test_id("board-group-by-select").select_option("milestone")
    expect(page.get_by_test_id("board-swimlane-M1")).to_be_visible()
    expect(page.get_by_test_id("board-swimlane-M2")).to_be_visible()
    page.get_by_test_id("board-group-by-select").select_option("none")

    # Saved Views Bar & Modal
    page.get_by_test_id("nav-issues").click()
    page.get_by_test_id("filter-priority").select_option("high")
    page.get_by_test_id("btn-save-current-view").click()
    expect(page.get_by_test_id("save-view-modal")).to_be_visible()
    page.get_by_test_id("save-view-name-input").fill("high-items")
    page.get_by_test_id("save-view-desc-input").fill("High priority issues")
    page.get_by_test_id("btn-save-view-submit").click()
    expect(page.get_by_test_id("save-view-modal")).to_be_hidden()
    expect(page.get_by_test_id("saved-view-chip-high-items")).to_be_visible()

    # Duplicate saved view name renders error banner inside modal
    page.get_by_test_id("btn-save-current-view").click()
    page.get_by_test_id("save-view-name-input").fill("high-items")
    page.get_by_test_id("btn-save-view-submit").click()
    expect(page.get_by_test_id("save-view-error")).to_be_visible()
    page.get_by_test_id("btn-save-view-cancel").click()

    # Reset filters, apply saved view chip -> matches CLI `view run`
    page.get_by_test_id("btn-reset-filters").click()
    expect(page.get_by_test_id("issue-list-table").locator("tbody tr")).to_have_count(3)
    page.get_by_test_id("saved-view-chip-high-items").click()
    cli_view_run = cli.run_json("view", "run", "high-items")
    expect(page.get_by_test_id("issue-list-table").locator("tbody tr")).to_have_count(len(cli_view_run["results"]["items"]))

    # Delete saved view chip
    page.get_by_test_id("btn-delete-saved-view-high-items").click()
    expect(page.get_by_test_id("saved-view-chip-high-items")).to_have_count(0)
    assert cli.run_json("view", "list")["views"] == []

    # Workspace Pulse / Stats view
    page.get_by_test_id("nav-stats").click()
    expect(page.get_by_test_id("stats-view")).to_be_visible()
    assert page.url.endswith("#/stats")
    cli_stats = cli.run_json("stats")
    expect(page.get_by_test_id("stats-total-issues")).to_have_text(str(cli_stats["total_issues"]))
    expect(page.get_by_test_id("stats-ready-count")).to_have_text(str(cli_stats["ready_count"]))
    expect(page.get_by_test_id("stats-blocked-count")).to_have_text(str(cli_stats["blocked_count"]))
    expect(page.get_by_test_id("stats-checklist-progress")).to_have_text(
        f"{cli_stats['checklist_summary']['completed']}/{cli_stats['checklist_summary']['total']}"
    )
    expect(page.get_by_test_id("stats-milestone-row-M1")).to_be_visible()
    expect(page.get_by_test_id("stats-actor-row-claude-agent")).to_be_visible()

    # Milestone filter in Stats view
    page.get_by_test_id("stats-milestone-filter").fill("M1")
    page.get_by_test_id("btn-refresh-stats").click()
    cli_m1_stats = cli.run_json("stats", "--milestone", "M1")
    expect(page.get_by_test_id("stats-total-issues")).to_have_text(str(cli_m1_stats["total_issues"]))


def test_command_palette_shortcuts_theme_hash_routing_mcp_panel_and_sse_e2e(
    ui_env: LiveUIEnv,
) -> None:
    page = ui_env.page
    cli = ui_env.cli

    i1 = cli.run_json("create", "--summary", "Alpha Ticket", "--description", "<p>Alpha</p>")
    i2 = cli.run_json("create", "--summary", "Beta Ticket", "--description", "<p>Beta</p>")
    expect(page.get_by_test_id(f"issue-row-{i2['number']}")).to_be_visible(timeout=6000)

    # Theme toggle + reload persistence
    assert page.locator("html").get_attribute("data-theme") == "light"
    page.get_by_test_id("btn-theme-toggle").click()
    assert page.locator("html").get_attribute("data-theme") == "dark"
    page.reload(wait_until="networkidle")
    assert page.locator("html").get_attribute("data-theme") == "dark"
    page.get_by_test_id("btn-theme-toggle").click()
    assert page.locator("html").get_attribute("data-theme") == "light"

    # Keyboard shortcuts: j/k/Enter navigation
    page.locator("body").click()
    page.keyboard.press("j")
    expect(page.get_by_test_id(f"issue-row-{i1['number']}")).to_have_class("row-active")
    page.keyboard.press("j")
    expect(page.get_by_test_id(f"issue-row-{i2['number']}")).to_have_class("row-active")
    page.keyboard.press("k")
    expect(page.get_by_test_id(f"issue-row-{i1['number']}")).to_have_class("row-active")
    page.keyboard.press("Enter")
    expect(page.get_by_test_id("detail-number")).to_have_text(f"#{i1['number']}")

    # Return to list & verify input-guard prevents shortcuts inside <input> / <textarea> / [contenteditable]
    page.get_by_test_id("btn-back-to-list").click()
    search_inp = page.get_by_test_id("search-input")
    search_inp.click()
    search_inp.type("jkc/")
    expect(page.get_by_test_id("create-issue-modal")).to_be_hidden()
    expect(search_inp).to_have_value("jkc/")
    search_inp.fill("")
    search_inp.evaluate("el => el.blur()")

    # `/` focuses search-input; `c` opens create modal (and verify [contenteditable] guard inside create editor)
    page.keyboard.press("/")
    assert page.evaluate("() => document.activeElement?.getAttribute('data-testid')") == "search-input"
    search_inp.evaluate("el => el.blur()")
    page.keyboard.press("c")
    expect(page.get_by_test_id("create-issue-modal")).to_be_visible()
    ce = page.locator("#create-desc-host [contenteditable='true']")
    ce.click()
    ce.type("jkc/")
    expect(page.get_by_test_id("command-palette-modal")).to_be_hidden()
    page.get_by_test_id("btn-create-cancel").click()

    # Cmd/Ctrl+K Command Palette
    page.keyboard.press("Control+k")
    expect(page.get_by_test_id("command-palette-modal")).to_be_visible()
    page.get_by_test_id("command-palette-input").fill(f"#{i2['number']}")
    page.get_by_test_id("command-palette-item-0").click()
    expect(page.get_by_test_id("command-palette-modal")).to_be_hidden()
    expect(page.get_by_test_id("detail-number")).to_have_text(f"#{i2['number']}")

    page.keyboard.press("Control+k")
    expect(page.get_by_test_id("command-palette-modal")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_test_id("command-palette-modal")).to_be_hidden()

    # URL Hash Permalinks (#/board, #/stats, #/issues/<N>)
    page.goto(f"{ui_env.base_url}/#/board", wait_until="networkidle")
    expect(page.get_by_test_id("kanban-board-view")).to_be_visible()
    page.goto(f"{ui_env.base_url}/#/stats", wait_until="networkidle")
    expect(page.get_by_test_id("stats-view")).to_be_visible()
    page.goto(f"{ui_env.base_url}/#/issues/{i2['number']}", wait_until="networkidle")
    expect(page.get_by_test_id("detail-number")).to_have_text(f"#{i2['number']}")

    # Features modal preserves 20 feature cards + renders MCP tools panel
    page.get_by_test_id("nav-features").click()
    expect(page.get_by_test_id("features-view")).to_be_visible()
    expect(page.locator('[data-testid^="feature-item-"]')).to_have_count(20)
    expect(page.get_by_test_id("features-mcp-panel")).to_be_visible()
    cli_tools = cli.run_json("mcp", "--manifest")["tools"]
    expect(page.locator('[data-testid^="mcp-tool-item-"]')).to_have_count(len(cli_tools))
    for tool in cli_tools:
        expect(page.get_by_test_id(f"mcp-tool-item-{tool['name']}")).to_be_visible()
    page.get_by_test_id("btn-close-features").click()

    # Live SSE auto-refresh: CLI creates ticket & adds [SYNC-POINT] while browser observes without manual reload
    page.get_by_test_id("nav-issues").click()
    expect(page.get_by_test_id("live-sync-status")).to_have_attribute("data-state", "connected", timeout=5000)
    live_iss = cli.run_json("create", "--summary", "SSE Streamed Ticket", "--description", "<p>Live update</p>")
    expect(page.get_by_test_id(f"issue-summary-{live_iss['number']}")).to_have_text("SSE Streamed Ticket", timeout=6000)

    page.get_by_test_id(f"issue-summary-{live_iss['number']}").click()
    expect(page.get_by_test_id("detail-sync-point-banner")).to_be_hidden()
    cli.run_json("comment", "sync", str(live_iss["number"]), "--body", "Current state: SSE handoff")
    expect(page.get_by_test_id("detail-sync-point-banner")).to_be_visible(timeout=6000)
    expect(page.get_by_test_id("detail-sync-point-body")).to_contain_text("SSE handoff")


def test_ui_git_sync_against_temp_git_repo_e2e(tmp_path: Path, browser_instance: Browser) -> None:
    repo_dir = tmp_path / "ui_git_repo"
    repo_dir.mkdir()
    subprocess.run(["git", "init"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "UI Tester"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "ui@example.com"], cwd=str(repo_dir), check=True, capture_output=True)

    data_dir = tmp_path / "ui_git_store"
    cli = CLIRunner(data_dir)
    cli.run_json("--init")
    iss = cli.run_json("create", "--summary", "Git Sync UI Target", "--description", "<p>Link commit from UI</p>")

    (repo_dir / "feature.py").write_text("VALUE = 42\n", encoding="utf-8")
    subprocess.run(["git", "add", "feature.py"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "commit.gpgsign=false", "commit", "-m", f"Fixes #{iss['number']}: implement feature"],
        cwd=str(repo_dir),
        check=True,
        capture_output=True,
    )
    head_sha = subprocess.run(
        ["git", "rev-parse", "--short=7", "HEAD"], cwd=str(repo_dir), check=True, capture_output=True, text=True
    ).stdout.strip()

    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["ITRACK_DATA_DIR"] = str(data_dir)
    proc = subprocess.Popen(
        [PYTHON_BIN, "-B", str(SERVER_ENTRY), "--host", "127.0.0.1", "--port", str(port), "--data-dir", str(data_dir)],
        cwd=str(repo_dir),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    context: BrowserContext | None = None
    page_errors: list[str] = []
    server_5xx: list[str] = []
    try:
        _wait_health(base_url, proc)
        context = browser_instance.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.on("pageerror", lambda exc: page_errors.append(str(exc)))
        page.on(
            "response",
            lambda r: server_5xx.append(f"{r.status} {r.url}") if r.status >= 500 else None,
        )
        page.on("dialog", lambda d: (page_errors.append(d.message), d.dismiss()))
        page.goto(base_url, wait_until="networkidle")

        page.get_by_test_id(f"issue-summary-{iss['number']}").click()
        expect(page.locator('[data-testid^="commit-item-"]')).to_have_count(0)
        page.get_by_test_id("btn-git-sync").click()
        expect(page.locator('[data-testid^="commit-item-"]')).to_have_count(1, timeout=5000)
        expect(page.get_by_test_id("commits-list")).to_contain_text(head_sha)
        expect(page.get_by_test_id("commits-list")).to_contain_text("implement feature")

        cli_commits = cli.run_json("commit", "list", str(iss["number"]))["commits"]
        assert len(cli_commits) == 1
        assert cli_commits[0]["short_sha"] == head_sha
        assert cli_commits[0]["link_kind"] == "fixes"

        # Git post-commit hook status, install & remove from Web UI with CLI parity
        expect(page.get_by_test_id("git-hook-status")).to_have_text("Git hook: not installed", timeout=5000)
        expect(page.get_by_test_id("btn-git-hook-toggle")).to_have_text("Install Git Hook")
        page.get_by_test_id("btn-git-hook-toggle").click()
        expect(page.get_by_test_id("git-hook-status")).to_have_text("Git hook: installed", timeout=5000)
        expect(page.get_by_test_id("btn-git-hook-toggle")).to_have_text("Remove Git Hook")
        hook_cli_installed = cli.run_json("git-hook", "status", "--repo", str(repo_dir))
        assert hook_cli_installed["installed"] is True

        page.get_by_test_id("btn-git-hook-toggle").click()
        expect(page.get_by_test_id("git-hook-status")).to_have_text("Git hook: not installed", timeout=5000)
        hook_cli_removed = cli.run_json("git-hook", "status", "--repo", str(repo_dir))
        assert hook_cli_removed["installed"] is False

        assert not page_errors
        assert not server_5xx
    finally:
        if context is not None:
            context.close()
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)


def test_agile_types_saved_view_edit_comment_append_and_status_e2e(
    ui_env: LiveUIEnv,
) -> None:
    """Verify epic/story/subtask UI+CLI parity, Saved View editing, comment append, and comment status transitions."""
    page = ui_env.page
    page.goto(ui_env.base_url, wait_until="networkidle")

    # 1. Create an Epic in Web UI
    page.get_by_test_id("btn-new-issue").click()
    page.get_by_test_id("create-summary-input").fill("Checkout Modernization Epic")
    page.get_by_test_id("create-type-select").select_option("epic")
    page.get_by_test_id("create-desc-editor").fill("End-to-end checkout overhaul")
    page.get_by_test_id("btn-create-submit").click()
    expect(page.get_by_test_id("detail-type")).to_have_text("epic", timeout=5000)

    # 2. Add a Story sub-issue via subissue-type-select, open it, and add a Subtask under it
    page.get_by_test_id("subissue-type-select").select_option("story")
    page.get_by_test_id("subissue-summary-input").fill("One-click card payment story")
    page.get_by_test_id("subissue-desc-input").fill("Allow saved cards at checkout")
    page.get_by_test_id("btn-add-subissue").click()
    expect(page.get_by_test_id("subissues-progress")).to_have_text("0/1", timeout=5000)
    assert ui_env.cli.run_json("show", "2")["issue_type"] == "story"

    page.get_by_test_id("subissue-link-2").click()
    expect(page.get_by_test_id("detail-type")).to_have_text("story", timeout=5000)
    page.get_by_test_id("subissue-type-select").select_option("subtask")
    page.get_by_test_id("subissue-summary-input").fill("Validate CVV input subtask")
    page.get_by_test_id("subissue-desc-input").fill("Enforce 3-4 digit CVV validation")
    page.get_by_test_id("btn-add-subissue").click()
    expect(page.get_by_test_id("subissues-progress")).to_have_text("0/1", timeout=5000)
    assert ui_env.cli.run_json("show", "3")["issue_type"] == "subtask"

    # 3. Post a rich-text comment WITH status transition to in_progress
    page.get_by_test_id("new-comment-editor").fill("Started implementing card payment flow.")
    page.get_by_test_id("comment-status-select").select_option("in_progress")
    page.get_by_test_id("btn-add-comment").click()
    expect(page.get_by_test_id("detail-status")).to_have_text("in_progress", timeout=5000)
    expect(page.get_by_test_id("comment-body-1")).to_contain_text("Started implementing card payment flow.")

    # 4. Append to comment #1 with [SYNC-POINT] and transition status to resolved
    page.get_by_test_id("btn-append-comment-1").click()
    expect(page.get_by_test_id("append-comment-box-1")).to_be_visible()
    page.get_by_test_id("append-comment-1-editor").fill("Verification logs attached; ready for review.")
    page.get_by_test_id("append-comment-sync-checkbox-1").check()
    page.get_by_test_id("append-comment-status-select-1").select_option("resolved")
    page.get_by_test_id("btn-submit-append-comment-1").click()
    expect(page.get_by_test_id("detail-status")).to_have_text("resolved", timeout=5000)
    expect(page.get_by_test_id("comment-body-1")).to_contain_text("Started implementing card payment flow.")
    expect(page.get_by_test_id("comment-body-1")).to_contain_text("Verification logs attached; ready for review.")
    expect(page.get_by_test_id("comment-sync-badge-1")).to_be_visible()

    # 5. Edit comment #1 and transition status to in_review -> on_hold -> canceled -> in_progress
    page.get_by_test_id("btn-edit-comment-1").click()
    page.get_by_test_id("edit-comment-status-select-1").select_option("in_review")
    page.get_by_test_id("btn-save-comment-1").click()
    expect(page.get_by_test_id("detail-status")).to_have_text("in_review", timeout=5000)
    expect(page.get_by_test_id("detail-closed-at")).to_have_text("-")

    page.get_by_test_id("detail-status-select").select_option("on_hold")
    expect(page.get_by_test_id("detail-status")).to_have_text("on_hold", timeout=5000)
    expect(page.get_by_test_id("detail-closed-at")).to_have_text("-")

    page.get_by_test_id("detail-status-select").select_option("canceled")
    expect(page.get_by_test_id("detail-status")).to_have_text("canceled", timeout=5000)
    assert page.get_by_test_id("detail-closed-at").inner_text().strip() != "-"

    page.get_by_test_id("detail-status-select").select_option("in_progress")
    expect(page.get_by_test_id("detail-status")).to_have_text("in_progress", timeout=5000)
    expect(page.get_by_test_id("detail-closed-at")).to_have_text("-")
    assert ui_env.cli.run_json("show", "2")["status"] == "in_progress"

    # 6. Filter by epic & create + edit a Saved View via Web UI, then verify via CLI
    page.get_by_test_id("btn-back-to-list").click()
    page.get_by_test_id("filter-type").select_option("epic")
    expect(page.locator("#issue-table-body tr")).to_have_count(1, timeout=5000)

    page.get_by_test_id("btn-save-current-view").click()
    page.get_by_test_id("save-view-name-input").fill("all-epics")
    page.get_by_test_id("save-view-desc-input").fill("Initial epics view")
    page.get_by_test_id("btn-save-view-submit").click()
    expect(page.get_by_test_id("saved-view-chip-all-epics")).to_be_visible(timeout=5000)

    # Edit saved view metadata & rename via edit button on chip
    page.get_by_test_id("btn-edit-saved-view-all-epics").click()
    expect(page.get_by_test_id("save-view-modal")).to_be_visible()
    page.get_by_test_id("save-view-name-input").fill("roadmap-epics")
    page.get_by_test_id("save-view-desc-input").fill("Renamed epics view")
    page.get_by_test_id("btn-save-view-submit").click()
    expect(page.get_by_test_id("saved-view-chip-roadmap-epics")).to_be_visible(timeout=5000)
    expect(page.get_by_test_id("saved-view-chip-all-epics")).to_have_count(0)

    cli_view = ui_env.cli.run_json("view", "show", "roadmap-epics")
    assert cli_view["name"] == "roadmap-epics"
    assert cli_view["description"] == "Renamed epics view"
    assert cli_view["filters"] == {"issue_type": "epic"}
    cli_run = ui_env.cli.run_json("view", "run", "roadmap-epics")
    assert [i["number"] for i in cli_run["results"]["items"]] == [1]


@pytest.mark.e2e
def test_paginated_comments_and_unique_comment_ids_cli_ui_parity_e2e(ui_env: LiveUIEnv) -> None:
    """Verify workspace-wide & per-issue paginated comments and globally unique C-<ID> lookup/jump in Web UI <-> CLI."""
    page = ui_env.page
    cli = ui_env.cli

    cli.run_json("create", "--summary", "Comment Thread Alpha", "--description", "Primary thread", "--status", "in_progress")
    cli.run_json("create", "--summary", "Comment Thread Beta", "--description", "Secondary thread", "--status", "blocked")

    cids_1: list[int] = []
    for idx in range(1, 13):
        c = cli.run_json("comment", "add", "1", "--author", "alice" if idx % 2 else "bob", "--body", f"Alpha note {idx}")
        cids_1.append(c["id"])
    c_beta = cli.run_json("comment", "add", "2", "--author", "carol", "--body", "Beta milestone note")

    page.goto(ui_env.base_url)
    expect(page.get_by_test_id("nav-comments")).to_be_visible(timeout=5000)

    # 1. Open top-level All Comments tab (#/comments) and paginate (per_page=5)
    page.get_by_test_id("nav-comments").click()
    expect(page.get_by_test_id("comments-view")).to_be_visible(timeout=5000)
    expect(page.get_by_test_id("comments-all-page-info")).to_contain_text("13 comments total", timeout=5000)

    page.get_by_test_id("comments-all-per-page").select_option("5")
    expect(page.get_by_test_id("comments-all-page-info")).to_contain_text("Page 1 of 3", timeout=5000)
    # Newest comment (Beta) appears first with unique C-<ID> badge and issue status badge
    expect(page.get_by_test_id(f"all-comment-uid-{c_beta['id']}")).to_have_text(f"C-{c_beta['id']}")
    expect(page.get_by_test_id(f"all-comment-issue-status-{c_beta['id']}")).to_have_text("blocked")

    # Verify page 1 matches CLI comment list --all --page 1 --per-page 5
    cli_all_p1 = cli.run_json("comment", "list", "--all", "--page", "1", "--per-page", "5")
    assert len(cli_all_p1["items"]) == 5
    for item in cli_all_p1["items"]:
        expect(page.get_by_test_id(f"all-comment-item-{item['id']}")).to_be_visible()

    # Navigate to Page 2 in All Comments
    page.get_by_test_id("btn-comments-all-next").click()
    expect(page.get_by_test_id("comments-all-page-info")).to_contain_text("Page 2 of 3", timeout=5000)

    # Direct Jump-to-Comment by unique C-<ID> (target comment #12 on issue #1 -> page 2 of issue #1!)
    target_cid = cids_1[11]
    target_uid = f"C-{target_cid}"
    page.get_by_test_id("comment-lookup-input").fill(target_uid)
    page.get_by_test_id("btn-comment-lookup").click()
    expect(page.get_by_test_id("issue-detail-view")).to_be_visible(timeout=5000)
    expect(page.get_by_test_id("detail-number")).to_have_text("#1")
    # Automatically landed on page 2 of issue #1's comments (12 total, 10 per page) and highlighted C-12!
    expect(page.get_by_test_id("issue-comments-page-info")).to_contain_text("Page 2 of 2", timeout=5000)
    expect(page.get_by_test_id(f"comment-uid-{target_cid}")).to_have_text(target_uid)
    expect(page.get_by_test_id(f"comment-item-{target_cid}")).to_have_class(re.compile(r"comment-highlight"))

    # Copy ID button updates feedback text
    page.get_by_test_id(f"btn-copy-comment-id-{target_cid}").click()
    expect(page.get_by_test_id(f"btn-copy-comment-id-{target_cid}")).to_have_text(f"Copied {target_uid}")

    # Per-issue comment pagination Prev -> Page 1, then switch per-page to 5 -> 3 pages
    page.get_by_test_id("btn-issue-comments-prev").click()
    expect(page.get_by_test_id("issue-comments-page-info")).to_contain_text("Page 1 of 2", timeout=5000)
    expect(page.get_by_test_id(f"comment-uid-{cids_1[0]}")).to_have_text(f"C-{cids_1[0]}")
    page.get_by_test_id("issue-comments-per-page").select_option("5")
    expect(page.get_by_test_id("issue-comments-page-info")).to_contain_text("Page 1 of 3", timeout=5000)

    # Header jump box supports jumping directly by unique C-<ID> across issues (jump to Beta's comment)
    beta_uid = f"C-{c_beta['id']}"
    page.get_by_test_id("issue-jump-input").fill(beta_uid)
    page.get_by_test_id("btn-issue-jump").click()
    expect(page.get_by_test_id("detail-number")).to_have_text("#2", timeout=5000)
    expect(page.get_by_test_id(f"comment-uid-{c_beta['id']}")).to_have_text(beta_uid)
    expect(page.get_by_test_id(f"comment-item-{c_beta['id']}")).to_have_class(re.compile(r"comment-highlight"))


@pytest.mark.e2e
def test_second_precision_timestamps_and_comment_traceability_cli_ui_parity_e2e(
    ui_env: LiveUIEnv, tmp_path: Path
) -> None:
    """Verify #8 (second-precision timestamps everywhere) & #10 (comment commit/release traceability) in Web UI <-> CLI."""
    page = ui_env.page
    cli = ui_env.cli
    ts_re = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} UTC")

    sha1 = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"
    sha2 = "fedcba9876543210fedcba9876543210fedcba98"

    cli.run_json("create", "--summary", "Traceable Feature", "--description", "Verify timestamps & traceability", "--checklist", "Check timestamps")
    cli.run_json("create", "--summary", "Linked Target", "--description", "Related issue")
    cli.run_json("check", "1", "1")
    cli.run_json("link", "add", "1", "blocks", "2")
    att_file = tmp_path / "proof.txt"
    att_file.write_text("proof artifact", encoding="utf-8")
    att = cli.run_json("attachment", "add", "1", str(att_file))
    cm = cli.run_json("commit", "link", "1", sha1, "--subject", "Initial implementation (Refs #1)")
    c1 = cli.run_json(
        "comment",
        "add",
        "1",
        "--author",
        "antigravity",
        "--body",
        "Milestone 1 complete and verified.",
        "--commit-sha",
        sha1,
        "--git-branch",
        "main",
        "--release-tag",
        "v1.5.0",
        "--release-status",
        "released",
        "--commit-url",
        f"https://github.com/ddastoor/itrack/commit/{sha1}",
        "--release-url",
        "https://github.com/ddastoor/itrack/releases/tag/v1.5.0",
    )

    page.goto(ui_env.base_url)
    # 1. Issues table shows second-precision UTC timestamp
    expect(page.get_by_test_id("issue-updated-1")).to_have_text(ts_re, timeout=5000)

    # 2. Issue detail shows second-precision timestamps across metadata, checklist, attachment, relationship, commit, comment, activity
    page.get_by_test_id("issue-number-1").click()
    expect(page.get_by_test_id("issue-detail-view")).to_be_visible(timeout=5000)
    expect(page.get_by_test_id("detail-created-at")).to_have_text(ts_re)
    expect(page.get_by_test_id("detail-updated-at")).to_have_text(ts_re)
    expect(page.get_by_test_id("checklist-ts-1")).to_contain_text(ts_re)
    expect(page.get_by_test_id(f"attachment-ts-{att['id']}")).to_have_text(ts_re)
    expect(page.get_by_test_id("relationship-ts-1")).to_have_text(ts_re)
    expect(page.get_by_test_id(f"commit-ts-{cm['id']}")).to_have_text(ts_re)
    expect(page.get_by_test_id(f"comment-created-at-{c1['id']}")).to_have_text(ts_re)
    expect(page.locator('[data-testid^="activity-ts-"]').first).to_have_text(ts_re)

    # 3. CLI-created comment traceability badge row renders in Issue Detail + Copy SHA works
    expect(page.get_by_test_id(f"comment-traceability-{c1['id']}")).to_be_visible()
    expect(page.get_by_test_id(f"comment-trace-sha-{c1['id']}")).to_have_text(sha1[:10])
    expect(page.get_by_test_id(f"comment-trace-branch-{c1['id']}")).to_have_text("branch: main")
    expect(page.get_by_test_id(f"comment-trace-tag-{c1['id']}")).to_have_text("v1.5.0")
    expect(page.get_by_test_id(f"comment-trace-status-{c1['id']}")).to_have_text("released")
    page.get_by_test_id(f"btn-copy-comment-sha-{c1['id']}").click()
    expect(page.get_by_test_id(f"btn-copy-comment-sha-{c1['id']}")).to_contain_text(sha1)

    # 4. Post a second chronological comment from Web UI with traceability inputs & verify CLI parity
    page.get_by_test_id("new-comment-editor").fill("Follow-up checkpoint posted from Web UI.")
    page.get_by_test_id("comment-commit-sha-input").fill(sha2)
    page.get_by_test_id("comment-git-branch-input").fill("release/1.5")
    page.get_by_test_id("comment-release-tag-input").fill("v1.5.0-rc1")
    page.get_by_test_id("comment-release-status-select").select_option("tagged")
    page.get_by_test_id("btn-add-comment").click()

    expect(page.get_by_test_id("comment-traceability-2")).to_be_visible(timeout=5000)
    expect(page.get_by_test_id("comment-trace-sha-2")).to_have_text(sha2[:10])
    expect(page.get_by_test_id("comment-trace-status-2")).to_have_text("tagged")

    cli_c2 = cli.run_json("comment", "show", "C-2")
    assert cli_c2["commit_sha"] == sha2
    assert cli_c2["git_branch"] == "release/1.5"
    assert cli_c2["release_tag"] == "v1.5.0-rc1"
    assert cli_c2["release_status"] == "tagged"

    # 5. All Comments tab shows both traceability badge rows and second-precision timestamps
    page.get_by_test_id("nav-comments").click()
    expect(page.get_by_test_id("comments-view")).to_be_visible(timeout=5000)
    expect(page.get_by_test_id("all-comment-created-at-2")).to_have_text(ts_re)
    expect(page.get_by_test_id("all-comment-traceability-2")).to_be_visible()
    expect(page.get_by_test_id("all-comment-trace-status-1")).to_have_text("released")
    expect(page.get_by_test_id("all-comment-trace-status-2")).to_have_text("tagged")
