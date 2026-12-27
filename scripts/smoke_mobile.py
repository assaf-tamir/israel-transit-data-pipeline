"""Exercise the exported Expo UI against real, isolated FastAPI demo servers."""

import os
import subprocess
import sys
import time
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import requests
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "mobile/.expo/review-web"
ORIGIN = "http://127.0.0.1:18081"
API = "http://127.0.0.1:18001"


@contextmanager
def api_server(enabled):
    env = dict(os.environ, COMPARE_DEMO_ENABLED=str(enabled).lower(), API_CORS_ORIGINS=ORIGIN)
    command = [
        sys.executable,
        "-m",
        "uvicorn",
        "api.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        "18001",
    ]
    process = subprocess.Popen(command, cwd=ROOT, env=env)
    try:
        for _ in range(60):
            if process.poll() is not None:
                raise RuntimeError("FastAPI exited before the smoke test")
            try:
                response = requests.get(
                    f"{API}/healthz", headers={"Origin": "http://unlisted.example"}, timeout=1
                )
                response.raise_for_status()
                assert "access-control-allow-origin" not in response.headers
                break
            except requests.ConnectionError:
                time.sleep(0.25)
        else:
            raise RuntimeError("FastAPI did not become ready")
        yield
    finally:
        process.terminate()
        process.wait(timeout=10)


def exercise(page):
    def label(text):
        return page.get_by_text(text, exact=True).last

    with api_server(True):
        page.goto(ORIGIN)
        label("דוגמה מלאה (A מול B)").wait_for()
        label("EN").click()
        label("Complete example (A vs B)").click()
        label("Take A for consistency").wait_for()
        label("86/100").wait_for()
        label("Fastest typical trip").click()
        label("Take B for a faster typical trip").wait_for()
        label("Show evidence").click()
        label("How long did the measured trips take?").wait_for()
        page.goto(ORIGIN)
        label("דוגמה חלקית (71 מול 83)").click()
        label("אין מספיק נתונים כדי להמליץ על קו").wait_for()

    with api_server(False):
        page.goto(ORIGIN)
        with page.expect_response(f"{API}/v1/examples/complete*") as response:
            label("דוגמה מלאה (A מול B)").click()
        assert response.value.status == 404
        label("מצב הדגמה כבוי בשרת זה. ניתן להמשיך בחיפוש תחנות רגיל.").wait_for()


def main():
    if not (WEB / "index.html").is_file():
        raise RuntimeError("Export Expo web to mobile/.expo/review-web before running this test")
    handler = partial(SimpleHTTPRequestHandler, directory=str(WEB))
    with ThreadingHTTPServer(("127.0.0.1", 18081), handler) as server, sync_playwright() as p:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = p.chromium.launch(channel=os.getenv("PLAYWRIGHT_CHANNEL"))
            page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True)
            exercise(page)
            browser.close()
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
