"""Self-contained air-gapped offline SPA Web UI for iTrack with full data-testid coverage."""

from __future__ import annotations

_SPA_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>iTrack — Issue Tracker</title>
<style>
  :root {
    --bg: #f4f6f9;
    --surface: #ffffff;
    --surface-muted: #f8fafc;
    --border: #d8dee9;
    --text: #1e293b;
    --muted: #475569;
    --primary: #2563eb;
    --primary-hover: #1d4ed8;
    --danger: #dc2626;
    --danger-hover: #b91c1c;
    --success: #16a34a;
    --warning: #d97706;
    --radius: 8px;
    --shadow: 0 2px 10px rgba(15, 23, 42, 0.08);
    --font: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: var(--font);
    background: var(--bg);
    color: var(--text);
    line-height: 1.5;
  }
  .hidden { display: none !important; }
  .app-header {
    background: #0f172a;
    color: #f8fafc;
    padding: 12px 20px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    flex-wrap: wrap;
    position: sticky;
    top: 0;
    z-index: 40;
  }
  .brand {
    font-weight: 700;
    font-size: 18px;
    letter-spacing: -0.02em;
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .nav-group, .header-actions {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }
  .btn {
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--text);
    padding: 6px 12px;
    border-radius: 6px;
    font-size: 13px;
    font-weight: 500;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  .btn:hover:not(:disabled) { background: #f1f5f9; }
  .btn:disabled { opacity: 0.45; cursor: not-allowed; }
  .btn-primary {
    background: var(--primary);
    border-color: var(--primary);
    color: #fff;
  }
  .btn-primary:hover:not(:disabled) { background: var(--primary-hover); }
  .btn-danger {
    background: var(--danger);
    border-color: var(--danger);
    color: #fff;
  }
  .btn-danger:hover:not(:disabled) { background: var(--danger-hover); }
  .btn-nav {
    background: #1e293b;
    border-color: #334155;
    color: #e2e8f0;
  }
  .btn-nav:hover:not(:disabled) { background: #334155; }
  .btn-sm { padding: 4px 8px; font-size: 12px; }

  .jump-box { display: flex; align-items: center; gap: 4px; }
  .jump-box input {
    width: 90px;
    padding: 5px 8px;
    border-radius: 6px;
    border: 1px solid #334155;
    background: #1e293b;
    color: #f8fafc;
    font-size: 13px;
  }

  .container {
    max-width: 1320px;
    margin: 18px auto;
    padding: 0 18px 40px;
  }
  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    box-shadow: var(--shadow);
    padding: 16px;
    margin-bottom: 16px;
  }
  .error-banner {
    background: #fef2f2;
    border: 1px solid #fecaca;
    color: #991b1b;
    padding: 10px 14px;
    border-radius: 6px;
    margin-bottom: 14px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    font-size: 13px;
  }
  .success-banner {
    background: #f0fdf4;
    border: 1px solid #bbf7d0;
    color: #166534;
    padding: 10px 14px;
    border-radius: 6px;
    margin-top: 10px;
    font-size: 13px;
  }

  input[type="text"], input[type="date"], input[type="number"], input[type="color"], select, textarea {
    font-family: var(--font);
    font-size: 13px;
    padding: 6px 9px;
    border: 1px solid var(--border);
    border-radius: 6px;
    background: #fff;
    color: var(--text);
  }
  textarea.single-line-textarea {
    resize: none;
    overflow: hidden;
    height: 34px;
    line-height: 20px;
    width: 100%;
  }

  .search-row {
    display: flex;
    gap: 8px;
    margin-bottom: 12px;
    flex-wrap: wrap;
    align-items: center;
  }
  .search-row input { flex: 1; min-width: 240px; }

  .filters-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(165px, 1fr));
    gap: 10px;
    align-items: end;
  }
  .field-group { display: flex; flex-direction: column; gap: 4px; }
  .field-group label { font-size: 11px; font-weight: 600; color: var(--muted); text-transform: uppercase; }
  .filter-actions {
    display: flex;
    gap: 8px;
    align-items: center;
    flex-wrap: wrap;
    margin-top: 12px;
    padding-top: 10px;
    border-top: 1px solid var(--border);
  }

  .bulk-bar {
    background: #eff6ff;
    border: 1px solid #bfdbfe;
    padding: 10px 12px;
    border-radius: 6px;
    margin-bottom: 12px;
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
  }

  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { padding: 10px 8px; border-bottom: 1px solid var(--border); text-align: left; vertical-align: middle; }
  th { font-size: 12px; font-weight: 600; color: var(--muted); background: var(--surface-muted); }
  tr:hover td { background: #f8fafc; }
  .clickable-link {
    color: var(--primary);
    cursor: pointer;
    font-weight: 600;
    text-decoration: none;
  }
  .clickable-link:hover { text-decoration: underline; }

  .badge {
    display: inline-block;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 600;
    background: #e2e8f0;
    color: #334155;
  }
  .status-open { background: #dbeafe; color: #1e40af; }
  .status-in_progress { background: #fef3c7; color: #92400e; }
  .status-in_review { background: #e0e7ff; color: #3730a3; }
  .status-blocked { background: #fee2e2; color: #991b1b; }
  .status-on_hold { background: #ffedd5; color: #9a3412; }
  .status-resolved { background: #dcfce7; color: #166534; }
  .status-closed { background: #e2e8f0; color: #475569; }
  .status-canceled { background: #f3f4f6; color: #4b5563; text-decoration: line-through; }
  .priority-low { background: #f1f5f9; color: #475569; }
  .priority-medium { background: #e0f2fe; color: #0369a1; }
  .priority-high { background: #ffedd5; color: #c2410c; }
  .priority-critical { background: #fee2e2; color: #991b1b; }
  .type-bug { background: #fee2e2; color: #991b1b; }
  .type-feature { background: #e0e7ff; color: #3730a3; }
  .type-task { background: #f1f5f9; color: #334155; }
  .type-improvement { background: #ecfeff; color: #0e7490; }
  .type-todo { background: #f3e8ff; color: #6b21a8; }
  .type-epic { background: #ede9fe; color: #5b21b6; }
  .type-story { background: #dcfce7; color: #15803d; }
  .type-subtask { background: #fef9c3; color: #854d0e; }
  .badge-sync { background: #fef3c7; color: #92400e; border: 1px solid #f59e0b; }
  .label-chip {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 600;
    background: #e0e7ff;
    color: #1e3a8a;
    margin: 1px 3px 1px 0;
  }
  .chip-remove {
    border: none;
    background: transparent;
    cursor: pointer;
    font-weight: 700;
    color: inherit;
    padding: 0 2px;
  }

  .pagination-bar {
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 10px;
    margin-top: 14px;
    padding-top: 12px;
    border-top: 1px solid var(--border);
    font-size: 13px;
  }
  .pagination-controls { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }

  /* Rich Text Editor */
  .rt-container {
    border: 1px solid var(--border);
    border-radius: 6px;
    background: #fff;
    overflow: hidden;
  }
  .rt-toolbar {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    padding: 6px 8px;
    background: var(--surface-muted);
    border-bottom: 1px solid var(--border);
    align-items: center;
  }
  .rt-toolbar .btn { padding: 3px 7px; font-size: 12px; }
  .rt-toolbar select { padding: 3px 6px; font-size: 12px; }
  .rt-popover {
    padding: 8px 10px;
    background: #f1f5f9;
    border-bottom: 1px solid var(--border);
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    align-items: center;
  }
  .rt-editor {
    min-height: 120px;
    padding: 10px 12px;
    outline: none;
    font-size: 14px;
  }
  .rt-editor img, .rich-rendered img {
    max-width: 100%;
    max-height: 360px;
    border-radius: 4px;
    border: 1px solid var(--border);
    margin: 4px 0;
  }
  .rt-editor pre, .rich-rendered pre {
    background: #0f172a;
    color: #e2e8f0;
    padding: 10px;
    border-radius: 6px;
    overflow-x: auto;
    font-family: var(--mono);
  }
  .rt-editor code, .rich-rendered code {
    background: #f1f5f9;
    padding: 1px 4px;
    border-radius: 4px;
    font-family: var(--mono);
    font-size: 12px;
  }
  .rt-editor pre code, .rich-rendered pre code {
    background: transparent;
    padding: 0;
    color: inherit;
  }
  .rt-editor blockquote, .rich-rendered blockquote {
    border-left: 3px solid var(--primary);
    margin: 6px 0;
    padding-left: 10px;
    color: var(--muted);
  }
  .rt-html-input {
    width: 100%;
    min-height: 120px;
    border: none;
    border-top: 1px solid var(--border);
    border-radius: 0;
    font-family: var(--mono);
    font-size: 12px;
    padding: 10px;
  }

  /* Modal */
  .modal-backdrop {
    position: fixed;
    inset: 0;
    background: rgba(15, 23, 42, 0.55);
    display: flex;
    align-items: flex-start;
    justify-content: center;
    padding: 28px 16px;
    overflow-y: auto;
    z-index: 100;
  }
  .modal-card {
    background: var(--surface);
    border-radius: 10px;
    width: 100%;
    max-width: 820px;
    padding: 20px;
    box-shadow: 0 20px 50px rgba(15, 23, 42, 0.25);
  }
  .modal-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 14px;
  }
  .modal-header h2 { margin: 0; font-size: 18px; }
  .form-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
    gap: 10px;
    margin: 10px 0;
  }
  .modal-footer {
    display: flex;
    justify-content: flex-end;
    gap: 8px;
    margin-top: 16px;
  }

  /* Detail View */
  .detail-header {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 12px;
    flex-wrap: wrap;
    margin-bottom: 12px;
  }
  .detail-actions { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
  .meta-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
    gap: 10px;
    padding: 12px;
    background: var(--surface-muted);
    border: 1px solid var(--border);
    border-radius: 6px;
    margin: 12px 0;
    font-size: 13px;
  }
  .comment-card {
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 12px;
    margin-bottom: 10px;
    background: #fff;
  }
  .comment-card.comment-sync {
    border-color: #f59e0b;
    background: #fffbeb;
  }
  .comment-card.comment-highlight {
    border-color: var(--primary);
    box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.25);
  }
  .comment-uid-badge {
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-weight: 700;
    background: var(--surface-muted);
    color: var(--primary);
    border: 1px solid var(--border);
  }
  .trace-row {
    display: flex;
    gap: 6px;
    align-items: center;
    flex-wrap: wrap;
    margin: 6px 0 8px;
    padding: 5px 8px;
    border-radius: 5px;
    background: var(--surface-muted);
    border: 1px solid var(--border);
    font-size: 12px;
  }
  .trace-status-released { background: #dcfce7; color: #166534; }
  .trace-status-tagged { background: #dbeafe; color: #1e40af; }
  .trace-status-pushed { background: #ede9fe; color: #5b21b6; }
  .trace-status-local_only { background: #f3f4f6; color: #374151; }
  .sync-banner {
    background: #fffbeb;
    border: 1px solid #f59e0b;
    border-radius: 6px;
    padding: 10px 12px;
    margin: 12px 0;
  }
  .sync-banner-head {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
    font-size: 12px;
    color: #92400e;
    margin-bottom: 6px;
  }
  .sync-banner-body { font-size: 13px; }
  .comment-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
    font-size: 12px;
    color: var(--muted);
    margin-bottom: 8px;
  }
  .activity-row {
    padding: 7px 10px;
    border-bottom: 1px solid var(--border);
    font-size: 12px;
  }
  .rel-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 6px 10px;
    border: 1px solid var(--border);
    border-radius: 6px;
    margin-bottom: 6px;
    font-size: 13px;
  }
  .feature-card {
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 10px 12px;
    margin-bottom: 8px;
    background: var(--surface-muted);
  }
  .mono { font-family: var(--mono); font-size: 12px; }
  :root[data-theme="dark"] {
    --bg: #0b1120;
    --surface: #111827;
    --surface-muted: #1e293b;
    --border: #334155;
    --text: #e2e8f0;
    --muted: #94a3b8;
    --primary: #2563eb;
    --primary-hover: #1d4ed8;
    --danger: #dc2626;
    --danger-hover: #b91c1c;
    --shadow: 0 2px 12px rgba(0, 0, 0, 0.35);
  }
  :root[data-theme="dark"] a { color: #93c5fd; }
  :root[data-theme="dark"] .clickable-link { color: #60a5fa; }
  :root[data-theme="dark"] .comment-uid-badge { color: #93c5fd; background: #1e293b; border-color: #3b82f6; }
  :root[data-theme="dark"] .sync-banner,
  :root[data-theme="dark"] .comment-card.comment-sync { background: #29200b; border-color: #d97706; color: #fef3c7; }
  :root[data-theme="dark"] .bulk-bar { background: #172554; border-color: #1d4ed8; color: #eff6ff; }
  :root[data-theme="dark"] .error-banner { background: #450a0a; border-color: #b91c1c; color: #fecaca; }
  :root[data-theme="dark"] .success-banner { background: #052e16; border-color: #15803d; color: #bbf7d0; }
  :root[data-theme="dark"] .app-header { background: #020617; border-bottom: 1px solid var(--border); }
  :root[data-theme="dark"] input, :root[data-theme="dark"] select, :root[data-theme="dark"] textarea {
    background: #0f172a; color: var(--text); border-color: var(--border);
  }
  :root[data-theme="dark"] tr:hover { background: #1e293b; }
  .live-pill {
    display: inline-flex; align-items: center; gap: 5px;
    font-size: 11px; padding: 3px 8px; border-radius: 999px;
    background: #1e293b; color: #cbd5e1; border: 1px solid #334155;
  }
  .live-pill[data-state="connected"] { color: #86efac; border-color: #166534; }
  .live-pill[data-state="disconnected"] { color: #fca5a5; border-color: #991b1b; }
  .saved-views-bar {
    display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
    margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--border);
  }
  .view-chip {
    display: inline-flex; align-items: center; gap: 4px; padding: 3px 8px;
    border-radius: 999px; border: 1px solid var(--border); background: var(--surface-muted);
    font-size: 12px; cursor: pointer;
  }
  .row-active { outline: 2px solid var(--primary); outline-offset: -2px; }
  .badge-ready { background: #dcfce7; color: #166534; }
  .board-columns {
    display: grid; grid-auto-flow: column; grid-auto-columns: minmax(200px, 1fr); gap: 12px; overflow-x: auto; padding-bottom: 6px;
  }
  .board-col {
    background: var(--surface-muted); border: 1px solid var(--border); border-radius: var(--radius);
    padding: 10px; min-height: 220px; display: flex; flex-direction: column; gap: 8px;
  }
  .board-col-header {
    display: flex; justify-content: space-between; align-items: center; font-weight: 700; font-size: 13px;
  }
  .board-card {
    background: var(--surface); border: 1px solid var(--border); border-radius: 6px;
    padding: 9px; box-shadow: var(--shadow); cursor: grab; display: flex; flex-direction: column; gap: 6px;
  }
  .board-swimlane { margin-bottom: 16px; border: 1px solid var(--border); border-radius: var(--radius); padding: 10px; background: var(--surface); }
  .progress-track { width: 100%; height: 8px; background: var(--border); border-radius: 999px; overflow: hidden; margin: 6px 0; }
  .progress-fill { height: 100%; background: var(--success); transition: width 0.2s ease; }
  .stats-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(155px, 1fr)); gap: 10px; margin-bottom: 16px; }
  .stat-card { background: var(--surface-muted); border: 1px solid var(--border); border-radius: var(--radius); padding: 12px; }
  .stat-val { font-size: 22px; font-weight: 700; margin-top: 4px; }
  .bar-row { display: grid; grid-template-columns: 110px 1fr 48px; gap: 8px; align-items: center; margin: 5px 0; font-size: 12px; }
  .bar-track { height: 10px; background: var(--border); border-radius: 999px; overflow: hidden; }
  .bar-fill { height: 100%; background: var(--primary); }
  .dag-wrap { border: 1px solid var(--border); border-radius: 6px; padding: 10px; overflow-x: auto; background: var(--surface-muted); }
  .palette-results { max-height: 320px; overflow-y: auto; margin-top: 10px; display: flex; flex-direction: column; gap: 6px; }
  .palette-item {
    text-align: left; width: 100%; padding: 8px 10px; border: 1px solid var(--border);
    border-radius: 6px; background: var(--surface-muted); color: var(--text); cursor: pointer;
    display: flex; justify-content: space-between; align-items: center;
  }
  .palette-item:hover { border-color: var(--primary); }
  .rich-rendered img { cursor: zoom-in; border-radius: 6px; border: 1px solid var(--border); transition: opacity 0.12s ease; }
  .rich-rendered img:hover { opacity: 0.9; }
  .lightbox-card { max-width: 92vw; width: auto; max-height: 90vh; display: flex; flex-direction: column; gap: 10px; }
  .lightbox-img-wrap { display: flex; justify-content: center; align-items: center; overflow: auto; max-height: 70vh; background: var(--surface-muted); border: 1px solid var(--border); border-radius: 6px; padding: 8px; }
  .lightbox-img { max-width: 86vw; max-height: 66vh; object-fit: contain; border-radius: 4px; }
  .resume-summary-grid { display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 12px; }
  .resume-stat-pill { padding: 6px 10px; border-radius: 6px; border: 1px solid var(--border); background: var(--surface-muted); font-size: 13px; }
  .resume-card { border: 1px solid var(--border); border-radius: 8px; padding: 12px; margin-bottom: 12px; background: var(--surface); }
  .resume-card-header { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; flex-wrap: wrap; margin-bottom: 8px; }
  .onboard-snippet { margin: 8px 0 0; padding: 10px; border-radius: 6px; border: 1px solid var(--border); background: var(--surface-muted); font-family: var(--mono); font-size: 12px; overflow-x: auto; white-space: pre-wrap; max-height: 220px; }
  .ops-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 14px; }
  .ops-card { border: 1px solid var(--border); border-radius: 8px; padding: 14px; background: var(--surface); display: flex; flex-direction: column; gap: 8px; }
  .ops-card h3 { margin: 0; font-size: 15px; display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .tag-chip { display: inline-flex; align-items: center; gap: 4px; padding: 2px 7px; border-radius: 999px; font-size: 11px; font-weight: 600; background: var(--surface-muted); border: 1px solid var(--border); color: var(--text); }
  .tag-chip-decision { background: #1d4ed8; color: #fff; border-color: #1d4ed8; }
  .tag-chip-caveat { background: #b45309; color: #fff; border-color: #b45309; }
  .tag-chip-blocker { background: #b91c1c; color: #fff; border-color: #b91c1c; }
  .tag-chip-release { background: #0f766e; color: #fff; border-color: #0f766e; }
  .tag-chip-verification { background: #15803d; color: #fff; border-color: #15803d; }
  .tag-chip-review { background: #6d28d9; color: #fff; border-color: #6d28d9; }
  .scope-pill { display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px; border-radius: 4px; font-family: var(--mono); font-size: 12px; background: var(--surface-muted); border: 1px solid var(--border); margin: 2px 4px 2px 0; }
  .compare-stage { position: relative; display: inline-block; max-width: 84vw; max-height: 62vh; overflow: hidden; border: 1px solid var(--border); border-radius: 6px; user-select: none; }
  .compare-stage img { display: block; max-width: 84vw; max-height: 62vh; object-fit: contain; }
  .compare-after-layer { position: absolute; inset: 0; overflow: hidden; pointer-events: none; }
  .compare-divider { position: absolute; top: 0; bottom: 0; width: 2px; background: #2563eb; box-shadow: 0 0 0 1px #fff; pointer-events: none; }
  .compare-side-by-side { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; width: 100%; }
  .compare-side-by-side figure { margin: 0; text-align: center; }
  .compare-side-by-side img { max-width: 100%; max-height: 58vh; object-fit: contain; border: 1px solid var(--border); border-radius: 4px; }
  .badge-type-repo, .type-repo { background: #0f766e; color: #fff; }
  .search-mark { background: #fde047; color: #111827; padding: 0 2px; border-radius: 3px; font-weight: 600; }
  [data-theme="dark"] .search-mark { background: #a16207; color: #fff; }
  .search-controls-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: 10px; }
  .search-chip-row { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-top: 8px; }
  .search-chip {
    border: 1px solid var(--border); background: var(--surface); color: var(--text);
    border-radius: 999px; padding: 3px 10px; font-size: 12px; cursor: pointer;
  }
  .search-chip:hover { border-color: var(--primary); }
  .search-chip.active { background: var(--primary); color: #fff; border-color: var(--primary); }
  .search-facets-bar { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; padding: 8px 10px; border: 1px solid var(--border); border-radius: 8px; background: var(--bg); }
  .did-you-mean-bar { margin-top: 10px; padding: 10px 12px; border: 1px solid #f59e0b; border-radius: 8px; background: rgba(245, 158, 11, 0.1); display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .search-hit-card { border: 1px solid var(--border); border-radius: 8px; padding: 12px; margin-top: 10px; background: var(--surface); transition: border-color .15s; }
  .search-hit-card:hover { border-color: var(--primary); }
  .search-snippet { font-size: 13px; color: var(--text); margin-top: 6px; padding: 6px 8px; border-left: 3px solid var(--primary); background: var(--bg); border-radius: 4px; word-break: break-word; }
  .palette-snippet { display: block; font-size: 11px; color: var(--muted); margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .inbox-badge-pill { display: inline-flex; align-items: center; justify-content: center; min-width: 18px; height: 18px; padding: 0 5px; margin-left: 4px; border-radius: 999px; background: #dc2626; color: #fff; font-size: 11px; font-weight: 700; line-height: 1; }
  .inbox-item-card { border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; margin-bottom: 8px; background: var(--surface); display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; }
  .inbox-item-card:hover { border-color: var(--primary); }
  .inline-cell-wrap { display: inline-flex; align-items: center; gap: 4px; flex-wrap: nowrap; }
  .inline-quick-select { width: auto; max-width: 92px; padding: 2px 4px; font-size: 11px; border: 1px solid var(--border); border-radius: 4px; background: var(--surface); color: var(--text); cursor: pointer; }
  .inline-edit-btn { border: 1px solid transparent; background: transparent; color: var(--muted); cursor: pointer; padding: 1px 4px; font-size: 11px; border-radius: 4px; line-height: 1.2; }
  .inline-edit-btn:hover { border-color: var(--border); color: var(--text); background: var(--surface-muted); }
  .board-col.drag-over { outline: 2px dashed var(--primary); background: var(--surface-muted); }
  .conflict-banner { border: 1px solid #d97706; background: #fef3c7; color: #92400e; border-radius: 8px; padding: 10px 12px; margin-top: 10px; display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; font-size: 13px; }
  body[data-theme="dark"] .conflict-banner { background: #451a03; color: #fde68a; border-color: #d97706; }
  .cp-chain { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; margin-top: 4px; }
  .cp-node { display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px; border-radius: 6px; border: 1px solid var(--border); background: var(--surface-muted); font-size: 12px; }
</style>
</head>
<body>
  <header class="app-header" data-testid="app-header">
    <div class="brand">
      <span>iTrack</span>
      <div class="nav-group">
        <button class="btn btn-nav" data-testid="nav-issues">Issues</button>
        <button class="btn btn-nav" data-testid="nav-inbox">Inbox <span class="inbox-badge-pill hidden" data-testid="nav-inbox-badge">0</span></button>
        <button class="btn btn-nav" data-testid="nav-search">Search</button>
        <button class="btn btn-nav" data-testid="nav-board">Board</button>
        <button class="btn btn-nav" data-testid="nav-comments">Comments</button>
        <button class="btn btn-nav" data-testid="nav-resume">Resume</button>
        <button class="btn btn-nav" data-testid="nav-stats">Stats</button>
        <button class="btn btn-nav" data-testid="nav-ops">Ops</button>
        <button class="btn btn-nav" data-testid="nav-labels">Labels</button>
        <button class="btn btn-nav" data-testid="nav-export-import">Export / Import</button>
        <button class="btn btn-nav" data-testid="nav-features">Features / Help</button>
      </div>
    </div>
    <div class="header-actions">
      <span class="live-pill" data-testid="live-sync-status" data-state="connecting">Live: connecting</span>
      <button class="btn btn-nav" data-testid="btn-open-command-palette" title="Command Palette (Ctrl/Cmd+K)">Cmd+K</button>
      <button class="btn btn-nav" data-testid="btn-theme-toggle" title="Toggle Dark/Light Theme">Theme</button>
      <button class="btn btn-nav" data-testid="btn-git-sync-header" title="Scan Git Commits">Git Sync</button>
      <button class="btn btn-nav" data-testid="btn-claim-next" title="Claim Top Ready Issue">Claim Next</button>
      <div class="jump-box">
        <input type="text" data-testid="issue-jump-input" placeholder="#1 or C-1" aria-label="Jump to issue number or comment ID" />
        <button class="btn btn-nav" data-testid="btn-issue-jump">Go</button>
      </div>
      <button class="btn" data-testid="btn-new-todo" style="background:#7c3aed; color:#fff;">+ Todo</button>
      <button class="btn btn-primary" data-testid="btn-new-issue">+ New Issue</button>
    </div>
  </header>

  <main class="container">
    <div class="error-banner hidden" data-testid="global-error-banner">
      <span id="global-error-text"></span>
      <button class="btn btn-sm" id="btn-dismiss-global-error">Dismiss</button>
    </div>

    <div class="error-banner hidden" data-testid="issue-not-found-error">
      <span id="issue-not-found-text"></span>
      <button class="btn btn-sm" id="btn-dismiss-not-found">Dismiss</button>
    </div>

    <!-- LIST VIEW -->
    <section id="list-view">
      <div class="card">
        <div class="search-row">
          <input type="text" data-testid="search-input" placeholder='Search text or DSL: status:open type:bug tag:decision "exact phrase" -label:wontfix...' />
          <button class="btn btn-primary" data-testid="btn-search-submit">Search</button>
          <button class="btn" data-testid="btn-deep-search" title="Open in Unified Search with snippets, facets, regex & fuzzy">Deep Search</button>
          <button class="btn" data-testid="btn-search-clear">Clear</button>
        </div>

        <div class="filters-grid">
          <div class="field-group">
            <label>Status</label>
            <select data-testid="filter-status" aria-label="Filter by status">
              <option value="">All</option>
              <option value="open">open</option>
              <option value="in_progress">in_progress</option>
              <option value="in_review">in_review</option>
              <option value="blocked">blocked</option>
              <option value="on_hold">on_hold</option>
              <option value="resolved">resolved</option>
              <option value="closed">closed</option>
              <option value="canceled">canceled</option>
            </select>
          </div>
          <div class="field-group">
            <label>Priority</label>
            <select data-testid="filter-priority" aria-label="Filter by priority">
              <option value="">All</option>
              <option value="low">low</option>
              <option value="medium">medium</option>
              <option value="high">high</option>
              <option value="critical">critical</option>
            </select>
          </div>
          <div class="field-group">
            <label>Type</label>
            <select data-testid="filter-type" aria-label="Filter by issue type">
              <option value="">All</option>
              <option value="bug">bug</option>
              <option value="feature">feature</option>
              <option value="task">task</option>
              <option value="improvement">improvement</option>
              <option value="todo">todo</option>
              <option value="epic">epic</option>
              <option value="story">story</option>
              <option value="subtask">subtask</option>
              <option value="repo">repo</option>
            </select>
          </div>
          <div class="field-group">
            <label>Label(s)</label>
            <input type="text" data-testid="filter-label" placeholder="e.g. auth,backend" />
          </div>
          <div class="field-group">
            <label>Assignee</label>
            <input type="text" data-testid="filter-assignee" placeholder="Assignee" />
          </div>
          <div class="field-group">
            <label>Reporter</label>
            <input type="text" data-testid="filter-reporter" placeholder="Reporter" />
          </div>
          <div class="field-group">
            <label>Milestone</label>
            <input type="text" data-testid="filter-milestone" placeholder="Milestone" />
          </div>
          <div class="field-group">
            <label>Created From</label>
            <input type="date" data-testid="filter-created-from" aria-label="Created from date" />
          </div>
          <div class="field-group">
            <label>Created To</label>
            <input type="date" data-testid="filter-created-to" aria-label="Created to date" />
          </div>
          <div class="field-group">
            <label>Updated From</label>
            <input type="date" data-testid="filter-updated-from" aria-label="Updated from date" />
          </div>
          <div class="field-group">
            <label>Updated To</label>
            <input type="date" data-testid="filter-updated-to" aria-label="Updated to date" />
          </div>
          <div class="field-group">
            <label>Archived</label>
            <select data-testid="filter-archived" aria-label="Filter archived issues">
              <option value="exclude">Exclude archived</option>
              <option value="include">Include archived</option>
              <option value="only">Archived only</option>
            </select>
          </div>
          <div class="field-group">
            <label>Parent #</label>
            <input type="text" data-testid="filter-parent" placeholder="Parent #" />
          </div>
          <div class="field-group" style="justify-content:flex-end;">
            <label style="display:inline-flex; align-items:center; gap:6px; cursor:pointer; font-size:12px;">
              <input type="checkbox" data-testid="filter-ready-only" /> Ready Queue Only
            </label>
          </div>
        </div>

        <div class="filter-actions">
          <button class="btn btn-primary" data-testid="btn-apply-filters">Apply Filters</button>
          <button class="btn" data-testid="btn-reset-filters">Reset</button>
          <span style="margin-left:auto; display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
            <label style="font-size:12px;color:var(--muted);">Sort by</label>
            <select data-testid="sort-by-select" aria-label="Sort issues by">
              <option value="number">number</option>
              <option value="created_at">created_at</option>
              <option value="updated_at">updated_at</option>
              <option value="priority">priority</option>
              <option value="status">status</option>
              <option value="summary">summary</option>
            </select>
            <select data-testid="sort-order-select" aria-label="Sort order">
              <option value="asc">asc</option>
              <option value="desc">desc</option>
            </select>
          </span>
        </div>

        <div class="saved-views-bar" data-testid="saved-views-bar">
          <strong style="font-size:12px; color:var(--muted);">Saved Views:</strong>
          <select data-testid="saved-view-select" aria-label="Select saved view" style="width:auto; min-width:160px;">
            <option value="">-- Select Saved View --</option>
          </select>
          <button type="button" class="btn btn-sm" data-testid="btn-save-current-view">Save Current View</button>
          <div data-testid="saved-view-chips" style="display:flex; gap:6px; flex-wrap:wrap;"></div>
        </div>
      </div>

      <div class="bulk-bar hidden" data-testid="bulk-actions-bar">
        <strong data-testid="bulk-selected-count">0 selected</strong>
        <select data-testid="bulk-status-select" aria-label="Bulk update status">
          <option value="">Status (unchanged)</option>
          <option value="open">open</option>
          <option value="in_progress">in_progress</option>
          <option value="in_review">in_review</option>
          <option value="blocked">blocked</option>
          <option value="on_hold">on_hold</option>
          <option value="resolved">resolved</option>
          <option value="closed">closed</option>
          <option value="canceled">canceled</option>
        </select>
        <select data-testid="bulk-priority-select" aria-label="Bulk update priority">
          <option value="">Priority (unchanged)</option>
          <option value="low">low</option>
          <option value="medium">medium</option>
          <option value="high">high</option>
          <option value="critical">critical</option>
        </select>
        <select data-testid="bulk-type-select" aria-label="Bulk update issue type">
          <option value="">Type (unchanged)</option>
          <option value="bug">bug</option>
          <option value="feature">feature</option>
          <option value="task">task</option>
          <option value="improvement">improvement</option>
          <option value="todo">todo</option>
          <option value="epic">epic</option>
          <option value="story">story</option>
          <option value="subtask">subtask</option>
        </select>
        <input type="text" data-testid="bulk-assignee-input" placeholder="Assignee" style="width:120px;" />
        <label style="font-size:12px; display:inline-flex; align-items:center; gap:4px;">
          <input type="checkbox" data-testid="bulk-clear-assignee" /> Unassign
        </label>
        <input type="text" data-testid="bulk-add-labels-input" placeholder="+labels (csv)" style="width:130px;" />
        <input type="text" data-testid="bulk-remove-labels-input" placeholder="-labels (csv)" style="width:130px;" />
        <button class="btn btn-primary btn-sm" data-testid="btn-bulk-apply">Apply Bulk</button>
        <button class="btn btn-danger btn-sm" data-testid="btn-bulk-delete">Delete Selected</button>
      </div>

      <div class="card">
        <div style="overflow-x:auto;">
          <table data-testid="issue-list-table">
            <thead>
              <tr>
                <th><input type="checkbox" data-testid="select-all-issues" aria-label="Select all visible issues" /></th>
                <th>#</th>
                <th>Summary</th>
                <th>Status</th>
                <th>Priority</th>
                <th>Type</th>
                <th>Labels</th>
                <th>Assignee</th>
                <th>Comments</th>
                <th>Attachments</th>
                <th>Updated</th>
              </tr>
            </thead>
            <tbody id="issue-table-body"></tbody>
          </table>
        </div>
        <div class="hidden" data-testid="issue-list-empty" style="padding:24px; text-align:center; color:var(--muted);">
          No issues found matching the current filters.
        </div>

        <div class="pagination-bar" data-testid="pagination-bar">
          <div>
            Total: <strong data-testid="pagination-total-count">0</strong>
            &nbsp;|&nbsp;
            <span data-testid="pagination-info">Page 1 of 1</span>
          </div>
          <div class="pagination-controls">
            <label style="font-size:12px;color:var(--muted);">Per page</label>
            <select data-testid="pagination-per-page" aria-label="Issues per page">
              <option value="5">5</option>
              <option value="10" selected>10</option>
              <option value="20">20</option>
              <option value="50">50</option>
              <option value="100">100</option>
            </select>
            <button class="btn btn-sm" data-testid="pagination-first">First</button>
            <button class="btn btn-sm" data-testid="pagination-prev">Prev</button>
            <button class="btn btn-sm" data-testid="pagination-next">Next</button>
            <button class="btn btn-sm" data-testid="pagination-last">Last</button>
          </div>
        </div>
      </div>
    </section>

    <!-- BOARD VIEW -->
    <section id="board-view" class="hidden" data-testid="kanban-board-view">
      <div class="card">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:12px;">
          <h2 style="margin:0;">Kanban Board</h2>
          <div style="display:flex; gap:8px; align-items:center;">
            <label style="font-size:12px; color:var(--muted);">Swimlanes:</label>
            <select data-testid="board-group-by-select" aria-label="Group Kanban board by">
              <option value="none">None</option>
              <option value="priority">Priority</option>
              <option value="milestone">Milestone</option>
              <option value="assignee">Assignee</option>
            </select>
          </div>
        </div>
        <div id="board-container"></div>
      </div>
    </section>

    <!-- STATS VIEW -->
    <section id="stats-view" class="hidden" data-testid="stats-view">
      <div class="card">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:14px;">
          <h2 style="margin:0;">Workspace Pulse &amp; Analytics</h2>
          <div style="display:flex; gap:8px; align-items:center;">
            <input type="text" data-testid="stats-milestone-filter" placeholder="Filter milestone..." style="width:180px;" />
            <button type="button" class="btn btn-sm btn-primary" data-testid="btn-refresh-stats">Refresh</button>
          </div>
        </div>
        <div class="stats-cards">
          <div class="stat-card"><div style="font-size:12px; color:var(--muted);">Total Issues</div><div class="stat-val" data-testid="stats-total-issues">0</div></div>
          <div class="stat-card"><div style="font-size:12px; color:var(--muted);">Ready Queue</div><div class="stat-val" data-testid="stats-ready-count">0</div></div>
          <div class="stat-card"><div style="font-size:12px; color:var(--muted);">Blocked</div><div class="stat-val" data-testid="stats-blocked-count">0</div></div>
          <div class="stat-card"><div style="font-size:12px; color:var(--muted);">Avg Lead Time (h)</div><div class="stat-val" data-testid="stats-avg-lead-time">-</div></div>
          <div class="stat-card"><div style="font-size:12px; color:var(--muted);">Avg Cycle Time (h)</div><div class="stat-val" data-testid="stats-avg-cycle-time">-</div></div>
          <div class="stat-card"><div style="font-size:12px; color:var(--muted);">Checklist Burnup</div><div class="stat-val" data-testid="stats-checklist-progress">0/0</div></div>
        </div>
        <div class="form-grid">
          <div class="card" style="margin:0;"><h3 style="margin-top:0;">By Status</h3><div data-testid="stats-status-bars"></div></div>
          <div class="card" style="margin:0;"><h3 style="margin-top:0;">By Priority</h3><div data-testid="stats-priority-bars"></div></div>
          <div class="card" style="margin:0;"><h3 style="margin-top:0;">By Type</h3><div data-testid="stats-type-bars"></div></div>
        </div>
        <h3 style="margin-top:18px;">Time-in-Status Bottlenecks</h3>
        <div data-testid="stats-time-in-status"></div>
        <h3 style="margin-top:18px;">Critical Path (Longest Blocking Chains)</h3>
        <div data-testid="stats-critical-path"></div>
        <h3 style="margin-top:18px;">Milestones</h3>
        <div data-testid="stats-milestones-list"></div>
        <h3 style="margin-top:18px;">Actor Throughput (Human vs Agent)</h3>
        <div data-testid="stats-actor-throughput"></div>
      </div>
    </section>

    <!-- NEEDS MY ATTENTION INBOX VIEW (v2.2.0) -->
    <section id="inbox-view" class="hidden" data-testid="inbox-view">
      <div class="card">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:12px;">
          <div>
            <h2 style="margin:0;">Needs My Attention Inbox</h2>
            <div style="font-size:12px; color:var(--muted); margin-top:2px;">
              Pending reviews, failed verifications, expired claim leases, <code class="mono">@mentions</code>, and blocked issues in one actionable queue.
            </div>
          </div>
          <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
            <input type="text" data-testid="inbox-actor-filter" placeholder="Filter @actor (optional)..." aria-label="Filter inbox by actor" style="width:180px;" />
            <button type="button" class="btn btn-sm" data-testid="btn-inbox-reap-stale">Reap Stale Claims</button>
            <button type="button" class="btn btn-sm btn-primary" data-testid="btn-inbox-refresh">Refresh Inbox</button>
          </div>
        </div>
        <div class="resume-summary-grid" data-testid="inbox-summary-counts" style="margin-bottom:12px;"></div>
        <div data-testid="inbox-items-list"></div>
      </div>
    </section>

    <!-- ALL COMMENTS VIEW (PAGINATED) -->
    <section id="comments-view" class="hidden" data-testid="comments-view">
      <div class="card">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:12px;">
          <h2 style="margin:0;">All Comments</h2>
          <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
            <input type="text" data-testid="comment-lookup-input" placeholder="Lookup C-1 or 1" aria-label="Lookup comment by unique ID" style="width:150px;" />
            <button type="button" class="btn btn-sm btn-primary" data-testid="btn-comment-lookup">Jump to Comment</button>
          </div>
        </div>
        <div class="filters-grid" style="margin-bottom:10px;">
          <div class="field-group">
            <label>Search</label>
            <input type="text" data-testid="comments-all-search" placeholder="Text, author, issue, or C-1..." />
          </div>
          <div class="field-group">
            <label>Issue #</label>
            <input type="text" data-testid="comments-all-issue-filter" placeholder="e.g. 1" />
          </div>
          <div class="field-group">
            <label>Author</label>
            <input type="text" data-testid="comments-all-author-filter" placeholder="Author name" />
          </div>
          <div class="field-group">
            <label>Tag</label>
            <select data-testid="comments-all-tag-filter" aria-label="Filter all comments by tag">
              <option value="">All tags</option>
              <option value="decision">decision</option>
              <option value="caveat">caveat</option>
              <option value="blocker">blocker</option>
              <option value="release">release</option>
              <option value="sync-point">sync-point</option>
              <option value="verification">verification</option>
              <option value="review">review</option>
            </select>
          </div>
          <div class="field-group">
            <label>Sort Order</label>
            <select data-testid="comments-all-sort-select" aria-label="Sort all comments">
              <option value="desc">Newest first</option>
              <option value="asc">Oldest first</option>
            </select>
          </div>
          <div class="field-group">
            <label>Per Page</label>
            <select data-testid="comments-all-per-page" aria-label="Comments per page">
              <option value="5">5</option>
              <option value="10" selected>10</option>
              <option value="20">20</option>
              <option value="50">50</option>
            </select>
          </div>
          <div class="field-group" style="justify-content:flex-end;">
            <label style="display:inline-flex; align-items:center; gap:6px; cursor:pointer; font-size:12px;">
              <input type="checkbox" data-testid="comments-all-include-archived" /> Include archived issues
            </label>
          </div>
        </div>
        <div class="filter-actions" style="margin-bottom:12px;">
          <button type="button" class="btn btn-primary btn-sm" data-testid="btn-comments-all-apply">Apply</button>
          <button type="button" class="btn btn-sm" data-testid="btn-comments-all-reset">Reset</button>
        </div>
        <div data-testid="comments-all-list"></div>
        <div class="pagination-bar" data-testid="comments-all-pagination" style="margin-top:12px;">
          <div class="mono" style="font-size:12px;" data-testid="comments-all-page-info">Page 1 of 1 (0 total)</div>
          <div style="display:flex; gap:6px; flex-wrap:wrap;">
            <button type="button" class="btn btn-sm" data-testid="btn-comments-all-first">First</button>
            <button type="button" class="btn btn-sm" data-testid="btn-comments-all-prev">Prev</button>
            <button type="button" class="btn btn-sm" data-testid="btn-comments-all-next">Next</button>
            <button type="button" class="btn btn-sm" data-testid="btn-comments-all-last">Last</button>
          </div>
        </div>
      </div>
    </section>

    <!-- RESUME / SYNC POINTS VIEW -->
    <section id="resume-view" class="hidden" data-testid="resume-view">
      <div class="card">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:12px;">
          <div>
            <h2 style="margin:0;">Resume &amp; [SYNC-POINT] Handoffs</h2>
            <div style="font-size:12px; color:var(--muted); margin-top:2px;">
              Active issues (<code class="mono">in_progress</code>, <code class="mono">in_review</code>, <code class="mono">blocked</code>, <code class="mono">on_hold</code>) and open issues with <code class="mono">[SYNC-POINT]</code> resume comments.
            </div>
          </div>
          <div style="display:flex; gap:10px; align-items:center; flex-wrap:wrap;">
            <label style="display:inline-flex; align-items:center; gap:6px; cursor:pointer; font-size:12px;">
              <input type="checkbox" data-testid="resume-include-closed" /> Include closed with sync points
            </label>
            <label style="display:inline-flex; align-items:center; gap:6px; cursor:pointer; font-size:12px;">
              <input type="checkbox" data-testid="resume-include-archived" /> Include archived
            </label>
            <button type="button" class="btn btn-sm btn-primary" data-testid="btn-resume-refresh">Refresh</button>
          </div>
        </div>
        <div class="resume-summary-grid" data-testid="resume-summary"></div>
        <div data-testid="resume-pinned-repo" style="margin-bottom:12px;"></div>
        <div data-testid="resume-alerts-bar" style="margin-bottom:12px;"></div>
        <div data-testid="resume-list"></div>
      </div>
    </section>

    <!-- WORKSPACE OPS VIEW (#1-#3, #13-#16, #28) -->
    <section id="ops-view" class="hidden" data-testid="ops-view">
      <div class="card">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:14px;">
          <div>
            <h2 style="margin:0;">Workspace Ops &amp; Agentic Superpowers</h2>
            <div style="font-size:12px; color:var(--muted); margin-top:2px;">
              Singleton Repo Captain&apos;s Log, Health Doctor, JSONL Ledger &amp; 3-Way Git Merge Driver, Asset Dedup &amp; GC, Changelog Generator, Templates, Upgrader &amp; Remote Bridge.
            </div>
          </div>
          <button type="button" class="btn btn-sm btn-primary" data-testid="btn-ops-refresh">Refresh Ops</button>
        </div>
        <div class="ops-grid">
          <!-- Singleton Repo Captain's Log (#28) -->
          <div class="ops-card" data-testid="ops-repo-card">
            <h3><span>Repo Captain&apos;s Log (Singleton <code class="mono">repo</code>)</span><span class="badge type-repo">ever-open</span></h3>
            <div data-testid="ops-repo-status" style="font-size:13px; color:var(--muted);">Loading...</div>
            <div style="display:flex; gap:8px; flex-wrap:wrap;">
              <button type="button" class="btn btn-sm btn-primary" data-testid="btn-ops-repo-ensure">Open / Ensure Repo Log</button>
            </div>
          </div>

          <!-- Workspace Health Doctor (#13) -->
          <div class="ops-card" data-testid="ops-doctor-card">
            <h3><span>Workspace Health Doctor</span><span class="badge" data-testid="ops-doctor-badge">checking...</span></h3>
            <div data-testid="ops-doctor-checks" role="region" tabindex="0" aria-label="Workspace doctor check results" style="font-size:12px; max-height:190px; overflow:auto;"></div>
            <div style="display:flex; gap:8px; flex-wrap:wrap;">
              <button type="button" class="btn btn-sm" data-testid="btn-ops-doctor-run">Run Audit</button>
              <button type="button" class="btn btn-sm btn-primary" data-testid="btn-ops-doctor-fix">Auto-Fix Safe Issues</button>
            </div>
          </div>

          <!-- JSONL Ledger & 3-Way Git Merge Driver (#1) -->
          <div class="ops-card" data-testid="ops-ledger-card">
            <h3><span>JSONL Ledger &amp; Git Merge Driver</span><span class="badge" data-testid="ops-ledger-badge">checking...</span></h3>
            <div data-testid="ops-ledger-status" style="font-size:12px; color:var(--muted);">Loading...</div>
            <div style="display:flex; gap:6px; flex-wrap:wrap;">
              <button type="button" class="btn btn-sm btn-primary" data-testid="btn-ops-ledger-sync">Sync ledger.jsonl</button>
              <button type="button" class="btn btn-sm" data-testid="btn-ops-ledger-rebuild">Rebuild DB</button>
              <button type="button" class="btn btn-sm" data-testid="btn-ops-merge-driver-install">Install Merge Driver</button>
              <button type="button" class="btn btn-sm" data-testid="btn-ops-merge-driver-remove">Remove Driver</button>
            </div>
          </div>

          <!-- Content-Addressed Asset Dedup & GC (#2) -->
          <div class="ops-card" data-testid="ops-gc-card">
            <h3><span>Asset Dedup &amp; Disk-Budget GC</span><span class="badge" data-testid="ops-gc-badge">-</span></h3>
            <div data-testid="ops-gc-status" style="font-size:12px; color:var(--muted);">Loading...</div>
            <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
              <input type="number" step="1" min="1" data-testid="ops-gc-budget-input" placeholder="Budget MB (opt)" style="width:130px;" />
              <button type="button" class="btn btn-sm" data-testid="btn-ops-gc-dry">Dry-Run</button>
              <button type="button" class="btn btn-sm btn-primary" data-testid="btn-ops-gc-run">Run GC &amp; Vacuum</button>
            </div>
          </div>

          <!-- Reusable Issue Templates (#15) -->
          <div class="ops-card" data-testid="ops-templates-card">
            <h3><span>Reusable Issue Templates</span><span class="badge" data-testid="ops-templates-count">0</span></h3>
            <div data-testid="ops-templates-list" style="font-size:12px; max-height:150px; overflow:auto;"></div>
            <div style="display:flex; gap:6px; flex-wrap:wrap;">
              <input type="text" data-testid="ops-template-name-input" placeholder="slug-name" style="width:120px;" />
              <select data-testid="ops-template-type-select" aria-label="Template issue type" style="width:auto;">
                <option value="task">task</option>
                <option value="bug">bug</option>
                <option value="feature">feature</option>
                <option value="improvement">improvement</option>
                <option value="story">story</option>
              </select>
              <input type="text" data-testid="ops-template-desc-input" placeholder="Description" style="flex:1; min-width:120px;" />
            </div>
            <div style="display:flex; gap:6px; flex-wrap:wrap;">
              <button type="button" class="btn btn-sm btn-primary" data-testid="btn-ops-template-create">Create Template</button>
              <button type="button" class="btn btn-sm" data-testid="btn-ops-template-seed">Seed 4 Built-Ins</button>
            </div>
          </div>

          <!-- Release Changelog Generator (#14) -->
          <div class="ops-card" data-testid="ops-changelog-card">
            <h3><span>Release Changelog Generator</span></h3>
            <div style="display:flex; gap:6px; flex-wrap:wrap;">
              <input type="text" data-testid="ops-changelog-since" placeholder="Since tag/date (opt)" style="width:140px;" />
              <input type="text" data-testid="ops-changelog-milestone" placeholder="Milestone (opt)" style="width:120px;" />
              <label style="font-size:12px; display:inline-flex; align-items:center; gap:4px;">
                <input type="checkbox" data-testid="ops-changelog-include-open" /> Open
              </label>
            </div>
            <div style="display:flex; gap:6px; flex-wrap:wrap;">
              <button type="button" class="btn btn-sm btn-primary" data-testid="btn-ops-changelog-gen">Generate Changelog</button>
              <button type="button" class="btn btn-sm" data-testid="btn-ops-changelog-copy">Copy Markdown</button>
            </div>
            <pre class="onboard-snippet hidden" data-testid="ops-changelog-output"></pre>
          </div>

          <!-- Remote Issue Bridge (#16) -->
          <div class="ops-card" data-testid="ops-remote-card">
            <h3><span>GitHub / GitLab Remote Bridge</span><span class="badge" data-testid="ops-remote-count">0 linked</span></h3>
            <div data-testid="ops-remote-list" style="font-size:12px; max-height:130px; overflow:auto;"></div>
            <div style="display:flex; gap:6px; flex-wrap:wrap;">
              <input type="text" data-testid="ops-remote-issue-input" placeholder="#N" style="width:65px;" />
              <select data-testid="ops-remote-provider-select" aria-label="Remote bridge provider" style="width:auto;">
                <option value="github">github</option>
                <option value="gitlab">gitlab</option>
              </select>
              <input type="text" data-testid="ops-remote-repo-input" placeholder="owner/repo" style="flex:1; min-width:110px;" />
              <input type="text" data-testid="ops-remote-num-input" placeholder="Remote #" style="width:85px;" />
              <button type="button" class="btn btn-sm btn-primary" data-testid="btn-ops-remote-link">Link</button>
            </div>
          </div>

          <!-- Self-Upgrader (#3) -->
          <div class="ops-card" data-testid="ops-upgrade-card">
            <h3><span>Drop-In Self-Upgrader</span><span class="badge" data-testid="ops-upgrade-version">v-</span></h3>
            <div data-testid="ops-upgrade-status" style="font-size:12px; color:var(--muted);">Click Check Latest Release to compare against GitHub releases, or upgrade offline with <code class="mono">itrack.py upgrade --zip ...</code>.</div>
            <div style="display:flex; gap:8px; flex-wrap:wrap;">
              <button type="button" class="btn btn-sm btn-primary" data-testid="btn-ops-upgrade-check">Check Latest Release</button>
            </div>
          </div>

          <!-- Secret Leak Guard & Pre-Commit Check (v2.2.0) -->
          <div class="ops-card" data-testid="ops-secrets-card">
            <h3><span>Secret Leak Guard &amp; Pre-Commit</span><span class="badge" data-testid="ops-secrets-badge">-</span></h3>
            <div data-testid="ops-secrets-list" style="font-size:12px; max-height:150px; overflow:auto; color:var(--muted);">Loading secret scan...</div>
            <div style="display:flex; gap:6px; flex-wrap:wrap;">
              <button type="button" class="btn btn-sm btn-primary" data-testid="btn-ops-secrets-scan">Scan Secrets</button>
              <button type="button" class="btn btn-sm" data-testid="btn-ops-precommit-check">Run Pre-Commit Check</button>
            </div>
          </div>

          <!-- Rolling Auto-Backups & Restore (v2.2.0) -->
          <div class="ops-card" data-testid="ops-backups-card">
            <h3><span>Rolling Backups &amp; Restore</span><span class="badge" data-testid="ops-backups-count">0</span></h3>
            <div data-testid="ops-backups-list" style="font-size:12px; max-height:160px; overflow:auto; color:var(--muted);">Loading backups...</div>
            <div style="display:flex; gap:6px; flex-wrap:wrap;">
              <button type="button" class="btn btn-sm btn-primary" data-testid="btn-ops-backup-create">Create Backup Now</button>
              <button type="button" class="btn btn-sm" data-testid="btn-ops-backup-prune">Prune Old (Keep 15)</button>
            </div>
          </div>

          <!-- Machine-Local Event Hooks (v2.2.0) -->
          <div class="ops-card" data-testid="ops-hooks-card">
            <h3><span>Local Event Hooks (gitignored)</span><span class="badge" data-testid="ops-hooks-count">0</span></h3>
            <div data-testid="ops-hooks-list" style="font-size:12px; max-height:130px; overflow:auto; color:var(--muted);">Loading local hooks...</div>
            <div style="display:flex; gap:6px; flex-wrap:wrap;">
              <input type="text" data-testid="ops-hook-name-input" placeholder="Hook name" aria-label="Local hook name" style="width:110px;" />
              <input type="text" data-testid="ops-hook-events-input" placeholder="events CSV or *" aria-label="Local hook events" style="width:125px;" />
              <select data-testid="ops-hook-action-select" aria-label="Local hook action" style="width:auto;">
                <option value="desktop_notify">desktop_notify</option>
                <option value="log_file">log_file</option>
                <option value="command">command</option>
              </select>
              <input type="text" data-testid="ops-hook-target-input" placeholder="Target path/cmd (opt)" aria-label="Local hook target" style="flex:1; min-width:110px;" />
            </div>
            <div style="display:flex; gap:6px; flex-wrap:wrap;">
              <button type="button" class="btn btn-sm btn-primary" data-testid="btn-ops-hook-add">Add Local Hook</button>
            </div>
          </div>
        </div>
      </div>
    </section>

    <!-- UNIFIED SEARCH VIEW (v2.1.0) -->
    <section id="search-view" class="hidden" data-testid="search-view">
      <div class="card">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:10px;">
          <div>
            <h2 style="margin:0;">Unified Workspace Search</h2>
            <div style="font-size:12px; color:var(--muted); margin-top:2px;">
              Search issues, comments, checklists, labels, file scopes, commits, verifications, reviews, attachments &amp; repo log with DSL qualifiers, BM25 ranking, Regex &amp; Fuzzy matching.
            </div>
          </div>
          <div style="display:flex; gap:6px; flex-wrap:wrap;">
            <button type="button" class="btn btn-sm" data-testid="btn-toggle-search-syntax">Syntax Guide</button>
            <button type="button" class="btn btn-sm" data-testid="btn-search-compact-modal">Compact LLM View</button>
            <button type="button" class="btn btn-sm" data-testid="btn-search-save-view">Save as View</button>
          </div>
        </div>

        <div class="search-row">
          <input type="text" data-testid="unified-search-input" placeholder='Try: status:open type:bug "login timeout" tag:decision scope:src/auth/* /ERR_\d+/' />
          <button type="button" class="btn btn-primary" data-testid="btn-unified-search">Search</button>
          <button type="button" class="btn" data-testid="btn-unified-search-clear">Clear</button>
        </div>

        <div class="search-controls-row">
          <button type="button" class="search-chip active" data-testid="search-mode-grouped">Grouped Issues</button>
          <button type="button" class="search-chip" data-testid="search-mode-hits">Flat Cross-Entity Hits</button>
          <label style="font-size:12px; display:inline-flex; align-items:center; gap:4px; cursor:pointer;">
            <input type="checkbox" data-testid="search-toggle-regex" /> Regex
          </label>
          <label style="font-size:12px; display:inline-flex; align-items:center; gap:4px; cursor:pointer;">
            <input type="checkbox" data-testid="search-toggle-fuzzy" /> Fuzzy
          </label>
          <label style="font-size:12px; display:inline-flex; align-items:center; gap:4px; cursor:pointer;">
            <input type="checkbox" data-testid="search-toggle-explain" /> Explain
          </label>
          <label style="font-size:12px; display:inline-flex; align-items:center; gap:4px; cursor:pointer;">
            <input type="checkbox" data-testid="search-include-archived" /> Archived
          </label>
          <select data-testid="search-sort-select" aria-label="Sort search results" style="width:auto; font-size:12px; padding:4px 8px;">
            <option value="relevance">Sort: Relevance</option>
            <option value="updated_at">Sort: Updated</option>
            <option value="created_at">Sort: Created</option>
            <option value="priority">Sort: Priority</option>
            <option value="number">Sort: Number</option>
          </select>
        </div>

        <div class="search-chip-row" data-testid="search-entity-pills">
          <span style="font-size:11px; color:var(--muted);">Entity:</span>
          <button type="button" class="search-chip active" data-entity="">All</button>
          <button type="button" class="search-chip" data-entity="issue">Issues</button>
          <button type="button" class="search-chip" data-entity="comment">Comments</button>
          <button type="button" class="search-chip" data-entity="checklist">Checklists</button>
          <button type="button" class="search-chip" data-entity="commit">Commits</button>
          <button type="button" class="search-chip" data-entity="verification">Verifications</button>
          <button type="button" class="search-chip" data-entity="review">Reviews</button>
          <button type="button" class="search-chip" data-entity="attachment">Attachments</button>
        </div>

        <div class="search-chip-row" data-testid="search-qualifier-chips">
          <span style="font-size:11px; color:var(--muted);">Quick qualifiers:</span>
          <button type="button" class="search-chip" data-qual="status:open">status:open</button>
          <button type="button" class="search-chip" data-qual="type:bug">type:bug</button>
          <button type="button" class="search-chip" data-qual="type:repo">type:repo</button>
          <button type="button" class="search-chip" data-qual="tag:decision">tag:decision</button>
          <button type="button" class="search-chip" data-qual="tag:caveat">tag:caveat</button>
          <button type="button" class="search-chip" data-qual="has:verifications">has:verifications</button>
          <button type="button" class="search-chip" data-qual="has:commits">has:commits</button>
          <button type="button" class="search-chip" data-qual="is:ready">is:ready</button>
          <button type="button" class="search-chip" data-qual="is:stale">is:stale</button>
          <button type="button" class="search-chip" data-qual="in:comments">in:comments</button>
        </div>

        <div class="hidden" data-testid="search-syntax-panel" style="margin-top:10px; padding:10px; border:1px solid var(--border); border-radius:8px; background:var(--bg); font-size:12px;"></div>

        <div class="search-chip-row" data-testid="search-history-bar" style="margin-top:10px;"></div>

        <div class="hidden did-you-mean-bar" data-testid="search-did-you-mean"></div>
        <div class="hidden search-facets-bar" data-testid="search-facets-bar"></div>
        <div class="hidden" data-testid="search-explain-panel" style="margin-top:8px; padding:8px 10px; border:1px dashed var(--border); border-radius:6px; font-size:12px; font-family:monospace;"></div>

        <div style="display:flex; justify-content:space-between; align-items:center; margin-top:12px; font-size:13px; color:var(--muted);">
          <span data-testid="search-results-meta">Enter a query or pick a qualifier above.</span>
          <div style="display:flex; gap:6px; align-items:center;">
            <button type="button" class="btn btn-sm" data-testid="search-prev-page" disabled>Prev</button>
            <span data-testid="search-page-info">Page 1 of 1</span>
            <button type="button" class="btn btn-sm" data-testid="search-next-page" disabled>Next</button>
          </div>
        </div>

        <div data-testid="search-results-list"></div>
      </div>
    </section>

    <!-- DETAIL VIEW -->
    <section id="detail-view" class="hidden" data-testid="issue-detail-view">
      <div class="card">
        <div class="detail-header">
          <div>
            <button class="btn btn-sm" data-testid="btn-back-to-list">&larr; Back to Issues</button>
            <h2 style="margin:10px 0 4px; display:flex; align-items:center; gap:10px; flex-wrap:wrap;">
              <span data-testid="detail-number">#1</span>
              <span data-testid="detail-summary">Summary</span>
              <span class="badge hidden" data-testid="detail-archived-badge">ARCHIVED</span>
              <span class="badge badge-ready hidden" data-testid="detail-ready-badge">READY</span>
            </h2>
          </div>
          <div class="detail-actions">
            <button class="btn btn-sm btn-primary" data-testid="btn-claim-issue">Claim</button>
            <select data-testid="detail-status-select" aria-label="Change issue status">
              <option value="open">open</option>
              <option value="in_progress">in_progress</option>
              <option value="in_review">in_review</option>
              <option value="blocked">blocked</option>
              <option value="on_hold">on_hold</option>
              <option value="resolved">resolved</option>
              <option value="closed">closed</option>
              <option value="canceled">canceled</option>
            </select>
            <select data-testid="detail-type-select" aria-label="Change issue type">
              <option value="bug">bug</option>
              <option value="feature">feature</option>
              <option value="task">task</option>
              <option value="improvement">improvement</option>
              <option value="todo">todo</option>
              <option value="epic">epic</option>
              <option value="story">story</option>
              <option value="subtask">subtask</option>
              <option value="repo">repo</option>
            </select>
            <button class="btn btn-sm" data-testid="btn-heartbeat-issue" title="Renew timed claim lease (+30m)">Heartbeat</button>
            <button class="btn btn-sm" data-testid="btn-compact-context" title="Token-budgeted LLM context digest">Compact Context</button>
            <button class="btn btn-sm" data-testid="btn-close-issue">Close</button>
            <button class="btn btn-sm" data-testid="btn-reopen-issue">Reopen</button>
            <button class="btn btn-sm" data-testid="btn-edit-issue">Edit</button>
            <button class="btn btn-sm" data-testid="btn-clone-issue">Clone</button>
            <button class="btn btn-sm" data-testid="btn-archive-issue">Archive</button>
            <button class="btn btn-sm" data-testid="btn-restore-issue">Restore</button>
            <button class="btn btn-danger btn-sm" data-testid="btn-delete-issue">Delete</button>
          </div>
        </div>

        <div class="meta-grid">
          <div><strong>Status:</strong> <span class="badge" data-testid="detail-status"></span></div>
          <div><strong>Priority:</strong> <span class="badge" data-testid="detail-priority"></span></div>
          <div><strong>Type:</strong> <span class="badge" data-testid="detail-type"></span></div>
          <div><strong>Assignee:</strong> <span data-testid="detail-assignee"></span></div>
          <div><strong>Reporter:</strong> <span data-testid="detail-reporter"></span></div>
          <div><strong>Milestone:</strong> <span data-testid="detail-milestone"></span></div>
          <div><strong>Due Date:</strong> <span data-testid="detail-due-date"></span></div>
          <div><strong>Created:</strong> <span class="mono" data-testid="detail-created-at"></span></div>
          <div><strong>Updated:</strong> <span class="mono" data-testid="detail-updated-at"></span></div>
          <div><strong>Closed:</strong> <span class="mono" data-testid="detail-closed-at"></span></div>
          <div><strong>Claimed By:</strong> <span data-testid="detail-claimed-by">-</span></div>
          <div><strong>Claimed At:</strong> <span class="mono" data-testid="detail-claimed-at">-</span></div>
          <div><strong>Lease Expires:</strong> <span class="mono" data-testid="detail-claim-expires">-</span></div>
          <div><strong>Review State:</strong> <span class="badge" data-testid="detail-review-state">none</span></div>
          <div><strong>Remote Link:</strong> <span data-testid="detail-remote-link">-</span></div>
          <div><strong>Parent:</strong> <span data-testid="detail-parent"><a class="clickable-link hidden" data-testid="detail-parent-link"></a><span id="detail-parent-none">none</span></span></div>
        </div>

        <div style="margin:8px 0; display:flex; align-items:center; gap:8px; flex-wrap:wrap;" data-testid="detail-scopes-bar">
          <strong>File Scopes:</strong>
          <span data-testid="detail-scopes-list"><span style="color:var(--muted); font-size:12px;">none</span></span>
          <span class="badge hidden" style="background:#b91c1c; color:#fff;" data-testid="detail-scopes-conflict-badge">OVERLAP</span>
          <input type="text" data-testid="detail-scopes-input" placeholder="src/auth/**, tests/**" style="width:190px;" />
          <button type="button" class="btn btn-sm" data-testid="btn-save-scopes">Save Scopes</button>
        </div>

        <div class="hidden" data-testid="detail-before-after-bar" style="margin:8px 0; padding:8px 10px; border:1px solid var(--border); border-radius:6px; background:var(--surface-muted); display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
          <strong>Before/After Visual Pairs:</strong>
          <span data-testid="detail-before-after-buttons"></span>
        </div>

        <div style="margin:10px 0;">
          <strong>Labels:</strong>
          <span data-testid="detail-labels"></span>
          <span style="display:inline-flex; gap:4px; margin-left:8px; align-items:center;">
            <input type="text" data-testid="detail-add-label-input" placeholder="Add label..." style="width:130px;" />
            <button class="btn btn-sm" data-testid="btn-add-issue-label">+ Label</button>
          </span>
        </div>

        <!-- Inline Edit Form -->
        <div class="card hidden" data-testid="edit-issue-form" style="background:var(--surface-muted); margin-top:12px;">
          <h3 style="margin-top:0;">Edit Issue</h3>
          <div class="field-group">
            <label>One-Line Summary *</label>
            <textarea rows="1" class="single-line-textarea" data-testid="edit-summary-input"></textarea>
          </div>
          <div class="form-grid">
            <div class="field-group">
              <label>Status</label>
              <select data-testid="edit-status-select" aria-label="Edit issue status">
                <option value="open">open</option>
                <option value="in_progress">in_progress</option>
                <option value="in_review">in_review</option>
                <option value="blocked">blocked</option>
                <option value="on_hold">on_hold</option>
                <option value="resolved">resolved</option>
                <option value="closed">closed</option>
                <option value="canceled">canceled</option>
              </select>
            </div>
            <div class="field-group">
              <label>Priority</label>
              <select data-testid="edit-priority-select" aria-label="Edit issue priority">
                <option value="low">low</option>
                <option value="medium">medium</option>
                <option value="high">high</option>
                <option value="critical">critical</option>
              </select>
            </div>
            <div class="field-group">
              <label>Type</label>
              <select data-testid="edit-type-select" aria-label="Edit issue type">
                <option value="bug">bug</option>
                <option value="feature">feature</option>
                <option value="task">task</option>
                <option value="improvement">improvement</option>
                <option value="todo">todo</option>
                <option value="epic">epic</option>
                <option value="story">story</option>
                <option value="subtask">subtask</option>
                <option value="repo">repo</option>
              </select>
            </div>
            <div class="field-group">
              <label>Assignee</label>
              <input type="text" data-testid="edit-assignee-input" />
            </div>
            <div class="field-group">
              <label>Reporter</label>
              <input type="text" data-testid="edit-reporter-input" />
            </div>
            <div class="field-group">
              <label>Milestone</label>
              <input type="text" data-testid="edit-milestone-input" />
            </div>
            <div class="field-group">
              <label>Due Date</label>
              <input type="date" data-testid="edit-due-date-input" aria-label="Edit due date" />
            </div>
            <div class="field-group">
              <label>Labels (csv)</label>
              <input type="text" data-testid="edit-labels-input" />
            </div>
            <div class="field-group">
              <label>Parent Issue #</label>
              <input type="text" data-testid="edit-parent-input" placeholder="e.g. 1 (blank to clear)" />
            </div>
          </div>
          <div class="field-group">
            <label>Rich-Text Description *</label>
            <div id="edit-desc-host"></div>
          </div>
          <div class="field-group" style="margin-top:10px;">
            <label>Issue Attachments</label>
            <div data-testid="edit-attachments-list"></div>
            <input type="file" multiple data-testid="edit-attachments-input" aria-label="Add attachments during edit" style="margin-top:6px;" />
          </div>
          <div class="error-banner hidden" data-testid="edit-validation-error" style="margin-top:10px;"></div>
          <div class="conflict-banner hidden" data-testid="edit-conflict-banner">
            <span data-testid="edit-conflict-message">This issue was modified by another human or agent since you opened it.</span>
            <div style="display:flex; gap:6px; flex-wrap:wrap;">
              <button type="button" class="btn btn-sm" data-testid="btn-conflict-reload">Reload Latest</button>
              <button type="button" class="btn btn-sm btn-danger" data-testid="btn-conflict-force">Force Overwrite</button>
            </div>
          </div>
          <div style="display:flex; gap:8px; margin-top:12px;">
            <button class="btn btn-primary" data-testid="btn-edit-save">Save Changes</button>
            <button class="btn" data-testid="btn-edit-cancel">Cancel</button>
          </div>
        </div>

        <div class="sync-banner hidden" data-testid="detail-sync-point-banner">
          <div class="sync-banner-head">
            <span class="badge badge-sync">[SYNC-POINT]</span>
            <strong>Latest Sync Point</strong>
            <span data-testid="detail-sync-point-meta"></span>
          </div>
          <div class="rich-rendered sync-banner-body" data-testid="detail-sync-point-body"></div>
        </div>

        <h3 style="margin-top:18px;">Description</h3>
        <div class="rich-rendered" data-testid="detail-description" style="padding:10px; border:1px solid var(--border); border-radius:6px;"></div>

        <section data-testid="issue-attachments-section" style="margin-top:20px;">
          <h3>Attachments</h3>
          <div data-testid="attachments-list"></div>
          <div class="hidden" data-testid="attachments-empty" style="color:var(--muted); font-size:13px; padding:6px 0;">No attachments yet.</div>
          <div style="display:flex; gap:8px; margin-top:8px; flex-wrap:wrap; align-items:center;">
            <input type="file" multiple data-testid="attachment-file-input" aria-label="Upload issue attachments" />
            <input type="text" data-testid="attachment-description-input" placeholder="Description (optional)" style="width:200px;" />
            <button type="button" class="btn btn-sm btn-primary" data-testid="btn-upload-attachment">Attach File</button>
          </div>
          <div class="error-banner hidden" data-testid="attachment-upload-error" style="margin-top:8px;"></div>
        </section>

        <section data-testid="issue-checklist-section" style="margin-top:20px;">
          <h3>Acceptance Checklist (<span data-testid="checklist-progress-label">0/0</span>)</h3>
          <div class="progress-track"><div class="progress-fill" data-testid="checklist-progress-bar" style="width:0%;"></div></div>
          <div data-testid="checklist-items-list"></div>
          <div style="display:flex; gap:8px; margin-top:8px; align-items:center;">
            <input type="text" data-testid="checklist-add-input" placeholder="Add checklist item..." style="max-width:360px;" />
            <button type="button" class="btn btn-sm btn-primary" data-testid="btn-add-checklist-item">Add Item</button>
          </div>
        </section>

        <section data-testid="issue-subissues-section" style="margin-top:20px;">
          <h3>Sub-Issues (<span data-testid="subissues-progress">0/0</span>)</h3>
          <div data-testid="subissues-list"></div>
          <div style="display:flex; gap:8px; margin-top:8px; flex-wrap:wrap; align-items:center;">
            <select data-testid="subissue-type-select" aria-label="New sub-issue type" style="width:auto;">
              <option value="task" selected>task</option>
              <option value="subtask">subtask</option>
              <option value="story">story</option>
              <option value="bug">bug</option>
              <option value="feature">feature</option>
              <option value="improvement">improvement</option>
              <option value="todo">todo</option>
              <option value="epic">epic</option>
            </select>
            <input type="text" data-testid="subissue-summary-input" placeholder="Sub-issue summary..." style="max-width:240px;" />
            <input type="text" data-testid="subissue-desc-input" placeholder="Sub-issue description..." style="max-width:240px;" />
            <button type="button" class="btn btn-sm btn-primary" data-testid="btn-add-subissue">+ Add Sub-Issue</button>
          </div>
        </section>

        <h3 style="margin-top:20px;">Relationships</h3>
        <div data-testid="relationships-list"></div>
        <div style="display:flex; gap:8px; margin-top:8px; flex-wrap:wrap; align-items:center;">
          <select data-testid="relationship-type-select" aria-label="Relationship type">
            <option value="blocks">blocks</option>
            <option value="blocked_by">blocked_by</option>
            <option value="relates_to">relates_to</option>
            <option value="duplicates">duplicates</option>
          </select>
          <input type="text" data-testid="relationship-target-input" placeholder="Target # (e.g. 2)" style="width:140px;" />
          <button class="btn btn-sm" data-testid="btn-add-relationship">Add Link</button>
        </div>

        <section data-testid="dependency-graph-section" style="margin-top:20px;">
          <h3>Dependency Graph (DAG)</h3>
          <div class="dag-wrap">
            <svg data-testid="dependency-graph-svg" width="600" height="120" style="display:block; max-width:100%;"></svg>
            <div class="hidden" data-testid="dependency-graph-empty" style="color:var(--muted); font-size:13px;">No blocking dependencies for this issue.</div>
          </div>
        </section>

        <section data-testid="issue-commits-section" style="margin-top:20px;">
          <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;">
            <h3 style="margin:0;">Git Commits</h3>
            <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
              <span class="badge" data-testid="git-hook-status">Git hook: checking...</span>
              <button type="button" class="btn btn-sm" data-testid="btn-git-hook-toggle">Install Git Hook</button>
              <button type="button" class="btn btn-sm" data-testid="btn-git-sync">Sync Git Commits</button>
            </div>
          </div>
          <div data-testid="commits-list" style="margin-top:8px;"></div>
          <div style="display:flex; gap:8px; margin-top:8px; flex-wrap:wrap; align-items:center;">
            <input type="text" data-testid="commit-sha-input" placeholder="Commit SHA (7-40 hex)" style="width:180px;" />
            <input type="text" data-testid="commit-subject-input" placeholder="Commit subject (optional)" style="width:240px;" />
            <select data-testid="commit-kind-select" aria-label="Commit link kind">
              <option value="refs">refs</option>
              <option value="fixes">fixes</option>
              <option value="closes">closes</option>
            </select>
            <button type="button" class="btn btn-sm" data-testid="btn-link-commit">Link Commit</button>
          </div>
        </section>

        <section data-testid="issue-review-section" style="margin-top:20px; padding:12px; border:1px solid var(--border); border-radius:8px; background:var(--surface-muted);">
          <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;">
            <h3 style="margin:0;">Human Approval / Review Gate</h3>
            <span class="badge" data-testid="review-gate-badge">none</span>
          </div>
          <div style="display:flex; gap:8px; margin-top:8px; flex-wrap:wrap; align-items:center;">
            <input type="text" data-testid="review-note-input" placeholder="Review note / feedback (optional)" style="flex:1; min-width:200px;" />
            <button type="button" class="btn btn-sm" data-testid="btn-review-request">Request Review</button>
            <button type="button" class="btn btn-sm btn-primary" data-testid="btn-review-approve">Approve</button>
            <button type="button" class="btn btn-sm btn-danger" data-testid="btn-review-changes">Request Changes</button>
          </div>
          <div data-testid="review-history-list" style="margin-top:8px; font-size:12px;"></div>
        </section>

        <section data-testid="issue-verifications-section" style="margin-top:20px; padding:12px; border:1px solid var(--border); border-radius:8px; background:var(--surface-muted);">
          <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;">
            <h3 style="margin:0;">Verification Ledger (Proof of Work)</h3>
            <div style="display:flex; gap:10px; align-items:center; flex-wrap:wrap; font-size:12px;">
              <label style="display:inline-flex; align-items:center; gap:4px; cursor:pointer;">
                <input type="checkbox" data-testid="close-gate-checklist" /> Close gate: checklist
              </label>
              <label style="display:inline-flex; align-items:center; gap:4px; cursor:pointer;">
                <input type="checkbox" data-testid="close-gate-verify" /> Close gate: green verify
              </label>
              <label style="display:inline-flex; align-items:center; gap:4px; cursor:pointer;">
                <input type="checkbox" data-testid="close-gate-approved" /> Close gate: approved
              </label>
            </div>
          </div>
          <div data-testid="verifications-list" style="margin-top:8px;"></div>
          <div style="display:flex; gap:8px; margin-top:8px; flex-wrap:wrap; align-items:center;">
            <input type="text" data-testid="verify-cmd-input" placeholder="Command (e.g. pytest -q)" style="flex:1; min-width:180px;" />
            <input type="number" data-testid="verify-exit-input" value="0" style="width:76px;" aria-label="Verification exit code" />
            <input type="text" data-testid="verify-excerpt-input" placeholder="Output excerpt (optional)" style="flex:1; min-width:160px;" />
            <button type="button" class="btn btn-sm btn-primary" data-testid="btn-record-verification">Record Run</button>
          </div>
        </section>

        <div style="margin-top:22px; display:flex; justify-content:space-between; align-items:center; gap:10px; flex-wrap:wrap;" data-testid="issue-comments-controls">
          <h3 style="margin:0;" data-testid="issue-comments-heading">Comments</h3>
          <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
            <select data-testid="issue-comments-tag-filter" aria-label="Filter issue comments by tag" style="width:auto;">
              <option value="">All tags</option>
              <option value="decision">decision</option>
              <option value="caveat">caveat</option>
              <option value="blocker">blocker</option>
              <option value="release">release</option>
              <option value="sync-point">sync-point</option>
              <option value="verification">verification</option>
              <option value="review">review</option>
            </select>
            <span class="mono" style="font-size:12px; color:var(--muted);" data-testid="issue-comments-page-info"></span>
            <label style="font-size:12px; color:var(--muted); display:inline-flex; align-items:center; gap:4px;">
              Per page
              <select data-testid="issue-comments-per-page" aria-label="Comments per page" style="width:auto;">
                <option value="5">5</option>
                <option value="10" selected>10</option>
                <option value="20">20</option>
                <option value="50">50</option>
                <option value="all">All</option>
              </select>
            </label>
          </div>
        </div>
        <div data-testid="comments-list" style="margin-top:8px;"></div>
        <div class="pagination-bar hidden" data-testid="issue-comments-pagination" style="margin-top:8px;">
          <div style="display:flex; gap:6px; flex-wrap:wrap;">
            <button type="button" class="btn btn-sm" data-testid="btn-issue-comments-first">First</button>
            <button type="button" class="btn btn-sm" data-testid="btn-issue-comments-prev">Prev</button>
            <button type="button" class="btn btn-sm" data-testid="btn-issue-comments-next">Next</button>
            <button type="button" class="btn btn-sm" data-testid="btn-issue-comments-last">Last</button>
          </div>
        </div>

        <div class="card" style="background:var(--surface-muted); margin-top:12px;">
          <h4 style="margin:0 0 8px;">Add Rich-Text Comment</h4>
          <div class="field-group" style="margin-bottom:8px; max-width:260px;">
            <label>Author (optional)</label>
            <input type="text" data-testid="comment-author-input" placeholder="anonymous" />
          </div>
          <div id="new-comment-host"></div>
          <div class="field-group" style="margin-top:8px;">
            <label>Comment Attachments</label>
            <input type="file" multiple data-testid="comment-attachments-input" aria-label="Attach files to comment" />
            <div data-testid="comment-attachments-staged" style="margin-top:6px;"></div>
          </div>
          <div style="margin-top:8px; padding:8px; border:1px solid var(--border); border-radius:6px; background:var(--surface);" data-testid="comment-traceability-inputs">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap; margin-bottom:6px;">
              <strong style="font-size:12px; color:var(--muted);">Git Commit &amp; Release Traceability (optional)</strong>
              <button type="button" class="btn btn-sm" data-testid="btn-comment-fill-git">Fill from Git</button>
            </div>
            <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
              <input type="text" data-testid="comment-commit-sha-input" placeholder="Commit SHA (7-40 hex)" aria-label="Comment commit SHA" style="width:190px;" />
              <input type="text" data-testid="comment-git-branch-input" placeholder="Branch (e.g. main)" aria-label="Comment git branch" style="width:130px;" />
              <input type="text" data-testid="comment-release-tag-input" placeholder="Release tag (e.g. v1.7.0)" aria-label="Comment release tag" style="width:150px;" />
              <select data-testid="comment-release-status-select" aria-label="Comment release status" style="width:auto;">
                <option value="">Release status (none)</option>
                <option value="local_only">local_only</option>
                <option value="pushed">pushed</option>
                <option value="tagged">tagged</option>
                <option value="released">released</option>
              </select>
            </div>
            <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center; margin-top:6px;">
              <input type="url" data-testid="comment-commit-url-input" placeholder="Commit URL (GitHub / GitLab / Bitbucket / VCS)" aria-label="Comment commit URL" style="flex:1; min-width:220px;" />
              <input type="url" data-testid="comment-release-url-input" placeholder="Release URL (GitHub / GitLab / etc.)" aria-label="Comment release URL" style="flex:1; min-width:220px;" />
            </div>
          </div>
          <div style="margin-top:8px; display:flex; gap:8px; align-items:center; flex-wrap:wrap;" data-testid="comment-tags-selector">
            <strong style="font-size:12px; color:var(--muted);">Tags:</strong>
            <label style="font-size:12px; display:inline-flex; align-items:center; gap:3px; cursor:pointer;"><input type="checkbox" class="comment-tag-cb" value="decision" data-testid="comment-tag-cb-decision" /> decision</label>
            <label style="font-size:12px; display:inline-flex; align-items:center; gap:3px; cursor:pointer;"><input type="checkbox" class="comment-tag-cb" value="caveat" data-testid="comment-tag-cb-caveat" /> caveat</label>
            <label style="font-size:12px; display:inline-flex; align-items:center; gap:3px; cursor:pointer;"><input type="checkbox" class="comment-tag-cb" value="blocker" data-testid="comment-tag-cb-blocker" /> blocker</label>
            <label style="font-size:12px; display:inline-flex; align-items:center; gap:3px; cursor:pointer;"><input type="checkbox" class="comment-tag-cb" value="release" data-testid="comment-tag-cb-release" /> release</label>
            <label style="font-size:12px; display:inline-flex; align-items:center; gap:3px; cursor:pointer;"><input type="checkbox" class="comment-tag-cb" value="verification" data-testid="comment-tag-cb-verification" /> verification</label>
            <label style="font-size:12px; display:inline-flex; align-items:center; gap:3px; cursor:pointer;"><input type="checkbox" class="comment-tag-cb" value="review" data-testid="comment-tag-cb-review" /> review</label>
            <label style="font-size:12px; display:inline-flex; align-items:center; gap:4px; cursor:pointer; margin-left:8px;">
              <input type="checkbox" data-testid="comment-diff-stat-checkbox" /> Embed <code class="mono">git diff --stat</code>
            </label>
          </div>
          <div class="error-banner hidden" data-testid="comment-validation-error" style="margin-top:8px;"></div>
          <div style="margin-top:10px; display:flex; align-items:center; gap:10px; flex-wrap:wrap;">
            <button class="btn btn-primary" data-testid="btn-add-comment">Post Comment</button>
            <button type="button" class="btn btn-sm" data-testid="btn-insert-sync-template">Insert [SYNC-POINT] Template</button>
            <label style="font-size:12px; display:inline-flex; align-items:center; gap:5px; cursor:pointer;">
              <input type="checkbox" data-testid="comment-sync-point-checkbox" /> Mark as [SYNC-POINT] handoff
            </label>
            <select data-testid="comment-status-select" style="width:auto;" title="Optionally transition issue status">
              <option value="">Status (unchanged)</option>
              <option value="open">open</option>
              <option value="in_progress">in_progress</option>
              <option value="in_review">in_review</option>
              <option value="blocked">blocked</option>
              <option value="on_hold">on_hold</option>
              <option value="resolved">resolved</option>
              <option value="closed">closed</option>
              <option value="canceled">canceled</option>
            </select>
          </div>
        </div>

        <h3 style="margin-top:22px;">Activity History</h3>
        <div data-testid="activity-history-list" style="border:1px solid var(--border); border-radius:6px;"></div>
      </div>
    </section>

    <!-- CREATE ISSUE MODAL -->
    <div class="modal-backdrop hidden" data-testid="create-issue-modal">
      <div class="modal-card">
        <div class="modal-header">
          <h2>Create New Issue</h2>
          <button class="btn btn-sm" data-testid="btn-create-cancel">Close</button>
        </div>
        <div class="field-group">
          <label>One-Line Summary *</label>
          <textarea rows="1" class="single-line-textarea" data-testid="create-summary-input" placeholder="Concise single-line summary"></textarea>
        </div>
        <div class="hidden" data-testid="create-similar-banner" style="margin:6px 0 10px; padding:8px 10px; border:1px solid #d97706; border-radius:6px; background:var(--surface-muted); font-size:12px;"></div>
        <div class="form-grid">
          <div class="field-group">
            <label>Template (optional)</label>
            <select data-testid="create-template-select" aria-label="Issue template">
              <option value="">(none)</option>
            </select>
          </div>
          <div class="field-group">
            <label>Status</label>
            <select data-testid="create-status-select" aria-label="Initial issue status">
              <option value="open" selected>open</option>
              <option value="in_progress">in_progress</option>
              <option value="in_review">in_review</option>
              <option value="blocked">blocked</option>
              <option value="on_hold">on_hold</option>
              <option value="resolved">resolved</option>
              <option value="closed">closed</option>
              <option value="canceled">canceled</option>
            </select>
          </div>
          <div class="field-group">
            <label>Priority</label>
            <select data-testid="create-priority-select" aria-label="Initial issue priority">
              <option value="low">low</option>
              <option value="medium" selected>medium</option>
              <option value="high">high</option>
              <option value="critical">critical</option>
            </select>
          </div>
          <div class="field-group">
            <label>Type</label>
            <select data-testid="create-type-select" aria-label="Initial issue type">
              <option value="bug">bug</option>
              <option value="feature">feature</option>
              <option value="task" selected>task</option>
              <option value="improvement">improvement</option>
              <option value="todo">todo</option>
              <option value="epic">epic</option>
              <option value="story">story</option>
              <option value="subtask">subtask</option>
              <option value="repo">repo</option>
            </select>
          </div>
          <div class="field-group">
            <label>File Scopes (csv)</label>
            <input type="text" data-testid="create-scopes-input" placeholder="src/auth/**, tests/**" />
          </div>
          <div class="field-group">
            <label>Labels (csv)</label>
            <input type="text" data-testid="create-labels-input" placeholder="auth, backend" />
          </div>
          <div class="field-group">
            <label>Assignee</label>
            <input type="text" data-testid="create-assignee-input" placeholder="alice" />
          </div>
          <div class="field-group">
            <label>Reporter</label>
            <input type="text" data-testid="create-reporter-input" placeholder="bob" />
          </div>
          <div class="field-group">
            <label>Milestone</label>
            <input type="text" data-testid="create-milestone-input" placeholder="v1.0" />
          </div>
          <div class="field-group">
            <label>Due Date</label>
            <input type="date" data-testid="create-due-date-input" aria-label="Due date" />
          </div>
          <div class="field-group">
            <label>Parent Issue #</label>
            <input type="text" data-testid="create-parent-input" placeholder="e.g. 1 (optional)" />
          </div>
          <div class="field-group">
            <label>Initial Link Type</label>
            <select data-testid="create-rel-type-select" aria-label="Initial relationship type">
              <option value="blocks">blocks</option>
              <option value="blocked_by">blocked_by</option>
              <option value="relates_to">relates_to</option>
              <option value="duplicates">duplicates</option>
            </select>
          </div>
          <div class="field-group">
            <label>Initial Link Target #</label>
            <input type="text" data-testid="create-rel-target-input" placeholder="e.g. 1" />
          </div>
        </div>
        <div class="field-group">
          <label>Rich-Text Description *</label>
          <div id="create-desc-host"></div>
        </div>
        <div class="field-group" style="margin-top:10px;">
          <label>Attachments</label>
          <input type="file" multiple data-testid="create-attachments-input" aria-label="Attach files to new issue" />
          <div data-testid="create-attachments-list" style="margin-top:6px;"></div>
        </div>
        <div class="error-banner hidden" data-testid="create-validation-error" style="margin-top:10px;"></div>
        <div class="modal-footer">
          <button class="btn btn-primary" data-testid="btn-create-submit">Create Issue</button>
        </div>
      </div>
    </div>

    <!-- LABELS MANAGER MODAL -->
    <div class="modal-backdrop hidden" data-testid="labels-manager">
      <div class="modal-card">
        <div class="modal-header">
          <h2>Labels Management</h2>
          <button class="btn btn-sm" id="btn-close-labels-manager" data-testid="btn-close-labels-manager">Close</button>
        </div>
        <div class="error-banner hidden" data-testid="labels-error-banner"></div>
        <div style="display:flex; gap:8px; align-items:center; margin-bottom:14px; flex-wrap:wrap;">
          <input type="text" data-testid="label-create-name" placeholder="New label name" />
          <input type="color" data-testid="label-create-color" value="#3b82f6" />
          <button class="btn btn-primary" data-testid="btn-label-create">Create Label</button>
        </div>
        <div id="labels-manager-list"></div>
      </div>
    </div>

    <!-- EXPORT / IMPORT MODAL -->
    <div class="modal-backdrop hidden" data-testid="export-import-panel">
      <div class="modal-card">
        <div class="modal-header">
          <h2>Export &amp; Import Issues</h2>
          <button class="btn btn-sm" id="btn-close-export-import" data-testid="btn-close-export-import">Close</button>
        </div>
        <div class="error-banner hidden" data-testid="export-error-banner"></div>
        <h3 style="margin-top:0;">Export</h3>
        <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center; margin-bottom:10px;">
          <select data-testid="export-scope-select" aria-label="Export scope">
            <option value="all">All issues</option>
            <option value="filtered">Current filtered list</option>
            <option value="single">Single issue</option>
          </select>
          <input type="text" data-testid="export-issue-number-input" placeholder="Issue #" style="width:100px;" />
          <select data-testid="export-format-select" aria-label="Export format">
            <option value="json">json</option>
            <option value="csv">csv</option>
            <option value="markdown">markdown</option>
          </select>
          <button class="btn btn-primary" data-testid="btn-export-submit">Export</button>
        </div>
        <textarea readonly data-testid="export-preview-output" style="width:100%; height:140px; font-family:var(--mono); font-size:12px;"></textarea>

        <h3 style="margin-top:16px;">Import (JSON)</h3>
        <div style="margin-bottom:8px;">
          <input type="file" data-testid="import-file-input" aria-label="Import issues JSON file" accept=".json,application/json" />
        </div>
        <textarea data-testid="import-json-textarea" placeholder='Paste JSON export payload here...' style="width:100%; height:120px; font-family:var(--mono); font-size:12px;"></textarea>
        <div style="margin-top:8px;">
          <button class="btn btn-primary" data-testid="btn-import-submit">Import JSON</button>
        </div>
        <div class="hidden" data-testid="import-result-message"></div>
      </div>
    </div>

    <!-- FEATURES / HELP MODAL -->
    <div class="modal-backdrop hidden" data-testid="features-view">
      <div class="modal-card">
        <div class="modal-header">
          <h2>Supported iTrack Features &amp; CLI Parity Guide</h2>
          <button class="btn btn-sm" data-testid="btn-close-features">Close</button>
        </div>
        <div data-testid="features-workspace-info" class="meta-grid" style="margin-bottom:12px;"></div>
        <section data-testid="features-onboard-panel" style="margin-bottom:16px; border:1px solid var(--border); border-radius:8px; padding:12px;">
          <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:8px;">
            <h3 style="margin:0;">Two-Mode Repo Onboarding (Bootstrap vs. Continuation)</h3>
            <span class="badge" data-testid="onboard-mode-badge">checking...</span>
          </div>
          <div data-testid="onboard-status-summary" style="font-size:13px; margin-bottom:8px;"></div>
          <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
            <button type="button" class="btn btn-sm btn-primary" data-testid="btn-onboard-install">Install / Refresh Continuation Instructions</button>
            <button type="button" class="btn btn-sm" data-testid="btn-onboard-remove">Remove Fenced Block</button>
            <button type="button" class="btn btn-sm" data-testid="btn-onboard-copy">Copy Snippet</button>
          </div>
          <div class="error-banner hidden" data-testid="onboard-error-banner" style="margin-top:8px;"></div>
          <pre class="onboard-snippet" data-testid="onboard-snippet-preview" role="region" tabindex="0" aria-label="Continuation Mode onboarding snippet"></pre>
        </section>
        <section data-testid="features-tui-panel" style="margin-bottom:16px; border:1px solid var(--border); border-radius:8px; padding:12px;">
          <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:8px;">
            <h3 style="margin:0;">Zero-Dep Terminal TUI (<code class="mono">itrack.py tui</code>)</h3>
            <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap;">
              <select data-testid="tui-preview-view-select" aria-label="TUI preview view" style="width:auto;">
                <option value="resume">resume</option>
                <option value="issues">issues</option>
                <option value="board">board</option>
                <option value="detail">detail</option>
                <option value="comments">comments</option>
                <option value="ops">ops</option>
                <option value="search">search</option>
                <option value="inbox">inbox</option>
              </select>
              <button type="button" class="btn btn-sm" data-testid="btn-tui-preview-refresh">Refresh Preview</button>
            </div>
          </div>
          <div style="font-size:12px; color:var(--muted); margin-bottom:6px;">
            100% CLI &harr; Web GUI &harr; TUI parity over SSH/tmux without starting the HTTP server: <code class="mono">python3 itrack/itrack.py tui</code> (keys: <code class="mono">1-8</code> views, <code class="mono">#</code> jump, <code class="mono">j/k</code> move, <code class="mono">/</code> search, <code class="mono">Q</code> quick-edit, <code class="mono">Space/B/D</code> bulk, <code class="mono">n/e/C/A/D</code> CRUD, <code class="mono">m/g</code> board, <code class="mono">a/S/E/z</code> comments, <code class="mono">l/v/E/M/G/I/W/S/B/K/h</code> ops, <code class="mono">?</code> help, <code class="mono">q</code> quit).
          </div>
          <pre class="onboard-snippet" data-testid="tui-snapshot-preview" role="region" tabindex="0" aria-label="Terminal TUI snapshot preview" style="max-height:220px; overflow:auto; font-size:11px; line-height:1.25;"></pre>
        </section>
        <div data-testid="features-list"></div>
        <section data-testid="features-mcp-panel" style="margin-top:16px; border-top:1px solid var(--border); padding-top:12px;">
          <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:8px;">
            <h3 style="margin:0;">Built-in MCP Server Tools (<code class="mono">itrack.py mcp</code>)</h3>
            <button type="button" class="btn btn-sm" data-testid="btn-copy-mcp-config">Copy .mcp.json</button>
          </div>
          <div style="font-size:12px; color:var(--muted); margin-bottom:6px;">
            Drop-in MCP client config (<code class="mono">itrack.py mcp --config</code>) for Claude Code, Cursor, Codex &amp; VS Code Copilot:
          </div>
          <pre class="onboard-snippet" data-testid="mcp-config-snippet" role="region" tabindex="0" aria-label="MCP client configuration JSON" style="max-height:150px; overflow:auto; font-size:11px; margin-bottom:10px;"></pre>
          <div data-testid="mcp-tools-list"></div>
        </section>
      </div>
    </div>

    <!-- SAVE / EDIT VIEW MODAL -->
    <div class="modal-backdrop hidden" data-testid="save-view-modal">
      <div class="modal-card" style="max-width:480px;">
        <div class="modal-header">
          <h2 data-testid="save-view-modal-title">Save Current View</h2>
          <button class="btn btn-sm" data-testid="btn-save-view-cancel">Close</button>
        </div>
        <div class="field-group">
          <label>View Name *</label>
          <input type="text" data-testid="save-view-name-input" placeholder="e.g. ready-bugs" />
        </div>
        <div class="field-group" style="margin-top:8px;">
          <label>Description</label>
          <input type="text" data-testid="save-view-desc-input" placeholder="Optional description" />
        </div>
        <div class="field-group" style="margin-top:8px;">
          <label>Display Mode</label>
          <select data-testid="save-view-mode-select" aria-label="Saved view display mode">
            <option value="table">table</option>
            <option value="board">board</option>
          </select>
        </div>
        <div class="field-group hidden" data-testid="save-view-update-filters-wrap" style="margin-top:8px;">
          <label style="display:inline-flex; align-items:center; gap:6px; font-weight:normal; cursor:pointer;">
            <input type="checkbox" data-testid="save-view-update-filters" />
            Replace saved filters &amp; sort with current toolbar
          </label>
        </div>
        <div class="error-banner hidden" data-testid="save-view-error" style="margin-top:10px;"></div>
        <div class="modal-footer">
          <button class="btn btn-primary" data-testid="btn-save-view-submit">Save View</button>
        </div>
      </div>
    </div>

    <!-- COMMAND PALETTE MODAL -->
    <div class="modal-backdrop hidden" data-testid="command-palette-modal">
      <div class="modal-card" style="max-width:560px;">
        <div class="modal-header">
          <h2>Command Palette</h2>
          <button class="btn btn-sm" id="btn-close-command-palette">Esc</button>
        </div>
        <input type="text" data-testid="command-palette-input" placeholder="Type command, #issue, or view name..." />
        <div class="palette-results" data-testid="command-palette-results"></div>
      </div>
    </div>

    <!-- IMAGE LIGHTBOX MODAL (with Before/After Comparison Slider #9) -->
    <div class="modal-backdrop hidden" data-testid="image-lightbox-modal" role="dialog" aria-modal="true" aria-label="Embedded image viewer">
      <div class="modal-card lightbox-card">
        <div class="modal-header">
          <h2 style="margin:0; font-size:16px;" data-testid="lightbox-caption">Image Preview</h2>
          <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap;">
            <button type="button" class="btn btn-sm hidden" data-testid="lightbox-compare-toggle">Compare Before/After</button>
            <select class="hidden" data-testid="lightbox-compare-mode" aria-label="Comparison view mode" style="width:auto;">
              <option value="slider">Slider</option>
              <option value="side-by-side">Side-by-Side</option>
            </select>
            <a class="btn btn-sm" data-testid="lightbox-open-tab" href="#" target="_blank" rel="noopener noreferrer">Open in New Tab</a>
            <a class="btn btn-sm" data-testid="lightbox-download" href="#" download>Download</a>
            <button type="button" class="btn btn-sm btn-primary" data-testid="btn-close-lightbox">Close</button>
          </div>
        </div>
        <div class="lightbox-img-wrap" data-testid="lightbox-single-wrap">
          <img class="lightbox-img hidden" data-testid="lightbox-image" alt="Embedded image preview" />
        </div>
        <div class="lightbox-img-wrap hidden" data-testid="lightbox-compare-wrap" style="flex-direction:column; gap:10px;">
          <div class="compare-stage" data-testid="lightbox-compare-stage">
            <img class="hidden" data-testid="lightbox-compare-before-img" alt="Before comparison image" />
            <div class="compare-after-layer" data-testid="lightbox-compare-after-layer" style="clip-path: inset(0 0 0 50%);">
              <img class="hidden" data-testid="lightbox-compare-after-img" alt="After comparison image" />
            </div>
            <div class="compare-divider" data-testid="lightbox-compare-divider" style="left:50%;"></div>
          </div>
          <div class="compare-side-by-side hidden" data-testid="lightbox-compare-sbs">
            <figure><figcaption style="font-size:12px; color:var(--muted); margin-bottom:4px;">Before</figcaption><img class="hidden" data-testid="lightbox-sbs-before-img" alt="Before side-by-side" /></figure>
            <figure><figcaption style="font-size:12px; color:var(--muted); margin-bottom:4px;">After</figcaption><img class="hidden" data-testid="lightbox-sbs-after-img" alt="After side-by-side" /></figure>
          </div>
          <div style="display:flex; align-items:center; gap:10px; width:100%; max-width:520px;" data-testid="lightbox-slider-row">
            <span style="font-size:12px;">Before</span>
            <input type="range" min="0" max="100" value="50" data-testid="lightbox-compare-slider" aria-label="Before and after comparison split percentage" style="flex:1;" />
            <span style="font-size:12px;">After</span>
          </div>
        </div>
      </div>
    </div>

    <!-- COMPACT CONTEXT MODAL (#10) -->
    <div class="modal-backdrop hidden" data-testid="compact-context-modal" role="dialog" aria-modal="true" aria-label="Compact LLM Context">
      <div class="modal-card" style="max-width:760px;">
        <div class="modal-header">
          <h2 style="margin:0; font-size:16px;" data-testid="compact-context-title">Compact LLM Context</h2>
          <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap;">
            <label style="font-size:12px; display:inline-flex; align-items:center; gap:4px;">
              Max tokens
              <input type="number" min="100" max="32000" value="1500" data-testid="compact-context-max-tokens" style="width:86px;" />
            </label>
            <button type="button" class="btn btn-sm" data-testid="btn-compact-context-reload">Repack</button>
            <button type="button" class="btn btn-sm btn-primary" data-testid="btn-compact-context-copy">Copy Markdown</button>
            <button type="button" class="btn btn-sm" data-testid="btn-close-compact-context">Close</button>
          </div>
        </div>
        <div style="font-size:12px; color:var(--muted); margin-bottom:6px;" data-testid="compact-context-stats"></div>
        <pre class="onboard-snippet" style="max-height:60vh;" data-testid="compact-context-body"></pre>
      </div>
    </div>

    <!-- CONFIRM DELETE MODAL -->
    <div class="modal-backdrop hidden" data-testid="confirm-delete-modal">
      <div class="modal-card" style="max-width:460px;">
        <div class="modal-header">
          <h2>Confirm Deletion</h2>
        </div>
        <p data-testid="confirm-delete-message"></p>
        <div class="modal-footer">
          <button class="btn" data-testid="btn-cancel-delete">Cancel</button>
          <button class="btn btn-danger" data-testid="btn-confirm-delete">Delete</button>
        </div>
      </div>
    </div>
  </main>

<script>
(() => {
  "use strict";

  const state = {
    page: 1,
    per_page: 10,
    sort_by: "number",
    sort_order: "asc",
    search: "",
    status: "",
    priority: "",
    issue_type: "",
    label: "",
    assignee: "",
    reporter: "",
    milestone: "",
    created_from: "",
    created_to: "",
    updated_from: "",
    updated_to: "",
    archived: "exclude",
    ready_only: false,
    parent_number: "",
    boardGroupBy: "none",
    activeView: "list",
    savedViews: [],
    activeRowIdx: -1,
    eventSource: null,
    sseRefreshTimer: null,
    selectedNumbers: new Set(),
    currentItems: [],
    currentIssue: null,
    editingCommentId: null,
    appendingCommentId: null,
    issueCommentsPage: 1,
    issueCommentsPerPage: "10",
    issueCommentsTag: "",
    highlightedCommentId: null,
    commentsAllPage: 1,
    commentsAllPerPage: 10,
    commentsAllIssue: "",
    commentsAllAuthor: "",
    commentsAllTag: "",
    commentsAllSearch: "",
    commentsAllSort: "desc",
    commentsAllIncludeArchived: false,
    commentsAllReqSeq: 0,
    lightboxComparePair: null,
    lightboxCompareActive: false,
    similarCheckTimer: null,
    editingViewRef: null,
    gitHookInstalled: false,
    gitHookAvailable: false,
    pendingDeleteAction: null,
    stagedCreateAttachments: [],
    stagedCommentAttachments: [],
    editMarkedRemoveAttachmentIds: new Set(),
    editCommentMarkedRemoveIds: new Set(),
    editExpectedUpdatedAt: null,
    compactModalSource: "issue",
    inboxActor: "",
    draggedBoardIssue: null,
    inlineEditInFlight: false,
    lastSelfMutationAt: 0,
    listReqSeq: 0,
    detailReqSeq: 0,
    unifiedSearchQuery: "",
    unifiedSearchMode: "grouped",
    unifiedSearchEntity: "",
    unifiedSearchRegex: false,
    unifiedSearchFuzzy: false,
    unifiedSearchExplain: false,
    unifiedSearchIncludeArchived: false,
    unifiedSearchSort: "relevance",
    unifiedSearchPage: 1,
    unifiedSearchReqSeq: 0,
    unifiedSearchDebounce: null,
    paletteSearchTimer: null,
    paletteSearchSeq: 0,
  };

  const editors = {};

  function qs(sel, root = document) { return root.querySelector(sel); }
  function qsa(sel, root = document) { return Array.from(root.querySelectorAll(sel)); }
  function byTestId(id, root = document) { return root.querySelector(`[data-testid="${CSS.escape(id)}"]`); }

  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtTsSec(ts) {
    if (!ts) return "-";
    const s = String(ts).trim();
    if (!s) return "-";
    const m = s.match(/^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})/);
    if (m) return `${m[1]} ${m[2]} UTC`;
    return s;
  }

  function renderCommentTraceabilityHtml(c, prefix = "comment") {
    const tags = Array.isArray(c.tags) ? c.tags : [];
    const hasAny = Boolean(tags.length || c.commit_sha || c.git_branch || c.release_tag || c.release_status || c.commit_url || c.release_url);
    if (!hasAny) return "";
    const parts = [];
    for (const tg of tags) {
      parts.push(`<span class="tag-chip tag-chip-${esc(tg)}" data-testid="${prefix}-tag-${c.id}-${esc(tg)}">#${esc(tg)}</span>`);
    }
    if (c.commit_sha) {
      const shortSha = String(c.commit_sha).slice(0, 10);
      const safeCommitUrl = isSafeClientHref(c.commit_url);
      const shaEl = safeCommitUrl
        ? `<a class="clickable-link mono" href="${esc(safeCommitUrl)}" target="_blank" rel="noopener noreferrer" data-testid="${prefix}-trace-sha-${c.id}" title="${esc(c.commit_sha)}">${esc(shortSha)}</a>`
        : `<code class="mono" data-testid="${prefix}-trace-sha-${c.id}" title="${esc(c.commit_sha)}">${esc(shortSha)}</code>`;
      parts.push(`<span>Commit: ${shaEl}</span>`);
      parts.push(`<button type="button" class="btn btn-sm" data-testid="btn-copy-${prefix}-sha-${c.id}" title="Copy full commit SHA">Copy SHA</button>`);
    }
    if (c.git_branch) {
      parts.push(`<span class="badge" data-testid="${prefix}-trace-branch-${c.id}">branch: ${esc(c.git_branch)}</span>`);
    }
    if (c.release_tag) {
      const safeReleaseUrl = isSafeClientHref(c.release_url);
      const tagEl = safeReleaseUrl
        ? `<a class="clickable-link" href="${esc(safeReleaseUrl)}" target="_blank" rel="noopener noreferrer" data-testid="${prefix}-trace-tag-${c.id}">${esc(c.release_tag)}</a>`
        : `<span class="badge" data-testid="${prefix}-trace-tag-${c.id}">${esc(c.release_tag)}</span>`;
      parts.push(`<span>Release: ${tagEl}</span>`);
    }
    if (c.release_status) {
      parts.push(`<span class="badge trace-status-${esc(c.release_status)}" data-testid="${prefix}-trace-status-${c.id}">${esc(c.release_status)}</span>`);
    }
    return `<div class="trace-row" data-testid="${prefix}-traceability-${c.id}">${parts.join(" ")}</div>`;
  }

  function showGlobalError(msg) {
    const el = byTestId("global-error-banner");
    qs("#global-error-text").textContent = msg;
    el.classList.remove("hidden");
  }
  function clearGlobalError() {
    byTestId("global-error-banner").classList.add("hidden");
  }
  function showNotFoundError(msg) {
    const el = byTestId("issue-not-found-error");
    qs("#issue-not-found-text").textContent = msg;
    el.classList.remove("hidden");
  }
  function clearNotFoundError() {
    byTestId("issue-not-found-error").classList.add("hidden");
  }
  function showModalError(testId, message) {
    const el = byTestId(testId);
    if (!el) return;
    el.textContent = message;
    el.classList.remove("hidden");
  }
  function clearModalError(testId) {
    const el = byTestId(testId);
    if (!el) return;
    el.textContent = "";
    el.classList.add("hidden");
  }

  function renderStagedAttachments(containerTestId, filesArray, removeTestIdPrefix, rowTestIdPrefix) {
    const host = byTestId(containerTestId);
    if (!host) return;
    host.innerHTML = "";
    filesArray.forEach((file, idx) => {
      const row = document.createElement("div");
      row.className = "rel-row";
      row.setAttribute("data-testid", `${rowTestIdPrefix}-${idx}`);
      row.innerHTML = `
        <span><strong>${esc(file.name)}</strong> <span style="color:var(--muted); font-size:12px;">(${file.size} bytes)</span></span>
        <button type="button" class="btn btn-sm btn-danger" data-testid="${removeTestIdPrefix}-${idx}">Remove</button>
      `;
      byTestId(`${removeTestIdPrefix}-${idx}`, row).addEventListener("click", () => {
        filesArray.splice(idx, 1);
        renderStagedAttachments(containerTestId, filesArray, removeTestIdPrefix, rowTestIdPrefix);
      });
      host.appendChild(row);
    });
  }

  async function uploadIssueAttachment(issueNumber, file, description = "", commentId = null, actor = null) {
    const fd = new FormData();
    fd.append("file", file);
    if (description) fd.append("description", description);
    if (commentId !== null && commentId !== undefined) fd.append("comment_id", String(commentId));
    if (actor) fd.append("actor", actor);
    return apiFetch(`/api/issues/${encodeURIComponent(issueNumber)}/attachments`, {
      method: "POST",
      body: fd,
    });
  }

  async function deleteIssueAttachment(issueNumber, attachmentId, commentId = null, actor = null) {
    const params = new URLSearchParams();
    if (commentId !== null && commentId !== undefined) params.set("comment_id", String(commentId));
    if (actor) params.set("actor", actor);
    const qsStr = params.toString() ? `?${params.toString()}` : "";
    return apiFetch(`/api/issues/${encodeURIComponent(issueNumber)}/attachments/${encodeURIComponent(attachmentId)}${qsStr}`, {
      method: "DELETE",
    });
  }

  function resetDetailTransientState(clearComposer = true) {
    byTestId("edit-issue-form").classList.add("hidden");
    const conflictBanner = byTestId("edit-conflict-banner");
    if (conflictBanner) conflictBanner.classList.add("hidden");
    state.editExpectedUpdatedAt = null;
    const editErr = byTestId("edit-validation-error");
    editErr.textContent = "";
    editErr.classList.add("hidden");
    state.editMarkedRemoveAttachmentIds.clear();
    const editAttInput = byTestId("edit-attachments-input");
    if (editAttInput) editAttInput.value = "";
    const editAttList = byTestId("edit-attachments-list");
    if (editAttList) editAttList.innerHTML = "";
    if (editors["edit-desc"]) editors["edit-desc"].discardUploads();

    clearModalError("attachment-upload-error");
    const attFileInput = byTestId("attachment-file-input");
    if (attFileInput) attFileInput.value = "";
    const attDescInput = byTestId("attachment-description-input");
    if (attDescInput) attDescInput.value = "";

    byTestId("detail-add-label-input").value = "";
    const relTypeSel = byTestId("relationship-type-select");
    if (relTypeSel) relTypeSel.value = "blocks";
    byTestId("relationship-target-input").value = "";
    if (state.editingCommentId !== null) {
      const edKey = `edit-comment-${state.editingCommentId}`;
      if (editors[edKey]) {
        editors[edKey].discardUploads();
        delete editors[edKey];
      }
    }
    state.editingCommentId = null;
    if (state.appendingCommentId !== null) {
      const appKey = `append-comment-${state.appendingCommentId}`;
      if (editors[appKey]) {
        editors[appKey].discardUploads();
        delete editors[appKey];
      }
    }
    state.appendingCommentId = null;
    state.editCommentMarkedRemoveIds.clear();

    if (clearComposer) {
      byTestId("comment-author-input").value = "";
      if (editors["new-comment"]) {
        editors["new-comment"].discardUploads();
        editors["new-comment"].clear();
      }
      const syncCb = byTestId("comment-sync-point-checkbox");
      if (syncCb) syncCb.checked = false;
      const statusSel = byTestId("comment-status-select");
      if (statusSel) statusSel.value = "";
      [
        "comment-commit-sha-input",
        "comment-git-branch-input",
        "comment-release-tag-input",
        "comment-release-status-select",
        "comment-commit-url-input",
        "comment-release-url-input",
      ].forEach((tid) => {
        const el = byTestId(tid);
        if (el) el.value = "";
      });
      const diffStatCb = byTestId("comment-diff-stat-checkbox");
      if (diffStatCb) diffStatCb.checked = false;
      document.querySelectorAll(".comment-tag-cb").forEach((cb) => { cb.checked = false; });
      state.issueCommentsTag = "";
      const tagFilterSel = byTestId("issue-comments-tag-filter");
      if (tagFilterSel) tagFilterSel.value = "";
      const cmtErr = byTestId("comment-validation-error");
      cmtErr.textContent = "";
      cmtErr.classList.add("hidden");
      state.stagedCommentAttachments = [];
      const cmtAttInput = byTestId("comment-attachments-input");
      if (cmtAttInput) cmtAttInput.value = "";
      renderStagedAttachments(
        "comment-attachments-staged",
        state.stagedCommentAttachments,
        "btn-remove-comment-staged-attachment",
        "comment-staged-attachment"
      );
    }
  }

  async function apiFetch(url, options = {}) {
    const resp = await fetch(url, options);
    const contentType = resp.headers.get("content-type") || "";
    let body = null;
    if (contentType.includes("application/json")) {
      body = await resp.json();
    } else {
      body = await resp.text();
    }
    if (!resp.ok) {
      const msg = (body && typeof body === "object" && (body.message || body.detail)) || `Request failed (${resp.status})`;
      const err = new Error(msg);
      err.status = resp.status;
      err.payload = body;
      throw err;
    }
    return body;
  }

  // ------------------------------------------------------------------
  // Reusable Rich-Text Editor Component
  // ------------------------------------------------------------------
  const ALLOWED_RICH_TAGS = new Set([
    "p", "br", "hr", "div", "span",
    "strong", "b", "em", "i", "u", "s", "del", "strike",
    "code", "pre",
    "h1", "h2", "h3", "h4", "h5", "h6",
    "blockquote", "ul", "ol", "li",
    "a", "img",
  ]);
  const CANONICAL_RICH_TAG_MAP = { b: "strong", i: "em", strike: "s", del: "s" };
  const WYSIWYG_BLOCK_TAGS = new Set([
    "p", "div", "h1", "h2", "h3", "h4", "h5", "h6",
    "blockquote", "ul", "ol", "pre", "hr",
  ]);
  const VOID_RICH_TAGS = new Set(["br", "hr", "img"]);
  const DROP_RICH_TAGS = new Set([
    "script", "style", "iframe", "object", "embed",
    "svg", "math", "noscript", "template", "form",
  ]);

  function isSafeClientHref(rawHref) {
    const cleaned = String(rawHref || "").replace(/[\x00-\x1f\x7f]+/g, "").trim();
    if (!cleaned) return null;
    const normalized = cleaned.replace(/[\x00-\x20]+/g, "").toLowerCase();
    if (
      normalized.startsWith("http://") ||
      normalized.startsWith("https://") ||
      normalized.startsWith("mailto:")
    ) {
      return cleaned;
    }
    return null;
  }

  function isSafeClientImgSrc(rawSrc) {
    const cleaned = String(rawSrc || "").replace(/[\x00-\x1f\x7f]+/g, "").trim();
    if (!cleaned) return null;
    const normalized = cleaned.replace(/[\x00-\x20]+/g, "");
    const low = normalized.toLowerCase();
    if (low.startsWith("http://") || low.startsWith("https://")) {
      return cleaned;
    }
    if (/^\/api\/assets\/[A-Za-z0-9._-]+$/.test(normalized)) {
      return normalized;
    }
    if (/^data:image\/(?:png|jpeg|jpg|gif|webp|bmp|svg\+xml);base64,[A-Za-z0-9+/=\s]+$/i.test(normalized)) {
      return normalized;
    }
    return null;
  }

  function sanitizeClientNode(node) {
    if (node.nodeType === Node.TEXT_NODE) {
      return esc((node.nodeValue || "").replace(/\u200b/g, ""));
    }
    if (node.nodeType !== Node.ELEMENT_NODE) {
      return "";
    }
    const rawTag = node.tagName.toLowerCase();
    if (DROP_RICH_TAGS.has(rawTag)) {
      return "";
    }
    const tag = CANONICAL_RICH_TAG_MAP[rawTag] || rawTag;
    let childrenHtml = "";
    if (!VOID_RICH_TAGS.has(tag)) {
      for (const child of Array.from(node.childNodes)) {
        childrenHtml += sanitizeClientNode(child);
      }
    }
    if (!ALLOWED_RICH_TAGS.has(tag)) {
      return childrenHtml;
    }
    if (tag === "img") {
      const safeSrc = isSafeClientImgSrc(node.getAttribute("src"));
      if (!safeSrc) return "";
      const altVal = node.getAttribute("alt") || "";
      const assetId = (node.getAttribute("data-asset-id") || "").trim();
      const assetAttr = /^[A-Za-z0-9._-]+$/.test(assetId)
        ? ` data-asset-id="${esc(assetId)}"`
        : "";
      return `<img src="${esc(safeSrc)}" alt="${esc(altVal)}"${assetAttr} />`;
    }
    if (VOID_RICH_TAGS.has(tag)) {
      return `<${tag} />`;
    }
    const attrs = [];
    if (tag === "a") {
      const safeHref = isSafeClientHref(node.getAttribute("href"));
      if (safeHref) {
        attrs.push(`href="${esc(safeHref)}"`);
      }
      const title = (node.getAttribute("title") || "").trim();
      if (title) {
        attrs.push(`title="${esc(title)}"`);
      }
      if ((node.getAttribute("target") || "").trim() === "_blank" && safeHref) {
        attrs.push('target="_blank"');
        attrs.push('rel="noopener noreferrer"');
      }
    } else if (tag === "code" || tag === "pre") {
      const cls = (node.getAttribute("class") || "").trim();
      if (cls && /^[A-Za-z0-9 _-]+$/.test(cls)) {
        attrs.push(`class="${esc(cls)}"`);
      }
    }
    const attrStr = attrs.length > 0 ? " " + attrs.join(" ") : "";
    return `<${tag}${attrStr}>${childrenHtml}</${tag}>`;
  }

  function sanitizeClientHtml(rawHtml) {
    if (!rawHtml) return "";
    const parsed = new DOMParser().parseFromString(String(rawHtml), "text/html");
    let out = "";
    for (const child of Array.from(parsed.body.childNodes)) {
      out += sanitizeClientNode(child);
    }
    return out;
  }

  function normalizeWysiwygHtml(rawHtml) {
    const raw = String(rawHtml || "").replace(/\u200b/g, "");
    if (!raw || !raw.includes("<")) {
      return raw;
    }
    const parsed = new DOMParser().parseFromString(raw, "text/html");
    const body = parsed.body;

    // Strip zero-width spaces emitted as inline-exit sentinels
    const walker = parsed.createTreeWalker(body, NodeFilter.SHOW_TEXT);
    let textNode;
    while ((textNode = walker.nextNode())) {
      if (textNode.nodeValue && textNode.nodeValue.includes("\u200b")) {
        textNode.nodeValue = textNode.nodeValue.replace(/\u200b/g, "");
      }
    }

    // Strip trailing placeholder <br> inside block elements (e.g. <h1><br></h1> -> <h1></h1>)
    for (const el of Array.from(body.querySelectorAll("p, h1, h2, h3, h4, h5, h6, li, blockquote, div"))) {
      while (el.lastChild && el.lastChild.nodeType === Node.TEXT_NODE && el.lastChild.nodeValue === "") {
        el.lastChild.remove();
      }
      const last = el.lastChild;
      if (last && last.nodeType === Node.ELEMENT_NODE && last.tagName.toLowerCase() === "br") {
        last.remove();
      }
    }

    const isMeaningfulInlineNode = (n) =>
      n.nodeType === Node.TEXT_NODE
        ? (n.nodeValue || "").replace(/\u200b/g, "").trim() !== ""
        : !(n.nodeType === Node.ELEMENT_NODE && n.tagName.toLowerCase() === "br");

    // Convert attribute-less <div> wrappers to <p>, splitting around block children and dropping empty lines
    for (const div of Array.from(body.querySelectorAll("div")).reverse()) {
      if (div.attributes.length === 0) {
        const hasBlockInDiv = Array.from(div.children).some((ch) =>
          WYSIWYG_BLOCK_TAGS.has(ch.tagName.toLowerCase())
        );
        if (hasBlockInDiv) {
          const replacementNodes = [];
          let runBuf = [];
          const flushRun = () => {
            if (runBuf.length === 0) return;
            if (runBuf.some(isMeaningfulInlineNode)) {
              const p = parsed.createElement("p");
              for (const n of runBuf) {
                p.appendChild(n);
              }
              replacementNodes.push(p);
            }
            runBuf = [];
          };
          for (const ch of Array.from(div.childNodes)) {
            if (
              ch.nodeType === Node.ELEMENT_NODE &&
              WYSIWYG_BLOCK_TAGS.has(ch.tagName.toLowerCase())
            ) {
              flushRun();
              replacementNodes.push(ch);
            } else {
              runBuf.push(ch);
            }
          }
          flushRun();
          div.replaceWith(...replacementNodes);
        } else {
          const hasMeaningfulContent = Array.from(div.childNodes).some(isMeaningfulInlineNode);
          if (!hasMeaningfulContent) {
            div.remove();
          } else {
            const p = parsed.createElement("p");
            while (div.firstChild) {
              p.appendChild(div.firstChild);
            }
            div.replaceWith(p);
          }
        }
      }
    }

    const hasBlockChild = Array.from(body.children).some((el) =>
      WYSIWYG_BLOCK_TAGS.has(el.tagName.toLowerCase())
    );
    const hasTopImg = Array.from(body.children).some(
      (el) => el.tagName.toLowerCase() === "img"
    );

    if (hasBlockChild || hasTopImg) {
      const rebuilt = [];
      let inlineBuf = [];
      const flushInline = () => {
        if (inlineBuf.length === 0) return;
        const hasMeaningful = inlineBuf.some(isMeaningfulInlineNode);
        if (hasMeaningful) {
          const p = parsed.createElement("p");
          for (const n of inlineBuf) {
            p.appendChild(n);
          }
          rebuilt.push(p);
        }
        inlineBuf = [];
      };
      for (const child of Array.from(body.childNodes)) {
        if (
          child.nodeType === Node.ELEMENT_NODE &&
          WYSIWYG_BLOCK_TAGS.has(child.tagName.toLowerCase())
        ) {
          flushInline();
          rebuilt.push(child);
        } else if (
          child.nodeType === Node.ELEMENT_NODE &&
          child.tagName.toLowerCase() === "img"
        ) {
          flushInline();
          const p = parsed.createElement("p");
          p.appendChild(child);
          rebuilt.push(p);
        } else {
          inlineBuf.push(child);
        }
      }
      flushInline();
      body.innerHTML = "";
      for (const n of rebuilt) {
        body.appendChild(n);
      }
    }

    let out = "";
    for (const child of Array.from(body.childNodes)) {
      out += sanitizeClientNode(child);
    }
    return out;
  }

  function createRichEditor(prefix, initialHtml = "") {
    const wrapper = document.createElement("div");
    wrapper.className = "rt-container";
    wrapper.innerHTML = `
      <div class="rt-toolbar" data-testid="${prefix}-toolbar">
        <button type="button" class="btn" data-testid="${prefix}-btn-bold" title="Bold"><strong>B</strong></button>
        <button type="button" class="btn" data-testid="${prefix}-btn-italic" title="Italic"><em>I</em></button>
        <button type="button" class="btn" data-testid="${prefix}-btn-underline" title="Underline"><u>U</u></button>
        <button type="button" class="btn" data-testid="${prefix}-btn-strike" title="Strikethrough"><s>S</s></button>
        <button type="button" class="btn" data-testid="${prefix}-btn-code" title="Inline code">&lt;/&gt;</button>
        <button type="button" class="btn" data-testid="${prefix}-btn-codeblock" title="Code block">Code Block</button>
        <select data-testid="${prefix}-heading-level" title="Heading level">
          <option value="h1">H1</option>
          <option value="h2" selected>H2</option>
          <option value="h3">H3</option>
        </select>
        <button type="button" class="btn" data-testid="${prefix}-btn-heading" title="Heading">Heading</button>
        <button type="button" class="btn" data-testid="${prefix}-btn-quote" title="Blockquote">Quote</button>
        <button type="button" class="btn" data-testid="${prefix}-btn-ul" title="Bulleted list">&bull; List</button>
        <button type="button" class="btn" data-testid="${prefix}-btn-ol" title="Numbered list">1. List</button>
        <button type="button" class="btn" data-testid="${prefix}-btn-link" title="Insert link">Link</button>
        <button type="button" class="btn" data-testid="${prefix}-btn-image" title="Insert image">Image</button>
        <button type="button" class="btn" data-testid="${prefix}-btn-source" title="Toggle HTML source">HTML</button>
      </div>
      <div class="rt-popover hidden" data-testid="${prefix}-link-popover">
        <input type="text" data-testid="${prefix}-link-text" placeholder="Link text" style="width:160px;" />
        <input type="text" data-testid="${prefix}-link-url" placeholder="https://example.com" style="width:220px;" />
        <button type="button" class="btn btn-primary btn-sm" data-testid="${prefix}-link-insert">Insert Link</button>
      </div>
      <div class="rt-popover hidden" data-testid="${prefix}-image-popover">
        <input type="file" accept="image/*" data-testid="${prefix}-image-file" aria-label="Upload image into rich-text editor" />
        <input type="text" data-testid="${prefix}-image-src" placeholder="Image URL or data:image/... URI" style="width:220px;" />
        <input type="text" data-testid="${prefix}-image-alt" placeholder="Alt text" style="width:140px;" />
        <button type="button" class="btn btn-primary btn-sm" data-testid="${prefix}-image-insert">Insert Image</button>
      </div>
      <div class="rt-editor" contenteditable="true" data-testid="${prefix}-editor"></div>
      <textarea class="rt-html-input hidden" data-testid="${prefix}-html-input"></textarea>
    `;

    const editorEl = byTestId(`${prefix}-editor`, wrapper);
    const htmlInput = byTestId(`${prefix}-html-input`, wrapper);
    const linkPopover = byTestId(`${prefix}-link-popover`, wrapper);
    const imagePopover = byTestId(`${prefix}-image-popover`, wrapper);
    let sourceMode = false;
    let lastSurface = "editor";
    let savedRange = null;

    const safeInitial = sanitizeClientHtml(initialHtml || "");
    editorEl.innerHTML = safeInitial;
    htmlInput.value = safeInitial;

    function syncFromEditor() {
      htmlInput.value = editorEl.innerHTML.replace(/\u200b/g, "");
      lastSurface = "editor";
    }
    function syncFromHtmlInput() {
      editorEl.innerHTML = sanitizeClientHtml(htmlInput.value);
      lastSurface = "html";
    }
    function saveSelection() {
      const sel = window.getSelection();
      if (
        sel &&
        sel.rangeCount > 0 &&
        editorEl.contains(sel.anchorNode) &&
        editorEl.contains(sel.focusNode)
      ) {
        savedRange = sel.getRangeAt(0).cloneRange();
      }
    }
    function hasActiveOrSavedRange() {
      const liveSel = window.getSelection();
      const hasLive = Boolean(
        document.activeElement === editorEl &&
        liveSel &&
        liveSel.rangeCount > 0 &&
        editorEl.contains(liveSel.anchorNode) &&
        editorEl.contains(liveSel.focusNode)
      );
      const hasSaved = Boolean(
        savedRange &&
        editorEl.contains(savedRange.startContainer) &&
        editorEl.contains(savedRange.endContainer)
      );
      return hasLive || hasSaved;
    }
    function focusEditorWithSavedSelection() {
      const liveSel = window.getSelection();
      const hasLive = Boolean(
        document.activeElement === editorEl &&
        liveSel &&
        liveSel.rangeCount > 0 &&
        editorEl.contains(liveSel.anchorNode) &&
        editorEl.contains(liveSel.focusNode)
      );
      const rangeToRestore = hasLive
        ? liveSel.getRangeAt(0).cloneRange()
        : (savedRange &&
           editorEl.contains(savedRange.startContainer) &&
           editorEl.contains(savedRange.endContainer)
            ? savedRange
            : null);
      editorEl.focus();
      if (rangeToRestore) {
        const sel = window.getSelection();
        if (sel) {
          sel.removeAllRanges();
          sel.addRange(rangeToRestore);
        }
        savedRange = rangeToRestore.cloneRange();
      }
    }

    editorEl.addEventListener("input", () => {
      syncFromEditor();
      saveSelection();
    });
    editorEl.addEventListener("keyup", saveSelection);
    editorEl.addEventListener("mouseup", saveSelection);
    editorEl.addEventListener("paste", (e) => {
      if (e.clipboardData && e.clipboardData.types.includes("text/html")) {
        e.preventDefault();
        const pastedHtml = e.clipboardData.getData("text/html");
        insertHtmlAtCaret(sanitizeClientHtml(pastedHtml));
      }
    });
    htmlInput.addEventListener("input", syncFromHtmlInput);
    htmlInput.addEventListener("change", syncFromHtmlInput);

    function insertHtmlAtCaret(htmlStr, exitInline = false) {
      const safeHtml = sanitizeClientHtml(htmlStr);
      const hadRange = hasActiveOrSavedRange();
      if (hadRange) {
        focusEditorWithSavedSelection();
        const sel = window.getSelection();
        if (sel && sel.rangeCount > 0 && editorEl.contains(sel.anchorNode)) {
          const range = sel.getRangeAt(0);
          range.deleteContents();
          const sc = range.startContainer;
          if (
            sc &&
            sc !== editorEl &&
            sc.nodeType === Node.ELEMENT_NODE &&
            sc.childNodes.length === 1 &&
            sc.firstChild.nodeType === Node.ELEMENT_NODE &&
            sc.firstChild.tagName.toLowerCase() === "br"
          ) {
            sc.innerHTML = "";
            range.setStart(sc, 0);
            range.collapse(true);
          }
          const frag = range.createContextualFragment(safeHtml);
          const lastNode = frag.lastChild;
          range.insertNode(frag);
          if (lastNode) {
            const newRange = document.createRange();
            if (exitInline && lastNode.parentNode) {
              const zwsp = document.createTextNode("\u200b");
              lastNode.parentNode.insertBefore(zwsp, lastNode.nextSibling);
              newRange.setStart(zwsp, 1);
            } else {
              newRange.setStartAfter(lastNode);
            }
            newRange.collapse(true);
            sel.removeAllRanges();
            sel.addRange(newRange);
            savedRange = newRange.cloneRange();
          }
        } else {
          editorEl.insertAdjacentHTML("beforeend", safeHtml);
          if (exitInline) {
            const zwsp = document.createTextNode("\u200b");
            editorEl.appendChild(zwsp);
            const newRange = document.createRange();
            newRange.setStart(zwsp, 1);
            newRange.collapse(true);
            const sel2 = window.getSelection();
            if (sel2) {
              sel2.removeAllRanges();
              sel2.addRange(newRange);
            }
            savedRange = newRange.cloneRange();
          }
        }
      } else {
        editorEl.insertAdjacentHTML("beforeend", safeHtml);
        if (exitInline) {
          const zwsp = document.createTextNode("\u200b");
          editorEl.appendChild(zwsp);
          const newRange = document.createRange();
          newRange.setStart(zwsp, 1);
          newRange.collapse(true);
          editorEl.focus();
          const sel2 = window.getSelection();
          if (sel2) {
            sel2.removeAllRanges();
            sel2.addRange(newRange);
          }
          savedRange = newRange.cloneRange();
        }
      }
      syncFromEditor();
    }

    function wrapOrInsertTag(tagName, placeholder) {
      const hadRange = hasActiveOrSavedRange();
      if (hadRange) {
        focusEditorWithSavedSelection();
      }
      const sel = window.getSelection();
      const selected = hadRange && sel && editorEl.contains(sel.anchorNode) ? sel.toString() : "";
      const inner = selected ? esc(selected) : placeholder;
      insertHtmlAtCaret(`<${tagName}>${inner}</${tagName}>`, tagName === "code");
    }

    // Keep selection when clicking toolbar buttons
    qsa(".rt-toolbar button", wrapper).forEach((btn) => {
      btn.addEventListener("mousedown", (e) => e.preventDefault());
    });
    byTestId(`${prefix}-heading-level`, wrapper).addEventListener("mousedown", saveSelection);

    byTestId(`${prefix}-btn-bold`, wrapper).addEventListener("click", () => {
      focusEditorWithSavedSelection();
      document.execCommand("bold", false, null);
      syncFromEditor();
      saveSelection();
    });
    byTestId(`${prefix}-btn-italic`, wrapper).addEventListener("click", () => {
      focusEditorWithSavedSelection();
      document.execCommand("italic", false, null);
      syncFromEditor();
      saveSelection();
    });
    byTestId(`${prefix}-btn-underline`, wrapper).addEventListener("click", () => {
      focusEditorWithSavedSelection();
      document.execCommand("underline", false, null);
      syncFromEditor();
      saveSelection();
    });
    byTestId(`${prefix}-btn-strike`, wrapper).addEventListener("click", () => {
      focusEditorWithSavedSelection();
      document.execCommand("strikeThrough", false, null);
      syncFromEditor();
      saveSelection();
    });
    byTestId(`${prefix}-btn-code`, wrapper).addEventListener("click", () => {
      wrapOrInsertTag("code", "code");
    });
    byTestId(`${prefix}-btn-codeblock`, wrapper).addEventListener("click", () => {
      const hadRange = hasActiveOrSavedRange();
      if (hadRange) {
        focusEditorWithSavedSelection();
      }
      const sel = window.getSelection();
      const selected = hadRange && sel && editorEl.contains(sel.anchorNode) ? sel.toString() : "";
      insertHtmlAtCaret(`<pre><code>${esc(selected || "code block")}</code></pre>`);
    });
    byTestId(`${prefix}-btn-heading`, wrapper).addEventListener("click", () => {
      const lvl = byTestId(`${prefix}-heading-level`, wrapper).value || "h2";
      focusEditorWithSavedSelection();
      const sel = window.getSelection();
      const selected = sel ? sel.toString().trim() : "";
      if (selected) {
        insertHtmlAtCaret(`<${lvl}>${esc(selected)}</${lvl}>`);
      } else {
        document.execCommand("formatBlock", false, lvl);
        if (!editorEl.querySelector(lvl)) {
          insertHtmlAtCaret(`<${lvl}>Heading</${lvl}>`);
        }
      }
      syncFromEditor();
      saveSelection();
    });
    byTestId(`${prefix}-btn-quote`, wrapper).addEventListener("click", () => {
      focusEditorWithSavedSelection();
      const sel = window.getSelection();
      const selected = sel ? sel.toString().trim() : "";
      if (selected) {
        insertHtmlAtCaret(`<blockquote>${esc(selected)}</blockquote>`);
      } else {
        document.execCommand("formatBlock", false, "blockquote");
        if (!editorEl.querySelector("blockquote")) {
          insertHtmlAtCaret("<blockquote>Quote</blockquote>");
        }
      }
      syncFromEditor();
      saveSelection();
    });
    byTestId(`${prefix}-btn-ul`, wrapper).addEventListener("click", () => {
      focusEditorWithSavedSelection();
      document.execCommand("insertUnorderedList", false, null);
      syncFromEditor();
      saveSelection();
    });
    byTestId(`${prefix}-btn-ol`, wrapper).addEventListener("click", () => {
      focusEditorWithSavedSelection();
      document.execCommand("insertOrderedList", false, null);
      syncFromEditor();
      saveSelection();
    });

    byTestId(`${prefix}-btn-link`, wrapper).addEventListener("click", () => {
      saveSelection();
      imagePopover.classList.add("hidden");
      linkPopover.classList.toggle("hidden");
    });
    byTestId(`${prefix}-link-insert`, wrapper).addEventListener("click", () => {
      const linkText = byTestId(`${prefix}-link-text`, wrapper).value.trim();
      const linkUrl = byTestId(`${prefix}-link-url`, wrapper).value.trim();
      if (!linkUrl) return;
      insertHtmlAtCaret(`<a href="${esc(linkUrl)}">${esc(linkText || linkUrl)}</a>`, true);
      byTestId(`${prefix}-link-text`, wrapper).value = "";
      byTestId(`${prefix}-link-url`, wrapper).value = "";
      linkPopover.classList.add("hidden");
    });

    byTestId(`${prefix}-btn-image`, wrapper).addEventListener("click", () => {
      saveSelection();
      linkPopover.classList.add("hidden");
      imagePopover.classList.toggle("hidden");
    });

    const uploadedAssetIds = new Set();
    const imageFileInput = byTestId(`${prefix}-image-file`, wrapper);
    imageFileInput.addEventListener("change", async () => {
      const file = imageFileInput.files && imageFileInput.files[0];
      if (!file) return;
      const altInput = byTestId(`${prefix}-image-alt`, wrapper);
      const altVal = altInput.value.trim() || file.name;
      const fd = new FormData();
      fd.append("file", file);
      fd.append("alt", altVal);
      try {
        const asset = await apiFetch("/api/assets", { method: "POST", body: fd });
        if (asset && asset.asset_id) uploadedAssetIds.add(String(asset.asset_id));
        insertHtmlAtCaret(
          `<img src="${esc(asset.url)}" alt="${esc(asset.alt || altVal)}" data-asset-id="${esc(asset.asset_id)}" />`
        );
        imageFileInput.value = "";
        altInput.value = "";
        imagePopover.classList.add("hidden");
      } catch (err) {
        showGlobalError(err.message);
      }
    });

    byTestId(`${prefix}-image-insert`, wrapper).addEventListener("click", () => {
      const srcVal = byTestId(`${prefix}-image-src`, wrapper).value.trim();
      const altVal = byTestId(`${prefix}-image-alt`, wrapper).value.trim();
      if (!srcVal) return;
      insertHtmlAtCaret(`<img src="${esc(srcVal)}" alt="${esc(altVal)}" />`);
      byTestId(`${prefix}-image-src`, wrapper).value = "";
      byTestId(`${prefix}-image-alt`, wrapper).value = "";
      imagePopover.classList.add("hidden");
    });

    byTestId(`${prefix}-btn-source`, wrapper).addEventListener("click", () => {
      sourceMode = !sourceMode;
      if (sourceMode) {
        htmlInput.value = editorEl.innerHTML.replace(/\u200b/g, "");
        htmlInput.classList.remove("hidden");
        editorEl.classList.add("hidden");
      } else {
        const safeHtml = sanitizeClientHtml(htmlInput.value);
        editorEl.innerHTML = safeHtml;
        htmlInput.value = safeHtml;
        htmlInput.classList.add("hidden");
        editorEl.classList.remove("hidden");
      }
    });

    const api = {
      el: wrapper,
      setValue(val) {
        const safeVal = sanitizeClientHtml(val || "");
        editorEl.innerHTML = safeVal;
        htmlInput.value = safeVal;
        savedRange = null;
        lastSurface = "editor";
        sourceMode = false;
        htmlInput.classList.add("hidden");
        editorEl.classList.remove("hidden");
        linkPopover.classList.add("hidden");
        imagePopover.classList.add("hidden");
        const lt = byTestId(`${prefix}-link-text`, wrapper);
        const lu = byTestId(`${prefix}-link-url`, wrapper);
        const isrc = byTestId(`${prefix}-image-src`, wrapper);
        const ialt = byTestId(`${prefix}-image-alt`, wrapper);
        const ifile = byTestId(`${prefix}-image-file`, wrapper);
        const hSel = byTestId(`${prefix}-heading-level`, wrapper);
        if (lt) lt.value = "";
        if (lu) lu.value = "";
        if (isrc) isrc.value = "";
        if (ialt) ialt.value = "";
        if (ifile) ifile.value = "";
        if (hSel) hSel.value = "h2";
      },
      getValue() {
        if (sourceMode || lastSurface === "html") {
          return htmlInput.value;
        }
        return normalizeWysiwygHtml(editorEl.innerHTML);
      },
      clear() {
        this.setValue("");
      },
      async commitUploads(finalHtml) {
        if (uploadedAssetIds.size === 0) return;
        const bodyStr = String(finalHtml ?? this.getValue());
        const unused = Array.from(uploadedAssetIds).filter((aid) => !bodyStr.includes(aid));
        uploadedAssetIds.clear();
        for (const aid of unused) {
          try {
            await fetch(`/api/assets/${encodeURIComponent(aid)}`, { method: "DELETE" });
          } catch (_) {}
        }
      },
      async discardUploads() {
        if (uploadedAssetIds.size === 0) return;
        const toDelete = Array.from(uploadedAssetIds);
        uploadedAssetIds.clear();
        for (const aid of toDelete) {
          try {
            await fetch(`/api/assets/${encodeURIComponent(aid)}`, { method: "DELETE" });
          } catch (_) {}
        }
      },
    };
    editors[prefix] = api;
    return api;
  }

  // Prevent normal Enter key from creating newlines in single-line summary textareas
  function bindSingleLineGuard(el) {
    el.addEventListener("keydown", (e) => {
      if (e.key === "Enter") e.preventDefault();
    });
  }

  // ------------------------------------------------------------------
  // Navigation & List Loading
  // ------------------------------------------------------------------
  function buildFilterQueryParams(includePagination = true) {
    const params = new URLSearchParams();
    if (includePagination) {
      params.set("page", String(state.page));
      params.set("per_page", String(state.per_page));
    }
    params.set("sort_by", state.sort_by);
    params.set("sort_order", state.sort_order);
    if (state.search) params.set("search", state.search);
    if (state.status) params.set("status", state.status);
    if (state.priority) params.set("priority", state.priority);
    if (state.issue_type) params.set("issue_type", state.issue_type);
    if (state.label) params.set("label", state.label);
    if (state.assignee) params.set("assignee", state.assignee);
    if (state.reporter) params.set("reporter", state.reporter);
    if (state.milestone) params.set("milestone", state.milestone);
    if (state.created_from) params.set("created_from", state.created_from);
    if (state.created_to) params.set("created_to", state.created_to);
    if (state.updated_from) params.set("updated_from", state.updated_from);
    if (state.updated_to) params.set("updated_to", state.updated_to);
    if (state.archived === "include") params.set("include_archived", "true");
    else if (state.archived === "only") params.set("archived_only", "true");
    else params.set("include_archived", "false");
    if (state.ready_only) params.set("ready_only", "true");
    if (state.parent_number) params.set("parent_number", state.parent_number);
    return params;
  }

  function syncStateFromFilterInputs() {
    state.search = byTestId("search-input").value.trim();
    state.status = byTestId("filter-status").value;
    state.priority = byTestId("filter-priority").value;
    state.issue_type = byTestId("filter-type").value;
    state.label = byTestId("filter-label").value.trim();
    state.assignee = byTestId("filter-assignee").value.trim();
    state.reporter = byTestId("filter-reporter").value.trim();
    state.milestone = byTestId("filter-milestone").value.trim();
    state.created_from = byTestId("filter-created-from").value;
    state.created_to = byTestId("filter-created-to").value;
    state.updated_from = byTestId("filter-updated-from").value;
    state.updated_to = byTestId("filter-updated-to").value;
    state.archived = byTestId("filter-archived").value;
    const fParent = byTestId("filter-parent");
    state.parent_number = fParent ? fParent.value.trim() : "";
    const fReady = byTestId("filter-ready-only");
    state.ready_only = Boolean(fReady && fReady.checked);
    state.sort_by = byTestId("sort-by-select").value;
    state.sort_order = byTestId("sort-order-select").value;
    state.per_page = parseInt(byTestId("pagination-per-page").value, 10) || 10;
  }

  function updateBulkBar() {
    const count = state.selectedNumbers.size;
    const bar = byTestId("bulk-actions-bar");
    byTestId("bulk-selected-count").textContent = `${count} selected`;
    if (count > 0) bar.classList.remove("hidden");
    else bar.classList.add("hidden");

    const selectAll = byTestId("select-all-issues");
    const selectableItems = state.currentItems.filter((it) => it.issue_type !== "repo");
    if (selectableItems.length > 0 && selectableItems.every((it) => state.selectedNumbers.has(it.number))) {
      selectAll.checked = true;
    } else {
      selectAll.checked = false;
    }
  }

  async function loadIssues(opts = {}) {
    if (!opts.preserveError) clearGlobalError();
    const seq = ++state.listReqSeq;
    const params = buildFilterQueryParams(true);
    try {
      const data = await apiFetch(`/api/issues?${params.toString()}`);
      if (seq !== state.listReqSeq) return;
      state.page = data.page;
      state.currentItems = data.items || [];
      if (data.total === 0) {
        state.selectedNumbers.clear();
      } else if ((data.total_pages || 1) <= 1) {
        const visibleNums = new Set(state.currentItems.map((it) => it.number));
        for (const selNum of Array.from(state.selectedNumbers)) {
          if (!visibleNums.has(selNum)) state.selectedNumbers.delete(selNum);
        }
      }
      const tbody = qs("#issue-table-body");
      tbody.innerHTML = "";
      state.activeRowIdx = -1;
      const emptyEl = byTestId("issue-list-empty");
      if (state.currentItems.length === 0) {
        emptyEl.classList.remove("hidden");
      } else {
        emptyEl.classList.add("hidden");
        for (const item of state.currentItems) {
          const tr = document.createElement("tr");
          tr.setAttribute("data-testid", `issue-row-${item.number}`);
          const isRepoRow = item.issue_type === "repo";
          if (isRepoRow) state.selectedNumbers.delete(item.number);
          const checked = !isRepoRow && state.selectedNumbers.has(item.number) ? "checked" : "";
          const labelsHtml = (item.labels || [])
            .map((l) => `<span class="label-chip">${esc(l)}</span>`)
            .join("");
          const clProg = item.checklist_progress || { done: 0, total: 0 };
          const clBadge = clProg.total > 0
            ? ` <span class="badge" data-testid="issue-checklist-progress-${item.number}">${clProg.done}/${clProg.total}</span>`
            : "";
          const readyBadge = item.is_ready
            ? ` <span class="badge badge-ready" data-testid="issue-ready-badge-${item.number}">ready</span>`
            : "";
          const parentBadge = item.parent_number
            ? ` <span class="badge" data-testid="issue-parent-badge-${item.number}">parent:#${esc(item.parent_number)}</span>`
            : "";
          const claimBtn = item.is_ready
            ? ` <button type="button" class="btn btn-sm" data-testid="btn-claim-issue-${item.number}">Claim</button>`
            : "";
          const INLINE_STATUSES = ["open", "in_progress", "in_review", "blocked", "on_hold", "resolved", "closed", "canceled"];
          const INLINE_PRIORITIES = ["low", "medium", "high", "critical"];
          const inlineStatusSelectHtml = item.issue_type !== "repo"
            ? `<select class="inline-quick-select" data-testid="inline-status-${item.number}" aria-label="Quick change status for #${item.number}">${INLINE_STATUSES.map((s) => `<option value="${s}" ${s === item.status ? "selected" : ""}>${s}</option>`).join("")}</select>`
            : "";
          const inlinePrioritySelectHtml = `<select class="inline-quick-select" data-testid="inline-priority-${item.number}" aria-label="Quick change priority for #${item.number}">${INLINE_PRIORITIES.map((p) => `<option value="${p}" ${p === item.priority ? "selected" : ""}>${p}</option>`).join("")}</select>`;
          tr.innerHTML = `
            <td><input type="checkbox" data-testid="issue-checkbox-${item.number}" aria-label="Select issue #${item.number}" ${checked} ${isRepoRow ? 'disabled title="Singleton repo ticket cannot be bulk-modified"' : ""} /></td>
            <td><a class="clickable-link" data-testid="issue-number-${item.number}">${esc(item.display_id)}</a></td>
            <td><a class="clickable-link" data-testid="issue-summary-${item.number}">${esc(item.summary)}</a>${item.archived ? ' <span class="badge">archived</span>' : ''}${readyBadge}${clBadge}${parentBadge}${claimBtn}</td>
            <td><div class="inline-cell-wrap"><span class="badge status-${esc(item.status)}" data-testid="issue-status-${item.number}">${esc(item.status)}</span>${inlineStatusSelectHtml}</div></td>
            <td><div class="inline-cell-wrap"><span class="badge priority-${esc(item.priority)}" data-testid="issue-priority-${item.number}">${esc(item.priority)}</span>${inlinePrioritySelectHtml}</div></td>
            <td><span class="badge type-${esc(item.issue_type)}" data-testid="issue-type-${item.number}">${esc(item.issue_type)}</span></td>
            <td data-testid="issue-labels-${item.number}">${labelsHtml}</td>
            <td><div class="inline-cell-wrap"><span data-testid="issue-assignee-${item.number}">${esc(item.assignee || "-")}</span><button type="button" class="inline-edit-btn" data-testid="inline-assignee-btn-${item.number}" aria-label="Quick edit assignee for #${item.number}" title="Quick edit assignee">&#9998;</button></div></td>
            <td data-testid="issue-comments-count-${item.number}">${item.comment_count}</td>
            <td data-testid="issue-attachments-count-${item.number}">${item.attachment_count ?? 0}</td>
            <td class="mono" data-testid="issue-updated-${item.number}" title="Created: ${esc(item.created_at)} | Updated: ${esc(item.updated_at)}">${esc(fmtTsSec(item.updated_at))}</td>
          `;
          byTestId(`issue-checkbox-${item.number}`, tr).addEventListener("change", (e) => {
            if (e.target.checked) state.selectedNumbers.add(item.number);
            else state.selectedNumbers.delete(item.number);
            updateBulkBar();
          });
          byTestId(`issue-number-${item.number}`, tr).addEventListener("click", () => openIssueDetail(item.number));
          byTestId(`issue-summary-${item.number}`, tr).addEventListener("click", () => openIssueDetail(item.number));
          const inlStatus = byTestId(`inline-status-${item.number}`, tr);
          if (inlStatus) {
            inlStatus.addEventListener("change", async (e) => {
              e.stopPropagation();
              state.inlineEditInFlight = true;
              try {
                state.lastSelfMutationAt = Date.now();
                const updated = await apiFetch(`/api/issues/${item.number}`, {
                  method: "PATCH",
                  headers: { "Content-Type": "application/json", "If-Match": String(item.updated_at || "") },
                  body: JSON.stringify({ status: e.target.value }),
                });
                item.status = updated.status;
                item.updated_at = updated.updated_at;
                const stBadge = byTestId(`issue-status-${item.number}`, tr);
                if (stBadge) {
                  stBadge.textContent = updated.status;
                  stBadge.className = `badge status-${updated.status}`;
                }
                const updCell = byTestId(`issue-updated-${item.number}`, tr);
                if (updCell) updCell.textContent = fmtTsSec(updated.updated_at);
                state.lastSelfMutationAt = Date.now();
                if (state.sseRefreshTimer) {
                  clearTimeout(state.sseRefreshTimer);
                  state.sseRefreshTimer = null;
                }
                refreshInboxBadge();
              } catch (err) {
                showGlobalError(err.message);
                await loadIssues({ preserveError: true });
              } finally {
                state.inlineEditInFlight = false;
              }
            });
          }
          const inlPrio = byTestId(`inline-priority-${item.number}`, tr);
          if (inlPrio) {
            inlPrio.addEventListener("change", async (e) => {
              e.stopPropagation();
              state.inlineEditInFlight = true;
              try {
                state.lastSelfMutationAt = Date.now();
                const updated = await apiFetch(`/api/issues/${item.number}`, {
                  method: "PATCH",
                  headers: { "Content-Type": "application/json", "If-Match": String(item.updated_at || "") },
                  body: JSON.stringify({ priority: e.target.value }),
                });
                item.priority = updated.priority;
                item.updated_at = updated.updated_at;
                const prBadge = byTestId(`issue-priority-${item.number}`, tr);
                if (prBadge) {
                  prBadge.textContent = updated.priority;
                  prBadge.className = `badge priority-${updated.priority}`;
                }
                const updCell = byTestId(`issue-updated-${item.number}`, tr);
                if (updCell) updCell.textContent = fmtTsSec(updated.updated_at);
                state.lastSelfMutationAt = Date.now();
                if (state.sseRefreshTimer) {
                  clearTimeout(state.sseRefreshTimer);
                  state.sseRefreshTimer = null;
                }
              } catch (err) {
                showGlobalError(err.message);
                await loadIssues({ preserveError: true });
              } finally {
                state.inlineEditInFlight = false;
              }
            });
          }
          const inlAssBtn = byTestId(`inline-assignee-btn-${item.number}`, tr);
          if (inlAssBtn) {
            inlAssBtn.addEventListener("click", (e) => {
              e.stopPropagation();
              const wrap = inlAssBtn.parentElement;
              if (!wrap || wrap.querySelector("input")) return;
              const inp = document.createElement("input");
              inp.type = "text";
              inp.value = item.assignee || "";
              inp.placeholder = "assignee";
              inp.setAttribute("data-testid", `inline-assignee-input-${item.number}`);
              inp.setAttribute("aria-label", `Assignee for #${item.number}`);
              inp.style.width = "88px";
              inp.style.padding = "2px 4px";
              inp.style.fontSize = "11px";
              let saved = false;
              const commitAssignee = async () => {
                if (saved) return;
                saved = true;
                state.inlineEditInFlight = true;
                const val = inp.value.trim();
                try {
                  state.lastSelfMutationAt = Date.now();
                  const updated = await apiFetch(`/api/issues/${item.number}`, {
                    method: "PATCH",
                    headers: { "Content-Type": "application/json", "If-Match": String(item.updated_at || "") },
                    body: JSON.stringify({ assignee: val || null }),
                  });
                  item.assignee = updated.assignee;
                  item.updated_at = updated.updated_at;
                  const assSpan = byTestId(`issue-assignee-${item.number}`, tr);
                  if (assSpan) assSpan.textContent = updated.assignee || "-";
                  const updCell = byTestId(`issue-updated-${item.number}`, tr);
                  if (updCell) updCell.textContent = fmtTsSec(updated.updated_at);
                  if (inp.parentElement) inp.remove();
                  state.lastSelfMutationAt = Date.now();
                  if (state.sseRefreshTimer) {
                    clearTimeout(state.sseRefreshTimer);
                    state.sseRefreshTimer = null;
                  }
                } catch (err) {
                  showGlobalError(err.message);
                  await loadIssues({ preserveError: true });
                } finally {
                  state.inlineEditInFlight = false;
                }
              };
              inp.addEventListener("keydown", (ev) => {
                if (ev.key === "Enter") { ev.preventDefault(); commitAssignee(); }
                else if (ev.key === "Escape") { saved = true; loadIssues(); }
              });
              inp.addEventListener("blur", () => { commitAssignee(); });
              wrap.appendChild(inp);
              inp.focus();
              inp.select();
            });
          }
          const cBtn = byTestId(`btn-claim-issue-${item.number}`, tr);
          if (cBtn) {
            cBtn.addEventListener("click", async (e) => {
              e.stopPropagation();
              try {
                const claimed = await apiFetch(`/api/issues/${item.number}/claim`, { method: "POST" });
                openIssueDetail(claimed.number);
              } catch (err) {
                showGlobalError(err.message);
              }
            });
          }
          tbody.appendChild(tr);
        }
      }

      byTestId("pagination-total-count").textContent = String(data.total);
      byTestId("pagination-info").textContent = `Page ${data.page} of ${data.total_pages}`;
      byTestId("pagination-first").disabled = !data.has_prev;
      byTestId("pagination-prev").disabled = !data.has_prev;
      byTestId("pagination-next").disabled = !data.has_next;
      byTestId("pagination-last").disabled = !data.has_next;
      state.lastTotalPages = data.total_pages;
      updateBulkBar();
    } catch (err) {
      if (seq !== state.listReqSeq) return;
      showGlobalError(err.message);
    }
  }

  function setHashRoute(hashStr, replace = false) {
    if (window.location.hash !== hashStr) {
      try {
        if (replace) window.history.replaceState(null, "", hashStr);
        else window.history.pushState(null, "", hashStr);
      } catch (_) {
        window.location.hash = hashStr;
      }
    }
  }

  function showOnlySection(sectionId) {
    ["#list-view", "#inbox-view", "#search-view", "#board-view", "#stats-view", "#comments-view", "#resume-view", "#ops-view", "#detail-view"].forEach((id) => {
      const el = qs(id);
      if (el) {
        if (id === sectionId) el.classList.remove("hidden");
        else el.classList.add("hidden");
      }
    });
  }

  async function refreshInboxBadge() {
    try {
      const actorParam = state.inboxActor ? `?actor=${encodeURIComponent(state.inboxActor)}` : "";
      const feed = await apiFetch(`/api/inbox${actorParam}`);
      const badge = byTestId("nav-inbox-badge");
      if (badge) {
        const cnt = Number(feed.total_attention || 0);
        badge.textContent = String(cnt);
        if (cnt > 0) badge.classList.remove("hidden");
        else badge.classList.add("hidden");
      }
      return feed;
    } catch (_) {
      return null;
    }
  }

  function showInboxView(opts = {}) {
    state.detailReqSeq += 1;
    state.activeView = "inbox";
    clearNotFoundError();
    resetDetailTransientState(true);
    showOnlySection("#inbox-view");
    state.currentIssue = null;
    if (!opts.skipHash) setHashRoute("#/inbox");
    loadInboxView();
  }

  async function loadInboxView() {
    clearGlobalError();
    const actorInput = byTestId("inbox-actor-filter");
    const actorVal = actorInput ? actorInput.value.trim() : "";
    state.inboxActor = actorVal;
    const qsStr = actorVal ? `?actor=${encodeURIComponent(actorVal)}` : "";
    try {
      const feed = await apiFetch(`/api/inbox${qsStr}`);
      const badge = byTestId("nav-inbox-badge");
      if (badge) {
        const cnt = Number(feed.total_attention || 0);
        badge.textContent = String(cnt);
        if (cnt > 0) badge.classList.remove("hidden");
        else badge.classList.add("hidden");
      }
      const sumHost = byTestId("inbox-summary-counts");
      const c = feed.counts || {};
      if (sumHost) {
        sumHost.innerHTML = `
          <div class="stat-card"><div style="font-size:12px; color:var(--muted);">Total Attention</div><div class="stat-val" data-testid="inbox-total-count">${esc(feed.total_attention ?? 0)}</div></div>
          <div class="stat-card"><div style="font-size:12px; color:var(--muted);">Pending Reviews</div><div class="stat-val" data-testid="inbox-reviews-count">${esc(c.pending_reviews ?? 0)}</div></div>
          <div class="stat-card"><div style="font-size:12px; color:var(--muted);">Failed Verifications</div><div class="stat-val" data-testid="inbox-failed-verif-count">${esc(c.failed_verifications ?? 0)}</div></div>
          <div class="stat-card"><div style="font-size:12px; color:var(--muted);">Stale Claims</div><div class="stat-val" data-testid="inbox-stale-claims-count">${esc(c.stale_claims ?? 0)}</div></div>
          <div class="stat-card"><div style="font-size:12px; color:var(--muted);">@Mentions</div><div class="stat-val" data-testid="inbox-mentions-count">${esc(c.mentions ?? 0)}</div></div>
          <div class="stat-card"><div style="font-size:12px; color:var(--muted);">Blocked</div><div class="stat-val" data-testid="inbox-blocked-count">${esc(c.blocked_issues ?? 0)}</div></div>
        `;
      }
      const listHost = byTestId("inbox-items-list");
      if (!listHost) return;
      listHost.innerHTML = "";
      const items = feed.items || [];
      if (items.length === 0) {
        listHost.innerHTML = `<div style="padding:18px; text-align:center; color:var(--muted);" data-testid="inbox-empty">All clear &mdash; nothing currently needs your attention.</div>`;
        return;
      }
      const CAT_LABELS = {
        pending_review: "Pending Review",
        failed_verification: "Failed Verification",
        stale_claim: "Stale Claim",
        mention: "@Mention",
        blocked: "Blocked",
      };
      for (const it of items) {
        const card = document.createElement("div");
        card.className = "inbox-item-card";
        card.setAttribute("data-testid", `inbox-item-${it.category}-${it.issue_number}`);
        const catLbl = CAT_LABELS[it.category] || it.category;
        let actionBtns = `<button type="button" class="btn btn-sm" data-testid="inbox-open-${it.category}-${it.issue_number}">Open</button>`;
        if (it.category === "pending_review") {
          actionBtns = `
            <button type="button" class="btn btn-sm btn-primary" data-testid="btn-inbox-approve-${it.issue_number}">Approve</button>
            <button type="button" class="btn btn-sm" data-testid="btn-inbox-changes-${it.issue_number}">Request Changes</button>
            ${actionBtns}
          `;
        } else if (it.category === "stale_claim") {
          actionBtns = `
            <button type="button" class="btn btn-sm" data-testid="btn-inbox-reap-${it.issue_number}">Reap Stale</button>
            ${actionBtns}
          `;
        }
        card.innerHTML = `
          <div style="flex:1; min-width:220px;">
            <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap; margin-bottom:4px;">
              <span class="badge">${esc(catLbl)}</span>
              <strong class="mono">${esc(it.display_id)}</strong>
              <span class="badge status-${esc(it.status)}">${esc(it.status)}</span>
              <span class="badge priority-${esc(it.priority)}">${esc(it.priority)}</span>
            </div>
            <div style="font-weight:600; font-size:14px;">${esc(it.summary)}</div>
            <div style="font-size:12px; color:var(--muted); margin-top:2px;">${esc(it.detail || "")}</div>
          </div>
          <div style="display:flex; gap:6px; flex-wrap:wrap; align-items:center;">${actionBtns}</div>
        `;
        byTestId(`inbox-open-${it.category}-${it.issue_number}`, card).addEventListener("click", () => {
          if (it.comment_id) {
            openIssueDetail(it.issue_number, { highlightCommentId: Number(it.comment_id) });
          } else {
            openIssueDetail(it.issue_number);
          }
        });
        const appBtn = byTestId(`btn-inbox-approve-${it.issue_number}`, card);
        if (appBtn) {
          appBtn.addEventListener("click", async () => {
            try {
              await apiFetch(`/api/issues/${it.issue_number}/review`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ action: "approve", note: "Approved from Inbox" }),
              });
              await loadInboxView();
            } catch (err) { showGlobalError(err.message); }
          });
        }
        const chgBtn = byTestId(`btn-inbox-changes-${it.issue_number}`, card);
        if (chgBtn) {
          chgBtn.addEventListener("click", async () => {
            try {
              await apiFetch(`/api/issues/${it.issue_number}/review`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ action: "changes_requested", note: "Changes requested from Inbox", move_to_in_progress: true }),
              });
              await loadInboxView();
            } catch (err) { showGlobalError(err.message); }
          });
        }
        const reapBtn = byTestId(`btn-inbox-reap-${it.issue_number}`, card);
        if (reapBtn) {
          reapBtn.addEventListener("click", async () => {
            try {
              await apiFetch("/api/claims/reap-stale", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ dry_run: false, reset_status: "open" }),
              });
              await loadInboxView();
            } catch (err) { showGlobalError(err.message); }
          });
        }
        listHost.appendChild(card);
      }
    } catch (err) {
      showGlobalError(err.message);
    }
  }

  function showListView(opts = {}) {
    state.detailReqSeq += 1;
    state.activeView = "list";
    clearNotFoundError();
    resetDetailTransientState(true);
    const tbody = qs("#issue-table-body");
    if (tbody) tbody.innerHTML = "";
    showOnlySection("#list-view");
    state.currentIssue = null;
    if (!opts.skipHash) setHashRoute("#/");
    loadIssues();
  }

  function showBoardView(opts = {}) {
    state.detailReqSeq += 1;
    state.activeView = "board";
    clearNotFoundError();
    resetDetailTransientState(true);
    showOnlySection("#board-view");
    state.currentIssue = null;
    if (!opts.skipHash) setHashRoute("#/board");
    loadBoard();
  }

  function showStatsView(opts = {}) {
    state.detailReqSeq += 1;
    state.activeView = "stats";
    clearNotFoundError();
    resetDetailTransientState(true);
    showOnlySection("#stats-view");
    state.currentIssue = null;
    if (!opts.skipHash) setHashRoute("#/stats");
    loadStats();
  }

  function showCommentsView(opts = {}) {
    state.detailReqSeq += 1;
    state.activeView = "comments";
    clearNotFoundError();
    resetDetailTransientState(true);
    showOnlySection("#comments-view");
    state.currentIssue = null;
    if (!opts.skipHash) setHashRoute("#/comments");
    loadAllComments();
  }

  function showResumeView(opts = {}) {
    state.detailReqSeq += 1;
    state.activeView = "resume";
    clearNotFoundError();
    resetDetailTransientState(true);
    showOnlySection("#resume-view");
    state.currentIssue = null;
    if (!opts.skipHash) setHashRoute("#/resume");
    loadResumeView();
  }

  function showOpsView(opts = {}) {
    state.detailReqSeq += 1;
    state.activeView = "ops";
    clearNotFoundError();
    resetDetailTransientState(true);
    showOnlySection("#ops-view");
    state.currentIssue = null;
    if (!opts.skipHash) setHashRoute("#/ops");
    loadOpsView();
  }

  function showSearchView(opts = {}) {
    state.detailReqSeq += 1;
    state.activeView = "search";
    clearNotFoundError();
    resetDetailTransientState(true);
    showOnlySection("#search-view");
    state.currentIssue = null;
    if (typeof opts.query === "string") {
      state.unifiedSearchQuery = opts.query;
      const inp = byTestId("unified-search-input");
      if (inp) inp.value = opts.query;
      state.unifiedSearchPage = 1;
    }
    if (!opts.skipHash) setHashRoute("#/search");
    loadSearchHistory();
    runUnifiedSearch({ recordHistory: Boolean(opts.recordHistory !== false && state.unifiedSearchQuery.trim()) });
    const inp = byTestId("unified-search-input");
    if (inp) inp.focus();
  }

  function renderHighlightedSnippet(snippet, highlights) {
    const text = String(snippet || "");
    const spans = Array.isArray(highlights) ? highlights : [];
    if (!spans.length) return esc(text);
    let out = "";
    let cursor = 0;
    for (const sp of spans) {
      const s = Math.max(cursor, Math.min(text.length, Number(sp.start) || 0));
      const e = Math.max(s, Math.min(text.length, Number(sp.end) || s));
      if (s > cursor) out += esc(text.slice(cursor, s));
      if (e > s) out += `<mark class="search-mark">${esc(text.slice(s, e))}</mark>`;
      cursor = e;
    }
    if (cursor < text.length) out += esc(text.slice(cursor));
    return out;
  }

  async function loadSearchHistory() {
    const host = byTestId("search-history-bar");
    if (!host) return;
    try {
      const data = await apiFetch("/api/search/history?limit=10");
      const items = (data && data.items) || [];
      if (!items.length) {
        host.innerHTML = `<span style="font-size:11px; color:var(--muted);">Recent searches: none yet</span>`;
        return;
      }
      host.innerHTML = `<span style="font-size:11px; color:var(--muted);">Recent:</span>`;
      for (const h of items) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "search-chip";
        btn.setAttribute("data-testid", `search-history-item-${h.id}`);
        btn.textContent = `${h.query} (${h.result_count})`;
        btn.addEventListener("click", () => {
          state.unifiedSearchQuery = h.query;
          state.unifiedSearchMode = h.mode || "grouped";
          state.unifiedSearchRegex = Boolean(h.regex);
          state.unifiedSearchFuzzy = Boolean(h.fuzzy);
          state.unifiedSearchPage = 1;
          syncUnifiedSearchControls();
          runUnifiedSearch({ recordHistory: true });
        });
        host.appendChild(btn);
      }
      const clrBtn = document.createElement("button");
      clrBtn.type = "button";
      clrBtn.className = "btn btn-sm";
      clrBtn.setAttribute("data-testid", "btn-search-history-clear");
      clrBtn.textContent = "Clear history";
      clrBtn.addEventListener("click", async () => {
        try {
          await apiFetch("/api/search/history", { method: "DELETE" });
          await loadSearchHistory();
        } catch (err) {
          showGlobalError(err.message);
        }
      });
      host.appendChild(clrBtn);
    } catch (_) {}
  }

  function syncUnifiedSearchControls() {
    const inp = byTestId("unified-search-input");
    if (inp && inp.value !== state.unifiedSearchQuery) inp.value = state.unifiedSearchQuery;
    const mg = byTestId("search-mode-grouped");
    const mh = byTestId("search-mode-hits");
    if (mg) mg.classList.toggle("active", state.unifiedSearchMode !== "hits");
    if (mh) mh.classList.toggle("active", state.unifiedSearchMode === "hits");
    const rx = byTestId("search-toggle-regex");
    const fz = byTestId("search-toggle-fuzzy");
    const ex = byTestId("search-toggle-explain");
    const ar = byTestId("search-include-archived");
    const srt = byTestId("search-sort-select");
    if (rx) rx.checked = state.unifiedSearchRegex;
    if (fz) fz.checked = state.unifiedSearchFuzzy;
    if (ex) ex.checked = state.unifiedSearchExplain;
    if (ar) ar.checked = state.unifiedSearchIncludeArchived;
    if (srt) srt.value = state.unifiedSearchSort;
    qsa('[data-testid="search-entity-pills"] [data-entity]').forEach((b) => {
      b.classList.toggle("active", (b.dataset.entity || "") === state.unifiedSearchEntity);
    });
  }

  function _appendQualifierToUnifiedQuery(qualToken) {
    const cur = String(state.unifiedSearchQuery || "").trim();
    if (!cur) state.unifiedSearchQuery = qualToken;
    else if (!cur.split(/\s+/).includes(qualToken)) state.unifiedSearchQuery = `${cur} ${qualToken}`;
    state.unifiedSearchPage = 1;
    syncUnifiedSearchControls();
    runUnifiedSearch({ recordHistory: true });
  }

  function buildUnifiedSearchParams(opts = {}) {
    const params = new URLSearchParams();
    params.set("q", state.unifiedSearchQuery || "");
    params.set("mode", state.unifiedSearchMode || "grouped");
    if (state.unifiedSearchEntity) params.set("entity", state.unifiedSearchEntity);
    if (state.unifiedSearchRegex) params.set("regex", "true");
    if (state.unifiedSearchFuzzy) params.set("fuzzy", "true");
    if (state.unifiedSearchExplain) params.set("explain", "true");
    if (state.unifiedSearchIncludeArchived) params.set("include_archived", "true");
    if (state.unifiedSearchSort) params.set("sort", state.unifiedSearchSort);
    params.set("page", String(state.unifiedSearchPage || 1));
    params.set("per_page", String(opts.perPage || 15));
    params.set("facets", "true");
    if (opts.compact) {
      params.set("compact", "true");
      params.set("max_tokens", String(opts.maxTokens || 1500));
    }
    params.set("record_history", opts.recordHistory === false ? "false" : "true");
    return params;
  }

  async function runUnifiedSearch(opts = {}) {
    const seq = ++state.unifiedSearchReqSeq;
    const metaEl = byTestId("search-results-meta");
    const listEl = byTestId("search-results-list");
    const dymEl = byTestId("search-did-you-mean");
    const facetsEl = byTestId("search-facets-bar");
    const expEl = byTestId("search-explain-panel");
    const prevBtn = byTestId("search-prev-page");
    const nextBtn = byTestId("search-next-page");
    const pageInfo = byTestId("search-page-info");
    if (!listEl) return;

    try {
      const params = buildUnifiedSearchParams({ recordHistory: opts.recordHistory });
      const data = await apiFetch(`/api/search?${params.toString()}`);
      if (seq !== state.unifiedSearchReqSeq) return;

      if (metaEl) {
        metaEl.textContent = `${data.total} result(s) (${data.total_issues} issues, ${data.total_hits} entity hits) — mode=${data.mode}, sort=${data.sort}`;
      }
      if (pageInfo) pageInfo.textContent = `Page ${data.page} of ${data.total_pages}`;
      if (prevBtn) prevBtn.disabled = !data.has_prev;
      if (nextBtn) nextBtn.disabled = !data.has_next;

      // Did you mean
      if (dymEl) {
        if (data.did_you_mean && data.did_you_mean.length) {
          dymEl.classList.remove("hidden");
          dymEl.innerHTML = `<strong>Did you mean:</strong>`;
          for (const s of data.did_you_mean) {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "btn btn-sm btn-primary";
            btn.setAttribute("data-testid", "btn-did-you-mean-apply");
            btn.textContent = s.query;
            btn.addEventListener("click", () => {
              state.unifiedSearchQuery = s.query;
              state.unifiedSearchPage = 1;
              syncUnifiedSearchControls();
              runUnifiedSearch({ recordHistory: true });
            });
            dymEl.appendChild(btn);
          }
        } else {
          dymEl.classList.add("hidden");
          dymEl.innerHTML = "";
        }
      }

      // Facets
      if (facetsEl) {
        const fc = data.facets || {};
        const groups = [
          ["status", fc.by_status || {}],
          ["type", fc.by_type || {}],
          ["priority", fc.by_priority || {}],
          ["entity", fc.by_entity || {}],
          ["label", fc.by_label || {}],
          ["tag", fc.by_tag || {}],
        ];
        facetsEl.innerHTML = "";
        let countChips = 0;
        for (const [prefix, bucket] of groups) {
          for (const [k, v] of Object.entries(bucket).slice(0, 6)) {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "search-chip";
            btn.setAttribute("data-testid", `facet-chip-${prefix}-${k}`);
            btn.textContent = `${prefix}:${k} (${v})`;
            btn.addEventListener("click", () => _appendQualifierToUnifiedQuery(`${prefix}:${k}`));
            facetsEl.appendChild(btn);
            countChips += 1;
          }
        }
        facetsEl.classList.toggle("hidden", countChips === 0);
      }

      // Explain panel
      if (expEl) {
        if (data.explain) {
          expEl.classList.remove("hidden");
          expEl.textContent = `FTS: ${data.explain.fts_expression || "(none)"} | Filters: ${JSON.stringify(data.explain.parsed_query?.filters || {})}`;
        } else {
          expEl.classList.add("hidden");
          expEl.textContent = "";
        }
      }

      // Render result cards
      listEl.innerHTML = "";
      const items = data.items || [];
      if (!items.length) {
        listEl.innerHTML = `<div class="search-hit-card" style="color:var(--muted);">No matching results. Try enabling <strong>Fuzzy</strong> or clearing a qualifier.</div>`;
      } else if (data.mode === "hits") {
        for (const h of items) {
          const card = document.createElement("div");
          card.className = "search-hit-card";
          card.setAttribute("data-testid", `search-hit-${h.entity_type}-${h.issue_number}-${h.entity_id ?? 0}`);
          const refExtra = h.entity_display_id && h.entity_display_id !== `#${h.issue_number}` ? ` ${h.entity_display_id}` : "";
          card.innerHTML = `
            <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;">
              <div>
                <span class="badge">${esc(String(h.entity_type || "").toUpperCase())}</span>
                <a href="#/issues/${h.issue_number}${h.entity_type === "comment" && h.entity_id ? `#comment-${h.entity_id}` : ""}" class="mono" style="font-weight:700; margin-left:4px;">#${h.issue_number}${esc(refExtra)}</a>
                <strong style="margin-left:6px;">${esc(h.issue_summary)}</strong>
              </div>
              <div style="display:flex; gap:6px; align-items:center;">
                <span class="badge status-${esc(h.issue_status)}">${esc(h.issue_status)}</span>
                <span class="badge priority-${esc(h.issue_priority)}">${esc(h.issue_priority)}</span>
                <span class="mono" style="font-size:11px; color:var(--muted);">score:${esc(h.score)}</span>
              </div>
            </div>
            <div class="search-snippet">
              <strong style="font-size:11px; text-transform:uppercase; color:var(--muted);">${esc(h.field)}:</strong>
              ${renderHighlightedSnippet(h.snippet, h.highlights)}
            </div>
          `;
          listEl.appendChild(card);
        }
      } else {
        for (const iss of items) {
          const card = document.createElement("div");
          card.className = "search-hit-card";
          card.setAttribute("data-testid", `search-result-issue-${iss.number}`);
          const matchesHtml = (iss.matches || []).slice(0, 3).map((m) => {
            const ed = m.entity_display_id && m.entity_display_id !== iss.display_id ? ` (${esc(m.entity_display_id)})` : "";
            return `<div class="search-snippet"><strong style="font-size:11px; text-transform:uppercase; color:var(--muted);">${esc(m.field)}${ed}:</strong> ${renderHighlightedSnippet(m.snippet, m.highlights)}</div>`;
          }).join("");
          const matchedBadges = (iss.matched_fields || []).map((f) => `<span class="badge" style="font-size:10px;">${esc(f)}</span>`).join(" ");
          const bdHtml = iss.score_breakdown ? `<div class="mono" style="font-size:11px; color:var(--muted); margin-top:6px;">score_breakdown: ${esc(JSON.stringify(iss.score_breakdown))}</div>` : "";
          card.innerHTML = `
            <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;">
              <div>
                <a href="#/issues/${iss.number}" class="mono" style="font-weight:700;">${esc(iss.display_id)}</a>
                <strong style="margin-left:6px;">${esc(iss.summary)}</strong>
                ${iss.fuzzy_match ? `<span class="badge" style="margin-left:4px;">fuzzy</span>` : ""}
              </div>
              <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap;">
                <span class="badge status-${esc(iss.status)}">${esc(iss.status)}</span>
                <span class="badge priority-${esc(iss.priority)}">${esc(iss.priority)}</span>
                <span class="badge type-${esc(iss.issue_type)}">${esc(iss.issue_type)}</span>
                <span class="mono" style="font-size:11px; color:var(--muted);">score:${esc(iss.score)}</span>
              </div>
            </div>
            ${matchedBadges ? `<div style="margin-top:6px; display:flex; gap:4px; flex-wrap:wrap; align-items:center;"><span style="font-size:11px; color:var(--muted);">Matched in:</span>${matchedBadges}</div>` : ""}
            ${matchesHtml}
            ${bdHtml}
          `;
          listEl.appendChild(card);
        }
      }

      if (opts.recordHistory !== false && state.unifiedSearchQuery.trim()) {
        loadSearchHistory();
      }
    } catch (err) {
      showGlobalError(err.message);
    }
  }

  function _applyLightboxComparePercent(pct) {
    const clamped = Math.max(0, Math.min(100, Number(pct) || 50));
    const afterLayer = byTestId("lightbox-compare-after-layer");
    const divider = byTestId("lightbox-compare-divider");
    if (afterLayer) afterLayer.style.clipPath = `inset(0 0 0 ${clamped}%)`;
    if (divider) divider.style.left = `${clamped}%`;
  }

  function _renderLightboxMode() {
    const singleWrap = byTestId("lightbox-single-wrap");
    const compareWrap = byTestId("lightbox-compare-wrap");
    const toggleBtn = byTestId("lightbox-compare-toggle");
    const modeSel = byTestId("lightbox-compare-mode");
    const stage = byTestId("lightbox-compare-stage");
    const sbs = byTestId("lightbox-compare-sbs");
    const sliderRow = byTestId("lightbox-slider-row");
    const pair = state.lightboxComparePair;
    if (toggleBtn) toggleBtn.classList.toggle("hidden", !pair);
    if (!pair || !state.lightboxCompareActive) {
      if (singleWrap) singleWrap.classList.remove("hidden");
      if (compareWrap) compareWrap.classList.add("hidden");
      if (modeSel) modeSel.classList.add("hidden");
      if (toggleBtn) toggleBtn.textContent = "Compare Before/After";
      return;
    }
    if (singleWrap) singleWrap.classList.add("hidden");
    if (compareWrap) compareWrap.classList.remove("hidden");
    if (modeSel) modeSel.classList.remove("hidden");
    if (toggleBtn) toggleBtn.textContent = "Single Image";
    const isSbs = modeSel && modeSel.value === "side-by-side";
    if (stage) stage.classList.toggle("hidden", isSbs);
    if (sliderRow) sliderRow.classList.toggle("hidden", isSbs);
    if (sbs) sbs.classList.toggle("hidden", !isSbs);
  }

  function _findMatchingBeforeAfterPair(src) {
    const pairs = (state.currentIssue && state.currentIssue.before_after_pairs) || [];
    for (const p of pairs) {
      if ((p.before && p.before.src === src) || (p.after && p.after.src === src)) return p;
    }
    return null;
  }

  function _populateCompareImages(pair) {
    const bImg = byTestId("lightbox-compare-before-img");
    const aImg = byTestId("lightbox-compare-after-img");
    const sbImg = byTestId("lightbox-sbs-before-img");
    const saImg = byTestId("lightbox-sbs-after-img");
    const slider = byTestId("lightbox-compare-slider");
    if (!pair) return;
    if (bImg) { bImg.src = pair.before.src; bImg.alt = pair.before.alt || "Before"; bImg.classList.remove("hidden"); }
    if (aImg) { aImg.src = pair.after.src; aImg.alt = pair.after.alt || "After"; aImg.classList.remove("hidden"); }
    if (sbImg) { sbImg.src = pair.before.src; sbImg.alt = pair.before.alt || "Before"; sbImg.classList.remove("hidden"); }
    if (saImg) { saImg.src = pair.after.src; saImg.alt = pair.after.alt || "After"; saImg.classList.remove("hidden"); }
    if (slider) slider.value = "50";
    _applyLightboxComparePercent(50);
  }

  function openImageLightbox(src, altText, opts = {}) {
    const modal = byTestId("image-lightbox-modal");
    const imgEl = byTestId("lightbox-image");
    const capEl = byTestId("lightbox-caption");
    const tabEl = byTestId("lightbox-open-tab");
    const dlEl = byTestId("lightbox-download");
    if (!modal || !imgEl || !src) return;
    imgEl.src = src;
    imgEl.alt = altText || "Embedded image";
    imgEl.classList.remove("hidden");
    if (capEl) capEl.textContent = altText || "Embedded Image";
    if (tabEl) tabEl.href = src;
    if (dlEl) {
      dlEl.href = src;
      dlEl.setAttribute("download", altText ? `${altText.replace(/[^a-zA-Z0-9._-]+/g, "_")}` : "image");
    }
    const pair = opts.comparePair || _findMatchingBeforeAfterPair(src);
    state.lightboxComparePair = pair;
    state.lightboxCompareActive = Boolean(pair && opts.startCompare);
    if (pair) _populateCompareImages(pair);
    _renderLightboxMode();
    modal.classList.remove("hidden");
  }

  function closeImageLightbox() {
    const modal = byTestId("image-lightbox-modal");
    if (modal) modal.classList.add("hidden");
    state.lightboxComparePair = null;
    state.lightboxCompareActive = false;
    [
      "lightbox-image",
      "lightbox-compare-before-img",
      "lightbox-compare-after-img",
      "lightbox-sbs-before-img",
      "lightbox-sbs-after-img",
    ].forEach((tid) => {
      const el = byTestId(tid);
      if (el) {
        el.classList.add("hidden");
        el.removeAttribute("src");
      }
    });
  }

  async function loadResumeView() {
    try {
      clearGlobalError();
      const incClosed = Boolean(byTestId("resume-include-closed")?.checked);
      const incArch = Boolean(byTestId("resume-include-archived")?.checked);
      const params = new URLSearchParams();
      if (incClosed) params.set("include_closed", "true");
      if (incArch) params.set("include_archived", "true");
      const qsStr = params.toString();
      const data = await apiFetch(`/api/resume${qsStr ? "?" + qsStr : ""}`);

      const sumHost = byTestId("resume-summary");
      if (sumHost) {
        sumHost.innerHTML = `
          <div class="resume-stat-pill" data-testid="resume-stat-total"><strong>Total Tracked:</strong> ${esc(data.total)}</div>
          <div class="resume-stat-pill" data-testid="resume-stat-with-sp"><strong>With [SYNC-POINT]:</strong> ${esc(data.with_sync_point)}</div>
          <div class="resume-stat-pill" data-testid="resume-stat-without-sp"><strong>Active Without Sync Point:</strong> ${esc(data.active_without_sync_point)}</div>
          <div class="resume-stat-pill"><strong>Scanned:</strong> <span class="mono">${esc(fmtTsSec(data.generated_at))}</span></div>
        `;
      }

      const repoHost = byTestId("resume-pinned-repo");
      if (repoHost) {
        const ri = data.repo_issue;
        if (ri) {
          repoHost.innerHTML = `
            <div class="resume-card" style="border-left:4px solid #0f766e;" data-testid="resume-repo-card">
              <div class="resume-card-header" style="margin-bottom:0;">
                <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                  <span class="badge type-repo">REPO LOG</span>
                  <strong class="mono">${esc(ri.display_id)}</strong>
                  <strong>${esc(ri.summary)}</strong>
                  <span style="font-size:12px; color:var(--muted);">(${esc(ri.comment_count || 0)} comments &bull; Updated ${esc(fmtTsSec(ri.updated_at))})</span>
                </div>
                <button type="button" class="btn btn-sm btn-primary" data-testid="btn-resume-open-repo">Open Repo Log</button>
              </div>
            </div>
          `;
          byTestId("btn-resume-open-repo", repoHost).addEventListener("click", () => openIssueDetail(ri.number));
        } else {
          repoHost.innerHTML = `
            <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap; padding:8px 10px; border:1px dashed var(--border); border-radius:6px; font-size:12px;">
              <span>No singleton <code class="mono">repo</code> Captain&apos;s Log created yet.</span>
              <button type="button" class="btn btn-sm" data-testid="btn-resume-ensure-repo">Create Repo Captain&apos;s Log</button>
            </div>
          `;
          byTestId("btn-resume-ensure-repo", repoHost).addEventListener("click", async () => {
            try {
              const res = await apiFetch("/api/repo/ensure", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}) });
              if (res && res.issue) openIssueDetail(res.issue.number);
            } catch (err) { showGlobalError(err.message); }
          });
        }
      }

      const alertsHost = byTestId("resume-alerts-bar");
      if (alertsHost) {
        const stale = data.stale_claims || [];
        const pendRev = data.pending_reviews || [];
        const kDec = (data.key_decisions || []).length;
        const kCav = (data.active_caveats || []).length;
        const kBlk = (data.active_blockers || []).length;
        const alertBits = [];
        if (stale.length) {
          alertBits.push(`<span class="badge" style="background:#b45309; color:#fff;">Stale Claims: ${stale.length}</span> <button type="button" class="btn btn-sm" data-testid="btn-resume-reap-stale">Reap Stale Claims</button>`);
        }
        if (pendRev.length) {
          alertBits.push(`<span class="badge" style="background:#6d28d9; color:#fff;">Pending Reviews: ${pendRev.length}</span>`);
        }
        if (kDec || kCav || kBlk) {
          alertBits.push(`<span class="tag-chip tag-chip-decision">decisions: ${kDec}</span> <span class="tag-chip tag-chip-caveat">caveats: ${kCav}</span> <span class="tag-chip tag-chip-blocker">blockers: ${kBlk}</span>`);
        }
        alertsHost.innerHTML = alertBits.length ? `<div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">${alertBits.join(" ")}</div>` : "";
        const reapBtn = byTestId("btn-resume-reap-stale", alertsHost);
        if (reapBtn) {
          reapBtn.addEventListener("click", async () => {
            try {
              await apiFetch("/api/claims/reap-stale", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ dry_run: false }) });
              await loadResumeView();
            } catch (err) { showGlobalError(err.message); }
          });
        }
      }

      const host = byTestId("resume-list");
      if (!host) return;
      host.innerHTML = "";
      const items = data.items || [];
      if (!items.length) {
        host.innerHTML = `<div class="empty-state" data-testid="resume-empty">No active issues or [SYNC-POINT] resume handoffs found.</div>`;
        return;
      }

      for (const it of items) {
        const card = document.createElement("div");
        card.className = "resume-card";
        card.setAttribute("data-testid", `resume-item-${it.number}`);
        const cl = it.checklist_progress || { done: 0, total: 0 };
        const latest = it.latest_sync_point;
        let spHtml = `<div style="font-size:12px; color:var(--muted); margin-top:6px;">No [SYNC-POINT] comment recorded yet on this active issue.</div>`;
        if (latest) {
          const cUid = latest.display_id || `C-${latest.id}`;
          const traceHtml = renderCommentTraceabilityHtml(latest, "resume-comment");
          spHtml = `
            <div class="sync-banner" style="margin-top:8px;" data-testid="resume-sync-point-${it.number}">
              <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px; margin-bottom:6px;">
                <span style="display:inline-flex; align-items:center; gap:6px; flex-wrap:wrap;">
                  <span class="badge" style="background:#0f766e; color:#fff;">[SYNC-POINT]</span>
                  <span class="comment-uid-badge" data-testid="resume-comment-uid-${latest.id}">${esc(cUid)}</span>
                  <strong>${esc(latest.author)}</strong>
                  <span class="mono" style="font-size:12px; color:var(--muted);">${esc(fmtTsSec(latest.updated_at || latest.created_at))}</span>
                </span>
                <button type="button" class="btn btn-sm" data-testid="btn-resume-jump-comment-${latest.id}">Jump to ${esc(cUid)}</button>
              </div>
              ${traceHtml}
              <div class="rich-rendered" data-testid="resume-sync-body-${it.number}">${sanitizeClientHtml(latest.body || "")}</div>
            </div>
          `;
        }
        card.innerHTML = `
          <div class="resume-card-header">
            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
              <strong class="mono">${esc(it.display_id)}</strong>
              <span class="badge status-${esc(it.status)}">${esc(it.status)}</span>
              <span class="badge priority-${esc(it.priority)}">${esc(it.priority)}</span>
              <span class="badge type-${esc(it.issue_type)}">${esc(it.issue_type)}</span>
              <strong>${esc(it.summary)}</strong>
            </div>
            <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap;">
              <span class="mono" style="font-size:12px; color:var(--muted);">Updated ${esc(fmtTsSec(it.updated_at))} &bull; Checklist ${cl.done}/${cl.total}</span>
              <button type="button" class="btn btn-sm btn-primary" data-testid="btn-resume-open-${it.number}">Open ${esc(it.display_id)}</button>
            </div>
          </div>
          ${spHtml}
        `;
        card.querySelector(`[data-testid="btn-resume-open-${it.number}"]`).addEventListener("click", () => {
          openIssueDetail(it.number);
        });
        if (latest) {
          const jumpBtn = card.querySelector(`[data-testid="btn-resume-jump-comment-${latest.id}"]`);
          if (jumpBtn) {
            jumpBtn.addEventListener("click", () => {
              openIssueDetail(it.number, { highlightCommentId: latest.id });
            });
          }
          const copyShaBtn = card.querySelector(`[data-testid="btn-copy-resume-comment-sha-${latest.id}"]`);
          if (copyShaBtn && latest.commit_sha) {
            copyShaBtn.addEventListener("click", () => copyCommentUidToClipboard(latest.commit_sha, copyShaBtn));
          }
        }
        host.appendChild(card);
      }
    } catch (err) {
      showGlobalError(err.message);
    }
  }

  function copyCommentUidToClipboard(uid, btnEl) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(uid).catch(() => {});
    }
    if (btnEl) {
      const orig = btnEl.textContent;
      btnEl.textContent = `Copied ${uid}`;
      setTimeout(() => {
        btnEl.textContent = orig;
      }, 1500);
    }
  }

  async function jumpToCommentById(rawId) {
    clearGlobalError();
    clearNotFoundError();
    const cleaned = String(rawId ?? "").trim();
    if (!cleaned) {
      showNotFoundError("Enter a comment ID (e.g. C-1 or 1) to look up.");
      return;
    }
    try {
      const cmt = await apiFetch(`/api/comments/${encodeURIComponent(cleaned)}`);
      await openIssueDetail(cmt.issue_number, { highlightCommentId: cmt.id });
    } catch (err) {
      showNotFoundError(err.message);
    }
  }

  async function loadAllComments() {
    clearGlobalError();
    const seq = ++state.commentsAllReqSeq;
    const params = new URLSearchParams();
    params.set("page", String(state.commentsAllPage));
    params.set("per_page", String(state.commentsAllPerPage));
    params.set("sort_order", state.commentsAllSort || "desc");
    if (state.commentsAllIssue) params.set("issue_number", state.commentsAllIssue);
    if (state.commentsAllAuthor) params.set("author", state.commentsAllAuthor);
    if (state.commentsAllTag) params.set("tag", state.commentsAllTag);
    if (state.commentsAllSearch) params.set("search", state.commentsAllSearch);
    if (state.commentsAllIncludeArchived) params.set("include_archived", "true");
    try {
      const data = await apiFetch(`/api/comments?${params.toString()}`);
      if (seq !== state.commentsAllReqSeq) return;
      state.commentsAllPage = data.page;
      const host = byTestId("comments-all-list");
      host.innerHTML = "";
      const items = data.items || [];
      if (!items.length) {
        host.innerHTML = `<div style="color:var(--muted); padding:12px;">No matching comments found.</div>`;
      }
      for (const c of items) {
        const uid = c.display_id || `C-${c.id}`;
        const isSync = String(c.body_text ?? "").toLowerCase().includes("[sync-point]");
        const card = document.createElement("div");
        card.id = `all-comment-${c.id}`;
        card.className = isSync ? "comment-card comment-sync" : "comment-card";
        card.setAttribute("data-testid", `all-comment-item-${c.id}`);
        card.innerHTML = `
          <div class="comment-head">
            <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap;">
              <span class="badge comment-uid-badge" data-testid="all-comment-uid-${c.id}">${esc(uid)}</span>
              <a class="clickable-link" data-testid="all-comment-open-${c.id}">${esc(c.issue_display_id || "#" + c.issue_number)}</a>
              <span class="badge status-${esc(c.issue_status || "open")}" data-testid="all-comment-issue-status-${c.id}">${esc(c.issue_status || "open")}</span>
              <span style="font-size:13px; color:var(--muted);">${esc(c.issue_summary || "")}</span>
              &bull; <strong data-testid="all-comment-author-${c.id}">${esc(c.author)}</strong>
              &bull; <span class="mono" style="font-size:12px;" data-testid="all-comment-created-at-${c.id}" title="${esc(c.created_at)}">${esc(fmtTsSec(c.created_at))}</span>
              ${isSync ? `<span class="badge badge-sync">[SYNC-POINT]</span>` : ""}
              ${c.is_edited ? `<span class="badge" title="${esc(c.updated_at)}">edited ${esc(fmtTsSec(c.updated_at))}</span>` : ""}
            </div>
            <div style="display:flex; gap:6px;">
              <button type="button" class="btn btn-sm" data-testid="btn-copy-all-comment-id-${c.id}">Copy ID</button>
              <button type="button" class="btn btn-sm btn-primary" data-testid="btn-open-all-comment-${c.id}">Open</button>
            </div>
          </div>
          ${renderCommentTraceabilityHtml(c, "all-comment")}
          <div class="rich-rendered" data-testid="all-comment-body-${c.id}">${sanitizeClientHtml(c.body || "")}</div>
        `;
        const openHandler = () => openIssueDetail(c.issue_number, { highlightCommentId: c.id });
        byTestId(`all-comment-open-${c.id}`, card).addEventListener("click", openHandler);
        byTestId(`btn-open-all-comment-${c.id}`, card).addEventListener("click", openHandler);
        const copyBtn = byTestId(`btn-copy-all-comment-id-${c.id}`, card);
        copyBtn.addEventListener("click", () => copyCommentUidToClipboard(uid, copyBtn));
        const copyShaBtn = byTestId(`btn-copy-all-comment-sha-${c.id}`, card);
        if (copyShaBtn && c.commit_sha) {
          copyShaBtn.addEventListener("click", () => copyCommentUidToClipboard(c.commit_sha, copyShaBtn));
        }
        host.appendChild(card);
      }
      byTestId("comments-all-page-info").textContent =
        `Page ${data.page} of ${data.total_pages} (${data.total} comment${data.total === 1 ? "" : "s"} total)`;
      byTestId("btn-comments-all-first").disabled = !data.has_prev;
      byTestId("btn-comments-all-prev").disabled = !data.has_prev;
      byTestId("btn-comments-all-next").disabled = !data.has_next;
      byTestId("btn-comments-all-last").disabled = !data.has_next;
      byTestId("btn-comments-all-last").dataset.lastPage = String(data.last_page);
    } catch (err) {
      if (seq !== state.commentsAllReqSeq) return;
      showGlobalError(err.message);
    }
  }

  // ------------------------------------------------------------------
  // Issue Detail View
  // ------------------------------------------------------------------
  function renderEditFormAttachments(iss) {
    const host = byTestId("edit-attachments-list");
    host.innerHTML = "";
    const issueLevelAtts = (iss.attachments || []).filter((a) => a.comment_id === null || a.comment_id === undefined);
    for (const att of issueLevelAtts) {
      const marked = state.editMarkedRemoveAttachmentIds.has(att.id);
      const row = document.createElement("div");
      row.className = "rel-row";
      row.setAttribute("data-testid", `edit-attachment-item-${att.id}`);
      row.innerHTML = `
        <span style="${marked ? "text-decoration:line-through; color:var(--muted);" : ""}">
          <strong>${esc(att.filename)}</strong> (${esc(att.size_bytes)} bytes)${marked ? " [will remove]" : ""}
        </span>
        <button type="button" class="btn btn-sm ${marked ? "" : "btn-danger"}" data-testid="btn-edit-remove-attachment-${att.id}">
          ${marked ? "Undo" : "Remove"}
        </button>
      `;
      byTestId(`btn-edit-remove-attachment-${att.id}`, row).addEventListener("click", () => {
        if (state.editMarkedRemoveAttachmentIds.has(att.id)) state.editMarkedRemoveAttachmentIds.delete(att.id);
        else state.editMarkedRemoveAttachmentIds.add(att.id);
        renderEditFormAttachments(iss);
      });
      host.appendChild(row);
    }
  }

  function syncOpenEditForm(iss, opts = {}) {
    const form = byTestId("edit-issue-form");
    if (!form || form.classList.contains("hidden")) return;
    if (opts.forceTimestamp && iss && iss.updated_at) {
      state.editExpectedUpdatedAt = iss.updated_at;
    }
    if (opts.syncFields !== false) {
      const stEl = byTestId("edit-status-select");
      const tpEl = byTestId("edit-type-select");
      const lbEl = byTestId("edit-labels-input");
      if (stEl && document.activeElement !== stEl) stEl.value = iss.status;
      if (tpEl && document.activeElement !== tpEl) tpEl.value = iss.issue_type;
      if (lbEl && document.activeElement !== lbEl) lbEl.value = (iss.labels || []).join(", ");
    }
    renderEditFormAttachments(iss);
  }

  function pruneStaleMarkedAttachments(issue) {
    const validIssueAttIds = new Set(
      (issue.attachments || [])
        .filter((a) => a.comment_id === null || a.comment_id === undefined)
        .map((a) => a.id)
    );
    for (const id of Array.from(state.editMarkedRemoveAttachmentIds)) {
      if (!validIssueAttIds.has(id)) state.editMarkedRemoveAttachmentIds.delete(id);
    }
    if (state.editingCommentId !== null) {
      const activeCmt = (issue.comments || []).find((cm) => cm.id === state.editingCommentId);
      const validCmtAttIds = new Set(((activeCmt && activeCmt.attachments) || []).map((a) => a.id));
      for (const id of Array.from(state.editCommentMarkedRemoveIds)) {
        if (!validCmtAttIds.has(id)) state.editCommentMarkedRemoveIds.delete(id);
      }
    } else {
      state.editCommentMarkedRemoveIds.clear();
    }
  }

  async function openIssueDetail(issueNumberOrStr, opts = {}) {
    if (!opts.preserveTransient) {
      clearGlobalError();
    }
    clearNotFoundError();
    const raw = String(issueNumberOrStr ?? "").trim();
    if (!raw) {
      showNotFoundError("Enter an issue number to look up.");
      return;
    }
    if (/^(?:(?:#?\d+(?:#|-))?(?:[cC]-?|[cC]omment-?))\d+$/.test(raw)) {
      await jumpToCommentById(raw);
      return;
    }
    const seq = ++state.detailReqSeq;
    try {
      const issue = await apiFetch(`/api/issues/${encodeURIComponent(raw)}`);
      if (seq !== state.detailReqSeq) return;
      const isDifferentIssue = state.currentIssue !== null && state.currentIssue.number !== issue.number;
      if (isDifferentIssue && !opts.preserveTransient) {
        resetDetailTransientState(true);
        state.issueCommentsPage = 1;
        state.highlightedCommentId = null;
      } else if (!isDifferentIssue) {
        pruneStaleMarkedAttachments(issue);
      }
      if (opts.highlightCommentId !== undefined) {
        state.highlightedCommentId = opts.highlightCommentId ? Number(opts.highlightCommentId) : null;
      }
      renderIssueDetail(issue);
      if (!isDifferentIssue) {
        syncOpenEditForm(issue, { forceTimestamp: false, syncFields: !opts.preserveTransient });
      }
      state.activeView = "detail";
      showOnlySection("#detail-view");
      const hashTarget = state.highlightedCommentId
        ? `#/issues/${issue.number}#comment-${state.highlightedCommentId}`
        : `#/issues/${issue.number}`;
      if (!opts.skipHash) setHashRoute(hashTarget);
      if (state.highlightedCommentId) {
        const cEl = document.getElementById(`comment-${state.highlightedCommentId}`);
        if (cEl && typeof cEl.scrollIntoView === "function") {
          cEl.scrollIntoView({ behavior: "smooth", block: "center" });
        }
      }
    } catch (err) {
      if (seq !== state.detailReqSeq) return;
      showNotFoundError(err.message);
    }
  }

  function renderIssueDetail(issue) {
    state.currentIssue = issue;
    byTestId("detail-number").textContent = issue.display_id;
    byTestId("detail-summary").textContent = issue.summary;
    byTestId("detail-status").textContent = issue.status;
    byTestId("detail-status").className = `badge status-${issue.status}`;
    byTestId("detail-priority").textContent = issue.priority;
    byTestId("detail-priority").className = `badge priority-${issue.priority}`;
    byTestId("detail-type").textContent = issue.issue_type;
    byTestId("detail-type").className = `badge type-${issue.issue_type}`;
    byTestId("detail-assignee").textContent = issue.assignee || "unassigned";
    byTestId("detail-reporter").textContent = issue.reporter || "unknown";
    byTestId("detail-milestone").textContent = issue.milestone || "none";
    byTestId("detail-due-date").textContent = issue.due_date || "none";
    byTestId("detail-created-at").textContent = fmtTsSec(issue.created_at);
    byTestId("detail-created-at").title = issue.created_at || "";
    byTestId("detail-updated-at").textContent = fmtTsSec(issue.updated_at);
    byTestId("detail-updated-at").title = issue.updated_at || "";
    byTestId("detail-closed-at").textContent = issue.closed_at ? fmtTsSec(issue.closed_at) : "-";
    byTestId("detail-closed-at").title = issue.closed_at || "";
    byTestId("detail-claimed-by").textContent = issue.claimed_by || "-";
    byTestId("detail-claimed-at").textContent = issue.claimed_at ? fmtTsSec(issue.claimed_at) : "-";
    byTestId("detail-claimed-at").title = issue.claimed_at || "";
    const leaseEl = byTestId("detail-claim-expires");
    if (leaseEl) {
      leaseEl.textContent = issue.claim_expires_at
        ? `${fmtTsSec(issue.claim_expires_at)}${issue.is_claim_stale ? " [STALE]" : ""}`
        : "-";
    }
    const revEl = byTestId("detail-review-state");
    if (revEl) {
      revEl.textContent = issue.review_state || "none";
      revEl.className = `badge ${issue.review_state === "approved" ? "status-resolved" : (issue.review_state === "changes_requested" ? "status-blocked" : "")}`;
    }
    const remEl = byTestId("detail-remote-link");
    if (remEl) {
      const rl = issue.remote_link;
      if (rl && rl.provider && rl.repo) {
        const lbl = `${rl.provider}:${rl.repo}#${rl.number || ""}`;
        const safeRemoteUrl = isSafeClientHref(rl.url);
        remEl.innerHTML = safeRemoteUrl
          ? `<a class="clickable-link" href="${esc(safeRemoteUrl)}" target="_blank" rel="noopener noreferrer">${esc(lbl)}</a>`
          : esc(lbl);
      } else {
        remEl.textContent = "-";
      }
    }
    const isRepoSingleton = issue.issue_type === "repo";
    [
      "btn-claim-issue",
      "btn-clone-issue",
      "btn-close-issue",
      "btn-archive-issue",
      "btn-delete-issue",
      "btn-review-request",
      "btn-review-approve",
      "btn-review-changes",
    ].forEach((tid) => {
      const b = byTestId(tid);
      if (b) b.disabled = isRepoSingleton;
    });
    const hbBtn = byTestId("btn-heartbeat-issue");
    if (hbBtn) hbBtn.disabled = isRepoSingleton || issue.status !== "in_progress";
    ["detail-status-select", "edit-status-select"].forEach((tid) => {
      const sel = byTestId(tid);
      if (!sel) return;
      Array.from(sel.options).forEach((opt) => {
        opt.disabled = isRepoSingleton && !["open", "in_progress"].includes(opt.value);
      });
    });
    const scopesHost = byTestId("detail-scopes-list");
    const scopesInp = byTestId("detail-scopes-input");
    const scopesBadge = byTestId("detail-scopes-conflict-badge");
    const scopesArr = Array.isArray(issue.file_scopes) ? issue.file_scopes : [];
    if (scopesHost) {
      scopesHost.innerHTML = scopesArr.length
        ? scopesArr.map((s) => `<span class="scope-pill">${esc(s)}</span>`).join("")
        : `<span style="color:var(--muted); font-size:12px;">none</span>`;
    }
    if (scopesInp && document.activeElement !== scopesInp) scopesInp.value = scopesArr.join(", ");
    if (scopesBadge) scopesBadge.classList.add("hidden");
    if (scopesArr.length && scopesBadge) {
      apiFetch(`/api/issues/${issue.number}/scope-conflicts`).then((cf) => {
        if (state.currentIssue && state.currentIssue.number === issue.number && cf && cf.conflict_count > 0) {
          scopesBadge.textContent = `OVERLAP (${cf.conflict_count})`;
          scopesBadge.classList.remove("hidden");
        }
      }).catch(() => {});
    }
    const baBar = byTestId("detail-before-after-bar");
    const baHost = byTestId("detail-before-after-buttons");
    const baPairs = Array.isArray(issue.before_after_pairs) ? issue.before_after_pairs : [];
    if (baBar && baHost) {
      baHost.innerHTML = "";
      if (baPairs.length > 0) {
        baBar.classList.remove("hidden");
        baPairs.forEach((pair, idx) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "btn btn-sm btn-primary";
          btn.setAttribute("data-testid", `btn-compare-pair-${idx}`);
          btn.textContent = `Compare: ${pair.label || `Pair #${idx + 1}`}`;
          btn.addEventListener("click", () => {
            openImageLightbox(pair.before.src, pair.label || "Before / After Comparison", {
              comparePair: pair,
              startCompare: true,
            });
          });
          baHost.appendChild(btn);
        });
      } else {
        baBar.classList.add("hidden");
      }
    }
    byTestId("detail-status-select").value = issue.status;
    byTestId("detail-type-select").value = issue.issue_type;

    const parentLink = byTestId("detail-parent-link");
    const parentNone = qs("#detail-parent-none");
    if (issue.parent_number) {
      parentLink.textContent = `#${issue.parent_number}`;
      parentLink.classList.remove("hidden");
      parentNone.classList.add("hidden");
      parentLink.onclick = () => openIssueDetail(issue.parent_number);
    } else {
      parentLink.textContent = "";
      parentLink.classList.add("hidden");
      parentNone.classList.remove("hidden");
      parentLink.onclick = null;
    }

    const readyBadge = byTestId("detail-ready-badge");
    if (issue.is_ready) readyBadge.classList.remove("hidden");
    else readyBadge.classList.add("hidden");
    const claimBtn = byTestId("btn-claim-issue");
    if (claimBtn) {
      claimBtn.disabled = isRepoSingleton || issue.status !== "open" || Boolean(issue.archived);
    }

    const archBadge = byTestId("detail-archived-badge");
    if (issue.archived) archBadge.classList.remove("hidden");
    else archBadge.classList.add("hidden");

    const syncBanner = byTestId("detail-sync-point-banner");
    const syncPoints = (issue.comments || []).filter((c) => {
      const txt = String(c.body_text ?? "").toLowerCase();
      return txt.includes("[sync-point]");
    });
    if (syncPoints.length > 0) {
      const latestSync = syncPoints[syncPoints.length - 1];
      byTestId("detail-sync-point-meta").textContent = `Comment #${latestSync.id} by ${latestSync.author} (${fmtTsSec(latestSync.updated_at || latestSync.created_at)})`;
      byTestId("detail-sync-point-body").innerHTML = sanitizeClientHtml(latestSync.body || "");
      syncBanner.classList.remove("hidden");
    } else {
      byTestId("detail-sync-point-meta").textContent = "";
      byTestId("detail-sync-point-body").innerHTML = "";
      syncBanner.classList.add("hidden");
    }

    byTestId("detail-description").innerHTML = sanitizeClientHtml(issue.description || "");

    // Attachments
    const attHost = byTestId("attachments-list");
    const attEmpty = byTestId("attachments-empty");
    attHost.innerHTML = "";
    const issueAtts = issue.attachments || [];
    if (issueAtts.length === 0) {
      attEmpty.classList.remove("hidden");
    } else {
      attEmpty.classList.add("hidden");
      for (const att of issueAtts) {
        const row = document.createElement("div");
        row.className = "rel-row";
        row.setAttribute("data-testid", `attachment-item-${att.id}`);
        const isImg = String(att.mime_type || "").startsWith("image/");
        const previewHtml = isImg
          ? `<img data-testid="attachment-preview-${att.id}" src="${esc(att.url)}" alt="${esc(att.filename)}" style="max-width:48px; max-height:48px; border-radius:4px; border:1px solid var(--border);" />`
          : "";
        const commentBadge = att.comment_id !== null && att.comment_id !== undefined
          ? ` <span class="badge">Comment #${esc(att.comment_id)}</span>`
          : "";
        const descPart = att.description ? ` &bull; ${esc(att.description)}` : "";
        row.innerHTML = `
          <span style="display:flex; align-items:center; gap:10px; flex-wrap:wrap;">
            ${previewHtml}
            <span>
              <strong data-testid="attachment-name-${att.id}">${esc(att.filename)}</strong>
              <span data-testid="attachment-meta-${att.id}" style="font-size:12px; color:var(--muted); margin-left:6px;">
                ${esc(att.size_bytes)} bytes &bull; ${esc(att.mime_type)} &bull; <span class="mono" data-testid="attachment-ts-${att.id}" title="${esc(att.created_at || "")}">${esc(fmtTsSec(att.created_at))}</span>${descPart}${commentBadge}
              </span>
            </span>
          </span>
          <span style="display:flex; gap:6px; align-items:center;">
            <a class="btn btn-sm" data-testid="btn-download-attachment-${att.id}" href="${esc(att.download_url)}" download="${esc(att.filename)}">Download</a>
            <button type="button" class="btn btn-danger btn-sm" data-testid="btn-remove-attachment-${att.id}">Remove</button>
          </span>
        `;
        byTestId(`btn-remove-attachment-${att.id}`, row).addEventListener("click", async () => {
          try {
            await deleteIssueAttachment(issue.number, att.id);
            await openIssueDetail(issue.number);
          } catch (err) {
            showModalError("attachment-upload-error", err.message);
          }
        });
        attHost.appendChild(row);
      }
    }

    // Labels
    const labelsHost = byTestId("detail-labels");
    labelsHost.innerHTML = "";
    for (const lbl of issue.labels || []) {
      const chip = document.createElement("span");
      chip.className = "label-chip";
      chip.setAttribute("data-testid", `detail-label-chip-${lbl}`);
      chip.innerHTML = `${esc(lbl)} <button type="button" class="chip-remove" data-testid="btn-remove-issue-label-${esc(lbl)}" title="Remove label">&times;</button>`;
      byTestId(`btn-remove-issue-label-${lbl}`, chip).addEventListener("click", async () => {
        try {
          const updated = await apiFetch(`/api/issues/${issue.number}`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ remove_labels: [lbl] }),
          });
          renderIssueDetail(updated);
          syncOpenEditForm(updated, { forceTimestamp: true });
        } catch (err) {
          showGlobalError(err.message);
        }
      });
      labelsHost.appendChild(chip);
    }

    // Relationships
    const relHost = byTestId("relationships-list");
    relHost.innerHTML = "";
    for (const rel of issue.relationships || []) {
      const row = document.createElement("div");
      row.className = "rel-row";
      row.setAttribute("data-testid", `relationship-item-${rel.id}`);
      row.innerHTML = `
        <span>
          <strong>${esc(rel.relation_type)}</strong>
          <a class="clickable-link" data-testid="relationship-target-${rel.id}">${esc(rel.target_display_id)}</a>
          &mdash; ${esc(rel.target_summary)} <span class="badge status-${esc(rel.target_status)}">${esc(rel.target_status)}</span>
          <span class="mono" style="font-size:11px; color:var(--muted); margin-left:6px;" data-testid="relationship-ts-${rel.id}" title="${esc(rel.created_at || "")}">${esc(fmtTsSec(rel.created_at))}</span>
        </span>
        <button type="button" class="btn btn-sm" data-testid="btn-remove-relationship-${rel.id}">Remove</button>
      `;
      byTestId(`relationship-target-${rel.id}`, row).addEventListener("click", () => openIssueDetail(rel.target_number));
      byTestId(`btn-remove-relationship-${rel.id}`, row).addEventListener("click", async () => {
        try {
          await apiFetch(`/api/issues/${issue.number}/relationships/${rel.id}`, { method: "DELETE" });
          await openIssueDetail(issue.number);
        } catch (err) {
          showGlobalError(err.message);
        }
      });
      relHost.appendChild(row);
    }

    // Acceptance Checklist
    renderChecklistSection(issue);
    // Sub-Issues
    renderSubissuesSection(issue);
    // Git Commits & Hook Status
    renderCommitsSection(issue);
    loadGitHookStatus();
    // Dependency DAG SVG
    loadDependencyGraph(issue.number);
    // Review Gate & Verification Ledger
    renderReviewSection(issue);
    renderVerificationsSection(issue);

    // Comments
    let preservedCommentDraft = null;
    let preservedCommentSync = null;
    let preservedCommentStatus = "";
    let preservedCommentError = null;
    let preservedCommentTrace = null;
    if (state.editingCommentId !== null) {
      const activeEd = editors[`edit-comment-${state.editingCommentId}`];
      if (activeEd) preservedCommentDraft = activeEd.getValue();
      const activeSyncCb = byTestId(`edit-comment-sync-checkbox-${state.editingCommentId}`);
      if (activeSyncCb) preservedCommentSync = activeSyncCb.checked;
      const activeStatusSel = byTestId(`edit-comment-status-select-${state.editingCommentId}`);
      if (activeStatusSel) preservedCommentStatus = activeStatusSel.value;
      const activeErrBox = byTestId(`edit-comment-error-${state.editingCommentId}`);
      if (activeErrBox && !activeErrBox.classList.contains("hidden") && activeErrBox.textContent) {
        preservedCommentError = activeErrBox.textContent;
      }
      const cid = state.editingCommentId;
      if (byTestId(`edit-comment-commit-sha-${cid}`)) {
        preservedCommentTrace = {
          commit_sha: (byTestId(`edit-comment-commit-sha-${cid}`) || {}).value ?? "",
          git_branch: (byTestId(`edit-comment-git-branch-${cid}`) || {}).value ?? "",
          release_tag: (byTestId(`edit-comment-release-tag-${cid}`) || {}).value ?? "",
          release_status: (byTestId(`edit-comment-release-status-${cid}`) || {}).value ?? "",
          commit_url: (byTestId(`edit-comment-commit-url-${cid}`) || {}).value ?? "",
          release_url: (byTestId(`edit-comment-release-url-${cid}`) || {}).value ?? "",
        };
      }
    }
    let preservedAppendDraft = null;
    let preservedAppendSync = false;
    let preservedAppendStatus = "";
    let preservedAppendError = null;
    if (state.appendingCommentId !== null) {
      const activeAppEd = editors[`append-comment-${state.appendingCommentId}`];
      if (activeAppEd) preservedAppendDraft = activeAppEd.getValue();
      const activeAppSync = byTestId(`append-comment-sync-checkbox-${state.appendingCommentId}`);
      if (activeAppSync) preservedAppendSync = activeAppSync.checked;
      const activeAppStatus = byTestId(`append-comment-status-select-${state.appendingCommentId}`);
      if (activeAppStatus) preservedAppendStatus = activeAppStatus.value;
      const activeAppErr = byTestId(`append-comment-error-${state.appendingCommentId}`);
      if (activeAppErr && !activeAppErr.classList.contains("hidden") && activeAppErr.textContent) {
        preservedAppendError = activeAppErr.textContent;
      }
    }
    const rawAllComments = issue.comments || [];
    const allComments = state.issueCommentsTag
      ? rawAllComments.filter((c) => Array.isArray(c.tags) && c.tags.includes(state.issueCommentsTag))
      : rawAllComments;
    const totalComments = allComments.length;
    const perPageVal = state.issueCommentsPerPage === "all" ? Math.max(totalComments, 1) : Math.max(1, Number(state.issueCommentsPerPage) || 10);
    const totalCommentPages = Math.max(1, Math.ceil(totalComments / perPageVal));
    const focusCid = state.editingCommentId || state.appendingCommentId || state.highlightedCommentId;
    if (focusCid) {
      const focusIdx = allComments.findIndex((cm) => cm.id === focusCid);
      if (focusIdx >= 0) {
        state.issueCommentsPage = Math.floor(focusIdx / perPageVal) + 1;
      }
    }
    state.issueCommentsPage = Math.min(Math.max(1, state.issueCommentsPage), totalCommentPages);
    const startIdx = (state.issueCommentsPage - 1) * perPageVal;
    const visibleComments = state.issueCommentsPerPage === "all"
      ? allComments
      : allComments.slice(startIdx, startIdx + perPageVal);

    const headingEl = byTestId("issue-comments-heading");
    if (headingEl) headingEl.textContent = `Comments (${totalComments})`;
    const pageInfoEl = byTestId("issue-comments-page-info");
    if (pageInfoEl) {
      pageInfoEl.textContent = totalComments === 0
        ? "0 comments"
        : `Page ${state.issueCommentsPage} of ${totalCommentPages} (showing ${startIdx + 1}-${startIdx + visibleComments.length} of ${totalComments})`;
    }
    const perPageSel = byTestId("issue-comments-per-page");
    if (perPageSel) perPageSel.value = String(state.issueCommentsPerPage);
    const cmtPagBar = byTestId("issue-comments-pagination");
    if (cmtPagBar) {
      if (totalCommentPages > 1) {
        cmtPagBar.classList.remove("hidden");
        byTestId("btn-issue-comments-first").disabled = state.issueCommentsPage <= 1;
        byTestId("btn-issue-comments-prev").disabled = state.issueCommentsPage <= 1;
        byTestId("btn-issue-comments-next").disabled = state.issueCommentsPage >= totalCommentPages;
        byTestId("btn-issue-comments-last").disabled = state.issueCommentsPage >= totalCommentPages;
        byTestId("btn-issue-comments-last").dataset.lastPage = String(totalCommentPages);
      } else {
        cmtPagBar.classList.add("hidden");
      }
    }

    const cmtHost = byTestId("comments-list");
    cmtHost.innerHTML = "";
    for (const c of visibleComments) {
      const isSync = String(c.body_text ?? "").toLowerCase().includes("[sync-point]");
      const isHighlighted = state.highlightedCommentId === c.id;
      const uid = c.display_id || `C-${c.id}`;
      const card = document.createElement("div");
      card.id = `comment-${c.id}`;
      const classes = ["comment-card"];
      if (isSync) classes.push("comment-sync");
      if (isHighlighted) classes.push("comment-highlight");
      card.className = classes.join(" ");
      card.setAttribute("data-testid", `comment-item-${c.id}`);
      const isEditing = state.editingCommentId === c.id;
      const isAppending = state.appendingCommentId === c.id;
      const hasPreservedErr = isEditing && Boolean(preservedCommentError);
      const hasPreservedAppErr = isAppending && Boolean(preservedAppendError);
      const cAtts = c.attachments || [];
      card.innerHTML = `
        <div class="comment-head">
          <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap;">
            <span class="badge comment-uid-badge" data-testid="comment-uid-${c.id}" title="Globally unique comment ID">${esc(uid)}</span>
            <strong data-testid="comment-author-${c.id}">${esc(c.author)}</strong>
            &bull; <span class="mono" data-testid="comment-created-at-${c.id}" title="${esc(c.created_at)}">${esc(fmtTsSec(c.created_at))}</span>
            ${isSync ? `<span class="badge badge-sync" data-testid="comment-sync-badge-${c.id}">[SYNC-POINT]</span>` : ""}
            ${c.is_edited ? `<span class="badge" data-testid="comment-edited-indicator-${c.id}" title="${esc(c.updated_at)}">edited ${esc(fmtTsSec(c.updated_at))}</span>` : ""}
          </div>
          <div style="display:flex; gap:6px; flex-wrap:wrap;">
            <button type="button" class="btn btn-sm" data-testid="btn-copy-comment-id-${c.id}" title="Copy unique comment ID">Copy ID</button>
            <button type="button" class="btn btn-sm" data-testid="btn-edit-comment-${c.id}">Edit</button>
            <button type="button" class="btn btn-sm" data-testid="btn-append-comment-${c.id}">Append</button>
            <button type="button" class="btn btn-danger btn-sm" data-testid="btn-delete-comment-${c.id}">Delete</button>
          </div>
        </div>
        <div class="${isEditing ? "hidden" : ""}">${renderCommentTraceabilityHtml(c, "comment")}</div>
        <div class="rich-rendered ${isEditing ? "hidden" : ""}" data-testid="comment-body-${c.id}">${sanitizeClientHtml(c.body || "")}</div>
        <div class="${isEditing ? "hidden" : ""}" data-testid="comment-attachments-${c.id}" style="margin-top:8px;"></div>
        <div class="edit-comment-box ${isEditing ? "" : "hidden"}" id="edit-comment-box-${c.id}">
          <div id="edit-comment-host-${c.id}"></div>
          <div data-testid="edit-comment-attachments-list-${c.id}" style="margin-top:8px;"></div>
          <div style="margin-top:6px;">
            <input type="file" multiple data-testid="edit-comment-attachments-input-${c.id}" aria-label="Attach files to edited comment C-${c.id}" />
          </div>
          <div style="margin-top:6px; display:flex; gap:6px; flex-wrap:wrap; align-items:center;">
            <input type="text" data-testid="edit-comment-commit-sha-${c.id}" value="${esc((isEditing && preservedCommentTrace) ? preservedCommentTrace.commit_sha : (c.commit_sha || ""))}" placeholder="Commit SHA" aria-label="Edit comment commit SHA" style="width:170px;" />
            <input type="text" data-testid="edit-comment-git-branch-${c.id}" value="${esc((isEditing && preservedCommentTrace) ? preservedCommentTrace.git_branch : (c.git_branch || ""))}" placeholder="Branch" aria-label="Edit comment branch" style="width:110px;" />
            <input type="text" data-testid="edit-comment-release-tag-${c.id}" value="${esc((isEditing && preservedCommentTrace) ? preservedCommentTrace.release_tag : (c.release_tag || ""))}" placeholder="Release tag" aria-label="Edit comment release tag" style="width:120px;" />
            <select data-testid="edit-comment-release-status-${c.id}" aria-label="Edit comment release status" style="width:auto;">
              ${(() => {
                const effRs = (isEditing && preservedCommentTrace) ? preservedCommentTrace.release_status : (c.release_status || "");
                return `
                  <option value="" ${!effRs ? "selected" : ""}>Release status (none)</option>
                  <option value="local_only" ${effRs === "local_only" ? "selected" : ""}>local_only</option>
                  <option value="pushed" ${effRs === "pushed" ? "selected" : ""}>pushed</option>
                  <option value="tagged" ${effRs === "tagged" ? "selected" : ""}>tagged</option>
                  <option value="released" ${effRs === "released" ? "selected" : ""}>released</option>
                `;
              })()}
            </select>
            <button type="button" class="btn btn-sm" data-testid="btn-edit-comment-fill-git-${c.id}">Fill from Git</button>
          </div>
          <div style="margin-top:6px; display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
            <input type="url" data-testid="edit-comment-commit-url-${c.id}" value="${esc((isEditing && preservedCommentTrace) ? preservedCommentTrace.commit_url : (c.commit_url || ""))}" placeholder="Commit URL (GitHub / GitLab / VCS)" aria-label="Edit comment commit URL" style="flex:1; min-width:200px;" />
            <input type="url" data-testid="edit-comment-release-url-${c.id}" value="${esc((isEditing && preservedCommentTrace) ? preservedCommentTrace.release_url : (c.release_url || ""))}" placeholder="Release URL (GitHub / GitLab / etc.)" aria-label="Edit comment release URL" style="flex:1; min-width:200px;" />
          </div>
          <div style="margin-top:6px; display:flex; gap:10px; flex-wrap:wrap; align-items:center;">
            <label style="display:inline-flex; align-items:center; gap:6px; font-weight:normal;">
              <input type="checkbox" data-testid="edit-comment-sync-checkbox-${c.id}" ${(isEditing && preservedCommentSync !== null ? preservedCommentSync : isSync) ? "checked" : ""} />
              Mark as [SYNC-POINT] handoff comment
            </label>
            <select data-testid="edit-comment-status-select-${c.id}" style="width:auto;" title="Optionally transition issue status">
              <option value="">Status (unchanged)</option>
              <option value="open" ${isEditing && preservedCommentStatus === "open" ? "selected" : ""}>open</option>
              <option value="in_progress" ${isEditing && preservedCommentStatus === "in_progress" ? "selected" : ""}>in_progress</option>
              <option value="in_review" ${isEditing && preservedCommentStatus === "in_review" ? "selected" : ""}>in_review</option>
              <option value="blocked" ${isEditing && preservedCommentStatus === "blocked" ? "selected" : ""}>blocked</option>
              <option value="on_hold" ${isEditing && preservedCommentStatus === "on_hold" ? "selected" : ""}>on_hold</option>
              <option value="resolved" ${isEditing && preservedCommentStatus === "resolved" ? "selected" : ""}>resolved</option>
              <option value="closed" ${isEditing && preservedCommentStatus === "closed" ? "selected" : ""}>closed</option>
              <option value="canceled" ${isEditing && preservedCommentStatus === "canceled" ? "selected" : ""}>canceled</option>
            </select>
          </div>
          <div class="error-banner ${hasPreservedErr ? "" : "hidden"}" data-testid="edit-comment-error-${c.id}" style="margin-top:8px;">${hasPreservedErr ? esc(preservedCommentError) : ""}</div>
          <div style="display:flex; gap:8px; margin-top:8px;">
            <button type="button" class="btn btn-primary btn-sm" data-testid="btn-save-comment-${c.id}">Save Comment</button>
            <button type="button" class="btn btn-sm" data-testid="btn-cancel-comment-${c.id}">Cancel</button>
          </div>
        </div>
        <div class="edit-comment-box ${isAppending ? "" : "hidden"}" id="append-comment-box-${c.id}" data-testid="append-comment-box-${c.id}" style="margin-top:8px;">
          <div style="font-size:12px; color:var(--muted); margin-bottom:4px;"><strong>Append to Comment #${c.id}</strong></div>
          <div id="append-comment-host-${c.id}"></div>
          <div style="margin-top:6px; display:flex; gap:10px; flex-wrap:wrap; align-items:center;">
            <label style="display:inline-flex; align-items:center; gap:6px; font-weight:normal;">
              <input type="checkbox" data-testid="append-comment-sync-checkbox-${c.id}" ${isAppending && preservedAppendSync ? "checked" : ""} />
              Mark as [SYNC-POINT]
            </label>
            <select data-testid="append-comment-status-select-${c.id}" style="width:auto;" title="Optionally transition issue status">
              <option value="">Status (unchanged)</option>
              <option value="open" ${isAppending && preservedAppendStatus === "open" ? "selected" : ""}>open</option>
              <option value="in_progress" ${isAppending && preservedAppendStatus === "in_progress" ? "selected" : ""}>in_progress</option>
              <option value="in_review" ${isAppending && preservedAppendStatus === "in_review" ? "selected" : ""}>in_review</option>
              <option value="blocked" ${isAppending && preservedAppendStatus === "blocked" ? "selected" : ""}>blocked</option>
              <option value="on_hold" ${isAppending && preservedAppendStatus === "on_hold" ? "selected" : ""}>on_hold</option>
              <option value="resolved" ${isAppending && preservedAppendStatus === "resolved" ? "selected" : ""}>resolved</option>
              <option value="closed" ${isAppending && preservedAppendStatus === "closed" ? "selected" : ""}>closed</option>
              <option value="canceled" ${isAppending && preservedAppendStatus === "canceled" ? "selected" : ""}>canceled</option>
            </select>
          </div>
          <div class="error-banner ${hasPreservedAppErr ? "" : "hidden"}" data-testid="append-comment-error-${c.id}" style="margin-top:8px;">${hasPreservedAppErr ? esc(preservedAppendError) : ""}</div>
          <div style="display:flex; gap:8px; margin-top:8px;">
            <button type="button" class="btn btn-primary btn-sm" data-testid="btn-submit-append-comment-${c.id}">Append to Comment</button>
            <button type="button" class="btn btn-sm" data-testid="btn-cancel-append-comment-${c.id}">Cancel</button>
          </div>
        </div>
      `;

      const cCopyBtn = byTestId(`btn-copy-comment-id-${c.id}`, card);
      if (cCopyBtn) {
        cCopyBtn.addEventListener("click", () => copyCommentUidToClipboard(uid, cCopyBtn));
      }
      const cCopyShaBtn = byTestId(`btn-copy-comment-sha-${c.id}`, card);
      if (cCopyShaBtn && c.commit_sha) {
        cCopyShaBtn.addEventListener("click", () => copyCommentUidToClipboard(c.commit_sha, cCopyShaBtn));
      }
      const cEditFillGitBtn = byTestId(`btn-edit-comment-fill-git-${c.id}`, card);
      if (cEditFillGitBtn) {
        cEditFillGitBtn.addEventListener("click", async () => {
          try {
            const head = await apiFetch("/api/git-head");
            if (!head.available) {
              showGlobalError(head.reason || "No git repository available.");
              return;
            }
            if (head.commit_sha) byTestId(`edit-comment-commit-sha-${c.id}`, card).value = head.commit_sha;
            if (head.git_branch) byTestId(`edit-comment-git-branch-${c.id}`, card).value = head.git_branch;
            if (head.release_tag) byTestId(`edit-comment-release-tag-${c.id}`, card).value = head.release_tag;
            if (head.release_status) byTestId(`edit-comment-release-status-${c.id}`, card).value = head.release_status;
            if (head.commit_url) byTestId(`edit-comment-commit-url-${c.id}`, card).value = head.commit_url;
            if (head.release_url) byTestId(`edit-comment-release-url-${c.id}`, card).value = head.release_url;
          } catch (err) {
            showGlobalError(err.message);
          }
        });
      }

      const cAttHost = byTestId(`comment-attachments-${c.id}`, card);
      for (const att of cAtts) {
        const aRow = document.createElement("div");
        aRow.className = "rel-row";
        aRow.setAttribute("data-testid", `comment-attachment-item-${att.id}`);
        aRow.innerHTML = `
          <span><strong>${esc(att.filename)}</strong> <span style="color:var(--muted); font-size:12px;">(${esc(att.size_bytes)} bytes &bull; ${esc(att.mime_type)} &bull; <span class="mono" data-testid="comment-attachment-ts-${att.id}" title="${esc(att.created_at || "")}">${esc(fmtTsSec(att.created_at))}</span>)</span></span>
          <span style="display:flex; gap:6px;">
            <a class="btn btn-sm" data-testid="btn-download-comment-attachment-${att.id}" href="${esc(att.download_url)}" download="${esc(att.filename)}">Download</a>
            <button type="button" class="btn btn-danger btn-sm" data-testid="btn-remove-comment-attachment-${att.id}">Remove</button>
          </span>
        `;
        byTestId(`btn-remove-comment-attachment-${att.id}`, aRow).addEventListener("click", async () => {
          try {
            await deleteIssueAttachment(issue.number, att.id, c.id);
            await openIssueDetail(issue.number);
          } catch (err) {
            showGlobalError(err.message);
          }
        });
        cAttHost.appendChild(aRow);
      }

      if (isEditing) {
        const host = qs(`#edit-comment-host-${c.id}`, card);
        const initDraft = preservedCommentDraft !== null ? preservedCommentDraft : (c.body || "");
        const ed = createRichEditor(`edit-comment-${c.id}`, initDraft);
        host.appendChild(ed.el);

        const editCmtAttHost = byTestId(`edit-comment-attachments-list-${c.id}`, card);
        const renderEditCmtAtts = () => {
          editCmtAttHost.innerHTML = "";
          for (const att of cAtts) {
            const marked = state.editCommentMarkedRemoveIds.has(att.id);
            const row = document.createElement("div");
            row.className = "rel-row";
            row.innerHTML = `
              <span style="${marked ? "text-decoration:line-through; color:var(--muted);" : ""}">
                <strong>${esc(att.filename)}</strong> (${esc(att.size_bytes)} bytes)${marked ? " [will remove]" : ""}
              </span>
              <button type="button" class="btn btn-sm ${marked ? "" : "btn-danger"}" data-testid="btn-edit-comment-remove-attachment-${att.id}">
                ${marked ? "Undo" : "Remove"}
              </button>
            `;
            byTestId(`btn-edit-comment-remove-attachment-${att.id}`, row).addEventListener("click", () => {
              if (state.editCommentMarkedRemoveIds.has(att.id)) state.editCommentMarkedRemoveIds.delete(att.id);
              else state.editCommentMarkedRemoveIds.add(att.id);
              renderEditCmtAtts();
            });
            editCmtAttHost.appendChild(row);
          }
        };
        renderEditCmtAtts();
      }
      if (isAppending) {
        const appHost = qs(`#append-comment-host-${c.id}`, card);
        const appInit = preservedAppendDraft !== null ? preservedAppendDraft : "";
        const appEd = createRichEditor(`append-comment-${c.id}`, appInit);
        appHost.appendChild(appEd.el);
      }

      byTestId(`btn-edit-comment-${c.id}`, card).addEventListener("click", () => {
        if (state.editingCommentId !== null && editors[`edit-comment-${state.editingCommentId}`]) {
          editors[`edit-comment-${state.editingCommentId}`].discardUploads();
          delete editors[`edit-comment-${state.editingCommentId}`];
        }
        if (state.appendingCommentId !== null && editors[`append-comment-${state.appendingCommentId}`]) {
          editors[`append-comment-${state.appendingCommentId}`].discardUploads();
          delete editors[`append-comment-${state.appendingCommentId}`];
        }
        state.appendingCommentId = null;
        state.editCommentMarkedRemoveIds.clear();
        state.editingCommentId = c.id;
        delete editors[`edit-comment-${c.id}`];
        renderIssueDetail(state.currentIssue);
      });
      byTestId(`btn-append-comment-${c.id}`, card).addEventListener("click", () => {
        if (state.editingCommentId !== null && editors[`edit-comment-${state.editingCommentId}`]) {
          editors[`edit-comment-${state.editingCommentId}`].discardUploads();
          delete editors[`edit-comment-${state.editingCommentId}`];
        }
        if (state.appendingCommentId !== null && editors[`append-comment-${state.appendingCommentId}`]) {
          editors[`append-comment-${state.appendingCommentId}`].discardUploads();
          delete editors[`append-comment-${state.appendingCommentId}`];
        }
        state.editingCommentId = null;
        state.editCommentMarkedRemoveIds.clear();
        state.appendingCommentId = c.id;
        delete editors[`append-comment-${c.id}`];
        renderIssueDetail(state.currentIssue);
      });
      byTestId(`btn-cancel-append-comment-${c.id}`, card).addEventListener("click", () => {
        if (editors[`append-comment-${c.id}`]) {
          editors[`append-comment-${c.id}`].discardUploads();
          delete editors[`append-comment-${c.id}`];
        }
        state.appendingCommentId = null;
        renderIssueDetail(state.currentIssue);
      });
      byTestId(`btn-submit-append-comment-${c.id}`, card).addEventListener("click", async () => {
        const errBox = byTestId(`append-comment-error-${c.id}`, card);
        errBox.classList.add("hidden");
        const ed = editors[`append-comment-${c.id}`];
        const bodyVal = ed ? ed.getValue() : "";
        const syncCb = byTestId(`append-comment-sync-checkbox-${c.id}`, card);
        const asSync = Boolean(syncCb && syncCb.checked);
        const statusSel = byTestId(`append-comment-status-select-${c.id}`, card);
        const targetStatus = statusSel && statusSel.value ? statusSel.value : undefined;
        try {
          const payload = { body: bodyVal, as_sync_point: asSync };
          if (targetStatus) payload.status = targetStatus;
          await apiFetch(`/api/issues/${issue.number}/comments/${c.id}/append`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          });
          if (ed) await ed.commitUploads(bodyVal);
          delete editors[`append-comment-${c.id}`];
          state.appendingCommentId = null;
          await openIssueDetail(issue.number);
        } catch (err) {
          const latestErrBox = byTestId(`append-comment-error-${c.id}`) || errBox;
          latestErrBox.textContent = err.message;
          latestErrBox.classList.remove("hidden");
        }
      });
      byTestId(`btn-cancel-comment-${c.id}`, card).addEventListener("click", () => {
        if (editors[`edit-comment-${c.id}`]) {
          editors[`edit-comment-${c.id}`].discardUploads();
          delete editors[`edit-comment-${c.id}`];
        }
        state.editCommentMarkedRemoveIds.clear();
        state.editingCommentId = null;
        renderIssueDetail(state.currentIssue);
      });
      byTestId(`btn-save-comment-${c.id}`, card).addEventListener("click", async () => {
        const errBox = byTestId(`edit-comment-error-${c.id}`, card);
        errBox.classList.add("hidden");
        const ed = editors[`edit-comment-${c.id}`];
        const bodyVal = ed ? ed.getValue() : "";
        const syncEditCb = byTestId(`edit-comment-sync-checkbox-${c.id}`, card);
        const wantSync = Boolean(syncEditCb && syncEditCb.checked);
        const editStatusSel = byTestId(`edit-comment-status-select-${c.id}`, card);
        const targetStatus = editStatusSel && editStatusSel.value ? editStatusSel.value : undefined;
        const editSha = (byTestId(`edit-comment-commit-sha-${c.id}`, card) || {}).value ?? "";
        const editBranch = (byTestId(`edit-comment-git-branch-${c.id}`, card) || {}).value ?? "";
        const editTag = (byTestId(`edit-comment-release-tag-${c.id}`, card) || {}).value ?? "";
        const editRelStatus = (byTestId(`edit-comment-release-status-${c.id}`, card) || {}).value ?? "";
        const editCommitUrl = (byTestId(`edit-comment-commit-url-${c.id}`, card) || {}).value ?? "";
        const editReleaseUrl = (byTestId(`edit-comment-release-url-${c.id}`, card) || {}).value ?? "";
        const editAttInput = byTestId(`edit-comment-attachments-input-${c.id}`, card);
        const newFiles = Array.from((editAttInput && editAttInput.files) || []);
        if (newFiles.some((f) => f.size === 0)) {
          errBox.textContent = "Attachment file cannot be empty.";
          errBox.classList.remove("hidden");
          return;
        }
        let commentPatchDone = false;
        try {
          const tracePatch = {
            commit_sha: editSha.trim(),
            git_branch: editBranch.trim(),
            release_tag: editTag.trim(),
            release_status: editRelStatus.trim(),
          };
          if (editCommitUrl.trim()) tracePatch.commit_url = editCommitUrl.trim();
          else if (!editSha.trim()) tracePatch.commit_url = "";
          if (editReleaseUrl.trim()) tracePatch.release_url = editReleaseUrl.trim();
          else if (!editTag.trim()) tracePatch.release_url = "";
          if (wantSync) {
            const syncPayload = { comment_id: c.id, body: bodyVal, ...tracePatch };
            if (targetStatus) syncPayload.status = targetStatus;
            await apiFetch(`/api/issues/${issue.number}/comments/sync`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(syncPayload),
            });
          } else {
            const patchPayload = { body: bodyVal, ...tracePatch };
            if (targetStatus) patchPayload.status = targetStatus;
            await apiFetch(`/api/issues/${issue.number}/comments/${c.id}`, {
              method: "PATCH",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(patchPayload),
            });
          }
          commentPatchDone = true;
          if (ed) await ed.commitUploads(bodyVal);
          for (const attId of Array.from(state.editCommentMarkedRemoveIds)) {
            await deleteIssueAttachment(issue.number, attId, c.id);
            state.editCommentMarkedRemoveIds.delete(attId);
          }
          for (const file of newFiles) {
            await uploadIssueAttachment(issue.number, file, "", c.id);
          }
          delete editors[`edit-comment-${c.id}`];
          state.editCommentMarkedRemoveIds.clear();
          state.editingCommentId = null;
          await openIssueDetail(issue.number);
        } catch (err) {
          if (commentPatchDone) {
            try {
              await openIssueDetail(issue.number);
            } catch (_) {}
          }
          const latestErrBox = byTestId(`edit-comment-error-${c.id}`) || errBox;
          latestErrBox.textContent = err.message;
          latestErrBox.classList.remove("hidden");
        }
      });
      byTestId(`btn-delete-comment-${c.id}`, card).addEventListener("click", async () => {
        try {
          await apiFetch(`/api/issues/${issue.number}/comments/${c.id}`, { method: "DELETE" });
          if (state.editingCommentId === c.id) {
            const edKey = `edit-comment-${c.id}`;
            if (editors[edKey]) {
              await editors[edKey].discardUploads();
              delete editors[edKey];
            }
            state.editCommentMarkedRemoveIds.clear();
            state.editingCommentId = null;
          }
          if (state.appendingCommentId === c.id) {
            const appKey = `append-comment-${c.id}`;
            if (editors[appKey]) {
              await editors[appKey].discardUploads();
              delete editors[appKey];
            }
            state.appendingCommentId = null;
          }
          await openIssueDetail(issue.number);
        } catch (err) {
          showGlobalError(err.message);
        }
      });
      cmtHost.appendChild(card);
    }

    // Activity History
    const actHost = byTestId("activity-history-list");
    actHost.innerHTML = "";
    for (const ev of issue.activity || []) {
      const row = document.createElement("div");
      row.className = "activity-row";
      row.setAttribute("data-testid", `activity-item-${ev.id}`);
      const changesText = (ev.changes || [])
        .map((ch) => `${ch.field}: ${JSON.stringify(ch.old)} -> ${JSON.stringify(ch.new)}`)
        .join("; ");
      row.innerHTML = `
        <span class="mono" data-testid="activity-ts-${ev.id}" title="${esc(ev.created_at)}">${esc(fmtTsSec(ev.created_at))}</span> &bull;
        <strong>${esc(ev.event_type)}</strong> by <em>${esc(ev.actor)}</em> &mdash; ${esc(ev.summary)}
        ${changesText ? `<span style="color:var(--muted);"> (${esc(changesText)})</span>` : ""}
      `;
      actHost.appendChild(row);
    }
  }

  function renderChecklistSection(issue) {
    const items = issue.checklist || [];
    const prog = issue.checklist_progress || { done: 0, total: items.length, pct: 0 };
    byTestId("checklist-progress-label").textContent = `${prog.done}/${prog.total}`;
    byTestId("checklist-progress-bar").style.width = `${prog.pct || 0}%`;
    const host = byTestId("checklist-items-list");
    host.innerHTML = "";
    for (const item of items) {
      const row = document.createElement("div");
      row.className = "rel-row";
      row.setAttribute("data-testid", `checklist-item-${item.id}`);
      const clTsLabel = item.completed && item.completed_at
        ? `completed ${fmtTsSec(item.completed_at)}`
        : `added ${fmtTsSec(item.created_at)}`;
      row.innerHTML = `
        <span style="display:flex; align-items:center; gap:8px; flex:1; flex-wrap:wrap;">
          <input type="checkbox" data-testid="checklist-checkbox-${item.id}" aria-label="Toggle checklist item ${esc(item.title)}" ${item.completed ? "checked" : ""} />
          <span data-testid="checklist-title-${item.id}" style="${item.completed ? "text-decoration:line-through; color:var(--muted);" : ""}">${esc(item.title)}</span>
          <span class="mono" style="font-size:11px; color:var(--muted);" data-testid="checklist-ts-${item.id}" title="${esc(item.completed_at || item.created_at || "")}">${esc(clTsLabel)}</span>
          <input type="text" class="hidden" data-testid="checklist-edit-input-${item.id}" value="${esc(item.title)}" style="max-width:260px;" />
        </span>
        <span style="display:flex; gap:6px; align-items:center;">
          <button type="button" class="btn btn-sm" data-testid="btn-edit-checklist-${item.id}">Edit</button>
          <button type="button" class="btn btn-primary btn-sm hidden" data-testid="btn-save-checklist-${item.id}">Save</button>
          <button type="button" class="btn btn-danger btn-sm" data-testid="btn-delete-checklist-${item.id}">Delete</button>
        </span>
      `;
      byTestId(`checklist-checkbox-${item.id}`, row).addEventListener("change", async () => {
        try {
          await apiFetch(`/api/issues/${issue.number}/checklist/${item.id}/toggle`, { method: "POST" });
          await openIssueDetail(issue.number, { preserveTransient: true });
        } catch (err) {
          showGlobalError(err.message);
        }
      });
      byTestId(`btn-edit-checklist-${item.id}`, row).addEventListener("click", () => {
        byTestId(`checklist-title-${item.id}`, row).classList.add("hidden");
        byTestId(`checklist-edit-input-${item.id}`, row).classList.remove("hidden");
        byTestId(`btn-edit-checklist-${item.id}`, row).classList.add("hidden");
        byTestId(`btn-save-checklist-${item.id}`, row).classList.remove("hidden");
      });
      byTestId(`btn-save-checklist-${item.id}`, row).addEventListener("click", async () => {
        const newTitle = byTestId(`checklist-edit-input-${item.id}`, row).value;
        try {
          await apiFetch(`/api/issues/${issue.number}/checklist/${item.id}`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ title: newTitle }),
          });
          await openIssueDetail(issue.number, { preserveTransient: true });
        } catch (err) {
          showGlobalError(err.message);
        }
      });
      byTestId(`btn-delete-checklist-${item.id}`, row).addEventListener("click", async () => {
        try {
          await apiFetch(`/api/issues/${issue.number}/checklist/${item.id}`, { method: "DELETE" });
          await openIssueDetail(issue.number, { preserveTransient: true });
        } catch (err) {
          showGlobalError(err.message);
        }
      });
      host.appendChild(row);
    }
  }

  function renderSubissuesSection(issue) {
    const subs = issue.subissues || [];
    const prog = issue.subissue_progress || { done: 0, total: subs.length, pct: 0 };
    byTestId("subissues-progress").textContent = `${prog.done}/${prog.total}`;
    const host = byTestId("subissues-list");
    host.innerHTML = "";
    for (const sub of subs) {
      const row = document.createElement("div");
      row.className = "rel-row";
      row.setAttribute("data-testid", `subissue-item-${sub.number}`);
      row.innerHTML = `
        <span>
          <a class="clickable-link" data-testid="subissue-link-${sub.number}">${esc(sub.display_id)}</a>
          &mdash; ${esc(sub.summary)}
        </span>
        <span class="badge status-${esc(sub.status)}">${esc(sub.status)}</span>
      `;
      byTestId(`subissue-link-${sub.number}`, row).addEventListener("click", () => openIssueDetail(sub.number));
      host.appendChild(row);
    }
  }

  function renderCommitsSection(issue) {
    const commits = issue.commits || [];
    const host = byTestId("commits-list");
    host.innerHTML = "";
    for (const cm of commits) {
      const row = document.createElement("div");
      row.className = "rel-row";
      row.setAttribute("data-testid", `commit-item-${cm.id}`);
      const cmTsRaw = cm.committed_at || cm.created_at || "";
      row.innerHTML = `
        <span>
          <code class="mono">${esc(cm.short_sha)}</code>
          <span class="badge">${esc(cm.link_kind)}</span>
          <strong>${esc(cm.subject)}</strong>
          <span style="color:var(--muted); font-size:12px;">(${esc(cm.author || "unknown")})</span>
          <span class="mono" style="color:var(--muted); font-size:11px; margin-left:6px;" data-testid="commit-ts-${cm.id}" title="${esc(cmTsRaw)}">${esc(fmtTsSec(cmTsRaw))}</span>
        </span>
        <button type="button" class="btn btn-sm btn-danger" data-testid="btn-unlink-commit-${cm.id}">Unlink</button>
      `;
      byTestId(`btn-unlink-commit-${cm.id}`, row).addEventListener("click", async () => {
        try {
          await apiFetch(`/api/issues/${issue.number}/commits/${cm.id}`, { method: "DELETE" });
          await openIssueDetail(issue.number, { preserveTransient: true });
        } catch (err) {
          showGlobalError(err.message);
        }
      });
      host.appendChild(row);
    }
  }

  async function loadGitHookStatus() {
    const badge = byTestId("git-hook-status");
    const btn = byTestId("btn-git-hook-toggle");
    if (!badge || !btn) return;
    try {
      const info = await apiFetch("/api/git-hook");
      state.gitHookAvailable = true;
      state.gitHookInstalled = Boolean(info.installed);
      badge.textContent = state.gitHookInstalled ? "Git hook: installed" : "Git hook: not installed";
      btn.textContent = state.gitHookInstalled ? "Remove Git Hook" : "Install Git Hook";
      btn.disabled = false;
    } catch (_) {
      state.gitHookAvailable = false;
      state.gitHookInstalled = false;
      badge.textContent = "Git hook: unavailable";
      btn.textContent = "Install Git Hook";
      btn.disabled = true;
    }
  }

  async function loadDependencyGraph(issueNumber) {
    const svg = byTestId("dependency-graph-svg");
    const emptyEl = byTestId("dependency-graph-empty");
    if (!svg || !emptyEl) return;
    svg.innerHTML = "";
    try {
      const graph = await apiFetch(`/api/issues/${encodeURIComponent(issueNumber)}/graph`);
      const nodes = graph.nodes || [];
      const edges = graph.edges || [];
      if (edges.length === 0) {
        svg.classList.add("hidden");
        emptyEl.classList.remove("hidden");
        return;
      }
      svg.classList.remove("hidden");
      emptyEl.classList.add("hidden");

      const layers = {};
      for (const n of nodes) {
        const l = Number(n.layer || 0);
        if (!layers[l]) layers[l] = [];
        layers[l].push(n);
      }
      const sortedLayerKeys = Object.keys(layers).map(Number).sort((a, b) => a - b);
      const colW = 175;
      const rowH = 68;
      const maxRows = Math.max(1, ...sortedLayerKeys.map((k) => layers[k].length));
      const width = Math.max(520, sortedLayerKeys.length * colW + 40);
      const height = Math.max(120, maxRows * rowH + 40);
      svg.setAttribute("width", String(width));
      svg.setAttribute("height", String(height));
      svg.setAttribute("viewBox", `0 0 ${width} ${height}`);

      const pos = {};
      sortedLayerKeys.forEach((layerKey, colIdx) => {
        const colNodes = layers[layerKey];
        colNodes.forEach((n, rowIdx) => {
          pos[n.number] = {
            x: 24 + colIdx * colW,
            y: 20 + rowIdx * rowH,
            w: 136,
            h: 44,
          };
        });
      });

      const ns = "http://www.w3.org/2000/svg";
      for (const e of edges) {
        const p1 = pos[e.from];
        const p2 = pos[e.to];
        if (!p1 || !p2) continue;
        const line = document.createElementNS(ns, "line");
        line.setAttribute("data-testid", `graph-edge-${e.from}-${e.to}`);
        line.setAttribute("x1", String(p1.x + p1.w));
        line.setAttribute("y1", String(p1.y + p1.h / 2));
        line.setAttribute("x2", String(p2.x));
        line.setAttribute("y2", String(p2.y + p2.h / 2));
        line.setAttribute("stroke", "#64748b");
        line.setAttribute("stroke-width", "2");
        svg.appendChild(line);
      }

      for (const n of nodes) {
        const p = pos[n.number];
        const g = document.createElementNS(ns, "g");
        g.setAttribute("data-testid", `graph-node-${n.number}`);
        g.style.cursor = "pointer";
        const rect = document.createElementNS(ns, "rect");
        rect.setAttribute("x", String(p.x));
        rect.setAttribute("y", String(p.y));
        rect.setAttribute("width", String(p.w));
        rect.setAttribute("height", String(p.h));
        rect.setAttribute("rx", "6");
        rect.setAttribute("fill", n.is_root ? "#2563eb" : "#1e293b");
        rect.setAttribute("stroke", n.is_ready ? "#22c55e" : "#475569");
        rect.setAttribute("stroke-width", "2");
        const txt = document.createElementNS(ns, "text");
        txt.setAttribute("x", String(p.x + 8));
        txt.setAttribute("y", String(p.y + 18));
        txt.setAttribute("fill", "#f8fafc");
        txt.setAttribute("font-size", "12");
        txt.setAttribute("font-weight", "bold");
        txt.textContent = `${n.display_id} (${n.status})`;
        const sub = document.createElementNS(ns, "text");
        sub.setAttribute("x", String(p.x + 8));
        sub.setAttribute("y", String(p.y + 34));
        sub.setAttribute("fill", "#cbd5e1");
        sub.setAttribute("font-size", "10");
        sub.textContent = String(n.summary || "").slice(0, 18);
        g.appendChild(rect);
        g.appendChild(txt);
        g.appendChild(sub);
        g.addEventListener("click", () => openIssueDetail(n.number));
        svg.appendChild(g);
      }
    } catch (_) {
      svg.classList.add("hidden");
      emptyEl.classList.remove("hidden");
    }
  }

  // ------------------------------------------------------------------
  // Saved Views, Board, Stats, Command Palette, Theme & Live SSE
  // ------------------------------------------------------------------
  async function loadSavedViews() {
    try {
      const data = await apiFetch("/api/views");
      state.savedViews = data.views || [];
      const sel = byTestId("saved-view-select");
      const chips = byTestId("saved-view-chips");
      if (sel) {
        sel.innerHTML = '<option value="">-- Select Saved View --</option>';
        for (const v of state.savedViews) {
          const opt = document.createElement("option");
          opt.value = v.name;
          opt.textContent = `${v.name} (${v.view_mode})`;
          sel.appendChild(opt);
        }
      }
      if (chips) {
        chips.innerHTML = "";
        for (const v of state.savedViews) {
          const wrap = document.createElement("span");
          wrap.className = "view-chip";
          wrap.setAttribute("data-testid", `saved-view-chip-${v.name}`);
          wrap.innerHTML = `<span>${esc(v.name)}</span><button type="button" class="chip-remove" data-testid="btn-edit-saved-view-${esc(v.name)}" title="Edit saved view">&#9998;</button><button type="button" class="chip-remove" data-testid="btn-delete-saved-view-${esc(v.name)}" title="Delete saved view">&times;</button>`;
          wrap.addEventListener("click", (e) => {
            if (e.target && e.target.closest("button")) return;
            applySavedView(v.name);
          });
          byTestId(`btn-edit-saved-view-${v.name}`, wrap).addEventListener("click", (e) => {
            e.stopPropagation();
            clearModalError("save-view-error");
            state.editingViewRef = v.name;
            byTestId("save-view-modal-title").textContent = `Edit Saved View: ${v.name}`;
            byTestId("btn-save-view-submit").textContent = "Update View";
            byTestId("save-view-name-input").value = v.name || "";
            byTestId("save-view-desc-input").value = v.description || "";
            byTestId("save-view-mode-select").value = v.view_mode || "table";
            byTestId("save-view-update-filters").checked = false;
            byTestId("save-view-update-filters-wrap").classList.remove("hidden");
            byTestId("save-view-modal").classList.remove("hidden");
          });
          byTestId(`btn-delete-saved-view-${v.name}`, wrap).addEventListener("click", async (e) => {
            e.stopPropagation();
            try {
              await apiFetch(`/api/views/${encodeURIComponent(v.name)}`, { method: "DELETE" });
              await loadSavedViews();
            } catch (err) {
              showGlobalError(err.message);
            }
          });
          chips.appendChild(wrap);
        }
      }
    } catch (_) {}
  }

  async function applySavedView(viewRef) {
    if (!viewRef) return;
    try {
      const v = await apiFetch(`/api/views/${encodeURIComponent(viewRef)}`);
      const f = v.filters || {};
      byTestId("search-input").value = f.search || "";
      byTestId("filter-status").value = Array.isArray(f.status) ? (f.status[0] || "") : (f.status || "");
      byTestId("filter-priority").value = Array.isArray(f.priority) ? (f.priority[0] || "") : (f.priority || "");
      byTestId("filter-type").value = Array.isArray(f.issue_type) ? (f.issue_type[0] || "") : (f.issue_type || "");
      byTestId("filter-label").value = Array.isArray(f.labels) ? f.labels.join(", ") : (f.labels || "");
      byTestId("filter-assignee").value = f.assignee || "";
      byTestId("filter-reporter").value = f.reporter || "";
      byTestId("filter-milestone").value = f.milestone || "";
      byTestId("filter-created-from").value = f.created_from || "";
      byTestId("filter-created-to").value = f.created_to || "";
      byTestId("filter-updated-from").value = f.updated_from || "";
      byTestId("filter-updated-to").value = f.updated_to || "";
      byTestId("filter-archived").value = f.archived_only ? "only" : (f.include_archived ? "include" : "exclude");
      if (byTestId("filter-parent")) byTestId("filter-parent").value = f.parent_number || "";
      if (byTestId("filter-ready-only")) byTestId("filter-ready-only").checked = Boolean(f.ready_only);
      byTestId("sort-by-select").value = v.sort_by || "number";
      byTestId("sort-order-select").value = v.sort_order || "asc";
      state.page = 1;
      state.selectedNumbers.clear();
      updateBulkBar();
      syncStateFromFilterInputs();
      if (v.view_mode === "board") {
        state.boardGroupBy = v.group_by || "none";
        const gbSel = byTestId("board-group-by-select");
        if (gbSel) gbSel.value = state.boardGroupBy;
        showBoardView();
      } else {
        showListView();
      }
    } catch (err) {
      showGlobalError(err.message);
    }
  }

  function renderBoardColumnSet(hostEl, colsObj, statuses) {
    const grid = document.createElement("div");
    grid.className = "board-columns";
    for (const st of statuses) {
      const items = (colsObj && colsObj[st]) || [];
      const col = document.createElement("div");
      col.className = "board-col";
      col.setAttribute("data-testid", `board-column-${st}`);
      col.innerHTML = `
        <div class="board-col-header">
          <span class="badge status-${esc(st)}">${esc(st)}</span>
          <span data-testid="board-column-count-${esc(st)}">${items.length}</span>
        </div>
      `;
      col.addEventListener("dragover", (e) => {
        e.preventDefault();
        col.classList.add("drag-over");
      });
      col.addEventListener("dragleave", () => {
        col.classList.remove("drag-over");
      });
      col.addEventListener("drop", async (e) => {
        e.preventDefault();
        col.classList.remove("drag-over");
        const numStr = e.dataTransfer ? e.dataTransfer.getData("text/plain") : "";
        if (!numStr) return;
        const headers = { "Content-Type": "application/json" };
        if (state.draggedBoardIssue && String(state.draggedBoardIssue.number) === String(numStr) && state.draggedBoardIssue.updated_at) {
          headers["If-Match"] = String(state.draggedBoardIssue.updated_at);
        }
        state.draggedBoardIssue = null;
        try {
          await apiFetch(`/api/issues/${encodeURIComponent(numStr)}`, {
            method: "PATCH",
            headers,
            body: JSON.stringify({ status: st }),
          });
          await loadBoard();
          refreshInboxBadge();
        } catch (err) {
          showGlobalError(err.message);
          await loadBoard({ preserveError: true });
        }
      });

      for (const item of items) {
        const card = document.createElement("div");
        card.className = "board-card";
        card.draggable = item.issue_type !== "repo";
        card.setAttribute("data-testid", `board-card-${item.number}`);
        card.addEventListener("dragstart", (e) => {
          state.draggedBoardIssue = { number: item.number, updated_at: item.updated_at };
          if (e.dataTransfer) e.dataTransfer.setData("text/plain", String(item.number));
        });
        card.addEventListener("dragend", () => {
          state.draggedBoardIssue = null;
        });
        const cl = item.checklist_progress || { done: 0, total: 0 };
        const clHtml = cl.total > 0
          ? `<span class="badge" data-testid="board-card-checklist-${item.number}">${cl.done}/${cl.total}</span>`
          : "";
        const claimHtml = item.is_ready
          ? `<button type="button" class="btn btn-sm" data-testid="board-card-claim-${item.number}">Claim</button>`
          : "";
        const BOARD_PRIORITIES = ["low", "medium", "high", "critical"];
        card.innerHTML = `
          <div style="display:flex; justify-content:space-between; align-items:center; gap:6px;">
            <a class="clickable-link" data-testid="board-card-open-${item.number}">${esc(item.display_id)}</a>
            <span class="badge priority-${esc(item.priority)}">${esc(item.priority)}</span>
          </div>
          <div style="font-size:13px; font-weight:600;">${esc(item.summary)}</div>
          <div style="display:flex; gap:4px; flex-wrap:wrap; align-items:center;">
            <span class="badge type-${esc(item.issue_type)}">${esc(item.issue_type)}</span>
            ${clHtml}
            ${claimHtml}
          </div>
          <div style="display:flex; gap:4px; align-items:center;">
            <select data-testid="board-card-status-select-${item.number}" aria-label="Status for #${item.number}" style="font-size:12px; flex:1;" ${item.issue_type === "repo" ? "disabled" : ""}>
              ${statuses.map((s) => `<option value="${s}" ${s === item.status ? "selected" : ""}>${s}</option>`).join("")}
            </select>
            <select data-testid="board-card-priority-select-${item.number}" aria-label="Priority for #${item.number}" style="font-size:12px; width:auto;">
              ${BOARD_PRIORITIES.map((p) => `<option value="${p}" ${p === item.priority ? "selected" : ""}>${p}</option>`).join("")}
            </select>
          </div>
        `;
        byTestId(`board-card-open-${item.number}`, card).addEventListener("click", () => openIssueDetail(item.number));
        const cBtn = byTestId(`board-card-claim-${item.number}`, card);
        if (cBtn) {
          cBtn.addEventListener("click", async () => {
            try {
              await apiFetch(`/api/issues/${item.number}/claim`, { method: "POST" });
              await loadBoard();
            } catch (err) {
              showGlobalError(err.message);
            }
          });
        }
        byTestId(`board-card-status-select-${item.number}`, card).addEventListener("change", async (e) => {
          try {
            await apiFetch(`/api/issues/${item.number}`, {
              method: "PATCH",
              headers: { "Content-Type": "application/json", "If-Match": String(item.updated_at || "") },
              body: JSON.stringify({ status: e.target.value }),
            });
            await loadBoard();
            refreshInboxBadge();
          } catch (err) {
            showGlobalError(err.message);
            await loadBoard({ preserveError: true });
          }
        });
        byTestId(`board-card-priority-select-${item.number}`, card).addEventListener("change", async (e) => {
          try {
            await apiFetch(`/api/issues/${item.number}`, {
              method: "PATCH",
              headers: { "Content-Type": "application/json", "If-Match": String(item.updated_at || "") },
              body: JSON.stringify({ priority: e.target.value }),
            });
            await loadBoard();
          } catch (err) {
            showGlobalError(err.message);
            await loadBoard({ preserveError: true });
          }
        });
        col.appendChild(card);
      }
      grid.appendChild(col);
    }
    hostEl.appendChild(grid);
  }

  async function loadBoard(opts = {}) {
    if (!opts.preserveError) clearGlobalError();
    const params = buildFilterQueryParams(false);
    if (state.boardGroupBy && state.boardGroupBy !== "none") {
      params.set("group_by", state.boardGroupBy);
    }
    try {
      const data = await apiFetch(`/api/board?${params.toString()}`);
      const container = qs("#board-container");
      container.innerHTML = "";
      const statuses = data.statuses || ["open", "in_progress", "in_review", "blocked", "on_hold", "resolved", "closed", "canceled"];
      if (data.group_by && Array.isArray(data.swimlanes) && data.swimlanes.length > 0) {
        for (const lane of data.swimlanes) {
          const laneDiv = document.createElement("div");
          laneDiv.className = "board-swimlane";
          laneDiv.setAttribute("data-testid", `board-swimlane-${lane.key}`);
          laneDiv.innerHTML = `<h3 style="margin:0 0 8px;">${esc(data.group_by)}: ${esc(lane.label)} (${lane.total})</h3>`;
          renderBoardColumnSet(laneDiv, lane.columns, statuses);
          container.appendChild(laneDiv);
        }
      } else {
        renderBoardColumnSet(container, data.columns, statuses);
      }
    } catch (err) {
      showGlobalError(err.message);
    }
  }

  function renderBars(containerTestId, countsObj, total) {
    const host = byTestId(containerTestId);
    if (!host) return;
    host.innerHTML = "";
    const denom = Math.max(1, total || 0);
    for (const [key, val] of Object.entries(countsObj || {})) {
      const pct = Math.round((Number(val) / denom) * 100);
      const row = document.createElement("div");
      row.className = "bar-row";
      row.innerHTML = `
        <span>${esc(key)}</span>
        <div class="bar-track"><div class="bar-fill" style="width:${pct}%;"></div></div>
        <span class="mono">${esc(val)}</span>
      `;
      host.appendChild(row);
    }
  }

  async function loadStats() {
    clearGlobalError();
    const msInput = byTestId("stats-milestone-filter");
    const ms = msInput ? msInput.value.trim() : "";
    const qsStr = ms ? `?milestone=${encodeURIComponent(ms)}` : "";
    try {
      const s = await apiFetch(`/api/stats${qsStr}`);
      byTestId("stats-total-issues").textContent = String(s.total_issues ?? 0);
      byTestId("stats-ready-count").textContent = String(s.ready_count ?? 0);
      byTestId("stats-blocked-count").textContent = String(s.blocked_count ?? 0);
      byTestId("stats-avg-lead-time").textContent = s.avg_lead_time_hours !== null && s.avg_lead_time_hours !== undefined ? String(s.avg_lead_time_hours) : "-";
      byTestId("stats-avg-cycle-time").textContent = s.avg_cycle_time_hours !== null && s.avg_cycle_time_hours !== undefined ? String(s.avg_cycle_time_hours) : "-";
      const cl = s.checklist_summary || { completed: 0, total: 0, completion_pct: 0 };
      byTestId("stats-checklist-progress").textContent = `${cl.completed}/${cl.total}`;

      renderBars("stats-status-bars", s.status_counts, s.total_issues);
      renderBars("stats-priority-bars", s.priority_counts, s.total_issues);
      renderBars("stats-type-bars", s.type_counts, s.total_issues);

      const tisHost = byTestId("stats-time-in-status");
      if (tisHost) {
        tisHost.innerHTML = "";
        const tis = s.time_in_status || { by_status: {}, bottleneck_status: null };
        const entries = Object.entries(tis.by_status || {});
        if (entries.length === 0) {
          tisHost.innerHTML = `<div style="color:var(--muted); font-size:12px;">Not enough status transitions recorded yet.</div>`;
        } else {
          if (tis.bottleneck_status) {
            const bBanner = document.createElement("div");
            bBanner.style.marginBottom = "8px";
            bBanner.innerHTML = `<strong>Primary Bottleneck:</strong> <span class="badge status-${esc(tis.bottleneck_status)}">${esc(tis.bottleneck_status)}</span>`;
            tisHost.appendChild(bBanner);
          }
          for (const [stKey, metrics] of entries) {
            const row = document.createElement("div");
            row.className = "rel-row";
            row.setAttribute("data-testid", `stats-tis-row-${stKey}`);
            row.innerHTML = `
              <span><span class="badge status-${esc(stKey)}">${esc(stKey)}</span>${stKey === tis.bottleneck_status ? ' <span class="badge priority-high">bottleneck</span>' : ""}</span>
              <span class="mono">avg=${esc(metrics.avg_hours)}h | p90=${esc(metrics.p90_hours)}h | max=${esc(metrics.max_hours)}h (n=${esc(metrics.samples)})</span>
            `;
            tisHost.appendChild(row);
          }
        }
      }

      const cpHost = byTestId("stats-critical-path");
      if (cpHost) {
        cpHost.innerHTML = "";
        const wcp = s.workspace_critical_path || { length: 0, nodes: [] };
        if (wcp.length > 0) {
          const wrap = document.createElement("div");
          wrap.className = "rel-row";
          wrap.style.flexDirection = "column";
          wrap.style.alignItems = "flex-start";
          wrap.setAttribute("data-testid", "stats-workspace-critical-path");
          const chainHtml = (wcp.nodes || [])
            .map((n) => `<span class="cp-node"><strong class="mono">#${esc(n.number)}</strong> ${esc(n.summary)} <span class="badge status-${esc(n.status)}">${esc(n.status)}</span></span>`)
            .join(" <span>&rarr;</span> ");
          wrap.innerHTML = `<div><strong>Workspace Critical Path (${esc(wcp.length)} open issue${wcp.length === 1 ? "" : "s"}):</strong></div><div class="cp-chain">${chainHtml}</div>`;
          cpHost.appendChild(wrap);
        } else {
          cpHost.innerHTML = `<div style="color:var(--muted); font-size:12px;">No open blocking dependency chains.</div>`;
        }
      }

      const msHost = byTestId("stats-milestones-list");
      msHost.innerHTML = "";
      for (const m of s.milestones || []) {
        const row = document.createElement("div");
        row.className = "rel-row";
        row.setAttribute("data-testid", `stats-milestone-row-${m.milestone}`);
        const mcp = m.critical_path || { length: 0, nodes: [] };
        const mcpText = mcp.length > 0
          ? ` \u2022 critical path (${mcp.length}): ${(mcp.nodes || []).map((n) => `#${n.number}`).join(" -> ")}`
          : "";
        row.innerHTML = `
          <span><strong>${esc(m.milestone)}</strong> (${m.completed_issues}/${m.total} done &bull; ${m.completion_pct}% &bull; ready: ${m.ready}${esc(mcpText)})</span>
          <span class="mono">checklists ${m.checklist_done}/${m.checklist_total}</span>
        `;
        msHost.appendChild(row);
      }

      const actHost = byTestId("stats-actor-throughput");
      actHost.innerHTML = "";
      const tp = s.actor_throughput || { human_events: 0, agent_events: 0, by_actor: [] };
      const sumDiv = document.createElement("div");
      sumDiv.style.marginBottom = "8px";
      sumDiv.innerHTML = `<strong>Human events:</strong> ${esc(tp.human_events)} &bull; <strong>Agent events:</strong> ${esc(tp.agent_events)}`;
      actHost.appendChild(sumDiv);
      for (const a of tp.by_actor || []) {
        const row = document.createElement("div");
        row.className = "rel-row";
        row.setAttribute("data-testid", `stats-actor-row-${a.actor}`);
        row.innerHTML = `
          <span><strong>${esc(a.actor)}</strong> <span class="badge">${esc(a.kind)}</span></span>
          <span class="mono">events=${a.events} created=${a.created} claimed=${a.claimed} closed=${a.closed}</span>
        `;
        actHost.appendChild(row);
      }
    } catch (err) {
      showGlobalError(err.message);
    }
  }

  function buildPaletteCommands() {
    const cmds = [
      { label: "Go to Issues List", action: () => showListView() },
      { label: "Go to Inbox (Needs My Attention)", action: () => showInboxView() },
      { label: "Go to Unified Search", action: () => showSearchView() },
      { label: "Go to Kanban Board", action: () => showBoardView() },
      { label: "Go to All Comments", action: () => showCommentsView() },
      { label: "Go to Resume & [SYNC-POINT] Handoffs", action: () => showResumeView() },
      { label: "Go to Workspace Stats", action: () => showStatsView() },
      { label: "Go to Workspace Ops", action: () => showOpsView() },
      { label: "Create New Issue", action: () => byTestId("btn-new-issue").click() },
      { label: "Create New Todo", action: () => byTestId("btn-new-todo").click() },
      { label: "Claim Next Ready Issue", action: () => byTestId("btn-claim-next").click() },
      { label: "Toggle Dark/Light Theme", action: () => byTestId("btn-theme-toggle").click() },
      { label: "Open Features & MCP Help", action: () => byTestId("nav-features").click() },
    ];
    for (const v of state.savedViews || []) {
      cmds.push({ label: `Run Saved View: ${v.name}`, action: () => applySavedView(v.name) });
    }
    for (const it of state.currentItems || []) {
      cmds.push({ label: `Open ${it.display_id}: ${it.summary}`, action: () => openIssueDetail(it.number) });
    }
    return cmds;
  }

  function renderPaletteResults(query) {
    const host = byTestId("command-palette-results");
    if (!host) return;
    const rawQ = String(query || "").trim();
    const q = rawQ.toLowerCase();
    const all = buildPaletteCommands();
    const matched = q ? all.filter((c) => c.label.toLowerCase().includes(q)) : all;
    if (rawQ.length >= 2) {
      matched.push({
        label: `Search Workspace for "${rawQ}"`,
        testId: "command-palette-open-full-search",
        action: () => showSearchView({ query: rawQ, recordHistory: true }),
      });
    }
    if (q.startsWith("#") || /^\d+$/.test(q)) {
      const n = q.replace(/^#/, "");
      if (/^\d+$/.test(n)) {
        matched.unshift({ label: `Jump to Issue #${n}`, action: () => openIssueDetail(n) });
      }
    }
    host.innerHTML = "";
    matched.slice(0, 12).forEach((cmd, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "palette-item";
      btn.setAttribute("data-testid", cmd.testId || `command-palette-item-${idx}`);
      btn.textContent = cmd.label;
      btn.addEventListener("click", () => {
        byTestId("command-palette-modal").classList.add("hidden");
        cmd.action();
      });
      host.appendChild(btn);
    });

    if (state.paletteSearchTimer) clearTimeout(state.paletteSearchTimer);
    if (rawQ.length >= 2) {
      const mySeq = ++state.paletteSearchSeq;
      state.paletteSearchTimer = setTimeout(async () => {
        try {
          const data = await apiFetch(
            `/api/search?q=${encodeURIComponent(rawQ)}&per_page=6&facets=false&record_history=false`
          );
          if (mySeq !== state.paletteSearchSeq) return;
          const liveItems = (data && data.items) || [];
          if (!liveItems.length) return;
          const sep = document.createElement("div");
          sep.style.cssText = "font-size:11px; color:var(--muted); padding:4px 2px 2px; border-top:1px solid var(--border); margin-top:4px;";
          sep.textContent = `Live Workspace Matches (${data.total})`;
          host.appendChild(sep);
          liveItems.forEach((iss, hIdx) => {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "palette-item";
            btn.style.textAlign = "left";
            btn.setAttribute("data-testid", `command-palette-search-hit-${hIdx}`);
            const topM = (iss.matches && iss.matches[0]) || null;
            const snipHtml = topM ? `<span class="palette-snippet">${esc(topM.field)}: ${renderHighlightedSnippet(topM.snippet, topM.highlights)}</span>` : "";
            btn.innerHTML = `<strong>${esc(iss.display_id)}</strong> ${esc(iss.summary)} <span class="badge status-${esc(iss.status)}" style="font-size:10px;">${esc(iss.status)}</span>${snipHtml}`;
            btn.addEventListener("click", () => {
              byTestId("command-palette-modal").classList.add("hidden");
              openIssueDetail(iss.number);
            });
            host.appendChild(btn);
          });
        } catch (_) {}
      }, 140);
    }
  }

  function openCommandPalette() {
    const modal = byTestId("command-palette-modal");
    const inp = byTestId("command-palette-input");
    if (!modal || !inp) return;
    inp.value = "";
    renderPaletteResults("");
    modal.classList.remove("hidden");
    inp.focus();
  }

  function applyTheme(themeName) {
    const eff = themeName === "dark" ? "dark" : "light";
    document.documentElement.dataset.theme = eff;
    try {
      localStorage.setItem("itrack-theme", eff);
    } catch (_) {}
  }

  function initTheme() {
    let saved = "light";
    try {
      saved = localStorage.getItem("itrack-theme") || "light";
    } catch (_) {}
    applyTheme(saved);
  }

  function routeFromHash() {
    const h = window.location.hash || "";
    const issueMatch = h.match(/^#\/issues\/(\d+)(?:#comment-(\d+))?$/);
    if (issueMatch) {
      openIssueDetail(issueMatch[1], {
        skipHash: true,
        highlightCommentId: issueMatch[2] ? Number(issueMatch[2]) : null,
      });
      return true;
    }
    if (h === "#/inbox") {
      showInboxView({ skipHash: true });
      return true;
    }
    if (h === "#/board") {
      showBoardView({ skipHash: true });
      return true;
    }
    if (h === "#/comments") {
      showCommentsView({ skipHash: true });
      return true;
    }
    if (h === "#/resume") {
      showResumeView({ skipHash: true });
      return true;
    }
    if (h === "#/stats") {
      showStatsView({ skipHash: true });
      return true;
    }
    if (h === "#/ops") {
      showOpsView({ skipHash: true });
      return true;
    }
    if (h === "#/search" || h.startsWith("#/search?")) {
      const qParam = h.includes("?") ? new URLSearchParams(h.split("?")[1]).get("q") : null;
      showSearchView({ skipHash: true, query: qParam !== null ? qParam : undefined });
      return true;
    }
    return false;
  }

  function renderReviewSection(issue) {
    const badge = byTestId("review-gate-badge");
    const list = byTestId("review-history-list");
    const rstate = issue.review_state || "none";
    if (badge) {
      badge.textContent = rstate;
      badge.className = `badge ${rstate === "approved" ? "status-resolved" : (rstate === "changes_requested" ? "status-blocked" : (rstate === "pending" ? "status-in_review" : ""))}`;
    }
    if (!list) return;
    const revs = Array.isArray(issue.reviews) ? issue.reviews : [];
    if (!revs.length) {
      list.innerHTML = `<span style="color:var(--muted);">No review events recorded yet.</span>`;
      return;
    }
    list.innerHTML = revs.map((r) => `
      <div style="padding:4px 0; border-top:1px solid var(--border);" data-testid="review-item-${r.id}">
        <strong>${esc(r.action)}</strong> by <strong>${esc(r.actor)}</strong>
        <span class="mono" style="color:var(--muted);">${esc(fmtTsSec(r.created_at))}</span>
        ${r.note ? `&mdash; ${esc(r.note)}` : ""}
      </div>
    `).join("");
  }

  function renderVerificationsSection(issue) {
    const list = byTestId("verifications-list");
    if (!list) return;
    const recs = Array.isArray(issue.verifications) ? issue.verifications : [];
    if (!recs.length) {
      list.innerHTML = `<div style="color:var(--muted); font-size:12px;">No verification runs recorded yet.</div>`;
      return;
    }
    list.innerHTML = recs.map((v) => `
      <div class="rel-row" data-testid="verification-item-${v.id}">
        <span>
          <span class="badge ${v.exit_code === 0 ? "status-resolved" : "status-blocked"}">${esc(v.status)} (exit=${esc(v.exit_code)})</span>
          <code class="mono" style="margin-left:6px;">${esc(v.command)}</code>
          ${v.excerpt ? `<span style="font-size:12px; color:var(--muted); margin-left:6px;">${esc(String(v.excerpt).slice(0, 120))}</span>` : ""}
        </span>
        <span class="mono" style="font-size:11px; color:var(--muted);">${esc(v.actor)} &bull; ${esc(fmtTsSec(v.created_at))}</span>
      </div>
    `).join("");
  }

  async function openCompactContextModal(issueNumber) {
    state.compactModalSource = "issue";
    const modal = byTestId("compact-context-modal");
    const maxInp = byTestId("compact-context-max-tokens");
    const maxTokens = Math.max(100, Math.min(32000, Number(maxInp && maxInp.value) || 1500));
    try {
      const data = await apiFetch(`/api/issues/${issueNumber}/context?compact=true&max_tokens=${maxTokens}`);
      byTestId("compact-context-title").textContent = `Compact LLM Context — #${issueNumber}`;
      byTestId("compact-context-stats").textContent = `Estimated tokens: ${data.estimated_tokens} / ${data.max_tokens} | Truncated: ${data.truncated ? "yes" : "no"}`;
      byTestId("compact-context-body").textContent = data.markdown || "";
      if (modal) modal.classList.remove("hidden");
    } catch (err) {
      showGlobalError(err.message);
    }
  }

  async function openCompactSearchModal() {
    state.compactModalSource = "search";
    const modal = byTestId("compact-context-modal");
    const maxInp = byTestId("compact-context-max-tokens");
    const maxTokens = Math.max(100, Math.min(32000, Number(maxInp && maxInp.value) || 1500));
    try {
      const params = buildUnifiedSearchParams({ compact: true, maxTokens, recordHistory: false });
      const data = await apiFetch(`/api/search?${params.toString()}`);
      if (modal) {
        byTestId("compact-context-title").textContent = `Compact Search Pack — ${data.query || "(all)"}`;
        byTestId("compact-context-stats").textContent = `Estimated tokens: ${data.estimated_tokens} / ${data.max_tokens} | Results: ${data.total} | Truncated: ${data.truncated ? "yes" : "no"}`;
        byTestId("compact-context-body").textContent = data.compact_text || "";
        modal.classList.remove("hidden");
      }
    } catch (err) {
      showGlobalError(err.message);
    }
  }

  function renderOpsDoctor(doc) {
    const badge = byTestId("ops-doctor-badge");
    const host = byTestId("ops-doctor-checks");
    if (badge) {
      const h = String(doc.health || "unknown");
      badge.textContent = h.toUpperCase();
      badge.className = `badge ${h === "healthy" ? "status-resolved" : (h === "warning" ? "status-on_hold" : "status-blocked")}`;
    }
    if (host) {
      const chks = doc.checks || [];
      host.innerHTML = chks.map((c) => `
        <div style="padding:3px 0; border-bottom:1px solid var(--border);">
          <strong class="mono">[${esc(String(c.status || "").toUpperCase())}]</strong>
          <strong>${esc(c.name)}</strong>: ${esc(c.message)}
        </div>
      `).join("") + ((doc.fixes_applied && doc.fixes_applied.length)
        ? `<div style="margin-top:6px; color:var(--accent);"><strong>Fixes applied:</strong> ${esc(doc.fixes_applied.join("; "))}</div>`
        : "");
    }
  }

  function renderOpsTemplates(tpls) {
    const cnt = byTestId("ops-templates-count");
    const host = byTestId("ops-templates-list");
    if (cnt) cnt.textContent = String((tpls || []).length);
    if (!host) return;
    if (!tpls || !tpls.length) {
      host.innerHTML = `<div style="color:var(--muted);">No workspace templates yet. Click Seed 4 Built-Ins or create one below.</div>`;
      return;
    }
    host.innerHTML = "";
    for (const t of tpls) {
      const row = document.createElement("div");
      row.className = "rel-row";
      row.setAttribute("data-testid", `ops-template-item-${t.name}`);
      row.innerHTML = `
        <span><strong class="mono">${esc(t.name)}</strong> <span class="badge">${esc(t.issue_type)}</span> <span style="color:var(--muted);">${esc(t.description || "")}</span></span>
        <button type="button" class="btn btn-sm btn-danger" data-testid="btn-ops-template-del-${esc(t.name)}">Del</button>
      `;
      byTestId(`btn-ops-template-del-${t.name}`, row).addEventListener("click", async () => {
        try {
          await apiFetch(`/api/templates/${encodeURIComponent(t.name)}`, { method: "DELETE" });
          await loadOpsView();
        } catch (err) { showGlobalError(err.message); }
      });
      host.appendChild(row);
    }
  }

  async function loadOpsView() {
    clearGlobalError();
    try {
      const [repoRes, docRes, ledRes, mdRes, gcRes, tplRes, remRes, metaRes, secRes, bakRes, hkRes, ghRes] = await Promise.all([
        apiFetch("/api/repo"),
        apiFetch("/api/doctor"),
        apiFetch("/api/ledger/status"),
        apiFetch("/api/merge-driver/status"),
        apiFetch("/api/gc/report"),
        apiFetch("/api/templates"),
        apiFetch("/api/remote/status"),
        apiFetch("/api/meta"),
        apiFetch("/api/secrets/scan"),
        apiFetch("/api/backups"),
        apiFetch("/api/hooks"),
        apiFetch("/api/git-hook").catch(() => null),
      ]);
      const repoEl = byTestId("ops-repo-status");
      if (repoEl) {
        if (repoRes && repoRes.issue) {
          repoEl.innerHTML = `Active singleton: <strong class="mono">${esc(repoRes.issue.display_id)}</strong> &mdash; ${esc(repoRes.issue.summary)} (${esc((repoRes.issue.comments || []).length)} comments)`;
        } else {
          repoEl.textContent = "No singleton 'repo' Captain's Log created yet. Click below to initialize it.";
        }
      }
      renderOpsDoctor(docRes || {});
      const ledBadge = byTestId("ops-ledger-badge");
      const ledEl = byTestId("ops-ledger-status");
      if (ledBadge) {
        const st = ledRes && ledRes.in_sync ? "in-sync" : (ledRes && ledRes.exists ? "stale" : "missing");
        ledBadge.textContent = st;
        ledBadge.className = `badge ${st === "in-sync" ? "status-resolved" : "status-on_hold"}`;
      }
      if (ledEl) {
        const ghSummary = ghRes
          ? ` | Git hooks: post-commit=${ghRes.installed ? "ON" : "off"}, pre-commit=${ghRes.pre_commit_installed ? "ON" : "off"}`
          : "";
        ledEl.textContent = `Ledger records: ${(ledRes && ledRes.actual_records) || 0}/${(ledRes && ledRes.expected_records) || 0} | Git merge driver: ${(mdRes && mdRes.installed) ? "INSTALLED" : "not installed"}${ghSummary}`;
      }
      const gcBadge = byTestId("ops-gc-badge");
      const gcEl = byTestId("ops-gc-status");
      if (gcBadge) gcBadge.textContent = `${(gcRes && gcRes.total_mb) || 0} MB`;
      if (gcEl) {
        gcEl.textContent = `DB + Assets: ${(gcRes && gcRes.total_mb) || 0} MB | Duplicate assets: ${(gcRes && gcRes.duplicate_asset_count) || 0} | Orphan files: ${((gcRes && gcRes.orphan_disk_files) || []).length}`;
      }
      renderOpsTemplates((tplRes && tplRes.templates) || []);
      const remCnt = byTestId("ops-remote-count");
      const remList = byTestId("ops-remote-list");
      const remIssues = (remRes && remRes.issues) || [];
      if (remCnt) remCnt.textContent = `${remIssues.length} linked`;
      if (remList) {
        remList.innerHTML = remIssues.length
          ? remIssues.map((it) => `<div><strong class="mono">${esc(it.display_id)}</strong> &harr; ${esc(it.remote_link.provider)}:${esc(it.remote_link.repo)}#${esc(it.remote_link.number)}</div>`).join("")
          : `<div style="color:var(--muted);">No remote GitHub/GitLab links yet.</div>`;
      }
      const upgVer = byTestId("ops-upgrade-version");
      if (upgVer && metaRes && metaRes.version) upgVer.textContent = `v${metaRes.version}`;

      // Secrets Guard card
      const secBadge = byTestId("ops-secrets-badge");
      const secList = byTestId("ops-secrets-list");
      const secFindings = (secRes && secRes.findings) || [];
      if (secBadge) {
        secBadge.textContent = secRes && secRes.clean ? "CLEAN" : `${secFindings.length} finding(s)`;
        secBadge.className = `badge ${secRes && secRes.clean ? "status-resolved" : "priority-critical"}`;
      }
      if (secList) {
        if (secFindings.length === 0) {
          secList.innerHTML = `<div style="color:var(--muted);">No leaked secrets detected across issues, comments, or verifications.</div>`;
        } else {
          secList.innerHTML = secFindings.map((f) => `<div><strong>#${esc(f.issue_number)}</strong> [${esc(f.source)}] ${esc(f.label)}: <code class="mono">${esc(f.preview)}</code></div>`).join("");
        }
      }

      // Rolling Backups card
      const bakCnt = byTestId("ops-backups-count");
      const bakList = byTestId("ops-backups-list");
      const backups = (bakRes && bakRes.backups) || [];
      if (bakCnt) bakCnt.textContent = `${backups.length}`;
      if (bakList) {
        bakList.innerHTML = "";
        if (backups.length === 0) {
          bakList.innerHTML = `<div style="color:var(--muted);">No local backups yet. Backups are created automatically before destructive operations or via Create Backup Now.</div>`;
        } else {
          for (const b of backups.slice(0, 10)) {
            const row = document.createElement("div");
            row.style.display = "flex";
            row.style.justifyContent = "space-between";
            row.style.alignItems = "center";
            row.style.gap = "6px";
            row.style.marginBottom = "4px";
            row.innerHTML = `
              <span class="mono" style="font-size:11px; overflow:hidden; text-overflow:ellipsis;">${esc(b.backup_id)} (${esc(b.reason)})</span>
              <button type="button" class="btn btn-sm" data-testid="btn-ops-backup-restore-${esc(b.backup_id)}">Restore</button>
            `;
            byTestId(`btn-ops-backup-restore-${b.backup_id}`, row).addEventListener("click", async () => {
              try {
                await apiFetch(`/api/backups/${encodeURIComponent(b.backup_id)}/restore`, { method: "POST" });
                await loadOpsView();
              } catch (err) { showGlobalError(err.message); }
            });
            bakList.appendChild(row);
          }
        }
      }

      // Machine-Local Event Hooks card
      const hkCnt = byTestId("ops-hooks-count");
      const hkList = byTestId("ops-hooks-list");
      const hooks = (hkRes && hkRes.hooks) || [];
      if (hkCnt) hkCnt.textContent = `${hooks.length}`;
      if (hkList) {
        hkList.innerHTML = "";
        if (hooks.length === 0) {
          hkList.innerHTML = `<div style="color:var(--muted);">No machine-local hooks configured in gitignored <code class="mono">local-hooks.json</code>.</div>`;
        } else {
          for (const hk of hooks) {
            const row = document.createElement("div");
            row.style.display = "flex";
            row.style.justifyContent = "space-between";
            row.style.alignItems = "center";
            row.style.gap = "6px";
            row.style.marginBottom = "4px";
            row.setAttribute("data-testid", `ops-hook-row-${hk.id}`);
            row.innerHTML = `
              <span style="font-size:11px;"><strong>${esc(hk.name)}</strong> (${esc(hk.action)}) [${esc((hk.events || []).join(","))}]</span>
              <span style="display:flex; gap:4px;">
                <button type="button" class="btn btn-sm" data-testid="btn-ops-hook-test-${esc(hk.id)}">Test</button>
                <button type="button" class="btn btn-sm btn-danger" data-testid="btn-ops-hook-remove-${esc(hk.id)}">Del</button>
              </span>
            `;
            byTestId(`btn-ops-hook-test-${hk.id}`, row).addEventListener("click", async () => {
              try {
                await apiFetch(`/api/hooks/${encodeURIComponent(hk.id)}/test`, {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({ dry_run: true }),
                });
                await loadOpsView();
              } catch (err) { showGlobalError(err.message); }
            });
            byTestId(`btn-ops-hook-remove-${hk.id}`, row).addEventListener("click", async () => {
              try {
                await apiFetch(`/api/hooks/${encodeURIComponent(hk.id)}`, { method: "DELETE" });
                await loadOpsView();
              } catch (err) { showGlobalError(err.message); }
            });
            hkList.appendChild(row);
          }
        }
      }
    } catch (err) {
      showGlobalError(err.message);
    }
  }

  function closeLiveSync() {
    if (state.sseRefreshTimer) {
      clearTimeout(state.sseRefreshTimer);
      state.sseRefreshTimer = null;
    }
    if (state.eventSource) {
      try {
        state.eventSource.close();
      } catch (_) {}
      state.eventSource = null;
    }
  }

  function connectLiveSync() {
    const pill = byTestId("live-sync-status");
    if (!window.EventSource) {
      if (pill) {
        pill.setAttribute("data-state", "disconnected");
        pill.textContent = "Live: unsupported";
      }
      return;
    }
    closeLiveSync();
    if (pill) {
      pill.setAttribute("data-state", "connecting");
      pill.textContent = "Live: connecting";
    }
    const es = new EventSource("/api/events");
    state.eventSource = es;
    es.addEventListener("connected", () => {
      if (pill) {
        pill.setAttribute("data-state", "connected");
        pill.textContent = "Live: connected";
      }
    });
    es.onopen = () => {
      if (pill) {
        pill.setAttribute("data-state", "connected");
        pill.textContent = "Live: connected";
      }
    };
    es.onerror = () => {
      if (pill) {
        pill.setAttribute("data-state", "disconnected");
        pill.textContent = "Live: disconnected";
      }
    };
    const scheduleRefresh = () => {
      if (state.sseRefreshTimer) clearTimeout(state.sseRefreshTimer);
      state.sseRefreshTimer = setTimeout(() => {
        state.sseRefreshTimer = null;
        loadSavedViews();
        refreshInboxBadge();
        if (state.activeView === "list") {
          const recentSelf = (Date.now() - (state.lastSelfMutationAt || 0)) < 750;
          const inlineEditing = Boolean(recentSelf || state.inlineEditInFlight || qs('#issue-table-body input[data-testid^="inline-assignee-input-"]') || (document.activeElement && document.activeElement.classList && document.activeElement.classList.contains("inline-quick-select")));
          if (!inlineEditing) loadIssues({ preserveError: true });
        }
        else if (state.activeView === "inbox") loadInboxView();
        else if (state.activeView === "board") {
          const boardBusy = Boolean(
            state.draggedBoardIssue !== null
            || (document.activeElement && document.activeElement.tagName === "SELECT" && document.activeElement.closest && document.activeElement.closest("#board-container"))
          );
          if (!boardBusy) loadBoard({ preserveError: true });
        }
        else if (state.activeView === "comments") loadAllComments();
        else if (state.activeView === "resume") loadResumeView();
        else if (state.activeView === "stats") loadStats();
        else if (state.activeView === "detail" && state.currentIssue) {
          const editIssueOpen = !byTestId("edit-issue-form").classList.contains("hidden");
          const editChecklistOpen = Boolean(qs('[data-testid^="checklist-edit-input-"]:not(.hidden)'));
          if (state.editingCommentId === null && state.appendingCommentId === null && !editIssueOpen && !editChecklistOpen) {
            openIssueDetail(state.currentIssue.number, { preserveTransient: true, skipHash: true });
          }
        }
      }, 120);
    };
    [
      "issue_created", "issue_updated", "issue_closed", "issue_reopened",
      "issue_claimed", "issue_heartbeat", "issue_cloned", "issue_archived", "issue_restored", "issue_deleted",
      "comment_added", "comment_updated", "comment_deleted",
      "relationship_added", "relationship_removed",
      "checklist_added", "checklist_updated", "checklist_deleted",
      "commit_linked", "commit_unlinked", "git_synced",
      "view_created", "view_deleted",
      "attachment_added", "attachment_removed",
      "label_created", "label_renamed", "label_deleted",
      "bulk_updated", "bulk_deleted", "imported",
      "review_requested", "review_approved", "review_changes_requested",
      "verification_recorded", "stale_claims_reaped",
      "scopes_updated", "template_created", "template_deleted",
      "remote_synced", "ledger_synced", "gc_completed",
    ].forEach((evtType) => es.addEventListener(evtType, scheduleRefresh));
  }

  // ------------------------------------------------------------------
  // Labels Manager, Export/Import, Features
  // ------------------------------------------------------------------
  function normalizeSafeHexColor(rawColor) {
    const cleaned = String(rawColor || "").trim();
    if (/^#[0-9a-fA-F]{6}$/.test(cleaned)) return cleaned.toLowerCase();
    const m3 = cleaned.match(/^#([0-9a-fA-F])([0-9a-fA-F])([0-9a-fA-F])$/);
    if (m3) return `#${m3[1]}${m3[1]}${m3[2]}${m3[2]}${m3[3]}${m3[3]}`.toLowerCase();
    return "#3b82f6";
  }

  function syncLabelFilterOnMutation(oldName, newName) {
    if (!state.label) return;
    const tokens = state.label.split(",").map((s) => s.trim()).filter(Boolean);
    const updated = [];
    for (const tok of tokens) {
      if (tok === oldName) {
        if (newName) updated.push(newName);
      } else {
        updated.push(tok);
      }
    }
    state.label = updated.join(", ");
    byTestId("filter-label").value = state.label;
  }

  async function loadLabelsManager() {
    clearModalError("labels-error-banner");
    try {
      const data = await apiFetch("/api/labels");
      const list = qs("#labels-manager-list");
      list.innerHTML = "";
      for (const lbl of data.labels || []) {
        const safeHex = normalizeSafeHexColor(lbl.color);
        const row = document.createElement("div");
        row.className = "rel-row";
        row.setAttribute("data-testid", `label-item-${lbl.name}`);
        row.innerHTML = `
          <span style="display:flex; align-items:center; gap:8px;">
            <span class="label-chip" style="background:${safeHex}; color:#fff;">${esc(lbl.name)}</span>
            <span style="color:var(--muted); font-size:12px;">${lbl.issue_count} issues</span>
          </span>
          <span style="display:flex; gap:6px; align-items:center;">
            <input type="color" data-testid="label-color-input-${esc(lbl.name)}" value="${safeHex}" />
            <input type="text" data-testid="label-rename-input-${esc(lbl.name)}" value="${esc(lbl.name)}" style="width:130px;" />
            <button type="button" class="btn btn-sm" data-testid="btn-label-rename-${esc(lbl.name)}">Rename</button>
            <button type="button" class="btn btn-danger btn-sm" data-testid="btn-label-delete-${esc(lbl.name)}">Delete</button>
          </span>
        `;
        byTestId(`btn-label-rename-${lbl.name}`, row).addEventListener("click", async () => {
          clearModalError("labels-error-banner");
          const newName = byTestId(`label-rename-input-${lbl.name}`, row).value.trim();
          const newColor = byTestId(`label-color-input-${lbl.name}`, row).value;
          try {
            await apiFetch(`/api/labels/${encodeURIComponent(lbl.name)}`, {
              method: "PATCH",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ new_name: newName, color: newColor }),
            });
            syncLabelFilterOnMutation(lbl.name, newName);
            await loadLabelsManager();
            if (!qs("#list-view").classList.contains("hidden")) loadIssues();
            if (state.currentIssue) openIssueDetail(state.currentIssue.number);
          } catch (err) {
            showModalError("labels-error-banner", err.message);
          }
        });
        byTestId(`btn-label-delete-${lbl.name}`, row).addEventListener("click", async () => {
          clearModalError("labels-error-banner");
          try {
            await apiFetch(`/api/labels/${encodeURIComponent(lbl.name)}`, { method: "DELETE" });
            syncLabelFilterOnMutation(lbl.name, null);
            await loadLabelsManager();
            if (!qs("#list-view").classList.contains("hidden")) loadIssues();
            if (state.currentIssue) openIssueDetail(state.currentIssue.number);
          } catch (err) {
            showModalError("labels-error-banner", err.message);
          }
        });
        list.appendChild(row);
      }
    } catch (err) {
      showModalError("labels-error-banner", err.message);
    }
  }

  function renderOnboardPanel(ob) {
    const modeBadge = byTestId("onboard-mode-badge");
    const summaryEl = byTestId("onboard-status-summary");
    const snipEl = byTestId("onboard-snippet-preview");
    const errEl = byTestId("onboard-error-banner");
    if (errEl) {
      errEl.textContent = "";
      errEl.classList.add("hidden");
    }
    if (!ob) return;
    if (modeBadge) modeBadge.textContent = `Mode: ${ob.mode}`;
    if (summaryEl) {
      const filesHtml = (ob.files || []).map((f) => {
        const st = f.up_to_date ? "up-to-date" : (f.has_fenced_block ? "outdated" : "not installed");
        return `<span class="badge">${esc(f.file)}: ${esc(st)}</span>`;
      }).join(" ");
      summaryEl.innerHTML = `
        <div><strong>Repo:</strong> <code class="mono">${esc(ob.repo_root)}</code> &bull; <strong>CLI:</strong> <code class="mono">${esc(ob.itrack_rel_path)}</code> &bull; <strong>Store:</strong> <code class="mono">${esc(ob.data_dir_rel_path)}/</code> (.gitignore: ${ob.data_dir_gitignore_present ? "present" : "missing"})</div>
        <div style="margin-top:6px; display:flex; gap:6px; flex-wrap:wrap;">${filesHtml}</div>
      `;
    }
    if (snipEl) snipEl.textContent = ob.snippet || "";
  }

  async function loadTuiSnapshotPreview() {
    const pre = byTestId("tui-snapshot-preview");
    const sel = byTestId("tui-preview-view-select");
    if (!pre) return;
    const view = (sel && sel.value) || "resume";
    try {
      const snap = await apiFetch(`/api/tui/snapshot?view=${encodeURIComponent(view)}&width=100&height=20`);
      pre.textContent = (snap && snap.text) || "";
    } catch (err) {
      pre.textContent = `Unable to render TUI preview: ${err.message || err}`;
    }
  }

  async function loadFeaturesView() {
    try {
      const [data, health, mcpData, onboardData, mcpCfg] = await Promise.all([
        apiFetch("/api/features"),
        apiFetch("/api/health").catch(() => null),
        apiFetch("/api/mcp/tools").catch(() => null),
        apiFetch("/api/onboard/status").catch(() => null),
        apiFetch("/api/mcp/config").catch(() => null),
      ]);
      const mcpCfgPre = byTestId("mcp-config-snippet");
      if (mcpCfgPre && mcpCfg && mcpCfg.mcp_json_text) {
        mcpCfgPre.textContent = mcpCfg.mcp_json_text;
      }
      renderOnboardPanel(onboardData);
      loadTuiSnapshotPreview();
      const wsInfo = byTestId("features-workspace-info");
      if (wsInfo) {
        if (health && health.data_dir) {
          const verifiedLabel = health.provenance_verified ? "Verified (itrack)" : "Unverified";
          wsInfo.innerHTML = `
            <div><strong>Workspace Dir:</strong> <code class="mono">${esc(health.data_dir)}</code></div>
            <div><strong>Workspace ID:</strong> <code class="mono">${esc(health.workspace_id || "unknown")}</code></div>
            <div><strong>Provenance:</strong> <span class="badge">${esc(verifiedLabel)}</span></div>
            <div><strong>CLI Discovery:</strong> <code class="mono">itrack.py --help</code> / <code class="mono">--options</code> / <code class="mono">--self-learn</code></div>
          `;
        } else {
          wsInfo.innerHTML = "";
        }
      }
      const list = byTestId("features-list");
      list.innerHTML = "";
      for (const f of data.features || []) {
        const card = document.createElement("div");
        card.className = "feature-card";
        card.setAttribute("data-testid", `feature-item-${f.slug}`);
        card.innerHTML = `
          <div><strong>${esc(f.title)}</strong></div>
          <div style="font-size:13px; margin:4px 0;">${esc(f.description)}</div>
          <div style="font-size:12px; color:var(--muted);">
            <strong>UI:</strong> ${esc(f.ui_location)}<br/>
            <strong>CLI:</strong> <code class="mono">${esc(f.cli_command)}</code>
          </div>
        `;
        list.appendChild(card);
      }
      const mcpHost = byTestId("mcp-tools-list");
      if (mcpHost) {
        mcpHost.innerHTML = "";
        const tools = (mcpData && mcpData.tools) || [];
        for (const t of tools) {
          const card = document.createElement("div");
          card.className = "feature-card";
          card.setAttribute("data-testid", `mcp-tool-item-${t.name}`);
          card.innerHTML = `
            <div><code class="mono"><strong>${esc(t.name)}</strong></code></div>
            <div style="font-size:12px; color:var(--muted); margin-top:2px;">${esc(t.description)}</div>
          `;
          mcpHost.appendChild(card);
        }
      }
    } catch (err) {
      showGlobalError(err.message);
    }
  }

  // ------------------------------------------------------------------
  // Event Wiring
  // ------------------------------------------------------------------
  function init() {
    qs("#create-desc-host").appendChild(createRichEditor("create-desc").el);
    qs("#edit-desc-host").appendChild(createRichEditor("edit-desc").el);
    qs("#new-comment-host").appendChild(createRichEditor("new-comment").el);

    bindSingleLineGuard(byTestId("create-summary-input"));
    bindSingleLineGuard(byTestId("edit-summary-input"));

    qs("#btn-dismiss-global-error").addEventListener("click", clearGlobalError);
    qs("#btn-dismiss-not-found").addEventListener("click", clearNotFoundError);

    byTestId("nav-issues").addEventListener("click", () => showListView());
    byTestId("nav-inbox").addEventListener("click", () => showInboxView());
    byTestId("nav-search").addEventListener("click", () => showSearchView());
    byTestId("nav-board").addEventListener("click", () => showBoardView());
    byTestId("nav-comments").addEventListener("click", () => showCommentsView());
    byTestId("nav-resume").addEventListener("click", () => showResumeView());
    byTestId("nav-stats").addEventListener("click", () => showStatsView());
    byTestId("nav-ops").addEventListener("click", () => showOpsView());
    byTestId("btn-back-to-list").addEventListener("click", () => showListView());

    // Deep Search button from Issues search bar
    const deepBtn = byTestId("btn-deep-search");
    if (deepBtn) {
      deepBtn.addEventListener("click", () => {
        const curQ = (byTestId("search-input") && byTestId("search-input").value.trim()) || "";
        showSearchView({ query: curQ, recordHistory: Boolean(curQ) });
      });
    }

    // Unified Search View listeners
    const uniInput = byTestId("unified-search-input");
    if (uniInput) {
      uniInput.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          state.unifiedSearchQuery = uniInput.value.trim();
          state.unifiedSearchPage = 1;
          runUnifiedSearch({ recordHistory: true });
        }
      });
      uniInput.addEventListener("input", () => {
        state.unifiedSearchQuery = uniInput.value;
        state.unifiedSearchPage = 1;
        if (state.unifiedSearchDebounce) clearTimeout(state.unifiedSearchDebounce);
        state.unifiedSearchDebounce = setTimeout(() => runUnifiedSearch({ recordHistory: false }), 220);
      });
    }
    byTestId("btn-unified-search").addEventListener("click", () => {
      state.unifiedSearchQuery = (byTestId("unified-search-input").value || "").trim();
      state.unifiedSearchPage = 1;
      runUnifiedSearch({ recordHistory: true });
    });
    byTestId("btn-unified-search-clear").addEventListener("click", () => {
      state.unifiedSearchQuery = "";
      state.unifiedSearchEntity = "";
      state.unifiedSearchRegex = false;
      state.unifiedSearchFuzzy = false;
      state.unifiedSearchExplain = false;
      state.unifiedSearchPage = 1;
      syncUnifiedSearchControls();
      runUnifiedSearch({ recordHistory: false });
    });
    byTestId("search-mode-grouped").addEventListener("click", () => {
      state.unifiedSearchMode = "grouped";
      state.unifiedSearchPage = 1;
      syncUnifiedSearchControls();
      runUnifiedSearch({ recordHistory: false });
    });
    byTestId("search-mode-hits").addEventListener("click", () => {
      state.unifiedSearchMode = "hits";
      state.unifiedSearchPage = 1;
      syncUnifiedSearchControls();
      runUnifiedSearch({ recordHistory: false });
    });
    byTestId("search-toggle-regex").addEventListener("change", (e) => {
      state.unifiedSearchRegex = Boolean(e.target.checked);
      state.unifiedSearchPage = 1;
      runUnifiedSearch({ recordHistory: false });
    });
    byTestId("search-toggle-fuzzy").addEventListener("change", (e) => {
      state.unifiedSearchFuzzy = Boolean(e.target.checked);
      state.unifiedSearchPage = 1;
      runUnifiedSearch({ recordHistory: false });
    });
    byTestId("search-toggle-explain").addEventListener("change", (e) => {
      state.unifiedSearchExplain = Boolean(e.target.checked);
      runUnifiedSearch({ recordHistory: false });
    });
    byTestId("search-include-archived").addEventListener("change", (e) => {
      state.unifiedSearchIncludeArchived = Boolean(e.target.checked);
      state.unifiedSearchPage = 1;
      runUnifiedSearch({ recordHistory: false });
    });
    byTestId("search-sort-select").addEventListener("change", (e) => {
      state.unifiedSearchSort = e.target.value || "relevance";
      state.unifiedSearchPage = 1;
      runUnifiedSearch({ recordHistory: false });
    });
    qsa('[data-testid="search-entity-pills"] [data-entity]').forEach((btn) => {
      btn.addEventListener("click", () => {
        state.unifiedSearchEntity = btn.dataset.entity || "";
        state.unifiedSearchPage = 1;
        syncUnifiedSearchControls();
        runUnifiedSearch({ recordHistory: false });
      });
    });
    qsa('[data-testid="search-qualifier-chips"] [data-qual]').forEach((btn) => {
      btn.addEventListener("click", () => _appendQualifierToUnifiedQuery(btn.dataset.qual || ""));
    });
    byTestId("search-prev-page").addEventListener("click", () => {
      if (state.unifiedSearchPage > 1) {
        state.unifiedSearchPage -= 1;
        runUnifiedSearch({ recordHistory: false });
      }
    });
    byTestId("search-next-page").addEventListener("click", () => {
      state.unifiedSearchPage += 1;
      runUnifiedSearch({ recordHistory: false });
    });
    byTestId("btn-toggle-search-syntax").addEventListener("click", async () => {
      const panel = byTestId("search-syntax-panel");
      if (!panel) return;
      if (!panel.classList.contains("hidden")) {
        panel.classList.add("hidden");
        return;
      }
      try {
        const guide = await apiFetch("/api/search/help");
        const opsHtml = (guide.operators || []).map((o) => `<div><code class="mono">${esc(o.syntax)}</code> &mdash; ${esc(o.description)}</div>`).join("");
        const qualsHtml = (guide.qualifiers || []).map((q) => `<div><code class="mono">${esc(q.key)}</code> ${esc(q.description)} <span style="color:var(--muted);">(${esc((q.examples || []).join(", "))})</span></div>`).join("");
        panel.innerHTML = `<div style="font-weight:700; margin-bottom:4px;">Operators</div>${opsHtml}<div style="font-weight:700; margin:8px 0 4px;">Qualifiers</div>${qualsHtml}`;
        panel.classList.remove("hidden");
      } catch (err) {
        showGlobalError(err.message);
      }
    });
    byTestId("btn-search-compact-modal").addEventListener("click", () => openCompactSearchModal());
    byTestId("btn-search-save-view").addEventListener("click", () => {
      byTestId("search-input").value = state.unifiedSearchQuery || "";
      state.search = state.unifiedSearchQuery || "";
      byTestId("btn-save-current-view").click();
    });

    // Ops View actions
    byTestId("btn-ops-refresh").addEventListener("click", () => loadOpsView());
    byTestId("btn-ops-repo-ensure").addEventListener("click", async () => {
      try {
        const res = await apiFetch("/api/repo/ensure", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}) });
        if (res && res.issue) openIssueDetail(res.issue.number);
      } catch (err) { showGlobalError(err.message); }
    });
    byTestId("btn-ops-doctor-run").addEventListener("click", async () => {
      try { renderOpsDoctor(await apiFetch("/api/doctor")); } catch (err) { showGlobalError(err.message); }
    });
    byTestId("btn-ops-doctor-fix").addEventListener("click", async () => {
      try {
        const fixRes = await apiFetch("/api/doctor/fix", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}) });
        await loadOpsView();
        renderOpsDoctor(fixRes);
      } catch (err) { showGlobalError(err.message); }
    });
    byTestId("btn-ops-ledger-sync").addEventListener("click", async () => {
      try {
        await apiFetch("/api/ledger/sync", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}) });
        await loadOpsView();
      } catch (err) { showGlobalError(err.message); }
    });
    byTestId("btn-ops-ledger-rebuild").addEventListener("click", async () => {
      try {
        await apiFetch("/api/ledger/rebuild", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}) });
        await loadOpsView();
      } catch (err) { showGlobalError(err.message); }
    });
    byTestId("btn-ops-merge-driver-install").addEventListener("click", async () => {
      try {
        await apiFetch("/api/merge-driver/install", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}) });
        await loadOpsView();
      } catch (err) { showGlobalError(err.message); }
    });
    byTestId("btn-ops-merge-driver-remove").addEventListener("click", async () => {
      try {
        await apiFetch("/api/merge-driver", { method: "DELETE" });
        await loadOpsView();
      } catch (err) { showGlobalError(err.message); }
    });
    const runOpsGc = async (dryRun) => {
      const bVal = byTestId("ops-gc-budget-input").value.trim();
      const payload = { dry_run: dryRun };
      if (bVal) payload.budget_mb = Number(bVal);
      try {
        const res = await apiFetch("/api/gc/run", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
        byTestId("ops-gc-status").textContent = `${dryRun ? "Dry-run" : "GC done"}: deduped=${res.deduped_count}, pruned=${res.pruned_orphan_count}, freed=${res.bytes_freed} bytes, total=${(res.after && res.after.total_mb) || 0} MB`;
        byTestId("ops-gc-badge").textContent = `${(res.after && res.after.total_mb) || 0} MB`;
      } catch (err) { showGlobalError(err.message); }
    };
    byTestId("btn-ops-gc-dry").addEventListener("click", () => runOpsGc(true));
    byTestId("btn-ops-gc-run").addEventListener("click", () => runOpsGc(false));
    byTestId("btn-ops-template-seed").addEventListener("click", async () => {
      try {
        await apiFetch("/api/templates/seed", { method: "POST" });
        await loadOpsView();
      } catch (err) { showGlobalError(err.message); }
    });
    byTestId("btn-ops-template-create").addEventListener("click", async () => {
      const name = byTestId("ops-template-name-input").value.trim();
      const issue_type = byTestId("ops-template-type-select").value;
      const description = byTestId("ops-template-desc-input").value.trim();
      if (!name) { showGlobalError("Template name is required."); return; }
      try {
        await apiFetch("/api/templates", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name, issue_type, description }),
        });
        byTestId("ops-template-name-input").value = "";
        byTestId("ops-template-desc-input").value = "";
        await loadOpsView();
      } catch (err) { showGlobalError(err.message); }
    });
    byTestId("btn-ops-changelog-gen").addEventListener("click", async () => {
      const params = new URLSearchParams();
      const since = byTestId("ops-changelog-since").value.trim();
      const ms = byTestId("ops-changelog-milestone").value.trim();
      const incOpen = Boolean(byTestId("ops-changelog-include-open").checked);
      if (since) params.set("since", since);
      if (ms) params.set("milestone", ms);
      if (incOpen) params.set("include_open", "true");
      try {
        const res = await apiFetch(`/api/changelog?${params.toString()}`);
        const pre = byTestId("ops-changelog-output");
        pre.textContent = res.markdown || "";
        pre.classList.remove("hidden");
      } catch (err) { showGlobalError(err.message); }
    });
    byTestId("btn-ops-changelog-copy").addEventListener("click", () => {
      copyCommentUidToClipboard(byTestId("ops-changelog-output").textContent || "", byTestId("btn-ops-changelog-copy"));
    });
    byTestId("btn-ops-remote-link").addEventListener("click", async () => {
      const num = byTestId("ops-remote-issue-input").value.trim().replace(/^#/, "");
      const provider = byTestId("ops-remote-provider-select").value;
      const repo = byTestId("ops-remote-repo-input").value.trim();
      const remote_number = byTestId("ops-remote-num-input").value.trim();
      if (!num || !repo || !remote_number) { showGlobalError("Provide #N, owner/repo, and remote #."); return; }
      try {
        await apiFetch("/api/remote/link", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ issue_number: num, provider, repo, remote_issue_number: remote_number }),
        });
        byTestId("ops-remote-issue-input").value = "";
        byTestId("ops-remote-num-input").value = "";
        await loadOpsView();
      } catch (err) { showGlobalError(err.message); }
    });
    byTestId("btn-ops-upgrade-check").addEventListener("click", async () => {
      const stEl = byTestId("ops-upgrade-status");
      if (stEl) stEl.textContent = "Checking latest GitHub release...";
      try {
        const info = await apiFetch("/api/upgrade/check");
        if (stEl) {
          stEl.textContent = `Installed: v${info.current_version} | Latest: v${info.latest_version} (${info.update_available ? "UPDATE AVAILABLE" : "up to date"})`;
        }
      } catch (err) {
        if (stEl) stEl.textContent = `Check failed: ${err.message}`;
      }
    });

    // v2.2.0 Inbox listeners
    byTestId("btn-inbox-refresh").addEventListener("click", () => loadInboxView());
    byTestId("inbox-actor-filter").addEventListener("keydown", (e) => {
      if (e.key === "Enter") loadInboxView();
    });
    byTestId("btn-inbox-reap-stale").addEventListener("click", async () => {
      try {
        await apiFetch("/api/claims/reap-stale", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ dry_run: false, reset_status: "open" }),
        });
        await loadInboxView();
      } catch (err) { showGlobalError(err.message); }
    });

    // v2.2.0 Ops listeners (Secrets, Pre-Commit, Backups, Local Hooks)
    byTestId("btn-ops-secrets-scan").addEventListener("click", async () => {
      await loadOpsView();
    });
    byTestId("btn-ops-precommit-check").addEventListener("click", async () => {
      try {
        const res = await apiFetch("/api/pre-commit-check", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ stage_ledger: false, check_secrets: true }),
        });
        const secList = byTestId("ops-secrets-list");
        if (secList) {
          const v = res.ok ? "PRE-COMMIT OK" : "PRE-COMMIT FAILED";
          secList.innerHTML = `<div><strong>${esc(v)}</strong> &mdash; integrity=${esc(res.integrity_ok)}, ledger_synced=${esc(res.ledger_synced)}, secrets_findings=${esc((res.secrets && res.secrets.findings_count) || 0)}</div>`;
        }
      } catch (err) { showGlobalError(err.message); }
    });
    byTestId("btn-ops-backup-create").addEventListener("click", async () => {
      try {
        await apiFetch("/api/backups", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ reason: "ui-manual" }),
        });
        await loadOpsView();
      } catch (err) { showGlobalError(err.message); }
    });
    byTestId("btn-ops-backup-prune").addEventListener("click", async () => {
      try {
        await apiFetch("/api/backups/prune", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ keep: 15 }),
        });
        await loadOpsView();
      } catch (err) { showGlobalError(err.message); }
    });
    byTestId("btn-ops-hook-add").addEventListener("click", async () => {
      const name = byTestId("ops-hook-name-input").value.trim();
      const eventsRaw = byTestId("ops-hook-events-input").value.trim() || "*";
      const action = byTestId("ops-hook-action-select").value;
      const target = byTestId("ops-hook-target-input").value.trim();
      if (!name) { showGlobalError("Local hook name is required."); return; }
      const events = eventsRaw.split(",").map((s) => s.trim()).filter(Boolean);
      try {
        await apiFetch("/api/hooks", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name, events, action, target }),
        });
        byTestId("ops-hook-name-input").value = "";
        byTestId("ops-hook-events-input").value = "";
        byTestId("ops-hook-target-input").value = "";
        await loadOpsView();
      } catch (err) { showGlobalError(err.message); }
    });

    // Lightbox Before/After comparison controls (#9)
    byTestId("lightbox-compare-toggle").addEventListener("click", () => {
      if (!state.lightboxComparePair) return;
      state.lightboxCompareActive = !state.lightboxCompareActive;
      _renderLightboxMode();
    });
    byTestId("lightbox-compare-mode").addEventListener("change", () => _renderLightboxMode());
    byTestId("lightbox-compare-slider").addEventListener("input", (e) => {
      _applyLightboxComparePercent(e.target.value);
    });

    // Compact Context modal controls (#10)
    byTestId("btn-compact-context").addEventListener("click", () => {
      if (state.currentIssue) openCompactContextModal(state.currentIssue.number);
    });
    byTestId("btn-compact-context-reload").addEventListener("click", () => {
      if (state.compactModalSource === "search") {
        openCompactSearchModal();
      } else if (state.currentIssue) {
        openCompactContextModal(state.currentIssue.number);
      }
    });
    byTestId("btn-compact-context-copy").addEventListener("click", () => {
      copyCommentUidToClipboard(byTestId("compact-context-body").textContent || "", byTestId("btn-compact-context-copy"));
    });
    byTestId("btn-close-compact-context").addEventListener("click", () => {
      byTestId("compact-context-modal").classList.add("hidden");
    });

    // Detail Heartbeat, File Scopes, Review Gate, Verification Ledger, Tag Filter
    byTestId("btn-heartbeat-issue").addEventListener("click", async () => {
      if (!state.currentIssue) return;
      try {
        const updated = await apiFetch(`/api/issues/${state.currentIssue.number}/heartbeat`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ttl: "30m" }),
        });
        renderIssueDetail(updated);
      } catch (err) { showGlobalError(err.message); }
    });
    byTestId("btn-save-scopes").addEventListener("click", async () => {
      if (!state.currentIssue) return;
      const raw = byTestId("detail-scopes-input").value.trim();
      const scopes = raw ? raw.split(",").map((s) => s.trim()).filter(Boolean) : [];
      try {
        const updated = await apiFetch(`/api/issues/${state.currentIssue.number}/scopes`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ mode: "set", file_scopes: scopes }),
        });
        renderIssueDetail(updated);
      } catch (err) { showGlobalError(err.message); }
    });
    const submitReviewAction = async (action) => {
      if (!state.currentIssue) return;
      const note = byTestId("review-note-input").value.trim();
      try {
        const updated = await apiFetch(`/api/issues/${state.currentIssue.number}/review`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action, note, move_to_in_progress: action === "changes_requested" }),
        });
        byTestId("review-note-input").value = "";
        renderIssueDetail(updated);
      } catch (err) { showGlobalError(err.message); }
    };
    byTestId("btn-review-request").addEventListener("click", () => submitReviewAction("request"));
    byTestId("btn-review-approve").addEventListener("click", () => submitReviewAction("approve"));
    byTestId("btn-review-changes").addEventListener("click", () => submitReviewAction("changes_requested"));
    byTestId("btn-record-verification").addEventListener("click", async () => {
      if (!state.currentIssue) return;
      const command = byTestId("verify-cmd-input").value.trim();
      const exit_code = Number(byTestId("verify-exit-input").value);
      const excerpt = byTestId("verify-excerpt-input").value.trim();
      if (!command) { showGlobalError("Verification command is required."); return; }
      try {
        await apiFetch(`/api/issues/${state.currentIssue.number}/verifications`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ command, exit_code, excerpt }),
        });
        byTestId("verify-cmd-input").value = "";
        byTestId("verify-exit-input").value = "0";
        byTestId("verify-excerpt-input").value = "";
        await openIssueDetail(state.currentIssue.number, { preserveTransient: true });
      } catch (err) { showGlobalError(err.message); }
    });
    byTestId("issue-comments-tag-filter").addEventListener("change", (e) => {
      state.issueCommentsTag = e.target.value || "";
      state.issueCommentsPage = 1;
      if (state.currentIssue) renderIssueDetail(state.currentIssue);
    });

    byTestId("btn-resume-refresh").addEventListener("click", () => loadResumeView());
    byTestId("resume-include-closed").addEventListener("change", () => loadResumeView());
    byTestId("resume-include-archived").addEventListener("change", () => loadResumeView());

    // Image lightbox delegation & controls
    document.addEventListener("click", (e) => {
      const target = e.target;
      if (target && target.tagName === "IMG" && target.closest(".rich-rendered")) {
        e.preventDefault();
        openImageLightbox(target.getAttribute("src") || target.src, target.getAttribute("alt") || "");
      }
    });
    byTestId("btn-close-lightbox").addEventListener("click", () => closeImageLightbox());
    byTestId("image-lightbox-modal").addEventListener("click", (e) => {
      if (e.target === byTestId("image-lightbox-modal")) closeImageLightbox();
    });

    // Two-Mode Repo Onboarding buttons inside Features / Help modal
    byTestId("btn-onboard-install").addEventListener("click", async () => {
      const errEl = byTestId("onboard-error-banner");
      if (errEl) { errEl.textContent = ""; errEl.classList.add("hidden"); }
      try {
        const res = await apiFetch("/api/onboard/install", { method: "POST", body: JSON.stringify({}) });
        renderOnboardPanel(res);
      } catch (err) {
        if (errEl) { errEl.textContent = err.message; errEl.classList.remove("hidden"); }
      }
    });
    byTestId("btn-onboard-remove").addEventListener("click", async () => {
      const errEl = byTestId("onboard-error-banner");
      if (errEl) { errEl.textContent = ""; errEl.classList.add("hidden"); }
      try {
        const res = await apiFetch("/api/onboard", { method: "DELETE" });
        renderOnboardPanel(res);
      } catch (err) {
        if (errEl) { errEl.textContent = err.message; errEl.classList.remove("hidden"); }
      }
    });
    byTestId("btn-onboard-copy").addEventListener("click", () => {
      const txt = byTestId("onboard-snippet-preview")?.textContent || "";
      copyCommentUidToClipboard(txt, byTestId("btn-onboard-copy"));
    });
    byTestId("btn-copy-mcp-config").addEventListener("click", () => {
      const txt = byTestId("mcp-config-snippet")?.textContent || "";
      copyCommentUidToClipboard(txt, byTestId("btn-copy-mcp-config"));
    });

    // Per-issue comment pagination controls
    byTestId("issue-comments-per-page").addEventListener("change", (e) => {
      state.issueCommentsPerPage = e.target.value || "10";
      state.issueCommentsPage = 1;
      state.highlightedCommentId = null;
      if (state.currentIssue) renderIssueDetail(state.currentIssue);
    });
    byTestId("btn-issue-comments-first").addEventListener("click", () => {
      state.issueCommentsPage = 1;
      state.highlightedCommentId = null;
      if (state.currentIssue) renderIssueDetail(state.currentIssue);
    });
    byTestId("btn-issue-comments-prev").addEventListener("click", () => {
      state.issueCommentsPage = Math.max(1, state.issueCommentsPage - 1);
      state.highlightedCommentId = null;
      if (state.currentIssue) renderIssueDetail(state.currentIssue);
    });
    byTestId("btn-issue-comments-next").addEventListener("click", () => {
      state.issueCommentsPage += 1;
      state.highlightedCommentId = null;
      if (state.currentIssue) renderIssueDetail(state.currentIssue);
    });
    byTestId("btn-issue-comments-last").addEventListener("click", (e) => {
      state.issueCommentsPage = Number(e.currentTarget.dataset.lastPage) || 1;
      state.highlightedCommentId = null;
      if (state.currentIssue) renderIssueDetail(state.currentIssue);
    });

    // Workspace-wide paginated All Comments view controls
    const syncAllCommentsFilters = () => {
      state.commentsAllSearch = byTestId("comments-all-search").value.trim();
      state.commentsAllIssue = byTestId("comments-all-issue-filter").value.trim();
      state.commentsAllAuthor = byTestId("comments-all-author-filter").value.trim();
      const tagSel = byTestId("comments-all-tag-filter");
      state.commentsAllTag = tagSel ? tagSel.value : "";
      state.commentsAllSort = byTestId("comments-all-sort-select").value || "desc";
      state.commentsAllPerPage = Number(byTestId("comments-all-per-page").value) || 10;
      state.commentsAllIncludeArchived = Boolean(byTestId("comments-all-include-archived").checked);
    };
    byTestId("btn-comments-all-apply").addEventListener("click", () => {
      state.commentsAllPage = 1;
      syncAllCommentsFilters();
      loadAllComments();
    });
    byTestId("comments-all-search").addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        state.commentsAllPage = 1;
        syncAllCommentsFilters();
        loadAllComments();
      }
    });
    byTestId("comments-all-per-page").addEventListener("change", () => {
      state.commentsAllPage = 1;
      syncAllCommentsFilters();
      loadAllComments();
    });
    byTestId("comments-all-sort-select").addEventListener("change", () => {
      state.commentsAllPage = 1;
      syncAllCommentsFilters();
      loadAllComments();
    });
    byTestId("btn-comments-all-reset").addEventListener("click", () => {
      byTestId("comments-all-search").value = "";
      byTestId("comments-all-issue-filter").value = "";
      byTestId("comments-all-author-filter").value = "";
      const tagSel = byTestId("comments-all-tag-filter");
      if (tagSel) tagSel.value = "";
      byTestId("comments-all-sort-select").value = "desc";
      byTestId("comments-all-per-page").value = "10";
      byTestId("comments-all-include-archived").checked = false;
      state.commentsAllPage = 1;
      syncAllCommentsFilters();
      loadAllComments();
    });
    byTestId("btn-comments-all-first").addEventListener("click", () => {
      state.commentsAllPage = 1;
      loadAllComments();
    });
    byTestId("btn-comments-all-prev").addEventListener("click", () => {
      state.commentsAllPage = Math.max(1, state.commentsAllPage - 1);
      loadAllComments();
    });
    byTestId("btn-comments-all-next").addEventListener("click", () => {
      state.commentsAllPage += 1;
      loadAllComments();
    });
    byTestId("btn-comments-all-last").addEventListener("click", (e) => {
      state.commentsAllPage = Number(e.currentTarget.dataset.lastPage) || 1;
      loadAllComments();
    });
    byTestId("btn-comment-lookup").addEventListener("click", () => {
      jumpToCommentById(byTestId("comment-lookup-input").value);
    });
    byTestId("comment-lookup-input").addEventListener("keydown", (e) => {
      if (e.key === "Enter") jumpToCommentById(byTestId("comment-lookup-input").value);
    });

    byTestId("btn-theme-toggle").addEventListener("click", () => {
      const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      applyTheme(next);
    });
    byTestId("btn-open-command-palette").addEventListener("click", openCommandPalette);
    qs("#btn-close-command-palette").addEventListener("click", () => {
      byTestId("command-palette-modal").classList.add("hidden");
    });
    byTestId("command-palette-input").addEventListener("input", (e) => {
      renderPaletteResults(e.target.value);
    });
    byTestId("board-group-by-select").addEventListener("change", (e) => {
      state.boardGroupBy = e.target.value || "none";
      loadBoard();
    });
    byTestId("btn-refresh-stats").addEventListener("click", loadStats);
    byTestId("stats-milestone-filter").addEventListener("keydown", (e) => {
      if (e.key === "Enter") loadStats();
    });
    byTestId("btn-claim-next").addEventListener("click", async () => {
      clearGlobalError();
      try {
        const claimed = await apiFetch("/api/issues/claim-next", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({}),
        });
        openIssueDetail(claimed.number);
      } catch (err) {
        showGlobalError(err.message);
      }
    });
    byTestId("btn-git-sync-header").addEventListener("click", async () => {
      clearGlobalError();
      try {
        await apiFetch("/api/git-sync", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({}),
        });
        if (state.activeView === "detail" && state.currentIssue) {
          openIssueDetail(state.currentIssue.number, { preserveTransient: true });
        } else if (state.activeView === "board") {
          loadBoard();
        } else {
          loadIssues();
        }
      } catch (err) {
        showGlobalError(err.message);
      }
    });

    byTestId("nav-labels").addEventListener("click", () => {
      clearModalError("labels-error-banner");
      byTestId("label-create-name").value = "";
      byTestId("label-create-color").value = "#3b82f6";
      qs("#labels-manager-list").innerHTML = "";
      byTestId("labels-manager").classList.remove("hidden");
      loadLabelsManager();
    });
    qs("#btn-close-labels-manager").addEventListener("click", () => {
      byTestId("labels-manager").classList.add("hidden");
    });
    byTestId("btn-label-create").addEventListener("click", async () => {
      clearModalError("labels-error-banner");
      const name = byTestId("label-create-name").value.trim();
      const color = byTestId("label-create-color").value;
      try {
        await apiFetch("/api/labels", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name, color }),
        });
        byTestId("label-create-name").value = "";
        byTestId("label-create-color").value = "#3b82f6";
        await loadLabelsManager();
      } catch (err) {
        showModalError("labels-error-banner", err.message);
      }
    });

    byTestId("nav-export-import").addEventListener("click", () => {
      clearModalError("export-error-banner");
      const importMsg = byTestId("import-result-message");
      if (importMsg) {
        importMsg.textContent = "";
        importMsg.className = "hidden";
      }
      const importInput = byTestId("import-file-input");
      if (importInput) importInput.value = "";
      byTestId("export-import-panel").classList.remove("hidden");
    });
    qs("#btn-close-export-import").addEventListener("click", () => {
      byTestId("export-import-panel").classList.add("hidden");
    });

    byTestId("nav-features").addEventListener("click", () => {
      byTestId("features-view").classList.remove("hidden");
      loadFeaturesView();
    });
    byTestId("btn-close-features").addEventListener("click", () => {
      byTestId("features-view").classList.add("hidden");
    });
    const tuiSel = byTestId("tui-preview-view-select");
    if (tuiSel) tuiSel.addEventListener("change", () => loadTuiSnapshotPreview());
    const tuiRefBtn = byTestId("btn-tui-preview-refresh");
    if (tuiRefBtn) tuiRefBtn.addEventListener("click", () => loadTuiSnapshotPreview());

    // Direct issue jump
    byTestId("btn-issue-jump").addEventListener("click", () => {
      openIssueDetail(byTestId("issue-jump-input").value);
    });
    byTestId("issue-jump-input").addEventListener("keydown", (e) => {
      if (e.key === "Enter") openIssueDetail(byTestId("issue-jump-input").value);
    });

    // Search & Filters & Sort
    byTestId("btn-search-submit").addEventListener("click", () => {
      state.page = 1;
      state.selectedNumbers.clear();
      syncStateFromFilterInputs();
      loadIssues();
    });
    byTestId("search-input").addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        state.page = 1;
        state.selectedNumbers.clear();
        syncStateFromFilterInputs();
        loadIssues();
      }
    });
    byTestId("btn-search-clear").addEventListener("click", () => {
      byTestId("search-input").value = "";
      state.page = 1;
      state.selectedNumbers.clear();
      syncStateFromFilterInputs();
      loadIssues();
    });

    byTestId("btn-apply-filters").addEventListener("click", () => {
      state.page = 1;
      state.selectedNumbers.clear();
      syncStateFromFilterInputs();
      loadIssues();
    });
    [
      "filter-status", "filter-priority", "filter-type", "filter-label",
      "filter-assignee", "filter-reporter", "filter-milestone",
      "filter-created-from", "filter-created-to", "filter-updated-from", "filter-updated-to",
      "filter-archived", "filter-parent", "filter-ready-only", "sort-by-select", "sort-order-select",
    ].forEach((id) => {
      byTestId(id).addEventListener("change", () => {
        state.page = 1;
        if (!id.startsWith("sort-")) {
          state.selectedNumbers.clear();
        }
        syncStateFromFilterInputs();
        loadIssues();
      });
    });

    byTestId("btn-reset-filters").addEventListener("click", () => {
      byTestId("search-input").value = "";
      byTestId("filter-status").value = "";
      byTestId("filter-priority").value = "";
      byTestId("filter-type").value = "";
      byTestId("filter-label").value = "";
      byTestId("filter-assignee").value = "";
      byTestId("filter-reporter").value = "";
      byTestId("filter-milestone").value = "";
      byTestId("filter-created-from").value = "";
      byTestId("filter-created-to").value = "";
      byTestId("filter-updated-from").value = "";
      byTestId("filter-updated-to").value = "";
      byTestId("filter-archived").value = "exclude";
      byTestId("filter-parent").value = "";
      byTestId("filter-ready-only").checked = false;
      byTestId("sort-by-select").value = "number";
      byTestId("sort-order-select").value = "asc";
      byTestId("pagination-per-page").value = "10";
      state.page = 1;
      state.selectedNumbers.clear();
      syncStateFromFilterInputs();
      loadIssues();
    });

    // Saved Views Bar & Modal
    byTestId("saved-view-select").addEventListener("change", (e) => {
      if (e.target.value) applySavedView(e.target.value);
    });
    byTestId("btn-save-current-view").addEventListener("click", () => {
      clearModalError("save-view-error");
      state.editingViewRef = null;
      byTestId("save-view-modal-title").textContent = "Save Current View";
      byTestId("btn-save-view-submit").textContent = "Save View";
      byTestId("save-view-name-input").value = "";
      byTestId("save-view-desc-input").value = "";
      byTestId("save-view-mode-select").value = state.activeView === "board" ? "board" : "table";
      byTestId("save-view-update-filters").checked = false;
      byTestId("save-view-update-filters-wrap").classList.add("hidden");
      byTestId("save-view-modal").classList.remove("hidden");
    });
    byTestId("btn-save-view-cancel").addEventListener("click", () => {
      state.editingViewRef = null;
      byTestId("save-view-modal").classList.add("hidden");
    });
    byTestId("btn-save-view-submit").addEventListener("click", async () => {
      clearModalError("save-view-error");
      syncStateFromFilterInputs();
      const filters = {};
      if (state.search) filters.search = state.search;
      if (state.status) filters.status = state.status;
      if (state.priority) filters.priority = state.priority;
      if (state.issue_type) filters.issue_type = state.issue_type;
      if (state.label) filters.labels = state.label;
      if (state.assignee) filters.assignee = state.assignee;
      if (state.reporter) filters.reporter = state.reporter;
      if (state.milestone) filters.milestone = state.milestone;
      if (state.created_from) filters.created_from = state.created_from;
      if (state.created_to) filters.created_to = state.created_to;
      if (state.updated_from) filters.updated_from = state.updated_from;
      if (state.updated_to) filters.updated_to = state.updated_to;
      if (state.archived === "include") filters.include_archived = true;
      else if (state.archived === "only") filters.archived_only = true;
      if (state.ready_only) filters.ready_only = true;
      if (state.parent_number) filters.parent_number = state.parent_number;
      const mode = byTestId("save-view-mode-select").value;
      try {
        if (state.editingViewRef !== null) {
          const patchBody = {
            name: byTestId("save-view-name-input").value,
            description: byTestId("save-view-desc-input").value,
            view_mode: mode,
          };
          if (byTestId("save-view-update-filters").checked) {
            patchBody.filters = filters;
            patchBody.sort_by = state.sort_by;
            patchBody.sort_order = state.sort_order;
            patchBody.group_by = mode === "board" && state.boardGroupBy !== "none" ? state.boardGroupBy : null;
          }
          await apiFetch(`/api/views/${encodeURIComponent(state.editingViewRef)}`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(patchBody),
          });
          state.editingViewRef = null;
        } else {
          await apiFetch("/api/views", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              name: byTestId("save-view-name-input").value,
              description: byTestId("save-view-desc-input").value,
              filters,
              sort_by: state.sort_by,
              sort_order: state.sort_order,
              view_mode: mode,
              group_by: mode === "board" && state.boardGroupBy !== "none" ? state.boardGroupBy : null,
            }),
          });
        }
        byTestId("save-view-modal").classList.add("hidden");
        await loadSavedViews();
      } catch (err) {
        showModalError("save-view-error", err.message);
      }
    });

    // Pagination
    byTestId("pagination-per-page").addEventListener("change", () => {
      state.page = 1;
      state.selectedNumbers.clear();
      updateBulkBar();
      syncStateFromFilterInputs();
      loadIssues();
    });
    byTestId("pagination-first").addEventListener("click", () => { state.page = 1; loadIssues(); });
    byTestId("pagination-prev").addEventListener("click", () => { if (state.page > 1) { state.page -= 1; loadIssues(); } });
    byTestId("pagination-next").addEventListener("click", () => { if (state.page < (state.lastTotalPages || 1)) { state.page += 1; loadIssues(); } });
    byTestId("pagination-last").addEventListener("click", () => { state.page = state.lastTotalPages || 1; loadIssues(); });

    // Bulk Selection & Operations
    byTestId("select-all-issues").addEventListener("change", (e) => {
      const checked = e.target.checked;
      state.currentItems.forEach((it) => {
        if (it.issue_type === "repo") {
          state.selectedNumbers.delete(it.number);
          return;
        }
        if (checked) state.selectedNumbers.add(it.number);
        else state.selectedNumbers.delete(it.number);
        const cb = byTestId(`issue-checkbox-${it.number}`);
        if (cb && !cb.disabled) cb.checked = checked;
      });
      updateBulkBar();
    });
    byTestId("btn-bulk-apply").addEventListener("click", async () => {
      const nums = Array.from(state.selectedNumbers);
      if (nums.length === 0) return;
      const payload = { action: "update", issue_numbers: nums };
      const st = byTestId("bulk-status-select").value;
      const pr = byTestId("bulk-priority-select").value;
      const tp = byTestId("bulk-type-select").value;
      const asg = byTestId("bulk-assignee-input").value.trim();
      const unassign = byTestId("bulk-clear-assignee").checked;
      const addLbls = byTestId("bulk-add-labels-input").value.trim();
      const remLbls = byTestId("bulk-remove-labels-input").value.trim();
      if (st) payload.status = st;
      if (pr) payload.priority = pr;
      if (tp) payload.issue_type = tp;
      if (unassign) payload.unassign = true;
      else if (asg) payload.assignee = asg;
      if (addLbls) payload.add_labels = addLbls.split(",").map((s) => s.trim()).filter(Boolean);
      if (remLbls) payload.remove_labels = remLbls.split(",").map((s) => s.trim()).filter(Boolean);
      try {
        await apiFetch("/api/issues/bulk", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        byTestId("bulk-status-select").value = "";
        byTestId("bulk-priority-select").value = "";
        byTestId("bulk-type-select").value = "";
        byTestId("bulk-assignee-input").value = "";
        byTestId("bulk-clear-assignee").checked = false;
        byTestId("bulk-add-labels-input").value = "";
        byTestId("bulk-remove-labels-input").value = "";
        loadIssues();
      } catch (err) {
        showGlobalError(err.message);
      }
    });

    byTestId("btn-bulk-delete").addEventListener("click", () => {
      const nums = Array.from(state.selectedNumbers);
      if (nums.length === 0) return;
      openDeleteConfirm(`Permanently delete ${nums.length} selected issue(s) (${nums.map((n) => "#" + n).join(", ")})?`, async () => {
        await apiFetch("/api/issues/bulk", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action: "delete", issue_numbers: nums }),
        });
        state.selectedNumbers.clear();
        loadIssues();
      });
    });

    // Create Issue Modal
    byTestId("create-attachments-input").addEventListener("change", (e) => {
      const files = Array.from(e.target.files || []);
      for (const f of files) state.stagedCreateAttachments.push(f);
      e.target.value = "";
      renderStagedAttachments(
        "create-attachments-list",
        state.stagedCreateAttachments,
        "btn-remove-staged-attachment",
        "create-staged-attachment"
      );
    });
    function clearCreateDraftAttachments() {
      state.stagedCreateAttachments = [];
      byTestId("create-attachments-input").value = "";
      renderStagedAttachments(
        "create-attachments-list",
        state.stagedCreateAttachments,
        "btn-remove-staged-attachment",
        "create-staged-attachment"
      );
    }
    function openCreateModal(defaultType = "task") {
      clearNotFoundError();
      byTestId("create-summary-input").value = "";
      byTestId("create-status-select").value = "open";
      byTestId("create-priority-select").value = "medium";
      byTestId("create-type-select").value = defaultType;
      byTestId("create-labels-input").value = "";
      const scopesEl = byTestId("create-scopes-input");
      if (scopesEl) scopesEl.value = "";
      const simBanner = byTestId("create-similar-banner");
      if (simBanner) { simBanner.innerHTML = ""; simBanner.classList.add("hidden"); }
      const tplSel = byTestId("create-template-select");
      if (tplSel) {
        tplSel.innerHTML = `<option value="">(none)</option>`;
        apiFetch("/api/templates").then((res) => {
          const tpls = (res && res.templates) || [];
          for (const t of tpls) {
            const opt = document.createElement("option");
            opt.value = t.name;
            opt.textContent = `${t.name} (${t.issue_type}/${t.priority})`;
            tplSel.appendChild(opt);
          }
        }).catch(() => {});
      }
      byTestId("create-assignee-input").value = "";
      byTestId("create-reporter-input").value = "";
      byTestId("create-milestone-input").value = "";
      byTestId("create-due-date-input").value = "";
      const cParent = byTestId("create-parent-input");
      if (cParent) cParent.value = "";
      const cRelType = byTestId("create-rel-type-select");
      if (cRelType) cRelType.value = "blocks";
      byTestId("create-rel-target-input").value = "";
      editors["create-desc"].discardUploads();
      editors["create-desc"].clear();
      clearCreateDraftAttachments();
      byTestId("create-validation-error").classList.add("hidden");
      byTestId("create-issue-modal").classList.remove("hidden");
    }
    byTestId("create-summary-input").addEventListener("input", () => {
      if (state.similarCheckTimer) clearTimeout(state.similarCheckTimer);
      const q = byTestId("create-summary-input").value.trim();
      const banner = byTestId("create-similar-banner");
      if (!banner) return;
      if (q.length < 4) { banner.innerHTML = ""; banner.classList.add("hidden"); return; }
      state.similarCheckTimer = setTimeout(async () => {
        try {
          const res = await apiFetch(`/api/issues/similar?q=${encodeURIComponent(q)}&limit=3`);
          const matches = (res && res.matches) || [];
          if (!matches.length) { banner.innerHTML = ""; banner.classList.add("hidden"); return; }
          banner.innerHTML = `<strong>Possible duplicates / related issues:</strong> ` + matches.map((m) => `<span class="mono">${esc(m.display_id)}</span> ${esc(m.summary)} (${esc(m.score)})`).join(" &bull; ");
          banner.classList.remove("hidden");
        } catch (_) {}
      }, 250);
    });
    byTestId("btn-new-issue").addEventListener("click", () => openCreateModal("task"));
    byTestId("btn-new-todo").addEventListener("click", () => openCreateModal("todo"));
    byTestId("btn-create-cancel").addEventListener("click", () => {
      editors["create-desc"].discardUploads();
      editors["create-desc"].clear();
      clearCreateDraftAttachments();
      byTestId("create-issue-modal").classList.add("hidden");
    });
    byTestId("btn-create-submit").addEventListener("click", async () => {
      const errBox = byTestId("create-validation-error");
      errBox.classList.add("hidden");
      if (state.stagedCreateAttachments.some((f) => f.size === 0)) {
        errBox.textContent = "Attachment content cannot be empty.";
        errBox.classList.remove("hidden");
        return;
      }
      const relTarget = byTestId("create-rel-target-input").value.trim();
      const rels = relTarget
        ? [{ relation_type: byTestId("create-rel-type-select").value, target_number: relTarget }]
        : [];
      const labelsRaw = byTestId("create-labels-input").value.trim();
      const scopesRaw = byTestId("create-scopes-input") ? byTestId("create-scopes-input").value.trim() : "";
      const tplVal = byTestId("create-template-select") ? byTestId("create-template-select").value.trim() : "";
      const payload = {
        summary: byTestId("create-summary-input").value,
        description: editors["create-desc"].getValue(),
        status: byTestId("create-status-select").value,
        priority: tplVal ? null : byTestId("create-priority-select").value,
        issue_type: tplVal ? null : byTestId("create-type-select").value,
        labels: labelsRaw ? labelsRaw.split(",").map((s) => s.trim()).filter(Boolean) : [],
        file_scopes: scopesRaw ? scopesRaw.split(",").map((s) => s.trim()).filter(Boolean) : [],
        template: tplVal || null,
        assignee: byTestId("create-assignee-input").value.trim() || null,
        reporter: byTestId("create-reporter-input").value.trim() || null,
        milestone: byTestId("create-milestone-input").value.trim() || null,
        due_date: byTestId("create-due-date-input").value || null,
        parent_number: byTestId("create-parent-input") ? (byTestId("create-parent-input").value.trim() || null) : null,
        relationships: rels,
      };
      let created = null;
      try {
        created = await apiFetch("/api/issues", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        await editors["create-desc"].commitUploads(payload.description);
        if (state.stagedCreateAttachments.length > 0) {
          while (state.stagedCreateAttachments.length > 0) {
            const file = state.stagedCreateAttachments[0];
            await uploadIssueAttachment(created.number, file);
            state.stagedCreateAttachments.shift();
          }
          created = await apiFetch(`/api/issues/${created.number}`);
        }
        state.stagedCreateAttachments = [];
        byTestId("create-issue-modal").classList.add("hidden");
        await loadIssues();
        resetDetailTransientState(true);
        renderIssueDetail(created);
        state.activeView = "detail";
        showOnlySection("#detail-view");
        setHashRoute(`#/issues/${created.number}`);
      } catch (err) {
        if (created !== null) {
          state.stagedCreateAttachments = [];
          byTestId("create-issue-modal").classList.add("hidden");
          await loadIssues();
          resetDetailTransientState(true);
          renderIssueDetail(created);
          state.activeView = "detail";
          showOnlySection("#detail-view");
          setHashRoute(`#/issues/${created.number}`);
          showModalError("attachment-upload-error", err.message);
        } else {
          errBox.textContent = err.message;
          errBox.classList.remove("hidden");
        }
      }
    });

    // Detail Workflow & Edit Actions
    byTestId("btn-claim-issue").addEventListener("click", async () => {
      if (!state.currentIssue) return;
      try {
        const updated = await apiFetch(`/api/issues/${state.currentIssue.number}/claim`, { method: "POST" });
        renderIssueDetail(updated);
        syncOpenEditForm(updated, { forceTimestamp: true });
      } catch (err) {
        showGlobalError(err.message);
      }
    });
    byTestId("detail-status-select").addEventListener("change", async () => {
      if (!state.currentIssue) return;
      const prevStatus = state.currentIssue.status;
      try {
        const updated = await apiFetch(`/api/issues/${state.currentIssue.number}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ status: byTestId("detail-status-select").value }),
        });
        renderIssueDetail(updated);
        syncOpenEditForm(updated, { forceTimestamp: true });
      } catch (err) {
        byTestId("detail-status-select").value = prevStatus;
        showGlobalError(err.message);
      }
    });
    byTestId("detail-type-select").addEventListener("change", async () => {
      if (!state.currentIssue) return;
      const prevType = state.currentIssue.issue_type;
      try {
        const updated = await apiFetch(`/api/issues/${state.currentIssue.number}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ issue_type: byTestId("detail-type-select").value }),
        });
        renderIssueDetail(updated);
        syncOpenEditForm(updated, { forceTimestamp: true });
      } catch (err) {
        byTestId("detail-type-select").value = prevType;
        showGlobalError(err.message);
      }
    });
    byTestId("btn-close-issue").addEventListener("click", async () => {
      if (!state.currentIssue) return;
      const gChk = Boolean(byTestId("close-gate-checklist")?.checked);
      const gVer = Boolean(byTestId("close-gate-verify")?.checked);
      const gApp = Boolean(byTestId("close-gate-approved")?.checked);
      try {
        const updated = await apiFetch(`/api/issues/${state.currentIssue.number}/close`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            require_checklist_complete: gChk,
            require_green_verify: gVer,
            require_approved: gApp,
          }),
        });
        renderIssueDetail(updated);
        syncOpenEditForm(updated, { forceTimestamp: true });
      } catch (err) {
        showGlobalError(err.message);
      }
    });
    byTestId("btn-reopen-issue").addEventListener("click", async () => {
      if (!state.currentIssue) return;
      try {
        const updated = await apiFetch(`/api/issues/${state.currentIssue.number}/reopen`, { method: "POST" });
        renderIssueDetail(updated);
        syncOpenEditForm(updated, { forceTimestamp: true });
      } catch (err) {
        showGlobalError(err.message);
      }
    });
    byTestId("btn-clone-issue").addEventListener("click", async () => {
      if (!state.currentIssue) return;
      try {
        const cloned = await apiFetch(`/api/issues/${state.currentIssue.number}/clone`, { method: "POST" });
        resetDetailTransientState(true);
        renderIssueDetail(cloned);
        state.activeView = "detail";
        showOnlySection("#detail-view");
        setHashRoute(`#/issues/${cloned.number}`);
      } catch (err) {
        showGlobalError(err.message);
      }
    });
    byTestId("btn-archive-issue").addEventListener("click", async () => {
      if (!state.currentIssue) return;
      try {
        const updated = await apiFetch(`/api/issues/${state.currentIssue.number}/archive`, { method: "POST" });
        if (state.archived === "exclude") {
          state.selectedNumbers.delete(updated.number);
        }
        renderIssueDetail(updated);
        syncOpenEditForm(updated, { forceTimestamp: true });
      } catch (err) {
        showGlobalError(err.message);
      }
    });
    byTestId("btn-restore-issue").addEventListener("click", async () => {
      if (!state.currentIssue) return;
      try {
        const updated = await apiFetch(`/api/issues/${state.currentIssue.number}/restore`, { method: "POST" });
        if (state.archived === "only") {
          state.selectedNumbers.delete(updated.number);
        }
        renderIssueDetail(updated);
        syncOpenEditForm(updated, { forceTimestamp: true });
      } catch (err) {
        showGlobalError(err.message);
      }
    });
    byTestId("btn-delete-issue").addEventListener("click", () => {
      if (!state.currentIssue) return;
      const num = state.currentIssue.number;
      openDeleteConfirm(`Permanently delete issue #${num} (${state.currentIssue.summary})?`, async () => {
        await apiFetch(`/api/issues/${num}`, { method: "DELETE" });
        state.selectedNumbers.delete(num);
        showListView();
      });
    });

    // Quick add label on detail view
    byTestId("btn-add-issue-label").addEventListener("click", async () => {
      if (!state.currentIssue) return;
      const lbl = byTestId("detail-add-label-input").value.trim();
      if (!lbl) return;
      try {
        const updated = await apiFetch(`/api/issues/${state.currentIssue.number}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ add_labels: [lbl] }),
        });
        byTestId("detail-add-label-input").value = "";
        renderIssueDetail(updated);
        syncOpenEditForm(updated, { forceTimestamp: true });
      } catch (err) {
        showGlobalError(err.message);
      }
    });

    // Inline Edit Form
    byTestId("btn-edit-issue").addEventListener("click", () => {
      if (!state.currentIssue) return;
      const iss = state.currentIssue;
      byTestId("edit-summary-input").value = iss.summary;
      byTestId("edit-status-select").value = iss.status;
      byTestId("edit-priority-select").value = iss.priority;
      byTestId("edit-type-select").value = iss.issue_type;
      byTestId("edit-assignee-input").value = iss.assignee || "";
      byTestId("edit-reporter-input").value = iss.reporter || "";
      byTestId("edit-milestone-input").value = iss.milestone || "";
      byTestId("edit-due-date-input").value = iss.due_date || "";
      byTestId("edit-labels-input").value = (iss.labels || []).join(", ");
      if (byTestId("edit-parent-input")) {
        byTestId("edit-parent-input").value = iss.parent_number ? String(iss.parent_number) : "";
      }
      editors["edit-desc"].discardUploads();
      editors["edit-desc"].setValue(iss.description || "");
      state.editMarkedRemoveAttachmentIds.clear();
      state.editExpectedUpdatedAt = iss.updated_at || null;
      byTestId("edit-attachments-input").value = "";
      renderEditFormAttachments(iss);
      byTestId("edit-validation-error").classList.add("hidden");
      byTestId("edit-conflict-banner").classList.add("hidden");
      byTestId("edit-issue-form").classList.remove("hidden");
    });
    byTestId("btn-edit-cancel").addEventListener("click", () => {
      editors["edit-desc"].discardUploads();
      state.editMarkedRemoveAttachmentIds.clear();
      state.editExpectedUpdatedAt = null;
      byTestId("edit-attachments-input").value = "";
      byTestId("edit-conflict-banner").classList.add("hidden");
      byTestId("edit-issue-form").classList.add("hidden");
    });
    async function submitEditIssueForm(forceOverwrite = false) {
      if (!state.currentIssue) return;
      const errBox = byTestId("edit-validation-error");
      const conflictBox = byTestId("edit-conflict-banner");
      errBox.classList.add("hidden");
      if (conflictBox) conflictBox.classList.add("hidden");
      const editAttInput = byTestId("edit-attachments-input");
      const newFiles = Array.from((editAttInput && editAttInput.files) || []);
      if (newFiles.some((f) => f.size === 0)) {
        errBox.textContent = "Attachment content cannot be empty.";
        errBox.classList.remove("hidden");
        return;
      }
      const labelsRaw = byTestId("edit-labels-input").value.trim();
      const payload = {
        summary: byTestId("edit-summary-input").value,
        description: editors["edit-desc"].getValue(),
        status: byTestId("edit-status-select").value,
        priority: byTestId("edit-priority-select").value,
        issue_type: byTestId("edit-type-select").value,
        assignee: byTestId("edit-assignee-input").value.trim() || null,
        reporter: byTestId("edit-reporter-input").value.trim() || null,
        milestone: byTestId("edit-milestone-input").value.trim() || null,
        due_date: byTestId("edit-due-date-input").value || null,
        set_labels: labelsRaw ? labelsRaw.split(",").map((s) => s.trim()).filter(Boolean) : [],
      };
      if (byTestId("edit-parent-input")) {
        const pVal = byTestId("edit-parent-input").value.trim();
        if (pVal) payload.parent_number = pVal;
        else payload.clear_parent = true;
      }
      const headers = { "Content-Type": "application/json" };
      if (!forceOverwrite && state.editExpectedUpdatedAt) {
        headers["If-Match"] = String(state.editExpectedUpdatedAt);
      }
      let patchDone = false;
      let removedCount = 0;
      try {
        const num = state.currentIssue.number;
        let updated = await apiFetch(`/api/issues/${num}`, {
          method: "PATCH",
          headers,
          body: JSON.stringify(payload),
        });
        patchDone = true;
        await editors["edit-desc"].commitUploads(payload.description);
        for (const attId of Array.from(state.editMarkedRemoveAttachmentIds)) {
          await deleteIssueAttachment(num, attId);
          state.editMarkedRemoveAttachmentIds.delete(attId);
          removedCount += 1;
        }
        for (const file of newFiles) {
          await uploadIssueAttachment(num, file);
        }
        if (removedCount > 0 || newFiles.length > 0) {
          updated = await apiFetch(`/api/issues/${num}`);
        }
        state.editMarkedRemoveAttachmentIds.clear();
        state.editExpectedUpdatedAt = null;
        if (editAttInput) editAttInput.value = "";
        byTestId("edit-issue-form").classList.add("hidden");
        renderIssueDetail(updated);
        refreshInboxBadge();
      } catch (err) {
        if (err.status === 409 && err.payload && err.payload.error === "stale_version" && conflictBox) {
          const msgEl = byTestId("edit-conflict-message");
          if (msgEl) msgEl.textContent = err.message || "Issue was modified elsewhere since you opened it.";
          conflictBox.classList.remove("hidden");
          return;
        }
        if (patchDone) {
          try {
            const refreshed = await apiFetch(`/api/issues/${state.currentIssue.number}`);
            renderIssueDetail(refreshed);
            syncOpenEditForm(refreshed, { forceTimestamp: true });
          } catch (_) {}
        }
        errBox.textContent = err.message;
        errBox.classList.remove("hidden");
      }
    }
    byTestId("btn-edit-save").addEventListener("click", () => submitEditIssueForm(false));
    byTestId("btn-conflict-force").addEventListener("click", () => submitEditIssueForm(true));
    byTestId("btn-conflict-reload").addEventListener("click", async () => {
      if (!state.currentIssue) return;
      try {
        const refreshed = await apiFetch(`/api/issues/${state.currentIssue.number}`);
        renderIssueDetail(refreshed);
        state.editExpectedUpdatedAt = refreshed.updated_at || null;
        state.editMarkedRemoveAttachmentIds.clear();
        const editAttInp = byTestId("edit-attachments-input");
        if (editAttInp) editAttInp.value = "";
        const editErrEl = byTestId("edit-validation-error");
        if (editErrEl) { editErrEl.textContent = ""; editErrEl.classList.add("hidden"); }
        if (editors["edit-desc"]) editors["edit-desc"].discardUploads();
        byTestId("edit-summary-input").value = refreshed.summary || "";
        byTestId("edit-status-select").value = refreshed.status;
        byTestId("edit-priority-select").value = refreshed.priority;
        byTestId("edit-type-select").value = refreshed.issue_type;
        byTestId("edit-assignee-input").value = refreshed.assignee || "";
        byTestId("edit-reporter-input").value = refreshed.reporter || "";
        byTestId("edit-milestone-input").value = refreshed.milestone || "";
        byTestId("edit-due-date-input").value = refreshed.due_date || "";
        byTestId("edit-labels-input").value = (refreshed.labels || []).join(", ");
        if (byTestId("edit-parent-input")) {
          byTestId("edit-parent-input").value = refreshed.parent_number ? String(refreshed.parent_number) : "";
        }
        editors["edit-desc"].setValue(refreshed.description || "");
        renderEditFormAttachments(refreshed);
        byTestId("edit-conflict-banner").classList.add("hidden");
      } catch (err) {
        showGlobalError(err.message);
      }
    });

    // Detail Attachments Upload
    byTestId("btn-upload-attachment").addEventListener("click", async () => {
      if (!state.currentIssue) return;
      clearModalError("attachment-upload-error");
      const input = byTestId("attachment-file-input");
      const files = Array.from((input && input.files) || []);
      if (files.length === 0) {
        showModalError("attachment-upload-error", "Select one or more files to attach.");
        return;
      }
      if (files.some((f) => f.size === 0)) {
        showModalError("attachment-upload-error", "Attachment content cannot be empty.");
        return;
      }
      const desc = byTestId("attachment-description-input").value.trim();
      try {
        for (const file of files) {
          await uploadIssueAttachment(state.currentIssue.number, file, desc);
        }
        input.value = "";
        byTestId("attachment-description-input").value = "";
        await openIssueDetail(state.currentIssue.number);
      } catch (err) {
        showModalError("attachment-upload-error", err.message);
      }
    });

    // Add Relationship
    byTestId("btn-add-relationship").addEventListener("click", async () => {
      if (!state.currentIssue) return;
      const rt = byTestId("relationship-type-select").value;
      const target = byTestId("relationship-target-input").value.trim();
      try {
        await apiFetch(`/api/issues/${state.currentIssue.number}/relationships`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ relation_type: rt, target_number: target }),
        });
        byTestId("relationship-target-input").value = "";
        await openIssueDetail(state.currentIssue.number);
      } catch (err) {
        showGlobalError(err.message);
      }
    });

    // Add Comment & Comment Staged Attachments
    byTestId("comment-attachments-input").addEventListener("change", (e) => {
      const files = Array.from(e.target.files || []);
      for (const f of files) state.stagedCommentAttachments.push(f);
      e.target.value = "";
      renderStagedAttachments(
        "comment-attachments-staged",
        state.stagedCommentAttachments,
        "btn-remove-comment-staged-attachment",
        "comment-staged-attachment"
      );
    });
    byTestId("btn-insert-sync-template").addEventListener("click", () => {
      const existing = editors["new-comment"].getValue().trim();
      const tpl = "<p><strong>[SYNC-POINT]</strong></p><p><strong>Current State:</strong> </p><p><strong>Completed:</strong> </p><p><strong>Next Steps:</strong> </p>";
      if (!existing.toLowerCase().includes("[sync-point]")) {
        editors["new-comment"].setValue(existing ? `${tpl}\n${existing}` : tpl);
      }
      const syncCb = byTestId("comment-sync-point-checkbox");
      if (syncCb) syncCb.checked = true;
    });
    byTestId("btn-comment-fill-git").addEventListener("click", async () => {
      clearGlobalError();
      try {
        const head = await apiFetch("/api/git-head");
        if (!head.available) {
          showGlobalError(head.reason || "No git repository available.");
          return;
        }
        if (head.commit_sha) byTestId("comment-commit-sha-input").value = head.commit_sha;
        if (head.git_branch) byTestId("comment-git-branch-input").value = head.git_branch;
        if (head.release_tag) byTestId("comment-release-tag-input").value = head.release_tag;
        if (head.release_status) byTestId("comment-release-status-select").value = head.release_status;
        if (head.commit_url) byTestId("comment-commit-url-input").value = head.commit_url;
        if (head.release_url) byTestId("comment-release-url-input").value = head.release_url;
      } catch (err) {
        showGlobalError(err.message);
      }
    });
    byTestId("btn-add-comment").addEventListener("click", async () => {
      if (!state.currentIssue) return;
      const errBox = byTestId("comment-validation-error");
      errBox.classList.add("hidden");
      if (state.stagedCommentAttachments.some((f) => f.size === 0)) {
        errBox.textContent = "Attachment content cannot be empty.";
        errBox.classList.remove("hidden");
        return;
      }
      const author = byTestId("comment-author-input").value.trim() || undefined;
      const body = editors["new-comment"].getValue();
      const syncCb = byTestId("comment-sync-point-checkbox");
      const isSyncPoint = Boolean(syncCb && syncCb.checked);
      const statusSel = byTestId("comment-status-select");
      const targetStatus = statusSel && statusSel.value ? statusSel.value : undefined;
      const shaInp = byTestId("comment-commit-sha-input");
      const branchInp = byTestId("comment-git-branch-input");
      const tagInp = byTestId("comment-release-tag-input");
      const relSel = byTestId("comment-release-status-select");
      const cUrlInp = byTestId("comment-commit-url-input");
      const rUrlInp = byTestId("comment-release-url-input");
      const clearTraceInputs = () => {
        if (shaInp) shaInp.value = "";
        if (branchInp) branchInp.value = "";
        if (tagInp) tagInp.value = "";
        if (relSel) relSel.value = "";
        if (cUrlInp) cUrlInp.value = "";
        if (rUrlInp) rUrlInp.value = "";
      };
      const endpoint = isSyncPoint
        ? `/api/issues/${state.currentIssue.number}/comments/sync`
        : `/api/issues/${state.currentIssue.number}/comments`;
      let createdComment = null;
      try {
        const selectedTags = qsa(".comment-tag-cb:checked").map((cb) => cb.value);
        const includeDiffStat = Boolean(byTestId("comment-diff-stat-checkbox")?.checked);
        const postPayload = { body, author, tags: selectedTags, include_diff_stat: includeDiffStat };
        if (targetStatus) postPayload.status = targetStatus;
        if (shaInp && shaInp.value.trim()) postPayload.commit_sha = shaInp.value.trim();
        if (branchInp && branchInp.value.trim()) postPayload.git_branch = branchInp.value.trim();
        if (tagInp && tagInp.value.trim()) postPayload.release_tag = tagInp.value.trim();
        if (relSel && relSel.value.trim()) postPayload.release_status = relSel.value.trim();
        if (cUrlInp && cUrlInp.value.trim()) postPayload.commit_url = cUrlInp.value.trim();
        if (rUrlInp && rUrlInp.value.trim()) postPayload.release_url = rUrlInp.value.trim();
        createdComment = await apiFetch(endpoint, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(postPayload),
        });
        await editors["new-comment"].commitUploads(body);
        while (state.stagedCommentAttachments.length > 0) {
          const file = state.stagedCommentAttachments[0];
          await uploadIssueAttachment(state.currentIssue.number, file, "", createdComment.id, author || null);
          state.stagedCommentAttachments.shift();
        }
        state.stagedCommentAttachments = [];
        renderStagedAttachments(
          "comment-attachments-staged",
          state.stagedCommentAttachments,
          "btn-remove-comment-staged-attachment",
          "comment-staged-attachment"
        );
        editors["new-comment"].clear();
        clearTraceInputs();
        qsa(".comment-tag-cb").forEach((cb) => { cb.checked = false; });
        const dsCb = byTestId("comment-diff-stat-checkbox");
        if (dsCb) dsCb.checked = false;
        if (syncCb) syncCb.checked = false;
        if (statusSel) statusSel.value = "";
        await openIssueDetail(state.currentIssue.number, { highlightCommentId: createdComment.id });
      } catch (err) {
        if (createdComment !== null) {
          state.stagedCommentAttachments = [];
          renderStagedAttachments(
            "comment-attachments-staged",
            state.stagedCommentAttachments,
            "btn-remove-comment-staged-attachment",
            "comment-staged-attachment"
          );
          editors["new-comment"].clear();
          clearTraceInputs();
          if (syncCb) syncCb.checked = false;
          if (statusSel) statusSel.value = "";
          await openIssueDetail(state.currentIssue.number);
        }
        errBox.textContent = err.message;
        errBox.classList.remove("hidden");
      }
    });

    // Delete confirmation modal
    byTestId("btn-cancel-delete").addEventListener("click", () => {
      state.pendingDeleteAction = null;
      byTestId("confirm-delete-modal").classList.add("hidden");
    });
    byTestId("btn-confirm-delete").addEventListener("click", async () => {
      const fn = state.pendingDeleteAction;
      state.pendingDeleteAction = null;
      byTestId("confirm-delete-modal").classList.add("hidden");
      if (fn) {
        try {
          await fn();
        } catch (err) {
          showGlobalError(err.message);
        }
      }
    });

    // Export & Import
    byTestId("btn-export-submit").addEventListener("click", async () => {
      clearModalError("export-error-banner");
      const scope = byTestId("export-scope-select").value;
      const fmt = byTestId("export-format-select").value;
      const params = scope === "filtered" ? buildFilterQueryParams(false) : new URLSearchParams();
      params.set("format", fmt);
      if (scope === "single") {
        const issueNum = byTestId("export-issue-number-input").value.trim();
        if (!issueNum) {
          showModalError("export-error-banner", "Enter an issue number for single-issue export.");
          return;
        }
        params.set("issue", issueNum);
      }
      try {
        const resp = await fetch(`/api/export?${params.toString()}`);
        const text = await resp.text();
        if (!resp.ok) {
          let msg = text;
          try { msg = JSON.parse(text).message || text; } catch (_) {}
          throw new Error(msg);
        }
        byTestId("export-preview-output").value = text;
        const ext = fmt === "markdown" ? "md" : fmt;
        const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `itrack-export.${ext}`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
      } catch (err) {
        showModalError("export-error-banner", err.message);
      }
    });

    let pendingImportFileRead = null;
    const importFileInput = byTestId("import-file-input");
    byTestId("import-json-textarea").addEventListener("input", () => {
      pendingImportFileRead = null;
    });
    importFileInput.addEventListener("change", () => {
      const f = importFileInput.files && importFileInput.files[0];
      if (!f) return;
      const readPromise = f.text().then((txt) => {
        if (pendingImportFileRead === readPromise) {
          byTestId("import-json-textarea").value = String(txt || "");
          importFileInput.value = "";
        }
      }).finally(() => {
        if (pendingImportFileRead === readPromise) {
          pendingImportFileRead = null;
        }
      });
      pendingImportFileRead = readPromise;
    });

    byTestId("btn-import-submit").addEventListener("click", async () => {
      const msgEl = byTestId("import-result-message");
      msgEl.className = "hidden";
      try {
        if (pendingImportFileRead) {
          await pendingImportFileRead;
        }
        let rawText = byTestId("import-json-textarea").value;
        if (!rawText && importFileInput.files && importFileInput.files[0]) {
          rawText = String((await importFileInput.files[0].text()) || "");
          byTestId("import-json-textarea").value = rawText;
          importFileInput.value = "";
        }
        const res = await apiFetch("/api/import", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ data: rawText }),
        });
        msgEl.textContent = `Imported ${res.imported_count} issue(s): ${res.imported_numbers.map((n) => "#" + n).join(", ")}`;
        msgEl.className = "success-banner";
        loadIssues();
      } catch (err) {
        msgEl.textContent = err.message;
        msgEl.className = "error-banner";
      }
    });

    // Checklist, Sub-Issues, and Commits on Detail View
    byTestId("btn-add-checklist-item").addEventListener("click", async () => {
      if (!state.currentIssue) return;
      const inp = byTestId("checklist-add-input");
      const title = inp.value;
      try {
        await apiFetch(`/api/issues/${state.currentIssue.number}/checklist`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ title }),
        });
        inp.value = "";
        await openIssueDetail(state.currentIssue.number, { preserveTransient: true });
      } catch (err) {
        showGlobalError(err.message);
      }
    });
    byTestId("btn-add-subissue").addEventListener("click", async () => {
      if (!state.currentIssue) return;
      const sumInp = byTestId("subissue-summary-input");
      const descInp = byTestId("subissue-desc-input");
      const typeSel = byTestId("subissue-type-select");
      try {
        await apiFetch(`/api/issues/${state.currentIssue.number}/subissues`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            summary: sumInp.value,
            description: descInp.value,
            issue_type: typeSel ? typeSel.value : "task",
          }),
        });
        sumInp.value = "";
        descInp.value = "";
        await openIssueDetail(state.currentIssue.number, { preserveTransient: true });
      } catch (err) {
        showGlobalError(err.message);
      }
    });
    byTestId("btn-git-hook-toggle").addEventListener("click", async () => {
      try {
        const action = state.gitHookInstalled ? "remove" : "install";
        await apiFetch("/api/git-hook", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action }),
        });
        await loadGitHookStatus();
      } catch (err) {
        showGlobalError(err.message);
      }
    });
    byTestId("btn-git-sync").addEventListener("click", async () => {
      if (!state.currentIssue) return;
      try {
        await apiFetch("/api/git-sync", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({}),
        });
        await openIssueDetail(state.currentIssue.number, { preserveTransient: true });
      } catch (err) {
        showGlobalError(err.message);
      }
    });
    byTestId("btn-link-commit").addEventListener("click", async () => {
      if (!state.currentIssue) return;
      const sha = byTestId("commit-sha-input").value.trim();
      const subject = byTestId("commit-subject-input").value.trim();
      const linkKind = byTestId("commit-kind-select").value;
      try {
        const commitPayload = { sha, link_kind: linkKind };
        if (subject) commitPayload.subject = subject;
        await apiFetch(`/api/issues/${state.currentIssue.number}/commits`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(commitPayload),
        });
        byTestId("commit-sha-input").value = "";
        byTestId("commit-subject-input").value = "";
        await openIssueDetail(state.currentIssue.number, { preserveTransient: true });
      } catch (err) {
        showGlobalError(err.message);
      }
    });

    // Global Keyboard Navigation & Command Palette
    document.addEventListener("keydown", (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        openCommandPalette();
        return;
      }
      if (e.key === "Escape") {
        const lb = byTestId("image-lightbox-modal");
        if (lb && !lb.classList.contains("hidden")) closeImageLightbox();
        const cc = byTestId("compact-context-modal");
        if (cc && !cc.classList.contains("hidden")) cc.classList.add("hidden");
        const cp = byTestId("command-palette-modal");
        if (cp && !cp.classList.contains("hidden")) cp.classList.add("hidden");
        const sv = byTestId("save-view-modal");
        if (sv && !sv.classList.contains("hidden")) sv.classList.add("hidden");
        const cm = byTestId("create-issue-modal");
        if (cm && !cm.classList.contains("hidden")) {
          const cancelBtn = byTestId("btn-create-cancel");
          if (cancelBtn) cancelBtn.click();
          else cm.classList.add("hidden");
        }
        const fm = byTestId("features-view");
        if (fm && !fm.classList.contains("hidden")) {
          const closeFeat = byTestId("btn-close-features");
          if (closeFeat) closeFeat.click();
          else fm.classList.add("hidden");
        }
        const dm = byTestId("confirm-delete-modal");
        if (dm && !dm.classList.contains("hidden")) dm.classList.add("hidden");
        return;
      }
      const tgt = e.target;
      const tag = tgt && tgt.tagName ? tgt.tagName.toUpperCase() : "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (tgt && tgt.isContentEditable)) {
        return;
      }
      if (e.key === "/") {
        e.preventDefault();
        if (state.activeView !== "list") showListView();
        byTestId("search-input").focus();
        return;
      }
      if (e.key === "c") {
        e.preventDefault();
        openCreateModal("task");
        return;
      }
      if (state.activeView === "list" && state.currentItems.length > 0) {
        if (e.key === "j" || e.key === "k") {
          e.preventDefault();
          const rows = qsa("#issue-table-body tr");
          if (rows.length === 0) return;
          if (e.key === "j") state.activeRowIdx = Math.min(rows.length - 1, state.activeRowIdx + 1);
          else state.activeRowIdx = Math.max(0, state.activeRowIdx <= 0 ? 0 : state.activeRowIdx - 1);
          rows.forEach((r, idx) => {
            if (idx === state.activeRowIdx) r.classList.add("row-active");
            else r.classList.remove("row-active");
          });
        } else if (e.key === "Enter" && state.activeRowIdx >= 0 && state.currentItems[state.activeRowIdx]) {
          e.preventDefault();
          openIssueDetail(state.currentItems[state.activeRowIdx].number);
        }
      }
    });

    const onRouteChange = () => {
      if (!routeFromHash()) {
        if (state.activeView !== "list") showListView({ skipHash: true });
      }
    };
    window.addEventListener("hashchange", onRouteChange);
    window.addEventListener("popstate", onRouteChange);
    window.addEventListener("pagehide", closeLiveSync);
    window.addEventListener("beforeunload", closeLiveSync);

    initTheme();
    loadSavedViews();
    refreshInboxBadge();
    const navEntries = (window.performance && window.performance.getEntriesByType)
      ? window.performance.getEntriesByType("navigation")
      : [];
    const isReload = navEntries.length > 0 && navEntries[0].type === "reload";
    if (isReload) {
      setHashRoute("#/", true);
      loadIssues();
    } else if (!routeFromHash()) {
      loadIssues();
    }
    connectLiveSync();
  }

  function openDeleteConfirm(message, onConfirm) {
    byTestId("confirm-delete-message").textContent = message;
    state.pendingDeleteAction = onConfirm;
    byTestId("confirm-delete-modal").classList.remove("hidden");
  }

  document.addEventListener("DOMContentLoaded", init);
})();
</script>
</body>
</html>
"""


def render_spa_html() -> str:
    """Return the self-contained single-page Web UI HTML document."""
    return _SPA_HTML
