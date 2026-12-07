"""Export (JSON, CSV, Markdown) and JSON import utilities with portable asset support."""

from __future__ import annotations

import base64
import csv
import io
import json
import re
from typing import Any, Literal

from itrack_core.models import (
    MAX_SQLITE_INT,
    VALID_EXPORT_FORMATS,
    VALID_RELATIONSHIP_TYPES,
    ValidationError,
    sanitize_attachment_filename,
    utc_now_iso,
    validate_enum,
)
from itrack_core.richtext import render_rich_html_for_cli
from itrack_core.storage import IssueStore, _detect_attachment_mime

_ASSET_URL_RE = re.compile(r"(?<![A-Za-z0-9._:/-])/api/assets/([A-Za-z0-9._-]+)")
_DATA_ASSET_ATTR_RE = re.compile(r"""data-asset-id=(['"])([A-Za-z0-9._-]+)\1""")


def _collect_issues_for_export(
    store: IssueStore,
    issue_number: int | str | None = None,
    filter_kwargs: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    if issue_number is not None:
        return [store.get_issue(issue_number)]

    kwargs = dict(filter_kwargs or {})
    kwargs.pop("page", None)
    kwargs.pop("per_page", None)
    # Default export includes archived issues unless caller specified archived_only or include_archived
    if not kwargs.get("archived_only") and kwargs.get("include_archived") is None:
        kwargs["include_archived"] = True

    collected: list[dict[str, Any]] = []
    page = 1
    while True:
        res = store.list_issues(page=page, per_page=200, **kwargs)
        for item in res["items"]:
            collected.append(store.get_issue(item["number"]))
        if not res["has_next"]:
            break
        page += 1
    return collected


def _collect_referenced_assets(store: IssueStore, issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen_ids: set[str] = set()
    assets_out: list[dict[str, Any]] = []

    def _add_asset(aid: str) -> None:
        if not aid or aid in seen_ids:
            return
        try:
            path, meta = store.get_asset(aid)
        except Exception:
            return
        seen_ids.add(aid)
        assets_out.append(
            {
                "asset_id": aid,
                "original_filename": meta["original_filename"],
                "mime_type": meta["mime_type"],
                "alt": meta["alt"],
                "data_base64": base64.b64encode(path.read_bytes()).decode("ascii"),
            }
        )

    for issue in issues:
        for img in issue.get("description_images", []):
            if img.get("asset_id"):
                _add_asset(str(img["asset_id"]))
        for m in _ASSET_URL_RE.finditer(issue.get("description", "")):
            _add_asset(m.group(1))
        for att in issue.get("attachments", []):
            if att.get("asset_id"):
                _add_asset(str(att["asset_id"]))
        for c in issue.get("comments", []):
            for img in c.get("images", []):
                if img.get("asset_id"):
                    _add_asset(str(img["asset_id"]))
            for m in _ASSET_URL_RE.finditer(c.get("body", "")):
                _add_asset(m.group(1))
            for att in c.get("attachments", []):
                if att.get("asset_id"):
                    _add_asset(str(att["asset_id"]))
    return assets_out


def _strip_machine_local_media_fields(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Strip host-specific runtime paths (local_path, file_url, http_url) so JSON exports remain portable."""
    local_keys = ("local_path", "file_url", "http_url")
    cleaned_issues: list[dict[str, Any]] = []
    for raw_iss in issues:
        iss = dict(raw_iss)
        iss["description_images"] = [
            {k: v for k, v in img.items() if k not in local_keys}
            for img in (iss.get("description_images") or [])
        ]
        iss["attachments"] = [
            {k: v for k, v in att.items() if k not in local_keys}
            for att in (iss.get("attachments") or [])
        ]
        cleaned_cmts: list[dict[str, Any]] = []
        for raw_cmt in iss.get("comments") or []:
            cmt = dict(raw_cmt)
            cmt["images"] = [
                {k: v for k, v in img.items() if k not in local_keys}
                for img in (cmt.get("images") or [])
            ]
            cmt["attachments"] = [
                {k: v for k, v in att.items() if k not in local_keys}
                for att in (cmt.get("attachments") or [])
            ]
            cleaned_cmts.append(cmt)
        iss["comments"] = cleaned_cmts
        cleaned_issues.append(iss)
    return cleaned_issues


def export_issues(
    store: IssueStore,
    *,
    fmt: Literal["json", "csv", "markdown"] = "json",
    issue_number: int | str | None = None,
    filter_kwargs: dict[str, Any] | None = None,
) -> str:
    """Export single issue, filtered issues, or all issues to JSON, CSV, or Markdown."""
    clean_fmt = validate_enum(fmt, VALID_EXPORT_FORMATS, "format")
    issues = _strip_machine_local_media_fields(
        _collect_issues_for_export(store, issue_number=issue_number, filter_kwargs=filter_kwargs)
    )

    if clean_fmt == "json":
        assets = _collect_referenced_assets(store, issues)
        all_labels = store.list_labels()
        has_active_filter = bool(
            filter_kwargs
            and any(
                filter_kwargs.get(k) not in (None, [], "", False)
                for k in (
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
                    "archived_only",
                    "ready_only",
                    "parent_number",
                )
            )
        ) or (filter_kwargs is not None and filter_kwargs.get("include_archived") is False)
        if issue_number is None and not has_active_filter:
            exported_labels = [
                {"name": lbl["name"], "color": lbl["color"]}
                for lbl in all_labels
            ]
            exported_views = store.list_saved_views()
        else:
            used_names = {lbl_name for iss in issues for lbl_name in iss.get("labels", [])}
            exported_labels = [
                {"name": lbl["name"], "color": lbl["color"]}
                for lbl in all_labels
                if lbl["name"] in used_names
            ]
            exported_views = []
        payload = {
            "version": 1,
            "exported_at": utc_now_iso(),
            "count": len(issues),
            "issues": issues,
            "assets": assets,
            "labels": exported_labels,
            "saved_views": exported_views,
        }
        return json.dumps(payload, indent=2)

    if clean_fmt == "csv":
        buf = io.StringIO()
        fieldnames = [
            "number",
            "display_id",
            "summary",
            "status",
            "priority",
            "issue_type",
            "labels",
            "assignee",
            "reporter",
            "milestone",
            "due_date",
            "archived",
            "cloned_from",
            "comment_count",
            "attachment_count",
            "created_at",
            "updated_at",
            "closed_at",
            "description_text",
            "description_html",
            "comments_json",
            "attachments_json",
            "relationships_json",
        ]
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()
        for issue in issues:
            writer.writerow(
                {
                    "number": issue["number"],
                    "display_id": issue["display_id"],
                    "summary": issue["summary"],
                    "status": issue["status"],
                    "priority": issue["priority"],
                    "issue_type": issue["issue_type"],
                    "labels": ",".join(issue.get("labels", [])),
                    "assignee": issue.get("assignee") or "",
                    "reporter": issue.get("reporter") or "",
                    "milestone": issue.get("milestone") or "",
                    "due_date": issue.get("due_date") or "",
                    "archived": str(bool(issue.get("archived"))).lower(),
                    "cloned_from": issue.get("cloned_from") if issue.get("cloned_from") is not None else "",
                    "comment_count": issue.get("comment_count", 0),
                    "attachment_count": issue.get("attachment_count", len(issue.get("attachments", []))),
                    "created_at": issue.get("created_at") or "",
                    "updated_at": issue.get("updated_at") or "",
                    "closed_at": issue.get("closed_at") or "",
                    "description_text": issue.get("description_text") or "",
                    "description_html": issue.get("description") or "",
                    "comments_json": json.dumps(issue.get("comments", [])),
                    "attachments_json": json.dumps(issue.get("attachments", [])),
                    "relationships_json": json.dumps(issue.get("relationships", [])),
                }
            )
        return buf.getvalue()

    # Markdown export
    lines: list[str] = ["# iTrack Issues Export", f"_Exported at {utc_now_iso()} ({len(issues)} issues)_", ""]
    for issue in issues:
        lines.append(f"## {issue['display_id']}: {issue['summary']}")
        lines.append("")
        lines.append(
            f"- **Status:** `{issue['status']}` | **Priority:** `{issue['priority']}` | **Type:** `{issue['issue_type']}`"
        )
        lines.append(
            f"- **Labels:** {', '.join(issue.get('labels') or []) or 'none'} | "
            f"**Assignee:** {issue.get('assignee') or 'unassigned'} | "
            f"**Reporter:** {issue.get('reporter') or 'unknown'}"
        )
        if issue.get("milestone") or issue.get("due_date"):
            lines.append(
                f"- **Milestone:** {issue.get('milestone') or 'none'} | **Due Date:** {issue.get('due_date') or 'none'}"
            )
        lines.append(
            f"- **Created:** {issue['created_at']} | **Updated:** {issue['updated_at']}"
            + (f" | **Closed:** {issue['closed_at']}" if issue.get("closed_at") else "")
        )
        lines.append("")
        lines.append("### Description")
        lines.append("")
        lines.append(render_rich_html_for_cli(issue.get("description", "")))
        lines.append("")

        attachments = issue.get("attachments", [])
        if attachments:
            lines.append(f"### Attachments ({len(attachments)})")
            for att in attachments:
                scope_tag = f" [comment #{att['comment_id']}]" if att.get("comment_id") is not None else ""
                desc_tag = f" — {att['description']}" if att.get("description") else ""
                lines.append(
                    f"- `{att['filename']}` ({att['mime_type']}, {att['size_bytes']} bytes){scope_tag}{desc_tag}"
                )
            lines.append("")

        rels = issue.get("relationships", [])
        if rels:
            lines.append("### Relationships")
            for rel in rels:
                lines.append(
                    f"- `{rel['relation_type']}` {rel['target_display_id']} ({rel['target_summary']}) [{rel['target_status']}]"
                )
            lines.append("")

        comments = issue.get("comments", [])
        if comments:
            lines.append(f"### Comments ({len(comments)})")
            for c in comments:
                c_uid = c.get("display_id") or f"C-{c['id']}"
                edited_tag = f" *(edited {c['updated_at']})*" if c.get("is_edited") else ""
                lines.append(f"- **[{c_uid}] Comment #{c['id']}** by **{c['author']}** at {c['created_at']}{edited_tag}:")
                trace_bits: list[str] = []
                if c.get("commit_sha"):
                    sha_part = f"[`{c['commit_sha']}`]({c['commit_url']})" if c.get("commit_url") else f"`{c['commit_sha']}`"
                    if c.get("git_branch"):
                        sha_part += f" (`{c['git_branch']}`)"
                    trace_bits.append(f"Commit: {sha_part}")
                if c.get("release_tag") or c.get("release_status"):
                    tag_str = c.get("release_tag") or ""
                    if tag_str and c.get("release_url"):
                        tag_str = f"[`{tag_str}`]({c['release_url']})"
                    elif tag_str:
                        tag_str = f"`{tag_str}`"
                    st_str = f"[{c['release_status']}]" if c.get("release_status") else ""
                    trace_bits.append(f"Release: {' '.join(p for p in (tag_str, st_str) if p)}")
                if trace_bits:
                    lines.append(f"  - Traceability: {' | '.join(trace_bits)}")
                lines.append("")
                lines.append(render_rich_html_for_cli(c.get("body", "")))
                lines.append("")

        activity = issue.get("activity", [])
        if activity:
            lines.append("### Activity History")
            for ev in activity:
                lines.append(f"- [{ev['created_at']}] **{ev['event_type']}** by {ev['actor']}: {ev['summary']}")
            lines.append("")
        lines.append("---")
        lines.append("")
    return "\n".join(lines)


def _rewrite_asset_urls(html_text: str, asset_map: dict[str, str]) -> str:
    if not asset_map or not html_text:
        return html_text

    def _repl(match: re.Match[str]) -> str:
        old_id = match.group(1)
        new_id = asset_map.get(old_id, old_id)
        return f"/api/assets/{new_id}"

    def _attr_repl(match: re.Match[str]) -> str:
        quote_ch = match.group(1)
        old_id = match.group(2)
        new_id = asset_map.get(old_id, old_id)
        return f"data-asset-id={quote_ch}{new_id}{quote_ch}"

    rewritten = _ASSET_URL_RE.sub(_repl, html_text)
    rewritten = _DATA_ASSET_ATTR_RE.sub(_attr_repl, rewritten)
    return rewritten


def _parse_import_pos_int(raw: Any, field_name: str) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0 or raw > MAX_SQLITE_INT:
        raise ValidationError(f"Invalid imported '{field_name}': expected positive integer.")
    return raw


def import_issues_json(
    store: IssueStore,
    raw_json: str | dict[str, Any] | list[Any],
    *,
    actor: str | None = None,
) -> dict[str, Any]:
    """Import issues, comments, assets, and relationships atomically from JSON string or parsed payload."""
    if isinstance(raw_json, str):
        stripped = raw_json.strip()
        if not stripped:
            raise ValidationError("Import JSON payload cannot be empty.")
        try:
            parsed: Any = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ValidationError(f"Invalid import JSON: {exc}") from exc
    else:
        parsed = raw_json

    if isinstance(parsed, dict) and "data" in parsed and "issues" not in parsed:
        inner = parsed["data"]
        if isinstance(inner, str):
            try:
                parsed = json.loads(inner)
            except json.JSONDecodeError as exc:
                raise ValidationError(f"Invalid import JSON in 'data': {exc}") from exc
        else:
            parsed = inner

    assets_raw: list[Any] = []
    labels_raw: list[Any] = []
    saved_views_raw: list[Any] = []
    if isinstance(parsed, list):
        issues_raw: list[Any] = parsed
    elif isinstance(parsed, dict):
        raw_issues_val = parsed.get("issues")
        if not isinstance(raw_issues_val, list):
            raise ValidationError("Import JSON object must contain an 'issues' list.")
        issues_raw = raw_issues_val
        raw_assets_val = parsed.get("assets")
        if raw_assets_val is not None:
            if not isinstance(raw_assets_val, list):
                raise ValidationError("Import JSON 'assets' must be a list.")
            assets_raw = raw_assets_val
        raw_labels_val = parsed.get("labels")
        if raw_labels_val is not None:
            if not isinstance(raw_labels_val, list):
                raise ValidationError("Import JSON 'labels' must be a list.")
            labels_raw = raw_labels_val
        raw_views_val = parsed.get("saved_views")
        if raw_views_val is not None:
            if not isinstance(raw_views_val, list):
                raise ValidationError("Import JSON 'saved_views' must be a list.")
            saved_views_raw = raw_views_val
    else:
        raise ValidationError("Import JSON must be an object with 'issues' or a list of issues.")

    if not issues_raw:
        raise ValidationError("Import JSON contains no issues to import.")

    from .backups import create_backup

    try:
        create_backup(store, reason="pre-import", actor=actor)
    except Exception:
        pass

    prepared_assets: list[dict[str, Any]] = []
    for idx, asset in enumerate(assets_raw):
        if not isinstance(asset, dict):
            raise ValidationError(f"Asset entry at index {idx} must be a JSON object.")
        raw_old_id = asset.get("asset_id")
        if not isinstance(raw_old_id, str) or not raw_old_id.strip():
            raise ValidationError(f"Asset entry at index {idx} is missing a non-empty 'asset_id'.")
        old_id = raw_old_id.strip()
        b64 = asset.get("data_base64")
        if not isinstance(b64, str):
            raise ValidationError(f"Asset '{old_id}' is missing valid string 'data_base64'.")
        try:
            raw_bytes = base64.b64decode(b64, validate=True)
        except Exception as exc:
            raise ValidationError(f"Invalid base64 data for asset '{old_id}': {exc}") from exc
        if not raw_bytes:
            raise ValidationError(f"Asset '{old_id}' cannot have empty content.")

        orig_fname_raw = asset.get("original_filename")
        if orig_fname_raw is not None and not isinstance(orig_fname_raw, str):
            raise ValidationError(f"Asset '{old_id}' 'original_filename' must be a string.")
        alt_raw = asset.get("alt")
        if alt_raw is not None and not isinstance(alt_raw, str):
            raise ValidationError(f"Asset '{old_id}' 'alt' must be a string.")
        mime_raw = asset.get("mime_type")
        clean_filename = sanitize_attachment_filename(orig_fname_raw if orig_fname_raw else f"{old_id}.bin")
        mime, safe_ext = _detect_attachment_mime(raw_bytes, clean_filename, mime_raw)
        prepared_assets.append(
            {
                "old_id": old_id,
                "raw_bytes": raw_bytes,
                "filename": clean_filename,
                "mime": mime,
                "safe_ext": safe_ext,
                "alt": alt_raw or "",
            }
        )

    prepared_issues: list[dict[str, Any]] = []
    for idx, item in enumerate(issues_raw):
        if not isinstance(item, dict):
            raise ValidationError(f"Issue entry at index {idx} must be a JSON object.")

        raw_comments = item.get("comments")
        if raw_comments is not None and not isinstance(raw_comments, list):
            raise ValidationError(f"Issue at index {idx} has non-list 'comments'.")
        comment_entries: list[tuple[dict[str, Any], Any]] = []
        for c_idx, comment in enumerate(raw_comments or []):
            if not isinstance(comment, dict):
                raise ValidationError(f"Comment at index {c_idx} of issue {idx} must be a JSON object.")
            comment_entries.append((comment, comment.get("body")))

        raw_num = item.get("number")
        old_num = _parse_import_pos_int(raw_num, "number") if raw_num is not None else None
        raw_cf = item.get("cloned_from")
        old_cf = _parse_import_pos_int(raw_cf, "cloned_from") if raw_cf is not None else None
        raw_parent = item.get("parent_number")
        old_parent = _parse_import_pos_int(raw_parent, "parent_number") if raw_parent is not None else None

        raw_rels = item.get("relationships")
        if raw_rels is not None and not isinstance(raw_rels, list):
            raise ValidationError(f"Issue at index {idx} has non-list 'relationships'.")
        outbound_rels: list[tuple[str, int, str | None]] = []
        for r_idx, rel in enumerate(raw_rels or []):
            if not isinstance(rel, dict):
                raise ValidationError(f"Relationship at index {r_idx} of issue {idx} must be a JSON object.")
            direction = rel.get("direction", "outbound")
            if not isinstance(direction, str):
                raise ValidationError(f"Relationship 'direction' at index {r_idx} of issue {idx} must be a string.")
            if direction != "outbound":
                continue
            rt_raw = rel.get("relation_type")
            if not isinstance(rt_raw, str):
                raise ValidationError(f"Relationship 'relation_type' at index {r_idx} of issue {idx} must be a string.")
            rt = validate_enum(rt_raw, VALID_RELATIONSHIP_TYPES, "relation_type")
            tgt = _parse_import_pos_int(rel.get("target_number"), "relationship.target_number")
            rel_created = rel.get("created_at")
            if rel_created is not None and not isinstance(rel_created, str):
                raise ValidationError(f"Relationship 'created_at' at index {r_idx} of issue {idx} must be a string.")
            outbound_rels.append((rt, tgt, rel_created))

        prepared_issues.append(
            {
                "item": item,
                "desc_raw": item.get("description"),
                "comment_entries": comment_entries,
                "old_num": old_num,
                "old_cf": old_cf,
                "old_parent": old_parent,
                "outbound_rels": outbound_rels,
            }
        )

    return store.import_issues_bundle(
        labels=labels_raw,
        assets=prepared_assets,
        issues=prepared_issues,
        rewrite_html=_rewrite_asset_urls,
        saved_views=saved_views_raw,
        actor=actor,
    )
