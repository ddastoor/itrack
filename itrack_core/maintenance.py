"""Content-addressed asset deduplication, disk-budget GC (#2), and workspace health doctor (#13)."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

from itrack_core.git_tracker import scan_git_commits
from itrack_core.ledger import get_ledger_status, get_merge_driver_status, sync_ledger
from itrack_core.models import ValidationError, utc_now_iso
from itrack_core.onboarding import inspect_repo_onboarding, install_repo_onboarding
from itrack_core.storage import (
    DATA_DIR_GITIGNORE_FILENAME,
    IssueStore,
    ensure_data_dir_gitignore,
)

_INTERNAL_ASSET_REF_RE = re.compile(r'(?:^|["\'\s(=])/api/assets/([A-Za-z0-9._-]+)')
_SAFE_ASSET_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,180}$")


def _safe_asset_path(assets_dir: Path, name: str) -> Path | None:
    if not name or not _SAFE_ASSET_NAME_RE.match(name) or ".." in name or "/" in name or "\\" in name:
        return None
    base = assets_dir.resolve()
    cand = (base / name).resolve()
    if not cand.is_relative_to(base):
        return None
    return cand


def _collect_asset_references_cur(cur: Any) -> tuple[dict[str, set[int]], set[str]]:
    """Collect asset references using an existing cursor (safe inside active lock/tx)."""
    by_asset: dict[str, set[int]] = {}
    all_refs: set[str] = set()
    for r in cur.execute("SELECT number, description, description_images_json FROM issues;").fetchall():
        num = int(r["number"])
        for img in json.loads(r["description_images_json"] or "[]"):
            if img.get("asset_id"):
                aid = str(img["asset_id"])
                by_asset.setdefault(aid, set()).add(num)
                all_refs.add(aid)
        for m in _INTERNAL_ASSET_REF_RE.findall(str(r["description"] or "")):
            by_asset.setdefault(m, set()).add(num)
            all_refs.add(m)
    for r in cur.execute("SELECT issue_number, body, images_json FROM comments;").fetchall():
        num = int(r["issue_number"])
        for img in json.loads(r["images_json"] or "[]"):
            if img.get("asset_id"):
                aid = str(img["asset_id"])
                by_asset.setdefault(aid, set()).add(num)
                all_refs.add(aid)
        for m in _INTERNAL_ASSET_REF_RE.findall(str(r["body"] or "")):
            by_asset.setdefault(m, set()).add(num)
            all_refs.add(m)
    for r in cur.execute("SELECT issue_number, asset_id FROM issue_attachments;").fetchall():
        if r["asset_id"]:
            aid = str(r["asset_id"])
            by_asset.setdefault(aid, set()).add(int(r["issue_number"]))
            all_refs.add(aid)
    try:
        for r in cur.execute("SELECT body_template FROM issue_templates;").fetchall():
            for m in _INTERNAL_ASSET_REF_RE.findall(str(r["body_template"] or "")):
                all_refs.add(m)
    except Exception:
        pass
    return by_asset, all_refs


def _collect_asset_references(store: IssueStore) -> tuple[dict[str, set[int]], set[str]]:
    """Return `(asset_id -> set(issue_numbers), all_referenced_asset_ids)`."""
    with store._lock:
        return _collect_asset_references_cur(store._conn.cursor())


def inspect_gc_report(store: IssueStore, *, budget_mb: float | None = None) -> dict[str, Any]:
    """Inspect per-issue disk usage, SHA-256 duplicate assets, orphaned blobs, and disk budget status."""
    if budget_mb is not None and (isinstance(budget_mb, bool) or budget_mb <= 0):
        raise ValidationError("--budget-mb must be a positive number.")

    by_asset, referenced = _collect_asset_references(store)
    db_bytes = store.db_path.stat().st_size if store.db_path.is_file() else 0
    wal_path = store.data_dir / "itrack.db-wal"
    wal_bytes = wal_path.stat().st_size if wal_path.is_file() else 0
    disk_files = (
        {p.name: p.stat().st_size for p in store.assets_dir.iterdir() if p.is_file()}
        if store.assets_dir.is_dir()
        else {}
    )
    total_asset_bytes = sum(disk_files.values())

    with store._lock:
        cur = store._conn.cursor()
        asset_rows = cur.execute("SELECT asset_id, sha256, size_bytes, original_filename, created_at FROM assets ORDER BY created_at ASC, asset_id ASC;").fetchall()

    db_asset_ids = {str(r["asset_id"]) for r in asset_rows}
    # Group by (sha256, extension) to detect content-addressed duplicates
    by_sig: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in asset_rows:
        aid = str(r["asset_id"])
        ext = Path(aid).suffix.lower()
        sig = (str(r["sha256"]), ext)
        by_sig.setdefault(sig, []).append(
            {
                "asset_id": aid,
                "size_bytes": int(r["size_bytes"] or 0),
                "exists_on_disk": aid in disk_files,
            }
        )

    duplicate_groups: list[dict[str, Any]] = []
    reclaimable_dup_bytes = 0
    for (sha, ext), entries in by_sig.items():
        if len(entries) > 1:
            # Prefer a canonical copy that exists on disk AND is currently referenced (avoid picking missing or orphan copy)
            ranked = sorted(
                entries,
                key=lambda e: (
                    0 if e["exists_on_disk"] else 1,
                    0 if e["asset_id"] in referenced else 1,
                ),
            )
            canonical_entry = ranked[0]
            canonical = canonical_entry["asset_id"]
            dups = [e for e in ranked[1:]]
            saved = sum(int(e["size_bytes"]) for e in dups if e["exists_on_disk"])
            reclaimable_dup_bytes += saved
            duplicate_groups.append(
                {
                    "sha256": sha,
                    "extension": ext,
                    "canonical_asset_id": canonical,
                    "duplicate_asset_ids": [e["asset_id"] for e in dups],
                    "reclaimable_bytes": saved,
                }
            )

    orphan_disk_files = sorted(name for name in disk_files if name not in referenced)
    orphan_db_rows = sorted(aid for aid in db_asset_ids if aid not in referenced)
    orphan_bytes = sum(disk_files[name] for name in orphan_disk_files)

    broken_links = sorted(aid for aid in referenced if aid not in disk_files)

    # Per-issue byte breakdown
    bytes_by_issue: dict[int, int] = {}
    for aid, issue_nums in by_asset.items():
        sz = disk_files.get(aid, 0)
        for inum in issue_nums:
            bytes_by_issue[inum] = bytes_by_issue.get(inum, 0) + sz
    per_issue_usage = [
        {"issue_number": inum, "display_id": f"#{inum}", "asset_bytes": b}
        for inum, b in sorted(bytes_by_issue.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    total_bytes = db_bytes + wal_bytes + total_asset_bytes
    total_mb = round(total_bytes / (1024 * 1024), 3)
    budget_status: dict[str, Any] | None = None
    if budget_mb is not None:
        budget_bytes = int(budget_mb * 1024 * 1024)
        budget_status = {
            "budget_mb": float(budget_mb),
            "used_mb": total_mb,
            "within_budget": total_bytes <= budget_bytes,
            "over_by_bytes": max(0, total_bytes - budget_bytes),
        }

    return {
        "ok": True,
        "data_dir": str(store.data_dir),
        "db_bytes": db_bytes,
        "wal_bytes": wal_bytes,
        "asset_file_count": len(disk_files),
        "asset_bytes": total_asset_bytes,
        "total_bytes": total_bytes,
        "total_mb": total_mb,
        "duplicate_group_count": len(duplicate_groups),
        "duplicate_asset_count": sum(len(g["duplicate_asset_ids"]) for g in duplicate_groups),
        "reclaimable_duplicate_bytes": reclaimable_dup_bytes,
        "duplicate_groups": duplicate_groups,
        "orphan_disk_files": orphan_disk_files,
        "orphan_db_rows": orphan_db_rows,
        "orphan_bytes": orphan_bytes,
        "broken_asset_refs": broken_links,
        "per_issue_usage": per_issue_usage[:50],
        "budget": budget_status,
    }


def _rewrite_asset_id_in_store(store: IssueStore, old_id: str, new_id: str) -> None:
    """Rewrite all DB references from `old_id` to `new_id` inside an active transaction."""
    old_url = f"/api/assets/{old_id}"
    new_url = f"/api/assets/{new_id}"
    cur = store._conn.cursor()

    # Rewrite issues
    for r in cur.execute(
        "SELECT number, description, description_images_json FROM issues WHERE instr(description, ?) > 0 OR instr(description_images_json, ?) > 0;",
        (old_id, old_id),
    ).fetchall():
        new_desc = str(r["description"]).replace(old_url, new_url).replace(f'data-asset-id="{old_id}"', f'data-asset-id="{new_id}"')
        imgs = json.loads(r["description_images_json"] or "[]")
        for img in imgs:
            if img.get("asset_id") == old_id:
                img["asset_id"] = new_id
            if img.get("src") == old_url:
                img["src"] = new_url
        cur.execute(
            "UPDATE issues SET description = ?, description_images_json = ? WHERE number = ?;",
            (new_desc, json.dumps(imgs), int(r["number"])),
        )

    # Rewrite comments
    for r in cur.execute(
        "SELECT id, body, images_json FROM comments WHERE instr(body, ?) > 0 OR instr(images_json, ?) > 0;",
        (old_id, old_id),
    ).fetchall():
        new_body = str(r["body"]).replace(old_url, new_url).replace(f'data-asset-id="{old_id}"', f'data-asset-id="{new_id}"')
        imgs = json.loads(r["images_json"] or "[]")
        for img in imgs:
            if img.get("asset_id") == old_id:
                img["asset_id"] = new_id
            if img.get("src") == old_url:
                img["src"] = new_url
        cur.execute(
            "UPDATE comments SET body = ?, images_json = ? WHERE id = ?;",
            (new_body, json.dumps(imgs), int(r["id"])),
        )

    # Rewrite issue_templates
    try:
        for r in cur.execute(
            "SELECT id, body_template FROM issue_templates WHERE instr(body_template, ?) > 0;",
            (old_id,),
        ).fetchall():
            new_tpl = str(r["body_template"]).replace(old_url, new_url).replace(
                f'data-asset-id="{old_id}"', f'data-asset-id="{new_id}"'
            )
            cur.execute("UPDATE issue_templates SET body_template = ? WHERE id = ?;", (new_tpl, int(r["id"])))
    except Exception:
        pass

    # Rewrite issue_attachments
    cur.execute("UPDATE issue_attachments SET asset_id = ? WHERE asset_id = ?;", (new_id, old_id))
    cur.execute("DELETE FROM assets WHERE asset_id = ?;", (old_id,))


def run_workspace_gc(
    store: IssueStore,
    *,
    dedupe: bool = True,
    prune_orphans: bool = True,
    vacuum: bool = True,
    dry_run: bool = False,
    budget_mb: float | None = None,
    actor: str | None = None,
) -> dict[str, Any]:
    """Run content-addressed SHA-256 asset deduplication, orphan pruning, WAL checkpoint, and SQLite VACUUM."""
    before = inspect_gc_report(store, budget_mb=budget_mb)
    deduped_ids: list[str] = []
    pruned_files: list[str] = []
    vacuumed = False

    if not dry_run:
        from .backups import create_backup

        try:
            create_backup(store, reason="pre-gc", actor=actor)
        except Exception:
            pass
        paths_to_unlink: list[Path] = []
        with store._lock:
            cur = store._begin_immediate()
            try:
                # Recompute live references & asset inventory INSIDE the write transaction to prevent TOCTOU races
                _, live_refs = _collect_asset_references_cur(cur)
                disk_names = (
                    {p.name for p in store.assets_dir.iterdir() if p.is_file()}
                    if store.assets_dir.is_dir()
                    else set()
                )
                asset_rows = cur.execute(
                    "SELECT asset_id, sha256 FROM assets ORDER BY created_at ASC, asset_id ASC;"
                ).fetchall()

                if dedupe:
                    by_sig: dict[tuple[str, str], list[str]] = {}
                    for r in asset_rows:
                        aid = str(r["asset_id"])
                        by_sig.setdefault((str(r["sha256"]), Path(aid).suffix.lower()), []).append(aid)
                    for aids in by_sig.values():
                        if len(aids) > 1:
                            ranked = sorted(
                                aids,
                                key=lambda a: (0 if a in disk_names else 1, 0 if a in live_refs else 1),
                            )
                            canonical = ranked[0]
                            for dup_id in ranked[1:]:
                                _rewrite_asset_id_in_store(store, dup_id, canonical)
                                deduped_ids.append(dup_id)
                                safe_p = _safe_asset_path(store.assets_dir, dup_id)
                                if safe_p is not None:
                                    paths_to_unlink.append(safe_p)

                if prune_orphans:
                    # Recompute live references AFTER dedup rewrites so canonical targets are NEVER pruned!
                    _, post_dedup_refs = _collect_asset_references_cur(cur)
                    remaining_db_ids = [
                        str(r["asset_id"]) for r in cur.execute("SELECT asset_id FROM assets;").fetchall()
                    ]
                    for aid in remaining_db_ids:
                        if aid not in post_dedup_refs:
                            cur.execute("DELETE FROM assets WHERE asset_id = ?;", (aid,))
                    deduped_set = set(deduped_ids)
                    for fname in sorted(disk_names):
                        if fname not in post_dedup_refs and fname not in deduped_set:
                            safe_p = _safe_asset_path(store.assets_dir, fname)
                            if safe_p is not None:
                                pruned_files.append(fname)
                                paths_to_unlink.append(safe_p)

                store._record_workspace_event(
                    cur,
                    "gc_completed",
                    None,
                    actor or "itrack-gc",
                    f"GC completed: deduped={len(deduped_ids)}, pruned={len(pruned_files)}, vacuum={vacuum}",
                    {"deduped": len(deduped_ids), "pruned": len(pruned_files), "vacuum": bool(vacuum)},
                )
                cur.execute("COMMIT;")
            except Exception:
                cur.execute("ROLLBACK;")
                raise

        store._unlink_paths(paths_to_unlink)
        store.checkpoint()
        if vacuum:
            with store._lock:
                store._conn.execute("VACUUM;")
                store._conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                vacuumed = True

    after = inspect_gc_report(store, budget_mb=budget_mb)
    bytes_freed = max(0, int(before["total_bytes"]) - int(after["total_bytes"]))
    return {
        "ok": True,
        "dry_run": bool(dry_run),
        "deduped_count": len(deduped_ids) if not dry_run else int(before["duplicate_asset_count"]),
        "deduped_asset_ids": deduped_ids,
        "pruned_orphan_count": len(pruned_files) if not dry_run else len(before["orphan_disk_files"]),
        "pruned_orphan_files": pruned_files,
        "vacuumed": vacuumed,
        "bytes_freed": bytes_freed,
        "before": before,
        "after": after,
    }


def run_workspace_doctor(
    store: IssueStore,
    *,
    repo_path: str | Path | None = None,
    fix: bool = False,
    actor: str | None = None,
) -> dict[str, Any]:
    """Audit SQLite integrity, WAL hygiene, .gitignore, ledger, assets, stale claims, onboarding, and Git hooks."""
    repo_root = Path(repo_path).expanduser().resolve() if repo_path else Path.cwd().resolve()
    checks: list[dict[str, Any]] = []
    fixes_applied: list[str] = []

    def _add(name: str, status: str, message: str, detail: Any = None) -> None:
        checks.append({"name": name, "status": status, "message": message, "detail": detail})

    # 1. SQLite PRAGMA integrity_check
    with store._lock:
        ic_rows = [str(r[0]) for r in store._conn.execute("PRAGMA integrity_check;").fetchall()]
    if ic_rows == ["ok"]:
        _add("sqlite_integrity", "ok", "SQLite PRAGMA integrity_check passed.")
    else:
        _add("sqlite_integrity", "error", f"SQLite integrity check issues: {'; '.join(ic_rows)}", ic_rows)

    # Pre-pass mutations when fix=True so reaping stale claims runs BEFORE ledger sync and final WAL checkpoint
    if fix:
        pre_stale = store.list_stale_claims()
        if pre_stale:
            store.reap_stale_claims(actor=actor or "doctor")
            fixes_applied.append("Reaped expired stale claim leases")

    # 2. WAL sidecar hygiene (preliminary check; re-checkpointed after ledger sync if fix=True)
    wal_path = store.data_dir / "itrack.db-wal"
    wal_size = wal_path.stat().st_size if wal_path.is_file() else 0
    if wal_size > 0 and fix:
        store.checkpoint()
        wal_size = wal_path.stat().st_size if wal_path.is_file() else 0
        fixes_applied.append("Checkpointed SQLite WAL into itrack.db")

    # 3. itrack-issues/.gitignore
    gi_path = store.data_dir / DATA_DIR_GITIGNORE_FILENAME
    if not gi_path.is_file() and fix:
        ensure_data_dir_gitignore(store.data_dir)
        fixes_applied.append("Created Git-safe itrack-issues/.gitignore")

    # 4. JSONL Ledger freshness (runs AFTER stale-claim reap, followed by WAL checkpoint)
    ledger_st = get_ledger_status(store)
    if not ledger_st["in_sync"] and fix:
        sync_ledger(store, actor=actor or "doctor")
        store.checkpoint()
        ledger_st = get_ledger_status(store)
        fixes_applied.append("Synced itrack-issues/ledger.jsonl")

    # Re-read WAL size after all DB-mutating fixes
    wal_size = wal_path.stat().st_size if wal_path.is_file() else 0
    if wal_size == 0:
        _add("sqlite_wal", "ok", "No uncheckpointed WAL frames pending.")
    else:
        _add("sqlite_wal", "warn", f"Uncheckpointed WAL file ({wal_size} bytes); run `doctor --fix` before git commit.", {"wal_bytes": wal_size})

    if gi_path.is_file():
        _add("data_dir_gitignore", "ok", f"Git-safe {DATA_DIR_GITIGNORE_FILENAME} present.")
    else:
        _add("data_dir_gitignore", "warn", f"Missing {gi_path}; run `doctor --fix` or `--init`.")

    if ledger_st["in_sync"]:
        _add("jsonl_ledger", "ok", f"ledger.jsonl is in sync ({ledger_st['actual_records']} records).")
    else:
        _add("jsonl_ledger", "warn", "ledger.jsonl is missing or behind SQLite state; run `itrack.py ledger sync`.", ledger_st)

    # 5 & 6. Orphaned / Duplicate Assets & Broken Asset Links
    gc_rep = inspect_gc_report(store)
    if gc_rep["orphan_disk_files"] or gc_rep["duplicate_asset_count"]:
        _add(
            "asset_hygiene",
            "warn",
            f"Found {len(gc_rep['orphan_disk_files'])} orphan file(s) and {gc_rep['duplicate_asset_count']} duplicate asset(s); run `itrack.py gc`.",
            {"orphans": len(gc_rep["orphan_disk_files"]), "duplicates": gc_rep["duplicate_asset_count"]},
        )
    else:
        _add("asset_hygiene", "ok", f"All {gc_rep['asset_file_count']} asset(s) are deduplicated and referenced.")

    if gc_rep["broken_asset_refs"]:
        _add(
            "broken_asset_links",
            "error",
            f"Found {len(gc_rep['broken_asset_refs'])} broken internal /api/assets/ reference(s).",
            gc_rep["broken_asset_refs"],
        )
    else:
        _add("broken_asset_links", "ok", "Zero broken internal asset links.")

    # 7. Stale Claim Leases (already reaped above when fix=True)
    stale = store.list_stale_claims()
    if not stale:
        _add("claim_leases", "ok", "No expired stale claim leases.")
    else:
        _add("claim_leases", "warn", f"{len(stale)} issue(s) have expired claim leases; run `itrack.py reap-stale`.", [s["number"] for s in stale])

    # 8. Two-Mode Repo Onboarding Fences
    ob = inspect_repo_onboarding(repo_root, data_dir=store.data_dir)
    if ob.get("is_itrack_source_repo"):
        _add("repo_onboarding", "ok", "Upstream iTrack source repository detected (host onboarding fences skipped).")
    else:
        if not ob.get("all_up_to_date") and fix:
            install_repo_onboarding(repo_root, data_dir=store.data_dir)
            ob = inspect_repo_onboarding(repo_root, data_dir=store.data_dir)
            fixes_applied.append("Refreshed Continuation Mode onboarding fences")
        if ob.get("all_up_to_date"):
            _add("repo_onboarding", "ok", "All default Continuation Mode instruction files are installed and up to date.")
        else:
            missing_or_old = [f["file"] for f in ob.get("files") or [] if not f.get("up_to_date")]
            _add("repo_onboarding", "warn", f"Outdated or missing onboarding fences: {', '.join(missing_or_old)}.", missing_or_old)

    # 9. Git Merge Driver Status
    md = get_merge_driver_status(repo_root)
    if md.get("installed"):
        _add("git_merge_driver", "ok", "Zero-conflict iTrack Git merge driver is installed.")
    elif md.get("git_repo"):
        _add("git_merge_driver", "warn", "Git merge driver not installed; run `itrack.py merge-driver install` for conflict-free branch merges.")
    else:
        _add("git_merge_driver", "ok", "Not a Git repository; merge driver check skipped.")

    # 10. Unlinked Git Commits Referencing #N
    if md.get("git_repo"):
        try:
            scanned = scan_git_commits(repo_path=repo_root, limit=100)
            with store._lock:
                cur = store._conn.cursor()
                known_issues = {int(r["number"]) for r in cur.execute("SELECT number FROM issues;").fetchall()}
                linked_pairs = {(int(r["issue_number"]), str(r["sha"])) for r in cur.execute("SELECT issue_number, sha FROM issue_commits;").fetchall()}
            unlinked = [
                f"{c['short_sha']}->#{ref['issue_number']}"
                for c in scanned
                for ref in (c.get("refs") or [])
                if int(ref["issue_number"]) in known_issues and (int(ref["issue_number"]), str(c["sha"])) not in linked_pairs
            ]
            if not unlinked:
                _add("git_commit_links", "ok", "All recent git commits referencing #N are linked.")
            else:
                _add("git_commit_links", "warn", f"{len(unlinked)} unlinked git commit reference(s); run `itrack.py git-sync`.", unlinked[:10])
        except Exception:
            _add("git_commit_links", "ok", "Git commit scan skipped.")

    # 11. Secret / Credential Leak Audit (#1)
    from .secrets_guard import scan_workspace_for_secrets

    sec = scan_workspace_for_secrets(store)
    if sec["clean"]:
        _add("secrets_audit", "ok", f"No high-confidence secrets detected across {sec['scanned_entities']} scanned entity(s).")
    else:
        _add(
            "secrets_audit",
            "error",
            f"Detected {sec['finding_count']} potential secret/credential finding(s); run `itrack.py secrets scan` to inspect.",
            {"finding_count": sec["finding_count"], "sample": sec["findings"][:5]},
        )

    # 12. Local Rolling Backups (#3)
    from .backups import list_backups

    bks = list_backups(store)
    _add(
        "local_backups",
        "ok",
        f"{bks['total']} local SQLite backup(s) stored in gitignored .backups/ ({bks['total_bytes']} bytes).",
        {"total": bks["total"], "total_bytes": bks["total_bytes"]},
    )

    ok_count = sum(1 for c in checks if c["status"] == "ok")
    error_count = sum(1 for c in checks if c["status"] == "error")
    warn_count = sum(1 for c in checks if c["status"] == "warn")
    overall = "error" if error_count else ("warn" if warn_count else "healthy")
    health_lbl = "warning" if overall == "warn" else overall
    return {
        "ok": error_count == 0,
        "status": overall,
        "health": health_lbl,
        "summary": {"ok": ok_count, "warn": warn_count, "error": error_count},
        "checked_at": utc_now_iso(),
        "data_dir": str(store.data_dir),
        "repo_root": str(repo_root),
        "error_count": error_count,
        "warning_count": warn_count,
        "fixes_applied": fixes_applied,
        "checks": checks,
    }
