"""Shared UI-First Twin-Store Differential Parity harness, canonical snapshot normalizers, and DOM/CLI comparators."""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import html
import io
import json
import os
import re
import socket
import struct
import subprocess
import sys
import time
import urllib.request
import zlib
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, BrowserContext, Locator, Page, expect

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from itrack_core.storage import IssueStore  # noqa: E402
from tests.unit_and_cli.conftest import CLIRunner  # noqa: E402

PYTHON_BIN = sys.executable
SERVER_ENTRY = REPO_ROOT / "itrack-server.py"

ISO_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$")
_ASSET_URL_RE = re.compile(r"/api/assets/([A-Za-z0-9._-]+)")
_CANONICAL_HTML_TAGS: dict[str, str] = {
    "b": "strong",
    "i": "em",
    "strike": "s",
    "del": "s",
    "div": "p",
}
_VOID_TAGS = frozenset({"br", "hr", "img"})
_BLOCK_CONTAINER_TAGS = frozenset({None, "ul", "ol", "blockquote"})
_BLOCK_LEAF_TAGS = frozenset({"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote"})


def make_png_bytes(width: int = 2, height: int = 2, rgb: tuple[int, int, int] = (16, 185, 129)) -> bytes:
    """Create a deterministic valid RGB PNG binary via Python stdlib."""

    def _chunk(chunk_type: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(chunk_type + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + chunk_type + payload + struct.pack(">I", crc)

    raw_rows = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(raw_rows)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def make_pdf_bytes(title: str = "iTrack Spec") -> bytes:
    """Create a deterministic minimal PDF byte payload."""
    body = f"%PDF-1.4\n1 0 obj\n<< /Title ({title}) >>\nendobj\n%%EOF\n"
    return body.encode("utf-8")


def make_binary_bytes(seed: int = 0) -> bytes:
    """Create deterministic arbitrary binary payload bytes."""
    return bytes((i + seed) % 256 for i in range(64)) + b"\xde\xad\xbe\xef"


def assert_iso_utc(ts: Any, context: str = "") -> str:
    """Assert timestamp is a valid UTC ISO-8601 string with microsecond precision and Z suffix."""
    assert isinstance(ts, str) and ISO_UTC_RE.match(ts), (
        f"Expected UTC ISO-8601 timestamp (YYYY-MM-DDTHH:MM:SS.ffffffZ) for {context}, got {ts!r}"
    )
    dt.datetime.fromisoformat(ts[:-1] + "+00:00")
    return ts


@dataclass
class _HtmlNode:
    tag: str | None
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[_HtmlNode | str] = field(default_factory=list)


class _CanonicalTreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _HtmlNode(tag=None)
        self.stack: list[_HtmlNode] = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = _CANONICAL_HTML_TAGS.get(tag.lower(), tag.lower())
        attr_map = {k.lower().strip(): (v if v is not None else "") for k, v in attrs if k}
        node = _HtmlNode(tag=tag_l, attrs=attr_map)
        self.stack[-1].children.append(node)
        if tag_l not in _VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = _CANONICAL_HTML_TAGS.get(tag.lower(), tag.lower())
        attr_map = {k.lower().strip(): (v if v is not None else "") for k, v in attrs if k}
        node = _HtmlNode(tag=tag_l, attrs=attr_map)
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag: str) -> None:
        tag_l = _CANONICAL_HTML_TAGS.get(tag.lower(), tag.lower())
        if tag_l in _VOID_TAGS:
            return
        for idx in range(len(self.stack) - 1, 0, -1):
            if self.stack[idx].tag == tag_l:
                del self.stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        self.stack[-1].children.append(data)


def _merge_text_nodes(children: list[_HtmlNode | str]) -> list[_HtmlNode | str]:
    merged: list[_HtmlNode | str] = []
    for child in children:
        if isinstance(child, str) and merged and isinstance(merged[-1], str):
            merged[-1] += child
        else:
            merged.append(child)
    return merged


def _normalize_node(
    node: _HtmlNode,
    asset_canon_map: dict[str, str],
    *,
    in_pre: bool = False,
) -> None:
    next_in_pre = in_pre or (node.tag == "pre")
    for child in node.children:
        if isinstance(child, _HtmlNode):
            _normalize_node(child, asset_canon_map, in_pre=next_in_pre)

    children = _merge_text_nodes(node.children)

    # Rewrite /api/assets/<id> and data-asset-id on <img>, strip redundant link attrs
    if node.tag == "img":
        src = node.attrs.get("src", "")
        m = _ASSET_URL_RE.match(src.strip())
        if m:
            old_id = m.group(1)
            new_id = asset_canon_map.get(old_id, old_id)
            node.attrs["src"] = f"/api/assets/{new_id}"
        aid = node.attrs.get("data-asset-id", "").strip()
        if aid:
            node.attrs["data-asset-id"] = asset_canon_map.get(aid, aid)
    elif node.tag == "a":
        node.attrs.pop("target", None)
        node.attrs.pop("rel", None)

    if next_in_pre:
        # Trim trailing newline inside <pre><code>...\n</code></pre> or <pre>...</pre>
        if node.tag == "code" and in_pre and children and isinstance(children[-1], str):
            children[-1] = children[-1].rstrip("\n")
        elif node.tag == "pre" and children and isinstance(children[-1], str):
            children[-1] = children[-1].rstrip("\n")
        node.children = children
        return

    # Outside <pre>: normalize non-breaking spaces from contenteditable & strip inter-block whitespace-only text nodes
    children = [c.replace("\xa0", " ") if isinstance(c, str) else c for c in children]
    if node.tag in _BLOCK_CONTAINER_TAGS:
        children = [c for c in children if not (isinstance(c, str) and not c.strip())]

    # Unwrap single-paragraph <blockquote><p>...</p></blockquote>
    if node.tag == "blockquote" and len(children) == 1 and isinstance(children[0], _HtmlNode) and children[0].tag == "p":
        children = list(children[0].children)

    # Drop trailing <br /> inside block tags and trim leading/trailing edge whitespace in block leaves
    if node.tag in _BLOCK_LEAF_TAGS:
        while children:
            last = children[-1]
            if isinstance(last, _HtmlNode) and last.tag == "br":
                children.pop()
            elif isinstance(last, str) and not last.strip():
                children.pop()
            else:
                break
        if children and isinstance(children[0], str):
            children[0] = children[0].lstrip()
            if not children[0]:
                children.pop(0)
        if children and isinstance(children[-1], str):
            children[-1] = children[-1].rstrip()
            if not children[-1]:
                children.pop()

    node.children = _merge_text_nodes(children)


def _serialize_node(node: _HtmlNode) -> str:
    if node.tag is None:
        return "".join(
            _serialize_node(c) if isinstance(c, _HtmlNode) else html.escape(c, quote=False)
            for c in node.children
        )
    if node.tag == "img":
        attrs_out = [
            f'src="{html.escape(node.attrs.get("src", ""), quote=True)}"',
            f'alt="{html.escape(node.attrs.get("alt", ""), quote=True)}"',
        ]
        aid = node.attrs.get("data-asset-id", "").strip()
        if aid:
            attrs_out.append(f'data-asset-id="{html.escape(aid, quote=True)}"')
        return f"<img {' '.join(attrs_out)} />"
    if node.tag in _VOID_TAGS:
        return f"<{node.tag} />"

    rendered_attrs: list[str] = []
    if node.tag == "a":
        if node.attrs.get("href"):
            rendered_attrs.append(f'href="{html.escape(node.attrs["href"], quote=True)}"')
        if node.attrs.get("title"):
            rendered_attrs.append(f'title="{html.escape(node.attrs["title"], quote=True)}"')
    elif node.tag in ("code", "pre"):
        cls = node.attrs.get("class", "").strip()
        if cls:
            rendered_attrs.append(f'class="{html.escape(cls, quote=True)}"')

    attr_str = (" " + " ".join(rendered_attrs)) if rendered_attrs else ""
    inner = "".join(
        _serialize_node(c) if isinstance(c, _HtmlNode) else html.escape(c, quote=False)
        for c in node.children
    )
    return f"<{node.tag}{attr_str}>{inner}</{node.tag}>"


def canonicalize_html_for_parity(raw_html: str, asset_canon_map: dict[str, str] | None = None) -> str:
    """Canonicalize sanitized HTML for UI-vs-CLI differential parity comparison."""
    if not raw_html:
        return ""
    amap = asset_canon_map or {}
    builder = _CanonicalTreeBuilder()
    builder.feed(raw_html)
    builder.close()
    _normalize_node(builder.root, amap)
    return _serialize_node(builder.root).strip()


def _rewrite_asset_id(asset_id: str | None, asset_canon_map: dict[str, str]) -> str | None:
    if not asset_id:
        return None
    return asset_canon_map.get(asset_id, asset_id)


def snapshot_store(data_dir: Path, *, verify_disk_assets: bool = True) -> dict[str, Any]:
    """Extract and normalize a complete canonical snapshot of an iTrack backing store."""
    store = IssueStore(data_dir)
    try:
        raw_labels = store.list_labels()
        raw_issues: list[dict[str, Any]] = []
        page = 1
        while True:
            res = store.list_issues(
                page=page,
                per_page=200,
                include_archived=True,
                sort_by="number",
                sort_order="asc",
            )
            for item in res["items"]:
                raw_issues.append(store.get_issue(item["number"]))
            if not res["has_next"]:
                break
            page += 1

        # Build deterministic content-addressed asset mapping in encounter order
        asset_canon_map: dict[str, str] = {}
        asset_meta_by_id: dict[str, dict[str, Any]] = {}
        referenced_asset_ids: set[str] = set()

        def _register_asset(aid: str | None, ctx: str) -> None:
            if not aid:
                return
            referenced_asset_ids.add(aid)
            if aid in asset_canon_map:
                return
            fpath, meta = store.get_asset(aid)
            raw_bytes = fpath.read_bytes()
            sha = hashlib.sha256(raw_bytes).hexdigest()
            assert sha == meta["sha256"], f"Asset SHA mismatch for {aid} ({ctx})"
            assert len(raw_bytes) == meta["size_bytes"], f"Asset size mismatch for {aid} ({ctx})"
            ext = Path(aid).suffix.lower()
            seq = len(asset_canon_map) + 1
            asset_canon_map[aid] = f"asset_{seq:03d}_{sha[:12]}{ext}"
            asset_meta_by_id[aid] = {
                "mime_type": meta["mime_type"],
                "sha256": sha,
                "size_bytes": len(raw_bytes),
            }

        for iss in raw_issues:
            num = iss["number"]
            for img in iss.get("description_images", []):
                if img.get("kind") == "asset":
                    _register_asset(img.get("asset_id"), f"issue #{num} description_image")
            for att in iss.get("attachments", []):
                _register_asset(att.get("asset_id"), f"issue #{num} attachment #{att['id']}")
            for cmt in iss.get("comments", []):
                cid = cmt["id"]
                for img in cmt.get("images", []):
                    if img.get("kind") == "asset":
                        _register_asset(img.get("asset_id"), f"issue #{num} comment #{cid} image")
                for catt in cmt.get("attachments", []):
                    _register_asset(catt.get("asset_id"), f"issue #{num} comment #{cid} attachment #{catt['id']}")

        if verify_disk_assets and store.assets_dir.exists():
            on_disk = {p.name for p in store.assets_dir.iterdir() if p.is_file()}
            orphans = sorted(on_disk - referenced_asset_ids)
            assert not orphans, f"Unreferenced orphan asset files on disk in {store.assets_dir}: {orphans}"

        def _norm_images(imgs: list[dict[str, Any]]) -> list[dict[str, Any]]:
            out: list[dict[str, Any]] = []
            for img in imgs:
                kind = img.get("kind")
                if kind == "asset":
                    aid = img.get("asset_id")
                    canon_id = _rewrite_asset_id(aid, asset_canon_map)
                    meta = asset_meta_by_id[aid]
                    out.append(
                        {
                            "kind": "asset",
                            "alt": img.get("alt", ""),
                            "asset_id": canon_id,
                            "src": f"/api/assets/{canon_id}",
                            "mime_type": meta["mime_type"],
                            "sha256": meta["sha256"],
                        }
                    )
                else:
                    out.append(
                        {
                            "kind": kind,
                            "alt": img.get("alt", ""),
                            "asset_id": None,
                            "src": img.get("src", ""),
                        }
                    )
            return out

        def _norm_attachment(issue_num: int, att: dict[str, Any]) -> dict[str, Any]:
            fpath, meta = store.get_attachment(issue_num, att["id"])
            raw_bytes = fpath.read_bytes()
            file_sha = hashlib.sha256(raw_bytes).hexdigest()
            assert file_sha == att["sha256"] == meta["sha256"]
            assert len(raw_bytes) == att["size_bytes"]
            assert_iso_utc(att["created_at"], f"attachment #{att['id']}")
            canon_id = _rewrite_asset_id(att["asset_id"], asset_canon_map)
            return {
                "id": att["id"],
                "issue_number": att["issue_number"],
                "comment_id": att["comment_id"],
                "scope": att["scope"],
                "asset_id": canon_id,
                "filename": att["filename"],
                "mime_type": att["mime_type"],
                "size_bytes": att["size_bytes"],
                "sha256": att["sha256"],
                "content_sha256": file_sha,
                "description": att["description"],
                "uploaded_by": att["uploaded_by"],
                "url": f"/api/assets/{canon_id}",
                "download_url": att["download_url"],
                "created_at": "<TS>",
            }

        norm_labels = []
        for lbl in raw_labels:
            assert_iso_utc(lbl["created_at"], f"label {lbl['name']}")
            norm_labels.append(
                {
                    "name": lbl["name"],
                    "color": lbl["color"],
                    "issue_count": lbl["issue_count"],
                    "created_at": "<TS>",
                }
            )

        norm_issues: list[dict[str, Any]] = []
        for iss in raw_issues:
            num = iss["number"]
            assert_iso_utc(iss["created_at"], f"issue #{num} created_at")
            assert_iso_utc(iss["updated_at"], f"issue #{num} updated_at")
            if iss["status"] == "closed":
                assert iss["closed_at"] is not None, f"Closed issue #{num} must have non-null closed_at"
                assert_iso_utc(iss["closed_at"], f"issue #{num} closed_at")
            else:
                assert iss["closed_at"] is None, f"Non-closed issue #{num} ({iss['status']}) must have closed_at=None"

            assert len(iss["comments"]) == iss["comment_count"]
            assert len(iss["attachments"]) == iss["attachment_count"]

            norm_comments: list[dict[str, Any]] = []
            prev_cid = 0
            for c in iss["comments"]:
                assert c["id"] > prev_cid
                prev_cid = c["id"]
                assert_iso_utc(c["created_at"], f"comment #{c['id']} created_at")
                assert_iso_utc(c["updated_at"], f"comment #{c['id']} updated_at")
                norm_comments.append(
                    {
                        "id": c["id"],
                        "issue_number": c["issue_number"],
                        "author": c["author"],
                        "body": canonicalize_html_for_parity(c["body"], asset_canon_map),
                        "body_text": c["body_text"],
                        "is_edited": bool(c["is_edited"]),
                        "images": _norm_images(c.get("images", [])),
                        "attachments": [_norm_attachment(num, ca) for ca in c.get("attachments", [])],
                        "created_at": "<TS>",
                        "updated_at": "<TS>",
                    }
                )

            norm_rels: list[dict[str, Any]] = []
            for rel in iss["relationships"]:
                assert_iso_utc(rel["created_at"], f"relationship #{rel['id']}")
                norm_rels.append(
                    {
                        "id": rel["id"],
                        "source_number": rel["source_number"],
                        "relation_type": rel["relation_type"],
                        "target_number": rel["target_number"],
                        "target_display_id": rel["target_display_id"],
                        "target_summary": rel["target_summary"],
                        "target_status": rel["target_status"],
                        "direction": rel["direction"],
                        "created_at": "<TS>",
                    }
                )

            norm_activity: list[dict[str, Any]] = []
            prev_aid = 0
            for ev in iss["activity"]:
                assert ev["id"] > prev_aid
                prev_aid = ev["id"]
                assert_iso_utc(ev["created_at"], f"activity #{ev['id']}")
                norm_changes: list[dict[str, Any]] = []
                for ch in ev.get("changes", []):
                    ch_copy = dict(ch)
                    if ch_copy.get("field") == "closed_at":
                        if ch_copy.get("old") is not None:
                            assert_iso_utc(ch_copy["old"], f"activity #{ev['id']} closed_at old")
                            ch_copy["old"] = "<TS>"
                        if ch_copy.get("new") is not None:
                            assert_iso_utc(ch_copy["new"], f"activity #{ev['id']} closed_at new")
                            ch_copy["new"] = "<TS>"
                    norm_changes.append(ch_copy)
                norm_activity.append(
                    {
                        "id": ev["id"],
                        "issue_number": ev["issue_number"],
                        "event_type": ev["event_type"],
                        "actor": ev["actor"],
                        "summary": ev["summary"],
                        "changes": norm_changes,
                        "created_at": "<TS>",
                    }
                )

            norm_issues.append(
                {
                    "number": num,
                    "display_id": iss["display_id"],
                    "summary": iss["summary"],
                    "description": canonicalize_html_for_parity(iss["description"], asset_canon_map),
                    "description_text": iss["description_text"],
                    "description_images": _norm_images(iss.get("description_images", [])),
                    "status": iss["status"],
                    "priority": iss["priority"],
                    "issue_type": iss["issue_type"],
                    "labels": list(iss["labels"]),
                    "assignee": iss["assignee"],
                    "reporter": iss["reporter"],
                    "milestone": iss["milestone"],
                    "due_date": iss["due_date"],
                    "archived": bool(iss["archived"]),
                    "cloned_from": iss["cloned_from"],
                    "comment_count": iss["comment_count"],
                    "attachment_count": iss["attachment_count"],
                    "created_at": "<TS>",
                    "updated_at": "<TS>",
                    "closed_at": "<TS>" if iss["closed_at"] is not None else None,
                    "attachments": [_norm_attachment(num, a) for a in iss.get("attachments", [])],
                    "comments": norm_comments,
                    "relationships": norm_rels,
                    "activity": norm_activity,
                }
            )

        return {"labels": norm_labels, "issues": norm_issues}
    finally:
        store.close()


def assert_twin_stores_equal(
    ui_data_dir: Path,
    cli_data_dir: Path,
    *,
    step: str = "",
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Assert canonical deep equality between ui_data_dir and cli_data_dir."""
    ui_snap = snapshot_store(ui_data_dir)
    cli_snap = snapshot_store(cli_data_dir)
    prefix = f"[{step}] " if step else ""
    assert ui_snap["labels"] == cli_snap["labels"], (
        f"{prefix}Label catalog mismatch between UI and CLI stores:\n"
        f"UI:  {json.dumps(ui_snap['labels'], indent=2)}\n"
        f"CLI: {json.dumps(cli_snap['labels'], indent=2)}"
    )
    ui_nums = [i["number"] for i in ui_snap["issues"]]
    cli_nums = [i["number"] for i in cli_snap["issues"]]
    assert ui_nums == cli_nums, f"{prefix}Issue numbers mismatch: UI={ui_nums} vs CLI={cli_nums}"

    for ui_iss, cli_iss in zip(ui_snap["issues"], cli_snap["issues"]):
        for key in ui_iss.keys():
            assert ui_iss[key] == cli_iss[key], (
                f"{prefix}Issue #{ui_iss['number']} field '{key}' mismatch:\n"
                f"UI:  {json.dumps(ui_iss[key], indent=2)}\n"
                f"CLI: {json.dumps(cli_iss[key], indent=2)}"
            )
    return ui_snap, cli_snap


def normalize_snapshot_for_reimport(
    snap: dict[str, Any],
    *,
    number_map: dict[int, int] | None = None,
) -> dict[str, Any]:
    """Normalize a snapshot for comparing a re-imported store against its source store."""
    issues = snap["issues"]
    if number_map is None:
        num_map = {iss["number"]: idx + 1 for idx, iss in enumerate(issues)}
    else:
        num_map = dict(number_map)

    comment_map: dict[int, int] = {}
    att_map: dict[int, int] = {}
    rel_map: dict[int, int] = {}
    c_seq = 0
    a_seq = 0
    r_seq = 0
    for iss in issues:
        for att in iss.get("attachments", []):
            if att["id"] not in att_map:
                a_seq += 1
                att_map[att["id"]] = a_seq
        for c in iss.get("comments", []):
            c_seq += 1
            comment_map[c["id"]] = c_seq
        for rel in iss.get("relationships", []):
            if rel["id"] not in rel_map:
                r_seq += 1
                rel_map[rel["id"]] = r_seq

    def _remap_text(txt: str) -> str:
        def _repl(m: re.Match[str]) -> str:
            old_n = int(m.group(1))
            return f"#{num_map.get(old_n, old_n)}"

        return re.sub(r"#(\d+)", _repl, txt)

    norm_issues: list[dict[str, Any]] = []
    for iss in issues:
        old_num = iss["number"]
        new_num = num_map[old_num]
        old_cf = iss["cloned_from"]
        new_cf = num_map.get(old_cf, old_cf) if isinstance(old_cf, int) else None

        def _remap_att(att: dict[str, Any]) -> dict[str, Any]:
            new_aid = att_map[att["id"]]
            new_cid = comment_map[att["comment_id"]] if att["comment_id"] is not None else None
            return {
                **att,
                "id": new_aid,
                "issue_number": new_num,
                "comment_id": new_cid,
                "download_url": f"/api/issues/{new_num}/attachments/{new_aid}/download",
            }

        remapped_comments = [
            {
                **c,
                "id": comment_map[c["id"]],
                "issue_number": new_num,
                "attachments": [_remap_att(ca) for ca in c.get("attachments", [])],
            }
            for c in iss.get("comments", [])
        ]

        remapped_rels = [
            {
                **r,
                "id": rel_map[r["id"]],
                "source_number": new_num,
                "target_number": num_map.get(r["target_number"], r["target_number"]),
                "target_display_id": f"#{num_map.get(r['target_number'], r['target_number'])}",
            }
            for r in iss.get("relationships", [])
        ]

        remapped_activity: list[dict[str, Any]] = []
        for idx, ev in enumerate(iss.get("activity", []), start=1):
            remapped_changes = []
            for ch in ev.get("changes", []):
                ch_copy = dict(ch)
                if ch_copy.get("field") == "cloned_from" and isinstance(ch_copy.get("new"), int):
                    ch_copy["new"] = num_map.get(ch_copy["new"], ch_copy["new"])
                elif ch_copy.get("field") == "relationship":
                    for k in ("old", "new"):
                        if isinstance(ch_copy.get(k), str):
                            ch_copy[k] = _remap_text(ch_copy[k])
                elif ch_copy.get("field") == "comment":
                    for k in ("old", "new"):
                        if isinstance(ch_copy.get(k), int):
                            ch_copy[k] = comment_map.get(ch_copy[k], ch_copy[k])
                remapped_changes.append(ch_copy)
            remapped_activity.append(
                {
                    "seq": idx,
                    "issue_number": new_num,
                    "event_type": ev["event_type"],
                    "actor": ev["actor"],
                    "summary": ev["summary"],
                    "changes": remapped_changes,
                }
            )

        norm_issues.append(
            {
                **iss,
                "number": new_num,
                "display_id": f"#{new_num}",
                "cloned_from": new_cf,
                "attachments": [_remap_att(a) for a in iss.get("attachments", [])],
                "comments": remapped_comments,
                "relationships": remapped_rels,
                "activity": remapped_activity,
            }
        )

    return {"labels": snap["labels"], "issues": norm_issues}


def canonicalize_json_export(raw_json: str) -> dict[str, Any]:
    """Canonicalize an exported JSON bundle for UI-vs-CLI export parity."""
    payload = json.loads(raw_json)
    assert_iso_utc(payload["exported_at"], "export.exported_at")

    asset_canon_map: dict[str, str] = {}
    norm_assets: list[dict[str, Any]] = []
    for idx, asset in enumerate(payload.get("assets", []), start=1):
        old_id = asset["asset_id"]
        raw_bytes = base64_decode_strict(asset["data_base64"])
        sha = hashlib.sha256(raw_bytes).hexdigest()
        ext = Path(old_id).suffix.lower()
        canon_id = f"asset_{idx:03d}_{sha[:12]}{ext}"
        asset_canon_map[old_id] = canon_id
        norm_assets.append(
            {
                "asset_id": canon_id,
                "original_filename": asset["original_filename"],
                "mime_type": asset["mime_type"],
                "alt": asset.get("alt", ""),
                "sha256": sha,
            }
        )

    def _norm_ts_dict(d: dict[str, Any]) -> dict[str, Any]:
        out = dict(d)
        for k in ("created_at", "updated_at", "closed_at"):
            if out.get(k) is not None:
                assert_iso_utc(out[k], f"export.{k}")
                out[k] = "<TS>"
        return out

    norm_issues: list[dict[str, Any]] = []
    for iss in payload.get("issues", []):
        ni = _norm_ts_dict(iss)
        ni["description"] = canonicalize_html_for_parity(ni["description"], asset_canon_map)
        ni["description_images"] = [
            {
                **img,
                "asset_id": asset_canon_map.get(img["asset_id"], img["asset_id"]) if img.get("asset_id") else None,
                "src": f"/api/assets/{asset_canon_map[img['asset_id']]}"
                if img.get("kind") == "asset" and img.get("asset_id") in asset_canon_map
                else img.get("src", ""),
            }
            for img in ni.get("description_images", [])
        ]
        ni["attachments"] = [
            {
                **_norm_ts_dict(att),
                "asset_id": asset_canon_map.get(att["asset_id"], att["asset_id"]),
                "url": f"/api/assets/{asset_canon_map.get(att['asset_id'], att['asset_id'])}",
            }
            for att in ni.get("attachments", [])
        ]
        ni["comments"] = [
            {
                **_norm_ts_dict(c),
                "body": canonicalize_html_for_parity(c["body"], asset_canon_map),
                "images": [
                    {
                        **img,
                        "asset_id": asset_canon_map.get(img["asset_id"], img["asset_id"]) if img.get("asset_id") else None,
                        "src": f"/api/assets/{asset_canon_map[img['asset_id']]}"
                        if img.get("kind") == "asset" and img.get("asset_id") in asset_canon_map
                        else img.get("src", ""),
                    }
                    for img in c.get("images", [])
                ],
                "attachments": [
                    {
                        **_norm_ts_dict(ca),
                        "asset_id": asset_canon_map.get(ca["asset_id"], ca["asset_id"]),
                        "url": f"/api/assets/{asset_canon_map.get(ca['asset_id'], ca['asset_id'])}",
                    }
                    for ca in c.get("attachments", [])
                ],
            }
            for c in ni.get("comments", [])
        ]
        ni["relationships"] = [_norm_ts_dict(r) for r in ni.get("relationships", [])]
        norm_act = []
        for ev in ni.get("activity", []):
            nev = _norm_ts_dict(ev)
            nev["changes"] = [
                {
                    **ch,
                    "old": "<TS>" if ch.get("field") == "closed_at" and ch.get("old") is not None else ch.get("old"),
                    "new": "<TS>" if ch.get("field") == "closed_at" and ch.get("new") is not None else ch.get("new"),
                }
                for ch in nev.get("changes", [])
            ]
            norm_act.append(nev)
        ni["activity"] = norm_act
        norm_issues.append(ni)

    return {
        "version": payload["version"],
        "exported_at": "<TS>",
        "count": payload["count"],
        "labels": payload.get("labels", []),
        "assets": norm_assets,
        "issues": norm_issues,
    }


def base64_decode_strict(b64_str: str) -> bytes:
    import base64

    return base64.b64decode(b64_str, validate=True)


def canonicalize_csv_export(raw_csv: str) -> tuple[list[str], list[dict[str, Any]]]:
    """Canonicalize exported CSV headers and rows for UI-vs-CLI parity."""
    reader = csv.DictReader(io.StringIO(raw_csv))
    headers = list(reader.fieldnames or [])
    rows: list[dict[str, Any]] = []

    def _strip_asset_ids_in_obj(obj: Any) -> Any:
        if isinstance(obj, list):
            return [_strip_asset_ids_in_obj(x) for x in obj]
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                if k in ("created_at", "updated_at", "closed_at") and v:
                    out[k] = "<TS>"
                elif k == "asset_id" and v:
                    out[k] = "<ASSET>"
                elif k == "url" and isinstance(v, str) and v.startswith("/api/assets/"):
                    out[k] = "/api/assets/<ASSET>"
                elif k == "body" and isinstance(v, str):
                    out[k] = canonicalize_html_for_parity(_ASSET_URL_RE.sub("/api/assets/<ASSET>", v))
                else:
                    out[k] = _strip_asset_ids_in_obj(v)
            return out
        return obj

    for row in reader:
        norm = dict(row)
        for ts_col in ("created_at", "updated_at", "closed_at"):
            if norm.get(ts_col):
                assert_iso_utc(norm[ts_col], f"csv.{ts_col}")
                norm[ts_col] = "<TS>"
        desc_html = _ASSET_URL_RE.sub("/api/assets/<ASSET>", norm.get("description_html", ""))
        desc_html = re.sub(r'data-asset-id="[^"]+"', 'data-asset-id="<ASSET>"', desc_html)
        norm["description_html"] = canonicalize_html_for_parity(desc_html)
        for json_col in ("comments_json", "attachments_json", "relationships_json"):
            if norm.get(json_col):
                norm[json_col] = _strip_asset_ids_in_obj(json.loads(norm[json_col]))
        rows.append(norm)
    return headers, rows


def canonicalize_markdown_export(raw_md: str) -> str:
    """Canonicalize exported Markdown text for UI-vs-CLI parity."""
    text = re.sub(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z", "<TS>", raw_md)
    text = _ASSET_URL_RE.sub("/api/assets/<ASSET>", text)
    return text.strip()


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return int(sock.getsockname()[1])


def wait_for_server_health(base_url: str, proc: subprocess.Popen[str], timeout_sec: float = 15.0) -> None:
    deadline = time.monotonic() + timeout_sec
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            out, err = proc.communicate(timeout=2)
            raise RuntimeError(f"itrack-server.py exited prematurely ({proc.returncode}):\n{out}\n{err}")
        try:
            with urllib.request.urlopen(f"{base_url}/api/health", timeout=1.0) as resp:
                if resp.status == 200:
                    return
        except Exception as exc:
            last_err = exc
            time.sleep(0.08)
    raise TimeoutError(f"Server at {base_url} did not become healthy within {timeout_sec}s: {last_err}")


@dataclass
class TwinStoreEnv:
    """Isolated UI-first + CLI-second twin-store test environment."""

    ui_data_dir: Path
    cli_data_dir: Path
    base_url: str
    page: Page
    context: BrowserContext
    cli: CLIRunner
    page_errors: list[str]
    server_5xx_errors: list[str]
    console_errors: list[str]


class LiveServerContext:
    """Context manager running an ephemeral-port itrack-server.py + Playwright BrowserContext."""

    def __init__(self, data_dir: Path, browser: Browser, png_bytes: bytes | None = None) -> None:
        self.data_dir = data_dir
        self.browser = browser
        self.png_bytes = png_bytes if png_bytes is not None else make_png_bytes()
        self.port = find_free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.server_proc: subprocess.Popen[str] | None = None
        self.context: BrowserContext | None = None
        self.page: Page | None = None
        self.page_errors: list[str] = []
        self.server_5xx_errors: list[str] = []
        self.console_errors: list[str] = []

    def __enter__(self) -> LiveServerContext:
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["ITRACK_DATA_DIR"] = str(self.data_dir)
        self.server_proc = subprocess.Popen(
            [
                PYTHON_BIN,
                "-B",
                str(SERVER_ENTRY),
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
                "--data-dir",
                str(self.data_dir),
            ],
            cwd=str(REPO_ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        wait_for_server_health(self.base_url, self.server_proc)
        self.context = self.browser.new_context(
            viewport={"width": 1440, "height": 900},
            accept_downloads=True,
        )
        self.page = self.context.new_page()
        self.page.route(
            "https://example.com/**",
            lambda route: route.fulfill(status=200, content_type="image/png", body=self.png_bytes),
        )
        self.page.on("pageerror", lambda exc: self.page_errors.append(str(exc)))
        self.page.on(
            "response",
            lambda resp: self.server_5xx_errors.append(f"{resp.status} {resp.request.method} {resp.url}")
            if resp.status >= 500
            else None,
        )

        def _on_console(msg: Any) -> None:
            if msg.type == "error":
                txt = msg.text
                if txt.startswith("Failed to load resource: the server responded with a status of 4"):
                    return
                self.console_errors.append(txt)

        def _reject_dialog(dialog: Any) -> None:
            self.page_errors.append(f"Unexpected native dialog ({dialog.type}): {dialog.message}")
            dialog.dismiss()

        self.page.on("console", _on_console)
        self.page.on("dialog", _reject_dialog)
        self.page.goto(self.base_url, wait_until="networkidle")
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        try:
            if self.context is not None:
                self.context.close()
        finally:
            if self.server_proc is not None and self.server_proc.poll() is None:
                self.server_proc.terminate()
                try:
                    self.server_proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.server_proc.kill()
                    self.server_proc.wait(timeout=3)


def assert_ui_detail_matches_cli(page: Page, cli_issue: dict[str, Any]) -> None:
    """Assert every displayed field on UI Issue Detail matches `itrack.py show <N> --json`."""
    expect(page.get_by_test_id("issue-detail-view")).to_be_visible()
    expect(page.get_by_test_id("detail-number")).to_have_text(cli_issue["display_id"])
    expect(page.get_by_test_id("detail-summary")).to_have_text(cli_issue["summary"])
    expect(page.get_by_test_id("detail-status")).to_have_text(cli_issue["status"])
    expect(page.get_by_test_id("detail-priority")).to_have_text(cli_issue["priority"])
    expect(page.get_by_test_id("detail-type")).to_have_text(cli_issue["issue_type"])
    expect(page.get_by_test_id("detail-assignee")).to_have_text(cli_issue["assignee"] or "unassigned")
    expect(page.get_by_test_id("detail-reporter")).to_have_text(cli_issue["reporter"] or "unknown")
    expect(page.get_by_test_id("detail-milestone")).to_have_text(cli_issue["milestone"] or "none")
    expect(page.get_by_test_id("detail-due-date")).to_have_text(cli_issue["due_date"] or "none")

    if cli_issue["archived"]:
        expect(page.get_by_test_id("detail-archived-badge")).to_be_visible()
    else:
        expect(page.get_by_test_id("detail-archived-badge")).to_be_hidden()

    if cli_issue["status"] == "closed":
        assert cli_issue["closed_at"] is not None
        assert page.get_by_test_id("detail-closed-at").inner_text().strip() != "-"
    else:
        assert cli_issue["closed_at"] is None
        expect(page.get_by_test_id("detail-closed-at")).to_have_text("-")

    ui_labels = page.get_by_test_id("detail-labels").locator(".label-chip").evaluate_all(
        "els => els.map(el => el.getAttribute('data-testid').replace('detail-label-chip-', ''))"
    )
    assert ui_labels == cli_issue["labels"], f"UI labels {ui_labels} != CLI labels {cli_issue['labels']}"

    # Compare canonicalized description HTML (masking random asset IDs in both src and data-asset-id)
    ui_desc_html = page.get_by_test_id("detail-description").inner_html()
    ui_desc_masked = re.sub(r'data-asset-id="[^"]+"', 'data-asset-id="<A>"', _ASSET_URL_RE.sub("/api/assets/<A>", ui_desc_html))
    cli_desc_masked = re.sub(
        r'data-asset-id="[^"]+"', 'data-asset-id="<A>"', _ASSET_URL_RE.sub("/api/assets/<A>", cli_issue["description"])
    )
    ui_canon = canonicalize_html_for_parity(ui_desc_masked)
    cli_canon = canonicalize_html_for_parity(cli_desc_masked)
    assert ui_canon == cli_canon, f"UI description HTML != CLI description HTML:\nUI:  {ui_canon}\nCLI: {cli_canon}"

    # Compare attachment count & filenames
    expect(page.locator('[data-testid^="attachment-item-"]')).to_have_count(len(cli_issue["attachments"]))
    for att in cli_issue["attachments"]:
        expect(page.get_by_test_id(f"attachment-name-{att['id']}")).to_have_text(att["filename"])

    # Compare relationships
    expect(page.locator('[data-testid^="relationship-item-"]')).to_have_count(len(cli_issue["relationships"]))
    for rel in cli_issue["relationships"]:
        row = page.get_by_test_id(f"relationship-item-{rel['id']}")
        expect(row).to_contain_text(rel["relation_type"])
        expect(row).to_contain_text(rel["target_display_id"])

    # Compare comments
    expect(page.locator('[data-testid^="comment-item-"]')).to_have_count(len(cli_issue["comments"]))
    for cmt in cli_issue["comments"]:
        expect(page.get_by_test_id(f"comment-author-{cmt['id']}")).to_have_text(cmt["author"])
        if cmt["is_edited"]:
            expect(page.get_by_test_id(f"comment-edited-indicator-{cmt['id']}")).to_be_visible()
        else:
            expect(page.get_by_test_id(f"comment-edited-indicator-{cmt['id']}")).to_have_count(0)

    # Compare activity entries count & event types
    expect(page.locator('[data-testid^="activity-item-"]')).to_have_count(len(cli_issue["activity"]))
    for ev in cli_issue["activity"]:
        expect(page.get_by_test_id(f"activity-item-{ev['id']}")).to_contain_text(ev["event_type"])


def assert_ui_list_matches_cli(page: Page, cli_list_res: dict[str, Any]) -> None:
    """Assert UI issue table rows, metadata, and pagination match `itrack.py list/search --json` 1:1."""
    expect(page.get_by_test_id("pagination-total-count")).to_have_text(str(cli_list_res["total"]))
    expect(page.get_by_test_id("pagination-info")).to_have_text(
        f"Page {cli_list_res['page']} of {cli_list_res['total_pages']}"
    )
    if cli_list_res["has_prev"]:
        expect(page.get_by_test_id("pagination-first")).to_be_enabled()
        expect(page.get_by_test_id("pagination-prev")).to_be_enabled()
    else:
        expect(page.get_by_test_id("pagination-first")).to_be_disabled()
        expect(page.get_by_test_id("pagination-prev")).to_be_disabled()
    if cli_list_res["has_next"]:
        expect(page.get_by_test_id("pagination-next")).to_be_enabled()
        expect(page.get_by_test_id("pagination-last")).to_be_enabled()
    else:
        expect(page.get_by_test_id("pagination-next")).to_be_disabled()
        expect(page.get_by_test_id("pagination-last")).to_be_disabled()

    expected_items = cli_list_res["items"]
    if not expected_items:
        expect(page.get_by_test_id("issue-list-empty")).to_be_visible()
        expect(page.get_by_test_id("issue-list-table").locator("tbody tr")).to_have_count(0)
        return

    expect(page.get_by_test_id("issue-list-empty")).to_be_hidden()
    rows = page.get_by_test_id("issue-list-table").locator("tbody tr")
    expect(rows).to_have_count(len(expected_items))
    got_nums = rows.evaluate_all("trs => trs.map(tr => Number(tr.getAttribute('data-testid').replace('issue-row-', '')))")
    exp_nums = [item["number"] for item in expected_items]
    assert got_nums == exp_nums, f"UI ordered issue numbers {got_nums} != CLI {exp_nums}"

    for item in expected_items:
        n = item["number"]
        expect(page.get_by_test_id(f"issue-number-{n}")).to_have_text(item["display_id"])
        expect(page.get_by_test_id(f"issue-summary-{n}")).to_have_text(item["summary"])
        expect(page.get_by_test_id(f"issue-status-{n}")).to_have_text(item["status"])
        expect(page.get_by_test_id(f"issue-priority-{n}")).to_have_text(item["priority"])
        expect(page.get_by_test_id(f"issue-type-{n}")).to_have_text(item["issue_type"])
        expect(page.get_by_test_id(f"issue-assignee-{n}")).to_have_text(item["assignee"] or "-")
        expect(page.get_by_test_id(f"issue-comments-count-{n}")).to_have_text(str(item["comment_count"]))
        expect(page.get_by_test_id(f"issue-attachments-count-{n}")).to_have_text(str(item["attachment_count"]))
        ui_lbls = page.get_by_test_id(f"issue-labels-{n}").locator(".label-chip").all_inner_texts()
        assert ui_lbls == item["labels"], f"Row #{n} labels {ui_lbls} != CLI {item['labels']}"


def wait_img_loaded(img_locator: Locator) -> int:
    """Await browser image completion and return naturalWidth."""
    width = img_locator.evaluate(
        """(img) => new Promise((resolve) => {
            if (img.complete && img.naturalWidth > 0) {
                resolve(img.naturalWidth);
                return;
            }
            const finish = () => resolve(img.naturalWidth || 0);
            img.addEventListener('load', finish, { once: true });
            img.addEventListener('error', finish, { once: true });
            if (img.complete) resolve(img.naturalWidth || 0);
        })"""
    )
    return int(width)
