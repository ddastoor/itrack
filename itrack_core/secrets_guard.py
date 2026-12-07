"""Zero-dependency pre-write Secret / Credential Leak Guard (DLP) for iTrack (#1).

Because `./itrack-issues/` is checked into host Git repositories, iTrack scans
issue summaries, descriptions, comments, verification excerpts, and UTF-8 text
attachments for high-confidence credentials/API keys/private keys before writing.
"""

from __future__ import annotations

import re
from typing import Any

from .models import ValidationError

# High-confidence secret detectors tuned for near-zero false positives on normal code/issues.
SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{30,}|github_pat_[A-Za-z0-9_]{40,})\b")),
    ("gitlab_pat", re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}\b")),
    ("anthropic_api_key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}\b")),
    ("stripe_secret_key", re.compile(r"\bsk_(?:live|test)_[A-Za-z0-9]{20,}\b")),
    ("openai_api_key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{28,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{16,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    (
        "private_key_pem",
        re.compile(
            r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY-----"
            r"(?:[\s\S]*?-----END (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY-----)?",
        ),
    ),
    (
        "database_url_password",
        re.compile(r"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqp)://[^:\s/@]+:[^@\s/]{6,}@[^\s\"'<>]+"),
    ),
    (
        "bearer_jwt",
        re.compile(r"\bBearer\s+eyJ[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,}\b"),
    ),
)


def _mask_secret(raw: str) -> str:
    if len(raw) <= 10:
        return "****"
    return f"{raw[:4]}****...{raw[-4:]}"


def scan_text_for_secrets(text: str | None, *, field: str = "text") -> list[dict[str, Any]]:
    """Detect high-confidence secrets in `text`, returning masked findings (never raw secrets)."""
    if not text:
        return []
    findings: list[dict[str, Any]] = []
    seen_spans: set[tuple[int, int]] = set()
    for kind, pattern in SECRET_PATTERNS:
        for match in pattern.finditer(text):
            span = (match.start(), match.end())
            if any(not (span[1] <= s or span[0] >= e) for s, e in seen_spans):
                continue
            seen_spans.add(span)
            findings.append(
                {
                    "kind": kind,
                    "label": kind,
                    "field": field,
                    "source": field,
                    "masked": _mask_secret(match.group(0)),
                    "preview": _mask_secret(match.group(0)),
                    "start": match.start(),
                    "end": match.end(),
                }
            )
    return findings


def redact_secrets_in_text(text: str) -> tuple[str, list[dict[str, Any]]]:
    """Replace all detected high-confidence secrets with `[REDACTED:<KIND>]`."""
    if not text:
        return text, []
    findings = scan_text_for_secrets(text)
    if not findings:
        return text, []
    # Apply replacements from right to left so offsets stay valid
    ordered = sorted(findings, key=lambda f: int(f["start"]), reverse=True)
    redacted = text
    for f in ordered:
        s = int(f["start"])
        e = int(f["end"])
        redacted = redacted[:s] + f"[REDACTED:{f['kind']}]" + redacted[e:]
    return redacted, findings


def enforce_secrets_policy(
    fields: dict[str, str | None],
    *,
    allow_secrets: bool = False,
    redact_secrets: bool = False,
) -> tuple[dict[str, str | None], list[dict[str, Any]]]:
    """Scan `fields` for secrets.

    - Default (`allow_secrets=False, redact_secrets=False`): raises `ValidationError(code='secret_detected')`.
    - `redact_secrets=True`: masks matched tokens with `[REDACTED:<KIND>]` and returns updated fields + findings.
    - `allow_secrets=True`: allows content through untouched and returns findings for transparency.
    """
    all_findings: list[dict[str, Any]] = []
    out_fields: dict[str, str | None] = dict(fields)

    for fname, val in fields.items():
        if not val:
            continue
        if redact_secrets:
            clean_val, fnds = redact_secrets_in_text(val)
            out_fields[fname] = clean_val
            for f in fnds:
                f["field"] = fname
            all_findings.extend(fnds)
        else:
            fnds = scan_text_for_secrets(val, field=fname)
            all_findings.extend(fnds)

    if all_findings and not allow_secrets and not redact_secrets:
        summary_list = ", ".join(f"{f['kind']} in {f['field']} ({f['masked']})" for f in all_findings[:4])
        extra = f" (+{len(all_findings) - 4} more)" if len(all_findings) > 4 else ""
        raise ValidationError(
            f"Secret/credential leak blocked ({len(all_findings)} finding(s)): {summary_list}{extra}. "
            "Remove the secret, pass --redact-secrets to auto-mask it, or pass --allow-secrets to override.",
            code="secret_detected",
        )
    return out_fields, all_findings


def scan_workspace_for_secrets(store: Any) -> dict[str, Any]:
    """Audit all existing issues, comments, checklists, verifications, reviews, and text attachments for secrets."""
    findings: list[dict[str, Any]] = []
    issue_count = 0
    comment_count = 0
    checklist_count = 0
    verification_count = 0
    review_count = 0
    attachment_count = 0

    with store._lock:
        cur = store._conn.cursor()

        for row in cur.execute(
            "SELECT number, summary, description, description_text FROM issues ORDER BY number ASC;"
        ).fetchall():
            issue_count += 1
            num = int(row["number"])
            seen_issue_tokens: set[tuple[str, str]] = set()
            for fld in ("summary", "description_text", "description"):
                for f in scan_text_for_secrets(str(row[fld] or ""), field=fld):
                    sig = (str(f["kind"]), str(f["masked"]))
                    if fld == "description" and sig in seen_issue_tokens:
                        continue
                    seen_issue_tokens.add(sig)
                    findings.append({"entity": "issue", "issue_number": num, "display_id": f"#{num}", **f})

        for row in cur.execute(
            "SELECT id, issue_number, body, body_text FROM comments ORDER BY id ASC;"
        ).fetchall():
            comment_count += 1
            seen_cmt_tokens: set[tuple[str, str]] = set()
            for fld, label_fld in (("body_text", "comment"), ("body", "comment.html")):
                for f in scan_text_for_secrets(str(row[fld] or ""), field=label_fld):
                    sig = (str(f["kind"]), str(f["masked"]))
                    if fld == "body" and sig in seen_cmt_tokens:
                        continue
                    seen_cmt_tokens.add(sig)
                    findings.append(
                        {
                            "entity": "comment",
                            "issue_number": int(row["issue_number"]),
                            "comment_id": int(row["id"]),
                            "display_id": f"#{int(row['issue_number'])} C-{int(row['id'])}",
                            **f,
                        }
                    )

        for row in cur.execute(
            "SELECT id, issue_number, title FROM issue_checklists ORDER BY id ASC;"
        ).fetchall():
            checklist_count += 1
            for f in scan_text_for_secrets(str(row["title"] or ""), field="checklist"):
                findings.append(
                    {
                        "entity": "checklist",
                        "issue_number": int(row["issue_number"]),
                        "display_id": f"#{int(row['issue_number'])} CL-{int(row['id'])}",
                        **f,
                    }
                )

        for row in cur.execute(
            "SELECT id, issue_number, command, excerpt FROM issue_verifications ORDER BY id ASC;"
        ).fetchall():
            verification_count += 1
            for fld in ("command", "excerpt"):
                for f in scan_text_for_secrets(str(row[fld] or ""), field=f"verification.{fld}"):
                    findings.append(
                        {
                            "entity": "verification",
                            "issue_number": int(row["issue_number"]),
                            "display_id": f"#{int(row['issue_number'])} V-{int(row['id'])}",
                            **f,
                        }
                    )

        for row in cur.execute(
            "SELECT id, issue_number, note FROM issue_reviews ORDER BY id ASC;"
        ).fetchall():
            review_count += 1
            for f in scan_text_for_secrets(str(row["note"] or ""), field="review"):
                findings.append(
                    {
                        "entity": "review",
                        "issue_number": int(row["issue_number"]),
                        "display_id": f"#{int(row['issue_number'])} R-{int(row['id'])}",
                        **f,
                    }
                )

        for row in cur.execute(
            "SELECT ia.id, ia.issue_number, ia.filename, ia.description, ia.asset_id, a.mime_type "
            "FROM issue_attachments ia JOIN assets a ON a.asset_id = ia.asset_id ORDER BY ia.id ASC;"
        ).fetchall():
            attachment_count += 1
            for f in scan_text_for_secrets(str(row["description"] or ""), field="attachment.description"):
                findings.append(
                    {
                        "entity": "attachment",
                        "issue_number": int(row["issue_number"]),
                        "display_id": f"#{int(row['issue_number'])} {row['filename']}",
                        **f,
                    }
                )
            mime = str(row["mime_type"] or "").lower()
            if not mime.startswith(("image/", "audio/", "video/", "font/")):
                fp = store._assets_dir / str(row["asset_id"])
                if fp.is_file() and fp.stat().st_size <= 512 * 1024:
                    try:
                        raw_bytes = fp.read_bytes()
                        if b"\x00" not in raw_bytes:
                            txt = raw_bytes.decode("utf-8")
                            for f in scan_text_for_secrets(txt, field=f"attachment:{row['filename']}"):
                                findings.append(
                                    {
                                        "entity": "attachment",
                                        "issue_number": int(row["issue_number"]),
                                        "display_id": f"#{int(row['issue_number'])} {row['filename']}",
                                        **f,
                                    }
                                )
                    except (OSError, UnicodeDecodeError):
                        pass

    scanned_entities = (
        issue_count + comment_count + checklist_count + verification_count + review_count + attachment_count
    )
    return {
        "ok": True,
        "clean": len(findings) == 0,
        "finding_count": len(findings),
        "findings_count": len(findings),
        "scanned_entities": scanned_entities,
        "scanned": {
            "issues": issue_count,
            "comments": comment_count,
            "checklists": checklist_count,
            "verifications": verification_count,
            "reviews": review_count,
            "attachments": attachment_count,
            "total": scanned_entities,
        },
        "findings": findings,
    }
