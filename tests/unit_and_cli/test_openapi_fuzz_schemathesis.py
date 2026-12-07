"""OpenAPI-driven Schemathesis REST API fuzzing suite for FastAPI create_app().

Verifies that adversarial, boundary, malformed, and Unicode inputs across iTrack's
REST endpoints never trigger unhandled 500 Internal Server Errors.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from hypothesis import HealthCheck, given, settings
import pytest
import schemathesis

from itrack_core.api import create_app
from itrack_core.storage import IssueStore, init_workspace

# Skip endpoints that hold long-lived SSE streams, invoke external git/gh/shell commands,
# or overwrite the SQLite file out from under in-flight requests.
_SKIP_PATH_FRAGMENTS: tuple[str, ...] = (
    "/api/events/stream",
    "/api/git/sync",
    "/api/git/hook",
    "/api/remote/",
    "/api/upgrade",
    "/api/backups/",
    "/api/hooks/",
    "/api/onboard/",
    "/api/ledger/rebuild",
    "/api/merge-driver",
    "/api/doctor",
    "/api/gc",
    "/verifications/run",
)


@pytest.mark.fuzz
def test_schemathesis_openapi_zero_500_across_rest_endpoints(tmp_path: Path) -> None:
    """Fuzz all non-streaming/non-shell REST routes via OpenAPI schema and assert zero 5xx errors."""
    data_dir = tmp_path / "itrack-issues"
    init_workspace(data_dir)
    store = IssueStore(data_dir)
    try:
        store.create_issue(
            "Seed issue for OpenAPI fuzzing",
            "Seed description for Schemathesis property tests.",
            priority="high",
            issue_type="bug",
            actor="fuzzer",
        )
        store.create_label("fuzz-lbl", "#2563eb")
    finally:
        store.close()

    app = create_app(data_dir=data_dir)
    schema = schemathesis.openapi.from_asgi("/openapi.json", app)

    failures: list[str] = []
    tested_ops = 0

    for op_result in schema.get_all_operations():
        if not hasattr(op_result, "ok"):
            continue
        op = op_result.ok()
        path = op.path
        if not path.startswith("/api/"):
            continue
        if any(frag in path for frag in _SKIP_PATH_FRAGMENTS):
            continue

        tested_ops += 1

        @settings(
            max_examples=5,
            deadline=None,
            suppress_health_check=[
                HealthCheck.too_slow,
                HealthCheck.filter_too_much,
                HealthCheck.data_too_large,
                HealthCheck.function_scoped_fixture,
            ],
        )
        @given(case=op.as_strategy())
        def _run_case(case: Any) -> None:
            resp = case.call()
            if resp.status_code >= 500:
                failures.append(
                    f"{case.method} {case.formatted_path} query={case.query} body={case.body!r} "
                    f"-> HTTP {resp.status_code}: {resp.text[:240]}"
                )

        _run_case()

    assert tested_ops >= 40, f"Expected >= 40 fuzzed REST operations, only ran {tested_ops}"
    assert failures == [], "Schemathesis discovered HTTP 5xx server error(s):\n" + "\n".join(failures[:25])


@pytest.mark.fuzz
def test_rest_api_adversarial_negative_inputs_zero_500(tmp_path: Path) -> None:
    """Hammer REST API with malformed JSON, extreme ints, FTS5 syntax bombs, null bytes, and weird headers."""
    from fastapi.testclient import TestClient

    data_dir = tmp_path / "itrack-issues"
    init_workspace(data_dir)
    app = create_app(data_dir=data_dir)
    client = TestClient(app, raise_server_exceptions=False)

    created = client.post(
        "/api/issues",
        json={"summary": "Adversarial target", "description": "Valid seed body"},
    )
    assert created.status_code == 201
    num = created.json()["number"]

    adversarial_requests: list[tuple[str, str, dict[str, Any]]] = [
        ("POST", "/api/issues", {"content": b"{not-json", "headers": {"Content-Type": "application/json"}}),
        ("POST", "/api/issues", {"json": {"summary": "bad\x00null", "description": "desc\x00null"}}),
        ("PATCH", f"/api/issues/{num}", {"json": {"summary": "Valid"}, "headers": {"If-Match": 'W/"not-a-timestamp"'}}),
        ("GET", "/api/issues/99999999999999999999999999999999", {}),
        ("GET", "/api/issues/-5", {}),
        ("GET", "/api/issues/0", {}),
        ("GET", "/api/search", {"params": {"q": '""" (((( AND OR NOT NEAR/999 /[/ [unclosed'}}),
        ("GET", "/api/search", {"params": {"q": "status:invalid priority:bogus created:>notadate", "regex": "true"}}),
        ("GET", "/api/search", {"params": {"q": "([a-z]+", "regex": "true"}}),
        ("GET", "/api/issues", {"params": {"page": -1, "per_page": 999999, "sort_by": "DROP TABLE issues;--"}}),
        ("GET", "/api/issues", {"params": {"created_from": "not-a-date", "updated_to": "9999-99-99"}}),
        ("POST", f"/api/issues/{num}/comments", {"json": {"body": "   ", "commit_sha": "nothex!"}}),
        ("GET", f"/api/issues/{num}/context", {"params": {"compact": "true", "max_tokens": -50}}),
        ("GET", "/api/inbox", {"params": {"limit": -10}}),
        ("GET", "/api/tui/snapshot", {"params": {"view": "nonexistent", "width": 5, "height": 2}}),
        ("POST", "/api/import", {"json": {"issues": "not-a-list"}}),
        ("GET", "/api/assets/../../etc/passwd", {}),
    ]

    five_hundreds: list[str] = []
    for method, url, kwargs in adversarial_requests:
        resp = client.request(method, url, **kwargs)
        if resp.status_code >= 500:
            five_hundreds.append(f"{method} {url} {kwargs} -> HTTP {resp.status_code}: {resp.text[:240]}")

    assert five_hundreds == [], "Adversarial REST inputs triggered HTTP 5xx:\n" + "\n".join(five_hundreds)
