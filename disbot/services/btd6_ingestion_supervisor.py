"""BTD6 ingestion supervisor — drives scheduled refresh cycles.

Disabled by default (BTD6_INGESTION_ENABLED=false).  Set the env var
to 'true' to enable.  Designed to be started from BTD6Cog.cog_load()
and stopped from cog_unload().

Lifecycle guarantees (INV-K via core.runtime.tasks):
- start_supervisor() is idempotent: no-op if already running.
- stop_supervisor() signals the loop to exit and waits for the
  current cycle to finish (up to STOP_TIMEOUT_S).
- cog_unload() calls stop_supervisor() before cancel_by_prefix() so
  in-progress ingestion run rows are finalized before tasks are
  force-cancelled.

On startup, stale 'running' rows from a previous crash are recovered
to status='interrupted', error_code='supervisor_restart'.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time

from core.runtime import tasks
from services import btd6_ingestion_service, btd6_ingestion_sources
from utils.db import btd6_sources as btd6_sources_db

logger = logging.getLogger("bot.services.btd6_ingestion_supervisor")

_BTD6_INGESTION_ENABLED: bool = (
    os.getenv("BTD6_INGESTION_ENABLED", "false").lower() == "true"
)
_STARTUP_DELAY_S: int = int(os.getenv("BTD6_INGESTION_STARTUP_DELAY_S", "60"))
_DEFAULT_INTERVAL_S: int = int(os.getenv("BTD6_INGESTION_DEFAULT_INTERVAL_S", "3600"))
_STOP_TIMEOUT_S: int = 30

# Canonical parent-source list lives in btd6_ingestion_sources so the
# admin panel can consume it without depending on supervisor internals.
_SOURCE_INTERVALS: dict[str, int] = btd6_ingestion_sources.source_intervals()

_BACKOFF_BASE_S: int = 30
_BACKOFF_CAP_S: int = 3600

# ---------------------------------------------------------------------------
# Module-level state machine
# ---------------------------------------------------------------------------

_supervisor_task: asyncio.Task[None] | None = None
_stop_event: asyncio.Event = asyncio.Event()
_backoff: dict[str, int] = {}
# source_key → monotonic time of its next scheduled fetch. The loop wakes every
# _DEFAULT_INTERVAL_S; a source with a longer interval sits out the cycles between.
_next_due: dict[str, float] = {}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


async def _resume_schedule() -> None:
    """Rebuild monotonic deadlines once per start, even across rolling deploys."""
    try:
        ages = await asyncio.wait_for(
            btd6_sources_db.scheduled_success_ages(list(_SOURCE_INTERVALS)), timeout=5
        )
    except Exception as exc:
        logger.warning("BTD6 schedule history unavailable (%s)", type(exc).__name__)
        return
    now = time.monotonic()
    for key, interval in _SOURCE_INTERVALS.items():
        age = ages.get(key)
        if age is not None and 0 <= age < interval:
            _next_due[key] = now + interval - age
    logger.info(
        "BTD6 resumed %d fresh sources", sum(t > now for t in _next_due.values())
    )


async def start_supervisor() -> None:
    """Spawn the ingestion loop.  No-op if disabled or already running."""
    global _supervisor_task
    if not _BTD6_INGESTION_ENABLED:
        return
    if _supervisor_task is not None and not _supervisor_task.done():
        return
    try:
        recovered = await btd6_sources_db.mark_stale_runs_interrupted()
        if recovered:
            logger.warning(
                "recovered %d stale ingestion run(s) to interrupted",
                recovered,
            )
    except Exception:
        logger.warning(
            "failed to recover stale ingestion runs on startup",
            exc_info=True,
        )
    await _resume_schedule()
    _stop_event.clear()
    _supervisor_task = tasks.spawn(
        "btd6_ingestion:supervisor",
        _run_loop(),
        on_error=_on_supervisor_error,
    )
    logger.info("BTD6 ingestion supervisor started")


async def stop_supervisor() -> None:
    """Signal the loop to exit and wait for it to complete."""
    global _supervisor_task
    _stop_event.set()
    task = _supervisor_task
    if task is None or task.done():
        return
    try:
        await asyncio.wait_for(asyncio.shield(task), timeout=_STOP_TIMEOUT_S)
    except (asyncio.TimeoutError, asyncio.CancelledError):
        logger.warning(
            "supervisor did not finish within %ds; continuing",
            _STOP_TIMEOUT_S,
        )
    logger.info("BTD6 ingestion supervisor stopped")


def is_enabled() -> bool:
    """Return whether ingestion is enabled via ``BTD6_INGESTION_ENABLED``.

    Read at import time; this is the static env gate the supervisor checks
    before spawning the loop. Exposed for the operator readiness surface,
    which reports "ingestion disabled (env off)" as a distinct state.
    """
    return _BTD6_INGESTION_ENABLED


def is_running() -> bool:
    """Return whether the supervisor loop task is currently alive."""
    return _supervisor_task is not None and not _supervisor_task.done()


def _on_supervisor_error(task: asyncio.Task[None], exc: Exception) -> None:
    logger.critical("BTD6 ingestion supervisor crashed: %s", exc, exc_info=True)


# ---------------------------------------------------------------------------
# Internal loop
# ---------------------------------------------------------------------------


async def _run_loop() -> None:
    logger.info("BTD6 ingestion loop waiting %ds before first cycle", _STARTUP_DELAY_S)
    try:
        await asyncio.sleep(_STARTUP_DELAY_S)
    except asyncio.CancelledError:
        return

    while not _stop_event.is_set():
        for source_key, interval_s in _SOURCE_INTERVALS.items():
            if _stop_event.is_set():
                break
            if time.monotonic() < _next_due.get(source_key, 0.0):
                continue
            backoff = _backoff.get(source_key, 0)
            if backoff > 0:
                _backoff[source_key] = max(0, backoff - interval_s)
                continue
            try:
                child_task = tasks.spawn(
                    f"btd6_ingestion:refresh:{source_key}",
                    btd6_ingestion_service.refresh_with_dependencies(
                        source_key,
                        reason="scheduled",
                    ),
                )
                results = await child_task
                # One child failing must not refetch a daily source every hour.
                succeeded = any(r.status == "ok" for r in results)
                if succeeded:
                    _next_due[source_key] = time.monotonic() + interval_s
                failed = [
                    r
                    for r in results
                    if r.status in ("fetch_error", "parse_error", "store_error")
                ]
                if failed:
                    new_backoff = min(
                        _backoff.get(source_key, _BACKOFF_BASE_S) * 2,
                        _BACKOFF_CAP_S,
                    )
                    if succeeded:
                        # The successful parent is already gated by its interval.
                        _backoff.pop(source_key, None)
                        new_backoff = interval_s
                    else:
                        _backoff[source_key] = new_backoff
                    # Persistent DB-write failures are more dangerous than
                    # upstream HTTP errors — bump the log level so they
                    # surface to operators without log spelunking.
                    if failed[0].status == "store_error":
                        logger.error(
                            "source %s store_error (%s); backing off %ds",
                            source_key,
                            failed[0].error_code,
                            new_backoff,
                        )
                    else:
                        logger.warning(
                            "source %s failed: %d of %d pages, first %s (%s: %s); "
                            "backing off %ds",
                            source_key,
                            len(failed),
                            len(results),
                            failed[0].source_key,
                            failed[0].error_code,
                            failed[0].error_message,
                            new_backoff,
                        )
                else:
                    _backoff.pop(source_key, None)
            except asyncio.CancelledError:
                return
            except Exception:
                logger.error(
                    "unexpected error refreshing %s",
                    source_key,
                    exc_info=True,
                )

        if _stop_event.is_set():
            break
        try:
            # A restored deadline can be minutes away. Do not sleep a full extra
            # cycle past it. Ignore expired deadlines (including failed sources).
            now = time.monotonic()
            delay = min(
                [
                    _DEFAULT_INTERVAL_S,
                    *(at - now for at in _next_due.values() if at > now),
                ]
            )
            await asyncio.wait_for(_stop_event.wait(), timeout=delay)
        except asyncio.TimeoutError:
            pass
        except asyncio.CancelledError:
            return


__all__ = ["is_enabled", "is_running", "start_supervisor", "stop_supervisor"]
