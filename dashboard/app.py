"""Streamlit dashboard for Israel Public Transit: Planned (GTFS) vs. Actual (SIRI).

Provides sidebar filters, daily KPI tiles, six analytical tabs (operators/lines, stop delays,
multi-day trends, hourly breakdown, live GPS + Spark Streaming, route comparison), and `?focus=1`
single-view embed mode. Self-contained (no imports from `common/`).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import altair as alt
import pandas as pd
import pydeck as pdk
import streamlit as st

from dashboard import comparison, comparison_examples, data

ALL_OPERATORS = "כל המפעילים"
ALL_LINES = "כל הקווים"
TAB_LABELS = {
    "operators": "📊 מפעילים וקווים בעייתיים",
    "stops": "🚏 איחורים ברמת התחנה",
    "trends": "📈 מגמות רב-יומיות",
    "hourly": "⏰ פילוח שעתי",
    "live": "🗺️ מפה חיה ו-Spark Streaming",
    "compare": "⚖️ השוואת קווים",
}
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
WEEKDAYS = ("שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת", "ראשון")
TABLE_LABELS = {
    "period_type": "סוג יום",
    "days": "ימים",
    "avg_daily_planned": "ממוצע נסיעות ליום",
    "date_str": "תאריך",
    "day_name": "יום",
    "day_type": "סוג יום",
    "hour": "שעה",
    "analyzed_lines": "קווים",
    "planned_rides": "מתוכננות",
    "executed_rides": "בוצעו",
    "missed_rides": "חסרות",
    "missed_pct": "נסיעות חסרות (%)",
    "avg_duration_delta_min": "חריגת משך (דק׳)",
    "stop_coverage_pct": "כיסוי תחנות (%)",
    "avg_stop_delay_min": "איחור תחנות (דק׳)",
    "stop_on_time_pct": "תחנות בזמן (%)",
    "stop_code": "מק״ט תחנה",
    "stop_name": "שם תחנה",
    "city": "עיר",
    "valid_delay_stops": "תצפיות",
    "avg_delay_min": "איחור ממוצע (דק׳)",
    "p90_delay_min": "איחור באחוזון 90 (דק׳)",
    "on_time_pct": "בזמן (%)",
    "late_5m_pct": "איחור מעל 5 דק׳ (%)",
    "route_name": "מסלול",
    "timestamp": "תחילת חלון",
    "window_end": "סוף חלון",
    "line_ref": "מזהה קו",
    "line_number": "מספר קו",
    "operator_name": "מפעיל",
    "pings": "דיווחים",
    "avg_speed_kmh": "מהירות ממוצעת (קמ״ש)",
    "stopped_pct": "דיווחים בעצירה (%)",
    "location": "מיקום ממוצע",
    "raw_planned": "מתוכננות (לפני סינון)",
    "planned": "מתוכננות",
    "matched": "תואמו (GPS)",
    "on_time": "בזמן",
    "valid_destination": "תצפיות יעד",
    "paired_n": "מקטעים מזווגים",
    "destination_coverage_pct": "כיסוי יעד (%)",
    "p50_min": "חציון P50 (דק׳)",
    "p90_min": "אחוזון 90 (דק׳)",
    "score": "ציון עקביות",
    "weather_group": "תנאי משקעים",
    "sample_dates": "ימי מדגם",
    "dry_p90_min": "P90 יבש (דק׳)",
    "wet_p90_min": "P90 גשום (דק׳)",
    "p90_diff_min": "הפרש גשום–יבש (דק׳)",
    "dry_pairs": "מקטעים (יבש)",
    "wet_pairs": "מקטעים (גשום)",
    "dry_dates": "ימים (יבש)",
    "wet_dates": "ימים (גשום)",
}
TABLE_FORMATS = {
    "hour": "%02d:00",
    "missed_pct": "%.2f%%",
    "avg_duration_delta_min": "%.1f",
    "avg_stop_delay_min": "%.1f",
    "stop_coverage_pct": "%.1f%%",
    "stop_on_time_pct": "%.1f%%",
    "avg_delay_min": "%.1f",
    "p90_delay_min": "%.1f",
    "on_time_pct": "%.1f%%",
    "late_5m_pct": "%.1f%%",
    "avg_speed_kmh": "%.1f",
    "stopped_pct": "%.1f%%",
    "destination_coverage_pct": "%.1f%%",
    "p50_min": "%.1f",
    "p90_min": "%.1f",
    "score": "%.0f",
    "dry_p90_min": "%.1f",
    "wet_p90_min": "%.1f",
    "p90_diff_min": "%+.1f",
}
NUMERIC_COLS = (TABLE_FORMATS.keys() - {"hour"}) | {"lat", "lon"}
DAILY_TABLE_COLS = [
    "date_str",
    "day_name",
    "day_type",
    "analyzed_lines",
    "planned_rides",
    "executed_rides",
    "missed_rides",
    "missed_pct",
    "avg_duration_delta_min",
    "stop_coverage_pct",
    "avg_stop_delay_min",
    "stop_on_time_pct",
]

# Hebrew UI needs RTL layout on text containers and sidebar, while charts, maps, DataFrames, and
# report tables stay LTR so axes, coordinates, and numeric columns render without visual inversion.
RTL_CSS = """
<style>
[data-testid="stAppViewContainer"],
[data-testid="stSidebar"],
[data-testid="stHeading"],
[data-testid="stMarkdown"],
[data-testid="stMarkdownContainer"],
[data-testid="stMarkdownContainer"] :is(p, ul, ol, li),
[data-testid="stExpanderDetails"],
.stCaption,
[data-testid="stCaptionContainer"],
[data-testid="stCaptionContainer"] p {
    direction: rtl !important;
    text-align: right !important;
}
[data-testid="stMarkdownContainer"] :is(ul, ol) {
    padding-left: 0 !important;
    padding-right: 1.5rem !important;
}
.stCaption,
[data-testid="stCaptionContainer"] {
    width: 100% !important;
    max-width: none !important;
}
[data-testid="stVegaLiteChart"],
[data-testid="stDeckGlJsonChart"],
[data-testid="stDataFrame"] {
    direction: ltr !important;
}
[data-testid="stMetricDelta"] > div {
    justify-content: flex-start;
}
[class*="st-key-report_"] table {
    direction: ltr !important;
}
[class*="st-key-report_"] :is(th, td),
[class*="st-key-report_"] :is(th, td) p {
    text-align: center !important;
    vertical-align: middle;
}
[class*="st-key-report_"] :is(th, td) {
    padding: 0.5rem 0.3rem;
}
.st-key-report_line_speeds td:nth-child(-n+2) p,
.st-key-report_daily td:first-child p {
    white-space: nowrap;
}
[class*="st-key-report_"] th,
[class*="st-key-report_"] th p {
    direction: rtl !important;
    font-weight: 600;
}
[class*="st-key-report_"] td p {
    direction: ltr !important;
    unicode-bidi: plaintext;
}
.st-key-report_lines td:nth-child(3) {
    max-width: 28rem;
    white-space: normal;
    overflow-wrap: anywhere;
}
</style>
"""

st.set_page_config(
    page_title="Israel Transit Monitor | GTFS vs SIRI", page_icon="🚌", layout="wide"
)

# -- Cached Data Loaders (60s TTL for Postgres DWH, 15s TTL for live ES) --

_DWH_QUERIES = {
    "operators": data.fetch_operator_ranking,
    "worst_lines": data.fetch_worst_lines,
    "hourly": data.fetch_hourly_breakdown,
    "stop_delays": data.fetch_stop_delays,
}


def _to_numeric(df: pd.DataFrame) -> pd.DataFrame:
    """Convert Postgres Decimal/string numeric columns present in `df` to floats."""
    for col in NUMERIC_COLS.intersection(df.columns):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


@st.cache_data(ttl=60)
def load_dates() -> list[date]:
    return data.fetch_available_dates()


@st.cache_data(ttl=60)
def load_kpis(service_date: date, operator: str | None) -> dict:
    return data.fetch_daily_kpis(service_date, operator)


@st.cache_data(ttl=60)
def load_dwh_table(name: str, *args) -> pd.DataFrame:
    return _to_numeric(pd.DataFrame(_DWH_QUERIES[name](*args)))


@st.cache_data(ttl=60)
def load_daily_trends(operator: str | None) -> pd.DataFrame:
    df = pd.DataFrame(data.fetch_daily_trends(operator))
    if df.empty:
        return df
    df["date_str"] = df["full_date"].astype(str)
    df["day_name"] = df["full_date"].map(lambda day: WEEKDAYS[day.weekday()])
    df["day_type"] = df["is_weekend"].map({True: "סוף שבוע", False: "יום חול"})
    return _to_numeric(df)


@st.cache_data(ttl=15)
def load_live_buses(operator: str | None) -> pd.DataFrame:
    return pd.DataFrame(data.fetch_live_buses(limit=500, operator_name=operator))


@st.cache_data(ttl=15)
def load_live_speeds() -> pd.DataFrame:
    df = pd.DataFrame(data.fetch_live_line_speeds(limit=50))
    if "location" in df:
        df["location"] = df["location"].map(data.line_location_url)
    return df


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


# -- Shared UI, Table, Chart & Map Components --


def _format_minutes(value: float | None) -> str:
    """Keep the minus sign on the left of negative values in Hebrew text."""
    return f"\u200e{float(value):.1f}\u200e דק'" if value is not None else "N/A"


def _metric_row(*items) -> None:
    """Render a row of metric tiles; each item is `(label, value[, delta, delta_color])`."""
    for col, (label, value, *extra) in zip(st.columns(len(items)), items, strict=True):
        if extra:
            col.metric(label, value, delta=extra[0], delta_color=extra[1])
        else:
            col.metric(label, value)


def render_kpis(kpis: dict) -> None:
    """Render the 4 top-level daily KPI tiles."""
    planned = int(kpis.get("planned_rides") or 0)
    executed = int(kpis.get("executed_rides") or 0)
    missed = int(kpis.get("missed_rides") or 0)
    missed_pct = float(kpis.get("missed_pct") or 0.0)
    _metric_row(
        ("נסיעות מתוכננות (GTFS)", f"{planned:,}"),
        ("נסיעות שבוצעו (SIRI)", f"{executed:,}"),
        ("נסיעות חסרות", f"{missed:,}", f"{missed_pct:.2f}%", "inverse"),
        ("חריגת משך נסיעה ממוצעת", _format_minutes(kpis.get("avg_duration_delta_min"))),
    )


@st.dialog("מיון, חיפוש והורדה", width="large")
def show_table_tools(df: pd.DataFrame) -> None:
    """Open an interactive sortable/searchable/exportable DataFrame dialog for a report table."""
    column_config = {
        TABLE_LABELS[field]: st.column_config.NumberColumn(format=fmt)
        for field, fmt in TABLE_FORMATS.items()
        if field in df
    }
    if "location" in df:
        column_config[TABLE_LABELS["location"]] = st.column_config.LinkColumn(
            help="קו רוחב וקו אורך ממוצעים בחמש הדקות האלה. לחצו לפתיחה במפות Google.",
            display_text=r".*query=(.*)",
            width="medium",
        )
    st.dataframe(df.rename(columns=TABLE_LABELS), hide_index=True, column_config=column_config)


def format_table_cell(field: str, value) -> str:
    """Format a single report table cell for clean RTL/Hebrew static display."""
    if pd.isna(value):
        return "—"
    if field == "location":
        return f"[{value.partition('query=')[2]}]({value})"
    if field == "route_name":
        return str(value).replace("<->", " ↔ ")
    if field in TABLE_FORMATS:
        return TABLE_FORMATS[field] % value
    return str(value)


def render_report_table(df: pd.DataFrame, *, key: str) -> None:
    """Center the report headers while keeping typed values for sorting and export."""
    table = {
        TABLE_LABELS.get(field, field): [format_table_cell(field, value) for value in column]
        for field, column in df.items()
    }
    with st.container(key=f"report_{key}"):
        st.table(table, hide_index=True, height=400 if len(df) > 10 else "content")
        if st.button("מיון, חיפוש והורדה", icon=":material/table_view:", key=f"tools_{key}"):
            show_table_tools(df)


def _tooltips(fields: str) -> list[alt.Tooltip]:
    """Build Altair tooltips using Hebrew titles and formats from `TABLE_LABELS`/`TABLE_FORMATS`."""
    items = []
    for spec in fields.split():
        field, _, kind = spec.partition(":")
        fmt = TABLE_FORMATS[field].strip("%") if field in TABLE_FORMATS else ","
        kwargs = {"format": fmt} if kind == "Q" else {}
        items.append(alt.Tooltip(spec, title=TABLE_LABELS.get(field, field), **kwargs))
    return items


def _bar_chart(
    df: pd.DataFrame,
    x: tuple[str, str],
    y: tuple[str, str],
    tooltips: str,
    *,
    height: int,
    label_limit: int = 200,
) -> None:
    """Render a horizontal red-gradient Altair bar chart sorted descending by `x`."""
    x_field, x_title = x
    y_field, y_title = y
    chart = (
        alt.Chart(df)
        .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
        .encode(
            x=alt.X(x_field, title=x_title),
            y=alt.Y(y_field, sort="-x", title=y_title, axis=alt.Axis(labelLimit=label_limit)),
            color=alt.Color(x_field, scale=alt.Scale(scheme="reds"), legend=None),
            tooltip=_tooltips(tooltips),
        )
        .properties(height=height)
    )
    st.altair_chart(chart, width="stretch")


def _series_chart(
    df: pd.DataFrame,
    x: tuple[str, str],
    y: tuple[str, str],
    tooltips: str,
    *,
    kind: str = "line",
    color: str | alt.Color = "#ef4444",
    height: int = 300,
    point_size: int | None = None,
) -> None:
    """Render an Altair bar or line chart over an ordinal time/category axis."""
    x_field, x_title = x
    y_field, y_title = y
    base = alt.Chart(df)
    if kind == "bar":
        mark_kwargs = (
            {"cornerRadiusTopLeft": 4, "cornerRadiusTopRight": 4}
            if isinstance(color, alt.Color)
            else {"color": color}
        )
        chart = base.mark_bar(**mark_kwargs)
    else:
        point = alt.OverlayMarkDef(size=point_size) if point_size else True
        chart = base.mark_line(point=point, color=color)

    enc = {
        "x": alt.X(x_field, title=x_title),
        "y": alt.Y(y_field, title=y_title),
        "tooltip": _tooltips(tooltips),
    }
    if isinstance(color, alt.Color):
        enc["color"] = color
    st.altair_chart(chart.encode(**enc).properties(height=height), width="stretch")


def _render_map(
    df: pd.DataFrame, *, zoom: float, tooltip_html: str, description: str, **layer_options
) -> None:
    """Center the map on the visible points and show their details in Hebrew."""
    layer = pdk.Layer(
        "ScatterplotLayer",
        data=df,
        get_position="[lon, lat]",
        get_fill_color="color",
        pickable=True,
        **layer_options,
    )
    view = pdk.ViewState(
        latitude=float(df["lat"].mean()), longitude=float(df["lon"].mean()), zoom=zoom
    )
    tooltip = {
        "html": f"<div dir='rtl'>{tooltip_html}</div>",
        "style": {"backgroundColor": "#1e293b", "color": "white"},
    }
    st.pydeck_chart(
        pdk.Deck(layers=[layer], initial_view_state=view, tooltip=tooltip), alt=description
    )


# -- Tab Views --


def render_operators_and_lines(ops_df: pd.DataFrame, worst_df: pd.DataFrame) -> None:
    """Render operator missed-ride ranking and the worst-performing lines table."""
    st.subheader("דירוג מפעילים לפי אחוז נסיעות חסרות")
    if ops_df.empty:
        st.info("אין נתוני מפעילים לתאריך זה.")
    else:
        _bar_chart(
            ops_df,
            ("missed_pct:Q", "אחוז נסיעות חסרות (%)"),
            ("operator_name:N", "מפעיל"),
            "operator_name:N planned_rides:Q missed_rides:Q missed_pct:Q avg_duration_delta_min:Q",
            height=max(260, len(ops_df) * 34),
        )
        render_report_table(ops_df, key="operators")

    st.divider()
    st.subheader("הקווים הבעייתיים ביותר (לפחות 5 נסיעות מתוכננות)")
    if worst_df.empty:
        st.info("אין קווים העומדים בסף הסינון לתאריך זה.")
    else:
        render_report_table(worst_df, key="lines")


def render_hourly(hourly_df: pd.DataFrame) -> None:
    """Render hourly missed-ride % bar chart, duration delta line chart, and summary table."""
    st.subheader("פילוח שעתי — נסיעות חסרות וחריגת משך נסיעה")
    if hourly_df.empty:
        st.info("אין נתונים שעתיים לתאריך זה.")
        return

    col_left, col_right = st.columns(2)
    with col_left:
        st.markdown("**אחוז אי-ביצוע לפי שעה**")
        _series_chart(
            hourly_df,
            ("hour:O", "שעת יציאה מתוכננת (שעון ישראל)"),
            ("missed_pct:Q", "אחוז נסיעות חסרות (%)"),
            "hour:O planned_rides:Q missed_rides:Q missed_pct:Q",
            kind="bar",
            height=320,
        )
    with col_right:
        st.markdown("**חריגת משך נסיעה ממוצעת (בפועל פחות תכנון)**")
        _series_chart(
            hourly_df.dropna(subset=["avg_duration_delta_min"]),
            ("hour:O", "שעת יציאה מתוכננת (שעון ישראל)"),
            ("avg_duration_delta_min:Q", "חריגת משך ממוצעת (דקות)"),
            "hour:O avg_duration_delta_min:Q",
            color="#2563eb",
            height=320,
        )
    render_report_table(hourly_df, key="hourly")


def render_live_tab(operator: str | None) -> None:
    """Render the live bus GPS map and 5-minute Spark Streaming line speed table."""
    st.subheader("מפת אוטובוסים חיה")
    buses_df = load_live_buses(operator)
    if buses_df.empty:
        st.warning("לא נמצאו נקודות GPS חיות ב-Elasticsearch. ודא ש-bus-producer ו-es-sink רצים.")
    else:
        status_counts = buses_df["traffic_status"].value_counts()
        _metric_row(
            ("אוטובוסים ייחודיים במפה", f"{len(buses_df):,}"),
            ("זורם", int(status_counts.get("FLOWING", 0))),
            ("עמוס", int(status_counts.get("CONGESTED", 0))),
            ("עומד", int(status_counts.get("STOPPED", 0))),
        )
        _render_map(
            buses_df,
            zoom=8.5,
            description="מיקומי אוטובוסים לפי מצב התנועה",
            get_radius=250,
            radius_min_pixels=5,
            radius_max_pixels=14,
            tooltip_html=(
                "<b>מפעיל:</b> {operator_name}<br/><b>קו:</b> {line_number}<br/>"
                '<b>מהירות:</b> {velocity_kmh} קמ"ש ({traffic_status})<br/>'
                "<b>מסלול:</b> {route_name}"
            ),
        )

    st.divider()
    st.subheader("מדדי מהירות בחלונות של 5 דקות")
    speeds_df = load_live_speeds()
    if speeds_df.empty:
        st.info(f"עדיין אין חלונות 5 דקות ב-{data.LINE_SPEED_INDEX}.")
    else:
        render_report_table(speeds_df, key="line_speeds")


def render_stop_delays(stops_df: pd.DataFrame, top_n: int) -> None:
    """Render stop-level arrival delay KPIs, map, top-stops bar chart, and detail table."""
    st.subheader("איחורי הגעה ברמת התחנה")
    if stops_df.empty:
        st.info("אין נתוני איחור תחנות לתאריך או למפעיל שנבחרו (סף מינימום: 5 תצפיות GPS לתחנה).")
        return

    line_options = [ALL_LINES, *sorted(stops_df["line_number"].dropna().astype(str).unique())]
    requested_line = st.query_params.get("line")
    selected_line = st.selectbox(
        "סינון לפי קו (אופציונלי)",
        line_options,
        index=line_options.index(requested_line) if requested_line in line_options else 0,
    )
    filtered = (
        stops_df
        if selected_line == ALL_LINES
        else stops_df[stops_df["line_number"].astype(str) == selected_line]
    )

    records = filtered.to_dict(orient="records")
    avg_delay = data.weighted_mean(records, "avg_delay_min", "valid_delay_stops") or 0.0
    avg_p90 = data.weighted_mean(records, "p90_delay_min", "valid_delay_stops") or 0.0
    avg_otp = data.weighted_mean(records, "on_time_pct", "valid_delay_stops") or 0.0
    _metric_row(
        ("תחנות מנותחות (קו × תחנה)", f"{len(filtered):,}"),
        ("איחור הגעה ממוצע", _format_minutes(avg_delay)),
        ("איחור P90 ממוצע", _format_minutes(avg_p90)),
        ("עמידה בזמנים (עד 5 דק')", f"{avg_otp:.1f}%"),
    )

    st.caption(
        "מקרא צבעים במפה: 🟢 עד 5 דק' (בזמן) · "
        "🟠 5–15 דק' (איחור בינוני) · 🔴 מעל 15 דק' (איחור חמור)"
    )
    map_rows = data.prepare_stop_map_rows(records)
    if map_rows:
        _render_map(
            pd.DataFrame(map_rows),
            zoom=10.0,
            description="תחנות לפי איחור ההגעה הממוצע",
            get_radius="radius",
            radius_min_pixels=6,
            radius_max_pixels=18,
            opacity=0.85,
            stroked=True,
            get_line_color=[255, 255, 255],
            line_width_min_pixels=1,
            tooltip_html=(
                "<b>{stop_name}</b> ({city}) · מק״ט {stop_code}<br/>"
                "<b>מפעיל:</b> {operator_name} | <b>קו:</b> {line_number}<br/>"
                "<b>איחור ממוצע:</b> {avg_delay_min} דק' (P90: {p90_delay_min} דק')<br/>"
                "<b>עמידה בזמנים:</b> {on_time_pct}% ({valid_delay_stops} תצפיות)"
            ),
        )

    st.divider()
    st.subheader(f"דירוג {min(top_n, len(filtered))} התחנות בעלות האיחור הממוצע הגבוה ביותר")
    top_df = filtered.head(top_n).copy()
    top_df["stop_label"] = [
        f"קו {r['line_number']} · {r['stop_name']} ({r['stop_code']})" for r in records[:top_n]
    ]
    _bar_chart(
        top_df,
        ("avg_delay_min:Q", "איחור הגעה ממוצע (דקות)"),
        ("stop_label:N", "קו ותחנה"),
        (
            "operator_name:N line_number:N stop_name:N city:N "
            "avg_delay_min:Q p90_delay_min:Q on_time_pct:Q valid_delay_stops:Q"
        ),
        height=max(280, len(top_df) * 28),
        label_limit=280,
    )
    stop_table = filtered.drop(
        columns=["route_name", "lat", "lon", "planned_stops", "observed_stops"], errors="ignore"
    )
    render_report_table(stop_table, key="stops")


def render_weekly_trends(trends_df: pd.DataFrame) -> None:
    """Render multi-day KPIs, trend charts, weekday-vs-weekend summary, and daily table."""
    st.subheader("מגמות רב-יומיות והשוואת ימי חול מול סוף שבוע")
    if trends_df.empty:
        st.info("אין נתונים היסטוריים להצגה.")
        return
    if len(trends_df) < 2:
        st.info("נטען כרגע יום שירות אחד בלבד. עם סיום ה-Backfill ב-Airflow יופיעו כאן קווי מגמה.")

    trend_rows = trends_df.to_dict(orient="records")
    total_planned = int(trends_df["planned_rides"].sum())
    total_missed = int(trends_df["missed_rides"].sum())
    overall_missed_pct = (100.0 * total_missed / total_planned) if total_planned else 0.0
    avg_stop_delay = data.weighted_mean(trend_rows, "avg_stop_delay_min", "valid_delay_stops")
    _metric_row(
        ("ימי שירות ב-DWH", f"{len(trends_df)}"),
        ("סה״כ נסיעות מתוכננות", f"{total_planned:,}"),
        ("אחוז נסיעות חסרות (מצטבר)", f"{overall_missed_pct:.2f}%"),
        ("ממוצע איחור תחנות", _format_minutes(avg_stop_delay)),
    )

    incomplete = trends_df.loc[
        trends_df["valid_delay_stops"].fillna(0).gt(0) & ~trends_df["stop_data_complete"],
        "date_str",
    ].tolist()
    if incomplete:
        st.caption(
            f"כיסוי התחנות של {', '.join(incomplete)} נמוך מ־{data.STOP_COVERAGE_MIN_RATIO:.0%} "
            "מהיום הטיפוסי (הנתונים עדיין בעיבוד ב־OpenBus), ולכן הוא אינו נכלל בממוצעי "
            "האיחור. הריצו את היום מחדש בעוד יומיים.",
            text_alignment="center",
        )
    if int(trends_df["lines_all_days"].max()) > int(trends_df["analyzed_lines"].max()):
        st.caption(
            "בכל יום נותחה קבוצת קווים אחרת (הקווים העמוסים של אותו יום), ולכן ההשוואה בין "
            "ימים היא בקירוב. לקבוצת קווים קבועה הגדירו BATCH_LINE_REFS.",
            text_alignment="center",
        )

    col_left, col_right = st.columns(2)
    with col_left:
        st.markdown("**מגמת אחוז נסיעות חסרות לאורך זמן**")
        _series_chart(
            trends_df,
            ("date_str:O", "תאריך שירות"),
            ("missed_pct:Q", "אחוז נסיעות חסרות (%)"),
            "date_str:N day_name:N planned_rides:Q missed_rides:Q missed_pct:Q",
            point_size=70,
        )
    with col_right:
        st.markdown("**מגמת איחור הגעה ממוצע ברמת התחנה**")
        delay_df = trends_df.dropna(subset=["avg_stop_delay_min"])
        if delay_df.empty:
            st.info("אין עדיין נתוני איחור תחנות לגרף המגמה.")
        else:
            _series_chart(
                delay_df,
                ("date_str:O", "תאריך שירות"),
                ("avg_stop_delay_min:Q", "איחור הגעה ממוצע לתחנה (דק')"),
                "date_str:N day_name:N avg_stop_delay_min:Q stop_on_time_pct:Q valid_delay_stops:Q",
                color="#f59e0b",
                point_size=70,
            )

    st.markdown("**היקף נסיעות מתוכננות לפי יום (ימי חול מול סוף שבוע)**")
    _series_chart(
        trends_df,
        ("date_str:O", "תאריך שירות"),
        ("planned_rides:Q", "נסיעות מתוכננות"),
        "date_str:N day_name:N day_type:N planned_rides:Q executed_rides:Q",
        kind="bar",
        height=250,
        color=alt.Color(
            "day_type:N",
            title="סוג יום",
            scale=alt.Scale(domain=["יום חול", "סוף שבוע"], range=["#2563eb", "#94a3b8"]),
        ),
    )

    summary_rows = data.summarize_weekday_vs_weekend(trend_rows)
    if summary_rows:
        st.subheader("השוואת ימי חול מול סוף שבוע")
        render_report_table(pd.DataFrame(summary_rows), key="comparison")

    st.subheader("טבלת סיכום יומית")
    render_report_table(trends_df[DAILY_TABLE_COLS], key="daily")


# -- Route Comparison Tab --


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


def _render_compare_recommendation(result: dict) -> None:
    """Render the winner/tie/missing-evidence headline, trade-off, and 4 KPI tiles."""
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
        tradeoff = result.get("tradeoff")
        if tradeoff and tradeoff.get("code") == "faster_typical":
            other = by_key.get(tradeoff["line_key"], runner_up)
            other_label = _line_display_label(other) if other else "הקו החלופי"
            headline_parts.append(f"{other_label} מהיר יותר בדרך כלל ב־{tradeoff['minutes']} דק׳.")
        elif tradeoff and tradeoff.get("code") == "more_consistent":
            other = by_key.get(tradeoff["line_key"], runner_up)
            other_label = _line_display_label(other) if other else "הקו החלופי"
            headline_parts.append(f"{other_label} עקבי יותר ב־{tradeoff['points']} נקודות.")

        p90_adv = result.get("p90_advantage")
        if p90_adv:
            p90_line = by_key.get(p90_adv["line_key"])
            if p90_line:
                headline_parts.append(
                    f"ל{_line_display_label(p90_line)} יתרון של {p90_adv['minutes']} דק׳ ב־P90."
                )

        st.success(" ".join(headline_parts))
        if result.get("close_margin") and runner_up and winner.get("score_raw") is not None:
            st.caption(
                f"הפער צמוד מאוד ({winner['score_raw']:.1f} מול {runner_up['score_raw']:.1f} "
                "לפני עיגול)."
            )

        score_text = (
            f"\u2066{winner['score']} / 100\u2069" if winner.get("score") is not None else "—"
        )
        _metric_row(
            ("הקו המועדף", winner_label),
            ("ציון עקביות", score_text),
            ("משך מקטע טיפוסי (P50)", _format_minutes(winner.get("p50_min"))),
            ("משך מקטע P90", _format_minutes(winner.get("p90_min"))),
        )
    elif status == "tie":
        names = " ו־".join(_line_display_label(a) for a in alternatives[:2])
        st.info(
            f"שוויון בין {names} לפי העדפת הבחירה ({COMPARE_PREFERENCE_LABELS.get(preference)})."
        )
        first = alternatives[0] if alternatives else {}
        score_text = (
            f"\u2066{first['score']} / 100\u2069" if first.get("score") is not None else "—"
        )
        _metric_row(
            ("תוצאת ההשוואה", "שוויון"),
            ("ציון עקביות", score_text),
            ("משך מקטע טיפוסי (P50)", _format_minutes(first.get("p50_min"))),
            ("משך מקטע P90", _format_minutes(first.get("p90_min"))),
        )
    else:
        status_titles = {
            "insufficient_evidence": "אין מספיק נתונים כדי להמליץ על קו",
            "no_history": "לא נמצאה היסטוריית נסיעות עבור הבחירה הנוכחית",
            "single_option": "נמצא קו ישיר אחד בלבד — אין שני קווים להשוואה",
            "choose_variant": "יש לבחור במפורש שני מזהי קו להשוואה",
        }
        st.warning(status_titles.get(status, "לא ניתן להפיק המלצה כרגע"))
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
        _metric_row(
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
                f" · ציון {fb_winner['score']}/100" if fb_winner.get("score") is not None else ""
            )
            st.markdown(
                f"**תוצאת בסיס (כל מזגי האוויר):** {_line_display_label(fb_winner)}"
                f"{score_part} · P50 {_format_minutes(fb_winner.get('p50_min'))} · "
                f"P90 {_format_minutes(fb_winner.get('p90_min'))} "
                f"({len(fallback.get('shared_dates') or [])} ימים משותפים)"
            )
        elif fallback.get("status") == "tie":
            st.markdown("**תוצאת בסיס (כל מזגי האוויר):** שוויון בין הקווים.")
        else:
            st.caption("גם בכל מזגי האוויר יחד אין כרגע מספיק תצפיות להמלצה.")


def _render_compare_table_and_duration_chart(result: dict) -> None:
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
    results_df = _to_numeric(pd.DataFrame(rows))
    st.subheader("טבלת השוואת מדדים")
    render_report_table(results_df, key="route_compare_results")

    duration_df = results_df.dropna(subset=["p50_min", "p90_min"], how="all")
    if not duration_df.empty:
        col_left, col_right = st.columns(2)
        with col_left:
            p50_df = duration_df.dropna(subset=["p50_min"])
            if not p50_df.empty:
                st.markdown("**משך מקטע טיפוסי (P50) לפי קו**")
                _series_chart(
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
                _series_chart(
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


def _render_compare_external_factors(result: dict) -> None:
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
                    tooltip=_tooltips(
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
            render_report_table(
                _to_numeric(pd.DataFrame(weather_table_rows)), key="route_compare_weather"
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
            f"- **ציון עקביות (0–100):** `100 × שיעור התאמת נסיעות × עמידה בזמנים בתחנת היעד` "
            f"(הגעה בזמן מוגדרת כאיחור שבין {thresholds['on_time_min_delay_min']:+.0f} "
            f"ל־{thresholds['on_time_max_delay_min']:+.0f} דקות). הציון מחושב על אותם ימים "
            f"משותפים בלבד ואינו משתנה כשמשנים את העדפת הדירוג.\n"
            f"- **מהו P90?** אחוזון 90 משמעו שכ־9 מתוך 10 מקטעים שנמדדו ארכו זמן זה או פחות.\n"
            f"- **ספי מינימום לדירוג עקביות:** לפחות {thresholds['min_shared_dates']} ימים "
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


def _render_comparison_result(result: dict, stop_lookup: dict[int, dict] | None = None) -> None:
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

    _render_compare_recommendation(result)
    _render_compare_table_and_duration_chart(result)
    _render_compare_external_factors(result)
    _render_compare_expanders(result)


def _render_demo_controls_and_result(
    fixture_name: str,
    operator: str | None,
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
        _render_comparison_result(result)


def _render_warehouse_focus(focus_req: dict, operator: str | None) -> None:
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
            _render_comparison_result(result)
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
            _render_comparison_result(result)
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


def render_compare(day: date, operator: str | None) -> None:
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
            initial_pref=focus_payload["preference"],
            initial_weather=focus_payload["weather"],
            auto_run=True,
        )
        return
    if focus_mode == "warehouse" and focus_payload is not None:
        _render_warehouse_focus(focus_payload, operator)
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
        _render_demo_controls_and_result(selected_source, operator, auto_run=False)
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
        _render_comparison_result(result, stop_lookup=stop_lookup)


# -- App Entrypoint & Routing --


def render_view(view: str, day: date, operator: str | None, top_n: int) -> None:
    """Use the same reports in the full dashboard and in single-view embeds."""
    if view == "operators":
        render_operators_and_lines(
            load_dwh_table("operators", day), load_dwh_table("worst_lines", day, operator, top_n)
        )
    elif view == "stops":
        render_stop_delays(load_dwh_table("stop_delays", day, operator), top_n)
    elif view == "trends":
        render_weekly_trends(load_daily_trends(operator))
    elif view == "hourly":
        render_hourly(load_dwh_table("hourly", day, operator))
    elif view == "live":
        render_live_tab(operator)
    elif view == "compare":
        render_compare(day, operator)


def _render_sidebar(requested_date: str | None) -> tuple[date, str | None, int] | None:
    """Render sidebar filters and return `(selected_date, selected_operator, top_n)` or None."""
    with st.sidebar:
        st.header("סינון וניהול")
        if st.button("🔄 רענן נתונים", width="stretch"):
            st.cache_data.clear()

        try:
            dates = load_dates()
        except Exception as exc:
            st.error(f"שגיאה בהתחברות ל-PostgreSQL (analyst_ro): {exc}")
            return None

        if not dates:
            st.warning("עדיין אין נתונים ב-dwh.agg_line_daily. המתן לסיום הריצה של Airflow.")
            return None

        date_index = next((i for i, d in enumerate(dates) if str(d) == requested_date), 0)
        selected_date = st.selectbox("תאריך שירות", dates, index=date_index)

        ops_df = load_dwh_table("operators", selected_date)
        operator_options = [ALL_OPERATORS, *sorted(ops_df["operator_name"].dropna().tolist())]
        selected_op_label = st.selectbox("סינון לפי מפעיל", operator_options, index=0)
        selected_op = None if selected_op_label == ALL_OPERATORS else selected_op_label
        top_n = st.slider("מספר קווים בעייתיים להצגה", min_value=5, max_value=30, value=15)

        st.divider()
        st.caption("🔒 מחובר ל-PostgreSQL כמשתמש `analyst_ro` (קריאה בלבד על סכימת `dwh`).")

    return selected_date, selected_op, top_n


def main() -> None:
    st.markdown(RTL_CSS, unsafe_allow_html=True)
    view = st.query_params.get("view")
    requested_date = st.query_params.get("date")
    if st.query_params.get("focus") == "1" and view in TAB_LABELS:
        # Hide the Streamlit toolbar: with reduced top padding it covers the view's heading.
        st.markdown(
            "<style>"
            '[data-testid="stHeader"] {display: none}'
            '[data-testid="stMainBlockContainer"] {padding: 1rem 1.5rem 2rem}'
            "</style>",
            unsafe_allow_html=True,
        )
        try:
            day = date.fromisoformat(requested_date) if requested_date else date.today()
            if view == "compare" and not requested_date:
                day = datetime.now(comparison.ISRAEL_TZ).date() - timedelta(days=1)
        except ValueError:
            st.error("תאריך השירות בקישור אינו תקין.")
            return
        render_view(view, day, None, 15)
        return

    st.title("🚌 ניטור תחבורה ציבורית בישראל — תכנון (GTFS) מול ביצוע (SIRI)")

    sidebar_selection = _render_sidebar(requested_date)
    if sidebar_selection is None:
        return
    selected_date, selected_op, top_n = sidebar_selection

    render_kpis(load_kpis(selected_date, selected_op))

    tabs = st.tabs(list(TAB_LABELS.values()), default=TAB_LABELS.get(view))
    for name, tab in zip(TAB_LABELS, tabs, strict=True):
        with tab:
            render_view(name, selected_date, selected_op, top_n)


if __name__ == "__main__":
    main()
