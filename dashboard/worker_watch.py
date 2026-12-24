"""An optional, panel-side readiness check. Never imports the worker or its secrets."""

from __future__ import annotations

import asyncio
import http.client
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx

log = logging.getLogger("uvicorn.error")
_ENDPOINT = "http://worker.railway.internal:8080/ready"
_WEBHOOK = re.compile(
    r"https://discord\.com(/api/webhooks/[0-9]{15,22}/[A-Za-z0-9_.-]{40,200})"
)


@dataclass
class Watch:
    alerted: bool = False
    misses: int = 0
    hits: int = 0

    def observe(self, ready: bool) -> str | None:
        self.misses = 0 if ready else self.misses + 1
        self.hits = self.hits + 1 if ready else 0
        if not self.alerted and self.misses >= 3:
            return "🔴 SuperBot missed three readiness checks. Check the Railway worker and Discord connection."
        if self.alerted and self.hits >= 2:
            return "🟢 SuperBot is ready again. Two consecutive checks passed."
        return None


async def ready(client: httpx.AsyncClient) -> bool:
    try:
        response = await client.get(_ENDPOINT)
        if response.status_code != 200:
            return False
        body = response.json()
        return (
            isinstance(body, dict)
            and body.get("status") == "ready"
            and body.get("accepting_commands") is True
        )
    except (httpx.HTTPError, ValueError):
        return False


def notify(path: str, message: str) -> bool:
    # Keep the secret path out of HTTP client request logs. No redirects.
    conn = http.client.HTTPSConnection("discord.com", timeout=8)
    try:
        body = json.dumps(
            {
                "username": "SuperBot availability",
                "content": message,
                "allowed_mentions": {"parse": []},
            }
        )
        conn.request(
            "POST", path + "?wait=true", body, {"Content-Type": "application/json"}
        )
        return 200 <= conn.getresponse().status < 300
    finally:
        conn.close()


async def run(path: str) -> None:
    state = Watch()
    async with httpx.AsyncClient(
        timeout=5, trust_env=False, follow_redirects=False
    ) as client:
        while True:
            try:
                healthy = await ready(client)
                if healthy and not state.hits:
                    log.info("SuperBot readiness probe succeeded")
                message = state.observe(healthy)
                if message:
                    if await asyncio.to_thread(notify, path, message):
                        state.alerted = not healthy
                        log.info(
                            "SuperBot availability notice delivered (ready=%s)", healthy
                        )
                    else:
                        log.warning("SuperBot availability notice rejected")
            except Exception as exc:
                log.warning("SuperBot readiness check failed (%s)", type(exc).__name__)
            await asyncio.sleep(60)


@asynccontextmanager
async def lifespan(app):
    url = os.getenv("WORKER_ALERT_WEBHOOK", "").strip()
    match = _WEBHOOK.fullmatch(url)
    if not match:
        if url:
            log.warning("Invalid WORKER_ALERT_WEBHOOK. Availability alerts disabled")
        yield
        return
    task = asyncio.create_task(run(match[1]), name="worker-readiness")
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
