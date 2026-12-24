"""Pure idle-farm domain — egg accrual, capacity, and pricing math.

Re-exports the public surface of :mod:`utils.farm.farm` so callers can write
``from utils.farm import FarmState, settle`` (mirrors ``utils.fishing``).
"""

from __future__ import annotations

from utils.farm.farm import (
    BASE_CAPACITY,
    BASE_CHICKEN_PRICE,
    BASE_COOP_PRICE,
    CAPACITY_PER_LEVEL,
    EGG_VALUE,
    GOLDEN_CHANCE,
    GOLDEN_VALUE,
    LAY_INTERVAL_SECONDS,
    MAX_CHICKENS,
    MAX_COOP_LEVEL,
    STARTER_CHICKENS,
    VISITS_A_DAY,
    FarmState,
    can_buy_chicken,
    can_upgrade_coop,
    chicken_price,
    coins_a_day,
    collect_value,
    coop_capacity,
    coop_hours,
    coop_upgrade_price,
    days_to_earn_back,
    egg_bar,
    golden_eggs,
    lay_rate_per_hour,
    seconds_until_full,
    settle,
)

__all__ = [
    "BASE_CAPACITY",
    "BASE_CHICKEN_PRICE",
    "BASE_COOP_PRICE",
    "CAPACITY_PER_LEVEL",
    "EGG_VALUE",
    "GOLDEN_CHANCE",
    "GOLDEN_VALUE",
    "LAY_INTERVAL_SECONDS",
    "MAX_CHICKENS",
    "MAX_COOP_LEVEL",
    "STARTER_CHICKENS",
    "VISITS_A_DAY",
    "FarmState",
    "can_buy_chicken",
    "can_upgrade_coop",
    "chicken_price",
    "collect_value",
    "coins_a_day",
    "coop_capacity",
    "coop_hours",
    "coop_upgrade_price",
    "days_to_earn_back",
    "egg_bar",
    "golden_eggs",
    "lay_rate_per_hour",
    "seconds_until_full",
    "settle",
]
