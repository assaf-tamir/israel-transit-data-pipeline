"""FastAPI application exposing the shared transit route comparison service.

Route handlers are intentionally synchronous (`def`) because `dashboard.data`
uses blocking `psycopg2` connections. Never import `dashboard.app` or `common/`
here so the API container runs without Streamlit or ingestion dependencies.
"""

import logging
import os
import time
import uuid
from typing import Annotated

import psycopg2
from fastapi import FastAPI, HTTPException, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.schemas import (
    CandidateRequest,
    CandidatesResponse,
    ComparisonRequestBody,
    ComparisonResponse,
    ErrorResponse,
    HealthResponse,
    LineHistoryResponse,
    LineSearchResponse,
    StopSearchResponse,
)
from dashboard import comparison, comparison_examples, data

logger = logging.getLogger("uvicorn.error.transit")

_UNAVAILABLE_PAYLOAD = {
    "code": "temporarily_unavailable",
    "field": None,
    "detail": "Transit comparison data is temporarily unavailable.",
}


def _parse_cors_origins() -> list[str]:
    raw = os.getenv("API_CORS_ORIGINS", "")
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def _first_validation_field(errors: list[dict]) -> tuple[str | None, str]:
    if not errors:
        return None, "Invalid request parameters."
    first = errors[0]
    loc = [str(part) for part in first.get("loc", ()) if part not in ("body", "query", "path")]
    field = ".".join(loc) if loc else None
    detail = str(first.get("msg") or "Invalid request parameters.")
    return field, detail


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    api = FastAPI(
        title="Israel Public Transit Comparison API",
        version="1.0.0",
        description="Read-only historical route comparison and single-line history service.",
    )

    @api.middleware("http")
    async def log_requests(request: Request, call_next):
        request_id = uuid.uuid4().hex[:12]
        start = time.perf_counter()
        response = await call_next(request)
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        route = request.scope.get("route")
        # Log the route template when matched so raw query strings and stop/line IDs stay private.
        logged_path = getattr(route, "path", "<unmatched>")
        response.headers["X-Request-Id"] = request_id
        logger.info(
            "http_request method=%s path=%s status=%d latency_ms=%.2f request_id=%s",
            request.method,
            logged_path,
            response.status_code,
            latency_ms,
            request_id,
        )
        return response

    cors_origins = _parse_cors_origins()
    if cors_origins:
        # Register CORS last so it wraps every response (including 422/503 error handlers).
        api.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["Accept", "Content-Type", "X-Request-Id"],
        )

    @api.exception_handler(comparison.ValidationError)
    def handle_domain_validation_error(_request: Request, exc: comparison.ValidationError):
        return JSONResponse(
            status_code=422,
            content={"code": exc.code, "field": exc.field, "detail": str(exc)},
        )

    @api.exception_handler(RequestValidationError)
    def handle_request_validation_error(_request: Request, exc: RequestValidationError):
        field, detail = _first_validation_field(list(exc.errors()))
        return JSONResponse(
            status_code=422,
            content={"code": "invalid_request", "field": field, "detail": detail},
        )

    @api.exception_handler(psycopg2.Error)
    @api.exception_handler(OSError)
    def handle_unavailable_error(_request: Request, _exc: Exception):
        logger.warning("warehouse_unavailable error_type=%s", type(_exc).__name__)
        return JSONResponse(status_code=503, content=dict(_UNAVAILABLE_PAYLOAD))

    @api.get("/healthz", response_model=HealthResponse, tags=["health"])
    def healthz() -> dict:
        """Process liveness probe (no database call or environment metadata)."""
        return {"status": "ok"}

    @api.get(
        "/v1/stops",
        response_model=StopSearchResponse,
        responses={422: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
        tags=["stops"],
    )
    def list_stops(
        q: Annotated[str, Query(min_length=1, description="Stop code, name, or city.")],
        origin: Annotated[
            int | None,
            Query(ge=1, description="Restrict results to stops downstream of this origin."),
        ] = None,
        limit: Annotated[int, Query(ge=1, le=20)] = 5,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> dict:
        """Search physical stops by code, name, or city with optional downstream filtering."""
        query_text = q.strip()
        if not query_text:
            raise comparison.ValidationError("q must not be blank", field="q", code="invalid_query")
        return data.search_stops(
            query_text,
            origin=origin,
            limit=limit,
            offset=offset,
        )

    @api.post(
        "/v1/candidates",
        response_model=CandidatesResponse,
        responses={422: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
        tags=["comparisons"],
    )
    def post_candidates(body: CandidateRequest) -> dict:
        """Discover direct route variants serving an ordered origin -> destination pair."""
        return comparison.discover_candidates(body.model_dump())

    @api.post(
        "/v1/comparisons",
        response_model=ComparisonResponse,
        responses={422: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
        tags=["comparisons"],
    )
    def post_comparisons(body: ComparisonRequestBody) -> dict:
        """Compare two direct route variants on shared complete service dates."""
        return comparison.compare(body.model_dump())

    @api.get(
        "/v1/lines",
        response_model=LineSearchResponse,
        responses={422: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
        tags=["lines"],
    )
    def list_lines(
        number: Annotated[str, Query(min_length=1, description="Printed line number as text.")],
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
    ) -> dict:
        """Look up route variants matching a printed line number."""
        line_text = number.strip()
        if not line_text:
            raise comparison.ValidationError(
                "number must not be blank", field="number", code="invalid_line_number"
            )
        items = data.search_lines(line_text, limit=limit)
        return {"items": items}

    @api.get(
        "/v1/lines/{line_key}/history",
        response_model=LineHistoryResponse,
        responses={422: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
        tags=["lines"],
    )
    def get_line_history(
        line_key: Annotated[int, Path(ge=1)],
        operator_key: Annotated[int, Query(ge=1)],
        departure_hour: Annotated[int, Query(ge=0, le=23)],
        weekday: Annotated[str, Query()] = "all",
        history_from: Annotated[str | None, Query()] = None,
        history_to: Annotated[str | None, Query()] = None,
    ) -> dict:
        """Return full-route historical match rate and duration percentiles for one line."""
        payload = {
            "line_key": line_key,
            "operator_key": operator_key,
            "weekday": weekday,
            "departure_hour": departure_hour,
            "history_from": history_from,
            "history_to": history_to,
        }
        return comparison.line_history(payload)

    @api.get(
        "/v1/examples/{name}",
        response_model=ComparisonResponse,
        responses={404: {"description": "Demo disabled or unknown fixture"}},
        tags=["examples"],
    )
    def get_example(
        name: str,
        preference: Annotated[str, Query()] = "reliable",
        weather: Annotated[str, Query()] = "all",
    ) -> dict:
        """Run an offline demo fixture through the real comparison engine (disabled by default)."""
        if not comparison_examples.is_demo_enabled():
            raise HTTPException(status_code=404, detail="Demo examples are disabled.")
        fixture_name = name.strip().lower()
        if fixture_name not in comparison_examples.PUBLIC_FIXTURE_NAMES:
            raise HTTPException(status_code=404, detail="Unknown example fixture.")
        return comparison_examples.run_example(
            fixture_name,
            preference=preference,
            weather=weather,
        )

    return api


app = create_app()
