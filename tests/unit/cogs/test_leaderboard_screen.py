"""The leaderboard screen: choices, own place, and "Hide me"."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from cogs import leaderboard_cog as lb
from services import score_service
from services.rank_providers import Standing, get_provider

pytestmark = pytest.mark.usefixtures("scorebook")


@pytest.fixture(autouse=True)
def _text_board(monkeypatch):
    # These are screen tests. Never read a live picture setting or load avatars.
    monkeypatch.setattr(lb.pictures, "may_attach", lambda *_: False)
    monkeypatch.setattr(lb.pictures, "may_choose", AsyncMock(return_value=False))


def _guild() -> MagicMock:
    guild = MagicMock(spec=discord.Guild)
    guild.id = 42
    guild.chunked = False
    guild.get_member = lambda uid: MagicMock(display_name=f"M{uid}")
    return guild


def _member(user_id: int = 2) -> SimpleNamespace:
    return SimpleNamespace(id=user_id, display_name=f"M{user_id}")


def _rows(*scores: int) -> list[Standing]:
    return [Standing(i, n, f"{n} x", f"{n} x") for i, n in enumerate(scores, start=1)]


@pytest.mark.parametrize(
    ("scores", "member", "line"),
    [
        ((30, 20), 1, "M: #1 · 30 x · 10 ahead of #2"),
        ((30, 20), 2, "M: #2 · 20 x · 10 behind #1"),
        ((30, 30), 2, "M: #2 · 30 x · level with #1"),
        ((30, 30), 1, "M: #1 · 30 x · level with #2"),
        ((30,), 1, "M: #1 · 30 x"),
        ((30,), 9, "M is not on this board yet."),
    ],
)
def test_own_place(scores, member, line):
    assert lb.own_place("M", member, _rows(*scores)) == line


def _labels(view: lb.LeaderboardView) -> list[str]:
    return [c.label for c in view.children if isinstance(c, discord.ui.Button)]


@pytest.mark.asyncio
async def test_the_screen_keeps_what_was_chosen(scorebook):
    scorebook.rows = [(1, 30), (2, 20)]
    board = get_provider("jobs")
    with patch.object(type(board), "details", AsyncMock(return_value=["miner"])):
        embed, view, _ = await lb.build_screen(
            _guild(),
            MagicMock(),
            _member(),
            board,
            period=score_service.WEEK,
            detail="miner",
            private=True,
        )
    assert embed.title == "💼 Work Leaderboard · Miner · This week"
    assert embed.footer.text == "M2: #2 · 20 shifts · 10 behind #1"
    selects = [c for c in view.children if isinstance(c, discord.ui.Select)]
    assert [o.value for s in selects for o in s.options if o.default] == [
        "jobs",
        "miner",
    ]
    week = next(c for c in view.children if getattr(c, "label", "") == "This week")
    assert week.disabled
    assert "Hide me" in _labels(view)
    assert all(len(s.options) <= 25 for s in selects)


@pytest.mark.asyncio
async def test_a_hidden_member_sees_no_place_and_can_come_back(scorebook):
    scorebook.rows = [(1, 30), (2, 20)]
    scorebook.hidden = {2}
    embed, view, _ = await lb.build_screen(
        _guild(),
        MagicMock(),
        _member(),
        get_provider("jobs"),
        private=True,
    )
    assert "M2" not in embed.description
    assert embed.footer.text == "M2 is hidden from the leaderboards."
    assert "Show me" in _labels(view)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("hidden", "changes"),
    [
        (False, [("leaderboard", "hidden")]),
        # The XP switch in the profile hides too; "Show me" must really show.
        (True, [("leaderboard", "public"), ("xp", "public")]),
    ],
)
async def test_the_hide_button_changes_only_the_presser(hidden, changes):
    view = lb.LeaderboardView(
        _guild(),
        MagicMock(),
        _member(),
        provider=get_provider("xp"),
        hidden=hidden,
        private=True,
    )
    view.show = AsyncMock()
    button = next(c for c in view.children if isinstance(c, lb._HideButton))
    interaction = MagicMock()
    interaction.user.id = 2
    interaction.followup.send = AsyncMock()
    pipeline = MagicMock(set_visibility=AsyncMock())
    with (
        patch.object(lb, "_PIPELINE", pipeline),
        patch.object(
            lb,
            "safe_defer",
            AsyncMock(return_value=True),
        ),
    ):
        await button.callback(interaction)
    calls = [c.kwargs for c in pipeline.set_visibility.await_args_list]
    assert [(c["subsystem"], c["visibility"]) for c in calls] == changes
    assert {(c["user_id"], c["actor_id"]) for c in calls} == {(2, 2)}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("invoked", "words", "category", "period"),
    [
        ("leaderboard", ("fishing", "week"), "fishing", "week"),
        ("leaderboard", ("month", "quiz"), "quiz", "month"),
        ("minelb", ("week",), "mining", "week"),
        ("lb", ("fishing",), "fishing", "all"),  # used to show XP
        ("lb", (), "xp", "all"),
    ],
)
async def test_the_command_reads_a_category_and_a_period(
    invoked,
    words,
    category,
    period,
):
    ctx = MagicMock(invoked_with=invoked, send=AsyncMock())
    screen = AsyncMock(return_value=(MagicMock(), MagicMock(), None))
    cog = lb.LeaderboardCog(MagicMock())
    with patch.object(lb, "build_screen", screen):
        await cog.leaderboard.callback(cog, ctx, *words)
    assert screen.await_args.args[3].name == category
    assert screen.await_args.kwargs["period"] == period


@pytest.mark.parametrize("hidden", [False, True])
async def test_public_board_keeps_visibility_controls_and_status_private(
    scorebook, hidden
):
    scorebook.rows = [(1, 30), (2, 20)]
    scorebook.hidden = {2} if hidden else set()
    guild, author = _guild(), _member()
    embed, view, _ = await lb.build_screen(
        guild, MagicMock(), author, get_provider("jobs")
    )
    assert "M1" in embed.description
    if hidden:
        assert "M2" not in str(embed.to_dict())
    else:
        assert "M2" in embed.description
    assert "hidden" not in str(embed.to_dict())
    assert {"Show me", "Hide me"}.isdisjoint(_labels(view))
    button = next(
        c for c in view.children if getattr(c, "label", "") == "My leaderboard settings"
    )
    press = MagicMock(
        user=author, guild_id=guild.id, edit_original_response=AsyncMock()
    )
    press.response.is_done.return_value = False
    press.response.defer = AsyncMock()
    assert await view.interaction_check(press)
    await button.callback(press)
    press.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    result = press.edit_original_response.await_args.kwargs
    assert ("Show me" if hidden else "Hide me") in _labels(result["view"])
    assert ("hidden" in result["embed"].footer.text) == hidden
    press.message.edit.assert_not_called()


@pytest.mark.parametrize("private", [False, True])
async def test_board_switch_uses_actual_audience_and_current_staff_rights(
    scorebook, monkeypatch, private
):
    scorebook.rows = [(1, 30), (2, 20)]
    scorebook.hidden = {2}
    guild, author = _guild(), _member()
    view = lb.LeaderboardView(guild, MagicMock(), author)
    edit = AsyncMock()
    monkeypatch.setattr(lb, "safe_edit", edit)
    may_choose = AsyncMock(return_value=True)
    monkeypatch.setattr(lb.pictures, "may_choose", may_choose)
    press = MagicMock(user=author, guild_id=guild.id)
    press.message.flags.ephemeral = private
    for permitted in (True, False):
        may_choose.return_value = permitted
        await view.show(
            press, provider=get_provider("jobs"), period=score_service.WEEK, detail=None
        )
        result = edit.await_args.kwargs
        view = result["view"]
        assert ("Show me" in _labels(view)) == private
        assert ("M2" in str(result["embed"].to_dict())) == private
        assert any(isinstance(c, lb.StyleButton) for c in view.children) == (
            private and permitted
        )
    if not private:
        may_choose.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("private", [False, True])
@pytest.mark.parametrize("change", ["other", "opener", "unavailable"])
async def test_visibility_changes_during_card_render_drop_stale_board(
    scorebook, monkeypatch, private, change
):
    scorebook.rows = [(1, 30), (2, 20)]
    board = get_provider("jobs")
    card = MagicMock(spec=discord.File)
    monkeypatch.setattr(lb.pictures, "may_attach", lambda *_: True)
    monkeypatch.setattr(
        lb.pictures, "load_style", AsyncMock(return_value=lb.pictures.BARS)
    )

    def render(*args):
        if change == "unavailable":
            monkeypatch.setattr(board, "hidden", AsyncMock(side_effect=ConnectionError))
        else:
            scorebook.hidden = {1 if change == "other" else 2}
        return card

    monkeypatch.setattr(lb, "_render_card", render)
    view = lb.LeaderboardView(_guild(), MagicMock(), _member())
    press = MagicMock()
    press.message.flags.ephemeral = private
    edit = AsyncMock()
    monkeypatch.setattr(lb, "safe_edit", edit)
    await view.show(press, provider=board, period=score_service.WEEK, detail=None)
    payload = edit.await_args.kwargs
    assert payload["attachments"] == []
    card.close.assert_called_once_with()
    assert payload["view"].provider is None
    assert "Choose a category" in payload["embed"].description
    for name in ("M1", "M2", "hidden"):
        assert name not in str(payload["embed"].to_dict())
