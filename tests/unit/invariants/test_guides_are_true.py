"""The guides against the whole bot: every command named exists, can be typed the way
it is written, and is only shown to people who may use it.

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
from unittest.mock import AsyncMock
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
bot1.reporter = None
bot = bot1.bot


def trouble(usage, command):
    if command is None:
        return "does not exist"
    if usage[0] == "/":
        return "" if usage[1:] == command.qualified_name else "is not a slash command"
    words = usage[1:].split()[len(command.qualified_name.split()):]
    params = list(command.clean_params.values())
    needed = [p for p in params if p.required and p.kind is not p.VAR_POSITIONAL]
    if len(words) < len(needed):
        return f"needs {command.signature}"
    if words and not params and not isinstance(command, commands.Group):
        return "takes nothing after it"
    for word, param in zip(words, params):
        if param.converter is int and not word.isdigit() and word[0] != "<":
            return f"{param.name} is a number"
    return ""


async def main():
    from services import command_routing, guides
    from services.help_projection import HelpProjection
    command_routing.command_refusal = AsyncMock(return_value=None)
    for ext in config.INITIAL_EXTENSIONS:
        await bot.load_extension(ext)

    data = guides.load()
    texts = [line for g in data["guides"].values() for p in g["pages"] for line in p["lines"]]
    texts = [ln["text"] + f"`{ln['needs']}`" if isinstance(ln, dict) else ln for ln in texts]
    uses = [u for line in texts for u in guides.COMMAND.findall(line)]
    uses += [u for g in data["handy"] for u in g["commands"]]
    wrong = {u: t for u in uses if (t := trouble(u, guides.find_command(bot, u)))}

    people = {
        "user": discord.Permissions.none(),
        "moderator": discord.Permissions(moderate_members=True, kick_members=True,
                                         ban_members=True, manage_messages=True),
        "administrator": discord.Permissions.all(),
    }
    seen = {}
    for tier, rights in people.items():
        member = SimpleNamespace(id=1, guild_permissions=rights, roles=[],
                                 guild=SimpleNamespace(id=2, owner_id=9))
        reader = guides.Reader(bot, member, None, tier, HelpProjection.registry_defaults(tier))
        seen[tier] = {
            which: [[p.title, p.text, p.open_destination]
                    for p in await guides.pages(which, reader)]
            for which in ("member", "staff", "handy")
        }
    print("RESULT" + json.dumps({"wrong": wrong, "count": len(uses), "seen": seen}))


asyncio.run(main())
"""


@pytest.fixture(scope="module")
def probe() -> dict:
    proc = subprocess.run(
        [sys.executable, "-c", _PROBE, str(_REPO_ROOT)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=_REPO_ROOT,
        timeout=120,
    )
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT")]
    assert lines, proc.stderr[-3000:]
    return json.loads(lines[0].removeprefix("RESULT"))


def _all(seen: dict) -> str:
    return "\n".join(text for pages in seen.values() for _, text, _ in pages)


def test_every_example_works_as_it_is_written(probe):
    assert probe["count"] > 80
    assert probe["wrong"] == {}


def test_an_administrator_sees_every_line(probe):
    data = json.loads(
        (_REPO_ROOT / "disbot/data/json/guides.json").read_text(encoding="utf-8")
    )
    shown = _all(probe["seen"]["administrator"])
    lines = [ln for g in data["guides"].values() for p in g["pages"] for ln in p["lines"]]
    lines = [ln["text"] if isinstance(ln, dict) else ln for ln in lines]
    assert [line for line in lines if line not in shown] == []
    commands = [c for g in data["handy"] for c in g["commands"]]
    assert [c for c in commands if f"`{c}`" not in shown] == []


def test_a_member_sees_the_whole_member_guide_and_no_staff_command(probe):
    seen, admin = probe["seen"]["user"], probe["seen"]["administrator"]
    assert seen["staff"] == []
    assert seen["member"] == admin["member"]
    assert [title for title, _, _ in seen["handy"]] == ["Everyday", "Games and gear"]
    for word in ("!warn", "!settings", "!channelinfo", "/setup", "!giveaway`, then"):
        assert word not in _all(seen)


def test_a_moderator_sees_what_a_moderator_can_do(probe):
    seen = probe["seen"]["moderator"]
    text = _all(seen)
    assert "!warn" in text
    assert "!modlogs" in text
    assert "!settings`" not in text
    assert "!lock" not in text
    assert "post news" not in text
    # Nor a button that would refuse.
    assert not [to for _, _, to in seen["staff"] if to.startswith(("settings", "hub"))]


def test_every_page_fits_in_a_message(probe):
    for seen in probe["seen"].values():
        for pages in seen.values():
            assert len(pages) <= 25
            for title, text, _ in pages:
                assert text.strip(), title
                assert len(text) < 2000, title
