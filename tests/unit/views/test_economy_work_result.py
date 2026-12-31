"""Regression tests for PR #1 — Economy → Work result navigation.

Before PR #1, after a successful job selection ``_JobSelect.callback``
disabled every child on ``_WorkSubView`` (including its ``↩ Back``
button) and then re-rendered the message with that disabled view —
the user landed on a dead-end result screen.

These tests pin the post-PR-#1 contract:

* On work completion the message is re-rendered with a fresh
  ``_WorkResultView`` (not the disabled-children ``_WorkSubView``).
* ``_WorkResultView`` carries a single ``↩ Back to Economy`` button
  with ``custom_id="economy:back"``, enabled, on row 0.
* The Back button returns to a fresh ``EconomyPanelView`` (not the
  stopped sub-view).
* Pre-completion cooldown and "not your menu" responses stay
  ephemeral.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest
from aiohttp import ClientPayloadError

from services.earning_service import WorkDone
from views.economy.work_panel import _JobSelect, _WorkResultView, _WorkSubView


def _author(id_: int = 1) -> MagicMock:
    author = MagicMock(spec=discord.Member)
    author.id = id_
    author.display_name = "tester"
    author.display_avatar = MagicMock(url="https://example/avatar.png")
    author.mention = f"<@{id_}>"
    return author


# ---------------------------------------------------------------------------
# _JobSelect.callback swaps to a fresh _WorkResultView, not a disabled sub-view
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_job_select_replaces_subview_with_fresh_result_view():
    """After a successful work transaction the response view must be a
    fresh ``_WorkResultView`` — not the dropdown sub-view with every
    child disabled. This pins the dead-end fix from Bug #2.

    The callback defers immediately (the service reads and writes a lot
    before the final edit), so the response edit lands via
    ``followup.edit_message`` rather than the inline
    ``response.edit_message``.
    """
    # ``janitor`` is a real job in cogs.economy._helpers.JOBS so the
    # _WorkSubView constructor (which looks up each available job in
    # the real dict to build the dropdown labels) succeeds. The
    # callback path then reads through patched DB / service helpers,
    # so the real-vs-patched JOBS distinction does not affect the
    # post-completion view swap that this test pins.
    sub_view = _WorkSubView(MagicMock(id=1), guild_id=2, available=["janitor"])
    select = next(c for c in sub_view.children if isinstance(c, _JobSelect))
    select._values = ["janitor"]  # type: ignore[attr-defined]

    interaction = MagicMock()
    interaction.user = _author(id_=1)
    interaction.guild_id = 2
    interaction.message = MagicMock()
    interaction.message.id = 1234
    # safe_defer: is_done() == False on first check → defer is called.
    # safe_edit: is_done() == True on the next check → followup path.
    interaction.response.is_done = MagicMock(side_effect=[False, True])
    interaction.response.defer = AsyncMock()
    interaction.followup.edit_message = AsyncMock()
    interaction.client = MagicMock()

    done = WorkDone(pay=100, xp=10, balance=500, times=1, level=1)
    with (
        patch(
            "views.economy.work_panel.earning_service.work",
            new=AsyncMock(return_value=done),
        ),
        patch(
            "views.economy.work_panel.post_log_embed",
            new_callable=AsyncMock,
        ),
    ):
        await select.callback(interaction)

    interaction.response.defer.assert_awaited_once()
    interaction.followup.edit_message.assert_awaited_once()
    kwargs = interaction.followup.edit_message.await_args.kwargs
    rendered_view = kwargs["view"]
    assert isinstance(
        rendered_view, _WorkResultView,
    ), f"Expected _WorkResultView after job completion, got {type(rendered_view).__name__}"
    assert kwargs["message_id"] == 1234
    mastery = next(f for f in kwargs["embed"].fields if f.name == "Job mastery")
    assert "+0% this time" in mastery.value
    assert "Next shift pays 50 🪙" in mastery.value


# ---------------------------------------------------------------------------
# _WorkResultView shape — Back button enabled with the canonical custom_id
# ---------------------------------------------------------------------------


def test_work_result_view_has_one_enabled_back_button():
    view = _WorkResultView(_author())
    buttons = [c for c in view.children if isinstance(c, discord.ui.Button)]
    assert len(buttons) == 1
    btn = buttons[0]
    assert btn.custom_id == "economy:back"
    assert btn.disabled is False
    assert btn.row == 0
    assert btn.label is not None and "Back to Economy" in btn.label


@pytest.mark.asyncio
async def test_work_result_view_rejects_other_user_ephemerally():
    """The result view is invoker-restricted; other users must get an
    ephemeral, not a panel edit.
    """
    view = _WorkResultView(_author(id_=1))
    other = MagicMock()
    other.id = 99
    interaction = MagicMock()
    interaction.user = other
    interaction.response.send_message = AsyncMock()

    allowed = await view.interaction_check(interaction)
    assert allowed is False
    interaction.response.send_message.assert_awaited_once()
    kwargs = interaction.response.send_message.await_args.kwargs
    assert kwargs.get("ephemeral") is True


# ---------------------------------------------------------------------------
# Back button rebuilds the EconomyPanelView
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_work_result_back_button_returns_to_economy_panel():
    """Clicking Back returns to a fresh ``EconomyPanelView`` with the
    economy overview embed.

    The back button is constructed via
    ``views.navigation.attach_back_button``, which calls the
    parent-builder closure and then routes the edit through
    ``response.edit_message`` (when the interaction is not yet
    deferred) or ``edit_original_response`` (when deferred). This
    test pins the not-yet-deferred path.
    """
    from views.economy.main_panel import EconomyPanelView

    view = _WorkResultView(_author(id_=1))
    btn = next(c for c in view.children if isinstance(c, discord.ui.Button))

    interaction = MagicMock()
    interaction.user = _author(id_=1)
    interaction.guild_id = 2
    interaction.response.is_done = MagicMock(return_value=False)
    interaction.response.defer = AsyncMock()
    interaction.response.edit_message = AsyncMock()

    with patch(
        "views.economy.work_panel._build_economy_embed",
        new_callable=AsyncMock,
        return_value=discord.Embed(title="Economy"),
    ):
        await btn.callback(interaction)

    interaction.response.edit_message.assert_awaited_once()
    kwargs = interaction.response.edit_message.await_args.kwargs
    assert isinstance(kwargs["view"], EconomyPanelView)


# ---------------------------------------------------------------------------
# #2 regression — the Work path propagates the hub back chain (no lost back)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_work_subview_back_re_attaches_grandparent_chain():
    """Opened with a back_target (e.g. back-to-Help from !economymenu), the
    Work sub-view's ↩ Back rebuilds Economy with the grandparent re-attached —
    the back button is no longer dropped mid-navigation.
    """
    from views.economy.main_panel import EconomyPanelView
    from views.navigation import BackTarget

    async def _grandparent_builder(_interaction):  # pragma: no cover - not invoked
        return discord.Embed(title="Help"), EconomyPanelView()

    grandparent = BackTarget(
        builder=_grandparent_builder,
        label="↩ Back to Help",
        custom_id="help:back",
    )
    sub = _WorkSubView(
        MagicMock(id=1), guild_id=2, available=["janitor"], back_target=grandparent,
    )
    # stored for further-down propagation (e.g. the result view)
    assert sub._back_target is grandparent
    back_btn = next(
        c
        for c in sub.children
        if isinstance(c, discord.ui.Button) and c.custom_id == "economy:work:back"
    )

    interaction = MagicMock()
    interaction.user = _author(id_=1)
    interaction.guild_id = 2
    interaction.response.is_done = MagicMock(return_value=False)
    interaction.response.defer = AsyncMock()
    interaction.response.edit_message = AsyncMock()

    with patch(
        "views.economy.work_panel._build_economy_embed",
        new_callable=AsyncMock,
        return_value=discord.Embed(title="Economy"),
    ):
        await back_btn.callback(interaction)

    rebuilt = interaction.response.edit_message.await_args.kwargs["view"]
    assert isinstance(rebuilt, EconomyPanelView)
    # chain_back re-attached the grandparent's back button + target on Economy:
    assert getattr(rebuilt, "_back_target", None) is grandparent
    assert any(
        isinstance(c, discord.ui.Button) and c.custom_id == "help:back"
        for c in rebuilt.children
    )


async def test_stale_job_gets_private_recovery_without_a_success_log(monkeypatch):
    from views.economy import work_panel as panel

    view = _WorkSubView(_author(), guild_id=2, available=["delivery_driver"])
    select = next(c for c in view.children if isinstance(c, _JobSelect))
    select._values = ["delivery_driver"]
    interaction = MagicMock()
    monkeypatch.setattr(panel, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(
        panel.earning_service, "work", AsyncMock(return_value=WorkDone(unavailable=True))
    )
    monkeypatch.setattr(panel, "safe_followup", AsyncMock())
    monkeypatch.setattr(panel, "post_log_embed", AsyncMock())
    await select.callback(interaction)
    panel.safe_followup.assert_awaited_once()
    assert panel.safe_followup.await_args.kwargs["ephemeral"]
    assert "No turn was used" in panel.safe_followup.await_args.args[1]
    panel.post_log_embed.assert_not_awaited()
    assert not view.is_finished()


@pytest.mark.parametrize("private", [False, True])
async def test_balance_never_replaces_a_shared_panel(monkeypatch, private):
    from views.economy import main_panel as panel

    view = panel.EconomyPanelView()
    interaction = MagicMock(user=_author(41), guild_id=2)
    interaction.message.flags.ephemeral = private
    interaction.response.is_done.return_value = False
    monkeypatch.setattr(panel.db, "get_coins", AsyncMock(return_value=12345))
    monkeypatch.setattr(panel.db, "get_xp", AsyncMock(return_value={"level": 9}))
    monkeypatch.setattr(panel, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(panel, "safe_followup", AsyncMock())
    monkeypatch.setattr(panel, "safe_edit", AsyncMock())

    await view.balance_btn.callback(interaction)

    panel.db.get_coins.assert_awaited_once_with(41, 2)
    if private:
        panel.safe_followup.assert_not_awaited()
        panel.safe_edit.assert_awaited_once()
        kwargs = panel.safe_edit.await_args.kwargs
        assert kwargs["view"] is view
    else:
        panel.safe_edit.assert_not_awaited()
        panel.safe_followup.assert_awaited_once()
        kwargs = panel.safe_followup.await_args.kwargs
        assert kwargs["ephemeral"] is True
        assert "view" not in kwargs
    assert "12,345" in kwargs["embed"].fields[0].value


@pytest.mark.parametrize("action", ["daily", "cooldown", "locked"])
async def test_refusals_leave_shared_economy_controls_in_place(monkeypatch, action):
    from views.economy import main_panel as panel

    view = panel.EconomyPanelView()
    interaction = MagicMock(user=_author(), guild_id=2)
    interaction.message.flags.ephemeral = False
    interaction.response.is_done.return_value = False
    monkeypatch.setattr(panel, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(panel, "safe_followup", AsyncMock())
    monkeypatch.setattr(panel, "safe_edit", AsyncMock())
    if action == "daily":
        claim = panel.earning_service.DailyClaim(wait=300)
        monkeypatch.setattr(
            panel.earning_service, "claim_daily", AsyncMock(return_value=claim)
        )
        await view.daily_btn.callback(interaction)
    else:
        monkeypatch.setattr(
            panel.db,
            "ensure_and_get_economy",
            AsyncMock(return_value={"last_worked": 0}),
        )
        monkeypatch.setattr(
            panel, "check_cooldown", lambda *_: (action == "cooldown", 300)
        )
        monkeypatch.setattr(panel, "_available_jobs", AsyncMock(return_value=[]))
        await view.work_btn.callback(interaction)
    panel.safe_edit.assert_not_awaited()
    panel.safe_followup.assert_awaited_once()
    assert panel.safe_followup.await_args.kwargs["ephemeral"] is True
    assert not view.is_finished()


@pytest.mark.parametrize("failed", [False, True])
async def test_two_viewers_of_unanchored_help_never_share_wallet(monkeypatch, failed):
    from core.runtime import message_anchor_manager
    from views.economy import main_panel as panel

    view = panel.EconomyPanelView()
    message = MagicMock(id=42)
    message.flags.ephemeral = False
    monkeypatch.setattr(
        message_anchor_manager, "get_by_message_id", AsyncMock(return_value=None)
    )
    monkeypatch.setattr(panel.db, "get_coins", AsyncMock(side_effect=[12345, 65432]))
    monkeypatch.setattr(panel.db, "get_xp", AsyncMock(return_value={"level": 1}))
    for uid, amount in [(41, "12,345"), (42, "65,432")]:
        press = MagicMock(user=_author(uid), guild_id=2, message=message)
        press.response.is_done.side_effect = [False, False, True]
        press.response.defer = AsyncMock()
        press.followup.send = AsyncMock()
        if failed:
            press.followup.send.side_effect = discord.NotFound(
                MagicMock(status=404), "expired"
            )
        assert await view.interaction_check(press)
        await view.balance_btn.callback(press)
        panel.db.get_coins.assert_awaited_with(uid, 2)
        press.followup.send.assert_awaited_once()
        data = press.followup.send.await_args.kwargs
        assert data["ephemeral"] is True
        assert amount in data["embed"].fields[0].value
        press.edit_original_response.assert_not_called()
        press.response.edit_message.assert_not_called()
        press.followup.edit_message.assert_not_called()
        message.edit.assert_not_called()
        press.channel.send.assert_not_called()


async def test_work_and_jobs_quote_the_same_capped_mastery_pay(monkeypatch):
    from utils.db import pool
    from views.economy import main_panel as panel

    press = MagicMock(user=_author(41), guild_id=2)
    monkeypatch.setattr(
        panel.db, "ensure_and_get_economy", AsyncMock(return_value={"last_worked": 0})
    )
    monkeypatch.setattr(panel.db, "get_xp", AsyncMock(return_value={"level": 1}))
    monkeypatch.setattr(panel.db, "get_inventory", AsyncMock(return_value={}))
    times = {"janitor": 16, "cashier": 117}
    bulk = AsyncMock(
        return_value=[dict(job_name=job, times_worked=n) for job, n in times.items()]
    )
    monkeypatch.setattr(pool, "fetchall", bulk)
    monkeypatch.setattr(
        panel.db,
        "get_job_times",
        AsyncMock(side_effect=lambda u, g, job: times.get(job, 0)),
    )
    _, view = await panel.work_panel(press)
    jobs, _ = await panel.jobs_panel(press)
    options = next(c for c in view.children if isinstance(c, _JobSelect)).options
    for option in options:
        pay = panel._job_pay(option.value, times.get(option.value, 0))
        assert f"{pay} 🪙" in option.description
        assert f"{pay} 🪙" in jobs.fields[0].value
    assert "117/100" not in jobs.fields[0].value
    assert bulk.await_count == 2
    assert all(call.args[1] == (41, 2) for call in bulk.await_args_list)
    panel.db.get_job_times.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["jobs", "work", "shop", "daily"])
@pytest.mark.parametrize("expired", [False, True])
async def test_two_members_keep_personal_economy_results_off_shared_help(
    monkeypatch, action, expired
):
    from views.economy import main_panel as panel

    hub = panel.EconomyPanelView()
    message = MagicMock(id=42)
    message.flags.ephemeral = False
    monkeypatch.setattr(panel.db, "get_inventory", AsyncMock(return_value={}))
    monkeypatch.setattr(
        panel.db, "get_xp", AsyncMock(side_effect=lambda uid, gid: {"level": uid})
    )
    monkeypatch.setattr(
        panel.db, "ensure_and_get_economy", AsyncMock(return_value={"last_worked": 0})
    )
    monkeypatch.setattr(panel, "_available_jobs", AsyncMock(return_value=["janitor"]))
    monkeypatch.setattr(panel, "job_progress", AsyncMock(return_value={}))
    monkeypatch.setattr(panel, "post_log_embed", AsyncMock())
    monkeypatch.setattr(
        panel.earning_service,
        "claim_daily",
        AsyncMock(
            side_effect=lambda uid, gid: panel.earning_service.DailyClaim(streak=uid)
        ),
    )
    for uid in (41, 42):
        press = MagicMock(user=_author(uid), guild_id=2, message=message, id=uid)
        press.response.is_done.return_value = False

        def deferred(press=press, **kwargs):
            press.response.is_done.return_value = True

        press.response.defer = AsyncMock(side_effect=deferred)
        press.response.send_message = AsyncMock()
        press.followup.send = AsyncMock()
        press.original_response = AsyncMock()
        send = press.response.send_message if action == "shop" else press.followup.send
        if expired:
            send.side_effect = discord.NotFound(MagicMock(status=404), "expired")
        await getattr(hub, action + "_btn").callback(press)
        send.assert_awaited_once()
        data = send.await_args.kwargs
        assert data["ephemeral"] is True
        if action in ("shop", "work"):
            assert data["view"].user_id == uid
            if not expired:
                result = press.original_response if action == "shop" else send
                assert data["view"].message is result.return_value
        elif action == "jobs":
            assert f"Your level: {uid}" in data["embed"].footer.text
        else:
            assert f"**{uid}**" in data["embed"].fields[1].value
            logged = panel.post_log_embed.await_args.args[-1]
            assert "streak" not in logged.description.lower()
        press.edit_original_response.assert_not_called()
        press.response.edit_message.assert_not_called()
        press.followup.edit_message.assert_not_called()
        message.edit.assert_not_called()
        press.channel.send.assert_not_called()
        assert not hub.is_finished()


@pytest.mark.asyncio
async def test_help_overview_reads_personal_status_only_in_private(monkeypatch):
    from types import SimpleNamespace

    from cogs.economy_cog import EconomyCog
    from views.economy import main_panel as panel

    read = AsyncMock(
        return_value={"last_worked": 0, "last_daily": 0, "daily_streak": 31}
    )
    monkeypatch.setattr(panel.db, "ensure_and_get_economy", read)
    cog = EconomyCog(MagicMock())
    press = MagicMock(user=_author(41), guild_id=2)
    press.message.flags.ephemeral = False
    opener = SimpleNamespace(user=press.user, guild_id=press.guild_id)
    shared, hub = await cog.build_help_menu_view(opener)
    assert "/economy" in shared.description
    press.response.edit_message = AsyncMock()
    await hub.overview_btn.callback(press)
    edited = press.response.edit_message.await_args.kwargs["embed"]
    assert edited.description == shared.description
    read.assert_not_awaited()
    press.message.flags.ephemeral = True
    personal, _ = await cog.build_help_menu_view(press)
    read.assert_awaited_once_with(41, 2)
    assert personal.fields[1].value == "31"


@pytest.mark.parametrize(
    ("edit_fault", "fallback_fault"),
    [
        (None, None),  # safe_edit reported failure
        (asyncio.TimeoutError, None),  # edit may have landed
        (ClientPayloadError, OSError),  # both acknowledgements lost
        (OSError, asyncio.TimeoutError),
    ],
)
async def test_paid_shift_has_one_private_receipt_fallback(
    monkeypatch, edit_fault, fallback_fault, caplog
):
    from views.economy import work_panel as panel

    view = _WorkSubView(_author(), guild_id=2, available=["janitor"])
    select = next(c for c in view.children if isinstance(c, _JobSelect))
    select._values = ["janitor"]
    interaction = MagicMock(user=_author())
    done = WorkDone(pay=50, xp=10, balance=12345, times=1, level=5, leveled_up=True)
    monkeypatch.setattr(panel.earning_service, "work", AsyncMock(return_value=done))
    monkeypatch.setattr(panel, "safe_defer", AsyncMock(return_value=True))
    edit = AsyncMock(return_value=False, side_effect=edit_fault)
    fallback = AsyncMock(side_effect=fallback_fault)
    monkeypatch.setattr(panel, "safe_edit", edit)
    monkeypatch.setattr(panel, "safe_followup", fallback)
    monkeypatch.setattr(panel, "post_log_embed", AsyncMock())

    await select.callback(interaction)

    panel.earning_service.work.assert_awaited_once_with(1, 2, "janitor")
    edit.assert_awaited_once()
    fallback.assert_awaited_once()
    receipt = fallback.await_args.kwargs
    assert receipt["ephemeral"] is True
    assert receipt["embed"] is edit.await_args.kwargs["embed"]
    assert "Level up!" in receipt["embed"].fields[-1].value
    assert "12345" not in str(receipt["embed"].to_dict())
    assert not view.is_finished()
    assert any(c.custom_id == "economy:work:back" and not c.disabled for c in view.children)
    interaction.channel.send.assert_not_called()
    panel.post_log_embed.assert_awaited_once()
    if fallback_fault:
        assert "Work receipt" in caplog.text
        assert "12345" not in caplog.text


@pytest.mark.parametrize("stage", ["edit", "fallback"])
async def test_receipt_cancellation_never_replays_a_shift(monkeypatch, stage):
    from views.economy import work_panel as panel

    view = _WorkSubView(_author(), guild_id=2, available=["janitor"])
    select = next(c for c in view.children if isinstance(c, _JobSelect))
    select._values = ["janitor"]
    done = WorkDone(pay=50, xp=10, times=1, level=1)
    monkeypatch.setattr(panel.earning_service, "work", AsyncMock(return_value=done))
    monkeypatch.setattr(panel, "safe_defer", AsyncMock(return_value=True))
    edit = AsyncMock(return_value=False, side_effect=asyncio.CancelledError if stage == "edit" else None)
    fallback = AsyncMock(side_effect=asyncio.CancelledError)
    monkeypatch.setattr(panel, "safe_edit", edit)
    monkeypatch.setattr(panel, "safe_followup", fallback)
    monkeypatch.setattr(panel, "post_log_embed", AsyncMock())

    message = MagicMock(id=7459, components=[], edit=AsyncMock())
    view.message = message
    with pytest.raises(asyncio.CancelledError):
        await select.callback(MagicMock(user=_author(), message=message))
    await view.on_timeout()
    message.edit.assert_not_awaited()
    panel.earning_service.work.assert_awaited_once_with(1, 2, "janitor")
    edit.assert_awaited_once()
    assert fallback.await_count == int(stage == "fallback")


async def test_paid_picker_timeout_cannot_overwrite_an_unconfirmed_result(monkeypatch, caplog):
    from views.economy import work_panel as panel

    view = _WorkSubView(_author(), guild_id=2, available=["janitor"])
    select = next(c for c in view.children if isinstance(c, _JobSelect))
    select._values = ["janitor"]
    message = MagicMock(id=7460, components=[], edit=AsyncMock())
    view.message = message

    async def stalled_edit(*args, **kwargs):
        # The result may be visible before the edit acknowledgement arrives.
        await view.on_timeout()
        return False

    work = AsyncMock(return_value=WorkDone(pay=50, xp=10, times=1, level=1))
    monkeypatch.setattr(panel.earning_service, "work", work)
    monkeypatch.setattr(panel, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(panel, "safe_edit", stalled_edit)
    monkeypatch.setattr(panel, "safe_followup", AsyncMock(return_value=None))
    monkeypatch.setattr(panel, "post_log_embed", AsyncMock())

    await select.callback(MagicMock(user=_author(), message=message))

    message.edit.assert_not_awaited()
    work.assert_awaited_once_with(1, 2, "janitor")
    panel.safe_followup.assert_awaited_once()
    assert panel.safe_followup.await_args.kwargs["ephemeral"]
    assert "Work receipt delivery unconfirmed after payment" in caplog.text
    panel.post_log_embed.assert_awaited_once()


@pytest.mark.parametrize(
    ("private", "edit", "delivery"),
    [
        (True, "ok", "unused"),
        (True, "refused", "ok"),
        (True, asyncio.TimeoutError, "ok"),
        (True, OSError, "missing"),
        (True, "refused", ClientPayloadError),
        (False, "unused", "ok"),
        (False, "unused", "missing"),
        (False, "unused", asyncio.TimeoutError),
    ],
)
async def test_daily_delivers_one_private_receipt_without_repaying(
    monkeypatch, caplog, private, edit, delivery
):
    from views.economy import main_panel as panel

    hub = panel.EconomyPanelView()
    press = MagicMock(user=_author(41), guild_id=2)
    press.message.flags.ephemeral = private
    claim = panel.earning_service.DailyClaim(amount=77, streak=31, balance=12345)
    pay = AsyncMock(return_value=claim)
    update = AsyncMock(
        return_value=edit == "ok", side_effect=edit if isinstance(edit, type) else None
    )
    send = AsyncMock(
        return_value=MagicMock() if delivery == "ok" else None,
        side_effect=delivery if isinstance(delivery, type) else None,
    )
    monkeypatch.setattr(panel.earning_service, "claim_daily", pay)
    monkeypatch.setattr(panel, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(panel, "safe_edit", update)
    monkeypatch.setattr(panel, "safe_followup", send)
    monkeypatch.setattr(panel, "post_log_embed", AsyncMock())

    await hub.daily_btn.callback(press)

    pay.assert_awaited_once_with(41, 2)
    assert update.await_count == int(private)
    assert send.await_count == int(delivery != "unused")
    if delivery != "unused":
        assert send.await_args.args[0] is press
        kwargs = send.await_args.kwargs
        assert kwargs["ephemeral"] is True and "view" not in kwargs
        assert "**+77**" in kwargs["embed"].fields[0].value
        assert "**31**" in kwargs["embed"].fields[1].value
        assert not kwargs["embed"].footer.text
    if delivery not in ("ok", "unused"):
        assert "Daily receipt delivery unconfirmed" in caplog.text
        assert "12345" not in caplog.text
    panel.post_log_embed.assert_awaited_once()
    assert "streak" not in panel.post_log_embed.await_args.args[-1].description.lower()
    press.channel.send.assert_not_called()
    assert not hub.is_finished()


@pytest.mark.parametrize("private", [False, True])
async def test_daily_receipt_cancellation_propagates_without_retry(monkeypatch, private):
    from views.economy import main_panel as panel

    press = MagicMock(user=_author(41), guild_id=2)
    press.message.flags.ephemeral = private
    pay = AsyncMock(return_value=panel.earning_service.DailyClaim(amount=77))
    monkeypatch.setattr(panel.earning_service, "claim_daily", pay)
    monkeypatch.setattr(panel, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(panel, "safe_edit", AsyncMock(side_effect=asyncio.CancelledError))
    monkeypatch.setattr(panel, "safe_followup", AsyncMock(side_effect=asyncio.CancelledError))
    monkeypatch.setattr(panel, "post_log_embed", AsyncMock())
    with pytest.raises(asyncio.CancelledError):
        await panel.EconomyPanelView().daily_btn.callback(press)
    pay.assert_awaited_once_with(41, 2)
    assert panel.safe_edit.await_count == int(private)
    assert panel.safe_followup.await_count == int(not private)


@pytest.mark.parametrize("route", ["private", "cleared", "forbidden"])
async def test_daily_staff_delivery_rechecks_binding_after_role_lookup(monkeypatch, route):
    """Run the actual logging path after the private receipt, including a concurrent clear."""
    from core.runtime import config_arbitration
    from services import server_logging as logs, setup_capabilities as caps
    from views.economy import main_panel as panel

    press = MagicMock(user=_author(41), guild_id=2)
    press.message.flags.ephemeral = True
    guild = press.client.get_guild.return_value
    guild.id = 2
    channel = MagicMock(spec=discord.TextChannel, id=900)
    channel.send = AsyncMock()
    if route == "forbidden":
        channel.send.side_effect = discord.Forbidden(MagicMock(status=403), "denied")
    guild.get_channel.return_value = channel
    bound = MagicMock(value=900, source="binding")
    cleared = MagicMock(value=None, source="binding")
    choice = AsyncMock(side_effect=[bound, cleared if route == "cleared" else bound])
    monkeypatch.setattr(config_arbitration, "get_economy_log_channel", choice)
    monkeypatch.setattr(logs, "log_staff_roles", AsyncMock(return_value=[MagicMock()]))
    checks = MagicMock(side_effect=[
        MagicMock(status=caps.Status.RESTRICTED, available=False), MagicMock(available=True)
    ])
    monkeypatch.setattr(caps, "assess", checks)
    bump = MagicMock()
    monkeypatch.setattr(logs, "_bump", bump)
    pay = AsyncMock(return_value=panel.earning_service.DailyClaim(amount=77, streak=31, balance=12345))
    monkeypatch.setattr(panel.earning_service, "claim_daily", pay)
    monkeypatch.setattr(panel, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(panel, "safe_edit", AsyncMock(return_value=True))
    monkeypatch.setattr(panel, "safe_followup", AsyncMock())
    await panel.EconomyPanelView().daily_btn.callback(press)
    pay.assert_awaited_once_with(41, 2)
    panel.safe_edit.assert_awaited_once()
    panel.safe_followup.assert_not_awaited()
    press.channel.send.assert_not_called()
    assert choice.await_count == 2
    if route == "cleared":
        channel.send.assert_not_awaited()
        bump.assert_not_called()
    else:
        channel.send.assert_awaited_once()
        embed = channel.send.await_args.kwargs["embed"]
        assert "+77" in embed.description and "12345" not in str(embed.to_dict())
        assert "streak" not in embed.description.lower()
        bump.assert_called_once_with("sent_total" if route == "private" else "permission_error")
