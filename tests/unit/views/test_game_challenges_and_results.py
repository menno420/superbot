"""Bets, sign-ups and finished games: what went wrong for members on 2026-12-25.

Coins vanished when a second bet overwrote the first, old "Play again" buttons greyed
out the next game, and a full inventory did not open.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from cogs.inventory_cog import _CATEGORY_ORDER, UnifiedInventoryView
from core.runtime import interaction_helpers
from services import economy_service
from services import game_wager_workflow as wagers
from views.blackjack import pvp_view, solo_view
from views.games import blackjack_panel
from views.mining import vault_panel
from views.rps import pvp_challenge, pvp_play, solo_play


def _member(uid: int) -> MagicMock:
    member = MagicMock(spec=discord.Member)
    member.id, member.mention, member.display_name = uid, f"<@{uid}>", str(uid)
    member.bot = False
    return member


def _press(*, private: bool = False) -> MagicMock:
    press = MagicMock()
    press.guild_id, press.channel_id = 1, 5
    press.user = _member(1)
    press.message = MagicMock(id=99)
    press.message.flags = SimpleNamespace(ephemeral=private)
    press.message.add_reaction = AsyncMock()
    press.response.is_done = MagicMock(return_value=False)
    for name in ("send_message", "edit_message", "defer"):
        setattr(press.response, name, AsyncMock())
    press.channel.send = AsyncMock()
    press.original_response = AsyncMock(return_value=MagicMock(add_reaction=AsyncMock()))
    return press


async def _slow_edit(*_a, **_k) -> bool:
    await asyncio.sleep(0.01)
    return True


@pytest.mark.asyncio
async def test_two_presses_on_accept_start_one_blackjack_match(monkeypatch):
    start = AsyncMock()
    monkeypatch.setattr(pvp_view, "safe_edit", _slow_edit)
    monkeypatch.setattr(pvp_view, "_start_pvp", start)
    view = pvp_view._ChallengeView(_member(1), _member(2), 1, 100)
    await asyncio.gather(*(view.accept.callback(_press()) for _ in range(2)))
    assert start.await_count == 1


@pytest.mark.asyncio
async def test_two_presses_on_accept_take_one_rps_bet(monkeypatch):
    bet = AsyncMock()
    monkeypatch.setattr(pvp_challenge, "safe_edit", _slow_edit)
    monkeypatch.setattr(pvp_challenge.game_wager_workflow, "open_pvp_wager", bet)
    monkeypatch.setattr(pvp_challenge.game_state_service, "save", AsyncMock())
    view = pvp_challenge._RpsPvpChallengeView(_member(1), _member(2), 1, 100)
    presses = [_press(), _press()]
    await asyncio.gather(*(view.accept.callback(press) for press in presses))
    sent = [press.channel.send.await_args for press in presses if press.channel.send.await_count]
    assert len(sent) == 1
    sent[0].kwargs["view"].pending.release()
    assert bet.await_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "module",
    [pvp_view, pvp_challenge],
)
async def test_accept_can_be_pressed_again_when_discord_refused_the_first(
    monkeypatch, module
):
    monkeypatch.setattr(module, "safe_edit", AsyncMock(return_value=False))
    cls = getattr(module, "_ChallengeView", None) or module._RpsPvpChallengeView
    view = cls(_member(1), _member(2), 1, 100)
    await view.accept.callback(_press())
    assert not view.is_settled


@pytest.mark.asyncio
async def test_a_second_bet_in_the_same_channel_is_refused(monkeypatch):
    rolled_back = []

    @asynccontextmanager
    async def transaction():
        try:
            yield object()
        except Exception:
            rolled_back.append(True)
            raise

    save = AsyncMock()
    monkeypatch.setattr(wagers.db, "transaction", transaction)
    monkeypatch.setattr(economy_service, "debit_in_txn", AsyncMock(return_value=0))
    monkeypatch.setattr(wagers.game_state_service, "save", save)
    monkeypatch.setattr(
        wagers.game_state_service,
        "has_checkpoint",
        AsyncMock(return_value=True),
    )
    with pytest.raises(wagers.WagerAlreadyOpenError):
        await wagers.open_pvp_wager(
            guild_id=1,
            channel_id=5,
            subsystem="s",
            version=1,
            p1_id=1,
            p2_id=3,
            stake=100,
            reason="r",
        )
    assert rolled_back
    save.assert_not_awaited()


def _finished_games():
    one, two = _member(1), _member(2)
    solo = solo_view._BlackjackSoloResultView.__init__
    count = solo.__code__.co_argcount - 1
    args = [1, 1, 0, *([None] * 9)][:count]
    return [
        lambda: solo_view._BlackjackSoloResultView(*args),
        lambda: solo_play._RpsSoloResultView(one, 1, 0),
        lambda: pvp_play._RpsPvpResultView(one, two),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("which", range(3))
async def test_a_finished_game_leaves_the_next_screen_alone(monkeypatch, which):
    monkeypatch.setattr(interaction_helpers, "_shown", type(interaction_helpers._shown)())
    view = _finished_games()[which]()
    view.message = MagicMock(id=700 + which, edit=AsyncMock())
    interaction_helpers._note_shown(700 + which, discord.ui.View())
    await view.on_timeout()
    view.message.edit.assert_not_awaited()

    alone = _finished_games()[which]()
    alone.message = MagicMock(id=800 + which, edit=AsyncMock())
    await alone.on_timeout()
    alone.message.edit.assert_awaited_once()


@pytest.mark.asyncio
async def test_the_inventory_opens_with_every_kind_of_item():
    grouped = {c: [("x", 1, {})] for c in (*_CATEGORY_ORDER, "Other")}
    assert len(grouped) > 5
    view = UnifiedInventoryView(_member(1), _member(1), grouped)
    assert all(any(c in (b.label or "") for b in view.children) for c in grouped)


@pytest.mark.asyncio
async def test_the_vault_names_the_price_before_the_press(monkeypatch):
    monkeypatch.setattr(vault_panel.db, "get_vault", AsyncMock(return_value={}))
    level = AsyncMock(return_value=0)
    monkeypatch.setattr(vault_panel.db, "get_vault_level", level)
    assert "**2,000** 🪙" in (await vault_panel.build_vault_embed(1, 1)).description
    level.return_value = vault_panel.capacity.MAX_VAULT_LEVEL
    assert "upgrade" not in (await vault_panel.build_vault_embed(1, 1)).description


@pytest.mark.asyncio
@pytest.mark.parametrize("private", [True, False])
async def test_everybody_sees_a_blackjack_sign_up(monkeypatch, private):
    tournament = SimpleNamespace(reg_message=None)
    result = SimpleNamespace(
        embed=discord.Embed(),
        view=discord.ui.View(),
        tournament=tournament,
        ephemeral_message=None,
    )
    monkeypatch.setattr(
        blackjack_panel, "open_blackjack_tournament", AsyncMock(return_value=result)
    )
    monkeypatch.setattr(
        blackjack_panel.command_reach, "public_refusal", AsyncMock(return_value=None)
    )
    press = _press(private=private)
    press.user.guild_permissions = discord.Permissions(administrator=True)
    await blackjack_panel._BlackjackTournamentOpenButton().callback(press)
    if private:
        assert "ephemeral" not in press.response.send_message.await_args.kwargs
        assert tournament.reg_message is press.original_response.return_value
    else:
        press.response.edit_message.assert_awaited_once()
        assert tournament.reg_message is press.message


@pytest.mark.asyncio
async def test_a_sign_up_is_not_opened_where_blackjack_is_off(monkeypatch):
    opened = AsyncMock()
    monkeypatch.setattr(blackjack_panel, "open_blackjack_tournament", opened)
    monkeypatch.setattr(
        blackjack_panel.command_reach, "public_refusal", AsyncMock(return_value="No.")
    )
    press = _press(private=True)
    press.user.guild_permissions = discord.Permissions(administrator=True)
    await blackjack_panel._BlackjackTournamentOpenButton().callback(press)
    opened.assert_not_awaited()
    assert press.response.send_message.await_args.kwargs == {"ephemeral": True}


@pytest.mark.asyncio
async def test_blackjack_respects_a_member_who_wants_no_challenges(monkeypatch):
    monkeypatch.setattr(
        blackjack_panel.member_menu, "allows_challenges", AsyncMock(return_value=False)
    )
    press = _press()
    await blackjack_panel._spawn_pvp(press, _member(2), 0)
    assert "isn't available" in press.response.send_message.await_args.args[0]
    press.response.edit_message.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("private", [False, True])
async def test_blackjack_registration_rechecks_admin_after_open(monkeypatch, private):
    opened = AsyncMock()
    monkeypatch.setattr(blackjack_panel, "open_blackjack_tournament", opened)
    monkeypatch.setattr("views.base.is_platform_owner", lambda _uid: False)
    press = _press(private=private)
    panel = blackjack_panel._BlackjackTournamentSubView(
        press.user, is_admin=True, has_active=False
    )
    button = next(
        item
        for item in panel.children
        if isinstance(item, blackjack_panel._BlackjackTournamentOpenButton)
    )
    press.user.guild_permissions = discord.Permissions.none()
    assert await panel.interaction_check(press)
    await button.callback(press)
    opened.assert_not_awaited()
    press.response.edit_message.assert_not_awaited()
    press.response.send_message.assert_awaited_once()
    assert press.response.send_message.await_args.kwargs["ephemeral"]
    assert "administrator" in press.response.send_message.await_args.args[0]


@pytest.mark.asyncio
async def test_queued_double_cannot_charge_after_hit(monkeypatch):
    saving, release = asyncio.Event(), asyncio.Event()

    async def hold_save(_game):
        saving.set()
        await release.wait()

    charge, notice = AsyncMock(), AsyncMock()
    monkeypatch.setattr(solo_view, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(solo_view, "safe_followup", notice)
    monkeypatch.setattr(solo_view, "safe_edit", AsyncMock())
    monkeypatch.setattr(solo_view, "_save_game_state", hold_save)
    monkeypatch.setattr(wagers, "raise_stake", charge)
    game = solo_view._Game(1, 1, 10, channel_id=5)
    game.player, game.deck = ["4 H", "5 S"], ["3 C", "2 D"]
    view = solo_view.BlackjackView(game)
    assert not view.double_btn.disabled
    hitting = asyncio.create_task(view.hit_btn.callback(_press()))
    try:
        await asyncio.wait_for(saving.wait(), 2)
        await asyncio.wait_for(view.double_btn.callback(_press()), 2)
        charge.assert_not_awaited()
        assert view.double_btn.disabled
        assert notice.await_args.kwargs["ephemeral"]
        assert game.player == ["4 H", "5 S", "2 D"]
        assert not game.doubled and not view._over
    finally:
        release.set()
        await hitting


@pytest.mark.asyncio
async def test_opening_double_only_charges_once(monkeypatch):
    charge = AsyncMock()
    monkeypatch.setattr(wagers, "raise_stake", charge)
    monkeypatch.setattr(solo_view, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(solo_view, "_save_game_state", AsyncMock())
    game = solo_view._Game(1, 1, 10, channel_id=5)
    game.player, game.deck = ["4 H", "5 S"], ["2 D"]
    view = solo_view.BlackjackView(game)
    monkeypatch.setattr(view, "_stand", AsyncMock())
    await asyncio.gather(*(view.double_btn.callback(_press()) for _ in range(2)))
    charge.assert_awaited_once()
    assert charge.await_args.kwargs["extra"] == game.bet
    assert game.doubled and len(game.player) == 3
    view._stand.assert_awaited_once()


@pytest.mark.asyncio
async def test_same_channel_rps_blocks_overlap_until_pending_clear(monkeypatch):
    save, clear, wager = AsyncMock(), AsyncMock(), AsyncMock()
    monkeypatch.setattr(pvp_challenge, "safe_edit", _slow_edit)
    monkeypatch.setattr(pvp_challenge.game_state_service, "save", save)
    monkeypatch.setattr(pvp_challenge.game_state_service, "clear", clear)
    monkeypatch.setattr(pvp_challenge.game_wager_workflow, "open_pvp_wager", wager)

    async def accept(other, stake=0):
        press = _press()
        press.channel.id = press.channel_id
        view = pvp_challenge._RpsPvpChallengeView(_member(11), _member(other), 1, stake)
        await view.accept.callback(press)
        if press.channel.send.await_count:
            return press.channel.send.await_args.kwargs["view"]
        return None

    hits = await asyncio.gather(accept(12), accept(13))
    play, = [v for v in hits if v]
    save.assert_awaited_once()
    assert await accept(14, 100) is None
    wager.assert_not_awaited()
    play.message.edit = AsyncMock()
    play.channel.send = AsyncMock()
    await play.on_timeout()
    clear.assert_awaited_once()
    rematch = await accept(12)
    assert rematch is not None
    play.pending.release()
    assert await accept(13) is None
    rematch.pending.release()


@pytest.mark.asyncio
async def test_cancelled_challenge_frees_both_players(monkeypatch):
    from views.rps._helpers import PendingMatch

    monkeypatch.setattr(pvp_challenge, "safe_edit", AsyncMock(side_effect=asyncio.CancelledError))
    view = pvp_challenge._RpsPvpChallengeView(_member(21), _member(22), 1, 0)
    with pytest.raises(asyncio.CancelledError):
        await view.accept.callback(_press())
    match = PendingMatch(1, 5, 22, 21)
    assert match.acquire()
    try:
        assert not PendingMatch(1, 5, 24, 21).acquire()
        for guild, channel in ((1, 6), (2, 5)):
            independent = PendingMatch(guild, channel, 21, 22)
            assert independent.acquire()
            independent.release()
    finally:
        match.release()


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [asyncio.CancelledError, OSError])
async def test_free_rps_failed_picker_clears_before_readmission(monkeypatch, error):
    from views.rps._helpers import PendingMatch

    edits = AsyncMock(return_value=True)
    save = AsyncMock()
    cleared = []

    async def clear(**key):
        assert not PendingMatch(1, 5, 32, 33).acquire()
        cleared.append(key)

    monkeypatch.setattr(pvp_challenge, "safe_edit", edits)
    monkeypatch.setattr(pvp_challenge.game_state_service, "save", save)
    monkeypatch.setattr(pvp_challenge.game_state_service, "clear", clear)
    press = _press()
    press.channel.id = press.channel_id
    press.message.edit = AsyncMock()
    press.channel.send.side_effect = error
    view = pvp_challenge._RpsPvpChallengeView(_member(32), _member(31), 1, 0)
    with pytest.raises(error):
        await view.accept.callback(press)
    save.assert_awaited_once()
    assert cleared == [{
        "guild_id": 1, "user_id": 31, "channel_id": 5,
        "subsystem": pvp_challenge.RPS_PVP_PENDING_SUBSYSTEM,
    }]
    assert press.channel.send.await_args.kwargs["view"].is_finished()
    assert "cancelled" in press.message.edit.await_args.kwargs["content"].lower()
    assert press.message.edit.await_args.kwargs["view"] is None
    match = PendingMatch(1, 5, 31, 32)
    assert match.acquire()
    match.release()


@pytest.mark.asyncio
async def test_cancelled_free_checkpoint_never_posts_a_picker(monkeypatch):
    from views.rps._helpers import PendingMatch

    clear = AsyncMock()
    monkeypatch.setattr(pvp_challenge, "safe_edit", AsyncMock(return_value=True))
    monkeypatch.setattr(pvp_challenge.game_state_service, "save", AsyncMock(side_effect=asyncio.CancelledError))
    monkeypatch.setattr(pvp_challenge.game_state_service, "clear", clear)
    press = _press()
    press.message.edit = AsyncMock(side_effect=OSError)
    press.channel.id = press.channel_id
    view = pvp_challenge._RpsPvpChallengeView(_member(41), _member(42), 1, 0)
    with pytest.raises(asyncio.CancelledError):
        await view.accept.callback(press)
    press.channel.send.assert_not_awaited()
    clear.assert_awaited_once()
    match = PendingMatch(1, 5, 41, 42)
    assert match.acquire()
    match.release()


@pytest.mark.asyncio
async def test_missing_rps_channel_cannot_start_a_checkpoint(monkeypatch):
    save = AsyncMock()
    monkeypatch.setattr(pvp_challenge, "safe_edit", AsyncMock(return_value=True))
    monkeypatch.setattr(pvp_challenge.game_state_service, "save", save)
    press = _press()
    press.channel = None
    view = pvp_challenge._RpsPvpChallengeView(_member(41), _member(42), 1, 0)
    await view.accept.callback(press)
    save.assert_not_awaited()
