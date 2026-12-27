"""FastAPI backend exposing historical transit route comparisons and single-line history."""

from __future__ import annotations

__all__ = ["app", "create_app"]


def __getattr__(name: str):
    if name in ("app", "create_app"):
        from api.main import app, create_app

        return app if name == "app" else create_app
    raise AttributeError(f"module 'api' has no attribute {name!r}")
