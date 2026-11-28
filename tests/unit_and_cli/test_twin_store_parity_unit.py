"""Unit & CLI tests verifying canonical twin-store normalizers and UI-vs-CLI parity contracts."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from itrack_core.exporter import export_issues, import_issues_json  # noqa: E402
from itrack_core.richtext import markdown_or_html_to_safe_html, sanitize_rich_html  # noqa: E402
from itrack_core.storage import IssueStore  # noqa: E402
from tests.parity_helpers import (  # noqa: E402
    assert_twin_stores_equal,
    canonicalize_html_for_parity,
    normalize_snapshot_for_reimport,
    snapshot_store,
)
from tests.unit_and_cli.conftest import CLIRunner  # noqa: E402


class TestCanonicalHtmlAndSnapshotNormalizer:
    """Verify deterministic canonical HTML and twin-store snapshot normalizers."""

    def test_canonicalize_html_normalizes_aliases_blocks_whitespace_and_assets(self) -> None:
        raw_ui = (
            '<div><b>Bold</b> <i>Italic</i> <strike>Strike</strike></div>'
            '<p><a href="https://example.com" target="_blank" rel="noopener noreferrer">Docs</a><br /></p>'
            '<blockquote>Quoted note</blockquote>'
            '<pre><code>x = 1</code></pre>'
            '<p><img src="/api/assets/uuid123.png" alt="Shot" data-asset-id="uuid123.png" /></p>'
        )
        raw_cli = (
            '<p><strong>Bold</strong> <em>Italic</em> <s>Strike</s></p>\n'
            '<p><a href="https://example.com">Docs</a></p>\n'
            '<blockquote>\n<p>Quoted note</p>\n</blockquote>\n'
            '<pre><code>x = 1\n</code></pre>\n'
            '<p><img src="/api/assets/uuid999.png" alt="Shot" data-asset-id="uuid999.png" /></p>\n'
        )
        ui_canon = canonicalize_html_for_parity(raw_ui, {"uuid123.png": "asset_001_abc.png"})
        cli_canon = canonicalize_html_for_parity(raw_cli, {"uuid999.png": "asset_001_abc.png"})
        assert ui_canon == cli_canon
        assert "<strong>Bold</strong>" in ui_canon
        assert "<em>Italic</em>" in ui_canon
        assert "<s>Strike</s>" in ui_canon
        assert 'target="_blank"' not in ui_canon
        assert 'src="/api/assets/asset_001_abc.png"' in ui_canon

    def test_richtext_sanitizes_aliases_and_strips_xss(self) -> None:
        dirty = (
            "<p><b>B</b> <i>I</i> <del>D</del> <strike>S</strike></p>"
            "<script>alert(1)</script>"
            '<img src="bad" onerror="alert(2)" />'
            '<a href="javascript:alert(3)">Bad</a>'
        )
        cleaned = sanitize_rich_html(dirty)
        assert "<strong>B</strong>" in cleaned
        assert "<em>I</em>" in cleaned
        assert "<s>D</s>" in cleaned
        assert "<s>S</s>" in cleaned
        assert "<script" not in cleaned.lower()
        assert "onerror" not in cleaned.lower()
        assert "javascript:" not in cleaned.lower()

        md_cleaned = markdown_or_html_to_safe_html("**B** *I* ~~S~~")
        assert "<strong>B</strong>" in md_cleaned
        assert "<em>I</em>" in md_cleaned
        assert "<s>S</s>" in md_cleaned

    def test_snapshot_store_and_reimport_normalization(self, tmp_path: Path, png_bytes: bytes) -> None:
        dir_a = tmp_path / "store_a"
        dir_b = tmp_path / "store_b"
        for d in (dir_a, dir_b):
            s = IssueStore(d)
            try:
                s.create_label("urgent", color="#ef4444")
                i1 = s.create_issue("First", "<p>Body</p>", labels=["urgent"])
                s.add_attachment(i1["number"], png_bytes, "shot.png", description="Screenshot")
                s.close_issue(i1["number"])
            finally:
                s.close()

        snap_a, snap_b = assert_twin_stores_equal(dir_a, dir_b, step="identical-seed")
        assert snap_a["issues"][0]["closed_at"] == "<TS>"
        assert snap_a["labels"][0]["color"] == "#ef4444"
        assert normalize_snapshot_for_reimport(snap_a) == normalize_snapshot_for_reimport(snap_b)


class TestCLIVsUIParityContractAlignment:
    """Verify every documented UI-vs-CLI parity contract in change-code-plan.md."""

    def test_cli_create_default_reporter_actor_and_image_url_default_alt(
        self, tmp_path: Path, sample_png_file: Path
    ) -> None:
        cli = CLIRunner(tmp_path / "cli_store")

        # 1. Omitted reporter & omitted --actor -> reporter=None, actor="anonymous"
        i1 = cli.run_json("create", "--summary", "No reporter", "--description", "<p>Body</p>")
        assert i1["reporter"] is None
        assert i1["activity"][0]["actor"] == "anonymous"

        # 2. Explicit --reporter bob, omitted --actor -> reporter="bob", actor="bob"
        i2 = cli.run_json(
            "create",
            "--summary",
            "Explicit reporter",
            "--description",
            "<p>Body</p>",
            "--reporter",
            "bob",
            "--image-url",
            "https://example.com/pic.png",
        )
        assert i2["reporter"] == "bob"
        assert i2["activity"][0]["actor"] == "bob"
        assert i2["description_images"][0]["alt"] == ""

        # 3. Explicit --actor overrides activity actor even when --reporter is set
        i3 = cli.run_json(
            "--actor",
            "bot_ci",
            "create",
            "--summary",
            "Explicit actor",
            "--description",
            "<p>Body</p>",
            "--reporter",
            "bob",
            "--image",
            str(sample_png_file),
        )
        assert i3["reporter"] == "bob"
        assert i3["activity"][0]["actor"] == "bot_ci"
        assert i3["description_images"][0]["alt"] == sample_png_file.name

    def test_cli_clone_preserves_source_reporter_including_none(self, tmp_path: Path) -> None:
        cli = CLIRunner(tmp_path / "clone_store")
        cli.run_json("create", "--summary", "Source None", "--description", "<p>A</p>")
        cli.run_json("create", "--summary", "Source Alice", "--description", "<p>B</p>", "--reporter", "alice")

        c1 = cli.run_json("clone", "1")
        assert c1["reporter"] is None
        assert c1["cloned_from"] == 1

        c2 = cli.run_json("clone", "2")
        assert c2["reporter"] == "alice"
        assert c2["cloned_from"] == 2

        c3 = cli.run_json("--actor", "cloner", "clone", "2")
        assert c3["reporter"] == "cloner"
        assert c3["activity"][0]["actor"] == "cloner"

    def test_cli_attachment_only_comment_edit_sets_is_edited_and_activity_order(
        self, tmp_path: Path, sample_png_file: Path
    ) -> None:
        doc = tmp_path / "note.txt"
        doc.write_text("attachment-only edit note", encoding="utf-8")

        cli = CLIRunner(tmp_path / "cmt_store")
        cli.run_json("create", "--summary", "Host", "--description", "<p>Body</p>")
        cmt = cli.run_json("comment", "add", "1", "--body", "<p>Initial</p>", "--attach", str(sample_png_file))
        att_id = cmt["attachments"][0]["id"]

        edited = cli.run_json(
            "comment",
            "edit",
            "1",
            str(cmt["id"]),
            "--remove-attachment",
            str(att_id),
            "--attach",
            str(doc),
        )
        assert edited["is_edited"] is True
        assert [a["filename"] for a in edited["attachments"]] == ["note.txt"]
        ev_types = [ev["event_type"] for ev in cli.run_json("history", "1")["activity"]]
        idx_edit = ev_types.index("comment_edited")
        idx_rem = [i for i, e in enumerate(ev_types) if e == "attachment_removed"][-1]
        idx_add = [i for i, e in enumerate(ev_types) if e == "attachment_added"][-1]
        assert idx_edit < idx_rem < idx_add

    def test_label_sorting_in_update_and_bulk_activity_changes(self, tmp_path: Path) -> None:
        store = IssueStore(tmp_path / "lbl_sort")
        try:
            i1 = store.create_issue("S1", "<p>B1</p>", labels=["beta", "alpha"])
            upd = store.update_issue(i1["number"], set_labels=["zebra", "Alpha", "middle"], actor="tester")
            lbl_change = [c for c in upd["activity"][-1]["changes"] if c["field"] == "labels"][0]
            assert lbl_change["old"] == ["alpha", "beta"]
            assert lbl_change["new"] == ["Alpha", "middle", "zebra"]

            # No-op reorder must not log spurious change
            before_cnt = len(store.get_issue(i1["number"])["activity"])
            store.update_issue(i1["number"], set_labels=["middle", "zebra", "Alpha"], actor="tester")
            assert len(store.get_issue(i1["number"])["activity"]) == before_cnt

            store.bulk_update([i1["number"]], set_labels=["zeta", "beta"], actor="tester")
            bulk_change = [c for c in store.get_issue(i1["number"])["activity"][-1]["changes"] if c["field"] == "labels"][0]
            assert bulk_change["new"] == ["beta", "zeta"]
        finally:
            store.close()

    def test_cli_export_exclude_archived_and_json_reimport_colors_and_reverse_clone(
        self, tmp_path: Path
    ) -> None:
        src_dir = tmp_path / "src_store"
        cli = CLIRunner(src_dir)
        cli.run_json("label", "create", "custom_purple", "--color", "#9333ea")
        cli.run_json("create", "--summary", "Original Issue", "--description", "<p>Orig</p>", "--label", "custom_purple")
        cli.run_json("clone", "1")
        cli.run_json("create", "--summary", "Archived Issue", "--description", "<p>Arch</p>")
        cli.run_json("archive", "3")

        # --exclude-archived rejects conflicting flags
        assert cli.run("export", "--exclude-archived", "--include-archived", "--json").returncode == 1
        assert cli.run("export", "--exclude-archived", "--archived-only", "--json").returncode == 1

        # --exclude-archived exports only #1 and #2
        excl = json.loads(cli.run_ok("export", "--format", "json", "--exclude-archived").stdout)
        assert excl["count"] == 2
        assert [i["number"] for i in excl["issues"]] == [1, 2]
        assert {"name": "custom_purple", "color": "#9333ea"} in excl["labels"]

        # Export descending (#2 clone before #1 source) and import into fresh store
        desc_path = tmp_path / "desc_export.json"
        cli.run_ok(
            "export",
            "--format",
            "json",
            "--exclude-archived",
            "--sort-by",
            "number",
            "--sort-order",
            "desc",
            "--output",
            str(desc_path),
        )
        desc_payload = json.loads(desc_path.read_text(encoding="utf-8"))
        assert [i["number"] for i in desc_payload["issues"]] == [2, 1]

        reimport_dir = tmp_path / "reimport_store"
        re_cli = CLIRunner(reimport_dir)
        imp = re_cli.run_json("import", str(desc_path))
        assert imp["imported_count"] == 2

        # Clone (#2 in source) became #1 in reimport; Source (#1 in source) became #2 in reimport
        re_clone = re_cli.run_json("show", "1")
        re_src = re_cli.run_json("show", "2")
        assert re_clone["cloned_from"] == 2
        assert re_src["reporter"] is None
        lbls = {l["name"]: l["color"] for l in re_cli.run_json("label", "list")["labels"]}
        assert lbls["custom_purple"] == "#9333ea"

        # Full export/import preserves exact store semantics via snapshot_store
        full_path = tmp_path / "full_export.json"
        cli.run_ok("export", "--format", "json", "--output", str(full_path))
        full_reimport = tmp_path / "full_reimport"
        CLIRunner(full_reimport).run_json("import", str(full_path))
        assert normalize_snapshot_for_reimport(snapshot_store(full_reimport)) == normalize_snapshot_for_reimport(
            snapshot_store(src_dir)
        )
