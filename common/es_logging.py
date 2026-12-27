"""Ships Python log records to Elasticsearch so pipeline logs appear in Kibana.

How it works step by step:
  1. Application code calls `logging.info(...)`, which puts a formatted dict into an in-memory list.
  2. A background thread wakes up every 5 seconds and flushes the list in one NDJSON Bulk POST.
  3. If Elasticsearch is unreachable, the batch is dropped and a single warning goes to stderr.

Log shipping must never slow down or crash the service it monitors, and must never log its own
errors through Python's `logging` module (that would trigger infinite recursion).
"""

from __future__ import annotations

import atexit
import json
import logging
import sys
import threading
import traceback
from datetime import datetime, timezone

import requests

FLUSH_SEC = 5.0
MAX_BUFFER = 5000


class ElasticsearchLogHandler(logging.Handler):
    """Non-blocking Python logging handler that batches logs into Elasticsearch."""

    def __init__(self, es_url: str, index: str, service: str) -> None:
        super().__init__()
        self.es_url = es_url.rstrip("/")
        self.index = index
        self.service = service
        self._buffer: list[dict] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._warned = False
        self._thread = threading.Thread(target=self._run, name="es-log-shipper", daemon=True)
        self._thread.start()
        atexit.register(self.close)

    def to_doc(self, record: logging.LogRecord) -> dict:
        doc = {
            "@timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "service": self.service,
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            doc["exception"] = "".join(traceback.format_exception(*record.exc_info))
        return doc

    def emit(self, record: logging.LogRecord) -> None:
        try:
            doc = self.to_doc(record)
        except Exception:
            self.handleError(record)
            return

        with self._lock:
            # Cap the buffer so a prolonged ES outage cannot grow memory forever.
            if len(self._buffer) < MAX_BUFFER:
                self._buffer.append(doc)

    def flush(self) -> None:
        with self._lock:
            batch, self._buffer = self._buffer, []
        if not batch:
            return

        lines = [
            line
            for doc in batch
            for line in (
                json.dumps({"index": {"_index": self.index}}),
                json.dumps(doc, ensure_ascii=False),
            )
        ]
        # Elasticsearch Bulk API requires a trailing newline.
        payload = ("\n".join(lines) + "\n").encode("utf-8")
        try:
            response = requests.post(
                f"{self.es_url}/_bulk",
                data=payload,
                headers={"Content-Type": "application/x-ndjson"},
                timeout=10,
            )
            response.raise_for_status()
        except requests.RequestException as error:
            if not self._warned:
                print(
                    f"[es-log-shipper] dropping logs, Elasticsearch error: {error}",
                    file=sys.stderr,
                )
                self._warned = True

    def _run(self) -> None:
        while not self._stop.wait(FLUSH_SEC):
            self.flush()

    def close(self) -> None:
        self._stop.set()
        self.flush()
        super().close()
