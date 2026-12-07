"""Token-budgeted compact LLM context packer for iTrack (#10)."""

from __future__ import annotations

from typing import Any

from itrack_core.models import (
    ValidationError,
    format_timestamp_seconds,
)
from itrack_core.storage import IssueStore


def estimate_tokens(text: str) -> int:
    """Deterministic ~4 chars/token estimator for LLM context budgeting."""
    cleaned = (text or "").strip()
    if not cleaned:
        return 0
    return max(1, (len(cleaned) + 3) // 4)


def _trim_to_chars(text: str, max_chars: int) -> tuple[str, bool]:
    if max_chars <= 0:
        return "", bool(text)
    if len(text) <= max_chars:
        return text, False
    if max_chars <= 16:
        return text[:max_chars], True
    return text[: max_chars - 15].rstrip() + " ...[truncated]", True


def pack_compact_issue_context(
    store: IssueStore,
    number: int | str,
    *,
    max_tokens: int = 1500,
) -> dict[str, Any]:
    """Pack a high-signal, HTML-free, token-budgeted digest of an issue for LLM prompts."""
    if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens < 100 or max_tokens > 32000:
        raise ValidationError("--max-tokens must be an integer between 100 and 32000.")

    ctx = store.get_issue_context(number)
    iss = ctx["issue"]
    max_chars = max_tokens * 4

    sections: list[tuple[str, str]] = []
    # 1. Core Header (always first)
    header_parts = [
        f"# Issue #{iss['number']}: {iss['summary']}",
        (
            f"Status: {iss['status']} | Priority: {iss['priority']} | Type: {iss['issue_type']}"
            + (f" | Assignee: {iss['assignee']}" if iss.get("assignee") else "")
            + (f" | Claimed: {iss['claimed_by']}" if iss.get("claimed_by") else "")
            + (" [STALE LEASE]" if iss.get("claim_is_stale") else "")
            + (f" | Review: {iss['review_state']}" if iss.get("review_state") else "")
            + (f" | Milestone: {iss['milestone']}" if iss.get("milestone") else "")
            + (f" | Parent: #{iss['parent_number']}" if iss.get("parent_number") else "")
        ),
        f"Updated: {format_timestamp_seconds(iss.get('updated_at'))} | Labels: {', '.join(iss.get('labels') or []) or 'none'}",
    ]
    if iss.get("file_scopes"):
        header_parts.append(f"Owned File Scopes: {', '.join(iss['file_scopes'])}")
    sections.append(("header", "\n".join(header_parts)))

    # 2. Compact Plain-Text Description
    desc_text = " ".join((iss.get("description_text") or "").split())
    if desc_text:
        trimmed_desc, _ = _trim_to_chars(desc_text, min(max_chars // 3, 1400))
        sections.append(("description", f"## Description\n{trimmed_desc}"))

    # 3. Unchecked Checklist Items
    checklist = iss.get("checklist") or []
    prog = iss.get("checklist_progress") or {}
    unchecked = [c for c in checklist if not c.get("completed")]
    if checklist:
        cl_lines = [f"## Checklist ({prog.get('done', 0)}/{prog.get('total', 0)} done)"]
        if unchecked:
            for item in unchecked[:15]:
                cl_lines.append(f"- [ ] (#{item['id']}) {item['title']}")
        else:
            cl_lines.append("- All checklist items completed.")
        sections.append(("checklist", "\n".join(cl_lines)))

    # 4. Active Blockers & Key Relationships
    rels = iss.get("relationships") or []
    blockers = [r for r in rels if r.get("relation_type") == "blocked_by" and r.get("target_status") not in ("resolved", "closed", "canceled")]
    blocks = [r for r in rels if r.get("relation_type") == "blocks"]
    if blockers or blocks:
        r_lines = ["## Dependencies"]
        for b in blockers[:8]:
            r_lines.append(f"- BLOCKED BY #{b['target_number']} [{b.get('target_status')}]: {b.get('target_summary')}")
        for b in blocks[:8]:
            r_lines.append(f"- BLOCKS #{b['target_number']} [{b.get('target_status')}]: {b.get('target_summary')}")
        sections.append(("dependencies", "\n".join(r_lines)))

    # 5. Latest Verification Proof
    lv = iss.get("latest_verification")
    if isinstance(lv, dict):
        v_line = (
            f"## Latest Verification\n"
            f"- [{lv['status'].upper()}] exit={lv['exit_code']} cmd=`{lv['command']}` "
            f"({format_timestamp_seconds(lv.get('created_at'))})"
        )
        if lv.get("commit_sha"):
            v_line += f" sha={str(lv['commit_sha'])[:7]}"
        sections.append(("verification", v_line))

    # 6. Latest [SYNC-POINT]
    sp = ctx.get("latest_sync_point")
    if isinstance(sp, dict):
        sp_ts = format_timestamp_seconds(sp.get("updated_at") or sp.get("created_at"))
        sp_meta = f"{sp['display_id']} by {sp['author']} @ {sp_ts}"
        if sp.get("commit_sha"):
            sp_meta += f" | git:{str(sp['commit_sha'])[:7]}"
        if sp.get("release_tag"):
            sp_meta += f" | rel:{sp['release_tag']}({sp.get('release_status') or 'tagged'})"
        sp_body, _ = _trim_to_chars(" ".join((sp.get("body_text") or "").split()), min(max_chars // 3, 1200))
        sections.append(("latest_sync_point", f"## Latest [SYNC-POINT] ({sp_meta})\n{sp_body}"))

    # 7. High-Signal Tagged Comments (decision, caveat, blocker, release)
    tagged_comments = [
        c for c in (iss.get("comments") or [])
        if any(t in (c.get("tags") or []) for t in ("decision", "caveat", "blocker", "release"))
        and (not isinstance(sp, dict) or c["id"] != sp["id"])
    ]
    if tagged_comments:
        t_lines = ["## Key Tagged Notes (decision / caveat / blocker / release)"]
        for c in tagged_comments[-8:]:
            tag_str = ",".join(c.get("tags") or [])
            excerpt, _ = _trim_to_chars(" ".join((c.get("body_text") or "").split()), 320)
            t_lines.append(f"- [{c['display_id']} #{tag_str}] ({c['author']}): {excerpt}")
        sections.append(("tagged_notes", "\n".join(t_lines)))

    # 8. Recent Untagged Comments (newest first until budget exhausted)
    already_ids = {sp["id"]} if isinstance(sp, dict) else set()
    already_ids.update(c["id"] for c in tagged_comments[-8:])
    recent = [c for c in (iss.get("comments") or []) if c["id"] not in already_ids][-5:]
    if recent:
        c_lines = ["## Recent Comments"]
        for c in recent:
            excerpt, _ = _trim_to_chars(" ".join((c.get("body_text") or "").split()), 260)
            c_lines.append(f"- [{c['display_id']}] ({c['author']}, {format_timestamp_seconds(c.get('created_at'))}): {excerpt}")
        sections.append(("recent_comments", "\n".join(c_lines)))

    # Pack within max_chars deterministically
    packed_blocks: list[str] = []
    sections_included: list[str] = []
    sections_omitted: list[str] = []
    truncated = False
    used_chars = 0

    for sec_name, sec_text in sections:
        sep_cost = 2 if packed_blocks else 0
        rem = max_chars - used_chars - sep_cost
        if rem <= 24:
            sections_omitted.append(sec_name)
            truncated = True
            continue
        if len(sec_text) <= rem:
            packed_blocks.append(sec_text)
            sections_included.append(sec_name)
            used_chars += sep_cost + len(sec_text)
        else:
            clipped, did_clip = _trim_to_chars(sec_text, rem)
            if clipped:
                packed_blocks.append(clipped)
                sections_included.append(sec_name)
                used_chars += sep_cost + len(clipped)
            else:
                sections_omitted.append(sec_name)
            if did_clip:
                truncated = True

    compact_text = "\n\n".join(packed_blocks)
    return {
        "ok": True,
        "compact": True,
        "issue_number": int(iss["number"]),
        "display_id": iss["display_id"],
        "summary": iss["summary"],
        "status": iss["status"],
        "priority": iss["priority"],
        "issue_type": iss["issue_type"],
        "max_tokens": max_tokens,
        "estimated_tokens": estimate_tokens(compact_text),
        "char_count": len(compact_text),
        "truncated": truncated,
        "sections_included": sections_included,
        "sections_omitted": sections_omitted,
        "compact_text": compact_text,
        "markdown": compact_text,
    }
