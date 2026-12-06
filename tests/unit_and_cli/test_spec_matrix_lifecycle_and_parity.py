"""Exhaustive spec-anchored unit, storage, REST API, CLI, and parity test matrix."""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from itrack_core.exporter import export_issues, import_issues_json
from itrack_core.models import (
    VALID_ISSUE_TYPES,
    VALID_PRIORITIES,
    VALID_RELATIONSHIP_TYPES,
    VALID_SORT_FIELDS,
    VALID_STATUSES,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from itrack_core.storage import IssueStore
from tests.unit_and_cli.conftest import CLIRunner


class TestIssueCreationMatrixAndValidationParity:
    """Verify creation across all types/priorities/statuses, rich text, sequential IDs, XSS, and orphan rollback."""

    def test_cli_and_api_creation_across_all_types_priorities_statuses_and_rich_text(
        self, tmp_path: Path, cli_runner: CLIRunner, api_client: TestClient, sample_png_file: Path, png_bytes: bytes
    ) -> None:
        doc_txt = tmp_path / "notes.txt"
        doc_txt.write_text("CLI spec note content", encoding="utf-8")
        pdf_file = tmp_path / "design.pdf"
        pdf_bytes = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n"
        pdf_file.write_bytes(pdf_bytes)
        bin_file = tmp_path / "payload.bin"
        bin_bytes = bytes(range(256))
        bin_file.write_bytes(bin_bytes)

        desc_file = tmp_path / "rich_desc.md"
        desc_file.write_text(
            "# Architecture Overview\n\n"
            "Text with **bold**, *italic*, <u>underline</u>, ~~strike~~, and `inline_code()`.\n\n"
            "```python\ndef run():\n    return 42\n```\n\n"
            "> Critical blockquote\n\n"
            "- Item A\n- Item B\n\n"
            "1. First\n2. Second\n\n"
            "[Runbook](https://example.com/runbook) and <a href=\"mailto:eng@example.com\">Email</a>",
            encoding="utf-8",
        )

        # Cover all 5 types, 4 priorities, and 5 statuses via CLI create + issue create alias
        cli_matrix = [
            ("bug", "low", "open", "CLI Matrix 1"),
            ("feature", "medium", "in_progress", "CLI Matrix 2"),
            ("task", "high", "blocked", "CLI Matrix 3"),
            ("improvement", "critical", "resolved", "CLI Matrix 4"),
            ("todo", "critical", "closed", "CLI Matrix 5"),
        ]
        b64_uri = f"data:image/png;base64,{base64.b64encode(png_bytes).decode('ascii')}"

        for idx, (itype, prio, st, summary) in enumerate(cli_matrix, start=1):
            if idx == 1:
                created = cli_runner.run_json(
                    "create",
                    "--summary",
                    summary,
                    "--description-file",
                    str(desc_file),
                    "--type",
                    itype,
                    "--priority",
                    prio,
                    "--status",
                    st,
                    "--label",
                    "alpha",
                    "--labels",
                    "beta,gamma",
                    "--assignee",
                    "alice",
                    "--reporter",
                    "bob",
                    "--milestone",
                    "M1",
                    "--due-date",
                    "2026-12-31",
                    "--image",
                    str(sample_png_file),
                    "--image-alt",
                    "Diagram One",
                    "--image-url",
                    b64_uri,
                    "--attach",
                    str(sample_png_file),
                    "--attach",
                    str(pdf_file),
                    "--attach",
                    str(bin_file),
                    "--attach",
                    str(doc_txt),
                )
                assert "<h1>" in created["description"]
                assert "<strong>bold</strong>" in created["description"] or "<b>bold</b>" in created["description"]
                assert "<em>italic</em>" in created["description"] or "<i>italic</i>" in created["description"]
                assert "<u>underline</u>" in created["description"]
                assert "<s>strike</s>" in created["description"] or "<del>strike</del>" in created["description"]
                assert "<code>inline_code()</code>" in created["description"]
                assert "<pre>" in created["description"]
                assert "<blockquote>" in created["description"]
                assert "<ul>" in created["description"] and "<ol>" in created["description"]
                assert 'href="https://example.com/runbook"' in created["description"]
                assert 'href="mailto:eng@example.com"' in created["description"]
                assert len(created["description_images"]) == 2
                assert created["attachment_count"] == 4
                assert [a["filename"] for a in created["attachments"]] == [
                    sample_png_file.name,
                    "design.pdf",
                    "payload.bin",
                    "notes.txt",
                ]
            elif idx == 2:
                created = cli_runner.run_json(
                    "issue",
                    "create",
                    "--summary",
                    summary,
                    "--description-stdin",
                    "--type",
                    itype,
                    "--priority",
                    prio,
                    "--status",
                    st,
                    "--link",
                    "blocks:1",
                    "--image-url",
                    "https://example.com/chart.png",
                    stdin_text="### Stdin H3\n\nBody linking [Spec](https://example.com/spec)",
                )
                assert "<h3>" in created["description"]
                assert any(r["relation_type"] == "blocks" and r["target_number"] == 1 for r in created["relationships"])
            else:
                created = cli_runner.run_json(
                    "create",
                    "--summary",
                    summary,
                    "--description",
                    f"<p>Body for {summary}</p>",
                    "--type",
                    itype,
                    "--priority",
                    prio,
                    "--status",
                    st,
                )

            assert created["number"] == idx
            assert created["issue_type"] == itype
            assert created["priority"] == prio
            assert created["status"] == st
            if st == "closed":
                assert created["closed_at"] is not None
            else:
                assert created["closed_at"] is None

        # Also cover all enums via POST /api/issues
        api_combos = [
            ("bug", "medium", "open"),
            ("feature", "high", "in_progress"),
            ("task", "low", "blocked"),
            ("improvement", "critical", "resolved"),
            ("todo", "low", "closed"),
        ]
        for offset, (itype, prio, st) in enumerate(api_combos, start=6):
            resp = api_client.post(
                "/api/issues",
                json={
                    "summary": f"API Matrix {offset}",
                    "description": f"<p>API body {offset}</p>",
                    "issue_type": itype,
                    "priority": prio,
                    "status": st,
                },
            )
            assert resp.status_code == 201
            body = resp.json()
            assert body["number"] == offset
            assert body["issue_type"] == itype
            assert body["priority"] == prio
            assert body["status"] == st
            if st == "closed":
                assert body["closed_at"] is not None
            else:
                assert body["closed_at"] is None

    def test_cli_and_api_sequential_numbering_validation_xss_and_orphan_rollback(
        self, tmp_path: Path, cli_runner: CLIRunner, api_client: TestClient, sample_png_file: Path
    ) -> None:
        # Sequential immutable numbering in CLI
        cli_runner.run_json("create", "--summary", "Issue 1", "--description", "<p>Body 1</p>")
        cli_runner.run_json("create", "--summary", "Issue 2", "--description", "<p>Body 2</p>")
        cli_runner.run_json("create", "--summary", "Issue 3", "--description", "<p>Body 3</p>")
        cli_runner.run_json("delete", "2", "--yes")
        assert cli_runner.run("show", "2", "--json").returncode == 2
        i4 = cli_runner.run_json("create", "--summary", "Issue 4", "--description", "<p>Body 4</p>")
        assert i4["number"] == 4
        assert i4["display_id"] == "#4"

        # Invalid dates, enums, summaries, and descriptions in CLI (exit 1) and API (400)
        for bad_date in ("2026-02-30", "2026-13-01", "not-a-date"):
            assert cli_runner.run(
                "create", "--summary", "Bad date", "--description", "<p>Valid</p>", "--due-date", bad_date, "--json"
            ).returncode == 1
            assert api_client.post(
                "/api/issues", json={"summary": "Bad date", "description": "<p>Valid</p>", "due_date": bad_date}
            ).status_code == 400
            assert cli_runner.run("edit", "1", "--due-date", bad_date, "--json").returncode == 1
            assert api_client.patch("/api/issues/1", json={"due_date": bad_date}).status_code == 400

        for field, bad_val in (("status", "bogus"), ("priority", "urgent"), ("type", "bogus_type")):
            assert cli_runner.run(
                "create", "--summary", "Bad enum", "--description", "<p>Valid</p>", f"--{field}", bad_val, "--json"
            ).returncode == 1

        # XSS neutralization on BOTH create and edit (CLI & API)
        xss_html = (
            '<p onclick="evil()"><strong>Kept bold</strong></p>'
            "<script>alert(1)</script>"
            '<img src="x" onerror="alert(2)" />'
            '<a href="javascript:alert(3)">BadLink</a>'
            '<a href="vbscript:alert(4)">VB</a>'
            '<img src="data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==" alt="bad" />'
        )
        xss_created = cli_runner.run_json("create", "--summary", "XSS Create", "--description", xss_html)
        for field_val in (xss_created["description"],):
            low = field_val.lower()
            assert "<script" not in low and "onerror" not in low and "onclick" not in low
            assert "javascript:" not in low and "vbscript:" not in low and "data:text/html" not in low
            assert "Kept bold" in field_val

        xss_edited = api_client.patch(
            f"/api/issues/{xss_created['number']}",
            json={"description": f"<p><u>Edited safe</u></p>{xss_html}"},
        )
        assert xss_edited.status_code == 200
        ed_low = xss_edited.json()["description"].lower()
        assert "<script" not in ed_low and "onerror" not in ed_low and "javascript:" not in ed_low
        assert "<u>Edited safe</u>" in xss_edited.json()["description"]

        # Orphan asset rollback check on failed CLI mutations
        att_file = tmp_path / "orphan_check.txt"
        att_file.write_text("Must not leak", encoding="utf-8")
        assets_dir = cli_runner.default_data_dir / "assets"
        before_assets = set(p.name for p in assets_dir.glob("*")) if assets_dir.exists() else set()

        # Failed create (bad description, bad due date, missing link target) with --image and --attach
        assert cli_runner.run(
            "create", "--summary", "Fail desc", "--description", "<p>  </p>", "--attach", str(att_file), "--json"
        ).returncode == 1
        assert cli_runner.run(
            "create", "--summary", "Fail date", "--description", "<p>ok</p>", "--due-date", "2026-02-30",
            "--image", str(sample_png_file), "--attach", str(att_file), "--json"
        ).returncode == 1
        assert cli_runner.run(
            "create", "--summary", "Fail link", "--description", "<p>ok</p>", "--link", "blocks:999",
            "--image", str(sample_png_file), "--attach", str(att_file), "--json"
        ).returncode == 2

        # Failed edit (empty summary, missing issue) with --image and --attach
        assert cli_runner.run(
            "edit", "1", "--summary", "   ", "--image", str(sample_png_file), "--attach", str(att_file), "--json"
        ).returncode == 1
        assert cli_runner.run(
            "edit", "999", "--summary", "Nope", "--image", str(sample_png_file), "--attach", str(att_file), "--json"
        ).returncode == 2

        # Failed comment add & edit (missing target / empty body without image) with --image and --attach
        assert cli_runner.run(
            "comment", "add", "1", "--body", "<p>   </p>", "--attach", str(att_file), "--json"
        ).returncode == 1
        assert cli_runner.run(
            "comment", "add", "999", "--body", "<p>Valid</p>", "--image", str(sample_png_file), "--attach", str(att_file), "--json"
        ).returncode == 2
        cmt = cli_runner.run_json("comment", "add", "1", "--body", "<p>Valid comment</p>")
        assert cli_runner.run(
            "comment", "edit", "1", str(cmt["id"]), "--body", "<p>   </p>", "--attach", str(att_file), "--json"
        ).returncode == 1
        assert cli_runner.run(
            "comment", "edit", "1", "999", "--body", "<p>Valid</p>",
            "--image", str(sample_png_file), "--attach", str(att_file), "--json"
        ).returncode == 2

        after_assets = set(p.name for p in assets_dir.glob("*")) if assets_dir.exists() else set()
        assert after_assets == before_assets


class TestAttachmentLifecycleParityAndCleanup:
    """Verify full binary/text/image attachment lifecycle across CLI, REST API, storage, and audit."""

    def test_multi_attachment_add_list_download_sanitization_and_cleanup(
        self, tmp_path: Path, cli_runner: CLIRunner, api_client: TestClient, sample_png_file: Path, png_bytes: bytes
    ) -> None:
        bin_bytes = bytes(range(256)) + b"\xde\xad\xbe\xef"
        bin_file = tmp_path / "core_dump.bin"
        bin_file.write_bytes(bin_bytes)

        md_bytes = b"# Release Checklist\n- Item 1\n"
        md_file = tmp_path / "checklist.md"
        md_file.write_bytes(md_bytes)

        csv_bytes = b"col1,col2\nval1,val2\n"
        csv_file = tmp_path / "metrics.csv"
        csv_file.write_bytes(csv_bytes)

        empty_file = tmp_path / "empty.bin"
        empty_file.write_bytes(b"")

        i1 = cli_runner.run_json(
            "create", "--summary", "Attachment Matrix Issue", "--description", "<p>Host</p>", "--attach", str(bin_file)
        )
        assert i1["attachment_count"] == 1

        att_md = cli_runner.run_json(
            "attachment", "add", "1", str(md_file), "--description", "Checklist doc"
        )
        assert att_md["mime_type"] == "text/markdown"
        assert att_md["sha256"] == hashlib.sha256(md_bytes).hexdigest()

        cmt = cli_runner.run_json(
            "comment", "add", "1", "--body", "<p>Attached CSV</p>", "--attach", str(csv_file)
        )
        assert len(cmt["attachments"]) == 1
        att_csv = cmt["attachments"][0]
        assert att_csv["scope"] == "comment"
        assert att_csv["comment_id"] == cmt["id"]

        # Human output checks
        human_show = cli_runner.run_ok("show", "1").stdout
        assert "Attachments (3):" in human_show
        assert "core_dump.bin" in human_show
        assert "checklist.md" in human_show
        assert "[Attachment #" in human_show

        human_list = cli_runner.run_ok("attachment", "list", "1").stdout
        assert "Attachments for #1 (3):" in human_list
        assert "Checklist doc" in human_list

        human_cmt_list = cli_runner.run_ok("comment", "list", "1").stdout
        assert "checklist.md" not in human_cmt_list
        assert "metrics.csv" in human_cmt_list

        # Scoped attachment list JSON
        scoped = cli_runner.run_json("attachment", "list", "1", "--comment-id", str(cmt["id"]))
        assert [a["id"] for a in scoped["attachments"]] == [att_csv["id"]]

        # Download variations: explicit file, existing dir, trailing-slash dir, default cwd
        explicit_out = tmp_path / "dl" / "custom_dump.bin"
        dl1 = cli_runner.run_json("attachment", "download", "1", str(i1["attachments"][0]["id"]), "--output", str(explicit_out))
        assert explicit_out.read_bytes() == bin_bytes
        assert dl1["size_bytes"] == len(bin_bytes)

        dir_out = tmp_path / "dl_dir"
        dir_out.mkdir()
        dl2 = cli_runner.run_json("attachment", "download", "1", str(att_md["id"]), "--output", str(dir_out))
        assert (dir_out / "checklist.md").read_bytes() == md_bytes
        assert Path(dl2["output"]) == dir_out / "checklist.md"

        slash_dir = tmp_path / "dl_slash"
        dl3 = cli_runner.run_json("attachment", "download", "1", str(att_csv["id"]), "--output", f"{slash_dir}/")
        assert (slash_dir / "metrics.csv").read_bytes() == csv_bytes
        assert Path(dl3["output"]) == slash_dir / "metrics.csv"

        cwd_dir = tmp_path / "dl_cwd"
        cwd_dir.mkdir()
        dl4 = cli_runner.run_json("attachment", "download", "1", str(att_md["id"]), cwd=cwd_dir)
        assert (cwd_dir / "checklist.md").read_bytes() == md_bytes
        assert Path(dl4["output"]).resolve() == (cwd_dir / "checklist.md").resolve()

        # REST API metadata, download headers, and filename sanitization
        api_meta = api_client.get(f"/api/issues/1/attachments/{att_md['id']}")
        assert api_meta.status_code == 200
        assert api_meta.json()["filename"] == "checklist.md"

        api_dl = api_client.get(f"/api/issues/1/attachments/{att_md['id']}/download")
        assert api_dl.status_code == 200
        assert 'attachment; filename="checklist.md"' in api_dl.headers.get("content-disposition", "")
        assert api_dl.content == md_bytes

        # Path traversal filename sanitization in API upload
        tricky_up = api_client.post(
            "/api/issues/1/attachments",
            files={"file": ("../../etc/trace_log.png", png_bytes, "image/png")},
            data={"description": "Sanitized upload", "actor": "sec_tester"},
        )
        assert tricky_up.status_code == 201
        assert tricky_up.json()["filename"] == "trace_log.png"

        # Empty file rejected
        assert cli_runner.run("attachment", "add", "1", str(empty_file), "--json").returncode == 1
        assert api_client.post(
            "/api/issues/1/attachments", files={"file": ("empty.txt", b"", "text/plain")}
        ).status_code == 400
        assert api_client.post(
            "/api/issues/1/attachments", files={"file": ("..", b"abc", "text/plain")}
        ).status_code == 400

        # Remove comment attachment via API & issue attachment via CLI -> verify 404 & disk cleanup
        csv_asset_path = cli_runner.default_data_dir / "assets" / att_csv["asset_id"]
        md_asset_path = cli_runner.default_data_dir / "assets" / att_md["asset_id"]
        assert csv_asset_path.is_file() and md_asset_path.is_file()

        del_csv = api_client.delete(f"/api/issues/1/attachments/{att_csv['id']}?actor=api_cleaner")
        assert del_csv.status_code == 200
        assert not csv_asset_path.exists()
        assert api_client.get(f"/api/issues/1/attachments/{att_csv['id']}").status_code == 404
        assert api_client.get(f"/api/issues/1/attachments/{att_csv['id']}/download").status_code == 404
        assert api_client.get(att_csv["url"]).status_code == 404

        rem_md = cli_runner.run_json("attachment", "remove", "1", str(att_md["id"]), "--yes")
        assert rem_md["deleted"] is True
        assert not md_asset_path.exists()
        assert cli_runner.run("attachment", "download", "1", str(att_md["id"]), "--json").returncode == 2
        assert cli_runner.run("attachment", "remove", "1", str(att_md["id"]), "--json").returncode == 2

        # History contains attachment_added and attachment_removed
        hist = cli_runner.run_json("history", "1")["activity"]
        ev_types = [e["event_type"] for e in hist]
        assert ev_types.count("attachment_added") >= 4
        assert ev_types.count("attachment_removed") == 2


class TestWorkflowStateMachineFieldEditsAndGlobalLabels:
    """Verify full workflow state machine, closed_at/updated_at invariants, field clearing, and global labels."""

    def test_full_state_machine_and_closed_at_across_cli_and_api(
        self, cli_runner: CLIRunner, api_client: TestClient
    ) -> None:
        i1 = cli_runner.run_json("create", "--summary", "State Machine CLI", "--description", "<p>Body</p>")
        assert i1["status"] == "open" and i1["closed_at"] is None
        prev_upd = i1["updated_at"]

        transitions = [
            ("status", "in_progress", None),
            ("status", "blocked", None),
            ("edit", "in_progress", None),
            ("status", "resolved", None),
            ("status", "closed", "set"),
            ("reopen", "open", None),
        ]
        for kind, target_status, closed_expect in transitions:
            time.sleep(0.002)
            if kind == "status":
                res = cli_runner.run_json("status", "1", target_status)
            elif kind == "edit":
                res = cli_runner.run_json("edit", "1", "--status", target_status)
            else:
                res = cli_runner.run_json("reopen", "1")
            assert res["status"] == target_status
            assert res["updated_at"] > prev_upd
            prev_upd = res["updated_at"]
            if closed_expect == "set":
                assert res["closed_at"] is not None
            else:
                assert res["closed_at"] is None

        # Close via `close` then reopen via `edit --status open` and bulk update
        time.sleep(0.002)
        closed_res = cli_runner.run_json("close", "1")
        assert closed_res["status"] == "closed" and closed_res["closed_at"] is not None
        assert closed_res["updated_at"] > prev_upd

        time.sleep(0.002)
        edit_reopen = cli_runner.run_json("edit", "1", "--status", "in_progress")
        assert edit_reopen["status"] == "in_progress" and edit_reopen["closed_at"] is None

        # API PATCH & bulk update closed_at consistency
        api_closed = api_client.patch("/api/issues/1", json={"status": "closed"}).json()
        assert api_closed["closed_at"] is not None
        api_bulk_open = api_client.post(
            "/api/issues/bulk", json={"action": "update", "issue_numbers": [1], "status": "resolved"}
        )
        assert api_bulk_open.status_code == 200
        assert api_client.get("/api/issues/1").json()["closed_at"] is None

    def test_full_field_set_change_clear_and_global_label_crud(
        self, cli_runner: CLIRunner, api_client: TestClient
    ) -> None:
        i1 = cli_runner.run_json(
            "create",
            "--summary",
            "Field Lifecycle",
            "--description",
            "<p>Initial body</p>",
            "--priority",
            "low",
            "--type",
            "task",
            "--assignee",
            "alice",
            "--reporter",
            "bob",
            "--milestone",
            "M1",
            "--due-date",
            "2026-10-01",
            "--label",
            "l1",
        )
        assert i1["assignee"] == "alice" and i1["reporter"] == "bob"

        # Change all fields in CLI
        changed = cli_runner.run_json(
            "edit",
            "1",
            "--summary",
            "Field Lifecycle Renamed",
            "--description",
            "<p>Updated <strong>description</strong></p>",
            "--priority",
            "high",
            "--type",
            "improvement",
            "--assignee",
            "carol",
            "--reporter",
            "dave",
            "--milestone",
            "M2",
            "--due-date",
            "2026-11-15",
            "--set-labels",
            "l2,l3",
        )
        assert changed["summary"] == "Field Lifecycle Renamed"
        assert changed["priority"] == "high"
        assert changed["issue_type"] == "improvement"
        assert changed["assignee"] == "carol"
        assert changed["reporter"] == "dave"
        assert changed["milestone"] == "M2"
        assert changed["due_date"] == "2026-11-15"
        assert changed["labels"] == ["l2", "l3"]

        # Clear all optional fields in CLI
        cleared = cli_runner.run_json(
            "edit",
            "1",
            "--unassign",
            "--clear-reporter",
            "--clear-milestone",
            "--clear-due-date",
            "--clear-labels",
        )
        assert cleared["assignee"] is None
        assert cleared["reporter"] is None
        assert cleared["milestone"] is None
        assert cleared["due_date"] is None
        assert cleared["labels"] == []

        # Re-set via API then clear via API nulls/flags
        api_set = api_client.patch(
            "/api/issues/1",
            json={
                "assignee": "erin",
                "reporter": "frank",
                "milestone": "M3",
                "due_date": "2026-12-05",
                "add_labels": ["ops"],
            },
        )
        assert api_set.status_code == 200
        api_clr = api_client.patch(
            "/api/issues/1",
            json={"unassign": True, "clear_reporter": True, "clear_milestone": True, "clear_due_date": True},
        )
        assert api_clr.status_code == 200
        data = api_clr.json()
        assert data["assignee"] is None and data["reporter"] is None
        assert data["milestone"] is None and data["due_date"] is None

        # Global label CRUD & conflicts
        assert api_client.post("/api/labels", json={"name": "ops", "color": "#111111"}).status_code == 409
        assert api_client.patch("/api/labels/ops", json={"new_name": ""}).status_code == 400
        assert cli_runner.run("label", "create", "ops", "--json").returncode == 1

        renamed = cli_runner.run_json("label", "rename", "ops", "operations", "--color", "#10b981")
        assert renamed["name"] == "operations" and renamed["color"] == "#10b981"
        assert "operations" in cli_runner.run_json("show", "1")["labels"]

        lbls = cli_runner.run_json("label", "list")["labels"]
        assert any(l["name"] == "operations" and l["issue_count"] == 1 for l in lbls)

        assert cli_runner.run("label", "delete", "operations", "--json").returncode == 1
        cli_runner.run_json("label", "delete", "operations", "--yes")
        assert cli_runner.run_json("show", "1")["labels"] == []


class TestCommentsMultiEditFTS5ScrubbingAndActivityCompleteness:
    """Verify multiple comments, multi-editing, XSS safety, FTS5 scrubbing, and audit completeness."""

    def test_multiple_comments_multi_edit_fts_scrub_and_audit_log(
        self, tmp_path: Path, cli_runner: CLIRunner, api_client: TestClient, sample_png_file: Path
    ) -> None:
        cli_runner.run_json("create", "--summary", "Comment Lifecycle Host", "--description", "<p>Host body</p>")
        body_file = tmp_path / "cmt2.md"
        body_file.write_text("File comment **marker_file_token**", encoding="utf-8")

        att_a = tmp_path / "att_alpha.txt"
        att_a.write_text("alpha", encoding="utf-8")
        att_b = tmp_path / "att_beta.txt"
        att_b.write_text("beta", encoding="utf-8")

        c1 = cli_runner.run_json(
            "comment", "add", "1", "--author", "alice", "--body", "<p>Initial phrase <strong>obsidian_term_v1</strong></p>", "--attach", str(att_a)
        )
        c2 = cli_runner.run_json(
            "comment", "add", "1", "--author", "bob", "--body-file", str(body_file), "--image", str(sample_png_file), "--image-alt", "C2 Diagram"
        )
        c3 = cli_runner.run_json(
            "comment", "add", "1", "--author", "carol", "--stdin", stdin_text="Stdin comment *marker_stdin_token*"
        )
        assert c1["is_edited"] is False
        assert cli_runner.run_json("show", "1")["comment_count"] == 3

        # Empty edits rejected on c1
        for empty in ("", "   ", "<p></p>", "<script>alert(1)</script>"):
            assert cli_runner.run("comment", "edit", "1", str(c1["id"]), "--body", empty, "--json").returncode == 1
            assert api_client.patch(f"/api/issues/1/comments/{c1['id']}", json={"body": empty}).status_code == 400

        # Multi-edit #1: replace text, add full formatting + link + image + XSS payload
        time.sleep(0.002)
        e1 = cli_runner.run_json(
            "comment",
            "edit",
            "1",
            str(c1["id"]),
            "--body",
            "<p><b>Bold</b> <i>Italic</i> <u>Under</u> <s>Strike</s> <code>fn()</code></p>"
            "<ul><li>L1</li></ul><ol><li>N1</li></ol>"
            '<a href="https://example.com/v2">LinkV2</a>'
            "<p>Term <strong>sapphire_term_v2</strong></p>"
            '<script>evil()</script><img src="x" onerror="evil()" />',
            "--image-url",
            "https://example.com/c1.png",
        )
        assert e1["is_edited"] is True
        assert e1["updated_at"] > c1["updated_at"]
        assert "<script" not in e1["body"].lower() and "onerror" not in e1["body"].lower()
        assert cli_runner.run_json("search", "obsidian_term_v1")["total"] == 0
        assert cli_runner.run_json("search", "sapphire_term_v2")["total"] == 1

        # Multi-edit #2: attachment-only edit without --body swaps att_a -> att_b
        e2 = cli_runner.run_json(
            "comment",
            "edit",
            "1",
            str(c1["id"]),
            "--remove-attachment",
            str(c1["attachments"][0]["id"]),
            "--attach",
            str(att_b),
        )
        assert [a["filename"] for a in e2["attachments"]] == ["att_beta.txt"]
        assert cli_runner.run_json("search", "att_alpha")["total"] == 0
        assert cli_runner.run_json("search", "att_beta")["total"] == 1

        # Multi-edit #3: update comment text again via API PATCH
        time.sleep(0.002)
        e3 = api_client.patch(
            f"/api/issues/1/comments/{c1['id']}",
            json={"body": "<p>Final <em>emerald_term_v3</em></p>", "actor": "alice"},
        )
        assert e3.status_code == 200
        assert e3.json()["is_edited"] is True
        assert e3.json()["updated_at"] > e1["updated_at"]
        assert cli_runner.run_json("search", "sapphire_term_v2")["total"] == 0
        assert cli_runner.run_json("search", "emerald_term_v3")["total"] == 1

        # Delete c1 while keeping c2 and c3 -> verify count, FTS scrub, disk cleanup, and activity log
        att_b_path = cli_runner.default_data_dir / "assets" / e2["attachments"][0]["asset_id"]
        assert att_b_path.is_file()
        cli_runner.run_json("comment", "delete", "1", str(c1["id"]), "--yes")
        assert not att_b_path.exists()
        assert cli_runner.run_json("show", "1")["comment_count"] == 2
        assert cli_runner.run_json("search", "emerald_term_v3")["total"] == 0
        assert cli_runner.run_json("search", "att_beta")["total"] == 0
        assert cli_runner.run_json("search", "marker_file_token")["total"] == 1
        assert cli_runner.run_json("search", "marker_stdin_token")["total"] == 1

        history = cli_runner.run_json("history", "1")["activity"]
        assert [ev["id"] for ev in history] == sorted(ev["id"] for ev in history)
        event_types = [ev["event_type"] for ev in history]
        for expected_ev in (
            "issue_created",
            "comment_added",
            "attachment_added",
            "attachment_removed",
            "comment_edited",
            "comment_deleted",
        ):
            assert expected_ev in event_types


class TestRelationshipsCloneArchiveBulkDeleteAndPaginationSearchSortMatrix:
    """Verify all relationship types, clone evolution, archive/delete, bulk ops, pagination, sorts, and offset import."""

    def test_all_relationship_types_errors_and_bidirectional_removal(
        self, cli_runner: CLIRunner, api_client: TestClient
    ) -> None:
        for idx in range(1, 5):
            cli_runner.run_json("create", "--summary", f"Rel Issue {idx}", "--description", f"<p>Body {idx}</p>")

        # All 4 relationship types
        r_blocks = cli_runner.run_json("link", "add", "1", "blocks", "2")
        r_blocked_by = cli_runner.run_json("link", "add", "2", "blocked_by", "3")
        r_relates = cli_runner.run_json("link", "add", "3", "relates_to", "4")
        r_dups = cli_runner.run_json("link", "add", "4", "duplicates", "1")

        # Verify bidirectional visibility
        rels_2 = cli_runner.run_json("link", "list", "2")["relationships"]
        assert any(r["relation_type"] == "blocked_by" and r["target_number"] == 1 for r in rels_2)
        assert any(r["relation_type"] == "blocked_by" and r["target_number"] == 3 for r in rels_2)
        rels_3 = cli_runner.run_json("link", "list", "3")["relationships"]
        assert any(r["relation_type"] == "blocks" and r["target_number"] == 2 for r in rels_3)
        rels_4 = cli_runner.run_json("link", "list", "4")["relationships"]
        assert any(r["relation_type"] == "relates_to" and r["target_number"] == 3 for r in rels_4)
        assert any(r["relation_type"] == "duplicates" and r["target_number"] == 1 for r in rels_4)

        # Error cases: self-link, duplicate, inverse duplicate, non-existent target
        assert cli_runner.run("link", "add", "1", "blocks", "1", "--json").returncode == 1
        assert api_client.post("/api/issues/1/relationships", json={"relation_type": "blocks", "target_number": 1}).status_code == 409
        assert cli_runner.run("link", "add", "1", "blocks", "2", "--json").returncode == 1
        assert api_client.post("/api/issues/2/relationships", json={"relation_type": "blocked_by", "target_number": 1}).status_code == 409
        assert cli_runner.run("link", "add", "1", "blocks", "999", "--json").returncode == 2
        assert api_client.post("/api/issues/1/relationships", json={"relation_type": "blocks", "target_number": 999}).status_code == 404

        # Remove from partner/target side clears both sides
        cli_runner.run_json("link", "remove", "2", str(r_blocks["id"]))
        assert not any(r["id"] == r_blocks["id"] for r in cli_runner.run_json("link", "list", "1")["relationships"])
        assert not any(r["id"] == r_blocks["id"] for r in cli_runner.run_json("link", "list", "2")["relationships"])
        assert r_blocked_by["id"] and r_relates["id"] and r_dups["id"]

    def test_clone_independent_evolution_archive_restore_and_permanent_delete_cleanup(
        self, tmp_path: Path, cli_runner: CLIRunner, sample_png_file: Path
    ) -> None:
        shared_doc = tmp_path / "shared_spec.txt"
        shared_doc.write_text("Shared specification bytes", encoding="utf-8")
        cmt_only_doc = tmp_path / "comment_only.txt"
        cmt_only_doc.write_text("Comment-only attachment", encoding="utf-8")

        orig = cli_runner.run_json(
            "create",
            "--summary",
            "Original Closed Issue",
            "--description",
            "<p>Rich <strong>original_token_91</strong> body</p>",
            "--status",
            "closed",
            "--priority",
            "high",
            "--label",
            "core",
            "--image",
            str(sample_png_file),
            "--attach",
            str(shared_doc),
        )
        assert orig["closed_at"] is not None
        orig_cmt = cli_runner.run_json("comment", "add", "1", "--body", "<p>Orig comment</p>", "--attach", str(cmt_only_doc))
        partner = cli_runner.run_json("create", "--summary", "Partner Issue", "--description", "<p>Partner</p>")
        cli_runner.run_json("link", "add", "1", "blocks", str(partner["number"]))

        cloned = cli_runner.run_json("clone", "1")
        assert cloned["number"] == 3
        assert cloned["cloned_from"] == 1
        assert cloned["status"] == "open"
        assert cloned["closed_at"] is None
        assert cloned["labels"] == ["core"]
        assert cloned["attachment_count"] == 1
        assert cloned["attachments"][0]["filename"] == "shared_spec.txt"

        # Independent evolution on clone does not alter original
        cli_runner.run_json("edit", "3", "--summary", "Evolved Clone", "--priority", "low", "--add-label", "clone-only")
        orig_after = cli_runner.run_json("show", "1")
        assert orig_after["summary"] == "Original Closed Issue"
        assert orig_after["labels"] == ["core"]

        # Archive + restore (including unarchive alias) + conflicting flags error
        cli_runner.run_json("archive", "3")
        assert 3 not in [i["number"] for i in cli_runner.run_json("list")["items"]]
        assert 3 in [i["number"] for i in cli_runner.run_json("list", "--include-archived")["items"]]
        assert [i["number"] for i in cli_runner.run_json("list", "--archived-only")["items"]] == [3]
        assert cli_runner.run("list", "--include-archived", "--archived-only", "--json").returncode == 1
        cli_runner.run_json("unarchive", "3")
        assert 3 in [i["number"] for i in cli_runner.run_json("list")["items"]]

        # Delete original permanently -> partner link & comment-only asset cleaned; shared clone assets remain intact!
        shared_asset_path = cli_runner.default_data_dir / "assets" / cloned["attachments"][0]["asset_id"]
        inline_asset_path = cli_runner.default_data_dir / "assets" / cloned["description_images"][0]["asset_id"]
        cmt_asset_path = cli_runner.default_data_dir / "assets" / orig_cmt["attachments"][0]["asset_id"]
        assert shared_asset_path.is_file() and inline_asset_path.is_file() and cmt_asset_path.is_file()

        cli_runner.run_json("delete", "1", "--yes")
        assert cli_runner.run("show", "1", "--json").returncode == 2
        assert not cmt_asset_path.exists()
        assert shared_asset_path.is_file()
        assert inline_asset_path.is_file()
        assert cli_runner.run_json("link", "list", str(partner["number"]))["relationships"] == []
        assert cli_runner.run_json("search", "comment_only")["total"] == 0

        # Bulk update (--unassign, --clear-labels, --set-labels) + validation error + bulk delete
        assert cli_runner.run("bulk", "update", "2", "3", "--json").returncode == 1
        cli_runner.run_json(
            "bulk", "update", "2", "3", "--status", "in_progress", "--priority", "medium", "--assignee", "temp_dev", "--set-labels", "b1,b2"
        )
        cli_runner.run_json("bulk", "update", "2", "3", "--unassign", "--clear-labels")
        for n in ("2", "3"):
            item = cli_runner.run_json("show", n)
            assert item["assignee"] is None and item["labels"] == []

        cli_runner.run_json("bulk", "delete", "2", "3", "--yes")
        assert not shared_asset_path.exists()
        assert not inline_asset_path.exists()
        assert cli_runner.run_json("list")["total"] == 0

    def test_boundary_pagination_combined_filters_all_6_column_sorts_fts_scrub_and_offset_import(
        self, tmp_path: Path, cli_runner: CLIRunner, api_client: TestClient, sample_png_file: Path, png_bytes: bytes
    ) -> None:
        # Empty state pagination
        empty_cli = cli_runner.run_json("list", "--page", "5", "--per-page", "5")
        assert empty_cli["total"] == 0 and empty_cli["total_pages"] == 1 and empty_cli["page"] == 1
        assert cli_runner.run("list", "--page", "0", "--json").returncode == 1
        assert cli_runner.run("list", "--per-page", "501", "--json").returncode == 1

        # Seed 6 issues with slight sleep so created_at is strictly ordered 1..6
        specs = [
            ("Charlie bug", "<p>Body 1</p>", "blocked", "low", "bug", "tag1,shared", "alice", "repA", "M1"),
            ("Alpha feature", "<p>Body 2</p>", "open", "critical", "feature", "tag2,shared", "bob", "repB", "M2"),
            ("Echo task", "<p>Body 3</p>", "resolved", "high", "task", "tag1", "alice", "repA", "M1"),
            ("Bravo improve", "<p>Body 4</p>", "in_progress", "medium", "improvement", "tag2,shared", "bob", "repA", "M1"),
            ("Delta closed", "<p>Body 5</p>", "closed", "high", "bug", "tag1", "carol", "repB", "M2"),
            ("Foxtrot extra", "<p>Body 6</p>", "open", "low", "task", "tag3", "carol", "repB", "M2"),
        ]
        for summary, desc, st, prio, itype, lbls, asg, rep, ms in specs:
            time.sleep(0.002)
            cli_runner.run_json(
                "create",
                "--summary",
                summary,
                "--description",
                desc,
                "--status",
                st,
                "--priority",
                prio,
                "--type",
                itype,
                "--labels",
                lbls,
                "--assignee",
                asg,
                "--reporter",
                rep,
                "--milestone",
                ms,
            )

        # Update issue #2 last so updated_at order differs from created_at order
        time.sleep(0.003)
        bin_att = tmp_path / "unique_att_token.bin"
        bin_att.write_bytes(b"\x10\x20\x30")
        cli_runner.run_json(
            "edit",
            "2",
            "--summary",
            "Alpha feature edited",
            "--description",
            "<p>Updated body with <strong>quasar_new_desc</strong></p>",
            "--image",
            str(sample_png_file),
            "--attach",
            str(bin_att),
        )

        # Boundary pagination & --page-size alias & clamping
        p_clamped = cli_runner.run_json("list", "--page", "99", "--page-size", "5")
        assert p_clamped["page"] == 2 and p_clamped["total_pages"] == 2 and [i["number"] for i in p_clamped["items"]] == [6]

        # Simultaneous combined multi-criteria filters + date range + search
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        combined = cli_runner.run_json(
            "list",
            "--status",
            "open",
            "--priority",
            "critical",
            "--type",
            "feature",
            "--label",
            "tag2,shared",
            "--assignee",
            "bob",
            "--reporter",
            "repB",
            "--milestone",
            "M2",
            "--created-from",
            today,
            "--created-to",
            today,
            "--updated-from",
            today,
            "--updated-to",
            today,
            "--search",
            "quasar_new_desc",
        )
        assert [i["number"] for i in combined["items"]] == [2]

        # Verify ALL 6 sortable columns (asc & desc) in CLI & API
        expected_orders: dict[str, list[int]] = {
            "number": [1, 2, 3, 4, 5, 6],
            "created_at": [1, 2, 3, 4, 5, 6],
            "updated_at": [1, 3, 4, 5, 6, 2],
            "priority": [1, 6, 4, 3, 5, 2],
            "status": [2, 6, 4, 1, 3, 5],
            "summary": [2, 4, 1, 5, 3, 6],
        }
        for col, asc_nums in expected_orders.items():
            cli_asc = [i["number"] for i in cli_runner.run_json("list", "--sort-by", col, "--sort-order", "asc")["items"]]
            cli_desc = [i["number"] for i in cli_runner.run_json("list", "--sort-by", col, "--sort-order", "desc")["items"]]
            api_asc = [i["number"] for i in api_client.get(f"/api/issues?sort_by={col}&sort_order=asc").json()["items"]]
            api_desc = [i["number"] for i in api_client.get(f"/api/issues?sort_by={col}&sort_order=desc").json()["items"]]
            assert cli_asc == asc_nums and api_asc == asc_nums, f"asc mismatch on {col}: {cli_asc} vs {asc_nums}"
            if col in ("number", "created_at", "updated_at", "summary"):
                assert cli_desc == list(reversed(asc_nums)) and api_desc == list(reversed(asc_nums))
            else:
                # Ties broken by number ASC in SQLite storage contract
                assert cli_desc[0] != cli_asc[0]
                assert api_desc == cli_desc

        # FTS5 stale-term scrubbing on description/summary edits & attachment removal
        assert cli_runner.run_json("search", "architecture_diagram")["total"] == 1
        assert cli_runner.run_json("search", "unique_att_token")["total"] == 1
        cli_runner.run_json("edit", "2", "--summary", "Alpha final", "--description", "<p>Replaced text</p>")
        assert cli_runner.run_json("search", "quasar_new_desc")["total"] == 0
        assert cli_runner.run_json("search", "architecture_diagram")["total"] == 0
        assert cli_runner.run_json("search", "Alpha final")["total"] == 1

        # Archive #5 and clone #2, edit a comment on #2, then test export & non-empty destination import
        cli_runner.run_json("archive", "5")
        c_on_2 = cli_runner.run_json("comment", "add", "2", "--body", "<p>Initial cmt</p>", "--attach", str(bin_att))
        cli_runner.run_json("comment", "edit", "2", str(c_on_2["id"]), "--body", "<p>Edited cmt</p>")
        cloned_2 = cli_runner.run_json("clone", "2")  # becomes #7, cloned_from=2
        cli_runner.run_json("link", "add", "2", "blocks", str(cloned_2["number"]))

        # API export flags parity
        exp_all = api_client.get("/api/export?format=json").json()
        assert exp_all["count"] == 7  # includes archived #5
        exp_excl = api_client.get("/api/export?format=json&include_archived=false").json()
        assert exp_excl["count"] == 6
        exp_arch_only = api_client.get("/api/export?format=json&archived_only=true").json()
        assert exp_arch_only["count"] == 1 and exp_arch_only["issues"][0]["number"] == 5
        exp_single = api_client.get("/api/export?format=json&issue=2").json()
        assert exp_single["count"] == 1

        # Import into NON-EMPTY destination store (pre-seeded with 2 issues + 2 comments) -> remaps IDs & numbers cleanly!
        dest = IssueStore(tmp_path / "non_empty_dest")
        try:
            s1 = dest.create_issue("Existing Dest 1", "<p>Dest 1</p>")
            s2 = dest.create_issue("Existing Dest 2", "<p>Dest 2</p>")
            dest.add_comment(s1["number"], "<p>Dest c1</p>")
            dest.add_comment(s2["number"], "<p>Dest c2</p>")

            imp_res = import_issues_json(dest, json.dumps(exp_all), actor="migrator")
            assert imp_res["imported_count"] == 7
            # Issue #2 became #4, #5 became #7, #7 (clone of #2) became #9
            offset_map = {orig_num: new_num for orig_num, new_num in zip([i["number"] for i in exp_all["issues"]], imp_res["imported_numbers"])}
            imp_2 = dest.get_issue(offset_map[2])
            imp_5 = dest.get_issue(offset_map[5])
            imp_7 = dest.get_issue(offset_map[7])

            assert imp_5["archived"] is True
            assert imp_5["closed_at"] is not None
            assert imp_7["cloned_from"] == offset_map[2]
            assert imp_2["comments"][0]["is_edited"] is True
            assert imp_2["comments"][0]["attachments"][0]["filename"] == "unique_att_token.bin"
            fpath, _ = dest.get_attachment(imp_2["number"], imp_2["comments"][0]["attachments"][0]["id"])
            assert fpath.read_bytes() == b"\x10\x20\x30"
            assert any(
                r["relation_type"] == "blocks" and r["target_number"] == offset_map[7]
                for r in imp_2["relationships"]
            )
            assert offset_map[2] in [i["number"] for i in dest.list_issues(search="unique_att_token")["items"]]
        finally:
            dest.close()
