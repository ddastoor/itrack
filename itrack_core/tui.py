"""Zero-dependency stdlib curses Terminal UI (TUI) for iTrack — 100% CLI & Web GUI Feature Parity.

Provides an interactive 8-view terminal dashboard (`resume`, `issues`, `board`,
`detail`, `comments`, `ops`, `search`, `inbox`) backed directly by `IssueStore`, with a
completely headless-testable `TuiController` + text-buffer renderer and a
deterministic non-interactive `--snapshot` mode for CI, pipes, Web UI preview,
MCP, and AI agents.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import sys
import textwrap
from typing import Any, Literal, cast

from itrack_core.analytics import compute_workspace_stats
from itrack_core.backups import create_backup, list_backups, restore_backup
from itrack_core.changelog import generate_changelog
from itrack_core.context_packer import pack_compact_issue_context
from itrack_core.exporter import export_issues, import_issues_json
from itrack_core.git_tracker import (
    format_diff_stat_html,
    get_git_hook_status,
    inspect_git_commit,
    inspect_git_diff_stat,
    inspect_git_head,
    resolve_comment_traceability_with_git,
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
    sync_ledger,
)
from itrack_core.maintenance import (
    inspect_gc_report,
    run_workspace_doctor,
    run_workspace_gc,
)
from itrack_core.models import (
    DEFAULT_TUI_VIEW,
    FEATURES_CATALOG,
    ITrackError,
    SYNC_POINT_MARKER,
    VALID_BOARD_GROUP_BY,
    VALID_COMMENT_TAGS,
    VALID_EXPORT_FORMATS,
    VALID_HOOK_ACTIONS,
    VALID_ISSUE_TYPES,
    VALID_PRIORITIES,
    VALID_RELATIONSHIP_TYPES,
    VALID_RELEASE_STATUSES,
    VALID_REMOTE_PROVIDERS,
    VALID_SEARCH_ENTITIES,
    VALID_SORT_FIELDS,
    VALID_STATUSES,
    VALID_TUI_VIEWS,
    VERSION,
    ValidationError,
    format_timestamp_seconds,
    normalize_comment_tags,
    normalize_file_scopes,
    normalize_label_list,
    parse_comment_id,
    parse_issue_number,
    parse_positive_int,
    validate_enum,
)
from itrack_core.onboarding import (
    inspect_repo_onboarding,
    install_repo_onboarding,
    remove_repo_onboarding,
)
from itrack_core.remote_sync import get_remote_status
from itrack_core.richtext import render_rich_html_for_cli
from itrack_core.search_engine import execute_unified_search
from itrack_core.secrets_guard import scan_workspace_for_secrets
from itrack_core.server_ctl import get_server_status, start_server, stop_server
from itrack_core.similarity import find_similar_issues
from itrack_core.storage import IssueStore
from itrack_core.upgrader import check_for_upgrade

BOARD_STATUS_ORDER: tuple[str, ...] = (
    "open",
    "in_progress",
    "in_review",
    "blocked",
    "on_hold",
    "resolved",
    "closed",
)

TUI_KEYBINDINGS: tuple[tuple[str, str, str], ...] = (
    ("Global", "1-8 / Tab / #", "Views: 1=Resume, 2=Issues, 3=Board, 4=Detail, 5=Comments, 6=Ops, 7=Search, 8=Inbox | #=Jump"),
    ("Global", "r / ? / q", "Refresh live store / Toggle Help & Features overlay / Quit TUI"),
    ("Navigation", "j/k, Up/Down, PgUp/Dn", "Move selection or scroll; g/G top/bottom; Enter open; b/Esc back"),
    ("Resume", "c / R / Z / Enter", "Claim next ready / Open or ensure singleton 'repo' log / Reap stale claims / Open issue"),
    ("Issues", "/ F f P t L A M u H", "Search (DSL) / Find Similar / Status / Priority / Type / Label / Assignee / Milestone / Ready / Arch"),
    ("Issues", "s / o / x / n / W / V / Q", "Sort field / Order / Clear filters / Create / Template / Saved View / Quick-Edit (If-Match)"),
    ("Issues", "Space / B / D", "Multi-select issue / Bulk Update selected / Bulk Delete selected (yes confirm)"),
    ("Board", "h/l, j/k, m/>/<, g", "Switch cols/cards, move card across workflow cols, cycle swimlane group-by"),
    ("Detail", "e s p T c h X C A D", "Edit (If-Match) / Status / Priority / Type / Claim / Heartbeat / Close-Reopen / Clone / Archive / Delete"),
    ("Detail", "O v V x t N L U d", "File Scopes / Review Gate / Verify Record / Compact Context / Tag Filter / Sub / Link / DAG"),
    ("Detail", "+ Space - a S M E z F R K H", "Checklist +/-/Toggle / Comment / [SYNC-POINT] / Tagged+DiffStat / Edit / Del / Attach / Commit / Log"),
    ("Comments", "[ / ] / / A t o x Enter", "Prev/Next page / Search / Author / Tag filter / Sort / Clear / Jump to issue #N"),
    ("Ops", "R d D y Y c C T P b u", "Repo Log / Doctor / Auto-Fix / Ledger Sync / Merge Driver / GC / Templates / Changelog / Remote / Upgrade"),
    ("Ops", "l v E M G I U W S B K h", "Labels / Views / Export / Import / Git-Sync / Onboard / Web / Secrets Scan / Backup / Restore / Local Hooks"),
    ("Search", "/ m x z E t a H C V c", "Query / Mode(grouped|hits) / Regex / Fuzzy / Explain / Entity / Apply DYM / History / Clear / SaveView / Reset"),
    ("Inbox", "j/k Enter A X Z @ c", "Move / Open Issue / Approve Review / Request Changes / Reap Stale / Filter @actor / Clear filter"),
)


@dataclass
class _PromptSession:
    kind: str
    steps: list[tuple[str, str, str]]  # (field_key, prompt_label, default_value)
    step_idx: int = 0
    buffer: str = ""
    values: dict[str, str] = field(default_factory=dict)

    @property
    def current_label(self) -> str:
        _, label, default = self.steps[self.step_idx]
        suffix = f" [{default}]" if default else ""
        return f"{label}{suffix}: {self.buffer}"


@dataclass
class _StyledLine:
    text: str
    style: str = "normal"  # normal|header|tab|selected|dim|ok|warn|error|accent


def _truncate(text: str, width: int) -> str:
    if width <= 0:
        return ""
    if len(text) <= width:
        return text
    if width == 1:
        return text[:1]
    return text[: width - 1] + "~"


def _pad(text: str, width: int) -> str:
    return _truncate(text, width).ljust(width)


def _format_bytes(size: int) -> str:
    val = float(max(0, size))
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024.0 or unit == "GB":
            return f"{int(val)} {unit}" if unit == "B" else f"{val:.1f} {unit}"
        val /= 1024.0
    return f"{size} B"


def _status_style(status: str) -> str:
    st = (status or "").lower()
    if st in ("in_progress", "in_review"):
        return "accent"
    if st in ("blocked", "on_hold"):
        return "warn"
    if st in ("resolved", "closed"):
        return "ok"
    if st == "canceled":
        return "dim"
    return "normal"


class TuiController:
    """Headless-testable state machine and text-buffer renderer with 100% CLI/Web UI parity."""

    def __init__(
        self,
        store: IssueStore,
        *,
        initial_view: str = DEFAULT_TUI_VIEW,
        issue_number: int | str | None = None,
        actor: str = "tui",
        repo_path: str | Path | None = None,
    ) -> None:
        self.store = store
        self.actor = (actor or "tui").strip() or "tui"
        self.repo_path = Path(repo_path).resolve() if repo_path else Path.cwd().resolve()

        view_clean = validate_enum(initial_view, VALID_TUI_VIEWS, "view")
        self.view: str = view_clean
        self.prev_view: str = "issues" if view_clean == "detail" else view_clean
        self.selected_issue_number: int | None = (
            parse_issue_number(issue_number) if issue_number is not None else None
        )
        if self.selected_issue_number is not None and initial_view == DEFAULT_TUI_VIEW:
            self.view = "detail"

        # Issues filters, sort, bulk selection & active saved view
        self.search_query: str = ""
        self.status_filter: str | None = None
        self.priority_filter: str | None = None
        self.type_filter: str | None = None
        self.label_filter: str | None = None
        self.assignee_filter: str | None = None
        self.milestone_filter: str | None = None
        self.ready_only: bool = False
        self.include_archived: bool = False
        self.sort_by: str = "number"
        self.sort_order: str = "desc"
        self.selected_bulk: set[int] = set()
        self.active_saved_view_name: str | None = None

        # Board grouping
        self.board_group_by: str | None = None

        # Comments view pagination & filters
        self.comments_page: int = 1
        self.comments_per_page: int = 20
        self.comments_search: str = ""
        self.comments_author: str = ""
        self.comments_tag_filter: str | None = None
        self.comments_sort_order: str = "desc"
        self.comments_idx: int = 0
        self.comments_data: dict[str, Any] = {}

        # Detail toggles & cursors
        self.show_detail_graph: bool = False
        self.show_detail_history: bool = False
        self.detail_tag_filter: str | None = None
        self.detail_graph_data: dict[str, Any] | None = None
        self.detail_scope_conflicts: dict[str, Any] | None = None

        # Unified Search view state (v2.1.0)
        self.uni_search_query: str = ""
        self.uni_search_mode: str = "grouped"
        self.uni_search_entity: str | None = None
        self.uni_search_regex: bool = False
        self.uni_search_fuzzy: bool = False
        self.uni_search_explain: bool = False
        self.uni_search_idx: int = 0
        self.uni_search_data: dict[str, Any] = {}
        self.uni_search_history: list[dict[str, Any]] = []

        # Inbox view state (v2.2.0)
        self.inbox_actor: str = ""
        self.inbox_idx: int = 0
        self.inbox_data: dict[str, Any] = {}
        self._quick_edit_target: tuple[int, str] | None = None

        # Info modal overlay (Compact Context, Similar Issues, Changelog, Doctor, Upgrade, Secrets, Hooks)
        self.info_overlay_title: str | None = None
        self.info_overlay_lines: list[str] = []
        self.info_overlay_scroll: int = 0

        # Selection / scroll cursors
        self.resume_idx: int = 0
        self.issues_idx: int = 0
        self.board_col_idx: int = 0
        self.board_row_by_col: dict[str, int] = {st: 0 for st in BOARD_STATUS_ORDER}
        self.detail_scroll: int = 0
        self.detail_checklist_idx: int = 0
        self.ops_scroll: int = 0

        # Overlays / prompts / status feedback
        self.show_help: bool = False
        self.prompt: _PromptSession | None = None
        self.status_message: str = "Ready. Press ? for keybindings, 1-8 to switch views, # to jump, q to quit."
        self.status_level: str = "normal"
        self.should_quit: bool = False

        # Cached live data
        self.resume_data: dict[str, Any] = {}
        self.issues_items: list[dict[str, Any]] = []
        self.issues_total: int = 0
        self.board_columns: dict[str, list[dict[str, Any]]] = {st: [] for st in BOARD_STATUS_ORDER}
        self.board_swimlanes: list[dict[str, Any]] = []
        self.detail_issue: dict[str, Any] | None = None
        self.ops_data: dict[str, Any] = {}

        self.refresh()

    # ------------------------------------------------------------------
    # Data Loading
    # ------------------------------------------------------------------
    def _set_status(self, message: str, level: str = "normal") -> None:
        self.status_message = message
        self.status_level = level

    def refresh(self) -> None:
        """Reload all 6 view datasets cleanly from the live SQLite IssueStore."""
        self.resume_data = self.store.get_resume_briefing(limit=50)
        resume_items = self.resume_data.get("items") or []
        self.resume_idx = max(0, min(self.resume_idx, len(resume_items) - 1)) if resume_items else 0

        listed = self.store.list_issues(
            page=1,
            per_page=200,
            status=self.status_filter,
            priority=self.priority_filter,
            issue_type=self.type_filter,
            labels=[self.label_filter] if self.label_filter else None,
            assignee=self.assignee_filter,
            milestone=self.milestone_filter,
            ready_only=self.ready_only,
            include_archived=self.include_archived,
            search=self.search_query or None,
            sort_by=self.sort_by,
            sort_order=self.sort_order,
        )
        self.issues_items = listed.get("items") or []
        self.issues_total = int(listed.get("total") or 0)
        self.issues_idx = max(0, min(self.issues_idx, len(self.issues_items) - 1)) if self.issues_items else 0
        present_nums = {int(i["number"]) for i in self.issues_items}
        self.selected_bulk &= present_nums

        board = self.store.get_board_data(
            include_archived=self.include_archived,
            group_by=self.board_group_by,
        )
        cols = board.get("columns") or {}
        self.board_columns = {st: list(cols.get(st) or []) for st in BOARD_STATUS_ORDER}
        self.board_swimlanes = list(board.get("swimlanes") or [])
        for st in BOARD_STATUS_ORDER:
            col_items = self.board_columns[st]
            cur_r = self.board_row_by_col.get(st, 0)
            self.board_row_by_col[st] = max(0, min(cur_r, len(col_items) - 1)) if col_items else 0

        self.comments_data = self.store.list_comments_paginated(
            page=self.comments_page,
            per_page=self.comments_per_page,
            author=self.comments_author or None,
            search=self.comments_search or None,
            tags=[self.comments_tag_filter] if self.comments_tag_filter else None,
            sort_order=self.comments_sort_order,
            include_archived=self.include_archived,
        )
        self.comments_page = int(self.comments_data.get("page") or 1)
        cmt_items = self.comments_data.get("items") or []
        self.comments_idx = max(0, min(self.comments_idx, len(cmt_items) - 1)) if cmt_items else 0

        self._refresh_unified_search(record_history=False)

        if self.selected_issue_number is None:
            if resume_items:
                self.selected_issue_number = int(resume_items[0]["number"])
            elif self.issues_items:
                self.selected_issue_number = int(self.issues_items[0]["number"])

        if self.selected_issue_number is not None:
            try:
                self.detail_issue = self.store.get_issue(self.selected_issue_number)
                cl = self.detail_issue.get("checklist") or []
                self.detail_checklist_idx = max(0, min(self.detail_checklist_idx, len(cl) - 1)) if cl else 0
                if self.detail_issue.get("file_scopes"):
                    self.detail_scope_conflicts = self.store.check_scope_conflicts(self.selected_issue_number)
                else:
                    self.detail_scope_conflicts = None
                if self.show_detail_graph:
                    self.detail_graph_data = self.store.get_dependency_graph(self.selected_issue_number)
                else:
                    self.detail_graph_data = None
            except ITrackError:
                self.detail_issue = None
                self.detail_graph_data = None
                self.detail_scope_conflicts = None
                self.selected_issue_number = None
        else:
            self.detail_issue = None
            self.detail_graph_data = None
            self.detail_scope_conflicts = None

        self._refresh_ops_data()
        self._refresh_inbox_data()

    def _refresh_inbox_data(self) -> None:
        self.inbox_data = self.store.get_inbox_feed(
            actor=self.inbox_actor.strip() or None,
            limit=50,
        )
        inbox_items = self.inbox_data.get("items") or []
        self.inbox_idx = max(0, min(self.inbox_idx, len(inbox_items) - 1)) if inbox_items else 0

    def _refresh_ops_data(self) -> None:
        stats = compute_workspace_stats(self.store)
        milestones = self.store.list_milestones(include_archived=self.include_archived)
        labels = self.store.list_labels()
        saved_views = self.store.list_saved_views()
        recent_events = self.store.list_events_since(0, limit=10)
        db_size = self.store.db_path.stat().st_size if self.store.db_path.is_file() else 0
        asset_files = [p for p in self.store.assets_dir.iterdir() if p.is_file()] if self.store.assets_dir.is_dir() else []
        asset_bytes = sum(p.stat().st_size for p in asset_files)
        try:
            onboard = inspect_repo_onboarding(self.repo_path, data_dir=self.store.data_dir)
        except Exception as exc:  # pragma: no cover - defensive fallback
            onboard = {"ok": False, "error": str(exc), "files": []}
        try:
            git_head = inspect_git_head(self.repo_path)
        except Exception:  # pragma: no cover
            git_head = {"available": False}
        try:
            git_hook = get_git_hook_status(repo_path=self.repo_path)
        except Exception:  # pragma: no cover
            git_hook = {"installed": False}
        try:
            server = get_server_status(self.store.data_dir)
        except Exception:  # pragma: no cover
            server = {"running": False}
        from itrack_core.mcp_server import get_mcp_tools_manifest

        mcp_manifest = get_mcp_tools_manifest()
        try:
            ledger_st = get_ledger_status(self.store)
        except Exception:  # pragma: no cover
            ledger_st = {"exists": False, "in_sync": False}
        try:
            md_st = get_merge_driver_status(repo_path=self.repo_path)
        except Exception:  # pragma: no cover
            md_st = {"installed": False}
        try:
            gc_rep = inspect_gc_report(self.store)
        except Exception:  # pragma: no cover
            gc_rep = {"duplicate_asset_count": 0, "orphan_disk_files": [], "total_mb": 0.0}
        try:
            doctor_rep = run_workspace_doctor(self.store, repo_path=self.repo_path, fix=False)
        except Exception:  # pragma: no cover
            doctor_rep = {"health": "unknown", "summary": {"ok": 0, "warn": 0, "error": 0}, "checks": []}
        templates = self.store.list_templates()
        remote_st = get_remote_status(self.store)
        repo_iss = self.store.get_repo_issue()
        stale_claims = self.store.list_stale_claims()
        pending_reviews = self.store.list_reviews(state="pending")
        try:
            backups_info = list_backups(self.store)
        except Exception:  # pragma: no cover
            backups_info = {"count": 0, "backups": []}
        try:
            hooks_info = list_local_hooks(self.store.data_dir)
        except Exception:  # pragma: no cover
            hooks_info = {"count": 0, "hooks": []}
        try:
            secrets_info = scan_workspace_for_secrets(self.store)
        except Exception:  # pragma: no cover
            secrets_info = {"clean": True, "findings_count": 0, "findings": []}
        self.ops_data = {
            "stats": stats,
            "milestones": milestones,
            "labels": labels,
            "saved_views": saved_views,
            "recent_events": recent_events[-5:],
            "db_size_bytes": db_size,
            "asset_count": len(asset_files),
            "asset_bytes": asset_bytes,
            "onboard": onboard,
            "git_head": git_head,
            "git_hook": git_hook,
            "server": server,
            "features_count": len(FEATURES_CATALOG),
            "mcp_tools_count": int(mcp_manifest.get("total") or 0),
            "ledger": ledger_st,
            "merge_driver": md_st,
            "gc": gc_rep,
            "doctor": doctor_rep,
            "templates": templates,
            "remote": remote_st,
            "repo_issue": repo_iss,
            "stale_claims": stale_claims,
            "pending_reviews": pending_reviews,
            "backups": backups_info,
            "hooks": hooks_info,
            "secrets": secrets_info,
        }

    def _refresh_unified_search(self, *, record_history: bool = False) -> bool:
        try:
            self.uni_search_data = execute_unified_search(
                self.store,
                self.uni_search_query,
                mode=self.uni_search_mode,
                entities=[self.uni_search_entity] if self.uni_search_entity else None,
                regex=self.uni_search_regex,
                fuzzy=self.uni_search_fuzzy,
                facets=True,
                explain=self.uni_search_explain,
                page=1,
                per_page=50,
                include_archived=self.include_archived,
                record_history=record_history,
                actor=self.actor,
            )
            items = self.uni_search_data.get("items") or []
            self.uni_search_idx = max(0, min(self.uni_search_idx, len(items) - 1)) if items else 0
            self.uni_search_history = self.store.list_search_history(limit=15)
            return True
        except ITrackError as err:
            self.uni_search_data = {
                "ok": False,
                "query": self.uni_search_query,
                "mode": self.uni_search_mode,
                "total": 0,
                "items": [],
                "facets": {},
                "did_you_mean": [],
                "error": err.message,
            }
            self.uni_search_idx = 0
            self._set_status(f"Search error: {err.message}", "error")
            return False

    def open_issue(self, number: int, *, remember_prev: bool = True) -> None:
        if remember_prev and self.view != "detail":
            self.prev_view = self.view
        self.selected_issue_number = int(number)
        self.detail_scroll = 0
        self.detail_checklist_idx = 0
        self.view = "detail"
        self.refresh()
        if self.detail_issue is not None:
            self._set_status(f"Viewing #{self.detail_issue['number']} [{self.detail_issue['status']}]")
        else:
            self._set_status(f"Issue #{number} not found.", "error")

    def switch_view(self, target: str) -> None:
        clean = validate_enum(target, VALID_TUI_VIEWS, "view")
        if clean != "detail":
            self.prev_view = clean
        self.view = clean
        self.show_help = False
        self.refresh()
        self._set_status(f"Switched to {clean.upper()} view.")

    # ------------------------------------------------------------------
    # Inline Prompt Handling
    # ------------------------------------------------------------------
    def _start_prompt(self, kind: str, steps: list[tuple[str, str, str]]) -> None:
        self.prompt = _PromptSession(kind=kind, steps=steps, step_idx=0, buffer="")

    def _handle_prompt_key(self, key: str) -> bool:
        assert self.prompt is not None
        if key in ("ESC", "\x1b"):
            self.prompt = None
            self._set_status("Canceled.", "dim")
            return True
        if key in ("ENTER", "\n", "\r"):
            field_key, _, default_val = self.prompt.steps[self.prompt.step_idx]
            entered = self.prompt.buffer.strip()
            self.prompt.values[field_key] = entered if entered else default_val
            if self.prompt.step_idx + 1 < len(self.prompt.steps):
                self.prompt.step_idx += 1
                self.prompt.buffer = ""
                return True
            finished = self.prompt
            self.prompt = None
            self._complete_prompt(finished)
            return True
        if key in ("BACKSPACE", "\x7f", "\b"):
            self.prompt.buffer = self.prompt.buffer[:-1]
            return True
        if len(key) == 1 and key.isprintable():
            self.prompt.buffer += key
            return True
        return False

    def _complete_prompt(self, session: _PromptSession) -> None:
        vals = session.values
        try:
            kind = session.kind
            if kind == "jump_issue":
                num = parse_issue_number(vals.get("number", ""))
                self.store.get_issue(num)
                self.open_issue(num)
            elif kind == "search":
                prev_query = self.search_query
                self.search_query = vals.get("query", "").strip()
                self.issues_idx = 0
                try:
                    self.refresh()
                except ITrackError:
                    self.search_query = prev_query
                    raise
                msg = f"Search filter: '{self.search_query}' ({self.issues_total} match(es))." if self.search_query else "Cleared search filter."
                self._set_status(msg, "ok")
            elif kind == "filter_label":
                self.label_filter = vals.get("label", "").strip() or None
                self.issues_idx = 0
                self.refresh()
                self._set_status(f"Label filter: {self.label_filter or 'all'} ({self.issues_total} issue(s)).")
            elif kind == "filter_assignee":
                self.assignee_filter = vals.get("assignee", "").strip() or None
                self.issues_idx = 0
                self.refresh()
                self._set_status(f"Assignee filter: {self.assignee_filter or 'all'} ({self.issues_total} issue(s)).")
            elif kind == "filter_milestone":
                self.milestone_filter = vals.get("milestone", "").strip() or None
                self.issues_idx = 0
                self.refresh()
                self._set_status(f"Milestone filter: {self.milestone_filter or 'all'} ({self.issues_total} issue(s)).")
            elif kind == "create_issue":
                labels = normalize_label_list(vals.get("labels", "")) if vals.get("labels", "").strip() else []
                parent_raw = vals.get("parent", "").strip()
                parent_num = parse_issue_number(parent_raw) if parent_raw else None
                scopes_raw = vals.get("file_scopes", "").strip()
                file_scopes = normalize_file_scopes([scopes_raw]) if scopes_raw else None
                tpl_name = vals.get("template", "").strip() or None
                raw_type = vals.get("issue_type", "").strip().lower() or None
                raw_prio = vals.get("priority", "").strip().lower() or None
                created = self.store.create_issue(
                    vals.get("summary", "").strip(),
                    vals.get("description", "").strip(),
                    issue_type=raw_type,
                    priority=raw_prio,
                    labels=labels,
                    assignee=vals.get("assignee", "").strip() or None,
                    milestone=vals.get("milestone", "").strip() or None,
                    due_date=vals.get("due_date", "").strip() or None,
                    parent_number=parent_num,
                    file_scopes=file_scopes,
                    template=tpl_name,
                    actor=self.actor,
                )
                self.open_issue(int(created["number"]))
                self._set_status(f"Created #{created['number']} ({created['issue_type']}/{created['priority']}).", "ok")
            elif kind == "comment_tagged" and self.selected_issue_number is not None:
                raw_tags = vals.get("tags", "").strip()
                tags_list = normalize_comment_tags([raw_tags]) if raw_tags else []
                body_str = vals.get("body", "").strip()
                if vals.get("diff_stat", "n").strip().lower() in ("y", "yes", "1", "true"):
                    dhtml = format_diff_stat_html(inspect_git_diff_stat(repo_path=self.repo_path))
                    if dhtml:
                        body_str = f"{body_str}\n\n{dhtml}" if body_str else dhtml
                is_sp = vals.get("sync_point", "n").strip().lower() in ("y", "yes", "1", "true")
                if is_sp:
                    trace = resolve_comment_traceability_with_git(auto_git=True, repo_path=self.repo_path)
                    cmt = self.store.sync_comment(
                        self.selected_issue_number,
                        body_str,
                        author=self.actor,
                        tags=tags_list,
                        **trace,
                    )
                else:
                    cmt = self.store.add_comment(
                        self.selected_issue_number,
                        body_str,
                        author=self.actor,
                        tags=tags_list,
                    )
                self.refresh()
                self._set_status(f"Posted tagged comment {cmt['display_id']} on #{self.selected_issue_number}.", "ok")
            elif kind == "create_subissue" and self.selected_issue_number is not None:
                parent_n = int(self.selected_issue_number)
                created = self.store.create_issue(
                    vals.get("summary", "").strip(),
                    vals.get("description", "").strip(),
                    issue_type=vals.get("issue_type", "subtask").strip().lower() or "subtask",
                    priority=vals.get("priority", "medium").strip().lower() or "medium",
                    parent_number=parent_n,
                    actor=self.actor,
                )
                self.refresh()
                self._set_status(f"Created sub-issue #{created['number']} under #{parent_n}.", "ok")
            elif kind == "edit_issue" and self.selected_issue_number is not None:
                num = int(self.selected_issue_number)
                upd_kwargs: dict[str, Any] = {"actor": self.actor}
                if self.detail_issue and self.detail_issue.get("updated_at"):
                    upd_kwargs["expected_updated_at"] = str(self.detail_issue["updated_at"])
                if vals.get("summary", "").strip():
                    upd_kwargs["summary"] = vals["summary"].strip()
                if vals.get("description", "").strip():
                    upd_kwargs["description"] = vals["description"].strip()
                if vals.get("issue_type", "").strip():
                    upd_kwargs["issue_type"] = vals["issue_type"].strip().lower()
                if vals.get("assignee", "").strip():
                    a_val = vals["assignee"].strip()
                    upd_kwargs["assignee"] = None if a_val.lower() in ("none", "clear") else a_val
                if vals.get("milestone", "").strip():
                    m_val = vals["milestone"].strip()
                    upd_kwargs["milestone"] = None if m_val.lower() in ("none", "clear") else m_val
                if vals.get("due_date", "").strip():
                    d_val = vals["due_date"].strip()
                    upd_kwargs["due_date"] = None if d_val.lower() in ("none", "clear") else d_val
                if vals.get("labels", "").strip():
                    l_val = vals["labels"].strip()
                    upd_kwargs["set_labels"] = [] if l_val.lower() in ("none", "clear") else normalize_label_list(l_val)
                updated = self.store.update_issue(num, **upd_kwargs)
                self.refresh()
                self._set_status(f"Updated #{updated['number']}.", "ok")
            elif kind == "bulk_update":
                nums = sorted(self.selected_bulk)
                if not nums:
                    raise ValidationError("No issues selected for bulk update.")
                st = vals.get("status", "").strip().lower() or None
                pr = vals.get("priority", "").strip().lower() or None
                it = vals.get("issue_type", "").strip().lower() or None
                asg_raw = vals.get("assignee", "").strip()
                asg: Any = ... if not asg_raw else (None if asg_raw.lower() in ("none", "clear") else asg_raw)
                lbl_raw = vals.get("add_labels", "").strip()
                add_lbls = normalize_label_list(lbl_raw) if lbl_raw else None
                res = self.store.bulk_update(
                    nums,
                    status=st,
                    priority=pr,
                    issue_type=it,
                    assignee=asg,
                    add_labels=add_lbls,
                    actor=self.actor,
                )
                self.selected_bulk.clear()
                self.refresh()
                self._set_status(f"Bulk updated {res.get('affected_count', len(nums))} issue(s).", "ok")
            elif kind == "bulk_delete":
                if vals.get("confirm", "").strip().lower() != "yes":
                    self._set_status("Bulk delete aborted (confirmation not 'yes').", "warn")
                    return
                nums = sorted(self.selected_bulk)
                res = self.store.bulk_delete(nums, actor=self.actor)
                self.selected_bulk.clear()
                self.refresh()
                self._set_status(f"Bulk deleted {res.get('affected_count', len(nums))} issue(s).", "ok")
            elif kind == "delete_issue" and self.selected_issue_number is not None:
                if vals.get("confirm", "").strip().lower() != "yes":
                    self._set_status("Delete aborted (confirmation not 'yes').", "warn")
                    return
                num = int(self.selected_issue_number)
                self.store.delete_issue(num, actor=self.actor)
                self.selected_issue_number = None
                self.switch_view("issues")
                self._set_status(f"Deleted issue #{num}.", "ok")
            elif kind == "add_comment" and self.selected_issue_number is not None:
                raw_tags = vals.get("tags", "").strip()
                tags_list = normalize_comment_tags([raw_tags]) if raw_tags else []
                cmt = self.store.add_comment(
                    self.selected_issue_number,
                    vals.get("body", "").strip(),
                    author=self.actor,
                    tags=tags_list,
                )
                self.refresh()
                self._set_status(f"Added comment {cmt['display_id']} on #{self.selected_issue_number}.", "ok")
            elif kind == "sync_point" and self.selected_issue_number is not None:
                rel_tag = vals.get("release_tag", "").strip() or None
                rel_st = vals.get("release_status", "").strip().lower() or None
                raw_tags = vals.get("tags", "").strip()
                tags_list = normalize_comment_tags([raw_tags]) if raw_tags else []
                body_str = vals.get("body", "").strip()
                if vals.get("diff_stat", "n").strip().lower() in ("y", "yes", "1", "true"):
                    dhtml = format_diff_stat_html(inspect_git_diff_stat(repo_path=self.repo_path))
                    if dhtml:
                        body_str = f"{body_str}\n\n{dhtml}" if body_str else dhtml
                trace = resolve_comment_traceability_with_git(
                    release_tag=rel_tag,
                    release_status=rel_st,
                    auto_git=True,
                    repo_path=self.repo_path,
                )
                cmt = self.store.sync_comment(
                    self.selected_issue_number,
                    body_str,
                    author=self.actor,
                    tags=tags_list,
                    **trace,
                )
                self.refresh()
                self._set_status(
                    f"Posted {SYNC_POINT_MARKER} {cmt['display_id']} on #{self.selected_issue_number}.",
                    "ok",
                )
            elif kind == "edit_comment" and self.selected_issue_number is not None:
                cid = parse_comment_id(vals.get("comment_id", ""))
                mode = vals.get("mode", "edit").strip().lower()
                body = vals.get("body", "").strip()
                if mode == "append":
                    cmt = self.store.append_comment(self.selected_issue_number, cid, body, actor=self.actor)
                    self._set_status(f"Appended to comment {cmt['display_id']}.", "ok")
                else:
                    cmt = self.store.update_comment(self.selected_issue_number, cid, body, actor=self.actor)
                    self._set_status(f"Updated comment {cmt['display_id']}.", "ok")
                self.refresh()
            elif kind == "delete_comment" and self.selected_issue_number is not None:
                if vals.get("confirm", "").strip().lower() != "yes":
                    self._set_status("Comment delete aborted.", "warn")
                    return
                cid = parse_comment_id(vals.get("comment_id", ""))
                self.store.delete_comment(self.selected_issue_number, cid, actor=self.actor)
                self.refresh()
                self._set_status(f"Deleted comment C-{cid}.", "ok")
            elif kind == "add_checklist" and self.selected_issue_number is not None:
                item = self.store.add_checklist_item(
                    self.selected_issue_number,
                    vals.get("title", "").strip(),
                    actor=self.actor,
                )
                self.refresh()
                self._set_status(f"Added checklist item #{item['id']} to #{self.selected_issue_number}.", "ok")
            elif kind == "link_add" and self.selected_issue_number is not None:
                rel_type = vals.get("relation_type", "relates_to").strip().lower()
                target = parse_issue_number(vals.get("target", ""))
                self.store.add_relationship(self.selected_issue_number, rel_type, target, actor=self.actor)
                self.refresh()
                self._set_status(f"Linked #{self.selected_issue_number} {rel_type} #{target}.", "ok")
            elif kind == "link_remove" and self.selected_issue_number is not None:
                rel_type = vals.get("relation_type", "relates_to").strip().lower()
                target = parse_issue_number(vals.get("target", ""))
                self.store.remove_relationship(
                    self.selected_issue_number,
                    relation_type=rel_type,
                    target_number=target,
                    actor=self.actor,
                )
                self.refresh()
                self._set_status(f"Removed link #{self.selected_issue_number} {rel_type} #{target}.", "ok")
            elif kind == "attach_add" and self.selected_issue_number is not None:
                fpath = Path(vals.get("file_path", "").strip()).expanduser()
                if not fpath.is_file():
                    raise ValidationError(f"Attachment file not found: {fpath}")
                att = self.store.add_attachment(
                    self.selected_issue_number,
                    fpath.read_bytes(),
                    fpath.name,
                    description=vals.get("description", "").strip(),
                    actor=self.actor,
                )
                self.refresh()
                self._set_status(f"Attached '{att['filename']}' (id={att['id']}) to #{self.selected_issue_number}.", "ok")
            elif kind == "attach_remove" and self.selected_issue_number is not None:
                att_id = parse_positive_int(vals.get("attachment_id", ""), "attachment_id")
                self.store.remove_attachment(self.selected_issue_number, att_id, actor=self.actor)
                self.refresh()
                self._set_status(f"Removed attachment #{att_id} from #{self.selected_issue_number}.", "ok")
            elif kind == "commit_link" and self.selected_issue_number is not None:
                sha_raw = vals.get("sha", "").strip()
                kind_raw = vals.get("kind", "refs").strip().lower() or "refs"
                subj_raw = vals.get("subject", "").strip()
                inspected: dict[str, Any] | None = None
                try:
                    inspected = inspect_git_commit(sha_raw, repo_path=self.repo_path)
                except ValidationError:
                    inspected = None
                cm = self.store.link_commit(
                    self.selected_issue_number,
                    inspected["sha"] if inspected else sha_raw,
                    branch=inspected["branch"] if inspected else "",
                    author=inspected["author"] if inspected else self.actor,
                    committed_at=inspected["committed_at"] if inspected else None,
                    subject=subj_raw or (inspected["subject"] if inspected else ""),
                    files=inspected["files"] if inspected else [],
                    link_kind=kind_raw,
                    actor=self.actor,
                )
                self.refresh()
                self._set_status(f"Linked commit {cm['short_sha']} ({cm['link_kind']}) to #{self.selected_issue_number}.", "ok")
            elif kind == "set_status" and self.selected_issue_number is not None:
                updated = self.store.update_issue(
                    self.selected_issue_number,
                    status=vals.get("status", "").strip().lower(),
                    actor=self.actor,
                )
                self.refresh()
                self._set_status(f"#{updated['number']} status -> {updated['status']}.", "ok")
            elif kind == "set_priority" and self.selected_issue_number is not None:
                updated = self.store.update_issue(
                    self.selected_issue_number,
                    priority=vals.get("priority", "").strip().lower(),
                    actor=self.actor,
                )
                self.refresh()
                self._set_status(f"#{updated['number']} priority -> {updated['priority']}.", "ok")
            elif kind == "set_type" and self.selected_issue_number is not None:
                updated = self.store.update_issue(
                    self.selected_issue_number,
                    issue_type=vals.get("issue_type", "").strip().lower(),
                    actor=self.actor,
                )
                self.refresh()
                self._set_status(f"#{updated['number']} type -> {updated['issue_type']}.", "ok")
            elif kind == "comments_search":
                self.comments_search = vals.get("query", "").strip()
                self.comments_page = 1
                self.refresh()
                self._set_status(f"Comments search: '{self.comments_search or 'all'}'.", "ok")
            elif kind == "comments_author":
                self.comments_author = vals.get("author", "").strip()
                self.comments_page = 1
                self.refresh()
                self._set_status(f"Comments author filter: {self.comments_author or 'all'}.", "ok")
            elif kind == "saved_view_action":
                act = vals.get("action", "run").strip().lower()
                vname = vals.get("name", "").strip()
                if act == "create":
                    filt: dict[str, Any] = {}
                    if self.status_filter:
                        filt["status"] = [self.status_filter]
                    if self.priority_filter:
                        filt["priority"] = [self.priority_filter]
                    if self.type_filter:
                        filt["issue_type"] = [self.type_filter]
                    if self.label_filter:
                        filt["labels"] = [self.label_filter]
                    if self.assignee_filter:
                        filt["assignee"] = self.assignee_filter
                    if self.milestone_filter:
                        filt["milestone"] = self.milestone_filter
                    if self.ready_only:
                        filt["ready_only"] = True
                    if self.search_query:
                        filt["search"] = self.search_query
                    v = self.store.create_saved_view(
                        vname,
                        filters=filt,
                        sort_by=self.sort_by,
                        sort_order=self.sort_order,
                        view_mode="board" if self.view == "board" else "table",
                        group_by=self.board_group_by,
                        actor=self.actor,
                    )
                    self.active_saved_view_name = str(v["name"])
                    self.refresh()
                    self._set_status(f"Saved view '{v['name']}' created.", "ok")
                elif act == "delete":
                    res = self.store.delete_saved_view(vname, actor=self.actor)
                    if self.active_saved_view_name == res["name"]:
                        self.active_saved_view_name = None
                    self.refresh()
                    self._set_status(f"Deleted saved view '{res['name']}'.", "ok")
                else:
                    ran = self.store.run_saved_view(vname, page=1, per_page=200)
                    v = ran["view"]
                    filt = v.get("filters") or {}
                    self.status_filter = (filt.get("status") or [None])[0] if isinstance(filt.get("status"), list) else filt.get("status")
                    self.priority_filter = (filt.get("priority") or [None])[0] if isinstance(filt.get("priority"), list) else filt.get("priority")
                    self.type_filter = (filt.get("issue_type") or [None])[0] if isinstance(filt.get("issue_type"), list) else filt.get("issue_type")
                    self.label_filter = (filt.get("labels") or [None])[0] if isinstance(filt.get("labels"), list) else filt.get("labels")
                    self.assignee_filter = filt.get("assignee")
                    self.milestone_filter = filt.get("milestone")
                    self.ready_only = bool(filt.get("ready_only", False))
                    self.search_query = str(filt.get("search") or "")
                    self.sort_by = str(v.get("sort_by") or "number")
                    self.sort_order = str(v.get("sort_order") or "asc")
                    self.board_group_by = v.get("group_by")
                    self.active_saved_view_name = str(v["name"])
                    self.view = "board" if v.get("view_mode") == "board" else "issues"
                    self.refresh()
                    self._set_status(f"Applied saved view '{v['name']}'.", "ok")
            elif kind == "label_action":
                act = vals.get("action", "create").strip().lower()
                name = vals.get("name", "").strip()
                extra = vals.get("extra", "").strip()
                if act == "create":
                    lbl = self.store.create_label(name, color=extra or "#3b82f6")
                    self.refresh()
                    self._set_status(f"Created label '{lbl['name']}' ({lbl['color']}).", "ok")
                elif act == "rename":
                    if not extra:
                        raise ValidationError("Provide the new label name for rename.")
                    lbl = self.store.rename_label(name, extra, actor=self.actor)
                    self.refresh()
                    self._set_status(f"Renamed label '{name}' -> '{lbl['name']}'.", "ok")
                elif act == "delete":
                    self.store.delete_label(name, actor=self.actor)
                    self.refresh()
                    self._set_status(f"Deleted label '{name}'.", "ok")
                else:
                    raise ValidationError("Action must be create, rename, or delete.")
            elif kind == "export_workspace":
                fmt_raw = validate_enum(vals.get("format", "json"), VALID_EXPORT_FORMATS, "format")
                out_path = Path(vals.get("path", "").strip()).expanduser()
                if not str(out_path).strip():
                    raise ValidationError("Output path is required for export.")
                exported = export_issues(
                    self.store,
                    fmt=cast(Literal["json", "csv", "markdown"], fmt_raw),
                )
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(exported, encoding="utf-8")
                self._set_status(f"Exported ({fmt_raw}) -> {out_path} ({len(exported)} chars).", "ok")
            elif kind == "import_workspace":
                in_path = Path(vals.get("path", "").strip()).expanduser()
                if not in_path.is_file():
                    raise ValidationError(f"Import file not found: {in_path}")
                try:
                    raw_text = in_path.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError) as exc:
                    raise ValidationError(f"Failed to read UTF-8 import file '{in_path}': {exc}") from exc
                res = import_issues_json(self.store, raw_text, actor=self.actor)
                self.refresh()
                self._set_status(f"Imported {res.get('imported_count', 0)} issue(s) from {in_path.name}.", "ok")
            elif kind == "similar_search":
                q = vals.get("query", "").strip()
                sim = find_similar_issues(self.store, q, limit=10, include_closed=True)
                lines_out = [f"Query: {sim['query']}  ({sim['total']} match(es))", ""]
                for m in sim.get("matches") or []:
                    lines_out.append(
                        f"  {m['display_id']} [{m['status']}] score={m['score']} ({','.join(m.get('matched_terms') or [])}) — {m['summary']}"
                    )
                if not sim.get("matches"):
                    lines_out.append("  No similar issues found.")
                self._open_info_overlay("Similar / Potential Duplicate Issues", lines_out)
                self._set_status(f"Found {sim['total']} similar issue(s).", "ok")
            elif kind == "scope_edit" and self.selected_issue_number is not None:
                mode = vals.get("mode", "set").strip().lower() or "set"
                pats = normalize_file_scopes([vals.get("patterns", "")]) if vals.get("patterns", "").strip() else []
                updated = self.store.set_issue_scopes(self.selected_issue_number, pats, mode=mode, actor=self.actor)
                self.refresh()
                self._set_status(
                    f"Updated file scopes on #{updated['number']}: {', '.join(updated.get('file_scopes') or []) or 'none'}.",
                    "ok",
                )
            elif kind == "review_action" and self.selected_issue_number is not None:
                act = vals.get("action", "request").strip().lower()
                note = vals.get("note", "").strip()
                if act == "request":
                    updated = self.store.request_review(self.selected_issue_number, note=note, actor=self.actor)
                elif act == "approve":
                    updated = self.store.approve_review(self.selected_issue_number, note=note, actor=self.actor)
                elif act in ("changes", "changes_requested", "changes-requested"):
                    updated = self.store.request_changes(
                        self.selected_issue_number, note=note, move_to_in_progress=True, actor=self.actor
                    )
                else:
                    raise ValidationError("Review action must be request, approve, or changes_requested.")
                self.refresh()
                self._set_status(
                    f"Review on #{updated['number']} -> {updated.get('review_state')} (status={updated['status']}).",
                    "ok",
                )
            elif kind == "verify_record" and self.selected_issue_number is not None:
                cmd_str = vals.get("command", "").strip()
                exit_raw = vals.get("exit_code", "0").strip()
                try:
                    exit_int = int(exit_raw)
                except ValueError as exc:
                    raise ValidationError("exit_code must be an integer.") from exc
                rec = self.store.record_verification(
                    self.selected_issue_number,
                    command=cmd_str,
                    exit_code=exit_int,
                    excerpt=vals.get("excerpt", "").strip(),
                    actor=self.actor,
                )
                self.refresh()
                self._set_status(
                    f"Recorded verification #{rec['id']} ({rec['status']}, exit={rec['exit_code']}) on #{self.selected_issue_number}.",
                    "ok" if rec["exit_code"] == 0 else "warn",
                )
            elif kind == "template_action":
                act = vals.get("action", "seed").strip().lower()
                tname = vals.get("name", "").strip()
                if act == "seed":
                    res = self.store.seed_builtin_templates(actor=self.actor)
                    self.refresh()
                    self._set_status(
                        f"Templates seeded: created={len(res['created'])}, skipped={len(res['skipped'])}.",
                        "ok",
                    )
                elif act == "create":
                    tpl = self.store.create_template(
                        tname,
                        description=vals.get("description", "").strip(),
                        issue_type=vals.get("issue_type", "task").strip().lower() or "task",
                        priority=vals.get("priority", "medium").strip().lower() or "medium",
                        actor=self.actor,
                    )
                    self.refresh()
                    self._set_status(f"Created template '{tpl['name']}'.", "ok")
                elif act == "delete":
                    res = self.store.delete_template(tname, actor=self.actor)
                    self.refresh()
                    self._set_status(f"Deleted template '{res['name']}'.", "ok")
                else:
                    raise ValidationError("Template action must be seed, create, or delete.")
            elif kind == "remote_link":
                num = parse_issue_number(vals.get("issue_number", ""))
                prov = validate_enum(vals.get("provider", "github"), VALID_REMOTE_PROVIDERS, "provider")
                updated = self.store.set_remote_link(
                    num,
                    provider=prov,
                    repo=vals.get("repo", "").strip(),
                    remote_issue_number=vals.get("remote_number", "").strip(),
                    actor=self.actor,
                )
                self.refresh()
                rl = updated.get("remote_link") or {}
                self._set_status(
                    f"Linked #{updated['number']} <-> {prov}:{rl.get('repo')}#{rl.get('number')}.",
                    "ok",
                )
            elif kind == "unified_search_query":
                self.uni_search_query = vals.get("query", "").strip()
                self.uni_search_idx = 0
                self._refresh_unified_search(record_history=bool(self.uni_search_query))
                tot = int(self.uni_search_data.get("total") or 0)
                self._set_status(f"Search '{self.uni_search_query or '(all)'}' -> {tot} result(s).", "ok")
            elif kind == "unified_search_save_view":
                vname = vals.get("name", "").strip()
                if not vname:
                    raise ValidationError("Saved view name cannot be empty.")
                sv = self.store.create_saved_view(
                    vname,
                    description=f"Saved TUI search: {self.uni_search_query or '(all)'}",
                    filters={"search": self.uni_search_query},
                    actor=self.actor,
                )
                self.refresh()
                self._set_status(f"Saved search as view '{sv['name']}'.", "ok")
            elif kind == "quick_edit_issue" and self._quick_edit_target is not None:
                q_num, q_updated = self._quick_edit_target
                self._quick_edit_target = None
                q_kw: dict[str, Any] = {"actor": self.actor, "expected_updated_at": q_updated}
                st_v = vals.get("status", "").strip().lower()
                if st_v:
                    q_kw["status"] = st_v
                pr_v = vals.get("priority", "").strip().lower()
                if pr_v:
                    q_kw["priority"] = pr_v
                as_v = vals.get("assignee", "").strip()
                if as_v:
                    q_kw["assignee"] = None if as_v.lower() in ("none", "clear", "-") else as_v
                updated = self.store.update_issue(q_num, **q_kw)
                self.refresh()
                self._set_status(
                    f"Quick-edited #{updated['number']} -> {updated['status']} | {updated['priority']} | {updated.get('assignee') or '-'}.",
                    "ok",
                )
            elif kind == "inbox_actor_filter":
                self.inbox_actor = vals.get("actor", "").strip()
                self.inbox_idx = 0
                self._refresh_inbox_data()
                self._set_status(
                    f"Inbox actor filter: {self.inbox_actor or '(all)'} ({self.inbox_data.get('total_attention', 0)} item(s)).",
                    "ok",
                )
            elif kind == "inbox_request_changes":
                inum = parse_issue_number(vals.get("issue_number", ""))
                note = vals.get("note", "").strip() or "Changes requested from TUI Inbox"
                self.store.request_changes(inum, note=note, move_to_in_progress=True, actor=self.actor)
                self.refresh()
                self._set_status(f"Requested changes on #{inum} and moved to in_progress.", "ok")
            elif kind == "backup_restore_prompt":
                bref = vals.get("backup_ref", "").strip() or "latest"
                res = restore_backup(self.store, bref, actor=self.actor)
                self.refresh()
                self._set_status(
                    f"Restored backup {res['restored_from']} (safety={res['safety_backup']['backup_id']}).",
                    "ok",
                )
            elif kind == "hook_manage_prompt":
                hact = vals.get("action", "list").strip().lower()
                if hact == "add":
                    evs = [e.strip() for e in vals.get("events", "*").split(",") if e.strip()] or ["*"]
                    added = add_local_hook(
                        self.store.data_dir,
                        name=vals.get("name", "").strip(),
                        events=evs,
                        action=vals.get("hook_action", "desktop_notify").strip().lower(),
                        target=vals.get("target", "").strip(),
                    )
                    self.refresh()
                    self._set_status(f"Added local hook [{added['hook']['id']}] {added['hook']['name']}.", "ok")
                elif hact == "remove":
                    rem = remove_local_hook(self.store.data_dir, vals.get("name", "").strip())
                    self.refresh()
                    self._set_status(f"Removed local hook [{rem['removed']['id']}] {rem['removed']['name']}.", "ok")
                elif hact == "test":
                    tst = test_local_hook(self.store.data_dir, vals.get("name", "").strip(), dry_run=True)
                    self._set_status(f"Tested hook {tst['hook']['name']}: ok={tst['ok']}.", "ok")
                else:
                    hks = list_local_hooks(self.store.data_dir).get("hooks") or []
                    lines_h = [f"[{h['id']}] {h['name']} | {h['action']} | events={','.join(h.get('events') or [])} | target={h.get('target') or '-'}" for h in hks] or ["(no local hooks configured in gitignored local-hooks.json)"]
                    self._open_info_overlay(f"Local Event Hooks ({len(hks)})", lines_h)
                    self._set_status(f"Showing {len(hks)} local event hook(s).", "ok")
        except ITrackError as err:
            self._set_status(f"Error: {err.message}", "error")
        except OSError as exc:
            self._set_status(f"I/O Error: {exc}", "error")

    def _open_info_overlay(self, title: str, lines: list[str]) -> None:
        self.info_overlay_title = title
        self.info_overlay_lines = list(lines)
        self.info_overlay_scroll = 0

    def _open_or_ensure_repo_issue(self) -> None:
        try:
            ens = self.store.ensure_repo_issue(actor=self.actor)
            iss = ens["issue"]
            self.open_issue(int(iss["number"]))
            verb = "Created & opened" if ens["created"] else "Opened"
            self._set_status(f"{verb} singleton 'repo' Captain's Log (#{iss['number']}).", "ok")
        except ITrackError as err:
            self._set_status(f"Repo log error: {err.message}", "error")

    # ------------------------------------------------------------------
    # Key Dispatch
    # ------------------------------------------------------------------
    def handle_key(self, key: str) -> bool:
        """Process a normalized key event ('UP','DOWN','LEFT','RIGHT','ENTER','ESC','TAB','BTAB','PPAGE','NPAGE','BACKSPACE', or single char)."""
        if self.prompt is not None:
            return self._handle_prompt_key(key)

        if self.info_overlay_title is not None:
            if key in ("j", "DOWN"):
                self.info_overlay_scroll += 1
                return True
            if key in ("k", "UP"):
                self.info_overlay_scroll = max(0, self.info_overlay_scroll - 1)
                return True
            if key in ("ESC", "\x1b", "q", "ENTER", "\n", "\r", "x"):
                self.info_overlay_title = None
                self.info_overlay_lines = []
                self.info_overlay_scroll = 0
                return True
            return False

        if self.show_help:
            if key in ("?", "ESC", "\x1b", "q", "ENTER", "\n", "\r"):
                self.show_help = False
                return True
            return False

        # Global keys
        if key == "q":
            self.should_quit = True
            return True
        if key == "?":
            self.show_help = True
            return True
        if key == "#":
            self._start_prompt("jump_issue", [("number", "Jump to issue #N", "")])
            return True
        if key == "r":
            try:
                self.refresh()
                self._set_status("Refreshed live data from SQLite.", "ok")
            except ITrackError as err:
                self._set_status(f"Refresh error: {err.message}", "error")
            return True
        if key in ("1", "2", "3", "4", "5", "6", "7", "8"):
            idx = int(key) - 1
            if idx < len(VALID_TUI_VIEWS):
                try:
                    self.switch_view(VALID_TUI_VIEWS[idx])
                except ITrackError as err:
                    self._set_status(f"View switch error: {err.message}", "error")
                return True
        if key in ("TAB", "\t"):
            cur_idx = VALID_TUI_VIEWS.index(self.view)
            try:
                self.switch_view(VALID_TUI_VIEWS[(cur_idx + 1) % len(VALID_TUI_VIEWS)])
            except ITrackError as err:
                self._set_status(f"View switch error: {err.message}", "error")
            return True
        if key == "BTAB":
            cur_idx = VALID_TUI_VIEWS.index(self.view)
            try:
                self.switch_view(VALID_TUI_VIEWS[(cur_idx - 1) % len(VALID_TUI_VIEWS)])
            except ITrackError as err:
                self._set_status(f"View switch error: {err.message}", "error")
            return True

        # View-specific dispatch
        if self.view == "resume":
            return self._handle_resume_key(key)
        if self.view == "issues":
            return self._handle_issues_key(key)
        if self.view == "board":
            return self._handle_board_key(key)
        if self.view == "detail":
            return self._handle_detail_key(key)
        if self.view == "comments":
            return self._handle_comments_key(key)
        if self.view == "ops":
            return self._handle_ops_key(key)
        if self.view == "search":
            return self._handle_search_key(key)
        if self.view == "inbox":
            return self._handle_inbox_key(key)
        return False

    def _handle_inbox_key(self, key: str) -> bool:
        items = self.inbox_data.get("items") or []
        if key in ("j", "DOWN"):
            if items:
                self.inbox_idx = min(len(items) - 1, self.inbox_idx + 1)
            return True
        if key in ("k", "UP"):
            if items:
                self.inbox_idx = max(0, self.inbox_idx - 1)
            return True
        if key == "g":
            self.inbox_idx = 0
            return True
        if key == "G":
            if items:
                self.inbox_idx = len(items) - 1
            return True
        if key in ("ENTER", "\n", "\r"):
            if items and 0 <= self.inbox_idx < len(items):
                self.open_issue(int(items[self.inbox_idx]["issue_number"]))
            return True
        if key == "A":
            if items and 0 <= self.inbox_idx < len(items):
                sel = items[self.inbox_idx]
                if sel.get("category") == "pending_review":
                    try:
                        self.store.approve_review(int(sel["issue_number"]), note="Approved from TUI Inbox", actor=self.actor)
                        self.refresh()
                        self._set_status(f"Approved review for #{sel['issue_number']}.", "ok")
                    except ITrackError as err:
                        self._set_status(f"Approve failed: {err.message}", "error")
                else:
                    self._set_status("Select a pending_review item to approve.", "warn")
            return True
        if key == "X":
            if items and 0 <= self.inbox_idx < len(items):
                sel = items[self.inbox_idx]
                if sel.get("category") == "pending_review":
                    self._start_prompt(
                        "inbox_request_changes",
                        [
                            ("issue_number", "Issue #N", str(sel["issue_number"])),
                            ("note", "Requested changes feedback", ""),
                        ],
                    )
                else:
                    self._set_status("Select a pending_review item to request changes.", "warn")
            return True
        if key == "Z":
            try:
                res = self.store.reap_stale_claims(dry_run=False, reset_status="open", actor=self.actor)
                self.refresh()
                self._set_status(f"Reaped {res['reaped_count']} stale claim(s).", "ok")
            except ITrackError as err:
                self._set_status(f"Reap stale failed: {err.message}", "error")
            return True
        if key == "@":
            self._start_prompt("inbox_actor_filter", [("actor", "Filter Inbox by @actor (blank=all)", self.inbox_actor)])
            return True
        if key == "c":
            self.inbox_actor = ""
            self.inbox_idx = 0
            self._refresh_inbox_data()
            self._set_status("Cleared Inbox actor filter.", "ok")
            return True
        return False

    def _handle_search_key(self, key: str) -> bool:
        items = self.uni_search_data.get("items") or []
        if key in ("j", "DOWN"):
            if items:
                self.uni_search_idx = min(len(items) - 1, self.uni_search_idx + 1)
            return True
        if key in ("k", "UP"):
            if items:
                self.uni_search_idx = max(0, self.uni_search_idx - 1)
            return True
        if key == "g":
            self.uni_search_idx = 0
            return True
        if key == "G":
            if items:
                self.uni_search_idx = len(items) - 1
            return True
        if key in ("ENTER", "\n", "\r"):
            if items and 0 <= self.uni_search_idx < len(items):
                sel = items[self.uni_search_idx]
                raw_num = sel.get("issue_number") if "issue_number" in sel else sel.get("number")
                if raw_num is not None:
                    self.open_issue(int(raw_num))
            return True
        if key in ("/", "e"):
            self._start_prompt("unified_search_query", [("query", "Unified search DSL query", self.uni_search_query)])
            return True
        if key == "m":
            self.uni_search_mode = "hits" if self.uni_search_mode == "grouped" else "grouped"
            self.uni_search_idx = 0
            if self._refresh_unified_search(record_history=False):
                self._set_status(f"Search mode: {self.uni_search_mode}.", "ok")
            return True
        if key == "x":
            self.uni_search_regex = not self.uni_search_regex
            if self._refresh_unified_search(record_history=False):
                self._set_status(f"Search regex: {'ON' if self.uni_search_regex else 'OFF'}.", "ok")
            return True
        if key == "z":
            self.uni_search_fuzzy = not self.uni_search_fuzzy
            if self._refresh_unified_search(record_history=False):
                self._set_status(f"Search fuzzy: {'ON' if self.uni_search_fuzzy else 'OFF'}.", "ok")
            return True
        if key == "E":
            self.uni_search_explain = not self.uni_search_explain
            if self._refresh_unified_search(record_history=False):
                self._set_status(f"Search explain: {'ON' if self.uni_search_explain else 'OFF'}.", "ok")
            return True
        if key == "t":
            cycle_e: list[str | None] = [None, *VALID_SEARCH_ENTITIES]
            self.uni_search_entity = cycle_e[(cycle_e.index(self.uni_search_entity) + 1) % len(cycle_e)]
            self.uni_search_idx = 0
            self._refresh_unified_search(record_history=False)
            self._set_status(f"Search entity filter: {self.uni_search_entity or 'all'}.", "ok")
            return True
        if key == "a":
            dym = self.uni_search_data.get("did_you_mean") or []
            if dym:
                self.uni_search_query = str(dym[0]["query"])
                self.uni_search_idx = 0
                self._refresh_unified_search(record_history=True)
                self._set_status(f"Applied suggestion: {self.uni_search_query}", "ok")
            else:
                self._set_status("No 'Did you mean?' suggestion available.", "dim")
            return True
        if key == "H":
            hist = self.store.list_search_history(limit=20)
            lines = [
                f"{idx}. [{h['mode']}{'|rx' if h['regex'] else ''}{'|fz' if h['fuzzy'] else ''}] ({h['result_count']} hits) {h['query']}"
                for idx, h in enumerate(hist, 1)
            ] or ["No recent searches recorded yet."]
            self._open_info_overlay("Recent Search History", lines)
            return True
        if key == "C":
            clr = self.store.clear_search_history()
            self.uni_search_history = []
            self._set_status(f"Cleared {clr['cleared']} search history entries.", "ok")
            return True
        if key == "V":
            self._start_prompt("unified_search_save_view", [("name", "Save search as View name", "")])
            return True
        if key == "c":
            self.uni_search_query = ""
            self.uni_search_entity = None
            self.uni_search_regex = False
            self.uni_search_fuzzy = False
            self.uni_search_explain = False
            self.uni_search_idx = 0
            self._refresh_unified_search(record_history=False)
            self._set_status("Cleared unified search query and toggles.", "dim")
            return True
        return False

    def _handle_resume_key(self, key: str) -> bool:
        items = self.resume_data.get("items") or []
        if key in ("j", "DOWN"):
            if items:
                self.resume_idx = min(len(items) - 1, self.resume_idx + 1)
            return True
        if key in ("k", "UP"):
            if items:
                self.resume_idx = max(0, self.resume_idx - 1)
            return True
        if key == "g":
            self.resume_idx = 0
            return True
        if key == "G":
            if items:
                self.resume_idx = len(items) - 1
            return True
        if key in ("ENTER", "\n", "\r"):
            if items:
                self.open_issue(int(items[self.resume_idx]["number"]))
            return True
        if key == "c":
            try:
                claimed = self.store.claim_next_issue(actor=self.actor)
                self.open_issue(int(claimed["number"]))
                self._set_status(f"Claimed next ready issue #{claimed['number']}.", "ok")
            except ITrackError as err:
                self._set_status(f"Claim failed: {err.message}", "warn")
            return True
        if key == "R":
            self._open_or_ensure_repo_issue()
            return True
        if key == "Z":
            try:
                res = self.store.reap_stale_claims(dry_run=False, actor=self.actor)
                self.refresh()
                self._set_status(f"Reaped {res['reaped_count']} stale claim(s).", "ok")
            except ITrackError as err:
                self._set_status(f"Reap stale failed: {err.message}", "error")
            return True
        return False

    def _handle_issues_key(self, key: str) -> bool:
        items = self.issues_items
        if key in ("j", "DOWN"):
            if items:
                self.issues_idx = min(len(items) - 1, self.issues_idx + 1)
            return True
        if key in ("k", "UP"):
            if items:
                self.issues_idx = max(0, self.issues_idx - 1)
            return True
        if key == "NPAGE":
            if items:
                self.issues_idx = min(len(items) - 1, self.issues_idx + 10)
            return True
        if key == "PPAGE":
            if items:
                self.issues_idx = max(0, self.issues_idx - 10)
            return True
        if key == "g":
            self.issues_idx = 0
            return True
        if key == "G":
            if items:
                self.issues_idx = len(items) - 1
            return True
        if key in ("ENTER", "\n", "\r"):
            if items:
                self.open_issue(int(items[self.issues_idx]["number"]))
            return True
        if key == " ":
            if items:
                num = int(items[self.issues_idx]["number"])
                if num in self.selected_bulk:
                    self.selected_bulk.remove(num)
                else:
                    self.selected_bulk.add(num)
                self._set_status(f"Selected {len(self.selected_bulk)} issue(s) for bulk actions.")
            return True
        if key == "B":
            if not self.selected_bulk:
                self._set_status("Select issues with Space first before pressing B for Bulk Update.", "warn")
                return True
            self._start_prompt(
                "bulk_update",
                [
                    ("status", f"Bulk status ({'/'.join(VALID_STATUSES)}, blank=keep)", ""),
                    ("priority", f"Bulk priority ({'/'.join(VALID_PRIORITIES)}, blank=keep)", ""),
                    ("issue_type", f"Bulk type ({'/'.join(VALID_ISSUE_TYPES)}, blank=keep)", ""),
                    ("assignee", "Bulk assignee ('clear' to unassign, blank=keep)", ""),
                    ("add_labels", "Add labels CSV (blank=skip)", ""),
                ],
            )
            return True
        if key == "D":
            if not self.selected_bulk:
                self._set_status("Select issues with Space first before pressing D for Bulk Delete.", "warn")
                return True
            self._start_prompt(
                "bulk_delete",
                [("confirm", f"Type 'yes' to PERMANENTLY delete {len(self.selected_bulk)} selected issue(s)", "")],
            )
            return True
        if key == "/":
            self._start_prompt("search", [("query", "Search query (blank to clear)", "")])
            return True
        if key == "F":
            self._start_prompt("similar_search", [("query", "Find similar/duplicate issues for text", "")])
            return True
        if key == "f":
            cycle: list[str | None] = [None, *VALID_STATUSES]
            cur_idx_f = cycle.index(self.status_filter) if self.status_filter in cycle else -1
            self.status_filter = cycle[(cur_idx_f + 1) % len(cycle)]
            self.issues_idx = 0
            self.refresh()
            self._set_status(f"Status filter: {self.status_filter or 'all'} ({self.issues_total} issue(s)).")
            return True
        if key == "P":
            cycle_p: list[str | None] = [None, *VALID_PRIORITIES]
            cur_idx_p = cycle_p.index(self.priority_filter) if self.priority_filter in cycle_p else -1
            self.priority_filter = cycle_p[(cur_idx_p + 1) % len(cycle_p)]
            self.issues_idx = 0
            self.refresh()
            self._set_status(f"Priority filter: {self.priority_filter or 'all'} ({self.issues_total} issue(s)).")
            return True
        if key == "t":
            cycle_t: list[str | None] = [None, *VALID_ISSUE_TYPES]
            cur_idx_t = cycle_t.index(self.type_filter) if self.type_filter in cycle_t else -1
            self.type_filter = cycle_t[(cur_idx_t + 1) % len(cycle_t)]
            self.issues_idx = 0
            self.refresh()
            self._set_status(f"Type filter: {self.type_filter or 'all'} ({self.issues_total} issue(s)).")
            return True
        if key == "L":
            self._start_prompt("filter_label", [("label", "Label filter (blank to clear)", "")])
            return True
        if key == "A":
            self._start_prompt("filter_assignee", [("assignee", "Assignee filter (blank to clear)", "")])
            return True
        if key == "M":
            self._start_prompt("filter_milestone", [("milestone", "Milestone filter (blank to clear)", "")])
            return True
        if key == "u":
            self.ready_only = not self.ready_only
            self.issues_idx = 0
            self.refresh()
            self._set_status(
                f"Ready-only queue: {'ON' if self.ready_only else 'OFF'} ({self.issues_total} issue(s)).",
                "accent" if self.ready_only else "normal",
            )
            return True
        if key == "H":
            self.include_archived = not self.include_archived
            self.issues_idx = 0
            self.refresh()
            self._set_status(f"Include archived: {'ON' if self.include_archived else 'OFF'} ({self.issues_total} issue(s)).")
            return True
        if key == "s":
            cur_i = VALID_SORT_FIELDS.index(self.sort_by) if self.sort_by in VALID_SORT_FIELDS else -1
            self.sort_by = VALID_SORT_FIELDS[(cur_i + 1) % len(VALID_SORT_FIELDS)]
            self.refresh()
            self._set_status(f"Sort: {self.sort_by} ({self.sort_order}).")
            return True
        if key == "o":
            self.sort_order = "asc" if self.sort_order == "desc" else "desc"
            self.refresh()
            self._set_status(f"Sort: {self.sort_by} ({self.sort_order}).")
            return True
        if key == "x":
            self.search_query = ""
            self.status_filter = None
            self.priority_filter = None
            self.type_filter = None
            self.label_filter = None
            self.assignee_filter = None
            self.milestone_filter = None
            self.ready_only = False
            self.include_archived = False
            self.active_saved_view_name = None
            self.selected_bulk.clear()
            self.issues_idx = 0
            self.refresh()
            self._set_status("Cleared all issue filters and selections.", "ok")
            return True
        if key == "V":
            self._start_prompt(
                "saved_view_action",
                [
                    ("action", "Saved view action (run/create/delete)", "run"),
                    ("name", "Saved view name", ""),
                ],
            )
            return True
        if key == "n":
            self._start_prompt(
                "create_issue",
                [
                    ("summary", "New issue summary", ""),
                    ("description", "Description", ""),
                    ("issue_type", f"Type ({'/'.join(VALID_ISSUE_TYPES)})", "task"),
                    ("priority", f"Priority ({'/'.join(VALID_PRIORITIES)})", "medium"),
                    ("labels", "Labels CSV (optional)", ""),
                    ("assignee", "Assignee (optional)", ""),
                    ("milestone", "Milestone (optional)", ""),
                    ("due_date", "Due date YYYY-MM-DD (optional)", ""),
                    ("parent", "Parent issue #N (optional)", ""),
                ],
            )
            return True
        if key == "W":
            self._start_prompt(
                "create_issue",
                [
                    ("template", "Template name (e.g. bug-report)", ""),
                    ("summary", "New issue summary", ""),
                    ("description", "Description (blank=template body)", ""),
                    ("file_scopes", "File scopes CSV (optional, e.g. src/auth/**)", ""),
                ],
            )
            return True
        if key == "Q":
            if self.issues_items and 0 <= self.issues_idx < len(self.issues_items):
                sel = self.issues_items[self.issues_idx]
                self._quick_edit_target = (int(sel["number"]), str(sel.get("updated_at") or ""))
                steps = [
                    ("priority", f"Priority ({'/'.join(VALID_PRIORITIES)}, blank=keep)", str(sel.get("priority") or "")),
                    ("assignee", "Assignee (blank=keep, 'clear' to unassign)", str(sel.get("assignee") or "")),
                ]
                if sel.get("issue_type") != "repo":
                    steps.insert(0, ("status", f"Status ({'/'.join(VALID_STATUSES)}, blank=keep)", str(sel.get("status") or "")))
                self._start_prompt("quick_edit_issue", steps)
            return True
        return False

    def _current_board_issue(self) -> dict[str, Any] | None:
        st = BOARD_STATUS_ORDER[self.board_col_idx]
        col = self.board_columns.get(st) or []
        if not col:
            return None
        row = max(0, min(self.board_row_by_col.get(st, 0), len(col) - 1))
        return col[row]

    def _handle_board_key(self, key: str) -> bool:
        st = BOARD_STATUS_ORDER[self.board_col_idx]
        col = self.board_columns.get(st) or []
        if key in ("l", "RIGHT"):
            self.board_col_idx = min(len(BOARD_STATUS_ORDER) - 1, self.board_col_idx + 1)
            return True
        if key in ("h", "LEFT"):
            self.board_col_idx = max(0, self.board_col_idx - 1)
            return True
        if key in ("j", "DOWN"):
            if col:
                self.board_row_by_col[st] = min(len(col) - 1, self.board_row_by_col.get(st, 0) + 1)
            return True
        if key in ("k", "UP"):
            if col:
                self.board_row_by_col[st] = max(0, self.board_row_by_col.get(st, 0) - 1)
            return True
        if key == "g":
            cycle_g: list[str | None] = [None, *VALID_BOARD_GROUP_BY]
            self.board_group_by = cycle_g[(cycle_g.index(self.board_group_by) + 1) % len(cycle_g)]
            self.refresh()
            self._set_status(f"Board swimlanes: {self.board_group_by or 'none'}.")
            return True
        if key in ("ENTER", "\n", "\r"):
            card = self._current_board_issue()
            if card is not None:
                self.open_issue(int(card["number"]))
            return True
        if key in (">", "m"):
            card = self._current_board_issue()
            if card is not None and self.board_col_idx + 1 < len(BOARD_STATUS_ORDER):
                card_num = int(card["number"])
                target_st = BOARD_STATUS_ORDER[self.board_col_idx + 1]
                try:
                    self.store.update_issue(card_num, status=target_st, actor=self.actor)
                    self.board_col_idx += 1
                    self.refresh()
                    for idx, item in enumerate(self.board_columns.get(target_st) or []):
                        if int(item["number"]) == card_num:
                            self.board_row_by_col[target_st] = idx
                            break
                    self._set_status(f"Moved #{card_num} -> {target_st}.", "ok")
                except ITrackError as err:
                    self._set_status(f"Move failed: {err.message}", "error")
            return True
        if key == "<":
            card = self._current_board_issue()
            if card is not None and self.board_col_idx > 0:
                card_num = int(card["number"])
                target_st = BOARD_STATUS_ORDER[self.board_col_idx - 1]
                try:
                    self.store.update_issue(card_num, status=target_st, actor=self.actor)
                    self.board_col_idx -= 1
                    self.refresh()
                    for idx, item in enumerate(self.board_columns.get(target_st) or []):
                        if int(item["number"]) == card_num:
                            self.board_row_by_col[target_st] = idx
                            break
                    self._set_status(f"Moved #{card_num} -> {target_st}.", "ok")
                except ITrackError as err:
                    self._set_status(f"Move failed: {err.message}", "error")
            return True
        return False

    def _handle_detail_key(self, key: str) -> bool:
        if key in ("b", "ESC", "\x1b", "BACKSPACE", "\x7f", "\b"):
            self.switch_view(self.prev_view if self.prev_view != "detail" else "issues")
            return True
        if key in ("j", "DOWN"):
            self.detail_scroll += 1
            return True
        if key in ("k", "UP"):
            self.detail_scroll = max(0, self.detail_scroll - 1)
            return True
        if key == "NPAGE":
            self.detail_scroll += 10
            return True
        if key == "PPAGE":
            self.detail_scroll = max(0, self.detail_scroll - 10)
            return True
        if key == "g":
            self.detail_scroll = 0
            return True
        if self.detail_issue is None or self.selected_issue_number is None:
            return False

        num = int(self.selected_issue_number)
        if key == "e":
            self._start_prompt(
                "edit_issue",
                [
                    ("summary", "New summary (blank=keep)", ""),
                    ("description", "New description (blank=keep)", ""),
                    ("issue_type", f"Type ({'/'.join(VALID_ISSUE_TYPES)}, blank=keep)", ""),
                    ("assignee", "Assignee ('clear' to unassign, blank=keep)", ""),
                    ("milestone", "Milestone ('clear' to remove, blank=keep)", ""),
                    ("due_date", "Due YYYY-MM-DD ('clear' to remove, blank=keep)", ""),
                    ("labels", "Set labels CSV ('clear' to remove, blank=keep)", ""),
                ],
            )
            return True
        if key == "s":
            self._start_prompt(
                "set_status",
                [("status", f"Status ({'/'.join(VALID_STATUSES)})", str(self.detail_issue["status"]))],
            )
            return True
        if key == "p":
            self._start_prompt(
                "set_priority",
                [("priority", f"Priority ({'/'.join(VALID_PRIORITIES)})", str(self.detail_issue["priority"]))],
            )
            return True
        if key == "T":
            self._start_prompt(
                "set_type",
                [("issue_type", f"Type ({'/'.join(VALID_ISSUE_TYPES)})", str(self.detail_issue["issue_type"]))],
            )
            return True
        if key == "c":
            try:
                self.store.claim_issue(num, actor=self.actor, force=False)
                self.refresh()
                self._set_status(f"Claimed #{num} as {self.actor}.", "ok")
            except ITrackError as err:
                self._set_status(f"Claim failed: {err.message}", "warn")
            return True
        if key == "h":
            try:
                upd = self.store.heartbeat_issue(num, ttl="30m", actor=self.actor)
                self.refresh()
                self._set_status(
                    f"Renewed lease on #{num} until {format_timestamp_seconds(upd.get('claim_expires_at'))}.",
                    "ok",
                )
            except ITrackError as err:
                self._set_status(f"Heartbeat failed: {err.message}", "warn")
            return True
        if key == "O":
            self._start_prompt(
                "scope_edit",
                [
                    ("mode", "Scope action (set/add/remove)", "set"),
                    ("patterns", "Glob patterns CSV (e.g. src/auth/**,tests/**)", ""),
                ],
            )
            return True
        if key == "v":
            self._start_prompt(
                "review_action",
                [
                    ("action", "Review action (request/approve/changes_requested)", "request"),
                    ("note", "Review note (optional)", ""),
                ],
            )
            return True
        if key == "V":
            self._start_prompt(
                "verify_record",
                [
                    ("command", "Verification command", "pytest -q"),
                    ("exit_code", "Exit code (0=passed)", "0"),
                    ("excerpt", "Short output excerpt (optional)", ""),
                ],
            )
            return True
        if key == "x":
            try:
                packed = pack_compact_issue_context(self.store, num, max_tokens=1500)
                hdr = f"Compact Context #{num} ({packed['estimated_tokens']}/{packed['max_tokens']} est tokens)"
                self._open_info_overlay(hdr, packed["markdown"].splitlines())
                self._set_status(f"Opened {hdr}.", "ok")
            except ITrackError as err:
                self._set_status(f"Compact context failed: {err.message}", "error")
            return True
        if key == "t":
            tag_cycle: list[str | None] = [None, *VALID_COMMENT_TAGS]
            self.detail_tag_filter = tag_cycle[(tag_cycle.index(self.detail_tag_filter) + 1) % len(tag_cycle)]
            self._set_status(f"Detail comment tag filter: {self.detail_tag_filter or 'all'}.")
            return True
        if key == "X":
            try:
                if self.detail_issue["status"] in ("closed", "canceled"):
                    self.store.reopen_issue(num, actor=self.actor)
                    self.refresh()
                    self._set_status(f"Reopened #{num}.", "ok")
                else:
                    self.store.close_issue(num, actor=self.actor)
                    self.refresh()
                    self._set_status(f"Closed #{num}.", "ok")
            except ITrackError as err:
                self._set_status(f"Transition failed: {err.message}", "error")
            return True
        if key == "C":
            try:
                cloned = self.store.clone_issue(num, actor=self.actor)
                self.open_issue(int(cloned["number"]))
                self._set_status(f"Cloned #{num} -> #{cloned['number']}.", "ok")
            except ITrackError as err:
                self._set_status(f"Clone failed: {err.message}", "error")
            return True
        if key == "A":
            try:
                if self.detail_issue.get("archived"):
                    self.store.restore_issue(num, actor=self.actor)
                    self.refresh()
                    self._set_status(f"Restored #{num} from archive.", "ok")
                else:
                    self.store.archive_issue(num, actor=self.actor)
                    self.refresh()
                    self._set_status(f"Archived #{num}.", "ok")
            except ITrackError as err:
                self._set_status(f"Archive/Restore failed: {err.message}", "error")
            return True
        if key == "D":
            self._start_prompt(
                "delete_issue",
                [("confirm", f"Type 'yes' to PERMANENTLY delete issue #{num}", "")],
            )
            return True
        if key == "N":
            self._start_prompt(
                "create_subissue",
                [
                    ("summary", f"Sub-issue summary under #{num}", ""),
                    ("description", "Sub-issue description", ""),
                    ("issue_type", f"Type ({'/'.join(VALID_ISSUE_TYPES)})", "subtask"),
                    ("priority", f"Priority ({'/'.join(VALID_PRIORITIES)})", "medium"),
                ],
            )
            return True
        if key == "L":
            self._start_prompt(
                "link_add",
                [
                    ("relation_type", f"Relation ({'/'.join(VALID_RELATIONSHIP_TYPES)})", "relates_to"),
                    ("target", "Target issue #N", ""),
                ],
            )
            return True
        if key == "U":
            self._start_prompt(
                "link_remove",
                [
                    ("relation_type", f"Relation to remove ({'/'.join(VALID_RELATIONSHIP_TYPES)})", "relates_to"),
                    ("target", "Target issue #N", ""),
                ],
            )
            return True
        if key == "d":
            self.show_detail_graph = not self.show_detail_graph
            self.refresh()
            self._set_status(f"Dependency DAG graph: {'SHOWN' if self.show_detail_graph else 'hidden'}.")
            return True
        if key == "H":
            self.show_detail_history = not self.show_detail_history
            self._set_status(f"Activity history: {'SHOWN' if self.show_detail_history else 'hidden'}.")
            return True
        if key == "a":
            self._start_prompt("add_comment", [("body", f"Comment on #{num}", "")])
            return True
        if key == "S":
            self._start_prompt(
                "sync_point",
                [
                    ("body", f"{SYNC_POINT_MARKER} update on #{num}", ""),
                    ("release_tag", "Optional release tag (e.g. v2.0.0, blank=auto)", ""),
                    ("release_status", f"Optional release status ({'/'.join(VALID_RELEASE_STATUSES)}, blank=auto)", ""),
                ],
            )
            return True
        if key == "M":
            self._start_prompt(
                "comment_tagged",
                [
                    ("body", f"Tagged comment on #{num}", ""),
                    ("tags", f"Tags CSV ({'/'.join(VALID_COMMENT_TAGS)})", "decision"),
                    ("sync_point", "Mark as [SYNC-POINT]? (y/n)", "n"),
                    ("diff_stat", "Embed git diff --stat summary? (y/n)", "n"),
                ],
            )
            return True
        if key == "E":
            self._start_prompt(
                "edit_comment",
                [
                    ("comment_id", "Comment ID (e.g. C-1 or 1)", ""),
                    ("mode", "Mode (edit/append)", "edit"),
                    ("body", "New or appended body text", ""),
                ],
            )
            return True
        if key == "z":
            self._start_prompt(
                "delete_comment",
                [
                    ("comment_id", "Comment ID to delete (e.g. C-1)", ""),
                    ("confirm", "Type 'yes' to delete comment", ""),
                ],
            )
            return True
        if key == "F":
            self._start_prompt(
                "attach_add",
                [
                    ("file_path", f"Local file path to attach to #{num}", ""),
                    ("description", "Attachment description (optional)", ""),
                ],
            )
            return True
        if key == "R":
            self._start_prompt("attach_remove", [("attachment_id", "Attachment ID to remove", "")])
            return True
        if key == "K":
            self._start_prompt(
                "commit_link",
                [
                    ("sha", "Git commit SHA (7-40 hex)", ""),
                    ("kind", "Link kind (refs/fixes/closes)", "refs"),
                    ("subject", "Commit subject (blank=auto from git)", ""),
                ],
            )
            return True
        if key == "+":
            self._start_prompt("add_checklist", [("title", f"New checklist item for #{num}", "")])
            return True
        if key == "-":
            cl = self.detail_issue.get("checklist") or []
            if cl:
                item = cl[self.detail_checklist_idx % len(cl)]
                try:
                    self.store.delete_checklist_item(num, int(item["id"]), actor=self.actor)
                    self.refresh()
                    self._set_status(f"Removed checklist item #{item['id']}.", "ok")
                except ITrackError as err:
                    self._set_status(f"Checklist remove failed: {err.message}", "error")
            else:
                self._set_status("No checklist items to remove.", "dim")
            return True
        if key == " ":
            cl = self.detail_issue.get("checklist") or []
            if cl:
                item = cl[self.detail_checklist_idx % len(cl)]
                try:
                    toggled = self.store.toggle_checklist_item(num, int(item["id"]), actor=self.actor)
                    self.detail_checklist_idx = (self.detail_checklist_idx + 1) % len(cl)
                    self.refresh()
                    mark = "checked" if toggled["completed"] else "unchecked"
                    self._set_status(f"Checklist item #{toggled['id']} {mark}.", "ok")
                except ITrackError as err:
                    self._set_status(f"Checklist toggle failed: {err.message}", "error")
            else:
                self._set_status("No checklist items on this issue. Press + to add one.", "dim")
            return True
        return False

    def _handle_comments_key(self, key: str) -> bool:
        items = self.comments_data.get("items") or []
        total_pages = int(self.comments_data.get("total_pages") or 1)
        if key in ("j", "DOWN"):
            if items:
                self.comments_idx = min(len(items) - 1, self.comments_idx + 1)
            return True
        if key in ("k", "UP"):
            if items:
                self.comments_idx = max(0, self.comments_idx - 1)
            return True
        if key == "[":
            if self.comments_page > 1:
                self.comments_page -= 1
                self.comments_idx = 0
                self.refresh()
                self._set_status(f"Comments page {self.comments_page}/{total_pages}.")
            return True
        if key == "]":
            if self.comments_page < total_pages:
                self.comments_page += 1
                self.comments_idx = 0
                self.refresh()
                self._set_status(f"Comments page {self.comments_page}/{total_pages}.")
            return True
        if key == "/":
            self._start_prompt("comments_search", [("query", "Search comments (blank=clear)", "")])
            return True
        if key == "A":
            self._start_prompt("comments_author", [("author", "Filter comments by author (blank=clear)", "")])
            return True
        if key == "o":
            self.comments_sort_order = "asc" if self.comments_sort_order == "desc" else "desc"
            self.comments_page = 1
            self.refresh()
            self._set_status(f"Comments sort order: {self.comments_sort_order}.")
            return True
        if key == "t":
            tag_cycle: list[str | None] = [None, *VALID_COMMENT_TAGS]
            self.comments_tag_filter = tag_cycle[(tag_cycle.index(self.comments_tag_filter) + 1) % len(tag_cycle)]
            self.comments_page = 1
            self.refresh()
            self._set_status(f"Comments tag filter: {self.comments_tag_filter or 'all'}.")
            return True
        if key == "x":
            self.comments_search = ""
            self.comments_author = ""
            self.comments_tag_filter = None
            self.comments_page = 1
            self.refresh()
            self._set_status("Cleared comment filters.", "ok")
            return True
        if key in ("ENTER", "\n", "\r"):
            if items:
                self.open_issue(int(items[self.comments_idx]["issue_number"]))
            return True
        return False

    def _handle_ops_key(self, key: str) -> bool:
        if key in ("j", "DOWN"):
            self.ops_scroll += 1
            return True
        if key in ("k", "UP"):
            self.ops_scroll = max(0, self.ops_scroll - 1)
            return True
        if key == "NPAGE":
            self.ops_scroll += 10
            return True
        if key == "PPAGE":
            self.ops_scroll = max(0, self.ops_scroll - 10)
            return True
        if key == "g":
            self.ops_scroll = 0
            return True
        if key == "l":
            self._start_prompt(
                "label_action",
                [
                    ("action", "Label action (create/rename/delete)", "create"),
                    ("name", "Label name", ""),
                    ("extra", "Color #RRGGBB (create) or New Name (rename)", "#3b82f6"),
                ],
            )
            return True
        if key == "v":
            self._start_prompt(
                "saved_view_action",
                [
                    ("action", "Saved view action (run/create/delete)", "run"),
                    ("name", "Saved view name", ""),
                ],
            )
            return True
        if key == "E":
            self._start_prompt(
                "export_workspace",
                [
                    ("format", f"Export format ({'/'.join(VALID_EXPORT_FORMATS)})", "json"),
                    ("path", "Output file path", "itrack-export.json"),
                ],
            )
            return True
        if key == "M":
            self._start_prompt("import_workspace", [("path", "JSON file path to import", "")])
            return True
        if key == "I":
            try:
                res = install_repo_onboarding(self.repo_path, data_dir=self.store.data_dir)
                self.refresh()
                acts = res.get("actions") or []
                self._set_status(f"Onboarding updated ({len(acts)} file(s)).", "ok")
            except ITrackError as err:
                self._set_status(f"Onboard skipped: {err.message}", "warn")
            return True
        if key == "U":
            try:
                res = remove_repo_onboarding(self.repo_path, data_dir=self.store.data_dir)
                self.refresh()
                acts = res.get("actions") or []
                self._set_status(f"Removed onboarding fence ({len(acts)} file(s)).", "ok")
            except ITrackError as err:
                self._set_status(f"Onboard remove failed: {err.message}", "warn")
            return True
        if key == "G":
            try:
                res = sync_repo_commits(self.store, repo_path=self.repo_path, actor=self.actor)
                self.refresh()
                self._set_status(
                    f"Git sync: linked={res['linked_count']}, skipped={res['skipped_existing']}.",
                    "ok",
                )
            except ITrackError as err:
                self._set_status(f"Git sync failed: {err.message}", "warn")
            return True
        if key == "W":
            try:
                st = get_server_status(self.store.data_dir)
                if st.get("running"):
                    stop_server(self.store.data_dir)
                    self.refresh()
                    self._set_status("Stopped background Web UI server.", "ok")
                else:
                    started = start_server(self.store.data_dir, port=0)
                    self.refresh()
                    self._set_status(f"Started Web UI server at {started.get('url')}.", "ok")
            except ITrackError as err:
                self._set_status(f"Server toggle failed: {err.message}", "warn")
            return True
        if key == "R":
            self._open_or_ensure_repo_issue()
            return True
        if key in ("d", "D"):
            do_fix = key == "D"
            try:
                rep = run_workspace_doctor(self.store, repo_path=self.repo_path, fix=do_fix, actor=self.actor)
                self.refresh()
                lines_out = [
                    f"Health: {rep['health'].upper()} (ok={rep['summary']['ok']}, warn={rep['summary']['warn']}, error={rep['summary']['error']})",
                    "",
                ]
                for chk in rep.get("checks") or []:
                    lines_out.append(f"  [{chk['status'].upper():5s}] {chk['name']}: {chk['message']}")
                if rep.get("fixes_applied"):
                    lines_out.append("")
                    lines_out.append("Fixes Applied:")
                    for fx in rep["fixes_applied"]:
                        lines_out.append(f"  - {fx}")
                self._open_info_overlay("Workspace Doctor" + (" (Auto-Fix)" if do_fix else ""), lines_out)
                self._set_status(f"Doctor {rep['health'].upper()} (fixes={len(rep.get('fixes_applied') or [])}).", "ok" if rep["ok"] else "warn")
            except ITrackError as err:
                self._set_status(f"Doctor failed: {err.message}", "error")
            return True
        if key == "y":
            try:
                res = sync_ledger(self.store, actor=self.actor)
                self.refresh()
                self._set_status(f"Synced ledger.jsonl ({res['records']} records, {res['size_bytes']} B).", "ok")
            except ITrackError as err:
                self._set_status(f"Ledger sync failed: {err.message}", "error")
            return True
        if key == "Y":
            try:
                res = install_merge_driver(repo_path=self.repo_path)
                self.refresh()
                self._set_status(f"Installed 3-way Git merge driver in {res['repo_root']}.", "ok")
            except ITrackError as err:
                self._set_status(f"Merge driver install failed: {err.message}", "warn")
            return True
        if key in ("c", "C"):
            is_dry = key == "c"
            try:
                res = run_workspace_gc(self.store, dry_run=is_dry, actor=self.actor)
                self.refresh()
                lbl = "GC dry-run" if is_dry else "GC completed"
                self._set_status(
                    f"{lbl}: deduped={res['deduped_count']}, pruned={res['pruned_orphan_count']}, freed={_format_bytes(res['bytes_freed'])}.",
                    "ok",
                )
            except ITrackError as err:
                self._set_status(f"GC failed: {err.message}", "error")
            return True
        if key == "T":
            self._start_prompt(
                "template_action",
                [
                    ("action", "Template action (seed/create/delete)", "seed"),
                    ("name", "Template name (blank for seed)", ""),
                    ("description", "Description (for create)", ""),
                    ("issue_type", f"Default type ({'/'.join(VALID_ISSUE_TYPES)})", "task"),
                    ("priority", f"Default priority ({'/'.join(VALID_PRIORITIES)})", "medium"),
                ],
            )
            return True
        if key == "P":
            try:
                chg = generate_changelog(self.store, include_open=False, repo_path=self.repo_path)
                self._open_info_overlay(
                    f"Release Changelog ({chg['total_issues']} issue(s))",
                    chg["markdown"].splitlines(),
                )
                self._set_status(f"Generated changelog ({chg['total_issues']} issue(s)).", "ok")
            except ITrackError as err:
                self._set_status(f"Changelog failed: {err.message}", "error")
            return True
        if key == "b":
            self._start_prompt(
                "remote_link",
                [
                    ("issue_number", "Local issue #N to link", str(self.selected_issue_number or "")),
                    ("provider", f"Provider ({'/'.join(VALID_REMOTE_PROVIDERS)})", "github"),
                    ("repo", "Remote repo (owner/repo)", ""),
                    ("remote_number", "Remote issue #/IID", ""),
                ],
            )
            return True
        if key == "u":
            try:
                info = check_for_upgrade()
                lines_out = [
                    f"Installed Version : {info['current_version']}",
                    f"Latest Release    : {info['latest_version']} ({info.get('latest_tag') or '-'})",
                    f"Update Available  : {'YES' if info['update_available'] else 'no (up to date)'}",
                    f"Release URL       : {info.get('release_url') or '-'}",
                ]
                self._open_info_overlay("iTrack Self-Upgrader", lines_out)
                self._set_status(f"Upgrade check: current={info['current_version']} latest={info['latest_version']}.", "ok")
            except ITrackError as err:
                self._set_status(f"Upgrade check: {err.message}", "warn")
            return True
        if key == "S":
            try:
                sec = scan_workspace_for_secrets(self.store)
                sec_status = "CLEAN" if sec["clean"] else f"{sec['findings_count']} FINDING(S)"
                lines_sec = [
                    f"Status: {sec_status}",
                    f"Scanned: issues={sec['scanned']['issues']}, comments={sec['scanned']['comments']}, verifications={sec['scanned']['verifications']}",
                    "",
                ]
                for f in sec.get("findings") or []:
                    lines_sec.append(f"[!] #{f['issue_number']} {f['source']} ({f['label']}): {f['preview']}")
                if sec["clean"]:
                    lines_sec.append("No high-confidence secrets detected.")
                self._open_info_overlay("Secret Leak Guard Scan", lines_sec)
                self._set_status(
                    "Secrets scan: CLEAN." if sec["clean"] else f"Secrets scan: {sec['findings_count']} finding(s)!",
                    "ok" if sec["clean"] else "warn",
                )
            except ITrackError as err:
                self._set_status(f"Secrets scan failed: {err.message}", "error")
            return True
        if key == "B":
            try:
                res = create_backup(self.store, reason="tui-manual", actor=self.actor)
                self.refresh()
                self._set_status(f"Created backup {res['backup_id']} ({res['size_bytes']} bytes).", "ok")
            except ITrackError as err:
                self._set_status(f"Backup failed: {err.message}", "error")
            return True
        if key == "K":
            self._start_prompt(
                "backup_restore_prompt",
                [("backup_ref", "Backup ID/filename or 'latest'", "latest")],
            )
            return True
        if key == "h":
            self._start_prompt(
                "hook_manage_prompt",
                [
                    ("action", "Local hook action (list/add/remove/test)", "list"),
                    ("name", "Hook name or ID (for add/remove/test)", ""),
                    ("events", "Events CSV or * (for add)", "*"),
                    ("hook_action", f"Action ({'/'.join(VALID_HOOK_ACTIONS)}, for add)", "desktop_notify"),
                    ("target", "Target log path or command (for add)", ""),
                ],
            )
            return True
        return False

    # ------------------------------------------------------------------
    # Rendering (Styled Lines -> Plain Snapshot or Curses Screen)
    # ------------------------------------------------------------------
    def _render_header(self, width: int) -> list[_StyledLine]:
        title = f" iTrack v{VERSION} TUI  |  {self.store.data_dir.name} "
        inbox_cnt = int(self.inbox_data.get("total_attention") or 0)
        tabs: list[str] = []
        for idx, name in enumerate(VALID_TUI_VIEWS, 1):
            label = f"{idx}:{name.capitalize()}"
            if name == "inbox" and inbox_cnt > 0:
                label = f"{label}({inbox_cnt})"
            tabs.append(f"[{label}]" if name == self.view else f" {label} ")
        tab_bar = " ".join(tabs)
        right = " #:Jump  ?:Help  q:Quit "
        top = _pad(title, max(10, width - len(right))) + right[: max(0, width - max(10, width - len(right)))]
        return [
            _StyledLine(_pad(top, width), "header"),
            _StyledLine(_pad(f" {tab_bar}", width), "tab"),
            _StyledLine("-" * width, "dim"),
        ]

    def _render_footer(self, width: int) -> list[_StyledLine]:
        if self.prompt is not None:
            prompt_bar = f" INPUT ({self.prompt.step_idx + 1}/{len(self.prompt.steps)}): {self.prompt.current_label} "
            return [
                _StyledLine("-" * width, "dim"),
                _StyledLine(_pad(prompt_bar, width), "header"),
            ]
        hints_by_view = {
            "resume": "j/k:Move Enter:Open c:Claim R:RepoLog Z:ReapStale #:Jump r:Refresh 1-8:Views ?:Help q:Quit",
            "issues": "j/k:Move Enter:Open /:Find F:Similar Q:QuickEdit f/P/t/L/A/M/u/H:Filter Space:Sel B/D:Bulk n:New V:Views",
            "board": "h/l:Col  j/k:Card  Enter:Open  m/>:Next Col  <:Prev Col  g:GroupBy  r:Refresh  1-8:Views",
            "detail": "e:Edit s/p/T/c/h/X O:Scope v:Rev V:Verify x:Compact t:Tag a/S/E/z:Cmt +/-/Spc:Chk F/R:Att K:Git H:Log",
            "comments": "j/k:Move  [/]:Page  /:Search  A:Author  t:Tag  o:Sort  x:Clear  Enter:Open Issue  1-8:Views",
            "ops": "j/k:Scroll R:Repo d/D:Doc y/Y:Led c/C:GC T:Tpl P:Chg S:Secrets B/K:Backup h:Hooks G:Git W:Web 1-8:Views",
            "search": "/:Query m:Mode x:Regex z:Fuzzy E:Explain t:Entity a:ApplyDYM H:History C:ClrHist V:SaveView c:Reset Enter:Open",
            "inbox": "j/k:Move  Enter:Open  A:ApproveReview  X:RequestChanges  Z:ReapStale  @:FilterActor  c:Clear  1-8:Views",
        }
        return [
            _StyledLine("-" * width, "dim"),
            _StyledLine(_pad(f" {self.status_message}", width), self.status_level),
            _StyledLine(_pad(f" {hints_by_view.get(self.view, '')}", width), "dim"),
        ]

    def _render_help_overlay(self, width: int, body_h: int) -> list[_StyledLine]:
        out: list[_StyledLine] = [
            _StyledLine(
                _pad(
                    f" iTrack v{VERSION} TUI — 100% CLI/Web UI/TUI Parity ({len(FEATURES_CATALOG)} features) [? or Esc to close]",
                    width,
                ),
                "accent",
            ),
            _StyledLine("", "normal"),
        ]
        for group, keys, desc in TUI_KEYBINDINGS:
            row = f"  [{group:<10}]  {keys:<22}  {desc}"
            out.append(_StyledLine(_pad(row, width), "normal"))
        out.append(_StyledLine("", "normal"))
        out.append(
            _StyledLine(
                _pad("  Agent tip: pass `itrack.py tui --snapshot --view <V> --json` (or MCP `itrack_tui_snapshot`) when non-interactive.", width),
                "dim",
            )
        )
        return out[:body_h]

    def _render_resume_body(self, width: int, body_h: int) -> list[_StyledLine]:
        items = self.resume_data.get("items") or []
        stats = self.ops_data.get("stats") or {}
        summary = (
            f" Active/Resume Items: {len(items)}  |  With {SYNC_POINT_MARKER}: {self.resume_data.get('with_sync_point', 0)}"
            f"  |  Total Issues: {stats.get('total_issues', 0)}  |  Ready Queue: {stats.get('ready_count', 0)}"
        )
        lines: list[_StyledLine] = [_StyledLine(_pad(summary, width), "accent")]
        repo_iss = self.resume_data.get("repo_issue")
        if isinstance(repo_iss, dict):
            lines.append(
                _StyledLine(
                    _pad(
                        f" [REPO LOG] #{repo_iss['number']} — {repo_iss['summary']} "
                        f"(Comments: {repo_iss.get('comment_count', 0)} | Press R to open)",
                        width,
                    ),
                    "ok",
                )
            )
        stale_claims = self.resume_data.get("stale_claims") or []
        pending_revs = self.resume_data.get("pending_reviews") or []
        if stale_claims or pending_revs:
            alerts: list[str] = []
            if stale_claims:
                alerts.append(f"Stale Claims: {len(stale_claims)} (Z:Reap)")
            if pending_revs:
                alerts.append(f"Pending Reviews: {len(pending_revs)}")
            lines.append(_StyledLine(_pad(" [ALERTS] " + "  |  ".join(alerts), width), "warn"))
        k_dec = len(self.resume_data.get("key_decisions") or [])
        k_cav = len(self.resume_data.get("active_caveats") or [])
        k_blk = len(self.resume_data.get("active_blockers") or [])
        if k_dec or k_cav or k_blk:
            lines.append(
                _StyledLine(
                    _pad(f" [TAGGED MEMORY] Decisions: {k_dec}  |  Caveats: {k_cav}  |  Blockers: {k_blk}", width),
                    "dim",
                )
            )
        if not items:
            lines.append(_StyledLine("", "normal"))
            lines.append(_StyledLine(_pad("  No active or [SYNC-POINT] issues right now. Press '2' for Issues or 'c' to claim next ready.", width), "dim"))
            return lines[:body_h]

        lines.append(
            _StyledLine(
                _pad(f" {'ID':<6} {'STATUS':<12} {'PRIO':<8} {'TYPE':<10} {'CHK':<6} {'UPDATED (UTC)':<23} SUMMARY", width),
                "dim",
            )
        )
        avail = max(1, body_h - len(lines) - 4)
        start = max(0, self.resume_idx - avail + 1)
        for idx in range(start, min(len(items), start + avail)):
            it = items[idx]
            chk = it.get("checklist_progress") or {}
            chk_str = f"{chk.get('done', 0)}/{chk.get('total', 0)}" if chk.get("total") else "-"
            upd = format_timestamp_seconds(it.get("updated_at"))
            prefix = ">" if idx == self.resume_idx else " "
            row = (
                f"{prefix}#{it['number']:<5} {it['status']:<12} {it['priority']:<8} "
                f"{it['issue_type']:<10} {chk_str:<6} {upd:<23} {it['summary']}"
            )
            style = "selected" if idx == self.resume_idx else _status_style(str(it["status"]))
            lines.append(_StyledLine(_pad(row, width), style))

        cur_item = items[self.resume_idx]
        sp = cur_item.get("latest_sync_point")
        lines.append(_StyledLine("-" * width, "dim"))
        if isinstance(sp, dict):
            sp_ts = format_timestamp_seconds(sp.get("updated_at") or sp.get("created_at"))
            sp_hdr = f" Latest {SYNC_POINT_MARKER} on #{cur_item['number']} ({sp.get('display_id')}, {sp.get('author')}, {sp_ts}):"
            lines.append(_StyledLine(_pad(sp_hdr, width), "accent"))
            excerpt = " ".join((sp.get("body_text") or "").split())
            for wline in textwrap.wrap(excerpt, width=max(20, width - 3))[:2]:
                lines.append(_StyledLine(_pad(f"   {wline}", width), "normal"))
        else:
            lines.append(
                _StyledLine(
                    _pad(f" Selected #{cur_item['number']} has no {SYNC_POINT_MARKER} yet. Press Enter -> 'S' to post one.", width),
                    "dim",
                )
            )
        return lines[:body_h]

    def _render_issues_body(self, width: int, body_h: int) -> list[_StyledLine]:
        f_parts = [
            f"status={self.status_filter or 'all'}",
            f"prio={self.priority_filter or 'all'}",
            f"type={self.type_filter or 'all'}",
            f"ready={'ON' if self.ready_only else 'off'}",
            f"sort={self.sort_by}:{self.sort_order}",
        ]
        if self.label_filter:
            f_parts.append(f"label={self.label_filter}")
        if self.assignee_filter:
            f_parts.append(f"assignee={self.assignee_filter}")
        if self.milestone_filter:
            f_parts.append(f"ms={self.milestone_filter}")
        if self.include_archived:
            f_parts.append("archived=ON")
        if self.search_query:
            f_parts.append(f'q="{self.search_query}"')
        if self.active_saved_view_name:
            f_parts.append(f"view={self.active_saved_view_name}")
        if self.selected_bulk:
            f_parts.append(f"sel={len(self.selected_bulk)}")
        header = f" Issues ({self.issues_total}) | " + " ".join(f_parts)
        lines: list[_StyledLine] = [
            _StyledLine(_pad(header, width), "accent"),
            _StyledLine(
                _pad(f"  {'ID':<6} {'STATUS':<12} {'PRIO':<8} {'TYPE':<10} {'CHK':<6} {'UPDATED (UTC)':<23} SUMMARY", width),
                "dim",
            ),
        ]
        if not self.issues_items:
            lines.append(_StyledLine(_pad("  No issues match the current filters. Press 'x' to clear or 'n' to create one.", width), "dim"))
            return lines[:body_h]

        avail = max(1, body_h - len(lines))
        start = max(0, self.issues_idx - avail + 1)
        for idx in range(start, min(len(self.issues_items), start + avail)):
            it = self.issues_items[idx]
            num = int(it["number"])
            chk = it.get("checklist_progress") or {}
            chk_str = f"{chk.get('done', 0)}/{chk.get('total', 0)}" if chk.get("total") else "-"
            upd = format_timestamp_seconds(it.get("updated_at"))
            prefix = ">" if idx == self.issues_idx else " "
            sel_mark = "*" if num in self.selected_bulk else " "
            arch_tag = " [ARCH]" if it.get("archived") else ""
            row = (
                f"{prefix}{sel_mark}#{num:<5} {it['status']:<12} {it['priority']:<8} "
                f"{it['issue_type']:<10} {chk_str:<6} {upd:<23} {it['summary']}{arch_tag}"
            )
            style = "selected" if idx == self.issues_idx else _status_style(str(it["status"]))
            lines.append(_StyledLine(_pad(row, width), style))
        return lines[:body_h]

    def _render_board_body(self, width: int, body_h: int) -> list[_StyledLine]:
        min_col_w = 22
        visible_cols = max(1, min(len(BOARD_STATUS_ORDER), width // min_col_w))
        start_col = max(0, min(self.board_col_idx - visible_cols + 1, len(BOARD_STATUS_ORDER) - visible_cols))
        end_col = start_col + visible_cols
        shown_statuses = BOARD_STATUS_ORDER[start_col:end_col]
        col_w = max(14, (width - (visible_cols - 1)) // visible_cols)

        swim_str = f"  |  Group-By: {self.board_group_by}" if self.board_group_by else ""
        info = (
            f" Kanban Board  |  Active Column: {BOARD_STATUS_ORDER[self.board_col_idx].upper()} "
            f"({self.board_col_idx + 1}/{len(BOARD_STATUS_ORDER)})  |  Cols {start_col + 1}-{end_col}{swim_str}"
        )
        lines: list[_StyledLine] = [_StyledLine(_pad(info, width), "accent")]

        hdr_cells: list[str] = []
        for idx, st in enumerate(shown_statuses, start_col):
            cnt = len(self.board_columns.get(st) or [])
            marker = "*" if idx == self.board_col_idx else " "
            hdr_cells.append(_pad(f"{marker}{st.upper()} ({cnt})", col_w))
        lines.append(_StyledLine("|".join(hdr_cells)[:width], "tab"))

        avail_rows = max(1, body_h - len(lines))
        for r in range(avail_rows):
            row_cells: list[str] = []
            has_selected_in_row = False
            for idx, st in enumerate(shown_statuses, start_col):
                cards = self.board_columns.get(st) or []
                if r < len(cards):
                    card = cards[r]
                    is_sel = idx == self.board_col_idx and r == self.board_row_by_col.get(st, 0)
                    if is_sel:
                        has_selected_in_row = True
                    p_tag = str(card.get("priority") or "")[:1].upper()
                    mark = ">" if is_sel else " "
                    lane_suffix = ""
                    if self.board_group_by == "milestone" and card.get("milestone"):
                        lane_suffix = f" ({card['milestone']})"
                    elif self.board_group_by == "assignee" and card.get("assignee"):
                        lane_suffix = f" (@{card['assignee']})"
                    txt = f"{mark}#{card['number']} [{p_tag}] {card['summary']}{lane_suffix}"
                    row_cells.append(_pad(txt, col_w))
                else:
                    row_cells.append(" " * col_w)
            line_txt = "|".join(row_cells)[:width]
            lines.append(_StyledLine(_pad(line_txt, width), "selected" if has_selected_in_row else "normal"))
        return lines[:body_h]

    def _build_detail_lines(self, width: int) -> list[_StyledLine]:
        if self.detail_issue is None:
            return [
                _StyledLine(_pad(" No issue selected. Switch to 1:Resume, 2:Issues, or 3:Board and press Enter, or press # to jump.", width), "dim")
            ]
        iss = self.detail_issue
        wrap_w = max(24, width - 4)
        out: list[_StyledLine] = []
        arch_badge = " [ARCHIVED]" if iss.get("archived") else ""
        out.append(_StyledLine(_pad(f" #{iss['number']} — {iss['summary']}{arch_badge}", width), "accent"))
        meta1 = (
            f" Status: {iss['status']}  |  Priority: {iss['priority']}  |  Type: {iss['issue_type']}"
            f"  |  Assignee: {iss.get('assignee') or '-'}  |  Claimed: {iss.get('claimed_by') or '-'}"
        )
        out.append(_StyledLine(_pad(meta1, width), _status_style(str(iss["status"]))))
        labels_str = ", ".join(iss.get("labels") or []) or "-"
        parent_str = f"#{iss['parent_number']}" if iss.get("parent_number") else "-"
        meta2 = (
            f" Labels: {labels_str}  |  Parent: {parent_str}  |  Milestone: {iss.get('milestone') or '-'}"
            f"  |  Due: {iss.get('due_date') or '-'}"
        )
        out.append(_StyledLine(_pad(meta2, width), "dim"))
        ts_line = (
            f" Created: {format_timestamp_seconds(iss.get('created_at'))}"
            f"  |  Updated: {format_timestamp_seconds(iss.get('updated_at'))}"
            f"  |  Closed: {format_timestamp_seconds(iss.get('closed_at'))}"
        )
        out.append(_StyledLine(_pad(ts_line, width), "dim"))
        if iss.get("claim_expires_at"):
            stale_mark = " [STALE]" if iss.get("is_claim_stale") else ""
            out.append(
                _StyledLine(
                    _pad(
                        f" Claim Lease: expires {format_timestamp_seconds(iss.get('claim_expires_at'))}{stale_mark}  (h:Renew Heartbeat)",
                        width,
                    ),
                    "warn" if iss.get("is_claim_stale") else "dim",
                )
            )
        scopes = iss.get("file_scopes") or []
        if scopes:
            conf_cnt = int((self.detail_scope_conflicts or {}).get("conflict_count") or 0)
            conf_note = f"  [OVERLAP: {conf_cnt} active issue(s)!]" if conf_cnt else "  [no overlap]"
            out.append(
                _StyledLine(
                    _pad(f" File Scopes: {', '.join(scopes)}{conf_note}  (O:Edit)", width),
                    "warn" if conf_cnt else "dim",
                )
            )
        rstate = iss.get("review_state")
        if rstate and rstate != "none":
            rby = iss.get("reviewed_by") or iss.get("review_requested_by") or "-"
            rnote = f" — {iss['review_note']}" if iss.get("review_note") else ""
            out.append(
                _StyledLine(
                    _pad(f" Review Gate: {rstate.upper()} (by {rby}){rnote}  (v:Update)", width),
                    "ok" if rstate == "approved" else ("warn" if rstate == "changes_requested" else "accent"),
                )
            )
        latest_v = iss.get("latest_verification")
        if isinstance(latest_v, dict):
            out.append(
                _StyledLine(
                    _pad(
                        f" Verification: {latest_v['status'].upper()} (exit={latest_v['exit_code']}) `{latest_v['command']}`  (V:Record)",
                        width,
                    ),
                    "ok" if latest_v["exit_code"] == 0 else "error",
                )
            )
        rl = iss.get("remote_link")
        if isinstance(rl, dict) and rl.get("provider") and rl.get("repo"):
            out.append(
                _StyledLine(
                    _pad(
                        f" Remote Bridge: {rl['provider']}:{rl['repo']}#{rl.get('number') or ''}",
                        width,
                    ),
                    "dim",
                )
            )
        ba_pairs = iss.get("before_after_pairs") or []
        if ba_pairs:
            out.append(
                _StyledLine(
                    _pad(f" Visual Evidence: {len(ba_pairs)} Before/After pair(s) (open Web UI lightbox slider to compare)", width),
                    "accent",
                )
            )
        out.append(_StyledLine("", "normal"))

        # Description
        out.append(_StyledLine(_pad(" Description:  (e:Edit)", width), "tab"))
        rendered_desc = render_rich_html_for_cli(
            iss.get("description") or "",
            media_items=iss.get("description_images") or [],
            display_mode="cli",
        )
        for para in rendered_desc.splitlines() or ["(empty)"]:
            for wline in textwrap.wrap(para, width=wrap_w) or [""]:
                out.append(_StyledLine(_pad(f"   {wline}", width), "normal"))

        # Checklist
        cl = iss.get("checklist") or []
        prog = iss.get("checklist_progress") or {}
        out.append(_StyledLine("", "normal"))
        out.append(
            _StyledLine(
                _pad(f" Acceptance Checklist ({prog.get('done', 0)}/{prog.get('total', 0)}):  (+:Add  Space:Toggle  -:Remove)", width),
                "tab",
            )
        )
        if not cl:
            out.append(_StyledLine(_pad("   (none — press '+' to add an item)", width), "dim"))
        else:
            for idx, item in enumerate(cl):
                box = "[x]" if item.get("completed") else "[ ]"
                ptr = ">" if idx == self.detail_checklist_idx else " "
                out.append(
                    _StyledLine(
                        _pad(f"  {ptr}{box} (#{item['id']}) {item['title']}", width),
                        "ok" if item.get("completed") else "normal",
                    )
                )

        # Sub-issues & Relationships
        subissues = iss.get("subissues") or []
        rels = iss.get("relationships") or []
        if subissues:
            out.append(_StyledLine("", "normal"))
            out.append(_StyledLine(_pad(f" Sub-issues ({len(subissues)}):  (N:Add sub-issue)", width), "tab"))
            for sub in subissues:
                out.append(
                    _StyledLine(
                        _pad(f"   #{sub['number']} [{sub['status']}] ({sub['issue_type']}) {sub['summary']}", width),
                        _status_style(str(sub["status"])),
                    )
                )
        if rels:
            out.append(_StyledLine("", "normal"))
            out.append(_StyledLine(_pad(f" Relationships ({len(rels)}):  (L:Add  U:Remove  d:DAG)", width), "tab"))
            for rel in rels:
                out.append(
                    _StyledLine(
                        _pad(
                            f"   {rel['relation_type']} -> #{rel['target_number']} [{rel.get('target_status', '?')}] {rel.get('target_summary', '')}",
                            width,
                        ),
                        "normal",
                    )
                )

        # Optional Dependency DAG Graph (toggled with `d`)
        if self.show_detail_graph and self.detail_graph_data:
            g = self.detail_graph_data
            nodes = g.get("nodes") or []
            up = [n for n in nodes if int(n.get("layer") or 0) < 0]
            down = [n for n in nodes if int(n.get("layer") or 0) > 0]
            out.append(_StyledLine("", "normal"))
            out.append(_StyledLine(_pad(f" Dependency DAG Graph ({g.get('node_count', len(nodes))} nodes, {g.get('edge_count', 0)} edges) (d to hide):", width), "tab"))
            out.append(_StyledLine(_pad(f"   Upstream blockers  ({len(up)}): " + (", ".join(f"#{n['number']}[{n['status']}]" for n in up) or "none"), width), "normal"))
            out.append(_StyledLine(_pad(f"   Downstream blocked ({len(down)}): " + (", ".join(f"#{n['number']}[{n['status']}]" for n in down) or "none"), width), "normal"))

        # Attachments
        attachments = iss.get("attachments") or []
        if attachments:
            out.append(_StyledLine("", "normal"))
            out.append(_StyledLine(_pad(f" Attachments ({len(attachments)}):  (F:Attach  R:Remove)", width), "tab"))
            for att in attachments:
                out.append(
                    _StyledLine(
                        _pad(
                            f"   [#{att['id']}] {att['filename']} ({_format_bytes(int(att.get('size_bytes') or 0))}, {att.get('mime_type', '')}) -> {att.get('local_path') or ''}",
                            width,
                        ),
                        "normal",
                    )
                )

        # Linked Git Commits
        commits = iss.get("commits") or []
        if commits:
            out.append(_StyledLine("", "normal"))
            out.append(_StyledLine(_pad(f" Linked Commits ({len(commits)}):  (K:Link SHA)", width), "tab"))
            for cm in commits:
                cts = format_timestamp_seconds(cm.get("committed_at") or cm.get("created_at"))
                out.append(
                    _StyledLine(
                        _pad(f"   {cm['short_sha']} ({cm['link_kind']}) {cm['subject']} [{cts}]", width),
                        "normal",
                    )
                )

        # Comments
        comments = iss.get("comments") or []
        if self.detail_tag_filter:
            comments = [c for c in comments if self.detail_tag_filter in (c.get("tags") or [])]
        tag_hdr = f" [tag={self.detail_tag_filter}]" if self.detail_tag_filter else ""
        out.append(_StyledLine("", "normal"))
        out.append(
            _StyledLine(
                _pad(
                    f" Comments ({len(comments)}){tag_hdr}:  (a:Add  S:[SYNC-POINT]  t:FilterTag  E:Edit/Append  z:Delete)",
                    width,
                ),
                "tab",
            )
        )
        if not comments:
            out.append(_StyledLine(_pad("   (no matching comments — press 'a' to add, 'S' for [SYNC-POINT], or 't' to clear tag)", width), "dim"))
        else:
            for cmt in comments:
                cts = format_timestamp_seconds(cmt.get("updated_at") or cmt.get("created_at"))
                badges: list[str] = []
                if cmt.get("tags"):
                    badges.append("#" + ",#".join(str(tg) for tg in cmt["tags"]))
                if cmt.get("commit_sha"):
                    badges.append(f"git:{str(cmt['commit_sha'])[:7]}")
                if cmt.get("release_tag"):
                    badges.append(f"rel:{cmt['release_tag']}({cmt.get('release_status') or 'tagged'})")
                badge_str = ("  [" + " | ".join(badges) + "]") if badges else ""
                is_sp = SYNC_POINT_MARKER.lower() in (cmt.get("body_text") or "").lower()
                out.append(
                    _StyledLine(
                        _pad(f"   [{cmt['display_id']}] {cmt['author']} @ {cts}{badge_str}", width),
                        "accent" if is_sp else "dim",
                    )
                )
                cbody = render_rich_html_for_cli(
                    cmt.get("body") or "",
                    media_items=cmt.get("images") or [],
                    display_mode="cli",
                )
                for para in cbody.splitlines() or [""]:
                    for wline in textwrap.wrap(para, width=max(20, wrap_w - 2)) or [""]:
                        out.append(_StyledLine(_pad(f"     {wline}", width), "normal"))

        # Optional Activity Audit Log (toggled with `H`)
        if self.show_detail_history:
            acts = iss.get("activity") or []
            out.append(_StyledLine("", "normal"))
            out.append(_StyledLine(_pad(f" Activity Audit Log ({len(acts)}) (H to hide):", width), "tab"))
            for act in acts[-15:]:
                ats = format_timestamp_seconds(act.get("created_at"))
                out.append(
                    _StyledLine(
                        _pad(f"   [{ats}] {act.get('actor')} — {act.get('summary')}", width),
                        "dim",
                    )
                )

        return out

    def _render_detail_body(self, width: int, body_h: int) -> list[_StyledLine]:
        all_lines = self._build_detail_lines(width)
        max_scroll = max(0, len(all_lines) - body_h)
        self.detail_scroll = max(0, min(self.detail_scroll, max_scroll))
        return all_lines[self.detail_scroll : self.detail_scroll + body_h]

    def _render_comments_body(self, width: int, body_h: int) -> list[_StyledLine]:
        data = self.comments_data
        items = data.get("items") or []
        total = int(data.get("total") or 0)
        page = int(data.get("page") or 1)
        total_pages = int(data.get("total_pages") or 1)
        f_parts = [f"page={page}/{total_pages}", f"sort={self.comments_sort_order}"]
        if self.comments_tag_filter:
            f_parts.append(f"tag={self.comments_tag_filter}")
        if self.comments_author:
            f_parts.append(f"author={self.comments_author}")
        if self.comments_search:
            f_parts.append(f'q="{self.comments_search}"')
        lines: list[_StyledLine] = [
            _StyledLine(_pad(f" Workspace Comments ({total})  |  " + "  ".join(f_parts), width), "accent"),
            _StyledLine(
                _pad(f" {'C-ID':<7} {'ISSUE':<7} {'STATUS':<12} {'AUTHOR':<12} {'UPDATED (UTC)':<23} EXCERPT", width),
                "dim",
            ),
        ]
        if not items:
            lines.append(_StyledLine(_pad("  No comments match the current filter. Press 'x' to clear.", width), "dim"))
            return lines[:body_h]

        avail = max(1, body_h - len(lines))
        start = max(0, self.comments_idx - avail + 1)
        for idx in range(start, min(len(items), start + avail)):
            cm = items[idx]
            prefix = ">" if idx == self.comments_idx else " "
            upd = format_timestamp_seconds(cm.get("updated_at") or cm.get("created_at"))
            excerpt = " ".join((cm.get("body_text") or "").split())
            rel_tag = f" [{cm['release_tag']}]" if cm.get("release_tag") else ""
            tg_str = (" [" + ",".join(f"#{tg}" for tg in cm["tags"]) + "]") if cm.get("tags") else ""
            row = (
                f"{prefix}{cm['display_id']:<6} #{cm['issue_number']:<6} {str(cm.get('issue_status') or '-'):<12} "
                f"{str(cm.get('author') or '-'):<12} {upd:<23} {excerpt}{tg_str}{rel_tag}"
            )
            style = "selected" if idx == self.comments_idx else "normal"
            lines.append(_StyledLine(_pad(row, width), style))
        return lines[:body_h]

    def _render_ops_body(self, width: int, body_h: int) -> list[_StyledLine]:
        ops = self.ops_data
        stats = ops.get("stats") or {}
        milestones = ops.get("milestones") or []
        labels = ops.get("labels") or []
        saved_views = ops.get("saved_views") or []
        recent_events = ops.get("recent_events") or []
        onboard = ops.get("onboard") or {}
        git_head = ops.get("git_head") or {}
        git_hook = ops.get("git_hook") or {}
        server = ops.get("server") or {}

        lines: list[_StyledLine] = [
            _StyledLine(_pad(" Workspace Operations & Health Overview", width), "accent"),
            _StyledLine("", "normal"),
            _StyledLine(_pad(" [Storage, Provenance & Server]  (W:Start/Stop Web Server  E:Export  M:Import)", width), "tab"),
            _StyledLine(_pad(f"   Data Dir   : {self.store.data_dir}", width), "normal"),
            _StyledLine(
                _pad(
                    f"   SQLite DB  : {_format_bytes(int(ops.get('db_size_bytes') or 0))}  |  "
                    f"Assets: {ops.get('asset_count', 0)} file(s) ({_format_bytes(int(ops.get('asset_bytes') or 0))})"
                    f"  |  Features: {ops.get('features_count', 0)}  |  MCP Tools: {ops.get('mcp_tools_count', 0)}",
                    width,
                ),
                "normal",
            ),
            _StyledLine(
                _pad(
                    f"   Web Server : {'RUNNING ' + str(server.get('url') or '') + ' (PID ' + str(server.get('pid') or '') + ')' if server.get('running') else 'stopped'}",
                    width,
                ),
                "ok" if server.get("running") else "dim",
            ),
            _StyledLine("", "normal"),
            _StyledLine(_pad(" [Workspace Pulse Stats & Milestones]", width), "tab"),
            _StyledLine(
                _pad(
                    f"   Total: {stats.get('total_issues', 0)}  |  Ready: {stats.get('ready_count', 0)}  |  "
                    f"Blocked: {stats.get('blocked_count', 0)}  |  Archived: {stats.get('archived_count', 0)}",
                    width,
                ),
                "normal",
            ),
            _StyledLine(
                _pad(
                    f"   Checklists: {(stats.get('checklist_summary') or {}).get('completed', 0)}/"
                    f"{(stats.get('checklist_summary') or {}).get('total', 0)} "
                    f"({(stats.get('checklist_summary') or {}).get('completion_pct', 0)}%)"
                    f"  |  Avg Lead (h): {stats.get('avg_lead_time_hours')}  |  Avg Cycle (h): {stats.get('avg_cycle_time_hours')}",
                    width,
                ),
                "normal",
            ),
        ]
        if milestones:
            ms_str = ", ".join(f"{m['milestone']}({m.get('completed_issues', 0)}/{m.get('total', 0)})" for m in milestones[:6])
            lines.append(_StyledLine(_pad(f"   Milestones : {ms_str}", width), "normal"))
        tis = stats.get("time_in_status") or {}
        if tis.get("bottleneck_status"):
            b_st = tis["bottleneck_status"]
            b_m = (tis.get("by_status") or {}).get(b_st) or {}
            lines.append(
                _StyledLine(
                    _pad(f"   Bottleneck : {b_st} (avg={b_m.get('avg_hours')}h, p90={b_m.get('p90_hours')}h, n={b_m.get('samples')})", width),
                    "warn",
                )
            )
        wcp = stats.get("workspace_critical_path") or {}
        if wcp.get("length", 0) > 0:
            cp_chain = " -> ".join(f"#{n['number']}" for n in (wcp.get("nodes") or []))
            lines.append(_StyledLine(_pad(f"   Crit Path  : ({wcp['length']}) {cp_chain}", width), "accent"))

        lines.append(_StyledLine("", "normal"))
        lines.append(_StyledLine(_pad(f" [Labels ({len(labels)}) & Saved Views ({len(saved_views)})]  (l:Labels Mgr  v:Views Mgr)", width), "tab"))
        lbl_str = ", ".join(f"{lb['name']}({lb.get('issue_count', 0)})" for lb in labels[:8]) or "(none)"
        vw_str = ", ".join(f"{sv['name']}[{sv['view_mode']}]" for sv in saved_views[:6]) or "(none)"
        lines.append(_StyledLine(_pad(f"   Labels     : {lbl_str}", width), "normal"))
        lines.append(_StyledLine(_pad(f"   Saved Views: {vw_str}", width), "normal"))

        lines.append(_StyledLine("", "normal"))
        lines.append(_StyledLine(_pad(" [Git Traceability & Post-Commit Hook]  (G:Run git-sync)", width), "tab"))
        lines.append(
            _StyledLine(
                _pad(
                    f"   HEAD       : {git_head.get('short_sha') or '-'} on {git_head.get('git_branch') or '-'} "
                    f"(tag={git_head.get('release_tag') or '-'}, status={git_head.get('release_status') or '-'})",
                    width,
                ),
                "normal",
            )
        )
        lines.append(
            _StyledLine(
                _pad(
                    f"   Git Hooks  : post-commit={'INSTALLED' if git_hook.get('installed') else 'off'}  |  "
                    f"pre-commit={'INSTALLED' if git_hook.get('pre_commit_installed') else 'off'}",
                    width,
                ),
                "ok" if git_hook.get("installed") else "warn",
            )
        )
        lines.append(_StyledLine("", "normal"))
        lines.append(_StyledLine(_pad(" [Two-Mode Repo Onboarding]  (I:Install/Refresh  U:Remove fence)", width), "tab"))
        ob_files = onboard.get("files") or []
        if ob_files:
            for entry in ob_files:
                has_blk = bool(entry.get("has_fenced_block"))
                up_to_date = bool(entry.get("up_to_date"))
                if has_blk and up_to_date:
                    st_lbl = "INSTALLED (up to date)"
                    st_style = "ok"
                elif has_blk:
                    st_lbl = "INSTALLED (outdated)"
                    st_style = "warn"
                elif entry.get("exists"):
                    st_lbl = "present (no fence)"
                    st_style = "warn"
                else:
                    st_lbl = "missing"
                    st_style = "warn"
                lines.append(
                    _StyledLine(
                        _pad(f"   {entry.get('file', '?'):<34} : {st_lbl}", width),
                        st_style,
                    )
                )
        else:
            lines.append(_StyledLine(_pad("   (no onboarding status available)", width), "dim"))

        lines.append(_StyledLine("", "normal"))
        repo_iss = ops.get("repo_issue")
        doctor = ops.get("doctor") or {}
        ledger = ops.get("ledger") or {}
        md = ops.get("merge_driver") or {}
        gc_rep = ops.get("gc") or {}
        tpls = ops.get("templates") or []
        rem_st = ops.get("remote") or {}
        lines.append(_StyledLine(_pad(" [v2.0 Agentic Ops: Repo Log, Doctor, Ledger, GC, Templates, Remote, Upgrader]", width), "tab"))
        repo_desc = f"#{repo_iss['number']} ({repo_iss['summary']})" if isinstance(repo_iss, dict) else "not created yet (press R to ensure)"
        lines.append(_StyledLine(_pad(f"   Repo Log    : {repo_desc}  (R:Open/Ensure)", width), "ok" if repo_iss else "dim"))
        doc_sum = doctor.get("summary") or {}
        doc_health = str(doctor.get("health") or "unknown").upper()
        lines.append(
            _StyledLine(
                _pad(
                    f"   Doctor      : {doc_health} (ok={doc_sum.get('ok', 0)}, warn={doc_sum.get('warn', 0)}, err={doc_sum.get('error', 0)})  (d:Audit  D:Auto-Fix)",
                    width,
                ),
                "ok" if doc_health == "HEALTHY" else "warn",
            )
        )
        led_lbl = "in-sync" if ledger.get("in_sync") else ("missing" if not ledger.get("exists") else "stale")
        md_lbl = "installed" if md.get("installed") else "not installed"
        lines.append(
            _StyledLine(
                _pad(f"   Ledger/Merge: ledger={led_lbl} | merge-driver={md_lbl}  (y:Sync  Y:InstallDriver)", width),
                "ok" if (ledger.get("in_sync") and md.get("installed")) else "dim",
            )
        )
        lines.append(
            _StyledLine(
                _pad(
                    f"   Dedup & GC  : total={gc_rep.get('total_mb', 0.0)} MB | dup_assets={gc_rep.get('duplicate_asset_count', 0)} | "
                    f"orphans={len(gc_rep.get('orphan_disk_files') or [])}  (c:DryRun  C:RunGC)",
                    width,
                ),
                "normal",
            )
        )
        tpl_names = ", ".join(t["name"] for t in tpls[:5]) or "(none — press T -> seed)"
        lines.append(
            _StyledLine(
                _pad(f"   Templates   : {len(tpls)} ({tpl_names})  (T:Manage  P:Changelog  u:Upgrade)", width),
                "normal",
            )
        )
        lines.append(
            _StyledLine(
                _pad(
                    f"   Remote Sync : {rem_st.get('linked_count', 0)} linked issue(s)  |  "
                    f"Stale Claims: {len(ops.get('stale_claims') or [])}  |  "
                    f"Pending Reviews: {len(ops.get('pending_reviews') or [])}  (b:LinkRemote)",
                    width,
                ),
                "normal",
            )
        )
        sec_info = ops.get("secrets") or {}
        bak_info = ops.get("backups") or {}
        hk_info = ops.get("hooks") or {}
        lines.append(_StyledLine("", "normal"))
        lines.append(_StyledLine(_pad(" [v2.2 Hardening: Secrets Guard, Rolling Backups & Local Hooks]  (S:Scan  B:Backup  K:Restore  h:Hooks)", width), "tab"))
        sec_lbl = "CLEAN" if sec_info.get("clean", True) else f"{sec_info.get('findings_count', 0)} FINDING(S)"
        lines.append(
            _StyledLine(
                _pad(
                    f"   Secrets     : {sec_lbl}  |  Backups: {bak_info.get('count', 0)} snapshot(s)  |  "
                    f"Local Hooks: {hk_info.get('count', 0)} configured",
                    width,
                ),
                "ok" if sec_info.get("clean", True) else "warn",
            )
        )

        if recent_events:
            lines.append(_StyledLine("", "normal"))
            lines.append(_StyledLine(_pad(f" [Recent Workspace Events ({len(recent_events)})]", width), "tab"))
            for ev in recent_events:
                ets = format_timestamp_seconds(ev.get("created_at"))
                lines.append(_StyledLine(_pad(f"   [{ets}] {ev.get('event_type')}: {ev.get('summary')}", width), "dim"))

        max_scroll = max(0, len(lines) - body_h)
        self.ops_scroll = max(0, min(self.ops_scroll, max_scroll))
        return lines[self.ops_scroll : self.ops_scroll + body_h]

    def _render_search_body(self, width: int, body_h: int) -> list[_StyledLine]:
        data = self.uni_search_data or {}
        items = data.get("items") or []
        q_lbl = self.uni_search_query or "(all — press / to search DSL)"
        banner = (
            f" Query: {q_lbl}  |  Mode:{self.uni_search_mode}  Entity:{self.uni_search_entity or 'all'}  "
            f"Regex:{'ON' if self.uni_search_regex else 'off'}  Fuzzy:{'ON' if self.uni_search_fuzzy else 'off'}  "
            f"Results:{data.get('total', 0)} (issues={data.get('total_issues', 0)}, hits={data.get('total_hits', 0)})"
        )
        lines: list[_StyledLine] = [_StyledLine(_pad(banner, width), "accent")]

        facets = data.get("facets") or {}
        f_parts: list[str] = []
        for lbl, key in (("st", "by_status"), ("tp", "by_type"), ("pr", "by_priority"), ("ent", "by_entity")):
            bkt = facets.get(key) or {}
            if bkt:
                f_parts.append(f"{lbl}=" + ",".join(f"{k}:{v}" for k, v in list(bkt.items())[:4]))
        if f_parts:
            lines.append(_StyledLine(_pad(" Facets: " + " | ".join(f_parts), width), "dim"))

        if self.uni_search_explain and data.get("explain"):
            exp = data["explain"]
            lines.append(_StyledLine(_pad(f" Explain: fts={exp.get('fts_expression') or 'none'}", width), "dim"))

        dym = data.get("did_you_mean") or []
        if dym:
            lines.append(
                _StyledLine(
                    _pad(f" Did you mean: '{dym[0]['query']}' ? (press 'a' to apply suggestion)", width),
                    "warn",
                )
            )

        lines.append(_StyledLine("-" * width, "dim"))

        if not items:
            lines.append(_StyledLine(_pad(" No matches. Press / to enter a query, z for Fuzzy, or c to reset.", width), "dim"))
            return lines[:body_h]

        avail = max(1, body_h - len(lines))
        # Render each result as 2 lines (header + snippet) for crisp scannability
        per_item = 2
        max_visible = max(1, avail // per_item)
        start_idx = max(0, min(self.uni_search_idx - max_visible // 2, max(0, len(items) - max_visible)))
        for idx in range(start_idx, min(len(items), start_idx + max_visible)):
            item = items[idx]
            is_sel = idx == self.uni_search_idx
            ptr = ">" if is_sel else " "
            item_is_hit = "issue_number" in item and "entity_type" in item
            if item_is_hit:
                ref = f"#{item['issue_number']}"
                if item.get("entity_display_id") and item["entity_display_id"] != ref:
                    ref += f" {item['entity_display_id']}"
                row1 = (
                    f"{ptr} [{item['entity_type'].upper():<12}] {ref:<12} "
                    f"({item['issue_status']}|{item['issue_priority']}|sc:{item['score']}) {item['issue_summary']}"
                )
                row2 = f"    {item['field']}: {item.get('snippet_marked') or item.get('snippet') or ''}"
                st_style = "selected" if is_sel else _status_style(item.get("issue_status", ""))
            else:
                mf = ",".join(item.get("matched_fields") or [])
                disp_id = item.get("display_id") or f"#{item.get('number', '?')}"
                row1 = (
                    f"{ptr} {disp_id:<5} [{item.get('status', ''):<11}|{item.get('priority', ''):<8}|{item.get('issue_type', ''):<7}] "
                    f"sc:{item.get('score', 0):<5} {item.get('summary', '')}"
                )
                top_m = (item.get("matches") or [None])[0]
                if top_m:
                    ed = f" {top_m['entity_display_id']}" if top_m.get("entity_display_id") and top_m["entity_display_id"] != disp_id else ""
                    row2 = f"    -> {top_m['field']}{ed}: {top_m.get('snippet_marked') or top_m.get('snippet') or ''}"
                else:
                    row2 = f"    matched: {mf or 'filter'}"
                st_style = "selected" if is_sel else _status_style(item.get("status", ""))
            lines.append(_StyledLine(_pad(row1, width), st_style))
            lines.append(_StyledLine(_pad(row2, width), "selected" if is_sel else "dim"))
        return lines[:body_h]

    def render_styled_lines(self, width: int = 120, height: int = 36) -> list[_StyledLine]:
        """Render the complete screen buffer as `height` styled lines of width `width`."""
        w = max(40, int(width))
        h = max(12, int(height))
        header = self._render_header(w)
        footer = self._render_footer(w)
        body_h = max(1, h - len(header) - len(footer))

        if self.show_help:
            body = self._render_help_overlay(w, body_h)
        elif self.info_overlay_title is not None:
            hdr_line = _StyledLine(_pad(f" {self.info_overlay_title}  [j/k:Scroll  Esc/Enter/q:Close]", w), "accent")
            wrapped: list[_StyledLine] = []
            for raw_ln in self.info_overlay_lines:
                for wl in textwrap.wrap(raw_ln, width=max(20, w - 2)) or [""]:
                    wrapped.append(_StyledLine(_pad(f" {wl}", w), "normal"))
            avail_h = max(1, body_h - 2)
            max_sc = max(0, len(wrapped) - avail_h)
            self.info_overlay_scroll = max(0, min(self.info_overlay_scroll, max_sc))
            body = [hdr_line, _StyledLine("-" * w, "dim"), *wrapped[self.info_overlay_scroll : self.info_overlay_scroll + avail_h]]
        elif self.view == "resume":
            body = self._render_resume_body(w, body_h)
        elif self.view == "issues":
            body = self._render_issues_body(w, body_h)
        elif self.view == "board":
            body = self._render_board_body(w, body_h)
        elif self.view == "detail":
            body = self._render_detail_body(w, body_h)
        elif self.view == "comments":
            body = self._render_comments_body(w, body_h)
        elif self.view == "search":
            body = self._render_search_body(w, body_h)
        elif self.view == "inbox":
            body = self._render_inbox_body(w, body_h)
        else:
            body = self._render_ops_body(w, body_h)

        while len(body) < body_h:
            body.append(_StyledLine(" " * w, "normal"))
        return [*header, *body[:body_h], *footer]

    def _render_inbox_body(self, width: int, body_h: int) -> list[_StyledLine]:
        feed = self.inbox_data or {}
        counts = feed.get("counts") or {}
        items = feed.get("items") or []
        actor_lbl = f" @{feed['actor']}" if feed.get("actor") else " (all actors)"
        lines: list[_StyledLine] = [
            _StyledLine(
                _pad(
                    f" Needs My Attention Inbox{actor_lbl}  |  Total={feed.get('total_attention', 0)}  "
                    f"(Reviews={counts.get('pending_reviews', 0)}, FailedVerify={counts.get('failed_verifications', 0)}, "
                    f"StaleClaims={counts.get('stale_claims', 0)}, Mentions={counts.get('mentions', 0)}, "
                    f"Blocked={counts.get('blocked_issues', 0)})",
                    width,
                ),
                "accent",
            ),
            _StyledLine("-" * width, "dim"),
        ]
        if not items:
            lines.append(_StyledLine(_pad("  All clear — nothing currently needs attention.", width), "ok"))
            return lines[:body_h]
        avail_rows = max(1, (body_h - len(lines)) // 2)
        start = max(0, min(self.inbox_idx - avail_rows + 1, len(items) - avail_rows))
        for idx in range(start, min(len(items), start + avail_rows)):
            it = items[idx]
            is_sel = idx == self.inbox_idx
            prefix = ">" if is_sel else " "
            row1 = (
                f"{prefix} [{it['category']}] {it['display_id']} [{it['status']} | {it['priority']}] "
                f"{it['summary']}"
            )
            row2 = f"    -> {it.get('detail') or ''}"
            lines.append(_StyledLine(_pad(row1, width), "selected" if is_sel else _status_style(str(it.get("status") or ""))))
            lines.append(_StyledLine(_pad(row2, width), "selected" if is_sel else "dim"))
        return lines[:body_h]

    def render_lines(self, width: int = 120, height: int = 36) -> list[str]:
        """Return plain text lines representing the current TUI screen."""
        return [line.text for line in self.render_styled_lines(width=width, height=height)]

    def snapshot_payload(self, width: int = 120, height: int = 36) -> dict[str, Any]:
        """Return deterministic JSON-serializable snapshot of the current TUI view."""
        lines = self.render_lines(width=width, height=height)
        return {
            "ok": True,
            "mode": "snapshot",
            "view": self.view,
            "available_views": list(VALID_TUI_VIEWS),
            "width": max(40, int(width)),
            "height": max(12, int(height)),
            "selected_issue": self.selected_issue_number,
            "status_message": self.status_message,
            "counts": {
                "resume_items": len(self.resume_data.get("items") or []),
                "issues_total": self.issues_total,
                "comments_total": int(self.comments_data.get("total") or 0),
                "search_total": int(self.uni_search_data.get("total") or 0),
                "inbox_total": int(self.inbox_data.get("total_attention") or 0),
                "board_columns": {st: len(self.board_columns.get(st) or []) for st in BOARD_STATUS_ORDER},
            },
            "keybindings": [
                {"group": g, "keys": k, "description": d} for g, k, d in TUI_KEYBINDINGS
            ],
            "lines": lines,
            "text": "\n".join(lines),
        }


def render_tui_snapshot(
    store: IssueStore,
    *,
    view: str = DEFAULT_TUI_VIEW,
    issue_number: int | str | None = None,
    width: int = 120,
    height: int = 36,
    actor: str = "tui",
    repo_path: str | Path | None = None,
) -> dict[str, Any]:
    """Render a non-interactive TUI snapshot for CI, scripts, or agent inspection."""
    if isinstance(width, bool) or not isinstance(width, int) or width < 40 or width > 400:
        raise ValidationError("--width must be an integer between 40 and 400.")
    if isinstance(height, bool) or not isinstance(height, int) or height < 12 or height > 200:
        raise ValidationError("--height must be an integer between 12 and 200.")
    ctrl = TuiController(
        store,
        initial_view=view,
        issue_number=issue_number,
        actor=actor,
        repo_path=repo_path,
    )
    return ctrl.snapshot_payload(width=width, height=height)


def _decode_curses_key(ch: int, curses_mod: Any) -> str | None:
    if ch == -1:
        return None
    special = {
        curses_mod.KEY_UP: "UP",
        curses_mod.KEY_DOWN: "DOWN",
        curses_mod.KEY_LEFT: "LEFT",
        curses_mod.KEY_RIGHT: "RIGHT",
        curses_mod.KEY_PPAGE: "PPAGE",
        curses_mod.KEY_NPAGE: "NPAGE",
        curses_mod.KEY_BACKSPACE: "BACKSPACE",
        curses_mod.KEY_BTAB: "BTAB",
        curses_mod.KEY_ENTER: "ENTER",
    }
    if ch in special:
        return special[ch]
    if ch in (10, 13):
        return "ENTER"
    if ch == 27:
        return "ESC"
    if ch == 9:
        return "TAB"
    if ch in (8, 127):
        return "BACKSPACE"
    if 32 <= ch <= 126:
        return chr(ch)
    return None


def run_curses_tui(
    store: IssueStore,
    *,
    initial_view: str = DEFAULT_TUI_VIEW,
    issue_number: int | str | None = None,
    actor: str = "tui",
    repo_path: str | Path | None = None,
) -> int:
    """Launch the interactive stdlib curses TUI. Requires an interactive TTY."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ValidationError(
            "Interactive `itrack.py tui` requires a TTY terminal. "
            "Pass `--snapshot [--view resume|issues|board|detail|comments|ops] [--json]` for non-interactive rendering, "
            "or use headless CLI commands (`list`, `show`, `resume`, `board`, `context`) with `--json`.",
            code="non_interactive_tty",
        )
    try:
        import curses
    except ImportError as exc:  # pragma: no cover - platform without curses
        raise ValidationError(
            f"Python `curses` module is not available on this platform ({exc}). "
            "Use `--snapshot` or the Web UI (`itrack.py server start`) instead.",
            code="curses_unavailable",
        ) from exc

    ctrl = TuiController(
        store,
        initial_view=initial_view,
        issue_number=issue_number,
        actor=actor,
        repo_path=repo_path,
    )

    def _main(stdscr: Any) -> None:  # pragma: no cover - interactive terminal loop
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        stdscr.keypad(True)
        stdscr.timeout(250)

        attrs: dict[str, int] = {
            "normal": curses.A_NORMAL,
            "header": curses.A_REVERSE | curses.A_BOLD,
            "tab": curses.A_BOLD,
            "selected": curses.A_REVERSE,
            "dim": curses.A_DIM,
            "ok": curses.A_BOLD,
            "warn": curses.A_BOLD,
            "error": curses.A_BOLD,
            "accent": curses.A_BOLD,
        }
        if curses.has_colors():
            try:
                curses.start_color()
                curses.use_default_colors()
                curses.init_pair(1, curses.COLOR_BLACK, curses.COLOR_CYAN)     # header
                curses.init_pair(2, curses.COLOR_CYAN, -1)                     # accent / tab
                curses.init_pair(3, curses.COLOR_GREEN, -1)                    # ok
                curses.init_pair(4, curses.COLOR_YELLOW, -1)                   # warn
                curses.init_pair(5, curses.COLOR_RED, -1)                      # error
                curses.init_pair(6, curses.COLOR_BLACK, curses.COLOR_WHITE)    # selected
                attrs["header"] = curses.color_pair(1) | curses.A_BOLD
                attrs["tab"] = curses.color_pair(2) | curses.A_BOLD
                attrs["accent"] = curses.color_pair(2) | curses.A_BOLD
                attrs["ok"] = curses.color_pair(3) | curses.A_BOLD
                attrs["warn"] = curses.color_pair(4) | curses.A_BOLD
                attrs["error"] = curses.color_pair(5) | curses.A_BOLD
                attrs["selected"] = curses.color_pair(6) | curses.A_BOLD
            except curses.error:
                pass

        while not ctrl.should_quit:
            h, w = stdscr.getmaxyx()
            stdscr.erase()
            styled_lines = ctrl.render_styled_lines(width=max(40, w), height=max(12, h))
            for row_idx, sline in enumerate(styled_lines[:h]):
                attr = attrs.get(sline.style, curses.A_NORMAL)
                try:
                    text = sline.text[: max(0, w - 1)] if row_idx == h - 1 else sline.text[:w]
                    stdscr.addnstr(row_idx, 0, text, max(0, len(text)), attr)
                except curses.error:
                    pass
            stdscr.refresh()
            ch = stdscr.getch()
            if ch == curses.KEY_RESIZE:
                continue
            decoded = _decode_curses_key(ch, curses)
            if decoded is not None:
                ctrl.handle_key(decoded)

    curses.wrapper(_main)
    return 0
