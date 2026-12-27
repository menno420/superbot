"""Posts on a schedule: what may be saved, and what the message looks like."""

from __future__ import annotations

from unittest.mock import AsyncMock

import discord
import pytest

from services import scheduled_posts as posts
from tests.support.posts_world import (
    ADMIN,
    CHANNEL,
    GUILD,
    MODERATOR,
    ROLE,
    http_error,
    make_guild,
)


@pytest.fixture
def guild():
    return make_guild()


def _check(guild, **more):
    asked = {
        "name": "Quiz",
        "channel_id": str(CHANNEL),
        "trigger_kind": "scheduled_time",
        "trigger_config": {"repeat": "daily", "time": "8:00"},
        "text": "Hello",
        **more,
    }
    return posts.check(guild, **asked)


def _config(**more):
    return {"action_config": {"channel_id": CHANNEL, "template": "Hello", **more}}


@pytest.mark.parametrize(
    ("asked", "words"),
    [
        ({"text": "  "}, "Write a message"),
        ({"text": "x" * 1801}, "1,801 letters; 1,800 is the most"),
        ({"title": "x" * 201}, "title has 201"),
        ({"name": "x" * 51}, "name has 51"),
        ({"channel_id": "999"}, "still there"),
        ({"channel_id": "abc"}, "still there"),
        ({"trigger_kind": "manual"}, "when it goes out"),
        ({"trigger_config": {"repeat": "monthly", "time": "8:00"}}, "when it goes"),
        ({"trigger_config": {"repeat": "daily", "time": "x"}}, "like 8:00"),
        ({"trigger_config": {"repeat": "weekly", "time": "8:00"}}, "one day"),
        (
            {"trigger_config": {"repeat": "weekly", "time": "8:00", "days": ["9"]}},
            "one day",
        ),
        (
            {"trigger_config": {"repeat": "once", "time": "8:00", "date": "3/4/27"}},
            "like 31 Dec",
        ),
        (
            {"trigger_kind": "interval", "trigger_config": {"interval_minutes": 5}},
            "1, 2, 3, 4, 6, 8 or 12 hours",
        ),
        (
            {
                "trigger_kind": "interval",
                "trigger_config": {"interval_minutes": 60, "start_at": "soon"},
            },
            "start time",
        ),
        ({"ping_role_id": str(GUILD)}, "can not be pinged"),  # @everyone
        ({"ping_role_id": str(ROLE + 1)}, "can not be pinged"),  # the role of a bot
        ({"ping_role_id": "12"}, "can not be pinged"),  # of another server
        (
            {
                "trigger_kind": "interval",
                "trigger_config": {"interval_minutes": 60},
                "ping_role_id": str(ROLE),
            },
            "more than once a day",
        ),
    ],
)
def test_refusals_have_words(guild, asked, words):
    with pytest.raises(posts.PostError, match=words):
        _check(guild, **asked)


def test_a_channel_the_bot_can_not_write_in_is_refused(guild):
    channel = guild.get_channel(CHANNEL)
    channel.permissions_for.return_value = discord.Permissions(
        view_channel=True, send_messages=True
    )
    _check(guild)
    with pytest.raises(posts.PostError, match="Embed Links"):
        _check(guild, title="A card")


def test_a_role_the_bot_may_not_ping_is_refused(guild):
    guild.get_role(ROLE).mentionable = False
    with pytest.raises(posts.PostError, match="may not ping Players"):
        _check(guild, ping_role_id=ROLE)


def test_what_is_kept(guild):
    draft = _check(
        guild,
        name="",
        text="  Hello @everyone  ",
        trigger_config={"repeat": "weekly", "time": "8pm", "days": ["3", "0", 0]},
        ping_role_id=str(ROLE),
    )
    assert draft.name == "Hello @everyone"
    assert draft.trigger_config == {"repeat": "weekly", "time": "20:00", "days": [0, 3]}
    assert draft.action_config == {
        "channel_id": CHANNEL,
        "template": "Hello @everyone",
        "title": "",
        "ping_role_id": ROLE,
    }
    assert "will not notify" in draft.notes[0]


def test_an_older_interval_may_stay_but_not_be_chosen(guild):
    week = {"interval_minutes": 10080, "start_at": "2026-12-26T07:00:00+00:00"}
    asked = {"trigger_kind": "interval", "trigger_config": {"interval_minutes": 10080}}
    assert _check(guild, **asked, old={"trigger_config": week}).trigger_config == week
    with pytest.raises(posts.PostError):
        _check(guild, **asked)


@pytest.mark.parametrize("title", ["", "A card"])
async def test_text_never_pings(guild, title):
    ready = await posts.prepare(
        _config(template=f"@everyone <@&{ROLE}> <@{ADMIN}>", title=title), guild
    )
    assert ready.message["allowed_mentions"].to_dict() == {"parse": []}


async def test_only_the_chosen_role_pings_and_from_the_message_itself(guild):
    ready = await posts.prepare(_config(title="A card", ping_role_id=ROLE), guild)
    allowed = ready.message["allowed_mentions"].to_dict()
    assert allowed == {"parse": [], "roles": [ROLE]}
    assert ready.message["content"] == f"<@&{ROLE}>"
    assert ready.message["embed"].description == "Hello"


async def test_a_ping_role_that_is_gone_does_not_stop_the_post(guild):
    ready = await posts.prepare(_config(ping_role_id=12), guild)
    assert ready.message["content"] == "Hello"


@pytest.mark.parametrize(
    ("answer", "raises"),
    [
        (http_error(404), posts.CannotPostError),
        (http_error(403), posts.CannotPostError),
        (http_error(500), posts.TryLaterError),
        (RuntimeError("Session is closed"), posts.TryLaterError),
    ],
)
async def test_only_a_clear_answer_counts_when_the_channel_is_not_known(
    guild, answer, raises
):
    guild.fetch_channel = AsyncMock(side_effect=answer)
    with pytest.raises(raises):
        await posts.prepare(_config(channel_id=999), guild)


async def test_a_server_in_an_outage_waits(guild):
    guild.unavailable = True
    with pytest.raises(posts.TryLaterError):
        await posts.prepare(_config(), guild)


async def test_the_owner_hears_it_when_the_maker_is_not_staff_any_more(guild):
    rule = {"name": "Quiz", "created_by": MODERATOR}
    await posts.tell(guild, rule, "Why.", stopped=True)
    guild.get_member(MODERATOR).send.assert_not_awaited()
    guild.owner.send.assert_awaited_once()


async def test_closed_messages_are_fine(guild):
    guild.get_member(ADMIN).send.side_effect = http_error(403)
    rule = {"name": "Quiz", "created_by": ADMIN}
    await posts.tell(guild, rule, "Why.", stopped=False)
