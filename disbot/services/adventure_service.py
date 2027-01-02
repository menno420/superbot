"""Adventures — the write boundary for ``adventures``, ``adventure_players``
and ``adventure_turns``.

Every change locks the row, checks it against what is stored now, applies the
pure rules (:mod:`services.adventure.rules`) and saves, all in one transaction.
So two presses at once, a press on an old message and a turn that ends while
somebody presses cannot count twice. Discord is never called in here: the cog
paints what is stored, and paints again when that failed.
"""

from __future__ import annotations

import logging
import random
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from core.runtime import usage
from services import character_service, game_xp_service
from services.adventure import library, limits, modes, rules
from services.adventure.config import (
    LOBBY_TIME,
    MAX_PER_MEMBER,
    MAX_PER_SERVER,
    PACES,
    PAUSE_TIME,
    Pace,
    pace_of,
)
from services.adventure.heroes import (
    FIREBALL,
    GUARD,
    HEROES,
    MEND,
    SKILL_STATS,
    TRIP,
)
from services.adventure.levels import LEVELS, Level, level_of
from services.adventure.rules import RuleError
from services.adventure.state import Adventure, Trained
from services.adventure.story import Scene, Story
from services.ai_gateway import StoryMode
from services.fights.moves import SPECIALS
from utils.characters import AGILITY, HEART, MAGIC, STRENGTH, lowest_roll, spell_bonus
from utils.db import adventure as db
from utils.db import pool
from utils.skill_trees import TREE_OF

if TYPE_CHECKING:
    import asyncpg

logger = logging.getLogger("bot.services.adventure")

LOBBY = "lobby"
ACTIVE = "active"
PAUSED = "paused"
FINISHED = "finished"
CANCELLED = "cancelled"
OPEN = (LOBBY, ACTIVE, PAUSED)

# How long a message may be behind before the clock paints it again.
_STALE = timedelta(seconds=30)

_dice = random.SystemRandom()


class AdventureError(ValueError):
    """A request that cannot be carried out; the message is user-facing."""


class _NoCallsLeftError(Exception):
    """This server used its AI calls of today."""


@dataclass(frozen=True)
class Player:
    user_id: int
    hero: str
    is_gone: bool = False


@dataclass
class Game:
    """One stored adventure."""

    id: int
    guild_id: int
    channel_id: int
    host_id: int
    story_key: str
    level_key: int
    pace_key: str
    status: str
    revision: int
    shown: int
    mode_channel_id: int | None = None  # for one that was started in a thread
    thread_id: int | None = None
    lobby_id: int | None = None
    message_id: int | None = None
    shown_scene: str | None = None
    ending: str | None = None
    note: str = ""
    told: str = ""  # the last turn in the words of the AI, when there are any
    deadline: datetime | None = None
    state: Adventure | None = None
    players: list[Player] = field(default_factory=list)
    # Only while a change is made: who chose, and what they earned with it.
    chose: set[int] = field(default_factory=set)
    awards: list[game_xp_service.GameXpAward] = field(default_factory=list)

    @property
    def story(self) -> Story | None:
        return library.known(self.story_key)  # whoever made this Game loaded it

    @property
    def place_id(self) -> int:
        """The channel whose story mode and picture level count here."""
        return self.mode_channel_id or self.channel_id

    @property
    def scene(self) -> Scene | None:
        if self.story is None or self.state is None:
            return None
        return self.story.scenes.get(self.state.scene)

    @property
    def can_go_on(self) -> bool:
        """``False`` when an update changed the story under this adventure."""
        return (
            self.story is not None
            and self.state is not None
            and rules.fits(self.story, self.state)
        )

    @property
    def level(self) -> Level:
        return level_of(self.level_key)

    @property
    def pace(self) -> Pace:
        return pace_of(self.pace_key)

    @property
    def is_open(self) -> bool:
        return self.status in OPEN

    @property
    def party(self) -> list[Player]:
        return [p for p in self.players if not p.is_gone]

    def player(self, user_id: int) -> Player | None:
        return next((p for p in self.party if p.user_id == user_id), None)


def _now() -> datetime:
    return datetime.now(timezone.utc)


_UNREADABLE = (
    "I can't read how this adventure was saved, so it can't go on now. Nothing of "
    "it was changed."
)


def _saved(row: dict[str, Any]) -> Adventure | None:
    """The stored state; a save this version cannot read is never written over."""
    if not row["state"]:
        return None
    try:
        return Adventure.from_json(row["state"])
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise AdventureError(_UNREADABLE) from exc


async def _game(
    row: dict[str, Any],
    players: list[dict[str, Any]],
    *,
    conn: asyncpg.Connection | None = None,
    state: bool = True,
) -> Game:
    """``state=False`` is for a list that only links to the adventure."""
    await library.load(row["story"], conn=conn)
    return Game(
        id=int(row["id"]),
        guild_id=int(row["guild_id"]),
        channel_id=int(row["channel_id"]),
        host_id=int(row["host_id"]),
        story_key=row["story"],
        level_key=int(row["level"]),
        pace_key=row["pace"],
        status=row["status"],
        revision=int(row["revision"]),
        shown=int(row["shown"]),
        mode_channel_id=row["mode_channel_id"],
        thread_id=row["thread_id"],
        lobby_id=row["lobby_id"],
        message_id=row["message_id"],
        shown_scene=row["shown_scene"],
        ending=row["ending"],
        note=row["note"],
        deadline=row["deadline"],
        state=_saved(row) if state else None,
        players=[Player(int(p["user_id"]), p["hero"], p["is_gone"]) for p in players],
    )


async def get(adventure_id: int) -> Game | None:
    row = await db.get(adventure_id)
    if row is None:
        return None
    game = await _game(row, await db.players(adventure_id))
    if game.state is not None and game.state.turn > 1:
        text, mode = await db.told(adventure_id, game.state.turn - 1)
        if text and await _may_read(game.guild_id, game.place_id, mode):
            game.told = text
    return game


async def _may_read(guild_id: int, place_id: int, told_in: str | None) -> bool:
    """Whether words from this mode suit the mode of this channel now.

    No when that can't be read: the written text is always there instead.
    """
    try:
        now = await modes.story_mode(guild_id, place_id)
        return StoryMode(told_in or StoryMode.STANDARD).rank <= now.rank
    except Exception as exc:  # noqa: BLE001
        logger.warning("adventure: story mode not read: %s", type(exc).__name__)
        return False


# ----------------------------------------------------------------- one change


@asynccontextmanager
async def _change(adventure_id: int) -> AsyncIterator[tuple[Game, asyncpg.Connection]]:
    """Lock an adventure; whatever the block changed on it is saved after it.

    An error inside the block saves nothing.
    """
    async with pool.transaction() as conn:
        row = await db.get(adventure_id, lock=True, conn=conn)
        if row is None:
            raise AdventureError("I can't find this adventure any more.")
        game = await _game(row, await db.players(adventure_id, conn=conn), conn=conn)
        previous = game.status
        try:
            yield game, conn
        except RuleError as exc:
            raise AdventureError(str(exc)) from exc
        game.revision = await db.save(
            adventure_id,
            status=game.status,
            state=game.state.to_json() if game.state else None,
            ending=game.ending,
            note=game.note,
            deadline=game.deadline if game.is_open else None,
            conn=conn,
        )
    if game.status == FINISHED and previous != FINISHED:
        usage.committed(game.guild_id, "game.adventure.finish", receipt=adventure_id)
    for award in game.awards:  # after the commit, never inside it
        await game_xp_service.emit_award_events(award)


def _playing(game: Game) -> tuple[Story, Adventure]:
    """The story and state of a game that is going on."""
    if game.story is None or game.state is None or not game.can_go_on:
        raise AdventureError("This story has changed, so it can't go on.")
    return game.story, game.state


async def _resolve(game: Game, conn: asyncpg.Connection) -> None:
    """End the turn, write it in the journal, and set the next deadline."""
    story, state = _playing(game)
    turn, scene, choices = state.turn, state.scene, dict(state.choices)
    game.chose = set(choices)
    rules.resolve(story, state, _dice)
    await db.add_turn(
        game.id,
        turn,
        scene,
        {str(uid): choice for uid, choice in choices.items()},
        state.events,
        conn=conn,
    )
    await _train(game, state.events, conn)
    game.deadline = _now() + game.pace.turn
    _finish_if_over(game)


# What a move in a fight trains; a roll trains the stat it was for.
_MOVE_TRAINS = {rules.ATTACK: STRENGTH, rules.DEFEND: HEART, rules.TRICK: AGILITY}
_SPECIAL_TRAINS = {GUARD: STRENGTH, TRIP: AGILITY, FIREBALL: MAGIC, MEND: HEART}


async def _train(
    game: Game,
    events: list[dict[str, Any]],
    conn: asyncpg.Connection,
) -> None:
    """Everybody learns from what they did this turn."""
    # In the order of the members, so two adventures can't lock each other out.
    for event in sorted(events, key=lambda e: e.get("user", 0)):
        if event["kind"] == "roll":
            action, stat = "adventure_roll", SKILL_STATS[event["skill"]]
        elif event["kind"] == "move" and event["user"] in game.chose:
            special = event.get("special")
            action = "adventure_move"
            if not special:
                stat = _MOVE_TRAINS[event["move"]]
            elif special in TREE_OF:
                stat = TREE_OF[special].key
            else:
                stat = _SPECIAL_TRAINS[special]
        else:
            continue
        award = await game_xp_service.award(
            game.guild_id,
            event["user"],
            game=game_xp_service.GAME_ADVENTURE,
            action=action,
            trains={stat: 1.0},
            conn=conn,
        )
        if award is not None:
            game.awards.append(award)


def _finish_if_over(game: Game) -> None:
    if game.state is not None and game.state.ending is not None:
        game.status, game.ending = FINISHED, game.state.ending


# ------------------------------------------------------------------ the lobby


async def _check_member_limit(
    guild_id: int,
    user_id: int,
    conn: asyncpg.Connection,
    *,
    besides: int = 0,
) -> None:
    mine = await db.open_for_member(guild_id, user_id, conn=conn)
    if len([row for row in mine if row["id"] != besides]) >= MAX_PER_MEMBER:
        raise AdventureError(
            f"You are in {MAX_PER_MEMBER} adventures already. Finish or leave one "
            "first: see **My adventures** in `!adventure`.",
        )


async def open_lobby(
    *,
    guild_id: int,
    channel_id: int,
    host_id: int,
    story: str,
    level: int,
    pace: str,
    mode_channel_id: int | None = None,
) -> Game:
    """Start gathering a party."""
    if (
        level not in LEVELS
        or pace not in PACES
        or not await library.is_here(guild_id, mode_channel_id or channel_id, story)
    ):
        raise AdventureError("That choice does not exist any more.")
    async with pool.transaction() as conn:
        await db.lock_guild(guild_id, conn=conn)
        if await db.count_open(guild_id, conn=conn) >= MAX_PER_SERVER:
            raise AdventureError(
                f"{MAX_PER_SERVER} adventures are going on in this server already. "
                "Wait until one is done.",
            )
        await _check_member_limit(guild_id, host_id, conn)
        adventure_id = await db.insert(
            guild_id=guild_id,
            channel_id=channel_id,
            mode_channel_id=mode_channel_id,
            host_id=host_id,
            story=story,
            level=level,
            pace=pace,
            deadline=_now() + LOBBY_TIME,
            conn=conn,
        )
    game = await get(adventure_id)
    assert game is not None  # noqa: S101 — inserted just now
    return game


def _in_lobby(game: Game) -> None:
    if game.status != LOBBY:
        raise AdventureError("This adventure has already started.")


async def join(adventure_id: int, user_id: int, hero: str) -> Game:
    """Join as a hero, or change heroes."""
    if hero not in HEROES:
        raise AdventureError("That hero does not exist.")
    async with _change(adventure_id) as (game, conn):
        _in_lobby(game)
        if game.player(user_id) is None:
            if len(game.party) >= rules.MAX_PARTY:
                raise AdventureError("This party is full.")
            # Different lobbies lock different rows. Serialize admission with
            # other joins and new invitations until this seat is committed.
            await db.lock_guild(game.guild_id, conn=conn)
            await _check_member_limit(
                game.guild_id,
                user_id,
                conn,
                besides=adventure_id,
            )
        await db.put_player(adventure_id, user_id, hero, conn=conn)
    return await _fresh(adventure_id)


async def begin(adventure_id: int, user_id: int) -> Game:
    """The host starts the story with whoever joined."""
    # Read before the lock: this needs a connection of its own.
    row = await db.get(adventure_id)
    allowed = None
    if row is not None and library.is_invented(row["story"]):
        allowed = await modes.story_mode(
            row["guild_id"], row["mode_channel_id"] or row["channel_id"]
        )
    async with _change(adventure_id) as (game, conn):
        _in_lobby(game)
        if user_id != game.host_id:
            raise AdventureError(
                f"Only <@{game.host_id}> can begin. Pick a hero while you wait.",
            )
        if not game.party:
            raise AdventureError("Pick a hero first.")
        if game.story is None:
            raise AdventureError("This story does not exist any more.")
        if allowed is not None and game.story.mode.rank > allowed.rank:
            raise AdventureError(
                "This story no longer fits the story mode here. Choose another one.",
            )
        # Waiters on this lobby can hold the remaining pool connections.
        # Read each hero's training on the connection that owns the lock.
        trained = {
            p.user_id: await _trained(game.guild_id, p.user_id, conn)
            for p in game.party
        }
        game.state = rules.begin(
            game.story,
            game.level_key,
            [(p.user_id, p.hero) for p in game.party],
            trained,
        )
        game.status = ACTIVE
        game.deadline = _now() + game.pace.turn
    return await _fresh(adventure_id)


async def _trained(guild_id: int, user_id: int, conn: asyncpg.Connection) -> Trained:
    has = (await character_service.sheet(guild_id, user_id, conn=conn)).levels
    return Trained(
        {skill: lowest_roll(has[stat]) for skill, stat in SKILL_STATS.items()},
        spell_bonus(has[MAGIC]),
        await character_service.perks_of(guild_id, user_id, conn=conn),
        await character_service.moves_of(guild_id, user_id, conn=conn),
    )


async def _fresh(adventure_id: int) -> Game:
    game = await get(adventure_id)
    if game is None:
        raise AdventureError("I can't find this adventure any more.")
    return game


# ---------------------------------------------------------------- the playing


async def choose(adventure_id: int, turn: int, user_id: int, choice: str) -> Game:
    """One member's choice; the last one in ends the turn."""
    async with _change(adventure_id) as (game, conn):
        if game.status == PAUSED:
            raise AdventureError("This adventure is paused. Press **Go on** first.")
        if game.status != ACTIVE:
            raise AdventureError("This adventure is over.")
        story, state = _playing(game)
        if game.player(user_id) is None:
            raise AdventureError(
                "You are not in this adventure. Start your own with `!adventure`.",
            )
        if turn != state.turn:
            raise AdventureError("That turn is over. Look at the newest message.")
        rules.choose(story, state, user_id, choice)
        if not state.waiting_for:
            await _resolve(game, conn)
    return await _fresh(adventure_id)


async def resume(adventure_id: int, user_id: int) -> Game:
    """Go on after a pause."""
    async with _change(adventure_id) as (game, _conn):
        if game.player(user_id) is None:
            raise AdventureError("You are not in this adventure.")
        if game.status != PAUSED:
            raise AdventureError("This adventure is not paused.")
        game.status = ACTIVE
        game.deadline = _now() + game.pace.turn
    return await _fresh(adventure_id)


async def leave(adventure_id: int, user_id: int) -> Game:
    """Stop playing; the others go on. The last one out ends it."""
    async with _change(adventure_id) as (game, conn):
        if not game.is_open:
            raise AdventureError("This adventure is over.")
        if game.player(user_id) is None:
            raise AdventureError("You are not in this adventure.")
        await _leave(game, user_id, conn)
    return await _fresh(adventure_id)


async def _leave(game: Game, user_id: int, conn: asyncpg.Connection) -> None:
    """Take a player out of an open adventure whose row is locked."""
    if game.status == LOBBY:
        await db.remove_player(game.id, user_id, conn=conn)
        return
    story, state = _playing(game)
    turn, scene = state.turn, state.scene
    rules.leave(story, state, user_id)
    await db.mark_gone(game.id, user_id, conn=conn)
    if not state.party:
        game.status, game.note = CANCELLED, "Everybody left."
    elif state.turn != turn:
        # The last standing hero left. The rules ended the fight
        # without a move, so record the defeat without training.
        await db.add_turn(game.id, turn, scene, {}, state.events, conn=conn)
        if game.status == ACTIVE:
            game.deadline = _now() + game.pace.turn
        _finish_if_over(game)
    elif state.choices and not state.waiting_for:
        await _resolve(game, conn)
    else:
        _finish_if_over(game)


async def member_left_server(guild_id: int, user_id: int) -> list[int]:
    """Nobody waits for somebody who is not in the server any more.

    They leave every lobby, and every adventure in which others still play. A
    solo adventure is kept: it waits, paused, for when they come back. Returns
    the adventures that changed.
    """
    changed = []
    for row in await db.open_for_member(guild_id, user_id):
        adventure_id = int(row["id"])
        try:
            async with _change(adventure_id) as (game, conn):
                if (
                    not game.is_open
                    or game.player(user_id) is None
                    or (game.status != LOBBY and len(game.party) < 2)
                ):
                    raise AdventureError("Nothing to leave.")  # saves nothing
                await _leave(game, user_id, conn)
        except AdventureError:
            continue
        changed.append(adventure_id)
    return changed


async def stop(adventure_id: int, user_id: int, *, is_staff: bool) -> Game:
    """End it for everybody: the host, or staff."""
    async with _change(adventure_id) as (game, _conn):
        if not (is_staff or user_id == game.host_id):
            raise AdventureError("Only the host and staff can end this for everybody.")
        if not game.is_open:
            raise AdventureError("This adventure is over.")
        game.status, game.note = CANCELLED, f"<@{user_id}> ended it."
    return await _fresh(adventure_id)


async def give_up(adventure_id: int, note: str) -> None:
    """The bot itself has to end it, for example when the channel is gone."""
    async with _change(adventure_id) as (game, _conn):
        if game.is_open:
            game.status, game.note = CANCELLED, note


# ------------------------------------------------------------------ the clock


async def needs_attention() -> list[tuple[int, int, bool]]:
    """``(id, guild, time is up)`` of every adventure the clock must look at."""
    now = _now()
    rows = await db.needs_attention(now, now - _STALE)
    return [(int(r["id"]), int(r["guild_id"]), bool(r["is_due"])) for r in rows]


async def time_is_up(adventure_id: int) -> None:
    """The deadline passed: go on without who is away, or pause."""
    async with _change(adventure_id) as (game, conn):
        if not game.is_open or game.deadline is None or game.deadline > _now():
            return
        if game.status == LOBBY:
            game.status, game.note = CANCELLED, "It did not begin in time."
        elif game.status == PAUSED:
            game.status, game.note = CANCELLED, "Nobody came back to it."
        elif game.state is None or not game.can_go_on:
            game.status = CANCELLED
            game.note = "The story has changed, so it can't go on."
        elif game.state.choices:
            await _resolve(game, conn)
        else:
            # Nobody is here. Nothing happens to heroes nobody is playing.
            game.status, game.deadline = PAUSED, _now() + PAUSE_TIME


# ------------------------------------------------------------- what is on show


async def set_lobby_message(adventure_id: int, message_id: int) -> None:
    await db.set_lobby_message(adventure_id, message_id)


async def set_thread(adventure_id: int, thread_id: int) -> None:
    await db.set_thread(adventure_id, thread_id)


async def mark_shown(game: Game, message_id: int | None) -> None:
    await db.mark_shown(
        game.id,
        game.revision,
        message_id,
        game.state.scene if game.state else None,
    )


# ---------------------------------------------------------- the AI storyteller


async def journal(adventure_id: int) -> list[dict[str, Any]]:
    """Every turn that is over, oldest first; without words that are too rough now."""
    turns = await db.turns(adventure_id)
    told_in = {turn.get("told_mode") for turn in turns if turn.get("told")}
    if not told_in:
        return turns
    row = await db.get(adventure_id)
    for mode in told_in:
        if row is None or not await _may_read(
            row["guild_id"], row["mode_channel_id"] or row["channel_id"], mode
        ):
            for turn in turns:
                if turn.get("told_mode") == mode:
                    turn["told"] = None
    return turns


async def places_to_find() -> list[int]:
    """Channels and threads of older adventures, whose own channel is not known yet."""
    return await db.without_mode_channel()


async def found_place(channel_id: int, place_id: int) -> None:
    """Note which channel's mode counts for the adventures started in *channel_id*."""
    await db.set_mode_channel(channel_id, place_id)


async def take_ai_call(game: Game, *, scene: str | None = None) -> bool:
    """Count an AI call before it is made; ``False`` when a limit is reached."""
    most = await limits.of_guild(game.guild_id)
    if min(most.texts_per_adventure, most.texts_a_day) < 1:
        return False
    try:
        async with pool.transaction() as conn:
            if scene is not None:
                # The party may have moved during the settings or journal reads.
                # Check under the same row lock as the budget reservation.
                row = await db.get(game.id, lock=True, conn=conn)
                if row is None or row["status"] != ACTIVE:
                    return False
                state = row["state"] or {}
                if state.get("scene") != scene or state.get("planned"):
                    return False
            if not await db.count_ai_call(
                game.id,
                most.texts_per_adventure,
                conn=conn,
            ):
                return False
            if not await db.count_ai_call_today(
                game.guild_id,
                most.texts_a_day,
                conn=conn,
            ):
                raise _NoCallsLeftError  # takes back the one for the adventure
    except _NoCallsLeftError:
        return False
    return True


async def keep_told(adventure_id: int, turn: int, text: str, mode: StoryMode) -> None:
    """Keep the AI's words with the turn they are about."""
    await db.set_told(adventure_id, turn, text, mode.value)


async def keep_plan(adventure_id: int, scene: str, title: str) -> bool:
    """Note what the Dungeon Master chose from the menu of *scene*.

    ``False`` when it comes too late or is not on the menu. Only the plan changes,
    and the revision stays: nothing on show is different, so nothing is painted.
    """
    async with pool.transaction() as conn:
        row = await db.get(adventure_id, lock=True, conn=conn)
        if row is None:
            return False
        game = await _game(row, await db.players(adventure_id, conn=conn), conn=conn)
        story, state = game.story, game.state
        if (
            game.status != ACTIVE
            or story is None
            or state is None
            or not game.can_go_on
            or state.scene != scene
            or state.planned
            or not rules.plan(story, state, title)
        ):
            return False
        await db.keep_state(adventure_id, state.to_json(), conn=conn)
    return True


# ------------------------------------------------------------------- the pages


async def waiting_parties(guild_id: int) -> list[Game]:
    """Invitations in this server that still have a free seat."""
    games = []
    for row in await db.open_lobbies(guild_id):
        try:
            game = await _game(row, [])
        except AdventureError:  # one bad save must not hide the other invitations
            logger.warning("adventure #%s: its save can't be read", row["id"])
            continue
        if len(game.party) < rules.MAX_PARTY:
            games.append(game)
    return games


async def mine(guild_id: int, user_id: int) -> list[Game]:
    """A member's adventures that are not over."""
    games = []
    for row in await db.open_for_member(guild_id, user_id):
        try:
            games.append(await _game(row, []))
        except AdventureError:  # one bad save must not hide the other adventures
            logger.warning("adventure #%s: its save can't be read", row["id"])
            games.append(await _game(row, [], state=False))
    return games


@dataclass
class Deeds:
    """What one member did in an adventure."""

    damage: int = 0
    rolls_won: int = 0
    rolls_tried: int = 0
    assists: int = 0
    weak_hits: int = 0
    support: dict[str, int] = field(default_factory=dict)

    def record_move(self, event: dict[str, Any]) -> None:
        if event.get("lost"):
            return
        self.damage += event.get("damage", 0)
        if event.get("felt") == "weak" and event.get("damage"):
            self.weak_hits += 1
        # A cast is known, but health caps and overlapping shields mean that
        # the journal cannot tell us how much HP this player saved.
        move = event.get("special", "")
        if move in (MEND, GUARD, TRIP) or (move in SPECIALS and SPECIALS[move].gives):
            self.support[move] = self.support.get(move, 0) + 1


async def deeds(adventure_id: int) -> dict[int, Deeds]:
    """Read the journal back as one line per member."""
    done: dict[int, Deeds] = {}
    for turn in await journal(adventure_id):
        events = turn["events"]
        for index, event in enumerate(events):
            if event["kind"] == "move":
                done.setdefault(event["user"], Deeds()).record_move(event)
            elif event["kind"] == "hit":
                done.setdefault(event["user"], Deeds()).damage += event.get("back", 0)
            elif event["kind"] == "roll":
                roller = event["user"]
                mine_ = done.setdefault(roller, Deeds())
                mine_.rolls_tried += 1
                mine_.rolls_won += int(event["won"])
                # Each task has its own voters. A timeout can also produce a
                # roll with a team bonus but no recorded supporters.
                if index and event.get("team_bonus"):
                    choice = events[index - 1]
                    if choice["kind"] in ("chosen", "task"):
                        for user in set(choice.get("users", [])) - {roller}:
                            done.setdefault(user, Deeds()).assists += 1
    return done


async def endings_found(guild_id: int, user_id: int) -> dict[str, dict[str, int]]:
    """Per story: the endings this member reached, and how often."""
    found: dict[str, dict[str, int]] = {}
    for row in await db.endings(guild_id, user_id):
        found.setdefault(row["story"], {})[row["ending"]] = int(row["times"])
    return found


__all__ = [
    "ACTIVE",
    "CANCELLED",
    "FINISHED",
    "LOBBY",
    "PAUSED",
    "AdventureError",
    "Deeds",
    "Game",
    "Player",
    "begin",
    "choose",
    "deeds",
    "endings_found",
    "get",
    "give_up",
    "join",
    "journal",
    "keep_plan",
    "found_place",
    "keep_told",
    "places_to_find",
    "leave",
    "mark_shown",
    "member_left_server",
    "mine",
    "needs_attention",
    "open_lobby",
    "resume",
    "set_lobby_message",
    "set_thread",
    "stop",
    "take_ai_call",
    "time_is_up",
]
