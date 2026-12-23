"""Banana Farm income per round, worked out from the game's own numbers.

The model must never do this sum (BUG-0008 routed farm questions to the Bloons
answers, but without a total there it could only guess or refuse). Every input
is a field of ``data/btd6/stats/banana_farm.json``:

    bananas = bananasPerRound × bananaValue × (1 + bananaBonusMultiplier)
    total   = bananas + cashPerRound        (cashPerRound: Monkey Wall Street only)

Valuable Bananas (+25%) sits on the banana's own CashModel, so it does not touch
Monkey Wall Street's flat $4,000. A bank adds its interest at the end of each
round to what it holds, that round's income included: (held + income) × 1.15.
An outside source agrees: a base bank emptied every round gives $259, which is
$225 × 1.15.

Pure / stdlib-only.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class FarmIncome:
    """What one Banana Farm makes in one round, all bananas collected."""

    code: str
    bananas: int
    banana_value: float
    bonus: float  # Valuable Bananas: 0.25, else 0
    flat: int  # Monkey Wall Street's end-of-round cash
    salvage: float  # share of its value an uncollected banana still pays
    bank_capacity: int
    bank_interest: float
    lives: int

    @property
    def per_round(self) -> int:
        """Total income of one round, before bank interest."""
        value = self.bananas * self.banana_value * (1 + self.bonus)
        return round(value + self.flat)

    @property
    def is_bank(self) -> bool:
        return self.bank_capacity > 0

    def rounds_to_fill(self) -> int | None:
        """Rounds until an empty bank is full; ``None`` for a farm without a bank."""
        if not self.is_bank or self.per_round <= 0:
            return None
        held, rounds = 0.0, 0
        while held < self.bank_capacity:
            held = (held + self.per_round) * (1 + self.bank_interest)
            rounds += 1
        return rounds

    def bank_per_round(self) -> int | None:
        """Average per round when the bank is emptied each time it is full."""
        rounds = self.rounds_to_fill()
        return round(self.bank_capacity / rounds) if rounds else None

    def earning_rate(self) -> int:
        """Income per round used for payback: a bank counts with its interest."""
        return self.bank_per_round() or self.per_round

    def payback_rounds(self, cost: int) -> int | None:
        rate = self.earning_rate()
        return math.ceil(cost / rate) if rate > 0 else None


def from_tier(tier: Mapping[str, Any]) -> FarmIncome | None:
    """The income of one farm tier node, or ``None`` when it is not a farm."""
    bananas, value = tier.get("bananasPerRound"), tier.get("bananaValue")
    if not bananas or not value:
        return None
    return FarmIncome(
        code=str(tier.get("code", "")),
        bananas=int(bananas),
        banana_value=float(value),
        bonus=float(tier.get("bananaBonusMultiplier") or 0),
        flat=int(tier.get("cashPerRound") or 0),
        salvage=float(tier.get("bananaSalvageValue") or 0),
        bank_capacity=int(tier.get("bankCapacity") or 0),
        bank_interest=float(tier.get("bankInterest") or 0),
        lives=int(tier.get("livesPerRound") or 0),
    )


def sum_text(income: FarmIncome) -> str:
    """The sum behind the total: ``5 × $300 + 25%``."""
    value = income.banana_value
    shown = f"{value:,.0f}" if value.is_integer() else f"{value:,.2f}"
    text = f"{income.bananas} × ${shown}"
    if income.bonus:
        text += f" + {round(income.bonus * 100)}%"
    if income.flat:
        text = f"${income.flat:,} + {text}"
    return text


__all__ = ["FarmIncome", "from_tier", "sum_text"]
