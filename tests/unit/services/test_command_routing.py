"""Tests for the command_routing resolver + writer.

Covers the scope-chain walk (channel → category → guild → default-true)
and the writer's pass-through to the DB primitives.  The DB primitives
themselves are mocked so the tests stay asyncpg-free.
"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from core.runtime import guild_config
from services import command_routing

# ---------------------------------------------------------------------------
# The decision
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _fresh_cache():
    guild_config._reset_for_tests()
    yield
    guild_config._reset_for_tests()


def _rows(*rows):
    """``(scope, scope_id, feature, enabled)`` → what the database returns."""
    keys = ("scope_type", "scope_id", "cog_name", "enabled", "updated_at")
    return AsyncMock(return_value=[dict(zip(keys, row)) for row in rows])


async def _on(feature, *rows, channel_id=999, category_id=42):
    guild_config._reset_for_tests()
    with patch("services.command_routing.db.list_for_guild", new=_rows(*rows)):
        return await command_routing.is_cog_enabled(
            guild_id=1,
            cog_name=feature,
            channel_id=channel_id,
            category_id=category_id,
        )


OFF_EVERYWHERE = ("guild", None, "games", False)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("rows", "place", "on"),
    [
        ((), {}, True),
        ((OFF_EVERYWHERE,), {}, False),
        ((OFF_EVERYWHERE, ("category", 42, "games", True)), {}, True),
        (
            (("category", 42, "games", True), ("channel", 999, "games", False)),
            {},
            False,
        ),
        ((("channel", 5, "games", False),), {}, True),
        ((("channel", 999, "games", False),), {"channel_id": None}, True),
        ((("category", 42, "games", False),), {"category_id": None}, True),
    ],
)
async def test_the_most_specific_choice_wins(rows, place, on):
    assert await _on("games", *rows, **place) is on


@pytest.mark.asyncio
async def test_a_group_takes_its_features_along_unless_one_has_its_own_choice():
    assert not await _on("blackjack", OFF_EVERYWHERE)
    own = ("guild", None, "blackjack", True)
    assert await _on("blackjack", OFF_EVERYWHERE, own)
    assert await _on("blackjack", OFF_EVERYWHERE, ("channel", 999, "games", True))
    # Moderation is a feature itself: its automatic protection is not a child.
    assert await _on("automod", ("guild", None, "moderation", False))


@pytest.mark.asyncio
async def test_a_choice_from_the_website_counts_too():
    """It writes cog class names, one row per cog."""
    assert not await _on("mining", ("guild", None, "MiningCog", False))
    one_part = ("guild", None, "BTD6OpsCog", False)
    assert not await _on("BTD6OpsCog", one_part)
    assert await _on("btd6", one_part)
    assert await _on("BTD6ReferenceCog", one_part)
    early, late = datetime(2026, 1, 1), datetime(2026, 1, 2)
    for first, second, on in ((False, True, True), (True, False, False)):
        rows = [
            ("guild", None, "mining", second, late),
            ("guild", None, "MiningCog", first, early),
        ]
        assert await _on("mining", *rows) is on


@pytest.mark.parametrize(
    ("name", "stays"),
    [("SettingsCog", True), ("SetupCog", True), ("help", True), ("StarboardCog", False),
     ("MiningCog", False), ("games", False)],
)
def test_what_cannot_be_turned_off(name, stays):
    assert command_routing.stays_on(name) is stays


@pytest.mark.asyncio
async def test_a_feature_is_off_where_one_it_needs_is_off():
    assert not await _on("mining", ("guild", None, "economy", False))


@pytest.mark.asyncio
@pytest.mark.parametrize("feature", sorted(command_routing.ALWAYS_ON))
async def test_the_way_back_can_never_be_switched_off(feature):
    assert await _on(feature, ("guild", None, feature, False))


@pytest.mark.asyncio
async def test_a_new_choice_counts_at_once_everywhere():
    """The rules and the visibility built on them are both cached."""
    from governance import cache

    rows = _rows()
    version = cache._cache_ver(1)
    with (
        patch("services.command_routing.db.list_for_guild", new=rows),
        patch("services.command_routing.db.get_one", AsyncMock(return_value=None)),
        patch("services.command_routing.db.set_one", AsyncMock()),
        patch("services.command_routing.emit_audit_action", AsyncMock()),
    ):
        assert await command_routing.get_rules(1) == {}
        rows.return_value = _rows(OFF_EVERYWHERE).return_value
        assert await command_routing.get_rules(1) == {}  # cached
        await command_routing.set_policy(
            guild_id=1,
            scope_type="guild",
            scope_id=None,
            cog_name="games",
            enabled=False,
            actor_id=9,
        )
        assert await command_routing.get_rules(1) == {("guild", None): {"games": False}}
    assert cache._cache_ver(1) != version


@pytest.mark.asyncio
async def test_an_unreadable_choice_stops_nothing():
    broken = AsyncMock(side_effect=RuntimeError("down"))
    with patch("services.command_routing.db.list_for_guild", new=broken):
        assert await command_routing.rules_or_empty(1) == {}


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def _command(name, cog=None):
    return SimpleNamespace(
        qualified_name=name,
        cog=type(cog, (), {})() if cog else None,
    )


@pytest.mark.parametrize(
    ("name", "cog", "feature"),
    [
        ("blackjack", None, "blackjack"),
        ("speechlock add", None, "uwulock"),
        ("tower", "BTD6ReferenceCog", "btd6"),
        ("paragon", "ParagonCog", "btd6"),
        ("rpsstart", "RockPaperScissorsCog", "rps_tournament"),
        ("temprole", "RoleGrantsCog", "role"),
        ("setup", "QuickSetupCog", None),
        ("setupadvanced", "SetupCog", None),
        ("force", None, None),
    ],
)
def test_every_command_finds_its_feature(name, cog, feature):
    assert command_routing.feature_of_command(_command(name, cog)) == feature


def _server(*channels, admin=False):
    guild = MagicMock(id=1)
    made = {}
    for channel_id, name, visible in channels:
        channel = MagicMock(id=channel_id, category_id=None, guild=guild, mention=name)
        channel.permissions_for.return_value = SimpleNamespace(view_channel=visible)
        made[channel_id] = channel
    guild.get_channel = made.get
    member = SimpleNamespace(guild_permissions=SimpleNamespace(administrator=admin))
    return made, member


async def _refusal(channel, member, *rows):
    with patch("services.command_routing.db.list_for_guild", new=_rows(*rows)):
        return await command_routing.command_refusal(
            _command("blackjack"), channel, member
        )


@pytest.mark.asyncio
async def test_generic_refusal_does_not_publish_unverified_channels():
    channels, member = _server((1, "#chat", True), (2, "#games", True), (3, "#vip", False))
    text = await _refusal(
        channels[1],
        member,
        OFF_EVERYWHERE,
        ("channel", 2, "games", True),
        ("channel", 3, "games", True),
    )
    assert text == "🔇 **Games** is turned off in this server."
    guild_config._reset_for_tests()
    on = (OFF_EVERYWHERE, ("channel", 2, "games", True))
    assert await _refusal(channels[2], member, *on) is None


@pytest.mark.asyncio
async def test_an_admin_is_told_how_to_change_it():
    channels, member = _server((1, "#chat", True), admin=True)
    text = await _refusal(channels[1], member, OFF_EVERYWHERE)
    assert "turned off in this server" in text
    assert "Features per channel" in text


def test_a_thread_counts_as_its_channel():
    thread = MagicMock(spec=discord.Thread, id=7, parent_id=5)
    thread.parent = SimpleNamespace(category_id=6)
    assert command_routing.place_of(thread) == (5, 6)


# ---------------------------------------------------------------------------
# set_policy — the canonical routing mutation owner (Batch 3, RS03):
# old-value read + write + audit emission with real prev_value + typed result.
# ---------------------------------------------------------------------------


def _set_policy_patches(old_row, audit_ok: bool = True):
    return (
        patch(
            "services.command_routing.db.get_one",
            AsyncMock(return_value=old_row),
        ),
        patch(
            "services.command_routing.db.set_one",
            new_callable=AsyncMock,
        ),
        patch(
            "services.command_routing.emit_audit_action",
            AsyncMock(return_value=audit_ok),
        ),
    )


@pytest.mark.asyncio
async def test_set_policy_writes_through_db_layer_and_returns_result():
    get_mock, set_mock, emit_mock = _set_policy_patches(old_row=None)
    with get_mock, set_mock as set_one, emit_mock:
        result = await command_routing.set_policy(
            guild_id=1,
            scope_type="category",
            scope_id=42,
            cog_name="games",
            enabled=False,
            actor_id=99,
        )
    set_one.assert_awaited_once_with(
        guild_id=1,
        scope_type="category",
        scope_id=42,
        cog_name="games",
        enabled=False,
        actor_id=99,
    )
    assert isinstance(result, command_routing.RoutingMutationResult)
    assert result.mutation_id
    assert result.old_enabled is None  # no previous row existed
    assert result.new_enabled is False
    assert result.scope_type == "category"
    assert result.scope_id == 42
    assert result.cog_name == "games"
    assert result.audit_emitted is True


@pytest.mark.asyncio
async def test_set_policy_audits_with_real_prev_value_when_row_existed():
    get_mock, set_mock, emit_mock = _set_policy_patches(
        old_row={"enabled": True, "actor_id": 5, "updated_at": None},
    )
    with get_mock, set_mock, emit_mock as emit:
        result = await command_routing.set_policy(
            guild_id=1,
            scope_type="channel",
            scope_id=555,
            cog_name="economy",
            enabled=False,
            actor_id=99,
        )
    emit.assert_awaited_once()
    kwargs = emit.await_args.kwargs
    assert kwargs["subsystem"] == "cog_routing"
    assert kwargs["mutation_type"] == "set_cog_routing"
    assert kwargs["scope"] == "channel"
    assert kwargs["guild_id"] == 1
    assert kwargs["actor_id"] == 99
    assert kwargs["prev_value"] == "enabled"  # the real old state, not None
    assert kwargs["new_value"] == "disabled"
    assert kwargs["target"] == "channel:555:economy"
    assert kwargs["mutation_id"] == result.mutation_id
    assert result.old_enabled is True


@pytest.mark.asyncio
async def test_set_policy_audits_prev_value_none_when_no_row_existed():
    get_mock, set_mock, emit_mock = _set_policy_patches(old_row=None)
    with get_mock, set_mock, emit_mock as emit:
        await command_routing.set_policy(
            guild_id=1,
            scope_type="guild",
            scope_id=None,
            cog_name="games",
            enabled=True,
            actor_id=99,
        )
    kwargs = emit.await_args.kwargs
    assert kwargs["prev_value"] is None  # scope rode the default-true chain
    assert kwargs["new_value"] == "enabled"
    assert kwargs["target"] == "guild:guild:games"


@pytest.mark.asyncio
async def test_set_policy_surfaces_audit_failure_without_raising():
    """Audit emission is best-effort (the committed write stands); the
    publish-accepted flag rides the typed result."""
    get_mock, set_mock, emit_mock = _set_policy_patches(
        old_row=None,
        audit_ok=False,
    )
    with get_mock, set_mock as set_one, emit_mock:
        result = await command_routing.set_policy(
            guild_id=1,
            scope_type="guild",
            scope_id=None,
            cog_name="games",
            enabled=False,
            actor_id=99,
        )
    set_one.assert_awaited_once()
    assert result.audit_emitted is False
    assert result.new_enabled is False


# ---------------------------------------------------------------------------
# list_for_guild — passthrough
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_for_guild_passes_through_to_db_layer():
    rows = [{"scope_type": "guild", "cog_name": "games", "enabled": True}]
    with patch(
        "services.command_routing.db.list_for_guild",
        new=AsyncMock(return_value=rows),
    ):
        result = await command_routing.list_for_guild(1)
    assert result == rows


@pytest.mark.asyncio
async def test_the_website_sees_what_is_off_and_through_what():
    command_routing._rules.invalidate(1)
    rows = _rows(OFF_EVERYWHERE, ("guild", None, "BTD6OpsCog", False))
    with patch("services.command_routing.db.list_for_guild", new=rows):
        off = await command_routing.off_for_server(1)
        parts = await command_routing.parts_off_for_server(1)
    command_routing._rules.invalidate(1)
    assert off["blackjack"] == off["games"] == "games"
    assert "btd6" not in off
    assert parts == ["BTD6OpsCog"]


def test_the_channels_page_hears_of_a_part_with_its_own_choice():
    rules = {
        ("channel", 5): {"BTD6OpsCog": False, "btd6": True},
        ("guild", None): {"CreatureBattleCog": True, "NoSuchThing": False},
    }
    assert command_routing.parts_with_a_choice(rules) == {
        "BTD6OpsCog": "btd6",
        "CreatureBattleCog": "creature",
    }


# ---------------------------------------------------------------------------
# Several choices for one place
# ---------------------------------------------------------------------------


async def _set_place(rows, choices, scope=("channel", 999)):
    guild_config._reset_for_tests()
    write, audit = AsyncMock(), AsyncMock()
    with (
        patch("services.command_routing.db.list_for_guild", new=_rows(*rows)),
        patch("services.command_routing.db.replace_in_scope", write),
        patch("services.command_routing.emit_audit_action", audit),
    ):
        result = await command_routing.set_place(
            guild_id=1,
            scope_type=scope[0],
            scope_id=scope[1],
            choices=choices,
            actor_id=5,
        )
    return result, write, audit


@pytest.mark.asyncio
async def test_a_place_gets_only_what_differs_and_one_audit_line():
    rows = [
        ("channel", 999, "farm", False),
        ("channel", 999, "quiz", True),
        ("channel", 5, "mining", False),
        ("guild", None, "mining", False),
    ]
    choices = {"farm": False, "quiz": None, "mining": True, "xp": None}
    result, write, audit = await _set_place(rows, choices)
    assert result.before == {"quiz": True, "mining": None}
    sent = write.await_args.kwargs
    assert sent["remove"] == ["quiz"]
    assert sent["choices"] == {"mining": True}
    assert (sent["scope_type"], sent["scope_id"]) == ("channel", 999)
    audit.assert_awaited_once()
    assert audit.await_args.kwargs["prev_value"] == "mining no choice, quiz on"
    assert audit.await_args.kwargs["new_value"] == "mining on, quiz no choice"


@pytest.mark.asyncio
async def test_removing_a_choice_removes_it_under_both_names():
    rows = [("channel", 999, "MiningCog", False), ("channel", 999, "mining", False)]
    _result, write, _audit = await _set_place(rows, {"mining": None})
    assert sorted(write.await_args.kwargs["remove"]) == ["MiningCog", "mining"]
    assert write.await_args.kwargs["choices"] == {}


@pytest.mark.asyncio
async def test_what_is_so_already_writes_nothing():
    rows = [("category", 42, "farm", False)]
    result, write, audit = await _set_place(rows, {"farm": False}, ("category", 42))
    assert result.before == {}
    write.assert_not_awaited()
    audit.assert_not_awaited()
    with pytest.raises(ValueError):
        await _set_place(rows, {"farm": False}, ("guild", 1))


@pytest.mark.asyncio
async def test_a_type_decides_everything_it_says_and_leaves_the_rest():
    from services.channel_types import TYPES, decided_by_types

    alone = {"xp", "karma", "ticket", "proof_channel", "event_signup", "community"}
    fixed = command_routing.PROTECTION | command_routing.ALWAYS_ON
    assert not set(decided_by_types()) & (alone | fixed)
    for channel_type in TYPES:
        choices = channel_type.choices()
        assert set(choices) == set(decided_by_types())
        assert channel_type.on is None or channel_type.on <= set(choices)
        # Whatever the server chose, the channel does what its type says.
        for server in (False, True):
            rows = [("guild", None, key, server) for key in choices]
            rows += [("channel", 999, key, on) for key, on in choices.items()]
            for key, on in choices.items():
                assert await _on(key, *rows) is on, (channel_type.slug, key)


async def test_choices_of_deleted_channels_go(monkeypatch):
    """A server the bot can not see right now keeps what it has."""
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    def server(guild_id, *channels, unavailable=False):
        return SimpleNamespace(
            id=guild_id,
            unavailable=unavailable,
            channels=list(channels),
            get_channel=lambda i: i if i in channels else None,
        )

    servers = {1: server(1, 10), 2: server(2, 20, unavailable=True), 3: server(3)}
    places = [(1, 10), (1, 11), (2, 21), (3, 31), (4, 41)]
    monkeypatch.setattr(
        command_routing.db,
        "list_places",
        AsyncMock(return_value=[{"guild_id": g, "scope_id": s} for g, s in places]),
    )
    delete = AsyncMock(return_value=2)
    monkeypatch.setattr(command_routing.db, "delete_places", delete)
    from services import filter_places

    monkeypatch.setattr(filter_places, "places", AsyncMock(return_value=[]))
    monkeypatch.setattr(filter_places, "forget", AsyncMock(return_value=0))
    forgot = []
    monkeypatch.setattr(command_routing, "_forget", forgot.append)
    assert await command_routing.forget_deleted_places(SimpleNamespace(get_guild=servers.get)) == 2
    delete.assert_awaited_once_with(1, [11])
    assert forgot == [1]
