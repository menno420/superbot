"""What a first-time owner hit in the live test of 2026-12-22, pinned.

* The first press of Start Setup ended in "didn't respond in time": Discord
  waits three seconds, and the work came before the answer.
* The starter set turned the spam filter on, and step 4 asked for it again.
* "More to set up" listed commands to type, with nothing to press.
* The help desk was on, with no way in for members and nobody in the new role.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from views.settings import destinations
from views.setup import essential_setup as es
from views.setup.launcher import (
    CARD_BUTTONS,
    MORE_BUTTONS,
    SetupLauncherView,
    _build_launcher_embed,
)


@pytest.fixture(autouse=True)
def nothing_chosen_yet():
    """A server that never saved a setting of its own."""
    with patch(
        "services.settings_resolution.resolve_setting", new=AsyncMock(return_value=None)
    ) as mock:
        yield mock


def _flow() -> es.EssentialFlow:
    guild = SimpleNamespace(
        id=1, name="Test", default_role=MagicMock(), me=None,
        get_channel=lambda _id: None, get_role=lambda _id: None, roles=(),
    )
    return es.EssentialFlow(SimpleNamespace(id=99), guild)


def _interaction() -> MagicMock:
    interaction = MagicMock()
    state = {"done": False}

    def _ack(*_a, **_k):
        state["done"] = True

    interaction.response.is_done = MagicMock(side_effect=lambda: state["done"])
    for name in ("defer", "send_message", "edit_message"):
        setattr(interaction.response, name, AsyncMock(side_effect=_ack))
    interaction.followup.send = AsyncMock()
    interaction.followup.edit_message = AsyncMock()
    return interaction


def _ready(step_cls):
    """The step with its required choice made."""
    flow = _flow()
    guild = flow.guild
    perms = discord.Permissions(
        view_channel=True, send_messages=True, embed_links=True, attach_files=True,
        manage_channels=True, manage_messages=True, read_message_history=True,
    )
    guild.me = SimpleNamespace(id=42, guild_permissions=perms)
    channel = MagicMock(spec=discord.TextChannel, id=5, guild=guild)
    channel.permissions_for.return_value = perms
    guild.text_channels = [channel]
    guild.get_channel = {5: channel}.get
    guild.get_role = {6: SimpleNamespace(id=6, guild=guild, name="Team")}.get
    step = step_cls(flow)
    for name, value in {
        "server_type": "community", "channel_id": 5, "mod_role_id": 6,
        "staff_role_id": 6,
    }.items():
        if hasattr(step, name):
            setattr(step, name, value)
    return step


# --- acknowledge first -------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "step_cls",
    [
        es.ServerTypeStep, es.GreetMembersStep, es.ModeratorsStep, es.BlockSpamStep,
        es.HelpDeskStep, es.CommandChannelsStep,
    ],
)
@pytest.mark.parametrize("fails", [False, True])
async def test_saving_a_step_answers_discord_before_it_writes(step_cls, fails):
    interaction = _interaction()
    answered: list[bool] = []
    from services.welcome_config import WelcomePolicy

    policy = WelcomePolicy()

    async def write(*_a, **_k):
        nonlocal policy
        answered.append(interaction.response.is_done())
        if fails:
            raise RuntimeError("database away")
        policy = WelcomePolicy(channel_id=5)
        return SimpleNamespace(event_emitted=True)

    step = _ready(step_cls)
    if isinstance(step, es.GreetMembersStep):
        guild = interaction.guild = step.flow.guild
        actor = interaction.user = step.flow.author
        actor.guild = guild
        guild.owner_id = actor.id
        guild.get_member = {actor.id: actor}.get
        step.preview = policy
        step.channel_name = guild.get_channel(5).name
    with (
        patch("services.welcome_config.load_policy", new=AsyncMock(side_effect=lambda _: policy)),
        patch.object(es.setup_session, "resume_session", new=AsyncMock(return_value=None)),
        patch("services.settings_mutation.SettingsMutationPipeline") as pipeline,
        patch("services.ticket_mutation.update_config", new=write),
        patch("services.command_access_service.set_policy", new=write),
        patch.object(es.EssentialFlow, "persist_progress", new=AsyncMock()),
        patch.object(
            es.EssentialFlow, "prepared_view",
            new=AsyncMock(return_value=MagicMock()),
        ),
    ):
        pipeline.return_value.set_value = write
        await step.apply(interaction)

    assert answered and all(answered)
    # A failed save still reaches the owner, through the followup.
    assert interaction.followup.send.await_count == int(fails)
    assert step.flow.index == (0 if fails else step.flow.index)


@pytest.mark.asyncio
async def test_start_setup_answers_discord_before_it_looks_up_the_session():
    interaction = _interaction()
    interaction.guild.id = 1
    interaction.guild_id = 1
    interaction.user = MagicMock(spec=discord.Member)
    interaction.user.guild = interaction.guild
    interaction.user.id = 40
    interaction.user.guild_permissions = discord.Permissions.none()
    interaction.guild.owner_id = 99
    answered: list[bool] = []

    async def slow(*_a):
        answered.append(interaction.response.is_done())
        return None

    with patch("services.setup_session.resume_session", new=slow):
        await SetupLauncherView()._start.callback(interaction)
    assert answered == [True]
    interaction.followup.send.assert_awaited_once()
    assert interaction.followup.send.await_args.kwargs["ephemeral"] is True


# --- the join card -----------------------------------------------------------


def _ids(view) -> set[str]:
    return {c.custom_id for c in view.children}


def test_join_card_has_one_clear_choice_and_the_rest_one_click_away():
    assert _ids(SetupLauncherView(shown=CARD_BUTTONS)) == CARD_BUTTONS
    assert _ids(SetupLauncherView(shown=MORE_BUTTONS)) == MORE_BUTTONS
    # The view registered at start-up answers every button, old cards included.
    assert _ids(SetupLauncherView()) == CARD_BUTTONS | MORE_BUTTONS


@pytest.mark.parametrize("status", [None, "pending", "in_progress", "complete"])
def test_join_card_shows_no_internal_words(status):
    session = status and SimpleNamespace(
        setup_status=status, last_readiness_score=40, current_step="hub",
    )
    embed = _build_launcher_embed(session)
    text = f"{embed.description} {embed.footer.text}".lower()
    for word in ("readiness", "in_progress", "pending", "owner-gated", "`hub`"):
        assert word not in text


# --- a starter set answers the spam question ----------------------------------


@pytest.mark.asyncio
async def test_starter_set_does_not_ask_for_the_spam_filter_again(monkeypatch):
    monkeypatch.setattr(es._StepView, "_set", AsyncMock())
    monkeypatch.setattr(es.EssentialFlow, "persist_progress", AsyncMock())
    monkeypatch.setattr(
        es.EssentialFlow, "prepared_view", AsyncMock(return_value=MagicMock())
    )
    step = _ready(es.ServerTypeStep)
    flow = step.flow
    await step.apply(_interaction())

    seen = []
    while not flow.done:
        seen.append((type(flow.current_view()), flow.step_counter()))
        flow.advance()
    assert es.BlockSpamStep not in [cls for cls, _ in seen]
    assert [count for _, count in seen] == [f"Step {n} of 7" for n in range(2, 8)]
    # And Back walks the same steps the other way.
    while flow.index > 0:
        flow.back()
        assert not isinstance(flow.current_view(), es.BlockSpamStep)


def test_skipping_the_starter_set_still_offers_the_spam_filter():
    flow = _flow()
    kinds = []
    while not flow.done:
        kinds.append(type(flow.current_view()))
        flow.advance()
    assert es.BlockSpamStep in kinds and len(kinds) == flow.total


def test_server_type_picker_keeps_showing_the_choice():
    step = es.ServerTypeStep(_flow())
    step.server_type = "gaming"
    step.refresh_items()
    picker = next(c for c in step.children if isinstance(c, discord.ui.Select))
    assert [o.value for o in picker.options if o.default] == ["gaming"]


def test_no_two_starter_sets_do_the_same_thing():
    sets = [(p.settings, p.xp_rate) for p in es._SERVER_TYPES]
    assert len(sets) == len(set(sets))


# --- what is left after setup -------------------------------------------------


def _button(view, label: str):
    return next((c for c in view.children if getattr(c, "label", "") == label), None)


def test_summary_says_what_only_the_owner_can_finish():
    flow = _flow()
    plain = es.EssentialSummaryView(flow)
    assert _button(plain, "Add the ticket button") is None
    assert "Left for you to do" not in [f.name for f in plain.render().fields]

    # Made at the help desk, with the moderators step skipped: live on 2026-12-22
    # this read "Give your helpers the <@&None> role".
    flow.help_desk_on, flow.staff_role_made, flow.staff_role_id = True, 6, None
    view = es.EssentialSummaryView(flow)
    left = next(f.value for f in view.render().fields if f.name.startswith("Left"))
    assert "<@&6>" in left and "Add the ticket button" in left
    assert _button(view, "Add the ticket button") is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("extra", es._EXTRAS, ids=lambda e: e.label)
async def test_every_extra_opens_its_panel_with_a_way_back(extra):
    view = es.ExtrasMenuView(_flow())
    select = next(c for c in view.children if isinstance(c, discord.ui.Select))
    interaction = _interaction()
    opened = AsyncMock(return_value=(discord.Embed(title="x"), discord.ui.View()))
    with (
        patch.object(type(select), "values", new=[extra.destination], create=True),
        patch.object(destinations, "open_destination", new=opened),
    ):
        await select.callback(interaction)

    assert opened.await_args.args[1] == extra.destination
    shown = interaction.followup.edit_message.await_args.kwargs["view"]
    assert _button(shown, "◀ More to set up") is not None


@pytest.mark.asyncio
async def test_an_extra_that_cannot_open_says_so_and_keeps_the_list():
    view = es.ExtrasMenuView(_flow())
    select = next(c for c in view.children if isinstance(c, discord.ui.Select))
    interaction = _interaction()
    refuse = AsyncMock(side_effect=destinations.DestinationError("Not now."))
    with (
        patch.object(type(select), "values", new=["settings:karma"], create=True),
        patch.object(destinations, "open_destination", new=refuse),
    ):
        await select.callback(interaction)
    assert interaction.followup.send.await_args.kwargs["content"] == "Not now."
    interaction.followup.edit_message.assert_not_awaited()
