"""Zero-dependency unified full-workspace search engine for iTrack.

Supports:
- GitHub/Linear-style query DSL qualifiers (status:, type:, priority:, label:,
  assignee:, reporter:, milestone:, tag:, scope:, sha:/commit:, review:, verify:,
  has:, is:, created:, updated:, due:, in:, entity:, sort:, plus -negations)
- Exact quoted phrases ("..."), boolean OR, term negation (-term), and inline /regex/
- Explicit --regex and --fuzzy typo-tolerant matching + automatic 'Did you mean?' suggestions
- Multi-entity indexing & hit attribution (issue, comment, checklist, commit,
  verification, review, attachment) with centered highlighted snippet excerpts
- Weighted BM25 + field/exact-ID/SHA/phrase/recency relevance ranking + --explain
- Live facet counts over the full matched set
- Token-budgeted --compact --max-tokens Markdown output for AI agents
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
import datetime as dt
import difflib
import json
import math
import re
from typing import Any

from .models import (
    DONE_STATUSES,
    PRIORITY_SORT_RANK,
    SEARCH_SORT_ALIASES,
    SINGLETON_REPO_TYPE,
    STATUS_SORT_RANK,
    VALID_COMMENT_TAGS,
    VALID_ISSUE_TYPES,
    VALID_PRIORITIES,
    VALID_REVIEW_STATES,
    VALID_SEARCH_ENTITIES,
    VALID_SEARCH_FIELDS,
    VALID_SEARCH_MODES,
    VALID_SEARCH_SORTS,
    VALID_STATUSES,
    VALID_VERIFICATION_STATUSES,
    ValidationError,
    file_scopes_overlap,
    normalize_file_scopes,
    parse_duration_seconds,
    utc_now_iso,
    validate_enum,
)

# Column order in issues_fts:
# 0: issue_number (UNINDEXED), 1: number_text, 2: summary, 3: description_text,
# 4: comments_text, 5: attachments_text, 6: checklist_text, 7: labels_text,
# 8: scopes_text, 9: commits_text, 10: verifications_text, 11: reviews_text, 12: meta_text
_FTS_BM25_WEIGHTS = "5.0, 6.0, 2.5, 1.8, 1.2, 2.0, 3.5, 3.0, 1.8, 1.4, 1.4, 1.2"

_FIELD_WEIGHTS: dict[str, float] = {
    "number": 8.0,
    "summary": 6.0,
    "labels": 4.0,
    "scopes": 3.5,
    "description": 2.5,
    "checklist": 2.2,
    "comments": 2.0,
    "commits": 2.0,
    "verifications": 1.6,
    "reviews": 1.5,
    "attachments": 1.4,
    "milestone": 1.8,
    "assignee": 1.4,
    "reporter": 1.2,
    "remote": 1.6,
}

_FIELD_TO_ENTITY: dict[str, str] = {
    "number": "issue",
    "summary": "issue",
    "description": "issue",
    "labels": "issue",
    "scopes": "issue",
    "milestone": "issue",
    "assignee": "issue",
    "reporter": "issue",
    "remote": "issue",
    "comments": "comment",
    "checklist": "checklist",
    "commits": "commit",
    "verifications": "verification",
    "reviews": "review",
    "attachments": "attachment",
}

_FIELD_ALIASES: dict[str, str] = {
    "summary": "summary",
    "title": "summary",
    "desc": "description",
    "description": "description",
    "body": "description",
    "comment": "comments",
    "comments": "comments",
    "checklist": "checklist",
    "checklists": "checklist",
    "label": "labels",
    "labels": "labels",
    "scope": "scopes",
    "scopes": "scopes",
    "commit": "commits",
    "commits": "commits",
    "verify": "verifications",
    "verification": "verifications",
    "verifications": "verifications",
    "review": "reviews",
    "reviews": "reviews",
    "attachment": "attachments",
    "attachments": "attachments",
    "file": "attachments",
    "files": "attachments",
    "milestone": "milestone",
    "assignee": "assignee",
    "reporter": "reporter",
}

_ENTITY_ALIASES: dict[str, str] = {
    "issue": "issue",
    "issues": "issue",
    "comment": "comment",
    "comments": "comment",
    "checklist": "checklist",
    "checklists": "checklist",
    "commit": "commit",
    "commits": "commit",
    "verify": "verification",
    "verification": "verification",
    "verifications": "verification",
    "review": "review",
    "reviews": "review",
    "attachment": "attachment",
    "attachments": "attachment",
}

_KNOWN_QUALIFIERS: frozenset[str] = frozenset(
    {
        "status",
        "type",
        "priority",
        "label",
        "labels",
        "assignee",
        "reporter",
        "milestone",
        "tag",
        "tags",
        "scope",
        "sha",
        "commit",
        "review",
        "verify",
        "has",
        "is",
        "created",
        "updated",
        "due",
        "in",
        "entity",
        "sort",
    }
)

_TOKEN_RE = re.compile(
    r"""
    (?P<neg_quote>-"[^"]+")
    |(?P<quote>"[^"]+")
    |(?P<regex>(?<!\S)/(?:\\/|[^/\s])+/i?(?=\s|$))
    |(?P<qual_quote>-?[A-Za-z_]+:"[^"]+")
    |(?P<word>\S+)
    """,
    re.VERBOSE,
)

_WORD_TOKEN_RE = re.compile(r"[A-Za-z0-9_#./-]+")
_ALNUM_WORD_RE = re.compile(r"[A-Za-z0-9_]+")
_DATE_COMP_RE = re.compile(r"^(>=|<=|>|<)?(.+)$")
_ISO_PREFIX_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

SEARCH_SYNTAX_GUIDE: dict[str, Any] = {
    "modes": list(VALID_SEARCH_MODES),
    "entities": list(VALID_SEARCH_ENTITIES),
    "fields": list(VALID_SEARCH_FIELDS),
    "sorts": list(VALID_SEARCH_SORTS),
    "operators": [
        {"syntax": '"exact phrase"', "description": "Match exact phrase across indexed text."},
        {"syntax": "termA OR termB", "description": "Match either term or clause."},
        {"syntax": "-term / -status:closed", "description": "Exclude issues matching a term or qualifier."},
        {"syntax": "/pattern/ or --regex", "description": "Match Python regular expression across text, commits, SHAs, and logs."},
        {"syntax": "--fuzzy", "description": "Enable typo-tolerant token expansion (auto 'Did you mean?' runs on 0 hits)."},
    ],
    "qualifiers": [
        {"key": "status:", "examples": ["status:open", "status:in_progress,in_review", "-status:closed"], "description": "Filter by workflow status."},
        {"key": "type:", "examples": ["type:bug", "type:feature,improvement", "type:repo", "-type:todo"], "description": "Filter by issue type (including singleton repo log)."},
        {"key": "priority:", "examples": ["priority:high,critical", "-priority:low"], "description": "Filter by priority level."},
        {"key": "label:", "examples": ["label:auth", "label:ui,parity", "-label:wontfix"], "description": "Filter by attached label."},
        {"key": "assignee:", "examples": ["assignee:me", "assignee:alice", "assignee:none"], "description": "Filter by assignee (supports 'me' and 'none')."},
        {"key": "reporter:", "examples": ["reporter:alice"], "description": "Filter by reporter."},
        {"key": "milestone:", "examples": ["milestone:v2.1.0", "milestone:none"], "description": "Filter by milestone."},
        {"key": "tag:", "examples": ["tag:decision", "tag:caveat,blocker", "tag:release"], "description": "Filter issues with comments carrying typed tags."},
        {"key": "scope:", "examples": ["scope:src/auth/*", "scope:itrack_core/storage.py"], "description": "Match issues whose declared file scopes overlap this path/glob."},
        {"key": "sha:/commit:", "examples": ["sha:a2761be", "commit:deadbee"], "description": "Match linked Git commit SHA or comment commit SHA prefix."},
        {"key": "review:", "examples": ["review:pending", "review:approved", "review:changes_requested", "review:none"], "description": "Filter by Review Gate state."},
        {"key": "verify:", "examples": ["verify:passed", "verify:failed", "verify:none"], "description": "Filter by latest Verification Ledger outcome."},
        {"key": "has:", "examples": ["has:comments", "has:checklist", "has:verifications", "has:commits", "has:attachments", "has:review", "has:scopes", "has:due"], "description": "Require presence (or -has: absence) of sub-entities."},
        {"key": "is:", "examples": ["is:open", "is:closed", "is:ready", "is:blocked", "is:stale", "is:unassigned", "is:archived", "is:repo", "is:todo", "is:verified"], "description": "Boolean state shortcuts (supports -is: negation)."},
        {"key": "created:/updated:/due:", "examples": ["created:>7d", "updated:>24h", "updated:>=2026-01-01", "due:<7d"], "description": "Relative duration or ISO date comparisons."},
        {"key": "in:", "examples": ["in:summary", "in:comments", "in:checklist,commits", "in:verifications"], "description": "Restrict text matching to specific fields."},
        {"key": "entity:", "examples": ["entity:comment", "entity:commit,verification"], "description": "Restrict returned hits/matching to specific entity types."},
        {"key": "sort:", "examples": ["sort:relevance", "sort:updated", "sort:priority", "sort:number"], "description": "Override result ordering."},
    ],
}


@dataclass
class SearchTerm:
    text: str
    is_phrase: bool = False
    is_regex: bool = False
    case_sensitive: bool = False


@dataclass
class DatePredicate:
    field: str  # created_at | updated_at | due_date
    op: str  # >, >=, <, <=, =
    iso_value: str
    raw: str
    negated: bool = False


@dataclass
class ParsedSearchQuery:
    raw: str
    or_groups: list[list[SearchTerm]] = field(default_factory=list)
    negated_terms: list[SearchTerm] = field(default_factory=list)
    statuses: set[str] = field(default_factory=set)
    neg_statuses: set[str] = field(default_factory=set)
    types: set[str] = field(default_factory=set)
    neg_types: set[str] = field(default_factory=set)
    priorities: set[str] = field(default_factory=set)
    neg_priorities: set[str] = field(default_factory=set)
    labels: set[str] = field(default_factory=set)
    neg_labels: set[str] = field(default_factory=set)
    assignees: set[str] = field(default_factory=set)
    neg_assignees: set[str] = field(default_factory=set)
    reporters: set[str] = field(default_factory=set)
    neg_reporters: set[str] = field(default_factory=set)
    milestones: set[str] = field(default_factory=set)
    neg_milestones: set[str] = field(default_factory=set)
    tags: set[str] = field(default_factory=set)
    neg_tags: set[str] = field(default_factory=set)
    scopes: list[str] = field(default_factory=list)
    neg_scopes: list[str] = field(default_factory=list)
    shas: list[str] = field(default_factory=list)
    neg_shas: list[str] = field(default_factory=list)
    review_states: set[str] = field(default_factory=set)
    neg_review_states: set[str] = field(default_factory=set)
    verify_states: set[str] = field(default_factory=set)
    neg_verify_states: set[str] = field(default_factory=set)
    has_flags: set[str] = field(default_factory=set)
    neg_has_flags: set[str] = field(default_factory=set)
    is_flags: set[str] = field(default_factory=set)
    neg_is_flags: set[str] = field(default_factory=set)
    date_predicates: list[DatePredicate] = field(default_factory=list)
    in_fields: set[str] = field(default_factory=set)
    entities: set[str] = field(default_factory=set)
    sort_override: str | None = None
    has_dsl_syntax: bool = False
    warnings: list[str] = field(default_factory=list)

    @property
    def has_text_terms(self) -> bool:
        return any(bool(g) for g in self.or_groups) or bool(self.negated_terms)

    def to_explain_dict(self) -> dict[str, Any]:
        return {
            "raw": self.raw,
            "has_dsl_syntax": self.has_dsl_syntax,
            "or_groups": [
                [{"text": t.text, "phrase": t.is_phrase, "regex": t.is_regex} for t in grp]
                for grp in self.or_groups
                if grp
            ],
            "negated_terms": [{"text": t.text, "phrase": t.is_phrase, "regex": t.is_regex} for t in self.negated_terms],
            "filters": {
                k: sorted(v) if isinstance(v, set) else v
                for k, v in {
                    "statuses": self.statuses,
                    "neg_statuses": self.neg_statuses,
                    "types": self.types,
                    "neg_types": self.neg_types,
                    "priorities": self.priorities,
                    "neg_priorities": self.neg_priorities,
                    "labels": self.labels,
                    "neg_labels": self.neg_labels,
                    "assignees": self.assignees,
                    "neg_assignees": self.neg_assignees,
                    "reporters": self.reporters,
                    "milestones": self.milestones,
                    "tags": self.tags,
                    "neg_tags": self.neg_tags,
                    "scopes": self.scopes,
                    "neg_scopes": self.neg_scopes,
                    "shas": self.shas,
                    "neg_shas": self.neg_shas,
                    "review_states": self.review_states,
                    "verify_states": self.verify_states,
                    "has": self.has_flags,
                    "neg_has": self.neg_has_flags,
                    "is": self.is_flags,
                    "neg_is": self.neg_is_flags,
                    "dates": [
                        {"field": d.field, "op": d.op, "value": d.iso_value, "raw": d.raw, "negated": d.negated}
                        for d in self.date_predicates
                    ],
                    "in_fields": self.in_fields,
                    "entities": self.entities,
                    "sort_override": self.sort_override,
                }.items()
                if v
            },
            "warnings": list(self.warnings),
        }


def _parse_date_predicate(field_name: str, raw_val: str, *, negated: bool = False) -> DatePredicate | None:
    m = _DATE_COMP_RE.match(raw_val.strip())
    if not m:
        return None
    op = m.group(1) or "="
    rhs = m.group(2).strip()
    if not rhs:
        return None
    now = dt.datetime.now(dt.timezone.utc)
    # Relative duration like >7d or <24h -> for created:>7d, means "within the last 7 days" (created_at >= now - 7d)
    # while created:<7d means "older than 7 days" (created_at < now - 7d); for due:<7d means due within next 7d.
    if re.fullmatch(r"(?:\d+\s*[smhd])+", rhs, re.IGNORECASE):
        try:
            secs = parse_duration_seconds(rhs)
        except ValidationError:
            return None
        if secs is None:
            return None
        if field_name == "due_date":
            target = (now + dt.timedelta(seconds=secs)).strftime("%Y-%m-%d")
            return DatePredicate(field=field_name, op=op, iso_value=target, raw=raw_val, negated=negated)
        cutoff = (now - dt.timedelta(seconds=secs)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        # Natural GitHub-style convention: `created:>7d` or `updated:>24h` means "in the last 7d / newer than 7d ago"
        eff_op = ">=" if op in (">", ">=", "=") else "<"
        return DatePredicate(field=field_name, op=eff_op, iso_value=cutoff, raw=raw_val, negated=negated)

    if _ISO_PREFIX_RE.match(rhs):
        if field_name == "due_date":
            return DatePredicate(field=field_name, op=op, iso_value=rhs, raw=raw_val, negated=negated)
        if op == "=":
            return DatePredicate(field=field_name, op="prefix", iso_value=rhs, raw=raw_val, negated=negated)
        suffix = "T23:59:59.999999Z" if op in ("<=", ">") else "T00:00:00.000000Z"
        return DatePredicate(field=field_name, op=op, iso_value=f"{rhs}{suffix}", raw=raw_val, negated=negated)

    # Full ISO timestamp
    try:
        parsed_dt = dt.datetime.fromisoformat(rhs.replace("Z", "+00:00"))
        if parsed_dt.tzinfo is None:
            parsed_dt = parsed_dt.replace(tzinfo=dt.timezone.utc)
        iso_norm = parsed_dt.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        return DatePredicate(field=field_name, op=op, iso_value=iso_norm, raw=raw_val, negated=negated)
    except ValueError:
        return None


def parse_search_query(raw_query: str | None, *, actor: str | None = None) -> ParsedSearchQuery:
    """Parse a human/agent search query supporting GitHub/Linear DSL, phrases, OR, negation, and /regex/."""
    raw = (raw_query or "").strip()
    parsed = ParsedSearchQuery(raw=raw)
    if not raw:
        return parsed

    current_group: list[SearchTerm] = []
    saw_or = False

    for match in _TOKEN_RE.finditer(raw):
        tok = match.group(0)
        if match.group("neg_quote"):
            inner = tok[2:-1].strip()
            if inner:
                parsed.negated_terms.append(SearchTerm(text=inner, is_phrase=True))
                parsed.has_dsl_syntax = True
            continue
        if match.group("quote"):
            inner = tok[1:-1].strip()
            if inner:
                current_group.append(SearchTerm(text=inner, is_phrase=True))
                parsed.has_dsl_syntax = True
            continue
        if match.group("regex"):
            case_sens = not tok.endswith("/i")
            body = tok[1:-2] if tok.endswith("/i") else tok[1:-1]
            if body:
                try:
                    re.compile(body, 0 if case_sens else re.IGNORECASE)
                except re.error as exc:
                    raise ValidationError(f"Invalid regex '/{body}/': {exc}", code="invalid_regex") from exc
                current_group.append(SearchTerm(text=body, is_regex=True, case_sensitive=case_sens))
                parsed.has_dsl_syntax = True
            continue

        if tok == "OR" and current_group:
            parsed.or_groups.append(current_group)
            current_group = []
            saw_or = True
            parsed.has_dsl_syntax = True
            continue

        # Check qualifier:value (or -qualifier:value)
        neg = tok.startswith("-") and len(tok) > 1
        body_tok = tok[1:] if neg else tok
        if ":" in body_tok and not body_tok.startswith("http:") and not body_tok.startswith("https:"):
            q_key_raw, q_val_raw = body_tok.split(":", 1)
            q_key = q_key_raw.strip().lower()
            q_val = q_val_raw.strip()
            if q_val.startswith('"') and q_val.endswith('"') and len(q_val) >= 2:
                q_val = q_val[1:-1].strip()
            if q_key in _KNOWN_QUALIFIERS and q_val:
                parsed.has_dsl_syntax = True
                _apply_qualifier(parsed, q_key, q_val, negated=neg, actor=actor)
                continue

        if neg:
            clean_neg = body_tok.strip()
            if clean_neg:
                parsed.negated_terms.append(SearchTerm(text=clean_neg))
                parsed.has_dsl_syntax = True
            continue

        current_group.append(SearchTerm(text=tok))

    if current_group:
        parsed.or_groups.append(current_group)
    elif saw_or and parsed.or_groups:
        parsed.warnings.append("Trailing 'OR' operator ignored.")

    return parsed


def _apply_qualifier(
    parsed: ParsedSearchQuery,
    key: str,
    val: str,
    *,
    negated: bool,
    actor: str | None,
) -> None:
    parts = [p.strip() for p in val.split(",") if p.strip()]
    if not parts:
        return

    if key == "status":
        for p in parts:
            pl = p.lower()
            if pl in VALID_STATUSES:
                (parsed.neg_statuses if negated else parsed.statuses).add(pl)
            else:
                parsed.warnings.append(f"Unknown status qualifier value '{p}'.")
        return
    if key == "type":
        for p in parts:
            pl = p.lower()
            if pl in VALID_ISSUE_TYPES:
                (parsed.neg_types if negated else parsed.types).add(pl)
            else:
                parsed.warnings.append(f"Unknown type qualifier value '{p}'.")
        return
    if key == "priority":
        for p in parts:
            pl = p.lower()
            if pl in VALID_PRIORITIES:
                (parsed.neg_priorities if negated else parsed.priorities).add(pl)
            else:
                parsed.warnings.append(f"Unknown priority qualifier value '{p}'.")
        return
    if key in ("label", "labels"):
        for p in parts:
            (parsed.neg_labels if negated else parsed.labels).add(p.lower())
        return
    if key == "assignee":
        for p in parts:
            pl = p.lower()
            if pl == "me":
                resolved = (actor or "anonymous").strip().lower()
                (parsed.neg_assignees if negated else parsed.assignees).add(resolved)
            elif pl in ("none", "unassigned"):
                (parsed.neg_assignees if negated else parsed.assignees).add("none")
            else:
                (parsed.neg_assignees if negated else parsed.assignees).add(pl)
        return
    if key == "reporter":
        for p in parts:
            (parsed.neg_reporters if negated else parsed.reporters).add(p.lower())
        return
    if key == "milestone":
        for p in parts:
            (parsed.neg_milestones if negated else parsed.milestones).add(p.lower())
        return
    if key in ("tag", "tags"):
        for p in parts:
            pl = p.lower()
            if pl in VALID_COMMENT_TAGS:
                (parsed.neg_tags if negated else parsed.tags).add(pl)
            else:
                parsed.warnings.append(f"Unknown tag qualifier value '{p}'.")
        return
    if key == "scope":
        target_scopes = parsed.neg_scopes if negated else parsed.scopes
        for p in parts:
            try:
                normed = normalize_file_scopes([p])
            except ValidationError:
                normed = [p]
            target_scopes.extend(normed if normed else [p])
        return
    if key in ("sha", "commit"):
        target_shas = parsed.neg_shas if negated else parsed.shas
        for p in parts:
            target_shas.append(p.lower())
        return
    if key == "review":
        for p in parts:
            pl = p.lower()
            if pl in VALID_REVIEW_STATES or pl == "none":
                (parsed.neg_review_states if negated else parsed.review_states).add(pl)
            else:
                parsed.warnings.append(f"Unknown review qualifier value '{p}'.")
        return
    if key == "verify":
        for p in parts:
            pl = p.lower()
            if pl in VALID_VERIFICATION_STATUSES or pl == "none":
                (parsed.neg_verify_states if negated else parsed.verify_states).add(pl)
            else:
                parsed.warnings.append(f"Unknown verify qualifier value '{p}'.")
        return
    if key == "has":
        valid_has = {
            "comments",
            "comment",
            "checklist",
            "attachments",
            "attachment",
            "commits",
            "commit",
            "verifications",
            "verification",
            "review",
            "reviews",
            "scopes",
            "scope",
            "labels",
            "label",
            "due",
            "parent",
            "subissues",
            "remote",
        }
        norm_map = {
            "comment": "comments",
            "attachment": "attachments",
            "commit": "commits",
            "verification": "verifications",
            "reviews": "review",
            "scope": "scopes",
            "label": "labels",
        }
        for p in parts:
            pl = norm_map.get(p.lower(), p.lower())
            if pl in valid_has:
                (parsed.neg_has_flags if negated else parsed.has_flags).add(pl)
            else:
                parsed.warnings.append(f"Unknown has: qualifier value '{p}'.")
        return
    if key == "is":
        valid_is = {
            "open",
            "closed",
            "done",
            "archived",
            "unassigned",
            "ready",
            "blocked",
            "stale",
            "repo",
            "todo",
            "verified",
        }
        for p in parts:
            pl = p.lower()
            if pl in valid_is:
                (parsed.neg_is_flags if negated else parsed.is_flags).add(pl)
            else:
                parsed.warnings.append(f"Unknown is: qualifier value '{p}'.")
        return
    if key in ("created", "updated", "due"):
        field_map = {"created": "created_at", "updated": "updated_at", "due": "due_date"}
        pred = _parse_date_predicate(field_map[key], val, negated=negated)
        if pred is not None:
            parsed.date_predicates.append(pred)
        else:
            parsed.warnings.append(f"Could not parse date filter '{key}:{val}'.")
        return
    if key == "in":
        for p in parts:
            mapped = _FIELD_ALIASES.get(p.lower())
            if mapped:
                parsed.in_fields.add(mapped)
            else:
                parsed.warnings.append(f"Unknown in: field '{p}'.")
        return
    if key == "entity":
        for p in parts:
            mapped = _ENTITY_ALIASES.get(p.lower())
            if mapped:
                parsed.entities.add(mapped)
            else:
                parsed.warnings.append(f"Unknown entity: value '{p}'.")
        return
    if key == "sort":
        mapped = SEARCH_SORT_ALIASES.get(parts[0].lower())
        if mapped:
            parsed.sort_override = mapped
        else:
            parsed.warnings.append(f"Unknown sort: value '{parts[0]}'.")


def _eval_date_predicate(value: str | None, pred: DatePredicate) -> bool:
    if not value:
        res = False
    elif pred.op == "prefix":
        res = value.startswith(pred.iso_value)
    elif pred.op == "=":
        res = value == pred.iso_value or value.startswith(pred.iso_value)
    elif pred.op == ">":
        res = value > pred.iso_value
    elif pred.op == ">=":
        res = value >= pred.iso_value
    elif pred.op == "<":
        res = value < pred.iso_value
    elif pred.op == "<=":
        res = value <= pred.iso_value
    else:
        res = False
    return (not res) if pred.negated else res


def _levenshtein(a: str, b: str, max_dist: int = 2) -> int:
    if a == b:
        return 0
    if abs(len(a) - len(b)) > max_dist:
        return max_dist + 1
    if len(a) > len(b):
        a, b = b, a
    prev = list(range(len(a) + 1))
    for j, cb in enumerate(b, 1):
        curr = [j]
        row_min = j
        for i, ca in enumerate(a, 1):
            cost = 0 if ca == cb else 1
            val = min(prev[i] + 1, curr[i - 1] + 1, prev[i - 1] + cost)
            curr.append(val)
            if val < row_min:
                row_min = val
        if row_min > max_dist:
            return max_dist + 1
        prev = curr
    return prev[-1]


def _build_workspace_vocabulary(corpus_texts: Sequence[str]) -> Counter[str]:
    vocab: Counter[str] = Counter()
    for text in corpus_texts:
        if not text:
            continue
        for tok in _ALNUM_WORD_RE.findall(text.lower()):
            if len(tok) >= 3 and not tok.isdigit():
                vocab[tok] += 1
    return vocab


def _find_fuzzy_expansions(term_lower: str, vocab: Counter[str], max_variants: int = 5) -> list[tuple[str, float]]:
    if len(term_lower) < 3:
        return []
    max_dist = 1 if len(term_lower) <= 5 else 2
    scored: list[tuple[float, str]] = []
    for cand, freq in vocab.items():
        if cand == term_lower:
            continue
        if abs(len(cand) - len(term_lower)) > max_dist:
            continue
        # Quick first-char or prefix/ratio filter
        dist = _levenshtein(term_lower, cand, max_dist=max_dist)
        if dist <= max_dist:
            ratio = difflib.SequenceMatcher(None, term_lower, cand).ratio()
            if ratio >= 0.72:
                score = ratio + min(0.08, math.log1p(freq) * 0.02) - (dist * 0.06)
                scored.append((score, cand))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [(cand, round(sc, 3)) for sc, cand in scored[:max_variants]]


def _find_match_spans(
    text: str,
    terms: Sequence[SearchTerm],
    *,
    force_regex: bool = False,
    fuzzy_map: dict[str, list[str]] | None = None,
) -> list[tuple[int, int, bool]]:
    """Return sorted merged (start, end, is_fuzzy) spans in `text` matching any term."""
    if not text or not terms:
        return []
    raw_spans: list[tuple[int, int, bool]] = []
    text_lower = text.lower()
    for term in terms:
        if force_regex or term.is_regex:
            flags = 0 if term.case_sensitive else re.IGNORECASE
            try:
                pat = re.compile(term.text, flags)
            except re.error as exc:
                raise ValidationError(f"Invalid regex '{term.text}': {exc}", code="invalid_regex") from exc
            for m in pat.finditer(text):
                if m.end() > m.start():
                    raw_spans.append((m.start(), m.end(), False))
                    if len(raw_spans) >= 40:
                        break
        else:
            needle = term.text.lower()
            if not needle:
                continue
            # Exact boundary matching for `#<digits>` issue numbers so `#1` never matches `#10` or `#11`
            if re.fullmatch(r"#\d+", needle):
                num_pat = re.compile(rf"(?<!\d){re.escape(needle)}(?!\d)", re.IGNORECASE)
                for m in num_pat.finditer(text):
                    raw_spans.append((m.start(), m.end(), False))
                    if len(raw_spans) >= 40:
                        break
                continue
            start_idx = 0
            found_exact = False
            while True:
                idx = text_lower.find(needle, start_idx)
                if idx == -1:
                    break
                raw_spans.append((idx, idx + len(needle), False))
                found_exact = True
                start_idx = idx + max(1, len(needle))
                if len(raw_spans) >= 40:
                    break
            if not found_exact and fuzzy_map and needle in fuzzy_map:
                for variant in fuzzy_map[needle]:
                    v_idx = text_lower.find(variant)
                    if v_idx != -1:
                        raw_spans.append((v_idx, v_idx + len(variant), True))
                        break
    if not raw_spans:
        return []
    raw_spans.sort(key=lambda s: (s[0], s[1]))
    merged: list[tuple[int, int, bool]] = [raw_spans[0]]
    for s, e, fz in raw_spans[1:]:
        ps, pe, pfz = merged[-1]
        if s <= pe:
            merged[-1] = (ps, max(pe, e), pfz and fz)
        else:
            merged.append((s, e, fz))
    return merged


def _term_matches_text(
    text: str,
    term: SearchTerm,
    *,
    force_regex: bool = False,
    fuzzy_map: dict[str, list[str]] | None = None,
) -> tuple[bool, bool]:
    """Return (matched, via_fuzzy)."""
    if not text:
        return False, False
    if force_regex or term.is_regex:
        flags = 0 if term.case_sensitive else re.IGNORECASE
        try:
            pat = re.compile(term.text, flags)
        except re.error as exc:
            raise ValidationError(f"Invalid regex '{term.text}': {exc}", code="invalid_regex") from exc
        return (pat.search(text) is not None), False
    needle = term.text.lower()
    if re.fullmatch(r"#\d+", needle):
        return (re.search(rf"(?<!\d){re.escape(needle)}(?!\d)", text, re.IGNORECASE) is not None), False
    t_low = text.lower()
    if needle in t_low:
        return True, False
    if fuzzy_map and needle in fuzzy_map:
        for variant in fuzzy_map[needle]:
            if variant in t_low:
                return True, True
    return False, False


def _make_snippet(text: str, spans: Sequence[tuple[int, int, bool]], max_len: int = 160) -> tuple[str, list[dict[str, int]], str]:
    """Extract centered plain snippet, relative highlight ranges, and `[[match]]`-marked snippet."""
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean:
        return "", [], ""
    if not spans:
        trunc = clean[:max_len] + ("..." if len(clean) > max_len else "")
        return trunc, [], trunc

    # Re-locate spans on whitespace-normalized string cleanly using first span center
    first_s, first_e, _ = spans[0]
    # Map proportionally if whitespace collapsed
    orig_len = max(1, len(text))
    center = int(((first_s + first_e) / 2.0) * (len(clean) / orig_len))
    win_start = max(0, center - max_len // 2)
    win_end = min(len(clean), win_start + max_len)
    if win_end - win_start < max_len and win_start > 0:
        win_start = max(0, win_end - max_len)

    prefix = "..." if win_start > 0 else ""
    suffix = "..." if win_end < len(clean) else ""
    slice_text = clean[win_start:win_end]
    snippet = f"{prefix}{slice_text}{suffix}"

    # Re-find exact matched substrings inside slice_text for pinpoint highlight ranges
    rel_ranges: list[tuple[int, int]] = []
    slice_lower = slice_text.lower()
    seen_needles: set[str] = set()
    for s, e, _ in spans[:12]:
        frag = re.sub(r"\s+", " ", text[s:e]).strip()
        if not frag:
            continue
        fl = frag.lower()
        if fl in seen_needles:
            continue
        seen_needles.add(fl)
        if re.fullmatch(r"#\d+", fl):
            for mm in re.finditer(rf"(?<!\w){re.escape(fl)}(?!\d)", slice_lower):
                rel_ranges.append((mm.start() + len(prefix), mm.end() + len(prefix)))
        else:
            pos = 0
            while True:
                idx = slice_lower.find(fl, pos)
                if idx == -1:
                    break
                rel_ranges.append((idx + len(prefix), idx + len(prefix) + len(frag)))
                pos = idx + max(1, len(frag))

    rel_ranges.sort()
    merged_rel: list[tuple[int, int]] = []
    for rs, re_ in rel_ranges:
        if merged_rel and rs <= merged_rel[-1][1]:
            merged_rel[-1] = (merged_rel[-1][0], max(merged_rel[-1][1], re_))
        else:
            merged_rel.append((rs, re_))

    highlights = [{"start": rs, "end": re_} for rs, re_ in merged_rel]
    marked_parts: list[str] = []
    cursor = 0
    for rs, re_ in merged_rel:
        if rs > cursor:
            marked_parts.append(snippet[cursor:rs])
        marked_parts.append(f"[[{snippet[rs:re_]}]]")
        cursor = re_
    if cursor < len(snippet):
        marked_parts.append(snippet[cursor:])
    return snippet, highlights, "".join(marked_parts)


def _fts_query_from_parsed(parsed: ParsedSearchQuery) -> str | None:
    """Build a broad FTS5 query across positive non-regex terms for BM25 scoring."""
    group_exprs: list[str] = []
    for grp in parsed.or_groups:
        toks: list[str] = []
        for term in grp:
            if term.is_regex:
                continue
            words = re.findall(r"\w+", term.text)
            if not words:
                continue
            if term.is_phrase and len(words) > 1:
                toks.append('"' + " ".join(words) + '"')
            else:
                for w in words:
                    toks.append(f'"{w}"*')
        if toks:
            group_exprs.append("(" + " AND ".join(toks) + ")")
    if not group_exprs:
        return None
    return " OR ".join(group_exprs)


def _normalize_csv_set(raw: Sequence[str] | str | None, aliases: dict[str, str], valid: tuple[str, ...], name: str) -> set[str]:
    if raw is None:
        return set()
    items: list[str] = []
    if isinstance(raw, str):
        items = [p.strip() for p in raw.split(",") if p.strip()]
    else:
        for el in raw:
            items.extend(p.strip() for p in str(el).split(",") if p.strip())
    out: set[str] = set()
    for it in items:
        mapped = aliases.get(it.lower(), it.lower())
        if mapped not in valid:
            raise ValidationError(f"Invalid {name} '{it}'. Expected one of: {', '.join(valid)}.")
        out.add(mapped)
    return out


def _build_compact_search_markdown(
    result: dict[str, Any],
    *,
    max_tokens: int = 1500,
) -> dict[str, Any]:
    """Pack top ranked search results + facets + did_you_mean into a strict LLM token budget."""
    budget_tokens = max(120, min(int(max_tokens), 16000))
    char_budget = budget_tokens * 4

    lines: list[str] = [
        f"# iTrack Search: `{result['query'] or '(all)'}` (mode={result['mode']}, total={result['total']})",
    ]
    if result.get("did_you_mean"):
        sugg = ", ".join(f"`{s['query']}`" for s in result["did_you_mean"][:3])
        lines.append(f"Did you mean: {sugg}")

    facets = result.get("facets") or {}
    st_f = facets.get("by_status") or {}
    tp_f = facets.get("by_type") or {}
    ent_f = facets.get("by_entity") or {}
    if st_f or tp_f or ent_f:
        f_parts: list[str] = []
        if st_f:
            f_parts.append("status=" + ",".join(f"{k}:{v}" for k, v in list(st_f.items())[:6]))
        if tp_f:
            f_parts.append("type=" + ",".join(f"{k}:{v}" for k, v in list(tp_f.items())[:6]))
        if ent_f:
            f_parts.append("entity=" + ",".join(f"{k}:{v}" for k, v in list(ent_f.items())[:6]))
        lines.append("Facets: " + " | ".join(f_parts))

    lines.append("")
    truncated = False
    used_chars = sum(len(ln) + 1 for ln in lines)

    if result["mode"] == "hits":
        for hit in result.get("hits", []):
            ent_tag = hit["entity_type"].upper()
            ref = f"#{hit['issue_number']}"
            if hit.get("entity_display_id"):
                ref += f" {hit['entity_display_id']}"
            entry = f"- [{ent_tag}] {ref} ({hit['issue_status']}/{hit['issue_priority']}) {hit['issue_summary']}: {hit['snippet_marked']}"
            if used_chars + len(entry) + 1 > char_budget:
                truncated = True
                break
            lines.append(entry)
            used_chars += len(entry) + 1
    else:
        for iss in result.get("items", []):
            mf = ",".join(iss.get("matched_fields") or [])
            head = (
                f"- #{iss['number']} [{iss['status']}|{iss['priority']}|{iss['issue_type']}] "
                f"{iss['summary']}" + (f" (matched: {mf})" if mf else "")
            )
            snip_lines: list[str] = []
            for m in (iss.get("matches") or [])[:2]:
                lbl = m["field"]
                if m.get("entity_display_id"):
                    lbl += f" {m['entity_display_id']}"
                snip_lines.append(f"  - {lbl}: {m['snippet_marked']}")
            block = "\n".join([head, *snip_lines])
            if used_chars + len(block) + 1 > char_budget:
                truncated = True
                break
            lines.append(block)
            used_chars += len(block) + 1

    if truncated:
        lines.append("... (truncated to fit max_tokens budget; refine query or increase --max-tokens)")

    compact_text = "\n".join(lines).strip()
    est_tokens = max(1, math.ceil(len(compact_text) / 4))
    return {
        "compact_text": compact_text,
        "estimated_tokens": est_tokens,
        "max_tokens": budget_tokens,
        "truncated": truncated,
    }


def execute_unified_search(
    store: Any,
    query: str = "",
    *,
    mode: str = "grouped",
    entities: Sequence[str] | str | None = None,
    in_fields: Sequence[str] | str | None = None,
    regex: bool = False,
    fuzzy: bool = False,
    facets: bool = True,
    explain: bool = False,
    compact: bool = False,
    max_tokens: int = 1500,
    sort: str | None = None,
    sort_order: str | None = None,
    page: int = 1,
    per_page: int = 20,
    include_archived: bool = False,
    archived_only: bool = False,
    record_history: bool = True,
    actor: str | None = None,
    # Optional explicit filter overrides (merged cleanly with DSL)
    statuses: Sequence[str] | None = None,
    priorities: Sequence[str] | None = None,
    issue_types: Sequence[str] | None = None,
    labels: Sequence[str] | None = None,
    assignee: str | None = None,
    reporter: str | None = None,
    milestone: str | None = None,
    tag: str | None = None,
    created_from: str | None = None,
    created_to: str | None = None,
    updated_from: str | None = None,
    updated_to: str | None = None,
    ready_only: bool = False,
    parent_number: int | str | None = None,
) -> dict[str, Any]:
    """Execute unified full-workspace search across all iTrack entities with ranking, snippets, facets, and fuzzy hints."""
    clean_mode = validate_enum(mode or "grouped", VALID_SEARCH_MODES, "mode")
    from .models import parse_positive_int

    eff_page = parse_positive_int(page, "page")
    eff_per_page = parse_positive_int(per_page, "per_page")
    if eff_per_page > 500:
        raise ValidationError("per_page must be between 1 and 500.")

    parsed = parse_search_query(query, actor=actor)
    if regex and parsed.raw:
        # In explicit --regex mode, validate the raw text terms (or entire raw query if no DSL qualifiers)
        if not parsed.has_dsl_syntax:
            try:
                re.compile(parsed.raw, re.IGNORECASE)
            except re.error as exc:
                raise ValidationError(f"Invalid regex '{parsed.raw}': {exc}", code="invalid_regex") from exc
            parsed.or_groups = [[SearchTerm(text=parsed.raw, is_regex=True, case_sensitive=False)]]
        else:
            for grp in parsed.or_groups:
                for t in grp:
                    try:
                        re.compile(t.text, re.IGNORECASE)
                    except re.error as exc:
                        raise ValidationError(f"Invalid regex '{t.text}': {exc}", code="invalid_regex") from exc

    # Merge explicit CLI/API filter overrides into parsed filters
    if statuses:
        for s in statuses:
            parsed.statuses.add(str(s).strip().lower())
    if priorities:
        for p in priorities:
            parsed.priorities.add(str(p).strip().lower())
    if issue_types:
        for it_type in issue_types:
            parsed.types.add(str(it_type).strip().lower())
    if labels:
        for lb in labels:
            parsed.labels.add(str(lb).strip().lower())
    if assignee:
        asg_norm = assignee.strip().lower()
        if asg_norm == "me":
            parsed.assignees.add((actor or "anonymous").strip().lower())
        elif asg_norm in ("none", "unassigned"):
            parsed.assignees.add("none")
        else:
            parsed.assignees.add(asg_norm)
    if reporter:
        parsed.reporters.add(reporter.strip().lower())
    if milestone:
        parsed.milestones.add(milestone.strip().lower())
    if tag:
        parsed.tags.add(tag.strip().lower())
    if created_from:
        dp = _parse_date_predicate("created_at", f">={created_from}")
        if dp:
            parsed.date_predicates.append(dp)
    if created_to:
        dp = _parse_date_predicate("created_at", f"<={created_to}")
        if dp:
            parsed.date_predicates.append(dp)
    if updated_from:
        dp = _parse_date_predicate("updated_at", f">={updated_from}")
        if dp:
            parsed.date_predicates.append(dp)
    if updated_to:
        dp = _parse_date_predicate("updated_at", f"<={updated_to}")
        if dp:
            parsed.date_predicates.append(dp)
    if ready_only:
        parsed.is_flags.add("ready")
    if archived_only:
        parsed.is_flags.add("archived")

    explicit_entities = _normalize_csv_set(entities, _ENTITY_ALIASES, VALID_SEARCH_ENTITIES, "entity")
    explicit_fields = _normalize_csv_set(in_fields, _FIELD_ALIASES, VALID_SEARCH_FIELDS, "in_field")
    has_explicit_field_filter = bool(explicit_fields or parsed.in_fields)
    eff_entities = explicit_entities or parsed.entities or set(VALID_SEARCH_ENTITIES)
    eff_fields = explicit_fields or parsed.in_fields or set(VALID_SEARCH_FIELDS)

    eff_sort_raw = sort or parsed.sort_override or ("relevance" if parsed.has_text_terms else "updated_at")
    eff_sort = SEARCH_SORT_ALIASES.get(eff_sort_raw.strip().lower(), "")
    if eff_sort not in VALID_SEARCH_SORTS:
        raise ValidationError(f"Invalid sort '{eff_sort_raw}'. Expected one of: {', '.join(VALID_SEARCH_SORTS)}.")
    eff_order = (sort_order or ("asc" if eff_sort in ("number", "due_date", "status", "summary") else "desc")).strip().lower()
    if eff_order not in ("asc", "desc"):
        raise ValidationError("sort_order must be 'asc' or 'desc'.")

    eff_include_archived = include_archived or ("archived" in parsed.is_flags)
    parent_num_int: int | None = None
    if parent_number is not None:
        from .models import parse_issue_number

        parent_num_int = parse_issue_number(parent_number)

    now_iso = utc_now_iso()

    with store._lock:
        cur = store._conn.cursor()

        # 1. BM25 score map from SQLite FTS5 (if non-regex positive text terms exist)
        bm25_scores: dict[int, float] = {}
        fts_expr = None if regex else _fts_query_from_parsed(parsed)
        if fts_expr:
            try:
                fts_rows = cur.execute(
                    f"SELECT issue_number, bm25(issues_fts, {_FTS_BM25_WEIGHTS}) AS rank "
                    "FROM issues_fts WHERE issues_fts MATCH ? ORDER BY rank ASC LIMIT 500;",
                    (fts_expr,),
                ).fetchall()
                for fr in fts_rows:
                    raw_r = abs(float(fr["rank"] or 0.0))
                    bm25_scores[int(fr["issue_number"])] = raw_r / (1.0 + raw_r)
            except Exception:
                bm25_scores = {}

        # 2. Load candidate issues + sub-entities cleanly in one snapshot
        arch_clause = "" if eff_include_archived else "WHERE archived = 0"
        if "archived" in parsed.is_flags:
            arch_clause = "WHERE archived = 1"
        elif "archived" in parsed.neg_is_flags:
            arch_clause = "WHERE archived = 0"

        issue_rows = cur.execute(f"SELECT * FROM issues {arch_clause} ORDER BY number ASC;").fetchall()
        issue_nums = [int(r["number"]) for r in issue_rows]

        # Batch-load sub-entities keyed by issue_number
        labels_by_issue: dict[int, list[str]] = {n: [] for n in issue_nums}
        comments_by_issue: dict[int, list[dict[str, Any]]] = {n: [] for n in issue_nums}
        checklists_by_issue: dict[int, list[dict[str, Any]]] = {n: [] for n in issue_nums}
        commits_by_issue: dict[int, list[dict[str, Any]]] = {n: [] for n in issue_nums}
        verifications_by_issue: dict[int, list[dict[str, Any]]] = {n: [] for n in issue_nums}
        reviews_by_issue: dict[int, list[dict[str, Any]]] = {n: [] for n in issue_nums}
        attachments_by_issue: dict[int, list[dict[str, Any]]] = {n: [] for n in issue_nums}
        subissue_counts: Counter[int] = Counter()
        blocked_by_open: set[int] = set()

        if issue_nums:
            for r in cur.execute("SELECT issue_number, label_name FROM issue_labels ORDER BY label_name ASC;").fetchall():
                n = int(r["issue_number"])
                if n in labels_by_issue:
                    labels_by_issue[n].append(str(r["label_name"]))

            for r in cur.execute(
                "SELECT id, issue_number, author, body_text, tags_json, commit_sha, git_branch, release_tag, created_at "
                "FROM comments ORDER BY id ASC;"
            ).fetchall():
                n = int(r["issue_number"])
                if n in comments_by_issue:
                    comments_by_issue[n].append(
                        {
                            "id": int(r["id"]),
                            "display_id": f"C-{int(r['id'])}",
                            "author": str(r["author"] or ""),
                            "body_text": str(r["body_text"] or ""),
                            "tags": json.loads(r["tags_json"] or "[]"),
                            "commit_sha": r["commit_sha"],
                            "git_branch": r["git_branch"],
                            "release_tag": r["release_tag"],
                            "created_at": str(r["created_at"] or ""),
                        }
                    )

            for r in cur.execute(
                "SELECT id, issue_number, position, title, completed, created_at FROM issue_checklists ORDER BY position ASC, id ASC;"
            ).fetchall():
                n = int(r["issue_number"])
                if n in checklists_by_issue:
                    checklists_by_issue[n].append(
                        {
                            "id": int(r["id"]),
                            "position": int(r["position"]),
                            "title": str(r["title"] or ""),
                            "completed": bool(r["completed"]),
                            "created_at": str(r["created_at"] or ""),
                        }
                    )

            for r in cur.execute(
                "SELECT id, issue_number, sha, short_sha, branch, author, subject, files_json, link_kind, committed_at "
                "FROM issue_commits ORDER BY committed_at DESC, id DESC;"
            ).fetchall():
                n = int(r["issue_number"])
                if n in commits_by_issue:
                    commits_by_issue[n].append(
                        {
                            "id": int(r["id"]),
                            "sha": str(r["sha"] or ""),
                            "short_sha": str(r["short_sha"] or ""),
                            "branch": str(r["branch"] or ""),
                            "author": str(r["author"] or ""),
                            "subject": str(r["subject"] or ""),
                            "files": json.loads(r["files_json"] or "[]"),
                            "link_kind": str(r["link_kind"] or "refs"),
                            "committed_at": str(r["committed_at"] or ""),
                        }
                    )

            for r in cur.execute(
                "SELECT id, issue_number, command, exit_code, status, commit_sha, excerpt, actor, created_at "
                "FROM issue_verifications ORDER BY id DESC;"
            ).fetchall():
                n = int(r["issue_number"])
                if n in verifications_by_issue:
                    verifications_by_issue[n].append(
                        {
                            "id": int(r["id"]),
                            "command": str(r["command"] or ""),
                            "exit_code": int(r["exit_code"]),
                            "status": str(r["status"] or ""),
                            "commit_sha": r["commit_sha"],
                            "excerpt": str(r["excerpt"] or ""),
                            "actor": str(r["actor"] or ""),
                            "created_at": str(r["created_at"] or ""),
                        }
                    )

            for r in cur.execute(
                "SELECT id, issue_number, action, actor, note, created_at FROM issue_reviews ORDER BY id DESC;"
            ).fetchall():
                n = int(r["issue_number"])
                if n in reviews_by_issue:
                    reviews_by_issue[n].append(
                        {
                            "id": int(r["id"]),
                            "action": str(r["action"] or ""),
                            "actor": str(r["actor"] or ""),
                            "note": str(r["note"] or ""),
                            "created_at": str(r["created_at"] or ""),
                        }
                    )

            for r in cur.execute(
                "SELECT id, issue_number, comment_id, filename, description, mime_type, created_at "
                "FROM issue_attachments ORDER BY id ASC;"
            ).fetchall():
                n = int(r["issue_number"])
                if n in attachments_by_issue:
                    attachments_by_issue[n].append(
                        {
                            "id": int(r["id"]),
                            "comment_id": r["comment_id"],
                            "filename": str(r["filename"] or ""),
                            "description": str(r["description"] or ""),
                            "content_type": str(r["mime_type"] or ""),
                            "created_at": str(r["created_at"] or ""),
                        }
                    )

            for r in issue_rows:
                if r["parent_number"] is not None:
                    subissue_counts[int(r["parent_number"])] += 1

            # Determine issues with open blockers for is:ready / is:blocked
            done_sql = ", ".join(f"'{s}'" for s in DONE_STATUSES)
            for br in cur.execute(
                f"""
                SELECT r.source_number AS blocked_num
                FROM issue_relationships r
                JOIN issues b ON b.number = r.target_number
                WHERE r.relation_type = 'blocked_by' AND b.archived = 0 AND b.status NOT IN ({done_sql})
                UNION
                SELECT r.target_number AS blocked_num
                FROM issue_relationships r
                JOIN issues b ON b.number = r.source_number
                WHERE r.relation_type = 'blocks' AND b.archived = 0 AND b.status NOT IN ({done_sql});
                """
            ).fetchall():
                blocked_by_open.add(int(br["blocked_num"]))

        # 3. Build workspace vocabulary only if fuzzy=True or we need did_you_mean later
        def _collect_vocab() -> Counter[str]:
            texts: list[str] = []
            for r in issue_rows:
                n = int(r["number"])
                texts.append(str(r["summary"] or ""))
                texts.append(str(r["description_text"] or ""))
                texts.extend(labels_by_issue.get(n, []))
                if r["milestone"]:
                    texts.append(str(r["milestone"]))
                for cm in comments_by_issue.get(n, []):
                    texts.append(cm["body_text"])
                for cl in checklists_by_issue.get(n, []):
                    texts.append(cl["title"])
                for gc in commits_by_issue.get(n, []):
                    texts.append(gc["subject"])
                for vr in verifications_by_issue.get(n, []):
                    texts.append(vr["command"])
                    texts.append(vr["excerpt"])
            return _build_workspace_vocabulary(texts)

        vocab: Counter[str] | None = None
        fuzzy_map: dict[str, list[str]] = {}
        fuzzy_details: dict[str, list[tuple[str, float]]] = {}
        if fuzzy and parsed.or_groups and not regex:
            vocab = _collect_vocab()
            for grp in parsed.or_groups:
                for t in grp:
                    if not t.is_regex and not t.is_phrase:
                        tl = t.text.lower()
                        if tl not in fuzzy_map:
                            exps = _find_fuzzy_expansions(tl, vocab)
                            fuzzy_details[tl] = exps
                            fuzzy_map[tl] = [c for c, _ in exps]

        # 4. Evaluate every issue against structured qualifiers + text matching + hit extraction
        matched_issues: list[tuple[float, dict[str, Any], list[dict[str, Any]], dict[str, Any]]] = []
        all_flat_hits: list[dict[str, Any]] = []
        all_positive_terms = [t for grp in parsed.or_groups for t in grp]

        for r in issue_rows:
            num = int(r["number"])
            st_val = str(r["status"]).lower()
            tp_val = str(r["issue_type"]).lower()
            pr_val = str(r["priority"]).lower()
            asg_val = (str(r["assignee"]).strip().lower() if r["assignee"] else "")
            rep_val = (str(r["reporter"]).strip().lower() if r["reporter"] else "")
            ms_val = (str(r["milestone"]).strip().lower() if r["milestone"] else "")
            rev_val = (str(r["review_state"]).strip().lower() if r["review_state"] else "none")
            scopes_val: list[str] = json.loads(r["file_scopes_json"] or "[]")
            lbls = labels_by_issue.get(num, [])
            lbls_lower = {lb.lower() for lb in lbls}
            cmts = comments_by_issue.get(num, [])
            cmt_tags = {str(tg).lower() for c in cmts for tg in c["tags"]}
            chks = checklists_by_issue.get(num, [])
            cms = commits_by_issue.get(num, [])
            vers = verifications_by_issue.get(num, [])
            revs = reviews_by_issue.get(num, [])
            atts = attachments_by_issue.get(num, [])
            latest_ver_status = vers[0]["status"].lower() if vers else "none"
            is_stale = bool(
                st_val == "in_progress" and r["claim_expires_at"] and str(r["claim_expires_at"]) < now_iso
            )
            is_blocked = st_val == "blocked" or (num in blocked_by_open)
            is_ready = (
                not bool(r["archived"])
                and tp_val != SINGLETON_REPO_TYPE
                and st_val == "open"
                and num not in blocked_by_open
            )

            # Structured qualifier checks
            if parent_num_int is not None and r["parent_number"] != parent_num_int:
                continue
            if parsed.statuses and st_val not in parsed.statuses:
                continue
            if parsed.neg_statuses and st_val in parsed.neg_statuses:
                continue
            if parsed.types and tp_val not in parsed.types:
                continue
            if parsed.neg_types and tp_val in parsed.neg_types:
                continue
            if parsed.priorities and pr_val not in parsed.priorities:
                continue
            if parsed.neg_priorities and pr_val in parsed.neg_priorities:
                continue
            if parsed.labels and not (parsed.labels & lbls_lower):
                continue
            if parsed.neg_labels and (parsed.neg_labels & lbls_lower):
                continue
            if parsed.assignees:
                if "none" in parsed.assignees:
                    if asg_val and asg_val not in parsed.assignees:
                        continue
                elif asg_val not in parsed.assignees:
                    continue
            if parsed.neg_assignees:
                if "none" in parsed.neg_assignees and not asg_val:
                    continue
                if asg_val and asg_val in parsed.neg_assignees:
                    continue
            if parsed.reporters and rep_val not in parsed.reporters:
                continue
            if parsed.neg_reporters and rep_val in parsed.neg_reporters:
                continue
            if parsed.milestones:
                if "none" in parsed.milestones:
                    if ms_val and ms_val not in parsed.milestones:
                        continue
                elif ms_val not in parsed.milestones:
                    continue
            if parsed.neg_milestones:
                if "none" in parsed.neg_milestones and not ms_val:
                    continue
                if ms_val and ms_val in parsed.neg_milestones:
                    continue
            if parsed.tags and not (parsed.tags & cmt_tags):
                continue
            if parsed.neg_tags and (parsed.neg_tags & cmt_tags):
                continue
            if parsed.scopes and (not scopes_val or not file_scopes_overlap(scopes_val, parsed.scopes)):
                continue
            if parsed.neg_scopes and scopes_val and file_scopes_overlap(scopes_val, parsed.neg_scopes):
                continue
            if parsed.shas or parsed.neg_shas:
                all_shas = [c["sha"].lower() for c in cms] + [
                    str(c["commit_sha"]).lower() for c in cmts if c.get("commit_sha")
                ] + [str(v["commit_sha"]).lower() for v in vers if v.get("commit_sha")]
                if parsed.shas and not any(s.startswith(q_sha) for q_sha in parsed.shas for s in all_shas):
                    continue
                if parsed.neg_shas and any(s.startswith(q_sha) for q_sha in parsed.neg_shas for s in all_shas):
                    continue
            if parsed.review_states and rev_val not in parsed.review_states:
                continue
            if parsed.neg_review_states and rev_val in parsed.neg_review_states:
                continue
            if parsed.verify_states and latest_ver_status not in parsed.verify_states:
                continue
            if parsed.neg_verify_states and latest_ver_status in parsed.neg_verify_states:
                continue

            # has: / -has: checks
            has_map = {
                "comments": bool(cmts),
                "checklist": bool(chks),
                "attachments": bool(atts),
                "commits": bool(cms),
                "verifications": bool(vers),
                "review": bool(revs or r["review_state"]),
                "scopes": bool(scopes_val),
                "labels": bool(lbls),
                "due": bool(r["due_date"]),
                "parent": r["parent_number"] is not None,
                "subissues": subissue_counts.get(num, 0) > 0,
                "remote": bool(r["remote_provider"] and r["remote_repo"]),
            }
            if any(not has_map.get(hf, False) for hf in parsed.has_flags):
                continue
            if any(has_map.get(hf, False) for hf in parsed.neg_has_flags):
                continue

            # is: / -is: checks
            is_map = {
                "open": st_val not in DONE_STATUSES,
                "closed": st_val in DONE_STATUSES,
                "done": st_val in DONE_STATUSES,
                "archived": bool(r["archived"]),
                "unassigned": not bool(asg_val),
                "ready": is_ready,
                "blocked": is_blocked,
                "stale": is_stale,
                "repo": tp_val == SINGLETON_REPO_TYPE,
                "todo": tp_val == "todo",
                "verified": latest_ver_status == "passed",
            }
            if any(not is_map.get(isf, False) for isf in parsed.is_flags):
                continue
            if any(is_map.get(isf, False) for isf in parsed.neg_is_flags):
                continue

            # Date predicates
            if any(not _eval_date_predicate(r[dp.field], dp) for dp in parsed.date_predicates):
                continue

            # Build searchable field segments respecting eff_entities & eff_fields
            segments: list[dict[str, Any]] = []
            issue_updated_at = str(r["updated_at"])

            def _add_seg(
                ent: str,
                fld: str,
                text_val: str,
                *,
                entity_id: Any = None,
                entity_display_id: str | None = None,
                created_at: str | None = None,
                meta: dict[str, Any] | None = None,
                _segs: list[dict[str, Any]] = segments,
                _default_ts: str = issue_updated_at,
            ) -> None:
                if not text_val:
                    return
                if ent not in eff_entities:
                    return
                if fld == "number":
                    if has_explicit_field_filter and "number" not in eff_fields:
                        return
                elif fld not in eff_fields:
                    return
                _segs.append(
                    {
                        "entity_type": ent,
                        "field": fld,
                        "text": text_val,
                        "entity_id": entity_id,
                        "entity_display_id": entity_display_id,
                        "created_at": created_at or _default_ts,
                        "meta": meta or {},
                    }
                )

            _add_seg("issue", "number", f"#{num} {num}", entity_id=num, entity_display_id=f"#{num}")
            _add_seg("issue", "summary", str(r["summary"] or ""), entity_id=num, entity_display_id=f"#{num}")
            _add_seg("issue", "description", str(r["description_text"] or ""), entity_id=num, entity_display_id=f"#{num}")
            if lbls:
                _add_seg("issue", "labels", ", ".join(lbls), entity_id=num, entity_display_id=f"#{num}")
            if scopes_val:
                _add_seg("issue", "scopes", ", ".join(scopes_val), entity_id=num, entity_display_id=f"#{num}")
            if r["milestone"]:
                _add_seg("issue", "milestone", str(r["milestone"]), entity_id=num, entity_display_id=f"#{num}")
            if r["assignee"]:
                _add_seg("issue", "assignee", str(r["assignee"]), entity_id=num, entity_display_id=f"#{num}")
            if r["reporter"]:
                _add_seg("issue", "reporter", str(r["reporter"]), entity_id=num, entity_display_id=f"#{num}")

            for c in cmts:
                if parsed.tags and not (parsed.tags & {str(t).lower() for t in c["tags"]}):
                    # Still keep comment searchable unless tag filter narrows comment hits in hits mode
                    pass
                extra_bits = " ".join(
                    x
                    for x in [
                        c["body_text"],
                        " ".join(f"#{tg}" for tg in c["tags"]),
                        c["commit_sha"] or "",
                        c["release_tag"] or "",
                    ]
                    if x
                )
                _add_seg(
                    "comment",
                    "comments",
                    extra_bits,
                    entity_id=c["id"],
                    entity_display_id=c["display_id"],
                    created_at=c["created_at"],
                    meta={"author": c["author"], "tags": c["tags"], "commit_sha": c["commit_sha"], "release_tag": c["release_tag"]},
                )

            for cl in chks:
                _add_seg(
                    "checklist",
                    "checklist",
                    cl["title"],
                    entity_id=cl["id"],
                    entity_display_id=f"CL-{cl['id']}",
                    created_at=cl["created_at"],
                    meta={"completed": cl["completed"], "position": cl["position"]},
                )

            for cm in cms:
                cm_txt = " ".join(
                    x
                    for x in [cm["short_sha"], cm["sha"], cm["branch"], cm["author"], cm["subject"], " ".join(cm["files"])]
                    if x
                )
                _add_seg(
                    "commit",
                    "commits",
                    cm_txt,
                    entity_id=cm["id"],
                    entity_display_id=cm["short_sha"],
                    created_at=cm["committed_at"],
                    meta={"sha": cm["sha"], "short_sha": cm["short_sha"], "branch": cm["branch"], "link_kind": cm["link_kind"]},
                )

            for vr in vers:
                vr_txt = " ".join(x for x in [vr["status"], vr["command"], vr["commit_sha"] or "", vr["excerpt"]] if x)
                _add_seg(
                    "verification",
                    "verifications",
                    vr_txt,
                    entity_id=vr["id"],
                    entity_display_id=f"V-{vr['id']}",
                    created_at=vr["created_at"],
                    meta={"status": vr["status"], "exit_code": vr["exit_code"], "command": vr["command"]},
                )

            for rv in revs:
                rv_txt = " ".join(x for x in [rv["action"], rv["actor"], rv["note"]] if x)
                _add_seg(
                    "review",
                    "reviews",
                    rv_txt,
                    entity_id=rv["id"],
                    entity_display_id=f"R-{rv['id']}",
                    created_at=rv["created_at"],
                    meta={"action": rv["action"], "actor": rv["actor"]},
                )

            for at in atts:
                at_txt = " ".join(x for x in [at["filename"], at["description"]] if x)
                _add_seg(
                    "attachment",
                    "attachments",
                    at_txt,
                    entity_id=at["id"],
                    entity_display_id=at["filename"],
                    created_at=at["created_at"],
                    meta={"filename": at["filename"], "comment_id": at["comment_id"], "content_type": at["content_type"]},
                )

            # Negated terms check across ALL text of the issue (regardless of eff_fields)
            if parsed.negated_terms:
                full_issue_blob = " ".join(
                    [
                        str(r["summary"] or ""),
                        str(r["description_text"] or ""),
                        " ".join(lbls),
                        " ".join(scopes_val),
                        " ".join(c["body_text"] for c in cmts),
                        " ".join(cl["title"] for cl in chks),
                        " ".join(cm["subject"] + " " + cm["sha"] for cm in cms),
                        " ".join(vr["command"] + " " + vr["excerpt"] for vr in vers),
                        " ".join(rv["note"] for rv in revs),
                        " ".join(at["filename"] + " " + at["description"] for at in atts),
                    ]
                )
                if any(_term_matches_text(full_issue_blob, nt, force_regex=regex)[0] for nt in parsed.negated_terms):
                    continue

            # If entity filter was explicitly narrowed (e.g. entity:comment) and no text terms, require issue to actually have that entity
            if not segments and (explicit_entities or parsed.entities):
                continue

            # Positive text terms check (OR of AND-groups)
            matched_via_fuzzy = False
            if parsed.or_groups:
                combined_seg_text = "\n".join(s["text"] for s in segments)
                group_ok = False
                for grp in parsed.or_groups:
                    all_in_grp = True
                    grp_fuzzy = False
                    for term in grp:
                        ok, via_fz = _term_matches_text(
                            combined_seg_text,
                            term,
                            force_regex=regex,
                            fuzzy_map=fuzzy_map if fuzzy else None,
                        )
                        if not ok:
                            all_in_grp = False
                            break
                        if via_fz:
                            grp_fuzzy = True
                    if all_in_grp:
                        group_ok = True
                        matched_via_fuzzy = grp_fuzzy
                        break
                if not group_ok:
                    continue

            # Extract per-segment matches & highlighted snippets
            issue_matches: list[dict[str, Any]] = []
            matched_field_set: set[str] = set()
            field_boost = 0.0
            exact_id_boost = 0.0
            exact_phrase_boost = 0.0

            if all_positive_terms:
                for seg in segments:
                    spans = _find_match_spans(
                        seg["text"],
                        all_positive_terms,
                        force_regex=regex,
                        fuzzy_map=fuzzy_map if fuzzy else None,
                    )
                    if not spans:
                        continue
                    fld = seg["field"]
                    matched_field_set.add(fld)
                    seg_weight = _FIELD_WEIGHTS.get(fld, 1.0)
                    seg_fuzzy = all(sp[2] for sp in spans)
                    seg_score = seg_weight * (0.72 if seg_fuzzy else 1.0) + min(1.5, len(spans) * 0.25)
                    field_boost = max(field_boost, seg_weight * (0.72 if seg_fuzzy else 1.0))

                    # Exact issue number / SHA / summary phrase boosts
                    if fld == "number":
                        for t in all_positive_terms:
                            t_num = t.text.lstrip("#")
                            if t_num.isdigit() and int(t_num) == num:
                                exact_id_boost = 12.0
                                seg_score += 12.0
                    elif fld == "summary":
                        sum_low = str(r["summary"] or "").lower()
                        raw_clean = parsed.raw.strip('"').lower()
                        if raw_clean and raw_clean in sum_low:
                            exact_phrase_boost = max(exact_phrase_boost, 4.0)
                            seg_score += 4.0
                    elif fld == "commits":
                        for t in all_positive_terms:
                            if len(t.text) >= 6 and t.text.lower() in seg["meta"].get("sha", "").lower():
                                exact_id_boost = max(exact_id_boost, 8.0)
                                seg_score += 8.0

                    snippet, highlights, snippet_marked = _make_snippet(seg["text"], spans)
                    match_obj = {
                        "entity_type": seg["entity_type"],
                        "entity_id": seg["entity_id"],
                        "entity_display_id": seg["entity_display_id"],
                        "field": fld,
                        "snippet": snippet,
                        "snippet_marked": snippet_marked,
                        "highlights": highlights,
                        "fuzzy": seg_fuzzy,
                        "score": round(seg_score, 3),
                        "created_at": seg["created_at"],
                        "meta": seg["meta"],
                    }
                    issue_matches.append(match_obj)
            else:
                # Filter-only search (e.g. `status:open type:bug` or `tag:decision`): synthesize representative snippets
                if parsed.tags:
                    for c in cmts:
                        if parsed.tags & {str(tg).lower() for tg in c["tags"]}:
                            snip, _, sm = _make_snippet(c["body_text"], [])
                            matched_field_set.add("comments")
                            issue_matches.append(
                                {
                                    "entity_type": "comment",
                                    "entity_id": c["id"],
                                    "entity_display_id": c["display_id"],
                                    "field": "comments",
                                    "snippet": snip,
                                    "snippet_marked": sm,
                                    "highlights": [],
                                    "fuzzy": False,
                                    "score": 2.0,
                                    "created_at": c["created_at"],
                                    "meta": {"author": c["author"], "tags": c["tags"]},
                                }
                            )
                if not issue_matches:
                    base_seg = segments[0] if segments else None
                    if base_seg is not None:
                        snip, _, sm = _make_snippet(base_seg["text"], [])
                        matched_field_set.add(base_seg["field"])
                        issue_matches.append(
                            {
                                "entity_type": base_seg["entity_type"],
                                "entity_id": base_seg["entity_id"],
                                "entity_display_id": base_seg["entity_display_id"],
                                "field": base_seg["field"],
                                "snippet": snip,
                                "snippet_marked": sm,
                                "highlights": [],
                                "fuzzy": False,
                                "score": 1.0,
                                "created_at": base_seg["created_at"],
                                "meta": base_seg["meta"],
                            }
                        )

            issue_matches.sort(key=lambda m: (-m["score"], m["field"]))

            # Compute composite relevance score
            bm25_component = bm25_scores.get(num, 0.0) * 6.0
            multi_field_bonus = min(2.5, max(0, len(matched_field_set) - 1) * 0.6)
            fuzzy_penalty = -1.2 if matched_via_fuzzy else 0.0
            # Subtle recency tie-breaker (0.0 to 0.5)
            try:
                upd_dt = dt.datetime.fromisoformat(str(r["updated_at"]).replace("Z", "+00:00"))
                age_days = max(0.0, (dt.datetime.now(dt.timezone.utc) - upd_dt).total_seconds() / 86400.0)
                recency_boost = round(0.5 / (1.0 + age_days / 30.0), 4)
            except Exception:
                recency_boost = 0.0

            total_score = round(
                max(0.01, bm25_component + field_boost + exact_id_boost + exact_phrase_boost + multi_field_bonus + recency_boost + fuzzy_penalty),
                4,
            )

            breakdown = {
                "bm25": round(bm25_component, 4),
                "field_boost": round(field_boost, 4),
                "exact_id_boost": round(exact_id_boost, 4),
                "exact_phrase_boost": round(exact_phrase_boost, 4),
                "multi_field_bonus": round(multi_field_bonus, 4),
                "recency_boost": recency_boost,
                "fuzzy_penalty": fuzzy_penalty,
                "total": total_score,
            }

            summary_obj = store._row_to_issue_summary(cur, r)
            summary_obj["score"] = total_score
            summary_obj["matched_fields"] = sorted(matched_field_set)
            summary_obj["matches"] = issue_matches[:5]
            summary_obj["match_count"] = len(issue_matches)
            summary_obj["fuzzy_match"] = matched_via_fuzzy
            if explain:
                summary_obj["score_breakdown"] = breakdown

            matched_issues.append((total_score, summary_obj, issue_matches, breakdown))

            # Collect flat hits
            for m_obj in issue_matches:
                hit_entry = {
                    "entity_type": m_obj["entity_type"],
                    "entity_id": m_obj["entity_id"],
                    "entity_display_id": m_obj["entity_display_id"],
                    "issue_number": num,
                    "issue_display_id": f"#{num}",
                    "issue_summary": summary_obj["summary"],
                    "issue_status": summary_obj["status"],
                    "issue_priority": summary_obj["priority"],
                    "issue_type": summary_obj["issue_type"],
                    "issue_labels": summary_obj["labels"],
                    "field": m_obj["field"],
                    "snippet": m_obj["snippet"],
                    "snippet_marked": m_obj["snippet_marked"],
                    "highlights": m_obj["highlights"],
                    "fuzzy": m_obj["fuzzy"],
                    "score": round(m_obj["score"] + bm25_component * 0.35 + recency_boost, 4),
                    "created_at": m_obj["created_at"],
                    "meta": m_obj["meta"],
                }
                all_flat_hits.append(hit_entry)

        # 5. Live facets over FULL matched set (pre-pagination)
        facet_payload: dict[str, Any] = {}
        if facets:
            by_status: Counter[str] = Counter()
            by_type: Counter[str] = Counter()
            by_priority: Counter[str] = Counter()
            by_label: Counter[str] = Counter()
            by_entity: Counter[str] = Counter()
            by_tag: Counter[str] = Counter()
            by_review: Counter[str] = Counter()
            for _, iss, iss_hits, _ in matched_issues:
                by_status[iss["status"]] += 1
                by_type[iss["issue_type"]] += 1
                by_priority[iss["priority"]] += 1
                for lb in iss.get("labels") or []:
                    by_label[lb] += 1
                if iss.get("review_state"):
                    by_review[iss["review_state"]] += 1
                for cm in comments_by_issue.get(iss["number"], []):
                    for tg in cm["tags"]:
                        by_tag[tg] += 1
                for h in iss_hits:
                    by_entity[h["entity_type"]] += 1
            facet_payload = {
                "by_status": dict(by_status.most_common()),
                "by_type": dict(by_type.most_common()),
                "by_priority": dict(by_priority.most_common()),
                "by_label": dict(by_label.most_common(20)),
                "by_entity": dict(by_entity.most_common()),
                "by_tag": dict(by_tag.most_common()),
                "by_review_state": dict(by_review.most_common()),
            }

        # 6. Automatic "Did you mean?" suggestions when 0 results and non-fuzzy
        did_you_mean: list[dict[str, Any]] = []
        if not matched_issues and parsed.or_groups and not fuzzy and not regex:
            vocab = vocab if vocab is not None else _collect_vocab()
            replacements: dict[str, tuple[str, float]] = {}
            for grp in parsed.or_groups:
                for t in grp:
                    if not t.is_regex and not t.is_phrase and len(t.text) >= 3:
                        tl = t.text.lower()
                        if tl not in vocab:
                            exps = _find_fuzzy_expansions(tl, vocab, max_variants=2)
                            if exps:
                                replacements[t.text] = exps[0]
            if replacements:
                suggested_q = parsed.raw
                corrections: list[dict[str, Any]] = []
                for orig, (cand, conf) in replacements.items():
                    suggested_q = re.sub(rf"\b{re.escape(orig)}\b", cand, suggested_q, flags=re.IGNORECASE)
                    corrections.append({"original": orig, "suggested": cand, "confidence": conf})
                if suggested_q.lower() != parsed.raw.lower():
                    did_you_mean.append({"query": suggested_q, "corrections": corrections})

    # 7. Sort & Paginate
    reverse = eff_order == "desc"

    def _issue_sort_key(entry: tuple[float, dict[str, Any], list[dict[str, Any]], dict[str, Any]]) -> Any:
        sc, iss, _, _ = entry
        if eff_sort == "relevance":
            return (sc, iss["updated_at"], iss["number"])
        if eff_sort == "priority":
            return (PRIORITY_SORT_RANK.get(iss["priority"], 0), sc, iss["number"])
        if eff_sort == "status":
            return (STATUS_SORT_RANK.get(iss["status"], 99), iss["number"])
        if eff_sort == "summary":
            return ((iss.get("summary") or "").lower(), iss["number"])
        if eff_sort == "number":
            return iss["number"]
        if eff_sort == "created_at":
            return (iss["created_at"], iss["number"])
        if eff_sort == "due_date":
            return (iss.get("due_date") or "9999-12-31", iss["number"])
        return (iss["updated_at"], iss["number"])

    matched_issues.sort(key=_issue_sort_key, reverse=reverse)
    issue_meta_by_num = {iss["number"]: iss for _, iss, _, _ in matched_issues}

    def _hit_sort_key(h: dict[str, Any]) -> Any:
        inum = h["issue_number"]
        iss_meta = issue_meta_by_num.get(inum, {})
        if eff_sort == "relevance":
            return (h["score"], h["created_at"], inum)
        if eff_sort == "priority":
            return (PRIORITY_SORT_RANK.get(h["issue_priority"], 0), h["score"], inum)
        if eff_sort == "status":
            return (STATUS_SORT_RANK.get(h["issue_status"], 99), inum)
        if eff_sort == "summary":
            return ((h.get("issue_summary") or "").lower(), inum)
        if eff_sort == "number":
            return (inum, h["created_at"])
        if eff_sort == "created_at":
            return (h["created_at"], inum)
        if eff_sort == "due_date":
            return (iss_meta.get("due_date") or "9999-12-31", inum)
        return (iss_meta.get("updated_at") or h["created_at"], inum)

    all_flat_hits.sort(key=_hit_sort_key, reverse=reverse)

    if clean_mode == "hits":
        total_items = len(all_flat_hits)
        total_pages = max(1, math.ceil(total_items / eff_per_page)) if total_items else 1
        eff_page = min(eff_page, total_pages)
        start = (eff_page - 1) * eff_per_page
        page_hits = all_flat_hits[start : start + eff_per_page]
        page_items: list[dict[str, Any]] = page_hits
    else:
        total_items = len(matched_issues)
        total_pages = max(1, math.ceil(total_items / eff_per_page)) if total_items else 1
        eff_page = min(eff_page, total_pages)
        start = (eff_page - 1) * eff_per_page
        page_items = [e[1] for e in matched_issues[start : start + eff_per_page]]
        page_hits = all_flat_hits[: min(len(all_flat_hits), eff_per_page)]

    result: dict[str, Any] = {
        "ok": True,
        "query": parsed.raw,
        "mode": clean_mode,
        "regex": bool(regex),
        "fuzzy": bool(fuzzy),
        "sort": eff_sort,
        "sort_order": eff_order,
        "entities": sorted(eff_entities),
        "in_fields": sorted(eff_fields),
        "total": total_items,
        "total_issues": len(matched_issues),
        "total_hits": len(all_flat_hits),
        "page": eff_page,
        "per_page": eff_per_page,
        "total_pages": total_pages,
        "has_prev": eff_page > 1,
        "has_next": eff_page < total_pages,
        "first_page": 1,
        "prev_page": eff_page - 1 if eff_page > 1 else None,
        "next_page": eff_page + 1 if eff_page < total_pages else None,
        "last_page": total_pages,
        "items": page_items,
        "issues": page_items if clean_mode == "grouped" else [],
        "hits": page_hits,
        "facets": facet_payload,
        "did_you_mean": did_you_mean,
        "warnings": parsed.warnings,
    }

    if explain:
        result["explain"] = {
            "parsed_query": parsed.to_explain_dict(),
            "fts_expression": fts_expr,
            "fuzzy_expansions": {k: [c for c, _ in v] for k, v in fuzzy_details.items() if v},
            "bm25_weights": _FTS_BM25_WEIGHTS,
        }

    if compact:
        result["compact"] = True
        result.update(_build_compact_search_markdown(result, max_tokens=max_tokens))

    if record_history and parsed.raw:
        try:
            store.record_search_history(
                parsed.raw,
                mode=clean_mode,
                regex=bool(regex),
                fuzzy=bool(fuzzy),
                result_count=total_items,
                actor=actor,
            )
        except Exception:
            pass

    return result


def filter_issue_numbers_by_search_dsl(
    store: Any,
    raw_query: str,
    *,
    include_archived: bool = False,
    actor: str | None = None,
) -> set[int] | None:
    """Return matching issue numbers if `raw_query` uses search DSL syntax, else None (use default fast path)."""
    parsed = parse_search_query(raw_query, actor=actor)
    if not parsed.has_dsl_syntax:
        return None
    res = execute_unified_search(
        store,
        raw_query,
        mode="grouped",
        facets=False,
        record_history=False,
        include_archived=include_archived,
        page=1,
        per_page=100,
        actor=actor,
    )
    nums = {int(item["number"]) for item in res.get("items", [])}
    # If more than 100 matched, fetch remaining pages cleanly
    for pg in range(2, int(res.get("total_pages", 1)) + 1):
        res_pg = execute_unified_search(
            store,
            raw_query,
            mode="grouped",
            facets=False,
            record_history=False,
            include_archived=include_archived,
            page=pg,
            per_page=100,
            actor=actor,
        )
        nums.update(int(item["number"]) for item in res_pg.get("items", []))
    return nums
