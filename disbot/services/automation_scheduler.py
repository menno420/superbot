"""The clock: sends what is planned, and never sends one planned moment twice.

One supervised task looks every 30 seconds at the rules that are due. Between the plan
and the message there are two gates, and both are database writes that only one bot can
win, because two bots run side by side for a moment at every update:

1. **Claim** (:func:`utils.db.automation.claim_slot`): one run per planned moment, with
   the next moment planned in the same transaction.
2. **Take** (:func:`utils.db.automation.begin_sending`): the run goes from ``queued`` to
   ``running`` directly before sending.

A ``queued`` run is proven not sent, so after a crash it is picked up again while it is
not too late. A ``running`` run may be in the channel, so it is never repeated: if
nothing is heard of it, it becomes ``unknown``. A post is sometimes lost that way; it
never comes twice.

Each rule and each run is handled on its own: one that breaks does not stop the others.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import aiohttp
import discord

from core.runtime import usage
from services import scheduled_posts
from services.audit_events import emit_audit_action
from services.automation_executor import AutomationRunResult, execute_rule
from utils import db as database
from utils import schedule_times
from utils.db import automation as db

logger = logging.getLogger("bot.services.automation_scheduler")

_DEFAULT_POLL_SECONDS = 30

#: One message may not hold up all the others. After this it is ``unknown``.
_SEND_SECONDS = 60.0

#: discord.py waits at least a second before it tries a failed request again. An error
#: that comes sooner is therefore about the first try.
_FIRST_TRY_SECONDS = 1.0


@dataclass
class SchedulerCounters:
    """Snapshot of scheduler observability counters."""

    polls: int = 0
    rules_seen: int = 0
    rules_claimed: int = 0
    rules_skipped_quiet_hours: int = 0
    rules_skipped_collision: int = 0
    rules_succeeded: int = 0
    rules_failed: int = 0
    rules_missed: int = 0
    rules_unknown: int = 0
    rules_auto_disabled: int = 0
    last_poll_at: datetime | None = None
    last_error: str | None = None

    def snapshot(self) -> dict[str, Any]:
        return {
            "polls": self.polls,
            "rules_seen": self.rules_seen,
            "rules_claimed": self.rules_claimed,
            "rules_skipped_quiet_hours": self.rules_skipped_quiet_hours,
            "rules_skipped_collision": self.rules_skipped_collision,
            "rules_succeeded": self.rules_succeeded,
            "rules_failed": self.rules_failed,
            "rules_missed": self.rules_missed,
            "rules_unknown": self.rules_unknown,
            "rules_auto_disabled": self.rules_auto_disabled,
            "last_poll_at": (
                self.last_poll_at.isoformat() if self.last_poll_at else None
            ),
            "last_error": self.last_error,
        }


@dataclass
class AutomationScheduler:
    """Supervised task that drives the executor.

    Construction is side-effect-free; call :meth:`run_forever` from
    a supervised task wrapper (see :func:`spawn_scheduler`).
    """

    bot: Any = None
    poll_interval_seconds: int = _DEFAULT_POLL_SECONDS
    failure_threshold: int = scheduled_posts.STRIKES
    counters: SchedulerCounters = field(default_factory=SchedulerCounters)
    started_at: datetime | None = None
    _stop: asyncio.Event = field(default_factory=asyncio.Event)
    #: Held while one run is in hand.
    _hand: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def stop(self, *, wait: float = 5.0) -> None:
        """Start nothing new, and wait shortly for the message that is on its way.

        Called before the runtime lock is released: the next bot takes over at that
        moment, and a message that this one can not finish is lost.
        """
        self._stop.set()
        try:
            await asyncio.wait_for(self._hand.acquire(), timeout=wait)
        except asyncio.TimeoutError:
            logger.warning("automation_scheduler: stopped with a message in hand")

    def _closing(self) -> bool:
        return self._stop.is_set() or self.bot is None or self.bot.is_closed()

    async def run_forever(self) -> None:
        """The supervised loop."""
        self.started_at = _now_utc()
        logger.info(
            "automation_scheduler: starting (poll_interval=%ds, failure_threshold=%d)",
            self.poll_interval_seconds,
            self.failure_threshold,
        )
        try:
            while not self._stop.is_set():
                try:
                    await self.tick()
                except Exception as exc:  # noqa: BLE001 — loop boundary
                    self._note_error("tick", exc)
                try:
                    await asyncio.wait_for(
                        self._stop.wait(),
                        timeout=self.poll_interval_seconds,
                    )
                except asyncio.TimeoutError:
                    pass
        finally:
            logger.info("automation_scheduler: stopped")

    def _note_error(self, where: str, exc: Exception) -> None:
        self.counters.last_error = f"{type(exc).__name__}: {exc}"
        logger.error("automation_scheduler: %s failed", where, exc_info=exc)

    async def tick(self) -> None:
        """One look at the plan. Exposed for direct testing."""
        self.counters.polls += 1
        self.counters.last_poll_at = _now_utc()
        # Before Discord is connected there is no server to send to. A server in an
        # outage is left out as well: its posts wait, or become "missed".
        if self._closing() or not self.bot.is_ready():
            return
        guild_ids = [g.id for g in self.bot.guilds if not g.unavailable]

        await db.settle_old_runs(_now_utc(), grace=schedule_times.GRACE)

        due = await db.due_rules(_now_utc(), guild_ids)
        self.counters.rules_seen += len(due)
        for rule in due:
            if self._closing():
                return
            try:
                await self._claim(rule)
            except Exception as exc:  # noqa: BLE001 — one rule, not the others
                self._note_error(f"claiming rule {rule['id']}", exc)

        for run in await db.queued_runs(guild_ids):
            if self._closing():
                return
            async with self._hand:
                try:
                    await self._send(run)
                except Exception as exc:  # noqa: BLE001 — one run, not the others
                    self._note_error(f"run {run['id']}", exc)

    async def _claim(self, rule: dict[str, Any]) -> None:
        """Gate 1: this moment is ours, and the next one is planned."""
        rule_id, guild_id = int(rule["id"]), int(rule["guild_id"])
        kind, config = rule["trigger_kind"], rule["trigger_config"]
        planned, now = rule["next_run_at"], _now_utc()
        if kind == "interval" and not config.get("start_at"):
            # Rules from before the fixed start: count on from the planned moment.
            config = {**config, "start_at": planned.isoformat()}
        try:
            following = schedule_times.next_slot(kind, config, rule["timezone"], now)
            too_late = now - planned > schedule_times.grace(kind, config)
        except Exception as exc:  # noqa: BLE001 — a plan that can not be read
            self._note_error(f"planning rule {rule_id}", exc)
            await self._stop_rule(rule, "broken")
            return

        status = "queued"
        if _in_quiet_hours(rule):
            status = "skipped"
        elif too_late:
            status = "missed"
        run_id = await db.claim_slot(
            rule_id,
            guild_id,
            expected=planned,
            status=status,
            next_run_at=following,
            now=now,
        )
        if run_id is None:
            self.counters.rules_skipped_collision += 1
        elif status == "queued":
            self.counters.rules_claimed += 1
        elif status == "missed":
            self.counters.rules_missed += 1
        else:
            self.counters.rules_skipped_quiet_hours += 1

    async def _send(self, run: dict[str, Any]) -> None:
        """Check, gate 2, send once, and write down what came of it."""
        run_id, guild_id = int(run["id"]), int(run["guild_id"])
        rule = await db.get_rule(int(run["rule_id"]))
        guild = self.bot.get_guild(guild_id)
        if rule is None or not rule["enabled"] or guild is None or guild.unavailable:
            return
        late = schedule_times.grace(rule["trigger_kind"], rule["trigger_config"])
        if _now_utc() - run["scheduled_for"] > late:
            if await db.finish_run(run_id, guild_id, was=("queued",), status="missed"):
                self.counters.rules_missed += 1
            return

        if _in_quiet_hours(rule):  # it waited, and they began meanwhile
            if await db.finish_run(run_id, guild_id, was=("queued",), status="skipped"):
                self.counters.rules_skipped_quiet_hours += 1
            return

        prepared = None
        if rule["action_kind"] == "send_message":
            try:
                prepared = await scheduled_posts.prepare(rule, guild)
            except scheduled_posts.TryLaterError as exc:
                logger.info("automation_scheduler: run %d waits: %s", run_id, exc)
                return
            except scheduled_posts.CannotPostError as exc:
                await self._failed(run, rule, guild, "queued", exc.reason, exc.words)
                return

        if self._closing() or not await db.begin_sending(
            run_id,
            guild_id,
            seen=rule["updated_at"],
            now=_now_utc(),
            grace=late,
        ):
            return
        if self._closing():  # closed while that was written: nothing left yet
            await self._not_sent(run, rule)
            return
        started = time.monotonic()
        scope = usage.Scope(usage.identity("automation", run_id), guild_id, "system")
        with (
            usage.bind(scope),
            usage.observe("job", "automation.run", unique=True) as observed,
        ):
            try:
                result = await asyncio.wait_for(
                    execute_rule(
                        rule,
                        dry_run=False,
                        bot=self.bot,
                        guild=guild,
                        actor_id=rule.get("created_by"),
                        prepared=prepared,
                        nonce=f"p{run_id}",
                        scheduled_for=run["scheduled_for"],
                    ),
                    timeout=_SEND_SECONDS,
                )
            except asyncio.TimeoutError as exc:
                result = AutomationRunResult(
                    rule_id=int(rule["id"]),
                    guild_id=guild_id,
                    action_kind=rule["action_kind"],
                    status="failure",
                    dry_run=False,
                    error="no answer from Discord",
                    exc=exc,
                )
            if result.status != "success":
                observed.outcome = "error"
        await self._write_down(run, rule, guild, result, time.monotonic() - started)

    async def _write_down(
        self,
        run: dict[str, Any],
        rule: dict[str, Any],
        guild: discord.Guild,
        result: AutomationRunResult,
        seconds: float,
    ) -> None:
        run_id, guild_id = int(run["id"]), int(run["guild_id"])
        if result.status == "success":
            # "unknown" as well: another bot may have given up on this one already.
            if await db.finish_run(
                run_id,
                guild_id,
                was=("running", "unknown"),
                status="success",
                message_id=result.result_summary.get("message_id"),
                result_summary=result.result_summary,
            ):
                self.counters.rules_succeeded += 1
                await db.reset_failure_count(int(rule["id"]), guild_id)
            return
        meaning = _meaning(result.exc, seconds)
        if meaning == "not_sent":
            await self._not_sent(run, rule)
        elif meaning == "unknown":
            if await db.finish_run(
                run_id,
                guild_id,
                was=("running",),
                status="unknown",
                error=result.error,
            ):
                self.counters.rules_unknown += 1
        else:
            if rule["action_kind"] in {"assign_role", "remove_role"}:
                reason = "failed"
                words = (
                    "Check the member and role, my Manage Roles permission "
                    "and my highest role before trying again."
                )
            else:
                reason, words = _refusal(result.exc)
            await self._failed(
                run,
                rule,
                guild,
                "running",
                reason,
                words,
                error=result.error,
            )

    async def _not_sent(self, run: dict[str, Any], rule: dict[str, Any]) -> None:
        """Queue it again, unless the rule was moved or stopped in the meantime."""
        async with database.transaction() as conn:
            now = await db.get_rule(int(rule["id"]), conn=conn, lock=True)
            if now is None:
                return
            await db.back_to_queue(int(run["id"]), int(run["guild_id"]), conn=conn)
            if not now["enabled"] or not scheduled_posts.same_plan(rule, now):
                await db.skip_queued(int(now["id"]), int(now["guild_id"]), conn=conn)

    async def _failed(
        self,
        run: dict[str, Any],
        rule: dict[str, Any],
        guild: discord.Guild,
        was: str,
        reason: str,
        words: str,
        *,
        error: str | None = None,
    ) -> None:
        """Close the run as failed, count it, and tell somebody.

        Only the bot that closed the run counts and tells.
        """
        if not await db.finish_run(
            int(run["id"]),
            int(run["guild_id"]),
            was=(was,),
            status="failure",
            error=error or words,
        ):
            return
        self.counters.rules_failed += 1
        count, stopped = await db.record_failure(
            int(rule["id"]),
            int(rule["guild_id"]),
            words,
            seen=rule["updated_at"],
            limit=1 if reason == "channel_gone" else self.failure_threshold,
            reason=reason,
        )
        if stopped:
            await self._note_stopped(rule, reason)
        if count == 1:
            await scheduled_posts.tell(guild, rule, words, stopped=stopped)

    async def _stop_rule(self, rule: dict[str, Any], reason: str) -> None:
        """Switch off a rule whose plan can not be read, unless it just changed."""
        async with database.transaction() as conn:
            now = await db.get_rule(int(rule["id"]), conn=conn, lock=True)
            if (
                now is None
                or not now["enabled"]
                or now["updated_at"] != rule["updated_at"]
            ):
                return
            await db.set_enabled(
                int(now["id"]),
                int(now["guild_id"]),
                False,
                paused_reason=reason,
                conn=conn,
            )
        await self._note_stopped(rule, reason)
        guild = self.bot.get_guild(int(rule["guild_id"]))
        if guild is not None:
            words = "I could not read its time. Choose the time again."
            await scheduled_posts.tell(guild, rule, words, stopped=True)

    async def _note_stopped(self, rule: dict[str, Any], reason: str) -> None:
        self.counters.rules_auto_disabled += 1
        logger.warning(
            "automation_scheduler: rule_id=%d switched off (%s)",
            rule["id"],
            reason,
        )
        await emit_audit_action(
            mutation_id=str(uuid.uuid4()),
            subsystem="automation",
            mutation_type="set_enabled",
            target=f"rule:{rule['name']}",
            scope="guild",
            guild_id=int(rule["guild_id"]),
            prev_value="True",
            new_value=f"False ({reason})",
            actor_id=None,
            actor_type="system",
            occurred_at=_now_utc(),
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _meaning(exc: Exception | None, seconds: float) -> str:
    """What an error during sending says: ``refused``, ``unknown`` or ``not_sent``.

    Only ``not_sent`` is tried again, so it needs certainty.
    """
    if isinstance(exc, discord.RateLimited):
        return "not_sent"
    if isinstance(exc, discord.HTTPException):
        if exc.status == 429:
            return "not_sent"
        return "refused" if 400 <= exc.status < 500 else "unknown"
    if isinstance(exc, RuntimeError) and "Session is closed" in str(exc):
        # The bot is closing. Later than the first try, an earlier try may have
        # reached Discord.
        return "not_sent" if seconds < _FIRST_TRY_SECONDS else "unknown"
    if isinstance(exc, (OSError, asyncio.TimeoutError, aiohttp.ClientError)):
        return "unknown"
    return "refused"


def _refusal(exc: Exception | None) -> tuple[str, str]:
    """The ``paused_reason`` and the words for the staff."""
    if isinstance(exc, scheduled_posts.CannotPostError):
        return exc.reason, exc.words
    if isinstance(exc, discord.HTTPException):
        if exc.code == 10003:  # Unknown Channel
            return "channel_gone", "Its channel is gone. Choose another channel for it."
        if exc.status == 403:
            return (
                "not_allowed",
                "I am not allowed to write in its channel. Give me Send Messages "
                "there, or choose another channel.",
            )
    return "failed", "Discord did not accept it. Look at the message and the channel."


def _in_quiet_hours(rule: dict[str, Any]) -> bool:
    """Return True when the current UTC hour falls inside
    ``trigger_config['quiet_hours']``.

    ``quiet_hours`` is a ``[start_hour, end_hour]`` pair. The range
    is inclusive at the start, exclusive at the end. Wrap-around
    (e.g. ``[22, 6]``) is supported.
    """
    qh = rule.get("trigger_config", {}).get("quiet_hours")
    if not qh:
        return False
    try:
        start = int(qh[0])
        end = int(qh[1])
    except (TypeError, ValueError, IndexError):
        return False
    hour = _now_utc().hour
    if start <= end:
        return start <= hour < end
    return hour >= start or hour < end


# ---------------------------------------------------------------------------
# Diagnostics registration
# ---------------------------------------------------------------------------


_INSTANCE: AutomationScheduler | None = None


def get_or_create(bot: Any | None = None) -> AutomationScheduler:
    """Return the singleton scheduler, instantiating if needed."""
    global _INSTANCE
    if _INSTANCE is None:
        _INSTANCE = AutomationScheduler(bot=bot)
    elif bot is not None and _INSTANCE.bot is None:
        _INSTANCE.bot = bot
    return _INSTANCE


def last_sign_of_life() -> datetime | None:
    """When the clock last looked at the plan. ``None``: it is not running."""
    clock = _INSTANCE
    if clock is None or clock.started_at is None or clock._stop.is_set():
        return None
    return clock.counters.last_poll_at or clock.started_at


async def stop_clock() -> None:
    """Stop the clock of this process, if it runs. See :meth:`~AutomationScheduler.stop`."""
    if _INSTANCE is not None:
        await _INSTANCE.stop()


def _diagnostics_snapshot() -> dict[str, Any]:
    if _INSTANCE is None:
        return {"running": False}
    snap = _INSTANCE.counters.snapshot()
    snap["running"] = last_sign_of_life() is not None
    snap["poll_interval_seconds"] = _INSTANCE.poll_interval_seconds
    snap["failure_threshold"] = _INSTANCE.failure_threshold
    return snap


def register_diagnostics() -> None:
    """Register the snapshot under ``automation_scheduler``.

    Idempotent: a re-registration just overwrites the provider so
    the diagnostics surface always points at the active instance.
    """
    from services import diagnostics_service

    diagnostics_service.register(
        "automation_scheduler",
        _diagnostics_snapshot,
    )


# ---------------------------------------------------------------------------
# Spawn helper
# ---------------------------------------------------------------------------


def spawn_scheduler(bot: Any | None = None, *, force: bool = False) -> Any | None:
    """Spawn the scheduler as a supervised task.

    Returns the asyncio.Task so the cog can hold a reference, or
    ``None`` if the ``AUTOMATION_SCHEDULER_ENABLED`` env flag is
    unset/false and ``force=False``. The flag defaults to ``"false"``
    so production never spawns the loop without an explicit operator
    opt-in.
    """
    import os

    if not force:
        flag = os.getenv("AUTOMATION_SCHEDULER_ENABLED", "false").lower()
        if flag not in ("true", "1", "yes", "on"):
            logger.info(
                "automation_scheduler: spawn skipped — "
                "AUTOMATION_SCHEDULER_ENABLED is %r (set to 'true' to enable)",
                flag,
            )
            register_diagnostics()
            return None

    from core.runtime import tasks

    scheduler = get_or_create(bot)
    register_diagnostics()
    return tasks.spawn(
        "automation_scheduler",
        scheduler.run_forever(),
    )


__all__ = [
    "AutomationScheduler",
    "SchedulerCounters",
    "get_or_create",
    "last_sign_of_life",
    "register_diagnostics",
    "spawn_scheduler",
    "stop_clock",
]
