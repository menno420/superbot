"""Replays against the same choice, check and journal machinery as buttons."""

import json
from dataclasses import replace

import pytest
from tools.game_sim.workshop import FARMER, GHOST, GUILD, LINES, fake, pin, scripted

from services.adventure import encounter, rules
from services.adventure.encounter import Encounter
from services.adventure.proposal import ask
from services.adventure.state import Adventure
from views.adventure.render import event_text


@pytest.fixture
async def seats():
    return (await pin(1, FARMER, ()), await pin(2, GHOST, ("phase", "telekinesis")))


def act(game, op):
    return game.confirm(GUILD, game.actor, game.quick(GUILD, game.actor, op))


async def test_scripted_and_quick_match_across_restart(seats):
    typed = Encounter(GUILD, seats)
    quick = Encounter(GUILD, seats)
    for i, op in enumerate(("distract", "immobilize", "escape")):
        actor = typed.actor
        req = typed.request(GUILD, actor, LINES[i])
        assert "Wisp" not in str(req) and "turnips" not in str(req)
        reply = await ask(req, generate=fake, propose=scripted)
        ticket = typed.suggest(GUILD, actor, req, reply)
        assert typed.revision == i
        result = typed.confirm(GUILD, actor, ticket)
        assert result == act(quick, op)
        assert len(result) < 300
        assert typed.journal(GUILD, actor) == quick.journal(GUILD, actor)
        assert result in event_text(typed.state.events, typed.story)
        before = typed.save()
        with pytest.raises((ValueError, PermissionError)):
            typed.confirm(GUILD, actor, ticket)
        assert typed.save() == before
        typed = Encounter.restore(GUILD, seats, before)
        assert typed.state == Adventure.from_json(quick.state.to_json())
        if i == 1:
            assert "9 + 10 vs 15" in result and "P1 distraction +4" in result
            assert not typed.can_respond("pursue") and typed.can_respond("speak")
    assert typed.state.ending == "free" and typed.steam == 2
    assert all(h.health == h.most for h in typed.state.party)


def test_missing_chain_and_finite_steam(seats):
    game = Encounter(GUILD, seats, chain=False)
    assert "chain" not in str(game.request(GUILD, 1, "flee"))
    with pytest.raises(ValueError):
        game.quick(GUILD, 1, "immobilize")
    for remaining in (1, 0):
        assert "Pursuit" in act(game, "escape")
        assert game.steam == remaining and not game.state.ending
    assert all(h.health == h.most - 4 for h in game.state.party)
    assert "escapes" in act(game, "escape")
    dry = Encounter(GUILD, seats, steam=0)
    assert "escapes" in act(dry, "escape")


async def test_phase_without_source_and_real_stat_boundary(seats):
    phased = Encounter(GUILD, (seats[0], await pin(2, GHOST, ("phase",))))
    act(phased, "distract")
    with pytest.raises(ValueError):
        phased.quick(GUILD, 2, "immobilize")
    weak = replace(GHOST, allocation=dict(might=0, wits=100, heart=0, agility=0))
    for concept, success in ((GHOST, True), (weak, False)):
        game = Encounter(GUILD, (seats[0], await pin(2, concept, ())))
        act(game, "distract")
        assert ("locked" in act(game, "immobilize")) == success


def test_window_expires_and_observed_repeat_harder(seats):
    game = Encounter(GUILD, seats)
    act(game, "distract")
    act(game, "immobilize")
    assert "vs 15" in game.quick(GUILD, 1, "distract").summary
    assert "freed" in act(game, "distract")
    assert game.can_respond("pursue")
    assert "Pursuit" in act(game, "escape")
    for _ in range(4):
        act(game, "distract")
    assert game.state.ending == "late"


async def test_overload_pays_once_and_no_recursion():
    seats = (await pin(1, FARMER, ("overload",)), await pin(2, FARMER, ()))
    game = Encounter(GUILD, seats)
    for _ in range(2):
        assert "overload +2" in act(game, "distract")
        act(game, "distract")
    ticket = game.quick(GUILD, 1, "distract")
    assert "−3 HP" in game.confirm(GUILD, 1, ticket)
    with pytest.raises(PermissionError):
        game.confirm(GUILD, 1, ticket)
    hero = Encounter.restore(GUILD, seats, game.save()).state.hero(1)
    assert hero.health == hero.most - 3


async def test_superseded_request_and_ticket(seats, monkeypatch):
    game = Encounter(GUILD, seats)
    old = game.request(GUILD, 1, "shout")
    newer = game.request(GUILD, 1, "flee")
    with pytest.raises(ValueError):
        game.suggest(GUILD, 1, old, await fake(old))
    ticket = game.suggest(GUILD, 1, newer, await fake(newer))
    game.steam = 0
    with pytest.raises(ValueError):
        game.confirm(GUILD, 1, ticket)
    game.steam = 2
    second = game.quick(GUILD, 1, "escape")
    with pytest.raises(ValueError):
        game.confirm(GUILD, 1, ticket)
    monkeypatch.setattr(encounter, "monotonic", lambda: second.expires)
    with pytest.raises(ValueError):
        game.confirm(GUILD, 1, second)
    assert game.revision == 0 and game.steam == 2


@pytest.mark.parametrize(
    "change",
    [
        {"target": "party"},
        {"source": "mana"},
        {"source": "player_2"},
        {"op": "loop"},
        {"count": 2},
        {},
    ],
)
async def test_no_invented_or_stacked_effect(seats, change):
    game = Encounter(GUILD, seats)
    req = game.request(GUILD, 1, "shout")
    reply = await fake(req)
    effects = reply["data"]["effects"]
    if change:
        effects[0].update(change)
    else:
        effects *= 2
    with pytest.raises(ValueError):
        game.suggest(GUILD, 1, req, reply)
    assert not game.journal(GUILD, 1)


async def test_bound_receipts_and_no_public_history(seats):
    game = Encounter(GUILD, seats)
    act(game, "distract")
    for guild, player in [(1, 2), (GUILD, 9), (GUILD, True)]:
        with pytest.raises((ValueError, PermissionError)):
            game.journal(guild, player)
        with pytest.raises((ValueError, PermissionError)):
            game.quick(guild, player, "escape")
    with pytest.raises(ValueError):
        Encounter.restore(2, seats, game.save())
    with pytest.raises(ValueError):
        Encounter.restore(GUILD, (await pin(1, GHOST, ()), seats[1]), game.save())
    for changes in (
        {"v": True},
        {"settings": {"steam": 0}},
        {"actions": ["escape"]},
        {"actions": ["loop"]},
    ):
        with pytest.raises(ValueError):
            Encounter.restore(
                GUILD, seats, json.dumps(json.loads(game.save()) | changes)
            )


def test_failed_rule_does_not_consume_ticket_steam_or_dice(seats, monkeypatch):
    game = Encounter(GUILD, seats)
    before = game.save()
    ticket = game.quick(GUILD, 1, "escape")

    def crash(story, state, dice):
        dice.random()
        state.turn += 1
        raise RuntimeError

    with monkeypatch.context() as patch:
        patch.setattr(rules, "resolve", crash)
        with pytest.raises(RuntimeError):
            game.confirm(GUILD, 1, ticket)
    assert game.save() == before
    assert "Pursuit" in game.confirm(GUILD, 1, ticket)
    assert game.save() == Encounter.restore(GUILD, seats, game.save()).save()


async def test_story_proposal_is_parsed_before_confirmed_route(seats):
    from tools.game_sim.adventure_prologue import enter, opening

    story = await opening(scripted)
    assert enter(story, seats, "valve") == "vented"
    assert enter(story, seats, "locker") == "chain"
    with pytest.raises(rules.RuleError):
        enter(story, seats, "wish")


async def test_contract_driver_with_synthetic_schema():
    from tools.game_sim.adventure_partner import check

    async def proposal(request, *, generate):
        fields = dict(status={}, message={}, effects={}, intent={})
        data = await generate(dict(schema=dict(schema=dict(properties=fields))))
        return dict(
            v=1,
            kind="action",
            revision=request["revision"],
            status=data.pop("status"),
            message=data.pop("message"),
            data=data,
        )

    await check(proposal)


async def test_written_only_valve_depends_on_actual_wits_and_remaining_steam(seats):
    for actor, won in ((seats[0], True), (await pin(1, GHOST, ()), False)):
        people = (actor, seats[1])
        game = Encounter(GUILD, people)
        request = game.request(
            GUILD, 1, "I open the pressure valve and drain the boiler"
        )
        reply = await ask(request, generate=fake, propose=scripted)
        preview = game.suggest(GUILD, 1, request, reply)
        assert game.steam == 2
        game.confirm(GUILD, 1, preview)
        game = Encounter.restore(GUILD, people, game.save())
        assert (game.steam == 0) == won
        assert "vent" not in game.options(GUILD, 2)
        assert ("escapes" in act(game, "escape")) == won


def test_new_action_rechecks_consumable_before_resolution(seats):
    game = Encounter(GUILD, seats)
    ticket = game.quick(GUILD, 1, "vent")
    game.steam = 0
    with pytest.raises(ValueError):
        game.confirm(GUILD, 1, ticket)
    assert game.revision == 0
