"""What the AI knows about the bot itself.

Two layers. :func:`guide` goes with every answer: one line for each thing people ask
about, with the exact command. :func:`search` finds any other command by plain words
and stands behind the AI's ``find_bot_command`` tool.

The guide is short on purpose, because every answer pays for it. A test checks that
each command in it exists, so a renamed command cannot stay behind here.
"""

from __future__ import annotations

import math
import re
from typing import Any

from core.runtime import command_descriptions
from services import task_finder
from utils import command_texts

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
- Games menu: !games. Quiz, alone, against someone or with everybody: !quiz
- Adventure, a story with choices, dice and fights for 1 to 4 people, alone or with \
friends: !adventure, then invite people and press Begin
- Your character: !character shows level, gear and stats. !characters picks who you \
are (Warrior, Scout, Mage, Healer, Wanderer). !skills spends points on new skills
- Games in the world (!world): mining !mine, fishing !fish, catching creatures !catch
- What you own: !inventory. Sell what you mined, or fish you caught: !sell <thing>, \
or !sellall for everything
- Chicken farm: !farm, everything happens in there. Buy hens, they lay eggs, collect \
the eggs with !farm and you get coins at once. A bigger coop goes on laying longer \
while you are away
- Other games: !blackjack, !poker, !rps (Rock Paper Scissors), !dm_challenge (duel), \
counting and word chain channels
- Coins: !daily every day, !work once an hour, !farm, games. !balance shows them, \
!shop spends them, !pay gives some away
- Member card: !profile, or !profile @member. Level and XP: !rank. Who is on top: !leaderboard (the button \
"Hide me" under it takes you off). Your own preferences: !myprofile
- Private talk with staff: !ticket
- Reminder: they type !remind <minutes> <text> themselves, you cannot set one for \
them. Tomorrow at this time is !remind 1440 <text>
- Poll: !poll "Question" "Answer 1" "Answer 2"
- Choice or chance: !pick, !roll, !flip
- Bloons TD 6: !btd6, or just ask you
- Giveaways, sign-ups for events and warnings are made by staff: ask them with !ticket
- You can open menus for them: they just ask you, "open the shop"
- Everything else: !help with what they want. Step by step: !guide"""

_STAFF = """\
For staff:
- Warn, time out, kick, ban: !warn @member reason, or the menu !modmenu
- Quiz for everybody: !quizadmin. Giveaway: !giveaway. Event sign-up: !signup"""

_ADMINS = """\
For administrators:
- First set-up, in a few steps: !setup. All settings: !settings
- AI on or off, per channel or for the whole server: !ai, then "Turn on or off"
- You can propose changes of the welcome and goodbye messages, quiz time and points \
for thanks: they ask you and press your button
- Welcome message: !welcome, then the button to its settings
- Spam filter !automod, blocked words !wordmenu, logs such as deleted messages !logging, roles !roles, \
channels !channelmenu, tickets !ticketsetup"""


def _pictures(on: bool) -> str:
    if not on:
        return "- Pictures: you cannot make them in this server"
    from core.runtime.ai import image_budget

    each = image_budget.current().member_images
    return (
        "- Pictures: YES, you can make pictures. They just ask you to draw something, "
        f"or use /imagine. Each member can have {each} pictures a day"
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


def look_up(
    query: str, user_tier: str, *, actions: dict[str, str] | None = None
) -> dict[str, Any]:
    """The answer of the AI's ``find_bot_command`` tool."""
    found = search(query, user_tier, actions=actions or {})
    if found:
        return {
            "commands": [
                describe(entry, (actions or {}).get(entry.display_name, ""))
                for entry in found
            ]
        }
    if search(query, "administrator"):
        # Said without its name: "the bot can't do that" would be untrue.
        return {"commands": [], "note": "The bot can do this, but only for staff."}
    return {"commands": [], "note": "The bot has no command for this."}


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
