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

from services.automod_config import AutomodPolicy
from services.server_logging_config import EventLoggingPolicy
from services.ticket_service import TicketConfig
from services.welcome_config import WelcomePolicy
from utils.guild_config_accessors import CommandAccessPolicySnapshot
from views.setup import essential_setup as es

# ruff: noqa: S101

TYPE_STEP, GREET_STEP, MODS_STEP, SPAM_STEP = 0, 1, 2, 3
LOG_STEP, REWARD_STEP, DESK_STEP, COMMANDS_STEP = 4, 5, 6, 7


def _channel(cid: int, kind=discord.ChannelType.text, *, public: bool = False):
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = cid
    channel.type = kind
    channel.mention = f"<#{cid}>"
    channel.overwrites_for.return_value = discord.PermissionOverwrite(view_channel=public)
    channel.overwrites = {}
    return channel


def _guild(*channels, roles=(), gid: int = 1):
    chans = {c.id: c for c in channels}
    permissions = discord.Permissions(
        view_channel=True, send_messages=True, embed_links=True,
        read_message_history=True, attach_files=True, manage_channels=True,
        manage_roles=True, manage_messages=True,
    )
    guild = SimpleNamespace(
        id=gid, name="Test", owner_id=99, default_role=MagicMock(name="@everyone"),
        me=SimpleNamespace(id=75, guild_permissions=permissions),
        get_channel=chans.get, text_channels=list(channels),
    )
    guild.get_role = {r: SimpleNamespace(id=r, guild=guild) for r in roles}.get
    for channel in channels:
        channel.guild = guild
        public = channel.overwrites_for(guild.default_role).view_channel
        channel.permissions_for.side_effect = lambda target, visible=public: (
            permissions
            if target is guild.me
            else discord.Permissions(view_channel=visible, read_message_history=visible)
        )
    return guild


def _flow(index: int, guild) -> es.EssentialFlow:
    flow = es.EssentialFlow(SimpleNamespace(id=99), guild)
    flow.index = index
    return flow


def _logging(policy: EventLoggingPolicy, **routes):
    async def resolve(_guild, kind):
        return routes.get(kind), kind not in routes

    return (
        patch("services.server_logging.resolve_log_route", new=resolve),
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
    with patch("services.server_logging.log_staff_roles", AsyncMock(return_value=[])):
        await view.apply(_reply())
    view._create_channel.assert_not_awaited()
    assert {c.args for c in view._bind.await_args_list} == {
        ("mod_channel", 11), ("events_channel", 12),
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("public", [False, True])
async def test_missing_or_public_saved_log_never_triggers_replacement_or_writes(public):
    mod = _channel(11, public=True) if public else None
    server = _channel(12)
    guild = _guild(*([mod] if mod else []), server)
    routes, load = _logging(
        EventLoggingPolicy(enabled=True, members_enabled=True), mod=mod, events=server,
    )
    with routes, load:
        view = await _flow(LOG_STEP, guild).prepared_view()
    assert _defaults(view, es._LogChannelPicker) == ([11, 12] if public else [12])
    assert view.activity_channel_id == 12
    view._create_channel, view._set, view._bind = AsyncMock(), AsyncMock(), AsyncMock()
    interaction = _reply()
    with patch("services.server_logging.log_staff_roles", AsyncMock(return_value=[])):
        await view.apply(interaction)
    view._create_channel.assert_not_awaited()
    view._set.assert_not_awaited()
    view._bind.assert_not_awaited()
    interaction.followup.send.assert_awaited_once()
    reply = interaction.followup.send.await_args.kwargs
    assert reply["ephemeral"] is True
    assert ("private" if public else "unavailable") in reply["content"].lower()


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
async def test_a_deleted_team_and_unavailable_transcript_are_not_preselected():
    flow = _flow(DESK_STEP, _guild(roles=(40,)))
    flow.staff_role_id = 40
    with _desk(staff_role_id=31, log_channel_id=21):
        view = await flow.prepared_view()
    assert view.staff_role_id == 40
    assert _defaults(view, es._StaffRoleSelect) == [40]
    assert "from earlier" in view.render().description
    assert view.log_channel_id == 21
    assert _defaults(view, es._TranscriptChannelSelect) == []
    assert not view.log_cleared
    with patch("services.ticket_mutation.update_config", new_callable=AsyncMock) as save:
        await view.apply(_reply())
    save.assert_not_awaited()

    # Only the explicit choice to stop logging may clear the saved binding.
    clear = next(item for item in view.children if isinstance(item, es._NoTranscriptButton))
    await clear.callback(_reply())
    view.complete = AsyncMock()
    with patch("services.ticket_mutation.update_config", new_callable=AsyncMock) as save:
        await view.apply(_reply())
    save.assert_awaited_once()
    assert save.await_args.kwargs["clear_log_channel"] is True
    assert save.await_args.kwargs["log_channel_id"] is None


@pytest.mark.asyncio
async def test_a_switched_off_help_desk_is_not_called_on():
    with _desk(enabled=False, staff_role_id=31):
        view = await _flow(DESK_STEP, _guild(roles=(31,))).prepared_view()
    text = view.render().description
    assert "already on" not in text and "turn the help desk on" in text


@pytest.mark.asyncio
async def test_keeping_a_public_transcript_channel_is_refused():
    """It used to stay in use while the step said "none"."""
    logs = _channel(21, public=True)
    with _desk(staff_role_id=31, log_channel_id=21):
        view = await _flow(DESK_STEP, _guild(logs, roles=(31,))).prepared_view()
    interaction = _reply()
    with patch("services.ticket_mutation.update_config", new=AsyncMock()) as save:
        await view.apply(interaction)
    save.assert_not_awaited()
    interaction.response.edit_message.assert_not_awaited()
    interaction.response.send_message.assert_awaited_once()
    reply = interaction.response.send_message.await_args.kwargs
    assert reply["ephemeral"] is True
    assert "private" in reply["content"].lower()
    assert "view" not in reply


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


# ---------------------------------------------------------------- other steps


def _reply():
    interaction = MagicMock()
    interaction.response.is_done.return_value = False
    interaction.response.defer = AsyncMock(
        side_effect=lambda **_: setattr(interaction.response.is_done, "return_value", True)
    )
    interaction.response.send_message = AsyncMock()
    interaction.response.edit_message = AsyncMock()
    interaction.followup.send = AsyncMock()
    interaction.original_response = AsyncMock()
    return interaction


@pytest.mark.asyncio
async def test_saving_untouched_command_channels_keeps_the_limit():
    """It opened on "Anywhere": pressing Save lifted the server's limit."""
    here, there = _channel(41), _channel(42)
    policy = CommandAccessPolicySnapshot("selected_channels", frozenset({42, 41, 43}))
    with patch(
        "services.command_access_service.get_policy_snapshot",
        new=AsyncMock(return_value=policy),
    ):
        view = await _flow(COMMANDS_STEP, _guild(here, there)).prepared_view()
    assert _defaults(view, es._CmdAccessChannelSelect) == [41, 42]  # 43 is deleted
    view.complete = AsyncMock()
    with patch("services.command_access_service.set_policy", new=AsyncMock()) as save:
        await view.apply(_reply())
    assert save.await_args.kwargs["mode"] == "selected_channels"
    assert save.await_args.kwargs["channel_ids"] == [41, 42]


@pytest.mark.asyncio
async def test_more_command_channels_than_a_picker_shows_are_all_kept():
    """The picker holds 25 at most; showing a part would drop the rest on a pick."""
    channels = [_channel(cid) for cid in range(100, 160)]
    policy = CommandAccessPolicySnapshot(
        "selected_channels", frozenset(c.id for c in channels)
    )
    with patch(
        "services.command_access_service.get_policy_snapshot",
        new=AsyncMock(return_value=policy),
    ):
        view = await _flow(COMMANDS_STEP, _guild(*channels)).prepared_view()
    assert _defaults(view, es._CmdAccessChannelSelect) == []
    assert len(view.channel_ids) == 60
    assert len(_fields(view)["Allowed channels"]) <= 1024


@pytest.mark.asyncio
@pytest.mark.parametrize("on", [True, False])
async def test_the_spam_step_shows_the_filters_that_are_on(on):
    """It opened with all four on, so Save switched the caps filter on again."""
    policy = AutomodPolicy(enabled=on, spam_enabled=True, invites_enabled=True)
    with patch("services.automod_config.load_policy", new=AsyncMock(return_value=policy)):
        view = await _flow(SPAM_STEP, _guild()).prepared_view()
    everything = {key for key, _label in es._SPAM_FILTERS}
    assert view.filters == ({"spam_enabled", "invites_enabled"} if on else everything)
    assert ("already on" in view.render().description) is on


@pytest.mark.asyncio
async def test_the_starter_set_step_says_it_keeps_choices():
    policy = AutomodPolicy(enabled=True)
    with patch("services.automod_config.load_policy", new=AsyncMock(return_value=policy)):
        view = await _flow(TYPE_STEP, _guild()).prepared_view()
    assert "stay as they are" in _fields(view)["Your server is already set up"]


@pytest.mark.asyncio
async def test_the_greeting_step_shows_the_saved_channel_and_role():
    policy = WelcomePolicy(enabled=True, channel_id=51, entry_role_id=52)
    guild = _guild(_channel(51, public=True), roles=(52,))
    guild.get_role(52).name = "Newcomers"
    with patch("services.welcome_config.load_policy", new=AsyncMock(return_value=policy)):
        view = await _flow(GREET_STEP, guild).prepared_view()
    assert _defaults(view, es._WelcomeChannelSelect) == [51]
    assert _defaults(view, es._EntryRoleSelect) == [52]

    # Un-picking the role takes it away; before, the stored one stayed.
    view.entry_role_id = None
    view.complete = AsyncMock()
    interaction = _reply()
    interaction.guild = guild
    actor = interaction.user = view.flow.author
    actor.guild = guild
    guild.get_member = {actor.id: actor}.get
    updated = WelcomePolicy(enabled=True, channel_id=51)
    save = AsyncMock(return_value=SimpleNamespace(event_emitted=True))
    with (
        patch("services.welcome_config.load_policy", AsyncMock(side_effect=[policy, updated])),
        patch("services.setup_session.resume_session", AsyncMock(return_value=None)),
        patch("services.settings_mutation.SettingsMutationPipeline.set_value", save),
    ):
        await view.apply(interaction)
    save.assert_awaited_once_with(guild, "welcome", "entry_role", "", actor, actor_type="user")
    view.complete.assert_awaited_once()


@pytest.mark.asyncio
async def test_hidden_saved_greeting_destination_is_not_disclosed():
    guild = _guild(_channel(51, public=False))
    policy = WelcomePolicy(enabled=True, channel_id=51)
    with patch("services.welcome_config.load_policy", AsyncMock(return_value=policy)):
        view = await _flow(GREET_STEP, guild).prepared_view()
    assert _defaults(view, es._WelcomeChannelSelect) == []
    assert "<#51>" not in str(view.render().to_dict())


@pytest.mark.asyncio
@pytest.mark.parametrize(("provenance", "shown"), [("legacy_kv", False), ("default", True)])
async def test_the_moderator_step_shows_the_saved_role_and_choice(provenance, shown):
    async def stored(_guild_id, _subsystem, name):
        if name == "moderator_role":
            return SimpleNamespace(value="61", provenance="legacy_kv")
        return SimpleNamespace(value=False, provenance=provenance)

    with patch("services.settings_resolution.resolve_setting", new=stored):
        view = await _flow(MODS_STEP, _guild(roles=(61,))).prepared_view()
    assert _defaults(view, es._ModRoleSelect) == [61]
    assert view.dm_on is shown  # a server that never chose gets our suggestion


@pytest.mark.asyncio
async def test_the_rewards_step_names_what_is_already_running():
    row = {
        "role_name": "Regular", "role_id": 71, "days_required": 30,
        "level_required": 25, "xp_auto_assign": True, "display_name": None,
    }
    with (
        patch("utils.db.roles.get_role_thresholds", new=AsyncMock(return_value=[row])),
        patch("services.xp_helpers._guild_xp_settings", new=AsyncMock(return_value=(5, 9, 90))),
    ):
        view = await _flow(REWARD_STEP, _guild(roles=(71,))).prepared_view()
    shown = _fields(view)
    assert shown["Role rewards you already have"] == "<@&71> at level 25 / 30 days"
    assert "5–9 XP" in shown["XP rate"]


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
