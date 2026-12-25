"""The weekly winners: when they go out, who is in them, that a week is posted
once, and the page where staff turn it on. And ``/leaderboard``.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from cogs.leaderboard_cog import LeaderboardCog
from core.runtime.subsystem_schema import BindingKind
from services import score_picture_service as pictures
from services import score_service
from services import weekly_winners_service as winners
from services.rank_providers import Standing
from views import weekly_winners as page

# ruff: noqa: S101

MONDAY = datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)
GUILD = 42


def _perms(**off) -> SimpleNamespace:
    rights = {
        "view_channel": True,
        "send_messages": True,
        "embed_links": True,
        "attach_files": True,
    }
    return SimpleNamespace(**{**rights, **off})


def _channel(**off) -> MagicMock:
    channel = MagicMock(spec=discord.TextChannel, id=7)
    channel.permissions_for.return_value = _perms(**off)
    channel.send = AsyncMock()
    return channel


def _guild(channel=None) -> MagicMock:
    guild = MagicMock(spec=discord.Guild, id=GUILD)
    guild.chunked = False
    guild.unavailable = False
    guild.get_member = lambda _uid: None
    guild.get_channel = lambda _cid: channel
    return guild


def _provider(name: str, rows: list[tuple[int, int]], stat: str = "x") -> MagicMock:
    provider = MagicMock(stat=stat, select_label=name.title(), select_emoji="🎣")
    provider.standings = AsyncMock(
        return_value=[Standing(u, n, f"{n} {name}", f"{n}") for u, n in rows],
    )
    return provider


def _boards(**boards):
    """Replace the real rankings by these."""
    return (
        patch.object(winners, "provider_names", lambda: list(boards)),
        patch.object(winners, "get_provider", boards.get),
    )


# --------------------------------------------------------------------- when


def test_the_week_and_the_moment():
    assert winners.last_week(MONDAY) == date(2026, 12, 21)
    assert winners.last_week(MONDAY - timedelta(days=1)) == date(2026, 12, 14)
    assert winners.is_time(MONDAY)
    assert not winners.is_time(MONDAY - timedelta(seconds=1))
    assert winners.is_time(MONDAY + timedelta(hours=47))
    assert not winners.is_time(MONDAY + timedelta(hours=48))
    assert winners.next_time(MONDAY - timedelta(days=5)) == MONDAY
    assert winners.next_time(MONDAY) == MONDAY + timedelta(days=7)


def test_last_week_ends_where_this_week_begins():
    wednesday = date(2026, 12, 23)
    period = score_service.LAST_WEEK
    assert score_service.since(period, wednesday) == date(2026, 12, 14)
    assert score_service.until(period, wednesday) == date(2026, 12, 21)
    assert score_service.until(score_service.WEEK, wednesday) is None


def test_the_week_in_words():
    assert page.week_text(date(2026, 12, 21)) == "21 to 27 December"
    assert page.week_text(date(2026, 12, 28)) == "28 December to 3 January"


# ---------------------------------------------------------------------- who


@pytest.mark.asyncio
async def test_places_are_shared_and_points_add_up():
    names, get = _boards(
        fish=_provider("fish", [(1, 9), (2, 9), (3, 4)]),
        quiz=_provider("quiz", [(3, 5)]),
        crafting=_provider("crafting", [(9, 99)]),
        empty=_provider("empty", []),
        old=_provider("old", [(9, 99)], stat=""),
    )
    with names, get:
        result = await winners.gather(_guild())
    assert [w.user_ids for w in result.first] == [(1, 2), (3,)]
    assert [(o.place, o.user_id, o.points) for o in result.overall] == [
        (1, 3, 4),
        (2, 1, 3),
        (2, 2, 3),
    ]
    embed = page.winners_embed(result, "T", "I")
    assert "<@1>, <@2>" in embed.description
    assert "Best overall:** <@3> with 4 points" in embed.description


@pytest.mark.asyncio
async def test_hidden_members_never_win(scorebook):
    scorebook.rows = [(1, 9), (2, 5)]
    scorebook.hidden = {1}
    result = await winners.gather(_guild())
    assert result.first
    assert all(w.user_ids == (2,) for w in result.first)
    assert [o.user_id for o in result.overall] == [2]
    assert {since for *_, since in scorebook.asked} == {
        score_service.since(score_service.LAST_WEEK),
    }


@pytest.mark.asyncio
async def test_a_full_post_fits_in_discord(scorebook):
    scorebook.rows = [(10**18 + n, 10**9) for n in range(30)]  # everybody level
    embed = page.winners_embed(await winners.gather(_guild()), "T", "I")
    assert "and 27 more" in embed.description
    assert len(embed.description) < 4096


# ---------------------------------------------------------------- posting it


def _ready(channel_id=7, claimed=True, style="none"):
    return (
        patch.object(winners, "load_channel_id", AsyncMock(return_value=channel_id)),
        patch.object(winners, "claim", AsyncMock(return_value=claimed)),
        patch.object(pictures, "load_style", AsyncMock(return_value=style)),
    )


@pytest.mark.asyncio
async def test_it_is_posted_without_a_ping(scorebook):
    scorebook.rows = [(1, 9)]
    channel = _channel()
    channel_id, claim, style = _ready()
    with channel_id, claim, style:
        assert await page.post_last_week(_guild(channel), MONDAY)
    sent = channel.send.await_args.kwargs
    assert "21 to 27 December" in sent["embed"].description
    assert sent["allowed_mentions"].users is False


@pytest.mark.asyncio
async def test_a_dropped_connection_sends_the_picture_again_with_the_same_nonce(
    scorebook,
):
    scorebook.rows = [(1, 9)]
    channel = _channel()
    sent = []

    async def _send(**fields):
        sent.append((fields["nonce"], fields["file"].fp.read()))
        if len(sent) == 1:
            raise TimeoutError

    channel.send = AsyncMock(side_effect=_send)
    channel_id, claim, style = _ready(style="auto")
    with (
        channel_id,
        claim,
        style,
        patch.object(pictures, "ranking", AsyncMock(return_value=b"jpeg")),
        patch("utils.discord_retry.RETRY_SECONDS", (0,)),
        patch("utils.discord_retry.CONNECTION_ERRORS", (TimeoutError,)),
    ):
        assert await page.post_last_week(_guild(channel), MONDAY)
    assert len(sent) == 2
    assert sent[0] == sent[1]
    assert sent[0][1] == b"jpeg"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("channel", "channel_id"),
    [(None, 7), (_channel(send_messages=False), 7), (_channel(), None)],
)
async def test_a_channel_it_cannot_use_does_not_take_the_week(
    scorebook, channel, channel_id
):
    scorebook.rows = [(1, 9)]
    load, claim, style = _ready(channel_id=channel_id)
    with load, claim as taken, style:
        assert not await page.post_last_week(_guild(channel), MONDAY)
    taken.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(("rows", "claimed"), [([], True), ([(1, 9)], False)])
async def test_an_empty_or_taken_week_is_silent(scorebook, rows, claimed):
    scorebook.rows = rows
    channel = _channel()
    load, claim, style = _ready(claimed=claimed)
    with load, claim as taken, style:
        assert not await page.post_last_week(_guild(channel), MONDAY)
    taken.assert_awaited_once()
    channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_one_broken_server_does_not_stop_the_others():
    bot = MagicMock(guilds=[MagicMock(id=1), MagicMock(id=2)])
    bot.get_guild = lambda gid: MagicMock(id=gid, unavailable=False)
    cog = LeaderboardCog(bot)
    post = AsyncMock(side_effect=[RuntimeError("no"), True])
    with (
        patch.object(winners, "waiting", AsyncMock(return_value=[1, 2])) as waiting,
        patch("cogs.leaderboard_cog.post_last_week", post),
    ):
        await cog.post_winners(MONDAY - timedelta(hours=1))
        waiting.assert_not_awaited()  # not yet Monday morning
        await cog.post_winners(MONDAY)
    assert post.await_count == 2


# ------------------------------------------------------------------ the page


def _press(guild) -> MagicMock:
    press = MagicMock(spec=discord.Interaction)
    press.user = MagicMock(spec=discord.Member, id=1, display_name="Ann")
    press.guild = guild
    press.channel = _channel()
    press.message = MagicMock(id=9)
    press.response = MagicMock(is_done=lambda: True)
    press.followup = MagicMock(send=AsyncMock(), edit_message=AsyncMock())
    return press


@pytest.mark.asyncio
@pytest.mark.parametrize("admin", [True, False])
async def test_only_an_admin_gets_the_page(admin):
    press = _press(_guild())
    with (
        patch.object(pictures, "may_choose", AsyncMock(return_value=admin)),
        patch.object(winners, "load_channel_id", AsyncMock(return_value=None)),
    ):
        await page.open_winners(press)
    sent = press.followup.send.await_args.kwargs
    assert sent["ephemeral"] is True
    assert ("view" in sent) is admin
    if admin:
        assert "off" in sent["embed"].description
        assert sent["view"].turn_off.disabled


@pytest.mark.asyncio
async def test_the_page_says_what_is_missing():
    guild = _guild(_channel(embed_links=False))
    with (
        patch.object(winners, "load_channel_id", AsyncMock(return_value=7)),
        patch.object(winners, "waiting", AsyncMock(return_value=[])),
    ):
        embed, channel_id = await page._page(guild)
    assert channel_id == 7
    assert "I still need Embed Links there" in embed.description
    assert "Next post" in embed.description


@pytest.mark.asyncio
async def test_choosing_and_turning_off_are_saved():
    press = _press(_guild(_channel()))
    view = page.WinnersView(press.user, 7)
    write, clear = AsyncMock(), AsyncMock()
    with (
        patch.object(page.BindingMutationPipeline, "set_binding", write),
        patch.object(page.BindingMutationPipeline, "clear_binding", clear),
        patch.object(winners, "load_channel_id", AsyncMock(return_value=None)),
    ):
        await view.store(press, 7)
        await view.turn_off.callback(press)
    kind = BindingKind.CHANNEL
    assert write.await_args.args[1:5] == ("leaderboard", "winners_channel", kind, 7)
    assert clear.await_args.args[1:4] == ("leaderboard", "winners_channel", kind)


@pytest.mark.asyncio
@pytest.mark.parametrize("picked", [7, None])
async def test_emptying_the_channel_box_turns_it_off(picked):
    press = _press(_guild(_channel()))
    view = page.WinnersView(press.user, 7)
    box = next(c for c in view.children if isinstance(c, discord.ui.ChannelSelect))
    assert box.min_values == 0
    values = [MagicMock(id=picked)] if picked else []
    with (
        patch.object(type(box), "values", values),
        patch.object(view, "store", AsyncMock()) as store,
    ):
        await box.callback(press)
    store.assert_awaited_once_with(press, picked)


@pytest.mark.asyncio
async def test_a_refused_change_is_said_and_changes_nothing():
    press = _press(_guild(_channel()))
    view = page.WinnersView(press.user, None)
    no = AsyncMock(side_effect=page.UnauthorizedBindingMutationError("no"))
    with patch.object(page.BindingMutationPipeline, "set_binding", no):
        await view.store(press, 7)
    assert "Only server admins" in str(press.followup.send.await_args)
    press.followup.edit_message.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("rows", [[(1, 9)], []])
async def test_the_example_is_private_and_about_this_week(scorebook, rows):
    scorebook.rows = rows
    press = _press(_guild())
    view = page.WinnersView(press.user, None)
    with patch.object(pictures, "load_style", AsyncMock(return_value="none")):
        await view.example.callback(press)
    sent = press.followup.send.await_args.kwargs
    assert sent["ephemeral"] is True
    assert ("embed" in sent) is bool(rows)
    assert {since for *_, since in scorebook.asked} == {
        score_service.since(score_service.WEEK),
    }


# -------------------------------------------------------------- /leaderboard


@pytest.mark.asyncio
@pytest.mark.parametrize("board", ["fishing", ""])
async def test_the_slash_command_opens_a_board_or_the_overview(board):
    cog = LeaderboardCog(MagicMock())
    press = _press(_guild())
    screen = AsyncMock(return_value=(discord.Embed(), MagicMock(), None))
    with patch("cogs.leaderboard_cog.build_screen", screen):
        await cog.leaderboard_slash.callback(cog, press, board, score_service.WEEK)
    sent = press.followup.send.await_args.kwargs
    assert "ephemeral" not in sent  # everybody sees who is on top
    if board:
        assert screen.await_args.args[3].name == board
        assert screen.await_args.kwargs["period"] == score_service.WEEK
    else:
        screen.assert_not_awaited()
        assert sent["view"].period == score_service.WEEK


def test_the_slash_command_offers_every_board():
    options = LeaderboardCog.leaderboard_slash._params["board"].choices
    assert 10 < len(options) <= 25
    assert "messages" in {choice.value for choice in options}


@pytest.mark.asyncio
async def test_retry_drops_a_newly_hidden_winner_and_their_picture(scorebook):
    scorebook.rows = [(1, 9)]
    channel = _channel()

    async def disconnect(**fields):
        assert "file" in fields
        scorebook.hidden = {1}
        raise TimeoutError

    channel.send = AsyncMock(side_effect=disconnect)
    load, claim, style = _ready(style="auto")
    with (
        load,
        claim as taken,
        style,
        patch.object(pictures, "ranking", AsyncMock(return_value=b"jpeg")),
        patch("utils.discord_retry.RETRY_SECONDS", (0,)),
        patch("utils.discord_retry.CONNECTION_ERRORS", (TimeoutError,)),
    ):
        assert not await page.post_last_week(_guild(channel), MONDAY)
    channel.send.assert_awaited_once()
    taken.assert_awaited_once()
