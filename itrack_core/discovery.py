"""Self-discovery ladder texts, exhaustive --options manual, and --self-learn agent prompt."""

from __future__ import annotations

from typing import Any

from itrack_core.models import (
    DEFAULT_ISSUE_TYPE,
    DEFAULT_PRIORITY,
    DEFAULT_STATUS,
    FEATURES_CATALOG,
    SYNC_POINT_MARKER,
    VALID_ATTACHMENT_SCOPES,
    VALID_EXPORT_FORMATS,
    VALID_ISSUE_TYPES,
    VALID_PRIORITIES,
    VALID_RELATIONSHIP_TYPES,
    VALID_SORT_FIELDS,
    VALID_SORT_ORDERS,
    VALID_STATUSES,
    VERSION,
)
from itrack_core.server_ctl import (
    DEFAULT_SERVER_HOST,
    DEFAULT_SERVER_PORT,
    DEFAULT_START_TIMEOUT,
    DEFAULT_STOP_TIMEOUT,
    SERVER_LOCK_FILENAME,
    SERVER_LOG_FILENAME,
    SERVER_META_FILENAME,
    SERVER_PID_FILENAME,
)
from itrack_core.storage import (
    DEFAULT_DATA_DIR_NAME,
    PROVENANCE_MARKER_FILENAME,
    PROVENANCE_MARKER_TYPE,
    PROVENANCE_SCHEMA_VERSION,
)

ZERO_ARG_TEXT: str = """Run:
    itrack.py --help"""

TOP_LEVEL_HELP_TEXT: str = """Run
    - itrack.py --options      ;; if you are a human
    - itrack.py --self-learn   ;; if you are an agent."""


def _build_command_groups() -> list[dict[str, Any]]:
    """Return structured specification of all iTrack CLI commands, options, and defaults."""
    return [
        {
            "group": "self_discovery_and_meta",
            "title": "Self-Discovery & Metadata",
            "commands": [
                {
                    "syntax": "itrack.py",
                    "description": "Zero-argument entry point; prints the first step of the discovery ladder and exits 0 without touching disk.",
                    "options": [],
                },
                {
                    "syntax": "itrack.py --help | -h",
                    "description": "Top-level discovery router pointing humans to --options and AI agents to --self-learn.",
                    "options": ["--json"],
                },
                {
                    "syntax": "itrack.py <subcommand> --help | -h",
                    "description": "Prints full argparse usage for any specific subcommand (e.g., `itrack.py create --help`, `itrack.py list --help`, `itrack.py server start --help`).",
                    "options": [],
                },
                {
                    "syntax": "itrack.py --options [--json]",
                    "description": "Exhaustive human-readable manual (or structured JSON schema) covering every command, option combination, enum, validation rule, exit code, and workflow.",
                    "options": ["--json"],
                },
                {
                    "syntax": "itrack.py --self-learn [--json]",
                    "description": "Comprehensive, self-contained AI agent system/training prompt teaching 100% autonomous headless operation.",
                    "options": ["--json"],
                },
                {
                    "syntax": "itrack.py features [--json]",
                    "description": f"Lists all {len(FEATURES_CATALOG)} supported features with UI locations and matching CLI commands.",
                    "options": ["--json"],
                },
                {
                    "syntax": "itrack.py help [--json]",
                    "description": "Displays the full parser overview, feature catalog, and self-discovery hints.",
                    "options": ["--json"],
                },
                {
                    "syntax": "itrack.py --version | -V [--json]",
                    "description": f"Prints current iTrack version ({VERSION}).",
                    "options": ["--json"],
                },
            ],
        },
        {
            "group": "workspace_and_provenance",
            "title": "Workspace Initialization & Provenance",
            "commands": [
                {
                    "syntax": "itrack.py --init [--data-dir <PATH>] [--json]",
                    "description": (
                        f"Initializes and verifies the iTrack workspace directory (default: ./{DEFAULT_DATA_DIR_NAME}), "
                        f"writing {PROVENANCE_MARKER_FILENAME} and SQLite `itrack_meta` provenance metadata. "
                        "Idempotent on valid iTrack directories; rejects unrelated non-empty folders with exit code 1."
                    ),
                    "options": ["--data-dir <PATH>", "--json"],
                },
            ],
        },
        {
            "group": "server_and_web_ui",
            "title": "Server & Web UI Lifecycle",
            "commands": [
                {
                    "syntax": "itrack.py server start [--host <HOST>] [--port <PORT>] [--timeout <SEC>] [--open-browser] [--foreground] [--data-dir <PATH>] [--json]",
                    "description": "Starts the local HTTP REST API & Web UI server (detached background daemon by default, or foreground with --foreground). Alias: `itrack.py start`.",
                    "options": [
                        f"--host <HOST> (default: {DEFAULT_SERVER_HOST})",
                        f"--port <PORT> (default: {DEFAULT_SERVER_PORT}; 0 allocates ephemeral free port)",
                        f"--timeout <SEC> (default: {DEFAULT_START_TIMEOUT})",
                        "--open-browser",
                        "--foreground",
                        "--data-dir <PATH>",
                        "--json",
                    ],
                },
                {
                    "syntax": "itrack.py server stop [--timeout <SEC>] [--force] [--data-dir <PATH>] [--json]",
                    "description": "Stops the running background server cleanly (SIGTERM then SIGKILL fallback, or immediate SIGKILL with --force). Alias: `itrack.py stop`.",
                    "options": [
                        f"--timeout <SEC> (default: {DEFAULT_STOP_TIMEOUT})",
                        "--force",
                        "--data-dir <PATH>",
                        "--json",
                    ],
                },
                {
                    "syntax": "itrack.py server status [--data-dir <PATH>] [--json]",
                    "description": "Checks server process liveness, cleans stale PID/meta files if dead, and probes `/api/health`.",
                    "options": ["--data-dir <PATH>", "--json"],
                },
                {
                    "syntax": "itrack.py server restart [--host <HOST>] [--port <PORT>] [--timeout <SEC>] [--stop-timeout <SEC>] [--open-browser] [--data-dir <PATH>] [--json]",
                    "description": "Restarts the background server (or starts if stopped), preserving previous host/port unless overridden.",
                    "options": [
                        "--host <HOST>",
                        "--port <PORT>",
                        f"--timeout <SEC> (default: {DEFAULT_START_TIMEOUT})",
                        f"--stop-timeout <SEC> (default: {DEFAULT_STOP_TIMEOUT})",
                        "--open-browser",
                        "--data-dir <PATH>",
                        "--json",
                    ],
                },
                {
                    "syntax": "itrack.py ui | serve [--host <HOST>] [--port <PORT>] [--open-browser] [--background|-d|--detach] [--timeout <SEC>] [--data-dir <PATH>] [--json]",
                    "description": "Starts the Web UI server in foreground (default) or background (`--background` / `-d` / `--detach`).",
                    "options": ["--host", "--port", "--open-browser", "--background|-d|--detach", "--timeout", "--data-dir <PATH>", "--json"],
                },
            ],
        },
        {
            "group": "issues_crud_and_workflow",
            "title": "Issues CRUD, Search & Workflow",
            "commands": [
                {
                    "syntax": "itrack.py create | issue create --summary <TEXT> (--description <TEXT> | --description-file <PATH> | --description-stdin | --image <PATH> | --image-url <URL>) [options]",
                    "description": "Creates a sequential #N issue with mandatory single-line summary and mandatory non-empty rich-text description/image.",
                    "options": [
                        "--summary <TEXT> (required, single-line)",
                        "--description <HTML_OR_MD>",
                        "--description-file <PATH>",
                        "--description-stdin",
                        f"--status <{'|'.join(VALID_STATUSES)}> (default: {DEFAULT_STATUS})",
                        f"--priority <{'|'.join(VALID_PRIORITIES)}> (default: {DEFAULT_PRIORITY})",
                        f"--type <{'|'.join(VALID_ISSUE_TYPES)}> (default: {DEFAULT_ISSUE_TYPE})",
                        "--label <NAME> (repeatable)",
                        "--labels <CSV>",
                        "--assignee <USER>",
                        "--reporter <USER>",
                        "--milestone <NAME>",
                        "--due-date <YYYY-MM-DD>",
                        "--link <REL_TYPE>:<TARGET_NUM> (repeatable)",
                        "--image <PATH> (repeatable)",
                        "--image-alt <TEXT> (repeatable)",
                        "--image-url <URL_OR_DATA_URI> (repeatable)",
                        "--attach <PATH> (repeatable)",
                    ],
                },
                {
                    "syntax": "itrack.py todo add --summary <TEXT> (--description <TEXT> | --description-file <PATH> | --description-stdin | --image <PATH> | --image-url <URL>) [options]",
                    "description": "Convenience command to create a new 'todo' issue with mandatory summary and non-blank description/image.",
                    "options": ["Same options as `create` except `--type` (fixed to `todo`)"],
                },
                {
                    "syntax": "itrack.py todo list [filters...] [--search <QUERY>]",
                    "description": "Lists 'todo' issues with pagination, filtering, search, and sorting.",
                    "options": ["All `list` filter, pagination, archive, search, and sort flags except `--type`"],
                },
                {
                    "syntax": "itrack.py list | issue list [filters] [--search <QUERY>] [--page N] [--per-page N] [--sort-by FIELD] [--sort-order asc|desc]",
                    "description": "Lists issues with pagination, multi-field filtering, date bounds, full-text search, archive modes, and sorting.",
                    "options": [
                        "--page <N> (default: 1)",
                        "--per-page | --page-size <N> (default: 10)",
                        "--status <VAL> (repeatable or CSV)",
                        "--priority <VAL> (repeatable or CSV)",
                        "--type <VAL> (repeatable or CSV)",
                        "--label <NAME> (repeatable or CSV)",
                        "--assignee <USER>",
                        "--reporter <USER>",
                        "--milestone <NAME>",
                        "--created-from <DATE_OR_ISO>",
                        "--created-to <DATE_OR_ISO>",
                        "--updated-from <DATE_OR_ISO>",
                        "--updated-to <DATE_OR_ISO>",
                        "--search <QUERY>",
                        f"--sort-by <{'|'.join(VALID_SORT_FIELDS)}> (default: number)",
                        f"--sort-order <{'|'.join(VALID_SORT_ORDERS)}> (default: asc)",
                        "--include-archived",
                        "--archived-only",
                    ],
                },
                {
                    "syntax": "itrack.py search <QUERY> [list filters...]",
                    "description": "Full-text search across issue number, summary, rich-text description, image alt text, comments, and attachment filenames.",
                    "options": ["<QUERY>", "All list filter, pagination, archive, and sort flags"],
                },
                {
                    "syntax": "itrack.py find [<QUERY>] [list filters...] [--search <QUERY>]",
                    "description": "Flexible search/filter command supporting an optional positional query and/or structured list filters.",
                    "options": ["[<QUERY>]", "--search <QUERY>", "All list filter, pagination, archive, and sort flags"],
                },
                {
                    "syntax": "itrack.py show | view | issue show <N>",
                    "description": "Displays full issue details, relationships, attachments, comments, and activity audit trail.",
                    "options": ["<N> (N or #N)"],
                },
                {
                    "syntax": "itrack.py context | issue context <N>",
                    "description": f"Loads full issue details plus extracted {SYNC_POINT_MARKER} handoff comments and summary counts for fast agent pickup.",
                    "options": ["<N> (N or #N)"],
                },
                {
                    "syntax": "itrack.py edit | issue edit <N> [field flags...]",
                    "description": "Updates issue summary, rich-text description, embedded images, metadata, labels, and attachments.",
                    "options": [
                        "--summary <TEXT>",
                        "--description <TEXT> | --description-file <PATH> | --description-stdin",
                        "--image <PATH> | --image-alt <TEXT> | --image-url <URL>",
                        "--status <STATUS>",
                        "--priority <PRIORITY>",
                        "--type <TYPE>",
                        "--assignee <USER> | --unassign",
                        "--reporter <USER> | --clear-reporter",
                        "--milestone <NAME> | --clear-milestone",
                        "--due-date <YYYY-MM-DD> | --clear-due-date",
                        "--set-labels <CSV> | --clear-labels | --add-label <NAME> | --remove-label <NAME>",
                        "--attach <PATH> (repeatable) | --remove-attachment <ATT_ID> (repeatable)",
                    ],
                },
                {
                    "syntax": "itrack.py status <N> <STATUS>",
                    "description": f"Transitions issue workflow status ({'|'.join(VALID_STATUSES)}).",
                    "options": [],
                },
                {
                    "syntax": "itrack.py type | issue type <N> <TYPE>",
                    "description": f"Changes issue type ({'|'.join(VALID_ISSUE_TYPES)}).",
                    "options": [],
                },
                {
                    "syntax": "itrack.py close <N> | reopen <N>",
                    "description": "Closes an issue (sets status=closed and closed_at) or reopens a closed issue (sets status=open and clears closed_at).",
                    "options": [],
                },
                {
                    "syntax": "itrack.py clone <N> [--summary <TEXT>]",
                    "description": "Clones an existing issue into a new sequential #number.",
                    "options": ["--summary <TEXT>"],
                },
                {
                    "syntax": "itrack.py archive <N> | restore <N> | unarchive <N>",
                    "description": "Archives an issue out of default list/export views or restores an archived issue.",
                    "options": [],
                },
                {
                    "syntax": "itrack.py delete <N> --yes|-y",
                    "description": "Permanently deletes an issue and cleans up orphaned assets (requires explicit --yes / -y).",
                    "options": ["--yes | -y (required)"],
                },
            ],
        },
        {
            "group": "subresources_and_portability",
            "title": "Comments, Attachments, Relationships, Labels, Bulk & Export/Import",
            "commands": [
                {
                    "syntax": "itrack.py comment add <N> (--body <TEXT> | --body-file <PATH> | --stdin | --image <PATH> | --image-url <URL>) [--author <USER>] [--image-alt <TEXT>] [--attach <PATH>] [--sync-point] [--status <STATUS>]",
                    "description": f"Adds a rich-text comment (with optional inline images, attachments, {SYNC_POINT_MARKER} marker, and status update) to an issue.",
                    "options": ["--body", "--body-file", "--stdin", "--author", "--image", "--image-alt", "--image-url", "--attach", "--sync-point", "--status"],
                },
                {
                    "syntax": "itrack.py comment list <N> | comment show <N> <COMMENT_ID>",
                    "description": "Lists all comments on an issue or shows a specific comment.",
                    "options": [],
                },
                {
                    "syntax": "itrack.py comment edit <N> <COMMENT_ID> [--body <TEXT> | --body-file <PATH> | --stdin] [--author <USER>] [--image <PATH>] [--image-alt <TEXT>] [--image-url <URL>] [--attach <PATH>] [--remove-attachment <ATT_ID>] [--append] [--sync-point] [--status <STATUS>]",
                    "description": "Edits or appends to an existing comment (records is_edited=true and updated_at), updates attachments, optionally marks [SYNC-POINT], and optionally transitions status.",
                    "options": ["--body", "--body-file", "--stdin", "--author", "--image", "--image-alt", "--image-url", "--attach", "--remove-attachment", "--append", "--sync-point", "--status"],
                },
                {
                    "syntax": "itrack.py comment append <N> <COMMENT_ID> [--body <TEXT> | --body-file <PATH> | --stdin] [--author <USER>] [--image <PATH>] [--image-alt <TEXT>] [--image-url <URL>] [--attach <PATH>] [--sync-point] [--status <STATUS>]",
                    "description": "Appends rich-text logs, images, or attachments onto an existing comment.",
                    "options": ["--body", "--body-file", "--stdin", "--author", "--image", "--image-alt", "--image-url", "--attach", "--sync-point", "--status"],
                },
                {
                    "syntax": "itrack.py comment sync <N> [--comment-id <ID> | --replace-latest] [--status <STATUS>] (--body <TEXT> | --body-file <PATH> | --stdin | --image <PATH> | --image-url <URL>) [--author <USER>] [--image-alt <TEXT>] [--attach <PATH>] [--remove-attachment <ATT_ID>]",
                    "description": f"Creates or updates a {SYNC_POINT_MARKER} handoff comment so another agent can seamlessly pick up state and next steps.",
                    "options": ["--comment-id", "--replace-latest", "--status", "--body", "--body-file", "--stdin", "--author", "--image", "--image-alt", "--image-url", "--attach", "--remove-attachment"],
                },
                {
                    "syntax": "itrack.py comment delete <N> <COMMENT_ID> --yes|-y",
                    "description": "Deletes a comment permanently (requires --yes / -y).",
                    "options": ["--yes | -y (required)"],
                },
                {
                    "syntax": "itrack.py attachment add <N> <FILE_PATH> [--description <TEXT>] [--comment-id <ID>]",
                    "description": f"Attaches a non-empty local file to an issue or comment (scopes: {', '.join(VALID_ATTACHMENT_SCOPES)}).",
                    "options": ["--description <TEXT>", "--comment-id <ID>"],
                },
                {
                    "syntax": "itrack.py attachment list <N> [--comment-id <ID>]",
                    "description": "Lists attachments for an issue (or filtered to a specific comment).",
                    "options": ["--comment-id <ID>"],
                },
                {
                    "syntax": "itrack.py attachment download <N> <ATT_ID> [--output <PATH>]",
                    "description": "Downloads an attachment to a local file or directory path.",
                    "options": ["--output <PATH>"],
                },
                {
                    "syntax": "itrack.py attachment remove <N> <ATT_ID> [--yes|-y]",
                    "description": "Removes an attachment from an issue and cleans up unreferenced asset blobs.",
                    "options": ["--yes | -y"],
                },
                {
                    "syntax": "itrack.py link add <N> <REL_TYPE> <TARGET_N>",
                    "description": f"Links two issues using relationship type ({'|'.join(VALID_RELATIONSHIP_TYPES)}).",
                    "options": [],
                },
                {
                    "syntax": "itrack.py link list <N> | link remove <N> [<REL_ID>] [--type <REL_TYPE>] [--target <TARGET_N>]",
                    "description": "Lists or removes relationships on an issue.",
                    "options": ["--type <REL_TYPE>", "--target <TARGET_N>"],
                },
                {
                    "syntax": "itrack.py label list | label create <NAME> [--color <#HEX>] | label rename <OLD> <NEW> [--color <#HEX>] | label delete <NAME> --yes|-y",
                    "description": "Manages global label definitions and colors while keeping attached issues synchronized.",
                    "options": ["--color <#RGB|#RRGGBB>", "--yes | -y (required for delete)"],
                },
                {
                    "syntax": "itrack.py bulk update <N...> [--status <S>] [--priority <P>] [--type <T>] [--assignee <U>|--unassign] [--add-label <L>] [--remove-label <L>] [--set-labels <CSV>|--clear-labels]",
                    "description": "Bulk-updates status, priority, issue type, assignee, or labels across multiple issues atomically.",
                    "options": ["--status", "--priority", "--type", "--assignee", "--unassign", "--add-label", "--remove-label", "--set-labels", "--clear-labels"],
                },
                {
                    "syntax": "itrack.py bulk delete <N...> --yes|-y",
                    "description": "Bulk-deletes multiple issues permanently (requires --yes / -y).",
                    "options": ["--yes | -y (required)"],
                },
                {
                    "syntax": "itrack.py history <N>",
                    "description": "Displays the chronological per-issue activity audit log.",
                    "options": [],
                },
                {
                    "syntax": "itrack.py export [--format json|csv|markdown] [--output <PATH>] [--issue <N>] [list filters...] [--exclude-archived] [--search <QUERY>]",
                    "description": f"Exports issues (formats: {', '.join(VALID_EXPORT_FORMATS)}) including portable assets in JSON exports.",
                    "options": ["--format", "--output", "--issue", "--exclude-archived", "--include-archived", "--archived-only", "--search", "list filters"],
                },
                {
                    "syntax": "itrack.py import [<PATH> | --stdin]",
                    "description": "Imports issues, comments, labels, and portable assets from an iTrack JSON export file or stdin.",
                    "options": ["<PATH>", "--stdin"],
                },
            ],
        },
    ]


def build_options_payload() -> dict[str, Any]:
    """Return structured exhaustive option reference suitable for `--options --json`."""
    return {
        "ok": True,
        "version": VERSION,
        "sync_point_marker": SYNC_POINT_MARKER,
        "discovery_ladder": {
            "step_1_zero_arg": "itrack.py",
            "step_2_help": "itrack.py --help",
            "step_3_human": "itrack.py --options",
            "step_3_agent": "itrack.py --self-learn",
        },
        "global_flags": [
            {
                "flags": ["--data-dir <PATH>"],
                "env_var": "ITRACK_DATA_DIR",
                "default": f"./{DEFAULT_DATA_DIR_NAME}",
                "position_independent": True,
                "description": "Override backing data directory (before or after any subcommand).",
            },
            {
                "flags": ["--json"],
                "env_var": None,
                "default": False,
                "position_independent": True,
                "description": "Emit machine-readable JSON to stdout (including structured error envelopes on failure).",
            },
            {
                "flags": ["--actor <NAME>"],
                "env_var": "ITRACK_USER",
                "default": "anonymous",
                "position_independent": True,
                "description": "Actor/author identity recorded in activity history and default reporter/comment author.",
            },
            {
                "flags": ["-V", "--version"],
                "env_var": None,
                "default": None,
                "position_independent": False,
                "description": f"Show iTrack version ({VERSION}) and exit 0.",
            },
            {
                "flags": ["-h", "--help"],
                "env_var": None,
                "default": None,
                "position_independent": True,
                "description": "Top-level shows the discovery router; after a subcommand shows full subcommand usage.",
            },
            {
                "flags": ["--options"],
                "env_var": None,
                "default": False,
                "position_independent": False,
                "description": "Print this exhaustive CLI reference manual.",
            },
            {
                "flags": ["--self-learn"],
                "env_var": None,
                "default": False,
                "position_independent": False,
                "description": "Print the AI agent self-learning system prompt.",
            },
            {
                "flags": ["--init"],
                "env_var": None,
                "default": False,
                "position_independent": False,
                "description": "Initialize and verify an iTrack workspace directory (default: ./itrack-issues) and exit.",
            },
        ],
        "environment_variables": {
            "ITRACK_DATA_DIR": f"Default workspace data directory path when --data-dir is omitted (fallback: ./{DEFAULT_DATA_DIR_NAME}).",
            "ITRACK_USER": "Default --actor identity when --actor is omitted (fallback: 'anonymous').",
            "ITRACK_SERVER_SCRIPT": "Optional path override to itrack-server.py used by server start/restart.",
        },
        "enums": {
            "statuses": list(VALID_STATUSES),
            "default_status": DEFAULT_STATUS,
            "priorities": list(VALID_PRIORITIES),
            "default_priority": DEFAULT_PRIORITY,
            "issue_types": list(VALID_ISSUE_TYPES),
            "default_issue_type": DEFAULT_ISSUE_TYPE,
            "relationship_types": list(VALID_RELATIONSHIP_TYPES),
            "sort_fields": list(VALID_SORT_FIELDS),
            "sort_orders": list(VALID_SORT_ORDERS),
            "export_formats": list(VALID_EXPORT_FORMATS),
            "attachment_scopes": list(VALID_ATTACHMENT_SCOPES),
        },
        "workspace_and_provenance": {
            "default_data_dir_name": DEFAULT_DATA_DIR_NAME,
            "marker_filename": PROVENANCE_MARKER_FILENAME,
            "marker_type": PROVENANCE_MARKER_TYPE,
            "schema_version": PROVENANCE_SCHEMA_VERSION,
            "sqlite_table": "itrack_meta",
            "runtime_files": [
                SERVER_PID_FILENAME,
                SERVER_META_FILENAME,
                SERVER_LOG_FILENAME,
                SERVER_LOCK_FILENAME,
            ],
            "rejection_behavior": (
                "Non-empty directories without valid .itrack-marker.json, recognized legacy itrack.db, "
                "or isolated pre-init server runtime files are rejected with ConflictError (exit_code=1, HTTP 409) "
                "without writing any file into the foreign folder."
            ),
        },
        "validation_rules": [
            "Summary is mandatory, single-line (no \\n or \\r), and non-whitespace.",
            "Description and comment body require meaningful visible text or at least one image after XSS sanitization.",
            "Destructive commands (`delete`, `comment delete`, `label delete`, `bulk delete`) require `--yes` / `-y`.",
            "Dates (`--due-date`) require `YYYY-MM-DD`; filter bounds accept `YYYY-MM-DD` or ISO-8601 timestamps.",
            "Label names must be single-line, non-empty, and contain no commas; colors must be #RGB or #RRGGBB.",
            "Cannot combine multiple text sources (e.g. `--description` + `--description-file` + `--description-stdin`).",
            "Cannot combine positional `<QUERY>` and `--search` in `find`.",
            "Cannot combine `--comment-id` and `--replace-latest` in `comment sync`.",
            "Cannot combine `--exclude-archived`, `--include-archived`, and `--archived-only` in `export`.",
            "Cannot combine `--options` with `--self-learn` or with a subcommand.",
            "Cannot combine `--init` with `--options`, `--self-learn`, `--version`, `--help`, or a subcommand; positional `init` is not a subcommand and is rejected with exit 1.",
        ],
        "exit_codes": {
            "0": "Success (discovery, --init, queries, mutations, server lifecycle).",
            "1": "ValidationError (bad flags/inputs/missing --yes), ConflictError (foreign directory, invalid provenance, server_already_running, duplicate link/label), or ServerError.",
            "2": "NotFoundError (missing issue, comment, attachment, relationship, label, or asset).",
        },
        "json_contracts": {
            "error_envelope": {
                "ok": False,
                "error": "<error_code>",
                "message": "<human_readable_reason>",
                "exit_code": "<1_or_2>",
            },
            "note": "Always printed to stdout when `--json` is passed, while `Error: <message>` is also written to stderr.",
        },
        "command_groups": _build_command_groups(),
        "features": FEATURES_CATALOG,
    }


def render_options_manual() -> str:
    """Render the exhaustive human CLI manual for `itrack.py --options`."""
    payload = build_options_payload()
    enums = payload["enums"]
    lines: list[str] = [
        f"iTrack v{VERSION} — Exhaustive CLI Reference Manual (`itrack.py --options`)",
        "=" * 74,
        "",
        "1. SELF-DISCOVERY LADDER",
        "------------------------",
        "  itrack.py                  Print `Run:\\n    itrack.py --help` (exit 0, no disk writes)",
        "  itrack.py --help | -h      Print discovery router (--options for humans, --self-learn for agents)",
        "  itrack.py --options        Print this exhaustive reference manual (add --json for structured JSON)",
        "  itrack.py --self-learn     Print the AI agent autonomous training prompt (add --json for JSON)",
        "  itrack.py -V, --version    Print version and exit 0 (top-level discovery/info flag; pair optionally with --json)",
        "  itrack.py <cmd> --help     Print detailed argparse help for any subcommand",
        "",
        "2. GLOBAL OPTIONS (POSITION-INDEPENDENT BEFORE OR AFTER SUBCOMMAND)",
        "-------------------------------------------------------------------",
        f"  --data-dir <PATH>          Override workspace directory (env: ITRACK_DATA_DIR, default: ./{DEFAULT_DATA_DIR_NAME})",
        "  --json                     Emit machine-readable JSON to stdout (including error envelopes)",
        "  --actor <NAME>             Audit/reporter/comment author identity (env: ITRACK_USER, default: anonymous)",
        "  -h, --help                 Top-level discovery router, or subcommand usage when paired with a subcommand",
        "  Environment Variables:",
        *[f"    {env_name:<22} {env_desc}" for env_name, env_desc in payload["environment_variables"].items()],
        "",
        "3. WORKSPACE INITIALIZATION (`itrack-issues`) & PROVENANCE SAFETY",
        "-----------------------------------------------------------------",
        f"  Default data directory : ./{DEFAULT_DATA_DIR_NAME} (resolved relative to CWD unless --data-dir or ITRACK_DATA_DIR is set)",
        f"  Ownership markers      : {PROVENANCE_MARKER_FILENAME} (app='itrack', marker='{PROVENANCE_MARKER_TYPE}', schema_version={PROVENANCE_SCHEMA_VERSION})",
        "                           + SQLite `itrack_meta` table inside `itrack.db`",
        "  Safe initialization    : `itrack.py --init [--data-dir <PATH>] [--json]` creates and verifies the workspace.",
        "                           Re-running `--init` on a valid iTrack workspace is idempotent (exit 0).",
        "  Foreign-dir protection : Pre-existing non-empty folders lacking valid iTrack provenance are rejected cleanly",
        "                           with ConflictError (exit 1, HTTP 409) BEFORE creating server.lock, server.log, assets/, or itrack.db.",
        "  Runtime & Web UI setup : All headless CLI & self-discovery commands run on Python 3.10+ stdlib out of the box.",
        "                           For the Web UI / HTTP server, run: pip install -r itrack-requirements.txt",
        "",
        "4. CANONICAL ENUMS & DEFAULTS",
        "-----------------------------",
        f"  Statuses           : {', '.join(enums['statuses'])} (default: {enums['default_status']})",
        f"  Priorities         : {', '.join(enums['priorities'])} (default: {enums['default_priority']})",
        f"  Issue Types        : {', '.join(enums['issue_types'])} (default: {enums['default_issue_type']})",
        f"  Relationship Types : {', '.join(enums['relationship_types'])}",
        f"  Sort Fields        : {', '.join(enums['sort_fields'])} (aliases: id->number, created->created_at, updated->updated_at)",
        f"  Sort Orders        : {', '.join(enums['sort_orders'])} (default: asc)",
        f"  Export Formats     : {', '.join(enums['export_formats'])} (default: json)",
        f"  Attachment Scopes  : {', '.join(enums['attachment_scopes'])}",
        f"  Sync-Point Marker  : {payload['sync_point_marker']}",
        "",
        "5. COMPLETE COMMAND & OPTION COMBINATION REFERENCE",
        "--------------------------------------------------",
    ]
    for grp in payload["command_groups"]:
        lines.append(f"  [{grp['title']}]")
        for cmd in grp["commands"]:
            lines.append(f"    {cmd['syntax']}")
            lines.append(f"      {cmd['description']}")
            if cmd["options"]:
                lines.append("      Options:")
                for opt in cmd["options"]:
                    lines.append(f"        - {opt}")
        lines.append("")

    lines.extend(
        [
            "6. VALIDATION, XSS SANITIZATION & EXIT CODES",
            "--------------------------------------------",
            "  Exit 0 : Success.",
            "  Exit 1 : ValidationError (invalid flag/input/missing --yes), ConflictError (foreign dir, duplicate link/label, server_already_running), or ServerError.",
            "  Exit 2 : NotFoundError (missing issue, comment, attachment, relationship, label, or asset).",
            "  JSON Error Envelope (--json): {\"ok\": false, \"error\": \"<code>\", \"message\": \"<reason>\", \"exit_code\": 1|2}",
            "  Validation Rules:",
        ]
    )
    for rule in payload["validation_rules"]:
        lines.append(f"    * {rule}")
    lines.extend(
        [
            "  XSS Sanitization: HTML/Markdown is sanitized (`<script>`, `<iframe>`, `on*` handlers, `javascript:` URLs stripped;",
            "                    safe formatting, tables/lists/code/blockquotes, http(s)/mailto links, uploaded/data-URI/URL images preserved).",
            "",
            "7. COMMON END-TO-END WORKFLOWS",
            "------------------------------",
            "  Initialize & start tracking:",
            "    itrack.py --init --json",
            "    itrack.py create --summary \"Fix auth token refresh\" --description \"## Details\\nRefresh fails on 401.\" --priority high --type bug --label auth,backend --attach trace.log",
            "    itrack.py todo add --summary \"Rotate staging API keys\" --description \"Verify expiry and update secrets.\" --priority medium",
            "    itrack.py todo list --status open --json",
            "    itrack.py find \"auth\" --status open --type bug --json",
            "    itrack.py list --status open --priority high --sort-by priority --sort-order desc",
            "    itrack.py context 1 --json",
            "    itrack.py type 1 task --json",
            "    itrack.py comment add 1 --body \"Reproduced in staging.\" --attach repro.json",
            "    itrack.py comment append 1 1 --body \"Added patch verification logs.\" --status in_progress",
            "    itrack.py comment sync 1 --replace-latest --body \"Current state: tests green; Next: merge PR.\" --status resolved",
            "    itrack.py bulk update 1 2 --type todo --priority high --json",
            "    itrack.py status 1 in_progress && itrack.py close 1",
            "  Launch Web UI for a human:",
            "    itrack.py server start --host 127.0.0.1 --port 8000 --json",
            "    itrack.py server status --json",
            "    itrack.py server stop --json",
            "",
            f"8. SUPPORTED FEATURE CATALOG ({len(FEATURES_CATALOG)} FEATURES)",
            "------------------------------------------------",
        ]
    )
    for feat in FEATURES_CATALOG:
        lines.append(f"  - {feat['slug']}: {feat['title']}")
        lines.append(f"      CLI: {feat['cli_command']}")
        lines.append(f"      UI : {feat['ui_location']}")
    return "\n".join(lines) + "\n"


def build_self_learn_payload() -> dict[str, Any]:
    """Return structured AI-agent training specification for `--self-learn --json`."""
    options_data = build_options_payload()
    return {
        "ok": True,
        "role": "autonomous_itrack_cli_agent",
        "version": VERSION,
        "prompt": render_self_learn_prompt(),
        "rules": {
            "always_init_first": f"Run `itrack.py --init --json` before mutating or starting the server if workspace status is unknown (default dir: ./{DEFAULT_DATA_DIR_NAME}).",
            "always_use_json": "Always pass `--json` on CLI calls so outputs and errors parse deterministically.",
            "non_interactive": "Never expect interactive prompts; pass `--yes` for deletes and `--body-file` / `--stdin` / `--description-file` / `--description-stdin` for multi-line rich text.",
            "never_force_foreign_dirs": "If `--init` or any command fails with `foreign_directory` or `invalid_provenance` (exit 1), stop and ask the user or target a clean `--data-dir` path.",
            "never_modify_itrack_source": "NEVER modify, edit, patch, rewrite, or touch any source code, entrypoints (itrack.py, itrack-server.py), itrack_core modules/eggs, or internal files of this iTrack issue-tracking system at all—treat iTrack strictly as an immutable tool and operate it solely through itrack.py CLI commands.",
            "change_first_check_existing": "Whenever the user asks for any change (starting a new change or continuing an existing change), first check existing issues (`find`, `search`, `list`, `todo list`) and appropriately update the issue tracker status lifecycle first: if no connected issue exists, first create a new issue of an appropriate type (bug|feature|task|improvement|todo) with self-generated number, mandatory single-line summary, and non-blank description in the `open` lifecycle state, then move it to `in_progress` (`status <N> in_progress` or `comment add ... --status in_progress`) when starting work; if an existing issue matches, load it (`context`/`show`), transition its lifecycle status to `in_progress` as work starts/resumes, and continue updating status via comments and ticket lifecycle transitions.",
            "status_lifecycle_first": "Always keep the issue ticket's status lifecycle (`open` -> `in_progress` -> `blocked` | `resolved` | `closed`) synchronized with your work: create new change tickets in `open`, move the ticket to `in_progress` first when starting or resuming work (`itrack.py status <N> in_progress --json` or `--status in_progress` on comment commands), and continuously reflect progress via both comments and ticket status changes (`blocked`, `resolved`, `closed`, or `reopen` -> `in_progress`).",
            "progress_comments_and_attachments": "Update progress on active issues using comments (`comment add`, `comment edit`, `comment append`) with logs, screenshots, or attachments (`--attach`, `--image`, `attachment add`) as needed to maintain issue state.",
            "space_discretion_and_discipline": "Do NOT overdo comments or attachments—respect space constraints and exercise discretion on when to add a new comment vs edit/append an existing one vs skip commenting, when to upload attachments, and which issue type to choose.",
            "sync_point_handoff": f"Maintain concise {SYNC_POINT_MARKER} comments (`comment sync`, `comment add --sync-point`, or `comment edit --sync-point`) recording current state and exact next steps so another agent can automatically read issues (`context`/`show`) and pick up seamlessly.",
            "exit_codes": options_data["exit_codes"],
            "error_schema": options_data["json_contracts"]["error_envelope"],
        },
        "enums": options_data["enums"],
        "command_groups": options_data["command_groups"],
    }


def render_self_learn_prompt() -> str:
    """Render comprehensive, self-contained AI agent system/training prompt (`itrack.py --self-learn`)."""
    lines: list[str] = [
        f"# iTrack v{VERSION} — AI Agent Autonomous Operating Prompt (`--self-learn`)",
        "",
        "## 1. Mission & Mental Model",
        "You are operating **iTrack**, a local SQLite + FTS5 + local-asset issue tracker with 100% parity between its",
        "headless CLI (`itrack.py`) and its optional Web UI (`itrack-server.py`).",
        "As an AI agent, you MUST drive iTrack entirely through deterministic, non-interactive `itrack.py` CLI invocations",
        "with `--json`. Only start the HTTP server (`itrack.py server start`) when a human wants the Web UI or REST API.",
        "- **Zero-dependency CLI**: Self-discovery and headless CLI commands run out-of-the-box on Python 3.10+ standard library;",
        "  install optional Web UI / server dependencies with `pip install -r itrack-requirements.txt`.",
        "- **STRICT IMMUTABILITY RULE — DO NOT MODIFY iTrack SOURCE CODE AT ALL**: NEVER modify, edit, patch, rewrite, or touch any source code or packaged files of this iTrack issue-tracking system (`itrack.py`, `itrack-server.py`, `itrack_core/`, `itrack_core-*.egg`, or `itrack-requirements.txt`) at all. Treat iTrack strictly as a read-only external tool and interact with it exclusively via its CLI.",
        "",
        "## 2. Workspace Initialization & Provenance Safety (Mandatory First Step)",
        f"- Default workspace directory: `./{DEFAULT_DATA_DIR_NAME}` (overridden by `--data-dir <PATH>` or env `ITRACK_DATA_DIR`).",
        f"- Ownership proof: every valid iTrack workspace carries `{PROVENANCE_MARKER_FILENAME}` (`app='itrack'`,",
        f"  `marker='{PROVENANCE_MARKER_TYPE}'`, `schema_version={PROVENANCE_SCHEMA_VERSION}`) and an `itrack_meta` SQLite table.",
        "- Initialize & verify safely before first use:",
        "    `itrack.py --init --json`  (or `itrack.py --init --data-dir /path/to/dir --json`)",
        "- Success JSON includes: `{\"ok\": true, \"initialized\": true, \"verified\": true, \"data_dir\": \"...\", \"workspace_id\": \"...\", \"already_initialized\": false|true}`.",
        "- **CRITICAL**: Never try to bypass `foreign_directory` or `invalid_provenance` errors (`exit_code=1`). iTrack refuses to write",
        "  `server.lock`, `server.log`, `assets/`, or `itrack.db` into an unrelated non-empty directory. Choose a clean `--data-dir` instead.",
        "",
        "## 3. Non-Interactive Deterministic Invocation Rules",
        "1. **Always pass `--json`**: Global flags (`--data-dir <PATH>`, `--json`, `--actor <NAME>`) work in ANY position (before or after subcommand).",
        "2. **Set `--actor <YOUR_AGENT_OR_USER_NAME>`** (or `ITRACK_USER`) so audit logs (`history`) clearly attribute your changes.",
        "3. **Destructive actions require `--yes` / `-y`**: `delete <N> --yes`, `comment delete <N> <CID> --yes`, `label delete <NAME> --yes`, `bulk delete <N...> --yes`.",
        "4. **Multi-line rich text**: Use `--description-file <PATH>` / `--description-stdin` on `create`/`edit`, and `--body-file <PATH>` / `--stdin` on `comment add`/`edit`.",
        "5. **Never combine mutually exclusive sources**: Pick ONE of inline (`--description`/`--body`), file (`--description-file`/`--body-file`), or stdin (`--description-stdin`/`--stdin`).",
        "",
        "## 4. Exact Exit Codes & JSON Response / Error Schemas",
        "- `exit_code = 0`: Command succeeded. Parse stdout as JSON.",
        "- `exit_code = 1`: `ValidationError` (bad arguments, missing `--yes`, empty summary/description), `ConflictError` (`foreign_directory`, `invalid_provenance`, `server_already_running`, duplicate link/label), or `ServerError`.",
        "- `exit_code = 2`: `NotFoundError` (issue, comment, attachment, relationship, label, or asset does not exist).",
        "- **JSON Error Envelope (written to stdout when `--json` is passed; human message also on stderr)**:",
        "  ```json",
        "  {",
        "    \"ok\": false,",
        "    \"error\": \"validation_error | conflict_error | foreign_directory | invalid_provenance | not_found | server_already_running | ...\",",
        "    \"message\": \"Human-readable explanation\",",
        "    \"exit_code\": 1",
        "  }",
        "  ```",
        "",
        "## 5. Canonical Enums & Validation Constraints",
        f"- `status`: {' | '.join(VALID_STATUSES)} (default: `{DEFAULT_STATUS}`)",
        f"- `priority`: {' | '.join(VALID_PRIORITIES)} (default: `{DEFAULT_PRIORITY}`)",
        f"- `type`: {' | '.join(VALID_ISSUE_TYPES)} (default: `{DEFAULT_ISSUE_TYPE}`)",
        "  - Choose `bug` for defects/regressions, `feature` for new capabilities, `task` for general engineering work, `improvement` for refactors/UX/perf enhancements, and `todo` for actionable checklist items or follow-ups.",
        f"- `relation_type`: {' | '.join(VALID_RELATIONSHIP_TYPES)}",
        f"- `sort_by`: {' | '.join(VALID_SORT_FIELDS)} (default: `number`) | `sort_order`: {' | '.join(VALID_SORT_ORDERS)} (default: `asc`)",
        f"- `export --format`: {' | '.join(VALID_EXPORT_FORMATS)} (default: `json`)",
        f"- `sync_point_marker`: `{SYNC_POINT_MARKER}` (case-insensitive handoff marker inside comments)",
        "- `summary`: Mandatory, single-line (NO `\\n` or `\\r`), non-whitespace. Issue numbers (#1, #2, ...) are always self-generated.",
        "- `description` / comment `body`: Mandatory non-empty rich text (HTML or Markdown) or at least one `--image` / `--image-url`.",
        "- `--due-date`: Strictly `YYYY-MM-DD`. Label names: single-line, no commas.",
        "",
        "## 6. Complete Command Playbook (100% Feature Parity)",
        "### Workspace & Discovery",
        "  itrack.py --init [--data-dir <PATH>] --json",
        "  itrack.py features --json | itrack.py --options --json | itrack.py <subcmd> --help",
        "### Issues CRUD, Search & Workflow",
        "  itrack.py create --summary \"...\" --description \"...\" [--priority P] [--type T] [--status S] [--label L] [--labels A,B] [--assignee U] [--reporter U] [--milestone M] [--due-date YYYY-MM-DD] [--link TYPE:N] [--image PATH] [--image-alt TEXT] [--image-url URL] [--attach PATH] --json",
        "  itrack.py todo add --summary \"...\" --description \"...\" [--priority P] [--status S] [--label L] [--attach PATH] --json",
        "  itrack.py todo list [--status S] [--priority P] [--search Q] [--page 1] [--per-page 20] --json",
        "  itrack.py list [--page 1] [--per-page 20] [--status S] [--priority P] [--type T] [--label L] [--assignee U] [--reporter U] [--milestone M] [--created-from D] [--created-to D] [--updated-from D] [--updated-to D] [--search Q] [--sort-by FIELD] [--sort-order asc|desc] [--include-archived | --archived-only] --json",
        "  itrack.py search \"<QUERY>\" [same filter/pagination/sort flags] --json",
        "  itrack.py find [\"<QUERY>\"] [--search \"<QUERY>\"] [same filter/pagination/sort flags] --json",
        "  itrack.py show <N> --json   (alias: `view`) | itrack.py context <N> --json",
        "  itrack.py edit <N> [--summary ...] [--description ...|--description-file ...|--description-stdin] [--status ...] [--priority ...] [--type ...] [--assignee U|--unassign] [--reporter U|--clear-reporter] [--milestone M|--clear-milestone] [--due-date YYYY-MM-DD|--clear-due-date] [--set-labels A,B|--clear-labels|--add-label L|--remove-label L] [--image PATH] [--image-alt TEXT] [--image-url URL] [--attach PATH] [--remove-attachment ID] --json",
        "  itrack.py status <N> <STATUS> --json | type <N> <TYPE> --json | close <N> --json | reopen <N> --json | clone <N> [--summary ...] --json",
        "  itrack.py archive <N> --json | restore <N> --json | delete <N> --yes --json",
        "### Comments, Sync Points, Attachments, Relationships, Labels, Bulk & Portability",
        "  itrack.py comment add <N> (--body ... | --body-file ... | --stdin | --image ... | --image-url ...) [--author U] [--image-alt ...] [--attach PATH] [--sync-point] [--status S] --json",
        "  itrack.py comment list <N> --json | comment show <N> <CID> --json | comment delete <N> <CID> --yes --json",
        "  itrack.py comment edit <N> <CID> [--body ...|--body-file ...|--stdin] [--author U] [--image PATH] [--image-alt TEXT] [--image-url URL] [--attach ...] [--remove-attachment ID] [--append] [--sync-point] [--status S] --json",
        "  itrack.py comment append <N> <CID> [--body ...|--body-file ...|--stdin] [--author U] [--image PATH] [--image-alt TEXT] [--image-url URL] [--attach PATH] [--sync-point] [--status S] --json",
        "  itrack.py comment sync <N> [--comment-id CID | --replace-latest] [--status S] (--body ...|--body-file ...|--stdin|--image PATH|--image-alt TEXT|--image-url URL) [--author U] [--attach PATH] [--remove-attachment ID] --json",
        "  itrack.py attachment add <N> <FILE> [--description TEXT] [--comment-id CID] --json",
        "  itrack.py attachment list <N> [--comment-id CID] --json | attachment download <N> <ATT_ID> [--output PATH] --json | attachment remove <N> <ATT_ID> --yes --json",
        "  itrack.py link add <N> <blocks|blocked_by|relates_to|duplicates> <TARGET_N> --json",
        "  itrack.py link list <N> --json | link remove <N> [<REL_ID>] [--type TYPE --target TARGET_N] --json",
        "  itrack.py label list --json | label create <NAME> [--color #RRGGBB] --json | label rename <OLD> <NEW> [--color #RRGGBB] --json | label delete <NAME> --yes --json",
        "  itrack.py bulk update <N1> <N2> ... [--status S] [--priority P] [--type T] [--assignee U|--unassign] [--add-label L] [--remove-label L] [--set-labels CSV|--clear-labels] --json",
        "  itrack.py bulk delete <N1> <N2> ... --yes --json",
        "  itrack.py history <N> --json",
        "  itrack.py export [--format json|csv|markdown] [--output PATH] [--issue N] [filters...] [--exclude-archived|--include-archived|--archived-only] [--search Q] --json",
        "  itrack.py import (<PATH> | --stdin) --json",
        "### Background Server & Web UI for Humans",
        "  itrack.py server start [--host 127.0.0.1] [--port 8000|0] [--timeout 15] --json",
        "  itrack.py server status --json | server restart [--host ...] [--port ...] --json | server stop [--force] --json",
        "  (Aliases: `start`, `stop`, `ui --background`, `serve --background`)",
        "",
        "## 7. AI Agent Change-Tracking, Progress & Sync-Point Protocol",
        "Follow these operating guidelines on every user request:",
        "1. **Check Existing Issues & First Appropriately Update the Issue Tracker Status Lifecycle**:",
        "   - Whenever the user asks for ANY change—whether to **start a new change** or **continue an existing change**—you MUST search/list existing issues first (`itrack.py find \"<keywords>\" --include-archived --json`, `itrack.py list --json`, or `itrack.py todo list --json`) and **first appropriately update the issue tracker status lifecycle** before performing the work:",
        "   - **New change (issue does not already exist)**: First create a new issue of an appropriate type (`bug`, `feature`, `task`, `improvement`, or `todo`) in the initial `open` lifecycle state (`DEFAULT_STATUS = \"open\"`, e.g., `itrack.py create ... --status open --json` or `itrack.py todo add ... --json`). Issue numbers are ALWAYS self-generated; a single-line `--summary` is mandatory, and `--description` must be non-blank (or include an image). Then, as soon as you start work on it, move the ticket to `in_progress` (`itrack.py status <N> in_progress --json` or `itrack.py comment add <N> --body \"...\" --status in_progress --json`).",
        "   - **Continuing an existing change**: Load that connected issue (`itrack.py context <N> --json` or `itrack.py show <N> --json`) and first update its lifecycle status appropriately before resuming work—for example transitioning an `open`, `blocked`, or `closed` (`itrack.py reopen <N> --json`) ticket to `in_progress` (`itrack.py status <N> in_progress --json`, or `comment add` / `comment append` with `--status in_progress`).",
        "2. **Continuously Maintain Status via Comments & Lifecycle Transitions**:",
        "   - Whatever the user asks you to do, appropriately continue status both by adding/editing/appending progress comments (`comment add`, `comment edit --append`, `comment append`)—with concise logs, verification results, screenshots (`--image`), or file attachments (`--attach` / `attachment add`)—AND by changing the lifecycle status of the issue ticket itself (`status <N> <STATUS>`, `close <N>`, `reopen <N>`, or `--status <STATUS>` on comment commands): e.g., `in_progress` while actively working, `blocked` when waiting on an external blocker, `resolved` when implemented/verified, and `closed` when complete.",
        "3. **Respect Space Constraints & Exercise Discretion**:",
        "   - Do NOT overdo comments or attachments. Respect space constraints: avoid noisy per-micro-step comments, prefer editing or appending onto an existing progress comment when appropriate, skip trivial comments, only upload relevant logs/screenshots/artifacts, and use good judgment when choosing the issue type or lifecycle transition.",
        f"4. **Maintain Clear `{SYNC_POINT_MARKER}` Handoff Comments**:",
        f"   - Add or update a `{SYNC_POINT_MARKER}` comment (`itrack.py comment sync <N> ...`, `comment add --sync-point`, or `comment edit --sync-point`) summarizing current state, files/decisions completed, and exact next steps so another agent can automatically read the issues (`itrack.py context <N> --json` / `show`) and pick up at the exact point.",
        "5. **Never Modify iTrack System Source Code**:",
        "   - Do NOT change any source code or packaged files of this iTrack issue-tracking system at all. Apply user-requested code changes only to the target project being tracked, never to iTrack itself.",
        "",
        "## 8. Multi-Step Autonomous Agent Workflows",
        "- **Triage, Create in `open`, Start in `in_progress` & Complete**:",
        "  1. `itrack.py --init --json`",
        "  2. `itrack.py find \"<keywords>\" --include-archived --json` (avoid filing duplicates)",
        "  3. `itrack.py create --summary \"...\" --description-file /tmp/report.md --priority high --type bug --status open --label triage --actor agent-bot --json` (or `itrack.py todo add ...`)",
        "  4. `itrack.py status <N> in_progress --actor agent-bot --json` (move ticket to `in_progress` immediately when starting work)",
        "- **Continue Existing Issue, Move to `in_progress`, Append Logs & Save Sync Point**:",
        "  1. `itrack.py context 1 --json` (read issue, comments, attachments, and latest `[SYNC-POINT]`)",
        "  2. `itrack.py status 1 in_progress --actor agent-bot --json` (first update ticket lifecycle before continuing work)",
        "  3. `itrack.py link add 2 blocks 1 --json`",
        "  4. `itrack.py comment append 1 <CID> --stdin --attach error.log --status in_progress --actor agent-bot --json < note.md`",
        "  5. `itrack.py comment sync 1 --replace-latest --body \"Current state: fix verified; Next: await review.\" --status resolved --actor agent-bot --json`",
        "- **Hand Off Web UI to Human**:",
        "  1. `itrack.py server start --host 127.0.0.1 --port 0 --json` -> read `url` from JSON and present it to the human.",
        "  2. When done, `itrack.py server stop --json`.",
        "",
        "## 9. Anti-Pitfall Checklist",
        "- NEVER put newlines inside `--summary`.",
        "- NEVER pass empty strings, whitespace-only HTML (`<p>&nbsp;</p>`), or `<script>`-only payloads as descriptions/comments (rejected with exit 1).",
        "- NEVER pass empty 0-byte files to `--attach` or `attachment add`.",
        "- NEVER forget `--yes` on `delete`, `comment delete`, `label delete`, or `bulk delete`.",
        "- NEVER assume `server start` runs on a foreign non-empty folder; always `--init` first and respect `ConflictError`.",
        "- NEVER invoke positional `init` as a subcommand (it is rejected with exit 1); always use the `--init` option flag learned here.",
        "- NEVER modify, edit, or patch any source code or packaged files of this iTrack system itself at all.",
    ]
    return "\n".join(lines) + "\n"
