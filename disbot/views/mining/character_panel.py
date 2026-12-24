"""The character card: who you are, your stats, and what you wear, in one picture.

``!character`` and ``!gear`` show the same picture; this one goes with your level,
place and coins, ``!gear`` with what you wear. It only reads, each part from its
owner. Without Pillow the words say the same.
"""

from __future__ import annotations

import io

import discord

from services import (
    character_service,
    game_xp_service,
    skill_service,
    title_service,
)
from utils import db, equipment
from utils.character_card import CardText, StatRow, render_card
from utils.character_render import build_character_spec, home_backdrop
from utils.mining import items, structures, titles, workshop, world
from utils.ui_constants import MINING_COLOR


def points_text(points: int) -> str:
    return f"{points} skill {'point' if points == 1 else 'points'} to spend"


async def build_character_embed(
    user_id: int,
    guild_id: int,
    *,
    name: str | None = None,
) -> discord.Embed:
    """Who *user_id* is in *guild_id*, in words."""
    suid = str(user_id)
    inventory = await db.get_mining_inventory(suid, guild_id)
    depth = await db.get_depth(suid, guild_id)
    max_depth = await db.get_max_depth(suid, guild_id)
    coins = await db.get_coins(user_id, guild_id)
    level, into, needed = await game_xp_service.level_info(guild_id, user_id)
    title = await title_service.equipped_title(guild_id, user_id)
    points = await skill_service.available_points(guild_id, user_id)
    sheet = await character_service.sheet(guild_id, user_id)

    who = f"{sheet.character.emoji} **{sheet.character.label}**"
    if title is not None:
        who += f" · *{titles.display(title)}*"
    lines = [
        who,
        f"🎮 Level **{level}** {workshop.durability_bar(into, needed)} XP",
        f"🪙 **{coins}** coins, items worth **{items.total_value(inventory)}**",
        f"{world.describe_position(depth)}, deepest {world.describe_position(max_depth)}"
        if max_depth > depth
        else world.describe_position(depth),
    ]
    if points:
        lines.append(f"🌳 **{points_text(points)}**")
    if not sheet.changes:
        lines.append("🧭 You have not chosen a character yet. The first one is free!")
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
        sheet = await character_service.sheet(guild_id, user_id)
        embed.add_field(name="Stats", value=stats_text(sheet), inline=False)
        return embed, None
    embed.set_image(url="attachment://character.png")
    return embed, discord.File(io.BytesIO(png), filename="character.png")


def stats_text(sheet: character_service.Sheet) -> str:
    return " · ".join(f"{s.stat.emoji} {s.stat.label} {s.level}" for s in sheet.stats)


async def build_character_doll(
    user_id: int,
    guild_id: int,
    *,
    as_character: str | None = None,
) -> bytes | None:
    """The picture of this member's character, or ``None`` without Pillow.

    *as_character* shows what they would be as somebody else.
    """
    equipped = await db.get_equipment(str(user_id), guild_id)
    home = (await db.get_structures(user_id, guild_id)).get(structures.HOME, 0)
    sheet = await character_service.sheet(guild_id, user_id, as_character)
    level, _, _ = await game_xp_service.level_info(guild_id, user_id)
    points = await skill_service.available_points(guild_id, user_id)
    worth = await character_service.stats_of(user_id, guild_id, as_character)
    fight = [
        f"{equipment.STAT_LABELS[key]} +{getattr(worth, key)}"
        for key in ("damage", "defense", "max_health")
        if getattr(worth, key)
    ]
    return render_card(
        build_character_spec(
            equipped,
            backdrop=home_backdrop(home),
            scene=home,
            character=sheet.character.key,
        ),
        CardText(
            title=sheet.character.label,
            subtitle=f"Level {level}",
            stats=tuple(
                StatRow(s.stat.label, s.level, s.progress, s.stat.color)
                for s in sheet.stats
            ),
            lines=(" · ".join(fight),) if fight else ("No gear for a fight yet",),
            alert=points_text(points) if points else "",
        ),
    )


__all__ = [
    "build_character_card",
    "build_character_doll",
    "build_character_embed",
    "points_text",
    "stats_text",
]
