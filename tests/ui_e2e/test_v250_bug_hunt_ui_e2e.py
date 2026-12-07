"""Playwright Chromium E2E regression tests for the v2.5.0 Web UI SPA fixes (Ticket #45)."""

from __future__ import annotations

from playwright.sync_api import expect

from itrack_core.storage import IssueStore
from tests.ui_e2e.conftest import LiveUIEnv


class TestV250BugHuntWebUISPARegressions:
    def test_v250_spa_error_banners_xss_guard_routing_repo_bulk_repack_doctor_and_bullet(
        self, ui_env: LiveUIEnv
    ) -> None:
        page = ui_env.page
        page_errors: list[str] = []
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        store = IssueStore(ui_env.data_dir)
        try:
            repo_iss = store.ensure_repo_issue(actor="e2e")["issue"]
            i1 = store.create_issue(
                summary="Primary UI regression target",
                description="First issue for SPA verification.",
                priority="high",
                milestone="v2.5",
                actor="e2e",
            )
            i2 = store.create_issue(
                summary="Secondary blocked task",
                description="Second issue for critical path & bulk.",
                priority="medium",
                milestone="v2.5",
                actor="e2e",
            )
            store.add_relationship(i1["number"], "blocks", i2["number"], actor="e2e")
            # Inject javascript: URLs directly into SQLite to verify client isSafeClientHref guard
            cmt = store.add_comment(
                i1["number"],
                "Comment with tampered URLs",
                author="e2e",
                commit_sha="deadbeef12345678",
                release_tag="v2.5.0",
            )
            with store._lock:
                store._conn.execute(
                    "UPDATE comments SET commit_url = ?, release_url = ? WHERE id = ?;",
                    ("javascript:alert(1)", "javascript:alert(2)", cmt["id"]),
                )
                store._conn.execute(
                    "UPDATE issues SET remote_provider = 'github', remote_repo = 'o/r', remote_issue_number = 7, remote_url = ? WHERE number = ?;",
                    ("javascript:alert(3)", i1["number"]),
                )
                store._conn.commit()
        finally:
            store.close()

        page.goto(ui_env.base_url, wait_until="networkidle")

        # 1. Singleton repo row checkbox is disabled & Select-All skips repo so Bulk Apply succeeds
        expect(page.get_by_test_id(f"issue-checkbox-{repo_iss['number']}")).to_be_disabled()
        page.get_by_test_id("filter-status").select_option("open")
        expect(page.get_by_test_id(f"issue-row-{i1['number']}")).to_be_visible()
        page.get_by_test_id("select-all-issues").check()
        expect(page.get_by_test_id("bulk-selected-count")).to_have_text("2 selected")
        page.get_by_test_id("bulk-priority-select").select_option("critical")
        page.get_by_test_id("bulk-status-select").select_option("in_progress")
        page.get_by_test_id("btn-bulk-apply").click()
        # Items left the status=open view, so stale selectedNumbers must be pruned (no phantom bulk actions)
        expect(page.get_by_test_id("bulk-actions-bar")).to_be_hidden()
        # Reset filter to all statuses and set i1 back to open for subsequent checks
        page.get_by_test_id("filter-status").select_option("")
        expect(page.get_by_test_id(f"issue-row-{i1['number']}")).to_be_visible()

        # 2. Inline Quick-Edit 409 conflict must PRESERVE global-error-banner after table reload
        store_ext = IssueStore(ui_env.data_dir)
        try:
            store_ext.update_issue(i1["number"], summary="Externally updated before inline edit", actor="other")
        finally:
            store_ext.close()
        # Wait briefly? No — immediately trigger stale inline edit before SSE refreshes (or force stale header via route)
        page.route(
            f"**/api/issues/{i1['number']}",
            lambda route: route.fulfill(
                status=409,
                content_type="application/json",
                body='{"ok": false, "error": "conflict", "message": "Stale inline edit conflict"}',
            )
            if route.request.method == "PATCH"
            else route.continue_(),
        )
        page.get_by_test_id(f"inline-status-{i1['number']}").select_option("in_progress")
        expect(page.get_by_test_id("global-error-banner")).to_be_visible()
        expect(page.get_by_test_id("global-error-banner")).to_contain_text("Stale inline edit conflict")
        page.unroute(f"**/api/issues/{i1['number']}")

        # 3. Detail view: javascript: commit_url, release_url, and remote_url MUST NOT render clickable <a href>
        page.get_by_test_id(f"issue-number-{i1['number']}").click()
        expect(page.get_by_test_id("issue-detail-view")).to_be_visible()
        assert page.locator('a[href^="javascript:"]').count() == 0
        expect(page.get_by_test_id("detail-remote-link")).to_contain_text("github:o/r#7")

        # 4. Detail view for singleton repo disables claim/clone/review & non-open/in_progress status options
        page.get_by_test_id("nav-issues").click()
        page.get_by_test_id(f"issue-number-{repo_iss['number']}").click()
        expect(page.get_by_test_id("btn-claim-issue")).to_be_disabled()
        expect(page.get_by_test_id("btn-clone-issue")).to_be_disabled()
        expect(page.locator('[data-testid="detail-status-select"] option[value="closed"]')).to_be_disabled()

        # 5. Creating an issue from Board view switches cleanly to Detail view ONLY and updates URL hash
        page.get_by_test_id("nav-board").click()
        expect(page.get_by_test_id("kanban-board-view")).to_be_visible()
        page.get_by_test_id("btn-new-issue").click()
        page.get_by_test_id("create-summary-input").fill("Created from Board view")
        page.get_by_test_id("create-desc-editor").fill("Board-originated issue description")
        page.get_by_test_id("btn-create-submit").click()
        expect(page.get_by_test_id("issue-detail-view")).to_be_visible()
        expect(page.get_by_test_id("kanban-board-view")).to_be_hidden()
        assert "#/issues/" in page.url

        # 6. Stats view milestone critical path renders real bullet (never literal `&bull;`)
        page.get_by_test_id("nav-stats").click()
        ms_row = page.get_by_test_id("stats-milestone-row-v2.5")
        expect(ms_row).to_be_visible()
        ms_text = ms_row.text_content() or ""
        assert "&bull;" not in ms_text
        assert "critical path" in ms_text

        # 7. Compact Search Pack modal `Repack` stays in search mode and respects max_tokens
        page.get_by_test_id("nav-search").click()
        expect(page.get_by_test_id("search-view")).to_be_visible()
        page.get_by_test_id("btn-search-compact-modal").click()
        expect(page.get_by_test_id("compact-context-title")).to_contain_text("Compact Search Pack")
        page.get_by_test_id("compact-context-max-tokens").fill("800")
        page.get_by_test_id("btn-compact-context-reload").click()
        expect(page.get_by_test_id("compact-context-title")).to_contain_text("Compact Search Pack")
        expect(page.get_by_test_id("compact-context-stats")).to_contain_text("/ 800")
        page.get_by_test_id("btn-close-compact-context").click()

        # 8. Ops view Doctor Auto-Fix keeps `Fixes applied:` visible after refreshing Ops cards
        page.get_by_test_id("nav-ops").click()
        expect(page.get_by_test_id("ops-view")).to_be_visible()
        page.get_by_test_id("btn-ops-doctor-fix").click()
        expect(page.get_by_test_id("ops-doctor-checks")).to_contain_text("Fixes applied:")

        assert page_errors == []
        assert ui_env.server_5xx_errors == []
