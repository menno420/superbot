"""Identity stays in policy. Product facts come from the current guide."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from tests.unit.runtime.ai.test_picture_requests import asked  # noqa: F401

from services import ai_instruction_service as instr
from services import ai_tools, bot_knowledge_service


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text", ["Introduce yourself", "wat kan je allemaal?", "games?"]
)
async def test_one_product_inventory_in_assembled_request(text, monkeypatch):
    monkeypatch.setattr("services.ai_gateway.image_guild_admitted", lambda _: False)
    blocks = await bot_knowledge_service.gather(
        guild_id=1,
        channel_id=2,
        user_id=3,
        user_text=text,
        user_tier="user",
        accessible_channel_ids=frozenset(),
    )
    stack = await instr.assemble(
        guild_id=1, user_message=text, profile_ids=(), bot_knowledge_blocks=blocks
    )
    policy = stack.render_system_prompt()
    data = stack.render_payload_text()
    for feature in (
        "Blackjack",
        "Rock Paper Scissors",
        "Deathmatch",
        "Mining",
        "!adventure",
        "!daily",
        "!leaderboard",
        "!profile",
        "!games",
    ):
        assert feature in data
        assert feature not in policy
    assert "Bloons TD 6" in data
    assert "!settings" not in data
    assert "/imagine" not in data
    assert "Greeting alone" in policy
    assert "introduce yourself" in policy
    assert "narrowing follow-up" in policy
    assert "do NOT name specific towers, heroes, or paragons" in policy
    assert "Never invent commands or features" in policy
    assert "Every such answer has at least one" not in policy


def test_product_questions_and_tool_introspection_have_distinct_routes():
    specs = ai_tools.all_tool_specs()
    assert "bot_guide" in specs["get_ai_tool_catalog"].description
    assert "what can you do" not in specs["get_ai_tool_catalog"].description
    assert "introductions" in specs["find_bot_command"].description
    assert len(instr._CAPABILITIES_OVERVIEW) < 1600


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["hoi!", "Heyyy 👋", "hello", "yo?", "hallo"])
async def test_plain_greeting_does_not_load_commands(text, monkeypatch):
    from unittest.mock import AsyncMock

    reader = AsyncMock()
    monkeypatch.setattr("services.bot_guide.reader_for", reader)
    blocks = await bot_knowledge_service.gather(
        guild_id=1,
        channel_id=2,
        user_id=3,
        user_text=text,
        user_tier="user",
        accessible_channel_ids=frozenset(),
        bot=object(),
        member=SimpleNamespace(id=3),
        channel=SimpleNamespace(id=2, guild=SimpleNamespace(id=1)),
    )
    assert {b.kind for b in blocks} == {"bot_user_identity"}
    reader.assert_not_awaited()


@pytest.fixture
def room(monkeypatch):
    """Use real guide, routing, command admission and ranking with synthetic Discord objects."""
    from unittest.mock import AsyncMock
    import discord
    from core.runtime import command_descriptions as cd
    from services import help_projection
    from utils import guild_config_accessors as access

    guild = SimpleNamespace(id=1, owner_id=99)
    channel = SimpleNamespace(guild=guild, id=2, category_id=4)
    member = SimpleNamespace(
        guild=guild, id=3, roles=[], guild_permissions=discord.Permissions.none()
    )
    commands = {
        name: SimpleNamespace(qualified_name=name, checks=[], enabled=True)
        for name in ("games", "adventure", "daily")
    }
    bot = SimpleNamespace(
        get_command=commands.get, tree=SimpleNamespace(get_command=commands.get)
    )
    entries = tuple(
        cd.CommandDescription(name, "!" + name, "prefix", name, "", name, "user")
        for name in commands
    )
    monkeypatch.setattr(
        cd, "get_cached_catalog", lambda: SimpleNamespace(entries=entries)
    )
    monkeypatch.setattr("core.runtime.lifecycle.can_accept_commands", lambda: True)
    monkeypatch.setattr(
        "governance.resolve_member_tier", AsyncMock(return_value="user")
    )
    projection = AsyncMock(
        return_value=help_projection.HelpProjection.registry_defaults("user")
    )
    monkeypatch.setattr(help_projection, "project_help", projection)
    policy = AsyncMock(
        return_value=access.CommandAccessPolicySnapshot(None, frozenset())
    )
    monkeypatch.setattr(access, "get_command_access_policy", policy)
    rules = {}
    monkeypatch.setattr(
        "services.command_routing.get_rules", AsyncMock(return_value=rules)
    )
    monkeypatch.setattr("services.ai_gateway.image_guild_admitted", lambda _: False)

    async def prompt(text="hoi, welke games heb je?"):
        blocks = await bot_knowledge_service.gather(
            guild_id=1,
            channel_id=2,
            user_id=3,
            user_text=text,
            user_tier="user",
            accessible_channel_ids=frozenset(),
            bot=bot,
            member=member,
            channel=channel,
        )
        return "\n".join(b.text for b in blocks)

    return SimpleNamespace(
        prompt=prompt,
        commands=commands,
        member=member,
        policy=policy,
        rules=rules,
        projection=projection,
        lookup=ai_tools._make_find_bot_command(member, bot, channel),
    )


@pytest.mark.asyncio
async def test_same_disabled_feature_hidden_in_guide_catalog_and_search(room):
    assert "!adventure" in await room.prompt()
    assert (await room.lookup({"what": "adventure"}))["commands"]
    room.rules["guild", None] = {"adventure": False}
    answer = await room.prompt("how do I use !adventure?")
    assert "!adventure" not in answer and "/adventure" not in answer
    assert "!games" in answer
    assert not (await room.lookup({"what": "adventure"}))["commands"]


@pytest.mark.asyncio
async def test_restricted_room_private_menu_and_server_off(room):
    from utils.guild_config_accessors import CommandAccessPolicySnapshot

    room.policy.return_value = CommandAccessPolicySnapshot(
        "selected_channels", frozenset({7})
    )
    text = await room.prompt()
    assert "/games" in text and "!games" not in text and "!daily" not in text
    assert "Public play is checked separately" in text
    room.policy.return_value = CommandAccessPolicySnapshot(
        "disabled_except_bootstrap", frozenset()
    )
    assert "/games" not in await room.prompt()


@pytest.mark.asyncio
async def test_missing_visibility_does_not_recommend_commands(room):
    room.projection.side_effect = RuntimeError("unavailable")
    assert "!games" not in await room.prompt("what can you do?")
    assert not (await room.lookup({"what": "games"}))["commands"]


@pytest.mark.asyncio
@pytest.mark.parametrize("what", ["games", "adventure"])
async def test_requested_menu_has_a_real_member_destination(what):
    from services import task_finder
    from views.finder import find_for
    from services.help_projection import HelpProjection
    from unittest.mock import MagicMock

    assert (await ai_tools._show_menu({"what": what}))["offered"]
    assert task_finder.find(what)[0].destination == f"panel:{what}"
    source = MagicMock()
    source.author.guild_permissions.administrator = False
    source.author.roles = []
    results = await find_for(source, what, HelpProjection.registry_defaults("user"))
    assert results[0].destination == f"panel:{what}"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "required"),
    [
        ("open games", True),
        ("open het avontuurmenu", True),
        ("laat het spelletjesmenu zien", True),
        ("hoi", False),
        ("What games do you have?", False),
        ("hoe open ik het spelletjesmenu?", False),
        ("can you make pictures?", False),
        ("can you help with BTD6?", False),
        ('Translate "open games"', False),
    ],
)
async def test_real_request_uses_existing_menu_trigger_only_on_open(
    text, required, asked
):
    from core.runtime.ai import natural_language_stage as stage
    from core.runtime.ai.contracts import ToolRequirementMode
    from tests.unit.runtime.ai.test_ai_orchestration_wiring import _built
    from tests.unit.runtime.ai.test_picture_requests import _ctx

    stack = await instr.assemble(guild_id=1, user_message=text, profile_ids=())
    await stage._invoke_gateway(stack, _built(), _ctx(), tool_events=[])
    request = asked["request"]
    assert "show_menu" in asked["handlers"]
    if required:
        assert request.tool_choice.mode == ToolRequirementMode.REQUIRED_TOOL
        assert request.tool_choice.tool_name == "show_menu"
    else:
        assert request.tool_choice.mode == ToolRequirementMode.AUTO


@pytest.mark.asyncio
async def test_declared_permissions_checked_even_when_catalog_says_member(room):
    from core.runtime import permission_checks

    room.commands["daily"].checks = [
        permission_checks.perms_or_owner(manage_channels=True).predicate
    ]
    assert "!daily" not in await room.prompt("how do I use !daily?")
    assert not (await room.lookup({"what": "daily"}))["commands"]
    room.member.guild_permissions.manage_channels = True
    assert "!daily" in await room.prompt()


@pytest.mark.asyncio
async def test_unavailable_member_action_does_not_imply_staff_only(monkeypatch):
    from core.runtime import command_descriptions as cd

    fish = cd.CommandDescription(
        "fish", "!fish", "prefix", "Cast a line", "", "fishing", "user"
    )
    monkeypatch.setattr(
        cd, "get_cached_catalog", lambda: SimpleNamespace(entries=(fish,))
    )
    result = await ai_tools._make_find_bot_command(None)({"what": "fish"})
    assert result["commands"] == []
    assert "confirmed" in result["note"]
    assert "staff" not in result["note"]
