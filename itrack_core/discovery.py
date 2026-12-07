"""Self-discovery ladder texts, exhaustive --options manual, and --self-learn agent prompt."""

from __future__ import annotations

from typing import Any

from itrack_core.models import (
    DEFAULT_BACKUP_KEEP,
    DEFAULT_ISSUE_TYPE,
    DEFAULT_PRIORITY,
    DEFAULT_STATUS,
    FEATURES_CATALOG,
    SINGLETON_REPO_TYPE,
    SYNC_POINT_MARKER,
    VALID_ATTACHMENT_SCOPES,
    VALID_BOARD_GROUP_BY,
    VALID_COMMENT_TAGS,
    VALID_COMMIT_LINK_KINDS,
    VALID_DISPLAY_MODES,
    VALID_EVENT_TYPES,
    VALID_EXPORT_FORMATS,
    VALID_HOOK_ACTIONS,
    VALID_ISSUE_TYPES,
    VALID_PRIORITIES,
    VALID_RELATIONSHIP_TYPES,
    VALID_RELEASE_STATUSES,
    VALID_REMOTE_PROVIDERS,
    VALID_REVIEW_STATES,
    VALID_SEARCH_ENTITIES,
    VALID_SEARCH_FIELDS,
    VALID_SEARCH_MODES,
    VALID_SEARCH_SORTS,
    VALID_SORT_FIELDS,
    VALID_SORT_ORDERS,
    VALID_STATUSES,
    VALID_TUI_VIEWS,
    VALID_VERIFICATION_STATUSES,
    VALID_VIEW_MODES,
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
                    "syntax": "itrack.py --self-learn [--compact|--full] [--json]",
                    "description": "Self-contained AI agent operating prompt: default (~20 KB, truncation-safe across Claude/Codex/Copilot/Cursor), `--compact` (~5 KB core contract for fast/constrained shells), or `--full` (exhaustive prompt + complete option manual).",
                    "options": ["--compact", "--full", "--json"],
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
                        f"Initializes and verifies the Git-safe iTrack workspace directory (default: ./{DEFAULT_DATA_DIR_NAME}), "
                        f"writing {PROVENANCE_MARKER_FILENAME}, SQLite `itrack_meta` provenance metadata, and a Git-safe `.gitignore` "
                        "(ignoring only ephemeral server/WAL files while keeping `itrack.db`, `.itrack-marker.json`, and `assets/` tracked). "
                        "Idempotent on valid iTrack directories; rejects unrelated non-empty folders with exit code 1."
                    ),
                    "options": ["--data-dir <PATH>", "--json"],
                },
                {
                    "syntax": "itrack.py onboard status|install|remove [--repo <PATH>] [--files AGENTS.md,CLAUDE.md,.github/copilot-instructions.md,GEMINI.md,.cursor/rules/itrack.mdc] [--force] [--json]",
                    "description": (
                        "Inspects Bootstrap vs. Continuation Mode readiness and non-destructively installs, updates, or removes "
                        "the fenced Continuation Mode instructions block in host-repo instruction files (default: AGENTS.md, CLAUDE.md, .github/copilot-instructions.md, GEMINI.md, .cursor/rules/itrack.mdc)."
                    ),
                    "options": ["--repo <PATH>", "--files <CSV>", "--force", "--json"],
                },
                {
                    "syntax": "itrack.py resume [--all|--include-closed] [--include-archived] [--status <S>] [--limit N] [--display auto|cli|markdown|ide] [--open-images] [--json]",
                    "description": (
                        "Scans all active/interrupted issues (in_progress, on_hold, blocked, in_review) plus open issues carrying "
                        f"{SYNC_POINT_MARKER} comments and returns a structured next-session resume briefing."
                    ),
                    "options": ["--all", "--include-closed", "--include-archived", "--status <S>", "--limit <N>", "--display <auto|cli|markdown|ide>", "--open-images", "--json"],
                },
                {
                    "syntax": "itrack.py asset open <ASSET_ID> [--no-launch] [--json] | asset meta <ASSET_ID> [--json]",
                    "description": "Resolves local_path, clickable file_url, and live http_url for an uploaded image/file asset and optionally opens it in the OS viewer/browser.",
                    "options": ["--no-launch", "--json"],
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
                    "syntax": "itrack.py create | issue create --summary <TEXT> (--description <TEXT> | --description-file <PATH> | --description-stdin | --editor | --image <PATH> | --image-url <URL>) [options]",
                    "description": "Creates a sequential #N issue with mandatory single-line summary and mandatory non-empty rich-text description/image.",
                    "options": [
                        "--summary <TEXT> (required, single-line)",
                        "--description <HTML_OR_MD>",
                        "--description-file <PATH>",
                        "--description-stdin",
                        "--editor [--editor-cmd <CMD>] (human opt-in interactive external editor)",
                        f"--status <{'|'.join(VALID_STATUSES)}> (default: {DEFAULT_STATUS})",
                        f"--priority <{'|'.join(VALID_PRIORITIES)}> (default: {DEFAULT_PRIORITY})",
                        f"--type <{'|'.join(VALID_ISSUE_TYPES)}> (default: {DEFAULT_ISSUE_TYPE})",
                        "--label <NAME> (repeatable)",
                        "--labels <CSV>",
                        "--assignee <USER>",
                        "--reporter <USER>",
                        "--milestone <NAME>",
                        "--due-date <YYYY-MM-DD>",
                        "--parent <N>",
                        "--checklist <TITLE> (repeatable)",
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
                        "--ready",
                        "--parent <N>",
                    ],
                },
                {
                    "syntax": "itrack.py search [<QUERY>] [--mode grouped|hits] [--entity CSV] [--in CSV] [--regex] [--fuzzy] [--facets|--no-facets] [--explain] [--compact --max-tokens 1500] [--save-view NAME] [--history|--clear-history|--syntax] [list filters...]",
                    "description": "Unified full-workspace search across issues, comments, checklists, labels, file scopes, linked commits, verifications, reviews, attachments & repo log with GitHub/Linear query DSL (`status:`, `type:`, `priority:`, `label:`, `assignee:`, `tag:`, `scope:`, `sha:`, `review:`, `verify:`, `has:`, `is:`, `created:/updated:/due:`, `in:`, `entity:`, `sort:`, `\"phrase\"`, `OR`, `-neg`, `/regex/`), weighted BM25 ranking, highlighted snippets, live facets, typo-tolerant fuzzy & automatic 'Did you mean?', workspace search history, and LLM --compact packing.",
                    "options": [
                        "[<QUERY>]",
                        "--mode grouped|hits",
                        "--entity <issue|comment|checklist|commit|verification|review|attachment>",
                        "--in <summary|description|comments|checklist|labels|scopes|commits|verifications|reviews|attachments>",
                        "--tag <COMMENT_TAG>",
                        "--regex",
                        "--fuzzy",
                        "--facets | --no-facets",
                        "--explain",
                        "--compact --max-tokens <N>",
                        "--save-view <NAME>",
                        "--history | --clear-history | --no-history | --syntax",
                        "All list filter, pagination, archive, and sort flags (default sort: relevance)",
                    ],
                },
                {
                    "syntax": "itrack.py find [<QUERY>] [list filters...] [--search <QUERY>]",
                    "description": "Flexible search/filter command supporting an optional positional query and/or structured list filters.",
                    "options": ["[<QUERY>]", "--search <QUERY>", "All list filter, pagination, archive, and sort flags"],
                },
                {
                    "syntax": "itrack.py show | view | issue show <N> [--display auto|cli|markdown|ide] [--open-images]",
                    "description": "Displays full issue details, relationships, attachments, comments, and activity audit trail with caller-aware media links.",
                    "options": ["<N> (N or #N)", "--display <auto|cli|markdown|ide>", "--open-images"],
                },
                {
                    "syntax": "itrack.py context | issue context <N> [--display auto|cli|markdown|ide] [--open-images]",
                    "description": f"Loads full issue details plus extracted {SYNC_POINT_MARKER} handoff comments and summary counts for fast agent pickup.",
                    "options": ["<N> (N or #N)", "--display <auto|cli|markdown|ide>", "--open-images"],
                },
                {
                    "syntax": "itrack.py edit | issue edit <N> [field flags...]",
                    "description": "Updates issue summary, rich-text description, embedded images, metadata, labels, and attachments.",
                    "options": [
                        "--summary <TEXT>",
                        "--description <TEXT> | --description-file <PATH> | --description-stdin | --editor [--editor-cmd <CMD>]",
                        "--image <PATH> | --image-alt <TEXT> | --image-url <URL>",
                        "--status <STATUS>",
                        "--priority <PRIORITY>",
                        "--type <TYPE>",
                        "--assignee <USER> | --unassign",
                        "--reporter <USER> | --clear-reporter",
                        "--milestone <NAME> | --clear-milestone",
                        "--due-date <YYYY-MM-DD> | --clear-due-date",
                        "--parent <N> | --clear-parent",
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
                    "syntax": "itrack.py comment add <N> (--body <TEXT> | --body-file <PATH> | --stdin | --editor | --image <PATH> | --image-url <URL>) [--author <USER>] [--image-alt <TEXT>] [--attach <PATH>] [--sync-point] [--status <STATUS>] [--auto-git [--repo <PATH>]] [--commit-sha <SHA>] [--git-branch <BRANCH>] [--release-tag <TAG>] [--release-status <local_only|pushed|tagged|released>] [--commit-url <URL>] [--release-url <URL>]",
                    "description": f"Adds a rich-text comment (with optional inline images, attachments, Git commit & GitHub release traceability metadata, {SYNC_POINT_MARKER} marker, and status update) to an issue.",
                    "options": ["--body", "--body-file", "--stdin", "--editor", "--editor-cmd", "--author", "--image", "--image-alt", "--image-url", "--attach", "--sync-point", "--status", "--auto-git", "--repo", "--commit-sha", "--git-branch", "--release-tag", "--release-status", "--commit-url", "--release-url"],
                },
                {
                    "syntax": "itrack.py comment list [<N> | --all] [--issue <N>] [--page N] [--per-page N] [--author U] [--search Q] [--sort-order asc|desc] [--include-archived] [--display auto|cli|markdown|ide] [--open-images] | comment show [<N>] <COMMENT_ID_OR_C_ID> [--display auto|cli|markdown|ide] [--open-images]",
                    "description": "Lists comments for one issue or across all issues in a paginated fashion (each comment carries a globally unique `C-<ID>` identifier, permalink, and caller-aware embedded media links) or shows a single comment directly by `C-<ID>`.",
                    "options": ["--all", "--issue", "--page", "--per-page|--page-size", "--author", "--search", "--sort-order", "--include-archived", "--display <auto|cli|markdown|ide>", "--open-images"],
                },
                {
                    "syntax": "itrack.py comment edit <N> <COMMENT_ID> [--body <TEXT> | --body-file <PATH> | --stdin | --editor] [--editor-cmd <CMD>] [--author <USER>] [--image <PATH>] [--image-alt <TEXT>] [--image-url <URL>] [--attach <PATH>] [--remove-attachment <ATT_ID>] [--append] [--sync-point] [--status <STATUS>]",
                    "description": "Edits or appends to an existing comment (records is_edited=true and updated_at), updates attachments, optionally marks [SYNC-POINT], and optionally transitions status. Humans can pass --editor to edit the current rich-text comment in $ITRACK_EDITOR/$VISUAL/$EDITOR.",
                    "options": ["--body", "--body-file", "--stdin", "--editor", "--editor-cmd", "--author", "--image", "--image-alt", "--image-url", "--attach", "--remove-attachment", "--append", "--sync-point", "--status"],
                },
                {
                    "syntax": "itrack.py comment append <N> <COMMENT_ID> [--body <TEXT> | --body-file <PATH> | --stdin | --editor] [--editor-cmd <CMD>] [--author <USER>] [--image <PATH>] [--image-alt <TEXT>] [--image-url <URL>] [--attach <PATH>] [--sync-point] [--status <STATUS>]",
                    "description": "Appends rich-text logs, images, or attachments onto an existing comment.",
                    "options": ["--body", "--body-file", "--stdin", "--editor", "--editor-cmd", "--author", "--image", "--image-alt", "--image-url", "--attach", "--sync-point", "--status"],
                },
                {
                    "syntax": "itrack.py comment sync <N> [--comment-id <ID> | --replace-latest] [--status <STATUS>] (--body <TEXT> | --body-file <PATH> | --stdin | --editor | --image <PATH> | --image-url <URL>) [--editor-cmd <CMD>] [--author <USER>] [--image-alt <TEXT>] [--attach <PATH>] [--remove-attachment <ATT_ID>]",
                    "description": f"Creates or updates a {SYNC_POINT_MARKER} handoff comment so another agent can seamlessly pick up state and next steps.",
                    "options": ["--comment-id", "--replace-latest", "--status", "--body", "--body-file", "--stdin", "--editor", "--editor-cmd", "--author", "--image", "--image-alt", "--image-url", "--attach", "--remove-attachment"],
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
                    "description": "Imports issues, comments, labels, hierarchy/claims/checklists/commits/saved_views, and portable assets from an iTrack JSON export file or stdin.",
                    "options": ["<PATH>", "--stdin"],
                },
            ],
        },
        {
            "group": "ready_queue_claiming_and_hierarchy",
            "title": "Ready Queue, Atomic Claiming, Checklists & Sub-Issue Hierarchy",
            "commands": [
                {
                    "syntax": "itrack.py next [--limit N] [--page N] [--per-page N] [--type T] [--priority P] [--label L] [--milestone M] [--assignee U] [--search Q]",
                    "description": "Lists dependency-aware ready unblocked open issues ordered by priority and downstream blocks fan-out.",
                    "options": ["--limit <N>", "--page <N>", "--per-page <N>", "--type <T>", "--priority <P>", "--label <L>", "--milestone <M>", "--assignee <U>", "--search <Q>"],
                },
                {
                    "syntax": "itrack.py claim [<N> | --next] [--force] [--type T] [--priority P] [--label L] [--milestone M]",
                    "description": "Atomically claims an open unblocked issue (or top ready issue via --next) inside BEGIN IMMEDIATE, setting status=in_progress, assignee, claimed_by, and claimed_at.",
                    "options": ["<N>", "--next", "--force", "--type <T>", "--priority <P>", "--label <L>", "--milestone <M>"],
                },
                {
                    "syntax": "itrack.py checklist list <N> | add <N> <TITLE> [--checked] | check|uncheck|toggle <N> <ITEM_ID> | edit <N> <ITEM_ID> [--title <TEXT>] [--checked|--unchecked] [--position N] | remove <N> <ITEM_ID> [--yes]",
                    "description": "Manages ordered per-issue acceptance checklist items and completion tracking.",
                    "options": ["--checked", "--unchecked", "--title <TEXT>", "--position <N>", "--yes"],
                },
                {
                    "syntax": "itrack.py check <N> <ITEM_ID> [--uncheck]",
                    "description": "Shorthand command to check (or --uncheck) an acceptance checklist item.",
                    "options": ["--uncheck"],
                },
                {
                    "syntax": "itrack.py subissue list <N> | subissue add <PARENT_N> --summary <TEXT> (--description ... | --description-file ... | --description-stdin | --image ... | --image-url ...) [create flags...]",
                    "description": "Lists child sub-issues with rollup progress or creates a new child sub-issue under a parent issue.",
                    "options": ["Same creation options as `create` (excluding `--parent`)"],
                },
                {
                    "syntax": "itrack.py milestone list [--include-archived]",
                    "description": "Lists milestone completion rollups, ready counts, and checklist burnup.",
                    "options": ["--include-archived"],
                },
            ],
        },
        {
            "group": "board_graph_views_git_stats_and_mcp",
            "title": "Kanban Board, Dependency Graph, Saved Views, Git Traceability, Analytics, Events & MCP",
            "commands": [
                {
                    "syntax": "itrack.py board [--group-by priority|milestone|assignee] [--ready] [list filters...] [--search <QUERY>]",
                    "description": "Displays issues grouped into Kanban columns (open..closed) with optional swimlanes.",
                    "options": ["--group-by <priority|milestone|assignee>", "--ready", "--search <QUERY>", "list filters"],
                },
                {
                    "syntax": "itrack.py graph <N>",
                    "description": "Inspects upstream blocked_by and downstream blocks dependency DAG layers, nodes, and edges for an issue.",
                    "options": ["<N>"],
                },
                {
                    "syntax": "itrack.py view list | view create <NAME> [--description <TEXT>] [--view-mode table|board] [--group-by priority|milestone|assignee] [--ready] [filters...] | view edit <NAME_OR_ID> [--name <NEW>] [--description <TEXT>] [--view-mode table|board] [--group-by <FIELD>|--clear-group-by] [--clear-filters] [filters...] | view show <NAME_OR_ID> | view run <NAME_OR_ID> [--page N] [--per-page N] | view delete <NAME_OR_ID> --yes",
                    "description": "Manages and executes persistent workspace Saved Views (while preserving `itrack.py view <N>` issue lookup alias).",
                    "options": ["--name", "--description", "--view-mode <table|board>", "--group-by", "--clear-group-by", "--clear-filters", "--ready", "--page", "--per-page", "--yes"],
                },
                {
                    "syntax": "itrack.py stats [--milestone <NAME>] [--include-archived]",
                    "description": "Computes workspace pulse, lead/cycle/blocked timing, checklist & milestone burnup, and human-vs-agent throughput.",
                    "options": ["--milestone <NAME>", "--include-archived"],
                },
                {
                    "syntax": "itrack.py git-sync [--repo <PATH>] [--since <REF_OR_DATE>] [--limit N]",
                    "description": "Scans local git commits for Refs/Fixes/Closes #N references and persists commit traceability.",
                    "options": ["--repo <PATH>", "--since <REF_OR_DATE>", "--limit <N>"],
                },
                {
                    "syntax": "itrack.py git-hook install|status|remove [--repo <PATH>] [--no-pre-commit]",
                    "description": "Installs, inspects, or removes BOTH non-destructive fenced `.git/hooks/post-commit` (git-sync) AND fenced `.git/hooks/pre-commit` (WAL checkpoint + ledger.jsonl sync + integrity + secret guard when `itrack-issues/` is staged; opt-out with `--no-pre-commit`).",
                    "options": ["--repo <PATH>", "--no-pre-commit (install only)"],
                },
                {
                    "syntax": "itrack.py commit list <N> | commit link <N> <SHA> [--repo <PATH>] [--subject <TEXT>] [--branch <NAME>] [--author <NAME>] [--kind refs|fixes|closes] | commit unlink <N> <COMMIT_ID_OR_SHA>",
                    "description": "Lists, manually links, or unlinks git commits on an issue.",
                    "options": ["--repo <PATH>", "--subject <TEXT>", "--branch <NAME>", "--author <NAME>", "--kind <refs|fixes|closes>"],
                },
                {
                    "syntax": "itrack.py events [--since-id N] [--limit N] [--follow] [--poll-interval SEC] [--timeout SEC]",
                    "description": "Queries or streams workspace mutation events from the SQLite event cursor (matching SSE GET /api/events).",
                    "options": ["--since-id <N>", "--limit <N>", "--follow", "--poll-interval <SEC>", "--timeout <SEC>"],
                },
                {
                    "syntax": "itrack.py mcp [--manifest | --config [--script-path <PATH>]]",
                    "description": "Runs the built-in zero-dependency stdio JSON-RPC 2.0 MCP server, prints tool schemas (`--manifest`), or prints ready-to-drop `.mcp.json` / `.vscode/mcp.json` / Claude & Codex CLI configs (`--config`).",
                    "options": ["--manifest", "--config", "--script-path <PATH>"],
                },
                {
                    "syntax": "itrack.py tui [--view resume|issues|board|detail|comments|ops|search|inbox] [--issue <N>] [--snapshot [--width N] [--height N]] [--repo <PATH>]",
                    "description": "Launches the zero-dependency stdlib curses interactive Terminal UI across 8 full-parity views (Resume, Issues, Board, Detail, Comments, Ops, Search, Inbox) matching 100% of CLI & Web GUI capabilities, or renders a deterministic non-interactive --snapshot for pipes, CI, and agent inspection.",
                    "options": ["--view <resume|issues|board|detail|comments|ops|search|inbox>", "--issue <N>", "--snapshot", "--width <40-400>", "--height <12-200>", "--repo <PATH>"],
                },
            ],
        },
        {
            "group": "v2_agentic_superpowers_and_ops",
            "title": "v2.0 Agentic Superpowers, Coordination, Proof-of-Work, Repo Log & Maintenance",
            "commands": [
                {
                    "syntax": "itrack.py repo [--ensure [--summary <TEXT>] [--description <TEXT>]]",
                    "description": "Shows or idempotently creates the ever-open singleton `repo` issue (Repo Captain's Log). Protected against closing, canceling, archiving, deleting, and bulk mutation; excluded from `next`/`claim --next`/Kanban/lead-time stats; pinned in `resume`.",
                    "options": ["--ensure", "--summary <TEXT>", "--description <TEXT>"],
                },
                {
                    "syntax": "itrack.py context <N> --compact [--max-tokens 1500]",
                    "description": "Packs an HTML-free, token-budgeted Markdown LLM digest of issue metadata, checklist, scopes, review state, latest verification, tagged decisions/caveats/blockers, and latest [SYNC-POINT].",
                    "options": ["--compact", "--max-tokens <100-32000>"],
                },
                {
                    "syntax": "itrack.py similar \"<QUERY>\" [--limit 5] [--open-only] [--exclude <N>]",
                    "description": "Finds likely duplicate or related issues via FTS5 BM25 + token Jaccard similarity (also available during `create --check-duplicates` / `--fail-on-duplicate` / `--force`).",
                    "options": ["--limit <N>", "--open-only", "--exclude <N>"],
                },
                {
                    "syntax": "itrack.py claim [<N>|--next] [--ttl 30m] [--strict-scopes] [--avoid-scope-conflicts] | heartbeat <N> [--ttl 30m] | reap-stale [--dry-run] [--status open|on_hold|blocked]",
                    "description": "Manages timed claim leases with heartbeats and automatic stale-claim recovery for multi-agent swarms.",
                    "options": ["--ttl <30m|2h|1d>", "--strict-scopes", "--avoid-scope-conflicts", "--dry-run", "--status <STATUS>"],
                },
                {
                    "syntax": "itrack.py scope list <N> | scope check [<N>] [--scope GLOB] | scope set|add|remove <N> <GLOB...>",
                    "description": "Declares owned file/path globs per issue (e.g. `src/auth/**`) and detects live overlaps against active `in_progress` issues.",
                    "options": ["--scope <GLOB> (also on create/edit)", "--clear-scopes (on edit)"],
                },
                {
                    "syntax": "itrack.py review request <N> [--note TEXT] [--keep-status] | review approve <N> [--note TEXT] | review changes-requested <N> [--note TEXT] [--move-to-in-progress] | review status <N> | review list [--state pending|approved|changes_requested]",
                    "description": "Lightweight human approval / review gates with audit history and optional `--require-approved` close gate.",
                    "options": ["--note <TEXT>", "--keep-status", "--move-to-in-progress", "--state <STATE>"],
                },
                {
                    "syntax": "itrack.py verify record <N> --cmd \"...\" --exit 0 [--status passed|failed|skipped] [--passed N] [--failed N] [--skipped N] [--duration-ms N] [--commit-sha SHA] [--excerpt TEXT] | verify run <N> --cmd \"...\" [--timeout 300] | verify list <N>",
                    "description": "Structured proof-of-work verification ledger paired with optional close gates (`--require-checklist-complete`, `--require-green-verify`, `--require-approved` on `close`/`status`/`edit`).",
                    "options": ["--cmd <CMD>", "--exit <CODE>", "--status", "--passed", "--failed", "--skipped", "--duration-ms", "--commit-sha", "--excerpt", "--timeout"],
                },
                {
                    "syntax": "itrack.py template seed | template list | template show <NAME> | template create --name <SLUG> [--type T] [--priority P] [--labels CSV] [--summary-prefix TXT] [--body TXT] [--checklist ITEM] [--scope GLOB] | template delete <NAME> --yes",
                    "description": "Manages reusable project issue templates/blueprints (including 4 built-ins: `bug-report`, `cli-ui-parity-feature`, `security-audit`, `release-checklist`) applied via `create --template <NAME>`.",
                    "options": ["--name", "--description", "--type", "--priority", "--labels", "--summary-prefix", "--body", "--checklist", "--scope", "--yes"],
                },
                {
                    "syntax": "itrack.py ledger status | ledger sync | ledger rebuild",
                    "description": "Maintains a deterministic, human-diffable JSONL mirror (`itrack-issues/ledger.jsonl`) synchronized with SQLite for readable Git diffs and lossless rebuilds.",
                    "options": [],
                },
                {
                    "syntax": "itrack.py merge-driver status|install|remove [--repo PATH] | merge-driver run <BASE> <OURS> <THEIRS>",
                    "description": "Configures and executes the zero-conflict 3-way Git merge driver for `itrack.db` and `ledger.jsonl` (renumbering concurrent colliding issue IDs cleanly).",
                    "options": ["--repo <PATH>"],
                },
                {
                    "syntax": "itrack.py gc [--dry-run] [--no-dedupe] [--no-prune-orphans] [--no-vacuum] [--budget-mb N]",
                    "description": "Deduplicates identical assets by SHA-256, prunes orphaned disk/DB blobs, reports disk-budget status, and runs SQLite VACUUM + WAL checkpoint.",
                    "options": ["--dry-run", "--no-dedupe", "--no-prune-orphans", "--no-vacuum", "--budget-mb <MB>"],
                },
                {
                    "syntax": "itrack.py doctor [--repo PATH] [--fix]",
                    "description": "Audits SQLite `PRAGMA integrity_check`, WAL hygiene, `.gitignore`, JSONL ledger sync, assets/orphans, stale claims, repo onboarding fences, and Git hooks (safe auto-repairs with `--fix`).",
                    "options": ["--repo <PATH>", "--fix"],
                },
                {
                    "syntax": "itrack.py changelog [--since TAG_OR_DATE] [--until TAG_OR_DATE] [--milestone M] [--release-tag TAG] [--title TEXT] [--include-open] [--repo PATH] [--output FILE]",
                    "description": "Generates grouped Markdown & structured JSON release notes from closed/resolved issues, linked commits, and tagged decision/release highlights.",
                    "options": ["--since", "--until", "--milestone", "--release-tag", "--title", "--include-open", "--repo", "--output"],
                },
                {
                    "syntax": "itrack.py upgrade [--check] [--repo ddastoor/itrack] [--zip PATH] [--sha256 HEX] [--target-dir DIR] [--host-repo DIR] [--no-refresh-onboard] [--force]",
                    "description": "Checks latest release or applies a SHA-256-verified drop-in upgrade of `./itrack/` without touching `./itrack-issues/`, running SQLite migrations and refreshing onboarding fences.",
                    "options": ["--check", "--repo", "--zip", "--sha256", "--target-dir", "--host-repo", "--no-refresh-onboard", "--force"],
                },
                {
                    "syntax": "itrack.py remote status [--provider github|gitlab] [--repo OWNER/REPO] | remote link <N> --provider github|gitlab --repo OWNER/REPO --remote-number NUM [--url URL] | remote pull --provider ... --repo ... [--state open|closed|all] [--label L] [--limit 20] [--dry-run] | remote push <N> --provider ... --repo ... [--dry-run]",
                    "description": "Optional opt-in GitHub & GitLab issue mirror bridge linking, pulling, and pushing issues idempotently.",
                    "options": ["--provider", "--repo", "--remote-number", "--url", "--state", "--label", "--limit", "--token", "--api-base", "--dry-run"],
                },
            ],
        },
        {
            "group": "v22_production_hardening_inbox_and_hooks",
            "title": "v2.2.0 Production Hardening: Secrets Guard, Pre-Commit, Rolling Backups, Concurrency, Inbox, Analytics & Local Hooks",
            "commands": [
                {
                    "syntax": "itrack.py inbox [--for <ACTOR>] [--limit 50]",
                    "description": "Prioritized 'Needs My Attention' feed aggregating pending reviews, failed verifications, expired claim leases, @mentions, and blocked issues (with 1-click Approve/Request Changes/Reap in Web UI `#/inbox` and TUI `8:Inbox`).",
                    "options": ["--for <ACTOR>", "--limit <N> (default: 50)"],
                },
                {
                    "syntax": "itrack.py secrets scan",
                    "description": "Scans all workspace issues, comments, and verification records for high-confidence leaked credentials/secrets (AWS, GitHub, GitLab, OpenAI, Anthropic, Stripe, Slack, Google, PEM keys, DB URLs, JWTs). Writes block by default unless `--redact-secrets` or `--allow-secrets` is passed.",
                    "options": ["--allow-secrets (on create/edit/comment/verify/attachment add)", "--redact-secrets (auto-masks to [REDACTED:<KIND>])"],
                },
                {
                    "syntax": "itrack.py pre-commit-check [--repo <PATH>] [--stage-ledger] [--no-secrets-check]",
                    "description": "Runs pre-commit WAL checkpoint, deterministic `ledger.jsonl` sync (with optional `git add`), SQLite integrity check, and workspace secret guard (exits 1 to abort commit on failure).",
                    "options": ["--repo <PATH>", "--stage-ledger", "--no-secrets-check"],
                },
                {
                    "syntax": "itrack.py backup create [--reason TEXT] [--keep 15] | backup list | backup restore [<BACKUP_ID>|latest] | backup prune [--keep 15]",
                    "description": f"Consistent SQLite online backups in gitignored `itrack-issues/.backups/` (auto-snapshotted before bulk delete, import, GC, ledger rebuild & restore, retaining last {DEFAULT_BACKUP_KEEP}).",
                    "options": ["--reason <TEXT>", f"--keep <N> (default: {DEFAULT_BACKUP_KEEP})", "<BACKUP_ID>|latest"],
                },
                {
                    "syntax": "itrack.py hook list | hook add --name <NAME> --events <CSV|*> --action <desktop_notify|log_file|command> [--target <PATH_OR_CMD>] | hook remove <ID_OR_NAME> | hook test <ID_OR_NAME> [--dry-run]",
                    "description": "Manages machine-local post-commit event hooks stored strictly in gitignored `itrack-issues/local-hooks.json` (never committed to Git; `shell=False` execution with `ITRACK_EVENT_*` env vars).",
                    "options": ["--name <NAME>", "--events <CSV|*>", f"--action <{'|'.join(VALID_HOOK_ACTIONS)}>", "--target <PATH_OR_CMD>", "--dry-run"],
                },
                {
                    "syntax": "itrack.py edit|status|type <N> ... --expected-updated-at <ISO_TIMESTAMP>",
                    "description": "Optimistic concurrency guard (also automatic `If-Match` / `ETag` in Web UI Edit, Inline Quick-Edit, Kanban drop & TUI Edit/Quick-Edit): rejects stale overwrites with `ConflictError(code='stale_version')` / HTTP 409.",
                    "options": ["--expected-updated-at <ISO_TIMESTAMP>", "REST header `If-Match` / response `ETag`"],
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
            "ITRACK_EDITOR": "Optional external editor command for human opt-in `--editor` rich-text editing (falls back to VISUAL / EDITOR).",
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
            "view_modes": list(VALID_VIEW_MODES),
            "board_group_by": list(VALID_BOARD_GROUP_BY),
            "commit_link_kinds": list(VALID_COMMIT_LINK_KINDS),
            "release_statuses": list(VALID_RELEASE_STATUSES),
            "display_modes": list(VALID_DISPLAY_MODES),
            "tui_views": list(VALID_TUI_VIEWS),
            "comment_tags": list(VALID_COMMENT_TAGS),
            "review_states": list(VALID_REVIEW_STATES),
            "verification_statuses": list(VALID_VERIFICATION_STATUSES),
            "remote_providers": list(VALID_REMOTE_PROVIDERS),
            "singleton_repo_type": SINGLETON_REPO_TYPE,
            "search_modes": list(VALID_SEARCH_MODES),
            "search_entities": list(VALID_SEARCH_ENTITIES),
            "search_fields": list(VALID_SEARCH_FIELDS),
            "search_sorts": list(VALID_SEARCH_SORTS),
            "hook_actions": list(VALID_HOOK_ACTIONS),
            "default_backup_keep": DEFAULT_BACKUP_KEEP,
            "event_types": list(VALID_EVENT_TYPES),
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
            "Cannot combine multiple text sources (e.g. `--description` + `--description-file` + `--description-stdin` + `--editor`, or `--body` + `--body-file` + `--stdin` + `--editor`).",
            "Cannot combine positional `<QUERY>` and `--search` in `find`.",
            "Cannot combine `--comment-id` and `--replace-latest` in `comment sync`.",
            "Cannot combine `--exclude-archived`, `--include-archived`, and `--archived-only` in `export`.",
            "Cannot combine `--options` with `--self-learn` or with a subcommand.",
            "Cannot combine `--init` with `--options`, `--self-learn`, `--version`, `--help`, or a subcommand; positional `init` is not a subcommand and is rejected with exit 1.",
            "Interactive `itrack.py tui` requires a TTY terminal (non-TTY callers fail cleanly with `non_interactive_tty` exit 1); pass `--snapshot [--view ...] [--json]` for non-interactive/piped rendering.",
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
        f"  Saved View Modes   : {', '.join(enums['view_modes'])} | Board Group-By: {', '.join(enums['board_group_by'])}",
        f"  Commit Link Kinds  : {', '.join(enums['commit_link_kinds'])} | Release Statuses: {', '.join(enums['release_statuses'])} | Display Modes: {', '.join(enums['display_modes'])} | TUI Views: {', '.join(enums['tui_views'])}",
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
            "  Ready Queue, Claiming, Checklists, Sub-Issues, Views, Git & MCP:",
            "    itrack.py next --json && itrack.py claim --next --actor agent-bot --json",
            "    itrack.py checklist add 1 \"Add unit tests\" --json && itrack.py check 1 1 --json",
            "    itrack.py subissue add 1 --summary \"Verify edge cases\" --description \"Test invalid tokens.\" --json",
            "    itrack.py milestone list --json && itrack.py board --group-by priority --json && itrack.py graph 1 --json",
            "    itrack.py view create ready-bugs --ready --type bug --json && itrack.py view edit ready-bugs --description \"High-signal ready bugs\" --json && itrack.py view run ready-bugs --json",
            "    itrack.py git-sync --json && itrack.py stats --json && itrack.py events --since-id 0 --json",
            "    itrack.py mcp --manifest --json",
            "  Launch interactive Terminal TUI (zero-dep curses, great over SSH/tmux):",
            "    itrack.py tui",
            "    itrack.py tui --view board",
            "    itrack.py tui --issue 1",
            "    itrack.py tui --snapshot --view resume --width 120 --height 30 --json",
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


def build_self_learn_payload(*, compact: bool = False, full: bool = False) -> dict[str, Any]:
    """Return structured AI-agent training specification for `--self-learn [--compact|--full] --json`."""
    if compact and full:
        raise ValueError("compact and full cannot both be True.")
    options_data = build_options_payload()
    mode = "compact" if compact else ("full" if full else "default")
    return {
        "ok": True,
        "role": "autonomous_itrack_cli_agent",
        "version": VERSION,
        "mode": mode,
        "prompt": render_self_learn_prompt(compact=compact, full=full),
        "rules": {
            "two_mode_bootstrap_and_continuation": "iTrack operates in TWO MODES: (1) Bootstrap Mode (first-time drop-in into a host project from ddastoor/itrack): unpack itrack-v<VERSION>.zip into ./itrack/, run zero-argument `python3 itrack/itrack.py` -> `--help` -> `--self-learn`, run `--init --json`, run `onboard install --json` (wiring non-destructive fenced Continuation Mode instructions into AGENTS.md, CLAUDE.md, .github/copilot-instructions.md, GEMINI.md & .cursor/rules/itrack.mdc), migrate any existing legacy task/planning/syncpoint files (`TODO.md`, `POTENTIAL.md`, `TASKS.md`, `ROADMAP.md`, `SYNCPOINT.md`, etc.) into iTrack, initialize the singleton `repo` Captain's Log (`itrack.py repo --ensure --json`), and CHECK IN BOTH `./itrack/` and `./itrack-issues/` to the host project's Git repo; (2) Continuation Mode (every fresh agent, new session, or new machine): `./itrack/itrack.py` and `./itrack-issues/` are already checked into the host repo—always start by running `python3 itrack/itrack.py` with zero arguments -> `--help` -> `--self-learn` (or `--self-learn --compact` in tight-stdout shells), immediately run `itrack.py resume --json` to scan active issues, pinned `repo` log, stale claims, pending reviews & [SYNC-POINT] handoffs, NEVER re-download or modify `itrack/`, and ALWAYS commit updated `./itrack-issues/` files to Git whenever issues, comments, checklists, attachments, or statuses change.",
            "bootstrap_legacy_migration": "During FIRST-TIME Bootstrap Mode drop-in into a host repository, ALWAYS scan the repository for pre-existing tracking or handoff methods—including `TODO.md`, `POTENTIAL.md`, `TASKS.md`, `ROADMAP.md`, `BACKLOG.md`, `ISSUES.md`, `STATUS.md`, `SYNCPOINT.md`, `syncpoint-*.md`, `NEXT_STEPS.md`, and pending checklists/statuses inside `README.md` or `docs/`—and migrate ALL open, pending, in-progress, deferred, and potential items, checklists, statuses, and sync-point handoffs into iTrack using your best engineering discretion (choosing the most fitting issue types: `epic`, `story`, `feature`, `bug`, `improvement`, `task`, `subtask`, `todo`, linking dependencies, and preserving original statuses & context). Record a clear migration summary comment in the ever-open singleton `repo` Captain's Log (`itrack.py repo --ensure --json` -> `comment add <REPO_N> --tag decision ...`), cleanly retire or replace the old tracking files with a brief pointer (`Tracked in iTrack — see ./itrack-issues/`) without losing Git history, and henceforth use **iTrack EXCLUSIVELY** for all tracking, planning, statuses, and sync points.",
            "singleton_repo_issue": "iTrack supports a special ever-open singleton issue type `repo` (the **Repo Captain's Log**): at most ONE `repo` issue may exist per workspace (`itrack.py repo --ensure --json` creates or returns it idempotently, and `itrack.py repo --json` inspects it). Hard guardrails enforced in storage: a `repo` issue MUST remain `open` or `in_progress`, can NEVER be closed, canceled, resolved, archived, deleted, bulk-updated, or bulk-deleted, and is automatically excluded from `next`, `claim --next`, Kanban work columns, and lead/cycle-time analytics while staying pinned at the top of `resume`. You may freely use ANY of iTrack's capabilities at your discretion, and you can also use this ever-open `repo` ticket to maintain a live repo-wide operational status & current-focus rollup (what is currently happening across the repo, active focus areas, and latest updated state) alongside chronological comments for every new GitHub/GitLab release (version, tag, release URL, commit SHA via `--auto-git --tag release --release-tag vX.Y.Z --release-status released`), Bootstrap legacy migration summaries, repo-wide architectural decisions (`--tag decision`), or cross-cutting environment caveats (`--tag caveat`)—while keeping feature/bug-specific execution details on individual work tickets.",
            "jsonl_ledger_and_merge_driver": "Maintain a deterministic, human-diffable JSONL mirror (`itrack-issues/ledger.jsonl`) via `itrack.py ledger sync --json` (`ledger status`, `ledger rebuild`) and install the zero-conflict 3-way Git merge driver via `itrack.py merge-driver install --json` (`merge-driver status|remove|run <O> <A> <B>`). In multi-branch or multi-worktree repos, the merge driver merges concurrent SQLite/JSONL changes cleanly and automatically renumbers colliding new issue numbers + child references instead of failing with binary merge conflicts.",
            "asset_dedup_and_gc": "Keep `./itrack-issues/` lean with `itrack.py gc [--dry-run] [--budget-mb <MB>] --json`, which deduplicates identical uploaded images/attachments by SHA-256 content hash, prunes orphaned disk/DB blobs, warns if disk usage exceeds `--budget-mb`, checkpoints WAL, and runs SQLite `VACUUM`.",
            "drop_in_self_upgrader": "Upgrade a host repo's dropped-in `./itrack/` folder cleanly with `itrack.py upgrade --check --json` or `itrack.py upgrade --zip <PATH> --sha256 <HEX> --json` (or online from `ddastoor/itrack`). It verifies the SHA-256 digest, swaps `./itrack/` atomically WITHOUT touching `./itrack-issues/`, triggers idempotent SQLite migrations, and refreshes Continuation Mode onboarding fences.",
            "timed_claim_leases_and_heartbeats": "In multi-agent / swarm workflows, claim work with a timed lease (`itrack.py claim --next --ttl 30m --actor <AGENT> --json`), renew while working (`itrack.py heartbeat <N> --ttl 30m --actor <AGENT> --json`), and recover abandoned work from crashed agents via `itrack.py reap-stale --dry-run --json` / `itrack.py reap-stale --json`.",
            "file_ownership_scopes": "Declare which files/directories an issue owns using glob patterns (`--scope src/auth/**` on `create`/`edit`, or `itrack.py scope set|add|remove|list|check <N> ... --json`). Use `itrack.py next --avoid-scope-conflicts --json` and `itrack.py claim <N> --strict-scopes --json` so parallel agents avoid editing overlapping files simultaneously.",
            "human_review_gates": "When a ticket needs human sign-off before shipping, submit it with `itrack.py review request <N> --note \"...\" --json` (moves to `in_review` unless `--keep-status`). Reviewers record `review approve <N>` or `review changes-requested <N> [--move-to-in-progress]`, inspect via `review status <N>` / `review list`, and optionally enforce `--require-approved` when closing.",
            "verification_ledger_and_close_gates": "Record structured proof-of-work test/lint/build evidence directly on tickets using `itrack.py verify record <N> --cmd \"pytest -q\" --exit 0 --passed 42 --duration-ms 1200 --json` or execute & capture automatically with `itrack.py verify run <N> --cmd \"pytest -q\" --json` (`verify list <N>`). Enforce optional close gates on `close` / `status` / `edit` with `--require-checklist-complete`, `--require-green-verify`, and `--require-approved`.",
            "auto_diff_stat_sync_points": "Include `--diff-stat` alongside `--auto-git` on `comment sync` / `comment add` / `comment edit` / `comment append` (e.g. `itrack.py comment sync <N> --auto-git --diff-stat --body \"...\" --json`) to automatically embed a compact HTML `git diff --numstat` table showing exact modified files and `+lines/-lines`.",
            "before_after_visual_comparison": "When attaching before-and-after UI screenshots to an issue or comment, give them matching alt text containing `Before` and `After` (e.g. `--image old.png --image-alt \"Before Login Card\" --image new.png --image-alt \"After Login Card\"`). iTrack automatically pairs them in `before_after_pairs` so humans can scrub an interactive Before/After Comparison Slider (and Side-by-Side mode) inside the Web UI Image Lightbox.",
            "compact_context_packer": "To save LLM context tokens on large issues with long comment threads, run `itrack.py context <N> --compact --max-tokens 1500 --json` (REST `GET /api/issues/<N>/context?compact=true&max_tokens=1500`, MCP `itrack_compact_context`, TUI Detail `x`, Web UI `Compact Context` button). It strips HTML bloat and packs high-signal metadata, checklist, scopes, review state, latest verification, tagged decisions/caveats/blockers, and latest `[SYNC-POINT]` within budget.",
            "typed_comment_tags": f"Tag high-signal comments with first-class typed tags (`--tag {'|'.join(VALID_COMMENT_TAGS)}`, repeatable or CSV) on `comment add|edit|append|sync` and filter workspace-wide or per-issue with `itrack.py comment list --tag decision --json` (or `--tag caveat`, `--tag blocker`). Tagged `decision`, `caveat`, and `blocker` notes are automatically surfaced in `context` and `resume` briefings.",
            "duplicate_and_similar_detector": "Before filing a new ticket, check for duplicates with `itrack.py similar \"<summary or keywords>\" --json` OR pass `--check-duplicates` / `--fail-on-duplicate` (override with `--force`) on `itrack.py create`. Uses FTS5 BM25 + token Jaccard similarity to prevent duplicate ticket sprawl.",
            "unified_awesome_search_playbook": "Use iTrack's Unified Full-Workspace Search (`itrack.py search \"<DSL>\" --json`, MCP `itrack_search`, REST `GET /api/search`, Web UI `#/search` + live `Ctrl/Cmd+K` Command Palette, TUI `7:Search`) as your primary high-signal institutional-memory search tool: (1) ALWAYS search before creating tickets (`search \"<keywords>\" --compact --max-tokens 1000 --json` + `similar`) to avoid duplicates; (2) BEFORE refactoring unfamiliar files/modules, query past decisions, caveats, commits, verifications, and repo logs (`search \"scope:src/auth/* tag:decision OR tag:caveat\" --compact --json`, `search \"type:repo\" --json`, `search \"in:commits <symbol>\" --json`); (3) conserve LLM context tokens with `--compact --max-tokens 1200 --facets --json`; (4) use `--mode hits --entity comment,commit,verification` when you need exact `C-<ID>` comments, commit SHAs, or test-run citations; (5) use `--regex` or inline `/pattern/` for stack traces, error codes, and exact symbols, `--fuzzy` (or auto `did_you_mean`) for typo recovery, `--explain` to debug ranking/DSL, and `--save-view <NAME>` to persist recurring queries. Full DSL (`status:`, `-status:`, `type:`, `priority:`, `label:`, `assignee:me`, `tag:`, `scope:`, `sha:`, `review:`, `verify:`, `has:`, `is:`, `created:>7d`, `updated:>24h`, `in:`, `entity:`, `\"exact phrase\"`, `OR`, `-negation`) also works directly inside `list --search`, `board --search`, `todo list --search`, Web UI Issues search bar, and TUI `/` filter. Workspace search history (`--history` / `--clear-history`) is stored locally in SQLite and excluded from `ledger.jsonl`.",
            "workspace_health_doctor": "Audit workspace hygiene anytime with `itrack.py doctor --json` (checks SQLite `PRAGMA integrity_check`, WAL size, `.gitignore`, JSONL ledger sync, missing/orphaned assets, expired claim leases, Continuation Mode onboarding fences, and Git post-commit hook) and safely repair issues with `itrack.py doctor --fix --json`.",
            "release_changelog_generator": "Generate grouped Markdown & structured JSON release notes directly from iTrack tickets, linked commits, and tagged decision/release highlights via `itrack.py changelog --since <TAG_OR_DATE> [--milestone M] [--release-tag vX.Y.Z] [--output CHANGELOG.md] --json`.",
            "reusable_issue_templates": "Seed built-in project blueprints (`bug-report`, `cli-ui-parity-feature`, `security-audit`, `release-checklist`) with `itrack.py template seed --json`, create custom ones via `template create --name <SLUG> ...`, and stamp standardized issues (pre-populated type, priority, labels, body, checklist, file scopes) via `itrack.py create --template <NAME> --summary \"...\" --json`.",
            "remote_issue_bridge": "Optionally mirror tickets with GitHub or GitLab (strictly opt-in, zero background network calls) via `itrack.py remote status`, `remote link <N> --provider github|gitlab --repo owner/repo --remote-number <ID>`, `remote pull [--dry-run]`, and `remote push <N> [--dry-run]`.",
            "secret_leak_guard": "iTrack blocks high-confidence secrets/credentials (AWS, GitHub, GitLab, OpenAI, Anthropic, Stripe, Slack, Google API keys, PEM private keys, DB URLs with passwords, Bearer JWTs) BY DEFAULT on `create`, `edit`, `comment add|edit|append|sync`, `verify record|run`, and UTF-8 text `attachment add` (`ValidationError`, `code='secret_detected'`). When pasting sanitized logs or command excerpts that might contain secrets, pass `--redact-secrets` to auto-mask matches to `[REDACTED:<KIND>]` before saving (or `--allow-secrets` only for intentional dummy fixtures). Audit the entire workspace anytime via `itrack.py secrets scan --json`, MCP `itrack_secrets_scan`, REST `GET /api/secrets/scan`, Web UI Ops, or TUI Ops `S`.",
            "pre_commit_wal_ledger_hook": "`itrack.py git-hook install --json` installs BOTH a fenced `.git/hooks/post-commit` (`git-sync`) AND a fenced `.git/hooks/pre-commit` (opt-out via `--no-pre-commit`) running `itrack.py pre-commit-check --stage-ledger` whenever `itrack-issues/` changes are staged — automatically checkpointing SQLite WAL, syncing & staging `ledger.jsonl`, verifying `PRAGMA integrity_check`, and aborting commits if leaked secrets or DB corruption are found.",
            "rolling_auto_backups": "Consistent SQLite online backups (`Connection.backup()`) are stored in gitignored `itrack-issues/.backups/` (keeping last 15). iTrack automatically creates a safety snapshot before destructive operations (`bulk delete`, `import`, `gc`, `ledger rebuild`, and `backup restore`). Manage manually via `itrack.py backup create|list|restore|prune --json`, MCP `itrack_backups`, REST `/api/backups`, Web UI Ops, or TUI Ops `B`/`K`.",
            "optimistic_concurrency_guard": "Web UI Edit Modal, Issues Inline Quick-Edit, Kanban drops, and TUI Edit/Quick-Edit (`Q`) automatically send `If-Match` / `expected_updated_at` so concurrent human/agent edits never silently clobber each other (HTTP 409 / `ConflictError(code='stale_version')` with Reload Latest / Force Overwrite recovery). In CLI/REST/MCP multi-agent workflows, pass `--expected-updated-at <ISO>` / `If-Match` header / `expected_updated_at` when performing read-modify-write updates on shared tickets.",
            "needs_my_attention_inbox": "Check `itrack.py inbox [--for <ACTOR>] [--limit 50] --json` (MCP `itrack_inbox`, REST `GET /api/inbox`, Web UI top-nav `Inbox` tab `#/inbox` with live badge, TUI `8:Inbox`) to see a single prioritized queue of pending reviews, failed verifications, expired claim leases, `@mentions`, and blocked issues — with one-click Approve / Request Changes / Reap / Open actions across Web UI and TUI.",
            "critical_path_and_time_in_status": "`itrack.py stats --json` and `itrack.py milestone list --json` (plus Web UI `#/stats`, TUI `6:Ops`, and MCP `itrack_stats`) include **Critical Path** (`workspace_critical_path` & per-milestone `critical_path`: longest open blocking DAG chain + `head_blocker` to unblock first) and **Time-in-Status Bottlenecks** (`time_in_status.by_status` with `avg_hours`/`p90_hours`/`max_hours`/`samples` + `bottleneck_status` reconstructed from `activity_log`).",
            "inline_quick_edit_and_board_polish": "Web UI Issues table supports instant inline Status, Priority, and Assignee quick-edit controls (sending `If-Match`, protecting singleton `repo` status) and Kanban board columns highlight on drag-over with inline priority selectors; TUI Issues provides matching `Q` quick-edit with `expected_updated_at`.",
            "local_event_hooks_security": "Machine-local post-commit event hooks (`desktop_notify`, `log_file`, `command` executed via `shell=False` + `shlex.split` with `ITRACK_EVENT_*` env vars) are stored STRICTLY in gitignored `itrack-issues/local-hooks.json` (NEVER tracked in Git so cloning an untrusted repo can never auto-execute commands). Manage via `itrack.py hook list|add|remove|test --json`, MCP `itrack_hooks`, REST `/api/hooks`, Web UI Ops, or TUI Ops `h`.",
            "checked_in_host_repo_persistence": "Once dropped into a host project, the ENTIRE `itrack/` folder (itrack.py, itrack-server.py, itrack_core-*.egg, itrack-requirements.txt, INSTALLATION-INSTRUCTIONS.md) AND `./itrack-issues/` (`itrack.db`, `.itrack-marker.json`, `assets/`, `.gitignore`) MUST be checked into the host project's Git repository and committed whenever issue data changes. Only ephemeral runtime & WAL files inside `itrack-issues/.gitignore` (`server.*`, `*.db-wal/shm/journal`) and optional `.venv-itrack/` remain untracked.",
            "context_aware_comments_and_media": "Adapt comment & embedded-image display to the caller surface: JSON outputs enrich every embedded image & attachment with `local_path`, `file_url` (`file:///...`), and live `http_url` (when Web UI server is running). In Agentic IDEs (Antigravity, Claude Code, Cursor, etc.), display comments as clean structured Markdown cards (`C-<ID>`, author, second-precision timestamp, issue status, Git commit/release badges, body) AND render embedded images visually where the IDE supports it PLUS always include clickable `[View image: <alt>](file:///abs/path)` links. In plain terminals, CLI commands (`show`, `context`, `resume`, `comment list`, `comment show`) emit clickable OSC-8 / `file://` links (`--display auto|cli|markdown|ide`) and support `--open-images` / `itrack.py asset open <ASSET_ID>`. In the Web UI, embedded images open in a click-to-zoom lightbox modal.",
            "interruption_sync_point_and_resume": f"Whenever ongoing work is paused for the day, about to restart, or abruptly interrupted, post a NEW chronological `{SYNC_POINT_MARKER}` comment (`itrack.py comment sync <N> --auto-git --body \"...\" --json`, never overwriting past checkpoints) on EVERY ongoing issue recording: (1) what is completed, (2) exact modified files / uncommitted changes + `--auto-git` commit SHA & branch, (3) verification status, (4) exact next step to resume, and (5) blockers/open questions; keep active issues `in_progress` (or `on_hold` only if explicitly parked); and commit updated `itrack-issues/` to Git before stopping. On the next session/day, immediately run `itrack.py resume --json` after self-learning to scan all active issues and `{SYNC_POINT_MARKER}` comments, present a concise resume briefing (`#N`, `Status`, `C-<ID>`, timestamp, Git SHA, next step), and ask the user to confirm before resuming coding (unless the user already explicitly instructed to resume).",
            "single_source_of_truth": "GOING FORWARD, iTrack is the MANDATORY, EXCLUSIVE, UBIQUITOUS, FUNGIBLE, AND UNIVERSAL single source of truth for ALL work and state in the host project: every to-do item, bug fix/hotfix/regression, feature, user story, epic, subtask, refactor/improvement, acceptance checklist, dependency, crash/interruption recovery state, sync point, handoff, and agent-discovered follow-up MUST live inside iTrack (on the relevant work ticket(s) and/or the ever-open singleton `repo` Captain's Log ticket) and be checked into Git via `./itrack-issues/`—NEVER maintain parallel `TODO.md`, `POTENTIAL.md`/`POTENTIALS.md`, `HANDOFF.md`, `SYNCPOINT.md`, `syncpoint-*.md`, `TASKS.md`, `ROADMAP.md`, temporary scratchpad/state files, or chat-only backlogs.",
            "ubiquitous_fungible_universal_handoff": "iTrack is intentionally designed to be UBIQUITOUS, FUNGIBLE, AND UNIVERSAL across all AI agents, vendors, machines, and environments. Whenever a user asks you to create a sync point, a server or session crashes, or you would normally create ANY temporary tracking, planning, or handoff file for the host project (e.g., `TODO.md`, `POTENTIAL.md`/`POTENTIALS.md`, `HANDOFF.md`, `SYNCPOINT.md`, `syncpoint-*.md`, or any other temporary scratchpad/state file), you MUST persist that state and complete handoff directly inside iTrack (on the relevant work ticket(s) and/or the ever-open singleton `repo` ticket via chronological `[SYNC-POINT]` comments, checklists, and attachments) so everything gets checked into Git inside `./itrack-issues/` and ANY new agent in ANY new environment can pick up from the exact state and continue seamlessly.",
            "triage_first_wait_for_go_ahead": "Whenever the user asks for a new change request, modifies an existing change, or submits a follow-up to an existing issue, FIRST create or update the matching issue(s) in iTrack (leaving new/queued work in `open` or appropriately updated), clearly report on screen which issue(s) were added or updated (with `#N`, type, status, priority, second-precision UTC timestamp, and summary), and PAUSE to ask the user for explicit go-ahead BEFORE starting implementation—do NOT immediately start coding. CRITICAL: Imperative phrasing like 'build out X', 'implement Y', or 'fix Z' is a new work request, NOT permission to skip logging tickets and pausing; ONLY skip the pause if the user explicitly tells you to skip confirmation or after they have seen the logged tickets and replied with go-ahead. Once approved, transition the issue(s) to `in_progress`, execute the work, record progress comments/checklists/commits, and resolve/close them.",
            "tui_interactive_dashboard": "iTrack provides 100% THREE-WAY FEATURE PARITY across THREE modes sharing one SQLite database: (1) Headless CLI (`itrack.py ... --json`), (2) Browser Web GUI (`itrack.py server start`), and (3) Zero-Dependency Terminal TUI (`itrack.py tui`, stdlib `curses`) with 8 full-parity interactive views (`1:Resume`, `2:Issues`, `3:Board`, `4:Detail`, `5:Comments`, `6:Ops`, `7:Search`, `8:Inbox`) covering all 20 iTrack feature areas (CRUD, unified full-workspace DSL/regex/fuzzy search, Needs-My-Attention Inbox with live tab badge, inline `Q` quick-edit with `If-Match`, multi-field filters, bulk update/delete, Kanban swimlanes/moves, sub-issues, relationships/DAG, checklists, attachments, comments edit/append/sync/delete, activity history, saved views, labels, milestones/critical-path/bottlenecks, git-sync/commits, secrets scan, rolling backups, local hooks, export/import, repo onboarding, and Web server toggle). AUTONOMOUS AGENT RULES FOR TUI: (A) NEVER launch interactive `itrack.py tui` without `--snapshot` from an autonomous agent shell (it requires a live TTY and exits cleanly with `exit_code=1`, `error='non_interactive_tty'` when piped); (B) Whenever you need to inspect, render, or verify any TUI screen programmatically, ALWAYS pass `--snapshot [--view resume|issues|board|detail|comments|ops|search|inbox] [--issue <N>] [--width 120] [--height 36] [--json]` (or call MCP tool `itrack_tui_snapshot` / REST `GET /api/tui/snapshot`); (C) When a human wants an interactive dashboard over SSH/tmux without starting the Web GUI HTTP server, recommend `itrack.py tui` and share its keybindings (`1-8`/`Tab` views, `#` jump to #N, `j/k` move/scroll, `/` search, `Q` quick-edit, `7` dedicated Search view, `8` dedicated Inbox view with `A`/`X`/`Z`/`@`/`c`, `Space`/`B`/`D` bulk ops, `n`/`e`/`C`/`A`/`D` CRUD, `h/l`/`m`/`<`/`>`/`g` board & swimlanes, `l`/`v`/`E`/`M`/`G`/`I`/`U`/`W`/`S`/`B`/`K`/`h` ops, `r` refresh, `?` help, `q` quit); (D) For all routine autonomous reads and mutations, keep using structured headless CLI `--json` commands or `itrack.py mcp`.",
            "conversational_human_interface": "You ARE the human user's conversational interface to iTrack. Whenever the human asks natural-language questions or gives instructions about issues or comments (e.g., 'List out the open issues', 'Add this as a new issue', 'Show me #5', 'List all comments', 'Show comment C-4', 'What is blocked?', 'Mark #3 as resolved', 'What should we work on next?', 'Show project stats'), ALWAYS execute the corresponding `itrack.py ... --json` CLI command(s) live (never answer from memory or guess, and never tell the human to run CLI commands or open the Web UI themselves) and display clean, structured, human-readable results directly on screen—ALWAYS including the `Status` column during EVERY issue listing (even when filtered to a single status like open issues), second-precision timestamps (`YYYY-MM-DD HH:MM:SS UTC`), and the unique `C-<ID>` identifier when listing or referencing comments (never dumping raw JSON walls unless explicitly requested).",
            "commit_and_release_traceability": "To achieve extreme end-to-end chronological traceability so anyone can later walk through an issue's comments and pinpoint the exact repository and release state at any point in time: (A) whenever a change is finished OR a meaningful sync point is reached, AND (B) AFTER EVERY RELEASE (on GitHub, GitLab, Bitbucket, Codeberg/Gitea/Forgejo, or any other VCS/release platform the project uses), post a NEW chronological comment (do NOT overwrite past commit/release checkpoints) on every shipped issue detailing: (1) a clear plain-English summary of exact repo state and what shipped/was verified, (2) the exact release version/tag (`--release-tag vX.Y.Z`), release status (`--release-status released`), and direct clickable release link (`--release-url`, auto-derived by `--auto-git` for GitHub, GitLab incl. subgroups/self-hosted, Bitbucket, and Codeberg/Gitea/Forgejo, or passed explicitly for any other release system), AND (3) the exact full 40-char Git commit SHA, branch, and commit link (`--auto-git` / `--commit-sha` / `--git-branch` / `--commit-url`).",
            "post_release_traceability": "AFTER EVERY RELEASE, you MUST post a chronological post-release traceability comment on every issue included in that release containing the exact release version/tag (`--release-tag`), release status (`--release-status released`), direct clickable release URL (`--release-url`, auto-derived for GitHub/GitLab/Bitbucket/Codeberg/Gitea/Forgejo via `--auto-git` or passed explicitly for any custom/internal release hosting system), and exact full commit SHA/branch/commit URL — then commit the updated `itrack-issues/` store so extreme traceability is permanently preserved.",
            "persist_caveats_limitations_and_notes": "Whenever you would tell the human user about caveats, known limitations, non-obvious edge cases, environment/config gotchas, design trade-offs, operational prerequisites, or forward-looking notes that help future humans or future agent sessions understand the work and take it forward, you MUST BOTH report them clearly in chat AND persist them as a comment on that issue (bundled cleanly under a `### Caveats, Known Limitations & Notes for Future Work` section inside the closing/milestone `[SYNC-POINT]` comment, or as a concise mid-task comment when an important caveat emerges). Keep it high-signal—skip boilerplate 'no caveats' comments when nothing noteworthy applies.",
            "host_project_testing_setup": "When onboarding onto a host project, inspect its technology stack (e.g. Web/browser app -> Playwright/Vitest/axe, Android -> JUnit/Roborazzi/Maestro/emulator, Python -> pytest/ruff/mypy, Node/TS -> vitest/eslint/tsc), check which unit, UI, and browser/platform testing tools are missing, and prompt the user with a concise testing-tools setup plan before installing heavy browsers, SDKs, or emulators (or install automatically when pre-authorized / lightweight project-local dev dependencies), tracking test-harness setup as an iTrack issue so every change ships verified.",
            "agile_hierarchy_mapping": "Exercise FULL DISCRETION whenever a change request arrives to choose the best-fitting issue type (`bug`, `feature`, `task`, `improvement`, `todo`, `epic`, `story`, or `subtask`) AND decide how to structure and break down the work—whether as a single focused ticket (with optional `checklist` items) OR decomposed into an `epic` containing child `story`/issue sub-issues (`subissue add <EPIC_N> --type story|feature|bug|task`) and granular `subtask` breakdowns (`subissue add <PARENT_N> --type subtask`) plus `link add` dependencies—sizing the hierarchy as you see fit for clarity and execution.",
            "cross_session_persistence": "To keep iTrack enforced across future sessions on the host project, ensure the host project's standing agent instructions (e.g. AGENTS.md / CLAUDE.md / workspace rules, when appropriate) direct future agent sessions to bootstrap via `itrack.py --self-learn` and track all work exclusively in iTrack (while still NEVER modifying any files inside iTrack itself).",
            "always_init_first": f"Run `itrack.py --init --json` before mutating or starting the server if workspace status is unknown (default dir: ./{DEFAULT_DATA_DIR_NAME}).",
            "always_use_json": "Always pass `--json` on CLI calls so outputs and errors parse deterministically.",
            "non_interactive": "Never expect interactive prompts or pass `--editor` (which is strictly for human terminal editing); pass `--yes` for deletes and `--body-file` / `--stdin` / `--description-file` / `--description-stdin` for multi-line rich text.",
            "never_force_foreign_dirs": "If `--init` or any command fails with `foreign_directory` or `invalid_provenance` (exit 1), stop and ask the user or target a clean `--data-dir` path.",
            "never_modify_itrack_source": "NEVER modify, edit, patch, rewrite, or touch any source code, entrypoints (itrack.py, itrack-server.py), itrack_core modules/eggs, or internal files of this iTrack issue-tracking system at all—even if you encounter a bug, edge case, or missing feature in iTrack itself. iTrack originates from https://github.com/ddastoor/itrack — treat the local ./itrack/ copy strictly as an immutable read-only tool (use CLI/MCP only); if you think of a valuable improvement, fix, or feature for iTrack itself, you may open a Pull Request against https://github.com/ddastoor/itrack with detailed plain-English instructions, reasoning, and rationale explaining the change.",
            "upstream_repo_and_pr_contributions": "iTrack comes from upstream repository https://github.com/ddastoor/itrack. While you are strictly forbidden from modifying any local dropped-in ./itrack/ code inside the host project, if you identify a useful bug fix, ergonomic improvement, or new capability for iTrack itself, you can propose or open a Pull Request to https://github.com/ddastoor/itrack containing detailed plain-English instructions, reasoning, and rationale behind the PR.",
            "change_first_check_existing": "Whenever the user asks for ANY work—new change, bug fix, feature, story, epic, subtask, to-do, planning/roadmap breakdown, or continuing existing work—OR when you discover a bug/follow-up mid-task, first check existing issues (`find`, `search`, `list`, `todo list`, `next`) and appropriately update iTrack first: create the right issue type (`bug|feature|task|improvement|todo|epic|story|subtask`) in `open` (or decompose via `subissue add` / `checklist add`), then move active work to `in_progress` (`status <N> in_progress`, `claim <N>`, or `comment add ... --status in_progress`); if an existing issue matches, load it (`context`/`show`), transition it to `in_progress`, and maintain status continuously.",
            "status_lifecycle_first": "Always keep every issue ticket's status lifecycle (`open` -> `in_progress` -> `in_review` | `blocked` | `on_hold` -> `resolved` -> `closed` | `canceled`) synchronized with your work: create new tickets in `open`, move active work to `in_progress` first when starting or resuming (`itrack.py status <N> in_progress --json`, `claim <N>`, or `--status in_progress` on comment commands), and continuously reflect progress via both comments and ticket status changes (`in_review`, `blocked`, `on_hold`, `resolved`, `closed`, `canceled`, or `reopen` -> `in_progress`).",
            "progress_comments_and_attachments": "Update progress on active issues using comments (`comment add`, `comment edit`, `comment append`) with logs, screenshots, or attachments (`--attach`, `--image`, `attachment add`) as needed to maintain issue state.",
            "preserve_user_prompt_attachments": "Whenever the user includes attachment(s) (screenshots, mockups, error logs, documents, specs, or other files) while giving a new change request or follow-up prompt, attach or embed those user-supplied file(s) onto the newly created issue (`create --attach <PATH>` / `--image <PATH>`) or the matching existing issue (`edit <N> --attach <PATH>`, `attachment add <N> <PATH>`, or `comment add <N> --attach <PATH>` / `--image <PATH>`, passing `--redact-secrets` when raw logs might contain tokens) so 100% of the request's context and artifacts remain permanently traceable in iTrack.",
            "ready_queue_and_atomic_claim": "Use `itrack.py next --json` to inspect unblocked ready issues (ordered by priority and downstream fan-out) and `itrack.py claim --next --actor <AGENT> --json` (or `claim <N>`) to atomically claim an open unblocked issue inside a single `BEGIN IMMEDIATE` transaction so concurrent agents never collide.",
            "checklists_and_subissues": "Break down acceptance criteria with `checklist add|list|check|uncheck|toggle|edit|remove` (or `check <N> <ITEM_ID>`) and decompose epics into stories and subtasks with `--parent <N>` / `subissue add` and `milestone list` (dependency and hierarchy cycles are rejected with `ConflictError`).",
            "git_traceability_and_views": "Link work to git commits via `Refs #N` / `Fixes #N` / `Closes #N` (`git-sync`, `git-hook install|status|remove`, `commit list|link|unlink`), save/edit reusable filters with `view create|edit|run|list`, and inspect workspace pulse metrics via `stats` or `board` / `graph <N>`.",
            "mcp_server_mode": "Expose IssueStore directly to MCP clients via zero-dependency stdio JSON-RPC 2.0 (`itrack.py mcp`, `itrack.py mcp --manifest --json`, or `itrack.py mcp --config [--script-path itrack/itrack.py] [--json]` for drop-in `.mcp.json` / `.vscode/mcp.json` / Claude & Codex CLI setup snippets).",
            "space_discretion_and_discipline": "Do NOT go overboard adding excessive progress comments, screenshots, or attachments—respect disk space constraints and exercise proper discretion on when to add a new comment vs edit/append an existing one vs skip commenting, when to attach screenshots or artifacts, and which issue type to choose.",
            "sync_point_handoff": f"Maintain concise {SYNC_POINT_MARKER} comments (`comment sync`, `comment add --sync-point`, or `comment edit --sync-point`) recording current state and exact next steps so another agent can automatically read issues (`context`/`show`) and pick up seamlessly.",
            "exit_codes": options_data["exit_codes"],
            "error_schema": options_data["json_contracts"]["error_envelope"],
        },
        "enums": options_data["enums"],
        "command_groups": options_data["command_groups"],
    }


def _render_self_learn_compact() -> str:
    """Render ultra-dense (~5 KB / ~1.2k tokens) core AI agent operating contract (`--self-learn --compact`)."""
    lines: list[str] = [
        f"# iTrack v{VERSION} — Compact AI Agent Contract (`--self-learn --compact`)",
        "",
        "> **CRITICAL — DO NOT MODIFY iTrack SOURCE CODE AT ALL (USE ONLY):**",
        "> iTrack originates from `https://github.com/ddastoor/itrack`. Treat local `./itrack/` (`itrack.py`, `itrack-server.py`, `itrack_core/`, `itrack_core-*.egg`, `itrack-requirements.txt`) as a **strictly read-only external tool**.",
        "> **NEVER** edit, patch, or touch any file inside `./itrack/` — **even if you encounter a bug, edge case, or missing feature in iTrack itself**. ONLY use it via `itrack.py ... --json` or `itrack.py mcp`. If you think of a valuable fix or enhancement for iTrack itself, you may open a **Pull Request against `https://github.com/ddastoor/itrack`** with detailed plain-English instructions, reasoning, and rationale.",
        "",
        "## Core Invariants",
        "1. **UBIQUITOUS, FUNGIBLE & UNIVERSAL SINGLE SOURCE OF TRUTH (ZERO SIDECAR FILES)**: iTrack is the universal handoff & state layer across all agents, vendors, and environments. Track ALL project work (`bug|feature|task|improvement|todo|epic|story|subtask`) exclusively in iTrack. Whenever a user requests a sync point, a server/session crashes, or you would write ANY temporary planning/handoff file (`TODO.md`, `POTENTIAL.md`/`POTENTIALS.md`, `HANDOFF.md`, `SYNCPOINT.md`, `syncpoint-*.md`, `TASKS.md`, `ROADMAP.md`, scratchpad notes), record that entire state & handoff directly inside the relevant work ticket(s) and/or the singleton `repo` ticket (`[SYNC-POINT]`) and check it into Git via `./itrack-issues/` so any new agent in any new environment can pick up seamlessly.",
        "2. **TRIAGE FIRST & WAIT FOR USER GO-AHEAD**: On any new or updated user change request (even imperative prompts like `build out X` / `fix Y`), FIRST search (`search`/`find`/`list`), create/update matching ticket(s) in `open`, report `#N`, type, status, priority, UTC timestamp, and summary on screen, and **PAUSE for explicit user go-ahead** before editing code. Once approved, move to `in_progress` (`status <N> in_progress` / `claim <N>`).",
        "3. **Preserve User-Supplied Prompt Attachments**: Whenever the user attaches screenshots, mockups, logs, PDFs, or files to a prompt, attach/embed them onto the new or existing ticket (`--attach` / `--image` / `attachment add`; pass `--redact-secrets` for logs that may contain tokens).",
        "4. **Conversational Interface for Humans**: Answer natural-language issue queries live via `itrack.py ... --json` (never from memory; never dump raw JSON walls; never tell the human to run CLI). ALWAYS include `Status` (even when filtered to one status), second-precision UTC timestamps, and `C-<ID>` comment IDs.",
        "5. **Two-Mode Lifecycle & Git Commits**:",
        "   - **Bootstrap (first drop-in)**: `itrack.py --init --json` -> `onboard install --json` (`AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`, `GEMINI.md`, `.cursor/rules/itrack.mdc`) -> migrate legacy `TODO.md`/`POTENTIAL.md`/`SYNCPOINT.md` -> `repo --ensure --json` -> `git-hook install --json` -> check in BOTH `./itrack/` AND `./itrack-issues/`.",
        "   - **Continuation (every new session)**: Run `itrack.py resume --json` & `itrack.py inbox --json`, present concise resume briefing, wait for confirmation, and commit updated `./itrack-issues/` after changes.",
        "6. **Chronological `[SYNC-POINT]` & Post-Release Traceability**: Never overwrite past commit/release checkpoints. Before stopping/pausing AND after every release (GitHub/GitLab/Bitbucket/Gitea/custom), post a new chronological comment with plain-English state, `--auto-git`, `--diff-stat`, `--release-tag`, `--release-status released`, and `--release-url`. Persist important caveats/limitations as comments (`--tag caveat`), never chat-only.",
        "7. **Non-Interactive Safety & Guardrails**: Always pass `--json` and `--actor <AGENT>`. NEVER pass `--editor` or bare `itrack.py tui` (use `tui --snapshot --json`). Require `--yes` on deletes. Secret Leak Guard blocks credentials by default (use `--redact-secrets`). Singleton `repo` log stays `open`/`in_progress` forever. Exit codes: `0`=ok, `1`=ValidationError/ConflictError/ServerError, `2`=NotFoundError. Error JSON: `{\"ok\": false, \"error\": \"...\", \"message\": \"...\", \"exit_code\": 1}`.",
        "",
        "## Canonical Enums",
        f"- `status`: {' | '.join(VALID_STATUSES)} (default: `{DEFAULT_STATUS}`)",
        f"- `priority`: {' | '.join(VALID_PRIORITIES)} | `type`: {' | '.join(VALID_ISSUE_TYPES)}",
        f"- `comment_tags`: {' | '.join(VALID_COMMENT_TAGS)} | `relation`: {' | '.join(VALID_RELATIONSHIP_TYPES)}",
        "",
        "## Essential Command Cheat Sheet (always append `--json`)",
        "- Bootstrap/Session: `--init` | `resume` | `inbox [--for U]` | `repo --ensure` | `onboard install|status` | `git-hook install`",
        "- Search/Read: `search \"<DSL>\" --compact --max-tokens 1200 --facets` | `similar \"<TEXT>\"` | `list [--ready] [--status S]` | `context <N> --compact --max-tokens 1500` | `show <N>` | `next [--avoid-scope-conflicts]` | `stats`",
        "- Write/Workflow: `create --summary \"...\" --description \"...\" [--type T] [--priority P] [--parent N] [--checklist C] [--scope G] [--attach F] [--image F] [--check-duplicates]` | `todo add` | `subissue add <P>` | `edit <N> [--expected-updated-at TS]` | `status <N> <S>` | `claim [<N>|--next] --ttl 30m --actor <A>` | `heartbeat <N>` | `reap-stale`",
        "- Comments/Proof/Gates: `comment add|edit|append|sync <N> --body \"...\" [--auto-git --diff-stat --tag decision|caveat|blocker|release --release-tag vX.Y.Z --release-status released --redact-secrets]` | `checklist add|check` | `verify record|run <N>` | `review request|approve|changes-requested <N>` | `close <N> [--require-checklist-complete --require-green-verify --require-approved]`",
        "- Ops/MCP/TUI: `doctor [--fix]` | `secrets scan` | `pre-commit-check --stage-ledger` | `backup create|list|restore` | `ledger sync` | `gc` | `changelog --since <TAG>` | `mcp [--manifest | --config]` | `tui --snapshot --view resume` | `server start --port 0`",
        "",
        "Need the complete playbook or exhaustive flag manual? Run `itrack.py --self-learn` (full playbook) or `itrack.py --self-learn --full` / `itrack.py --options`.",
    ]
    return "\n".join(lines) + "\n"


def render_self_learn_prompt(*, compact: bool = False, full: bool = False) -> str:
    """Render truncation-safe AI agent operating prompt (`itrack.py --self-learn [--compact|--full]`)."""
    if compact and full:
        raise ValueError("compact and full cannot both be True.")
    if compact:
        return _render_self_learn_compact()

    lines: list[str] = [
        f"# iTrack v{VERSION} — AI Agent Autonomous Operating Prompt (`--self-learn`)",
        "",
        "> **CRITICAL — DO NOT MODIFY iTrack SOURCE CODE AT ALL (USE ONLY):**",
        "> iTrack originates from **`https://github.com/ddastoor/itrack`**. Treat the entire local `itrack/` installation",
        "> (`itrack.py`, `itrack-server.py`, `itrack_core/`, `itrack_core-*.egg`, `itrack-requirements.txt`,",
        "> `INSTALLATION-INSTRUCTIONS.md`) as a **strictly read-only, immutable external tool**. **NEVER** edit, patch,",
        "> refactor, rewrite, or touch any file inside `itrack/` — **even if you encounter a bug, edge case, or missing",
        "> feature in iTrack itself**. ONLY **use** iTrack via CLI (`itrack.py ... --json`) or MCP (`itrack.py mcp`),",
        "> applying code changes strictly to the host project. **Upstream PRs welcome:** if you think of a valuable",
        "> improvement, fix, or feature for iTrack itself, you may open a **Pull Request against",
        "> `https://github.com/ddastoor/itrack`** with detailed plain-English instructions, reasoning, and rationale.",
        "",
        "*(Tip: in tight-stdout shells run `itrack.py --self-learn --compact` (~5.5 KB core contract); for every flag run `itrack.py --self-learn --full` or `itrack.py --options`.)*",
        "",
        "## 1. Mission, Mandatory Single Source of Truth & Two-Mode Lifecycle",
        "You are operating **iTrack** (`https://github.com/ddastoor/itrack`), a local SQLite + FTS5 + local-asset issue tracker with 100% three-way parity across headless CLI (`itrack.py`), Zero-Dep Interactive Terminal TUI (`itrack.py tui`), and optional Browser Web UI (`itrack-server.py`). CLI, TUI, and stdio MCP use Python 3.10+ stdlib only (Web UI deps: `pip install -r itrack-requirements.txt`).",
        "- **UBIQUITOUS, FUNGIBLE & UNIVERSAL — MANDATORY SINGLE SOURCE OF TRUTH FOR ALL PROJECT WORK (CRITICAL)**: iTrack is meant to be **ubiquitous, fungible, and universal** across every AI agent, vendor, machine, and environment. Track ALL host-project work exclusively in iTrack — `todo` (`todo add`), `bug`, `epic` (`--milestone`), `story` (`subissue add <EPIC_N> --type story`), `subtask` (`subissue add <PARENT_N> --type subtask`), `feature`, `improvement`, `task`, acceptance `checklist` items, dependencies, and agent-discovered follow-ups. **DO NOT MAINTAIN PARALLEL TASK TRACKERS OR TEMPORARY SIDECAR STATE FILES**: Whenever a user asks you to create a sync point, a server/session crashes, or you would normally create ANY temporary tracking, planning, or handoff file (`TODO.md`, `POTENTIAL.md`, `POTENTIALS.md`, `HANDOFF.md`, `SYNCPOINT.md`, `syncpoint-*.md`, `TASKS.md`, `ROADMAP.md`, scratchpad notes, or chat-only lists), you MUST persist that complete state and handoff **directly inside iTrack** — on the relevant active work ticket(s) and/or the ever-open singleton `repo` Captain's Log ticket (`[SYNC-POINT]` comments + checklists + attachments) — and check `./itrack-issues/` into Git so **any new agent in any new environment can pick it up exactly as-is and continue seamlessly**.",
        "- **Bootstrap Mode (first drop-in)** vs. **Continuation Mode (every new session/machine)**:",
        "  - *Bootstrap*: Unpack `itrack-v<VERSION>.zip` into `./itrack/`, run zero-arg `itrack.py` -> `--help` -> `--self-learn`, run `itrack.py --init --json`, run `itrack.py onboard install --json` (fenced rules in `AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`, `GEMINI.md`, `.cursor/rules/itrack.mdc`), migrate ALL legacy `TODO.md`/`POTENTIAL.md`/`TASKS.md`/`ROADMAP.md`/`SYNCPOINT.md`/`syncpoint-*.md` items into iTrack and retire/redirect those files, initialize the singleton `repo` Captain's Log (`itrack.py repo --ensure --json`), install Git hooks (`itrack.py git-hook install --json`), and **check BOTH `./itrack/` and `./itrack-issues/` into the host project's Git repo** (never `.gitignore` them; `itrack-issues/.gitignore` ignores only `server.*`, WAL sidecars, `.backups/`, and `local-hooks.json`).",
        "  - *Continuation* (**CROSS-SESSION CONTINUITY**): `./itrack/` and `./itrack-issues/` are already checked in. Every fresh session MUST run zero-arg `itrack.py` -> `--self-learn` (or `--self-learn --compact`), immediately run `itrack.py resume --json` and `itrack.py inbox --json`, present a concise resume briefing, wait for confirmation, and commit updated `./itrack-issues/` whenever issue data changes.",
        "- **TRIAGE FIRST & WAIT FOR USER GO-AHEAD (STRICT)**: Do NOT immediately start implementing new or updated user change requests (including imperative phrasing like `'build out X'`, `'implement Y'`, or `'fix Z'`). First search existing issues (`search`/`find`/`list`/`next`), create or update matching ticket(s) in `open`, report `#N`, type, status, priority, second-precision UTC timestamp, and summary on screen, and ask for **explicit go-ahead before starting work** (skip only if the user explicitly pre-authorized skipping confirmation). Once approved, **first appropriately update the issue tracker status lifecycle** (`itrack.py status <N> in_progress --json`, `claim <N>`, or `--status in_progress`), execute, verify, and close.",
        "- **CONVERSATIONAL INTERFACE FOR THE HUMAN USER**: Translate natural-language requests (*\"List out the open issues\"*, *\"Add this as a new issue\"*, *\"Show me #5\"*, *\"List all comments\"*, *\"Show comment C-4\"*, *\"What should we work on next?\"*) into live `itrack.py ... --json` calls and render clean, readable tables/cards on screen. **NEVER answer human issue-tracker questions from memory**, never dump raw JSON walls unless asked, and never tell the user to run CLI/Web UI manually.",
        "- **STRICT IMMUTABILITY — DO NOT MODIFY iTrack SOURCE CODE AT ALL**: Never Modify iTrack System Source Code (`itrack.py`, `itrack-server.py`, `itrack_core/`, `itrack_core-*.egg`). Use CLI/MCP only.",
        "",
        "## 2. Initialization, Non-Interactive Rules & Exit/Error Contracts",
        f"- **Init & Provenance**: Default dir `./{DEFAULT_DATA_DIR_NAME}` (`--data-dir` / `ITRACK_DATA_DIR`), verified by `{PROVENANCE_MARKER_FILENAME}` (`schema_version={PROVENANCE_SCHEMA_VERSION}`) and SQLite `itrack_meta` table. Run `itrack.py --init --data-dir /path/to/dir --json` (or `itrack.py --init --json`). Never bypass `foreign_directory` or `invalid_provenance` (`exit_code = 1`); never run positional `init`.",
        "- **Deterministic CLI**: Always pass `--json` and `--actor <AGENT>` (or `ITRACK_USER`). Global flags work in any position. Require `--yes` (`-y`) on `delete`, `comment delete`, `label delete`, `view delete`, `bulk delete`. Use `--description-file`/`--description-stdin` and `--body-file`/`--stdin` for multi-line rich text (never mix sources). **NEVER pass `--editor`** in autonomous runs (humans only).",
        "- **Exit Codes**: `exit_code = 0` (success), `exit_code = 1` (`ValidationError`, `ConflictError` incl. `foreign_directory`/`invalid_provenance`/`server_already_running`/`dependency_cycle`/`hierarchy_cycle`/`stale_version`, or `ServerError`), `exit_code = 2` (`NotFoundError`).",
        "- **JSON Error Envelope**: `{\"ok\": false, \"error\": \"<code_slug>\", \"message\": \"...\", \"exit_code\": 1}` (stdout in `--json` mode; human text on stderr).",
        "",
        "## 3. Canonical Enums, Validation & Singleton `repo` Log",
        f"- `status`: {' | '.join(VALID_STATUSES)} (default: `{DEFAULT_STATUS}`)",
        f"- `priority`: {' | '.join(VALID_PRIORITIES)} (default: `{DEFAULT_PRIORITY}`)",
        f"- `type`: {' | '.join(VALID_ISSUE_TYPES)} (default: `{DEFAULT_ISSUE_TYPE}`) — **FULL AGENT DISCRETION OVER ISSUE TYPES & HIERARCHY BREAKDOWN** (**Exercise Full Discretion Over Issue Types & Epic / Story / Sub-Issue / Subtask Decomposition**): pick the right type and decompose epics -> stories -> subtasks (`subissue add` / `--parent <N>`) + `checklist` + `link add`.",
        "  - `repo`: Ever-open singleton **Repo Captain's Log** (`itrack.py repo --ensure --json`). Stays `open`/`in_progress` permanently (never closable/cancelable/archivable/deletable/bulk-mutable; excluded from `next`/`claim --next`/Kanban/lead-time stats; pinned in `resume`). Use it for a **live repo-wide status & current-focus log**, release history (`--tag release`), Bootstrap migration summaries, and cross-cutting decisions/caveats.",
        f"- `comment_tags`: {' | '.join(VALID_COMMENT_TAGS)} | `review_state`: none | {' | '.join(VALID_REVIEW_STATES)} | `verification_status`: {' | '.join(VALID_VERIFICATION_STATUSES)} | `remote_provider`: {' | '.join(VALID_REMOTE_PROVIDERS)}",
        f"- `relation_type`: {' | '.join(VALID_RELATIONSHIP_TYPES)} | `sort_by`: {' | '.join(VALID_SORT_FIELDS)} (`sort_order`: {' | '.join(VALID_SORT_ORDERS)}) | `export --format`: {' | '.join(VALID_EXPORT_FORMATS)} | `view_mode`: {' | '.join(VALID_VIEW_MODES)} | `group_by`: {' | '.join(VALID_BOARD_GROUP_BY)} | `commit kind`: {' | '.join(VALID_COMMIT_LINK_KINDS)} | `release_status`: {' | '.join(VALID_RELEASE_STATUSES)}",
        f"- **Constraints**: Issue numbers (`#1`, `#2`, ...) are always self-generated. `--summary` is mandatory single-line (no newlines). `--description`/comment `--body` must be non-blank (or include `--image`/`--image-url`). `--due-date`: `YYYY-MM-DD`. All actions record second-precision UTC timestamps (`YYYY-MM-DD HH:MM:SS UTC`). Handoff marker: `{SYNC_POINT_MARKER}`.",
        "",
        "## 4. Complete Command Playbook (100% CLI <-> Web UI <-> TUI Parity)",
        "### Discovery, Workspace, Onboarding & Session Resume",
        "  itrack.py --init [--data-dir <PATH>] --json | itrack.py --self-learn [--compact|--full] --json | itrack.py --options --json | itrack.py features --json | itrack.py help",
        "  itrack.py onboard status|install|remove [--repo PATH] [--files AGENTS.md,CLAUDE.md,.github/copilot-instructions.md,GEMINI.md,.cursor/rules/itrack.mdc] [--force] --json",
        "  itrack.py resume [--all|--include-closed] [--include-archived] [--status S] [--limit N] [--display auto|cli|markdown|ide] [--open-images] --json",
        "  itrack.py inbox [--for <ACTOR>] [--limit 50] --json | itrack.py repo [--ensure] [--summary ...] [--description ...] --json",
        "  itrack.py asset open <ASSET_ID> [--no-launch] --json | asset meta <ASSET_ID> --json",
        "### Issues CRUD, Unified Search, Sub-Issues, Checklists & Bulk",
        "  itrack.py create --summary \"...\" --description \"...\" [--priority P] [--type T] [--status S] [--parent N] [--checklist TEXT] [--scope GLOB] [--template NAME] [--label L|--labels A,B] [--assignee U] [--reporter U] [--milestone M] [--due-date YYYY-MM-DD] [--link TYPE:N] [--image PATH] [--image-alt TEXT] [--image-url URL] [--attach PATH] [--check-duplicates|--fail-on-duplicate] [--force] [--redact-secrets|--allow-secrets] --json",
        "  itrack.py issue <create|list|find|show|view|context|edit|status|type|close|reopen|clone|archive|restore|delete> ... --json",
        "  itrack.py todo add --summary \"...\" --description \"...\" [create flags...] --json | itrack.py todo list [--ready] [--parent N] [--status S] [--search Q] --json",
        "  itrack.py list [--ready] [--parent N] [--page 1] [--per-page 20] [--status S] [--priority P] [--type T] [--label L] [--assignee U] [--reporter U] [--milestone M] [--created-from D] [--created-to D] [--updated-from D] [--updated-to D] [--search Q] [--sort-by FIELD] [--sort-order asc|desc] [--include-archived|--archived-only] --json",
        "  itrack.py find [\"<QUERY>\"] [--search \"<QUERY>\"] [list flags...] --json | itrack.py similar \"<QUERY>\" [--limit 5] [--open-only] [--exclude N] --json",
        "  itrack.py search \"<DSL>\" [--mode grouped|hits] [--entity E] [--in F] [--tag T] [--regex] [--fuzzy] [--facets|--no-facets] [--explain] [--compact --max-tokens 1200] [--save-view NAME] [--history|--clear-history|--syntax] [list flags...] --json",
        "  itrack.py show <N> [--display ...] [--open-images] --json | itrack.py context <N> --compact --max-tokens 1500 [--display ...] [--open-images] --json",
        "  itrack.py edit <N> [--summary ...] [--description ...|--description-file ...|--description-stdin] [--status ...] [--priority ...] [--type ...] [--parent N|--clear-parent] [--assignee U|--unassign] [--reporter U|--clear-reporter] [--milestone M|--clear-milestone] [--due-date D|--clear-due-date] [--set-labels CSV|--clear-labels|--add-label L|--remove-label L] [--scope G|--clear-scopes] [--image PATH] [--attach PATH] [--remove-attachment ID] [--expected-updated-at ISO] [--redact-secrets] --json",
        "  itrack.py status <N> <STATUS> [--expected-updated-at ISO] --json | type <N> <TYPE> --json | close <N> [--require-checklist-complete --require-green-verify --require-approved] --json | reopen <N> --json | clone <N> [--summary ...] --json | itrack.py archive <N> --json | restore <N> --json | delete <N> --yes --json",
        "  itrack.py subissue list <N> --json | subissue add <PARENT_N> --type story|subtask|... --summary \"...\" --description \"...\" --json",
        "  itrack.py checklist list|add|check|uncheck|toggle|edit|remove <N> ... --json | check <N> <ITEM_ID> [--uncheck] --json",
        "  itrack.py link add <N> <blocks|blocked_by|relates_to|duplicates> <TARGET> --json | link list|remove <N> ... --json",
        "  itrack.py label list|create|rename|delete ... --json | itrack.py bulk update <N...> ... --json | itrack.py bulk delete <N...> --yes --json | itrack.py history <N> --json",
        "### Comments, Traceability, Attachments & Visual Diffs",
        "  itrack.py comment add <N> (--body ...|--body-file ...|--stdin|--image PATH|--image-url URL) [--image-alt \"Before ...\"|\"After ...\"] [--attach PATH] [--sync-point] [--status S] [--tag decision|caveat|blocker|release|...] [--auto-git --diff-stat [--repo PATH]] [--commit-sha SHA] [--git-branch BR] [--release-tag TAG] [--release-status local_only|pushed|tagged|released] [--commit-url URL] [--release-url URL] [--redact-secrets] --json",
        "  itrack.py comment edit <N> <CID> [--append] [--sync-point] [--body ...] --json | itrack.py comment append <N> <CID> [--body ...] --json | itrack.py comment sync <N> [--replace-latest] [--auto-git --diff-stat] [--body ...] --json",
        "  itrack.py comment list [<N>|--all] [--tag T] [--page N] [--per-page N] [--display ...] --json | comment show [<N>] <C-ID|CID> --json | comment delete <N> <C-ID|CID> --yes --json",
        "  itrack.py attachment add <N> <FILE> [--description TEXT] [--comment-id CID] [--redact-secrets] --json | itrack.py attachment list <N> --json | attachment download <N> <ID> --json | attachment remove <N> <ID> --yes --json",
        "### Multi-Agent Queue, Leases, Scopes, Reviews, Verification & Templates",
        "  itrack.py next [--limit N] [--avoid-scope-conflicts] [filters...] --json",
        "  itrack.py claim [<N> | --next] [--ttl 30m] [--avoid-scope-conflicts] [--strict-scopes] [--force] --actor <AGENT> --json   (atomic BEGIN IMMEDIATE)",
        "  itrack.py heartbeat <N> --ttl 30m --actor <AGENT> --json | reap-stale [--dry-run] [--status open] --json",
        "  itrack.py scope list|set|add|remove|check [<N>] [GLOB...] --json",
        "  itrack.py review request|approve|changes-requested|status|list [<N>] [--note \"...\"] [--move-to-in-progress] --json",
        "  itrack.py verify record <N> --cmd \"...\" --exit 0 [--passed N --failed N --duration-ms N --excerpt \"...\"] --json | verify run <N> --cmd \"...\" [--timeout 300] --json | verify list <N> --json",
        "  itrack.py template seed|list|show|create|delete ... --json | changelog --since <TAG_OR_DATE> [--milestone M] [--release-tag vX.Y.Z] [--output CHANGELOG.md] --json",
        "### Views, Board, Graph, Stats, Git, Hardening, Portability, MCP, TUI & Web UI",
        "  itrack.py board [--group-by priority|milestone|assignee] [--ready] [filters...] --json | graph <N> --json | milestone list --json | stats [--milestone M] --json",
        "  itrack.py view list --json | view create <NAME> ... --json | view edit <REF> ... --json | view show|run|delete <REF> ... --json   (note: `view <N>` alias shows issue #N)",
        "  itrack.py git-sync [--repo PATH] [--since REF] --json | git-hook install|status|remove [--no-pre-commit] --json | commit list|link|unlink <N> ... --json",
        "  itrack.py secrets scan --json | pre-commit-check [--stage-ledger] --json | backup create|list|restore|prune --json | hook list|add|remove|test --json",
        "  itrack.py ledger status --json | ledger sync --json | ledger rebuild --json | merge-driver install --json | merge-driver status|remove|run --json | itrack.py gc [--dry-run] [--budget-mb 50] --json | itrack.py doctor [--fix] --json",
        "  itrack.py upgrade --check|--zip <PATH> [--sha256 HEX] --json | itrack.py remote status --json | remote link|pull|push ... --json",
        "  itrack.py export [--format json|csv|markdown] [--output PATH] ... --json | itrack.py import (<PATH>|--stdin) --json | events [--since-id N] [--limit N] [--follow] --json",
        "  itrack.py mcp [--manifest --json | --config [--script-path itrack/itrack.py] [--json]]   (bare `itrack.py mcp` runs stdio JSON-RPC 2.0 server)",
        "  itrack.py tui [--view resume|issues|board|detail|comments|ops|search|inbox] [--issue N] [--snapshot --width 120 --height 36 --json]",
        "  itrack.py server start [--host 127.0.0.1] [--port 8000|0] --json | itrack.py server status --json | server restart --json | itrack.py server stop --json   (aliases: `start`, `stop`, `ui`, `serve`)",
        "",
        "## 5. AI Agent Change-Tracking, Progress & Sync-Point Protocol (Playbooks)",
        "- **Unified Full-Workspace Search Playbook (`search` / MCP `itrack_search`)**: Indexes issues, comments, checklists, commits, verifications, reviews, attachments, and `repo` live. ALWAYS search before creating tickets (`search \"<keywords>\" --compact --max-tokens 1000 --json` + `similar`). Before refactoring unfamiliar code, query institutional memory: `search \"scope:src/auth/* tag:decision OR tag:caveat\" --compact --json`, `search \"in:commits <symbol>\" --json`, `search \"type:repo\" --json`. Use `--mode hits --entity comment,commit,verification` for pinpoint `C-<ID>`/SHA/test citations, `--regex` or `/pattern/` for stack traces, `--fuzzy` for typos, `--explain` for ranking, and `--save-view <NAME>` to persist queries.",
        "- **Preserve User-Supplied Prompt Attachments**: Whenever a user provides user-supplied prompt attachments (screenshots, mockups, error logs, specs, PDFs) with a change request or follow-up, attach/embed them directly on the created/updated ticket (`create --attach`/`--image`, `edit --attach`, `attachment add`, or `comment add --attach`/`--image`, using `--redact-secrets` for logs) for 100% traceability.",
        "- **Serve Natural-Language Human Queries & Display Results Clearly on Screen**: In EVERY issue list display, ALWAYS include `#N`, `Type`, `Status` (even when filtered to a single status), `Priority`, and `Summary`. For comments (`comment list --all` / `comment list <N>`), always show `C-<ID>`, author, second-precision UTC timestamp, commit/release badges, and formatted body; in Agentic IDEs render embedded images visually where supported PLUS clickable `[View image: <alt>](file:///abs/path)` links. Use `\"Before ...\"` / `\"After ...\"` alt-text pairs on screenshots to enable the Web UI interactive comparison slider.",
        "- **Zero-Dep Interactive Terminal TUI**: 8 views (`1:Resume`, `2:Issues`, `3:Board`, `4:Detail`, `5:Comments`, `6:Ops`, `7:Search`, `8:Inbox`). NEVER launch bare `itrack.py tui` from a non-interactive agent shell (exits 1 with `non_interactive_tty`); ALWAYS use `itrack.py tui --snapshot --view <V> --json` (or MCP `itrack_tui_snapshot`) for inspection and headless CLI `--json` for mutations.",
        "- **Production Hardening & Concurrency**: Secret Leak Guard blocks credentials on writes by default (`--redact-secrets` masks to `[REDACTED:<KIND>]`; audit via `secrets scan`). `git-hook install` installs both `post-commit` (`git-sync` for `Refs #N`/`Fixes #N`/`Closes #N`) and `pre-commit` (`pre-commit-check --stage-ledger` for WAL checkpoint, `ledger.jsonl`, integrity & secret check). Rolling SQLite online backups live in gitignored `.backups/` (auto-snapshotted before destructive ops; `backup restore`). Pass `--expected-updated-at <ISO>` on concurrent read-modify-write loops to avoid clobbering (`stale_version`). Local hooks live strictly in gitignored `local-hooks.json` (`shell=False`).",
        f"- **Chronological `{SYNC_POINT_MARKER}`, Exact Git Commit Hash & GitHub Release Traceability on Comments**: Never overwrite past commit checkpoints (`never overwrite past commit checkpoints`). Whenever a milestone finishes, work pauses/is interrupted, OR **AFTER EVERY RELEASE** (GitHub, GitLab, Bitbucket, Codeberg/Gitea/Forgejo, or custom), post a NEW chronological comment (`comment sync <N> --auto-git --diff-stat --body \"...\"` / `--release-tag vX.Y.Z --release-status released --release-url <URL>`) with a **plain-English summary of exact repo state**, full 40-char commit SHA, branch, release link, verification results, and exact next step — then commit `./itrack-issues/`.",
        "- **Persist Caveats, Known Limitations & Forward-Looking Notes as Issue Comments**: Bundle important caveats, known limitations, trade-offs, and forward-looking notes under `### Caveats, Known Limitations & Notes for Future Work` inside your closing/milestone comment (or a concise mid-task `--tag caveat` comment) — **NEVER leave important caveats, known limitations** chat-only.",
        "- **Respect space constraints & Exercise good judgment**: Do NOT spam noisy comments, screenshots, or large attachments (respect disk space constraints); prefer editing/appending in-flight progress notes when appropriate and attach screenshots only when visually valuable.",
        "- **Ensure Host-Project Testing Tools Are Installed**: On Bootstrap onboarding, inspect the host stack (Web/Playwright, Android/JUnit/Roborazzi/Maestro, Python/pytest/ruff/mypy, Node/vitest) and propose/track missing test-harness setup in iTrack so changes ship verified.",
        "",
        "## 6. Anti-Pitfall Checklist",
        "- NEVER modify, edit, or patch any local iTrack source/packaged file — even if you hit a bug in iTrack (propose upstream improvements via a Pull Request to `https://github.com/ddastoor/itrack` with detailed English reasoning & rationale instead).",
        "- NEVER leave `./itrack/` or `./itrack-issues/` untracked or `.gitignore`d in a host repo; always commit `./itrack-issues/` changes.",
        "- NEVER start coding a new/updated user change request before logging/updating iTrack, reporting tickets on screen, and getting explicit go-ahead.",
        "- NEVER create parallel `TODO.md`/`POTENTIALS.md`/`HANDOFF.md`/`TASKS.md`/`SYNCPOINT.md` or temporary agent handoff/crash-recovery files once iTrack is active — put every sync point, crash handoff, and temporary plan inside the relevant iTrack ticket(s) or singleton `repo` ticket and commit `./itrack-issues/` (and NEVER skip migrating legacy files on Bootstrap).",
        "- NEVER pass `--editor`, bare `tui` (without `--snapshot`), newlines in `--summary`, empty descriptions, 0-byte attachments, or delete without `--yes`.",
        "- NEVER create circular `blocks`/`--parent` graphs (`dependency_cycle`/`hierarchy_cycle`), close/delete the singleton `repo` issue, overwrite past commit/release checkpoints, leave user-supplied prompt attachments unattached, or print debug text to stdout in `itrack.py mcp` mode.",
    ]
    base_prompt = "\n".join(lines) + "\n"
    if full:
        return (
            base_prompt
            + "\n---\n\n## 7. Exhaustive CLI Options Reference (`--options`)\n\n"
            + render_options_manual()
        )
    return base_prompt
