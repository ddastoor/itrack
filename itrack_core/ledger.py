"""Human-diffable deterministic JSONL ledger and zero-conflict 3-way Git merge driver (#1)."""

from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from typing import Any

from itrack_core.models import (
    ConflictError,
    VERSION,
    ValidationError,
    utc_now_iso,
)
from itrack_core.storage import (
    DEFAULT_REPO_ROOT,
    IssueStore,
)

LEDGER_FILENAME: str = "ledger.jsonl"
MERGE_DRIVER_NAME: str = "itrack-merge"
GITATTRIBUTES_BEGIN: str = "# BEGIN ITRACK MERGE DRIVER"
GITATTRIBUTES_END: str = "# END ITRACK MERGE DRIVER"
_ATTR_BLOCK_RE = re.compile(
    re.escape(GITATTRIBUTES_BEGIN) + r".*?" + re.escape(GITATTRIBUTES_END) + r"\n?",
    flags=re.DOTALL,
)

_SYNC_TABLES: tuple[tuple[str, str], ...] = (
    ("labels", "name"),
    ("issues", "number"),
    ("issue_labels", "issue_number, label_name"),
    ("issue_relationships", "source_number, relation_type, target_number"),
    ("comments", "id"),
    ("issue_checklists", "id"),
    ("issue_commits", "issue_number, sha"),
    ("issue_reviews", "id"),
    ("issue_verifications", "id"),
    ("issue_templates", "name"),
    ("saved_views", "name"),
    ("assets", "asset_id"),
    ("issue_attachments", "id"),
)


def _table_rows(conn: sqlite3.Connection, table: str, order_by: str) -> list[dict[str, Any]]:
    try:
        rows = conn.execute(f"SELECT * FROM {table} ORDER BY {order_by};").fetchall()
    except sqlite3.Error:
        return []
    return [dict(r) for r in rows]


def _serialize_db_to_ledger_lines(conn: sqlite3.Connection) -> list[str]:
    lines: list[str] = []
    header = {
        "schema": "itrack-ledger-v1",
        "version": VERSION,
        "entity": "meta",
        "key": "counters",
        "data": _table_rows(conn, "counters", "name"),
    }
    lines.append(json.dumps(header, sort_keys=True, ensure_ascii=False))
    for table, order_by in _SYNC_TABLES:
        for row in _table_rows(conn, table, order_by):
            key_cols = [c.strip() for c in order_by.split(",")]
            key_str = "|".join(str(row.get(c, "")) for c in key_cols)
            rec = {
                "entity": table,
                "key": key_str,
                "data": row,
            }
            lines.append(json.dumps(rec, sort_keys=True, ensure_ascii=False))
    return lines


def sync_ledger(store: IssueStore, *, actor: str | None = None) -> dict[str, Any]:
    """Write a deterministic, human-diffable JSONL snapshot of SQLite state to `itrack-issues/ledger.jsonl`."""
    ledger_path = store.data_dir / LEDGER_FILENAME
    with store._lock:
        store.checkpoint()
        lines = _serialize_db_to_ledger_lines(store._conn)
        content = "\n".join(lines) + "\n"
        tmp_path = store.data_dir / f".{LEDGER_FILENAME}.tmp"
        tmp_path.write_text(content, encoding="utf-8")
        tmp_path.replace(ledger_path)
        cur = store._begin_immediate()
        try:
            store._record_workspace_event(
                cur,
                "ledger_synced",
                None,
                actor or "itrack",
                f"Synced {len(lines)} ledger record(s) to {LEDGER_FILENAME}",
                {"records": len(lines)},
            )
            cur.execute("COMMIT;")
        except Exception:
            cur.execute("ROLLBACK;")
            raise
        store.checkpoint()
    return {
        "ok": True,
        "ledger_path": str(ledger_path),
        "records": len(lines),
        "size_bytes": ledger_path.stat().st_size,
        "synced_at": utc_now_iso(),
    }


def get_ledger_status(store: IssueStore) -> dict[str, Any]:
    """Inspect whether `itrack-issues/ledger.jsonl` exists and matches current SQLite state."""
    ledger_path = store.data_dir / LEDGER_FILENAME
    exists = ledger_path.is_file()
    with store._lock:
        expected_lines = _serialize_db_to_ledger_lines(store._conn)
    expected_text = "\n".join(expected_lines) + "\n"
    actual_text = ledger_path.read_text(encoding="utf-8") if exists else ""
    in_sync = bool(exists and actual_text == expected_text)
    actual_records = len([ln for ln in actual_text.splitlines() if ln.strip()]) if exists else 0
    return {
        "ok": True,
        "ledger_path": str(ledger_path),
        "exists": exists,
        "in_sync": in_sync,
        "expected_records": len(expected_lines),
        "actual_records": actual_records,
        "size_bytes": ledger_path.stat().st_size if exists else 0,
    }


def _parse_ledger_records(text: str) -> dict[str, dict[str, dict[str, Any]]]:
    """Parse JSONL ledger lines into `{entity: {key: data_dict}}`."""
    parsed: dict[str, dict[str, dict[str, Any]]] = {}
    for line in (text or "").splitlines():
        cleaned = line.strip()
        if not cleaned:
            continue
        obj = json.loads(cleaned)
        entity = str(obj.get("entity") or "")
        key = str(obj.get("key") or "")
        data = obj.get("data")
        if entity == "meta" and key == "counters" and isinstance(data, list):
            for c_row in data:
                if isinstance(c_row, dict) and c_row.get("name"):
                    parsed.setdefault("__counters__", {})[str(c_row["name"])] = c_row
        elif entity and isinstance(data, dict):
            parsed.setdefault(entity, {})[key] = data
    return parsed


def _apply_records_to_store(store: IssueStore, entities: dict[str, dict[str, dict[str, Any]]]) -> dict[str, int]:
    """Replay parsed ledger entity maps cleanly into SQLite and rebuild FTS5 without losing activity_log."""
    counts: dict[str, int] = {}
    with store._lock:
        # IMPORTANT: In SQLite, PRAGMA foreign_keys MUST be toggled OUTSIDE an active transaction!
        store._conn.execute("PRAGMA foreign_keys=OFF;")
        try:
            cur = store._begin_immediate()
            try:
                for table, _ in reversed(_SYNC_TABLES):
                    cur.execute(f"DELETE FROM {table};")
                cur.execute("DELETE FROM issues_fts;")

                valid_issues = {int(r["number"]) for r in (entities.get("issues") or {}).values() if r.get("number") is not None}
                valid_labels = {str(r["name"]) for r in (entities.get("labels") or {}).values() if r.get("name") is not None}
                valid_assets = {str(r["asset_id"]) for r in (entities.get("assets") or {}).values() if r.get("asset_id") is not None}
                valid_comments = {int(r["id"]) for r in (entities.get("comments") or {}).values() if r.get("id") is not None}

                for table, _ in _SYNC_TABLES:
                    table_cols = {r["name"] for r in cur.execute(f"PRAGMA table_info({table});").fetchall()}
                    rows_map = entities.get(table) or {}
                    inserted = 0
                    for _, raw_row in sorted(rows_map.items()):
                        row_data = dict(raw_row)
                        # Guard referential integrity on cross-branch deletes before insert
                        if table == "issue_labels":
                            if int(row_data.get("issue_number", -1)) not in valid_issues or str(row_data.get("label_name", "")) not in valid_labels:
                                continue
                        elif table == "issue_relationships":
                            if int(row_data.get("source_number", -1)) not in valid_issues or int(row_data.get("target_number", -1)) not in valid_issues:
                                continue
                        elif table in ("comments", "issue_checklists", "issue_commits", "issue_reviews", "issue_verifications"):
                            if int(row_data.get("issue_number", -1)) not in valid_issues:
                                continue
                        elif table == "issue_attachments":
                            if int(row_data.get("issue_number", -1)) not in valid_issues or str(row_data.get("asset_id", "")) not in valid_assets:
                                continue
                            if row_data.get("comment_id") is not None and int(row_data["comment_id"]) not in valid_comments:
                                row_data["comment_id"] = None
                        elif table == "issues":
                            if row_data.get("parent_number") is not None and int(row_data["parent_number"]) not in valid_issues:
                                row_data["parent_number"] = None
                            if row_data.get("cloned_from") is not None and int(row_data["cloned_from"]) not in valid_issues:
                                row_data["cloned_from"] = None

                        cols = [k for k in row_data if k in table_cols]
                        if not cols:
                            continue
                        ph = ", ".join("?" for _ in cols)
                        col_sql = ", ".join(cols)
                        cur.execute(
                            f"INSERT OR REPLACE INTO {table} ({col_sql}) VALUES ({ph});",
                            [row_data[c] for c in cols],
                        )
                        inserted += 1
                    counts[table] = inserted

                max_issue_row = cur.execute("SELECT COALESCE(MAX(number), 0) AS mx FROM issues;").fetchone()
                max_issue = int(max_issue_row["mx"]) if max_issue_row else 0
                saved_counter = int(((entities.get("__counters__") or {}).get("issue_number") or {}).get("value") or 0)
                cur.execute(
                    "INSERT OR REPLACE INTO counters (name, value) VALUES ('issue_number', ?);",
                    (max(max_issue, saved_counter),),
                )
                for r in cur.execute("SELECT number FROM issues ORDER BY number ASC;").fetchall():
                    store._sync_fts(cur, int(r["number"]))
                cur.execute("COMMIT;")
            except Exception:
                cur.execute("ROLLBACK;")
                raise
        finally:
            store._conn.execute("PRAGMA foreign_keys=ON;")
        store.checkpoint()
    return counts


def rebuild_from_ledger(store: IssueStore) -> dict[str, Any]:
    """Rebuild SQLite tables deterministically from `itrack-issues/ledger.jsonl`."""
    ledger_path = store.data_dir / LEDGER_FILENAME
    if not ledger_path.is_file():
        raise ValidationError(f"Ledger file not found at '{ledger_path}'. Run `itrack.py ledger sync` first.")
    from .backups import create_backup

    try:
        create_backup(store, reason="pre-ledger-rebuild", actor="itrack-ledger")
    except Exception:
        pass
    entities = _parse_ledger_records(ledger_path.read_text(encoding="utf-8"))
    counts = _apply_records_to_store(store, entities)
    return {"ok": True, "ledger_path": str(ledger_path), "rebuilt_counts": counts}


def _merge_entity_maps(
    base_map: dict[str, dict[str, dict[str, Any]]],
    ours_map: dict[str, dict[str, dict[str, Any]]],
    theirs_map: dict[str, dict[str, dict[str, Any]]],
) -> tuple[dict[str, dict[str, dict[str, Any]]], dict[str, int]]:
    """Deterministic 3-way merge across all iTrack entity tables.

    Handles concurrent additions (renumbering colliding new issue numbers from `theirs`
    and rewriting their child references), independent updates (picking the newer
    `updated_at` timestamp when both sides modified the same key), and clean deletions.
    """
    merged: dict[str, dict[str, dict[str, Any]]] = {}
    stats = {"merged_issues": 0, "renumbered_conflicts": 0, "merged_comments": 0}

    # Step 1: Detect colliding NEW issue numbers created independently on both branches
    # Also enforce singleton `repo` invariant when both branches independently created a `repo` issue.
    base_issues = base_map.get("issues") or {}
    ours_issues = ours_map.get("issues") or {}
    theirs_issues = theirs_map.get("issues") or {}
    ours_repo_num = next(
        (int(r["number"]) for r in ours_issues.values() if str(r.get("issue_type") or "") == "repo"),
        None,
    )
    max_num = max(
        [int(k) for k in (*base_issues.keys(), *ours_issues.keys(), *theirs_issues.keys()) if k.isdigit()] or [0]
    )
    renumber_map: dict[int, int] = {}
    repo_merge_from: int | None = None
    for k, t_row in sorted(theirs_issues.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else 0):
        t_num = int(k) if k.isdigit() else 0
        if str(t_row.get("issue_type") or "") == "repo" and ours_repo_num is not None and k not in base_issues:
            # Collapse theirs's independent singleton repo issue into ours's repo issue number
            renumber_map[t_num] = ours_repo_num
            repo_merge_from = t_num
            continue
        if k not in base_issues and k in ours_issues:
            o_row = ours_issues[k]
            if o_row.get("summary") != t_row.get("summary") or o_row.get("created_at") != t_row.get("created_at"):
                max_num += 1
                renumber_map[t_num] = max_num
                stats["renumbered_conflicts"] += 1

    # Rewrite `theirs_map` issue references if any issue numbers collided (including non-colliding children!)
    if renumber_map:
        rewritten_theirs: dict[str, dict[str, dict[str, Any]]] = {}
        for entity, emap in theirs_map.items():
            new_emap: dict[str, dict[str, Any]] = {}
            for key, raw_row in emap.items():
                row = dict(raw_row)
                if entity == "issues":
                    orig_num = int(row["number"])
                    if repo_merge_from is not None and orig_num == repo_merge_from:
                        # Drop duplicate repo row; its comments/checklists/etc. are re-homed below to ours_repo_num
                        continue
                    if orig_num in renumber_map:
                        row["number"] = renumber_map[orig_num]
                    if row.get("parent_number") is not None and int(row["parent_number"]) in renumber_map:
                        row["parent_number"] = renumber_map[int(row["parent_number"])]
                    if row.get("cloned_from") is not None and int(row["cloned_from"]) in renumber_map:
                        row["cloned_from"] = renumber_map[int(row["cloned_from"])]
                    key = str(row["number"])
                elif "issue_number" in row and int(row["issue_number"]) in renumber_map:
                    row["issue_number"] = renumber_map[int(row["issue_number"])]
                    if entity == "issue_labels":
                        key = f"{row['issue_number']}|{row['label_name']}"
                    elif entity == "issue_commits":
                        key = f"{row['issue_number']}|{row['sha']}"
                elif entity == "issue_relationships":
                    if int(row["source_number"]) in renumber_map:
                        row["source_number"] = renumber_map[int(row["source_number"])]
                    if int(row["target_number"]) in renumber_map:
                        row["target_number"] = renumber_map[int(row["target_number"])]
                    key = f"{row['source_number']}|{row['relation_type']}|{row['target_number']}"
                new_emap[key] = row
            rewritten_theirs[entity] = new_emap
        theirs_map = rewritten_theirs

    # Step 2: Offset colliding auto-increment IDs for append-only child tables (`comments`, `issue_checklists`, etc.)
    comment_id_remap: dict[int, int] = {}
    for child_tbl in ("comments", "issue_checklists", "issue_reviews", "issue_verifications", "issue_attachments"):
        b_tbl = base_map.get(child_tbl) or {}
        o_tbl = ours_map.get(child_tbl) or {}
        t_tbl = theirs_map.get(child_tbl) or {}
        max_id = max([int(k) for k in (*b_tbl.keys(), *o_tbl.keys(), *t_tbl.keys()) if k.isdigit()] or [0])
        re_t: dict[str, dict[str, Any]] = {}
        for k, raw_row in sorted(t_tbl.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else 0):
            row = dict(raw_row)
            if child_tbl == "issue_attachments" and row.get("comment_id") is not None:
                orig_cid = int(row["comment_id"])
                if orig_cid in comment_id_remap:
                    row["comment_id"] = comment_id_remap[orig_cid]
            if k not in b_tbl and k in o_tbl and row != o_tbl[k]:
                orig_id = int(row["id"]) if str(row.get("id", "")).isdigit() else int(k)
                max_id += 1
                row["id"] = max_id
                if child_tbl == "comments":
                    comment_id_remap[orig_id] = max_id
                re_t[str(max_id)] = row
            else:
                re_t[k] = row
        theirs_map[child_tbl] = re_t

    # Step 3: 3-way merge each table by key
    for table, _ in _SYNC_TABLES:
        b_tbl = base_map.get(table) or {}
        o_tbl = ours_map.get(table) or {}
        t_tbl = theirs_map.get(table) or {}
        all_keys = sorted(set(b_tbl) | set(o_tbl) | set(t_tbl))
        out_tbl: dict[str, dict[str, Any]] = {}
        for k in all_keys:
            in_b, in_o, in_t = k in b_tbl, k in o_tbl, k in t_tbl
            if in_o and in_t:
                if o_tbl[k] == t_tbl[k]:
                    out_tbl[k] = o_tbl[k]
                elif in_b and o_tbl[k] == b_tbl[k]:
                    out_tbl[k] = t_tbl[k]
                elif in_b and t_tbl[k] == b_tbl[k]:
                    out_tbl[k] = o_tbl[k]
                else:
                    # Both modified: prefer newer updated_at / created_at deterministically
                    o_ts = str(o_tbl[k].get("updated_at") or o_tbl[k].get("created_at") or "")
                    t_ts = str(t_tbl[k].get("updated_at") or t_tbl[k].get("created_at") or "")
                    out_tbl[k] = t_tbl[k] if t_ts > o_ts else o_tbl[k]
            elif in_o and not in_t:
                # Deleted in theirs unless modified in ours
                if not in_b or o_tbl[k] != b_tbl[k]:
                    out_tbl[k] = o_tbl[k]
            elif in_t and not in_o and (not in_b or t_tbl[k] != b_tbl[k]):
                out_tbl[k] = t_tbl[k]
        merged[table] = out_tbl

    # Step 4: Reassign colliding surrogate `id` PKs on natural-key tables so INSERT OR REPLACE never clobbers rows
    for nat_tbl in ("saved_views", "issue_templates", "issue_relationships", "issue_commits"):
        tbl_map = merged.get(nat_tbl) or {}
        used_ids: set[int] = set()
        max_pk = max([int(r["id"]) for r in tbl_map.values() if r.get("id") is not None] or [0])
        for k in sorted(tbl_map.keys()):
            row = dict(tbl_map[k])
            rid = row.get("id")
            if rid is not None:
                rid_int = int(rid)
                if rid_int in used_ids:
                    max_pk += 1
                    row["id"] = max_pk
                    used_ids.add(max_pk)
                else:
                    used_ids.add(rid_int)
            tbl_map[k] = row

    # Preserve highest issue_number counter across branches
    max_ctr = max(
        [
            int(((m.get("__counters__") or {}).get("issue_number") or {}).get("value") or 0)
            for m in (base_map, ours_map, theirs_map)
        ]
        + [int(r["number"]) for r in (merged.get("issues") or {}).values() if r.get("number") is not None]
        + [0]
    )
    merged["__counters__"] = {"issue_number": {"name": "issue_number", "value": max_ctr}}

    stats["merged_issues"] = len(merged.get("issues") or {})
    stats["merged_comments"] = len(merged.get("comments") or {})
    return merged, stats


def _load_db_as_entity_map(db_path: Path) -> dict[str, dict[str, dict[str, Any]]]:
    if not db_path.is_file() or db_path.stat().st_size == 0:
        return {}
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        lines = _serialize_db_to_ledger_lines(conn)
        return _parse_ledger_records("\n".join(lines))
    finally:
        conn.close()


def run_three_way_merge(base_path: str | Path, ours_path: str | Path, theirs_path: str | Path) -> dict[str, Any]:
    """Execute zero-conflict 3-way merge for either `ledger.jsonl` or `itrack.db`, writing result to `ours_path`."""
    b_p = Path(base_path)
    o_p = Path(ours_path)
    t_p = Path(theirs_path)

    is_sqlite = False
    for cand in (o_p, t_p, b_p):
        if cand.is_file() and cand.stat().st_size >= 16:
            head = cand.read_bytes()[:16]
            if head.startswith(b"SQLite format 3"):
                is_sqlite = True
                break

    if is_sqlite:
        # Preserve `ours`'s workspace_id metadata so `.itrack-marker.json` stays aligned
        ours_meta_rows: list[tuple[str, str]] = []
        if o_p.is_file() and o_p.stat().st_size >= 16:
            try:
                oc = sqlite3.connect(str(o_p))
                try:
                    ours_meta_rows = [
                        (str(r[0]), str(r[1]))
                        for r in oc.execute("SELECT key, value FROM itrack_meta;").fetchall()
                    ]
                finally:
                    oc.close()
            except sqlite3.Error:
                ours_meta_rows = []
        base_map = _load_db_as_entity_map(b_p)
        ours_map = _load_db_as_entity_map(o_p)
        theirs_map = _load_db_as_entity_map(t_p)
        merged, stats = _merge_entity_maps(base_map, ours_map, theirs_map)
        with tempfile.TemporaryDirectory(prefix="itrack_merge_") as tmp_str:
            tmp_data = Path(tmp_str) / "itrack-issues"
            tmp_store = IssueStore(tmp_data)
            try:
                _apply_records_to_store(tmp_store, merged)
                if ours_meta_rows:
                    with tmp_store._lock:
                        cur = tmp_store._begin_immediate()
                        try:
                            for mk, mv in ours_meta_rows:
                                cur.execute(
                                    "INSERT OR REPLACE INTO itrack_meta (key, value) VALUES (?, ?);",
                                    (mk, mv),
                                )
                            cur.execute("COMMIT;")
                        except Exception:
                            cur.execute("ROLLBACK;")
                            raise
                sync_ledger(tmp_store, actor="merge-driver")
            finally:
                tmp_store.close()
            shutil.copy2(tmp_data / "itrack.db", o_p)
            # Remove any stale WAL/SHM sidecars beside target SQLite path so SQLite never replays old WAL frames
            for suffix in ("-wal", "-shm", "-journal"):
                Path(f"{o_p}{suffix}").unlink(missing_ok=True)
        return {"ok": True, "mode": "sqlite", "output_path": str(o_p), **stats}

    # JSONL ledger merge
    base_map = _parse_ledger_records(b_p.read_text(encoding="utf-8")) if b_p.is_file() else {}
    ours_map = _parse_ledger_records(o_p.read_text(encoding="utf-8")) if o_p.is_file() else {}
    theirs_map = _parse_ledger_records(t_p.read_text(encoding="utf-8")) if t_p.is_file() else {}
    merged, stats = _merge_entity_maps(base_map, ours_map, theirs_map)

    with tempfile.TemporaryDirectory(prefix="itrack_merge_jsonl_") as tmp_str:
        tmp_data = Path(tmp_str) / "itrack-issues"
        tmp_store = IssueStore(tmp_data)
        try:
            _apply_records_to_store(tmp_store, merged)
            lines = _serialize_db_to_ledger_lines(tmp_store._conn)
        finally:
            tmp_store.close()
    o_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"ok": True, "mode": "jsonl", "output_path": str(o_p), "records": len(lines), **stats}


def _resolve_repo(repo_path: str | Path | None) -> Path:
    base = Path(repo_path).expanduser().resolve() if repo_path else Path.cwd().resolve()
    if not base.is_dir():
        raise ValidationError(f"Repository path '{base}' is not a directory.")
    return base


def get_merge_driver_status(repo_path: str | Path | None = None) -> dict[str, Any]:
    """Inspect whether the iTrack Git merge driver is configured in `.gitattributes` & `.git/config`."""
    repo_root = _resolve_repo(repo_path)
    attr_path = repo_root / ".gitattributes"
    attr_text = attr_path.read_text(encoding="utf-8") if attr_path.is_file() else ""
    has_attr = bool(_ATTR_BLOCK_RE.search(attr_text))
    driver_cmd = ""
    is_git = (repo_root / ".git").exists()
    if is_git:
        proc = subprocess.run(
            ["git", "config", "--local", "--get", f"merge.{MERGE_DRIVER_NAME}.driver"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            driver_cmd = proc.stdout.strip()
    return {
        "ok": True,
        "repo_root": str(repo_root),
        "git_repo": is_git,
        "gitattributes_path": str(attr_path),
        "gitattributes_configured": has_attr,
        "git_config_configured": bool(driver_cmd),
        "driver_command": driver_cmd,
        "installed": bool(has_attr and driver_cmd),
    }


def install_merge_driver(
    repo_path: str | Path | None = None,
    *,
    itrack_script: str | Path | None = None,
) -> dict[str, Any]:
    """Configure `.gitattributes` and `.git/config` for zero-conflict iTrack SQLite & JSONL merges."""
    repo_root = _resolve_repo(repo_path)
    if not (repo_root / ".git").exists():
        raise ConflictError(f"Directory '{repo_root}' is not a Git repository (missing .git).", code="not_a_git_repo")
    script = Path(itrack_script).resolve() if itrack_script else (repo_root / "itrack" / "itrack.py")
    if not script.is_file():
        fallback = DEFAULT_REPO_ROOT / "itrack.py"
        script = fallback if fallback.is_file() else script
    py_exe = sys.executable or "python3"
    driver_cmd = f'"{py_exe}" -B "{script}" merge-driver run %O %A %B'

    subprocess.run(
        ["git", "config", "--local", f"merge.{MERGE_DRIVER_NAME}.name", "iTrack zero-conflict SQLite/JSONL merge driver"],
        cwd=str(repo_root),
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "--local", f"merge.{MERGE_DRIVER_NAME}.driver", driver_cmd],
        cwd=str(repo_root),
        check=True,
        capture_output=True,
    )

    attr_path = repo_root / ".gitattributes"
    block = (
        f"{GITATTRIBUTES_BEGIN}\n"
        f"itrack-issues/itrack.db merge={MERGE_DRIVER_NAME}\n"
        f"itrack-issues/ledger.jsonl merge={MERGE_DRIVER_NAME}\n"
        f"{GITATTRIBUTES_END}\n"
    )
    existing = attr_path.read_text(encoding="utf-8") if attr_path.is_file() else ""
    if _ATTR_BLOCK_RE.search(existing):
        updated = _ATTR_BLOCK_RE.sub(block, existing)
    else:
        sep = "\n" if existing and not existing.endswith("\n") else ""
        updated = f"{existing}{sep}{block}"
    attr_path.write_text(updated, encoding="utf-8")
    return get_merge_driver_status(repo_root)


def remove_merge_driver(repo_path: str | Path | None = None) -> dict[str, Any]:
    """Remove the fenced iTrack merge driver configuration from `.gitattributes` and `.git/config`."""
    repo_root = _resolve_repo(repo_path)
    attr_path = repo_root / ".gitattributes"
    if attr_path.is_file():
        existing = attr_path.read_text(encoding="utf-8")
        cleaned = _ATTR_BLOCK_RE.sub("", existing)
        attr_path.write_text(cleaned, encoding="utf-8")
    if (repo_root / ".git").exists():
        subprocess.run(
            ["git", "config", "--local", "--remove-section", f"merge.{MERGE_DRIVER_NAME}"],
            cwd=str(repo_root),
            capture_output=True,
            check=False,
        )
    return get_merge_driver_status(repo_root)
