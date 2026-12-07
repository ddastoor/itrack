"""Pure-stdlib local Git commit & diff traceability and post-commit hook manager."""

from __future__ import annotations

import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from typing import TYPE_CHECKING, Any

from itrack_core.models import (
    ITrackError,
    ValidationError,
    normalize_timestamp_utc,
    parse_issue_number,
)

if TYPE_CHECKING:
    from itrack_core.storage import IssueStore

_ISSUE_REF_RE = re.compile(r"(?<![A-Za-z0-9_])(refs|fixes|closes)\s+#(\d+)(?!\d)", re.IGNORECASE)
_KIND_PRECEDENCE: dict[str, int] = {"refs": 1, "fixes": 2, "closes": 3}

HOOK_START_MARKER: str = "# >>> ITRACK GIT-SYNC HOOK START >>>"
HOOK_END_MARKER: str = "# <<< ITRACK GIT-SYNC HOOK END <<<"


def parse_issue_refs(text: str) -> list[tuple[int, str]]:
    """Extract unique `(issue_number, link_kind)` pairs from commit message text."""
    if not text or not isinstance(text, str):
        return []
    best_by_num: dict[int, str] = {}
    order: list[int] = []
    for match in _ISSUE_REF_RE.finditer(text):
        kind = match.group(1).lower()
        raw_num = match.group(2)
        try:
            num = parse_issue_number(raw_num)
        except ValidationError:
            continue
        if num not in best_by_num:
            best_by_num[num] = kind
            order.append(num)
        elif _KIND_PRECEDENCE.get(kind, 0) > _KIND_PRECEDENCE.get(best_by_num[num], 0):
            best_by_num[num] = kind
    return [(num, best_by_num[num]) for num in order]


def _run_git(args: list[str], cwd: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ValidationError("`git` executable was not found on PATH.", code="git_not_available") from exc
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise ValidationError(f"Git command failed ({' '.join(args)}): {err or 'unknown error'}", code="git_error")
    return proc.stdout


def _resolve_repo_paths(repo_path: str | Path | None = None) -> tuple[Path, Path]:
    base = Path(repo_path).expanduser().resolve() if repo_path else Path.cwd().resolve()
    if not base.exists() or not base.is_dir():
        raise ValidationError(f"Repository path does not exist or is not a directory: {base}", code="invalid_repo_path")
    top_out = _run_git(["rev-parse", "--show-toplevel"], base).strip()
    git_dir_out = _run_git(["rev-parse", "--git-dir"], base).strip()
    repo_root = Path(top_out).resolve()
    git_dir_raw = Path(git_dir_out)
    git_dir = git_dir_raw.resolve() if git_dir_raw.is_absolute() else (base / git_dir_raw).resolve()
    return repo_root, git_dir


def _current_branch(repo_root: Path) -> str:
    try:
        branch = _run_git(["rev-parse", "--abbrev-ref", "HEAD"], repo_root).strip()
        return "" if branch == "HEAD" else branch
    except ValidationError:
        return ""


def _resolve_commit_branch(repo_root: Path, sha: str, fallback_branch: str) -> str:
    try:
        out = _run_git(["branch", "--contains", sha, "--format=%(refname:short)"], repo_root)
        branches = [line.strip() for line in out.splitlines() if line.strip() and not line.strip().startswith("(")]
        if fallback_branch and fallback_branch in branches:
            return fallback_branch
        if branches:
            return branches[0]
    except ValidationError:
        pass
    return fallback_branch


def inspect_git_commit(sha_or_ref: str, *, repo_path: str | Path | None = None) -> dict[str, Any]:
    """Inspect a single git commit by SHA or ref, returning normalized metadata, files, and issue refs."""
    if not isinstance(sha_or_ref, str) or not sha_or_ref.strip():
        raise ValidationError("Commit SHA or ref must be a non-empty string.")
    ref = sha_or_ref.strip()
    if ref.startswith("-"):
        raise ValidationError(f"Invalid git ref '{sha_or_ref}'.")
    repo_root, _ = _resolve_repo_paths(repo_path)
    meta_out = _run_git(
        ["show", "--no-patch", "--format=%H%x1f%h%x1f%an <%ae>%x1f%aI%x1f%s%x1f%B", ref],
        repo_root,
    )
    parts = meta_out.split("\x1f", 5)
    if len(parts) < 6:
        raise ValidationError(f"Unexpected git show output for '{ref}'.", code="git_error")
    full_sha, short_sha, author, authored_iso, subject, body = (p.strip() for p in parts)
    files_out = _run_git(["diff-tree", "--no-commit-id", "--name-only", "-r", "--root", full_sha], repo_root)
    files = [line.strip() for line in files_out.splitlines() if line.strip()]
    head_branch = _current_branch(repo_root)
    branch = _resolve_commit_branch(repo_root, full_sha, head_branch)
    committed_at = normalize_timestamp_utc(authored_iso, "committed_at")
    refs = parse_issue_refs(f"{subject}\n{body}")
    return {
        "sha": full_sha,
        "short_sha": short_sha or full_sha[:7],
        "branch": branch,
        "author": author,
        "committed_at": committed_at,
        "subject": subject,
        "body": body,
        "files": files,
        "refs": [{"issue_number": num, "link_kind": kind} for num, kind in refs],
    }


def scan_git_commits(
    *,
    repo_path: str | Path | None = None,
    since: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Scan local git commit history for `Refs #N` / `Fixes #N` / `Closes #N` references."""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > 1000:
        raise ValidationError("limit must be an integer between 1 and 1000.")
    repo_root, _ = _resolve_repo_paths(repo_path)

    # Check whether repository has at least one commit
    head_check = subprocess.run(
        ["git", "rev-parse", "--verify", "HEAD"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if head_check.returncode != 0:
        return []

    args = [
        "log",
        f"-n{limit}",
        "--name-only",
        "--format=%x1e%H%x1f%h%x1f%an <%ae>%x1f%aI%x1f%s%x1f%B%x1d",
    ]
    if since is not None and since.strip():
        clean_since = since.strip()
        if clean_since.startswith("-"):
            raise ValidationError(f"Invalid --since value '{since}'.")
        # Support either a revision range (`v1.0..HEAD` or commit SHA) or a date string (`2026-01-01`)
        rev_test = subprocess.run(
            ["git", "rev-parse", "--verify", clean_since],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=False,
        )
        if ".." in clean_since:
            args.append(clean_since)
        elif rev_test.returncode == 0:
            args.append(f"{clean_since}..HEAD")
        else:
            args.append(f"--since={clean_since}")

    raw = _run_git(args, repo_root)
    head_branch = _current_branch(repo_root)
    commits: list[dict[str, Any]] = []
    for rec in raw.split("\x1e"):
        if not rec.strip():
            continue
        meta_part, _, files_part = rec.partition("\x1d")
        fields = meta_part.split("\x1f", 5)
        if len(fields) < 6:
            continue
        full_sha = fields[0].strip()
        short_sha = fields[1].strip() or full_sha[:7]
        author = fields[2].strip()
        authored_iso = fields[3].strip()
        subject = fields[4].strip()
        body = fields[5].strip()
        refs = parse_issue_refs(f"{subject}\n{body}")
        if not refs:
            continue
        files = [line.strip() for line in files_part.splitlines() if line.strip()]
        committed_at = normalize_timestamp_utc(authored_iso, "committed_at")
        commits.append(
            {
                "sha": full_sha,
                "short_sha": short_sha,
                "branch": head_branch,
                "author": author,
                "committed_at": committed_at,
                "subject": subject,
                "body": body,
                "files": files,
                "refs": [{"issue_number": num, "link_kind": kind} for num, kind in refs],
            }
        )
    return commits


def sync_repo_commits(
    store: IssueStore,
    *,
    repo_path: str | Path | None = None,
    since: str | None = None,
    limit: int = 100,
    actor: str | None = None,
) -> dict[str, Any]:
    """Scan local git commits for issue references and persist new commit links into `store`."""
    repo_root, _ = _resolve_repo_paths(repo_path)
    commits = scan_git_commits(repo_path=repo_root, since=since, limit=limit)
    res = store.sync_git_commits(commits, actor=actor)
    res["repo_root"] = str(repo_root)
    res["scanned_matching_commits"] = len(commits)
    return res


def _extract_fenced_block(text: str) -> tuple[bool, str]:
    pattern = re.compile(
        rf"\n?{re.escape(HOOK_START_MARKER)}.*?{re.escape(HOOK_END_MARKER)}\n?",
        re.DOTALL,
    )
    found = bool(pattern.search(text))
    cleaned = pattern.sub("\n", text)
    return found, cleaned


def _hook_path_for_repo(repo_path: str | Path | None = None) -> tuple[Path, Path]:
    repo_root, git_dir = _resolve_repo_paths(repo_path)
    return repo_root, git_dir / "hooks" / "post-commit"


def get_git_hook_status(*, repo_path: str | Path | None = None) -> dict[str, Any]:
    """Inspect whether the fenced iTrack post-commit hook is installed in the target git repo."""
    repo_root, hook_path = _hook_path_for_repo(repo_path)
    if not hook_path.exists():
        return {
            "installed": False,
            "hook_path": str(hook_path),
            "repo_root": str(repo_root),
            "has_other_hooks": False,
        }
    content = hook_path.read_text(encoding="utf-8", errors="replace")
    installed, remainder = _extract_fenced_block(content)
    rem_lines = [ln.strip() for ln in remainder.splitlines() if ln.strip() and not ln.strip().startswith("#!")]
    return {
        "installed": installed,
        "hook_path": str(hook_path),
        "repo_root": str(repo_root),
        "has_other_hooks": bool(rem_lines),
    }


def _resolve_default_itrack_script() -> Path:
    """Resolve `itrack.py` beside either raw `itrack_core/` or a compiled `itrack_core-*.egg`."""
    cur = Path(__file__).resolve().parent.parent
    while not cur.is_dir() and cur.parent != cur:
        cur = cur.parent
    return cur / "itrack.py"


def install_git_hook(
    *,
    repo_path: str | Path | None = None,
    itrack_script: str | Path | None = None,
    data_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Install or update a non-destructive fenced post-commit hook calling `itrack.py git-sync`."""
    repo_root, hook_path = _hook_path_for_repo(repo_path)
    hook_path.parent.mkdir(parents=True, exist_ok=True)
    if itrack_script is not None:
        script_path = Path(itrack_script).expanduser().resolve()
    else:
        script_path = _resolve_default_itrack_script()
    py_exe = sys.executable or "python3"
    cmd_parts = [
        shlex.quote(py_exe),
        "-B",
        shlex.quote(str(script_path)),
        "git-sync",
        "--repo",
        shlex.quote(str(repo_root)),
        "--actor",
        "git-hook",
    ]
    if data_dir is not None:
        cmd_parts.extend(["--data-dir", shlex.quote(str(Path(data_dir).expanduser().resolve()))])
    cmd_parts.extend(["--limit", "20", "--json", ">/dev/null", "2>&1", "||", "true"])

    fenced_block = "\n".join(
        [
            HOOK_START_MARKER,
            f"{' '.join(cmd_parts)}",
            HOOK_END_MARKER,
            "",
        ]
    )

    if hook_path.exists():
        existing = hook_path.read_text(encoding="utf-8", errors="replace")
        _, stripped = _extract_fenced_block(existing)
        base_text = stripped.rstrip("\n")
        if not base_text.strip():
            new_content = "#!/bin/sh\n" + fenced_block
        else:
            new_content = base_text + "\n" + fenced_block
    else:
        new_content = "#!/bin/sh\n" + fenced_block

    hook_path.write_text(new_content, encoding="utf-8")
    try:
        os.chmod(hook_path, 0o755)
    except OSError as exc:
        raise ITrackError(f"Failed to set executable permissions on hook {hook_path}: {exc}") from exc

    status = get_git_hook_status(repo_path=repo_root)
    return {**status, "action": "installed"}


def remove_git_hook(*, repo_path: str | Path | None = None) -> dict[str, Any]:
    """Remove only the fenced iTrack block from `.git/hooks/post-commit`, preserving user hooks."""
    repo_root, hook_path = _hook_path_for_repo(repo_path)
    if not hook_path.exists():
        return {
            "installed": False,
            "removed": False,
            "hook_path": str(hook_path),
            "repo_root": str(repo_root),
            "has_other_hooks": False,
        }
    content = hook_path.read_text(encoding="utf-8", errors="replace")
    had_block, remainder = _extract_fenced_block(content)
    rem_non_shebang = [ln.strip() for ln in remainder.splitlines() if ln.strip() and not ln.strip().startswith("#!")]
    if had_block:
        if not rem_non_shebang:
            hook_path.unlink(missing_ok=True)
        else:
            hook_path.write_text(remainder.rstrip() + "\n", encoding="utf-8")
    return {
        "installed": False,
        "removed": had_block,
        "hook_path": str(hook_path),
        "repo_root": str(repo_root),
        "has_other_hooks": bool(rem_non_shebang),
    }
