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
        "AND b.archived = 0 AND b.status NOT IN ('resolved', 'closed', 'canceled'))"
    )


def _compute_critical_path(cur: sqlite3.Cursor, candidate_numbers: set[int]) -> dict[str, Any]:
    """Compute the longest directed blocking chain (critical path) among non-done issues in `candidate_numbers`."""
    if not candidate_numbers:
        return {"length": 0, "head_blocker": None, "chain": [], "nodes": []}
    ph = ", ".join("?" for _ in candidate_numbers)
    done_ph = ", ".join(f"'{s}'" for s in DONE_STATUSES)
    open_rows = cur.execute(
        f"""
        SELECT number, summary, status, priority, assignee, issue_type
        FROM issues
        WHERE number IN ({ph}) AND archived = 0 AND issue_type != '{SINGLETON_REPO_TYPE}'
          AND status NOT IN ({done_ph});
        """,
        list(candidate_numbers),
    ).fetchall()
    nodes = {int(r["number"]): r for r in open_rows}
    if not nodes:
        return {"length": 0, "head_blocker": None, "chain": [], "nodes": []}

    edges: dict[int, set[int]] = {n: set() for n in nodes}
    rel_rows = cur.execute(
        f"""
        SELECT source_number, relation_type, target_number
        FROM issue_relationships
        WHERE relation_type IN ('blocks', 'blocked_by')
          AND source_number IN ({ph}) AND target_number IN ({ph});
        """,
        [*candidate_numbers, *candidate_numbers],
    ).fetchall()
    for rr in rel_rows:
        src = int(rr["source_number"])
        tgt = int(rr["target_number"])
        rtype = str(rr["relation_type"])
        blocker, blocked = (src, tgt) if rtype == "blocks" else (tgt, src)
        if blocker in nodes and blocked in nodes and blocker != blocked:
            edges[blocker].add(blocked)

    memo: dict[int, list[int]] = {}

    def _longest(u: int, visiting: set[int]) -> tuple[list[int], bool]:
        if u in memo:
            return memo[u], False
        visiting.add(u)
        best_tail: list[int] = []
        hit_cycle = False
        for v in sorted(edges.get(u, ())):
            if v in visiting:
                hit_cycle = True
                continue
            cand, child_cycle = _longest(v, visiting)
            if child_cycle:
                hit_cycle = True
            if len(cand) > len(best_tail):
                best_tail = cand
        visiting.remove(u)
        res = [u, *best_tail]
        if not hit_cycle:
            memo[u] = res
        return res, hit_cycle

    best_chain: list[int] = []
    for n in sorted(nodes.keys()):
        ch, _ = _longest(n, set())
        if len(ch) > len(best_chain):
            best_chain = ch

    if len(best_chain) <= 1 and not any(edges.values()):
        # No dependency edges; still report highest-priority open item as single-node head if any
        best_chain = []

    chain_items = [
        {
            "number": n,
            "display_id": f"#{n}",
            "summary": str(nodes[n]["summary"]),
            "status": str(nodes[n]["status"]),
            "priority": str(nodes[n]["priority"]),
            "assignee": nodes[n]["assignee"],
            "blocks_count": len(edges.get(n, ())),
        }
        for n in best_chain
    ]
    return {
        "length": len(chain_items),
        "head_blocker": chain_items[0] if chain_items else None,
        "chain": chain_items,
        "nodes": chain_items,
    }


def _compute_time_in_status(
    issue_map: dict[int, sqlite3.Row],
    activity_rows: list[sqlite3.Row],
    now_dt: dt.datetime,
) -> dict[str, Any]:
    """Reconstruct hours spent in each workflow status from issue creation + activity_log status transitions."""
    transitions_by_issue: dict[int, list[tuple[dt.datetime, str | None, str]]] = {n: [] for n in issue_map}
    for ev in activity_rows:
        inum = int(ev["issue_number"])
        if inum not in transitions_by_issue:
            continue
        ev_dt = _parse_utc(ev["created_at"])
        if ev_dt is None:
            continue
        try:
            changes = json.loads(ev["changes_json"] or "[]")
        except Exception:
            changes = []
        for ch in changes:
            if isinstance(ch, dict) and ch.get("field") == "status" and ch.get("new"):
                transitions_by_issue[inum].append((ev_dt, ch.get("old"), str(ch.get("new"))))

    durations_by_status: dict[str, list[float]] = {st: [] for st in VALID_STATUSES}
    for inum, row in issue_map.items():
        created_dt = _parse_utc(row["created_at"])
        if created_dt is None:
            continue
        trs = sorted(transitions_by_issue.get(inum, []), key=lambda x: x[0])
        cur_status = str(trs[0][1]) if (trs and trs[0][1] in VALID_STATUSES) else (str(trs[0][2]) if trs else str(row["status"]))
        cur_t = created_dt
        for ev_dt, old_s, new_s in trs:
            if old_s is None:
                cur_status = new_s
                cur_t = ev_dt
                continue
            if ev_dt >= cur_t and cur_status in durations_by_status:
                durations_by_status[cur_status].append((ev_dt - cur_t).total_seconds() / 3600.0)
            cur_status = new_s
            cur_t = ev_dt
        # Add active interval up to now for non-terminal statuses
        if cur_status not in TERMINAL_STATUSES and now_dt >= cur_t and cur_status in durations_by_status:
            durations_by_status[cur_status].append((now_dt - cur_t).total_seconds() / 3600.0)

    by_status: dict[str, dict[str, Any]] = {}
    bottleneck_status: str | None = None
    bottleneck_avg = -1.0
    for st in VALID_STATUSES:
        vals = sorted(durations_by_status[st])
        if not vals:
            by_status[st] = {"samples": 0, "avg_hours": None, "p90_hours": None, "max_hours": None}
            continue
        avg_h = round(sum(vals) / len(vals), 2)
        p90_idx = min(len(vals) - 1, int(0.9 * (len(vals) - 1)))
        by_status[st] = {
            "samples": len(vals),
            "avg_hours": avg_h,
            "p90_hours": round(vals[p90_idx], 2),
            "max_hours": round(vals[-1], 2),
        }
        if st not in DONE_STATUSES and avg_h > bottleneck_avg:
            bottleneck_avg = avg_h
            bottleneck_status = st

    return {"bottleneck_status": bottleneck_status, "by_status": by_status}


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
        WHERE i.milestone IS NOT NULL AND TRIM(i.milestone) != ''
          AND i.issue_type != '{SINGLETON_REPO_TYPE}' {archived_sql}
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
    nums_by_ms: dict[str, set[int]] = {}
    for r in rows:
        ms = str(r["milestone"]).strip()
        nums_by_ms.setdefault(ms, set()).add(int(r["number"]))

    for ms in sorted(buckets.keys(), key=lambda s: (s.lower(), s)):
        b = buckets[ms]
        completed_issues = sum(b[st] for st in DONE_STATUSES)
        pct = round((completed_issues / b["total"]) * 100.0, 1) if b["total"] else 0.0
        cl_pct = round((b["checklist_done"] / b["checklist_total"]) * 100.0, 1) if b["checklist_total"] else 0.0
        cp = _compute_critical_path(cur, nums_by_ms.get(ms, set()))
        out.append(
            {
                **b,
                "completed_issues": completed_issues,
                "completion_pct": pct,
                "checklist_completion_pct": cl_pct,
                "critical_path": cp,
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
        time_in_status = _compute_time_in_status(issue_map, act_rows, now_dt)
        workspace_critical_path = _compute_critical_path(cur, set(issue_numbers))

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
        "time_in_status": time_in_status,
        "workspace_critical_path": workspace_critical_path,
        "actor_throughput": {
            "human_events": human_events,
            "agent_events": agent_events,
            "human_closed": human_closed,
            "agent_closed": agent_closed,
            "by_actor": by_actor,
        },
    }
