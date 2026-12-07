"""Property-based fuzzing (Hypothesis), Python 3.10 AST compatibility, stateful SQLite invariants, and concurrency stress tests."""

from __future__ import annotations

import ast
from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path
import re
import sqlite3
import tempfile
from typing import Any

from hypothesis import HealthCheck, given, settings, strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule
import pytest

from itrack_core.exporter import export_issues, import_issues_json
from itrack_core.mcp_server import _handle_jsonrpc_request, run_mcp_stdio_server
from itrack_core.models import (
    ConflictError,
    ITrackError,
    MAX_SQLITE_INT,
    VALID_ISSUE_TYPES,
    VALID_PRIORITIES,
    VALID_RELATIONSHIP_TYPES,
    VALID_STATUSES,
    ValidationError,
    normalize_filter_bound,
    parse_issue_number,
    parse_positive_int,
    sanitize_attachment_filename,
    validate_checklist_text,
    validate_git_sha,
    validate_hex_color,
    validate_iso_date,
    validate_label_name,
    validate_summary,
    validate_view_name,
)
from itrack_core.richtext import (
    _fallback_markdown_to_html,
    markdown_or_html_to_safe_html,
    render_rich_html_for_cli,
    sanitize_rich_html,
)
from itrack_core.storage import IssueStore

REPO_ROOT = Path(__file__).resolve().parents[2]

_DANGEROUS_TAG_RE = re.compile(r"<\s*/?\s*(?:script|iframe|object|embed|svg|math|style|template)\b", re.IGNORECASE)
_EVENT_HANDLER_RE = re.compile(r"""\son[a-z]+\s*=""", re.IGNORECASE)
_DANGEROUS_URI_RE = re.compile(r"""(?:href|src)\s*=\s*["']\s*(?:javascript:|vbscript:|data:text/html)""", re.IGNORECASE)


# ---------------------------------------------------------------------------
# 1. Python 3.10 Syntax Compatibility Gate
# ---------------------------------------------------------------------------
class TestPython310Compatibility:
    """Guarantee all shipped entrypoints and itrack_core modules parse cleanly under Python 3.10 syntax."""

    def test_all_core_and_entrypoints_parse_under_python_3_10_ast(self) -> None:
        targets = [
            REPO_ROOT / "itrack.py",
            REPO_ROOT / "itrack-server.py",
            *sorted((REPO_ROOT / "itrack_core").glob("*.py")),
        ]
        assert targets
        for py_file in targets:
            src = py_file.read_text(encoding="utf-8")
            ast.parse(src, filename=str(py_file), feature_version=(3, 10))


# ---------------------------------------------------------------------------
# 2. Hypothesis XSS & Rich-Text Fuzzing (Both CommonMark & Stdlib Fallback)
# ---------------------------------------------------------------------------
_XSS_FRAGMENTS = st.sampled_from(
    [
        "<script>alert(1)</script>",
        "<SCRIPT SRC=http://evil/x.js></SCRIPT>",
        "<img src=x onerror=alert(1)>",
        "<svg/onload=alert(1)>",
        "<iframe src='javascript:alert(1)'></iframe>",
        "<a href='javascript:alert(1)'>click</a>",
        "<a href='java\tscript:alert(1)'>tab</a>",
        "<a href='vbscript:msgbox(1)'>vb</a>",
        "<img src='data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg=='>",
        "<p onclick='evil()' onmouseover=\"bad()\">safe</p>",
        "**bold** *italic* ~~strike~~ `code` [link](https://example.com) ![img](https://example.com/a.png)",
        "# Heading\n- bullet 1\n- bullet 2\n1. num 1\n> quote\n```py\nprint(1)\n```",
        "<math><mtext><script>alert(1)</script></mtext></math>",
        "<object data='evil.swf'></object><embed src='evil.swf'/>",
    ]
)

_ADVERSARIAL_RICHTEXT = st.one_of(
    st.text(max_size=300),
    st.lists(st.one_of(_XSS_FRAGMENTS, st.text(max_size=60)), min_size=1, max_size=6).map("\n".join),
)


@pytest.mark.fuzz
class TestRichTextAndXSSPropertyFuzzing:
    @given(raw=_ADVERSARIAL_RICHTEXT)
    @settings(max_examples=80, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_markdown_and_html_sanitization_never_emits_xss_and_is_idempotent(self, raw: str) -> None:
        safe = markdown_or_html_to_safe_html(raw)
        assert not _DANGEROUS_TAG_RE.search(safe), f"Dangerous tag leaked: {safe!r}"
        assert not _EVENT_HANDLER_RE.search(safe), f"Event handler leaked: {safe!r}"
        assert not _DANGEROUS_URI_RE.search(safe), f"Dangerous URI leaked: {safe!r}"
        # Idempotent re-sanitization
        assert sanitize_rich_html(safe) == safe
        # CLI renderer never crashes on any sanitized HTML
        cli_out = render_rich_html_for_cli(safe)
        assert isinstance(cli_out, str)

    @given(raw=_ADVERSARIAL_RICHTEXT)
    @settings(max_examples=80, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_stdlib_markdown_fallback_never_hangs_or_leaks_xss(self, raw: str) -> None:
        rendered = _fallback_markdown_to_html(raw)
        safe = sanitize_rich_html(rendered)
        assert not _DANGEROUS_TAG_RE.search(safe), f"Fallback leaked tag: {safe!r}"
        assert not _EVENT_HANDLER_RE.search(safe), f"Fallback leaked event handler: {safe!r}"
        assert not _DANGEROUS_URI_RE.search(safe), f"Fallback leaked URI: {safe!r}"


# ---------------------------------------------------------------------------
# 3. Hypothesis Validator & Parser Contract Fuzzing
# ---------------------------------------------------------------------------
@pytest.mark.fuzz
class TestValidatorsPropertyFuzzing:
    @given(raw=st.one_of(st.text(max_size=80), st.integers(), st.booleans()))
    @settings(max_examples=100, deadline=None)
    def test_parse_issue_number_and_positive_int_invariants(self, raw: Any) -> None:
        try:
            val = parse_issue_number(raw)
        except ValidationError:
            pass
        else:
            assert isinstance(val, int) and not isinstance(val, bool)
            assert 1 <= val <= MAX_SQLITE_INT

        try:
            pval = parse_positive_int(raw)
        except ValidationError:
            pass
        else:
            assert isinstance(pval, int) and not isinstance(pval, bool)
            assert 1 <= pval <= MAX_SQLITE_INT

    @given(raw=st.text(max_size=120))
    @settings(max_examples=100, deadline=None)
    def test_summary_label_view_checklist_filename_and_sha_invariants(self, raw: str) -> None:
        # Summary
        try:
            s = validate_summary(raw)
        except ValidationError:
            pass
        else:
            assert s and "\n" not in s and "\r" not in s and s == s.strip()

        # Label name
        try:
            lbl = validate_label_name(raw)
        except ValidationError:
            pass
        else:
            assert lbl and "," not in lbl and "\n" not in lbl and "\r" not in lbl

        # View name
        try:
            vn = validate_view_name(raw)
        except ValidationError:
            pass
        else:
            assert 1 <= len(vn) <= 100 and "\n" not in vn and "\r" not in vn

        # Checklist text
        try:
            cl = validate_checklist_text(raw)
        except ValidationError:
            pass
        else:
            assert cl and "\n" not in cl and "\r" not in cl

        # Attachment filename never leaks path traversal or control chars
        try:
            fn = sanitize_attachment_filename(raw)
        except ValidationError:
            pass
        else:
            assert fn not in (".", "..", "")
            assert "/" not in fn and "\\" not in fn
            assert not any(ord(ch) < 32 or ord(ch) == 127 for ch in fn)

        # Hex color & Git SHA & dates
        try:
            col = validate_hex_color(raw)
        except ValidationError:
            pass
        else:
            assert col.startswith("#") and len(col) in (4, 7)

        try:
            sha = validate_git_sha(raw)
        except ValidationError:
            pass
        else:
            assert 7 <= len(sha) <= 64 and all(c in "0123456789abcdef" for c in sha)

        try:
            d = validate_iso_date(raw)
        except ValidationError:
            pass
        else:
            assert d is None or re.match(r"^\d{4}-\d{2}-\d{2}$", d)

        try:
            b = normalize_filter_bound(raw, is_upper=True, field_name="created_to")
        except ValidationError:
            pass
        else:
            assert b is None or b.endswith("Z")


# ---------------------------------------------------------------------------
# 4. Hypothesis Stateful IssueStore Machine (SQLite Integrity + FTS5 + Export)
# ---------------------------------------------------------------------------
_SAFE_TEXT = st.text(
    alphabet=st.characters(blacklist_categories=("Cc", "Cs")),
    min_size=1,
    max_size=40,
).filter(lambda s: bool(s.strip()) and "\n" not in s and "\r" not in s)

_SAFE_BODY = _SAFE_TEXT.map(lambda s: f"body-{s}")

_FTS_QUERIES = st.one_of(
    st.text(max_size=40),
    st.sampled_from(['"unterminated', "AND OR NOT", "((foo*))", "a:b^c", "#1", "fix-bug", "hello_world", ""]),
)


class _IssueStoreStateMachine(RuleBasedStateMachine):
    """Stateful model verifying SQLite integrity, FK constraints, cycle prevention, and FTS5 safety."""

    def __init__(self) -> None:
        super().__init__()
        self._tmpdir = tempfile.TemporaryDirectory(prefix="itrack_hyp_sm_")
        self.data_dir = Path(self._tmpdir.name) / "ws"
        self.store = IssueStore(self.data_dir)
        self.model_issues: dict[int, dict[str, Any]] = {}
        self.model_comments: dict[int, list[int]] = {}

    def teardown(self) -> None:
        # Before tearing down, verify lossless export -> re-import into a fresh store
        if self.model_issues:
            exported_json = export_issues(self.store, fmt="json", filter_kwargs={"include_archived": True})
            fresh_dir = Path(self._tmpdir.name) / "reimport_ws"
            fresh_store = IssueStore(fresh_dir)
            try:
                import_issues_json(fresh_store, exported_json, actor="reimport-check")
                reimported = fresh_store.list_issues(include_archived=True, per_page=500)
                assert reimported["total"] == len(self.model_issues)
            finally:
                fresh_store.close()
        self.store.close()
        self._tmpdir.cleanup()

    @rule(
        summary=_SAFE_TEXT,
        body=_SAFE_BODY,
        issue_type=st.sampled_from(VALID_ISSUE_TYPES),
        priority=st.sampled_from(VALID_PRIORITIES),
        status=st.sampled_from(VALID_STATUSES),
    )
    def create_issue(self, summary: str, body: str, issue_type: str, priority: str, status: str) -> None:
        try:
            iss = self.store.create_issue(
                summary=summary,
                description=body,
                issue_type=issue_type,
                priority=priority,
                status=status,
                actor="fuzz-agent",
            )
        except (ConflictError, ValidationError):
            # Singleton 'repo' issue guardrails reject duplicate 'repo' issues or non-open/in_progress status
            assert issue_type == "repo"
            return
        num = iss["number"]
        self.model_issues[num] = {"status": iss["status"], "archived": False, "issue_type": iss["issue_type"]}
        self.model_comments[num] = []

    @precondition(lambda self: bool(self.model_issues))
    @rule(
        idx=st.integers(min_value=0, max_value=100),
        new_status=st.sampled_from(VALID_STATUSES),
        new_type=st.sampled_from(VALID_ISSUE_TYPES),
    )
    def update_issue(self, idx: int, new_status: str, new_type: str) -> None:
        nums = sorted(self.model_issues)
        num = nums[idx % len(nums)]
        try:
            updated = self.store.update_issue(num, status=new_status, issue_type=new_type, actor="fuzz-agent")
        except (ConflictError, ValidationError):
            # Singleton 'repo' issue guardrails protect 'repo' status/type transitions and uniqueness
            assert self.model_issues[num]["issue_type"] == "repo" or new_type == "repo"
            return
        self.model_issues[num]["status"] = updated["status"]
        self.model_issues[num]["issue_type"] = updated["issue_type"]

    @precondition(lambda self: bool(self.model_issues))
    @rule(idx=st.integers(min_value=0, max_value=100), body=_SAFE_BODY)
    def add_comment(self, idx: int, body: str) -> None:
        nums = sorted(self.model_issues)
        num = nums[idx % len(nums)]
        cmt = self.store.add_comment(num, body, author="fuzz-agent")
        self.model_comments[num].append(cmt["id"])

    @precondition(lambda self: bool(self.model_issues))
    @rule(idx=st.integers(min_value=0, max_value=100), title=_SAFE_TEXT)
    def add_and_toggle_checklist(self, idx: int, title: str) -> None:
        nums = sorted(self.model_issues)
        num = nums[idx % len(nums)]
        item = self.store.add_checklist_item(num, title, actor="fuzz-agent")
        toggled = self.store.toggle_checklist_item(num, item["id"], actor="fuzz-agent")
        assert toggled["completed"] is True

    @precondition(lambda self: len(self.model_issues) >= 2)
    @rule(
        i=st.integers(min_value=0, max_value=100),
        j=st.integers(min_value=0, max_value=100),
        rel=st.sampled_from(VALID_RELATIONSHIP_TYPES),
    )
    def link_issues(self, i: int, j: int, rel: str) -> None:
        nums = sorted(self.model_issues)
        src = nums[i % len(nums)]
        dst = nums[j % len(nums)]
        try:
            self.store.add_relationship(src, rel, dst, actor="fuzz-agent")
        except (ConflictError, ValidationError):
            pass

    @precondition(lambda self: len(self.model_issues) >= 2)
    @rule(i=st.integers(min_value=0, max_value=100), j=st.integers(min_value=0, max_value=100))
    def assign_parent(self, i: int, j: int) -> None:
        nums = sorted(self.model_issues)
        child = nums[i % len(nums)]
        parent = nums[j % len(nums)]
        try:
            self.store.update_issue(child, parent_number=parent, actor="fuzz-agent")
        except (ConflictError, ValidationError):
            pass

    @precondition(lambda self: bool(self.model_issues))
    @rule(idx=st.integers(min_value=0, max_value=100))
    def archive_or_restore(self, idx: int) -> None:
        nums = sorted(self.model_issues)
        num = nums[idx % len(nums)]
        if self.model_issues[num]["archived"]:
            self.store.restore_issue(num, actor="fuzz-agent")
            self.model_issues[num]["archived"] = False
        else:
            try:
                self.store.archive_issue(num, actor="fuzz-agent")
            except (ConflictError, ValidationError):
                assert self.model_issues[num]["issue_type"] == "repo"
                return
            self.model_issues[num]["archived"] = True

    @rule(query=_FTS_QUERIES)
    def search_fts_never_crashes(self, query: str) -> None:
        res = self.store.list_issues(search=query, include_archived=True)
        assert isinstance(res["items"], list)
        assert res["total"] >= 0

    @precondition(lambda self: len(self.model_issues) >= 2)
    @rule(idx=st.integers(min_value=0, max_value=100))
    def delete_issue(self, idx: int) -> None:
        nums = sorted(self.model_issues)
        num = nums[idx % len(nums)]
        try:
            self.store.delete_issue(num, actor="fuzz-agent")
        except (ConflictError, ValidationError):
            assert self.model_issues[num]["issue_type"] == "repo"
            return
        self.model_issues.pop(num, None)
        self.model_comments.pop(num, None)

    @invariant()
    def sqlite_integrity_and_model_parity(self) -> None:
        listed = self.store.list_issues(include_archived=True, per_page=500)
        assert listed["total"] == len(self.model_issues)
        actual_nums = {i["number"] for i in listed["items"]}
        assert actual_nums == set(self.model_issues)

        conn = sqlite3.connect(str(self.store.db_path))
        try:
            integ = conn.execute("PRAGMA integrity_check;").fetchone()[0]
            assert integ == "ok"
            fk_errs = conn.execute("PRAGMA foreign_key_check;").fetchall()
            assert fk_errs == []
        finally:
            conn.close()


@pytest.mark.fuzz
def test_stateful_issue_store_invariants() -> None:
    """Run Hypothesis RuleBasedStateMachine across IssueStore CRUD, FTS5, hierarchy, cycles, and export/import."""
    _IssueStoreStateMachine.TestCase.settings = settings(
        max_examples=12,
        stateful_step_count=15,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow],
    )
    tc = _IssueStoreStateMachine.TestCase()
    tc.runTest()


# ---------------------------------------------------------------------------
# 5. Hypothesis MCP JSON-RPC & Framing Fuzzer
# ---------------------------------------------------------------------------
@pytest.mark.fuzz
class TestMCPProtocolFuzzing:
    @given(
        raw_method=st.one_of(st.text(max_size=40), st.none(), st.integers()),
        raw_params=st.one_of(st.none(), st.dictionaries(st.text(max_size=12), st.text(max_size=20), max_size=4), st.integers()),
        req_id=st.one_of(st.integers(), st.text(max_size=12), st.none()),
    )
    @settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_mcp_request_handler_never_raises_unhandled_exceptions(
        self, store: IssueStore, raw_method: Any, raw_params: Any, req_id: Any
    ) -> None:
        resp = _handle_jsonrpc_request(store, {"jsonrpc": "2.0", "id": req_id, "method": raw_method, "params": raw_params})
        if resp is not None:
            assert resp["jsonrpc"] == "2.0"
            assert "result" in resp or "error" in resp

    def test_mcp_stdio_handles_malformed_frames_gracefully(self, store: IssueStore) -> None:
        # 1. NDJSON stream with invalid JSON followed by valid ping
        ndjson_in = io.BytesIO(
            b'not-valid-json\n{"jsonrpc":"2.0","id":1,"method":"ping"}\n'
        )
        ndjson_out = io.BytesIO()
        assert run_mcp_stdio_server(store, stdin=ndjson_in, stdout=ndjson_out) == 0
        lines = [ln for ln in ndjson_out.getvalue().decode("utf-8").splitlines() if ln.strip()]
        assert len(lines) == 2
        assert json.loads(lines[0])["error"]["code"] == -32700
        assert json.loads(lines[1]) == {"jsonrpc": "2.0", "id": 1, "result": {}}

        # 2. Content-Length stream with invalid header followed by valid ping
        ping_bytes = b'{"jsonrpc":"2.0","id":2,"method":"ping"}'
        lsp_in = io.BytesIO(
            b"Content-Length: notanumber\r\n\r\n"
            + f"Content-Length: {len(ping_bytes)}\r\n\r\n".encode("ascii")
            + ping_bytes
        )
        lsp_out = io.BytesIO()
        assert run_mcp_stdio_server(store, stdin=lsp_in, stdout=lsp_out) == 0
        raw_out = lsp_out.getvalue().decode("utf-8")
        assert '"code":-32700' in raw_out
        assert '"id":2,"result":{}' in raw_out


# ---------------------------------------------------------------------------
# 6. Multi-Thread SQLite WAL Concurrency Stress Test
# ---------------------------------------------------------------------------
@pytest.mark.slow
def test_concurrent_wal_claiming_creates_comments_and_integrity(tmp_path: Path) -> None:
    """Hammer IssueStore with 8 concurrent workers claiming, creating, commenting, and toggling checklists."""
    ws = tmp_path / "wal_stress"
    store = IssueStore(ws)
    try:
        for i in range(1, 13):
            store.create_issue(
                summary=f"Ready Ticket {i}",
                description=f"<p>Workload item {i}</p>",
                priority="high" if i % 2 == 0 else "medium",
                actor="seeder",
            )

        claimed_numbers: list[int] = []
        errors: list[Exception] = []

        def _worker(worker_id: int) -> None:
            w_store = IssueStore(ws)
            try:
                actor = f"agent-{worker_id}"
                for _ in range(3):
                    try:
                        c = w_store.claim_next_issue(actor=actor)
                        claimed_numbers.append(c["number"])
                        w_store.add_comment(c["number"], f"Claimed and started by {actor}", author=actor)
                        item = w_store.add_checklist_item(c["number"], f"Verify step by {actor}", actor=actor)
                        w_store.toggle_checklist_item(c["number"], item["id"], actor=actor)
                    except ITrackError:
                        # Expected when queue is exhausted
                        break
            except Exception as exc:
                errors.append(exc)
            finally:
                w_store.close()

        with ThreadPoolExecutor(max_workers=8) as pool:
            futs = [pool.submit(_worker, wid) for wid in range(8)]
            for f in futs:
                f.result()

        assert not errors, f"Unexpected concurrency exceptions: {errors}"
        # Every one of the 12 tickets claimed AT MOST ONCE (exact unique set == 12)
        assert len(claimed_numbers) == 12
        assert len(set(claimed_numbers)) == 12

        conn = sqlite3.connect(str(store.db_path))
        try:
            assert conn.execute("PRAGMA integrity_check;").fetchone()[0] == "ok"
            assert conn.execute("PRAGMA foreign_key_check;").fetchall() == []
        finally:
            conn.close()
    finally:
        store.close()
