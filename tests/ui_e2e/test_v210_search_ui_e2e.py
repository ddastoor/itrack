"""Playwright E2E tests for iTrack v2.1.0 Unified Search Web UI Trifecta (#30)."""

from __future__ import annotations

from playwright.sync_api import expect

from itrack_core.storage import IssueStore
from tests.ui_e2e.conftest import LiveUIEnv


class TestV210AwesomeSearchWebUIE2E:
    def test_search_tab_command_palette_and_issues_dsl_e2e(self, ui_env: LiveUIEnv) -> None:
        page = ui_env.page
        console_errors: list[str] = []
        page_errors: list[str] = []
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        store = IssueStore(ui_env.data_dir)
        try:
            i1 = store.create_issue(
                summary="Authentication refresh timeout <script>window.__searchXss=1</script>",
                description="OAuth2 PKCE refresh hits ERR_7741 when cache warms up.",
                issue_type="bug",
                priority="critical",
                status="in_progress",
                labels=["auth"],
                file_scopes=["src/auth/**"],
                actor="e2e",
            )
            store.add_comment(
                i1["number"],
                body="Decision: rotate opaque refresh tokens with 15m TTL.",
                tags=["decision"],
                author="e2e",
            )
            store.add_checklist_item(i1["number"], "Verify cache warmup retry")
            i2 = store.create_issue(
                summary="Billing CSV export rounding fix",
                description="Round totals to 2 decimals.",
                issue_type="task",
                priority="medium",
                status="open",
                labels=["billing"],
                actor="e2e",
            )
        finally:
            store.close()

        page.goto(ui_env.base_url, wait_until="networkidle")

        # 1. Issues tab search bar supports full DSL & Deep Search handoff
        page.get_by_test_id("search-input").fill("status:in_progress tag:decision")
        page.get_by_test_id("btn-search-submit").click()
        expect(page.locator(f'[data-testid="issue-row-{i1["number"]}"]')).to_be_visible()
        expect(page.locator(f'[data-testid="issue-row-{i2["number"]}"]')).to_have_count(0)

        page.get_by_test_id("btn-deep-search").click()
        expect(page.get_by_test_id("search-view")).to_be_visible()
        expect(page.get_by_test_id(f"search-result-issue-{i1['number']}")).to_be_visible()

        # Verify XSS safety during snippet highlight rendering
        assert page.evaluate("() => Boolean(window.__searchXss)") is False

        # 2. Highlighted <mark> snippets, Flat Cross-Entity Hits, Regex, Explain & Syntax Guide
        page.get_by_test_id("unified-search-input").fill("ERR_7741")
        page.get_by_test_id("btn-unified-search").click()
        card = page.get_by_test_id(f"search-result-issue-{i1['number']}")
        expect(card).to_be_visible()
        expect(card.locator("mark.search-mark").first).to_contain_text("ERR_7741")

        page.get_by_test_id("search-mode-hits").click()
        expect(page.get_by_test_id("search-results-meta")).to_contain_text("mode=hits")

        page.get_by_test_id("search-toggle-explain").check()
        expect(page.get_by_test_id("search-explain-panel")).to_be_visible()

        page.get_by_test_id("btn-toggle-search-syntax").click()
        expect(page.get_by_test_id("search-syntax-panel")).to_be_visible()
        expect(page.get_by_test_id("search-syntax-panel")).to_contain_text("status:")

        # Compact LLM View modal
        page.get_by_test_id("btn-search-compact-modal").click()
        expect(page.get_by_test_id("compact-context-modal")).to_be_visible()
        expect(page.get_by_test_id("compact-context-body")).to_contain_text("# iTrack Search:")
        page.get_by_test_id("btn-close-compact-context").click()

        # 3. Typo -> automatic "Did you mean?" recovery banner
        page.get_by_test_id("search-mode-grouped").click()
        page.get_by_test_id("unified-search-input").fill("authetication")
        page.get_by_test_id("btn-unified-search").click()
        expect(page.get_by_test_id("search-did-you-mean")).to_be_visible()
        page.get_by_test_id("btn-did-you-mean-apply").click()
        expect(page.get_by_test_id(f"search-result-issue-{i1['number']}")).to_be_visible()

        # 4. Facet chip refinement & Recent Search History + Clear History
        expect(page.get_by_test_id("facet-chip-status-in_progress")).to_be_visible()
        expect(page.get_by_test_id("btn-search-history-clear")).to_be_visible()
        page.get_by_test_id("btn-search-history-clear").click()
        expect(page.get_by_test_id("search-history-bar")).to_contain_text("none yet")

        # 5. Live Ctrl/Cmd+K Command Palette workspace search
        page.get_by_test_id("btn-open-command-palette").click()
        expect(page.get_by_test_id("command-palette-modal")).to_be_visible()
        page.get_by_test_id("command-palette-input").fill("ERR_7741")
        expect(page.get_by_test_id("command-palette-open-full-search")).to_be_visible()
        expect(page.get_by_test_id("command-palette-search-hit-0")).to_be_visible()
        page.get_by_test_id("command-palette-search-hit-0").click()
        expect(page.locator("#detail-view")).to_be_visible()
        expect(page.get_by_test_id("detail-number")).to_contain_text(f"#{i1['number']}")

        assert console_errors == [], f"Console errors: {console_errors}"
        assert page_errors == [], f"Page errors: {page_errors}"
