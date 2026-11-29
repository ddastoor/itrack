"""Comprehensive regression tests covering all v1.1.1 bug-hunt hardening fixes."""

from __future__ import annotations

import base64
import importlib.util
import json
import marshal
import os
import shutil
import sqlite3
import struct
import subprocess
import sys
import urllib.parse
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from typing import Any

import pytest
from fastapi.testclient import TestClient

from itrack_core.exporter import export_issues, import_issues_json
from itrack_core.models import (
    ConflictError,
    SYNC_POINT_MARKER,
    ValidationError,
    parse_issue_number,
    parse_positive_int,
)
from itrack_core.richtext import (
    render_rich_html_for_cli,
    sanitize_rich_html,
    validate_mandatory_rich_text,
)
from itrack_core.server_ctl import _check_health, _validate_host, restart_server
from itrack_core.storage import IssueStore, init_workspace, verify_itrack_directory
from tests.unit_and_cli.conftest import CLIRunner, REPO_ROOT


def _build_stub_core_egg(dest_dir: Path, filename: str, version_str: str) -> Path:
    """Create a minimal sourceless .pyc .egg that reports `itrack {version_str}` on `--version`."""
    egg_path = dest_dir / filename
    code_init = compile("", "itrack_core/__init__.py", "exec", dont_inherit=True)
    code_cli = compile(
        f"import sys\ndef run_cli(argv=None):\n    sys.stdout.write('itrack {version_str}\\n')\n    return 0\n",
        "itrack_core/cli.py",
        "exec",
        dont_inherit=True,
    )
    code_models = compile(
        f"ITrackError = Exception\nVERSION = '{version_str}'\n",
        "itrack_core/models.py",
        "exec",
        dont_inherit=True,
    )
    code_server_ctl = compile(
        "def _validate_host(h): return h\ndef _validate_port(p): return p\n",
        "itrack_core/server_ctl.py",
        "exec",
        dont_inherit=True,
    )
    code_storage = compile("def resolve_data_dir(x=None): return x\n", "itrack_core/storage.py", "exec", dont_inherit=True)

    def _pyc(co: Any) -> bytes:
        return importlib.util.MAGIC_NUMBER + struct.pack("<III", 0, 1732838400, 0) + marshal.dumps(co)

    with zipfile.ZipFile(egg_path, "w") as zf:
        zf.writestr("itrack_core/__init__.pyc", _pyc(code_init))
        zf.writestr("itrack_core/cli.pyc", _pyc(code_cli))
        zf.writestr("itrack_core/models.pyc", _pyc(code_models))
        zf.writestr("itrack_core/server_ctl.pyc", _pyc(code_server_ctl))
        zf.writestr("itrack_core/storage.pyc", _pyc(code_storage))
    return egg_path


class TestEggPackagingPrecedence:
    def test_multi_version_and_py_tag_egg_precedence(self, tmp_path: Path) -> None:
        bundle_dir = tmp_path / "egg_bundle"
        bundle_dir.mkdir()
        shutil.copy2(REPO_ROOT / "itrack.py", bundle_dir / "itrack.py")

        py_tag = f"py{sys.version_info.major}.{sys.version_info.minor}"
        _build_stub_core_egg(bundle_dir, f"itrack_core-1.0.0-{py_tag}.egg", "1.0.0")
        _build_stub_core_egg(bundle_dir, f"itrack_core-1.2.0-{py_tag}.egg", "1.2.0")
        _build_stub_core_egg(bundle_dir, f"itrack_core-1.10.0-{py_tag}.egg", "1.10.0")
        _build_stub_core_egg(bundle_dir, "itrack_core-9.9.9-py3.99.egg", "9.9.9")

        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        proc = subprocess.run(
            [sys.executable, "-B", "-S", str(bundle_dir / "itrack.py"), "--version"],
            cwd=str(bundle_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert proc.returncode == 0, f"STDERR={proc.stderr}"
        assert proc.stdout.strip() == "itrack 1.10.0"


class TestRichTextAndCommonMarkHardening:
    def test_embed_and_self_closing_drop_tags_preserve_following_content(self) -> None:
        h1 = sanitize_rich_html('<embed src="clip.mp4"><p>Steps preserved</p>')
        assert h1 == "<p>Steps preserved</p>"

        h2 = sanitize_rich_html(
            '<svg viewBox="0 0 16 16" /><iframe src="https://x.test" /><script src="x.js" /><p>Still here</p>'
        )
        assert h2 == "<p>Still here</p>"

        h3 = sanitize_rich_html('<script><img src="/x.png"><input type="text">ignored</script><p>After script</p>')
        assert h3 == "<p>After script</p>"

    def test_sync_point_colon_reference_not_eaten_by_commonmark(self, store: IssueStore) -> None:
        issue = store.create_issue(summary="Sync ref host", description="<p>Body</p>")
        c1 = store.sync_comment(issue["number"], "[SYNC-POINT]: ready")
        assert SYNC_POINT_MARKER in c1["body_text"]
        assert "ready" in c1["body_text"]

        c2 = store.add_comment(issue["number"], "[SYNC-POINT]: /src/auth.py\n\nFixed token refresh")
        assert "[SYNC-POINT]: /src/auth.py" in c2["body_text"]
        assert "Fixed token refresh" in c2["body_text"]

        ctx = store.get_issue_context(issue["number"])
        assert ctx["sync_point_count"] == 2

    def test_canonical_pre_code_preserved_across_append_and_export_import(
        self, tmp_path: Path, store: IssueStore
    ) -> None:
        md_body = "---\n\n```python\ndef f():\n    x = 1\n\n    y = **2**\n```"
        issue = store.create_issue(summary="Pre code host", description=md_body)
        assert "<pre>" in issue["description"]
        assert "**2**" in issue["description"]

        cmt = store.add_comment(issue["number"], md_body)
        appended = store.append_comment(issue["number"], cmt["id"], "Appended note")
        assert "**2**" in appended["body"]
        assert "<strong>2</strong>" not in appended["body"]

        exported = export_issues(store, fmt="json")
        store2 = IssueStore(tmp_path / "dest_pre_code")
        try:
            imp = import_issues_json(store2, exported)
            reimp_iss = imp["issues"][0]
            assert "**2**" in reimp_iss["description"]
            assert "<strong>2</strong>" not in reimp_iss["description"]
            assert "**2**" in reimp_iss["comments"][0]["body"]
        finally:
            store2.close()

    def test_markdown_data_uris_control_chars_zwsp_and_multiline_blockquote(self) -> None:
        html_bmp, _, imgs_bmp = validate_mandatory_rich_text("![bmp](data:image/bmp;base64,Qk0=)")
        assert "<img " in html_bmp and len(imgs_bmp) == 1

        html_jpg, _, imgs_jpg = validate_mandatory_rich_text("![jpg](data:image/jpg;base64,/9j/4AAQ)")
        assert "<img " in html_jpg and len(imgs_jpg) == 1

        safe_link = sanitize_rich_html('<a href="\x01https://example.com/a\n">click</a>')
        assert safe_link == '<a href="https://example.com/a">click</a>'

        with pytest.raises(ValidationError):
            validate_mandatory_rich_text("\u200b", field_label="Description")

        bq_text = render_rich_html_for_cli("<blockquote><p>Para 1</p><p>Para 2</p></blockquote>")
        assert bq_text == "> Para 1\n> Para 2"


class TestStorageSearchRelationsAndProvenance:
    def test_unicode_digits_and_large_ints_rejected_cleanly(self, store: IssueStore) -> None:
        for bad in ("²", "#①", 10**20, "99999999999999999999"):
            with pytest.raises(ValidationError):
                parse_issue_number(bad)
        for bad in ("²", 10**20):
            with pytest.raises(ValidationError):
                parse_positive_int(bad)

        store.create_issue(summary="Normal issue", description="<p>Body</p>")
        res = store.list_issues(search="step ① 99999999999999999999")
        assert res["total"] == 0

    def test_unicode_fts_and_punctuated_search_accuracy(self, store: IssueStore) -> None:
        i1 = store.create_issue(summary="Create login form", description="<p>Form validation</p>")
        i2 = store.create_issue(summary="Überprüfung fehlgeschlagen in C++ module", description="<p>Details</p>")
        i3 = store.create_issue(summary="Привет мир service", description="<p>Unicode summary</p>")
        store.sync_comment(i1["number"], "Ready for review")

        assert [it["number"] for it in store.list_issues(search="überprüfung")["items"]] == [i2["number"]]
        assert [it["number"] for it in store.list_issues(search="привет")["items"]] == [i3["number"]]
        assert [it["number"] for it in store.list_issues(search="C++")["items"]] == [i2["number"]]
        assert [it["number"] for it in store.list_issues(search=SYNC_POINT_MARKER)["items"]] == [i1["number"]]

    def test_inbound_duplicated_by_relationship_can_be_unlinked(
        self, store: IssueStore, cli_runner: CLIRunner
    ) -> None:
        cli_runner.run_json("create", "--summary", "Dup source", "--description", "<p>One</p>")
        cli_runner.run_json("create", "--summary", "Dup target", "--description", "<p>Two</p>")
        cli_runner.run_json("link", "add", "1", "duplicates", "2")

        rm_res = cli_runner.run_json("link", "remove", "2", "--type", "duplicated_by", "--target", "1")
        assert rm_res["deleted"] is True
        assert cli_runner.run_json("link", "list", "2")["relationships"] == []

    def test_special_uri_chars_in_workspace_path_and_foreign_server_json(self, tmp_path: Path) -> None:
        ws = tmp_path / "c#?100%20dir" / "itrack-issues"
        init_res = init_workspace(ws)
        assert init_res["verified"] is True
        ver = verify_itrack_directory(ws)
        assert ver["valid_provenance"] is True
        st = IssueStore(ws)
        try:
            created = st.create_issue(summary="Special path issue", description="<p>Works cleanly</p>")
            assert created["number"] == 1
        finally:
            st.close()

        foreign_list = tmp_path / "foreign_json_list"
        foreign_list.mkdir()
        (foreign_list / "server.json").write_text("[1, 2, 3]", encoding="utf-8")
        with pytest.raises(ConflictError) as exc_info:
            verify_itrack_directory(foreign_list)
        assert exc_info.value.code == "foreign_directory"

        foreign_bad = tmp_path / "foreign_json_bad"
        foreign_bad.mkdir()
        (foreign_bad / "server.json").write_text("{corrupt", encoding="utf-8")
        with pytest.raises(ConflictError) as exc_info2:
            verify_itrack_directory(foreign_bad)
        assert exc_info2.value.code == "foreign_directory"


class TestAtomicExporterAndImporter:
    def test_import_rollback_on_later_issue_failure_leaves_zero_state_and_assets(
        self, tmp_path: Path, png_bytes: bytes
    ) -> None:
        dest_dir = tmp_path / "atomic_dest"
        st = IssueStore(dest_dir)
        try:
            bad_bundle = {
                "labels": [{"name": "atomic-lbl", "color": "#ff0000"}],
                "assets": [
                    {
                        "asset_id": "a1.png",
                        "original_filename": "img.png",
                        "mime_type": "image/png",
                        "alt": "shot",
                        "data_base64": base64.b64encode(png_bytes).decode("ascii"),
                    }
                ],
                "issues": [
                    {
                        "number": 1,
                        "summary": "Valid first",
                        "description": '<p><img src="/api/assets/a1.png" data-asset-id="a1.png" /></p>',
                    },
                    {
                        "number": 2,
                        "summary": "   ",  # invalid
                        "description": "<p>Broken</p>",
                    },
                ],
            }
            with pytest.raises(ValidationError):
                import_issues_json(st, bad_bundle)

            assert st.list_issues(include_archived=True)["total"] == 0
            assert st.list_labels() == []
            assert list((dest_dir / "assets").glob("*")) == []
        finally:
            st.close()

    def test_single_cloned_issue_export_avoids_self_ref_and_normalizes_timestamps(
        self, tmp_path: Path, store: IssueStore
    ) -> None:
        a = store.create_issue(summary="Original", description="<p>Orig</p>")
        b = store.create_issue(summary="Clone of orig", description="<p>Clone</p>")
        store.add_relationship(a["number"], "blocks", b["number"])
        cloned = store.clone_issue(a["number"])

        single_json = export_issues(store, fmt="json", issue_number=cloned["number"])
        dest = IssueStore(tmp_path / "single_clone_dest")
        try:
            imp = import_issues_json(dest, single_json)
            assert imp["issues"][0]["cloned_from"] is None

            # Un-microsecond UTC timestamp should still match created_to date bound
            ts_bundle = {
                "issues": [
                    {
                        "summary": "Edge timestamp",
                        "description": "<p>Date edge</p>",
                        "created_at": "2026-05-01T23:59:59Z",
                        "updated_at": "2026-05-01T23:59:59Z",
                    }
                ]
            }
            imp2 = import_issues_json(dest, ts_bundle)
            found = dest.list_issues(created_to="2026-05-01")
            assert imp2["imported_numbers"][0] in [it["number"] for it in found["items"]]
        finally:
            dest.close()


class TestCLIAndServerControlHardening:
    def test_cli_file_errors_orphan_rollback_flags_and_json_hint(
        self, tmp_path: Path, cli_runner: CLIRunner, sample_png_file: Path
    ) -> None:
        cli_runner.run_json("create", "--summary", "Host", "--description", "<p>Body</p>")
        cli_runner.run_json("comment", "add", "1", "--body", "<p>First comment</p>")

        bad_utf8 = tmp_path / "bad_utf8.bin"
        bad_utf8.write_bytes(b"\xff\xfe\x00\x80")
        subdir = tmp_path / "subdir"
        subdir.mkdir()

        # Invalid UTF-8 & directory errors must return exit 1 with JSON envelope
        for args in (
            ("create", "--summary", "S", "--description-file", str(bad_utf8), "--json"),
            ("create", "--summary", "S", "--description-file", str(subdir), "--json"),
            ("export", "--output", str(subdir), "--json"),
            ("import", str(bad_utf8), "--json"),
            ("import", str(subdir), "--stdin", "--json"),
            ("--data-dir", "", "list", "--json"),
            ("create", "--summary", "S", "--description", "D", "--image-alt", "too-many", "--json"),
            ("edit", "1", "--assignee", "alice", "--unassign", "--json"),
            ("bulk", "update", "1", "--set-labels", "a", "--clear-labels", "--json"),
            ("--version", "list", "--json"),
            ("--options", "--help", "--json"),
        ):
            r = cli_runner.run(*args)
            assert r.returncode == 1, f"Expected rc=1 for {args}, got {r.returncode}: {r.stdout}"
            assert r.json()["ok"] is False

        # stdin UTF-8 invalid bytes check via raw subprocess
        bad_stdin_proc = subprocess.run(
            [sys.executable, "-B", str(REPO_ROOT / "itrack.py"), "--data-dir", str(cli_runner.default_data_dir),
             "create", "--summary", "S", "--description-stdin", "--json"],
            input=b"\xff\xfe",
            capture_output=True,
            timeout=15,
        )
        assert bad_stdin_proc.returncode == 1
        assert json.loads(bad_stdin_proc.stdout.decode("utf-8"))["ok"] is False

        # Abbreviation disabled: --ini must NOT trigger --init
        abbr_cwd = tmp_path / "no_abbr_cwd"
        abbr_cwd.mkdir()
        abbr_res = cli_runner.run("--ini", cwd=abbr_cwd, use_env_data_dir=False)
        assert abbr_res.returncode == 1
        assert not (abbr_cwd / "itrack-issues").exists()

        # Value "--json" after `--` must NOT print JSON to stdout on error when `--json` flag omitted
        human_err = cli_runner.run("comment", "show", "1", "--", "--json")
        assert human_err.returncode == 1
        assert human_err.stdout == ""
        assert "Error:" in human_err.stderr

        # `--help search --` still prints search help cleanly
        help_res = cli_runner.run("--help", "search", "--")
        assert help_res.returncode == 0
        assert "search" in help_res.stdout.lower()

        # Orphan image asset cleanup when 2nd --image is non-image
        non_img = tmp_path / "notes.txt"
        non_img.write_text("plain text", encoding="utf-8")
        assets_dir = cli_runner.default_data_dir / "assets"
        before_assets = set(p.name for p in assets_dir.glob("*")) if assets_dir.exists() else set()
        img_fail = cli_runner.run(
            "create", "--summary", "O", "--description", "D", "--image", str(sample_png_file), "--image", str(non_img), "--json"
        )
        assert img_fail.returncode == 1
        assert (set(p.name for p in assets_dir.glob("*")) if assets_dir.exists() else set()) == before_assets

        # Atomicity of edit / comment sync with invalid --remove-attachment
        bad_rm = cli_runner.run("edit", "1", "--summary", "SHOULD NOT COMMIT", "--remove-attachment", "999", "--json")
        assert bad_rm.returncode == 2
        assert cli_runner.run_json("show", "1")["summary"] == "Host"

        cmts_before = len(cli_runner.run_json("comment", "list", "1")["comments"])
        bad_sync_rm = cli_runner.run("comment", "sync", "1", "--body", "New", "--remove-attachment", "1", "--json")
        assert bad_sync_rm.returncode == 1
        assert len(cli_runner.run_json("comment", "list", "1")["comments"]) == cmts_before

        # `comment edit 1 1 --status in_progress` transitions status without phantom comment_edited
        st_res = cli_runner.run_json("comment", "edit", "1", "1", "--status", "in_progress")
        assert st_res["is_edited"] is False
        assert cli_runner.run_json("show", "1")["status"] == "in_progress"

        # `comment append 1 1 --sync-point` promotes comment without requiring --body
        app_sp = cli_runner.run_json("comment", "append", "1", "1", "--sync-point")
        assert SYNC_POINT_MARKER in app_sp["body_text"]

    def test_server_ctl_ipv6_health_and_restart_validation(self, tmp_path: Path) -> None:
        assert _validate_host("[::1]") == "::1"
        with pytest.raises(ValidationError):
            _validate_host("http://127.0.0.1")

        # Foreign server returning {"status": "ok"} without data_dir/pid must fail strict health check
        class ForeignHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                body = json.dumps({"status": "ok"}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: Any) -> None:
                pass

        srv = HTTPServer(("127.0.0.1", 0), ForeignHandler)
        t = Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            url = f"http://127.0.0.1:{srv.server_port}"
            assert _check_health(url, timeout=1.0, expected_data_dir=tmp_path, expected_pid=12345) is False
        finally:
            srv.shutdown()
            srv.server_close()
            t.join(timeout=2)

        # Restart with corrupt port in server.json must ignore corrupt port and start cleanly
        ws = tmp_path / "corrupt_meta_srv"
        init_workspace(ws)
        (ws / "server.json").write_text(json.dumps({"host": "127.0.0.1", "port": 99999}), encoding="utf-8")
        try:
            res = restart_server(ws, port=0)
            assert res["running"] is True and res["healthy"] is True
        finally:
            from itrack_core.server_ctl import stop_server
            stop_server(ws, force=True)


class TestRESTAPIHardening:
    def test_rest_api_rejects_bad_utf8_surrogates_and_wrong_types_cleanly(self, api_client: TestClient) -> None:
        r_created = api_client.post("/api/issues", json={"summary": "API Host", "description": "<p>Body</p>"})
        assert r_created.status_code == 201
        api_client.post("/api/issues/1/comments", json={"body": "<p>Normal comment</p>"})

        # Bad UTF-8 bytes & lone surrogates
        assert api_client.post("/api/issues", content=b"\xff\xfe", headers={"Content-Type": "application/json"}).status_code == 400
        assert api_client.post("/api/import", content=b"\xff\xfe", headers={"Content-Type": "application/json"}).status_code == 400
        assert api_client.post(
            "/api/issues",
            content=b'{"summary": "s \\ud800", "description": "<p>d</p>"}',
            headers={"Content-Type": "application/json"},
        ).status_code == 400

        # Non-boolean strings must be rejected (400) instead of treated as truthy True
        assert api_client.post(
            "/api/issues/1/comments/sync",
            json={"body": "<p>Sync</p>", "replace_latest": "false"},
        ).status_code == 400
        assert api_client.post(
            "/api/issues/1/comments/1/append",
            json={"body": "<p>App</p>", "as_sync_point": "false"},
        ).status_code == 400
        assert api_client.patch("/api/issues/1", json={"unassign": "false"}).status_code == 400

        # Wrong field types & explicit null mandatory fields
        for method, url, payload in (
            ("POST", "/api/issues", {"summary": "S", "description": "<p>D</p>", "status": False}),
            ("POST", "/api/issues", {"summary": "S", "description": "<p>D</p>", "labels": 123}),
            ("POST", "/api/issues", {"summary": "S", "description": "<p>D</p>", "relationships": 123}),
            ("PATCH", "/api/issues/1", {"summary": None}),
            ("PATCH", "/api/issues/1", {"actor": 123, "status": "resolved"}),
            ("POST", "/api/labels", {"name": 123}),
            ("POST", "/api/issues/1/comments", {"body": "<p>ok</p>", "author": 123}),
        ):
            resp = api_client.request(method, url, json=payload)
            assert resp.status_code == 400, f"Expected 400 for {method} {url} {payload}, got {resp.status_code}: {resp.text}"

        # Non-Latin-1 (UTF-8 / emoji) attachment download returns 200 (not 500 UnicodeEncodeError)
        up = api_client.post(
            "/api/issues/1/attachments",
            files={"file": ("bug🐛—仕様.txt", b"utf8 payload", "text/plain")},
        )
        assert up.status_code == 201
        att_id = up.json()["id"]
        dl = api_client.get(f"/api/issues/1/attachments/{att_id}/download")
        assert dl.status_code == 200
        assert dl.content == b"utf8 payload"
        assert "utf-8''" in dl.headers.get("content-disposition", "").lower()

        # Comment status transition + body-less comment_id sync promotion via REST API
        sync_prom = api_client.post(
            "/api/issues/1/comments/sync",
            json={"comment_id": 1, "status": "resolved", "author": "api-syncer"},
        )
        assert sync_prom.status_code == 200
        assert SYNC_POINT_MARKER in sync_prom.json()["body_text"]
        assert api_client.get("/api/issues/1").json()["status"] == "resolved"
