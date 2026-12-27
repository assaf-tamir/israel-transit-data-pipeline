"""FastAPI TestClient contract tests and static boundary checks (no DB or network)."""

from __future__ import annotations

import ast
import importlib.util
import warnings
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import psycopg2
import pytest

from dashboard import comparison, comparison_examples, data

_HAS_FASTAPI = importlib.util.find_spec("fastapi") is not None and (
    importlib.util.find_spec("httpx2") is not None or importlib.util.find_spec("httpx") is not None
)
_SKIP_FASTAPI = pytest.mark.skipif(
    not _HAS_FASTAPI,
    reason="fastapi and httpx are not installed in this environment",
)

if _HAS_FASTAPI:
    with warnings.catch_warnings():
        # Starlette warns on import when the locked environment installs `httpx` instead of `httpx2`.
        warnings.filterwarnings(
            "ignore",
            message=r"Using `httpx` with `starlette\.testclient` is deprecated.*",
            category=Warning,
        )
        from fastapi.testclient import TestClient

    from api.main import create_app

_REPO_ROOT = Path(__file__).resolve().parent.parent
_API_FILES = (
    _REPO_ROOT / "api" / "__init__.py",
    _REPO_ROOT / "api" / "schemas.py",
    _REPO_ROOT / "api" / "main.py",
)


# -- Static Architecture & Schema Parity Checks (always run, even without FastAPI) --


def test_api_never_imports_dashboard_app_or_common():
    """Docker API image copies only api/ and dashboard/ without Streamlit or common/."""
    for path in _API_FILES:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "common" and not alias.name.startswith("common.")
                    assert alias.name != "dashboard.app"
                    assert alias.name != "streamlit"
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert mod != "common" and not mod.startswith("common.")
                assert mod != "dashboard.app"
                assert mod != "streamlit"
                if mod == "dashboard":
                    imported = {alias.name for alias in node.names}
                    assert "app" not in imported


def test_api_route_handlers_are_synchronous():
    """All FastAPI route handlers must be sync `def` because psycopg2 is blocking."""
    main_path = _REPO_ROOT / "api" / "main.py"
    tree = ast.parse(main_path.read_text(encoding="utf-8"), filename=str(main_path))
    route_methods = {"get", "post", "put", "patch", "delete"}
    found_routes = 0

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                if (
                    isinstance(dec, ast.Call)
                    and isinstance(dec.func, ast.Attribute)
                    and dec.func.attr in route_methods
                ):
                    found_routes += 1
                    assert isinstance(node, ast.FunctionDef), (
                        f"Route handler {node.name} must be synchronous def, not async def"
                    )

    assert found_routes == 7


def test_response_schemas_cover_all_engine_output_keys():
    """Verify api/schemas.py declares every top-level key produced by dashboard.comparison."""
    schemas_path = _REPO_ROOT / "api" / "schemas.py"
    tree = ast.parse(schemas_path.read_text(encoding="utf-8"), filename=str(schemas_path))

    model_fields: dict[str, set[str]] = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            fields = {
                stmt.target.id
                for stmt in node.body
                if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name)
            }
            model_fields[node.name] = fields

    complete = comparison_examples.run_example("complete", preference="reliable")
    assert set(complete.keys()) == model_fields["ComparisonResponse"]
    assert set(complete["alternatives"][0].keys()) == model_fields["AlternativeMetrics"]
    assert set(complete["weather_breakdown"].keys()) == model_fields["WeatherBreakdown"]
    assert set(complete["freshness"].keys()) == model_fields["FreshnessInfo"]
    assert set(complete["thresholds"].keys()) == model_fields["ComparisonThresholds"]

    req, rides, coverage, _ = comparison_examples.build_complete_fixture()
    candidates = comparison.discover_candidates_from_rows(
        {k: v for k, v in req.items() if k != "line_keys"},
        rides,
        coverage=coverage,
        latest_service_date=date(2026, 12, 1),
    )
    assert set(candidates.keys()) == model_fields["CandidatesResponse"]
    assert set(candidates["candidates"][0].keys()).issubset(model_fields["CandidateOption"])

    lh_req, lh_row, lh_info = comparison_examples.build_line_history_pilot_fixture()
    lh = comparison.evaluate_line_history(
        lh_req, lh_row, line_info=lh_info, latest_service_date=date(2026, 12, 20)
    )
    assert set(lh.keys()) == model_fields["LineHistoryResponse"]


# -- FastAPI TestClient Contract Suite --


@pytest.fixture()
def client():
    if not _HAS_FASTAPI:
        pytest.skip("fastapi and httpx are required")
    with TestClient(create_app()) as test_client:
        yield test_client


@contextmanager
def _fake_snapshot():
    yield object()


def _install_warehouse_stub(
    monkeypatch,
    *,
    rides=None,
    coverage=None,
    weather=None,
    latest_date=date(2026, 12, 20),
):
    monkeypatch.setattr(data, "read_snapshot", lambda statement_timeout_ms=10000: _fake_snapshot())
    monkeypatch.setattr(
        data,
        "fetch_latest_completed_service_date",
        lambda today_il=None, conn=None: latest_date,
    )
    monkeypatch.setattr(
        data,
        "fetch_pair_rides",
        lambda *args, **kwargs: list(rides or []),
    )
    monkeypatch.setattr(
        data,
        "fetch_line_coverage",
        lambda *args, **kwargs: list(coverage or []),
    )
    monkeypatch.setattr(
        data,
        "fetch_weather_hours",
        lambda *args, **kwargs: weather,
    )


@_SKIP_FASTAPI
def test_healthz_returns_ok_without_db(monkeypatch, client):
    def _boom(*_args, **_kwargs):
        raise RuntimeError("database should not be contacted")

    monkeypatch.setattr(data, "read_snapshot", _boom)
    monkeypatch.setattr(data, "query_rows", _boom)

    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
    assert "X-Request-Id" in resp.headers


@_SKIP_FASTAPI
def test_openapi_schema_validates_all_routes(client):
    resp = client.get("/openapi.json")
    assert resp.status_code == 200
    schema = resp.json()
    assert schema["openapi"].startswith("3.")
    paths = set(schema["paths"].keys())
    expected_paths = {
        "/healthz",
        "/v1/stops",
        "/v1/candidates",
        "/v1/comparisons",
        "/v1/lines",
        "/v1/lines/{line_key}/history",
        "/v1/examples/{name}",
    }
    assert expected_paths.issubset(paths)


@_SKIP_FASTAPI
def test_cors_disabled_by_default_and_enabled_when_configured(monkeypatch):
    monkeypatch.delenv("API_CORS_ORIGINS", raising=False)
    with TestClient(create_app()) as default_client:
        r_no_cors = default_client.get("/healthz", headers={"Origin": "http://localhost:8081"})
    assert "access-control-allow-origin" not in r_no_cors.headers

    monkeypatch.setenv("API_CORS_ORIGINS", "http://localhost:8081,https://example.org")
    with TestClient(create_app()) as cors_client:
        r_cors = cors_client.get("/healthz", headers={"Origin": "http://localhost:8081"})
    assert r_cors.headers.get("access-control-allow-origin") == "http://localhost:8081"


@_SKIP_FASTAPI
@pytest.mark.parametrize("fixture_name", ["complete", "sparse"])
def test_examples_return_404_when_demo_disabled(monkeypatch, client, fixture_name):
    monkeypatch.delenv("COMPARE_DEMO_ENABLED", raising=False)
    assert client.get(f"/v1/examples/{fixture_name}").status_code == 404

    monkeypatch.setenv("COMPARE_DEMO_ENABLED", "false")
    assert client.get(f"/v1/examples/{fixture_name}").status_code == 404


@_SKIP_FASTAPI
def test_examples_complete_and_sparse_offline_with_parity(monkeypatch, client):
    monkeypatch.setenv("COMPARE_DEMO_ENABLED", "true")

    def _fail_warehouse(*_args, **_kwargs):
        raise RuntimeError("warehouse must not be touched in demo mode")

    monkeypatch.setattr(data, "read_snapshot", _fail_warehouse)
    monkeypatch.setattr(data, "query_rows", _fail_warehouse)

    # Complete fixture: reliable -> A (9001) wins 86 vs 80.
    r_rel = client.get("/v1/examples/complete?preference=reliable")
    assert r_rel.status_code == 200
    body_rel = r_rel.json()
    assert body_rel["source"] == "demo"
    assert body_rel["fixture"] == "complete"
    assert body_rel["status"] == "ok"
    assert body_rel["winner_line_key"] == 9001
    assert [a["line_key"] for a in body_rel["alternatives"]] == [9001, 9002]
    assert [a["score"] for a in body_rel["alternatives"]] == [86, 80]
    assert body_rel == comparison_examples.run_example("complete", preference="reliable")

    # Complete fixture: fastest -> B (9002) first, scores stay 80 & 86.
    r_fast = client.get("/v1/examples/complete?preference=fastest")
    assert r_fast.status_code == 200
    body_fast = r_fast.json()
    assert body_fast["status"] == "ok"
    assert body_fast["winner_line_key"] == 9002
    assert [a["line_key"] for a in body_fast["alternatives"]] == [9002, 9001]
    assert [a["score"] for a in body_fast["alternatives"]] == [80, 86]
    assert body_fast == comparison_examples.run_example("complete", preference="fastest")

    # Sparse fixture: insufficient_evidence, no winner, null scores.
    r_sparse = client.get("/v1/examples/sparse?preference=reliable")
    assert r_sparse.status_code == 200
    body_sparse = r_sparse.json()
    assert body_sparse["source"] == "demo"
    assert body_sparse["fixture"] == "sparse"
    assert body_sparse["status"] == "insufficient_evidence"
    assert body_sparse["winner_line_key"] is None
    assert all(a["score"] is None for a in body_sparse["alternatives"])
    assert body_sparse == comparison_examples.run_example("sparse", preference="reliable")

    # Unknown or non-public fixture -> 404.
    assert client.get("/v1/examples/nonexistent").status_code == 404
    assert client.get("/v1/examples/weather").status_code == 404


@_SKIP_FASTAPI
def test_stops_paging_cap_and_origin_forwarding(monkeypatch, client):
    captured = {}

    def _fake_search(q, origin=None, limit=5, offset=0, conn=None):
        captured.update({"q": q, "origin": origin, "limit": limit, "offset": offset})
        return {
            "items": [
                {"stop_key": 20353, "name": "HaHagana railway station", "city": "Tel Aviv"},
            ],
            "next_offset": offset + limit,
        }

    monkeypatch.setattr(data, "search_stops", _fake_search)

    resp = client.get(
        "/v1/stops",
        params={"q": "HaHagana", "origin": 21472, "limit": 20, "offset": 5},
    )
    assert resp.status_code == 200
    assert resp.json() == {
        "items": [{"stop_key": 20353, "name": "HaHagana railway station", "city": "Tel Aviv"}],
        "next_offset": 25,
    }
    assert captured == {"q": "HaHagana", "origin": 21472, "limit": 20, "offset": 5}

    # Limit above 20 is rejected with 422.
    r_over = client.get("/v1/stops", params={"q": "Tel Aviv", "limit": 21})
    assert r_over.status_code == 422
    assert r_over.json()["code"] == "invalid_request"


@_SKIP_FASTAPI
def test_candidates_two_options_single_option_and_ambiguous_loops(monkeypatch, client):
    req, rides, coverage, _ = comparison_examples.build_complete_fixture()
    candidate_body = {
        "origin": req["origin"],
        "destination": req["destination"],
        "operator_key": req["operator_key"],
        "history_from": req["history_from"],
        "history_to": req["history_to"],
        "weekday": req["weekday"],
        "board_hour": req["board_hour"],
        "day_offset": req["day_offset"],
    }

    # Two options
    _install_warehouse_stub(
        monkeypatch, rides=rides, coverage=coverage, latest_date=date(2026, 12, 1)
    )
    r_two = client.post("/v1/candidates", json=candidate_body)
    assert r_two.status_code == 200
    body_two = r_two.json()
    assert body_two["status"] == "ok"
    assert [c["line_key"] for c in body_two["candidates"]] == [9001, 9002]

    # Single option includes descriptive evidence
    only_a = [r for r in rides if r["line_key"] == 9001]
    cov_a = [c for c in coverage if c["line_key"] == 9001]
    _install_warehouse_stub(
        monkeypatch, rides=only_a, coverage=cov_a, latest_date=date(2026, 12, 1)
    )
    r_one = client.post("/v1/candidates", json=candidate_body)
    assert r_one.status_code == 200
    body_one = r_one.json()
    assert body_one["status"] == "single_option"
    assert len(body_one["candidates"]) == 1
    assert body_one["candidates"][0]["evidence"]["planned"] == 100

    # Ambiguous loops -> choose_variant
    loop_rides = [{**r, "pair_count": 2} for r in only_a[:2]]
    _install_warehouse_stub(
        monkeypatch, rides=loop_rides, coverage=cov_a, latest_date=date(2026, 12, 1)
    )
    r_loop = client.post("/v1/candidates", json=candidate_body)
    assert r_loop.status_code == 200
    body_loop = r_loop.json()
    assert body_loop["status"] == "choose_variant"
    assert "ambiguous_loop" in body_loop["reasons"]
    assert body_loop["excluded_loop_rides"] == 2


@_SKIP_FASTAPI
def test_comparisons_ok_and_tie(monkeypatch, client):
    req, rides, coverage, _ = comparison_examples.build_complete_fixture()
    _install_warehouse_stub(
        monkeypatch, rides=rides, coverage=coverage, latest_date=date(2026, 12, 1)
    )

    resp = client.post("/v1/comparisons", json=req)
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "warehouse"
    assert body["status"] == "ok"
    assert body["winner_line_key"] == 9001

    # Equal metrics -> tie
    rides_a = [r for r in rides if r["line_key"] == 9001]
    mirrored_b = [
        {**r, "gtfs_ride_id": r["gtfs_ride_id"] + 500_000, "line_key": 9002, "line_number": "B"}
        for r in rides_a
    ]
    _install_warehouse_stub(
        monkeypatch,
        rides=rides_a + mirrored_b,
        coverage=coverage,
        latest_date=date(2026, 12, 1),
    )
    r_tie = client.post("/v1/comparisons", json=req)
    assert r_tie.status_code == 200
    body_tie = r_tie.json()
    assert body_tie["status"] == "tie"
    assert body_tie["winner_line_key"] is None
    assert [a["line_key"] for a in body_tie["alternatives"]] == [9001, 9002]


@_SKIP_FASTAPI
def test_comparisons_preserves_measured_zero_vs_null(monkeypatch, client):
    req, rides, coverage, _ = comparison_examples.build_complete_fixture()
    # Make every destination arrival on line 9001 late (+20 min -> on_time=0, score=0)
    # and strip origin observations so paired metrics (p50_min, p90_min) are suppressed (null).
    zero_rides = []
    for row in rides:
        updated = dict(row)
        if updated["line_key"] == 9001:
            updated["board_seen"] = None
            updated["board_delay"] = None
            if updated["is_executed"] and updated["exit_delay"] is not None:
                updated["exit_delay"] = 20.0
        zero_rides.append(updated)

    _install_warehouse_stub(
        monkeypatch, rides=zero_rides, coverage=coverage, latest_date=date(2026, 12, 1)
    )
    resp = client.post("/v1/comparisons", json=req)
    assert resp.status_code == 200
    alts = {a["line_key"]: a for a in resp.json()["alternatives"]}
    alt_a = alts[9001]
    # Measured zeros stay 0 / 0.0 (not null)
    assert alt_a["on_time"] == 0
    assert alt_a["punctuality"] == 0.0
    assert alt_a["score"] == 0
    # Suppressed percentiles stay JSON null (not 0)
    assert alt_a["valid_pairs"] == 0
    assert alt_a["p50_min"] is None
    assert alt_a["p90_min"] is None


@_SKIP_FASTAPI
def test_comparisons_validation_422_returns_stable_code_and_field(monkeypatch, client):
    _install_warehouse_stub(monkeypatch, rides=[], coverage=[], latest_date=date(2026, 12, 20))

    bad_payload = {
        "origin": 21472,
        "destination": 21472,
        "line_keys": [43959, 43399],
        "board_hour": 8,
    }
    resp = client.post("/v1/comparisons", json=bad_payload)
    assert resp.status_code == 422
    err = resp.json()
    assert err["code"] == "equal_stops"
    assert err["field"] == "destination"
    assert err["detail"]

    dup_lines = {
        "origin": 21472,
        "destination": 20353,
        "line_keys": [43959, 43959],
        "board_hour": 8,
    }
    r_dup = client.post("/v1/comparisons", json=dup_lines)
    assert r_dup.status_code == 422
    assert r_dup.json()["code"] == "duplicate_line_keys"
    assert r_dup.json()["field"] == "line_keys"


@_SKIP_FASTAPI
def test_comparisons_db_failure_returns_503_without_leaking_details(monkeypatch, client):
    secret_error = "FATAL: password authentication failed for user analyst_ro at pg-internal:5432"

    def _db_down(*_args, **_kwargs):
        raise psycopg2.OperationalError(secret_error)

    monkeypatch.setattr(data, "read_snapshot", _db_down)

    payload = {
        "origin": 21472,
        "destination": 20353,
        "line_keys": [43959, 43399],
        "board_hour": 8,
    }
    resp = client.post("/v1/comparisons", json=payload)
    assert resp.status_code == 503
    body = resp.json()
    assert body["code"] == "temporarily_unavailable"
    assert "analyst_ro" not in resp.text
    assert "pg-internal" not in resp.text
    assert "password" not in resp.text


@_SKIP_FASTAPI
def test_lines_search_and_sunday_71_history_replay(monkeypatch, client):
    req, row, line_info = comparison_examples.build_line_history_pilot_fixture()

    monkeypatch.setattr(
        data,
        "search_lines",
        lambda number, limit=20, conn=None: [line_info] if number == "71" else [],
    )
    r_lines = client.get("/v1/lines", params={"number": "71"})
    assert r_lines.status_code == 200
    assert r_lines.json() == {"items": [line_info]}

    monkeypatch.setattr(data, "read_snapshot", lambda statement_timeout_ms=10000: _fake_snapshot())
    monkeypatch.setattr(
        data,
        "fetch_latest_completed_service_date",
        lambda today_il=None, conn=None: date(2026, 12, 20),
    )
    monkeypatch.setattr(data, "fetch_line_history", lambda *args, **kwargs: row)
    monkeypatch.setattr(data, "fetch_line_info", lambda *args, **kwargs: line_info)

    r_hist = client.get(
        f"/v1/lines/{req['line_key']}/history",
        params={
            "operator_key": req["operator_key"],
            "weekday": req["weekday"],
            "departure_hour": req["departure_hour"],
            "history_from": req["history_from"],
            "history_to": req["history_to"],
        },
    )
    assert r_hist.status_code == 200
    body = r_hist.json()
    assert body["time_basis"] == "route_departure"
    assert body["status"] == "insufficient_evidence"
    assert body["planned"] == 10
    assert body["matched"] == 8
    assert body["unmatched"] == 2
    assert body["service_days"] == 2
    assert body["rating_eligible"] is False
    assert body["duration_eligible"] is False
    assert body["p50_min"] is None
    assert body["p90_min"] is None
    assert body["line"]["line_number"] == "71"
    assert "duration_minutes" not in body


@_SKIP_FASTAPI
def test_excluded_coverage_when_only_one_line_runs_at_selected_hour(monkeypatch, client):
    req, rides, coverage, _ = comparison_examples.build_complete_fixture()
    # Both lines run this month, but only A runs in the chosen hour.
    from datetime import timedelta

    for row in rides:
        if row["line_key"] == 9002:
            row["board_at"] += timedelta(hours=1)
    body = {k: v for k, v in req.items() if k not in ("line_keys", "weather", "preference")}
    for rows, expected in [(coverage, 100), ([], 0)]:
        _install_warehouse_stub(monkeypatch, rides=rides, coverage=rows)
        result = client.post("/v1/candidates", json=body).json()
        assert result["status"] == "single_option"
        evidence = result["candidates"][0]["evidence"]
        assert evidence["raw_planned"] == 100
        assert evidence["planned"] == expected
        if not rows:
            assert evidence["score"] is None


@_SKIP_FASTAPI
def test_unrelated_line_and_boolean_hour_are_rejected(monkeypatch, client):
    req, rides, coverage, _ = comparison_examples.build_complete_fixture()
    _install_warehouse_stub(monkeypatch, rides=rides, coverage=coverage)
    for patch, field in [
        ({"line_keys": [9001, 9999]}, "line_keys"),
        ({"board_hour": True}, "board_hour"),
    ]:
        result = client.post("/v1/comparisons", json={**req, **patch})
        assert result.status_code == 422
        assert result.json()["field"] == field


@_SKIP_FASTAPI
def test_weather_timeout_keeps_historical_comparison(monkeypatch, client):
    req, rides, coverage, _ = comparison_examples.build_complete_fixture()
    _install_warehouse_stub(monkeypatch, rides=rides, coverage=coverage)

    def timeout(*args, **kwargs):
        raise psycopg2.errors.QueryCanceled("weather query expired")

    monkeypatch.setattr(data, "fetch_weather_hours", timeout)
    result = client.post("/v1/comparisons", json=req).json()
    assert result["winner_line_key"] == 9001
    assert result["weather_status"] == "unavailable"
    wet = client.post("/v1/comparisons", json={**req, "weather": "wet"}).json()
    assert wet["winner_line_key"] is None
    assert wet["all_weather_fallback"]["winner_line_key"] == 9001
