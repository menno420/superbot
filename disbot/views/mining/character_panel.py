"""Character overview — a read-only profile of the whole mining character.

The seed of the brainstorm §7.6 "Profile & identity" card. One embed that
**aggregates, owns nothing** — position (``utils.mining.world``), equipped gear +
its :class:`~utils.equipment.EffectiveStats` (``utils.equipment``), coins (the
economy), and inventory net worth (``utils.mining.items``).  It reads from each
existing owner, so it grows for free as game-XP / skills / titles land.

The character *image* is the V-16 paper-doll (``build_character_doll`` →
``utils.character_render``) — the same figure ``!gear`` shows.  The embed keeps
gear **high-level** (equipped item names + set status, no per-slot durability):
the doll is the visual, and the detailed slot-by-slot condition view lives in
``!gear``.

Shared by the ``!character`` command and the hub's Character button —
one builder, no duplicate composition.
"""

from __future__ import annotations

import io

import discord

from services import game_xp_service, title_service
from utils import db, equipment
from utils.mining import items, titles, workshop, world
from utils.ui_constants import MINING_COLOR


def _gear_overview(equipped: dict[str, str]) -> str:
    """High-level equipped-gear summary for the Character card.

    Item names only — no per-slot durability numbers (that detail belongs to
    ``!gear``; the paper-doll above is the gear *visual*) — plus the set-bonus
    status when one is active or in progress.
    """
    worn = [equipped[slot].title() for slot in equipment.SLOTS if equipped.get(slot)]
    if not worn:
        return "No gear yet. Craft or buy some in the 🔨 Workshop."
    lines = [" · ".join(worn)]
    tier = equipment.active_set_tier(equipped)
    if tier is not None:
        lines.append(f"✨ **{tier.title()} set** — bonus active!")
    else:
        progress = equipment.set_progress(equipped)
        if progress is not None:
            lines.append(
                f"🧩 {progress[0].title()} set: "
                f"{progress[1]}/{len(equipment.SET_SLOTS)} pieces",
            )
    return "\n".join(lines)


async def build_character_embed(
    user_id: int,
    guild_id: int,
    *,
    name: str | None = None,
) -> discord.Embed:
    """Compose the read-only character overview for *user_id* in *guild_id*."""
    suid = str(user_id)
    inventory = await db.get_mining_inventory(suid, guild_id)
    equipped = await db.get_equipment(suid, guild_id)
    depth = await db.get_depth(suid, guild_id)
    max_depth = await db.get_max_depth(suid, guild_id)
    coins = await db.get_coins(user_id, guild_id)
    level, into, needed = await game_xp_service.level_info(guild_id, user_id)
    title = await title_service.equipped_title(guild_id, user_id)
    stats = equipment.compute_stats(equipped)

    bonuses = equipment.describe_stats(stats)
    lines = [
        f"{world.describe_position(depth)}, deepest {world.describe_position(max_depth)}"
        if max_depth > depth
        else world.describe_position(depth),
        f"🎮 Level **{level}** {workshop.durability_bar(into, needed)} XP",
        f"🪙 **{coins}** coins, items worth **{items.total_value(inventory)}**",
        "",
        f"🧰 {_gear_overview(equipped)}",
    ]
    if bonuses:
        lines.append(
            "📊 " + " · ".join(f"{label} +{value}" for label, value in bonuses),
        )
    if title is not None:
        lines.insert(0, f"*{titles.display(title)}*")
    return discord.Embed(
        title=f"🧍 {name}" if name else "🧍 Character",
        description="\n".join(lines),
        color=MINING_COLOR,
    )


async def build_character_card(
    user_id: int,
    guild_id: int,
    *,
    name: str | None = None,
) -> tuple[discord.Embed, discord.File | None]:
    """The overview with the picture in it, for ``!character`` and the menu."""
    embed = await build_character_embed(user_id, guild_id, name=name)
    png = await build_character_doll(user_id, guild_id)
    if png is None:
        return embed, None
    embed.set_image(url="attachment://character.png")
    return embed, discord.File(io.BytesIO(png), filename="character.png")


async def build_character_doll(user_id: int, guild_id: int) -> bytes | None:
    """Render the player's paper-doll PNG — the same character image ``!gear``
    shows — or ``None`` without Pillow.

    The Character card's *visual*: composes the equipped loadout
    (``utils.character_render``) over the player's built-Home backdrop (Slice C).
    Callers always keep the embed and treat the doll as an additive attachment.
    """
    from utils.character_render import render_character_for
    from utils.mining import structures

    equipped = await db.get_equipment(str(user_id), guild_id)
    # Slice C: the player's built Home selects the card backdrop (0 = default).
    built = await db.get_structures(user_id, guild_id)
    return render_character_for(equipped, home_level=built.get(structures.HOME, 0))


__all__ = ["build_character_card", "build_character_doll", "build_character_embed"]
