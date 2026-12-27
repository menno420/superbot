"""Setup faults found on 2026-12-25: double presses, a finish that never came,
a starter set that replaced choices, and a first button that asked one question.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from services.setup_review import DEFAULTS, FEATURES
from tests.unit.views.setup.test_essential_setup import _guild, _interaction, _member
from views.setup import essential_setup as es
from views.setup.access import AccessView


def _flow(index: int = 0) -> es.EssentialFlow:
    flow = es.EssentialFlow(_member(), _guild())
    flow.configure(frozenset(), manual=False, resume=None)
    flow.index = index
    return flow


def _button(view, label: str):
    return next(c for c in view.children if getattr(c, "label", None) == label)


@pytest.fixture(autouse=True)
def stores():
    """No database; ``chosen`` holds what this server saved itself."""
    chosen: dict[tuple[str, str], object] = {}

    async def resolve(_guild_id, subsystem, name, **_k):
        own = (subsystem, name) in chosen
        return SimpleNamespace(
            value=chosen.get((subsystem, name)),
            provenance="legacy_kv" if own else "default",
        )

    with (
        patch("services.settings_resolution.resolve_setting", new=resolve),
        patch.object(es._StepView, "load_saved", new=AsyncMock()),
        patch.object(es._StepView, "_set", new=AsyncMock()) as write,
        patch("services.setup_session.set_essential_anchor", new=AsyncMock()),
        patch("services.setup_session.clear_essential_anchor", new=AsyncMock()),
        patch("services.setup_session.finish_essential", new=AsyncMock()) as finish,
    ):
        yield SimpleNamespace(chosen=chosen, write=write, finish=finish)


# --- one press counts ---------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("step_cls", _flow()._steps)
@pytest.mark.parametrize("label", ["save", "skip"])
async def test_two_quick_presses_do_the_work_once(step_cls, label):
    flow = _flow()
    flow.index = start = flow._steps.index(step_cls)
    step = step_cls(flow)
    runs = 0

    async def work(interaction):
        nonlocal runs
        runs += 1
        await asyncio.sleep(0.01)
        await step.complete(interaction, "done")

    # The reward step saves through its first button when no reward is ticked.
    save = "on_next" if step_cls is es.RewardActivityStep else "apply"
    button = _button(step, step.skip_label if label == "skip" else "Save & continue")
    with patch.object(step, "skip" if label == "skip" else save, new=work):
        await asyncio.gather(
            button.callback(_interaction()), button.callback(_interaction())
        )
    assert runs == 1
    assert flow.index == start + 1


@pytest.mark.asyncio
async def test_two_quick_presses_make_one_staff_role():
    step = es.ModeratorsStep(_flow(2))

    async def make(*_a):
        await asyncio.sleep(0.01)
        return 4242

    with patch.object(es, "_ensure_staff_role", new=AsyncMock(side_effect=make)) as made:
        button = _button(step, "Create a Staff role for me")
        await asyncio.gather(
            button.callback(_interaction()), button.callback(_interaction())
        )
    assert made.await_count == 1
    assert step.mod_role_id == 4242


@pytest.mark.asyncio
async def test_a_failed_save_can_be_pressed_again_and_a_done_step_shows_the_next():
    flow = _flow(1)
    step = es.GreetMembersStep(flow)
    button = _button(step, "Save & continue")
    with patch.object(step, "apply", new=AsyncMock()) as apply:
        await button.callback(_interaction())
        await button.callback(_interaction())
        assert apply.await_count == 2

    await _button(step, step.skip_label).callback(_interaction())
    late = _interaction()
    await _button(step, step.skip_label).callback(late)
    assert flow.index == 2
    shown = late.followup.edit_message.await_args.kwargs["view"]
    assert isinstance(shown, es.ModeratorsStep)


# --- finishing ----------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("restart", [False, True])
async def test_a_starter_set_and_every_answer_is_a_finished_setup(stores, restart):
    flow = _flow()
    step = flow.current_view()
    step.server_type = "community"
    await step.apply(_interaction())
    if restart:
        progress, index = flow.progress(), flow.index
        flow = es.EssentialFlow(_member(), _guild())
        flow.configure(frozenset(), manual=False, resume=index, progress=progress)
    while not flow.done:
        await flow.current_view().complete(_interaction(), "done")
    assert es.EssentialSummaryView(flow).render().title == "✅ Setup complete"
    stores.finish.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_filtered_setup_is_not_a_finished_one(stores):
    flow = es.EssentialFlow(_member(), _guild())
    flow.configure(DEFAULTS, manual=False, resume=None)
    while not flow.done:
        await flow.current_view().complete(_interaction(), "done")
    assert es.EssentialSummaryView(flow).render().title == "Setup summary"
    stores.finish.assert_not_awaited()


# --- a starter set only fills gaps ----------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", [p.key for p in es._SERVER_TYPES])
async def test_a_starter_set_keeps_choices_and_never_switches_protection_off(
    stores, kind
):
    stores.chosen.update(
        {
            ("automod", "invites_enabled"): True,
            ("moderation", "dm_on_action"): False,
            ("xp", "xp_max"): 99,
        }
    )
    flow = _flow()
    step = flow.current_view()
    step.server_type = kind
    await step.apply(_interaction())
    writes = {c.args[:2]: c.args[2] for c in stores.write.await_args_list}
    assert writes and not set(writes) & set(stores.chosen)
    assert not any(subsystem == "xp" for subsystem, _ in writes)
    assert False not in writes.values()


@pytest.mark.asyncio
async def test_a_switched_off_filter_stays_off_and_spam_is_still_asked(stores):
    stores.chosen[("automod", "enabled")] = False
    flow = _flow()
    step = flow.current_view()
    step.server_type = "gaming"
    await step.apply(_interaction())
    assert ("automod", "enabled") not in [c.args[:2] for c in stores.write.await_args_list]
    assert es.BlockSpamStep not in flow.covered
    assert "own choices kept" in flow.applied[0]


# --- the first screen -----------------------------------------------------------


def _access(session, guild):
    member = MagicMock(id=99, guild=guild)
    report = MagicMock(missing=())
    report.summary.return_value = "ok"
    with patch("services.setup_access.can_apply_setup", return_value=True):
        return AccessView(member, session, report, DEFAULTS)


@pytest.mark.parametrize(
    ("session", "highlighted"),
    [
        (None, "All steps"),
        (SimpleNamespace(setup_status="in_progress", essential_step=None), "All steps"),
        (
            SimpleNamespace(setup_status="complete", essential_step=None),
            "Set up privately",
        ),
    ],
)
def test_a_new_server_sees_all_steps_highlighted(session, highlighted):
    view = _access(session, _guild())
    primary = [
        c.label
        for c in view.children
        if getattr(c, "style", None) == es.discord.ButtonStyle.primary
    ]
    assert primary == [highlighted]
    assert ("New here?" in view.text()) is (highlighted == "All steps")


@pytest.mark.parametrize("selected", [DEFAULTS, frozenset(FEATURES)])
def test_a_first_setup_asks_the_kind_of_server(selected):
    guidance = _access(None, _guild()).text()
    assert "what kind of server" in guidance
    assert "only works where" in guidance
    flow = es.EssentialFlow(_member(), _guild())
    flow.configure(selected, manual=False, resume=None, first_setup=True)
    assert isinstance(flow.current_view(), es.ServerTypeStep)

    # Without the right to clean up, a starter set cannot work: not offered.
    guild = _guild()
    guild.me.guild_permissions = es.discord.Permissions(view_channel=True)
    for channel in guild.text_channels:
        channel.permissions_for.side_effect = None
        channel.permissions_for.return_value = guild.me.guild_permissions
    guidance = _access(None, guild).text()
    assert "what kind of server" not in guidance
    assert "Manage Messages" in guidance and "Recheck access" in guidance
    flow = es.EssentialFlow(_member(), guild)
    flow.configure(selected, manual=False, resume=None, first_setup=True)
    assert not isinstance(flow.current_view(), es.ServerTypeStep)


@pytest.mark.parametrize("can_create", [True, False])
def test_the_staff_role_button_is_only_named_when_it_is_there(can_create):
    flow = _flow(2)
    flow.manual = not can_create
    step = es.ModeratorsStep(flow)
    there = any(isinstance(c, es._CreateStaffRoleButton) for c in step.children)
    assert there is can_create
    assert ("Create a Staff role for me" in step.render().description) is can_create
