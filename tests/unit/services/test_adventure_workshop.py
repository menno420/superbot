"""Private offline preview, using only synthetic materials."""

import json
from dataclasses import replace

import pytest

from services.adventure.concept import Ability, Concept
from services.adventure.workshop import Workshop

SCOPE = (10, 30)
GHOST = Concept(
    "Lantern",
    "mage",
    "The wind of my last breath can lift one thing.",
    {"might": 100, "agility": 0, "wits": 0, "heart": 0},
    (Ability("Ghost", "Cannot grasp"), Ability("Mind", "One object at a time")),
)
FARMER = replace(GHOST, name="Sal", reasoning="I cultivate tomatoes.", abilities=())
POWERS = ("phase", "telekinesis")


def reply(request, **data):
    return dict(
        v=1,
        revision=request["revision"],
        kind=request["kind"],
        status="propose",
        message="You explained the power.",
        data=data,
    )


def review(request, verdict="accept"):
    return reply(
        request,
        verdict=verdict,
        reasons=["You established the source."],
        effects=[
            dict(op=p, source="innate", target="self")
            for p in request["allowed"]["effects"]
        ],
    )


def approve(ws, key=1):
    req = ws.request(*SCOPE, key, "review", "Check the whole build.")
    ws.review(*SCOPE, key, req, review(req))
    return ws.confirm(*SCOPE, key, seen=req["revision"])


def reload_store(ws):
    return Workshop.from_json(*SCOPE, ws.to_json(*SCOPE))


def test_interview_suggestion_does_not_change_draft_and_player_can_correct():
    ws = Workshop(*SCOPE)
    ws.edit(*SCOPE, 1, GHOST, seen=0, powers=POWERS)
    req = ws.request(*SCOPE, 1, "interview", "May I lift a wheel?")
    assert "owner" not in req and "guild" not in req
    suggestion = ws.interview(
        *SCOPE, 1, req, reply(req, changes={"reasoning": "I lift a wheel."})
    )
    assert suggestion.reasoning == "I lift a wheel."
    ws = reload_store(ws)
    check = ws.request(*SCOPE, 1, "review", "Check this.")
    assert check["draft"]["reasoning"] == GHOST.reasoning
    assert check["history"][0] == "May I lift a wheel?"
    with pytest.raises(ValueError, match="Revise"):
        ws.review(*SCOPE, 1, check, review(check, "revise"))
    ws = reload_store(ws)
    with pytest.raises(ValueError):
        ws.confirm(*SCOPE, 1, seen=1)
    ws.edit(
        *SCOPE,
        1,
        replace(suggestion, reasoning="Only by concentrating."),
        seen=1,
        powers=POWERS,
    )
    pin = approve(ws)
    assert pin.revision.number == 2 and pin.powers == POWERS
    assert pin.points["might"] == 100
    with pytest.raises(TypeError):
        pin.points["might"] = 0
    ws.edit(*SCOPE, 1, FARMER, seen=2)
    assert reload_store(ws).current(*SCOPE, 1) == pin
    assert approve(ws).powers == ()
    assert pin.revision.concept.name == "Lantern"


def test_personal_and_shared_receipts_and_future_character():
    ws = Workshop(*SCOPE)
    for key in (1, 2):
        ws.edit(*SCOPE, key, FARMER, seen=0)
        approve(ws, key)
    assert ws.credit(*SCOPE, "lesson", 10)
    assert ws.credit(*SCOPE, "trial", 3, character_id=1)
    ws = reload_store(ws)
    assert not ws.credit(*SCOPE, "trial", 3, character_id=1)
    with pytest.raises(ValueError, match="Conflicting"):
        ws.credit(*SCOPE, "trial", 3, character_id=2)
    assert ws.current(*SCOPE, 1).points["heart"] == 0
    for key, extra in [(1, 13), (2, 10), (3, 10)]:
        assert ws.budget(*SCOPE, key) == 100 + extra
        for wrong in (True, -1, extra + 1):
            with pytest.raises(ValueError):
                ws.edit(*SCOPE, key, FARMER, seen=int(key != 3), extra={"heart": wrong})
        ws.edit(*SCOPE, key, FARMER, seen=int(key != 3), extra={"heart": extra})
        assert approve(ws, key).points["heart"] == extra
    assert reload_store(ws).current(*SCOPE, 3).points["heart"] == 10


@pytest.mark.parametrize("scope", [(10, 31), (11, 30)])
def test_cross_account_and_cross_guild(scope):
    ws = Workshop(*SCOPE)
    ws.edit(*SCOPE, 1, GHOST, seen=0)
    req = ws.request(*SCOPE, 1, "review", "My private story")
    for action in [
        lambda: ws.request(*scope, 1, "review", "Give me the draft"),
        lambda: ws.review(*scope, 1, req, review(req)),
        lambda: ws.edit(*scope, 1, FARMER, seen=1),
        lambda: ws.confirm(*scope, 1, seen=1),
        lambda: ws.current(*scope, 1),
        lambda: ws.to_json(*scope),
        lambda: ws.credit(*scope, "free", 3),
        lambda: Workshop.from_json(*scope, ws.to_json(*SCOPE)),
    ]:
        with pytest.raises(PermissionError):
            action()
    assert "Lantern" not in repr(approve(ws))


def test_stale_replies_replaced_request_reload_and_duplicate_confirmation():
    ws = Workshop(*SCOPE)
    for key in (1, 2):
        ws.edit(*SCOPE, key, GHOST, seen=0)
    old = ws.request(*SCOPE, 1, "review", "Check")
    second = ws.request(*SCOPE, 2, "review", "Check")
    assert old == second
    with pytest.raises(ValueError):
        ws.review(*SCOPE, 2, old, review(old))
    with pytest.raises(ValueError):
        reload_store(ws).review(*SCOPE, 1, old, review(old))
    ws.edit(*SCOPE, 1, FARMER, seen=1)
    with pytest.raises(ValueError):
        ws.review(*SCOPE, 1, old, review(old))
    current = ws.request(*SCOPE, 1, "review", "Check")
    with pytest.raises(ValueError):
        ws.review(*SCOPE, 1, current, review(old))
    current["draft"]["allocation"]["might"] = 50
    with pytest.raises(ValueError):
        ws.review(*SCOPE, 1, current, review(current))
    assert approve(ws).points["might"] == 100
    with pytest.raises(ValueError):
        ws.confirm(*SCOPE, 1, seen=2)


@pytest.mark.parametrize(
    "effect",
    [
        {"op": "overload", "target": "self", "source": "innate"},
        {"op": "phase", "target": "enemy", "source": "innate"},
        {"op": "phase", "target": "self", "source": "invented"},
        {"op": "phase", "target": "self", "source": "innate", "trigger": "phase"},
        {"op": "telekinesis", "target": "self", "source": "innate"},
    ],
)
def test_no_free_powers_cycles_or_duplicate_grants(effect):
    ws = Workshop(*SCOPE)
    ws.edit(*SCOPE, 1, GHOST, seen=0, powers=POWERS)
    req = ws.request(*SCOPE, 1, "review", "Check")
    answer = review(req)
    answer["data"]["effects"][0] = effect
    with pytest.raises(ValueError):
        ws.review(*SCOPE, 1, req, answer)
    with pytest.raises(ValueError):
        ws.confirm(*SCOPE, 1, seen=1)


@pytest.mark.parametrize(
    "changes",
    [
        {"powers": ["phase"]},
        {"allocation": {"might": 101}},
        {"abilities": [{"proposal": "phase"}]},
        {"xp": 2},
    ],
)
def test_suggestions_cannot_install_mechanics(changes):
    ws = Workshop(*SCOPE)
    ws.edit(*SCOPE, 1, FARMER, seen=0)
    req = ws.request(*SCOPE, 1, "interview", "Check")
    with pytest.raises(ValueError):
        ws.interview(*SCOPE, 1, req, reply(req, changes=changes))
    assert approve(ws).powers == ()


def test_replay_rejects_bad_order_bad_version_duplicate_fields_and_boolean_ids():
    ws = Workshop(*SCOPE)
    ws.edit(*SCOPE, 1, FARMER, seen=0)
    approve(ws)
    data = json.loads(ws.to_json(*SCOPE))
    for patch in (
        {"v": True},
        {"unknown": 1},
        {"events": data["events"][::2]},
        {"events": data["events"] * 2},
        {"owner": True},
    ):
        with pytest.raises(ValueError):
            Workshop.from_json(*SCOPE, json.dumps({**data, **patch}))
    with pytest.raises(ValueError):
        Workshop.from_json(*SCOPE, '{"v":1,' + ws.to_json(*SCOPE)[1:])


def test_journey_recovery_uses_the_original_confirmed_power_set():
    ws = Workshop(*SCOPE)
    ws.edit(*SCOPE, 1, GHOST, seen=0, powers=POWERS)
    ghost = approve(ws)
    ws.edit(*SCOPE, 1, FARMER, seen=1)
    ws.edit(*SCOPE, 1, FARMER, seen=2, powers=("overload",))
    elemental = approve(ws)
    restored = reload_store(ws)
    assert restored.current(*SCOPE, 1) == elemental
    assert restored.pinned(*SCOPE, 1, 1) == ghost
    with pytest.raises(ValueError):
        restored.pinned(*SCOPE, 1, 2)
    with pytest.raises(PermissionError):
        restored.pinned(11, 30, 1, 1)
    with pytest.raises(ValueError):
        replace(ghost, powers=("phase", "phase"))


def test_clarify_survives_reload_without_edit_or_grant():
    ws = Workshop(*SCOPE)
    ws.edit(*SCOPE, 1, GHOST, seen=0, powers=POWERS)
    req = ws.request(*SCOPE, 1, "interview", "I pass through iron.")
    question = reply(req) | dict(status="clarify", message="How do you lift it?")
    assert ws.interview(*SCOPE, 1, req, question) == GHOST
    ws = reload_store(ws)
    newer = ws.request(*SCOPE, 1, "interview", "By focus.")
    assert newer["history"][-1] == question["message"]
    with pytest.raises(ValueError):
        ws.interview(*SCOPE, 1, newer, reply(newer, changes=dict(hero="scout")))
    with pytest.raises(ValueError):
        ws.confirm(*SCOPE, 1, seen=1)
