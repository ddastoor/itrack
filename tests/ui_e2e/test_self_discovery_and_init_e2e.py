"""Playwright Chromium E2E test for self-discovery ladder, default `itrack-issues` `--init`, and UI parity."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest
from playwright.sync_api import Browser, BrowserContext, expect

REPO_ROOT = Path(__file__).resolve().parents[2]
ITRACK_CLI = REPO_ROOT / "itrack.py"
PYTHON_BIN = sys.executable


def _run_in_cwd(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("ITRACK_DATA_DIR", None)
    return subprocess.run(
        [PYTHON_BIN, "-B", str(ITRACK_CLI), *args],
        cwd=str(cwd),
        env=env,
        text=True,
        capture_output=True,
        timeout=30,
    )


def test_discovery_driven_init_headless_cli_and_ui_features_provenance_e2e(
    tmp_path: Path, browser_instance: Browser
) -> None:
    cwd = tmp_path / "e2e_discovery_repo"
    cwd.mkdir()
    ws_dir = cwd / "itrack-issues"

    attach_file = tmp_path / "diagnostic.txt"
    attach_file.write_text("Diagnostic log line 1\n", encoding="utf-8")

    context: BrowserContext | None = None
    try:
        # 1. Walk the full discovery ladder in an isolated workspace cwd
        zero = _run_in_cwd(cwd)
        assert zero.returncode == 0
        assert zero.stdout == "Run:\n    itrack.py --help\n"
        assert "init" not in zero.stdout.lower() and "--init" not in zero.stdout
        assert not ws_dir.exists()

        hlp = _run_in_cwd(cwd, "--help")
        assert hlp.returncode == 0
        assert hlp.stdout == (
            "Run\n"
            "    - itrack.py --options      ;; if you are a human\n"
            "    - itrack.py --self-learn   ;; if you are an agent.\n"
        )
        assert "init" not in hlp.stdout.lower() and "--init" not in hlp.stdout
        assert not ws_dir.exists()

        opts = _run_in_cwd(cwd, "--options", "--json")
        assert opts.returncode == 0
        assert json.loads(opts.stdout)["ok"] is True
        assert "itrack.py --init [--data-dir <PATH>] [--json]" in opts.stdout
        assert "itrack.py init" not in opts.stdout

        self_learn = _run_in_cwd(cwd, "--self-learn", "--json")
        assert self_learn.returncode == 0
        sl_data = json.loads(self_learn.stdout)
        assert sl_data["ok"] is True
        assert "itrack.py --init" in sl_data["prompt"]
        assert "itrack.py init" not in sl_data["prompt"]
        assert not ws_dir.exists()

        # Positional `itrack.py init` is rejected with exit 1 without creating `./itrack-issues`
        bad_init = _run_in_cwd(cwd, "init", "--json")
        assert bad_init.returncode == 1
        bad_init_data = json.loads(bad_init.stdout)
        assert bad_init_data["ok"] is False
        assert bad_init_data["error"] == "usage_error"
        assert not ws_dir.exists()

        # 2. Initialize default `./itrack-issues` workspace via `itrack.py --init --json`
        init_proc = _run_in_cwd(cwd, "--init", "--json")
        assert init_proc.returncode == 0, f"STDOUT={init_proc.stdout}\nSTDERR={init_proc.stderr}"
        init_info = json.loads(init_proc.stdout)
        assert init_info["ok"] is True
        assert init_info["verified"] is True
        assert Path(init_info["data_dir"]).resolve() == ws_dir.resolve()
        assert (ws_dir / ".itrack-marker.json").is_file()
        assert (ws_dir / "itrack.db").is_file()
        workspace_id = init_info["workspace_id"]

        # 3. Execute headless CLI commands against default `./itrack-issues`
        c_proc = _run_in_cwd(
            cwd,
            "--actor",
            "cli-agent",
            "create",
            "--summary",
            "E2E discovery seeded issue",
            "--description",
            "<p>Created headlessly after <strong>init</strong>.</p>",
            "--priority",
            "high",
            "--attach",
            str(attach_file),
            "--json",
        )
        assert c_proc.returncode == 0
        assert json.loads(c_proc.stdout)["number"] == 1

        cmt_proc = _run_in_cwd(
            cwd,
            "--actor",
            "cli-agent",
            "comment",
            "add",
            "1",
            "--body",
            "<p>Verified via CLI before UI handoff.</p>",
            "--json",
        )
        assert cmt_proc.returncode == 0

        # 4. Start background server for human Web UI from cwd
        srv_proc = _run_in_cwd(cwd, "server", "start", "--host", "127.0.0.1", "--port", "0", "--json")
        assert srv_proc.returncode == 0, f"STDOUT={srv_proc.stdout}\nSTDERR={srv_proc.stderr}"
        srv_info = json.loads(srv_proc.stdout)
        assert srv_info["running"] is True
        assert srv_info["healthy"] is True
        base_url = srv_info["url"]

        # 5. Inspect live Web UI in Playwright Chromium
        context = browser_instance.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page_errors: list[str] = []
        server_5xx: list[str] = []
        page.on("pageerror", lambda exc: page_errors.append(str(exc)))
        page.on(
            "response",
            lambda resp: server_5xx.append(f"{resp.status} {resp.request.method} {resp.url}")
            if resp.status >= 500
            else None,
        )

        def _reject_dialog(dialog: Any) -> None:
            page_errors.append(f"Unexpected native dialog ({dialog.type}): {dialog.message}")
            dialog.dismiss()

        page.on("dialog", _reject_dialog)
        page.goto(base_url, wait_until="networkidle")

        expect(page.get_by_test_id("issue-row-1")).to_be_visible()
        expect(page.get_by_test_id("issue-row-1")).to_contain_text("E2E discovery seeded issue")

        # Open Features / Help modal and verify workspace provenance banner + 20 feature cards
        page.get_by_test_id("nav-features").click()
        expect(page.get_by_test_id("features-view")).to_be_visible()
        ws_banner = page.get_by_test_id("features-workspace-info")
        expect(ws_banner).to_be_visible()
        expect(ws_banner).to_contain_text(str(ws_dir.resolve()))
        expect(ws_banner).to_contain_text(workspace_id)
        expect(ws_banner).to_contain_text("Verified (itrack)")
        expect(ws_banner).to_contain_text("--options")
        expect(ws_banner).to_contain_text("--self-learn")

        expect(page.locator('[data-testid^="feature-item-"]')).to_have_count(20)
        expect(page.get_by_test_id("feature-item-cli-self-discovery-ladder")).to_be_visible()
        ws_feat_card = page.get_by_test_id("feature-item-workspace-init-provenance")
        expect(ws_feat_card).to_be_visible()
        expect(ws_feat_card).to_contain_text("itrack.py --init [--data-dir <PATH>] [--json]")
        assert "itrack.py init" not in (ws_feat_card.text_content() or "")
        assert "itrack.py init" not in (ws_banner.text_content() or "")
        page.get_by_test_id("btn-close-features").click()
        expect(page.get_by_test_id("features-view")).to_be_hidden()

        # Create issue #2 via UI and confirm CLI in cwd reads it immediately from ./itrack-issues
        page.get_by_test_id("btn-new-issue").click()
        expect(page.get_by_test_id("create-issue-modal")).to_be_visible()
        page.get_by_test_id("create-summary-input").fill("UI created in initialized itrack-issues")
        html_input = page.get_by_test_id("create-desc-html-input")
        if not html_input.is_visible():
            page.get_by_test_id("create-desc-btn-source").click()
            expect(html_input).to_be_visible()
        html_input.fill("<p>Created via Web UI in default itrack-issues.</p>")
        page.get_by_test_id("btn-create-submit").click()
        expect(page.get_by_test_id("create-issue-modal")).to_be_hidden()
        expect(page.get_by_test_id("issue-detail-view")).to_be_visible()

        cli_show_2 = _run_in_cwd(cwd, "show", "2", "--json")
        assert cli_show_2.returncode == 0
        assert json.loads(cli_show_2.stdout)["summary"] == "UI created in initialized itrack-issues"

        assert not page_errors, f"Unexpected page errors: {page_errors}"
        assert not server_5xx, f"Unexpected HTTP 5xx errors: {server_5xx}"

        # 6. Cleanly stop background server
        stop_proc = _run_in_cwd(cwd, "server", "stop", "--json")
        assert stop_proc.returncode == 0
        assert json.loads(stop_proc.stdout)["stopped"] is True

        with pytest.raises(httpx.HTTPError):
            with httpx.Client(trust_env=False, timeout=0.5) as client:
                client.get(f"{base_url}/api/health")
    finally:
        if context is not None:
            context.close()
        _run_in_cwd(cwd, "server", "stop", "--force", "--json")
