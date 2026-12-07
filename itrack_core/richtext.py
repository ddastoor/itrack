"""Rich-text Markdown/HTML normalization, strict XSS sanitization, validation, and CLI rendering."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import html
import os
import re
import sys
from html.parser import HTMLParser
from typing import Any

try:
    from markdown_it import MarkdownIt
except ModuleNotFoundError:  # pragma: no cover - stdlib fallback for drop-in CLI bundle
    MarkdownIt = None  # type: ignore[assignment,misc]

from itrack_core.models import ValidationError

ALLOWED_TAGS: frozenset[str] = frozenset(
    {
        "p",
        "br",
        "hr",
        "div",
        "span",
        "strong",
        "b",
        "em",
        "i",
        "u",
        "s",
        "del",
        "strike",
        "code",
        "pre",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "blockquote",
        "ul",
        "ol",
        "li",
        "a",
        "img",
    }
)

_CANONICAL_TAG_MAP: dict[str, str] = {
    "b": "strong",
    "i": "em",
    "strike": "s",
    "del": "s",
}

_VOID_TAGS: frozenset[str] = frozenset({"br", "hr", "img"})
_HTML_VOID_TAGS: frozenset[str] = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
)
_DROP_CONTENT_TAGS: frozenset[str] = frozenset(
    {"script", "style", "iframe", "object", "svg", "math", "noscript", "template"}
)
_BLOCK_TAGS: frozenset[str] = frozenset(
    {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "ul", "ol", "li", "pre", "hr"}
)
_CTRL_WS_RE = re.compile(r"[\x00-\x20]+")
_CTRL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]+")
_ASSET_PATH_RE = re.compile(r"^/api/assets/([A-Za-z0-9._-]+)$")
_DATA_IMG_RE = re.compile(
    r"^data:image/(?:png|jpeg|jpg|gif|webp|bmp|svg\+xml);base64,[A-Za-z0-9+/=\s]+$",
    re.IGNORECASE,
)
_SAFE_CLASS_RE = re.compile(r"^[A-Za-z0-9 _-]+$")
_ASSET_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_HTML_HINT_RE = re.compile(r"<\s*/?\s*[a-zA-Z][a-zA-Z0-9-]*\b[^>]*>")

_MD_ENGINE = (
    MarkdownIt("commonmark", {"html": True, "breaks": True}).enable("strikethrough").disable(["code", "reference"])
    if MarkdownIt is not None
    else None
)


def _is_safe_link_href(raw_href: str) -> str | None:
    cleaned = _CTRL_CHAR_RE.sub("", raw_href).strip()
    if not cleaned:
        return None
    normalized = _CTRL_WS_RE.sub("", cleaned).lower()
    if normalized.startswith(("http://", "https://", "mailto:")):
        return cleaned
    return None


def _is_safe_img_src(raw_src: str) -> str | None:
    cleaned = _CTRL_CHAR_RE.sub("", raw_src).strip()
    if not cleaned:
        return None
    normalized = _CTRL_WS_RE.sub("", cleaned)
    low = normalized.lower()
    if low.startswith(("http://", "https://")):
        return cleaned
    if _ASSET_PATH_RE.match(normalized):
        return normalized
    if _DATA_IMG_RE.match(normalized):
        return normalized
    return None


if _MD_ENGINE is not None:
    _MD_ENGINE.validateLink = lambda url: bool(_is_safe_link_href(url) or _is_safe_img_src(url))  # type: ignore[method-assign]


class _SanitizingHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._drop_stack: list[str] = []
        self._open_tags: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = _CANONICAL_TAG_MAP.get(tag.lower(), tag.lower())
        if self._drop_stack:
            if tag_l not in _HTML_VOID_TAGS:
                self._drop_stack.append(tag_l)
            return
        if tag_l in _DROP_CONTENT_TAGS:
            self._drop_stack.append(tag_l)
            return
        if tag_l not in ALLOWED_TAGS:
            return

        attr_map: dict[str, str] = {}
        for k, v in attrs:
            if k is None:
                continue
            kl = k.lower().strip()
            if kl.startswith("on") or kl in ("style", "srcdoc", "formaction"):
                continue
            attr_map[kl] = v if v is not None else ""

        if tag_l == "img":
            safe_src = _is_safe_img_src(attr_map.get("src", ""))
            if not safe_src:
                return
            alt_val = attr_map.get("alt", "")
            attrs_out = [
                f'src="{html.escape(safe_src, quote=True)}"',
                f'alt="{html.escape(alt_val, quote=True)}"',
            ]
            asset_id = attr_map.get("data-asset-id", "").strip()
            if asset_id and _ASSET_ID_RE.match(asset_id):
                attrs_out.append(f'data-asset-id="{html.escape(asset_id, quote=True)}"')
            self.parts.append(f"<img {' '.join(attrs_out)} />")
            return

        if tag_l in _VOID_TAGS:
            self.parts.append(f"<{tag_l} />")
            return

        rendered_attrs: list[str] = []
        if tag_l == "a":
            safe_href = _is_safe_link_href(attr_map.get("href", ""))
            if safe_href:
                rendered_attrs.append(f'href="{html.escape(safe_href, quote=True)}"')
            title = attr_map.get("title", "").strip()
            if title:
                rendered_attrs.append(f'title="{html.escape(title, quote=True)}"')
            if attr_map.get("target", "").strip() == "_blank" and safe_href:
                rendered_attrs.append('target="_blank"')
                rendered_attrs.append('rel="noopener noreferrer"')
        elif tag_l in ("code", "pre"):
            cls = attr_map.get("class", "").strip()
            if cls and _SAFE_CLASS_RE.match(cls):
                rendered_attrs.append(f'class="{html.escape(cls, quote=True)}"')

        attr_str = (" " + " ".join(rendered_attrs)) if rendered_attrs else ""
        self.parts.append(f"<{tag_l}{attr_str}>")
        self._open_tags.append(tag_l)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = _CANONICAL_TAG_MAP.get(tag.lower(), tag.lower())
        if self._drop_stack or tag_l in _DROP_CONTENT_TAGS:
            return
        self.handle_starttag(tag, attrs)
        if tag_l in ALLOWED_TAGS and tag_l not in _VOID_TAGS and self._open_tags and self._open_tags[-1] == tag_l:
            self._open_tags.pop()
            self.parts.append(f"</{tag_l}>")

    def handle_endtag(self, tag: str) -> None:
        tag_l = _CANONICAL_TAG_MAP.get(tag.lower(), tag.lower())
        if self._drop_stack:
            for idx in range(len(self._drop_stack) - 1, -1, -1):
                if self._drop_stack[idx] == tag_l:
                    del self._drop_stack[idx:]
                    break
            return
        if tag_l not in ALLOWED_TAGS or tag_l in _VOID_TAGS:
            return
        for idx in range(len(self._open_tags) - 1, -1, -1):
            if self._open_tags[idx] == tag_l:
                while len(self._open_tags) > idx:
                    closing = self._open_tags.pop()
                    self.parts.append(f"</{closing}>")
                break

    def handle_data(self, data: str) -> None:
        if self._drop_stack:
            return
        self.parts.append(html.escape(data, quote=False))

    def handle_comment(self, data: str) -> None:
        return

    def finalize(self) -> str:
        while self._open_tags:
            closing = self._open_tags.pop()
            self.parts.append(f"</{closing}>")
        return "".join(self.parts).strip()


def sanitize_rich_html(raw_html: str) -> str:
    """Strictly sanitize HTML against XSS while preserving rich-text formatting, links, and safe images."""
    if not raw_html:
        return ""
    parser = _SanitizingHTMLParser()
    parser.feed(raw_html)
    parser.close()
    return parser.finalize()


def _looks_like_full_html(raw: str) -> bool:
    stripped = raw.lstrip()
    return stripped.startswith(
        (
            "<p>",
            "<p ",
            "<div>",
            "<div ",
            "<h1",
            "<h2",
            "<h3",
            "<h4",
            "<h5",
            "<h6",
            "<ul>",
            "<ul ",
            "<ol>",
            "<ol ",
            "<blockquote>",
            "<blockquote ",
            "<pre>",
            "<pre ",
            "<hr",
            "<img ",
            "<img>",
            "<br",
        )
    )


def _render_inline_markdown_fallback(text: str) -> str:
    """Convert inline Markdown spans (`code`, images, links, **bold**, *italic*, ~~strike~~)."""
    placeholders: list[str] = []

    def _stash(fragment: str) -> str:
        token = f"\x00MD{len(placeholders)}\x00"
        placeholders.append(fragment)
        return token

    out = re.sub(
        r"`([^`\n]+)`",
        lambda m: _stash(f"<code>{html.escape(m.group(1), quote=False)}</code>"),
        text,
    )
    out = re.sub(
        r"!\[([^\]]*)\]\(([^)\s]+)\)",
        lambda m: _stash(
            f'<img src="{html.escape(m.group(2), quote=True)}" alt="{html.escape(m.group(1), quote=True)}" />'
        ),
        out,
    )
    out = re.sub(
        r"\[([^\]]+)\]\(([^)\s]+)\)",
        lambda m: _stash(f'<a href="{html.escape(m.group(2), quote=True)}">{html.escape(m.group(1), quote=False)}</a>'),
        out,
    )
    out = re.sub(r"\*\*([^\n*]+?)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"~~([^\n~]+?)~~", r"<s>\1</s>", out)
    out = re.sub(r"(?<!\*)\*([^\n*]+?)\*(?!\*)", r"<em>\1</em>", out)
    for idx, fragment in enumerate(placeholders):
        out = out.replace(f"\x00MD{idx}\x00", fragment)
    return out


def _fallback_markdown_to_html(raw: str) -> str:
    """Stdlib-only Markdown fallback used when markdown-it-py is not installed."""
    lines = raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[str] = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        if stripped.startswith("```"):
            code_lines: list[str] = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1
            blocks.append(f"<pre><code>{html.escape(chr(10).join(code_lines), quote=False)}</code></pre>")
            continue
        h_match = re.match(r"^(#{1,6})\s+(.+)$", stripped)
        if h_match:
            lvl = len(h_match.group(1))
            blocks.append(f"<h{lvl}>{_render_inline_markdown_fallback(h_match.group(2).strip())}</h{lvl}>")
            i += 1
            continue
        if stripped.startswith(">"):
            quote_lines: list[str] = []
            while i < n and lines[i].strip().startswith(">"):
                quote_lines.append(re.sub(r"^>\s?", "", lines[i].strip()))
                i += 1
            blocks.append(f"<blockquote><p>{'<br />'.join(_render_inline_markdown_fallback(q) for q in quote_lines)}</p></blockquote>")
            continue
        if re.match(r"^[-*]\s+", stripped):
            items: list[str] = []
            while i < n and re.match(r"^[-*]\s+", lines[i].strip()):
                item_text = re.sub(r"^[-*]\s+", "", lines[i].strip())
                items.append(f"<li>{_render_inline_markdown_fallback(item_text)}</li>")
                i += 1
            blocks.append(f"<ul>{''.join(items)}</ul>")
            continue
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and re.match(r"^\d+\.\s+", lines[i].strip()):
                item_text = re.sub(r"^\d+\.\s+", "", lines[i].strip())
                items.append(f"<li>{_render_inline_markdown_fallback(item_text)}</li>")
                i += 1
            blocks.append(f"<ol>{''.join(items)}</ol>")
            continue
        para_lines: list[str] = []
        while (
            i < n
            and lines[i].strip()
            and not lines[i].strip().startswith(("```", ">"))
            and not re.match(r"^#{1,6}\s+.+$", lines[i].strip())
            and not re.match(r"^[-*]\s+", lines[i].strip())
            and not re.match(r"^\d+\.\s+", lines[i].strip())
        ):
            para_lines.append(_render_inline_markdown_fallback(lines[i]))
            i += 1
        blocks.append(f"<p>{'<br />'.join(para_lines)}</p>")
    return "\n".join(blocks)


def markdown_or_html_to_safe_html(raw: str) -> str:
    """Convert Markdown (with inline HTML support) or HTML to canonical sanitized HTML."""
    if not raw or not isinstance(raw, str):
        return ""
    if _looks_like_full_html(raw):
        return sanitize_rich_html(raw)
    if _MD_ENGINE is not None:
        rendered = _MD_ENGINE.render(raw)
    else:
        rendered = _fallback_markdown_to_html(raw)
    return sanitize_rich_html(rendered)


class _TextAndImageExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.chunks: list[str] = []
        self.images: list[dict[str, Any]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs if k}
        if tag_l == "br":
            self.chunks.append("\n")
        elif tag_l in _BLOCK_TAGS:
            if self.chunks and not self.chunks[-1].endswith((" ", "\n")):
                self.chunks.append("\n")
        elif tag_l == "img":
            src = attr_map.get("src", "").strip()
            alt = attr_map.get("alt", "")
            m_asset = _ASSET_PATH_RE.match(src)
            if m_asset:
                kind = "asset"
                asset_id: str | None = m_asset.group(1)
            elif src.lower().startswith("data:image/"):
                kind = "data_uri"
                asset_id = None
            else:
                kind = "url"
                asset_id = None
            self.images.append(
                {
                    "src": src,
                    "alt": alt,
                    "kind": kind,
                    "asset_id": asset_id,
                }
            )

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in _BLOCK_TAGS and self.chunks and not self.chunks[-1].endswith((" ", "\n")):
            self.chunks.append("\n")

    def handle_data(self, data: str) -> None:
        self.chunks.append(data)


def extract_visible_text_and_images(sanitized_html: str) -> tuple[str, list[dict[str, Any]]]:
    """Extract normalized visible plain text and image metadata list from sanitized HTML."""
    parser = _TextAndImageExtractor()
    parser.feed(sanitized_html or "")
    parser.close()
    raw_text = "".join(parser.chunks).replace("\xa0", " ").replace("\u200b", "")
    lines = [" ".join(line.split()) for line in raw_text.splitlines()]
    visible_text = "\n".join(line for line in lines if line).strip()
    return visible_text, parser.images


def has_meaningful_rich_content(sanitized_html: str) -> bool:
    """Return True iff visible plain text is non-empty or at least one valid image is present."""
    visible_text, images = extract_visible_text_and_images(sanitized_html)
    return bool(visible_text.replace("\xa0", " ").replace("\u200b", "").strip() or len(images) > 0)


def validate_mandatory_rich_text(
    raw: str | None,
    field_label: str = "Description",
    *,
    allow_markdown: bool = True,
) -> tuple[str, str, list[dict[str, Any]]]:
    """Normalize, sanitize, and validate non-empty rich text; return (html, search_text, images)."""
    if raw is None or not isinstance(raw, str):
        raise ValidationError(f"{field_label} is required and cannot be empty.")
    sanitized = markdown_or_html_to_safe_html(raw) if allow_markdown else sanitize_rich_html(raw)
    if not has_meaningful_rich_content(sanitized):
        raise ValidationError(
            f"{field_label} cannot be empty, whitespace-only, or empty markup without text or images."
        )
    visible_text, images = extract_visible_text_and_images(sanitized)
    alt_parts = [img["alt"].strip() for img in images if img.get("alt", "").strip()]
    search_text = " ".join(part for part in [visible_text, *alt_parts] if part).strip()
    return sanitized, search_text, images


_IDE_ENV_INDICATORS: tuple[tuple[str, str], ...] = (
    ("ANTIGRAVITY_AGENT", "antigravity"),
    ("ANTIGRAVITY_SESSION", "antigravity"),
    ("ANTIGRAVITY_CONVERSATION_ID", "antigravity"),
    ("CLAUDECODE", "claude-code"),
    ("CLAUDE_CODE_ENTRYPOINT", "claude-code"),
    ("CURSOR_AGENT", "cursor"),
    ("CURSOR_TRACE_ID", "cursor"),
    ("WINDSURF_SESSION", "windsurf"),
    ("CODEX_CI", "codex"),
    ("CODEX_THREAD_ID", "codex"),
    ("AIDER_MODEL", "aider"),
    ("CLINE_ACTIVE", "cline"),
    ("ROO_CODE_SESSION", "roo-code"),
    ("OPENCODE", "opencode"),
)


def detect_caller_surface(
    *,
    stdout_isatty: bool | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Detect whether output is being viewed in an Agentic IDE, interactive terminal TTY, or piped stdout."""
    env_map = env if env is not None else os.environ
    for var_name, host_name in _IDE_ENV_INDICATORS:
        if str(env_map.get(var_name, "")).strip():
            return {
                "surface": "ide",
                "recommended_display": "ide",
                "osc8_supported": False,
                "detected_host": host_name,
            }

    if stdout_isatty is None:
        try:
            is_tty = bool(sys.stdout.isatty())
        except Exception:
            is_tty = False
    else:
        is_tty = bool(stdout_isatty)

    no_color_or_dumb = str(env_map.get("TERM", "")).strip().lower() == "dumb"
    osc8_ok = bool(is_tty and not no_color_or_dumb)
    return {
        "surface": "tty" if is_tty else "pipe",
        "recommended_display": "cli",
        "osc8_supported": osc8_ok,
        "detected_host": str(env_map.get("TERM_PROGRAM", "")).strip() or None,
    }


def format_osc8_link(url: str, label: str) -> str:
    """Wrap label in an ANSI OSC-8 terminal hyperlink (`ESC ] 8 ; ; url ESC \\ label ESC ] 8 ; ; ESC \\`)."""
    clean_url = url.replace("\x1b", "").replace("\x07", "")
    return f"\x1b]8;;{clean_url}\x1b\\{label}\x1b]8;;\x1b\\"


class _CliRichRenderer(HTMLParser):
    def __init__(
        self,
        *,
        media_map: dict[str, dict[str, Any]] | None = None,
        display_mode: str = "cli",
        osc8: bool = False,
    ) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self._list_stack: list[tuple[str, int]] = []
        self._in_pre = False
        self._link_href: str | None = None
        self._in_blockquote = False
        self._blockquote_started = False
        self._bq_after_br = False
        self._media_map: dict[str, dict[str, Any]] = media_map or {}
        self._display_mode = display_mode
        self._osc8 = osc8

    def _ensure_blank_line(self) -> None:
        joined = "".join(self.out)
        if not joined:
            return
        if not joined.endswith("\n\n"):
            if joined.endswith("\n"):
                self.out.append("\n")
            else:
                self.out.append("\n\n")

    def _ensure_newline(self) -> None:
        joined = "".join(self.out)
        if joined and not joined.endswith("\n"):
            self.out.append("\n")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs if k}
        if tag_l in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._ensure_blank_line()
            level = int(tag_l[1])
            self.out.append("#" * level + " ")
        elif tag_l in ("p", "div"):
            if self._list_stack:
                return
            if self._in_blockquote:
                if self._blockquote_started:
                    self._ensure_newline()
                    self.out.append("> ")
                return
            self._ensure_blank_line()
        elif tag_l == "br":
            if self._in_blockquote:
                self.out.append("\n> ")
                self._blockquote_started = True
                self._bq_after_br = True
            else:
                self.out.append("\n")
        elif tag_l == "hr":
            self._ensure_blank_line()
            self.out.append("---\n\n")
        elif tag_l in ("strong", "b"):
            self.out.append("**")
        elif tag_l in ("em", "i"):
            self.out.append("*")
        elif tag_l == "u":
            self.out.append("__")
        elif tag_l in ("s", "del", "strike"):
            self.out.append("~~")
        elif tag_l == "pre":
            self._ensure_blank_line()
            self._in_pre = True
            self.out.append("```\n")
        elif tag_l == "code":
            if not self._in_pre:
                self.out.append("`")
        elif tag_l == "blockquote":
            self._ensure_blank_line()
            self._in_blockquote = True
            self._blockquote_started = False
            self._bq_after_br = False
            self.out.append("> ")
        elif tag_l == "ul":
            self._ensure_newline()
            self._list_stack.append(("ul", 0))
        elif tag_l == "ol":
            self._ensure_newline()
            self._list_stack.append(("ol", 0))
        elif tag_l == "li":
            self._ensure_newline()
            indent = "  " * max(0, len(self._list_stack) - 1)
            if self._list_stack:
                kind, count = self._list_stack[-1]
                count += 1
                self._list_stack[-1] = (kind, count)
                prefix = f"{count}. " if kind == "ol" else "- "
            else:
                prefix = "- "
            self.out.append(f"{indent}{prefix}")
        elif tag_l == "a":
            self._link_href = attr_map.get("href", "").strip() or None
        elif tag_l == "img":
            src = attr_map.get("src", "").strip()
            alt = attr_map.get("alt", "").strip()
            media = self._media_map.get(src)
            if media is None and src.startswith("/api/assets/"):
                aid_key = src.removeprefix("/api/assets/").split("?", 1)[0].split("#", 1)[0].strip()
                media = self._media_map.get(aid_key)
            if media is not None:
                label = alt or str(media.get("alt") or "").strip() or str(media.get("asset_id") or "image")
                file_url = str(media.get("file_url") or "").strip()
                http_url = str(media.get("http_url") or "").strip()
                aid = str(media.get("asset_id") or "").strip()
                primary_url = file_url or http_url or src
                if self._display_mode in ("markdown", "ide"):
                    parts = [
                        f"![{label}]({primary_url})",
                        f"[View image: {label}]({primary_url})",
                        f"[Image: {label} ({primary_url})]",
                    ]
                    if http_url and http_url != primary_url:
                        parts.append(f"([Web UI]({http_url}))")
                    self.out.append(" ".join(parts))
                elif self._osc8 and primary_url:
                    clickable = format_osc8_link(primary_url, f"Open image: {label}")
                    extra_parts: list[str] = [f"[Image: {label} ({primary_url}) | {clickable}"]
                    if http_url and http_url != primary_url:
                        extra_parts.append(f"| Web: {format_osc8_link(http_url, http_url)}")
                    if aid:
                        extra_parts.append(f"| or run: itrack.py asset open {aid}")
                    self.out.append(" ".join(extra_parts) + "]")
                else:
                    extra_parts = [f"[Image: {label} ({primary_url}"]
                    if http_url and http_url != primary_url:
                        extra_parts.append(f"| Web: {http_url}")
                    if aid:
                        extra_parts.append(f"| open: itrack.py asset open {aid}")
                    self.out.append(" ".join(extra_parts) + ")]")
            else:
                if alt:
                    self.out.append(f"[Image: {alt} ({src})]")
                else:
                    self.out.append(f"[Image: ({src})]")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "div"):
            if not self._list_stack and not self._in_blockquote:
                self._ensure_blank_line()
            elif self._in_blockquote and not self._list_stack:
                self._blockquote_started = True
        elif tag_l in ("strong", "b"):
            self.out.append("**")
        elif tag_l in ("em", "i"):
            self.out.append("*")
        elif tag_l == "u":
            self.out.append("__")
        elif tag_l in ("s", "del", "strike"):
            self.out.append("~~")
        elif tag_l == "pre":
            if self._in_pre:
                self._ensure_newline()
                self.out.append("```\n\n")
                self._in_pre = False
        elif tag_l == "code":
            if not self._in_pre:
                self.out.append("`")
        elif tag_l == "blockquote":
            self._in_blockquote = False
            self._blockquote_started = False
            self._bq_after_br = False
            self._ensure_blank_line()
        elif tag_l in ("ul", "ol"):
            if self._list_stack:
                self._list_stack.pop()
            self._ensure_newline()
        elif tag_l == "li":
            self._ensure_newline()
        elif tag_l == "a":
            if self._link_href:
                self.out.append(f" <{self._link_href}>")
            self._link_href = None

    def handle_data(self, data: str) -> None:
        if self._in_pre:
            self.out.append(data)
        elif self._in_blockquote:
            if not data.strip() and "\n" in data:
                return
            if self._bq_after_br and data.startswith("\n"):
                data = data[1:]
            self._bq_after_br = False
            if data:
                self._blockquote_started = True
            self.out.append(data.replace("\n", "\n> "))
        else:
            self.out.append(data)


def render_rich_html_for_cli(
    sanitized_html: str,
    *,
    media_items: Sequence[dict[str, Any]] | None = None,
    display_mode: str = "cli",
    osc8: bool = False,
) -> str:
    """Render sanitized rich HTML into legible CLI/Markdown/IDE text preserving links and clickable images."""
    if not sanitized_html:
        return ""
    media_map: dict[str, dict[str, Any]] = {}
    if media_items:
        for item in media_items:
            if not isinstance(item, dict):
                continue
            src = str(item.get("src") or "").strip()
            aid = str(item.get("asset_id") or "").strip()
            if src:
                media_map[src] = item
            if aid:
                media_map[aid] = item
                media_map[f"/api/assets/{aid}"] = item
    parser = _CliRichRenderer(media_map=media_map, display_mode=display_mode, osc8=osc8)
    parser.feed(sanitized_html)
    parser.close()
    text = "".join(parser.out)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
