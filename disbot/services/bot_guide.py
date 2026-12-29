"""What the AI knows about the bot itself.

Two layers. :func:`guide` goes with substantive answers: one line for each thing people ask
about, with the exact command. :func:`search` finds any other command by plain words
and stands behind the AI's ``find_bot_command`` tool.

The guide is short because most answers pay for it. A test checks that
each command in it exists, so a renamed command cannot stay behind here.
"""

from __future__ import annotations

import logging
import math
import re
from dataclasses import replace
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from core.runtime import command_descriptions
from services import task_finder
from utils import command_texts

if TYPE_CHECKING:
    from services.guides import Reader

logger = logging.getLogger("bot.services.bot_guide")


async def reader_for(bot: Any, member: Any, channel: Any) -> Reader | None:
    """Use the interactive guide's visibility and permission rules once per request."""
    from governance import GovernanceContext, resolve_member_tier
    from services.guides import Reader
    from services.help_projection import project_help

    guild = getattr(channel, "guild", None)
    if bot is None or guild is None or getattr(member, "guild", None) is not guild:
        return None
    ctx = GovernanceContext.from_ctx(
        SimpleNamespace(guild=guild, channel=channel, author=member)
    )
    try:
        # The routing helper is fail-open for execution on read errors. Avoid
        # advertising routes when the initial policy snapshot is unavailable.
        from services import command_routing

        await command_routing.get_rules(guild.id)
        return Reader(
            bot,
            member,
            channel,
            await resolve_member_tier(ctx),
            await project_help(ctx),
        )
    except Exception:
        logger.warning("Cannot check discovery access", exc_info=True)
        return None


async def available(reader: Reader | None, usage: str) -> bool:
    """A guide is guild-wide. Chat also needs admission and routing in this place."""
    from core.runtime import command_access
    from services import command_reach, command_routing, guides

    if reader is None:
        return False
    command = guides.find_command(reader.bot, usage)
    if usage.split()[0] == "/imagine":
        from services.ai_gateway import image_guild_admitted

        if not image_guild_admitted(reader.member.guild.id):
            return False
    if (
        command is None
        or command.qualified_name != usage[1:]
        or not getattr(command, "enabled", True)
        or not await reader.may(usage)
    ):
        return False
    slash = usage.startswith("/")
    reach = await command_reach.reach_of(command, reader.member, slash=slash)
    source = SimpleNamespace(
        guild=reader.member.guild, author=reader.member, channel=reader.channel
    )
    ctx = await command_access.from_message(source, command.qualified_name, reach=reach)
    if slash:
        ctx = replace(ctx, invocation_type="slash")
    if not (await command_access.preview_command_access(ctx)).allowed:
        return False
    return (
        await command_routing.command_refusal(
            command, reader.channel, reader.member, everywhere=reach is not None
        )
        is None
    )


TIER_RANK: dict[str, int] = {
    "user": 0,
    "delegated": 0,  # Only the checked actions, no general staff elevation.
    "trusted": 1,
    "staff": 2,
    "moderator": 3,
    "administrator": 4,
    # The owner of this Discord server: what an administrator sees, no more.
    "server_owner": 4,
    "owner": 5,  # the owner of the bot
}

_EVERYBODY = """\
- Browse games: !games
- Quick quiz solo or versus friends: !quiz
- Adventure: !adventure for 1–4 players. Choose a story, Post the invitation publicly, pick heroes and press Begin when ready. Choices, dice and fights. Our own rules, not full D&D.
- !character shows level, gear and stats
- !characters chooses Warrior, Scout, Mage, Healer or Wanderer
- !skills spends skill points
- Explore !world
- Mining: !mine
- Fishing: !fish
- Catch creatures: !catch
- Items: !inventory
- Sell ore or fish: !sell <thing>
- Sell everything eligible: !sellall
- !farm buys hens and collects eggs for coins. A larger coop stores more.
- Blackjack: !blackjack
- Poker: !poker
- Rock Paper Scissors: !rps
- Deathmatch duel: !dm_challenge
- Daily coins: !daily
- Work for coins and XP hourly: !work
- Server coins: !balance
- Spend coins: !shop
- Transfer coins: !pay
- Member card: !profile or !profile @member
- Level and XP: !rank
- !leaderboard has a Hide me button
- Personal preferences: !myprofile
- Talk to staff: !ticket
- Set your own reminder with !remind <minutes> <text> (1440 minutes = a day)
- Poll: !poll "Question" "Answer 1" "Answer 2"
- Random choice: !pick
- Dice: !roll
- Coin flip: !flip
- Bloons TD 6 strategy and game data: !btd6, or ask directly
- Giveaways and event sign-ups need staff where enabled
- Search: !help <topic>
- Walkthrough: !guide"""

_STAFF = """\
- Moderation: !modmenu or !warn @member reason
- Server quiz: !quizadmin
- Giveaway: !giveaway
- Event sign-up: !signup"""

_ADMINS = """\
- First setup: !setup
- Settings: !settings
- Server and channel AI: !ai
- Welcome settings: !welcome
- Spam: !automod
- Blocked words: !wordmenu
- Logs: !logging
- Roles: !roles
- Channels: !channelmenu
- Tickets: !ticketsetup"""


def _pictures(on: bool) -> str:
    if not on:
        return "- Pictures: you cannot make them in this server"
    from core.runtime.ai import image_budget

    each = image_budget.current().member_images
    return (
        f"- Picture creation enabled. Member ceiling: {each} pictures a day."
        " Draw in chat only with make_picture available.\n- Draw: /imagine quick"
    )


def guide(user_tier: str, *, pictures: bool) -> str:
    """The guide for somebody of ``user_tier``; ``pictures`` when they are on here."""
    rank = TIER_RANK.get(user_tier, 0)
    parts = [_pictures(pictures), _EVERYBODY]
    if rank >= TIER_RANK["moderator"]:
        parts.append(_STAFF)
    if rank >= TIER_RANK["administrator"]:
        parts.append(_ADMINS)
    return "\n".join(parts)


async def action_guidance(bot: Any, member: Any, channel: Any) -> dict[str, str]:
    """Project the pilot once per lookup, before ranking or truncation.

    What the projection can't judge yet stays hidden, except for an administrator:
    Discord lets them run it, and hiding it would say that the bot can't do it.
    """
    from services.action_access import resolve_action_access

    catalog = command_descriptions.get_cached_catalog()
    allowed: dict[str, str] = {}
    if catalog is None or bot is None or member is None or channel is None:
        return allowed
    perms = getattr(member, "guild_permissions", None)
    is_admin = getattr(perms, "administrator", False) is True
    for entry in catalog.entries:
        if not projected(entry):
            continue
        reason = "unsupported"
        if entry.kind == "prefix":
            result = await resolve_action_access(
                bot, member, channel, entry.qualified_name
            )
            if result.discoverable:
                allowed[entry.display_name] = result.explanation
            reason = result.reason
        if reason == "unsupported" and is_admin and _in_reach(entry, "administrator"):
            allowed[entry.display_name] = ""
    return allowed


def projected(entry: command_descriptions.CommandDescription) -> bool:
    return entry.subsystem in {"moderation", "role"} or entry.display_name == "!fish"


def _in_reach(entry: command_descriptions.CommandDescription, tier: str) -> bool:
    needs = TIER_RANK.get(entry.visibility_tier or "")
    return (
        entry.subsystem is not None and needs is not None and needs <= TIER_RANK[tier]
    )


def _visible(
    entry: command_descriptions.CommandDescription,
    rank: int,
    actions: dict[str, str] | None = None,
) -> bool:
    if projected(entry) and actions is not None:
        return entry.display_name in actions
    needs = TIER_RANK.get(entry.visibility_tier or "")
    return entry.subsystem is not None and needs is not None and needs <= rank


def search(
    query: str,
    user_tier: str,
    *,
    limit: int = 8,
    actions: dict[str, str] | None = None,
) -> list[command_descriptions.CommandDescription]:
    """The commands ``user_tier`` may use that fit ``query`` best, best first."""
    catalog = command_descriptions.get_cached_catalog()
    asked = set(task_finder.search_terms(query[:300]))
    if catalog is None or not asked:
        return []
    if len(query.split()) > 2 and task_finder.only_filler(query):
        return []  # a whole question of common words would fit half the commands
    rank = TIER_RANK.get(user_tier, 0)
    rows = [
        (
            entry,
            set(task_finder.tokens(entry.qualified_name.replace("_", " "))),
            set(
                task_finder.tokens(
                    f"{entry.subsystem} {entry.description} "
                    f"{command_texts.more_text(entry.qualified_name) or ''}",
                ),
            ),
        )
        for entry in catalog.entries
        if _visible(entry, rank, actions)
    ]
    if asked in ({"rename", "role"}, {"createrole"}):
        # Manage in the role panel owns renaming. !rename edits a channel.
        target = "!roles" if "rename" in asked else "!createrole"
        return [entry for entry, _, _ in rows if entry.display_name == target][:limit]
    if asked == {"fishlog"}:
        # Never suggest a cast or a crafting action as a substitute for history.
        return [entry for entry, name, _ in rows if name == asked][:limit]
    seen: dict[str, int] = {}
    for _entry, name, text in rows:
        for word in name | text:
            seen[word] = seen.get(word, 0) + 1

    def worth(word: str) -> float:
        # A word many commands share says little about which one is meant.
        return 1.0 + math.log(len(rows) / seen[word])

    scored = [
        (
            sum(worth(w) for w in asked & name)
            + 0.6 * sum(worth(w) for w in (asked & text) - name),
            -len(name),
            entry,
        )
        for entry, name, text in rows
    ]
    best = max((score for score, _, _ in scored), default=0.0)
    hits = [row for row in scored if row[0] > 0 and row[0] >= 0.5 * best]
    hits.sort(key=lambda row: (-row[0], -row[1], row[2].display_name))
    return [entry for _, _, entry in hits[:limit]]


async def look_up(
    query: str,
    user_tier: str,
    *,
    actions: dict[str, str] | None = None,
    bot: Any = None,
    member: Any = None,
    channel: Any = None,
) -> dict[str, Any]:
    """The answer of the AI's ``find_bot_command`` tool."""
    found = search(query, user_tier, actions=actions or {})
    if found and (bot is not None or channel is not None):
        reader = (
            await reader_for(bot, member, channel)
            if any(not projected(e) for e in found)
            else None
        )
        found = [
            entry
            for entry in found
            if projected(entry) or await available(reader, entry.display_name)
        ]
        if not found:
            return {
                "commands": [],
                "note": "No matching command confirmed for you here.",
            }
    if found:
        return {
            "commands": [
                describe(entry, (actions or {}).get(entry.display_name, ""))
                for entry in found
            ]
        }
    broader = search(query, "administrator")
    if any(entry.visibility_tier == "user" for entry in broader):
        # A member action omitted by the projection may be switched off or
        # channel-limited. Elevation is neither required nor a remedy.
        return {"commands": [], "note": "No matching command confirmed for you here."}
    if broader:
        # Said without its name: "the bot can't do that" would be untrue.
        return {"commands": [], "note": "The bot can do this, but only for staff."}
    return {"commands": [], "note": "I found no command for this."}


# A command as the AI writes it: `!mining`. Without the mark it may be a loud word,
# and in a block of code it may be code.
_NAMED = re.compile(r"(?<!`)`!([A-Za-z][\w-]*)([^`\n]*)`")


def only_real_commands(answer: str, question: str = "") -> str:
    """*answer* with each made-up command changed to a search that does work.

    The guide keeps a small model from inventing most commands, not all: it still
    wrote ``!mining`` for ``!mine``. ``!help mining`` exists and finds it. A command
    from the question stays: that may be another bot's.
    """
    catalog = command_descriptions.get_cached_catalog()
    if catalog is None or not catalog.prefix_words or "```" in answer:
        return answer

    def real(found: re.Match[str]) -> str:
        word = found[1].lower()
        if word in catalog.prefix_words or f"!{word}" in question.lower():
            return found[0]
        return f"`!help {word.replace('_', ' ')}`"

    return _NAMED.sub(real, answer)


def describe(
    entry: command_descriptions.CommandDescription, condition: str = ""
) -> dict[str, Any]:
    """One found command, as the AI's tool returns it."""
    usage = f"{entry.display_name} {entry.signature}".strip()
    found = {"command": entry.display_name, "usage": usage, "does": entry.description}
    if condition:
        return {
            "command": entry.display_name,
            "does": entry.description,
            "restriction": condition,
        }
    more = command_texts.more_text(entry.qualified_name)
    if more:
        found["more"] = more[:400]
    return found


__all__ = ["TIER_RANK", "describe", "guide", "look_up", "only_real_commands", "search"]
