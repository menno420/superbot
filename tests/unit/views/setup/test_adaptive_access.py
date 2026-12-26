"""Setup access across real Discord permission bits, callbacks and wizard steps."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from core.runtime import usage
from services import setup_session
from services.setup_capabilities import Action, Status, assess, private_channel
from services.setup_review import DEFAULTS, FEATURES, review
from views.setup.access import AccessView, open_access
from views.setup.essential_setup import (
    EssentialFlow,
    LogChannelStep,
    RewardActivityStep,
)


@pytest.mark.asyncio
async def test_cleanup_rechecks_overrides_exemptions_and_viewer_privacy():
    from services.automod_config import AutomodPolicy
    from services.setup_review import cleanup_summary

    guild, private, viewer = environment(manage_messages=True)
    private.mention = "<#8>"
    public = MagicMock(spec=discord.TextChannel, id=12, guild=guild, mention="<#12>")
    public.permissions_for.return_value = discord.Permissions(view_channel=True)
    hidden = MagicMock(spec=discord.TextChannel, id=13, guild=guild, mention="<#13>")
    hidden.permissions_for.return_value = discord.Permissions.none()
    exempt = MagicMock(spec=discord.TextChannel, id=14, guild=guild)
    guild.text_channels.extend([public, hidden, exempt])
    policy = AutomodPolicy(enabled=True, spam_enabled=True, exempt_channel_ids=frozenset({14}))
    with patch("services.automod_config.load_policy", return_value=policy) as read:
        result = await cleanup_summary(guild, viewer)
        assert "1 of 3" in result and "1 exempt" in result
        assert "<#8>" in result and "<#12>" in result and "<#13>" not in result
        exempt.permissions_for.assert_not_called()
        private.permissions_for.return_value = discord.Permissions.none()
        assert "0 of 3" in await cleanup_summary(guild)
        public.permissions_for.side_effect = ValueError
        assert "Could not verify 1" in await cleanup_summary(guild)
        read.return_value = AutomodPolicy(enabled=False)
        assert "off" in await cleanup_summary(guild)
        read.side_effect = RuntimeError
        assert "Could not verify" in await cleanup_summary(guild)


def environment(**flags):
    perms = discord.Permissions(view_channel=True, send_messages=True, **flags)
    guild = SimpleNamespace(id=1, name="Test", owner_id=20, unavailable=False)
    guild.me = SimpleNamespace(
        id=10,
        guild=guild,
        guild_permissions=perms,
        top_role=SimpleNamespace(position=5, id=31),
    )
    channel = MagicMock(spec=discord.TextChannel, id=8, guild=guild)
    channel.permissions_for.return_value = perms
    guild.text_channels = [channel]
    guild.get_channel = {8: channel}.get
    member = MagicMock(spec=discord.Member, id=20, guild=guild)
    member.guild_permissions = discord.Permissions.none()
    return guild, channel, member


def click(user, channel, key=9000):
    it = MagicMock(
        spec=discord.Interaction,
        guild=user.guild,
        user=user,
        channel=channel,
        guild_id=user.guild.id,
        id=key,
    )
    it.response.is_done.side_effect = lambda: it.response.defer.await_count > 0
    it.response.defer = AsyncMock()
    it.response.send_message = AsyncMock()
    it.original_response = AsyncMock()
    it.followup.send = AsyncMock()
    it.followup.edit_message = AsyncMock()
    it.message.id = 42
    return it


@pytest.fixture(autouse=True)
def policy():
    with patch(
        "services.command_access_service.get_policy_snapshot",
        new=AsyncMock(return_value=SimpleNamespace(mode=None)),
    ) as mock:
        yield mock


@pytest.mark.parametrize(
    ("channels", "roles"), [(False, False), (False, True), (True, False), (True, True)]
)
def test_management_is_independent(channels, roles):
    guild, channel, _ = environment(
        manage_channels=channels,
        manage_roles=roles,
        embed_links=True,
        read_message_history=True,
    )
    assert assess(Action.WORKSPACE, guild).available is channels
    assert assess(Action.CREATE_ROLE, guild).available is roles
    assert assess(Action.POST, guild, channel=channel).available
    assert not assess(
        Action.TICKET, guild
    ).available  # no Attach Files for initial overwrites
    guild.me.guild_permissions.attach_files = True
    assert assess(Action.TICKET, guild).available is channels


def test_overrides_in_both_directions_and_recovery():
    guild, channel, _ = environment()
    effective = discord.Permissions(
        view_channel=True, send_messages=True, embed_links=True
    )
    channel.permissions_for.return_value = effective
    assert assess(Action.EMBED, guild, channel=channel).available
    effective.send_messages = False
    result = assess(Action.EMBED, guild, channel=channel)
    assert result.status == Status.OVERRIDE and "send_messages" in result.missing
    effective.send_messages = True
    assert assess(Action.EMBED, guild, channel=channel).available
    assert not assess(Action.FILE, guild, channel=channel).available
    channel.permissions_for.side_effect = discord.Forbidden(
        MagicMock(status=403), "denied"
    )
    assert assess(Action.POST, guild, channel=channel).status == Status.UNKNOWN
    guild.me = None
    assert not assess(Action.CREATE_ROLE, guild).available


def test_hierarchy_and_cross_guild_never_skip_checks():
    guild, channel, member = environment(manage_roles=True, kick_members=True)
    role = SimpleNamespace(guild=guild, id=7, position=5, managed=False)
    assert assess(Action.MANAGE_ROLE, guild, role=role).status == Status.HIERARCHY
    role.position = 2
    assert assess(Action.MANAGE_ROLE, guild, role=role).available
    role.managed = True
    assert not assess(Action.MANAGE_ROLE, guild, role=role).available
    member.top_role = role
    assert not assess(Action.KICK, guild, member=member).available  # owner
    member.id = 81
    assert assess(Action.KICK, guild, member=member).available
    assert not assess(Action.BAN, guild, member=member).available
    channel.guild = SimpleNamespace(id=9)
    assert not assess(Action.POST, guild, channel=channel).available
    assert not private_channel(guild, channel)


@pytest.mark.asyncio
async def test_member_features_never_request_moderation_and_only_one_embed_recommendation():
    guild, channel, _ = environment()
    limited = await review(guild, channel, None, DEFAULTS)
    assert limited.level == "Basic setup"
    assert limited.missing == ("embed_links", "read_message_history", "add_reactions")
    assert limited.summary().count("Embed Links") == 1
    assert "Administrator" not in limited.summary()
    guild.me.guild_permissions.view_channel = False
    assert (
        await review(guild, channel, None, DEFAULTS)
    ).level == "Limited communication"


@pytest.mark.asyncio
async def test_read_only_off_and_unknown_never_claim_complete(policy):
    guild, channel, member = environment(embed_links=True)
    policy.return_value = SimpleNamespace(mode="disabled_except_bootstrap")
    with patch(
        "services.welcome_config.load_policy",
        new=AsyncMock(return_value=SimpleNamespace(enabled=False)),
    ):
        result = await review(guild, channel, None, frozenset({"welcome"}))
    assert "Off" in result.summary() and "restricted" in result.summary()
    assert result.level == "Assisted setup"
    policy.side_effect = RuntimeError("unavailable")
    guild.me = None
    result = await review(guild, channel, None, frozenset(FEATURES))
    assert "unavailable" in result.summary()
    assert len(AccessView(member, None, result, frozenset(FEATURES)).text()) <= 2000


@pytest.mark.asyncio
async def test_direct_check_is_private_read_only_and_rechecks_revoked_access():
    guild, channel, user = environment()
    user.id = 40
    user.guild_permissions.administrator = True
    report = await review(guild, channel, None, DEFAULTS)
    panel = AccessView(user, None, report, DEFAULTS)
    button = next(b for b in panel.children if getattr(b, "label", "") == "Check my setup")
    with (
        patch.object(setup_session, "resume_session", return_value=None),
        patch("views.setup.essential_setup.build_check_setup_embed") as build,
        patch.object(panel, "_begin") as begin,
    ):
        first = click(user, channel)
        await button.callback(first)
        assert first.followup.send.await_args.kwargs["ephemeral"]
        assert not panel.used
        user.guild_permissions.administrator = False
        stale = click(user, channel, 9001)
        await button.callback(stale)
        assert "embed" not in stale.followup.send.await_args.kwargs
        build.assert_awaited_once_with(guild, user)
        begin.assert_not_called()


@pytest.mark.asyncio
async def test_open_then_revoke_admin_and_storage_unavailable():
    guild, channel, user = environment()
    user.id = 40
    with patch.object(
        setup_session, "resume_session", new=AsyncMock(return_value=None)
    ) as load:
        ordinary = click(user, channel)
        await open_access(ordinary, None)
        assert ordinary.followup.send.await_args.kwargs["ephemeral"]
        assert "view" not in ordinary.followup.send.await_args.kwargs
        user.guild_permissions.administrator = True
        admin = click(user, channel)
        await open_access(admin, None)
        panel = admin.followup.send.await_args.kwargs["view"]
        assert isinstance(panel, AccessView) and not panel.writable
        assert "Read-only" in panel.text()
        user.guild_permissions.administrator = False
        stale = click(user, channel)
        await panel.handle(stale, "continue")
        stale.followup.edit_message.assert_not_called()
        assert stale.followup.send.await_args.kwargs["ephemeral"]
        user.id = guild.owner_id
        load.side_effect = RuntimeError("unavailable")
        unavailable = click(user, channel)
        await open_access(unavailable, None)
        assert "saved setup" in str(unavailable.followup.send.await_args)
        assert "view" not in unavailable.followup.send.await_args.kwargs


@pytest.mark.asyncio
async def test_rescans_recompute_then_deduplicate_replayed_observation():
    guild, channel, member = environment()
    report = await review(guild, channel, None, DEFAULTS)
    panel = AccessView(member, None, report, DEFAULTS)
    events = []
    guild.me.guild_permissions.update(
        embed_links=True, read_message_history=True, add_reactions=True
    )
    with (
        patch.object(setup_session, "resume_session", new=AsyncMock(return_value=None)),
        patch.object(usage, "sink", events.append),
    ):
        for _ in range(2):
            it = click(member, channel)
            await panel.handle(it, "refresh")
            shown = it.followup.edit_message.await_args.kwargs["view"]
            assert shown.report.missing == ()
            assert shown.selected == DEFAULTS
    assert len(events) == 2 and len({event.event_id for event in events}) == 1
    assert all(e.feature == "setup.refresh" and e.outcome == "ok" for e in events)


@pytest.mark.asyncio
async def test_selected_manual_log_step_does_not_create_or_change_other_steps():
    guild, channel, member = environment(
        manage_channels=True,
        manage_roles=True,
        embed_links=True,
        attach_files=True,
        read_message_history=True,
    )
    flow = EssentialFlow(member, guild)
    flow.configure(frozenset({"logging"}), manual=True, resume=None)
    view = flow.current_view()
    assert isinstance(view, LogChannelStep) and flow.index == 4
    flow.back()
    assert flow.index == 4
    with (
        patch(
            "services.server_logging.log_staff_roles", new=AsyncMock(return_value=[])
        ),
        patch.object(view, "_create_channel", new=AsyncMock()) as create,
    ):
        await view.apply(click(member, channel))
        create.assert_not_awaited()
    flow.advance()
    assert flow.done
    resumed = EssentialFlow(member, guild)
    resumed.configure(frozenset(), manual=False, resume=5)
    assert resumed.manual and isinstance(resumed.current_view(), RewardActivityStep)


@pytest.mark.asyncio
async def test_owner_loses_delegation_before_save_and_access_fails_closed():
    guild, channel, member = environment()
    member.id = 77
    step = LogChannelStep(EssentialFlow(member, guild))
    with patch.object(
        setup_session,
        "resume_session",
        new=AsyncMock(
            side_effect=[SimpleNamespace(delegated_admins=(77,)), None, RuntimeError()]
        ),
    ):
        assert await step.interaction_check(click(member, channel))
        assert not await step.interaction_check(click(member, channel))
        assert not await step.interaction_check(click(member, channel))


@pytest.mark.asyncio
async def test_quick_setup_never_discards_advanced_draft():
    with (
        patch.object(
            setup_session,
            "resume_session",
            new=AsyncMock(return_value=SimpleNamespace(current_step="review")),
        ),
        patch.object(setup_session, "_clear_draft", new=AsyncMock()) as clear,
        patch.object(setup_session.db, "set_status", new=AsyncMock()) as status,
    ):
        await setup_session.finish_essential(1)
        clear.assert_not_awaited()
        status.assert_not_awaited()


@pytest.mark.asyncio
async def test_failed_workspace_and_blocked_features_leave_review_and_saved_step_usable():
    guild, channel, member = environment()
    session = SimpleNamespace(setup_status="in_progress", essential_step=4, setup_channel_id=None)
    selected = frozenset({"ticket"})
    report = await review(guild, channel, None, selected)
    panel = AccessView(member, session, report, selected)
    with (
        patch.object(
            setup_session, "resume_session", new=AsyncMock(return_value=session)
        ),
        patch(
            "views.setup.essential_setup.open_essential_setup_in_setup_channel",
            new=AsyncMock(return_value=(None, None, "no_channel")),
        ),
        patch.object(setup_session, "clear_essential_anchor", new=AsyncMock()) as clear,
        patch.object(setup_session, "set_essential_anchor", new=AsyncMock()) as save,
    ):
        for index, action in enumerate(("workspace", "continue", "manual")):
            it = click(member, channel, 100 + index)
            await panel.handle(it, action)
            assert not panel.used
            assert it.followup.send.await_args.kwargs["ephemeral"]
        clear.assert_not_awaited()
        save.assert_not_awaited()
        refreshed = click(member, channel, 111)
        await panel.handle(refreshed, "refresh")
        assert (
            refreshed.followup.edit_message.await_args.kwargs["view"].selected
            == selected
        )


@pytest.mark.asyncio
async def test_log_prefill_failure_blocks_automatic_creation():
    guild, channel, member = environment(
        manage_channels=True,
        embed_links=True,
        read_message_history=True,
        attach_files=True,
    )
    flow = EssentialFlow(member, guild)
    flow.configure(frozenset({"logging"}), manual=False, resume=None)
    with patch.object(
        LogChannelStep, "load_saved", new=AsyncMock(side_effect=RuntimeError())
    ):
        view = await flow.prepared_view()
    assert view.unresolved == {"mod", "activity"}
    with patch.object(view, "_create_channel", new=AsyncMock()) as create:
        await view.apply(click(member, channel))
        create.assert_not_awaited()


@pytest.mark.asyncio
async def test_reuse_private_workspace_without_creation_permission():
    guild, channel, member = environment(embed_links=True)
    session = SimpleNamespace(setup_status="in_progress", essential_step=4, setup_channel_id=8)
    with patch("services.setup_channel.workspace_is_private", return_value=True):
        result = await review(
            guild, channel, None, frozenset({"workspace"}), session=session
        )
        assert not result.missing and "reuse" in result.summary()
        panel = AccessView(member, session, result, frozenset({"workspace"}))
        assert any(
            getattr(button, "action", "") == "workspace" for button in panel.children
        )


@pytest.mark.asyncio
async def test_recheck_delegation_before_posting_ticket_button():
    from views.setup.essential_setup import _HelpButtonChannelSelect

    guild, channel, member = environment(embed_links=True)
    member.id = 77
    select = _HelpButtonChannelSelect()
    select._values = [channel]
    with (
        patch.object(setup_session, "resume_session", new=AsyncMock(return_value=None)),
        patch("views.tickets.post_launcher", new=AsyncMock()) as post,
    ):
        await select.callback(click(member, channel))
        post.assert_not_awaited()


@pytest.mark.asyncio
async def test_resume_ticket_configuration_with_existing_role_but_no_role_creation():
    from views.setup.essential_setup import HelpDeskStep

    guild, channel, member = environment(
        manage_channels=True,
        embed_links=True,
        read_message_history=True,
        attach_files=True,
        manage_roles=True,
    )
    flow = EssentialFlow(member, guild)
    flow.configure(frozenset(), manual=True, resume=6)
    view = flow.current_view()
    assert isinstance(view, HelpDeskStep)
    assert not flow.can_create(Action.CREATE_ROLE)
    view.staff_role_id = 77
    with (
        patch("services.ticket_service.setup_issue", return_value=None),
        patch.object(view, "_save", new=AsyncMock()) as save,
    ):
        await view.apply(click(member, channel))
        save.assert_awaited_once()


@pytest.mark.asyncio
async def test_resume_restores_single_selected_step_even_from_a_different_review():
    guild, channel, member = environment()
    flow = EssentialFlow(member, guild)
    flow.configure(DEFAULTS, manual=True, resume=None)
    assert flow.step_counter() == "Step 1 of 1" and flow.index == 7
    with patch.object(
        setup_session.db, "set_essential_anchor", new=AsyncMock()
    ) as save:
        await flow.persist_progress()
    gid, message, cursor, payload = save.await_args.args
    assert (gid, message, cursor) == (1, None, 7)
    assert payload == {"version": 1, "steps": [7], "skipped": [], "manual": True}
    session = SimpleNamespace(
        setup_status="in_progress", essential_step=cursor,
        essential_progress=setup_session.EssentialProgress.parse(payload),
    )
    selected = frozenset({"logging"})
    panel = AccessView(
        member, session, await review(guild, channel, None, selected), selected
    )
    it = click(member, channel)
    with (
        patch.object(
            setup_session, "resume_session", new=AsyncMock(return_value=session)
        ),
        patch.object(
            setup_session.db, "set_essential_anchor", new=AsyncMock()
        ) as write,
    ):
        await panel.handle(it, "resume")
    resumed = it.followup.edit_message.await_args.kwargs["view"].flow
    resumed.back()
    assert resumed.index == 7 and resumed.step_counter() == "Step 1 of 1"
    assert resumed.manual and not resumed.unavailable
    write.assert_awaited_once_with(*save.await_args.args)


@pytest.mark.asyncio
async def test_resume_rechecks_permissions_keeps_skips_and_never_grants_creation():
    guild, channel, member = environment(
        manage_messages=True,
        manage_channels=True,
        manage_roles=True,
        embed_links=True,
        read_message_history=True,
        attach_files=True,
    )
    flow = EssentialFlow(member, guild)
    flow.configure(
        frozenset({"welcome", "automod", "ticket", "chat"}), manual=True, resume=None
    )
    flow.record_skipped(flow.current_view().title)
    flow.advance()
    assert flow.step_counter() == "Step 2 of 3"
    session = SimpleNamespace(
        setup_status="in_progress", essential_step=flow.index, essential_progress=flow.progress()
    )
    channel.permissions_for.return_value.manage_messages = False
    resumed = EssentialFlow(member, guild)
    resumed.restore(session)
    assert resumed.index == 7 and resumed.step_counter() == "Step 2 of 2"
    assert resumed.skipped == ["Greet new members"]
    assert not resumed.can_create(Action.CREATE_ROLE)
    channel.permissions_for.return_value.manage_messages = True
    again = EssentialFlow(member, guild)
    again.restore(
        SimpleNamespace(
            setup_status="in_progress", essential_step=resumed.index, essential_progress=resumed.progress()
        )
    )
    assert again.step_counter() == "Step 3 of 3"
    again.back()
    assert again.index == 3


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "progress",
    [
        None,
        {"version": 2},
        {"version": 1, "steps": [True], "skipped": [], "manual": True},
    ],
)
async def test_stale_resume_cannot_restart_or_expand_saved_setup(progress):
    guild, channel, member = environment()
    session = SimpleNamespace(
        setup_status="in_progress", essential_step=7,
        essential_progress=setup_session.EssentialProgress.parse(progress),
    )
    panel = AccessView(
        member, session, await review(guild, channel, None, DEFAULTS), DEFAULTS
    )
    if progress is None:
        session.essential_step = None
    it = click(member, channel)
    with (
        patch.object(
            setup_session, "resume_session", new=AsyncMock(return_value=session)
        ),
        patch.object(setup_session, "set_essential_anchor", new=AsyncMock()) as save,
    ):
        await panel.handle(it, "resume")
    save.assert_not_awaited()
    assert it.followup.send.await_args.kwargs["ephemeral"]
    it.followup.edit_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_revoked_delegate_with_discord_admin_cannot_resume_from_stale_review():
    guild, channel, member = environment()
    member.id = 77
    member.guild_permissions.administrator = True
    session = SimpleNamespace(setup_status="in_progress", essential_step=4, delegated_admins=(77,))
    panel = AccessView(
        member, session, await review(guild, channel, None, DEFAULTS), DEFAULTS
    )
    assert panel.writable
    session.delegated_admins = ()
    it = click(member, channel)
    with (
        patch.object(
            setup_session, "resume_session", new=AsyncMock(return_value=session)
        ),
        patch.object(EssentialFlow, "prepared_view", new=AsyncMock()) as read,
    ):
        await panel.handle(it, "resume")
    read.assert_not_awaited()
    assert it.followup.send.await_args.kwargs["ephemeral"]
    it.followup.edit_message.assert_not_awaited()
