"""Event sign-ups: the forecast, the answers typed by staff, the message, the
buttons, posting and closing with Discord mocked, and the rows against a real
Postgres.
"""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import asyncpg
import discord
import pytest
import pytest_asyncio

from cogs import event_signup_cog
from cogs.event_signup_cog import EventSignupCog
from services import event_signup_service as service
from services.event_signup_config import (
    MAX_OPEN_PER_GUILD,
    MAX_OPTIONS,
    SOCIAL_SEASON_GOAL,
    SignupOption,
    forecast,
    social_season_options,
    tally,
)
from services.event_signup_service import Answer, Signup, SignupError
from views import event_signups as views

# ruff: noqa: S101

_NOW = datetime.now(tz=timezone.utc)
_BLOONS = social_season_options()


def _signup(**overrides) -> Signup:
    base = dict(
        id=7,
        guild_id=42,
        channel_id=100,
        message_id=900,
        host_id=1,
        title="Social Season",
        details="",
        options=_BLOONS,
        goal=SOCIAL_SEASON_GOAL,
        closes_at=None,
        status="open",
    )
    base.update(overrides)
    return Signup(**base)


# ---------------------------------------------------------------- the forecast


@pytest.mark.parametrize(
    ("full", "partly", "expected", "percent", "missing"),
    [
        (0, 0, 0, 0, 12),
        (1, 0, 15_000, 8, 11),
        (6, 4, 120_000, 68, 4),
        (11, 1, 172_500, 98, 1),  # rounded down: 98.57 is not 99
        (11, 0, 165_000, 94, 1),
        (12, 0, 175_000, 100, 0),  # 180,000 capped at the maximum
        (15, 0, 175_000, 100, 0),
        (0, 15, 112_500, 64, 5),
    ],
)
def test_forecast_for_a_social_season(full, partly, expected, percent, missing):
    result = forecast(_BLOONS, [full, partly, 3, 2], SOCIAL_SEASON_GOAL)
    assert (result.expected, result.percent) == (expected, percent)
    assert result.more_full_players == missing
    assert result.playing == full + partly


def test_forecast_counts_only_as_many_players_as_there_are_places():
    # 5 full + 20 partly: the 5 full ones and 10 partly ones fit in the team.
    result = forecast(_BLOONS, [5, 20, 0, 0], SOCIAL_SEASON_GOAL)
    assert result.expected == 5 * 15_000 + 10 * 7_500
    assert result.playing == 25
    assert result.free_places == 0


def test_forecast_uses_the_organisers_partly_percentage():
    result = forecast(social_season_options(20), [0, 10, 0, 0], SOCIAL_SEASON_GOAL)
    assert result.expected == 30_000


def test_tally_ignores_an_answer_that_does_not_exist():
    assert tally(2, [0, 1, 1, 4]) == [1, 2]


# ------------------------------------------------------------- typed answers


@pytest.mark.parametrize("text", ["Yes | No", "Yes\nNo", " Yes \n\n  No |"])
def test_parse_options_accepts_lines_and_bars(text):
    assert [o.label for o in service.parse_options(text)] == ["Yes", "No"]


@pytest.mark.parametrize(
    "text", ["Yes", "a|b|c|d|e|f", "Yes|yes", "x" * 61 + "|No", " | "]
)
def test_parse_options_refuses(text):
    with pytest.raises(SignupError):
        service.parse_options(text)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad",
    [
        {"title": "  "},
        {"title": "x" * 121},
        {"details": "x" * 801},
        {"open_seconds": 59},
        {"open_seconds": 61 * 86400},
        {"options": _BLOONS[:1]},
    ],
)
async def test_create_refuses_bad_requests(bad):
    request = dict(guild_id=1, channel_id=1, host_id=1, title="x", options=_BLOONS)
    request.update(bad)
    with patch.object(service.db, "create", new=AsyncMock()) as create:
        with pytest.raises(SignupError):
            await service.create(**request)
    create.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_refuses_past_the_per_server_cap():
    full = AsyncMock(return_value=[{}] * MAX_OPEN_PER_GUILD)
    with patch.object(service.db, "open_for_guild", new=full):
        with pytest.raises(SignupError, match="Close one first"):
            await service.create(
                guild_id=1, channel_id=1, host_id=1, title="x", options=_BLOONS
            )


# ---------------------------------------------------------------- the message


def test_public_message_shows_counts_and_forecast_but_no_names():
    answers = [Answer(501, 0), Answer(502, 0), Answer(503, 1), Answer(504, 3)]
    embed = views.signup_embed(_signup(), answers)
    text = str(embed.to_dict())
    assert "Playing, going for 100%: **2**" in embed.description
    assert "I can give up my place: **1**" in embed.description
    assert "**21%**" in embed.fields[0].value  # 37,500 of 175,000
    assert "Playing: **3** of 15 places" in embed.fields[0].value
    for user_id in ("501", "502", "503", "504"):
        assert user_id not in text


def test_an_ordinary_event_has_no_forecast():
    signup = _signup(goal=None, options=service.parse_options("Yes|No"))
    assert views.signup_embed(signup, []).fields == []


def test_names_that_do_not_fit_come_as_a_file():
    embed, file = views.names_reply(_signup(), [Answer(5, 0)], None)
    assert "<@5>" in embed.fields[0].value and file is None
    many = [Answer(10**18 + n, 0) for n in range(200)]
    embed, file = views.names_reply(_signup(), many, None)
    assert len(embed.fields[0].value) <= 1024 and "more" in embed.fields[0].value
    assert file is not None
    assert str(10**18 + 199) in file.fp.read().decode()


def test_the_registered_view_covers_every_posted_button():
    registered = {c.custom_id for c in views.SignupView().children}
    assert len(registered) == MAX_OPTIONS + 1
    five = _signup(options=tuple(SignupOption(str(n)) for n in range(5)))
    for signup in (_signup(), five):
        posted = views.SignupView(signup)
        assert posted.is_persistent()
        assert {c.custom_id for c in posted.children} <= registered


def test_a_closed_signup_keeps_only_the_organiser_button():
    children = views.SignupView(_signup(status="closed")).children
    assert [c.custom_id for c in children] == [views.ORGANISER_CUSTOM_ID]


# ---------------------------------------------------------------- the buttons


def _interaction(user_id: int = 5, *, staff: bool = False, cog=None):
    perms = SimpleNamespace(manage_channels=staff)
    interaction = MagicMock()
    interaction.user = SimpleNamespace(id=user_id, guild_permissions=perms)
    interaction.message = SimpleNamespace(id=900)
    interaction.client.get_cog.return_value = cog or MagicMock()
    return interaction


async def _press(custom_id: str, interaction, **service_calls):
    view = views.SignupView(_signup())
    button = next(c for c in view.children if c.custom_id == custom_id)
    reply = AsyncMock()
    with (
        patch.multiple(service, **service_calls),
        patch.object(views, "safe_defer", new=AsyncMock(return_value=True)),
        patch.object(views, "safe_followup", new=reply),
    ):
        await button.callback(interaction)
    return reply.await_args


@pytest.mark.asyncio
async def test_an_answer_is_saved_and_the_count_is_updated():
    cog = MagicMock()
    save = AsyncMock(return_value=True)
    reply = await _press(
        "event_signup:answer:1",
        _interaction(cog=cog),
        get_by_message=AsyncMock(return_value=_signup()),
        current_answer=AsyncMock(return_value=0),
        answer=save,
    )
    assert save.await_args.args[1:] == (5, 1)
    assert "Saved" in reply.args[1] and reply.kwargs["ephemeral"] is True
    cog.request_refresh.assert_called_once_with(7)


@pytest.mark.asyncio
async def test_pressing_the_same_answer_offers_to_take_it_back():
    save = AsyncMock()
    reply = await _press(
        "event_signup:answer:1",
        _interaction(),
        get_by_message=AsyncMock(return_value=_signup()),
        current_answer=AsyncMock(return_value=1),
        answer=save,
    )
    save.assert_not_awaited()
    assert isinstance(reply.kwargs["view"], views.TakeBackView)


@pytest.mark.asyncio
@pytest.mark.parametrize("found", [None, _signup(status="closed"), _signup()])
async def test_a_closed_or_unknown_signup_takes_no_answer(found):
    cog = MagicMock()
    reply = await _press(
        "event_signup:answer:0",
        _interaction(cog=cog),
        get_by_message=AsyncMock(return_value=found),
        current_answer=AsyncMock(return_value=None),
        answer=AsyncMock(return_value=False),  # closed between read and write
    )
    assert "closed" in reply.args[1]
    cog.request_refresh.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("user_id", "staff", "allowed"), [(5, False, False), (1, False, True), (5, True, True)]
)
async def test_only_the_organiser_and_staff_see_names(user_id, staff, allowed):
    answers = AsyncMock(return_value=[Answer(77, 3)])
    reply = await _press(
        views.ORGANISER_CUSTOM_ID,
        _interaction(user_id, staff=staff),
        get_by_message=AsyncMock(return_value=_signup()),
        answers=answers,
    )
    assert reply.kwargs["ephemeral"] is True
    if allowed:
        assert "<@77>" in str(reply.kwargs["embed"].to_dict())
    else:
        answers.assert_not_awaited()
        assert "Only the organiser" in reply.args[1]


# ---------------------------------------------------------------- the cog


def _channel() -> MagicMock:
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = 100
    channel.mention = "#events"
    channel.permissions_for.return_value = discord.Permissions.all()
    channel.send = AsyncMock(return_value=SimpleNamespace(id=900, jump_url="URL"))
    channel.get_partial_message.return_value.edit = AsyncMock()
    return channel


def _cog(channel: MagicMock, member_ids: tuple[int, ...] = ()) -> EventSignupCog:
    guild = MagicMock(id=42, unavailable=False, chunked=True)
    guild.get_channel.return_value = channel
    guild.get_member.side_effect = lambda uid: uid if uid in member_ids else None
    bot = MagicMock()
    bot.get_guild.return_value = guild
    return EventSignupCog(bot)


@pytest.mark.asyncio
async def test_open_posts_the_bloons_message_without_pinging_anybody():
    channel = _channel()
    cog = _cog(channel)
    create = AsyncMock(return_value=_signup(message_id=None))
    with (
        patch.object(service, "create", new=create),
        patch.object(service, "attach_message", new=AsyncMock()),
    ):
        text = await cog.open_signup(
            cog.bot.get_guild(42),
            channel,
            SimpleNamespace(id=1),
            title="t",
            closes="3d",
            partly_percent=40,
        )
    assert "URL" in text
    asked = create.await_args.kwargs
    assert asked["goal"] == SOCIAL_SEASON_GOAL and asked["open_seconds"] == 3 * 86400
    assert [o.share for o in asked["options"]] == [100, 40, 0, 0]
    sent = channel.send.await_args.kwargs
    assert sent["allowed_mentions"].everyone is False
    assert len(sent["view"].children) == 5


@pytest.mark.asyncio
async def test_open_drops_the_row_when_discord_refuses_the_message():
    channel = _channel()
    channel.send.side_effect = discord.HTTPException(MagicMock(status=400), "bad emoji")
    cog = _cog(channel)
    discard = AsyncMock()
    with (
        patch.object(service, "create", new=AsyncMock(return_value=_signup())),
        patch.object(service, "discard", new=discard),
        pytest.raises(SignupError),
    ):
        await cog.open_signup(
            cog.bot.get_guild(42), channel, SimpleNamespace(id=1), title="t"
        )
    discard.assert_awaited_once_with(7)


@pytest.mark.asyncio
async def test_open_explains_an_unreadable_closing_time():
    channel = _channel()
    cog = _cog(channel)
    with pytest.raises(SignupError, match="closing time"):
        await cog.open_signup(
            cog.bot.get_guild(42), channel, SimpleNamespace(id=1), title="t", closes="soon"
        )
    channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_many_clicks_become_one_edit_without_members_who_left():
    channel = _channel()
    cog = _cog(channel, member_ids=(5,))
    edit = channel.get_partial_message.return_value.edit
    with (
        patch.object(event_signup_cog, "_REFRESH_DELAY_SECONDS", 0.01),
        patch.multiple(
            service,
            get=AsyncMock(return_value=_signup()),
            answers=AsyncMock(return_value=[Answer(5, 0), Answer(6, 0)]),
        ),
    ):
        for _ in range(10):
            cog.request_refresh(7)
        await asyncio.sleep(0.1)
    edit.assert_awaited_once()
    assert "100%: **1**" in edit.await_args.kwargs["embed"].description


@pytest.mark.asyncio
@pytest.mark.parametrize("closing", [False, True])
async def test_a_dropped_connection_does_not_lose_the_count(closing):
    # Seen live on 2026-12-23: the answer was saved, the message kept saying 0.
    channel = _channel()
    cog = _cog(channel, member_ids=(5,))
    edit = channel.get_partial_message.return_value.edit
    edit.side_effect = [aiohttp.ClientOSError(104, "reset"), None]
    with (
        patch.object(event_signup_cog, "_REFRESH_DELAY_SECONDS", 0),
        patch.object(event_signup_cog, "_REPAINT_RETRY_SECONDS", (0,)),
        patch.multiple(
            service,
            get=AsyncMock(return_value=_signup()),
            answers=AsyncMock(return_value=[Answer(5, 0)]),
            close=AsyncMock(return_value=_signup(status="closed")),
        ),
    ):
        if closing:
            await cog.close_signup(7, actor_id=1)
        else:
            cog.request_refresh(7)
            await asyncio.sleep(0.05)
    assert edit.await_count == 2
    assert "100%: **1**" in edit.await_args.kwargs["embed"].description


@pytest.mark.asyncio
async def test_closing_succeeds_while_discord_stays_away():
    channel = _channel()
    cog = _cog(channel)
    edit = channel.get_partial_message.return_value.edit
    edit.side_effect = aiohttp.ClientOSError(104, "reset")
    with (
        patch.object(event_signup_cog, "_REPAINT_RETRY_SECONDS", (0,)),
        patch.multiple(
            service,
            answers=AsyncMock(return_value=[]),
            close=AsyncMock(return_value=_signup(status="closed")),
        ),
    ):
        assert await cog.close_signup(7, actor_id=1) is not None
    assert edit.await_count == 2


@pytest.mark.asyncio
async def test_a_deleted_message_closes_the_signup():
    channel = _channel()
    cog = _cog(channel)
    edit = channel.get_partial_message.return_value.edit
    edit.side_effect = discord.NotFound(MagicMock(status=404), "gone")
    close = AsyncMock(return_value=_signup(status="closed"))
    with (
        patch.object(event_signup_cog, "_REFRESH_DELAY_SECONDS", 0),
        patch.multiple(
            service,
            get=AsyncMock(return_value=_signup()),
            answers=AsyncMock(return_value=[]),
            close=close,
        ),
    ):
        cog.request_refresh(7)
        await asyncio.sleep(0.05)
    close.assert_awaited_once()


@pytest.mark.asyncio
async def test_after_a_restart_an_overdue_signup_closes_and_keeps_its_result():
    channel = _channel()
    cog = _cog(channel, member_ids=(5,))
    overdue = _signup(closes_at=_NOW - timedelta(hours=1))
    close = AsyncMock(return_value=_signup(status="closed"))
    with patch.multiple(
        service,
        all_open=AsyncMock(return_value=[overdue]),
        answers=AsyncMock(return_value=[Answer(5, 0)]),
        close=close,
    ):
        await cog.on_ready()
        await cog.on_ready()  # a reconnect does not do it twice
        await asyncio.sleep(0.05)
    close.assert_awaited_once_with(7, actor_id=None)
    final = channel.get_partial_message.return_value.edit.await_args.kwargs
    assert "closed" in final["embed"].description
    assert len(final["view"].children) == 1
    cog.cog_unload()


@pytest.mark.asyncio
async def test_a_timed_close_that_fails_is_tried_again():
    cog = _cog(_channel())
    close = AsyncMock(side_effect=[OSError("db away"), _signup(status="closed")])
    with (
        patch.object(event_signup_cog, "_CLOSE_RETRY_SECONDS", 0),
        patch.multiple(service, close=close, answers=AsyncMock(return_value=[])),
    ):
        cog._schedule_close(_signup(closes_at=_NOW))
        await asyncio.sleep(0.05)
    assert close.await_count == 2


@pytest.mark.asyncio
async def test_close_never_touches_another_servers_signup():
    cog = _cog(_channel())
    staff = _interaction(5, staff=True).user
    close = AsyncMock()
    with patch.multiple(
        service, get=AsyncMock(return_value=_signup(guild_id=43)), close=close
    ):
        text = await cog._close_text(cog.bot.get_guild(42), staff, 7)
    assert "no sign-up #7" in text
    close.assert_not_awaited()


# ---------------------------------------------------------------- real Postgres

_GUILD = 9_215_000_000_000_000_113


@pytest_asyncio.fixture
async def signup_db():
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL unset — real-Postgres integration test skipped (CI)")
    from utils.db import pool

    try:
        await pool.init()
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"Postgres unreachable ({type(exc).__name__}) — skipped")
    await pool.execute("DELETE FROM event_signups WHERE guild_id=$1", (_GUILD,))
    try:
        yield
    finally:
        await pool.execute("DELETE FROM event_signups WHERE guild_id=$1", (_GUILD,))
        await pool.close()


async def _new(**overrides) -> Signup:
    request = dict(
        guild_id=_GUILD, channel_id=1, host_id=2, title="Season", options=_BLOONS
    )
    request.update(overrides)
    return await service.create(**request)


@pytest.mark.asyncio
async def test_rows_round_trip(signup_db):
    from utils.db import event_signups as db

    signup = await _new(goal=SOCIAL_SEASON_GOAL, open_seconds=3600)
    assert signup.options == _BLOONS and signup.goal == SOCIAL_SEASON_GOAL
    await service.attach_message(signup, 9_215_000_000_000_000_778)
    signup = await service.get_by_message(9_215_000_000_000_000_778)
    assert signup is not None and signup.is_open

    assert await service.answer(signup, 10, 0) is True
    assert await service.answer(signup, 11, 0) is True
    assert await service.answer(signup, 10, 3) is True  # changed, not added
    assert await service.current_answer(signup.id, 10) == 3
    assert sorted((a.user_id, a.option_index) for a in await service.answers(signup.id)) == [
        (10, 3),
        (11, 0),
    ]
    assert await service.take_back(signup.id, 11) is True
    assert await service.take_back(signup.id, 11) is False

    closed = await service.close(signup.id, actor_id=2)
    assert closed is not None and not closed.is_open
    assert await service.close(signup.id, actor_id=2) is None
    assert await service.answer(signup, 12, 0) is False
    assert await service.take_back(signup.id, 10) is False
    assert await service.answers(signup.id) == [Answer(10, 3)]  # the result stays
    assert await service.open_for_guild(_GUILD) == []

    assert await db.delete_for_guild(_GUILD) == 1
    assert await service.answers(signup.id) == []


@pytest.mark.asyncio
async def test_an_answer_past_the_closing_time_is_refused(signup_db):
    from utils.db import pool

    signup = await _new(open_seconds=3600)
    await pool.execute(
        "UPDATE event_signups SET closes_at = NOW() - INTERVAL '1 second' WHERE id=$1",
        (signup.id,),
    )
    assert await service.answer(signup, 10, 0) is False
