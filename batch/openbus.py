"""OpenBus (Stride API) client for the daily batch pipeline.

This module downloads five datasets from the public Stride REST API:
    1. /gtfs_rides/list       Planned rides from the GTFS timetable for a service date
    2. /siri_rides/list       Actual rides reported by bus operators over SIRI
    3. /gtfs_routes/list      Route metadata (line number, route name, operator name)
    4. /gtfs_ride_stops/list  Planned stop-by-stop arrival times for selected rides
    5. /siri_ride_stops/list  Actual stop-by-stop GPS arrivals for selected rides

Because querying the whole country at once is too slow on the public API, every fetch
function splits the requested line or ride IDs into small chunks (`chunked`) and reads
each chunk page by page using `limit`/`offset` pagination (`paged`).
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import requests

STRIDE_URL = "https://open-bus-stride-api.hasadna.org.il"
ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")

PAGE_SIZE = 1000
LINES_PER_REQUEST = 20

# ~20 rides * ~30 stops = ~600 rows, fitting in one API page per request.
RIDES_PER_STOP_REQUEST = 20

# GTFS service days run past midnight (night rides of day D start at 00:30 on D+1), so the
# actual-rides window extends into the next morning. Matching is by gtfs_ride_id, so the
# extra hours cannot attach rides of the wrong day.
SERVICE_DAY_TAIL = timedelta(hours=4)


def service_day_window(day: date) -> tuple[datetime, datetime]:
    """Return [local midnight of `day`, next local midnight + night tail) in Israel time."""
    start = datetime.combine(day, time.min, tzinfo=ISRAEL_TZ)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=ISRAEL_TZ)
    return start, end + SERVICE_DAY_TAIL


def chunked(items: list[int], size: int):
    """Split a list of IDs into fixed-size batches for API queries."""
    for start in range(0, len(items), size):
        yield list(items[start : start + size])


def paged(session: requests.Session, path: str, params: dict, page_size: int = PAGE_SIZE):
    """Yield every row of a Stride `/list` endpoint by following limit/offset pages."""
    offset = 0
    while True:
        response = session.get(
            f"{STRIDE_URL}{path}",
            params={**params, "limit": page_size, "offset": offset},
            timeout=180,
        )
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list):
            raise RuntimeError(f"{path}: unexpected response {str(rows)[:200]}")
        yield from rows
        if len(rows) < page_size:
            return
        offset += page_size


def _fetch_by_ids(
    session: requests.Session,
    path: str,
    id_param: str,
    ids: list[int],
    batch_size: int,
    **filters: str,
) -> list[dict]:
    """Read every page for each sorted group of line or ride IDs."""
    rows = []
    for group in chunked(sorted(ids), batch_size):
        params = {**filters, id_param: ",".join(map(str, group))}
        rows.extend(paged(session, path, params))
    return rows


def fetch_planned_rides(session: requests.Session, day: date, line_refs: list[int]) -> list[dict]:
    return _fetch_by_ids(
        session,
        "/gtfs_rides/list",
        "gtfs_route__line_refs",
        line_refs,
        LINES_PER_REQUEST,
        gtfs_route__date_from=day.isoformat(),
        gtfs_route__date_to=day.isoformat(),
    )


def fetch_actual_rides(session: requests.Session, day: date, line_refs: list[int]) -> list[dict]:
    # The API indexes scheduled start time. Filtering by GTFS date times out.
    start, end = service_day_window(day)
    return _fetch_by_ids(
        session,
        "/siri_rides/list",
        "siri_route__line_refs",
        line_refs,
        LINES_PER_REQUEST,
        scheduled_start_time_from=start.isoformat(),
        scheduled_start_time_to=end.isoformat(),
    )


def fetch_routes(session: requests.Session, day: date, line_refs: list[int]) -> list[dict]:
    return _fetch_by_ids(
        session,
        "/gtfs_routes/list",
        "line_refs",
        line_refs,
        LINES_PER_REQUEST * 2,
        date_from=day.isoformat(),
        date_to=day.isoformat(),
    )


def fetch_planned_ride_stops(
    session: requests.Session, day: date, gtfs_ride_ids: list[int]
) -> list[dict]:
    # Stride requires an arrival_time window for partition pruning.
    start, end = service_day_window(day)
    return _fetch_by_ids(
        session,
        "/gtfs_ride_stops/list",
        "gtfs_ride_ids",
        gtfs_ride_ids,
        RIDES_PER_STOP_REQUEST,
        arrival_time_from=start.isoformat(),
        arrival_time_to=end.isoformat(),
    )


def fetch_actual_ride_stops(
    session: requests.Session, day: date, siri_ride_ids: list[int]
) -> list[dict]:
    return _fetch_by_ids(
        session,
        "/siri_ride_stops/list",
        "siri_ride_ids",
        siri_ride_ids,
        RIDES_PER_STOP_REQUEST,
    )
