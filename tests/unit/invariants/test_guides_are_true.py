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

    from core.runtime import ui_permissions
    ui_permissions.can_execute_ctx = AsyncMock(return_value=False)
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
    # Same loaded objects used by the guard, Help ledger and both AI readers.
    from core.runtime import command_descriptions as cd, command_surface_ledger as sl
    from core.runtime import lifecycle, ui_permissions
    from services import ai_tools, bot_knowledge_service as knowledge, help_overlay
    from services.action_access import resolve_action_access
    import governance
    from utils import guild_config_accessors as access
    sl.build_ledger(bot)
    catalog = cd.build_catalog(bot)
    from core.runtime.settings_registry import build_registry
    from core.runtime.subsystem_schema import all_schemas
    from services import task_finder
    from views.roles.hub_panel import RoleHubPanelView
    assert build_registry().entries and all_schemas()
    # If fishing gains a binding, review its precedence before advertising a room.
    assert not [slot for key, schema in all_schemas().items() if key == "fishing"
                for slot in schema.bindings if slot.kind.value == "channel"]
    assert any(e.panel_permission == "manage_roles" for e in task_finder.find("rename a role"))
    native = {e.display_name: e.requires_perms for e in catalog.entries}
    assert native["!ban"] == ("ban_members",)
    assert native["!createrole"] == ("manage_roles",)
    assert native["!fish"] == ()
    guild = SimpleNamespace(id=2, owner_id=9, owner=None)
    guild.me = SimpleNamespace(top_role=8, guild_permissions=discord.Permissions.all())
    actor = SimpleNamespace(id=1, guild=guild, roles=[], top_role=5)
    target = SimpleNamespace(id=3, guild=guild, top_role=4)
    room = SimpleNamespace(id=7, guild=guild, category_id=None,
                           permissions_for=lambda _: discord.Permissions.all())
    guild.get_member = {1: actor, 3: target}.get
    guild.get_channel = {7: room}.get
    bot.get_guild = {2: guild}.get
    bot.is_owner = AsyncMock(return_value=False)
    lifecycle.can_accept_commands = lambda: True
    access.get_command_access_policy = AsyncMock(return_value=access.CommandAccessPolicySnapshot(None, frozenset()))
    command_routing.get_rules = AsyncMock(return_value={})
    help_overlay.get_guild_help_overlay = AsyncMock(return_value=SimpleNamespace(get=lambda *_: None))
    governance.action_in_scope = AsyncMock(return_value=True)
    governance.resolve_command_policy = AsyncMock(return_value=SimpleNamespace(allowed=True))
    ui_permissions.can_execute_ctx = AsyncMock(return_value=False)
    ctx = SimpleNamespace(guild=guild, author=actor, channel=room)
    lookup = ai_tools._make_find_bot_command(actor, bot, room)
    for perms, ban, roles in [
        (discord.Permissions.none(), False, False),
        (discord.Permissions(manage_guild=True), False, False),
        (discord.Permissions(ban_members=True), True, False),
        (discord.Permissions(manage_roles=True), False, True),
        (discord.Permissions.all(), True, True),
    ]:
        actor.guild_permissions = perms
        controls = {item.custom_id for item in RoleHubPanelView.for_actor(actor).children}
        assert ("role:manage" in controls) == roles
        assert ("role:time" in controls) == perms.administrator
        try:
            direct = await bot.get_command("ban").checks[0](ctx)
        except commands.MissingPermissions:
            direct = False
        assert direct == ban
        for word, expected in (("ban", ban), ("roles", roles), ("fish", True)):
            if expected:
                actual = await resolve_action_access(bot, actor, room, word)
                assert actual.discoverable, (word, actual)
            result = await lookup({"what": word})
            assert ("!" + word in [x["command"] for x in result["commands"]]) == expected, (word, result)
            blocks = await knowledge.gather(guild_id=2, channel_id=7, user_id=1,
                user_text="how do I use the !" + word + " command?",
                user_tier=knowledge.resolve_user_tier(actor), accessible_channel_ids=frozenset({7}),
                bot=bot, channel=room, member=actor)
            text = " ".join(b.text for b in blocks)
            import re
            assert bool(re.search("!" + word + r"\b", text)) == expected, (word, text)
    # An administrator keeps every command; a member hears that it is for staff.
    from services import bot_guide
    of_roles = {e.display_name for e in catalog.entries if e.subsystem == "role"
                and bot_guide._in_reach(e, "administrator")}
    assert {"!createrole", "!rolemenu"} <= of_roles
    actor.guild_permissions = discord.Permissions.all()
    assert of_roles <= set(await bot_guide.action_guidance(bot, actor, room))
    for phrase, expected_command in (("create a role", "!createrole"), ("een rol maken", "!createrole"),
                           ("rename a role", "!roles"), ("rol hernoemen", "!roles")):
        result = await lookup({"what": phrase})
        assert [x["command"] for x in result["commands"]] == [expected_command], (phrase, result)
    assert "!createrole" in [c["command"] for c in (await lookup({"what": "createrole"}))["commands"]]
    actor.guild_permissions = discord.Permissions.none()
    assert not of_roles & set(await bot_guide.action_guidance(bot, actor, room))
    for phrase in ("create a role", "een rol maken", "rename a role", "rol hernoemen"):
        assert not (await lookup({"what": phrase}))["commands"], phrase
    told = await lookup({"what": "createrole"})
    assert told["commands"] == [] and "only for staff" in told["note"], told
    actor.guild_permissions = discord.Permissions.all()
    guild.owner_id = actor.id
    assert knowledge.resolve_user_tier(actor) == "server_owner"
    assert "operator" not in knowledge._user_standing_block("server_owner").text
    assert knowledge._bot_owner_block(actor.id) is None
    guild.owner_id = 9
    knowledge.is_platform_owner = lambda uid: uid == actor.id
    assert knowledge._bot_owner_block(actor.id) is not None
    assert knowledge.resolve_user_tier(actor) == "administrator"
    async def decision():
        return await resolve_action_access(bot, actor, room, "ban", target=target)
    assert (await decision()).available
    target.top_role = 6
    assert (await decision()).reason == "hierarchy"
    target.top_role = 4
    actor.guild_permissions = discord.Permissions.none()
    ui_permissions.can_execute_ctx.return_value = True
    assert (await decision()).available
    guild.me.guild_permissions.ban_members = False
    assert (await decision()).reason == "bot_moderation"
    ui_permissions.can_execute_ctx.return_value = False
    assert not (await decision()).eligible
    actor.guild_permissions.ban_members = True
    governance.resolve_command_policy.return_value = SimpleNamespace(allowed=False)
    blocked = await decision()
    assert blocked.discoverable and blocked.available is False and blocked.explanation
    bot.get_command("ban").checks.append(lambda ctx: True)
    assert not (await decision()).discoverable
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
    # Both require Manage Roles or a configured capability, absent here.
    assert "!warn" not in text
    assert "!modlogs" not in text
    assert "!unban" in text
    assert "!warn" in _all(probe["seen"]["administrator"])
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
