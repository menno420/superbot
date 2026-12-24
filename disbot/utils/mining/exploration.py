"""Exploration engine — pure, loadout-aware outcome catalog (foundation).

This module is the structured successor to the flat five-entry
``EXPLORE_OUTCOMES`` table in :mod:`utils.mining.rewards`.  It models
exploration as *depth-banded* (a :class:`Biome`) and *loadout-aware* (the
tools a player has equipped change which outcomes are reachable and how
generous they are), while staying a **pure** domain module: no Discord,
no DB, no I/O.  Randomness is injected so every roll is deterministic
under test.

Design intent (see ``docs/ideas/mining_exploration_brainstorm.md``):

* The engine owns the *catalog* of possible outcomes and the math that
  selects and scales one.  A future exploration **service** would own
  state/mutations, and a registered **renderer** (or the read-only AI
  layer) would turn a :class:`ExploreResult` into buttons / an embed /
  an image.  Keeping selection pure here is what lets the AI "narrate
  and theme" an outcome it is *given* without ever writing state.
* Tool-gating (`requires`) is how a loadout meaningfully drives results:
  a torch unlocks deep finds, dynamite unlocks high-payoff blasted
  veins, a lucky charm scales amounts.  This replaces the current binary
  "owns pickaxe → double".

Nothing in this module is wired into a command yet — it is additive
foundation.  ``resolve_to_legacy_tuple`` returns the exact
``(text, item, amount)`` shape the existing ``!explore`` handler already
consumes, so adoption later is a drop-in, not a rewrite.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from enum import Enum

from utils import equipment
from utils.mining import rewards


class Biome(Enum):
    """Depth bands.  Deeper biomes carry richer (and riskier) outcomes."""

    SURFACE = "surface"
    CAVERN = "cavern"
    DEEP = "deep"
    MAGMA = "magma"


# Canonical depth ordering, shallow→deep: the index of a biome IS its integer
# depth.  Single source of truth shared with utils.mining.world (position) so the
# depth↔biome mapping can never drift between the two modules.
BIOME_ORDER: tuple[Biome, ...] = (
    Biome.SURFACE,
    Biome.CAVERN,
    Biome.DEEP,
    Biome.MAGMA,
)

# Depth ordering for "this outcome is available at this biome or deeper".
_BIOME_DEPTH: dict[Biome, int] = {b: i for i, b in enumerate(BIOME_ORDER)}


class Rarity(Enum):
    COMMON = "common"
    UNCOMMON = "uncommon"
    RARE = "rare"
    LEGENDARY = "legendary"


# Tool names recognised by the gating / scaling logic.  Kept as plain
# strings so a loadout is just "the set of tool item-names the player
# owns" — no coupling to a separate enum the inventory would have to map.
PICKAXE = "pickaxe"
TORCH = "torch"
LANTERN = "lantern"
DYNAMITE = "dynamite"
LUCKY_CHARM = "lucky charm"
MAP = "map"


@dataclass(frozen=True)
class Loadout:
    """The tools a player has available for an exploration roll.

    Built from an inventory elsewhere (``Loadout.from_inventory``) so this
    module never touches the DB.  ``consumes`` on an outcome can later tell
    the caller which tools to decrement — the engine itself mutates
    nothing.
    """

    tools: frozenset[str] = frozenset()

    @classmethod
    def from_inventory(cls, inventory: dict[str, int]) -> Loadout:
        """Derive a loadout from an ``{item_name: qty}`` inventory map.

        A tool counts as equipped when its quantity is positive.  Item
        names are lower-cased to match the inventory's storage convention.
        """
        owned = {
            name.lower()
            for name, qty in inventory.items()
            if qty > 0 and name.lower() in _KNOWN_TOOLS
        }
        return cls(tools=frozenset(owned))

    def has(self, tool: str) -> bool:
        return tool.lower() in self.tools


_KNOWN_TOOLS: frozenset[str] = frozenset(
    {PICKAXE, TORCH, LANTERN, DYNAMITE, LUCKY_CHARM, MAP},
)


@dataclass(frozen=True)
class ExploreOutcome:
    """One catalog entry.  ``narration`` is a flavour template; the engine
    fills ``{amount}`` / ``{item}`` when a roll resolves it.
    """

    key: str
    narration: str
    item: str | None
    amount: int
    rarity: Rarity = Rarity.COMMON
    min_biome: Biome = Biome.SURFACE
    weight: float = 1.0
    # Tools required for this outcome to even be reachable.
    requires: frozenset[str] = field(default_factory=frozenset)
    # Tools this outcome would consume if applied (advisory; engine is pure).
    consumes: frozenset[str] = field(default_factory=frozenset)
    tags: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True)
class ExploreResult:
    """The resolved result of one exploration roll."""

    outcome: ExploreOutcome
    biome: Biome
    final_amount: int
    narration: str

    def to_legacy_tuple(self) -> tuple[str, str | None, int]:
        """Return ``(text, item_or_None, delta)`` — the shape the existing
        ``!explore`` handler already consumes.
        """
        return self.narration, self.outcome.item, self.final_amount


# ---------------------------------------------------------------------------
# The catalog.  Deliberately data, not code: extend by appending entries.
# ---------------------------------------------------------------------------
CATALOG: tuple[ExploreOutcome, ...] = (
    # --- surface ---------------------------------------------------------
    ExploreOutcome(
        key="abandoned_camp",
        narration="found {amount} gold in an abandoned camp!",
        item="gold",
        amount=1,
        rarity=Rarity.UNCOMMON,
        min_biome=Biome.SURFACE,
        weight=2.0,
    ),
    ExploreOutcome(
        key="secret_chest",
        narration="found a secret chest with {amount} wood!",
        item="wood",
        amount=3,
        rarity=Rarity.COMMON,
        min_biome=Biome.SURFACE,
        weight=3.0,
    ),
    ExploreOutcome(
        key="got_lost",
        narration="got lost and found nothing...",
        item=None,
        amount=0,
        rarity=Rarity.COMMON,
        min_biome=Biome.SURFACE,
        weight=3.0,
    ),
    ExploreOutcome(
        key="monster_ambush",
        narration="was attacked by monsters and lost {amount} stone...",
        item="stone",
        amount=-2,
        rarity=Rarity.COMMON,
        min_biome=Biome.SURFACE,
        weight=2.0,
        tags=frozenset({"hazard"}),
    ),
    # --- cavern / deep (often torch-gated) -------------------------------
    ExploreOutcome(
        key="hidden_diamond_vein",
        narration="stumbled upon a hidden diamond vein and got {amount} diamond!",
        item="diamond",
        amount=1,
        rarity=Rarity.RARE,
        min_biome=Biome.CAVERN,
        weight=1.0,
        requires=frozenset({TORCH}),
        tags=frozenset({"torch_only"}),
    ),
    ExploreOutcome(
        key="iron_pocket",
        narration="chipped {amount} iron out of a glittering pocket!",
        item="iron",
        amount=2,
        rarity=Rarity.UNCOMMON,
        min_biome=Biome.CAVERN,
        weight=2.0,
    ),
    # --- deep / magma (dynamite-gated high payoff) -----------------------
    ExploreOutcome(
        key="blasted_vein",
        narration="blew open a sealed vein and hauled out {amount} gold!",
        item="gold",
        amount=5,
        rarity=Rarity.RARE,
        min_biome=Biome.DEEP,
        weight=1.0,
        requires=frozenset({DYNAMITE}),
        consumes=frozenset({DYNAMITE}),
        tags=frozenset({"dynamite_only"}),
    ),
    ExploreOutcome(
        key="molten_geode",
        narration="cracked a molten geode and recovered {amount} diamond!",
        item="diamond",
        amount=2,
        rarity=Rarity.LEGENDARY,
        min_biome=Biome.MAGMA,
        weight=0.5,
        requires=frozenset({TORCH}),
    ),
)


def eligible_outcomes(biome: Biome, loadout: Loadout) -> list[ExploreOutcome]:
    """Outcomes reachable at *biome* (or shallower) with *loadout*.

    An outcome is eligible when the current biome is at least as deep as
    its ``min_biome`` and the loadout contains every tool in ``requires``.
    """
    depth = _BIOME_DEPTH[biome]
    return [
        o
        for o in CATALOG
        if _BIOME_DEPTH[o.min_biome] <= depth and o.requires <= loadout.tools
    ]


# Items whose gains scale with mining power (ore — not flavour drops like wood).
_ORE_ITEMS: frozenset[str] = frozenset(
    {"stone", "bronze", "iron", "silver", "gold", "diamond"},
)


def _scale_amount(outcome: ExploreOutcome, stats: equipment.EffectiveStats) -> int:
    """Apply equipped-gear scaling to a positive payout.

    ``mining_power`` multiplies ore gains — power 2 → ×2 (matching the old
    pickaxe bonus), power 4 (an iron pickaxe) → ×3; ``loot_bonus`` adds a flat
    extra to any gain.  Penalties (negative amounts) are never scaled — gear
    protects gains, it does not amplify losses.
    """
    amount = outcome.amount
    if amount <= 0:
        return amount
    if outcome.item in _ORE_ITEMS:
        amount *= 1 + stats.mining_power // 2
    amount += stats.loot_bonus
    return amount


# Per point of ``luck``, an outcome's selection weight is multiplied by
# ``(1 + luck * boost)`` where the boost rises with rarity — luck favours
# fortune, never junk (Common stays at base, so hazards/empty rolls fall in
# *relative* likelihood as the rarer finds rise). Tuned small: one Lucky Charm
# (luck 1) lifts a Rare by 40%, a Legendary by 60%; see
# ``docs/planning/mining-luck-light-numbers-2026-06-27.md``.
_LUCK_RARITY_BOOST: dict[Rarity, float] = {
    Rarity.COMMON: 0.0,
    Rarity.UNCOMMON: 0.15,
    Rarity.RARE: 0.4,
    Rarity.LEGENDARY: 0.6,
}


def _luck_weighted(
    candidates: list[ExploreOutcome],
    luck: int,
) -> list[float]:
    """Selection weights biased toward rarer finds by ``luck``.

    **Byte-identical to the base weights when ``luck <= 0``** (the additive
    safety property — a player with no luck gear rolls exactly as before).
    """
    if luck <= 0:
        return [o.weight for o in candidates]
    return [
        o.weight * (1.0 + luck * _LUCK_RARITY_BOOST.get(o.rarity, 0.0))
        for o in candidates
    ]


def resolve(
    biome: Biome,
    loadout: Loadout,
    *,
    stats: equipment.EffectiveStats | None = None,
    extra: equipment.EffectiveStats | None = None,
    rng: random.Random | None = None,
) -> ExploreResult:
    """Pick and resolve one weighted exploration outcome.

    *loadout* gates which outcomes are reachable; *stats* (from equipped gear)
    scales the amount.  *rng* is injected for deterministic tests.  Always
    returns a result — if nothing is eligible (should not happen given the
    surface fallbacks), a benign "nothing" result is produced.
    """
    chooser = rng or random
    effective = stats or equipment.EffectiveStats()
    candidates = eligible_outcomes(biome, loadout)
    if not candidates:
        empty = ExploreOutcome(
            key="empty",
            narration="found nothing of note...",
            item=None,
            amount=0,
        )
        return ExploreResult(empty, biome, 0, empty.narration)

    weights = _luck_weighted(candidates, effective.luck)
    outcome = chooser.choices(candidates, weights=weights, k=1)[0]
    final_amount = _scale_amount(outcome, effective)
    if extra is not None and final_amount > 0:
        more = final_amount * rewards.extra_multiplier(
            extra,
            is_ore=outcome.item in _ORE_ITEMS,
        )
        # A half is a coin flip, so small finds profit as often as they should.
        final_amount = int(more) + (chooser.random() < more % 1)
    narration = outcome.narration.format(
        amount=abs(final_amount),
        item=outcome.item or "",
    )
    return ExploreResult(outcome, biome, final_amount, narration)


def resolve_to_legacy_tuple(
    biome: Biome = Biome.SURFACE,
    loadout: Loadout | None = None,
    *,
    stats: equipment.EffectiveStats | None = None,
    rng: random.Random | None = None,
) -> tuple[str, str | None, int]:
    """Resolve one step and return the legacy ``(text, item, amount)`` tuple
    that ``rewards.roll_explore_outcome`` produced — the shape both ``!explore``
    call sites consume.
    """
    return resolve(biome, loadout or Loadout(), stats=stats, rng=rng).to_legacy_tuple()


# Equipment slots → the capability token the catalog gates on.  A light in the
# LIGHT slot (torch *or* lantern) satisfies the deep-find gate — fixing the old
# behaviour where only a literal "torch" counted; v1 has one tool family, so the
# TOOL slot maps to PICKAXE.
_SLOT_TO_TOKEN: dict[str, str] = {
    equipment.TOOL: PICKAXE,
    equipment.LIGHT: TORCH,
    equipment.CHARM: LUCKY_CHARM,
}


# Three points of luck from skills or stats weigh as much as one charm: a full
# Fortune branch would otherwise make a legendary find seven times as likely.
_EXTRA_LUCK_PER_CHARM = 3


def explore_from_state(
    equipped: dict[str, str],
    inventory: dict[str, int],
    *,
    extra: equipment.EffectiveStats | None = None,
    biome: Biome = Biome.SURFACE,
    rng: random.Random | None = None,
) -> tuple[str, str | None, int]:
    """Resolve one exploration step from the player's *equipped* gear.

    Equipped gear drives both gating (a light unlocks deep finds) and scaling
    (``mining_power`` → more ore, ``loot_bonus`` → extra) via the equipment
    :class:`~utils.equipment.EffectiveStats`.  Consumables that gate
    outcomes but are not equippable (dynamite) are still read from *inventory*.
    Returns the legacy ``(text, item, amount)`` tuple both call sites consume;
    the (currently fixed, ``SURFACE``) starting depth lives here, so a later
    persistent-position step threads the player's real biome through one place.
    *extra* is what skill points and stats add on top of the gear.
    """
    tokens = {_SLOT_TO_TOKEN[slot] for slot in equipped if slot in _SLOT_TO_TOKEN}
    if inventory.get(DYNAMITE, 0) > 0:
        tokens.add(DYNAMITE)
    loadout = Loadout(tools=frozenset(tokens))
    stats = equipment.compute_stats(equipped)
    if extra is not None:
        stats += equipment.EffectiveStats(luck=extra.luck // _EXTRA_LUCK_PER_CHARM)
    return resolve(
        biome,
        loadout,
        stats=stats,
        extra=extra,
        rng=rng,
    ).to_legacy_tuple()


# Mutation-application is intentionally NOT here: applying ``final_amount``
# and ``outcome.consumes`` to an inventory is a write, which must flow
# through the DB/mutation layer the cog already uses.  This module only
# decides *what* happened, never *commits* it.
__all__ = [
    "Biome",
    "BIOME_ORDER",
    "Rarity",
    "Loadout",
    "ExploreOutcome",
    "ExploreResult",
    "CATALOG",
    "eligible_outcomes",
    "resolve",
    "resolve_to_legacy_tuple",
    "explore_from_state",
    "PICKAXE",
    "TORCH",
    "LANTERN",
    "DYNAMITE",
    "LUCKY_CHARM",
    "MAP",
]
