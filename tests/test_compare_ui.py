"""Streamlit AppTest suite for the 6th dashboard tab (Compare lines / השוואת קווים)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

st = pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

from dashboard import comparison, comparison_examples, data  # noqa: E402

APP_PATH = Path(__file__).resolve().parent.parent / "dashboard" / "app.py"


@pytest.fixture(autouse=True)
def _clear_streamlit_cache():
    st.cache_data.clear()
    yield
    st.cache_data.clear()


def _stub_base_dashboard_data(monkeypatch, *, include_trends_comparison: bool = True) -> dict:
    """Stub all existing 5-tab data calls so AppTest never touches Postgres or Elasticsearch."""
    calls: dict[str, int] = {
        "dates": 0,
        "kpis": 0,
        "operators": 0,
        "worst_lines": 0,
        "hourly": 0,
        "stop_delays": 0,
        "daily_trends": 0,
        "live_buses": 0,
        "live_speeds": 0,
    }

    def fake_dates():
        calls["dates"] += 1
        return [date(2026, 12, 20), date(2026, 12, 19)]

    def fake_kpis(_day, _operator=None):
        calls["kpis"] += 1
        return {
            "planned_rides": 1000,
            "executed_rides": 950,
            "missed_rides": 50,
            "missed_pct": 5.0,
            "avg_duration_delta_min": 2.4,
        }

    def fake_operators(_day):
        calls["operators"] += 1
        return [
            {
                "operator_name": "סופרבוס",
                "planned_rides": 600,
                "missed_rides": 30,
                "missed_pct": 5.0,
                "avg_duration_delta_min": 2.5,
            },
            {
                "operator_name": "דן",
                "planned_rides": 400,
                "missed_rides": 20,
                "missed_pct": 5.0,
                "avg_duration_delta_min": 2.2,
            },
        ]

    def fake_worst_lines(_day, _operator=None, _limit=15):
        calls["worst_lines"] += 1
        return []

    def fake_hourly(_day, _operator=None):
        calls["hourly"] += 1
        return []

    def fake_stop_delays(_day, _operator=None, _limit=None):
        calls["stop_delays"] += 1
        return []

    def fake_daily_trends(_operator=None):
        calls["daily_trends"] += 1
        if not include_trends_comparison:
            return []
        return [
            {
                "full_date": date(2026, 12, 18),
                "day_name": "Friday",
                "is_weekend": True,
                "analyzed_lines": 10,
                "lines_all_days": 10,
                "planned_rides": 500,
                "executed_rides": 480,
                "missed_rides": 20,
                "missed_pct": 4.0,
                "avg_duration_delta_min": 1.8,
                "stop_coverage_pct": 45.0,
                "valid_delay_stops": 100,
                "avg_stop_delay_min": 3.0,
                "stop_on_time_pct": 70.0,
                "stop_data_complete": True,
            },
            {
                "full_date": date(2026, 12, 20),
                "day_name": "Sunday",
                "is_weekend": False,
                "analyzed_lines": 10,
                "lines_all_days": 10,
                "planned_rides": 1000,
                "executed_rides": 950,
                "missed_rides": 50,
                "missed_pct": 5.0,
                "avg_duration_delta_min": 2.4,
                "stop_coverage_pct": 50.0,
                "valid_delay_stops": 200,
                "avg_stop_delay_min": 4.2,
                "stop_on_time_pct": 65.0,
                "stop_data_complete": True,
            },
        ]

    def fake_live_buses(**_kwargs):
        calls["live_buses"] += 1
        return []

    def fake_live_speeds(**_kwargs):
        calls["live_speeds"] += 1
        return []

    monkeypatch.setattr(data, "fetch_available_dates", fake_dates)
    monkeypatch.setattr(data, "fetch_daily_kpis", fake_kpis)
    monkeypatch.setattr(data, "fetch_operator_ranking", fake_operators)
    monkeypatch.setattr(data, "fetch_worst_lines", fake_worst_lines)
    monkeypatch.setattr(data, "fetch_hourly_breakdown", fake_hourly)
    monkeypatch.setattr(data, "fetch_stop_delays", fake_stop_delays)
    monkeypatch.setattr(data, "fetch_daily_trends", fake_daily_trends)
    monkeypatch.setattr(data, "fetch_live_buses", fake_live_buses)
    monkeypatch.setattr(data, "fetch_live_line_speeds", fake_live_speeds)
    return calls


def _forbid_all_db_access(monkeypatch) -> None:
    """Fail immediately if any Postgres or comparison warehouse function is invoked."""

    def _boom(*_args, **_kwargs):
        raise AssertionError("Database access must not occur during offline demo / idle render")

    for attr in (
        "query_rows",
        "read_snapshot",
        "fetch_available_dates",
        "fetch_daily_kpis",
        "fetch_operator_ranking",
        "fetch_worst_lines",
        "fetch_hourly_breakdown",
        "fetch_stop_delays",
        "fetch_daily_trends",
        "search_stops",
        "fetch_pair_rides",
        "fetch_line_coverage",
        "fetch_weather_hours",
        "fetch_latest_completed_service_date",
    ):
        monkeypatch.setattr(data, attr, _boom)

    monkeypatch.setattr(comparison, "compare", _boom)
    monkeypatch.setattr(comparison, "discover_candidates", _boom)


def _all_rendered_text(at: AppTest) -> str:
    parts: list[str] = []
    for bucket in (
        at.markdown,
        at.caption,
        at.subheader,
        at.info,
        at.warning,
        at.error,
        at.success,
    ):
        parts.extend(str(item.value) for item in bucket)
    for metric in at.metric:
        parts.append(f"{metric.label}: {metric.value}")
    return "\n".join(parts)


def test_six_tabs_present_and_idle_render_runs_zero_compare_queries(monkeypatch):
    _stub_base_dashboard_data(monkeypatch)
    monkeypatch.delenv("COMPARE_DEMO_ENABLED", raising=False)

    compare_calls: list[str] = []
    monkeypatch.setattr(
        data, "search_stops", lambda *_a, **_kw: compare_calls.append("search_stops")
    )
    monkeypatch.setattr(
        comparison,
        "discover_candidates",
        lambda *_a, **_kw: compare_calls.append("discover_candidates"),
    )
    monkeypatch.setattr(comparison, "compare", lambda *_a, **_kw: compare_calls.append("compare"))

    at = AppTest.from_file(APP_PATH, default_timeout=15)
    at.run()

    assert not at.exception
    assert len(at.tabs) == 6
    tab_labels = [tab.label for tab in at.tabs]
    assert "מפעילים וקווים בעייתיים" in tab_labels[0]
    assert "איחורים ברמת התחנה" in tab_labels[1]
    assert "מגמות רב-יומיות" in tab_labels[2]
    assert "פילוח שעתי" in tab_labels[3]
    assert "מפה חיה" in tab_labels[4]
    assert "השוואת קווים" in tab_labels[5]
    assert compare_calls == []


def test_focus_demo_complete_renders_winner_and_scores_offline(monkeypatch):
    _forbid_all_db_access(monkeypatch)
    monkeypatch.setenv("COMPARE_DEMO_ENABLED", "true")

    at = AppTest.from_file(APP_PATH, default_timeout=15)
    at.query_params["focus"] = "1"
    at.query_params["view"] = "compare"
    at.query_params["fixture"] = "complete"
    at.run()

    assert not at.exception
    text = _all_rendered_text(at)
    assert "נתוני הדגמה (Demo data)" in text
    assert "קו A" in text
    assert "86 / 100" in text

    assert len(at.table) >= 1
    results_df = at.table[0].value
    scores = list(results_df["ציון אמינות"])
    assert "86" in scores
    assert "80" in scores
    assert any(btn.key == "tools_route_compare_results" for btn in at.button)

    # Switching to fastest preference puts B on top while scores remain 80 and 86.
    at_fast = AppTest.from_file(APP_PATH, default_timeout=15)
    at_fast.query_params["focus"] = "1"
    at_fast.query_params["view"] = "compare"
    at_fast.query_params["fixture"] = "complete"
    at_fast.query_params["pref"] = "fastest"
    at_fast.run()

    assert not at_fast.exception
    fast_text = _all_rendered_text(at_fast)
    assert "מומלץ לבחור ב**קו B** לנסיעה המהירה ביותר" in fast_text
    assert "80 / 100" in fast_text
    assert "ציון האמינות של קו A גבוה ב־6 נקודות" in fast_text


def test_focus_demo_rejected_when_demo_flag_disabled(monkeypatch):
    _forbid_all_db_access(monkeypatch)
    monkeypatch.setenv("COMPARE_DEMO_ENABLED", "false")

    at = AppTest.from_file(APP_PATH, default_timeout=15)
    at.query_params["focus"] = "1"
    at.query_params["view"] = "compare"
    at.query_params["fixture"] = "complete"
    at.run()

    assert not at.exception
    assert len(at.error) >= 1
    error_text = "\n".join(str(e.value) for e in at.error)
    assert "COMPARE_DEMO_ENABLED=true" in error_text
    assert "86 / 100" not in _all_rendered_text(at)
    assert len(at.table) == 0


def test_focus_demo_sparse_shows_insufficient_evidence_without_zero_coercion(monkeypatch):
    _forbid_all_db_access(monkeypatch)
    monkeypatch.setenv("COMPARE_DEMO_ENABLED", "true")

    at = AppTest.from_file(APP_PATH, default_timeout=15)
    at.query_params["focus"] = "1"
    at.query_params["view"] = "compare"
    at.query_params["fixture"] = "sparse"
    at.run()

    assert not at.exception
    text = _all_rendered_text(at)
    assert "נתוני הדגמה (Demo data)" in text
    assert "אין מספיק נתונים כדי להמליץ על קו" in text
    assert "2 / 4" in text

    assert len(at.table) >= 1
    results_df = at.table[0].value
    # Missing scores / durations must be rendered as "—", never coerced to 0.
    assert list(results_df["ציון אמינות"]) == ["—", "—"]
    assert list(results_df["חציון P50 (דק׳)"]) == ["—", "—"]
    assert list(results_df["אחוזון 90 (דק׳)"]) == ["—", "—"]


def test_focus_demo_weather_renders_dry_wet_breakdown_and_attribution(monkeypatch):
    _forbid_all_db_access(monkeypatch)
    monkeypatch.setenv("COMPARE_DEMO_ENABLED", "true")

    at = AppTest.from_file(APP_PATH, default_timeout=15)
    at.query_params["focus"] = "1"
    at.query_params["view"] = "compare"
    at.query_params["fixture"] = "weather"
    at.run()

    assert not at.exception
    text = _all_rendered_text(at)
    assert "נתוני הדגמה (Demo data)" in text
    assert "גורמים חיצוניים" in text
    assert "Open-Meteo" in text
    assert "CC BY 4.0" in text

    # Results table + weather breakdown table are both rendered with expected P90 numbers.
    assert len(at.table) >= 2
    weather_df = at.table[1].value
    assert list(weather_df["P90 יבש (דק׳)"]) == ["18.0", "21.0"]
    assert list(weather_df["P90 גשום (דק׳)"]) == ["23.0", "32.0"]
    assert list(weather_df["מקטעים (יבש)"]) == ["20", "20"]
    assert list(weather_df["מקטעים (גשום)"]) == ["20", "20"]

    # Both required expanders are present.
    expander_labels = [exp.label for exp in at.expander]
    assert "איך זה מחושב" in expander_labels
    assert "איכות נתונים ותאריכים שהוחרגו" in expander_labels


def test_trends_comparison_key_and_route_compare_results_key_do_not_collide(monkeypatch):
    _stub_base_dashboard_data(monkeypatch, include_trends_comparison=True)
    monkeypatch.setenv("COMPARE_DEMO_ENABLED", "true")

    at = AppTest.from_file(APP_PATH, default_timeout=15)
    at.run()
    assert not at.exception

    # Switch compare source selector to the complete demo fixture and submit the form.
    at.selectbox(key="route_compare_source").select("complete").run()
    assert not at.exception

    submit_btn = next(b for b in at.button if "השווה קווים" in b.label)
    submit_btn.click().run()

    assert not at.exception
    button_keys = {btn.key for btn in at.button}
    assert "tools_comparison" in button_keys
    assert "tools_route_compare_results" in button_keys


def test_missing_weather_keeps_baseline_available(monkeypatch):
    _forbid_all_db_access(monkeypatch)
    monkeypatch.setenv("COMPARE_DEMO_ENABLED", "true")

    # 1) Complete fixture has weather=None -> weather_status == "unavailable", baseline works.
    at = AppTest.from_file(APP_PATH, default_timeout=15)
    at.query_params["focus"] = "1"
    at.query_params["view"] = "compare"
    at.query_params["fixture"] = "complete"
    at.run()

    assert not at.exception
    text = _all_rendered_text(at)
    assert "86 / 100" in text
    assert "נתוני מזג אוויר אינם זמינים" in text

    # 2) Requesting wet conditions when weather is absent explains the gap AND shows all-weather fallback.
    at_wet = AppTest.from_file(APP_PATH, default_timeout=15)
    at_wet.query_params["focus"] = "1"
    at_wet.query_params["view"] = "compare"
    at_wet.query_params["fixture"] = "complete"
    at_wet.query_params["weather"] = "wet"
    at_wet.run()

    assert not at_wet.exception
    wet_text = _all_rendered_text(at_wet)
    assert "תוצאת בסיס (כל מזגי האוויר)" in wet_text
    assert "קו A" in wet_text
    assert "86/100" in wet_text


def test_warehouse_focus_link_validation_and_execution(monkeypatch):
    _forbid_all_db_access(monkeypatch)
    monkeypatch.delenv("COMPARE_DEMO_ENABLED", raising=False)

    # Invalid query params (equal stops) must be rejected cleanly with zero DB calls.
    at_bad = AppTest.from_file(APP_PATH, default_timeout=15)
    at_bad.query_params["focus"] = "1"
    at_bad.query_params["view"] = "compare"
    at_bad.query_params["date"] = "2026-12-20"
    at_bad.query_params["from_stop"] = "21472"
    at_bad.query_params["to_stop"] = "21472"
    at_bad.run()

    assert not at_bad.exception
    assert len(at_bad.error) >= 1

    # Valid warehouse focus link without line1/line2 discovers 2 candidates and runs compare.
    req, rides, coverage, _weather = comparison_examples.build_sparse_fixture()
    discovered_payload = comparison.discover_candidates_from_rows(
        {k: v for k, v in req.items() if k != "line_keys"},
        rides,
        coverage=coverage,
        source="warehouse",
        latest_service_date=date(2026, 12, 20),
        today_il=date(2026, 12, 27),
    )
    compared_payload = comparison.compare_rows(
        req,
        rides,
        coverage,
        weather=None,
        source="warehouse",
        latest_service_date=date(2026, 12, 20),
        today_il=date(2026, 12, 27),
    )

    monkeypatch.setattr(comparison, "discover_candidates", lambda _r: discovered_payload)
    monkeypatch.setattr(comparison, "compare", lambda _r: compared_payload)

    at_wh = AppTest.from_file(APP_PATH, default_timeout=15)
    at_wh.query_params["focus"] = "1"
    at_wh.query_params["view"] = "compare"
    at_wh.query_params["date"] = "2026-12-20"
    at_wh.query_params["from_stop"] = "21472"
    at_wh.query_params["to_stop"] = "20353"
    at_wh.query_params["weekday"] = "all"
    at_wh.query_params["hour"] = "8"
    at_wh.query_params["days"] = "8"
    at_wh.run()

    assert not at_wh.exception
    text = _all_rendered_text(at_wh)
    assert "נתוני הדגמה (Demo data)" not in text
    assert "Azrieli Center" not in text
    assert "21472" in text and "20353" in text
    assert "אין מספיק נתונים כדי להמליץ על קו" in text
    assert len(at_wh.table) >= 1


def test_warehouse_interactive_search_submit_and_operator_invalidation(monkeypatch):
    _stub_base_dashboard_data(monkeypatch, include_trends_comparison=False)
    monkeypatch.delenv("COMPARE_DEMO_ENABLED", raising=False)

    req, rides, coverage, _weather = comparison_examples.build_complete_fixture()
    discovered_payload = comparison.discover_candidates_from_rows(
        {k: v for k, v in req.items() if k != "line_keys"},
        rides,
        coverage=coverage,
        source="warehouse",
        latest_service_date=date(2026, 12, 1),
        today_il=date(2026, 12, 27),
    )
    compared_payload = comparison.compare_rows(
        req,
        rides,
        coverage,
        weather=None,
        source="warehouse",
        latest_service_date=date(2026, 12, 1),
        today_il=date(2026, 12, 27),
    )

    def fake_search_stops(_q, origin=None, limit=10, offset=0):
        if origin is None:
            return {
                "items": [{"stop_key": 1001, "name": "Central Library", "city": "Demo City"}],
                "next_offset": None,
            }
        return {
            "items": [{"stop_key": 2001, "name": "University Gate", "city": "Demo City"}],
            "next_offset": None,
        }

    compare_call_count = 0

    def fake_compare(_r):
        nonlocal compare_call_count
        compare_call_count += 1
        return compared_payload

    monkeypatch.setattr(data, "search_stops", fake_search_stops)
    monkeypatch.setattr(comparison, "discover_candidates", lambda _r: discovered_payload)
    monkeypatch.setattr(comparison, "compare", fake_compare)

    at = AppTest.from_file(APP_PATH, default_timeout=15)
    at.run()
    assert not at.exception

    # 1) Search origin stop
    at.text_input(key="route_compare_origin_query").set_value("1001")
    at.button(key="route_compare_origin_search_btn").click().run()
    assert not at.exception

    # 2) Search downstream destination stop
    at.text_input(key="route_compare_dest_query").set_value("2001")
    at.button(key="route_compare_dest_search_btn").click().run()
    assert not at.exception

    at.checkbox(key="route_compare_after_midnight").check()
    # 3) Discover candidate lines
    at.button(key="route_compare_discover_btn").click().run()
    assert not at.exception

    # 4) Submit comparison form
    submit_btn = next(b for b in at.button if b.label == "השווה קווים")
    submit_btn.click().run()
    assert not at.exception
    assert "route_compare_request" in at.session_state
    assert "86 / 100" in _all_rendered_text(at)
    assert compare_call_count == 1

    assert at.session_state["route_compare_request"]["day_offset"] == 1

    # 4b) Clicking the table-tools dialog button preserves results & hits cache (no extra DB call).
    at.button(key="tools_route_compare_results").click().run()
    assert not at.exception
    assert "route_compare_request" in at.session_state
    assert "86 / 100" in _all_rendered_text(at)
    assert compare_call_count == 1

    # 5) Changing sidebar operator invalidates downstream selections & old results.
    op_select = next(sb for sb in at.sidebar.selectbox if sb.label == "סינון לפי מפעיל")
    op_select.select("סופרבוס").run()
    assert not at.exception
    assert "route_compare_request" not in at.session_state
    assert "route_compare_candidates" not in at.session_state


def _make_301_stop_delay_rows() -> list[dict]:
    """Build 300 delayed rows on line 143 plus 1 heavily-weighted on-time row on line 999."""
    rows = [
        {
            "operator_name": "סופרבוס",
            "line_number": "143",
            "route_name": "Route 143",
            "stop_code": 10000 + i,
            "stop_name": f"Delayed Stop {i}",
            "city": "תל אביב",
            "lat": 32.08 + i * 0.0001,
            "lon": 34.78,
            "planned_stops": 12,
            "observed_stops": 10,
            "valid_delay_stops": 10,
            "avg_delay_min": 20.0,
            "p90_delay_min": 30.0,
            "on_time_pct": 10.0,
            "late_5m_pct": 90.0,
        }
        for i in range(300)
    ]
    rows.append(
        {
            "operator_name": "סופרבוס",
            "line_number": "999",
            "route_name": "Route 999",
            "stop_code": 99999,
            "stop_name": "On-Time Terminal",
            "city": "תל אביב",
            "lat": 32.10,
            "lon": 34.80,
            "planned_stops": 3000,
            "observed_stops": 3000,
            "valid_delay_stops": 3000,
            "avg_delay_min": 0.0,
            "p90_delay_min": 2.0,
            "on_time_pct": 100.0,
            "late_5m_pct": 0.0,
        }
    )
    return rows


def test_stop_delays_301_rows_unbiased_summary_and_top_n_invariance(monkeypatch):
    _stub_base_dashboard_data(monkeypatch, include_trends_comparison=False)
    received_limits: list[int | None] = []
    rows_301 = _make_301_stop_delay_rows()

    def fake_stop_delays(_day, _operator=None, limit=None):
        received_limits.append(limit)
        return rows_301 if limit is None else rows_301[:limit]

    monkeypatch.setattr(data, "fetch_stop_delays", fake_stop_delays)

    at = AppTest.from_file(APP_PATH, default_timeout=15)
    at.run()
    assert not at.exception
    assert received_limits == [None]

    # Line 999 (entirely in row 301) must remain selectable.
    line_select = at.selectbox(key="stop_delays_line_filter")
    assert "999" in line_select.options
    assert "143" in line_select.options

    def _stop_metrics(app: AppTest) -> dict[str, str]:
        return {m.label: str(m.value) for m in app.metric}

    metrics_default = _stop_metrics(at)
    assert metrics_default["תחנות מנותחות (קו × תחנה)"] == "301"
    assert metrics_default["איחור הגעה ממוצע"] == "\u200e10.0\u200e דק'"
    assert metrics_default["ממוצע משוקלל של P90 בתחנות"] == "\u200e16.0\u200e דק'"
    assert metrics_default["עמידה בזמנים (עד 5 דק')"] == "55.0%"

    # Changing top_n in the sidebar must leave all stop summary metrics unchanged.
    top_n_slider = next(sl for sl in at.sidebar.slider if "מספר קווים" in sl.label)
    top_n_slider.set_value(5).run()
    assert not at.exception
    metrics_top5 = _stop_metrics(at)
    for label in (
        "תחנות מנותחות (קו × תחנה)",
        "איחור הגעה ממוצע",
        "ממוצע משוקלל של P90 בתחנות",
        "עמידה בזמנים (עד 5 דק')",
    ):
        assert metrics_top5[label] == metrics_default[label]

    # Selecting line 999 isolates row 301 with its exact on-time metrics.
    at.selectbox(key="stop_delays_line_filter").select("999").run()
    assert not at.exception
    metrics_999 = _stop_metrics(at)
    assert metrics_999["תחנות מנותחות (קו × תחנה)"] == "1"
    assert metrics_999["איחור הגעה ממוצע"] == "\u200e0.0\u200e דק'"
    assert metrics_999["ממוצע משוקלל של P90 בתחנות"] == "\u200e2.0\u200e דק'"
    assert metrics_999["עמידה בזמנים (עד 5 דק')"] == "100.0%"


def test_stop_delays_zero_valid_observations_renders_dashes(monkeypatch):
    _forbid_all_db_access(monkeypatch)
    zero_obs_rows = [
        {
            "operator_name": "דן",
            "line_number": "63",
            "route_name": "Route 63",
            "stop_code": 21001,
            "stop_name": "Empty Obs Stop",
            "city": "תל אביב",
            "lat": 32.08,
            "lon": 34.78,
            "planned_stops": 10,
            "observed_stops": 0,
            "valid_delay_stops": 0,
            "avg_delay_min": None,
            "p90_delay_min": None,
            "on_time_pct": None,
            "late_5m_pct": None,
        }
    ]
    monkeypatch.setattr(data, "fetch_stop_delays", lambda *_a, **_kw: zero_obs_rows)

    at = AppTest.from_file(APP_PATH, default_timeout=15)
    at.query_params["focus"] = "1"
    at.query_params["view"] = "stops"
    at.query_params["date"] = "2026-12-20"
    at.run()

    assert not at.exception
    metrics = {m.label: str(m.value) for m in at.metric}
    assert metrics["תחנות מנותחות (קו × תחנה)"] == "1"
    assert metrics["איחור הגעה ממוצע"] == "—"
    assert metrics["ממוצע משוקלל של P90 בתחנות"] == "—"
    assert metrics["עמידה בזמנים (עד 5 דק')"] == "—"


def test_compare_recommendation_plain_language_and_sample_size(monkeypatch):
    _forbid_all_db_access(monkeypatch)
    monkeypatch.setenv("COMPARE_DEMO_ENABLED", "true")

    at = AppTest.from_file(APP_PATH, default_timeout=15)
    at.query_params["focus"] = "1"
    at.query_params["view"] = "compare"
    at.query_params["fixture"] = "complete"
    at.run()

    assert not at.exception
    assert len(at.success) == 1
    banner = str(at.success[0].value)
    assert "חצי מהנסיעות עד" in banner
    assert "ו־9 מכל 10 עד" in banner
    assert "P90" not in banner
    assert "P50" not in banner

    # Effective date range and sample size appear alongside the recommendation.
    all_text = _all_rendered_text(at)
    assert "2026-11-03" in all_text and "2026-12-01" in all_text
    assert "5 ימים משותפים" in all_text
    assert "90 מקטעים מדודים" in all_text

    # Evidence table still retains statistical P50 / P90 columns.
    results_df = at.table[0].value
    assert "חציון P50 (דק׳)" in results_df.columns
    assert "אחוזון 90 (דק׳)" in results_df.columns


def test_unmatched_wording_and_live_map_recent_sample_age(monkeypatch):
    _stub_base_dashboard_data(monkeypatch, include_trends_comparison=True)
    recent_ts = (datetime.now(timezone.utc) - timedelta(minutes=7)).isoformat()

    monkeypatch.setattr(
        data,
        "fetch_live_buses",
        lambda **_kw: [
            {
                "vehicle_id": "v1",
                "operator_name": "דן",
                "line_number": "63",
                "route_name": "תל אביב",
                "velocity_kmh": 30,
                "traffic_status": "FLOWING",
                "timestamp": recent_ts,
                "lat": 32.08,
                "lon": 34.78,
                "color": [34, 197, 94, 200],
            }
        ],
    )

    at = AppTest.from_file(APP_PATH, default_timeout=15)
    at.run()
    assert not at.exception

    text = _all_rendered_text(at)
    assert "נסיעות ללא תיעוד ביצוע" in text
    assert "אחוז אי-ביצוע" not in text
    assert "מדגם אחרון" in text
    assert "גיל הדיווח החדש ביותר" in text
    metrics = {m.label: str(m.value) for m in at.metric}
    assert "דק'" in metrics["גיל הדיווח החדש ביותר"]
