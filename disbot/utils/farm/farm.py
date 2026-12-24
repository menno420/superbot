"""Chicken farm — the pure *idle* domain (no DB, no Discord).

The bot's first **idle** activity: hens lay eggs over time, you collect them for
coins, and you spend coins on more hens (faster lay rate) and a bigger coop
(larger egg cap). The whole point of "idle" is that progress accrues **while you
are away** — so the egg count is never a stored running total kept current by a
ticker; it is a stored ``(eggs, updated_at)`` pair plus the flock size, and the
*effective* egg count at any instant is computed from elapsed time by
:func:`settle`.

This mirrors :mod:`utils.fishing.energy` / :mod:`utils.mining.energy` exactly
(a stored value + a timestamp, settled in pure code) — **no background ticker,
no external state** (ADR-001: no Redis; ADR-002: game state is best-effort, and
this design happens to be fully restart-safe because everything lives in the
``chicken_farm`` row).

Pure functions only, so the accrual + pricing math is unit-testable. The DB CRUD
lives in :mod:`utils.db.games.farm`; the audited write boundary (collect / buy /
upgrade, with the coin legs) lives in :mod:`services.farm_workflow`.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

# --- The numbers. Until 2026-12-25 a coop held a fixed number of eggs, so ten hens
# paid exactly as much per visit as one, and the farm was "just a money drain" (the
# owner). Now a coop holds *hours* of laying: every hen pays on every visit, and a
# bigger coop lets you stay away longer. Played four times a day, reinvesting:
# about 1,800 coins a day after the first day, 5,000 after a week, 5,800 at the end,
# next to about 1,700 for one `!daily`. Again: `python tools/game_sim/farm_sim.py`.
LAY_INTERVAL_SECONDS = 600  # one egg per hen every 10 minutes
EGG_VALUE = 2  # coins paid per egg on collect

GOLDEN_CHANCE = 0.01  # one egg in a hundred is golden
GOLDEN_VALUE = 25  # coins on top for a golden egg

STARTER_CHICKENS = 1  # every farmer starts with one free hen
MAX_CHICKENS = 100  # soft flock ceiling (price growth makes this self-limiting)
MAX_COOP_LEVEL = 10  # coop upgrade ceiling

BASE_HOURS = 3  # hours of laying a level-0 coop holds
HOURS_PER_LEVEL = 1
# A coop never holds less than it did under the old rule, so nobody lost room.
BASE_CAPACITY = 20
CAPACITY_PER_LEVEL = 15

BASE_CHICKEN_PRICE = 40  # cost of the 2nd hen (when you own 1)
CHICKEN_PRICE_GROWTH = 1.4  # each additional hen costs this much more
BASE_COOP_PRICE = 100  # cost of coop level 1
COOP_PRICE_GROWTH = 1.6  # each coop level costs this much more

VISITS_A_DAY = 3  # what "earned back in" in the shop counts with


@dataclass(frozen=True)
class FarmState:
    """A player's farm: ``eggs`` uncollected as of ``updated_at`` (unix seconds).

    ``eggs`` is the *stored* (unsettled) count — the caller applies passive
    accrual via :func:`settle` against the current time before showing or
    collecting it.
    """

    chickens: int
    eggs: int
    updated_at: int
    coop_level: int


def coop_hours(coop_level: int) -> int:
    """How many hours of laying a coop of *coop_level* holds."""
    return BASE_HOURS + HOURS_PER_LEVEL * max(0, coop_level)


def coop_capacity(coop_level: int, chickens: int) -> int:
    """Max eggs the coop holds: some hours of laying, for the whole flock."""
    least = BASE_CAPACITY + CAPACITY_PER_LEVEL * max(0, coop_level)
    return max(least, lay_rate_per_hour(chickens) * coop_hours(coop_level))


def settle(state: FarmState, now: int) -> FarmState:
    """Apply passive egg-laying up to *now* and return the settled state.

    Eggs accrue in batches of ``chickens`` once per :data:`LAY_INTERVAL_SECONDS`,
    capped at :func:`coop_capacity`. When below the cap, the sub-interval
    remainder is preserved in the returned ``updated_at`` so repeated settles
    never discard partial progress (settling every second equals settling once).
    """
    cap = coop_capacity(state.coop_level, state.chickens)
    if state.chickens <= 0:
        # No hens → no laying; keep eggs, just advance the clock.
        return FarmState(state.chickens, min(state.eggs, cap), now, state.coop_level)
    if state.eggs >= cap:
        return FarmState(state.chickens, cap, now, state.coop_level)
    elapsed = max(0, now - state.updated_at)
    intervals = elapsed // LAY_INTERVAL_SECONDS
    new_eggs = min(cap, state.eggs + intervals * state.chickens)
    if new_eggs >= cap:
        return FarmState(state.chickens, cap, now, state.coop_level)
    return FarmState(
        state.chickens,
        new_eggs,
        state.updated_at + intervals * LAY_INTERVAL_SECONDS,
        state.coop_level,
    )


def seconds_until_full(state: FarmState, now: int) -> int:
    """Seconds of passive laying until the coop is full (0 if already / no hens)."""
    s = settle(state, now)
    cap = coop_capacity(s.coop_level, s.chickens)
    if s.chickens <= 0 or s.eggs >= cap:
        return 0
    remaining = cap - s.eggs
    # Eggs arrive `chickens` at a time; ceil-divide for the batches still needed.
    intervals_needed = -(-remaining // s.chickens)
    remainder = now - s.updated_at  # 0 ≤ remainder < LAY_INTERVAL_SECONDS
    return max(0, intervals_needed * LAY_INTERVAL_SECONDS - remainder)


def collect_value(eggs: int) -> int:
    """Coins paid out for collecting *eggs* (the modest faucet leg)."""
    return max(0, eggs) * EGG_VALUE


def golden_eggs(eggs: int, rng: random.Random | None = None) -> int:
    """How many of *eggs* turn out to be golden; rolled when they are collected."""
    roll = (rng or random).random
    return sum(roll() < GOLDEN_CHANCE for _ in range(eggs))


def coins_a_day(chickens: int, coop_level: int) -> int:
    """What the farm pays somebody who collects :data:`VISITS_A_DAY` times a day."""
    laid = lay_rate_per_hour(chickens) * 24
    kept = coop_capacity(coop_level, chickens) * VISITS_A_DAY
    return collect_value(min(laid, kept))


def chicken_price(current_chickens: int) -> int:
    """Coin cost of buying the *next* hen when you own ``current_chickens``.

    The first extra hen is cheap (:data:`BASE_CHICKEN_PRICE`) and each one after
    costs :data:`CHICKEN_PRICE_GROWTH`× more — the scaling coin sink that keeps
    the faucet from running away.
    """
    extra = max(0, current_chickens - STARTER_CHICKENS)
    return round(BASE_CHICKEN_PRICE * (CHICKEN_PRICE_GROWTH**extra))


def coop_upgrade_price(coop_level: int) -> int:
    """Coin cost of upgrading from *coop_level* to the next level."""
    return round(BASE_COOP_PRICE * (COOP_PRICE_GROWTH ** max(0, coop_level)))


def can_buy_chicken(current_chickens: int) -> bool:
    """True if the flock is below the soft :data:`MAX_CHICKENS` ceiling."""
    return current_chickens < MAX_CHICKENS


def can_upgrade_coop(coop_level: int) -> bool:
    """True if the coop is below the :data:`MAX_COOP_LEVEL` ceiling."""
    return coop_level < MAX_COOP_LEVEL


def lay_rate_per_hour(chickens: int) -> int:
    """Eggs laid per hour at a flock of *chickens* (for the panel blurb)."""
    return max(0, chickens) * (3600 // LAY_INTERVAL_SECONDS)


def days_to_earn_back(price: int, more_a_day: int) -> int | None:
    """Whole days until *price* is earned back, or ``None`` when it never is."""
    return -(-price // more_a_day) if more_a_day > 0 else None


def egg_bar(eggs: int, capacity: int, *, width: int = 10) -> str:
    """A compact ``🥚 12/20 ▰▰▰▰▰▰▱▱▱▱`` coop-fill gauge for the panel."""
    eggs = max(0, min(capacity, eggs))
    filled = round(width * eggs / capacity) if capacity else 0
    return f"🥚 {eggs}/{capacity} {'▰' * filled}{'▱' * (width - filled)}"
