"""Optional opt-in GitHub & GitLab remote issue mirror bridge (#16)."""

from __future__ import annotations

from collections.abc import Callable
import json
import os
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

from itrack_core.models import (
    VALID_REMOTE_PROVIDERS,
    VERSION,
    ValidationError,
    validate_enum,
    validate_remote_repo,
)
from itrack_core.storage import IssueStore

TransportFn = Callable[[str, str, dict[str, str], dict[str, Any] | None], Any]


def _default_http_transport(
    method: str,
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any] | None = None,
) -> Any:
    if not (url.startswith("https://") or url.startswith("http://")):
        raise ValidationError(f"Unsupported remote API URL scheme: {url}")
    data_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=20.0) as resp:  # nosec B310
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:400]
        raise ValidationError(f"Remote API HTTP {exc.code} for {url}: {body}", code="remote_api_error") from exc
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise ValidationError(f"Remote API request failed for {url}: {exc}", code="remote_api_error") from exc


def _resolve_token(provider: str, explicit_token: str | None) -> str | None:
    if explicit_token and explicit_token.strip():
        return explicit_token.strip()
    if provider == "github":
        return (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip() or None
    return (os.environ.get("GITLAB_TOKEN") or os.environ.get("GL_TOKEN") or "").strip() or None


def _build_headers(provider: str, token: str | None) -> dict[str, str]:
    headers = {
        "User-Agent": f"itrack/{VERSION}",
        "Content-Type": "application/json",
    }
    if provider == "github":
        headers["Accept"] = "application/vnd.github+json"
        if token:
            headers["Authorization"] = f"Bearer {token}"
    else:
        if token:
            headers["PRIVATE-TOKEN"] = token
    return headers


def get_remote_status(
    store: IssueStore,
    *,
    provider: str | None = None,
    repo: str | None = None,
) -> dict[str, Any]:
    """List all local issues linked to remote GitHub/GitLab issues."""
    linked = store.list_remote_links(provider=provider, repo=repo)
    return {
        "ok": True,
        "provider_filter": provider,
        "repo_filter": repo,
        "linked_count": len(linked),
        "issues": [
            {
                "number": it["number"],
                "display_id": it["display_id"],
                "summary": it["summary"],
                "status": it["status"],
                "remote_link": it["remote_link"],
            }
            for it in linked
        ],
    }


def pull_remote_issues(
    store: IssueStore,
    *,
    provider: str,
    repo: str,
    state: str = "open",
    label: str | None = None,
    limit: int = 20,
    token: str | None = None,
    api_base: str | None = None,
    dry_run: bool = False,
    actor: str | None = None,
    transport: TransportFn | None = None,
) -> dict[str, Any]:
    """Pull remote GitHub or GitLab issues into local iTrack idempotently (no duplicates)."""
    clean_prov = validate_enum(provider, VALID_REMOTE_PROVIDERS, "provider")
    clean_repo = validate_remote_repo(repo)
    clean_state = validate_enum(state, ("open", "closed", "all"), "state")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > 100:
        raise ValidationError("limit must be between 1 and 100.")
    eff_token = _resolve_token(clean_prov, token)
    headers = _build_headers(clean_prov, eff_token)
    call = transport or _default_http_transport

    if clean_prov == "github":
        base = (api_base or "https://api.github.com").rstrip("/")
        q: dict[str, str] = {"state": clean_state, "per_page": str(limit)}
        if label:
            q["labels"] = label
        url = f"{base}/repos/{clean_repo}/issues?{urllib.parse.urlencode(q)}"
        raw_items = call("GET", url, headers, None)
        if not isinstance(raw_items, list):
            raise ValidationError("Unexpected GitHub issues response format.")
        # Skip pull requests returned by GitHub's /issues endpoint
        remote_items = [r for r in raw_items if isinstance(r, dict) and "pull_request" not in r][:limit]
    else:
        base = (api_base or "https://gitlab.com/api/v4").rstrip("/")
        gl_state = {"open": "opened", "closed": "closed", "all": "all"}[clean_state]
        q = {"state": gl_state, "per_page": str(limit)}
        if label:
            q["labels"] = label
        enc_repo = urllib.parse.quote(clean_repo, safe="")
        url = f"{base}/projects/{enc_repo}/issues?{urllib.parse.urlencode(q)}"
        raw_items = call("GET", url, headers, None)
        if not isinstance(raw_items, list):
            raise ValidationError("Unexpected GitLab issues response format.")
        remote_items = [r for r in raw_items if isinstance(r, dict)][:limit]

    created: list[dict[str, Any]] = []
    updated: list[dict[str, Any]] = []
    for item in remote_items:
        raw_num = item.get("number") if clean_prov == "github" else item.get("iid")
        if raw_num is None or isinstance(raw_num, bool):
            raise ValidationError(f"Malformed {clean_prov} issue payload: missing numeric issue identifier.")
        try:
            r_num = int(raw_num)
        except (TypeError, ValueError) as exc:
            raise ValidationError(f"Malformed {clean_prov} issue identifier '{raw_num}'.") from exc
        r_title = str(item.get("title") or f"Remote issue #{r_num}").replace("\n", " ").strip()
        r_body = str(item.get("body" if clean_prov == "github" else "description") or "").strip() or f"Mirrored from {clean_prov} {clean_repo}#{r_num}."
        r_url = str(item.get("html_url" if clean_prov == "github" else "web_url") or "")
        r_state_raw = str(item.get("state") or "open").lower()
        remote_closed = r_state_raw in ("closed",)
        local_status = "closed" if remote_closed else "open"
        has_labels_field = "labels" in item
        raw_labels = item.get("labels") or []
        if not isinstance(raw_labels, list):
            raw_labels = []
        r_labels = [
            str(lb["name"] if isinstance(lb, dict) else lb).strip()
            for lb in raw_labels
            if (isinstance(lb, dict) and lb.get("name")) or (isinstance(lb, str) and lb.strip())
        ]

        existing = store.find_issue_by_remote(clean_prov, clean_repo, r_num)
        if existing is None:
            if dry_run:
                created.append({"remote_issue_number": r_num, "summary": r_title, "status": local_status, "url": r_url})
            else:
                new_iss = store.create_issue(
                    r_title,
                    r_body,
                    status=local_status,
                    labels=r_labels,
                    actor=actor or f"{clean_prov}-sync",
                )
                linked = store.set_remote_link(
                    new_iss["number"],
                    provider=clean_prov,
                    repo=clean_repo,
                    remote_issue_number=r_num,
                    remote_url=r_url or None,
                    actor=actor or f"{clean_prov}-sync",
                )
                created.append(
                    {
                        "number": linked["number"],
                        "remote_issue_number": r_num,
                        "summary": linked["summary"],
                        "status": linked["status"],
                        "url": linked["remote_link"]["url"],
                    }
                )
        else:
            # Preserve active local workflow statuses (in_progress, in_review, blocked, on_hold, resolved)
            # when remote issue is still open; only reopen locally if it was closed/canceled.
            if remote_closed:
                target_status = "closed"
            elif existing["status"] in ("closed", "canceled"):
                target_status = "open"
            else:
                target_status = existing["status"]
            if dry_run:
                updated.append({"number": existing["number"], "remote_issue_number": r_num, "summary": r_title, "status": target_status})
            else:
                upd = store.update_issue(
                    existing["number"],
                    summary=r_title,
                    description=r_body,
                    status=target_status,
                    set_labels=r_labels if has_labels_field else None,
                    actor=actor or f"{clean_prov}-sync",
                )
                store.set_remote_link(
                    existing["number"],
                    provider=clean_prov,
                    repo=clean_repo,
                    remote_issue_number=r_num,
                    remote_url=r_url or None,
                    actor=actor or f"{clean_prov}-sync",
                )
                updated.append({"number": upd["number"], "remote_issue_number": r_num, "summary": upd["summary"], "status": upd["status"]})

    return {
        "ok": True,
        "provider": clean_prov,
        "repo": clean_repo,
        "dry_run": bool(dry_run),
        "fetched_count": len(remote_items),
        "created_count": len(created),
        "updated_count": len(updated),
        "created": created,
        "updated": updated,
    }


def push_remote_issue(
    store: IssueStore,
    issue_number: int | str,
    *,
    provider: str,
    repo: str,
    token: str | None = None,
    api_base: str | None = None,
    dry_run: bool = False,
    actor: str | None = None,
    transport: TransportFn | None = None,
) -> dict[str, Any]:
    """Push a local iTrack issue to GitHub or GitLab (creating or updating the mirrored remote issue)."""
    clean_prov = validate_enum(provider, VALID_REMOTE_PROVIDERS, "provider")
    clean_repo = validate_remote_repo(repo)
    issue = store.get_issue(issue_number)
    existing_link = issue.get("remote_link")
    remote_num = (
        int(existing_link["remote_issue_number"])
        if existing_link
        and existing_link.get("provider") == clean_prov
        and existing_link.get("repo") == clean_repo
        and existing_link.get("remote_issue_number")
        else None
    )
    remote_state = "closed" if issue["status"] in ("closed", "canceled") else "open"

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "action": "update" if remote_num else "create",
            "issue_number": issue["number"],
            "provider": clean_prov,
            "repo": clean_repo,
            "remote_issue_number": remote_num,
            "payload_preview": {
                "title": issue["summary"],
                "state": remote_state,
                "labels": issue["labels"],
            },
        }

    eff_token = _resolve_token(clean_prov, token)
    if not eff_token and transport is None:
        env_hint = "GITHUB_TOKEN / GH_TOKEN" if clean_prov == "github" else "GITLAB_TOKEN"
        raise ValidationError(
            f"Authentication token required to push to {clean_prov}. Pass --token or set {env_hint}.",
            code="remote_token_missing",
        )
    headers = _build_headers(clean_prov, eff_token)
    call = transport or _default_http_transport

    if clean_prov == "github":
        base = (api_base or "https://api.github.com").rstrip("/")
        payload: dict[str, Any] = {
            "title": issue["summary"],
            "body": issue["description_text"],
            "labels": issue["labels"],
        }
        if remote_num is not None:
            payload["state"] = remote_state
            resp = call("PATCH", f"{base}/repos/{clean_repo}/issues/{remote_num}", headers, payload)
            action = "updated"
        else:
            resp = call("POST", f"{base}/repos/{clean_repo}/issues", headers, payload)
            action = "created"
        if not isinstance(resp, dict) or resp.get("number") is None:
            raise ValidationError("Unexpected GitHub push response: missing 'number'.")
        try:
            new_r_num = int(resp["number"])
        except (TypeError, ValueError) as exc:
            raise ValidationError(f"Invalid GitHub issue number in response: {resp.get('number')!r}") from exc
        new_r_url = str(resp.get("html_url") or "")
    else:
        base = (api_base or "https://gitlab.com/api/v4").rstrip("/")
        enc_repo = urllib.parse.quote(clean_repo, safe="")
        payload = {
            "title": issue["summary"],
            "description": issue["description_text"],
            "labels": ",".join(issue["labels"]),
        }
        if remote_num is not None:
            payload["state_event"] = "close" if remote_state == "closed" else "reopen"
            resp = call("PUT", f"{base}/projects/{enc_repo}/issues/{remote_num}", headers, payload)
            action = "updated"
        else:
            resp = call("POST", f"{base}/projects/{enc_repo}/issues", headers, payload)
            action = "created"
        if not isinstance(resp, dict) or resp.get("iid") is None:
            raise ValidationError("Unexpected GitLab push response: missing 'iid'.")
        try:
            new_r_num = int(resp["iid"])
        except (TypeError, ValueError) as exc:
            raise ValidationError(f"Invalid GitLab issue iid in response: {resp.get('iid')!r}") from exc
        new_r_url = str(resp.get("web_url") or "")

    updated = store.set_remote_link(
        issue["number"],
        provider=clean_prov,
        repo=clean_repo,
        remote_issue_number=new_r_num,
        remote_url=new_r_url or None,
        actor=actor or f"{clean_prov}-sync",
    )
    return {
        "ok": True,
        "dry_run": False,
        "action": action,
        "issue_number": updated["number"],
        "provider": clean_prov,
        "repo": clean_repo,
        "remote_issue_number": new_r_num,
        "remote_url": updated["remote_link"]["url"],
    }
