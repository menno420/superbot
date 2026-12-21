"""Running setup again starts from what the server already has.

ChatGPT's third live test: the wizard offered new log channels, and "Save chat
logs to: none", on a server where both were already set up. Saving made a second
#mod-log / #server-log pair, and kept the hidden transcript channel in use.
"""

from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import asyncpg
import discord
import pytest
import pytest_asyncio

from services.server_logging_config import EventLoggingPolicy
from services.ticket_service import TicketConfig
from views.setup import essential_setup as es

# ruff: noqa: S101

LOG_STEP, DESK_STEP = 4, 6


def _channel(cid: int, kind=discord.ChannelType.text, *, public: bool = False):
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = cid
    channel.type = kind
    channel.mention = f"<#{cid}>"
    channel.permissions_for.return_value = discord.Permissions(
        view_channel=public, read_message_history=public
    )
    return channel


def _guild(*channels, roles=(), gid: int = 1):
    chans = {c.id: c for c in channels}
    return SimpleNamespace(
        id=gid, name="Test", default_role=MagicMock(name="@everyone"), me=None,
        get_channel=chans.get,
        get_role={r: SimpleNamespace(id=r) for r in roles}.get,
    )


def _flow(index: int, guild) -> es.EssentialFlow:
    flow = es.EssentialFlow(SimpleNamespace(id=99), guild)
    flow.index = index
    return flow


def _logging(policy: EventLoggingPolicy, **routes):
    async def resolve(_guild, kind):
        return routes.get(kind)

    return (
        patch("services.server_logging.resolve_log_channel", new=resolve),
        patch(
            "services.server_logging_config.load_policy",
            new=AsyncMock(return_value=policy),
        ),
    )


def _desk(**values):
    config = TicketConfig(**{
        "guild_id": 1, "enabled": True, "staff_role_id": None, "category_id": None,
        "log_channel_id": None, "panel_channel_id": None, "panel_message_id": None,
        "max_open_per_user": 1, "ping_staff_on_open": True, **values,
    })
    return patch("services.ticket_service.get_config", new=AsyncMock(return_value=config))


def _defaults(view, item_cls) -> list[int]:
    items = [i for i in view.children if isinstance(i, item_cls)]
    return [d.id for i in items for d in i.default_values]


def _fields(view) -> dict[str, str]:
    return {f.name: f.value for f in view.render().fields}


# ---------------------------------------------------------------- log channels


@pytest.mark.asyncio
async def test_log_step_starts_from_the_channels_in_use():
    mod, server = _channel(11), _channel(12)
    policy = EventLoggingPolicy(enabled=True, messages_enabled=True)
    routes, load = _logging(policy, mod=mod, events=server)
    with routes, load:
        view = await _flow(LOG_STEP, _guild(mod, server)).prepared_view()
    assert (view.mod_channel_id, view.activity_channel_id) == (11, 12)
    assert view.activity == {"messages_enabled"}  # what is on, not our suggestion
    assert _defaults(view, es._LogChannelPicker) == [11, 12]
    shown = _fields(view)
    assert shown["Moderation log"] == "<#11>"
    assert "<#12>" in shown["Activity log"] and "Message edits" in shown["Activity log"]
    assert "already on" in view.render().description


@pytest.mark.asyncio
async def test_saving_an_untouched_log_step_makes_no_new_channels():
    mod, server = _channel(11), _channel(12)
    policy = EventLoggingPolicy(enabled=True, members_enabled=True)
    routes, load = _logging(policy, mod=mod, events=server)
    with routes, load:
        view = await _flow(LOG_STEP, _guild(mod, server)).prepared_view()
    view._create_channel = AsyncMock()
    view._set, view._bind, view.complete = AsyncMock(), AsyncMock(), AsyncMock()
    interaction = MagicMock()
    interaction.response.is_done = MagicMock(return_value=False)
    interaction.response.defer = AsyncMock()
    await view.apply(interaction)
    view._create_channel.assert_not_awaited()
    assert {c.args for c in view._bind.await_args_list} == {
        ("mod_channel", 11), ("events_channel", 12),
    }


@pytest.mark.asyncio
async def test_a_new_server_still_gets_the_suggested_defaults():
    routes, load = _logging(EventLoggingPolicy())
    with routes, load:
        view = await _flow(LOG_STEP, _guild()).prepared_view()
    assert view.mod_channel_id is None and view.activity_channel_id is None
    assert view.activity == es._DEFAULT_ACTIVITY
    assert "#mod-log" in _fields(view)["Moderation log"]
    assert "already on" not in view.render().description


@pytest.mark.asyncio
async def test_an_announcement_channel_is_named_but_not_preselected():
    """The picker only offers text channels; Discord could refuse the default."""
    news = _channel(11, discord.ChannelType.news)
    routes, load = _logging(EventLoggingPolicy(enabled=True), mod=news)
    with routes, load:
        view = await _flow(LOG_STEP, _guild(news)).prepared_view()
    assert _fields(view)["Moderation log"] == "<#11>"
    assert _defaults(view, es._LogChannelPicker) == []


@pytest.mark.asyncio
async def test_a_failed_read_still_shows_the_step():
    routes, _ = _logging(EventLoggingPolicy())
    broken = patch(
        "services.server_logging_config.load_policy",
        new=AsyncMock(side_effect=OSError("db down")),
    )
    with routes, broken:
        view = await _flow(LOG_STEP, _guild()).prepared_view()
    assert isinstance(view, es.LogChannelStep)
    assert view.activity == es._DEFAULT_ACTIVITY


# ---------------------------------------------------------------- help desk


@pytest.mark.asyncio
async def test_help_desk_shows_the_saved_team_and_transcript_channel():
    logs = _channel(21)
    with _desk(staff_role_id=31, log_channel_id=21):
        view = await _flow(DESK_STEP, _guild(logs, roles=(31,))).prepared_view()
    assert _fields(view) == {
        "Who answers requests": "<@&31>",
        "Save chat logs to": "<#21>",
    }
    assert _defaults(view, es._StaffRoleSelect) == [31]
    assert _defaults(view, es._TranscriptChannelSelect) == [21]
    assert "already on" in view.render().description


@pytest.mark.asyncio
async def test_the_saved_team_beats_the_moderator_role_from_step_three():
    flow = _flow(DESK_STEP, _guild(roles=(31, 40)))
    flow.staff_role_id = 40
    with _desk(staff_role_id=31):
        view = await flow.prepared_view()
    assert view.staff_role_id == 31
    assert "from earlier" not in view.render().description


@pytest.mark.asyncio
async def test_a_deleted_team_or_channel_is_not_shown():
    flow = _flow(DESK_STEP, _guild(roles=(40,)))
    flow.staff_role_id = 40
    with _desk(staff_role_id=31, log_channel_id=21):
        view = await flow.prepared_view()
    assert view.staff_role_id == 40 and view.log_channel_id is None
    assert "from earlier" in view.render().description


@pytest.mark.asyncio
async def test_a_switched_off_help_desk_is_not_called_on():
    with _desk(enabled=False, staff_role_id=31):
        view = await _flow(DESK_STEP, _guild(roles=(31,))).prepared_view()
    text = view.render().description
    assert "already on" not in text and "turn the help desk on" in text


@pytest.mark.asyncio
async def test_keeping_a_public_transcript_channel_asks_first():
    """It used to stay in use while the step said "none"."""
    logs = _channel(21, public=True)
    with _desk(staff_role_id=31, log_channel_id=21):
        view = await _flow(DESK_STEP, _guild(logs, roles=(31,))).prepared_view()
    interaction = MagicMock()
    interaction.response.edit_message = AsyncMock()
    with patch("services.ticket_mutation.update_config", new=AsyncMock()) as save:
        await view.apply(interaction)
    save.assert_not_awaited()
    interaction.response.edit_message.assert_awaited_once()


@pytest.mark.asyncio
async def test_moving_to_a_step_fills_it_in():
    logs = _channel(21)
    flow = _flow(DESK_STEP - 1, _guild(logs, roles=(31,)))
    interaction = MagicMock()
    with (
        _desk(staff_role_id=31, log_channel_id=21),
        patch.object(es, "safe_edit", new=AsyncMock()) as edit,
        patch.object(flow, "persist_progress", new=AsyncMock()),
    ):
        await flow.current_view().skip(interaction)
    assert edit.await_args.kwargs["view"].log_channel_id == 21


# ---------------------------------------------------------------- real Postgres

GUILD = 9_215_000_000_000_000_043


@pytest_asyncio.fixture
async def pg():
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL unset — real-Postgres integration test skipped (CI)")
    from utils.db import pool

    try:
        await pool.init()
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"Postgres unreachable ({type(exc).__name__}) — skipped")
    try:
        yield pool
    finally:
        await pool.execute("DELETE FROM ticket_config WHERE guild_id=$1", (GUILD,))
        await pool.close()


@pytest.mark.asyncio
async def test_the_stored_help_desk_is_read_back(pg):
    from utils.db import tickets

    await tickets.ticket_upsert_config(GUILD, staff_role_id=31, log_channel_id=21)
    guild = _guild(_channel(21), roles=(31,), gid=GUILD)
    view = await _flow(DESK_STEP, guild).prepared_view()
    assert (view.staff_role_id, view.log_channel_id) == (31, 21)
