"""Shared HTTP session with automatic exponential-backoff retries.

Kept in its own small module (without Kafka imports) so both the streaming producer and the
batch extraction jobs can reuse the same resilient HTTP client.
"""

from __future__ import annotations

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


def http_session(retries: int = 3) -> requests.Session:
    """Return a `requests.Session` that retries temporary network and server failures.

    Retries connection errors, HTTP 429 (rate limited), and 5xx server errors using
    exponential backoff (waiting longer after each failure: ~1s, 2s, 4s). This keeps the
    pipeline from crashing when a public API like OpenBus has a brief hiccup.
    """
    retry_policy = Retry(
        total=retries,
        backoff_factor=1.0,
        status_forcelist=(429, 500, 502, 503, 504),
        # Allow retrying POST as well because our POST requests here are read-only queries.
        allowed_methods=None,
        raise_on_status=False,
    )
    session = requests.Session()
    # Mount the adapter on both http:// and https:// so every request inherits the retry policy.
    adapter = HTTPAdapter(max_retries=retry_policy)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session
