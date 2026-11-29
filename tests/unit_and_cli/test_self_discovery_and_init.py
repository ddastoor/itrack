"""Spec-anchored tests for CLI self-discovery ladder, `--init`, and provenance verification."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx
import pytest

import itrack_core
from itrack_core import (
    ConflictError,
    DEFAULT_DATA_DIR_NAME,
    FEATURES_CATALOG,
    PROVENANCE_MARKER_FILENAME,
    SYNC_POINT_MARKER,
    TOP_LEVEL_HELP_TEXT,
    VALID_ATTACHMENT_SCOPES,
    VALID_EXPORT_FORMATS,
    VALID_ISSUE_TYPES,
    VALID_PRIORITIES,
    VALID_RELATIONSHIP_TYPES,
    VALID_SORT_FIELDS,
    VALID_SORT_ORDERS,
    VALID_STATUSES,
    VERSION,
    ValidationError,
    ZERO_ARG_TEXT,
    IssueStore,
    build_options_payload,
    build_parser,
    build_self_learn_payload,
    ensure_itrack_directory,
    init_workspace,
    render_options_manual,
    render_self_learn_prompt,
    run_cli,
    stop_server,
    verify_itrack_directory,
)
from tests.unit_and_cli.conftest import CLIResult, ITRACK_CLI, PYTHON_BIN, REPO_ROOT


def _run_isolated(
    cwd: Path,
    *args: str,
    env_overrides: dict[str, str | None] | None = None,
    stdin_text: str | None = None,
) -> CLIResult:
    """Invoke `itrack.py` as a subprocess in an isolated `cwd` with `ITRACK_DATA_DIR` cleared by default."""
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("ITRACK_DATA_DIR", None)
    if env_overrides:
        for k, v in env_overrides.items():
            if v is None:
                env.pop(k, None)
            else:
                env[k] = v
    proc = subprocess.run(
        [PYTHON_BIN, "-B", str(ITRACK_CLI), *args],
        cwd=str(cwd),
        env=env,
        input=stdin_text,
        text=True,
        capture_output=True,
        timeout=30,
    )
    return CLIResult(
        args=list(args),
        returncode=proc.returncode,
        stdout=proc.stdout,
        stderr=proc.stderr,
    )


class TestSelfDiscoveryLadder:
    """Verify Step 1 (0-arg), Step 2 (--help/-h + subcommand help), Step 3A (--options), Step 3B (--self-learn)."""

    def test_zero_argument_invocation_prints_exact_prompt_without_disk_writes(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        cwd = tmp_path / "clean_zero_arg_cwd"
        cwd.mkdir()

        res = _run_isolated(cwd)
        assert res.returncode == 0
        assert res.stdout == "Run:\n    itrack.py --help\n"
        assert res.stderr == ""
        assert "init" not in res.stdout.lower()
        assert "--init" not in res.stdout
        assert list(cwd.iterdir()) == []
        assert not (cwd / "itrack-issues").exists()

        # In-process run_cli([]) matches exact constant and exit code 0
        assert ZERO_ARG_TEXT == "Run:\n    itrack.py --help"
        assert run_cli([]) == 0
        captured = capsys.readouterr()
        assert captured.out == "Run:\n    itrack.py --help\n"

        # `--json` without subcommand returns structured entry step without mutating disk
        json_entry = _run_isolated(cwd, "--json")
        assert json_entry.returncode == 0
        assert "init" not in json_entry.stdout.lower()
        assert "--init" not in json_entry.stdout
        payload = json_entry.json()
        assert payload["ok"] is True
        assert payload["step"] == "entry"
        assert payload["next_command"] == "itrack.py --help"
        assert payload["message"] == ZERO_ARG_TEXT
        assert list(cwd.iterdir()) == []

    def test_top_level_help_and_subcommand_help_behavior(self, tmp_path: Path) -> None:
        cwd = tmp_path / "clean_help_cwd"
        cwd.mkdir()

        expected_help = (
            "Run\n"
            "    - itrack.py --options      ;; if you are a human\n"
            "    - itrack.py --self-learn   ;; if you are an agent.\n"
        )
        assert TOP_LEVEL_HELP_TEXT + "\n" == expected_help

        for flag in ("--help", "-h"):
            res = _run_isolated(cwd, flag)
            assert res.returncode == 0
            assert res.stdout == expected_help
            assert res.stderr == ""
            assert "init" not in res.stdout.lower()
            assert "--init" not in res.stdout
            assert list(cwd.iterdir()) == []

            json_res = _run_isolated(cwd, flag, "--json")
            assert json_res.returncode == 0
            assert "init" not in json_res.stdout.lower()
            assert "--init" not in json_res.stdout
            data = json_res.json()
            assert data["ok"] is True
            assert data["step"] == "help"
            assert data["version"] == VERSION
            assert data["human_command"] == "itrack.py --options"
            assert data["agent_command"] == "itrack.py --self-learn"
            assert data["message"] == TOP_LEVEL_HELP_TEXT
            assert list(cwd.iterdir()) == []

        # Subcommand-specific --help / -h continues to display subcommand usage and exits 0
        subcommand_checks = [
            (("create", "--help"), ("create", "--summary", "--description")),
            (("create", "-h"), ("create", "--summary", "--attach")),
            (("--help", "create"), ("create", "--summary")),
            (("list", "--help"), ("list", "--page", "--status")),
            (("find", "--help"), ("find", "--search", "--type")),
            (("todo", "--help"), ("todo", "add", "list")),
            (("todo", "add", "--help"), ("todo add", "--summary", "--description")),
            (("todo", "list", "--help"), ("todo list", "--status", "--search")),
            (("search", "--help"), ("search", "query")),
            (("show", "--help"), ("show", "issue_number")),
            (("view", "--help"), ("view", "issue_number")),
            (("context", "--help"), ("context", "issue_number")),
            (("edit", "--help"), ("edit", "--summary", "--unassign")),
            (("status", "--help"), ("status", "status_value")),
            (("type", "--help"), ("type", "issue_type")),
            (("close", "--help"), ("close", "issue_number")),
            (("reopen", "--help"), ("reopen", "issue_number")),
            (("clone", "--help"), ("clone", "--summary")),
            (("archive", "--help"), ("archive", "issue_number")),
            (("restore", "--help"), ("restore", "issue_number")),
            (("delete", "--help"), ("delete", "--yes")),
            (("issue", "create", "--help"), ("create", "--summary")),
            (("comment", "add", "--help"), ("comment add", "--body", "--stdin", "--sync-point", "--status")),
            (("comment", "edit", "--help"), ("comment edit", "--remove-attachment", "--append", "--sync-point", "--status")),
            (("comment", "append", "--help"), ("comment append", "--body", "--sync-point", "--status")),
            (("comment", "sync", "--help"), ("comment sync", "--comment-id", "--replace-latest", "--status")),
            (("attachment", "add", "--help"), ("attachment add", "--comment-id")),
            (("attachment", "download", "--help"), ("attachment download", "--output")),
            (("link", "add", "--help"), ("link add", "relation_type")),
            (("label", "create", "--help"), ("label create", "--color")),
            (("bulk", "update", "--help"), ("bulk update", "--status")),
            (("history", "--help"), ("history", "issue_number")),
            (("export", "--help"), ("export", "--format", "--exclude-archived")),
            (("import", "--help"), ("import", "--stdin")),
            (("server", "--help"), ("server", "start", "stop", "status", "restart")),
            (("server", "start", "--help"), ("server start", "--host", "--port", "--foreground")),
            (("server", "stop", "--help"), ("server stop", "--force")),
            (("server", "status", "--help"), ("server status",)),
            (("server", "restart", "--help"), ("server restart", "--stop-timeout")),
            (("start", "--help"), ("start", "--host", "--port")),
            (("stop", "--help"), ("stop", "--force")),
            (("ui", "--help"), ("ui", "--background", "--detach")),
            (("serve", "--help"), ("serve", "--background")),
            (("features", "--help"), ("features",)),
            (("help", "--help"), ("help",)),
        ]
        for args, expected_tokens in subcommand_checks:
            sub = _run_isolated(cwd, *args)
            assert sub.returncode == 0, f"Failed for {args}: stderr={sub.stderr}"
            for tok in expected_tokens:
                assert tok in sub.stdout, f"Missing '{tok}' in help output for {args}:\n{sub.stdout}"
            assert list(cwd.iterdir()) == []

        # Positional `init` is NOT a valid top-level command and must exit 1 without writing disk
        for bad_init_args in (
            ("init",),
            ("init", "--json"),
            ("init", "--help"),
            ("init", "-h"),
            ("init", "--data-dir", str(cwd / "should_not_exist"), "--json"),
            ("--data-dir", str(cwd / "should_not_exist"), "init", "--json"),
            ("--help", "init"),
        ):
            bad_init = _run_isolated(cwd, *bad_init_args)
            assert bad_init.returncode == 1, f"Expected rc=1 for {bad_init_args}, got {bad_init.returncode}"
            assert "Error:" in bad_init.stderr
            if "--json" in bad_init_args:
                err_payload = bad_init.json()
                assert err_payload["ok"] is False
                assert err_payload["error"] == "usage_error"
                assert err_payload["exit_code"] == 1
            assert list(cwd.iterdir()) == []
            assert not (cwd / "itrack-issues").exists()

        # `itrack.py help` and `itrack.py help --json` exit 0 with self-discovery hints
        help_cmd = _run_isolated(cwd, "help", "--json")
        assert help_cmd.returncode == 0
        help_payload = help_cmd.json()
        assert help_payload["version"] == VERSION
        assert len(help_payload["features"]) == len(FEATURES_CATALOG) == 20
        assert help_payload["self_discovery"]["options"] == "itrack.py --options"
        assert help_payload["self_discovery"]["self_learn"] == "itrack.py --self-learn"
        assert list(cwd.iterdir()) == []

    def test_options_exhaustive_manual_and_json_contract(self, tmp_path: Path) -> None:
        cwd = tmp_path / "clean_options_cwd"
        cwd.mkdir()

        res = _run_isolated(cwd, "--options")
        assert res.returncode == 0
        assert res.stderr == ""
        assert list(cwd.iterdir()) == []
        manual = res.stdout
        assert manual == render_options_manual()

        required_tokens = [
            # Self-discovery & global flags & env vars
            "itrack.py --help",
            "itrack.py --options",
            "itrack.py --self-learn",
            "--data-dir",
            "ITRACK_DATA_DIR",
            "--actor",
            "ITRACK_USER",
            "ITRACK_SERVER_SCRIPT",
            "--json",
            "--version",
            "-V",
            # Workspace & provenance
            "itrack.py --init [--data-dir <PATH>] [--json]",
            "itrack-issues",
            ".itrack-marker.json",
            "itrack_meta",
            "ConflictError",
            # Server & Web UI
            "server start",
            "server stop",
            "server status",
            "server restart",
            "itrack.py ui",
            "serve",
            "--host",
            "--port",
            "--timeout",
            "--stop-timeout",
            "--force",
            "--open-browser",
            "--foreground",
            "--background",
            "-d",
            "--detach",
            "/api/health",
            # Issue CRUD, filtering, sorting, search, workflow
            "create",
            "issue create",
            "--summary",
            "--description",
            "--description-file",
            "--description-stdin",
            "--status",
            "--priority",
            "--type",
            "--label",
            "--labels",
            "--assignee",
            "--reporter",
            "--milestone",
            "--due-date",
            "--link",
            "--image",
            "--image-alt",
            "--image-url",
            "--attach",
            "list",
            "issue list",
            "--page",
            "--per-page",
            "--page-size",
            "--created-from",
            "--created-to",
            "--updated-from",
            "--updated-to",
            "--search",
            "--sort-by",
            "--sort-order",
            "--include-archived",
            "--archived-only",
            "search",
            "find",
            "show",
            "view",
            "context",
            "todo add",
            "todo list",
            "edit",
            "type",
            "--unassign",
            "--clear-reporter",
            "--clear-milestone",
            "--clear-due-date",
            "--set-labels",
            "--clear-labels",
            "--add-label",
            "--remove-label",
            "--remove-attachment",
            "status",
            "close",
            "reopen",
            "clone",
            "archive",
            "restore",
            "unarchive",
            "delete",
            "--yes",
            # Sub-resources & batch/portability
            "comment add",
            "comment list",
            "comment show",
            "comment edit",
            "comment append",
            "comment sync",
            "comment delete",
            "--sync-point",
            "--append",
            SYNC_POINT_MARKER,
            "--body",
            "--body-file",
            "--stdin",
            "--author",
            "attachment add",
            "attachment list",
            "attachment download",
            "attachment remove",
            "--comment-id",
            "--output",
            "link add",
            "link list",
            "link remove",
            "label list",
            "label create",
            "label rename",
            "label delete",
            "--color",
            "bulk update",
            "bulk delete",
            "history",
            "export",
            "--format",
            "--issue",
            "--exclude-archived",
            "import",
            "features",
            # Exit codes & JSON error envelope
            "Exit 0",
            "Exit 1",
            "Exit 2",
            '"ok": false',
            "exit_code",
            "XSS",
        ]
        for tok in required_tokens:
            assert tok in manual, f"Missing '{tok}' from `itrack.py --options` manual"
        assert "--init" in manual
        assert "itrack.py init" not in manual

        # Every canonical enum value and every feature slug must appear in --options
        for enum_seq in (
            VALID_STATUSES,
            VALID_PRIORITIES,
            VALID_ISSUE_TYPES,
            VALID_RELATIONSHIP_TYPES,
            VALID_SORT_FIELDS,
            VALID_SORT_ORDERS,
            VALID_EXPORT_FORMATS,
            VALID_ATTACHMENT_SCOPES,
        ):
            for val in enum_seq:
                assert val in manual, f"Enum value '{val}' missing from `itrack.py --options`"

        for feat in FEATURES_CATALOG:
            assert feat["slug"] in manual, f"Feature slug '{feat['slug']}' missing from `--options`"

        # Cross-check every top-level command registered on build_parser() appears in --options
        parser = build_parser()
        sub_actions = [a for a in parser._actions if hasattr(a, "choices") and isinstance(a.choices, dict)]
        assert sub_actions
        assert "init" not in sub_actions[0].choices
        assert any("--init" in action.option_strings for action in parser._actions)
        for cmd_name in sub_actions[0].choices:
            assert cmd_name in manual, f"Parser command '{cmd_name}' missing from `--options`"

        # --options --json contract
        json_res = _run_isolated(cwd, "--options", "--json")
        assert json_res.returncode == 0
        assert "itrack.py init" not in json_res.stdout
        payload = json_res.json()
        assert payload == build_options_payload()
        assert payload["ok"] is True
        assert payload["version"] == VERSION
        assert payload["sync_point_marker"] == SYNC_POINT_MARKER
        assert "todo" in payload["enums"]["issue_types"]
        assert payload["discovery_ladder"]["step_1_zero_arg"] == "itrack.py"
        assert payload["discovery_ladder"]["step_2_help"] == "itrack.py --help"
        assert payload["discovery_ladder"]["step_3_human"] == "itrack.py --options"
        assert payload["discovery_ladder"]["step_3_agent"] == "itrack.py --self-learn"
        global_flag_names = [f for entry in payload["global_flags"] for f in entry["flags"]]
        assert "--init" in global_flag_names
        ws_cmds = [
            cmd["syntax"]
            for grp in payload["command_groups"]
            if grp["group"] == "workspace_and_provenance"
            for cmd in grp["commands"]
        ]
        assert "itrack.py --init [--data-dir <PATH>] [--json]" in ws_cmds
        ws_feat = next(f for f in payload["features"] if f["slug"] == "workspace-init-provenance")
        assert ws_feat["cli_command"] == "itrack.py --init [--data-dir <PATH>] [--json]"
        assert payload["workspace_and_provenance"]["default_data_dir_name"] == "itrack-issues"
        assert payload["workspace_and_provenance"]["marker_filename"] == ".itrack-marker.json"
        assert set(payload["exit_codes"].keys()) == {"0", "1", "2"}
        assert len(payload["features"]) == 20
        assert list(cwd.iterdir()) == []

        # Conflicting combinations rejected with exit 1 without mutating disk
        for bad_args, expected_err in (
            (("--options", "--self-learn", "--json"), "validation_error"),
            (("--options", "create", "--json"), "validation_error"),
            (("--self-learn", "create", "--json"), "validation_error"),
            (("--init", "--options", "--json"), "validation_error"),
            (("--init", "--self-learn", "--json"), "validation_error"),
            (("--init", "create", "--json"), "validation_error"),
            (("--init", "--version", "--json"), "validation_error"),
            (("--init", "--help", "--json"), "validation_error"),
            (("--init", "-h", "--json"), "validation_error"),
            (("create", "--init", "--json"), "usage_error"),
            (("list", "--init", "--json"), "usage_error"),
            (("init", "--json"), "usage_error"),
        ):
            bad = _run_isolated(cwd, *bad_args)
            assert bad.returncode == 1, f"Expected rc=1 for {bad_args}, got {bad.returncode}"
            err = bad.json()
            assert err["ok"] is False
            assert err["error"] == expected_err
            assert err["exit_code"] == 1
            assert "Error:" in bad.stderr
            assert list(cwd.iterdir()) == []

        # Mutually exclusive query/sync flags rejected with exit 1 / validation_error
        scratch_ws = tmp_path / "scratch_flags_ws"
        assert _run_isolated(cwd, "--init", "--data-dir", str(scratch_ws), "--json").returncode == 0
        for bad_cmd in (
            ("--data-dir", str(scratch_ws), "find", "q", "--search", "q2", "--json"),
            ("--data-dir", str(scratch_ws), "comment", "sync", "1", "--comment-id", "1", "--replace-latest", "--body", "x", "--json"),
        ):
            bad = _run_isolated(cwd, *bad_cmd)
            assert bad.returncode == 1
            err = bad.json()
            assert err["ok"] is False and err["error"] == "validation_error" and err["exit_code"] == 1

        for bad_human_args in (("init",), ("--init", "--help")):
            bad_h = _run_isolated(cwd, *bad_human_args)
            assert bad_h.returncode == 1
            assert "Error:" in bad_h.stderr
            assert list(cwd.iterdir()) == []

    def test_self_learn_agent_prompt_and_json_contract(self, tmp_path: Path) -> None:
        cwd = tmp_path / "clean_self_learn_cwd"
        cwd.mkdir()

        res = _run_isolated(cwd, "--self-learn")
        assert res.returncode == 0
        assert res.stderr == ""
        assert list(cwd.iterdir()) == []
        prompt = res.stdout
        assert prompt == render_self_learn_prompt()

        required_prompt_concepts = [
            "itrack.py --init",
            "itrack.py --init --json",
            "itrack.py --init --data-dir /path/to/dir --json",
            "itrack.py --init [--data-dir <PATH>] --json",
            "itrack-issues",
            ".itrack-marker.json",
            "itrack_meta",
            "foreign_directory",
            "invalid_provenance",
            "--json",
            "--yes",
            "--stdin",
            "--body-file",
            "--description-file",
            "--description-stdin",
            "--data-dir",
            "--actor",
            "ITRACK_DATA_DIR",
            "ITRACK_USER",
            "exit_code = 0",
            "exit_code = 1",
            "exit_code = 2",
            '"ok": false',
            "itrack.py create",
            "itrack.py todo add",
            "itrack.py todo list",
            "itrack.py list",
            "itrack.py search",
            "itrack.py find",
            "itrack.py show",
            "itrack.py context",
            "itrack.py edit",
            "itrack.py status",
            "type <N> <TYPE>",
            "close <N>",
            "reopen <N>",
            "clone <N>",
            "itrack.py archive",
            "restore <N>",
            "delete <N>",
            "itrack.py comment add",
            "itrack.py comment edit",
            "itrack.py comment append",
            "itrack.py comment sync",
            "comment delete",
            "--sync-point",
            "--append",
            SYNC_POINT_MARKER,
            "AI Agent Change-Tracking, Progress & Sync-Point Protocol",
            "Respect space constraints",
            "good judgment",
            "self-generated",
            "non-blank",
            "screenshots",
            "itrack.py attachment add",
            "itrack.py attachment list",
            "attachment download",
            "attachment remove",
            "itrack.py link add",
            "itrack.py label",
            "itrack.py bulk update",
            "itrack.py bulk delete",
            "itrack.py history",
            "itrack.py export",
            "itrack.py import",
            "itrack.py server start",
            "itrack.py server status",
            "server restart",
            "itrack.py server stop",
            "Anti-Pitfall",
            "DO NOT MODIFY iTrack SOURCE CODE AT ALL",
            "Never Modify iTrack System Source Code",
            "first appropriately update the issue tracker status lifecycle",
            "itrack.py status <N> in_progress --json",
        ]
        for tok in required_prompt_concepts:
            assert tok in prompt, f"Missing '{tok}' in `itrack.py --self-learn` prompt"
        assert "itrack.py init" not in prompt

        for enum_seq in (
            VALID_STATUSES,
            VALID_PRIORITIES,
            VALID_ISSUE_TYPES,
            VALID_RELATIONSHIP_TYPES,
            VALID_SORT_FIELDS,
            VALID_SORT_ORDERS,
            VALID_EXPORT_FORMATS,
        ):
            for val in enum_seq:
                assert val in prompt, f"Enum value '{val}' missing from `itrack.py --self-learn`"

        json_res = _run_isolated(cwd, "--self-learn", "--json")
        assert json_res.returncode == 0
        assert "itrack.py init" not in json_res.stdout
        payload = json_res.json()
        assert payload == build_self_learn_payload()
        assert payload["ok"] is True
        assert payload["role"] == "autonomous_itrack_cli_agent"
        assert payload["version"] == VERSION
        assert payload["prompt"] == prompt
        assert "always_init_first" in payload["rules"]
        assert "itrack.py --init --json" in payload["rules"]["always_init_first"]
        assert "always_use_json" in payload["rules"]
        assert "non_interactive" in payload["rules"]
        assert "never_force_foreign_dirs" in payload["rules"]
        assert "--init" in payload["rules"]["never_force_foreign_dirs"]
        assert "never_modify_itrack_source" in payload["rules"]
        assert "NEVER modify" in payload["rules"]["never_modify_itrack_source"]
        assert "change_first_check_existing" in payload["rules"]
        assert "todo" in payload["rules"]["change_first_check_existing"]
        assert "open" in payload["rules"]["change_first_check_existing"]
        assert "in_progress" in payload["rules"]["change_first_check_existing"]
        assert "status_lifecycle_first" in payload["rules"]
        assert "open" in payload["rules"]["status_lifecycle_first"]
        assert "in_progress" in payload["rules"]["status_lifecycle_first"]
        assert "progress_comments_and_attachments" in payload["rules"]
        assert "space_discretion_and_discipline" in payload["rules"]
        assert "sync_point_handoff" in payload["rules"]
        assert SYNC_POINT_MARKER in payload["rules"]["sync_point_handoff"]
        assert "todo" in payload["enums"]["issue_types"]
        cmd_syntaxes = [
            cmd["syntax"]
            for grp in payload["command_groups"]
            for cmd in grp["commands"]
        ]
        assert "itrack.py --init [--data-dir <PATH>] [--json]" in cmd_syntaxes
        for expected_prefix in (
            "itrack.py todo add",
            "itrack.py todo list",
            "itrack.py find",
            "itrack.py context",
            "itrack.py type",
            "itrack.py comment append",
            "itrack.py comment sync",
        ):
            assert any(s.startswith(expected_prefix) for s in cmd_syntaxes), f"Missing {expected_prefix} in command_groups"
        assert set(payload["rules"]["exit_codes"].keys()) == {"0", "1", "2"}
        assert payload["rules"]["error_schema"]["ok"] is False
        assert list(cwd.iterdir()) == []

    def test_installation_instructions_documents_todo_commands_and_agent_protocol(self) -> None:
        doc = (REPO_ROOT / "INSTALLATION-INSTRUCTIONS.md").read_text(encoding="utf-8")
        assert "itrack.py init" not in doc
        for tok in (
            "todo",
            "todo add",
            "todo list",
            "find",
            "context",
            "type <N> <TYPE>",
            "bulk update",
            "comment append",
            "comment sync",
            "--sync-point",
            "--append",
            "--status",
            SYNC_POINT_MARKER,
            "Check Existing Issues",
            "in_progress",
            "lifecycle",
            "self-generated",
            "--summary",
            "--description",
            "non-blank",
            "screenshots",
            "Space Constraints",
            "discretion",
            "resume",
            "Do NOT Modify iTrack Source Code At All",
        ):
            assert tok in doc, f"Missing '{tok}' in INSTALLATION-INSTRUCTIONS.md"


class TestInitAndProvenanceVerification:
    """Verify `itrack.py --init`, `itrack-issues`, marker/SQLite provenance, idempotency, and foreign-dir safety."""

    def test_init_default_itrack_issues_overrides_marker_sqlite_and_idempotency(
        self, tmp_path: Path
    ) -> None:
        cwd = tmp_path / "project_root"
        cwd.mkdir()

        # 1. Default `itrack.py --init --json` in isolated cwd creates `./itrack-issues`
        init_res = _run_isolated(cwd, "--init", "--json")
        assert init_res.returncode == 0, f"STDOUT={init_res.stdout}\nSTDERR={init_res.stderr}"
        init_json = init_res.json()
        expected_dir = (cwd / DEFAULT_DATA_DIR_NAME).resolve()
        assert DEFAULT_DATA_DIR_NAME == "itrack-issues"
        assert init_json["ok"] is True
        assert init_json["initialized"] is True
        assert init_json["created"] is True
        assert init_json["already_initialized"] is False
        assert init_json["verified"] is True
        assert init_json["provenance_source"] == "created"
        assert Path(init_json["data_dir"]) == expected_dir
        assert Path(init_json["marker_file"]) == expected_dir / PROVENANCE_MARKER_FILENAME
        assert Path(init_json["db_path"]) == expected_dir / "itrack.db"
        assert Path(init_json["assets_dir"]) == expected_dir / "assets"
        assert init_json["app"] == "itrack"
        assert init_json["marker"] == "itrack-data-dir"
        assert init_json["schema_version"] == 1
        assert re.fullmatch(r"[0-9a-f]{32}", init_json["workspace_id"]) is not None
        assert init_json["created_at"].endswith("Z")

        # Validate `.itrack-marker.json` schema on disk
        marker_data = json.loads((expected_dir / ".itrack-marker.json").read_text(encoding="utf-8"))
        assert marker_data["app"] == "itrack"
        assert marker_data["marker"] == "itrack-data-dir"
        assert marker_data["schema_version"] == 1
        assert marker_data["app_version"] == VERSION
        assert marker_data["workspace_id"] == init_json["workspace_id"]
        assert marker_data["created_at"] == init_json["created_at"]
        assert marker_data["created_by"] == "itrack"
        assert marker_data["data_dir_name"] == "itrack-issues"

        # Validate `itrack_meta` SQLite table matches marker
        conn = sqlite3.connect(str(expected_dir / "itrack.db"))
        try:
            meta_rows = dict(conn.execute("SELECT key, value FROM itrack_meta;").fetchall())
        finally:
            conn.close()
        assert meta_rows["app"] == "itrack"
        assert meta_rows["marker"] == "itrack-data-dir"
        assert meta_rows["schema_version"] == "1"
        assert meta_rows["workspace_id"] == init_json["workspace_id"]
        assert meta_rows["created_at"] == init_json["created_at"]
        assert meta_rows["app_version"] == VERSION

        # Create an issue and re-run `--init` (human & JSON) -> idempotent, preserves issue & workspace_id
        created_issue = _run_isolated(
            cwd, "create", "--summary", "Persist across re-init", "--description", "<p>Body</p>", "--json"
        )
        assert created_issue.returncode == 0
        assert created_issue.json()["number"] == 1

        reinit_res = _run_isolated(cwd, "--init", "--json")
        assert reinit_res.returncode == 0
        reinit_json = reinit_res.json()
        assert reinit_json["ok"] is True
        assert reinit_json["created"] is False
        assert reinit_json["already_initialized"] is True
        assert reinit_json["verified"] is True
        assert reinit_json["provenance_source"] == "marker_and_db"
        assert reinit_json["workspace_id"] == init_json["workspace_id"]
        assert reinit_json["created_at"] == init_json["created_at"]

        reinit_human = _run_isolated(cwd, "--init")
        assert reinit_human.returncode == 0
        assert "already initialized and verified" in reinit_human.stdout
        assert init_json["workspace_id"] in reinit_human.stdout

        assert _run_isolated(cwd, "show", "1", "--json").json()["summary"] == "Persist across re-init"

        # Fresh human-mode `itrack.py --init` prints initialized and verified
        human_fresh = tmp_path / "human_fresh_project"
        human_fresh.mkdir()
        human_init = _run_isolated(human_fresh, "--init")
        assert human_init.returncode == 0
        assert "initialized and verified" in human_init.stdout
        assert "already initialized" not in human_init.stdout
        assert (human_fresh / DEFAULT_DATA_DIR_NAME / PROVENANCE_MARKER_FILENAME).is_file()
        assert (human_fresh / DEFAULT_DATA_DIR_NAME / "itrack.db").is_file()

        # 2. Override precedence: ITRACK_DATA_DIR and --data-dir (before & after `--init`)
        env_dir = tmp_path / "env_workspace"
        env_init = _run_isolated(cwd, "--init", "--json", env_overrides={"ITRACK_DATA_DIR": str(env_dir)})
        assert env_init.returncode == 0
        assert Path(env_init.json()["data_dir"]) == env_dir.resolve()
        assert (env_dir / ".itrack-marker.json").is_file()

        cli_before = tmp_path / "cli_before_workspace"
        cli_before_res = _run_isolated(
            cwd,
            "--data-dir",
            str(cli_before),
            "--init",
            "--json",
            env_overrides={"ITRACK_DATA_DIR": str(env_dir)},
        )
        assert cli_before_res.returncode == 0
        assert Path(cli_before_res.json()["data_dir"]) == cli_before.resolve()
        assert (cli_before / ".itrack-marker.json").is_file()

        cli_after = tmp_path / "cli_after_workspace"
        cli_after_res = _run_isolated(
            cwd,
            "--init",
            "--data-dir",
            str(cli_after),
            "--json",
            env_overrides={"ITRACK_DATA_DIR": str(env_dir)},
        )
        assert cli_after_res.returncode == 0
        assert Path(cli_after_res.json()["data_dir"]) == cli_after.resolve()
        assert (cli_after / ".itrack-marker.json").is_file()

        # 3. Pre-existing empty directory initializes cleanly
        empty_existing = tmp_path / "empty_existing_dir"
        empty_existing.mkdir()
        empty_init = _run_isolated(cwd, "--init", "--data-dir", str(empty_existing), "--json")
        assert empty_init.returncode == 0
        assert empty_init.json()["created"] is True
        assert (empty_existing / ".itrack-marker.json").is_file()

    def test_foreign_directories_and_invalid_provenance_rejected_nondestructively(
        self, tmp_path: Path
    ) -> None:
        cwd = tmp_path / "host_cwd"
        cwd.mkdir()

        # Case A: Pre-populated default `./itrack-issues` with foreign file
        foreign_default = cwd / "itrack-issues"
        foreign_default.mkdir()
        (foreign_default / "notes.txt").write_text("unrelated user content\n", encoding="utf-8")

        bad_pos_init = _run_isolated(cwd, "init", "--json")
        assert bad_pos_init.returncode == 1
        assert bad_pos_init.json()["error"] == "usage_error"
        assert [p.name for p in foreign_default.iterdir()] == ["notes.txt"]

        def_init = _run_isolated(cwd, "--init", "--json")
        assert def_init.returncode == 1
        assert def_init.json()["ok"] is False
        assert def_init.json()["error"] == "foreign_directory"
        assert def_init.json()["exit_code"] == 1
        assert "Error:" in def_init.stderr
        assert [p.name for p in foreign_default.iterdir()] == ["notes.txt"]
        assert (foreign_default / "notes.txt").read_text(encoding="utf-8") == "unrelated user content\n"

        # Case B: Explicit foreign directory with arbitrary file & subdirectory across --init, IssueStore, create, server start
        foreign_dir = tmp_path / "user_docs"
        foreign_dir.mkdir()
        (foreign_dir / "README.md").write_text("Do not touch\n", encoding="utf-8")
        (foreign_dir / "src").mkdir()
        (foreign_dir / "src" / "app.py").write_text("print('keep')\n", encoding="utf-8")

        for args in (
            ("--init", "--data-dir", str(foreign_dir), "--json"),
            ("--data-dir", str(foreign_dir), "create", "--summary", "No", "--description", "<p>No</p>", "--json"),
            ("--data-dir", str(foreign_dir), "server", "start", "--port", "0", "--json"),
        ):
            res = _run_isolated(cwd, *args)
            assert res.returncode == 1
            err = res.json()
            assert err["ok"] is False
            assert err["error"] == "foreign_directory"
            assert err["exit_code"] == 1
            assert "Error:" in res.stderr

        with pytest.raises(ConflictError) as exc_store:
            IssueStore(foreign_dir)
        assert exc_store.value.code == "foreign_directory"
        assert sorted(p.name for p in foreign_dir.iterdir()) == ["README.md", "src"]
        assert not (foreign_dir / ".itrack-marker.json").exists()
        assert not (foreign_dir / "itrack.db").exists()
        assert not (foreign_dir / "server.lock").exists()
        assert not (foreign_dir / "server.log").exists()

        # Case C: Foreign SQLite DB named `itrack.db`
        foreign_db_dir = tmp_path / "foreign_db_dir"
        foreign_db_dir.mkdir()
        db_conn = sqlite3.connect(str(foreign_db_dir / "itrack.db"))
        db_conn.execute("CREATE TABLE unrelated_items (id INTEGER PRIMARY KEY, title TEXT);")
        db_conn.commit()
        db_conn.close()
        res_db = _run_isolated(cwd, "--init", "--data-dir", str(foreign_db_dir), "--json")
        assert res_db.returncode == 1
        assert res_db.json()["error"] == "foreign_directory"
        assert not (foreign_db_dir / ".itrack-marker.json").exists()

        # Case D: Foreign `server.json` lacking iTrack runtime keys & lone `assets/` dir
        foreign_srv_dir = tmp_path / "foreign_srv_json_dir"
        foreign_srv_dir.mkdir()
        (foreign_srv_dir / "server.json").write_text('{"service": "other-app"}', encoding="utf-8")
        res_srv_json = _run_isolated(cwd, "--init", "--data-dir", str(foreign_srv_dir), "--json")
        assert res_srv_json.returncode == 1
        assert res_srv_json.json()["error"] == "foreign_directory"

        lone_assets_dir = tmp_path / "lone_assets_dir"
        (lone_assets_dir / "assets").mkdir(parents=True)
        res_assets = _run_isolated(cwd, "--init", "--data-dir", str(lone_assets_dir), "--json")
        assert res_assets.returncode == 1
        assert res_assets.json()["error"] == "foreign_directory"

        # Case E: Tampered / corrupted `.itrack-marker.json` -> `invalid_provenance`, exit 1
        bad_markers: list[Any] = [
            "{not valid json",
            "[]",
            json.dumps({"app": "other", "marker": "itrack-data-dir", "schema_version": 1, "workspace_id": "abc", "created_at": "2026-01-01T00:00:00Z"}),
            json.dumps({"app": "itrack", "marker": "wrong-marker", "schema_version": 1, "workspace_id": "abc", "created_at": "2026-01-01T00:00:00Z"}),
            json.dumps({"app": "itrack", "marker": "itrack-data-dir", "schema_version": 0, "workspace_id": "abc", "created_at": "2026-01-01T00:00:00Z"}),
            json.dumps({"app": "itrack", "marker": "itrack-data-dir", "schema_version": True, "workspace_id": "abc", "created_at": "2026-01-01T00:00:00Z"}),
            json.dumps({"app": "itrack", "marker": "itrack-data-dir", "schema_version": 1, "workspace_id": "", "created_at": "2026-01-01T00:00:00Z"}),
        ]
        for idx, content in enumerate(bad_markers):
            bad_dir = tmp_path / f"bad_marker_{idx}"
            bad_dir.mkdir()
            (bad_dir / PROVENANCE_MARKER_FILENAME).write_text(content, encoding="utf-8")
            bad_res = _run_isolated(cwd, "--init", "--data-dir", str(bad_dir), "--json")
            assert bad_res.returncode == 1
            assert bad_res.json()["error"] == "invalid_provenance"
            assert not (bad_dir / "itrack.db").exists()

        # Marker is a directory instead of regular file
        dir_marker = tmp_path / "dir_marker_ws"
        dir_marker.mkdir()
        (dir_marker / PROVENANCE_MARKER_FILENAME).mkdir()
        assert _run_isolated(cwd, "--init", "--data-dir", str(dir_marker), "--json").returncode == 1

        # Case F: Regular file passed as `--data-dir` -> ValidationError (`invalid_data_dir`), exit 1
        reg_file = tmp_path / "not_a_directory"
        reg_file.write_text("file contents", encoding="utf-8")
        with pytest.raises(ValidationError) as exc_file:
            verify_itrack_directory(reg_file)
        assert exc_file.value.code == "invalid_data_dir"
        file_res = _run_isolated(cwd, "--init", "--data-dir", str(reg_file), "--json")
        assert file_res.returncode == 1
        assert file_res.json()["error"] == "invalid_data_dir"

    def test_legacy_db_runtime_migration_and_concurrent_init_safety(self, tmp_path: Path) -> None:
        # 1. Legacy iTrack DB (counters + issues + issues_fts without marker or itrack_meta)
        legacy_dir = tmp_path / "legacy_itrack_db"
        legacy_dir.mkdir()
        conn = sqlite3.connect(str(legacy_dir / "itrack.db"))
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
            INSERT INTO issues VALUES (1, 'Legacy tracked issue', '<p>Body</p>', 'Body', '[]',
                'open', 'medium', 'task', NULL, 'alice', NULL, NULL, 0, NULL,
                '2026-01-01T00:00:00.000000Z', '2026-01-01T00:00:00.000000Z', NULL);
            CREATE VIRTUAL TABLE issues_fts USING fts5(
                issue_number UNINDEXED, number_text, summary, description_text, comments_text, attachments_text
            );
            """
        )
        conn.close()

        ver_legacy = verify_itrack_directory(legacy_dir)
        assert ver_legacy["valid_provenance"] is True
        assert ver_legacy["provenance_source"] == "legacy_db"

        mig_res = _run_isolated(tmp_path, "--init", "--data-dir", str(legacy_dir), "--json")
        assert mig_res.returncode == 0
        mig_json = mig_res.json()
        assert mig_json["provenance_source"] == "migrated_legacy_db"
        assert (legacy_dir / PROVENANCE_MARKER_FILENAME).is_file()
        assert _run_isolated(tmp_path, "--data-dir", str(legacy_dir), "show", "1", "--json").json()["summary"] == "Legacy tracked issue"

        # 2. Legacy pre-init runtime-only directory (`server.pid` + `server.json`)
        runtime_dir = tmp_path / "legacy_runtime_dir"
        runtime_dir.mkdir()
        (runtime_dir / "server.pid").write_text("99999999\n", encoding="utf-8")
        (runtime_dir / "server.json").write_text('{"pid": 99999999, "host": "127.0.0.1", "port": 8000}', encoding="utf-8")
        ver_rt = verify_itrack_directory(runtime_dir)
        assert ver_rt["valid_provenance"] is True
        assert ver_rt["provenance_source"] == "runtime_state"

        rt_init = init_workspace(runtime_dir)
        assert rt_init["provenance_source"] == "migrated_runtime_state"
        assert (runtime_dir / PROVENANCE_MARKER_FILENAME).is_file()

        # 3. Concurrent `init_workspace` calls on fresh path converge on same workspace_id
        concurrent_dir = tmp_path / "concurrent_init_ws"
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: init_workspace(concurrent_dir), range(4)))
        assert all(r["ok"] is True and r["verified"] is True for r in results)
        assert len({r["workspace_id"] for r in results}) == 1
        assert len({r["created_at"] for r in results}) == 1

    def test_end_to_end_discovery_driven_headless_cli_and_server_lifecycle(
        self, tmp_path: Path
    ) -> None:
        cwd = tmp_path / "autonomous_agent_repo"
        cwd.mkdir()
        evidence = tmp_path / "trace.log"
        evidence.write_text("ERROR 502 upstream timeout\n", encoding="utf-8")

        # Step 1: Discover `--help` from zero-arg output
        step1 = _run_isolated(cwd)
        assert step1.returncode == 0
        match_help = re.search(r"itrack\.py\s+(--help)", step1.stdout)
        assert match_help is not None

        # Step 2: Discover `--options` and `--self-learn` from `--help`
        step2 = _run_isolated(cwd, match_help.group(1))
        assert step2.returncode == 0
        assert "--options" in step2.stdout and "--self-learn" in step2.stdout

        # Step 3: Learn commands from `--options --json` & `--self-learn --json`
        opts_payload = _run_isolated(cwd, "--options", "--json").json()
        sl_payload = _run_isolated(cwd, "--self-learn", "--json").json()
        assert "itrack.py --init" in sl_payload["prompt"]
        assert "itrack.py init" not in sl_payload["prompt"]
        assert "itrack.py init" not in json.dumps(opts_payload)
        assert any(
            cmd["syntax"].startswith("itrack.py --init")
            for grp in opts_payload["command_groups"]
            for cmd in grp["commands"]
        )

        # Positional `itrack.py init` is rejected without initializing ./itrack-issues
        bad_pos = _run_isolated(cwd, "init", "--json")
        assert bad_pos.returncode == 1
        assert bad_pos.json()["error"] == "usage_error"
        assert not (cwd / "itrack-issues").exists()

        # Initialize default ./itrack-issues workspace (no --data-dir passed)
        init_out = _run_isolated(cwd, "--init", "--json")
        assert init_out.returncode == 0
        init_data = init_out.json()
        ws_dir = cwd / "itrack-issues"
        assert Path(init_data["data_dir"]) == ws_dir.resolve()
        ws_id = init_data["workspace_id"]

        try:
            # Headless CLI lifecycle using default ./itrack-issues
            created = _run_isolated(
                cwd,
                "--actor",
                "agent-bot",
                "create",
                "--summary",
                "Discovery driven bug",
                "--description",
                "## Root Cause\nUpstream gateway returns **502**.",
                "--priority",
                "high",
                "--type",
                "bug",
                "--label",
                "gateway",
                "--attach",
                str(evidence),
                "--json",
            )
            assert created.returncode == 0
            issue_1 = created.json()
            assert issue_1["number"] == 1
            assert issue_1["attachment_count"] == 1

            cmt = _run_isolated(
                cwd,
                "--actor",
                "agent-bot",
                "comment",
                "add",
                "1",
                "--stdin",
                "--json",
                stdin_text="Reproduced via headless CLI workflow.",
            )
            assert cmt.returncode == 0
            assert cmt.json()["author"] == "agent-bot"

            assert _run_isolated(cwd, "status", "1", "in_progress", "--json").json()["status"] == "in_progress"
            assert _run_isolated(cwd, "close", "1", "--json").json()["status"] == "closed"

            exported = _run_isolated(cwd, "export", "--format", "json").json()
            assert exported["count"] == 1

            # Start server via CLI and verify /api/health & /api/meta provenance fields
            srv_start = _run_isolated(cwd, "server", "start", "--host", "127.0.0.1", "--port", "0", "--json")
            assert srv_start.returncode == 0, f"STDOUT={srv_start.stdout}\nSTDERR={srv_start.stderr}"
            srv_info = srv_start.json()
            assert srv_info["running"] is True and srv_info["healthy"] is True
            assert Path(srv_info["data_dir"]) == ws_dir.resolve()
            base_url = srv_info["url"]

            with httpx.Client(trust_env=False, timeout=3.0) as client:
                health = client.get(f"{base_url}/api/health")
                assert health.status_code == 200
                h_json = health.json()
                assert h_json["provenance_verified"] is True
                assert h_json["workspace_id"] == ws_id
                assert Path(h_json["data_dir"]) == ws_dir.resolve()

                meta = client.get(f"{base_url}/api/meta")
                assert meta.status_code == 200
                assert meta.json()["workspace"]["workspace_id"] == ws_id
                assert meta.json()["workspace"]["provenance_verified"] is True

                issue_api = client.get(f"{base_url}/api/issues/1")
                assert issue_api.status_code == 200
                assert issue_api.json()["summary"] == "Discovery driven bug"
                assert issue_api.json()["status"] == "closed"

            stop_res = _run_isolated(cwd, "server", "stop", "--json")
            assert stop_res.returncode == 0
            assert stop_res.json()["stopped"] is True
        finally:
            stop_server(ws_dir, force=True)
