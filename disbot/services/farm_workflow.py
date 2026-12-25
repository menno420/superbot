"""Farm workflow service — the audited write boundary for the idle chicken farm.

Owner-directed task "Idle egg/chicken farm": the bot's first idle activity. Hens
lay eggs over time (pure accrual in :mod:`utils.farm`), you **collect** them for
coins + game XP, and you spend coins on more **chickens** (faster lay rate) and a
bigger **coop** (larger egg cap).

Mirrors :mod:`services.fishing_workflow` / :mod:`services.mining_workflow`
(RS02 / Q-0071): every coin-moving op runs the farm-row write + the coin leg
inside ONE ``db.transaction()`` connection via the conn-aware ``utils/db`` and
``economy_service.*_in_txn`` primitives; the EventBus emission happens **after**
commit. The accrual/pricing math is pure (:mod:`utils.farm`); this service
sequences read → settle → atomic writes → post-commit events.

A subtlety the settle math forces: **buying a chicken settles eggs at the OLD
flock size first**, persisting ``(eggs, now)`` before the new count applies — so
the faster rate only counts going forward, never retroactively.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from core.events import bus
from core.runtime import usage
from services import (
    character_service,
    economy_service,
    game_xp_service,
    score_service,
)
from utils import db, skill_trees
from utils import farm as farm_mod
from utils.member_turns import one_at_a_time

logger = logging.getLogger("bot.farm_workflow")

#: Audit/event reason tags (mirrors "<game>:<action>").
COLLECT_REASON = "farm:collect"
BUY_CHICKEN_REASON = "farm:buy_chicken"
UPGRADE_COOP_REASON = "farm:upgrade_coop"


def _stored_state(
    now: int,
    chickens: int,
    eggs: int,
    ts: int,
    coop: int,
) -> farm_mod.FarmState:
    """Build the stored ``FarmState``, normalizing an uninitialized timestamp.

    A fresh ``chicken_farm`` row defaults ``eggs_updated_at`` to ``0`` (the unix
    epoch). Settling from 1970 would instantly fill the coop — a free full collect
    for every brand-new player — so a zero timestamp means **uninitialized**:
    accrual starts from *now* (an empty coop), never retroactively from 1970. The
    first collect/buy/upgrade then persists a real timestamp. This is the single
    place the normalization lives, used by every read/write path below.
    """
    return farm_mod.FarmState(chickens, eggs, ts or now, coop)


async def _read_farm(
    user_id: int,
    guild_id: int,
    now: int,
) -> tuple[int, int, int, int]:
    """Read the stored farm row, starting the laying clock on first sight.

    An uninitialized farm (``eggs_updated_at == 0``) is normalized to *now* by
    :func:`_stored_state` — but until 2026-12-20 nothing *persisted* that start,
    so every later read normalized to its own *now* again and a brand-new
    farmer's coop stayed at 0 eggs forever (the fresh-server test: one hen at
    "12 eggs/hour", still 0/20 after 9½ minutes). The first read now stores the
    start time once; the write only touches a row whose clock is still 0, so it
    can never clobber a concurrent purchase. Fail-safe: a write error leaves the
    read result intact (the next read tries again).
    """
    chickens, eggs, ts, coop = await db.get_chicken_farm(user_id, guild_id)
    if not ts:
        try:
            await db.start_chicken_farm_clock(user_id, guild_id, now)
        except Exception:  # noqa: BLE001 — a display read must never fail on this
            logger.warning("farm: could not start the laying clock", exc_info=True)
        ts = now
    return chickens, eggs, ts, coop


async def get_state(user_id: int, guild_id: int) -> farm_mod.FarmState:
    """The player's *settled* farm state.

    Accrual is pure (a stored value + a timestamp), so showing the panel never
    needs to persist accrual; the only write is :func:`_read_farm` starting a
    brand-new farm's laying clock once.
    """
    now = int(time.time())
    chickens, eggs, ts, coop = await _read_farm(user_id, guild_id, now)
    return farm_mod.settle(_stored_state(now, chickens, eggs, ts, coop), now)


@dataclass(frozen=True)
class FarmStatus:
    """A settled read plus the deltas the "while you were away" blurb needs."""

    state: farm_mod.FarmState
    #: Eggs accrued since the last action (stored → settled); 0 for a fresh farm.
    eggs_gained: int
    #: Seconds since the last action (``now - stored.updated_at``); 0 for fresh.
    elapsed_seconds: int
    #: True when the coop is at capacity (so the blurb can nudge a collect).
    at_capacity: bool


async def get_status(user_id: int, guild_id: int) -> FarmStatus:
    """Read + settle the farm and report what accrued since the last action.

    Read-only (the same no-persist contract as :func:`get_state`). The deltas are
    measured against the *stored* state, so a fresh farm (normalized to *now*)
    reports ``eggs_gained=0`` / ``elapsed_seconds=0`` — no spurious return-moment.
    """
    now = int(time.time())
    chickens, eggs, ts, coop = await _read_farm(user_id, guild_id, now)
    stored = _stored_state(now, chickens, eggs, ts, coop)
    settled = farm_mod.settle(stored, now)
    return FarmStatus(
        state=settled,
        eggs_gained=max(0, settled.eggs - stored.eggs),
        elapsed_seconds=max(0, now - stored.updated_at),
        at_capacity=settled.eggs
        >= farm_mod.coop_capacity(
            settled.coop_level,
            settled.chickens,
        ),
    )


@dataclass(frozen=True)
class CollectResult:
    """The outcome of a collect — a flag, a message, and the new balance."""

    success: bool
    message: str
    eggs_collected: int = 0
    golden_eggs: int = 0
    coins_earned: int = 0
    new_balance: int | None = None
    #: Inline shared-game level-up notice (set only when collecting crossed one).
    xp_note: str | None = None


@one_at_a_time
async def collect(user_id: int, guild_id: int) -> CollectResult:
    """Collect all settled eggs → coins (the faucet) + game XP.

    Reads + settles the farm, then inside ONE transaction: credits the egg value
    (the credit audits itself via ``credit_in_txn``), resets the coop to empty as
    of *now*, and awards the ``collect_eggs`` game XP. Nothing to collect writes
    nothing. Events emit after commit.
    """
    now = int(time.time())
    chickens, eggs, ts, coop = await _read_farm(user_id, guild_id, now)
    settled = farm_mod.settle(_stored_state(now, chickens, eggs, ts, coop), now)
    if settled.eggs <= 0:
        return CollectResult(
            False,
            "🥚 The coop is empty — your hens need time to lay. Check back soon!",
        )

    has = await character_service.perks_of(guild_id, user_id)
    golden = farm_mod.golden_eggs(settled.eggs)
    payout = skill_trees.more(
        farm_mod.collect_value(settled.eggs) + golden * farm_mod.GOLDEN_VALUE,
        has,
        skill_trees.EGGS,
    )
    async with db.transaction() as conn:
        new_balance = await economy_service.credit_in_txn(
            conn,
            guild_id,
            user_id,
            payout,
            reason=COLLECT_REASON,
            actor_id=user_id,
        )
        await db.set_chicken_farm(
            user_id,
            guild_id,
            settled.chickens,
            0,  # coop emptied
            now,
            settled.coop_level,
            conn=conn,
        )
        await score_service.add(
            guild_id,
            user_id,
            score_service.EGGS,
            settled.eggs,
            conn=conn,
        )
        award = await game_xp_service.award(
            guild_id,
            user_id,
            game=game_xp_service.GAME_FARM,
            action="collect_eggs",
            conn=conn,
        )

    usage.committed(guild_id, "game.farm.collect")
    usage.committed(guild_id, "economy.farm.collect")
    await bus.emit(
        economy_service.EVT_BALANCE_CHANGED,
        guild_id=guild_id,
        user_id=user_id,
        delta=payout,
        new_balance=new_balance,
        reason=COLLECT_REASON,
    )
    xp_note = None
    if award is not None:
        await game_xp_service.emit_award_events(award)
        xp_note = award.note if award.leveled_up else None

    found = ""
    if golden:
        what = "a golden egg" if golden == 1 else f"{golden} golden eggs"
        found = f"✨ **You found {what}!** "
    return CollectResult(
        True,
        f"{found}🥚 Collected **{settled.eggs}** {'egg' if settled.eggs == 1 else 'eggs'} for **{payout}** 🪙! "
        f"Balance: **{new_balance}** 🪙.",
        eggs_collected=settled.eggs,
        golden_eggs=golden,
        coins_earned=payout,
        new_balance=new_balance,
        xp_note=xp_note,
    )


@dataclass(frozen=True)
class PurchaseResult:
    """The outcome of a buy/upgrade — a flag, a message, and the new balance."""

    success: bool
    message: str
    new_balance: int | None = None


@one_at_a_time
async def buy_chicken(user_id: int, guild_id: int) -> PurchaseResult:
    """Buy one more hen — an audited coin sink that speeds up egg laying.

    Settles eggs at the OLD flock size first (so the faster rate only applies
    going forward), then debits the scaling price and raises the flock by one
    inside ONE transaction. Insufficient funds rolls everything back.
    """
    now = int(time.time())
    chickens, eggs, ts, coop = await _read_farm(user_id, guild_id, now)
    if not farm_mod.can_buy_chicken(chickens):
        return PurchaseResult(
            False,
            f"🐔 Your flock is at the cap of **{farm_mod.MAX_CHICKENS}** hens — "
            "that's a lot of clucking!",
        )
    settled = farm_mod.settle(_stored_state(now, chickens, eggs, ts, coop), now)
    price = farm_mod.chicken_price(chickens)

    try:
        async with db.transaction() as conn:
            new_balance = await economy_service.debit_in_txn(
                conn,
                guild_id,
                user_id,
                price,
                reason=BUY_CHICKEN_REASON,
                actor_id=user_id,
            )
            await db.set_chicken_farm(
                user_id,
                guild_id,
                settled.chickens + 1,
                settled.eggs,
                now,
                settled.coop_level,
                conn=conn,
            )
    except economy_service.InsufficientFundsError:
        balance = await db.get_coins(user_id, guild_id)
        return PurchaseResult(
            False,
            f"🐔 A new hen costs **{price}** 🪙 — you only have **{balance}** 🪙.",
        )

    usage.committed(guild_id, "game.farm.chicken")
    usage.committed(guild_id, "economy.farm.chicken")
    await bus.emit(
        economy_service.EVT_BALANCE_CHANGED,
        guild_id=guild_id,
        user_id=user_id,
        delta=-price,
        new_balance=new_balance,
        reason=BUY_CHICKEN_REASON,
    )
    return PurchaseResult(
        True,
        f"🐔 Bought a hen for **{price}** 🪙! Your flock is now "
        f"**{settled.chickens + 1}** strong. Balance: **{new_balance}** 🪙.",
        new_balance=new_balance,
    )


@one_at_a_time
async def upgrade_coop(user_id: int, guild_id: int) -> PurchaseResult:
    """Upgrade the coop one level — an audited coin sink that raises the egg cap.

    Settles eggs first (keeping the timestamp fresh), then debits the scaling
    price and raises the coop level by one inside ONE transaction.
    """
    now = int(time.time())
    chickens, eggs, ts, coop = await _read_farm(user_id, guild_id, now)
    if not farm_mod.can_upgrade_coop(coop):
        return PurchaseResult(
            False,
            f"🏠 Your coop is already maxed at level **{farm_mod.MAX_COOP_LEVEL}** "
            f"(holds **{farm_mod.coop_hours(coop)}** hours of eggs).",
        )
    settled = farm_mod.settle(_stored_state(now, chickens, eggs, ts, coop), now)
    price = farm_mod.coop_upgrade_price(coop)
    new_hours = farm_mod.coop_hours(coop + 1)

    try:
        async with db.transaction() as conn:
            new_balance = await economy_service.debit_in_txn(
                conn,
                guild_id,
                user_id,
                price,
                reason=UPGRADE_COOP_REASON,
                actor_id=user_id,
            )
            await db.set_chicken_farm(
                user_id,
                guild_id,
                settled.chickens,
                settled.eggs,
                now,
                settled.coop_level + 1,
                conn=conn,
            )
    except economy_service.InsufficientFundsError:
        balance = await db.get_coins(user_id, guild_id)
        return PurchaseResult(
            False,
            f"🏠 The next coop upgrade costs **{price}** 🪙 — you only have "
            f"**{balance}** 🪙.",
        )

    usage.committed(guild_id, "game.farm.coop")
    usage.committed(guild_id, "economy.farm.coop")
    await bus.emit(
        economy_service.EVT_BALANCE_CHANGED,
        guild_id=guild_id,
        user_id=user_id,
        delta=-price,
        new_balance=new_balance,
        reason=UPGRADE_COOP_REASON,
    )
    return PurchaseResult(
        True,
        f"🏠 Upgraded your coop to level **{settled.coop_level + 1}** for "
        f"**{price}** 🪙 — it now holds **{new_hours}** hours of eggs! "
        f"Balance: **{new_balance}** 🪙.",
        new_balance=new_balance,
    )
