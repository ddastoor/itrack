"""Deterministic non-interactive CLI for iTrack with full UI parity."""

from __future__ import annotations

import argparse
import html
import json
import math
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import webbrowser
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal, NoReturn, cast

from itrack_core.analytics import compute_workspace_stats
from itrack_core.backups import create_backup, list_backups, prune_backups, restore_backup
from itrack_core.changelog import generate_changelog
from itrack_core.context_packer import pack_compact_issue_context
from itrack_core.discovery import (
    TOP_LEVEL_HELP_TEXT,
    ZERO_ARG_TEXT,
    build_options_payload,
    build_self_learn_payload,
    render_options_manual,
    render_self_learn_prompt,
)
from itrack_core.exporter import export_issues, import_issues_json
from itrack_core.git_tracker import (
    format_diff_stat_html,
    get_git_hook_status,
    inspect_git_commit,
    inspect_git_diff_stat,
    inspect_git_head,
    install_git_hook,
    remove_git_hook,
    resolve_comment_traceability_with_git,
    run_pre_commit_check,
    sync_repo_commits,
)
from itrack_core.hooks import (
    add_local_hook,
    list_local_hooks,
    remove_local_hook,
    test_local_hook,
)
from itrack_core.ledger import (
    get_ledger_status,
    get_merge_driver_status,
    install_merge_driver,
    rebuild_from_ledger,
    remove_merge_driver,
    run_three_way_merge,
    sync_ledger,
)
from itrack_core.maintenance import run_workspace_doctor, run_workspace_gc
from itrack_core.mcp_server import (
    build_mcp_client_configs,
    get_mcp_tools_manifest,
    run_mcp_stdio_server,
)
from itrack_core.models import (
    ConflictError,
    DEFAULT_BACKUP_KEEP,
    DEFAULT_DISPLAY_MODE,
    DEFAULT_TUI_VIEW,
    FEATURES_CATALOG,
    ITrackError,
    NotFoundError,
    SINGLETON_REPO_TYPE,
    ServerError,
    VALID_COMMENT_TAGS,
    VALID_DISPLAY_MODES,
    VALID_EXPORT_FORMATS,
    VALID_HOOK_ACTIONS,
    VALID_ISSUE_TYPES,
    VALID_REMOTE_PROVIDERS,
    VALID_STATUSES,
    VALID_TUI_VIEWS,
    VERSION,
    ValidationError,
    format_timestamp_seconds,
    normalize_comment_tags,
    normalize_file_scopes,
    normalize_label_list,
    parse_issue_number,
    parse_positive_int,
    validate_enum,
)
from itrack_core.onboarding import (
    inspect_repo_onboarding,
    install_repo_onboarding,
    remove_repo_onboarding,
)
from itrack_core.remote_sync import get_remote_status, pull_remote_issues, push_remote_issue
from itrack_core.richtext import detect_caller_surface, render_rich_html_for_cli
from itrack_core.search_engine import SEARCH_SYNTAX_GUIDE, execute_unified_search
from itrack_core.secrets_guard import scan_workspace_for_secrets
from itrack_core.similarity import find_similar_issues
from itrack_core.upgrader import apply_upgrade, check_for_upgrade
from itrack_core.server_ctl import (
    DEFAULT_SERVER_HOST,
    DEFAULT_SERVER_PORT,
    DEFAULT_START_TIMEOUT,
    DEFAULT_STOP_TIMEOUT,
    _allocate_free_port,
    _format_url,
    _validate_host,
    _validate_port,
    _validate_timeout,
    get_server_paths,
    get_server_status,
    restart_server,
    start_server,
    stop_server,
)
from itrack_core.storage import (
    DEFAULT_REPO_ROOT,
    IssueStore,
    _UNSET as _STORE_UNSET,
    attach_http_urls_to_media,
    init_workspace,
    resolve_data_dir,
)
from itrack_core.tui import render_tui_snapshot, run_curses_tui


def _parse_unique_attachment_ids(raw_ids: Sequence[str] | None) -> list[int]:
    """Parse attachment IDs preserving first-seen order without duplicates."""
    return list(dict.fromkeys(parse_positive_int(x, "attachment_id") for x in (raw_ids or [])))


def _resolve_comment_actor(raw_author: str | None, fallback_actor: str | None) -> str | None:
    """Use non-blank --author override when provided, otherwise fall back to resolved actor."""
    return (raw_author.strip() if isinstance(raw_author, str) else "") or fallback_actor


class _ITrackArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that disables flag abbreviations and raises ValidationError (exit code 1)."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("allow_abbrev", False)
        super().__init__(*args, **kwargs)

    def error(self, message: str) -> NoReturn:
        raise ValidationError(message, code="usage_error")


def _build_global_parent() -> _ITrackArgumentParser:
    parent = _ITrackArgumentParser(add_help=False)
    parent.add_argument(
        "--data-dir",
        dest="data_dir",
        default=argparse.SUPPRESS,
        help="Override backing data directory (default: ITRACK_DATA_DIR or ./itrack-issues).",
    )
    parent.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Output machine-readable JSON to stdout.",
    )
    parent.add_argument(
        "--actor",
        dest="actor",
        default=argparse.SUPPRESS,
        help="Actor/author identity (default: ITRACK_USER or 'anonymous').",
    )
    return parent


def _add_list_filter_args(parser: argparse.ArgumentParser, *, include_type: bool = True) -> None:
    parser.add_argument("--page", type=int, default=1, help="Page number (default: 1).")
    parser.add_argument("--per-page", "--page-size", dest="per_page", type=int, default=10, help="Items per page (default: 10).")
    parser.add_argument("--status", action="append", default=None, help="Filter by status (repeatable or comma-separated).")
    parser.add_argument("--priority", action="append", default=None, help="Filter by priority (repeatable or comma-separated).")
    if include_type:
        parser.add_argument("--type", dest="issue_type", action="append", default=None, help="Filter by issue type.")
    parser.add_argument("--label", dest="labels", action="append", default=None, help="Filter by label(s).")
    parser.add_argument("--assignee", default=None, help="Filter by assignee.")
    parser.add_argument("--reporter", default=None, help="Filter by reporter.")
    parser.add_argument("--milestone", default=None, help="Filter by milestone.")
    parser.add_argument("--created-from", default=None, help="Created-at lower bound (YYYY-MM-DD or ISO).")
    parser.add_argument("--created-to", default=None, help="Created-at upper bound (YYYY-MM-DD or ISO).")
    parser.add_argument("--updated-from", default=None, help="Updated-at lower bound (YYYY-MM-DD or ISO).")
    parser.add_argument("--updated-to", default=None, help="Updated-at upper bound (YYYY-MM-DD or ISO).")
    parser.add_argument("--sort-by", default="number", help="Sort field (number|created_at|updated_at|priority|status|summary).")
    parser.add_argument("--sort-order", default="asc", help="Sort order (asc|desc).")
    parser.add_argument("--include-archived", action="store_true", help="Include archived issues.")
    parser.add_argument("--archived-only", action="store_true", help="Show archived issues only.")
    parser.add_argument("--ready", dest="ready_only", action="store_true", help="Show only ready unblocked open issues.")
    parser.add_argument("--parent", dest="parent_number", default=None, help="Filter by parent issue number.")


def _add_issue_create_args(
    parser: argparse.ArgumentParser,
    *,
    include_type: bool = True,
    include_parent: bool = True,
) -> None:
    parser.add_argument("--summary", default=None, help="Mandatory single-line summary.")
    parser.add_argument("--description", default=None, help="Mandatory rich-text description (HTML or Markdown).")
    parser.add_argument("--description-file", default=None, help="Read description from file path.")
    parser.add_argument("--description-stdin", action="store_true", help="Read description from stdin.")
    parser.add_argument("--editor", action="store_true", help="Compose rich-text description in external editor (humans only; uses --editor-cmd / ITRACK_EDITOR / VISUAL / EDITOR).")
    parser.add_argument("--editor-cmd", default=None, help="Override external editor command when --editor is used.")
    parser.add_argument("--status", default="open", help="Initial status (default: open).")
    parser.add_argument("--priority", default=None, help="Priority (default: medium, or template default).")
    if include_type:
        parser.add_argument(
            "--type",
            dest="issue_type",
            default=None,
            help=f"Issue type ({'|'.join(VALID_ISSUE_TYPES)}, default: task, or template default).",
        )
    parser.add_argument("--label", dest="label_list", action="append", default=None, help="Add label (repeatable).")
    parser.add_argument("--labels", dest="labels_csv", default=None, help="Comma-separated labels.")
    parser.add_argument("--assignee", default=None, help="Assignee username.")
    parser.add_argument("--reporter", default=None, help="Reporter username.")
    parser.add_argument("--milestone", default=None, help="Milestone name.")
    parser.add_argument("--due-date", default=None, help="Due date (YYYY-MM-DD).")
    if include_parent:
        parser.add_argument("--parent", dest="parent_number", default=None, help="Parent issue number.")
    parser.add_argument("--checklist", dest="checklist_items", action="append", default=None, help="Add acceptance checklist item (repeatable).")
    parser.add_argument("--link", action="append", default=None, help="Initial link <REL_TYPE>:<TARGET_NUM>.")
    parser.add_argument("--image", action="append", default=None, help="Upload & embed local image file.")
    parser.add_argument("--image-alt", action="append", default=None, help="Alt text for embedded image.")
    parser.add_argument("--image-url", action="append", default=None, help="Embed image by URL or data URI.")
    parser.add_argument("--attach", action="append", default=None, help="Attach a local file to the issue (repeatable).")
    parser.add_argument("--scope", dest="file_scopes", action="append", default=None, help="Declare owned file/path glob pattern (repeatable or CSV, e.g. src/auth/**).")
    parser.add_argument("--template", default=None, help="Apply a reusable project issue template/blueprint by name.")
    parser.add_argument("--check-duplicates", action="store_true", help="Warn with ranked similar/duplicate issues after creating.")
    parser.add_argument("--fail-on-duplicate", action="store_true", help="Abort creation if a high-confidence duplicate exists (unless --force).")
    parser.add_argument("--force", action="store_true", help="Override --fail-on-duplicate warning.")
    parser.add_argument("--allow-secrets", action="store_true", help="Allow high-confidence credentials/secrets instead of blocking.")
    parser.add_argument("--redact-secrets", action="store_true", help="Automatically redact detected secrets as [REDACTED:<KIND>] before saving.")


def _add_comment_body_and_media_args(
    parser: argparse.ArgumentParser,
    *,
    include_remove_attachment: bool = False,
) -> None:
    parser.add_argument("--body", default=None, help="Comment body (HTML or Markdown).")
    parser.add_argument("--body-file", default=None, help="Read comment body from file.")
    parser.add_argument("--stdin", action="store_true", help="Read comment body from stdin.")
    parser.add_argument("--editor", action="store_true", help="Compose/edit rich-text comment in external editor (humans only; uses --editor-cmd / ITRACK_EDITOR / VISUAL / EDITOR).")
    parser.add_argument("--editor-cmd", default=None, help="Override external editor command when --editor is used.")
    parser.add_argument("--author", default=None, help="Comment author/actor identity.")
    parser.add_argument("--image", action="append", default=None, help="Upload & embed local image file.")
    parser.add_argument("--image-alt", action="append", default=None, help="Alt text for embedded image.")
    parser.add_argument("--image-url", action="append", default=None, help="Embed image by URL or data URI.")
    parser.add_argument("--attach", action="append", default=None, help="Attach a local file to the comment (repeatable).")
    parser.add_argument("--commit-sha", default=None, help="Optional Git commit SHA (7-40 hex) for traceability.")
    parser.add_argument("--git-branch", default=None, help="Optional Git branch name for traceability.")
    parser.add_argument("--release-tag", default=None, help="Optional release tag (e.g. v1.5.0) for traceability.")
    parser.add_argument(
        "--release-status",
        default=None,
        help="Optional GitHub/release status (local_only|pushed|tagged|released).",
    )
    parser.add_argument("--commit-url", default=None, help="Optional GitHub/VCS commit URL.")
    parser.add_argument("--release-url", default=None, help="Optional GitHub/VCS release URL.")
    parser.add_argument(
        "--auto-git",
        action="store_true",
        help="Auto-fill unset commit SHA, branch, release tag/status, and GitHub URLs from local git HEAD.",
    )
    parser.add_argument(
        "--diff-stat",
        action="store_true",
        help="Embed compact `git diff --numstat` summary (files modified, +lines/-lines) into the comment body.",
    )
    parser.add_argument(
        "--tag",
        dest="comment_tags",
        action="append",
        default=None,
        help=f"Attach first-class typed comment tag (repeatable or CSV: {'|'.join(VALID_COMMENT_TAGS)}).",
    )
    parser.add_argument("--repo", dest="git_repo", default=None, help="Optional local git repo path for --auto-git / GitHub URL derivation.")
    parser.add_argument("--allow-secrets", action="store_true", help="Allow high-confidence credentials/secrets instead of blocking.")
    parser.add_argument("--redact-secrets", action="store_true", help="Automatically redact detected secrets as [REDACTED:<KIND>] before saving.")
    if include_remove_attachment:
        parser.add_argument(
            "--remove-attachment",
            action="append",
            default=None,
            help="Remove attachment ID from the comment (repeatable).",
        )


def _validate_optional_status(raw_status: str | None) -> str | None:
    if raw_status is None:
        return None
    return validate_enum(raw_status, VALID_STATUSES, "status")


def _add_server_start_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--host", default=DEFAULT_SERVER_HOST, help=f"Bind host (default: {DEFAULT_SERVER_HOST}).")
    parser.add_argument("--port", type=int, default=DEFAULT_SERVER_PORT, help=f"Bind port (default: {DEFAULT_SERVER_PORT}, 0 for ephemeral).")
    parser.add_argument("--timeout", type=float, default=DEFAULT_START_TIMEOUT, help=f"Startup health wait timeout in seconds (default: {DEFAULT_START_TIMEOUT}).")
    parser.add_argument("--open-browser", action="store_true", help="Open Web UI in default browser after startup.")
    parser.add_argument("--foreground", action="store_true", help="Run server in foreground instead of detaching.")


def _add_server_stop_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--timeout", type=float, default=DEFAULT_STOP_TIMEOUT, help=f"Graceful shutdown wait timeout in seconds (default: {DEFAULT_STOP_TIMEOUT}).")
    parser.add_argument("--force", action="store_true", help="Send SIGKILL immediately instead of SIGTERM.")


def _register_issue_subcommands(
    subparsers: argparse._SubParsersAction[Any],
    global_parent: _ITrackArgumentParser,
    *,
    include_view_alias: bool = True,
) -> None:
    # create
    p_create = subparsers.add_parser("create", parents=[global_parent], help="Create a new auto-numbered issue.")
    _add_issue_create_args(p_create, include_type=True)
    p_create.set_defaults(_handler="create")

    # list
    p_list = subparsers.add_parser("list", parents=[global_parent], help="List issues with pagination, filters, search, and sorting.")
    _add_list_filter_args(p_list)
    p_list.add_argument("--search", default=None, help="Full-text search query.")
    p_list.set_defaults(_handler="list")

    # find
    p_find = subparsers.add_parser(
        "find",
        parents=[global_parent],
        help="Find issues by optional search query and/or structured filters.",
    )
    p_find.add_argument("query", nargs="?", default=None, help="Optional full-text search query.")
    _add_list_filter_args(p_find)
    p_find.add_argument("--search", default=None, help="Optional full-text search query.")
    p_find.set_defaults(_handler="find")

    # show / view
    show_cmds = ("show", "view") if include_view_alias else ("show",)
    for cmd_name in show_cmds:
        p_show = subparsers.add_parser(cmd_name, parents=[global_parent], help="Show full issue details.")
        p_show.add_argument("issue_number", help="Issue number (e.g. 1 or #1).")
        p_show.add_argument(
            "--display",
            default=DEFAULT_DISPLAY_MODE,
            help="Caller display surface mode (auto|cli|markdown|ide, default: auto).",
        )
        p_show.add_argument(
            "--open-images",
            action="store_true",
            help="Open embedded images in the OS image viewer/browser.",
        )
        p_show.set_defaults(_handler="show")

    # context
    p_context = subparsers.add_parser(
        "context",
        parents=[global_parent],
        help="Show full issue context including [SYNC-POINT] handoff comments.",
    )
    p_context.add_argument("issue_number", help="Issue number (e.g. 1 or #1).")
    p_context.add_argument(
        "--display",
        default=DEFAULT_DISPLAY_MODE,
        help="Caller display surface mode (auto|cli|markdown|ide, default: auto).",
    )
    p_context.add_argument(
        "--open-images",
        action="store_true",
        help="Open embedded images in the OS image viewer/browser.",
    )
    p_context.add_argument("--compact", action="store_true", help="Pack a token-budgeted HTML-free LLM digest.")
    p_context.add_argument("--max-tokens", type=int, default=1500, help="Token budget for --compact context (100-32000, default: 1500).")
    p_context.set_defaults(_handler="context")

    # edit
    p_edit = subparsers.add_parser("edit", parents=[global_parent], help="Edit an existing issue.")
    p_edit.add_argument("issue_number", help="Issue number (e.g. 1 or #1).")
    p_edit.add_argument("--summary", default=None, help="Updated single-line summary.")
    p_edit.add_argument("--description", default=None, help="Updated rich-text description.")
    p_edit.add_argument("--description-file", default=None, help="Read updated description from file.")
    p_edit.add_argument("--description-stdin", action="store_true", help="Read updated description from stdin.")
    p_edit.add_argument("--editor", action="store_true", help="Edit rich-text description in external editor (humans only; pre-filled with current text).")
    p_edit.add_argument("--editor-cmd", default=None, help="Override external editor command when --editor is used.")
    p_edit.add_argument("--image", action="append", default=None, help="Upload & embed local image file.")
    p_edit.add_argument("--image-alt", action="append", default=None, help="Alt text for embedded image.")
    p_edit.add_argument("--image-url", action="append", default=None, help="Embed image by URL or data URI.")
    p_edit.add_argument("--status", default=None, help="New status.")
    p_edit.add_argument("--priority", default=None, help="New priority.")
    p_edit.add_argument("--type", dest="issue_type", default=None, help="New issue type.")
    p_edit.add_argument("--assignee", default=None, help="New assignee.")
    p_edit.add_argument("--unassign", action="store_true", help="Clear assignee.")
    p_edit.add_argument("--reporter", default=None, help="New reporter.")
    p_edit.add_argument("--clear-reporter", action="store_true", help="Clear reporter.")
    p_edit.add_argument("--milestone", default=None, help="New milestone.")
    p_edit.add_argument("--clear-milestone", action="store_true", help="Clear milestone.")
    p_edit.add_argument("--due-date", default=None, help="New due date (YYYY-MM-DD).")
    p_edit.add_argument("--clear-due-date", action="store_true", help="Clear due date.")
    p_edit.add_argument("--parent", dest="parent_number", default=None, help="Set parent issue number.")
    p_edit.add_argument("--clear-parent", action="store_true", help="Clear parent issue link.")
    p_edit.add_argument("--set-labels", default=None, help="Replace labels with CSV list.")
    p_edit.add_argument("--clear-labels", action="store_true", help="Remove all labels.")
    p_edit.add_argument("--add-label", action="append", default=None, help="Add label(s).")
    p_edit.add_argument("--remove-label", action="append", default=None, help="Remove label(s).")
    p_edit.add_argument("--attach", action="append", default=None, help="Attach a local file to the issue (repeatable).")
    p_edit.add_argument("--remove-attachment", action="append", default=None, help="Remove attachment ID from the issue (repeatable).")
    p_edit.add_argument("--scope", dest="file_scopes", action="append", default=None, help="Replace declared file ownership globs (repeatable or CSV).")
    p_edit.add_argument("--clear-scopes", action="store_true", help="Clear all declared file ownership globs.")
    p_edit.add_argument("--require-checklist-complete", action="store_true", help="Close gate: fail when closing if any checklist item is unchecked.")
    p_edit.add_argument("--require-green-verify", action="store_true", help="Close gate: fail when closing unless latest verification passed.")
    p_edit.add_argument("--require-approved", action="store_true", help="Close gate: fail when closing unless review state is approved.")
    p_edit.add_argument("--expected-updated-at", default=None, help="Optimistic concurrency guard: abort with stale_version conflict if updated_at changed.")
    p_edit.add_argument("--allow-secrets", action="store_true", help="Allow high-confidence credentials/secrets instead of blocking.")
    p_edit.add_argument("--redact-secrets", action="store_true", help="Automatically redact detected secrets as [REDACTED:<KIND>] before saving.")
    p_edit.set_defaults(_handler="edit")

    # status
    p_status = subparsers.add_parser("status", parents=[global_parent], help="Transition issue workflow status.")
    p_status.add_argument("issue_number", help="Issue number.")
    p_status.add_argument(
        "status_value",
        help="Target status (open|in_progress|in_review|blocked|on_hold|resolved|closed|canceled).",
    )
    p_status.add_argument("--require-checklist-complete", action="store_true", help="Close gate: require all checklist items checked.")
    p_status.add_argument("--require-green-verify", action="store_true", help="Close gate: require latest verification exit_code=0.")
    p_status.add_argument("--require-approved", action="store_true", help="Close gate: require review state approved.")
    p_status.add_argument("--expected-updated-at", default=None, help="Optimistic concurrency guard: abort with stale_version conflict if updated_at changed.")
    p_status.set_defaults(_handler="status")

    # type
    p_type = subparsers.add_parser("type", parents=[global_parent], help="Change issue type.")
    p_type.add_argument("issue_number", help="Issue number.")
    p_type.add_argument(
        "issue_type",
        help=f"Target issue type ({'|'.join(VALID_ISSUE_TYPES)}).",
    )
    p_type.add_argument("--expected-updated-at", default=None, help="Optimistic concurrency guard: abort with stale_version conflict if updated_at changed.")
    p_type.set_defaults(_handler="type")

    # close / reopen / archive / restore
    p_close = subparsers.add_parser("close", parents=[global_parent], help="Close an issue.")
    p_close.add_argument("issue_number", help="Issue number.")
    p_close.add_argument("--require-checklist-complete", action="store_true", help="Close gate: require all checklist items checked.")
    p_close.add_argument("--require-green-verify", action="store_true", help="Close gate: require latest verification exit_code=0.")
    p_close.add_argument("--require-approved", action="store_true", help="Close gate: require review state approved.")
    p_close.set_defaults(_handler="close")

    p_reopen = subparsers.add_parser("reopen", parents=[global_parent], help="Reopen a closed issue.")
    p_reopen.add_argument("issue_number", help="Issue number.")
    p_reopen.set_defaults(_handler="reopen")

    p_clone = subparsers.add_parser("clone", parents=[global_parent], help="Clone an issue into a new sequential issue.")
    p_clone.add_argument("issue_number", help="Source issue number.")
    p_clone.add_argument("--summary", default=None, help="Optional summary for cloned issue.")
    p_clone.set_defaults(_handler="clone")

    p_archive = subparsers.add_parser("archive", parents=[global_parent], help="Archive an issue.")
    p_archive.add_argument("issue_number", help="Issue number.")
    p_archive.set_defaults(_handler="archive")

    p_restore = subparsers.add_parser(
        "restore", aliases=["unarchive"], parents=[global_parent], help="Restore an archived issue."
    )
    p_restore.add_argument("issue_number", help="Issue number.")
    p_restore.set_defaults(_handler="restore")

    p_delete = subparsers.add_parser("delete", parents=[global_parent], help="Permanently delete an issue (requires --yes).")
    p_delete.add_argument("issue_number", help="Issue number.")
    p_delete.add_argument("--yes", "-y", action="store_true", help="Confirm permanent deletion.")
    p_delete.set_defaults(_handler="delete")


def build_parser() -> _ITrackArgumentParser:
    """Build full CLI ArgumentParser."""
    global_parent = _build_global_parent()
    parser = _ITrackArgumentParser(
        prog="itrack.py",
        description="iTrack — Unified CLI & Web UI Issue Tracker",
        parents=[global_parent],
        add_help=False,
    )
    parser.add_argument("-h", "--help", dest="top_help", action="store_true", help="Show discovery help and exit.")
    parser.add_argument("-V", "--version", action="store_true", help="Show version and exit.")
    parser.add_argument("--options", action="store_true", help="Show exhaustive human CLI options manual and exit.")
    parser.add_argument("--self-learn", action="store_true", help="Show AI agent self-learning training prompt and exit.")
    parser.add_argument(
        "--compact",
        dest="self_learn_compact",
        action="store_true",
        help="With --self-learn: emit ultra-dense ~5 KB core operating contract for tight-stdout agent shells.",
    )
    parser.add_argument(
        "--full",
        dest="self_learn_full",
        action="store_true",
        help="With --self-learn: append the exhaustive --options CLI manual to the agent prompt.",
    )
    parser.add_argument(
        "--init",
        action="store_true",
        help="Initialize and verify an iTrack workspace directory (default: ./itrack-issues) and exit.",
    )

    subparsers = parser.add_subparsers(dest="command", metavar="<subcommand>")

    # Top-level features & help
    p_features = subparsers.add_parser("features", parents=[global_parent], help="List all supported issue tracker features.")
    p_features.set_defaults(_handler="features")

    p_help = subparsers.add_parser("help", parents=[global_parent], help="Display CLI help overview.")
    p_help.set_defaults(_handler="help")

    # Top-level issue subcommands (keep `view` top-level as saved views + issue alias)
    _register_issue_subcommands(subparsers, global_parent, include_view_alias=False)

    # Alias group: itrack.py issue <subcommand>
    p_issue_grp = subparsers.add_parser("issue", parents=[global_parent], help="Issue management commands.")
    issue_sub = p_issue_grp.add_subparsers(dest="issue_subcommand", metavar="<issue_subcommand>")
    _register_issue_subcommands(issue_sub, global_parent, include_view_alias=True)
    p_issue_grp.set_defaults(_handler="issue_help")

    # Convenience group: itrack.py todo <add|list>
    p_todo = subparsers.add_parser("todo", parents=[global_parent], help="Quick commands for 'todo' issues.")
    todo_sub = p_todo.add_subparsers(dest="todo_action", metavar="<add|list>")
    p_todo_add = todo_sub.add_parser("add", parents=[global_parent], help="Create a new 'todo' issue.")
    _add_issue_create_args(p_todo_add, include_type=False)
    p_todo_add.set_defaults(issue_type="todo", _handler="create")

    p_todo_list = todo_sub.add_parser("list", parents=[global_parent], help="List 'todo' issues.")
    _add_list_filter_args(p_todo_list, include_type=False)
    p_todo_list.add_argument("--search", default=None, help="Full-text search query.")
    p_todo_list.set_defaults(issue_type=["todo"], _handler="list")
    p_todo.set_defaults(_handler="todo_help")

    # search
    p_search = subparsers.add_parser(
        "search",
        parents=[global_parent],
        help="Unified full-workspace search (DSL qualifiers, BM25 ranking, snippets, regex, fuzzy, facets, flat hits, compact).",
    )
    p_search.add_argument("query", nargs="?", default="", help="Search query string (supports status:, type:, tag:, scope:, has:, is:, in:, entity:, \"phrase\", OR, -neg, /regex/).")
    _add_list_filter_args(p_search)
    p_search.set_defaults(sort_by=None, sort_order=None)
    p_search.add_argument("--mode", default="grouped", help="Result shape: grouped (issues with match snippets) or hits (flat cross-entity hits).")
    p_search.add_argument("--entity", dest="search_entities", action="append", default=None, help="Restrict entities (issue|comment|checklist|commit|verification|review|attachment, repeatable/CSV).")
    p_search.add_argument("--in", dest="in_fields", action="append", default=None, help="Restrict fields (summary|description|comments|checklist|labels|scopes|commits|verifications|reviews|attachments).")
    p_search.add_argument("--tag", dest="search_tag", default=None, help="Filter by comment tag (decision|caveat|blocker|release|sync-point|verification|review).")
    p_search.add_argument("--regex", action="store_true", help="Treat query text as regular expression.")
    p_search.add_argument("--fuzzy", action="store_true", help="Enable typo-tolerant fuzzy token expansion.")
    p_search.add_argument("--facets", action="store_true", default=True, help="Include live facet counts (enabled by default).")
    p_search.add_argument("--no-facets", dest="facets", action="store_false", help="Omit facet counts.")
    p_search.add_argument("--explain", action="store_true", help="Include parsed DSL AST, FTS expression, and per-issue score breakdown.")
    p_search.add_argument("--compact", action="store_true", help="Emit token-budgeted compact Markdown search summary for AI agents.")
    p_search.add_argument("--max-tokens", type=int, default=1500, help="Token budget when --compact is set (default: 1500).")
    p_search.add_argument("--save-view", default=None, help="Save this search query as a reusable Saved View under <NAME>.")
    p_search.add_argument("--history", dest="show_history", action="store_true", help="Show workspace-local recent search history.")
    p_search.add_argument("--clear-history", action="store_true", help="Clear workspace-local search history.")
    p_search.add_argument("--no-history", action="store_true", help="Do not record this search in workspace history.")
    p_search.add_argument("--syntax", dest="show_syntax", action="store_true", help="Print the full search query DSL syntax guide.")
    p_search.set_defaults(_handler="search")

    # link
    p_link = subparsers.add_parser("link", parents=[global_parent], help="Manage issue relationships.")
    link_sub = p_link.add_subparsers(dest="link_action", metavar="<add|remove|list>")
    p_link_add = link_sub.add_parser("add", parents=[global_parent], help="Add a relationship.")
    p_link_add.add_argument("issue_number", help="Source issue number.")
    p_link_add.add_argument("relation_type", help="Relationship type (blocks|blocked_by|relates_to|duplicates).")
    p_link_add.add_argument("target_number", help="Target issue number.")
    p_link_add.set_defaults(_handler="link_add")

    p_link_rem = link_sub.add_parser("remove", parents=[global_parent], help="Remove a relationship.")
    p_link_rem.add_argument("issue_number", help="Issue number.")
    p_link_rem.add_argument("relationship_id", nargs="?", type=int, default=None, help="Relationship ID.")
    p_link_rem.add_argument("--type", dest="relation_type", default=None, help="Relationship type.")
    p_link_rem.add_argument("--target", dest="target_number", default=None, help="Target issue number.")
    p_link_rem.set_defaults(_handler="link_remove")

    p_link_list = link_sub.add_parser("list", parents=[global_parent], help="List issue relationships.")
    p_link_list.add_argument("issue_number", help="Issue number.")
    p_link_list.set_defaults(_handler="link_list")
    p_link.set_defaults(_handler="link_help")

    # label
    p_label = subparsers.add_parser("label", parents=[global_parent], help="Manage labels.")
    label_sub = p_label.add_subparsers(dest="label_action", metavar="<list|create|rename|delete>")
    p_lbl_list = label_sub.add_parser("list", parents=[global_parent], help="List all labels.")
    p_lbl_list.set_defaults(_handler="label_list")

    p_lbl_create = label_sub.add_parser("create", parents=[global_parent], help="Create a label.")
    p_lbl_create.add_argument("name", help="Label name.")
    p_lbl_create.add_argument("--color", default="#3b82f6", help="Hex color (default: #3b82f6).")
    p_lbl_create.set_defaults(_handler="label_create")

    p_lbl_rename = label_sub.add_parser("rename", parents=[global_parent], help="Rename or recolor a label.")
    p_lbl_rename.add_argument("old_name", help="Existing label name.")
    p_lbl_rename.add_argument("new_name", help="New label name.")
    p_lbl_rename.add_argument("--color", default=None, help="Optional new hex color.")
    p_lbl_rename.set_defaults(_handler="label_rename")

    p_lbl_del = label_sub.add_parser("delete", parents=[global_parent], help="Delete a label (requires --yes).")
    p_lbl_del.add_argument("name", help="Label name.")
    p_lbl_del.add_argument("--yes", "-y", action="store_true", help="Confirm label deletion.")
    p_lbl_del.set_defaults(_handler="label_delete")
    p_label.set_defaults(_handler="label_help")

    # bulk
    p_bulk = subparsers.add_parser("bulk", parents=[global_parent], help="Bulk update or delete issues.")
    bulk_sub = p_bulk.add_subparsers(dest="bulk_action", metavar="<update|delete>")
    p_bulk_upd = bulk_sub.add_parser("update", parents=[global_parent], help="Bulk update issues.")
    p_bulk_upd.add_argument("issue_numbers", nargs="+", help="Issue numbers.")
    p_bulk_upd.add_argument("--status", default=None, help="Target status.")
    p_bulk_upd.add_argument("--priority", default=None, help="Target priority.")
    p_bulk_upd.add_argument(
        "--type",
        dest="issue_type",
        default=None,
        help="Target issue type (bug|feature|task|improvement|todo|epic|story|subtask).",
    )
    p_bulk_upd.add_argument("--assignee", default=None, help="Target assignee.")
    p_bulk_upd.add_argument("--unassign", action="store_true", help="Clear assignee.")
    p_bulk_upd.add_argument("--add-label", action="append", default=None, help="Add label(s).")
    p_bulk_upd.add_argument("--remove-label", action="append", default=None, help="Remove label(s).")
    p_bulk_upd.add_argument("--set-labels", default=None, help="Replace labels with CSV list.")
    p_bulk_upd.add_argument("--clear-labels", action="store_true", help="Clear all labels.")
    p_bulk_upd.set_defaults(_handler="bulk_update")

    p_bulk_del = bulk_sub.add_parser("delete", parents=[global_parent], help="Bulk delete issues (requires --yes).")
    p_bulk_del.add_argument("issue_numbers", nargs="+", help="Issue numbers.")
    p_bulk_del.add_argument("--yes", "-y", action="store_true", help="Confirm permanent deletion.")
    p_bulk_del.set_defaults(_handler="bulk_delete")
    p_bulk.set_defaults(_handler="bulk_help")

    # comment
    p_comment = subparsers.add_parser("comment", parents=[global_parent], help="Manage rich-text comments.")
    cmt_sub = p_comment.add_subparsers(dest="comment_action", metavar="<add|list|show|edit|append|sync|delete>")

    p_cmt_add = cmt_sub.add_parser("add", parents=[global_parent], help="Add a rich-text comment.")
    p_cmt_add.add_argument("issue_number", help="Issue number.")
    _add_comment_body_and_media_args(p_cmt_add, include_remove_attachment=False)
    p_cmt_add.add_argument("--sync-point", action="store_true", help="Prefix comment with [SYNC-POINT] handoff marker.")
    p_cmt_add.add_argument("--status", default=None, help="Optionally transition issue status after posting.")
    p_cmt_add.set_defaults(_handler="comment_add")

    p_cmt_list = cmt_sub.add_parser("list", parents=[global_parent], help="List comments for an issue or across all issues (paginated).")
    p_cmt_list.add_argument("issue_number", nargs="?", default=None, help="Optional issue number (omit or pass --all for all comments).")
    p_cmt_list.add_argument("--all", dest="all_comments", action="store_true", help="List comments across all issues in the workspace.")
    p_cmt_list.add_argument("--issue", dest="issue_filter", default=None, help="Filter comments to a specific issue number.")
    p_cmt_list.add_argument("--page", default=None, help="Page number (1-based).")
    p_cmt_list.add_argument("--per-page", "--page-size", dest="per_page", default=None, help="Comments per page (default: 10).")
    p_cmt_list.add_argument("--author", default=None, help="Filter comments by author.")
    p_cmt_list.add_argument("--search", default=None, help="Filter comments by text, author, issue summary, or C-<ID>.")
    p_cmt_list.add_argument("--tag", dest="comment_tags", action="append", default=None, help=f"Filter comments by typed tag ({'|'.join(VALID_COMMENT_TAGS)}).")
    p_cmt_list.add_argument("--sort-order", default=None, help="Sort order (asc|desc).")
    p_cmt_list.add_argument("--include-archived", action="store_true", help="Include comments from archived issues when listing all comments.")
    p_cmt_list.add_argument(
        "--display",
        default=DEFAULT_DISPLAY_MODE,
        help="Caller display surface mode (auto|cli|markdown|ide, default: auto).",
    )
    p_cmt_list.add_argument(
        "--open-images",
        action="store_true",
        help="Open embedded comment images in the OS viewer/browser.",
    )
    p_cmt_list.set_defaults(_handler="comment_list")

    p_cmt_show = cmt_sub.add_parser("show", parents=[global_parent], help="Show a specific comment by globally unique C-<ID> or <issue_number> <comment_id>.")
    p_cmt_show.add_argument("target", help="Globally unique comment ID (e.g. C-4 or 4) OR issue number when paired with comment_id.")
    p_cmt_show.add_argument("comment_id", nargs="?", default=None, help="Optional comment ID when first argument is an issue number.")
    p_cmt_show.add_argument(
        "--display",
        default=DEFAULT_DISPLAY_MODE,
        help="Caller display surface mode (auto|cli|markdown|ide, default: auto).",
    )
    p_cmt_show.add_argument(
        "--open-images",
        action="store_true",
        help="Open embedded comment images in the OS viewer/browser.",
    )
    p_cmt_show.set_defaults(_handler="comment_show")

    p_cmt_edit = cmt_sub.add_parser("edit", parents=[global_parent], help="Edit an existing rich-text comment.")
    p_cmt_edit.add_argument("issue_number", help="Issue number.")
    p_cmt_edit.add_argument("comment_id", help="Comment ID.")
    _add_comment_body_and_media_args(p_cmt_edit, include_remove_attachment=True)
    p_cmt_edit.add_argument("--append", action="store_true", help="Append content onto the existing comment instead of replacing it.")
    p_cmt_edit.add_argument("--sync-point", action="store_true", help="Ensure [SYNC-POINT] handoff marker is present.")
    p_cmt_edit.add_argument("--status", default=None, help="Optionally transition issue status after editing.")
    p_cmt_edit.set_defaults(_handler="comment_edit")

    p_cmt_append = cmt_sub.add_parser("append", parents=[global_parent], help="Append rich-text or attachments onto an existing comment.")
    p_cmt_append.add_argument("issue_number", help="Issue number.")
    p_cmt_append.add_argument("comment_id", help="Comment ID.")
    _add_comment_body_and_media_args(p_cmt_append, include_remove_attachment=False)
    p_cmt_append.add_argument("--sync-point", action="store_true", help="Ensure [SYNC-POINT] handoff marker is present.")
    p_cmt_append.add_argument("--status", default=None, help="Optionally transition issue status after appending.")
    p_cmt_append.set_defaults(_handler="comment_append")

    p_cmt_sync = cmt_sub.add_parser("sync", parents=[global_parent], help="Add or update a [SYNC-POINT] handoff comment.")
    p_cmt_sync.add_argument("issue_number", help="Issue number.")
    p_cmt_sync.add_argument("--comment-id", default=None, help="Target comment ID to update as a [SYNC-POINT].")
    p_cmt_sync.add_argument("--replace-latest", action="store_true", help="Update the latest [SYNC-POINT] comment if one exists.")
    p_cmt_sync.add_argument("--status", default=None, help="Optionally transition issue status after syncing.")
    _add_comment_body_and_media_args(p_cmt_sync, include_remove_attachment=True)
    p_cmt_sync.set_defaults(_handler="comment_sync")

    p_cmt_del = cmt_sub.add_parser("delete", parents=[global_parent], help="Delete a comment (requires --yes).")
    p_cmt_del.add_argument("issue_number", help="Issue number.")
    p_cmt_del.add_argument("comment_id", help="Comment ID.")
    p_cmt_del.add_argument("--yes", "-y", action="store_true", help="Confirm comment deletion.")
    p_cmt_del.set_defaults(_handler="comment_delete")
    p_comment.set_defaults(_handler="comment_help")

    # attachment
    p_att = subparsers.add_parser("attachment", parents=[global_parent], help="Manage issue and comment file attachments.")
    att_sub = p_att.add_subparsers(dest="attachment_action", metavar="<add|list|download|remove>")

    p_att_add = att_sub.add_parser("add", parents=[global_parent], help="Attach a file to an issue or comment.")
    p_att_add.add_argument("issue_number", help="Issue number.")
    p_att_add.add_argument("file_path", help="Local file path to attach.")
    p_att_add.add_argument("--description", default="", help="Optional attachment description.")
    p_att_add.add_argument("--comment-id", default=None, help="Optional comment ID to scope attachment.")
    p_att_add.add_argument("--allow-secrets", action="store_true", help="Allow high-confidence secrets in text attachments.")
    p_att_add.add_argument("--redact-secrets", action="store_true", help="Auto-redact detected secrets in UTF-8 text attachments.")
    p_att_add.set_defaults(_handler="attachment_add")

    p_att_list = att_sub.add_parser("list", parents=[global_parent], help="List attachments on an issue or comment.")
    p_att_list.add_argument("issue_number", help="Issue number.")
    p_att_list.add_argument("--comment-id", default=None, help="Optional comment ID filter.")
    p_att_list.set_defaults(_handler="attachment_list")

    p_att_dl = att_sub.add_parser("download", parents=[global_parent], help="Download an attachment to disk.")
    p_att_dl.add_argument("issue_number", help="Issue number.")
    p_att_dl.add_argument("attachment_id", help="Attachment ID.")
    p_att_dl.add_argument("--output", default=None, help="Output file or directory path.")
    p_att_dl.set_defaults(_handler="attachment_download")

    p_att_rem = att_sub.add_parser("remove", parents=[global_parent], help="Remove an attachment from an issue.")
    p_att_rem.add_argument("issue_number", help="Issue number.")
    p_att_rem.add_argument("attachment_id", help="Attachment ID.")
    p_att_rem.add_argument("--yes", "-y", action="store_true", help="Optional confirmation flag.")
    p_att_rem.set_defaults(_handler="attachment_remove")
    p_att.set_defaults(_handler="attachment_help")

    # history
    p_history = subparsers.add_parser("history", parents=[global_parent], help="View per-issue activity audit log.")
    p_history.add_argument("issue_number", help="Issue number.")
    p_history.set_defaults(_handler="history")

    # export
    p_export = subparsers.add_parser("export", parents=[global_parent], help="Export issues to JSON, CSV, or Markdown.")
    p_export.add_argument("--format", dest="fmt", default="json", help="Export format (json|csv|markdown).")
    p_export.add_argument("--output", default=None, help="Write export output to file path.")
    p_export.add_argument("--issue", default=None, help="Export a single issue by number.")
    _add_list_filter_args(p_export)
    p_export.add_argument("--exclude-archived", action="store_true", help="Exclude archived issues from export.")
    p_export.add_argument("--search", default=None, help="Filter export by search query.")
    p_export.set_defaults(_handler="export")

    # import
    p_import = subparsers.add_parser("import", parents=[global_parent], help="Import issues from JSON file or stdin.")
    p_import.add_argument("path", nargs="?", default=None, help="Path to JSON export file.")
    p_import.add_argument("--stdin", action="store_true", help="Read JSON import payload from stdin.")
    p_import.set_defaults(_handler="import")

    # ui / serve
    p_ui = subparsers.add_parser("ui", aliases=["serve"], parents=[global_parent], help="Start the local Web UI server.")
    p_ui.add_argument("--host", default=DEFAULT_SERVER_HOST, help=f"Bind host (default: {DEFAULT_SERVER_HOST}).")
    p_ui.add_argument("--port", type=int, default=DEFAULT_SERVER_PORT, help=f"Bind port (default: {DEFAULT_SERVER_PORT}).")
    p_ui.add_argument("--open-browser", action="store_true", help="Open Web UI in default browser.")
    p_ui.add_argument("--background", "-d", "--detach", dest="background", action="store_true", help="Run server in the background.")
    p_ui.add_argument("--timeout", type=float, default=DEFAULT_START_TIMEOUT, help=f"Background startup timeout in seconds (default: {DEFAULT_START_TIMEOUT}).")
    p_ui.set_defaults(_handler="ui")

    # server group: server start|stop|status|restart
    p_server = subparsers.add_parser("server", parents=[global_parent], help="Manage the background iTrack Web UI & API server.")
    server_sub = p_server.add_subparsers(dest="server_action", metavar="<start|stop|status|restart>")

    p_srv_start = server_sub.add_parser("start", parents=[global_parent], help="Start the background server.")
    _add_server_start_args(p_srv_start)
    p_srv_start.set_defaults(_handler="server_start")

    p_srv_stop = server_sub.add_parser("stop", parents=[global_parent], help="Stop the background server.")
    _add_server_stop_args(p_srv_stop)
    p_srv_stop.set_defaults(_handler="server_stop")

    p_srv_status = server_sub.add_parser("status", parents=[global_parent], help="Show background server status.")
    p_srv_status.set_defaults(_handler="server_status")

    p_srv_restart = server_sub.add_parser("restart", parents=[global_parent], help="Restart the background server.")
    p_srv_restart.add_argument("--host", default=None, help="Bind host (defaults to previous host or 127.0.0.1).")
    p_srv_restart.add_argument("--port", type=int, default=None, help="Bind port (defaults to previous port or 8000).")
    p_srv_restart.add_argument("--timeout", type=float, default=DEFAULT_START_TIMEOUT, help=f"Startup health wait timeout in seconds (default: {DEFAULT_START_TIMEOUT}).")
    p_srv_restart.add_argument("--stop-timeout", type=float, default=DEFAULT_STOP_TIMEOUT, help=f"Graceful shutdown wait timeout in seconds (default: {DEFAULT_STOP_TIMEOUT}).")
    p_srv_restart.add_argument("--open-browser", action="store_true", help="Open Web UI in default browser after restart.")
    p_srv_restart.set_defaults(_handler="server_restart")
    p_server.set_defaults(_handler="server_help")

    # Top-level convenience start / stop
    p_start = subparsers.add_parser("start", parents=[global_parent], help="Start the background server (alias for `server start`).")
    _add_server_start_args(p_start)
    p_start.set_defaults(_handler="server_start")

    p_stop = subparsers.add_parser("stop", parents=[global_parent], help="Stop the background server (alias for `server stop`).")
    _add_server_stop_args(p_stop)
    p_stop.set_defaults(_handler="server_stop")

    # Ready queue & atomic claiming: next / claim
    p_next = subparsers.add_parser(
        "next",
        parents=[global_parent],
        help="List dependency-aware ready unblocked issues ordered by priority and downstream fan-out.",
    )
    p_next.add_argument("--limit", type=int, default=None, help="Maximum ready issues to return (alias for --per-page).")
    p_next.add_argument("--page", type=int, default=1, help="Page number (default: 1).")
    p_next.add_argument("--per-page", "--page-size", dest="per_page", type=int, default=10, help="Items per page (default: 10).")
    p_next.add_argument("--type", dest="issue_type", action="append", default=None, help="Filter by issue type.")
    p_next.add_argument("--priority", action="append", default=None, help="Filter by priority.")
    p_next.add_argument("--label", dest="labels", action="append", default=None, help="Filter by label(s).")
    p_next.add_argument("--milestone", default=None, help="Filter by milestone.")
    p_next.add_argument("--assignee", default=None, help="Filter by assignee.")
    p_next.add_argument("--search", default=None, help="Filter by search query.")
    p_next.add_argument("--avoid-scope-conflicts", action="store_true", help="Exclude ready issues whose file scopes overlap active in_progress issues.")
    p_next.set_defaults(_handler="next")

    p_claim = subparsers.add_parser(
        "claim",
        parents=[global_parent],
        help="Atomically claim an open unblocked issue (by number or --next).",
    )
    p_claim.add_argument("issue_number", nargs="?", default=None, help="Issue number to claim (or pass --next).")
    p_claim.add_argument("--next", dest="claim_next", action="store_true", help="Claim the top-ranked ready unblocked issue.")
    p_claim.add_argument("--force", action="store_true", help="Force claiming even when unresolved blockers or scope overlaps exist.")
    p_claim.add_argument("--ttl", default=None, help="Optional claim lease TTL (e.g. 30m, 2h, 1d).")
    p_claim.add_argument("--strict-scopes", action="store_true", help="Refuse claiming if file scopes overlap active in_progress issues (unless --force).")
    p_claim.add_argument("--avoid-scope-conflicts", action="store_true", help="When used with --next, skip ready issues whose scopes overlap active in_progress issues.")
    p_claim.add_argument("--type", dest="issue_type", action="append", default=None, help="Filter --next by issue type.")
    p_claim.add_argument("--priority", action="append", default=None, help="Filter --next by priority.")
    p_claim.add_argument("--label", dest="labels", action="append", default=None, help="Filter --next by label(s).")
    p_claim.add_argument("--milestone", default=None, help="Filter --next by milestone.")
    p_claim.set_defaults(_handler="claim")

    # Timed Claim Lease Heartbeat & Stale-Claim Recovery (#4)
    p_hb = subparsers.add_parser("heartbeat", parents=[global_parent], help="Renew timed claim lease heartbeat on an in_progress issue.")
    p_hb.add_argument("issue_number", help="Issue number.")
    p_hb.add_argument("--ttl", default="30m", help="New lease duration from now (default: 30m).")
    p_hb.set_defaults(_handler="heartbeat")

    p_reap = subparsers.add_parser("reap-stale", parents=[global_parent], help="Inspect or release expired timed claim leases.")
    p_reap.add_argument("--dry-run", action="store_true", help="Report stale claims without modifying issues.")
    p_reap.add_argument("--status", dest="reset_status", default="open", help="Status to reset reaped issues to (open|on_hold|blocked, default: open).")
    p_reap.set_defaults(_handler="reap_stale")

    # Singleton 'repo' Captain's Log (#28)
    p_repo = subparsers.add_parser("repo", parents=[global_parent], help="Show or ensure the ever-open singleton 'repo' issue (Repo Captain's Log).")
    p_repo.add_argument("--ensure", action="store_true", help="Create the singleton 'repo' issue idempotently if it does not yet exist.")
    p_repo.add_argument("--summary", default=None, help="Optional custom summary when creating with --ensure.")
    p_repo.add_argument("--description", default=None, help="Optional custom description when creating with --ensure.")
    p_repo.set_defaults(_handler="repo_issue")

    # File / Path Ownership Scopes (#5)
    p_scope = subparsers.add_parser("scope", parents=[global_parent], help="Manage declared file/path ownership globs & detect overlaps.")
    scope_sub = p_scope.add_subparsers(dest="scope_action", metavar="<list|set|add|remove|check>")
    p_sc_list = scope_sub.add_parser("list", parents=[global_parent], help="List declared file scopes and live overlaps for an issue.")
    p_sc_list.add_argument("issue_number", help="Issue number.")
    p_sc_list.set_defaults(_handler="scope_check")
    p_sc_check = scope_sub.add_parser("check", parents=[global_parent], help="Check overlap against active in_progress issues.")
    p_sc_check.add_argument("issue_number", nargs="?", default=None, help="Issue number (or pass --scope patterns).")
    p_sc_check.add_argument("--scope", dest="scopes", action="append", default=None, help="Glob pattern(s) to check.")
    p_sc_check.set_defaults(_handler="scope_check")
    for act in ("set", "add", "remove"):
        p_sc_act = scope_sub.add_parser(act, parents=[global_parent], help=f"{act.title()} file ownership glob(s) on an issue.")
        p_sc_act.add_argument("issue_number", help="Issue number.")
        p_sc_act.add_argument("patterns", nargs="+", help="File/path glob pattern(s) (e.g. src/auth/**).")
        p_sc_act.set_defaults(_handler=f"scope_{act}")
    p_scope.set_defaults(_handler="scope_help")

    # Human Approval / Review Gates (#6)
    p_rev = subparsers.add_parser("review", parents=[global_parent], help="Manage human approval / review gates on issues.")
    rev_sub = p_rev.add_subparsers(dest="review_action", metavar="<request|approve|changes-requested|status|list>")
    p_rev_req = rev_sub.add_parser("request", parents=[global_parent], help="Request review on an issue (moves to in_review unless --keep-status).")
    p_rev_req.add_argument("issue_number", help="Issue number.")
    p_rev_req.add_argument("--note", default="", help="Optional review request note.")
    p_rev_req.add_argument("--keep-status", action="store_true", help="Do not automatically transition status to in_review.")
    p_rev_req.set_defaults(_handler="review_request")
    p_rev_app = rev_sub.add_parser("approve", parents=[global_parent], help="Approve an issue's review gate.")
    p_rev_app.add_argument("issue_number", help="Issue number.")
    p_rev_app.add_argument("--note", default="", help="Optional approval note.")
    p_rev_app.set_defaults(_handler="review_approve")
    p_rev_chg = rev_sub.add_parser("changes-requested", parents=[global_parent], help="Mark changes requested on an issue's review gate.")
    p_rev_chg.add_argument("issue_number", help="Issue number.")
    p_rev_chg.add_argument("--note", default="", help="Feedback describing requested changes.")
    p_rev_chg.add_argument("--move-to-in-progress", action="store_true", help="Move issue back to in_progress.")
    p_rev_chg.set_defaults(_handler="review_changes_requested")
    p_rev_st = rev_sub.add_parser("status", parents=[global_parent], help="Show review state and review log for an issue.")
    p_rev_st.add_argument("issue_number", help="Issue number.")
    p_rev_st.set_defaults(_handler="review_status")
    p_rev_ls = rev_sub.add_parser("list", parents=[global_parent], help="List issues with active review states.")
    p_rev_ls.add_argument("--state", default=None, help="Filter by state (pending|approved|changes_requested).")
    p_rev_ls.set_defaults(_handler="review_list")
    p_rev.set_defaults(_handler="review_help")

    # Structured Verification Ledger (#7)
    p_ver = subparsers.add_parser("verify", parents=[global_parent], help="Record, run, and list structured proof-of-work verification runs.")
    ver_sub = p_ver.add_subparsers(dest="verify_action", metavar="<record|run|list>")
    p_ver_rec = ver_sub.add_parser("record", parents=[global_parent], help="Record a verification command result on an issue.")
    p_ver_rec.add_argument("issue_number", help="Issue number.")
    p_ver_rec.add_argument("--cmd", required=True, help="Verification command executed.")
    p_ver_rec.add_argument("--exit", dest="exit_code", type=int, required=True, help="Command exit code (0 = passed).")
    p_ver_rec.add_argument("--status", default=None, help="Override status (passed|failed|skipped).")
    p_ver_rec.add_argument("--passed", dest="passed_count", type=int, default=None, help="Passed test/check count.")
    p_ver_rec.add_argument("--failed", dest="failed_count", type=int, default=None, help="Failed test/check count.")
    p_ver_rec.add_argument("--skipped", dest="skipped_count", type=int, default=None, help="Skipped test/check count.")
    p_ver_rec.add_argument("--duration-ms", type=int, default=None, help="Run duration in milliseconds.")
    p_ver_rec.add_argument("--commit-sha", default=None, help="Optional git commit SHA verified.")
    p_ver_rec.add_argument("--excerpt", default="", help="Optional output excerpt.")
    p_ver_rec.add_argument("--allow-secrets", action="store_true", help="Allow high-confidence secrets in verification command/excerpt.")
    p_ver_rec.add_argument("--redact-secrets", action="store_true", help="Auto-redact detected secrets in verification command/excerpt.")
    p_ver_rec.set_defaults(_handler="verify_record")
    p_ver_run = ver_sub.add_parser("run", parents=[global_parent], help="Execute a shell command and record its exit code, duration, SHA & excerpt on an issue.")
    p_ver_run.add_argument("issue_number", help="Issue number.")
    p_ver_run.add_argument("--cmd", required=True, help="Command string to execute.")
    p_ver_run.add_argument("--timeout", type=float, default=300.0, help="Command timeout in seconds (default: 300).")
    p_ver_run.add_argument("--allow-secrets", action="store_true", help="Allow high-confidence secrets in captured output excerpt.")
    p_ver_run.add_argument("--redact-secrets", action="store_true", help="Auto-redact detected secrets in captured output excerpt.")
    p_ver_run.set_defaults(_handler="verify_run")
    p_ver_ls = ver_sub.add_parser("list", parents=[global_parent], help="List recorded verification runs on an issue.")
    p_ver_ls.add_argument("issue_number", help="Issue number.")
    p_ver_ls.set_defaults(_handler="verify_list")
    p_ver.set_defaults(_handler="verify_help")

    # Smart Duplicate & Related-Issue Detector (#12)
    p_sim = subparsers.add_parser("similar", parents=[global_parent], help="Find likely duplicate or related issues via FTS5 BM25 + token overlap.")
    p_sim.add_argument("query", help="Issue summary or search text to compare.")
    p_sim.add_argument("--limit", type=int, default=5, help="Maximum matches (default: 5).")
    p_sim.add_argument("--open-only", action="store_true", help="Exclude resolved/closed/canceled issues.")
    p_sim.add_argument("--exclude", dest="exclude_number", default=None, help="Exclude an existing issue number.")
    p_sim.set_defaults(_handler="similar")

    # Workspace Health Doctor (#13)
    p_doc = subparsers.add_parser("doctor", parents=[global_parent], help="Audit SQLite integrity, WAL, .gitignore, ledger, assets, stale claims, onboarding & Git hooks.")
    p_doc.add_argument("--repo", default=None, help="Host repository directory (default: CWD).")
    p_doc.add_argument("--fix", action="store_true", help="Automatically repair safe issues (checkpoint WAL, sync ledger, create .gitignore, reap stale claims, refresh onboarding).")
    p_doc.set_defaults(_handler="doctor")

    # Release Changelog Generator (#14)
    p_chg = subparsers.add_parser("changelog", parents=[global_parent], help="Generate grouped Markdown & JSON release changelog from iTrack issues and linked commits.")
    p_chg.add_argument("--since", default=None, help="Git tag/ref or ISO date lower bound.")
    p_chg.add_argument("--until", default=None, help="Git tag/ref or ISO date upper bound.")
    p_chg.add_argument("--milestone", default=None, help="Filter by milestone.")
    p_chg.add_argument("--release-tag", default=None, help="Filter by release tag.")
    p_chg.add_argument("--title", default=None, help="Custom changelog heading title.")
    p_chg.add_argument("--include-open", action="store_true", help="Include non-closed issues.")
    p_chg.add_argument("--repo", default=None, help="Git repo path for resolving tag timestamps.")
    p_chg.add_argument("--output", default=None, help="Optional output file path to write Markdown.")
    p_chg.set_defaults(_handler="changelog")

    # Reusable Issue Templates (#15)
    p_tpl = subparsers.add_parser("template", parents=[global_parent], help="Manage reusable project issue templates/blueprints.")
    tpl_sub = p_tpl.add_subparsers(dest="template_action", metavar="<list|show|create|delete|seed>")
    tpl_sub.add_parser("list", parents=[global_parent], help="List workspace issue templates.").set_defaults(_handler="template_list")
    p_tpl_show = tpl_sub.add_parser("show", parents=[global_parent], help="Show a template by name.")
    p_tpl_show.add_argument("name", help="Template name.")
    p_tpl_show.set_defaults(_handler="template_show")
    p_tpl_cr = tpl_sub.add_parser("create", parents=[global_parent], help="Create a reusable issue template.")
    p_tpl_cr.add_argument("--name", required=True, help="Template slug name.")
    p_tpl_cr.add_argument("--description", default="", help="Template description.")
    p_tpl_cr.add_argument("--type", dest="issue_type", default="task", help="Default issue type.")
    p_tpl_cr.add_argument("--priority", default="medium", help="Default priority.")
    p_tpl_cr.add_argument("--labels", default=None, help="Default labels CSV.")
    p_tpl_cr.add_argument("--summary-prefix", default="", help="Optional summary prefix (e.g. '[Bug] ').")
    p_tpl_cr.add_argument("--body", default="", help="Default description body template.")
    p_tpl_cr.add_argument("--checklist", action="append", default=None, help="Seed checklist item (repeatable).")
    p_tpl_cr.add_argument("--scope", dest="file_scopes", action="append", default=None, help="Default file scope glob (repeatable).")
    p_tpl_cr.set_defaults(_handler="template_create")
    p_tpl_del = tpl_sub.add_parser("delete", parents=[global_parent], help="Delete a template (requires --yes).")
    p_tpl_del.add_argument("name", help="Template name.")
    p_tpl_del.add_argument("--yes", "-y", action="store_true", help="Confirm deletion.")
    p_tpl_del.set_defaults(_handler="template_delete")
    tpl_sub.add_parser("seed", parents=[global_parent], help="Install the 4 built-in project templates idempotently.").set_defaults(_handler="template_seed")
    p_tpl.set_defaults(_handler="template_help")

    # Optional Remote Issue Bridge (#16)
    p_rem = subparsers.add_parser("remote", parents=[global_parent], help="Optional opt-in GitHub & GitLab issue mirror bridge.")
    rem_sub = p_rem.add_subparsers(dest="remote_action", metavar="<status|link|pull|push>")
    p_rem_st = rem_sub.add_parser("status", parents=[global_parent], help="List linked local <-> remote issues.")
    p_rem_st.add_argument("--provider", choices=list(VALID_REMOTE_PROVIDERS), default=None)
    p_rem_st.add_argument("--repo", default=None)
    p_rem_st.set_defaults(_handler="remote_status")
    p_rem_lk = rem_sub.add_parser("link", parents=[global_parent], help="Link a local issue to an existing GitHub/GitLab issue.")
    p_rem_lk.add_argument("issue_number", help="Local issue number.")
    p_rem_lk.add_argument("--provider", choices=list(VALID_REMOTE_PROVIDERS), required=True)
    p_rem_lk.add_argument("--repo", required=True, help="owner/repo or group/subgroup/repo.")
    p_rem_lk.add_argument("--remote-number", required=True, help="Remote issue number/IID.")
    p_rem_lk.add_argument("--url", default=None, help="Optional explicit remote URL.")
    p_rem_lk.set_defaults(_handler="remote_link")
    p_rem_pl = rem_sub.add_parser("pull", parents=[global_parent], help="Pull remote GitHub/GitLab issues into local iTrack idempotently.")
    p_rem_pl.add_argument("--provider", choices=list(VALID_REMOTE_PROVIDERS), required=True)
    p_rem_pl.add_argument("--repo", required=True)
    p_rem_pl.add_argument("--state", default="open", choices=["open", "closed", "all"])
    p_rem_pl.add_argument("--label", default=None)
    p_rem_pl.add_argument("--limit", type=int, default=20)
    p_rem_pl.add_argument("--token", default=None)
    p_rem_pl.add_argument("--api-base", default=None)
    p_rem_pl.add_argument("--dry-run", action="store_true")
    p_rem_pl.set_defaults(_handler="remote_pull")
    p_rem_ps = rem_sub.add_parser("push", parents=[global_parent], help="Push a local issue to GitHub/GitLab.")
    p_rem_ps.add_argument("issue_number", help="Local issue number.")
    p_rem_ps.add_argument("--provider", choices=list(VALID_REMOTE_PROVIDERS), required=True)
    p_rem_ps.add_argument("--repo", required=True)
    p_rem_ps.add_argument("--token", default=None)
    p_rem_ps.add_argument("--api-base", default=None)
    p_rem_ps.add_argument("--dry-run", action="store_true")
    p_rem_ps.set_defaults(_handler="remote_push")
    p_rem.set_defaults(_handler="remote_help")

    # Human-Diffable JSONL Ledger & Zero-Conflict Git Merge Driver (#1)
    p_led = subparsers.add_parser("ledger", parents=[global_parent], help="Manage human-diffable JSONL ledger (itrack-issues/ledger.jsonl).")
    led_sub = p_led.add_subparsers(dest="ledger_action", metavar="<status|sync|rebuild>")
    led_sub.add_parser("status", parents=[global_parent], help="Check ledger.jsonl sync status.").set_defaults(_handler="ledger_status")
    led_sub.add_parser("sync", parents=[global_parent], help="Write deterministic JSONL ledger snapshot.").set_defaults(_handler="ledger_sync")
    led_sub.add_parser("rebuild", parents=[global_parent], help="Rebuild SQLite tables from ledger.jsonl.").set_defaults(_handler="ledger_rebuild")
    p_led.set_defaults(_handler="ledger_help")

    p_md = subparsers.add_parser("merge-driver", parents=[global_parent], help="Configure or invoke zero-conflict 3-way Git merge driver for itrack.db & ledger.jsonl.")
    md_sub = p_md.add_subparsers(dest="md_action", metavar="<status|install|remove|run>")
    for act in ("status", "install", "remove"):
        p_md_act = md_sub.add_parser(act, parents=[global_parent], help=f"{act.title()} Git merge driver configuration.")
        p_md_act.add_argument("--repo", default=None, help="Git repository root (default: CWD).")
        p_md_act.set_defaults(_handler=f"merge_driver_{act}")
    p_md_run = md_sub.add_parser("run", parents=[global_parent], help="Run 3-way merge (%O %A %B), writing merged result to %A.")
    p_md_run.add_argument("base_file", help="Ancestor (%O) path.")
    p_md_run.add_argument("ours_file", help="Current branch (%A) path (overwritten with merged output).")
    p_md_run.add_argument("theirs_file", help="Incoming branch (%B) path.")
    p_md_run.set_defaults(_handler="merge_driver_run")
    p_md.set_defaults(_handler="merge_driver_help")

    # Content-Addressed Asset Dedup & Disk-Budget GC (#2)
    p_gc = subparsers.add_parser("gc", parents=[global_parent], help="Deduplicate assets by SHA-256, prune orphans, check disk budget, and VACUUM SQLite.")
    p_gc.add_argument("--dry-run", action="store_true", help="Inspect savings without modifying files or DB.")
    p_gc.add_argument("--no-dedupe", action="store_true", help="Skip SHA-256 asset deduplication.")
    p_gc.add_argument("--no-prune-orphans", action="store_true", help="Skip orphaned asset deletion.")
    p_gc.add_argument("--no-vacuum", action="store_true", help="Skip SQLite VACUUM.")
    p_gc.add_argument("--budget-mb", type=float, default=None, help="Optional disk budget threshold in MB.")
    p_gc.set_defaults(_handler="gc")

    # One-Command Drop-In Self-Upgrader (#3)
    p_upg = subparsers.add_parser("upgrade", parents=[global_parent], help="Check latest ddastoor/itrack release or apply a verified drop-in upgrade without touching itrack-issues/.")
    p_upg.add_argument("--check", action="store_true", help="Only check latest release version without modifying disk.")
    p_upg.add_argument("--repo", default="ddastoor/itrack", help="Release repository (default: ddastoor/itrack).")
    p_upg.add_argument("--zip", dest="zip_path", default=None, help="Apply upgrade from a local itrack-v*.zip archive.")
    p_upg.add_argument("--sha256", dest="expected_sha256", default=None, help="Expected SHA-256 hex digest for verification.")
    p_upg.add_argument("--target-dir", default=None, help="Target drop-in directory (default: ./itrack).")
    p_upg.add_argument("--host-repo", default=None, help="Host repository root for onboarding refresh (default: CWD).")
    p_upg.add_argument("--no-refresh-onboard", action="store_true", help="Skip refreshing Continuation Mode onboarding fences.")
    p_upg.add_argument("--force", action="store_true", help="Allow overwriting even if source-repo marker is present.")
    p_upg.set_defaults(_handler="upgrade")

    # Checklists: checklist & check
    p_cl = subparsers.add_parser("checklist", parents=[global_parent], help="Manage per-issue acceptance checklists.")
    cl_sub = p_cl.add_subparsers(dest="checklist_action", metavar="<list|add|check|uncheck|toggle|edit|remove>")

    p_cl_list = cl_sub.add_parser("list", parents=[global_parent], help="List checklist items for an issue.")
    p_cl_list.add_argument("issue_number", help="Issue number.")
    p_cl_list.set_defaults(_handler="checklist_list")

    p_cl_add = cl_sub.add_parser("add", parents=[global_parent], help="Add a checklist item to an issue.")
    p_cl_add.add_argument("issue_number", help="Issue number.")
    p_cl_add.add_argument("title", help="Checklist item text (single-line).")
    p_cl_add.add_argument("--checked", action="store_true", help="Create item already checked.")
    p_cl_add.set_defaults(_handler="checklist_add")

    p_cl_check = cl_sub.add_parser("check", parents=[global_parent], help="Mark a checklist item completed.")
    p_cl_check.add_argument("issue_number", help="Issue number.")
    p_cl_check.add_argument("item_id", help="Checklist item ID.")
    p_cl_check.set_defaults(_handler="checklist_check")

    p_cl_uncheck = cl_sub.add_parser("uncheck", parents=[global_parent], help="Mark a checklist item incomplete.")
    p_cl_uncheck.add_argument("issue_number", help="Issue number.")
    p_cl_uncheck.add_argument("item_id", help="Checklist item ID.")
    p_cl_uncheck.set_defaults(_handler="checklist_uncheck")

    p_cl_toggle = cl_sub.add_parser("toggle", parents=[global_parent], help="Toggle a checklist item.")
    p_cl_toggle.add_argument("issue_number", help="Issue number.")
    p_cl_toggle.add_argument("item_id", help="Checklist item ID.")
    p_cl_toggle.set_defaults(_handler="checklist_toggle")

    p_cl_edit = cl_sub.add_parser("edit", parents=[global_parent], help="Edit a checklist item.")
    p_cl_edit.add_argument("issue_number", help="Issue number.")
    p_cl_edit.add_argument("item_id", help="Checklist item ID.")
    p_cl_edit.add_argument("--title", default=None, help="Updated checklist item text.")
    p_cl_edit.add_argument("--checked", action="store_true", help="Mark checked.")
    p_cl_edit.add_argument("--unchecked", action="store_true", help="Mark unchecked.")
    p_cl_edit.add_argument("--position", type=int, default=None, help="New 1-based position.")
    p_cl_edit.set_defaults(_handler="checklist_edit")

    p_cl_rem = cl_sub.add_parser("remove", parents=[global_parent], help="Remove a checklist item.")
    p_cl_rem.add_argument("issue_number", help="Issue number.")
    p_cl_rem.add_argument("item_id", help="Checklist item ID.")
    p_cl_rem.add_argument("--yes", "-y", action="store_true", help="Optional confirmation flag.")
    p_cl_rem.set_defaults(_handler="checklist_remove")
    p_cl.set_defaults(_handler="checklist_help")

    p_check = subparsers.add_parser("check", parents=[global_parent], help="Check (or --uncheck) a checklist item.")
    p_check.add_argument("issue_number", help="Issue number.")
    p_check.add_argument("item_id", help="Checklist item ID.")
    p_check.add_argument("--uncheck", action="store_true", help="Uncheck instead of checking.")
    p_check.set_defaults(_handler="check_shorthand")

    # Sub-issues & Milestones
    p_sub = subparsers.add_parser("subissue", parents=[global_parent], help="Manage parent/sub-issue hierarchies.")
    sub_sub = p_sub.add_subparsers(dest="subissue_action", metavar="<list|add>")

    p_sub_list = sub_sub.add_parser("list", parents=[global_parent], help="List sub-issues and rollup progress for a parent issue.")
    p_sub_list.add_argument("issue_number", help="Parent issue number.")
    p_sub_list.set_defaults(_handler="subissue_list")

    p_sub_add = sub_sub.add_parser("add", parents=[global_parent], help="Create a new sub-issue under a parent issue.")
    p_sub_add.add_argument("parent_number", help="Parent issue number.")
    _add_issue_create_args(p_sub_add, include_type=True, include_parent=False)
    p_sub_add.set_defaults(_handler="subissue_add")
    p_sub.set_defaults(_handler="subissue_help")

    p_ms = subparsers.add_parser("milestone", parents=[global_parent], help="Inspect milestone rollups.")
    ms_sub = p_ms.add_subparsers(dest="milestone_action", metavar="<list>")
    p_ms_list = ms_sub.add_parser("list", parents=[global_parent], help="List milestone progress rollups.")
    p_ms_list.add_argument("--include-archived", action="store_true", help="Include archived issues in rollups.")
    p_ms_list.set_defaults(_handler="milestone_list")
    p_ms.set_defaults(_handler="milestone_help")

    # Board & Dependency Graph
    p_board = subparsers.add_parser("board", parents=[global_parent], help="Display Kanban board grouped by status and optional swimlanes.")
    p_board.add_argument("--group-by", default=None, help="Swimlane grouping (priority|milestone|assignee).")
    _add_list_filter_args(p_board)
    p_board.add_argument("--search", default=None, help="Full-text search query.")
    p_board.set_defaults(_handler="board")

    p_graph = subparsers.add_parser("graph", parents=[global_parent], help="Inspect upstream and downstream dependency DAG for an issue.")
    p_graph.add_argument("issue_number", help="Root issue number.")
    p_graph.set_defaults(_handler="graph")

    # Saved Views (`view list|create|edit|show|run|delete`, while also preserving `view <issue_number>`)
    p_view = subparsers.add_parser(
        "view",
        parents=[global_parent],
        usage="itrack.py view {<list|create|edit|show|run|delete> | <issue_number>} [options]",
        description="Manage saved views (list|create|edit|show|run|delete) or show an issue by issue_number (e.g. `itrack.py view #1`).",
        help="Manage saved views or inspect an issue by issue_number.",
    )
    view_sub = p_view.add_subparsers(dest="view_action", metavar="<list|create|edit|show|run|delete>")

    p_view_list = view_sub.add_parser("list", parents=[global_parent], help="List saved views.")
    p_view_list.set_defaults(_handler="view_list")

    p_view_create = view_sub.add_parser("create", parents=[global_parent], help="Create a saved view preset.")
    p_view_create.add_argument("name", help="Unique saved view name.")
    p_view_create.add_argument("--description", default="", help="Optional view description.")
    p_view_create.add_argument("--view-mode", default="table", help="Display mode (table|board, default: table).")
    p_view_create.add_argument("--group-by", default=None, help="Board swimlane grouping (priority|milestone|assignee).")
    _add_list_filter_args(p_view_create)
    p_view_create.add_argument("--search", default=None, help="Saved search query.")
    p_view_create.set_defaults(_handler="view_create")

    p_view_edit = view_sub.add_parser("edit", parents=[global_parent], help="Edit an existing saved view preset.")
    p_view_edit.add_argument("view_ref", help="Saved view name or numeric ID.")
    p_view_edit.add_argument("--name", default=None, help="New unique saved view name.")
    p_view_edit.add_argument("--description", default=None, help="Updated view description.")
    p_view_edit.add_argument("--view-mode", default=None, help="Updated display mode (table|board).")
    p_view_edit.add_argument("--group-by", default=None, help="Updated board swimlane grouping (priority|milestone|assignee).")
    p_view_edit.add_argument("--clear-group-by", action="store_true", help="Clear board swimlane grouping.")
    p_view_edit.add_argument("--clear-filters", action="store_true", help="Clear all saved filters.")
    p_view_edit.add_argument("--status", action="append", default=None, help="Replace saved status filter.")
    p_view_edit.add_argument("--priority", action="append", default=None, help="Replace saved priority filter.")
    p_view_edit.add_argument("--type", dest="issue_type", action="append", default=None, help="Replace saved issue type filter.")
    p_view_edit.add_argument("--label", dest="labels", action="append", default=None, help="Replace saved label filter.")
    p_view_edit.add_argument("--assignee", default=None, help="Replace saved assignee filter.")
    p_view_edit.add_argument("--reporter", default=None, help="Replace saved reporter filter.")
    p_view_edit.add_argument("--milestone", default=None, help="Replace saved milestone filter.")
    p_view_edit.add_argument("--created-from", default=None, help="Replace created-at lower bound.")
    p_view_edit.add_argument("--created-to", default=None, help="Replace created-at upper bound.")
    p_view_edit.add_argument("--updated-from", default=None, help="Replace updated-at lower bound.")
    p_view_edit.add_argument("--updated-to", default=None, help="Replace updated-at upper bound.")
    p_view_edit.add_argument("--search", default=None, help="Replace saved search query.")
    p_view_edit.add_argument("--parent", dest="parent_number", default=None, help="Replace saved parent issue filter.")
    p_view_edit.add_argument("--include-archived", action="store_true", help="Include archived issues in saved filters.")
    p_view_edit.add_argument("--archived-only", action="store_true", help="Show archived issues only in saved filters.")
    p_view_edit.add_argument("--ready", dest="ready_only", action="store_true", help="Filter to ready unblocked open issues.")
    p_view_edit.add_argument("--sort-by", default=None, help="Updated sort field (number|created_at|updated_at|priority|status|summary).")
    p_view_edit.add_argument("--sort-order", default=None, help="Updated sort order (asc|desc).")
    p_view_edit.set_defaults(_handler="view_edit")

    p_view_show = view_sub.add_parser("show", parents=[global_parent], help="Show saved view definition.")
    p_view_show.add_argument("view_ref", help="Saved view name or numeric ID.")
    p_view_show.set_defaults(_handler="view_show")

    p_view_run = view_sub.add_parser("run", parents=[global_parent], help="Execute a saved view preset.")
    p_view_run.add_argument("view_ref", help="Saved view name or numeric ID.")
    p_view_run.add_argument("--page", type=int, default=1, help="Page number for table view (default: 1).")
    p_view_run.add_argument("--per-page", "--page-size", dest="per_page", type=int, default=10, help="Items per page (default: 10).")
    p_view_run.set_defaults(_handler="view_run")

    p_view_del = view_sub.add_parser("delete", parents=[global_parent], help="Delete a saved view (requires --yes).")
    p_view_del.add_argument("view_ref", help="Saved view name or numeric ID.")
    p_view_del.add_argument("--yes", "-y", action="store_true", help="Confirm saved view deletion.")
    p_view_del.set_defaults(_handler="view_delete")
    p_view.set_defaults(_handler="view_help")

    # Workspace Pulse & Cycle-Time Analytics
    p_stats = subparsers.add_parser("stats", parents=[global_parent], help="Show workspace pulse, cycle-time, milestone, and actor analytics.")
    p_stats.add_argument("--milestone", default=None, help="Filter analytics to a milestone.")
    p_stats.add_argument("--include-archived", action="store_true", help="Include archived issues.")
    p_stats.set_defaults(_handler="stats")

    # Git Traceability & Hooks
    p_git_sync = subparsers.add_parser("git-sync", parents=[global_parent], help="Scan local git commits for Refs/Fixes/Closes #N references.")
    p_git_sync.add_argument("--repo", default=None, help="Path to git repository (default: current directory).")
    p_git_sync.add_argument("--since", default=None, help="Commit range, ref, or date filter.")
    p_git_sync.add_argument("--limit", type=int, default=100, help="Max commits to scan (default: 100).")
    p_git_sync.set_defaults(_handler="git_sync")

    p_git_hook = subparsers.add_parser("git-hook", parents=[global_parent], help="Manage non-destructive post-commit (git-sync) and pre-commit (WAL+ledger+secrets) hooks.")
    gh_sub = p_git_hook.add_subparsers(dest="git_hook_action", metavar="<install|status|remove>")
    for act in ("install", "status", "remove"):
        p_gh_act = gh_sub.add_parser(act, parents=[global_parent], help=f"{act.title()} iTrack post-commit and pre-commit hooks.")
        p_gh_act.add_argument("--repo", default=None, help="Path to git repository (default: current directory).")
        if act == "install":
            p_gh_act.add_argument(
                "--no-pre-commit",
                action="store_true",
                help="Skip installing the fenced pre-commit WAL/ledger/secrets guard hook (post-commit only).",
            )
        p_gh_act.set_defaults(_handler=f"git_hook_{act}")
    p_git_hook.set_defaults(_handler="git_hook_help")

    # v2.2.0: Pre-commit WAL + Ledger + Secrets Guard
    p_pcc = subparsers.add_parser(
        "pre-commit-check",
        parents=[global_parent],
        help="Run pre-commit WAL checkpoint, ledger.jsonl sync, integrity check, and secret leak scan.",
    )
    p_pcc.add_argument("--repo", default=None, help="Path to git repository (default: current directory).")
    p_pcc.add_argument("--stage-ledger", action="store_true", help="Auto-stage itrack-issues/ledger.jsonl when data dir changes are staged.")
    p_pcc.add_argument("--no-secrets-check", action="store_true", help="Skip scanning workspace for leaked secrets.")
    p_pcc.set_defaults(_handler="pre_commit_check")

    # v2.2.0: "Needs My Attention" Inbox
    p_inbox = subparsers.add_parser(
        "inbox",
        parents=[global_parent],
        help="Show prioritized 'Needs My Attention' feed: pending reviews, failed verifications, stale claims, @mentions & blocked issues.",
    )
    p_inbox.add_argument("--for", dest="inbox_actor", default=None, help="Filter @mentions and actor focus to this handle (defaults to --actor).")
    p_inbox.add_argument("--limit", type=int, default=50, help="Maximum prioritized items to return (default: 50).")
    p_inbox.set_defaults(_handler="inbox")

    # v2.2.0: Secret / Credential Leak Guard Scanner
    p_sec = subparsers.add_parser("secrets", parents=[global_parent], help="Scan workspace issues, comments, and verifications for leaked credentials/secrets.")
    sec_sub = p_sec.add_subparsers(dest="secrets_action", metavar="<scan>")
    sec_sub.add_parser("scan", parents=[global_parent], help="Scan the workspace for high-confidence leaked secrets.").set_defaults(_handler="secrets_scan")
    p_sec.set_defaults(_handler="secrets_help")

    # v2.2.0: Rolling Auto-Backups & Restore
    p_bak = subparsers.add_parser("backup", parents=[global_parent], help="Manage rolling SQLite Online Backups in gitignored itrack-issues/.backups/.")
    bak_sub = p_bak.add_subparsers(dest="backup_action", metavar="<create|list|restore|prune>")
    p_bak_cr = bak_sub.add_parser("create", parents=[global_parent], help="Create a consistent SQLite online backup snapshot.")
    p_bak_cr.add_argument("--reason", default="manual", help="Short backup reason tag (default: manual).")
    p_bak_cr.add_argument("--keep", type=int, default=DEFAULT_BACKUP_KEEP, help=f"Retention count for rolling backups (default: {DEFAULT_BACKUP_KEEP}).")
    p_bak_cr.set_defaults(_handler="backup_create")
    bak_sub.add_parser("list", parents=[global_parent], help="List available local backups (newest first).").set_defaults(_handler="backup_list")
    p_bak_res = bak_sub.add_parser("restore", parents=[global_parent], help="Restore SQLite database from a backup ID/filename (or 'latest').")
    p_bak_res.add_argument("backup_ref", nargs="?", default="latest", help="Backup ID, filename, or 'latest' (default: latest).")
    p_bak_res.set_defaults(_handler="backup_restore")
    p_bak_pr = bak_sub.add_parser("prune", parents=[global_parent], help="Prune oldest local backups beyond --keep.")
    p_bak_pr.add_argument("--keep", type=int, default=DEFAULT_BACKUP_KEEP, help=f"Backups to retain (default: {DEFAULT_BACKUP_KEEP}).")
    p_bak_pr.set_defaults(_handler="backup_prune")
    p_bak.set_defaults(_handler="backup_help")

    # v2.2.0: Machine-Local Event Hooks / Notifications (gitignored local-hooks.json)
    p_hk = subparsers.add_parser("hook", parents=[global_parent], help="Manage machine-local event hooks in gitignored itrack-issues/local-hooks.json.")
    hk_sub = p_hk.add_subparsers(dest="hook_action_cmd", metavar="<list|add|remove|test>")
    hk_sub.add_parser("list", parents=[global_parent], help="List configured local event hooks.").set_defaults(_handler="hook_list")
    p_hk_add = hk_sub.add_parser("add", parents=[global_parent], help="Add a local event hook (desktop_notify|log_file|command).")
    p_hk_add.add_argument("--name", required=True, help="Hook display name.")
    p_hk_add.add_argument("--events", required=True, help="Comma-separated event types (or '*'), e.g. review_requested,verification_failed,issue_blocked.")
    p_hk_add.add_argument("--action", dest="hook_action_type", required=True, help=f"Hook action ({'|'.join(VALID_HOOK_ACTIONS)}).")
    p_hk_add.add_argument("--target", default="", help="Log file path (for log_file) or local command argv (for command).")
    p_hk_add.set_defaults(_handler="hook_add")
    p_hk_rem = hk_sub.add_parser("remove", parents=[global_parent], help="Remove a local event hook by ID or name.")
    p_hk_rem.add_argument("hook_ref", help="Hook ID or name.")
    p_hk_rem.set_defaults(_handler="hook_remove")
    p_hk_tst = hk_sub.add_parser("test", parents=[global_parent], help="Test-fire a configured local event hook with a synthetic event.")
    p_hk_tst.add_argument("hook_ref", help="Hook ID or name.")
    p_hk_tst.add_argument("--dry-run", action="store_true", help="Validate hook without executing action.")
    p_hk_tst.set_defaults(_handler="hook_test")
    p_hk.set_defaults(_handler="hook_help")

    p_commit = subparsers.add_parser("commit", parents=[global_parent], help="Manage git commit links on issues.")
    cm_sub = p_commit.add_subparsers(dest="commit_action", metavar="<list|link|unlink>")

    p_cm_list = cm_sub.add_parser("list", parents=[global_parent], help="List commits linked to an issue.")
    p_cm_list.add_argument("issue_number", help="Issue number.")
    p_cm_list.set_defaults(_handler="commit_list")

    p_cm_link = cm_sub.add_parser("link", parents=[global_parent], help="Manually link a commit SHA to an issue.")
    p_cm_link.add_argument("issue_number", help="Issue number.")
    p_cm_link.add_argument("sha", help="Git commit SHA (7-64 hex chars).")
    p_cm_link.add_argument("--repo", default=None, help="Optional git repository path to inspect commit metadata.")
    p_cm_link.add_argument("--subject", default=None, help="Commit subject summary.")
    p_cm_link.add_argument("--branch", default=None, help="Branch name.")
    p_cm_link.add_argument("--author", default=None, help="Commit author.")
    p_cm_link.add_argument("--kind", default="refs", help="Link kind (refs|fixes|closes, default: refs).")
    p_cm_link.set_defaults(_handler="commit_link")

    p_cm_unlink = cm_sub.add_parser("unlink", parents=[global_parent], help="Unlink a commit from an issue.")
    p_cm_unlink.add_argument("issue_number", help="Issue number.")
    p_cm_unlink.add_argument("commit_ref", help="Commit link ID or SHA.")
    p_cm_unlink.set_defaults(_handler="commit_unlink")
    p_commit.set_defaults(_handler="commit_help")

    # Events & MCP Server
    p_events = subparsers.add_parser("events", parents=[global_parent], help="Poll or stream workspace change events.")
    p_events.add_argument("--since-id", type=int, default=0, help="Return events after this event ID (default: 0).")
    p_events.add_argument("--limit", type=int, default=100, help="Max events per query (default: 100).")
    p_events.add_argument("--follow", action="store_true", help="Stream new events continuously until timeout or interrupt.")
    p_events.add_argument("--poll-interval", type=float, default=0.5, help="Follow poll interval in seconds (default: 0.5).")
    p_events.add_argument("--timeout", type=float, default=None, help="Optional follow duration timeout in seconds.")
    p_events.set_defaults(_handler="events")

    p_mcp = subparsers.add_parser(
        "mcp",
        parents=[global_parent],
        help="Start zero-dependency stdio JSON-RPC 2.0 MCP server (or inspect --manifest / emit --config).",
    )
    p_mcp.add_argument("--manifest", action="store_true", help="Print MCP tool manifest and exit.")
    p_mcp.add_argument(
        "--config",
        action="store_true",
        help="Emit ready-to-drop .mcp.json, .vscode/mcp.json, Claude Code, and Codex CLI MCP client configs and exit.",
    )
    p_mcp.add_argument(
        "--script-path",
        default="itrack/itrack.py",
        help="Relative or absolute path to itrack.py used inside generated --config snippets (default: itrack/itrack.py).",
    )
    p_mcp.set_defaults(_handler="mcp")

    p_tui = subparsers.add_parser(
        "tui",
        parents=[global_parent],
        help="Launch zero-dependency stdlib curses Terminal UI (or render a non-interactive --snapshot).",
    )
    p_tui.add_argument(
        "--view",
        default=DEFAULT_TUI_VIEW,
        choices=list(VALID_TUI_VIEWS),
        help="Initial TUI view (resume|issues|board|detail|comments|ops, default: resume).",
    )
    p_tui.add_argument("--issue", default=None, help="Optional issue number to open directly in Detail view.")
    p_tui.add_argument(
        "--snapshot",
        action="store_true",
        help="Render a single non-interactive screen snapshot (safe for pipes, CI, and AI agents) instead of launching curses.",
    )
    p_tui.add_argument("--width", type=int, default=120, help="Snapshot width in columns (40-400, default: 120).")
    p_tui.add_argument("--height", type=int, default=36, help="Snapshot height in rows (12-200, default: 36).")
    p_tui.add_argument("--repo", default=None, help="Host repository path for Ops/Git/Onboarding inspection (default: current directory).")
    p_tui.set_defaults(_handler="tui")

    # Workspace-wide Resume / Sync-Point Scanner
    p_resume = subparsers.add_parser(
        "resume",
        parents=[global_parent],
        help="Scan all active/interrupted issues and surface their latest [SYNC-POINT] resume instructions.",
    )
    p_resume.add_argument("--all", dest="include_closed", action="store_true", help="Also include resolved/closed/canceled issues that have [SYNC-POINT] comments.")
    p_resume.add_argument("--include-closed", dest="include_closed", action="store_true", help="Alias for --all.")
    p_resume.add_argument("--include-archived", action="store_true", help="Include archived issues.")
    p_resume.add_argument("--status", action="append", default=None, help="Filter to specific status(es) (repeatable or CSV).")
    p_resume.add_argument("--limit", type=int, default=50, help="Maximum issues to return (default: 50).")
    p_resume.add_argument(
        "--display",
        default=DEFAULT_DISPLAY_MODE,
        help="Caller display surface mode (auto|cli|markdown|ide, default: auto).",
    )
    p_resume.add_argument("--open-images", action="store_true", help="Open embedded images from surfaced sync-point comments.")
    p_resume.set_defaults(_handler="resume")

    # Two-Mode Bootstrap / Continuation Repo Onboarding
    p_onboard = subparsers.add_parser(
        "onboard",
        parents=[global_parent],
        help="Inspect or install non-destructive Continuation Mode instructions (AGENTS.md, CLAUDE.md, .github/copilot-instructions.md, GEMINI.md) in a host repository.",
    )
    onboard_sub = p_onboard.add_subparsers(dest="onboard_action", metavar="<status|install|remove>")
    for act in ("status", "install", "remove"):
        p_ob_act = onboard_sub.add_parser(
            act,
            parents=[global_parent],
            help=f"{act.title()} host-repository Continuation Mode onboarding instructions.",
        )
        p_ob_act.add_argument("--repo", default=None, help="Target host repository directory (default: current directory).")
        p_ob_act.add_argument("--files", default=None, help="Comma-separated repo-relative instruction files (default: AGENTS.md,CLAUDE.md,.github/copilot-instructions.md,GEMINI.md).")
        if act == "install":
            p_ob_act.add_argument("--force", action="store_true", help="Allow installing even inside the upstream iTrack source repository.")
        p_ob_act.set_defaults(_handler=f"onboard_{act}")
    p_onboard.set_defaults(_handler="onboard_help")

    # Asset Inspection & Opening
    p_asset = subparsers.add_parser("asset", parents=[global_parent], help="Inspect or open stored image/file assets.")
    asset_sub = p_asset.add_subparsers(dest="asset_action", metavar="<open|meta>")
    p_asset_open = asset_sub.add_parser("open", parents=[global_parent], help="Open an embedded image/asset in the OS viewer or browser.")
    p_asset_open.add_argument("asset_id", help="Asset ID (e.g. abc123.png) or /api/assets/<ID> URL.")
    p_asset_open.add_argument("--no-launch", action="store_true", help="Resolve and print local/HTTP URLs without launching the OS viewer.")
    p_asset_open.set_defaults(_handler="asset_open")

    p_asset_meta = asset_sub.add_parser("meta", parents=[global_parent], help="Show metadata and local/file/HTTP URLs for a stored asset.")
    p_asset_meta.add_argument("asset_id", help="Asset ID (e.g. abc123.png) or /api/assets/<ID> URL.")
    p_asset_meta.set_defaults(_handler="asset_meta")
    p_asset.set_defaults(_handler="asset_help")

    return parser


def _resolve_editor_command(editor_cmd: str | None) -> list[str]:
    """Resolve external editor command for opt-in human `--editor` rich-text composition."""
    raw = (
        (editor_cmd or "").strip()
        or os.environ.get("ITRACK_EDITOR", "").strip()
        or os.environ.get("VISUAL", "").strip()
        or os.environ.get("EDITOR", "").strip()
    )
    if not raw:
        fallbacks = ("notepad",) if os.name == "nt" else ("nano", "vi")
        for cand in fallbacks:
            found = shutil.which(cand)
            if found:
                raw = found
                break
    if not raw:
        raise ValidationError(
            "No text editor configured. Set ITRACK_EDITOR, VISUAL, or EDITOR, or pass --editor-cmd <CMD>."
        )
    try:
        parts = shlex.split(raw, posix=(os.name != "nt"))
    except ValueError as exc:
        raise ValidationError(f"Invalid editor command '{raw}': {exc}") from exc
    if not parts:
        raise ValidationError("Editor command cannot be empty.")
    return parts


def _read_from_external_editor(
    initial_text: str,
    label: str,
    *,
    editor_cmd: str | None = None,
) -> str:
    """Open a temporary Markdown file in the user's editor and return the edited UTF-8 contents."""
    cmd = _resolve_editor_command(editor_cmd)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            prefix="itrack_edit_",
            suffix=".md",
            delete=False,
        ) as tf:
            tf.write(initial_text)
            tmp_path = Path(tf.name)
        proc = subprocess.run([*cmd, str(tmp_path)], check=False)
        if proc.returncode != 0:
            raise ValidationError(
                f"External editor exited with non-zero status {proc.returncode}; aborted {label} edit."
            )
        return tmp_path.read_text(encoding="utf-8")
    except ValidationError:
        raise
    except FileNotFoundError as exc:
        raise ValidationError(f"External editor executable not found: {cmd[0]}") from exc
    except UnicodeDecodeError as exc:
        raise ValidationError(f"Edited {label} file is not valid UTF-8.") from exc
    except OSError as exc:
        raise ValidationError(f"Failed to launch external editor for {label}: {exc}") from exc
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def _read_text_source(
    inline_text: str | None,
    file_path: str | None,
    from_stdin: bool,
    label: str,
    *,
    use_editor: bool = False,
    editor_cmd: str | None = None,
    editor_initial: str = "",
) -> str | None:
    provided = sum(
        bool(x) for x in (inline_text is not None, file_path is not None, from_stdin, use_editor)
    )
    if provided > 1:
        raise ValidationError(f"Specify only one {label} source (inline, file, stdin, or --editor).")
    if use_editor:
        return _read_from_external_editor(editor_initial, label, editor_cmd=editor_cmd)
    if file_path is not None:
        p = Path(file_path)
        try:
            if p.is_dir():
                raise ValidationError(f"{label.capitalize()} path is a directory, expected a file: {file_path}")
            if not p.is_file():
                raise ValidationError(f"{label.capitalize()} file not found: {file_path}")
            return p.read_text(encoding="utf-8")
        except ValidationError:
            raise
        except UnicodeDecodeError as exc:
            raise ValidationError(f"{label.capitalize()} file is not valid UTF-8: {file_path}") from exc
        except OSError as exc:
            raise ValidationError(f"Failed to read {label} file '{file_path}': {exc}") from exc
    if from_stdin:
        try:
            return sys.stdin.read()
        except UnicodeDecodeError as exc:
            raise ValidationError(f"{label.capitalize()} stdin input is not valid UTF-8.") from exc
        except OSError as exc:
            raise ValidationError(f"Failed to read {label} from stdin: {exc}") from exc
    return inline_text


def _validate_readable_files(file_paths: Sequence[str] | None, label: str = "Attachment") -> list[tuple[Path, bytes]]:
    loaded: list[tuple[Path, bytes]] = []
    for path_str in file_paths or []:
        p = Path(path_str)
        try:
            if p.is_dir():
                raise ValidationError(f"{label} path is a directory, expected a file: {path_str}")
            if not p.is_file():
                raise ValidationError(f"{label} file not found: {path_str}")
            data = p.read_bytes()
        except ValidationError:
            raise
        except OSError as exc:
            raise ValidationError(f"Failed to read {label.lower()} file '{path_str}': {exc}") from exc
        if not data:
            raise ValidationError(f"{label} file cannot be empty: {path_str}")
        loaded.append((p, data))
    return loaded


def _attach_files_to_issue(
    store: IssueStore,
    issue_number: int,
    file_paths: Sequence[str] | None,
    *,
    comment_id: int | None = None,
    actor: str | None = None,
    preloaded: Sequence[tuple[Path, bytes]] | None = None,
    allow_secrets: bool = False,
    redact_secrets: bool = False,
) -> list[dict[str, Any]]:
    items = list(preloaded) if preloaded is not None else _validate_readable_files(file_paths, label="Attachment")
    attached: list[dict[str, Any]] = []
    for p, data in items:
        attached.append(
            store.add_attachment(
                issue_number,
                data,
                p.name,
                comment_id=comment_id,
                actor=actor,
                allow_secrets=allow_secrets,
                redact_secrets=redact_secrets,
            )
        )
    return attached


def _build_embedded_images_html(
    store: IssueStore,
    image_files: Sequence[str] | None,
    image_urls: Sequence[str] | None,
    image_alts: Sequence[str] | None,
    *,
    uploaded_asset_ids: list[str] | None = None,
) -> str:
    alts = list(image_alts or [])
    alt_idx = 0
    snippets: list[str] = []

    preloaded_images = _validate_readable_files(image_files, label="Image")
    total_imgs = len(preloaded_images) + len(image_urls or [])
    if len(alts) > total_imgs:
        raise ValidationError("--image-alt count cannot exceed total --image and --image-url arguments.")
    local_uploaded: list[str] = []
    try:
        for p, data in preloaded_images:
            alt_text = alts[alt_idx] if alt_idx < len(alts) else p.name
            alt_idx += 1
            saved = store.save_asset(data, filename=p.name, alt=alt_text)
            local_uploaded.append(saved["asset_id"])
            if uploaded_asset_ids is not None:
                uploaded_asset_ids.append(saved["asset_id"])
            snippets.append(
                f'<p><img src="{html.escape(saved["url"], quote=True)}" '
                f'alt="{html.escape(alt_text, quote=True)}" '
                f'data-asset-id="{html.escape(saved["asset_id"], quote=True)}" /></p>'
            )

        for url_str in image_urls or []:
            alt_text = alts[alt_idx] if alt_idx < len(alts) else ""
            alt_idx += 1
            snippets.append(
                f'<p><img src="{html.escape(url_str, quote=True)}" alt="{html.escape(alt_text, quote=True)}" /></p>'
            )
    except Exception:
        store.delete_orphan_assets(local_uploaded)
        raise

    return "\n".join(snippets)


def _combine_rich_text_and_images(base_text: str | None, images_html: str) -> str | None:
    if base_text is None and not images_html:
        return None
    if base_text is None:
        return images_html
    if not images_html:
        return base_text
    if base_text.strip() == "":
        return images_html
    return f"{base_text}\n\n{images_html}"


def _parse_link_specs(raw_links: Sequence[str] | None) -> list[dict[str, Any]]:
    rels: list[dict[str, Any]] = []
    for spec in raw_links or []:
        if ":" not in spec:
            raise ValidationError(f"Invalid --link '{spec}': expected <REL_TYPE>:<TARGET_NUM>.")
        rt, target = spec.split(":", 1)
        rels.append({"relation_type": rt.strip(), "target_number": parse_issue_number(target)})
    return rels


def _print_json(data: Any) -> None:
    sys.stdout.write(json.dumps(data, indent=2) + "\n")


def _format_comment_traceability_line(cmt: dict[str, Any]) -> str | None:
    parts: list[str] = []
    tags = cmt.get("tags") or []
    if tags:
        parts.append(f"tags:[{', '.join(str(t) for t in tags)}]")
    if cmt.get("commit_sha"):
        sha_s = str(cmt["commit_sha"])
        br = f" ({cmt['git_branch']})" if cmt.get("git_branch") else ""
        parts.append(f"commit:{sha_s}{br}")
    if cmt.get("release_tag") or cmt.get("release_status"):
        rel_bits = [b for b in (cmt.get("release_tag"), f"[{cmt['release_status']}]" if cmt.get("release_status") else None) if b]
        parts.append(f"release:{' '.join(rel_bits)}")
    if cmt.get("commit_url"):
        parts.append(f"commit_url:{cmt['commit_url']}")
    if cmt.get("release_url"):
        parts.append(f"release_url:{cmt['release_url']}")
    return f"Traceability: {' | '.join(parts)}" if parts else None


def _resolve_cli_comment_traceability(args: argparse.Namespace, *, partial: bool = False) -> tuple[dict[str, Any], bool]:
    keys = ("commit_sha", "git_branch", "release_tag", "release_status", "commit_url", "release_url")
    auto_git = bool(getattr(args, "auto_git", False))
    repo_path = getattr(args, "git_repo", None)
    raw_vals = {k: getattr(args, k, None) for k in keys}
    has_any = auto_git or any(v is not None for v in raw_vals.values())
    if partial and not has_any:
        return {k: _STORE_UNSET for k in keys}, False
    resolved = resolve_comment_traceability_with_git(
        commit_sha=raw_vals["commit_sha"],
        git_branch=raw_vals["git_branch"],
        release_tag=raw_vals["release_tag"],
        release_status=raw_vals["release_status"],
        commit_url=raw_vals["commit_url"],
        release_url=raw_vals["release_url"],
        auto_git=auto_git,
        repo_path=repo_path,
    )
    if not partial:
        return resolved, has_any
    out: dict[str, Any] = {}
    for k in keys:
        if raw_vals[k] is not None or (auto_git and resolved[k] is not None) or (
            k in ("commit_url", "release_url") and resolved[k] is not None
        ):
            out[k] = resolved[k]
        else:
            out[k] = _STORE_UNSET
    return out, has_any


def _resolve_display_context(raw_display: str | None) -> tuple[str, bool, dict[str, Any]]:
    mode_in = validate_enum(raw_display or DEFAULT_DISPLAY_MODE, VALID_DISPLAY_MODES, "display")
    surface = detect_caller_surface()
    if mode_in == "auto":
        effective = str(surface["recommended_display"])
        osc8 = bool(surface["osc8_supported"]) and effective == "cli"
    else:
        effective = mode_in
        osc8 = bool(surface["osc8_supported"]) and effective == "cli"
    return effective, osc8, surface


def _get_live_server_url(data_dir: str | Path | None) -> str | None:
    try:
        paths = get_server_paths(data_dir)
        if not paths.meta_file.is_file():
            return None
        st = get_server_status(data_dir)
        if st.get("running") and st.get("url"):
            return str(st["url"]).rstrip("/")
    except Exception:
        return None
    return None


def _collect_media_targets(payload: Any) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    seen: set[str] = set()

    def _walk(obj: Any) -> None:
        if isinstance(obj, list):
            for it in obj:
                _walk(it)
            return
        if not isinstance(obj, dict):
            return
        if "file_url" in obj and ("src" in obj or "asset_id" in obj):
            f_url = str(obj.get("file_url") or "").strip()
            h_url = str(obj.get("http_url") or "").strip()
            target = f_url or h_url
            if target and target not in seen:
                seen.add(target)
                found.append(
                    {
                        "asset_id": str(obj.get("asset_id") or ""),
                        "alt": str(obj.get("alt") or obj.get("filename") or obj.get("original_filename") or ""),
                        "url": target,
                        "local_path": str(obj.get("local_path") or ""),
                    }
                )
        for key in ("description_images", "images", "comments", "items", "issue", "latest_sync_point"):
            if key in obj:
                _walk(obj[key])

    _walk(payload)
    return found


def _open_media_url(url: str, *, no_launch: bool = False) -> bool:
    if no_launch or os.environ.get("ITRACK_NO_BROWSER", "").strip() in ("1", "true", "yes"):
        return False
    try:
        return bool(webbrowser.open(url))
    except Exception:
        return False


def _maybe_open_images(payload: Any, *, open_images: bool, no_launch: bool = False) -> list[dict[str, Any]]:
    if not open_images:
        return []
    targets = _collect_media_targets(payload)
    opened: list[dict[str, Any]] = []
    for t in targets:
        launched = _open_media_url(t["url"], no_launch=no_launch)
        opened.append({**t, "launched": launched})
    return opened


def _format_comment_markdown_card(c: dict[str, Any], *, include_issue_header: bool = False) -> str:
    c_uid = c.get("display_id") or f"C-{c['id']}"
    created = format_timestamp_seconds(c.get("created_at"))
    edited = f" *(edited {format_timestamp_seconds(c.get('updated_at'))})*" if c.get("is_edited") else ""
    issue_part = ""
    if include_issue_header:
        st_lbl = c.get("issue_status") or "unknown"
        sum_lbl = c.get("issue_summary") or ""
        issue_part = f" — `#{c['issue_number']}` [{st_lbl}] {sum_lbl}"
    header = f"### [{c_uid}]{issue_part}\n**Author:** {c.get('author') or 'anonymous'} | **Timestamp:** `{created}`{edited}"
    trace_line = _format_comment_traceability_line(c)
    body = render_rich_html_for_cli(
        c.get("body", ""),
        media_items=c.get("images") or [],
        display_mode="ide",
        osc8=False,
    )
    parts = [header]
    if trace_line:
        parts.append(f"**{trace_line}**")
    parts.append("")
    parts.append(body)
    atts = c.get("attachments") or []
    if atts:
        parts.append("")
        for catt in atts:
            f_url = catt.get("file_url")
            if f_url:
                parts.append(f"- [Attachment #{catt['id']}] [{catt['filename']}]({f_url}) ({catt['mime_type']}, {catt['size_bytes']} bytes)")
            else:
                parts.append(f"- [Attachment #{catt['id']}] {catt['filename']} ({catt['mime_type']}, {catt['size_bytes']} bytes)")
    return "\n".join(parts)


def _print_issue_detail_human(
    issue: dict[str, Any],
    *,
    display_mode: str = "cli",
    osc8: bool = False,
) -> None:
    lines: list[str] = [
        f"{issue['display_id']} — {issue['summary']}",
        f"Status: {issue['status']} | Priority: {issue['priority']} | Type: {issue['issue_type']}"
        + (" | ARCHIVED" if issue.get("archived") else ""),
        f"Labels: {', '.join(issue.get('labels') or []) or 'none'}",
        f"Assignee: {issue.get('assignee') or 'unassigned'} | Reporter: {issue.get('reporter') or 'unknown'}",
        f"Milestone: {issue.get('milestone') or 'none'} | Due Date: {issue.get('due_date') or 'none'}",
        f"Created: {format_timestamp_seconds(issue['created_at'])} | Updated: {format_timestamp_seconds(issue['updated_at'])}"
        + (f" | Closed: {format_timestamp_seconds(issue['closed_at'])}" if issue.get("closed_at") else ""),
    ]
    if issue.get("cloned_from"):
        lines.append(f"Cloned From: #{issue['cloned_from']}")
    if issue.get("parent_number"):
        lines.append(f"Parent Issue: #{issue['parent_number']}")
    if issue.get("claimed_by"):
        lease_note = ""
        if issue.get("claim_expires_at"):
            stale_tag = " [STALE]" if issue.get("is_claim_stale") else ""
            lease_note = f" | Lease Expires: {format_timestamp_seconds(issue.get('claim_expires_at'))}{stale_tag}"
        lines.append(f"Claimed By: {issue['claimed_by']} at {format_timestamp_seconds(issue.get('claimed_at'))}{lease_note}")
    if issue.get("file_scopes"):
        lines.append(f"File Scopes: {', '.join(issue['file_scopes'])}")
    if issue.get("review_state") and issue.get("review_state") != "none":
        rev_actor = issue.get("reviewed_by") or issue.get("review_requested_by") or issue.get("review_updated_by")
        rev_by = f" by {rev_actor}" if rev_actor else ""
        lines.append(f"Review State: {issue['review_state']}{rev_by}")
    latest_v = issue.get("latest_verification")
    if isinstance(latest_v, dict):
        lines.append(
            f"Latest Verification: {latest_v['status']} (exit={latest_v['exit_code']}) `{latest_v['command']}`"
        )
    rl = issue.get("remote_link")
    if isinstance(rl, dict) and rl.get("provider") and rl.get("repo"):
        lines.append(
            f"Remote Link: {rl['provider']}:{rl['repo']}#{rl.get('number') or ''}"
            + (f" ({rl['url']})" if rl.get("url") else "")
        )
    if issue.get("before_after_pairs"):
        lines.append(f"Before/After Visual Pairs: {len(issue['before_after_pairs'])}")
    lines.append(f"Ready Queue Eligible: {'yes' if issue.get('is_ready') else 'no'}")
    lines.append("")
    lines.append("Description:")
    lines.append(
        render_rich_html_for_cli(
            issue.get("description", ""),
            media_items=issue.get("description_images") or [],
            display_mode=display_mode,
            osc8=osc8,
        )
    )

    checklist = issue.get("checklist", [])
    cl_prog = issue.get("checklist_progress") or {"done": 0, "total": len(checklist), "pct": 0.0}
    lines.append("")
    lines.append(f"Checklist ({cl_prog['done']}/{cl_prog['total']}):")
    if checklist:
        for item in checklist:
            mark = "x" if item.get("completed") else " "
            ts_note = (
                f" [completed {format_timestamp_seconds(item['completed_at'])}]"
                if item.get("completed") and item.get("completed_at")
                else f" [added {format_timestamp_seconds(item.get('created_at'))}]"
            )
            lines.append(f"  [{mark}] (#{item['id']}) {item['title']}{ts_note}")
    else:
        lines.append("  (none)")

    subissues = issue.get("subissues", [])
    sub_prog = issue.get("subissue_progress") or {"done": 0, "total": len(subissues), "pct": 0.0}
    lines.append("")
    lines.append(f"Sub-Issues ({sub_prog['done']}/{sub_prog['total']} done):")
    if subissues:
        for sub in subissues:
            lines.append(f"  {sub['display_id']} [{sub['status']}] {sub['summary']}")
    else:
        lines.append("  (none)")

    commits = issue.get("commits", [])
    lines.append("")
    lines.append(f"Git Commits ({len(commits)}):")
    if commits:
        for cm in commits:
            cm_ts = format_timestamp_seconds(cm.get("committed_at") or cm.get("created_at"))
            lines.append(
                f"  [{cm['id']}] {cm['short_sha']} ({cm['link_kind']}) {cm['subject']} — {cm['author'] or 'unknown'} ({cm_ts})"
            )
    else:
        lines.append("  (none)")

    rels = issue.get("relationships", [])
    lines.append("")
    lines.append(f"Relationships ({len(rels)}):")
    if rels:
        for rel in rels:
            rel_ts = format_timestamp_seconds(rel.get("created_at"))
            lines.append(
                f"  [{rel['id']}] {rel['relation_type']} {rel['target_display_id']} "
                f"({rel['target_summary']}) [{rel['target_status']}] ({rel_ts})"
            )
    else:
        lines.append("  (none)")

    attachments = issue.get("attachments", [])
    lines.append("")
    lines.append(f"Attachments ({len(attachments)}):")
    if attachments:
        for att in attachments:
            scope_note = f" [comment #{att['comment_id']}]" if att.get("comment_id") is not None else ""
            desc_note = f" — {att['description']}" if att.get("description") else ""
            att_ts = format_timestamp_seconds(att.get("created_at"))
            lines.append(
                f"  [{att['id']}] {att['filename']} ({att['mime_type']}, {att['size_bytes']} bytes, {att_ts}){scope_note}{desc_note}"
            )
    else:
        lines.append("  (none)")

    comments = issue.get("comments", [])
    lines.append("")
    lines.append(f"Comments ({len(comments)}):")
    if comments:
        for c in comments:
            if display_mode in ("markdown", "ide"):
                lines.append("")
                lines.append(_format_comment_markdown_card(c, include_issue_header=False))
                continue
            edited = f" [edited {format_timestamp_seconds(c['updated_at'])}]" if c.get("is_edited") else ""
            c_uid = c.get("display_id") or f"C-{c['id']}"
            lines.append(f"  [{c_uid}] Comment #{c['id']} by {c['author']} ({format_timestamp_seconds(c['created_at'])}){edited}:")
            trace_line = _format_comment_traceability_line(c)
            if trace_line:
                lines.append(f"    {trace_line}")
            rendered = render_rich_html_for_cli(
                c.get("body", ""),
                media_items=c.get("images") or [],
                display_mode=display_mode,
                osc8=osc8,
            )
            for rline in rendered.splitlines() or [""]:
                lines.append(f"    {rline}")
            for catt in c.get("attachments", []):
                catt_ts = format_timestamp_seconds(catt.get("created_at"))
                catt_link = f" -> {catt['file_url']}" if catt.get("file_url") else ""
                lines.append(
                    f"    [Attachment #{catt['id']}] {catt['filename']} ({catt['mime_type']}, {catt['size_bytes']} bytes, {catt_ts}){catt_link}"
                )
    else:
        lines.append("  (none)")

    activity = issue.get("activity", [])
    lines.append("")
    lines.append(f"Activity ({len(activity)}):")
    if activity:
        for ev in activity:
            lines.append(f"  [{ev['id']}] {format_timestamp_seconds(ev['created_at'])} {ev['event_type']} by {ev['actor']}: {ev['summary']}")
    else:
        lines.append("  (none)")

    sys.stdout.write("\n".join(lines) + "\n")


def _print_issue_context_human(
    ctx: dict[str, Any],
    *,
    display_mode: str = "cli",
    osc8: bool = False,
) -> None:
    issue = ctx["issue"]
    _print_issue_detail_human(issue, display_mode=display_mode, osc8=osc8)
    sys.stdout.write(
        f"\nSync Points: {ctx['sync_point_count']} | Comments: {ctx['comment_count']} | "
        f"Attachments: {ctx['attachment_count']} | Relationships: {ctx['relationship_count']}\n"
    )
    latest = ctx.get("latest_sync_point")
    if latest:
        l_uid = latest.get("display_id") or f"C-{latest['id']}"
        sys.stdout.write(
            f"Latest [SYNC-POINT] (Comment #{latest['id']} [{l_uid}] by {latest['author']} at {format_timestamp_seconds(latest['updated_at'])}):\n"
        )
        for line in render_rich_html_for_cli(
            latest.get("body", ""),
            media_items=latest.get("images") or [],
            display_mode=display_mode,
            osc8=osc8,
        ).splitlines() or [""]:
            sys.stdout.write(f"  {line}\n")
    else:
        sys.stdout.write("Latest [SYNC-POINT]: (none)\n")


def _print_resume_briefing_human(
    res: dict[str, Any],
    *,
    display_mode: str = "cli",
    osc8: bool = False,
) -> None:
    items = res.get("items") or []
    sys.stdout.write(
        f"iTrack Resume Briefing (generated {format_timestamp_seconds(res.get('generated_at'))}) — "
        f"Total: {res['total']} | With [SYNC-POINT]: {res['with_sync_point']} | "
        f"Active Without Sync Point: {res['active_without_sync_point']}\n"
    )
    repo_iss = res.get("repo_issue")
    if isinstance(repo_iss, dict):
        sys.stdout.write(
            f"  [PINNED REPO LOG] {repo_iss['display_id']} — {repo_iss['summary']} "
            f"(Comments: {repo_iss.get('comment_count', 0)} | Updated: {format_timestamp_seconds(repo_iss.get('updated_at'))})\n"
        )
    stale_claims = res.get("stale_claims") or []
    if stale_claims:
        sys.stdout.write(
            f"  [STALE CLAIMS] {len(stale_claims)} expired claim lease(s): "
            + ", ".join(f"#{c['number']} ({c.get('claimed_by')})" for c in stale_claims)
            + "\n"
        )
    pending_revs = res.get("pending_reviews") or []
    if pending_revs:
        sys.stdout.write(
            f"  [PENDING REVIEWS] {len(pending_revs)} issue(s): "
            + ", ".join(f"#{r['number']} ({r.get('review_state')})" for r in pending_revs)
            + "\n"
        )
    for bucket_lbl, bucket_key in (
        ("KEY DECISIONS", "key_decisions"),
        ("ACTIVE CAVEATS", "active_caveats"),
        ("ACTIVE BLOCKERS", "active_blockers"),
    ):
        tagged = res.get(bucket_key) or []
        if tagged:
            sys.stdout.write(f"  [{bucket_lbl}] {len(tagged)} tagged note(s)\n")
    if not items:
        sys.stdout.write("  No active issues or [SYNC-POINT] resume handoffs found.\n")
        return
    for it in items:
        cl = it.get("checklist_progress") or {"done": 0, "total": 0}
        sys.stdout.write(
            f"\n{it['display_id']} [{it['status']}] ({it['priority']}, {it['issue_type']}) — {it['summary']} "
            f"[Updated: {format_timestamp_seconds(it.get('updated_at'))} | Checklist: {cl['done']}/{cl['total']} | Sync Points: {it['sync_point_count']}]\n"
        )
        latest = it.get("latest_sync_point")
        if isinstance(latest, dict):
            if display_mode in ("markdown", "ide"):
                sys.stdout.write(_format_comment_markdown_card(latest, include_issue_header=False) + "\n")
            else:
                l_uid = latest.get("display_id") or f"C-{latest['id']}"
                sys.stdout.write(
                    f"  Latest [SYNC-POINT] [{l_uid}] by {latest['author']} ({format_timestamp_seconds(latest.get('updated_at') or latest.get('created_at'))}):\n"
                )
                trace_line = _format_comment_traceability_line(latest)
                if trace_line:
                    sys.stdout.write(f"    {trace_line}\n")
                for line in render_rich_html_for_cli(
                    latest.get("body", ""),
                    media_items=latest.get("images") or [],
                    display_mode=display_mode,
                    osc8=osc8,
                ).splitlines() or [""]:
                    sys.stdout.write(f"    {line}\n")
        else:
            sys.stdout.write("  Latest [SYNC-POINT]: (none recorded yet)\n")


def _print_onboard_status_human(res: dict[str, Any]) -> None:
    sys.stdout.write(
        f"iTrack Repo Onboarding — Mode: {res['mode']} | Repo: {res['repo_root']}\n"
        f"  itrack.py: {res['itrack_rel_path']} ({'present' if res['itrack_present'] else 'missing'}, "
        f"git_tracked={'yes' if res['git_tracked']['itrack'] else 'no'})\n"
        f"  Data dir : {res['data_dir_rel_path']}/ "
        f"({'initialized' if res['data_dir_initialized'] else 'not initialized'}, "
        f".gitignore={'present' if res['data_dir_gitignore_present'] else 'missing'}, "
        f"git_tracked={'yes' if res['git_tracked']['data_dir'] else 'no'})\n"
    )
    for f_info in res.get("files") or []:
        st = "up-to-date" if f_info["up_to_date"] else ("installed (outdated)" if f_info["has_fenced_block"] else "not installed")
        sys.stdout.write(f"  File     : {f_info['file']} — {st}\n")
    for act in res.get("actions") or []:
        sys.stdout.write(f"  Action   : {act['file']} -> {act['action']}\n")


def _prevalidate_cli_comment_status(
    store: IssueStore,
    issue_number: int | str,
    target_status: str | None,
) -> dict[str, Any]:
    issue = store.get_issue(issue_number)
    if (
        target_status is not None
        and issue.get("issue_type") == SINGLETON_REPO_TYPE
        and target_status not in ("open", "in_progress")
    ):
        raise ValidationError(
            f"Issue #{issue['number']} is the ever-open singleton 'repo' ticket and cannot be transitioned to '{target_status}'.",
            code="repo_issue_protected",
        )
    return issue


def _finalize_comment_attachments_and_status(
    store: IssueStore,
    issue_number: int | str,
    cmt: dict[str, Any],
    *,
    rem_att_ids: Sequence[int],
    preloaded_atts: Sequence[tuple[Path, bytes]],
    eff_actor: str,
    target_status: str | None,
    allow_secrets: bool = False,
    redact_secrets: bool = False,
) -> dict[str, Any]:
    for att_id in rem_att_ids:
        store.remove_attachment(
            issue_number,
            att_id,
            comment_id=cmt["id"],
            actor=eff_actor,
        )
    if preloaded_atts:
        _attach_files_to_issue(
            store,
            cmt["issue_number"],
            None,
            comment_id=cmt["id"],
            actor=eff_actor,
            preloaded=preloaded_atts,
            allow_secrets=allow_secrets,
            redact_secrets=redact_secrets,
        )
    if rem_att_ids or preloaded_atts:
        cmt = store.get_comment(issue_number, cmt["id"])
    if target_status is not None:
        store.update_issue(issue_number, status=target_status, actor=eff_actor)
    return cmt


def _print_paginated_list_human(res: dict[str, Any]) -> None:
    items = res["items"]
    sys.stdout.write(
        f"Issues (Page {res['page']} of {res['total_pages']}, showing {len(items)} of {res['total']} total):\n"
    )
    if not items:
        sys.stdout.write("  No matching issues found.\n")
        return
    for item in items:
        lbls = f" [{', '.join(item['labels'])}]" if item.get("labels") else ""
        assignee = item.get("assignee") or "-"
        arch = " [ARCHIVED]" if item.get("archived") else ""
        sys.stdout.write(
            f"  {item['display_id']}  {item['summary']}  "
            f"({item['status']} | {item['priority']} | {item['issue_type']}{lbls} | "
            f"assignee:{assignee} | comments:{item['comment_count']} | "
            f"created:{format_timestamp_seconds(item['created_at'])} | "
            f"updated:{format_timestamp_seconds(item['updated_at'])}{arch})\n"
        )


def _print_search_results_human(res: dict[str, Any]) -> None:
    mode = res.get("mode", "grouped")
    q_disp = res.get("query") or "(all)"
    flags_s = "".join(
        [
            " [regex]" if res.get("regex") else "",
            " [fuzzy]" if res.get("fuzzy") else "",
        ]
    )
    sys.stdout.write(
        f"Search: {q_disp}{flags_s} | mode={mode} | sort={res.get('sort')} "
        f"(Page {res['page']} of {res['total_pages']}, showing {len(res['items'])} of {res['total']} total; "
        f"issues={res.get('total_issues', 0)}, hits={res.get('total_hits', 0)})\n"
    )
    if res.get("saved_view"):
        sys.stdout.write(f"Saved view: '{res['saved_view']['name']}'\n")
    for warn in res.get("warnings") or []:
        sys.stdout.write(f"  [warn] {warn}\n")

    facets = res.get("facets") or {}
    if facets:
        parts: list[str] = []
        for label, key in (("status", "by_status"), ("type", "by_type"), ("priority", "by_priority"), ("entity", "by_entity")):
            bucket = facets.get(key) or {}
            if bucket:
                parts.append(f"{label}=" + ",".join(f"{k}:{v}" for k, v in list(bucket.items())[:5]))
        if parts:
            sys.stdout.write("Facets: " + " | ".join(parts) + "\n")

    if res.get("explain"):
        exp = res["explain"]
        sys.stdout.write(
            f"Explain: fts={exp.get('fts_expression') or 'none'} | "
            f"filters={json.dumps(exp.get('parsed_query', {}).get('filters', {}))}\n"
        )

    items = res.get("items") or []
    if not items:
        sys.stdout.write("  No matching results found.\n")
        for sugg in res.get("did_you_mean") or []:
            sys.stdout.write(f"  Did you mean: {sugg['query']} ?\n")
        return

    if mode == "hits":
        for h in items:
            ref = f"#{h['issue_number']}"
            if h.get("entity_display_id") and h["entity_display_id"] != ref:
                ref += f" {h['entity_display_id']}"
            sys.stdout.write(
                f"  [{h['entity_type'].upper()}] {ref} ({h['issue_status']} | {h['issue_priority']} | score:{h['score']}) "
                f"{h['issue_summary']}\n"
            )
            sys.stdout.write(f"      {h['field']}: {h['snippet_marked']}\n")
        return

    for item in items:
        lbls = f" [{', '.join(item['labels'])}]" if item.get("labels") else ""
        mf = f" | matched:{','.join(item.get('matched_fields') or [])}" if item.get("matched_fields") else ""
        fz = " [fuzzy]" if item.get("fuzzy_match") else ""
        sys.stdout.write(
            f"  {item['display_id']}  {item['summary']}  "
            f"({item['status']} | {item['priority']} | {item['issue_type']}{lbls} | score:{item.get('score', 0)}{mf}{fz})\n"
        )
        for m in (item.get("matches") or [])[:3]:
            ed = f" {m['entity_display_id']}" if m.get("entity_display_id") and m["entity_display_id"] != item["display_id"] else ""
            sys.stdout.write(f"      -> {m['field']}{ed}: {m['snippet_marked']}\n")
        if item.get("score_breakdown"):
            sys.stdout.write(f"      score_breakdown: {json.dumps(item['score_breakdown'])}\n")


def _print_server_result_human(res: dict[str, Any], action: str) -> None:
    if action == "start":
        stale_note = " (cleaned stale PID/metadata)" if res.get("stale_cleaned") else ""
        sys.stdout.write(
            f"iTrack server started{stale_note}: {res['url']} (pid={res['pid']}, data_dir={res['data_dir']}, log={res['log_file']})\n"
        )
        return
    if action == "restart":
        prev = f"previous_pid={res['previous_pid']}" if res.get("previous_pid") else "was stopped"
        sys.stdout.write(
            f"iTrack server restarted ({prev}): {res['url']} (pid={res['pid']}, data_dir={res['data_dir']}, log={res['log_file']})\n"
        )
        return
    if action == "stop":
        if res.get("stopped"):
            forced = " [forced]" if res.get("forced") else ""
            sys.stdout.write(
                f"iTrack server stopped ({res['signal']}{forced}, pid={res['pid']}, data_dir={res['data_dir']}).\n"
            )
        else:
            stale_note = " (cleaned stale PID/metadata)" if res.get("stale_cleaned") else ""
            sys.stdout.write(
                f"iTrack server is not running{stale_note} (data_dir={res['data_dir']}).\n"
            )
        return
    if action == "status":
        if res.get("running"):
            health = "healthy" if res.get("healthy") else "unhealthy"
            sys.stdout.write(
                f"iTrack server is running ({health}): {res.get('url') or 'unknown'} "
                f"(pid={res['pid']}, data_dir={res['data_dir']}, log={res['log_file']})\n"
            )
        else:
            stale_note = " (cleaned stale PID/metadata)" if res.get("stale_cleaned") else ""
            sys.stdout.write(
                f"iTrack server is stopped{stale_note} (data_dir={res['data_dir']}).\n"
            )


def _run_foreground_server(data_dir_arg: str | None, host: str, port: int, open_browser: bool) -> int:
    try:
        import multipart  # noqa: F401
        import uvicorn

        from itrack_core.api import create_app
    except ModuleNotFoundError as exc:
        raise ServerError(
            "Web UI server dependencies are not installed. Run: pip install -r itrack-requirements.txt",
            code="missing_server_dependencies",
        ) from exc
    eff_host = _validate_host(host)
    eff_port = _validate_port(port)
    if eff_port == 0 and open_browser:
        eff_port = _allocate_free_port(eff_host)
    resolved = resolve_data_dir(data_dir_arg)
    app = create_app(resolved)
    url = f"{_format_url(eff_host, eff_port)}/"
    if open_browser:
        webbrowser.open(url)
    uvicorn.run(app, host=eff_host, port=eff_port, log_level="info")
    return 0


def _initial_json_hint(argv_list: Sequence[str]) -> bool:
    for tok in argv_list:
        if tok == "--":
            break
        if tok == "--json":
            return True
    return False


def _rewrite_leading_help(parser: argparse.ArgumentParser, argv_list: Sequence[str]) -> list[str] | None:
    """If -h/--help appears before a subcommand (without conflicting discovery flags), return `[subcmd..., '--help']`."""
    if any(tok in ("--init", "--options", "--self-learn", "-V", "--version") for tok in argv_list if tok != "--"):
        return None
    before_dd: list[str] = []
    for tok in argv_list:
        if tok == "--":
            break
        before_dd.append(tok)
    if "-h" not in before_dd and "--help" not in before_dd:
        return None
    help_pos = min(
        [idx for idx, tok in enumerate(before_dd) if tok in ("-h", "--help")],
    )
    sub_action = parser._subparsers._group_actions[0] if parser._subparsers and parser._subparsers._group_actions else None
    raw_choices = getattr(sub_action, "choices", None)
    if sub_action is None or not isinstance(raw_choices, dict):
        return None
    choices: dict[str, argparse.ArgumentParser] = dict(raw_choices)

    cmd_path: list[str] = []
    first_cmd_pos: int | None = None
    i = 0
    while i < len(before_dd):
        tok = before_dd[i]
        if tok in ("--data-dir", "--actor"):
            i += 2
            continue
        if tok.startswith(("--data-dir=", "--actor=")) or tok in ("--json", "-h", "--help"):
            i += 1
            continue
        if tok.startswith("-"):
            break
        if tok in choices:
            if first_cmd_pos is None:
                first_cmd_pos = i
            cmd_path.append(tok)
            subp = choices[tok]
            subp_sp = getattr(subp, "_subparsers", None)
            nested_action = (
                subp_sp._group_actions[0]
                if subp_sp is not None and subp_sp._group_actions
                else None
            )
            nested_choices = getattr(nested_action, "choices", None)
            choices = dict(nested_choices) if isinstance(nested_choices, dict) else {}
            i += 1
            continue
        break
    if first_cmd_pos is not None and help_pos < first_cmd_pos and cmd_path:
        return [*cmd_path, "--help"]
    return None


def _rewrite_legacy_view_alias(argv_list: Sequence[str]) -> list[str]:
    """Preserve `itrack.py view <issue_number>` alias for `show` while allowing `view list|create|edit|show|run|delete`."""
    saved_view_actions = {"list", "create", "edit", "show", "run", "delete"}
    tokens = list(argv_list)
    non_global_indices: list[int] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok == "--":
            break
        if tok in ("--data-dir", "--actor"):
            i += 2
            continue
        if tok.startswith(("--data-dir=", "--actor=")) or tok in ("--json", "-h", "--help"):
            i += 1
            continue
        if tok.startswith("-"):
            i += 1
            continue
        non_global_indices.append(i)
        i += 1
    if len(non_global_indices) >= 2:
        cmd_idx = non_global_indices[0]
        arg_idx = non_global_indices[1]
        if tokens[cmd_idx] == "view" and tokens[arg_idx] not in saved_view_actions:
            tokens[cmd_idx] = "show"
    return tokens


def _subcommand_help_tokens(args: argparse.Namespace) -> list[str]:
    tokens = [args.command]
    for attr in (
        "issue_subcommand",
        "todo_action",
        "link_action",
        "label_action",
        "bulk_action",
        "comment_action",
        "attachment_action",
        "server_action",
        "checklist_action",
        "subissue_action",
        "milestone_action",
        "view_action",
        "git_hook_action",
        "commit_action",
        "onboard_action",
        "asset_action",
        "scope_action",
        "review_action",
        "verify_action",
        "template_action",
        "remote_action",
        "ledger_action",
        "md_action",
    ):
        sub_val = getattr(args, attr, None)
        if isinstance(sub_val, str) and sub_val:
            tokens.append(sub_val)
            break
    return tokens


def run_cli(argv: Sequence[str] | None = None) -> int:
    """Execute CLI command and return POSIX exit code (0, 1, or 2)."""
    argv_list = list(sys.argv[1:] if argv is None else argv)
    if len(argv_list) == 0:
        sys.stdout.write(ZERO_ARG_TEXT + "\n")
        return 0

    wants_json_hint = _initial_json_hint(argv_list)
    parser = build_parser()

    try:
        effective_argv = _rewrite_legacy_view_alias(argv_list)
        rewritten_help = _rewrite_leading_help(parser, effective_argv)
        if rewritten_help is not None:
            parser.parse_args(rewritten_help)
            return 0
        args = parser.parse_args(effective_argv)
        wants_json_hint = bool(getattr(args, "json_output", False))
        has_options = bool(getattr(args, "options", False))
        has_self_learn = bool(getattr(args, "self_learn", False))
        has_sl_compact = bool(getattr(args, "self_learn_compact", False))
        has_sl_full = bool(getattr(args, "self_learn_full", False))
        has_init = bool(getattr(args, "init", False))
        has_version = bool(getattr(args, "version", False))
        has_top_help = bool(getattr(args, "top_help", False))
        has_command = getattr(args, "command", None) is not None

        if (has_sl_compact or has_sl_full) and not has_self_learn:
            raise ValidationError("Top-level --compact and --full are only valid with --self-learn.")
        if has_sl_compact and has_sl_full:
            raise ValidationError("Cannot combine --compact and --full with --self-learn.")
        if has_options and has_self_learn:
            raise ValidationError("Cannot combine --options and --self-learn.")
        if (has_options or has_self_learn) and has_command:
            raise ValidationError("--options and --self-learn cannot be combined with a subcommand.")
        if (has_options or has_self_learn) and (has_version or has_top_help):
            raise ValidationError("--options and --self-learn cannot be combined with --version or --help.")
        if has_version and has_command:
            raise ValidationError("--version cannot be combined with a subcommand.")
        if has_version and has_top_help:
            raise ValidationError("--version cannot be combined with --help.")
        if has_init and (has_options or has_self_learn):
            raise ValidationError("Cannot combine --init with --options or --self-learn.")
        if has_init and has_command:
            raise ValidationError("--init cannot be combined with a subcommand.")
        if has_init and (has_version or has_top_help):
            raise ValidationError("--init cannot be combined with --version or --help.")

        if hasattr(args, "data_dir") and args.data_dir is not None and not str(args.data_dir).strip():
            raise ValidationError("--data-dir cannot be empty or whitespace-only.")

        json_mode = bool(getattr(args, "json_output", False))

        if getattr(args, "version", False):
            if json_mode:
                _print_json({"version": VERSION})
            else:
                sys.stdout.write(f"itrack {VERSION}\n")
            return 0

        if getattr(args, "options", False):
            if json_mode:
                _print_json(build_options_payload())
            else:
                sys.stdout.write(render_options_manual())
            return 0

        if getattr(args, "self_learn", False):
            if json_mode:
                _print_json(build_self_learn_payload(compact=has_sl_compact, full=has_sl_full))
            else:
                sys.stdout.write(render_self_learn_prompt(compact=has_sl_compact, full=has_sl_full))
            return 0

        if getattr(args, "top_help", False):
            if getattr(args, "command", None) is None:
                if json_mode:
                    _print_json(
                        {
                            "ok": True,
                            "step": "help",
                            "version": VERSION,
                            "human_command": "itrack.py --options",
                            "agent_command": "itrack.py --self-learn",
                            "message": TOP_LEVEL_HELP_TEXT,
                        }
                    )
                else:
                    sys.stdout.write(TOP_LEVEL_HELP_TEXT + "\n")
                return 0
            parser.parse_args([*_subcommand_help_tokens(args), "--help"])
            return 0

        data_dir_arg = getattr(args, "data_dir", None)
        if has_init:
            res = init_workspace(data_dir_arg)
            if json_mode:
                _print_json(res)
            else:
                state_desc = (
                    "already initialized and verified"
                    if res["already_initialized"]
                    else "initialized and verified"
                )
                sys.stdout.write(
                    f"iTrack workspace {state_desc}: {res['data_dir']} "
                    f"(workspace_id={res['workspace_id']}, marker={res['marker_file']}, db={res['db_path']})\n"
                )
            return 0

        raw_actor = getattr(args, "actor", None)
        env_actor = os.environ.get("ITRACK_USER")
        explicit_actor = (
            (raw_actor.strip() if isinstance(raw_actor, str) else "")
            or (env_actor.strip() if isinstance(env_actor, str) else "")
            or None
        )
        actor = explicit_actor or "anonymous"
        handler = getattr(args, "_handler", None)

        if handler is None:
            if json_mode:
                _print_json(
                    {
                        "ok": True,
                        "step": "entry",
                        "version": VERSION,
                        "next_command": "itrack.py --help",
                        "message": ZERO_ARG_TEXT,
                    }
                )
            else:
                sys.stdout.write(ZERO_ARG_TEXT + "\n")
            return 0

        if handler == "help":
            if json_mode:
                _print_json(
                    {
                        "version": VERSION,
                        "features": FEATURES_CATALOG,
                        "usage": parser.format_help(),
                        "self_discovery": {
                            "entry": "itrack.py",
                            "help": "itrack.py --help",
                            "options": "itrack.py --options",
                            "self_learn": "itrack.py --self-learn",
                        },
                    }
                )
            else:
                sys.stdout.write(parser.format_help())
            return 0

        if handler == "features":
            if json_mode:
                _print_json({"features": FEATURES_CATALOG, "total": len(FEATURES_CATALOG)})
            else:
                sys.stdout.write("Supported iTrack Features:\n")
                for feat in FEATURES_CATALOG:
                    sys.stdout.write(f"- {feat['title']} ({feat['slug']})\n")
                    sys.stdout.write(f"  {feat['description']}\n")
                    sys.stdout.write(f"  CLI: {feat['cli_command']}\n")
                    sys.stdout.write(f"  UI:  {feat['ui_location']}\n")
            return 0

        if handler in (
            "issue_help",
            "todo_help",
            "link_help",
            "label_help",
            "bulk_help",
            "comment_help",
            "attachment_help",
            "server_help",
            "checklist_help",
            "subissue_help",
            "milestone_help",
            "view_help",
            "git_hook_help",
            "commit_help",
            "onboard_help",
            "asset_help",
            "scope_help",
            "review_help",
            "verify_help",
            "template_help",
            "remote_help",
            "ledger_help",
            "merge_driver_help",
            "secrets_help",
            "backup_help",
            "hook_help",
        ):
            raise ValidationError("Incomplete subcommand. Run with --help to see available subcommands.")

        if handler == "ui":
            _validate_timeout(args.timeout, "timeout")
            if args.background:
                res = start_server(
                    data_dir_arg,
                    host=args.host,
                    port=args.port,
                    timeout=args.timeout,
                )
                if args.open_browser:
                    webbrowser.open(f"{res['url']}/")
                if json_mode:
                    _print_json(res)
                else:
                    _print_server_result_human(res, "start")
                return 0
            return _run_foreground_server(data_dir_arg, args.host, args.port, args.open_browser)

        if handler == "server_start":
            _validate_timeout(args.timeout, "timeout")
            if args.foreground:
                return _run_foreground_server(data_dir_arg, args.host, args.port, args.open_browser)
            res = start_server(
                data_dir_arg,
                host=args.host,
                port=args.port,
                timeout=args.timeout,
            )
            if args.open_browser:
                webbrowser.open(f"{res['url']}/")
            if json_mode:
                _print_json(res)
            else:
                _print_server_result_human(res, "start")
            return 0

        if handler == "server_stop":
            res = stop_server(
                data_dir_arg,
                timeout=args.timeout,
                force=args.force,
            )
            if json_mode:
                _print_json(res)
            else:
                _print_server_result_human(res, "stop")
            return 0

        if handler == "server_status":
            res = get_server_status(data_dir_arg)
            if json_mode:
                _print_json(res)
            else:
                _print_server_result_human(res, "status")
            return 0

        if handler == "server_restart":
            res = restart_server(
                data_dir_arg,
                host=args.host,
                port=args.port,
                timeout=args.timeout,
                stop_timeout=args.stop_timeout,
            )
            if args.open_browser:
                webbrowser.open(f"{res['url']}/")
            if json_mode:
                _print_json(res)
            else:
                _print_server_result_human(res, "restart")
            return 0

        if handler == "mcp" and (args.manifest or args.config):
            if args.manifest and args.config:
                raise ValidationError("Cannot combine --manifest and --config on `mcp`.")
            if args.config:
                cfg = build_mcp_client_configs(str(getattr(args, "script_path", "itrack/itrack.py") or "itrack/itrack.py"))
                if json_mode:
                    _print_json(cfg)
                else:
                    sys.stdout.write(
                        f"iTrack MCP Client Configs (script={cfg['script_path']}):\n\n"
                        f"1) .mcp.json (Claude Code / Cursor / generic MCP clients):\n"
                        f"{cfg['mcp_json_text']}\n\n"
                        f"2) .vscode/mcp.json (VS Code / GitHub Copilot):\n"
                        f"{cfg['vscode_mcp_json_text']}\n\n"
                        f"3) Claude Code CLI:\n"
                        f"   {cfg['claude_cli_command']}\n\n"
                        f"4) OpenAI Codex CLI:\n"
                        f"   {cfg['codex_cli_command']}\n"
                    )
                return 0
            manifest = get_mcp_tools_manifest()
            if json_mode:
                _print_json(manifest)
            else:
                sys.stdout.write(f"iTrack MCP Server ({manifest['protocol']}, {manifest['total']} tools):\n")
                for t in manifest["tools"]:
                    sys.stdout.write(f"  - {t['name']}: {t['description']}\n")
            return 0

        if handler == "git_hook_status":
            res = get_git_hook_status(repo_path=args.repo)
            if json_mode:
                _print_json(res)
            else:
                state_lbl = "installed" if res["installed"] else "not installed"
                pre_lbl = "installed" if res.get("pre_commit_installed") else "not installed"
                sys.stdout.write(
                    f"iTrack Git hooks (repo={res['repo_root']}):\n"
                    f"  post-commit (git-sync)              : {state_lbl} ({res['hook_path']})\n"
                    f"  pre-commit  (WAL+ledger+secret guard): {pre_lbl} ({res.get('pre_commit_hook_path', '')})\n"
                )
            return 0

        if handler == "git_hook_install":
            itrack_entry = DEFAULT_REPO_ROOT / "itrack.py"
            res = install_git_hook(
                repo_path=args.repo,
                itrack_script=itrack_entry if itrack_entry.is_file() else None,
                data_dir=data_dir_arg,
                include_pre_commit=not bool(getattr(args, "no_pre_commit", False)),
            )
            if json_mode:
                _print_json(res)
            else:
                pre_note = (
                    f" + pre-commit at {res.get('pre_commit_hook_path')}"
                    if res.get("pre_commit_installed")
                    else " (pre-commit skipped)"
                )
                sys.stdout.write(
                    f"Installed iTrack post-commit hook at {res['hook_path']}{pre_note} (repo={res['repo_root']})\n"
                )
            return 0

        if handler == "git_hook_remove":
            res = remove_git_hook(repo_path=args.repo)
            if json_mode:
                _print_json(res)
            else:
                msg = "Removed" if res["removed"] else "No"
                pre_msg = "Removed" if res.get("pre_commit_removed") else "No"
                sys.stdout.write(
                    f"{msg} iTrack post-commit hook block at {res['hook_path']}; "
                    f"{pre_msg} pre-commit hook block at {res.get('pre_commit_hook_path', '')}\n"
                )
            return 0

        if handler == "onboard_status":
            res = inspect_repo_onboarding(repo_path=args.repo, data_dir=data_dir_arg, files=args.files)
            if json_mode:
                _print_json(res)
            else:
                _print_onboard_status_human(res)
            return 0

        if handler == "onboard_install":
            res = install_repo_onboarding(
                repo_path=args.repo,
                data_dir=data_dir_arg,
                files=args.files,
                force=bool(getattr(args, "force", False)),
            )
            if json_mode:
                _print_json(res)
            else:
                _print_onboard_status_human(res)
            return 0

        if handler == "onboard_remove":
            res = remove_repo_onboarding(repo_path=args.repo, data_dir=data_dir_arg, files=args.files)
            if json_mode:
                _print_json(res)
            else:
                _print_onboard_status_human(res)
            return 0

        if handler == "merge_driver_status":
            res = get_merge_driver_status(repo_path=args.repo)
            if json_mode:
                _print_json(res)
            else:
                st_lbl = "installed" if res["installed"] else "not installed"
                sys.stdout.write(
                    f"iTrack Git merge driver is {st_lbl} (repo={res['repo_root']}, "
                    f"git_config={res['git_config_configured']}, gitattributes={res['gitattributes_configured']})\n"
                )
            return 0

        if handler == "merge_driver_install":
            itrack_entry = DEFAULT_REPO_ROOT / "itrack.py"
            res = install_merge_driver(
                repo_path=args.repo,
                itrack_script=itrack_entry if itrack_entry.is_file() else None,
            )
            if json_mode:
                _print_json(res)
            else:
                sys.stdout.write(
                    f"Installed iTrack 3-way Git merge driver in {res['repo_root']} ({res['gitattributes_path']})\n"
                )
            return 0

        if handler == "merge_driver_remove":
            res = remove_merge_driver(repo_path=args.repo)
            if json_mode:
                _print_json(res)
            else:
                sys.stdout.write(f"Removed iTrack Git merge driver configuration from {res['repo_root']}.\n")
            return 0

        if handler == "merge_driver_run":
            res = run_three_way_merge(args.base_file, args.ours_file, args.theirs_file)
            if json_mode:
                _print_json(res)
            else:
                sys.stdout.write(
                    f"Merged {res['mode']} cleanly (issues={res.get('merged_issues', 0)}, "
                    f"renumbered={res.get('renumbered_conflicts', 0)}) -> {res['output_path']}\n"
                )
            return 0

        if handler == "upgrade":
            if args.check:
                res = check_for_upgrade(repo=args.repo)
                if json_mode:
                    _print_json(res)
                else:
                    avail = "UPDATE AVAILABLE" if res["update_available"] else "up to date"
                    sys.stdout.write(
                        f"iTrack Upgrade Check ({res['repo']}): current={res['current_version']} | "
                        f"latest={res['latest_version']} ({avail})\n"
                    )
                    if res.get("release_url"):
                        sys.stdout.write(f"  Release: {res['release_url']}\n")
                return 0
            res = apply_upgrade(
                target_dir=args.target_dir,
                data_dir=data_dir_arg,
                repo=args.repo,
                zip_path=args.zip_path,
                expected_sha256=args.expected_sha256,
                refresh_onboard=not bool(args.no_refresh_onboard),
                repo_path=args.host_repo,
                force=bool(args.force),
            )
            if json_mode:
                _print_json(res)
            else:
                sys.stdout.write(
                    f"Upgraded iTrack drop-in at {res['target_dir']} from {res['bundle_zip']} "
                    f"(sha256={res['sha256'][:16]}..., migrated={res['sqlite_migrated']})\n"
                )
            return 0

        store = IssueStore(data_dir_arg)
        try:
            if handler in ("create", "subissue_add"):
                raw_desc = _read_text_source(
                    args.description,
                    args.description_file,
                    args.description_stdin,
                    "description",
                    use_editor=bool(getattr(args, "editor", False)),
                    editor_cmd=getattr(args, "editor_cmd", None),
                )
                preloaded_atts = _validate_readable_files(args.attach, label="Attachment")
                all_labels = normalize_label_list([*(args.label_list or []), *([args.labels_csv] if args.labels_csv else [])])
                rels = _parse_link_specs(args.link)
                file_scopes_arg = normalize_file_scopes(args.file_scopes) if args.file_scopes else None
                check_dups = bool(getattr(args, "check_duplicates", False))
                fail_dup = bool(getattr(args, "fail_on_duplicate", False))
                force_create = bool(getattr(args, "force", False))
                similar_hits: list[dict[str, Any]] = []
                if (check_dups or fail_dup) and args.summary:
                    sim_res = find_similar_issues(store, str(args.summary).strip(), limit=5, include_closed=True)
                    similar_hits = list(sim_res.get("matches") or [])
                    if not similar_hits and raw_desc:
                        sim_res = find_similar_issues(
                            store, f"{args.summary} {raw_desc}".strip(), limit=5, include_closed=True
                        )
                        similar_hits = list(sim_res.get("matches") or [])
                    if fail_dup and not force_create:
                        high_conf = [m for m in similar_hits if float(m.get("score") or 0.0) >= 0.45]
                        if high_conf:
                            top = high_conf[0]
                            raise ConflictError(
                                f"Likely duplicate of {top['display_id']} ({top['summary']}, score={top['score']}). "
                                "Review existing issues or pass --force to create anyway.",
                                code="likely_duplicate",
                            )
                uploaded_assets: list[str] = []
                try:
                    imgs_html = _build_embedded_images_html(
                        store, args.image, args.image_url, args.image_alt, uploaded_asset_ids=uploaded_assets
                    )
                    full_desc = _combine_rich_text_and_images(raw_desc, imgs_html)
                    parent_arg = args.parent_number
                    issue = store.create_issue(
                        summary=args.summary,
                        description=full_desc,
                        status=args.status,
                        priority=args.priority,
                        issue_type=args.issue_type,
                        labels=all_labels,
                        assignee=args.assignee,
                        reporter=args.reporter,
                        milestone=args.milestone,
                        due_date=args.due_date,
                        relationships=rels,
                        parent_number=parent_arg,
                        checklist=args.checklist_items,
                        file_scopes=file_scopes_arg,
                        template=getattr(args, "template", None),
                        allow_secrets=bool(getattr(args, "allow_secrets", False)),
                        redact_secrets=bool(getattr(args, "redact_secrets", False)),
                        actor=explicit_actor,
                    )
                    if preloaded_atts:
                        _attach_files_to_issue(
                            store,
                            issue["number"],
                            None,
                            actor=explicit_actor,
                            preloaded=preloaded_atts,
                            allow_secrets=bool(getattr(args, "allow_secrets", False)),
                            redact_secrets=bool(getattr(args, "redact_secrets", False)),
                        )
                        issue = store.get_issue(issue["number"])
                except Exception:
                    store.delete_orphan_assets(uploaded_assets)
                    raise
                if check_dups:
                    issue["similar_issues"] = [m for m in similar_hits if m.get("number") != issue["number"]]
                if json_mode:
                    _print_json(issue)
                else:
                    _print_issue_detail_human(issue)
                    if check_dups and issue.get("similar_issues"):
                        sys.stdout.write("\nSimilar / Potential Duplicate Issues:\n")
                        for m in issue["similar_issues"]:
                            sys.stdout.write(
                                f"  - {m['display_id']} [{m['status']}] (score={m['score']}) {m['summary']}\n"
                            )
                return 0

            if handler == "search":
                if getattr(args, "show_syntax", False):
                    if json_mode:
                        _print_json({"ok": True, **SEARCH_SYNTAX_GUIDE})
                    else:
                        sys.stdout.write("iTrack Unified Search Query DSL:\n")
                        for op in SEARCH_SYNTAX_GUIDE["operators"]:
                            sys.stdout.write(f"  {op['syntax']:<24} {op['description']}\n")
                        sys.stdout.write("\nQualifiers:\n")
                        for qd in SEARCH_SYNTAX_GUIDE["qualifiers"]:
                            ex = ", ".join(qd["examples"][:2])
                            sys.stdout.write(f"  {qd['key']:<18} {qd['description']} (e.g. {ex})\n")
                    return 0
                if getattr(args, "clear_history", False):
                    clr = store.clear_search_history()
                    if json_mode:
                        _print_json(clr)
                    else:
                        sys.stdout.write(f"Cleared {clr['cleared']} search history entries.\n")
                    return 0
                if getattr(args, "show_history", False):
                    hist = store.list_search_history(limit=25)
                    if json_mode:
                        _print_json({"ok": True, "total": len(hist), "items": hist})
                    else:
                        if not hist:
                            sys.stdout.write("No recent searches recorded.\n")
                        else:
                            sys.stdout.write(f"Recent searches ({len(hist)}):\n")
                            for h in hist:
                                flags_s = "".join(
                                    [
                                        " [hits]" if h["mode"] == "hits" else "",
                                        " [regex]" if h["regex"] else "",
                                        " [fuzzy]" if h["fuzzy"] else "",
                                    ]
                                )
                                sys.stdout.write(
                                    f"  {format_timestamp_seconds(h['created_at'])}  ({h['result_count']} results){flags_s}  {h['query']}\n"
                                )
                    return 0

                s_res = execute_unified_search(
                    store,
                    args.query or "",
                    mode=getattr(args, "mode", "grouped"),
                    entities=getattr(args, "search_entities", None),
                    in_fields=getattr(args, "in_fields", None),
                    regex=bool(getattr(args, "regex", False)),
                    fuzzy=bool(getattr(args, "fuzzy", False)),
                    facets=bool(getattr(args, "facets", True)),
                    explain=bool(getattr(args, "explain", False)),
                    compact=bool(getattr(args, "compact", False)),
                    max_tokens=int(getattr(args, "max_tokens", 1500)),
                    sort=args.sort_by,
                    sort_order=args.sort_order,
                    page=args.page,
                    per_page=args.per_page,
                    include_archived=bool(args.include_archived),
                    archived_only=bool(args.archived_only),
                    record_history=not bool(getattr(args, "no_history", False)),
                    actor=actor,
                    statuses=args.status,
                    priorities=args.priority,
                    issue_types=args.issue_type,
                    labels=args.labels,
                    assignee=args.assignee,
                    reporter=args.reporter,
                    milestone=args.milestone,
                    tag=getattr(args, "search_tag", None),
                    created_from=args.created_from,
                    created_to=args.created_to,
                    updated_from=args.updated_from,
                    updated_to=args.updated_to,
                    ready_only=bool(getattr(args, "ready_only", False)),
                    parent_number=getattr(args, "parent_number", None),
                )
                save_view_name = getattr(args, "save_view", None)
                if save_view_name:
                    sv_filters: dict[str, Any] = {"search": args.query or ""}
                    if args.status:
                        sv_filters["status"] = args.status
                    if args.priority:
                        sv_filters["priority"] = args.priority
                    if args.issue_type:
                        sv_filters["issue_type"] = args.issue_type
                    if args.labels:
                        sv_filters["labels"] = args.labels
                    if args.assignee:
                        sv_filters["assignee"] = args.assignee
                    if args.reporter:
                        sv_filters["reporter"] = args.reporter
                    if args.milestone:
                        sv_filters["milestone"] = args.milestone
                    if getattr(args, "ready_only", False):
                        sv_filters["ready_only"] = True
                    if getattr(args, "parent_number", None) is not None:
                        sv_filters["parent_number"] = parse_issue_number(args.parent_number)
                    if args.created_from:
                        sv_filters["created_from"] = args.created_from
                    if args.created_to:
                        sv_filters["created_to"] = args.created_to
                    if args.updated_from:
                        sv_filters["updated_from"] = args.updated_from
                    if args.updated_to:
                        sv_filters["updated_to"] = args.updated_to
                    if args.include_archived:
                        sv_filters["include_archived"] = True
                    if args.archived_only:
                        sv_filters["archived_only"] = True
                    saved_v = store.create_saved_view(
                        save_view_name,
                        description=f"Saved search: {args.query or '(filtered)'}",
                        filters=sv_filters,
                        sort_by=getattr(args, "sort_by", None) or "updated_at",
                        sort_order=getattr(args, "sort_order", None) or "desc",
                        actor=actor,
                    )
                    s_res["saved_view"] = saved_v

                if json_mode:
                    _print_json(s_res)
                elif getattr(args, "compact", False):
                    sys.stdout.write(s_res.get("compact_text", "") + "\n")
                else:
                    _print_search_results_human(s_res)
                return 0

            if handler in ("list", "find"):
                if handler == "find":
                    if args.query is not None and args.search is not None:
                        raise ValidationError("Provide either positional <QUERY> or --search, not both.")
                    search_q = args.query if args.query is not None else args.search
                else:
                    search_q = args.search
                res = store.list_issues(
                    page=args.page,
                    per_page=args.per_page,
                    status=args.status,
                    priority=args.priority,
                    issue_type=args.issue_type,
                    labels=args.labels,
                    assignee=args.assignee,
                    reporter=args.reporter,
                    milestone=args.milestone,
                    created_from=args.created_from,
                    created_to=args.created_to,
                    updated_from=args.updated_from,
                    updated_to=args.updated_to,
                    search=search_q,
                    sort_by=args.sort_by,
                    sort_order=args.sort_order,
                    include_archived=args.include_archived,
                    archived_only=args.archived_only,
                    ready_only=bool(getattr(args, "ready_only", False)),
                    parent_number=getattr(args, "parent_number", None),
                )
                if json_mode:
                    _print_json(res)
                else:
                    _print_paginated_list_human(res)
                return 0

            if handler == "show":
                disp_mode, osc8, _surf = _resolve_display_context(getattr(args, "display", DEFAULT_DISPLAY_MODE))
                issue = store.get_issue(args.issue_number)
                attach_http_urls_to_media(issue, _get_live_server_url(store.data_dir))
                opened = _maybe_open_images(issue, open_images=bool(getattr(args, "open_images", False)))
                if json_mode:
                    if opened:
                        issue["opened_images"] = opened
                    _print_json(issue)
                else:
                    _print_issue_detail_human(issue, display_mode=disp_mode, osc8=osc8)
                return 0

            if handler == "context":
                if getattr(args, "compact", False):
                    packed = pack_compact_issue_context(
                        store,
                        args.issue_number,
                        max_tokens=int(getattr(args, "max_tokens", 1500)),
                    )
                    if json_mode:
                        _print_json(packed)
                    else:
                        sys.stdout.write(packed["markdown"] + "\n")
                    return 0
                disp_mode, osc8, _surf = _resolve_display_context(getattr(args, "display", DEFAULT_DISPLAY_MODE))
                ctx = store.get_issue_context(args.issue_number)
                attach_http_urls_to_media(ctx, _get_live_server_url(store.data_dir))
                opened = _maybe_open_images(ctx, open_images=bool(getattr(args, "open_images", False)))
                if json_mode:
                    if opened:
                        ctx["opened_images"] = opened
                    _print_json(ctx)
                else:
                    _print_issue_context_human(ctx, display_mode=disp_mode, osc8=osc8)
                return 0

            if handler == "resume":
                disp_mode, osc8, _surf = _resolve_display_context(getattr(args, "display", DEFAULT_DISPLAY_MODE))
                res = store.get_resume_briefing(
                    include_closed=bool(getattr(args, "include_closed", False)),
                    include_archived=bool(getattr(args, "include_archived", False)),
                    statuses=getattr(args, "status", None),
                    limit=int(getattr(args, "limit", 50)),
                )
                attach_http_urls_to_media(res, _get_live_server_url(store.data_dir))
                opened = _maybe_open_images(res, open_images=bool(getattr(args, "open_images", False)))
                if json_mode:
                    if opened:
                        res["opened_images"] = opened
                    _print_json(res)
                else:
                    _print_resume_briefing_human(res, display_mode=disp_mode, osc8=osc8)
                return 0

            if handler in ("asset_open", "asset_meta"):
                raw_aid = str(args.asset_id).strip()
                if raw_aid.startswith("/api/assets/"):
                    raw_aid = raw_aid.removeprefix("/api/assets/").split("?", 1)[0].split("#", 1)[0].strip()
                _fp, meta = store.get_asset(raw_aid)
                attach_http_urls_to_media(meta, _get_live_server_url(store.data_dir))
                launched = False
                if handler == "asset_open":
                    target_url = str(meta.get("file_url") or meta.get("http_url") or "")
                    launched = _open_media_url(target_url, no_launch=bool(getattr(args, "no_launch", False)))
                    meta["launched"] = launched
                if json_mode:
                    _print_json({"ok": True, **meta})
                else:
                    action_lbl = "Opened" if launched else "Resolved"
                    sys.stdout.write(
                        f"{action_lbl} asset {meta['asset_id']} ({meta['original_filename']}, {meta['mime_type']}, {meta['size_bytes']} bytes)\n"
                        f"  File URL  : {meta['file_url']}\n"
                        f"  Local Path: {meta['local_path']}\n"
                    )
                    if meta.get("http_url"):
                        sys.stdout.write(f"  Web UI URL: {meta['http_url']}\n")
                return 0

            if handler == "edit":
                if args.unassign and args.assignee is not None:
                    raise ValidationError("Cannot combine --assignee and --unassign.")
                if args.clear_reporter and args.reporter is not None:
                    raise ValidationError("Cannot combine --reporter and --clear-reporter.")
                if args.clear_milestone and args.milestone is not None:
                    raise ValidationError("Cannot combine --milestone and --clear-milestone.")
                if args.clear_due_date and args.due_date is not None:
                    raise ValidationError("Cannot combine --due-date and --clear-due-date.")
                if args.clear_parent and args.parent_number is not None:
                    raise ValidationError("Cannot combine --parent and --clear-parent.")
                if args.clear_labels and args.set_labels is not None:
                    raise ValidationError("Cannot combine --set-labels and --clear-labels.")
                if getattr(args, "clear_scopes", False) and getattr(args, "file_scopes", None) is not None:
                    raise ValidationError("Cannot combine --scope and --clear-scopes.")

                use_editor = bool(getattr(args, "editor", False))
                desc_sources = sum(
                    bool(x)
                    for x in (
                        args.description is not None,
                        args.description_file is not None,
                        args.description_stdin,
                        use_editor,
                    )
                )
                if desc_sources > 1:
                    raise ValidationError("Specify only one description source (inline, file, stdin, or --editor).")
                preloaded_atts = _validate_readable_files(args.attach, label="Attachment")
                rem_att_ids = _parse_unique_attachment_ids(args.remove_attachment)
                existing = store.get_issue(args.issue_number)
                for att_id in rem_att_ids:
                    store.get_attachment(args.issue_number, att_id)
                raw_desc = _read_text_source(
                    args.description,
                    args.description_file,
                    args.description_stdin,
                    "description",
                    use_editor=use_editor,
                    editor_cmd=getattr(args, "editor_cmd", None),
                    editor_initial=render_rich_html_for_cli(existing.get("description", "")) if use_editor else "",
                )
                uploaded_assets = []
                try:
                    imgs_html = _build_embedded_images_html(
                        store, args.image, args.image_url, args.image_alt, uploaded_asset_ids=uploaded_assets
                    )
                    if imgs_html and raw_desc is None:
                        desc_arg: str | None = f"{existing['description']}\n\n{imgs_html}"
                    else:
                        desc_arg = _combine_rich_text_and_images(raw_desc, imgs_html)

                    assignee_arg: Any = ...
                    if args.unassign:
                        assignee_arg = None
                    elif args.assignee is not None:
                        assignee_arg = args.assignee

                    reporter_arg: Any = ...
                    if args.clear_reporter:
                        reporter_arg = None
                    elif args.reporter is not None:
                        reporter_arg = args.reporter

                    milestone_arg: Any = ...
                    if args.clear_milestone:
                        milestone_arg = None
                    elif args.milestone is not None:
                        milestone_arg = args.milestone

                    due_arg: Any = ...
                    if args.clear_due_date:
                        due_arg = None
                    elif args.due_date is not None:
                        due_arg = args.due_date

                    edit_parent_arg: Any = ...
                    if args.clear_parent:
                        edit_parent_arg = None
                    elif args.parent_number is not None:
                        edit_parent_arg = args.parent_number

                    set_labels_arg: list[str] | None = None
                    if args.clear_labels:
                        set_labels_arg = []
                    elif args.set_labels is not None:
                        set_labels_arg = normalize_label_list(args.set_labels)

                    file_scopes_edit: Any = ...
                    if getattr(args, "clear_scopes", False):
                        file_scopes_edit = []
                    elif getattr(args, "file_scopes", None) is not None:
                        file_scopes_edit = normalize_file_scopes(args.file_scopes)

                    issue = store.update_issue(
                        args.issue_number,
                        summary=args.summary,
                        description=desc_arg,
                        status=args.status,
                        priority=args.priority,
                        issue_type=args.issue_type,
                        assignee=assignee_arg,
                        reporter=reporter_arg,
                        milestone=milestone_arg,
                        due_date=due_arg,
                        parent_number=edit_parent_arg,
                        set_labels=set_labels_arg,
                        add_labels=args.add_label,
                        remove_labels=args.remove_label,
                        file_scopes=file_scopes_edit,
                        require_checklist_complete=bool(getattr(args, "require_checklist_complete", False)),
                        require_green_verify=bool(getattr(args, "require_green_verify", False)),
                        require_approved=bool(getattr(args, "require_approved", False)),
                        expected_updated_at=getattr(args, "expected_updated_at", None),
                        allow_secrets=bool(getattr(args, "allow_secrets", False)),
                        redact_secrets=bool(getattr(args, "redact_secrets", False)),
                        actor=actor,
                    )
                    for att_id in rem_att_ids:
                        store.remove_attachment(args.issue_number, att_id, actor=actor)
                    if preloaded_atts:
                        _attach_files_to_issue(
                            store,
                            issue["number"],
                            None,
                            actor=actor,
                            preloaded=preloaded_atts,
                            allow_secrets=bool(getattr(args, "allow_secrets", False)),
                            redact_secrets=bool(getattr(args, "redact_secrets", False)),
                        )
                    if rem_att_ids or preloaded_atts:
                        issue = store.get_issue(args.issue_number)
                except Exception:
                    store.delete_orphan_assets(uploaded_assets)
                    raise
                if json_mode:
                    _print_json(issue)
                else:
                    _print_issue_detail_human(issue)
                return 0

            if handler == "status":
                issue = store.update_issue(
                    args.issue_number,
                    status=args.status_value,
                    require_checklist_complete=bool(getattr(args, "require_checklist_complete", False)),
                    require_green_verify=bool(getattr(args, "require_green_verify", False)),
                    require_approved=bool(getattr(args, "require_approved", False)),
                    expected_updated_at=getattr(args, "expected_updated_at", None),
                    actor=actor,
                )
                if json_mode:
                    _print_json(issue)
                else:
                    _print_issue_detail_human(issue)
                return 0

            if handler == "type":
                issue = store.update_issue(
                    args.issue_number,
                    issue_type=args.issue_type,
                    expected_updated_at=getattr(args, "expected_updated_at", None),
                    actor=actor,
                )
                if json_mode:
                    _print_json(issue)
                else:
                    _print_issue_detail_human(issue)
                return 0

            if handler == "close":
                issue = store.close_issue(
                    args.issue_number,
                    require_checklist_complete=bool(getattr(args, "require_checklist_complete", False)),
                    require_green_verify=bool(getattr(args, "require_green_verify", False)),
                    require_approved=bool(getattr(args, "require_approved", False)),
                    actor=actor,
                )
                if json_mode:
                    _print_json(issue)
                else:
                    _print_issue_detail_human(issue)
                return 0

            if handler == "reopen":
                issue = store.reopen_issue(args.issue_number, actor=actor)
                if json_mode:
                    _print_json(issue)
                else:
                    _print_issue_detail_human(issue)
                return 0

            if handler == "clone":
                issue = store.clone_issue(args.issue_number, summary=args.summary, actor=explicit_actor)
                if json_mode:
                    _print_json(issue)
                else:
                    _print_issue_detail_human(issue)
                return 0

            if handler == "archive":
                issue = store.archive_issue(args.issue_number, actor=actor)
                if json_mode:
                    _print_json(issue)
                else:
                    _print_issue_detail_human(issue)
                return 0

            if handler == "restore":
                issue = store.restore_issue(args.issue_number, actor=actor)
                if json_mode:
                    _print_json(issue)
                else:
                    _print_issue_detail_human(issue)
                return 0

            if handler == "delete":
                if not args.yes:
                    raise ValidationError("Confirmation required: pass --yes to delete an issue.")
                res = store.delete_issue(args.issue_number, actor=actor)
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(f"Deleted issue #{res['number']}.\n")
                return 0

            if handler == "link_add":
                rel = store.add_relationship(
                    args.issue_number, args.relation_type, args.target_number, actor=actor
                )
                if json_mode:
                    _print_json(rel)
                else:
                    sys.stdout.write(
                        f"Added relationship [{rel['id']}]: #{rel['source_number']} {rel['relation_type']} {rel['target_display_id']}\n"
                    )
                return 0

            if handler == "link_remove":
                res = store.remove_relationship(
                    args.issue_number,
                    relationship_id=args.relationship_id,
                    relation_type=args.relation_type,
                    target_number=args.target_number,
                    actor=actor,
                )
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(f"Removed relationship [{res['id']}].\n")
                return 0

            if handler == "link_list":
                rels = store.list_relationships(args.issue_number)
                num = parse_issue_number(args.issue_number)
                if json_mode:
                    _print_json({"issue_number": num, "relationships": rels})
                else:
                    sys.stdout.write(f"Relationships for #{num} ({len(rels)}):\n")
                    for rel in rels:
                        sys.stdout.write(
                            f"  [{rel['id']}] {rel['relation_type']} {rel['target_display_id']} "
                            f"({rel['target_summary']}) [{rel['target_status']}] ({format_timestamp_seconds(rel.get('created_at'))})\n"
                        )
                return 0

            if handler == "label_list":
                labels = store.list_labels()
                if json_mode:
                    _print_json({"labels": labels})
                else:
                    sys.stdout.write(f"Labels ({len(labels)}):\n")
                    for lbl in labels:
                        sys.stdout.write(f"  {lbl['name']} ({lbl['color']}) — {lbl['issue_count']} issues\n")
                return 0

            if handler == "label_create":
                lbl = store.create_label(args.name, color=args.color)
                if json_mode:
                    _print_json(lbl)
                else:
                    sys.stdout.write(f"Created label '{lbl['name']}' ({lbl['color']}).\n")
                return 0

            if handler == "label_rename":
                lbl = store.rename_label(args.old_name, args.new_name, color=args.color, actor=actor)
                if json_mode:
                    _print_json(lbl)
                else:
                    sys.stdout.write(f"Updated label '{lbl['name']}' ({lbl['color']}).\n")
                return 0

            if handler == "label_delete":
                if not args.yes:
                    raise ValidationError("Confirmation required: pass --yes to delete a label.")
                res = store.delete_label(args.name, actor=actor)
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(f"Deleted label '{res['name']}'.\n")
                return 0

            if handler == "bulk_update":
                if args.unassign and args.assignee is not None:
                    raise ValidationError("Cannot combine --assignee and --unassign.")
                if args.clear_labels and args.set_labels is not None:
                    raise ValidationError("Cannot combine --set-labels and --clear-labels.")
                if getattr(args, "clear_scopes", False) and getattr(args, "file_scopes", None) is not None:
                    raise ValidationError("Cannot combine --scope and --clear-scopes.")
                assignee_arg = ...
                if args.unassign:
                    assignee_arg = None
                elif args.assignee is not None:
                    assignee_arg = args.assignee
                set_lbls: list[str] | None = None
                if args.clear_labels:
                    set_lbls = []
                elif args.set_labels is not None:
                    set_lbls = normalize_label_list(args.set_labels)
                res = store.bulk_update(
                    args.issue_numbers,
                    status=args.status,
                    priority=args.priority,
                    issue_type=args.issue_type,
                    assignee=assignee_arg,
                    add_labels=args.add_label,
                    remove_labels=args.remove_label,
                    set_labels=set_lbls,
                    actor=actor,
                )
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(
                        f"Bulk updated {res['affected_count']} issues: {', '.join(f'#{n}' for n in res['issue_numbers'])}\n"
                    )
                return 0

            if handler == "bulk_delete":
                if not args.yes:
                    raise ValidationError("Confirmation required: pass --yes to bulk delete issues.")
                res = store.bulk_delete(args.issue_numbers, actor=actor)
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(
                        f"Bulk deleted {res['affected_count']} issues: {', '.join(f'#{n}' for n in res['issue_numbers'])}\n"
                    )
                return 0

            if handler == "comment_add":
                target_status = _validate_optional_status(args.status)
                use_editor = bool(getattr(args, "editor", False))
                body_sources = sum(
                    bool(x) for x in (args.body is not None, args.body_file is not None, args.stdin, use_editor)
                )
                if body_sources > 1:
                    raise ValidationError("Specify only one comment body source (inline, file, stdin, or --editor).")
                preloaded_atts = _validate_readable_files(args.attach, label="Attachment")
                _prevalidate_cli_comment_status(store, args.issue_number, target_status)
                raw_body = _read_text_source(
                    args.body,
                    args.body_file,
                    args.stdin,
                    "comment body",
                    use_editor=use_editor,
                    editor_cmd=getattr(args, "editor_cmd", None),
                )
                trace_kw, _ = _resolve_cli_comment_traceability(args, partial=False)
                cmt_tags = normalize_comment_tags(args.comment_tags) if getattr(args, "comment_tags", None) else []
                diff_html = ""
                if bool(getattr(args, "diff_stat", False)):
                    dstat = inspect_git_diff_stat(repo_path=getattr(args, "git_repo", None))
                    diff_html = format_diff_stat_html(dstat)
                uploaded_assets = []
                eff_actor = _resolve_comment_actor(args.author, actor) or actor
                try:
                    imgs_html = _build_embedded_images_html(
                        store, args.image, args.image_url, args.image_alt, uploaded_asset_ids=uploaded_assets
                    )
                    extra_html = "\n\n".join(x for x in (imgs_html, diff_html) if x)
                    full_body = _combine_rich_text_and_images(raw_body, extra_html)
                    allow_sec = bool(getattr(args, "allow_secrets", False))
                    redact_sec = bool(getattr(args, "redact_secrets", False))
                    if args.sync_point:
                        cmt = store.sync_comment(
                            args.issue_number,
                            full_body,
                            replace_latest=False,
                            author=eff_actor,
                            tags=cmt_tags,
                            allow_secrets=allow_sec,
                            redact_secrets=redact_sec,
                            **trace_kw,
                        )
                    else:
                        cmt = store.add_comment(
                            args.issue_number,
                            full_body,  # type: ignore[arg-type]
                            author=eff_actor,
                            tags=cmt_tags,
                            allow_secrets=allow_sec,
                            redact_secrets=redact_sec,
                            **trace_kw,
                        )
                    cmt = _finalize_comment_attachments_and_status(
                        store,
                        args.issue_number,
                        cmt,
                        rem_att_ids=[],
                        preloaded_atts=preloaded_atts,
                        eff_actor=eff_actor,
                        target_status=target_status,
                        allow_secrets=allow_sec,
                        redact_secrets=redact_sec,
                    )
                except Exception:
                    store.delete_orphan_assets(uploaded_assets)
                    raise
                if json_mode:
                    _print_json(cmt)
                else:
                    c_uid = cmt.get("display_id") or f"C-{cmt['id']}"
                    sys.stdout.write(
                        f"[{c_uid}] Comment #{cmt['id']} added to #{cmt['issue_number']} by {cmt['author']} ({format_timestamp_seconds(cmt['created_at'])}):\n"
                    )
                    trace_line = _format_comment_traceability_line(cmt)
                    if trace_line:
                        sys.stdout.write(f"  {trace_line}\n")
                    sys.stdout.write(f"{render_rich_html_for_cli(cmt['body'])}\n")
                    for catt in cmt.get("attachments", []):
                        sys.stdout.write(f"  [Attachment #{catt['id']}] {catt['filename']}\n")
                return 0

            if handler == "comment_list":
                disp_mode, osc8, _surf = _resolve_display_context(getattr(args, "display", DEFAULT_DISPLAY_MODE))
                if args.issue_number is not None and args.issue_filter is not None:
                    raise ValidationError("Specify either positional <issue_number> or --issue, not both.")
                if args.all_comments and (args.issue_number is not None or args.issue_filter is not None):
                    raise ValidationError("Cannot combine --all with an issue number filter.")
                target_issue_raw = args.issue_number if args.issue_number is not None else args.issue_filter
                filter_tags = normalize_comment_tags(args.comment_tags) if getattr(args, "comment_tags", None) else []
                has_query = bool(filter_tags) or any(
                    v is not None and v != ""
                    for v in (args.page, args.per_page, args.author, args.search, args.sort_order)
                )
                if target_issue_raw is not None and not has_query and not args.all_comments:
                    num = parse_issue_number(target_issue_raw)
                    cmts = store.list_comments(num)
                    total = len(cmts)
                    payload: dict[str, Any] = {
                        "issue_number": num,
                        "items": cmts,
                        "comments": cmts,
                        "total": total,
                        "page": 1,
                        "per_page": max(total, 1),
                        "total_pages": 1,
                        "has_prev": False,
                        "has_next": False,
                        "first_page": 1,
                        "prev_page": None,
                        "next_page": None,
                        "last_page": 1,
                        "sort_order": "asc",
                    }
                else:
                    payload = store.list_comments_paginated(
                        issue_number=target_issue_raw,
                        page=args.page or 1,
                        per_page=args.per_page or 10,
                        author=args.author,
                        search=args.search,
                        tags=filter_tags or None,
                        sort_order=args.sort_order,
                        include_archived=bool(args.include_archived),
                    )
                attach_http_urls_to_media(payload, _get_live_server_url(store.data_dir))
                opened = _maybe_open_images(payload, open_images=bool(getattr(args, "open_images", False)))
                if json_mode:
                    if opened:
                        payload["opened_images"] = opened
                    _print_json(payload)
                else:
                    cmts_out = payload["items"]
                    scope_label = f"for #{payload['issue_number']}" if payload["issue_number"] is not None else "(All Issues)"
                    sys.stdout.write(
                        f"Comments {scope_label} "
                        f"(Page {payload['page']} of {payload['total_pages']}, showing {len(cmts_out)} of {payload['total']} total):\n"
                    )
                    if not cmts_out:
                        sys.stdout.write("  No matching comments found.\n")
                    for c in cmts_out:
                        if disp_mode in ("markdown", "ide"):
                            sys.stdout.write("\n" + _format_comment_markdown_card(c, include_issue_header=(payload["issue_number"] is None)) + "\n")
                            continue
                        edited = f" [edited {format_timestamp_seconds(c['updated_at'])}]" if c.get("is_edited") else ""
                        c_uid = c.get("display_id") or f"C-{c['id']}"
                        issue_ctx = ""
                        if payload["issue_number"] is None:
                            i_st = c.get("issue_status") or "unknown"
                            i_sum = c.get("issue_summary") or ""
                            issue_ctx = f" on #{c['issue_number']} [{i_st}] {i_sum} —"
                        sys.stdout.write(
                            f"  [{c_uid}] Comment #{c['id']}{issue_ctx} by {c['author']} ({format_timestamp_seconds(c['created_at'])}){edited}:\n"
                        )
                        trace_line = _format_comment_traceability_line(c)
                        if trace_line:
                            sys.stdout.write(f"    {trace_line}\n")
                        for line in render_rich_html_for_cli(
                            c["body"],
                            media_items=c.get("images") or [],
                            display_mode=disp_mode,
                            osc8=osc8,
                        ).splitlines() or [""]:
                            sys.stdout.write(f"    {line}\n")
                        for catt in c.get("attachments", []):
                            catt_link = f" -> {catt['file_url']}" if catt.get("file_url") else ""
                            sys.stdout.write(f"    [Attachment #{catt['id']}] {catt['filename']}{catt_link}\n")
                return 0

            if handler == "comment_show":
                disp_mode, osc8, _surf = _resolve_display_context(getattr(args, "display", DEFAULT_DISPLAY_MODE))
                if args.comment_id is None:
                    cmt = store.get_comment_by_id(args.target)
                else:
                    cmt = store.get_comment(args.target, args.comment_id)
                attach_http_urls_to_media(cmt, _get_live_server_url(store.data_dir))
                opened = _maybe_open_images(cmt, open_images=bool(getattr(args, "open_images", False)))
                if json_mode:
                    if opened:
                        cmt["opened_images"] = opened
                    _print_json(cmt)
                else:
                    if disp_mode in ("markdown", "ide"):
                        sys.stdout.write(_format_comment_markdown_card(cmt, include_issue_header=True) + "\n")
                    else:
                        edited = f" [edited {format_timestamp_seconds(cmt['updated_at'])}]" if cmt.get("is_edited") else ""
                        c_uid = cmt.get("display_id") or f"C-{cmt['id']}"
                        st_ctx = f" [{cmt['issue_status']}]" if cmt.get("issue_status") else ""
                        sys.stdout.write(
                            f"[{c_uid}] Comment #{cmt['id']} on #{cmt['issue_number']}{st_ctx} by {cmt['author']} ({format_timestamp_seconds(cmt['created_at'])}){edited}:\n"
                        )
                        trace_line = _format_comment_traceability_line(cmt)
                        if trace_line:
                            sys.stdout.write(f"  {trace_line}\n")
                        sys.stdout.write(
                            f"{render_rich_html_for_cli(cmt['body'], media_items=cmt.get('images') or [], display_mode=disp_mode, osc8=osc8)}\n"
                        )
                        for catt in cmt.get("attachments", []):
                            catt_link = f" -> {catt['file_url']}" if catt.get("file_url") else ""
                            sys.stdout.write(f"  [Attachment #{catt['id']}] {catt['filename']}{catt_link}\n")
                return 0

            if handler in ("comment_edit", "comment_append"):
                target_status = _validate_optional_status(args.status)
                is_append = handler == "comment_append" or bool(getattr(args, "append", False))
                use_editor = bool(getattr(args, "editor", False))
                body_sources = sum(
                    bool(x) for x in (args.body is not None, args.body_file is not None, args.stdin, use_editor)
                )
                if body_sources > 1:
                    raise ValidationError("Specify only one comment body source (inline, file, stdin, or --editor).")
                preloaded_atts = _validate_readable_files(args.attach, label="Attachment")
                rem_att_ids = _parse_unique_attachment_ids(getattr(args, "remove_attachment", None))
                trace_kw, has_trace = _resolve_cli_comment_traceability(args, partial=True)
                raw_edit_tags = getattr(args, "comment_tags", None)
                edit_tags_arg: Any = normalize_comment_tags(raw_edit_tags) if raw_edit_tags is not None else ...
                has_tags_change = raw_edit_tags is not None
                want_diff_stat = bool(getattr(args, "diff_stat", False))
                has_media_inputs = bool(args.image or args.image_url or preloaded_atts or want_diff_stat)
                has_any_change = bool(
                    args.body is not None
                    or args.body_file is not None
                    or args.stdin
                    or use_editor
                    or has_media_inputs
                    or rem_att_ids
                    or args.sync_point
                    or target_status is not None
                    or has_trace
                    or has_tags_change
                )
                if is_append and not has_any_change:
                    raise ValidationError(
                        "Provide comment body, image, attachment, traceability metadata, sync-point, or status update to append."
                    )
                if handler == "comment_edit" and not has_any_change:
                    raise ValidationError(
                        "Provide comment body, image, attachment changes, traceability metadata, sync-point, or status update."
                    )
                existing_cmt = store.get_comment(args.issue_number, args.comment_id)
                _prevalidate_cli_comment_status(store, args.issue_number, target_status)
                existing_cmt_att_ids = {int(a["id"]) for a in existing_cmt.get("attachments", [])}
                for att_id in rem_att_ids:
                    if att_id not in existing_cmt_att_ids:
                        raise NotFoundError(
                            f"Attachment #{att_id} not found on comment #{existing_cmt['id']} of issue #{existing_cmt['issue_number']}."
                        )
                raw_body = _read_text_source(
                    args.body,
                    args.body_file,
                    args.stdin,
                    "comment body",
                    use_editor=use_editor,
                    editor_cmd=getattr(args, "editor_cmd", None),
                    editor_initial=(
                        ""
                        if is_append or not use_editor
                        else render_rich_html_for_cli(existing_cmt.get("body", ""))
                    ),
                )
                uploaded_assets = []
                eff_actor = _resolve_comment_actor(args.author, actor) or actor
                try:
                    imgs_html = _build_embedded_images_html(
                        store, args.image, args.image_url, args.image_alt, uploaded_asset_ids=uploaded_assets
                    )
                    diff_html = ""
                    if want_diff_stat:
                        diff_html = format_diff_stat_html(inspect_git_diff_stat(repo_path=getattr(args, "git_repo", None)))
                    extra_html = "\n\n".join(x for x in (imgs_html, diff_html) if x)
                    has_text_or_img = raw_body is not None or bool(extra_html)
                    allow_sec = bool(getattr(args, "allow_secrets", False))
                    redact_sec = bool(getattr(args, "redact_secrets", False))
                    if is_append:
                        if has_text_or_img:
                            append_body = _combine_rich_text_and_images(raw_body, extra_html)
                            cmt = store.append_comment(
                                args.issue_number,
                                args.comment_id,
                                append_body,  # type: ignore[arg-type]
                                actor=eff_actor,
                                as_sync_point=bool(args.sync_point),
                                tags=edit_tags_arg,
                                allow_secrets=allow_sec,
                                redact_secrets=redact_sec,
                                **trace_kw,
                            )
                        elif args.sync_point:
                            cmt = store.sync_comment(
                                args.issue_number,
                                None,
                                comment_id=existing_cmt["id"],
                                author=eff_actor,
                                tags=edit_tags_arg,
                                allow_secrets=allow_sec,
                                redact_secrets=redact_sec,
                                **trace_kw,
                            )
                        elif preloaded_atts or rem_att_ids or has_trace or has_tags_change:
                            cmt = store.update_comment(
                                args.issue_number,
                                args.comment_id,
                                None if (has_trace or has_tags_change) else existing_cmt["body"],
                                actor=eff_actor,
                                tags=edit_tags_arg,
                                allow_secrets=allow_sec or not (has_trace or has_tags_change),
                                redact_secrets=redact_sec,
                                **trace_kw,
                            )
                        else:
                            cmt = existing_cmt
                    else:
                        if not has_text_or_img:
                            if args.sync_point:
                                cmt = store.sync_comment(
                                    args.issue_number,
                                    None,
                                    comment_id=existing_cmt["id"],
                                    author=eff_actor,
                                    tags=edit_tags_arg,
                                    allow_secrets=allow_sec,
                                    redact_secrets=redact_sec,
                                    **trace_kw,
                                )
                            elif preloaded_atts or rem_att_ids or has_trace or has_tags_change:
                                cmt = store.update_comment(
                                    args.issue_number,
                                    args.comment_id,
                                    None if (has_trace or has_tags_change) else existing_cmt["body"],
                                    actor=eff_actor,
                                    tags=edit_tags_arg,
                                    allow_secrets=allow_sec or not (has_trace or has_tags_change),
                                    redact_secrets=redact_sec,
                                    **trace_kw,
                                )
                            else:
                                cmt = existing_cmt
                        else:
                            if extra_html and raw_body is None:
                                body_arg: str | None = f"{existing_cmt['body']}\n\n{extra_html}"
                            else:
                                body_arg = _combine_rich_text_and_images(raw_body, extra_html)
                            if args.sync_point:
                                cmt = store.sync_comment(
                                    args.issue_number,
                                    body_arg,
                                    comment_id=existing_cmt["id"],
                                    author=eff_actor,
                                    tags=edit_tags_arg,
                                    allow_secrets=allow_sec,
                                    redact_secrets=redact_sec,
                                    **trace_kw,
                                )
                            else:
                                cmt = store.update_comment(
                                    args.issue_number,
                                    args.comment_id,
                                    body_arg,
                                    actor=eff_actor,
                                    tags=edit_tags_arg,
                                    allow_secrets=allow_sec,
                                    redact_secrets=redact_sec,
                                    **trace_kw,
                                )
                    cmt = _finalize_comment_attachments_and_status(
                        store,
                        args.issue_number,
                        cmt,
                        rem_att_ids=rem_att_ids,
                        preloaded_atts=preloaded_atts,
                        eff_actor=eff_actor,
                        target_status=target_status,
                        allow_secrets=allow_sec,
                        redact_secrets=redact_sec,
                    )
                except Exception:
                    store.delete_orphan_assets(uploaded_assets)
                    raise
                if json_mode:
                    _print_json(cmt)
                else:
                    c_uid = cmt.get("display_id") or f"C-{cmt['id']}"
                    sys.stdout.write(
                        f"[{c_uid}] Comment #{cmt['id']} on #{cmt['issue_number']} updated ({format_timestamp_seconds(cmt['updated_at'])}):\n"
                    )
                    trace_line = _format_comment_traceability_line(cmt)
                    if trace_line:
                        sys.stdout.write(f"  {trace_line}\n")
                    sys.stdout.write(f"{render_rich_html_for_cli(cmt['body'])}\n")
                    for catt in cmt.get("attachments", []):
                        sys.stdout.write(f"  [Attachment #{catt['id']}] {catt['filename']}\n")
                return 0

            if handler == "comment_sync":
                if args.comment_id is not None and args.replace_latest:
                    raise ValidationError("Cannot combine --comment-id and --replace-latest.")
                target_status = _validate_optional_status(args.status)
                use_editor = bool(getattr(args, "editor", False))
                body_sources = sum(
                    bool(x) for x in (args.body is not None, args.body_file is not None, args.stdin, use_editor)
                )
                if body_sources > 1:
                    raise ValidationError("Specify only one comment body source (inline, file, stdin, or --editor).")
                preloaded_atts = _validate_readable_files(args.attach, label="Attachment")
                rem_att_ids = _parse_unique_attachment_ids(args.remove_attachment)
                sync_existing_cmt: dict[str, Any] | None = None
                if args.comment_id is not None:
                    sync_existing_cmt = store.get_comment(args.issue_number, args.comment_id)
                elif args.replace_latest:
                    ctx = store.get_issue_context(args.issue_number)
                    sync_existing_cmt = ctx.get("latest_sync_point")
                    if rem_att_ids and sync_existing_cmt is None:
                        raise ValidationError(
                            "--remove-attachment with --replace-latest requires an existing [SYNC-POINT] comment."
                        )
                else:
                    store.get_issue(args.issue_number)
                    if rem_att_ids:
                        raise ValidationError(
                            "--remove-attachment with `comment sync` requires --comment-id or --replace-latest."
                        )
                _prevalidate_cli_comment_status(store, args.issue_number, target_status)
                if rem_att_ids and sync_existing_cmt is not None:
                    existing_sync_att_ids = {int(a["id"]) for a in sync_existing_cmt.get("attachments", [])}
                    for att_id in rem_att_ids:
                        if att_id not in existing_sync_att_ids:
                            raise NotFoundError(
                                f"Attachment #{att_id} not found on comment #{sync_existing_cmt['id']} of issue #{sync_existing_cmt['issue_number']}."
                            )
                raw_body = _read_text_source(
                    args.body,
                    args.body_file,
                    args.stdin,
                    "comment body",
                    use_editor=use_editor,
                    editor_cmd=getattr(args, "editor_cmd", None),
                    editor_initial=(
                        render_rich_html_for_cli(sync_existing_cmt.get("body", ""))
                        if use_editor and sync_existing_cmt is not None
                        else ""
                    ),
                )
                is_sync_update = sync_existing_cmt is not None
                trace_kw, _ = _resolve_cli_comment_traceability(args, partial=is_sync_update)
                raw_sync_tags = getattr(args, "comment_tags", None)
                sync_tags_arg: Any = normalize_comment_tags(raw_sync_tags) if raw_sync_tags is not None else ...
                diff_html = ""
                if bool(getattr(args, "diff_stat", False)):
                    diff_html = format_diff_stat_html(inspect_git_diff_stat(repo_path=getattr(args, "git_repo", None)))
                uploaded_assets = []
                eff_actor = _resolve_comment_actor(args.author, actor) or actor
                try:
                    imgs_html = _build_embedded_images_html(
                        store, args.image, args.image_url, args.image_alt, uploaded_asset_ids=uploaded_assets
                    )
                    extra_html = "\n\n".join(x for x in (imgs_html, diff_html) if x)
                    if (
                        (args.comment_id is not None or (args.replace_latest and sync_existing_cmt is not None))
                        and raw_body is None
                        and not extra_html
                    ):
                        sync_body: str | None = None
                    elif sync_existing_cmt is not None and raw_body is None and extra_html:
                        sync_body = f"{sync_existing_cmt['body']}\n\n{extra_html}"
                    else:
                        sync_body = _combine_rich_text_and_images(raw_body, extra_html)
                    allow_sec = bool(getattr(args, "allow_secrets", False))
                    redact_sec = bool(getattr(args, "redact_secrets", False))
                    eff_sync_cid = (
                        args.comment_id
                        if args.comment_id is not None
                        else (sync_existing_cmt["id"] if (args.replace_latest and sync_existing_cmt is not None and sync_body is None) else None)
                    )
                    cmt = store.sync_comment(
                        args.issue_number,
                        sync_body,
                        comment_id=eff_sync_cid,
                        replace_latest=bool(args.replace_latest) and eff_sync_cid is None,
                        author=eff_actor,
                        tags=sync_tags_arg,
                        allow_secrets=allow_sec,
                        redact_secrets=redact_sec,
                        **trace_kw,
                    )
                    cmt = _finalize_comment_attachments_and_status(
                        store,
                        args.issue_number,
                        cmt,
                        rem_att_ids=rem_att_ids,
                        preloaded_atts=preloaded_atts,
                        eff_actor=eff_actor,
                        target_status=target_status,
                        allow_secrets=allow_sec,
                        redact_secrets=redact_sec,
                    )
                except Exception:
                    store.delete_orphan_assets(uploaded_assets)
                    raise
                if json_mode:
                    _print_json(cmt)
                else:
                    action_word = "updated" if cmt.get("is_edited") else "added"
                    c_uid = cmt.get("display_id") or f"C-{cmt['id']}"
                    ts_disp = format_timestamp_seconds(cmt["updated_at"] if cmt.get("is_edited") else cmt["created_at"])
                    sys.stdout.write(
                        f"[{c_uid}] Sync-point comment #{cmt['id']} {action_word} on #{cmt['issue_number']} ({ts_disp}):\n"
                    )
                    trace_line = _format_comment_traceability_line(cmt)
                    if trace_line:
                        sys.stdout.write(f"  {trace_line}\n")
                    sys.stdout.write(f"{render_rich_html_for_cli(cmt['body'])}\n")
                    for catt in cmt.get("attachments", []):
                        sys.stdout.write(f"  [Attachment #{catt['id']}] {catt['filename']}\n")
                return 0

            if handler == "comment_delete":
                if not args.yes:
                    raise ValidationError("Confirmation required: pass --yes to delete a comment.")
                res = store.delete_comment(args.issue_number, args.comment_id, actor=actor)
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(f"Deleted comment #{res['id']} on issue #{res['issue_number']}.\n")
                return 0

            if handler == "attachment_add":
                loaded = _validate_readable_files([args.file_path], label="Attachment")
                p, data = loaded[0]
                att = store.add_attachment(
                    args.issue_number,
                    data,
                    p.name,
                    description=args.description or "",
                    comment_id=args.comment_id,
                    allow_secrets=bool(getattr(args, "allow_secrets", False)),
                    redact_secrets=bool(getattr(args, "redact_secrets", False)),
                    actor=actor,
                )
                if json_mode:
                    _print_json(att)
                else:
                    scope_note = f" (comment #{att['comment_id']})" if att.get("comment_id") is not None else ""
                    sys.stdout.write(
                        f"Attachment #{att['id']} added to #{att['issue_number']}{scope_note}: "
                        f"{att['filename']} ({att['mime_type']}, {att['size_bytes']} bytes)\n"
                    )
                return 0

            if handler == "attachment_list":
                num = parse_issue_number(args.issue_number)
                atts = store.list_attachments(num, comment_id=args.comment_id)
                if json_mode:
                    _print_json({"issue_number": num, "attachments": atts})
                else:
                    sys.stdout.write(f"Attachments for #{num} ({len(atts)}):\n")
                    for att in atts:
                        scope_note = f" [comment #{att['comment_id']}]" if att.get("comment_id") is not None else ""
                        desc_note = f" — {att['description']}" if att.get("description") else ""
                        att_ts = format_timestamp_seconds(att.get("created_at"))
                        sys.stdout.write(
                            f"  [{att['id']}] {att['filename']} ({att['mime_type']}, {att['size_bytes']} bytes, {att_ts}){scope_note}{desc_note}\n"
                        )
                return 0

            if handler == "attachment_download":
                file_path, meta = store.get_attachment(args.issue_number, args.attachment_id)
                if args.output is not None:
                    if not str(args.output).strip():
                        raise ValidationError("--output path cannot be empty or whitespace-only.")
                    out_p = Path(args.output)
                    try:
                        is_dir = (out_p.exists() and out_p.is_dir()) or str(args.output).endswith(("/", "\\"))
                    except OSError as exc:
                        raise ValidationError(f"Invalid output path '{args.output}': {exc}") from exc
                    dest = (out_p / meta["filename"]) if is_dir else out_p
                else:
                    dest = Path.cwd() / meta["filename"]
                try:
                    if dest.exists() and dest.is_dir():
                        raise ValidationError(f"Output destination is an existing directory: {dest}")
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(file_path.read_bytes())
                except ValidationError:
                    raise
                except OSError as exc:
                    raise ValidationError(f"Failed to write downloaded attachment to '{dest}': {exc}") from exc
                res = {
                    "downloaded": True,
                    "id": meta["id"],
                    "issue_number": meta["issue_number"],
                    "filename": meta["filename"],
                    "mime_type": meta["mime_type"],
                    "size_bytes": meta["size_bytes"],
                    "sha256": meta["sha256"],
                    "output": str(dest),
                }
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(
                        f"Downloaded attachment #{meta['id']} ({meta['filename']}, {meta['size_bytes']} bytes) to {dest}\n"
                    )
                return 0

            if handler == "attachment_remove":
                res = store.remove_attachment(args.issue_number, args.attachment_id, actor=actor)
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(
                        f"Removed attachment #{res['id']} ({res['filename']}) from issue #{res['issue_number']}.\n"
                    )
                return 0

            if handler == "history":
                num = parse_issue_number(args.issue_number)
                events = store.get_activity_log(num)
                if json_mode:
                    _print_json({"issue_number": num, "activity": events})
                else:
                    sys.stdout.write(f"Activity history for #{num} ({len(events)}):\n")
                    for ev in events:
                        sys.stdout.write(
                            f"  [{ev['id']}] {format_timestamp_seconds(ev['created_at'])} {ev['event_type']} by {ev['actor']}: {ev['summary']}\n"
                        )
                return 0

            if handler == "export":
                if sum(bool(x) for x in (args.archived_only, args.include_archived, args.exclude_archived)) > 1:
                    raise ValidationError("Cannot combine --exclude-archived, --include-archived, and --archived-only.")
                if args.output is not None and not str(args.output).strip():
                    raise ValidationError("--output path cannot be empty or whitespace-only.")
                filter_kwargs: dict[str, Any] = {
                    "status": args.status,
                    "priority": args.priority,
                    "issue_type": args.issue_type,
                    "labels": args.labels,
                    "assignee": args.assignee,
                    "reporter": args.reporter,
                    "milestone": args.milestone,
                    "created_from": args.created_from,
                    "created_to": args.created_to,
                    "updated_from": args.updated_from,
                    "updated_to": args.updated_to,
                    "search": args.search,
                    "ready_only": bool(getattr(args, "ready_only", False)),
                    "parent_number": getattr(args, "parent_number", None),
                    "sort_by": args.sort_by,
                    "sort_order": args.sort_order,
                }
                if args.archived_only:
                    filter_kwargs["archived_only"] = True
                if args.include_archived:
                    filter_kwargs["include_archived"] = True
                if args.exclude_archived:
                    filter_kwargs["include_archived"] = False
                fmt_clean = cast(Literal["json", "csv", "markdown"], validate_enum(args.fmt, VALID_EXPORT_FORMATS, "format"))
                exported = export_issues(
                    store,
                    fmt=fmt_clean,
                    issue_number=args.issue,
                    filter_kwargs=filter_kwargs,
                )
                if args.output is not None:
                    out_path = Path(args.output)
                    try:
                        if out_path.exists() and out_path.is_dir():
                            raise ValidationError(f"Export output path is an existing directory: {out_path}")
                        out_path.parent.mkdir(parents=True, exist_ok=True)
                        out_path.write_text(exported, encoding="utf-8")
                    except ValidationError:
                        raise
                    except OSError as exc:
                        raise ValidationError(f"Failed to write export output to '{out_path}': {exc}") from exc
                    if json_mode:
                        _print_json({"exported": True, "format": fmt_clean, "output": str(out_path)})
                    else:
                        sys.stdout.write(f"Exported ({fmt_clean}) to {out_path}\n")
                else:
                    if json_mode and fmt_clean != "json":
                        _print_json({"format": fmt_clean, "content": exported})
                    else:
                        sys.stdout.write(exported + ("" if exported.endswith("\n") else "\n"))
                return 0

            if handler == "import":
                if args.stdin and args.path is not None:
                    raise ValidationError("Provide either an import JSON file path or --stdin, not both.")
                if args.stdin:
                    try:
                        raw_payload = sys.stdin.read()
                    except UnicodeDecodeError as exc:
                        raise ValidationError("Import stdin payload is not valid UTF-8.") from exc
                    except OSError as exc:
                        raise ValidationError(f"Failed to read import payload from stdin: {exc}") from exc
                elif args.path is not None:
                    p = Path(args.path)
                    try:
                        if p.is_dir():
                            raise ValidationError(f"Import path is a directory, expected a JSON file: {args.path}")
                        if not p.is_file():
                            raise ValidationError(f"Import file not found: {args.path}")
                        raw_payload = p.read_text(encoding="utf-8")
                    except ValidationError:
                        raise
                    except UnicodeDecodeError as exc:
                        raise ValidationError(f"Import file is not valid UTF-8: {args.path}") from exc
                    except OSError as exc:
                        raise ValidationError(f"Failed to read import file '{args.path}': {exc}") from exc
                else:
                    raise ValidationError("Provide an import JSON file path or pass --stdin.")
                res = import_issues_json(store, raw_payload, actor=explicit_actor)
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(
                        f"Imported {res['imported_count']} issues: {', '.join(f'#{n}' for n in res['imported_numbers'])}\n"
                    )
                return 0

            if handler == "next":
                eff_per_page = args.limit if args.limit is not None else args.per_page
                res = store.list_ready_issues(
                    page=args.page,
                    per_page=eff_per_page,
                    issue_type=args.issue_type,
                    priority=args.priority,
                    labels=args.labels,
                    assignee=args.assignee,
                    milestone=args.milestone,
                    search=args.search,
                    avoid_scope_conflicts=bool(getattr(args, "avoid_scope_conflicts", False)),
                )
                if json_mode:
                    _print_json(res)
                else:
                    _print_paginated_list_human(res)
                return 0

            if handler == "claim":
                if args.claim_next and args.issue_number is not None:
                    raise ValidationError("Cannot combine an explicit issue number with --next.")
                if not args.claim_next and args.issue_number is None:
                    raise ValidationError("Specify an issue number or pass --next.")
                if args.claim_next:
                    if args.force:
                        raise ValidationError("--force is only valid when claiming an explicit issue number.")
                    issue = store.claim_next_issue(
                        actor=actor,
                        issue_type=args.issue_type,
                        priority=args.priority,
                        labels=args.labels,
                        milestone=args.milestone,
                        ttl=getattr(args, "ttl", None),
                        avoid_scope_conflicts=bool(getattr(args, "avoid_scope_conflicts", False)),
                    )
                else:
                    issue = store.claim_issue(
                        args.issue_number,
                        actor=actor,
                        force=bool(args.force),
                        ttl=getattr(args, "ttl", None),
                        strict_scopes=bool(getattr(args, "strict_scopes", False)),
                    )
                if json_mode:
                    _print_json(issue)
                else:
                    _print_issue_detail_human(issue)
                return 0

            if handler == "heartbeat":
                issue = store.heartbeat_issue(args.issue_number, ttl=args.ttl, actor=actor)
                if json_mode:
                    _print_json(issue)
                else:
                    sys.stdout.write(
                        f"Heartbeat renewed on {issue['display_id']} by {actor} "
                        f"(expires {format_timestamp_seconds(issue.get('claim_expires_at'))}).\n"
                    )
                return 0

            if handler == "reap_stale":
                res = store.reap_stale_claims(
                    dry_run=bool(args.dry_run),
                    reset_status=args.reset_status,
                    actor=actor,
                )
                if json_mode:
                    _print_json(res)
                else:
                    mode_lbl = "Dry-run stale claims" if res["dry_run"] else "Reaped stale claims"
                    sys.stdout.write(
                        f"{mode_lbl}: {res['stale_count']} stale, {res['reaped_count']} reaped "
                        f"(reset_status={res['reset_status']})\n"
                    )
                    for item in res.get("items") or []:
                        sys.stdout.write(
                            f"  {item['display_id']} claimed_by={item.get('claimed_by')} "
                            f"expired_at={format_timestamp_seconds(item.get('claim_expires_at'))} — {item['summary']}\n"
                        )
                return 0

            if handler == "repo_issue":
                if args.ensure:
                    ens = store.ensure_repo_issue(
                        summary=args.summary,
                        description=args.description,
                        actor=explicit_actor,
                    )
                    payload_repo: dict[str, Any] = {
                        "ok": True,
                        "exists": True,
                        "created": bool(ens["created"]),
                        "issue": ens["issue"],
                    }
                else:
                    found_repo = store.get_repo_issue()
                    payload_repo = {"ok": True, "exists": found_repo is not None, "created": False, "issue": found_repo}
                if json_mode:
                    _print_json(payload_repo)
                else:
                    if payload_repo["issue"] is None:
                        sys.stdout.write(
                            "No singleton 'repo' issue exists yet. Run `itrack.py repo --ensure` to create one.\n"
                        )
                    else:
                        if payload_repo["created"]:
                            sys.stdout.write("Created singleton 'repo' Captain's Log:\n")
                        _print_issue_detail_human(payload_repo["issue"])
                return 0

            if handler == "scope_check":
                res = store.check_scope_conflicts(
                    issue_number=getattr(args, "issue_number", None),
                    scopes=getattr(args, "scopes", None),
                )
                if json_mode:
                    _print_json(res)
                else:
                    scope_lbl = f"#{res['issue_number']}" if res.get("issue_number") else "patterns"
                    sys.stdout.write(
                        f"File Scopes for {scope_lbl}: {', '.join(res.get('file_scopes') or []) or '(none)'} | "
                        f"Overlaps: {res['conflict_count']}\n"
                    )
                    for conf in res.get("conflicts") or []:
                        ov_str = ", ".join(
                            f"{p[0]}<->{p[1]}" if isinstance(p, (list, tuple)) and len(p) >= 2 else str(p)
                            for p in (conf.get("overlaps") or [])
                        )
                        sys.stdout.write(
                            f"  OVERLAP with {conf['display_id']} ({conf.get('claimed_by') or conf.get('assignee') or 'unassigned'}): "
                            f"{ov_str}\n"
                        )
                return 0

            if handler in ("scope_set", "scope_add", "scope_remove"):
                mode_map = {"scope_set": "set", "scope_add": "add", "scope_remove": "remove"}
                issue = store.set_issue_scopes(
                    args.issue_number,
                    args.patterns,
                    mode=mode_map[handler],
                    actor=actor,
                )
                if json_mode:
                    _print_json(issue)
                else:
                    sys.stdout.write(
                        f"Updated file scopes on {issue['display_id']}: {', '.join(issue.get('file_scopes') or []) or '(none)'}\n"
                    )
                return 0

            if handler == "review_request":
                issue = store.request_review(
                    args.issue_number,
                    note=args.note,
                    keep_status=bool(args.keep_status),
                    actor=actor,
                )
                if json_mode:
                    _print_json(issue)
                else:
                    sys.stdout.write(
                        f"Review requested on {issue['display_id']} (status={issue['status']}, review_state={issue['review_state']}).\n"
                    )
                return 0

            if handler == "review_approve":
                issue = store.approve_review(args.issue_number, note=args.note, actor=actor)
                if json_mode:
                    _print_json(issue)
                else:
                    sys.stdout.write(
                        f"Approved {issue['display_id']} by {actor} (review_state={issue['review_state']}).\n"
                    )
                return 0

            if handler == "review_changes_requested":
                issue = store.request_changes(
                    args.issue_number,
                    note=args.note,
                    move_to_in_progress=bool(args.move_to_in_progress),
                    actor=actor,
                )
                if json_mode:
                    _print_json(issue)
                else:
                    sys.stdout.write(
                        f"Changes requested on {issue['display_id']} by {actor} (status={issue['status']}, review_state={issue['review_state']}).\n"
                    )
                return 0

            if handler == "review_status":
                issue = store.get_issue(args.issue_number)
                rev_actor = issue.get("reviewed_by") or issue.get("review_requested_by") or issue.get("review_updated_by")
                rev_at = issue.get("reviewed_at") or issue.get("review_requested_at") or issue.get("review_updated_at")
                rev_payload = {
                    "issue_number": issue["number"],
                    "display_id": issue["display_id"],
                    "status": issue["status"],
                    "review_state": issue.get("review_state", "none"),
                    "reviewed_by": issue.get("reviewed_by"),
                    "reviewed_at": issue.get("reviewed_at"),
                    "review_requested_by": issue.get("review_requested_by"),
                    "review_requested_at": issue.get("review_requested_at"),
                    "review_updated_by": rev_actor,
                    "review_updated_at": rev_at,
                    "review_note": issue.get("review_note") or "",
                    "reviews": issue.get("reviews") or [],
                }
                if json_mode:
                    _print_json(rev_payload)
                else:
                    sys.stdout.write(
                        f"Review Status for {issue['display_id']}: {rev_payload['review_state']} "
                        f"(by {rev_payload['review_updated_by'] or '-'}, note: {rev_payload['review_note'] or '-'})\n"
                    )
                    for r in rev_payload["reviews"]:
                        sys.stdout.write(
                            f"  [{r['id']}] {format_timestamp_seconds(r['created_at'])} {r['action']} by {r['actor']}: {r['note'] or '(no note)'}\n"
                        )
                return 0

            if handler == "review_list":
                items = store.list_reviews(state=args.state)
                if json_mode:
                    _print_json({"items": items, "total": len(items), "state_filter": args.state})
                else:
                    sys.stdout.write(f"Review Queue ({len(items)}):\n")
                    for it in items:
                        it_actor = it.get("reviewed_by") or it.get("review_requested_by") or it.get("review_updated_by") or "-"
                        sys.stdout.write(
                            f"  {it['display_id']} [{it['review_state']}] ({it['status']}) {it['summary']} "
                            f"— by {it_actor}\n"
                        )
                return 0

            if handler == "verify_record":
                rec = store.record_verification(
                    args.issue_number,
                    command=args.cmd,
                    exit_code=args.exit_code,
                    status=args.status,
                    passed_count=args.passed_count,
                    failed_count=args.failed_count,
                    skipped_count=args.skipped_count,
                    duration_ms=args.duration_ms,
                    commit_sha=args.commit_sha,
                    excerpt=args.excerpt,
                    allow_secrets=bool(getattr(args, "allow_secrets", False)),
                    redact_secrets=bool(getattr(args, "redact_secrets", False)),
                    actor=actor,
                )
                if json_mode:
                    _print_json(rec)
                else:
                    sys.stdout.write(
                        f"Recorded verification #{rec['id']} on #{rec['issue_number']}: "
                        f"{rec['status']} (exit={rec['exit_code']}) `{rec['command']}`\n"
                    )
                return 0

            if handler == "verify_run":
                store.get_issue(args.issue_number)
                raw_cmd = str(args.cmd or "").strip()
                if not raw_cmd:
                    raise ValidationError("--cmd cannot be empty.")
                try:
                    cmd_argv = shlex.split(raw_cmd, posix=(os.name != "nt"))
                except ValueError as exc:
                    raise ValidationError(f"Invalid --cmd syntax: {exc}") from exc
                if not cmd_argv:
                    raise ValidationError("--cmd cannot be empty.")
                if not math.isfinite(args.timeout) or args.timeout <= 0:
                    raise ValidationError("--timeout must be a finite number > 0.")
                t0 = time.monotonic()
                try:
                    proc = subprocess.run(
                        cmd_argv,
                        capture_output=True,
                        text=True,
                        timeout=args.timeout,
                        check=False,
                    )
                    exit_code = int(proc.returncode)
                    combined_out = "\n".join(x for x in (proc.stdout.strip(), proc.stderr.strip()) if x)
                except subprocess.TimeoutExpired as exc:
                    exit_code = 124
                    combined_out = f"Command timed out after {args.timeout}s: {exc}"
                except FileNotFoundError as exc:
                    raise ValidationError(f"Verification executable not found: '{cmd_argv[0]}'") from exc
                except OSError as exc:
                    raise ValidationError(f"Failed to execute verification command: {exc}") from exc
                elapsed_ms = max(0, int((time.monotonic() - t0) * 1000))
                head_sha: str | None = None
                try:
                    head_info = inspect_git_head()
                    if head_info.get("available") and head_info.get("commit_sha"):
                        head_sha = str(head_info["commit_sha"])
                except Exception:
                    head_sha = None
                rec = store.record_verification(
                    args.issue_number,
                    command=raw_cmd,
                    exit_code=exit_code,
                    duration_ms=elapsed_ms,
                    commit_sha=head_sha,
                    excerpt=combined_out[-2000:],
                    allow_secrets=bool(getattr(args, "allow_secrets", False)),
                    redact_secrets=bool(getattr(args, "redact_secrets", False)),
                    actor=actor,
                )
                if json_mode:
                    _print_json(rec)
                else:
                    sys.stdout.write(
                        f"Executed verification #{rec['id']} on #{rec['issue_number']}: "
                        f"{rec['status']} (exit={rec['exit_code']}, {elapsed_ms}ms) `{rec['command']}`\n"
                    )
                return 0 if exit_code == 0 else 1

            if handler == "verify_list":
                num = parse_issue_number(args.issue_number)
                recs = store.list_verifications(num)
                if json_mode:
                    _print_json({"issue_number": num, "verifications": recs, "total": len(recs)})
                else:
                    sys.stdout.write(f"Verifications for #{num} ({len(recs)}):\n")
                    for r in recs:
                        dur = f", {r['duration_ms']}ms" if r.get("duration_ms") is not None else ""
                        sys.stdout.write(
                            f"  [{r['id']}] {format_timestamp_seconds(r['created_at'])} {r['status']} "
                            f"(exit={r['exit_code']}{dur}) by {r['actor']}: `{r['command']}`\n"
                        )
                return 0

            if handler == "similar":
                res = find_similar_issues(
                    store,
                    args.query,
                    limit=args.limit,
                    exclude_number=args.exclude_number,
                    include_closed=not bool(args.open_only),
                )
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(f"Similar issues for '{res['query']}' ({res['total']} matches):\n")
                    for m in res["matches"]:
                        sys.stdout.write(
                            f"  {m['display_id']} [{m['status']}] (score={m['score']}, overlap={','.join(m['matched_terms']) or '-'}) — {m['summary']}\n"
                        )
                return 0

            if handler == "doctor":
                res = run_workspace_doctor(store, repo_path=args.repo, fix=bool(args.fix), actor=actor)
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(
                        f"iTrack Workspace Doctor — Health: {res['health'].upper()} "
                        f"(ok={res['summary']['ok']}, warn={res['summary']['warn']}, error={res['summary']['error']})\n"
                    )
                    for chk in res["checks"]:
                        sys.stdout.write(f"  [{chk['status'].upper():5s}] {chk['name']}: {chk['message']}\n")
                    if res.get("fixes_applied"):
                        sys.stdout.write("  Fixes Applied:\n")
                        for fx in res["fixes_applied"]:
                            sys.stdout.write(f"    - {fx}\n")
                return 0 if res["ok"] else 1

            if handler == "changelog":
                res = generate_changelog(
                    store,
                    since=args.since,
                    until=args.until,
                    milestone=args.milestone,
                    release_tag=args.release_tag,
                    title=args.title,
                    include_open=bool(args.include_open),
                    repo_path=args.repo,
                )
                if args.output is not None:
                    if not str(args.output).strip():
                        raise ValidationError("--output path cannot be empty or whitespace-only.")
                    out_p = Path(args.output)
                    try:
                        if out_p.exists() and out_p.is_dir():
                            raise ValidationError(f"Output path is an existing directory: {out_p}")
                        out_p.parent.mkdir(parents=True, exist_ok=True)
                        out_p.write_text(res["markdown"], encoding="utf-8")
                    except OSError as exc:
                        raise ValidationError(f"Failed to write changelog to '{out_p}': {exc}") from exc
                    res["output"] = str(out_p)
                if json_mode:
                    _print_json(res)
                else:
                    if args.output is not None:
                        sys.stdout.write(f"Wrote changelog ({res['total_issues']} issues) to {args.output}\n")
                    else:
                        sys.stdout.write(res["markdown"] + ("\n" if not res["markdown"].endswith("\n") else ""))
                return 0

            if handler == "template_list":
                tpls = store.list_templates()
                if json_mode:
                    _print_json({"templates": tpls, "total": len(tpls)})
                else:
                    sys.stdout.write(f"Issue Templates ({len(tpls)}):\n")
                    for t in tpls:
                        sys.stdout.write(
                            f"  {t['name']} ({t['issue_type']}, {t['priority']}) — {t['description'] or 'no description'} "
                            f"[checklist={len(t['checklist'])}, scopes={len(t['file_scopes'])}]\n"
                        )
                return 0

            if handler == "template_show":
                tpl = store.get_template(args.name)
                if json_mode:
                    _print_json(tpl)
                else:
                    sys.stdout.write(
                        f"Template '{tpl['name']}' ({tpl['issue_type']}, {tpl['priority']})\n"
                        f"  Description   : {tpl['description'] or '-'}\n"
                        f"  Summary Prefix: {tpl['summary_prefix'] or '-'}\n"
                        f"  Labels        : {', '.join(tpl['labels']) or 'none'}\n"
                        f"  File Scopes   : {', '.join(tpl['file_scopes']) or 'none'}\n"
                        f"  Checklist     : {len(tpl['checklist'])} item(s)\n"
                    )
                return 0

            if handler == "template_create":
                tpl = store.create_template(
                    args.name,
                    description=args.description,
                    issue_type=args.issue_type,
                    priority=args.priority,
                    labels=normalize_label_list([args.labels]) if args.labels else [],
                    summary_prefix=args.summary_prefix,
                    body_template=args.body,
                    checklist=args.checklist,
                    file_scopes=args.file_scopes,
                    actor=actor,
                )
                if json_mode:
                    _print_json(tpl)
                else:
                    sys.stdout.write(f"Created template '{tpl['name']}' ({tpl['issue_type']}, {tpl['priority']}).\n")
                return 0

            if handler == "template_delete":
                if not args.yes:
                    raise ValidationError("Confirmation required: pass --yes to delete a template.")
                res = store.delete_template(args.name, actor=actor)
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(f"Deleted template '{res['name']}'.\n")
                return 0

            if handler == "template_seed":
                res = store.seed_builtin_templates(actor=actor)
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(
                        f"Seeded built-in templates: created={len(res['created'])}, skipped={len(res['skipped'])}\n"
                    )
                return 0

            if handler == "remote_status":
                res = get_remote_status(store, provider=args.provider, repo=args.repo)
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(f"Remote Issue Links ({res['linked_count']}):\n")
                    for it in res["issues"]:
                        rl = it["remote_link"]
                        sys.stdout.write(
                            f"  {it['display_id']} [{it['status']}] <-> {rl['provider']}:{rl['repo']}#{rl['number']} ({rl.get('url') or '-'})\n"
                        )
                return 0

            if handler == "remote_link":
                issue = store.set_remote_link(
                    args.issue_number,
                    provider=args.provider,
                    repo=args.repo,
                    remote_issue_number=args.remote_number,
                    remote_url=args.url,
                    actor=actor,
                )
                if json_mode:
                    _print_json(issue)
                else:
                    rl = issue.get("remote_link") or {}
                    sys.stdout.write(
                        f"Linked {issue['display_id']} <-> {rl.get('provider')}:{rl.get('repo')}#{rl.get('number')}\n"
                    )
                return 0

            if handler == "remote_pull":
                res = pull_remote_issues(
                    store,
                    provider=args.provider,
                    repo=args.repo,
                    state=args.state,
                    label=args.label,
                    limit=args.limit,
                    token=args.token,
                    api_base=args.api_base,
                    dry_run=bool(args.dry_run),
                    actor=actor,
                )
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(
                        f"Remote pull ({res['provider']}:{res['repo']}): created={len(res['created'])}, "
                        f"updated={len(res['updated'])}, dry_run={res['dry_run']}\n"
                    )
                return 0

            if handler == "remote_push":
                res = push_remote_issue(
                    store,
                    args.issue_number,
                    provider=args.provider,
                    repo=args.repo,
                    token=args.token,
                    api_base=args.api_base,
                    dry_run=bool(args.dry_run),
                    actor=actor,
                )
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(
                        f"Remote push #{res['issue_number']} -> {res['provider']}:{res['repo']} "
                        f"action={res['action']} (dry_run={res['dry_run']})\n"
                    )
                return 0

            if handler == "ledger_status":
                res = get_ledger_status(store)
                if json_mode:
                    _print_json(res)
                else:
                    st_lbl = "in-sync" if res["in_sync"] else ("missing" if not res["exists"] else "stale")
                    sys.stdout.write(
                        f"JSONL Ledger ({res['ledger_path']}): {st_lbl} "
                        f"(expected={res['expected_records']}, actual={res['actual_records']})\n"
                    )
                return 0

            if handler == "ledger_sync":
                res = sync_ledger(store, actor=actor)
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(
                        f"Synced JSONL ledger -> {res['ledger_path']} ({res['records']} records, {res['size_bytes']} bytes)\n"
                    )
                return 0

            if handler == "ledger_rebuild":
                res = rebuild_from_ledger(store)
                if json_mode:
                    _print_json(res)
                else:
                    total_rebuilt = sum(int(v) for v in (res.get("rebuilt_counts") or {}).values())
                    sys.stdout.write(
                        f"Rebuilt SQLite store from {res['ledger_path']} ({total_rebuilt} records).\n"
                    )
                return 0

            if handler == "gc":
                res = run_workspace_gc(
                    store,
                    dedupe=not bool(args.no_dedupe),
                    prune_orphans=not bool(args.no_prune_orphans),
                    vacuum=not bool(args.no_vacuum),
                    dry_run=bool(args.dry_run),
                    budget_mb=args.budget_mb,
                    actor=actor,
                )
                if json_mode:
                    _print_json(res)
                else:
                    mode_lbl = "Dry-run GC" if res["dry_run"] else "Workspace GC"
                    sys.stdout.write(
                        f"{mode_lbl}: deduped={res['deduped_count']}, pruned_orphans={res['pruned_orphan_count']}, "
                        f"vacuumed={res['vacuumed']}, bytes_freed={res['bytes_freed']}, "
                        f"total_mb={res['after']['total_mb']}\n"
                    )
                return 0

            if handler == "checklist_list":
                num = parse_issue_number(args.issue_number)
                items = store.list_checklist(num)
                done = sum(1 for it in items if it.get("completed"))
                total = len(items)
                payload = {
                    "issue_number": num,
                    "checklist": items,
                    "progress": {"done": done, "total": total, "pct": round((done / total) * 100.0, 1) if total else 0.0},
                }
                if json_mode:
                    _print_json(payload)
                else:
                    sys.stdout.write(f"Checklist for #{num} ({done}/{total}):\n")
                    for it in items:
                        mark = "x" if it.get("completed") else " "
                        ts_note = (
                            f" [completed {format_timestamp_seconds(it['completed_at'])}]"
                            if it.get("completed") and it.get("completed_at")
                            else f" [added {format_timestamp_seconds(it.get('created_at'))}]"
                        )
                        sys.stdout.write(f"  [{mark}] (#{it['id']}) {it['title']}{ts_note}\n")
                return 0

            if handler == "checklist_add":
                item = store.add_checklist_item(
                    args.issue_number,
                    args.title,
                    completed=bool(args.checked),
                    actor=actor,
                )
                if json_mode:
                    _print_json(item)
                else:
                    mark = "x" if item["completed"] else " "
                    sys.stdout.write(f"Added checklist item #{item['id']} [{mark}] to #{item['issue_number']}: {item['title']}\n")
                return 0

            if handler in ("checklist_check", "checklist_uncheck"):
                completed_flag = handler == "checklist_check"
                item = store.update_checklist_item(args.issue_number, args.item_id, completed=completed_flag, actor=actor)
                if json_mode:
                    _print_json(item)
                else:
                    mark = "x" if item["completed"] else " "
                    sys.stdout.write(f"Checklist item #{item['id']} [{mark}] on #{item['issue_number']}: {item['title']}\n")
                return 0

            if handler == "checklist_toggle":
                item = store.toggle_checklist_item(args.issue_number, args.item_id, actor=actor)
                if json_mode:
                    _print_json(item)
                else:
                    mark = "x" if item["completed"] else " "
                    sys.stdout.write(f"Toggled checklist item #{item['id']} [{mark}] on #{item['issue_number']}: {item['title']}\n")
                return 0

            if handler == "checklist_edit":
                if args.checked and args.unchecked:
                    raise ValidationError("Cannot combine --checked and --unchecked.")
                comp_arg: bool | None = True if args.checked else (False if args.unchecked else None)
                item = store.update_checklist_item(
                    args.issue_number,
                    args.item_id,
                    title=args.title,
                    completed=comp_arg,
                    position=args.position,
                    actor=actor,
                )
                if json_mode:
                    _print_json(item)
                else:
                    mark = "x" if item["completed"] else " "
                    sys.stdout.write(f"Updated checklist item #{item['id']} [{mark}] on #{item['issue_number']}: {item['title']}\n")
                return 0

            if handler == "checklist_remove":
                res = store.delete_checklist_item(args.issue_number, args.item_id, actor=actor)
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(f"Removed checklist item #{res['id']} from #{res['issue_number']}.\n")
                return 0

            if handler == "check_shorthand":
                item = store.update_checklist_item(
                    args.issue_number,
                    args.item_id,
                    completed=not bool(args.uncheck),
                    actor=actor,
                )
                if json_mode:
                    _print_json(item)
                else:
                    mark = "x" if item["completed"] else " "
                    sys.stdout.write(f"Checklist item #{item['id']} [{mark}] on #{item['issue_number']}: {item['title']}\n")
                return 0

            if handler == "subissue_list":
                res = store.list_subissues(args.issue_number)
                if json_mode:
                    _print_json(res)
                else:
                    prog = res["progress"]
                    sys.stdout.write(f"Sub-issues of #{res['parent_number']} ({prog['done']}/{prog['total']} done, {prog['pct']}%):\n")
                    for sub in res["subissues"]:
                        sys.stdout.write(f"  {sub['display_id']} [{sub['status']} | {sub['priority']}] {sub['summary']}\n")
                return 0

            if handler == "milestone_list":
                milestones = store.list_milestones(include_archived=bool(args.include_archived))
                if json_mode:
                    _print_json({"milestones": milestones, "total": len(milestones)})
                else:
                    sys.stdout.write(f"Milestones ({len(milestones)}):\n")
                    for m in milestones:
                        cp = m.get("critical_path") or {}
                        cp_str = ""
                        if cp.get("length", 0) > 0:
                            chain_lbl = " -> ".join(f"#{n['number']}" for n in (cp.get("nodes") or []))
                            cp_str = f" | critical_path({cp['length']}): {chain_lbl}"
                        sys.stdout.write(
                            f"  {m['milestone']}: {m['completed_issues']}/{m['total']} done ({m['completion_pct']}%) "
                            f"| ready={m['ready']} | checklists={m['checklist_done']}/{m['checklist_total']}{cp_str}\n"
                        )
                return 0

            if handler == "board":
                board = store.get_board_data(
                    group_by=args.group_by,
                    status=args.status,
                    priority=args.priority,
                    issue_type=args.issue_type,
                    labels=args.labels,
                    assignee=args.assignee,
                    reporter=args.reporter,
                    milestone=args.milestone,
                    search=args.search,
                    ready_only=bool(args.ready_only),
                    parent_number=getattr(args, "parent_number", None),
                    created_from=getattr(args, "created_from", None),
                    created_to=getattr(args, "created_to", None),
                    updated_from=getattr(args, "updated_from", None),
                    updated_to=getattr(args, "updated_to", None),
                    sort_by=getattr(args, "sort_by", None) or "number",
                    sort_order=getattr(args, "sort_order", None) or "asc",
                    include_archived=args.include_archived,
                    archived_only=args.archived_only,
                )
                if json_mode:
                    _print_json(board)
                else:
                    gb = f" (group_by={board['group_by']})" if board.get("group_by") else ""
                    sys.stdout.write(f"Kanban Board{gb} — {board['total']} issue(s):\n")
                    for st in board["statuses"]:
                        col = board["columns"][st]
                        sys.stdout.write(f"  [{st}] ({len(col)}):\n")
                        for it in col:
                            sys.stdout.write(f"    {it['display_id']} [{it['status']} | {it['priority']}] {it['summary']}\n")
                return 0

            if handler == "graph":
                graph = store.get_dependency_graph(args.issue_number)
                if json_mode:
                    _print_json(graph)
                else:
                    sys.stdout.write(
                        f"Dependency Graph for #{graph['root_number']} ({graph['node_count']} nodes, {graph['edge_count']} edges):\n"
                    )
                    for n in graph["nodes"]:
                        tag = " [ROOT]" if n["is_root"] else ""
                        sys.stdout.write(f"  layer {n['layer']:+d}: {n['display_id']} [{n['status']}] {n['summary']}{tag}\n")
                    for e in graph["edges"]:
                        sys.stdout.write(f"  edge: #{e['from']} -> blocks -> #{e['to']}\n")
                return 0

            if handler == "view_list":
                views = store.list_saved_views()
                if json_mode:
                    _print_json({"views": views, "total": len(views)})
                else:
                    sys.stdout.write(f"Saved Views ({len(views)}):\n")
                    for v in views:
                        sys.stdout.write(f"  [{v['id']}] {v['name']} ({v['view_mode']}) — {v['description'] or 'no description'}\n")
                return 0

            if handler == "view_create":
                filters: dict[str, Any] = {}
                for k in (
                    "status",
                    "priority",
                    "issue_type",
                    "labels",
                    "assignee",
                    "reporter",
                    "milestone",
                    "created_from",
                    "created_to",
                    "updated_from",
                    "updated_to",
                    "search",
                    "parent_number",
                ):
                    val = getattr(args, k, None)
                    if val is not None:
                        filters[k] = val
                if getattr(args, "ready_only", False):
                    filters["ready_only"] = True
                if getattr(args, "include_archived", False):
                    filters["include_archived"] = True
                if getattr(args, "archived_only", False):
                    filters["archived_only"] = True
                v = store.create_saved_view(
                    args.name,
                    description=args.description,
                    filters=filters,
                    sort_by=args.sort_by,
                    sort_order=args.sort_order,
                    view_mode=args.view_mode,
                    group_by=args.group_by,
                    actor=actor,
                )
                if json_mode:
                    _print_json(v)
                else:
                    sys.stdout.write(f"Saved view '{v['name']}' (#{v['id']}, mode={v['view_mode']}) created.\n")
                return 0

            if handler == "view_edit":
                if args.clear_group_by and args.group_by is not None:
                    raise ValidationError("Cannot combine --group-by and --clear-group-by.")
                filter_keys = (
                    "status",
                    "priority",
                    "issue_type",
                    "labels",
                    "assignee",
                    "reporter",
                    "milestone",
                    "created_from",
                    "created_to",
                    "updated_from",
                    "updated_to",
                    "search",
                    "parent_number",
                )
                has_filter_flag = any(getattr(args, k, None) is not None for k in filter_keys) or any(
                    bool(getattr(args, flag, False)) for flag in ("ready_only", "include_archived", "archived_only")
                )
                if args.clear_filters and has_filter_flag:
                    raise ValidationError("Cannot combine --clear-filters with filter flags.")
                filters_arg: dict[str, Any] | None = None
                if args.clear_filters:
                    filters_arg = {}
                elif has_filter_flag:
                    filters_arg = {}
                    for k in filter_keys:
                        val = getattr(args, k, None)
                        if val is not None:
                            filters_arg[k] = val
                    if getattr(args, "ready_only", False):
                        filters_arg["ready_only"] = True
                    if getattr(args, "include_archived", False):
                        filters_arg["include_archived"] = True
                    if getattr(args, "archived_only", False):
                        filters_arg["archived_only"] = True
                gb_arg: Any = ...
                if args.clear_group_by:
                    gb_arg = None
                elif args.group_by is not None:
                    gb_arg = args.group_by
                if (
                    args.name is None
                    and args.description is None
                    and filters_arg is None
                    and args.sort_by is None
                    and args.sort_order is None
                    and args.view_mode is None
                    and gb_arg is ...
                ):
                    raise ValidationError("Provide at least one field or filter option to update the saved view.")
                v = store.update_saved_view(
                    args.view_ref,
                    name=args.name,
                    description=args.description,
                    filters=filters_arg,
                    sort_by=args.sort_by,
                    sort_order=args.sort_order,
                    view_mode=args.view_mode,
                    group_by=gb_arg,
                    actor=actor,
                )
                if json_mode:
                    _print_json(v)
                else:
                    sys.stdout.write(f"Saved view '{v['name']}' (#{v['id']}, mode={v['view_mode']}) updated.\n")
                return 0

            if handler == "view_show":
                v = store.get_saved_view(args.view_ref)
                if json_mode:
                    _print_json(v)
                else:
                    sys.stdout.write(
                        f"Saved View #{v['id']}: {v['name']} (mode={v['view_mode']}, sort={v['sort_by']} {v['sort_order']})\n"
                        f"  Filters: {json.dumps(v['filters'])}\n"
                    )
                return 0

            if handler == "view_run":
                res = store.run_saved_view(args.view_ref, page=args.page, per_page=args.per_page)
                if json_mode:
                    _print_json(res)
                else:
                    v = res["view"]
                    sys.stdout.write(f"Running Saved View '{v['name']}' ({v['view_mode']}):\n")
                    if v["view_mode"] == "board":
                        for st in res["results"]["statuses"]:
                            col = res["results"]["columns"][st]
                            sys.stdout.write(f"  [{st}] ({len(col)})\n")
                    else:
                        _print_paginated_list_human(res["results"])
                return 0

            if handler == "view_delete":
                if not args.yes:
                    raise ValidationError("Confirmation required: pass --yes to delete a saved view.")
                res = store.delete_saved_view(args.view_ref, actor=actor)
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(f"Deleted saved view '{res['name']}' (#{res['id']}).\n")
                return 0

            if handler == "stats":
                stats = compute_workspace_stats(
                    store,
                    milestone=args.milestone,
                    include_archived=bool(args.include_archived),
                )
                if json_mode:
                    _print_json(stats)
                else:
                    sys.stdout.write(
                        f"Workspace Stats: total={stats['total_issues']} | ready={stats['ready_count']} | "
                        f"blocked={stats['blocked_count']} | archived={stats['archived_count']}\n"
                        f"  Avg Lead Time (h): {stats['avg_lead_time_hours']} | Avg Cycle Time (h): {stats['avg_cycle_time_hours']} | "
                        f"Avg Blocked Time (h): {stats['avg_blocked_hours']}\n"
                        f"  Checklists: {stats['checklist_summary']['completed']}/{stats['checklist_summary']['total']} "
                        f"({stats['checklist_summary']['completion_pct']}%)\n"
                    )
                    tis = stats.get("time_in_status") or {}
                    if tis.get("bottleneck_status"):
                        b_st = tis["bottleneck_status"]
                        b_info = (tis.get("by_status") or {}).get(b_st) or {}
                        sys.stdout.write(
                            f"  Bottleneck Status: {b_st} (avg={b_info.get('avg_hours')}h, p90={b_info.get('p90_hours')}h, samples={b_info.get('samples')})\n"
                        )
                    wcp = stats.get("workspace_critical_path") or {}
                    if wcp.get("length", 0) > 0:
                        chain_lbl = " -> ".join(f"#{n['number']}" for n in (wcp.get("nodes") or []))
                        sys.stdout.write(f"  Workspace Critical Path ({wcp['length']}): {chain_lbl}\n")
                return 0

            if handler == "pre_commit_check":
                res = run_pre_commit_check(
                    store,
                    repo_path=args.repo,
                    stage_ledger=bool(args.stage_ledger),
                    check_secrets=not bool(args.no_secrets_check),
                )
                if json_mode:
                    _print_json(res)
                else:
                    verdict = "OK" if res["ok"] else "FAILED"
                    sys.stdout.write(
                        f"Pre-Commit Check: {verdict} | staged_data={res['staged_data_changes']} | "
                        f"integrity={res['integrity_ok']} | ledger_synced={res['ledger_synced']} | "
                        f"secrets_findings={res['secrets']['findings_count']}\n"
                    )
                    for err_msg in res.get("errors") or []:
                        sys.stdout.write(f"  [ERROR] {err_msg}\n")
                return 0 if res["ok"] else 1

            if handler == "inbox":
                eff_inbox_actor = args.inbox_actor if args.inbox_actor is not None else explicit_actor
                feed = store.get_inbox_feed(actor=eff_inbox_actor, limit=args.limit)
                if json_mode:
                    _print_json(feed)
                else:
                    c = feed["counts"]
                    actor_hdr = f" for {feed['actor']}" if feed.get("actor") else ""
                    sys.stdout.write(
                        f"Needs My Attention Inbox{actor_hdr}: total={feed['total_attention']} "
                        f"(reviews={c['pending_reviews']}, failed_verifications={c['failed_verifications']}, "
                        f"stale_claims={c['stale_claims']}, mentions={c['mentions']}, blocked={c['blocked_issues']})\n"
                    )
                    if not feed["items"]:
                        sys.stdout.write("  All clear — nothing currently needs attention.\n")
                    else:
                        for item in feed["items"]:
                            sys.stdout.write(
                                f"  [{item['category']}] {item['display_id']} [{item['status']}|{item['priority']}] "
                                f"{item['summary']} — {item['detail']}\n"
                            )
                return 0

            if handler == "secrets_scan":
                res = scan_workspace_for_secrets(store)
                if json_mode:
                    _print_json(res)
                else:
                    status_lbl = "CLEAN" if res["clean"] else f"{res['findings_count']} FINDING(S)"
                    sys.stdout.write(
                        f"Secrets Scan: {status_lbl} (issues={res['scanned']['issues']}, "
                        f"comments={res['scanned']['comments']}, verifications={res['scanned']['verifications']})\n"
                    )
                    for finding in res["findings"]:
                        sys.stdout.write(
                            f"  [!] #{finding['issue_number']} {finding['source']} ({finding['label']}): {finding['preview']}\n"
                        )
                return 0 if res["clean"] else 1

            if handler == "backup_create":
                res = create_backup(store, reason=args.reason, keep=args.keep, actor=actor)
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(
                        f"Backup created: {res['backup_id']} ({res['size_bytes']} bytes, pruned={len(res['pruned'])})\n"
                        f"  Path: {res['path']}\n"
                    )
                return 0

            if handler == "backup_list":
                res = list_backups(store)
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(f"Local Backups ({res['count']}, dir={res['backups_dir']}):\n")
                    for b in res["backups"]:
                        sys.stdout.write(
                            f"  {b['backup_id']} | {b['size_bytes']} bytes | {format_timestamp_seconds(b['created_at'])} | {b['reason']}\n"
                        )
                return 0

            if handler == "backup_restore":
                res = restore_backup(store, args.backup_ref, actor=actor)
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(
                        f"Restored backup {res['restored_from']} (pre-restore safety snapshot: {res['safety_backup']['backup_id']})\n"
                    )
                return 0

            if handler == "backup_prune":
                res = prune_backups(store, keep=args.keep)
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(
                        f"Pruned {res['pruned_count']} old backup(s); remaining={res['remaining_count']} (keep={res['keep']})\n"
                    )
                return 0

            if handler == "hook_list":
                res = list_local_hooks(store.data_dir)
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(f"Local Event Hooks ({res['count']}, file={res['hooks_file']}):\n")
                    for hk in res["hooks"]:
                        hk_evs = ",".join(hk.get("events") or [])
                        tgt = f" -> {hk['target']}" if hk.get("target") else ""
                        sys.stdout.write(f"  [{hk['id']}] {hk['name']} | {hk['action']}{tgt} | events={hk_evs}\n")
                return 0

            if handler == "hook_add":
                hook_events = [e.strip() for e in str(args.events).split(",") if e.strip()]
                res = add_local_hook(
                    store.data_dir,
                    name=args.name,
                    events=hook_events,
                    action=args.hook_action_type,
                    target=args.target,
                )
                if json_mode:
                    _print_json(res)
                else:
                    hk = res["hook"]
                    sys.stdout.write(
                        f"Added local hook [{hk['id']}] {hk['name']} ({hk['action']}) in {res['hooks_file']}\n"
                    )
                return 0

            if handler == "hook_remove":
                res = remove_local_hook(store.data_dir, args.hook_ref)
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(f"Removed local hook [{res['removed']['id']}] {res['removed']['name']}.\n")
                return 0

            if handler == "hook_test":
                res = test_local_hook(store.data_dir, args.hook_ref, dry_run=bool(args.dry_run))
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(
                        f"Hook test [{res['hook']['id']}] {res['hook']['name']}: ok={res['ok']} ({res['result'].get('status')})\n"
                    )
                return 0 if res["ok"] else 1

            if handler == "git_sync":
                res = sync_repo_commits(
                    store,
                    repo_path=args.repo,
                    since=args.since,
                    limit=args.limit,
                    actor=actor,
                )
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(
                        f"Git sync ({res['repo_root']}): linked={res['linked_count']}, "
                        f"skipped_existing={res['skipped_existing']}, scanned={res['scanned_matching_commits']}\n"
                    )
                return 0

            if handler == "commit_list":
                num = parse_issue_number(args.issue_number)
                commits = store.list_commits(num)
                if json_mode:
                    _print_json({"issue_number": num, "commits": commits})
                else:
                    sys.stdout.write(f"Git Commits for #{num} ({len(commits)}):\n")
                    for cm in commits:
                        cm_ts = format_timestamp_seconds(cm.get("committed_at") or cm.get("created_at"))
                        sys.stdout.write(
                            f"  [{cm['id']}] {cm['short_sha']} ({cm['link_kind']}) {cm['subject']} — {cm['author'] or 'unknown'} ({cm_ts})\n"
                        )
                return 0

            if handler == "commit_link":
                inspected: dict[str, Any] | None = None
                if args.repo is not None:
                    inspected = inspect_git_commit(args.sha, repo_path=args.repo)
                else:
                    try:
                        inspected = inspect_git_commit(args.sha)
                    except ValidationError:
                        inspected = None
                sha_val = inspected["sha"] if inspected else args.sha
                branch_val = args.branch if args.branch is not None else (inspected["branch"] if inspected else "")
                author_val = args.author if args.author is not None else (inspected["author"] if inspected else actor)
                subject_val = args.subject if args.subject is not None else (inspected["subject"] if inspected else "")
                committed_val = inspected["committed_at"] if inspected else None
                files_val = inspected["files"] if inspected else []
                cm = store.link_commit(
                    args.issue_number,
                    sha_val,
                    branch=branch_val,
                    author=author_val,
                    committed_at=committed_val,
                    subject=subject_val,
                    files=files_val,
                    link_kind=args.kind,
                    actor=actor,
                )
                if json_mode:
                    _print_json(cm)
                else:
                    sys.stdout.write(f"Linked commit {cm['short_sha']} ({cm['link_kind']}) to #{cm['issue_number']}: {cm['subject']}\n")
                return 0

            if handler == "commit_unlink":
                res = store.unlink_commit(args.issue_number, args.commit_ref, actor=actor)
                if json_mode:
                    _print_json(res)
                else:
                    sys.stdout.write(f"Unlinked commit {res['sha']} from #{res['issue_number']}.\n")
                return 0

            if handler == "events":
                if not args.follow:
                    evs = store.list_events_since(args.since_id, limit=args.limit)
                    latest_id = store.get_latest_event_id()
                    if json_mode:
                        _print_json({"events": evs, "latest_event_id": latest_id, "count": len(evs)})
                    else:
                        sys.stdout.write(f"Workspace Events (latest_id={latest_id}, count={len(evs)}):\n")
                        for ev in evs:
                            iss_tag = f" #{ev['issue_number']}" if ev.get("issue_number") else ""
                            sys.stdout.write(
                                f"  [{ev['id']}] {format_timestamp_seconds(ev['created_at'])} {ev['event_type']}{iss_tag} by {ev['actor']}: {ev['summary']}\n"
                            )
                    return 0

                if not math.isfinite(args.poll_interval) or args.poll_interval <= 0:
                    raise ValidationError("--poll-interval must be a finite number > 0.")
                if args.timeout is not None and (not math.isfinite(args.timeout) or args.timeout <= 0):
                    raise ValidationError("--timeout must be a finite number > 0.")
                cursor = args.since_id
                deadline = (time.monotonic() + args.timeout) if args.timeout is not None else None
                try:
                    while True:
                        evs = store.list_events_since(cursor, limit=args.limit)
                        for ev in evs:
                            cursor = int(ev["id"])
                            if json_mode:
                                sys.stdout.write(json.dumps(ev) + "\n")
                            else:
                                iss_tag = f" #{ev['issue_number']}" if ev.get("issue_number") else ""
                                sys.stdout.write(
                                    f"[{ev['id']}] {format_timestamp_seconds(ev['created_at'])} {ev['event_type']}{iss_tag} by {ev['actor']}: {ev['summary']}\n"
                                )
                        sys.stdout.flush()
                        if deadline is not None:
                            rem = deadline - time.monotonic()
                            if rem <= 0:
                                break
                            time.sleep(min(args.poll_interval, rem))
                        else:
                            time.sleep(args.poll_interval)
                except KeyboardInterrupt:
                    pass
                return 0

            if handler == "mcp":
                return run_mcp_stdio_server(store)

            if handler == "tui":
                if args.snapshot:
                    snap = render_tui_snapshot(
                        store,
                        view=args.view,
                        issue_number=args.issue,
                        width=args.width,
                        height=args.height,
                        actor=actor,
                        repo_path=args.repo,
                    )
                    if json_mode:
                        _print_json(snap)
                    else:
                        sys.stdout.write(snap["text"] + "\n")
                    return 0
                return run_curses_tui(
                    store,
                    initial_view=args.view,
                    issue_number=args.issue,
                    actor=actor,
                    repo_path=args.repo,
                )

            raise ValidationError(f"Unknown command handler: {handler}")
        finally:
            store.close()

    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 0
    except ITrackError as err:
        if wants_json_hint:
            sys.stdout.write(
                json.dumps(
                    {
                        "ok": False,
                        "error": err.code,
                        "message": err.message,
                        "exit_code": err.exit_code,
                    }
                )
                + "\n"
            )
        sys.stderr.write(f"Error: {err.message}\n")
        return err.exit_code
