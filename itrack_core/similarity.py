"""Smart duplicate and related-issue detector using SQLite FTS5 BM25 + token overlap (#12)."""

from __future__ import annotations

import re
from typing import Any

from itrack_core.models import ValidationError, parse_issue_number
from itrack_core.storage import IssueStore

_STOPWORDS: frozenset[str] = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have",
        "in", "is", "it", "of", "on", "or", "that", "the", "to", "was", "were", "will", "with",
    }
)


def _tokenize(text: str) -> set[str]:
    tokens = {tok.lower() for tok in re.findall(r"[A-Za-z0-9_]{2,}", text or "")}
    filtered = {t for t in tokens if t not in _STOPWORDS}
    return filtered or tokens


def _fts_or_query(tokens: set[str]) -> str | None:
    if not tokens:
        return None
    parts = [f'"{tok}"*' for tok in sorted(tokens)[:16]]
    return " OR ".join(parts)


def find_similar_issues(
    store: IssueStore,
    query: str,
    *,
    limit: int = 5,
    include_closed: bool = True,
    exclude_number: int | str | None = None,
    min_score: float = 0.12,
) -> dict[str, Any]:
    """Rank existing issues similar to `query` using FTS5 BM25 + normalized token overlap."""
    cleaned = (query or "").strip()
    if not cleaned:
        raise ValidationError("Query text is required for similarity detection.")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > 50:
        raise ValidationError("limit must be an integer between 1 and 50.")
    excl_num = parse_issue_number(exclude_number) if exclude_number is not None else None

    q_tokens = _tokenize(cleaned)
    fts_expr = _fts_or_query(q_tokens)

    with store._lock:
        cur = store._conn.cursor()
        bm25_scores: dict[int, float] = {}
        if fts_expr:
            try:
                fts_rows = cur.execute(
                    "SELECT issue_number, bm25(issues_fts, 0.5, 4.0, 2.0, 1.0, 0.5, 1.2, 2.0, 1.5, 1.0, 0.8, 0.8, 0.6) AS rank "
                    "FROM issues_fts WHERE issues_fts MATCH ? ORDER BY rank ASC LIMIT 100;",
                    (fts_expr,),
                ).fetchall()
                for fr in fts_rows:
                    # FTS5 bm25 returns negative numbers closer to -inf for stronger matches
                    raw_r = abs(float(fr["rank"] or 0.0))
                    bm25_scores[int(fr["issue_number"])] = raw_r / (1.0 + raw_r)
            except Exception:
                bm25_scores = {}

        status_clause = "" if include_closed else "AND status NOT IN ('resolved', 'closed', 'canceled')"
        rows = cur.execute(
            f"SELECT * FROM issues WHERE archived = 0 {status_clause} ORDER BY number DESC LIMIT 500;"
        ).fetchall()

        scored: list[dict[str, Any]] = []
        for r in rows:
            num = int(r["number"])
            if excl_num is not None and num == excl_num:
                continue
            sum_tokens = _tokenize(str(r["summary"] or ""))
            desc_tokens = _tokenize(str(r["description_text"] or ""))
            all_tokens = sum_tokens | desc_tokens
            if not q_tokens or not all_tokens:
                continue
            inter_sum = q_tokens & sum_tokens
            inter_all = q_tokens & all_tokens
            if not inter_all and num not in bm25_scores:
                continue
            jaccard = len(inter_all) / max(1, len(q_tokens | all_tokens))
            summary_cov = len(inter_sum) / max(1, len(q_tokens))
            bm25_norm = bm25_scores.get(num, 0.0)
            score = round(min(1.0, 0.45 * summary_cov + 0.30 * jaccard + 0.25 * bm25_norm), 4)
            if score < min_score:
                continue
            scored.append(
                {
                    "number": num,
                    "display_id": f"#{num}",
                    "summary": r["summary"],
                    "status": r["status"],
                    "priority": r["priority"],
                    "issue_type": r["issue_type"],
                    "score": score,
                    "matched_terms": sorted(inter_all)[:10],
                    "updated_at": r["updated_at"],
                }
            )

    scored.sort(key=lambda x: (-float(x["score"]), -int(x["number"])))
    top = scored[:limit]
    return {
        "ok": True,
        "query": cleaned,
        "include_closed": bool(include_closed),
        "total": len(top),
        "total_matches": len(scored),
        "matches": top,
        "has_likely_duplicate": bool(top and float(top[0]["score"]) >= 0.45),
    }
