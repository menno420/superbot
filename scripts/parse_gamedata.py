"""Map the public BTD Mod Helper game-data dump → our BTD6 stats schema.

This is the *third* and most authoritative BTD6 data source (see
``docs/btd6/btd6-game-file-extraction-plan.md``). Unlike bloonswiki (lagging,
incomplete — only 6/17 heroes, 2 prose paragons) this reads the game's own
exported model JSON, already decrypted by Mod Helper's "Export Game Data"
button and published at ``github.com/Btd6ModHelper/btd6-game-data``.

The dump is **not vendored** — point ``--dump`` at a local clone:

    git clone --depth 1 https://github.com/Btd6ModHelper/btd6-game-data /tmp/btd6gd
    python3.10 scripts/parse_gamedata.py --dump /tmp/btd6gd --tower dart_monkey --dry-run
    python3.10 scripts/parse_gamedata.py --dump /tmp/btd6gd --all          # writes every file
    python3.10 scripts/parse_gamedata.py --dump /tmp/btd6gd --validate-anchors

Source → target field mapping is documented in the extraction plan; the short
version: a tower folder holds the base model (``<Name>.json``, tiers ``000``)
plus one *complete* model file per crosspath state (``<Name>-NNN.json``, all
64). Each file's ``behaviors[]`` carry ``$type``-tagged models; we walk
``AttackModel → weapons[] → projectile → behaviors[DamageModel/Travel…]`` and
emit a cleaned shape the runtime (``btd6_stats_service`` et al.) reads — which
is *runtime-compatible* with what ``parse_bloonswiki`` produces but **game-
native**, not identical to it: names come from the game (``displayName`` for
abilities, ``LocsKey`` → ``textTable`` for upgrade names/descriptions, the game
``id`` for projectiles), sub-projectiles are grouped the game's way, and
``subtowers[]`` are produced; ``zones[]`` and ``buffs[]`` decode is **in
progress** (top-level ``*ZoneModel`` + confirmed ``*SupportModel`` types — see
``_zones`` / ``_buffs`` and ``btd6-gamedata-decode-status.md`` step 5). The
runtime is largely name-agnostic, so this drops in. Heroes are one file per level
(``<Hero> N.json``); paragons are a single flat ``<Name>-Paragon.json`` node.

Provenance: every emitted file is stamped ``source: "BTD Mod Helper game data
export"`` and the dump's ``_last_updated``/commit version. We commit only the
derived numeric stats (facts), never the raw dump.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
# Allow ``from utils.btd6...`` when run as a script (pytest already has it).
if str(_REPO_ROOT / "disbot") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "disbot"))

_DATA_ROOT = _REPO_ROOT / "disbot" / "data" / "btd6"
_STATS_DIR = _DATA_ROOT / "stats"
_SOURCE = "BTD Mod Helper game data export"

# towerSet is a bit-flag enum in the model. Verified against the dump:
# DartMonkey/BombShooter=1, Sniper/Sub/Dartling=2, Super/Ninja=4, Village/Farm=8.
_TOWER_SET: dict[int, str] = {1: "primary", 2: "military", 4: "magic", 8: "support"}

# areaTypes entries: 1=Water, 2=Land, 4=Track (verified: land towers carry [2],
# Buccaneer/Sub carry [1]). A tower may list several.
_AREA_WATER, _AREA_LAND, _AREA_TRACK = 1, 2, 4

# Raw ``DamageModifierForTagModel.tag`` → the wiki/runtime field name the
# detail embed renders (``utils.btd6.stats_embed._DAMAGE_MODIFIERS``).
# PushBackModel's per-blimp knockback multipliers → the committed spellings
# the Pro view renders (verified identical, bomb 5-0-0 Bloon Crush).
_PUSH_RENAME: dict[str, str] = {
    "multiplierMOAB": "pushMultiplierForMoab",
    "multiplierBFB": "pushMultiplierForBfb",
    "multiplierZOMG": "pushMultiplierForZomg",
    "multiplierDDT": "pushMultiplierForDdt",
}

_TAG_TO_DAMAGE_MOD: dict[str, str] = {
    "Lead": "damageModifierForLead",
    "Ceramic": "damageModifierForCeramic",
    "Fortified": "damageModifierForFortified",
    "Moab": "damageModifierForMoab",
    "Moabs": "damageModifierForMoabs",
    "Boss": "damageModifierForBoss",
    "Bad": "damageModifierForBad",
    "Camo": "damageModifierForCamo",
    "Stunned": "damageModifierForStunned",
}


def _short_type(node: Any) -> str:
    """The bare model class name from a ``$type`` string.

    ``"Il2Cpp…Behaviors.AttackModel, Assembly-CSharp"`` → ``"AttackModel"``.
    """
    if not isinstance(node, dict):
        return ""
    raw = node.get("$type")
    if not isinstance(raw, str):
        return ""
    return raw.split(",", 1)[0].rsplit(".", 1)[-1]


def _behaviors(node: dict, *suffixes: str) -> list[dict]:
    """All ``behaviors[]`` entries whose model class ends with one of ``suffixes``."""
    out: list[dict] = []
    for b in node.get("behaviors", []) or []:
        if isinstance(b, dict) and _short_type(b) in suffixes:
            out.append(b)
    return out


def _first(node: dict, *suffixes: str) -> dict | None:
    found = _behaviors(node, *suffixes)
    return found[0] if found else None


def _num(value: Any) -> Any:
    """Spell whole floats as ints (``7.0`` → ``7``) to match the wiki shape; keep
    real fractions and non-numbers verbatim.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _clean_name(raw: Any, fallback: str) -> str:
    """Strip the model-class prefix + trailing junk from a model name.

    ``"AttackModel_Attack_"`` → ``"Attack"``; ``"ProjectileModel_Projectile"``
    → ``"Projectile"``; ``""``/None → fallback.
    """
    if isinstance(raw, str) and raw:
        name = raw.split("_", 1)[-1] if "_" in raw else raw
        name = name.strip("_").strip()
        return name or fallback
    return fallback


# ---------------------------------------------------------------------------
# Projectile / attack / tier walkers (raw behaviors[] → cleaned node)
# ---------------------------------------------------------------------------


def _clean_projectile(proj: dict) -> dict:
    """Flatten a raw projectile model + its ``behaviors[]`` into a cleaned node.

    Pulls combat numbers from the projectile itself (pierce/radius), its
    ``DamageModel`` (damage + ``immuneBloonProperties`` → damage type), its
    travel model (speed/lifespan), tag damage modifiers, knockback push, and
    nested ``CreateEffect…`` children. Only the fields the runtime reads are
    emitted (plus a few neighbours), per the extraction plan's contract.
    """
    from utils.btd6.damage_types import decode_damage_type

    out: dict = {"name": _clean_projectile_name(proj)}
    out["pierce"] = _num(proj.get("pierce", 0))
    out["maxPierce"] = _num(proj.get("maxPierce", 0))
    for key in (
        "ignoreBlockers",
        "usePointCollisionWithBloons",
        "canCollisionBeBlockedByMapLos",
    ):
        out[key] = bool(proj.get(key, False))
    out["radius"] = _num(proj.get("radius", 0))
    out["vsBlockerRadius"] = _num(proj.get("vsBlockerRadius", 0))

    dmg = _first(proj, "DamageModel")
    if dmg is not None:
        out["damage"] = _num(dmg.get("damage", 0))
        out["maxDamage"] = _num(dmg.get("maxDamage", 0))
        ibp = dmg.get("immuneBloonProperties")
        if isinstance(ibp, int):
            dt = decode_damage_type(ibp)
            out["damage_type"] = dt.name
            out["cannot_pop"] = dt.cannot_pop
            out["immuneBloonProperties"] = ibp
        out["distributeToChildren"] = bool(dmg.get("distributeToChildren", False))
        out["overrideDistributeBlocker"] = bool(
            dmg.get("overrideDistributeBlocker", False),
        )
        out["ignoreImmunityDestroy"] = bool(dmg.get("ignoreImmunityDestroy", False))

    travel = _first(
        proj,
        "TravelStraitModel",
        "TravelCurvyModel",
        "TravelStraightModel",
    )
    if travel is not None:
        if "speed" in travel:
            out["speed"] = _num(travel["speed"])
        if "lifespan" in travel:
            out["lifespan"] = _num(travel["lifespan"])

    # Tag-based damage modifiers → the flat ``damageModifierFor<Tag>`` the UI
    # reads. The real bonus is an ADDITIVE stored in ``damageAddative`` (sic —
    # the field is misspelled in the model). ``damageMultiplier`` is a *separate*
    # field that is a neutral ``1.0`` in all but 2 cases across the whole roster,
    # so reading it alone (the old bug) missed 2,467 real bonuses and made it
    # look like the mechanic had been removed — it had not (Ultra-Juggernaut
    # Lead +20 / Ceramic +8 are right here in ``damageAddative``, identical to
    # the wiki). Our schema's ``damageModifierFor<Tag>`` holds that additive.
    for mod in _behaviors(proj, "DamageModifierForTagModel"):
        key = _TAG_TO_DAMAGE_MOD.get(str(mod.get("tag")))
        if not key:
            continue
        add = mod.get("damageAddative")
        if isinstance(add, (int, float)) and add != 0:
            out[key] = _num(add)

    knock = _first(proj, "KnockbackModel")
    if knock is not None and "distance" in knock:
        out["pushAmount"] = _num(knock["distance"])
    # Bloon Crush-style knockback is a PushBackModel: pushAmount + per-blimp
    # multipliers, all committed-confirmed identical (bomb 5-0-0: 20 / x0.25
    # each) under the committed field spellings the Pro view renders.
    push = _first(proj, "PushBackModel")
    if push is not None and "pushAmount" in push:
        out["pushAmount"] = _num(push["pushAmount"])
        for raw_field, schema_field in _PUSH_RENAME.items():
            value = push.get(raw_field)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                out[schema_field] = _num(value)
        if "onlyIfDamaged" in push:
            out["pushOnlyIfDamaged"] = bool(push["onlyIfDamaged"])

    # Cash-dropping projectiles (Sniper Supply Drop's crate, Bloon Trap…)
    # carry a CashModel; the runtime's specials scan surfaces it as
    # "Cash crate $N" off ``cashMinimum`` (the committed wiki shape kept the
    # same field name on the ability's collectables — sniper 0-4-0: 1100).
    cash = _first(proj, "CashModel")
    if cash is not None:
        for raw_field, schema_field in (
            ("minimum", "cashMinimum"),
            ("maximum", "cashMaximum"),
        ):
            value = cash.get(raw_field)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                out[schema_field] = _num(value)

    # filterInvisible: a ProjectileFilterModel with an invisible filter, or the
    # projectile's own filters. The wiki surfaces it as a plain bool.
    out["filterInvisible"] = _projectile_filters_invisible(proj)

    effects = _clean_effects(proj)
    if effects:
        out["effects"] = effects
    return out


def _spawned_projectiles(behavior: dict) -> list[dict]:
    """Child ``ProjectileModel``s a spawn behavior holds, by *structure* not name.

    Spawn models reference their child projectile under many field names —
    ``projectile`` (CreateProjectileOnContact / AlternateProjectile /
    UnstableConcoctionSplash …), ``projectileModel`` (ProjectileOverTime /
    PreEmptiveStrikeLauncher / Submerge …), ``alternateProjectile``
    (PrinceOfDarkness), ``projectileZOMG``/``projectileBFB`` (PhoenixRebirth),
    etc. Matching the *parent type* (the old ``startswith("CreateProjectile")``
    rule) silently dropped ~13 spawn models — and the secondary cluster bombs /
    sub pre-emptive strike / alch splash they fire. So detect a child by its own
    ``$type`` instead, scanning every field value (and one level of list).
    """
    out: list[dict] = []
    for key, value in behavior.items():
        if key == "$type":
            continue
        if isinstance(value, dict) and _short_type(value) == "ProjectileModel":
            out.append(value)
        elif isinstance(value, list):
            out.extend(
                v
                for v in value
                if isinstance(v, dict) and _short_type(v) == "ProjectileModel"
            )
    return out


def _projectile_signature(node: dict) -> tuple:
    """Identity for de-duping projectiles reachable via two spawn paths (an
    explosion can be both an on-contact and on-expire child). Same name + same
    headline stats ⇒ the same projectile; the wiki lists it once, so do we.
    """
    return (
        node.get("name"),
        node.get("damage"),
        node.get("pierce"),
        node.get("radius"),
        node.get("damage_type"),
    )


def _collect_projectiles(proj: dict, _depth: int = 0) -> list[dict]:
    """Flatten a projectile + every projectile it spawns into sibling nodes.

    Many towers deal their damage on a *child* projectile, not the one thrown:
    a bomb's thrown shell carries no ``DamageModel`` — the explosion spawned on
    contact does (the wiki surfaces both as siblings, "Projectile" + "Explosion").
    Cluster/MOAB-shred towers nest further, so we recurse (depth-capped), emit
    each as its own cleaned projectile, and drop exact duplicates.
    """
    out = [_clean_projectile(proj)]
    if _depth < 4:
        for behavior in proj.get("behaviors", []) or []:
            if not isinstance(behavior, dict):
                continue
            for child in _spawned_projectiles(behavior):
                out.extend(_collect_projectiles(child, _depth + 1))
    return out


def _dedupe_projectiles(projectiles: list[dict]) -> list[dict]:
    """Drop projectiles with an identical signature — a child reachable via two
    spawn paths (on-contact *and* on-expire) appears once, as the wiki lists it.
    """
    seen: set[tuple] = set()
    out: list[dict] = []
    for node in projectiles:
        sig = _projectile_signature(node)
        if sig not in seen:
            seen.add(sig)
            out.append(node)
    return out


def _clean_projectile_name(proj: dict) -> str:
    raw_id = proj.get("id")
    if isinstance(raw_id, str) and raw_id:
        return raw_id
    return _clean_name(proj.get("name"), "Projectile")


def _projectile_filters_invisible(proj: dict) -> bool:
    """True if the projectile can hit camo/invisible bloons (a filter allows it)."""
    for filt in proj.get("filters", []) or []:
        if not isinstance(filt, dict):
            continue
        if _short_type(filt) == "FilterInvisibleModel":
            return bool(filt.get("isActive", True))
    return False


def _effect_name(eff: dict) -> str:
    """A status effect's *semantic* name, from the model's own discriminators.

    A stun is stored as a ``SlowModel`` with ``multiplier 0`` — the model class
    alone would mislabel it ("SlowModel"), but the game stamps the semantics on
    the node itself: ``overlayType: "Stun"`` / ``mutationId: "Stun:Strong"``
    (Bomb 5-0-0 Bloon Crush, committed-confirmed as the wiki's "Stun 2s"). The
    runtime's stun detection keys on ``"Stun" in name``, so prefer those
    game-authored markers over the empty/internal ``name`` field.
    """
    overlay = eff.get("overlayType")
    if isinstance(overlay, str) and overlay and overlay != "None":
        return overlay
    mutation = eff.get("mutationId")
    if isinstance(mutation, str) and mutation:
        return mutation.split(":", 1)[0]
    return _clean_name(eff.get("name"), _short_type(eff))


def _clean_effects(proj: dict) -> list[dict]:
    """Named child effects a projectile creates (``CreateEffect…`` / status models).

    The runtime only reads ``name`` + ``lifespan`` off these (stun detection,
    Pro view), so we keep it lean.
    """
    out: list[dict] = []
    for eff in _behaviors(
        proj,
        "CreateEffectOnExhaustFractionModel",
        "CreateEffectOnExpireModel",
        "AddBehaviorToBloonModel",
        "SlowModel",
        "FreezeModel",
        "StunModel",
    ):
        name = _effect_name(eff)
        if name == _short_type(eff):
            # No semantic marker and no model name — a purely visual spawn
            # (hundreds of CreateEffectOn… nodes roster-wide). Emitting the
            # class name would leak an internal string into the Pro view.
            continue
        node: dict = {"name": name}
        if "lifespan" in eff:
            node["lifespan"] = _num(eff["lifespan"])
        out.append(node)
    return out


def _eject(weapon: dict) -> str | None:
    parts = [weapon.get(k) for k in ("ejectX", "ejectY", "ejectZ")]
    if all(p is None for p in parts):
        return None
    return ", ".join(str(_num(p if p is not None else 0)) for p in parts)


# --- Alchemist-style buff window (dual limit: time OR attack count) ----------
# A buff-throwing attack (Berserker Brew / Stronger Stimulant, Acidic Mixture
# Dip) applies a buff that ends at the earlier of a time window OR a number of
# the buffed tower's attacks. The weapon ``rate`` (re-buff cadence) is already
# emitted; this decodes the *window* (``buff_duration`` seconds + ``buff_attack_cap``)
# off the buff-applying projectile so ``btd6_buff_uptime`` can ground an uptime.
#
# VERIFIED against the live dump (2026-06-21, Alchemist-{200,300,320,400,420,500}):
# the buff applier is ``Add{BerserkerBrew,AcidicMixture}ToProjectileModel`` on the
# thrown projectile —
#   * ``lifespan`` — the time window in SECONDS (``lifespanFrames`` is 0, unused);
#     ``-1`` is the Permanent-Brew "never expires" sentinel; ABSENT on the Acidic
#     Mixture Dip lead buff (it is attack-cap-only, no time limit).
#   * nested ``…CheckModel.maxCount`` — the attack-count cap; ``9999999`` is the
#     permanent / no-limit sentinel.
#   * ``rebuffBlockTime`` (seconds) — the per-target re-buff cooldown (5 s @
#     4-0-0); left undecoded for now (a future ``btd6_buff_uptime`` input).
# Decoded values match the wiki cross-check exactly: Berserker Brew 300 = 5 s/25,
# 320 = 6 s/40, Stronger Stimulant 400 = 12 s/40, 420 = 13 s/55, Permanent Brew
# 500 = permanent; Acidic Mixture Dip cap 10 (12 @ x-2-x).
_BUFF_WINDOW_ATTACK_NAMES: frozenset[str] = frozenset(
    {"BeserkerBrewAttack", "AcidicMixture"},
)
# A lifespan/maxCount at or above this is the dump's "permanent / no limit"
# sentinel (Permanent Brew emits lifespan -1 + maxCount 9999999).
_BUFF_NO_LIMIT_SENTINEL = 1_000_000


def _buff_applier(attack: dict) -> dict | None:
    """The ``Add…ToProjectileModel`` that applies the buff, off a buff-throwing
    attack's weapon projectile, or ``None``.

    This is the verified carrier of the buff's ``lifespan`` + nested ``maxCount``
    — NOT the projectile's ``Travel*Model`` (whose ``lifespan`` is flight time).
    """
    for w in attack.get("weapons", []) or []:
        if not isinstance(w, dict):
            continue
        proj = w.get("projectile")
        if not isinstance(proj, dict):
            continue
        for b in proj.get("behaviors", []) or []:
            if isinstance(b, dict):
                short = _short_type(b)
                if short.startswith("Add") and short.endswith("ToProjectileModel"):
                    return b
    return None


def _deep_find_number(node: Any, key: str) -> float | None:
    """First numeric ``key`` anywhere in ``node``'s subtree.

    The attack cap (``maxCount``) lives in a nested ``…CheckModel``, not directly
    on the applier, so a flat read misses it.
    """
    if isinstance(node, dict):
        value = node.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
        for child in node.values():
            found = _deep_find_number(child, key)
            if found is not None:
                return found
    elif isinstance(node, list):
        for child in node:
            found = _deep_find_number(child, key)
            if found is not None:
                return found
    return None


def _buff_window(
    attack: dict,
) -> tuple[float | None, int | None, bool, float | None]:
    """``(buff_duration_seconds, buff_attack_cap, permanent, rebuff_block_seconds)``.

    Permanent Brew (lifespan ``-1`` / maxCount ``9999999``) → ``permanent=True``
    with no numeric duration/cap. The Acidic Mixture Dip lead buff has no
    ``lifespan`` → cap-only (and no ``rebuffBlockTime``). ``rebuff_block`` is the
    per-target re-buff cooldown (the floor on how soon a tower can be re-buffed);
    ``None`` when absent or the ``-1`` permanent sentinel. ``(None, None, False,
    None)`` when no applier is present.
    """
    applier = _buff_applier(attack)
    if applier is None:
        return None, None, False, None
    permanent = False
    duration: float | None = None
    lifespan = applier.get("lifespan")
    if isinstance(lifespan, (int, float)) and not isinstance(lifespan, bool):
        if lifespan < 0:
            permanent = True
        elif lifespan > 0:
            duration = _num(lifespan)
    cap: int | None = None
    max_count = _deep_find_number(applier, "maxCount")
    if max_count is not None:
        if max_count >= _BUFF_NO_LIMIT_SENTINEL:
            # No cap (permanent) — and if there is also no time window, the buff
            # itself is permanent.
            permanent = permanent or duration is None
        elif max_count > 0:
            cap = int(max_count)
    rebuff_block: float | None = None
    rebuff = applier.get("rebuffBlockTime")
    if isinstance(rebuff, (int, float)) and not isinstance(rebuff, bool) and rebuff > 0:
        rebuff_block = _num(rebuff)
    return duration, cap, permanent, rebuff_block


# --- Projectiles per shot, and which damage is fully known --------------------
# An emission model says how many projectiles leave the weapon. The types below
# were read off the 58.1 export (Tack Zone's ArcEmissionModel: count 32). The
# "with offsets" kind names it ``projectileCount``: Heli Pilot fires 2 (quad
# darts are two such weapons), the Mini-Comanche 3.
_SINGLE_EMISSIONS: frozenset[str] = frozenset(
    {
        "SingleEmissionModel",
        "SingleEmmisionTowardsTargetModel",  # sic
        "SingleEmissionAtTowerModel",
        "InstantDamageEmissionModel",
        "EmissionClosestOffsetModel",
        "RandomTargetSpreadModel",
        "LineProjectileEmissionModel",
    },
)
_COUNTED_EMISSIONS: dict[str, str] = {
    "ArcEmissionModel": "count",
    "RandomArcEmissionModel": "count",
    "RandomEmissionModel": "count",
    "ParallelEmissionModel": "count",
    "AdoraEmissionModel": "count",
    "EmissionOverTimeModel": "count",
    "EmissionWithOffsetsModel": "projectileCount",
}


def _emission_count(emission: Any) -> int | None:
    """How many projectiles one emission fires, or ``None`` when it varies."""
    short = _short_type(emission)
    if short in _SINGLE_EMISSIONS:
        return 1
    key = _COUNTED_EMISSIONS.get(short)
    value = emission.get(key) if key else None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


# Weapon behaviors that take turns: the weapons of one attack do not all fire
# together (Buccaneer's left and right guns), so their counts must not be added.
_TURN_TAKING: frozenset[str] = frozenset(
    {"FireAlternateWeaponModel", "FireWhenAlternateWeaponIsReadyModel"},
)


def _attack_count(weapons: list) -> int | None:
    """Projectiles per shot over all weapons of an attack that fire together.

    Weapons with their own speeds (Druid's thorns and lightning) have no shared
    "shot", so there the number stays unknown.
    """
    counts = [_emission_count(w.get("emission")) for w in weapons]
    if any(count is None for count in counts):
        return None
    if len(weapons) > 1:
        if len({w.get("rate") for w in weapons}) > 1:
            return None
        if any(_behaviors(w, *_TURN_TAKING) for w in weapons):
            return None
    return sum(count for count in counts if count is not None)


# The damage of an attack is only called known when every behavior on it is one
# that cannot change a projectile's damage, the number of hits or the attack
# speed. These are ALLOW lists on purpose: a model type nobody has looked at
# (burns, crits, bouncing, repeat hits, ramping speed...) means "unknown".
_HARMLESS_WEAPON: frozenset[str] = frozenset(
    {
        "ThrowMarkerOffsetModel",
        "IgnoreThrowMarkerModel",
        "FireFromAirUnitModel",
        "WeaponRateMinModel",
        "AlternateAnimationModel",
        "CycleAnimationModel",
        "AnimateAirUnitOnFireModel",
        "SetTriggerOnAirUnitFireModel",
        "EjectAnimationModel",
        "RateBasedAnimationOffsetModel",
        "RandomRotationWeaponBehaviorModel",
        "RandomAngleOffsetModel",
        "ZeroRotationModel",
        "UseAttackRotationModel",
        "OffsetModel",
        "FlipFollowPathModel",
        "ResetRateOnInitialiseModel",
        "LineEffectModel",
    },
)
_HARMLESS_PROJECTILE: frozenset[str] = frozenset(
    {
        "DamageModel",
        "DamageModifierForTagModel",  # its bonus is reported next to the damage
        "DamageImmunityBypassModel",
        "ProjectileFilterModel",
        "DisplayModel",
        "AgeModel",
        "InstantModel",
        "TravelStraitModel",
        "TravelStraitSlowdownModel",
        "TravelCurvyModel",
        "RandomRangeTravelStraitModel",
        "ArriveAtTargetModel",
        "FollowPathModel",
        "TrackTargetModel",
        "TrackTargetWithinTimeModel",
        "RotateModel",
        "HeightOffsetProjectileModel",
        "ScaleProjectileModel",
        "KnockbackModel",
        "PushBackModel",
        "WindModel",
        "SlowModel",
        "SlowModifierForTagModel",
        "FreezeModel",
        "FreezeModifierForTagsModel",
        "RemoveBloonModifiersModel",
        "RemoveMutatorsFromBloonModel",
        "CollideExtraPierceReductionModel",
        "ProjectileBlockerCollisionReboundModel",
        "ExpireProjectileOnBossSpawnedModel",
        "DestroyProjectileIfTowerDestroyedModel",
        "CreateEffectFromCollisionToCollisionModel",
        "WeaponRateAnimationSpeedModel",
    },
)
_HARMLESS_TOWER: frozenset[str] = frozenset(
    {
        "AttackModel",
        "AttackAirUnitModel",
        "AirUnitModel",
        "AbilityModel",  # reported apart: the figure is without abilities
        "DisplayModel",
        "PlayAnimationIndexModel",
        "LinkProjectileRadiusToTowerRangeModel",
        "LinkDisplayScaleToTowerRangeModel",
        "RectangleFootprintModel",
        "CircleFootprintModel",
        "SyncTargetPriorityWithSubTowersModel",
        "CanBuffIndicatorModel",
        "FreezeNearbyWaterModel",
        "SlowBloonsZoneModel",
        "OverrideCamoDetectionModel",
        "VisibilitySupportModel",
        "TowerRadiusModel",
        "DartlingMaintainLastPosModel",
        "RotateToDefaultPositionTowerModel",
        "SwitchTargetSupplierOnUpgradeModel",
        "TargetSupplierSupportModel",
        "RemoveMutatorOnUpgradeModel",
        "PlacementAreaTypeRangeBuffModel",
        "CreateEffectOnAirUnitModel",
        "KeepTowerZAtTerrainHeightModel",
        "MerchantShipModel",
        "PerRoundCashBonusTowerModel",
        "MoabShoveZoneModel",
    },
)
# Sounds and pictures come in many model types; none of them deals damage.
_COSMETIC_PREFIXES = ("CreateSound", "CreateEffect", "Eject", "AlternatingEjectEffect")
_COSMETIC_SPAWNS = frozenset({"CreateEffectProjectileAfterTimeModel"})


def _only_harmless(node: dict, allowed: frozenset[str]) -> bool:
    for behavior in node.get("behaviors", []) or []:
        short = _short_type(behavior)
        if short in _COSMETIC_SPAWNS:
            return False
        if short not in allowed and not short.startswith(_COSMETIC_PREFIXES):
            return False
    return True


def _known_hits(proj: dict, count: int) -> list[dict] | None:
    """The hits of one projectile when each lands once, or ``None`` if unknown.

    A bomb deals its damage through one explosion made on contact. That is
    followed only where it can happen exactly once per projectile (pierce 1).
    """
    contact = _behaviors(proj, "CreateProjectileOnContactModel")
    rest = {
        **proj,
        "behaviors": [b for b in proj.get("behaviors", []) or [] if b not in contact],
    }
    if len(contact) > 1 or not _only_harmless(rest, _HARMLESS_PROJECTILE):
        return None
    hits: list[dict] = []
    damage_model = _first(proj, "DamageModel")
    damage = _num((damage_model or {}).get("damage", 0))
    bonus: dict[str, Any] = {}
    for mod in _behaviors(proj, "DamageModifierForTagModel"):
        if mod.get("damageMultiplier", 1.0) != 1.0:
            return None
        added = mod.get("damageAddative")
        if isinstance(added, (int, float)) and added:
            tag = str(mod.get("tag") or "")
            if tag not in _TAG_TO_DAMAGE_MOD or tag in bonus:
                return None
            bonus[tag] = _num(added)
    if damage or bonus:
        hit: dict = {"count": count, "damage": damage}
        if bonus:
            hit["bonus"] = bonus
        hits.append(hit)
    for spawner in contact:
        child = spawner.get("projectile")
        made = _emission_count(spawner.get("emission"))
        if proj.get("pierce") != 1 or not isinstance(child, dict) or made is None:
            return None
        inner = _known_hits(child, count * made)
        if inner is None:
            return None
        hits.extend(inner)
    return hits


def _known_shots(weapons: list) -> list[dict] | None:
    """Every hit an attack can land per shot, or ``None`` if any part is unknown.

    One entry per damaging projectile kind: ``count`` per shot, ``rate`` (seconds
    between shots), ``damage`` and the ``bonus`` per bloon tag.
    """
    shots: list[dict] = []
    for weapon in weapons:
        count = _emission_count(weapon.get("emission"))
        proj = weapon.get("projectile")
        rate = weapon.get("rate")
        if count is None or not isinstance(proj, dict) or not rate or rate <= 0:
            return None
        if not _only_harmless(weapon, _HARMLESS_WEAPON):
            return None
        hits = _known_hits(proj, count)
        if hits is None:
            return None
        shots.extend({**hit, "rate": _num(rate)} for hit in hits)
    return shots


def _all_damage_known(model: dict, attacks: list[dict], subtowers: list) -> bool:
    """True when nothing on the tower deals or changes damage in an unread way."""
    return (
        not subtowers
        and any(attack.get("shots") for attack in attacks)
        and all("shots" in attack for attack in attacks)
        and _only_harmless(model, _HARMLESS_TOWER)
    )


def _clean_attack(attack: dict, index: int) -> dict:
    """A raw ``AttackModel`` → cleaned attack node (one entry per weapon's projectile)."""
    out: dict = {"name": _clean_name(attack.get("name"), f"Attack {index + 1}")}
    weapons = attack.get("weapons", []) or []
    if weapons:
        first = weapons[0]
        if "rate" in first:
            out["rate"] = _num(first["rate"])
        ej = _eject(first)
        if ej is not None:
            out["eject"] = ej
        out["fireWithoutTarget"] = bool(first.get("fireWithoutTarget", False))
        out["fireBetweenRounds"] = bool(first.get("fireBetweenRounds", False))
    projectiles: list[dict] = []
    for w in weapons:
        if not isinstance(w, dict):
            continue
        if isinstance(w.get("projectile"), dict):
            projectiles.extend(_collect_projectiles(w["projectile"]))
        # A weapon can also fire projectiles via its own behaviors — e.g. the
        # bomb's secondary cluster comes from an ``AlternateProjectileModel`` on
        # the weapon, not from ``weapon.projectile``.
        for behavior in w.get("behaviors", []) or []:
            if isinstance(behavior, dict):
                for child in _spawned_projectiles(behavior):
                    projectiles.extend(_collect_projectiles(child))
        # …and via its emission model: Prince of Darkness reanimates BFBs from
        # ``weapon.emission.alternateProjectile`` (ProjectileBfb, damage 100 —
        # committed-confirmed). Same structural rule as ``_spawned_projectiles``:
        # detect children by their own ``$type``, whatever the field name.
        emission = w.get("emission")
        if isinstance(emission, dict):
            for child in _spawned_projectiles(emission):
                projectiles.extend(_collect_projectiles(child))
    out["projectiles"] = _dedupe_projectiles(projectiles)
    # Projectiles per shot, read from each weapon's emission. ``None`` where the
    # model does not state a fixed number; never a guess.
    out["count"] = _attack_count(weapons)
    shots = _known_shots(weapons)
    if shots is not None:
        out["shots"] = shots
    out["targetTypes"] = "Depends on targeting option"
    if "range" in attack:
        out["range"] = _num(attack["range"])
    out["attackThroughWalls"] = bool(attack.get("attackThroughWalls", False))
    out["framesBeforeRetarget"] = _num(attack.get("framesBeforeRetarget", 0))
    out["sharedGridRange"] = _num(attack.get("sharedGridRange", 0))
    # The wiki surfaces an attack-level camo flag = any projectile can see camo.
    out["filterInvisible"] = any(p.get("filterInvisible") for p in out["projectiles"])
    # Buff-throwing attacks: decode the dual-limit window (time + attack cap) the
    # buff applies to its target, so btd6_buff_uptime can ground an uptime.
    if out["name"] in _BUFF_WINDOW_ATTACK_NAMES:
        duration, cap, permanent, rebuff_block = _buff_window(attack)
        if permanent:
            out["buff_permanent"] = True
        if duration is not None:
            out["buff_duration"] = duration
        if cap is not None:
            out["buff_attack_cap"] = cap
        if rebuff_block is not None:
            out["buff_rebuff_block"] = rebuff_block
    return out


def _clean_ability(ability: dict, index: int) -> dict:
    # Prefer the game's own player-facing name (``displayName`` is already English
    # — "Cocktail of Fire", "Firestorm") over the internal model name.
    display = ability.get("displayName")
    name = display if isinstance(display, str) and display else None
    out: dict = {
        "name": name or _clean_name(ability.get("name"), f"Ability {index + 1}"),
    }
    if "cooldown" in ability:
        out["cooldown"] = _num(ability["cooldown"])
    # An ability fires its own attacks — either direct AttackModel behaviors or
    # under an ActivateAttackModel's ``attacks[]`` (Sniper Supply Drop's cash
    # crate rides the latter); surface their projectiles + bad dmg.
    ability_attacks = _behaviors(ability, "AttackModel")
    for activate in _behaviors(ability, "ActivateAttackModel"):
        ability_attacks += [
            a for a in activate.get("attacks", []) or [] if isinstance(a, dict)
        ]
    projectiles: list[dict] = []
    for attack in ability_attacks:
        for w in attack.get("weapons", []) or []:
            if isinstance(w, dict) and isinstance(w.get("projectile"), dict):
                projectiles.extend(_collect_projectiles(w["projectile"]))
    if projectiles:
        out["projectiles"] = _dedupe_projectiles(projectiles)
    for key in ("damageToBad", "damageToNonBad"):
        # These live on DamageModel children of the ability's attacks.
        for attack in ability_attacks:
            for w in attack.get("weapons", []) or []:
                proj = w.get("projectile") if isinstance(w, dict) else None
                dm = _first(proj, "DamageModel") if isinstance(proj, dict) else None
                if dm and key in dm:
                    out[key] = _num(dm[key])
    # Bomb Blitz-style damage-all abilities: a pair of AbilityDamageAllModel
    # nodes whose ``inclusive`` flag splits the BFB-and-up class from the rest
    # (verified identical to the committed pair — bomb 0-0-5: inclusive 2000
    # == damageToBad, exclusive 9999999 == damageToNonBad).
    for dmg_all in _behaviors(ability, "AbilityDamageAllModel"):
        value = dmg_all.get("damage")
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            continue
        key = "damageToBad" if dmg_all.get("inclusive") else "damageToNonBad"
        out[key] = _num(value)
    return out


def _income(model: dict) -> dict:
    """Cash-income fields the runtime scans for (banana farm / village / etc.)."""
    out: dict = {}
    per_round = _first(model, "PerRoundCashBonusTowerModel")
    if per_round is not None and "cashPerRound" in per_round:
        out["cashPerRound"] = _num(per_round["cashPerRound"])
    gen = _first(model, "BananaCentralBuffModel", "MoneyPerRoundModel")
    if gen is not None and "minimum" in gen:
        out["cashMinimum"] = _num(gen["minimum"])
    return out


def _placement(model: dict) -> dict:
    area = model.get("areaTypes", []) or []
    return {
        "placeableOnLand": _AREA_LAND in area,
        "placeableOnWater": _AREA_WATER in area,
        "placeableOnTrack": _AREA_TRACK in area,
    }


def _target_types(model: dict) -> dict:
    """The ``targetTypeFirst/Last/Close/Strong`` booleans from ``targetTypes[]``."""
    available = {
        t.get("id") for t in model.get("targetTypes", []) or [] if isinstance(t, dict)
    }
    return {
        "targetTypeFirst": "First" in available,
        "targetTypeLast": "Last" in available,
        "targetTypeClose": "Close" in available,
        "targetTypeStrong": "Strong" in available,
    }


# Models that spawn a sub-tower / minion → the field(s) holding its embedded
# TowerModel. All mechanisms verified against v55.1 (2026-06-09 evidence pass;
# the per-mechanism committed confirmations are in
# btd6-gamedata-decode-status.md step 5c):
#   * AbilityCreateTower (Phoenix, Adora's Ball of Light) / CreateTower
#     (Engineer sentries, Etienne's UAV, hero totems): ``towerModel``/``tower``.
#   * MorphTower: ``towerModel`` when the morphed form is embedded directly
#     (DanDMonke's Masqued Macaque), ``secondaryTowerModel`` for Alchemist's
#     Total Transformation (its ``towerModel`` is null — there is NO
#     named-reference morph anywhere in v55.1; the standalone
#     TransformedMonkey*.json files are orphans nothing references).
#   * BeastHandlerLeash: the equipped beast(s) — ``towerModel`` plus
#     ``towerModelSecond`` on dual-path crosspaths (two beasts at once).
#   * ComancheDefence (Heli 0-0-4+): the Mini-Comanche reinforcement.
#   * TowerCreateTower (Wizard 0-5-0 PermaPhoenix, Corvus' Spirit) and
#     TranceTotemSpawner (Mermonkey 0-0-4+): persistent spawned towers.
# ``FindDeploymentLocationModel`` (Heli 0-5-0) is intentionally absent: its
# ``towerModel`` is a second copy of the Marine that ``CreateTowerModel``
# already emits — wiring it would double-emit.
_SUBTOWER_SPAWN_TYPES: dict[str, tuple[str, ...]] = {
    "AbilityCreateTowerModel": ("towerModel", "tower"),
    "MorphTowerModel": ("towerModel", "secondaryTowerModel"),
    "CreateTowerModel": ("towerModel", "tower"),
    "BeastHandlerLeashModel": ("towerModel", "towerModelSecond"),
    "ComancheDefenceModel": ("towerModel",),
    "TowerCreateTowerModel": ("towerModel",),
    "TranceTotemSpawnerModel": ("tower",),
    # Engineer Sentry Expert (4-x-x): the spawner projectile picks one of four
    # typed sentries, embedded under per-type fields (names SentryCrushing /
    # SentryBoom / SentryCold / SentryEnergy, each with a 25 s TowerExpireModel
    # — committed-confirmed). Decoded post-cutover (2026-06-10); the committed
    # typed entries were carried forward until then.
    "CreateTypedTowerModel": (
        "crushingTower",
        "boomTower",
        "coldTower",
        "energyTower",
    ),
    # Engineer paragon's sentry-pad ability: ``towers`` is a LIST of the
    # three colour sentries (Green/Red/Blue); each nests a CreateTowerModel
    # deploying the identical "SentryParagonChild" — handled (deduped) in
    # ``_subtowers`` so the committed fourth roster entry survives.
    "CreateSequencedTypedTowerCurrentIndexModel": ("towers",),
    # Magus Perfectus' phoenix: ``towerModels`` lists five DarkPhoenixV1–V5
    # variants (per-degree skins) verified combat-identical — deduped to one.
    "TowerCreateParagonTowerModel": ("towerModels",),
}


def _find_spawn_models(node: Any) -> list[dict]:
    """Every sub-tower-spawn model reachable from ``node``, WITHOUT descending
    into the towers they spawn (those nested towers carry their own spawns, which
    are not this tower's minions).
    """
    out: list[dict] = []
    if isinstance(node, dict):
        short = _short_type(node)
        if short in _SUBTOWER_SPAWN_TYPES:
            out.append(node)
            nested_fields = _SUBTOWER_SPAWN_TYPES[short]
            for key, value in node.items():
                if key not in nested_fields:
                    out.extend(_find_spawn_models(value))
            return out
        for value in node.values():
            out.extend(_find_spawn_models(value))
    elif isinstance(node, list):
        for value in node:
            out.extend(_find_spawn_models(value))
    return out


def _clean_subtower_name(nested: dict) -> str:
    display = nested.get("displayName")
    if isinstance(display, str) and display:
        return display
    name = str(nested.get("name") or "Minion")
    # The v58 Mod Helper serializer prefixes every model's ``name`` with its
    # model class ("TowerModel_BuccaneerPlane"); v55 dumps carried the bare
    # id ("BuccaneerPlane"). Strip it so curated-name lookups stay stable.
    name = name.removeprefix("TowerModel_")
    # strip a trailing level/index ("MasquedMacaque 10" -> "MasquedMacaque").
    head, _, tail = name.rpartition(" ")
    return head if head and tail.isdigit() else name


def _map_spawned_tower(spawn: dict, nested: dict) -> dict:
    """One embedded TowerModel → a cleaned subtower node (+ lifespan)."""
    node: dict = {"name": _clean_subtower_name(nested)}
    node.update(_map_tier(nested, _subtower=True))
    for src, dst in (
        ("towerLifetime", "lifespan"),
        ("towerLifetimeFrames", None),
    ):
        if dst and src in spawn:
            node[dst] = _num(spawn[src])
    # Persistent spawns carry their window on the embedded model's own
    # TowerExpireModel, not the spawn (Heli's Marine 30s, Wizard's Lava
    # Phoenix 20s — both committed-confirmed). Only fill when the spawn
    # gave no (or a zero) lifespan, so timed spawns keep their value.
    if not node.get("lifespan"):
        for behavior in nested.get("behaviors", []) or []:
            if (
                isinstance(behavior, dict)
                and _short_type(behavior) == "TowerExpireModel"
            ):
                value = behavior.get("lifespan")
                if isinstance(value, (int, float)) and value:
                    node["lifespan"] = _num(value)
                break
    return node


def _subtowers(model: dict) -> list[dict]:
    """Spawned sub-towers ("minions") as cleaned tier nodes + their lifespan.

    Each nested ``TowerModel`` is mapped like any tier (its attacks/abilities),
    so questions like "Prince of Darkness minion pierce" resolve. ``_subtower``
    short-circuits the recursion so a minion's own (rare) spawns don't nest.

    A spawn field may hold one TowerModel or a LIST of them (the engineer
    paragon's three colour sentries; Magus' five phoenix skins). Dedupe is
    **scoped**, never blanket: only ``TowerCreateParagonTowerModel`` list
    entries (per-degree skins, combat-identical, differing only by name) and
    the sequenced spawner's nested deployed children (three copies of one
    sentry) collapse; every other spawn keeps historical one-entry-per-model
    behaviour (two same-stat beasts must never merge).
    """

    def _dedupe(nodes: list[dict]) -> list[dict]:
        seen: set[str] = set()
        kept: list[dict] = []
        for node in nodes:
            # Key excludes the display name — the variants differ only there.
            key = json.dumps(
                {k: v for k, v in node.items() if k != "name"},
                sort_keys=True,
                default=str,
            )
            if key not in seen:
                seen.add(key)
                kept.append(node)
        return kept

    out: list[dict] = []
    for spawn in _find_spawn_models(model):
        short = _short_type(spawn)
        spawn_nodes: list[dict] = []
        for field_name in _SUBTOWER_SPAWN_TYPES[short]:
            value = spawn.get(field_name)
            nested_list = value if isinstance(value, list) else [value]
            for nested in nested_list:
                if isinstance(nested, dict):
                    spawn_nodes.append(_map_spawned_tower(spawn, nested))
        if short == "TowerCreateParagonTowerModel":
            spawn_nodes = _dedupe(spawn_nodes)
        if short == "CreateSequencedTypedTowerCurrentIndexModel":
            # The colour sentries each deploy an identical child sentry via a
            # nested CreateTowerModel. Committed treats that child as part of
            # this tower's roster ("Modified Sentry Paragon"), so emit it —
            # deduped — alongside its parents rather than losing it to the
            # minion-spawns-don't-nest rule.
            child_nodes: list[dict] = []
            for nested_spawn in _find_spawn_models(
                [spawn.get(f) for f in _SUBTOWER_SPAWN_TYPES[short]],
            ):
                for field_name in _SUBTOWER_SPAWN_TYPES[_short_type(nested_spawn)]:
                    child = nested_spawn.get(field_name)
                    if isinstance(child, dict):
                        child_nodes.append(_map_spawned_tower(nested_spawn, child))
            spawn_nodes += _dedupe(child_nodes)
        out.extend(spawn_nodes)
    return out


# Effect numbers we can decode directly off a ``*ZoneModel``. Only a few of the
# 28 zone types carry one (slow %, cash multiplier, radius); the rest are
# name/flag-only and fall back to a curated/textTable description (decode-status
# step 5). We never fabricate a player-facing zone name — the dump's are
# internal (``"SlowBloonsZoneModel_NonMoabs"``); curated names ("Arctic Wind")
# stay owned by the wiki layer, so the audit aligns by name and ignores ours.
_ZONE_NUMERIC_FIELDS: tuple[str, ...] = (
    "speedScale",
    "speedChange",
    "multiplier",
    "cashMultiplier",
    "zoneRadius",
    "radius",
    "range",
    "lifespan",
    # Village Monkey Business discount aura (x-x-1+): committed prose pins both
    # numbers — "Provides 10% discount ... tier 3 or less" == discountMultiplier
    # 0.1 (a fraction) + tierCap 3.
    "discountMultiplier",
    "tierCap",
)


# Renamed zone fields: a few zones carry an effect under a dump field name that
# differs from the committed schema field the runtime renders. Confirmed exact
# against the committed wiki value on a matching tier before being listed here.
#   * Heli Pilot "MOAB Shove" (0-0-3+): per-blimp push-speed caps. Verified vs the
#     committed zone on every tier (e.g. Comanche Defense 0-0-4: MOAB -0.51, BFB
#     -0.11, ZOMG 0.09). Negative = shoved backward (maintainer-confirmed
#     2026-06-08). DDT is intentionally NOT emitted: an exhaustive whole-dump
#     search (2026-06-08) confirmed ``moab/bfb/zomgPushSpeedScaleCap`` are the ONLY
#     three push caps in all 9,916 files — there is no ``ddtPushSpeedScaleCap``
#     anywhere. The game text ("shove MOAB-class Bloons, reversing or slowing") +
#     the maintainer's in-game check (DDT slowed, not stopped) say DDT IS affected;
#     the engine applies the heaviest-handled (ZOMG) cap to it, which the committed
#     data mirrors. We never fabricate a DDT number the dump lacks — the renderer
#     surfaces the curated ZOMG-mirror; the cutover owns whether to keep it.
_ZONE_RENAME: dict[str, str] = {
    "moabPushSpeedScaleCap": "multiplierForMoab",
    "bfbPushSpeedScaleCap": "multiplierForBfb",
    "zomgPushSpeedScaleCap": "multiplierForZomg",
}


def _thorn_zones(sotf: dict) -> list[dict]:
    """Spirit of the Forest's three thorn rings (Druid x5x), decoded from the
    ``SpiritOfTheForestModel``'s nested ``damageOverTimeZoneModel{Far,Middle,
    Close}`` → committed-schema zone entries. Verified field-identical against
    the committed wiki-era entries on all five tiers (050/051/052/150/250),
    including the path-1 crosspaths' ``immuneBloonProperties`` 0 (Avatar of
    Wrath line pops everything; the rest are Sharp/17). Ranges live on the
    SotF model itself: close=``closeRange``, middle=``middleRange``, far=∞
    (no radius field, matching committed).
    """
    from utils.btd6.damage_types import decode_damage_type

    out: list[dict] = []
    radii = {"Close": sotf.get("closeRange"), "Middle": sotf.get("middleRange")}
    for ring in ("Far", "Middle", "Close"):  # committed order
        zone = sotf.get(f"damageOverTimeZoneModel{ring}")
        if not isinstance(zone, dict):
            continue
        bm = zone.get("behaviorModel")
        if not isinstance(bm, dict):
            continue
        entry: dict = {
            "kind": "DamageOverTimeZone",
            # The mutatorId is the stable per-ring discriminator
            # ("SpiritOfTheForestFar"/"...Medium"/"...Close"); the curated
            # rename maps it to "Thorn zone (far/middle/close)".
            "name": str(zone.get("mutatorId") or f"SpiritOfTheForest{ring}"),
            "damage": _num(bm.get("damage", 0)),
        }
        ibp = bm.get("immuneBloonProperties")
        if isinstance(ibp, int):
            dt = decode_damage_type(ibp)
            entry["damage_type"] = dt.name
            entry["cannot_pop"] = dt.cannot_pop
            entry["immuneBloonProperties"] = ibp
        entry["interval"] = _num(bm.get("interval", 0))
        entry["initialDelay"] = _num(bm.get("initialDelay", 0))
        entry["distributeToChildren"] = bool(bm.get("distributeToChildren", False))
        # The nested tag bonus: additive vs the Ceramic+Moabs pair is the
        # committed ``damageModifierForCeramicOrMoabs`` (14/4/8 close/mid/far).
        # Only that exact tag set has a committed schema field — never guess.
        tags = set(bm.get("bloonTagsList") or [])
        additive = bm.get("additive")
        if tags == {"Ceramic", "Moabs"} and isinstance(additive, (int, float)):
            entry["damageModifierForCeramicOrMoabs"] = _num(additive)
        radius = radii.get(ring)
        if isinstance(radius, (int, float)) and radius:
            entry["radius"] = _num(radius)
        out.append(entry)
    return out


def _zones(model: dict) -> list[dict]:
    """Start of zone decoding: each ``*ZoneModel`` in the tier's top-level
    behaviors → a structured entry (kind + internal name + any decodable
    effect number / bloon tag). Presence-and-number only; display names and the
    long DESCRIPTION_ONLY tail are deferred (see ``btd6-gamedata-decode-status``).
    """
    out: list[dict] = []
    for behavior in model.get("behaviors", []) or []:
        if not isinstance(behavior, dict):
            continue
        short = _short_type(behavior)
        if short == "SpiritOfTheForestModel":
            out.extend(_thorn_zones(behavior))
            continue
        if short == "CashbackZoneModel":
            # Modelled as a zone in the dump but a *buff* in the committed
            # schema (the renderer's cashbackZoneMultiplier) — decoded in
            # ``_buffs``; skipping here prevents a value-less zone husk.
            continue
        if not short.endswith("ZoneModel"):
            continue
        entry: dict = {
            "kind": short[: -len("Model")],
            "name": _clean_name(behavior.get("name"), short),
        }
        for field_name in _ZONE_NUMERIC_FIELDS:
            value = behavior.get(field_name)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                entry[field_name] = _num(value)
        if short == "BuffBlowbackZoneModel" and "multiplier" in entry:
            # Dan D'Monke level 15: strengthens every Monkey's wind effects. A
            # plain ``multiplier`` on a zone is read as a slow on Bloons.
            entry["blowbackMultiplier"] = entry.pop("multiplier")
        for raw_field, schema_field in _ZONE_RENAME.items():
            value = behavior.get(raw_field)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                entry[schema_field] = _num(value)
        tag = behavior.get("bloonTag")
        if isinstance(tag, str) and tag:
            entry["bloonTag"] = tag
            # ``inclusive`` disambiguates the tag: True = affects bloons WITH
            # the tag, False = everything WITHOUT it. Obyn's totem carries two
            # SlowBloonsZones both tagged "Moabs" — one inclusive (MOABs x0.8),
            # one exclusive (everything else x0.6); dropping the flag inverts
            # the exclusive zone's meaning.
            inclusive = behavior.get("inclusive")
            if isinstance(inclusive, bool):
                entry["inclusive"] = inclusive
        out.append(entry)
    return out


# Buff/support decode. A buff model's raw effect field → the committed
# buff-schema field (``btd6_upgrade_detail_service._BUFF_FIELDS`` + the cash
# fields the wiki stores). ONLY mappings whose value is **confirmed exact
# against the committed wiki buff on a matching tier** belong here (correctness
# over coverage); each line below was verified field-by-field:
#   * RateSupportModel.multiplier → rateMultiplier              (Sniper 0-5-x: 0.75)
#   * PoplustSupportModel.{rate,pierce}PercentIncrease → {rate,pierce}Percentage
#                                                              (Druid 0-0-5: 0.15/0.15)
#   * SubCommanderSupportModel.{pierceIncrease,damageIncrease,damageScale}
#       → pierceAdditive / damageAdditive / damageMultiplier   (Sub 0-0-5: 4/0/2)
#   * PiercePercentageSupportModel.percentIncrease → pierceMultiplier
#                                                  (Mermonkey 3/4/5-xx: 1.1/1.2/1.4)
#   * TradeEmpireBuffModel.{cashPerRoundPerMechantship,cashPerRoundPerFavouredTrades,
#       damageBuff,ceramicDamageBuff,moabDamageBuff}
#       → same-name cash + damageAdditive[ForCeramic/ForMoabs] (Bucc 0-0-5: 10/20/1/1/1)
# Other types stay deferred until each is likewise confirmed (e.g.
# PierceSupportModel.pierce was NOT confirmable). See
# ``btd6-gamedata-decode-status.md`` step 5 for the worklist + decode classes.
_BUFF_FIELD_MAP: dict[str, dict[str, str]] = {
    "RateSupportModel": {"multiplier": "rateMultiplier"},
    "PoplustSupportModel": {
        "ratePercentIncrease": "ratePercentage",
        "piercePercentIncrease": "piercePercentage",
    },
    "SubCommanderSupportModel": {
        "pierceIncrease": "pierceAdditive",
        "damageIncrease": "damageAdditive",
        "damageScale": "damageMultiplier",
    },
    "PiercePercentageSupportModel": {"percentIncrease": "pierceMultiplier"},
    "TradeEmpireBuffModel": {
        "cashPerRoundPerMechantship": "cashPerRoundPerMechantship",
        "cashPerRoundPerFavouredTrades": "cashPerRoundPerFavouredTrades",
        "damageBuff": "damageAdditive",
        "ceramicDamageBuff": "damageAdditiveForCeramic",
        "moabDamageBuff": "damageAdditiveForMoabs",
    },
    # rangeMultiplier passes through 1:1 (Mermonkey in-water buff: 1.35).
    "PlacementAreaTypeRangeBuffModel": {"rangeMultiplier": "rangeMultiplier"},
    # Engineer/Spike start-of-round buff: modifier 0.25→rateMultiplier; the
    # ``duration`` is a ROUND count, not seconds (the raw ``durationFrames`` is
    # 0), so it maps to ``duration_rounds`` — keeping ``lifespan`` exclusively
    # for second-valued windows. ``trigger`` ("start_of_round") carries the rest.
    "StartOfRoundRateBuffModel": {
        "modifier": "rateMultiplier",
        "duration": "duration_rounds",
    },
    # Desperado bottom-path lives-lost buff (the Vigilante line: Nomad/Enforcer/
    # …). Fires when a life leaks — confirmed by the raw field names. The two 1:1
    # effects + the cash-on-leak multiplier are here; the seconds-valued active /
    # cooldown windows are *Frames in the dump and live in ``_BUFF_FRAME_FIELDS``.
    # cashOnLeakMultiplier 2.0 = a leaked bloon grants 2x its value as cash (same
    # mechanic as Bloon Trap / Obyn's trees).
    "VigilanteTowerBehaviorModel": {
        "loseLifeAttackSpeedBuff": "rateMultiplier",
        "loseLifeRangeBuff": "rangeAdditive",
        "bloonLeakValueModifier": "cashOnLeakMultiplier",
    },
    # Wizard Necromancer "Undead Bloon buff": the committed wiki data maps
    # distanceMultiplier→lifespanMultiplier (raw 1.5 == wiki 1.5), so it is the
    # correct field correspondence for this type, not a coincidence.
    "PrinceOfDarknessZombieBuffModel": {
        "damageIncrease": "damageAdditive",
        "distanceMultiplier": "lifespanMultiplier",
    },
    # Ninja "Shinobi Tactics" (0-3-0+) attack-speed aura. The dump's dedicated
    # model carries only ``multiplier`` (the cooldown scale, NOT a SupportModel/
    # BuffModel-suffixed type, which is why earlier suffix-filtered discovery
    # missed it). Raw ``multiplier`` 0.92 == committed wiki ``rateMultiplier`` 0.92
    # and its ``maxStackSize`` 20 == committed 20 (Shinobi stacks to 20 ninjas).
    # The committed buff also lists +8% pierce, but that lives on a different
    # mechanism — this model has no pierce field, so we map only the confirmed rate.
    "SupportShinobiTacticsModel": {"multiplier": "rateMultiplier"},
    # Range aura (Village / heroes / Mermonkey conch / Ninja paragon). The
    # fraction-vs-multiplier ambiguity that kept this DEFER is now pinned by
    # FOUR independent committed confirmations (2026-06-09 evidence pass):
    # Mermonkey 0-0-5 conch buffs[0] rangeAdditive 0 / rangePercentage 0.15 ==
    # dump additive 0.0 / multiplier 0.15 (both fields, identity); Ninja
    # paragon base buffs[2] rangeAdditive 10 / rangePercentage 0 == dump 10.0 /
    # 0.0 (the zero cross-checks each mapping); Etienne L2/L16 prose "10%/20%
    # more range" == multiplier 0.1/0.2; Obyn L11 prose "+5 range" ==
    # additive 5.0. So: additive = flat range, multiplier = a FRACTION
    # (0.1 = +10%), never a true multiplier.
    "RangeSupportModel": {
        "additive": "rangeAdditive",
        "multiplier": "rangePercentage",
    },
    # Striker Jones L7+ Mortar blast-radius aura: committed
    # heroes/striker_jones.json levels/7/buffs[0] radiusMultiplier 1.1 == dump
    # multiplier 1.1 (identity; the prose "increased by 10%" agrees). Unlike
    # RangeSupport, this ``multiplier`` IS a true multiplier — per-$type
    # semantics, never assume across types.
    "ProjectileRadiusSupportModel": {"multiplier": "radiusMultiplier"},
    # Benjamin's Bank Hack (L5+: banks earn more). Committed prose states both
    # numbers: L5 description "all banks earn +5% income" == dump multiplier
    # 0.05; L9 "Bank hack increased to 12%" == 0.12. Fraction semantics
    # (committed-prose-confirmed), rendered x100 like the other *Percentage
    # fields.
    "BananaCashIncreaseSupportModel": {"multiplier": "incomePercentage"},
    # Projectile-speed aura (Village Primary Training 3-0-0+, Ezili's totem).
    # multiplier 0.25 is a FRACTION (+25%), not a true multiplier: pinned by
    # the owner's gameplay confirmation (Q-0069, 2026-06-09 — a x0.25
    # slowdown reading is absurd for a buff) on the same encoding pattern the
    # four RangeSupport confirmations established. Rendered x100 like the
    # other *Percentage fields.
    "ProjectileSpeedSupportModel": {"multiplier": "projectileSpeedPercentage"},
    # ----- Farm/Village economy + aura tiers (the Q-0067 cutover lift:
    # Banana Farm + Monkey Village get full game-native tier structures, so
    # these previously-unconfirmable types now land as ordinary buffs).
    # Income auras are TRUE multipliers (>1), unlike the fraction-encoded
    # *Percentage families — each pinned by committed upgrade prose:
    #   * CentralMarketBuffModel.multiplier 1.1 == Central Market "gives
    #     Merchantmen +10% income" (Farm 0-0-4+; stacks to 10).
    #   * BananaCentralBuffModel.multiplier 1.25 == Banana Central buffing
    #     BRFs +25% (Farm 5-x-x; the owner round itself stated x1.25, Q-0067).
    #   * MonkeyCityIncomeSupportModel.incomeModifier 1.2 == Monkey City
    #     "increases ... cash generation in radius" (Village x-x-4+, +20%).
    "CentralMarketBuffModel": {"multiplier": "incomeMultiplier"},
    "BananaCentralBuffModel": {"multiplier": "incomeMultiplier"},
    "MonkeyCityIncomeSupportModel": {"incomeModifier": "incomeMultiplier"},
    # Village Primary Training aura (3-0-0+): "All Primary Monkeys in radius
    # get more range, pierce and projectile speed" — the model's ``pierce``
    # is the flat additive (+1), same self-evident field shape as
    # SubCommanderSupportModel.pierceIncrease.
    "PierceSupportModel": {"pierce": "pierceAdditive"},
    # Village Monkey Town (x-x-3+): "All Monkeys within the radius ... get
    # extra cash per Bloon pop" — multiplier 1.5 is the cash-per-pop scale
    # (+50%), a true multiplier like the income auras above.
    "CashIncreaseModel": {"multiplier": "cashPerPopMultiplier"},
    # Village Primary Mentoring (4-0-0+): "reduced ability cooldowns" — the
    # scale (1.15) is a recharge-RATE multiplier (direction pinned by the
    # prose: bigger = recharges faster), kept verbatim, never inverted into a
    # cooldown fraction we'd have to derive.
    "AbilityCooldownScaleSupportModel": {
        "abilityCooldownSpeedScale": "abilityCooldownSpeedScale",
    },
    # Village Primary Mentoring/Expertise: "get tier 1 upgrades for free" /
    # tier 2 at 5-0-0 — ``upgrade`` is the free-tier ceiling.
    "FreeUpgradeSupportModel": {"upgrade": "freeUpgradeTiers"},
    # Mermonkey Echosense aura (x-x-2+): committed "Echosense Network"
    # {rangePercentage 0.075, maxStackSize 10, isGlobal} == dump
    # {rangeMultiplier 0.075, maxStackSize 10, isGlobalRange} — identity on
    # every field (2026-06-10 cutover evidence pass).
    "SupportStackingRangeModel": {"rangeMultiplier": "rangePercentage"},
    # Carrier Flagship platform aura (5-x-x): committed "Flagship buff"
    # {rateMultiplier 0.8, isGlobal} == dump {attackSpeedIncrease 0.8,
    # isGlobalRange} — identity.
    "FlagshipAttackSpeedIncreaseModel": {"attackSpeedIncrease": "rateMultiplier"},
    # Buccaneer Favored Trades sellback aura (x-x-4; paragon carries a
    # stronger copy). A *zone* in the dump but a buff in the committed
    # schema — `_zones` skips it, this map owns it. Committed bucc 004
    # {cashbackZoneMultiplier 0.04, maxStacks 3} == dump identity (paragon
    # 0.12 / 1); ``cashbackMaxPercent`` 0.95 (sell back up to 95%) is new
    # decoded information the wiki rows never carried.
    "CashbackZoneModel": {
        "cashbackZoneMultiplier": "cashbackZoneMultiplier",
        "cashbackMaxPercent": "cashbackMaxPercent",
    },
    # Striker Jones' two carried-forward hero auras, both committed-identity
    # (2026-06-10 decode pass):
    #   * RateSupportExplosiveModel.multiplier 0.9 (L4+) / 0.81 (L18+) ==
    #     committed "Attack speed buff" rateMultiplier (global, explosive
    #     towers only — the filter is the model *type*; the committed
    #     filterInBaseTowerId annotation rides the cutover transplant).
    #     Bonus correction: the dump carries the buff on L7–17 too, where the
    #     committed wiki rows had a hole.
    #   * RateSupportBombExpertModel {rangeMultiplier 0.05, pierceMultiplier
    #     0.25} == committed "Bomb Shooter buff" (L8+) — fraction semantics
    #     (+5% range, +25% pierce). The dump's field names SAY Multiplier but
    #     the values are additive fractions (a x0.05 range aura is absurd), so
    #     they map onto the *Percentage schema family (rendered x100) — the
    #     committed wiki-era rows kept the colliding Multiplier names and the
    #     renderer read them as x0.25/x0.05 reductions once hero buffs became
    #     visible (#655 item 6d).
    "RateSupportExplosiveModel": {"multiplier": "rateMultiplier"},
    "RateSupportBombExpertModel": {
        "rangeMultiplier": "rangePercentage",
        "pierceMultiplier": "piercePercentage",
    },
}

# Effect-flag buffs: the model's *presence* is the whole effect (no number to
# decode, so nothing to mis-map). Each pinned by committed upgrade prose:
#   * VisibilitySupportModel — Village Radar Scanner 0-2-0+ "Allows all
#     Monkeys in the radius to attack Camo Bloons".
#   * DamageTypeSupportModel — Village Monkey Intelligence Bureau 0-3-0+
#     "allowing nearby Monkeys to pop all Bloon types".
_BUFF_FLAG_TYPES: dict[str, dict[str, bool]] = {
    "VisibilitySupportModel": {"grantsCamoDetection": True},
    "DamageTypeSupportModel": {"grantsAllDamageTypes": True},
}

# Buffs whose effect is a *nested* ``damageModifierModel`` (tag bonus), not a
# flat top-level field. Same shape as the projectile tag-bonus decode: the real
# additive is the misspelled ``damageAddative`` (``damageMultiplier`` is the
# near-always-1.0 decoy — see the decode-status "recurring trap" lesson), and the
# class comes from ``tag``. Mortar's Pop-and-Awe aura (0-4-0+) is the only
# instance: raw ``damageAddative`` 1.0 vs tag ``Bad`` == committed wiki
# ``damageAdditiveForBad`` 1. Only tags with a committed schema field are emitted.
_BUFF_DAMAGE_MODIFIER_TYPES: frozenset[str] = frozenset({"DamageModifierSupportModel"})
_BUFF_TAG_FIELD: dict[str, str] = {
    "Bad": "damageAdditiveForBad",
    "Ceramic": "damageAdditiveForCeramic",
    "Moab": "damageAdditiveForMoabs",
    "Moabs": "damageAdditiveForMoabs",
}


# Buff windows the dump stores as frame counts (60 fps) → seconds. Kept apart
# from the 1:1 maps above because each needs the /60 conversion. (Only the
# Vigilante lives-lost windows use this so far.)
_BUFF_FRAME_FIELDS: dict[str, dict[str, str]] = {
    "VigilanteTowerBehaviorModel": {
        "loseLifeBuffDurationFrames": "lifespan",
        "loseLifeBuffCooldownFrames": "cooldown",
    },
}

# A buff's activation trigger — the discriminator that also fixes the duration
# unit downstream: ``on_life_lost`` windows are seconds (lifespan / cooldown),
# ``start_of_round`` is a round count (duration_rounds, re-applied every round).
# Without it the committed numbers would be unit-ambiguous to a renderer.
_BUFF_TRIGGER: dict[str, str] = {
    "VigilanteTowerBehaviorModel": "on_life_lost",
    "StartOfRoundRateBuffModel": "start_of_round",
}


def _submerge_buffs(submerge: dict) -> list[dict]:
    """Sub top-path submerge auras, decoded off the ``SubmergeModel`` itself.

    The model sits on *every* submerged tier with neutral (1.0) values — only
    a non-neutral scale is an effect, so each field is neutral-filtered
    (Sub 300 emits nothing; committed 3xx agrees). Verified committed-identity
    on every tier that has the effect (2026-06-10 decode pass):
      * 4xx ``abilityCooldownSpeedScale`` 1.15 == committed "Ability cooldown
        buff" (local; recharge-rate semantics, bigger = faster — the same
        prose-pinned direction as AbilityCooldownScaleSupportModel);
      * 5xx local 1.2 + ``abilityCooldownSpeedScaleGlobal`` 1.2 with
        ``heroXpScale`` 1.5 == committed local + "(global)" pair;
      * the paragon adds ``abilityCooldownSpeedScaleParagon`` 1.1 (0.0 on
        non-paragon tiers = absent, not "frozen cooldowns") == committed
        "(Paragon)" entry, and nests ``monkeySubParagonSupportModel`` whose
        ``*Bonus*Multiplier`` fields are **additive bonuses** (+1 = the
        committed totals: sub dmg 6→x7 / pierce 2→x3, hero dmg 5→x6 /
        pierce 2→x3 — four confirmations) while ``heroRateMultiplier`` 1.3 /
        ``heroXpMultiplier`` 5 are direct == committed "Sub buff"/"Hero buff".
    Names are stable synthetic ids (the model's own ``buffLocsName`` exists
    only on the paragon copy, so it cannot key all tiers); the curated rename
    table maps them to the committed labels.
    """

    def _scale(field: str) -> float | None:
        value = submerge.get(field)
        if isinstance(value, (int, float)) and value not in (0.0, 1.0):
            return float(value)
        return None

    out: list[dict] = []
    local = _scale("abilityCooldownSpeedScale")
    if local is not None:
        out.append(
            {
                "kind": "SubmergeSupport",
                "name": "SubmergeSupport",
                "abilityCooldownMultiplier": _num(local),
                "isGlobal": False,
            },
        )
    global_scale = _scale("abilityCooldownSpeedScaleGlobal")
    if global_scale is not None:
        entry: dict = {
            "kind": "SubmergeSupport",
            "name": "SubmergeSupportGlobal",
            "abilityCooldownMultiplier": _num(global_scale),
            "isGlobal": True,
        }
        hero_xp = _scale("heroXpScale")
        if hero_xp is not None:
            entry["heroXpMultiplier"] = _num(hero_xp)
        out.append(entry)
    paragon_scale = _scale("abilityCooldownSpeedScaleParagon")
    if paragon_scale is not None:
        out.append(
            {
                "kind": "SubmergeSupport",
                "name": "SubmergeSupportParagon",
                "abilityCooldownMultiplier": _num(paragon_scale),
                "isGlobal": False,
                "filterOutNonParagon": True,
            },
        )
    support = submerge.get("monkeySubParagonSupportModel")
    if isinstance(support, dict):
        sub_dmg = support.get("subBonusDamageMultiplier")
        sub_pierce = support.get("subBonusPierceMultiplier")
        if isinstance(sub_dmg, (int, float)) and isinstance(sub_pierce, (int, float)):
            out.append(
                {
                    "kind": "MonkeySubParagonSupport",
                    "name": "MonkeySubParagonSupportSub",
                    "pierceMultiplier": _num(sub_pierce + 1),
                    "damageMultiplier": _num(sub_dmg + 1),
                    "isGlobal": bool(support.get("isGlobal", False)),
                },
            )
        hero_dmg = support.get("heroBonusDamageMultiplier")
        hero_pierce = support.get("heroBonusPierceMultiplier")
        if isinstance(hero_dmg, (int, float)) and isinstance(hero_pierce, (int, float)):
            entry = {
                "kind": "MonkeySubParagonSupport",
                "name": "MonkeySubParagonSupportHero",
                "pierceMultiplier": _num(hero_pierce + 1),
                "damageMultiplier": _num(hero_dmg + 1),
                "isGlobal": bool(support.get("isGlobal", False)),
            }
            for src, dst in (
                ("heroRateMultiplier", "rateMultiplier"),
                ("heroXpMultiplier", "heroXpMultiplier"),
            ):
                value = support.get(src)
                if isinstance(value, (int, float)) and value != 1.0:
                    entry[dst] = _num(value)
            out.append(entry)
    return out


def _buffs(model: dict) -> list[dict]:
    """Start of buff decoding: each confirmed ``*SupportModel``/``*BuffModel`` in
    the tier's top-level behaviors → a structured entry with its decoded effect
    field(s). ``name`` is the dump's **internal** identifier (``buffLocsName`` /
    ``mutatorId``), never a player-facing label — curated names ("Poplust buff")
    are not in the dump and stay wiki-owned, so the fidelity audit aligns by name
    and ignores ours. Only confirmed types emit a number (see ``_BUFF_FIELD_MAP``).
    """
    out: list[dict] = []
    for behavior in model.get("behaviors", []) or []:
        if not isinstance(behavior, dict):
            continue
        short = _short_type(behavior)
        if short == "SubmergeModel":
            out.extend(_submerge_buffs(behavior))
            continue
        field_map = _BUFF_FIELD_MAP.get(short)
        nested_tag = short in _BUFF_DAMAGE_MODIFIER_TYPES
        flags = _BUFF_FLAG_TYPES.get(short)
        if field_map is None and not nested_tag and flags is None:
            continue  # type not yet confirmed — deferred, never guess a number
        entry: dict = {
            "kind": short[: -len("Model")],
            "name": behavior.get("buffLocsName")
            or behavior.get("mutatorId")
            or short[: -len("Model")],
        }
        if flags:
            entry.update(flags)
        trigger = _BUFF_TRIGGER.get(short)
        if trigger:
            entry["trigger"] = trigger
        for raw_field, schema_field in (field_map or {}).items():
            value = behavior.get(raw_field)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                entry[schema_field] = _num(value)
        if nested_tag:
            # Pull the additive tag bonus out of the nested damageModifierModel
            # (e.g. Mortar Pop-and-Awe → +1 damage vs BAD). Read ``damageAddative``
            # (sic), never ``damageMultiplier`` (the 1.0 decoy); only emit a tag
            # that has a confirmed committed schema field.
            dm = behavior.get("damageModifierModel")
            if isinstance(dm, dict):
                schema_field = _BUFF_TAG_FIELD.get(str(dm.get("tag") or ""))
                value = dm.get("damageAddative")
                if (
                    schema_field
                    and isinstance(value, (int, float))
                    and not isinstance(value, bool)
                ):
                    entry[schema_field] = _num(value)
        # A nested-tag buff whose tag we don't yet map yields no number → drop it
        # rather than emit a bare, value-less entry the runtime can't render.
        if nested_tag and len(entry) <= 2:
            continue
        for raw_field, schema_field in _BUFF_FRAME_FIELDS.get(short, {}).items():
            value = behavior.get(raw_field)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                entry[schema_field] = _num(value / 60.0)  # frames → seconds
        if "isGlobal" in behavior:
            entry["isGlobal"] = bool(behavior["isGlobal"])
        elif "isGlobalRange" in behavior:
            # Several aura models spell the flag ``isGlobalRange`` (Trade
            # Empire, Flagship, Echosense, Central Market) — same meaning.
            entry["isGlobal"] = bool(behavior["isGlobalRange"])
        # Structural copy like isGlobal: the Bucc paragon ships TWO Flagship
        # aura instances — one buffing everything, one paragon-only extra —
        # identical in every emitted number; this flag is the only honest
        # discriminator between them.
        if behavior.get("onlyAffectParagon"):
            entry["onlyAffectParagon"] = True
        # Stack cap — a faithful structural copy of the dump's own field (no
        # transform, like ``isGlobal``). Two names encode the same concept:
        # ``maxStacks`` on most towers, ``maxStackSize`` on Sniper/Ninja/Mermonkey.
        # Preserve whichever is present, including ``0`` (0 means "applies once,
        # does not stack"; the renderer's ``_stack_cap`` surfaces only a positive
        # limit). Emitting it keeps the eventual game-native cutover reproducing
        # the "(stacks up to N)" clause instead of silently dropping it. Added
        # after the nested-tag drop check above so a stack cap alone never keeps a
        # bare, value-less buff alive.
        for stack_field in ("maxStacks", "maxStackSize"):
            value = behavior.get(stack_field)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                entry[stack_field] = _num(value)
        out.append(entry)
    return out


def _map_tier(model: dict, _subtower: bool = False) -> dict:
    """A full tower-state model file → one cleaned tier node."""
    tier: dict = {}
    tier.update(_placement(model))
    if "range" in model:
        tier["range"] = _num(model["range"])
    theme = model.get("towerSelectionMenuThemeId")
    if isinstance(theme, str) and theme:
        tier["towerSelectionMenuThemeId"] = theme
    # The footprint is a top-level model (not in behaviors[]).
    foot = model.get("footprint")
    if isinstance(foot, dict):
        if "radius" in foot:
            tier["footprintRadius"] = _num(foot["radius"])
        tier["doesntBlockTowerPlacement"] = bool(
            foot.get("doesntBlockTowerPlacement", False),
        )
    # Air units carry combat under AttackAirUnitModel (standard weapons[]
    # shape) — first verified on the Mini-Comanche subtower (Ballistic Missile
    # rate 3.0 / Explosion damage 4 == committed heli 0-0-4), then widened to
    # base towers at the cutover: Monkey Ace's ENTIRE attack set (and the
    # Goliath Doomship paragon's) is air-unit-modelled, so without this every
    # ace tier maps with zero attacks.
    attacks = _behaviors(model, "AttackModel") + _behaviors(
        model,
        "AttackAirUnitModel",
    )
    tier["attacks"] = [_clean_attack(a, i) for i, a in enumerate(attacks)]
    abilities = _behaviors(model, "AbilityModel")
    if abilities:
        tier["abilities"] = [_clean_ability(a, i) for i, a in enumerate(abilities)]
    if not _subtower:
        subtowers = _subtowers(model)
        if subtowers:
            tier["subtowers"] = subtowers
        if _all_damage_known(model, tier["attacks"], subtowers):
            tier["allDamageKnown"] = True
    zones = _zones(model)
    if zones:
        tier["zones"] = zones
    buffs = _buffs(model)
    if buffs:
        tier["buffs"] = buffs
    tier.update(_target_types(model))
    income = _income(model)
    if income:
        # Income is surfaced via the runtime's recursive special-scan
        # (_iter_dicts), which walks the whole tier — top-level keys are found.
        tier.update(income)
    return tier


# ---------------------------------------------------------------------------
# Name allowlist (catalog ids → dump folder), built + asserted at run time
# ---------------------------------------------------------------------------


def _pascal(canonical: str) -> str:
    """``"Captain Churchill"`` → ``"CaptainChurchill"`` (dump folder convention).

    An apostrophe is dropped: "Dan D'Monke" lives in ``DanDMonke``.
    """
    plain = canonical.replace("-", " ").replace("'", "")
    return "".join(part for part in plain.split(" ") if part)


def _load_catalog(name: str, id_key: str) -> dict[str, str]:
    raw = json.loads((_DATA_ROOT / name).read_text(encoding="utf-8"))
    if isinstance(raw, list):
        rows: list = raw
    else:
        # Catalogs wrap their rows under a list value (e.g. {"towers": [...]});
        # the metadata keys (data_version, …) are scalars/strings.
        rows = next((v for v in raw.values() if isinstance(v, list)), [])
    out: dict[str, str] = {}
    for row in rows:
        if isinstance(row, dict) and row.get(id_key) and row.get("canonical"):
            out[row[id_key]] = row["canonical"]
    return out


def build_allowlist(dump: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Return ``(towers, heroes)`` mapping catalog id → dump folder name.

    Asserts every catalog id resolves to exactly one existing folder; fails
    loudly otherwise (the plan's explicit anti-"blind PascalCase" guard).
    """
    towers_cat = _load_catalog("towers.json", "id")
    heroes_cat = _load_catalog("heroes.json", "id")
    towers_dir = dump / "Towers"

    def resolve(catalog: dict[str, str], label: str) -> dict[str, str]:
        resolved: dict[str, str] = {}
        for tid, canonical in catalog.items():
            folder = _pascal(canonical)
            if not (towers_dir / folder).is_dir():
                raise SystemExit(
                    f"allowlist: {label} id {tid!r} ({canonical!r}) → folder "
                    f"{folder!r} not found under {towers_dir}",
                )
            resolved[tid] = folder
        return resolved

    return resolve(towers_cat, "tower"), resolve(heroes_cat, "hero")


# ---------------------------------------------------------------------------
# Tower / hero / paragon mappers
# ---------------------------------------------------------------------------


@dataclass
class MapResult:
    payload: dict
    warnings: list[str] = field(default_factory=list)


def _dump_version(dump: Path) -> str:
    """The game version the dump was taken at — the dump's commit message
    (Mod Helper stamps it e.g. ``55.0``).
    """
    import subprocess

    try:
        msg = subprocess.check_output(
            ["git", "-C", str(dump), "log", "-1", "--format=%s"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        # Take the leading version-looking token (e.g. "55.0" from "55.0 fixes").
        token = msg.split()[0] if msg else ""
        if token and token[0].isdigit():
            return token
    except Exception:  # noqa: BLE001 - best-effort version stamp
        pass
    return ""


def _upgrades_for(tdir: Path, dump: Path) -> list[dict]:
    """Per-upgrade name/cost/xp from ``Upgrades/*.json``, our schema's path/tier.

    Each tower-state file's ``upgrades`` is a flat list of ``UpgradePathModel``
    ``{tower, upgrade}`` entries, but a single state only lists the upgrades
    *reachable from it* (the base file holds just the 3 tier-1 steps). The full
    15 are the **union** across every crosspath file. The canonical path/tier +
    cost/xp live in ``Upgrades/<name>.json`` (``path``/``tier`` 0-indexed → +1).
    """
    names: list[str] = []
    seen: set[str] = set()
    # (path, tier) derived from each state-file reference: the entry's target
    # ``tower`` code is the source state's code with one digit bumped to the
    # upgrade's tier — the fallback identity for ids with no Upgrades/ file.
    derived: dict[str, tuple[int, int]] = {}
    for fp in sorted(tdir.glob("*.json")):
        if fp.stem.endswith("-Paragon"):
            continue
        try:
            data = json.loads(fp.read_text("utf-8"))
        except Exception:  # noqa: BLE001, S112
            continue
        src_code = fp.stem.rsplit("-", 1)[-1]
        if len(src_code) != 3 or not src_code.isdigit():
            src_code = "000"  # the base <Folder>.json state
        for entry in data.get("upgrades", []) or []:
            if not isinstance(entry, dict):
                continue
            name = entry.get("upgrade")
            if not (isinstance(name, str) and name):
                continue
            if name not in seen:
                seen.add(name)
                names.append(name)
            if name not in derived:
                target = str(entry.get("tower") or "")
                tcode = target.rsplit("-", 1)[-1]
                if len(tcode) == 3 and tcode.isdigit():
                    for i, (a, b) in enumerate(zip(src_code, tcode, strict=True)):
                        if a != b:
                            derived[name] = (i + 1, int(b))
                            break
    tt = _text_table(dump)
    out: list[dict] = []
    for name in names:
        up = _read_upgrade(dump, name)
        if up is None:
            # An upgrade id containing a Windows-illegal filename character has
            # NO ``Upgrades/<id>.json`` in the dump — the exporter skips it
            # (the ':' in "Operation: Dart Storm" / "Necromancer: Unpopped
            # Army"; the historical 373/375 description gap). Identity is still
            # fully game-derivable: path/tier from the state-file reference,
            # name + description from textTable. cost/xp are NOT in the dump
            # for these two — the cutover merge preserves them from the
            # committed card, so the card never silently drops.
            if name in derived:
                dpath, dtier = derived[name]
                entry = {"path": dpath, "tier": dtier, "name": name}
                description = tt.get(f"{name} Description")
                if isinstance(description, str) and description:
                    entry["description"] = description
                out.append(entry)
            continue
        path = up.get("path")
        tier = up.get("tier")
        if not isinstance(path, int) or not isinstance(tier, int):
            continue
        display = up.get("name", name)
        # Newer towers (Skywarden, v58) use CamelCase upgrade ids
        # ("AerialAttunement") whose player-facing name lives only in
        # textTable under the LocsKey ("Aerial Attunement"). Older towers'
        # ids already are the display name, so this only fires on spaceless ids.
        locs_name = tt.get(str(up.get("LocsKey") or ""))
        if " " not in str(display) and isinstance(locs_name, str) and locs_name:
            display = locs_name
        entry = {
            "path": path + 1,
            "tier": tier + 1,
            "name": display,
            "cost": _num(up.get("cost", 0)),
            "xp": _num(up.get("xpCost", 0)),
        }
        # Game-authored description ("what this upgrade grants"), resolved through
        # the upgrade's localization key — the bot's most reliable upgrade prose.
        locs = up.get("LocsKey")
        if isinstance(locs, str) and locs:
            description = tt.get(f"{locs} Description")
            if isinstance(description, str) and description:
                entry["description"] = description
        out.append(entry)
    out.sort(key=lambda u: (u["path"], u["tier"]))
    return out


_TEXT_TABLE_CACHE: dict[str, dict[str, str]] = {}


def _text_table(dump: Path) -> dict[str, str]:
    """The dump's ``textTable.json`` (game display strings + descriptions), cached
    per dump path. Empty dict if absent — name/description lookups then no-op.
    """
    key = str(dump)
    if key not in _TEXT_TABLE_CACHE:
        fp = dump / "textTable.json"
        try:
            raw = json.loads(fp.read_text("utf-8")) if fp.exists() else {}
        except (OSError, json.JSONDecodeError):
            raw = {}
        _TEXT_TABLE_CACHE[key] = {k: v for k, v in raw.items() if isinstance(v, str)}
    return _TEXT_TABLE_CACHE[key]


def _read_upgrade(dump: Path, upgrade_id: Any) -> dict | None:
    if not isinstance(upgrade_id, str) or not upgrade_id:
        return None
    path = dump / "Upgrades" / f"{upgrade_id}.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text("utf-8"))
    except Exception:  # noqa: BLE001
        return None


def _walk_dicts(node: Any) -> Any:
    """Yield every dict in a raw model tree (depth-first)."""
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk_dicts(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk_dicts(value)


def _farm_income(model: dict) -> dict:
    """Banana Farm's economy numbers, lifted to the tier node (Farm-scoped —
    its nominal attack is suppressed at the cutover, so the banana projectile's
    ``CashModel`` would otherwise vanish with it).

    Every field is prose-pinned against the committed upgrade descriptions:
    CashModel min/max == BRF "worth $300 each" · ``salvage`` 0.5 == EZ Collect
    "auto-collect for half value" · ``bonusMultiplier`` 0.25 == Valuable
    Bananas "worth 25% more cash" · BankModel ``interest`` 0.15 == Monkey Bank
    "earns 15% interest each round" · EmissionsPerRoundFilterModel ``count`` 4 / 6 /
    8 / 16 / 5 == base / "2 extra" / "2 MORE" / "16 Banana bunches" / "5 large
    Banana crates every round" · ImfLoanModel ``amount`` 9000 == "gives you $9,000".
    """
    out: dict = {}
    for node in _walk_dicts(model):
        short = _short_type(node)
        if short == "CashModel" and "bananaValue" not in out:
            minimum = node.get("minimum")
            maximum = node.get("maximum")
            if isinstance(minimum, (int, float)):
                out["bananaValue"] = _num(minimum)
            if isinstance(maximum, (int, float)) and maximum != minimum:
                out["bananaValueMax"] = _num(maximum)
            salvage = node.get("salvage")
            if isinstance(salvage, (int, float)) and salvage:
                out["bananaSalvageValue"] = _num(salvage)
            bonus = node.get("bonusMultiplier")
            if isinstance(bonus, (int, float)) and bonus:
                out["bananaBonusMultiplier"] = _num(bonus)
        elif short == "BankModel" and "bankCapacity" not in out:
            for src, dst in (
                ("capacity", "bankCapacity"),
                ("interest", "bankInterest"),
            ):
                value = node.get(src)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    out[dst] = _num(value)
        elif short == "EmissionsPerRoundFilterModel" and "bananasPerRound" not in out:
            count = node.get("count")
            if isinstance(count, int) and not isinstance(count, bool):
                out["bananasPerRound"] = count
        elif short == "BonusLivesPerRoundModel" and "livesPerRound" not in out:
            lives = node.get("amount")
            if isinstance(lives, (int, float)) and lives:
                out["livesPerRound"] = _num(lives)
        elif short == "ImfLoanModel" and "loanAmount" not in out:
            loan = node.get("amount")
            if isinstance(loan, (int, float)) and loan:
                out["loanAmount"] = _num(loan)
            recovery = node.get("incomeRecoveryRate")
            if isinstance(recovery, (int, float)) and recovery:
                out["loanRecoveryRate"] = _num(recovery)
    return out


def map_tower(dump: Path, tower_id: str, canonical: str, version: str) -> MapResult:
    folder = _pascal(canonical)
    tdir = dump / "Towers" / folder
    base = json.loads((tdir / f"{folder}.json").read_text("utf-8"))
    warnings: list[str] = []

    tower_set = base.get("towerSet")
    category = _TOWER_SET.get(int(tower_set)) if isinstance(tower_set, int) else None
    if category is None:
        warnings.append(f"unknown towerSet {tower_set!r}")

    tiers: dict[str, dict] = {}
    for fp in sorted(tdir.glob(f"{folder}-*.json")):
        code = fp.stem.rsplit("-", 1)[-1]
        if len(code) != 3 or not code.isdigit():
            continue  # skip -Paragon and any non-tier file
        model = json.loads(fp.read_text("utf-8"))
        node = _map_tier(model)
        if tower_id == "banana_farm":
            node.update(_farm_income(model))
        node["code"] = code
        node["crosspath"] = "-".join(code)
        tiers[code] = node
    # base file is the 000 tier
    base_node = _map_tier(base)
    if tower_id == "banana_farm":
        base_node.update(_farm_income(base))
    base_node["code"] = "000"
    base_node["crosspath"] = "0-0-0"
    tiers["000"] = base_node

    if tower_id in _SUPPRESS_NOMINAL_ATTACKS:
        # Economy towers' nominal AttackModels are spawners, not attacks
        # (Q-0067 — see _SUPPRESS_NOMINAL_ATTACKS). Keep any attack that
        # actually damages: Village 5-x-x's Mega Ballista (damage 10) is real
        # and stays; the banana spawner / empty SharedAttack / Monkeyopolis
        # banana attack carry no DamageModel and go.
        for node in tiers.values():
            node["attacks"] = [
                attack
                for attack in node.get("attacks", [])
                if any(
                    isinstance(p, dict) and p.get("damage")
                    for p in attack.get("projectiles", [])
                )
            ]

    payload = {
        "tower_id": tower_id,
        "canonical": canonical,
        "game_version": version,
        "source": _SOURCE,
        "base_cost": _num(base.get("cost", 0)),
        "category": category,
        "upgrades": _upgrades_for(tdir, dump),
        "tiers": dict(sorted(tiers.items())),
    }
    if not tiers:
        warnings.append("no tiers parsed")
    return MapResult(payload=payload, warnings=warnings)


# Heroes whose ability ``displayName`` is an internal id. The names players see
# are the ones in the game's own level texts ("Rabble Rouser ability: ...").
_HERO_ABILITY_NAMES: dict[str, dict[str, str]] = {
    "dan_dmonke": {
        "Transform Ability": "Transformation",
        "Teleport": "Reposition",
        "LeapingSmash": "Volant Strike",
        "Battlecry": "Rabble Rouser",
        "Warcry": "Berserk Frenzy",
        "QuickThinking": "Quick Thinking",
    },
}


def _rename_hero_abilities(node: dict, hero_id: str) -> None:
    names = _HERO_ABILITY_NAMES.get(hero_id, {})
    for form in (node, *node.get("subtowers", [])):
        for ability in form.get("abilities", []):
            ability["name"] = names.get(ability["name"], ability["name"])


def map_hero(dump: Path, hero_id: str, canonical: str, version: str) -> MapResult:
    folder = _pascal(canonical)
    hdir = dump / "Towers" / folder
    base_fp = hdir / f"{folder}.json"
    warnings: list[str] = []
    base = json.loads(base_fp.read_text("utf-8"))

    tt = _text_table(dump)
    levels: dict[str, dict] = {}
    for level in range(1, 21):
        # Heroes: one file per level, named "<Folder> N.json" (level 1 is base).
        fp = hdir / f"{folder} {level}.json"
        model = base if level == 1 and not fp.exists() else None
        if fp.exists():
            model = json.loads(fp.read_text("utf-8"))
        if model is None:
            continue
        node = _map_tier(model)
        _rename_hero_abilities(node, hero_id)
        node["level"] = level
        # Game-authored "what this level grants" prose, keyed by the internal
        # hero name (the dump's textTable prefix == the folder name).
        description = tt.get(f"{folder} Level {level} Description")
        if isinstance(description, str) and description:
            node["description"] = description
        levels[str(level)] = node
    if not levels:
        warnings.append("no level files found")

    payload = {
        "hero_id": hero_id,
        "canonical": canonical,
        "game_version": version,
        "source": _SOURCE,
        "base_cost": _num(base.get("cost", 0)),
        "cost_chimps": _num(base.get("cost", 0)),
        "levels": levels,
    }
    return MapResult(payload=payload, warnings=warnings)


def _existing_paragons() -> dict[str, tuple[str, dict]]:
    """Index committed paragon files by ``tower_id`` → (file stem, payload).

    Paragon *cost / canonical name / XP* are not cleanly exposed in the dump
    (its ``<Name>-Paragon.json`` ``cost`` is the base monkey's placement cost,
    not the paragon's price), so we preserve that metadata from the existing
    bloonswiki-sourced file and replace only the combat ``base`` node.
    """
    out: dict[str, tuple[str, dict]] = {}
    pdir = _STATS_DIR / "paragons"
    if not pdir.is_dir():
        return out
    for fp in pdir.glob("*.json"):
        try:
            data = json.loads(fp.read_text("utf-8"))
        except Exception:  # noqa: BLE001, S112
            continue
        tid = data.get("tower_id")
        if isinstance(tid, str) and tid:
            out[tid] = (fp.stem, data)
    return out


def map_paragon(
    dump: Path,
    tower_id: str,
    tower_canonical: str,
    version: str,
    existing: dict[str, tuple[str, dict]],
) -> tuple[str, MapResult] | None:
    folder = _pascal(tower_canonical)
    fp = dump / "Towers" / folder / f"{folder}-Paragon.json"
    if not fp.exists():
        return None
    model = json.loads(fp.read_text("utf-8"))
    warnings: list[str] = []
    base_node = _map_tier(model)

    prior = existing.get(tower_id)
    if prior is None:
        # No committed file to inherit metadata from — emit what we can and warn,
        # naming the file after the tower id so it is obvious it needs curation.
        stem = tower_id
        payload = {
            "tower_id": tower_id,
            "tower_canonical": tower_canonical,
            "game_version": version,
            "source": _SOURCE,
            "base": base_node,
        }
        warnings.append("no existing paragon file — cost/name metadata missing")
    else:
        stem, prior_payload = prior
        payload = dict(prior_payload)  # preserve canonical/cost/cost_chimps/xp/etc.
        payload["game_version"] = version
        payload["source"] = _SOURCE
        payload["base"] = base_node
        payload.pop("is_prose_sourced", None)  # now module-exact, not prose
    if not base_node.get("attacks") and not base_node.get("abilities"):
        warnings.append("paragon node has no attacks or abilities")
    return stem, MapResult(payload=payload, warnings=warnings)


# ---------------------------------------------------------------------------
# Fidelity audit — mapper output vs the committed (wiki-sourced) ground truth
# ---------------------------------------------------------------------------
#
# A v55 cutover that blindly wrote the mapper's numbers over the committed files
# would *corrupt* correct data: the dump represents several mechanics
# differently from the wiki (verified — e.g. ``DamageModifierForTagModel`` is a
# uniform ``1.0`` in the dump while the wiki carries the real Lead/Ceramic
# bonus). Before any overlay we must know, field by field, where the mapper
# agrees with the trusted data (safe to refresh), where it differs rarely
# (likely a genuine v55 delta), and where it differs systematically (a mapper /
# representation gap — must NOT be overlaid). This audit produces exactly that
# verdict so the overlay (next step) only touches fields it can trust.

# A field is SUSPECT (a systematic mapper gap, never overlay it) above this
# divergence rate; at-or-below it the diffs are sparse enough to be real v55
# deltas worth reviewing (DELTA); zero diffs is CLEAN (safe to overlay).
_AUDIT_SUSPECT_RATE = 0.20


@dataclass
class _FieldStat:
    total: int = 0
    diffs: int = 0
    examples: list[tuple[str, Any, Any]] = field(default_factory=list)

    @property
    def rate(self) -> float:
        return self.diffs / self.total if self.total else 0.0

    @property
    def verdict(self) -> str:
        if self.diffs == 0:
            return "CLEAN"
        return "SUSPECT" if self.rate > _AUDIT_SUSPECT_RATE else "DELTA"


def _is_audit_scalar(value: Any) -> bool:
    """Numbers and bools — the leaves an overlay could refresh. (Names/strings
    are curated and never overlaid, so they are out of scope here.)
    """
    return isinstance(value, (int, float, bool))


def _audit_equal(committed: Any, mapped: Any) -> bool:
    """Equal *for fidelity purposes* — bools compared identity, numbers compared
    rounded to 4 decimals so the wiki's rounded values (``0.3616``) don't read as
    a diff against the dump's full precision (``0.36160713``). That float-
    precision noise is a representation difference, not a data change.
    """
    if isinstance(committed, bool) or isinstance(mapped, bool):
        return committed is mapped
    if isinstance(committed, (int, float)) and isinstance(mapped, (int, float)):
        return round(float(committed), 4) == round(float(mapped), 4)
    return committed == mapped


def _align_named(
    committed: list,
    mapped: list,
) -> list[tuple[str, dict, dict]] | None:
    """Pair two lists of dicts by their ``name`` — or ``None`` to fall back to
    positional alignment.

    Attacks, projectiles and abilities are emitted in a different order by the
    two sources (the mapper flattens sub-projectiles depth-first; the wiki
    orders them its own way), so an index diff reports every field as a phantom
    swap. When both sides are dicts with **unique** names, pairing by name is
    the true alignment. Anything else (scalars, missing/duplicate names) keeps
    positional comparison.
    """

    def names(rows: list) -> list[str] | None:
        if not rows or not all(isinstance(r, dict) and "name" in r for r in rows):
            return None
        ns = [str(r["name"]) for r in rows]
        return ns if len(set(ns)) == len(ns) else None

    cn, mn = names(committed), names(mapped)
    if cn is None or mn is None:
        return None
    mmap = {str(r["name"]): r for r in mapped}
    return [(n, c, mmap[n]) for n, c in zip(cn, committed, strict=True) if n in mmap]


def _walk_audit(
    committed: Any,
    mapped: Any,
    key: str,
    stats: dict[str, _FieldStat],
    ctx: str,
) -> None:
    """Compare matching leaves of the two trees, tallying per-field-name stats.

    Walks only keys/indices present in both: a key the mapper omits (e.g. a
    curated description, or a ``1.0`` modifier we deliberately drop) is not a
    diff — the overlay simply keeps the curated value there.
    """
    if isinstance(committed, dict) and isinstance(mapped, dict):
        for k in committed:
            if k in mapped:
                _walk_audit(committed[k], mapped[k], k, stats, f"{ctx}.{k}")
    elif isinstance(committed, list) and isinstance(mapped, list):
        pairs = _align_named(committed, mapped)
        if pairs is not None:  # dict-lists with unique names — align by name
            for name, citem, mitem in pairs:
                _walk_audit(citem, mitem, key, stats, f"{ctx}[{name}]")
        else:  # positional fallback (scalars / unnamed / duplicate names)
            for i in range(min(len(committed), len(mapped))):
                _walk_audit(committed[i], mapped[i], key, stats, f"{ctx}[{i}]")
    elif _is_audit_scalar(committed) and _is_audit_scalar(mapped):
        # bool and 1/1.0 compare equal in Python; keep them in separate buckets
        # so a numeric field and a same-named flag never pool.
        bucket = f"bool:{key}" if isinstance(committed, bool) else key
        st = stats.setdefault(bucket, _FieldStat())
        st.total += 1
        if not _audit_equal(committed, mapped):
            st.diffs += 1
            if len(st.examples) < 5:
                st.examples.append((ctx, committed, mapped))


def _audit_upgrades(
    committed: list,
    mapped: list,
    stats: dict[str, _FieldStat],
    ctx: str,
) -> None:
    """Upgrades aligned by ``(path, tier)`` — index alignment produces phantom
    diffs because the two sources order the 15 upgrades differently.
    """

    def keyed(rows: list) -> dict[tuple, dict]:
        out: dict[tuple, dict] = {}
        for row in rows:
            if isinstance(row, dict) and "path" in row and "tier" in row:
                out[(row["path"], row["tier"])] = row
        return out

    cmap, mmap = keyed(committed), keyed(mapped)
    for k in cmap:
        if k in mmap:
            _walk_audit(cmap[k], mmap[k], "upgrade", stats, f"{ctx}[{k[0]}-{k[1]}]")


def _map_for_audit(
    dump: Path,
    towers: dict[str, str],
    heroes: dict[str, str],
    version: str,
) -> dict[str, dict]:
    """``committed-relative-path -> mapped payload`` for every entity that has a
    committed file to compare against.
    """
    existing = _existing_paragons()
    out: dict[str, dict] = {}
    for tid, canonical in towers.items():
        out[f"stats/{tid}.json"] = map_tower(dump, tid, canonical, version).payload
        par = map_paragon(dump, tid, canonical, version, existing)
        if par is not None:
            stem, res = par
            out[f"stats/paragons/{stem}.json"] = res.payload
    for hid, canonical in heroes.items():
        out[f"stats/heroes/{hid}.json"] = map_hero(
            dump,
            hid,
            canonical,
            version,
        ).payload
    return out


def audit(dump: Path) -> dict[str, _FieldStat]:
    """Per-field fidelity stats across every entity with a committed file."""
    towers, heroes = build_allowlist(dump)
    version = _dump_version(dump)
    stats: dict[str, _FieldStat] = {}
    for rel, mapped in _map_for_audit(dump, towers, heroes, version).items():
        committed_fp = _DATA_ROOT / rel
        if not committed_fp.exists():
            continue
        committed = json.loads(committed_fp.read_text("utf-8"))
        for key in committed:
            if key == "upgrades" and isinstance(committed.get("upgrades"), list):
                _audit_upgrades(
                    committed["upgrades"],
                    mapped.get("upgrades", []),
                    stats,
                    rel,
                )
            elif key in mapped:
                _walk_audit(committed[key], mapped[key], key, stats, f"{rel}.{key}")
    return stats


def render_audit(stats: dict[str, _FieldStat]) -> str:
    """A human-readable trust report, SUSPECT first then DELTA then CLEAN."""
    order = {"SUSPECT": 0, "DELTA": 1, "CLEAN": 2}
    rows = sorted(
        stats.items(),
        key=lambda kv: (order[kv[1].verdict], -kv[1].diffs),
    )
    lines = [
        "BTD6 game-data mapper fidelity audit (mapped v55 vs committed wiki data)",
        f"  SUSPECT = systematic gap, never overlay (>{_AUDIT_SUSPECT_RATE:.0%} diff)",
        "  DELTA   = sparse diffs, review as genuine v55 changes",
        "  CLEAN   = mapper matches the trusted data, safe to overlay",
        "",
        f"  {'field':36}{'verdict':9}{'diffs':>7}{'total':>8}{'rate':>7}",
    ]
    for name, st in rows:
        lines.append(
            f"  {name:36}{st.verdict:9}{st.diffs:>7}{st.total:>8}{st.rate:>6.0%}",
        )
        if st.verdict != "CLEAN":
            for ctx, cv, mv in st.examples[:3]:
                where = ctx.split("/")[-1]
                lines.append(f"        {where}: {cv!r} → {mv!r}")
    safe = sorted(n for n, s in stats.items() if s.verdict in ("CLEAN", "DELTA"))
    lines += ["", f"  overlay-eligible (CLEAN+DELTA): {', '.join(safe)}"]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Safe numeric overlay — refresh trusted v55 numbers onto the curated files
# ---------------------------------------------------------------------------
#
# The committed tower/hero files are bloonswiki-sourced (v53) with curated names,
# descriptions and structure. The overlay refreshes ONLY the audit-trusted
# numeric / immunity leaves to their v55 values, in place, aligning lists by
# name (and upgrades by (path, tier)) — it never adds or removes a projectile /
# attack / upgrade, so the curated structure + names survive intact. Fields the
# audit can't trust (``count``, the camo/blocker bools tangled in flatten order)
# and all names/descriptions are left untouched.

# Tier-/level-level scalar fields that are SAFE to overlay: each occurs once per
# tier dict, so there is no alignment ambiguity. We deliberately do NOT overlay
# per-projectile / per-attack / per-ability stats — projectile and ability names
# are not reliable keys across the two sources (the wiki calls a projectile
# "Projectile" where the dump calls it "BaseProjectile"; "Ability" is reused for
# distinct abilities), so matching by name writes values onto the WRONG node
# (verified: it would put the Superstorm's 100 dmg on Druid's base dart, and
# Legend-of-the-Night's 180s cooldown on Dark Knight's other ability). Those
# stats stay curated; the audit shows them mostly CLEAN anyway.
_OVERLAY_FIELDS: frozenset[str] = frozenset({"range", "footprintRadius"})


def _overlay_node(committed: Any, mapped: Any, changes: list[str], ctx: str) -> None:
    """Refresh ``_OVERLAY_FIELDS`` scalar leaves of ``committed`` from ``mapped``.

    Recurses **dicts only** — never lists. Lists (attacks/projectiles/abilities)
    can't be aligned safely across the two sources (see ``_OVERLAY_FIELDS``), so
    they are left entirely curated rather than risk a mis-keyed write.
    """
    if not (isinstance(committed, dict) and isinstance(mapped, dict)):
        return
    for key, cval in committed.items():
        if key not in mapped:
            continue
        mval = mapped[key]
        if key in _OVERLAY_FIELDS and _is_audit_scalar(cval) and _is_audit_scalar(mval):
            if not _audit_equal(cval, mval) and type(cval) is not bool:
                committed[key] = mval
                changes.append(f"{ctx}.{key}: {cval!r} → {mval!r}")
        elif isinstance(cval, dict):
            _overlay_node(cval, mval, changes, f"{ctx}.{key}")


def _overlay_upgrades(committed: dict, mapped: dict, changes: list[str]) -> None:
    """Refresh upgrade ``cost`` / ``xp`` aligned by ``(path, tier)`` (keep names)."""
    mmap = {
        (u.get("path"), u.get("tier")): u
        for u in mapped.get("upgrades", [])
        if isinstance(u, dict)
    }
    for up in committed.get("upgrades", []) or []:
        if not isinstance(up, dict):
            continue
        m = mmap.get((up.get("path"), up.get("tier")))
        if not m:
            continue
        for field_name in ("cost", "xp"):
            if field_name in up and field_name in m and up[field_name] != m[field_name]:
                changes.append(
                    f"upgrade[{up.get('path')}-{up.get('tier')}].{field_name}: "
                    f"{up[field_name]!r} → {m[field_name]!r}",
                )
                up[field_name] = m[field_name]


# ---------------------------------------------------------------------------
# Name-preservation guard — a hard stop so no overlay/cutover write ever
# downgrades a curated name to an internal/empty dump field.
# ---------------------------------------------------------------------------
#
# PR-1.5 proved a naïve refresh regresses curated names: "Arctic Wind" → ""
# (the dump's zone `name` is empty) and "Reanimate" → "Attack Necromancer" (the
# internal model id; the wiki name "Reanimate" was editorial). Those names are
# also the join key for attaching decoded effects (step 5), so a downgrade both
# loses curated data AND breaks the join. This guard is the precondition the
# maintainer flagged before widening the overlay onto ability-bearing entities:
# every overlay run asserts no curated name moved. Callers doing the eventual
# cutover (where names legitimately come from the dump) pass the dump's internal
# id set as ``internal_names`` so a curated→internal swap is caught explicitly.

# Keys whose string value is a human-facing name we must never silently drop.
_NAME_BEARING_KEYS = frozenset({"name", "displayName"})


class NameDowngradeError(RuntimeError):
    """Raised when a write would replace a curated name with an empty/internal
    value. A hard stop — never downgrade-then-warn.
    """


def _is_curated_name(value: Any) -> bool:
    """A non-empty human name worth protecting (not ``""`` / whitespace / None)."""
    return isinstance(value, str) and bool(value.strip())


def collect_names(node: Any, path: str = "") -> dict[str, str]:
    """Map ``path -> name`` for every ``name`` / ``displayName`` string leaf.

    Paths are positional (``tiers.500.abilities[0].name``); collecting before
    and after an in-place overlay of the *same* tree keeps them aligned, so a
    moved name is detected by path.
    """
    out: dict[str, str] = {}
    if isinstance(node, dict):
        for key, value in node.items():
            child = f"{path}.{key}" if path else key
            if key in _NAME_BEARING_KEYS and isinstance(value, str):
                out[child] = value
            else:
                out.update(collect_names(value, child))
    elif isinstance(node, list):
        for i, value in enumerate(node):
            out.update(collect_names(value, f"{path}[{i}]"))
    return out


def name_downgrades(
    before: dict[str, str],
    after: dict[str, str],
    *,
    internal_names: frozenset[str] = frozenset(),
) -> list[str]:
    """Paths where a curated name was downgraded. ``[]`` means every name held.

    A downgrade is a curated (non-empty) name becoming empty, or changing to a
    different value — flagged ``(emptied)`` / ``(internal model string)`` /
    ``(changed)``. The first two are always illegal; ``(changed)`` lets the
    overlay enforce "numbers only, names frozen" while a future cutover can
    choose to allow curated→curated renames by filtering that tag out.
    """
    bad: list[str] = []
    for path, curated in before.items():
        if not _is_curated_name(curated):
            continue  # nothing curated to protect at this path
        new = after.get(path)
        if new is None:
            continue  # the name leaf itself vanished (structure change) — not ours
        if not _is_curated_name(new):
            bad.append(f"{path}: {curated!r} → {new!r} (emptied)")
        elif new != curated and new in internal_names:
            bad.append(f"{path}: {curated!r} → {new!r} (internal model string)")
        elif new != curated:
            bad.append(f"{path}: {curated!r} → {new!r} (changed)")
    return bad


def assert_names_preserved(
    before: dict[str, str],
    after: dict[str, str],
    *,
    label: str = "overlay",
    internal_names: frozenset[str] = frozenset(),
) -> None:
    """Hard stop: raise :class:`NameDowngradeError` on any name downgrade."""
    downgrades = name_downgrades(before, after, internal_names=internal_names)
    if downgrades:
        raise NameDowngradeError(
            f"{label}: refusing to downgrade {len(downgrades)} curated name(s):\n  "
            + "\n  ".join(downgrades),
        )


def overlay_payload(committed: dict, mapped: dict, version: str) -> list[str]:
    """Overlay ``mapped`` v55 numbers onto a committed tower/hero ``dict`` in
    place; return the list of changes made.

    The numeric overlay must never touch names. We snapshot every curated name
    before mutating and re-check after — :func:`assert_names_preserved` hard-
    stops if a write emptied or altered one (the PR-1.5 regression mode).
    """
    names_before = collect_names(committed)
    changes: list[str] = []
    for key in ("base_cost", "category"):
        if key in committed and key in mapped and committed[key] != mapped[key]:
            changes.append(f"{key}: {committed[key]!r} → {mapped[key]!r}")
            committed[key] = mapped[key]
    if committed.get("upgrades") and mapped.get("upgrades"):
        _overlay_upgrades(committed, mapped, changes)
    for container in ("tiers", "levels"):
        if container in committed and container in mapped:
            _overlay_node(
                committed[container],
                mapped[container],
                changes,
                container,
            )
    if changes:
        committed["game_version"] = version
        prior = str(committed.get("source", ""))
        stamp = f"BTD Mod Helper game data v{version} (numeric overlay)"
        if "Mod Helper" not in prior:
            committed["source"] = f"{prior}; {stamp}" if prior else stamp
    # Tripwire: the numeric overlay froze names; prove none moved before we hand
    # the mutated payload back to be written to disk.
    assert_names_preserved(names_before, collect_names(committed), label="overlay")
    return changes


# ---------------------------------------------------------------------------
# Towers cutover (Q-0066) — adopt the mapper's game-native output as the
# committed stats, while carrying forward the few things the dump cannot
# express. The merge below is what `--all` / `--tower` / `--hero` write.
#
# What stays curated at the cutover (and why):
#   * top-level keys the mapper doesn't emit (`paragon_cost` / `paragon_name`
#     — the dump's paragon `cost` is the base monkey's placement cost);
#   * the cost/xp of the two Upgrades/-fileless cards (the ':' ids — see
#     `_upgrades_for`);
#   * zone/buff/subtower *display names*: the dump's are internal ids
#     (`SlowBloonsZoneModel`, `BuffIconVigilante`), and internal strings must
#     never reach users (the standing name rule). `_CURATED_EFFECT_NAMES` maps
#     internal id → curated label per entity; an unmapped zone/buff loses its
#     `name` key entirely (the renderer shows the effect body, label-free)
#     rather than surfacing an internal string. Subtowers keep their mapped
#     name unless renamed — theirs come from `towerModel.name` / displayName,
#     which is display-grade ("Phoenix", "Piranha", "UAV").
#   * Heli's MOAB-Shove `multiplierForDdt` — not in the dump (verified
#     exhaustively 2026-06-08); the committed value is the maintainer-confirmed
#     ZOMG-mirror, so it transplants onto the same-tier shove zone.
#
# `_assert_cutover_names` is the cutover-shaped name guard: every curated
# zone/buff/subtower/upgrade name in the committed file must survive the merge
# (set-level, per entity — the structure is wholly rebuilt, so the positional
# `assert_names_preserved` cannot apply), unless the rename was owner-approved
# (`_CUTOVER_NAME_RETIREMENTS`, e.g. Q-0068's "Beast" → per-tier game names).
# ---------------------------------------------------------------------------

# Towers whose nominal AttackModel is suppressed at the cutover (Q-0067):
# Banana Farm's "attack" is the banana spawner (rate 0.05, pierce 9999999,
# no DamageModel), Monkey Village's is an empty "SharedAttack" with zero
# projectiles. Neither attacks in game; emitting them would give economy
# towers a bogus combat headline. Abilities (IMF Loan, Call to Arms…) and
# buffs/zones are kept — only `attacks` is emptied.
_SUPPRESS_NOMINAL_ATTACKS: frozenset[str] = frozenset(
    {"banana_farm", "monkey_village"},
)

# Internal id → curated display name, per entity. Tower files and their
# paragon file are scoped separately ("<tower_id>" vs "<tower_id>:paragon").
# Applied to every zones[]/buffs[]/subtowers[] entry (incl. nested in
# subtowers) at the cutover merge. A key may be the bare internal name or
# "Kind:InternalName" when one internal name covers two different effects
# (Mermonkey's totem stamps RangeSupport AND AbilityCooldownScaleSupport with
# the same "NaturesClarityBuff"). Sources: the pre-cutover committed wiki
# labels, verified side-by-side on the same tier; plus readable labels for
# hero minions that never had a curated name. Two internals may share one
# curated label (Ice's two slow zones are both the wiki's "Arctic Wind").
_CURATED_EFFECT_NAMES: dict[str, dict[str, str]] = {
    "dan_dmonke": {"MasquedMacaque": "The Masqued Macaque"},
    "adora": {"BallOfLightTower": "Ball of Light"},
    "alchemist": {"TransformedBaseMonkey": "Transformed Monkey"},
    "desperado": {"BuffIconVigilante": "Nomad buff"},
    "druid": {
        "PoplustBuff": "Poplust buff",
        # Spirit of the Forest thorn rings (keyed by the zone mutatorId —
        # note the game spells the middle ring "Medium").
        "SpiritOfTheForestClose": "Thorn zone (close)",
        "SpiritOfTheForestMedium": "Thorn zone (middle)",
        "SpiritOfTheForestFar": "Thorn zone (far)",
    },
    "druid:paragon": {
        # Root of All Nature carries the same three rings (10/15/30 dmg —
        # new decoded data; the wiki rows never had the paragon's thorns).
        "SpiritOfTheForestClose": "Thorn zone (close)",
        "SpiritOfTheForestMedium": "Thorn zone (middle)",
        "SpiritOfTheForestFar": "Thorn zone (far)",
    },
    "engineer_monkey": {
        "StartOfRoundRateBuff": "Start-of-round buff",
        # The 5-x-x Sentry Champion's spawned sentry — the committed label.
        "SentryParagon": "Champion Sentry",
        # Sentry Expert's four typed sentries (decoded 2026-06-10 from
        # CreateTypedTowerModel) — the committed labels.
        "SentryCrushing": "Crushing Sentry",
        "SentryBoom": "Boom Sentry",
        "SentryCold": "Cold Sentry",
        "SentryEnergy": "Energy Sentry",
    },
    "engineer_monkey:paragon": {
        "SentryParagonGreen": "Green Sentry Paragon",
        "SentryParagonRed": "Red Sentry Paragon",
        "SentryParagonBlue": "Blue Sentry Paragon",
        # The deployed child sentry the three colours share (deduped).
        "SentryParagonChild": "Modified Sentry Paragon",
    },
    "heli_pilot": {
        "MoabShoveZoneModel": "MOAB Shove",
        "ComancheDefenceHeli": "Mini-Comanche",
    },
    "ice_monkey": {
        "SlowBloonsZoneModel": "Arctic Wind",
        "SlowMoabs": "Arctic Wind",
    },
    "mermonkey": {
        "BuffMermonkeyPierce": "Pierce buff",
        "BuffMermonkeyRange": "Echosense Network",
        "PlacementAreaTypeRangeBuff": "Buff when in water",
        "TranceTotem": "Trance totem",
        # The totem's two auras share one internal id — split by kind.
        "RangeSupport:NaturesClarityBuff": "Range buff",
        "AbilityCooldownScaleSupport:NaturesClarityBuff": "Ability cooldown buff",
    },
    "monkey_buccaneer": {
        "TradeEmpireBuff": "Trade Empire buff",
        "CarrierFlagShipBuff": "Flagship buff",
        "BuccaneerPlane": "Plane",
        # x-x-4 Favored Trades sellback aura (CashbackZoneModel buffLocsName).
        "BuffIconBuccaneerxx4": "Sellback rate buff",
    },
    "monkey_buccaneer:paragon": {
        "TradeEmpireParagonBuff": "Trade Empire buff",
        "BuccaneerParagonPlane": "Plane",
        "BuffIconBuccaneerxx4": "Sellback rate buff",
        # Two instances on the paragon: everyone + the onlyAffectParagon extra.
        "CarrierFlagShipBuff": "Flagship buff",
    },
    "monkey_sub": {
        "SubCommanderBuff": "Sub Commander buff",
        "SubmergeSupport": "Ability cooldown buff",
        "SubmergeSupportGlobal": "Ability cooldown buff (global)",
    },
    "monkey_sub:paragon": {
        "SubmergeSupport": "Ability cooldown buff",
        "SubmergeSupportGlobal": "Ability cooldown buff (global)",
        "SubmergeSupportParagon": "Ability cooldown buff (Paragon)",
        "MonkeySubParagonSupportSub": "Sub buff",
        "MonkeySubParagonSupportHero": "Hero buff",
    },
    "ninja_monkey": {"ShinobiTacticsBuff": "Shinobi Tactics"},
    "ninja_monkey:paragon": {
        "ShinobiTacticsBuff": "Shinobi Tactics",
        "RadarScannerBuff": "Camo buff",
        "RangeSupport": "Range buff",
    },
    "sniper_monkey": {"EliteSniperBuff": "Attack speed buff"},
    "spike_factory": {"StartOfRoundRateBuff": "Start-of-round buff"},
    "spike_factory:paragon": {"SpikeParagonDamageZoneModel": "Carpet of Spikes"},
    "striker_jones": {
        "StrikerJonesProjectileRadiusBuff": "Projectile radius buff",
        # L5+: bloons in radius lose their Black-damage resistance.
        "AddBehaviorToBloonInZoneModel": "Black resistance modifier",
        # L4+ explosive-towers attack-speed aura (buffLocsName) and the
        # L8+ Bomb Shooter range/pierce aura (type-name fallback — its
        # buffLocsName is empty in the dump).
        "ArtilleryCommanderBuff": "Attack speed buff",
        "RateSupportBombExpert": "Bomb Shooter buff",
    },
    "super_monkey": {
        # Sun Temple / True Sun God sacrifice minions — readable labels for
        # the game's internal tower-model ids.
        "SpectreA": "Spectre",
        "SpectreC": "Spectre",
        "SpectreVA": "Spectre",
        "SpectreVC": "Spectre",
        "SunAvatarMini": "Mini Sun Avatar",
        "TrueSunAvatarMini": "Mini Sun Avatar",
    },
    "wizard_monkey": {
        "PrinceOfDarknessBuff": "Undead Bloon buff",
        # 0-5-0 Wizard Lord Phoenix spawns both: the ability's big phoenix
        # (committed "Lava Phoenix", 20s, dmg 20/50) and the permanent one
        # (committed "Phoenix": mapped PermaPhoenix, no lifespan — permanent).
        "LordPhoenix": "Lava Phoenix",
        "PermaPhoenix": "Phoenix",
    },
    "wizard_monkey:paragon": {
        # Magus' phoenix: TowerCreateParagonTowerModel lists five
        # combat-identical per-degree skins; the dedupe keeps the first.
        # If a dump reorder ever surfaces V2 first, the rename misses and
        # the name guard hard-stops — re-pin deliberately then.
        "DarkPhoenixV1": "Phoenix",
    },
}

# Fields the absent-scalar transplant must NOT copy back: each is a committed
# value the cutover deliberately corrects, not curated-only data.
_CUTOVER_TRANSPLANT_SKIP: frozenset[tuple[str, str, str, str]] = frozenset(
    {
        # The committed wiki row gave the *permanent* WLP phoenix a 20s
        # lifespan; the dump's PermaPhoenix correctly has none.
        ("wizard_monkey", "subtowers", "Phoenix", "lifespan"),
        # Striker's Bomb buff fractions moved to the *Percentage schema family
        # (the wiki-era Multiplier names rendered as x0.25/x0.05 reductions);
        # without the skip the old fields ride the transplant back in forever.
        ("striker_jones", "buffs", "Bomb Shooter buff", "rangeMultiplier"),
        ("striker_jones", "buffs", "Bomb Shooter buff", "pierceMultiplier"),
    },
)

# Committed curated names allowed to NOT survive the cutover — each entry is an
# owner decision or a deliberate label retirement, never a silent loss.
_CUTOVER_NAME_RETIREMENTS: dict[str, frozenset[str]] = {
    # Q-0068 (2026-06-09): "Beast" labels become the game's own per-tier beast
    # names (Piranha → … → Megalodon; Microraptor line; Gyrfalcon line).
    "beast_handler": frozenset({"Beast"}),
    # A literal "Buff" is not a curated label worth preserving — the effect
    # body (decoded fields) carries the information, label-free.
    "boomerang_monkey:paragon": frozenset({"Buff"}),
    "mortar_monkey": frozenset({"Buff"}),
    # The #638 hero re-export committed the dump's internal buff-icon id as a
    # name; the cutover name policy now strips internal ids instead.
    "benjamin": frozenset({"BuffIconBenjamin"}),
    # Game change between v55.1 and v58.1 (dump-verified): the Abyss Dweller line's nearby-monkey pierce buff
    # (PiercePercentageSupportModel "BuffMermonkeyPierce") was moved off the
    # tower into the new Monkey Knowledge "Coral Sharpening" (Knowledge/Magic/
    # CoralSharpening.json); the 3xx/4xx/5xx upgrade descriptions dropped the
    # pierce text in the same patch. The effect now lives in
    # monkey_knowledge.json, not on the base tower.
    "mermonkey": frozenset({"Pierce buff"}),
}

# Committed entries the mapper cannot yet reproduce from the dump — carried
# forward verbatim (matched by name, per tier). EMPTY since the 2026-06-10
# decode passes (#653 wave 1 + the #655 completion): every #649
# carry-forward (druid thorn rings, engineer typed
# sentries incl. the paragon roster, sub Energizer/paragon-support auras,
# bucc sellback + paragon Flagship, striker's two hero auras, Magus' phoenix)
# is now mapper-decoded — see the per-mechanism evidence comments at each
# decode site. The machinery stays: it is the safety valve for any future
# dump shape the walkers can't reach yet.
_CUTOVER_CARRYFORWARD: dict[str, frozenset[tuple[str, str]]] = {}

# Mapped entries dropped at the merge — only where a curated carry-forward
# supersedes them and the mapped entry would be unlabelable noise. Empty since
# the 2026-06-10 decode pass (the former SentryParagonChild drop is now the
# decoded, deduped "Modified Sentry Paragon").
_CUTOVER_ENTRY_DROPS: dict[str, frozenset[tuple[str, str]]] = {}

_EFFECT_CLASSES = ("zones", "buffs", "subtowers")


def _iter_effect_nodes(payload: dict) -> Any:
    """Yield every tier/level/base node that can carry zones/buffs/subtowers,
    including subtower nodes themselves (Obyn's totem carries its own zones).
    """
    containers = []
    for key in ("tiers", "levels"):
        value = payload.get(key)
        if isinstance(value, dict):
            containers.extend(v for v in value.values() if isinstance(v, dict))
    base = payload.get("base")
    if isinstance(base, dict):
        containers.append(base)
    for node in containers:
        yield node
        for sub in node.get("subtowers", []) or []:
            if isinstance(sub, dict):
                yield sub


def _collect_effect_names(payload: dict) -> set[str]:
    """Every zone/buff/subtower display name in a payload (curated or not)."""
    out: set[str] = set()
    for node in _iter_effect_nodes(payload):
        for cls in _EFFECT_CLASSES:
            for entry in node.get(cls, []) or []:
                if isinstance(entry, dict) and _is_curated_name(entry.get("name")):
                    out.add(str(entry["name"]))
    return out


def _apply_name_policy(payload: dict, entity_id: str) -> list[str]:
    """Rename / strip internal effect names + drop superseded entries, in place."""
    renames = _CURATED_EFFECT_NAMES.get(entity_id, {})
    drops = _CUTOVER_ENTRY_DROPS.get(entity_id, frozenset())
    report: list[str] = []
    for node in _iter_effect_nodes(payload):
        for cls in _EFFECT_CLASSES:
            entries = node.get(cls)
            if not isinstance(entries, list):
                continue
            kept: list = []
            for entry in entries:
                if not isinstance(entry, dict):
                    kept.append(entry)
                    continue
                name = entry.get("name")
                if isinstance(name, str) and (cls, name) in drops:
                    report.append(f"{cls}: {name!r} dropped (curated supersedes)")
                    continue
                kept.append(entry)
                if not isinstance(name, str):
                    continue
                curated = renames.get(f"{entry.get('kind')}:{name}") or renames.get(
                    name,
                )
                if curated is not None:
                    if curated != name:
                        entry["name"] = curated
                        report.append(f"{cls}: {name!r} → {curated!r}")
                elif cls != "subtowers":
                    # Unmapped zone/buff names are internal ids — drop the key
                    # so no internal string can reach a user; the effect body
                    # still renders. Subtowers keep their (display-grade) name.
                    del entry["name"]
                    report.append(f"{cls}: {name!r} (internal) dropped")
            if len(kept) != len(entries):
                node[cls] = kept
    return report


def _paired_nodes(payload: dict, committed: dict) -> Any:
    """Yield (merged node, committed node) pairs aligned by container key
    (tier code / hero level / "base"), then nested subtowers by name.
    """
    for key in ("tiers", "levels"):
        pc, cc = payload.get(key), committed.get(key)
        if isinstance(pc, dict) and isinstance(cc, dict):
            for code, pnode in pc.items():
                cnode = cc.get(code)
                if isinstance(pnode, dict) and isinstance(cnode, dict):
                    yield pnode, cnode
    pbase, cbase = payload.get("base"), committed.get("base")
    if isinstance(pbase, dict) and isinstance(cbase, dict):
        yield pbase, cbase


def _carryforward_entries(payload: dict, committed: dict, entity_id: str) -> list[str]:
    """Re-inject committed entries the mapper cannot reproduce (by name, per
    tier) — see ``_CUTOVER_CARRYFORWARD``.
    """
    wanted = _CUTOVER_CARRYFORWARD.get(entity_id, frozenset())
    if not wanted:
        return []
    report: list[str] = []
    for pnode, cnode in _paired_nodes(payload, committed):
        for cls in _EFFECT_CLASSES:
            # Walk the committed list in order so re-injected entries keep
            # their original relative order (close/middle/far, not set order).
            sources = [
                e
                for e in cnode.get(cls, []) or []
                if isinstance(e, dict) and (cls, e.get("name")) in wanted
            ]
            if not sources:
                continue
            existing = {
                e.get("name") for e in pnode.get(cls, []) or [] if isinstance(e, dict)
            }
            added = [e for e in sources if e.get("name") not in existing]
            if not added:
                continue
            pnode.setdefault(cls, []).extend(json.loads(json.dumps(added)))
            report += [f"{cls}: {e.get('name')!r} carried forward" for e in added]
    return report


def _transplant_absent_fields(
    payload: dict,
    committed: dict,
    entity_id: str,
) -> list[str]:
    """Copy committed *scalar* fields absent from the matching merged entry.

    Joined by (container, class, display name) after renames, so only entries
    we positively identified inherit. This is how curated-only values the dump
    cannot express survive: Heli's ``multiplierForDdt`` (the
    maintainer-confirmed ZOMG-mirror), Shinobi's ``piercePercentage`` (the
    wiki's +8% — a different mechanism than the rate model we decode), the
    phoenix's movement ``speed``. Never overwrites a mapped value; never
    copies dicts/lists (committed combat structure stays game-native);
    ``_CUTOVER_TRANSPLANT_SKIP`` excludes fields the cutover corrects.
    """
    report: list[str] = []
    for pnode, cnode in _paired_nodes(payload, committed):
        for cls in _EFFECT_CLASSES:
            cmap: dict[str, dict] = {}
            for e in cnode.get(cls, []) or []:
                if isinstance(e, dict) and _is_curated_name(e.get("name")):
                    cmap.setdefault(str(e["name"]), e)
            for entry in pnode.get(cls, []) or []:
                if not isinstance(entry, dict):
                    continue
                name = str(entry.get("name") or "")
                prior = cmap.get(name)
                if prior is None:
                    continue
                for field_name, value in prior.items():
                    if field_name in entry or isinstance(value, (dict, list)):
                        continue
                    if (entity_id, cls, name, field_name) in _CUTOVER_TRANSPLANT_SKIP:
                        continue
                    entry[field_name] = value
                    report.append(f"{cls} {name!r}: {field_name} carried")
    return report


# Beast Handler path digit → which beast the leash equips (the embedded
# towerModel keeps the base internal name at every tier).
_BEAST_PATHS = {"Piranha": 1, "Microraptor": 2, "Gyrfalcon": 3}


def _beast_subtower_names(payload: dict) -> list[str]:
    """Q-0068: beast subtowers adopt the game's per-tier names at the cutover.

    The dump's embedded leash model is named ``Piranha``/``Microraptor``/
    ``Gyrfalcon`` at *every* tier — the per-tier names (Barracuda, Orca,
    Megalodon, Pouākai…) exist only as the path's upgrade names. So: read the
    tier code's digit for the beast's path and label the subtower with that
    upgrade's (post-restore, curated) name.
    """
    report: list[str] = []
    upgrade_names = {
        (u.get("path"), u.get("tier")): str(u.get("name"))
        for u in payload.get("upgrades", []) or []
        if isinstance(u, dict) and _is_curated_name(u.get("name"))
    }
    for code, node in (payload.get("tiers") or {}).items():
        if not isinstance(node, dict):
            continue
        for sub in node.get("subtowers", []) or []:
            if not isinstance(sub, dict):
                continue
            path = _BEAST_PATHS.get(str(sub.get("name")))
            if path is None:
                continue
            tier = int(code[path - 1]) if len(code) == 3 and code.isdigit() else 0
            curated = upgrade_names.get((path, tier))
            if tier >= 1 and curated:
                if curated != sub["name"]:
                    report.append(f"subtowers: {sub['name']!r} → {curated!r} ({code})")
                    sub["name"] = curated
    return report


def _restore_upgrade_names(payload: dict, committed: dict) -> list[str]:
    """Committed upgrade names win at the cutover (joined by (path, tier)).

    The dump's per-upgrade ``name`` field is an internal id for several towers
    (Buccaneer's whole roster is "Buccaneer-Faster Shooting"…), and the
    curated names are the resolver vocabulary (towers.json upgrade_paths +
    aliases) — renaming them would desync the catalog from the stats files.
    """
    report: list[str] = []
    committed_cards = {
        (u.get("path"), u.get("tier")): u
        for u in committed.get("upgrades", []) or []
        if isinstance(u, dict) and _is_curated_name(u.get("name"))
    }
    for card in payload.get("upgrades", []) or []:
        if not isinstance(card, dict):
            continue
        prior = committed_cards.get((card.get("path"), card.get("tier")))
        if prior is None:
            continue
        if card.get("name") != prior["name"]:
            report.append(f"upgrade name {card.get('name')!r} → {prior['name']!r}")
            card["name"] = prior["name"]
    return report


def _fill_upgrade_costs(payload: dict, committed: dict) -> list[str]:
    """Fill cost/xp (from the committed card) for mapper upgrades lacking them
    — the Upgrades/-fileless ':' ids whose price is not in the dump.
    """
    report: list[str] = []
    committed_cards = {
        (u.get("path"), u.get("tier")): u
        for u in committed.get("upgrades", []) or []
        if isinstance(u, dict)
    }
    for card in payload.get("upgrades", []) or []:
        if not isinstance(card, dict) or "cost" in card:
            continue
        prior = committed_cards.get((card.get("path"), card.get("tier")))
        if prior is None:
            continue
        for key in ("cost", "xp"):
            if key in prior:
                card[key] = prior[key]
        report.append(
            f"upgrades[{card.get('path')}-{card.get('tier')}]: cost/xp preserved",
        )
    return report


def _assert_cutover_names(payload: dict, committed: dict, entity_id: str) -> None:
    """The cutover-shaped name guard (set-level; structure is wholly rebuilt).

    Every curated zone/buff/subtower name and every upgrade name in the
    committed file must still exist somewhere in the merged payload, minus the
    owner-approved retirements. Hard stop otherwise.
    """
    retired = _CUTOVER_NAME_RETIREMENTS.get(entity_id, frozenset())
    missing = sorted(
        _collect_effect_names(committed) - _collect_effect_names(payload) - retired,
    )
    committed_upgrades = {
        str(u["name"])
        for u in committed.get("upgrades", []) or []
        if isinstance(u, dict) and _is_curated_name(u.get("name"))
    }
    payload_upgrades = {
        str(u["name"])
        for u in payload.get("upgrades", []) or []
        if isinstance(u, dict) and _is_curated_name(u.get("name"))
    }
    missing += [f"upgrade {n!r}" for n in sorted(committed_upgrades - payload_upgrades)]
    if missing:
        raise NameDowngradeError(
            f"cutover {entity_id}: {len(missing)} curated name(s) would be lost:\n  "
            + "\n  ".join(missing),
        )


def cutover_payload(payload: dict, committed: dict | None, entity_id: str) -> list[str]:
    """Merge curated-only content into a freshly mapped payload, in place.

    ``committed`` is the existing committed file (None on a first-ever map —
    nothing curated to preserve). Returns the merge report.
    """
    report = _apply_name_policy(payload, entity_id)
    if committed is None:
        if entity_id == "beast_handler":
            report += _beast_subtower_names(payload)
        return report
    for key, value in committed.items():
        if key not in payload:
            payload[key] = value
            report.append(f"top-level {key!r} preserved")
    report += _fill_upgrade_costs(payload, committed)
    report += _restore_upgrade_names(payload, committed)
    if entity_id == "beast_handler":
        # After the name restore so per-tier beast labels use the curated
        # upgrade spellings ("Pouākai", not the dump's ascii fallback).
        report += _beast_subtower_names(payload)
    report += _carryforward_entries(payload, committed, entity_id)
    report += _transplant_absent_fields(payload, committed, entity_id)
    _assert_cutover_names(payload, committed, entity_id)
    return report


# ---------------------------------------------------------------------------
# textTable description overlay — wire the game-authored "what this upgrade
# grants" prose onto the curated tower files (the in-game-description half of
# the end goal). Kept separate from the numeric overlay above: descriptions are
# verbatim game `textTable` strings keyed reliably by the upgrade's `LocsKey`
# (resolved in `_upgrades_for`) and aligned by `(path, tier)`, so unlike the
# fragile projectile/ability name match they are always safe to write — and they
# SHOULD refresh on every dump re-pull (they track the game version), so they
# live inline in the fixtures, not in a curated sidecar.
# ---------------------------------------------------------------------------


def apply_upgrade_descriptions(
    committed: dict,
    mapped: dict,
    text_table: dict[str, str] | None = None,
) -> list[str]:
    """Set each committed upgrade's ``description`` from the mapped (game) prose,
    aligned by ``(path, tier)``; return the list of changes. Names are frozen —
    a description write must never disturb a curated name.

    Any upgrade the mapper didn't supply (the ~2 nodes it under-emits) falls back
    to ``text_table["<curated name> Description"]`` — a reliable join because the
    game localizes these by the same name the curated file uses. Editorial names
    not in ``text_table`` simply no-op (never a guessed description).
    """
    names_before = collect_names(committed)
    mmap = {
        (u.get("path"), u.get("tier")): u
        for u in mapped.get("upgrades", []) or []
        if isinstance(u, dict)
    }
    tt = text_table or {}
    changes: list[str] = []
    for up in committed.get("upgrades", []) or []:
        if not isinstance(up, dict):
            continue
        m = mmap.get((up.get("path"), up.get("tier")))
        new = m.get("description") if m else None
        if not isinstance(new, str) or not new.strip():
            # Fallback: the game's "<curated name> Description" string.
            name = up.get("name")
            new = tt.get(f"{name} Description") if isinstance(name, str) else None
        if not isinstance(new, str) or not new.strip():
            continue
        if up.get("description") != new:
            old = up.get("description")
            up["description"] = new
            verb = "set" if not old else "refreshed"
            changes.append(
                f"upgrade[{up.get('path')}-{up.get('tier')}].description {verb}",
            )
    assert_names_preserved(
        names_before,
        collect_names(committed),
        label="descriptions",
    )
    return changes


def apply_hero_descriptions(committed: dict, mapped: dict) -> list[str]:
    """Set each committed hero level's ``description`` from the mapped (game)
    prose, aligned by level key; return the list of changes. Names are frozen.
    """
    names_before = collect_names(committed)
    mlevels = mapped.get("levels", {}) or {}
    changes: list[str] = []
    for code, node in (committed.get("levels", {}) or {}).items():
        if not isinstance(node, dict):
            continue
        new = (mlevels.get(code) or {}).get("description")
        if not isinstance(new, str) or not new.strip():
            continue
        if node.get("description") != new:
            verb = "set" if not node.get("description") else "refreshed"
            node["description"] = new
            changes.append(f"level[{code}].description {verb}")
    assert_names_preserved(
        names_before,
        collect_names(committed),
        label="hero-descriptions",
    )
    return changes


def overlay_descriptions(dump: Path, *, dry_run: bool) -> dict[str, list[str]]:
    """Write game-authored descriptions onto curated tower files (per-upgrade)
    and hero files (per-level). Paragons (curated sidecar prose) are out of
    scope. Returns ``{relative_path: [change, …]}`` for files that changed.
    """
    towers, heroes = build_allowlist(dump)
    version = _dump_version(dump)
    report: dict[str, list[str]] = {}
    for tid, canonical in towers.items():
        fp = _STATS_DIR / f"{tid}.json"
        if not fp.exists():
            continue
        committed = json.loads(fp.read_text("utf-8"))
        mapped = map_tower(dump, tid, canonical, version).payload
        changes = apply_upgrade_descriptions(committed, mapped, _text_table(dump))
        if changes:
            report[f"stats/{tid}.json"] = changes
            if not dry_run:
                _write(fp, committed)
    for hid, canonical in heroes.items():
        fp = _STATS_DIR / "heroes" / f"{hid}.json"
        if not fp.exists():
            continue
        committed = json.loads(fp.read_text("utf-8"))
        mapped = map_hero(dump, hid, canonical, version).payload
        changes = apply_hero_descriptions(committed, mapped)
        if changes:
            report[f"stats/heroes/{hid}.json"] = changes
            if not dry_run:
                _write(fp, committed)
    return report


# ---------------------------------------------------------------------------
# Anchors + CLI
# ---------------------------------------------------------------------------


_ANCHORS = {"DartMonkey": 200.0, "SuperMonkey": 2500.0}


def validate_anchors(dump: Path) -> list[str]:
    errors: list[str] = []
    for folder, expected in _ANCHORS.items():
        fp = dump / "Towers" / folder / f"{folder}.json"
        if not fp.exists():
            errors.append(f"{folder}: base file missing")
            continue
        cost = json.loads(fp.read_text("utf-8")).get("cost")
        if cost != expected:
            errors.append(f"{folder}: cost {cost!r} != expected {expected}")
    return errors


def overlay_all(dump: Path, *, dry_run: bool) -> dict[str, list[str]]:
    """Overlay v55 numbers onto every curated tower + hero file. Returns
    ``{relative_path: [change, …]}`` for files that changed (generated heroes are
    already v55, so they no-op). Paragons are intentionally out of scope.
    """
    towers, heroes = build_allowlist(dump)
    version = _dump_version(dump)
    report: dict[str, list[str]] = {}

    def apply(fp: Path, rel: str, mapped: dict) -> None:
        if not fp.exists():
            return
        committed = json.loads(fp.read_text("utf-8"))
        changes = overlay_payload(committed, mapped, version)
        if changes:
            report[rel] = changes
            if not dry_run:
                _write(fp, committed)

    for tid, canonical in towers.items():
        apply(
            _STATS_DIR / f"{tid}.json",
            f"stats/{tid}.json",
            map_tower(dump, tid, canonical, version).payload,
        )
    for hid, canonical in heroes.items():
        apply(
            _STATS_DIR / "heroes" / f"{hid}.json",
            f"stats/heroes/{hid}.json",
            map_hero(dump, hid, canonical, version).payload,
        )
    return report


# ---------------------------------------------------------------------------
# Maps — the dump's Maps/<Difficulty>/<Name>.json (MapDetails)
# ---------------------------------------------------------------------------
#
# The dump organises every map under a difficulty folder and stores a small
# MapDetails per map: ``difficulty`` (int, == folder), ``hasWater`` (naval
# placement), ``theme``, ``isDebug``/``IsStandard`` (filter non-player maps).
# Display names come from ``textTable`` (``"MushroomGrotto" -> "Mushroom
# Grotto"``). The rich prose (``description`` / ``lines_of_sight_notes``) is
# curated, so we *preserve* any existing curated text and derive a factual
# fallback from ``hasWater`` for newly-added maps.

_MAP_DIFFICULTY_DIRS = ("Beginner", "Intermediate", "Advanced", "Expert")


def _snake(name: str) -> str:
    """``"MushroomGrotto"`` / ``"#Ouch!"`` → ``"mushroom_grotto"`` / ``"ouch"``."""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)
    return re.sub(r"[^0-9a-zA-Z]+", "_", spaced).strip("_").lower()


def _decamel(name: str) -> str:
    """Fallback display name when ``textTable`` lacks one: split CamelCase."""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name)
    return re.sub(r"[^0-9a-zA-Z]+", " ", spaced).strip() or name


def _map_los(has_water: bool) -> str:
    return (
        "Has water tiles — naval towers (Monkey Sub, Monkey Buccaneer) can be placed."
        if has_water
        else "No water tiles — land-only tower placement."
    )


def _existing_maps() -> dict[str, dict]:
    """Committed maps keyed by id — to preserve curated description / LoS / aliases."""
    fp = _DATA_ROOT / "maps.json"
    if not fp.exists():
        return {}
    try:
        raw = json.loads(fp.read_text("utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return {
        m["id"]: m for m in raw.get("maps", []) if isinstance(m, dict) and m.get("id")
    }


# Per-map removable obstacles. NOT in the game-data dump — the map files
# (``MapDetails``) carry only difficulty / water / theme; removables live in the
# compiled AssetBundle scenes, which aren't queryable. This curated table is
# bloonswiki-sourced prose: what the removable is, whether it blocks line of
# sight, what removing it opens (water / placeable terrain), and any condition.
# Costs are intentionally omitted (not in the source). Keyed by ``_snake`` id;
# ``map_maps`` injects it and a ``--maps`` regen preserves it.
_MAP_REMOVABLES: dict[str, str] = {
    "skates": "A cluster of houses (line-of-sight blockers); removing them also opens water terrain.",
    "the_cabin": "A green car (line-of-sight blocker); removing it opens more terrain, and removing it in a specific way triggers an Easter-egg animation.",
    "three_mines_around": "Six Bananite crystal rocks that pay out a profit once mined; some block line of sight, and all block placeable terrain.",
    "bazaar": "Four groups of trees (line-of-sight blockers); removing them opens more placeable terrain.",
    "chutes": "Two monkey statues (line-of-sight blockers); removing them opens more placeable terrain.",
    "cracked": "A rock that blocks line of sight; removing it opens water terrain.",
    "downstream": "Two groups of rocks (line-of-sight blockers); removing them opens terrain.",
    "encrypted": "Four groups of rock debris around the central space; each is removable and opens placeable terrain exclusive to one tower category.",
    "firing_range": "A central outpost (line-of-sight blocker); removing it opens placeable terrain.",
    "haunted": "Two leafless trees in front of the mansion entrance that block line of sight; removing them opens placeable terrain.",
    "karts_ndarts": "Two safety barriers of hay bales and tires in each loop; they do NOT block line of sight; removing them opens placeable terrain.",
    "quiet_street": "Two frozen lakes whose removal opens water terrain, plus five cars (line-of-sight blockers) whose removal opens placeable terrain.",
    "rake": "A monkey statue (line-of-sight blocker); removing it opens placeable terrain.",
    "spice_islands": "A coconut grove on one island (line-of-sight blocker); removing it opens placeable terrain.",
    "streambed": "A dinosaur skull in the center (line-of-sight blocker); removing it opens placeable terrain.",
    "another_brick": "Two brick pallets; removing them opens placeable terrain that is otherwise walled off from the track.",
    "cargo": "Two trucks (line-of-sight blockers) removable only after the end of round 39 (once the cargo ramp lowers and the queuing trucks move); removal opens placeable terrain.",
    "cornfield": "Thirteen patches of semi-ripe to ripe corn (line-of-sight blockers); removing them opens placeable terrain.",
}


def map_maps(dump: Path, version: str) -> tuple[list[dict], list[str]]:
    """Every player map across the four difficulty folders → catalog rows.

    Difficulty comes from the folder (authoritative — it even corrects stale
    curated rows, e.g. Cornfield is Advanced, not the catalog's old "Beginner").
    """
    tt = _text_table(dump)
    prior = _existing_maps()
    rows: list[dict] = []
    warnings: list[str] = []
    seen: set[str] = set()
    for difficulty in _MAP_DIFFICULTY_DIRS:
        ddir = dump / "Maps" / difficulty
        if not ddir.is_dir():
            warnings.append(f"missing Maps/{difficulty}")
            continue
        for fp in sorted(ddir.glob("*.json")):
            try:
                raw = json.loads(fp.read_text("utf-8"))
            except (OSError, json.JSONDecodeError):
                warnings.append(f"unreadable {fp.name}")
                continue
            if raw.get("isDebug"):
                continue  # non-player / debug map
            if raw.get("IsStandard") is False:
                # Browser-only / editor / dev maps are flagged non-standard
                # (Blons, Base Editor Map, Protect the Yacht) — exclude them so
                # the roster is the 86 real player maps, not 89.
                continue
            stem = fp.stem
            mid = _snake(stem)
            if mid in seen:
                warnings.append(f"duplicate map id {mid!r} ({stem})")
                continue
            seen.add(mid)
            has_water = bool(raw.get("hasWater"))
            old = prior.get(mid, {})
            row = {
                "id": mid,
                "canonical": tt.get(stem) or _decamel(stem),
                "aliases": list(old.get("aliases", [])),
                "difficulty": difficulty,
                # Curated prose wins where present; otherwise a factual derive.
                "description": old.get("description")
                or f"{difficulty} map.{' Contains water.' if has_water else ''}",
                "lines_of_sight_notes": old.get("lines_of_sight_notes")
                or _map_los(has_water),
                "has_water": has_water,
            }
            # Removable obstacles: curated (not in the dump). Only carried for the
            # maps we have wiki data on — absence means "no data", not "none".
            removables = _MAP_REMOVABLES.get(mid) or old.get("removables")
            if removables:
                row["removables"] = removables
            rows.append(row)
    rows.sort(key=lambda m: (_MAP_DIFFICULTY_DIRS.index(m["difficulty"]), m["id"]))
    return rows, warnings


def _clean_desc(text: str) -> str:
    """Game-authored description → display string: drop HTML-ish markup
    (``<sup>TM</sup>``, ``<br>``) the textTable carries for in-game rendering.
    A ``{0}`` placeholder is filled separately, per-power, from the dump's own
    effect value (see ``_POWER_EFFECTS``) — never invented.
    """
    return re.sub(r"<[^>]+>", "", text).strip()


# Headline effect factor(s) per Power, read from its dump effect model (the
# values are the game's own — never hardcoded), plus which extracted field fills
# the description's single ``{0}`` and how to render it. The filled text is what
# the game shows the player. Listed only where the headline is clean + confirmable;
# every other power stays a description-only catalog entry. Tuple shape:
# (effect_model_type, {dump_field: schema_field}, fill_field | None, fill_kind).
#   * MonkeyBoost: ``rateScale`` 0.5 = attack at half cooldown (2x speed); the
#     ``{0}`` window is the 15-second ``duration``.
#   * Thrive: ``cashScale`` 1.25 = +25% cash; the ``{0}%`` slot is that 25.
#   * Camo/Glue Trap: a trap projectile's ``pierce`` = the number of Bloons it
#     affects ("the first {0} Bloons") — verified vs the wiki (Camo 500, Glue 300).
_POWER_EFFECTS: dict[str, tuple[str, dict[str, str], str | None, str]] = {
    "MonkeyBoost": (
        "MonkeyBoostModel",
        {"rateScale": "rate_scale", "duration": "duration_seconds"},
        "duration_seconds",
        "int",
    ),
    "Thrive": ("ThriveModel", {"cashScale": "cash_scale"}, "cash_scale", "pct"),
    "CamoTrap": (
        "ProjectileModel",
        {"pierce": "affects_bloons"},
        "affects_bloons",
        "int",
    ),
    "GlueTrap": (
        "ProjectileModel",
        {"pierce": "affects_bloons"},
        "affects_bloons",
        "int",
    ),
}


def _first_model_of(node: Any, short: str) -> dict | None:
    """The first nested model whose ``$type`` short name is ``short``."""
    if isinstance(node, dict):
        if _short_type(node) == short:
            return node
        for value in node.values():
            found = _first_model_of(value, short)
            if found is not None:
                return found
    elif isinstance(node, list):
        for value in node:
            found = _first_model_of(value, short)
            if found is not None:
                return found
    return None


def _power_effect(raw: dict, pid: str) -> dict:
    """Structured headline effect factors for a Power (``{}`` if none mapped)."""
    spec = _POWER_EFFECTS.get(pid)
    if spec is None:
        return {}
    model_type, fields, _fill_field, _kind = spec
    node = _first_model_of(raw, model_type)
    if node is None:
        return {}
    effect: dict = {}
    for dump_field, schema_field in fields.items():
        value = node.get(dump_field)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            effect[schema_field] = _num(value)
    return effect


def _fill_placeholder(description: str, pid: str, effect: dict) -> str:
    """Fill a description's single ``{0}`` from the power's own effect value."""
    if "{0}" not in description:
        return description
    spec = _POWER_EFFECTS.get(pid)
    if spec is None:
        return description
    _model, _fields, fill_field, kind = spec
    if fill_field is None or fill_field not in effect:
        return description
    value = effect[fill_field]
    if kind == "pct":  # a 1.25 scale renders as "25" (the % is already in the text)
        token = str(int(round((value - 1) * 100)))
    else:
        token = str(int(value)) if float(value).is_integer() else str(value)
    return description.replace("{0}", token)


def map_powers(dump: Path, version: str) -> tuple[list[dict], list[str]]:
    """Every consumable Power → catalog rows (id, name, description, Monkey-Money
    cost, quantity, between-rounds, + a structured ``effect`` where the headline
    factor is cleanly decodable). Names/descriptions are game-authored via
    ``PowerId`` → ``textTable``; hidden/event powers (no name string) are skipped.
    """
    tt = _text_table(dump)
    rows: list[dict] = []
    warnings: list[str] = []
    seen: set[str] = set()
    for fp in sorted((dump / "Powers").glob("*.json")):
        try:
            raw = json.loads(fp.read_text("utf-8"))
        except (OSError, json.JSONDecodeError):
            warnings.append(f"unreadable {fp.name}")
            continue
        pid = str(raw.get("PowerId") or raw.get("powerId") or fp.stem)
        name = tt.get(pid)
        if not name:
            # No display string → a hidden/event/internal power (DungeonStatue,
            # SpookyCreature). Skip rather than surface an internal id.
            continue
        rid = _snake(pid)
        if rid in seen:
            warnings.append(f"duplicate power id {rid!r} ({pid})")
            continue
        seen.add(rid)
        effect = _power_effect(raw, pid)
        description = _fill_placeholder(
            _clean_desc(tt.get(f"{pid} Description", "")),
            pid,
            effect,
        )
        row = {
            "id": rid,
            "canonical": name,
            "power_id": pid,
            "description": description,
            "monkey_money_cost": _num(raw.get("Cost", raw.get("cost", 0))),
            "quantity": _num(raw.get("quantity", 1)),
            "between_rounds": bool(raw.get("canBeActivatedBetweenRounds", False)),
            "is_power_pro": bool(raw.get("IsPowerPro", False)),
        }
        if effect:
            row["effect"] = effect
        rows.append(row)
    rows.sort(key=lambda p: p["id"])
    return rows, warnings


# In-game Monkey Knowledge categories live as the dump's ``Knowledge/<Category>/``
# folder — authoritative (like Maps' difficulty folders), so we read the folder
# rather than decode the opaque integer ``category`` field.
_MK_CATEGORIES = ("Primary", "Military", "Magic", "Support", "Heroes", "Powers")

# Internal / display / id fields on a Monkey Knowledge mutator model that carry
# no gameplay magnitude — dropped from the structured effect so only the real
# numbers and targets surface. (Buff-icon loc keys, internal mutation ids, the
# mutually-exclusive pairing hint, display lifetimes, etc.)
_MK_MOD_NOISE_FIELDS: frozenset[str] = frozenset(
    {
        "name",
        "buffLocsName",
        "buffIconName",
        "buffLocsNameRate",
        "buffIconNameRate",
        "buffLocsNamePrice",
        "buffIconNamePrice",
        "mutationId",
        "slowId",
        "mutuallyExclusiveWith",
        "priority",
        "towerSelectionMenuThemeId",
        "specificScriptId",
        "id",
        "displayLifetime",
        "displayLifespan",
        "Lifespan",
        "lifespanFrames",
    },
)
# A ``charges`` value at/above this is the game's "unlimited" sentinel
# (999999 / 9999999) — a one-shot knowledge uses a small count (e.g. 1), so we
# surface only the meaningful small values and drop the sentinel.
_MK_CHARGES_SENTINEL = 100_000


def _mk_effect(raw: dict[str, Any]) -> dict[str, Any]:
    """Structured, dump-native effect for a Monkey Knowledge point.

    The magnitude lives in ``mod.mutatorMods[]`` — each entry is a *typed* mutator
    model carrying the real numbers (``StartingCashModModel`` ``addition 200``,
    ``FreeTowerModModel`` ``baseTowerID DartMonkey`` ``charges 1``,
    ``MonkeyMoneyModModel`` ``multiplier 1.1``, …). This is a **faithful
    structural passthrough** — the dump's own field names + values, snake-cased,
    with no semantic transform that could be wrong (the same discipline the buff
    decode uses). The model states the exact factor grounded by both the number
    and the game-authored description.

    Returns ``{"factors": [...]}`` with one factor per mutator that carries a
    gameplay magnitude. A knowledge whose effect is purely behavioural — a nested
    projectile / ability sub-model (Cold Front, Tiny Tornadoes, Wingmonkey, Vine
    Rupture, …) — or that has no mutator (Grand Prix Spree) yields no factor and
    stays description-only (``{}``), never a fabricated value.
    """
    mod = raw.get("mod")
    if not isinstance(mod, dict):
        return {}
    factors: list[dict[str, Any]] = []
    for mut in mod.get("mutatorMods", []) or []:
        if not isinstance(mut, dict):
            continue
        short = _short_type(mut)
        base = short[: -len("ModModel")] if short.endswith("ModModel") else short
        fields: dict[str, Any] = {}
        for key, value in mut.items():
            if key == "$type" or key in _MK_MOD_NOISE_FIELDS:
                continue
            if isinstance(value, (dict, list)):
                continue  # nested sub-model (projectile / ability) — not a scalar
            if isinstance(value, bool):
                fields[_snake(key)] = value
            elif isinstance(value, (int, float)):
                if key == "charges" and value >= _MK_CHARGES_SENTINEL:
                    continue
                if value == 0:
                    continue  # additive identity / disabled flag — a no-op, drop
                fields[_snake(key)] = _num(value)
            elif isinstance(value, str) and value:
                fields[_snake(key)] = value
        if fields:
            factors.append({"kind": _snake(base), **fields})
    return {"factors": factors} if factors else {}


def map_monkey_knowledge(dump: Path, version: str) -> tuple[list[dict], list[str]]:
    """Every Monkey Knowledge point → catalog rows (id, name, category,
    description, Monkey-Money cost, investment required, prerequisites). Name +
    description are game-authored via the internal id → ``textTable``
    (``<id>`` / ``<id>Description``).
    """
    tt = _text_table(dump)
    rows: list[dict] = []
    warnings: list[str] = []
    seen: set[str] = set()
    for category in _MK_CATEGORIES:
        cdir = dump / "Knowledge" / category
        if not cdir.is_dir():
            warnings.append(f"missing Knowledge/{category}")
            continue
        for fp in sorted(cdir.glob("*.json")):
            try:
                raw = json.loads(fp.read_text("utf-8"))
            except (OSError, json.JSONDecodeError):
                warnings.append(f"unreadable {fp.name}")
                continue
            internal = str(raw.get("name") or fp.stem)
            name = tt.get(internal)
            if not name:
                warnings.append(f"no name string for {internal}")
                continue
            kid = _snake(internal)
            if kid in seen:
                warnings.append(f"duplicate knowledge id {kid!r} ({internal})")
                continue
            seen.add(kid)
            prereqs = [
                _snake(str(p)) for p in raw.get("prerequisiteIds", []) or [] if p
            ]
            row = {
                "id": kid,
                "canonical": name,
                "category": category,
                "description": _clean_desc(tt.get(f"{internal}Description", "")),
                "monkey_money_cost": _num(raw.get("monkeyMoneyCost", 0)),
                "investment_required": _num(raw.get("investmentRequired", 0)),
                "prerequisites": prereqs,
            }
            effect = _mk_effect(raw)
            if effect:
                row["effect"] = effect
            rows.append(row)
    rows.sort(key=lambda k: (_MK_CATEGORIES.index(k["category"]), k["id"]))
    return rows, warnings


# Structured headline effect per Geraldo item, read from its named behaviour
# model (values are the game's own — never hardcoded). Listed only where the
# effect is a clean, description-confirmable number; items whose effect is a
# spawned projectile (Blade Trap, Stack of Old Nails, Tube of Amaz-o-Glue), a
# tower summon/upgrade (Creepy Idol, Genie Bottle, Shooty Turret), or has no
# numeric model (Pet Rabbit, Hot Sauce, Action Figure, Paragon Power Totem,
# Worn Hero's Cape) stay description-only — never a fabricated value. Tuple
# shape: (behaviour_model_type, {dump_field: schema_field}).
#   * Sharpening Stone: +1 pierce for 10 rounds ("sharper than ever").
#   * Jar of Pickles: +1 damage but attacks at 0.75x speed for 5 rounds ("hit
#     harder but shoot slower").
#   * Fertilizer: +20% farm cash (cashScale 1.2) for 4 rounds ("even more bananas").
#   * Rejuv Potion: restores 50 lives ("restore lost lives").
#   * See Invisibility Potion: grants camo detection for 5 rounds.
_GERALDO_EFFECTS: dict[str, tuple[str, dict[str, str]]] = {
    "sharpening_stone": (
        "SharpeningStoneBehaviorModel",
        {"pierceIncrease": "pierce_increase", "rounds": "rounds"},
    ),
    "jar_of_pickles": (
        "JarOfPicklesBehaviorModel",
        {
            "damageIncrease": "damage_increase",
            "attackSpeedScale": "attack_speed_scale",
            "rounds": "rounds",
        },
    ),
    "fertilizer": (
        "FertilizerBehaviorModel",
        {"cashScale": "cash_scale", "rounds": "rounds"},
    ),
    "rejuv_potion": ("RejuvPotionBehaviorModel", {"livesGained": "lives_gained"}),
    "see_invisibility_potion": (
        "SeeInvisibilityPotionBehaviorModel",
        {"rounds": "rounds"},
    ),
}


def _geraldo_effect(raw: dict[str, Any], gid: str) -> dict[str, Any]:
    """Structured effect factor(s) for a Geraldo item from its named behaviour
    model, or ``{}`` when the item isn't in ``_GERALDO_EFFECTS`` (projectile /
    summon / no numeric effect — description-only, never fabricated).
    """
    spec = _GERALDO_EFFECTS.get(gid)
    if spec is None:
        return {}
    model_type, field_map = spec
    for beh in raw.get("behaviorModels", []) or []:
        if str(beh.get("$type", "")).split(",")[0].split(".")[-1] == model_type:
            return {
                schema: _num(beh[dump_f])
                for dump_f, schema in field_map.items()
                if dump_f in beh
            }
    return {}


def map_geraldo_items(dump: Path, version: str) -> tuple[list[dict], list[str]]:
    """Every Geraldo shop item → catalog rows (id, name, description, in-game
    cash cost, the Geraldo level it unlocks at, starting/max quantity, and
    replenish cadence). Name + description are game-authored via the model's
    ``locsId`` → ``textTable`` (``"<locsId> name"`` / ``"<locsId> description"``).
    All 16 items resolve a name string; an item missing one is skipped + warned.
    """
    tt = _text_table(dump)
    rows: list[dict] = []
    warnings: list[str] = []
    seen: set[str] = set()
    for fp in sorted((dump / "GeraldoItems").glob("*.json")):
        try:
            raw = json.loads(fp.read_text("utf-8"))
        except (OSError, json.JSONDecodeError):
            warnings.append(f"unreadable {fp.name}")
            continue
        loc = str(raw.get("locsId") or "")
        name = tt.get(f"{loc} name")
        if not name:
            warnings.append(f"no name string for {fp.stem} (locsId {loc!r})")
            continue
        gid = _snake(str(raw.get("name") or fp.stem))
        if gid in seen:
            warnings.append(f"duplicate geraldo id {gid!r} ({fp.stem})")
            continue
        seen.add(gid)
        row = {
            "id": gid,
            "canonical": _clean_desc(name),
            "description": _clean_desc(tt.get(f"{loc} description", "")),
            "cost": _num(raw.get("cost", 0)),
            "unlock_level": _num(raw.get("levelUnlockedAt", 0)),
            "starting_quantity": _num(raw.get("startingQuantity", 0)),
            "max_quantity": _num(raw.get("maxQuantity", 0)),
            "rounds_to_replenish": _num(raw.get("roundsToReplenish", 0)),
            "amount_to_replenish": _num(raw.get("amountToReplenish", 0)),
            "between_rounds": bool(raw.get("canBeActivatedBetweenRounds", False)),
        }
        effect = _geraldo_effect(raw, gid)
        if effect:
            row["effect"] = effect
        rows.append(row)
    rows.sort(key=lambda g: (g["unlock_level"], g["id"]))
    return rows, warnings


def _clean_boss_desc(text: str) -> str:
    """A boss ``InfoPanelDescription`` → one readable line: strip HTML, drop the
    leading ``•`` bullets, and collapse newlines/whitespace so the multi-bullet
    game text reads as a single grounded paragraph.
    """
    no_html = re.sub(r"<[^>]+>", "", text)
    no_bullets = re.sub(r"\s*•\s*", " ", no_html)
    return re.sub(r"\s+", " ", no_bullets).strip()


def map_bosses(dump: Path, version: str) -> tuple[list[dict], list[str]]:
    """Every Boss Bloon → a catalog row (id, name, tagline, game-authored mechanic
    description, derived type-immunities, and per-tier health/speed for the five
    boss tiers). The boss roster is the dump's own ``Bosses/`` folder (each
    ``BossData`` names the family + its ``LocsKey``); per-tier combat stats come
    from ``Bloons/<Family>/<Family>{1..5}.json`` (``maxHealth`` / ``speed``), and
    ``immune_to`` is derived from the base tier's ``bloonProperties`` bitflag via
    the same inverter the bloon overlay uses (one source of truth for the mask).

    Elite variants live beside the standard models as
    ``Bloons/<Family>/<Family>Elite{1..5}.json`` and fill ``elite_tiers`` with
    the same ``{tier, health, speed}`` shape (BUG-0002: the AI served standard
    Lych health as "Elite" because the dataset had no elite figures at all).
    A family with no elite models simply omits the key.
    """
    from utils.btd6.damage_types import immunities_for_bloon_properties

    tt = _text_table(dump)
    rows: list[dict] = []
    warnings: list[str] = []
    seen: set[str] = set()
    for fp in sorted((dump / "Bosses").glob("*.json")):
        try:
            boss = json.loads(fp.read_text("utf-8"))
        except (OSError, json.JSONDecodeError):
            warnings.append(f"unreadable {fp.name}")
            continue
        loc = str(boss.get("LocsKey") or fp.stem)
        name = tt.get(loc)
        if not name:
            warnings.append(f"no name string for boss {loc!r}")
            continue
        bid = _snake(loc)
        if bid in seen:
            warnings.append(f"duplicate boss id {bid!r} ({loc})")
            continue
        bdir = dump / "Bloons" / loc
        tiers: list[dict] = []
        elite_tiers: list[dict] = []
        immune: list[str] = []
        for tier in range(1, 6):
            tfp = bdir / f"{loc}{tier}.json"
            if not tfp.exists():
                continue
            model = json.loads(tfp.read_text("utf-8"))
            tiers.append(
                {
                    "tier": tier,
                    "health": _num(model.get("maxHealth", 0)),
                    "speed": _num(model.get("speed", 0)),
                },
            )
            if tier == 1:
                immune = sorted(
                    immunities_for_bloon_properties(model.get("bloonProperties", 0)),
                )
        for tier in range(1, 6):
            efp = bdir / f"{loc}Elite{tier}.json"
            if not efp.exists():
                continue
            model = json.loads(efp.read_text("utf-8"))
            elite_tiers.append(
                {
                    "tier": tier,
                    "health": _num(model.get("maxHealth", 0)),
                    "speed": _num(model.get("speed", 0)),
                },
            )
        if not tiers:
            warnings.append(f"no tier models under Bloons/{loc}/ — skipped")
            continue
        if elite_tiers and len(elite_tiers) != len(tiers):
            warnings.append(
                f"elite tier count mismatch for {loc}: "
                f"{len(elite_tiers)} elite vs {len(tiers)} standard",
            )
        seen.add(bid)
        tagline = " — ".join(
            _clean_desc(tt[k]) for k in (f"{loc}TagLine", f"{loc}TagLine2") if tt.get(k)
        )
        description = _clean_boss_desc(tt.get(f"{loc}InfoPanelDescription", ""))
        row = {
            "id": bid,
            "canonical": name,
            "tagline": tagline,
            "description": description,
            "immune_to": immune,
            "tiers": tiers,
        }
        if elite_tiers:
            row["elite_tiers"] = elite_tiers
        rows.append(row)
    rows.sort(key=lambda b: b["id"])
    return rows, warnings


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


# --- Bloons children/immunity cutover (wiki → game data) ---------------------
#
# ``bloons.json`` is bloonswiki-sourced, but two of its fields are exactly
# reproducible from the dump and so can be made game-data-native:
#   * ``immune_to`` — derived from the bloon model's ``bloonProperties`` bitflag
#     via ``utils.btd6.damage_types.immunities_for_bloon_properties`` (the
#     inverse of the projectile-side ``immuneBloonProperties`` map). Verified
#     23/23 against the curated lists on v55.
#   * ``children_list`` / ``children`` — from the ``SpawnChildrenModel`` behavior.
#     Each child resolves to its **base** bloon via the child model's ``baseId``
#     and **keeps** the variant's camo/regrow/fortified modifiers (a
#     ``CeramicRegrowCamo`` child → ``ceramic`` + ``[camo, regrow]``). A bloon
#     that is *itself* a variant (DDT is inherently Camo) is read from its
#     matching model (``DdtCamo``), not the non-camo base ``Ddt`` template.
# The overlay updates only these two fields, preserves every curated field
# (rbe/health/layers/speed/category/aliases/description), and keeps the committed
# value whenever it is already semantically equal so correct data never churns.


# Bloon variant modifiers, in the curated display order ("Camo Regrow Ceramic").
_CHILD_MOD_ORDER = ("camo", "regrow", "fortified")


def _bloon_variant_meta(dump: Path) -> dict[str, tuple[str, list[str]]]:
    """``{lowercased model id: (baseId, ordered modifiers)}`` for every bloon
    model under ``Bloons/``.

    A spawned child is usually a *variant* model (``CeramicRegrow``, ``DdtCamo``)
    whose ``baseId`` names the base bloon (``Ceramic`` / ``Ddt``) and whose
    ``isCamo`` / ``isGrow`` / ``isFortified`` flags name its modifiers. Carrying
    those modifiers (rather than collapsing to the base) keeps the child faithful
    to the game data — the curated lists already distinguish e.g. Glass Bloon's
    plain / regrow / camo Zebra children.
    """
    meta: dict[str, tuple[str, list[str]]] = {}
    for fp in (dump / "Bloons").rglob("*.json"):
        try:
            raw = json.loads(fp.read_text("utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        mid = str(raw.get("id") or fp.stem)
        mods = [m for m in _CHILD_MOD_ORDER if m in _model_mods(raw)]
        meta[mid.lower()] = (str(raw.get("baseId") or mid), mods)
    return meta


def _spawn_children(raw: dict[str, Any]) -> list[str]:
    for beh in raw.get("behaviors", []) or []:
        if str(beh.get("$type", "")).split(".")[-1].startswith("SpawnChildren"):
            return [str(c) for c in beh.get("children", []) or []]
    return []


def _bloon_children_list(
    raw: dict[str, Any],
    meta: dict[str, tuple[str, list[str]]],
) -> list[dict[str, Any]]:
    """Ordered ``[{bloon_id, count, modifiers}]`` from the spawn behavior, each
    child resolved to its base bloon id + the variant's modifiers; identical
    (base, modifiers) children are aggregated in first-seen order.
    """
    counts: dict[tuple[str, tuple[str, ...]], int] = {}
    order: list[tuple[str, tuple[str, ...]]] = []
    for child in _spawn_children(raw):
        base, mods = meta.get(child.lower(), (child, []))
        key = (_snake(base), tuple(mods))
        if key not in counts:
            counts[key] = 0
            order.append(key)
        counts[key] += 1
    return [
        {"bloon_id": bid, "count": counts[(bid, mods)], "modifiers": list(mods)}
        for bid, mods in order
    ]


def _children_prose(children_list: list[dict[str, Any]], canon: dict[str, str]) -> str:
    """Render ``children_list`` to the curated prose form, e.g. ``"4 Ceramic
    Bloons"`` / ``"2 ZOMGs and 3 Camo DDTs"`` / ``"1 Zebra Bloon, 1 Regrow Zebra
    Bloon and 1 Camo Zebra Bloon"`` — count, Title-Case modifier prefix, canonical
    name pluralised with a trailing ``s`` when >1; parts Oxford-joined.
    """
    parts: list[str] = []
    for c in children_list:
        name = canon.get(c["bloon_id"], c["bloon_id"])
        prefix = "".join(f"{m.title()} " for m in c["modifiers"])
        suffix = "s" if c["count"] > 1 else ""
        parts.append(f"{c['count']} {prefix}{name}{suffix}")
    if len(parts) <= 1:
        return parts[0] if parts else ""
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def _children_multiset(
    children_list: list[dict[str, Any]],
) -> dict[tuple[str, tuple[str, ...]], int]:
    out: dict[tuple[str, tuple[str, ...]], int] = {}
    for c in children_list:
        key = (c["bloon_id"], tuple(sorted(c.get("modifiers", []))))
        out[key] = out.get(key, 0) + c["count"]
    return out


def _model_mods(raw: dict[str, Any]) -> frozenset[str]:
    flags = {
        "camo": bool(raw.get("isCamo")),
        "regrow": bool(raw.get("isGrow")),
        "fortified": bool(raw.get("isFortified")),
    }
    return frozenset(m for m in _CHILD_MOD_ORDER if flags[m])


def _bloon_model_index(dump: Path) -> dict[tuple[str, frozenset[str]], Path]:
    """``{(snake(baseId), frozenset(modifiers)): model file}`` over every bloon
    model. Lets a committed bloon select the *variant* that matches its own
    inherent modifiers — e.g. ``ddt`` (inherently Camo) maps to ``DdtCamo``, not
    the non-camo base ``Ddt`` template (whose children differ). The canonical
    base (``id == baseId``) wins a key collision.
    """
    index: dict[tuple[str, frozenset[str]], Path] = {}
    canonical: set[tuple[str, frozenset[str]]] = set()
    for fp in (dump / "Bloons").rglob("*.json"):
        try:
            raw = json.loads(fp.read_text("utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        mid = str(raw.get("id") or fp.stem)
        base_id = str(raw.get("baseId") or mid)
        key = (_snake(base_id), _model_mods(raw))
        is_canonical = mid == base_id
        if key not in index or (is_canonical and key not in canonical):
            index[key] = fp
            if is_canonical:
                canonical.add(key)
    return index


def _select_bloon_model(
    bloon: dict[str, Any],
    model_index: dict[tuple[str, frozenset[str]], Path],
) -> Path | None:
    """The dump model file for a committed bloon, matched on the bloon's own
    inherent modifiers (camo/regrow/fortified from its ``properties``); falls back
    to the unmodified base. ``None`` for a bloon with no dump model (the
    camo/fortified/regrow modifier pseudo-entries).
    """
    bid = bloon["id"]
    props = {str(p).lower() for p in bloon.get("properties", [])}
    inherent = frozenset(m for m in _CHILD_MOD_ORDER if m in props)
    for base in (bid, f"{bid}_bloon"):
        for want in (inherent, frozenset()):
            fp = model_index.get((base, want))
            if fp is not None:
                return fp
    return None


def _select_bloon_variant_model(
    bloon: dict[str, Any],
    model_index: dict[tuple[str, frozenset[str]], Path],
    extra: frozenset[str],
) -> Path | None:
    """Like :func:`_select_bloon_model` but for a *modifier variant* — the bloon's
    own inherent modifiers **plus** ``extra`` (e.g. ``{"fortified"}`` to read a
    bloon's Fortified ``maxHealth``). ``None`` when that exact variant has no dump
    model (most bloons cannot be fortified).
    """
    bid = bloon["id"]
    props = {str(p).lower() for p in bloon.get("properties", [])}
    want = frozenset(m for m in _CHILD_MOD_ORDER if m in props) | extra
    for base in (bid, f"{bid}_bloon"):
        fp = model_index.get((base, want))
        if fp is not None:
            return fp
    return None


def overlay_bloons(dump: Path, *, dry_run: bool) -> dict[str, list[str]]:
    """Source the dump-reproducible bloon fields — ``immune_to``, ``children``,
    ``health``, ``speed`` and ``health_fortified`` — for every bloon in
    ``bloons.json`` that maps to a dump model. Returns ``{bloon_id: [changes]}``
    listing only *semantic* corrections (a value differing from the curated one);
    a value already correct is left untouched so the committed ordering/prose
    never churns.

    Combat stats are direct dump scalars in the **same units** as the curated
    values (``maxHealth`` -> ``health``, ``speed`` -> ``speed``, the Fortified
    variant's ``maxHealth`` -> ``health_fortified``) — verified byte-identical at
    cutover, so this is provenance + reproducibility, not a correction. ``rbe`` /
    ``rbe_fortified`` stay **derived** from ``health`` + ``children`` (they are not
    dump scalars); ``tests/unit/services/test_btd6_rbe.py`` recomputes and pins
    them, so if a future dump pull moves a ``health`` the RBE check turns red and
    forces a reconcile rather than letting the two drift silently. The rest
    (rbe/category/aliases/description) stays wiki-curated.
    """
    from utils.btd6.damage_types import immunities_for_bloon_properties

    path = _DATA_ROOT / "bloons.json"
    payload = json.loads(path.read_text("utf-8"))
    meta = _bloon_variant_meta(dump)
    model_index = _bloon_model_index(dump)
    canon = {b["id"]: b["canonical"] for b in payload["bloons"]}
    report: dict[str, list[str]] = {}

    for bloon in payload["bloons"]:
        fp = _select_bloon_model(bloon, model_index)
        if fp is None:
            continue  # modifier pseudo-bloons (camo/fortified/regrow): no model
        bid = bloon["id"]
        raw = json.loads(fp.read_text("utf-8"))
        changes: list[str] = []

        derived_imm = list(
            immunities_for_bloon_properties(raw.get("bloonProperties", 0)),
        )
        if set(derived_imm) != set(bloon.get("immune_to", [])):
            changes.append(f"immune_to {bloon.get('immune_to')} -> {derived_imm}")
            bloon["immune_to"] = derived_imm

        derived_children = _bloon_children_list(raw, meta)
        if _children_multiset(derived_children) != _children_multiset(
            bloon.get("children_list", []),
        ):
            changes.append(
                f"children {bloon.get('children')!r} -> "
                f"{_children_prose(derived_children, canon)!r}",
            )
            bloon["children_list"] = derived_children
            bloon["children"] = _children_prose(derived_children, canon)

        # Base combat stats — direct dump scalars (same units as curated).
        for stat, dump_key in (("health", "maxHealth"), ("speed", "speed")):
            if dump_key not in raw:
                continue
            value = _num(raw[dump_key])
            if value != bloon.get(stat):
                changes.append(f"{stat} {bloon.get(stat)} -> {value}")
                bloon[stat] = value

        # Fortified health from the bloon's Fortified variant model — only for the
        # bloons that have a fortified form (Lead / Ceramic / MOAB-class already
        # carry a curated ``health_fortified``); never invent the field.
        if bloon.get("health_fortified") is not None:
            fort_fp = _select_bloon_variant_model(
                bloon,
                model_index,
                frozenset({"fortified"}),
            )
            if fort_fp is not None:
                fort = _num(json.loads(fort_fp.read_text("utf-8")).get("maxHealth", 0))
                if fort and fort != bloon.get("health_fortified"):
                    changes.append(
                        f"health_fortified {bloon.get('health_fortified')} -> {fort}",
                    )
                    bloon["health_fortified"] = fort

        if changes:
            report[bid] = changes

    payload["game_sourced_fields"] = [
        "children",
        "immune_to",
        "health",
        "speed",
        "health_fortified",
    ]
    payload["game_sourced_fields_source"] = _SOURCE
    payload.pop("children_immunity_source", None)
    # A verified run IS the version claim: re-stamp even with 0 corrections,
    # or the stamp rots one game version behind every values-didn't-change
    # re-pull (bloons sat at 55.0 after the 55.1 verification pass).
    version = _dump_version(dump)
    if version:
        payload["game_version"] = version
    if not dry_run:
        _write(path, payload)
    return report


# Mode id (modes.json) -> Mods/<stem>.json. The dump names differ from the
# canonical mode (CHIMPS' internal name is "Clicks"); Standard + the two
# modifiers (Double Cash / Fast Track) have no standalone Mods file — Standard is
# the unmutated base, and the modifiers layer onto a chosen mode.
_MODE_MODS = {
    "easy": "Easy",
    "medium": "Medium",
    "hard": "Hard",
    "primary_only": "PrimaryOnly",
    "deflation": "Deflation",
    "military_only": "MilitaryOnly",
    "apopalypse": "Apopalypse",
    "reverse": "Reverse",
    "magic_monkeys_only": "MagicOnly",
    "double_hp_moabs": "DoubleMoabHealth",
    "half_cash": "HalfCash",
    "alternate_bloons_rounds": "AlternateBloonsRounds",
    "impoppable": "Impoppable",
    "chimps": "Clicks",
    "sandbox": "Sandbox",
}
# A LockTowerSet mutator names the class a mode forbids (PrimaryOnly locks
# {military, magic, support}, leaving primary). Reuses the module's _TOWER_SET
# bitflag map so a locked class matches a tower's lowercase `category`.


def _mod_short(type_str: str) -> str:
    """``Il2Cpp...Mods.StartingCashModModel, Assembly-CSharp`` -> ``StartingCashModModel``."""
    return type_str.split(",", 1)[0].rsplit(".", 1)[-1]


def _parse_mode_rules(raw_mod: dict[str, Any]) -> dict[str, Any]:
    """Normalize a ``Mods/<mode>.json`` ``mutatorMods`` list into the structured,
    game-sourced rule values that ground the curated prose ``restrictions``.

    Only the rule-bearing mutators are kept. The standard economy curve
    (``MonkeyMoney`` / ``BonusCashPerRound`` / ``SellMultiplier`` — identical
    across difficulties, and ``SetHealthForBloon`` per-round tuning) is dropped on
    purpose so the block holds only what *varies* and *restricts*. Returns ``{}``
    for a base/empty ruleset.
    """
    rules: dict[str, Any] = {}
    locked_classes: list[str] = []
    locked_towers: list[str] = []
    for m in raw_mod.get("mutatorMods", []):
        kind = _mod_short(str(m.get("$type", "")))
        if (
            kind == "StartingCashModModel"
            and not m.get("multiplier")
            and _num(m.get("changeBase", 0)) > 0
        ):
            rules["starting_cash"] = int(m["changeBase"])
        elif kind == "StartingHealthModModel":
            rules["starting_lives"] = int(_num(m.get("addition", 0)))
        elif kind == "MaxHealthModModel" and m.get("set"):
            # The 1-life cap (Impoppable / CHIMPS) — an absolute lives override.
            rules["starting_lives"] = int(_num(m["set"]))
        elif kind == "StartingRoundModModel":
            rules["start_round"] = int(m["round"])
        elif kind == "EndRoundModModel":
            rules["end_round"] = int(m["round"])
        elif kind == "GlobalCostModModel":
            rules["cost_multiplier"] = _num(m["multiplier"])
        elif kind == "GlobalSpeedModModel" and m.get("multiplier"):
            rules["speed_multiplier"] = _num(m["multiplier"])
        elif kind == "ModifyAllCashModModel":
            rules["income_multiplier"] = _num(m["multiplier"])
        elif kind == "RoundSetModModel":
            rules["round_set"] = str(m.get("roundsetName", ""))
        elif kind == "BloonHealthModel":
            tag = str(m.get("bloonTag", "")).lower()
            rules[f"{tag}_health_multiplier"] = _num(m["healthMod"])
        elif kind == "LockTowerSetModModel":
            locked_classes.append(
                _TOWER_SET.get(int(m["towerSetToLock"]), str(m["towerSetToLock"])),
            )
        elif kind == "LockTowerModModel":
            locked_towers.append(str(m["towerToLock"]))
        elif kind == "DisableContinueModModel":
            rules["no_continues"] = True
        elif kind == "DisableSellTowerModModel":
            rules["no_selling"] = True
        elif kind == "DisableMonkeyKnowledgeModModel":
            rules["no_monkey_knowledge"] = True
        elif kind == "DeflationModel":
            rules["no_income"] = True
        elif kind == "ReverseModel":
            rules["reverse"] = True
    if locked_classes:
        rules["locked_tower_classes"] = sorted(locked_classes)
    if locked_towers:
        rules["locked_towers"] = sorted(locked_towers)
    return rules


def overlay_modes(dump: Path, *, dry_run: bool) -> dict[str, list[str]]:
    """Source structured, game-grounded rules for every mode in ``modes.json`` that
    maps to a ``Mods/<mode>.json`` file. Attaches a normalized ``rules`` block
    (cash/lives/rounds/cost/speed multipliers + the restriction set) and *verifies*
    the curated ``starting_cash`` / ``starting_lives`` against the dump's absolute
    overrides — correcting a mismatch. Returns ``{mode_id: [corrections]}`` (a mode
    with rules attached but no scalar correction maps to ``[]``).

    The curated *taxonomy* (``kind`` / ``difficulties`` / prose ``description`` +
    ``restrictions``) is **not** in the dump and stays curated; only the numeric
    rule values + structured restriction flags are game-sourced here. cash/lives
    are corrected only when the Mods file sets an *absolute* value (``changeBase``
    for cash; ``addition`` / ``MaxHealth.set`` for lives) — inherited values (a
    mode that layers on a base difficulty without restating them) are left curated.
    """
    mods_dir = dump / "Mods"
    path = _DATA_ROOT / "modes.json"
    payload = json.loads(path.read_text("utf-8"))
    report: dict[str, list[str]] = {}

    for mode in payload["modes"]:
        stem = _MODE_MODS.get(mode["id"])
        if stem is None:
            continue  # Standard (base) + modifiers: no standalone Mods file
        fp = mods_dir / f"{stem}.json"
        if not fp.is_file():
            continue
        rules = _parse_mode_rules(json.loads(fp.read_text("utf-8")))
        changes: list[str] = []

        for scalar in ("starting_cash", "starting_lives"):
            if scalar in rules and rules[scalar] != mode.get(scalar):
                changes.append(f"{scalar} {mode.get(scalar)} -> {rules[scalar]}")
                mode[scalar] = rules[scalar]

        mode["rules"] = rules
        report[mode["id"]] = changes

    payload["mode_rules_source"] = _SOURCE
    # Same re-stamp rule as overlay_bloons: verification at a version is the
    # version claim, independent of whether any value moved.
    version = _dump_version(dump)
    if version:
        payload["game_version"] = version
    if not dry_run:
        _write(path, payload)
    return report


# ---------------------------------------------------------------------------
# Rounds (AlternateRoundSet) + IncomeSets — game-native ingestion
# ---------------------------------------------------------------------------

_ABR_SET_DIR = "AlternateRoundSet"
_ABR_ROUND_COUNT = 140
# RoundModel group start/end are 1/60-second frames (verified: default r1
# end 1050.75 == the committed 17.51 s duration).
_FRAMES_PER_SEC = 60.0
# ABR is the Hard-difficulty alternate set: Mods/Hard.json carries
# StartingCashModModel.changeBase=650, StartingRoundModModel.round=3 and
# EndRoundModModel.round=80 (81+ = freeplay). Cumulative cash therefore
# baselines at round 3 with the $650 Hard start; ABR rounds 1-2 exist in the
# dump but are never played, so their cumulative_cash is null.
_ABR_START_ROUND = 3
_ABR_STARTING_CASH = 650.0
_END_OF_ROUND_BONUS_BASE = 100  # the $100 + n end-of-round bonus


def _income_bands(
    dump: Path,
    stem: str = "DefaultIncomeSet",
) -> tuple[list[tuple[int, float]], float]:
    """``IncomeSets/<stem>.json`` -> (sorted (threshold, multiplier) bands, final).

    The multiplier applies through rounds <= threshold; past the last band the
    ``finalMultiplier`` holds (semantics reproduce the cyberquincy-validated
    cash table 80/80 — see tests/unit/services/test_btd6_round_cash.py).
    """
    raw = json.loads((dump / "IncomeSets" / f"{stem}.json").read_text("utf-8"))
    bands = sorted(
        (int(t["threshold"]), float(t["multiplier"])) for t in raw.get("thresholds", [])
    )
    return bands, float(raw.get("finalMultiplier", 0.0))


def _cash_per_pop(n: int, bands: list[tuple[int, float]], final: float) -> float:
    for threshold, multiplier in bands:
        if n <= threshold:
            return multiplier
    return final


def _bloon_support() -> tuple[dict[str, dict], dict[str, int], dict[str, str]]:
    """From committed bloons.json: rbe_map, children-inclusive pop sizes, labels.

    RBE is health-weighted (rbe/rbe_fortified, children-inclusive already);
    cash is pop-weighted (1 + children, modifier-independent) — a MOAB is 1+
    its tree's pops but 616 RBE, which is why cash != RBE once blimps appear.
    """
    raw = json.loads((_DATA_ROOT / "bloons.json").read_text("utf-8"))
    rows = {str(b["id"]): b for b in raw.get("bloons", [])}
    rbe_map = {
        bid: {"rbe": b.get("rbe"), "rbe_fortified": b.get("rbe_fortified")}
        for bid, b in rows.items()
    }
    pops: dict[str, int] = {}

    def pop_size(bid: str) -> int:
        if bid in pops:
            return pops[bid]
        total = 1
        for child in rows[bid].get("children_list") or []:
            total += int(child["count"]) * pop_size(str(child["bloon_id"]))
        pops[bid] = total
        return total

    for bid in rows:
        pop_size(bid)
    names = {
        bid: str(b.get("canonical") or bid.title()).removesuffix(" Bloon")
        for bid, b in rows.items()
    }
    return rbe_map, pops, names


def _bloon_label(bid: str, modifiers: list[str], names: dict[str, str]) -> str:
    prefix = [m.capitalize() for m in ("fortified", "camo", "regrow") if m in modifiers]
    return " ".join([*prefix, names.get(bid, bid.title())])


def _intify(value: float) -> float | int:
    """Whole-dollar values as ints, matching the committed rounds.json style."""
    return int(value) if float(value).is_integer() else value


def build_abr_rounds(dump: Path) -> dict[str, Any]:
    """``Rounds/AlternateRoundSet/`` -> the ``abr_rounds.json`` payload.

    Mirrors the committed ``rounds.json`` row shape (round / summary / danger /
    common_threats / rbe / cash / cumulative_cash / roundset / groups) so the
    runtime's ``_parse_round`` consumes both identically. summary / danger /
    common_threats are mechanical derivations (composition + RBE) — ABR has no
    wiki prose to curate. Reads only ``groups[]``: the dump's ``emissions[]``
    is a redundant per-bloon expansion (sum(count) == len verified 280/280).
    """
    from utils.btd6.bloon_ids import MOAB_IDS, parse_round_bloon_key

    scripts_dir = Path(__file__).resolve().parent
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    import parse_bloonswiki as pbw

    rounds_dir = dump / "Rounds" / _ABR_SET_DIR
    bands, final_mult = _income_bands(dump)
    rbe_map, pop_table, names = _bloon_support()
    version = _dump_version(dump)

    rows: list[dict[str, Any]] = []
    cumulative = _ABR_STARTING_CASH
    for n in range(1, _ABR_ROUND_COUNT + 1):
        raw = json.loads((rounds_dir / f"{n}.json").read_text("utf-8"))
        groups: list[dict[str, Any]] = []
        rbe = 0
        pop_count = 0
        has_moab = False
        totals: dict[str, int] = {}
        for grp in raw.get("groups") or []:
            bloon_id, modifiers = parse_round_bloon_key(str(grp.get("bloon", "")))
            count = int(grp.get("count", 0))
            start_f = float(grp.get("start", 0.0))
            end_f = float(grp.get("end", 0.0))
            groups.append(
                {
                    "bloon_id": bloon_id,
                    "count": count,
                    "start": round(start_f / _FRAMES_PER_SEC, 2),
                    "duration": round((end_f - start_f) / _FRAMES_PER_SEC, 2),
                    "modifiers": modifiers,
                },
            )
            has_moab = has_moab or bloon_id in MOAB_IDS
            per = pbw._group_rbe(bloon_id, modifiers, rbe_map)
            if per is not None:
                rbe += per * count
            pop_count += count * pop_table.get(bloon_id, 0)
            label = _bloon_label(bloon_id, modifiers, names)
            totals[label] = totals.get(label, 0) + count
        cash = round(
            pop_count * _cash_per_pop(n, bands, final_mult)
            + (_END_OF_ROUND_BONUS_BASE + n),
            2,
        )
        cumulative_out: float | int | None
        if n < _ABR_START_ROUND:
            cumulative_out = None
        else:
            cumulative = round(cumulative + cash, 2)
            cumulative_out = _intify(cumulative)
        top = sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))
        summary = ", ".join(f"{count} {label}" for label, count in top[:3])
        rows.append(
            {
                "round": n,
                "summary": f"{summary}. RBE {rbe:,}." if summary else f"RBE {rbe:,}.",
                "danger": pbw._round_danger(rbe, has_moab),
                "common_threats": [label for label, _ in top[:4]],
                "rbe": rbe,
                "cash": _intify(cash),
                "cumulative_cash": cumulative_out,
                "roundset": "alternate",
                "groups": groups,
            },
        )
    return {
        "schema_version": 1,
        "data_version": "1.0",
        "game_version": version,
        "source": f"{_SOURCE} (Rounds/{_ABR_SET_DIR})",
        "cash_source": (
            "ABR per-round cash = pop_count x cash-per-pop decay + ($100 + n) "
            "end-of-round bonus — the same derivation as rounds.json, with the "
            "decay bands read from the dump's IncomeSets/DefaultIncomeSet.json "
            "(ABR applies no income mutator; Mods/AlternateBloonsRounds.json is "
            "a roundset swap only). cumulative_cash baselines at round 3 with "
            "the $650 Hard start (Mods/Hard.json: StartingCash 650, "
            "StartingRound 3, EndRound 80); ABR rounds 1-2 are never played, "
            "so their cumulative_cash is null."
        ),
        "rounds": rows,
    }


def build_income_sets(dump: Path) -> dict[str, Any]:
    """``IncomeSets/`` -> the ``income_sets.json`` payload (7 tiny curves).

    Only ``default_income_set`` governs standard play (including ABR — no mode
    mod references an income set; selection is game-code-side). The others are
    quest / Rogue / Frontier curves, committed for reference + drift-guarding.
    """
    sets: list[dict[str, Any]] = []
    for fp in sorted((dump / "IncomeSets").glob("*.json")):
        raw = json.loads(fp.read_text("utf-8"))
        sets.append(
            {
                "id": _snake(fp.stem),
                "name": fp.stem,
                "thresholds": [
                    {
                        "threshold": int(t["threshold"]),
                        "multiplier": float(t["multiplier"]),
                    }
                    for t in sorted(
                        raw.get("thresholds", []),
                        key=lambda t: int(t["threshold"]),
                    )
                ],
                "final_multiplier": float(raw.get("finalMultiplier", 0.0)),
            },
        )
    return {
        "schema_version": 1,
        "data_version": "1.0",
        "game_version": _dump_version(dump),
        "source": f"{_SOURCE} (IncomeSets/)",
        "note": (
            "default_income_set is the cash-per-pop decay for ALL standard play "
            "incl. ABR; the rest are quest/Rogue/Frontier curves (reference "
            "only). tests pin the rounds.json/abr_rounds.json cash derivation "
            "to default_income_set's bands."
        ),
        "income_sets": sets,
    }


# --- XP per round (bloonswiki-sourced formula, not in the game data dump) ------
# The game data dump stores NO per-round XP (verified: Rounds/*/N.json carry only
# bloon composition + timing; bloon models carry no xp/cash). In BTD6 the XP a
# round awards is a FIXED amount per round number — independent of the bloons
# popped — given by a piecewise-linear formula. This reproduces it from
# bloonswiki.com (the same source as rounds.json), validated against that wiki's
# own "Base XP" round-table column at every band boundary (see
# tests/unit/services/test_btd6_round_xp.py). The split among tower types (by
# share of cash invested) and Monkey-Knowledge modifiers are gameplay-dependent
# and are NOT static per-round data, so only the base amount + the global
# difficulty / freeplay multipliers are stored.
_ROUND_XP_COUNT = 140  # cover ABR's full 1-140 range (standard play is 1-100)
# Map-difficulty XP multipliers (Beginner is the ×1.0 base).
_XP_DIFFICULTY_MULTIPLIERS: dict[str, float] = {
    "beginner": 1.0,
    "intermediate": 1.1,
    "advanced": 1.2,
    "expert": 1.3,
}
# Freeplay reduces XP to 30% of the round's XP through round 100, then 10% on
# rounds 101+.
_XP_FREEPLAY_MULTIPLIERS: dict[str, float] = {
    "through_round_100": 0.3,
    "round_101_plus": 0.1,
}


def _round_base_xp(r: int) -> int:
    """Base XP a round awards, before difficulty / freeplay / MK modifiers.

    The BTD6 piecewise-linear formula (bloonswiki.com), validated against that
    wiki's own "Base XP" round-table column:
        XP(r) = 20r + 20          for r <= 20
        XP(r) = 40(r - 20) + 420   for 21 <= r <= 50
        XP(r) = 90(r - 50) + 1620  for r >= 51
    """
    if r <= 20:
        return 20 * r + 20
    if r <= 50:
        return 40 * (r - 20) + 420
    return 90 * (r - 50) + 1620


def build_round_xp(_dump: Path | None = None) -> dict[str, Any]:
    """The ``round_xp.json`` payload: base XP per round 1-140 + global modifiers.

    Pure formula — needs neither the dump nor the network (the dump has no XP
    field). ``game_version`` is read from the committed ``rounds.json`` so the XP
    table stays stamped in lock-step with the round data it complements.
    """
    rounds_meta = json.loads((_DATA_ROOT / "rounds.json").read_text("utf-8"))
    rows = [
        {"round": r, "xp": _round_base_xp(r)} for r in range(1, _ROUND_XP_COUNT + 1)
    ]
    return {
        "schema_version": 1,
        "data_version": "1.0",
        "game_version": str(rounds_meta.get("game_version", "")),
        "source": "bloonswiki.com (Tower XP / Experience / List of rounds 'Base XP')",
        "xp_source": (
            "Per-round XP is NOT in the BTD Mod Helper game data dump (round "
            "files store only bloon composition + timing; bloon models store no "
            "xp/cash). BTD6 awards a FIXED XP amount per round number, "
            "independent of bloons popped: XP(r) = 20r+20 (r<=20) / 40(r-20)+420 "
            "(21<=r<=50) / 90(r-50)+1620 (r>=51). Validated against bloonswiki's "
            "own 'Base XP' column (List_of_rounds_in_BTD6) at every band "
            "boundary. base_xp is the Beginner (x1.0), non-freeplay amount before "
            "Monkey Knowledge; multiply by difficulty_multipliers and "
            "freeplay_multipliers as needed. Tower XP is then split among tower "
            "types by share of cash invested (gameplay-dependent, not stored)."
        ),
        "difficulty_multipliers": _XP_DIFFICULTY_MULTIPLIERS,
        "freeplay_multipliers": _XP_FREEPLAY_MULTIPLIERS,
        "rounds": rows,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--dump",
        required=True,
        type=Path,
        help="path to a btd6-game-data clone",
    )
    ap.add_argument("--tower", help="map a single tower by catalog id")
    ap.add_argument("--hero", help="map a single hero by catalog id")
    ap.add_argument(
        "--all",
        action="store_true",
        help="map every tower + hero + paragon",
    )
    ap.add_argument("--validate-anchors", action="store_true")
    ap.add_argument(
        "--audit",
        action="store_true",
        help="report per-field fidelity vs the committed wiki data (no writes)",
    )
    ap.add_argument(
        "--overlay",
        action="store_true",
        help="refresh trusted v55 numbers onto curated tower/hero files",
    )
    ap.add_argument(
        "--descriptions",
        action="store_true",
        help="write game-authored textTable upgrade descriptions onto tower files",
    )
    ap.add_argument(
        "--maps",
        action="store_true",
        help="rebuild maps.json from the dump's Maps/ folders (all difficulties)",
    )
    ap.add_argument(
        "--powers",
        action="store_true",
        help="rebuild powers.json from the dump's Powers/ folder",
    )
    ap.add_argument(
        "--knowledge",
        action="store_true",
        help="rebuild monkey_knowledge.json from the dump's Knowledge/ folders",
    )
    ap.add_argument(
        "--geraldo",
        action="store_true",
        help="rebuild geraldo_items.json from the dump's GeraldoItems/ folder",
    )
    ap.add_argument(
        "--bosses",
        action="store_true",
        help="rebuild bosses.json from the dump's Bosses/ + Bloons/<boss>/ folders",
    )
    ap.add_argument(
        "--bloons",
        action="store_true",
        help="source bloon children/immunity/health/speed from the dump (overlay bloons.json)",
    )
    ap.add_argument(
        "--modes",
        action="store_true",
        help="source mode rules (cash/lives/rounds/cost + restrictions) from the dump's Mods/ folder (overlay modes.json)",
    )
    ap.add_argument(
        "--abr-rounds",
        action="store_true",
        help="rebuild abr_rounds.json from the dump's Rounds/AlternateRoundSet/ (140 rounds, derived rbe/cash)",
    )
    ap.add_argument(
        "--income-sets",
        action="store_true",
        help="rebuild income_sets.json from the dump's IncomeSets/ folder (7 cash-decay curves)",
    )
    ap.add_argument(
        "--round-xp",
        action="store_true",
        help="rebuild round_xp.json (base XP per round 1-140 from the validated bloonswiki formula; no dump needed)",
    )
    ap.add_argument("--dry-run", action="store_true", help="print, do not write")
    args = ap.parse_args(argv)

    dump: Path = args.dump
    if not (dump / "Towers").is_dir():
        raise SystemExit(f"--dump {dump} has no Towers/ — not a game-data clone")

    if args.validate_anchors:
        errs = validate_anchors(dump)
        if errs:
            print("ANCHORS FAILED:")
            for e in errs:
                print(f"  - {e}")
            return 1
        print("anchors OK (Dart 200, Super 2500)")
        return 0

    if args.audit:
        print(render_audit(audit(dump)))
        return 0

    if args.bloons:
        report = overlay_bloons(dump, dry_run=args.dry_run)
        verb = "would correct" if args.dry_run else "corrected"
        if not report:
            print(
                "bloons: children/immunity/health/speed already match game data for "
                "every mapped bloon (0 corrections) — provenance recorded.",
            )
        else:
            print(f"bloons: {verb} {len(report)} bloon(s)\n")
            for bid in sorted(report):
                print(f"  {bid}")
                for change in report[bid]:
                    print(f"      {change}")
        return 0

    if args.modes:
        report = overlay_modes(dump, dry_run=args.dry_run)
        verb = "would correct" if args.dry_run else "corrected"
        corrections = {k: v for k, v in report.items() if v}
        if not corrections:
            print(
                f"modes: structured rules sourced from Mods/ for "
                f"{len(report)} mode(s); cash/lives already match game data "
                f"(0 corrections) — provenance recorded.",
            )
        else:
            print(
                f"modes: rules sourced for {len(report)} mode(s); "
                f"{verb} {len(corrections)} value(s)\n",
            )
            for mid in sorted(corrections):
                print(f"  {mid}")
                for change in corrections[mid]:
                    print(f"      {change}")
        return 0

    if args.abr_rounds:
        payload = build_abr_rounds(dump)
        dest = _DATA_ROOT / "abr_rounds.json"
        if args.dry_run:
            print(json.dumps(payload, indent=2, ensure_ascii=False)[:1500])
        else:
            _write(dest, payload)
            print(
                f"wrote {dest.relative_to(_REPO_ROOT)} "
                f"({len(payload['rounds'])} rounds, game v{payload['game_version']})",
            )
        return 0

    if args.income_sets:
        payload = build_income_sets(dump)
        dest = _DATA_ROOT / "income_sets.json"
        if args.dry_run:
            print(json.dumps(payload, indent=2, ensure_ascii=False)[:1500])
        else:
            _write(dest, payload)
            print(
                f"wrote {dest.relative_to(_REPO_ROOT)} "
                f"({len(payload['income_sets'])} sets)",
            )
        return 0

    if args.round_xp:
        payload = build_round_xp()
        dest = _DATA_ROOT / "round_xp.json"
        if args.dry_run:
            print(json.dumps(payload, indent=2, ensure_ascii=False)[:1500])
        else:
            _write(dest, payload)
            print(
                f"wrote {dest.relative_to(_REPO_ROOT)} "
                f"({len(payload['rounds'])} rounds, game v{payload['game_version']})",
            )
        return 0

    if args.overlay:
        report = overlay_all(dump, dry_run=args.dry_run)
        verb = "would change" if args.dry_run else "changed"
        total = sum(len(v) for v in report.values())
        print(f"overlay: {verb} {len(report)} file(s), {total} leaf value(s)\n")
        for rel in sorted(report):
            print(f"  {rel}  ({len(report[rel])} change(s))")
            for change in report[rel]:
                print(f"      {change}")
        return 0

    if args.descriptions:
        report = overlay_descriptions(dump, dry_run=args.dry_run)
        verb = "would change" if args.dry_run else "changed"
        total = sum(len(v) for v in report.values())
        print(f"descriptions: {verb} {len(report)} file(s), {total} description(s)\n")
        for rel in sorted(report):
            print(f"  {rel}  ({len(report[rel])} change(s))")
        return 0

    if args.maps:
        version = _dump_version(dump)
        rows, warnings = map_maps(dump, version)
        payload = {
            "data_version": "2.0",
            "game_version": version,
            "source": _SOURCE,
            "maps": rows,
        }
        if args.dry_run:
            print(json.dumps(payload, indent=2, ensure_ascii=False)[:1500])
        else:
            _write(_DATA_ROOT / "maps.json", payload)
            print(f"wrote maps.json ({len(rows)} maps)")
        for w in warnings:
            print(f"  warning: {w}")
        return 0

    if args.powers or args.knowledge or args.geraldo or args.bosses:
        version = _dump_version(dump)
        for flag, fn, key, fname in (
            (args.powers, map_powers, "powers", "powers.json"),
            (
                args.knowledge,
                map_monkey_knowledge,
                "knowledge",
                "monkey_knowledge.json",
            ),
            (
                args.geraldo,
                map_geraldo_items,
                "geraldo_items",
                "geraldo_items.json",
            ),
            (args.bosses, map_bosses, "bosses", "bosses.json"),
        ):
            if not flag:
                continue
            rows, warnings = fn(dump, version)
            payload = {
                "data_version": "1.0",
                "game_version": version,
                "source": _SOURCE,
                key: rows,
            }
            if args.dry_run:
                print(json.dumps(payload, indent=2, ensure_ascii=False)[:1500])
            else:
                _write(_DATA_ROOT / fname, payload)
                print(f"wrote {fname} ({len(rows)} {key})")
            for w in warnings:
                print(f"  warning: {w}")
        return 0

    towers, heroes = build_allowlist(dump)
    version = _dump_version(dump)
    existing_paragons = _existing_paragons()
    print(
        f"dump version: {version or '?'}  ({len(towers)} towers, {len(heroes)} heroes)",
    )

    all_warnings: list[str] = []

    def emit(payload: dict, dest: Path) -> None:
        if args.dry_run:
            print(f"--- {dest.relative_to(_REPO_ROOT)} ---")
            print(json.dumps(payload, indent=2, ensure_ascii=False)[:1200])
        else:
            _write(dest, payload)
            print(f"wrote {dest.relative_to(_REPO_ROOT)}")

    targets_towers: list[str]
    targets_heroes: list[str]
    if args.tower:
        targets_towers, targets_heroes = [args.tower], []
    elif args.hero:
        targets_towers, targets_heroes = [], [args.hero]
    elif args.all:
        targets_towers, targets_heroes = list(towers), list(heroes)
    else:
        raise SystemExit(
            "nothing to do: pass --tower / --hero / --all / --validate-anchors",
        )

    def committed_at(dest: Path) -> dict | None:
        if not dest.exists():
            return None
        try:
            return json.loads(dest.read_text("utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    for tid in targets_towers:
        if tid not in towers:
            raise SystemExit(f"unknown tower id {tid!r} (not in towers.json)")
        res = map_tower(dump, tid, towers[tid], version)
        all_warnings += [f"{tid}: {w}" for w in res.warnings]
        dest = _STATS_DIR / f"{tid}.json"
        cutover_payload(res.payload, committed_at(dest), tid)
        emit(res.payload, dest)
        par = map_paragon(dump, tid, towers[tid], version, existing_paragons)
        if par is not None:
            stem, par_res = par
            all_warnings += [f"{tid} paragon: {w}" for w in par_res.warnings]
            pdest = _STATS_DIR / "paragons" / f"{stem}.json"
            cutover_payload(par_res.payload, committed_at(pdest), f"{tid}:paragon")
            emit(par_res.payload, pdest)

    for hid in targets_heroes:
        if hid not in heroes:
            raise SystemExit(f"unknown hero id {hid!r} (not in heroes.json)")
        res = map_hero(dump, hid, heroes[hid], version)
        all_warnings += [f"{hid}: {w}" for w in res.warnings]
        dest = _STATS_DIR / "heroes" / f"{hid}.json"
        cutover_payload(res.payload, committed_at(dest), hid)
        emit(res.payload, dest)

    if all_warnings:
        print(f"\n{len(all_warnings)} warning(s):")
        for w in all_warnings:
            print(f"  - {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
