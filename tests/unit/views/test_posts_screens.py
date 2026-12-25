"""The screens of posts on a schedule, pressed through the real views."""

from __future__ import annotations

import asyncio
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services import scheduled_posts as posts
from services.automation_mutation import PostSaved, ZoneChanged
from tests.support.posts_world import (
    ADMIN,
    CHANNEL,
    MODERATOR,
    ROLE,
    make_guild,
    make_member,
    utc,
)
from views.server_management import posts as screens
from views.server_management.hub import ServerManagementHubView

NOW = utc(2026, 12, 25, 18, 35)  # 19:35 in Amsterdam
STRANGER = 704


@pytest.fixture
def guild():
    return make_guild()


class Pipeline:
    """Stands in for the writes; remembers them."""

    def __init__(self) -> None:
        self.saved: list[dict] = []
        self.zone = "Europe/Amsterdam"
        self.switch, self.delete = AsyncMock(), AsyncMock()

    async def save_post(self, guild, member, **asked):
        await asyncio.sleep(0)
        rule_id = asked.pop("rule_id")
        draft = posts.check(guild, **asked)
        self.saved.append({"rule_id": rule_id, **asked})
        return PostSaved(rule_id or 7, draft.name, utc(2026, 12, 26, 7), draft.notes)

    async def set_zone(self, guild, member, name):
        self.zone = name
        return ZoneChanged(name, ("Old one",))


def _post(number: int = 1, **more):
    return {
        "id": str(number),
        "name": f"Post {number}",
        "on": True,
        "channel": {"id": str(CHANNEL), "name": "general"},
        "text": "Hello",
        "title": "",
        "ping": None,
        "trigger_kind": "scheduled_time",
        "when": {"repeat": "daily", "time": "08:00"},
        "when_words": "Every day at 08:00",
        "next": ["2026-12-26T07:00:00+00:00"],
        "last": None,
        "problem": "",
        "made_by": {"id": str(ADMIN), "name": "Alex", "staff": True},
        **more,
    }


@pytest.fixture
def world(monkeypatch, guild):
    pipeline = Pipeline()
    state = SimpleNamespace(pipeline=pipeline, posts=[], clock="running", guess="")

    async def overview(_guild):
        return {
            "zone": pipeline.zone,
            "zone_guess": state.guess,
            "zones": [
                {"name": n, "words": w}
                for n, w in screens.schedule_times.find_zones("", NOW)
            ],
            "posts": state.posts,
        }

    monkeypatch.setattr(screens, "AutomationMutationPipeline", lambda: pipeline)
    monkeypatch.setattr(screens, "_now", lambda: NOW)
    monkeypatch.setattr(posts, "overview", overview)
    monkeypatch.setattr(posts, "clock_state", lambda: state.clock)
    monkeypatch.setattr(
        "views.server_management.hub.clock_state", lambda: state.clock
    )
    return state


def _press(guild, user_id=ADMIN):
    """A press on a private message; what it draws lands in ``.drawn``."""
    press = MagicMock(spec=discord.Interaction)
    press.guild, press.guild_id = guild, guild.id
    press.user = guild.get_member(user_id) or make_member(guild, user_id)
    press.channel = guild.get_channel(CHANNEL)
    press.message = SimpleNamespace(
        id=55, flags=SimpleNamespace(ephemeral=True), edit=AsyncMock()
    )
    press.drawn, press.form = [], None
    done = {"yes": False}

    def answer(**kwargs):
        done["yes"] = True
        press.drawn.append(kwargs)

    def defer(**_):
        done["yes"] = True

    def modal(form):
        done["yes"] = True
        press.form = form

    press.response = MagicMock()
    press.response.is_done = lambda: done["yes"]
    press.response.edit_message = AsyncMock(side_effect=answer)
    press.response.send_message = AsyncMock(
        side_effect=lambda content=None, **k: answer(content=content, **k)
    )
    press.response.defer = AsyncMock(side_effect=defer)
    press.response.send_modal = AsyncMock(side_effect=modal)
    press.edit_original_response = AsyncMock(side_effect=answer)
    press.followup = MagicMock()
    press.followup.send = AsyncMock(side_effect=answer)
    press.followup.edit_message = AsyncMock(
        side_effect=lambda message_id, **k: answer(**k)
    )
    return press


def _item(view, words):
    return next(
        c
        for c in view.children
        if words in str(getattr(c, "label", None) or getattr(c, "placeholder", None))
    )


async def _do(view, words, guild, *, values=None, user_id=ADMIN):
    """Press what is called *words*, as Discord does: first the check."""
    press, item = _press(guild, user_id), _item(view, words)
    if values is not None:
        item._values = values
    if await view.interaction_check(press):
        await item.callback(press)
    return press


def _shown(press):
    last = press.drawn[-1]
    return last["view"], f"{last['embed'].title}\n{last['embed'].description}"


async def _fill(form, guild, **fields):
    for name, value in fields.items():
        getattr(form, name)._value = value
    press = _press(guild)
    if await form.interaction_check(press):
        await form.on_submit(press)
    return press


async def _open(guild):
    press = _press(guild)
    await screens.open_posts(press)
    assert press.drawn[-1]["ephemeral"] is True
    return _shown(press)


async def _page(guild, **fields):
    """/posts → New post → the form filled in."""
    view, _ = await _open(guild)
    form = (await _do(view, "New post", guild)).form
    asked = {"message": "Good morning!", "time": "8:00", "name": "", **fields}
    return _shown(await _fill(form, guild, **asked))


def _fits(view):
    rows: dict[int, int] = {}
    view.to_components()  # raises when a row is too full
    for child in view.children:
        rows[child.row or 0] = rows.get(child.row or 0, 0) + child.width
        assert len(getattr(child, "options", ())) <= 25
    assert len(view.to_components()) <= 5
    assert all(width <= 5 for width in rows.values())


async def test_the_smallest_path(guild, world):
    page, words = await _page(guild)
    for piece in (
        f"<#{CHANNEL}>",
        "Every day at 08:00, Amsterdam time",
        "tomorrow at 08:00",
        "Good morning!",
    ):
        assert piece in words
    assert "⚠️" not in words
    _fits(page)
    view, words = _shown(await _do(page, "Save", guild))
    assert isinstance(view, screens.ListScreen)
    assert f"goes out tomorrow at 08:00 in <#{CHANNEL}>" in words
    (saved,) = world.pipeline.saved
    assert saved["rule_id"] is None
    assert saved["trigger_config"]["repeat"] == "daily"


async def test_two_presses_on_save_save_once(guild, world):
    page, _ = await _page(guild)
    await asyncio.gather(_do(page, "Save", guild), _do(page, "Save", guild))
    assert len(world.pipeline.saved) == 1


async def test_a_wrong_time_keeps_the_text(guild, world):
    page, words = await _page(guild, time="eight")
    assert "Write the time like 8:00" in words and "Good morning!" in words
    page, words = _shown(await _do(page, "Save", guild))
    assert "Write the time like 8:00" in words and not world.pipeline.saved
    form = (await _do(page, "Text and time", guild)).form
    assert form.message.default == "Good morning!" and form.time.default == "eight"
    _, words = _shown(
        await _fill(form, guild, message="Good morning!", time="9:00", name="")
    )
    assert "tomorrow at 09:00" in words


async def test_a_save_that_breaks_keeps_the_page(guild, world, monkeypatch):
    page, _ = await _page(guild)
    monkeypatch.setattr(
        world.pipeline, "save_post", AsyncMock(side_effect=RuntimeError("db"))
    )
    page, words = _shown(await _do(page, "Save", guild))
    assert "Please try again" in words and "Good morning!" in words
    assert not page.busy


async def test_chosen_days_with_a_ping_fits_on_the_page(guild, world):
    page, _ = await _page(guild)
    page, words = _shown(await _do(page, "How often", guild, values=["weekly"]))
    assert "Choose at least one day" in words
    page, words = _shown(await _do(page, "which days", guild, values=["3", "0"]))
    assert "Every Monday and Thursday at 08:00" in words
    page, _ = _shown(await _do(page, "More", guild))
    _fits(page)
    role = guild.get_role(ROLE)
    page, words = _shown(await _do(page, "Ping", guild, values=[role]))
    assert f"<@&{ROLE}>" in words
    _fits(page)
    seen = (await _do(page, "See it", guild)).drawn[-1]
    assert f"<@&{ROLE}>" in seen["content"] and seen["ephemeral"] is True
    assert seen["allowed_mentions"].to_dict() == {"parse": []}
    await _do(page, "Save", guild)
    assert world.pipeline.saved[0]["trigger_config"]["days"] == [0, 3]
    assert world.pipeline.saved[0]["ping_role_id"] == ROLE


async def test_every_three_hours_counts_from_the_time(guild, world):
    page, _ = await _page(guild)
    page, words = _shown(await _do(page, "How often", guild, values=["180"]))
    # 19:35 now, counted from 08:00: 20:00 is the next one.
    assert "Every 3 hours" in words and "today at 20:00" in words
    assert not [c for c in page.children if "More" in str(getattr(c, "label", ""))]
    await _do(page, "Save", guild)
    assert world.pipeline.saved[0]["trigger_kind"] == "interval"


async def test_once_asks_for_the_date(guild, world):
    page, _ = await _page(guild)
    press = await _do(page, "How often", guild, values=["once"])
    page, words = _shown(press)
    assert "Write the date like" in words
    filled = {"message": "Hi", "time": "8:00", "name": ""}
    _, words = _shown(await _fill(press.form, guild, date="24 Dec 2026", **filled))
    assert "already past" in words
    _, words = _shown(await _fill(press.form, guild, date="31 Dec 2026", **filled))
    assert "Once, on 31 Dec 2026 at 08:00" in words and "Thu 31 Dec" in words


async def test_first_use_asks_for_the_time_zone(guild, world):
    world.pipeline.zone, world.guess = "", "Europe/Amsterdam"
    view, words = await _open(guild)
    assert "Is it 19:35 where you are?" in words
    places, _ = _shown(await _do(view, "No, choose", guild))
    _fits(places)
    form = (await _do(places, "Another place", guild)).form
    found, _ = _shown(await _fill(form, guild, city="Lisbon"))
    assert [o.value for o in found.menu.options] == ["Europe/Lisbon"]
    nothing, words = _shown(await _fill(form, guild, city="Xyz"))
    assert "Nothing found" in words and len(nothing.menu.options) > 20
    view, words = _shown(await _do(view, "Yes", guild))
    assert isinstance(view, screens.ListScreen)
    assert "Your time zone is Amsterdam" in words and "Old one" in words


@pytest.mark.parametrize(
    ("clock", "words"),
    [("running", ""), ("off", "Posts do not go out yet"), ("stuck", "may be late")],
)
async def test_every_screen_is_honest_about_the_clock(guild, world, clock, words):
    world.clock, world.posts = clock, [_post()]
    view, listed = await _open(guild)
    post, opened = _shown(await _do(view, "Open a post", guild, values=["1"]))
    _, asked = _shown(await _do(post, "Delete", guild))
    _, zone = _shown(await _do(view, "Time zone", guild))
    page, edited = _shown(await _do(post, "Change", guild))
    for text in (listed, opened, asked, zone, edited):
        assert words in text
        assert ("do not go out yet" in text) is (clock == "off")
    _, saved = _shown(await _do(page, "Save", guild))
    assert ("goes out once posts are switched on" in saved) is (clock == "off")


async def test_twenty_long_posts_fit(guild, world):
    everything = ", ".join(screens.schedule_times.DAYS)
    world.posts = [
        _post(
            n,
            name="*" * 50,
            when_words=everything * 2,
            problem="Stopped: " + "x" * 300,
            made_by={"id": "1", "name": "_" * 32, "staff": False},
        )
        for n in range(20)
    ]
    view, words = await _open(guild)
    _fits(view)
    assert len(words) < 4096 and words.count("⚠️") == 20
    refused = (await _do(view, "New post", guild)).drawn[-1]
    assert "You have 20 posts" in refused["content"]


async def test_the_list_says_who_made_it(guild, world):
    left = {"id": "5", "name": "Robin", "staff": False}
    world.posts = [_post(1), _post(2, made_by=left), _post(3, problem="Stopped: x")]
    _, words = await _open(guild)
    assert "Made by Robin (no longer staff)" in words and "Alex" not in words
    assert "Stopped: x" in words


async def test_pause_and_delete(guild, world):
    world.posts = [_post()]
    view, _ = await _open(guild)
    post, _ = _shown(await _do(view, "Open a post", guild, values=["1"]))
    _fits(post)
    _, words = _shown(await _do(post, "Pause", guild))
    assert "Paused" in words
    assert world.pipeline.switch.await_args.args[2:] == (1, False)
    asked, _ = _shown(await _do(post, "Delete", guild))
    world.pipeline.delete.assert_not_awaited()
    world.posts = []
    _, words = _shown(await _do(asked, "Delete", guild))
    world.pipeline.delete.assert_awaited_once()
    assert "is deleted" in words


async def test_changing_an_interval_keeps_its_start(guild, world):
    when = {"interval_minutes": 300, "start_at": "2026-12-01T07:00:00+00:00"}
    world.posts = [_post(trigger_kind="interval", when=when, title="A card")]
    view, _ = await _open(guild)
    post, _ = _shown(await _do(view, "Open a post", guild, values=["1"]))
    page, words = _shown(await _do(post, "Change", guild))
    assert "Every 5 hours" in words and "counted from 08:00" in words
    typed = page.typed
    assert typed.asked()["trigger_config"] == when
    assert typed.title == "A card" and typed.rule_id == 1


async def test_a_one_time_post_that_went_out_is_done(guild, world):
    # It stays switched on in the database; there is just no moment left.
    sent = {"status": "success", "at": "2026-12-28T07:00:00+00:00", "link": "", "run_id": "1"}
    once = {"repeat": "once", "time": "08:00", "date": "2026-12-28"}
    world.posts = [_post(when=once, on=True, next=[], last=sent)]
    view, words = await _open(guild)
    assert "✅" in words and "no next time" not in words
    post, _ = _shown(await _do(view, "Open a post", guild, values=["1"]))
    labels = [getattr(c, "label", "") or "" for c in post.children]
    assert not any("Pause" in x or "Switch on" in x for x in labels)
    assert any("Delete" in x for x in labels)


async def test_an_interval_without_a_kept_start_can_be_changed(guild, world):
    when = {"interval_minutes": 180}
    world.posts = [_post(trigger_kind="interval", when=when)]
    view, _ = await _open(guild)
    post, _ = _shown(await _do(view, "Open a post", guild, values=["1"]))
    _, words = _shown(await _do(post, "Change", guild))
    assert "Every 3 hours" in words


@pytest.mark.parametrize("user_id", [MODERATOR, STRANGER])
async def test_only_administrators(guild, world, user_id):
    press = _press(guild, user_id)
    await screens.open_posts(press)
    assert press.drawn[-1]["embed"].description == "Only administrators can plan posts."
    assert press.drawn[-1].get("view") is None


async def test_rights_are_checked_at_every_press(guild, world):
    page, _ = await _page(guild)
    form = (await _do(page, "Text and time", guild)).form
    guild.get_member(ADMIN).guild_permissions = discord.Permissions(ban_members=True)
    press = await _do(page, "Save", guild)
    assert press.drawn[-1]["content"] == "Only administrators can plan posts."
    press = await _fill(form, guild, message="x", time="8:00", name="")
    assert press.drawn[-1]["content"] == "Only administrators can plan posts."
    assert not world.pipeline.saved


async def test_after_fourteen_minutes_the_text_is_still_there(guild, world):
    page, _ = await _page(guild)
    assert page.timeout == 14 * 60
    await page.on_timeout()
    last = page.press.drawn[-1]
    assert "Not saved" in last["embed"].title
    assert "Good morning!" in last["embed"].description
    assert all(item.disabled for item in page.children)


async def test_popup_titles_and_labels_fit(guild, world):
    zone = "America/Argentina/ComodRivadavia"
    new = screens.Typed(zone=zone, repeat="once")
    old = screens.Typed(zone=zone, rule_id=1)
    forms = [
        screens.PostForm(new, None),
        screens.PostForm(old, None),
        screens.PlaceForm(None),
    ]
    for form in forms:
        assert len(form.title) <= 45
        assert all(len(field.label) <= 45 for field in form.children)


@pytest.mark.parametrize(
    ("clock", "owner", "there"),
    [("off", False, False), ("off", True, True), ("running", False, True)],
)
async def test_the_hub_button(monkeypatch, world, clock, owner, there):
    world.clock = clock
    monkeypatch.setattr(
        "views.server_management.hub.is_platform_owner", lambda _id: owner
    )
    view = ServerManagementHubView.for_viewer(ADMIN)
    ids = {getattr(c, "custom_id", "") for c in view.children}
    assert ("server_management:posts" in ids) is there


def test_near_days_have_words(monkeypatch):
    monkeypatch.setattr(screens, "_now", lambda: NOW)
    at = datetime.fromisoformat("2026-12-25T23:30:00+00:00")  # 26 Dec there
    assert screens._moment(at, "Europe/Amsterdam") == "tomorrow at 00:30"
