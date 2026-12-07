"""Shared SQLite + FTS5 + local image asset persistence layer for iTrack."""

from __future__ import annotations

import datetime as dt
import json
import hashlib
import mimetypes
import os
import re
import sqlite3
import threading
import time
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from itrack_core.models import (
    ConflictError,
    DEFAULT_ISSUE_TYPE,
    DEFAULT_PRIORITY,
    DEFAULT_STATUS,
    DONE_STATUSES,
    INVERSE_RELATIONSHIP_MAP,
    MAX_SQLITE_INT,
    NotFoundError,
    PRIORITY_SORT_RANK,
    RESUME_ACTIVE_STATUSES,
    SINGLETON_REPO_TYPE,
    STATUS_SORT_RANK,
    SYNC_POINT_MARKER,
    TERMINAL_STATUSES,
    VALID_BOARD_GROUP_BY,
    VALID_COMMENT_TAGS,
    VALID_COMMIT_LINK_KINDS,
    VALID_ISSUE_TYPES,
    VALID_PRIORITIES,
    VALID_RELATIONSHIP_TYPES,
    VALID_RELEASE_STATUSES,
    VALID_REMOTE_PROVIDERS,
    VALID_REVIEW_STATES,
    VALID_STATUSES,
    VALID_VERIFICATION_STATUSES,
    VALID_VIEW_MODES,
    VERSION,
    ValidationError,
    detect_before_after_pairs,
    file_scopes_overlap,
    format_comment_display_id,
    normalize_comment_tags,
    normalize_file_scopes,
    normalize_filter_bound,
    normalize_label_list,
    normalize_timestamp_utc,
    parse_comment_id,
    parse_duration_seconds,
    parse_issue_number,
    parse_positive_int,
    sanitize_attachment_filename,
    utc_now_iso,
    validate_checklist_text,
    validate_enum,
    validate_git_sha,
    validate_hex_color,
    validate_iso_date,
    validate_label_name,
    validate_optional_text,
    validate_optional_url,
    validate_remote_repo,
    validate_sort_by,
    validate_sort_order,
    validate_summary,
    validate_template_name,
    validate_view_name,
)
from itrack_core.richtext import (
    validate_mandatory_rich_text,
)


_UNSET: Any = object()


def _clean_actor(raw: Any, default: str = "anonymous") -> str:
    """Validate optional actor/author string and normalize blanks to `default`."""
    return validate_optional_text(raw) or default


def _normalize_single_line_opt(raw: Any, field_name: str) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValidationError(f"Invalid {field_name}: must be a string.")
    if "\n" in raw or "\r" in raw:
        raise ValidationError(f"Invalid {field_name}: newlines are not allowed.")
    cleaned = raw.strip()
    return cleaned or None


def _validate_comment_traceability(
    *,
    commit_sha: Any = None,
    git_branch: Any = None,
    release_tag: Any = None,
    release_status: Any = None,
    commit_url: Any = None,
    release_url: Any = None,
) -> dict[str, str | None]:
    sha_clean: str | None = None
    if commit_sha is not None:
        if not isinstance(commit_sha, str):
            raise ValidationError("Invalid commit_sha: must be a hex commit SHA string.")
        if commit_sha.strip():
            sha_clean = validate_git_sha(commit_sha)
    branch_clean = _normalize_single_line_opt(git_branch, "git_branch")
    tag_clean = _normalize_single_line_opt(release_tag, "release_tag")
    rel_status_clean: str | None = None
    if release_status is not None:
        if not isinstance(release_status, str):
            raise ValidationError(
                f"Invalid release_status: expected one of {', '.join(VALID_RELEASE_STATUSES)}."
            )
        if release_status.strip():
            rel_status_clean = validate_enum(release_status, VALID_RELEASE_STATUSES, "release_status")
    c_url_clean = validate_optional_url(commit_url, "commit_url")
    r_url_clean = validate_optional_url(release_url, "release_url")
    return {
        "commit_sha": sha_clean,
        "git_branch": branch_clean,
        "release_tag": tag_clean,
        "release_status": rel_status_clean,
        "commit_url": c_url_clean,
        "release_url": r_url_clean,
    }

def _resolve_app_root() -> Path:
    cur = Path(__file__).resolve().parent.parent
    while not cur.is_dir() and cur.parent != cur:
        cur = cur.parent
    return cur


DEFAULT_REPO_ROOT: Path = _resolve_app_root()
DEFAULT_DATA_DIR_NAME: str = "itrack-issues"
PROVENANCE_MARKER_FILENAME: str = ".itrack-marker.json"
PROVENANCE_APP_ID: str = "itrack"
PROVENANCE_MARKER_TYPE: str = "itrack-data-dir"
PROVENANCE_SCHEMA_VERSION: int = 1
DATA_DIR_GITIGNORE_FILENAME: str = ".gitignore"
DATA_DIR_GITIGNORE_CONTENT: str = (
    "# iTrack ephemeral runtime, local backups, local hooks & SQLite transient files (do not commit)\n"
    "# Keep itrack.db, .itrack-marker.json, ledger.jsonl, and assets/ checked into Git!\n"
    "server.pid\n"
    "server.json\n"
    "server.log\n"
    "server.lock\n"
    "itrack.db-wal\n"
    "itrack.db-shm\n"
    "itrack.db-journal\n"
    ".itrack-marker.json.tmp.*\n"
    ".backups/\n"
    "local-hooks.json\n"
)
ITRACK_KNOWN_DATA_DIR_ENTRIES: frozenset[str] = frozenset(
    {
        PROVENANCE_MARKER_FILENAME,
        DATA_DIR_GITIGNORE_FILENAME,
        "itrack.db",
        "itrack.db-wal",
        "itrack.db-shm",
        "itrack.db-journal",
        "ledger.jsonl",
        "assets",
        ".backups",
        "local-hooks.json",
        "server.pid",
        "server.json",
        "server.log",
        "server.lock",
    }
)

BUILTIN_ISSUE_TEMPLATES: tuple[dict[str, Any], ...] = (
    {
        "name": "bug-report",
        "description": "Structured defect report with reproduction steps, expected vs actual behavior, and regression test checklist.",
        "issue_type": "bug",
        "priority": "high",
        "labels": ["bug", "triage"],
        "summary_prefix": "[Bug] ",
        "body_template": (
            "<h3>Summary & Impact</h3><p>Describe what broke and who/what is affected.</p>"
            "<h3>Reproduction Steps</h3><ol><li>Step 1</li><li>Step 2</li></ol>"
            "<h3>Expected vs. Actual</h3><p>Expected: ... / Actual: ...</p>"
        ),
        "checklist": [
            "Reproduce bug with a failing automated regression test",
            "Implement minimal, root-cause fix",
            "Verify regression test and related checks pass",
        ],
        "file_scopes": [],
    },
    {
        "name": "cli-ui-parity-feature",
        "description": "Feature blueprint enforcing 100% three-way CLI <-> Web GUI <-> TUI parity plus --self-learn docs.",
        "issue_type": "feature",
        "priority": "high",
        "labels": ["feature", "parity", "cli", "ui", "tui"],
        "summary_prefix": "",
        "body_template": (
            "<h3>Goal</h3><p>Describe the user-facing capability and acceptance criteria.</p>"
            "<h3>Parity Matrix</h3><ul><li>Storage &amp; Validators</li><li>REST API &amp; MCP</li>"
            "<li>CLI (--json &amp; human)</li><li>Web GUI</li><li>Terminal TUI</li><li>--self-learn &amp; --options</li></ul>"
        ),
        "checklist": [
            "Implement storage schema, validators, and core domain logic",
            "Wire CLI, REST API, MCP, Web GUI, and Terminal TUI parity",
            "Document detailed --self-learn and --options agent instructions",
            "Add unit, CLI, TUI, and Playwright E2E parity tests",
        ],
        "file_scopes": [],
    },
    {
        "name": "security-audit",
        "description": "Security review blueprint covering threat model, input validation, auth/permissions, and regression tests.",
        "issue_type": "task",
        "priority": "critical",
        "labels": ["security", "audit"],
        "summary_prefix": "[Security] ",
        "body_template": (
            "<h3>Scope & Threat Model</h3><p>List entry points, trust boundaries, and assets reviewed.</p>"
            "<h3>Findings & Mitigations</h3><p>Document vulnerabilities, severity, and remediation plan.</p>"
        ),
        "checklist": [
            "Audit input sanitization, path traversal, and injection surfaces",
            "Run static security scan (e.g. Bandit) with zero high-severity issues",
            "Add security regression tests for each finding",
        ],
        "file_scopes": [],
    },
    {
        "name": "release-checklist",
        "description": "Release readiness blueprint covering version bump, changelog, verification gates, and post-release traceability.",
        "issue_type": "task",
        "priority": "high",
        "labels": ["release"],
        "summary_prefix": "[Release] ",
        "body_template": (
            "<h3>Release Scope</h3><p>List target version, included issues, and release highlights.</p>"
        ),
        "checklist": [
            "Run full lint, static type, security, unit/CLI, and E2E verification gates",
            "Bump version sources, generate changelog, and verify release artifacts",
            "Commit, tag, push, publish release, and post release URL comments on all shipped issues",
        ],
        "file_scopes": [],
    },
)
ITRACK_RUNTIME_ONLY_ENTRIES: frozenset[str] = frozenset(
    {"server.pid", "server.json", "server.log", "server.lock"}
)

_WORKSPACE_LOCKS_GUARD = threading.Lock()
_WORKSPACE_LOCKS: dict[Path, threading.RLock] = {}


def _get_workspace_lock(target: Path) -> threading.RLock:
    """Return a per-workspace re-entrant lock keyed by resolved path."""
    key = target.resolve()
    with _WORKSPACE_LOCKS_GUARD:
        lock = _WORKSPACE_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _WORKSPACE_LOCKS[key] = lock
        return lock


def _is_sqlite_lock_error(exc: sqlite3.OperationalError) -> bool:
    msg = str(exc).lower()
    return "locked" in msg or "busy" in msg

_ASSET_ID_SAFE_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_SAFE_EXT_RE = re.compile(r"^\.[a-z0-9]{1,10}$")
_EXT_BY_MIME: dict[str, str] = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/bmp": ".bmp",
    "image/svg+xml": ".svg",
    "application/pdf": ".pdf",
    "application/json": ".json",
    "application/zip": ".zip",
    "application/gzip": ".gz",
    "text/plain": ".txt",
    "text/markdown": ".md",
    "text/csv": ".csv",
    "application/octet-stream": ".bin",
}
_MIME_BY_EXT: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
    ".svg": "image/svg+xml",
    ".pdf": "application/pdf",
    ".json": "application/json",
    ".zip": "application/zip",
    ".gz": "application/gzip",
    ".txt": "text/plain",
    ".log": "text/plain",
    ".md": "text/markdown",
    ".csv": "text/csv",
    ".yaml": "application/yaml",
    ".yml": "application/yaml",
}


def resolve_data_dir(
    cli_data_dir: str | Path | None = None,
    *,
    base_dir: str | Path | None = None,
) -> Path:
    """Resolve data directory in priority: explicit arg -> ITRACK_DATA_DIR -> <base_dir>/itrack-issues."""
    if cli_data_dir is not None and str(cli_data_dir).strip():
        return Path(cli_data_dir).expanduser().resolve()
    env_dir = os.environ.get("ITRACK_DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    root = Path(base_dir).expanduser().resolve() if base_dir is not None else Path.cwd().resolve()
    return (root / DEFAULT_DATA_DIR_NAME).resolve()


def _validate_marker_file(marker_path: Path, target: Path) -> dict[str, Any]:
    if not marker_path.is_file():
        raise ConflictError(
            f"Invalid iTrack provenance marker at '{marker_path}': expected a regular file.",
            code="invalid_provenance",
        )
    try:
        raw = marker_path.read_text(encoding="utf-8")
        parsed = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ConflictError(
            f"Corrupted iTrack provenance marker in '{target}': {exc}",
            code="invalid_provenance",
        ) from exc
    if not isinstance(parsed, dict):
        raise ConflictError(
            f"Invalid iTrack provenance marker in '{target}': expected JSON object.",
            code="invalid_provenance",
        )
    schema_ver = parsed.get("schema_version")
    workspace_id = parsed.get("workspace_id")
    created_at = parsed.get("created_at")
    if (
        parsed.get("app") != PROVENANCE_APP_ID
        or parsed.get("marker") != PROVENANCE_MARKER_TYPE
        or isinstance(schema_ver, bool)
        or not isinstance(schema_ver, int)
        or schema_ver < 1
        or not isinstance(workspace_id, str)
        or not workspace_id.strip()
        or not isinstance(created_at, str)
        or not created_at.strip()
    ):
        raise ConflictError(
            f"Invalid iTrack provenance metadata in '{marker_path}': directory is not a valid iTrack workspace.",
            code="invalid_provenance",
        )
    return parsed


def _inspect_sqlite_provenance(db_path: Path) -> dict[str, str] | None:
    if not db_path.is_file():
        return None
    for attempt in range(10):
        conn: sqlite3.Connection | None = None
        try:
            conn = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True, timeout=5.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA busy_timeout=5000;")
            tables = {
                r["name"]
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'view');").fetchall()
            }
            if "itrack_meta" in tables:
                meta_rows = {
                    str(r["key"]): str(r["value"])
                    for r in conn.execute("SELECT key, value FROM itrack_meta;").fetchall()
                }
                if meta_rows.get("app") == PROVENANCE_APP_ID:
                    return meta_rows
                return None
            if {"counters", "issues", "issues_fts"}.issubset(tables):
                row = conn.execute("SELECT 1 FROM counters WHERE name = 'issue_number';").fetchone()
                if row is not None:
                    return {}
            return None
        except sqlite3.OperationalError as exc:
            if _is_sqlite_lock_error(exc) and attempt < 9:
                time.sleep(0.02)
                continue
            return None
        except sqlite3.Error:
            return None
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
    return None


def verify_itrack_directory(
    data_dir: str | Path | None = None,
    *,
    base_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Verify without mutating disk whether `data_dir` is safe/valid for iTrack."""
    target = resolve_data_dir(data_dir, base_dir=base_dir)
    if target.exists() and not target.is_dir():
        raise ValidationError(
            f"Data directory path '{target}' exists and is not a directory.",
            code="invalid_data_dir",
        )
    if not target.exists():
        return {
            "exists": False,
            "empty": True,
            "valid_provenance": False,
            "provenance_source": "absent",
            "data_dir": str(target),
            "marker": None,
        }

    tmp_prefix = f"{PROVENANCE_MARKER_FILENAME}.tmp."
    entries = [p for p in target.iterdir() if not p.name.startswith(tmp_prefix)]
    if not entries:
        return {
            "exists": True,
            "empty": True,
            "valid_provenance": False,
            "provenance_source": "empty",
            "data_dir": str(target),
            "marker": None,
        }

    marker_path = target / PROVENANCE_MARKER_FILENAME
    if marker_path.exists():
        marker_dict = _validate_marker_file(marker_path, target)
        db_path = target / "itrack.db"
        if db_path.exists():
            db_meta = _inspect_sqlite_provenance(db_path)
            if db_meta is None:
                for _ in range(10):
                    time.sleep(0.02)
                    db_meta = _inspect_sqlite_provenance(db_path)
                    if db_meta is not None:
                        break
            if db_meta is None:
                try:
                    db_size = db_path.stat().st_size
                except OSError:
                    db_size = 1
                if db_size > 0:
                    raise ConflictError(
                        f"Directory '{target}' contains an unrecognized or corrupted 'itrack.db' despite provenance marker.",
                        code="invalid_provenance",
                    )
        return {
            "exists": True,
            "empty": False,
            "valid_provenance": True,
            "provenance_source": "marker",
            "data_dir": str(target),
            "marker": marker_dict,
        }

    names = {p.name for p in entries}
    unknown = sorted(names - ITRACK_KNOWN_DATA_DIR_ENTRIES)
    if unknown:
        raise ConflictError(
            f"Refusing to use non-empty foreign directory '{target}' lacking iTrack provenance "
            f"(unexpected entries: {', '.join(unknown[:5])}).",
            code="foreign_directory",
        )

    if "itrack.db" in names:
        db_meta = _inspect_sqlite_provenance(target / "itrack.db")
        if db_meta is None:
            raise ConflictError(
                f"Refusing to adopt '{target}': existing 'itrack.db' is not a recognized iTrack database.",
                code="foreign_directory",
            )
        return {
            "exists": True,
            "empty": False,
            "valid_provenance": True,
            "provenance_source": "legacy_db",
            "data_dir": str(target),
            "marker": None,
            "db_meta": db_meta,
        }

    if names.issubset(ITRACK_RUNTIME_ONLY_ENTRIES):
        server_json = target / "server.json"
        if server_json.is_file():
            try:
                parsed_meta = json.loads(server_json.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ConflictError(
                    f"Refusing to use foreign directory '{target}': unreadable or invalid 'server.json'.",
                    code="foreign_directory",
                ) from exc
            if not isinstance(parsed_meta, dict) or not any(
                k in parsed_meta for k in ("pid", "data_dir", "host", "port")
            ):
                raise ConflictError(
                    f"Refusing to use foreign directory '{target}': 'server.json' does not belong to iTrack.",
                    code="foreign_directory",
                )
        return {
            "exists": True,
            "empty": False,
            "valid_provenance": True,
            "provenance_source": "runtime_state",
            "data_dir": str(target),
            "marker": None,
        }

    raise ConflictError(
        f"Refusing to use non-empty directory '{target}' without valid iTrack provenance.",
        code="foreign_directory",
    )


def ensure_itrack_directory(
    data_dir: str | Path | None = None,
    *,
    base_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Verify directory safety and atomically stamp `.itrack-marker.json` if missing."""
    resolved_target = resolve_data_dir(data_dir, base_dir=base_dir)
    with _get_workspace_lock(resolved_target):
        check = verify_itrack_directory(resolved_target)
        target = Path(check["data_dir"])
        target.mkdir(parents=True, exist_ok=True)
        marker_path = target / PROVENANCE_MARKER_FILENAME

        if check["marker"] is not None:
            return {
                "created_marker": False,
                "provenance_source": check["provenance_source"],
                "marker": check["marker"],
                "data_dir": str(target),
            }

        raw_db_meta = check.get("db_meta")
        db_meta: dict[str, Any] = raw_db_meta if isinstance(raw_db_meta, dict) else {}
        marker_payload: dict[str, Any] = {
            "app": PROVENANCE_APP_ID,
            "marker": PROVENANCE_MARKER_TYPE,
            "schema_version": PROVENANCE_SCHEMA_VERSION,
            "app_version": VERSION,
            "workspace_id": (db_meta.get("workspace_id") or "").strip() or uuid.uuid4().hex,
            "created_at": (db_meta.get("created_at") or "").strip() or utc_now_iso(),
            "created_by": "itrack",
            "data_dir_name": target.name,
        }
        tmp_path = target / f"{PROVENANCE_MARKER_FILENAME}.tmp.{os.getpid()}.{uuid.uuid4().hex}"
        created_marker = False
        try:
            with tmp_path.open("w", encoding="utf-8") as fh:
                fh.write(json.dumps(marker_payload, indent=2) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            try:
                os.link(tmp_path, marker_path)
                created_marker = True
            except FileExistsError:
                recheck = verify_itrack_directory(target)
                return {
                    "created_marker": False,
                    "provenance_source": recheck["provenance_source"],
                    "marker": recheck["marker"],
                    "data_dir": str(target),
                }
        finally:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass

        return {
            "created_marker": created_marker,
            "provenance_source": check["provenance_source"],
            "marker": marker_payload,
            "data_dir": str(target),
        }


def ensure_data_dir_gitignore(target: Path) -> Path:
    """Create a Git-safe `.gitignore` inside `itrack-issues/` or append missing critical local entries."""
    gitignore_path = target / DATA_DIR_GITIGNORE_FILENAME
    if not gitignore_path.exists():
        try:
            gitignore_path.write_text(DATA_DIR_GITIGNORE_CONTENT, encoding="utf-8")
        except OSError:
            pass
    else:
        try:
            existing = gitignore_path.read_text(encoding="utf-8", errors="replace")
            existing_lines = {ln.strip() for ln in existing.splitlines()}
            missing = [entry for entry in (".backups/", "local-hooks.json") if entry not in existing_lines]
            if missing:
                sep = "" if (not existing or existing.endswith("\n")) else "\n"
                gitignore_path.write_text(existing + sep + "\n".join(missing) + "\n", encoding="utf-8")
        except OSError:
            pass
    return gitignore_path


def attach_http_urls_to_media(payload: Any, base_url: str | None) -> Any:
    """Recursively populate `http_url` on enriched media/attachment dicts when a live server base URL is available."""
    base = (base_url or "").strip().rstrip("/")
    if not base:
        return payload
    if isinstance(payload, list):
        for item in payload:
            attach_http_urls_to_media(item, base)
        return payload
    if isinstance(payload, dict):
        aid = payload.get("asset_id")
        if isinstance(aid, str) and aid and "http_url" in payload and not payload.get("http_url"):
            payload["http_url"] = f"{base}/api/assets/{aid}"
        for val in payload.values():
            if isinstance(val, (dict, list)):
                attach_http_urls_to_media(val, base)
    return payload


def init_workspace(
    data_dir: str | Path | None = None,
    *,
    base_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Initialize and verify an iTrack workspace directory with marker and SQLite metadata."""
    target = resolve_data_dir(data_dir, base_dir=base_dir)
    with _get_workspace_lock(target):
        marker_existed = (target / PROVENANCE_MARKER_FILENAME).is_file()
        db_existed = (target / "itrack.db").is_file()
        prov = ensure_itrack_directory(target)
        gitignore_path = ensure_data_dir_gitignore(target)
        store = IssueStore(target)
        try:
            info = store.provenance_info()
        finally:
            store.close()

    already_initialized = bool(marker_existed and db_existed)
    created = not already_initialized
    if already_initialized:
        prov_source = "marker_and_db"
    elif prov["provenance_source"] == "legacy_db":
        prov_source = "migrated_legacy_db"
    elif prov["provenance_source"] == "runtime_state":
        prov_source = "migrated_runtime_state"
    else:
        prov_source = "created"

    return {
        "ok": True,
        "initialized": True,
        "created": created,
        "already_initialized": already_initialized,
        "verified": True,
        "provenance_source": prov_source,
        "data_dir": str(target),
        "marker_file": str(target / PROVENANCE_MARKER_FILENAME),
        "gitignore_file": str(gitignore_path),
        "db_path": str(target / "itrack.db"),
        "assets_dir": str(target / "assets"),
        "app": info["app"],
        "marker": info["marker"],
        "schema_version": info["schema_version"],
        "workspace_id": info["workspace_id"],
        "created_at": info["created_at"],
    }


def _normalize_multi_filter(
    raw: Sequence[str] | str | None,
    allowed: tuple[str, ...],
    field_name: str,
) -> list[str]:
    if raw is None:
        return []
    tokens: list[str] = []
    if isinstance(raw, str):
        tokens = [p.strip() for p in raw.split(",") if p.strip()]
    elif isinstance(raw, (list, tuple, set)):
        for item in raw:
            if not isinstance(item, str):
                raise ValidationError(f"Filter '{field_name}' values must be strings.")
            tokens.extend(p.strip() for p in item.split(",") if p.strip())
    else:
        raise ValidationError(f"Filter '{field_name}' must be a string or list of strings.")
    result: list[str] = []
    seen: set[str] = set()
    for tok in tokens:
        val = validate_enum(tok, allowed, field_name)
        if val not in seen:
            seen.add(val)
            result.append(val)
    return result


def _detect_image_mime(content: bytes, filename: str, declared_mime: str | None) -> tuple[str, str]:
    if declared_mime is not None and not isinstance(declared_mime, str):
        raise ValidationError("Image mime_type must be a string.")
    ext = Path(filename or "").suffix.lower()
    mime = (declared_mime or "").split(";")[0].strip().lower()
    if not mime or mime == "application/octet-stream":
        guessed, _ = mimetypes.guess_type(filename or "")
        if guessed and guessed.lower().startswith("image/"):
            mime = guessed.lower()
        elif ext in _MIME_BY_EXT and _MIME_BY_EXT[ext].startswith("image/"):
            mime = _MIME_BY_EXT[ext]
        elif content.startswith(b"\x89PNG\r\n\x1a\n"):
            mime = "image/png"
        elif content.startswith(b"\xff\xd8\xff"):
            mime = "image/jpeg"
        elif content.startswith((b"GIF87a", b"GIF89a")):
            mime = "image/gif"
        elif content.startswith(b"RIFF") and content[8:12] == b"WEBP":
            mime = "image/webp"
        elif content.startswith(b"BM"):
            mime = "image/bmp"
        elif b"<svg" in content[:512].lower():
            mime = "image/svg+xml"
    if not mime.startswith("image/"):
        raise ValidationError(
            f"Unsupported asset media type '{mime or 'unknown'}': only image files are allowed."
        )
    safe_ext = ext if (ext in _MIME_BY_EXT and _MIME_BY_EXT[ext].startswith("image/")) else _EXT_BY_MIME.get(mime, ".bin")
    return mime, safe_ext


def _detect_attachment_mime(content: bytes, filename: str, declared_mime: str | None) -> tuple[str, str]:
    if declared_mime is not None and not isinstance(declared_mime, str):
        raise ValidationError("Attachment mime_type must be a string.")
    ext = Path(filename or "").suffix.lower()
    mime = (declared_mime or "").split(";")[0].strip().lower()
    if not mime or mime == "application/octet-stream":
        if ext in _MIME_BY_EXT:
            mime = _MIME_BY_EXT[ext]
        else:
            guessed, _ = mimetypes.guess_type(filename or "")
            if guessed:
                mime = guessed.lower()
        if not mime or mime == "application/octet-stream":
            if content.startswith(b"\x89PNG\r\n\x1a\n"):
                mime = "image/png"
            elif content.startswith(b"\xff\xd8\xff"):
                mime = "image/jpeg"
            elif content.startswith((b"GIF87a", b"GIF89a")):
                mime = "image/gif"
            elif content.startswith(b"RIFF") and content[8:12] == b"WEBP":
                mime = "image/webp"
            elif content.startswith(b"BM"):
                mime = "image/bmp"
            elif b"<svg" in content[:512].lower():
                mime = "image/svg+xml"
            elif content.startswith(b"%PDF-"):
                mime = "application/pdf"
            elif content.startswith(b"PK\x03\x04"):
                mime = "application/zip"
            elif content.startswith(b"\x1f\x8b"):
                mime = "application/gzip"
    if not mime:
        mime = "application/octet-stream"
    if _SAFE_EXT_RE.match(ext):
        safe_ext = ext
    else:
        guessed_ext = _EXT_BY_MIME.get(mime) or mimetypes.guess_extension(mime) or ".bin"
        safe_ext = guessed_ext.lower() if _SAFE_EXT_RE.match(guessed_ext.lower()) else ".bin"
    return mime, safe_ext


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _build_fts_query(query: str) -> str | None:
    raw_tokens = re.findall(r"\w+", query)
    if not raw_tokens:
        return None
    parts = [f'"{tok}"*' for tok in raw_tokens]
    return " ".join(parts)


class IssueStore:
    """Thread-safe, transaction-safe SQLite + FTS5 + local asset store shared by CLI and Web UI."""

    def __init__(self, data_dir: str | Path | None = None) -> None:
        self._data_dir = resolve_data_dir(data_dir)
        self._assets_dir = self._data_dir / "assets"
        self._db_path = self._data_dir / "itrack.db"
        self._lock = threading.RLock()
        with _get_workspace_lock(self._data_dir):
            self._provenance = ensure_itrack_directory(self._data_dir)
            self._assets_dir.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(
                str(self._db_path),
                check_same_thread=False,
                isolation_level=None,
                timeout=15.0,
            )
            self._conn.row_factory = sqlite3.Row
            self._init_db()

    @property
    def data_dir(self) -> Path:
        return self._data_dir

    @property
    def db_path(self) -> Path:
        return self._db_path

    @property
    def assets_dir(self) -> Path:
        return self._assets_dir

    def checkpoint(self) -> None:
        """Flush WAL frames into the primary SQLite database file so Git commits stay complete."""
        with self._lock:
            try:
                self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            except Exception:
                pass

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            except Exception:
                pass
            try:
                self._conn.close()
            except Exception:
                pass

    def _init_db(self) -> None:
        with self._lock:
            for attempt in range(15):
                try:
                    self._init_db_once()
                    return
                except sqlite3.OperationalError as exc:
                    if _is_sqlite_lock_error(exc) and attempt < 14:
                        time.sleep(0.02)
                        continue
                    raise

    def _init_db_once(self) -> None:
        cur = self._conn.cursor()
        cur.execute("PRAGMA busy_timeout=10000;")
        cur.execute("PRAGMA journal_mode=WAL;")
        cur.execute("PRAGMA foreign_keys=ON;")
        cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS itrack_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS counters (
                    name TEXT PRIMARY KEY,
                    value INTEGER NOT NULL
                );
                INSERT OR IGNORE INTO counters (name, value) VALUES ('issue_number', 0);

                CREATE TABLE IF NOT EXISTS issues (
                    number INTEGER PRIMARY KEY,
                    summary TEXT NOT NULL,
                    description TEXT NOT NULL,
                    description_text TEXT NOT NULL,
                    description_images_json TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'open',
                    priority TEXT NOT NULL DEFAULT 'medium',
                    issue_type TEXT NOT NULL DEFAULT 'task',
                    assignee TEXT,
                    reporter TEXT,
                    milestone TEXT,
                    due_date TEXT,
                    archived INTEGER NOT NULL DEFAULT 0,
                    cloned_from INTEGER,
                    parent_number INTEGER REFERENCES issues(number) ON DELETE SET NULL,
                    claimed_by TEXT,
                    claimed_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    closed_at TEXT
                );

                CREATE TABLE IF NOT EXISTS labels (
                    name TEXT PRIMARY KEY,
                    color TEXT NOT NULL DEFAULT '#3b82f6',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS issue_labels (
                    issue_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE,
                    label_name TEXT NOT NULL REFERENCES labels(name) ON UPDATE CASCADE ON DELETE CASCADE,
                    PRIMARY KEY (issue_number, label_name)
                );

                CREATE TABLE IF NOT EXISTS issue_relationships (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE,
                    relation_type TEXT NOT NULL,
                    target_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE,
                    created_at TEXT NOT NULL,
                    UNIQUE (source_number, relation_type, target_number)
                );

                CREATE TABLE IF NOT EXISTS comments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    issue_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE,
                    author TEXT NOT NULL,
                    body TEXT NOT NULL,
                    body_text TEXT NOT NULL,
                    images_json TEXT NOT NULL DEFAULT '[]',
                    is_edited INTEGER NOT NULL DEFAULT 0,
                    commit_sha TEXT,
                    git_branch TEXT,
                    release_tag TEXT,
                    release_status TEXT,
                    commit_url TEXT,
                    release_url TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS activity_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    issue_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE,
                    event_type TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    changes_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS assets (
                    asset_id TEXT PRIMARY KEY,
                    original_filename TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    sha256 TEXT NOT NULL,
                    alt TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS issue_attachments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    issue_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE,
                    comment_id INTEGER REFERENCES comments(id) ON DELETE CASCADE,
                    asset_id TEXT NOT NULL REFERENCES assets(asset_id),
                    filename TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    sha256 TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    uploaded_by TEXT NOT NULL DEFAULT 'anonymous',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS issue_checklists (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    issue_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE,
                    position INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    completed INTEGER NOT NULL DEFAULT 0,
                    created_by TEXT NOT NULL DEFAULT 'anonymous',
                    completed_by TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    completed_at TEXT
                );

                CREATE TABLE IF NOT EXISTS issue_commits (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    issue_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE,
                    sha TEXT NOT NULL,
                    short_sha TEXT NOT NULL,
                    branch TEXT NOT NULL DEFAULT '',
                    author TEXT NOT NULL DEFAULT '',
                    committed_at TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    files_json TEXT NOT NULL DEFAULT '[]',
                    link_kind TEXT NOT NULL DEFAULT 'refs',
                    created_at TEXT NOT NULL,
                    UNIQUE (issue_number, sha)
                );

                CREATE TABLE IF NOT EXISTS saved_views (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    description TEXT NOT NULL DEFAULT '',
                    filters_json TEXT NOT NULL DEFAULT '{}',
                    sort_by TEXT NOT NULL DEFAULT 'number',
                    sort_order TEXT NOT NULL DEFAULT 'asc',
                    view_mode TEXT NOT NULL DEFAULT 'table',
                    group_by TEXT,
                    created_by TEXT NOT NULL DEFAULT 'anonymous',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS workspace_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    issue_number INTEGER,
                    actor TEXT NOT NULL DEFAULT 'anonymous',
                    summary TEXT NOT NULL DEFAULT '',
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS issues_fts USING fts5(
                    issue_number UNINDEXED,
                    number_text,
                    summary,
                    description_text,
                    comments_text,
                    attachments_text,
                    checklist_text,
                    labels_text,
                    scopes_text,
                    commits_text,
                    verifications_text,
                    reviews_text,
                    meta_text
                );

                CREATE TABLE IF NOT EXISTS search_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    query TEXT NOT NULL,
                    mode TEXT NOT NULL DEFAULT 'grouped',
                    regex INTEGER NOT NULL DEFAULT 0,
                    fuzzy INTEGER NOT NULL DEFAULT 0,
                    result_count INTEGER NOT NULL DEFAULT 0,
                    actor TEXT NOT NULL DEFAULT 'anonymous',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_search_history_created ON search_history(created_at DESC, id DESC);

                CREATE INDEX IF NOT EXISTS idx_issues_status ON issues(status);
                CREATE INDEX IF NOT EXISTS idx_issues_priority ON issues(priority);
                CREATE INDEX IF NOT EXISTS idx_issues_type ON issues(issue_type);
                CREATE INDEX IF NOT EXISTS idx_issues_assignee ON issues(assignee);
                CREATE INDEX IF NOT EXISTS idx_issues_archived ON issues(archived);
                CREATE INDEX IF NOT EXISTS idx_comments_issue ON comments(issue_number, id);
                CREATE INDEX IF NOT EXISTS idx_activity_issue ON activity_log(issue_number, id);
                CREATE INDEX IF NOT EXISTS idx_rel_source ON issue_relationships(source_number);
                CREATE INDEX IF NOT EXISTS idx_rel_target ON issue_relationships(target_number);
                CREATE INDEX IF NOT EXISTS idx_att_issue ON issue_attachments(issue_number, id);
                CREATE INDEX IF NOT EXISTS idx_att_comment ON issue_attachments(comment_id, id);
                CREATE INDEX IF NOT EXISTS idx_att_asset ON issue_attachments(asset_id);
                CREATE INDEX IF NOT EXISTS idx_checklist_issue ON issue_checklists(issue_number, position, id);
                CREATE INDEX IF NOT EXISTS idx_commits_issue ON issue_commits(issue_number, committed_at, id);
                CREATE INDEX IF NOT EXISTS idx_commits_sha ON issue_commits(sha);
                CREATE INDEX IF NOT EXISTS idx_workspace_events_id ON workspace_events(id);

                CREATE TABLE IF NOT EXISTS issue_reviews (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    issue_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE,
                    action TEXT NOT NULL,
                    actor TEXT NOT NULL DEFAULT 'anonymous',
                    note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_reviews_issue ON issue_reviews(issue_number, id);

                CREATE TABLE IF NOT EXISTS issue_verifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    issue_number INTEGER NOT NULL REFERENCES issues(number) ON DELETE CASCADE,
                    command TEXT NOT NULL,
                    exit_code INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    passed_count INTEGER,
                    failed_count INTEGER,
                    skipped_count INTEGER,
                    duration_ms INTEGER,
                    commit_sha TEXT,
                    excerpt TEXT NOT NULL DEFAULT '',
                    actor TEXT NOT NULL DEFAULT 'anonymous',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_verifications_issue ON issue_verifications(issue_number, id);

                CREATE TABLE IF NOT EXISTS issue_templates (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    description TEXT NOT NULL DEFAULT '',
                    issue_type TEXT NOT NULL DEFAULT 'task',
                    priority TEXT NOT NULL DEFAULT 'medium',
                    labels_json TEXT NOT NULL DEFAULT '[]',
                    summary_prefix TEXT NOT NULL DEFAULT '',
                    body_template TEXT NOT NULL DEFAULT '',
                    checklist_json TEXT NOT NULL DEFAULT '[]',
                    file_scopes_json TEXT NOT NULL DEFAULT '[]',
                    created_by TEXT NOT NULL DEFAULT 'anonymous',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
        )
        issue_cols = {
            r["name"] for r in cur.execute("PRAGMA table_info(issues);").fetchall()
        }
        if "parent_number" not in issue_cols:
            cur.execute("ALTER TABLE issues ADD COLUMN parent_number INTEGER;")
        if "claimed_by" not in issue_cols:
            cur.execute("ALTER TABLE issues ADD COLUMN claimed_by TEXT;")
        if "claimed_at" not in issue_cols:
            cur.execute("ALTER TABLE issues ADD COLUMN claimed_at TEXT;")
        for col_name, col_def in (
            ("claim_expires_at", "TEXT"),
            ("claim_heartbeat_at", "TEXT"),
            ("file_scopes_json", "TEXT NOT NULL DEFAULT '[]'"),
            ("review_state", "TEXT"),
            ("review_requested_by", "TEXT"),
            ("review_requested_at", "TEXT"),
            ("reviewed_by", "TEXT"),
            ("reviewed_at", "TEXT"),
            ("review_note", "TEXT"),
            ("remote_provider", "TEXT"),
            ("remote_repo", "TEXT"),
            ("remote_issue_number", "INTEGER"),
            ("remote_url", "TEXT"),
            ("remote_synced_at", "TEXT"),
        ):
            if col_name not in issue_cols:
                cur.execute(f"ALTER TABLE issues ADD COLUMN {col_name} {col_def};")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_issues_parent ON issues(parent_number);")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_issues_remote ON issues(remote_provider, remote_repo, remote_issue_number);")

        comment_cols = {
            r["name"] for r in cur.execute("PRAGMA table_info(comments);").fetchall()
        }
        for col_name in ("commit_sha", "git_branch", "release_tag", "release_status", "commit_url", "release_url"):
            if col_name not in comment_cols:
                cur.execute(f"ALTER TABLE comments ADD COLUMN {col_name} TEXT;")
        if "tags_json" not in comment_cols:
            cur.execute("ALTER TABLE comments ADD COLUMN tags_json TEXT NOT NULL DEFAULT '[]';")

        fts_cols = {
            r["name"] for r in cur.execute("PRAGMA table_info(issues_fts);").fetchall()
        }
        expected_fts_cols = {
            "issue_number",
            "number_text",
            "summary",
            "description_text",
            "comments_text",
            "attachments_text",
            "checklist_text",
            "labels_text",
            "scopes_text",
            "commits_text",
            "verifications_text",
            "reviews_text",
            "meta_text",
        }
        if not expected_fts_cols.issubset(fts_cols):
            cur.execute("DROP TABLE IF EXISTS issues_fts;")
            cur.execute(
                """
                CREATE VIRTUAL TABLE issues_fts USING fts5(
                    issue_number UNINDEXED,
                    number_text,
                    summary,
                    description_text,
                    comments_text,
                    attachments_text,
                    checklist_text,
                    labels_text,
                    scopes_text,
                    commits_text,
                    verifications_text,
                    reviews_text,
                    meta_text
                );
                """
            )
            for row in cur.execute("SELECT number FROM issues ORDER BY number ASC;").fetchall():
                self._sync_fts(cur, int(row["number"]))

        marker = self._provenance.get("marker") or {}
        meta_items = (
            ("app", PROVENANCE_APP_ID),
            ("marker", PROVENANCE_MARKER_TYPE),
            ("schema_version", str(marker.get("schema_version", PROVENANCE_SCHEMA_VERSION))),
            ("workspace_id", str(marker.get("workspace_id") or "")),
            ("created_at", str(marker.get("created_at") or utc_now_iso())),
            ("app_version", VERSION),
        )
        for k, v in meta_items:
            cur.execute(
                "INSERT OR IGNORE INTO itrack_meta (key, value) VALUES (?, ?);",
                (k, v),
            )

    def _begin_immediate(self) -> sqlite3.Cursor:
        cur = self._conn.cursor()
        cur.execute("BEGIN IMMEDIATE;")
        return cur

    def _ensure_issue_exists(self, cur: sqlite3.Cursor, number: int) -> sqlite3.Row:
        row = cur.execute("SELECT * FROM issues WHERE number = ?;", (number,)).fetchone()
        if row is None:
            raise NotFoundError(f"Issue #{number} not found.")
        return row

    def _ensure_labels_exist(self, cur: sqlite3.Cursor, label_names: Sequence[str], now: str) -> None:
        for name in label_names:
            cur.execute(
                "INSERT OR IGNORE INTO labels (name, color, created_at) VALUES (?, '#3b82f6', ?);",
                (name, now),
            )

    def _set_issue_labels(self, cur: sqlite3.Cursor, issue_number: int, label_names: Sequence[str], now: str) -> None:
        self._ensure_labels_exist(cur, label_names, now)
        cur.execute("DELETE FROM issue_labels WHERE issue_number = ?;", (issue_number,))
        for name in label_names:
            cur.execute(
                "INSERT OR IGNORE INTO issue_labels (issue_number, label_name) VALUES (?, ?);",
                (issue_number, name),
            )

    def _get_issue_labels(self, cur: sqlite3.Cursor, issue_number: int) -> list[str]:
        rows = cur.execute(
            "SELECT label_name FROM issue_labels WHERE issue_number = ?;",
            (issue_number,),
        ).fetchall()
        names = [r["label_name"] for r in rows]
        return sorted(names, key=lambda s: (s.lower(), s))

    def _log_activity(
        self,
        cur: sqlite3.Cursor,
        issue_number: int,
        event_type: str,
        actor: str | None,
        summary: str,
        changes: list[dict[str, Any]] | None = None,
        created_at: str | None = None,
    ) -> None:
        actor_clean = _clean_actor(actor)
        ts = created_at or utc_now_iso()
        cur.execute(
            """
            INSERT INTO activity_log (issue_number, event_type, actor, summary, changes_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (issue_number, event_type, actor_clean, summary, json.dumps(changes or []), ts),
        )

    def _record_workspace_event(
        self,
        cur: sqlite3.Cursor,
        event_type: str,
        issue_number: int | None,
        actor: str | None,
        summary: str,
        payload: dict[str, Any] | None = None,
        created_at: str | None = None,
    ) -> None:
        actor_clean = _clean_actor(actor)
        ts = created_at or utc_now_iso()
        cur.execute(
            """
            INSERT INTO workspace_events (event_type, issue_number, actor, summary, payload_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (event_type, issue_number, actor_clean, summary, json.dumps(payload or {}), ts),
        )

    def _check_blocking_cycle_cur(
        self,
        cur: sqlite3.Cursor,
        blocker_num: int,
        blocked_num: int,
    ) -> None:
        """Raise ConflictError if adding edge `blocker_num blocks blocked_num` creates a cycle."""
        if blocker_num == blocked_num:
            raise ConflictError(
                f"Adding blocking edge #{blocker_num} -> #{blocked_num} would create a dependency cycle.",
                code="dependency_cycle",
            )
        rows = cur.execute(
            "SELECT source_number, relation_type, target_number FROM issue_relationships WHERE relation_type IN ('blocks', 'blocked_by');"
        ).fetchall()
        adj: dict[int, set[int]] = {}
        for r in rows:
            src = int(r["source_number"])
            tgt = int(r["target_number"])
            if r["relation_type"] == "blocks":
                adj.setdefault(src, set()).add(tgt)
            else:
                adj.setdefault(tgt, set()).add(src)
        # Check if blocker_num is already reachable from blocked_num
        stack = [blocked_num]
        visited: set[int] = set()
        while stack:
            curr = stack.pop()
            if curr == blocker_num:
                raise ConflictError(
                    f"Adding blocking relationship (#{blocker_num} blocks #{blocked_num}) would create a dependency cycle.",
                    code="dependency_cycle",
                )
            if curr in visited:
                continue
            visited.add(curr)
            for nxt in adj.get(curr, ()):
                if nxt not in visited:
                    stack.append(nxt)

    def _validate_parent_assignment_cur(
        self,
        cur: sqlite3.Cursor,
        child_num: int | None,
        parent_num: int,
    ) -> None:
        """Validate parent exists and assigning `parent_num` to `child_num` introduces no hierarchy cycle."""
        self._ensure_issue_exists(cur, parent_num)
        if child_num is None:
            return
        if parent_num == child_num:
            raise ConflictError(
                f"Issue #{child_num} cannot be its own parent.",
                code="hierarchy_cycle",
            )
        seen: set[int] = {child_num}
        curr: int | None = parent_num
        while curr is not None:
            if curr in seen:
                raise ConflictError(
                    f"Setting parent #{parent_num} on issue #{child_num} would create a hierarchy cycle.",
                    code="hierarchy_cycle",
                )
            seen.add(curr)
            row = cur.execute("SELECT parent_number FROM issues WHERE number = ?;", (curr,)).fetchone()
            if row is None or row["parent_number"] is None:
                break
            curr = int(row["parent_number"])

    def _is_issue_ready_cur(self, cur: sqlite3.Cursor, row: sqlite3.Row) -> bool:
        if bool(row["archived"]) or row["status"] != "open" or row["issue_type"] == SINGLETON_REPO_TYPE:
            return False
        num = int(row["number"])
        blocker = cur.execute(
            """
            SELECT 1
            FROM issue_relationships r
            JOIN issues b ON b.number = (
                CASE WHEN r.relation_type = 'blocked_by' THEN r.target_number ELSE r.source_number END
            )
            WHERE (
                (r.source_number = ? AND r.relation_type = 'blocked_by')
                OR (r.target_number = ? AND r.relation_type = 'blocks')
            )
            AND b.archived = 0
            AND b.status NOT IN ('resolved', 'closed', 'canceled')
            LIMIT 1;
            """,
            (num, num),
        ).fetchone()
        return blocker is None

    def _get_checklist_progress_cur(self, cur: sqlite3.Cursor, number: int) -> dict[str, Any]:
        row = cur.execute(
            """
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN completed = 1 THEN 1 ELSE 0 END) AS done
            FROM issue_checklists
            WHERE issue_number = ?;
            """,
            (number,),
        ).fetchone()
        total = int(row["total"] or 0)
        done = int(row["done"] or 0)
        pct = round((done / total) * 100.0, 1) if total else 0.0
        return {"done": done, "total": total, "pct": pct}

    @staticmethod
    def _row_to_checklist_item(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": int(row["id"]),
            "issue_number": int(row["issue_number"]),
            "position": int(row["position"]),
            "title": row["title"],
            "completed": bool(row["completed"]),
            "created_by": row["created_by"],
            "completed_by": row["completed_by"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "completed_at": row["completed_at"],
        }

    def _list_checklist_cur(self, cur: sqlite3.Cursor, number: int) -> list[dict[str, Any]]:
        rows = cur.execute(
            "SELECT * FROM issue_checklists WHERE issue_number = ? ORDER BY position ASC, id ASC;",
            (number,),
        ).fetchall()
        return [self._row_to_checklist_item(r) for r in rows]

    @staticmethod
    def _row_to_commit(row: sqlite3.Row) -> dict[str, Any]:
        try:
            files = json.loads(row["files_json"] or "[]")
        except (TypeError, ValueError):
            files = []
        return {
            "id": int(row["id"]),
            "issue_number": int(row["issue_number"]),
            "sha": row["sha"],
            "short_sha": row["short_sha"],
            "branch": row["branch"],
            "author": row["author"],
            "committed_at": row["committed_at"],
            "subject": row["subject"],
            "files": files if isinstance(files, list) else [],
            "link_kind": row["link_kind"],
            "created_at": row["created_at"],
        }

    def _list_commits_cur(self, cur: sqlite3.Cursor, number: int) -> list[dict[str, Any]]:
        rows = cur.execute(
            "SELECT * FROM issue_commits WHERE issue_number = ? ORDER BY committed_at DESC, id DESC;",
            (number,),
        ).fetchall()
        return [self._row_to_commit(r) for r in rows]

    def _list_subissues_cur(self, cur: sqlite3.Cursor, parent_num: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        rows = cur.execute(
            "SELECT * FROM issues WHERE parent_number = ? ORDER BY number ASC;",
            (parent_num,),
        ).fetchall()
        items = [self._row_to_issue_summary(cur, r) for r in rows]
        total = len(items)
        done = sum(1 for it in items if it["status"] in DONE_STATUSES)
        pct = round((done / total) * 100.0, 1) if total else 0.0
        return items, {"done": done, "total": total, "pct": pct}

    def _sync_fts(self, cur: sqlite3.Cursor, issue_number: int) -> None:
        issue = cur.execute(
            """
            SELECT number, summary, description_text, description_images_json,
                   status, priority, issue_type, assignee, reporter, milestone,
                   file_scopes_json, remote_provider, remote_repo, remote_issue_number, remote_url
            FROM issues WHERE number = ?;
            """,
            (issue_number,),
        ).fetchone()
        cur.execute("DELETE FROM issues_fts WHERE issue_number = ?;", (issue_number,))
        if issue is None:
            return
        comment_rows = cur.execute(
            """
            SELECT body_text, images_json, commit_sha, git_branch, release_tag, tags_json, author
            FROM comments WHERE issue_number = ? ORDER BY id ASC;
            """,
            (issue_number,),
        ).fetchall()
        comment_parts: list[str] = []
        for r in comment_rows:
            if r["body_text"]:
                comment_parts.append(str(r["body_text"]))
            if r["commit_sha"]:
                comment_parts.append(str(r["commit_sha"]))
            if r["git_branch"]:
                comment_parts.append(str(r["git_branch"]))
            if r["release_tag"]:
                comment_parts.append(str(r["release_tag"]))
            if r["author"]:
                comment_parts.append(str(r["author"]))
            for tg in json.loads(r["tags_json"] or "[]"):
                if tg:
                    comment_parts.append(str(tg))
        comments_text = " ".join(comment_parts)

        att_parts: list[str] = []
        att_rows = cur.execute(
            "SELECT filename, description FROM issue_attachments WHERE issue_number = ? ORDER BY id ASC;",
            (issue_number,),
        ).fetchall()
        for arow in att_rows:
            if arow["filename"]:
                att_parts.append(str(arow["filename"]))
            if arow["description"]:
                att_parts.append(str(arow["description"]))

        inline_asset_ids: set[str] = set()
        for img in json.loads(issue["description_images_json"] or "[]"):
            if img.get("alt"):
                att_parts.append(str(img["alt"]))
            if img.get("asset_id"):
                inline_asset_ids.add(str(img["asset_id"]))
        for crow in comment_rows:
            for img in json.loads(crow["images_json"] or "[]"):
                if img.get("alt"):
                    att_parts.append(str(img["alt"]))
                if img.get("asset_id"):
                    inline_asset_ids.add(str(img["asset_id"]))

        if inline_asset_ids:
            placeholders = ", ".join("?" for _ in inline_asset_ids)
            asset_rows = cur.execute(
                f"SELECT original_filename FROM assets WHERE asset_id IN ({placeholders});",
                list(inline_asset_ids),
            ).fetchall()
            for ar in asset_rows:
                if ar["original_filename"]:
                    att_parts.append(str(ar["original_filename"]))

        attachments_text = " ".join(part for part in att_parts if part)

        checklist_rows = cur.execute(
            "SELECT title FROM issue_checklists WHERE issue_number = ? ORDER BY position ASC, id ASC;",
            (issue_number,),
        ).fetchall()
        checklist_text = " ".join(str(r["title"]) for r in checklist_rows if r["title"])

        label_rows = cur.execute(
            "SELECT label_name FROM issue_labels WHERE issue_number = ? ORDER BY label_name ASC;",
            (issue_number,),
        ).fetchall()
        labels_text = " ".join(str(r["label_name"]) for r in label_rows if r["label_name"])

        scopes_list = json.loads(issue["file_scopes_json"] or "[]")
        scopes_text = " ".join(str(s) for s in scopes_list if s)

        commit_rows = cur.execute(
            "SELECT sha, short_sha, branch, author, subject, files_json FROM issue_commits WHERE issue_number = ? ORDER BY id ASC;",
            (issue_number,),
        ).fetchall()
        commit_parts: list[str] = []
        for cm in commit_rows:
            for fld in ("sha", "short_sha", "branch", "author", "subject"):
                if cm[fld]:
                    commit_parts.append(str(cm[fld]))
            for fp in json.loads(cm["files_json"] or "[]"):
                if fp:
                    commit_parts.append(str(fp))
        commits_text = " ".join(commit_parts)

        ver_rows = cur.execute(
            "SELECT command, status, commit_sha, excerpt, actor FROM issue_verifications WHERE issue_number = ? ORDER BY id ASC;",
            (issue_number,),
        ).fetchall()
        ver_parts: list[str] = []
        for vr in ver_rows:
            for fld in ("command", "status", "commit_sha", "excerpt", "actor"):
                if vr[fld]:
                    ver_parts.append(str(vr[fld]))
        verifications_text = " ".join(ver_parts)

        rev_rows = cur.execute(
            "SELECT action, actor, note FROM issue_reviews WHERE issue_number = ? ORDER BY id ASC;",
            (issue_number,),
        ).fetchall()
        rev_parts: list[str] = []
        for rv in rev_rows:
            for fld in ("action", "actor", "note"):
                if rv[fld]:
                    rev_parts.append(str(rv[fld]))
        reviews_text = " ".join(rev_parts)

        meta_parts: list[str] = []
        for fld in ("status", "priority", "issue_type", "assignee", "reporter", "milestone", "remote_provider", "remote_repo", "remote_url"):
            if issue[fld]:
                meta_parts.append(str(issue[fld]))
        if issue["remote_issue_number"] is not None:
            meta_parts.append(f"#{issue['remote_issue_number']} {issue['remote_issue_number']}")
        meta_text = " ".join(meta_parts)

        number_text = f"#{issue['number']} {issue['number']}"
        cur.execute(
            """
            INSERT INTO issues_fts (
                issue_number, number_text, summary, description_text, comments_text, attachments_text,
                checklist_text, labels_text, scopes_text, commits_text, verifications_text, reviews_text, meta_text
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                issue_number,
                number_text,
                issue["summary"],
                issue["description_text"],
                comments_text,
                attachments_text,
                checklist_text,
                labels_text,
                scopes_text,
                commits_text,
                verifications_text,
                reviews_text,
                meta_text,
            ),
        )

    def _collect_issue_asset_ids(self, cur: sqlite3.Cursor, issue_number: int) -> set[str]:
        ids: set[str] = set()
        row = cur.execute(
            "SELECT description_images_json FROM issues WHERE number = ?;",
            (issue_number,),
        ).fetchone()
        if row:
            for img in json.loads(row["description_images_json"] or "[]"):
                if img.get("asset_id"):
                    ids.add(str(img["asset_id"]))
        crows = cur.execute(
            "SELECT images_json FROM comments WHERE issue_number = ?;",
            (issue_number,),
        ).fetchall()
        for crow in crows:
            for img in json.loads(crow["images_json"] or "[]"):
                if img.get("asset_id"):
                    ids.add(str(img["asset_id"]))
        arows = cur.execute(
            "SELECT asset_id FROM issue_attachments WHERE issue_number = ?;",
            (issue_number,),
        ).fetchall()
        for arow in arows:
            if arow["asset_id"]:
                ids.add(str(arow["asset_id"]))
        return ids

    def _cleanup_candidate_assets(self, cur: sqlite3.Cursor, candidate_ids: set[str]) -> list[Path]:
        if not candidate_ids:
            return []
        # Match only local root-relative `/api/assets/<id>` refs (never `https://evil.com/api/assets/<id>`).
        asset_ref_re = re.compile(r'(?:^|["\'\s(=])/api/assets/([A-Za-z0-9._-]+)')
        still_referenced: set[str] = set()
        for row in cur.execute("SELECT description, description_images_json FROM issues;").fetchall():
            for img in json.loads(row["description_images_json"] or "[]"):
                if img.get("asset_id"):
                    still_referenced.add(str(img["asset_id"]))
            for m in asset_ref_re.findall(str(row["description"] or "")):
                still_referenced.add(m)
        for row in cur.execute("SELECT body, images_json FROM comments;").fetchall():
            for img in json.loads(row["images_json"] or "[]"):
                if img.get("asset_id"):
                    still_referenced.add(str(img["asset_id"]))
            for m in asset_ref_re.findall(str(row["body"] or "")):
                still_referenced.add(m)
        for row in cur.execute("SELECT asset_id FROM issue_attachments;").fetchall():
            if row["asset_id"]:
                still_referenced.add(str(row["asset_id"]))
        try:
            for row in cur.execute("SELECT body_template FROM issue_templates;").fetchall():
                for m in asset_ref_re.findall(str(row["body_template"] or "")):
                    still_referenced.add(m)
        except sqlite3.Error:
            pass
        to_delete = candidate_ids - still_referenced
        paths_to_unlink: list[Path] = []
        for aid in to_delete:
            cur.execute("DELETE FROM assets WHERE asset_id = ?;", (aid,))
            if _ASSET_ID_SAFE_RE.match(aid):
                paths_to_unlink.append(self._assets_dir / aid)
        return paths_to_unlink

    def _unlink_paths(self, paths: Sequence[Path]) -> None:
        for p in paths:
            try:
                if p.exists() and p.is_file():
                    p.unlink()
            except OSError:
                pass

    def _resolve_asset_paths(self, asset_id: str | None) -> tuple[str | None, str | None]:
        aid = (asset_id or "").strip()
        if not aid or not _ASSET_ID_SAFE_RE.match(aid):
            return None, None
        candidate = (self._assets_dir / aid).resolve()
        return str(candidate), candidate.as_uri()

    def _enrich_image_list(self, raw_images: Any) -> list[dict[str, Any]]:
        if not isinstance(raw_images, list):
            return []
        enriched: list[dict[str, Any]] = []
        for item in raw_images:
            if not isinstance(item, dict):
                continue
            entry = dict(item)
            src = str(entry.get("src") or "").strip()
            aid = str(entry.get("asset_id") or "").strip() or None
            if aid is None and src.startswith("/api/assets/"):
                cand = src.removeprefix("/api/assets/").split("?", 1)[0].split("#", 1)[0].strip()
                if cand and _ASSET_ID_SAFE_RE.match(cand):
                    aid = cand
                    entry["asset_id"] = aid
            local_path, file_url = self._resolve_asset_paths(aid)
            entry["local_path"] = local_path
            entry["file_url"] = file_url
            if src.startswith(("http://", "https://")):
                entry.setdefault("http_url", src)
            else:
                entry.setdefault("http_url", None)
            enriched.append(entry)
        return enriched

    def _row_to_attachment(self, row: sqlite3.Row) -> dict[str, Any]:
        att_id = int(row["id"])
        issue_num = int(row["issue_number"])
        cid = int(row["comment_id"]) if row["comment_id"] is not None else None
        aid = row["asset_id"]
        local_path, file_url = self._resolve_asset_paths(aid)
        return {
            "id": att_id,
            "issue_number": issue_num,
            "comment_id": cid,
            "scope": "comment" if cid is not None else "issue",
            "asset_id": aid,
            "filename": row["filename"],
            "mime_type": row["mime_type"],
            "size_bytes": int(row["size_bytes"]),
            "sha256": row["sha256"],
            "description": row["description"],
            "uploaded_by": row["uploaded_by"],
            "url": f"/api/assets/{aid}",
            "download_url": f"/api/issues/{issue_num}/attachments/{att_id}/download",
            "local_path": local_path,
            "file_url": file_url,
            "http_url": None,
            "created_at": row["created_at"],
        }

    def _list_attachments_cur(
        self,
        cur: sqlite3.Cursor,
        issue_number: int,
        *,
        comment_id: int | None = None,
    ) -> list[dict[str, Any]]:
        if comment_id is not None:
            rows = cur.execute(
                "SELECT * FROM issue_attachments WHERE issue_number = ? AND comment_id = ? ORDER BY id ASC;",
                (issue_number, comment_id),
            ).fetchall()
        else:
            rows = cur.execute(
                "SELECT * FROM issue_attachments WHERE issue_number = ? ORDER BY id ASC;",
                (issue_number,),
            ).fetchall()
        return [self._row_to_attachment(r) for r in rows]

    def _row_to_issue_summary(self, cur: sqlite3.Cursor, row: sqlite3.Row) -> dict[str, Any]:
        num = int(row["number"])
        labels = self._get_issue_labels(cur, num)
        comment_count = cur.execute(
            "SELECT COUNT(*) AS cnt FROM comments WHERE issue_number = ?;",
            (num,),
        ).fetchone()["cnt"]
        attachment_count = cur.execute(
            "SELECT COUNT(*) AS cnt FROM issue_attachments WHERE issue_number = ?;",
            (num,),
        ).fetchone()["cnt"]
        row_cols = set(row.keys())
        parent_num = row["parent_number"] if "parent_number" in row_cols else None
        claimed_by = row["claimed_by"] if "claimed_by" in row_cols else None
        claimed_at = row["claimed_at"] if "claimed_at" in row_cols else None
        claim_expires_at = row["claim_expires_at"] if "claim_expires_at" in row_cols else None
        claim_heartbeat_at = row["claim_heartbeat_at"] if "claim_heartbeat_at" in row_cols else None
        now_iso = utc_now_iso()
        claim_is_stale = bool(
            claimed_by
            and claim_expires_at
            and row["status"] == "in_progress"
            and str(claim_expires_at) <= now_iso
        )
        file_scopes: list[str] = []
        if "file_scopes_json" in row_cols:
            try:
                file_scopes = json.loads(row["file_scopes_json"] or "[]")
            except json.JSONDecodeError:
                file_scopes = []
        review_state = row["review_state"] if "review_state" in row_cols else None
        remote_provider = row["remote_provider"] if "remote_provider" in row_cols else None
        remote_repo = row["remote_repo"] if "remote_repo" in row_cols else None
        remote_num = row["remote_issue_number"] if "remote_issue_number" in row_cols else None
        remote_url = row["remote_url"] if "remote_url" in row_cols else None
        remote_synced_at = row["remote_synced_at"] if "remote_synced_at" in row_cols else None
        remote_link = (
            {
                "provider": remote_provider,
                "repo": remote_repo,
                "number": int(remote_num) if remote_num is not None else None,
                "remote_issue_number": int(remote_num) if remote_num is not None else None,
                "url": remote_url,
                "synced_at": remote_synced_at,
            }
            if remote_provider and remote_repo
            else None
        )
        return {
            "number": num,
            "display_id": f"#{num}",
            "summary": row["summary"],
            "description": row["description"],
            "description_text": row["description_text"],
            "description_images": self._enrich_image_list(json.loads(row["description_images_json"] or "[]")),
            "status": row["status"],
            "priority": row["priority"],
            "issue_type": row["issue_type"],
            "labels": labels,
            "assignee": row["assignee"],
            "reporter": row["reporter"],
            "milestone": row["milestone"],
            "due_date": row["due_date"],
            "archived": bool(row["archived"]),
            "cloned_from": row["cloned_from"],
            "parent_number": int(parent_num) if parent_num is not None else None,
            "claimed_by": claimed_by,
            "claimed_at": claimed_at,
            "claim_expires_at": claim_expires_at,
            "claim_heartbeat_at": claim_heartbeat_at,
            "claim_is_stale": claim_is_stale,
            "is_claim_stale": claim_is_stale,
            "file_scopes": file_scopes,
            "review_state": review_state,
            "review_requested_by": row["review_requested_by"] if "review_requested_by" in row_cols else None,
            "review_requested_at": row["review_requested_at"] if "review_requested_at" in row_cols else None,
            "reviewed_by": row["reviewed_by"] if "reviewed_by" in row_cols else None,
            "reviewed_at": row["reviewed_at"] if "reviewed_at" in row_cols else None,
            "review_note": row["review_note"] if "review_note" in row_cols else None,
            "remote_link": remote_link,
            "is_ready": self._is_issue_ready_cur(cur, row),
            "checklist_progress": self._get_checklist_progress_cur(cur, num),
            "comment_count": int(comment_count),
            "attachment_count": int(attachment_count),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "closed_at": row["closed_at"],
        }

    def _list_relationships_cur(self, cur: sqlite3.Cursor, number: int) -> list[dict[str, Any]]:
        rows = cur.execute(
            """
            SELECT r.id, r.source_number, r.relation_type, r.target_number, r.created_at,
                   s.summary AS source_summary, s.status AS source_status,
                   t.summary AS target_summary, t.status AS target_status
            FROM issue_relationships r
            JOIN issues s ON s.number = r.source_number
            JOIN issues t ON t.number = r.target_number
            WHERE r.source_number = ? OR r.target_number = ?
            ORDER BY r.id ASC;
            """,
            (number, number),
        ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            if r["source_number"] == number:
                other_num = int(r["target_number"])
                out.append(
                    {
                        "id": int(r["id"]),
                        "source_number": number,
                        "relation_type": r["relation_type"],
                        "target_number": other_num,
                        "target_display_id": f"#{other_num}",
                        "target_summary": r["target_summary"],
                        "target_status": r["target_status"],
                        "direction": "outbound",
                        "created_at": r["created_at"],
                    }
                )
            else:
                other_num = int(r["source_number"])
                inv = INVERSE_RELATIONSHIP_MAP.get(r["relation_type"], r["relation_type"])
                out.append(
                    {
                        "id": int(r["id"]),
                        "source_number": number,
                        "relation_type": inv,
                        "target_number": other_num,
                        "target_display_id": f"#{other_num}",
                        "target_summary": r["source_summary"],
                        "target_status": r["source_status"],
                        "direction": "inbound",
                        "created_at": r["created_at"],
                    }
                )
        return out

    def _row_to_comment(
        self,
        row: sqlite3.Row,
        *,
        cur: sqlite3.Cursor | None = None,
        attachments: list[dict[str, Any]] | None = None,
        issue_meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        cid = int(row["id"])
        issue_num = int(row["issue_number"])
        att_list = attachments
        if att_list is None:
            if cur is not None:
                att_list = self._list_attachments_cur(cur, issue_num, comment_id=cid)
            else:
                att_list = []
        row_cols = set(row.keys())
        raw_tags: list[str] = []
        if "tags_json" in row_cols:
            try:
                raw_tags = json.loads(row["tags_json"] or "[]")
            except json.JSONDecodeError:
                raw_tags = []
        out: dict[str, Any] = {
            "id": cid,
            "display_id": format_comment_display_id(cid),
            "permalink": f"#/issues/{issue_num}#comment-{cid}",
            "issue_number": issue_num,
            "author": row["author"],
            "body": row["body"],
            "body_text": row["body_text"],
            "images": self._enrich_image_list(json.loads(row["images_json"] or "[]")),
            "attachments": att_list,
            "tags": raw_tags,
            "is_edited": bool(row["is_edited"]),
            "commit_sha": row["commit_sha"],
            "git_branch": row["git_branch"],
            "release_tag": row["release_tag"],
            "release_status": row["release_status"],
            "commit_url": row["commit_url"],
            "release_url": row["release_url"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        if issue_meta is not None:
            out.update(issue_meta)
        return out

    def _list_comments_cur(self, cur: sqlite3.Cursor, number: int) -> list[dict[str, Any]]:
        rows = cur.execute(
            "SELECT * FROM comments WHERE issue_number = ? ORDER BY id ASC;",
            (number,),
        ).fetchall()
        return [self._row_to_comment(r, cur=cur) for r in rows]

    def _get_activity_cur(self, cur: sqlite3.Cursor, number: int) -> list[dict[str, Any]]:
        rows = cur.execute(
            "SELECT * FROM activity_log WHERE issue_number = ? ORDER BY id ASC;",
            (number,),
        ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "issue_number": int(r["issue_number"]),
                "event_type": r["event_type"],
                "actor": r["actor"],
                "summary": r["summary"],
                "changes": json.loads(r["changes_json"] or "[]"),
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def _list_reviews_cur(self, cur: sqlite3.Cursor, number: int) -> list[dict[str, Any]]:
        rows = cur.execute(
            "SELECT * FROM issue_reviews WHERE issue_number = ? ORDER BY id ASC;",
            (number,),
        ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "issue_number": int(r["issue_number"]),
                "action": r["action"],
                "actor": r["actor"],
                "note": r["note"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def _list_verifications_cur(self, cur: sqlite3.Cursor, number: int) -> list[dict[str, Any]]:
        rows = cur.execute(
            "SELECT * FROM issue_verifications WHERE issue_number = ? ORDER BY id ASC;",
            (number,),
        ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "issue_number": int(r["issue_number"]),
                "command": r["command"],
                "exit_code": int(r["exit_code"]),
                "status": r["status"],
                "passed_count": r["passed_count"],
                "failed_count": r["failed_count"],
                "skipped_count": r["skipped_count"],
                "duration_ms": r["duration_ms"],
                "commit_sha": r["commit_sha"],
                "excerpt": r["excerpt"],
                "actor": r["actor"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def _build_issue_detail(self, cur: sqlite3.Cursor, row: sqlite3.Row) -> dict[str, Any]:
        num = int(row["number"])
        detail = self._row_to_issue_summary(cur, row)
        detail["relationships"] = self._list_relationships_cur(cur, num)
        detail["attachments"] = self._list_attachments_cur(cur, num)
        detail["comments"] = self._list_comments_cur(cur, num)
        detail["activity"] = self._get_activity_cur(cur, num)
        detail["checklist"] = self._list_checklist_cur(cur, num)
        subissues, subissue_progress = self._list_subissues_cur(cur, num)
        detail["subissues"] = subissues
        detail["subissue_progress"] = subissue_progress
        detail["commits"] = self._list_commits_cur(cur, num)
        detail["reviews"] = self._list_reviews_cur(cur, num)
        verifications = self._list_verifications_cur(cur, num)
        detail["verifications"] = verifications
        detail["latest_verification"] = verifications[-1] if verifications else None
        all_images: list[dict[str, Any]] = list(detail.get("description_images") or [])
        for c in detail["comments"]:
            all_images.extend(c.get("images") or [])
        detail["before_after_pairs"] = detect_before_after_pairs(all_images)
        return detail

    # ------------------------------------------------------------------
    # Assets & First-Class Attachments
    # ------------------------------------------------------------------
    def save_asset(
        self,
        content: bytes,
        filename: str,
        mime_type: str | None = None,
        alt: str = "",
        *,
        allow_any_file: bool = False,
    ) -> dict[str, Any]:
        if not content:
            raise ValidationError(
                "Attachment content cannot be empty." if allow_any_file else "Image asset content cannot be empty."
            )
        fallback_name = "attachment.bin" if allow_any_file else "image.png"
        clean_filename = sanitize_attachment_filename(filename if filename else fallback_name)
        if allow_any_file:
            mime, safe_ext = _detect_attachment_mime(content, clean_filename, mime_type)
        else:
            mime, safe_ext = _detect_image_mime(content, clean_filename, mime_type)
        asset_id = f"{uuid.uuid4().hex}{safe_ext}"
        sha256 = hashlib.sha256(content).hexdigest()
        size_bytes = len(content)
        now = utc_now_iso()
        dest = self._assets_dir / asset_id
        written = False
        with self._lock:
            cur = self._begin_immediate()
            try:
                dest.write_bytes(content)
                written = True
                cur.execute(
                    """
                    INSERT INTO assets (asset_id, original_filename, mime_type, size_bytes, sha256, alt, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    (asset_id, clean_filename, mime, size_bytes, sha256, alt or "", now),
                )
                cur.execute("COMMIT;")
            except Exception:
                cur.execute("ROLLBACK;")
                if written and dest.exists():
                    try:
                        dest.unlink()
                    except OSError:
                        pass
                raise
        local_path, file_url = self._resolve_asset_paths(asset_id)
        return {
            "asset_id": asset_id,
            "url": f"/api/assets/{asset_id}",
            "local_path": local_path,
            "file_url": file_url,
            "http_url": None,
            "original_filename": clean_filename,
            "mime_type": mime,
            "size_bytes": size_bytes,
            "sha256": sha256,
            "alt": alt or "",
        }

    def delete_orphan_assets(self, asset_ids: Sequence[str]) -> list[str]:
        ids = {str(aid).strip() for aid in asset_ids if aid}
        if not ids:
            return []
        paths_to_unlink: list[Path] = []
        deleted_ids: list[str] = []
        with self._lock:
            cur = self._begin_immediate()
            try:
                ph = ", ".join("?" for _ in ids)
                existing_before = {
                    str(r["asset_id"])
                    for r in cur.execute(
                        f"SELECT asset_id FROM assets WHERE asset_id IN ({ph});",
                        list(ids),
                    ).fetchall()
                }
                paths_to_unlink = self._cleanup_candidate_assets(cur, ids)
                existing_after = {
                    str(r["asset_id"])
                    for r in cur.execute(
                        f"SELECT asset_id FROM assets WHERE asset_id IN ({ph});",
                        list(ids),
                    ).fetchall()
                }
                deleted_ids = sorted(existing_before - existing_after)
                cur.execute("COMMIT;")
            except Exception:
                cur.execute("ROLLBACK;")
                raise
        self._unlink_paths(paths_to_unlink)
        return deleted_ids

    def add_attachment(
        self,
        issue_number: int | str,
        content: bytes,
        filename: str,
        *,
        mime_type: str | None = None,
        description: str = "",
        comment_id: int | str | None = None,
        allow_secrets: bool = False,
        redact_secrets: bool = False,
        actor: str | None = None,
    ) -> dict[str, Any]:
        from .secrets_guard import enforce_secrets_policy

        num = parse_issue_number(issue_number)
        clean_filename = sanitize_attachment_filename(filename)
        if not content:
            raise ValidationError("Attachment content cannot be empty.")
        cid = parse_comment_id(comment_id) if comment_id is not None else None
        actor_clean = _clean_actor(actor)
        clean_desc = validate_optional_text(description) or ""
        mime, safe_ext = _detect_attachment_mime(content, clean_filename, mime_type)

        scan_fields: dict[str, str | None] = {"attachment.description": clean_desc}
        is_text_att = (
            len(content) <= 512 * 1024
            and b"\x00" not in content
            and not mime.startswith(("image/", "audio/", "video/", "font/"))
        )
        decoded_text: str | None = None
        if is_text_att:
            try:
                decoded_text = content.decode("utf-8")
                scan_fields[f"attachment:{clean_filename}"] = decoded_text
            except UnicodeDecodeError:
                decoded_text = None
        checked_fields, _ = enforce_secrets_policy(
            scan_fields,
            allow_secrets=allow_secrets,
            redact_secrets=redact_secrets,
        )
        clean_desc = checked_fields.get("attachment.description") or ""
        if redact_secrets and decoded_text is not None:
            new_txt = checked_fields.get(f"attachment:{clean_filename}")
            if new_txt is not None:
                content = new_txt.encode("utf-8")

        sha256 = hashlib.sha256(content).hexdigest()
        size_bytes = len(content)
        asset_id = f"{uuid.uuid4().hex}{safe_ext}"
        now = utc_now_iso()
        dest = self._assets_dir / asset_id
        written = False

        with self._lock:
            cur = self._begin_immediate()
            try:
                self._ensure_issue_exists(cur, num)
                if cid is not None:
                    crow = cur.execute(
                        "SELECT id FROM comments WHERE id = ? AND issue_number = ?;",
                        (cid, num),
                    ).fetchone()
                    if crow is None:
                        raise NotFoundError(f"Comment #{cid} on issue #{num} not found.")

                dest.write_bytes(content)
                written = True
                cur.execute(
                    """
                    INSERT INTO assets (asset_id, original_filename, mime_type, size_bytes, sha256, alt, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    (asset_id, clean_filename, mime, size_bytes, sha256, clean_desc, now),
                )
                cur.execute(
                    """
                    INSERT INTO issue_attachments (
                        issue_number, comment_id, asset_id, filename, mime_type,
                        size_bytes, sha256, description, uploaded_by, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (num, cid, asset_id, clean_filename, mime, size_bytes, sha256, clean_desc, actor_clean, now),
                )
                att_id = int(cur.lastrowid or 0)
                cur.execute("UPDATE issues SET updated_at = ? WHERE number = ?;", (now, num))
                summary_msg = (
                    f"Attachment '{clean_filename}' added to comment #{cid}"
                    if cid is not None
                    else f"Attachment '{clean_filename}' added"
                )
                self._log_activity(
                    cur,
                    num,
                    "attachment_added",
                    actor_clean,
                    summary_msg,
                    [{"field": "attachment", "old": None, "new": clean_filename}],
                    created_at=now,
                )
                self._sync_fts(cur, num)
                self._record_workspace_event(
                    cur,
                    "attachment_added",
                    num,
                    actor_clean,
                    summary_msg,
                    {"attachment_id": att_id, "filename": clean_filename},
                    created_at=now,
                )
                row = cur.execute("SELECT * FROM issue_attachments WHERE id = ?;", (att_id,)).fetchone()
                result = self._row_to_attachment(row)
                cur.execute("COMMIT;")
                return result
            except Exception:
                cur.execute("ROLLBACK;")
                if written and dest.exists():
                    try:
                        dest.unlink()
                    except OSError:
                        pass
                raise

    def list_attachments(
        self,
        issue_number: int | str,
        *,
        comment_id: int | str | None = None,
    ) -> list[dict[str, Any]]:
        num = parse_issue_number(issue_number)
        cid = parse_comment_id(comment_id) if comment_id is not None else None
        with self._lock:
            cur = self._conn.cursor()
            self._ensure_issue_exists(cur, num)
            if cid is not None:
                crow = cur.execute(
                    "SELECT id FROM comments WHERE id = ? AND issue_number = ?;",
                    (cid, num),
                ).fetchone()
                if crow is None:
                    raise NotFoundError(f"Comment #{cid} on issue #{num} not found.")
            return self._list_attachments_cur(cur, num, comment_id=cid)

    def get_attachment(self, issue_number: int | str, attachment_id: int | str) -> tuple[Path, dict[str, Any]]:
        num = parse_issue_number(issue_number)
        att_id = parse_positive_int(attachment_id, "attachment_id")
        with self._lock:
            cur = self._conn.cursor()
            self._ensure_issue_exists(cur, num)
            row = cur.execute(
                "SELECT * FROM issue_attachments WHERE id = ? AND issue_number = ?;",
                (att_id, num),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Attachment #{att_id} on issue #{num} not found.")
            aid = row["asset_id"]
            if not aid or not _ASSET_ID_SAFE_RE.match(aid):
                raise NotFoundError(f"Attachment file for #{att_id} not found.")
            file_path = self._assets_dir / aid
            if not file_path.is_file():
                raise NotFoundError(f"Attachment file for #{att_id} not found.")
            return file_path, self._row_to_attachment(row)

    def remove_attachment(
        self,
        issue_number: int | str,
        attachment_id: int | str,
        *,
        comment_id: int | str | None = None,
        actor: str | None = None,
    ) -> dict[str, Any]:
        num = parse_issue_number(issue_number)
        att_id = parse_positive_int(attachment_id, "attachment_id")
        cid = parse_comment_id(comment_id) if comment_id is not None else None
        actor_clean = _clean_actor(actor)
        now = utc_now_iso()
        paths_to_unlink: list[Path] = []
        with self._lock:
            cur = self._begin_immediate()
            try:
                self._ensure_issue_exists(cur, num)
                if cid is not None:
                    row = cur.execute(
                        "SELECT * FROM issue_attachments WHERE id = ? AND issue_number = ? AND comment_id = ?;",
                        (att_id, num, cid),
                    ).fetchone()
                else:
                    row = cur.execute(
                        "SELECT * FROM issue_attachments WHERE id = ? AND issue_number = ?;",
                        (att_id, num),
                    ).fetchone()
                if row is None:
                    raise NotFoundError(f"Attachment #{att_id} on issue #{num} not found.")
                aid = row["asset_id"]
                fname = row["filename"]
                cur.execute("DELETE FROM issue_attachments WHERE id = ?;", (att_id,))
                cur.execute("UPDATE issues SET updated_at = ? WHERE number = ?;", (now, num))
                self._log_activity(
                    cur,
                    num,
                    "attachment_removed",
                    actor_clean,
                    f"Attachment '{fname}' removed",
                    [{"field": "attachment", "old": fname, "new": None}],
                    created_at=now,
                )
                self._sync_fts(cur, num)
                self._record_workspace_event(
                    cur,
                    "attachment_removed",
                    num,
                    actor_clean,
                    f"Attachment '{fname}' removed",
                    {"attachment_id": att_id, "filename": fname},
                    created_at=now,
                )
                paths_to_unlink = self._cleanup_candidate_assets(cur, {aid})
                cur.execute("COMMIT;")
            except Exception:
                cur.execute("ROLLBACK;")
                raise
        self._unlink_paths(paths_to_unlink)
        return {
            "deleted": True,
            "id": att_id,
            "issue_number": num,
            "asset_id": aid,
            "filename": fname,
        }

    def get_asset(self, asset_id: str) -> tuple[Path, dict[str, Any]]:
        if not asset_id or not _ASSET_ID_SAFE_RE.match(asset_id):
            raise NotFoundError(f"Asset '{asset_id}' not found.")
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM assets WHERE asset_id = ?;",
                (asset_id,),
            ).fetchone()
        if row is None:
            raise NotFoundError(f"Asset '{asset_id}' not found.")
        file_path = self._assets_dir / asset_id
        if not file_path.is_file():
            raise NotFoundError(f"Asset file '{asset_id}' not found.")
        resolved_fp = file_path.resolve()
        meta = {
            "asset_id": row["asset_id"],
            "url": f"/api/assets/{row['asset_id']}",
            "local_path": str(resolved_fp),
            "file_url": resolved_fp.as_uri(),
            "http_url": None,
            "original_filename": row["original_filename"],
            "mime_type": row["mime_type"],
            "size_bytes": int(row["size_bytes"]),
            "sha256": row["sha256"],
            "alt": row["alt"],
            "created_at": row["created_at"],
        }
        return file_path, meta

    # ------------------------------------------------------------------
    # Issue CRUD & Lifecycle
    # ------------------------------------------------------------------
    def _assert_not_protected_repo_cur(self, row: sqlite3.Row, action: str) -> None:
        if row["issue_type"] == SINGLETON_REPO_TYPE:
            raise ValidationError(
                f"Issue #{int(row['number'])} is the ever-open singleton 'repo' ticket and cannot be {action}.",
                code="repo_issue_protected",
            )

    def _assert_singleton_repo_available_cur(self, cur: sqlite3.Cursor, *, exclude_number: int | None = None) -> None:
        if exclude_number is None:
            existing = cur.execute(
                "SELECT number, summary FROM issues WHERE issue_type = ? LIMIT 1;",
                (SINGLETON_REPO_TYPE,),
            ).fetchone()
        else:
            existing = cur.execute(
                "SELECT number, summary FROM issues WHERE issue_type = ? AND number != ? LIMIT 1;",
                (SINGLETON_REPO_TYPE, exclude_number),
            ).fetchone()
        if existing is not None:
            raise ConflictError(
                f"A singleton 'repo' ticket already exists (#{int(existing['number'])}: {existing['summary']}). "
                f"Only one 'repo' issue is allowed per workspace; update or comment on #{int(existing['number'])} instead.",
                code="duplicate_repo_issue",
            )

    def _enforce_close_gates_cur(
        self,
        cur: sqlite3.Cursor,
        row: sqlite3.Row,
        *,
        require_checklist_complete: bool = False,
        require_green_verify: bool = False,
        require_approved: bool = False,
    ) -> None:
        num = int(row["number"])
        if require_checklist_complete:
            prog = self._get_checklist_progress_cur(cur, num)
            if prog["total"] > 0 and prog["done"] < prog["total"]:
                raise ValidationError(
                    f"Close gate blocked on #{num}: checklist incomplete ({prog['done']}/{prog['total']} done).",
                    code="close_gate_checklist_incomplete",
                )
        if require_green_verify:
            latest_v = cur.execute(
                "SELECT id, command, exit_code, status FROM issue_verifications WHERE issue_number = ? ORDER BY id DESC LIMIT 1;",
                (num,),
            ).fetchone()
            if latest_v is None:
                raise ValidationError(
                    f"Close gate blocked on #{num}: no verification record found (record a passing check via `verify record` or `verify run`).",
                    code="close_gate_verification_missing",
                )
            if int(latest_v["exit_code"]) != 0 or latest_v["status"] != "passed":
                raise ValidationError(
                    f"Close gate blocked on #{num}: latest verification #{int(latest_v['id'])} did not pass "
                    f"(exit_code={int(latest_v['exit_code'])}, status={latest_v['status']}).",
                    code="close_gate_verification_failed",
                )
        if require_approved:
            rstate = row["review_state"] if "review_state" in set(row.keys()) else None
            if rstate != "approved":
                raise ValidationError(
                    f"Close gate blocked on #{num}: review state is '{rstate or 'none'}' (expected 'approved').",
                    code="close_gate_review_not_approved",
                )

    def create_issue(
        self,
        summary: str,
        description: str | None = None,
        *,
        status: str = "open",
        priority: str | None = None,
        issue_type: str | None = None,
        labels: Sequence[str] | None = None,
        assignee: str | None = None,
        reporter: str | None = None,
        milestone: str | None = None,
        due_date: str | None = None,
        relationships: Sequence[dict[str, Any]] | None = None,
        parent_number: int | str | None = None,
        checklist: Sequence[str] | None = None,
        file_scopes: Sequence[str] | str | None = None,
        template: str | None = None,
        allow_secrets: bool = False,
        redact_secrets: bool = False,
        actor: str | None = None,
    ) -> dict[str, Any]:
        from .secrets_guard import enforce_secrets_policy

        tpl_data: dict[str, Any] | None = None
        if template is not None and str(template).strip():
            tpl_data = self.get_template(str(template))

        eff_summary = summary
        if tpl_data and tpl_data.get("summary_prefix") and isinstance(summary, str):
            pref = str(tpl_data["summary_prefix"])
            if pref and not summary.strip().startswith(pref.strip()):
                eff_summary = f"{pref}{summary.strip()}"

        eff_desc = description
        if (eff_desc is None or not str(eff_desc).strip()) and tpl_data and tpl_data.get("body_template"):
            eff_desc = str(tpl_data["body_template"])

        checked_sec, _ = enforce_secrets_policy(
            {
                "summary": eff_summary if isinstance(eff_summary, str) else None,
                "description": eff_desc if isinstance(eff_desc, str) else None,
            },
            allow_secrets=allow_secrets,
            redact_secrets=redact_secrets,
        )
        if isinstance(eff_summary, str) and checked_sec.get("summary") is not None:
            eff_summary = checked_sec["summary"] or eff_summary
        if isinstance(eff_desc, str) and checked_sec.get("description") is not None:
            eff_desc = checked_sec["description"]

        clean_summary = validate_summary(eff_summary)
        desc_html, desc_text, desc_images = validate_mandatory_rich_text(
            eff_desc or "", field_label="Description"
        )
        clean_status = validate_enum(DEFAULT_STATUS if status is None else status, VALID_STATUSES, "status")
        eff_priority = priority if priority is not None else (tpl_data["priority"] if tpl_data else DEFAULT_PRIORITY)
        clean_priority = validate_enum(eff_priority, VALID_PRIORITIES, "priority")
        eff_type = issue_type if issue_type is not None else (tpl_data["issue_type"] if tpl_data else DEFAULT_ISSUE_TYPE)
        clean_type = validate_enum(eff_type, VALID_ISSUE_TYPES, "issue_type")

        if clean_type == SINGLETON_REPO_TYPE and clean_status not in ("open", "in_progress"):
            raise ValidationError(
                f"Singleton 'repo' issue must start in 'open' or 'in_progress' status (got '{clean_status}').",
                code="repo_issue_protected",
            )

        merged_labels: list[str] = []
        if tpl_data and tpl_data.get("labels"):
            merged_labels.extend(tpl_data["labels"])
        if labels:
            merged_labels.extend(normalize_label_list(labels))
        clean_labels = normalize_label_list(merged_labels)

        merged_scopes: list[str] = []
        if tpl_data and tpl_data.get("file_scopes"):
            merged_scopes.extend(tpl_data["file_scopes"])
        if file_scopes:
            merged_scopes.extend(normalize_file_scopes(file_scopes))
        clean_scopes = normalize_file_scopes(merged_scopes)

        clean_assignee = validate_optional_text(assignee)
        clean_reporter = validate_optional_text(reporter) or validate_optional_text(actor)
        clean_milestone = validate_optional_text(milestone)
        clean_due_date = validate_iso_date(due_date, "due_date")
        clean_parent = parse_issue_number(parent_number) if parent_number is not None else None
        actor_clean = _clean_actor(actor, default=clean_reporter or "anonymous")

        clean_checklist: list[str] = []
        if tpl_data and tpl_data.get("checklist"):
            for item_title in tpl_data["checklist"]:
                clean_checklist.append(validate_checklist_text(item_title))
        if checklist is not None:
            if not isinstance(checklist, (list, tuple)):
                raise ValidationError("'checklist' must be a list of strings.")
            for item_title in checklist:
                t_clean = validate_checklist_text(item_title)
                if t_clean not in clean_checklist:
                    clean_checklist.append(t_clean)

        parsed_rels: list[tuple[str, int]] = []
        if relationships is not None:
            if not isinstance(relationships, (list, tuple)):
                raise ValidationError("'relationships' must be a list of objects.")
            seen_rels: set[tuple[str, int]] = set()
            for rel in relationships:
                if not isinstance(rel, dict):
                    raise ValidationError("Each relationship must be an object with relation_type and target_number.")
                rt_raw = rel.get("relation_type")
                if not isinstance(rt_raw, str):
                    raise ValidationError("Each relationship's relation_type must be a string.")
                rt = validate_enum(
                    rt_raw,
                    VALID_RELATIONSHIP_TYPES,
                    "relation_type",
                )
                target_num = parse_issue_number(rel.get("target_number", ""))
                if (rt, target_num) not in seen_rels:
                    seen_rels.add((rt, target_num))
                    parsed_rels.append((rt, target_num))

        now = utc_now_iso()
        closed_at = now if clean_status in TERMINAL_STATUSES else None

        with self._lock:
            cur = self._begin_immediate()
            try:
                if clean_type == SINGLETON_REPO_TYPE:
                    self._assert_singleton_repo_available_cur(cur)
                if clean_parent is not None:
                    self._ensure_issue_exists(cur, clean_parent)
                for _, target_num in parsed_rels:
                    self._ensure_issue_exists(cur, target_num)

                row_cnt = cur.execute("SELECT value FROM counters WHERE name = 'issue_number';").fetchone()
                next_num = int(row_cnt["value"]) + 1 if row_cnt else 1
                cur.execute(
                    "INSERT OR REPLACE INTO counters (name, value) VALUES ('issue_number', ?);",
                    (next_num,),
                )

                cur.execute(
                    """
                    INSERT INTO issues (
                        number, summary, description, description_text, description_images_json,
                        status, priority, issue_type, assignee, reporter, milestone, due_date,
                        archived, cloned_from, parent_number, claimed_by, claimed_at, file_scopes_json,
                        created_at, updated_at, closed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?, NULL, NULL, ?, ?, ?, ?);
                    """,
                    (
                        next_num,
                        clean_summary,
                        desc_html,
                        desc_text,
                        json.dumps(desc_images),
                        clean_status,
                        clean_priority,
                        clean_type,
                        clean_assignee,
                        clean_reporter,
                        clean_milestone,
                        clean_due_date,
                        clean_parent,
                        json.dumps(clean_scopes),
                        now,
                        now,
                        closed_at,
                    ),
                )

                if clean_labels:
                    self._set_issue_labels(cur, next_num, clean_labels, now)

                for pos, cl_title in enumerate(clean_checklist, start=1):
                    cur.execute(
                        """
                        INSERT INTO issue_checklists (
                            issue_number, position, title, completed, created_by, completed_by, created_at, updated_at, completed_at
                        ) VALUES (?, ?, ?, 0, ?, NULL, ?, ?, NULL);
                        """,
                        (next_num, pos, cl_title, actor_clean, now, now),
                    )

                self._log_activity(
                    cur,
                    next_num,
                    "issue_created",
                    actor_clean,
                    f"Issue #{next_num} created",
                    [{"field": "status", "old": None, "new": clean_status}],
                    created_at=now,
                )

                for rt, target_num in parsed_rels:
                    if target_num == next_num:
                        raise ConflictError("An issue cannot be linked to itself.")
                    if rt == "blocks":
                        self._check_blocking_cycle_cur(cur, next_num, target_num)
                    elif rt == "blocked_by":
                        self._check_blocking_cycle_cur(cur, target_num, next_num)
                    cur.execute(
                        """
                        INSERT INTO issue_relationships (source_number, relation_type, target_number, created_at)
                        VALUES (?, ?, ?, ?);
                        """,
                        (next_num, rt, target_num, now),
                    )
                    self._log_activity(
                        cur,
                        next_num,
                        "relationship_added",
                        actor_clean,
                        f"Linked #{next_num} {rt} #{target_num}",
                        [{"field": "relationship", "old": None, "new": f"{rt} #{target_num}"}],
                        created_at=now,
                    )
                    inv = INVERSE_RELATIONSHIP_MAP.get(rt, rt)
                    self._log_activity(
                        cur,
                        target_num,
                        "relationship_added",
                        actor_clean,
                        f"Linked #{target_num} {inv} #{next_num}",
                        [{"field": "relationship", "old": None, "new": f"{inv} #{next_num}"}],
                        created_at=now,
                    )

                self._sync_fts(cur, next_num)
                self._record_workspace_event(
                    cur,
                    "issue_created",
                    next_num,
                    actor_clean,
                    f"Issue #{next_num} created: {clean_summary}",
                    {"status": clean_status, "priority": clean_priority, "issue_type": clean_type, "parent_number": clean_parent},
                    created_at=now,
                )
                issue_row = self._ensure_issue_exists(cur, next_num)
                result = self._build_issue_detail(cur, issue_row)
                cur.execute("COMMIT;")
            except Exception:
                cur.execute("ROLLBACK;")
                raise
        self._dispatch_local_hooks_safe(
            "issue_created",
            issue_number=next_num,
            actor=actor_clean,
            summary=f"Issue #{next_num} created: {clean_summary}",
            payload={"status": clean_status, "priority": clean_priority, "issue_type": clean_type},
        )
        return result

    def get_issue(self, number: int | str) -> dict[str, Any]:
        num = parse_issue_number(number)
        with self._lock:
            cur = self._conn.cursor()
            row = self._ensure_issue_exists(cur, num)
            return self._build_issue_detail(cur, row)

    def get_issue_context(self, number: int | str) -> dict[str, Any]:
        """Return full issue payload alongside extracted [SYNC-POINT] and tagged decision/caveat/blocker metadata."""
        issue = self.get_issue(number)
        comments = issue["comments"]
        sync_points = [
            c for c in comments
            if SYNC_POINT_MARKER.lower() in (c.get("body_text") or "").lower()
            or "sync-point" in (c.get("tags") or [])
        ]
        key_decisions = [c for c in comments if "decision" in (c.get("tags") or [])]
        active_caveats = [c for c in comments if "caveat" in (c.get("tags") or [])]
        active_blockers = [c for c in comments if "blocker" in (c.get("tags") or [])]
        return {
            "issue": issue,
            "sync_points": sync_points,
            "latest_sync_point": sync_points[-1] if sync_points else None,
            "latest_comment": comments[-1] if comments else None,
            "key_decisions": key_decisions,
            "active_caveats": active_caveats,
            "active_blockers": active_blockers,
            "sync_point_count": len(sync_points),
            "comment_count": issue["comment_count"],
            "attachment_count": issue["attachment_count"],
            "relationship_count": len(issue["relationships"]),
            "verification_count": len(issue.get("verifications") or []),
            "latest_verification": issue.get("latest_verification"),
        }

    def get_resume_briefing(
        self,
        *,
        include_closed: bool = False,
        include_archived: bool = False,
        statuses: Sequence[str] | str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        """Scan workspace issues for active work and [SYNC-POINT] resume handoff comments."""
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > 500:
            raise ValidationError("limit must be an integer between 1 and 500.")
        status_filters = _normalize_multi_filter(statuses, VALID_STATUSES, "status")
        marker_lower = SYNC_POINT_MARKER.lower()

        with self._lock:
            cur = self._conn.cursor()
            where_clauses: list[str] = []
            params: list[Any] = []
            if not include_archived:
                where_clauses.append("archived = 0")
            if status_filters:
                placeholders = ",".join("?" for _ in status_filters)
                where_clauses.append(f"status IN ({placeholders})")
                params.extend(status_filters)
            where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
            rows = cur.execute(
                f"SELECT * FROM issues {where_sql} ORDER BY updated_at DESC, number DESC;",
                params,
            ).fetchall()

            candidates: list[dict[str, Any]] = []
            counts_by_status: dict[str, int] = {}
            with_sync_point = 0
            active_without_sync_point = 0

            for row in rows:
                num = int(row["number"])
                st = str(row["status"])
                comments = self._list_comments_cur(cur, num)
                sync_points = [
                    c for c in comments if marker_lower in (c.get("body_text") or "").lower()
                ]
                has_sp = bool(sync_points)
                is_active_status = st in RESUME_ACTIVE_STATUSES

                include_row = bool(
                    status_filters
                    or is_active_status
                    or (st == "open" and has_sp)
                    or (include_closed and has_sp)
                )

                if not include_row:
                    continue

                summary_obj = self._row_to_issue_summary(cur, row)
                latest_sp = sync_points[-1] if sync_points else None
                latest_cmt = comments[-1] if comments else None
                if has_sp:
                    with_sync_point += 1
                elif is_active_status:
                    active_without_sync_point += 1
                counts_by_status[st] = counts_by_status.get(st, 0) + 1

                candidates.append(
                    {
                        "number": summary_obj["number"],
                        "display_id": summary_obj["display_id"],
                        "summary": summary_obj["summary"],
                        "status": st,
                        "priority": summary_obj["priority"],
                        "issue_type": summary_obj["issue_type"],
                        "assignee": summary_obj["assignee"],
                        "claimed_by": summary_obj["claimed_by"],
                        "milestone": summary_obj["milestone"],
                        "labels": summary_obj["labels"],
                        "archived": summary_obj["archived"],
                        "checklist_progress": summary_obj["checklist_progress"],
                        "comment_count": summary_obj["comment_count"],
                        "sync_point_count": len(sync_points),
                        "has_sync_point": has_sp,
                        "latest_sync_point": latest_sp,
                        "latest_comment": latest_cmt,
                        "sync_points": sync_points,
                        "updated_at": summary_obj["updated_at"],
                        "created_at": summary_obj["created_at"],
                    }
                )

        bucket_rank = {
            "in_progress": 0,
            "in_review": 1,
            "blocked": 2,
            "on_hold": 3,
            "open": 4,
            "resolved": 5,
            "closed": 6,
            "canceled": 7,
        }

        # Sort cleanly: status bucket asc, has_sync_point desc, latest sync_point/issue updated_at desc, priority desc
        candidates.sort(
            key=lambda it: (
                str(
                    (it["latest_sync_point"].get("updated_at") or it["latest_sync_point"].get("created_at") or "")
                    if isinstance(it.get("latest_sync_point"), dict)
                    else ""
                ),
                str(it.get("updated_at") or ""),
                PRIORITY_SORT_RANK.get(str(it.get("priority") or ""), 0),
                int(it.get("number") or 0),
            ),
            reverse=True,
        )
        candidates.sort(
            key=lambda it: (
                bucket_rank.get(str(it.get("status") or ""), 99),
                0 if it.get("has_sync_point") else 1,
            )
        )
        total = len(candidates)
        limited = candidates[:limit]
        repo_issue = self.get_repo_issue()
        stale_claims = self.list_stale_claims()
        pending_reviews = self.list_reviews(state="pending")
        key_decisions: list[dict[str, Any]] = []
        active_caveats: list[dict[str, Any]] = []
        active_blockers: list[dict[str, Any]] = []
        with self._lock:
            cur2 = self._conn.cursor()
            tag_rows = cur2.execute(
                """
                SELECT c.*, i.summary AS issue_summary, i.status AS issue_status
                FROM comments c
                JOIN issues i ON i.number = c.issue_number
                WHERE i.archived = 0 AND c.tags_json != '[]'
                ORDER BY c.id DESC LIMIT 50;
                """
            ).fetchall()
            for tr in tag_rows:
                tags_v = json.loads(tr["tags_json"] or "[]")
                entry = {
                    "id": int(tr["id"]),
                    "display_id": format_comment_display_id(int(tr["id"])),
                    "issue_number": int(tr["issue_number"]),
                    "issue_summary": tr["issue_summary"],
                    "issue_status": tr["issue_status"],
                    "author": tr["author"],
                    "tags": tags_v,
                    "body_text": tr["body_text"],
                    "created_at": tr["created_at"],
                }
                if "decision" in tags_v and len(key_decisions) < 10:
                    key_decisions.append(entry)
                if "caveat" in tags_v and len(active_caveats) < 10:
                    active_caveats.append(entry)
                if "blocker" in tags_v and len(active_blockers) < 10:
                    active_blockers.append(entry)
        return {
            "ok": True,
            "generated_at": utc_now_iso(),
            "total": total,
            "returned": len(limited),
            "with_sync_point": with_sync_point,
            "active_without_sync_point": active_without_sync_point,
            "counts_by_status": counts_by_status,
            "repo_issue": repo_issue,
            "stale_claims": stale_claims,
            "stale_claim_count": len(stale_claims),
            "pending_reviews": pending_reviews,
            "pending_review_count": len(pending_reviews),
            "key_decisions": key_decisions,
            "active_caveats": active_caveats,
            "active_blockers": active_blockers,
            "items": limited,
        }

    def list_issues(
        self,
        *,
        page: int = 1,
        per_page: int = 10,
        status: Sequence[str] | str | None = None,
        priority: Sequence[str] | str | None = None,
        issue_type: Sequence[str] | str | None = None,
        labels: Sequence[str] | str | None = None,
        assignee: str | None = None,
        reporter: str | None = None,
        milestone: str | None = None,
        created_from: str | None = None,
        created_to: str | None = None,
        updated_from: str | None = None,
        updated_to: str | None = None,
        search: str | None = None,
        sort_by: str = "number",
        sort_order: str = "asc",
        include_archived: bool = False,
        archived_only: bool = False,
        ready_only: bool = False,
        parent_number: int | str | None = None,
    ) -> dict[str, Any]:
        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            raise ValidationError("page must be an integer >= 1.")
        if isinstance(per_page, bool) or not isinstance(per_page, int) or per_page < 1 or per_page > 500:
            raise ValidationError("per_page must be an integer between 1 and 500.")
        if include_archived and archived_only:
            raise ValidationError("Cannot combine include_archived and archived_only.")

        statuses = _normalize_multi_filter(status, VALID_STATUSES, "status")
        priorities = _normalize_multi_filter(priority, VALID_PRIORITIES, "priority")
        issue_types = _normalize_multi_filter(issue_type, VALID_ISSUE_TYPES, "issue_type")
        filter_labels = normalize_label_list(labels)
        clean_assignee = validate_optional_text(assignee)
        clean_reporter = validate_optional_text(reporter)
        clean_milestone = validate_optional_text(milestone)
        clean_parent = parse_issue_number(parent_number) if parent_number is not None else None
        c_from = normalize_filter_bound(created_from, is_upper=False, field_name="created_from")
        c_to = normalize_filter_bound(created_to, is_upper=True, field_name="created_to")
        u_from = normalize_filter_bound(updated_from, is_upper=False, field_name="updated_from")
        u_to = normalize_filter_bound(updated_to, is_upper=True, field_name="updated_to")
        clean_sort_by = validate_sort_by(sort_by)
        clean_sort_order = validate_sort_order(sort_order)

        where_clauses: list[str] = []
        params: list[Any] = []

        if archived_only:
            where_clauses.append("i.archived = 1")
        elif not include_archived:
            where_clauses.append("i.archived = 0")

        if ready_only:
            where_clauses.append(
                f"i.archived = 0 AND i.status = 'open' AND i.issue_type != '{SINGLETON_REPO_TYPE}' AND NOT EXISTS ("
                "SELECT 1 FROM issue_relationships r "
                "JOIN issues b ON b.number = (CASE WHEN r.relation_type = 'blocked_by' THEN r.target_number ELSE r.source_number END) "
                "WHERE ((r.source_number = i.number AND r.relation_type = 'blocked_by') "
                "OR (r.target_number = i.number AND r.relation_type = 'blocks')) "
                "AND b.archived = 0 AND b.status NOT IN ('resolved', 'closed', 'canceled'))"
            )

        if clean_parent is not None:
            where_clauses.append("i.parent_number = ?")
            params.append(clean_parent)

        if statuses:
            placeholders = ", ".join("?" for _ in statuses)
            where_clauses.append(f"i.status IN ({placeholders})")
            params.extend(statuses)

        if priorities:
            placeholders = ", ".join("?" for _ in priorities)
            where_clauses.append(f"i.priority IN ({placeholders})")
            params.extend(priorities)

        if issue_types:
            placeholders = ", ".join("?" for _ in issue_types)
            where_clauses.append(f"i.issue_type IN ({placeholders})")
            params.extend(issue_types)

        for lbl in filter_labels:
            where_clauses.append(
                "EXISTS (SELECT 1 FROM issue_labels il WHERE il.issue_number = i.number AND il.label_name = ?)"
            )
            params.append(lbl)

        if clean_assignee is not None:
            where_clauses.append("i.assignee = ?")
            params.append(clean_assignee)

        if clean_reporter is not None:
            where_clauses.append("i.reporter = ?")
            params.append(clean_reporter)

        if clean_milestone is not None:
            where_clauses.append("i.milestone = ?")
            params.append(clean_milestone)

        if c_from is not None:
            where_clauses.append("i.created_at >= ?")
            params.append(c_from)
        if c_to is not None:
            where_clauses.append("i.created_at <= ?")
            params.append(c_to)
        if u_from is not None:
            where_clauses.append("i.updated_at >= ?")
            params.append(u_from)
        if u_to is not None:
            where_clauses.append("i.updated_at <= ?")
            params.append(u_to)

        clean_search = validate_optional_text(search) or ""
        if clean_search:
            from .search_engine import filter_issue_numbers_by_search_dsl

            dsl_nums = filter_issue_numbers_by_search_dsl(
                self,
                clean_search,
                include_archived=bool(include_archived or archived_only),
            )
            if dsl_nums is not None:
                if not dsl_nums:
                    where_clauses.append("1 = 0")
                else:
                    placeholders = ", ".join("?" for _ in dsl_nums)
                    where_clauses.append(f"i.number IN ({placeholders})")
                    params.extend(sorted(dsl_nums))
                clean_search = ""

        if clean_search:
            sub_clauses: list[str] = []
            fts_q = _build_fts_query(clean_search)
            if fts_q:
                sub_clauses.append(
                    "i.number IN (SELECT issue_number FROM issues_fts WHERE issues_fts MATCH ?)"
                )
                params.append(fts_q)

            # Fallback per-word substring match across number, summary, description_text, comments, and attachments
            words = [w for w in clean_search.split() if w]
            punctuated_ands: list[str] = []
            punctuated_params: list[Any] = []
            if words:
                word_ands: list[str] = []
                for w in words:
                    like_pat = f"%{_escape_like(w)}%"
                    w_clean_num = w[1:] if w.startswith("#") else w
                    is_pure_word = bool(re.fullmatch(r"[^\W_]+", w))
                    att_clause = (
                        "EXISTS (SELECT 1 FROM issue_labels il2 WHERE il2.issue_number = i.number "
                        "AND il2.label_name LIKE ? ESCAPE '\\') OR "
                        "EXISTS (SELECT 1 FROM issue_attachments ia WHERE ia.issue_number = i.number "
                        "AND (ia.filename LIKE ? ESCAPE '\\' OR ia.description LIKE ? ESCAPE '\\')) OR "
                        "EXISTS (SELECT 1 FROM assets a WHERE (instr(i.description_images_json, a.asset_id) > 0 "
                        "OR EXISTS (SELECT 1 FROM comments c2 WHERE c2.issue_number = i.number AND instr(c2.images_json, a.asset_id) > 0)) "
                        "AND a.original_filename LIKE ? ESCAPE '\\')"
                    )
                    if w_clean_num.isascii() and w_clean_num.isdigit() and 1 <= int(w_clean_num) <= MAX_SQLITE_INT:
                        clause = (
                            f"(i.number = ? OR i.summary LIKE ? ESCAPE '\\' OR i.description_text LIKE ? ESCAPE '\\' OR "
                            f"EXISTS (SELECT 1 FROM comments c WHERE c.issue_number = i.number AND c.body_text LIKE ? ESCAPE '\\') OR "
                            f"{att_clause})"
                        )
                        clause_params: list[Any] = [int(w_clean_num), like_pat, like_pat, like_pat, like_pat, like_pat, like_pat, like_pat]
                    else:
                        clause = (
                            f"(i.summary LIKE ? ESCAPE '\\' OR i.description_text LIKE ? ESCAPE '\\' OR "
                            f"EXISTS (SELECT 1 FROM comments c WHERE c.issue_number = i.number AND c.body_text LIKE ? ESCAPE '\\') OR "
                            f"{att_clause})"
                        )
                        clause_params = [like_pat, like_pat, like_pat, like_pat, like_pat, like_pat, like_pat]
                    word_ands.append(clause)
                    params.extend(clause_params)
                    if not is_pure_word:
                        punctuated_ands.append(clause)
                        punctuated_params.extend(clause_params)
                sub_clauses.append("(" + " AND ".join(word_ands) + ")")

            if sub_clauses:
                where_clauses.append("(" + " OR ".join(sub_clauses) + ")")
            if punctuated_ands:
                where_clauses.append("(" + " AND ".join(punctuated_ands) + ")")
                params.extend(punctuated_params)

        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

        direction = "ASC" if clean_sort_order == "asc" else "DESC"
        if clean_sort_by == "number":
            order_sql = f"i.number {direction}"
        elif clean_sort_by == "created_at":
            order_sql = f"i.created_at {direction}, i.number ASC"
        elif clean_sort_by == "updated_at":
            order_sql = f"i.updated_at {direction}, i.number ASC"
        elif clean_sort_by == "priority":
            order_sql = (
                f"CASE i.priority WHEN 'low' THEN 1 WHEN 'medium' THEN 2 WHEN 'high' THEN 3 WHEN 'critical' THEN 4 ELSE 99 END {direction}, "
                "i.number ASC"
            )
        elif clean_sort_by == "status":
            status_whens = " ".join(
                f"WHEN '{st}' THEN {rank}" for st, rank in STATUS_SORT_RANK.items()
            )
            order_sql = f"CASE i.status {status_whens} ELSE 99 END {direction}, i.number ASC"
        else:  # summary
            order_sql = f"LOWER(i.summary) {direction}, i.summary {direction}, i.number ASC"

        with self._lock:
            cur = self._conn.cursor()
            total = int(
                cur.execute(
                    f"SELECT COUNT(*) AS cnt FROM issues i {where_sql};",
                    params,
                ).fetchone()["cnt"]
            )
            total_pages = max(1, (total + per_page - 1) // per_page)
            page = min(page, total_pages)
            offset = (page - 1) * per_page
            rows = cur.execute(
                f"SELECT i.* FROM issues i {where_sql} ORDER BY {order_sql} LIMIT ? OFFSET ?;",
                [*params, per_page, offset],
            ).fetchall()
            items = [self._row_to_issue_summary(cur, r) for r in rows]

        has_prev = page > 1
        has_next = page < total_pages
        return {
            "items": items,
            "issues": list(items),
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
            "has_prev": has_prev,
            "has_next": has_next,
            "first_page": 1,
            "prev_page": (page - 1) if has_prev else None,
            "next_page": (page + 1) if has_next else None,
            "last_page": total_pages,
        }

    def update_issue(
        self,
        number: int | str,
        *,
        summary: str | None = None,
        description: str | None = None,
        status: str | None = None,
        priority: str | None = None,
        issue_type: str | None = None,
        assignee: Any = ...,
        reporter: Any = ...,
        milestone: Any = ...,
        due_date: Any = ...,
        parent_number: Any = ...,
        set_labels: Sequence[str] | None = None,
        add_labels: Sequence[str] | None = None,
        remove_labels: Sequence[str] | None = None,
        file_scopes: Any = ...,
        require_checklist_complete: bool = False,
        require_green_verify: bool = False,
        require_approved: bool = False,
        expected_updated_at: str | None = None,
        allow_secrets: bool = False,
        redact_secrets: bool = False,
        actor: str | None = None,
    ) -> dict[str, Any]:
        from .secrets_guard import enforce_secrets_policy

        num = parse_issue_number(number)
        actor_clean = _clean_actor(actor)
        paths_to_unlink: list[Path] = []

        checked_sec, _ = enforce_secrets_policy(
            {
                "summary": summary if isinstance(summary, str) else None,
                "description": description if isinstance(description, str) else None,
            },
            allow_secrets=allow_secrets,
            redact_secrets=redact_secrets,
        )
        if isinstance(summary, str) and checked_sec.get("summary") is not None:
            summary = checked_sec["summary"]
        if isinstance(description, str) and checked_sec.get("description") is not None:
            description = checked_sec["description"]

        with self._lock:
            cur = self._begin_immediate()
            try:
                existing = self._ensure_issue_exists(cur, num)
                if expected_updated_at is not None:
                    raw_exp = str(expected_updated_at).strip()
                    if not raw_exp:
                        raise ValidationError("expected_updated_at cannot be empty or whitespace-only.")
                    if raw_exp != "*":
                        actual_upd = str(existing["updated_at"])
                        try:
                            actual_norm = normalize_timestamp_utc(actual_upd, "updated_at")
                        except ValidationError:
                            actual_norm = actual_upd
                        matched_any = False
                        first_clean = raw_exp
                        for tok in raw_exp.split(","):
                            t = tok.strip()
                            if not t:
                                continue
                            if t == "*":
                                matched_any = True
                                break
                            if len(t) >= 2 and t[:2].lower() == "w/":
                                t = t[2:].strip()
                            t = t.strip('"')
                            if first_clean == raw_exp:
                                first_clean = t
                            try:
                                t_norm = normalize_timestamp_utc(t, "expected_updated_at")
                            except ValidationError:
                                t_norm = t
                            if t == actual_upd or t_norm == actual_norm:
                                matched_any = True
                                break
                        if not matched_any:
                            raise ConflictError(
                                f"Issue #{num} was modified concurrently (expected updated_at='{first_clean}', actual='{actual_upd}'). Reload latest state and retry.",
                                code="stale_version",
                            )
                now = utc_now_iso()
                changes: list[dict[str, Any]] = []
                updates: dict[str, Any] = {}
                candidate_assets: set[str] = set()

                if summary is not None:
                    new_summary = validate_summary(summary)
                    if new_summary != existing["summary"]:
                        changes.append({"field": "summary", "old": existing["summary"], "new": new_summary})
                        updates["summary"] = new_summary

                if description is not None:
                    desc_html, desc_text, desc_images = validate_mandatory_rich_text(
                        description, field_label="Description"
                    )
                    if desc_html != existing["description"]:
                        for img in json.loads(existing["description_images_json"] or "[]"):
                            if img.get("asset_id"):
                                candidate_assets.add(str(img["asset_id"]))
                        changes.append(
                            {
                                "field": "description",
                                "old": existing["description_text"],
                                "new": desc_text,
                            }
                        )
                        updates["description"] = desc_html
                        updates["description_text"] = desc_text
                        updates["description_images_json"] = json.dumps(desc_images)

                if status is not None:
                    new_status = validate_enum(status, VALID_STATUSES, "status")
                    eff_type_for_status = (
                        validate_enum(issue_type, VALID_ISSUE_TYPES, "issue_type")
                        if issue_type is not None
                        else existing["issue_type"]
                    )
                    if eff_type_for_status == SINGLETON_REPO_TYPE and new_status not in ("open", "in_progress"):
                        raise ValidationError(
                            f"Issue #{num} is the ever-open singleton 'repo' ticket and cannot transition to '{new_status}'.",
                            code="repo_issue_protected",
                        )
                    if new_status == "closed":
                        self._enforce_close_gates_cur(
                            cur,
                            existing,
                            require_checklist_complete=bool(require_checklist_complete),
                            require_green_verify=bool(require_green_verify),
                            require_approved=bool(require_approved),
                        )
                    if new_status != existing["status"]:
                        changes.append({"field": "status", "old": existing["status"], "new": new_status})
                        updates["status"] = new_status
                        if new_status in TERMINAL_STATUSES:
                            if existing["closed_at"] is None:
                                updates["closed_at"] = now
                        elif existing["closed_at"] is not None:
                            updates["closed_at"] = None
                    else:
                        if new_status in TERMINAL_STATUSES and existing["closed_at"] is None:
                            changes.append({"field": "closed_at", "old": None, "new": now})
                            updates["closed_at"] = now
                        elif new_status not in TERMINAL_STATUSES and existing["closed_at"] is not None:
                            changes.append({"field": "closed_at", "old": existing["closed_at"], "new": None})
                            updates["closed_at"] = None

                if priority is not None:
                    new_priority = validate_enum(priority, VALID_PRIORITIES, "priority")
                    if new_priority != existing["priority"]:
                        changes.append({"field": "priority", "old": existing["priority"], "new": new_priority})
                        updates["priority"] = new_priority

                if issue_type is not None:
                    new_type = validate_enum(issue_type, VALID_ISSUE_TYPES, "issue_type")
                    if existing["issue_type"] == SINGLETON_REPO_TYPE and new_type != SINGLETON_REPO_TYPE:
                        raise ConflictError(
                            f"Issue #{num} is the protected ever-open singleton 'repo' ticket and cannot change type to '{new_type}'.",
                            code="repo_issue_protected",
                        )
                    if new_type == SINGLETON_REPO_TYPE and existing["issue_type"] != SINGLETON_REPO_TYPE:
                        self._assert_singleton_repo_available_cur(cur, exclude_number=num)
                        eff_st = updates.get("status", existing["status"])
                        if eff_st not in ("open", "in_progress"):
                            raise ValidationError(
                                f"Cannot convert #{num} to singleton 'repo' while status is '{eff_st}' (must be open/in_progress).",
                                code="repo_issue_protected",
                            )
                        if bool(existing["archived"]):
                            raise ValidationError(
                                f"Cannot convert archived issue #{num} to singleton 'repo'.",
                                code="repo_issue_protected",
                            )
                    if new_type != existing["issue_type"]:
                        changes.append({"field": "issue_type", "old": existing["issue_type"], "new": new_type})
                        updates["issue_type"] = new_type

                if file_scopes not in (..., _UNSET):
                    new_scopes = normalize_file_scopes(file_scopes)
                    old_scopes = json.loads(existing["file_scopes_json"] or "[]") if "file_scopes_json" in set(existing.keys()) else []
                    if new_scopes != old_scopes:
                        changes.append({"field": "file_scopes", "old": old_scopes, "new": new_scopes})
                        updates["file_scopes_json"] = json.dumps(new_scopes)

                if assignee is not ...:
                    new_assignee = validate_optional_text(assignee)
                    if new_assignee != existing["assignee"]:
                        changes.append({"field": "assignee", "old": existing["assignee"], "new": new_assignee})
                        updates["assignee"] = new_assignee

                if reporter is not ...:
                    new_reporter = validate_optional_text(reporter)
                    if new_reporter != existing["reporter"]:
                        changes.append({"field": "reporter", "old": existing["reporter"], "new": new_reporter})
                        updates["reporter"] = new_reporter

                if milestone is not ...:
                    new_milestone = validate_optional_text(milestone)
                    if new_milestone != existing["milestone"]:
                        changes.append({"field": "milestone", "old": existing["milestone"], "new": new_milestone})
                        updates["milestone"] = new_milestone

                if due_date is not ...:
                    new_due_date = validate_iso_date(due_date, "due_date")
                    if new_due_date != existing["due_date"]:
                        changes.append({"field": "due_date", "old": existing["due_date"], "new": new_due_date})
                        updates["due_date"] = new_due_date

                if parent_number is not ...:
                    if parent_number is None:
                        new_parent: int | None = None
                    else:
                        new_parent = parse_issue_number(parent_number)
                        self._validate_parent_assignment_cur(cur, num, new_parent)
                    old_parent = existing["parent_number"] if "parent_number" in set(existing.keys()) else None
                    if new_parent != old_parent:
                        changes.append({"field": "parent_number", "old": old_parent, "new": new_parent})
                        updates["parent_number"] = new_parent

                old_labels = self._get_issue_labels(cur, num)
                new_labels: list[str] | None = None
                if set_labels is not None or add_labels is not None or remove_labels is not None:
                    if set_labels is not None:
                        working = normalize_label_list(set_labels)
                    else:
                        working = list(old_labels)
                    if add_labels:
                        for lbl in normalize_label_list(add_labels):
                            if lbl not in working:
                                working.append(lbl)
                    if remove_labels:
                        to_remove = set(normalize_label_list(remove_labels))
                        working = [lbl for lbl in working if lbl not in to_remove]
                    working = sorted(working, key=lambda s: (s.lower(), s))
                    if working != old_labels:
                        new_labels = working
                        changes.append({"field": "labels", "old": old_labels, "new": new_labels})

                if updates or new_labels is not None:
                    updates["updated_at"] = now
                    set_clause = ", ".join(f"{col} = ?" for col in updates)
                    cur.execute(
                        f"UPDATE issues SET {set_clause} WHERE number = ?;",
                        [*updates.values(), num],
                    )
                    if new_labels is not None:
                        self._set_issue_labels(cur, num, new_labels, now)
                    changed_fields = ", ".join(c["field"] for c in changes)
                    self._log_activity(
                        cur,
                        num,
                        "issue_updated",
                        actor_clean,
                        f"Updated {changed_fields}",
                        changes,
                        created_at=now,
                    )
                    self._sync_fts(cur, num)
                    self._record_workspace_event(
                        cur,
                        "issue_updated",
                        num,
                        actor_clean,
                        f"Issue #{num} updated ({changed_fields})",
                        {"fields": [c["field"] for c in changes]},
                        created_at=now,
                    )
                    if candidate_assets:
                        paths_to_unlink = self._cleanup_candidate_assets(cur, candidate_assets)

                row = self._ensure_issue_exists(cur, num)
                result = self._build_issue_detail(cur, row)
                cur.execute("COMMIT;")
            except Exception:
                cur.execute("ROLLBACK;")
                raise
        self._unlink_paths(paths_to_unlink)
        if changes:
            self._dispatch_local_hooks_safe(
                "issue_updated",
                issue_number=num,
                actor=actor_clean,
                summary=f"Issue #{num} updated ({', '.join(c['field'] for c in changes)})",
                payload={"fields": [c["field"] for c in changes], "status": result["status"]},
            )
            for ch in changes:
                if ch["field"] == "status" and ch["new"] == "blocked":
                    self._dispatch_local_hooks_safe(
                        "issue_blocked",
                        issue_number=num,
                        actor=actor_clean,
                        summary=f"Issue #{num} blocked: {result['summary']}",
                        payload={"status": "blocked"},
                    )
                elif ch["field"] == "status" and ch["new"] == "closed":
                    self._dispatch_local_hooks_safe(
                        "issue_closed",
                        issue_number=num,
                        actor=actor_clean,
                        summary=f"Issue #{num} closed: {result['summary']}",
                        payload={"status": "closed"},
                    )
        return result

    def close_issue(
        self,
        number: int | str,
        *,
        require_checklist_complete: bool = False,
        require_green_verify: bool = False,
        require_approved: bool = False,
        actor: str | None = None,
    ) -> dict[str, Any]:
        num = parse_issue_number(number)
        actor_clean = _clean_actor(actor)
        with self._lock:
            cur = self._begin_immediate()
            try:
                existing = self._ensure_issue_exists(cur, num)
                self._assert_not_protected_repo_cur(existing, "closed")
                self._enforce_close_gates_cur(
                    cur,
                    existing,
                    require_checklist_complete=bool(require_checklist_complete),
                    require_green_verify=bool(require_green_verify),
                    require_approved=bool(require_approved),
                )
                now = utc_now_iso()
                prev_status = existing["status"]
                did_close = False
                if prev_status != "closed" or existing["closed_at"] is None:
                    did_close = True
                    closed_at = existing["closed_at"] or now
                    cur.execute(
                        "UPDATE issues SET status = 'closed', closed_at = ?, updated_at = ? WHERE number = ?;",
                        (closed_at, now, num),
                    )
                    self._log_activity(
                        cur,
                        num,
                        "issue_closed",
                        actor_clean,
                        f"Issue #{num} closed",
                        [{"field": "status", "old": prev_status, "new": "closed"}],
                        created_at=now,
                    )
                    self._sync_fts(cur, num)
                    self._record_workspace_event(
                        cur,
                        "issue_closed",
                        num,
                        actor_clean,
                        f"Issue #{num} closed",
                        {"old_status": prev_status},
                        created_at=now,
                    )
                row = self._ensure_issue_exists(cur, num)
                result = self._build_issue_detail(cur, row)
                cur.execute("COMMIT;")
            except Exception:
                cur.execute("ROLLBACK;")
                raise
        if did_close:
            self._dispatch_local_hooks_safe(
                "issue_closed",
                issue_number=num,
                actor=actor_clean,
                summary=f"Issue #{num} closed: {result['summary']}",
                payload={"status": "closed", "old_status": prev_status},
            )
        return result

    def reopen_issue(self, number: int | str, *, actor: str | None = None) -> dict[str, Any]:
        num = parse_issue_number(number)
        actor_clean = _clean_actor(actor)
        with self._lock:
            cur = self._begin_immediate()
            try:
                existing = self._ensure_issue_exists(cur, num)
                now = utc_now_iso()
                prev_status = existing["status"]
                if prev_status != "open" or existing["closed_at"] is not None:
                    cur.execute(
                        "UPDATE issues SET status = 'open', closed_at = NULL, updated_at = ? WHERE number = ?;",
                        (now, num),
                    )
                    self._log_activity(
                        cur,
                        num,
                        "issue_reopened",
                        actor_clean,
                        f"Issue #{num} reopened",
                        [{"field": "status", "old": prev_status, "new": "open"}],
                        created_at=now,
                    )
                    self._sync_fts(cur, num)
                    self._record_workspace_event(
                        cur,
                        "issue_reopened",
                        num,
                        actor_clean,
                        f"Issue #{num} reopened",
                        {"old_status": prev_status},
                        created_at=now,
                    )
                row = self._ensure_issue_exists(cur, num)
                result = self._build_issue_detail(cur, row)
                cur.execute("COMMIT;")
                return result
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def clone_issue(
        self,
        number: int | str,
        *,
        summary: str | None = None,
        actor: str | None = None,
    ) -> dict[str, Any]:
        num = parse_issue_number(number)
        actor_clean = _clean_actor(actor)
        with self._lock:
            cur = self._begin_immediate()
            try:
                src = self._ensure_issue_exists(cur, num)
                self._assert_not_protected_repo_cur(src, "cloned")
                new_summary = (
                    validate_summary(summary)
                    if summary is not None
                    else validate_summary(f"Clone of #{num}: {src['summary']}")
                )
                src_labels = self._get_issue_labels(cur, num)
                row_cnt = cur.execute("SELECT value FROM counters WHERE name = 'issue_number';").fetchone()
                new_num = int(row_cnt["value"]) + 1 if row_cnt else 1
                cur.execute(
                    "INSERT OR REPLACE INTO counters (name, value) VALUES ('issue_number', ?);",
                    (new_num,),
                )
                now = utc_now_iso()
                cur.execute(
                    """
                    INSERT INTO issues (
                        number, summary, description, description_text, description_images_json,
                        status, priority, issue_type, assignee, reporter, milestone, due_date,
                        archived, cloned_from, created_at, updated_at, closed_at
                    ) VALUES (?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, NULL);
                    """,
                    (
                        new_num,
                        new_summary,
                        src["description"],
                        src["description_text"],
                        src["description_images_json"],
                        src["priority"],
                        src["issue_type"],
                        src["assignee"],
                        (validate_optional_text(actor) or src["reporter"]),
                        src["milestone"],
                        src["due_date"],
                        num,
                        now,
                        now,
                    ),
                )
                if src_labels:
                    self._set_issue_labels(cur, new_num, src_labels, now)
                src_atts = cur.execute(
                    "SELECT * FROM issue_attachments WHERE issue_number = ? AND comment_id IS NULL ORDER BY id ASC;",
                    (num,),
                ).fetchall()
                for arow in src_atts:
                    cur.execute(
                        """
                        INSERT INTO issue_attachments (
                            issue_number, comment_id, asset_id, filename, mime_type,
                            size_bytes, sha256, description, uploaded_by, created_at
                        ) VALUES (?, NULL, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            new_num,
                            arow["asset_id"],
                            arow["filename"],
                            arow["mime_type"],
                            arow["size_bytes"],
                            arow["sha256"],
                            arow["description"],
                            actor_clean,
                            now,
                        ),
                    )
                self._log_activity(
                    cur,
                    new_num,
                    "issue_cloned",
                    actor_clean,
                    f"Issue #{new_num} cloned from #{num}",
                    [{"field": "cloned_from", "old": None, "new": num}],
                    created_at=now,
                )
                self._sync_fts(cur, new_num)
                self._record_workspace_event(
                    cur,
                    "issue_cloned",
                    new_num,
                    actor_clean,
                    f"Issue #{new_num} cloned from #{num}",
                    {"cloned_from": num},
                    created_at=now,
                )
                row = self._ensure_issue_exists(cur, new_num)
                result = self._build_issue_detail(cur, row)
                cur.execute("COMMIT;")
                return result
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def archive_issue(self, number: int | str, *, actor: str | None = None) -> dict[str, Any]:
        num = parse_issue_number(number)
        actor_clean = _clean_actor(actor)
        with self._lock:
            cur = self._begin_immediate()
            try:
                existing = self._ensure_issue_exists(cur, num)
                self._assert_not_protected_repo_cur(existing, "archived")
                now = utc_now_iso()
                if not existing["archived"]:
                    cur.execute(
                        "UPDATE issues SET archived = 1, updated_at = ? WHERE number = ?;",
                        (now, num),
                    )
                    self._log_activity(
                        cur,
                        num,
                        "issue_archived",
                        actor_clean,
                        f"Issue #{num} archived",
                        [{"field": "archived", "old": False, "new": True}],
                        created_at=now,
                    )
                    self._record_workspace_event(
                        cur,
                        "issue_archived",
                        num,
                        actor_clean,
                        f"Issue #{num} archived",
                        created_at=now,
                    )
                row = self._ensure_issue_exists(cur, num)
                result = self._build_issue_detail(cur, row)
                cur.execute("COMMIT;")
                return result
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def restore_issue(self, number: int | str, *, actor: str | None = None) -> dict[str, Any]:
        num = parse_issue_number(number)
        actor_clean = _clean_actor(actor)
        with self._lock:
            cur = self._begin_immediate()
            try:
                existing = self._ensure_issue_exists(cur, num)
                now = utc_now_iso()
                if existing["archived"]:
                    cur.execute(
                        "UPDATE issues SET archived = 0, updated_at = ? WHERE number = ?;",
                        (now, num),
                    )
                    self._log_activity(
                        cur,
                        num,
                        "issue_restored",
                        actor_clean,
                        f"Issue #{num} restored",
                        [{"field": "archived", "old": True, "new": False}],
                        created_at=now,
                    )
                    self._record_workspace_event(
                        cur,
                        "issue_restored",
                        num,
                        actor_clean,
                        f"Issue #{num} restored",
                        created_at=now,
                    )
                row = self._ensure_issue_exists(cur, num)
                result = self._build_issue_detail(cur, row)
                cur.execute("COMMIT;")
                return result
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def delete_issue(self, number: int | str, *, actor: str | None = None) -> dict[str, Any]:
        num = parse_issue_number(number)
        actor_clean = _clean_actor(actor)
        paths_to_unlink: list[Path] = []
        with self._lock:
            cur = self._begin_immediate()
            try:
                existing = self._ensure_issue_exists(cur, num)
                self._assert_not_protected_repo_cur(existing, "deleted")
                candidate_assets = self._collect_issue_asset_ids(cur, num)
                cur.execute("UPDATE issues SET parent_number = NULL WHERE parent_number = ?;", (num,))
                cur.execute("DELETE FROM issues_fts WHERE issue_number = ?;", (num,))
                cur.execute("DELETE FROM issues WHERE number = ?;", (num,))
                paths_to_unlink = self._cleanup_candidate_assets(cur, candidate_assets)
                self._record_workspace_event(
                    cur,
                    "issue_deleted",
                    num,
                    actor_clean,
                    f"Issue #{num} deleted",
                )
                cur.execute("COMMIT;")
            except Exception:
                cur.execute("ROLLBACK;")
                raise
        self._unlink_paths(paths_to_unlink)
        return {"deleted": True, "number": num}

    # ------------------------------------------------------------------
    # Relationships
    # ------------------------------------------------------------------
    def add_relationship(
        self,
        number: int | str,
        relation_type: str,
        target_number: int | str,
        *,
        actor: str | None = None,
    ) -> dict[str, Any]:
        num = parse_issue_number(number)
        target_num = parse_issue_number(target_number)
        rt = validate_enum(relation_type, VALID_RELATIONSHIP_TYPES, "relation_type")
        if num == target_num:
            raise ConflictError("An issue cannot have a relationship with itself.")
        actor_clean = _clean_actor(actor)

        with self._lock:
            cur = self._begin_immediate()
            try:
                self._ensure_issue_exists(cur, num)
                target_row = self._ensure_issue_exists(cur, target_num)

                dup = cur.execute(
                    """
                    SELECT id FROM issue_relationships
                    WHERE source_number = ? AND relation_type = ? AND target_number = ?;
                    """,
                    (num, rt, target_num),
                ).fetchone()
                if dup is not None:
                    raise ConflictError(f"Relationship #{num} {rt} #{target_num} already exists.")

                inv_rt = INVERSE_RELATIONSHIP_MAP.get(rt)
                if inv_rt:
                    inv_dup = cur.execute(
                        """
                        SELECT id FROM issue_relationships
                        WHERE source_number = ? AND relation_type = ? AND target_number = ?;
                        """,
                        (target_num, inv_rt, num),
                    ).fetchone()
                    if inv_dup is not None:
                        raise ConflictError(f"Equivalent relationship between #{num} and #{target_num} already exists.")

                if rt == "blocks":
                    self._check_blocking_cycle_cur(cur, num, target_num)
                elif rt == "blocked_by":
                    self._check_blocking_cycle_cur(cur, target_num, num)

                now = utc_now_iso()
                cur.execute(
                    """
                    INSERT INTO issue_relationships (source_number, relation_type, target_number, created_at)
                    VALUES (?, ?, ?, ?);
                    """,
                    (num, rt, target_num, now),
                )
                rel_id = int(cur.lastrowid or 0)
                cur.execute("UPDATE issues SET updated_at = ? WHERE number IN (?, ?);", (now, num, target_num))
                self._log_activity(
                    cur,
                    num,
                    "relationship_added",
                    actor_clean,
                    f"Linked #{num} {rt} #{target_num}",
                    [{"field": "relationship", "old": None, "new": f"{rt} #{target_num}"}],
                    created_at=now,
                )
                self._log_activity(
                    cur,
                    target_num,
                    "relationship_added",
                    actor_clean,
                    f"Linked #{target_num} {inv_rt or rt} #{num}",
                    [{"field": "relationship", "old": None, "new": f"{inv_rt or rt} #{num}"}],
                    created_at=now,
                )
                self._record_workspace_event(
                    cur,
                    "relationship_added",
                    num,
                    actor_clean,
                    f"Linked #{num} {rt} #{target_num}",
                    {"relation_type": rt, "target_number": target_num},
                    created_at=now,
                )
                cur.execute("COMMIT;")
                return {
                    "id": rel_id,
                    "source_number": num,
                    "relation_type": rt,
                    "target_number": target_num,
                    "target_display_id": f"#{target_num}",
                    "target_summary": target_row["summary"],
                    "target_status": target_row["status"],
                    "direction": "outbound",
                    "created_at": now,
                }
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def remove_relationship(
        self,
        number: int | str,
        relationship_id: int | None = None,
        *,
        relation_type: str | None = None,
        target_number: int | str | None = None,
        actor: str | None = None,
    ) -> dict[str, Any]:
        num = parse_issue_number(number)
        actor_clean = _clean_actor(actor)

        with self._lock:
            cur = self._begin_immediate()
            try:
                self._ensure_issue_exists(cur, num)
                row: sqlite3.Row | None = None
                if relationship_id is not None:
                    rid = parse_positive_int(relationship_id, "relationship_id")
                    row = cur.execute(
                        """
                        SELECT * FROM issue_relationships
                        WHERE id = ? AND (source_number = ? OR target_number = ?);
                        """,
                        (rid, num, num),
                    ).fetchone()
                elif relation_type is not None and target_number is not None:
                    rt = validate_enum(
                        relation_type,
                        (*VALID_RELATIONSHIP_TYPES, "duplicated_by"),
                        "relation_type",
                    )
                    t_num = parse_issue_number(target_number)
                    inv_rt = INVERSE_RELATIONSHIP_MAP.get(rt, rt)
                    row = cur.execute(
                        """
                        SELECT * FROM issue_relationships
                        WHERE (source_number = ? AND relation_type = ? AND target_number = ?)
                           OR (source_number = ? AND relation_type = ? AND target_number = ?);
                        """,
                        (num, rt, t_num, t_num, inv_rt, num),
                    ).fetchone()
                else:
                    raise ValidationError("Provide relationship_id or both relation_type and target_number.")

                if row is None:
                    raise NotFoundError("Relationship not found.")

                rel_id = int(row["id"])
                src_num = int(row["source_number"])
                tgt_num = int(row["target_number"])
                rt_val = row["relation_type"]
                inv_val = INVERSE_RELATIONSHIP_MAP.get(rt_val, rt_val)
                now = utc_now_iso()

                cur.execute("DELETE FROM issue_relationships WHERE id = ?;", (rel_id,))
                cur.execute("UPDATE issues SET updated_at = ? WHERE number IN (?, ?);", (now, src_num, tgt_num))
                self._log_activity(
                    cur,
                    src_num,
                    "relationship_removed",
                    actor_clean,
                    f"Removed link #{src_num} {rt_val} #{tgt_num}",
                    [{"field": "relationship", "old": f"{rt_val} #{tgt_num}", "new": None}],
                    created_at=now,
                )
                self._log_activity(
                    cur,
                    tgt_num,
                    "relationship_removed",
                    actor_clean,
                    f"Removed link #{tgt_num} {inv_val} #{src_num}",
                    [{"field": "relationship", "old": f"{inv_val} #{src_num}", "new": None}],
                    created_at=now,
                )
                self._record_workspace_event(
                    cur,
                    "relationship_removed",
                    src_num,
                    actor_clean,
                    f"Removed link #{src_num} {rt_val} #{tgt_num}",
                    {"relation_type": rt_val, "target_number": tgt_num},
                    created_at=now,
                )
                cur.execute("COMMIT;")
                return {"deleted": True, "id": rel_id}
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def list_relationships(self, number: int | str) -> list[dict[str, Any]]:
        num = parse_issue_number(number)
        with self._lock:
            cur = self._conn.cursor()
            self._ensure_issue_exists(cur, num)
            return self._list_relationships_cur(cur, num)

    # ------------------------------------------------------------------
    # Labels Management
    # ------------------------------------------------------------------
    def list_labels(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT l.name, l.color, l.created_at, COUNT(il.issue_number) AS issue_count
                FROM labels l
                LEFT JOIN issue_labels il ON il.label_name = l.name
                GROUP BY l.name
                ORDER BY LOWER(l.name) ASC, l.name ASC;
                """
            ).fetchall()
            return [
                {
                    "name": r["name"],
                    "color": r["color"],
                    "issue_count": int(r["issue_count"]),
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    def create_label(self, name: str, color: str = "#3b82f6") -> dict[str, Any]:
        clean_name = validate_label_name(name)
        clean_color = validate_hex_color(color)
        now = utc_now_iso()
        with self._lock:
            cur = self._begin_immediate()
            try:
                existing = cur.execute(
                    "SELECT name FROM labels WHERE name = ?;",
                    (clean_name,),
                ).fetchone()
                if existing is not None:
                    raise ConflictError(f"Label '{clean_name}' already exists.")
                cur.execute(
                    "INSERT INTO labels (name, color, created_at) VALUES (?, ?, ?);",
                    (clean_name, clean_color, now),
                )
                self._record_workspace_event(
                    cur,
                    "label_created",
                    None,
                    None,
                    f"Label '{clean_name}' created",
                    {"name": clean_name, "color": clean_color},
                    created_at=now,
                )
                cur.execute("COMMIT;")
                return {
                    "name": clean_name,
                    "color": clean_color,
                    "issue_count": 0,
                    "created_at": now,
                }
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def rename_label(
        self,
        old_name: str,
        new_name: str,
        color: str | None = None,
        *,
        actor: str | None = None,
    ) -> dict[str, Any]:
        clean_old = validate_label_name(old_name)
        clean_new = validate_label_name(new_name)
        actor_clean = _clean_actor(actor)
        with self._lock:
            cur = self._begin_immediate()
            try:
                existing = cur.execute("SELECT * FROM labels WHERE name = ?;", (clean_old,)).fetchone()
                if existing is None:
                    raise NotFoundError(f"Label '{clean_old}' not found.")
                if clean_new != clean_old:
                    dup = cur.execute("SELECT name FROM labels WHERE name = ?;", (clean_new,)).fetchone()
                    if dup is not None:
                        raise ConflictError(f"Label '{clean_new}' already exists.")
                new_color = validate_hex_color(color, default=existing["color"]) if color is not None else existing["color"]
                affected = cur.execute(
                    "SELECT issue_number FROM issue_labels WHERE label_name = ?;",
                    (clean_old,),
                ).fetchall()
                cur.execute(
                    "UPDATE labels SET name = ?, color = ? WHERE name = ?;",
                    (clean_new, new_color, clean_old),
                )
                now = utc_now_iso()
                if clean_new != clean_old:
                    for row in affected:
                        inum = int(row["issue_number"])
                        cur.execute("UPDATE issues SET updated_at = ? WHERE number = ?;", (now, inum))
                        self._log_activity(
                            cur,
                            inum,
                            "label_renamed",
                            actor_clean,
                            f"Label '{clean_old}' renamed to '{clean_new}'",
                            [{"field": "labels", "old": clean_old, "new": clean_new}],
                            created_at=now,
                        )
                        self._sync_fts(cur, inum)
                cnt = int(
                    cur.execute(
                        "SELECT COUNT(*) AS cnt FROM issue_labels WHERE label_name = ?;",
                        (clean_new,),
                    ).fetchone()["cnt"]
                )
                self._record_workspace_event(
                    cur,
                    "label_renamed",
                    None,
                    actor_clean,
                    f"Label '{clean_old}' renamed to '{clean_new}'",
                    {"old_name": clean_old, "new_name": clean_new, "color": new_color},
                    created_at=now,
                )
                cur.execute("COMMIT;")
                return {
                    "name": clean_new,
                    "color": new_color,
                    "issue_count": cnt,
                    "created_at": existing["created_at"],
                }
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def delete_label(self, name: str, *, actor: str | None = None) -> dict[str, Any]:
        clean_name = validate_label_name(name)
        actor_clean = _clean_actor(actor)
        with self._lock:
            cur = self._begin_immediate()
            try:
                existing = cur.execute("SELECT name FROM labels WHERE name = ?;", (clean_name,)).fetchone()
                if existing is None:
                    raise NotFoundError(f"Label '{clean_name}' not found.")
                affected = cur.execute(
                    "SELECT issue_number FROM issue_labels WHERE label_name = ?;",
                    (clean_name,),
                ).fetchall()
                now = utc_now_iso()
                for row in affected:
                    inum = int(row["issue_number"])
                    cur.execute("UPDATE issues SET updated_at = ? WHERE number = ?;", (now, inum))
                    self._log_activity(
                        cur,
                        inum,
                        "label_deleted",
                        actor_clean,
                        f"Label '{clean_name}' removed globally",
                        [{"field": "labels", "old": clean_name, "new": None}],
                        created_at=now,
                    )
                cur.execute("DELETE FROM labels WHERE name = ?;", (clean_name,))
                for row in affected:
                    self._sync_fts(cur, int(row["issue_number"]))
                self._record_workspace_event(
                    cur,
                    "label_deleted",
                    None,
                    actor_clean,
                    f"Label '{clean_name}' deleted",
                    {"name": clean_name},
                    created_at=now,
                )
                cur.execute("COMMIT;")
                return {"deleted": True, "name": clean_name}
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    # ------------------------------------------------------------------
    # Bulk Operations
    # ------------------------------------------------------------------
    def bulk_update(
        self,
        issue_numbers: Sequence[int | str],
        *,
        status: str | None = None,
        priority: str | None = None,
        issue_type: str | None = None,
        assignee: Any = ...,
        add_labels: Sequence[str] | None = None,
        remove_labels: Sequence[str] | None = None,
        set_labels: Sequence[str] | None = None,
        actor: str | None = None,
    ) -> dict[str, Any]:
        if not issue_numbers:
            raise ValidationError("At least one issue number must be specified for bulk update.")
        nums: list[int] = []
        seen: set[int] = set()
        for raw in issue_numbers:
            num = parse_issue_number(raw)
            if num not in seen:
                seen.add(num)
                nums.append(num)

        has_change = any(
            [
                status is not None,
                priority is not None,
                issue_type is not None,
                assignee is not ...,
                add_labels is not None,
                remove_labels is not None,
                set_labels is not None,
            ]
        )
        if not has_change:
            raise ValidationError("Specify at least one field to bulk update.")

        clean_status = validate_enum(status, VALID_STATUSES, "status") if status is not None else None
        clean_priority = validate_enum(priority, VALID_PRIORITIES, "priority") if priority is not None else None
        clean_type = validate_enum(issue_type, VALID_ISSUE_TYPES, "issue_type") if issue_type is not None else None
        clean_assignee = validate_optional_text(assignee) if assignee is not ... else ...
        norm_set = normalize_label_list(set_labels) if set_labels is not None else None
        norm_add = normalize_label_list(add_labels) if add_labels is not None else []
        norm_rem = set(normalize_label_list(remove_labels)) if remove_labels is not None else set()
        actor_clean = _clean_actor(actor)

        with self._lock:
            cur = self._begin_immediate()
            try:
                now = utc_now_iso()
                for num in nums:
                    existing = self._ensure_issue_exists(cur, num)
                    self._assert_not_protected_repo_cur(existing, "bulk-updated")
                    if clean_type == SINGLETON_REPO_TYPE:
                        if len(nums) > 1:
                            raise ConflictError("Cannot bulk-assign multiple issues to singleton 'repo' type.", code="duplicate_repo_issue")
                        if existing["issue_type"] != SINGLETON_REPO_TYPE:
                            self._assert_singleton_repo_available_cur(cur, exclude_number=num)
                            eff_st = clean_status if clean_status is not None else existing["status"]
                            if eff_st not in ("open", "in_progress"):
                                raise ValidationError(
                                    f"Cannot convert #{num} to singleton 'repo' while status is '{eff_st}' (must be open/in_progress).",
                                    code="repo_issue_protected",
                                )
                            if bool(existing["archived"]):
                                raise ValidationError(
                                    f"Cannot convert archived issue #{num} to singleton 'repo'.",
                                    code="repo_issue_protected",
                                )
                    changes: list[dict[str, Any]] = []
                    updates: dict[str, Any] = {}

                    if clean_status is not None:
                        if clean_status != existing["status"]:
                            changes.append({"field": "status", "old": existing["status"], "new": clean_status})
                            updates["status"] = clean_status
                            if clean_status in TERMINAL_STATUSES:
                                if existing["closed_at"] is None:
                                    updates["closed_at"] = now
                            elif existing["closed_at"] is not None:
                                updates["closed_at"] = None
                        else:
                            if clean_status in TERMINAL_STATUSES and existing["closed_at"] is None:
                                changes.append({"field": "closed_at", "old": None, "new": now})
                                updates["closed_at"] = now
                            elif clean_status not in TERMINAL_STATUSES and existing["closed_at"] is not None:
                                changes.append({"field": "closed_at", "old": existing["closed_at"], "new": None})
                                updates["closed_at"] = None

                    if clean_priority is not None and clean_priority != existing["priority"]:
                        changes.append({"field": "priority", "old": existing["priority"], "new": clean_priority})
                        updates["priority"] = clean_priority

                    if clean_type is not None and clean_type != existing["issue_type"]:
                        changes.append({"field": "issue_type", "old": existing["issue_type"], "new": clean_type})
                        updates["issue_type"] = clean_type

                    if clean_assignee is not ... and clean_assignee != existing["assignee"]:
                        changes.append({"field": "assignee", "old": existing["assignee"], "new": clean_assignee})
                        updates["assignee"] = clean_assignee

                    old_labels = self._get_issue_labels(cur, num)
                    new_labels: list[str] | None = None
                    if norm_set is not None or norm_add or norm_rem:
                        working = list(norm_set) if norm_set is not None else list(old_labels)
                        for lbl in norm_add:
                            if lbl not in working:
                                working.append(lbl)
                        if norm_rem:
                            working = [lbl for lbl in working if lbl not in norm_rem]
                        working = sorted(working, key=lambda s: (s.lower(), s))
                        if working != old_labels:
                            new_labels = working
                            changes.append({"field": "labels", "old": old_labels, "new": new_labels})

                    if updates or new_labels is not None:
                        updates["updated_at"] = now
                        set_clause = ", ".join(f"{k} = ?" for k in updates)
                        cur.execute(
                            f"UPDATE issues SET {set_clause} WHERE number = ?;",
                            [*updates.values(), num],
                        )
                        if new_labels is not None:
                            self._set_issue_labels(cur, num, new_labels, now)
                        self._log_activity(
                            cur,
                            num,
                            "bulk_updated",
                            actor_clean,
                            f"Bulk updated {', '.join(c['field'] for c in changes)}",
                            changes,
                            created_at=now,
                        )
                        self._sync_fts(cur, num)
                self._record_workspace_event(
                    cur,
                    "bulk_updated",
                    None,
                    actor_clean,
                    f"Bulk updated {len(nums)} issue(s)",
                    {"issue_numbers": nums},
                    created_at=now,
                )
                cur.execute("COMMIT;")
            except Exception:
                cur.execute("ROLLBACK;")
                raise

        return {"action": "update", "affected_count": len(nums), "issue_numbers": nums}

    def bulk_delete(self, issue_numbers: Sequence[int | str], *, actor: str | None = None) -> dict[str, Any]:
        from .backups import create_backup

        try:
            create_backup(self, reason="pre-bulk-delete", actor=actor)
        except Exception:
            pass
        if not issue_numbers:
            raise ValidationError("At least one issue number must be specified for bulk delete.")
        nums: list[int] = []
        seen: set[int] = set()
        for raw in issue_numbers:
            num = parse_issue_number(raw)
            if num not in seen:
                seen.add(num)
                nums.append(num)

        actor_clean = _clean_actor(actor)
        paths_to_unlink: list[Path] = []
        with self._lock:
            cur = self._begin_immediate()
            try:
                candidate_assets: set[str] = set()
                for num in nums:
                    existing_del = self._ensure_issue_exists(cur, num)
                    self._assert_not_protected_repo_cur(existing_del, "bulk-deleted")
                    candidate_assets |= self._collect_issue_asset_ids(cur, num)
                ph = ", ".join("?" for _ in nums)
                cur.execute(f"UPDATE issues SET parent_number = NULL WHERE parent_number IN ({ph});", nums)
                for num in nums:
                    cur.execute("DELETE FROM issues_fts WHERE issue_number = ?;", (num,))
                    cur.execute("DELETE FROM issues WHERE number = ?;", (num,))
                paths_to_unlink = self._cleanup_candidate_assets(cur, candidate_assets)
                self._record_workspace_event(
                    cur,
                    "bulk_deleted",
                    None,
                    actor_clean,
                    f"Bulk deleted {len(nums)} issue(s)",
                    {"issue_numbers": nums},
                )
                cur.execute("COMMIT;")
            except Exception:
                cur.execute("ROLLBACK;")
                raise
        self._unlink_paths(paths_to_unlink)
        return {"action": "delete", "affected_count": len(nums), "issue_numbers": nums}

    # ------------------------------------------------------------------
    # Rich-Text Comments
    # ------------------------------------------------------------------
    def _merge_auto_comment_tags(
        self,
        explicit_tags: Any,
        *,
        body_text: str,
        release_status: str | None = None,
        as_sync_point: bool = False,
    ) -> list[str]:
        tags = normalize_comment_tags(None if explicit_tags in (_UNSET, ...) else explicit_tags)
        if (as_sync_point or SYNC_POINT_MARKER.lower() in (body_text or "").lower()) and "sync-point" not in tags:
            tags.append("sync-point")
        if release_status == "released" and "release" not in tags:
            tags.append("release")
        return tags

    def add_comment(
        self,
        issue_number: int | str,
        body: str,
        *,
        author: str | None = None,
        tags: Sequence[str] | str | None = None,
        commit_sha: str | None = None,
        git_branch: str | None = None,
        release_tag: str | None = None,
        release_status: str | None = None,
        commit_url: str | None = None,
        release_url: str | None = None,
        allow_secrets: bool = False,
        redact_secrets: bool = False,
    ) -> dict[str, Any]:
        from .secrets_guard import enforce_secrets_policy

        num = parse_issue_number(issue_number)
        checked_sec, _ = enforce_secrets_policy(
            {"comment": body if isinstance(body, str) else None},
            allow_secrets=allow_secrets,
            redact_secrets=redact_secrets,
        )
        if isinstance(body, str) and checked_sec.get("comment") is not None:
            body = checked_sec["comment"] or body
        body_html, body_text, images = validate_mandatory_rich_text(body, field_label="Comment")
        author_clean = _clean_actor(author)
        trace = _validate_comment_traceability(
            commit_sha=commit_sha,
            git_branch=git_branch,
            release_tag=release_tag,
            release_status=release_status,
            commit_url=commit_url,
            release_url=release_url,
        )
        clean_tags = self._merge_auto_comment_tags(
            tags,
            body_text=body_text,
            release_status=trace["release_status"],
        )
        now = utc_now_iso()
        with self._lock:
            cur = self._begin_immediate()
            try:
                self._ensure_issue_exists(cur, num)
                cur.execute(
                    """
                    INSERT INTO comments (
                        issue_number, author, body, body_text, images_json, tags_json, is_edited,
                        commit_sha, git_branch, release_tag, release_status, commit_url, release_url,
                        created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        num,
                        author_clean,
                        body_html,
                        body_text,
                        json.dumps(images),
                        json.dumps(clean_tags),
                        trace["commit_sha"],
                        trace["git_branch"],
                        trace["release_tag"],
                        trace["release_status"],
                        trace["commit_url"],
                        trace["release_url"],
                        now,
                        now,
                    ),
                )
                cid = int(cur.lastrowid or 0)
                cur.execute("UPDATE issues SET updated_at = ? WHERE number = ?;", (now, num))
                self._log_activity(
                    cur,
                    num,
                    "comment_added",
                    author_clean,
                    f"Comment #{cid} added by {author_clean}",
                    [{"field": "comment", "old": None, "new": cid}],
                    created_at=now,
                )
                self._sync_fts(cur, num)
                self._record_workspace_event(
                    cur,
                    "comment_added",
                    num,
                    author_clean,
                    f"Comment #{cid} added on issue #{num}",
                    {"comment_id": cid},
                    created_at=now,
                )
                crow = cur.execute("SELECT * FROM comments WHERE id = ?;", (cid,)).fetchone()
                result = self._row_to_comment(crow, cur=cur)
                cur.execute("COMMIT;")
            except Exception:
                cur.execute("ROLLBACK;")
                raise
        self._dispatch_local_hooks_safe(
            "comment_added",
            issue_number=num,
            actor=author_clean,
            summary=f"Comment C-{cid} added on #{num}",
            payload={"comment_id": cid, "tags": clean_tags},
        )
        return result

    def list_comments(self, issue_number: int | str) -> list[dict[str, Any]]:
        num = parse_issue_number(issue_number)
        with self._lock:
            cur = self._conn.cursor()
            self._ensure_issue_exists(cur, num)
            return self._list_comments_cur(cur, num)

    def list_comments_paginated(
        self,
        *,
        issue_number: int | str | None = None,
        page: int | str = 1,
        per_page: int | str = 10,
        author: str | None = None,
        search: str | None = None,
        tags: Sequence[str] | str | None = None,
        sort_order: str | None = None,
        include_archived: bool = False,
    ) -> dict[str, Any]:
        """List comments for one issue or across the entire workspace with pagination and filters."""
        num = parse_issue_number(issue_number) if issue_number is not None else None
        page_i = parse_positive_int(page, "page")
        per_page_i = parse_positive_int(per_page, "per_page")
        if per_page_i > 200:
            raise ValidationError("per_page cannot exceed 200.")
        default_order = "asc" if num is not None else "desc"
        order_clean = validate_sort_order(sort_order if sort_order is not None else default_order)
        author_clean = validate_optional_text(author)
        search_clean = validate_optional_text(search)
        filter_tags = normalize_comment_tags(tags) if tags is not None else []

        with self._lock:
            cur = self._conn.cursor()
            if num is not None:
                self._ensure_issue_exists(cur, num)

            where: list[str] = []
            params: list[Any] = []
            if num is not None:
                where.append("c.issue_number = ?")
                params.append(num)
            elif not include_archived:
                where.append("i.archived = 0")

            if author_clean is not None:
                where.append("LOWER(c.author) = LOWER(?)")
                params.append(author_clean)

            if filter_tags:
                tag_conds = ["instr(c.tags_json, ?) > 0" for _ in filter_tags]
                where.append("(" + " OR ".join(tag_conds) + ")")
                params.extend(f'"{t}"' for t in filter_tags)

            if search_clean is not None:
                like_pat = f"%{search_clean.lower()}%"
                conds = [
                    "LOWER(c.body_text) LIKE ?",
                    "LOWER(c.author) LIKE ?",
                    "LOWER(i.summary) LIKE ?",
                    "LOWER('c-' || CAST(c.id AS TEXT)) LIKE ?",
                    "LOWER('#' || CAST(c.issue_number AS TEXT)) LIKE ?",
                    "LOWER(COALESCE(c.commit_sha, '')) LIKE ?",
                    "LOWER(COALESCE(c.release_tag, '')) LIKE ?",
                ]
                cond_params: list[Any] = [like_pat, like_pat, like_pat, like_pat, like_pat, like_pat, like_pat]
                try:
                    exact_cid = parse_comment_id(search_clean)
                    conds.append("c.id = ?")
                    cond_params.append(exact_cid)
                except ValidationError:
                    pass
                where.append("(" + " OR ".join(conds) + ")")
                params.extend(cond_params)

            where_sql = f"WHERE {' AND '.join(where)}" if where else ""
            total = int(
                cur.execute(
                    f"SELECT COUNT(*) AS cnt FROM comments c JOIN issues i ON i.number = c.issue_number {where_sql};",
                    params,
                ).fetchone()["cnt"]
            )
            total_pages = max(1, (total + per_page_i - 1) // per_page_i)
            clamped_page = min(page_i, total_pages)
            offset = (clamped_page - 1) * per_page_i
            order_sql = "ASC" if order_clean == "asc" else "DESC"

            rows = cur.execute(
                f"""
                SELECT
                    c.*,
                    i.summary AS issue_summary,
                    i.status AS issue_status,
                    i.priority AS issue_priority,
                    i.issue_type AS issue_type,
                    i.archived AS issue_archived
                FROM comments c
                JOIN issues i ON i.number = c.issue_number
                {where_sql}
                ORDER BY c.id {order_sql}
                LIMIT ? OFFSET ?;
                """,
                [*params, per_page_i, offset],
            ).fetchall()

            items: list[dict[str, Any]] = []
            for r in rows:
                inum = int(r["issue_number"])
                items.append(
                    self._row_to_comment(
                        r,
                        cur=cur,
                        issue_meta={
                            "issue_display_id": f"#{inum}",
                            "issue_summary": r["issue_summary"],
                            "issue_status": r["issue_status"],
                            "issue_priority": r["issue_priority"],
                            "issue_type": r["issue_type"],
                            "issue_archived": bool(r["issue_archived"]),
                        },
                    )
                )

            return {
                "issue_number": num,
                "items": items,
                "comments": items,
                "total": total,
                "page": clamped_page,
                "per_page": per_page_i,
                "total_pages": total_pages,
                "has_prev": clamped_page > 1,
                "has_next": clamped_page < total_pages,
                "first_page": 1,
                "prev_page": clamped_page - 1 if clamped_page > 1 else None,
                "next_page": clamped_page + 1 if clamped_page < total_pages else None,
                "last_page": total_pages,
                "sort_order": order_clean,
            }

    def get_comment(self, issue_number: int | str, comment_id: int | str) -> dict[str, Any]:
        num = parse_issue_number(issue_number)
        cid = parse_comment_id(comment_id)
        with self._lock:
            cur = self._conn.cursor()
            self._ensure_issue_exists(cur, num)
            crow = cur.execute(
                "SELECT * FROM comments WHERE id = ? AND issue_number = ?;",
                (cid, num),
            ).fetchone()
            if crow is None:
                raise NotFoundError(f"Comment #{cid} on issue #{num} not found.")
            return self._row_to_comment(crow, cur=cur)

    def get_comment_by_id(self, comment_id: int | str) -> dict[str, Any]:
        """Look up any comment directly by its globally unique comment ID (e.g. 12 or 'C-12')."""
        cid = parse_comment_id(comment_id)
        with self._lock:
            cur = self._conn.cursor()
            crow = cur.execute(
                """
                SELECT
                    c.*,
                    i.summary AS issue_summary,
                    i.status AS issue_status,
                    i.priority AS issue_priority,
                    i.issue_type AS issue_type,
                    i.archived AS issue_archived
                FROM comments c
                JOIN issues i ON i.number = c.issue_number
                WHERE c.id = ?;
                """,
                (cid,),
            ).fetchone()
            if crow is None:
                raise NotFoundError(f"Comment {format_comment_display_id(cid)} not found.")
            inum = int(crow["issue_number"])
            return self._row_to_comment(
                crow,
                cur=cur,
                issue_meta={
                    "issue_display_id": f"#{inum}",
                    "issue_summary": crow["issue_summary"],
                    "issue_status": crow["issue_status"],
                    "issue_priority": crow["issue_priority"],
                    "issue_type": crow["issue_type"],
                    "issue_archived": bool(crow["issue_archived"]),
                },
            )

    def _ensure_sync_point_body(self, body: str, *, allow_markdown: bool = True) -> tuple[str, str, list[dict[str, Any]]]:
        """Validate comment body and prepend [SYNC-POINT] marker if not already present."""
        body_html, body_text, images = validate_mandatory_rich_text(
            body, field_label="Comment", allow_markdown=allow_markdown
        )
        if SYNC_POINT_MARKER.lower() not in body_text.lower():
            tagged_html = f"<p><strong>{SYNC_POINT_MARKER}</strong></p>\n{body_html}"
            body_html, body_text, images = validate_mandatory_rich_text(
                tagged_html, field_label="Comment", allow_markdown=False
            )
        return body_html, body_text, images

    def _update_comment_in_tx(
        self,
        cur: sqlite3.Cursor,
        num: int,
        cid: int,
        existing: sqlite3.Row,
        body_html: str,
        body_text: str,
        images: list[dict[str, Any]],
        *,
        actor_clean: str,
        now: str,
        mark_edited: bool = True,
        trace_updates: dict[str, Any] | None = None,
        tags_update: Any = _UNSET,
    ) -> tuple[dict[str, Any], set[str]]:
        """Update comment row, issue timestamp, activity log, FTS index, and collect candidate orphan assets."""
        candidate_assets: set[str] = set()
        if body_html != existing["body"]:
            for img in json.loads(existing["images_json"] or "[]"):
                if img.get("asset_id"):
                    candidate_assets.add(str(img["asset_id"]))
        edited_flag = 1 if mark_edited else int(existing["is_edited"])
        merged_trace = {
            k: existing[k]
            for k in ("commit_sha", "git_branch", "release_tag", "release_status", "commit_url", "release_url")
        }
        if trace_updates:
            for k, v in trace_updates.items():
                if v is not _UNSET:
                    merged_trace[k] = v
        validated_trace = _validate_comment_traceability(**merged_trace)
        existing_tags = json.loads(existing["tags_json"] or "[]") if "tags_json" in set(existing.keys()) else []
        merged_tags = self._merge_auto_comment_tags(
            existing_tags if tags_update in (_UNSET, ...) else tags_update,
            body_text=body_text,
            release_status=validated_trace["release_status"],
        )
        cur.execute(
            """
            UPDATE comments
            SET body = ?, body_text = ?, images_json = ?, tags_json = ?, is_edited = ?,
                commit_sha = ?, git_branch = ?, release_tag = ?, release_status = ?, commit_url = ?, release_url = ?,
                updated_at = ?
            WHERE id = ? AND issue_number = ?;
            """,
            (
                body_html,
                body_text,
                json.dumps(images),
                json.dumps(merged_tags),
                edited_flag,
                validated_trace["commit_sha"],
                validated_trace["git_branch"],
                validated_trace["release_tag"],
                validated_trace["release_status"],
                validated_trace["commit_url"],
                validated_trace["release_url"],
                now,
                cid,
                num,
            ),
        )
        cur.execute("UPDATE issues SET updated_at = ? WHERE number = ?;", (now, num))
        self._log_activity(
            cur,
            num,
            "comment_edited",
            actor_clean,
            f"Comment #{cid} edited",
            [{"field": "comment", "old": existing["body_text"], "new": body_text}],
            created_at=now,
        )
        self._sync_fts(cur, num)
        self._record_workspace_event(
            cur,
            "comment_updated",
            num,
            actor_clean,
            f"Comment #{cid} updated on issue #{num}",
            {"comment_id": cid},
            created_at=now,
        )
        crow = cur.execute("SELECT * FROM comments WHERE id = ?;", (cid,)).fetchone()
        return self._row_to_comment(crow, cur=cur), candidate_assets

    def update_comment(
        self,
        issue_number: int | str,
        comment_id: int | str,
        body: str | None = None,
        *,
        actor: str | None = None,
        mark_edited: bool = True,
        tags: Any = _UNSET,
        commit_sha: Any = _UNSET,
        git_branch: Any = _UNSET,
        release_tag: Any = _UNSET,
        release_status: Any = _UNSET,
        commit_url: Any = _UNSET,
        release_url: Any = _UNSET,
        allow_secrets: bool = False,
        redact_secrets: bool = False,
    ) -> dict[str, Any]:
        from .secrets_guard import enforce_secrets_policy

        num = parse_issue_number(issue_number)
        cid = parse_comment_id(comment_id)
        if isinstance(body, str):
            checked_sec, _ = enforce_secrets_policy(
                {"comment": body},
                allow_secrets=allow_secrets,
                redact_secrets=redact_secrets,
            )
            body = checked_sec.get("comment") or body
        trace_updates = {
            "commit_sha": commit_sha,
            "git_branch": git_branch,
            "release_tag": release_tag,
            "release_status": release_status,
            "commit_url": commit_url,
            "release_url": release_url,
        }
        has_trace_update = any(v is not _UNSET for v in trace_updates.values()) or tags not in (_UNSET, ...)
        if body is None and not has_trace_update:
            raise ValidationError("Comment body, tags, or traceability update is required.")
        precomputed = validate_mandatory_rich_text(body, field_label="Comment") if body is not None else None
        actor_clean = _clean_actor(actor)
        now = utc_now_iso()
        paths_to_unlink: list[Path] = []
        with self._lock:
            cur = self._begin_immediate()
            try:
                self._ensure_issue_exists(cur, num)
                existing = cur.execute(
                    "SELECT * FROM comments WHERE id = ? AND issue_number = ?;",
                    (cid, num),
                ).fetchone()
                if existing is None:
                    raise NotFoundError(f"Comment #{cid} on issue #{num} not found.")
                if precomputed is not None:
                    body_html, body_text, images = precomputed
                else:
                    body_html = str(existing["body"])
                    body_text = str(existing["body_text"])
                    images = json.loads(existing["images_json"] or "[]")
                result, candidate_assets = self._update_comment_in_tx(
                    cur,
                    num,
                    cid,
                    existing,
                    body_html,
                    body_text,
                    images,
                    actor_clean=actor_clean,
                    now=now,
                    mark_edited=mark_edited,
                    trace_updates=trace_updates,
                    tags_update=tags,
                )
                if candidate_assets:
                    paths_to_unlink = self._cleanup_candidate_assets(cur, candidate_assets)
                cur.execute("COMMIT;")
            except Exception:
                cur.execute("ROLLBACK;")
                raise
        self._unlink_paths(paths_to_unlink)
        return result

    def append_comment(
        self,
        issue_number: int | str,
        comment_id: int | str,
        body: str,
        *,
        actor: str | None = None,
        mark_edited: bool = True,
        as_sync_point: bool = False,
        tags: Any = _UNSET,
        commit_sha: Any = _UNSET,
        git_branch: Any = _UNSET,
        release_tag: Any = _UNSET,
        release_status: Any = _UNSET,
        commit_url: Any = _UNSET,
        release_url: Any = _UNSET,
        allow_secrets: bool = False,
        redact_secrets: bool = False,
    ) -> dict[str, Any]:
        """Atomically append rich text onto an existing comment, optionally promoting it to [SYNC-POINT]."""
        from .secrets_guard import enforce_secrets_policy

        num = parse_issue_number(issue_number)
        cid = parse_comment_id(comment_id)
        if isinstance(body, str):
            checked_sec, _ = enforce_secrets_policy(
                {"comment": body},
                allow_secrets=allow_secrets,
                redact_secrets=redact_secrets,
            )
            body = checked_sec.get("comment") or body
        append_html, append_text, _ = validate_mandatory_rich_text(body, field_label="Comment")
        actor_clean = _clean_actor(actor)
        trace_updates = {
            "commit_sha": commit_sha,
            "git_branch": git_branch,
            "release_tag": release_tag,
            "release_status": release_status,
            "commit_url": commit_url,
            "release_url": release_url,
        }
        now = utc_now_iso()
        paths_to_unlink: list[Path] = []
        with self._lock:
            cur = self._begin_immediate()
            try:
                self._ensure_issue_exists(cur, num)
                existing = cur.execute(
                    "SELECT * FROM comments WHERE id = ? AND issue_number = ?;",
                    (cid, num),
                ).fetchone()
                if existing is None:
                    raise NotFoundError(f"Comment #{cid} on issue #{num} not found.")
                combined = f"{existing['body']}\n{append_html}"
                marker_lower = SYNC_POINT_MARKER.lower()
                existing_has_marker = marker_lower in (existing["body_text"] or "").lower()
                append_has_marker = marker_lower in append_text.lower()
                if as_sync_point and not existing_has_marker and not append_has_marker:
                    combined = f"<p><strong>{SYNC_POINT_MARKER}</strong></p>\n{combined}"
                body_html, body_text, images = validate_mandatory_rich_text(
                    combined, field_label="Comment", allow_markdown=False
                )
                result, candidate_assets = self._update_comment_in_tx(
                    cur,
                    num,
                    cid,
                    existing,
                    body_html,
                    body_text,
                    images,
                    actor_clean=actor_clean,
                    now=now,
                    mark_edited=mark_edited,
                    trace_updates=trace_updates,
                    tags_update=tags,
                )
                if candidate_assets:
                    paths_to_unlink = self._cleanup_candidate_assets(cur, candidate_assets)
                cur.execute("COMMIT;")
            except Exception:
                cur.execute("ROLLBACK;")
                raise
        self._unlink_paths(paths_to_unlink)
        return result

    def sync_comment(
        self,
        issue_number: int | str,
        body: str | None = None,
        *,
        comment_id: int | str | None = None,
        replace_latest: bool = False,
        author: str | None = None,
        tags: Any = _UNSET,
        commit_sha: Any = _UNSET,
        git_branch: Any = _UNSET,
        release_tag: Any = _UNSET,
        release_status: Any = _UNSET,
        commit_url: Any = _UNSET,
        release_url: Any = _UNSET,
        allow_secrets: bool = False,
        redact_secrets: bool = False,
    ) -> dict[str, Any]:
        """Add or update a [SYNC-POINT] comment on an issue for seamless agent handoff."""
        from .secrets_guard import enforce_secrets_policy

        num = parse_issue_number(issue_number)
        if isinstance(body, str):
            checked_sec, _ = enforce_secrets_policy(
                {"comment": body},
                allow_secrets=allow_secrets,
                redact_secrets=redact_secrets,
            )
            body = checked_sec.get("comment") or body
        if comment_id is not None and replace_latest:
            raise ValidationError("Cannot combine comment_id and replace_latest when syncing a comment.")
        if body is None and comment_id is None:
            raise ValidationError("Comment is required and cannot be empty.")
        precomputed: tuple[str, str, list[dict[str, Any]]] | None = None
        if body is not None:
            precomputed = self._ensure_sync_point_body(body)
        author_clean = _clean_actor(author)
        trace_updates = {
            "commit_sha": commit_sha,
            "git_branch": git_branch,
            "release_tag": release_tag,
            "release_status": release_status,
            "commit_url": commit_url,
            "release_url": release_url,
        }
        now = utc_now_iso()
        paths_to_unlink: list[Path] = []
        with self._lock:
            cur = self._begin_immediate()
            try:
                self._ensure_issue_exists(cur, num)
                target_row: sqlite3.Row | None = None
                if comment_id is not None:
                    cid = parse_comment_id(comment_id)
                    target_row = cur.execute(
                        "SELECT * FROM comments WHERE id = ? AND issue_number = ?;",
                        (cid, num),
                    ).fetchone()
                    if target_row is None:
                        raise NotFoundError(f"Comment #{cid} on issue #{num} not found.")
                elif replace_latest:
                    target_row = cur.execute(
                        """
                        SELECT * FROM comments
                        WHERE issue_number = ? AND LOWER(body_text) LIKE '%[sync-point]%'
                        ORDER BY id DESC LIMIT 1;
                        """,
                        (num,),
                    ).fetchone()

                if precomputed is not None:
                    body_html, body_text, images = precomputed
                else:
                    assert target_row is not None
                    body_html, body_text, images = self._ensure_sync_point_body(
                        target_row["body"], allow_markdown=False
                    )

                has_explicit_tags = tags not in (_UNSET, ..., None)
                if target_row is not None:
                    merged_sync_tags = (
                        self._merge_auto_comment_tags(
                            [*json.loads(target_row["tags_json"] or "[]"), *normalize_comment_tags(tags)],
                            body_text=body_text,
                            as_sync_point=True,
                        )
                        if has_explicit_tags
                        else _UNSET
                    )
                    result, candidate_assets = self._update_comment_in_tx(
                        cur,
                        num,
                        int(target_row["id"]),
                        target_row,
                        body_html,
                        body_text,
                        images,
                        actor_clean=author_clean,
                        now=now,
                        mark_edited=True,
                        trace_updates=trace_updates,
                        tags_update=merged_sync_tags,
                    )
                    if candidate_assets:
                        paths_to_unlink = self._cleanup_candidate_assets(cur, candidate_assets)
                else:
                    new_trace = _validate_comment_traceability(
                        commit_sha=None if commit_sha is _UNSET else commit_sha,
                        git_branch=None if git_branch is _UNSET else git_branch,
                        release_tag=None if release_tag is _UNSET else release_tag,
                        release_status=None if release_status is _UNSET else release_status,
                        commit_url=None if commit_url is _UNSET else commit_url,
                        release_url=None if release_url is _UNSET else release_url,
                    )
                    sync_tags = self._merge_auto_comment_tags(
                        tags if has_explicit_tags else None,
                        body_text=body_text,
                        release_status=new_trace["release_status"],
                        as_sync_point=True,
                    )
                    cur.execute(
                        """
                        INSERT INTO comments (
                            issue_number, author, body, body_text, images_json, tags_json, is_edited,
                            commit_sha, git_branch, release_tag, release_status, commit_url, release_url,
                            created_at, updated_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            num,
                            author_clean,
                            body_html,
                            body_text,
                            json.dumps(images),
                            json.dumps(sync_tags),
                            new_trace["commit_sha"],
                            new_trace["git_branch"],
                            new_trace["release_tag"],
                            new_trace["release_status"],
                            new_trace["commit_url"],
                            new_trace["release_url"],
                            now,
                            now,
                        ),
                    )
                    cid = int(cur.lastrowid or 0)
                    cur.execute("UPDATE issues SET updated_at = ? WHERE number = ?;", (now, num))
                    self._log_activity(
                        cur,
                        num,
                        "comment_added",
                        author_clean,
                        f"Comment #{cid} added by {author_clean}",
                        [{"field": "comment", "old": None, "new": cid}],
                        created_at=now,
                    )
                    self._sync_fts(cur, num)
                    self._record_workspace_event(
                        cur,
                        "comment_added",
                        num,
                        author_clean,
                        f"Sync-point comment #{cid} added on issue #{num}",
                        {"comment_id": cid, "sync_point": True},
                        created_at=now,
                    )
                    crow = cur.execute("SELECT * FROM comments WHERE id = ?;", (cid,)).fetchone()
                    result = self._row_to_comment(crow, cur=cur)
                cur.execute("COMMIT;")
            except Exception:
                cur.execute("ROLLBACK;")
                raise
        self._unlink_paths(paths_to_unlink)
        return result

    def delete_comment(
        self,
        issue_number: int | str,
        comment_id: int | str,
        *,
        actor: str | None = None,
    ) -> dict[str, Any]:
        num = parse_issue_number(issue_number)
        cid = parse_comment_id(comment_id)
        actor_clean = _clean_actor(actor)
        now = utc_now_iso()
        paths_to_unlink: list[Path] = []
        with self._lock:
            cur = self._begin_immediate()
            try:
                self._ensure_issue_exists(cur, num)
                existing = cur.execute(
                    "SELECT * FROM comments WHERE id = ? AND issue_number = ?;",
                    (cid, num),
                ).fetchone()
                if existing is None:
                    raise NotFoundError(f"Comment #{cid} on issue #{num} not found.")
                candidate_assets: set[str] = set()
                for img in json.loads(existing["images_json"] or "[]"):
                    if img.get("asset_id"):
                        candidate_assets.add(str(img["asset_id"]))
                for arow in cur.execute(
                    "SELECT asset_id FROM issue_attachments WHERE comment_id = ?;",
                    (cid,),
                ).fetchall():
                    if arow["asset_id"]:
                        candidate_assets.add(str(arow["asset_id"]))
                cur.execute("DELETE FROM comments WHERE id = ? AND issue_number = ?;", (cid, num))
                cur.execute("UPDATE issues SET updated_at = ? WHERE number = ?;", (now, num))
                self._log_activity(
                    cur,
                    num,
                    "comment_deleted",
                    actor_clean,
                    f"Comment #{cid} deleted",
                    [{"field": "comment", "old": cid, "new": None}],
                    created_at=now,
                )
                self._sync_fts(cur, num)
                self._record_workspace_event(
                    cur,
                    "comment_deleted",
                    num,
                    actor_clean,
                    f"Comment #{cid} deleted on issue #{num}",
                    {"comment_id": cid},
                    created_at=now,
                )
                paths_to_unlink = self._cleanup_candidate_assets(cur, candidate_assets)
                cur.execute("COMMIT;")
            except Exception:
                cur.execute("ROLLBACK;")
                raise
        self._unlink_paths(paths_to_unlink)
        return {"deleted": True, "id": cid, "issue_number": num}

    # ------------------------------------------------------------------
    # Activity Audit Log & Metadata
    # ------------------------------------------------------------------
    def get_activity_log(self, number: int | str) -> list[dict[str, Any]]:
        num = parse_issue_number(number)
        with self._lock:
            cur = self._conn.cursor()
            self._ensure_issue_exists(cur, num)
            return self._get_activity_cur(cur, num)

    def provenance_info(self) -> dict[str, Any]:
        """Return verified workspace provenance metadata from marker and SQLite itrack_meta."""
        with self._lock:
            rows = {
                str(r["key"]): str(r["value"])
                for r in self._conn.execute("SELECT key, value FROM itrack_meta;").fetchall()
            }
        marker = self._provenance.get("marker") or {}
        schema_ver_raw = marker.get("schema_version", rows.get("schema_version", PROVENANCE_SCHEMA_VERSION))
        try:
            schema_version = int(schema_ver_raw)
        except (TypeError, ValueError):
            schema_version = PROVENANCE_SCHEMA_VERSION
        return {
            "app": str(marker.get("app") or rows.get("app") or PROVENANCE_APP_ID),
            "marker": str(marker.get("marker") or rows.get("marker") or PROVENANCE_MARKER_TYPE),
            "schema_version": schema_version,
            "workspace_id": str(marker.get("workspace_id") or rows.get("workspace_id") or ""),
            "created_at": str(marker.get("created_at") or rows.get("created_at") or ""),
            "marker_file": str(self._data_dir / PROVENANCE_MARKER_FILENAME),
            "data_dir": str(self._data_dir),
            "provenance_verified": True,
        }

    def get_metadata_options(self) -> dict[str, Any]:
        with self._lock:
            cur = self._conn.cursor()
            labels = self.list_labels()
            milestones = [
                r["milestone"]
                for r in cur.execute(
                    "SELECT DISTINCT milestone FROM issues WHERE milestone IS NOT NULL AND milestone != '' ORDER BY LOWER(milestone);"
                ).fetchall()
            ]
            assignees = [
                r["assignee"]
                for r in cur.execute(
                    "SELECT DISTINCT assignee FROM issues WHERE assignee IS NOT NULL AND assignee != '' ORDER BY LOWER(assignee);"
                ).fetchall()
            ]
            reporters = [
                r["reporter"]
                for r in cur.execute(
                    "SELECT DISTINCT reporter FROM issues WHERE reporter IS NOT NULL AND reporter != '' ORDER BY LOWER(reporter);"
                ).fetchall()
            ]
        return {
            "statuses": list(VALID_STATUSES),
            "priorities": list(VALID_PRIORITIES),
            "issue_types": list(VALID_ISSUE_TYPES),
            "relationship_types": list(VALID_RELATIONSHIP_TYPES),
            "comment_tags": list(VALID_COMMENT_TAGS),
            "review_states": list(VALID_REVIEW_STATES),
            "remote_providers": list(VALID_REMOTE_PROVIDERS),
            "labels": labels,
            "milestones": milestones,
            "assignees": assignees,
            "reporters": reporters,
            "workspace": self.provenance_info(),
        }

    # ------------------------------------------------------------------
    # Ready Queue & Atomic Claiming
    # ------------------------------------------------------------------
    def _ready_where_and_params(
        self,
        *,
        issue_type: Sequence[str] | str | None = None,
        priority: Sequence[str] | str | None = None,
        labels: Sequence[str] | str | None = None,
        assignee: str | None = None,
        reporter: str | None = None,
        milestone: str | None = None,
        search: str | None = None,
    ) -> tuple[str, list[Any]]:
        issue_types = _normalize_multi_filter(issue_type, VALID_ISSUE_TYPES, "issue_type")
        priorities = _normalize_multi_filter(priority, VALID_PRIORITIES, "priority")
        filter_labels = normalize_label_list(labels)
        clean_assignee = validate_optional_text(assignee)
        clean_reporter = validate_optional_text(reporter)
        clean_milestone = validate_optional_text(milestone)
        clean_search = validate_optional_text(search) or ""

        where_clauses: list[str] = [
            "i.archived = 0",
            "i.status = 'open'",
            f"i.issue_type != '{SINGLETON_REPO_TYPE}'",
            (
                "NOT EXISTS ("
                "SELECT 1 FROM issue_relationships r "
                "JOIN issues b ON b.number = (CASE WHEN r.relation_type = 'blocked_by' THEN r.target_number ELSE r.source_number END) "
                "WHERE ((r.source_number = i.number AND r.relation_type = 'blocked_by') "
                "OR (r.target_number = i.number AND r.relation_type = 'blocks')) "
                "AND b.archived = 0 AND b.status NOT IN ('resolved', 'closed', 'canceled'))"
            ),
        ]
        params: list[Any] = []
        if priorities:
            ph = ", ".join("?" for _ in priorities)
            where_clauses.append(f"i.priority IN ({ph})")
            params.extend(priorities)
        if issue_types:
            ph = ", ".join("?" for _ in issue_types)
            where_clauses.append(f"i.issue_type IN ({ph})")
            params.extend(issue_types)
        for lbl in filter_labels:
            where_clauses.append(
                "EXISTS (SELECT 1 FROM issue_labels il WHERE il.issue_number = i.number AND il.label_name = ?)"
            )
            params.append(lbl)
        if clean_assignee is not None:
            where_clauses.append("i.assignee = ?")
            params.append(clean_assignee)
        if clean_reporter is not None:
            where_clauses.append("i.reporter = ?")
            params.append(clean_reporter)
        if clean_milestone is not None:
            where_clauses.append("i.milestone = ?")
            params.append(clean_milestone)
        if clean_search:
            like_pat = f"%{_escape_like(clean_search)}%"
            where_clauses.append(
                "(CAST(i.number AS TEXT) = ? OR i.summary LIKE ? ESCAPE '\\' OR i.description_text LIKE ? ESCAPE '\\')"
            )
            params.extend([clean_search.lstrip("#"), like_pat, like_pat])
        return "WHERE " + " AND ".join(where_clauses), params

    _READY_ORDER_SQL: str = """
        CASE i.priority WHEN 'critical' THEN 4 WHEN 'high' THEN 3 WHEN 'medium' THEN 2 WHEN 'low' THEN 1 ELSE 0 END DESC,
        (
            SELECT COUNT(*) FROM issue_relationships r2
            WHERE (r2.source_number = i.number AND r2.relation_type = 'blocks')
               OR (r2.target_number = i.number AND r2.relation_type = 'blocked_by')
        ) DESC,
        i.number ASC
    """

    def _active_scope_conflicts_cur(
        self,
        cur: sqlite3.Cursor,
        candidate_scopes: Sequence[str],
        *,
        exclude_number: int | None = None,
    ) -> list[dict[str, Any]]:
        if not candidate_scopes:
            return []
        active_rows = cur.execute(
            "SELECT number, summary, status, claimed_by, assignee, file_scopes_json "
            "FROM issues WHERE archived = 0 AND status = 'in_progress' AND file_scopes_json != '[]';"
        ).fetchall()
        conflicts: list[dict[str, Any]] = []
        for r in active_rows:
            r_num = int(r["number"])
            if exclude_number is not None and r_num == exclude_number:
                continue
            other_scopes = json.loads(r["file_scopes_json"] or "[]")
            overlaps = file_scopes_overlap(list(candidate_scopes), other_scopes)
            if overlaps:
                conflicts.append(
                    {
                        "issue_number": r_num,
                        "display_id": f"#{r_num}",
                        "summary": r["summary"],
                        "claimed_by": r["claimed_by"] or r["assignee"],
                        "overlaps": overlaps,
                    }
                )
        return conflicts

    def list_ready_issues(
        self,
        *,
        page: int = 1,
        per_page: int = 10,
        issue_type: Sequence[str] | str | None = None,
        priority: Sequence[str] | str | None = None,
        labels: Sequence[str] | str | None = None,
        assignee: str | None = None,
        reporter: str | None = None,
        milestone: str | None = None,
        search: str | None = None,
        avoid_scope_conflicts: bool = False,
    ) -> dict[str, Any]:
        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            raise ValidationError("page must be an integer >= 1.")
        if isinstance(per_page, bool) or not isinstance(per_page, int) or per_page < 1 or per_page > 500:
            raise ValidationError("per_page must be an integer between 1 and 500.")

        where_sql, params = self._ready_where_and_params(
            issue_type=issue_type,
            priority=priority,
            labels=labels,
            assignee=assignee,
            reporter=reporter,
            milestone=milestone,
            search=search,
        )
        with self._lock:
            cur = self._conn.cursor()
            if avoid_scope_conflicts:
                all_rows = cur.execute(
                    f"SELECT i.* FROM issues i {where_sql} ORDER BY {self._READY_ORDER_SQL};",
                    params,
                ).fetchall()
                filtered_items: list[dict[str, Any]] = []
                for r in all_rows:
                    item = self._row_to_issue_summary(cur, r)
                    conflicts = self._active_scope_conflicts_cur(cur, item["file_scopes"], exclude_number=item["number"])
                    item["scope_conflicts"] = conflicts
                    if not conflicts:
                        filtered_items.append(item)
                total = len(filtered_items)
                total_pages = max(1, (total + per_page - 1) // per_page)
                page = min(page, total_pages)
                offset = (page - 1) * per_page
                items = filtered_items[offset : offset + per_page]
            else:
                total = int(
                    cur.execute(
                        f"SELECT COUNT(*) AS cnt FROM issues i {where_sql};",
                        params,
                    ).fetchone()["cnt"]
                )
                total_pages = max(1, (total + per_page - 1) // per_page)
                page = min(page, total_pages)
                offset = (page - 1) * per_page
                rows = cur.execute(
                    f"SELECT i.* FROM issues i {where_sql} ORDER BY {self._READY_ORDER_SQL} LIMIT ? OFFSET ?;",
                    [*params, per_page, offset],
                ).fetchall()
                items = []
                for r in rows:
                    item = self._row_to_issue_summary(cur, r)
                    item["scope_conflicts"] = self._active_scope_conflicts_cur(
                        cur, item["file_scopes"], exclude_number=item["number"]
                    )
                    items.append(item)

        has_prev = page > 1
        has_next = page < total_pages
        return {
            "items": items,
            "issues": list(items),
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
            "has_prev": has_prev,
            "has_next": has_next,
            "first_page": 1,
            "prev_page": (page - 1) if has_prev else None,
            "next_page": (page + 1) if has_next else None,
            "last_page": total_pages,
        }

    def _claim_issue_in_tx(
        self,
        cur: sqlite3.Cursor,
        existing: sqlite3.Row,
        *,
        actor_clean: str,
        force: bool,
        ttl_seconds: int | None = None,
        strict_scopes: bool = False,
    ) -> dict[str, Any]:
        num = int(existing["number"])
        self._assert_not_protected_repo_cur(existing, "claimed")
        if bool(existing["archived"]):
            raise ConflictError(
                f"Issue #{num} is archived and cannot be claimed.",
                code="already_claimed",
            )
        if existing["status"] != "open":
            raise ConflictError(
                f"Issue #{num} cannot be claimed because its status is '{existing['status']}' (expected 'open').",
                code="already_claimed",
            )
        if not force and not self._is_issue_ready_cur(cur, existing):
            raise ConflictError(
                f"Issue #{num} has unresolved blocking dependencies. Resolve blockers or pass force=True.",
                code="issue_blocked",
            )
        cand_scopes = json.loads(existing["file_scopes_json"] or "[]") if "file_scopes_json" in set(existing.keys()) else []
        scope_conflicts = self._active_scope_conflicts_cur(cur, cand_scopes, exclude_number=num)
        if strict_scopes and not force and scope_conflicts:
            conflict_ids = ", ".join(c["display_id"] for c in scope_conflicts)
            raise ConflictError(
                f"Issue #{num} file scopes overlap active in_progress issue(s): {conflict_ids}. Pass force=True to override.",
                code="scope_conflict",
            )
        now = utc_now_iso()
        expires_at: str | None = None
        if ttl_seconds is not None:
            exp_dt = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=ttl_seconds)
            expires_at = exp_dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        cur.execute(
            """
            UPDATE issues
            SET status = 'in_progress', assignee = ?, claimed_by = ?, claimed_at = ?,
                claim_expires_at = ?, claim_heartbeat_at = ?, updated_at = ?, closed_at = NULL
            WHERE number = ?;
            """,
            (actor_clean, actor_clean, now, expires_at, now, now, num),
        )
        changes: list[dict[str, Any]] = [
            {"field": "status", "old": existing["status"], "new": "in_progress"},
            {"field": "claimed_by", "old": existing["claimed_by"], "new": actor_clean},
        ]
        if existing["assignee"] != actor_clean:
            changes.append({"field": "assignee", "old": existing["assignee"], "new": actor_clean})
        if expires_at is not None:
            changes.append({"field": "claim_expires_at", "old": existing["claim_expires_at"], "new": expires_at})
        self._log_activity(
            cur,
            num,
            "issue_claimed",
            actor_clean,
            f"Issue #{num} claimed by {actor_clean}" + (f" (lease ttl={ttl_seconds}s)" if ttl_seconds else ""),
            changes,
            created_at=now,
        )
        self._sync_fts(cur, num)
        self._record_workspace_event(
            cur,
            "issue_claimed",
            num,
            actor_clean,
            f"Issue #{num} claimed by {actor_clean}",
            {"claimed_by": actor_clean, "claimed_at": now, "claim_expires_at": expires_at},
            created_at=now,
        )
        row = self._ensure_issue_exists(cur, num)
        detail = self._build_issue_detail(cur, row)
        detail["scope_conflicts"] = scope_conflicts
        return detail

    def claim_issue(
        self,
        number: int | str,
        *,
        actor: str | None = None,
        force: bool = False,
        ttl: int | float | str | None = None,
        strict_scopes: bool = False,
    ) -> dict[str, Any]:
        num = parse_issue_number(number)
        actor_clean = _clean_actor(actor)
        ttl_sec = parse_duration_seconds(ttl, field_name="ttl")
        with self._lock:
            cur = self._begin_immediate()
            try:
                existing = self._ensure_issue_exists(cur, num)
                result = self._claim_issue_in_tx(
                    cur,
                    existing,
                    actor_clean=actor_clean,
                    force=bool(force),
                    ttl_seconds=ttl_sec,
                    strict_scopes=bool(strict_scopes),
                )
                cur.execute("COMMIT;")
                return result
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def claim_next_issue(
        self,
        *,
        actor: str | None = None,
        issue_type: Sequence[str] | str | None = None,
        priority: Sequence[str] | str | None = None,
        labels: Sequence[str] | str | None = None,
        milestone: str | None = None,
        ttl: int | float | str | None = None,
        avoid_scope_conflicts: bool = False,
    ) -> dict[str, Any]:
        actor_clean = _clean_actor(actor)
        ttl_sec = parse_duration_seconds(ttl, field_name="ttl")
        where_sql, params = self._ready_where_and_params(
            issue_type=issue_type,
            priority=priority,
            labels=labels,
            milestone=milestone,
        )
        with self._lock:
            cur = self._begin_immediate()
            try:
                rows = cur.execute(
                    f"SELECT i.* FROM issues i {where_sql} ORDER BY {self._READY_ORDER_SQL};",
                    params,
                ).fetchall()
                candidate: sqlite3.Row | None = None
                for row in rows:
                    if avoid_scope_conflicts:
                        cand_scopes = json.loads(row["file_scopes_json"] or "[]")
                        if self._active_scope_conflicts_cur(cur, cand_scopes, exclude_number=int(row["number"])):
                            continue
                    candidate = row
                    break
                if candidate is None:
                    raise NotFoundError(
                        "No ready unblocked issues available to claim.",
                        code="no_ready_issues",
                    )
                result = self._claim_issue_in_tx(
                    cur,
                    candidate,
                    actor_clean=actor_clean,
                    force=False,
                    ttl_seconds=ttl_sec,
                    strict_scopes=bool(avoid_scope_conflicts),
                )
                cur.execute("COMMIT;")
                return result
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    # ------------------------------------------------------------------
    # Acceptance Checklists
    # ------------------------------------------------------------------
    def list_checklist(self, issue_number: int | str) -> list[dict[str, Any]]:
        num = parse_issue_number(issue_number)
        with self._lock:
            cur = self._conn.cursor()
            self._ensure_issue_exists(cur, num)
            return self._list_checklist_cur(cur, num)

    def add_checklist_item(
        self,
        issue_number: int | str,
        title: str,
        *,
        completed: bool = False,
        position: int | None = None,
        actor: str | None = None,
    ) -> dict[str, Any]:
        num = parse_issue_number(issue_number)
        clean_title = validate_checklist_text(title)
        if not isinstance(completed, bool):
            raise ValidationError("'completed' must be a boolean.")
        if position is not None and (isinstance(position, bool) or not isinstance(position, int) or position < 1):
            raise ValidationError("'position' must be a positive integer.")
        actor_clean = _clean_actor(actor)
        now = utc_now_iso()
        with self._lock:
            cur = self._begin_immediate()
            try:
                self._ensure_issue_exists(cur, num)
                if position is None:
                    max_row = cur.execute(
                        "SELECT COALESCE(MAX(position), 0) AS mx FROM issue_checklists WHERE issue_number = ?;",
                        (num,),
                    ).fetchone()
                    eff_pos = int(max_row["mx"]) + 1
                else:
                    eff_pos = position
                comp_flag = 1 if completed else 0
                comp_by = actor_clean if completed else None
                comp_at = now if completed else None
                cur.execute(
                    """
                    INSERT INTO issue_checklists (
                        issue_number, position, title, completed, created_by, completed_by, created_at, updated_at, completed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (num, eff_pos, clean_title, comp_flag, actor_clean, comp_by, now, now, comp_at),
                )
                item_id = int(cur.lastrowid or 0)
                cur.execute("UPDATE issues SET updated_at = ? WHERE number = ?;", (now, num))
                self._sync_fts(cur, num)
                self._log_activity(
                    cur,
                    num,
                    "checklist_added",
                    actor_clean,
                    f"Checklist item #{item_id} added: {clean_title}",
                    [{"field": "checklist", "old": None, "new": clean_title}],
                    created_at=now,
                )
                self._record_workspace_event(
                    cur,
                    "checklist_added",
                    num,
                    actor_clean,
                    f"Checklist item added on issue #{num}",
                    {"item_id": item_id, "title": clean_title},
                    created_at=now,
                )
                row = cur.execute("SELECT * FROM issue_checklists WHERE id = ?;", (item_id,)).fetchone()
                result = self._row_to_checklist_item(row)
                cur.execute("COMMIT;")
                return result
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def update_checklist_item(
        self,
        issue_number: int | str,
        item_id: int | str,
        *,
        title: str | None = None,
        completed: bool | None = None,
        position: int | None = None,
        actor: str | None = None,
    ) -> dict[str, Any]:
        num = parse_issue_number(issue_number)
        cid = parse_positive_int(item_id, "checklist_item_id")
        if title is None and completed is None and position is None:
            raise ValidationError("Provide title, completed, or position to update checklist item.")
        clean_title = validate_checklist_text(title) if title is not None else None
        if completed is not None and not isinstance(completed, bool):
            raise ValidationError("'completed' must be a boolean.")
        if position is not None and (isinstance(position, bool) or not isinstance(position, int) or position < 1):
            raise ValidationError("'position' must be a positive integer.")
        actor_clean = _clean_actor(actor)
        now = utc_now_iso()
        with self._lock:
            cur = self._begin_immediate()
            try:
                self._ensure_issue_exists(cur, num)
                existing = cur.execute(
                    "SELECT * FROM issue_checklists WHERE id = ? AND issue_number = ?;",
                    (cid, num),
                ).fetchone()
                if existing is None:
                    raise NotFoundError(f"Checklist item #{cid} on issue #{num} not found.")
                updates: dict[str, Any] = {}
                changes: list[dict[str, Any]] = []
                if clean_title is not None and clean_title != existing["title"]:
                    updates["title"] = clean_title
                    changes.append({"field": "checklist_title", "old": existing["title"], "new": clean_title})
                if position is not None and position != int(existing["position"]):
                    updates["position"] = position
                    changes.append({"field": "checklist_position", "old": int(existing["position"]), "new": position})
                if completed is not None and completed != bool(existing["completed"]):
                    updates["completed"] = 1 if completed else 0
                    updates["completed_by"] = actor_clean if completed else None
                    updates["completed_at"] = now if completed else None
                    changes.append({"field": "checklist_completed", "old": bool(existing["completed"]), "new": completed})
                if updates:
                    updates["updated_at"] = now
                    set_clause = ", ".join(f"{k} = ?" for k in updates)
                    cur.execute(
                        f"UPDATE issue_checklists SET {set_clause} WHERE id = ? AND issue_number = ?;",
                        [*updates.values(), cid, num],
                    )
                    cur.execute("UPDATE issues SET updated_at = ? WHERE number = ?;", (now, num))
                    self._sync_fts(cur, num)
                    self._log_activity(
                        cur,
                        num,
                        "checklist_updated",
                        actor_clean,
                        f"Checklist item #{cid} updated",
                        changes,
                        created_at=now,
                    )
                    self._record_workspace_event(
                        cur,
                        "checklist_updated",
                        num,
                        actor_clean,
                        f"Checklist item #{cid} updated on issue #{num}",
                        {"item_id": cid},
                        created_at=now,
                    )
                row = cur.execute("SELECT * FROM issue_checklists WHERE id = ?;", (cid,)).fetchone()
                result = self._row_to_checklist_item(row)
                cur.execute("COMMIT;")
                return result
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def toggle_checklist_item(
        self,
        issue_number: int | str,
        item_id: int | str,
        *,
        actor: str | None = None,
    ) -> dict[str, Any]:
        num = parse_issue_number(issue_number)
        cid = parse_positive_int(item_id, "checklist_item_id")
        with self._lock:
            cur = self._conn.cursor()
            self._ensure_issue_exists(cur, num)
            row = cur.execute(
                "SELECT completed FROM issue_checklists WHERE id = ? AND issue_number = ?;",
                (cid, num),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Checklist item #{cid} on issue #{num} not found.")
            target_completed = not bool(row["completed"])
        return self.update_checklist_item(num, cid, completed=target_completed, actor=actor)

    def delete_checklist_item(
        self,
        issue_number: int | str,
        item_id: int | str,
        *,
        actor: str | None = None,
    ) -> dict[str, Any]:
        num = parse_issue_number(issue_number)
        cid = parse_positive_int(item_id, "checklist_item_id")
        actor_clean = _clean_actor(actor)
        now = utc_now_iso()
        with self._lock:
            cur = self._begin_immediate()
            try:
                self._ensure_issue_exists(cur, num)
                existing = cur.execute(
                    "SELECT * FROM issue_checklists WHERE id = ? AND issue_number = ?;",
                    (cid, num),
                ).fetchone()
                if existing is None:
                    raise NotFoundError(f"Checklist item #{cid} on issue #{num} not found.")
                cur.execute("DELETE FROM issue_checklists WHERE id = ? AND issue_number = ?;", (cid, num))
                cur.execute("UPDATE issues SET updated_at = ? WHERE number = ?;", (now, num))
                self._sync_fts(cur, num)
                self._log_activity(
                    cur,
                    num,
                    "checklist_deleted",
                    actor_clean,
                    f"Checklist item #{cid} deleted: {existing['title']}",
                    [{"field": "checklist", "old": existing["title"], "new": None}],
                    created_at=now,
                )
                self._record_workspace_event(
                    cur,
                    "checklist_deleted",
                    num,
                    actor_clean,
                    f"Checklist item #{cid} deleted on issue #{num}",
                    {"item_id": cid},
                    created_at=now,
                )
                cur.execute("COMMIT;")
                return {"deleted": True, "id": cid, "issue_number": num}
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    # ------------------------------------------------------------------
    # Sub-Issues & Milestones
    # ------------------------------------------------------------------
    def list_subissues(self, parent_number: int | str) -> dict[str, Any]:
        p_num = parse_issue_number(parent_number)
        with self._lock:
            cur = self._conn.cursor()
            self._ensure_issue_exists(cur, p_num)
            subissues, progress = self._list_subissues_cur(cur, p_num)
        return {
            "parent_number": p_num,
            "subissues": subissues,
            "progress": progress,
        }

    def create_subissue(
        self,
        parent_number: int | str,
        summary: str,
        description: str,
        **kwargs: Any,
    ) -> dict[str, Any]:
        p_num = parse_issue_number(parent_number)
        kwargs = dict(kwargs)
        kwargs["parent_number"] = p_num
        return self.create_issue(summary, description, **kwargs)

    def list_milestones(self, *, include_archived: bool = False) -> list[dict[str, Any]]:
        from itrack_core.analytics import compute_milestone_rollups

        with self._lock:
            return compute_milestone_rollups(self._conn, include_archived=bool(include_archived))

    # ------------------------------------------------------------------
    # Kanban Board & Dependency Graph
    # ------------------------------------------------------------------
    def get_board_data(
        self,
        *,
        group_by: str | None = None,
        status: Sequence[str] | str | None = None,
        priority: Sequence[str] | str | None = None,
        issue_type: Sequence[str] | str | None = None,
        labels: Sequence[str] | str | None = None,
        assignee: str | None = None,
        reporter: str | None = None,
        milestone: str | None = None,
        search: str | None = None,
        ready_only: bool = False,
        parent_number: int | str | None = None,
        created_from: str | None = None,
        created_to: str | None = None,
        updated_from: str | None = None,
        updated_to: str | None = None,
        sort_by: str = "number",
        sort_order: str = "asc",
        include_archived: bool = False,
        archived_only: bool = False,
    ) -> dict[str, Any]:
        clean_group_by: str | None = None
        if group_by is not None and str(group_by).strip() and str(group_by).strip().lower() != "none":
            clean_group_by = validate_enum(str(group_by), VALID_BOARD_GROUP_BY, "group_by")

        # Collect all matching issues across pages up to 500 per page
        all_items: list[dict[str, Any]] = []
        page = 1
        while True:
            res = self.list_issues(
                page=page,
                per_page=500,
                status=status,
                priority=priority,
                issue_type=issue_type,
                labels=labels,
                assignee=assignee,
                reporter=reporter,
                milestone=milestone,
                search=search,
                sort_by=sort_by,
                sort_order=sort_order,
                include_archived=include_archived,
                archived_only=archived_only,
                ready_only=ready_only,
                parent_number=parent_number,
                created_from=created_from,
                created_to=created_to,
                updated_from=updated_from,
                updated_to=updated_to,
            )
            all_items.extend(res["items"])
            if not res["has_next"]:
                break
            page += 1

        explicit_types = _normalize_multi_filter(issue_type, VALID_ISSUE_TYPES, "issue_type")
        if SINGLETON_REPO_TYPE not in explicit_types:
            all_items = [it for it in all_items if it.get("issue_type") != SINGLETON_REPO_TYPE]
        columns: dict[str, list[dict[str, Any]]] = {st: [] for st in VALID_STATUSES}
        for item in all_items:
            st = item["status"]
            if st in columns:
                columns[st].append(item)

        swimlanes: list[dict[str, Any]] = []
        if clean_group_by is not None:
            lane_buckets: dict[str, dict[str, list[dict[str, Any]]]] = {}
            for item in all_items:
                if clean_group_by == "priority":
                    key = item["priority"]
                elif clean_group_by == "milestone":
                    key = item.get("milestone") or "(no milestone)"
                else:
                    key = item.get("assignee") or "(unassigned)"
                if key not in lane_buckets:
                    lane_buckets[key] = {st: [] for st in VALID_STATUSES}
                lane_buckets[key][item["status"]].append(item)

            if clean_group_by == "priority":
                ordered_keys: list[str] = [p for p in ("critical", "high", "medium", "low") if p in lane_buckets]
            else:
                ordered_keys = sorted(
                    lane_buckets,
                    key=lambda k: (k.startswith("("), k.lower(), k),
                )
            for key in ordered_keys:
                cols = lane_buckets[key]
                swimlanes.append(
                    {
                        "key": key,
                        "label": key,
                        "total": sum(len(v) for v in cols.values()),
                        "columns": cols,
                    }
                )

        return {
            "group_by": clean_group_by,
            "statuses": list(VALID_STATUSES),
            "total": len(all_items),
            "columns": columns,
            "swimlanes": swimlanes,
        }

    def get_dependency_graph(self, number: int | str) -> dict[str, Any]:
        root_num = parse_issue_number(number)
        with self._lock:
            cur = self._conn.cursor()
            self._ensure_issue_exists(cur, root_num)
            rel_rows = cur.execute(
                "SELECT id, source_number, relation_type, target_number FROM issue_relationships WHERE relation_type IN ('blocks', 'blocked_by');"
            ).fetchall()

            # Directed edges: blocker -> blocked
            forward: dict[int, set[int]] = {}
            backward: dict[int, set[int]] = {}
            for r in rel_rows:
                s = int(r["source_number"])
                t = int(r["target_number"])
                if r["relation_type"] == "blocks":
                    u, v = s, t
                else:
                    u, v = t, s
                forward.setdefault(u, set()).add(v)
                backward.setdefault(v, set()).add(u)

            depth_map: dict[int, int] = {root_num: 0}
            # Upstream BFS (blockers -> negative depth)
            q_up: list[int] = [root_num]
            while q_up:
                curr = q_up.pop(0)
                for prev_n in sorted(backward.get(curr, ())):
                    if prev_n not in depth_map:
                        depth_map[prev_n] = depth_map[curr] - 1
                        q_up.append(prev_n)
            # Downstream BFS (blocked -> positive depth)
            q_dn: list[int] = [root_num]
            while q_dn:
                curr = q_dn.pop(0)
                for nxt_n in sorted(forward.get(curr, ())):
                    if nxt_n not in depth_map:
                        depth_map[nxt_n] = depth_map[curr] + 1
                        q_dn.append(nxt_n)

            node_nums = sorted(depth_map.keys())
            ph = ", ".join("?" for _ in node_nums)
            issue_rows = cur.execute(
                f"SELECT * FROM issues WHERE number IN ({ph}) ORDER BY number ASC;",
                node_nums,
            ).fetchall()
            row_by_num = {int(r["number"]): r for r in issue_rows}

            nodes: list[dict[str, Any]] = []
            for n in sorted(node_nums, key=lambda x: (depth_map[x], x)):
                r = row_by_num[n]
                nodes.append(
                    {
                        "number": n,
                        "display_id": f"#{n}",
                        "summary": r["summary"],
                        "status": r["status"],
                        "priority": r["priority"],
                        "issue_type": r["issue_type"],
                        "is_root": n == root_num,
                        "is_ready": self._is_issue_ready_cur(cur, r),
                        "layer": depth_map[n],
                    }
                )

            edges: list[dict[str, Any]] = []
            seen_edges: set[tuple[int, int]] = set()
            for u in sorted(forward.keys()):
                if u not in depth_map:
                    continue
                for v in sorted(forward[u]):
                    if v in depth_map and (u, v) not in seen_edges:
                        seen_edges.add((u, v))
                        edges.append(
                            {
                                "from": u,
                                "to": v,
                                "relation_type": "blocks",
                            }
                        )

        return {
            "root_number": root_num,
            "nodes": nodes,
            "edges": edges,
            "node_count": len(nodes),
            "edge_count": len(edges),
        }

    # ------------------------------------------------------------------
    # Saved Views
    # ------------------------------------------------------------------
    @staticmethod
    def _row_to_saved_view(row: sqlite3.Row) -> dict[str, Any]:
        try:
            filters = json.loads(row["filters_json"] or "{}")
        except (TypeError, ValueError):
            filters = {}
        return {
            "id": int(row["id"]),
            "name": row["name"],
            "description": row["description"],
            "filters": filters if isinstance(filters, dict) else {},
            "sort_by": row["sort_by"],
            "sort_order": row["sort_order"],
            "view_mode": row["view_mode"],
            "group_by": row["group_by"],
            "created_by": row["created_by"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    @staticmethod
    def _normalize_view_filters(raw: dict[str, Any] | None) -> dict[str, Any]:
        if raw is None:
            return {}
        if not isinstance(raw, dict):
            raise ValidationError("Saved view 'filters' must be a JSON object.")
        allowed_keys = {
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
            "include_archived",
            "archived_only",
            "ready_only",
            "parent_number",
        }
        cleaned: dict[str, Any] = {}
        for k, v in raw.items():
            if k not in allowed_keys or v in (None, "", []):
                continue
            if k in ("include_archived", "archived_only", "ready_only"):
                cleaned[k] = bool(v)
            else:
                cleaned[k] = v
        return cleaned

    def list_saved_views(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM saved_views ORDER BY LOWER(name) ASC, id ASC;"
            ).fetchall()
            return [self._row_to_saved_view(r) for r in rows]

    def create_saved_view(
        self,
        name: str,
        *,
        description: str = "",
        filters: dict[str, Any] | None = None,
        sort_by: str = "number",
        sort_order: str = "asc",
        view_mode: str = "table",
        group_by: str | None = None,
        actor: str | None = None,
    ) -> dict[str, Any]:
        clean_name = validate_view_name(name)
        clean_desc = validate_optional_text(description) or ""
        clean_filters = self._normalize_view_filters(filters)
        clean_sort_by = validate_sort_by(sort_by)
        clean_sort_order = validate_sort_order(sort_order)
        clean_mode = validate_enum(view_mode or "table", VALID_VIEW_MODES, "view_mode")
        clean_group_by: str | None = None
        if group_by is not None and str(group_by).strip() and str(group_by).strip().lower() != "none":
            clean_group_by = validate_enum(str(group_by), VALID_BOARD_GROUP_BY, "group_by")
        actor_clean = _clean_actor(actor)
        now = utc_now_iso()
        with self._lock:
            cur = self._begin_immediate()
            try:
                dup = cur.execute("SELECT id FROM saved_views WHERE name = ?;", (clean_name,)).fetchone()
                if dup is not None:
                    raise ConflictError(f"Saved view '{clean_name}' already exists.", code="duplicate_view")
                cur.execute(
                    """
                    INSERT INTO saved_views (
                        name, description, filters_json, sort_by, sort_order, view_mode, group_by,
                        created_by, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        clean_name,
                        clean_desc,
                        json.dumps(clean_filters),
                        clean_sort_by,
                        clean_sort_order,
                        clean_mode,
                        clean_group_by,
                        actor_clean,
                        now,
                        now,
                    ),
                )
                vid = int(cur.lastrowid or 0)
                self._record_workspace_event(
                    cur,
                    "view_created",
                    None,
                    actor_clean,
                    f"Saved view '{clean_name}' created",
                    {"id": vid, "name": clean_name},
                    created_at=now,
                )
                row = cur.execute("SELECT * FROM saved_views WHERE id = ?;", (vid,)).fetchone()
                result = self._row_to_saved_view(row)
                cur.execute("COMMIT;")
                return result
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def _find_saved_view_row(self, cur: sqlite3.Cursor, ref: int | str) -> sqlite3.Row:
        if isinstance(ref, int) and not isinstance(ref, bool):
            row = cur.execute("SELECT * FROM saved_views WHERE id = ?;", (ref,)).fetchone()
        elif isinstance(ref, str):
            cleaned = ref.strip()
            if not cleaned:
                raise ValidationError("Saved view identifier or name cannot be empty.")
            row = cur.execute("SELECT * FROM saved_views WHERE name = ?;", (cleaned,)).fetchone()
            if row is None and cleaned.isascii() and cleaned.isdigit():
                row = cur.execute("SELECT * FROM saved_views WHERE id = ?;", (int(cleaned),)).fetchone()
        else:
            raise ValidationError("Invalid saved view identifier.")
        if row is None:
            raise NotFoundError(f"Saved view '{ref}' not found.")
        return row

    def get_saved_view(self, ref: int | str) -> dict[str, Any]:
        with self._lock:
            cur = self._conn.cursor()
            return self._row_to_saved_view(self._find_saved_view_row(cur, ref))

    def update_saved_view(
        self,
        ref: int | str,
        *,
        name: str | None = None,
        description: str | None = None,
        filters: dict[str, Any] | None = None,
        sort_by: str | None = None,
        sort_order: str | None = None,
        view_mode: str | None = None,
        group_by: Any = ...,
        actor: str | None = None,
    ) -> dict[str, Any]:
        actor_clean = _clean_actor(actor)
        now = utc_now_iso()
        with self._lock:
            cur = self._begin_immediate()
            try:
                existing = self._find_saved_view_row(cur, ref)
                vid = int(existing["id"])
                updates: dict[str, Any] = {}
                if name is not None:
                    new_name = validate_view_name(name)
                    if new_name != existing["name"]:
                        dup = cur.execute(
                            "SELECT id FROM saved_views WHERE name = ? AND id != ?;",
                            (new_name, vid),
                        ).fetchone()
                        if dup is not None:
                            raise ConflictError(f"Saved view '{new_name}' already exists.", code="duplicate_view")
                        updates["name"] = new_name
                if description is not None:
                    updates["description"] = validate_optional_text(description) or ""
                if filters is not None:
                    updates["filters_json"] = json.dumps(self._normalize_view_filters(filters))
                if sort_by is not None:
                    updates["sort_by"] = validate_sort_by(sort_by)
                if sort_order is not None:
                    updates["sort_order"] = validate_sort_order(sort_order)
                if view_mode is not None:
                    updates["view_mode"] = validate_enum(view_mode, VALID_VIEW_MODES, "view_mode")
                if group_by is not ...:
                    if group_by is None or str(group_by).strip().lower() in ("", "none"):
                        updates["group_by"] = None
                    else:
                        updates["group_by"] = validate_enum(str(group_by), VALID_BOARD_GROUP_BY, "group_by")
                if updates:
                    updates["updated_at"] = now
                    set_clause = ", ".join(f"{k} = ?" for k in updates)
                    cur.execute(
                        f"UPDATE saved_views SET {set_clause} WHERE id = ?;",
                        [*updates.values(), vid],
                    )
                    self._record_workspace_event(
                        cur,
                        "view_created",
                        None,
                        actor_clean,
                        f"Saved view '{updates.get('name', existing['name'])}' updated",
                        {"id": vid},
                        created_at=now,
                    )
                row = cur.execute("SELECT * FROM saved_views WHERE id = ?;", (vid,)).fetchone()
                result = self._row_to_saved_view(row)
                cur.execute("COMMIT;")
                return result
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def run_saved_view(self, ref: int | str, *, page: int = 1, per_page: int = 10) -> dict[str, Any]:
        view = self.get_saved_view(ref)
        f = dict(view["filters"])
        if view["view_mode"] == "board":
            results: dict[str, Any] = self.get_board_data(
                group_by=view["group_by"],
                status=f.get("status"),
                priority=f.get("priority"),
                issue_type=f.get("issue_type"),
                labels=f.get("labels"),
                assignee=f.get("assignee"),
                reporter=f.get("reporter"),
                milestone=f.get("milestone"),
                search=f.get("search"),
                ready_only=bool(f.get("ready_only", False)),
                include_archived=bool(f.get("include_archived", False)),
                archived_only=bool(f.get("archived_only", False)),
            )
        else:
            results = self.list_issues(
                page=page,
                per_page=per_page,
                status=f.get("status"),
                priority=f.get("priority"),
                issue_type=f.get("issue_type"),
                labels=f.get("labels"),
                assignee=f.get("assignee"),
                reporter=f.get("reporter"),
                milestone=f.get("milestone"),
                created_from=f.get("created_from"),
                created_to=f.get("created_to"),
                updated_from=f.get("updated_from"),
                updated_to=f.get("updated_to"),
                search=f.get("search"),
                sort_by=view["sort_by"],
                sort_order=view["sort_order"],
                include_archived=bool(f.get("include_archived", False)),
                archived_only=bool(f.get("archived_only", False)),
                ready_only=bool(f.get("ready_only", False)),
                parent_number=f.get("parent_number"),
            )
        return {"view": view, "results": results}

    def delete_saved_view(self, ref: int | str, *, actor: str | None = None) -> dict[str, Any]:
        actor_clean = _clean_actor(actor)
        with self._lock:
            cur = self._begin_immediate()
            try:
                existing = self._find_saved_view_row(cur, ref)
                vid = int(existing["id"])
                vname = existing["name"]
                cur.execute("DELETE FROM saved_views WHERE id = ?;", (vid,))
                self._record_workspace_event(
                    cur,
                    "view_deleted",
                    None,
                    actor_clean,
                    f"Saved view '{vname}' deleted",
                    {"id": vid, "name": vname},
                )
                cur.execute("COMMIT;")
                return {"deleted": True, "id": vid, "name": vname}
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    # ------------------------------------------------------------------
    # Git Commits Traceability
    # ------------------------------------------------------------------
    def list_commits(self, issue_number: int | str) -> list[dict[str, Any]]:
        num = parse_issue_number(issue_number)
        with self._lock:
            cur = self._conn.cursor()
            self._ensure_issue_exists(cur, num)
            return self._list_commits_cur(cur, num)

    def _insert_commit_cur(
        self,
        cur: sqlite3.Cursor,
        issue_number: int,
        *,
        sha: str,
        short_sha: str,
        branch: str,
        author: str,
        committed_at: str,
        subject: str,
        files: Sequence[str],
        link_kind: str,
        actor_clean: str,
        now: str,
        raise_on_duplicate: bool,
    ) -> tuple[dict[str, Any], bool]:
        existing = cur.execute(
            "SELECT * FROM issue_commits WHERE issue_number = ? AND sha = ?;",
            (issue_number, sha),
        ).fetchone()
        if existing is not None:
            if raise_on_duplicate:
                raise ConflictError(
                    f"Commit {short_sha} is already linked to issue #{issue_number}.",
                    code="duplicate_commit_link",
                )
            return self._row_to_commit(existing), False

        cur.execute(
            """
            INSERT INTO issue_commits (
                issue_number, sha, short_sha, branch, author, committed_at, subject, files_json, link_kind, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                issue_number,
                sha,
                short_sha,
                branch,
                author,
                committed_at,
                subject,
                json.dumps(list(files)),
                link_kind,
                now,
            ),
        )
        cid = int(cur.lastrowid or 0)
        cur.execute("UPDATE issues SET updated_at = ? WHERE number = ?;", (now, issue_number))
        self._sync_fts(cur, issue_number)
        self._log_activity(
            cur,
            issue_number,
            "commit_linked",
            actor_clean,
            f"Linked commit {short_sha} ({link_kind}): {subject}",
            [{"field": "commit", "old": None, "new": short_sha}],
            created_at=now,
        )
        self._record_workspace_event(
            cur,
            "commit_linked",
            issue_number,
            actor_clean,
            f"Linked commit {short_sha} to issue #{issue_number}",
            {"commit_id": cid, "sha": sha, "short_sha": short_sha, "link_kind": link_kind},
            created_at=now,
        )
        row = cur.execute("SELECT * FROM issue_commits WHERE id = ?;", (cid,)).fetchone()
        return self._row_to_commit(row), True

    def link_commit(
        self,
        issue_number: int | str,
        sha: str,
        *,
        branch: str = "",
        author: str = "",
        committed_at: str | None = None,
        subject: str = "",
        files: Sequence[str] | None = None,
        link_kind: str = "refs",
        actor: str | None = None,
    ) -> dict[str, Any]:
        num = parse_issue_number(issue_number)
        clean_sha = validate_git_sha(sha)
        short_sha = clean_sha[:7]
        clean_kind = validate_enum(link_kind or "refs", VALID_COMMIT_LINK_KINDS, "link_kind")
        clean_subject = validate_optional_text(subject) or f"Commit {short_sha}"
        if "\n" in clean_subject or "\r" in clean_subject:
            clean_subject = clean_subject.splitlines()[0].strip()
        clean_branch = validate_optional_text(branch) or ""
        clean_author = validate_optional_text(author) or ""
        clean_files = [str(f).strip() for f in (files or []) if str(f).strip()]
        now = utc_now_iso()
        clean_committed_at = normalize_timestamp_utc(committed_at, "committed_at", default=now)
        actor_clean = _clean_actor(actor, default=clean_author or "anonymous")

        with self._lock:
            cur = self._begin_immediate()
            try:
                self._ensure_issue_exists(cur, num)
                record, _ = self._insert_commit_cur(
                    cur,
                    num,
                    sha=clean_sha,
                    short_sha=short_sha,
                    branch=clean_branch,
                    author=clean_author,
                    committed_at=clean_committed_at,
                    subject=clean_subject,
                    files=clean_files,
                    link_kind=clean_kind,
                    actor_clean=actor_clean,
                    now=now,
                    raise_on_duplicate=True,
                )
                cur.execute("COMMIT;")
                return record
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def unlink_commit(
        self,
        issue_number: int | str,
        commit_id_or_sha: int | str,
        *,
        actor: str | None = None,
    ) -> dict[str, Any]:
        num = parse_issue_number(issue_number)
        actor_clean = _clean_actor(actor)
        now = utc_now_iso()
        with self._lock:
            cur = self._begin_immediate()
            try:
                self._ensure_issue_exists(cur, num)
                row: sqlite3.Row | None = None
                if isinstance(commit_id_or_sha, int) and not isinstance(commit_id_or_sha, bool):
                    row = cur.execute(
                        "SELECT * FROM issue_commits WHERE id = ? AND issue_number = ?;",
                        (commit_id_or_sha, num),
                    ).fetchone()
                elif isinstance(commit_id_or_sha, str):
                    cleaned = commit_id_or_sha.strip()
                    if not cleaned:
                        raise ValidationError("Commit ID or SHA cannot be empty.")
                    if cleaned.isascii() and cleaned.isdigit():
                        row = cur.execute(
                            "SELECT * FROM issue_commits WHERE id = ? AND issue_number = ?;",
                            (int(cleaned), num),
                        ).fetchone()
                    if row is None:
                        clean_hex = cleaned.lower()
                        row = cur.execute(
                            "SELECT * FROM issue_commits WHERE issue_number = ? AND (sha = ? OR short_sha = ? OR sha LIKE ?);",
                            (num, clean_hex, clean_hex, f"{clean_hex}%"),
                        ).fetchone()
                else:
                    raise ValidationError("Invalid commit identifier.")

                if row is None:
                    raise NotFoundError(f"Commit '{commit_id_or_sha}' not found on issue #{num}.")

                cid = int(row["id"])
                sha_val = row["sha"]
                short_val = row["short_sha"]
                cur.execute("DELETE FROM issue_commits WHERE id = ? AND issue_number = ?;", (cid, num))
                cur.execute("UPDATE issues SET updated_at = ? WHERE number = ?;", (now, num))
                self._sync_fts(cur, num)
                self._log_activity(
                    cur,
                    num,
                    "commit_unlinked",
                    actor_clean,
                    f"Unlinked commit {short_val}",
                    [{"field": "commit", "old": short_val, "new": None}],
                    created_at=now,
                )
                self._record_workspace_event(
                    cur,
                    "commit_unlinked",
                    num,
                    actor_clean,
                    f"Unlinked commit {short_val} from issue #{num}",
                    {"commit_id": cid, "sha": sha_val},
                    created_at=now,
                )
                cur.execute("COMMIT;")
                return {"deleted": True, "id": cid, "issue_number": num, "sha": sha_val}
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def sync_git_commits(
        self,
        commits: Sequence[dict[str, Any]],
        *,
        actor: str | None = None,
    ) -> dict[str, Any]:
        actor_clean = _clean_actor(actor)
        now = utc_now_iso()
        linked: list[dict[str, Any]] = []
        skipped_existing = 0
        missing_issues: list[int] = []
        with self._lock:
            cur = self._begin_immediate()
            try:
                for c in commits:
                    sha = validate_git_sha(c.get("sha"))
                    short_sha = validate_optional_text(c.get("short_sha")) or sha[:7]
                    branch = validate_optional_text(c.get("branch")) or ""
                    author = validate_optional_text(c.get("author")) or ""
                    subject = validate_optional_text(c.get("subject")) or f"Commit {short_sha}"
                    committed_at = normalize_timestamp_utc(c.get("committed_at"), "committed_at", default=now)
                    files = [str(f).strip() for f in (c.get("files") or []) if str(f).strip()]
                    refs = c.get("refs") or []
                    for ref in refs:
                        inum = parse_issue_number(ref["issue_number"])
                        kind = validate_enum(str(ref.get("link_kind") or "refs"), VALID_COMMIT_LINK_KINDS, "link_kind")
                        exists_row = cur.execute("SELECT number FROM issues WHERE number = ?;", (inum,)).fetchone()
                        if exists_row is None:
                            if inum not in missing_issues:
                                missing_issues.append(inum)
                            continue
                        rec, created = self._insert_commit_cur(
                            cur,
                            inum,
                            sha=sha,
                            short_sha=short_sha,
                            branch=branch,
                            author=author,
                            committed_at=committed_at,
                            subject=subject,
                            files=files,
                            link_kind=kind,
                            actor_clean=actor_clean,
                            now=now,
                            raise_on_duplicate=False,
                        )
                        if created:
                            linked.append(rec)
                        else:
                            skipped_existing += 1
                if linked:
                    self._record_workspace_event(
                        cur,
                        "git_synced",
                        None,
                        actor_clean,
                        f"Git sync linked {len(linked)} commit reference(s)",
                        {"linked_count": len(linked)},
                        created_at=now,
                    )
                cur.execute("COMMIT;")
            except Exception:
                cur.execute("ROLLBACK;")
                raise
        return {
            "linked_count": len(linked),
            "skipped_existing": skipped_existing,
            "missing_issues": missing_issues,
            "linked": linked,
        }

    # ------------------------------------------------------------------
    # Workspace Event Stream Cursor
    # ------------------------------------------------------------------
    def get_latest_event_id(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COALESCE(MAX(id), 0) AS mx FROM workspace_events;").fetchone()
            return int(row["mx"] or 0)

    def list_events_since(self, since_id: int = 0, *, limit: int = 100) -> list[dict[str, Any]]:
        if isinstance(since_id, bool) or not isinstance(since_id, int) or since_id < 0:
            raise ValidationError("since_id must be an integer >= 0.")
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > 1000:
            raise ValidationError("limit must be an integer between 1 and 1000.")
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM workspace_events WHERE id > ? ORDER BY id ASC LIMIT ?;",
                (since_id, limit),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            try:
                payload = json.loads(r["payload_json"] or "{}")
            except (TypeError, ValueError):
                payload = {}
            out.append(
                {
                    "id": int(r["id"]),
                    "event_type": r["event_type"],
                    "issue_number": int(r["issue_number"]) if r["issue_number"] is not None else None,
                    "actor": r["actor"],
                    "summary": r["summary"],
                    "payload": payload if isinstance(payload, dict) else {},
                    "created_at": r["created_at"],
                }
            )
        return out

    # ------------------------------------------------------------------
    # Import Restoration Helpers & Atomic Bundle Import
    # ------------------------------------------------------------------
    @staticmethod
    def _validate_import_labels(labels: Sequence[dict[str, Any]], now: str) -> list[tuple[str, str, str]]:
        cleaned_entries: list[tuple[str, str, str]] = []
        for entry in labels:
            if not isinstance(entry, dict):
                raise ValidationError("Each imported label must be an object.")
            raw_name = entry.get("name")
            if not isinstance(raw_name, str) or not raw_name.strip():
                raise ValidationError("Imported label 'name' must be a non-empty string.")
            name = validate_label_name(raw_name)
            color = validate_hex_color(entry.get("color"))
            created_at = normalize_timestamp_utc(entry.get("created_at"), "label.created_at", default=now)
            cleaned_entries.append((name, color, created_at))
        return cleaned_entries

    def _restore_imported_labels_cur(self, cur: sqlite3.Cursor, labels: Sequence[dict[str, Any]]) -> None:
        now = utc_now_iso()
        for name, color, created_at in self._validate_import_labels(labels, now):
            cur.execute(
                "INSERT OR IGNORE INTO labels (name, color, created_at) VALUES (?, ?, ?);",
                (name, color, created_at),
            )

    def restore_imported_labels(self, labels: Sequence[dict[str, Any]]) -> None:
        """Restore exported label catalog names and colors without overwriting pre-existing labels."""
        if not labels:
            return
        now = utc_now_iso()
        cleaned_entries = self._validate_import_labels(labels, now)
        if not cleaned_entries:
            return
        with self._lock:
            cur = self._begin_immediate()
            try:
                for name, color, created_at in cleaned_entries:
                    cur.execute(
                        "INSERT OR IGNORE INTO labels (name, color, created_at) VALUES (?, ?, ?);",
                        (name, color, created_at),
                    )
                cur.execute("COMMIT;")
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def update_imported_cloned_from(self, issue_number: int, cloned_from: int) -> None:
        """Update cloned_from on an imported issue once all imported issue numbers are mapped."""
        with self._lock:
            cur = self._begin_immediate()
            try:
                cur.execute(
                    "UPDATE issues SET cloned_from = ? WHERE number = ?;",
                    (cloned_from, issue_number),
                )
                cur.execute("COMMIT;")
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def _restore_imported_issue_cur(
        self,
        cur: sqlite3.Cursor,
        item: dict[str, Any],
        *,
        desc_html: str,
        asset_map: dict[str, str],
        comment_bodies: Sequence[tuple[dict[str, Any], str]],
        cloned_from_mapped: int | None = None,
        parent_number_mapped: int | None = None,
        actor: str | None = None,
    ) -> tuple[int, bool]:
        """Insert a validated imported issue into an active transaction cursor."""
        clean_summary = validate_summary(item.get("summary"))
        clean_desc_html, desc_text, desc_images = validate_mandatory_rich_text(
            desc_html, field_label="Description"
        )
        raw_status = item.get("status")
        raw_priority = item.get("priority")
        raw_type = item.get("issue_type")
        clean_status = validate_enum(DEFAULT_STATUS if raw_status is None else raw_status, VALID_STATUSES, "status")
        clean_priority = validate_enum(DEFAULT_PRIORITY if raw_priority is None else raw_priority, VALID_PRIORITIES, "priority")
        clean_type = validate_enum(DEFAULT_ISSUE_TYPE if raw_type is None else raw_type, VALID_ISSUE_TYPES, "issue_type")
        clean_labels = normalize_label_list(item.get("labels"))
        clean_scopes = normalize_file_scopes(item.get("file_scopes"))
        clean_assignee = validate_optional_text(item.get("assignee"))
        clean_reporter = validate_optional_text(item.get("reporter")) or validate_optional_text(actor)
        clean_milestone = validate_optional_text(item.get("milestone"))
        clean_due_date = validate_iso_date(item.get("due_date"), "due_date")
        clean_claimed_by = validate_optional_text(item.get("claimed_by"))
        raw_claimed_at = item.get("claimed_at")
        clean_claimed_at = (
            normalize_timestamp_utc(raw_claimed_at, "claimed_at")
            if raw_claimed_at is not None and str(raw_claimed_at).strip()
            else None
        )
        raw_claim_exp = item.get("claim_expires_at")
        clean_claim_exp = (
            normalize_timestamp_utc(raw_claim_exp, "claim_expires_at")
            if raw_claim_exp is not None and str(raw_claim_exp).strip()
            else None
        )
        raw_claim_hb = item.get("claim_heartbeat_at")
        clean_claim_hb = (
            normalize_timestamp_utc(raw_claim_hb, "claim_heartbeat_at")
            if raw_claim_hb is not None and str(raw_claim_hb).strip()
            else None
        )
        raw_rev_state = item.get("review_state")
        clean_rev_state = (
            validate_enum(raw_rev_state, VALID_REVIEW_STATES, "review_state")
            if raw_rev_state is not None and str(raw_rev_state).strip()
            else None
        )
        clean_rev_req_by = validate_optional_text(item.get("review_requested_by"))
        raw_rev_req_at = item.get("review_requested_at")
        clean_rev_req_at = (
            normalize_timestamp_utc(raw_rev_req_at, "review_requested_at")
            if raw_rev_req_at is not None and str(raw_rev_req_at).strip()
            else None
        )
        clean_reviewed_by = validate_optional_text(item.get("reviewed_by"))
        raw_reviewed_at = item.get("reviewed_at")
        clean_reviewed_at = (
            normalize_timestamp_utc(raw_reviewed_at, "reviewed_at")
            if raw_reviewed_at is not None and str(raw_reviewed_at).strip()
            else None
        )
        clean_review_note = validate_optional_text(item.get("review_note"))
        raw_rl = item.get("remote_link")
        if raw_rl is not None and not isinstance(raw_rl, dict):
            raise ValidationError("Imported issue 'remote_link' must be an object or null.")
        raw_rl_prov = raw_rl.get("provider") if raw_rl else None
        clean_rl_provider = (
            validate_enum(str(raw_rl_prov), VALID_REMOTE_PROVIDERS, "remote_provider")
            if raw_rl_prov is not None and str(raw_rl_prov).strip()
            else None
        )
        clean_rl_repo = validate_optional_text(raw_rl.get("repo")) if raw_rl else None
        raw_rl_num = (
            raw_rl.get("number")
            if (raw_rl and raw_rl.get("number") is not None)
            else (raw_rl.get("remote_issue_number") if raw_rl else None)
        )
        clean_rl_num = parse_positive_int(raw_rl_num, "remote_issue_number") if raw_rl_num is not None else None
        clean_rl_url = validate_optional_text(raw_rl.get("url")) if raw_rl else None
        raw_rl_synced = raw_rl.get("synced_at") if raw_rl else None
        clean_rl_synced = (
            normalize_timestamp_utc(raw_rl_synced, "remote_synced_at")
            if raw_rl_synced is not None and str(raw_rl_synced).strip()
            else None
        )
        actor_clean = _clean_actor(actor, default=clean_reporter or "anonymous")

        raw_archived = item.get("archived", False)
        if raw_archived is not None and not isinstance(raw_archived, bool):
            raise ValidationError("Imported issue 'archived' must be a boolean.")
        archived_flag = 1 if raw_archived else 0

        if clean_type == SINGLETON_REPO_TYPE:
            self._assert_singleton_repo_available_cur(cur)
            if clean_status not in ("open", "in_progress"):
                raise ValidationError(
                    f"Imported singleton 'repo' issue cannot have status '{clean_status}' (must be open or in_progress).",
                    code="repo_issue_protected",
                )
            if archived_flag:
                raise ValidationError(
                    "Imported singleton 'repo' issue cannot be archived.",
                    code="repo_issue_protected",
                )

        now = utc_now_iso()
        created_at = normalize_timestamp_utc(item.get("created_at"), "created_at", default=now)
        updated_at = normalize_timestamp_utc(item.get("updated_at"), "updated_at", default=created_at)
        if clean_status in TERMINAL_STATUSES:
            closed_at: str | None = normalize_timestamp_utc(item.get("closed_at"), "closed_at", default=updated_at)
        else:
            closed_at = None

        raw_checklist = item.get("checklist")
        if raw_checklist is not None and not isinstance(raw_checklist, list):
            raise ValidationError("Imported issue 'checklist' must be a list.")
        validated_checklist: list[dict[str, Any]] = []
        for idx_cl, cl_item in enumerate(raw_checklist or [], start=1):
            if not isinstance(cl_item, dict):
                raise ValidationError("Each imported checklist item must be an object.")
            cl_title = validate_checklist_text(cl_item.get("title"))
            raw_comp = cl_item.get("completed", False)
            if not isinstance(raw_comp, bool):
                raise ValidationError("Imported checklist 'completed' must be a boolean.")
            raw_pos = cl_item.get("position", idx_cl)
            pos_val = parse_positive_int(raw_pos, "checklist.position") if raw_pos is not None else idx_cl
            cl_created = normalize_timestamp_utc(cl_item.get("created_at"), "checklist.created_at", default=created_at)
            cl_updated = normalize_timestamp_utc(cl_item.get("updated_at"), "checklist.updated_at", default=cl_created)
            cl_comp_at = (
                normalize_timestamp_utc(cl_item.get("completed_at"), "checklist.completed_at", default=cl_updated)
                if raw_comp
                else None
            )
            validated_checklist.append(
                {
                    "position": pos_val,
                    "title": cl_title,
                    "completed": 1 if raw_comp else 0,
                    "created_by": validate_optional_text(cl_item.get("created_by")) or actor_clean,
                    "completed_by": (validate_optional_text(cl_item.get("completed_by")) or actor_clean) if raw_comp else None,
                    "created_at": cl_created,
                    "updated_at": cl_updated,
                    "completed_at": cl_comp_at,
                }
            )

        raw_commits = item.get("commits")
        if raw_commits is not None and not isinstance(raw_commits, list):
            raise ValidationError("Imported issue 'commits' must be a list.")
        validated_commits: list[dict[str, Any]] = []
        for cm_item in raw_commits or []:
            if not isinstance(cm_item, dict):
                raise ValidationError("Each imported commit must be an object.")
            cm_sha = validate_git_sha(cm_item.get("sha"))
            cm_short = validate_optional_text(cm_item.get("short_sha")) or cm_sha[:7]
            cm_branch = validate_optional_text(cm_item.get("branch")) or ""
            cm_author = validate_optional_text(cm_item.get("author")) or ""
            cm_subject = validate_optional_text(cm_item.get("subject")) or f"Commit {cm_short}"
            cm_committed_at = normalize_timestamp_utc(cm_item.get("committed_at"), "commit.committed_at", default=created_at)
            cm_created_at = normalize_timestamp_utc(cm_item.get("created_at"), "commit.created_at", default=cm_committed_at)
            cm_kind = validate_enum(str(cm_item.get("link_kind") or "refs"), VALID_COMMIT_LINK_KINDS, "link_kind")
            cm_files = cm_item.get("files")
            if cm_files is not None and not isinstance(cm_files, list):
                raise ValidationError("Imported commit 'files' must be a list.")
            validated_commits.append(
                {
                    "sha": cm_sha,
                    "short_sha": cm_short,
                    "branch": cm_branch,
                    "author": cm_author,
                    "committed_at": cm_committed_at,
                    "subject": cm_subject,
                    "files": [str(f).strip() for f in (cm_files or []) if str(f).strip()],
                    "link_kind": cm_kind,
                    "created_at": cm_created_at,
                }
            )

        validated_comments: list[tuple[dict[str, Any], str, str, list[dict[str, Any]]]] = []
        for c_obj, rewritten_body in comment_bodies:
            if not isinstance(c_obj, dict):
                raise ValidationError("Each imported comment must be an object.")
            c_html, c_text, c_imgs = validate_mandatory_rich_text(rewritten_body, field_label="Comment")
            c_atts = c_obj.get("attachments")
            if c_atts is not None and not isinstance(c_atts, list):
                raise ValidationError("Imported comment 'attachments' must be a list.")
            validated_comments.append((c_obj, c_html, c_text, c_imgs))

        raw_issue_atts = item.get("attachments")
        if raw_issue_atts is not None and not isinstance(raw_issue_atts, list):
            raise ValidationError("Imported issue 'attachments' must be a list.")

        raw_activity = item.get("activity")
        if raw_activity is not None and not isinstance(raw_activity, list):
            raise ValidationError("Imported issue 'activity' must be a list.")

        row_cnt = cur.execute("SELECT value FROM counters WHERE name = 'issue_number';").fetchone()
        next_num = int(row_cnt["value"]) + 1 if row_cnt else 1
        cur.execute(
            "INSERT OR REPLACE INTO counters (name, value) VALUES ('issue_number', ?);",
            (next_num,),
        )
        cur.execute(
            """
            INSERT INTO issues (
                number, summary, description, description_text, description_images_json,
                status, priority, issue_type, assignee, reporter, milestone, due_date,
                archived, cloned_from, parent_number, claimed_by, claimed_at,
                claim_expires_at, claim_heartbeat_at, file_scopes_json,
                review_state, review_requested_by, review_requested_at, reviewed_by, reviewed_at, review_note,
                remote_provider, remote_repo, remote_issue_number, remote_url, remote_synced_at,
                created_at, updated_at, closed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                next_num,
                clean_summary,
                clean_desc_html,
                desc_text,
                json.dumps(desc_images),
                clean_status,
                clean_priority,
                clean_type,
                clean_assignee,
                clean_reporter,
                clean_milestone,
                clean_due_date,
                archived_flag,
                cloned_from_mapped,
                parent_number_mapped,
                clean_claimed_by,
                clean_claimed_at,
                clean_claim_exp,
                clean_claim_hb,
                json.dumps(clean_scopes),
                clean_rev_state,
                clean_rev_req_by,
                clean_rev_req_at,
                clean_reviewed_by,
                clean_reviewed_at,
                clean_review_note,
                clean_rl_provider,
                clean_rl_repo,
                clean_rl_num,
                clean_rl_url,
                clean_rl_synced,
                created_at,
                updated_at,
                closed_at,
            ),
        )
        if clean_labels:
            self._set_issue_labels(cur, next_num, clean_labels, created_at)

        raw_reviews = item.get("reviews")
        if raw_reviews is not None and not isinstance(raw_reviews, list):
            raise ValidationError("Imported issue 'reviews' must be a list.")
        for rev_obj in raw_reviews or []:
            if not isinstance(rev_obj, dict):
                raise ValidationError("Each imported review must be an object.")
            r_action = validate_optional_text(rev_obj.get("action")) or "requested"
            r_actor = validate_optional_text(rev_obj.get("actor")) or actor_clean
            r_note = str(rev_obj.get("note") or "")
            r_created = normalize_timestamp_utc(rev_obj.get("created_at"), "review.created_at", default=created_at)
            cur.execute(
                """
                INSERT INTO issue_reviews (issue_number, action, actor, note, created_at)
                VALUES (?, ?, ?, ?, ?);
                """,
                (next_num, r_action, r_actor, r_note, r_created),
            )

        raw_verifs = item.get("verifications")
        if raw_verifs is not None and not isinstance(raw_verifs, list):
            raise ValidationError("Imported issue 'verifications' must be a list.")
        for ver_obj in raw_verifs or []:
            if not isinstance(ver_obj, dict):
                raise ValidationError("Each imported verification must be an object.")
            v_cmd = validate_optional_text(ver_obj.get("command"))
            if not v_cmd:
                raise ValidationError("Imported verification 'command' cannot be empty.")
            v_exit = int(ver_obj.get("exit_code", 0))
            v_status = validate_enum(
                ver_obj.get("status") or ("passed" if v_exit == 0 else "failed"),
                VALID_VERIFICATION_STATUSES,
                "verification.status",
            )
            v_passed = ver_obj.get("passed_count")
            v_failed = ver_obj.get("failed_count")
            v_skipped = ver_obj.get("skipped_count")
            v_dur = ver_obj.get("duration_ms")
            v_sha = validate_git_sha(ver_obj["commit_sha"]) if ver_obj.get("commit_sha") else None
            v_excerpt = str(ver_obj.get("excerpt") or "")
            v_actor = validate_optional_text(ver_obj.get("actor")) or actor_clean
            v_created = normalize_timestamp_utc(ver_obj.get("created_at"), "verification.created_at", default=created_at)
            cur.execute(
                """
                INSERT INTO issue_verifications (
                    issue_number, command, status, exit_code, passed_count, failed_count, skipped_count,
                    duration_ms, commit_sha, excerpt, actor, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (next_num, v_cmd, v_status, v_exit, v_passed, v_failed, v_skipped, v_dur, v_sha, v_excerpt, v_actor, v_created),
            )

        for cl in validated_checklist:
            cur.execute(
                """
                INSERT INTO issue_checklists (
                    issue_number, position, title, completed, created_by, completed_by, created_at, updated_at, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    next_num,
                    cl["position"],
                    cl["title"],
                    cl["completed"],
                    cl["created_by"],
                    cl["completed_by"],
                    cl["created_at"],
                    cl["updated_at"],
                    cl["completed_at"],
                ),
            )

        for cm in validated_commits:
            cur.execute(
                """
                INSERT OR IGNORE INTO issue_commits (
                    issue_number, sha, short_sha, branch, author, committed_at, subject, files_json, link_kind, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    next_num,
                    cm["sha"],
                    cm["short_sha"],
                    cm["branch"],
                    cm["author"],
                    cm["committed_at"],
                    cm["subject"],
                    json.dumps(cm["files"]),
                    cm["link_kind"],
                    cm["created_at"],
                ),
            )

        comment_id_map: dict[int, int] = {}
        comment_objs_with_new_id: list[tuple[dict[str, Any], int]] = []
        for c_obj, c_html, c_text, c_imgs in validated_comments:
            c_author = validate_optional_text(c_obj.get("author")) or actor_clean
            c_created = normalize_timestamp_utc(c_obj.get("created_at"), "comment.created_at", default=created_at)
            c_updated = normalize_timestamp_utc(c_obj.get("updated_at"), "comment.updated_at", default=c_created)
            raw_edited = c_obj.get("is_edited", False)
            if raw_edited is not None and not isinstance(raw_edited, bool):
                raise ValidationError("Imported comment 'is_edited' must be a boolean.")
            c_edited = 1 if raw_edited else 0
            c_trace = _validate_comment_traceability(
                commit_sha=c_obj.get("commit_sha"),
                git_branch=c_obj.get("git_branch"),
                release_tag=c_obj.get("release_tag"),
                release_status=c_obj.get("release_status"),
                commit_url=c_obj.get("commit_url"),
                release_url=c_obj.get("release_url"),
            )
            c_tags = normalize_comment_tags(c_obj.get("tags"))
            cur.execute(
                """
                INSERT INTO comments (
                    issue_number, author, body, body_text, images_json, tags_json, is_edited,
                    commit_sha, git_branch, release_tag, release_status, commit_url, release_url,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    next_num,
                    c_author,
                    c_html,
                    c_text,
                    json.dumps(c_imgs),
                    json.dumps(c_tags),
                    c_edited,
                    c_trace["commit_sha"],
                    c_trace["git_branch"],
                    c_trace["release_tag"],
                    c_trace["release_status"],
                    c_trace["commit_url"],
                    c_trace["release_url"],
                    c_created,
                    c_updated,
                ),
            )
            new_cid = int(cur.lastrowid or 0)
            raw_cid = c_obj.get("id")
            if isinstance(raw_cid, int) and not isinstance(raw_cid, bool) and raw_cid > 0:
                comment_id_map[raw_cid] = new_cid
            comment_objs_with_new_id.append((c_obj, new_cid))

        seen_restored_atts: set[tuple[str, int]] = set()
        for att in raw_issue_atts or []:
            if not isinstance(att, dict):
                raise ValidationError("Each imported attachment must be an object.")
            raw_aid = att.get("asset_id")
            if raw_aid is not None and not isinstance(raw_aid, str):
                raise ValidationError("Imported attachment 'asset_id' must be a string.")
            old_aid = (raw_aid or "").strip()
            new_aid = asset_map.get(old_aid, old_aid)
            if not new_aid:
                continue
            old_cid = att.get("comment_id")
            if old_cid is not None and (isinstance(old_cid, bool) or not isinstance(old_cid, int)):
                raise ValidationError("Imported attachment 'comment_id' must be an integer or null.")
            mapped_cid = comment_id_map.get(old_cid) if isinstance(old_cid, int) else None
            if old_cid is not None and mapped_cid is None:
                continue
            asset_row = cur.execute(
                "SELECT * FROM assets WHERE asset_id = ?;",
                (new_aid,),
            ).fetchone()
            if asset_row is None:
                continue
            fname = sanitize_attachment_filename(
                att.get("filename") if att.get("filename") is not None else asset_row["original_filename"]
            )
            att_mime = att.get("mime_type")
            if att_mime is not None and not isinstance(att_mime, str):
                raise ValidationError("Imported attachment 'mime_type' must be a string.")
            att_desc = att.get("description")
            if att_desc is not None and not isinstance(att_desc, str):
                raise ValidationError("Imported attachment 'description' must be a string.")
            att_created = normalize_timestamp_utc(att.get("created_at"), "attachment.created_at", default=created_at)
            cur.execute(
                """
                INSERT INTO issue_attachments (
                    issue_number, comment_id, asset_id, filename, mime_type,
                    size_bytes, sha256, description, uploaded_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    next_num,
                    mapped_cid,
                    new_aid,
                    fname,
                    att_mime or asset_row["mime_type"],
                    int(asset_row["size_bytes"]),
                    asset_row["sha256"],
                    att_desc or "",
                    validate_optional_text(att.get("uploaded_by")) or actor_clean,
                    att_created,
                ),
            )
            raw_att_id = att.get("id")
            if isinstance(raw_att_id, int) and not isinstance(raw_att_id, bool) and raw_att_id > 0:
                seen_restored_atts.add((new_aid, raw_att_id))

        for c_obj, new_cid in comment_objs_with_new_id:
            c_author = validate_optional_text(c_obj.get("author")) or actor_clean
            c_created = normalize_timestamp_utc(c_obj.get("created_at"), "comment.created_at", default=created_at)
            for catt in c_obj.get("attachments") or []:
                if not isinstance(catt, dict):
                    raise ValidationError("Each imported comment attachment must be an object.")
                raw_aid = catt.get("asset_id")
                if raw_aid is not None and not isinstance(raw_aid, str):
                    raise ValidationError("Imported comment attachment 'asset_id' must be a string.")
                old_aid = (raw_aid or "").strip()
                new_aid = asset_map.get(old_aid, old_aid)
                if not new_aid:
                    continue
                raw_catt_id = catt.get("id")
                if (
                    isinstance(raw_catt_id, int)
                    and not isinstance(raw_catt_id, bool)
                    and raw_catt_id > 0
                    and (new_aid, raw_catt_id) in seen_restored_atts
                ):
                    continue
                asset_row = cur.execute(
                    "SELECT * FROM assets WHERE asset_id = ?;",
                    (new_aid,),
                ).fetchone()
                if asset_row is None:
                    continue
                fname = sanitize_attachment_filename(
                    catt.get("filename") if catt.get("filename") is not None else asset_row["original_filename"]
                )
                catt_mime = catt.get("mime_type")
                if catt_mime is not None and not isinstance(catt_mime, str):
                    raise ValidationError("Imported attachment 'mime_type' must be a string.")
                catt_desc = catt.get("description")
                if catt_desc is not None and not isinstance(catt_desc, str):
                    raise ValidationError("Imported attachment 'description' must be a string.")
                catt_created = normalize_timestamp_utc(catt.get("created_at"), "attachment.created_at", default=c_created)
                cur.execute(
                    """
                    INSERT INTO issue_attachments (
                        issue_number, comment_id, asset_id, filename, mime_type,
                        size_bytes, sha256, description, uploaded_by, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        next_num,
                        new_cid,
                        new_aid,
                        fname,
                        catt_mime or asset_row["mime_type"],
                        int(asset_row["size_bytes"]),
                        asset_row["sha256"],
                        catt_desc or "",
                        validate_optional_text(catt.get("uploaded_by")) or c_author,
                        catt_created,
                    ),
                )
                if isinstance(raw_catt_id, int) and not isinstance(raw_catt_id, bool) and raw_catt_id > 0:
                    seen_restored_atts.add((new_aid, raw_catt_id))

        has_restored_activity = isinstance(raw_activity, list) and len(raw_activity) > 0
        if isinstance(raw_activity, list) and raw_activity:
            for ev in raw_activity:
                if not isinstance(ev, dict):
                    raise ValidationError("Each imported activity event must be an object.")
                ev_type = ev.get("event_type") if ev.get("event_type") is not None else "issue_updated"
                if not isinstance(ev_type, str):
                    raise ValidationError("Imported activity 'event_type' must be a string.")
                ev_actor = validate_optional_text(ev.get("actor")) or actor_clean
                ev_summary = ev.get("summary") if ev.get("summary") is not None else ""
                if not isinstance(ev_summary, str):
                    raise ValidationError("Imported activity 'summary' must be a string.")
                ev_changes = ev.get("changes")
                if ev_changes is not None and not isinstance(ev_changes, list):
                    raise ValidationError("Imported activity 'changes' must be a list.")
                ev_created = normalize_timestamp_utc(ev.get("created_at"), "activity.created_at", default=created_at)
                self._log_activity(
                    cur,
                    next_num,
                    ev_type,
                    ev_actor,
                    ev_summary,
                    ev_changes if isinstance(ev_changes, list) else [],
                    created_at=ev_created,
                )
        else:
            self._log_activity(
                cur,
                next_num,
                "issue_created",
                actor_clean,
                f"Issue #{next_num} created",
                [{"field": "status", "old": None, "new": clean_status}],
                created_at=created_at,
            )

        self._sync_fts(cur, next_num)
        return next_num, has_restored_activity

    def restore_imported_issue(
        self,
        item: dict[str, Any],
        *,
        desc_html: str,
        asset_map: dict[str, str],
        comment_bodies: Sequence[tuple[dict[str, Any], str]],
        cloned_from_mapped: int | None = None,
        actor: str | None = None,
    ) -> tuple[int, bool]:
        """Transactionally restore an imported issue with attachments, comments, timestamps, and activity."""
        with self._lock:
            cur = self._begin_immediate()
            try:
                res = self._restore_imported_issue_cur(
                    cur,
                    item,
                    desc_html=desc_html,
                    asset_map=asset_map,
                    comment_bodies=comment_bodies,
                    cloned_from_mapped=cloned_from_mapped,
                    actor=actor,
                )
                cur.execute("COMMIT;")
                return res
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def _restore_imported_relationship_cur(
        self,
        cur: sqlite3.Cursor,
        source_number: int,
        relation_type: str,
        target_number: int,
        *,
        created_at: str | None = None,
        log_source_activity: bool = False,
        log_target_activity: bool = False,
        actor: str | None = None,
    ) -> None:
        num = parse_issue_number(source_number)
        t_num = parse_issue_number(target_number)
        rt = validate_enum(relation_type, VALID_RELATIONSHIP_TYPES, "relation_type")
        if num == t_num:
            return
        actor_clean = _clean_actor(actor)
        self._ensure_issue_exists(cur, num)
        self._ensure_issue_exists(cur, t_num)
        inv_rt = INVERSE_RELATIONSHIP_MAP.get(rt)
        dup = cur.execute(
            "SELECT id FROM issue_relationships WHERE source_number = ? AND relation_type = ? AND target_number = ?;",
            (num, rt, t_num),
        ).fetchone()
        inv_dup = (
            cur.execute(
                "SELECT id FROM issue_relationships WHERE source_number = ? AND relation_type = ? AND target_number = ?;",
                (t_num, inv_rt, num),
            ).fetchone()
            if inv_rt
            else None
        )
        if dup is None and inv_dup is None:
            ts = normalize_timestamp_utc(created_at, "relationship.created_at", default=utc_now_iso())
            cur.execute(
                """
                INSERT INTO issue_relationships (source_number, relation_type, target_number, created_at)
                VALUES (?, ?, ?, ?);
                """,
                (num, rt, t_num, ts),
            )
            if log_source_activity:
                self._log_activity(
                    cur,
                    num,
                    "relationship_added",
                    actor_clean,
                    f"Linked #{num} {rt} #{t_num}",
                    [{"field": "relationship", "old": None, "new": f"{rt} #{t_num}"}],
                    created_at=ts,
                )
            if log_target_activity:
                self._log_activity(
                    cur,
                    t_num,
                    "relationship_added",
                    actor_clean,
                    f"Linked #{t_num} {inv_rt or rt} #{num}",
                    [{"field": "relationship", "old": None, "new": f"{inv_rt or rt} #{num}"}],
                    created_at=ts,
                )

    def restore_imported_relationship(
        self,
        source_number: int,
        relation_type: str,
        target_number: int,
        *,
        created_at: str | None = None,
        log_activity: bool = False,
        log_source_activity: bool | None = None,
        log_target_activity: bool | None = None,
        actor: str | None = None,
    ) -> None:
        """Restore a relationship between imported issues without clobbering restored timestamps/activity."""
        num = parse_issue_number(source_number)
        t_num = parse_issue_number(target_number)
        if num == t_num:
            return
        eff_src = log_activity if log_source_activity is None else log_source_activity
        eff_tgt = log_activity if log_target_activity is None else log_target_activity
        with self._lock:
            cur = self._begin_immediate()
            try:
                self._restore_imported_relationship_cur(
                    cur,
                    num,
                    relation_type,
                    t_num,
                    created_at=created_at,
                    log_source_activity=eff_src,
                    log_target_activity=eff_tgt,
                    actor=actor,
                )
                cur.execute("COMMIT;")
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def import_issues_bundle(
        self,
        *,
        labels: Sequence[dict[str, Any]],
        assets: Sequence[dict[str, Any]],
        issues: Sequence[dict[str, Any]],
        rewrite_html: Any,
        saved_views: Sequence[dict[str, Any]] | None = None,
        actor: str | None = None,
    ) -> dict[str, Any]:
        """Atomically import labels, assets, issues, hierarchy/cloned_from links, relationships, and saved views."""
        clean_actor = validate_optional_text(actor)
        written_asset_paths: list[Path] = []
        now = utc_now_iso()
        with self._lock:
            cur = self._begin_immediate()
            try:
                if labels:
                    self._restore_imported_labels_cur(cur, labels)

                asset_map: dict[str, str] = {}
                for asset in assets:
                    old_id = asset["old_id"]
                    raw_bytes = asset["raw_bytes"]
                    clean_filename = asset["filename"]
                    mime = asset["mime"]
                    safe_ext = asset["safe_ext"]
                    alt = asset["alt"]
                    new_id = f"{uuid.uuid4().hex}{safe_ext}"
                    sha256 = hashlib.sha256(raw_bytes).hexdigest()
                    size_bytes = len(raw_bytes)
                    dest = self._assets_dir / new_id
                    dest.write_bytes(raw_bytes)
                    written_asset_paths.append(dest)
                    cur.execute(
                        """
                        INSERT INTO assets (asset_id, original_filename, mime_type, size_bytes, sha256, alt, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?);
                        """,
                        (new_id, clean_filename, mime, size_bytes, sha256, alt, now),
                    )
                    asset_map[old_id] = new_id

                old_to_new_number: dict[int, int] = {}
                created_numbers: list[int] = []
                pending_relationships: list[tuple[int, str, int, str | None]] = []
                pending_cloned_from: list[tuple[int, int]] = []
                pending_parent_number: list[tuple[int, int]] = []
                issue_has_activity: dict[int, bool] = {}

                for entry in issues:
                    item = entry["item"]
                    desc_raw = entry["desc_raw"]
                    if isinstance(desc_raw, str):
                        desc_raw = rewrite_html(desc_raw, asset_map)
                    comment_bodies: list[tuple[dict[str, Any], str]] = []
                    for comment, body_raw in entry["comment_entries"]:
                        rewritten = rewrite_html(body_raw, asset_map) if isinstance(body_raw, str) else body_raw
                        comment_bodies.append((comment, rewritten))

                    old_cf = entry["old_cf"]
                    cloned_from_mapped = old_to_new_number.get(old_cf) if old_cf is not None else None
                    old_parent = entry.get("old_parent")
                    parent_mapped = old_to_new_number.get(old_parent) if old_parent is not None else None

                    new_num, has_restored_activity = self._restore_imported_issue_cur(
                        cur,
                        item,
                        desc_html=desc_raw,
                        asset_map=asset_map,
                        comment_bodies=comment_bodies,
                        cloned_from_mapped=cloned_from_mapped,
                        parent_number_mapped=parent_mapped,
                        actor=clean_actor,
                    )
                    created_numbers.append(new_num)
                    issue_has_activity[new_num] = has_restored_activity
                    old_num = entry["old_num"]
                    if old_num is not None:
                        old_to_new_number[old_num] = new_num
                    if old_cf is not None and old_cf not in old_to_new_number:
                        pending_cloned_from.append((new_num, old_cf))
                    if old_parent is not None and old_parent not in old_to_new_number:
                        pending_parent_number.append((new_num, old_parent))
                    for rt, tgt, rel_created_at in entry["outbound_rels"]:
                        pending_relationships.append((new_num, rt, tgt, rel_created_at))

                for new_num, old_cf in pending_cloned_from:
                    mapped_cf = old_to_new_number.get(old_cf)
                    if mapped_cf is not None and mapped_cf != new_num:
                        cur.execute(
                            "UPDATE issues SET cloned_from = ? WHERE number = ?;",
                            (mapped_cf, new_num),
                        )

                for new_num, old_parent in pending_parent_number:
                    mapped_parent = old_to_new_number.get(old_parent)
                    if mapped_parent is not None and mapped_parent != new_num:
                        self._validate_parent_assignment_cur(cur, new_num, mapped_parent)
                        cur.execute(
                            "UPDATE issues SET parent_number = ? WHERE number = ?;",
                            (mapped_parent, new_num),
                        )

                for src_new, rt, old_tgt, rel_created_at in pending_relationships:
                    tgt_new = old_to_new_number.get(old_tgt)
                    if tgt_new and tgt_new != src_new:
                        if rt == "blocks":
                            self._check_blocking_cycle_cur(cur, src_new, tgt_new)
                        elif rt == "blocked_by":
                            self._check_blocking_cycle_cur(cur, tgt_new, src_new)
                        self._restore_imported_relationship_cur(
                            cur,
                            src_new,
                            rt,
                            tgt_new,
                            created_at=rel_created_at,
                            log_source_activity=not issue_has_activity.get(src_new, False),
                            log_target_activity=not issue_has_activity.get(tgt_new, False),
                            actor=clean_actor,
                        )

                for sv in saved_views or []:
                    if not isinstance(sv, dict):
                        raise ValidationError("Each imported saved_view must be an object.")
                    sv_name = validate_view_name(sv.get("name"))
                    sv_desc = validate_optional_text(sv.get("description")) or ""
                    sv_filters = self._normalize_view_filters(sv.get("filters"))
                    if sv_filters.get("parent_number") is not None:
                        old_p = int(sv_filters["parent_number"])
                        if old_p in old_to_new_number:
                            sv_filters["parent_number"] = old_to_new_number[old_p]
                    sv_sort_by = validate_sort_by(sv.get("sort_by"))
                    sv_sort_order = validate_sort_order(sv.get("sort_order"))
                    sv_mode = validate_enum(sv.get("view_mode") or "table", VALID_VIEW_MODES, "view_mode")
                    raw_gb = sv.get("group_by")
                    sv_gb = (
                        validate_enum(str(raw_gb), VALID_BOARD_GROUP_BY, "group_by")
                        if raw_gb is not None and str(raw_gb).strip() and str(raw_gb).strip().lower() != "none"
                        else None
                    )
                    sv_created = normalize_timestamp_utc(sv.get("created_at"), "saved_view.created_at", default=now)
                    sv_updated = normalize_timestamp_utc(sv.get("updated_at"), "saved_view.updated_at", default=sv_created)
                    sv_by = validate_optional_text(sv.get("created_by")) or _clean_actor(clean_actor)
                    cur.execute(
                        """
                        INSERT OR IGNORE INTO saved_views (
                            name, description, filters_json, sort_by, sort_order, view_mode, group_by,
                            created_by, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            sv_name,
                            sv_desc,
                            json.dumps(sv_filters),
                            sv_sort_by,
                            sv_sort_order,
                            sv_mode,
                            sv_gb,
                            sv_by,
                            sv_created,
                            sv_updated,
                        ),
                    )

                self._record_workspace_event(
                    cur,
                    "imported",
                    None,
                    _clean_actor(clean_actor),
                    f"Imported {len(created_numbers)} issue(s)",
                    {"imported_count": len(created_numbers), "imported_numbers": created_numbers},
                    created_at=now,
                )

                imported_issues = [
                    self._build_issue_detail(cur, self._ensure_issue_exists(cur, num))
                    for num in created_numbers
                ]
                cur.execute("COMMIT;")
                return {
                    "imported_count": len(created_numbers),
                    "imported_numbers": created_numbers,
                    "issues": imported_issues,
                }
            except Exception:
                cur.execute("ROLLBACK;")
                self._unlink_paths(written_asset_paths)
                raise

    # ------------------------------------------------------------------
    # Ever-Open Singleton 'repo' Issue (Repo Captain's Log — #28)
    # ------------------------------------------------------------------
    def get_repo_issue(self) -> dict[str, Any] | None:
        """Return the singleton ever-open 'repo' issue detail if present, else None."""
        with self._lock:
            cur = self._conn.cursor()
            row = cur.execute(
                "SELECT * FROM issues WHERE issue_type = ? ORDER BY number ASC LIMIT 1;",
                (SINGLETON_REPO_TYPE,),
            ).fetchone()
            if row is None:
                return None
            return self._build_issue_detail(cur, row)

    def ensure_repo_issue(
        self,
        *,
        summary: str | None = None,
        description: str | None = None,
        actor: str | None = None,
    ) -> dict[str, Any]:
        """Return the singleton 'repo' issue, creating it idempotently if it does not yet exist."""
        existing = self.get_repo_issue()
        if existing is not None:
            return {"created": False, "issue": existing}
        eff_summary = (summary or "").strip() or "Repository Captain's Log (Ever-Open Repo Status & Releases)"
        eff_desc = (description or "").strip() or (
            "<p>Permanent ever-open repository status log. Agents record major releases (version, tag, release URL, "
            "commit SHA), Bootstrap migration summaries, cross-cutting architectural decisions, and repo-wide caveats here.</p>"
        )
        try:
            created = self.create_issue(
                eff_summary,
                eff_desc,
                status="open",
                priority="medium",
                issue_type=SINGLETON_REPO_TYPE,
                labels=["repo"],
                actor=actor,
            )
            return {"created": True, "issue": created}
        except ConflictError as exc:
            if exc.code == "duplicate_repo_issue":
                existing_race = self.get_repo_issue()
                if existing_race is not None:
                    return {"created": False, "issue": existing_race}
            raise

    # ------------------------------------------------------------------
    # Timed Claim Leases, Heartbeats & Stale-Claim Recovery (#4)
    # ------------------------------------------------------------------
    def heartbeat_issue(
        self,
        number: int | str,
        *,
        actor: str | None = None,
        ttl: int | float | str | None = "30m",
    ) -> dict[str, Any]:
        """Extend an active claim lease and update claim_heartbeat_at."""
        num = parse_issue_number(number)
        actor_clean = _clean_actor(actor)
        ttl_sec = parse_duration_seconds(ttl, field_name="ttl")
        now = utc_now_iso()
        expires_at = (
            (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=ttl_sec)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
            if ttl_sec is not None
            else None
        )
        with self._lock:
            cur = self._begin_immediate()
            try:
                existing = self._ensure_issue_exists(cur, num)
                self._assert_not_protected_repo_cur(existing, "leased/heartbeated")
                if existing["status"] != "in_progress":
                    raise ConflictError(
                        f"Issue #{num} is '{existing['status']}' (expected 'in_progress' to heartbeat).",
                        code="not_in_progress",
                    )
                eff_claimed = existing["claimed_by"] or actor_clean
                cur.execute(
                    """
                    UPDATE issues
                    SET claimed_by = ?, claim_heartbeat_at = ?, claim_expires_at = ?, updated_at = ?
                    WHERE number = ?;
                    """,
                    (eff_claimed, now, expires_at, now, num),
                )
                self._log_activity(
                    cur,
                    num,
                    "issue_heartbeat",
                    actor_clean,
                    f"Claim lease renewed by {actor_clean}" + (f" (expires {expires_at})" if expires_at else ""),
                    [{"field": "claim_expires_at", "old": existing["claim_expires_at"], "new": expires_at}],
                    created_at=now,
                )
                self._record_workspace_event(
                    cur,
                    "issue_heartbeat",
                    num,
                    actor_clean,
                    f"Issue #{num} lease heartbeat by {actor_clean}",
                    {"claim_expires_at": expires_at},
                    created_at=now,
                )
                row = self._ensure_issue_exists(cur, num)
                detail = self._build_issue_detail(cur, row)
                cur.execute("COMMIT;")
                return detail
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def list_stale_claims(self) -> list[dict[str, Any]]:
        """Return all in_progress issues whose timed claim lease has expired."""
        now_iso = utc_now_iso()
        with self._lock:
            cur = self._conn.cursor()
            rows = cur.execute(
                """
                SELECT * FROM issues
                WHERE archived = 0 AND status = 'in_progress'
                  AND claim_expires_at IS NOT NULL AND claim_expires_at <= ?
                ORDER BY claim_expires_at ASC, number ASC;
                """,
                (now_iso,),
            ).fetchall()
            return [self._row_to_issue_summary(cur, r) for r in rows]

    def reap_stale_claims(
        self,
        *,
        reset_status: str = "open",
        dry_run: bool = False,
        actor: str | None = None,
    ) -> dict[str, Any]:
        """Release expired claim leases and optionally reset stale in_progress issues back to open."""
        target_status = validate_enum(reset_status, ("open", "on_hold", "blocked"), "reset_status")
        actor_clean = _clean_actor(actor, default="lease-reaper")
        now = utc_now_iso()
        with self._lock:
            cur = self._begin_immediate()
            try:
                rows = cur.execute(
                    """
                    SELECT * FROM issues
                    WHERE archived = 0 AND issue_type != ? AND status = 'in_progress'
                      AND claim_expires_at IS NOT NULL AND claim_expires_at <= ?
                    ORDER BY claim_expires_at ASC, number ASC;
                    """,
                    (SINGLETON_REPO_TYPE, now),
                ).fetchall()
                reaped: list[dict[str, Any]] = []
                for r in rows:
                    num = int(r["number"])
                    reaped.append(
                        {
                            "number": num,
                            "display_id": f"#{num}",
                            "summary": r["summary"],
                            "previous_claimed_by": r["claimed_by"],
                            "expired_at": r["claim_expires_at"],
                            "new_status": target_status,
                        }
                    )
                    if not dry_run:
                        cur.execute(
                            """
                            UPDATE issues
                            SET status = ?, claimed_by = NULL, claimed_at = NULL,
                                claim_expires_at = NULL, claim_heartbeat_at = NULL, updated_at = ?
                            WHERE number = ?;
                            """,
                            (target_status, now, num),
                        )
                        self._log_activity(
                            cur,
                            num,
                            "stale_claims_reaped",
                            actor_clean,
                            f"Reaped expired claim lease (was {r['claimed_by'] or 'unknown'}); reset to {target_status}",
                            [
                                {"field": "status", "old": r["status"], "new": target_status},
                                {"field": "claimed_by", "old": r["claimed_by"], "new": None},
                            ],
                            created_at=now,
                        )
                        self._sync_fts(cur, num)
                if not dry_run and reaped:
                    self._record_workspace_event(
                        cur,
                        "stale_claims_reaped",
                        None,
                        actor_clean,
                        f"Reaped {len(reaped)} stale claim(s)",
                        {"issue_numbers": [x["number"] for x in reaped]},
                        created_at=now,
                    )
                cur.execute("COMMIT;")
                out_reap = {
                    "ok": True,
                    "dry_run": bool(dry_run),
                    "stale_count": len(reaped),
                    "reaped_count": 0 if dry_run else len(reaped),
                    "reset_status": target_status,
                    "items": reaped,
                    "reaped": reaped,
                }
            except Exception:
                cur.execute("ROLLBACK;")
                raise
        if not dry_run and reaped:
            self._dispatch_local_hooks_safe(
                "stale_claims_reaped",
                issue_number=None,
                actor=actor_clean,
                summary=f"Reaped {len(reaped)} stale claim(s)",
                payload={"reaped_count": len(reaped), "issues": [r["number"] for r in reaped]},
            )
        return out_reap

    # ------------------------------------------------------------------
    # Declared File / Path Ownership Scopes & Overlap Detection (#5)
    # ------------------------------------------------------------------
    def set_issue_scopes(
        self,
        number: int | str,
        scopes: Sequence[str] | str | None,
        *,
        mode: str = "set",
        actor: str | None = None,
    ) -> dict[str, Any]:
        """Set, add, or remove declared file ownership globs on an issue."""
        num = parse_issue_number(number)
        clean_mode = validate_enum(mode, ("set", "add", "remove"), "mode")
        incoming = normalize_file_scopes(scopes)
        actor_clean = _clean_actor(actor)
        now = utc_now_iso()
        with self._lock:
            cur = self._begin_immediate()
            try:
                existing = self._ensure_issue_exists(cur, num)
                current = json.loads(existing["file_scopes_json"] or "[]")
                if clean_mode == "set":
                    updated_scopes = incoming
                elif clean_mode == "add":
                    updated_scopes = normalize_file_scopes([*current, *incoming])
                else:
                    rem = set(incoming)
                    updated_scopes = [s for s in current if s not in rem]
                cur.execute(
                    "UPDATE issues SET file_scopes_json = ?, updated_at = ? WHERE number = ?;",
                    (json.dumps(updated_scopes), now, num),
                )
                self._sync_fts(cur, num)
                self._log_activity(
                    cur,
                    num,
                    "scopes_updated",
                    actor_clean,
                    f"Updated file scopes ({clean_mode}): {', '.join(updated_scopes) or 'none'}",
                    [{"field": "file_scopes", "old": current, "new": updated_scopes}],
                    created_at=now,
                )
                self._record_workspace_event(
                    cur,
                    "scopes_updated",
                    num,
                    actor_clean,
                    f"Updated file scopes on #{num}",
                    {"file_scopes": updated_scopes},
                    created_at=now,
                )
                row = self._ensure_issue_exists(cur, num)
                detail = self._build_issue_detail(cur, row)
                detail["scope_conflicts"] = self._active_scope_conflicts_cur(cur, updated_scopes, exclude_number=num)
                cur.execute("COMMIT;")
                return detail
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def check_scope_conflicts(
        self,
        issue_number: int | str | None = None,
        *,
        scopes: Sequence[str] | str | None = None,
    ) -> dict[str, Any]:
        """Check whether an issue or candidate glob list overlaps any active in_progress issue scopes."""
        exclude_num: int | None = None
        with self._lock:
            cur = self._conn.cursor()
            if issue_number is not None:
                exclude_num = parse_issue_number(issue_number)
                row = self._ensure_issue_exists(cur, exclude_num)
                target_scopes = json.loads(row["file_scopes_json"] or "[]")
            else:
                target_scopes = normalize_file_scopes(scopes)
            conflicts = self._active_scope_conflicts_cur(cur, target_scopes, exclude_number=exclude_num)
        return {
            "ok": True,
            "issue_number": exclude_num,
            "file_scopes": target_scopes,
            "has_conflicts": bool(conflicts),
            "conflict_count": len(conflicts),
            "conflicts": conflicts,
        }

    # ------------------------------------------------------------------
    # Lightweight Human Approval / Review Gates (#6)
    # ------------------------------------------------------------------
    def _record_review_action(
        self,
        number: int | str,
        *,
        action: str,
        actor: str | None = None,
        note: str = "",
        keep_status: bool = False,
        move_to_in_progress: bool = False,
    ) -> dict[str, Any]:
        num = parse_issue_number(number)
        actor_clean = _clean_actor(actor)
        clean_note = validate_optional_text(note) or ""
        now = utc_now_iso()
        state_map = {"request": "pending", "approve": "approved", "changes_requested": "changes_requested"}
        event_map = {
            "request": "review_requested",
            "approve": "review_approved",
            "changes_requested": "review_changes_requested",
        }
        new_review_state = state_map[action]
        with self._lock:
            cur = self._begin_immediate()
            try:
                existing = self._ensure_issue_exists(cur, num)
                self._assert_not_protected_repo_cur(existing, "placed into review gate")
                cur.execute(
                    "INSERT INTO issue_reviews (issue_number, action, actor, note, created_at) VALUES (?, ?, ?, ?, ?);",
                    (num, action, actor_clean, clean_note, now),
                )
                updates: dict[str, Any] = {"review_state": new_review_state, "updated_at": now}
                changes: list[dict[str, Any]] = [
                    {"field": "review_state", "old": existing["review_state"], "new": new_review_state}
                ]
                if action == "request":
                    updates["review_requested_by"] = actor_clean
                    updates["review_requested_at"] = now
                    updates["review_note"] = clean_note
                    if not keep_status and existing["status"] != "in_review":
                        updates["status"] = "in_review"
                        updates["closed_at"] = None
                        changes.append({"field": "status", "old": existing["status"], "new": "in_review"})
                else:
                    updates["reviewed_by"] = actor_clean
                    updates["reviewed_at"] = now
                    updates["review_note"] = clean_note
                    if action == "changes_requested" and move_to_in_progress and existing["status"] != "in_progress":
                        updates["status"] = "in_progress"
                        updates["closed_at"] = None
                        changes.append({"field": "status", "old": existing["status"], "new": "in_progress"})
                set_clause = ", ".join(f"{k} = ?" for k in updates)
                cur.execute(f"UPDATE issues SET {set_clause} WHERE number = ?;", [*updates.values(), num])
                self._sync_fts(cur, num)
                summary_txt = f"Review {new_review_state} by {actor_clean}" + (f": {clean_note}" if clean_note else "")
                self._log_activity(cur, num, event_map[action], actor_clean, summary_txt, changes, created_at=now)
                self._record_workspace_event(
                    cur,
                    event_map[action],
                    num,
                    actor_clean,
                    f"Issue #{num} {summary_txt}",
                    {"review_state": new_review_state, "note": clean_note},
                    created_at=now,
                )
                row = self._ensure_issue_exists(cur, num)
                detail = self._build_issue_detail(cur, row)
                cur.execute("COMMIT;")
            except Exception:
                cur.execute("ROLLBACK;")
                raise
        self._dispatch_local_hooks_safe(
            event_map[action],
            issue_number=num,
            actor=actor_clean,
            summary=f"Issue #{num} {summary_txt}",
            payload={"review_state": new_review_state, "note": clean_note},
        )
        return detail

    def request_review(
        self,
        number: int | str,
        *,
        actor: str | None = None,
        note: str = "",
        keep_status: bool = False,
    ) -> dict[str, Any]:
        return self._record_review_action(number, action="request", actor=actor, note=note, keep_status=keep_status)

    def approve_review(self, number: int | str, *, actor: str | None = None, note: str = "") -> dict[str, Any]:
        return self._record_review_action(number, action="approve", actor=actor, note=note)

    def request_changes(
        self,
        number: int | str,
        *,
        actor: str | None = None,
        note: str = "",
        move_to_in_progress: bool = False,
    ) -> dict[str, Any]:
        return self._record_review_action(
            number, action="changes_requested", actor=actor, note=note, move_to_in_progress=move_to_in_progress
        )

    def list_reviews(
        self,
        issue_number: int | str | None = None,
        *,
        state: str | None = None,
    ) -> list[dict[str, Any]]:
        clean_state = validate_enum(state, VALID_REVIEW_STATES, "review_state") if state is not None else None
        with self._lock:
            cur = self._conn.cursor()
            if issue_number is not None:
                num = parse_issue_number(issue_number)
                self._ensure_issue_exists(cur, num)
                return self._list_reviews_cur(cur, num)
            where = ["archived = 0", "review_state IS NOT NULL"]
            params: list[Any] = []
            if clean_state is not None:
                where.append("review_state = ?")
                params.append(clean_state)
            rows = cur.execute(
                f"SELECT * FROM issues WHERE {' AND '.join(where)} ORDER BY updated_at DESC, number DESC;",
                params,
            ).fetchall()
            return [self._row_to_issue_summary(cur, r) for r in rows]

    # ------------------------------------------------------------------
    # Structured Verification Ledger (#7)
    # ------------------------------------------------------------------
    def record_verification(
        self,
        number: int | str,
        *,
        command: str,
        exit_code: int,
        status: str | None = None,
        passed_count: int | None = None,
        failed_count: int | None = None,
        skipped_count: int | None = None,
        duration_ms: int | None = None,
        commit_sha: str | None = None,
        excerpt: str = "",
        allow_secrets: bool = False,
        redact_secrets: bool = False,
        actor: str | None = None,
    ) -> dict[str, Any]:
        from .secrets_guard import enforce_secrets_policy

        num = parse_issue_number(number)
        checked_sec, _ = enforce_secrets_policy(
            {
                "verification.command": command if isinstance(command, str) else None,
                "verification.excerpt": excerpt if isinstance(excerpt, str) else None,
            },
            allow_secrets=allow_secrets,
            redact_secrets=redact_secrets,
        )
        if isinstance(command, str) and checked_sec.get("verification.command") is not None:
            command = checked_sec["verification.command"] or command
        if isinstance(excerpt, str) and checked_sec.get("verification.excerpt") is not None:
            excerpt = checked_sec["verification.excerpt"] or ""
        cmd_clean = validate_summary(command)
        if isinstance(exit_code, bool) or not isinstance(exit_code, int):
            raise ValidationError("exit_code must be an integer.")
        eff_status = (
            validate_enum(status, VALID_VERIFICATION_STATUSES, "status")
            if status is not None
            else ("passed" if exit_code == 0 else "failed")
        )
        for label, val in (
            ("passed_count", passed_count),
            ("failed_count", failed_count),
            ("skipped_count", skipped_count),
            ("duration_ms", duration_ms),
        ):
            if val is not None and (isinstance(val, bool) or not isinstance(val, int) or val < 0):
                raise ValidationError(f"{label} must be a non-negative integer.")
        sha_clean = validate_git_sha(commit_sha) if commit_sha and str(commit_sha).strip() else None
        excerpt_clean = (excerpt or "").strip()[:4000]
        actor_clean = _clean_actor(actor)
        now = utc_now_iso()
        with self._lock:
            cur = self._begin_immediate()
            try:
                self._ensure_issue_exists(cur, num)
                cur.execute(
                    """
                    INSERT INTO issue_verifications (
                        issue_number, command, exit_code, status,
                        passed_count, failed_count, skipped_count, duration_ms,
                        commit_sha, excerpt, actor, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        num,
                        cmd_clean,
                        exit_code,
                        eff_status,
                        passed_count,
                        failed_count,
                        skipped_count,
                        duration_ms,
                        sha_clean,
                        excerpt_clean,
                        actor_clean,
                        now,
                    ),
                )
                vid = int(cur.lastrowid or 0)
                cur.execute("UPDATE issues SET updated_at = ? WHERE number = ?;", (now, num))
                self._sync_fts(cur, num)
                self._log_activity(
                    cur,
                    num,
                    "verification_recorded",
                    actor_clean,
                    f"Verification #{vid} ({eff_status}, exit={exit_code}): {cmd_clean}",
                    [{"field": "verification", "old": None, "new": f"{eff_status} (exit {exit_code})"}],
                    created_at=now,
                )
                self._record_workspace_event(
                    cur,
                    "verification_recorded",
                    num,
                    actor_clean,
                    f"Verification #{vid} on #{num}: {eff_status} (exit={exit_code})",
                    {"verification_id": vid, "status": eff_status, "exit_code": exit_code},
                    created_at=now,
                )
                vrow = cur.execute("SELECT * FROM issue_verifications WHERE id = ?;", (vid,)).fetchone()
                cur.execute("COMMIT;")
                v_out = {
                    "id": int(vrow["id"]),
                    "issue_number": int(vrow["issue_number"]),
                    "command": vrow["command"],
                    "exit_code": int(vrow["exit_code"]),
                    "status": vrow["status"],
                    "passed_count": vrow["passed_count"],
                    "failed_count": vrow["failed_count"],
                    "skipped_count": vrow["skipped_count"],
                    "duration_ms": vrow["duration_ms"],
                    "commit_sha": vrow["commit_sha"],
                    "excerpt": vrow["excerpt"],
                    "actor": vrow["actor"],
                    "created_at": vrow["created_at"],
                }
            except Exception:
                cur.execute("ROLLBACK;")
                raise
        self._dispatch_local_hooks_safe(
            "verification_recorded",
            issue_number=num,
            actor=actor_clean,
            summary=f"Verification #{vid} ({eff_status}, exit={exit_code}) on #{num}: {cmd_clean}",
            payload={"verification_id": vid, "status": eff_status, "exit_code": exit_code},
        )
        if eff_status == "failed":
            self._dispatch_local_hooks_safe(
                "verification_failed",
                issue_number=num,
                actor=actor_clean,
                summary=f"Verification FAILED on #{num} (exit={exit_code}): {cmd_clean}",
                payload={"verification_id": vid, "exit_code": exit_code, "command": cmd_clean},
            )
        return v_out

    def list_verifications(self, number: int | str) -> list[dict[str, Any]]:
        num = parse_issue_number(number)
        with self._lock:
            cur = self._conn.cursor()
            self._ensure_issue_exists(cur, num)
            return self._list_verifications_cur(cur, num)

    # ------------------------------------------------------------------
    # Reusable Issue Templates / Blueprints (#15)
    # ------------------------------------------------------------------
    def _row_to_template(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": int(row["id"]),
            "name": row["name"],
            "description": row["description"],
            "issue_type": row["issue_type"],
            "priority": row["priority"],
            "labels": json.loads(row["labels_json"] or "[]"),
            "summary_prefix": row["summary_prefix"],
            "body_template": row["body_template"],
            "checklist": json.loads(row["checklist_json"] or "[]"),
            "file_scopes": json.loads(row["file_scopes_json"] or "[]"),
            "created_by": row["created_by"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_templates(self) -> list[dict[str, Any]]:
        with self._lock:
            cur = self._conn.cursor()
            rows = cur.execute("SELECT * FROM issue_templates ORDER BY name ASC;").fetchall()
            return [self._row_to_template(r) for r in rows]

    def get_template(self, name: str) -> dict[str, Any]:
        clean = validate_template_name(name)
        with self._lock:
            cur = self._conn.cursor()
            row = cur.execute("SELECT * FROM issue_templates WHERE name = ?;", (clean,)).fetchone()
            if row is not None:
                return self._row_to_template(row)
        # Allow applying built-in templates by name even before explicit seeding
        for builtin in BUILTIN_ISSUE_TEMPLATES:
            if builtin["name"] == clean:
                return {
                    "id": 0,
                    "name": builtin["name"],
                    "description": builtin["description"],
                    "issue_type": builtin["issue_type"],
                    "priority": builtin["priority"],
                    "labels": list(builtin["labels"]),
                    "summary_prefix": builtin["summary_prefix"],
                    "body_template": builtin["body_template"],
                    "checklist": list(builtin["checklist"]),
                    "file_scopes": list(builtin["file_scopes"]),
                    "created_by": "builtin",
                    "created_at": "",
                    "updated_at": "",
                    "builtin": True,
                }
        raise NotFoundError(f"Issue template '{clean}' not found.")

    def create_template(
        self,
        name: str,
        *,
        description: str = "",
        issue_type: str = DEFAULT_ISSUE_TYPE,
        priority: str = DEFAULT_PRIORITY,
        labels: Sequence[str] | str | None = None,
        summary_prefix: str = "",
        body_template: str = "",
        checklist: Sequence[str] | None = None,
        file_scopes: Sequence[str] | str | None = None,
        actor: str | None = None,
    ) -> dict[str, Any]:
        clean_name = validate_template_name(name)
        clean_type = validate_enum(issue_type, VALID_ISSUE_TYPES, "issue_type")
        if clean_type == SINGLETON_REPO_TYPE:
            raise ValidationError("Templates cannot target singleton 'repo' issue type.")
        clean_prio = validate_enum(priority, VALID_PRIORITIES, "priority")
        clean_labels = normalize_label_list(labels)
        clean_scopes = normalize_file_scopes(file_scopes)
        clean_cl = [validate_checklist_text(c) for c in (checklist or [])]
        clean_desc = validate_optional_text(description) or ""
        clean_prefix = (summary_prefix or "").replace("\n", " ").replace("\r", " ")
        body_html = ""
        if body_template and str(body_template).strip():
            body_html, _, _ = validate_mandatory_rich_text(body_template, field_label="Template body")
        actor_clean = _clean_actor(actor)
        now = utc_now_iso()
        with self._lock:
            cur = self._begin_immediate()
            try:
                if cur.execute("SELECT 1 FROM issue_templates WHERE name = ?;", (clean_name,)).fetchone():
                    raise ConflictError(f"Issue template '{clean_name}' already exists.")
                cur.execute(
                    """
                    INSERT INTO issue_templates (
                        name, description, issue_type, priority, labels_json, summary_prefix,
                        body_template, checklist_json, file_scopes_json, created_by, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        clean_name,
                        clean_desc,
                        clean_type,
                        clean_prio,
                        json.dumps(clean_labels),
                        clean_prefix,
                        body_html,
                        json.dumps(clean_cl),
                        json.dumps(clean_scopes),
                        actor_clean,
                        now,
                        now,
                    ),
                )
                self._record_workspace_event(
                    cur,
                    "template_created",
                    None,
                    actor_clean,
                    f"Issue template '{clean_name}' created",
                    {"name": clean_name},
                    created_at=now,
                )
                row = cur.execute("SELECT * FROM issue_templates WHERE name = ?;", (clean_name,)).fetchone()
                cur.execute("COMMIT;")
                return self._row_to_template(row)
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def delete_template(self, name: str, *, actor: str | None = None) -> dict[str, Any]:
        clean = validate_template_name(name)
        actor_clean = _clean_actor(actor)
        with self._lock:
            cur = self._begin_immediate()
            try:
                row = cur.execute("SELECT id, name FROM issue_templates WHERE name = ?;", (clean,)).fetchone()
                if row is None:
                    raise NotFoundError(f"Issue template '{clean}' not found.")
                cur.execute("DELETE FROM issue_templates WHERE name = ?;", (clean,))
                self._record_workspace_event(
                    cur,
                    "template_deleted",
                    None,
                    actor_clean,
                    f"Issue template '{clean}' deleted",
                    {"name": clean},
                )
                cur.execute("COMMIT;")
                return {"deleted": True, "name": clean}
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def seed_builtin_templates(self, *, actor: str | None = None) -> dict[str, Any]:
        """Idempotently install the 4 built-in project issue templates into SQLite."""
        created: list[str] = []
        skipped: list[str] = []
        for tpl in BUILTIN_ISSUE_TEMPLATES:
            try:
                self.create_template(
                    tpl["name"],
                    description=tpl["description"],
                    issue_type=tpl["issue_type"],
                    priority=tpl["priority"],
                    labels=tpl["labels"],
                    summary_prefix=tpl["summary_prefix"],
                    body_template=tpl["body_template"],
                    checklist=tpl["checklist"],
                    file_scopes=tpl["file_scopes"],
                    actor=actor or "itrack",
                )
                created.append(tpl["name"])
            except ConflictError:
                skipped.append(tpl["name"])
        return {"ok": True, "created": created, "skipped": skipped, "templates": self.list_templates()}

    # ------------------------------------------------------------------
    # Optional Remote Issue Bridge Metadata (#16)
    # ------------------------------------------------------------------
    def set_remote_link(
        self,
        number: int | str,
        *,
        provider: str,
        repo: str,
        remote_issue_number: int | str,
        remote_url: str | None = None,
        actor: str | None = None,
    ) -> dict[str, Any]:
        num = parse_issue_number(number)
        clean_prov = validate_enum(provider, VALID_REMOTE_PROVIDERS, "provider")
        clean_repo = validate_remote_repo(repo)
        r_num = parse_positive_int(remote_issue_number, "remote_issue_number")
        clean_url = validate_optional_url(remote_url, "remote_url")
        if clean_url is None:
            clean_url = (
                f"https://github.com/{clean_repo}/issues/{r_num}"
                if clean_prov == "github"
                else f"https://gitlab.com/{clean_repo}/-/issues/{r_num}"
            )
        actor_clean = _clean_actor(actor)
        now = utc_now_iso()
        with self._lock:
            cur = self._begin_immediate()
            try:
                self._ensure_issue_exists(cur, num)
                cur.execute(
                    """
                    UPDATE issues
                    SET remote_provider = ?, remote_repo = ?, remote_issue_number = ?,
                        remote_url = ?, remote_synced_at = ?, updated_at = ?
                    WHERE number = ?;
                    """,
                    (clean_prov, clean_repo, r_num, clean_url, now, now, num),
                )
                self._sync_fts(cur, num)
                self._log_activity(
                    cur,
                    num,
                    "remote_synced",
                    actor_clean,
                    f"Linked remote {clean_prov} {clean_repo}#{r_num}",
                    [{"field": "remote_link", "old": None, "new": clean_url}],
                    created_at=now,
                )
                self._record_workspace_event(
                    cur,
                    "remote_synced",
                    num,
                    actor_clean,
                    f"Linked #{num} <-> {clean_prov}:{clean_repo}#{r_num}",
                    {"provider": clean_prov, "repo": clean_repo, "remote_issue_number": r_num},
                    created_at=now,
                )
                row = self._ensure_issue_exists(cur, num)
                detail = self._build_issue_detail(cur, row)
                cur.execute("COMMIT;")
                return detail
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def find_issue_by_remote(self, provider: str, repo: str, remote_issue_number: int) -> dict[str, Any] | None:
        clean_prov = validate_enum(provider, VALID_REMOTE_PROVIDERS, "provider")
        clean_repo = validate_remote_repo(repo)
        with self._lock:
            cur = self._conn.cursor()
            row = cur.execute(
                """
                SELECT * FROM issues
                WHERE remote_provider = ? AND remote_repo = ? AND remote_issue_number = ?
                LIMIT 1;
                """,
                (clean_prov, clean_repo, int(remote_issue_number)),
            ).fetchone()
            return self._build_issue_detail(cur, row) if row is not None else None

    def list_remote_links(
        self,
        *,
        provider: str | None = None,
        repo: str | None = None,
    ) -> list[dict[str, Any]]:
        clean_prov = validate_enum(provider, VALID_REMOTE_PROVIDERS, "provider") if provider else None
        clean_repo = validate_remote_repo(repo) if repo else None
        where = ["remote_provider IS NOT NULL", "remote_repo IS NOT NULL"]
        params: list[Any] = []
        if clean_prov:
            where.append("remote_provider = ?")
            params.append(clean_prov)
        if clean_repo:
            where.append("remote_repo = ?")
            params.append(clean_repo)
        with self._lock:
            cur = self._conn.cursor()
            rows = cur.execute(
                f"SELECT * FROM issues WHERE {' AND '.join(where)} ORDER BY number ASC;",
                params,
            ).fetchall()
            return [self._row_to_issue_summary(cur, r) for r in rows]

    # ------------------------------------------------------------------
    # Workspace-Local Search History (Excluded from JSONL Ledger)
    # ------------------------------------------------------------------
    def record_search_history(
        self,
        query: str,
        *,
        mode: str = "grouped",
        regex: bool = False,
        fuzzy: bool = False,
        result_count: int = 0,
        actor: str | None = None,
        max_entries: int = 50,
    ) -> dict[str, Any] | None:
        clean_q = (query or "").strip()
        if not clean_q:
            return None
        clean_mode = mode if mode in ("grouped", "hits") else "grouped"
        actor_clean = _clean_actor(actor)
        now = utc_now_iso()
        with self._lock:
            cur = self._begin_immediate()
            try:
                # Deduplicate identical query+flags so history stays crisp and recent-first
                cur.execute(
                    """
                    DELETE FROM search_history
                    WHERE query = ? AND mode = ? AND regex = ? AND fuzzy = ?;
                    """,
                    (clean_q, clean_mode, 1 if regex else 0, 1 if fuzzy else 0),
                )
                cur.execute(
                    """
                    INSERT INTO search_history (query, mode, regex, fuzzy, result_count, actor, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        clean_q[:500],
                        clean_mode,
                        1 if regex else 0,
                        1 if fuzzy else 0,
                        max(0, int(result_count)),
                        actor_clean,
                        now,
                    ),
                )
                hid = int(cur.lastrowid or 0)
                cur.execute(
                    """
                    DELETE FROM search_history
                    WHERE id NOT IN (
                        SELECT id FROM search_history ORDER BY created_at DESC, id DESC LIMIT ?
                    );
                    """,
                    (max(1, int(max_entries)),),
                )
                cur.execute("COMMIT;")
                return {
                    "id": hid,
                    "query": clean_q[:500],
                    "mode": clean_mode,
                    "regex": bool(regex),
                    "fuzzy": bool(fuzzy),
                    "result_count": max(0, int(result_count)),
                    "actor": actor_clean,
                    "created_at": now,
                }
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    def list_search_history(self, *, limit: int = 20) -> list[dict[str, Any]]:
        eff_limit = max(1, min(int(limit), 100))
        with self._lock:
            cur = self._conn.cursor()
            rows = cur.execute(
                "SELECT * FROM search_history ORDER BY created_at DESC, id DESC LIMIT ?;",
                (eff_limit,),
            ).fetchall()
            return [
                {
                    "id": int(r["id"]),
                    "query": str(r["query"]),
                    "mode": str(r["mode"]),
                    "regex": bool(r["regex"]),
                    "fuzzy": bool(r["fuzzy"]),
                    "result_count": int(r["result_count"]),
                    "actor": str(r["actor"]),
                    "created_at": str(r["created_at"]),
                }
                for r in rows
            ]

    def clear_search_history(self) -> dict[str, Any]:
        with self._lock:
            cur = self._begin_immediate()
            try:
                cnt = int(cur.execute("SELECT COUNT(*) AS cnt FROM search_history;").fetchone()["cnt"])
                cur.execute("DELETE FROM search_history;")
                cur.execute("COMMIT;")
                return {"ok": True, "cleared": cnt}
            except Exception:
                cur.execute("ROLLBACK;")
                raise

    # ------------------------------------------------------------------
    # Local Event Hook Safe Dispatch (#8)
    # ------------------------------------------------------------------
    def _dispatch_local_hooks_safe(
        self,
        event_type: str,
        *,
        issue_number: int | None = None,
        actor: str = "anonymous",
        summary: str = "",
        payload: dict[str, Any] | None = None,
    ) -> None:
        if not (self._data_dir / "local-hooks.json").is_file():
            return
        try:
            from .hooks import dispatch_local_hooks

            dispatch_local_hooks(
                self._data_dir,
                event_type,
                issue_number=issue_number,
                actor=actor,
                summary=summary,
                payload=payload,
            )
        except Exception:
            pass

    # ------------------------------------------------------------------
    # "Needs My Attention" Human & Agent Inbox (#5)
    # ------------------------------------------------------------------
    def get_inbox_feed(
        self,
        *,
        actor: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        """Aggregate pending reviews, @mentions, blocked issues, failed verifications, and stale claims."""
        eff_limit = max(1, min(int(limit), 200))
        clean_actor = (actor or "").strip()
        actor_lower = clean_actor.lower()
        now_iso = utc_now_iso()
        done_sql = ", ".join(f"'{s}'" for s in DONE_STATUSES)

        with self._lock:
            cur = self._conn.cursor()

            rev_rows = cur.execute(
                """
                SELECT * FROM issues
                WHERE archived = 0 AND review_state = 'pending'
                ORDER BY updated_at DESC, number DESC LIMIT ?;
                """,
                (eff_limit,),
            ).fetchall()
            pending_reviews = [self._row_to_issue_summary(cur, r) for r in rev_rows]

            stale_rows = cur.execute(
                """
                SELECT * FROM issues
                WHERE archived = 0 AND status = 'in_progress'
                  AND claim_expires_at IS NOT NULL AND claim_expires_at < ?
                ORDER BY claim_expires_at ASC, number ASC LIMIT ?;
                """,
                (now_iso, eff_limit),
            ).fetchall()
            stale_claims = [self._row_to_issue_summary(cur, r) for r in stale_rows]

            blk_rows = cur.execute(
                f"""
                SELECT DISTINCT i.* FROM issues i
                WHERE i.archived = 0 AND i.issue_type != '{SINGLETON_REPO_TYPE}'
                  AND i.status NOT IN ({done_sql})
                  AND (
                    i.status = 'blocked'
                    OR EXISTS (
                      SELECT 1 FROM issue_relationships r
                      JOIN issues b ON b.number = (CASE WHEN r.relation_type = 'blocked_by' THEN r.target_number ELSE r.source_number END)
                      WHERE ((r.source_number = i.number AND r.relation_type = 'blocked_by')
                          OR (r.target_number = i.number AND r.relation_type = 'blocks'))
                        AND b.archived = 0 AND b.status NOT IN ({done_sql})
                    )
                  )
                ORDER BY i.updated_at DESC, i.number DESC LIMIT ?;
                """,
                (eff_limit,),
            ).fetchall()
            blocked_issues = [self._row_to_issue_summary(cur, r) for r in blk_rows]

            fv_rows = cur.execute(
                f"""
                SELECT i.*, v.id AS ver_id, v.command AS ver_cmd, v.exit_code AS ver_exit, v.created_at AS ver_at
                FROM issues i
                JOIN issue_verifications v ON v.id = (
                    SELECT MAX(v2.id) FROM issue_verifications v2 WHERE v2.issue_number = i.number
                )
                WHERE i.archived = 0 AND i.status NOT IN ({done_sql}) AND v.status = 'failed'
                ORDER BY v.created_at DESC, i.number DESC LIMIT ?;
                """,
                (eff_limit,),
            ).fetchall()
            failed_verifications: list[dict[str, Any]] = []
            for r in fv_rows:
                summ = self._row_to_issue_summary(cur, r)
                summ["latest_failed_verification"] = {
                    "id": int(r["ver_id"]),
                    "command": str(r["ver_cmd"]),
                    "exit_code": int(r["ver_exit"]),
                    "created_at": str(r["ver_at"]),
                }
                failed_verifications.append(summ)

            mention_pat = re.compile(
                rf"(?<![A-Za-z0-9_])@{re.escape(actor_lower)}(?![A-Za-z0-9_.-])"
                if actor_lower
                else r"(?<![A-Za-z0-9_])@([A-Za-z][A-Za-z0-9_.-]{1,39})\b",
                re.IGNORECASE,
            )
            mentions: list[dict[str, Any]] = []
            cmt_rows = cur.execute(
                f"""
                SELECT c.id, c.issue_number, c.author, c.body_text, c.created_at,
                       i.summary AS issue_summary, i.status AS issue_status, i.priority AS issue_priority
                FROM comments c
                JOIN issues i ON i.number = c.issue_number
                WHERE i.archived = 0 AND i.status NOT IN ({done_sql}) AND instr(c.body_text, '@') > 0
                ORDER BY c.created_at DESC, c.id DESC LIMIT 200;
                """
            ).fetchall()
            for cr in cmt_rows:
                btxt = str(cr["body_text"] or "")
                m = mention_pat.search(btxt)
                if m:
                    mentions.append(
                        {
                            "source": "comment",
                            "issue_number": int(cr["issue_number"]),
                            "display_id": f"#{int(cr['issue_number'])}",
                            "comment_id": int(cr["id"]),
                            "comment_display_id": f"C-{int(cr['id'])}",
                            "issue_summary": str(cr["issue_summary"]),
                            "issue_status": str(cr["issue_status"]),
                            "issue_priority": str(cr["issue_priority"]),
                            "author": str(cr["author"]),
                            "mentioned": m.group(0),
                            "excerpt": btxt[:180],
                            "created_at": str(cr["created_at"]),
                        }
                    )
                    if len(mentions) >= eff_limit:
                        break

        feed: list[dict[str, Any]] = []
        for iss in pending_reviews:
            feed.append(
                {
                    "category": "pending_review",
                    "urgency": 1,
                    "issue_number": iss["number"],
                    "display_id": iss["display_id"],
                    "summary": iss["summary"],
                    "status": iss["status"],
                    "priority": iss["priority"],
                    "detail": iss.get("review_note") or f"Review requested by {iss.get('review_requested_by') or 'unknown'}",
                    "timestamp": iss.get("review_requested_at") or iss["updated_at"],
                }
            )
        for iss in failed_verifications:
            fv = iss["latest_failed_verification"]
            feed.append(
                {
                    "category": "failed_verification",
                    "urgency": 2,
                    "issue_number": iss["number"],
                    "display_id": iss["display_id"],
                    "summary": iss["summary"],
                    "status": iss["status"],
                    "priority": iss["priority"],
                    "detail": f"exit={fv['exit_code']}: {fv['command']}",
                    "timestamp": fv["created_at"],
                }
            )
        for iss in stale_claims:
            feed.append(
                {
                    "category": "stale_claim",
                    "urgency": 3,
                    "issue_number": iss["number"],
                    "display_id": iss["display_id"],
                    "summary": iss["summary"],
                    "status": iss["status"],
                    "priority": iss["priority"],
                    "detail": f"Claim by {iss.get('claimed_by') or 'unknown'} expired at {iss.get('claim_expires_at')}",
                    "timestamp": iss.get("claim_expires_at") or iss["updated_at"],
                }
            )
        for mn in mentions:
            feed.append(
                {
                    "category": "mention",
                    "urgency": 4,
                    "issue_number": mn["issue_number"],
                    "display_id": mn["display_id"],
                    "comment_id": mn["comment_id"],
                    "comment_display_id": mn["comment_display_id"],
                    "summary": mn["issue_summary"],
                    "status": mn["issue_status"],
                    "priority": mn["issue_priority"],
                    "detail": f"{mn['author']} mentioned {mn['mentioned']} in {mn['comment_display_id']}: {mn['excerpt']}",
                    "timestamp": mn["created_at"],
                }
            )
        for iss in blocked_issues:
            feed.append(
                {
                    "category": "blocked",
                    "urgency": 5,
                    "issue_number": iss["number"],
                    "display_id": iss["display_id"],
                    "summary": iss["summary"],
                    "status": iss["status"],
                    "priority": iss["priority"],
                    "detail": "Blocked (status or open blocking dependency)",
                    "timestamp": iss["updated_at"],
                }
            )

        feed.sort(key=lambda x: (x["urgency"], -(PRIORITY_SORT_RANK.get(x["priority"], 0)), x["timestamp"]))
        counts = {
            "pending_reviews": len(pending_reviews),
            "failed_verifications": len(failed_verifications),
            "stale_claims": len(stale_claims),
            "mentions": len(mentions),
            "blocked_issues": len(blocked_issues),
        }
        return {
            "ok": True,
            "actor_filter": clean_actor or None,
            "total_attention": sum(counts.values()),
            "counts": counts,
            "items": feed[:eff_limit],
            "pending_reviews": pending_reviews,
            "failed_verifications": failed_verifications,
            "stale_claims": stale_claims,
            "mentions": mentions,
            "blocked_issues": blocked_issues,
        }
