"""Keep-alive pinger for Render's free tier (which sleeps after 15 minutes without requests).

Standalone: needs only the Python standard library and reads its own environment variables.

A background thread requests this server's own public URL every few minutes, so the server always
has recent inbound traffic. It only runs when a public URL is known:
  - KEEP_ALIVE_URL, if you set it (e.g. a custom domain), otherwise
  - RENDER_EXTERNAL_URL, which Render sets automatically on every web service.
Locally neither is set, so it stays off.

Optional environment variables:
  KEEP_ALIVE=false        turn it off
  KEEP_ALIVE_MINUTES=10   ping interval, 1-14 (must stay under Render's 15 minutes)
  KEEP_ALIVE_PATH=/api/ping   which path to request (default /api/ping)
"""

from __future__ import annotations

import logging
import os
import threading
import urllib.request

log = logging.getLogger("keepalive")


def ping_url() -> str | None:
    if os.environ.get("KEEP_ALIVE", "true").strip().lower() in ("0", "false", "no", "off"):
        return None
    base = (os.environ.get("KEEP_ALIVE_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "").strip()
    if not base:
        return None
    if not base.startswith(("http://", "https://")):
        base = "https://" + base
    path = os.environ.get("KEEP_ALIVE_PATH", "/api/ping")
    return base.rstrip("/") + "/" + path.lstrip("/")


def _loop(url: str, interval_s: float, first_delay_s: float, stop: threading.Event) -> None:
    if stop.wait(first_delay_s):  # give the server time to finish starting
        return
    while True:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "keepalive"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                log.info("keep-alive ping %s -> %s", url, resp.status)
        except Exception as exc:  # never let the pinger crash the app
            log.warning("keep-alive ping to %s failed: %s", url, exc)
        if stop.wait(interval_s):
            return


def start(first_delay_s: float = 60) -> threading.Event | None:
    """Start pinging in the background. Returns an Event that stops it, or None if disabled."""
    url = ping_url()
    if not url:
        return None
    try:
        minutes = int(os.environ.get("KEEP_ALIVE_MINUTES", "10"))
    except ValueError:
        minutes = 10
    minutes = min(max(minutes, 1), 14)
    stop = threading.Event()
    threading.Thread(target=_loop, args=(url, minutes * 60, first_delay_s, stop),
                     name="keep-alive", daemon=True).start()
    log.warning("keep-alive enabled: pinging %s every %s min", url, minutes)
    return stop