"""Best-loadout picker — the old MULTIEQUIP, as a pure helper.

Given an inventory, pick the strongest loadout for the Gear panel's
"Equip Best" button.  Two candidates are compared by total stat power:

* the **per-slot greedy** pick (strongest owned item per slot), and
* for each tier the player owns *completely*, the **full same-tier set**
  (set bonus included) with greedy picks for the non-set slots.

The set candidates exist because the same-tier set bonus
(:func:`utils.equipment.set_bonus`) can outweigh a single higher-tier
piece — a naive greedy would happily break a complete set for one stronger
chestplate and *lower* the player's stats.

A sword, a staff and a bow (and a chestplate and a robe) are different ways to
fight, not better and worse.  The picker keeps the way the player fights: a slot
that holds a metal piece or a staff, bow or robe is filled from the same family.
"""

from __future__ import annotations

from utils import equipment


def _power(item: str) -> int:
    return _strength(equipment.item_stats(item))


def _strength(stats: equipment.EffectiveStats) -> int:
    """Total stat power; a fighting style is not a number and does not count."""
    return sum(
        getattr(stats, name)
        for name in equipment.STAT_LABELS
        if name not in equipment.STYLE_STATS
    )


def _loadout_power(loadout: dict[str, str]) -> int:
    """Total stat power of a full loadout — set bonus included."""
    return _strength(equipment.compute_stats(loadout))


#: The families that fill each set slot; the plain one comes first and wins a tie.
_FAMILIES_BY_SLOT: dict[str, tuple[str, ...]] = {
    equipment.WEAPON: ("sword", "staff", "bow"),
    equipment.SHIELD: ("shield",),
    equipment.HELMET: ("helmet",),
    equipment.CHESTPLATE: ("chestplate", "robe"),
    equipment.LEGGINGS: ("leggings",),
    equipment.BOOTS: ("boots",),
}


def _styles(equipped: dict[str, str]) -> dict[str, str]:
    """``{slot: family}`` the player chose to fight with.

    The starter sword is not a choice; a metal sword or any staff is.
    """
    chosen = {}
    for slot, families in _FAMILIES_BY_SLOT.items():
        item = equipped.get(slot, "").lower()
        if not item or len(families) < 2:
            continue
        family = item.split()[-1]
        if family in families and (
            equipment.material_rank(item) or family != families[0]
        ):
            chosen[slot] = family
    return chosen


def _greedy(inventory: dict[str, int], styles: dict[str, str]) -> dict[str, str]:
    """``{slot: item}`` — the strongest owned, equippable item per slot."""
    best: dict[str, tuple[tuple[bool, int, int], str]] = {}
    for item, qty in inventory.items():
        if qty < 1:
            continue
        slot = equipment.slot_for(item)
        if slot is None:
            continue
        family = item.lower().split()[-1]
        families = _FAMILIES_BY_SLOT.get(slot, ())
        score = (
            styles.get(slot) == family,  # the chosen style first
            _power(item),
            -families.index(family) if family in families else 0,
        )
        if slot not in best or score > best[slot][0]:
            best[slot] = (score, item)
    return {slot: item for slot, (_, item) in best.items()}


def best_loadout(
    inventory: dict[str, int],
    equipped: dict[str, str] | None = None,
) -> dict[str, str]:
    """``{slot: item}`` — the strongest equippable loadout (set-aware).

    *equipped* is what is worn now; its fighting style is kept.
    """
    owned = {item.lower() for item, qty in inventory.items() if qty >= 1}
    styles = _styles(equipped or {})
    candidates = [_greedy(inventory, styles)]
    for tier in equipment.TIER_ORDER:
        set_items = {}
        for slot in equipment.SET_SLOTS:
            families = _FAMILIES_BY_SLOT[slot]
            chosen = styles.get(slot)
            # A style the player owns nothing of does not block the set.
            if chosen and any(i.split()[-1] == chosen for i in owned):
                families = (chosen,)
            for family in families:
                if f"{tier} {family}" in owned:
                    set_items[slot] = f"{tier} {family}"
                    break
        if len(set_items) != len(equipment.SET_SLOTS):
            continue  # incomplete tier — no set candidate
        candidate = dict(candidates[0])
        candidate.update(set_items)
        candidates.append(candidate)
    return max(candidates, key=_loadout_power)


__all__ = ["best_loadout"]
