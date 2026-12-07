"""Comprehensive spec-anchored tests for 'todo' type, new CLI command sets, REST endpoints, and multi-agent handoffs."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from fastapi.testclient import TestClient

from itrack_core.models import SYNC_POINT_MARKER, VALID_ISSUE_TYPES
from itrack_core.storage import IssueStore
from tests.unit_and_cli.conftest import CLIRunner


class TestTodoLifecycleAndExports:
    """Verify 'todo' issue type end-to-end across CLI, REST API, storage, exports, and JSON import."""

    def test_todo_create_filter_transitions_bulk_and_exports_cli_api_parity(
        self, tmp_path: Path, cli_runner: CLIRunner, api_client: TestClient, sample_png_file: Path
    ) -> None:
        assert "todo" in VALID_ISSUE_TYPES

        # 1. /api/meta advertises all 5 issue types including 'todo'
        meta = api_client.get("/api/meta")
        assert meta.status_code == 200
        assert meta.json()["issue_types"] == ["bug", "feature", "task", "improvement", "todo", "epic", "story", "subtask", "repo"]

        # 1b. /api/features and `itrack.py features --json` reflect all updated catalog entries
        api_feats = api_client.get("/api/features")
        assert api_feats.status_code == 200
        cli_feats = cli_runner.run_json("features")
        assert api_feats.json()["total"] == 20 and cli_feats["total"] == 20
        feat_by_slug = {f["slug"]: f for f in cli_feats["features"]}
        assert feat_by_slug == {f["slug"]: f for f in api_feats.json()["features"]}
        assert "todo" in feat_by_slug["issue-creation"]["description"]
        assert "+ Todo" in feat_by_slug["issue-creation"]["ui_location"]
        assert "todo add" in feat_by_slug["issue-creation"]["cli_command"]
        assert "todo" in feat_by_slug["multi-field-filtering"]["description"]
        assert "find" in feat_by_slug["multi-field-filtering"]["cli_command"]
        assert "todo list" in feat_by_slug["multi-field-filtering"]["cli_command"]
        assert SYNC_POINT_MARKER in feat_by_slug["issue-detail-and-lookup"]["description"]
        assert "context" in feat_by_slug["issue-detail-and-lookup"]["cli_command"]
        assert "Type" in feat_by_slug["edit-and-workflow"]["ui_location"]
        assert "type <N> <TYPE>" in feat_by_slug["edit-and-workflow"]["cli_command"]
        assert "issue type" in feat_by_slug["bulk-operations"]["description"]
        assert "--type" in feat_by_slug["bulk-operations"]["cli_command"]
        assert "Append, Sync" in feat_by_slug["rich-text-comments"]["title"]
        assert "append|sync" in feat_by_slug["rich-text-comments"]["cli_command"]

        # 2. CLI create --type todo, issue create --type todo, and todo add (inline, file, stdin, image, attach)
        desc_file = tmp_path / "todo_desc.md"
        desc_file.write_text("## Todo Steps\n- Verify secret rotation", encoding="utf-8")
        log_file = tmp_path / "rotation.log"
        log_file.write_text("rotated key_v1 -> key_v2\n", encoding="utf-8")

        i1 = cli_runner.run_json(
            "create",
            "--summary",
            "Todo via create",
            "--description",
            "<p>Created with --type todo</p>",
            "--type",
            "todo",
            "--priority",
            "high",
            "--label",
            "ops",
        )
        assert i1["number"] == 1 and i1["issue_type"] == "todo"

        i2 = cli_runner.run_json(
            "todo",
            "add",
            "--summary",
            "Todo via todo add",
            "--description-file",
            str(desc_file),
            "--priority",
            "medium",
            "--status",
            "in_progress",
            "--image",
            str(sample_png_file),
            "--attach",
            str(log_file),
        )
        assert i2["number"] == 2 and i2["issue_type"] == "todo" and i2["status"] == "in_progress"
        assert i2["attachment_count"] == 1
        assert len(i2["description_images"]) == 1

        i3 = cli_runner.run_json(
            "issue",
            "create",
            "--summary",
            "Task to transition",
            "--description-stdin",
            "--type",
            "task",
            stdin_text="Will transition to todo and back.",
        )
        assert i3["issue_type"] == "task"

        # 3. API creation with issue_type='todo' and type='todo' alias
        r4 = api_client.post(
            "/api/issues",
            json={"summary": "API Todo", "description": "<p>API todo body</p>", "issue_type": "todo"},
        )
        assert r4.status_code == 201 and r4.json()["issue_type"] == "todo"

        r5 = api_client.post(
            "/api/issues",
            json={"summary": "API Type Alias Bug", "description": "<p>API bug body</p>", "type": "bug"},
        )
        assert r5.status_code == 201 and r5.json()["issue_type"] == "bug"

        # 4. Listing & filtering parity: list --type todo, todo list, find --type todo, GET /api/issues?issue_type=todo
        assert [i["number"] for i in cli_runner.run_json("list", "--type", "todo")["items"]] == [1, 2, 4]
        assert [i["number"] for i in cli_runner.run_json("todo", "list")["items"]] == [1, 2, 4]
        assert [i["number"] for i in cli_runner.run_json("todo", "list", "--status", "in_progress")["items"]] == [2]
        assert [i["number"] for i in cli_runner.run_json("todo", "list", "--search", "rotation")["items"]] == [2]
        assert [i["number"] for i in cli_runner.run_json("find", "--type", "todo")["items"]] == [1, 2, 4]
        assert [i["number"] for i in api_client.get("/api/issues?issue_type=todo").json()["items"]] == [1, 2, 4]
        assert [i["number"] for i in api_client.get("/api/issues?type=todo").json()["items"]] == [1, 2, 4]

        # 5. Transitions to & from 'todo' via type, issue type, edit --type, bulk update --type, and HTTP PATCH/bulk
        t3 = cli_runner.run_json("type", "3", "todo")
        assert t3["issue_type"] == "todo"
        t3_back = cli_runner.run_json("issue", "type", "3", "improvement")
        assert t3_back["issue_type"] == "improvement"

        t3_edit = cli_runner.run_json("edit", "3", "--type", "todo")
        assert t3_edit["issue_type"] == "todo"

        p3 = api_client.patch("/api/issues/3", json={"type": "task"})
        assert p3.status_code == 200 and p3.json()["issue_type"] == "task"

        cli_runner.run_json("bulk", "update", "3", "5", "--type", "todo")
        assert [i["number"] for i in cli_runner.run_json("todo", "list")["items"]] == [1, 2, 3, 4, 5]

        api_bulk = api_client.post(
            "/api/issues/bulk",
            json={"action": "update", "issue_numbers": [5], "issue_type": "bug"},
        )
        assert api_bulk.status_code == 200
        assert cli_runner.run_json("show", "5")["issue_type"] == "bug"

        # 6. Export JSON/CSV/Markdown and JSON round-trip import
        cli_runner.run_json("comment", "sync", "1", "--body", "State: pending deploy; Next: verify staging.")
        exp_json = cli_runner.run_ok("export", "--format", "json", "--type", "todo").stdout
        parsed_exp = json.loads(exp_json)
        assert parsed_exp["count"] == 4
        assert all(iss["issue_type"] == "todo" for iss in parsed_exp["issues"])

        exp_csv = cli_runner.run_ok("export", "--format", "csv", "--type", "todo").stdout
        csv_rows = list(csv.DictReader(io.StringIO(exp_csv)))
        assert len(csv_rows) == 4 and all(r["issue_type"] == "todo" for r in csv_rows)

        exp_md = cli_runner.run_ok("export", "--format", "markdown", "--type", "todo").stdout
        assert "**Type:** `todo`" in exp_md
        assert SYNC_POINT_MARKER in exp_md
        assert "Todo via create" in exp_md

        # Round-trip import into clean store preserves todo type and sync-point comments
        dest_dir = tmp_path / "imported_todos"
        imp_res = cli_runner.run_ok("--data-dir", str(dest_dir), "import", "--stdin", "--json", stdin_text=exp_json, use_env_data_dir=False).json()
        assert imp_res["imported_count"] == 4
        ctx_1 = cli_runner.run_ok("--data-dir", str(dest_dir), "context", "1", "--json", use_env_data_dir=False).json()
        assert ctx_1["issue"]["issue_type"] == "todo"
        assert ctx_1["sync_point_count"] == 1
        assert "verify staging" in ctx_1["latest_sync_point"]["body_text"]


class TestNewCLICommandsValidationAndAPIParity:
    """Verify every new CLI command/option set, JSON mode, validation errors, orphan rollback, and API endpoints."""

    def test_todo_find_type_context_and_bulk_validation(self, cli_runner: CLIRunner, api_client: TestClient) -> None:
        # Incomplete `todo` group -> exit 1
        todo_help = cli_runner.run("todo", "--json")
        assert todo_help.returncode == 1 and todo_help.json()["error"] == "validation_error"

        # Passing --type to `todo add` -> usage_error exit 1
        bad_todo_flag = cli_runner.run("todo", "add", "--summary", "X", "--description", "<p>Y</p>", "--type", "bug", "--json")
        assert bad_todo_flag.returncode == 1 and bad_todo_flag.json()["error"] == "usage_error"

        # Mandatory summary/description enforced on `todo add`
        assert cli_runner.run("todo", "add", "--summary", "  ", "--description", "<p>ok</p>", "--json").returncode == 1
        assert cli_runner.run("todo", "add", "--summary", "Ok", "--description", "<p> </p>", "--json").returncode == 1

        i1 = cli_runner.run_json("todo", "add", "--summary", "Auth refresh cache", "--description", "<p>Investigate 401</p>")
        i2 = cli_runner.run_json("create", "--summary", "Billing export", "--description", "<p>CSV headers</p>", "--type", "feature")

        # `find` variations + mutually exclusive query + --search error
        assert [i["number"] for i in cli_runner.run_json("find")["items"]] == [1, 2]
        assert [i["number"] for i in cli_runner.run_json("find", "Auth")["items"]] == [1]
        assert [i["number"] for i in cli_runner.run_json("issue", "find", "--search", "Billing")["items"]] == [2]
        assert [i["number"] for i in cli_runner.run_json("find", "--type", "todo")["items"]] == [1]

        bad_find = cli_runner.run("find", "Auth", "--search", "Billing", "--json")
        assert bad_find.returncode == 1 and bad_find.json()["error"] == "validation_error"

        # `type` command error cases
        assert cli_runner.run("type", "1", "invalid_type", "--json").returncode == 1
        assert cli_runner.run("type", "999", "todo", "--json").returncode == 2
        assert cli_runner.run("bulk", "update", "1", "2", "--type", "bogus", "--json").returncode == 1

        # `context` human and JSON outputs (with 0 sync points -> '(none)') + error codes
        human_ctx_empty = cli_runner.run_ok("context", "1").stdout
        assert "Sync Points: 0" in human_ctx_empty
        assert "Latest [SYNC-POINT]: (none)" in human_ctx_empty
        assert cli_runner.run("context", "999", "--json").returncode == 2
        assert cli_runner.run("context", "0", "--json").returncode == 1
        assert api_client.get("/api/issues/999/context").status_code == 404
        assert api_client.get("/api/issues/0/context").status_code == 400
        assert i1["number"] == 1 and i2["number"] == 2

    def test_comment_sync_append_status_validation_and_orphan_rollback(
        self, tmp_path: Path, cli_runner: CLIRunner, api_client: TestClient, sample_png_file: Path
    ) -> None:
        cli_runner.run_json("create", "--summary", "Comment Cmd Host", "--description", "<p>Body</p>")
        att_log = tmp_path / "run.log"
        att_log.write_text("log line 1\n", encoding="utf-8")
        body_file = tmp_path / "append_body.md"
        body_file.write_text("Appended from file **ok**", encoding="utf-8")

        assets_dir = cli_runner.default_data_dir / "assets"
        before_assets = set(p.name for p in assets_dir.glob("*")) if assets_dir.exists() else set()

        # Invalid --status on comment add/edit/append/sync MUST fail BEFORE saving image/attachment
        for cmd in (
            ("comment", "add", "1", "--body", "<p>X</p>", "--status", "bogus", "--image", str(sample_png_file), "--attach", str(att_log), "--json"),
            ("comment", "sync", "1", "--body", "<p>X</p>", "--status", "bogus", "--image", str(sample_png_file), "--attach", str(att_log), "--json"),
        ):
            res = cli_runner.run(*cmd)
            assert res.returncode == 1 and res.json()["error"] == "validation_error"
        after_err_assets = set(p.name for p in assets_dir.glob("*")) if assets_dir.exists() else set()
        assert after_err_assets == before_assets
        assert cli_runner.run_json("comment", "list", "1")["comments"] == []

        # comment add --sync-point --status
        c1 = cli_runner.run_json(
            "comment", "add", "1", "--body", "<p>Initial sync note</p>", "--sync-point", "--status", "in_progress"
        )
        assert c1["is_edited"] is False
        assert SYNC_POINT_MARKER in c1["body_text"]
        assert cli_runner.run_json("show", "1")["status"] == "in_progress"

        # comment append requires at least one of body, image, or attach
        empty_app = cli_runner.run("comment", "append", "1", str(c1["id"]), "--json")
        assert empty_app.returncode == 1 and empty_app.json()["error"] == "validation_error"

        # Invalid --status on comment append & edit must not leak assets
        assert cli_runner.run(
            "comment", "append", "1", str(c1["id"]), "--body", "<p>More</p>", "--status", "bogus",
            "--image", str(sample_png_file), "--attach", str(att_log), "--json"
        ).returncode == 1
        assert cli_runner.run(
            "comment", "edit", "1", str(c1["id"]), "--append", "--body", "<p>More</p>", "--status", "bogus",
            "--image", str(sample_png_file), "--attach", str(att_log), "--json"
        ).returncode == 1
        assert (set(p.name for p in assets_dir.glob("*")) if assets_dir.exists() else set()) == before_assets

        # comment append with --body-file, --attach, --status
        c1_app = cli_runner.run_json(
            "comment", "append", "1", str(c1["id"]), "--body-file", str(body_file), "--attach", str(att_log), "--status", "blocked"
        )
        assert c1_app["is_edited"] is True
        assert "Initial sync note" in c1_app["body_text"]
        assert "Appended from file" in c1_app["body_text"]
        assert [a["filename"] for a in c1_app["attachments"]] == ["run.log"]
        assert cli_runner.run_json("show", "1")["status"] == "blocked"

        # attachment-only comment append without --body or --image
        extra_log = tmp_path / "extra.log"
        extra_log.write_text("extra log line\n", encoding="utf-8")
        c1_att_only = cli_runner.run_json(
            "comment", "append", "1", str(c1["id"]), "--attach", str(extra_log)
        )
        assert c1_att_only["is_edited"] is True
        assert [a["filename"] for a in c1_att_only["attachments"]] == ["run.log", "extra.log"]
        extra_att_id = c1_att_only["attachments"][1]["id"]

        # comment sync --comment-id with --image and --remove-attachment
        c1_synced = cli_runner.run_json(
            "comment", "sync", "1", "--comment-id", str(c1["id"]), "--image", str(sample_png_file), "--remove-attachment", str(extra_att_id)
        )
        assert c1_synced["id"] == c1["id"]
        assert SYNC_POINT_MARKER in c1_synced["body_text"]
        assert len(c1_synced["images"]) == 1
        assert [a["filename"] for a in c1_synced["attachments"]] == ["run.log"]

        # comment edit --append --sync-point on a normal comment promotes it
        c2 = cli_runner.run_json("comment", "add", "1", "--body", "<p>Plain progress</p>")
        c2_prom = cli_runner.run_json(
            "comment", "edit", "1", str(c2["id"]), "--append", "--stdin", "--sync-point", "--status", "in_progress",
            stdin_text="Appended via stdin",
        )
        assert SYNC_POINT_MARKER in c2_prom["body_text"]
        assert "Plain progress" in c2_prom["body_text"]
        assert "Appended via stdin" in c2_prom["body_text"]
        assert cli_runner.run_json("show", "1")["status"] == "in_progress"

        # comment sync mutually exclusive flags + --replace-latest + --comment-id without --body
        bad_sync = cli_runner.run(
            "comment", "sync", "1", "--comment-id", "1", "--replace-latest", "--body", "<p>Bad</p>", "--json"
        )
        assert bad_sync.returncode == 1 and bad_sync.json()["error"] == "validation_error"

        c3 = cli_runner.run_json("comment", "add", "1", "--body", "<p>Convert me to sync point</p>")
        c3_conv = cli_runner.run_json(
            "comment", "sync", "1", "--comment-id", str(c3["id"]), "--status", "resolved"
        )
        assert c3_conv["id"] == c3["id"] and c3_conv["is_edited"] is True
        assert SYNC_POINT_MARKER in c3_conv["body_text"]
        assert "Convert me to sync point" in c3_conv["body_text"]
        assert cli_runner.run_json("show", "1")["status"] == "resolved"

        # `comment sync --replace-latest` updates latest sync point (c3)
        c3_rep = cli_runner.run_json(
            "comment", "sync", "1", "--replace-latest", "--body", "<p>Replaced latest sync point</p>"
        )
        assert c3_rep["id"] == c3["id"]
        assert "Replaced latest sync point" in c3_rep["body_text"]

        # Human `context` output displays Latest [SYNC-POINT]
        human_ctx = cli_runner.run_ok("issue", "context", "1").stdout
        assert "Sync Points: 3" in human_ctx
        assert f"Latest {SYNC_POINT_MARKER} (Comment #{c3['id']}" in human_ctx
        assert "Replaced latest sync point" in human_ctx

        # REST API /comments/sync route ordering (must NOT match /{comment_id}) + /append endpoint
        api_sync_new = api_client.post(
            "/api/issues/1/comments/sync",
            json={"body": "<p>API new sync</p>", "actor": "api-agent"},
        )
        assert api_sync_new.status_code == 201
        assert api_sync_new.json()["is_edited"] is False
        assert SYNC_POINT_MARKER in api_sync_new.json()["body_text"]

        api_sync_rep = api_client.post(
            "/api/issues/1/comments/sync",
            json={"body": "<p>API replaced sync</p>", "replace_latest": True, "actor": "api-agent"},
        )
        assert api_sync_rep.status_code == 200
        assert api_sync_rep.json()["id"] == api_sync_new.json()["id"]
        assert api_sync_rep.json()["is_edited"] is True

        api_app = api_client.post(
            f"/api/issues/1/comments/{api_sync_new.json()['id']}/append",
            json={"body": "<p>API appended tail</p>", "actor": "api-agent"},
        )
        assert api_app.status_code == 200
        assert "API appended tail" in api_app.json()["body_text"]

        # POST /append with as_sync_point=True promotes a plain comment to [SYNC-POINT]
        api_plain = api_client.post(
            "/api/issues/1/comments",
            json={"body": "<p>Plain API comment</p>", "author": "api-agent"},
        )
        assert api_plain.status_code == 201
        plain_id = api_plain.json()["id"]
        api_prom = api_client.post(
            f"/api/issues/1/comments/{plain_id}/append",
            json={"body": "<p>API promoted sync</p>", "as_sync_point": True, "actor": "api-agent"},
        )
        assert api_prom.status_code == 200
        assert api_prom.json()["is_edited"] is True
        assert SYNC_POINT_MARKER in api_prom.json()["body_text"]
        assert "API promoted sync" in api_prom.json()["body_text"]

        assert api_client.post(
            "/api/issues/1/comments/sync",
            json={"body": "<p>x</p>", "comment_id": 1, "replace_latest": True},
        ).status_code == 400
        assert api_client.post(
            "/api/issues/1/comments/999/append",
            json={"body": "<p>missing</p>"},
        ).status_code == 404


class TestMultiAgentHandoffSimulation:
    """End-to-end simulation of Agent A creating/updating state & sync point and Agent B resuming via CLI/API."""

    def test_agent_a_to_agent_b_discovery_context_and_artifact_handoff(
        self, tmp_path: Path, sample_png_file: Path, png_bytes: bytes
    ) -> None:
        ws_dir = tmp_path / "shared_agent_ws"
        agent_a = CLIRunner(ws_dir)
        agent_b = CLIRunner(ws_dir)

        repro_log = tmp_path / "session_repro.log"
        repro_log_bytes = b"2026-11-29T12:00:00Z ERROR 401 refresh token expired\n"
        repro_log.write_bytes(repro_log_bytes)

        verify_log = tmp_path / "unit_verify.log"
        verify_log_bytes = b"pytest tests/auth/test_refresh.py: 12 passed\n"
        verify_log.write_bytes(verify_log_bytes)

        # Agent A: 1. Init workspace & search existing issues before creating
        init_res = agent_a.run_json("--init", "--data-dir", str(ws_dir), use_env_data_dir=False)
        assert init_res["ok"] is True and init_res["verified"] is True

        existing_matches = agent_a.run_json("find", "session refresh", "--include-archived")
        assert existing_matches["total"] == 0

        # Agent A: 2. Create auto-numbered 'todo' issue with mandatory summary, non-blank description, screenshot & log
        created = agent_a.run_json(
            "--actor",
            "agent-alpha",
            "todo",
            "add",
            "--summary",
            "Handle concurrent session refresh race",
            "--description",
            "## Problem\nConcurrent requests trigger duplicate token rotation.",
            "--priority",
            "high",
            "--label",
            "auth,handoff",
            "--image",
            str(sample_png_file),
            "--image-alt",
            "Refresh Sequence Diagram",
            "--attach",
            str(repro_log),
        )
        assert created["number"] == 1
        assert created["issue_type"] == "todo"
        assert created["attachment_count"] == 1

        # Agent A: 3. Log progress cleanly in one comment + append follow-up output onto the same comment
        prog = agent_a.run_json(
            "--actor",
            "agent-alpha",
            "comment",
            "add",
            "1",
            "--body",
            "<p>Added mutex lock around refresh handler.</p>",
            "--status",
            "in_progress",
        )
        agent_a.run_json(
            "--actor",
            "agent-alpha",
            "comment",
            "append",
            "1",
            str(prog["id"]),
            "--body",
            "<p>Ran local auth suite; attaching test output.</p>",
            "--attach",
            str(verify_log),
        )

        # Agent A: 4. Write [SYNC-POINT] and update it in-place before stopping
        agent_a.run_json(
            "--actor",
            "agent-alpha",
            "comment",
            "sync",
            "1",
            "--body",
            "<p>Current State: waiting for staging test.</p>",
            "--status",
            "blocked",
        )
        agent_a.run_json(
            "--actor",
            "agent-alpha",
            "comment",
            "sync",
            "1",
            "--replace-latest",
            "--body",
            "<p><strong>Current State:</strong> Mutex added &amp; local tests green.<br />"
            "<strong>Next Steps:</strong> Verify API token rotation in staging and close #1.</p>",
            "--status",
            "in_progress",
        )

        # Agent B: 5. Fresh agent checks open/in_progress issues via CLI & HTTP API before touching anything
        open_todos = agent_b.run_json("todo", "list", "--status", "in_progress")
        assert [i["number"] for i in open_todos["items"]] == [1]

        found = agent_b.run_json("find", "session refresh", "--status", "in_progress")
        assert [i["number"] for i in found["items"]] == [1]

        from itrack_core.api import create_app

        app = create_app(ws_dir)
        with TestClient(app) as client:
            api_open = client.get("/api/issues?status=in_progress&issue_type=todo")
            assert api_open.status_code == 200
            assert [i["number"] for i in api_open.json()["items"]] == [1]

            # Agent B loads full issue context via CLI & API
            cli_ctx = agent_b.run_json("context", "1")
            api_ctx_resp = client.get("/api/issues/1/context")
            assert api_ctx_resp.status_code == 200
            api_ctx = api_ctx_resp.json()

            assert cli_ctx["sync_point_count"] == 1
            assert api_ctx["sync_point_count"] == 1
            assert cli_ctx["comment_count"] == 2
            assert cli_ctx["attachment_count"] == 2
            assert "Mutex added" in cli_ctx["latest_sync_point"]["body_text"]
            assert "Verify API token rotation in staging" in api_ctx["latest_sync_point"]["body_text"]

            # Agent B downloads Agent A's logs via CLI & API and verifies exact bytes
            dl_dir = tmp_path / "agent_b_dl"
            dl_dir.mkdir()
            for att in cli_ctx["issue"]["attachments"]:
                cli_dl = agent_b.run_json(
                    "attachment", "download", "1", str(att["id"]), "--output", str(dl_dir / f"cli_{att['filename']}")
                )
                api_dl = client.get(att["download_url"])
                assert api_dl.status_code == 200
                expected = repro_log_bytes if att["filename"] == "session_repro.log" else verify_log_bytes
                assert Path(cli_dl["output"]).read_bytes() == expected
                assert api_dl.content == expected

            # Also verify embedded screenshot asset bytes
            img_url = cli_ctx["issue"]["description_images"][0]["src"]
            assert client.get(img_url).content == png_bytes

        # Agent B: 6. Resumes on existing #1 (no duplicate issue created!), updates sync-point & closes
        resumed_sync = agent_b.run_json(
            "--actor",
            "agent-beta",
            "comment",
            "sync",
            "1",
            "--replace-latest",
            "--body",
            "<p><strong>Current State:</strong> Verified in staging.<br /><strong>Next Steps:</strong> Complete.</p>",
            "--status",
            "resolved",
        )
        assert resumed_sync["is_edited"] is True
        closed = agent_b.run_json("--actor", "agent-beta", "close", "1")
        assert closed["status"] == "closed" and closed["closed_at"] is not None

        # Verify no duplicate issues exist and audit trail attributes both agents
        assert agent_b.run_json("list", "--include-archived")["total"] == 1
        actors = [ev["actor"] for ev in closed["activity"]]
        assert "agent-alpha" in actors and "agent-beta" in actors
