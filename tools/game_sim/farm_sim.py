"""What the chicken farm pays: `python tools/game_sim/farm_sim.py`.

Plays somebody who collects at 8:00, 13:00, 18:00 and 22:00 and always buys what is
earned back soonest, with the numbers of ``utils/farm``.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "disbot"))

from utils import farm  # noqa: E402

VISITS = (8, 13, 18, 22)
LONGEST_WAIT = 30  # days: nobody buys what takes longer to earn back


def day(chickens: int, coop_level: int) -> float:
    """Coins on one day, golden eggs included."""
    away = [b - a for a, b in zip(VISITS, (*VISITS[1:], VISITS[0] + 24), strict=True)]
    room = farm.coop_capacity(coop_level, chickens)
    eggs = sum(min(room, farm.lay_rate_per_hour(chickens) * hours) for hours in away)
    return eggs * (farm.EGG_VALUE + farm.GOLDEN_CHANCE * farm.GOLDEN_VALUE)


def play(days: int, coins: float = 1000) -> dict[int, tuple[int, int, int]]:
    """``{day: (hens, coop level, coins a day)}`` for somebody who reinvests."""
    hens, coop, seen = farm.STARTER_CHICKENS, 0, {}
    for number in range(1, days + 1):
        coins += day(hens, coop)
        while True:
            now = day(hens, coop)
            offers = [(farm.chicken_price(hens), hens + 1, coop)]
            if farm.can_upgrade_coop(coop):
                offers.append((farm.coop_upgrade_price(coop), hens, coop + 1))
            offers = [
                (price / gain, price, h, c)
                for price, h, c in offers
                if (gain := day(h, c) - now) > 0
            ]
            if not offers or min(offers)[1] > coins or min(offers)[0] > LONGEST_WAIT:
                break
            _, price, hens, coop = min(offers)
            coins -= price
        seen[number] = (hens, coop, round(day(hens, coop)))
    return seen


if __name__ == "__main__":
    played = play(60)
    for number in (1, 3, 7, 14, 30, 60):
        hens, coop, coins = played[number]
        print(f"day {number:2}: {hens:2} hens, coop {coop}, {coins:,} coins a day")
