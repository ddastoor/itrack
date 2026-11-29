"""Spec-anchored tests for zero-arg -> --help -> --options/--self-learn complete AI onboarding and docs."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from itrack_core import (  # noqa: E402
    FEATURES_CATALOG,
    SYNC_POINT_MARKER,
    TOP_LEVEL_HELP_TEXT,
    VALID_BOARD_GROUP_BY,
    VALID_COMMIT_LINK_KINDS,
    VALID_EVENT_TYPES,
    VALID_VIEW_MODES,
    ZERO_ARG_TEXT,
    build_options_payload,
    build_parser,
    build_self_learn_payload,
    render_options_manual,
    render_self_learn_prompt,
)
from tests.unit_and_cli.conftest import CLIResult, ITRACK_CLI, PYTHON_BIN  # noqa: E402


def _run_clean(cwd: Path, *args: str) -> CLIResult:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("ITRACK_DATA_DIR", None)
    proc = subprocess.run(
        [PYTHON_BIN, "-B", str(ITRACK_CLI), *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return CLIResult(args=list(args), returncode=proc.returncode, stdout=proc.stdout, stderr=proc.stderr)


def _top_level_parser_commands() -> set[str]:
    parser = build_parser()
    cmds: set[str] = set()
    for act in parser._actions:
        if isinstance(act, argparse._SubParsersAction):
            cmds.update(act.choices.keys())
    return cmds


class TestDiscoveryAndCompleteOnboarding:
    """Verify zero-arg discovery ladder, complete --options/--self-learn coverage, and cold-start agent bootstrap."""

    def test_zero_arg_and_help_untouched_and_no_positional_init_regressions(self, tmp_path: Path) -> None:
        cwd = tmp_path / "fresh_repo"
        cwd.mkdir()

        z_res = _run_clean(cwd)
        assert z_res.returncode == 0
        assert z_res.stdout == "Run:\n    itrack.py --help\n"
        assert list(cwd.iterdir()) == []

        h_res = _run_clean(cwd, "--help")
        assert h_res.returncode == 0
        assert h_res.stdout == TOP_LEVEL_HELP_TEXT + "\n"
        assert "--options" in h_res.stdout and "--self-learn" in h_res.stdout
        assert list(cwd.iterdir()) == []

        opts_text = render_options_manual()
        sl_text = render_self_learn_prompt()
        opts_json = json.dumps(build_options_payload())
        sl_json = json.dumps(build_self_learn_payload())
        install_md = (REPO_ROOT / "INSTALLATION-INSTRUCTIONS.md").read_text(encoding="utf-8")

        for blob_name, blob in (
            ("zero_arg", ZERO_ARG_TEXT),
            ("top_help", TOP_LEVEL_HELP_TEXT),
            ("options_text", opts_text),
            ("options_json", opts_json),
            ("self_learn_text", sl_text),
            ("self_learn_json", sl_json),
            ("features_catalog", json.dumps(FEATURES_CATALOG)),
            ("installation_md", install_md),
        ):
            assert "itrack.py init" not in blob, f"Forbidden positional `itrack.py init` found in {blob_name}"

    def test_options_and_self_learn_document_every_parser_command_flag_and_protocol(self) -> None:
        opts_text = render_options_manual()
        sl_text = render_self_learn_prompt()
        opts_payload = build_options_payload()
        sl_payload = build_self_learn_payload()

        # Every command registered on top-level build_parser() appears in both manuals
        all_cmds = _top_level_parser_commands()
        expected_new_cmds = {
            "next",
            "claim",
            "checklist",
            "check",
            "subissue",
            "milestone",
            "board",
            "graph",
            "view",
            "stats",
            "git-sync",
            "git-hook",
            "commit",
            "events",
            "mcp",
        }
        assert expected_new_cmds.issubset(all_cmds)
        for cmd in sorted(all_cmds):
            assert cmd in opts_text, f"Command '{cmd}' missing from --options manual"
        for cmd in sorted(all_cmds - {"unarchive"}):
            assert cmd in sl_text, f"Command '{cmd}' missing from --self-learn prompt"

        # New enums & flags present in --options --json
        enums = opts_payload["enums"]
        assert enums["view_modes"] == list(VALID_VIEW_MODES)
        assert enums["board_group_by"] == list(VALID_BOARD_GROUP_BY)
        assert enums["commit_link_kinds"] == list(VALID_COMMIT_LINK_KINDS)
        assert enums["event_types"] == list(VALID_EVENT_TYPES)

        for flag in (
            "--ready",
            "--parent",
            "--clear-parent",
            "--checklist",
            "--next",
            "--force",
            "--group-by",
            "--manifest",
            "--since-id",
            "--follow",
        ):
            assert flag in opts_text, f"Flag '{flag}' missing from --options manual"
            assert flag in sl_text, f"Flag '{flag}' missing from --self-learn prompt"

        # Exhaustive AI agent training rules & protocols in --self-learn
        assert sl_payload["ok"] is True
        rules = sl_payload["rules"]
        for req_rule_key in (
            "always_init_first",
            "always_use_json",
            "non_interactive",
            "never_force_foreign_dirs",
            "never_modify_itrack_source",
            "change_first_check_existing",
            "status_lifecycle_first",
            "ready_queue_and_atomic_claim",
            "checklists_and_subissues",
            "git_traceability_and_views",
            "mcp_server_mode",
            "sync_point_handoff",
        ):
            assert req_rule_key in rules and isinstance(rules[req_rule_key], str) and rules[req_rule_key].strip()

        for required_phrase in (
            "itrack.py --init",
            "BEGIN IMMEDIATE",
            "dependency_cycle",
            "hierarchy_cycle",
            "Refs #N",
            "Fixes #N",
            "Closes #N",
            "itrack.py mcp",
            "JSON-RPC 2.0",
            SYNC_POINT_MARKER,
            "DO NOT MODIFY iTrack SOURCE CODE AT ALL",
        ):
            assert required_phrase in sl_text, f"Missing onboarding guidance '{required_phrase}' in --self-learn"

        # FEATURES_CATALOG count == 20 and includes new capabilities
        assert len(FEATURES_CATALOG) == 20
        combined_catalog = json.dumps(FEATURES_CATALOG)
        for tok in ("next", "claim", "checklist", "subissue", "board", "graph", "view", "git-sync", "stats", "mcp"):
            assert tok in combined_catalog

        # INSTALLATION-INSTRUCTIONS.md documents multi-Python, cross-platform, and all new workflows
        install_md = (REPO_ROOT / "INSTALLATION-INSTRUCTIONS.md").read_text(encoding="utf-8")
        for doc_tok in (
            "3.10",
            "3.13",
            "Linux",
            "macOS",
            "Windows",
            "EGG-INFO/universal_core.zlib",
            "itrack.py mcp",
            "next",
            "claim",
            "checklist",
            "subissue",
            "milestone",
            "board",
            "graph",
            "git-sync",
            "stats",
            "events",
        ):
            assert doc_tok in install_md, f"Missing '{doc_tok}' in INSTALLATION-INSTRUCTIONS.md"

    def test_simulated_cold_start_ai_agent_bootstrap_from_zero_arg(self, tmp_path: Path) -> None:
        ws_repo = tmp_path / "cold_start_project"
        ws_repo.mkdir()

        # Step 1: 0-arg
        s1 = _run_clean(ws_repo)
        assert s1.returncode == 0
        next_cmd = s1.stdout.strip().splitlines()[-1].strip().split()[-1]
        assert next_cmd == "--help"

        # Step 2: --help
        s2 = _run_clean(ws_repo, next_cmd)
        assert s2.returncode == 0
        assert "itrack.py --self-learn" in s2.stdout

        # Step 3: --self-learn --json
        s3 = _run_clean(ws_repo, "--self-learn", "--json")
        assert s3.returncode == 0
        sl_data = s3.json()
        assert "itrack.py --init" in sl_data["prompt"]

        # Step 4: --init --json
        s4 = _run_clean(ws_repo, "--init", "--json")
        assert s4.returncode == 0
        assert s4.json()["verified"] is True

        # Step 5: Execute core new + classic workflows purely via CLI
        epic = _run_clean(
            ws_repo,
            "--actor",
            "new-agent",
            "create",
            "--summary",
            "Cold start epic",
            "--description",
            "<p>Bootstrap workflow</p>",
            "--checklist",
            "Init verified",
            "--json",
        ).json()
        child = _run_clean(
            ws_repo,
            "--actor",
            "new-agent",
            "subissue",
            "add",
            str(epic["number"]),
            "--summary",
            "Cold start child",
            "--description",
            "<p>Child task</p>",
            "--json",
        ).json()
        assert _run_clean(ws_repo, "link", "add", str(epic["number"]), "blocks", str(child["number"]), "--json").returncode == 0
        assert _run_clean(ws_repo, "next", "--json").json()["items"][0]["number"] == epic["number"]

        claimed = _run_clean(ws_repo, "--actor", "new-agent", "claim", "--next", "--json").json()
        assert claimed["number"] == epic["number"]
        assert claimed["status"] == "in_progress"

        assert _run_clean(ws_repo, "check", str(epic["number"]), str(epic["checklist"][0]["id"]), "--json").json()["completed"] is True
        assert _run_clean(ws_repo, "comment", "sync", str(epic["number"]), "--body", "State: in progress", "--json").returncode == 0
        assert _run_clean(ws_repo, "board", "--json").json()["total"] == 2
        assert _run_clean(ws_repo, "graph", str(epic["number"]), "--json").json()["edge_count"] == 1
        assert _run_clean(ws_repo, "view", "create", "agent-queue", "--ready", "--json").returncode == 0
        assert _run_clean(ws_repo, "view", "run", "agent-queue", "--json").returncode == 0
        assert _run_clean(ws_repo, "stats", "--json").json()["total_issues"] == 2
        assert _run_clean(ws_repo, "mcp", "--manifest", "--json").json()["protocol"] == "mcp-jsonrpc-2.0"
