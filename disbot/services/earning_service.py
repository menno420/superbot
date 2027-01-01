"""The daily reward and a turn of work: check the wait, pay, note the time.

The command and the button both come here. Each used to have its own copy, and
both paid twice when somebody pressed twice at the same moment.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from core.events import bus
from core.runtime import usage
from services import economy_service, score_service, xp_service
from services.economy_helpers import (
    _DAILY_COOLDOWN,
    _WORK_COOLDOWN,
    JOBS,
    _job_pay,
    _job_unlocked,
    _pick_daily,
)
from utils import db
from utils.cooldowns import check_cooldown
from utils.member_turns import one_at_a_time


@dataclass(frozen=True)
class DailyClaim:
    """What a claim gave, or only ``wait`` when it is too early."""

    wait: int = 0
    amount: int = 0
    tier: str = ""
    emoji: str = ""
    balance: int = 0
    streak: int = 0
    claims: int = 0


@dataclass(frozen=True)
class WorkDone:
    """What a turn of work gave, or why it did not pay."""

    wait: int = 0
    pay: int = 0
    xp: int = 0
    balance: int = 0
    times_before: int = 0
    times: int = 0
    level: int = 0
    leveled_up: bool = False
    unavailable: bool = False
    previous_level: int | None = None


async def claim_daily(user_id: int, guild_id: int) -> DailyClaim:
    """Claim the daily reward; a streak ends after two days without one."""
    claim = await _commit_daily(user_id, guild_id)
    if not claim.wait:
        await _announce_payment(guild_id, user_id, claim.amount, claim.balance, "daily")
    return claim


@one_at_a_time
async def _commit_daily(user_id: int, guild_id: int) -> DailyClaim:
    async with db.transaction() as conn:
        row = await db.ensure_and_get_economy(user_id, guild_id, conn=conn)
        now = int(time.time())
        last = row["last_daily"]
        too_early, seconds = check_cooldown(last, _DAILY_COOLDOWN, now=now)
        if too_early:
            return DailyClaim(wait=seconds)

        kept = last > 0 and now - last <= _DAILY_COOLDOWN * 2
        streak = (row["daily_streak"] if kept else 0) + 1
        amount, tier, emoji = _pick_daily(streak)
        claims = row["daily_count"] + 1
        balance = await economy_service.credit_in_txn(
            conn,
            guild_id,
            user_id,
            amount,
            reason="daily",
            actor_id=user_id,
        )
        await db.set_daily_claim(user_id, guild_id, now, streak, claims, conn=conn)
    return DailyClaim(
        amount=amount,
        tier=tier,
        emoji=emoji,
        balance=balance,
        streak=streak,
        claims=claims,
    )


async def work(
    user_id: int,
    guild_id: int,
    job: str,
    *,
    intake: xp_service.XpIntake | None = None,
) -> WorkDone:
    """Work once in *job*: coins, XP and one more turn of experience in it."""
    # A subscriber can await another task that needs the same member turn.
    # Publish committed facts in order after releasing both locks.
    from services.role_cutover import PAUSED, legacy_blocked

    if legacy_blocked(guild_id) != (intake is not None):
        raise RuntimeError(PAUSED)
    result, award = await _commit_work(user_id, guild_id, job, intake=intake)
    if award is not None:
        await _announce_payment(
            guild_id, user_id, result.pay, result.balance, award.source
        )
        await xp_service.emit_award_events(guild_id, user_id, award)
    return result


@one_at_a_time
async def _commit_work(
    user_id: int, guild_id: int, job: str, *, intake: xp_service.XpIntake | None = None
) -> tuple[WorkDone, xp_service.XpAward | None]:
    async with db.transaction() as conn:
        row = await db.ensure_and_get_economy(user_id, guild_id, conn=conn)
        now = int(time.time())
        too_early, seconds = check_cooldown(row["last_worked"], _WORK_COOLDOWN, now=now)
        if too_early:
            return WorkDone(wait=seconds), None

        data = JOBS.get(job)
        if data is None:
            return WorkDone(unavailable=True), None
        if data["level"] or data["items"]:
            # The panel may predate a reset. Match shop lock order: items before XP.
            inv = (
                await db.get_inventory(user_id, guild_id, conn=conn)
                if data["items"]
                else {}
            )
            progress = await db.get_xp(user_id, guild_id, conn=conn)
            if not _job_unlocked(data, progress["level"], inv):
                return WorkDone(unavailable=True), None

        times = await db.increment_job(user_id, guild_id, job, conn=conn)
        before = times - 1
        pay = _job_pay(job, before)
        xp = data["xp"]
        await score_service.add(
            guild_id, user_id, score_service.JOBS, detail=job, conn=conn
        )
        balance = await economy_service.credit_in_txn(
            conn,
            guild_id,
            user_id,
            pay,
            reason=f"work:{job}",
            actor_id=user_id,
        )
        award = await xp_service.award(
            guild_id=guild_id,
            user_id=user_id,
            amount=xp,
            source=f"work:{job}",
            now=now,
            conn=conn,
            intake=intake,
        )
        await db.set_last_worked(user_id, guild_id, now, conn=conn)
    result = WorkDone(
        pay=pay,
        xp=xp,
        balance=balance,
        times_before=before,
        times=times,
        level=award.new_level,
        leveled_up=award.leveled_up,
        previous_level=award.previous_level,
    )
    return result, award


async def _announce_payment(
    guild_id: int, user_id: int, amount: int, balance: int, reason: str
) -> None:
    """A cancelled listener cannot roll back a claim or reopen its cooldown."""
    usage.committed(guild_id, "economy.credit")
    await bus.emit(
        economy_service.EVT_BALANCE_CHANGED,
        guild_id=guild_id,
        user_id=user_id,
        delta=amount,
        new_balance=balance,
        reason=reason,
    )


__all__ = ["DailyClaim", "WorkDone", "claim_daily", "work"]
