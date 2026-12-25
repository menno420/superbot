"""Behavioural tests for ``bot1._drive_close_on_lifecycle_request``.

The close-driver is the single executor for both SIGTERM-driven
shutdown and ``!restart``-driven restart: cogs and signal handlers
only record intent via ``core.runtime.lifecycle``; this watchdog turns
that intent into ``bot.close()`` so ``main()``'s finally block can run
cleanup.

These tests verify the close-driver contract without booting the real
bot, by monkeypatching the module-level ``bot`` and ``reporter`` that
the driver reads from globals at call time.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

import bot1
from core.runtime import lifecycle


@pytest.fixture(autouse=True)
def _reset_lifecycle_state() -> None:
    """Match the lifecycle test suite — autouse so module-level state
    cannot leak between cases (the lifecycle module holds a process-wide
    phase, pending request, and event buffer)."""
    lifecycle.reset_for_tests()
    yield
    lifecycle.reset_for_tests()


@pytest.fixture(autouse=True)
def _isolate_early_lock_release(monkeypatch: pytest.MonkeyPatch):
    """The close-driver now releases the runtime lock + signals the
    heartbeat to stop early (LP-4 fast deploy handoff). These tests run
    without a DB pool, so stub the release to a no-op AsyncMock and reset
    the module-level heartbeat-stop event between cases. The dedicated
    ordering test installs its own spy over this stub."""
    from unittest.mock import AsyncMock

    # Imported here because the first import can take longer than these tests wait;
    # in the running bot main() has imported it long before.
    from services import automation_scheduler

    monkeypatch.setattr(automation_scheduler, "stop_clock", AsyncMock())
    monkeypatch.setattr(bot1._runtime, "release_lock_best_effort", AsyncMock())
    bot1._heartbeat_stop.clear()
    yield
    bot1._heartbeat_stop.clear()


class _FakeBot:
    """Minimal stand-in for ``commands.Bot`` exposing only ``close``."""

    def __init__(self) -> None:
        self.close_calls = 0

    async def close(self) -> None:
        self.close_calls += 1


class _FakeReporter:
    def __init__(self) -> None:
        self.calls: list[Any] = []

    async def on_lifecycle_close_beginning(self, pending: Any) -> None:
        self.calls.append(("close_beginning", pending))


def _install_fast_poll(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the driver loop iterate fast enough to fit a test."""
    monkeypatch.setattr(bot1, "_LIFECYCLE_CLOSE_POLL_INTERVAL", 0.01)


@pytest.mark.asyncio
async def test_shutdown_pending_drives_bot_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SIGTERM intent (``request_shutdown``) must reach ``bot.close()``.

    This is the regression this PR exists to fix: previously the driver
    only acted on restart intent, so a plain shutdown left the bot in
    DRAINING with ``bot.start(...)`` never unwinding.
    """
    fake_bot = _FakeBot()
    monkeypatch.setattr(bot1, "bot", fake_bot)
    monkeypatch.setattr(bot1, "reporter", None)
    _install_fast_poll(monkeypatch)

    lifecycle.set_phase(lifecycle.Phase.RUNNING)
    lifecycle.request_shutdown(reason="sigterm")
    assert lifecycle.get_phase() is lifecycle.Phase.DRAINING

    await asyncio.wait_for(bot1._drive_close_on_lifecycle_request(), timeout=2.0)

    assert fake_bot.close_calls == 1


@pytest.mark.asyncio
async def test_restart_pending_drives_bot_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``!restart`` intent (``request_restart``) must still reach
    ``bot.close()`` — the generalised driver must not regress the
    behaviour the old restart-only driver provided."""
    fake_bot = _FakeBot()
    monkeypatch.setattr(bot1, "bot", fake_bot)
    monkeypatch.setattr(bot1, "reporter", None)
    _install_fast_poll(monkeypatch)

    lifecycle.set_phase(lifecycle.Phase.RUNNING)
    lifecycle.request_restart(reason="!restart", actor="op")
    assert lifecycle.get_phase() is lifecycle.Phase.DRAINING

    await asyncio.wait_for(bot1._drive_close_on_lifecycle_request(), timeout=2.0)

    assert fake_bot.close_calls == 1


@pytest.mark.asyncio
async def test_no_close_when_phase_past_draining(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pending request alone is not enough — the driver must wait
    until the phase reaches DRAINING.  Once cleanup has already started
    (SHUTTING_DOWN), firing close again would re-enter the teardown
    path."""
    fake_bot = _FakeBot()
    monkeypatch.setattr(bot1, "bot", fake_bot)
    monkeypatch.setattr(bot1, "reporter", None)
    _install_fast_poll(monkeypatch)

    lifecycle.set_phase(lifecycle.Phase.RUNNING)
    lifecycle.request_shutdown(reason="sigterm")
    lifecycle.set_phase(
        lifecycle.Phase.SHUTTING_DOWN,
        reason="finalizer_started",
    )
    assert lifecycle.get_pending() is not None
    assert lifecycle.get_phase() is lifecycle.Phase.SHUTTING_DOWN

    task = asyncio.create_task(bot1._drive_close_on_lifecycle_request())
    await asyncio.sleep(0.05)
    task.cancel()
    result = await task

    assert result is None
    assert fake_bot.close_calls == 0


@pytest.mark.asyncio
async def test_webhook_fires_before_bot_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Operators must see the close-beginning embed before the bot
    starts tearing down — verifies call ordering and that the
    reporter receives the actual ``PendingShutdown`` object."""
    order: list[str] = []

    class OrderedBot:
        async def close(self) -> None:
            order.append("close")

    class OrderedReporter:
        async def on_lifecycle_close_beginning(self, pending: Any) -> None:
            order.append("webhook")
            assert pending.kind == "shutdown"
            assert pending.reason == "sigterm"

    monkeypatch.setattr(bot1, "bot", OrderedBot())
    monkeypatch.setattr(bot1, "reporter", OrderedReporter())
    _install_fast_poll(monkeypatch)

    lifecycle.set_phase(lifecycle.Phase.RUNNING)
    lifecycle.request_shutdown(reason="sigterm")

    await asyncio.wait_for(bot1._drive_close_on_lifecycle_request(), timeout=2.0)

    assert order == ["webhook", "close"]


@pytest.mark.asyncio
async def test_close_driver_releases_lock_and_stops_heartbeat_before_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """LP-4 fast deploy handoff (the ~85s-downtime fix): the driver must
    drop the runtime lock and signal the heartbeat to stop BEFORE the slow
    bot.close(), so a platform SIGKILL mid-drain cannot leave the singleton
    lock wedged for its ~90s stale TTL."""
    order: list[str] = []

    class OrderedBot:
        async def close(self) -> None:
            order.append("close")

    async def _spy_release(*_a: Any, **_kw: Any) -> None:
        order.append("release")

    monkeypatch.setattr(bot1, "bot", OrderedBot())
    monkeypatch.setattr(bot1, "reporter", None)
    monkeypatch.setattr(bot1._runtime, "release_lock_best_effort", _spy_release)
    _install_fast_poll(monkeypatch)

    assert not bot1._heartbeat_stop.is_set()
    lifecycle.set_phase(lifecycle.Phase.RUNNING)
    lifecycle.request_shutdown(reason="sigterm")

    await asyncio.wait_for(bot1._drive_close_on_lifecycle_request(), timeout=2.0)

    assert order == ["release", "close"], order
    assert bot1._heartbeat_stop.is_set(), (
        "driver must set the heartbeat stop-event so the heartbeat loop "
        "treats the released lock as an intentional shutdown, not a reclaim"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("fails", [False, True])
async def test_the_clock_for_posts_stops_before_the_lock_is_released(
    monkeypatch: pytest.MonkeyPatch,
    fails: bool,
) -> None:
    """From the release on the next bot sends the planned posts. A message this bot
    begins after that would be cut off by its own close, and be lost."""
    from services import automation_scheduler

    order: list[str] = []

    async def _stop() -> None:
        order.append("clock")
        if fails:
            raise RuntimeError("no")

    async def _release() -> None:
        order.append("release")

    monkeypatch.setattr(automation_scheduler, "stop_clock", _stop)
    monkeypatch.setattr(bot1._runtime, "release_lock_best_effort", _release)
    monkeypatch.setattr(bot1, "bot", _FakeBot())
    monkeypatch.setattr(bot1, "reporter", None)
    _install_fast_poll(monkeypatch)
    lifecycle.set_phase(lifecycle.Phase.RUNNING)
    lifecycle.request_shutdown(reason="sigterm")

    await asyncio.wait_for(bot1._drive_close_on_lifecycle_request(), timeout=2.0)

    assert order == ["clock", "release"]


@pytest.mark.asyncio
async def test_close_driver_increments_close_metric_with_kind_label(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each close-driver invocation increments
    ``lifecycle_close_driver_total{kind=...}`` so operators can alert
    on unexpected close/restart rates from Prometheus."""
    from services import metrics as _metrics

    fake_bot = _FakeBot()
    monkeypatch.setattr(bot1, "bot", fake_bot)
    monkeypatch.setattr(bot1, "reporter", None)
    _install_fast_poll(monkeypatch)

    before = _metrics.lifecycle_close_driver_total.labels(kind="shutdown")._value.get()

    lifecycle.set_phase(lifecycle.Phase.RUNNING)
    lifecycle.request_shutdown(reason="sigterm")

    await asyncio.wait_for(bot1._drive_close_on_lifecycle_request(), timeout=2.0)

    after = _metrics.lifecycle_close_driver_total.labels(kind="shutdown")._value.get()
    assert after == before + 1


def _histogram_count_and_sum(histogram_child) -> tuple[float, float]:
    """Read (count, sum) from a Prometheus Histogram label child.

    Histogram does not expose a public ``_count`` attribute — the count
    is the +Inf bucket value.  Using ``collect()`` here so the assertion
    is decoupled from prometheus_client's internal layout.
    """
    samples = next(iter(histogram_child.collect())).samples
    count = next(s.value for s in samples if s.name.endswith("_count"))
    total = next(s.value for s in samples if s.name.endswith("_sum"))
    return count, total


@pytest.mark.asyncio
async def test_close_driver_observes_close_duration_histogram(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each successful bot.close() observation lands in
    ``lifecycle_close_duration_seconds{kind=...}`` so operators can
    alert on a sustained drift towards higher buckets before close
    actually hits the bounded timeout."""
    from services import metrics as _metrics

    fake_bot = _FakeBot()
    monkeypatch.setattr(bot1, "bot", fake_bot)
    monkeypatch.setattr(bot1, "reporter", None)
    _install_fast_poll(monkeypatch)

    histogram = _metrics.lifecycle_close_duration_seconds.labels(kind="shutdown")
    before_count, before_sum = _histogram_count_and_sum(histogram)

    lifecycle.set_phase(lifecycle.Phase.RUNNING)
    lifecycle.request_shutdown(reason="sigterm")

    await asyncio.wait_for(bot1._drive_close_on_lifecycle_request(), timeout=2.0)

    after_count, after_sum = _histogram_count_and_sum(histogram)
    assert after_count == before_count + 1
    # Healthy close completes in well under 1s; bound under the timeout
    # to avoid CI scheduler jitter false positives.
    assert (after_sum - before_sum) < bot1.LIFECYCLE_CLOSE_TIMEOUT_SECONDS


@pytest.mark.asyncio
async def test_close_timeout_observes_full_timeout_in_duration_histogram(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The force-exit timeout path must observe the full timeout value
    before calling ``os._exit`` so a Prometheus scrape arriving in the
    millisecond window before exit can distinguish "close hung" from
    "close took 0s and the process died for unrelated reasons"."""
    from services import metrics as _metrics

    class HangingBot:
        async def close(self) -> None:
            await asyncio.sleep(60.0)

    monkeypatch.setattr(bot1, "bot", HangingBot())
    monkeypatch.setattr(bot1, "reporter", None)
    monkeypatch.setattr(bot1, "LIFECYCLE_CLOSE_TIMEOUT_SECONDS", 0.05)
    _install_fast_poll(monkeypatch)

    class _ForceExit(BaseException):
        pass

    def _fake_exit(_code: int) -> None:
        raise _ForceExit

    monkeypatch.setattr(bot1.os, "_exit", _fake_exit)

    histogram = _metrics.lifecycle_close_duration_seconds.labels(kind="shutdown")
    before_count, before_sum = _histogram_count_and_sum(histogram)

    lifecycle.set_phase(lifecycle.Phase.RUNNING)
    lifecycle.request_shutdown(reason="sigterm")

    with pytest.raises(_ForceExit):
        await asyncio.wait_for(
            bot1._drive_close_on_lifecycle_request(),
            timeout=2.0,
        )

    after_count, after_sum = _histogram_count_and_sum(histogram)
    assert after_count == before_count + 1
    # Observation is the timeout constant (0.05s in this test) — that
    # exact value is what marks "force-exit" in dashboards.
    assert (after_sum - before_sum) == pytest.approx(0.05, abs=0.001)


@pytest.mark.asyncio
async def test_close_driver_metric_uses_restart_kind_for_restart_intent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Restart and shutdown invocations land on distinct label series so
    operators can graph them separately."""
    from services import metrics as _metrics

    fake_bot = _FakeBot()
    monkeypatch.setattr(bot1, "bot", fake_bot)
    monkeypatch.setattr(bot1, "reporter", None)
    _install_fast_poll(monkeypatch)

    before = _metrics.lifecycle_close_driver_total.labels(kind="restart")._value.get()

    lifecycle.set_phase(lifecycle.Phase.RUNNING)
    lifecycle.request_restart(reason="!restart", actor="op")

    await asyncio.wait_for(bot1._drive_close_on_lifecycle_request(), timeout=2.0)

    after = _metrics.lifecycle_close_driver_total.labels(kind="restart")._value.get()
    assert after == before + 1


@pytest.mark.asyncio
async def test_close_driver_records_close_executing_lifecycle_event(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The close-driver records a ``close_executing`` lifecycle event
    right before ``bot.close()`` so ``!platform runtime`` distinguishes
    "intent recorded but executor never ran" from "executor ran".

    Asserts both that the event exists and that it carries the kind in
    metadata, so the event is informative without requiring a custom
    embed.
    """
    fake_bot = _FakeBot()
    monkeypatch.setattr(bot1, "bot", fake_bot)
    monkeypatch.setattr(bot1, "reporter", None)
    _install_fast_poll(monkeypatch)

    lifecycle.set_phase(lifecycle.Phase.RUNNING)
    lifecycle.request_shutdown(reason="sigterm", actor="signal_handler")

    await asyncio.wait_for(bot1._drive_close_on_lifecycle_request(), timeout=2.0)

    event_names = [e.name for e in lifecycle.get_recent_events()]
    assert "close_executing" in event_names
    close_event = next(
        e for e in lifecycle.get_recent_events() if e.name == "close_executing"
    )
    assert close_event.metadata == {"kind": "shutdown"}
    assert close_event.actor == "signal_handler"
    assert close_event.reason == "sigterm"


@pytest.mark.asyncio
async def test_idle_cancellation_exits_cleanly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With no pending lifecycle request the driver polls indefinitely;
    cancellation while idle must exit cleanly (no exception escapes).

    The supervisor's ``cancel_all()`` calls ``task.cancel()`` on every
    supervised task at shutdown and then awaits them in a 5 s drain
    window.  Catching ``CancelledError`` and returning ``None`` keeps
    the supervisor's drain summary clean (no spurious failures in the
    on-error hook)."""
    fake_bot = _FakeBot()
    monkeypatch.setattr(bot1, "bot", fake_bot)
    monkeypatch.setattr(bot1, "reporter", None)
    _install_fast_poll(monkeypatch)

    assert lifecycle.get_pending() is None

    task = asyncio.create_task(bot1._drive_close_on_lifecycle_request())
    await asyncio.sleep(0.05)
    task.cancel()
    result = await task

    assert result is None
    assert fake_bot.close_calls == 0


@pytest.mark.asyncio
async def test_close_timeout_force_exits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When ``bot.close()`` hangs past the timeout the driver must
    invoke ``os._exit(1)`` so the orchestrator respawns rather than
    leaving the runtime lock wedged until its 90 s TTL."""

    class HangingBot:
        async def close(self) -> None:
            await asyncio.sleep(60.0)

    monkeypatch.setattr(bot1, "bot", HangingBot())
    monkeypatch.setattr(bot1, "reporter", None)
    monkeypatch.setattr(bot1, "LIFECYCLE_CLOSE_TIMEOUT_SECONDS", 0.05)
    _install_fast_poll(monkeypatch)

    exit_calls: list[int] = []

    class _ForceExit(BaseException):
        """Sentinel so the test process itself does not exit."""

    def _fake_exit(code: int) -> None:
        exit_calls.append(code)
        raise _ForceExit

    monkeypatch.setattr(bot1.os, "_exit", _fake_exit)

    lifecycle.set_phase(lifecycle.Phase.RUNNING)
    lifecycle.request_shutdown(reason="sigterm")

    with pytest.raises(_ForceExit):
        await asyncio.wait_for(
            bot1._drive_close_on_lifecycle_request(),
            timeout=2.0,
        )

    assert exit_calls == [1]


@pytest.mark.asyncio
async def test_close_timeout_posts_timeout_webhook_before_os_exit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The wedged-close branch must call
    ``reporter.on_lifecycle_close_timeout`` with the configured timeout
    before ``os._exit(1)``.  Operators see a single dark-red embed in
    the operator channel instead of an unexplained respawn."""

    class HangingBot:
        async def close(self) -> None:
            await asyncio.sleep(60.0)

    order: list[str] = []
    timeout_calls: list[dict[str, Any]] = []

    class TimeoutReporter:
        async def on_lifecycle_close_beginning(self, pending: Any) -> None:
            order.append("beginning")

        async def on_lifecycle_close_timeout(
            self,
            pending: Any,
            *,
            timeout_seconds: float,
        ) -> None:
            order.append("timeout_webhook")
            timeout_calls.append(
                {"pending": pending, "timeout_seconds": timeout_seconds},
            )

    monkeypatch.setattr(bot1, "bot", HangingBot())
    monkeypatch.setattr(bot1, "reporter", TimeoutReporter())
    monkeypatch.setattr(bot1, "LIFECYCLE_CLOSE_TIMEOUT_SECONDS", 0.05)
    _install_fast_poll(monkeypatch)

    class _ForceExit(BaseException):
        pass

    def _fake_exit(_code: int) -> None:
        order.append("os._exit")
        raise _ForceExit

    monkeypatch.setattr(bot1.os, "_exit", _fake_exit)

    lifecycle.set_phase(lifecycle.Phase.RUNNING)
    lifecycle.request_shutdown(reason="sigterm", actor="signal_handler")

    with pytest.raises(_ForceExit):
        await asyncio.wait_for(
            bot1._drive_close_on_lifecycle_request(),
            timeout=2.0,
        )

    assert order == ["beginning", "timeout_webhook", "os._exit"]
    assert len(timeout_calls) == 1
    assert timeout_calls[0]["timeout_seconds"] == 0.05
    pending = timeout_calls[0]["pending"]
    assert pending.kind == "shutdown"
    assert pending.actor == "signal_handler"


@pytest.mark.asyncio
async def test_close_timeout_webhook_failure_does_not_block_os_exit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stalled / raising timeout webhook must not delay os._exit —
    the driver wraps the call in asyncio.wait_for + try/except + DEBUG
    log so the orchestrator handoff is never blocked by the operator
    channel."""

    class HangingBot:
        async def close(self) -> None:
            await asyncio.sleep(60.0)

    class StuckReporter:
        async def on_lifecycle_close_beginning(self, pending: Any) -> None:
            return

        async def on_lifecycle_close_timeout(
            self,
            pending: Any,
            *,
            timeout_seconds: float,
        ) -> None:
            await asyncio.sleep(60.0)  # would block forever

    monkeypatch.setattr(bot1, "bot", HangingBot())
    monkeypatch.setattr(bot1, "reporter", StuckReporter())
    monkeypatch.setattr(bot1, "LIFECYCLE_CLOSE_TIMEOUT_SECONDS", 0.05)
    _install_fast_poll(monkeypatch)

    exit_calls: list[int] = []

    class _ForceExit(BaseException):
        pass

    def _fake_exit(code: int) -> None:
        exit_calls.append(code)
        raise _ForceExit

    monkeypatch.setattr(bot1.os, "_exit", _fake_exit)

    lifecycle.set_phase(lifecycle.Phase.RUNNING)
    lifecycle.request_shutdown(reason="sigterm")

    with pytest.raises(_ForceExit):
        await asyncio.wait_for(
            bot1._drive_close_on_lifecycle_request(),
            timeout=3.0,
        )

    assert exit_calls == [1]


@pytest.mark.asyncio
async def test_close_timeout_records_lifecycle_event_with_timeout_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The timeout branch records a ``close_timeout`` event in the
    ring buffer with ``timeout_seconds`` metadata so the ``!lc`` /
    /lifecycle dump shows what budget the driver used."""

    class HangingBot:
        async def close(self) -> None:
            await asyncio.sleep(60.0)

    monkeypatch.setattr(bot1, "bot", HangingBot())
    monkeypatch.setattr(bot1, "reporter", None)
    monkeypatch.setattr(bot1, "LIFECYCLE_CLOSE_TIMEOUT_SECONDS", 0.05)
    _install_fast_poll(monkeypatch)

    class _ForceExit(BaseException):
        pass

    def _fake_exit(_code: int) -> None:
        raise _ForceExit

    monkeypatch.setattr(bot1.os, "_exit", _fake_exit)

    lifecycle.set_phase(lifecycle.Phase.RUNNING)
    lifecycle.request_shutdown(reason="sigterm", actor="signal_handler")

    with pytest.raises(_ForceExit):
        await asyncio.wait_for(
            bot1._drive_close_on_lifecycle_request(),
            timeout=2.0,
        )

    names = [e.name for e in lifecycle.get_recent_events()]
    assert "close_timeout" in names
    timeout_event = next(
        e for e in lifecycle.get_recent_events() if e.name == "close_timeout"
    )
    assert timeout_event.metadata == {
        "kind": "shutdown",
        "timeout_seconds": 0.05,
    }


@pytest.mark.asyncio
async def test_close_success_records_close_completed_with_duration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A clean ``bot.close()`` records ``close_completed`` in the ring
    buffer with the measured duration so an operator can confirm the
    driver completed without hitting the wedge path."""
    fake_bot = _FakeBot()
    monkeypatch.setattr(bot1, "bot", fake_bot)
    monkeypatch.setattr(bot1, "reporter", None)
    _install_fast_poll(monkeypatch)

    lifecycle.set_phase(lifecycle.Phase.RUNNING)
    lifecycle.request_shutdown(reason="sigterm")

    await asyncio.wait_for(bot1._drive_close_on_lifecycle_request(), timeout=2.0)

    names = [e.name for e in lifecycle.get_recent_events()]
    assert names[-1] == "close_completed"
    completed = lifecycle.get_recent_events()[-1]
    assert completed.metadata["kind"] == "shutdown"
    duration = completed.metadata["duration_seconds"]
    assert isinstance(duration, float)
    # Fake bot.close returns instantly; observation is near-zero but
    # bounded by the configured timeout.
    assert 0.0 <= duration < bot1.LIFECYCLE_CLOSE_TIMEOUT_SECONDS


def test_should_drive_lifecycle_close_predicate() -> None:
    """Predicate-level coverage so the eligibility logic is exercised
    independently of the polling loop.  Used by tests and source
    invariants to keep the driver logic in one place."""
    assert bot1._should_drive_lifecycle_close() is False

    lifecycle.set_phase(lifecycle.Phase.RUNNING)
    assert bot1._should_drive_lifecycle_close() is False

    lifecycle.request_shutdown(reason="sigterm")
    assert lifecycle.get_phase() is lifecycle.Phase.DRAINING
    assert bot1._should_drive_lifecycle_close() is True

    lifecycle.set_phase(lifecycle.Phase.SHUTTING_DOWN)
    assert bot1._should_drive_lifecycle_close() is False
