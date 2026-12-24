"""The one thing worth doing next in the mine — pure.

The mining menu shows this line instead of explaining every button, so a new
player always knows what to press.
"""

from __future__ import annotations

from collections.abc import Mapping

from utils import equipment
from utils.mining import capacity

# What a player without one makes first, and why.
_STARTERS: tuple[tuple[str, str, dict[str, int], str], ...] = (
    (equipment.TOOL, "pickaxe", {"wood": 2, "stone": 3}, "mines more ore"),
    (equipment.LIGHT, "torch", {"wood": 2}, "lets you go deeper"),
)
_WHERE = {"wood": "🌲 Harvest", "stone": "⛏️ Mine"}


def _owned(inventory: Mapping[str, int], slot: str) -> str | None:
    """A piece of gear for *slot* in the pack, if there is one."""
    for item, count in inventory.items():
        if count > 0 and equipment.slot_for(item) == slot:
            return item
    return None


def next_step(
    inventory: Mapping[str, int],
    equipped: Mapping[str, str],
    *,
    energy_now: int,
    last_broken: str | None = None,
) -> str:
    """One short sentence that names the button to press."""
    if last_broken:
        return f"Your **{last_broken}** broke. Replace it: 🔨 Workshop, then Repair."
    for slot, item, needs, why in _STARTERS:
        if equipped.get(slot):
            continue
        owned = _owned(inventory, slot)
        if owned:
            return f"Put on your **{owned}** with 🧰 Gear. It {why}."
        missing = [
            f"{amount - inventory.get(material, 0)} {material} ({_WHERE[material]})"
            for material, amount in needs.items()
            if inventory.get(material, 0) < amount
        ]
        if missing:
            return f"Get {' and '.join(missing)} for a **{item}**. It {why}."
        return f"Make a **{item}** in the 🔨 Workshop. It {why}."
    if capacity.pack_status(inventory).at_cap:
        return "Your pack is full. Sell ore in the 🔨 Workshop, under Market."
    if energy_now <= 0:
        return "You are out of energy. It comes back by itself; 🌲 Harvest is free."
    return "⛏️ Mine. The deeper you dig, the better the ore."


__all__ = ["next_step"]
