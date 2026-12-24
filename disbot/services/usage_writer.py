"""One supervised consumer. Nonblocking producers, bounded retries and drain."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import Counter, deque
from contextlib import suppress
from dataclasses import astuple, replace
from datetime import datetime, timedelta, timezone
from itertools import islice
from uuid import uuid4

from core.runtime import usage
from services import health_findings_service
from services.health_contracts import (
    FindingSeverity,
    HealthSnapshot,
    OperationalHealthFinding,
    SnapshotStatus,
)
from utils.db import usage as db

logger = logging.getLogger("bot.usage")
BATCH = 128
RETENTION_DAYS = 30


def midnight(now: datetime) -> datetime:
    return now.astimezone(timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    )


class Writer:
    def __init__(self, capacity: int = 4096) -> None:
        self.pending: deque[usage.Event] = deque(maxlen=capacity)
        self.dropped = 0
        self.failures = 0
        self.retries = 0
        self.last_flush: datetime | None = None
        self._next_prune = 0.0
        self._next_alert = 0.0
        self._alert = False
        self._limits: Counter[str] = Counter()
        self._window = 0.0
        self._next_sample = 0.0
        self.stages: dict[tuple[datetime, int | None, str, str], usage.Event] = {}

    @property
    def lag(self) -> int:
        if not self.pending:
            return 0
        return max(
            0,
            int(
                (datetime.now(timezone.utc) - self.pending[0].occurred).total_seconds()
            ),
        )

    def offer(self, event: usage.Event) -> None:
        if event.kind == "stage":
            minute = event.occurred.replace(second=0, microsecond=0)
            key = (minute, event.guild, event.feature, event.outcome)
            previous = self.stages.get(key)
            if previous:
                self.stages[key] = replace(previous, count=previous.count + event.count)
            elif len(self.stages) < 512:
                self.stages[key] = event
            else:
                self.dropped += event.count
                self._alert = True
            return
        self._enqueue(event)

    def _enqueue(self, event: usage.Event) -> None:
        if len(self.pending) == self.pending.maxlen:
            self.dropped += event.count
            self._alert = True
            return
        self.pending.append(event)
        if event.kind == "provider" and event.outcome == "limited":
            if time.monotonic() >= self._window:
                self._window = time.monotonic() + 300
                self._limits.clear()
            self._limits[event.provider] += 1

    def sample(self, rss: int) -> None:
        if time.monotonic() < self._next_sample:
            return
        self._next_sample = time.monotonic() + 300
        busy = None
        with suppress(Exception):
            busy = db.busy_connections()
        usage.record(
            "sample",
            "worker",
            scope=usage.Scope(uuid4(), None, "system"),
            rss_bytes=rss,
            pool_busy=busy,
        )

    def finish_minutes(self, now: datetime | None = None) -> None:
        for key in list(self.stages):
            if now is None or key[0] + timedelta(minutes=1) <= now:
                self._enqueue(self.stages.pop(key))

    async def flush(self) -> None:
        if not self.pending:
            return
        batch = list(islice(self.pending, BATCH))
        # Peek until committed. Cancellation and ambiguous commit retry the same IDs.
        try:
            await asyncio.wait_for(
                db.insert([astuple(event) for event in batch]), timeout=4
            )
        except Exception:
            self.failures += 1
            self.retries += 1
            if self.retries < 3:
                return
            self.dropped += sum(event.count for event in batch)
            self._alert = True
            logger.warning(
                "Usage batch unconfirmed after three attempts (%d events)", len(batch)
            )
        else:
            self.last_flush = datetime.now(timezone.utc)
        self.retries = 0
        for _ in batch:
            self.pending.popleft()

    async def maintain(self) -> None:
        now = time.monotonic()
        if now >= self._next_prune:
            self._next_prune = now + 300
            try:
                await asyncio.wait_for(
                    db.prune(
                        midnight(datetime.now(timezone.utc))
                        - timedelta(days=RETENTION_DAYS - 1)
                    ),
                    4,
                )
            except Exception:
                self._alert = True
        self._alert |= self.lag >= 30
        limited = [provider for provider, n in self._limits.items() if n >= 3]
        if now < self._next_alert or not (self._alert or limited):
            return
        self._next_alert = now + 300
        findings = []
        if self._alert:
            findings.append(
                OperationalHealthFinding(
                    "usage.coverage",
                    FindingSeverity.WARNING,
                    "usage",
                    "Usage data may be incomplete or stale. Check the writer and retention.",
                    source="usage",
                )
            )
        for provider in limited:
            findings.append(
                OperationalHealthFinding(
                    f"usage.limited.{provider}",
                    FindingSeverity.WARNING,
                    "usage",
                    "Repeated provider limits within five minutes.",
                    related_provider=provider,
                    source="usage",
                )
            )
        snapshot = HealthSnapshot(
            str(uuid4()),
            datetime.now(timezone.utc),
            "summary",
            SnapshotStatus.DEGRADED,
            "Usage warnings",
            (),
            tuple(findings),
        )
        with suppress(Exception):
            if await asyncio.wait_for(
                health_findings_service.record_findings(snapshot), 5
            ) == len(findings):
                self._alert = False
                self._limits.clear()

    async def run(self) -> None:
        usage.sink = self.offer
        while True:
            self.finish_minutes(datetime.now(timezone.utc))
            await self.flush()
            await self.maintain()
            await asyncio.sleep(
                2**self.retries if self.retries or len(self.pending) < BATCH else 0
            )

    async def close(self) -> None:
        """After supervisor cancellation and before closing Postgres."""
        usage.sink = None
        self.finish_minutes()

        async def drain() -> None:
            while self.pending:
                await self.flush()

        with suppress(Exception):
            await asyncio.wait_for(drain(), 3)
        if self.pending:
            self.dropped += sum(event.count for event in self.pending)
            logger.warning(
                "Usage shutdown drain incomplete (%d events)", len(self.pending)
            )
            self.pending.clear()


writer = Writer()
