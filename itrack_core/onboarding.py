"""Two-mode (Bootstrap vs. Continuation) host-repository onboarding and instruction manager."""

from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
from typing import Any

from itrack_core.models import (
    ConflictError,
    DEFAULT_ONBOARD_FILES,
    SYNC_POINT_MARKER,
    ValidationError,
    VERSION,
)
from itrack_core.storage import (
    DEFAULT_REPO_ROOT,
    PROVENANCE_MARKER_FILENAME,
    resolve_data_dir,
)

ONBOARD_BEGIN_MARKER: str = "<!-- BEGIN ITRACK CONTINUATION INSTRUCTIONS -->"
ONBOARD_END_MARKER: str = "<!-- END ITRACK CONTINUATION INSTRUCTIONS -->"
_FENCED_BLOCK_RE = re.compile(
    r"^[ \t]*"
    + re.escape(ONBOARD_BEGIN_MARKER)
    + r"[ \t]*\n?.*?^[ \t]*"
    + re.escape(ONBOARD_END_MARKER)
    + r"[ \t]*\n?",
    flags=re.DOTALL | re.MULTILINE,
)


def _normalize_target_files(files: list[str] | tuple[str, ...] | str | None) -> list[str]:
    if files is None:
        return list(DEFAULT_ONBOARD_FILES)
    raw_items: list[str] = []
    if isinstance(files, str):
        raw_items = [p.strip() for p in files.split(",") if p.strip()]
    else:
        for item in files:
            if not isinstance(item, str):
                raise ValidationError("Onboarding file paths must be strings.")
            raw_items.extend(p.strip() for p in item.split(",") if p.strip())
    if not raw_items:
        raise ValidationError("At least one onboarding instruction file must be specified.")
    cleaned: list[str] = []
    seen: set[str] = set()
    for rel in raw_items:
        if "\n" in rel or "\r" in rel:
            raise ValidationError(f"Invalid onboarding file path '{rel}': newlines are not allowed.")
        p = Path(rel)
        if p.is_absolute() or ".." in p.parts:
            raise ValidationError(
                f"Invalid onboarding file path '{rel}': must be a relative path inside the repository."
            )
        norm = p.as_posix()
        if norm in ("", "."):
            raise ValidationError(f"Invalid onboarding file path '{rel}'.")
        if norm not in seen:
            seen.add(norm)
            cleaned.append(norm)
    return cleaned


def _resolve_repo_root(repo_path: str | Path | None = None) -> Path:
    base = Path(repo_path).expanduser().resolve() if repo_path else Path.cwd().resolve()
    if not base.exists() or not base.is_dir():
        raise ValidationError(f"Repository path '{base}' does not exist or is not a directory.")
    return base


def _is_git_repo(repo_root: Path) -> bool:
    if (repo_root / ".git").exists():
        return True
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--is-inside-work-tree"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return proc.returncode == 0 and proc.stdout.strip().lower() == "true"
    except Exception:
        return False


def _git_has_tracked_files(repo_root: Path, rel_path: str) -> bool:
    if not _is_git_repo(repo_root):
        return False
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), "ls-files", "--", rel_path],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return proc.returncode == 0 and bool(proc.stdout.strip())
    except Exception:
        return False


def _detect_itrack_script(repo_root: Path) -> tuple[Path, str, bool]:
    candidates = [
        repo_root / "itrack" / "itrack.py",
        repo_root / "itrack.py",
        DEFAULT_REPO_ROOT / "itrack.py",
    ]
    for cand in candidates:
        if cand.is_file():
            try:
                rel = cand.resolve().relative_to(repo_root.resolve()).as_posix()
                return cand.resolve(), rel, True
            except ValueError:
                continue
    default_rel = "itrack/itrack.py"
    return (repo_root / default_rel), default_rel, False


def _rel_display(path: Path, repo_root: Path) -> str:
    try:
        return path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        return os.path.relpath(str(path.resolve()), str(repo_root.resolve())).replace("\\", "/")


def render_continuation_instructions(
    itrack_rel_path: str = "itrack/itrack.py",
    data_dir_rel_path: str = "itrack-issues",
) -> str:
    """Render the canonical fenced Continuation Mode instructions for host repositories."""
    script_ref = itrack_rel_path.strip() or "itrack/itrack.py"
    data_ref = data_dir_rel_path.strip().rstrip("/") or "itrack-issues"
    itrack_dir_ref = str(Path(script_ref).parent.as_posix())
    checked_in_paths = (
        f"`{itrack_dir_ref}/` and `{data_ref}/`"
        if itrack_dir_ref not in ("", ".")
        else f"`{script_ref}` and `{data_ref}/`"
    )
    lines = [
        ONBOARD_BEGIN_MARKER,
        f"## iTrack Issue Tracker — Continuation Mode (v{VERSION})",
        "",
        f"This repository already has **iTrack** (upstream: `https://github.com/ddastoor/itrack`) checked in at `{script_ref}` with its checked-in issue database and assets in `{data_ref}/`. You are in **Continuation Mode** (do **NOT** re-download iTrack from `ddastoor/itrack`, and **NEVER** modify, edit, or patch any file inside `{itrack_dir_ref if itrack_dir_ref not in ('', '.') else 'itrack'}/` — **even if you encounter a bug or missing feature in iTrack itself**; ONLY use iTrack via CLI/MCP. If you think of a valuable improvement or fix for iTrack itself, you may open a Pull Request against `https://github.com/ddastoor/itrack` with detailed plain-English instructions, reasoning, and rationale).",
        "",
        "### Mandatory First Steps in Every New Session or Fresh Machine",
        f"1. **Self-learn from zero arguments first:** Run `python3 {script_ref}` with **no arguments**, then follow the discovery ladder (`python3 {script_ref} --help` -> `python3 {script_ref} --self-learn`, or `python3 {script_ref} --self-learn --compact` for a fast ~5 KB core contract on truncated/constrained shells; `--self-learn --full` for exhaustive docs) before operating iTrack.",
        f"2. **Scan for active work & `{SYNC_POINT_MARKER}` resume instructions:** Right after self-learning, run `python3 {script_ref} resume --json` to inspect all active/interrupted issues and their latest `{SYNC_POINT_MARKER}` resume comments, present a concise briefing (`#N`, `Status`, `C-<ID>`, timestamp, Git SHA, next step), and confirm with the user before resuming implementation (unless they already asked you to resume).",
        "3. **Ubiquitous, fungible & universal tracking — zero sidecar files, preserve user prompt attachments & wait for go-ahead:** iTrack is the ubiquitous, fungible, universal single source of truth across all agents, vendors, and environments. NEVER create sidecar `TODO.md`, `POTENTIAL.md`/`POTENTIALS.md`, `HANDOFF.md`, `SYNCPOINT.md`, `syncpoint-*.md`, or temporary agent planning/handoff files — whenever a user asks for a sync point, a server/session crashes, or you capture in-flight state, record it directly inside the relevant iTrack work ticket(s) and/or the singleton `repo` ticket (`[SYNC-POINT]`) so everything gets checked into Git and any new agent in any new environment can pick up seamlessly. Triage new/updated requests into iTrack first — whenever the user includes attachments (screenshots, mockups, logs, specs, or files) with a change request or follow-up prompt, attach/embed them onto the new or matching existing issue (`--attach` / `--image` / `attachment add`) for 100% traceability — report added/updated `#N` issues on screen (always including `Status` and second-precision timestamps), and PAUSE for explicit user go-ahead before coding (even when a prompt uses imperative phrasing like 'build out X' or 'implement Y').",
        f"4. **Keep iTrack checked into Git on every change:** Both {checked_in_paths} (`itrack.db`, `.itrack-marker.json`, `assets/`) are versioned parts of this repository. Whenever issues, comments, checklists, attachments, or statuses are added, updated, or deleted, stage and commit the updated `{data_ref}/` files (ephemeral `server.*` & SQLite `-wal`/`-shm` files remain ignored via `{data_ref}/.gitignore`).",
        f"5. **Save chronological `{SYNC_POINT_MARKER}` handoffs, post-release links, live `repo` state & caveats:** After every release (GitHub, GitLab, Bitbucket, Codeberg/Gitea/Forgejo, or any release host), post a chronological release comment on each shipped issue with exact release version/tag, direct release URL, and full commit SHA (`python3 {script_ref} comment sync <N> --auto-git --diff-stat --tag release --release-tag vX.Y.Z --release-status released --body \"...\" --json`), and use the ever-open singleton `repo` Captain's Log (`python3 {script_ref} repo --ensure --json`) at your discretion to track live repo-wide state, current focus, updated milestones, releases, and architectural decisions. Before stopping for the day, restarting, or finishing work, post a **new chronological `{SYNC_POINT_MARKER}` comment** covering completed work, modified files & Git SHA/branch, verification status (`verify record`/`verify run`), exact next step, blockers, AND any **caveats, known limitations, trade-offs, or forward-looking notes** (`--tag caveat` / `--tag decision`, never leave durable caveats chat-only) — and commit `{data_ref}/`.",
        f"6. **v2.x Agentic Superpowers, Unified Search, Production Hardening & Three Full-Parity Modes (CLI / TUI / Web UI):** Use unified search (`python3 {script_ref} search \"<DSL>\" --compact --max-tokens 1200 --json`, e.g. `scope:src/auth/* tag:decision OR tag:caveat`, `--mode hits`, `--regex`, `--fuzzy`, MCP `itrack_search`) before filing duplicates or refactoring unfamiliar modules; check `inbox --json` for pending reviews, failed verifications, stale claims, `@mentions` & blocked issues; use `context <N> --compact --max-tokens 1500 --json` for token-budgeted pickup, `similar \"...\"` / `create --check-duplicates` to prevent duplicates, `claim --ttl 30m` + `heartbeat` + `--scope`/`scope` for multi-agent coordination, `verify record|run` + `review request|approve` + close gates for proof-of-work, `--redact-secrets` / `secrets scan` for credential leak protection, `--expected-updated-at` for optimistic concurrency, `backup create|list|restore` for rolling online snapshots in gitignored `.backups/`, `hook list|add|test` for machine-local notifications in gitignored `local-hooks.json`, `stats` / `milestone list` for Critical Path & Time-in-Status bottlenecks, `template seed` for blueprints, and `doctor --fix` / `git-hook install` (post-commit + pre-commit WAL/ledger guard) / `ledger sync` / `merge-driver install` / `gc` / `changelog` / `upgrade` for repo ops. Agents operate via headless CLI (`python3 {script_ref} ... --json`) or `mcp` (NEVER launch interactive `tui` without `--snapshot`; use `python3 {script_ref} tui --snapshot --view resume --json` to inspect TUI state). Humans can launch the zero-dep curses Terminal TUI (`python3 {script_ref} tui` across 8 views including `7:Search` & `8:Inbox`) over SSH/tmux without starting a server, or start the Browser Web UI (`python3 {script_ref} server start --json` with `#/inbox`, `#/search`, inline quick-edit table & live `Ctrl/Cmd+K` search).",
        ONBOARD_END_MARKER,
    ]
    return "\n".join(lines) + "\n"


def inspect_repo_onboarding(
    repo_path: str | Path | None = None,
    data_dir: str | Path | None = None,
    files: list[str] | tuple[str, ...] | str | None = None,
) -> dict[str, Any]:
    """Inspect Bootstrap vs. Continuation Mode readiness for a host repository."""
    repo_root = _resolve_repo_root(repo_path)
    target_files = _normalize_target_files(files)
    resolved_data = resolve_data_dir(data_dir, base_dir=repo_root)
    data_rel = _rel_display(resolved_data, repo_root)
    script_abs, script_rel, script_present = _detect_itrack_script(repo_root)

    is_source_repo = (repo_root / "itrack_core" / "__init__.py").is_file()
    data_initialized = (resolved_data / PROVENANCE_MARKER_FILENAME).is_file() and (resolved_data / "itrack.db").is_file()
    data_gitignore_present = (resolved_data / ".gitignore").is_file()
    expected_block = render_continuation_instructions(script_rel, data_rel)

    file_statuses: list[dict[str, Any]] = []
    any_installed = False
    all_up_to_date = True
    for rel in target_files:
        fp = repo_root / rel
        exists = fp.is_file()
        content = fp.read_text(encoding="utf-8", errors="replace") if exists else ""
        match = _FENCED_BLOCK_RE.search(content) if exists else None
        has_block = match is not None
        up_to_date = bool(match is not None and match.group(0).strip() == expected_block.strip())
        if has_block:
            any_installed = True
        if not up_to_date:
            all_up_to_date = False
        file_statuses.append(
            {
                "file": rel,
                "path": str(fp),
                "exists": exists,
                "has_fenced_block": has_block,
                "up_to_date": up_to_date,
            }
        )

    git_repo = _is_git_repo(repo_root)
    itrack_dir_rel = str(Path(script_rel).parent.as_posix())
    itrack_track_target = itrack_dir_rel if itrack_dir_rel not in ("", ".") else script_rel
    itrack_tracked = _git_has_tracked_files(repo_root, itrack_track_target) if git_repo else False
    data_tracked = _git_has_tracked_files(repo_root, data_rel) if git_repo else False

    if script_present and data_initialized and any_installed:
        mode = "continuation"
    elif script_present or data_initialized or any_installed:
        mode = "bootstrap_in_progress"
    else:
        mode = "bootstrap"

    return {
        "ok": True,
        "mode": mode,
        "repo_root": str(repo_root),
        "is_itrack_source_repo": is_source_repo,
        "itrack_script_path": str(script_abs),
        "itrack_rel_path": script_rel,
        "itrack_present": script_present,
        "data_dir": str(resolved_data),
        "data_dir_rel_path": data_rel,
        "data_dir_initialized": data_initialized,
        "data_dir_gitignore_present": data_gitignore_present,
        "git_repo": git_repo,
        "git_tracked": {
            "itrack": itrack_tracked,
            "data_dir": data_tracked,
        },
        "installed": any_installed,
        "all_up_to_date": all_up_to_date and bool(file_statuses),
        "files": file_statuses,
        "snippet": expected_block,
    }


def install_repo_onboarding(
    repo_path: str | Path | None = None,
    data_dir: str | Path | None = None,
    files: list[str] | tuple[str, ...] | str | None = None,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Idempotently install or refresh the fenced Continuation Mode instructions in host repo files."""
    status = inspect_repo_onboarding(repo_path=repo_path, data_dir=data_dir, files=files)
    if status["is_itrack_source_repo"] and not force:
        raise ConflictError(
            "Refusing to modify instruction files inside the upstream iTrack source repository itself "
            "(pass --force only if you intentionally want to write the Continuation Mode block here).",
            code="itrack_source_repo",
        )

    repo_root = Path(status["repo_root"])
    block = status["snippet"]
    updated_files: list[dict[str, Any]] = []

    for f_info in status["files"]:
        fp = Path(f_info["path"])
        fp.parent.mkdir(parents=True, exist_ok=True)
        if fp.is_file():
            try:
                existing = fp.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                raise ValidationError(
                    f"Failed to read UTF-8 onboarding file '{f_info['file']}': {exc}"
                ) from exc
            if _FENCED_BLOCK_RE.search(existing):
                new_text = _FENCED_BLOCK_RE.sub(lambda _m: block, existing, count=1)
                action = "unchanged" if new_text == existing else "updated"
            elif not existing.strip() and fp.suffix.lower() == ".mdc":
                heading = (
                    "---\n"
                    "description: iTrack issue tracker Continuation Mode rules (always active)\n"
                    "alwaysApply: true\n"
                    "---\n\n"
                )
                new_text = heading + block
                action = "updated"
            else:
                sep = "" if not existing.strip() else ("\n" if existing.endswith("\n\n") else "\n\n")
                new_text = existing + sep + block
                action = "appended"
        else:
            if fp.suffix.lower() == ".mdc":
                heading = (
                    "---\n"
                    "description: iTrack issue tracker Continuation Mode rules (always active)\n"
                    "alwaysApply: true\n"
                    "---\n\n"
                )
            else:
                heading = f"# {fp.name} — Repository Agent Instructions\n\n"
            new_text = heading + block
            action = "created"

        if action != "unchanged":
            fp.write_text(new_text, encoding="utf-8")
        updated_files.append({"file": f_info["file"], "path": str(fp), "action": action})

    final_status = inspect_repo_onboarding(
        repo_path=repo_root,
        data_dir=data_dir,
        files=[f["file"] for f in status["files"]],
    )
    final_status["actions"] = updated_files
    return final_status


def remove_repo_onboarding(
    repo_path: str | Path | None = None,
    data_dir: str | Path | None = None,
    files: list[str] | tuple[str, ...] | str | None = None,
) -> dict[str, Any]:
    """Non-destructively remove only the fenced Continuation Mode block from host repo instruction files."""
    status = inspect_repo_onboarding(repo_path=repo_path, data_dir=data_dir, files=files)
    repo_root = Path(status["repo_root"])
    actions: list[dict[str, Any]] = []

    for f_info in status["files"]:
        fp = Path(f_info["path"])
        if not fp.is_file():
            actions.append({"file": f_info["file"], "path": str(fp), "action": "absent"})
            continue
        try:
            existing = fp.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise ValidationError(
                f"Failed to read UTF-8 onboarding file '{f_info['file']}': {exc}"
            ) from exc
        if not _FENCED_BLOCK_RE.search(existing):
            actions.append({"file": f_info["file"], "path": str(fp), "action": "not_present"})
            continue
        cleaned = _FENCED_BLOCK_RE.sub("", existing)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
        if cleaned:
            fp.write_text(cleaned + "\n", encoding="utf-8")
            actions.append({"file": f_info["file"], "path": str(fp), "action": "removed"})
        else:
            fp.write_text("", encoding="utf-8")
            actions.append({"file": f_info["file"], "path": str(fp), "action": "removed"})

    final_status = inspect_repo_onboarding(
        repo_path=repo_root,
        data_dir=data_dir,
        files=[f["file"] for f in status["files"]],
    )
    final_status["actions"] = actions
    return final_status
