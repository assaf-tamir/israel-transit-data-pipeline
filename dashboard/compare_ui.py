"""Route-comparison tab UI helpers and renderer for the Streamlit dashboard.

Self-contained within `dashboard/` (no imports from `common/` or `dashboard.app`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta

import altair as alt
import pandas as pd
import streamlit as st

from dashboard import comparison, comparison_examples, data

COMPARE_WEEKDAY_LABELS = {
    "all": "כל ימי השירות",
    "sun": "ראשון",
    "mon": "שני",
    "tue": "שלישי",
    "wed": "רביעי",
    "thu": "חמישי",
    "fri": "שישי",
    "sat": "שבת",
}
COMPARE_PREFERENCE_LABELS = {
    "reliable": "אמינות מרבית",
    "fastest": "הנסיעה המהירה ביותר",
}
COMPARE_WEATHER_LABELS = {
    "all": "כל מזגי האוויר",
    "dry": "יבש",
    "wet": "גשום",
}
COMPARE_SOURCE_LABELS = {
    "warehouse": "מחסן הנתונים",
    "complete": "דוגמה מלאה (A מול B)",
    "sparse": "דוגמה חלקית (תל אביב 71 מול 83)",
    "weather": "דוגמת מזג אוויר",
}
COMPARE_REASON_LABELS = {
    "no_history": "לא נמצאה היסטוריית נסיעות עבור צמד התחנות והחלון שנבחרו.",
    "single_option": "רק קו ישיר אחד משרת תחנות אלה בסדר זה בהיסטוריה שנטענה.",
    "ambiguous_variant": "נמצאו מספר גרסאות לאותו מזהה קו — יש לצמצם לפי מפעיל.",
    "ambiguous_loop": "נסיעות עם עצירות חוזרות במסלול מעגלי הוחרגו עקב דו-משמעות.",
    "multiple_variants": "נמצאו יותר משני קווים משותפים — יש לבחור שניים להשוואה.",
    "weather_unavailable": "נתוני מזג אוויר אינם זמינים עבור תחנת המוצא או טווח התאריכים.",
    "too_few_wet_dates": "אין מספיק ימים גשומים משותפים עם נתוני תחנות תקינים.",
    "too_few_dry_dates": "אין מספיק ימים יבשים משותפים עם נתוני תחנות תקינים.",
    "too_few_dates": "פחות מדי ימים משותפים עם כיסוי תחנות תקין (נדרשים לפחות 4 ימים).",
    "too_few_planned": "פחות מדי נסיעות מתוכננות בימים המשותפים (נדרשות לפחות 20).",
    "too_few_destination_samples": "פחות מדי תצפיות GPS תקינות בתחנת היעד (נדרשות לפחות 20).",
    "low_destination_coverage": "שיעור כיסוי תחנת היעד נמוך מהסף המינימלי (30%).",
    "too_few_paired_samples": "פחות מדי נסיעות מזווגות (מוצא + יעד) למדידת משך מקטע (נדרשות 20).",
    "too_few_pair_dates": "תצפיות משך המקטע מתפרשות על פחות מ־4 ימים.",
    "low_pair_coverage": "שיעור הנסיעות המזווגות נמוך מהסף המינימלי (30%).",
}
COMPARE_EXCLUSION_LABELS = {
    "missing_service": "אין נסיעה מתוכננת לאחד הקווים",
    "incomplete_coverage": "כיסוי תחנות חלקי",
}


@dataclass(frozen=True)
class CompareUIHelpers:
    """Shared dashboard rendering primitives passed from `dashboard.app`."""

    render_table: Callable[..., None]
    metric_row: Callable[..., None]
    series_chart: Callable[..., None]
    tooltips: Callable[[str], list[alt.Tooltip]]
    to_numeric: Callable[[pd.DataFrame], pd.DataFrame]
    format_minutes: Callable[..., str]


# -- Cached Route-Comparison Loaders --


@st.cache_data(ttl=60, max_entries=128)
def load_stop_search(
    query: str, origin: int | None = None, limit: int = 10, offset: int = 0
) -> dict:
    return data.search_stops(query, origin=origin, limit=limit, offset=offset)


@st.cache_data(ttl=60, max_entries=128)
def load_candidates(
    origin: int,
    destination: int,
    history_from: str,
    history_to: str,
    weekday: str,
    board_hour: int,
    day_offset: int,
    operator: str | None = None,
    operator_key: int | None = None,
) -> dict:
    req = {
        "origin": origin,
        "destination": destination,
        "history_from": history_from,
        "history_to": history_to,
        "weekday": weekday,
        "board_hour": board_hour,
        "day_offset": day_offset,
        "operator_key": operator_key,
    }
    return comparison.discover_candidates(req)


@st.cache_data(ttl=60, max_entries=128)
def load_comparison(
    origin: int,
    destination: int,
    line_keys: tuple[int, int] | None,
    history_from: str,
    history_to: str,
    weekday: str,
    board_hour: int,
    day_offset: int,
    preference: str,
    weather: str,
    *,
    fixture: str | None = None,
    operator: str | None = None,
    operator_key: int | None = None,
) -> dict:
    if fixture is not None:
        return comparison_examples.run_example(fixture, preference=preference, weather=weather)
    req = {
        "origin": origin,
        "destination": destination,
        "line_keys": list(line_keys) if line_keys is not None else None,
        "history_from": history_from,
        "history_to": history_to,
        "weekday": weekday,
        "board_hour": board_hour,
        "day_offset": day_offset,
        "preference": preference,
        "weather": weather,
        "operator_key": operator_key,
    }
    return comparison.compare(req)


# -- Formatting & Query-Param Helpers --


def _format_stop_option(stop: dict) -> str:
    city = f" ({stop['city']})" if stop.get("city") else ""
    name = stop.get("name") or f"תחנה {stop['stop_key']}"
    return f"{name}{city} [{stop['stop_key']}]"


def _stop_display_name(stop_key: int, stop_lookup: dict[int, dict] | None = None) -> str:
    if stop_lookup and stop_key in stop_lookup:
        return _format_stop_option(stop_lookup[stop_key])
    return f"תחנה [{stop_key}]"


def _line_display_label(alt_row: dict) -> str:
    line_num = alt_row.get("line_number")
    return f"קו {line_num}" if line_num else f"קו {alt_row['line_key']}"


def _format_candidate_option(candidate: dict) -> str:
    direction = f"כיוון {candidate['route_direction']}" if candidate.get("route_direction") else ""
    route = (candidate.get("route_name") or "").replace("<->", " ↔ ")
    parts = [f"קו {candidate.get('line_number') or candidate['line_key']}"]
    if candidate.get("operator_name"):
        parts.append(candidate["operator_name"])
    if route:
        parts.append(route)
    suffix = (
        f" ({direction}, מזהה {candidate['line_key']})"
        if direction
        else f" (מזהה {candidate['line_key']})"
    )
    return " · ".join(parts) + suffix


def _clear_compare_state(level: str) -> None:
    """Invalidate downstream route-comparison session state on upstream filter changes."""
    if level == "origin":
        for key in (
            "route_compare_dest_results",
            "route_compare_selected_dest",
        ):
            st.session_state.pop(key, None)
    for key in (
        "route_compare_candidates",
        "route_compare_request",
        "route_compare_line_1",
        "route_compare_line_2",
    ):
        st.session_state.pop(key, None)


def _parse_int_query_param(raw: str | None, field: str) -> int | None:
    if raw is None or str(raw).strip() == "":
        return None
    try:
        return int(str(raw).strip())
    except ValueError as exc:
        raise comparison.ValidationError(
            f"הפרמטר {field} חייב להיות מספר שלם.", field=field, code=f"invalid_{field}"
        ) from exc


def _parse_compare_query_params(day: date) -> tuple[str | None, dict | None, str | None]:
    """Validate optional URL query params for the compare tab without triggering DB reads."""
    qp = st.query_params
    fixture_raw = qp.get("fixture")
    if fixture_raw is not None and str(fixture_raw).strip() != "":
        if not comparison_examples.is_demo_enabled():
            return (
                "error",
                None,
                "מצב הדגמה אינו מופעל בשרת זה (נדרש COMPARE_DEMO_ENABLED=true). "
                "פרמטר URL אינו יכול להפעיל נתוני הדגמה.",
            )
        fixture_name = str(fixture_raw).strip().lower()
        if fixture_name not in comparison_examples.FIXTURE_NAMES:
            return ("error", None, f"שם דוגמה לא מוכר בקישור: {fixture_name}.")
        pref = str(qp.get("pref") or "reliable").strip().lower()
        weather = str(qp.get("weather") or "all").strip().lower()
        if pref not in comparison.VALID_PREFERENCES:
            return ("error", None, f"העדפה לא תקינה בקישור: {pref}.")
        if weather not in comparison.VALID_WEATHER:
            return ("error", None, f"סינון מזג אוויר לא תקין בקישור: {weather}.")
        return (
            "demo",
            {"fixture": fixture_name, "preference": pref, "weather": weather},
            None,
        )

    from_raw = qp.get("from_stop")
    to_raw = qp.get("to_stop")
    if not from_raw and not to_raw:
        return (None, None, None)

    try:
        origin = _parse_int_query_param(from_raw, "from_stop")
        destination = _parse_int_query_param(to_raw, "to_stop")
        if origin is None or destination is None:
            raise comparison.ValidationError(
                "יש לציין גם תחנת מוצא (from_stop) וגם תחנת יעד (to_stop)."
            )
        hour = _parse_int_query_param(qp.get("hour"), "hour")
        board_hour = 8 if hour is None else hour
        days_val = _parse_int_query_param(qp.get("days"), "days")
        days = comparison.DEFAULT_HISTORY_DAYS if days_val is None else days_val
        if days < 1 or days > comparison.MAX_HISTORY_DAYS:
            raise comparison.ValidationError(
                f"טווח הימים (days) חייב להיות בין 1 ל־{comparison.MAX_HISTORY_DAYS}."
            )
        offset_val = _parse_int_query_param(qp.get("offset"), "offset")
        day_offset = 0 if offset_val is None else offset_val
        line1 = _parse_int_query_param(qp.get("line1"), "line1")
        line2 = _parse_int_query_param(qp.get("line2"), "line2")
        if (line1 is None) != (line2 is None):
            raise comparison.ValidationError("יש לציין גם line1 וגם line2, או להשמיט את שניהם.")
        line_keys = (line1, line2) if line1 is not None and line2 is not None else None
        weekday = str(qp.get("weekday") or "all").strip().lower()
        pref = str(qp.get("pref") or "reliable").strip().lower()
        weather = str(qp.get("weather") or "all").strip().lower()
        history_from = day - timedelta(days=days - 1)
        normalized = comparison.normalize_request(
            {
                "origin": origin,
                "destination": destination,
                "line_keys": list(line_keys) if line_keys else None,
                "history_from": history_from,
                "history_to": day,
                "weekday": weekday,
                "board_hour": board_hour,
                "day_offset": day_offset,
                "preference": pref,
                "weather": weather,
            },
        )
    except (comparison.ValidationError, OverflowError) as exc:
        return ("error", None, f"פרמטרים לא תקינים בקישור ההשוואה: {exc}")

    return ("warehouse", normalized.to_dict(), None)


def _format_reasons_list(reasons: list[str]) -> list[str]:
    return [COMPARE_REASON_LABELS.get(code, code) for code in reasons]


def _format_plain_duration_summary(alt_row: dict, format_minutes: Callable[..., str]) -> str | None:
    """Describe median and 90th-percentile segment durations in plain rider language."""
    p50 = alt_row.get("p50_min")
    p90 = alt_row.get("p90_min")
    if p50 is not None and p90 is not None:
        return f"חצי מהנסיעות עד {format_minutes(p50)}, ו־9 מכל 10 עד {format_minutes(p90)}."
    if p50 is not None:
        return f"חצי מהנסיעות עד {format_minutes(p50)}."
    if p90 is not None:
        return f"9 מכל 10 נסיעות עד {format_minutes(p90)}."
    return None


def _format_recommendation_sample_caption(result: dict) -> str:
    """Summarize the effective date range and sample size right beside a recommendation."""
    eff = result.get("effective_dates") or {}
    date_from = eff.get("history_from") or "—"
    date_to = eff.get("history_to") or "—"
    shared_dates = result.get("shared_dates") or []
    alternatives = result.get("alternatives") or []

    parts = [
        f"טווח תאריכים אפקטיבי: \u2066{date_from}\u2069 עד \u2066{date_to}\u2069",
        f"מדגם: {len(shared_dates)} ימים משותפים",
    ]
    if alternatives:
        total_planned = sum(int(a.get("planned") or 0) for a in alternatives)
        total_pairs = sum(int(a.get("valid_pairs") or 0) for a in alternatives)
        per_line = ", ".join(
            f"{_line_display_label(a)}: {int(a.get('valid_pairs') or 0)}" for a in alternatives
        )
        parts.append(f"{total_planned:,} נסיעות מתוכננות")
        parts.append(f"{total_pairs:,} מקטעים מדודים ({per_line})")
    return " · ".join(parts)


# -- Result Section Renderers --


def _render_compare_recommendation(result: dict, ui: CompareUIHelpers) -> None:
    """Render the winner/tie/missing-evidence headline, sample summary, and 4 KPI tiles."""
    status = result.get("status")
    alternatives = result.get("alternatives") or []
    by_key = {alt_row["line_key"]: alt_row for alt_row in alternatives}
    req = result.get("request") or {}
    preference = req.get("preference", "reliable")
    shared_dates = result.get("shared_dates") or []
    thresholds = result.get("thresholds") or comparison.THRESHOLDS

    if status == "ok":
        winner_key = result.get("winner_line_key")
        winner = by_key.get(winner_key, alternatives[0])
        runner_up = next((a for a in alternatives if a["line_key"] != winner["line_key"]), None)
        winner_label = _line_display_label(winner)
        pref_text = "לאמינות מרבית" if preference == "reliable" else "לנסיעה המהירה ביותר"

        headline_parts = [f"מומלץ לבחור ב**{winner_label}** {pref_text}."]
        duration_summary = _format_plain_duration_summary(winner, ui.format_minutes)
        if duration_summary:
            headline_parts.append(duration_summary)

        tradeoff = result.get("tradeoff")
        if tradeoff and tradeoff.get("code") == "faster_typical":
            other = by_key.get(tradeoff["line_key"], runner_up)
            other_label = _line_display_label(other) if other else "הקו החלופי"
            headline_parts.append(f"{other_label} מהיר יותר בדרך כלל ב־{tradeoff['minutes']} דק׳.")
        elif tradeoff and tradeoff.get("code") == "more_consistent":
            other = by_key.get(tradeoff["line_key"], runner_up)
            other_label = _line_display_label(other) if other else "הקו החלופי"
            headline_parts.append(
                f"ציון האמינות של {other_label} גבוה ב־{tradeoff['points']} נקודות."
            )

        p90_adv = result.get("p90_advantage")
        if p90_adv:
            p90_line = by_key.get(p90_adv["line_key"])
            other_line = next(
                (a for a in alternatives if p90_line and a["line_key"] != p90_line["line_key"]),
                None,
            )
            if (
                p90_line
                and other_line
                and p90_line.get("p90_min") is not None
                and other_line.get("p90_min") is not None
            ):
                p90_text = ui.format_minutes(p90_line["p90_min"])
                other_p90_text = ui.format_minutes(other_line["p90_min"])
                headline_parts.append(
                    f"כ־9 מכל 10 נסיעות ב{_line_display_label(p90_line)} ארכו עד "
                    f"{p90_text}, לעומת {other_p90_text} ב{_line_display_label(other_line)}."
                )
            elif p90_line:
                headline_parts.append(
                    f"ב־9 מכל 10 נסיעות, ל{_line_display_label(p90_line)} יתרון של "
                    f"{p90_adv['minutes']} דק׳."
                )

        st.success(" ".join(headline_parts))
        st.caption(_format_recommendation_sample_caption(result))
        if result.get("close_margin") and runner_up and winner.get("score_raw") is not None:
            st.caption(
                f"הפער צמוד מאוד ({winner['score_raw']:.1f} מול {runner_up['score_raw']:.1f} "
                "לפני עיגול)."
            )

        score_text = (
            f"\u2066{winner['score']} / 100\u2069" if winner.get("score") is not None else "—"
        )
        ui.metric_row(
            ("הקו המועדף", winner_label),
            ("ציון אמינות", score_text),
            ("חצי מהנסיעות (עד)", ui.format_minutes(winner.get("p50_min"), missing="—")),
            ("9 מכל 10 נסיעות (עד)", ui.format_minutes(winner.get("p90_min"), missing="—")),
        )
    elif status == "tie":
        names = " ו־".join(_line_display_label(a) for a in alternatives[:2])
        first = alternatives[0] if alternatives else {}
        tie_parts = [
            f"שוויון בין {names} לפי העדפת הבחירה ({COMPARE_PREFERENCE_LABELS.get(preference)})."
        ]
        duration_summary = _format_plain_duration_summary(first, ui.format_minutes)
        if duration_summary:
            tie_parts.append(duration_summary)
        st.info(" ".join(tie_parts))
        st.caption(_format_recommendation_sample_caption(result))
        score_text = (
            f"\u2066{first['score']} / 100\u2069" if first.get("score") is not None else "—"
        )
        ui.metric_row(
            ("תוצאת ההשוואה", "שוויון"),
            ("ציון אמינות", score_text),
            ("חצי מהנסיעות (עד)", ui.format_minutes(first.get("p50_min"), missing="—")),
            ("9 מכל 10 נסיעות (עד)", ui.format_minutes(first.get("p90_min"), missing="—")),
        )
    else:
        status_titles = {
            "insufficient_evidence": "אין מספיק נתונים כדי להמליץ על קו",
            "no_history": "לא נמצאה היסטוריית נסיעות עבור הבחירה הנוכחית",
            "single_option": "נמצא קו ישיר אחד בלבד — אין שני קווים להשוואה",
            "choose_variant": "יש לבחור במפורש שני מזהי קו להשוואה",
        }
        st.warning(status_titles.get(status, "לא ניתן להפיק המלצה כרגע"))
        st.caption(_format_recommendation_sample_caption(result))
        reason_lines = _format_reasons_list(result.get("reasons") or [])
        if reason_lines:
            st.markdown("\n".join(f"- {text}" for text in reason_lines))

        min_dates = thresholds.get("min_shared_dates", comparison.MIN_SHARED_DATES)
        min_dest_req = thresholds.get("min_valid_destination", comparison.MIN_VALID_DESTINATION)
        min_pairs_req = thresholds.get("min_valid_pairs", comparison.MIN_VALID_PAIRS)
        dest_counts = [int(a.get("valid_destination") or 0) for a in alternatives]
        pair_counts = [int(a.get("valid_pairs") or 0) for a in alternatives]
        min_dest = min(dest_counts) if dest_counts else 0
        min_pairs = min(pair_counts) if pair_counts else 0
        ui.metric_row(
            ("סטטוס המלצה", "אין הכרעה"),
            ("ימים משותפים תקינים", f"\u2066{len(shared_dates)} / {min_dates}\u2069"),
            ("תצפיות יעד (מינימום לקו)", f"{min_dest} (נדרש {min_dest_req}+)"),
            ("מקטעים מזווגים (מינימום לקו)", f"{min_pairs} (נדרש {min_pairs_req}+)"),
        )

    fallback = result.get("all_weather_fallback")
    if fallback:
        st.info(
            "אין מספיק תצפיות בתנאי מזג האוויר שנבחרו. להלן תוצאת הבסיס עבור **כל מזגי האוויר** "
            "(ללא סינון משקעים):"
        )
        fb_alts = fallback.get("alternatives") or []
        fb_by_key = {a["line_key"]: a for a in fb_alts}
        fb_winner = fb_by_key.get(fallback.get("winner_line_key"))
        if fallback.get("status") == "ok" and fb_winner:
            score_part = (
                f" · ציון אמינות {fb_winner['score']}/100"
                if fb_winner.get("score") is not None
                else ""
            )
            fb_dur = _format_plain_duration_summary(fb_winner, ui.format_minutes)
            dur_part = f" · {fb_dur.rstrip('.')}" if fb_dur else ""
            st.markdown(
                f"**תוצאת בסיס (כל מזגי האוויר):** {_line_display_label(fb_winner)}"
                f"{score_part}{dur_part} "
                f"({len(fallback.get('shared_dates') or [])} ימים משותפים)"
            )
        elif fallback.get("status") == "tie":
            st.markdown("**תוצאת בסיס (כל מזגי האוויר):** שוויון בין הקווים.")
        else:
            st.caption("גם בכל מזגי האוויר יחד אין כרגע מספיק תצפיות להמלצה.")


def _render_compare_table_and_duration_chart(result: dict, ui: CompareUIHelpers) -> None:
    """Render the evidence comparison table (`route_compare_results`) and per-line bar chart."""
    alternatives = result.get("alternatives") or []
    if not alternatives:
        return

    rows = []
    for alt_row in alternatives:
        rows.append(
            {
                "line_number": str(alt_row.get("line_number") or alt_row["line_key"]),
                "operator_name": alt_row.get("operator_name") or "",
                "raw_planned": alt_row.get("raw_planned"),
                "planned": alt_row.get("planned"),
                "matched": alt_row.get("matched"),
                "on_time": alt_row.get("on_time"),
                "valid_destination": alt_row.get("valid_destination"),
                "paired_n": alt_row.get("valid_pairs"),
                "destination_coverage_pct": alt_row.get("destination_coverage_pct"),
                "p50_min": alt_row.get("p50_min"),
                "p90_min": alt_row.get("p90_min"),
                "score": alt_row.get("score"),
            }
        )
    results_df = ui.to_numeric(pd.DataFrame(rows))
    st.subheader("טבלת השוואת מדדים")
    ui.render_table(results_df, key="route_compare_results")

    duration_df = results_df.dropna(subset=["p50_min", "p90_min"], how="all")
    if not duration_df.empty:
        col_left, col_right = st.columns(2)
        with col_left:
            p50_df = duration_df.dropna(subset=["p50_min"])
            if not p50_df.empty:
                st.markdown("**משך מקטע טיפוסי (P50) לפי קו**")
                ui.series_chart(
                    p50_df,
                    ("line_number:N", "קו"),
                    ("p50_min:Q", "משך מקטע טיפוסי (דקות)"),
                    "line_number:N p50_min:Q paired_n:Q score:Q",
                    kind="bar",
                    color="#0d9488",
                    height=260,
                )
        with col_right:
            p90_df = duration_df.dropna(subset=["p90_min"])
            if not p90_df.empty:
                st.markdown("**משך מקטע באחוזון 90 (P90) לפי קו**")
                ui.series_chart(
                    p90_df,
                    ("line_number:N", "קו"),
                    ("p90_min:Q", "משך מקטע P90 (דקות)"),
                    "line_number:N p90_min:Q paired_n:Q score:Q",
                    kind="bar",
                    color="#2563eb",
                    height=260,
                )
    else:
        st.caption(
            "גרפי משך המקטע (P50 / P90) מוסתרים כיוון שאין מספיק נסיעות מזווגות תקינות "
            "על פני 4 ימים משותפים."
        )


def _render_compare_external_factors(result: dict, ui: CompareUIHelpers) -> None:
    """Render External factors (weather breakdown grouped chart, table fallback, attribution)."""
    st.divider()
    st.subheader("גורמים חיצוניים — פילוח לפי משקעים (יבש מול גשום)")

    wb = result.get("weather_breakdown")
    weather_status = result.get("weather_status", "unavailable")
    attribution = result.get("weather_attribution") or comparison.WEATHER_ATTRIBUTION

    if weather_status == "unavailable" or not wb:
        st.info(
            "נתוני מזג אוויר אינם זמינים עבור תחנת המוצא או טווח התאריכים שנבחרו. "
            "תוצאת ההשוואה הבסיסית לכל מזגי האוויר מוצגת למעלה וזמינה כרגיל."
        )
    else:
        source_kind_label = {
            "archive": "ארכיון היסטורי",
            "forecast": "תחזית",
            "mixed": "מעורב",
        }.get(wb.get("source_kind"), "לא ידוע")
        last_fetch = wb.get("last_fetched_at") or "לא ידוע"
        match_pct = wb.get("weather_match_rate_pct")
        match_text = f"{match_pct:.1f}%" if match_pct is not None else "—"
        matched_r = wb.get("matched_rides", 0)
        total_r = wb.get("total_rides", 0)
        st.caption(
            f"מקור נתוני משקעים: {source_kind_label} · עדכון אחרון: {last_fetch} · "
            f"שיעור התאמת מזג אוויר: {match_text} ({matched_r}/{total_r} נסיעות)"
        )

        by_line = wb.get("by_line") or []
        chart_rows = []
        for row in by_line:
            line_label = str(row.get("line_number") or row["line_key"])
            if row.get("dry_p90_min") is not None:
                chart_rows.append(
                    {
                        "line_number": line_label,
                        "weather_group": "יבש (<0.1 מ״מ)",
                        "p90_min": float(row["dry_p90_min"]),
                        "paired_n": int(row.get("dry_pairs") or 0),
                        "sample_dates": int(row.get("dry_dates") or 0),
                    }
                )
            if row.get("wet_p90_min") is not None:
                chart_rows.append(
                    {
                        "line_number": line_label,
                        "weather_group": "גשום (≥0.1 מ״מ)",
                        "p90_min": float(row["wet_p90_min"]),
                        "paired_n": int(row.get("wet_pairs") or 0),
                        "sample_dates": int(row.get("wet_dates") or 0),
                    }
                )

        if chart_rows:
            chart_df = pd.DataFrame(chart_rows)
            grouped_chart = (
                alt.Chart(chart_df)
                .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
                .encode(
                    x=alt.X("line_number:N", title="קו"),
                    xOffset=alt.XOffset("weather_group:N"),
                    y=alt.Y("p90_min:Q", title="משך מקטע P90 (דקות)"),
                    color=alt.Color(
                        "weather_group:N",
                        title="תנאי משקעים",
                        scale=alt.Scale(
                            domain=["יבש (<0.1 מ״מ)", "גשום (≥0.1 מ״מ)"],
                            range=["#0d9488", "#2563eb"],
                        ),
                    ),
                    tooltip=ui.tooltips(
                        "line_number:N weather_group:N p90_min:Q paired_n:Q sample_dates:Q"
                    ),
                )
                .properties(height=300)
            )
            st.altair_chart(
                grouped_chart, width="stretch", alt="משך מקטע באחוזון 90 לפי קו ותנאי משקעים"
            )
            st.caption(
                "תיאור הגרף: השוואת משך מקטע באחוזון 90 (P90, בדקות) לכל קו בין שעות עלייה יבשות "
                "לשעות עלייה גשומות. מדובר בקשר תצפיתי (Association) בלבד."
            )
        else:
            st.info(
                "אין מספיק ימים יבשים או גשומים משותפים עם נסיעות מזווגות לגרף פילוח מזג אוויר. "
                "תוצאת הבסיס לכל מזגי האוויר מוצגת למעלה."
            )

        if by_line:
            weather_table_rows = [
                {
                    "line_number": str(r.get("line_number") or r["line_key"]),
                    "dry_p90_min": r.get("dry_p90_min"),
                    "wet_p90_min": r.get("wet_p90_min"),
                    "p90_diff_min": r.get("p90_diff_min"),
                    "dry_pairs": r.get("dry_pairs"),
                    "wet_pairs": r.get("wet_pairs"),
                    "dry_dates": r.get("dry_dates"),
                    "wet_dates": r.get("wet_dates"),
                }
                for r in by_line
            ]
            ui.render_table(
                ui.to_numeric(pd.DataFrame(weather_table_rows)), key="route_compare_weather"
            )

    st.caption(
        f"נתוני משקעים: [{attribution['provider']}]({attribution['url']}) ברישיון "
        f"[{attribution['license']}]({attribution['license_url']}). "
        "כמות המשקעים השעתית מסווגת ליבש (< 0.1 מ״מ) ולגשום (≥ 0.1 מ״מ)."
    )


def _render_compare_expanders(result: dict) -> None:
    """Render methodology and data-quality/exclusions expanders."""
    thresholds = result.get("thresholds") or comparison.THRESHOLDS
    wb = result.get("weather_breakdown") or {}
    source_kind = wb.get("source_kind")
    mode_label = "תחזית" if source_kind == "forecast" else "היסטורי (ארכיון)"

    with st.expander("איך זה מחושב"):
        st.markdown(
            f"- **סוג החישוב:** {mode_label} לפי שעת הגעה מתוכננת לתחנת העלייה (שעון ישראל).\n"
            "- **ציון אמינות (0–100)** מחושב לפי הנוסחה "
            "`100 × שיעור התאמת הנסיעות × שיעור העמידה בזמנים בתחנת היעד` "
            f"(הגעה בזמן היא עד {abs(thresholds['on_time_min_delay_min']):.0f} דקות הקדמה "
            f"או עד {thresholds['on_time_max_delay_min']:.0f} דקות איחור). "
            "הציון מבוסס על ימים משותפים בלבד ואינו משתנה כשמשנים את העדפת הדירוג.\n"
            f"- **נסיעות ללא תיעוד ביצוע:** היעדר תצפית GPS ב־SIRI משמעו נסיעה מתוכננת ללא "
            f"תיעוד ביצוע, ואינו מהווה לבדו הוכחה לביטול.\n"
            f"- **מהם P50 ו־P90?** חציון (P50) משמעו שחצי מהנסיעות שנמדדו ארכו זמן זה או פחות; "
            f"אחוזון 90 (P90) משמעו שכ־9 מתוך 10 מקטעים שנמדדו ארכו זמן זה או פחות.\n"
            f"- **תנאי סף להצגת ציון האמינות:** לפחות {thresholds['min_shared_dates']} ימים "
            f"משותפים תקינים, לפחות {thresholds['min_planned']} נסיעות מתוכננות, לפחות "
            f"{thresholds['min_valid_destination']} תצפיות יעד תקינות, ולפחות "
            f"{int(thresholds['min_destination_coverage'] * 100)}% כיסוי יעד.\n"
            f"- **ספי מינימום למשך מקטע (P50 / P90):** לפחות {thresholds['min_valid_pairs']} "
            f"מקטעים מזווגים (מוצא + יעד) על פני {thresholds['min_shared_dates']} ימים ולפחות "
            f"{int(thresholds['min_pair_coverage'] * 100)}% שיעור זיווג.\n"
            f"- **סיווג משקעים:** יבש (< {thresholds['wet_threshold_mm']} מ״מ) מול גשום "
            f"(≥ {thresholds['wet_threshold_mm']} מ״מ)."
        )

    with st.expander("איכות נתונים ותאריכים שהוחרגו"):
        freshness = result.get("freshness") or {}
        shared_dates = result.get("shared_dates") or []
        excluded_dates = result.get("excluded_dates") or []
        excluded_loops = int(result.get("excluded_loop_rides") or 0)
        st.markdown(
            f"- **תאריך שירות אחרון במדגם:** {freshness.get('latest_service_date') or 'לא ידוע'} "
            f"(נכון ל־{freshness.get('as_of_date') or '—'})\n"
            f"- **ימים משותפים שנכללו ({len(shared_dates)}):** "
            f"{', '.join(shared_dates) if shared_dates else 'אין'}\n"
            f"- **נסיעות מעגליות דו-משמעיות שהוחרגו:** {excluded_loops}"
        )

        if excluded_dates:
            st.markdown("**תאריכים שהוחרגו וסיבות ההחרגה:**")
            for item in excluded_dates:
                reasons_he = ", ".join(
                    COMPARE_EXCLUSION_LABELS.get(r, r) for r in (item.get("reasons") or [])
                )
                st.markdown(f"- `{item['date']}` — {reasons_he or 'הוחרג'}")

        alternatives = result.get("alternatives") or []
        if alternatives:
            st.markdown("**פירוט תצפיות לפי קו:**")
            for alt_row in alternatives:
                cov_pct = alt_row.get("destination_coverage_pct")
                cov_str = f"{cov_pct:.1f}%" if cov_pct is not None else "—"
                st.markdown(
                    f"- **{_line_display_label(alt_row)}** (מזהה `{alt_row['line_key']}`): "
                    f"לפני סינון {alt_row.get('raw_planned', 0)} מתוכננות · "
                    f"בימים משותפים {alt_row.get('planned', 0)} מתוכננות / "
                    f"{alt_row.get('matched', 0)} תואמו / "
                    f"{alt_row.get('valid_destination', 0)} תצפיות יעד (כיסוי {cov_str}) / "
                    f"{alt_row.get('valid_pairs', 0)} מקטעים מזווגים"
                )

        if wb:
            w_pct = wb.get("weather_match_rate_pct")
            w_pct_str = f"{w_pct:.1f}%" if w_pct is not None else "—"
            w_status = wb.get("weather_status", "unavailable")
            st.markdown(
                f"- **כיסוי ועדכניות מזג אוויר:** סטטוס `{w_status}` · "
                f"התאמה {wb.get('matched_rides', 0)}/{wb.get('total_rides', 0)} ({w_pct_str}) · "
                f"עדכון אחרון: {wb.get('last_fetched_at') or 'לא זמין'}"
            )


def _render_comparison_result(
    result: dict, ui: CompareUIHelpers, stop_lookup: dict[int, dict] | None = None
) -> None:
    """Render a complete comparison payload from either the warehouse or a demo fixture."""
    if result.get("source") == "demo":
        stop_lookup = comparison_examples.DEMO_STOPS
        st.warning(
            "🧪 **נתוני הדגמה (Demo data)** — מוצג תרחיש הדגמה דטרמיניסטי שאינו מהמחסן המבצעי."
        )

    req = result.get("request") or {}
    eff = result.get("effective_dates") or {}
    origin_label = _stop_display_name(int(req["origin"]), stop_lookup) if req.get("origin") else ""
    dest_label = (
        _stop_display_name(int(req["destination"]), stop_lookup) if req.get("destination") else ""
    )
    hour = int(req.get("board_hour", 8))
    weekday_label = COMPARE_WEEKDAY_LABELS.get(req.get("weekday", "all"), req.get("weekday", "all"))
    if req.get("day_offset") == 1:
        weekday_label += " · עלייה ביום הבא"
    pref_label = COMPARE_PREFERENCE_LABELS.get(req.get("preference", "reliable"), "")
    weather_label = COMPARE_WEATHER_LABELS.get(req.get("weather", "all"), "")

    # Isolate mixed Hebrew, Latin and numeric runs so the origin stays on the right.
    st.markdown(f"**\u2068{origin_label}\u2069 ← \u2068{dest_label}\u2069**")
    st.caption(
        f"טווח תאריכים: {eff.get('history_from', '—')} עד {eff.get('history_to', '—')} · "
        f"{weekday_label} · שעת עלייה \u2066{hour:02d}:00–{hour:02d}:59\u2069 · "
        f"{pref_label} · {weather_label}"
    )

    warnings = result.get("warnings") or []
    if "stale_history" in warnings:
        latest = (result.get("freshness") or {}).get("latest_service_date")
        st.caption(
            f"הערת עדכניות: תאריך השירות האחרון הזמין הוא {latest or '—'}. "
            "הטווח שנבחר אינו משקף בהכרח את השירות הפעיל היום."
        )
    if "ambiguous_loop_excluded" in warnings:
        st.caption(
            f"הוחרגו {int(result.get('excluded_loop_rides') or 0)} נסיעות מעגליות דו-משמעיות."
        )

    _render_compare_recommendation(result, ui)
    _render_compare_table_and_duration_chart(result, ui)
    _render_compare_external_factors(result, ui)
    _render_compare_expanders(result)


def _render_demo_controls_and_result(
    fixture_name: str,
    operator: str | None,
    ui: CompareUIHelpers,
    *,
    initial_pref: str = "reliable",
    initial_weather: str = "all",
    auto_run: bool = False,
) -> None:
    """Render preference/weather controls and offline comparison result for a demo fixture."""
    pref_keys = list(COMPARE_PREFERENCE_LABELS.keys())
    weather_keys = list(COMPARE_WEATHER_LABELS.keys())

    with st.form("route_compare_demo_form"):
        col_pref, col_weather = st.columns(2)
        with col_pref:
            selected_pref = st.selectbox(
                "העדפת בחירה",
                pref_keys,
                index=pref_keys.index(initial_pref) if initial_pref in pref_keys else 0,
                format_func=lambda k: COMPARE_PREFERENCE_LABELS[k],
                key="route_compare_demo_pref",
            )
        with col_weather:
            selected_weather = st.selectbox(
                "תנאי מזג אוויר",
                weather_keys,
                index=weather_keys.index(initial_weather) if initial_weather in weather_keys else 0,
                format_func=lambda k: COMPARE_WEATHER_LABELS[k],
                key="route_compare_demo_weather",
            )
        submitted = st.form_submit_button("השווה קווים (הדגמה)", type="primary")

    req_payload = {
        "mode": "demo",
        "fixture": fixture_name,
        "preference": selected_pref,
        "weather": selected_weather,
    }
    if submitted:
        st.session_state["route_compare_request"] = req_payload
    elif auto_run and (
        st.session_state.get("route_compare_request") is None
        or st.session_state["route_compare_request"].get("fixture") != fixture_name
    ):
        st.session_state["route_compare_request"] = {
            "mode": "demo",
            "fixture": fixture_name,
            "preference": initial_pref,
            "weather": initial_weather,
        }

    active_req = st.session_state.get("route_compare_request")
    if (
        active_req
        and active_req.get("mode") == "demo"
        and active_req.get("fixture") == fixture_name
    ):
        try:
            result = load_comparison(
                0,
                0,
                None,
                "",
                "",
                "all",
                8,
                0,
                active_req["preference"],
                active_req["weather"],
                fixture=fixture_name,
                operator=operator,
            )
        except Exception as exc:
            st.error(f"שגיאה בטעינת תרחיש ההדגמה: {exc}")
            return
        _render_comparison_result(result, ui)


def _render_warehouse_focus(focus_req: dict, operator: str | None, ui: CompareUIHelpers) -> None:
    """Execute a validated warehouse focus link without requiring manual form clicks."""
    try:
        line_keys = focus_req.get("line_keys")
        if line_keys is not None and len(line_keys) == 2:
            result = load_comparison(
                focus_req["origin"],
                focus_req["destination"],
                (int(line_keys[0]), int(line_keys[1])),
                focus_req["history_from"],
                focus_req["history_to"],
                focus_req["weekday"],
                int(focus_req["board_hour"]),
                int(focus_req["day_offset"]),
                focus_req["preference"],
                focus_req["weather"],
                fixture=None,
                operator=operator,
                operator_key=focus_req.get("operator_key"),
            )
            _render_comparison_result(result, ui)
            return

        discovered = load_candidates(
            focus_req["origin"],
            focus_req["destination"],
            focus_req["history_from"],
            focus_req["history_to"],
            focus_req["weekday"],
            int(focus_req["board_hour"]),
            int(focus_req["day_offset"]),
            operator=operator,
            operator_key=focus_req.get("operator_key"),
        )
        candidates = discovered.get("candidates") or []
        if operator is not None:
            candidates = [c for c in candidates if c.get("operator_name") == operator]

        if len(candidates) == 2:
            pair_keys = (int(candidates[0]["line_key"]), int(candidates[1]["line_key"]))
            result = load_comparison(
                focus_req["origin"],
                focus_req["destination"],
                pair_keys,
                focus_req["history_from"],
                focus_req["history_to"],
                focus_req["weekday"],
                int(focus_req["board_hour"]),
                int(focus_req["day_offset"]),
                focus_req["preference"],
                focus_req["weather"],
                fixture=None,
                operator=operator,
                operator_key=focus_req.get("operator_key"),
            )
            _render_comparison_result(result, ui)
            return

        if len(candidates) == 1:
            st.warning(COMPARE_REASON_LABELS["single_option"])
            st.markdown(f"- {_format_candidate_option(candidates[0])}")
        elif not candidates:
            st.warning(COMPARE_REASON_LABELS["no_history"])
        else:
            st.info(COMPARE_REASON_LABELS["multiple_variants"])
            for cand in candidates:
                st.markdown(f"- {_format_candidate_option(cand)}")
    except comparison.ValidationError as exc:
        st.error(f"פרמטרים לא תקינים להשוואה: {exc}")
    except Exception as exc:
        st.error(f"שגיאה בטעינת נתוני ההשוואה מהמחסן: {exc}")


def render_compare(day: date, operator: str | None, *, ui: CompareUIHelpers) -> None:
    """Render the 6th tab: historical line comparison with gated reads and external weather."""
    st.subheader("השוואת קווים ישירים בין תחנות")
    if st.query_params.get("focus") != "1":
        st.caption(
            f"תאריך השירות בסרגל הצד ({day.isoformat()}) משמש כסוף טווח ההיסטוריה (כולל). "
            "מחוון מספר הקווים הבעייתיים בסרגל הצד משפיע על הדוחות האחרים בלבד."
        )
    if operator is not None:
        st.info(
            f"מסנן המפעיל בסרגל הצד פעיל (**{operator}**). "
            "ייתכן שקווים חלופיים של מפעילים אחרים אינם מוצגים בחיפוש."
        )

    # Invalidate downstream selections when sidebar date or operator changes.
    current_context = (day.isoformat(), operator)
    prev_context = st.session_state.get("route_compare_context")
    if prev_context is not None and prev_context != current_context:
        _clear_compare_state("context")
    st.session_state["route_compare_context"] = current_context

    # Handle focus / URL query parameters first (offline demo fixtures bypass all DB access).
    focus_mode, focus_payload, focus_error = _parse_compare_query_params(day)
    if focus_mode == "error":
        st.error(focus_error or "קישור ההשוואה אינו תקין.")
        return
    if focus_mode == "demo" and focus_payload is not None:
        _render_demo_controls_and_result(
            focus_payload["fixture"],
            operator,
            ui,
            initial_pref=focus_payload["preference"],
            initial_weather=focus_payload["weather"],
            auto_run=True,
        )
        return
    if focus_mode == "warehouse" and focus_payload is not None:
        _render_warehouse_focus(focus_payload, operator, ui)
        return

    # Optional source selector when demo mode is explicitly enabled on the server.
    selected_source = "warehouse"
    if comparison_examples.is_demo_enabled():
        source_options = list(COMPARE_SOURCE_LABELS.keys())
        selected_source = st.selectbox(
            "מקור הנתונים",
            source_options,
            index=0,
            format_func=lambda k: COMPARE_SOURCE_LABELS[k],
            key="route_compare_source",
        )
        prev_source = st.session_state.get("route_compare_prev_source")
        if prev_source is not None and prev_source != selected_source:
            _clear_compare_state("context")
        st.session_state["route_compare_prev_source"] = selected_source

    if selected_source != "warehouse":
        _render_demo_controls_and_result(selected_source, operator, ui, auto_run=False)
        return

    # -- Warehouse interactive mode (100% gated behind explicit user clicks/submits) --
    col_orig, col_dest = st.columns(2)
    with col_orig:
        st.markdown("**1. תחנת מוצא**")
        origin_query = st.text_input(
            "חיפוש לפי מק״ט תחנה, שם או עיר",
            placeholder="למשל: 21472 או עזריאלי",
            key="route_compare_origin_query",
        )
        if st.button("חפש תחנת מוצא", key="route_compare_origin_search_btn"):
            if not origin_query.strip():
                st.warning("יש להזין מק״ט, שם תחנה או עיר לחיפוש.")
            else:
                try:
                    st.session_state["route_compare_origin_results"] = load_stop_search(
                        origin_query.strip(), origin=None, limit=10
                    ).get("items", [])
                    _clear_compare_state("origin")
                except Exception as exc:
                    st.error(f"שגיאה בחיפוש תחנת מוצא: {exc}")

        origin_results: list[dict] = st.session_state.get("route_compare_origin_results") or []
        origin_stop: dict | None = None
        if origin_results:
            origin_stop = st.selectbox(
                "בחרו תחנת מוצא",
                origin_results,
                format_func=_format_stop_option,
                key="route_compare_origin_select",
            )
            prev_origin = st.session_state.get("route_compare_selected_origin")
            if prev_origin != origin_stop["stop_key"]:
                st.session_state["route_compare_selected_origin"] = origin_stop["stop_key"]
                _clear_compare_state("origin")

    with col_dest:
        st.markdown("**2. תחנת יעד (בהמשך המסלול)**")
        dest_query = st.text_input(
            "חיפוש תחנת יעד בהמשך הקו",
            placeholder="למשל: 20353 או ההגנה",
            disabled=origin_stop is None,
            key="route_compare_dest_query",
        )
        if (
            st.button(
                "חפש תחנת יעד",
                disabled=origin_stop is None,
                key="route_compare_dest_search_btn",
            )
            and origin_stop is not None
        ):
            try:
                st.session_state["route_compare_dest_results"] = load_stop_search(
                    dest_query.strip(), origin=int(origin_stop["stop_key"]), limit=10
                ).get("items", [])
                _clear_compare_state("destination")
            except Exception as exc:
                st.error(f"שגיאה בחיפוש תחנת יעד: {exc}")

        dest_results: list[dict] = st.session_state.get("route_compare_dest_results") or []
        dest_stop: dict | None = None
        if origin_stop is not None and dest_results:
            dest_stop = st.selectbox(
                "בחרו תחנת יעד",
                dest_results,
                format_func=_format_stop_option,
                key="route_compare_dest_select",
            )
            prev_dest = st.session_state.get("route_compare_selected_dest")
            if prev_dest != dest_stop["stop_key"]:
                st.session_state["route_compare_selected_dest"] = dest_stop["stop_key"]
                _clear_compare_state("destination")

    if origin_stop is None or dest_stop is None:
        st.info("חפשו תחנת מוצא ותחנת יעד בהמשך המסלול כדי לאתר קווים ישירים להשוואה.")
        return

    stop_lookup = {
        int(origin_stop["stop_key"]): origin_stop,
        int(dest_stop["stop_key"]): dest_stop,
    }

    st.markdown("**3. חלון זמן ואיתור קווים ישירים**")
    c_day, c_hour, c_days = st.columns(3)
    with c_day:
        weekday = st.selectbox(
            "יום בשבוע",
            list(COMPARE_WEEKDAY_LABELS.keys()),
            index=0,
            format_func=lambda k: COMPARE_WEEKDAY_LABELS[k],
            key="route_compare_weekday",
        )
    with c_hour:
        board_hour = st.selectbox(
            "שעת עלייה (שעון ישראל)",
            list(range(24)),
            index=8,
            format_func=lambda h: f"{h:02d}:00–{h:02d}:59",
            key="route_compare_board_hour",
        )
    with c_days:
        history_days = st.number_input(
            "חלון היסטוריה (ימים כולל תאריך הסיום)",
            min_value=1,
            max_value=comparison.MAX_HISTORY_DAYS,
            value=comparison.DEFAULT_HISTORY_DAYS,
            step=1,
            key="route_compare_days",
        )

    day_offset = int(
        st.checkbox(
            "עלייה אחרי חצות ביום שאחרי יום השירות",
            key="route_compare_after_midnight",
        )
    )
    history_from = (day - timedelta(days=int(history_days) - 1)).isoformat()
    history_to = day.isoformat()

    window_sig = (
        int(origin_stop["stop_key"]),
        int(dest_stop["stop_key"]),
        history_from,
        history_to,
        weekday,
        int(board_hour),
        day_offset,
    )
    if st.session_state.get("route_compare_window_sig") != window_sig:
        if st.session_state.get("route_compare_window_sig") is not None:
            _clear_compare_state("context")
        st.session_state["route_compare_window_sig"] = window_sig

    if st.button("מצא קווים משותפים", key="route_compare_discover_btn"):
        try:
            discovered = load_candidates(
                int(origin_stop["stop_key"]),
                int(dest_stop["stop_key"]),
                history_from,
                history_to,
                weekday,
                int(board_hour),
                day_offset,
                operator=operator,
            )
            st.session_state["route_compare_candidates"] = discovered
            st.session_state.pop("route_compare_request", None)
        except comparison.ValidationError as exc:
            st.error(f"פרמטרים לא תקינים: {exc}")
        except Exception as exc:
            st.error(f"שגיאה באיתור קווים משותפים: {exc}")

    discovered = st.session_state.get("route_compare_candidates")
    if discovered is None:
        return

    all_candidates = discovered.get("candidates") or []
    candidates = (
        [c for c in all_candidates if c.get("operator_name") == operator]
        if operator is not None
        else all_candidates
    )
    hidden_count = len(all_candidates) - len(candidates)
    if hidden_count > 0:
        st.caption(f"מסנן המפעיל ({operator}) הסתיר {hidden_count} חלופות של מפעילים אחרים.")

    if len(candidates) == 0:
        st.warning(COMPARE_REASON_LABELS["no_history"])
        return
    if len(candidates) == 1:
        st.warning(COMPARE_REASON_LABELS["single_option"])
        st.markdown(f"- {_format_candidate_option(candidates[0])}")
        return

    with st.form("route_compare_form"):
        col_l1, col_l2 = st.columns(2)
        with col_l1:
            line_a = st.selectbox(
                "קו ראשון",
                candidates,
                index=0,
                format_func=_format_candidate_option,
                key="route_compare_line_1",
            )
        with col_l2:
            line_b = st.selectbox(
                "קו שני",
                candidates,
                index=min(1, len(candidates) - 1),
                format_func=_format_candidate_option,
                key="route_compare_line_2",
            )
        col_pref, col_weather = st.columns(2)
        with col_pref:
            preference = st.selectbox(
                "העדפת בחירה",
                list(COMPARE_PREFERENCE_LABELS.keys()),
                index=0,
                format_func=lambda k: COMPARE_PREFERENCE_LABELS[k],
                key="route_compare_preference",
            )
        with col_weather:
            weather_filter = st.selectbox(
                "תנאי מזג אוויר",
                list(COMPARE_WEATHER_LABELS.keys()),
                index=0,
                format_func=lambda k: COMPARE_WEATHER_LABELS[k],
                key="route_compare_weather",
            )
        submitted = st.form_submit_button("השווה קווים", type="primary")

    if submitted:
        if line_a["line_key"] == line_b["line_key"]:
            st.error("יש לבחור שני קווים שונים להשוואה.")
            st.session_state.pop("route_compare_request", None)
        else:
            op_key = (
                int(line_a["operator_key"])
                if operator is not None and line_a.get("operator_key") == line_b.get("operator_key")
                else None
            )
            st.session_state["route_compare_request"] = {
                "mode": "warehouse",
                "origin": int(origin_stop["stop_key"]),
                "destination": int(dest_stop["stop_key"]),
                "line_keys": (int(line_a["line_key"]), int(line_b["line_key"])),
                "history_from": history_from,
                "history_to": history_to,
                "weekday": weekday,
                "board_hour": int(board_hour),
                "day_offset": day_offset,
                "preference": preference,
                "weather": weather_filter,
                "operator_key": op_key,
            }

    saved_req = st.session_state.get("route_compare_request")
    if saved_req and saved_req.get("mode") == "warehouse":
        try:
            result = load_comparison(
                saved_req["origin"],
                saved_req["destination"],
                saved_req["line_keys"],
                saved_req["history_from"],
                saved_req["history_to"],
                saved_req["weekday"],
                saved_req["board_hour"],
                saved_req["day_offset"],
                saved_req["preference"],
                saved_req["weather"],
                fixture=None,
                operator=operator,
                operator_key=saved_req.get("operator_key"),
            )
        except comparison.ValidationError as exc:
            st.error(f"פרמטרים לא תקינים להשוואה: {exc}")
            return
        except Exception as exc:
            st.error(f"שגיאה בטעינת נתוני ההשוואה: {exc}")
            return
        _render_comparison_result(result, ui, stop_lookup=stop_lookup)
