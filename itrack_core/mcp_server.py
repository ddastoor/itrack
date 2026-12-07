"""Zero-dependency JSON-RPC 2.0 stdio MCP server exposing IssueStore capabilities."""

from __future__ import annotations

import io
import json
import sys
from typing import Any, BinaryIO, TextIO

from itrack_core.analytics import compute_workspace_stats
from itrack_core.backups import create_backup, list_backups, prune_backups, restore_backup
from itrack_core.changelog import generate_changelog
from itrack_core.context_packer import pack_compact_issue_context
from itrack_core.git_tracker import (
    inspect_git_head,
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
    sync_ledger,
)
from itrack_core.maintenance import run_workspace_doctor, run_workspace_gc
from itrack_core.onboarding import (
    inspect_repo_onboarding,
    install_repo_onboarding,
    remove_repo_onboarding,
)
from itrack_core.remote_sync import get_remote_status, pull_remote_issues, push_remote_issue
from itrack_core.search_engine import SEARCH_SYNTAX_GUIDE, execute_unified_search
from itrack_core.secrets_guard import scan_workspace_for_secrets
from itrack_core.similarity import find_similar_issues
from itrack_core.models import (
    ITrackError,
    SINGLETON_REPO_TYPE,
    VALID_BOARD_GROUP_BY,
    VALID_COMMENT_TAGS,
    VALID_ISSUE_TYPES,
    VALID_PRIORITIES,
    VALID_RELATIONSHIP_TYPES,
    VALID_RELEASE_STATUSES,
    VALID_STATUSES,
    VALID_TUI_VIEWS,
    VALID_VIEW_MODES,
    VERSION,
    ValidationError,
    validate_enum,
)
from itrack_core.storage import IssueStore, _UNSET as _STORE_UNSET
from itrack_core.tui import render_tui_snapshot
from itrack_core.upgrader import apply_upgrade, check_for_upgrade

MCP_PROTOCOL_VERSION = "2024-11-05"

MCP_TOOLS_CATALOG: list[dict[str, Any]] = [
    {
        "name": "itrack_list_issues",
        "description": "List or search issues with pagination, filters, ready_only, and parent_number.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "page": {"type": "integer", "minimum": 1, "default": 1},
                "per_page": {"type": "integer", "minimum": 1, "maximum": 500, "default": 20},
                "status": {"type": "string", "enum": list(VALID_STATUSES)},
                "priority": {"type": "string", "enum": list(VALID_PRIORITIES)},
                "issue_type": {"type": "string", "enum": list(VALID_ISSUE_TYPES)},
                "labels": {"type": "array", "items": {"type": "string"}},
                "assignee": {"type": "string"},
                "milestone": {"type": "string"},
                "search": {"type": "string"},
                "ready_only": {"type": "boolean", "default": False},
                "parent_number": {"type": "integer"},
                "include_archived": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "itrack_ready_issues",
        "description": "List dependency-aware ready unblocked open issues ordered by priority and downstream fan-out.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "page": {"type": "integer", "minimum": 1, "default": 1},
                "per_page": {"type": "integer", "minimum": 1, "maximum": 500, "default": 20},
                "issue_type": {"type": "string", "enum": list(VALID_ISSUE_TYPES)},
                "priority": {"type": "string", "enum": list(VALID_PRIORITIES)},
                "labels": {"type": "array", "items": {"type": "string"}},
                "milestone": {"type": "string"},
                "search": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_get_issue",
        "description": "Load full issue detail including checklist, sub-issues, commits, comments, attachments, and activity.",
        "inputSchema": {
            "type": "object",
            "properties": {"issue_number": {"type": "integer"}},
            "required": ["issue_number"],
        },
    },
    {
        "name": "itrack_get_context",
        "description": "Load full issue detail plus extracted [SYNC-POINT] handoff comments for agent pickup.",
        "inputSchema": {
            "type": "object",
            "properties": {"issue_number": {"type": "integer"}},
            "required": ["issue_number"],
        },
    },
    {
        "name": "itrack_create_issue",
        "description": "Create a new auto-numbered issue with mandatory single-line summary and non-blank description.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "summary": {"type": "string"},
                "description": {"type": "string"},
                "status": {"type": "string", "enum": list(VALID_STATUSES), "default": "open"},
                "priority": {"type": "string", "enum": list(VALID_PRIORITIES), "default": "medium"},
                "issue_type": {"type": "string", "enum": list(VALID_ISSUE_TYPES), "default": "task"},
                "labels": {"type": "array", "items": {"type": "string"}},
                "assignee": {"type": "string"},
                "reporter": {"type": "string"},
                "milestone": {"type": "string"},
                "due_date": {"type": "string"},
                "parent_number": {"type": "integer"},
                "checklist": {"type": "array", "items": {"type": "string"}},
                "allow_secrets": {"type": "boolean", "default": False},
                "redact_secrets": {"type": "boolean", "default": False},
                "actor": {"type": "string"},
            },
            "required": ["summary", "description"],
        },
    },
    {
        "name": "itrack_update_issue",
        "description": "Update an existing issue's fields, status, labels, or parent hierarchy.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "issue_number": {"type": "integer"},
                "summary": {"type": "string"},
                "description": {"type": "string"},
                "status": {"type": "string", "enum": list(VALID_STATUSES)},
                "priority": {"type": "string", "enum": list(VALID_PRIORITIES)},
                "issue_type": {"type": "string", "enum": list(VALID_ISSUE_TYPES)},
                "assignee": {"type": "string"},
                "milestone": {"type": "string"},
                "due_date": {"type": "string"},
                "parent_number": {"type": ["integer", "null"]},
                "set_labels": {"type": "array", "items": {"type": "string"}},
                "add_labels": {"type": "array", "items": {"type": "string"}},
                "remove_labels": {"type": "array", "items": {"type": "string"}},
                "expected_updated_at": {"type": "string"},
                "allow_secrets": {"type": "boolean", "default": False},
                "redact_secrets": {"type": "boolean", "default": False},
                "actor": {"type": "string"},
            },
            "required": ["issue_number"],
        },
    },
    {
        "name": "itrack_claim_issue",
        "description": "Atomically claim an open unblocked issue for work (sets status=in_progress and claimed_by).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "issue_number": {"type": "integer"},
                "actor": {"type": "string"},
                "force": {"type": "boolean", "default": False},
            },
            "required": ["issue_number"],
        },
    },
    {
        "name": "itrack_claim_next",
        "description": "Atomically select and claim the top-ranked ready unblocked issue.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "actor": {"type": "string"},
                "issue_type": {"type": "string", "enum": list(VALID_ISSUE_TYPES)},
                "priority": {"type": "string", "enum": list(VALID_PRIORITIES)},
                "labels": {"type": "array", "items": {"type": "string"}},
                "milestone": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_list_comments",
        "description": "List comments for one issue or across the entire workspace in a paginated fashion with unique C-<ID> identifiers.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "issue_number": {"type": "integer"},
                "page": {"type": "integer", "default": 1},
                "per_page": {"type": "integer", "default": 10},
                "author": {"type": "string"},
                "search": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string", "enum": list(VALID_COMMENT_TAGS)}},
                "sort_order": {"type": "string", "enum": ["asc", "desc"]},
                "include_archived": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "itrack_get_comment",
        "description": "Look up a single comment directly by its globally unique comment ID (e.g. 42 or 'C-42').",
        "inputSchema": {
            "type": "object",
            "properties": {
                "comment_id": {"type": ["integer", "string"]},
            },
            "required": ["comment_id"],
        },
    },
    {
        "name": "itrack_git_head",
        "description": "Inspect local git HEAD (full 40-char commit SHA, branch, tag, release_status, and derived GitHub URLs) for comment traceability.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_add_comment",
        "description": "Add a rich-text comment to an issue with optional Git commit/GitHub release traceability metadata and status transition.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "issue_number": {"type": "integer"},
                "body": {"type": "string"},
                "author": {"type": "string"},
                "status": {"type": "string", "enum": list(VALID_STATUSES)},
                "commit_sha": {"type": "string"},
                "git_branch": {"type": "string"},
                "release_tag": {"type": "string"},
                "release_status": {"type": "string", "enum": list(VALID_RELEASE_STATUSES)},
                "commit_url": {"type": "string"},
                "release_url": {"type": "string"},
                "auto_git": {"type": "boolean", "default": False},
                "repo_path": {"type": "string"},
                "allow_secrets": {"type": "boolean", "default": False},
                "redact_secrets": {"type": "boolean", "default": False},
            },
            "required": ["issue_number", "body"],
        },
    },
    {
        "name": "itrack_sync_comment",
        "description": "Create or update a [SYNC-POINT] handoff comment on an issue with optional Git commit/release traceability metadata.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "issue_number": {"type": "integer"},
                "body": {"type": "string"},
                "comment_id": {"type": "integer"},
                "replace_latest": {"type": "boolean", "default": False},
                "author": {"type": "string"},
                "status": {"type": "string", "enum": list(VALID_STATUSES)},
                "commit_sha": {"type": "string"},
                "git_branch": {"type": "string"},
                "release_tag": {"type": "string"},
                "release_status": {"type": "string", "enum": list(VALID_RELEASE_STATUSES)},
                "commit_url": {"type": "string"},
                "release_url": {"type": "string"},
                "auto_git": {"type": "boolean", "default": False},
                "repo_path": {"type": "string"},
                "allow_secrets": {"type": "boolean", "default": False},
                "redact_secrets": {"type": "boolean", "default": False},
            },
            "required": ["issue_number", "body"],
        },
    },
    {
        "name": "itrack_checklist_add",
        "description": "Add an acceptance checklist item to an issue.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "issue_number": {"type": "integer"},
                "title": {"type": "string"},
                "completed": {"type": "boolean", "default": False},
                "actor": {"type": "string"},
            },
            "required": ["issue_number", "title"],
        },
    },
    {
        "name": "itrack_checklist_toggle",
        "description": "Toggle completion state of a checklist item on an issue.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "issue_number": {"type": "integer"},
                "item_id": {"type": "integer"},
                "actor": {"type": "string"},
            },
            "required": ["issue_number", "item_id"],
        },
    },
    {
        "name": "itrack_link_issues",
        "description": "Link two issues with cycle-safe blocking/relation checks.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "issue_number": {"type": "integer"},
                "relation_type": {"type": "string", "enum": list(VALID_RELATIONSHIP_TYPES)},
                "target_number": {"type": "integer"},
                "actor": {"type": "string"},
            },
            "required": ["issue_number", "relation_type", "target_number"],
        },
    },
    {
        "name": "itrack_get_graph",
        "description": "Return upstream blocked_by and downstream blocks DAG nodes and edges for an issue.",
        "inputSchema": {
            "type": "object",
            "properties": {"issue_number": {"type": "integer"}},
            "required": ["issue_number"],
        },
    },
    {
        "name": "itrack_board",
        "description": "Return Kanban board columns (open..closed) with optional swimlane grouping.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "group_by": {"type": "string", "enum": list(VALID_BOARD_GROUP_BY)},
                "ready_only": {"type": "boolean", "default": False},
                "milestone": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_list_views",
        "description": "List saved filter/sort/view presets in the workspace.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "itrack_run_view",
        "description": "Execute a named or numeric saved view preset.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "view": {"type": ["string", "integer"]},
                "page": {"type": "integer", "minimum": 1, "default": 1},
                "per_page": {"type": "integer", "minimum": 1, "maximum": 500, "default": 20},
            },
            "required": ["view"],
        },
    },
    {
        "name": "itrack_update_view",
        "description": "Update an existing saved view preset (name, description, filters, sort, or display mode).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "view": {"type": ["string", "integer"]},
                "name": {"type": "string"},
                "description": {"type": "string"},
                "filters": {"type": "object"},
                "sort_by": {"type": "string"},
                "sort_order": {"type": "string"},
                "view_mode": {"type": "string", "enum": list(VALID_VIEW_MODES)},
                "group_by": {"type": ["string", "null"]},
                "actor": {"type": "string"},
            },
            "required": ["view"],
        },
    },
    {
        "name": "itrack_list_milestones",
        "description": "List milestone progress rollups across issues and checklists.",
        "inputSchema": {
            "type": "object",
            "properties": {"include_archived": {"type": "boolean", "default": False}},
        },
    },
    {
        "name": "itrack_git_sync",
        "description": "Scan local git commit history for Refs/Fixes/Closes #N references and link matching commits.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string"},
                "since": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 1000, "default": 100},
                "actor": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_stats",
        "description": "Compute workspace pulse, lead/cycle/blocked time metrics, milestones, and actor throughput.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "milestone": {"type": "string"},
                "include_archived": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "itrack_resume",
        "description": "Scan all active/interrupted issues (in_progress, on_hold, blocked, in_review, plus open issues with [SYNC-POINT]) and return their latest [SYNC-POINT] resume handoff comments.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "include_closed": {"type": "boolean", "default": False},
                "include_archived": {"type": "boolean", "default": False},
                "statuses": {"type": "array", "items": {"type": "string"}},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 50},
            },
        },
    },
    {
        "name": "itrack_onboard_status",
        "description": "Inspect Bootstrap vs. Continuation Mode readiness and checked-in host-repo instruction files (AGENTS.md, CLAUDE.md, .github/copilot-instructions.md, GEMINI.md).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string"},
                "files": {"type": "array", "items": {"type": "string"}},
            },
        },
    },
    {
        "name": "itrack_onboard_install",
        "description": "Install or refresh the non-destructive fenced Continuation Mode instructions in host-repo instruction files (AGENTS.md, CLAUDE.md, .github/copilot-instructions.md, GEMINI.md).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string"},
                "files": {"type": "array", "items": {"type": "string"}},
                "force": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "itrack_onboard_remove",
        "description": "Remove only the fenced Continuation Mode instructions from host-repo instruction files while preserving user content.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string"},
                "files": {"type": "array", "items": {"type": "string"}},
            },
        },
    },
    {
        "name": "itrack_get_asset_meta",
        "description": "Return metadata, local_path, and file_url for an uploaded image/file asset.",
        "inputSchema": {
            "type": "object",
            "required": ["asset_id"],
            "properties": {
                "asset_id": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_tui_snapshot",
        "description": "Render a non-interactive snapshot of any iTrack Terminal TUI view (resume|issues|board|detail|comments|ops|search|inbox) plus keybindings.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "view": {"type": "string", "enum": list(VALID_TUI_VIEWS), "default": "resume"},
                "issue_number": {"type": ["integer", "string"]},
                "width": {"type": "integer", "default": 120},
                "height": {"type": "integer", "default": 36},
                "repo_path": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_repo_issue",
        "description": "Get or idempotently ensure the ever-open singleton 'repo' issue (Repo Captain's Log).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ensure": {"type": "boolean", "default": False},
                "summary": {"type": "string"},
                "description": {"type": "string"},
                "actor": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_compact_context",
        "description": "Pack a token-budgeted, HTML-free compact LLM digest of an issue (headers, scopes, unchecked checklists, blockers, latest verification, [SYNC-POINT], tagged decisions/caveats).",
        "inputSchema": {
            "type": "object",
            "required": ["issue_number"],
            "properties": {
                "issue_number": {"type": ["integer", "string"]},
                "max_tokens": {"type": "integer", "default": 1500},
            },
        },
    },
    {
        "name": "itrack_find_similar_issues",
        "description": "Find potential duplicate or closely related issues via SQLite FTS5 BM25 + token overlap.",
        "inputSchema": {
            "type": "object",
            "required": ["query"],
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer", "default": 5},
                "include_closed": {"type": "boolean", "default": True},
                "exclude_number": {"type": ["integer", "string"]},
            },
        },
    },
    {
        "name": "itrack_heartbeat_issue",
        "description": "Renew the timed claim lease heartbeat on an in_progress issue.",
        "inputSchema": {
            "type": "object",
            "required": ["issue_number"],
            "properties": {
                "issue_number": {"type": ["integer", "string"]},
                "ttl": {"type": "string", "default": "30m"},
                "actor": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_reap_stale_claims",
        "description": "Detect or release expired timed claim leases across the workspace.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "reset_status": {"type": "string", "default": "open"},
                "dry_run": {"type": "boolean", "default": False},
                "actor": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_set_file_scopes",
        "description": "Set/add/remove/check declared file ownership globs on an issue and return any overlaps with active in_progress issues.",
        "inputSchema": {
            "type": "object",
            "required": ["issue_number"],
            "properties": {
                "issue_number": {"type": ["integer", "string"]},
                "file_scopes": {"type": "array", "items": {"type": "string"}},
                "mode": {"type": "string", "enum": ["set", "add", "remove", "check"], "default": "set"},
                "actor": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_review_issue",
        "description": "Request human review, approve, or request changes on an issue's Review Gate.",
        "inputSchema": {
            "type": "object",
            "required": ["issue_number", "action"],
            "properties": {
                "issue_number": {"type": ["integer", "string"]},
                "action": {"type": "string", "enum": ["request", "approve", "changes_requested"]},
                "note": {"type": "string", "default": ""},
                "keep_status": {"type": "boolean", "default": False},
                "move_to_in_progress": {"type": "boolean", "default": False},
                "actor": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_record_verification",
        "description": "Record a structured proof-of-work verification run (command, exit code, pass/fail counts, duration, SHA, excerpt) on an issue.",
        "inputSchema": {
            "type": "object",
            "required": ["issue_number", "command", "exit_code"],
            "properties": {
                "issue_number": {"type": ["integer", "string"]},
                "command": {"type": "string"},
                "exit_code": {"type": "integer"},
                "passed_count": {"type": "integer"},
                "failed_count": {"type": "integer"},
                "duration_ms": {"type": "integer"},
                "commit_sha": {"type": "string"},
                "excerpt": {"type": "string"},
                "actor": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_doctor",
        "description": "Audit workspace SQLite integrity, WAL, .gitignore, ledger.jsonl, assets, stale claims, onboarding fences, and Git hooks (optionally auto-fixing safe items).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string"},
                "fix": {"type": "boolean", "default": False},
                "actor": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_generate_changelog",
        "description": "Generate grouped Markdown & structured JSON release changelog from iTrack issues and linked commits.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "since": {"type": "string"},
                "until": {"type": "string"},
                "milestone": {"type": "string"},
                "release_tag": {"type": "string"},
                "title": {"type": "string"},
                "include_open": {"type": "boolean", "default": False},
                "repo_path": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_templates",
        "description": "List, seed built-ins, create, or delete reusable project issue templates.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "seed", "create", "delete"], "default": "list"},
                "name": {"type": "string"},
                "description": {"type": "string"},
                "issue_type": {"type": "string"},
                "priority": {"type": "string"},
                "labels": {"type": "array", "items": {"type": "string"}},
                "checklist": {"type": "array", "items": {"type": "string"}},
                "body_template": {"type": "string"},
                "actor": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_ledger_and_merge_driver",
        "description": "Inspect/sync/rebuild the deterministic JSONL ledger (`ledger.jsonl`) or inspect/install the zero-conflict Git merge driver.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["status", "sync", "rebuild", "merge_driver_status", "merge_driver_install"], "default": "status"},
                "repo_path": {"type": "string"},
                "actor": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_gc",
        "description": "Run content-addressed SHA-256 asset deduplication, orphan pruning, disk-budget reporting, and SQLite VACUUM.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "dry_run": {"type": "boolean", "default": True},
                "dedupe": {"type": "boolean", "default": True},
                "prune_orphans": {"type": "boolean", "default": True},
                "vacuum": {"type": "boolean", "default": True},
                "budget_mb": {"type": "number"},
                "actor": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_upgrade",
        "description": "Check latest ddastoor/itrack release or apply a verified local/remote drop-in upgrade without touching itrack-issues/.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["check", "apply"], "default": "check"},
                "repo": {"type": "string", "default": "ddastoor/itrack"},
                "zip_path": {"type": "string"},
                "expected_sha256": {"type": "string"},
                "target_dir": {"type": "string"},
                "repo_path": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_remote_sync",
        "description": "Inspect, link, pull, or push optional GitHub/GitLab remote issue mirrors.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["status", "link", "pull", "push"], "default": "status"},
                "provider": {"type": "string", "enum": ["github", "gitlab"]},
                "repo": {"type": "string"},
                "issue_number": {"type": ["integer", "string"]},
                "remote_issue_number": {"type": ["integer", "string"]},
                "dry_run": {"type": "boolean", "default": False},
                "actor": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_search",
        "description": "Unified full-workspace search across issues, comments, checklists, labels, file scopes, linked commits, verifications, reviews, attachments & repo log with GitHub/Linear DSL, BM25 ranking, snippets, grouped/hits modes, regex, fuzzy + did-you-mean, facets, compact token packing, and explain.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "default": ""},
                "mode": {"type": "string", "enum": ["grouped", "hits"], "default": "grouped"},
                "entities": {"type": "array", "items": {"type": "string"}},
                "in_fields": {"type": "array", "items": {"type": "string"}},
                "regex": {"type": "boolean", "default": False},
                "fuzzy": {"type": "boolean", "default": False},
                "facets": {"type": "boolean", "default": True},
                "explain": {"type": "boolean", "default": False},
                "compact": {"type": "boolean", "default": False},
                "max_tokens": {"type": "integer", "default": 1500},
                "sort": {"type": "string", "default": "relevance"},
                "sort_order": {"type": "string", "enum": ["asc", "desc"]},
                "page": {"type": "integer", "minimum": 1, "default": 1},
                "per_page": {"type": "integer", "minimum": 1, "maximum": 500, "default": 20},
                "include_archived": {"type": "boolean", "default": False},
                "record_history": {"type": "boolean", "default": True},
                "actor": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_search_history",
        "description": "Inspect or clear workspace-local search history, or return the structured search DSL syntax guide.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "clear", "help"], "default": "list"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
            },
        },
    },
    {
        "name": "itrack_inbox",
        "description": "Fetch the prioritized 'Needs My Attention' inbox feed: pending reviews, failed verifications, stale claims, @mentions, and blocked issues.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "actor": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50},
            },
        },
    },
    {
        "name": "itrack_secrets_scan",
        "description": "Audit the workspace (issues, comments, checklists, verifications, reviews, text attachments) for high-confidence leaked secrets/credentials, or run the pre-commit WAL+ledger+secrets check.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "pre_commit_check": {"type": "boolean", "default": False},
                "repo_path": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_backups",
        "description": "List, create, restore, or prune rolling local SQLite online backups in gitignored itrack-issues/.backups/.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "create", "restore", "prune"], "default": "list"},
                "reason": {"type": "string", "default": "manual"},
                "backup_id": {"type": "string", "default": "latest"},
                "keep": {"type": "integer", "default": 15},
                "actor": {"type": "string"},
            },
        },
    },
    {
        "name": "itrack_hooks",
        "description": "Manage security-first gitignored machine-local event hooks & notifications (itrack-issues/local-hooks.json).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "add", "remove", "test"], "default": "list"},
                "name": {"type": "string"},
                "ref": {"type": "string"},
                "events": {"type": "array", "items": {"type": "string"}},
                "hook_action": {"type": "string", "enum": ["desktop_notify", "log_file", "command"]},
                "target": {"type": "string"},
                "dry_run": {"type": "boolean", "default": False},
            },
        },
    },
]


def get_mcp_tools_manifest() -> dict[str, Any]:
    """Return structured MCP tool manifest for CLI, REST API, and Web UI."""
    return {
        "protocol": "mcp-jsonrpc-2.0",
        "protocol_version": MCP_PROTOCOL_VERSION,
        "command": "itrack.py mcp",
        "tools": MCP_TOOLS_CATALOG,
        "total": len(MCP_TOOLS_CATALOG),
    }


def build_mcp_client_configs(itrack_rel_path: str = "itrack/itrack.py") -> dict[str, Any]:
    """Return ready-to-drop MCP client config snippets for Claude Code, Codex, Cursor & VS Code Copilot."""
    script_ref = (itrack_rel_path or "itrack/itrack.py").strip() or "itrack/itrack.py"
    mcp_json = {
        "mcpServers": {
            "itrack": {
                "command": "python3",
                "args": [script_ref, "mcp"],
            }
        }
    }
    vscode_mcp_json = {
        "servers": {
            "itrack": {
                "type": "stdio",
                "command": "python3",
                "args": [script_ref, "mcp"],
            }
        }
    }
    return {
        "ok": True,
        "version": VERSION,
        "protocol_version": MCP_PROTOCOL_VERSION,
        "script_path": script_ref,
        "itrack_rel_path": script_ref,
        "mcp_json": mcp_json,
        "mcp_json_text": json.dumps(mcp_json, indent=2),
        "vscode_mcp_json": vscode_mcp_json,
        "vscode_mcp_json_text": json.dumps(vscode_mcp_json, indent=2),
        "claude_cli_command": f"claude mcp add itrack -- python3 {script_ref} mcp",
        "codex_cli_command": f"codex mcp add itrack -- python3 {script_ref} mcp",
    }


def _dispatch_tool(store: IssueStore, name: str, args: dict[str, Any]) -> Any:
    if name == "itrack_list_issues":
        return store.list_issues(
            page=args.get("page", 1),
            per_page=args.get("per_page", 20),
            status=args.get("status"),
            priority=args.get("priority"),
            issue_type=args.get("issue_type"),
            labels=args.get("labels"),
            assignee=args.get("assignee"),
            milestone=args.get("milestone"),
            search=args.get("search"),
            ready_only=bool(args.get("ready_only", False)),
            parent_number=args.get("parent_number"),
            include_archived=bool(args.get("include_archived", False)),
        )
    if name == "itrack_ready_issues":
        return store.list_ready_issues(
            page=args.get("page", 1),
            per_page=args.get("per_page", 20),
            issue_type=args.get("issue_type"),
            priority=args.get("priority"),
            labels=args.get("labels"),
            milestone=args.get("milestone"),
            search=args.get("search"),
        )
    if name == "itrack_get_issue":
        return store.get_issue(args["issue_number"])
    if name == "itrack_get_context":
        return store.get_issue_context(args["issue_number"])
    if name == "itrack_create_issue":
        return store.create_issue(
            summary=args["summary"],
            description=args["description"],
            status=args.get("status", "open"),
            priority=args.get("priority", "medium"),
            issue_type=args.get("issue_type", "task"),
            labels=args.get("labels"),
            assignee=args.get("assignee"),
            reporter=args.get("reporter"),
            milestone=args.get("milestone"),
            due_date=args.get("due_date"),
            parent_number=args.get("parent_number"),
            checklist=args.get("checklist"),
            allow_secrets=bool(args.get("allow_secrets", False)),
            redact_secrets=bool(args.get("redact_secrets", False)),
            actor=args.get("actor"),
        )
    if name == "itrack_update_issue":
        kwargs: dict[str, Any] = {
            "summary": args.get("summary"),
            "description": args.get("description"),
            "status": args.get("status"),
            "priority": args.get("priority"),
            "issue_type": args.get("issue_type"),
            "expected_updated_at": args.get("expected_updated_at"),
            "allow_secrets": bool(args.get("allow_secrets", False)),
            "redact_secrets": bool(args.get("redact_secrets", False)),
            "actor": args.get("actor"),
        }
        if "assignee" in args:
            kwargs["assignee"] = args["assignee"]
        if "milestone" in args:
            kwargs["milestone"] = args["milestone"]
        if "due_date" in args:
            kwargs["due_date"] = args["due_date"]
        if "parent_number" in args:
            kwargs["parent_number"] = args["parent_number"]
        if "set_labels" in args:
            kwargs["set_labels"] = args["set_labels"]
        if "add_labels" in args:
            kwargs["add_labels"] = args["add_labels"]
        if "remove_labels" in args:
            kwargs["remove_labels"] = args["remove_labels"]
        return store.update_issue(args["issue_number"], **kwargs)
    if name == "itrack_claim_issue":
        return store.claim_issue(
            args["issue_number"],
            actor=args.get("actor"),
            force=bool(args.get("force", False)),
        )
    if name == "itrack_claim_next":
        return store.claim_next_issue(
            actor=args.get("actor"),
            issue_type=args.get("issue_type"),
            priority=args.get("priority"),
            labels=args.get("labels"),
            milestone=args.get("milestone"),
        )
    if name == "itrack_list_comments":
        return store.list_comments_paginated(
            issue_number=args.get("issue_number"),
            page=args.get("page", 1),
            per_page=args.get("per_page", 10),
            author=args.get("author"),
            search=args.get("search"),
            tags=args.get("tags"),
            sort_order=args.get("sort_order"),
            include_archived=bool(args.get("include_archived", False)),
        )
    if name == "itrack_get_comment":
        return store.get_comment_by_id(args["comment_id"])
    if name == "itrack_git_head":
        return inspect_git_head(repo_path=args.get("repo_path"))
    if name == "itrack_add_comment":
        target_status = (
            validate_enum(args["status"], VALID_STATUSES, "status")
            if args.get("status") is not None
            else None
        )
        issue_obj = store.get_issue(args["issue_number"])
        if (
            target_status is not None
            and issue_obj.get("issue_type") == SINGLETON_REPO_TYPE
            and target_status not in ("open", "in_progress")
        ):
            raise ValidationError(
                f"Issue #{issue_obj['number']} is the ever-open singleton 'repo' ticket and cannot be transitioned to '{target_status}'.",
                code="repo_issue_protected",
            )
        trace_kw = resolve_comment_traceability_with_git(
            commit_sha=args.get("commit_sha"),
            git_branch=args.get("git_branch"),
            release_tag=args.get("release_tag"),
            release_status=args.get("release_status"),
            commit_url=args.get("commit_url"),
            release_url=args.get("release_url"),
            auto_git=bool(args.get("auto_git", False)),
            repo_path=args.get("repo_path"),
        )
        cmt = store.add_comment(
            args["issue_number"],
            args["body"],
            author=args.get("author"),
            tags=args.get("tags"),
            allow_secrets=bool(args.get("allow_secrets", False)),
            redact_secrets=bool(args.get("redact_secrets", False)),
            **trace_kw,
        )
        if target_status is not None:
            store.update_issue(args["issue_number"], status=target_status, actor=args.get("author"))
        return cmt
    if name == "itrack_sync_comment":
        target_status = (
            validate_enum(args["status"], VALID_STATUSES, "status")
            if args.get("status") is not None
            else None
        )
        issue_obj = store.get_issue(args["issue_number"])
        if (
            target_status is not None
            and issue_obj.get("issue_type") == SINGLETON_REPO_TYPE
            and target_status not in ("open", "in_progress")
        ):
            raise ValidationError(
                f"Issue #{issue_obj['number']} is the ever-open singleton 'repo' ticket and cannot be transitioned to '{target_status}'.",
                code="repo_issue_protected",
            )
        auto_git_flag = bool(args.get("auto_git", False))
        replace_latest_flag = bool(args.get("replace_latest", False))
        is_update_target = args.get("comment_id") is not None or replace_latest_flag
        trace_keys = ("commit_sha", "git_branch", "release_tag", "release_status", "commit_url", "release_url")
        if is_update_target and not auto_git_flag:
            provided = {k: args[k] for k in trace_keys if k in args}
            if provided:
                resolved_trace = resolve_comment_traceability_with_git(
                    commit_sha=args.get("commit_sha"),
                    git_branch=args.get("git_branch"),
                    release_tag=args.get("release_tag"),
                    release_status=args.get("release_status"),
                    commit_url=args.get("commit_url"),
                    release_url=args.get("release_url"),
                    auto_git=False,
                    repo_path=args.get("repo_path"),
                )
                sync_trace_kw: dict[str, Any] = {
                    k: (resolved_trace[k] if k in provided or (k in ("commit_url", "release_url") and resolved_trace.get(k)) else _STORE_UNSET)
                    for k in trace_keys
                }
            else:
                sync_trace_kw = {k: _STORE_UNSET for k in trace_keys}
        else:
            sync_trace_kw = resolve_comment_traceability_with_git(
                commit_sha=args.get("commit_sha"),
                git_branch=args.get("git_branch"),
                release_tag=args.get("release_tag"),
                release_status=args.get("release_status"),
                commit_url=args.get("commit_url"),
                release_url=args.get("release_url"),
                auto_git=auto_git_flag,
                repo_path=args.get("repo_path"),
            )
        cmt = store.sync_comment(
            args["issue_number"],
            args.get("body"),
            comment_id=args.get("comment_id"),
            replace_latest=replace_latest_flag,
            author=args.get("author"),
            tags=args.get("tags"),
            allow_secrets=bool(args.get("allow_secrets", False)),
            redact_secrets=bool(args.get("redact_secrets", False)),
            **sync_trace_kw,
        )
        if target_status is not None:
            store.update_issue(args["issue_number"], status=target_status, actor=args.get("author"))
        return cmt
    if name == "itrack_checklist_add":
        return store.add_checklist_item(
            args["issue_number"],
            args["title"],
            completed=bool(args.get("completed", False)),
            actor=args.get("actor"),
        )
    if name == "itrack_checklist_toggle":
        return store.toggle_checklist_item(
            args["issue_number"],
            args["item_id"],
            actor=args.get("actor"),
        )
    if name == "itrack_link_issues":
        return store.add_relationship(
            args["issue_number"],
            args["relation_type"],
            args["target_number"],
            actor=args.get("actor"),
        )
    if name == "itrack_get_graph":
        return store.get_dependency_graph(args["issue_number"])
    if name == "itrack_board":
        return store.get_board_data(
            group_by=args.get("group_by"),
            ready_only=bool(args.get("ready_only", False)),
            milestone=args.get("milestone"),
        )
    if name == "itrack_list_views":
        return {"views": store.list_saved_views()}
    if name == "itrack_run_view":
        return store.run_saved_view(
            args["view"],
            page=args.get("page", 1),
            per_page=args.get("per_page", 20),
        )
    if name == "itrack_update_view":
        gb_arg: Any = args.get("group_by", ...)
        return store.update_saved_view(
            args["view"],
            name=args.get("name"),
            description=args.get("description"),
            filters=args.get("filters"),
            sort_by=args.get("sort_by"),
            sort_order=args.get("sort_order"),
            view_mode=args.get("view_mode"),
            group_by=gb_arg,
            actor=args.get("actor"),
        )
    if name == "itrack_list_milestones":
        return {"milestones": store.list_milestones(include_archived=bool(args.get("include_archived", False)))}
    if name == "itrack_git_sync":
        return sync_repo_commits(
            store,
            repo_path=args.get("repo_path"),
            since=args.get("since"),
            limit=args.get("limit", 100),
            actor=args.get("actor"),
        )
    if name == "itrack_stats":
        return compute_workspace_stats(
            store,
            milestone=args.get("milestone"),
            include_archived=bool(args.get("include_archived", False)),
        )
    if name == "itrack_resume":
        return store.get_resume_briefing(
            include_closed=bool(args.get("include_closed", False)),
            include_archived=bool(args.get("include_archived", False)),
            statuses=args.get("statuses"),
            limit=int(args.get("limit", 50)),
        )
    if name == "itrack_onboard_status":
        return inspect_repo_onboarding(
            repo_path=args.get("repo_path"),
            data_dir=store.data_dir,
            files=args.get("files"),
        )
    if name == "itrack_onboard_install":
        return install_repo_onboarding(
            repo_path=args.get("repo_path"),
            data_dir=store.data_dir,
            files=args.get("files"),
            force=bool(args.get("force", False)),
        )
    if name == "itrack_onboard_remove":
        return remove_repo_onboarding(
            repo_path=args.get("repo_path"),
            data_dir=store.data_dir,
            files=args.get("files"),
        )
    if name == "itrack_get_asset_meta":
        _fp, meta = store.get_asset(args["asset_id"])
        return {"ok": True, **meta}
    if name == "itrack_tui_snapshot":
        return render_tui_snapshot(
            store,
            view=str(args.get("view") or "resume"),
            issue_number=args.get("issue_number"),
            width=int(args.get("width", 120)),
            height=int(args.get("height", 36)),
            repo_path=args.get("repo_path"),
        )
    if name == "itrack_repo_issue":
        if bool(args.get("ensure", False)):
            return store.ensure_repo_issue(
                summary=args.get("summary"),
                description=args.get("description"),
                actor=args.get("actor"),
            )
        repo_iss = store.get_repo_issue()
        return {"ok": True, "exists": repo_iss is not None, "issue": repo_iss}
    if name == "itrack_compact_context":
        return pack_compact_issue_context(
            store,
            args["issue_number"],
            max_tokens=int(args.get("max_tokens", 1500)),
        )
    if name == "itrack_find_similar_issues":
        return find_similar_issues(
            store,
            str(args["query"]),
            limit=int(args.get("limit", 5)),
            include_closed=bool(args.get("include_closed", True)),
            exclude_number=args.get("exclude_number"),
        )
    if name == "itrack_heartbeat_issue":
        return store.heartbeat_issue(
            args["issue_number"],
            actor=args.get("actor"),
            ttl=args.get("ttl", "30m"),
        )
    if name == "itrack_reap_stale_claims":
        return store.reap_stale_claims(
            reset_status=str(args.get("reset_status") or "open"),
            dry_run=bool(args.get("dry_run", False)),
            actor=args.get("actor"),
        )
    if name == "itrack_set_file_scopes":
        mode = str(args.get("mode") or args.get("action") or "set").strip().lower()
        if mode == "check":
            return store.check_scope_conflicts(
                args.get("issue_number"),
                scopes=args.get("file_scopes"),
            )
        return store.set_issue_scopes(
            args["issue_number"],
            args.get("file_scopes") or [],
            mode=mode,
            actor=args.get("actor"),
        )
    if name == "itrack_review_issue":
        act = str(args.get("action") or "").strip().lower()
        note = str(args.get("note") or "")
        if act == "request":
            return store.request_review(
                args["issue_number"],
                actor=args.get("actor"),
                note=note,
                keep_status=bool(args.get("keep_status", False)),
            )
        if act == "approve":
            return store.approve_review(args["issue_number"], actor=args.get("actor"), note=note)
        if act == "changes_requested":
            return store.request_changes(
                args["issue_number"],
                actor=args.get("actor"),
                note=note,
                move_to_in_progress=bool(args.get("move_to_in_progress", False)),
            )
        raise ValidationError("action must be request, approve, or changes_requested.")
    if name == "itrack_record_verification":
        return store.record_verification(
            args["issue_number"],
            command=str(args["command"]),
            exit_code=int(args["exit_code"]),
            passed_count=args.get("passed_count"),
            failed_count=args.get("failed_count"),
            duration_ms=args.get("duration_ms"),
            commit_sha=args.get("commit_sha"),
            excerpt=str(args.get("excerpt") or ""),
            actor=args.get("actor"),
        )
    if name == "itrack_doctor":
        return run_workspace_doctor(
            store,
            repo_path=args.get("repo_path"),
            fix=bool(args.get("fix", False)),
            actor=args.get("actor"),
        )
    if name == "itrack_generate_changelog":
        return generate_changelog(
            store,
            since=args.get("since"),
            until=args.get("until"),
            milestone=args.get("milestone"),
            release_tag=args.get("release_tag"),
            title=args.get("title"),
            include_open=bool(args.get("include_open", False)),
            repo_path=args.get("repo_path"),
        )
    if name == "itrack_templates":
        act = str(args.get("action") or "list").strip().lower()
        if act == "seed":
            return store.seed_builtin_templates(actor=args.get("actor"))
        if act == "create":
            return store.create_template(
                str(args.get("name") or ""),
                description=str(args.get("description") or ""),
                issue_type=str(args.get("issue_type") or "task"),
                priority=str(args.get("priority") or "medium"),
                labels=args.get("labels"),
                body_template=str(args.get("body_template") or ""),
                checklist=args.get("checklist"),
                actor=args.get("actor"),
            )
        if act == "delete":
            return store.delete_template(str(args.get("name") or ""), actor=args.get("actor"))
        items = store.list_templates()
        return {"ok": True, "count": len(items), "templates": items}
    if name == "itrack_ledger_and_merge_driver":
        act = str(args.get("action") or "status").strip().lower()
        if act == "sync":
            return sync_ledger(store, actor=args.get("actor"))
        if act == "rebuild":
            return rebuild_from_ledger(store)
        if act == "merge_driver_status":
            return get_merge_driver_status(repo_path=args.get("repo_path"))
        if act == "merge_driver_install":
            return install_merge_driver(repo_path=args.get("repo_path"))
        return get_ledger_status(store)
    if name == "itrack_gc":
        return run_workspace_gc(
            store,
            dedupe=bool(args.get("dedupe", True)),
            prune_orphans=bool(args.get("prune_orphans", True)),
            vacuum=bool(args.get("vacuum", True)),
            dry_run=bool(args.get("dry_run", True)),
            budget_mb=args.get("budget_mb"),
            actor=args.get("actor"),
        )
    if name == "itrack_upgrade":
        act = str(args.get("action") or "check").strip().lower()
        if act == "apply":
            return apply_upgrade(
                target_dir=args.get("target_dir"),
                data_dir=store.data_dir,
                repo=str(args.get("repo") or "ddastoor/itrack"),
                zip_path=args.get("zip_path"),
                expected_sha256=args.get("expected_sha256"),
                repo_path=args.get("repo_path"),
            )
        return check_for_upgrade(repo=str(args.get("repo") or "ddastoor/itrack"))
    if name == "itrack_remote_sync":
        act = str(args.get("action") or "status").strip().lower()
        if act == "link":
            return store.set_remote_link(
                args["issue_number"],
                provider=str(args["provider"]),
                repo=str(args["repo"]),
                remote_issue_number=args["remote_issue_number"],
                actor=args.get("actor"),
            )
        if act == "pull":
            return pull_remote_issues(
                store,
                provider=str(args["provider"]),
                repo=str(args["repo"]),
                dry_run=bool(args.get("dry_run", False)),
                actor=args.get("actor"),
            )
        if act == "push":
            return push_remote_issue(
                store,
                args["issue_number"],
                provider=str(args["provider"]),
                repo=str(args["repo"]),
                dry_run=bool(args.get("dry_run", False)),
                actor=args.get("actor"),
            )
        return get_remote_status(store, provider=args.get("provider"), repo=args.get("repo"))
    if name == "itrack_search":
        return execute_unified_search(
            store,
            str(args.get("query") or ""),
            mode=str(args.get("mode") or "grouped"),
            entities=args.get("entities"),
            in_fields=args.get("in_fields"),
            regex=bool(args.get("regex", False)),
            fuzzy=bool(args.get("fuzzy", False)),
            facets=bool(args.get("facets", True)),
            explain=bool(args.get("explain", False)),
            compact=bool(args.get("compact", False)),
            max_tokens=int(args.get("max_tokens", 1500)),
            sort=args.get("sort"),
            sort_order=args.get("sort_order"),
            page=int(args.get("page", 1)),
            per_page=int(args.get("per_page", 20)),
            include_archived=bool(args.get("include_archived", False)),
            record_history=bool(args.get("record_history", True)),
            actor=args.get("actor"),
        )
    if name == "itrack_search_history":
        act = str(args.get("action") or "list").strip().lower()
        if act == "clear":
            return store.clear_search_history()
        if act == "help":
            return {"ok": True, **SEARCH_SYNTAX_GUIDE}
        items = store.list_search_history(limit=int(args.get("limit", 20)))
        return {"ok": True, "total": len(items), "items": items}
    if name == "itrack_inbox":
        return store.get_inbox_feed(actor=args.get("actor"), limit=int(args.get("limit", 50)))
    if name == "itrack_secrets_scan":
        if bool(args.get("pre_commit_check", False)):
            return run_pre_commit_check(store, repo_path=args.get("repo_path"), stage_ledger=False)
        return scan_workspace_for_secrets(store)
    if name == "itrack_backups":
        act = str(args.get("action") or "list").strip().lower()
        if act == "create":
            return create_backup(store, reason=str(args.get("reason") or "manual"), keep=int(args.get("keep", 15)), actor=args.get("actor"))
        if act == "restore":
            return restore_backup(store, str(args.get("backup_id") or "latest"), actor=args.get("actor"))
        if act == "prune":
            return prune_backups(store, keep=int(args.get("keep", 15)))
        return list_backups(store)
    if name == "itrack_hooks":
        act = str(args.get("action") or "list").strip().lower()
        if act == "add":
            return add_local_hook(
                store.data_dir,
                name=str(args.get("name") or ""),
                events=args.get("events") or [],
                action=str(args.get("hook_action") or ""),
                target=str(args.get("target") or ""),
            )
        if act == "remove":
            return remove_local_hook(store.data_dir, str(args.get("ref") or args.get("name") or ""))
        if act == "test":
            return test_local_hook(store.data_dir, str(args.get("ref") or args.get("name") or ""), dry_run=bool(args.get("dry_run", False)))
        return list_local_hooks(store.data_dir)
    raise ValidationError(f"Unknown MCP tool '{name}'.", code="unknown_tool")


def _read_next_message(in_stream: BinaryIO) -> tuple[str, str] | None:
    """Read either a Content-Length framed JSON message or a newline-delimited JSON line.

    Returns `(framing, raw_json_text)` where framing is `'content-length'` or `'ndjson'`, or `None` on EOF.
    """
    while True:
        raw_line = in_stream.readline()
        if not raw_line:
            return None
        line_str = raw_line.decode("utf-8", errors="replace").strip()
        if not line_str:
            continue
        if line_str.startswith("{") or line_str.startswith("["):
            return ("ndjson", line_str)
        if ":" in line_str:
            hdr_name, hdr_val = line_str.split(":", 1)
            hdr_key = hdr_name.strip().lower()
            if hdr_key and all(ch.isalnum() or ch in ("-", "_") for ch in hdr_key):
                headers: dict[str, str] = {hdr_key: hdr_val.strip()}
                while True:
                    hdr_line = in_stream.readline()
                    if not hdr_line or hdr_line in (b"\r\n", b"\n"):
                        break
                    hline = hdr_line.decode("utf-8", errors="replace").strip()
                    if not hline:
                        break
                    if ":" in hline:
                        hk, hv = hline.split(":", 1)
                        headers[hk.strip().lower()] = hv.strip()
                cl_raw = headers.get("content-length")
                if cl_raw is None:
                    return ("content-length", "{invalid_header")
                try:
                    content_len = int(cl_raw)
                except ValueError:
                    return ("content-length", "{invalid_header")
                if content_len < 0:
                    return ("content-length", "{invalid_header")
                chunks: list[bytes] = []
                remaining = content_len
                while remaining > 0:
                    part = in_stream.read(remaining)
                    if not part:
                        break
                    chunks.append(part)
                    remaining -= len(part)
                payload = b"".join(chunks)
                return ("content-length", payload.decode("utf-8", errors="replace"))
        return ("ndjson", line_str)


def _write_message(out_stream: BinaryIO, payload: dict[str, Any], framing: str) -> None:
    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if framing == "content-length":
        header = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii")
        out_stream.write(header + encoded)
    else:
        out_stream.write(encoded + b"\n")
    out_stream.flush()


def _handle_jsonrpc_request(store: IssueStore, req: dict[str, Any]) -> dict[str, Any] | None:
    req_id = req.get("id")
    method = req.get("method")
    params = req.get("params")
    if not isinstance(method, str):
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32600, "message": "Invalid Request: missing method."},
        }

    # Notifications (no id) do not receive responses
    if req_id is None and method.startswith("notifications/"):
        return None
    if method == "notifications/initialized":
        return None

    if method == "initialize":
        result = {
            "protocolVersion": MCP_PROTOCOL_VERSION,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "itrack-mcp", "version": VERSION},
        }
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS_CATALOG}}

    if method == "tools/call":
        if not isinstance(params, dict) or not isinstance(params.get("name"), str):
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": "Invalid params: expected {name, arguments}."},
            }
        tool_name = params["name"]
        tool_args = params.get("arguments") or {}
        if not isinstance(tool_args, dict):
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": "Invalid params: 'arguments' must be an object."},
            }
        try:
            data = _dispatch_tool(store, tool_name, tool_args)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(data, indent=2)}],
                    "isError": False,
                },
            }
        except (ITrackError, KeyError, TypeError, ValueError) as exc:
            msg = exc.message if isinstance(exc, ITrackError) else f"Tool execution error: {exc}"
            code = exc.code if isinstance(exc, ITrackError) else "tool_error"
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps({"ok": False, "error": code, "message": msg}, indent=2),
                        }
                    ],
                    "isError": True,
                },
            }

    if req_id is None:
        return None
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


class _TextToBinaryIn:
    def __init__(self, txt: io.TextIOBase | TextIO) -> None:
        self._txt = txt
        self._buf = bytearray()

    def readline(self) -> bytes:
        nl_idx = self._buf.find(b"\n")
        if nl_idx != -1:
            out = bytes(self._buf[: nl_idx + 1])
            del self._buf[: nl_idx + 1]
            return out
        prefix = bytes(self._buf)
        self._buf.clear()
        line = self._txt.readline()
        raw = line.encode("utf-8") if isinstance(line, str) else line
        return prefix + raw

    def read(self, n: int = -1) -> bytes:
        if n < 0:
            prefix = bytes(self._buf)
            self._buf.clear()
            data = self._txt.read()
            raw = data.encode("utf-8") if isinstance(data, str) else data
            return prefix + raw
        if n == 0:
            return b""
        while len(self._buf) < n:
            # Each UTF-8 codepoint is at most 4 bytes, so reading max(1, remaining // 4)
            # characters never over-reads past the frame boundary when remaining >= 4.
            step = max(1, (n - len(self._buf)) // 4)
            chunk = self._txt.read(step)
            if not chunk:
                break
            self._buf.extend(chunk.encode("utf-8") if isinstance(chunk, str) else chunk)
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out


class _TextToBinaryOut:
    def __init__(self, txt: io.TextIOBase | TextIO) -> None:
        self._txt = txt

    def write(self, data: bytes) -> int:
        return self._txt.write(data.decode("utf-8"))

    def flush(self) -> None:
        self._txt.flush()


def run_mcp_stdio_server(
    store: IssueStore,
    *,
    stdin: BinaryIO | TextIO | None = None,
    stdout: BinaryIO | TextIO | None = None,
) -> int:
    """Run JSON-RPC 2.0 MCP server on stdio until EOF, reserving stdout strictly for frames."""
    raw_in: Any = stdin if stdin is not None else getattr(sys.stdin, "buffer", sys.stdin)
    raw_out: Any = stdout if stdout is not None else getattr(sys.stdout, "buffer", sys.stdout)

    if isinstance(raw_in, io.TextIOBase):
        in_bin: Any = getattr(raw_in, "buffer", None) or _TextToBinaryIn(raw_in)
    else:
        in_bin = raw_in

    if isinstance(raw_out, io.TextIOBase):
        out_bin: Any = getattr(raw_out, "buffer", None) or _TextToBinaryOut(raw_out)
    else:
        out_bin = raw_out

    while True:
        msg = _read_next_message(in_bin)
        if msg is None:
            return 0
        framing, raw_text = msg
        try:
            parsed = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            _write_message(
                out_bin,
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}},
                framing,
            )
            continue

        if not isinstance(parsed, dict):
            _write_message(
                out_bin,
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request."}},
                framing,
            )
            continue

        resp = _handle_jsonrpc_request(store, parsed)
        if resp is not None:
            _write_message(out_bin, resp, framing)
