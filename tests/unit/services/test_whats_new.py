"""News about SuperBot: who gets what, once a day, and never twice."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from services import whats_new_service as service
from utils import whats_new
from utils.whats_new import News

ROOT = Path(__file__).resolve().parents[3]
EVENING = datetime(2026, 12, 26, 18, 0, tzinfo=timezone.utc)


def _news(day, title, *, everyone=True, summary="You can now do this."):
    return News(day, title, "feature", summary, everyone)


ITEMS = (
    _news("2026-12-26", "Cards"),
    _news("2026-12-26", "Setup", everyone=False),
    _news("2026-12-25", "Quiz"),
    _news("2026-12-01", "Old"),
)


class Seen:
    """The rules of ``utils.db.whats_new`` in memory."""

    def __init__(self):
        self.rows: dict[int, dict[str, object]] = {}

    async def begin(self, guild_id, keys):
        for key in keys:
            self.rows.setdefault(guild_id, {}).setdefault(key, None)

    async def claim(self, guild_id, *, post, skip, today):
        rows = self.rows.setdefault(guild_id, {})
        known = bool(rows)
        if today in rows.values():
            return []
        for key in [*skip, *([] if known else post)]:
            rows.setdefault(key, None)
        if not known:
            return []
        fresh = [key for key in post if key not in rows]
        rows.update(dict.fromkeys(fresh, today))
        return fresh


def _guild(number=1, *, allowed=True):
    guild = MagicMock(id=number, unavailable=False)
    guild.me.guild_permissions = discord.Permissions.none()
    channel = MagicMock(spec=discord.TextChannel, id=50, guild=guild, mention="#news")
    channel.permissions_for.return_value = (
        discord.Permissions.all_channel() if allowed else discord.Permissions.none()
    )
    channel.send = AsyncMock()
    return guild, channel


@pytest.fixture
def world():
    """One server that chose #news for everyone, and knows everything but today."""
    seen = Seen()
    guild, channel = _guild()
    state = SimpleNamespace(
        seen=seen,
        guild=guild,
        channel=channel,
        choice=service.Choice("everyone", 50),
        items=ITEMS,
        zone="",
    )

    def news(*, staff):
        return tuple(i for i in state.items if staff or i.everyone)

    with (
        patch.object(service, "db", seen),
        patch.object(service, "news", news),
        patch.object(service, "choice", AsyncMock(side_effect=lambda _: state.choice)),
        patch(
            "services.scheduled_posts.server_zone",
            AsyncMock(side_effect=lambda _: state.zone),
        ),
        patch(
            "core.runtime.guild_resources.resolve_channel",
            side_effect=lambda *_a, **_k: state.channel,
        ),
    ):
        yield state


async def _run(world, now=EVENING):
    return await service.send_due(SimpleNamespace(guilds=[world.guild]), now)


def _posted(world):
    embed = world.channel.send.await_args.kwargs["embed"]
    return [field.name.split(" ", 1)[1] for field in embed.fields]


async def test_one_post_with_everything_new_and_no_pings(world):
    await world.seen.begin(1, [ITEMS[3].key])
    assert await _run(world) == 1
    assert _posted(world) == ["Cards", "Quiz"]
    mentions = world.channel.send.await_args.kwargs["allowed_mentions"]
    assert not (mentions.everyone or mentions.users or mentions.roles)
    # Again the same evening, and by a second bot during an update.
    assert await _run(world) == 0
    world.channel.send.assert_awaited_once()


async def test_what_comes_later_that_day_waits_for_tomorrow(world):
    await world.seen.begin(1, [ITEMS[3].key])
    await _run(world)
    world.items = (_news("2026-12-26", "Late"), *ITEMS)
    assert await _run(world) == 0
    assert await _run(world, EVENING.replace(day=27)) == 1
    assert _posted(world) == ["Late"]


async def test_the_first_time_nothing_old_is_posted(world):
    assert await _run(world) == 0
    world.channel.send.assert_not_awaited()
    assert await _run(world, EVENING.replace(day=27)) == 0


async def test_members_never_get_staff_news_also_not_after_a_switch(world):
    await world.seen.begin(1, [ITEMS[3].key])
    await _run(world)
    assert "Setup" not in _posted(world)
    world.choice = service.Choice("staff", 50)
    assert await _run(world, EVENING.replace(day=27)) == 0


async def test_staff_get_everything(world):
    world.choice = service.Choice("staff", 50)
    await world.seen.begin(1, [ITEMS[3].key])
    await _run(world)
    assert _posted(world) == ["Cards", "Setup", "Quiz"]


async def test_not_before_the_evening_of_the_server(world):
    await world.seen.begin(1, [ITEMS[3].key])
    noon = EVENING.replace(hour=12)
    assert await _run(world, noon) == 0
    world.zone = "Asia/Tokyo"  # 21:00 there
    with patch(
        "utils.schedule_times.zone",
        return_value=__import__("datetime").timezone(
            __import__("datetime").timedelta(hours=9)
        ),
    ):
        assert await _run(world, noon) == 1


async def test_off_and_a_lost_channel_post_nothing_and_forget_nothing(world):
    await world.seen.begin(1, [ITEMS[3].key])
    world.choice = service.Choice("off", None)
    assert await _run(world) == 0
    world.choice = service.Choice("everyone", 50)
    good, world.channel = world.channel, None
    assert await _run(world) == 0
    _, world.channel = _guild(allowed=False)
    assert await _run(world) == 0
    world.channel = good
    assert await _run(world) == 1


async def test_a_server_that_breaks_does_not_stop_the_next(world):
    await world.seen.begin(1, [ITEMS[3].key])
    broken = MagicMock(id=9, unavailable=False)
    calls = AsyncMock(side_effect=[RuntimeError, world.choice])
    with patch.object(service, "choice", calls):
        bot = SimpleNamespace(guilds=[broken, world.guild])
        assert await service.send_due(bot, EVENING) == 1


async def test_saving_starts_empty_before_it_switches_on():
    guild, channel = _guild()
    order = []

    def note(name):
        async def done(*args, **_kwargs):
            order.append((name, args[-1] if name == "begin" else args))

        return done

    with (
        patch.object(service, "db", SimpleNamespace(begin=note("begin"))),
        patch.object(service, "news", lambda *, staff: ITEMS if staff else ()),
        patch(
            "services.binding_mutation.BindingMutationPipeline.set_binding",
            note("channel"),
        ),
        patch(
            "services.settings_mutation.SettingsMutationPipeline.set_value", note("on")
        ),
    ):
        await service.save(guild, MagicMock(), "everyone", channel)
        assert [name for name, _ in order] == ["begin", "channel", "on"]
        assert len(order[0][1]) == len(ITEMS)
        with pytest.raises(ValueError):
            await service.save(guild, MagicMock(), "staff", None)


def test_a_busy_day_fits_in_one_message():
    items = [_news("2026-12-26", f"T{n}", summary="word " * 300) for n in range(20)]
    embed = service.post_embed(items)
    assert len(embed.fields) == 8
    assert len(embed) < 6000
    assert "And 12 more" in embed.footer.text


# --------------------------------------------------- the file the bot reads


def _exporter():
    path = ROOT / "scripts" / "export_dashboard_data.py"
    spec = importlib.util.spec_from_file_location("export_for_news", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_the_bot_has_todays_changelog():
    text = (ROOT / "docs" / "bot-changelog.md").read_text(encoding="utf-8")
    committed = json.loads(whats_new.NEWS_FILE.read_text(encoding="utf-8"))["news"]
    assert committed == _exporter().parse_bot_news(text), (
        "stale: run python3.10 scripts/export_dashboard_data.py"
    )
    assert whats_new.news(staff=False)
    keys = [item.key for item in whats_new.news(staff=True)]
    assert len(set(keys)) == len(keys)


def test_every_new_entry_says_who_it_is_for():
    text = (ROOT / "docs" / "bot-changelog.md").read_text(encoding="utf-8")
    entries = re.split(r"(?m)^## (?=\d{4}-)", text)[1:]
    recent = [entry for entry in entries if entry[:10] >= "2026-12-26"]
    unmarked = [
        entry.splitlines()[0]
        for entry in recent
        if not re.search(r"(?m)^> For (everyone|staff) · ", entry)
    ]
    assert recent and not unmarked


def test_without_a_mark_it_is_for_staff():
    parse = _exporter().parse_bot_news
    text = "## 2026-12-26 — A (fix)\n\nWords.\n\n## 2026-12-26 — B\n\n> For everyone\n\nMore."
    assert [(e["title"], e["audience"], e["summary"]) for e in parse(text)] == [
        ("A", "staff", "Words."),
        ("B", "everyone", "More."),
    ]


@pytest.mark.parametrize(
    "words", ["what's new", "news", "changelog", "wat is er nieuw", "nieuws", "updates"]
)
def test_help_finds_it_in_both_languages(words):
    from services import task_finder

    found = task_finder.find(words, allowed=lambda _entry: True)
    assert found and found[0].destination == "member:news"
