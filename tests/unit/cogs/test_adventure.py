"""Adventures from the invitation to the ending, by pressing the real buttons.

Discord is a small fake that keeps messages. The rows are kept in memory, and in
a real Postgres as well when ``DATABASE_URL`` is set (not with ``-n``: the tests
share one server id).
"""

from __future__ import annotations

import asyncio
import copy
import os
import random
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
import pytest_asyncio

from cogs.adventure_cog import AdventureCog
from services import adventure_service as service
from services import character_service
from services.adventure.limits import Limits
from services.ai_gateway import PictureLevel, StoryMode
from services.adventure import rules
from services.adventure.config import MAX_PER_MEMBER
from services.adventure.story import stories
from services.adventure_service import AdventureError
from utils.characters import character_of, stat_levels
from utils.db import adventure as db
from utils.db import pool
from views.adventure import menu, render

GUILD = 9_000_000_000_000_000_122
CHANNEL = 500
ANN, BOB, EVE = 1, 2, 3


class Memory:
    """``utils.db.adventure`` with dictionaries, one transaction at a time."""

    def __init__(self) -> None:
        self.rows: dict[int, dict] = {}
        self.people: dict[int, dict[int, dict]] = {}
        self.journal: dict[int, list[dict]] = {}
        self.lock = asyncio.Lock()

    @asynccontextmanager
    async def transaction(self):
        async with self.lock:
            before = copy.deepcopy((self.rows, self.people, self.journal))
            try:
                yield None
            except BaseException:
                self.rows, self.people, self.journal = before
                raise

    async def lock_guild(self, guild_id, *, conn):
        pass

    async def insert(self, *, conn, **values):
        new = len(self.rows) + 1
        self.rows[new] = {
            "id": new, "status": "lobby", "state": None, "revision": 1, "shown": 0,
            "thread_id": None, "lobby_id": None, "message_id": None, "note": "",
            "shown_scene": None, "ending": None, "updated_at": _now(), **values,
        }
        self.people[new], self.journal[new] = {}, []
        return new

    async def get(self, adventure_id, *, lock=False, conn=None):
        return copy.deepcopy(self.rows.get(adventure_id))

    async def without_mode_channel(self):
        return sorted({r["channel_id"] for r in self.rows.values() if r["mode_channel_id"] is None})

    async def set_mode_channel(self, channel_id, mode_channel_id):
        for row in self.rows.values():
            if row["channel_id"] == channel_id and row["mode_channel_id"] is None:
                row["mode_channel_id"] = mode_channel_id

    async def players(self, adventure_id, *, conn=None):
        return copy.deepcopy(list(self.people[adventure_id].values()))

    async def save(self, adventure_id, *, conn, **values):
        row = self.rows[adventure_id]
        row.update(copy.deepcopy(values), revision=row["revision"] + 1, updated_at=_now())
        return row["revision"]

    async def add_turn(self, adventure_id, turn, scene, choices, events, *, conn):
        assert turn not in [t["turn"] for t in self.journal[adventure_id]]
        self.journal[adventure_id].append(
            copy.deepcopy({
                "turn": turn, "scene": scene, "choices": choices, "events": events, "told": None,
                "told_mode": None,
            }),
        )

    async def put_player(self, adventure_id, user_id, hero, *, conn):
        self.people[adventure_id].setdefault(user_id, {"user_id": user_id, "is_gone": False})
        self.people[adventure_id][user_id]["hero"] = hero

    async def remove_player(self, adventure_id, user_id, *, conn):
        del self.people[adventure_id][user_id]

    async def mark_gone(self, adventure_id, user_id, *, conn):
        self.people[adventure_id][user_id]["is_gone"] = True

    async def set_lobby_message(self, adventure_id, message_id):
        self.rows[adventure_id]["lobby_id"] = message_id

    async def set_thread(self, adventure_id, thread_id):
        self.rows[adventure_id]["thread_id"] = thread_id

    async def mark_shown(self, adventure_id, revision, message_id, scene):
        row = self.rows[adventure_id]
        if row["shown"] <= revision:
            row.update(shown=revision, message_id=message_id, shown_scene=scene)

    async def needs_attention(self, now, stale):
        found = []
        for row in self.rows.values():
            is_open = row["status"] in service.OPEN
            is_due = bool(row["deadline"] and row["deadline"] <= now)
            behind = row["shown"] < row["revision"] and row["updated_at"] <= stale
            if (is_open and is_due) or behind:
                found.append({"id": row["id"], "guild_id": row["guild_id"], "is_due": is_due})
        return found

    async def count_open(self, guild_id, *, conn):
        return sum(r["status"] in service.OPEN for r in self.rows.values())

    async def open_lobbies(self, guild_id):
        return [
            copy.deepcopy(row)
            for row in sorted(self.rows.values(), key=lambda r: -r["id"])
            if row["status"] == "lobby" and row["lobby_id"] is not None
        ]

    async def open_for_member(self, guild_id, user_id, *, conn=None):
        return [
            copy.deepcopy(row)
            for row in self.rows.values()
            if row["status"] in service.OPEN
            and (
                (user_id in self.people[row["id"]]
                 and not self.people[row["id"]][user_id]["is_gone"])
                or (row["status"] == "lobby" and row["host_id"] == user_id)
            )
        ]

    async def endings(self, guild_id, user_id):
        return [
            {"story": r["story"], "ending": r["ending"], "times": 1}
            for r in self.rows.values()
            if r["status"] == "finished" and user_id in self.people[r["id"]]
        ]

    async def turns(self, adventure_id):
        return copy.deepcopy(self.journal[adventure_id])

    async def told(self, adventure_id, turn):
        return next(
            (
                (t["told"] or "", t["told_mode"])
                for t in self.journal[adventure_id] if t["turn"] == turn
            ),
            ("", None),
        )

    async def set_told(self, adventure_id, turn, text, mode):
        for row in self.journal[adventure_id]:
            if row["turn"] == turn:
                row["told"], row["told_mode"] = text, mode

    async def count_ai_call(self, adventure_id, most, *, conn):
        return self._counted(("adventure", adventure_id), most)

    async def count_ai_call_today(self, guild_id, most, *, conn):
        return self._counted(("server", guild_id), most)

    def _counted(self, key, most):
        # Kept in ``rows`` so a transaction that fails takes it back.
        calls = self.rows[max(self.rows)].setdefault("calls", {})
        if calls.get(key, 0) >= most:
            return False
        calls[key] = calls.get(key, 0) + 1
        return True

    async def put_back(self, adventure_id, **values):
        self.rows[adventure_id].update(values)


async def _put_back(adventure_id, **values):
    """Change a stored row behind the service's back (time travel)."""
    for column, value in values.items():
        await pool.execute(
            f"UPDATE adventures SET {column}=$2 WHERE id=$1",  # noqa: S608
            (adventure_id, value),
        )


def _choices(monkeypatch):
    """What the admins chose; a test changes it while a game goes on."""
    from services.adventure import illustrations, limits, modes

    state = SimpleNamespace(
        story=StoryMode.STANDARD, picture=PictureLevel.STANDARD, stories={}, limits=limits.Limits(),
    )
    monkeypatch.setattr(limits, "of_guild", AsyncMock(side_effect=lambda _g: state.limits))
    monkeypatch.setattr(modes, "story_mode", AsyncMock(side_effect=lambda _g, place: state.stories.get(place, state.story)))
    monkeypatch.setattr(
        illustrations, "picture_level", AsyncMock(side_effect=lambda _g, _place: state.picture),
    )
    return state


@pytest.fixture
def chosen(store, monkeypatch):
    return _choices(monkeypatch)


@pytest_asyncio.fixture(params=["memory", "postgres"])
async def store(request, monkeypatch):
    _choices(monkeypatch)
    monkeypatch.setattr(menu, "members_can_start", AsyncMock(return_value=True))
    monkeypatch.setattr(service, "_dice", random.Random(4))
    if request.param == "memory":
        memory = Memory()
        for name in dir(Memory):
            if not name.startswith("_") and hasattr(db, name):
                monkeypatch.setattr(db, name, getattr(memory, name))
        monkeypatch.setattr(pool, "transaction", memory.transaction)
        nobody = character_service.Sheet(
            character_of(None), tuple(stat_levels(character_of(None), {})), 0
        )
        monkeypatch.setattr(
            service.character_service, "sheet", AsyncMock(return_value=nobody)
        )
        request.getfixturevalue("nobody_learned")
        monkeypatch.setattr(
            service.game_xp_service, "award", AsyncMock(return_value=None)
        )
        yield SimpleNamespace(change=memory.put_back)
        return
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL unset — real-Postgres test skipped (CI)")
    await pool.init()
    await db.delete_for_guild(GUILD)
    try:
        yield SimpleNamespace(change=_put_back)
    finally:
        await db.delete_for_guild(GUILD)
        await pool.close()


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------- a small Discord


class Place:
    """A channel or thread that keeps its messages."""

    def __init__(self, world: World, place_id: int, kind: type) -> None:
        self.world, self.id = world, place_id
        self.messages: dict[int, SimpleNamespace] = {}
        self.fails = 0
        self.refuses_files = False
        self.mock = MagicMock(spec=kind)
        self.mock.id = place_id
        self.mock.guild = world.guild
        self.mock.send = self.send
        self.mock.get_partial_message = self.partial
        rights = discord.Permissions.all()
        self.mock.permissions_for = lambda _member: rights

    def _fail(self) -> None:
        if self.fails:
            self.fails -= 1
            raise discord.HTTPException(MagicMock(status=500), "down")

    async def send(self, content=None, *, embed, view=None, allowed_mentions=None, file=None):
        self._fail()
        if file is not None and self.refuses_files:
            raise discord.HTTPException(MagicMock(status=413), "too large")
        message = SimpleNamespace(
            id=self.world.next_id(), content=content, embed=embed, view=view,
            pings=allowed_mentions, jump_url="https://discord.com/x",
            attachments=[file] if file else [],
        )
        self.messages[message.id] = message
        return message

    def partial(self, message_id: int):
        async def edit(**changes):
            self._fail()
            if message_id not in self.messages:
                raise discord.NotFound(MagicMock(status=404), "gone")
            vars(self.messages[message_id]).update(changes)

        async def create_thread(**_options):
            thread = Place(self.world, message_id, discord.Thread)
            thread.mock.parent = self.mock
            self.world.places[message_id] = thread
            return thread.mock

        async def fetch():
            if message_id not in self.messages:
                raise discord.NotFound(MagicMock(status=404), "gone")
            return SimpleNamespace(embeds=[self.messages[message_id].embed])

        return SimpleNamespace(edit=edit, fetch=fetch, create_thread=create_thread)

    @property
    def newest(self) -> SimpleNamespace:
        return self.messages[max(self.messages)]


class World:
    def __init__(self) -> None:
        self._id = 1000
        self.guild = MagicMock(id=GUILD)
        self.places: dict[int, Place] = {}
        self.places[CHANNEL] = Place(self, CHANNEL, discord.TextChannel)
        self.bot = MagicMock()
        self.bot.get_guild = lambda gid: self.guild if gid == GUILD else None
        self.bot.get_channel = lambda cid: (
            self.places[cid].mock if cid in self.places else None
        )
        self.bot.fetch_channel = AsyncMock(
            side_effect=discord.NotFound(MagicMock(status=404), "gone"),
        )
        self.cog = AdventureCog(self.bot)

    def next_id(self) -> int:
        self._id += 1
        return self._id

    @property
    def channel(self) -> Place:
        return self.places[CHANNEL]

    @property
    def thread(self) -> Place:
        return next(p for key, p in self.places.items() if key != CHANNEL)

    def restart(self) -> None:
        """A new process: nothing but the database and Discord is left."""
        self.cog = AdventureCog(self.bot)

    async def press(self, user_id: int, custom_id: str, place: Place | None = None):
        """Press a button by its id; returns what was said in private."""
        interaction = MagicMock()
        interaction.user = _user(user_id)
        interaction.guild, interaction.guild_id = self.guild, GUILD
        interaction.channel = (place or self.channel).mock
        interaction.response.is_done = MagicMock(side_effect=[False] + [True] * 50)
        interaction.response.defer = AsyncMock()
        interaction.followup.send = AsyncMock()
        await self.cog._on_press(interaction, custom_id.removeprefix("adventure:"), None, "")
        interaction.response.defer.assert_awaited()
        return [
            call.kwargs.get("content") or call.kwargs["embed"].title
            for call in interaction.followup.send.await_args_list
        ]

    async def click(self, user_id: int, label: str, place: Place | None = None):
        """Press the button with this label on the newest message."""
        place = place or self.thread
        return await self.press(user_id, _id(place.newest, label), place)


def _user(user_id: int, *, staff: bool = False):
    user = MagicMock(spec=discord.Member)
    user.id = user_id
    user.guild_permissions = discord.Permissions(manage_channels=staff)
    return user


def _id(message, label: str) -> str:
    return next(b.custom_id for b in message.view.children if b.label == label)


async def _invite(world: World, host: int = ANN, pace: str = "live") -> int:
    await menu.post_lobby(
        world.guild, world.channel.mock, _user(host),
        story="aethermoor", level=2, pace=pace,
    )
    return (await service.mine(GUILD, host))[-1].id


async def _begin(world: World, *members: int, pace: str = "live") -> int:
    adventure_id = await _invite(world, pace=pace)
    for user_id, hero in zip(members, ("Warrior", "Mage", "Scout"), strict=False):
        assert await world.click(user_id, hero, world.channel) == []
    assert await world.click(members[0], "Begin", world.channel) == []
    return adventure_id


async def _play_to_the_end(world: World, *members: int) -> None:
    for _ in range(120):
        message = world.thread.newest
        first = message.view.children[0]
        if first.label == "Play again":
            return
        for user_id in members:
            if world.thread.newest is message and first.custom_id in [
                b.custom_id for b in message.view.children
            ]:
                await world.press(user_id, first.custom_id, world.thread)
    raise AssertionError("the adventure did not end")


# ------------------------------------------------------------------- the tests


@pytest.mark.asyncio
async def test_the_panel_lists_only_invitations_with_a_free_seat(store):
    world = World()
    assert await service.waiting_parties(GUILD) == []
    waiting = await _invite(world)
    await _invite(world, host=BOB)
    assert await world.click(BOB, "Warrior", world.channel) == []
    assert await world.click(BOB, "Begin", world.channel) == []
    assert [g.id for g in await service.waiting_parties(GUILD)] == [waiting]


@pytest.mark.asyncio
async def test_two_members_play_a_whole_story_through_restarts(store):
    world = World()
    adventure_id = await _begin(world, ANN, BOB)
    opening = world.thread.newest
    assert opening.content == "<@1> <@2>"  # calls the party, once
    assert "are playing" in world.channel.newest.embed.description
    assert world.channel.newest.view is None

    assert await world.click(ANN, "Study the seal") == []
    assert "Waiting for <@2>" in world.thread.newest.embed.description
    world.restart()
    await world.click(BOB, "Study the seal")
    assert world.thread.newest is not opening
    assert opening.view is None  # a turned page has no buttons
    assert world.thread.newest.content is None

    await _play_to_the_end(world, ANN, BOB)
    game = await service.get(adventure_id)
    assert game.status == service.FINISHED
    assert game.shown == game.revision
    assert "The end:" in world.thread.newest.embed.description
    assert "finished this story" in world.channel.newest.embed.description
    found = await service.endings_found(GUILD, ANN)
    assert found == {"aethermoor": {game.ending: 1}}
    page = menu.mine_embed(await service.mine(GUILD, ANN), found)
    assert "1 of 4 endings found" in page.description

    said = await world.click(ANN, "Play again")
    assert "A new invitation" in said[0]
    assert "The party (0 of 4)" in world.channel.newest.embed.description


@pytest.mark.asyncio
async def test_a_turn_ends_once_however_often_somebody_presses(store):
    world = World()
    adventure_id = await _begin(world, ANN)
    old = _id(world.thread.newest, "Follow the tracks")
    said = await asyncio.gather(*(world.press(ANN, old, world.thread) for _ in range(4)))
    assert sum(1 for s in said if s == []) == 1
    assert all("That turn is over" in s[0] for s in said if s)
    game = await service.get(adventure_id)
    assert game.state.turn == 2
    assert len(await db.turns(adventure_id)) == 1


@pytest.mark.asyncio
async def test_two_votes_at_the_same_moment_both_count(store):
    world = World()
    adventure_id = await _begin(world, ANN, BOB)
    vote = _id(world.thread.newest, "Follow the tracks")
    await asyncio.gather(
        world.press(ANN, vote, world.thread),
        world.press(BOB, vote, world.thread),
    )
    (turn,) = await db.turns(adventure_id)
    assert turn["choices"] == {"1": "track", "2": "track"}


@pytest.mark.asyncio
async def test_outsiders_and_wrong_moments_are_refused(store):
    world = World()
    await _invite(world)
    assert "Pick a hero first" in (await world.click(ANN, "Begin", world.channel))[0]
    await world.click(BOB, "Mage", world.channel)
    assert "Only <@1> can begin" in (await world.click(BOB, "Begin", world.channel))[0]
    join = _id(world.channel.newest, "Scout")
    await world.click(ANN, "Scout", world.channel)
    await world.click(ANN, "Begin", world.channel)
    assert "already started" in (await world.press(EVE, join))[0]
    said = await world.click(EVE, "Follow the tracks")
    assert "not in this adventure" in said[0]


@pytest.mark.asyncio
async def test_a_full_party_and_the_limit_per_member(store):
    world = World()
    await _invite(world)
    for user_id in range(10, 14):
        assert await world.click(user_id, "Mage", world.channel) == []
    assert "full" in (await world.click(20, "Mage", world.channel))[0]
    assert await world.click(10, "Scout", world.channel) == []  # changing is fine
    for _ in range(MAX_PER_MEMBER - 1):
        await _invite(world)
    with pytest.raises(AdventureError, match="already"):
        await _invite(world)


@pytest.mark.asyncio
async def test_two_invitations_compete_for_one_remaining_seat(store, monkeypatch):
    world = World()
    for _ in range(MAX_PER_MEMBER - 1):
        await _invite(world, EVE)
    first = await _invite(world, ANN)
    second = await _invite(world, BOB)

    # Memory serializes all transactions. Also check the shared lock so
    # passing here cannot depend on the order in which the queries finish.
    admission = AsyncMock(wraps=db.lock_guild)
    monkeypatch.setattr(db, "lock_guild", admission)
    results = await asyncio.gather(
        service.join(first, EVE, "mage"),
        service.join(second, EVE, "warrior"),
        return_exceptions=True,
    )
    assert admission.await_count == 2
    assert all(call.args == (GUILD,) for call in admission.await_args_list)
    (refused,) = [item for item in results if isinstance(item, AdventureError)]
    assert "already" in str(refused)
    (joined,) = [item for item in results if isinstance(item, service.Game)]
    assert len(await service.mine(GUILD, EVE)) == MAX_PER_MEMBER

    # A hero change consumes no additional seat, and leaving releases one.
    other = first if joined.id == second else second
    await service.join(joined.id, EVE, "scout")
    await service.leave(joined.id, EVE)
    await service.join(other, EVE, "mage")
    assert len(await service.mine(GUILD, EVE)) == MAX_PER_MEMBER


@pytest.mark.asyncio
async def test_time_goes_on_without_who_is_away_and_pauses_when_nobody_is_there(store):
    world = World()
    adventure_id = await _begin(world, ANN, BOB)
    await world.click(ANN, "Follow the tracks")
    await store.change(adventure_id, deadline=_now() - timedelta(seconds=1))
    await world.cog.look_around()
    game = await service.get(adventure_id)
    assert (game.status, game.state.turn) == (service.ACTIVE, 2)

    await store.change(adventure_id, deadline=_now() - timedelta(seconds=1))
    await world.cog.look_around()
    assert (await service.get(adventure_id)).status == service.PAUSED
    assert "Paused" in world.thread.newest.embed.description
    assert await world.click(BOB, "Go on") == []
    game = await service.get(adventure_id)
    assert (game.status, game.state.turn) == (service.ACTIVE, 2)
    assert game.deadline > _now()


@pytest.mark.asyncio
async def test_a_message_discord_refused_is_painted_later_and_nothing_rolls_twice(store):
    world = World()
    adventure_id = await _begin(world, ANN)
    page = world.thread.newest
    world.thread.fails = 1
    await world.click(ANN, "Study the seal")
    assert world.thread.newest is page
    stored = await service.get(adventure_id)
    assert (stored.state.turn, stored.shown < stored.revision) == (2, True)
    await store.change(adventure_id, updated_at=_now() - timedelta(minutes=1))
    await world.cog.look_around()
    assert world.thread.newest is not page
    after = await service.get(adventure_id)
    assert after.state == stored.state
    assert after.shown == after.revision


@pytest.mark.asyncio
async def test_a_deleted_message_comes_back_and_a_deleted_thread_ends_it(store):
    world = World()
    adventure_id = await _begin(world, ANN, BOB)
    vote = _id(world.thread.newest, "Follow the tracks")
    world.thread.messages.clear()
    await world.press(ANN, vote, world.thread)
    assert "✅ Follow the tracks" in world.thread.newest.embed.description
    del world.places[world.thread.id]
    await world.press(BOB, vote)
    game = await service.get(adventure_id)
    assert game.status == service.CANCELLED
    assert game.shown == game.revision


@pytest.mark.asyncio
async def test_leaving_goes_on_with_the_rest_and_the_last_one_ends_it(store):
    world = World()
    adventure_id = await _begin(world, ANN, BOB)
    await world.click(ANN, "Follow the tracks")
    await service.leave(adventure_id, BOB)  # everybody who is left has chosen
    game = await service.get(adventure_id)
    assert game.state.turn == 2
    await world.cog.painter.paint(adventure_id)
    assert "<@2>" not in world.thread.newest.embed.description
    game = await service.leave(adventure_id, ANN)
    assert (game.status, game.note) == (service.CANCELLED, "Everybody left.")


@pytest.mark.asyncio
async def test_only_the_host_and_staff_end_it_for_everybody(store):
    world = World()
    adventure_id = await _begin(world, ANN, BOB)
    with pytest.raises(AdventureError, match="Only the host"):
        await service.stop(adventure_id, BOB, is_staff=False)
    game = await service.stop(adventure_id, EVE, is_staff=True)
    await world.cog.painter.paint(adventure_id)
    assert game.status == service.CANCELLED
    assert world.thread.newest.view is None
    assert "stopped" in world.channel.newest.embed.description


@pytest.mark.asyncio
async def test_an_invitation_nobody_begins_is_taken_down(store):
    world = World()
    adventure_id = await _invite(world)
    await store.change(adventure_id, deadline=_now() - timedelta(seconds=1))
    await world.cog.look_around()
    assert "did not begin in time" in world.channel.newest.embed.description
    assert world.channel.newest.view is None


@pytest.mark.asyncio
async def test_a_story_that_changed_under_an_adventure_stops_it_kindly(store):
    world = World()
    adventure_id = await _begin(world, ANN)
    game = await service.get(adventure_id)
    state = game.state.to_json() | {"scene": "gone"}
    vote = _id(world.thread.newest, "Follow the tracks")
    await store.change(
        adventure_id, state=state, deadline=_now() - timedelta(seconds=1),
    )
    assert "has changed" in (await world.press(ANN, vote, world.thread))[0]
    await world.cog.look_around()
    assert (await service.get(adventure_id)).status == service.CANCELLED
    assert "has changed" in world.thread.newest.embed.description


@pytest.mark.asyncio
async def test_without_the_right_to_make_threads_it_plays_in_the_channel(store):
    world = World()
    rights = discord.Permissions.all()
    rights.update(create_public_threads=False)
    world.channel.mock.permissions_for = lambda _member: rights
    adventure_id = await _begin(world, ANN)
    assert list(world.places) == [CHANNEL]
    assert "The missing caravan" in world.channel.newest.embed.description
    assert (await service.get(adventure_id)).thread_id is None


@pytest.mark.asyncio
async def test_a_member_cannot_start_when_only_staff_may(store, monkeypatch):
    monkeypatch.setattr(menu, "members_can_start", AsyncMock(return_value=False))
    world = World()
    with pytest.raises(AdventureError, match="only staff"):
        await _invite(world)
    await menu.post_lobby(
        world.guild, world.channel.mock, _user(ANN, staff=True),
        story="aethermoor", level=2, pace="live",
    )


@pytest.mark.asyncio
async def test_more_shows_the_hero_and_an_outsider_gets_no_buttons(store):
    world = World()
    await _begin(world, ANN)
    assert await world.click(ANN, "More") == ["⚔️ You are the Warrior"]
    assert await world.click(EVE, "More") == ["🏰 This adventure"]


@pytest.mark.asyncio
async def test_an_invitation_discord_refused_to_change_is_tried_again(store):
    world = World()
    adventure_id = await _invite(world)
    await world.click(ANN, "Mage", world.channel)
    invitation = world.channel.newest
    world.channel.fails = 1
    await world.click(ANN, "Begin", world.channel)
    assert invitation.view is not None  # the old picture is still there
    await store.change(adventure_id, updated_at=_now() - timedelta(minutes=1))
    await world.cog.look_around()
    assert f"<@{ANN}> is playing in <#" in invitation.embed.description
    assert len(world.thread.messages) == 1
    game = await service.get(adventure_id)
    assert game.shown == game.revision


def _of(view, label: str) -> discord.ui.Button:
    buttons = [b for b in view.children if isinstance(b, discord.ui.Button)]
    return next(b for b in buttons if b.label == label)


@pytest.mark.asyncio
async def test_another_story_and_the_hardest_level_are_a_choice(monkeypatch):
    post = AsyncMock(return_value=SimpleNamespace(jump_url="https://discord.com/x"))
    monkeypatch.setattr(menu, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(menu, "safe_edit", AsyncMock())
    monkeypatch.setattr(menu, "post_lobby", post)
    setup = menu.SetupView(_user(ANN))
    select = next(c for c in setup.children if isinstance(c, discord.ui.Select))
    assert [o.value for o in select.options] == list(stories())
    select._values = ["mountain"]
    await select.callback(MagicMock())
    await _of(setup, "Legend").callback(MagicMock())
    text = setup.build_embed()
    assert "Sleeping Mountain" in text.title and "**Legend**" in text.description
    setup.to_components()
    await _of(setup, "Post the invitation").callback(MagicMock())
    chosen = post.await_args.kwargs
    assert (chosen["story"], chosen["level"]) == ("mountain", 4)


@pytest.mark.asyncio
async def test_a_party_does_something_together(store):
    world = World()
    adventure_id = await _begin(world, ANN, BOB)
    game = await service.get(adventure_id)
    await store.change(adventure_id, story="mountain")
    state = rules.begin(stories()["mountain"], 2, [(ANN, "warrior"), (BOB, "mage")])
    state.scene = "bridge"
    await store.change(adventure_id, state=state.to_json())
    first = f"pick:{adventure_id}:{state.turn}"
    await world.press(ANN, f"adventure:{first}:hold", world.thread)
    await world.press(BOB, f"adventure:{first}:planks", world.thread)
    after = (await service.get(adventure_id)).state
    assert after.scene == "gallery" and after.turn == state.turn + 1
    assert "Hold the last rope" in world.thread.newest.embed.description
    done = await service.deeds(adventure_id)
    assert set(done) <= {ANN, BOB} and game is not None


@pytest.mark.asyncio
async def test_two_quick_presses_post_one_invitation(monkeypatch):
    async def slow_defer(_interaction, **_options):
        await asyncio.sleep(0)
        return True

    post = AsyncMock(return_value=SimpleNamespace(jump_url="https://discord.com/x"))
    monkeypatch.setattr(menu, "safe_defer", slow_defer)
    monkeypatch.setattr(menu, "safe_edit", AsyncMock())
    monkeypatch.setattr(menu, "post_lobby", post)
    setup = menu.SetupView(_user(ANN))
    button = _of(setup, "Post the invitation")
    await asyncio.gather(button.callback(MagicMock()), button.callback(MagicMock()))
    assert post.await_count == 1


@pytest.mark.asyncio
async def test_a_turned_page_keeps_its_story_but_not_its_clock(store):
    world = World()
    await _begin(world, ANN)
    page = world.thread.newest
    assert "or when you choose" in page.embed.description
    await world.click(ANN, "Follow the tracks")
    assert world.thread.newest is not page
    assert page.view is None
    assert "This turn ends" not in page.embed.description
    assert "The missing caravan" in page.embed.description


def test_an_item_that_begins_with_the_reads_right_after_the():
    story = stories()["aethermoor"]
    line = render.event_text(
        [{"kind": "roll", "user": ANN, "skill": "heart", "item": "name",
          "die": 6, "bonus": 4, "target": 15, "won": False}],
        story,
    )
    assert "helped by the guardian's true name" in line


@pytest.mark.asyncio
async def test_who_learned_moves_picks_one_in_private(store, monkeypatch):
    monkeypatch.setattr(
        service.character_service, "moves_of", AsyncMock(return_value=("drain",))
    )
    world = World()
    adventure_id = await _begin(world, ANN)
    game = await service.get(adventure_id)
    state = game.state
    state.scene = next(k for k, s in game.story.scenes.items() if s.fight)
    rules._enter(game.story, state)
    await _store_state(adventure_id, state)

    interaction = MagicMock()
    interaction.user, interaction.guild_id = _user(ANN), GUILD
    interaction.response.is_done = MagicMock(side_effect=[False] + [True] * 50)
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    await world.cog._on_press(
        interaction, f"pick:{adventure_id}:{state.turn}:special", None, ""
    )
    sent = interaction.followup.send.await_args.kwargs
    assert sent["ephemeral"] and "Drain" in sent["content"]
    assert (await service.get(adventure_id)).state.choices == {}

    press = MagicMock()
    press.user = _user(ANN)
    press.response.is_done = MagicMock(side_effect=[False] + [True] * 50)
    press.response.defer = AsyncMock()
    press.edit_original_response = AsyncMock()
    press.followup.edit_message = AsyncMock()
    await sent["view"].children[1].callback(press)
    after = (await service.get(adventure_id)).state
    assert after.turn == state.turn + 1
    assert any(e.get("special") == "drain" for e in after.events)
    # A second press on the same private message comes too late.
    await sent["view"].children[1].callback(press)
    assert (await service.get(adventure_id)).state.turn == after.turn


async def _store_state(adventure_id: int, state) -> None:
    async with pool.transaction() as conn:
        game = await service.get(adventure_id)
        await db.save(
            adventure_id, status=game.status, state=state.to_json(), ending=None,
            note="", deadline=game.deadline, conn=conn,
        )


# ---------------------------------------------------------------- the pictures


@pytest.fixture
def art(monkeypatch):
    """Pictures are on; ``make`` waits until ``ready`` is set."""
    from core.runtime.ai.image_contracts import GeneratedImage
    from views.adventure import painter

    picture = GeneratedImage(b"pixels", "image/jpeg", "model")
    state = SimpleNamespace(
        ready=asyncio.Event(), kept=False, picture=picture, asked=[],
    )

    async def make(adventure_id, scene_key):
        state.asked.append(scene_key)
        await state.ready.wait()
        return state.picture

    async def stored(_game):
        return picture if state.kept else None

    monkeypatch.setattr(painter, "adventure_images_admitted", lambda _guild: True)
    monkeypatch.setattr(painter.illustrations, "make", make)
    monkeypatch.setattr(painter.illustrations, "stored", stored)
    return state


async def _drawn() -> None:
    waiting = [t for t in asyncio.all_tasks() if t.get_name() == "adventure:picture"]
    await asyncio.wait_for(asyncio.gather(*waiting), 2)


async def test_the_story_does_not_wait_and_the_picture_comes_later(store, art):
    world = World()
    await _begin(world, ANN)
    page = world.thread.newest
    assert page.view.children and page.attachments == []
    await asyncio.sleep(0)
    art.ready.set()
    await _drawn()
    assert [file.filename for file in page.attachments] == ["scene.jpg"]
    assert page.view.children and page.embed is not None
    assert len(art.asked) == 1


async def test_a_picture_never_lands_on_the_next_scene(store, art):
    world = World()
    await _begin(world, ANN)
    first = world.thread.newest
    for _ in range(30):
        if world.thread.newest is not first:
            break
        await world.press(ANN, world.thread.newest.view.children[0].custom_id, world.thread)
    assert world.thread.newest is not first
    await asyncio.sleep(0)
    art.ready.set()  # both pictures are ready now, the first one too late
    await _drawn()
    assert len(set(art.asked)) == 2
    assert first.attachments == [] and len(world.thread.newest.attachments) == 1


async def test_a_kept_picture_is_there_at_once_and_stays_through_choices(store, art):
    art.kept = True
    world = World()
    await _begin(world, ANN, BOB)
    page = world.thread.newest
    assert len(page.attachments) == 1 and art.asked == []
    await world.press(ANN, page.view.children[0].custom_id, world.thread)
    assert len(page.attachments) == 1


async def test_a_tamer_level_takes_the_picture_off_a_page_that_stays(store, art, chosen):
    art.kept = True
    chosen.picture = PictureLevel.BOLD
    world = World()
    adventure_id = await _begin(world, ANN)
    page = world.thread.newest
    world.cog.painter._pictured[adventure_id] = PictureLevel.BOLD
    chosen.picture = PictureLevel.GENTLE
    art.kept = False  # there is no gentle one yet
    await store.change(adventure_id, shown=0)
    await world.cog.painter.paint(adventure_id)
    assert world.thread.newest is page and page.attachments == []
    art.ready.set()
    await _drawn()
    assert len(page.attachments) == 1 and art.asked


async def test_a_failed_edit_does_not_count_as_a_tamer_picture(store, art, chosen, monkeypatch):
    art.kept = True
    chosen.picture = PictureLevel.BOLD
    world = World()
    adventure_id = await _begin(world, ANN)
    chosen.picture = PictureLevel.GENTLE
    painter = world.cog.painter
    place = painter._place
    monkeypatch.setattr(painter, "_place", AsyncMock(return_value=SimpleNamespace(
        guild=world.thread.mock.guild, permissions_for=world.thread.mock.permissions_for,
        get_partial_message=lambda _id: SimpleNamespace(edit=AsyncMock(
            side_effect=discord.HTTPException(SimpleNamespace(status=503, reason="x"), "down"),
        )),
    )))
    await store.change(adventure_id, shown=0)
    await painter.paint(adventure_id)
    assert painter._pictured[adventure_id] is PictureLevel.STANDARD  # a calm scene
    monkeypatch.setattr(painter, "_place", place)
    await painter.paint(adventure_id)
    assert painter._pictured[adventure_id] is PictureLevel.GENTLE


async def test_without_a_picture_the_story_goes_on(store, art):
    art.picture = None
    art.ready.set()
    world = World()
    await _begin(world, ANN)
    await _drawn()
    await _play_to_the_end(world, ANN)


async def test_a_refused_file_or_a_missing_right_only_costs_the_picture(store, art, monkeypatch):
    art.kept = True
    world = World()
    real = world.channel.partial

    def partial(message_id):
        found = real(message_id)
        make_thread = found.create_thread

        async def create_thread(**options):
            thread = await make_thread(**options)
            world.thread.refuses_files = True
            return thread

        found.create_thread = create_thread
        return found

    world.channel.mock.get_partial_message = partial
    await _begin(world, ANN)
    assert world.thread.newest.attachments == [] and world.thread.newest.view.children
    from views.adventure.painter import _may_show_pictures

    place = MagicMock()
    place.permissions_for = lambda _me: discord.Permissions(send_messages=True)
    assert not _may_show_pictures(place)


# ------------------------------------------------------------- the AI storyteller


@pytest.fixture
def ai(monkeypatch):
    """The storyteller is on; an answer waits until ``ready`` is set."""
    from core.runtime.ai.contracts import AIResponse, AITask
    from services.adventure import storyteller

    state = SimpleNamespace(ready=asyncio.Event(), heard=[], says="The reeds whisper.")

    async def execute(request):
        state.heard.append(request.payload)
        await state.ready.wait()
        reply = state.says
        if reply is None:
            # Exercise accepted narration even if earlier calls won the paint race.
            reply = next(
                line for line in ("The reeds whisper.", "The wind shifts.", "The water stills.")
                if line not in request.payload["earlier"]
            )
        return AIResponse(AITask.ADVENTURE_TELL, "openai", "m", text=reply)

    monkeypatch.setattr(storyteller, "storyteller_is_on", AsyncMock(return_value=True))
    monkeypatch.setattr(storyteller.ai_gateway, "execute", execute)
    monkeypatch.setattr(
        storyteller.ai_gateway, "story_text_allowed", AsyncMock(return_value=True),
    )
    return state


async def _told() -> None:
    waiting = [t for t in asyncio.all_tasks() if t.get_name() == "adventure:tell"]
    await asyncio.wait_for(asyncio.gather(*waiting), 5)


async def test_the_written_text_is_there_first_and_the_ai_replaces_it(store, ai):
    world = World()
    adventure_id = await _begin(world, ANN)
    await _told()
    assert ai.heard == []  # nothing happened yet
    await world.click(ANN, "Follow the tracks")
    page = world.thread.newest
    before = page.embed.description
    events = (await service.get(adventure_id)).state.events
    written = next(e["text"] for e in events if e["kind"] == "text")
    assert written in before and page.view.children
    ai.ready.set()
    await _told()
    after = page.embed.description
    assert after.startswith("📜 The reeds whisper.") and written not in after
    assert ("🎲" in before) == ("🎲" in after)  # the rolls stay the game's
    assert page.view.children

    # It stays through a repaint and a restart, and is not asked for again.
    world.restart()
    await store.change(adventure_id, shown=0)
    await world.cog.painter.paint(adventure_id)
    await _told()
    assert page.embed.description.startswith("📜 The reeds whisper.")
    assert len(ai.heard) == 1


async def test_the_mode_of_the_channel_counts_also_for_a_thread(store, chosen):
    chosen.stories = {CHANNEL: StoryMode.GENTLE, 77: StoryMode.OPEN}
    start = dict(guild_id=GUILD, host_id=ANN, story="mountain", level=2, pace="live")
    game = await service.open_lobby(channel_id=CHANNEL, **start)
    assert game.place_id == CHANNEL
    in_thread = await service.open_lobby(channel_id=555, mode_channel_id=77, **start)
    assert (in_thread.channel_id, in_thread.place_id) == (555, 77)
    assert await service._may_read(GUILD, in_thread.place_id, "open")
    assert not await service._may_read(GUILD, game.place_id, "open")


async def test_an_older_adventure_in_a_thread_learns_its_channel(store):
    from cogs.adventure_cog import AdventureCog

    start = dict(guild_id=GUILD, host_id=ANN, story="mountain", level=2, pace="live")
    old = [(await service.open_lobby(channel_id=c, **start)).id for c in (555, 556)]
    thread = MagicMock(spec=discord.Thread, id=555, parent_id=77)
    bot = MagicMock(get_channel=MagicMock(side_effect={555: thread}.get))
    bot.fetch_channel = AsyncMock(
        side_effect=discord.HTTPException(SimpleNamespace(status=503, reason="x"), "down"),
    )
    cog = AdventureCog(bot)
    await cog._find_places()
    assert [(await service.get(one)).mode_channel_id for one in old] == [77, None]
    bot.fetch_channel.side_effect = discord.NotFound(SimpleNamespace(status=404, reason="x"), "gone")
    await cog._find_places()
    assert (await service.get(old[1])).place_id == 556
    assert not {555, 556} & set(await service.places_to_find())


async def test_a_stricter_mode_hides_what_was_told_before(store, ai, chosen):
    chosen.story = StoryMode.OPEN
    ai.ready.set()
    world = World()
    adventure_id = await _begin(world, ANN)
    await world.click(ANN, "Follow the tracks")
    await _told()
    told = (await service.get(adventure_id)).told
    assert told and (await service.journal(adventure_id))[-1]["told"] == told
    chosen.story = StoryMode.GENTLE
    assert not (await service.get(adventure_id)).told
    assert not (await service.journal(adventure_id))[-1]["told"]
    service.modes.story_mode.side_effect = RuntimeError("down")
    assert not (await service.get(adventure_id)).told


async def test_words_that_come_too_late_stay_off_the_next_page(store, ai):
    world = World()
    adventure_id = await _begin(world, ANN)
    await world.click(ANN, "Follow the tracks")
    await asyncio.sleep(0.05)
    ai.says = "Too late."
    turn = (await service.get(adventure_id)).state.turn
    await world.press(ANN, world.thread.newest.view.children[0].custom_id, world.thread)
    assert (await service.get(adventure_id)).state.turn == turn + 1
    from services.adventure import storyteller

    storyteller.ai_gateway.execute = AsyncMock(side_effect=RuntimeError("down"))
    ai.ready.set()
    await _told()
    assert "Too late." not in world.thread.newest.embed.description


async def test_repeated_narration_keeps_the_written_result(store, ai):
    ai.ready.set()
    world = World()
    adventure_id = await _begin(world, ANN)
    await world.click(ANN, "Follow the tracks")
    await _told()
    assert (await service.get(adventure_id)).told == ai.says
    await world.press(ANN, world.thread.newest.view.children[0].custom_id, world.thread)
    await _told()
    assert len(ai.heard) == 2
    assert ai.says in ai.heard[-1]["earlier"]
    assert not (await service.get(adventure_id)).told
    assert ai.says not in world.thread.newest.embed.description


async def test_a_whole_story_is_told_and_plays_the_same(store, ai):
    ai.says = None
    ai.ready.set()
    world = World()
    adventure_id = await _begin(world, ANN, BOB)
    await _play_to_the_end(world, ANN, BOB)
    await _told()
    assert (await service.get(adventure_id)).status == service.FINISHED
    assert "The end:" in world.thread.newest.embed.description
    assert world.thread.newest.embed.description.startswith("📜")


async def test_the_limits_hold_and_the_story_goes_on(store, ai, chosen):
    chosen.limits = Limits(texts_per_adventure=2)
    world = World()
    adventure_id = await _begin(world, ANN)
    game = await service.get(adventure_id)
    assert [await service.take_ai_call(game) for _ in range(3)] == [True, True, False]
    ai.ready.set()
    await _play_to_the_end(world, ANN)
    await _told()
    assert ai.heard == []

    chosen.limits = Limits(texts_per_adventure=100, texts_a_day=3)
    got = await asyncio.gather(*(service.take_ai_call(game) for _ in range(5)))
    assert sum(got) == 1
    chosen.limits = Limits(texts_a_day=0)
    assert not await service.take_ai_call(game)


# ---------------------------------------------------------- typing what you do


@pytest.fixture
def ears(monkeypatch):
    """The text box is on; the AI hears the key in ``hears``."""
    from core.runtime.ai.contracts import AIResponse, AITask
    from services.adventure import listener

    state = SimpleNamespace(hears="none")

    async def execute(_request):
        return AIResponse(
            AITask.ADVENTURE_UNDERSTAND, "openai", "m", data={"choice": state.hears},
        )

    monkeypatch.setattr(listener, "storyteller_is_on", AsyncMock(return_value=True))
    monkeypatch.setattr(listener.ai_gateway, "execute", execute)
    return state


async def _type(world: World, user_id: int, message, text: str):
    """Press the box on a message, send a text, and get the private answer."""
    press = MagicMock(guild_id=GUILD)
    press.user = _user(user_id)
    press.response.send_modal = AsyncMock()
    custom = _id(message, "Say what you do")
    await world.cog._on_press(press, custom.removeprefix("adventure:"), None, "")
    box = press.response.send_modal.await_args.args[0]
    box.typed._value = text
    sent = MagicMock(guild_id=GUILD)
    sent.user = press.user
    sent.response.is_done = MagicMock(side_effect=[False] + [True] * 50)
    sent.response.defer = AsyncMock()
    sent.followup.send = AsyncMock()
    await box.on_submit(sent)
    return sent.followup.send.await_args.kwargs


async def _confirm(view, user_id: int, label: str):
    press = MagicMock(guild_id=GUILD)
    press.user = _user(user_id)
    press.response.is_done = MagicMock(side_effect=[False] + [True] * 50)
    press.response.defer = AsyncMock()
    press.edit_original_response = AsyncMock()
    press.followup.edit_message = AsyncMock()
    await next(b for b in view.children if b.label == label).callback(press)


async def test_typed_words_become_a_choice_after_a_yes(store, ears):
    world = World()
    adventure_id = await _begin(world, ANN)
    page = world.thread.newest
    ears.hears = _id(page, "Study the seal").rsplit(":", 1)[1]
    said = await _type(world, ANN, page, "I look closely at the seal")
    assert said["ephemeral"] and "**Study the seal**?" in said["content"]
    assert (await service.get(adventure_id)).state.turn == 1  # nothing yet
    await _confirm(said["view"], ANN, "No")
    assert (await service.get(adventure_id)).state.turn == 1

    old = SimpleNamespace(view=page.view)  # as somebody still has it on screen
    said = await _type(world, ANN, page, "I look closely at the seal")
    await _confirm(said["view"], ANN, "Yes, do it")
    game = await service.get(adventure_id)
    assert game.state.turn == 2 and game.shown == game.revision
    assert game.state.events[0]["label"] == "Study the seal"
    # The old page and a second yes come too late.
    assert "That turn is over" in (await _type(world, ANN, old, "again"))["content"]
    await _confirm(said["view"], ANN, "Yes, do it")
    assert (await service.get(adventure_id)).state.turn == 2


async def test_unclear_words_and_outsiders_change_nothing(store, ears):
    world = World()
    adventure_id = await _begin(world, ANN)
    page = world.thread.newest
    said = await _type(world, ANN, page, "I win")
    assert "Nothing happened" in said["content"] and said.get("view") is None
    assert "not in this adventure" in (await _type(world, EVE, page, "I help"))["content"]
    assert (await service.get(adventure_id)).revision == (await service.get(adventure_id)).shown


async def test_without_the_ai_there_is_no_box(store):
    world = World()
    await _begin(world, ANN)
    assert "Say what you do" not in [b.label for b in world.thread.newest.view.children]


# --------------------------------------------------------- stories by the AI


def _invented() -> dict:
    from services.adventure import shapes
    from tests.unit.services.test_adventure_inventor import filled

    return shapes.build(shapes.SHAPES[0], filled(shapes.SHAPES[0]))


@pytest_asyncio.fixture
async def shelf(store, monkeypatch):
    """``adventure_stories``: in memory, or the real table."""
    from services.adventure import library
    from utils.db import adventure_stories

    monkeypatch.setattr(library, "_read", {})
    if store.change is not _put_back:
        kept: dict[int, dict] = {}

        async def insert(guild_id, body):
            kept[len(kept) + 1] = {"id": len(kept) + 1, "guild_id": guild_id, "body": body}
            return len(kept)

        async def get(story_id, *, conn=None):
            return kept.get(story_id)

        async def of_guild(guild_id):
            return [row for row in kept.values() if row["guild_id"] == guild_id]

        async def delete(guild_id, story_id, key, *, conn):
            busy = [
                r for r in await db.open_for_member(guild_id, ANN) if r["story"] == key
            ]
            mine = kept.get(story_id, {}).get("guild_id") == guild_id
            return mine and not busy and kept.pop(story_id) is not None

        for name, fake in (
            ("insert", insert), ("get", get), ("of_guild", of_guild), ("delete", delete),
        ):
            monkeypatch.setattr(adventure_stories, name, fake)
        yield library
        return
    await adventure_stories.delete_for_guild(GUILD)
    yield library
    await adventure_stories.delete_for_guild(GUILD)


async def test_an_invented_story_plays_to_the_end_through_a_restart(shelf):
    story = await shelf.keep(GUILD, _invented())
    assert shelf.is_invented(story.key)
    world = World()
    await menu.post_lobby(
        world.guild, world.channel.mock, _user(ANN), story=story.key, level=2, pace="live",
    )
    adventure_id = (await service.mine(GUILD, ANN))[-1].id
    await world.click(ANN, "Mage", world.channel)
    await world.click(ANN, "Begin", world.channel)
    shelf._read.clear()  # a new process has read nothing yet
    world.restart()
    with pytest.raises(shelf.LibraryError, match="Somebody is playing"):
        await shelf.remove(GUILD, story.key)
    await _play_to_the_end(world, ANN)
    assert (await service.get(adventure_id)).status == service.FINISHED

    page = menu.mine_embed([], await service.endings_found(GUILD, ANN), [story])
    assert story.title in page.description
    await shelf.remove(GUILD, story.key)
    assert await shelf.of_server(GUILD, CHANNEL) == []
    assert (await service.get(adventure_id)).story is None  # and nothing breaks
    assert "I can't find" not in str(await world.click(ANN, "Play again"))


async def test_a_story_stays_in_its_own_server(shelf):
    story = await shelf.keep(GUILD + 1, _invented())
    with pytest.raises(AdventureError):
        await service.open_lobby(
            guild_id=GUILD, channel_id=CHANNEL, host_id=ANN, story=story.key, level=2, pace="live",
        )
    with pytest.raises(shelf.LibraryError):
        await shelf.remove(GUILD, story.key)
    await shelf.remove(GUILD + 1, story.key)


async def test_the_page_offers_to_invent_and_shows_the_new_story(shelf, monkeypatch):
    monkeypatch.setattr(menu.inventor, "is_on", AsyncMock(return_value=True))

    async def invent(guild_id, about, *, channel_id):
        assert (guild_id, about) == (GUILD, "bread")
        return await shelf.keep(guild_id, _invented())

    monkeypatch.setattr(menu.inventor, "invent", invent)
    press = _interaction(ANN)
    page = await menu.SetupView.of(press)
    assert "Invent a story" in [getattr(b, "label", None) for b in page.children]
    assert "Remove this story" not in [getattr(b, "label", None) for b in page.children]
    box = menu._AboutBox(page)
    box.about._value = "bread"
    await box.on_submit(press)
    shown = press.followup.edit_message.await_args.kwargs
    assert "Written by the AI" in shown["embed"].description

    staff = _interaction(ANN, staff=True)
    page = await menu.SetupView.of(staff, (await shelf.of_server(GUILD, CHANNEL))[0])
    button = next(b for b in page.children if getattr(b, "label", "") == "Remove this story")
    await button.callback(staff)
    assert len(await shelf.of_server(GUILD, CHANNEL)) == 1  # asks first
    await button.callback(_interaction(ANN, staff=True))
    assert await shelf.of_server(GUILD, CHANNEL) == []


async def test_a_refused_story_says_so_and_the_page_comes_back(shelf, monkeypatch):
    monkeypatch.setattr(menu.inventor, "is_on", AsyncMock(return_value=True))
    monkeypatch.setattr(
        menu.inventor, "invent", AsyncMock(side_effect=AdventureError("threw it away")),
    )
    press = _interaction(ANN)
    box = menu._AboutBox(await menu.SetupView.of(press))
    box.about._value = ""
    await box.on_submit(press)
    assert "threw it away" in press.followup.send.await_args.kwargs["content"]
    assert press.followup.edit_message.await_args.kwargs["view"].children


async def test_the_limits_of_a_day_and_of_a_server(shelf, store, chosen):
    if store.change is not _put_back:
        pytest.skip("counted by the database")
    for _ in range(3):
        await shelf.take_try(GUILD)
    with pytest.raises(shelf.LibraryError, match="tomorrow"):
        await shelf.take_try(GUILD)
    chosen.limits = Limits(stories_a_day=4)
    await shelf.take_try(GUILD)
    chosen.limits = Limits(stories_a_day=0)
    with pytest.raises(shelf.LibraryError, match="tomorrow"):
        await shelf.take_try(GUILD)
    chosen.limits = Limits(stories_kept=1)
    await shelf.keep(GUILD, _invented())
    with pytest.raises(shelf.LibraryError, match="Staff can remove"):
        await shelf.take_try(GUILD)


def _interaction(user_id: int, *, staff: bool = False):
    press = MagicMock(guild_id=GUILD)
    press.user = _user(user_id, staff=staff)
    press.response.is_done = MagicMock(side_effect=[False] + [True] * 50)
    press.response.edit_message = AsyncMock()
    press.response.defer = AsyncMock()
    press.edit_original_response = AsyncMock()
    press.followup.send = AsyncMock()
    press.followup.edit_message = AsyncMock()
    return press


@pytest.mark.asyncio
async def test_last_vote_and_overdue_clock_share_one_journal_entry(store):
    world = World()
    game_id = await _begin(world, ANN, BOB)
    old = _id(world.thread.newest, "Follow the tracks")
    await world.press(ANN, old, world.thread)
    await store.change(game_id, deadline=_now() - timedelta(seconds=1))
    world.restart()
    await asyncio.gather(world.cog.look_around(), world.press(BOB, old, world.thread))
    after = await service.get(game_id)
    assert after.state.turn == 2
    (turn,) = await db.turns(game_id)
    assert turn["choices"] in ({"1": "track"}, {"1": "track", "2": "track"})

    # Replay the expired button and repaint from the stored turn after a restart.
    world.restart()
    await world.press(BOB, old, world.thread)
    await world.cog.painter.paint(game_id)
    await world.cog.look_around()
    assert (await service.get(game_id)).state == after.state
    assert await db.turns(game_id) == [turn]


@pytest.mark.asyncio
async def test_mountain_party_can_revise_before_last_vote_and_resume(store):
    world = World()
    await menu.post_lobby(
        world.guild, world.channel.mock, _user(ANN),
        story="mountain", level=2, pace="live",
    )
    adventure_id = (await service.mine(GUILD, ANN))[-1].id
    await world.click(ANN, "Warrior", world.channel)
    await world.click(BOB, "Mage", world.channel)
    await world.click(ANN, "Begin", world.channel)
    opening = world.thread.newest
    assert "Waiting for <@1> and <@2>" in opening.embed.description
    await world.click(ANN, "Climb the bell tower")
    assert "change your choice" in opening.embed.description
    world.restart()
    await world.click(ANN, "Help the smith load her cart")
    assert "Waiting for <@2>" in opening.embed.description
    await world.click(BOB, "Climb the bell tower")
    (turn,) = await db.turns(adventure_id)
    assert turn["choices"] == {"1": "forge", "2": "tower"}
    assert "Waiting for" not in opening.embed.description
    assert "change your choice" not in opening.embed.description
    assert "A tie" in world.thread.newest.embed.description


@pytest.mark.asyncio
async def test_an_open_invitation_cannot_begin_under_a_stricter_mode(shelf, chosen):
    chosen.story = StoryMode.OPEN
    story = await shelf.keep(GUILD, {**_invented(), "mode": "open"})
    game = await service.open_lobby(
        guild_id=GUILD, channel_id=CHANNEL, host_id=ANN, story=story.key, level=2, pace="live",
    )
    await service.join(game.id, ANN, "mage")
    chosen.story = StoryMode.STANDARD
    with pytest.raises(service.AdventureError, match="story mode"):
        await service.begin(game.id, ANN)
    chosen.story = StoryMode.OPEN
    assert (await service.begin(game.id, ANN)).status == service.ACTIVE


@pytest.mark.asyncio
async def test_cold_start_uses_one_connection_for_story_and_party(shelf, monkeypatch):
    """Waiters for the lobby row can already hold every other pool connection."""
    from utils.db import adventure_stories

    story = await shelf.keep(GUILD, _invented())
    game = await service.open_lobby(
        guild_id=GUILD, channel_id=CHANNEL, host_id=ANN, story=story.key, level=2, pace="live",
    )
    for user, hero in ((BOB, "warrior"), (ANN, "mage")):
        await service.join(game.id, user, hero)
    shelf._read.clear()
    transaction = pool.transaction
    used = []

    @asynccontextmanager
    async def tracked():
        async with transaction() as conn:
            used.append(conn if conn is not None else object())
            yield used[-1]

    monkeypatch.setattr(pool, "transaction", tracked)
    reads = []
    for module, name in (
        (adventure_stories, "get"),
        (character_service, "sheet"),
        (character_service, "perks_of"),
        (character_service, "moves_of"),
    ):
        read = AsyncMock(wraps=getattr(module, name))
        monkeypatch.setattr(module, name, read)
        reads.append(read)

    started = await service.begin(game.id, ANN)
    assert started.status == service.ACTIVE
    assert len(used) == 1
    assert [read.await_count for read in reads] == [1, 2, 2, 2]
    for read in reads:
        for call in read.await_args_list:
            assert call.kwargs.get("conn") is used[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [3, 4])
async def test_mountain_reconnect_waits_for_available_guild(store, size):
    world = World()
    await menu.post_lobby(
        world.guild, world.channel.mock, _user(ANN),
        story="mountain", level=2, pace="live",
    )
    game_id = (await service.mine(GUILD, ANN))[-1].id
    party = [(ANN, "Mage"), (BOB, "Warrior"), (EVE, "Scout"), (4, "Healer")][:size]
    for player, hero in party:
        assert await world.click(player, hero, world.channel) == []
    await world.click(ANN, "Begin", world.channel)
    button = _id(world.thread.newest, "Climb the bell tower")
    for player, _ in party[:-1]:
        await world.press(player, button, world.thread)
    await store.change(game_id, deadline=_now() - timedelta(seconds=1))
    world.restart()
    world.guild.unavailable = True
    await world.cog.look_around()
    assert (await service.get(game_id)).state.turn == 1
    assert not await db.turns(game_id)
    world.guild.unavailable = False
    await asyncio.gather(world.cog.look_around(), world.press(party[-1][0], button, world.thread))
    world.restart()
    await world.cog.look_around()
    (turn,) = await db.turns(game_id)
    assert len(turn["choices"]) in (size - 1, size)
    assert (await service.get(game_id)).state.turn == 2


@pytest.mark.asyncio
async def test_unavailable_guild_keeps_pending_repaint_until_reconnect(store):
    world = World()
    game_id = await _begin(world, ANN, BOB)
    await service.choose(game_id, 1, ANN, "track")
    world.guild.unavailable = True
    await world.cog.painter.paint(game_id)
    game = await service.get(game_id)
    assert game.shown < game.revision
    world.restart()
    world.guild.unavailable = False
    await store.change(game_id, updated_at=_now() - timedelta(minutes=1))
    await world.cog.look_around()
    game = await service.get(game_id)
    assert game.shown == game.revision
    assert "Waiting for <@2>" in world.thread.newest.embed.description


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [discord.NotFound, discord.Forbidden])
async def test_outage_during_thread_fetch_preserves_pending_turn(store, error):
    world = World()
    game_id = await _begin(world, ANN, BOB)
    await service.choose(game_id, 1, ANN, "track")
    world.guild.unavailable = False
    thread = world.places.pop(world.thread.id)  # archived and missing from cache

    async def lose_guild(channel_id):
        assert channel_id == thread.id
        world.guild.unavailable = True
        raise error(MagicMock(status=404 if error is discord.NotFound else 403), "away")

    world.bot.fetch_channel.side_effect = lose_guild
    await world.cog.painter.paint(game_id)
    game = await service.get(game_id)
    assert game.is_open and game.shown < game.revision
    world.restart()
    world.guild.unavailable = False
    world.bot.fetch_channel = AsyncMock(return_value=thread.mock)
    await store.change(game_id, updated_at=_now() - timedelta(minutes=1))
    await world.cog.look_around()
    game = await service.get(game_id)
    assert game.is_open and game.shown == game.revision
    assert "Waiting for <@2>" in thread.newest.embed.description


@pytest.mark.asyncio
async def test_returning_party_sees_own_next_action_after_restart(store):
    world = World()
    game_id = await _begin(world, ANN, BOB)
    await world.click(ANN, "Follow the tracks")
    world.restart()

    async def page(user):
        return menu.mine_embed(await service.mine(GUILD, user), {}, viewer=user).description

    assert "Choice saved" in await page(ANN)
    assert "Your move" in await page(BOB)
    assert "Choice saved" not in await page(BOB)
    for _ in range(2):
        await store.change(game_id, deadline=_now() - timedelta(seconds=1))
        await world.cog.look_around()
    world.restart()
    assert "Go on" in await page(BOB)
    assert "Your move" not in await page(ANN)


async def _start_fight(world, *players):
    adventure_id = await _begin(world, *players)
    game = await service.get(adventure_id)
    state = game.state
    state.scene = next(k for k, s in game.story.scenes.items() if s.fight)
    rules._enter(game.story, state)
    await _store_state(adventure_id, state)
    return adventure_id, state


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", ["cancel", "rollback", "delivery"])
async def test_interrupted_combat_rewards_and_replayed_final_vote(store, monkeypatch, fault):
    from utils.db.games import game_xp, player_characters

    world = World()
    members = (ANN, BOB, EVE)
    adventure_id, state = await _start_fight(world, *members)
    for uid in (BOB, ANN):
        await service.choose(adventure_id, state.turn, uid, rules.ATTACK)

    async def totals():
        if store.change is not _put_back:  # memory fixture has no reward tables
            return []
        return [
            (
                await game_xp.get_total_xp(uid, GUILD),
                await player_characters.get_stat_points(uid, GUILD),
            )
            for uid in members
        ]

    before = await totals()
    old = service.game_xp_service.award

    async def inject(guild_id, user_id, **kwargs):
        value = await old(guild_id, user_id, **kwargs)
        if user_id == BOB:
            if fault == "cancel":
                raise asyncio.CancelledError
            if fault == "rollback":
                raise RuntimeError("interrupted training")
        # Give the in-memory simulation an event to emit after commit too.
        return value if value is not None else object()

    async def deliver(award):
        if fault == "delivery":
            raise RuntimeError("delivery failed")

    async def final():
        return await service.choose(adventure_id, state.turn, EVE, rules.ATTACK)

    with monkeypatch.context() as patch:
        patch.setattr(service.game_xp_service, "award", inject)
        patch.setattr(service.game_xp_service, "emit_award_events", deliver)
        with pytest.raises(asyncio.CancelledError if fault == "cancel" else RuntimeError):
            await final()
    world.restart()
    if fault != "delivery":
        assert await totals() == before
        assert await service.journal(adventure_id) == []
        assert (await service.get(adventure_id)).state.turn == state.turn
    first, second, clock = await asyncio.gather(
        final(), final(), service.time_is_up(adventure_id), return_exceptions=True
    )
    assert clock is None
    assert sum(isinstance(result, AdventureError) for result in (first, second)) == (
        2 if fault == "delivery" else 1
    )
    after = await totals()
    if store.change is _put_back:
        assert [a[0] - b[0] for a, b in zip(after, before)] == [2, 2, 2]
        assert all(a[1] != b[1] for a, b in zip(after, before))
    assert len(await service.journal(adventure_id)) == 1
    assert (await service.get(adventure_id)).state.turn == state.turn + 1


@pytest.mark.asyncio
@pytest.mark.parametrize("paused", [True, False])
async def test_last_standing_departure_records_defeat_once_and_renews_turn(store, monkeypatch, paused):
    world = World()
    adventure_id, state = await _start_fight(world, ANN, BOB)
    state.hero(BOB).health = 0
    await _store_state(adventure_id, state)
    await store.change(adventure_id, deadline=_now() - timedelta(seconds=1))
    if paused:
        await service.time_is_up(adventure_id)
        pause_deadline = (await service.get(adventure_id)).deadline
    with monkeypatch.context() as patch:
        patch.setattr(db, "add_turn", AsyncMock(side_effect=RuntimeError("journal failed")))
        with pytest.raises(RuntimeError, match="journal failed"):
            await service.leave(adventure_id, ANN)
        unchanged = await service.get(adventure_id)
        assert unchanged.player(ANN) and unchanged.state.turn == state.turn
    with monkeypatch.context() as patch:
        award = AsyncMock()
        patch.setattr(service.game_xp_service, "award", award)
        await service.leave(adventure_id, ANN)
        award.assert_not_awaited()

    world.restart()
    game = await service.get(adventure_id)
    assert game.state.turn == state.turn + 1
    assert game.state.hero(BOB).is_standing
    (turn,) = await service.journal(adventure_id)
    assert (turn["turn"], turn["scene"], turn["choices"]) == (state.turn, state.scene, {})
    assert turn["events"][0]["kind"] == "defeated"
    await service.time_is_up(adventure_id)
    after = await service.get(adventure_id)
    if paused:
        assert after.status == service.PAUSED and after.deadline == pause_deadline
        await service.resume(adventure_id, BOB)
    else:
        assert after.status == service.ACTIVE and after.deadline > _now()
    with pytest.raises(AdventureError):
        await service.leave(adventure_id, ANN)
    assert await service.journal(adventure_id) == [turn]
