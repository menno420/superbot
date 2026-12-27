"""Public prefix refusals. Real command, admission and routing, no Discord writes."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

import governance
from cogs.bootstrap_access_cog import BootstrapAccessCog
from cogs.fishing_cog import FishingCog
from core.runtime import lifecycle, refusals
from services import command_routing as routing
from services import fishing_workflow as fishing
from services import help_overlay
from utils import guild_config_accessors as config

pytestmark = pytest.mark.asyncio


@pytest.fixture
def case(monkeypatch):
    guild = SimpleNamespace(id=40, owner_id=99, default_role=object())
    guild.me = SimpleNamespace(id=100, guild=guild)
    member = SimpleNamespace(
        id=7, guild=guild, guild_permissions=discord.Permissions.none(), roles=[]
    )
    guild.get_member = {7: member}.get
    rooms = {}
    rights = {key: discord.Permissions.all() for key in ("public", "bot", "actor")}

    def permissions(person):
        if person is guild.default_role:
            return rights["public"]
        return rights["bot" if person is guild.me else "actor"]

    for key in (1, 2):
        room = MagicMock(spec=discord.TextChannel)
        room.guild, room.id, room.category_id = guild, key, None
        room.type = discord.ChannelType.text
        room.name = "games"
        room.is_nsfw.return_value = False
        room.overwrites = {}
        room.permissions_for = permissions
        rooms[key] = room
    guild.get_channel = rooms.get
    bot = SimpleNamespace(
        get_guild={40: guild}.get, is_owner=AsyncMock(return_value=False)
    )
    command = FishingCog(bot).fish
    bot.get_command = {"fish": command}.get
    ctx = SimpleNamespace(
        guild=guild,
        author=member,
        bot=bot,
        command=command,
        channel=rooms[1],
        send=AsyncMock(),
        extras={},
    )
    rules = {("channel", 1): {"fishing": False}, ("channel", 2): {"fishing": True}}
    monkeypatch.setattr(routing, "get_rules", AsyncMock(return_value=rules))
    monkeypatch.setattr(lifecycle, "can_accept_commands", lambda: True)
    policy = AsyncMock(
        return_value=config.CommandAccessPolicySnapshot(None, frozenset())
    )
    monkeypatch.setattr(config, "get_command_access_policy", policy)
    monkeypatch.setattr(
        governance, "get_visible_subsystems", AsyncMock(return_value={"fishing"})
    )
    monkeypatch.setattr(
        help_overlay,
        "get_guild_help_overlay",
        AsyncMock(return_value=SimpleNamespace(get=lambda *_: None)),
    )
    monkeypatch.setattr(fishing, "get_energy", AsyncMock(return_value=10))
    monkeypatch.setattr(
        fishing, "get_venue", AsyncMock(return_value=SimpleNamespace(key="shore"))
    )
    monkeypatch.setattr(fishing.db, "get_game_xp", AsyncMock(return_value={}))
    monkeypatch.setattr(fishing, "begin_cast", AsyncMock(side_effect=AssertionError))
    return SimpleNamespace(
        ctx=ctx, rooms=rooms, dest=rooms[2], rules=rules, rights=rights, policy=policy
    )


@pytest.mark.parametrize("selected", [True, False])
async def test_real_prefix_refusal_once(case, selected):
    if selected:
        case.policy.return_value = config.CommandAccessPolicySnapshot(
            "selected_channels", frozenset({2})
        )
        case.rules.clear()
    ctx = case.ctx
    assert not await BootstrapAccessCog(ctx.bot)._channel_guard(ctx)
    assert refusals.is_answered(ctx)
    ctx.send.assert_awaited_once()
    assert "<#2>" in ctx.send.await_args.args[0]
    assert ctx.send.await_args.kwargs == {"delete_after": 10}
    fishing.begin_cast.assert_not_awaited()


@pytest.mark.parametrize(
    ("who", "grant"),
    [
        ("actor", "view_channel"),
        ("actor", "send_messages"),
        ("bot", "embed_links"),
        ("bot", "view_channel"),
        ("bot", "send_messages"),
        ("public", "view_channel"),
        ("public", "send_messages"),
    ],
)
async def test_permission_revocation(case, who, grant):
    assert await routing.fishing_destination(case.ctx) == 2
    setattr(case.rights[who], grant, False)
    assert await routing.fishing_destination(case.ctx) is None


@pytest.mark.parametrize(
    "problem",
    [
        "guild",
        "dm",
        "deleted",
        "thread",
        "forum",
        "nsfw",
        "name_only",
        "private",
        "category",
        "missing_parent",
        "disabled",
        "server",
        "access",
        "policy",
        "loading",
        "no_energy",
        "active",
        "no_catalog",
        "offline",
        "unknown",
        "changed_actor",
    ],
)
async def test_no_hint_on_uncertainty(case, problem, monkeypatch):
    ctx, dest = case.ctx, case.dest
    if problem == "guild":
        dest.guild = SimpleNamespace(id=41)
    elif problem == "dm":
        ctx.guild = None
    elif problem == "deleted":
        del case.rooms[2]
    elif problem in {"thread", "forum"}:
        case.rooms[2] = MagicMock(
            spec=discord.Thread if problem == "thread" else discord.ForumChannel
        )
    elif problem == "nsfw":
        dest.is_nsfw.return_value = True
    elif problem == "name_only":
        del case.rules["channel", 2]
    elif problem == "private":
        dest.overwrites = {object(): discord.PermissionOverwrite(view_channel=False)}
    elif problem in {"category", "missing_parent"}:
        dest.category_id = 4
        dest.category = None
        if problem == "category":
            dest.category = MagicMock(spec=discord.CategoryChannel)
            dest.category.guild, dest.category.id = ctx.guild, 4
            dest.category.is_nsfw.return_value = False
            case.rules["category", 4] = {"games": False}
            del case.rules["channel", 2]
            case.policy.return_value = config.CommandAccessPolicySnapshot(
                "selected_channels", frozenset({2})
            )
    elif problem == "disabled":
        case.rules["channel", 2] = {"fishing": False}
    elif problem == "server":
        case.rules["guild", None] = {"games": False}
    elif problem == "access":
        case.policy.return_value = config.CommandAccessPolicySnapshot(
            "selected_channels", frozenset({3})
        )
    elif problem == "policy":
        monkeypatch.setattr(
            governance,
            "resolve_command_policy",
            AsyncMock(return_value=SimpleNamespace(allowed=False)),
        )
    elif problem == "loading":
        monkeypatch.setattr(lifecycle, "can_accept_commands", lambda: False)
    elif problem == "no_energy":
        fishing.get_energy.return_value = 0
    elif problem == "active":
        monkeypatch.setattr(fishing, "active_casts", {(7, 40)})
    elif problem == "no_catalog":
        monkeypatch.setattr(fishing.fish_mod, "unlocked_species", lambda *_: [])
    elif problem == "offline":
        routing.get_rules.side_effect = RuntimeError
    elif problem == "unknown":
        ctx.command.checks.append(lambda _: True)
    elif problem == "changed_actor":
        ctx.guild.get_member = lambda _: None
    assert await routing.with_fishing_destination(ctx, "Blocked") == "Blocked"


async def test_route_changed_while_checking_energy(case):
    routing.get_rules.side_effect = [case.rules, {}, {}]
    assert await routing.fishing_destination(case.ctx) is None


async def test_no_loop_or_quiet_fallback(case):
    assert await routing.fishing_destination(case.ctx, visited=frozenset({2})) is None
    assert await routing.with_fishing_destination(case.ctx, "") == ""
    case.rules.clear()
    case.rules["channel", 1] = {"games": True}
    assert await routing.fishing_destination(case.ctx) is None
    case.ctx.send.assert_not_awaited()
