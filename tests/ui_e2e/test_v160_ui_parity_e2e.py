"""Playwright E2E tests for v1.6.0 Web UI parity: Image Lightbox (#13), Resume view (#14), and Repo Onboarding panel (#12)."""

from __future__ import annotations

from pathlib import Path
import re

from playwright.sync_api import expect

from tests.ui_e2e.conftest import LiveUIEnv, make_png_bytes


def test_v160_lightbox_resume_view_and_onboard_panel_e2e(
    ui_env: LiveUIEnv,
    tmp_path: Path,
) -> None:
    page = ui_env.page
    img_path = tmp_path / "e2e_shot.png"
    img_path.write_bytes(make_png_bytes(4, 4))

    # Seed issues & embedded images + [SYNC-POINT] via CLI to verify true CLI -> Web UI parity
    r1 = ui_env.cli.run(
        "create",
        "--summary",
        "Visual regression ticket",
        "--description",
        "Check embedded screenshot below",
        "--image",
        str(img_path),
        "--image-alt",
        "Desc screenshot",
        "--status",
        "in_progress",
        "--priority",
        "high",
        "--json",
    )
    assert r1.returncode == 0

    r_cmt = ui_env.cli.run(
        "comment",
        "sync",
        "1",
        "--body",
        "Paused mid-refactor; Next: finish lightbox wiring.",
        "--image",
        str(img_path),
        "--image-alt",
        "Sync screenshot",
        "--commit-sha",
        "b" * 40,
        "--git-branch",
        "main",
        "--release-status",
        "pushed",
        "--json",
    )
    assert r_cmt.returncode == 0

    page.goto(ui_env.base_url, wait_until="networkidle")

    # 1. Verify Resume / [SYNC-POINT] view (#14)
    page.get_by_test_id("nav-resume").click()
    expect(page.get_by_test_id("resume-view")).to_be_visible()
    expect(page.get_by_test_id("resume-item-1")).to_be_visible()
    expect(page.get_by_test_id("resume-comment-uid-1")).to_contain_text("C-1")
    expect(page.get_by_test_id("resume-sync-body-1")).to_contain_text("finish lightbox wiring")

    # 2. Verify click-to-zoom Image Lightbox modal from Resume view (#13)
    page.locator('[data-testid="resume-sync-body-1"] img').first.click()
    expect(page.get_by_test_id("image-lightbox-modal")).to_be_visible()
    expect(page.get_by_test_id("lightbox-caption")).to_contain_text("Sync screenshot")
    expect(page.get_by_test_id("lightbox-open-tab")).to_have_attribute("href", re.compile(r"/api/assets/"))
    page.keyboard.press("Escape")
    expect(page.get_by_test_id("image-lightbox-modal")).to_be_hidden()

    # 3. Jump from Resume view directly to C-1 inside Issue Detail and test Lightbox on description image
    page.get_by_test_id("btn-resume-jump-comment-1").click()
    expect(page.get_by_test_id("issue-detail-view")).to_be_visible()
    expect(page.get_by_test_id("comment-item-1")).to_be_visible()
    page.locator('[data-testid="detail-description"] img').first.click()
    expect(page.get_by_test_id("image-lightbox-modal")).to_be_visible()
    expect(page.get_by_test_id("lightbox-caption")).to_contain_text("Desc screenshot")
    page.get_by_test_id("btn-close-lightbox").click()
    expect(page.get_by_test_id("image-lightbox-modal")).to_be_hidden()

    # 4. Verify Web UI comment composer custom GitLab commit/release URL inputs (#16)
    page.get_by_test_id("comment-commit-sha-input").fill("d" * 40)
    page.get_by_test_id("comment-git-branch-input").fill("release/2.0")
    page.get_by_test_id("comment-release-tag-input").fill("v2.0.0")
    page.get_by_test_id("comment-release-status-select").select_option("released")
    page.get_by_test_id("comment-commit-url-input").fill("https://gitlab.example.com/acme/app/-/commit/" + "d" * 40)
    page.get_by_test_id("comment-release-url-input").fill("https://gitlab.example.com/acme/app/-/releases/v2.0.0")
    page.locator('#new-comment-host [contenteditable="true"]').fill("Released v2.0.0 on GitLab.")
    page.get_by_test_id("btn-add-comment").click()
    expect(page.get_by_test_id("comment-trace-tag-2")).to_have_attribute(
        "href", "https://gitlab.example.com/acme/app/-/releases/v2.0.0"
    )
    expect(page.get_by_test_id("comment-trace-sha-2")).to_have_attribute(
        "href", "https://gitlab.example.com/acme/app/-/commit/" + "d" * 40
    )

    # 5. Verify Two-Mode Repo Onboarding panel inside Features / Help modal (#12 & #18)
    page.get_by_test_id("nav-features").click()
    expect(page.get_by_test_id("features-view")).to_be_visible()
    expect(page.get_by_test_id("features-onboard-panel")).to_be_visible()
    expect(page.get_by_test_id("onboard-mode-badge")).to_contain_text("Mode:")
    for fname in ("AGENTS.md", "CLAUDE.md", ".github/copilot-instructions.md", "GEMINI.md"):
        expect(page.get_by_test_id("onboard-status-summary")).to_contain_text(fname)
    expect(page.get_by_test_id("onboard-snippet-preview")).to_contain_text("BEGIN ITRACK CONTINUATION INSTRUCTIONS")
    page.get_by_test_id("btn-close-features").click()

    assert ui_env.page_errors == []
    assert ui_env.server_5xx_errors == []
