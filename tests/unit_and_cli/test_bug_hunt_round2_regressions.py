"""Round 2 regression tests covering unit, storage, exporter, API, CLI, and server entrypoint fixes."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import itrack_core.richtext as richtext_mod
from itrack_core.exporter import export_issues, import_issues_json
from itrack_core.models import ValidationError, normalize_filter_bound, normalize_timestamp_utc
from itrack_core.richtext import (
    _fallback_markdown_to_html,
    extract_visible_text_and_images,
    markdown_or_html_to_safe_html,
    render_rich_html_for_cli,
    validate_mandatory_rich_text,
)
from itrack_core.storage import IssueStore
from tests.unit_and_cli.conftest import CLIRunner, REPO_ROOT


class TestFallbackMarkdownParserNoHang:
    """Bug 1: Non-heading `#` lines must parse as paragraphs without hanging in stdlib fallback."""

    def test_fallback_markdown_handles_non_heading_hash_lines_without_hang(
        self, monkeypatch: pytest.MonkeyPatch, store: IssueStore
    ) -> None:
        monkeypatch.setattr(richtext_mod, "_MD_ENGINE", None)

        samples = [
            "#1 failed",
            "#tag",
            "##",
            "###   ",
            "####### seven hashes",
        ]
        for sample in samples:
            raw_html = _fallback_markdown_to_html(sample)
            assert "<p>" in raw_html
            assert sample.strip() in raw_html

            safe_html = markdown_or_html_to_safe_html(sample)
            assert sample.strip() in safe_html

            validated_html, search_text, _ = validate_mandatory_rich_text(sample)
            assert "<p>" in validated_html
            assert sample.strip() in search_text

        mixed = "Intro\n#1 failed\n##\n# Real Heading\n- bullet\n####### h7\n#2 ref"
        mixed_html = markdown_or_html_to_safe_html(mixed)
        assert "<h1>Real Heading</h1>" in mixed_html
        assert "<ul><li>bullet</li></ul>" in mixed_html
        assert "#1 failed" in mixed_html
        assert "##" in mixed_html
        assert "####### h7" in mixed_html
        assert "#2 ref" in mixed_html

        created = store.create_issue(summary="Fallback hash test", description="#12 blocker\n##\n####### extra")
        assert "#12 blocker" in created["description_text"]

    def test_fallback_markdown_terminates_fast_in_isolated_subprocess(self) -> None:
        script = (
            "import itrack_core.richtext as rt; "
            "rt._MD_ENGINE = None; "
            "out = rt.markdown_or_html_to_safe_html('#1 failed\\n#bug\\n##\\n####### too deep'); "
            "assert '#1 failed' in out and '####### too deep' in out"
        )
        proc = subprocess.run(
            [sys.executable, "-B", "-c", script],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=5,
        )
        assert proc.returncode == 0, f"STDERR={proc.stderr}"


class TestCommonMarkBlockquoteCliRendering:
    """Bug 2: CommonMark blockquotes must render cleanly without spurious blank `>` prefix lines."""

    def test_blockquote_cli_rendering_clean_across_markdown_and_raw_html(
        self, monkeypatch: pytest.MonkeyPatch, cli_runner: CLIRunner
    ) -> None:
        md_quote = "> Line 1\n> Line 2"
        rendered = render_rich_html_for_cli(markdown_or_html_to_safe_html(md_quote))
        assert rendered == "> Line 1\n> Line 2"

        assert render_rich_html_for_cli(markdown_or_html_to_safe_html("> Single line")) == "> Single line"
        assert (
            render_rich_html_for_cli(markdown_or_html_to_safe_html("> Para 1\n>\n> Para 2"))
            == "> Para 1\n> Para 2"
        )
        assert render_rich_html_for_cli("<blockquote>\n<p>Para 1</p>\n<p>Para 2</p>\n</blockquote>") == "> Para 1\n> Para 2"
        assert (
            render_rich_html_for_cli("<blockquote>\n<p>Line A<br />\nLine B<br />\nLine C</p>\n</blockquote>")
            == "> Line A\n> Line B\n> Line C"
        )
        assert (
            render_rich_html_for_cli(markdown_or_html_to_safe_html("Before\n\n> Line 1\n> Line 2\n\nAfter"))
            == "Before\n\n> Line 1\n> Line 2\n\nAfter"
        )

        # Fallback stdlib parser must produce the exact same clean CLI rendering
        monkeypatch.setattr(richtext_mod, "_MD_ENGINE", None)
        assert render_rich_html_for_cli(markdown_or_html_to_safe_html(md_quote)) == "> Line 1\n> Line 2"

        # End-to-end CLI show output check
        cli_runner.run_json("create", "--summary", "Quote check", "--description", md_quote)
        show_human = cli_runner.run_ok("show", "1")
        assert "> Line 1\n> Line 2" in show_human.stdout
        assert "> \n> \n" not in show_human.stdout


class TestExternalAssetIsolation:
    """Bug 3: External URLs ending in /api/assets/<id> and untrusted data-asset-id must stay isolated."""

    def test_extract_visible_text_and_images_anchors_local_asset_paths(self) -> None:
        cases = [
            ('<img src="https://evil.com/api/assets/secret.png" data-asset-id="secret.png" alt="ext" />', "url", None),
            ('<img src="http://localhost:9000/api/assets/secret.png" data-asset-id="secret.png" />', "url", None),
            ('<img src="//evil.com/api/assets/secret.png" data-asset-id="secret.png" />', "url", None),
            ('<img src="/evil/api/assets/secret.png" data-asset-id="secret.png" />', "url", None),
            ('<img src="https://evil.com/x.png" data-asset-id="local_id.png" alt="spoof" />', "url", None),
            ('<img src="data:image/png;base64,iVBORw0KGgo=" data-asset-id="local_id.png" alt="data" />', "data_uri", None),
            ('<img src="/api/assets/real_123.png" alt="local" />', "asset", "real_123.png"),
        ]
        for html_in, expected_kind, expected_aid in cases:
            _, images = extract_visible_text_and_images(html_in)
            assert len(images) == 1
            assert images[0]["kind"] == expected_kind
            assert images[0]["asset_id"] == expected_aid

    def test_exporter_and_cleanup_ignore_external_api_assets_urls(
        self, tmp_path: Path, store: IssueStore, png_bytes: bytes
    ) -> None:
        asset = store.save_asset(png_bytes, "real.png", "image/png")
        aid = asset["asset_id"]
        assert (store.assets_dir / aid).is_file()

        i1 = store.create_issue(
            summary="Real local asset owner",
            description=f'<p><img src="/api/assets/{aid}" data-asset-id="{aid}" alt="real" /></p>',
        )
        i2 = store.create_issue(
            summary="External URL impersonator",
            description=f'<p><img src="https://evil.com/api/assets/{aid}" data-asset-id="{aid}" alt="ext" /></p>',
        )
        assert i2["description_images"][0]["kind"] == "url"
        assert i2["description_images"][0]["asset_id"] is None

        # Exporting issue #2 alone must NOT bundle the local asset
        exported_raw = export_issues(store, fmt="json", issue_number=i2["number"])
        exported_obj = json.loads(exported_raw)
        assert exported_obj["assets"] == []
        assert f"https://evil.com/api/assets/{aid}" in exported_obj["issues"][0]["description"]

        dest = IssueStore(tmp_path / "isolated_import_dest")
        try:
            imp = import_issues_json(dest, exported_raw)
            assert len(imp["issues"]) == 1
            assert list(dest.assets_dir.glob("*")) == []
            assert f"https://evil.com/api/assets/{aid}" in imp["issues"][0]["description"]
        finally:
            dest.close()

        # Deleting issue #1 (true owner) must delete the local asset file even though #2 mentions the URL
        store.delete_issue(i1["number"])
        assert not (store.assets_dir / aid).exists()


class TestTimestampExtremeTimezoneOverflow:
    """Bug 4: Extreme timezone offsets crossing year 1 / 9999 must raise ValidationError (400), never OverflowError."""

    @pytest.mark.parametrize(
        "bad_ts",
        [
            "0001-01-01T00:00:00+05:00",
            "9999-12-31T23:59:59-05:00",
        ],
    )
    def test_timestamp_validators_convert_overflow_to_validation_error(self, bad_ts: str) -> None:
        with pytest.raises(ValidationError):
            normalize_timestamp_utc(bad_ts, field_name="created_at")
        with pytest.raises(ValidationError):
            normalize_filter_bound(bad_ts, is_upper=False, field_name="created_from")
        with pytest.raises(ValidationError):
            normalize_filter_bound(bad_ts, is_upper=True, field_name="created_to")

    def test_api_and_cli_return_400_and_exit_1_on_extreme_timezone_offsets(
        self, api_client: TestClient, cli_runner: CLIRunner
    ) -> None:
        r1 = api_client.get("/api/issues", params={"created_from": "0001-01-01T00:00:00+05:00"})
        assert r1.status_code == 400
        assert r1.json()["error"] == "validation_error"

        r2 = api_client.get("/api/issues", params={"updated_to": "9999-12-31T23:59:59-05:00"})
        assert r2.status_code == 400
        assert r2.json()["error"] == "validation_error"

        r3 = api_client.post(
            "/api/import",
            json={
                "issues": [
                    {
                        "summary": "Overflow timestamp",
                        "description": "<p>Body</p>",
                        "created_at": "0001-01-01T00:00:00+05:00",
                    }
                ]
            },
        )
        assert r3.status_code == 400
        assert api_client.get("/api/issues").json()["total"] == 0

        cli_res = cli_runner.run("list", "--created-from", "0001-01-01T00:00:00+05:00", "--json")
        assert cli_res.returncode == 1
        assert cli_res.json()["ok"] is False


class TestSaveAssetNoOrphanOnFailure:
    """Bug 5: save_asset must not leave orphan files on disk if _begin_immediate or SQLite insert fails."""

    def test_save_asset_begin_immediate_and_insert_failures_leave_zero_orphans(
        self, monkeypatch: pytest.MonkeyPatch, store: IssueStore, png_bytes: bytes
    ) -> None:
        # 1. Failure in _begin_immediate before DB insert
        def _fail_begin() -> Any:
            raise sqlite3.OperationalError("simulated database is locked")

        monkeypatch.setattr(store, "_begin_immediate", _fail_begin)
        with pytest.raises(sqlite3.OperationalError):
            store.save_asset(png_bytes, "locked.png", "image/png")
        assert list(store.assets_dir.glob("*")) == []
        monkeypatch.undo()

        # 2. Failure during INSERT INTO assets after bytes were written to disk
        store._conn.execute(
            """
            CREATE TRIGGER abort_asset_insert
            BEFORE INSERT ON assets
            BEGIN
                SELECT RAISE(ABORT, 'simulated insert failure');
            END;
            """
        )
        try:
            with pytest.raises(sqlite3.DatabaseError):
                store.save_asset(png_bytes, "aborted.png", "image/png")
            assert list(store.assets_dir.glob("*")) == []
        finally:
            store._conn.execute("DROP TRIGGER IF EXISTS abort_asset_insert;")

        # 3. Normal save_asset succeeds afterwards
        saved = store.save_asset(png_bytes, "ok.png", "image/png")
        assert (store.assets_dir / saved["asset_id"]).is_file()


class TestSearchUnderscoreAndHashNumberAccuracy:
    """Bug 6: Search with underscores (`alpha_beta`) or `#N` (`#1`) must not suffer FTS5 false positives."""

    def test_search_alpha_beta_and_hash_one_across_store_api_and_cli(
        self, store: IssueStore, api_client: TestClient, cli_runner: CLIRunner
    ) -> None:
        # Note: store, api_client, and cli_runner fixtures share `data_dir` in this suite.
        store.create_issue(summary="First root item", description="<p>Baseline</p>")  # #1
        store.create_issue(summary="Contains alpha beta spaced", description="<p>No underscore</p>")  # #2
        store.create_issue(summary="Contains alpha_beta joined", description="<p>With underscore</p>")  # #3
        for idx in range(4, 10):
            store.create_issue(summary=f"Filler issue {idx}", description=f"<p>Filler {idx}</p>")
        store.create_issue(summary="Tenth ticket", description="<p>Item 10 details</p>")  # #10
        store.create_issue(summary="Eleventh item 11", description="<p>Details 11</p>")  # #11

        # Underscore token must NOT match space-separated "alpha beta"
        alpha_items = [it["number"] for it in store.list_issues(search="alpha_beta")["items"]]
        assert alpha_items == [3]

        # `#1` must match ONLY #1, not #10 or #11
        hash1_items = [it["number"] for it in store.list_issues(search="#1")["items"]]
        assert hash1_items == [1]

        # When #1 is archived (excluded), `#1` must return 0 matches instead of #10 or #11
        store.archive_issue(1)
        assert store.list_issues(search="#1")["total"] == 0
        store.restore_issue(1)

        # Multi-token search combines exact underscore + #N matching
        assert [it["number"] for it in store.list_issues(search="alpha_beta #3")["items"]] == [3]

        # REST API & CLI parity checks
        api_alpha = api_client.get("/api/issues", params={"search": "alpha_beta"})
        assert api_alpha.status_code == 200
        assert [it["number"] for it in api_alpha.json()["items"]] == [3]

        api_hash1 = api_client.get("/api/issues", params={"search": "#1"})
        assert api_hash1.status_code == 200
        assert [it["number"] for it in api_hash1.json()["items"]] == [1]

        cli_alpha = cli_runner.run_json("search", "alpha_beta")
        assert [it["number"] for it in cli_alpha["items"]] == [3]

        cli_hash1 = cli_runner.run_json("search", "#1")
        assert [it["number"] for it in cli_hash1["items"]] == [1]


class TestRestApiCommentAndBulkHardening:
    """Bugs 7, 8, 9: Comment PATCH status-only updates, actor/author atomicity, and bulk null enum rejection."""

    def test_patch_comment_status_only_and_validation(self, api_client: TestClient) -> None:
        assert api_client.post("/api/issues", json={"summary": "API host", "description": "<p>Body</p>"}).status_code == 201
        c_resp = api_client.post("/api/issues/1/comments", json={"body": "<p>Initial</p>", "author": "alice"})
        assert c_resp.status_code == 201

        # Status-only update omits body -> 200, preserves is_edited=False and original body
        st_only = api_client.patch("/api/issues/1/comments/1", json={"status": "in_progress"})
        assert st_only.status_code == 200
        assert st_only.json()["is_edited"] is False
        assert "<p>Initial</p>" in st_only.json()["body"]
        assert api_client.get("/api/issues/1").json()["status"] == "in_progress"

        # Status-only update with explicit actor records activity actor cleanly
        st_actor = api_client.patch("/api/issues/1/comments/1", json={"status": "resolved", "actor": "reviewer"})
        assert st_actor.status_code == 200
        assert st_actor.json()["is_edited"] is False
        assert api_client.get("/api/issues/1").json()["status"] == "resolved"
        history = api_client.get("/api/issues/1/history").json()["activity"]
        assert any(
            ev["event_type"] == "issue_updated"
            and ev["actor"] == "reviewer"
            and "status" in ev["summary"]
            and any(ch.get("field") == "status" and ch.get("new") == "resolved" for ch in ev.get("changes", []))
            for ev in history
        )

        # Explicit null body or empty payload must still fail 400
        assert api_client.patch("/api/issues/1/comments/1", json={"body": None}).status_code == 400
        assert api_client.patch("/api/issues/1/comments/1", json={"body": None, "status": "closed"}).status_code == 400
        assert api_client.patch("/api/issues/1/comments/1", json={}).status_code == 400

        # Updating both body and status sets is_edited=True and transitions status
        both = api_client.patch("/api/issues/1/comments/1", json={"body": "<p>Edited</p>", "status": "open"})
        assert both.status_code == 200
        assert both.json()["is_edited"] is True
        assert api_client.get("/api/issues/1").json()["status"] == "open"

    def test_comment_endpoints_are_atomic_when_actor_or_author_invalid_alongside_status(
        self, api_client: TestClient
    ) -> None:
        api_client.post("/api/issues", json={"summary": "Atomicity host", "description": "<p>Body</p>"})
        api_client.post("/api/issues/1/comments", json={"body": "<p>Baseline comment</p>", "author": "alice"})

        bad_actors: list[Any] = [123, True, {"bad": 1}, ["x"]]
        for bad in bad_actors:
            # 1. POST /comments
            r_add = api_client.post(
                "/api/issues/1/comments",
                json={"body": "<p>Should not commit</p>", "author": "bob", "status": "blocked", "actor": bad},
            )
            assert r_add.status_code == 400
            iss = api_client.get("/api/issues/1").json()
            assert len(iss["comments"]) == 1
            assert iss["status"] == "open"

            # 2. POST /comments/sync
            r_sync = api_client.post(
                "/api/issues/1/comments/sync",
                json={"body": "<p>Sync should not commit</p>", "status": "blocked", "actor": bad},
            )
            assert r_sync.status_code == 400
            iss = api_client.get("/api/issues/1").json()
            assert len(iss["comments"]) == 1
            assert iss["status"] == "open"

            # 3. PATCH /comments/{id}
            r_patch = api_client.patch(
                "/api/issues/1/comments/1",
                json={"body": "<p>Patch should not commit</p>", "status": "blocked", "actor": bad},
            )
            assert r_patch.status_code == 400
            iss = api_client.get("/api/issues/1").json()
            assert "<p>Baseline comment</p>" in iss["comments"][0]["body"]
            assert iss["comments"][0]["is_edited"] is False
            assert iss["status"] == "open"

            # 4. POST /comments/{id}/append
            r_app = api_client.post(
                "/api/issues/1/comments/1/append",
                json={"body": "<p>Append should not commit</p>", "status": "blocked", "actor": bad},
            )
            assert r_app.status_code == 400
            iss = api_client.get("/api/issues/1").json()
            assert "Append should not commit" not in iss["comments"][0]["body"]
            assert iss["comments"][0]["is_edited"] is False
            assert iss["status"] == "open"

        # Invalid author with valid body/status also rolls back cleanly
        r_bad_author = api_client.post(
            "/api/issues/1/comments",
            json={"body": "<p>No commit</p>", "author": ["alice"], "status": "resolved"},
        )
        assert r_bad_author.status_code == 400
        assert len(api_client.get("/api/issues/1").json()["comments"]) == 1
        assert api_client.get("/api/issues/1").json()["status"] == "open"

    def test_bulk_update_rejects_explicit_null_enum_fields(self, api_client: TestClient) -> None:
        api_client.post("/api/issues", json={"summary": "Bulk null target", "description": "<p>Body</p>"})

        for null_field in ("status", "priority", "issue_type", "type"):
            resp = api_client.post(
                "/api/issues/bulk",
                json={"action": "update", "issue_numbers": [1], null_field: None, "milestone": "m1"},
            )
            assert resp.status_code == 400, f"Expected 400 when {null_field}=null, got {resp.status_code}"
            assert api_client.get("/api/issues/1").json()["milestone"] is None

        # Explicit issue_type=null alongside valid type='bug' must NOT silently fall through to 'type'
        combo_resp = api_client.post(
            "/api/issues/bulk",
            json={"action": "update", "issue_numbers": [1], "issue_type": None, "type": "bug"},
        )
        assert combo_resp.status_code == 400
        assert api_client.get("/api/issues/1").json()["issue_type"] == "task"

        # Valid bulk update using 'type' alias and explicit assignee=None continues to succeed
        ok_resp = api_client.post(
            "/api/issues/bulk",
            json={"action": "update", "issue_numbers": [1], "type": "bug", "priority": "high", "assignee": None},
        )
        assert ok_resp.status_code == 200
        updated = api_client.get("/api/issues/1").json()
        assert updated["issue_type"] == "bug"
        assert updated["priority"] == "high"


class TestCliAndServerEntrypointRound2:
    """Bugs 10 & 11: Server empty --data-dir guard, duplicate --remove-attachment, blank --author, export --format."""

    @pytest.mark.parametrize("bad_dir", ["", "   "])
    def test_server_entrypoint_rejects_empty_or_whitespace_data_dir(self, tmp_path: Path, bad_dir: str) -> None:
        empty_cwd = tmp_path / "srv_cwd"
        empty_cwd.mkdir(exist_ok=True)
        env_dir = tmp_path / "env_should_not_exist"

        for with_env in (False, True):
            env = os.environ.copy()
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            if with_env:
                env["ITRACK_DATA_DIR"] = str(env_dir)
            else:
                env.pop("ITRACK_DATA_DIR", None)

            proc = subprocess.run(
                [sys.executable, "-B", str(REPO_ROOT / "itrack-server.py"), "--data-dir", bad_dir],
                cwd=str(empty_cwd),
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
            )
            assert proc.returncode == 1
            assert "--data-dir" in proc.stderr
            assert not (empty_cwd / "itrack-issues").exists()
            assert not env_dir.exists()

    def test_cli_duplicate_remove_attachment_blank_author_and_case_insensitive_export(
        self, tmp_path: Path, cli_runner: CLIRunner
    ) -> None:
        att1 = tmp_path / "a1.txt"
        att2 = tmp_path / "a2.txt"
        att3 = tmp_path / "a3.txt"
        att1.write_text("file1", encoding="utf-8")
        att2.write_text("file2", encoding="utf-8")
        att3.write_text("file3", encoding="utf-8")

        cli_runner.run_json("create", "--summary", "CLI host", "--description", "<p>Body</p>", "--attach", str(att1))
        cli_runner.run_json(
            "comment", "add", "1", "--body", "<p>Cmt1</p>", "--attach", str(att2), "--attach", str(att3)
        )

        # Duplicate --remove-attachment IDs must deduplicate instead of failing on the second flag
        ed_res = cli_runner.run_json(
            "edit", "1", "--summary", "Edited once", "--remove-attachment", "1", "--remove-attachment", "1"
        )
        assert ed_res["summary"] == "Edited once"
        assert [a["id"] for a in ed_res["attachments"] if a["comment_id"] is None] == []

        ce_res = cli_runner.run_json(
            "comment", "edit", "1", "1", "--body", "<p>Cmt edited</p>", "--remove-attachment", "2", "--remove-attachment", "2"
        )
        assert [a["id"] for a in ce_res["attachments"]] == [3]

        cs_res = cli_runner.run_json(
            "comment",
            "sync",
            "1",
            "--comment-id",
            "1",
            "--body",
            "<p>Cmt synced</p>",
            "--remove-attachment",
            "3",
            "--remove-attachment",
            "3",
        )
        assert cs_res["attachments"] == []

        # Blank --author must fall back to --actor or ITRACK_USER instead of resetting to 'anonymous'
        before_blank_author_cnt = len(cli_runner.run_json("show", "1")["activity"])
        c_add = cli_runner.run_json("--actor", "alice", "comment", "add", "1", "--body", "Two", "--author", "   ")
        assert c_add["author"] == "alice"

        cli_runner.run_json(
            "--actor",
            "alice",
            "comment",
            "edit",
            "1",
            str(c_add["id"]),
            "--body",
            "Two edited",
            "--author",
            " \t ",
            "--status",
            "in_progress",
        )
        cli_runner.run_json(
            "--actor",
            "alice",
            "comment",
            "append",
            "1",
            str(c_add["id"]),
            "--body",
            "Two appended",
            "--author",
            "",
            "--status",
            "resolved",
        )
        c_sync = cli_runner.run_json("--actor", "alice", "comment", "sync", "1", "--body", "Sync point", "--author", "   ")
        assert c_sync["author"] == "alice"

        history = cli_runner.run_json("show", "1")["activity"]
        new_events = history[before_blank_author_cnt:]
        assert len(new_events) >= 4
        assert all(ev["actor"] == "alice" for ev in new_events)

        c_env = cli_runner.run_json(
            "comment",
            "add",
            "1",
            "--body",
            "From env user",
            "--author",
            "   ",
            env_overrides={"ITRACK_USER": "bob"},
        )
        assert c_env["author"] == "bob"

        # Case-insensitive export --format
        exp_json = cli_runner.run_ok("export", "--format", "JSON", "--json").json()
        assert exp_json["version"] == 1
        assert isinstance(exp_json["issues"], list) and len(exp_json["issues"]) == 1
        assert "content" not in exp_json

        exp_csv = cli_runner.run_ok("export", "--format", "Csv", "--json").json()
        assert exp_csv["format"] == "csv"
        assert "CLI host" in exp_csv["content"] or "Edited once" in exp_csv["content"]

        md_out = tmp_path / "exported.md"
        exp_md = cli_runner.run_ok("export", "--format", "Markdown", "--output", str(md_out), "--json").json()
        assert exp_md["exported"] is True
        assert exp_md["format"] == "markdown"
        assert md_out.is_file()
