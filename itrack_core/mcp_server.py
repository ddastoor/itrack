"""Zero-dependency JSON-RPC 2.0 stdio MCP server exposing IssueStore capabilities."""

from __future__ import annotations

import io
import json
import sys
from typing import Any, BinaryIO, TextIO

from itrack_core.analytics import compute_workspace_stats
from itrack_core.git_tracker import (
    inspect_git_head,
    resolve_comment_traceability_with_git,
    sync_repo_commits,
)
from itrack_core.onboarding import (
    inspect_repo_onboarding,
    install_repo_onboarding,
    remove_repo_onboarding,
)
from itrack_core.models import (
    ITrackError,
    VALID_BOARD_GROUP_BY,
    VALID_ISSUE_TYPES,
    VALID_PRIORITIES,
    VALID_RELATIONSHIP_TYPES,
    VALID_RELEASE_STATUSES,
    VALID_STATUSES,
    VALID_VIEW_MODES,
    VERSION,
    ValidationError,
)
from itrack_core.storage import IssueStore
from itrack_core.tui import render_tui_snapshot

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
        "description": "Render a non-interactive snapshot of any iTrack Terminal TUI view (resume|issues|board|detail|comments|ops) plus keybindings.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "view": {"type": "string", "enum": ["resume", "issues", "board", "detail", "comments", "ops"], "default": "resume"},
                "issue_number": {"type": ["integer", "string"]},
                "width": {"type": "integer", "default": 120},
                "height": {"type": "integer", "default": 36},
                "repo_path": {"type": "string"},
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
            actor=args.get("actor"),
        )
    if name == "itrack_update_issue":
        kwargs: dict[str, Any] = {
            "summary": args.get("summary"),
            "description": args.get("description"),
            "status": args.get("status"),
            "priority": args.get("priority"),
            "issue_type": args.get("issue_type"),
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
            sort_order=args.get("sort_order"),
            include_archived=bool(args.get("include_archived", False)),
        )
    if name == "itrack_get_comment":
        return store.get_comment_by_id(args["comment_id"])
    if name == "itrack_git_head":
        return inspect_git_head(repo_path=args.get("repo_path"))
    if name == "itrack_add_comment":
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
            **trace_kw,
        )
        if args.get("status") is not None:
            store.update_issue(args["issue_number"], status=args["status"], actor=args.get("author"))
        return cmt
    if name == "itrack_sync_comment":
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
        cmt = store.sync_comment(
            args["issue_number"],
            args["body"],
            comment_id=args.get("comment_id"),
            replace_latest=bool(args.get("replace_latest", False)),
            author=args.get("author"),
            **trace_kw,
        )
        if args.get("status") is not None:
            store.update_issue(args["issue_number"], status=args["status"], actor=args.get("author"))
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
        if line_str.lower().startswith("content-length:"):
            try:
                content_len = int(line_str.split(":", 1)[1].strip())
            except ValueError:
                return ("content-length", "{invalid_header")
            while True:
                hdr_line = in_stream.readline()
                if not hdr_line or hdr_line in (b"\r\n", b"\n"):
                    break
            payload = in_stream.read(content_len)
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

    def readline(self) -> bytes:
        line = self._txt.readline()
        return line.encode("utf-8") if isinstance(line, str) else line

    def read(self, n: int = -1) -> bytes:
        data = self._txt.read(n)
        return data.encode("utf-8") if isinstance(data, str) else data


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
