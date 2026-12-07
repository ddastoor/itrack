"""Canonical constants, exceptions, validators, and feature catalog for iTrack."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
import re
from typing import Any

VERSION: str = "1.8.0"
MAX_SQLITE_INT: int = (1 << 63) - 1

VALID_STATUSES: tuple[str, ...] = (
    "open",
    "in_progress",
    "in_review",
    "blocked",
    "on_hold",
    "resolved",
    "closed",
    "canceled",
)
DEFAULT_STATUS: str = "open"
TERMINAL_STATUSES: tuple[str, ...] = ("closed", "canceled")
DONE_STATUSES: tuple[str, ...] = ("resolved", "closed", "canceled")
STATUS_SORT_RANK: dict[str, int] = {
    "open": 1,
    "in_progress": 2,
    "in_review": 3,
    "blocked": 4,
    "on_hold": 5,
    "resolved": 6,
    "closed": 7,
    "canceled": 8,
}

VALID_PRIORITIES: tuple[str, ...] = ("low", "medium", "high", "critical")
DEFAULT_PRIORITY: str = "medium"
PRIORITY_SORT_RANK: dict[str, int] = {
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}

VALID_ISSUE_TYPES: tuple[str, ...] = ("bug", "feature", "task", "improvement", "todo", "epic", "story", "subtask")
DEFAULT_ISSUE_TYPE: str = "task"
SYNC_POINT_MARKER: str = "[SYNC-POINT]"

VALID_RELATIONSHIP_TYPES: tuple[str, ...] = ("blocks", "blocked_by", "relates_to", "duplicates")
INVERSE_RELATIONSHIP_MAP: dict[str, str] = {
    "blocks": "blocked_by",
    "blocked_by": "blocks",
    "relates_to": "relates_to",
    "duplicates": "duplicated_by",
    "duplicated_by": "duplicates",
}

VALID_SORT_FIELDS: tuple[str, ...] = (
    "number",
    "created_at",
    "updated_at",
    "priority",
    "status",
    "summary",
)
SORT_FIELD_ALIASES: dict[str, str] = {
    "id": "number",
    "number": "number",
    "created": "created_at",
    "created_at": "created_at",
    "updated": "updated_at",
    "updated_at": "updated_at",
    "priority": "priority",
    "status": "status",
    "summary": "summary",
}
VALID_SORT_ORDERS: tuple[str, ...] = ("asc", "desc")
VALID_EXPORT_FORMATS: tuple[str, ...] = ("json", "csv", "markdown")
VALID_ATTACHMENT_SCOPES: tuple[str, ...] = ("issue", "comment")
VALID_VIEW_MODES: tuple[str, ...] = ("table", "board")
VALID_BOARD_GROUP_BY: tuple[str, ...] = ("priority", "milestone", "assignee")
VALID_COMMIT_LINK_KINDS: tuple[str, ...] = ("refs", "fixes", "closes")
VALID_RELEASE_STATUSES: tuple[str, ...] = ("local_only", "pushed", "tagged", "released")
VALID_DISPLAY_MODES: tuple[str, ...] = ("auto", "cli", "markdown", "ide")
DEFAULT_DISPLAY_MODE: str = "auto"
DEFAULT_ONBOARD_FILES: tuple[str, ...] = (
    "AGENTS.md",
    "CLAUDE.md",
    ".github/copilot-instructions.md",
    "GEMINI.md",
)
RESUME_ACTIVE_STATUSES: tuple[str, ...] = ("in_progress", "on_hold", "blocked", "in_review")
VALID_TUI_VIEWS: tuple[str, ...] = ("resume", "issues", "board", "detail", "comments", "ops")
DEFAULT_TUI_VIEW: str = "resume"
VALID_EVENT_TYPES: tuple[str, ...] = (
    "issue_created",
    "issue_updated",
    "issue_closed",
    "issue_reopened",
    "issue_claimed",
    "issue_cloned",
    "issue_archived",
    "issue_restored",
    "issue_deleted",
    "comment_added",
    "comment_updated",
    "comment_deleted",
    "relationship_added",
    "relationship_removed",
    "checklist_added",
    "checklist_updated",
    "checklist_deleted",
    "subissue_created",
    "commit_linked",
    "commit_unlinked",
    "git_synced",
    "view_created",
    "view_deleted",
    "attachment_added",
    "attachment_removed",
    "label_created",
    "label_renamed",
    "label_deleted",
    "bulk_updated",
    "bulk_deleted",
    "imported",
)

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_GIT_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,64}$")


class ITrackError(Exception):
    """Base domain exception with structured code, CLI exit code, and HTTP status."""

    def __init__(
        self,
        message: str,
        code: str = "itrack_error",
        exit_code: int = 1,
        status_code: int = 400,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.exit_code = exit_code
        self.status_code = status_code


class ValidationError(ITrackError):
    """Raised on invalid/missing inputs, empty descriptions/comments, or missing confirmation."""

    def __init__(self, message: str, code: str = "validation_error") -> None:
        super().__init__(message=message, code=code, exit_code=1, status_code=400)


class ConflictError(ITrackError):
    """Raised on duplicate/self relationships or duplicate label collisions."""

    def __init__(self, message: str, code: str = "conflict_error") -> None:
        super().__init__(message=message, code=code, exit_code=1, status_code=409)


class NotFoundError(ITrackError):
    """Raised when an issue, comment, relationship, label, or asset does not exist."""

    def __init__(self, message: str, code: str = "not_found") -> None:
        super().__init__(message=message, code=code, exit_code=2, status_code=404)


class ServerError(ITrackError):
    """Raised when starting, stopping, or locating the background server fails."""

    def __init__(self, message: str, code: str = "server_error", exit_code: int = 1) -> None:
        super().__init__(message=message, code=code, exit_code=exit_code, status_code=500)


def utc_now_iso() -> str:
    """Return current UTC timestamp formatted with microsecond precision and Z suffix."""
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse_issue_number(raw: int | str) -> int:
    """Accept positive int or '#<int>' string within SQLite 64-bit integer range; raise ValidationError otherwise."""
    if isinstance(raw, bool):
        raise ValidationError("Issue number must be a positive integer.")
    if isinstance(raw, int):
        if raw <= 0 or raw > MAX_SQLITE_INT:
            raise ValidationError(f"Invalid issue number '{raw}': must be a positive integer.")
        return raw
    if not isinstance(raw, str):
        raise ValidationError("Issue number must be a positive integer.")
    cleaned = raw.strip()
    if cleaned.startswith("#"):
        cleaned = cleaned[1:].strip()
    if not cleaned or not (cleaned.isascii() and cleaned.isdigit()):
        raise ValidationError(f"Invalid issue number '{raw}': expected positive integer or '#N'.")
    val = int(cleaned)
    if val <= 0 or val > MAX_SQLITE_INT:
        raise ValidationError(f"Invalid issue number '{raw}': must be greater than zero.")
    return val


def parse_positive_int(raw: int | str, field_name: str = "id") -> int:
    """Parse a positive integer identifier within SQLite 64-bit range or raise ValidationError."""
    if isinstance(raw, bool):
        raise ValidationError(f"Invalid {field_name}: must be a positive integer.")
    if isinstance(raw, int):
        if raw <= 0 or raw > MAX_SQLITE_INT:
            raise ValidationError(f"Invalid {field_name} '{raw}': must be a positive integer.")
        return raw
    if isinstance(raw, str):
        cleaned = raw.strip()
        if cleaned and cleaned.isascii() and cleaned.isdigit():
            val = int(cleaned)
            if 0 < val <= MAX_SQLITE_INT:
                return val
    raise ValidationError(f"Invalid {field_name} '{raw}': must be a positive integer.")


_COMMENT_REF_RE = re.compile(
    r"^(?:(?:#?\d+(?:#|-))?(?:[cC]-?|[cC]omment-?)|#)?(\d+)$"
)


def format_comment_display_id(comment_id: int) -> str:
    """Return canonical globally unique human-readable comment identifier (e.g. 'C-42')."""
    return f"C-{int(comment_id)}"


def parse_comment_id(raw: int | str) -> int:
    """Parse a comment identifier (e.g. 42, '42', '#42', 'C-42', 'c42', 'comment-42', '#5#c42')."""
    if isinstance(raw, bool):
        raise ValidationError("Invalid comment_id: must be a positive integer or 'C-N'.")
    if isinstance(raw, int):
        if raw <= 0 or raw > MAX_SQLITE_INT:
            raise ValidationError(f"Invalid comment_id '{raw}': must be a positive integer.")
        return raw
    if isinstance(raw, str):
        cleaned = raw.strip()
        m = _COMMENT_REF_RE.match(cleaned)
        if m:
            val = int(m.group(1))
            if 0 < val <= MAX_SQLITE_INT:
                return val
    raise ValidationError(f"Invalid comment_id '{raw}': expected positive integer or 'C-N'.")


def validate_summary(raw: str | None) -> str:
    """Require non-empty single-line summary without newline or carriage return characters."""
    if raw is None or not isinstance(raw, str):
        raise ValidationError("Summary is required and must be a non-empty single line.")
    if "\n" in raw or "\r" in raw:
        raise ValidationError("Summary must be a single line (newlines are not allowed).")
    cleaned = raw.strip()
    if not cleaned:
        raise ValidationError("Summary cannot be empty or whitespace-only.")
    return cleaned


def validate_iso_date(raw: str | None, field_name: str = "due_date") -> str | None:
    """Return None for None/'none'/'clear'/'', or validated 'YYYY-MM-DD' string."""
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValidationError(f"{field_name} must be a YYYY-MM-DD date string.")
    cleaned = raw.strip()
    if cleaned.lower() in ("", "none", "clear"):
        return None
    if not _ISO_DATE_RE.match(cleaned):
        raise ValidationError(f"Invalid {field_name} '{raw}': expected YYYY-MM-DD format.")
    try:
        dt.date.fromisoformat(cleaned)
    except ValueError as exc:
        raise ValidationError(f"Invalid {field_name} '{raw}': {exc}") from exc
    return cleaned


def format_timestamp_seconds(raw: str | None) -> str:
    """Format an ISO-8601 timestamp to human-readable UTC second precision ('YYYY-MM-DD HH:MM:SS UTC')."""
    if raw is None or not isinstance(raw, str):
        return "-"
    cleaned = raw.strip()
    if not cleaned:
        return "-"
    iso_candidate = cleaned[:-1] + "+00:00" if cleaned.endswith("Z") else cleaned
    try:
        parsed = dt.datetime.fromisoformat(iso_candidate)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        else:
            parsed = parsed.astimezone(dt.timezone.utc)
        return parsed.strftime("%Y-%m-%d %H:%M:%S UTC")
    except (ValueError, OverflowError):
        return cleaned


def validate_optional_url(raw: Any, field_name: str = "url") -> str | None:
    """Validate an optional http(s) URL (single-line, safe scheme) or return None when blank."""
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValidationError(f"Invalid {field_name}: must be a string URL.")
    if "\n" in raw or "\r" in raw:
        raise ValidationError(f"Invalid {field_name}: newlines are not allowed.")
    cleaned = raw.strip()
    if not cleaned:
        return None
    low = cleaned.lower()
    if not (low.startswith("https://") or low.startswith("http://")):
        raise ValidationError(f"Invalid {field_name} '{raw}': must start with http:// or https://.")
    if len(cleaned) > 2048:
        raise ValidationError(f"Invalid {field_name}: URL exceeds maximum length (2048).")
    return cleaned


def normalize_timestamp_utc(raw: Any, field_name: str = "timestamp", default: str | None = None) -> str:
    """Validate and normalize an ISO-8601 timestamp string to UTC `%Y-%m-%dT%H:%M:%S.%fZ`."""
    if raw is None:
        return default if default is not None else utc_now_iso()
    if not isinstance(raw, str):
        raise ValidationError(f"Invalid {field_name}: expected an ISO-8601 timestamp string.")
    cleaned = raw.strip()
    if not cleaned:
        return default if default is not None else utc_now_iso()
    iso_candidate = cleaned[:-1] + "+00:00" if cleaned.endswith("Z") else cleaned
    try:
        parsed = dt.datetime.fromisoformat(iso_candidate)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        else:
            parsed = parsed.astimezone(dt.timezone.utc)
    except (ValueError, OverflowError) as exc:
        raise ValidationError(f"Invalid {field_name} '{raw}': expected ISO-8601 timestamp.") from exc
    return parsed.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def normalize_filter_bound(raw: str | None, *, is_upper: bool, field_name: str) -> str | None:
    """Normalize a date (YYYY-MM-DD) or ISO-8601 timestamp into UTC comparison string."""
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValidationError(f"{field_name} must be a date or ISO timestamp string.")
    cleaned = raw.strip()
    if not cleaned:
        return None
    if _ISO_DATE_RE.match(cleaned):
        try:
            dt.date.fromisoformat(cleaned)
        except ValueError as exc:
            raise ValidationError(f"Invalid {field_name} '{raw}': {exc}") from exc
        return f"{cleaned}T23:59:59.999999Z" if is_upper else f"{cleaned}T00:00:00.000000Z"
    iso_candidate = cleaned[:-1] + "+00:00" if cleaned.endswith("Z") else cleaned
    try:
        parsed = dt.datetime.fromisoformat(iso_candidate)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        else:
            parsed = parsed.astimezone(dt.timezone.utc)
    except (ValueError, OverflowError) as exc:
        raise ValidationError(f"Invalid {field_name} '{raw}': expected YYYY-MM-DD or ISO-8601 timestamp.") from exc
    return parsed.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def validate_enum(value: str, allowed: tuple[str, ...], field_name: str) -> str:
    """Validate that value belongs to allowed enum tuple."""
    if not isinstance(value, str):
        raise ValidationError(f"Invalid {field_name}: expected one of {', '.join(allowed)}.")
    cleaned = value.strip().lower()
    if cleaned not in allowed:
        raise ValidationError(
            f"Invalid {field_name} '{value}': must be one of {', '.join(allowed)}."
        )
    return cleaned


def validate_sort_by(raw: str | None) -> str:
    """Resolve and validate sort field name."""
    if raw is None:
        return "number"
    if not isinstance(raw, str):
        raise ValidationError("Invalid sort_by value.")
    key = raw.strip().lower()
    if key not in SORT_FIELD_ALIASES:
        raise ValidationError(
            f"Invalid sort_by '{raw}': must be one of {', '.join(VALID_SORT_FIELDS)}."
        )
    return SORT_FIELD_ALIASES[key]


def validate_sort_order(raw: str | None) -> str:
    """Validate sort order ('asc' or 'desc')."""
    if raw is None:
        return "asc"
    return validate_enum(raw, VALID_SORT_ORDERS, "sort_order")


def validate_optional_text(raw: str | None) -> str | None:
    """Normalize optional metadata text; empty/whitespace becomes None."""
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValidationError("Expected string value.")
    cleaned = raw.strip()
    return cleaned if cleaned else None


def validate_label_name(raw: str) -> str:
    """Validate and normalize a label name."""
    if not isinstance(raw, str):
        raise ValidationError("Label name must be a string.")
    if "\n" in raw or "\r" in raw:
        raise ValidationError("Label name must be single-line.")
    cleaned = raw.strip()
    if not cleaned:
        raise ValidationError("Label name cannot be empty.")
    if "," in cleaned:
        raise ValidationError("Label name cannot contain commas.")
    return cleaned


def validate_hex_color(raw: str | None, default: str = "#3b82f6") -> str:
    """Validate CSS hex color string."""
    if raw is None:
        return default
    if not isinstance(raw, str):
        raise ValidationError("Invalid color: expected a #RGB or #RRGGBB hex color string.")
    cleaned = raw.strip()
    if not cleaned:
        return default
    if not _HEX_COLOR_RE.match(cleaned):
        raise ValidationError(f"Invalid color '{raw}': expected #RGB or #RRGGBB hex color.")
    return cleaned.lower()


def normalize_label_list(raw: Any) -> list[str]:
    """Normalize sequence or comma-separated string of labels preserving unique order."""
    if raw is None:
        return []
    items: list[str] = []
    if isinstance(raw, str):
        candidates = [part.strip() for part in raw.split(",")]
    elif isinstance(raw, (list, tuple, set)):
        candidates = []
        for entry in raw:
            if entry is None:
                continue
            if not isinstance(entry, str):
                raise ValidationError("Each label must be a string.")
            if "," in entry:
                candidates.extend(part.strip() for part in entry.split(","))
            else:
                candidates.append(entry.strip())
    else:
        raise ValidationError("Labels must be a comma-separated string or list of strings.")
    seen: set[str] = set()
    for cand in candidates:
        if not cand:
            continue
        cleaned = validate_label_name(cand)
        if cleaned not in seen:
            seen.add(cleaned)
            items.append(cleaned)
    return items


def sanitize_attachment_filename(raw: str | None) -> str:
    """Sanitize an attachment filename, stripping directory paths and control characters."""
    if raw is None:
        return "attachment.bin"
    if not isinstance(raw, str):
        raise ValidationError("Attachment filename must be a string.")
    if "\n" in raw or "\r" in raw:
        raise ValidationError("Attachment filename must be single-line.")
    normalized = raw.replace("\\", "/")
    base = Path(normalized).name
    cleaned = re.sub(r"[\x00-\x1f\x7f]", "", base).strip()
    if not cleaned or cleaned in (".", ".."):
        raise ValidationError("Attachment filename cannot be empty or '.' / '..'.")
    return cleaned


def validate_view_name(raw: str | None) -> str:
    """Validate a saved view preset name (single-line, non-empty, <= 100 chars)."""
    if raw is None or not isinstance(raw, str):
        raise ValidationError("View name is required and must be a single-line string.")
    if "\n" in raw or "\r" in raw:
        raise ValidationError("View name must be single-line (newlines are not allowed).")
    cleaned = raw.strip()
    if not cleaned:
        raise ValidationError("View name cannot be empty or whitespace-only.")
    if len(cleaned) > 100:
        raise ValidationError("View name cannot exceed 100 characters.")
    return cleaned


def validate_checklist_text(raw: str | None) -> str:
    """Validate checklist item title (single-line, non-empty)."""
    if raw is None or not isinstance(raw, str):
        raise ValidationError("Checklist item text is required and must be a single-line string.")
    if "\n" in raw or "\r" in raw:
        raise ValidationError("Checklist item text must be single-line (newlines are not allowed).")
    cleaned = raw.strip()
    if not cleaned:
        raise ValidationError("Checklist item text cannot be empty or whitespace-only.")
    return cleaned


def validate_git_sha(raw: str | None) -> str:
    """Validate and normalize a hexadecimal git commit SHA (7 to 64 hex chars)."""
    if raw is None or not isinstance(raw, str):
        raise ValidationError("Commit SHA is required and must be a hexadecimal string.")
    cleaned = raw.strip()
    if not _GIT_SHA_RE.match(cleaned):
        raise ValidationError(f"Invalid git commit SHA '{raw}': expected 7 to 64 hexadecimal characters.")
    return cleaned.lower()


FEATURES_CATALOG: list[dict[str, str]] = [
    {
        "slug": "issue-creation",
        "title": "Auto-Numbered Issue Creation & Mandatory Validation",
        "description": "Creates sequential #1, #2, ... issues and sub-issues with mandatory one-line summary, mandatory rich-text description, status, priority, type (bug|feature|task|improvement|todo|epic|story|subtask), labels, assignee, reporter, milestone, due date, parent link, checklist items, and initial links.",
        "ui_location": "Top bar -> + New Issue / + Todo button (create-issue-modal) & Issue Detail -> Sub-issues",
        "cli_command": "itrack.py create --summary <TEXT> --description <HTML_OR_MD> [--parent N] [--checklist TEXT] | itrack.py todo add ... | itrack.py subissue add <PARENT> ...",
    },
    {
        "slug": "paginated-listing",
        "title": "Paginated Listing, Ready Queue, Kanban Board & Interactive Terminal TUI",
        "description": "Lists issues in paginated Table, interactive Web Kanban Board, or zero-dependency stdlib curses Terminal TUI (`itrack.py tui` across 6 full-parity views: Resume, Issues, Board, Detail, Comments & Ops with `--snapshot` support), plus Saved Views presets and dependency-aware Ready Queue.",
        "ui_location": "Issues list table, Saved Views bar, Board tab (nav-board), Stats tab (nav-stats) & Terminal TUI (`itrack.py tui`)",
        "cli_command": "itrack.py list [--ready] [--parent N] [--page N] [--per-page N] | itrack.py next | itrack.py board [--group-by ...] | itrack.py tui [--view resume|issues|board|detail|comments|ops] [--issue N] [--snapshot] | itrack.py view list|create|edit|run|delete",
    },
    {
        "slug": "multi-field-filtering",
        "title": "Multi-Field Filtering, Saved Views & Milestones",
        "description": "Filters issues by ready_only, parent_number, status, priority, issue type (including todo), labels, assignee, reporter, milestone, created/updated date ranges, and archived state, plus milestone rollups and reusable Saved Views.",
        "ui_location": "Filter bar, Saved Views bar/modal & Stats milestone rollups",
        "cli_command": "itrack.py list|find [--ready] [--parent N] [--status ...] [--priority ...] [--type ...] [--label ...] | itrack.py todo list | itrack.py milestone list | itrack.py view run <NAME>",
    },
    {
        "slug": "full-text-search",
        "title": "Full-Text Search",
        "description": "Searches across issue number, summary, rich-text description text, image alt text, attachment filenames, and comments while preserving pagination.",
        "ui_location": "Search bar at top of Issues list & Cmd/Ctrl+K Command Palette",
        "cli_command": "itrack.py search <QUERY> [--ready] [--page N] [--per-page N]",
    },
    {
        "slug": "multi-field-sorting",
        "title": "Multi-Field Sorting",
        "description": "Sorts ascending or descending by issue number, created_at, updated_at, priority rank, workflow status rank, or summary.",
        "ui_location": "Sort by & Sort order controls",
        "cli_command": "itrack.py list --sort-by <FIELD> --sort-order asc|desc",
    },
    {
        "slug": "issue-detail-and-lookup",
        "title": "Issue Selection, Lookup, Sub-Issues, Context & Workspace Resume",
        "description": "Opens any issue by #number showing full rich-text description, metadata, parent/sub-issue rollups, acceptance checklists, linked commits, SVG dependency graph, chronological comments, [SYNC-POINT] handoff context, workspace-wide active/interrupted resume scanner (`resume`), and activity audit log with explicit not-found errors.",
        "ui_location": "Click any issue row, Jump to #N in header, Resume tab (nav-resume), or navigate via #/issues/<N> & #/resume",
        "cli_command": "itrack.py show <ISSUE_NUMBER> [--display auto|cli|markdown|ide] [--open-images] [--json] | itrack.py context <N> | itrack.py resume [--all] | itrack.py subissue list <N> | itrack.py graph <N>",
    },
    {
        "slug": "edit-and-workflow",
        "title": "Issue Editing, Atomic Claiming, Checklists & Workflow Transitions",
        "description": "Edits summary, rich-text description, metadata, issue type, parent_number, and labels with validation; atomically claims ready tickets (`claim` / `claim --next`), tracks acceptance checklists (`checklist` / `check`), and transitions status including close and reopen.",
        "ui_location": "Issue Detail view -> Claim / Edit / Status / Type / Close / Reopen / Checklists controls",
        "cli_command": "itrack.py edit <N> ... | itrack.py claim [<N>|--next] | itrack.py status <N> <STATUS> | itrack.py type <N> <TYPE> | itrack.py checklist ... | itrack.py check <N> <ID> | itrack.py close|reopen <N>",
    },
    {
        "slug": "relationships",
        "title": "Cycle-Safe Relationships & Dependency DAG",
        "description": "Links and unlinks issues using blocks, blocked_by, relates_to, and duplicates with bidirectional visibility, blocking cycle detection, and interactive inline SVG Dependency DAG visualization.",
        "ui_location": "Issue Detail view -> Relationships & Dependency Graph SVG sections",
        "cli_command": "itrack.py link add <N> <REL_TYPE> <TARGET> | remove | list | itrack.py graph <N>",
    },
    {
        "slug": "labels-management",
        "title": "Labels Management",
        "description": "Lists, creates, renames, recolors, and deletes labels globally while keeping attached issues synchronized.",
        "ui_location": "Top bar -> Labels button (labels-manager)",
        "cli_command": "itrack.py label list | create | rename | delete",
    },
    {
        "slug": "clone-archive-delete",
        "title": "Clone, Archive, Restore & Confirmed Delete",
        "description": "Clones an issue into a new sequential #number, archives/restores issues, and permanently deletes issues with confirmation and asset cleanup.",
        "ui_location": "Issue Detail view -> Clone / Archive / Restore / Delete buttons",
        "cli_command": "itrack.py clone <N> | archive <N> | restore <N> | delete <N> --yes",
    },
    {
        "slug": "bulk-operations",
        "title": "Bulk Operations",
        "description": "Selects multiple issues to bulk-update status, priority, issue type, assignee, or labels, or bulk-delete with confirmation.",
        "ui_location": "Row checkboxes -> Bulk Actions Bar",
        "cli_command": "itrack.py bulk update <N...> [--type ...] ... | itrack.py bulk delete <N...> --yes",
    },
    {
        "slug": "rich-text-and-images",
        "title": "Rich-Text Formatting, Context-Aware Media Links, Image Lightbox & XSS Sanitization",
        "description": "Supports bold, italic, underline, strikethrough, inline/block code, headings, blockquotes, lists, http(s)/mailto links, uploaded/data-URI/URL images with local_path/file_url/http_url enrichment, caller-aware CLI links (`--display`, `--open-images`, `asset open`), click-to-zoom Web UI image lightbox, and strict XSS sanitization.",
        "ui_location": "WYSIWYG + HTML Rich-Text Editor toolbar & click-to-zoom Image Lightbox modal on descriptions and comments",
        "cli_command": "itrack.py create / edit / comment add / comment edit with --image, --image-url | itrack.py show|comment list|comment show --display auto|cli|markdown|ide --open-images | itrack.py asset open <ASSET_ID>",
    },
    {
        "slug": "rich-text-comments",
        "title": "Rich-Text Comments (Paginated Views, Unique C-IDs, Commit/Release Traceability, Add, Edit, Append, Sync & Delete)",
        "description": "Adds, paginates (per-issue and workspace-wide), uniquely identifies (`C-<ID>` + deep-link permalink), attaches optional Git commit SHA/branch and GitHub release tag/status/URLs (`--auto-git` / Fill from Git), looks up directly by ID, edits (with second-precision timestamps), appends logs/progress, marks [SYNC-POINT] handoff comments, optionally transitions status, supports opt-in --editor in CLI, and deletes rich-text comments.",
        "ui_location": "Top bar -> Comments tab (nav-comments) & Issue Detail -> Paginated Comments thread with C-<ID> & commit/release badges",
        "cli_command": "itrack.py comment list [<N>|--all] [--page N] [--per-page N] | comment show [<N>] <C-ID> | comment add|edit|append|sync|delete <N> [--auto-git|--commit-sha|--release-tag|--release-status] ... [--editor]",
    },
    {
        "slug": "activity-audit-log",
        "title": "Per-Issue Activity Audit (Second-Precision Timestamps), Git Commits, Stats & Live SSE Events",
        "description": "Automatically records second-precision UTC timestamps across every action (issues, comments, checklists, attachments, relationships, commits, and activity log), links Git commits (Refs/Fixes/Closes #N) with post-commit hook sync, computes lead/cycle-time & actor throughput analytics, and streams workspace events via SSE.",
        "ui_location": "Issue Detail -> Activity History, Metadata, Checklists, Attachments, Relationships & Git Commits, Header Live Sync badge, Stats tab (nav-stats)",
        "cli_command": "itrack.py history <N> | git-sync | git-hook install|status|remove | commit list|link|unlink | events | stats",
    },
    {
        "slug": "export-and-import",
        "title": "Export (JSON/CSV/Markdown) & JSON Import",
        "description": "Exports all, filtered, or single issues (including portable embedded image assets, parent hierarchy, claims, checklists, commits, and saved views) to JSON, CSV, or Markdown and imports JSON payloads.",
        "ui_location": "Top bar -> Export / Import button (export-import-panel)",
        "cli_command": "itrack.py export --format json|csv|markdown | itrack.py import <PATH>",
    },
    {
        "slug": "features-discovery",
        "title": "Supported Features, Help Discovery & Built-In MCP Server",
        "description": "Lists every supported capability with UI location and matching CLI command, plus exposes the zero-dependency stdio MCP JSON-RPC 2.0 server and tool manifest.",
        "ui_location": "Top bar -> Features / Help button (features-view & MCP tools panel)",
        "cli_command": "itrack.py features [--json] | itrack.py help | itrack.py mcp [--manifest]",
    },
    {
        "slug": "background-server-management",
        "title": "Background Server Lifecycle Management",
        "description": "Starts, inspects, restarts, and stops the local iTrack HTTP & Web UI server as a detached background daemon across Linux, macOS, and Windows with readiness health checks, PID/metadata tracking, and log redirection.",
        "ui_location": "Served locally at http://<host>:<port>/ (managed via CLI)",
        "cli_command": "itrack.py server start|stop|status|restart | itrack.py start|stop | itrack.py ui --background",
    },
    {
        "slug": "attachments",
        "title": "First-Class File & Image Attachments",
        "description": "Attaches, lists, downloads, and removes arbitrary binary, image, and document files on issues and comments with FTS5 filename indexing, activity tracking, and portable export/import.",
        "ui_location": "Create/Edit modals, Issue Detail -> Attachments section & Comments",
        "cli_command": "itrack.py attachment add|list|download|remove <N> ... | --attach / --remove-attachment",
    },
    {
        "slug": "cli-self-discovery-ladder",
        "title": "CLI Self-Discovery Ladder (--options, --self-learn & Two-Mode Repo Onboarding)",
        "description": "Guides humans and AI agents from zero-argument invocation through --help to the exhaustive --options manual, --self-learn training prompt, and Bootstrap/Continuation Mode repo onboarding (`onboard status|install|remove`).",
        "ui_location": "Top bar -> Features / Help button (features-view & Two-Mode Repo Onboarding panel)",
        "cli_command": "itrack.py | itrack.py --help | itrack.py --options [--json] | itrack.py --self-learn [--json] | itrack.py onboard status|install|remove [--repo <PATH>] [--files AGENTS.md,CLAUDE.md,.github/copilot-instructions.md,GEMINI.md]",
    },
    {
        "slug": "workspace-init-provenance",
        "title": "Workspace Initialization, Git-Safe Store & Ownership Provenance",
        "description": "Initializes itrack-issues with .itrack-marker.json, SQLite provenance, Git-safe .gitignore (ignoring only ephemeral runtime/WAL files while keeping itrack.db & assets tracked), and safe WAL checkpointing while rejecting unrelated non-empty directories safely.",
        "ui_location": "Features / Help modal workspace provenance header & /api/health",
        "cli_command": "itrack.py --init [--data-dir <PATH>] [--json]",
    },
]
