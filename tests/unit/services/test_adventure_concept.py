"""Private drafts and confirmed character reuse, without changing game saves."""

import json
import random
from dataclasses import replace

import pytest

from services.adventure import rules
from services.adventure.concept import Ability, Concept, Roster
from services.adventure.state import Adventure, Trained
from services.adventure_service import ACTIVE, FINISHED, LOBBY, PAUSED, Game, Player

BUILD = {"might": 100, "agility": 0, "wits": 0, "heart": 0}
GHOST = Concept(
    "Lantern",
    "warrior",
    "My entire strength goes into moving a single object with my mind.",
    BUILD,
    (
        Ability("Physical attacks pass through me.", "I cannot grasp anything."),
        Ability("Telekinesis", "One object at a time, only while concentrating."),
    ),
)


@pytest.mark.parametrize(
    "points",
    [
        {"might": 100},
        {**BUILD, "luck": 0},
        {**BUILD, "might": 99},
        {**BUILD, "might": 101},
        {**BUILD, "might": 101, "heart": -1},
        {**BUILD, "might": 100.0},
        {**BUILD, "heart": False},
    ],
)
def test_equal_whole_budget(points):
    with pytest.raises(ValueError, match="100 whole"):
        replace(GHOST, allocation=points)


def test_proposals_are_bounded_and_frozen():
    points = dict(BUILD)
    draft = replace(GHOST, allocation=points)
    points["might"] = 0
    assert draft.allocation["might"] == 100
    assert "Lantern" not in repr(draft)
    with pytest.raises(ValueError, match="Provide"):
        Ability("Invincible", " ")
    with pytest.raises(ValueError, match="Provide"):
        replace(GHOST, reasoning="")
    with pytest.raises(ValueError, match="existing"):
        replace(GHOST, hero="ghost")
    with pytest.raises(ValueError, match="eight"):
        replace(GHOST, abilities=GHOST.abilities * 5)


def _lobby(number=1, key="nightexpress"):
    game = Game(number, 10, 5, 2, key, 2, "live", LOBBY, 1, 0)
    game.players = [Player(2, "warrior")]
    return game


def test_draft_confirmation_cannot_cross_accounts_guilds_or_revisions():
    roster = Roster(10, 2)
    first = roster.propose(10, 2, 1, GHOST, seen=0)
    for guild, actor in [(11, 2), (10, 3)]:
        with pytest.raises(PermissionError):
            roster.confirm(guild, actor, first)
        with pytest.raises(PermissionError):
            roster.history(guild, actor, 1)
    with pytest.raises(ValueError, match="confirmed"):
        roster.select(_lobby(), 2, first)
    second = roster.propose(10, 2, 1, replace(GHOST, name="Wisp"), seen=1)
    with pytest.raises(ValueError, match="latest"):
        roster.confirm(10, 2, first)
    with pytest.raises(ValueError, match="latest"):
        roster.confirm(10, 2, replace(second, concept=GHOST))
    with pytest.raises(ValueError, match="latest"):
        roster.propose(10, 2, 1, GHOST, seen=1)


def _play(game, seat):
    tale = game.story
    training = {2: Trained(spell=1)}
    state = rules.begin(tale, 2, [seat], training)
    ordinary = rules.begin(tale, 2, [(2, "warrior")], training)
    assert state.to_json() == ordinary.to_json()
    game.status = ACTIVE
    dice = random.Random(11)
    for _ in range(100):
        pick = rules.ATTACK if state.foe else rules.options(tale, state)[0].key
        rules.choose(tale, state, 2, pick)
        rules.resolve(tale, state, dice)
        state = Adventure.from_json(state.to_json())
        if state.ending:
            game.state = state
            game.status = FINISHED
            game.ending = state.ending
            return
    pytest.fail("Adventure never finished")


def test_two_completed_stories_pin_their_own_revision_and_count_once():
    roster = Roster(10, 2)
    first = roster.propose(10, 2, 1, GHOST, seen=0)
    roster.confirm(10, 2, first)
    train = _lobby()
    seat = roster.select(train, 2, first)
    second = roster.propose(10, 2, 1, replace(GHOST, name="Wisp"), seen=1)
    roster.confirm(10, 2, second)
    _play(train, seat)
    for wrong in (
        replace(train, status=PAUSED),
        replace(train, players=[]),
        replace(train, ending="made-up"),
        replace(train, id=99),
    ):
        with pytest.raises(ValueError, match="matching"):
            roster.remember(wrong, 2)
    memory = roster.remember(train, 2)
    assert roster.remember(train, 2) is memory
    assert memory.revision is first
    mountain = _lobby(2, "mountain")
    with pytest.raises(ValueError, match="confirmed"):
        roster.select(mountain, 2, first)
    _play(mountain, roster.select(mountain, 2, second))
    other = roster.remember(mountain, 2)
    assert other.revision is second
    assert roster.history(10, 2, 1) == (memory, other)
    assert roster.history(10, 2, 2) == ()


def test_restart_preserves_older_seat_draft_and_private_history():
    roster = Roster(10, 2)
    first = roster.propose(10, 2, 1, GHOST, seen=0)
    roster.confirm(10, 2, first)
    game = _lobby()
    with pytest.raises(ValueError, match="class"):
        roster.select(replace(game, players=[Player(2, "mage")]), 2, first)
    _play(game, roster.select(game, 2, first))
    second = roster.propose(10, 2, 1, replace(GHOST, name="Wisp"), seen=1)
    roster.confirm(10, 2, second)
    pending = roster.propose(10, 2, 1, replace(GHOST, name="Spark"), seen=2)
    raw = roster.to_json(10, 2)
    for guild, actor in [(11, 2), (10, 3)]:
        with pytest.raises(PermissionError):
            Roster.from_json(guild, actor, raw)
        with pytest.raises(PermissionError):
            roster.to_json(guild, actor)
    restored = Roster.from_json(10, 2, raw)
    assert restored.current(10, 2, 1, draft=True) == pending
    active = restored.current(10, 2, 1)
    assert active == second
    assert restored.remember(game, 2).revision == first
    other = _lobby(2, "mountain")
    _play(other, restored.select(other, 2, active))
    restored.remember(other, 2)
    final = Roster.from_json(10, 2, restored.to_json(10, 2))
    assert final.remember(game, 2).revision == first
    assert final.remember(other, 2).revision == second
    assert len(final.history(10, 2, 1)) == 2


def test_corrupt_or_unconfirmed_roster_is_rejected():
    roster = Roster(10, 2)
    roster.propose(10, 2, 1, GHOST, seen=0)
    data = json.loads(roster.to_json(10, 2))
    for patch in ({"version": 2}, {"seats": [[1, 1, 1]]}, {"xp": 999}):
        with pytest.raises(ValueError, match="roster"):
            Roster.from_json(10, 2, json.dumps({**data, **patch}))
    data["revisions"][0][6]["might"] = 101
    with pytest.raises(ValueError, match="roster"):
        Roster.from_json(10, 2, json.dumps(data))


def test_stale_lobby_cannot_replace_the_pinned_character():
    roster = Roster(10, 2)
    first = roster.propose(10, 2, 1, GHOST, seen=0)
    roster.confirm(10, 2, first)
    game = _lobby()
    seat = roster.select(game, 2, first)
    second = roster.propose(10, 2, 1, replace(GHOST, name="Wisp"), seen=1)
    roster.confirm(10, 2, second)
    assert roster.select(game, 2, first) == seat
    with pytest.raises(ValueError, match="already pinned"):
        roster.select(game, 2, second)
    _play(game, seat)
    assert roster.remember(game, 2).revision is first
    for invalid_id in (True, 1.0, 0, -1):
        with pytest.raises(ValueError, match="positive"):
            roster.remember(replace(game, id=invalid_id), 2)
        with pytest.raises(ValueError, match="positive"):
            roster.history(10, 2, invalid_id)
        with pytest.raises(ValueError, match="positive"):
            roster.select(_lobby(invalid_id), 2, second)
