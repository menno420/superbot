"""Whole-bot check: what an ordinary member gets when a panel opens from Help.

Found by using the bot as a member (2026-12-23). ``!countingmenu`` is for staff, but
the same panel also opens from Help and Games, where nobody checked: any member could
switch counting on in any channel. The word chain panel did check, on every button,
so "Back to Games" refused as well.

A panel whose own command is for staff must give a member fewer controls than an
administrator, and every control a member does get must let the member through.

Runs in a fresh process for the reason given in ``test_cog_load_smoke``.
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys

import pytest

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]

_PROBE = r"""
import asyncio, json, os, sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, os.path.join(sys.argv[1], "disbot"))
import discord
from discord.ext import commands, tasks
import config
from core.runtime import tasks as runtime_tasks

tasks.Loop.start = lambda self, *a, **k: self

def _no_spawn(name, coro, *a, **k):
    coro.close()
    fut = asyncio.get_event_loop().create_future()
    fut.set_result(None)
    return fut

runtime_tasks.spawn = _no_spawn
import bot1
bot = bot1.bot
from cogs.help_cog import _cog_for_subsystem
from utils.db import pool
from utils.subsystem_registry import SUBSYSTEMS


def opener(admin):
    allowed = discord.Permissions.all() if admin else discord.Permissions(view_channel=True)
    guild = MagicMock(id=2, owner_id=9, channels=[], text_channels=[], roles=[], members=[])
    user = MagicMock(spec=discord.Member)
    user.id, user.guild, user.roles, user.bot = 1, guild, [], False
    user.guild_permissions, user.display_name = allowed, "member"
    channel = MagicMock(id=3, guild=guild)
    return SimpleNamespace(user=user, guild=guild, guild_id=2, client=bot, channel=channel)


def staff_only(command, member):
    ctx = SimpleNamespace(author=member.user, guild=member.guild, bot=bot, cog=command.cog, command=command)

    async def run():
        for check in command.checks:
            try:
                allowed = check(ctx)
                if asyncio.iscoroutine(allowed):
                    allowed = await allowed
            except commands.CheckFailure:
                return True
            if not allowed:
                return True
        return False

    return run()


def names(view):
    return sorted(str(getattr(c, "label", None) or getattr(c, "placeholder", None)) for c in view.children)


async def main():
    bot.is_owner = AsyncMock(return_value=False)
    for ext in config.INITIAL_EXTENSIONS:
        await bot.load_extension(ext)
    connection = MagicMock()
    connection.fetch = AsyncMock(return_value=[])
    for name in ("fetchrow", "fetchval", "execute"):
        setattr(connection, name, AsyncMock(return_value=None))
    pool.get = lambda: connection

    from views.navigation import _self_navigates

    out = {"opened": [], "same_controls": [], "refused": [], "no_way_back": []}
    for subsystem, meta in SUBSYSTEMS.items():
        cog = _cog_for_subsystem(bot, subsystem)
        hook = getattr(cog, "build_help_menu_view", None)
        if meta["visibility_tier"] != "user" or hook is None:
            continue
        member = opener(admin=False)
        try:
            _, view = await hook(member)
            _, admin_view = await hook(opener(admin=True))
        except Exception:
            continue  # this panel needs real stored data
        out["opened"].append(subsystem)
        if view.children and not _self_navigates(view):
            out["no_way_back"].append(subsystem)
        for command in cog.walk_commands():
            opens_it = type(view).__name__ in command.callback.__code__.co_names
            if opens_it and await staff_only(command, member):
                if names(view) == names(admin_view):
                    out["same_controls"].append(subsystem)
        for child in view.children:
            interaction = MagicMock(user=member.user, guild=member.guild, guild_id=2)
            interaction.channel, interaction.client = member.channel, bot
            interaction.data = {"custom_id": child.custom_id}
            interaction.response.send_message = AsyncMock()
            passes = await view.interaction_check(interaction)
            if not (passes and await child.interaction_check(interaction)):
                out["refused"].append(f"{subsystem}: {child}")
    print("RESULT" + json.dumps(out))


asyncio.run(main())
"""


@pytest.fixture(scope="module")
def probe() -> dict:
    proc = subprocess.run(
        [sys.executable, "-c", _PROBE, str(_REPO_ROOT)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=240,
    )
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT")]
    assert lines, f"probe failed:\n{proc.stdout[-2000:]}\n{proc.stderr[-4000:]}"
    return json.loads(lines[0][len("RESULT") :])


def test_the_probe_opens_the_panels(probe: dict) -> None:
    assert {"counting", "chain", "ticket", "treasury", "fishing"} <= set(
        probe["opened"]
    )


def test_a_staff_panel_gives_a_member_no_staff_controls(probe: dict) -> None:
    assert probe["same_controls"] == []


def test_every_control_a_member_sees_lets_the_member_through(probe: dict) -> None:
    """A check on the whole panel also blocks Refresh and Back."""
    assert probe["refused"] == []


def test_every_panel_brings_its_own_way_back(probe: dict) -> None:
    """Help and the hubs add a Back button to one instance; a redraw loses it.

    Seen live in Community Spotlight (Games, then Back). ``SUBSYSTEM`` on the view
    gives it Help and Back every time.
    """
    assert probe["no_way_back"] == []
