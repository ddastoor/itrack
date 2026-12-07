"""Security-first local event hooks & desktop notifications for iTrack (#8).

Hooks are stored strictly in a gitignored machine-local file
(`itrack-issues/local-hooks.json`) so cloning an untrusted Git repository can
NEVER auto-execute arbitrary shell commands.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
from typing import Any
import uuid

from .models import VALID_HOOK_ACTIONS, ValidationError, utc_now_iso, validate_enum

LOCAL_HOOKS_FILENAME = "local-hooks.json"

RECOMMENDED_HOOK_EVENTS: tuple[str, ...] = (
    "*",
    "issue_created",
    "issue_updated",
    "issue_closed",
    "issue_blocked",
    "review_requested",
    "review_approved",
    "review_changes_requested",
    "verification_recorded",
    "verification_failed",
    "stale_claims_reaped",
    "comment_added",
)


def hooks_file_path(data_dir: Path) -> Path:
    return Path(data_dir) / LOCAL_HOOKS_FILENAME


def _load_hooks_raw(data_dir: Path) -> list[dict[str, Any]]:
    fp = hooks_file_path(data_dir)
    if not fp.is_file():
        return []
    try:
        data = json.loads(fp.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if isinstance(data, dict) and isinstance(data.get("hooks"), list):
        return [h for h in data["hooks"] if isinstance(h, dict)]
    if isinstance(data, list):
        return [h for h in data if isinstance(h, dict)]
    return []


def _save_hooks_raw(data_dir: Path, hooks: list[dict[str, Any]]) -> None:
    fp = hooks_file_path(data_dir)
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(json.dumps({"version": 1, "hooks": hooks}, indent=2) + "\n", encoding="utf-8")


def list_local_hooks(data_dir: Path) -> dict[str, Any]:
    hooks = _load_hooks_raw(data_dir)
    fp = str(hooks_file_path(data_dir))
    return {
        "ok": True,
        "file": fp,
        "hooks_file": fp,
        "gitignored": True,
        "total": len(hooks),
        "count": len(hooks),
        "items": hooks,
        "hooks": hooks,
        "recommended_events": list(RECOMMENDED_HOOK_EVENTS),
        "valid_actions": list(VALID_HOOK_ACTIONS),
    }


def add_local_hook(
    data_dir: Path,
    *,
    name: str,
    events: list[str] | str,
    action: str,
    target: str = "",
    enabled: bool = True,
) -> dict[str, Any]:
    clean_name = (name or "").strip()
    if not clean_name or len(clean_name) > 80:
        raise ValidationError("Hook name is required (1-80 chars).")
    clean_action = validate_enum(action, VALID_HOOK_ACTIONS, "action")
    if isinstance(events, str):
        ev_list = [e.strip() for e in events.split(",") if e.strip()]
    else:
        ev_list = [str(e).strip() for e in events if str(e).strip()]
    if not ev_list:
        raise ValidationError("Provide at least one event name (e.g. review_requested, verification_failed, or *).")
    clean_target = (target or "").strip()
    if clean_action in ("log_file", "command") and not clean_target:
        raise ValidationError(f"Hook action '{clean_action}' requires a non-empty target path or command.")
    if clean_action == "command":
        # Validate command tokenization cleanly (never uses shell=True)
        try:
            argv = shlex.split(clean_target)
        except ValueError as exc:
            raise ValidationError(f"Invalid command syntax: {exc}") from exc
        if not argv:
            raise ValidationError("Command hook target cannot be empty.")

    hooks = _load_hooks_raw(data_dir)
    if any(str(h.get("name", "")).lower() == clean_name.lower() for h in hooks):
        raise ValidationError(f"Local hook '{clean_name}' already exists.", code="duplicate_hook")

    entry = {
        "id": uuid.uuid4().hex[:10],
        "name": clean_name,
        "events": ev_list,
        "action": clean_action,
        "target": clean_target,
        "enabled": bool(enabled),
        "created_at": utc_now_iso(),
    }
    hooks.append(entry)
    _save_hooks_raw(data_dir, hooks)
    fp = str(hooks_file_path(data_dir))
    return {"ok": True, "hook": entry, "file": fp, "hooks_file": fp}


def remove_local_hook(data_dir: Path, ref: str) -> dict[str, Any]:
    clean_ref = (ref or "").strip()
    if not clean_ref:
        raise ValidationError("Provide a hook ID or name to remove.")
    hooks = _load_hooks_raw(data_dir)
    kept: list[dict[str, Any]] = []
    removed: dict[str, Any] | None = None
    for h in hooks:
        if removed is None and (str(h.get("id")) == clean_ref or str(h.get("name", "")).lower() == clean_ref.lower()):
            removed = h
        else:
            kept.append(h)
    if removed is None:
        raise ValidationError(f"Local hook '{clean_ref}' not found.", code="hook_not_found")
    _save_hooks_raw(data_dir, kept)
    return {"ok": True, "deleted": True, "hook": removed, "removed": removed}


def _run_single_hook(
    hook: dict[str, Any],
    *,
    event_type: str,
    issue_number: int | None,
    actor: str,
    summary: str,
    payload: dict[str, Any],
    dry_run: bool = False,
) -> dict[str, Any]:
    action = str(hook.get("action") or "")
    target = str(hook.get("target") or "")
    title = f"iTrack [{event_type}]" + (f" #{issue_number}" if issue_number is not None else "")
    body = summary or event_type

    if dry_run:
        return {"hook_id": hook.get("id"), "name": hook.get("name"), "action": action, "dry_run": True, "dispatched": True}

    if action == "log_file":
        try:
            out_path = Path(target).expanduser()
            out_path.parent.mkdir(parents=True, exist_ok=True)
            rec = {
                "timestamp": utc_now_iso(),
                "event_type": event_type,
                "issue_number": issue_number,
                "actor": actor,
                "summary": summary,
                "payload": payload,
            }
            with out_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            return {"hook_id": hook.get("id"), "name": hook.get("name"), "action": action, "dispatched": True, "path": str(out_path)}
        except OSError as exc:
            return {"hook_id": hook.get("id"), "name": hook.get("name"), "action": action, "dispatched": False, "error": str(exc)}

    if action == "desktop_notify":
        try:
            if sys.platform.startswith("linux") and shutil.which("notify-send"):
                proc = subprocess.run(
                    ["notify-send", "--", title, body],
                    check=False,
                    timeout=5,
                    capture_output=True,
                )
                return {
                    "hook_id": hook.get("id"),
                    "name": hook.get("name"),
                    "action": action,
                    "dispatched": proc.returncode == 0,
                    "exit_code": proc.returncode,
                    "backend": "notify-send",
                }
            if sys.platform == "darwin" and shutil.which("osascript"):
                script = f'display notification {json.dumps(body)} with title {json.dumps(title)}'
                proc = subprocess.run(["osascript", "-e", script], check=False, timeout=5, capture_output=True)
                return {
                    "hook_id": hook.get("id"),
                    "name": hook.get("name"),
                    "action": action,
                    "dispatched": proc.returncode == 0,
                    "exit_code": proc.returncode,
                    "backend": "osascript",
                }
            return {"hook_id": hook.get("id"), "name": hook.get("name"), "action": action, "dispatched": True, "backend": "noop"}
        except Exception as exc:
            return {"hook_id": hook.get("id"), "name": hook.get("name"), "action": action, "dispatched": False, "error": str(exc)}

    if action == "command":
        try:
            argv = shlex.split(target)
            if not argv:
                return {"hook_id": hook.get("id"), "name": hook.get("name"), "action": action, "dispatched": False, "error": "empty_command"}
            env = os.environ.copy()
            env["ITRACK_EVENT_TYPE"] = event_type
            iss_str = "" if issue_number is None else str(issue_number)
            env["ITRACK_EVENT_ISSUE"] = iss_str
            env["ITRACK_EVENT_ISSUE_NUMBER"] = iss_str
            env["ITRACK_EVENT_ACTOR"] = actor
            env["ITRACK_EVENT_SUMMARY"] = summary
            env["ITRACK_EVENT_JSON"] = json.dumps(payload, ensure_ascii=False)
            cmd_proc = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=10, check=False)
            return {
                "hook_id": hook.get("id"),
                "name": hook.get("name"),
                "action": action,
                "dispatched": cmd_proc.returncode == 0,
                "exit_code": cmd_proc.returncode,
            }
        except Exception as exc:
            return {"hook_id": hook.get("id"), "name": hook.get("name"), "action": action, "dispatched": False, "error": str(exc)}

    return {"hook_id": hook.get("id"), "name": hook.get("name"), "action": action, "dispatched": False, "error": "unknown_action"}


def dispatch_local_hooks(
    data_dir: Path,
    event_type: str,
    *,
    issue_number: int | None = None,
    actor: str = "anonymous",
    summary: str = "",
    payload: dict[str, Any] | None = None,
    dry_run: bool = False,
) -> list[dict[str, Any]]:
    """Fast-path dispatch of matching enabled local hooks (returns [] immediately if `local-hooks.json` absent)."""
    fp = hooks_file_path(data_dir)
    if not fp.is_file():
        return []
    hooks = _load_hooks_raw(data_dir)
    results: list[dict[str, Any]] = []
    eff_payload = payload or {}
    for h in hooks:
        if not h.get("enabled", True):
            continue
        ev_list = [str(e).strip() for e in (h.get("events") or [])]
        if "*" in ev_list or event_type in ev_list:
            results.append(
                _run_single_hook(
                    h,
                    event_type=event_type,
                    issue_number=issue_number,
                    actor=actor,
                    summary=summary,
                    payload=eff_payload,
                    dry_run=dry_run,
                )
            )
    return results


def test_local_hook(data_dir: Path, ref: str, *, dry_run: bool = False) -> dict[str, Any]:
    """Send a synthetic test event to a configured local hook by ID or name."""
    clean_ref = (ref or "").strip()
    hooks = _load_hooks_raw(data_dir)
    target = next(
        (h for h in hooks if str(h.get("id")) == clean_ref or str(h.get("name", "")).lower() == clean_ref.lower()),
        None,
    )
    if target is None:
        raise ValidationError(f"Local hook '{clean_ref}' not found.", code="hook_not_found")
    ev = (target.get("events") or ["test_event"])[0]
    ev_name = "review_requested" if ev == "*" else str(ev)
    res = _run_single_hook(
        target,
        event_type=ev_name,
        issue_number=1,
        actor="itrack-test",
        summary=f"Test event for hook '{target['name']}'",
        payload={"test": True},
        dry_run=dry_run,
    )
    return {
        "ok": bool(res.get("dispatched", True)),
        "hook": target,
        "result": {**res, "status": "ok" if res.get("dispatched", True) else "error"},
    }
