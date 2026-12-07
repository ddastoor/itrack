"""Automatic Markdown & JSON release changelog generator from iTrack issues & commits (#14)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from itrack_core.git_tracker import resolve_git_ref_timestamp
from itrack_core.models import (
    DONE_STATUSES,
    SINGLETON_REPO_TYPE,
    normalize_filter_bound,
    utc_now_iso,
    validate_optional_text,
)
from itrack_core.storage import IssueStore

_SECTION_ORDER: tuple[tuple[str, str], ...] = (
    ("feature", "New Features"),
    ("improvement", "Improvements"),
    ("bug", "Bug Fixes"),
    ("story", "User Stories"),
    ("epic", "Epics"),
    ("task", "Tasks & Engineering"),
    ("subtask", "Subtasks"),
    ("todo", "To-Dos"),
)


def _resolve_bound(raw: str | None, *, is_upper: bool, repo_path: str | Path | None) -> tuple[str | None, str | None]:
    cleaned = validate_optional_text(raw)
    if cleaned is None:
        return None, None
    # Try git tag/ref first when it does not look like a plain ISO date
    git_ts = resolve_git_ref_timestamp(cleaned, repo_path=repo_path)
    if git_ts is not None:
        return git_ts, f"git:{cleaned}"
    return normalize_filter_bound(cleaned, is_upper=is_upper, field_name="until" if is_upper else "since"), cleaned


def generate_changelog(
    store: IssueStore,
    *,
    since: str | None = None,
    until: str | None = None,
    milestone: str | None = None,
    release_tag: str | None = None,
    title: str | None = None,
    include_open: bool = False,
    repo_path: str | Path | None = None,
) -> dict[str, Any]:
    """Compile grouped Markdown & structured JSON release notes straight from iTrack."""
    since_ts, since_label = _resolve_bound(since, is_upper=False, repo_path=repo_path)
    until_ts, until_label = _resolve_bound(until, is_upper=True, repo_path=repo_path)
    clean_milestone = validate_optional_text(milestone)
    clean_tag = validate_optional_text(release_tag)
    clean_title = validate_optional_text(title) or (f"Changelog — {clean_tag}" if clean_tag else "Release Changelog")

    with store._lock:
        cur = store._conn.cursor()
        where = ["archived = 0", f"issue_type != '{SINGLETON_REPO_TYPE}'"]
        params: list[Any] = []
        if not include_open:
            ph = ", ".join("?" for _ in DONE_STATUSES)
            where.append(f"status IN ({ph})")
            params.extend(DONE_STATUSES)
        if clean_milestone is not None:
            where.append("milestone = ?")
            params.append(clean_milestone)

        rows = cur.execute(
            f"SELECT * FROM issues WHERE {' AND '.join(where)} ORDER BY COALESCE(closed_at, updated_at) DESC, number DESC;",
            params,
        ).fetchall()

        matched: list[dict[str, Any]] = []
        highlights: list[dict[str, Any]] = []
        for r in rows:
            eff_ts = str(r["closed_at"] or r["updated_at"] or "")
            if since_ts is not None and eff_ts < since_ts:
                continue
            if until_ts is not None and eff_ts > until_ts:
                continue
            detail = store._build_issue_detail(cur, r)
            if clean_tag is not None:
                has_tag = any(c.get("release_tag") == clean_tag for c in detail.get("comments") or [])
                if not has_tag and clean_milestone is None and since_ts is None:
                    continue
            matched.append(detail)
            for c in detail.get("comments") or []:
                ctags = c.get("tags") or []
                if any(t in ctags for t in ("decision", "caveat", "release")):
                    highlights.append(
                        {
                            "issue_number": detail["number"],
                            "comment_id": c["display_id"],
                            "tags": ctags,
                            "excerpt": " ".join((c.get("body_text") or "").split())[:220],
                        }
                    )

    grouped: dict[str, list[dict[str, Any]]] = {k: [] for k, _ in _SECTION_ORDER}
    for item in matched:
        it = str(item.get("issue_type") or "task")
        grouped.setdefault(it, []).append(item)

    md_lines: list[str] = [f"# {clean_title}", ""]
    meta_bits: list[str] = []
    if since_label:
        meta_bits.append(f"Since: `{since_label}`")
    if until_label:
        meta_bits.append(f"Until: `{until_label}`")
    if clean_milestone:
        meta_bits.append(f"Milestone: `{clean_milestone}`")
    if meta_bits:
        md_lines.append(" · ".join(meta_bits))
        md_lines.append("")

    if not matched:
        md_lines.append("_No matching issues found for this changelog range._")
    else:
        for type_key, sec_title in _SECTION_ORDER:
            entries = grouped.get(type_key) or []
            if not entries:
                continue
            md_lines.append(f"## {sec_title}")
            for issue_item in entries:
                commits = issue_item.get("commits") or []
                sha_str = ""
                if commits:
                    shas = ", ".join(f"`{cm['short_sha']}`" for cm in commits[:3])
                    sha_str = f" ({shas})"
                md_lines.append(f"- **#{issue_item['number']}** {issue_item['summary']}{sha_str}")
            md_lines.append("")

    if highlights:
        md_lines.append("## Decisions, Caveats & Release Notes")
        for h in highlights[:12]:
            tags_s = ", ".join(h["tags"])
            md_lines.append(f"- **#{h['issue_number']}** (`{h['comment_id']}`, `{tags_s}`): {h['excerpt']}")
        md_lines.append("")

    markdown = "\n".join(md_lines).rstrip() + "\n"
    return {
        "ok": True,
        "generated_at": utc_now_iso(),
        "title": clean_title,
        "since": since_label,
        "until": until_label,
        "milestone": clean_milestone,
        "release_tag": clean_tag,
        "total_issues": len(matched),
        "sections": {
            sec_title: [
                {
                    "number": it["number"],
                    "display_id": it["display_id"],
                    "summary": it["summary"],
                    "status": it["status"],
                    "priority": it["priority"],
                    "commits": [cm["short_sha"] for cm in (it.get("commits") or [])[:5]],
                }
                for it in (grouped.get(type_key) or [])
            ]
            for type_key, sec_title in _SECTION_ORDER
            if grouped.get(type_key)
        },
        "highlights": highlights[:12],
        "markdown": markdown,
    }
