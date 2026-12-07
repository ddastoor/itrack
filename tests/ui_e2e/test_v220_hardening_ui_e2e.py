"""Playwright real-Chromium E2E tests for iTrack v2.2.0 Production Hardening & Polish (Items 1-8)."""

from __future__ import annotations

from playwright.sync_api import expect

from itrack_core.storage import IssueStore
from tests.ui_e2e.conftest import LiveUIEnv


class TestV220HardeningAndPolishWebUIE2E:
    def test_inbox_inline_quick_edit_concurrency_stats_ops_and_tui_preview(self, ui_env: LiveUIEnv) -> None:
        page = ui_env.page
        console_errors: list[str] = []
        page_errors: list[str] = []
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        store = IssueStore(ui_env.data_dir)
        try:
            repo_iss = store.ensure_repo_issue(actor="e2e")["issue"]
            i1 = store.create_issue(
                summary="Head blocker issue",
                description="Unblock downstream chain.",
                priority="high",
                milestone="v2.2",
                actor="e2e",
            )
            i2 = store.create_issue(
                summary="Downstream blocked issue",
                description="Blocked by #2.",
                priority="medium",
                milestone="v2.2",
                actor="e2e",
            )
            store.add_relationship(i1["number"], "blocks", i2["number"], actor="e2e")
            store.request_review(i1["number"], note="Ready for QA signoff", actor="agent-1")
            store.record_verification(i2["number"], command="pytest", exit_code=1, excerpt="1 failed", actor="agent-1")
            store.update_issue(i2["number"], status="blocked", actor="agent-1")
            store.add_comment(i2["number"], "Ping @alice for blocker triage", author="agent-1")

            i3 = store.create_issue(
                summary="Stale lease task",
                description="Agent crashed mid-run.",
                priority="low",
                actor="e2e",
            )
            store.claim_issue(i3["number"], actor="crashed-agent", ttl="1m")
            with store._lock:
                store._conn.execute(
                    "UPDATE issues SET claim_expires_at = '2020-01-01T00:00:00.000000Z' WHERE number = ?",
                    (i3["number"],),
                )
                store._conn.commit()
        finally:
            store.close()

        page.goto(ui_env.base_url, wait_until="networkidle")

        # 1. Live Inbox badge appears in header and Inbox view renders actionable queue
        badge = page.get_by_test_id("nav-inbox-badge")
        expect(badge).to_be_visible()
        assert int(badge.text_content() or "0") >= 4

        page.get_by_test_id("nav-inbox").click()
        expect(page.get_by_test_id("inbox-view")).to_be_visible()
        expect(page.get_by_test_id(f"inbox-item-pending_review-{i1['number']}")).to_be_visible()
        expect(page.get_by_test_id(f"inbox-item-failed_verification-{i2['number']}")).to_be_visible()
        expect(page.get_by_test_id(f"inbox-item-stale_claim-{i3['number']}")).to_be_visible()

        # One-click Approve Review & Reap Stale directly from Inbox
        page.get_by_test_id(f"btn-inbox-approve-{i1['number']}").click()
        expect(page.get_by_test_id(f"inbox-item-pending_review-{i1['number']}")).to_have_count(0)

        page.get_by_test_id("btn-inbox-reap-stale").click()
        expect(page.get_by_test_id(f"inbox-item-stale_claim-{i3['number']}")).to_have_count(0)

        # 2. Inline Quick-Edit in Issues Table (status, priority, assignee; singleton repo protected)
        page.get_by_test_id("nav-issues").click()
        expect(page.get_by_test_id(f"issue-row-{i3['number']}")).to_be_visible()
        # Singleton repo issue must NOT have an inline status dropdown
        expect(page.get_by_test_id(f"inline-status-{repo_iss['number']}")).to_have_count(0)

        page.get_by_test_id(f"inline-status-{i3['number']}").select_option("in_progress")
        expect(page.get_by_test_id(f"issue-status-{i3['number']}")).to_have_text("in_progress")

        page.get_by_test_id(f"inline-priority-{i3['number']}").select_option("critical")
        expect(page.get_by_test_id(f"issue-priority-{i3['number']}")).to_have_text("critical")

        page.get_by_test_id(f"inline-assignee-btn-{i3['number']}").click()
        ass_inp = page.get_by_test_id(f"inline-assignee-input-{i3['number']}")
        expect(ass_inp).to_be_visible()
        ass_inp.fill("alice")
        ass_inp.press("Enter")
        expect(page.get_by_test_id(f"issue-assignee-{i3['number']}")).to_have_text("alice")

        # 3. Optimistic Concurrency Guard (409 stale_version banner -> Reload Latest & Force Overwrite)
        page.get_by_test_id(f"issue-number-{i3['number']}").click()
        expect(page.get_by_test_id("issue-detail-view")).to_be_visible()
        page.get_by_test_id("btn-edit-issue").click()
        expect(page.get_by_test_id("edit-issue-form")).to_be_visible()

        # Mutate the same issue concurrently behind the scenes
        store2 = IssueStore(ui_env.data_dir)
        try:
            store2.update_issue(i3["number"], summary="Concurrent agent summary update", actor="bg-agent")
        finally:
            store2.close()

        page.get_by_test_id("edit-summary-input").fill("Human stale edit attempt")
        page.get_by_test_id("btn-edit-save").click()
        expect(page.get_by_test_id("edit-conflict-banner")).to_be_visible()

        # Reload Latest pulls fresh summary & clears banner
        page.get_by_test_id("btn-conflict-reload").click()
        expect(page.get_by_test_id("edit-conflict-banner")).to_be_hidden()
        expect(page.get_by_test_id("edit-summary-input")).to_have_value("Concurrent agent summary update")

        # Mutate again behind the scenes -> Force Overwrite succeeds
        store3 = IssueStore(ui_env.data_dir)
        try:
            store3.update_issue(i3["number"], summary="Second concurrent update", actor="bg-agent")
        finally:
            store3.close()
        page.get_by_test_id("edit-summary-input").fill("Human forced final summary")
        page.get_by_test_id("btn-edit-save").click()
        expect(page.get_by_test_id("edit-conflict-banner")).to_be_visible()
        page.get_by_test_id("btn-conflict-force").click()
        expect(page.get_by_test_id("edit-issue-form")).to_be_hidden()
        expect(page.get_by_test_id("detail-summary")).to_have_text("Human forced final summary")

        # 4. Stats View: Time-in-Status Bottlenecks & Critical Path Chain
        page.get_by_test_id("nav-stats").click()
        expect(page.get_by_test_id("stats-view")).to_be_visible()
        expect(page.get_by_test_id("stats-time-in-status")).to_be_visible()
        expect(page.get_by_test_id("stats-workspace-critical-path")).to_be_visible()
        expect(page.get_by_test_id("stats-workspace-critical-path")).to_contain_text(f"#{i1['number']}")
        expect(page.get_by_test_id("stats-workspace-critical-path")).to_contain_text(f"#{i2['number']}")

        # 5. Ops View: Secrets Guard, Rolling Backups, and Machine-Local Hooks
        page.get_by_test_id("nav-ops").click()
        expect(page.get_by_test_id("ops-view")).to_be_visible()
        expect(page.get_by_test_id("ops-secrets-badge")).to_have_text("CLEAN")

        page.get_by_test_id("btn-ops-backup-create").click()
        expect(page.get_by_test_id("ops-backups-count")).not_to_have_text("0")

        page.get_by_test_id("ops-hook-name-input").fill("ui-test-hook")
        page.get_by_test_id("ops-hook-events-input").fill("review_requested")
        page.get_by_test_id("ops-hook-action-select").select_option("desktop_notify")
        page.get_by_test_id("btn-ops-hook-add").click()
        expect(page.get_by_test_id("ops-hooks-count")).to_have_text("1")
        expect(page.get_by_test_id("ops-hooks-list")).to_contain_text("ui-test-hook")

        # 6. Features Modal TUI Preview supports 8th view 'inbox' AND shows copyable .mcp.json config snippet (v2.3.0)
        page.get_by_test_id("nav-features").click()
        expect(page.get_by_test_id("features-tui-panel")).to_be_visible()
        page.get_by_test_id("tui-preview-view-select").select_option("inbox")
        expect(page.get_by_test_id("tui-snapshot-preview")).to_contain_text("Needs My Attention Inbox")
        expect(page.get_by_test_id("mcp-config-snippet")).to_be_visible()
        expect(page.get_by_test_id("mcp-config-snippet")).to_contain_text('"mcpServers"')
        expect(page.get_by_test_id("btn-copy-mcp-config")).to_be_visible()

        # Note: intentional 409 Conflict responses from fetch() log as console errors in Chromium only if unhandled;
        # filter out expected 409 network console messages while ensuring zero JS/page errors!
        unexpected_console = [e for e in console_errors if "409" not in e]
        assert unexpected_console == [], f"Unexpected browser console errors: {unexpected_console}"
        assert page_errors == [], f"Uncaught page errors: {page_errors}"
