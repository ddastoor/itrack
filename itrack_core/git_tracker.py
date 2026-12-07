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


def _hook_path_for_repo(repo_path: str | Path | None = None, hook_name: str = "post-commit") -> tuple[Path, Path]:
    repo_root, git_dir = _resolve_repo_paths(repo_path)
    return repo_root, git_dir / "hooks" / hook_name


def get_git_hook_status(*, repo_path: str | Path | None = None) -> dict[str, Any]:
    """Inspect whether fenced iTrack post-commit and pre-commit hooks are installed in the target git repo."""
    repo_root, hook_path = _hook_path_for_repo(repo_path, "post-commit")
    _, pre_path = _hook_path_for_repo(repo_path, "pre-commit")

    def _inspect_one(hp: Path) -> tuple[bool, bool]:
        if not hp.exists():
            return False, False
        content = hp.read_text(encoding="utf-8", errors="replace")
        inst, rem = _extract_fenced_block(content)
        rem_lines = [ln.strip() for ln in rem.splitlines() if ln.strip() and not ln.strip().startswith("#!")]
        return inst, bool(rem_lines)

    installed, has_other = _inspect_one(hook_path)
    pre_installed, pre_has_other = _inspect_one(pre_path)
    return {
        "installed": installed,
        "hook_path": str(hook_path),
        "pre_commit_installed": pre_installed,
        "pre_commit_hook_path": str(pre_path),
        "pre_commit_has_other_hooks": pre_has_other,
        "repo_root": str(repo_root),
        "has_other_hooks": has_other,
    }


def _resolve_default_itrack_script() -> Path:
    """Resolve `itrack.py` beside either raw `itrack_core/` or a compiled `itrack_core-*.egg`."""
    cur = Path(__file__).resolve().parent.parent
    while not cur.is_dir() and cur.parent != cur:
        cur = cur.parent
    return cur / "itrack.py"


def _write_fenced_hook(hook_path: Path, body_lines: list[str]) -> None:
    fenced_block = "\n".join([HOOK_START_MARKER, *body_lines, HOOK_END_MARKER, ""])
    if hook_path.exists():
        existing = hook_path.read_text(encoding="utf-8", errors="replace")
        _, stripped = _extract_fenced_block(existing)
        base_text = stripped.rstrip("\n")
        new_content = ("#!/bin/sh\n" + fenced_block) if not base_text.strip() else (base_text + "\n" + fenced_block)
    else:
        new_content = "#!/bin/sh\n" + fenced_block
    hook_path.write_text(new_content, encoding="utf-8")
    try:
        os.chmod(hook_path, 0o755)
    except OSError as exc:
        raise ITrackError(f"Failed to set executable permissions on hook {hook_path}: {exc}") from exc


def install_git_hook(
    *,
    repo_path: str | Path | None = None,
    itrack_script: str | Path | None = None,
    data_dir: str | Path | None = None,
    include_pre_commit: bool = True,
) -> dict[str, Any]:
    """Install or update non-destructive fenced post-commit (`git-sync`) and pre-commit (WAL+ledger+safety) hooks."""
    repo_root, hook_path = _hook_path_for_repo(repo_path, "post-commit")
    _, pre_path = _hook_path_for_repo(repo_path, "pre-commit")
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
    _write_fenced_hook(hook_path, [" ".join(cmd_parts)])

    if include_pre_commit:
        pre_cmd_parts = [
            shlex.quote(py_exe),
            "-B",
            shlex.quote(str(script_path)),
            "pre-commit-check",
            "--repo",
            shlex.quote(str(repo_root)),
            "--stage-ledger",
        ]
        if data_dir is not None:
            resolved_dd = Path(data_dir).expanduser().resolve()
            pre_cmd_parts.extend(["--data-dir", shlex.quote(str(resolved_dd))])
            try:
                rel_dd = resolved_dd.relative_to(repo_root.resolve()).as_posix().rstrip("/")
            except ValueError:
                rel_dd = resolved_dd.name
        else:
            rel_dd = "itrack-issues"
        match_prefix = f"{rel_dd}/"
        pre_lines = [
            f"if git diff --cached --name-only 2>/dev/null | grep -Fq {shlex.quote(match_prefix)}; then",
            f"  {' '.join(pre_cmd_parts)}",
            "fi",
        ]
        _write_fenced_hook(pre_path, pre_lines)

    status = get_git_hook_status(repo_path=repo_root)
    return {**status, "action": "installed"}


def remove_git_hook(*, repo_path: str | Path | None = None) -> dict[str, Any]:
    """Remove only the fenced iTrack blocks from `.git/hooks/post-commit` and `.git/hooks/pre-commit`."""
    repo_root, hook_path = _hook_path_for_repo(repo_path, "post-commit")
    _, pre_path = _hook_path_for_repo(repo_path, "pre-commit")

    def _remove_one(hp: Path) -> tuple[bool, bool]:
        if not hp.exists():
            return False, False
        content = hp.read_text(encoding="utf-8", errors="replace")
        had_block, remainder = _extract_fenced_block(content)
        rem_non_shebang = [ln.strip() for ln in remainder.splitlines() if ln.strip() and not ln.strip().startswith("#!")]
        if had_block:
            if not rem_non_shebang:
                hp.unlink(missing_ok=True)
            else:
                hp.write_text(remainder.rstrip() + "\n", encoding="utf-8")
        return had_block, bool(rem_non_shebang)

    had_post, post_other = _remove_one(hook_path)
    had_pre, pre_other = _remove_one(pre_path)
    return {
        "installed": False,
        "removed": had_post,
        "pre_commit_installed": False,
        "pre_commit_removed": had_pre,
        "hook_path": str(hook_path),
        "pre_commit_hook_path": str(pre_path),
        "repo_root": str(repo_root),
        "has_other_hooks": post_other,
        "pre_commit_has_other_hooks": pre_other,
    }


def run_pre_commit_check(
    store: Any,
    *,
    repo_path: str | Path | None = None,
    stage_ledger: bool = False,
    check_secrets: bool = True,
) -> dict[str, Any]:
    """Checkpoint WAL, verify SQLite integrity, auto-sync `ledger.jsonl`, and guard against secret leaks."""
    from .ledger import sync_ledger
    from .secrets_guard import scan_workspace_for_secrets

    store.checkpoint()
    with store._lock:
        ic_rows = [str(r[0]) for r in store._conn.execute("PRAGMA integrity_check;").fetchall()]
    integrity_ok = ic_rows == ["ok"]

    ledger_res = sync_ledger(store, actor="pre-commit-hook")
    # Re-checkpoint after sync_ledger so any workspace_events row is flushed into itrack.db
    store.checkpoint()
    staged_ledger = False
    staged_db = False
    if stage_ledger:
        try:
            repo_root, _ = _resolve_repo_paths(repo_path)
            repo_resolved = repo_root.resolve()
            ledger_p = Path(ledger_res["ledger_path"]).resolve()
            try:
                rel_ledger = ledger_p.relative_to(repo_resolved).as_posix()
                proc = subprocess.run(
                    ["git", "-C", str(repo_root), "add", "--", rel_ledger],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
                staged_ledger = proc.returncode == 0
            except ValueError:
                staged_ledger = False
            db_p = Path(store.db_path).resolve()
            if db_p.is_file():
                try:
                    rel_db = db_p.relative_to(repo_resolved).as_posix()
                    db_proc = subprocess.run(
                        ["git", "-C", str(repo_root), "add", "--", rel_db],
                        capture_output=True,
                        text=True,
                        timeout=10,
                        check=False,
                    )
                    staged_db = db_proc.returncode == 0
                except ValueError:
                    staged_db = False
        except Exception:
            staged_ledger = False

    secrets_res: dict[str, Any] = (
        scan_workspace_for_secrets(store)
        if check_secrets
        else {"clean": True, "finding_count": 0, "findings_count": 0, "findings": []}
    )
    ok = bool(integrity_ok and secrets_res.get("clean", True))
    errors: list[str] = []
    if not integrity_ok:
        errors.append(f"SQLite integrity check failed: {'; '.join(ic_rows)}")
    if not secrets_res.get("clean", True):
        errors.append(f"Detected {int(secrets_res.get('findings_count', 0))} potential leaked secret(s) in workspace.")
    return {
        "ok": ok,
        "staged_data_changes": True,
        "integrity_ok": integrity_ok,
        "integrity_messages": ic_rows,
        "ledger_synced": True,
        "ledger_records": ledger_res.get("records", 0),
        "ledger_staged": staged_ledger,
        "db_staged": staged_db,
        "secrets_clean": bool(secrets_res.get("clean", True)),
        "secret_finding_count": int(secrets_res.get("finding_count", 0)),
        "secret_findings": secrets_res.get("findings", []),
        "secrets": secrets_res,
        "errors": errors,
    }


_GITHUB_HTTPS_RE = re.compile(r"^https?://(?:[^@/]+@)?github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?$", re.IGNORECASE)
_GITHUB_SSH_RE = re.compile(r"^(?:ssh://)?git@github\.com[:/]([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?$", re.IGNORECASE)
_VCS_HTTPS_RE = re.compile(r"^https?://(?:[^@/]+@)?([A-Za-z0-9.-]+(?::\d+)?)/+([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+?)(?:\.git)?/?$", re.IGNORECASE)
_VCS_SSH_SCHEME_RE = re.compile(r"^ssh://(?:[^@/]+@)?([A-Za-z0-9.-]+)(?::\d+)?/+([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+?)(?:\.git)?/?$", re.IGNORECASE)
_VCS_SCP_SSH_RE = re.compile(r"^(?:[^@/]+@)?([A-Za-z0-9.-]+):/?([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+?)(?:\.git)?/?$", re.IGNORECASE)


def _classify_vcs_host(host_raw: str) -> tuple[str | None, str]:
    host_l = host_raw.strip().lower()
    host_no_port = host_l.split(":", 1)[0]
    if host_no_port == "ssh.github.com":
        return "github", "github.com"
    if host_no_port == "github.com" or host_no_port.startswith("github.") or host_no_port.endswith(".github.com"):
        return "github", host_l
    if host_no_port == "gitlab.com" or host_no_port.startswith("gitlab.") or ".gitlab." in host_no_port:
        return "gitlab", host_l
    if host_no_port == "bitbucket.org" or host_no_port.startswith("bitbucket."):
        return "bitbucket", host_l
    if (
        host_no_port == "codeberg.org"
        or host_no_port.startswith("gitea.")
        or host_no_port.startswith("forgejo.")
        or ".gitea." in host_no_port
        or ".forgejo." in host_no_port
    ):
        return "gitea", host_l
    return None, host_l


def parse_vcs_repo_url(remote_url: str | None) -> tuple[str | None, str | None]:
    """Normalize a GitHub, GitLab (incl. subgroups/self-hosted), Bitbucket, or Codeberg/Gitea/Forgejo remote URL.

    Returns `(provider, https_repo_base_url)` or `(None, None)` when unrecognized/local.
    """
    if not remote_url or not isinstance(remote_url, str):
        return None, None
    cleaned = remote_url.strip()
    if not cleaned:
        return None, None
    m = _VCS_HTTPS_RE.match(cleaned)
    if m is None and cleaned.lower().startswith("ssh://"):
        m = _VCS_SSH_SCHEME_RE.match(cleaned)
    if m is None and "@" in cleaned and not cleaned.lower().startswith(("http://", "https://", "ssh://")):
        m = _VCS_SCP_SSH_RE.match(cleaned)
    if not m:
        return None, None
    host_raw, slug_raw = m.group(1), m.group(2).strip("/")
    if slug_raw.lower().endswith(".git"):
        slug_raw = slug_raw[:-4].rstrip("/")
    provider, host_norm = _classify_vcs_host(host_raw)
    if not provider or not slug_raw:
        return None, None
    # Non-GitLab hosts expect owner/repo (2 segments); GitLab supports nested groups/subgroups
    parts = [p for p in slug_raw.split("/") if p]
    if len(parts) < 2:
        return None, None
    if provider != "gitlab" and len(parts) != 2:
        return None, None
    return provider, f"https://{host_norm}/{'/'.join(parts)}"


def derive_vcs_traceability_urls(
    remote_url: str | None,
    *,
    commit_sha: str | None = None,
    release_tag: str | None = None,
) -> tuple[str | None, str | None, str | None]:
    """Derive `(commit_url, release_url, vcs_provider)` for GitHub, GitLab, Bitbucket, or Codeberg/Gitea/Forgejo."""
    provider, base = parse_vcs_repo_url(remote_url)
    if not provider or not base:
        return None, None, None
    sha_clean = commit_sha.strip() if commit_sha and commit_sha.strip() else None
    tag_clean = release_tag.strip() if release_tag and release_tag.strip() else None
    if provider == "gitlab":
        c_url = f"{base}/-/commit/{sha_clean}" if sha_clean else None
        r_url = f"{base}/-/releases/{tag_clean}" if tag_clean else None
    elif provider == "bitbucket":
        c_url = f"{base}/commits/{sha_clean}" if sha_clean else None
        r_url = f"{base}/src/{tag_clean}" if tag_clean else None
    else:  # github, gitea / codeberg / forgejo
        c_url = f"{base}/commit/{sha_clean}" if sha_clean else None
        r_url = f"{base}/releases/tag/{tag_clean}" if tag_clean else None
    return c_url, r_url, provider


def parse_github_repo_url(remote_url: str | None) -> str | None:
    """Normalize a GitHub remote URL (HTTPS or SSH) to 'https://github.com/<owner>/<repo>', or None if non-GitHub."""
    if not remote_url or not isinstance(remote_url, str):
        return None
    cleaned = remote_url.strip()
    if not cleaned:
        return None
    for pat in (_GITHUB_HTTPS_RE, _GITHUB_SSH_RE):
        m = pat.match(cleaned)
        if m:
            slug = m.group(1).strip("/")
            if slug:
                return f"https://github.com/{slug}"
    return None


def derive_github_traceability_urls(
    remote_url: str | None,
    *,
    commit_sha: str | None = None,
    release_tag: str | None = None,
) -> tuple[str | None, str | None]:
    """Derive GitHub commit and release URLs from a GitHub remote URL (returns (None, None) for non-GitHub remotes)."""
    base = parse_github_repo_url(remote_url)
    if not base:
        return None, None
    c_url = f"{base}/commit/{commit_sha.strip()}" if commit_sha and commit_sha.strip() else None
    r_url = f"{base}/releases/tag/{release_tag.strip()}" if release_tag and release_tag.strip() else None
    return c_url, r_url


def _get_origin_remote_url(repo_root: Path) -> str | None:
    proc = subprocess.run(
        ["git", "remote", "get-url", "origin"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    val = proc.stdout.strip()
    return val or None


def inspect_git_head(repo_path: str | Path | None = None) -> dict[str, Any]:
    """Inspect HEAD commit SHA, branch, tag, pushed status, and optional GitHub URLs for comment traceability."""
    try:
        repo_root, _ = _resolve_repo_paths(repo_path)
    except (ValidationError, ITrackError) as exc:
        return {
            "ok": True,
            "available": False,
            "reason": str(exc),
            "commit_sha": None,
            "short_sha": None,
            "git_branch": None,
            "release_tag": None,
            "release_status": None,
            "vcs_provider": None,
            "repo_web_url": None,
            "github_repo_url": None,
            "commit_url": None,
            "release_url": None,
        }

    sha_proc = subprocess.run(
        ["git", "rev-parse", "--verify", "HEAD"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if sha_proc.returncode != 0 or not sha_proc.stdout.strip():
        remote_url = _get_origin_remote_url(repo_root)
        vcs_provider, repo_web_url = parse_vcs_repo_url(remote_url)
        return {
            "ok": True,
            "available": False,
            "repo_root": str(repo_root),
            "reason": "Repository has no commits yet.",
            "commit_sha": None,
            "short_sha": None,
            "git_branch": _current_branch(repo_root),
            "release_tag": None,
            "release_status": "local_only",
            "vcs_provider": vcs_provider,
            "repo_web_url": repo_web_url,
            "github_repo_url": parse_github_repo_url(remote_url),
            "commit_url": None,
            "release_url": None,
        }

    full_sha = sha_proc.stdout.strip().lower()
    branch = _current_branch(repo_root)
    tag_proc = subprocess.run(
        ["git", "tag", "--points-at", "HEAD"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    tags = [t.strip() for t in (tag_proc.stdout or "").splitlines() if t.strip()]
    release_tag = tags[-1] if tags else None

    remote_proc = subprocess.run(
        ["git", "branch", "-r", "--contains", full_sha],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    is_pushed = bool(remote_proc.returncode == 0 and remote_proc.stdout.strip())
    if release_tag:
        release_status = "tagged"
    elif is_pushed:
        release_status = "pushed"
    else:
        release_status = "local_only"

    remote_url = _get_origin_remote_url(repo_root)
    github_repo_url = parse_github_repo_url(remote_url)
    vcs_provider, repo_web_url = parse_vcs_repo_url(remote_url)
    commit_url, release_url, _ = derive_vcs_traceability_urls(
        remote_url,
        commit_sha=full_sha,
        release_tag=release_tag,
    )
    return {
        "ok": True,
        "available": True,
        "repo_root": str(repo_root),
        "commit_sha": full_sha,
        "short_sha": full_sha[:7],
        "git_branch": branch,
        "release_tag": release_tag,
        "release_status": release_status,
        "vcs_provider": vcs_provider,
        "repo_web_url": repo_web_url,
        "github_repo_url": github_repo_url,
        "commit_url": commit_url,
        "release_url": release_url,
    }


def resolve_comment_traceability_with_git(
    *,
    commit_sha: Any = None,
    git_branch: Any = None,
    release_tag: Any = None,
    release_status: Any = None,
    commit_url: Any = None,
    release_url: Any = None,
    auto_git: bool = False,
    repo_path: str | Path | None = None,
) -> dict[str, Any]:
    """Optionally auto-fill from git HEAD and auto-derive GitHub URLs when origin is GitHub."""
    sha_v = commit_sha
    branch_v = git_branch
    tag_v = release_tag
    status_v = release_status
    c_url_v = commit_url
    r_url_v = release_url

    head_info: dict[str, Any] | None = None
    if auto_git:
        head_info = inspect_git_head(repo_path=repo_path)
        if head_info.get("available"):
            if sha_v is None:
                sha_v = head_info.get("commit_sha")
            if branch_v is None:
                branch_v = head_info.get("git_branch")
            if tag_v is None:
                tag_v = head_info.get("release_tag")
            if status_v is None:
                status_v = head_info.get("release_status")

    # Auto-derive VCS URLs (GitHub, GitLab, Bitbucket, Codeberg/Gitea/Forgejo) whenever sha or tag is present
    if (sha_v and not c_url_v) or (tag_v and not r_url_v):
        if head_info is None:
            head_info = inspect_git_head(repo_path=repo_path)
        vcs_base = (head_info.get("repo_web_url") or head_info.get("github_repo_url")) if head_info else None
        if vcs_base:
            derived_c, derived_r, _ = derive_vcs_traceability_urls(
                vcs_base,
                commit_sha=str(sha_v) if isinstance(sha_v, str) else None,
                release_tag=str(tag_v) if isinstance(tag_v, str) else None,
            )
            if sha_v and c_url_v is None and derived_c:
                c_url_v = derived_c
            if tag_v and r_url_v is None and derived_r:
                r_url_v = derived_r

    return {
        "commit_sha": sha_v,
        "git_branch": branch_v,
        "release_tag": tag_v,
        "release_status": status_v,
        "commit_url": c_url_v,
        "release_url": r_url_v,
    }


def _parse_numstat_output(raw: str) -> tuple[list[dict[str, Any]], int, int]:
    files: list[dict[str, Any]] = []
    total_ins = 0
    total_del = 0
    for line in (raw or "").splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        ins_raw, del_raw, path_raw = parts[0].strip(), parts[1].strip(), parts[2].strip()
        if not path_raw:
            continue
        binary = ins_raw == "-" or del_raw == "-"
        ins = 0 if binary else int(ins_raw)
        dels = 0 if binary else int(del_raw)
        total_ins += ins
        total_del += dels
        files.append({"path": path_raw, "insertions": ins, "deletions": dels, "binary": binary})
    return files, total_ins, total_del


def inspect_git_diff_stat(
    repo_path: str | Path | None = None,
    *,
    commit_sha: str | None = None,
    base_ref: str | None = None,
    max_files: int = 20,
) -> dict[str, Any]:
    """Inspect compact git diff --numstat summary for working tree, range, or HEAD/commit."""
    try:
        repo_root, _ = _resolve_repo_paths(repo_path)
    except ValidationError:
        return {
            "ok": True,
            "available": False,
            "source": "none",
            "files_changed": 0,
            "insertions": 0,
            "deletions": 0,
            "summary_line": "",
            "files": [],
            "truncated": False,
            "omitted_files": 0,
        }

    source = "head_commit"
    numstat_raw = ""
    if base_ref:
        clean_base = str(base_ref).strip()
        if not clean_base or clean_base.startswith("-") or any(c.isspace() for c in clean_base):
            raise ValidationError(f"Invalid git base ref '{base_ref}'.")
        source = f"range:{clean_base}..HEAD"
        proc = subprocess.run(
            ["git", "diff", "--numstat", f"{clean_base}..HEAD", "--"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            numstat_raw = proc.stdout or ""
    elif commit_sha:
        clean_sha = str(commit_sha).strip()
        if not clean_sha or clean_sha.startswith("-") or any(c.isspace() for c in clean_sha):
            raise ValidationError(f"Invalid git commit ref '{commit_sha}'.")
        source = f"commit:{clean_sha[:7]}"
        proc = subprocess.run(
            ["git", "show", "--numstat", "--format=", clean_sha, "--"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            numstat_raw = proc.stdout or ""
    else:
        wt_proc = subprocess.run(
            ["git", "diff", "--numstat", "HEAD", "--"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=False,
        )
        if wt_proc.returncode == 0 and (wt_proc.stdout or "").strip():
            source = "working_tree"
            numstat_raw = wt_proc.stdout
        else:
            head_proc = subprocess.run(
                ["git", "show", "--numstat", "--format=", "HEAD", "--"],
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                check=False,
            )
            if head_proc.returncode == 0:
                source = "head_commit"
                numstat_raw = head_proc.stdout or ""

    files, total_ins, total_del = _parse_numstat_output(numstat_raw)
    files_changed = len(files)
    summary_line = (
        f"{files_changed} file{'s' if files_changed != 1 else ''} changed, "
        f"+{total_ins} insertions, -{total_del} deletions"
        if files_changed
        else "0 files changed"
    )
    return {
        "ok": True,
        "available": True,
        "repo_root": str(repo_root),
        "source": source,
        "files_changed": files_changed,
        "insertions": total_ins,
        "deletions": total_del,
        "summary_line": summary_line,
        "files": files[:max_files],
        "truncated": len(files) > max_files,
        "omitted_files": max(0, len(files) - max_files),
    }


def format_diff_stat_html(stat: dict[str, Any]) -> str:
    """Format a compact, XSS-safe HTML block representing a git diff --stat summary."""
    import html as _html

    if not stat or not stat.get("available") or int(stat.get("files_changed") or 0) == 0:
        return ""
    summary = _html.escape(str(stat.get("summary_line") or ""))
    source = _html.escape(str(stat.get("source") or "git"))
    lines = [f"<p><strong>Git Diff Stat ({source}):</strong> <code>{summary}</code></p><ul>"]
    for item in stat.get("files") or []:
        path = _html.escape(str(item.get("path") or ""))
        delta = "binary" if item.get("binary") else f"+{int(item.get('insertions') or 0)}/-{int(item.get('deletions') or 0)}"
        lines.append(f"<li><code>{path}</code> (<code>{delta}</code>)</li>")
    omitted = int(stat.get("omitted_files") or 0)
    if omitted > 0:
        lines.append(f"<li><em>...and {omitted} more file(s)</em></li>")
    lines.append("</ul>")
    return "".join(lines)


def resolve_git_ref_timestamp(ref: str, repo_path: str | Path | None = None) -> str | None:
    """Resolve a Git tag/branch/commit ref to its UTC ISO-8601 committer timestamp, or None."""
    cleaned = (ref or "").strip()
    if not cleaned or cleaned.startswith("-") or any(c.isspace() for c in cleaned):
        return None
    try:
        repo_root, _ = _resolve_repo_paths(repo_path)
    except ValidationError:
        return None
    proc = subprocess.run(
        ["git", "show", "-s", "--format=%cI", cleaned, "--"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    raw_ts = (proc.stdout or "").strip().splitlines()
    if not raw_ts:
        return None
    try:
        return normalize_timestamp_utc(raw_ts[-1].strip())
    except ValidationError:
        return None
