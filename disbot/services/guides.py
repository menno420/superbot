"""The guides and the cheat sheet: something to read from start to finish.

The words live in ``data/json/guides.json``. A line that names a command is shown only
to somebody who may use every command in it, so a member never reads about staff
commands and a feature that is off in the server is not advertised. Rights are read
each time a page is drawn. What a command does comes from
:mod:`utils.command_texts`, as in Help, so the two cannot disagree.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import discord

import config
from core.runtime.command_descriptions import permissions_asked, tier_of_command
from core.runtime.permission_checks import member_has_perms_or_owner
from governance import GovernanceContext, resolve_member_tier
from services import command_routing
from services.help_projection import HelpProjection, project_help
from utils import command_texts
from utils.subsystem_registry import SUBSYSTEMS
from utils.visibility_rules import is_tier_sufficient

logger = logging.getLogger("bot.services.guides")

GUIDES_FILE = Path(__file__).resolve().parents[1] / "data" / "json" / "guides.json"

MEMBER, STAFF, HANDY = "member", "staff", "handy"
TITLES = {
    MEMBER: "Guide for members",
    STAFF: "Guide for owners and staff",
    HANDY: "Handy commands",
}

#: A command in a line: `!warn @member reason` or `/setup`.
COMMAND = re.compile(r"`([!/][a-z][^`]*)`")


@dataclass(frozen=True)
class Page:
    title: str
    emoji: str
    text: str
    open_label: str = ""
    open_destination: str = ""


@lru_cache(maxsize=1)
def load() -> dict[str, Any]:
    try:
        found: dict[str, Any] = json.loads(GUIDES_FILE.read_text(encoding="utf-8"))
        return found
    except (OSError, ValueError):
        logger.exception("guides: could not read %s", GUIDES_FILE)
        return {"guides": {}, "handy": []}


def find_command(bot: Any, usage: str) -> Any | None:
    """The command somebody runs by typing *usage*, words after it included."""
    words = usage[1:].split()
    if usage.startswith("/"):
        at = bot.tree.get_command(words[0]) if words else None
        for word in words[1:]:
            child = at.get_command(word) if hasattr(at, "get_command") else None
            if child is None:
                break
            at = child
        return at
    for count in range(len(words), 0, -1):
        found = bot.get_command(" ".join(words[:count]))
        if found is not None:
            return found
    return None


class Reader:
    """What one person may use in this server, asked once for each command."""

    def __init__(
        self, bot: Any, member: Any, channel: Any, tier: str, projection: HelpProjection
    ) -> None:
        self.bot = bot
        self.member = member
        self.channel = channel
        self.tier = tier
        self.projection = projection
        self._known: dict[str, bool] = {}

    @classmethod
    async def of(cls, interaction: discord.Interaction) -> Reader:
        gctx = GovernanceContext.from_interaction(interaction)
        return cls(
            interaction.client,
            interaction.user,
            interaction.channel,
            await resolve_member_tier(gctx),
            await project_help(gctx),
        )

    @property
    def staff(self) -> bool:
        return is_tier_sufficient(self.tier, "moderator")

    @property
    def admin(self) -> bool:
        return is_tier_sufficient(self.tier, "administrator")

    async def may(self, usage: str) -> bool:
        if usage not in self._known:
            self._known[usage] = await self._ask(usage)
        return self._known[usage]

    async def _ask(self, usage: str) -> bool:
        command = find_command(self.bot, usage)
        if command is None:
            return False
        feature = command_routing.feature_of_command(command)
        meta = SUBSYSTEMS.get(feature or "")
        if meta is not None and not self.projection.is_subsystem_advertised(
            str(feature)
        ):
            return False
        from types import SimpleNamespace

        from core.runtime.command_descriptions import moderation_gate
        from core.runtime.ui_permissions import has_moderation_access

        if gate := moderation_gate(command):
            source = SimpleNamespace(
                guild=self.member.guild, author=self.member, channel=self.channel
            )
            try:
                allowed = await has_moderation_access(source, *gate)
            except Exception:
                logging.getLogger(__name__).debug(
                    "Guide access unavailable", exc_info=True
                )
                return False
            if not allowed:
                return False
        asked, other = permissions_asked(command)
        top = getattr(command, "root_parent", None) or command
        shown_to = getattr(top, "default_permissions", None)
        if shown_to is not None:
            asked.append({name: True for name, on in shown_to if on})
        if not all(member_has_perms_or_owner(self.member, **p) for p in asked):
            return False
        if not is_tier_sufficient(self.tier, other):
            return False
        # Permission checks were just asked one by one, so a moderator with Kick
        # Members reads about what that allows. The rest goes by tier.
        needs = tier_of_command(
            command, str((meta or {}).get("visibility_tier", "user"))
        )
        if not asked and not is_tier_sufficient(self.tier, needs):
            return False
        refusal = await command_routing.command_refusal(
            command, self.channel, self.member, everywhere=True
        )
        return refusal is None

    def may_open(self, destination: str) -> bool:
        """The page itself asks again; this only leaves out what would be refused."""
        kind, _, name = destination.partition(":")
        if kind == "panel":
            return self.projection.is_subsystem_advertised(name)
        return kind == "member" or self.admin


def _typed(text: str) -> str:
    """*text* with the prefix this bot listens to."""
    if config.PREFIX == "!":
        return text
    return COMMAND.sub(
        lambda m: f"`{config.PREFIX}{m[1][1:]}`" if m[1][0] == "!" else m[0], text
    )


def available(reader: Reader) -> list[str]:
    """The guides this person can choose from."""
    return [MEMBER, STAFF, HANDY] if reader.staff else [MEMBER, HANDY]


async def _keep(entries: list[tuple[str, list[str]]], reader: Reader) -> list[str]:
    """The entries whose commands *reader* may all use."""
    kept = []
    for entry, commands in entries:
        allowed = [await reader.may(usage) for usage in commands]
        if all(allowed):
            kept.append(entry)
    return kept


async def pages(which: str, reader: Reader) -> list[Page]:
    """The pages of one guide that say something to this person."""
    if which not in available(reader):
        return []
    if which == HANDY:
        return await _handy(reader)
    found = []
    for page in load()["guides"].get(which, {}).get("pages", []):
        entries = []
        for line in page["lines"]:
            extra = []
            if isinstance(line, dict):
                line, extra = line["text"], [line["needs"]]
            entries.append((line, COMMAND.findall(line) + extra))
        lines = await _keep(entries, reader)
        # A page about commands that are all off here has nothing left to say.
        if any(commands for _, commands in entries) and not any(
            map(COMMAND.search, lines)
        ):
            continue
        button = page.get("open") or {}
        shown = bool(button) and reader.may_open(button["destination"])
        found.append(
            Page(
                page["title"],
                page["emoji"],
                _typed("\n\n".join(lines)),
                button["label"] if shown else "",
                button["destination"] if shown else "",
            )
        )
    return found


def what_it_does(command: Any, usage: str) -> str:
    name = str(command.qualified_name)
    if usage.startswith("/"):
        return command_texts.slash_text(name) or str(command.description)
    # The example is already in the line above.
    return command_texts.command_text(command, config.PREFIX).split(" For example:")[0]


async def _handy(reader: Reader) -> list[Page]:
    found = []
    for group in load()["handy"]:
        if group["staff"] and not reader.staff:
            continue
        lines = [
            f"{_typed(f'`{usage}`')}\n{what_it_does(command, usage)}"
            for usage in await _keep(
                [(use, [use]) for use in group["commands"]], reader
            )
            if (command := find_command(reader.bot, usage)) is not None
        ]
        if lines:
            title = f"{group['title']} (staff)" if group["staff"] else group["title"]
            found.append(Page(title, group["emoji"], "\n\n".join(lines)))
    return found


__all__ = [
    "COMMAND",
    "GUIDES_FILE",
    "HANDY",
    "MEMBER",
    "STAFF",
    "TITLES",
    "Page",
    "Reader",
    "available",
    "find_command",
    "load",
    "pages",
    "what_it_does",
]
