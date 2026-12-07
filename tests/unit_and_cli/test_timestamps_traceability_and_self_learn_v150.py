"""Spec-anchored tests for v1.5.0: #8 timestamps, #9 triage-first go-ahead, #10 comment traceability, #11 testing setup."""

from __future__ import annotations

import json
import re
import sqlite3
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from itrack_core import (
    VALID_RELEASE_STATUSES,
    ValidationError,
    build_options_payload,
    build_self_learn_payload,
    derive_github_traceability_urls,
    export_issues,
    format_timestamp_seconds,
    import_issues_json,
    inspect_git_head,
    parse_github_repo_url,
    render_options_manual,
    render_self_learn_prompt,
    validate_optional_url,
)
from itrack_core.mcp_server import _handle_jsonrpc_request
from itrack_core.storage import IssueStore
from tests.unit_and_cli.conftest import CLIRunner

_TS_SEC_RE = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} UTC")


def _init_temp_git_repo(repo: Path, *, remote_url: str | None = None, tag: str | None = None) -> str:
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main", str(repo)], check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test Author"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True, capture_output=True)
    (repo / "README.md").write_text("hello\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "Initial commit (Refs #1)"], cwd=repo, check=True, capture_output=True)
    if remote_url:
        subprocess.run(["git", "remote", "add", "origin", remote_url], cwd=repo, check=True, capture_output=True)
    if tag:
        subprocess.run(["git", "tag", "-a", tag, "-m", f"Release {tag}"], cwd=repo, check=True, capture_output=True)
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()


class TestSecondPrecisionTimestampsV150:
    """Verify #8: second-precision UTC timestamps recorded and displayed across CLI & sub-resources."""

    def test_format_timestamp_seconds_and_url_validators(self) -> None:
        assert format_timestamp_seconds("2026-12-07T06:43:51.143041Z") == "2026-12-07 06:43:51 UTC"
        assert format_timestamp_seconds("2026-12-07T12:13:51+05:30") == "2026-12-07 06:43:51 UTC"
        assert format_timestamp_seconds(None) == "-"
        assert format_timestamp_seconds("") == "-"

        assert validate_optional_url("https://github.com/ddastoor/itrack/commit/abc1234", "commit_url") == (
            "https://github.com/ddastoor/itrack/commit/abc1234"
        )
        assert validate_optional_url("  ", "commit_url") is None
        for bad_url in ("javascript:alert(1)", "data:text/html,hi", "ftp://example.com", "https://a\nb"):
            with pytest.raises(ValidationError):
                validate_optional_url(bad_url, "commit_url")

    def test_cli_human_outputs_show_second_precision_timestamps_everywhere(
        self, cli_runner: CLIRunner, tmp_path: Path
    ) -> None:
        cli_runner.run_json("create", "--summary", "Alpha Target", "--description", "First issue", "--checklist", "Step one")
        cli_runner.run_json("create", "--summary", "Beta Target", "--description", "Second issue")
        cli_runner.run_json("check", "1", "1")
        cli_runner.run_json("link", "add", "1", "blocks", "2")
        sample_file = tmp_path / "notes.txt"
        sample_file.write_text("attachment body", encoding="utf-8")
        cli_runner.run_json("attachment", "add", "1", str(sample_file))
        cli_runner.run_json("commit", "link", "1", "abcdef1234567890abcdef1234567890abcdef12", "--subject", "Fix #1")
        cli_runner.run_json("comment", "add", "1", "--author", "alice", "--body", "Progress note")

        for cmd_args in (
            ("list",),
            ("show", "1"),
            ("checklist", "list", "1"),
            ("attachment", "list", "1"),
            ("link", "list", "1"),
            ("commit", "list", "1"),
            ("comment", "list", "1"),
            ("comment", "show", "C-1"),
            ("history", "1"),
            ("events",),
        ):
            out = cli_runner.run_ok(*cmd_args).stdout
            assert _TS_SEC_RE.search(out), f"Missing second-precision UTC timestamp in `{cmd_args}` output:\n{out}"


class TestCommentCommitReleaseTraceabilityV150:
    """Verify #10: GitHub URL derivation, schema migration, CLI/API/MCP parity, FTS search, and export/import."""

    def test_github_url_parsing_and_local_fallback(self, tmp_path: Path) -> None:
        assert parse_github_repo_url("https://github.com/ddastoor/itrack.git") == "https://github.com/ddastoor/itrack"
        assert parse_github_repo_url("git@github.com:ddastoor/itrack.git") == "https://github.com/ddastoor/itrack"
        assert parse_github_repo_url("ssh://git@github.com/ddastoor/itrack") == "https://github.com/ddastoor/itrack"
        assert parse_github_repo_url("https://gitlab.com/org/repo.git") is None
        assert parse_github_repo_url(None) is None

        c_url, r_url = derive_github_traceability_urls(
            "git@github.com:ddastoor/itrack.git",
            commit_sha="deadbeef1234",
            release_tag="v1.5.0",
        )
        assert c_url == "https://github.com/ddastoor/itrack/commit/deadbeef1234"
        assert r_url == "https://github.com/ddastoor/itrack/releases/tag/v1.5.0"

        # Local-only repo (no remote): graceful fallback
        local_repo = tmp_path / "local-repo"
        local_sha = _init_temp_git_repo(local_repo)
        head_local = inspect_git_head(local_repo)
        assert head_local["available"] is True
        assert head_local["commit_sha"] == local_sha
        assert head_local["git_branch"] == "main"
        assert head_local["release_status"] == "local_only"
        assert head_local["commit_url"] is None
        assert head_local["release_url"] is None

        # GitHub-hosted tagged repo: auto-derives URLs & tagged status
        gh_repo = tmp_path / "gh-repo"
        gh_sha = _init_temp_git_repo(gh_repo, remote_url="https://github.com/ddastoor/itrack.git", tag="v1.5.0")
        head_gh = inspect_git_head(gh_repo)
        assert head_gh["available"] is True
        assert head_gh["commit_sha"] == gh_sha
        assert head_gh["release_tag"] == "v1.5.0"
        assert head_gh["release_status"] == "tagged"
        assert head_gh["commit_url"] == f"https://github.com/ddastoor/itrack/commit/{gh_sha}"
        assert head_gh["release_url"] == "https://github.com/ddastoor/itrack/releases/tag/v1.5.0"

    def test_sqlite_schema_migration_preserves_legacy_comments(self, tmp_path: Path) -> None:
        """High-risk persistence test: opening a pre-v1.5.0 DB adds traceability columns without data loss."""
        ws = tmp_path / "legacy-ws"
        store1 = IssueStore(ws)
        store1.create_issue(summary="Legacy issue", description="Legacy body")
        c1 = store1.add_comment(1, "Pre-migration comment", author="alice")
        store1.close()

        # Simulate a legacy v1.4.0 DB by rebuilding `comments` table without the 6 new columns
        db_path = ws / "itrack.db"
        conn = sqlite3.connect(str(db_path))
        conn.executescript(
            """
            PRAGMA foreign_keys = OFF;
            CREATE TABLE comments_legacy (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                issue_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE,
                author TEXT NOT NULL,
                body TEXT NOT NULL,
                body_text TEXT NOT NULL,
                images_json TEXT NOT NULL DEFAULT '[]',
                is_edited INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            INSERT INTO comments_legacy (id, issue_number, author, body, body_text, images_json, is_edited, created_at, updated_at)
            SELECT id, issue_number, author, body, body_text, images_json, is_edited, created_at, updated_at FROM comments;
            DROP TABLE comments;
            ALTER TABLE comments_legacy RENAME TO comments;
            PRAGMA foreign_keys = ON;
            """
        )
        conn.commit()
        conn.close()

        # Re-open with IssueStore: automatic migration must add all 6 columns and preserve c1
        store2 = IssueStore(ws)
        try:
            migrated = store2.get_comment(1, c1["id"])
            assert migrated["body_text"] == "Pre-migration comment"
            assert migrated["commit_sha"] is None
            assert migrated["release_status"] is None

            # Can now update traceability metadata on the migrated comment
            updated = store2.update_comment(
                1,
                c1["id"],
                None,
                commit_sha="1234567890abcdef1234567890abcdef12345678",
                git_branch="main",
                release_tag="v1.5.0",
                release_status="released",
            )
            assert updated["commit_sha"] == "1234567890abcdef1234567890abcdef12345678"
            assert updated["release_tag"] == "v1.5.0"
            assert updated["release_status"] == "released"
        finally:
            store2.close()

    def test_comment_traceability_cli_api_mcp_search_and_export_import_parity(
        self, cli_runner: CLIRunner, api_client: TestClient, store: IssueStore, tmp_path: Path
    ) -> None:
        gh_repo = tmp_path / "trace-repo"
        head_sha = _init_temp_git_repo(gh_repo, remote_url="https://github.com/ddastoor/itrack.git", tag="v1.5.0")

        cli_runner.run_json("create", "--summary", "Release Trace Issue", "--description", "Track commit & release")

        # 1. CLI comment add with --auto-git + override --release-status released
        c1 = cli_runner.run_json(
            "comment",
            "add",
            "1",
            "--author",
            "antigravity",
            "--body",
            "Shipped initial milestone; all unit checks passed.",
            "--auto-git",
            "--repo",
            str(gh_repo),
            "--release-status",
            "released",
        )
        assert c1["commit_sha"] == head_sha
        assert c1["git_branch"] == "main"
        assert c1["release_tag"] == "v1.5.0"
        assert c1["release_status"] == "released"
        assert c1["commit_url"] == f"https://github.com/ddastoor/itrack/commit/{head_sha}"
        assert c1["release_url"] == "https://github.com/ddastoor/itrack/releases/tag/v1.5.0"

        # CLI human output displays traceability
        show_human = cli_runner.run_ok("comment", "show", f"C-{c1['id']}").stdout
        assert head_sha in show_human
        assert "v1.5.0" in show_human
        assert "[released]" in show_human

        # 2. REST API GET /api/git-head + comment POST/PATCH parity
        head_resp = api_client.get("/api/git-head", params={"repo_path": str(gh_repo)})
        assert head_resp.status_code == 200
        assert head_resp.json()["commit_sha"] == head_sha

        c2_resp = api_client.post(
            "/api/issues/1/comments",
            json={
                "body": "Follow-up sync point via API.",
                "author": "antigravity",
                "auto_git": True,
                "repo_path": str(gh_repo),
            },
        )
        assert c2_resp.status_code == 201
        c2 = c2_resp.json()
        assert c2["commit_sha"] == head_sha
        assert c2["release_status"] == "tagged"

        patch_resp = api_client.patch(
            f"/api/issues/1/comments/{c2['id']}",
            json={"release_status": "released"},
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["release_status"] == "released"
        assert patch_resp.json()["commit_sha"] == head_sha

        # 3. Search by commit SHA and release tag (FTS5 issue search + comment search)
        found_issue = cli_runner.run_json("search", head_sha[:12])
        assert [it["number"] for it in found_issue["items"]] == [1]
        found_cmts = cli_runner.run_json("comment", "list", "--all", "--search", "v1.5.0")
        assert len(found_cmts["items"]) == 2

        # 4. MCP itrack_git_head + itrack_add_comment with traceability
        mcp_head = _handle_jsonrpc_request(
            store,
            {
                "jsonrpc": "2.0",
                "id": 20,
                "method": "tools/call",
                "params": {"name": "itrack_git_head", "arguments": {"repo_path": str(gh_repo)}},
            },
        )
        assert mcp_head is not None and head_sha in mcp_head["result"]["content"][0]["text"]
        mcp_add = _handle_jsonrpc_request(
            store,
            {
                "jsonrpc": "2.0",
                "id": 21,
                "method": "tools/call",
                "params": {
                    "name": "itrack_add_comment",
                    "arguments": {
                        "issue_number": 1,
                        "body": "MCP milestone comment",
                        "auto_git": True,
                        "repo_path": str(gh_repo),
                    },
                },
            },
        )
        assert mcp_add is not None and head_sha in mcp_add["result"]["content"][0]["text"]

        # 5. Lossless JSON export -> fresh store import + Markdown export traceability
        exported_json = export_issues(store, fmt="json")
        exported_md = export_issues(store, fmt="markdown")
        assert head_sha in exported_md
        assert "v1.5.0" in exported_md

        dest_store = IssueStore(tmp_path / "reimported-ws")
        try:
            imp = import_issues_json(dest_store, json.loads(exported_json))
            assert imp["imported_count"] == 1
            reimported_issue = dest_store.get_issue(1)
            c0 = reimported_issue["comments"][0]
            assert c0["commit_sha"] == head_sha
            assert c0["git_branch"] == "main"
            assert c0["release_tag"] == "v1.5.0"
            assert c0["release_status"] == "released"
            assert c0["commit_url"] == f"https://github.com/ddastoor/itrack/commit/{head_sha}"
            assert c0["release_url"] == "https://github.com/ddastoor/itrack/releases/tag/v1.5.0"
        finally:
            dest_store.close()


class TestSelfLearnTriageGoAheadAndTestingSetupV150:
    """Verify #9 (triage-first & go-ahead), #10 (chronological traceability), and #11 (host testing setup)."""

    def test_self_learn_and_options_contain_v150_rules_and_enums(self) -> None:
        sl_payload = build_self_learn_payload()
        sl_text = render_self_learn_prompt()
        opts_payload = build_options_payload()
        opts_text = render_options_manual()

        assert opts_payload["enums"]["release_statuses"] == list(VALID_RELEASE_STATUSES)
        for flag in ("--auto-git", "--commit-sha", "--release-tag", "--release-status"):
            assert flag in opts_text
            assert flag in sl_text

        rules = sl_payload["rules"]
        for key in (
            "triage_first_wait_for_go_ahead",
            "commit_and_release_traceability",
            "host_project_testing_setup",
        ):
            assert key in rules and isinstance(rules[key], str) and rules[key].strip()

        for phrase in (
            "TRIAGE FIRST & WAIT FOR USER GO-AHEAD",
            "Do NOT immediately start implementing new or updated user change requests",
            "explicit go-ahead before starting work",
            "Chronological `[SYNC-POINT]`, Exact Git Commit Hash & GitHub Release Traceability on Comments",
            "never overwrite past commit checkpoints",
            "plain-English summary of exact repo state",
            "Ensure Host-Project Testing Tools Are Installed",
            "second-precision UTC timestamps",
        ):
            assert phrase in sl_text, f"Missing '{phrase}' in --self-learn prompt"
