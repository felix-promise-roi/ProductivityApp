#!/usr/bin/env python3
"""
Activity Monitor — JSON Data Server
=====================================
Serves activity_log.csv as JSON and manages the monitor process.

Endpoints
  GET  /api/activity  — full CSV as JSON
  GET  /api/status    — {"running": bool, "pid": int|null}
  POST /api/start     — start activity_monitor.py
  POST /api/stop      — stop it gracefully (flushes final CSV row)

Usage:
  python3 server.py
"""

import csv
import json
import mimetypes
import os
import signal
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn
from urllib.parse import urlparse, parse_qs

PORT = 8765

# ── Path resolution — works both in dev and inside a py2app bundle ────────────

if getattr(sys, "frozen", False):
    # py2app bundle: executable lives in Contents/MacOS/,
    # resources (activity_monitor.py, dashboard/) live in Contents/Resources/
    RESOURCE_DIR = os.path.normpath(
        os.path.join(os.path.dirname(sys.executable), "..", "Resources")
    )
else:
    RESOURCE_DIR = os.path.dirname(os.path.abspath(__file__))

CSV_FILE      = os.path.join(RESOURCE_DIR, "activity_log.csv")
MONITOR       = os.path.join(RESOURCE_DIR, "activity_monitor.py")
DASHBOARD_DIR = os.path.join(RESOURCE_DIR, "dashboard")

# ── Monitor process management ────────────────────────────────────────────────

_proc: subprocess.Popen | None = None
_lock = threading.Lock()


def _is_running() -> bool:
    return _proc is not None and _proc.poll() is None


def start_monitor() -> dict:
    global _proc
    with _lock:
        if _is_running():
            return {"ok": False, "error": "already running", "pid": _proc.pid}
        _proc = subprocess.Popen(
            [sys.executable, MONITOR],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,   # capture so we can surface errors
        )
        return {"ok": True, "pid": _proc.pid}


def stop_monitor() -> dict:
    global _proc
    with _lock:
        if not _is_running():
            return {"ok": False, "error": "not running"}
        # Send SIGINT so activity_monitor.py catches KeyboardInterrupt,
        # flushes the current session to CSV, and exits cleanly.
        _proc.send_signal(signal.SIGINT)
        try:
            _proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            _proc.kill()
        _proc = None
        return {"ok": True}


def clear_day(date: str) -> dict:
    """Remove all CSV rows whose timestamp starts with `date` (YYYY-MM-DD)."""
    if not os.path.exists(CSV_FILE):
        return {"ok": True, "removed": 0}

    kept, removed = [], 0
    with open(CSV_FILE, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        headers = reader.fieldnames or []
        for row in reader:
            if row.get("timestamp", "").startswith(date):
                removed += 1
            else:
                kept.append(row)

    with open(CSV_FILE, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=headers)
        writer.writeheader()
        writer.writerows(kept)

    return {"ok": True, "removed": removed}


def get_status() -> dict:
    if _is_running():
        return {"running": True, "pid": _proc.pid}
    # Check if it exited with an error
    if _proc is not None and _proc.returncode not in (0, None):
        stderr = ""
        if _proc.stderr:
            try:
                stderr = _proc.stderr.read().decode(errors="replace").strip()
            except Exception:
                pass
        return {"running": False, "exitCode": _proc.returncode,
                "error": stderr[-300:] if stderr else None}
    return {"running": False}


# ── HTTP handler ──────────────────────────────────────────────────────────────

class Handler(BaseHTTPRequestHandler):

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/activity":
            rows = []
            if os.path.exists(CSV_FILE):
                with open(CSV_FILE, newline="", encoding="utf-8") as fh:
                    rows = list(csv.DictReader(fh))
            self._json(rows)
        elif path == "/api/status":
            self._json(get_status())
        else:
            self._static(path)

    def do_POST(self):
        parsed = urlparse(self.path)
        path   = parsed.path
        params = parse_qs(parsed.query)

        if path == "/api/start":
            self._json(start_monitor())
        elif path == "/api/stop":
            self._json(stop_monitor())
        elif path == "/api/clear":
            date = params.get("date", [None])[0]
            if not date:
                self.send_error(400, "Missing ?date=YYYY-MM-DD")
            else:
                self._json(clear_day(date))
        else:
            self.send_error(404)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    # ── helpers ───────────────────────────────────────────────────────────────

    def _json(self, data: object):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def _static(self, url_path: str):
        """Serve files from the bundled React build (dashboard/ folder)."""
        # Normalise: / → /index.html
        file_path = "/index.html" if url_path in ("", "/") else url_path
        full_path = os.path.normpath(
            os.path.join(DASHBOARD_DIR, file_path.lstrip("/"))
        )

        # Safety check — don't escape the dashboard directory
        if not full_path.startswith(os.path.realpath(DASHBOARD_DIR)):
            self.send_error(403)
            return

        if not os.path.isfile(full_path):
            # SPA fallback: unknown paths serve index.html so React Router works
            full_path = os.path.join(DASHBOARD_DIR, "index.html")

        if not os.path.isfile(full_path):
            self.send_error(404, "Dashboard not built — run: npm run build")
            return

        content_type, _ = mimetypes.guess_type(full_path)
        content_type = content_type or "application/octet-stream"

        with open(full_path, "rb") as fh:
            body = fh.read()

        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def log_message(self, *_):
        pass   # silence per-request logs


class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print(f"Productivity Policeman  →  http://localhost:{PORT}")
    print(f"CSV file                →  {CSV_FILE}")
    print("Ctrl-C to stop.\n")
    server = ThreadingHTTPServer(("", PORT), Handler)

    # Open the dashboard in the default browser after a short delay so the
    # server is ready to accept connections before the page loads.
    def _open_browser():
        import time
        time.sleep(0.5)
        webbrowser.open(f"http://localhost:{PORT}")

    threading.Thread(target=_open_browser, daemon=True).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        if _is_running():
            print("Stopping monitor…")
            stop_monitor()
        print("Server stopped.")
