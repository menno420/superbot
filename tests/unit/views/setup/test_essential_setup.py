"""Tests for Essential Setup — the plain-language, direct-apply setup spine.

Pins:
* Flow navigation: advance / back / current_view / step counter / summary.
* Each step applies its config IMMEDIATELY through the audited
  ``SettingsMutationPipeline`` (direct lane) — and refuses (no write) until the
  required pick is made.
* The entry point is admin-gated and server-only.
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from core.runtime.subsystem_schema import BindingKind
from services.welcome_config import WelcomePolicy
from views.setup import essential_setup as es


@pytest.fixture(autouse=True)
def nothing_chosen_yet():
    """A server that never saved a setting of its own."""
    with patch(
        "services.settings_resolution.resolve_setting", new=AsyncMock(return_value=None)
    ) as mock:
        yield mock


def _member(admin: bool = True):
    return SimpleNamespace(
        id=99,
        guild_permissions=SimpleNamespace(administrator=admin),
    )


def _guild(gid: int = 1, channels: dict | None = None, roles: dict | None = None):
    chans = channels or {}
    role_map = roles or {}
    guild = SimpleNamespace(
        owner_id=99,
        id=gid,
        name="Test",
        default_role=MagicMock(name="@everyone"),
        me=MagicMock(
            id=42,
            guild_permissions=es.discord.Permissions.all(),
            top_role=SimpleNamespace(position=8, id=22),
        ),
        get_channel=chans.get,
        get_role=role_map.get,
    )
    if channels is None:
        for cid in (555, 654, 700, 800):
            channel = MagicMock(spec=es.discord.TextChannel, id=cid, guild=guild)
            channel.permissions_for.side_effect = lambda target: (
                es.discord.Permissions.none()
                if target is guild.default_role
                else es.discord.Permissions.all()
            )
            channel.overwrites_for.return_value = es.discord.PermissionOverwrite(
                view_channel=False
            )
            channel.overwrites = {}
            chans[cid] = channel
    guild.text_channels = list(chans.values())
    if roles is None:
        for rid in (321, 555, 777, 4242):
            role_map[rid] = SimpleNamespace(
                id=rid, guild=guild, position=1, managed=False, name="Team"
            )
    return guild


def _interaction():
    """A Discord interaction double that tracks acknowledgement state.

    ``response.is_done()`` starts False and flips True after a defer / send /
    edit, so the ``safe_defer`` / ``safe_edit`` / ``safe_followup`` helpers
    route exactly as they would against a real interaction: ``response.*``
    before the first ack, ``followup.*`` / ``edit_original_response`` after.
    Resource-creating steps (log channel, reward role) defer before their slow
    work, so their later edits/errors land on the followup webhook.
    """
    interaction = MagicMock()
    state = {"done": False}

    def _ack(*_a, **_k):
        state["done"] = True

    interaction.response = MagicMock()
    interaction.response.is_done = MagicMock(side_effect=lambda: state["done"])
    interaction.response.defer = AsyncMock(side_effect=_ack)
    interaction.response.send_message = AsyncMock(side_effect=_ack)
    interaction.response.edit_message = AsyncMock(side_effect=_ack)
    interaction.followup = MagicMock()
    interaction.followup.send = AsyncMock()
    interaction.followup.edit_message = AsyncMock()
    interaction.edit_original_response = AsyncMock()
    return interaction


@pytest.fixture
def pipeline():
    # The pipeline is imported lazily inside the step (setup views must not
    # import mutation pipelines at top level), so patch it at its source.
    with patch("services.settings_mutation.SettingsMutationPipeline") as cls:
        cls.return_value.set_value = AsyncMock()
        yield cls.return_value


@pytest.fixture
def binding_pipeline():
    # BindingMutationPipeline is also lazy-imported inside the log-channel step
    # (no-top-level-pipeline-import invariant) — patch at its source.
    with patch("services.binding_mutation.BindingMutationPipeline") as cls:
        cls.return_value.set_binding = AsyncMock()
        yield cls.return_value


@pytest.fixture
def channel_service():
    # ChannelLifecycleService (auto-create) is lazy-imported inside the step.
    with patch(
        "services.channel_lifecycle_service.ChannelLifecycleService",
    ) as cls:
        cls.return_value.create_channels = AsyncMock()
        yield cls.return_value


@pytest.fixture
def role_automation():
    # role_automation's threshold setters are lazy-imported inside the reward
    # step (`from services import role_automation`) — patch at the module.
    with (
        patch(
            "services.role_automation.set_xp_threshold",
            new=AsyncMock(),
        ) as xp,
        patch(
            "services.role_automation.set_time_threshold",
            new=AsyncMock(),
        ) as time,
    ):
        yield SimpleNamespace(set_xp_threshold=xp, set_time_threshold=time)


@pytest.fixture
def role_service():
    # RoleLifecycleService (role auto-create) is lazy-imported inside the step.
    with patch(
        "services.role_lifecycle_service.RoleLifecycleService",
    ) as cls:
        cls.return_value.apply = AsyncMock()
        yield cls.return_value


# ---------------------------------------------------------------------------
# Flow
# ---------------------------------------------------------------------------


def test_flow_counter_and_navigation():
    flow = es.EssentialFlow(_member(), _guild())
    assert flow.total == 8
    assert flow.step_counter() == "Step 1 of 8"
    expected = [
        es.ServerTypeStep,
        es.GreetMembersStep,
        es.ModeratorsStep,
        es.BlockSpamStep,
        es.LogChannelStep,
        es.RewardActivityStep,
        es.HelpDeskStep,
        es.CommandChannelsStep,
    ]
    for i, cls in enumerate(expected):
        assert flow.step_counter() == f"Step {i + 1} of 8"
        assert isinstance(flow.current_view(), cls)
        flow.advance()

    assert flow.done
    assert isinstance(flow.current_view(), es.EssentialSummaryView)

    flow.back()
    assert isinstance(flow.current_view(), es.CommandChannelsStep)


def test_first_step_has_no_back_button():
    flow = es.EssentialFlow(_member(), _guild())
    step = es.ServerTypeStep(flow)
    assert not any(isinstance(c, es._BackButton) for c in step.children)
    # the second step does get a Back button
    flow.advance()
    step2 = es.GreetMembersStep(flow)
    assert any(isinstance(c, es._BackButton) for c in step2.children)


@pytest.mark.asyncio
async def test_skip_records_step_for_summary():
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 1
    step = es.GreetMembersStep(flow)

    await step.skip(_interaction())

    # Skipping records the step so the summary's "Skipped" recap can list it.
    assert flow.skipped == ["Greet new members"]
    assert flow.index == 2
    summary = es.EssentialSummaryView(flow).render()
    blob = (summary.description or "") + " ".join(f.value for f in summary.fields)
    assert "Greet new members" in blob
    assert any("Left unchanged" in field.name for field in summary.fields)


# ---------------------------------------------------------------------------
# Server type (step 0)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_server_type_requires_a_pick(pipeline):
    flow = es.EssentialFlow(_member(), _guild())
    step = es.ServerTypeStep(flow)
    interaction = _interaction()

    await step.apply(interaction)

    pipeline.set_value.assert_not_awaited()
    interaction.response.send_message.assert_awaited_once()
    assert flow.index == 0  # did not advance


@pytest.mark.asyncio
async def test_server_type_community_applies_bundle_and_xp_rate(pipeline):
    flow = es.EssentialFlow(_member(), _guild())
    step = es.ServerTypeStep(flow)
    step.server_type = "community"

    await step.apply(_interaction())

    settings = {
        (c.args[1], c.args[2]): c.args[3] for c in pipeline.set_value.await_args_list
    }
    # The curated automod + moderation bundle is applied verbatim.
    assert settings[("automod", "enabled")] is True
    assert ("automod", "caps_enabled") not in settings  # community: caps allowed
    assert settings[("moderation", "dm_on_action")] is True
    # The "standard" XP rate triplet is applied (resolved from _XP_RATES).
    rate = es._XP_RATES["standard"]
    assert settings[("xp", "xp_min")] == rate[1]
    assert settings[("xp", "xp_max")] == rate[2]
    assert settings[("xp", "xp_cooldown")] == rate[3]
    assert flow.index == 1  # advanced
    assert flow.applied and "Community" in flow.applied[0]


@pytest.mark.asyncio
async def test_server_type_exploring_is_minimal_and_skips_xp(pipeline):
    flow = es.EssentialFlow(_member(), _guild())
    step = es.ServerTypeStep(flow)
    step.server_type = "exploring"

    await step.apply(_interaction())

    settings = {
        (c.args[1], c.args[2]): c.args[3] for c in pipeline.set_value.await_args_list
    }
    # Exploring = just basic spam protection; XP left untouched (xp_rate=None).
    assert settings == {
        ("automod", "enabled"): True,
        ("automod", "spam_enabled"): True,
    }
    assert not any(c.args[1] == "xp" for c in pipeline.set_value.await_args_list)
    assert flow.index == 1


@pytest.mark.asyncio
async def test_server_type_gaming_allows_invites(pipeline):
    flow = es.EssentialFlow(_member(), _guild())
    step = es.ServerTypeStep(flow)
    step.server_type = "gaming"

    await step.apply(_interaction())

    settings = {
        (c.args[1], c.args[2]): c.args[3] for c in pipeline.set_value.await_args_list
    }
    # Gaming servers share invite links: that filter is not switched on, and a
    # server that chose it keeps it.
    assert ("automod", "invites_enabled") not in settings
    assert settings[("automod", "mentions_enabled")] is True
    assert flow.index == 1


def test_every_server_type_uses_only_known_settings():
    # Step 0 must stay channel-independent: only the proven settings the other
    # spine steps write, and an xp_rate that resolves in _XP_RATES.
    allowed = {
        ("automod", "enabled"),
        ("automod", "spam_enabled"),
        ("automod", "invites_enabled"),
        ("automod", "caps_enabled"),
        ("automod", "mentions_enabled"),
        ("moderation", "dm_on_action"),
    }
    for preset in es._SERVER_TYPES:
        for subsystem, name, _value in preset.settings:
            assert (subsystem, name) in allowed, f"{preset.key}: {subsystem}.{name}"
        if preset.xp_rate is not None:
            assert preset.xp_rate in es._XP_RATES


# ---------------------------------------------------------------------------
# Greet members
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_greet_requires_channel_before_applying(pipeline):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 1
    step = es.GreetMembersStep(flow)
    interaction = _interaction()

    await step.apply(interaction)

    pipeline.set_value.assert_not_awaited()
    interaction.response.send_message.assert_awaited_once()
    assert "channel" in interaction.response.send_message.await_args.args[0].lower()
    assert flow.index == 1  # did not advance


@pytest.fixture
def greetings(pipeline, monkeypatch):
    guild = _guild()
    member = _member()
    guild.get_member = {member.id: member}.get
    member.guild = guild
    flow = es.EssentialFlow(member, guild)
    flow.index = 1
    interaction = _interaction()
    interaction.guild = guild
    interaction.user = member
    channel = guild.get_channel(555)
    channel.name = "new"
    channel.id = 777
    old = guild.get_channel(654)
    old.name = "legacy"
    old.id = 601
    guild.get_channel = {601: old, 777: channel}.get
    case = SimpleNamespace(
        policy=WelcomePolicy(enabled=False, join_enabled=False, channel_id=601),
        step=es.GreetMembersStep(flow), interaction=interaction,
        channel=channel, guild=guild, fail=None, writes=[], after=None,
    )

    async def read(gid):
        assert gid == guild.id
        return case.policy

    async def write(target, subsystem, name, value, actor, **kwargs):
        assert target is guild and subsystem == "welcome" and actor is member
        case.writes.append(name)
        if name == case.fail:
            raise RuntimeError("interrupted")
        if name in ("channel", "entry_role"):
            name += "_id"
            value = int(value) if value else None
        case.policy = replace(case.policy, **{name: value})
        if case.after:
            case.after()
        return SimpleNamespace(event_emitted=True)

    monkeypatch.setattr("services.welcome_config.load_policy", read)
    monkeypatch.setattr(es.setup_session, "resume_session", AsyncMock(return_value=None))
    pipeline.set_value.side_effect = write
    return case


async def _pick(case, role=False):
    await case.step.load_saved()
    case.step.channel_id = 777
    case.step.channel_name = "new"
    if role:
        case.step.entry_role_id = 321
        case.step.role_name = "Team"


@pytest.mark.asyncio
async def test_greet_distinguishes_saved_destination_from_pending_pick(greetings):
    case = greetings
    case.policy = WelcomePolicy(channel_id=601, leave_enabled=True)
    await case.step.load_saved()
    assert "saved greetings" in case.step.render().description
    await _pick(case)
    preview = case.step.render()
    assert "Preview only" in preview.description and "goodbye" in preview.description
    assert "777" in preview.fields[-2].value
    assert case.policy.channel_id == 601 and not case.writes
    case.channel.permissions_for.side_effect = lambda _: es.discord.Permissions.none()
    assert "Needs attention" in case.step.render().description
    assert not case.writes


@pytest.mark.asyncio
async def test_greet_applies_welcome_settings_and_advances(greetings):
    case = greetings
    await _pick(case, role=True)
    await case.step.apply(case.interaction)
    assert case.writes == ["channel", "entry_role", "join_enabled", "enabled"]
    assert case.step.flow.index == 2
    assert "777" in case.step.flow.applied[0]
    assert "test with a new join" in case.step.flow.applied[0]
    assert case.policy.greet_on_join and case.policy.channel_id == 777
    assert case.policy.assigns_entry_role and case.policy.entry_role_id == 321


@pytest.mark.asyncio
async def test_greet_without_role_writes_three_settings(greetings):
    case = greetings
    await _pick(case)
    await case.step.apply(case.interaction)
    assert case.writes == ["channel", "join_enabled", "enabled"]


@pytest.mark.parametrize("fail", ["channel", "entry_role", "join_enabled", "enabled"])
async def test_greet_never_reactivates_old_destination_and_resumes(greetings, fail):
    case = greetings
    await _pick(case, role=True)
    case.fail = fail
    await case.step.apply(case.interaction)
    assert not case.policy.greet_on_join and not case.policy.assigns_entry_role
    assert case.policy.channel_id == (601 if fail == "channel" else 777)
    assert not case.policy.enabled
    assert case.step.flow.index == 1
    case.interaction.followup.send.assert_awaited_once()
    case.fail = None
    case.step = es.GreetMembersStep(case.step.flow)
    await _pick(case, role=True)
    await case.step.apply(case.interaction)
    writes = ["channel", "entry_role", "join_enabled", "enabled"]
    writes.insert(writes.index(fail), fail)
    assert case.writes == writes
    assert case.policy.greet_on_join and case.policy.channel_id == 777


@pytest.mark.parametrize("problem", [
    "view_channel", "send_messages", "embed_links", "attach_files",
    "renamed", "deleted", "unknown", "hierarchy", "revoked",
    "wrong_user", "wrong_server", "dm", "stale",
])
async def test_greet_checks_current_access_before_any_writes(greetings, problem):
    case = greetings
    case.policy = replace(case.policy, card_enabled=True, dm_enabled=problem == "dm")
    await _pick(case, role=True)
    if problem == "renamed":
        case.channel.name = "changed"
    elif problem == "deleted":
        case.guild.get_channel = {}.get
    elif problem == "unknown":
        case.guild.me = None
    elif problem == "hierarchy":
        case.guild.get_role(321).position = 50
    elif problem == "revoked":
        case.guild.owner_id = 100
    elif problem == "wrong_user":
        case.interaction.user = SimpleNamespace(id=500)
    elif problem == "wrong_server":
        case.interaction.guild = _guild(2)
    elif problem == "stale":
        case.policy = replace(case.policy, leave_enabled=True)
    elif problem != "dm":
        perms = discord.Permissions.all()
        perms.administrator = False
        setattr(perms, problem, False)
        case.guild.me.guild_permissions = perms
        case.channel.permissions_for.side_effect = lambda _: perms
    await case.step.apply(case.interaction)
    assert not case.writes and case.step.flow.index == 1
    case.interaction.followup.send.assert_awaited_once()


@pytest.mark.parametrize("old_channel", [None, 601])
async def test_greet_only_moves_destination_and_preserves_choices(greetings, old_channel):
    case = greetings
    case.policy = WelcomePolicy(channel_id=old_channel, leave_enabled=True)
    await _pick(case)
    assert "goodbye" in case.step.render().description
    await case.step.press(case.interaction, case.step.apply)
    await case.step.press(case.interaction, case.step.apply)
    assert case.writes == ["channel"]
    assert case.policy.greet_on_join and case.policy.greet_on_leave
    assert case.step.flow.index == 2


async def test_greet_join_during_failure_and_after_recovery(greetings, monkeypatch):
    from services import welcome_service

    case = greetings
    case.guild.member_count = 2
    new_member = SimpleNamespace(id=42, mention="<@42>", guild=case.guild)
    before = case.guild.get_channel(601)
    before.send = AsyncMock()
    case.channel.send = AsyncMock()
    emitted = AsyncMock()
    monkeypatch.setattr(welcome_service, "_emit_greeted", emitted)
    await _pick(case)
    case.fail = "channel"
    await case.step.apply(case.interaction)
    await welcome_service.handle_member_join(new_member)
    before.send.assert_not_awaited()
    case.channel.send.assert_not_awaited()
    emitted.assert_not_awaited()

    case.fail = None
    await case.step.apply(case.interaction)
    await welcome_service.handle_member_join(new_member)
    before.send.assert_not_awaited()
    case.channel.send.assert_awaited_once()
    assert "<@42>" in case.channel.send.await_args.kwargs["embed"].description
    emitted.assert_awaited_once_with(new_member)


async def test_greet_interleaved_change_stops_before_activation(greetings):
    case = greetings
    await _pick(case)
    case.after = lambda: setattr(case, "policy", replace(case.policy, channel_id=601))
    await case.step.apply(case.interaction)
    assert case.writes == ["channel"] and not case.policy.greet_on_join
    case.interaction.followup.send.assert_awaited_once()


# ---------------------------------------------------------------------------
# Moderators
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_moderators_requires_role(pipeline):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 2
    step = es.ModeratorsStep(flow)
    interaction = _interaction()
    await step.apply(interaction)
    pipeline.set_value.assert_not_awaited()
    assert flow.index == 2


@pytest.mark.asyncio
async def test_moderators_applies_role_and_dm(pipeline):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 2
    step = es.ModeratorsStep(flow)
    step.mod_role_id = 4242
    await step.apply(_interaction())
    assert pipeline.set_value.await_count == 2
    calls = {(c.args[1], c.args[2]) for c in pipeline.set_value.await_args_list}
    assert ("moderation", "moderator_role") in calls
    assert ("moderation", "dm_on_action") in calls
    assert flow.index == 3


# ---------------------------------------------------------------------------
# Block spam
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_block_spam_applies_automod_with_all_filters(pipeline):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 3
    step = es.BlockSpamStep(flow)
    await step.apply(_interaction())
    # enabled + 4 filters = 5 immediate writes, all to automod
    assert pipeline.set_value.await_count == 5
    subsystems = {c.args[1] for c in pipeline.set_value.await_args_list}
    assert subsystems == {"automod"}
    names = {c.args[2] for c in pipeline.set_value.await_args_list}
    assert names == {
        "enabled",
        "spam_enabled",
        "invites_enabled",
        "caps_enabled",
        "mentions_enabled",
    }
    assert flow.index == 4


@pytest.mark.asyncio
async def test_block_spam_respects_toggled_off_filter(pipeline):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 3
    step = es.BlockSpamStep(flow)
    step.filters.discard("caps_enabled")  # untick one in the multi-select
    await step.apply(_interaction())
    by_name = {c.args[2]: c.args[3] for c in pipeline.set_value.await_args_list}
    assert by_name["caps_enabled"] is False
    assert by_name["spam_enabled"] is True


# ---------------------------------------------------------------------------
# Choose a log channel
# ---------------------------------------------------------------------------


def _created(target_id: int):
    return SimpleNamespace(
        applied=(SimpleNamespace(target_id=target_id),),
        first_error="",
    )


@pytest.mark.asyncio
async def test_log_channel_defaults_create_both_and_bind(
    pipeline,
    binding_pipeline,
    channel_service,
):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 4
    step = es.LogChannelStep(flow)  # defaults: members + roles on, messages off
    # No channels picked → auto-create both (mod first, then activity).
    channel_service.create_channels.side_effect = [_created(111), _created(222)]

    await step.apply(_interaction())

    # Both default channels created, in order.
    assert channel_service.create_channels.await_count == 2
    names = [c.args[1][0] for c in channel_service.create_channels.await_args_list]
    assert names == ["mod-log", "server-log"]
    # logging enabled + the three category flags applied per the defaults.
    settings = {
        (c.args[1], c.args[2]): c.args[3] for c in pipeline.set_value.await_args_list
    }
    assert settings[("logging", "enabled")] is True
    assert settings[("logging", "members_enabled")] is True
    assert settings[("logging", "roles_enabled")] is True
    assert settings[("logging", "messages_enabled")] is False  # privacy: off default
    # mod_channel → the mod log, events_channel → the activity log.
    binds = {c.args[2]: c.args[4] for c in binding_pipeline.set_binding.await_args_list}
    assert binds == {"mod_channel": 111, "events_channel": 222}
    assert all(
        c.args[3] == BindingKind.CHANNEL
        for c in binding_pipeline.set_binding.await_args_list
    )
    assert flow.index == 5


@pytest.mark.asyncio
async def test_log_channel_created_staff_only(
    pipeline,
    binding_pipeline,
    channel_service,
):
    """Privacy (2026-12-20 fresh-server test): a log channel setup creates is
    never readable by @everyone — the moderator role can read it.
    """
    mod_role = MagicMock(name="Mods")
    guild = _guild(roles={321: mod_role})
    flow = es.EssentialFlow(_member(), guild)
    flow.index = 4
    step = es.LogChannelStep(flow)
    channel_service.create_channels.side_effect = [_created(111), _created(222)]

    with patch(
        "core.runtime.config_arbitration.get_moderator_tier_role",
        new=AsyncMock(return_value=SimpleNamespace(value=321)),
    ):
        await step.apply(_interaction())

    assert channel_service.create_channels.await_count == 2
    for call in channel_service.create_channels.await_args_list:
        overwrites = call.kwargs["overwrites"]
        assert overwrites[guild.default_role].view_channel is False
        assert overwrites[mod_role].view_channel is True
        assert overwrites[mod_role].send_messages is False


@pytest.mark.asyncio
async def test_log_channel_picked_public_channel_blocks(
    pipeline,
    binding_pipeline,
    channel_service,
):
    """Picking an existing log channel @everyone can read warns the owner."""
    public = MagicMock()
    public.mention = "<#700>"
    public.guild.default_role = MagicMock()
    public.permissions_for.return_value = SimpleNamespace(view_channel=True)
    flow = es.EssentialFlow(_member(), _guild(channels={700: public}))
    flow.index = 4
    step = es.LogChannelStep(flow)
    step.activity = set()
    step.mod_channel_id = 700
    interaction = _interaction()

    await step.apply(interaction)

    sent = " ".join(str(c) for c in interaction.followup.send.await_args_list)
    assert "private staff channels" in sent
    assert flow.index == 4
    binding_pipeline.set_binding.assert_not_awaited()
    pipeline.set_value.assert_not_awaited()


@pytest.mark.asyncio
async def test_log_channel_picked_channels_bind_without_create(
    pipeline,
    binding_pipeline,
    channel_service,
):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 4
    step = es.LogChannelStep(flow)
    step.mod_channel_id = 700
    step.activity_channel_id = 800

    await step.apply(_interaction())

    channel_service.create_channels.assert_not_awaited()
    binds = {c.args[2]: c.args[4] for c in binding_pipeline.set_binding.await_args_list}
    assert binds == {"mod_channel": 700, "events_channel": 800}
    assert flow.index == 5


@pytest.mark.asyncio
async def test_log_channel_no_activity_logs_moderation_only(
    pipeline,
    binding_pipeline,
    channel_service,
):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 4
    step = es.LogChannelStep(flow)
    step.activity = set()  # operator unticked every activity type
    step.mod_channel_id = 700

    await step.apply(_interaction())

    # Only the moderation channel is bound — no activity channel, no create.
    channel_service.create_channels.assert_not_awaited()
    assert {c.args[2] for c in binding_pipeline.set_binding.await_args_list} == {
        "mod_channel"
    }
    # The three activity flags are explicitly written off.
    settings = {
        (c.args[1], c.args[2]): c.args[3] for c in pipeline.set_value.await_args_list
    }
    assert settings[("logging", "members_enabled")] is False
    assert settings[("logging", "roles_enabled")] is False
    assert settings[("logging", "messages_enabled")] is False
    assert flow.index == 5


@pytest.mark.asyncio
async def test_log_channel_create_failure_blocks(
    pipeline,
    binding_pipeline,
    channel_service,
):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 4
    step = es.LogChannelStep(flow)  # defaults; no channels picked → tries mod create
    channel_service.create_channels.return_value = SimpleNamespace(
        applied=(),
        first_error="missing permission",
    )
    interaction = _interaction()

    await step.apply(interaction)

    # The mod-channel create failed → surfaced an error, wrote nothing, no advance.
    # The step defers first, so the error lands on the followup webhook.
    channel_service.create_channels.assert_awaited_once()
    binding_pipeline.set_binding.assert_not_awaited()
    pipeline.set_value.assert_not_awaited()
    interaction.response.defer.assert_awaited_once()
    interaction.followup.send.assert_awaited_once()
    assert flow.index == 4


@pytest.mark.asyncio
async def test_log_channel_custom_names_used_when_creating(
    pipeline,
    binding_pipeline,
    channel_service,
):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 4
    step = es.LogChannelStep(flow)
    # Optional typing: custom names for both auto-created channels.
    step.mod_channel_name = "staff-log"
    step.activity_channel_name = "member-log"
    channel_service.create_channels.side_effect = [_created(11), _created(22)]

    await step.apply(_interaction())

    names = [c.args[1][0] for c in channel_service.create_channels.await_args_list]
    assert names == ["staff-log", "member-log"]
    assert flow.index == 5


@pytest.mark.asyncio
async def test_log_channel_defers_before_slow_work(
    pipeline,
    binding_pipeline,
    channel_service,
):
    """Regression (the reported bug): the log step must ACK the interaction
    *before* it creates channels + writes settings/bindings.

    Two channel creations + seven audited writes run well past Discord's
    3-second interaction deadline.  Without an upfront defer the final
    navigation edit 404s ("This interaction failed") *after* the channels were
    already created, so every retry leaked another #mod-log / #server-log pair.
    Pin that (a) the defer happens and (b) it happens before any channel is
    created, and that navigation lands via the followup webhook — never a stale
    ``response.edit_message``.
    """
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 4
    step = es.LogChannelStep(flow)  # defaults: members + roles on → creates both
    interaction = _interaction()
    deferred_before_create = {"ok": False}

    async def _create(*_a, **_k):
        # Capture whether the interaction was already acknowledged at the moment
        # the (slow) channel create runs.
        deferred_before_create["ok"] = interaction.response.is_done()
        return _created(111)

    channel_service.create_channels.side_effect = _create

    await step.apply(interaction)

    interaction.response.defer.assert_awaited_once()
    assert deferred_before_create["ok"], "must defer BEFORE creating channels"
    # Post-defer navigation uses the followup webhook, not response.edit_message.
    interaction.followup.edit_message.assert_awaited_once()
    interaction.response.edit_message.assert_not_awaited()
    assert flow.index == 5


# ---------------------------------------------------------------------------
# Reward active members
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_reward_no_rewards_applies_rate_only(
    pipeline, role_automation, role_service
):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 5
    step = es.RewardActivityStep(flow)
    step.xp_rate = "active"  # rewards stay empty

    await step.on_next(_interaction())

    # XP-rate scalars applied; no role work; advanced past the step.
    names = {(c.args[1], c.args[2]) for c in pipeline.set_value.await_args_list}
    assert {("xp", "xp_min"), ("xp", "xp_max"), ("xp", "xp_cooldown")} <= names
    role_automation.set_xp_threshold.assert_not_awaited()
    role_service.apply.assert_not_awaited()
    assert flow.index == 6


@pytest.mark.asyncio
async def test_reward_keep_rate_no_rewards_is_noop_advance(pipeline, role_automation):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 5
    step = es.RewardActivityStep(flow)  # xp_rate="keep", rewards empty

    await step.on_next(_interaction())

    pipeline.set_value.assert_not_awaited()
    role_automation.set_xp_threshold.assert_not_awaited()
    assert flow.index == 6


@pytest.mark.asyncio
async def test_reward_next_with_rewards_enters_role_phase(pipeline):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 5
    step = es.RewardActivityStep(flow)
    step.rewards = {"level"}

    await step.on_next(_interaction())

    # Moves to screen 2 without applying or advancing.
    assert step.phase == "roles"
    pipeline.set_value.assert_not_awaited()
    assert flow.index == 5


@pytest.mark.asyncio
async def test_reward_recommended_creates_role_and_sets_level(
    pipeline,
    role_automation,
    role_service,
):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 5
    step = es.RewardActivityStep(flow)
    step.rewards = {"level"}
    step.phase = "roles"
    step.role_source = "recommended"
    role_service.apply.return_value = SimpleNamespace(
        applied=(SimpleNamespace(target_id=900),),
        first_error="",
    )

    await step.apply(_interaction())

    # A role was created and the XP-level reward was set on it.
    role_service.apply.assert_awaited_once()
    role_automation.set_xp_threshold.assert_awaited_once()
    kwargs = role_automation.set_xp_threshold.await_args.kwargs
    assert kwargs["role_id"] == 900
    assert kwargs["role_name"] == "Regular"
    assert kwargs["level"] == 10
    assert kwargs["guild_id"] == 1
    assert kwargs["actor_id"] == 99
    role_automation.set_time_threshold.assert_not_awaited()
    assert flow.index == 6


@pytest.mark.asyncio
async def test_reward_existing_role_both_triggers(
    pipeline,
    role_automation,
    role_service,
):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 5
    step = es.RewardActivityStep(flow)
    step.rewards = {"level", "time"}
    step.phase = "roles"
    step.role_source = "existing"
    step.existing_role_id = 555
    step.existing_role_name = "Member"

    await step.apply(_interaction())

    # No role created; both rewards set on the existing role.
    role_service.apply.assert_not_awaited()
    assert role_automation.set_xp_threshold.await_args.kwargs["role_id"] == 555
    assert role_automation.set_time_threshold.await_args.kwargs["role_id"] == 555
    assert role_automation.set_time_threshold.await_args.kwargs["days"] == 30
    assert flow.index == 6


@pytest.mark.asyncio
async def test_reward_existing_requires_a_pick(pipeline, role_automation, role_service):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 5
    step = es.RewardActivityStep(flow)
    step.rewards = {"level"}
    step.phase = "roles"
    step.role_source = "existing"  # existing_role_id stays None
    interaction = _interaction()

    await step.apply(interaction)

    role_service.apply.assert_not_awaited()
    role_automation.set_xp_threshold.assert_not_awaited()
    # The step defers first, so the "pick a role" prompt is a followup.
    interaction.followup.send.assert_awaited_once()
    assert flow.index == 5  # did not advance


@pytest.mark.asyncio
async def test_reward_role_create_failure_blocks(
    pipeline,
    role_automation,
    role_service,
):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 5
    step = es.RewardActivityStep(flow)
    step.rewards = {"level"}
    step.phase = "roles"
    step.role_source = "recommended"
    role_service.apply.return_value = SimpleNamespace(
        applied=(),
        first_error="missing permission",
    )
    interaction = _interaction()

    await step.apply(interaction)

    role_service.apply.assert_awaited_once()
    role_automation.set_xp_threshold.assert_not_awaited()
    pipeline.set_value.assert_not_awaited()
    # The step defers first, so the create-failure error is a followup.
    interaction.followup.send.assert_awaited_once()
    assert flow.index == 5


@pytest.mark.asyncio
async def test_reward_create_uses_custom_role_name(
    pipeline,
    role_automation,
    role_service,
):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 5
    step = es.RewardActivityStep(flow)
    step.rewards = {"level"}
    step.phase = "roles"
    step.role_source = "create"
    step.new_role_name = "Champion"  # optional typing → custom role name
    role_service.apply.return_value = SimpleNamespace(
        applied=(SimpleNamespace(target_id=909),),
        first_error="",
    )

    await step.apply(_interaction())

    # The role is created with the typed name, and the reward is set on it.
    request = role_service.apply.await_args.args[1]
    assert request.name == "Champion"
    assert role_automation.set_xp_threshold.await_args.kwargs["role_name"] == "Champion"
    assert role_automation.set_xp_threshold.await_args.kwargs["role_id"] == 909
    assert flow.index == 6


# ---------------------------------------------------------------------------
# Help desk
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_help_desk_requires_staff_role():
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 6
    step = es.HelpDeskStep(flow)
    interaction = _interaction()
    with patch("services.ticket_mutation.update_config", new=AsyncMock()) as upd:
        await step.apply(interaction)
    upd.assert_not_awaited()
    assert flow.index == 6
    assert "staff" in interaction.response.send_message.await_args.args[0].lower()


@pytest.mark.asyncio
async def test_help_desk_enables_tickets_and_advances():
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 6
    step = es.HelpDeskStep(flow)
    step.staff_role_id = 321
    step.log_channel_id = 654
    with patch("services.ticket_mutation.update_config", new=AsyncMock()) as upd:
        await step.apply(_interaction())
    upd.assert_awaited_once()
    kwargs = upd.await_args.kwargs
    assert kwargs["enabled"] is True
    assert kwargs["staff_role_id"] == 321
    assert kwargs["log_channel_id"] == 654
    assert flow.index == 7


# ---------------------------------------------------------------------------
# Where can people use commands? (command access)
# ---------------------------------------------------------------------------


@pytest.fixture
def cmd_access():
    # command_access_service.set_policy is lazy-imported inside the step
    # (no-top-level-pipeline-import invariant) — patch it at its source.
    with patch(
        "services.command_access_service.set_policy",
        new=AsyncMock(),
    ) as sp:
        yield sp


@pytest.mark.asyncio
async def test_command_channels_default_applies_all_channels(cmd_access):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 7
    step = es.CommandChannelsStep(flow)  # default mode = all_channels

    await step.apply(_interaction())

    cmd_access.assert_awaited_once()
    kwargs = cmd_access.await_args.kwargs
    assert kwargs["mode"] == "all_channels"
    assert kwargs["channel_ids"] is None  # all/disabled leave the list untouched
    assert kwargs["guild_id"] == 1
    assert kwargs["actor_id"] == 99
    assert flow.index == 8  # advanced past the last step → summary


@pytest.mark.asyncio
async def test_command_channels_selected_requires_a_channel(cmd_access):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 7
    step = es.CommandChannelsStep(flow)
    step.mode = "selected_channels"  # but no channels picked
    interaction = _interaction()

    await step.apply(interaction)

    # Won't silently lock the bot to zero channels — refuses, writes nothing.
    cmd_access.assert_not_awaited()
    interaction.response.send_message.assert_awaited_once()
    assert "channel" in interaction.response.send_message.await_args.args[0].lower()
    assert flow.index == 7  # did not advance


@pytest.mark.asyncio
async def test_command_channels_selected_applies_allow_list(cmd_access):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 7
    step = es.CommandChannelsStep(flow)
    step.mode = "selected_channels"
    step.channel_ids = [111, 222]

    await step.apply(_interaction())

    kwargs = cmd_access.await_args.kwargs
    assert kwargs["mode"] == "selected_channels"
    assert kwargs["channel_ids"] == [111, 222]
    assert flow.index == 8
    assert flow.applied and "2 channels" in flow.applied[0]


@pytest.mark.asyncio
async def test_command_channels_disabled_applies_mode_only(cmd_access):
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 7
    step = es.CommandChannelsStep(flow)
    step.mode = "disabled_except_bootstrap"

    await step.apply(_interaction())

    kwargs = cmd_access.await_args.kwargs
    assert kwargs["mode"] == "disabled_except_bootstrap"
    assert kwargs["channel_ids"] is None
    assert flow.index == 8


def test_command_channels_only_uses_known_modes():
    # Every offered mode must be a real stored Command Access mode, or the
    # service would reject it at runtime (mocked tests wouldn't catch that).
    from utils.db.command_access import KNOWN_MODES

    for mode, _label, _desc in es._CMD_ACCESS_CHOICES:
        assert mode in KNOWN_MODES


def test_command_channels_channel_picker_only_in_selected_mode():
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 7
    step = es.CommandChannelsStep(flow)
    # Default (all_channels): no channel picker shown.
    assert not any(isinstance(c, es._CmdAccessChannelSelect) for c in step.children)
    # Switching to "only chosen channels" reveals the allow-list picker.
    step.mode = "selected_channels"
    step.refresh_items()
    assert any(isinstance(c, es._CmdAccessChannelSelect) for c in step.children)


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------


def test_summary_lists_applied_changes():
    flow = es.EssentialFlow(_member(), _guild())
    flow.record_applied("Greetings on")
    flow.record_applied("Moderator role set")
    embed = es.EssentialSummaryView(flow).render()
    blob = (embed.description or "") + " ".join(f.value for f in embed.fields)
    assert "Greetings on" in blob
    assert "Moderator role set" in blob


# ---------------------------------------------------------------------------
# Extras menu + Check my setup (PR 2)
# ---------------------------------------------------------------------------


def _find(view, button_cls):
    """Return the first child of ``view`` that is an instance of ``button_cls``."""
    return next(c for c in view.children if isinstance(c, button_cls))


def test_summary_offers_extras_and_check_buttons():
    flow = es.EssentialFlow(_member(), _guild())
    view = es.EssentialSummaryView(flow)
    assert any(isinstance(c, es._ExtrasMenuButton) for c in view.children)
    assert any(isinstance(c, es._CheckSetupButton) for c in view.children)


def test_extras_embed_lists_every_feature_with_its_command():
    embed = es.build_extras_embed()
    names = " ".join(f.name for f in embed.fields)
    values = " ".join(f.value for f in embed.fields)
    for extra in es._EXTRAS:
        assert extra.label in names
        assert extra.command in values


@pytest.mark.asyncio
async def test_extras_button_opens_the_extras_menu():
    flow = es.EssentialFlow(_member(), _guild())
    summary = es.EssentialSummaryView(flow)
    button = _find(summary, es._ExtrasMenuButton)
    interaction = _interaction()

    await button.callback(interaction)

    interaction.response.edit_message.assert_awaited_once()
    new_view = interaction.response.edit_message.await_args.kwargs["view"]
    assert isinstance(new_view, es.ExtrasMenuView)


@pytest.mark.asyncio
async def test_extras_back_returns_to_summary():
    flow = es.EssentialFlow(_member(), _guild())
    extras = es.ExtrasMenuView(flow)
    button = _find(extras, es._BackToSummaryButton)
    interaction = _interaction()

    await button.callback(interaction)

    interaction.response.edit_message.assert_awaited_once()
    new_view = interaction.response.edit_message.await_args.kwargs["view"]
    assert isinstance(new_view, es.EssentialSummaryView)


@pytest.mark.asyncio
async def test_check_setup_button_requires_a_server():
    flow = es.EssentialFlow(_member(), _guild())
    summary = es.EssentialSummaryView(flow)
    button = _find(summary, es._CheckSetupButton)
    interaction = _interaction()
    interaction.guild = None

    await button.callback(interaction)

    interaction.response.send_message.assert_awaited_once()
    msg = interaction.response.send_message.await_args.args[0]
    assert "server" in msg.lower()


# ---------------------------------------------------------------------------
# Restart revive (migration 099)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_persist_progress_sets_step_when_not_done():
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 3
    with (
        patch("services.setup_session.set_essential_anchor", new=AsyncMock()) as step,
        patch("services.setup_session.clear_essential_anchor", new=AsyncMock()) as clr,
        patch("services.setup_session.finish_essential", new=AsyncMock()) as done,
    ):
        await flow.persist_progress()
    step.assert_awaited_once_with(1, None, 3, flow.progress())
    clr.assert_not_awaited()
    done.assert_not_awaited()


@pytest.mark.asyncio
async def test_persist_progress_finalizes_when_done():
    flow = es.EssentialFlow(_member(), _guild())
    flow.index = flow.total  # reached the summary
    with (
        patch("services.setup_session.set_essential_anchor", new=AsyncMock()) as step,
        patch("services.setup_session.clear_essential_anchor", new=AsyncMock()) as clr,
        patch("services.setup_session.finish_essential", new=AsyncMock()) as done,
    ):
        await flow.persist_progress()
    # Finished: clear the anchor + mark the session complete; no step write.
    clr.assert_awaited_once_with(1)
    done.assert_awaited_once_with(1)
    step.assert_not_awaited()


@pytest.mark.asyncio
async def test_resume_rebuilds_flow_at_saved_step():
    interaction = _interaction()
    interaction.guild = _guild()
    interaction.user = MagicMock()
    session = SimpleNamespace(essential_step=4)  # index 4 == LogChannelStep
    view = es.EssentialSetupResumeView()
    with (
        patch.object(es.discord, "Member", MagicMock),
        patch(
            "services.setup_session.resume_session",
            new=AsyncMock(return_value=session),
        ),
        patch("services.setup_access.can_apply_setup", return_value=True),
    ):
        await view.resume(interaction)

    interaction.response.edit_message.assert_not_awaited()
    assert interaction.followup.send.await_args.kwargs["ephemeral"]
    edited_view = interaction.followup.send.await_args.kwargs["view"]
    assert isinstance(edited_view, es.LogChannelStep)
    assert edited_view.flow.index == 4


@pytest.mark.asyncio
async def test_resume_denies_non_admin():
    interaction = _interaction()
    interaction.guild = _guild()
    interaction.user = MagicMock()
    view = es.EssentialSetupResumeView()
    with (
        patch.object(es.discord, "Member", MagicMock),
        patch(
            "services.setup_session.resume_session",
            new=AsyncMock(return_value=None),
        ),
        patch("services.setup_access.can_apply_setup", return_value=False),
    ):
        await view.resume(interaction)

    interaction.response.send_message.assert_awaited_once()
    interaction.response.edit_message.assert_not_awaited()


def test_build_resume_message_shows_human_step():
    embed, view = es.build_resume_message(SimpleNamespace(essential_step=4))
    assert isinstance(view, es.EssentialSetupResumeView)
    # 0-based step 4 → human-readable "step 5".
    assert "step 5" in (embed.description or "")


@pytest.mark.asyncio
async def test_open_in_setup_channel_records_essential_anchor():
    guild = _guild()
    member = _member()
    member.guild = guild
    channel = MagicMock()
    channel.name = "superbot-setup"
    channel.send = AsyncMock(return_value=MagicMock(id=4321))

    with (
        patch(
            "services.setup_session.resume_session",
            new=AsyncMock(return_value=None),
        ),
        patch("services.setup_session.set_setup_channel_id", new=AsyncMock()),
        patch(
            "services.setup_channel.ensure_setup_channel",
            new=AsyncMock(return_value=(channel, True)),
        ),
        patch(
            "services.setup_session.set_essential_anchor",
            new=AsyncMock(),
        ) as anchor,
        patch(
            "services.setup_session.mark_in_progress",
            new=AsyncMock(),
        ) as mip,
    ):
        ch, msg, reason = await es.open_essential_setup_in_setup_channel(guild, member)

    assert reason == "ok"
    # The flow message id + step 0 are recorded so the on-ready sweep can revive it.
    anchor.assert_awaited_once_with(
        guild.id,
        4321,
        0,
        es.setup_session.EssentialProgress(tuple(range(8)), (), False),
    )
    mip.assert_awaited_once_with(guild.id)


@pytest.mark.asyncio
async def test_revive_one_essential_flow_edits_message():
    message = MagicMock()
    message.edit = AsyncMock()
    channel = MagicMock(spec=es.discord.TextChannel)
    channel.fetch_message = AsyncMock(return_value=message)
    guild = SimpleNamespace(id=42, get_channel=MagicMock(return_value=channel))
    session = SimpleNamespace(
        essential_message_id=8000,
        setup_channel_id=7000,
        essential_step=2,
    )
    with (
        patch("services.setup_channel.workspace_is_private", return_value=True),
        patch(
            "services.setup_session.resume_session",
            new=AsyncMock(return_value=session),
        ),
    ):
        result = await es.revive_one_essential_flow(guild)

    assert result is True
    channel.fetch_message.assert_awaited_once_with(8000)
    assert isinstance(
        message.edit.await_args.kwargs["view"],
        es.EssentialSetupResumeView,
    )


@pytest.mark.asyncio
async def test_revive_one_essential_flow_clears_anchor_when_gone():
    resp = MagicMock()
    resp.status = 404
    channel = MagicMock(spec=es.discord.TextChannel)
    channel.fetch_message = AsyncMock(side_effect=es.discord.NotFound(resp, "gone"))
    guild = SimpleNamespace(id=42, get_channel=MagicMock(return_value=channel))
    session = SimpleNamespace(
        essential_message_id=8000,
        setup_channel_id=7000,
        essential_step=0,
    )
    with (
        patch(
            "services.setup_session.resume_session",
            new=AsyncMock(return_value=session),
        ),
        patch("services.setup_channel.workspace_is_private", return_value=True),
        patch(
            "services.setup_session.clear_essential_anchor",
            new=AsyncMock(),
        ) as clr,
    ):
        result = await es.revive_one_essential_flow(guild)

    assert result is False
    clr.assert_awaited_once_with(42)


@pytest.mark.asyncio
async def test_revive_one_essential_flow_noop_without_anchor():
    guild = SimpleNamespace(id=42)
    session = SimpleNamespace(essential_message_id=None, setup_channel_id=7000)
    with (
        patch("services.setup_channel.workspace_is_private", return_value=True),
        patch(
            "services.setup_session.resume_session",
            new=AsyncMock(return_value=session),
        ),
    ):
        result = await es.revive_one_essential_flow(guild)
    assert result is False


# ---------------------------------------------------------------------------
# Entry gate
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_entry_rejects_dm():
    interaction = _interaction()
    interaction.guild = None
    interaction.user = _member()
    await es.open_essential_setup(interaction)
    interaction.response.send_message.assert_awaited_once()
    assert "server" in interaction.response.send_message.await_args.args[0].lower()


@pytest.mark.asyncio
async def test_entry_rejects_non_admin():
    interaction = _interaction()
    interaction.guild = _guild()
    member = MagicMock()
    member.guild_permissions.administrator = False
    interaction.user = member
    # isinstance(member, discord.Member) must hold for the admin branch; patch it.
    with patch.object(es.discord, "Member", MagicMock):
        await es.open_essential_setup(interaction)
    interaction.response.send_message.assert_awaited_once()
    assert "admin" in interaction.response.send_message.await_args.args[0].lower()


# ---------------------------------------------------------------------------
# Separate setup channel — the flow opens in #superbot-setup, not in-channel
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_open_in_setup_channel_posts_flow_and_returns_ok():
    guild = _guild()
    member = _member()
    member.guild = guild
    channel = MagicMock()
    channel.name = "superbot-setup"
    channel.send = AsyncMock(return_value=MagicMock(id=123))

    with (
        patch(
            "services.setup_session.resume_session",
            new=AsyncMock(return_value=None),
        ),
        patch("services.setup_session.set_setup_channel_id", new=AsyncMock()),
        patch(
            "services.setup_channel.ensure_setup_channel",
            new=AsyncMock(return_value=(channel, True)),
        ),
    ):
        ch, msg, reason = await es.open_essential_setup_in_setup_channel(guild, member)

    assert reason == "ok"
    assert ch is channel
    channel.send.assert_awaited_once()
    # The posted message carries the first step's embed + an interactive view.
    assert channel.send.await_args.kwargs.get("view") is not None
    assert channel.send.await_args.kwargs.get("embed") is not None


@pytest.mark.asyncio
async def test_open_in_setup_channel_reports_no_channel_when_uncreatable():
    guild = _guild()
    member = _member()
    member.guild = guild

    with (
        patch(
            "services.setup_session.resume_session",
            new=AsyncMock(return_value=None),
        ),
        patch("services.setup_session.set_setup_channel_id", new=AsyncMock()),
        patch(
            "services.setup_channel.ensure_setup_channel",
            new=AsyncMock(return_value=(None, False)),
        ),
    ):
        ch, msg, reason = await es.open_essential_setup_in_setup_channel(guild, member)

    assert reason == "no_channel"
    assert ch is None
    assert msg is None


@pytest.mark.asyncio
async def test_open_essential_setup_slash_reviews_access_before_creating_a_workspace():
    interaction = _interaction()
    interaction.guild = _guild()
    member = MagicMock()
    member.guild_permissions.administrator = True
    interaction.user = member
    with (
        patch.object(es.discord, "Member", MagicMock),
        patch("views.setup.access.open_access", new_callable=AsyncMock) as review,
        patch.object(
            es, "open_essential_setup_in_setup_channel", new_callable=AsyncMock
        ) as create,
    ):
        await es.open_essential_setup(interaction)
    review.assert_awaited_once_with(interaction, interaction.client)
    create.assert_not_awaited()


@pytest.mark.asyncio
async def test_open_essential_setup_prefix_always_sends_only_a_private_launcher():
    ctx = SimpleNamespace(guild=_guild(), author=MagicMock(), send=AsyncMock())
    ctx.author.guild_permissions.administrator = True
    with (
        patch.object(es.discord, "Member", MagicMock),
        patch.object(
            es, "open_essential_setup_in_setup_channel", new_callable=AsyncMock
        ) as create,
    ):
        await es.open_essential_setup_prefix(ctx)

    ctx.send.assert_awaited_once()
    create.assert_not_awaited()
    assert "/setup" in ctx.send.await_args.args[0]
    assert "<#" not in ctx.send.await_args.args[0]
    assert "embed" not in ctx.send.await_args.kwargs
    view = ctx.send.await_args.kwargs["view"]
    assert [button.custom_id for button in view.children] == ["setup:start"]


# ---------------------------------------------------------------------------
# 2026-12-20 — setup offers to create the Staff role
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("step_cls", ["ModeratorsStep", "HelpDeskStep"])
async def test_create_staff_role_button_creates_and_selects(step_cls):
    flow = es.EssentialFlow(_member(), _guild())
    step = getattr(es, step_cls)(flow)
    button = _find(step, es._CreateStaffRoleButton)
    interaction = _interaction()
    applied = SimpleNamespace(
        applied=[SimpleNamespace(target_id=777)], first_error=None
    )
    with (
        patch(
            "services.role_lifecycle_service.RoleLifecycleService.apply",
            new=AsyncMock(return_value=applied),
        ) as apply_mock,
        patch.object(es, "safe_defer", new=AsyncMock(return_value=True)),
        patch.object(es, "safe_edit", new=AsyncMock(return_value=True)) as edit_mock,
    ):
        await button.callback(interaction)
    request = apply_mock.await_args.args[1]
    assert request.operation == "create" and request.name == "Staff"
    chosen = step.mod_role_id if step_cls == "ModeratorsStep" else step.staff_role_id
    assert chosen == 777
    edit_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_staff_role_reuses_an_existing_staff_role():
    guild = _guild()
    guild.roles = [SimpleNamespace(id=55, name="staff", managed=False)]
    flow = es.EssentialFlow(_member(), guild)
    step = es.HelpDeskStep(flow)
    button = _find(step, es._CreateStaffRoleButton)
    with (
        patch(
            "services.role_lifecycle_service.RoleLifecycleService.apply",
            new=AsyncMock(),
        ) as apply_mock,
        patch.object(es, "safe_defer", new=AsyncMock(return_value=True)),
        patch.object(es, "safe_edit", new=AsyncMock(return_value=True)),
    ):
        await button.callback(_interaction())
    apply_mock.assert_not_awaited()
    assert step.staff_role_id == 55


@pytest.mark.asyncio
async def test_reward_conflict_keeps_created_role_and_reports_prior_work(
    pipeline, role_automation, role_service
):
    from utils.db.roles import ThresholdConflictError

    flow = es.EssentialFlow(_member(), _guild())
    flow.index = 5
    step = es.RewardActivityStep(flow)
    step.phase = "roles"
    step.rewards = {"level", "time"}
    step.xp_rate = "active"
    role_service.apply.return_value = SimpleNamespace(
        applied=(SimpleNamespace(target_id=555),), first_error=""
    )
    role_automation.set_time_threshold.side_effect = ThresholdConflictError()
    interaction = _interaction()
    await step.apply(interaction)
    assert flow.index == 5
    assert step.role_source == "existing" and step.existing_role_id == 555
    message = interaction.followup.send.await_args.kwargs["content"]
    assert "created" in message and "XP rate" in message and "level reward" in message
    assert "Time Roles" in message and "XP Roles" in message
    await step.apply(_interaction())
    role_service.apply.assert_awaited_once()
