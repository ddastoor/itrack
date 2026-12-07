"""Canonical constants, exceptions, validators, and feature catalog for iTrack."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
import re
from typing import Any

VERSION: str = "2.3.1"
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

VALID_ISSUE_TYPES: tuple[str, ...] = ("bug", "feature", "task", "improvement", "todo", "epic", "story", "subtask", "repo")
WORK_ISSUE_TYPES: tuple[str, ...] = ("bug", "feature", "task", "improvement", "todo", "epic", "story", "subtask")
SINGLETON_REPO_TYPE: str = "repo"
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
    ".cursor/rules/itrack.mdc",
)
RESUME_ACTIVE_STATUSES: tuple[str, ...] = ("in_progress", "on_hold", "blocked", "in_review")
VALID_TUI_VIEWS: tuple[str, ...] = ("resume", "issues", "board", "detail", "comments", "ops", "search", "inbox")
DEFAULT_TUI_VIEW: str = "resume"
VALID_HOOK_ACTIONS: tuple[str, ...] = ("desktop_notify", "log_file", "command")
DEFAULT_BACKUP_KEEP: int = 15
VALID_SEARCH_MODES: tuple[str, ...] = ("grouped", "hits")
VALID_SEARCH_ENTITIES: tuple[str, ...] = (
    "issue",
    "comment",
    "checklist",
    "commit",
    "verification",
    "review",
    "attachment",
)
VALID_SEARCH_FIELDS: tuple[str, ...] = (
    "summary",
    "description",
    "comments",
    "checklist",
    "labels",
    "scopes",
    "commits",
    "verifications",
    "reviews",
    "attachments",
    "milestone",
    "assignee",
    "reporter",
)
VALID_SEARCH_SORTS: tuple[str, ...] = (
    "relevance",
    "updated_at",
    "created_at",
    "priority",
    "number",
    "status",
    "summary",
    "due_date",
)
SEARCH_SORT_ALIASES: dict[str, str] = {
    "relevance": "relevance",
    "score": "relevance",
    "rank": "relevance",
    "updated": "updated_at",
    "updated_at": "updated_at",
    "created": "created_at",
    "created_at": "created_at",
    "priority": "priority",
    "number": "number",
    "id": "number",
    "status": "status",
    "summary": "summary",
    "due": "due_date",
    "due_date": "due_date",
}
VALID_COMMENT_TAGS: tuple[str, ...] = (
    "decision",
    "caveat",
    "blocker",
    "release",
    "sync-point",
    "verification",
    "review",
)
VALID_REVIEW_STATES: tuple[str, ...] = ("pending", "approved", "changes_requested")
VALID_REVIEW_ACTIONS: tuple[str, ...] = ("request", "approve", "changes_requested")
VALID_VERIFICATION_STATUSES: tuple[str, ...] = ("passed", "failed", "skipped")
VALID_REMOTE_PROVIDERS: tuple[str, ...] = ("github", "gitlab")
VALID_EVENT_TYPES: tuple[str, ...] = (
    "issue_created",
    "issue_updated",
    "issue_closed",
    "issue_reopened",
    "issue_claimed",
    "issue_heartbeat",
    "stale_claims_reaped",
    "scopes_updated",
    "review_requested",
    "review_approved",
    "review_changes_requested",
    "verification_recorded",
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
    "template_created",
    "template_updated",
    "template_deleted",
    "attachment_added",
    "attachment_removed",
    "label_created",
    "label_renamed",
    "label_deleted",
    "bulk_updated",
    "bulk_deleted",
    "ledger_synced",
    "gc_completed",
    "remote_synced",
    "imported",
)

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_GIT_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,64}$")
_DURATION_TOKEN_RE = re.compile(r"(\d+)\s*([smhd])", re.IGNORECASE)
_TEMPLATE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}$")
_REMOTE_REPO_RE = re.compile(r"^[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)+$")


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


def parse_duration_seconds(raw: int | float | str | None, *, field_name: str = "ttl") -> int | None:
    """Parse a human duration like '30s', '30m', '2h', '1d', '1h30m', or positive seconds integer."""
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise ValidationError(f"Invalid {field_name}: boolean is not a valid duration.")
    if isinstance(raw, (int, float)):
        sec = int(raw)
        if sec <= 0 or sec > 365 * 86400:
            raise ValidationError(f"Invalid {field_name} '{raw}': must be between 1 second and 365 days.")
        return sec
    if not isinstance(raw, str):
        raise ValidationError(f"Invalid {field_name}: expected duration like '30m', '2h', or seconds.")
    cleaned = raw.strip().lower()
    if not cleaned or cleaned in ("none", "clear", "off"):
        return None
    if cleaned.isascii() and cleaned.isdigit():
        sec = int(cleaned)
        if sec <= 0 or sec > 365 * 86400:
            raise ValidationError(f"Invalid {field_name} '{raw}': must be between 1 second and 365 days.")
        return sec
    unit_mult = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    pos = 0
    total = 0
    for match in _DURATION_TOKEN_RE.finditer(cleaned):
        if cleaned[pos:match.start()].strip():
            raise ValidationError(
                f"Invalid {field_name} '{raw}': expected tokens like '30s', '30m', '2h', '1d'."
            )
        total += int(match.group(1)) * unit_mult[match.group(2).lower()]
        pos = match.end()
    if pos == 0 or cleaned[pos:].strip():
        raise ValidationError(
            f"Invalid {field_name} '{raw}': expected duration like '30s', '30m', '2h', '1d'."
        )
    if total <= 0 or total > 365 * 86400:
        raise ValidationError(f"Invalid {field_name} '{raw}': must be between 1 second and 365 days.")
    return total


def normalize_comment_tags(raw: Any) -> list[str]:
    """Normalize and validate first-class comment tags."""
    if raw is None:
        return []
    candidates: list[str] = []
    if isinstance(raw, str):
        candidates = [part.strip().lower() for part in raw.split(",") if part.strip()]
    elif isinstance(raw, (list, tuple, set)):
        for item in raw:
            if item is None:
                continue
            if not isinstance(item, str):
                raise ValidationError("Each comment tag must be a string.")
            for part in item.split(","):
                cleaned = part.strip().lower()
                if cleaned:
                    candidates.append(cleaned)
    else:
        raise ValidationError("Comment tags must be a string or list of strings.")
    aliases = {
        "sync_point": "sync-point",
        "syncpoint": "sync-point",
        "sync": "sync-point",
        "decisions": "decision",
        "caveats": "caveat",
        "blockers": "blocker",
        "releases": "release",
        "verify": "verification",
    }
    seen: set[str] = set()
    out: list[str] = []
    for cand in candidates:
        mapped = aliases.get(cand, cand)
        validated = validate_enum(mapped, VALID_COMMENT_TAGS, "comment_tag")
        if validated not in seen:
            seen.add(validated)
            out.append(validated)
    return out


def normalize_file_scopes(raw: Any) -> list[str]:
    """Normalize declared file/path ownership globs (e.g. 'src/auth/**', 'itrack_core/storage.py')."""
    if raw is None:
        return []
    candidates: list[str] = []
    if isinstance(raw, str):
        candidates = [part.strip() for part in raw.split(",") if part.strip()]
    elif isinstance(raw, (list, tuple, set)):
        for item in raw:
            if item is None:
                continue
            if not isinstance(item, str):
                raise ValidationError("Each file scope must be a string path or glob pattern.")
            for part in item.split(","):
                cleaned = part.strip()
                if cleaned:
                    candidates.append(cleaned)
    else:
        raise ValidationError("file_scopes must be a comma-separated string or list of glob patterns.")
    seen: set[str] = set()
    out: list[str] = []
    for cand in candidates:
        if "\n" in cand or "\r" in cand:
            raise ValidationError("File scope pattern cannot contain newlines.")
        norm = cand.replace("\\", "/").strip()
        while norm.startswith("./"):
            norm = norm[2:]
        norm = norm.lstrip("/")
        norm = re.sub(r"/{2,}", "/", norm)
        if not norm:
            continue
        parts = norm.split("/")
        if ".." in parts:
            raise ValidationError(f"Invalid file scope '{cand}': parent traversal '..' is not allowed.")
        if norm.endswith("/"):
            norm = f"{norm}**"
        if norm not in seen:
            seen.add(norm)
            out.append(norm)
    return sorted(out)


def _glob_static_prefix(pattern: str) -> str:
    idx = len(pattern)
    for ch in ("*", "?", "["):
        pos = pattern.find(ch)
        if pos != -1 and pos < idx:
            idx = pos
    prefix = pattern[:idx]
    if idx < len(pattern):
        prefix = prefix.rsplit("/", 1)[0] if "/" in prefix else ""
    return prefix.rstrip("/")


def _single_scope_overlaps(a: str, b: str) -> bool:
    import fnmatch

    if a == b:
        return True
    if a in ("**", "*") or b in ("**", "*"):
        return True
    if fnmatch.fnmatchcase(a, b) or fnmatch.fnmatchcase(b, a):
        return True
    a_dir = a[:-3].rstrip("/") if a.endswith("/**") else None
    b_dir = b[:-3].rstrip("/") if b.endswith("/**") else None
    if a_dir is not None and (b == a_dir or b.startswith(a_dir + "/")):
        return True
    if b_dir is not None and (a == b_dir or a.startswith(b_dir + "/")):
        return True
    if "**" in a or "**" in b:
        pa = _glob_static_prefix(a)
        pb = _glob_static_prefix(b)
        if pa and pb and (pa == pb or pa.startswith(pb + "/") or pb.startswith(pa + "/")):
            a_ext = Path(a).suffix if "*" not in Path(a).suffix else ""
            b_ext = Path(b).suffix if "*" not in Path(b).suffix else ""
            return not (a_ext and b_ext and a_ext != b_ext and not a.endswith("/**") and not b.endswith("/**"))
    a_parent, _, a_leaf = a.rpartition("/")
    b_parent, _, b_leaf = b.rpartition("/")
    if a_parent == b_parent and ("*" in a_leaf or "*" in b_leaf):
        if a_leaf == "*" or b_leaf == "*":
            return True
        if fnmatch.fnmatchcase(a_leaf, b_leaf) or fnmatch.fnmatchcase(b_leaf, a_leaf):
            return True
    return False


def file_scopes_overlap(
    scopes_a: list[str] | tuple[str, ...],
    scopes_b: list[str] | tuple[str, ...],
) -> list[dict[str, str]]:
    """Return list of overlapping scope pairs between two normalized file scope collections."""
    overlaps: list[dict[str, str]] = []
    for left in scopes_a:
        for right in scopes_b:
            if _single_scope_overlaps(left, right):
                overlaps.append({"left": left, "right": right})
    return overlaps


def validate_template_name(raw: str | None) -> str:
    """Validate and normalize an issue template slug/name (lowercase, 1..80 chars)."""
    if raw is None or not isinstance(raw, str):
        raise ValidationError("Template name is required and must be a string.")
    if "\n" in raw or "\r" in raw:
        raise ValidationError("Template name must be single-line.")
    cleaned = raw.strip().lower().replace(" ", "-")
    if not cleaned or not _TEMPLATE_NAME_RE.match(cleaned):
        raise ValidationError(
            f"Invalid template name '{raw}': use 1-80 lowercase letters, digits, '-', '_', or '.'."
        )
    return cleaned


def validate_remote_repo(raw: str | None) -> str:
    """Validate remote repository slug ('owner/repo' or GitLab 'group/subgroup/repo')."""
    if raw is None or not isinstance(raw, str):
        raise ValidationError("Remote repo is required (e.g. 'owner/repo').")
    cleaned = raw.strip().strip("/")
    if cleaned.endswith(".git"):
        cleaned = cleaned[:-4]
    if not cleaned or not _REMOTE_REPO_RE.match(cleaned):
        raise ValidationError(f"Invalid remote repo '{raw}': expected 'owner/repo' (or 'group/sub/repo').")
    return cleaned


def detect_before_after_pairs(images: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Detect paired 'before' and 'after' screenshots from an image metadata list."""
    befores: list[tuple[str, dict[str, Any]]] = []
    afters: list[tuple[str, dict[str, Any]]] = []
    for img in images:
        if not isinstance(img, dict):
            continue
        alt = str(img.get("alt") or "").strip()
        src = str(img.get("src") or "").strip()
        label = f"{alt} {Path(src).name}".lower()
        has_before = bool(re.search(r"\bbefore\b", label))
        has_after = bool(re.search(r"\bafter\b", label))
        if has_before and not has_after:
            key = re.sub(r"\bbefore\b", "", alt.lower()).strip(" :-_[]()") or "default"
            befores.append((key, img))
        elif has_after and not has_before:
            key = re.sub(r"\bafter\b", "", alt.lower()).strip(" :-_[]()") or "default"
            afters.append((key, img))
    pairs: list[dict[str, Any]] = []
    used_after: set[int] = set()
    for b_key, b_img in befores:
        matched_idx: int | None = None
        for idx, (a_key, _) in enumerate(afters):
            if idx in used_after:
                continue
            if a_key == b_key:
                matched_idx = idx
                break
        if matched_idx is None:
            for idx in range(len(afters)):
                if idx not in used_after:
                    matched_idx = idx
                    break
        if matched_idx is not None:
            used_after.add(matched_idx)
            a_key, a_img = afters[matched_idx]
            label_title = b_key if b_key != "default" else (a_key if a_key != "default" else "Visual Comparison")
            pairs.append({"label": label_title, "before": b_img, "after": a_img})
    return pairs


FEATURES_CATALOG: list[dict[str, str]] = [
    {
        "slug": "issue-creation",
        "title": "Auto-Numbered Issue Creation, Templates, Duplicate Detection, File Scopes & Singleton 'repo' Log",
        "description": "Creates sequential #1, #2, ... issues and sub-issues with mandatory one-line summary, mandatory rich-text description, status, priority, type (bug|feature|task|improvement|todo|epic|story|subtask|repo), reusable project templates (`template`), duplicate/similar warnings (`similar`, `--check-duplicates`, `--fail-on-duplicate`), declared file ownership globs (`--scope`), and ever-open singleton 'repo' Captain's Log (`repo --ensure`).",
        "ui_location": "Top bar -> + New Issue / + Todo button (create-issue-modal), Ops tab -> Templates & Repo Log",
        "cli_command": "itrack.py create --summary <TEXT> --description <HTML_OR_MD> [--template NAME] [--scope GLOB] [--check-duplicates] | itrack.py todo add ... | itrack.py subissue add <PARENT> ... | itrack.py repo --ensure | itrack.py template seed|list|create|delete | itrack.py similar <QUERY>",
    },
    {
        "slug": "paginated-listing",
        "title": "Paginated Listing, Inline Quick-Edit, Ready Queue, Kanban Board & 8-View Terminal TUI",
        "description": "Lists issues in paginated Table (with inline Status/Priority/Assignee quick-edit & optimistic concurrency), interactive drag-and-drop Web Kanban Board, or zero-dependency stdlib curses Terminal TUI (`itrack.py tui` across 8 full-parity views: Resume, Issues, Board, Detail, Comments, Ops, Unified Search & Inbox with `--snapshot` support), plus Saved Views presets and dependency-aware Ready Queue.",
        "ui_location": "Issues list table (inline quick-edit), Saved Views bar, Board tab (nav-board), Search tab (nav-search), Inbox tab (nav-inbox), Stats tab (nav-stats) & Terminal TUI (`itrack.py tui`)",
        "cli_command": "itrack.py list [--ready] [--parent N] [--page N] [--per-page N] | itrack.py next | itrack.py inbox [--for ACTOR] | itrack.py board [--group-by ...] | itrack.py tui [--view resume|issues|board|detail|comments|ops|search|inbox] [--issue N] [--snapshot] | itrack.py view list|create|edit|run|delete",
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
        "title": "Unified Full-Workspace Search (DSL Qualifiers, BM25 Ranking, Regex, Fuzzy, Snippets, Facets & Cross-Entity Hits)",
        "description": "Searches across issue number, summary, rich-text description text, comments (with tags), checklists, labels, file scopes, linked commits, verifications, reviews, attachments, and singleton repo log using GitHub/Linear-style query DSL (`status:`, `type:`, `priority:`, `label:`, `tag:`, `scope:`, `has:`, `is:`, `in:`, `entity:`, `created:>7d`, `\"phrase\"`, `OR`, `-negation`, `/regex/`), weighted BM25 relevance ranking, matched-field highlighted snippets, grouped & flat cross-entity hits modes, live facet counts, typo-tolerant `--fuzzy` & automatic 'Did you mean?' suggestions, workspace search history, `--compact --max-tokens` agent packing, and `--explain`.",
        "ui_location": "Dedicated Search tab (nav-search / #/search), live Cmd/Ctrl+K Command Palette, Issues list search bar & TUI Search view (hotkey 7)",
        "cli_command": "itrack.py search <QUERY> [--mode grouped|hits] [--entity ...] [--in ...] [--regex] [--fuzzy] [--facets] [--compact --max-tokens 1500] [--explain] [--save-view NAME] [--history] [--page N] [--per-page N]",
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
        "title": "Issue Lookup, Compact LLM Context Packer, Sub-Issues & Workspace Resume",
        "description": "Opens any issue by #number showing rich-text description, metadata, parent/sub-issue rollups, acceptance checklists, file scopes, review gate, verification ledger, linked commits, SVG dependency graph, chronological comments, [SYNC-POINT] handoff context, token-budgeted compact LLM context (`context --compact --max-tokens`), workspace-wide active/interrupted resume scanner (`resume` with pinned singleton 'repo' log & stale claims), and activity audit log.",
        "ui_location": "Click any issue row, Jump to #N, Detail -> Compact Context modal, Resume tab (nav-resume), or #/issues/<N>",
        "cli_command": "itrack.py show <ISSUE_NUMBER> | itrack.py context <N> [--compact --max-tokens 1500] | itrack.py resume [--all] | itrack.py repo [--ensure] | itrack.py subissue list <N> | itrack.py graph <N>",
    },
    {
        "slug": "edit-and-workflow",
        "title": "Issue Editing, Timed Claim Leases, Scopes, Review Gates, Verification Ledger & Close Gates",
        "description": "Edits issues with validation; atomically claims ready tickets with timed TTL leases (`claim --ttl`, `heartbeat`, `reap-stale`) and file-scope overlap avoidance (`scope`, `--avoid-scope-conflicts`, `--strict-scopes`); enforces optional human approval review gates (`review`) and structured proof-of-work verification ledger (`verify record|run|list`) with close gates (`--require-checklist-complete`, `--require-green-verify`, `--require-approved`).",
        "ui_location": "Issue Detail -> Claim / Heartbeat / Edit / Status / Type / File Scopes / Review Gate / Verification Ledger / Close Gates / Reopen / Checklists",
        "cli_command": "itrack.py edit <N> ... | type <N> <TYPE> | claim [<N>|--next] [--ttl 30m] [--strict-scopes] | heartbeat <N> | reap-stale | scope ... | review request|approve|changes-requested <N> | verify record|run|list <N> | close <N> [--require-checklist-complete] [--require-green-verify] [--require-approved]",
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
        "title": "Rich-Text Formatting, Before/After Visual Comparison Slider, Media Links & XSS Sanitization",
        "description": "Supports rich HTML/Markdown formatting, uploaded/data-URI/URL images with local_path/file_url/http_url enrichment, caller-aware CLI links (`--display`, `--open-images`, `asset open`), click-to-zoom Web UI Lightbox with interactive Before/After Comparison Slider & side-by-side mode, and strict XSS sanitization.",
        "ui_location": "WYSIWYG + HTML Editor, Issue Detail -> Before/After Pairs & Image Lightbox Comparison Slider",
        "cli_command": "itrack.py create / edit / comment add with --image, --image-alt \"Before ...\" / \"After ...\" | itrack.py asset open <ASSET_ID>",
    },
    {
        "slug": "rich-text-comments",
        "title": "Rich-Text Comments (Typed Tags, git diff --stat, C-IDs, Traceability, Edit, Append, Sync & Pagination)",
        "description": "Adds, paginates, uniquely identifies (`C-<ID>`), filters by first-class typed tags (`--tag decision|caveat|blocker|release|sync-point|verification|review`), embeds `git diff --stat` summaries (`--diff-stat`), attaches Git commit/release traceability (`--auto-git`), edits, appends, marks [SYNC-POINT], and deletes rich-text comments.",
        "ui_location": "Comments tab (nav-comments) & Issue Detail -> Comments thread with Tag chips/filters, diff-stat & traceability badges",
        "cli_command": "itrack.py comment list [<N>|--all] [--tag TAG] | comment add|edit|append|sync|delete <N> [--tag decision|caveat|blocker|release] [--auto-git] [--diff-stat] ...",
    },
    {
        "slug": "activity-audit-log",
        "title": "Audit Log, Critical Path, Time-in-Status, Secrets Guard, Backups, Pre-Commit Hook, Local Hooks & Ops",
        "description": "Records second-precision UTC audit trails, links Git commits & installs pre-commit WAL+ledger + post-commit hooks (`git-sync`, `git-hook`), guards against secret/credential leaks (`secrets scan`, `--allow-secrets`, `--redact-secrets`), maintains rolling local SQLite backups (`backup create|list|restore|prune`), computes Milestone Critical Path & Time-in-Status bottlenecks (`stats`, `milestone list`), runs opt-in gitignored local event hooks/notifications (`hook list|add|remove|test`), generates changelogs (`changelog`), audits health (`doctor [--fix]`), syncs JSONL ledger + 3-way merge driver, deduplicates assets (`gc`), self-upgrades (`upgrade`), and bridges GitHub/GitLab (`remote`).",
        "ui_location": "Ops tab (nav-ops), Inbox tab (nav-inbox), Stats tab (nav-stats), Issue Detail -> Activity History & Git Commits",
        "cli_command": "itrack.py inbox | secrets scan | backup create|list|restore|prune | hook list|add|remove|test | pre-commit-check | doctor [--fix] | changelog --since <TAG> | ledger sync | merge-driver install | gc | upgrade --check | remote status|link|pull|push | history <N> | stats",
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
