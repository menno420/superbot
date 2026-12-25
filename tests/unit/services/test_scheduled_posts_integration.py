"""Posts on a schedule against a real Postgres: never twice, and never lost in silence.

The heart is ``test_a_crash_never_sends_twice``: the bot dies at each point between the
plan and the message, a new one starts, and the messages are counted.

Without ``DATABASE_URL`` these tests are skipped. The ``scheduled-posts-postgres`` job
sets ``REQUIRE_POSTGRES`` so that there they can not be skipped.
"""

from __future__ import annotations

import asyncio
import os
from datetime import timedelta
from unittest.mock import AsyncMock

import asyncpg
import pytest
import pytest_asyncio

from services import automation_mutation, automation_scheduler, scheduled_posts
from services.automation_mutation import (
    AutomationMutationPipeline,
    PostError,
    UnauthorizedAutomationMutationError,
    UnknownAutomationRuleError,
)
from services.automation_scheduler import AutomationScheduler
from tests.support.posts_world import (
    ADMIN,
    CHANNEL,
    GUILD,
    MODERATOR,
    OTHER_GUILD,
    OWNER,
    ROLE,
    SECOND_CHANNEL,
    Clock,
    FakeBot,
    http_error,
    make_guild,
    sends,
    utc,
)
from utils.db import automation as db
from utils.db import pool

pipeline = AutomationMutationPipeline()

#: 08:00 in Amsterdam, a Monday.
EIGHT = utc(2026, 12, 28, 7, 0)
DAY = timedelta(days=1)
DAILY = {"repeat": "daily", "time": "08:00"}


class DiedError(BaseException):
    """The process is gone: nothing may catch this."""


async def _sweep() -> None:
    for table in ("automation_rules", "guild_settings"):
        await pool.execute(
            f"DELETE FROM {table} WHERE guild_id = ANY($1::BIGINT[])",
            ([GUILD, OTHER_GUILD],),
        )


@pytest_asyncio.fixture
async def postgres():
    must = os.environ.get("REQUIRE_POSTGRES")
    if not os.environ.get("DATABASE_URL"):
        if must:
            pytest.fail("REQUIRE_POSTGRES is set and DATABASE_URL is not")
        pytest.skip("DATABASE_URL unset — real-Postgres integration test skipped")
    try:
        await pool.init()
    except (OSError, asyncpg.PostgresError) as exc:
        if must:
            raise
        pytest.skip(f"Postgres unreachable ({type(exc).__name__}) — skipped")
    await _sweep()
    try:
        yield
    finally:
        await _sweep()
        await pool.close()


@pytest.fixture
def clock(monkeypatch):
    now = Clock(EIGHT - timedelta(hours=1))
    monkeypatch.setattr(automation_scheduler, "_now_utc", now)
    monkeypatch.setattr(automation_mutation, "_now_utc", now)
    return now


@pytest.fixture
def guild():
    return make_guild()


@pytest.fixture
def admin(guild):
    return guild.get_member(ADMIN)


async def _save(guild, admin, zone="Europe/Amsterdam", **more):
    if zone:
        await pipeline.set_zone(guild, admin, zone)
    asked = {
        "name": "Good morning",
        "channel_id": CHANNEL,
        "trigger_kind": "scheduled_time",
        "trigger_config": DAILY,
        "text": "Good morning!",
        **more,
    }
    return await pipeline.save_post(guild, admin, **asked)


async def _store(rule_id, trigger_config, next_run_at):
    """Put a plan in the database that the screens would not make."""
    await pool.execute(
        "UPDATE automation_rules SET trigger_config = $2::JSONB, next_run_at = $3 "
        "WHERE id = $1",
        (rule_id, db._encode(trigger_config), next_run_at),
    )


async def _runs(rule_id):
    rows = await pool.fetchall(
        "SELECT * FROM automation_runs WHERE rule_id=$1 ORDER BY id", (rule_id,)
    )
    return [row["status"] for row in rows]


def _scheduler(*guilds):
    return AutomationScheduler(bot=FakeBot(*guilds))


# ---------------------------------------------------------------------------
# One test per crash point
# ---------------------------------------------------------------------------


def _die_before_claim_commits(m):
    m.setattr(db, "_insert_run", AsyncMock(side_effect=DiedError))


def _die_after_claim(m):
    m.setattr(db, "queued_runs", AsyncMock(side_effect=DiedError))


def _die_before_take_commits(m):
    m.setattr(db, "begin_sending", AsyncMock(side_effect=DiedError))


def _die_after_take(m):
    m.setattr(automation_scheduler, "execute_rule", AsyncMock(side_effect=DiedError))


def _die_after_discord_has_it(m):
    m.setattr(db, "finish_run", AsyncMock(side_effect=DiedError))


def _database_fails_after_discord_has_it(m):
    m.setattr(
        db, "finish_run", AsyncMock(side_effect=asyncpg.InterfaceError("line lost"))
    )


@pytest.mark.parametrize(
    ("die", "sent", "ends"),
    [
        (_die_before_claim_commits, 1, "success"),
        (_die_after_claim, 1, "success"),
        (_die_before_take_commits, 1, "success"),
        (_die_after_take, 0, "unknown"),
        (_die_after_discord_has_it, 1, "unknown"),
        (_database_fails_after_discord_has_it, 1, "unknown"),
    ],
)
async def test_a_crash_never_sends_twice(
    postgres, clock, guild, admin, monkeypatch, die, sent, ends
):
    post = await _save(guild, admin)
    clock.now = EIGHT + timedelta(seconds=5)
    with monkeypatch.context() as broken:
        die(broken)
        try:
            await _scheduler(guild).tick()
        except DiedError:
            pass
    for _ in range(3):
        clock.forward(seconds=30)
        await _scheduler(guild).tick()
    clock.forward(minutes=11)
    await _scheduler(guild).tick()

    assert sends(guild) == sent
    assert await _runs(post.rule_id) == [ends]
    rule = await db.get_rule(post.rule_id)
    assert rule["enabled"] and rule["next_run_at"] == EIGHT + DAY


async def test_two_bots_at_once_send_once(postgres, clock, guild, admin):
    post = await _save(guild, admin)
    twin = make_guild()
    for day in range(10):
        clock.now = EIGHT + DAY * day + timedelta(seconds=5)
        await asyncio.gather(_scheduler(guild).tick(), _scheduler(twin).tick())
        assert sends(guild) + sends(twin) == day + 1
    assert await _runs(post.rule_id) == ["success"] * 10


async def test_two_claims_and_two_takes_at_once(postgres, clock, guild, admin):
    post = await _save(guild, admin)
    now = EIGHT + timedelta(seconds=5)
    claims = await asyncio.gather(
        *(
            db.claim_slot(
                post.rule_id,
                GUILD,
                expected=EIGHT,
                status="queued",
                next_run_at=EIGHT + DAY,
                now=now,
            )
            for _ in range(6)
        )
    )
    (run_id,) = [c for c in claims if c]
    seen = (await db.get_rule(post.rule_id))["updated_at"]
    hour = timedelta(hours=1)
    takes = await asyncio.gather(
        *(
            db.begin_sending(run_id, GUILD, seen=seen, now=now, grace=hour)
            for _ in range(6)
        )
    )
    assert takes.count(True) == 1


async def test_a_take_waits_for_a_pause_that_is_being_written(
    postgres, clock, guild, admin
):
    post = await _save(guild, admin)
    now = EIGHT + timedelta(seconds=5)
    run_id = await db.claim_slot(
        post.rule_id,
        GUILD,
        expected=EIGHT,
        status="queued",
        next_run_at=EIGHT + DAY,
        now=now,
    )
    seen = (await db.get_rule(post.rule_id))["updated_at"]
    async with pool.transaction() as conn:
        await db.set_enabled(post.rule_id, GUILD, False, conn=conn)
        take = asyncio.create_task(
            db.begin_sending(
                run_id, GUILD, seen=seen, now=now, grace=timedelta(hours=1)
            )
        )
        await asyncio.sleep(0.2)
        assert not take.done()
    assert await take is False
    assert await _runs(post.rule_id) == ["skipped"]


async def test_a_database_error_is_not_taken_for_another_bot(
    postgres, clock, guild, admin
):
    post = await _save(guild, admin)
    with pytest.raises(asyncpg.PostgresError):
        await db.claim_slot(
            post.rule_id,
            GUILD,
            expected=EIGHT,
            status="garbage",
            next_run_at=None,
            now=EIGHT,
        )
    assert (await db.get_rule(post.rule_id))["next_run_at"] == EIGHT


# ---------------------------------------------------------------------------
# Changes around the planned moment
# ---------------------------------------------------------------------------


async def _claimed(guild, admin, clock, monkeypatch):
    """A post whose 08:00 is claimed and not sent."""
    post = await _save(guild, admin)
    clock.now = EIGHT + timedelta(seconds=5)
    with monkeypatch.context() as m:
        m.setattr(db, "queued_runs", AsyncMock(return_value=[]))
        await _scheduler(guild).tick()
    assert await _runs(post.rule_id) == ["queued"]
    return post


async def test_moved_to_another_time_the_old_one_does_not_go_out(
    postgres, clock, guild, admin, monkeypatch
):
    post = await _claimed(guild, admin, clock, monkeypatch)
    moved = await _save(
        guild,
        admin,
        rule_id=post.rule_id,
        trigger_config={"repeat": "daily", "time": "20:00"},
    )
    assert moved.next_run_at == EIGHT + timedelta(hours=12)
    await _scheduler(guild).tick()
    assert sends(guild) == 0
    clock.now = moved.next_run_at
    await _scheduler(guild).tick()
    assert sends(guild) == 1
    assert await _runs(post.rule_id) == ["skipped", "success"]


async def test_another_channel_drops_the_claimed_post(
    postgres, clock, guild, admin, monkeypatch
):
    post = await _claimed(guild, admin, clock, monkeypatch)
    await _save(guild, admin, rule_id=post.rule_id, channel_id=SECOND_CHANNEL)
    await _scheduler(guild).tick()
    assert sends(guild) == 0
    assert await _runs(post.rule_id) == ["skipped"]


async def test_new_words_go_out_with_the_claimed_post(
    postgres, clock, guild, admin, monkeypatch
):
    post = await _claimed(guild, admin, clock, monkeypatch)
    await _save(guild, admin, rule_id=post.rule_id, text="Good morning, all!")
    await _scheduler(guild).tick()
    assert sends(guild) == 1
    sent = guild.get_channel(CHANNEL).send.await_args.kwargs
    assert sent["content"] == "Good morning, all!"


async def test_words_changed_while_checking_wait_for_the_next_tick(
    postgres, clock, guild, admin, monkeypatch
):
    post = await _claimed(guild, admin, clock, monkeypatch)
    real = scheduled_posts.prepare

    async def slow(rule, server):
        ready = await real(rule, server)
        monkeypatch.setattr(scheduled_posts, "prepare", real)
        await _save(guild, admin, rule_id=post.rule_id, text="New")
        return ready

    monkeypatch.setattr(scheduled_posts, "prepare", slow)
    scheduler = _scheduler(guild)
    await scheduler.tick()
    assert sends(guild) == 0
    await scheduler.tick()
    assert guild.get_channel(CHANNEL).send.await_args.kwargs["content"] == "New"
    assert sends(guild) == 1


async def test_paused_and_on_again_does_not_bring_the_old_one(
    postgres, clock, guild, admin, monkeypatch
):
    post = await _claimed(guild, admin, clock, monkeypatch)
    await pipeline.switch(guild, admin, post.rule_id, False)
    assert (await db.get_rule(post.rule_id))["next_run_at"] is None
    clock.forward(minutes=40)
    await pipeline.switch(guild, admin, post.rule_id, True)
    await _scheduler(guild).tick()
    assert sends(guild) == 0
    assert (await db.get_rule(post.rule_id))["next_run_at"] == EIGHT + DAY


async def test_a_typo_repaired_just_after_the_time_does_not_lose_the_post(
    postgres, clock, guild, admin
):
    once = {"repeat": "once", "time": "08:00", "date": "2026-12-28"}
    post = await _save(guild, admin, trigger_config=once)
    clock.now = EIGHT + timedelta(seconds=10)
    await _save(guild, admin, rule_id=post.rule_id, trigger_config=once, text="Fixed")
    await _scheduler(guild).tick()
    assert sends(guild) == 1
    # And it can still be corrected afterwards, without "already past".
    await _save(guild, admin, rule_id=post.rule_id, trigger_config=once, text="Again")
    assert await _runs(post.rule_id) == ["success"]


async def test_moving_a_due_post_leaves_a_missed_line(postgres, clock, guild, admin):
    post = await _save(guild, admin)
    clock.now = EIGHT + timedelta(seconds=10)
    later = {"repeat": "daily", "time": "20:00"}
    await _save(guild, admin, rule_id=post.rule_id, trigger_config=later)
    assert await _runs(post.rule_id) == ["missed"]


async def test_deleted_while_claimed(postgres, clock, guild, admin, monkeypatch):
    post = await _claimed(guild, admin, clock, monkeypatch)
    await pipeline.delete(guild, admin, post.rule_id)
    await _scheduler(guild).tick()
    assert sends(guild) == 0
    assert await db.get_rule(post.rule_id) is None


# ---------------------------------------------------------------------------
# The time zone
# ---------------------------------------------------------------------------


async def test_a_new_zone_does_not_give_a_second_post_today(
    postgres, clock, guild, admin
):
    post = await _save(guild, admin)
    clock.now = EIGHT
    await _scheduler(guild).tick()
    clock.now = EIGHT + timedelta(minutes=30)  # 08:00 in London is in 30 minutes
    changed = await pipeline.set_zone(guild, admin, "Europe/London")
    assert changed.stopped == ()
    rule = await db.get_rule(post.rule_id)
    assert rule["timezone"] == "Europe/London"
    assert rule["next_run_at"] == EIGHT + DAY + timedelta(hours=1)


async def test_a_new_zone_before_the_post_keeps_the_time_on_the_clock(
    postgres, clock, guild, admin
):
    post = await _save(guild, admin)
    hours = await _save(
        guild,
        admin,
        name="Often",
        trigger_kind="interval",
        trigger_config={"interval_minutes": 360},
    )
    await pipeline.set_zone(guild, admin, "Europe/London")
    rule = await db.get_rule(post.rule_id)
    assert rule["next_run_at"] == EIGHT + timedelta(hours=1)
    assert (await db.get_rule(hours.rule_id))["next_run_at"] == hours.next_run_at


async def test_a_new_zone_names_a_one_time_post_that_is_past_there(
    postgres, clock, guild, admin
):
    once = {"repeat": "once", "time": "08:00", "date": "2026-12-28"}
    post = await _save(guild, admin, trigger_config=once)
    changed = await pipeline.set_zone(guild, admin, "Asia/Tokyo")
    assert changed.stopped == ("Good morning",)
    rule = await db.get_rule(post.rule_id)
    assert not rule["enabled"] and rule["paused_reason"] == "time_passed"
    # A new time is the repair, and switches it on again.
    later = {**once, "date": "2026-12-30"}
    await _save(guild, admin, zone="", rule_id=post.rule_id, trigger_config=later)
    rule = await db.get_rule(post.rule_id)
    assert rule["enabled"] and rule["next_run_at"] == utc(2026, 12, 29, 23, 0)


async def test_a_new_zone_moves_a_one_time_post_that_waits_to_be_sent(
    postgres, clock, guild, admin
):
    once = {"repeat": "once", "time": "08:00", "date": "2026-12-28"}
    post = await _save(guild, admin, trigger_config=once)
    clock.now = EIGHT + timedelta(seconds=10)
    guild.get_channel = lambda _id: None
    guild.fetch_channel = AsyncMock(side_effect=http_error(503))  # so it waits
    await _scheduler(guild).tick()
    assert await _runs(post.rule_id) == ["queued"]

    await pipeline.set_zone(guild, admin, "Europe/London")
    assert await _runs(post.rule_id) == ["skipped"]
    rule = await db.get_rule(post.rule_id)
    assert rule["enabled"] and rule["next_run_at"] == EIGHT + timedelta(hours=1)


async def test_quiet_hours_that_began_while_a_post_waited_stop_it(
    postgres, clock, guild, admin
):
    post = await _save(guild, admin)
    await _store(post.rule_id, {**DAILY, "quiet_hours": [8, 9]}, EIGHT)
    clock.now = EIGHT + timedelta(minutes=59)
    channel = guild.get_channel(CHANNEL)
    guild.get_channel = lambda _id: None
    guild.fetch_channel = AsyncMock(side_effect=http_error(503))
    bot = _scheduler(guild)
    await bot.tick()
    clock.forward(minutes=1)
    guild.get_channel = lambda _id: channel
    await bot.tick()
    assert (await _runs(post.rule_id), sends(guild)) == (["skipped"], 0)


async def test_an_interval_from_before_the_fixed_start_goes_on(
    postgres, clock, guild, admin
):
    post = await _save(
        guild,
        admin,
        trigger_kind="interval",
        trigger_config={"interval_minutes": 360},
    )
    await _store(post.rule_id, {"interval_minutes": 360}, EIGHT)
    clock.now = EIGHT + timedelta(seconds=20)
    await _scheduler(guild).tick()
    rule = await db.get_rule(post.rule_id)
    assert rule["enabled"] and rule["next_run_at"] == EIGHT + timedelta(hours=6)
    assert sends(guild) == 1


async def test_a_new_zone_passes_a_rule_that_can_not_be_read(
    postgres, clock, guild, admin
):
    broken = await _save(guild, admin, name="Broken")
    good = await _save(guild, admin, name="Good")
    clock.now = EIGHT
    await _scheduler(guild).tick()
    await pool.execute(
        "UPDATE automation_rules SET timezone='Mars/Base' WHERE id=$1",
        (broken.rule_id,),
    )
    changed = await pipeline.set_zone(guild, admin, "Europe/London")
    assert changed.stopped == ("Broken",)
    assert (await db.get_rule(broken.rule_id))["paused_reason"] == "broken"
    assert (await db.get_rule(good.rule_id))["timezone"] == "Europe/London"


async def test_a_new_zone_while_due_leaves_a_missed_line(postgres, clock, guild, admin):
    post = await _save(guild, admin)
    clock.now = EIGHT + timedelta(seconds=10)
    await pipeline.set_zone(guild, admin, "Europe/London")
    assert await _runs(post.rule_id) == ["missed"]
    # It did not go out today, so 08:00 in London still counts.
    assert (await db.get_rule(post.rule_id))["next_run_at"] == EIGHT + timedelta(hours=1)


# ---------------------------------------------------------------------------
# Late, missed, and a clock that was off
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("late", "sent", "status"), [(59, 1, "success"), (61, 0, "missed")]
)
async def test_late(postgres, clock, guild, admin, late, sent, status):
    post = await _save(guild, admin)
    clock.now = EIGHT + timedelta(minutes=late)
    await _scheduler(guild).tick()
    assert sends(guild) == sent
    assert await _runs(post.rule_id) == [status]


async def test_an_hourly_post_is_not_sent_late_and_again_a_minute_later(
    postgres, clock, guild, admin
):
    post = await _save(
        guild,
        admin,
        trigger_kind="interval",
        trigger_config={"interval_minutes": 60},
    )
    clock.now = post.next_run_at + timedelta(minutes=59)
    await _scheduler(guild).tick()
    assert sends(guild) == 0
    clock.forward(minutes=1)
    await _scheduler(guild).tick()
    assert sends(guild) == 1
    assert await _runs(post.rule_id) == ["missed", "success"]


async def test_a_claimed_post_that_waited_too_long_is_missed(
    postgres, clock, guild, admin, monkeypatch
):
    post = await _claimed(guild, admin, clock, monkeypatch)
    clock.now = EIGHT + timedelta(minutes=61)
    await _scheduler(guild).tick()
    assert sends(guild) == 0
    assert await _runs(post.rule_id) == ["missed"]


async def test_the_clock_was_off_for_a_week(postgres, clock, guild, admin):
    post = await _save(guild, admin)
    clock.now = EIGHT + 7 * DAY + timedelta(hours=5)
    for _ in range(3):
        await _scheduler(guild).tick()
        clock.forward(seconds=30)
    assert sends(guild) == 0
    assert await _runs(post.rule_id) == ["missed"]
    assert (await db.get_rule(post.rule_id))["next_run_at"] == EIGHT + 8 * DAY


# ---------------------------------------------------------------------------
# What the clock leaves alone
# ---------------------------------------------------------------------------


async def test_nothing_is_claimed_without_discord(postgres, clock, guild, admin):
    post = await _save(guild, admin)
    clock.now = EIGHT
    scheduler = _scheduler(guild)
    scheduler.bot.ready = False
    await scheduler.tick()
    scheduler.bot.ready, guild.unavailable = True, True
    await scheduler.tick()
    scheduler.bot.guilds = []
    await scheduler.tick()
    assert await _runs(post.rule_id) == []


async def test_a_rule_without_a_planned_moment_never_runs(postgres, clock, guild):
    rule_id = await db.insert_rule(
        guild_id=GUILD,
        name="by hand",
        trigger_kind="manual",
        action_kind="notify_owner",
        action_config={"template": "x"},
        enabled=True,
    )
    await _scheduler(guild).tick()
    assert await _runs(rule_id) == []


async def test_one_broken_rule_does_not_stop_the_others(postgres, clock, guild, admin):
    broken = await _save(guild, admin, name="Broken")
    good = await _save(guild, admin, name="Good")
    await pool.execute(
        "UPDATE automation_rules SET timezone='Mars/Base', "
        "next_run_at = next_run_at - INTERVAL '1 second' WHERE id=$1",
        (broken.rule_id,),
    )
    clock.now = EIGHT
    await _scheduler(guild).tick()
    assert await _runs(good.rule_id) == ["success"]
    rule = await db.get_rule(broken.rule_id)
    assert not rule["enabled"] and rule["paused_reason"] == "broken"
    admin.send.assert_awaited_once()


async def test_quiet_hours_are_skipped_and_planned_on(postgres, clock, guild):
    rule_id = await db.insert_rule(
        guild_id=GUILD,
        name="quiet",
        trigger_kind="interval",
        action_kind="notify_owner",
        trigger_config={
            "interval_minutes": 60,
            "start_at": EIGHT.isoformat(),
            "quiet_hours": [6, 9],
        },
        action_config={"template": "x"},
        enabled=True,
        next_run_at=EIGHT,
    )
    clock.now = EIGHT
    await _scheduler(guild).tick()
    guild.owner.send.assert_not_awaited()
    assert await _runs(rule_id) == ["skipped"]
    assert (await db.get_rule(rule_id))["next_run_at"] == EIGHT + timedelta(hours=1)


# ---------------------------------------------------------------------------
# What Discord answers
# ---------------------------------------------------------------------------


async def test_a_channel_that_is_gone_stops_the_post_and_tells_once(
    postgres, clock, guild, admin
):
    post = await _save(guild, admin)
    guild.text_channels.pop(0)
    clock.now = EIGHT
    twin = make_guild()
    twin.text_channels.pop(0)
    await asyncio.gather(_scheduler(guild).tick(), _scheduler(twin).tick())
    rule = await db.get_rule(post.rule_id)
    assert not rule["enabled"] and rule["paused_reason"] == "channel_gone"
    assert await _runs(post.rule_id) == ["failure"]
    told = admin.send.await_count + twin.get_member(ADMIN).send.await_count
    assert told == 1


async def test_a_channel_that_is_only_missing_from_the_cache_is_fetched(
    postgres, clock, guild, admin
):
    post = await _save(guild, admin)
    channel = guild.text_channels.pop(0)
    guild.fetch_channel = AsyncMock(side_effect=http_error(503))
    clock.now = EIGHT
    await _scheduler(guild).tick()
    assert await _runs(post.rule_id) == ["queued"]  # no answer: nothing decided
    guild.fetch_channel = AsyncMock(return_value=channel)
    await _scheduler(guild).tick()
    assert channel.send.await_count == 1
    assert await _runs(post.rule_id) == ["success"]


async def test_no_permission_tells_the_first_time_and_stops_the_third(
    postgres, clock, guild, admin
):
    post = await _save(guild, admin)
    channel = guild.get_channel(CHANNEL)
    channel.send = AsyncMock(side_effect=http_error(403, 50013))
    for day in range(4):
        clock.now = EIGHT + DAY * day
        await _scheduler(guild).tick()
    assert channel.send.await_count == 3
    admin.send.assert_awaited_once()
    assert "Good morning" in admin.send.await_args.args[0]
    rule = await db.get_rule(post.rule_id)
    assert not rule["enabled"] and rule["paused_reason"] == "not_allowed"


async def test_two_bots_that_both_see_the_fault_count_and_tell_once(
    postgres, clock, guild, admin, monkeypatch
):
    post = await _claimed(guild, admin, clock, monkeypatch)
    twin, both = make_guild(), asyncio.Event()
    looking = []

    async def fault(_rule, server):
        looking.append(server)
        if len(looking) == 2:
            both.set()
        await both.wait()
        raise scheduled_posts.CannotPostError("not_allowed", "No.")

    monkeypatch.setattr(scheduled_posts, "prepare", fault)
    await asyncio.gather(_scheduler(guild).tick(), _scheduler(twin).tick())
    assert (await db.get_rule(post.rule_id))["failure_count"] == 1
    told = admin.send.await_count + twin.get_member(ADMIN).send.await_count
    assert told == 1


async def test_one_success_starts_the_count_again(postgres, clock, guild, admin):
    post = await _save(guild, admin)
    channel = guild.get_channel(CHANNEL)
    good = channel.send
    for day, bad in enumerate([True, True, False, True, True]):
        channel.send = AsyncMock(side_effect=http_error(403)) if bad else good
        clock.now = EIGHT + DAY * day
        await _scheduler(guild).tick()
    rule = await db.get_rule(post.rule_id)
    assert rule["enabled"] and rule["failure_count"] == 2


@pytest.mark.parametrize(
    "error", [http_error(503), ConnectionResetError(), asyncio.TimeoutError()]
)
async def test_an_unclear_answer_is_unknown_and_never_repeated(
    postgres, clock, guild, admin, error
):
    post = await _save(guild, admin)
    channel = guild.get_channel(CHANNEL)
    channel.send = AsyncMock(side_effect=error)
    clock.now = EIGHT
    for _ in range(3):
        await _scheduler(guild).tick()
        clock.forward(seconds=30)
    assert channel.send.await_count == 1
    assert await _runs(post.rule_id) == ["unknown"]
    rule = await db.get_rule(post.rule_id)
    assert rule["enabled"] and rule["failure_count"] == 0


@pytest.mark.parametrize("error", [http_error(429), RuntimeError("Session is closed")])
async def test_what_certainly_did_not_go_out_is_tried_again(
    postgres, clock, guild, admin, error
):
    post = await _save(guild, admin)
    channel = guild.get_channel(CHANNEL)
    good, channel.send = channel.send, AsyncMock(side_effect=error)
    clock.now = EIGHT
    await _scheduler(guild).tick()
    assert await _runs(post.rule_id) == ["queued"]
    channel.send = good
    await _scheduler(guild).tick()
    assert good.await_count == 1
    assert await _runs(post.rule_id) == ["success"]


async def test_moved_during_a_refused_try_it_does_not_come_back(
    postgres, clock, guild, admin
):
    post = await _save(guild, admin)
    channel = guild.get_channel(CHANNEL)

    async def busy(**_):
        later = {"repeat": "daily", "time": "20:00"}
        await _save(guild, admin, rule_id=post.rule_id, trigger_config=later)
        raise http_error(429)

    good, channel.send = channel.send, AsyncMock(side_effect=busy)
    clock.now = EIGHT
    await _scheduler(guild).tick()
    channel.send = good
    await _scheduler(guild).tick()
    assert good.await_count == 0
    assert await _runs(post.rule_id) == ["skipped"]


async def test_a_late_success_replaces_unknown(postgres, clock, guild, admin):
    post = await _save(guild, admin)
    channel = guild.get_channel(CHANNEL)
    good = channel.send

    async def slow(**message):
        clock.forward(minutes=11)
        await _scheduler(make_guild()).tick()
        assert await _runs(post.rule_id) == ["unknown"]
        return await good(**message)

    channel.send = AsyncMock(side_effect=slow)
    clock.now = EIGHT
    await _scheduler(guild).tick()
    assert await _runs(post.rule_id) == ["success"]


# ---------------------------------------------------------------------------
# Closing
# ---------------------------------------------------------------------------


async def test_stop_waits_for_the_message_in_hand_and_starts_no_other(
    postgres, clock, guild, admin
):
    first = await _save(guild, admin, name="One")
    second = await _save(guild, admin, name="Two")
    channel = guild.get_channel(CHANNEL)
    good, busy = channel.send, asyncio.Event()

    async def slow(**message):
        busy.set()
        await asyncio.sleep(0.2)
        return await good(**message)

    channel.send = AsyncMock(side_effect=slow)
    clock.now = EIGHT
    scheduler = _scheduler(guild)
    tick = asyncio.create_task(scheduler.tick())
    await busy.wait()
    await scheduler.stop()
    states = [*await _runs(first.rule_id), *await _runs(second.rule_id)]
    assert sorted(states) == ["queued", "success"]
    await tick
    assert channel.send.await_count == 1
    # The next bot sends the other one.
    await _scheduler(guild).tick()
    assert sorted(
        [*await _runs(first.rule_id), *await _runs(second.rule_id)]
    ) == ["success", "success"]


async def test_closed_between_the_gate_and_the_message(
    postgres, clock, guild, admin, monkeypatch
):
    post = await _save(guild, admin)
    clock.now = EIGHT
    scheduler = _scheduler(guild)
    real = db.begin_sending

    async def closes(*args, **more):
        taken = await real(*args, **more)
        scheduler.bot.closed = True
        return taken

    monkeypatch.setattr(db, "begin_sending", closes)
    await scheduler.tick()
    assert sends(guild) == 0
    assert await _runs(post.rule_id) == ["queued"]


# ---------------------------------------------------------------------------
# Saving, rights and limits
# ---------------------------------------------------------------------------


async def test_only_an_administrator_and_only_in_the_own_server(
    postgres, clock, guild, admin
):
    post = await _save(guild, admin)
    moderator = guild.get_member(MODERATOR)
    for change in (
        lambda who, g: _save(g, who, zone="", name="x"),
        lambda who, g: pipeline.switch(g, who, post.rule_id, False),
        lambda who, g: pipeline.delete(g, who, post.rule_id),
        lambda who, g: pipeline.set_zone(g, who, "Europe/London"),
    ):
        with pytest.raises(UnauthorizedAutomationMutationError):
            await change(moderator, guild)
        with pytest.raises(UnauthorizedAutomationMutationError):
            await change(admin, make_guild(OTHER_GUILD))

    other = make_guild(OTHER_GUILD)
    boss = other.get_member(ADMIN)
    for change in (
        lambda: pipeline.switch(other, boss, post.rule_id, False),
        lambda: pipeline.delete(other, boss, post.rule_id),
        lambda: _save(other, boss, rule_id=post.rule_id),
    ):
        with pytest.raises(UnknownAutomationRuleError):
            await change()
    assert (await db.get_rule(post.rule_id))["enabled"]


async def test_the_right_can_be_taken_away(postgres, clock, guild, admin, monkeypatch):
    async def off(_guild, capability):
        return False if capability == scheduled_posts.CAPABILITY else None

    monkeypatch.setattr("governance.execution.get_capability_override", off)
    with pytest.raises(UnauthorizedAutomationMutationError):
        await _save(guild, admin)


async def test_an_administrator_does_not_reach_other_rules(
    postgres, clock, guild, admin
):
    rule_id = await db.insert_rule(
        guild_id=GUILD,
        name="roles",
        trigger_kind="interval",
        action_kind="assign_role",
        trigger_config={"interval_minutes": 60},
        action_config={"role_id": ROLE},
    )
    for change in (
        pipeline.switch(guild, admin, rule_id, True),
        pipeline.delete(guild, admin, rule_id),
    ):
        with pytest.raises(UnknownAutomationRuleError):
            await change
    with pytest.raises(UnauthorizedAutomationMutationError):
        await pipeline.set_enabled(
            guild_id=GUILD,
            guild_owner_id=OWNER,
            rule_id=rule_id,
            enabled=True,
            actor_id=ADMIN,
        )


async def test_a_double_click_makes_one_post(postgres, clock, guild, admin):
    clock.now = utc(2000, 1, 1)  # created_at is the database's own clock
    often = {
        "name": "Often",
        "trigger_kind": "interval",
        "trigger_config": {"interval_minutes": 60},
    }
    await pipeline.set_zone(guild, admin, "Europe/Amsterdam")
    for asked in ({}, often):
        first, second = await asyncio.gather(
            _save(guild, admin, zone="", **asked),
            _save(guild, admin, zone="", **asked),
        )
        assert first.rule_id == second.rule_id
    with pytest.raises(PostError, match="same name"):
        await _save(guild, admin, text="Something else")


async def test_twenty_posts_also_with_two_tabs(postgres, clock, guild, admin):
    for n in range(19):
        await _save(guild, admin, zone="" if n else "Europe/Amsterdam", name=f"p{n}")
    answers = await asyncio.gather(
        *(_save(guild, admin, zone="", name=f"q{n}") for n in range(4)),
        return_exceptions=True,
    )
    assert sum(isinstance(a, PostError) for a in answers) == 3
    assert len(await db.list_rules_for_guild(GUILD)) == 20


async def test_a_time_needs_a_zone_first(postgres, clock, guild, admin):
    with pytest.raises(PostError, match="time zone"):
        await _save(guild, admin, zone="")


async def test_a_paused_post_stays_paused_when_changed(postgres, clock, guild, admin):
    post = await _save(guild, admin)
    await pipeline.switch(guild, admin, post.rule_id, False)
    saved = await _save(guild, admin, rule_id=post.rule_id, text="New")
    assert saved.next_run_at is None
    assert not (await db.get_rule(post.rule_id))["enabled"]


async def test_a_one_time_post_that_is_past_can_not_be_switched_on(
    postgres, clock, guild, admin
):
    once = {"repeat": "once", "time": "08:00", "date": "2026-12-28"}
    post = await _save(guild, admin, trigger_config=once)
    await pipeline.switch(guild, admin, post.rule_id, False)
    clock.now = EIGHT + DAY
    with pytest.raises(PostError, match="already past"):
        await pipeline.switch(guild, admin, post.rule_id, True)


# ---------------------------------------------------------------------------
# The screens that existed before
# ---------------------------------------------------------------------------


async def _weekly_rule():
    return await db.insert_rule(
        guild_id=GUILD,
        name="weekly-server-health-summary",
        trigger_kind="interval",
        action_kind="post_readiness_summary",
        trigger_config={"interval_minutes": 10080},
        action_config={"channel_id": CHANNEL},
    )


async def test_setup_switches_a_rule_on_with_a_planned_moment(postgres, clock, guild):
    from services.setup_operations import SetupOperation, apply_operations

    rule_id = await _weekly_rule()
    enable = SetupOperation(
        kind="enable_automation_rule",
        subsystem="automation",
        automation_rule_id=rule_id,
    )
    await apply_operations([enable], guild=guild, actor=guild.owner)
    rule = await db.get_rule(rule_id)
    assert rule["enabled"] and rule["next_run_at"] == clock.now + timedelta(days=7)
    assert rule["trigger_config"]["start_at"] == clock.now.isoformat()


async def test_the_automation_panel_switches_a_rule_on_with_a_planned_moment(
    postgres, clock, guild
):
    from types import SimpleNamespace

    from views.diagnostic.automation_panel import _commit_set_enabled

    rule_id = await _weekly_rule()
    ok, words = await _commit_set_enabled(
        SimpleNamespace(guild=guild, user=guild.owner), rule_id=rule_id, enabled=True
    )
    assert ok, words
    rule = await db.get_rule(rule_id)
    assert rule["enabled"] and rule["next_run_at"] == clock.now + timedelta(days=7)


# ---------------------------------------------------------------------------
# What a screen gets
# ---------------------------------------------------------------------------


async def test_the_overview(postgres, clock, guild, admin):
    post = await _save(guild, admin, title="Hello", ping_role_id=str(ROLE))
    clock.now = EIGHT
    await _scheduler(guild).tick()
    shown = await scheduled_posts.overview(guild)
    assert shown["clock"] == "off"
    assert (shown["zone"], shown["zone_guess"]) == ("Europe/Amsterdam",) * 2
    (one,) = shown["posts"]
    assert one["id"] == str(post.rule_id)
    assert one["when_words"] == "Every day at 08:00"
    assert one["next"][0] == (EIGHT + DAY).isoformat()
    assert len(one["next"]) == 3
    assert one["last"]["status"] == "success"
    assert one["last"]["link"].endswith(f"/{GUILD}/{CHANNEL}/12345")
    assert one["ping"] == {"id": str(ROLE), "name": "Players"}
    assert one["made_by"]["staff"] and one["problem"] == ""
    assert [r["name"] for r in shown["roles"]] == ["Players"]


async def test_the_migration_runs_twice(postgres):
    from pathlib import Path

    import utils.db

    folder = Path(utils.db.__file__).resolve().parents[2] / "migrations"
    sql = (folder / "134_scheduled_posts.sql").read_text(encoding="utf-8")
    for _ in range(2):
        await pool.execute(sql)


async def test_the_screens_make_a_post(postgres, guild, admin):
    """/posts, "Yes" to the time zone, New post, the form, Save: for real."""
    from views.server_management import posts as screens

    press = AsyncMock(guild=guild, user=admin, channel=guild.get_channel(CHANNEL))
    drawn = {}

    async def show(_self, _press, new):
        drawn["now"] = new

    with pytest.MonkeyPatch.context() as m:
        m.setattr(screens._Screen, "show", show)
        _, question = await screens.build_posts(press)
        await question.yes(press)
        assert isinstance(drawn["now"], screens.ListScreen)
        await drawn["now"].new(press)
        form = press.response.send_modal.await_args.args[0]
        form.message._value, form.time._value = "Good morning!", "8:00"
        form.name._value = ""
        await form.on_submit(press)
        page = drawn["now"]
        await page.save(press)
        page.busy = False
        await page.save(press)  # the same page once more changes it, no second post
    found = await scheduled_posts.overview(guild)
    (post,) = found["posts"]
    assert found["zone"] == "Europe/Amsterdam"
    assert (post["name"], post["on"]) == ("Good morning!", True)
    assert post["when_words"] == "Every day at 08:00" and len(post["next"]) == 3
    assert "Saved" in drawn["now"].embed().description
