"""Choosing the channel a feature posts in, from outside Discord."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from core.runtime.subsystem_schema import BindingKind
from services import channel_slots
from services.channel_slots import ChannelSlotError

GUILD_ID = 111
#: Declared by the bot, but for the people who run it.
NOT_FOR_OWNERS = {
    ("ai", "audit_log_channel"),
    ("btd6", "strategy_submission_channel"),
    ("btd6", "version_announce_channel"),
    *(
        ("logging", f"{kind}_channel")
        for kind in ("debug", "info", "warning", "error", "audit")
    ),
}


@pytest.fixture(autouse=True)
def _schemas():
    import importlib
    from pathlib import Path

    for file in Path("disbot/cogs").glob("*/schemas.py"):
        module = importlib.import_module(f"cogs.{file.parent.name}.schemas")
        if hasattr(module, "register_schemas"):
            try:
                module.register_schemas()
            except ValueError:
                pass


def test_every_channel_of_the_bot_is_offered_or_left_out_on_purpose():
    from core.runtime.subsystem_schema import all_schemas

    declared = {
        (key, b.name)
        for key, schema in all_schemas().items()
        for b in schema.bindings
        if b.kind is BindingKind.CHANNEL
    }
    assert set(channel_slots.SLOTS) | NOT_FOR_OWNERS == declared


def _binding(monkeypatch, target_id=None, touched=False):
    when = datetime.now(timezone.utc) if touched else None
    monkeypatch.setattr(
        "core.runtime.bindings.get_binding",
        AsyncMock(
            return_value=SimpleNamespace(target_id=target_id, last_updated_at=when)
        ),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("target", "touched", "shown"),
    [(5, True, "5"), (None, False, "77"), (None, True, "")],
)
async def test_an_older_choice_shows_until_it_is_emptied(
    monkeypatch, target, touched, shown
):
    _binding(monkeypatch, target, touched)
    monkeypatch.setattr("utils.db.get_setting", AsyncMock(return_value="77"))
    assert await channel_slots._chosen(GUILD_ID, "logging", "mod_channel") == shown


def _place(*, everyone=False, posts=True):
    """A server with one text channel, and who can see and write in it."""
    channel = MagicMock(spec=discord.TextChannel)
    channel.id, channel.name = 9, "staff-log"
    everybody = SimpleNamespace(id=GUILD_ID)
    rights = SimpleNamespace(
        administrator=False,
        view_channel=True,
        send_messages=posts,
        embed_links=True,
    )
    me = SimpleNamespace(id=1, guild_permissions=rights)
    channel.permissions_for = lambda who: (
        rights if who is me else SimpleNamespace(view_channel=everyone)
    )
    channel.overwrites_for = lambda _who: SimpleNamespace(
        view_channel=None if everyone else False,
    )
    channel.overwrites = {}
    guild = SimpleNamespace(
        id=GUILD_ID,
        me=me,
        owner_id=2,
        default_role=everybody,
        unavailable=False,
        get_channel=lambda wanted: channel if wanted == 9 else None,
    )
    channel.guild = guild
    return guild


@pytest.fixture
def saved(monkeypatch):
    pipeline = SimpleNamespace(set_binding=AsyncMock(), clear_binding=AsyncMock())
    monkeypatch.setattr(
        "services.binding_mutation.BindingMutationPipeline", lambda: pipeline
    )
    monkeypatch.setattr(
        "services.server_logging.log_staff_roles", AsyncMock(return_value=[])
    )
    return pipeline


@pytest.mark.asyncio
async def test_a_private_channel_is_saved_through_the_pipeline(saved):
    guild, member = _place(), SimpleNamespace(id=2)
    await channel_slots.choose(guild, "logging", "mod_channel", 9, member)
    saved.set_binding.assert_awaited_once_with(
        guild, "logging", "mod_channel", BindingKind.CHANNEL, 9, member
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("place", "feature", "slot", "channel", "words"),
    [
        ({"everyone": True}, "logging", "mod_channel", 9, "only your staff"),
        ({"posts": False}, "logging", "mod_channel", 9, "can not post in #staff-log"),
        ({"posts": False}, "xp", "announce_channel", 9, "can not post in #staff-log"),
        ({}, "logging", "mod_channel", 10, "still there"),
        ({}, "logging", "error_channel", 9, "can not be chosen here"),
        ({}, "nothing", "mod_channel", 9, "can not be chosen here"),
    ],
)
async def test_what_can_not_work_is_refused_before_saving(
    saved, place, feature, slot, channel, words
):
    with pytest.raises(ChannelSlotError, match=words):
        await channel_slots.choose(
            _place(**place), feature, slot, channel, SimpleNamespace(id=2)
        )
    saved.set_binding.assert_not_awaited()


@pytest.mark.asyncio
async def test_level_ups_may_go_to_a_channel_everyone_reads(saved):
    guild = _place(everyone=True)
    await channel_slots.choose(
        guild, "xp", "announce_channel", 9, SimpleNamespace(id=2)
    )
    saved.set_binding.assert_awaited_once()


@pytest.mark.asyncio
async def test_emptying_never_brings_an_older_choice_back(saved, monkeypatch):
    monkeypatch.setattr("utils.db.get_setting", AsyncMock(return_value="77"))
    args = (_place(), "xp", "announce_channel", None, SimpleNamespace(id=2))
    with pytest.raises(ChannelSlotError, match="only be replaced"):
        await channel_slots.choose(*args)
    saved.clear_binding.assert_not_awaited()
    monkeypatch.setattr("utils.db.get_setting", AsyncMock(return_value=""))
    await channel_slots.choose(*args)
    saved.clear_binding.assert_awaited_once()


@pytest.mark.asyncio
async def test_public_economy_log_refused_in_both_editors(saved):
    from cogs.economy_cog import EconomyCog

    guild = _place(everyone=True)
    ctx = SimpleNamespace(guild=guild, author=SimpleNamespace(id=2), send=AsyncMock())
    await EconomyCog.setlogchannel.callback(EconomyCog(None), ctx, guild.get_channel(9))
    saved.set_binding.assert_not_awaited()
    assert "staff" in ctx.send.await_args.args[0]
    with pytest.raises(ChannelSlotError, match="only your staff"):
        await channel_slots.choose(guild, "economy", "log_channel", 9, ctx.author)
    saved.set_binding.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["binding", "fallback"])
async def test_coins_log_rechecks_each_receipt(monkeypatch, saved, source):
    from cogs.economy_cog import post_log_embed

    guild = _place()
    bot = SimpleNamespace(get_guild=lambda _: guild)
    log = guild.get_channel(9)
    log.send = AsyncMock()
    choice = AsyncMock(return_value=SimpleNamespace(value=9, source=source))
    monkeypatch.setattr(
        "core.runtime.config_arbitration.get_economy_log_channel", choice
    )
    _binding(monkeypatch)
    private = discord.Embed(title="Work")
    await post_log_embed(bot, guild.id, private)
    log.send.assert_awaited_once_with(embed=private)
    guest = MagicMock(spec=discord.Member)
    guest.id = 42
    guest.guild_permissions = discord.Permissions.none()
    log.overwrites[guest] = discord.PermissionOverwrite(view_channel=True)
    await post_log_embed(bot, guild.id, private)
    assert log.send.await_count == 1
    log.overwrites.clear()
    await post_log_embed(bot, guild.id, private)
    assert log.send.await_count == 2
    log.permissions_for = lambda _: SimpleNamespace(
        view_channel=True, send_messages=True, embed_links=True
    )
    await post_log_embed(bot, guild.id, private)
    assert log.send.await_count == 2
    choice.side_effect = RuntimeError("binding store unavailable")
    await post_log_embed(bot, guild.id, private)
    assert log.send.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["public", "cleared", "deleted", "ambiguous", "ok"])
async def test_log_adoption_requires_unique_private_first_choice(
    monkeypatch, saved, reason
):
    from cogs.economy_cog import EconomyCog

    guild = _place(everyone=reason == "public")
    channel = guild.get_channel(9)
    channel.name = "economy-log"
    guild.text_channels = [channel]
    if reason == "ambiguous":
        guild.text_channels.append(SimpleNamespace(name=channel.name))
    _binding(monkeypatch, touched=reason == "cleared")
    choice = SimpleNamespace(value=30 if reason == "deleted" else None)
    monkeypatch.setattr(
        "core.runtime.config_arbitration.get_economy_log_channel",
        AsyncMock(side_effect=[RuntimeError(), choice]),
    )
    cog = EconomyCog(SimpleNamespace(guilds=[SimpleNamespace(id=25), guild]))
    await cog.on_ready()
    if reason == "ok":
        saved.set_binding.assert_awaited_once_with(
            guild,
            "economy",
            "log_channel",
            BindingKind.CHANNEL,
            9,
            None,
            actor_type="system",
            only_if_absent=True,
        )
    else:
        saved.set_binding.assert_not_awaited()


@pytest.mark.asyncio
async def test_stale_log_cannot_reactivate_an_older_choice(monkeypatch, saved):
    from services.server_logging import post_log_embed

    guild = _place()
    log = guild.get_channel(9)
    log.send = AsyncMock()
    choice = SimpleNamespace(value=9, source="fallback")
    monkeypatch.setattr(
        "core.runtime.config_arbitration.get_economy_log_channel",
        AsyncMock(return_value=choice),
    )
    for target in (None, 42):
        _binding(monkeypatch, target_id=target, touched=True)
        await post_log_embed(
            SimpleNamespace(get_guild=lambda _: guild),
            guild.id,
            discord.Embed(title="Work"),
        )
    log.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_staff_log_uses_current_moderator_role_not_retired_grant(monkeypatch):
    from services import server_logging

    guild = _place()
    old, current = MagicMock(spec=discord.Role), MagicMock(spec=discord.Role)
    old.id, current.id = 23, 24
    old.guild = current.guild = guild
    old.permissions = discord.Permissions.none()
    guild.get_role = {23: old, 24: current}.get
    monkeypatch.setattr("utils.db.get_setting", AsyncMock(return_value="23"))
    selected = AsyncMock(return_value=SimpleNamespace(value=24))
    monkeypatch.setattr("core.runtime.config_arbitration.get_moderator_tier_role", selected)
    channel = guild.get_channel(9)
    channel.overwrites[old] = discord.PermissionOverwrite(view_channel=True)
    assert not await server_logging._can_deliver(guild, channel)
    channel.overwrites = {current: discord.PermissionOverwrite(view_channel=True)}
    assert await server_logging._can_deliver(guild, channel)
    selected.side_effect = RuntimeError()
    assert not await server_logging._can_deliver(guild, channel)


@pytest.mark.asyncio
@pytest.mark.parametrize("new_target", [None, 42])
async def test_receipt_abandoned_when_staff_lookup_overlaps_a_change(monkeypatch, new_target):
    from services import server_logging

    guild = _place()
    log = guild.get_channel(9)
    log.send = AsyncMock()
    moderator = MagicMock(spec=discord.Role)
    moderator.id = 24
    moderator.guild = guild
    moderator.permissions = discord.Permissions.none()
    log.overwrites[moderator] = discord.PermissionOverwrite(view_channel=True)
    choice = AsyncMock(return_value=SimpleNamespace(value=9, source="binding"))

    async def delayed_roles(guild):
        choice.return_value = SimpleNamespace(value=new_target, source="binding")
        return [moderator]

    monkeypatch.setattr("core.runtime.config_arbitration.get_economy_log_channel", choice)
    monkeypatch.setattr(server_logging, "log_staff_roles", delayed_roles)
    await server_logging.post_log_embed(
        SimpleNamespace(get_guild=lambda _: guild), guild.id, discord.Embed(title="Work")
    )
    log.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_first_explicit_clear_disables_automatic_adoption(monkeypatch):
    from core.runtime.bindings import BindingValue
    from services import binding_mutation as mutation

    guild = _place()
    slot = BindingValue(guild.id, "economy", "log_channel", BindingKind.CHANNEL)
    monkeypatch.setattr(mutation, "get_binding", AsyncMock(return_value=slot))
    clear = AsyncMock()
    monkeypatch.setattr(mutation.bindings_db, "clear_with_audit", clear)
    monkeypatch.setattr(mutation, "emit_audit_action", AsyncMock())
    pipeline = mutation.BindingMutationPipeline()
    monkeypatch.setattr(pipeline, "_emit_event", AsyncMock())
    monkeypatch.setattr(pipeline, "_validate_authority", AsyncMock())
    await pipeline.clear_binding(
        guild, "economy", "log_channel", BindingKind.CHANNEL, SimpleNamespace(id=2)
    )
    clear.assert_awaited_once()
