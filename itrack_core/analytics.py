"""Workspace pulse, cycle-time, milestone burnup, and actor throughput analytics."""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
from typing import TYPE_CHECKING, Any

from itrack_core.models import (
    DONE_STATUSES,
    SINGLETON_REPO_TYPE,
    TERMINAL_STATUSES,
    VALID_ISSUE_TYPES,
    VALID_PRIORITIES,
    VALID_STATUSES,
    validate_optional_text,
)

if TYPE_CHECKING:
    from itrack_core.storage import IssueStore

_AGENT_HINTS: tuple[str, ...] = (
    "agent",
    "antigravity",
    "bot",
    "claude",
    "gpt",
    "gemini",
    "codex",
    "copilot",
    "cursor",
    "windsurf",
    "aider",
    "cline",
    "roo",
    "jules",
    "opencode",
    "qwen",
    "deepseek",
    "llm",
    "ai-",
    "-ai",
    "mcp",
    "autogpt",
    "devin",
)


def classify_actor_kind(actor: str | None) -> str:
    """Classify an actor string as 'agent' or 'human'."""
    cleaned = (actor or "").strip().lower()
    if not cleaned:
        return "human"
    if any(hint in cleaned for hint in _AGENT_HINTS):
        return "agent"
    return "human"


def _parse_utc(ts: str | None) -> dt.datetime | None:
    if not ts or not isinstance(ts, str):
        return None
    cleaned = ts.strip()
    if not cleaned:
        return None
    try:
        iso_s = cleaned[:-1] + "+00:00" if cleaned.endswith("Z") else cleaned
        parsed = dt.datetime.fromisoformat(iso_s)
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc)
    except (ValueError, OverflowError):
        return None


def _is_issue_unblocked_sql(alias: str = "i") -> str:
    return (
        f"NOT EXISTS ("
        f"SELECT 1 FROM issue_relationships r "
        f"JOIN issues b ON b.number = (CASE WHEN r.relation_type = 'blocked_by' THEN r.target_number ELSE r.source_number END) "
        f"WHERE ((r.source_number = {alias}.number AND r.relation_type = 'blocked_by') "
        f"OR (r.target_number = {alias}.number AND r.relation_type = 'blocks')) "
        "AND b.status NOT IN ('resolved', 'closed', 'canceled'))"
    )


def compute_milestone_rollups(
    conn: sqlite3.Connection,
    *,
    include_archived: bool = False,
) -> list[dict[str, Any]]:
    """Compute per-milestone issue counts, ready counts, checklist totals, and completion percentages."""
    cur = conn.cursor()
    archived_sql = "" if include_archived else "AND i.archived = 0"
    rows = cur.execute(
        f"""
        SELECT i.number, i.milestone, i.status, i.archived,
               CASE WHEN i.archived = 0 AND i.status = 'open' AND {_is_issue_unblocked_sql('i')} THEN 1 ELSE 0 END AS is_ready
        FROM issues i
        WHERE i.milestone IS NOT NULL AND TRIM(i.milestone) != '' {archived_sql}
        ORDER BY LOWER(i.milestone) ASC, i.number ASC;
        """
    ).fetchall()

    cl_rows = cur.execute(
        """
        SELECT c.issue_number,
               COUNT(*) AS total,
               SUM(CASE WHEN c.completed = 1 THEN 1 ELSE 0 END) AS done
        FROM issue_checklists c
        GROUP BY c.issue_number;
        """
    ).fetchall()
    cl_by_issue = {int(r["issue_number"]): (int(r["total"]), int(r["done"] or 0)) for r in cl_rows}

    buckets: dict[str, dict[str, Any]] = {}
    for r in rows:
        ms = str(r["milestone"]).strip()
        if ms not in buckets:
            buckets[ms] = {
                "milestone": ms,
                "total": 0,
                **{st: 0 for st in VALID_STATUSES},
                "ready": 0,
                "checklist_total": 0,
                "checklist_done": 0,
            }
        b = buckets[ms]
        b["total"] += 1
        st = r["status"]
        if st in b:
            b[st] += 1
        if r["is_ready"]:
            b["ready"] += 1
        c_tot, c_done = cl_by_issue.get(int(r["number"]), (0, 0))
        b["checklist_total"] += c_tot
        b["checklist_done"] += c_done

    out: list[dict[str, Any]] = []
    for ms in sorted(buckets.keys(), key=lambda s: (s.lower(), s)):
        b = buckets[ms]
        completed_issues = sum(b[st] for st in DONE_STATUSES)
        pct = round((completed_issues / b["total"]) * 100.0, 1) if b["total"] else 0.0
        cl_pct = round((b["checklist_done"] / b["checklist_total"]) * 100.0, 1) if b["checklist_total"] else 0.0
        out.append(
            {
                **b,
                "completed_issues": completed_issues,
                "completion_pct": pct,
                "checklist_completion_pct": cl_pct,
            }
        )
    return out


def compute_workspace_stats(
    store: IssueStore,
    *,
    milestone: str | None = None,
    include_archived: bool = False,
) -> dict[str, Any]:
    """Compute workspace pulse, lead/cycle/blocked timing, checklist burnup, milestones, and actor throughput."""
    clean_milestone = validate_optional_text(milestone)
    with store._lock:
        cur = store._conn.cursor()

        where_parts: list[str] = []
        params: list[Any] = []
        if not include_archived:
            where_parts.append("i.archived = 0")
        if clean_milestone is not None:
            where_parts.append("i.milestone = ?")
            params.append(clean_milestone)
        where_sql = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""

        issue_rows = cur.execute(
            f"""
            SELECT i.*,
                   CASE WHEN i.archived = 0 AND i.status = 'open' AND i.issue_type != '{SINGLETON_REPO_TYPE}' AND {_is_issue_unblocked_sql('i')} THEN 1 ELSE 0 END AS is_ready
            FROM issues i
            {where_sql}
            ORDER BY i.number ASC;
            """,
            params,
        ).fetchall()

        archived_count = int(
            cur.execute("SELECT COUNT(*) AS cnt FROM issues WHERE archived = 1;").fetchone()["cnt"]
        )

        status_counts = {s: 0 for s in VALID_STATUSES}
        priority_counts = {p: 0 for p in VALID_PRIORITIES}
        type_counts = {t: 0 for t in VALID_ISSUE_TYPES}
        ready_count = 0
        blocked_count = 0
        issue_numbers: list[int] = []
        issue_map: dict[int, sqlite3.Row] = {}
        lead_hours: list[float] = []

        repo_issue_number: int | None = None
        for r in issue_rows:
            num = int(r["number"])
            if r["issue_type"] == SINGLETON_REPO_TYPE:
                repo_issue_number = num
                continue
            issue_numbers.append(num)
            issue_map[num] = r
            st = r["status"]
            pr = r["priority"]
            tp = r["issue_type"]
            if st in status_counts:
                status_counts[st] += 1
            if pr in priority_counts:
                priority_counts[pr] += 1
            if tp in type_counts:
                type_counts[tp] += 1
            if r["is_ready"]:
                ready_count += 1
            if st == "blocked":
                blocked_count += 1

            c_dt = _parse_utc(r["created_at"])
            cl_dt = _parse_utc(r["closed_at"])
            if c_dt is not None and cl_dt is not None and cl_dt >= c_dt:
                lead_hours.append((cl_dt - c_dt).total_seconds() / 3600.0)

        # Label counts across matched issues
        label_counts: dict[str, int] = {}
        if issue_numbers:
            ph = ", ".join("?" for _ in issue_numbers)
            lbl_rows = cur.execute(
                f"""
                SELECT il.label_name, COUNT(*) AS cnt
                FROM issue_labels il
                WHERE il.issue_number IN ({ph})
                GROUP BY il.label_name
                ORDER BY cnt DESC, LOWER(il.label_name) ASC;
                """,
                issue_numbers,
            ).fetchall()
            label_counts = {str(r["label_name"]): int(r["cnt"]) for r in lbl_rows}

        # Activity analysis: cycle time (first in_progress or claimed_at -> closed_at), blocked durations, actor throughput
        cycle_hours: list[float] = []
        blocked_hours: list[float] = []
        blocked_transitions_count = 0
        actor_stats: dict[str, dict[str, Any]] = {}
        human_events = 0
        agent_events = 0
        human_closed = 0
        agent_closed = 0

        if issue_numbers:
            ph = ", ".join("?" for _ in issue_numbers)
            act_rows = cur.execute(
                f"""
                SELECT issue_number, event_type, actor, changes_json, created_at
                FROM activity_log
                WHERE issue_number IN ({ph})
                ORDER BY issue_number ASC, id ASC;
                """,
                issue_numbers,
            ).fetchall()
        else:
            act_rows = []

        first_in_progress: dict[int, dt.datetime] = {}
        blocked_start: dict[int, dt.datetime] = {}
        now_dt = dt.datetime.now(dt.timezone.utc)

        for ev in act_rows:
            inum = int(ev["issue_number"])
            actor_name = str(ev["actor"] or "anonymous")
            kind = classify_actor_kind(actor_name)
            if actor_name not in actor_stats:
                actor_stats[actor_name] = {
                    "actor": actor_name,
                    "kind": kind,
                    "events": 0,
                    "created": 0,
                    "claimed": 0,
                    "comments": 0,
                    "closed": 0,
                }
            bucket = actor_stats[actor_name]
            bucket["events"] += 1
            if kind == "agent":
                agent_events += 1
            else:
                human_events += 1

            ev_type = ev["event_type"]
            if ev_type == "issue_created":
                bucket["created"] += 1
            elif ev_type == "issue_claimed":
                bucket["claimed"] += 1
            elif ev_type in ("comment_added", "comment_updated"):
                bucket["comments"] += 1

            ev_dt = _parse_utc(ev["created_at"])
            try:
                changes = json.loads(ev["changes_json"] or "[]")
            except (TypeError, ValueError):
                changes = []
            for ch in changes if isinstance(changes, list) else []:
                if not isinstance(ch, dict) or ch.get("field") != "status":
                    continue
                old_s = ch.get("old")
                new_s = ch.get("new")
                if new_s == "in_progress" and inum not in first_in_progress and ev_dt is not None:
                    first_in_progress[inum] = ev_dt
                if new_s == "blocked" and old_s != "blocked" and ev_dt is not None:
                    blocked_transitions_count += 1
                    blocked_start[inum] = ev_dt
                elif old_s == "blocked" and new_s != "blocked" and inum in blocked_start and ev_dt is not None:
                    start_dt = blocked_start.pop(inum)
                    if ev_dt >= start_dt:
                        blocked_hours.append((ev_dt - start_dt).total_seconds() / 3600.0)
                if new_s in TERMINAL_STATUSES and old_s not in TERMINAL_STATUSES:
                    bucket["closed"] += 1
                    if kind == "agent":
                        agent_closed += 1
                    else:
                        human_closed += 1

        # Include ongoing blocked durations up to now
        for _inum, start_dt in blocked_start.items():
            if now_dt >= start_dt:
                blocked_hours.append((now_dt - start_dt).total_seconds() / 3600.0)

        for inum, r in issue_map.items():
            cl_dt = _parse_utc(r["closed_at"])
            if cl_dt is None:
                continue
            cycle_start = first_in_progress.get(inum) or _parse_utc(r["claimed_at"]) or _parse_utc(r["created_at"])
            if cycle_start is not None and cl_dt >= cycle_start:
                cycle_hours.append((cl_dt - cycle_start).total_seconds() / 3600.0)

        # Checklist burnup across matched issues
        if issue_numbers:
            ph = ", ".join("?" for _ in issue_numbers)
            cl_agg = cur.execute(
                f"""
                SELECT COUNT(*) AS total,
                       SUM(CASE WHEN completed = 1 THEN 1 ELSE 0 END) AS done
                FROM issue_checklists
                WHERE issue_number IN ({ph});
                """,
                issue_numbers,
            ).fetchone()
            cl_total = int(cl_agg["total"] or 0)
            cl_done = int(cl_agg["done"] or 0)
        else:
            cl_total = 0
            cl_done = 0

        milestones = compute_milestone_rollups(store._conn, include_archived=include_archived)
        if clean_milestone is not None:
            milestones = [m for m in milestones if m["milestone"] == clean_milestone]

    by_actor = sorted(
        actor_stats.values(),
        key=lambda a: (-a["events"], -a["closed"], a["actor"].lower()),
    )

    return {
        "total_issues": len(issue_numbers),
        "repo_issue_number": repo_issue_number,
        "archived_count": archived_count,
        "ready_count": ready_count,
        "blocked_count": blocked_count,
        "milestone_filter": clean_milestone,
        "include_archived": bool(include_archived),
        "status_counts": status_counts,
        "priority_counts": priority_counts,
        "type_counts": type_counts,
        "label_counts": label_counts,
        "avg_lead_time_hours": round(sum(lead_hours) / len(lead_hours), 2) if lead_hours else None,
        "avg_cycle_time_hours": round(sum(cycle_hours) / len(cycle_hours), 2) if cycle_hours else None,
        "avg_blocked_hours": round(sum(blocked_hours) / len(blocked_hours), 2) if blocked_hours else None,
        "blocked_transitions_count": blocked_transitions_count,
        "checklist_summary": {
            "total": cl_total,
            "completed": cl_done,
            "completion_pct": round((cl_done / cl_total) * 100.0, 1) if cl_total else 0.0,
        },
        "milestones": milestones,
        "actor_throughput": {
            "human_events": human_events,
            "agent_events": agent_events,
            "human_closed": human_closed,
            "agent_closed": agent_closed,
            "by_actor": by_actor,
        },
    }
