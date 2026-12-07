"""Rolling local SQLite Online Backups & One-Command Restore for iTrack (#3).

Snapshots are stored strictly inside the gitignored `itrack-issues/.backups/`
directory using SQLite's online `Connection.backup()` API so active stores can
be backed up and restored safely without leaving corrupted WAL frames.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
import re
import sqlite3
from typing import Any

from .models import DEFAULT_BACKUP_KEEP, NotFoundError, ValidationError, utc_now_iso

BACKUPS_DIRNAME = ".backups"
_SAFE_REASON_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def _backups_dir(store: Any) -> Path:
    bdir = Path(store.data_dir) / BACKUPS_DIRNAME
    bdir.mkdir(parents=True, exist_ok=True)
    return bdir


def _clean_reason(reason: str | None) -> str:
    raw = _SAFE_REASON_RE.sub("-", (reason or "manual").strip().lower()).strip("-")
    return (raw or "manual")[:40]


def create_backup(
    store: Any,
    *,
    reason: str = "manual",
    keep: int = DEFAULT_BACKUP_KEEP,
    actor: str | None = None,
) -> dict[str, Any]:
    """Create a consistent SQLite online backup snapshot and prune oldest snapshots beyond `keep`."""
    clean_reason = _clean_reason(reason)
    eff_keep = max(1, min(int(keep), 200))
    now_iso = utc_now_iso()
    ts_slug = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    backup_id = f"{ts_slug}_{clean_reason}"

    bdir = _backups_dir(store)
    db_dest = bdir / f"{backup_id}.db"
    meta_dest = bdir / f"{backup_id}.json"

    with store._lock:
        try:
            store._conn.execute("PRAGMA wal_checkpoint(PASSIVE);")
        except sqlite3.DatabaseError:
            pass
        issue_count = int(store._conn.execute("SELECT COUNT(*) FROM issues;").fetchone()[0])
        comment_count = int(store._conn.execute("SELECT COUNT(*) FROM comments;").fetchone()[0])

        dest_conn = sqlite3.connect(str(db_dest))
        try:
            store._conn.backup(dest_conn)
        finally:
            dest_conn.close()

    size_bytes = db_dest.stat().st_size if db_dest.is_file() else 0
    meta = {
        "backup_id": backup_id,
        "reason": clean_reason,
        "created_at": now_iso,
        "actor": (actor or "anonymous").strip() or "anonymous",
        "issue_count": issue_count,
        "comment_count": comment_count,
        "size_bytes": size_bytes,
        "path": str(db_dest),
    }
    meta_dest.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    pruned = prune_backups(store, keep=eff_keep)
    return {
        "ok": True,
        "backup": meta,
        "backup_id": meta["backup_id"],
        "reason": meta["reason"],
        "size_bytes": meta["size_bytes"],
        "path": meta["path"],
        "pruned": pruned["removed_ids"],
        "pruned_count": pruned["pruned_count"],
    }


def list_backups(store: Any) -> dict[str, Any]:
    """List local SQLite backup snapshots newest-first."""
    bdir = Path(store.data_dir) / BACKUPS_DIRNAME
    if not bdir.is_dir():
        return {
            "ok": True,
            "backup_dir": str(bdir),
            "backups_dir": str(bdir),
            "total": 0,
            "count": 0,
            "total_bytes": 0,
            "items": [],
            "backups": [],
        }

    items: list[dict[str, Any]] = []
    for db_file in sorted(bdir.glob("*.db"), key=lambda p: p.name, reverse=True):
        bid = db_file.stem
        meta_file = bdir / f"{bid}.json"
        meta: dict[str, Any] = {}
        if meta_file.is_file():
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                meta = {}
        st = db_file.stat()
        items.append(
            {
                "backup_id": str(meta.get("backup_id") or bid),
                "reason": str(meta.get("reason") or "unknown"),
                "created_at": str(meta.get("created_at") or dt.datetime.fromtimestamp(st.st_mtime, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")),
                "actor": str(meta.get("actor") or "anonymous"),
                "issue_count": meta.get("issue_count"),
                "comment_count": meta.get("comment_count"),
                "size_bytes": int(st.st_size),
                "path": str(db_file),
            }
        )
    items.sort(key=lambda x: (x["created_at"], x["backup_id"]), reverse=True)
    return {
        "ok": True,
        "backup_dir": str(bdir),
        "backups_dir": str(bdir),
        "total": len(items),
        "count": len(items),
        "total_bytes": sum(int(i["size_bytes"]) for i in items),
        "items": items,
        "backups": items,
    }


def prune_backups(store: Any, *, keep: int = DEFAULT_BACKUP_KEEP) -> dict[str, Any]:
    """Keep the newest `keep` backups and delete older snapshots."""
    if isinstance(keep, bool) or not isinstance(keep, int) or keep < 0:
        raise ValidationError("keep must be a non-negative integer.")
    listing = list_backups(store)
    items = listing["items"]
    removed: list[str] = []
    for old in items[keep:]:
        db_p = Path(old["path"])
        meta_p = db_p.with_suffix(".json")
        for p in (db_p, meta_p):
            try:
                if p.is_file():
                    p.unlink()
            except OSError:
                pass
        removed.append(str(old["backup_id"]))
    remaining = min(len(items), keep)
    return {
        "ok": True,
        "keep": keep,
        "kept": remaining,
        "remaining_count": remaining,
        "pruned": len(removed),
        "pruned_count": len(removed),
        "removed_ids": removed,
    }


def restore_backup(
    store: Any,
    backup_ref: str = "latest",
    *,
    actor: str | None = None,
) -> dict[str, Any]:
    """Restore `itrack.db` from a named backup ID or `latest` using SQLite online backup API.

    Automatically creates a `pre-restore` safety snapshot first so even a restore is reversible.
    """
    ref = (backup_ref or "latest").strip()
    listing = list_backups(store)
    items = listing["items"]
    if not items:
        raise NotFoundError("No local backups exist in this workspace.", code="no_backups")

    target: dict[str, Any] | None = None
    if ref.lower() == "latest":
        target = items[0]
    else:
        for it in items:
            if it["backup_id"] == ref or it["backup_id"].startswith(ref):
                target = it
                break
    if target is None:
        raise NotFoundError(f"Backup '{ref}' not found.", code="backup_not_found")

    src_path = Path(target["path"]).resolve()
    if not src_path.is_file():
        raise NotFoundError(f"Backup database file '{src_path}' is missing.", code="backup_not_found")

    # Verify target backup integrity in strict read-only mode BEFORE creating pre-restore snapshot
    src_uri = f"file:{src_path.as_posix()}?mode=ro"
    try:
        verify_conn = sqlite3.connect(src_uri, uri=True)
        try:
            chk = verify_conn.execute("PRAGMA integrity_check;").fetchone()
            if not chk or str(chk[0]).lower() != "ok":
                raise ValidationError(f"Backup '{target['backup_id']}' failed SQLite integrity_check.")
        finally:
            verify_conn.close()
    except sqlite3.DatabaseError as exc:
        raise ValidationError(
            f"Backup '{target['backup_id']}' is corrupted or not a valid SQLite database: {exc}"
        ) from exc

    # Safety snapshot before overwriting live DB (never prune the target backup we are about to restore!)
    safe_keep = max(DEFAULT_BACKUP_KEEP + 5, len(items) + 5)
    pre_snap = create_backup(store, reason="pre-restore", keep=safe_keep, actor=actor)

    if not src_path.is_file():
        raise NotFoundError(f"Backup database file '{src_path}' is missing.", code="backup_not_found")

    with store._lock:
        src_conn = sqlite3.connect(src_uri, uri=True)
        try:
            chk = src_conn.execute("PRAGMA integrity_check;").fetchone()
            if not chk or str(chk[0]).lower() != "ok":
                raise ValidationError(f"Backup '{target['backup_id']}' failed SQLite integrity_check.")
            src_conn.backup(store._conn)
        finally:
            src_conn.close()
        # Ensure schema/FTS migrations stay aligned on restored snapshot
        store._init_db()
        try:
            store._conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        except sqlite3.DatabaseError:
            pass
        restored_issues = int(store._conn.execute("SELECT COUNT(*) FROM issues;").fetchone()[0])

    return {
        "ok": True,
        "restored_backup_id": target["backup_id"],
        "restored_from": target["backup_id"],
        "pre_restore_backup_id": pre_snap["backup"]["backup_id"],
        "safety_backup": pre_snap["backup"],
        "restored_issue_count": restored_issues,
        "restored_at": utc_now_iso(),
    }
