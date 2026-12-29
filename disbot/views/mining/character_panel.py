"""The character card: who you are, your stats, and what you wear, in one picture.

``!character`` and ``!gear`` show the same picture; this one goes with your level,
place and coins, your story so far and what grows you next, ``!gear`` with what you
wear. It only reads, each part from its owner. Without Pillow the words say the
same.
"""

from __future__ import annotations

import io

import discord

from services import (
    character_service,
    game_xp_service,
    hero_record_service,
    skill_service,
    title_service,
)
from services.hero_record_service import NextPoint, Record
from utils import db, equipment
from utils.character_card import CardText, StatRow, render_card
from utils.character_render import build_character_spec, home_backdrop
from utils.mining import items, structures, titles, workshop, world
from utils.ui_constants import MINING_COLOR

_STORIES_SHOWN = 3


def points_text(points: int) -> str:
    return f"{points} skill {'point' if points == 1 else 'points'} to spend"


def _count(number: int, one: str, many: str) -> str:
    return f"**{number}** {one if number == 1 else many}"


def story_text(record: Record) -> str:
    """What the hero did, only what is stored; nothing that is zero."""
    done = record.deeds
    lines = []
    if done.adventures:
        line = "🗺️ " + _count(
            done.adventures, "adventure finished", "adventures finished"
        )
        if done.together:
            line += f" · {done.together} with others"
        if done.hard:
            line += f" · {done.hard} on Hard or Legend"
        lines.append(line)
    if done.endings:
        lines.append("📖 " + _count(done.endings, "ending found", "endings found"))
        shown = [
            f"{s.emoji} {s.title} {s.found}/{s.total}"
            for s in record.stories[:_STORIES_SHOWN]
        ]
        if len(record.stories) > _STORIES_SHOWN:
            more = len(record.stories) - _STORIES_SHOWN
            shown.append(f"{more} more {'story' if more == 1 else 'stories'}")
        if shown:
            lines.append("-# " + " · ".join(shown))
    wins = [
        f"{emoji} {_count(number, one, many)}"
        for emoji, number, one, many in (
            ("⚔️", done.duel_wins, "equal duel won", "equal duels won"),
            (
                "🐲",
                done.battle_wins,
                "creature battle won",
                "creature battles won",
            ),
            ("🧠", done.quiz_wins, "group quiz won", "group quizzes won"),
        )
        if number
    ]
    if wins:
        lines.append(" · ".join(wins))
    found = [
        f"{emoji} {_count(number, one, many)}"
        for emoji, number, one, many in (
            ("🎣", done.fish_kinds, "kind of fish", "kinds of fish"),
            ("🐾", done.creature_kinds, "kind of creature", "kinds of creature"),
        )
        if number
    ]
    if done.best_run:
        found.append(f"🏃 best endless run **{done.best_run}**")
    if found:
        lines.append(" · ".join(found))
    if not lines:
        return "No deeds to tell yet. `!adventure` starts your first story."
    return "\n".join(lines)


def growth_text(
    title: titles.Progress | None,
    point: NextPoint | None,
    *,
    to_wear: int,
) -> str:
    """The nearest title and the nearest skill point.

    *to_wear* counts the earned titles of somebody who wears none.
    """
    lines = []
    if title is None:
        lines.append("🏆 You have every title.")
    else:
        count = f" {title.have}/{title.need}" if title.need > 1 else ""
        where = f" · {title.title.where}" if title.title.where else ""
        lines.append(
            f"🏆 Next title: **{title.title.label}**{count}\n"
            f"-# {title.title.requirement}{where}",
        )
    if point is None:
        lines.append("🌳 You have every skill point you can use.")
    else:
        if point.stat is None:
            what = f"Game level {point.level}"
            left = f"**{point.xp}** game XP to go, from any game"
        else:
            what = f"{point.stat.label} {point.level}"
            left = (
                f"**{point.xp}** {point.stat.label} XP to go: {point.stat.trained_by}"
            )
        later = " · spend it when the next ring opens" if point.waits else ""
        lines.append(f"🌳 Next skill point: **{what}**\n-# {left}{later}")
    if to_wear:
        lines.append(f"🏷️ {_count(to_wear, 'title', 'titles')} to wear: **🏆 Titles**")
    return "\n".join(lines)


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
    record = await hero_record_service.record(guild_id, user_id)
    context = await title_service.build_context(
        guild_id,
        user_id,
        deeds=record.deeds,
    )
    title = await title_service.equipped_title(guild_id, user_id, context=context)
    known = await skill_service.known(guild_id, user_id)
    points = known.points.total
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
    embed = discord.Embed(
        title=f"🧍 {name}" if name else "🧍 Character",
        description="\n".join(lines),
        color=MINING_COLOR,
    )
    embed.add_field(name="📜 Story so far", value=story_text(record), inline=False)
    to_wear = 0 if title else len(titles.earned_titles(context))
    next_point = hero_record_service.next_point(
        known.points,
        sheet.stats,
        sheet.character,
        game_into=into,
        game_needed=needed,
    )
    embed.add_field(
        name="🌱 Grow next",
        value=growth_text(titles.nearest(context), next_point, to_wear=to_wear),
        inline=False,
    )
    return embed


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
    "growth_text",
    "points_text",
    "stats_text",
    "story_text",
]
