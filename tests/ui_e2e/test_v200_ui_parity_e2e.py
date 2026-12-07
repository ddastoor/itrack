"""Playwright Web UI E2E parity tests for all iTrack v2.0.0 features:
- Ops tab (#/ops): Repo Captain's Log, Health Doctor, JSONL Ledger, GC, Templates, Changelog, Remote Link
- Issue Detail: File Scopes, Heartbeat, Review Gate, Verification Ledger, Close Gates, Compact Context modal,
  Comment Tags + Tag Filter, and Interactive Before/After Comparison Slider inside Image Lightbox
- Create Modal: Templates dropdown + live Duplicate/Similar warning banner
- Resume View: Pinned Singleton 'repo' Captain's Log card & alerts
"""

from __future__ import annotations

from pathlib import Path

from playwright.sync_api import expect

from tests.ui_e2e.conftest import LiveUIEnv, make_png_bytes


class TestV200WebUIParityE2E:
    """Verify full interactive browser parity for all v2.0.0 Agentic Superpowers."""

    def test_ops_tab_repo_log_doctor_ledger_gc_templates_changelog_and_remote_e2e(
        self, ui_env: LiveUIEnv
    ) -> None:
        page = ui_env.page
        cli = ui_env.cli
        console_errors: list[str] = []
        page_errors: list[str] = []
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        cli.run_json("create", "--summary", "Shipped OAuth PKCE flow", "--description", "Completed OAuth2 PKCE.", "--type", "feature")
        cli.run_json("close", "1")

        page.goto(ui_env.base_url, wait_until="networkidle")
        page.get_by_test_id("nav-ops").click()
        expect(page.get_by_test_id("ops-view")).to_be_visible()

        # 1. Seed built-in templates & create a custom template
        page.get_by_test_id("btn-ops-template-seed").click()
        expect(page.get_by_test_id("ops-templates-count")).to_have_text("4")
        page.get_by_test_id("ops-template-name-input").fill("ui-e2e-tpl")
        page.get_by_test_id("ops-template-desc-input").fill("Custom UI template")
        page.get_by_test_id("btn-ops-template-create").click()
        expect(page.get_by_test_id("ops-template-item-ui-e2e-tpl")).to_be_visible()

        # 2. Sync JSONL ledger & run GC dry-run + Doctor audit
        page.get_by_test_id("btn-ops-ledger-sync").click()
        expect(page.get_by_test_id("ops-ledger-badge")).to_have_text("in-sync")
        page.get_by_test_id("btn-ops-gc-dry").click()
        expect(page.get_by_test_id("ops-gc-status")).to_contain_text("Dry-run")
        page.get_by_test_id("btn-ops-doctor-run").click()
        expect(page.get_by_test_id("ops-doctor-checks")).to_contain_text("sqlite_integrity")

        # 3. Generate release changelog
        page.get_by_test_id("btn-ops-changelog-gen").click()
        expect(page.get_by_test_id("ops-changelog-output")).to_be_visible()
        expect(page.get_by_test_id("ops-changelog-output")).to_contain_text("Shipped OAuth PKCE flow")

        # 4. Link remote issue via Ops tab
        page.get_by_test_id("ops-remote-issue-input").fill("#1")
        page.get_by_test_id("ops-remote-repo-input").fill("ddastoor/demo-ui")
        page.get_by_test_id("ops-remote-num-input").fill("42")
        page.get_by_test_id("btn-ops-remote-link").click()
        expect(page.get_by_test_id("ops-remote-count")).to_contain_text("1 linked")

        # 5. Ensure & open singleton 'repo' Captain's Log (and verify close/delete disabled)
        page.get_by_test_id("btn-ops-repo-ensure").click()
        expect(page.get_by_test_id("issue-detail-view")).to_be_visible()
        expect(page.get_by_test_id("detail-type")).to_have_text("repo")
        expect(page.get_by_test_id("btn-close-issue")).to_be_disabled()
        expect(page.get_by_test_id("btn-delete-issue")).to_be_disabled()

        # 6. Resume tab displays pinned Singleton Repo Log card
        page.get_by_test_id("nav-resume").click()
        expect(page.get_by_test_id("resume-repo-card")).to_be_visible()

        assert console_errors == [], f"Console errors: {console_errors}"
        assert page_errors == [], f"Page errors: {page_errors}"

    def test_detail_scopes_review_verify_compact_tags_duplicates_and_before_after_slider_e2e(
        self, ui_env: LiveUIEnv, tmp_path: Path
    ) -> None:
        page = ui_env.page
        cli = ui_env.cli
        console_errors: list[str] = []
        page_errors: list[str] = []
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        cli.run_json("template", "seed")
        cli.run_json("create", "--summary", "Refactor checkout cart totals", "--description", "Existing cart ticket.")

        # 1. Create modal live duplicate warning strip + template selection
        page.goto(ui_env.base_url, wait_until="networkidle")
        page.get_by_test_id("btn-new-issue").click()
        expect(page.get_by_test_id("create-issue-modal")).to_be_visible()
        page.get_by_test_id("create-summary-input").fill("Refactor checkout cart totals")
        expect(page.get_by_test_id("create-similar-banner")).to_be_visible()
        expect(page.get_by_test_id("create-similar-banner")).to_contain_text("#1")
        page.get_by_test_id("btn-create-cancel").click()

        # 2. Seed issue #2 with Before/After images via CLI so we can test the Lightbox Comparison Slider
        before_png = tmp_path / "before_nav.png"
        after_png = tmp_path / "after_nav.png"
        before_png.write_bytes(make_png_bytes(16, 16, (220, 38, 38)))
        after_png.write_bytes(make_png_bytes(16, 16, (22, 163, 74)))
        cli.run_json(
            "create",
            "--summary", "Polish header navigation bar",
            "--description", "Updated navbar contrast.",
            "--image", str(before_png), "--image-alt", "Before Navbar",
            "--image", str(after_png), "--image-alt", "After Navbar",
        )

        page.goto(f"{ui_env.base_url}/#/issues/2", wait_until="networkidle")
        expect(page.get_by_test_id("detail-summary")).to_have_text("Polish header navigation bar")

        # 3. Save file scopes
        page.get_by_test_id("detail-scopes-input").fill("src/nav/**, tests/nav/**")
        page.get_by_test_id("btn-save-scopes").click()
        expect(page.get_by_test_id("detail-scopes-list")).to_contain_text("src/nav/**")

        # 4. Record verification run & approve review gate
        page.get_by_test_id("verify-cmd-input").fill("pytest tests/nav -q")
        page.get_by_test_id("verify-exit-input").fill("0")
        page.get_by_test_id("verify-excerpt-input").fill("12 passed")
        page.get_by_test_id("btn-record-verification").click()
        expect(page.get_by_test_id("verifications-list")).to_contain_text("pytest tests/nav -q")

        page.get_by_test_id("review-note-input").fill("Looks sharp!")
        page.get_by_test_id("btn-review-approve").click()
        expect(page.get_by_test_id("review-gate-badge")).to_have_text("approved")

        # 5. Post a tagged comment & filter by tag
        page.get_by_test_id("comment-tag-cb-decision").check()
        page.get_by_test_id("new-comment-editor").fill("Adopted WCAG AA tokens for navbar.")
        page.get_by_test_id("btn-add-comment").click()
        expect(page.get_by_test_id("comments-list")).to_contain_text("#decision")

        page.get_by_test_id("issue-comments-tag-filter").select_option("decision")
        expect(page.get_by_test_id("comments-list")).to_contain_text("Adopted WCAG AA tokens")

        # 6. Open Compact Context modal
        page.get_by_test_id("btn-compact-context").click()
        expect(page.get_by_test_id("compact-context-modal")).to_be_visible()
        expect(page.get_by_test_id("compact-context-body")).to_contain_text("Polish header navigation bar")
        page.get_by_test_id("btn-close-compact-context").click()
        expect(page.get_by_test_id("compact-context-modal")).to_be_hidden()

        # 7. Open Before/After Visual Comparison Slider in Image Lightbox & scrub slider + toggle Side-by-Side
        expect(page.get_by_test_id("detail-before-after-bar")).to_be_visible()
        page.get_by_test_id("btn-compare-pair-0").click()
        expect(page.get_by_test_id("image-lightbox-modal")).to_be_visible()
        expect(page.get_by_test_id("lightbox-compare-stage")).to_be_visible()
        page.get_by_test_id("lightbox-compare-slider").fill("30")
        page.get_by_test_id("lightbox-compare-slider").dispatch_event("input")
        page.get_by_test_id("lightbox-compare-mode").select_option("side-by-side")
        expect(page.get_by_test_id("lightbox-compare-sbs")).to_be_visible()
        page.get_by_test_id("btn-close-lightbox").click()
        expect(page.get_by_test_id("image-lightbox-modal")).to_be_hidden()

        # 8. Close with all 3 gates enabled (now satisfied!)
        page.get_by_test_id("close-gate-verify").check()
        page.get_by_test_id("close-gate-approved").check()
        page.get_by_test_id("btn-close-issue").click()
        expect(page.get_by_test_id("detail-status")).to_have_text("closed")

        assert console_errors == [], f"Console errors: {console_errors}"
        assert page_errors == [], f"Page errors: {page_errors}"
