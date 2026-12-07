"""Comprehensive unit, CLI, REST API, MCP, TUI & --self-learn tests for iTrack v2.1.0 Unified Search (#30)."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
from typing import Any

from fastapi.testclient import TestClient
import pytest

from itrack_core.cli import run_cli
from itrack_core.discovery import build_options_payload, build_self_learn_payload, render_self_learn_prompt
from itrack_core.ledger import sync_ledger
from itrack_core.mcp_server import _handle_jsonrpc_request
from itrack_core.models import VALID_TUI_VIEWS, ValidationError
from itrack_core.search_engine import SEARCH_SYNTAX_GUIDE, execute_unified_search, parse_search_query
from itrack_core.storage import IssueStore
from itrack_core.tui import TuiController, render_tui_snapshot


def _prompt_seq(ctrl: TuiController, *entries: str) -> None:
    for val in entries:
        for ch in val:
            ctrl.handle_key(ch)
        ctrl.handle_key("ENTER")


def _seed_rich_workspace(store: IssueStore, tmp_path: Path) -> dict[str, int]:
    """Create rich multi-entity test fixtures across issues, comments, checklists, commits, verifications, reviews, attachments & repo log."""
    i1 = store.create_issue(
        summary="Authentication token refresh timeout under load",
        description="OAuth2 PKCE refresh fails with ERR_4019 when Redis latency spikes.",
        issue_type="bug",
        priority="critical",
        status="in_progress",
        labels=["auth", "security"],
        assignee="alice",
        reporter="bob",
        milestone="v2.1.0",
        file_scopes=["src/auth/**", "tests/auth/**"],
        actor="alice",
    )
    store.add_checklist_item(i1["number"], "Add exponential backoff retry for token refresh", actor="alice")
    store.add_comment(
        i1["number"],
        body="Architectural choice: keep refresh tokens opaque and rotate on every use.",
        tags=["decision"],
        author="alice",
    )
    store.link_commit(
        i1["number"],
        "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678",
        branch="fix/auth-timeout",
        author="alice",
        subject="Handle redis timeout gracefully in refresh_handler",
        files=["src/auth/refresh.py"],
        link_kind="fixes",
    )
    store.record_verification(
        i1["number"],
        command="pytest tests/auth/test_refresh.py -v",
        exit_code=0,
        passed_count=18,
        failed_count=0,
        duration_ms=420,
        commit_sha="a1b2c3d4e5f60718293a4b5c6d7e8f9012345678",
        excerpt="18 passed in 0.42s — zero token leaks observed",
        actor="alice",
    )
    store.request_review(i1["number"], actor="alice", note="Ready for security audit", keep_status=True)
    store.approve_review(i1["number"], actor="carol", note="Security sign-off approved")
    att_file = tmp_path / "redis_trace.log"
    att_file.write_bytes(b"TRACE: ERR_4019 timeout on pool\n")
    store.add_attachment(
        i1["number"],
        att_file.read_bytes(),
        "redis_trace.log",
        mime_type="text/plain",
        description="Captured production Redis latency trace",
        actor="alice",
    )

    i2 = store.create_issue(
        summary="Billing invoice PDF pagination bug",
        description="Large multi-page invoices clip the footer margin on page 3.",
        issue_type="bug",
        priority="high",
        status="open",
        labels=["billing", "pdf"],
        assignee=None,
        reporter="carol",
        milestone="v2.2.0",
        file_scopes=["src/billing/**"],
        actor="carol",
    )
    store.add_comment(
        i2["number"],
        body="Caveat: avoid wkhtmltopdf upgrade until font metrics regression is verified.",
        tags=["caveat"],
        author="carol",
    )
    store.record_verification(
        i2["number"],
        command="pytest tests/billing/test_pdf.py",
        exit_code=1,
        passed_count=4,
        failed_count=1,
        excerpt="AssertionError: footer overlap 12px on page 3",
        actor="carol",
    )

    i3 = store.create_issue(
        summary="Implement dark mode CSS variables",
        description="Add sleek high-contrast theme tokens for dashboard panels.",
        issue_type="feature",
        priority="low",
        status="closed",
        labels=["ui"],
        assignee="bob",
        actor="bob",
    )

    repo_res = store.ensure_repo_issue(actor="alice")
    repo_num = int(repo_res["issue"]["number"])
    store.add_comment(
        repo_num,
        body="Released v2.0.0 with full agentic superpowers and zero regressions.",
        tags=["release"],
        release_tag="v2.0.0",
        release_status="released",
        author="alice",
    )

    return {"auth": int(i1["number"]), "billing": int(i2["number"]), "ui": int(i3["number"]), "repo": repo_num}


class TestUnifiedSearchEngineAndFTS5:
    def test_multi_entity_fts_indexing_and_live_sync_on_mutations(self, data_dir: Path, tmp_path: Path) -> None:
        store = IssueStore(data_dir)
        try:
            ids = _seed_rich_workspace(store, tmp_path)

            # Search hits EVERY sub-entity type cleanly
            assert execute_unified_search(store, "exponential backoff")["items"][0]["number"] == ids["auth"]
            assert execute_unified_search(store, "refresh_handler")["items"][0]["number"] == ids["auth"]
            assert execute_unified_search(store, "zero token leaks")["items"][0]["number"] == ids["auth"]
            assert execute_unified_search(store, "Security sign-off")["items"][0]["number"] == ids["auth"]
            assert execute_unified_search(store, "redis_trace.log")["items"][0]["number"] == ids["auth"]
            assert execute_unified_search(store, "opaque and rotate")["items"][0]["number"] == ids["auth"]
            assert execute_unified_search(store, "type:repo v2.0.0")["items"][0]["number"] == ids["repo"]

            # Live FTS5 sync on sub-entity mutation & deletion (no stale hits)
            cl = store.add_checklist_item(ids["billing"], "UniqueZebraChecklistToken")
            assert execute_unified_search(store, "UniqueZebraChecklistToken")["total"] == 1
            store.update_checklist_item(ids["billing"], cl["id"], title="UpdatedGiraffeChecklistToken")
            assert execute_unified_search(store, "UniqueZebraChecklistToken")["total"] == 0
            assert execute_unified_search(store, "UpdatedGiraffeChecklistToken")["total"] == 1
            store.delete_checklist_item(ids["billing"], cl["id"])
            assert execute_unified_search(store, "UpdatedGiraffeChecklistToken")["total"] == 0

            # Label rename syncs FTS cleanly
            store.rename_label("pdf", "pdf-export")
            assert execute_unified_search(store, "label:pdf-export")["total"] == 1
            assert execute_unified_search(store, "pdf-export")["items"][0]["number"] == ids["billing"]
        finally:
            store.close()

    def test_legacy_6_column_fts_schema_auto_migrates_cleanly(self, data_dir: Path) -> None:
        store = IssueStore(data_dir)
        iss = store.create_issue(summary="Legacy FTS migration test", description="Body text", labels=["mig"])
        store.add_checklist_item(iss["number"], "MigrationChecklistToken")
        store.close()

        # Simulate pre-v2.1.0 6-column issues_fts table
        conn = sqlite3.connect(str(data_dir / "itrack.db"))
        conn.execute("DROP TABLE issues_fts;")
        conn.execute(
            "CREATE VIRTUAL TABLE issues_fts USING fts5("
            "issue_number UNINDEXED, number_text, summary, description_text, comments_text, attachments_text);"
        )
        conn.commit()
        conn.close()

        # Re-open IssueStore -> auto-migrates to 13 columns and re-indexes checklist_text
        store2 = IssueStore(data_dir)
        try:
            res = execute_unified_search(store2, "MigrationChecklistToken")
            assert res["total"] == 1
            assert res["items"][0]["number"] == iss["number"]
        finally:
            store2.close()

    def test_dsl_qualifiers_boolean_regex_fuzzy_did_you_mean_hits_facets_compact_and_explain(
        self, data_dir: Path, tmp_path: Path
    ) -> None:
        store = IssueStore(data_dir)
        try:
            ids = _seed_rich_workspace(store, tmp_path)

            # Structured DSL qualifiers
            assert [i["number"] for i in execute_unified_search(store, "status:in_progress type:bug")["items"]] == [ids["auth"]]
            assert ids["ui"] not in [i["number"] for i in execute_unified_search(store, "-status:closed")["items"]]
            assert [i["number"] for i in execute_unified_search(store, "tag:decision")["items"]] == [ids["auth"]]
            assert [i["number"] for i in execute_unified_search(store, "tag:caveat")["items"]] == [ids["billing"]]
            assert [i["number"] for i in execute_unified_search(store, "scope:src/auth/login.py")["items"]] == [ids["auth"]]
            assert [i["number"] for i in execute_unified_search(store, "sha:a1b2c3d")["items"]] == [ids["auth"]]
            assert [i["number"] for i in execute_unified_search(store, "review:approved")["items"]] == [ids["auth"]]
            assert [i["number"] for i in execute_unified_search(store, "verify:passed")["items"]] == [ids["auth"]]
            assert [i["number"] for i in execute_unified_search(store, "verify:failed")["items"]] == [ids["billing"]]
            assert [i["number"] for i in execute_unified_search(store, "has:commits has:attachments")["items"]] == [ids["auth"]]
            assert [i["number"] for i in execute_unified_search(store, "is:unassigned type:bug")["items"]] == [ids["billing"]]
            assert [i["number"] for i in execute_unified_search(store, "is:repo")["items"]] == [ids["repo"]]
            assert [i["number"] for i in execute_unified_search(store, "assignee:me", actor="alice")["items"]] == [ids["auth"]]
            assert execute_unified_search(store, "created:>7d")["total"] >= 3

            # Exact phrase, OR, negation, inline regex & --regex
            assert [i["number"] for i in execute_unified_search(store, '"token refresh timeout"')["items"]] == [ids["auth"]]
            or_nums = {i["number"] for i in execute_unified_search(store, "wkhtmltopdf OR ERR_4019")["items"]}
            assert or_nums == {ids["auth"], ids["billing"]}
            neg_nums = {i["number"] for i in execute_unified_search(store, "bug -billing")["items"]}
            assert ids["billing"] not in neg_nums

            rx_res = execute_unified_search(store, r"/ERR_\d{4}/")
            assert rx_res["total"] == 1 and rx_res["items"][0]["number"] == ids["auth"]
            rx_flag = execute_unified_search(store, r"overlap\s+12px", regex=True)
            assert rx_flag["total"] == 1 and rx_flag["items"][0]["number"] == ids["billing"]

            with pytest.raises(ValidationError):
                execute_unified_search(store, "[invalid(", regex=True)

            # Invalid enum qualifier emits warning instead of crashing
            parsed_warn = parse_search_query("status:nonexistent_xyz auth")
            assert parsed_warn.warnings

            # Flat cross-entity hits mode + highlighted snippets + live facets
            hits_res = execute_unified_search(store, "ERR_4019", mode="hits", facets=True, explain=True)
            assert hits_res["mode"] == "hits"
            assert hits_res["total"] >= 1
            assert hits_res["hits"][0]["highlights"]
            assert "[[" in hits_res["hits"][0]["snippet_marked"]
            assert hits_res["facets"]["by_status"]["in_progress"] == 1
            assert "parsed_query" in hits_res["explain"]

            # Exact #N boost outranks incidental mentions
            id_res = execute_unified_search(store, f"#{ids['auth']}", explain=True)
            assert id_res["items"][0]["number"] == ids["auth"]
            assert id_res["items"][0]["score_breakdown"]["exact_id_boost"] >= 12.0

            # Typo -> 0 hits with automatic "Did you mean?" suggestion -> --fuzzy recovers directly
            typo_res = execute_unified_search(store, "authetication")
            assert typo_res["total"] == 0
            assert typo_res["did_you_mean"]
            assert "authentication" in typo_res["did_you_mean"][0]["query"].lower()

            fuzzy_res = execute_unified_search(store, "authetication", fuzzy=True)
            assert fuzzy_res["total"] == 1
            assert fuzzy_res["items"][0]["number"] == ids["auth"]
            assert fuzzy_res["items"][0]["fuzzy_match"] is True

            # Compact token-budgeted output
            comp_res = execute_unified_search(store, "status:in_progress OR status:open", compact=True, max_tokens=200)
            assert comp_res["compact"] is True
            assert comp_res["estimated_tokens"] <= 220
            assert "# iTrack Search:" in comp_res["compact_text"]

            # Workspace search history works & is strictly excluded from ledger.jsonl
            hist = store.list_search_history(limit=20)
            assert len(hist) >= 3
            ledger_res = sync_ledger(store)
            assert ledger_res["ok"] is True
            ledger_text = (data_dir / "ledger.jsonl").read_text(encoding="utf-8")
            assert "search_history" not in ledger_text
            assert "authetication" not in ledger_text

            # DSL works directly inside list_issues(search=...) too
            dsl_list = store.list_issues(search="status:in_progress tag:decision")
            assert [i["number"] for i in dsl_list["items"]] == [ids["auth"]]
        finally:
            store.close()


class TestSearchFiveInterfaceParityAndSelfLearn:
    def test_cli_api_mcp_tui_and_self_learn_parity(
        self, tmp_path: Path, data_dir: Path, api_client: TestClient, capsys: pytest.CaptureFixture[str]
    ) -> None:
        store = IssueStore(data_dir)
        try:
            ids = _seed_rich_workspace(store, tmp_path)
        finally:
            store.close()

        dd = str(data_dir)

        def _cli(*argv: str) -> tuple[int, str, str]:
            rc = run_cli(["--data-dir", dd, *argv])
            cap = capsys.readouterr()
            return rc, cap.out, cap.err

        # 1. CLI human + JSON + compact + hits + explain + fuzzy + syntax + history + save-view
        rc, out, _ = _cli("search", "status:in_progress tag:decision", "--explain", "--json")
        assert rc == 0
        payload = json.loads(out)
        assert payload["total"] == 1 and payload["items"][0]["number"] == ids["auth"]
        assert "explain" in payload

        assert _cli("search", "ERR_4019", "--mode", "hits")[0] == 0
        assert _cli("search", "authetication")[0] == 0  # prints Did you mean
        assert _cli("search", "authetication", "--fuzzy")[0] == 0
        assert _cli("search", "tag:decision", "--compact", "--max-tokens", "500")[0] == 0
        assert _cli("search", "type:bug", "--save-view", "open-bugs-search", "--json")[0] == 0
        assert _cli("search", "--syntax")[0] == 0
        assert _cli("search", "--syntax", "--json")[0] == 0
        assert _cli("search", "--history")[0] == 0
        rc_h, out_h, _ = _cli("search", "--history", "--json")
        assert rc_h == 0 and json.loads(out_h)["total"] >= 1
        assert _cli("search", "--clear-history")[0] == 0

        # 2. REST API parity
        r_help = api_client.get("/api/search/help")
        assert r_help.status_code == 200 and r_help.json()["qualifiers"]
        r_s = api_client.get("/api/search?q=scope:src/auth/*+tag:decision&explain=true&facets=true")
        assert r_s.status_code == 200
        j_s = r_s.json()
        assert j_s["total"] == 1 and j_s["items"][0]["number"] == ids["auth"]
        r_hits = api_client.get("/api/search?q=ERR_4019&mode=hits&entity=issue")
        assert r_hits.status_code == 200 and r_hits.json()["mode"] == "hits"
        r_hist = api_client.get("/api/search/history")
        assert r_hist.status_code == 200 and r_hist.json()["total"] >= 1
        r_clr = api_client.delete("/api/search/history")
        assert r_clr.status_code == 200 and r_clr.json()["ok"] is True

        # 3. MCP parity (itrack_search & itrack_search_history)
        store = IssueStore(data_dir)
        try:
            def _mcp(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
                resp = _handle_jsonrpc_request(
                    store,
                    {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}},
                )
                assert resp is not None and not resp["result"].get("isError"), resp
                return json.loads(resp["result"]["content"][0]["text"])

            m_res = _mcp("itrack_search", {"query": "tag:decision", "compact": True, "max_tokens": 600})
            assert m_res["total"] == 1 and m_res["compact"] is True
            m_hist = _mcp("itrack_search_history", {"action": "list"})
            assert m_hist["total"] >= 1
            assert _mcp("itrack_search_history", {"action": "help"})["qualifiers"] == SEARCH_SYNTAX_GUIDE["qualifiers"]
            assert _mcp("itrack_search_history", {"action": "clear"})["ok"] is True

            # 4. TUI dedicated 7:Search view parity
            assert "search" in VALID_TUI_VIEWS
            snap = render_tui_snapshot(store, view="search", width=120, height=32)
            assert snap["ok"] is True and snap["view"] == "search"

            ctrl = TuiController(store, initial_view="resume", actor="tui-search", repo_path=tmp_path)
            ctrl.handle_key("7")
            assert ctrl.view == "search"
            ctrl.handle_key("/")
            _prompt_seq(ctrl, "authetication")
            assert ctrl.uni_search_data["total"] == 0
            assert ctrl.uni_search_data["did_you_mean"]
            ctrl.handle_key("a")  # Apply Did-you-mean suggestion
            assert ctrl.uni_search_data["total"] == 1
            ctrl.handle_key("m")  # Toggle hits mode
            assert ctrl.uni_search_mode == "hits"
            ctrl.handle_key("E")  # Explain on
            assert ctrl.uni_search_explain is True
            ctrl.handle_key("t")  # Cycle entity filter
            assert ctrl.uni_search_entity == "issue"
            ctrl.handle_key("H")  # History overlay
            assert ctrl.info_overlay_title == "Recent Search History"
            ctrl.handle_key("ESC")
            ctrl.handle_key("V")  # Save as view
            _prompt_seq(ctrl, "tui-saved-search")
            assert any(v["name"] == "tui-saved-search" for v in store.list_saved_views())
            rendered = "\n".join(ctrl.render_lines(width=120, height=32))
            assert "Query:" in rendered
            ctrl.handle_key("ENTER")
            assert ctrl.view == "detail" and ctrl.selected_issue_number == ids["auth"]
            ctrl.handle_key("7")
            ctrl.handle_key("C")  # Clear history
            assert store.list_search_history() == []
        finally:
            store.close()

        # 5. --self-learn & --options completeness
        opts = build_options_payload()
        assert opts["enums"]["search_modes"] == ["grouped", "hits"]
        assert "search" in opts["enums"]["tui_views"]
        sl_payload = build_self_learn_payload()
        assert "unified_awesome_search_playbook" in sl_payload["rules"]
        sl_prompt = render_self_learn_prompt()
        assert "Unified Full-Workspace Search Playbook" in sl_prompt
        assert "--mode hits" in sl_prompt
        assert "itrack_search" in sl_prompt
        assert "tag:decision" in sl_prompt
        assert "live repo-wide status & current-focus log" in sl_prompt
        assert "live repo-wide operational status" in sl_payload["rules"]["singleton_repo_issue"]
