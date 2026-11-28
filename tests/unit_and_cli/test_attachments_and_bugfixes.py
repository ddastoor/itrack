"""Comprehensive unit, REST API, CLI, FTS5, export/import, and bug-regression tests for attachments."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import itrack_core
from itrack_core import (
    ConflictError,
    NotFoundError,
    VALID_ATTACHMENT_SCOPES,
    ValidationError,
    sanitize_attachment_filename,
)
from itrack_core.exporter import export_issues, import_issues_json
from itrack_core.storage import IssueStore
from tests.unit_and_cli.conftest import CLIRunner


class TestAttachmentModelsAndStorageLifecycle:
    """Verify attachment validation, IssueStore CRUD, FTS5 indexing/migration, clone, and cleanup."""

    def test_sanitize_attachment_filename_and_exports(self) -> None:
        assert "VALID_ATTACHMENT_SCOPES" in itrack_core.__all__
        assert "sanitize_attachment_filename" in itrack_core.__all__
        assert VALID_ATTACHMENT_SCOPES == ("issue", "comment")

        assert sanitize_attachment_filename(None) == "attachment.bin"
        assert sanitize_attachment_filename("/tmp/dir/report.pdf") == "report.pdf"
        assert sanitize_attachment_filename(r"C:\fakepath\trace.log") == "trace.log"
        assert sanitize_attachment_filename("bad\x00name\x07.txt") == "badname.txt"

        for bad in ("", "   ", ".", "..", "/tmp/..", "line1\nline2.txt"):
            with pytest.raises(ValidationError):
                sanitize_attachment_filename(bad)

    def test_attachment_crud_scopes_clone_delete_and_orphan_cleanup(
        self, tmp_path: Path, store: IssueStore, png_bytes: bytes
    ) -> None:
        issue = store.create_issue("Attachment host", "<p>Body</p>", actor="alice")
        num = issue["number"]
        cmt = store.add_comment(num, "<p>Comment body</p>", author="bob")

        # Add issue-level PDF and binary attachment, plus comment-level text attachment
        pdf_bytes = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n"
        bin_bytes = bytes(range(256))
        txt_bytes = b"stacktrace line 1: unique_attachment_token_77\n"

        att_pdf = store.add_attachment(
            num, pdf_bytes, "crash_report.pdf", description="Core dump summary", actor="alice"
        )
        att_bin = store.add_attachment(num, bin_bytes, "dump.bin", actor="alice")
        att_cmt = store.add_attachment(
            num, txt_bytes, "comment_trace.log", comment_id=cmt["id"], actor="bob"
        )

        assert att_pdf["scope"] == "issue"
        assert att_pdf["comment_id"] is None
        assert att_pdf["mime_type"] == "application/pdf"
        assert att_pdf["download_url"] == f"/api/issues/{num}/attachments/{att_pdf['id']}/download"

        assert att_cmt["scope"] == "comment"
        assert att_cmt["comment_id"] == cmt["id"]

        # Issue detail & comment include attachments + counts
        detail = store.get_issue(num)
        assert detail["attachment_count"] == 3
        assert [a["id"] for a in detail["attachments"]] == [att_pdf["id"], att_bin["id"], att_cmt["id"]]
        assert [a["id"] for a in detail["comments"][0]["attachments"]] == [att_cmt["id"]]

        # List scoped by comment_id
        assert [a["id"] for a in store.list_attachments(num, comment_id=cmt["id"])] == [att_cmt["id"]]

        # Download path returns exact bytes
        fpath, meta = store.get_attachment(num, att_bin["id"])
        assert fpath.read_bytes() == bin_bytes
        assert meta["sha256"] == att_bin["sha256"]

        # FTS5 search finds attachment filename & description & scrubs on removal
        assert [i["number"] for i in store.list_issues(search="crash_report")["items"]] == [num]
        assert [i["number"] for i in store.list_issues(search="comment_trace")["items"]] == [num]

        # Clone inherits issue-level attachments (not comment-level ones)
        cloned = store.clone_issue(num, actor="carol")
        assert cloned["attachment_count"] == 2
        assert [a["filename"] for a in cloned["attachments"]] == ["crash_report.pdf", "dump.bin"]

        # Removing attachment on original unlinks asset ONLY if unreferenced by clone
        pdf_asset_path = store.assets_dir / att_pdf["asset_id"]
        assert pdf_asset_path.is_file()
        store.remove_attachment(num, att_pdf["id"], actor="alice")
        assert pdf_asset_path.is_file()  # Still referenced by cloned issue!

        # Removing on clone deletes the physical file too
        cloned_pdf = [a for a in cloned["attachments"] if a["filename"] == "crash_report.pdf"][0]
        store.remove_attachment(cloned["number"], cloned_pdf["id"], actor="carol")
        assert not pdf_asset_path.exists()

        # FTS5 scrubbed removed attachment from both original and cloned issues
        assert store.list_issues(search="crash_report")["total"] == 0

        # Deleting comment cascades comment attachment and cleans up its asset file + FTS5
        cmt_asset_path = store.assets_dir / att_cmt["asset_id"]
        assert cmt_asset_path.is_file()
        store.delete_comment(num, cmt["id"], actor="bob")
        assert not cmt_asset_path.exists()
        assert store.list_issues(search="comment_trace")["total"] == 0

        # Activity log recorded attachment_added and attachment_removed
        ev_types = [e["event_type"] for e in store.get_activity_log(num)]
        assert "attachment_added" in ev_types
        assert "attachment_removed" in ev_types

    def test_fts5_automatic_migration_and_inline_image_orphan_cleanup(
        self, tmp_path: Path, png_bytes: bytes
    ) -> None:
        # Simulate a legacy database lacking attachments_text in issues_fts
        legacy_dir = tmp_path / "legacy_db_dir"
        legacy_dir.mkdir()
        db_path = legacy_dir / "itrack.db"
        conn = sqlite3.connect(str(db_path))
        conn.executescript(
            """
            CREATE TABLE counters (name TEXT PRIMARY KEY, value INTEGER NOT NULL);
            INSERT INTO counters VALUES ('issue_number', 1);
            CREATE TABLE issues (
                number INTEGER PRIMARY KEY, summary TEXT NOT NULL, description TEXT NOT NULL,
                description_text TEXT NOT NULL, description_images_json TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'open', priority TEXT NOT NULL DEFAULT 'medium',
                issue_type TEXT NOT NULL DEFAULT 'task', assignee TEXT, reporter TEXT,
                milestone TEXT, due_date TEXT, archived INTEGER NOT NULL DEFAULT 0,
                cloned_from INTEGER, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, closed_at TEXT
            );
            INSERT INTO issues VALUES (1, 'Legacy issue', '<p>Legacy body</p>', 'Legacy body', '[]',
                'open', 'medium', 'task', NULL, 'alice', NULL, NULL, 0, NULL,
                '2026-01-01T00:00:00.000000Z', '2026-01-01T00:00:00.000000Z', NULL);
            CREATE VIRTUAL TABLE issues_fts USING fts5(
                issue_number UNINDEXED, number_text, summary, description_text, comments_text
            );
            """
        )
        conn.close()

        migrated = IssueStore(legacy_dir)
        try:
            cols = {
                r["name"]
                for r in migrated._conn.execute("PRAGMA table_info(issues_fts);").fetchall()
            }
            assert "attachments_text" in cols
            assert [i["number"] for i in migrated.list_issues(search="Legacy")["items"]] == [1]

            # Bug 2: replacing inline image in update_issue & update_comment cleans old assets
            img1 = migrated.save_asset(png_bytes, "old_issue_diagram.png", "image/png", alt="Old diagram")
            img2 = migrated.save_asset(png_bytes, "new_issue_diagram.png", "image/png", alt="New diagram")
            i2 = migrated.create_issue(
                "Inline asset cleanup",
                f'<p>See <img src="{img1["url"]}" alt="Old diagram" data-asset-id="{img1["asset_id"]}" /></p>',
            )
            assert (migrated.assets_dir / img1["asset_id"]).is_file()
            migrated.update_issue(
                i2["number"],
                description=f'<p>Updated <img src="{img2["url"]}" alt="New diagram" data-asset-id="{img2["asset_id"]}" /></p>',
            )
            assert not (migrated.assets_dir / img1["asset_id"]).exists()
            assert (migrated.assets_dir / img2["asset_id"]).is_file()
            assert migrated.list_issues(search="old_issue_diagram")["total"] == 0
            assert [i["number"] for i in migrated.list_issues(search="new_issue_diagram")["items"]] == [i2["number"]]

            c_img1 = migrated.save_asset(png_bytes, "old_cmt.png", "image/png")
            c_img2 = migrated.save_asset(png_bytes, "new_cmt.png", "image/png")
            c = migrated.add_comment(
                i2["number"],
                f'<p>Comment <img src="{c_img1["url"]}" data-asset-id="{c_img1["asset_id"]}" /></p>',
            )
            migrated.update_comment(
                i2["number"],
                c["id"],
                f'<p>Edited <img src="{c_img2["url"]}" data-asset-id="{c_img2["asset_id"]}" /></p>',
            )
            assert not (migrated.assets_dir / c_img1["asset_id"]).exists()
            assert (migrated.assets_dir / c_img2["asset_id"]).is_file()
        finally:
            migrated.close()


class TestAuditedBugRegressionsAndRoundTrip:
    """Verify fixes for pagination clamping, LIKE escaping, reporter clearing, labels, export/import."""

    def test_pagination_clamping_like_escaping_and_archive_filter_conflict(self, store: IssueStore) -> None:
        for idx in range(1, 6):
            store.create_issue(f"Paginated item {idx}", f"<p>Body {idx}</p>")
        store.create_issue("Literal_underscore_%_percent", "<p>Special chars</p>")

        # Bug 4: out-of-range page clamps to total_pages
        clamped = store.list_issues(page=99, per_page=2)
        assert clamped["total"] == 6
        assert clamped["total_pages"] == 3
        assert clamped["page"] == 3
        assert clamped["prev_page"] == 2
        assert clamped["next_page"] is None
        assert len(clamped["items"]) == 2

        # Bug 7: LIKE wildcards _ and % do not act as wildcards
        assert store.list_issues(search="%")["total"] == 1
        assert store.list_issues(search="_")["total"] == 1
        assert store.list_issues(search="Literal_underscore_%_percent")["total"] == 1

        # Bug 7: conflicting archive flags rejected
        with pytest.raises(ValidationError):
            store.list_issues(include_archived=True, archived_only=True)

    def test_reporter_clearing_closed_at_normalization_and_label_patch_bug(
        self, store: IssueStore, api_client: TestClient
    ) -> None:
        # Bug 8 & 11 via store
        i1 = store.create_issue("Reporter clear target", "<p>Body</p>", reporter="bob", status="open")
        upd = store.update_issue(i1["number"], reporter=None)
        assert upd["reporter"] is None

        # Bug 8 & 9 via HTTP API
        created = api_client.post(
            "/api/issues",
            json={"summary": "API reporter test", "description": "<p>Desc</p>", "reporter": "alice", "labels": ["alpha"]},
        ).json()
        patched = api_client.patch(
            f"/api/issues/{created['number']}",
            json={"reporter": None},
        )
        assert patched.status_code == 200
        assert patched.json()["reporter"] is None

        # Empty new_name in PATCH /api/labels/{name} returns 400 (Bug 9)
        bad_rename = api_client.patch("/api/labels/alpha", json={"new_name": ""})
        assert bad_rename.status_code == 400
        ws_rename = api_client.patch("/api/labels/alpha", json={"new_name": "   "})
        assert ws_rename.status_code == 400

    def test_lossless_export_import_with_archived_and_attachments(
        self, tmp_path: Path, store: IssueStore, png_bytes: bytes
    ) -> None:
        i1 = store.create_issue("Primary issue", "<p>Primary body</p>", reporter="alice", status="closed")
        i2 = store.clone_issue(i1["number"], actor="bob")
        store.archive_issue(i2["number"], actor="bob")

        att_issue = store.add_attachment(i1["number"], b"binary-blob-data", "blob.bin", description="Bin", actor="alice")
        att_img = store.add_attachment(i1["number"], png_bytes, "shot.png", actor="alice")
        cmt = store.add_comment(i1["number"], "<p>Initial comment</p>", author="carol")
        store.update_comment(i1["number"], cmt["id"], "<p>Edited comment</p>", actor="carol")
        store.add_attachment(i1["number"], b"comment-log", "c.log", comment_id=cmt["id"], actor="carol")
        store.add_relationship(i1["number"], "blocks", i2["number"], actor="alice")

        # Bug 5: default export includes archived issues
        json_str = export_issues(store, fmt="json")
        payload = json.loads(json_str)
        assert payload["count"] == 2
        assert len(payload["assets"]) == 3

        # Explicit include_archived=False excludes archived
        excl_payload = json.loads(export_issues(store, fmt="json", filter_kwargs={"include_archived": False}))
        assert excl_payload["count"] == 1

        # CSV & Markdown include attachments
        csv_rows = list(csv.DictReader(io.StringIO(export_issues(store, fmt="csv"))))
        assert int(csv_rows[0]["attachment_count"]) == 3
        assert len(json.loads(csv_rows[0]["attachments_json"])) == 3

        md_out = export_issues(store, fmt="markdown")
        assert "### Attachments (3)" in md_out
        assert "blob.bin" in md_out

        # Bug 6: lossless import into clean store preserves everything
        dest = IssueStore(tmp_path / "dest_roundtrip")
        try:
            imp = import_issues_json(dest, json_str, actor="importer")
            assert imp["imported_count"] == 2
            r1 = dest.get_issue(1)
            r2 = dest.get_issue(2)

            assert r1["closed_at"] == store.get_issue(1)["closed_at"]
            assert r1["created_at"] == store.get_issue(1)["created_at"]
            assert r1["attachment_count"] == 3
            assert r1["comments"][0]["is_edited"] is True
            assert len(r1["comments"][0]["attachments"]) == 1
            assert r1["comments"][0]["attachments"][0]["filename"] == "c.log"
            assert len(r1["activity"]) == len(store.get_issue(1)["activity"])

            assert r2["archived"] is True
            assert r2["cloned_from"] == 1

            fpath, _ = dest.get_attachment(1, r1["attachments"][0]["id"])
            assert fpath.read_bytes() == b"binary-blob-data"
        finally:
            dest.close()


class TestAttachmentCLIAndRESTAPIParity:
    """Verify CLI attachment subcommands, flags, pre-validation cleanup, and REST API routes."""

    def test_cli_attachment_lifecycle_flags_and_orphan_rollback(
        self, tmp_path: Path, cli_runner: CLIRunner, sample_png_file: Path, api_client: TestClient
    ) -> None:
        doc_file = tmp_path / "spec_notes.txt"
        doc_file.write_text("CLI attachment content", encoding="utf-8")
        bin_file = tmp_path / "payload.bin"
        bin_file.write_bytes(b"\x00\x01\x02\x03itrack")
        empty_file = tmp_path / "empty.txt"
        empty_file.write_bytes(b"")

        # Bug 3: failed create with --image must not leak orphan assets
        assets_dir = cli_runner.default_data_dir / "assets"
        bad_create = cli_runner.run(
            "create",
            "--summary",
            "   ",
            "--description",
            "<p>valid</p>",
            "--image",
            str(sample_png_file),
            "--json",
        )
        assert bad_create.returncode == 1
        assert list(assets_dir.glob("*")) == [] if assets_dir.exists() else True

        # Create with --attach and --reporter
        created = cli_runner.run_json(
            "create",
            "--summary",
            "CLI attachment issue",
            "--description",
            "<p>Body</p>",
            "--reporter",
            "bob",
            "--attach",
            str(doc_file),
        )
        assert created["attachment_count"] == 1
        att1 = created["attachments"][0]
        assert att1["filename"] == "spec_notes.txt"

        # attachment add + list + download + remove
        att2 = cli_runner.run_json(
            "attachment", "add", "1", str(bin_file), "--description", "Binary dump"
        )
        assert att2["mime_type"] == "application/octet-stream"

        listed = cli_runner.run_json("attachment", "list", "1")
        assert len(listed["attachments"]) == 2

        dl_dir = tmp_path / "downloads"
        dl_res = cli_runner.run_json("attachment", "download", "1", str(att2["id"]), "--output", str(dl_dir))
        assert dl_res["downloaded"] is True
        assert Path(dl_res["output"]).read_bytes() == b"\x00\x01\x02\x03itrack"

        # HTTP API sees CLI attachments & downloads them with Content-Disposition
        api_list = api_client.get("/api/issues/1/attachments")
        assert api_list.status_code == 200
        assert len(api_list.json()["attachments"]) == 2

        api_dl = api_client.get(f"/api/issues/1/attachments/{att2['id']}/download")
        assert api_dl.status_code == 200
        assert "attachment;" in api_dl.headers.get("content-disposition", "")
        assert api_dl.content == b"\x00\x01\x02\x03itrack"

        # edit --clear-reporter --remove-attachment --attach
        edited = cli_runner.run_json(
            "edit",
            "1",
            "--clear-reporter",
            "--remove-attachment",
            str(att1["id"]),
            "--attach",
            str(sample_png_file),
        )
        assert edited["reporter"] is None
        assert [a["filename"] for a in edited["attachments"]] == ["payload.bin", sample_png_file.name]

        # Removed attachment returns 404 via API and exit 2 via CLI
        assert api_client.get(f"/api/issues/1/attachments/{att1['id']}/download").status_code == 404
        assert cli_runner.run("attachment", "remove", "1", str(att1["id"]), "--json").returncode == 2

        # Empty attachment rejected with exit 1
        assert cli_runner.run("attachment", "add", "1", str(empty_file), "--json").returncode == 1

        # Comment --attach and comment edit --remove-attachment without --body
        cmt = cli_runner.run_json(
            "comment", "add", "1", "--body", "<p>With file</p>", "--attach", str(doc_file)
        )
        assert len(cmt["attachments"]) == 1
        c_att_id = cmt["attachments"][0]["id"]
        cmt_upd = cli_runner.run_json(
            "comment", "edit", "1", str(cmt["id"]), "--remove-attachment", str(c_att_id), "--attach", str(bin_file)
        )
        assert [a["filename"] for a in cmt_upd["attachments"]] == ["payload.bin"]

        # API attachment upload & delete
        up = api_client.post(
            "/api/issues/1/attachments",
            files={"file": ("api_notes.md", b"# Hello", "text/markdown")},
            data={"description": "API uploaded", "actor": "web_user"},
        )
        assert up.status_code == 201
        api_att_id = up.json()["id"]
        del_resp = api_client.delete(f"/api/issues/1/attachments/{api_att_id}?actor=web_user")
        assert del_resp.status_code == 200
        assert api_client.get(f"/api/issues/1/attachments/{api_att_id}").status_code == 404

        # CLI export includes archived by default
        cli_runner.run_json("archive", "1")
        exported_all = json.loads(cli_runner.run_ok("export", "--format", "json").stdout)
        assert exported_all["count"] == 1
