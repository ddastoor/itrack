"""FastAPI application factory exposing iTrack REST API, assets, export/import, and SPA UI."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import signal
import threading
from typing import Any

from fastapi import FastAPI, File, Form, Header, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse

from itrack_core.analytics import compute_workspace_stats
from itrack_core.backups import create_backup, list_backups, prune_backups, restore_backup
from itrack_core.changelog import generate_changelog
from itrack_core.context_packer import pack_compact_issue_context
from itrack_core.exporter import export_issues, import_issues_json
from itrack_core.git_tracker import (
    format_diff_stat_html,
    get_git_hook_status,
    inspect_git_commit,
    inspect_git_diff_stat,
    inspect_git_head,
    install_git_hook,
    remove_git_hook,
    resolve_comment_traceability_with_git,
    run_pre_commit_check,
    sync_repo_commits,
)
from itrack_core.hooks import (
    add_local_hook,
    list_local_hooks,
    remove_local_hook,
    test_local_hook,
)
from itrack_core.ledger import (
    get_ledger_status,
    get_merge_driver_status,
    install_merge_driver,
    rebuild_from_ledger,
    remove_merge_driver,
    sync_ledger,
)
from itrack_core.maintenance import inspect_gc_report, run_workspace_doctor, run_workspace_gc
from itrack_core.mcp_server import build_mcp_client_configs, get_mcp_tools_manifest
from itrack_core.models import (
    DEFAULT_TUI_VIEW,
    FEATURES_CATALOG,
    ITrackError,
    SINGLETON_REPO_TYPE,
    VALID_EXPORT_FORMATS,
    VALID_STATUSES,
    VERSION,
    ValidationError,
    parse_issue_number,
    validate_enum,
    validate_optional_text,
)
from itrack_core.onboarding import (
    inspect_repo_onboarding,
    install_repo_onboarding,
    remove_repo_onboarding,
)
from itrack_core.remote_sync import get_remote_status, pull_remote_issues, push_remote_issue
from itrack_core.search_engine import SEARCH_SYNTAX_GUIDE, execute_unified_search
from itrack_core.secrets_guard import scan_workspace_for_secrets
from itrack_core.similarity import find_similar_issues
from itrack_core.storage import (
    DEFAULT_REPO_ROOT,
    IssueStore,
    _UNSET as _STORE_UNSET,
    attach_http_urls_to_media,
)
from itrack_core.tui import render_tui_snapshot
from itrack_core.ui import render_spa_html
from itrack_core.upgrader import apply_upgrade, check_for_upgrade

_UNSET = object()


def _opt_int(
    payload: dict[str, Any],
    key: str,
    default: int,
    *,
    min_value: int | None = None,
    max_value: int | None = None,
    required: bool = False,
) -> int:
    if key not in payload or payload[key] is None:
        if required:
            raise ValidationError(f"'{key}' is required.")
        return default
    raw = payload[key]
    if isinstance(raw, bool):
        raise ValidationError(f"'{key}' must be an integer.")
    if isinstance(raw, int):
        val = raw
    elif isinstance(raw, str) and raw.strip():
        try:
            val = int(raw.strip())
        except ValueError as exc:
            raise ValidationError(f"'{key}' must be an integer.") from exc
    else:
        raise ValidationError(f"'{key}' must be an integer.")
    if min_value is not None and val < min_value:
        raise ValidationError(f"'{key}' must be >= {min_value}.")
    if max_value is not None and val > max_value:
        raise ValidationError(f"'{key}' must be <= {max_value}.")
    return val


def _prevalidate_comment_status(store: IssueStore, number: str | int, target_status: str | None) -> dict[str, Any]:
    issue = store.get_issue(number)
    if (
        target_status is not None
        and issue.get("issue_type") == SINGLETON_REPO_TYPE
        and target_status not in ("open", "in_progress")
    ):
        raise ValidationError(
            f"Issue #{issue['number']} is the ever-open singleton 'repo' ticket and cannot be transitioned to '{target_status}'.",
            code="repo_issue_protected",
        )
    return issue


def _error_response(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": code, "message": message, "detail": message},
    )


def _decode_json_bytes(raw: bytes, *, context: str = "Request body") -> Any:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValidationError(f"{context} must be valid UTF-8 JSON.") from exc
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"Malformed JSON: {exc}") from exc
    try:
        json.dumps(parsed, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValidationError(f"{context} contains invalid Unicode surrogates.") from exc
    return parsed


def _opt_bool(payload: dict[str, Any], key: str, default: bool = False) -> bool:
    if key not in payload or payload[key] is None:
        return default
    val = payload[key]
    if not isinstance(val, bool):
        raise ValidationError(f"'{key}' must be a boolean.")
    return val


def _resolve_comment_actors(payload: dict[str, Any], *, author_first: bool = False) -> tuple[str | None, str | None]:
    """Validate optional author/actor strings before DB writes and resolve effective actor."""
    clean_author = validate_optional_text(payload.get("author"))
    clean_actor = validate_optional_text(payload.get("actor"))
    if author_first:
        eff_actor = clean_author if clean_author is not None else clean_actor
    else:
        eff_actor = clean_actor if clean_actor is not None else clean_author
    return clean_author, eff_actor


async def _read_json_dict(request: Request, *, allow_empty: bool = False) -> dict[str, Any]:
    raw = await request.body()
    if not raw or not raw.strip():
        if allow_empty:
            return {}
        raise ValidationError("Request body must be a valid JSON object.")
    parsed = _decode_json_bytes(raw, context="Request body")
    if not isinstance(parsed, dict):
        raise ValidationError("Request JSON body must be an object.")
    return parsed


def create_app(data_dir: str | Path | None = None) -> FastAPI:
    """Create and configure FastAPI app backed by IssueStore(data_dir)."""
    store = IssueStore(data_dir)
    shutdown_event = asyncio.Event()
    stop_flag = threading.Event()

    @asynccontextmanager
    async def _lifespan(app_inst: FastAPI):
        app_inst.state.shutdown_event = shutdown_event
        app_inst.state.stop_flag = stop_flag
        loop = asyncio.get_running_loop()
        prev_handlers: dict[int, Any] = {}
        if threading.current_thread() is threading.main_thread():
            for sig in (signal.SIGINT, signal.SIGTERM):
                try:
                    prev = signal.getsignal(sig)
                except (ValueError, OSError):
                    continue
                prev_handlers[sig] = prev

                def _make_handler(previous: Any):
                    def _on_sig(signum: int, frame: Any) -> None:
                        stop_flag.set()
                        try:
                            loop.call_soon_threadsafe(shutdown_event.set)
                        except RuntimeError:
                            pass
                        if callable(previous):
                            previous(signum, frame)

                    return _on_sig

                try:
                    signal.signal(sig, _make_handler(prev))
                except (ValueError, OSError):
                    prev_handlers.pop(sig, None)
        try:
            yield
        finally:
            stop_flag.set()
            shutdown_event.set()
            if threading.current_thread() is threading.main_thread():
                for restore_sig, prev in prev_handlers.items():
                    try:
                        signal.signal(restore_sig, prev)
                    except (ValueError, OSError):
                        pass
            store.close()

    app = FastAPI(title="iTrack Issue Tracker", version=VERSION, lifespan=_lifespan)
    app.state.store = store
    app.state.shutdown_event = shutdown_event
    app.state.stop_flag = stop_flag

    @app.exception_handler(ITrackError)
    async def _handle_itrack_error(_: Request, exc: ITrackError) -> JSONResponse:
        return _error_response(exc.status_code, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def _handle_request_validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        return _error_response(400, "validation_error", f"Invalid request parameters: {exc.errors()}")

    @app.get("/", response_class=HTMLResponse)
    @app.get("/ui", response_class=HTMLResponse)
    async def serve_ui() -> HTMLResponse:
        return HTMLResponse(content=render_spa_html(), status_code=200)

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        prov = store.provenance_info()
        return {
            "status": "ok",
            "data_dir": str(store.data_dir),
            "pid": os.getpid(),
            "version": VERSION,
            "workspace_id": prov["workspace_id"],
            "provenance_verified": True,
        }

    @app.get("/api/features")
    async def list_features() -> dict[str, Any]:
        return {"features": FEATURES_CATALOG, "total": len(FEATURES_CATALOG)}

    @app.get("/api/meta")
    async def get_meta() -> dict[str, Any]:
        return store.get_metadata_options()

    @app.post("/api/assets", status_code=201)
    async def upload_asset(
        file: UploadFile = File(...),
        alt: str = Form(""),
    ) -> dict[str, Any]:
        content = await file.read()
        return store.save_asset(
            content,
            filename=file.filename or "upload.png",
            mime_type=file.content_type,
            alt=alt,
        )

    @app.get("/api/assets/{asset_id}")
    async def download_asset(asset_id: str) -> FileResponse:
        file_path, meta = store.get_asset(asset_id)
        return FileResponse(
            path=str(file_path),
            media_type=meta["mime_type"],
            filename=meta["original_filename"],
        )

    @app.delete("/api/assets/{asset_id}")
    async def delete_asset_endpoint(asset_id: str) -> dict[str, Any]:
        deleted_ids = store.delete_orphan_assets([asset_id])
        return {"deleted": asset_id.strip() in deleted_ids, "asset_id": asset_id}

    @app.get("/api/issues")
    async def list_issues_endpoint(
        page: int = Query(1),
        per_page: int = Query(10),
        page_size: int | None = Query(None),
        status: list[str] | None = Query(None),
        priority: list[str] | None = Query(None),
        issue_type: list[str] | None = Query(None),
        type: list[str] | None = Query(None),
        label: list[str] | None = Query(None),
        assignee: str | None = Query(None),
        reporter: str | None = Query(None),
        milestone: str | None = Query(None),
        created_from: str | None = Query(None),
        created_to: str | None = Query(None),
        updated_from: str | None = Query(None),
        updated_to: str | None = Query(None),
        search: str | None = Query(None),
        q: str | None = Query(None),
        sort_by: str = Query("number"),
        sort_order: str = Query("asc"),
        include_archived: bool = Query(False),
        archived_only: bool = Query(False),
        ready_only: bool = Query(False),
        parent_number: str | None = Query(None),
    ) -> dict[str, Any]:
        eff_per_page = page_size if page_size is not None else per_page
        eff_type = issue_type if issue_type is not None else type
        eff_search = search if search is not None else q
        eff_parent = parent_number if (parent_number is not None and parent_number.strip() != "") else None
        return store.list_issues(
            page=page,
            per_page=eff_per_page,
            status=status,
            priority=priority,
            issue_type=eff_type,
            labels=label,
            assignee=assignee,
            reporter=reporter,
            milestone=milestone,
            created_from=created_from,
            created_to=created_to,
            updated_from=updated_from,
            updated_to=updated_to,
            search=eff_search,
            sort_by=sort_by,
            sort_order=sort_order,
            include_archived=include_archived,
            archived_only=archived_only,
            ready_only=ready_only,
            parent_number=eff_parent,
        )

    @app.get("/api/issues/ready")
    async def list_ready_issues_endpoint(
        page: int = Query(1),
        per_page: int = Query(10),
        page_size: int | None = Query(None),
        limit: int | None = Query(None),
        issue_type: list[str] | None = Query(None),
        type: list[str] | None = Query(None),
        priority: list[str] | None = Query(None),
        label: list[str] | None = Query(None),
        assignee: str | None = Query(None),
        reporter: str | None = Query(None),
        milestone: str | None = Query(None),
        search: str | None = Query(None),
        q: str | None = Query(None),
    ) -> dict[str, Any]:
        eff_per_page = limit if limit is not None else (page_size if page_size is not None else per_page)
        eff_type = issue_type if issue_type is not None else type
        eff_search = search if search is not None else q
        return store.list_ready_issues(
            page=page,
            per_page=eff_per_page,
            issue_type=eff_type,
            priority=priority,
            labels=label,
            assignee=assignee,
            reporter=reporter,
            milestone=milestone,
            search=eff_search,
        )

    @app.post("/api/issues/claim-next")
    async def claim_next_issue_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        eff_type = payload["issue_type"] if "issue_type" in payload else payload.get("type")
        return store.claim_next_issue(
            actor=payload.get("actor"),
            issue_type=eff_type,
            priority=payload.get("priority"),
            labels=payload.get("labels"),
            milestone=payload.get("milestone"),
        )

    @app.get("/api/issues/similar")
    async def find_similar_issues_endpoint(
        q: str = Query(...),
        limit: int = Query(5),
        include_closed: bool = Query(True),
        exclude: str | None = Query(None),
    ) -> dict[str, Any]:
        return find_similar_issues(
            store,
            q,
            limit=limit,
            include_closed=include_closed,
            exclude_number=exclude,
        )

    @app.get("/api/search")
    async def unified_search_endpoint(
        q: str = Query(""),
        mode: str = Query("grouped"),
        entity: list[str] | None = Query(None),
        in_fields: list[str] | None = Query(None, alias="in"),
        regex: bool = Query(False),
        fuzzy: bool = Query(False),
        facets: bool = Query(True),
        explain: bool = Query(False),
        compact: bool = Query(False),
        max_tokens: int = Query(1500),
        sort: str | None = Query(None),
        sort_order: str | None = Query(None),
        page: int = Query(1),
        per_page: int = Query(20),
        include_archived: bool = Query(False),
        archived_only: bool = Query(False),
        record_history: bool = Query(True),
        actor: str | None = Query(None),
        status: list[str] | None = Query(None),
        priority: list[str] | None = Query(None),
        type: list[str] | None = Query(None),
        label: list[str] | None = Query(None),
        assignee: str | None = Query(None),
        reporter: str | None = Query(None),
        milestone: str | None = Query(None),
        tag: str | None = Query(None),
        ready_only: bool = Query(False),
        parent: str | None = Query(None),
    ) -> dict[str, Any]:
        return execute_unified_search(
            store,
            q,
            mode=mode,
            entities=entity,
            in_fields=in_fields,
            regex=regex,
            fuzzy=fuzzy,
            facets=facets,
            explain=explain,
            compact=compact,
            max_tokens=max_tokens,
            sort=sort,
            sort_order=sort_order,
            page=page,
            per_page=per_page,
            include_archived=include_archived,
            archived_only=archived_only,
            record_history=record_history,
            actor=actor,
            statuses=status,
            priorities=priority,
            issue_types=type,
            labels=label,
            assignee=assignee,
            reporter=reporter,
            milestone=milestone,
            tag=tag,
            ready_only=ready_only,
            parent_number=parent,
        )

    @app.get("/api/search/history")
    async def list_search_history_endpoint(limit: int = Query(20)) -> dict[str, Any]:
        items = store.list_search_history(limit=limit)
        return {"ok": True, "total": len(items), "items": items}

    @app.delete("/api/search/history")
    async def clear_search_history_endpoint() -> dict[str, Any]:
        return store.clear_search_history()

    @app.get("/api/search/help")
    async def search_help_endpoint() -> dict[str, Any]:
        return {"ok": True, **SEARCH_SYNTAX_GUIDE}

    @app.post("/api/issues", status_code=201)
    async def create_issue_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        raw_status = payload.get("status")
        raw_priority = payload.get("priority")
        raw_type = payload["issue_type"] if "issue_type" in payload else payload.get("type")
        raw_parent = payload.get("parent_number")
        eff_parent = None if (raw_parent is None or str(raw_parent).strip() == "") else raw_parent
        tpl_name = payload.get("template")
        created = store.create_issue(
            summary=payload.get("summary"),  # type: ignore[arg-type]
            description=payload.get("description"),
            status="open" if raw_status is None else raw_status,
            priority=raw_priority if tpl_name else ("medium" if raw_priority is None else raw_priority),
            issue_type=raw_type if tpl_name else ("task" if raw_type is None else raw_type),
            labels=payload.get("labels"),
            assignee=payload.get("assignee"),
            reporter=payload.get("reporter"),
            milestone=payload.get("milestone"),
            due_date=payload.get("due_date"),
            relationships=payload.get("relationships"),
            parent_number=eff_parent,
            checklist=payload.get("checklist"),
            file_scopes=payload.get("file_scopes"),
            template=tpl_name,
            allow_secrets=_opt_bool(payload, "allow_secrets", False),
            redact_secrets=_opt_bool(payload, "redact_secrets", False),
            actor=payload.get("actor"),
        )
        if _opt_bool(payload, "check_duplicates", False):
            sim = find_similar_issues(
                store,
                f"{created['summary']} {created['description_text'][:200]}",
                exclude_number=created["number"],
                limit=5,
            )
            created["similar_issues"] = sim["matches"]
        return created

    @app.post("/api/issues/bulk")
    async def bulk_issues_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        raw_action = payload.get("action")
        if not isinstance(raw_action, str):
            raise ValidationError("Bulk action must be 'update' or 'delete'.")
        action = raw_action.strip().lower()
        issue_numbers = payload.get("issue_numbers")
        if not isinstance(issue_numbers, list):
            raise ValidationError("'issue_numbers' must be a list of issue numbers.")
        actor = payload.get("actor")

        if action == "delete":
            return store.bulk_delete(issue_numbers, actor=actor)
        if action == "update":
            for req_field in ("status", "priority", "issue_type", "type"):
                if req_field in payload and payload[req_field] is None:
                    raise ValidationError(f"'{req_field}' cannot be null.")
            assignee_arg: Any = ...
            if _opt_bool(payload, "unassign", False):
                assignee_arg = None
            elif "assignee" in payload:
                assignee_arg = payload.get("assignee")
            issue_type_val = payload["issue_type"] if "issue_type" in payload else payload.get("type")
            return store.bulk_update(
                issue_numbers,
                status=payload.get("status"),
                priority=payload.get("priority"),
                issue_type=issue_type_val,
                assignee=assignee_arg,
                add_labels=payload.get("add_labels"),
                remove_labels=payload.get("remove_labels"),
                set_labels=payload.get("set_labels"),
                actor=actor,
            )
        raise ValidationError("Bulk action must be 'update' or 'delete'.")

    @app.get("/api/issues/{number}")
    async def get_issue_endpoint(number: str, request: Request, response: Response) -> dict[str, Any]:
        issue = attach_http_urls_to_media(store.get_issue(number), str(request.base_url))
        if isinstance(issue, dict) and issue.get("updated_at"):
            response.headers["ETag"] = f'"{issue["updated_at"]}"'
        return issue

    @app.get("/api/issues/{number}/context")
    async def get_issue_context_endpoint(
        number: str,
        request: Request,
        compact: bool = Query(False),
        max_tokens: int = Query(1500),
    ) -> dict[str, Any]:
        if compact:
            return pack_compact_issue_context(store, number, max_tokens=max_tokens)
        return attach_http_urls_to_media(store.get_issue_context(number), str(request.base_url))

    @app.patch("/api/issues/{number}")
    async def update_issue_endpoint(
        number: str,
        request: Request,
        response: Response,
        if_match: str | None = Header(None, alias="If-Match"),
    ) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        for req_field in ("summary", "description", "status", "priority", "issue_type", "type"):
            if req_field in payload and payload[req_field] is None:
                raise ValidationError(f"'{req_field}' cannot be null.")

        assignee_arg: Any = ...
        if _opt_bool(payload, "unassign", False):
            assignee_arg = None
        elif "assignee" in payload:
            assignee_arg = payload.get("assignee")

        milestone_arg: Any = ...
        if _opt_bool(payload, "clear_milestone", False):
            milestone_arg = None
        elif "milestone" in payload:
            milestone_arg = payload.get("milestone")

        due_date_arg: Any = ...
        if _opt_bool(payload, "clear_due_date", False):
            due_date_arg = None
        elif "due_date" in payload:
            due_date_arg = payload.get("due_date")

        reporter_arg: Any = ...
        if _opt_bool(payload, "clear_reporter", False):
            reporter_arg = None
        elif "reporter" in payload:
            reporter_arg = payload.get("reporter")

        parent_arg: Any = ...
        if _opt_bool(payload, "clear_parent", False):
            parent_arg = None
        elif "parent_number" in payload:
            raw_parent = payload.get("parent_number")
            parent_arg = None if (raw_parent is None or str(raw_parent).strip() == "") else raw_parent

        issue_type_val = payload["issue_type"] if "issue_type" in payload else payload.get("type")
        scopes_arg: Any = ...
        if _opt_bool(payload, "clear_scopes", False):
            scopes_arg = []
        elif "file_scopes" in payload:
            scopes_arg = payload.get("file_scopes")

        exp_upd = payload.get("expected_updated_at")
        if ("expected_updated_at" not in payload or exp_upd is None) and if_match is not None:
            exp_upd = if_match

        updated = store.update_issue(
            number,
            summary=payload.get("summary"),
            description=payload.get("description"),
            status=payload.get("status"),
            priority=payload.get("priority"),
            issue_type=issue_type_val,
            assignee=assignee_arg,
            reporter=reporter_arg,
            milestone=milestone_arg,
            due_date=due_date_arg,
            parent_number=parent_arg,
            set_labels=payload.get("set_labels"),
            add_labels=payload.get("add_labels"),
            remove_labels=payload.get("remove_labels"),
            file_scopes=scopes_arg,
            require_checklist_complete=_opt_bool(payload, "require_checklist_complete", False),
            require_green_verify=_opt_bool(payload, "require_green_verify", False),
            require_approved=_opt_bool(payload, "require_approved", False),
            expected_updated_at=exp_upd,
            allow_secrets=_opt_bool(payload, "allow_secrets", False),
            redact_secrets=_opt_bool(payload, "redact_secrets", False),
            actor=payload.get("actor"),
        )
        if updated.get("updated_at"):
            response.headers["ETag"] = f'"{updated["updated_at"]}"'
        return updated

    @app.post("/api/issues/{number}/claim")
    async def claim_issue_endpoint(number: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        return store.claim_issue(
            number,
            actor=payload.get("actor"),
            force=_opt_bool(payload, "force", False),
            ttl=payload.get("ttl"),
            strict_scopes=_opt_bool(payload, "strict_scopes", False),
        )

    @app.post("/api/issues/{number}/heartbeat")
    async def heartbeat_issue_endpoint(number: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        return store.heartbeat_issue(
            number,
            actor=payload.get("actor"),
            ttl=payload.get("ttl", "30m"),
        )

    @app.get("/api/claims/stale")
    async def list_stale_claims_endpoint() -> dict[str, Any]:
        stale = store.list_stale_claims()
        return {"ok": True, "count": len(stale), "items": stale}

    @app.post("/api/claims/reap-stale")
    async def reap_stale_claims_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        return store.reap_stale_claims(
            reset_status=str(payload.get("reset_status") or "open"),
            dry_run=_opt_bool(payload, "dry_run", False),
            actor=payload.get("actor"),
        )

    @app.put("/api/issues/{number}/scopes")
    async def set_issue_scopes_endpoint(number: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        return store.set_issue_scopes(
            number,
            payload.get("file_scopes"),
            mode=str(payload.get("mode") or "set"),
            actor=payload.get("actor"),
        )

    @app.get("/api/issues/{number}/scope-conflicts")
    async def check_scope_conflicts_endpoint(number: str) -> dict[str, Any]:
        return store.check_scope_conflicts(number)

    @app.get("/api/issues/{number}/reviews")
    async def list_issue_reviews_endpoint(number: str) -> dict[str, Any]:
        iss = store.get_issue(number)
        return {"issue_number": iss["number"], "review_state": iss["review_state"], "reviews": iss["reviews"]}

    @app.post("/api/issues/{number}/review")
    async def review_issue_endpoint(number: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        raw_act = str(payload.get("action") or "").strip().lower().replace("-", "_")
        note = str(payload.get("note") or "")
        actor = payload.get("actor")
        if raw_act == "request":
            return store.request_review(number, actor=actor, note=note, keep_status=_opt_bool(payload, "keep_status", False))
        if raw_act == "approve":
            return store.approve_review(number, actor=actor, note=note)
        if raw_act == "changes_requested":
            return store.request_changes(
                number,
                actor=actor,
                note=note,
                move_to_in_progress=_opt_bool(payload, "move_to_in_progress", False),
            )
        raise ValidationError("review action must be 'request', 'approve', or 'changes_requested'.")

    @app.get("/api/reviews")
    async def list_all_reviews_endpoint(state: str | None = Query(None)) -> dict[str, Any]:
        items = store.list_reviews(state=state if (state and state.strip()) else None)
        return {"ok": True, "count": len(items), "items": items}

    @app.get("/api/issues/{number}/verifications")
    async def list_verifications_endpoint(number: str) -> dict[str, Any]:
        num = parse_issue_number(number)
        items = store.list_verifications(num)
        return {"issue_number": num, "count": len(items), "verifications": items, "latest": items[-1] if items else None}

    @app.post("/api/issues/{number}/verifications", status_code=201)
    async def record_verification_endpoint(number: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        exit_code_val = _opt_int(payload, "exit_code", 0, required=True)
        return store.record_verification(
            number,
            command=str(payload.get("command") or ""),
            exit_code=exit_code_val,
            status=payload.get("status"),
            passed_count=payload.get("passed_count"),
            failed_count=payload.get("failed_count"),
            skipped_count=payload.get("skipped_count"),
            duration_ms=payload.get("duration_ms"),
            commit_sha=payload.get("commit_sha"),
            excerpt=str(payload.get("excerpt") or ""),
            allow_secrets=_opt_bool(payload, "allow_secrets", False),
            redact_secrets=_opt_bool(payload, "redact_secrets", False),
            actor=payload.get("actor"),
        )

    @app.get("/api/issues/{number}/graph")
    async def get_issue_graph_endpoint(number: str) -> dict[str, Any]:
        return store.get_dependency_graph(number)

    @app.get("/api/issues/{number}/checklist")
    async def list_checklist_endpoint(number: str) -> dict[str, Any]:
        num = parse_issue_number(number)
        items = store.list_checklist(num)
        done = sum(1 for it in items if it.get("completed"))
        total = len(items)
        return {
            "issue_number": num,
            "checklist": items,
            "progress": {"done": done, "total": total, "pct": round((done / total) * 100.0, 1) if total else 0.0},
        }

    @app.post("/api/issues/{number}/checklist", status_code=201)
    async def add_checklist_endpoint(number: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        return store.add_checklist_item(
            number,
            payload.get("title"),  # type: ignore[arg-type]
            completed=_opt_bool(payload, "completed", False),
            position=payload.get("position"),
            actor=payload.get("actor"),
        )

    @app.patch("/api/issues/{number}/checklist/{item_id}")
    async def update_checklist_endpoint(number: str, item_id: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        completed_arg: bool | None = None
        if "completed" in payload:
            if payload["completed"] is None or not isinstance(payload["completed"], bool):
                raise ValidationError("'completed' must be a boolean.")
            completed_arg = payload["completed"]
        return store.update_checklist_item(
            number,
            item_id,
            title=payload.get("title"),
            completed=completed_arg,
            position=payload.get("position"),
            actor=payload.get("actor"),
        )

    @app.post("/api/issues/{number}/checklist/{item_id}/toggle")
    async def toggle_checklist_endpoint(number: str, item_id: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        return store.toggle_checklist_item(number, item_id, actor=payload.get("actor"))

    @app.delete("/api/issues/{number}/checklist/{item_id}")
    async def delete_checklist_endpoint(number: str, item_id: str) -> dict[str, Any]:
        return store.delete_checklist_item(number, item_id)

    @app.get("/api/issues/{number}/subissues")
    async def list_subissues_endpoint(number: str) -> dict[str, Any]:
        return store.list_subissues(number)

    @app.post("/api/issues/{number}/subissues", status_code=201)
    async def create_subissue_endpoint(number: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        raw_status = payload.get("status")
        raw_priority = payload.get("priority")
        raw_type = payload["issue_type"] if "issue_type" in payload else payload.get("type")
        return store.create_subissue(
            number,
            summary=payload.get("summary"),  # type: ignore[arg-type]
            description=payload.get("description"),  # type: ignore[arg-type]
            status="open" if raw_status is None else raw_status,
            priority="medium" if raw_priority is None else raw_priority,
            issue_type="task" if raw_type is None else raw_type,
            labels=payload.get("labels"),
            assignee=payload.get("assignee"),
            reporter=payload.get("reporter"),
            milestone=payload.get("milestone"),
            due_date=payload.get("due_date"),
            relationships=payload.get("relationships"),
            checklist=payload.get("checklist"),
            file_scopes=payload.get("file_scopes"),
            template=payload.get("template"),
            allow_secrets=_opt_bool(payload, "allow_secrets", False),
            redact_secrets=_opt_bool(payload, "redact_secrets", False),
            actor=payload.get("actor"),
        )

    @app.get("/api/issues/{number}/commits")
    async def list_commits_endpoint(number: str) -> dict[str, Any]:
        num = parse_issue_number(number)
        return {"issue_number": num, "commits": store.list_commits(num)}

    @app.post("/api/issues/{number}/commits", status_code=201)
    async def link_commit_endpoint(number: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        raw_sha = payload.get("sha")
        if not isinstance(raw_sha, str) or not raw_sha.strip():
            raise ValidationError("'sha' is required.")
        repo_path = payload.get("repo_path")
        inspected: dict[str, Any] | None = None
        if repo_path is not None:
            inspected = inspect_git_commit(raw_sha, repo_path=repo_path)
        else:
            try:
                inspected = inspect_git_commit(raw_sha)
            except ValidationError:
                inspected = None
        return store.link_commit(
            number,
            inspected["sha"] if inspected else raw_sha,
            branch=str(payload.get("branch")) if payload.get("branch") is not None else (inspected["branch"] if inspected else ""),
            author=str(payload.get("author")) if payload.get("author") is not None else (inspected["author"] if inspected else ""),
            committed_at=payload.get("committed_at") or (inspected["committed_at"] if inspected else None),
            subject=str(payload.get("subject")) if payload.get("subject") is not None else (inspected["subject"] if inspected else ""),
            files=payload.get("files") if payload.get("files") is not None else (inspected["files"] if inspected else []),
            link_kind=payload.get("link_kind") or payload.get("kind") or "refs",
            actor=payload.get("actor"),
        )

    @app.delete("/api/issues/{number}/commits/{commit_id}")
    async def unlink_commit_endpoint(number: str, commit_id: str) -> dict[str, Any]:
        return store.unlink_commit(number, commit_id)

    @app.post("/api/issues/{number}/close")
    async def close_issue_endpoint(number: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        return store.close_issue(
            number,
            require_checklist_complete=_opt_bool(payload, "require_checklist_complete", False),
            require_green_verify=_opt_bool(payload, "require_green_verify", False),
            require_approved=_opt_bool(payload, "require_approved", False),
            actor=payload.get("actor"),
        )

    @app.post("/api/issues/{number}/reopen")
    async def reopen_issue_endpoint(number: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        return store.reopen_issue(number, actor=payload.get("actor"))

    @app.post("/api/issues/{number}/clone", status_code=201)
    async def clone_issue_endpoint(number: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        return store.clone_issue(number, summary=payload.get("summary"), actor=payload.get("actor"))

    @app.post("/api/issues/{number}/archive")
    async def archive_issue_endpoint(number: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        return store.archive_issue(number, actor=payload.get("actor"))

    @app.post("/api/issues/{number}/restore")
    async def restore_issue_endpoint(number: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        return store.restore_issue(number, actor=payload.get("actor"))

    @app.delete("/api/issues/{number}")
    async def delete_issue_endpoint(number: str) -> dict[str, Any]:
        return store.delete_issue(number)

    @app.get("/api/issues/{number}/relationships")
    async def list_relationships_endpoint(number: str) -> dict[str, Any]:
        issue = store.get_issue(number)
        return {"issue_number": issue["number"], "relationships": issue["relationships"]}

    @app.post("/api/issues/{number}/relationships", status_code=201)
    async def add_relationship_endpoint(number: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        return store.add_relationship(
            number,
            relation_type=str(payload.get("relation_type") or ""),
            target_number=payload.get("target_number", ""),
            actor=payload.get("actor"),
        )

    @app.delete("/api/issues/{number}/relationships/{relationship_id}")
    async def delete_relationship_endpoint(number: str, relationship_id: int) -> dict[str, Any]:
        return store.remove_relationship(number, relationship_id=relationship_id)

    @app.get("/api/git-head")
    async def git_head_endpoint(
        repo_path: str | None = Query(None),
        diff_stat: bool = Query(False),
    ) -> dict[str, Any]:
        info = inspect_git_head(repo_path=repo_path)
        if diff_stat:
            info["diff_stat"] = inspect_git_diff_stat(repo_path=repo_path)
        return info

    @app.get("/api/comments")
    async def list_all_comments_endpoint(
        request: Request,
        page: str = Query("1"),
        per_page: str = Query("10"),
        issue_number: str | None = Query(None),
        author: str | None = Query(None),
        search: str | None = Query(None),
        tag: str | None = Query(None),
        sort_order: str | None = Query(None),
        include_archived: bool = Query(False),
    ) -> dict[str, Any]:
        issue_arg = issue_number if (issue_number is not None and issue_number.strip() != "") else None
        tag_arg = tag if (tag is not None and tag.strip() != "") else None
        res = store.list_comments_paginated(
            issue_number=issue_arg,
            page=page,
            per_page=per_page,
            author=author,
            search=search,
            tags=tag_arg,
            sort_order=sort_order,
            include_archived=include_archived,
        )
        return attach_http_urls_to_media(res, str(request.base_url))

    @app.get("/api/comments/{comment_id}")
    async def get_comment_by_id_endpoint(comment_id: str, request: Request) -> dict[str, Any]:
        return attach_http_urls_to_media(store.get_comment_by_id(comment_id), str(request.base_url))

    @app.get("/api/issues/{number}/comments")
    async def list_comments_endpoint(
        number: str,
        request: Request,
        page: str | None = Query(None),
        per_page: str | None = Query(None),
        author: str | None = Query(None),
        search: str | None = Query(None),
        tag: str | None = Query(None),
        sort_order: str | None = Query(None),
    ) -> dict[str, Any]:
        has_query = any(v is not None and v != "" for v in (page, per_page, author, search, tag, sort_order))
        if has_query:
            res = store.list_comments_paginated(
                issue_number=number,
                page=page or "1",
                per_page=per_page or "10",
                author=author,
                search=search,
                tags=tag if (tag and tag.strip()) else None,
                sort_order=sort_order,
            )
            return attach_http_urls_to_media(res, str(request.base_url))
        issue = store.get_issue(number)
        cmts = issue["comments"]
        total = len(cmts)
        res_all = {
            "issue_number": issue["number"],
            "items": cmts,
            "comments": cmts,
            "total": total,
            "page": 1,
            "per_page": max(total, 1),
            "total_pages": 1,
            "has_prev": False,
            "has_next": False,
            "first_page": 1,
            "prev_page": None,
            "next_page": None,
            "last_page": 1,
            "sort_order": "asc",
        }
        return attach_http_urls_to_media(res_all, str(request.base_url))

    def _extract_comment_traceability(payload: dict[str, Any], *, partial: bool = False) -> tuple[dict[str, Any], bool]:
        auto_git = _opt_bool(payload, "auto_git", False)
        repo_path = validate_optional_text(payload.get("repo_path"))
        keys = ("commit_sha", "git_branch", "release_tag", "release_status", "commit_url", "release_url")
        has_any = auto_git or any(k in payload for k in keys)
        if partial and not has_any:
            return {k: _STORE_UNSET for k in keys}, False
        resolved = resolve_comment_traceability_with_git(
            commit_sha=payload.get("commit_sha") if "commit_sha" in payload else None,
            git_branch=payload.get("git_branch") if "git_branch" in payload else None,
            release_tag=payload.get("release_tag") if "release_tag" in payload else None,
            release_status=payload.get("release_status") if "release_status" in payload else None,
            commit_url=payload.get("commit_url") if "commit_url" in payload else None,
            release_url=payload.get("release_url") if "release_url" in payload else None,
            auto_git=auto_git,
            repo_path=repo_path,
        )
        if not partial:
            return resolved, has_any
        out: dict[str, Any] = {}
        for k in keys:
            if k in payload or (auto_git and resolved[k] is not None) or (
                k in ("commit_url", "release_url") and resolved[k] is not None
            ):
                out[k] = resolved[k]
            else:
                out[k] = _STORE_UNSET
        return out, has_any

    @app.post("/api/issues/{number}/comments", status_code=201)
    async def add_comment_endpoint(number: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        raw_status = payload.get("status")
        target_status = validate_enum(raw_status, VALID_STATUSES, "status") if raw_status is not None else None
        clean_author, eff_actor = _resolve_comment_actors(payload)
        trace_kw, _ = _extract_comment_traceability(payload, partial=False)
        body_raw = payload.get("body")
        if _opt_bool(payload, "include_diff_stat", False) and isinstance(body_raw, str):
            stat_html = format_diff_stat_html(inspect_git_diff_stat(repo_path=validate_optional_text(payload.get("repo_path"))))
            if stat_html:
                body_raw = f"{body_raw}\n{stat_html}"
        _prevalidate_comment_status(store, number, target_status)
        cmt = store.add_comment(
            number,
            body_raw,  # type: ignore[arg-type]
            author=clean_author,
            tags=payload.get("tags"),
            allow_secrets=_opt_bool(payload, "allow_secrets", False),
            redact_secrets=_opt_bool(payload, "redact_secrets", False),
            **trace_kw,
        )
        if target_status is not None:
            store.update_issue(number, status=target_status, actor=eff_actor)
        return cmt

    @app.post("/api/issues/{number}/comments/sync")
    async def sync_comment_endpoint(number: str, request: Request) -> JSONResponse:
        payload = await _read_json_dict(request)
        raw_status = payload.get("status")
        target_status = validate_enum(raw_status, VALID_STATUSES, "status") if raw_status is not None else None
        replace_latest = _opt_bool(payload, "replace_latest", False)
        _, eff_actor = _resolve_comment_actors(payload, author_first=True)
        is_update_target = payload.get("comment_id") is not None or replace_latest
        trace_kw, _ = _extract_comment_traceability(payload, partial=is_update_target)
        body_raw = payload.get("body")
        if _opt_bool(payload, "include_diff_stat", False) and isinstance(body_raw, str):
            stat_html = format_diff_stat_html(inspect_git_diff_stat(repo_path=validate_optional_text(payload.get("repo_path"))))
            if stat_html:
                body_raw = f"{body_raw}\n{stat_html}"
        _prevalidate_comment_status(store, number, target_status)
        cmt = store.sync_comment(
            number,
            body_raw,
            comment_id=payload.get("comment_id"),
            replace_latest=replace_latest,
            author=eff_actor,
            tags=payload.get("tags"),
            allow_secrets=_opt_bool(payload, "allow_secrets", False),
            redact_secrets=_opt_bool(payload, "redact_secrets", False),
            **trace_kw,
        )
        if target_status is not None:
            store.update_issue(number, status=target_status, actor=eff_actor)
        return JSONResponse(content=cmt, status_code=200 if cmt["is_edited"] else 201)

    @app.get("/api/issues/{number}/comments/{comment_id}")
    async def get_comment_endpoint(number: str, comment_id: str, request: Request) -> dict[str, Any]:
        return attach_http_urls_to_media(store.get_comment(number, comment_id), str(request.base_url))

    @app.patch("/api/issues/{number}/comments/{comment_id}")
    async def update_comment_endpoint(number: str, comment_id: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        raw_status = payload.get("status")
        target_status = validate_enum(raw_status, VALID_STATUSES, "status") if raw_status is not None else None
        _, eff_actor = _resolve_comment_actors(payload)
        trace_kw, has_trace = _extract_comment_traceability(payload, partial=True)
        tags_arg = payload.get("tags") if "tags" in payload else _STORE_UNSET
        _prevalidate_comment_status(store, number, target_status)
        if "body" in payload:
            if payload["body"] is None:
                raise ValidationError("'body' cannot be null.")
            cmt = store.update_comment(
                number,
                comment_id,
                payload["body"],
                actor=eff_actor,
                tags=tags_arg,
                allow_secrets=_opt_bool(payload, "allow_secrets", False),
                redact_secrets=_opt_bool(payload, "redact_secrets", False),
                **trace_kw,
            )
        elif has_trace or tags_arg is not _STORE_UNSET:
            cmt = store.update_comment(
                number,
                comment_id,
                None,
                actor=eff_actor,
                tags=tags_arg,
                **trace_kw,
            )
        else:
            if target_status is None:
                raise ValidationError("Provide 'body', tags, traceability metadata, or 'status' to update comment.")
            cmt = store.get_comment(number, comment_id)
        if target_status is not None:
            store.update_issue(number, status=target_status, actor=eff_actor)
        return cmt

    @app.post("/api/issues/{number}/comments/{comment_id}/append")
    async def append_comment_endpoint(number: str, comment_id: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        raw_status = payload.get("status")
        target_status = validate_enum(raw_status, VALID_STATUSES, "status") if raw_status is not None else None
        as_sync = _opt_bool(payload, "as_sync_point", False)
        _, eff_actor = _resolve_comment_actors(payload)
        trace_kw, _ = _extract_comment_traceability(payload, partial=True)
        _prevalidate_comment_status(store, number, target_status)
        cmt = store.append_comment(
            number,
            comment_id,
            payload.get("body"),  # type: ignore[arg-type]
            actor=eff_actor,
            as_sync_point=as_sync,
            allow_secrets=_opt_bool(payload, "allow_secrets", False),
            redact_secrets=_opt_bool(payload, "redact_secrets", False),
            **trace_kw,
        )
        if target_status is not None:
            store.update_issue(number, status=target_status, actor=eff_actor)
        return cmt

    @app.delete("/api/issues/{number}/comments/{comment_id}")
    async def delete_comment_endpoint(number: str, comment_id: str) -> dict[str, Any]:
        return store.delete_comment(number, comment_id)

    @app.get("/api/issues/{number}/attachments")
    async def list_attachments_endpoint(
        number: str,
        comment_id: str | None = Query(None),
    ) -> dict[str, Any]:
        num = parse_issue_number(number)
        cid_arg = comment_id if (comment_id is not None and comment_id.strip() != "") else None
        return {
            "issue_number": num,
            "attachments": store.list_attachments(num, comment_id=cid_arg),
        }

    @app.post("/api/issues/{number}/attachments", status_code=201)
    async def add_attachment_endpoint(
        number: str,
        file: UploadFile = File(...),
        description: str = Form(""),
        comment_id: str | None = Form(None),
        actor: str | None = Form(None),
        allow_secrets: bool = Form(False),
        redact_secrets: bool = Form(False),
    ) -> dict[str, Any]:
        content = await file.read()
        cid_arg = comment_id.strip() if (comment_id is not None and comment_id.strip() != "") else None
        return store.add_attachment(
            number,
            content,
            file.filename if file.filename is not None else "attachment.bin",
            mime_type=file.content_type,
            description=description,
            comment_id=cid_arg,
            allow_secrets=allow_secrets,
            redact_secrets=redact_secrets,
            actor=actor,
        )

    @app.get("/api/issues/{number}/attachments/{attachment_id}")
    async def get_attachment_endpoint(number: str, attachment_id: str) -> dict[str, Any]:
        _, meta = store.get_attachment(number, attachment_id)
        return meta

    @app.get("/api/issues/{number}/attachments/{attachment_id}/download")
    async def download_attachment_endpoint(number: str, attachment_id: str) -> FileResponse:
        file_path, meta = store.get_attachment(number, attachment_id)
        return FileResponse(
            path=str(file_path),
            media_type=meta["mime_type"],
            filename=meta["filename"],
            content_disposition_type="attachment",
        )

    @app.delete("/api/issues/{number}/attachments/{attachment_id}")
    async def delete_attachment_endpoint(
        number: str,
        attachment_id: str,
        request: Request,
        actor: str | None = Query(None),
        comment_id: str | None = Query(None),
    ) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        eff_actor = actor if actor is not None else payload.get("actor")
        cid_arg = comment_id if (comment_id is not None and comment_id.strip() != "") else payload.get("comment_id")
        return store.remove_attachment(
            number,
            attachment_id,
            comment_id=cid_arg,
            actor=eff_actor,
        )

    @app.get("/api/issues/{number}/history")
    async def get_history_endpoint(number: str) -> dict[str, Any]:
        issue = store.get_issue(number)
        return {"issue_number": issue["number"], "activity": issue["activity"]}

    @app.get("/api/labels")
    async def list_labels_endpoint() -> dict[str, Any]:
        return {"labels": store.list_labels()}

    @app.post("/api/labels", status_code=201)
    async def create_label_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        raw_name = payload.get("name")
        name = "" if raw_name is None else raw_name
        raw_color = payload.get("color")
        color = "#3b82f6" if raw_color is None else raw_color
        return store.create_label(name=name, color=color)

    @app.patch("/api/labels/{label_name:path}")
    async def rename_label_endpoint(label_name: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        if "new_name" in payload:
            raw_new = payload.get("new_name")
            if raw_new is None:
                raise ValidationError("Label name cannot be empty.")
            new_name = raw_new
        else:
            new_name = label_name
        color = payload.get("color")
        return store.rename_label(label_name, new_name, color=color, actor=payload.get("actor"))

    @app.delete("/api/labels/{label_name:path}")
    async def delete_label_endpoint(label_name: str) -> dict[str, Any]:
        return store.delete_label(label_name)

    @app.get("/api/export")
    async def export_endpoint(
        format: str = Query("json"),
        issue: str | None = Query(None),
        status: list[str] | None = Query(None),
        priority: list[str] | None = Query(None),
        issue_type: list[str] | None = Query(None),
        type: list[str] | None = Query(None),
        label: list[str] | None = Query(None),
        assignee: str | None = Query(None),
        reporter: str | None = Query(None),
        milestone: str | None = Query(None),
        created_from: str | None = Query(None),
        created_to: str | None = Query(None),
        updated_from: str | None = Query(None),
        updated_to: str | None = Query(None),
        search: str | None = Query(None),
        q: str | None = Query(None),
        sort_by: str = Query("number"),
        sort_order: str = Query("asc"),
        include_archived: bool | None = Query(None),
        archived_only: bool = Query(False),
    ) -> Response:
        fmt = validate_enum(format, VALID_EXPORT_FORMATS, "format")
        filter_kwargs: dict[str, Any] = {
            "status": status,
            "priority": priority,
            "issue_type": issue_type if issue_type is not None else type,
            "labels": label,
            "assignee": assignee,
            "reporter": reporter,
            "milestone": milestone,
            "created_from": created_from,
            "created_to": created_to,
            "updated_from": updated_from,
            "updated_to": updated_to,
            "search": search if search is not None else q,
            "sort_by": sort_by,
            "sort_order": sort_order,
        }
        if archived_only:
            filter_kwargs["archived_only"] = True
        if include_archived is not None:
            filter_kwargs["include_archived"] = include_archived

        content = export_issues(
            store,
            fmt=fmt,  # type: ignore[arg-type]
            issue_number=issue,
            filter_kwargs=filter_kwargs,
        )
        media_map = {
            "json": ("application/json", "itrack-export.json"),
            "csv": ("text/csv", "itrack-export.csv"),
            "markdown": ("text/markdown", "itrack-export.md"),
        }
        media_type, filename = media_map[fmt]
        return Response(
            content=content,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.post("/api/import", status_code=201)
    async def import_endpoint(request: Request) -> dict[str, Any]:
        raw = await request.body()
        if not raw or not raw.strip():
            raise ValidationError("Import JSON payload cannot be empty.")
        parsed = _decode_json_bytes(raw, context="Import JSON")
        actor = parsed.get("actor") if isinstance(parsed, dict) else None
        return import_issues_json(store, parsed, actor=actor)

    @app.get("/api/board")
    async def board_endpoint(
        group_by: str | None = Query(None),
        ready_only: bool = Query(False),
        status: list[str] | None = Query(None),
        priority: list[str] | None = Query(None),
        issue_type: list[str] | None = Query(None),
        type: list[str] | None = Query(None),
        label: list[str] | None = Query(None),
        assignee: str | None = Query(None),
        reporter: str | None = Query(None),
        milestone: str | None = Query(None),
        search: str | None = Query(None),
        q: str | None = Query(None),
        include_archived: bool = Query(False),
        archived_only: bool = Query(False),
    ) -> dict[str, Any]:
        return store.get_board_data(
            group_by=group_by,
            ready_only=ready_only,
            status=status,
            priority=priority,
            issue_type=issue_type if issue_type is not None else type,
            labels=label,
            assignee=assignee,
            reporter=reporter,
            milestone=milestone,
            search=search if search is not None else q,
            include_archived=include_archived,
            archived_only=archived_only,
        )

    @app.get("/api/milestones")
    async def milestones_endpoint(include_archived: bool = Query(False)) -> dict[str, Any]:
        milestones = store.list_milestones(include_archived=include_archived)
        return {"milestones": milestones, "total": len(milestones)}

    @app.get("/api/views")
    async def list_views_endpoint() -> dict[str, Any]:
        views = store.list_saved_views()
        return {"views": views, "total": len(views)}

    @app.post("/api/views", status_code=201)
    async def create_view_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        return store.create_saved_view(
            name=payload.get("name"),  # type: ignore[arg-type]
            description=payload.get("description") or "",
            filters=payload.get("filters"),
            sort_by=payload.get("sort_by") or "number",
            sort_order=payload.get("sort_order") or "asc",
            view_mode=payload.get("view_mode") or "table",
            group_by=payload.get("group_by"),
            actor=payload.get("actor"),
        )

    @app.get("/api/views/{view_ref}")
    async def get_view_endpoint(view_ref: str) -> dict[str, Any]:
        return store.get_saved_view(view_ref)

    @app.patch("/api/views/{view_ref}")
    async def update_view_endpoint(view_ref: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        gb_arg: Any = payload.get("group_by", ...)
        return store.update_saved_view(
            view_ref,
            name=payload.get("name"),
            description=payload.get("description"),
            filters=payload.get("filters"),
            sort_by=payload.get("sort_by"),
            sort_order=payload.get("sort_order"),
            view_mode=payload.get("view_mode"),
            group_by=gb_arg,
            actor=payload.get("actor"),
        )

    @app.get("/api/views/{view_ref}/run")
    @app.post("/api/views/{view_ref}/run")
    async def run_view_endpoint(
        view_ref: str,
        page: int = Query(1),
        per_page: int = Query(10),
    ) -> dict[str, Any]:
        return store.run_saved_view(view_ref, page=page, per_page=per_page)

    @app.delete("/api/views/{view_ref}")
    async def delete_view_endpoint(view_ref: str) -> dict[str, Any]:
        return store.delete_saved_view(view_ref)

    @app.get("/api/stats")
    async def stats_endpoint(
        milestone: str | None = Query(None),
        include_archived: bool = Query(False),
    ) -> dict[str, Any]:
        return compute_workspace_stats(store, milestone=milestone, include_archived=include_archived)

    @app.post("/api/git-sync")
    async def git_sync_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        limit_raw = payload.get("limit", 100)
        if isinstance(limit_raw, bool) or not isinstance(limit_raw, int):
            raise ValidationError("'limit' must be an integer between 1 and 1000.")
        raw_repo_path = payload.get("repo_path")
        if raw_repo_path is not None and not isinstance(raw_repo_path, str):
            raise ValidationError("'repo_path' must be a string.")
        return sync_repo_commits(
            store,
            repo_path=raw_repo_path,
            since=payload.get("since"),
            limit=limit_raw,
            actor=payload.get("actor"),
        )

    @app.get("/api/git-hook")
    async def git_hook_status_endpoint(repo_path: str | None = Query(None)) -> dict[str, Any]:
        return get_git_hook_status(repo_path=repo_path)

    @app.post("/api/git-hook")
    async def git_hook_action_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        raw_action = payload.get("action")
        if not isinstance(raw_action, str):
            raise ValidationError("'action' must be 'install' or 'remove'.")
        act = raw_action.strip().lower()
        repo_path = payload.get("repo_path")
        if act == "install":
            itrack_entry = DEFAULT_REPO_ROOT / "itrack.py"
            return install_git_hook(
                repo_path=repo_path,
                itrack_script=itrack_entry if itrack_entry.is_file() else None,
                data_dir=store.data_dir,
                include_pre_commit=_opt_bool(payload, "include_pre_commit", True),
            )
        if act == "remove":
            return remove_git_hook(repo_path=repo_path)
        raise ValidationError("'action' must be 'install' or 'remove'.")

    @app.get("/api/resume")
    async def resume_briefing_endpoint(
        request: Request,
        include_closed: bool = Query(False),
        include_archived: bool = Query(False),
        status: list[str] | None = Query(None),
        limit: int = Query(50),
    ) -> dict[str, Any]:
        res = store.get_resume_briefing(
            include_closed=include_closed,
            include_archived=include_archived,
            statuses=status,
            limit=limit,
        )
        return attach_http_urls_to_media(res, str(request.base_url))

    @app.get("/api/assets/{asset_id}/meta")
    async def asset_meta_endpoint(asset_id: str, request: Request) -> dict[str, Any]:
        _fp, meta = store.get_asset(asset_id)
        return attach_http_urls_to_media({"ok": True, **meta}, str(request.base_url))

    @app.get("/api/onboard/status")
    async def onboard_status_endpoint(
        repo_path: str | None = Query(None),
        files: str | None = Query(None),
    ) -> dict[str, Any]:
        return inspect_repo_onboarding(repo_path=repo_path, data_dir=store.data_dir, files=files)

    @app.post("/api/onboard/install")
    async def onboard_install_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        return install_repo_onboarding(
            repo_path=payload.get("repo_path"),
            data_dir=store.data_dir,
            files=payload.get("files"),
            force=_opt_bool(payload, "force", False),
        )

    @app.delete("/api/onboard")
    async def onboard_remove_endpoint(
        repo_path: str | None = Query(None),
        files: str | None = Query(None),
    ) -> dict[str, Any]:
        return remove_repo_onboarding(repo_path=repo_path, data_dir=store.data_dir, files=files)

    @app.get("/api/mcp/tools")
    async def mcp_tools_endpoint() -> dict[str, Any]:
        return get_mcp_tools_manifest()

    @app.get("/api/mcp/config")
    async def mcp_config_endpoint(script_path: str = Query("itrack/itrack.py")) -> dict[str, Any]:
        return build_mcp_client_configs(script_path)

    @app.get("/api/tui/snapshot")
    async def tui_snapshot_endpoint(
        view: str = Query(DEFAULT_TUI_VIEW),
        issue: str | None = Query(None),
        width: int = Query(120),
        height: int = Query(36),
        repo_path: str | None = Query(None),
    ) -> dict[str, Any]:
        return render_tui_snapshot(
            store,
            view=view,
            issue_number=issue,
            width=width,
            height=height,
            repo_path=repo_path,
        )

    @app.get("/api/repo")
    async def get_repo_issue_endpoint(request: Request) -> dict[str, Any]:
        repo_iss = store.get_repo_issue()
        return {
            "ok": True,
            "exists": repo_iss is not None,
            "issue": attach_http_urls_to_media(repo_iss, str(request.base_url)) if repo_iss else None,
        }

    @app.post("/api/repo/ensure")
    async def ensure_repo_issue_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        res = store.ensure_repo_issue(
            summary=payload.get("summary"),
            description=payload.get("description"),
            actor=payload.get("actor"),
        )
        res["issue"] = attach_http_urls_to_media(res["issue"], str(request.base_url))
        return res

    @app.get("/api/doctor")
    async def doctor_endpoint(repo_path: str | None = Query(None)) -> dict[str, Any]:
        return run_workspace_doctor(store, repo_path=repo_path, fix=False)

    @app.post("/api/doctor/fix")
    async def doctor_fix_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        return run_workspace_doctor(
            store,
            repo_path=payload.get("repo_path"),
            fix=True,
            actor=payload.get("actor"),
        )

    @app.get("/api/ledger/status")
    async def ledger_status_endpoint() -> dict[str, Any]:
        return get_ledger_status(store)

    @app.post("/api/ledger/sync")
    async def ledger_sync_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        return sync_ledger(store, actor=payload.get("actor"))

    @app.post("/api/ledger/rebuild")
    async def ledger_rebuild_endpoint() -> dict[str, Any]:
        return rebuild_from_ledger(store)

    @app.get("/api/merge-driver/status")
    async def merge_driver_status_endpoint(repo_path: str | None = Query(None)) -> dict[str, Any]:
        return get_merge_driver_status(repo_path=repo_path)

    @app.post("/api/merge-driver/install")
    async def merge_driver_install_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        return install_merge_driver(repo_path=payload.get("repo_path"))

    @app.delete("/api/merge-driver")
    async def merge_driver_remove_endpoint(repo_path: str | None = Query(None)) -> dict[str, Any]:
        return remove_merge_driver(repo_path=repo_path)

    @app.get("/api/gc/report")
    async def gc_report_endpoint(budget_mb: float | None = Query(None)) -> dict[str, Any]:
        return inspect_gc_report(store, budget_mb=budget_mb)

    @app.post("/api/gc/run")
    async def gc_run_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        return run_workspace_gc(
            store,
            dedupe=_opt_bool(payload, "dedupe", True),
            prune_orphans=_opt_bool(payload, "prune_orphans", True),
            vacuum=_opt_bool(payload, "vacuum", True),
            dry_run=_opt_bool(payload, "dry_run", False),
            budget_mb=payload.get("budget_mb"),
            actor=payload.get("actor"),
        )

    @app.get("/api/upgrade/check")
    async def upgrade_check_endpoint(repo: str = Query("ddastoor/itrack")) -> dict[str, Any]:
        return check_for_upgrade(repo=repo)

    @app.post("/api/upgrade/apply")
    async def upgrade_apply_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        return apply_upgrade(
            target_dir=payload.get("target_dir"),
            data_dir=store.data_dir,
            repo=str(payload.get("repo") or "ddastoor/itrack"),
            zip_path=payload.get("zip_path"),
            expected_sha256=payload.get("expected_sha256"),
            refresh_onboard=_opt_bool(payload, "refresh_onboard", True),
            repo_path=payload.get("repo_path"),
            force=_opt_bool(payload, "force", False),
        )

    @app.get("/api/changelog")
    async def changelog_endpoint(
        since: str | None = Query(None),
        until: str | None = Query(None),
        milestone: str | None = Query(None),
        release_tag: str | None = Query(None),
        title: str | None = Query(None),
        include_open: bool = Query(False),
        repo_path: str | None = Query(None),
    ) -> dict[str, Any]:
        return generate_changelog(
            store,
            since=since,
            until=until,
            milestone=milestone,
            release_tag=release_tag,
            title=title,
            include_open=include_open,
            repo_path=repo_path,
        )

    @app.get("/api/templates")
    async def list_templates_endpoint() -> dict[str, Any]:
        items = store.list_templates()
        return {"ok": True, "count": len(items), "total": len(items), "templates": items}

    @app.get("/api/templates/{name}")
    async def get_template_endpoint(name: str) -> dict[str, Any]:
        return store.get_template(name)

    @app.post("/api/templates", status_code=201)
    async def create_template_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        return store.create_template(
            str(payload.get("name") or ""),
            description=str(payload.get("description") or ""),
            issue_type=str(payload.get("issue_type") or "task"),
            priority=str(payload.get("priority") or "medium"),
            labels=payload.get("labels"),
            summary_prefix=str(payload.get("summary_prefix") or ""),
            body_template=str(payload.get("body_template") or ""),
            checklist=payload.get("checklist"),
            file_scopes=payload.get("file_scopes"),
            actor=payload.get("actor"),
        )

    @app.post("/api/templates/seed")
    async def seed_templates_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        return store.seed_builtin_templates(actor=payload.get("actor"))

    @app.delete("/api/templates/{name}")
    async def delete_template_endpoint(name: str) -> dict[str, Any]:
        return store.delete_template(name)

    @app.get("/api/remote/status")
    async def remote_status_endpoint(
        provider: str | None = Query(None),
        repo: str | None = Query(None),
    ) -> dict[str, Any]:
        return get_remote_status(store, provider=provider, repo=repo)

    @app.post("/api/remote/link")
    async def remote_link_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        return store.set_remote_link(
            payload.get("issue_number", ""),
            provider=str(payload.get("provider") or ""),
            repo=str(payload.get("repo") or ""),
            remote_issue_number=payload.get("remote_issue_number", ""),
            remote_url=payload.get("remote_url"),
            actor=payload.get("actor"),
        )

    @app.post("/api/remote/pull")
    async def remote_pull_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        limit_val = _opt_int(payload, "limit", 20, min_value=1, max_value=500)
        return pull_remote_issues(
            store,
            provider=str(payload.get("provider") or ""),
            repo=str(payload.get("repo") or ""),
            state=str(payload.get("state") or "open"),
            label=payload.get("label"),
            limit=limit_val,
            token=payload.get("token"),
            api_base=payload.get("api_base"),
            dry_run=_opt_bool(payload, "dry_run", False),
            actor=payload.get("actor"),
        )

    @app.post("/api/remote/push")
    async def remote_push_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        return push_remote_issue(
            store,
            payload.get("issue_number", ""),
            provider=str(payload.get("provider") or ""),
            repo=str(payload.get("repo") or ""),
            token=payload.get("token"),
            api_base=payload.get("api_base"),
            dry_run=_opt_bool(payload, "dry_run", False),
            actor=payload.get("actor"),
        )

    @app.get("/api/inbox")
    async def inbox_endpoint(
        actor: str | None = Query(None),
        limit: int = Query(50),
    ) -> dict[str, Any]:
        return store.get_inbox_feed(actor=actor, limit=limit)

    @app.get("/api/secrets/scan")
    async def secrets_scan_endpoint() -> dict[str, Any]:
        return scan_workspace_for_secrets(store)

    @app.get("/api/backups")
    async def list_backups_endpoint() -> dict[str, Any]:
        return list_backups(store)

    @app.post("/api/backups", status_code=201)
    async def create_backup_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        keep_val = _opt_int(payload, "keep", 15, min_value=1, max_value=1000)
        return create_backup(
            store,
            reason=str(payload.get("reason") or "manual"),
            keep=keep_val,
            actor=payload.get("actor"),
        )

    @app.post("/api/backups/prune")
    async def prune_backups_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        keep_val = _opt_int(payload, "keep", 15, min_value=1, max_value=1000)
        return prune_backups(store, keep=keep_val)

    @app.post("/api/backups/{backup_id}/restore")
    async def restore_backup_endpoint(backup_id: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        return restore_backup(store, backup_id, actor=payload.get("actor"))

    @app.get("/api/hooks")
    async def list_hooks_endpoint() -> dict[str, Any]:
        return list_local_hooks(store.data_dir)

    @app.post("/api/hooks", status_code=201)
    async def add_hook_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request)
        raw_events = payload.get("events")
        if raw_events is None:
            events_arg: Any = []
        elif isinstance(raw_events, str):
            events_arg = [e.strip() for e in raw_events.split(",") if e.strip()]
        elif isinstance(raw_events, list) and all(isinstance(e, str) for e in raw_events):
            events_arg = raw_events
        else:
            raise ValidationError("'events' must be a list of event names or comma-separated string.")
        return add_local_hook(
            store.data_dir,
            name=str(payload.get("name") or ""),
            events=events_arg,
            action=str(payload.get("action") or ""),
            target=str(payload.get("target") or ""),
            enabled=_opt_bool(payload, "enabled", True),
        )

    @app.delete("/api/hooks/{hook_ref}")
    async def remove_hook_endpoint(hook_ref: str) -> dict[str, Any]:
        return remove_local_hook(store.data_dir, hook_ref)

    @app.post("/api/hooks/{hook_ref}/test")
    async def test_hook_endpoint(hook_ref: str, request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        return test_local_hook(store.data_dir, hook_ref, dry_run=_opt_bool(payload, "dry_run", False))

    @app.post("/api/pre-commit-check")
    async def pre_commit_check_endpoint(request: Request) -> dict[str, Any]:
        payload = await _read_json_dict(request, allow_empty=True)
        return run_pre_commit_check(
            store,
            repo_path=payload.get("repo_path"),
            stage_ledger=_opt_bool(payload, "stage_ledger", False),
            check_secrets=_opt_bool(payload, "check_secrets", True),
        )

    @app.get("/api/events")
    async def sse_events_endpoint(
        request: Request,
        since_id: int | None = Query(None),
        once: bool = Query(False),
        limit: int | None = Query(None),
        last_event_id: str | None = Header(None, alias="Last-Event-ID"),
    ) -> StreamingResponse:
        if since_id is not None:
            if since_id < 0:
                raise ValidationError("'since_id' must be >= 0.")
            cursor = since_id
        elif last_event_id is not None and last_event_id.strip().isdigit():
            cursor = int(last_event_id.strip())
        else:
            cursor = store.get_latest_event_id()

        if limit is not None and limit < 1:
            raise ValidationError("'limit' must be >= 1.")

        async def _event_stream():
            nonlocal cursor
            sent_events = 0
            connected_payload = json.dumps({"latest_event_id": cursor, "version": VERSION})
            yield f"event: connected\ndata: {connected_payload}\n\n"

            while not (shutdown_event.is_set() or stop_flag.is_set()):
                try:
                    batch = store.list_events_since(cursor, limit=min(100, limit - sent_events) if limit else 100)
                except Exception:
                    break
                for ev in batch:
                    cursor = int(ev["id"])
                    sent_events += 1
                    data_str = json.dumps(ev)
                    yield f"id: {cursor}\nevent: {ev['event_type']}\ndata: {data_str}\n\n"
                    if limit is not None and sent_events >= limit:
                        return
                if once:
                    return
                if await request.is_disconnected():
                    return
                try:
                    await asyncio.wait_for(shutdown_event.wait(), timeout=0.2)
                    return
                except asyncio.TimeoutError:
                    if stop_flag.is_set():
                        return
                    continue

        return StreamingResponse(
            _event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    return app
