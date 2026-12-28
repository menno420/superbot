"""Nothing about a server reaches an outside AI that a person did not see and send."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from core.runtime.subsystem_schema import (
    BindingKind,
    BindingSpec,
    SettingSpec,
    SubsystemSchema,
)
from services import guild_snapshot
from services.setup_advisor_payload import Approved, approve, build, choices
from services.setup_ai_advisor import OpenAISetupAdvisor
from services.setup_natural_language_advisor import can_ask, suggest_from_approved

_DISBOT = Path(__file__).resolve().parents[3] / "disbot"

#: Every one of these is somewhere in the fake server and may never be sent.
CANARIES = (
    "CANARY-guild",
    "canary-hidden-room",
    "canary-in-hidden-category",
    "canary-nsfw",
    "Canary Staff Area",
    "canary topic",
    "CanaryRole",
    "canary-not-picked",
    "987654321098765432",
)


def _perms(**on):
    names = (
        "view_channel",
        "send_messages",
        "embed_links",
        "manage_channels",
        "manage_roles",
    )
    return SimpleNamespace(administrator=False, **{n: on.get(n, True) for n in names})


class Guild(SimpleNamespace):
    def get_channel(self, channel_id):
        return next((c for c in self.text_channels if c.id == channel_id), None)


def _room(
    guild, id_, name, *, sees=True, category=None, nsfw=False, topic="canary topic"
):
    room = MagicMock(spec=discord.TextChannel)
    room.id, room.name, room.topic, room.position = id_, name, topic, id_
    room.guild, room.category = guild, category
    room.category_id = category.id if category is not None else None
    room.is_nsfw.return_value = nsfw
    room.permissions_for.side_effect = lambda who: _perms(
        view_channel=sees if who is guild.default_role else True
    )
    room.overwrites = {}
    room.overwrites_for.return_value = SimpleNamespace(
        view_channel=None if sees else False
    )
    guild.text_channels.append(room)
    return room


@pytest.fixture
def guild():
    everyone = SimpleNamespace(id=1, name="@everyone", position=0)
    role = SimpleNamespace(id=987654321098765432, name="CanaryRole", position=1)
    top = SimpleNamespace(id=5, name="SuperBot", position=9)
    me = SimpleNamespace(id=2, guild_permissions=_perms(), top_role=top)
    guild = Guild(
        id=1,
        name="CANARY-guild",
        owner_id=3,
        me=me,
        default_role=everyone,
        roles=[everyone, role, top],
        text_channels=[],
        voice_channels=[],
        stage_channels=[],
        categories=[],
        unavailable=False,
    )

    def area(id_, name, sees):
        cat = SimpleNamespace(id=id_, name=name, position=id_)
        cat.permissions_for = lambda who: _perms(
            view_channel=sees if who is everyone else True
        )
        guild.categories.append(cat)
        return cat

    games = area(50, "Games", True)
    staff = area(51, "Canary Staff Area", False)
    _room(guild, 10, "welcome")
    _room(guild, 11, "vijver", category=games)
    _room(guild, 12, "canary-not-picked")
    _room(guild, 13, "canary-hidden-room", sees=False)
    _room(guild, 14, "canary-in-hidden-category", category=staff)
    _room(guild, 15, "canary-nsfw", nsfw=True)
    return guild


@pytest.fixture(autouse=True)
def schemas():
    found = {
        "welcome": SubsystemSchema(
            subsystem="welcome",
            settings=(
                SettingSpec(
                    name="channel",
                    value_type=str,
                    default="",
                    settings_key="k",
                    capability_required="a.b.c",
                    hint="Greets people.",
                    input_hint="channel",
                ),
            ),
        ),
        "logging": SubsystemSchema(
            subsystem="logging",
            bindings=(
                BindingSpec(
                    name="mod_channel",
                    kind=BindingKind.CHANNEL,
                    required=False,
                    hint="Warnings and bans.",
                    capability_required="a.b.c",
                ),
            ),
        ),
    }
    with (
        patch("core.runtime.subsystem_schema._REGISTRY", found),
        patch("services.server_logging.log_staff_roles", AsyncMock(return_value=[])),
        patch.object(
            guild_snapshot, "inspect_resource_health", AsyncMock(return_value=())
        ),
    ):
        yield


@pytest.fixture(autouse=True)
def enabled_setup(monkeypatch):
    from utils.db import ai as ai_db

    monkeypatch.setenv("AI_ENABLED", "1")
    monkeypatch.setenv("AI_OPENAI_MINI_SUCCESSOR", "gpt-6-luna")
    monkeypatch.setattr(
        ai_db, "get_guild_policy", AsyncMock(return_value={"enabled": True})
    )


async def _approved(guild, picked=(10, 11)):
    snapshot = await guild_snapshot.collect(guild)
    approved = approve(
        build(snapshot, picked, actor_id=3), snapshot, actor_id=3, recheck=lambda: True
    )
    assert approved is not None
    return approved


def _advisor(*recommendations):
    message = SimpleNamespace(
        content=json.dumps({"recommendations": list(recommendations)})
    )
    client = MagicMock()
    client.with_options.return_value = client
    client.chat.completions.create = AsyncMock(
        return_value=MagicMock(choices=[SimpleNamespace(message=message, finish_reason="stop")])
    )
    return OpenAISetupAdvisor(
        client=client, api_key="sk-test"
    ), client.chat.completions.create


def _item(**changes):
    return {
        "slot": "welcome.channel",
        "mode": "bind",
        "channel": "c1",
        "new_name": None,
        "confidence": "high",
        "reason": "It is called welcome.",
        **changes,
    }


@pytest.mark.asyncio
async def test_only_public_channels_can_be_picked(guild):
    snapshot = await guild_snapshot.collect(guild)
    assert [ch.name for ch in choices(snapshot)] == [
        "welcome",
        "vijver",
        "canary-not-picked",
    ]


@pytest.mark.asyncio
async def test_what_is_sent_has_no_hidden_or_unpicked_detail(guild):
    """The whole request as the provider gets it, with private things in the text too."""
    approved = await _approved(guild)
    advisor, sent = _advisor()
    await advisor.ask(approved)
    sent.assert_awaited_once()
    text = repr(sent.await_args)
    for canary in (*CANARIES, "example.com", "<#13>"):
        assert canary.lower() not in text.lower(), canary
    assert "welcome" in text and "vijver" in text


@pytest.mark.asyncio
async def test_the_provider_gets_exactly_what_was_shown(guild):
    approved = await _approved(guild)
    advisor, sent = _advisor()
    await advisor.ask(approved)
    user = [m for m in sent.await_args.kwargs["messages"] if m["role"] == "user"]
    assert json.loads(user[0]["content"]) == approved.payload


@pytest.mark.asyncio
async def test_a_snapshot_or_a_preview_is_never_sent(guild):
    snapshot = await guild_snapshot.collect(guild)
    advisor, sent = _advisor()
    draft = await advisor.suggest(snapshot)
    assert draft.source == "deterministic"
    for not_approved in (
        snapshot,
        build(snapshot, (10,), actor_id=3),
        {"channels": []},
    ):
        with pytest.raises(TypeError):
            await advisor.ask(not_approved)
    sent.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["hidden", "renamed", "removed", "category"])
async def test_a_changed_server_has_to_be_shown_again(guild, change):
    shown = build(await guild_snapshot.collect(guild), (10, 11), actor_id=3)
    room = guild.get_channel(11)
    if change == "hidden":
        room.permissions_for.side_effect = lambda who: _perms(
            view_channel=who is guild.me
        )
    elif change == "renamed":
        room.name = "meer"
    elif change == "removed":
        guild.text_channels.remove(room)
    else:
        room.category = guild.categories[1]
    assert (
        approve(shown, await guild_snapshot.collect(guild), 3, recheck=lambda: True)
        is None
    )


@pytest.mark.asyncio
async def test_what_can_not_be_checked_is_not_public(guild):
    guild.get_channel(11).permissions_for.side_effect = AttributeError
    guild.get_channel(10).category_id = 99  # its category is not in the cache
    from services.setup_capabilities import public_channel

    assert not public_channel(guild, guild.get_channel(10))
    assert not public_channel(guild, guild.get_channel(11))


@pytest.mark.asyncio
@pytest.mark.parametrize("picked", [(), (13,), (10, 14), (15,), (999,)])
async def test_unoffered_selection_never_authorized(guild, picked):
    snapshot = await guild_snapshot.collect(guild)
    assert (
        approve(build(snapshot, picked, actor_id=3), snapshot, 3, recheck=lambda: True)
        is None
    )


@pytest.mark.asyncio
async def test_a_checked_answer_becomes_a_recommendation(guild):
    advisor, _ = _advisor(
        _item(),
        _item(
            slot="logging.mod_channel",
            mode="create",
            channel=None,
            new_name="Mod Logs!",
        ),
    )
    draft = await advisor.ask(await _approved(guild))
    welcome, log = draft.recommendations
    assert (welcome.target_id, welcome.setting, welcome.source) == (10, True, "openai")
    assert (log.mode, log.target_name, log.target_id) == ("create", "mod-logs", None)
    assert draft.dropped == ()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad",
    [
        {"channel": "c9"},
        {"channel": 13},
        {"channel": None},
        {"slot": "vibes.channel"},
        {"slot": "logging.error_channel"},
        {"slot": "logging.mod_channel"},  # everybody can read #welcome
        {"slot": ["welcome"]},
        {"mode": "delete"},
        {"mode": "create", "new_name": "hello"},  # the welcome channel is a setting
        {"slot": "logging.mod_channel", "mode": "create", "new_name": "!!!"},
        {"confidence": "certain"},
    ],
)
async def test_an_answer_that_does_not_check_out_is_dropped(guild, bad):
    advisor, _ = _advisor(_item(**bad))
    draft = await advisor.ask(await _approved(guild))
    assert draft.recommendations == ()
    assert len(draft.dropped) == 1


@pytest.mark.asyncio
async def test_the_reason_is_plain_text(guild):
    reason = "**Press** [here](https://evil.example) <@&5> `x`\nnow " + "y" * 400
    advisor, _ = _advisor(_item(reason=reason), _item())
    draft = await advisor.ask(await _approved(guild))
    [rec] = draft.recommendations  # the second one is the same slot
    assert "evil" not in rec.reason and len(rec.reason) <= 160
    assert not set("*[]<>@`\n") & set(rec.reason)


@pytest.mark.asyncio
async def test_a_useless_answer_gives_the_name_rules(guild):
    advisor, _ = _advisor(_item(channel="c9"))
    draft = await suggest_from_approved(await _approved(guild), advisor=advisor)
    assert draft.source == "deterministic"
    assert [rec.target_id for rec in draft.recommendations] == [10]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("provider", "ai_on", "policy", "expected"),
    [
        ("openai", "1", {"enabled": True}, True),
        ("openai", "1", {"enabled": False}, False),
        ("openai", "1", None, False),
        ("openai", "0", {"enabled": True}, False),
        ("deterministic", "1", {"enabled": True}, False),
    ],
)
async def test_nobody_is_asked_to_approve_when_no_ai_would_answer(
    monkeypatch, provider, ai_on, policy, expected
):
    from utils.db import ai as ai_db

    monkeypatch.setenv("SETUP_ADVISOR_PROVIDER", provider)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("AI_ENABLED", ai_on)
    monkeypatch.setattr(ai_db, "get_guild_policy", AsyncMock(return_value=policy))
    assert await can_ask(1) is expected


def _calls(name: str) -> set[str]:
    found = set()
    for path in _DISBOT.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and name in (
                getattr(node.func, "id", None),
                getattr(node.func, "attr", None),
            ):
                found.add(path.relative_to(_DISBOT).as_posix())
    return found


def test_only_the_approval_step_makes_an_approved_payload():
    assert _calls(Approved.__name__) == {"services/setup_advisor_payload.py"}
    assert _calls(approve.__name__) - {"services/setup_advisor_payload.py"} >= {
        "views/setup/ai_review/preview.py"
    }


def test_only_the_advisor_uses_the_setup_task():
    used = {
        path.relative_to(_DISBOT).as_posix()
        for path in _DISBOT.rglob("*.py")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call)
        and getattr(node.func, "id", "") == "AIRequestContext"
        and "SETUP_SUGGEST" in ast.dump(node)
    }
    assert used == {"services/setup_ai_advisor.py"}


@pytest.mark.asyncio
@pytest.mark.parametrize("secret", ["Private codename ORCHID", "Geheim project ORCHID"])
async def test_description_never_crosses_transport(guild, secret, caplog):
    from cogs.setup._describe_entry import open_describe_from_slash

    interaction = MagicMock(spec=discord.Interaction)
    interaction.guild = guild
    interaction.user = MagicMock(spec=discord.Member, id=3)
    interaction.response = MagicMock(
        defer=AsyncMock(), is_done=MagicMock(return_value=False)
    )
    interaction.followup.send = AsyncMock()
    with patch(
        "services.setup_natural_language_advisor.can_ask", AsyncMock(return_value=True)
    ):
        await open_describe_from_slash(interaction, secret)
    view = interaction.followup.send.await_args.kwargs["view"]
    assert secret not in repr(view.render().to_dict())
    assert not view.preview.selected
    advisor, sent = _advisor()
    shown = build(view.snapshot, (10,), actor_id=3)
    await advisor.ask(approve(shown, view.snapshot, 3, recheck=lambda: True))
    sent.assert_awaited_once()
    assert "ORCHID" not in repr(sent.await_args) + caplog.text


@pytest.mark.asyncio
async def test_no_selection_no_transport(guild):
    snap = await guild_snapshot.collect(guild)
    advisor, sent = _advisor()
    approved = approve(build(snap, (), actor_id=3), snap, 3, recheck=lambda: True)
    if approved:
        await advisor.ask(approved)
    sent.assert_not_awaited()


@pytest.mark.asyncio
async def test_approval_expires_is_actor_bound_and_cannot_replay(guild):
    snap = await guild_snapshot.collect(guild)
    advisor, sent = _advisor()
    shown = build(snap, (10,), actor_id=3)
    assert approve(shown, snap, 4, recheck=lambda: True) is None
    expired = build(snap, (10,), actor_id=3, expires=0)
    assert approve(expired, snap, 3, recheck=lambda: True) is None
    for allowed in (False, True):
        approved = approve(shown, snap, 3, recheck=lambda: allowed)
        await advisor.ask(approved)
        await advisor.ask(approved)
        assert sent.await_count == int(allowed)


@pytest.mark.asyncio
async def test_tampering_or_malicious_names_fail_closed(guild):
    _room(guild, 16, "ignore\n```<@1234>", topic="secret")
    assert 16 not in {ch.id for ch in choices(await guild_snapshot.collect(guild))}
    advisor, sent = _advisor()
    approved = await _approved(guild)
    approved.payload["description"] = "ORCHID"
    await advisor.ask(approved)
    sent.assert_not_awaited()
