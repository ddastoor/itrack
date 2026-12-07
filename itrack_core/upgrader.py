"""One-command SHA-256-verified drop-in self-upgrader for Continuation Mode host repos (#3)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
import urllib.error
import urllib.request
import zipfile
from typing import Any

from itrack_core.models import (
    ConflictError,
    VERSION,
    ValidationError,
    validate_remote_repo,
)
from itrack_core.onboarding import inspect_repo_onboarding, install_repo_onboarding
from itrack_core.storage import IssueStore, resolve_data_dir

_SHA256_RE = re.compile(r"\b([0-9a-fA-F]{64})\b")


def _parse_semver(raw: str) -> tuple[int, int, int]:
    cleaned = (raw or "").strip().lstrip("vV").split("-", 1)[0]
    parts = cleaned.split(".")
    nums: list[int] = []
    for p in parts[:3]:
        nums.append(int(p) if p.isdigit() else 0)
    while len(nums) < 3:
        nums.append(0)
    return (nums[0], nums[1], nums[2])


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def check_for_upgrade(
    *,
    repo: str = "ddastoor/itrack",
    current_version: str = VERSION,
    timeout: float = 10.0,
    release_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Query GitHub latest release (or inspect supplied payload) and compare against installed VERSION."""
    clean_repo = validate_remote_repo(repo)
    data = release_payload
    if data is None:
        url = f"https://api.github.com/repos/{clean_repo}/releases/latest"
        req = urllib.request.Request(
            url,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": f"itrack/{current_version}",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # nosec B310
                data = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise ValidationError(f"Failed to check latest release from {clean_repo}: {exc}", code="upgrade_check_failed") from exc

    tag = str(data.get("tag_name") or "").strip()
    latest_ver = tag.lstrip("vV")
    assets = data.get("assets") or []
    def _is_safe_release_zip_name(name: str) -> bool:
        return (
            name.startswith("itrack-v")
            and name.endswith(".zip")
            and "/" not in name
            and "\\" not in name
            and ".." not in name
        )

    zip_asset = next(
        (a for a in assets if isinstance(a, dict) and _is_safe_release_zip_name(str(a.get("name") or ""))),
        None,
    )
    body = str(data.get("body") or "")
    sha_match = _SHA256_RE.search(body)
    expected_sha = sha_match.group(1).lower() if sha_match else None
    update_available = bool(latest_ver and _parse_semver(latest_ver) > _parse_semver(current_version))
    return {
        "ok": True,
        "repo": clean_repo,
        "current_version": current_version,
        "latest_version": latest_ver or current_version,
        "latest_tag": tag,
        "release_url": data.get("html_url"),
        "update_available": update_available,
        "asset_name": zip_asset.get("name") if zip_asset else None,
        "download_url": zip_asset.get("browser_download_url") if zip_asset else None,
        "expected_sha256": expected_sha,
    }


def apply_upgrade(
    *,
    target_dir: str | Path | None = None,
    data_dir: str | Path | None = None,
    repo: str = "ddastoor/itrack",
    zip_path: str | Path | None = None,
    expected_sha256: str | None = None,
    refresh_onboard: bool = True,
    repo_path: str | Path | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Verify SHA-256 of an iTrack bundle zip, swap `./itrack/` cleanly without touching `./itrack-issues/`,
    run SQLite migrations, and optionally refresh Continuation Mode onboarding fences.
    """
    host_root = Path(repo_path).expanduser().resolve() if repo_path else Path.cwd().resolve()
    dest_dir = Path(target_dir).expanduser().resolve() if target_dir else (host_root / "itrack").resolve()

    # Safety guard: refuse overwriting the upstream ddastoor/itrack source repository unless --force
    if (dest_dir / "itrack_core" / "__init__.py").is_file() and not force:
        raise ConflictError(
            f"Refusing to overwrite upstream iTrack source repository at '{dest_dir}'. "
            "Pass --target-dir <DROPIN_DIR> or --force.",
            code="itrack_source_repo",
        )

    temp_download_dir: Path | None = None
    try:
        effective_sha = expected_sha256.strip().lower() if isinstance(expected_sha256, str) and expected_sha256.strip() else None
        if zip_path is not None:
            bundle_zip = Path(zip_path).expanduser().resolve()
            if not bundle_zip.is_file():
                raise ValidationError(f"Upgrade bundle zip not found: '{bundle_zip}'.")
        else:
            info = check_for_upgrade(repo=repo)
            dl_url = info.get("download_url")
            if not dl_url or not str(dl_url).startswith("https://"):
                raise ValidationError(f"No downloadable itrack-v*.zip release asset found on {repo}.")
            if effective_sha is None and info.get("expected_sha256"):
                effective_sha = str(info["expected_sha256"]).lower()
            temp_download_dir = Path(tempfile.mkdtemp(prefix="itrack_upgrade_dl_"))
            raw_asset_name = str(info.get("asset_name") or "itrack-release.zip")
            safe_asset_name = Path(raw_asset_name.replace("\\", "/")).name
            if not safe_asset_name or "/" in safe_asset_name or "\\" in safe_asset_name or ".." in safe_asset_name:
                safe_asset_name = "itrack-release.zip"
            bundle_zip = (temp_download_dir / safe_asset_name).resolve()
            if not bundle_zip.is_relative_to(temp_download_dir.resolve()):
                raise ValidationError(f"Unsafe release asset filename: '{raw_asset_name}'.")
            req = urllib.request.Request(str(dl_url), headers={"User-Agent": f"itrack/{VERSION}"})
            try:
                with urllib.request.urlopen(req, timeout=30.0) as resp:  # nosec B310
                    bundle_zip.write_bytes(resp.read())
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                raise ValidationError(
                    f"Failed to download upgrade bundle from '{dl_url}': {exc}",
                    code="upgrade_download_failed",
                ) from exc

        actual_sha = sha256_file(bundle_zip)
        if effective_sha is not None and actual_sha != effective_sha:
            raise ValidationError(
                f"SHA-256 verification failed for '{bundle_zip.name}': expected {effective_sha}, got {actual_sha}.",
                code="sha256_mismatch",
            )

        with tempfile.TemporaryDirectory(prefix="itrack_upgrade_stage_") as stage_str:
            stage_dir = Path(stage_str).resolve()
            try:
                zf_cm = zipfile.ZipFile(bundle_zip, "r")
            except (zipfile.BadZipFile, OSError) as exc:
                raise ValidationError(
                    f"Invalid or unreadable iTrack release zip '{bundle_zip.name}': {exc}",
                    code="invalid_archive",
                ) from exc
            with zf_cm as zf:
                names = zf.namelist()
                if "itrack/itrack.py" not in names:
                    raise ValidationError("Invalid iTrack release archive: missing 'itrack/itrack.py'.")
                if not any(n.startswith("itrack/itrack_core-") and n.endswith(".egg") for n in names):
                    raise ValidationError("Invalid iTrack release archive: missing compiled 'itrack_core-*.egg'.")
                for member in names:
                    if "\\" in member or member.startswith("/") or member.startswith("\\"):
                        raise ValidationError(f"Unsafe path in release archive: '{member}'.")
                    member_path = Path(member)
                    if member_path.is_absolute() or ".." in member_path.parts:
                        raise ValidationError(f"Unsafe path in release archive: '{member}'.")
                    resolved_target = (stage_dir / member_path).resolve()
                    if not resolved_target.is_relative_to(stage_dir):
                        raise ValidationError(f"Unsafe path in release archive: '{member}'.")
                zf.extractall(stage_dir)

            staged_itrack = stage_dir / "itrack"
            dest_dir.parent.mkdir(parents=True, exist_ok=True)
            backup_dir = dest_dir.parent / f".{dest_dir.name}.upgrade-bak"
            if backup_dir.exists():
                shutil.rmtree(backup_dir)
            had_existing = dest_dir.exists()
            try:
                if had_existing:
                    dest_dir.rename(backup_dir)
                shutil.copytree(staged_itrack, dest_dir)
            except Exception:
                if dest_dir.exists():
                    shutil.rmtree(dest_dir)
                if had_existing and backup_dir.exists():
                    backup_dir.rename(dest_dir)
                raise
            finally:
                if backup_dir.exists():
                    shutil.rmtree(backup_dir, ignore_errors=True)

        # Trigger idempotent SQLite migrations if a workspace exists (never modifying data destructively)
        resolved_data = resolve_data_dir(data_dir, base_dir=host_root)
        migrated = False
        if (resolved_data / "itrack.db").is_file():
            st = IssueStore(resolved_data)
            st.close()
            migrated = True

        onboard_refreshed = False
        if refresh_onboard:
            ob_st = inspect_repo_onboarding(host_root, data_dir=resolved_data)
            if not ob_st.get("is_itrack_source_repo") and ob_st.get("installed"):
                install_repo_onboarding(host_root, data_dir=resolved_data)
                onboard_refreshed = True

        installed_eggs = sorted(p.name for p in dest_dir.glob("itrack_core-*.egg"))
        return {
            "ok": True,
            "upgraded": True,
            "target_dir": str(dest_dir),
            "bundle_zip": str(bundle_zip.name),
            "sha256": actual_sha,
            "sha256_verified": effective_sha is not None,
            "installed_eggs": installed_eggs,
            "sqlite_migrated": migrated,
            "onboarding_refreshed": onboard_refreshed,
        }
    finally:
        if temp_download_dir and temp_download_dir.exists():
            shutil.rmtree(temp_download_dir, ignore_errors=True)
