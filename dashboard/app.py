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

from dashboard import compare_ui, data

ALL_OPERATORS = "כל המפעילים"
ALL_LINES = "כל הקווים"
STOP_DISPLAY_LIMIT = 300
TAB_LABELS = {
    "operators": "📊 מפעילים וקווים בעייתיים",
    "stops": "🚏 איחורים ברמת התחנה",
    "trends": "📈 מגמות רב-יומיות",
    "hourly": "⏰ פילוח שעתי",
    "live": "🗺️ מפה חיה ו-Spark Streaming",
    "compare": "⚖️ השוואת קווים",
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
    "executed_rides": "תואמו (GPS)",
    "missed_rides": "ללא תיעוד ביצוע",
    "missed_pct": "ללא תיעוד ביצוע (%)",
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
    "score": "ציון אמינות",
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


# -- Shared UI, Table, Chart & Map Components --


def _format_minutes(value: float | None, *, missing: str = "—") -> str:
    """Keep the minus sign on the left of negative values in Hebrew text."""
    if value is None or pd.isna(value):
        return missing
    return f"\u200e{float(value):.1f}\u200e דק'"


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
        ("נסיעות שתועדו (SIRI)", f"{executed:,}"),
        ("נסיעות ללא תיעוד ביצוע", f"{missed:,}", f"{missed_pct:.2f}%", "inverse"),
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
    """Render operator unmatched-ride ranking and the worst-performing lines table."""
    st.subheader("דירוג מפעילים לפי אחוז נסיעות ללא תיעוד ביצוע")
    st.caption(
        "נסיעות מתוכננות ללא התאמת GPS ב־SIRI (היעדר תיעוד ביצוע אינו מהווה לבדו הוכחה לביטול)."
    )
    if ops_df.empty:
        st.info("אין נתוני מפעילים לתאריך זה.")
    else:
        _bar_chart(
            ops_df,
            ("missed_pct:Q", "אחוז נסיעות ללא תיעוד ביצוע (%)"),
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
    """Render hourly unmatched-ride % bar chart, duration delta line chart, and summary table."""
    st.subheader("פילוח שעתי — נסיעות ללא תיעוד ביצוע וחריגת משך נסיעה")
    if hourly_df.empty:
        st.info("אין נתונים שעתיים לתאריך זה.")
        return

    col_left, col_right = st.columns(2)
    with col_left:
        st.markdown("**אחוז נסיעות ללא תיעוד ביצוע לפי שעה**")
        _series_chart(
            hourly_df,
            ("hour:O", "שעת יציאה מתוכננת (שעון ישראל)"),
            ("missed_pct:Q", "אחוז נסיעות ללא תיעוד ביצוע (%)"),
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
    """Render the recent bus GPS sample map and 5-minute Spark Streaming line speed table."""
    st.subheader("מפת אוטובוסים — מדגם אחרון")
    st.caption(
        "מדגם אחרון של דיווחי GPS (המפיק דוגם חלונות עם השהיה ומוגבלים בכמות, "
        "ולא תמונת מצב מלאה בזמן אמת)."
    )
    buses_df = load_live_buses(operator)
    if buses_df.empty:
        st.warning("לא נמצאו נקודות GPS חיות ב-Elasticsearch. ודא ש-bus-producer ו-es-sink רצים.")
    else:
        newest_ts, age_min = data.newest_bus_report_age_min(buses_df.to_dict(orient="records"))
        if newest_ts is not None and age_min is not None:
            newest_il = newest_ts.astimezone(data.ISRAEL_TZ).strftime("%H:%M:%S")
            st.caption(
                f"גיל הדיווח החדש ביותר במדגם: \u200e{age_min:.1f}\u200e דק׳ "
                f"(דיווח אחרון בשעה \u2066{newest_il}\u2069 שעון ישראל)."
            )
        else:
            st.caption("גיל הדיווח החדש ביותר במדגם: —")

        status_counts = buses_df["traffic_status"].value_counts()
        _metric_row(
            ("אוטובוסים ייחודיים במדגם", f"{len(buses_df):,}"),
            ("גיל הדיווח החדש ביותר", _format_minutes(age_min)),
            ("זורם", int(status_counts.get("FLOWING", 0))),
            ("עמוס", int(status_counts.get("CONGESTED", 0))),
            ("עומד", int(status_counts.get("STOPPED", 0))),
            ("ללא נתוני מהירות", int(status_counts.get("UNKNOWN", 0))),
        )
        _render_map(
            buses_df,
            zoom=8.5,
            description="מדגם אחרון של מיקומי אוטובוסים לפי מצב התנועה",
            get_radius=250,
            radius_min_pixels=5,
            radius_max_pixels=14,
            tooltip_html=(
                "<b>מפעיל:</b> {operator_name}<br/><b>קו:</b> {line_number}<br/>"
                "<b>מהירות:</b> {speed_label}<br/>"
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
        key="stop_delays_line_filter",
    )
    filtered = (
        stops_df
        if selected_line == ALL_LINES
        else stops_df[stops_df["line_number"].astype(str) == selected_line]
    )

    records = filtered.to_dict(orient="records")
    avg_delay = data.weighted_mean(records, "avg_delay_min", "valid_delay_stops")
    avg_p90 = data.weighted_mean(records, "p90_delay_min", "valid_delay_stops")
    avg_otp = data.weighted_mean(records, "on_time_pct", "valid_delay_stops")
    _metric_row(
        ("תחנות מנותחות (קו × תחנה)", f"{len(filtered):,}"),
        ("איחור הגעה ממוצע", _format_minutes(avg_delay)),
        ("ממוצע משוקלל של P90 בתחנות", _format_minutes(avg_p90)),
        ("עמידה בזמנים (עד 5 דק')", f"{avg_otp:.1f}%" if avg_otp is not None else "—"),
    )

    if len(filtered) > STOP_DISPLAY_LIMIT:
        st.caption(
            f"מדדי הסיכום מחושבים על כל {len(filtered):,} התחנות המסוננות; "
            f"המפה והטבלה מציגות את {STOP_DISPLAY_LIMIT:,} התחנות בעלות האיחור הממוצע הגבוה ביותר."
        )

    st.caption(
        "מקרא צבעים במפה: 🟢 עד 5 דק' (בזמן) · "
        "🟠 5–15 דק' (איחור בינוני) · 🔴 מעל 15 דק' (איחור חמור)"
    )
    display_records = records[:STOP_DISPLAY_LIMIT]
    map_rows = data.prepare_stop_map_rows(display_records)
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
    top_df = filtered.dropna(subset=["avg_delay_min"]).head(top_n).copy()
    st.subheader(f"דירוג {len(top_df)} התחנות בעלות האיחור הממוצע הגבוה ביותר")
    if not top_df.empty:
        top_df["stop_label"] = [
            f"קו {r['line_number']} · {r['stop_name']} ({r['stop_code']})"
            for r in top_df.to_dict(orient="records")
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
    else:
        st.info("אין תצפיות איחור תקינות להצגה בדירוג התחנות.")

    stop_table = filtered.head(STOP_DISPLAY_LIMIT).drop(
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
        ("אחוז נסיעות ללא תיעוד ביצוע (מצטבר)", f"{overall_missed_pct:.2f}%"),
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
        st.markdown("**מגמת אחוז נסיעות ללא תיעוד ביצוע לאורך זמן**")
        _series_chart(
            trends_df,
            ("date_str:O", "תאריך שירות"),
            ("missed_pct:Q", "אחוז נסיעות ללא תיעוד ביצוע (%)"),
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

_COMPARE_UI_HELPERS = compare_ui.CompareUIHelpers(
    render_table=render_report_table,
    metric_row=_metric_row,
    series_chart=_series_chart,
    tooltips=_tooltips,
    to_numeric=_to_numeric,
    format_minutes=_format_minutes,
)


def render_compare(day: date, operator: str | None) -> None:
    """Render the 6th tab: historical line comparison with gated reads and external weather."""
    compare_ui.render_compare(day, operator, ui=_COMPARE_UI_HELPERS)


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
        if view != "compare":
            st.markdown(
                '<style>[data-testid="stMainBlockContainer"] {padding: 0 1.5rem 2rem}</style>',
                unsafe_allow_html=True,
            )
        try:
            day = date.fromisoformat(requested_date) if requested_date else date.today()
            if view == "compare" and not requested_date:
                day = datetime.now(data.ISRAEL_TZ).date() - timedelta(days=1)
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
