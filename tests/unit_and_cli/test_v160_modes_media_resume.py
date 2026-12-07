"""Spec-anchored tests for v1.6.0 features (#12 Bootstrap/Continuation, #13 Context-Aware Media, #14 Resume Scanner)."""

from __future__ import annotations

import base64
import os
from pathlib import Path
import subprocess

from fastapi.testclient import TestClient
import pytest

from itrack_core import (
    ONBOARD_BEGIN_MARKER,
    ONBOARD_END_MARKER,
    ConflictError,
    IssueStore,
    create_app,
    derive_vcs_traceability_urls,
    detect_caller_surface,
    format_osc8_link,
    init_workspace,
    inspect_git_head,
    install_repo_onboarding,
    parse_vcs_repo_url,
    render_rich_html_for_cli,
    verify_itrack_directory,
)
from itrack_core.mcp_server import _dispatch_tool, get_mcp_tools_manifest
from tests.unit_and_cli.conftest import CLIResult, ITRACK_CLI, PYTHON_BIN, REPO_ROOT

# Tiny valid 1x1 PNG bytes
_TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def _run_cli(
    cwd: Path,
    *args: str,
    env_overrides: dict[str, str | None] | None = None,
) -> CLIResult:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["ITRACK_NO_BROWSER"] = "1"
    env.pop("ITRACK_DATA_DIR", None)
    # Clear IDE env vars by default for deterministic CLI tests
    for var in (
        "ANTIGRAVITY_AGENT",
        "ANTIGRAVITY_SESSION",
        "ANTIGRAVITY_CONVERSATION_ID",
        "CLAUDECODE",
        "CLAUDE_CODE_ENTRYPOINT",
        "CURSOR_AGENT",
        "CURSOR_TRACE_ID",
        "WINDSURF_SESSION",
        "CODEX_CI",
        "CODEX_THREAD_ID",
        "AIDER_MODEL",
        "CLINE_ACTIVE",
        "ROO_CODE_SESSION",
        "OPENCODE",
    ):
        env.pop(var, None)
    if env_overrides:
        for k, v in env_overrides.items():
            if v is None:
                env.pop(k, None)
            else:
                env[k] = v
    proc = subprocess.run(
        [PYTHON_BIN, "-B", str(ITRACK_CLI), *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return CLIResult(args=list(args), returncode=proc.returncode, stdout=proc.stdout, stderr=proc.stderr)


class TestTwoModeBootstrapAndContinuation:
    """Verify #12: README.md Bootstrap Mode, Git-safe itrack-issues/.gitignore, WAL checkpoint, and onboard CLI/API/MCP."""

    def test_root_readme_and_docs_enforce_two_mode_philosophy_and_zero_arg_bootstrap(self) -> None:
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        assert "Bootstrap Mode" in readme
        assert "Continuation Mode" in readme
        assert "python3 itrack/itrack.py" in readme
        assert "zero arguments" in readme.lower() or "no arguments" in readme.lower()
        assert "onboard install" in readme
        assert "resume --json" in readme
        assert "itrack/ itrack-issues/" in readme

        install_md = (REPO_ROOT / "INSTALLATION-INSTRUCTIONS.md").read_text(encoding="utf-8")
        assert "Bootstrap Mode" in install_md
        assert "Continuation Mode" in install_md
        assert "onboard install" in install_md
        assert "Do **not** add `itrack/` or `itrack-issues/` to the host repo's `.gitignore`" in install_md
        assert "Persist Caveats, Known Limitations & Forward-Looking Notes as Issue Comments" in install_md

    def test_self_learn_and_continuation_instructions_mandate_persisting_caveats_and_limitations(
        self, tmp_path: Path
    ) -> None:
        sl_json = _run_cli(tmp_path, "--self-learn", "--json")
        assert sl_json.returncode == 0
        payload = sl_json.json()
        rule = payload["rules"].get("persist_caveats_limitations_and_notes", "")
        assert rule
        assert "caveats" in rule.lower()
        assert "known limitations" in rule.lower()
        assert "### Caveats, Known Limitations & Notes for Future Work" in rule
        prompt = payload["prompt"]
        assert "Persist Caveats, Known Limitations & Forward-Looking Notes as Issue Comments" in prompt
        assert "### Caveats, Known Limitations & Notes for Future Work" in prompt
        assert "NEVER leave important caveats, known limitations" in prompt

        ob_status = _run_cli(tmp_path, "onboard", "status", "--repo", str(tmp_path), "--json")
        assert ob_status.returncode == 0
        snippet = ob_status.json()["snippet"]
        assert "caveats, known limitations" in snippet.lower()

    def test_init_creates_git_safe_gitignore_and_foreign_dir_with_only_gitignore_still_rejected(
        self, tmp_path: Path
    ) -> None:
        # Foreign dir containing only .gitignore without provenance must still be rejected!
        foreign = tmp_path / "foreign_with_gitignore"
        foreign.mkdir()
        (foreign / ".gitignore").write_text("*.tmp\n", encoding="utf-8")
        with pytest.raises(ConflictError) as exc_info:
            verify_itrack_directory(foreign)
        assert exc_info.value.code == "foreign_directory"

        # Fresh --init creates itrack-issues/.gitignore ignoring only ephemeral runtime/WAL files
        proj = tmp_path / "host_proj"
        proj.mkdir()
        init_res = init_workspace(proj / "itrack-issues")
        assert init_res["ok"] is True
        gi_path = Path(init_res["gitignore_file"])
        assert gi_path.is_file()
        gi_text = gi_path.read_text(encoding="utf-8")
        for tok in ("server.pid", "server.json", "server.log", "server.lock", "itrack.db-wal", "itrack.db-shm"):
            assert tok in gi_text
        assert "itrack.db\n" not in gi_text

        # After IssueStore write + close(), WAL is cleanly checkpointed into itrack.db
        store = IssueStore(proj / "itrack-issues")
        store.create_issue("Check WAL flush", "<p>Flushed to main DB</p>", actor="tester")
        store.close()
        wal_path = proj / "itrack-issues" / "itrack.db-wal"
        assert (not wal_path.exists()) or wal_path.stat().st_size == 0

    def test_onboard_cli_idempotency_preservation_and_source_repo_guard(self, tmp_path: Path) -> None:
        host_repo = tmp_path / "host_app"
        host_repo.mkdir()
        (host_repo / "itrack").mkdir()
        (host_repo / "itrack" / "itrack.py").write_text("# drop-in entrypoint\n", encoding="utf-8")
        (host_repo / "AGENTS.md").write_text("# Existing Team Rules\n\nAlways run pytest.\n", encoding="utf-8")

        # Initialize store in host_repo
        init_r = _run_cli(host_repo, "--init", "--json")
        assert init_r.returncode == 0

        # Before install: mode is bootstrap_in_progress
        st0 = _run_cli(host_repo, "onboard", "status", "--repo", str(host_repo), "--json")
        assert st0.returncode == 0
        st0_json = st0.json()
        assert st0_json["mode"] == "bootstrap_in_progress"
        assert st0_json["installed"] is False

        # Install into default AGENTS.md, CLAUDE.md, .github/copilot-instructions.md, GEMINI.md & .cursor/rules/itrack.mdc
        inst = _run_cli(host_repo, "onboard", "install", "--repo", str(host_repo), "--json")
        assert inst.returncode == 0
        inst_json = inst.json()
        assert inst_json["mode"] == "continuation"
        assert inst_json["installed"] is True
        assert inst_json["all_up_to_date"] is True
        assert [f["file"] for f in inst_json["files"]] == [
            "AGENTS.md",
            "CLAUDE.md",
            ".github/copilot-instructions.md",
            "GEMINI.md",
            ".cursor/rules/itrack.mdc",
        ]

        agents_txt = (host_repo / "AGENTS.md").read_text(encoding="utf-8")
        claude_txt = (host_repo / "CLAUDE.md").read_text(encoding="utf-8")
        copilot_txt = (host_repo / ".github" / "copilot-instructions.md").read_text(encoding="utf-8")
        gemini_txt = (host_repo / "GEMINI.md").read_text(encoding="utf-8")
        cursor_txt = (host_repo / ".cursor" / "rules" / "itrack.mdc").read_text(encoding="utf-8")
        assert "# Existing Team Rules" in agents_txt
        assert "Always run pytest." in agents_txt
        assert cursor_txt.startswith("---\n")
        assert "alwaysApply: true" in cursor_txt
        for content in (agents_txt, claude_txt, copilot_txt, gemini_txt, cursor_txt):
            assert ONBOARD_BEGIN_MARKER in content and ONBOARD_END_MARKER in content
            assert "python3 itrack/itrack.py" in content
            assert "resume --json" in content

        # Re-running install is strictly idempotent across all 5 default files
        inst2 = _run_cli(host_repo, "onboard", "install", "--repo", str(host_repo), "--json")
        assert inst2.returncode == 0
        assert len(inst2.json()["actions"]) == 5
        assert all(a["action"] == "unchanged" for a in inst2.json()["actions"])

        # Remove cleanly strips ONLY the fenced block across all 5 files and keeps user content / frontmatter intact
        rem = _run_cli(host_repo, "onboard", "remove", "--repo", str(host_repo), "--json")
        assert rem.returncode == 0
        assert rem.json()["installed"] is False
        agents_after = (host_repo / "AGENTS.md").read_text(encoding="utf-8")
        assert "# Existing Team Rules" in agents_after
        assert "Always run pytest." in agents_after
        assert ONBOARD_BEGIN_MARKER not in agents_after
        assert ONBOARD_BEGIN_MARKER not in (host_repo / ".github" / "copilot-instructions.md").read_text(encoding="utf-8")
        assert ONBOARD_BEGIN_MARKER not in (host_repo / "GEMINI.md").read_text(encoding="utf-8")
        cursor_after = (host_repo / ".cursor" / "rules" / "itrack.mdc").read_text(encoding="utf-8")
        assert "alwaysApply: true" in cursor_after
        assert ONBOARD_BEGIN_MARKER not in cursor_after

        # Source repo guard refuses clobbering ddastoor/itrack without --force
        with pytest.raises(ConflictError) as src_exc:
            install_repo_onboarding(repo_path=REPO_ROOT, data_dir=tmp_path / "tmp_data")
        assert src_exc.value.code == "itrack_source_repo"


class TestContextAwareCommentsAndMedia:
    """Verify #13: local_path/file_url/http_url media enrichment, caller detection, --display, and asset open/meta."""

    def test_detect_caller_surface_and_osc8_rendering(self) -> None:
        ide_surf = detect_caller_surface(stdout_isatty=False, env={"ANTIGRAVITY_AGENT": "1"})
        assert ide_surf["surface"] == "ide"
        assert ide_surf["recommended_display"] == "ide"
        assert ide_surf["detected_host"] == "antigravity"

        claude_surf = detect_caller_surface(stdout_isatty=False, env={"CLAUDECODE": "1"})
        assert claude_surf["surface"] == "ide"
        assert claude_surf["detected_host"] == "claude-code"

        tty_surf = detect_caller_surface(stdout_isatty=True, env={"TERM": "xterm-256color"})
        assert tty_surf["surface"] == "tty"
        assert tty_surf["osc8_supported"] is True

        pipe_surf = detect_caller_surface(stdout_isatty=False, env={})
        assert pipe_surf["surface"] == "pipe"
        assert pipe_surf["osc8_supported"] is False

        osc8_str = format_osc8_link("file:///tmp/demo.png", "Open demo")
        assert "\x1b]8;;file:///tmp/demo.png\x1b\\Open demo\x1b]8;;\x1b\\" == osc8_str

        media = [
            {
                "src": "/api/assets/abc.png",
                "asset_id": "abc.png",
                "alt": "Login error",
                "local_path": "/tmp/assets/abc.png",
                "file_url": "file:///tmp/assets/abc.png",
                "http_url": "http://127.0.0.1:8000/api/assets/abc.png",
            }
        ]
        html_in = '<p>See shot: <img src="/api/assets/abc.png" alt="Login error" /></p>'
        cli_plain = render_rich_html_for_cli(html_in, media_items=media, display_mode="cli", osc8=False)
        assert "file:///tmp/assets/abc.png" in cli_plain
        assert "itrack.py asset open abc.png" in cli_plain
        assert "http://127.0.0.1:8000/api/assets/abc.png" in cli_plain

        cli_tty = render_rich_html_for_cli(html_in, media_items=media, display_mode="cli", osc8=True)
        assert "\x1b]8;;file:///tmp/assets/abc.png\x1b\\" in cli_tty

        ide_md = render_rich_html_for_cli(html_in, media_items=media, display_mode="ide", osc8=False)
        assert "![Login error](file:///tmp/assets/abc.png)" in ide_md
        assert "[View image: Login error](file:///tmp/assets/abc.png)" in ide_md

    def test_cli_and_api_media_enrichment_display_modes_and_asset_open(self, tmp_path: Path) -> None:
        proj = tmp_path / "media_proj"
        proj.mkdir()
        img_file = proj / "screenshot.png"
        img_file.write_bytes(_TINY_PNG)

        assert _run_cli(proj, "--init", "--json").returncode == 0
        c_iss = _run_cli(
            proj,
            "create",
            "--summary",
            "Visual bug with screenshot",
            "--description",
            "Description with embedded screenshot",
            "--image",
            str(img_file),
            "--image-alt",
            "Hero shot",
            "--json",
        )
        assert c_iss.returncode == 0
        iss_json = c_iss.json()
        assert len(iss_json["description_images"]) == 1
        d_img = iss_json["description_images"][0]
        assert d_img["local_path"] and Path(d_img["local_path"]).is_file()
        assert d_img["file_url"].startswith("file://")
        aid = d_img["asset_id"]

        c_cmt = _run_cli(
            proj,
            "comment",
            "add",
            "1",
            "--body",
            "Repro screenshot attached below.",
            "--image",
            str(img_file),
            "--image-alt",
            "Repro view",
            "--json",
        )
        assert c_cmt.returncode == 0
        cmt_json = c_cmt.json()
        cmt_aid = cmt_json["images"][0]["asset_id"]
        assert Path(cmt_json["images"][0]["local_path"]).is_file()
        assert cmt_json["images"][0]["file_url"].startswith("file://")

        # CLI `comment show C-1 --display cli` prints clickable file:// URL & asset open hint
        cli_show = _run_cli(proj, "comment", "show", "C-1", "--display", "cli")
        assert cli_show.returncode == 0
        assert "file://" in cli_show.stdout
        assert f"itrack.py asset open {cmt_aid}" in cli_show.stdout

        # CLI `comment show C-1 --display ide` renders Markdown card + visual image markdown + View link
        ide_show = _run_cli(proj, "comment", "show", "C-1", "--display", "ide")
        assert ide_show.returncode == 0
        assert "### [C-1]" in ide_show.stdout
        assert "![Repro view](file://" in ide_show.stdout
        assert "[View image: Repro view](file://" in ide_show.stdout

        # Auto-detection via ANTIGRAVITY_AGENT env var switches to IDE display automatically
        auto_ide = _run_cli(proj, "comment", "show", "C-1", env_overrides={"ANTIGRAVITY_AGENT": "1"})
        assert auto_ide.returncode == 0
        assert "### [C-1]" in auto_ide.stdout

        # `--open-images` collects targets cleanly without launching real browser when ITRACK_NO_BROWSER=1
        open_json = _run_cli(proj, "comment", "show", "C-1", "--open-images", "--json")
        assert open_json.returncode == 0
        assert len(open_json.json()["opened_images"]) == 1
        assert open_json.json()["opened_images"][0]["asset_id"] == cmt_aid

        # `asset open` and `asset meta` resolve valid assets and return exit 2 for unknown assets
        a_open = _run_cli(proj, "asset", "open", aid, "--no-launch", "--json")
        assert a_open.returncode == 0
        assert a_open.json()["asset_id"] == aid
        assert a_open.json()["launched"] is False
        assert a_open.json()["file_url"].startswith("file://")

        a_missing = _run_cli(proj, "asset", "open", "does-not-exist.png", "--no-launch", "--json")
        assert a_missing.returncode == 2

        # REST API enriches http_url automatically and exposes /api/assets/{id}/meta
        app = create_app(proj / "itrack-issues")
        with TestClient(app, base_url="http://testserver") as client:
            r_iss = client.get("/api/issues/1")
            assert r_iss.status_code == 200
            assert r_iss.json()["description_images"][0]["http_url"] == f"http://testserver/api/assets/{aid}"
            r_meta = client.get(f"/api/assets/{cmt_aid}/meta")
            assert r_meta.status_code == 200
            assert r_meta.json()["http_url"] == f"http://testserver/api/assets/{cmt_aid}"
            assert r_meta.json()["file_url"].startswith("file://")


class TestWorkspaceResumeScanner:
    """Verify #14: workspace-wide interruption [SYNC-POINT] & next-session resume across CLI, API, and MCP."""

    def test_resume_scanner_cli_api_and_mcp_parity(self, tmp_path: Path) -> None:
        proj = tmp_path / "resume_proj"
        proj.mkdir()
        assert _run_cli(proj, "--init", "--json").returncode == 0

        # #1: in_progress WITH [SYNC-POINT]
        assert _run_cli(proj, "create", "--summary", "Active auth task", "--description", "Auth refactor", "--status", "in_progress", "--priority", "high", "--json").returncode == 0
        assert _run_cli(proj, "comment", "sync", "1", "--body", "Completed token parser; Next: wire refresh middleware.", "--commit-sha", "a" * 40, "--git-branch", "main", "--release-status", "pushed", "--json").returncode == 0

        # #2: open WITH [SYNC-POINT] (should be surfaced!)
        assert _run_cli(proj, "create", "--summary", "Open with handoff", "--description", "Paused early", "--status", "open", "--json").returncode == 0
        assert _run_cli(proj, "comment", "add", "2", "--sync-point", "--body", "Initial investigation done; Next: confirm schema.", "--json").returncode == 0

        # #3: plain open WITHOUT [SYNC-POINT] (should NOT clutter default resume briefing)
        assert _run_cli(proj, "create", "--summary", "Backlog item", "--description", "Queued for later", "--status", "open", "--json").returncode == 0

        # #4: blocked WITHOUT [SYNC-POINT] (active status -> surfaced as active_without_sync_point)
        assert _run_cli(proj, "create", "--summary", "Blocked migration", "--description", "Waiting on DBA", "--status", "blocked", "--json").returncode == 0

        # #5: closed WITH [SYNC-POINT] (hidden by default, shown with --all)
        assert _run_cli(proj, "create", "--summary", "Done task", "--description", "Finished", "--status", "closed", "--json").returncode == 0
        assert _run_cli(proj, "comment", "sync", "5", "--body", "Final handoff archived.", "--json").returncode == 0

        # CLI `resume --json` default
        res_cli = _run_cli(proj, "resume", "--json")
        assert res_cli.returncode == 0
        data = res_cli.json()
        assert data["ok"] is True
        assert data["total"] == 3
        assert data["with_sync_point"] == 2
        assert data["active_without_sync_point"] == 1
        nums = [it["number"] for it in data["items"]]
        assert nums == [1, 4, 2]
        assert data["items"][0]["latest_sync_point"]["display_id"] == "C-1"
        assert data["items"][0]["latest_sync_point"]["commit_sha"] == "a" * 40

        # CLI `resume --all --json` includes closed #5
        res_all = _run_cli(proj, "resume", "--all", "--json")
        assert res_all.returncode == 0
        assert [it["number"] for it in res_all.json()["items"]] == [1, 4, 2, 5]

        # CLI human output includes Status, C-1, and [SYNC-POINT] body
        res_human = _run_cli(proj, "resume", "--display", "ide")
        assert res_human.returncode == 0
        assert "#1 [in_progress]" in res_human.stdout
        assert "### [C-1]" in res_human.stdout
        assert "wire refresh middleware" in res_human.stdout

        # REST API parity (`GET /api/resume` + `/api/onboard/*`)
        app = create_app(proj / "itrack-issues")
        with TestClient(app, base_url="http://testserver") as client:
            r_api = client.get("/api/resume")
            assert r_api.status_code == 200
            assert [it["number"] for it in r_api.json()["items"]] == [1, 4, 2]

            r_ob_st = client.get("/api/onboard/status", params={"repo_path": str(proj)})
            assert r_ob_st.status_code == 200
            assert r_ob_st.json()["ok"] is True

            r_ob_inst = client.post("/api/onboard/install", json={"repo_path": str(proj)})
            assert r_ob_inst.status_code == 200
            assert r_ob_inst.json()["installed"] is True

            r_ob_rem = client.delete("/api/onboard", params={"repo_path": str(proj)})
            assert r_ob_rem.status_code == 200
            assert r_ob_rem.json()["installed"] is False

        # MCP parity
        manifest = get_mcp_tools_manifest()
        tool_names = {t["name"] for t in manifest["tools"]}
        for expected_tool in (
            "itrack_resume",
            "itrack_onboard_status",
            "itrack_onboard_install",
            "itrack_onboard_remove",
            "itrack_get_asset_meta",
        ):
            assert expected_tool in tool_names

        store = IssueStore(proj / "itrack-issues")
        try:
            mcp_res = _dispatch_tool(store, "itrack_resume", {})
            assert [it["number"] for it in mcp_res["items"]] == [1, 4, 2]
            mcp_ob = _dispatch_tool(store, "itrack_onboard_status", {"repo_path": str(proj)})
            assert mcp_ob["ok"] is True
        finally:
            store.close()


class TestMultiVCSTraceabilityAndAgentDiscretionV170:
    """Verify #16 (multi-VCS post-release extreme traceability) & #17 (full agent discretion over types/decomposition)."""

    def test_parse_and_derive_vcs_urls_for_github_gitlab_bitbucket_codeberg_and_self_hosted(self) -> None:
        sha = "c" * 40
        tag = "v2.3.0"

        # GitHub HTTPS & SSH
        assert parse_vcs_repo_url("https://github.com/ddastoor/itrack.git") == ("github", "https://github.com/ddastoor/itrack")
        assert derive_vcs_traceability_urls("git@github.com:ddastoor/itrack.git", commit_sha=sha, release_tag=tag) == (
            f"https://github.com/ddastoor/itrack/commit/{sha}",
            f"https://github.com/ddastoor/itrack/releases/tag/{tag}",
            "github",
        )

        # GitLab with nested subgroups & self-hosted gitlab.*
        assert parse_vcs_repo_url("git@gitlab.com:acme/platform/core-api.git") == (
            "gitlab",
            "https://gitlab.com/acme/platform/core-api",
        )
        assert derive_vcs_traceability_urls(
            "https://gitlab.corp.example.com/team/sub/service.git", commit_sha=sha, release_tag=tag
        ) == (
            f"https://gitlab.corp.example.com/team/sub/service/-/commit/{sha}",
            f"https://gitlab.corp.example.com/team/sub/service/-/releases/{tag}",
            "gitlab",
        )

        # Bitbucket
        assert derive_vcs_traceability_urls(
            "git@bitbucket.org:orgname/proj.git", commit_sha=sha, release_tag=tag
        ) == (
            f"https://bitbucket.org/orgname/proj/commits/{sha}",
            f"https://bitbucket.org/orgname/proj/src/{tag}",
            "bitbucket",
        )

        # Codeberg & self-hosted Gitea / Forgejo
        assert derive_vcs_traceability_urls(
            "https://codeberg.org/alice/tool.git", commit_sha=sha, release_tag=tag
        ) == (
            f"https://codeberg.org/alice/tool/commit/{sha}",
            f"https://codeberg.org/alice/tool/releases/tag/{tag}",
            "gitea",
        )
        assert derive_vcs_traceability_urls(
            "https://gitea.internal/dev/repo.git", commit_sha=sha, release_tag=tag
        ) == (
            f"https://gitea.internal/dev/repo/commit/{sha}",
            f"https://gitea.internal/dev/repo/releases/tag/{tag}",
            "gitea",
        )

        # Unrecognized / local path returns (None, None, None)
        assert parse_vcs_repo_url("/srv/git/local.git") == (None, None)
        assert derive_vcs_traceability_urls("/srv/git/local.git", commit_sha=sha, release_tag=tag) == (None, None, None)

    def test_auto_git_and_api_derive_gitlab_release_and_commit_urls_and_preserve_custom_url(
        self, tmp_path: Path
    ) -> None:
        repo = tmp_path / "gitlab_repo"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=str(repo), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=str(repo), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Dev"], cwd=str(repo), check=True, capture_output=True)
        subprocess.run(
            ["git", "remote", "add", "origin", "git@gitlab.com:acme/platform/app.git"],
            cwd=str(repo),
            check=True,
            capture_output=True,
        )
        (repo / "app.py").write_text("print('ok')\n", encoding="utf-8")
        subprocess.run(["git", "add", "app.py"], cwd=str(repo), check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "Initial release"], cwd=str(repo), check=True, capture_output=True)
        subprocess.run(["git", "tag", "v2.3.0"], cwd=str(repo), check=True, capture_output=True)

        head = inspect_git_head(repo)
        assert head["available"] is True
        assert head["vcs_provider"] == "gitlab"
        assert head["repo_web_url"] == "https://gitlab.com/acme/platform/app"
        assert head["commit_url"] == f"https://gitlab.com/acme/platform/app/-/commit/{head['commit_sha']}"
        assert head["release_url"] == "https://gitlab.com/acme/platform/app/-/releases/v2.3.0"

        assert _run_cli(repo, "--init", "--json").returncode == 0
        assert _run_cli(repo, "create", "--summary", "Ship v2.3.0", "--description", "Release ticket", "--json").returncode == 0

        cmt_gl = _run_cli(
            repo,
            "comment",
            "add",
            "1",
            "--auto-git",
            "--repo",
            str(repo),
            "--release-status",
            "released",
            "--body",
            "Shipped in GitLab v2.3.0.",
            "--json",
        )
        assert cmt_gl.returncode == 0
        gl_json = cmt_gl.json()
        assert gl_json["release_tag"] == "v2.3.0"
        assert gl_json["release_status"] == "released"
        assert gl_json["commit_url"] == f"https://gitlab.com/acme/platform/app/-/commit/{head['commit_sha']}"
        assert gl_json["release_url"] == "https://gitlab.com/acme/platform/app/-/releases/v2.3.0"

        # Explicit custom release URL overrides auto-derivation cleanly
        custom_url = "https://releases.internal.corp/app/v2.3.0"
        cmt_custom = _run_cli(
            repo,
            "comment",
            "add",
            "1",
            "--auto-git",
            "--repo",
            str(repo),
            "--release-tag",
            "v2.3.0",
            "--release-status",
            "released",
            "--release-url",
            custom_url,
            "--body",
            "Mirrored on internal release portal.",
            "--json",
        )
        assert cmt_custom.returncode == 0
        assert cmt_custom.json()["release_url"] == custom_url

    def test_self_learn_and_docs_enforce_post_release_traceability_and_full_agent_discretion(
        self, tmp_path: Path
    ) -> None:
        sl_res = _run_cli(tmp_path, "--self-learn", "--json")
        assert sl_res.returncode == 0
        payload = sl_res.json()
        rules = payload["rules"]
        prompt = payload["prompt"]

        # #16 post-release extreme traceability across GitHub, GitLab & any VCS
        assert "post_release_traceability" in rules
        assert "GitLab" in rules["post_release_traceability"]
        assert "--release-url" in rules["post_release_traceability"]
        assert "AFTER EVERY RELEASE" in prompt
        assert "GitLab" in prompt
        assert "Bitbucket" in prompt

        # #17 full agent discretion over issue types & epic/story/sub-issue/subtask decomposition
        assert "FULL DISCRETION" in rules["agile_hierarchy_mapping"]
        assert "subtask" in rules["agile_hierarchy_mapping"]
        assert "FULL AGENT DISCRETION OVER ISSUE TYPES & HIERARCHY BREAKDOWN" in prompt
        assert "Exercise Full Discretion Over Issue Types & Epic / Story / Sub-Issue / Subtask Decomposition" in prompt

        install_md = (REPO_ROOT / "INSTALLATION-INSTRUCTIONS.md").read_text(encoding="utf-8")
        assert "Full Discretion Over Type & Breakdown" in install_md
        assert "Post-Release Extreme Traceability" in install_md
        assert "GitLab" in install_md
