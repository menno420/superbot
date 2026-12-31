"""Every action that reads a member's things and then changes them takes its turn.

Two presses at the same moment paid twice for eggs, ore, the daily and a job, each in
its own way. This looks at the whole bot, so the next payout can't forget it.
"""

import ast
import asyncio
from pathlib import Path

import pytest

from utils.member_turns import one_at_a_time

DISBOT = Path(__file__).resolve().parents[3] / "disbot"

# Safe without a turn, and why.
OWN_GUARD = {
    # Both use the same XP row first, including absent members. See the
    # competing-writer and rollback probes in test_earning_recovery.py.
    # Work may already hold this row, so never wait for a member turn here.
    # Callers can already hold database locks. Both standalone and caller-owned
    # transactions take this lock before the first read (test_two_games_cross_one_shared_level).
    "game_xp_service.award": "transaction advisory lock per guild and player across games",
    "xp_service.award": "atomic XP upsert locks the row through level and score writes",
    "xp_service.award_message": "lock the XP row before checking cooldown, even on first use",
    "xp_service.reset": "zero upsert locks the XP row before deleting both tallies",
    "character_service.choose": "refuses when the character is not the one that was seen",
    "economy_service.credit": "one upsert locks the wallet row before its audit row",
    "economy_service.debit": "one conditional debit decides; the row stays locked",
    "game_state_service.save": "one statement",
    "game_wager_workflow.enter_tournament": "one conditional debit; the caller holds the seat",
    "game_wager_workflow.raise_stake": "locks the held row",
    "game_wager_workflow.settle_solo": "locks and deletes the held row",
    "shop_purchase_workflow.purchase_unique_item": "the grant itself refuses a second one",
    "skill_service.learn": "locks the member's skills in the database",
    "skill_service.respec": "locks the member's skills in the database",
    "skill_service.take_along": "locks the member's skills in the database",
    "swearjar_service._add_with_fine": "a conditional debit",
    "ticket_mutation.set_blacklist": "one statement, no coins",
    "treasury_service.contribute": "a conditional debit",
}

# A view may move coins itself only where one press is the whole round.
VIEWS_WITH_COINS = {
    "views/blackjack/solo_view.py": "free play; the hand ends once",
    "views/rps/solo_play.py": "one press plays the round",
}


def _member_actions():
    for path in sorted((DISBOT / "services").rglob("*.py")):
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if not isinstance(node, ast.AsyncFunctionDef):
                continue
            names = {a.arg for a in node.args.args + node.args.kwonlyargs}
            if {"guild_id", "user_id"} <= names and "transaction()" in ast.unparse(node):
                turns = any(ast.unparse(d) == "one_at_a_time" for d in node.decorator_list)
                yield f"{path.stem}.{node.name}", turns


def test_every_member_action_takes_its_turn():
    actions = dict(_member_actions())
    assert len(actions) > 30, "the search found almost nothing"
    missing = [name for name, turns in actions.items() if not turns and name not in OWN_GUARD]
    assert not missing, f"add @one_at_a_time, or say in OWN_GUARD why not: {missing}"
    assert not OWN_GUARD.keys() - actions.keys(), "OWN_GUARD names something that is gone"


def test_coins_are_not_moved_from_a_button_or_a_command():
    found = set()
    for folder in ("views", "cogs"):
        for path in (DISBOT / folder).rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            if "economy_service.credit(" in text or "economy_service.debit(" in text:
                found.add(path.relative_to(DISBOT).as_posix())
    assert found == set(VIEWS_WITH_COINS), "pay through a service that takes turns"


async def test_one_member_waits_and_another_does_not():
    running, most = {1: 0, 2: 0}, {1: 0, 2: 0}
    both = asyncio.Event()

    @one_at_a_time
    async def inner(user_id, guild_id):
        return user_id

    @one_at_a_time
    async def act(user_id, guild_id):
        running[user_id] += 1
        most[user_id] = max(most[user_id], running[user_id])
        if all(running.values()):
            both.set()
        await asyncio.wait_for(both.wait(), 5)
        assert await inner(user_id, guild_id) == user_id  # one inside another: no waiting
        running[user_id] -= 1
        return user_id

    both_members = [act(1, 9), act(2, guild_id=9)]
    assert await asyncio.gather(*both_members, act(1, 9), act(user_id=1, guild_id=9)) == [1, 2, 1, 1]
    assert most == {1: 1, 2: 1}


async def test_a_failure_gives_the_turn_back():
    @one_at_a_time
    async def fail(user_id, guild_id):
        raise ValueError

    for _ in range(2):
        with pytest.raises(ValueError):
            await asyncio.wait_for(fail(1, 2), 1)


def test_an_action_without_a_member_is_refused():
    with pytest.raises(TypeError):

        @one_at_a_time
        async def nobody(guild_id):
            return guild_id


def test_a_retained_error_cannot_bind_the_next_run_to_a_closed_loop():
    @one_at_a_time
    async def act(guild_id, user_id, fail):
        await asyncio.sleep(0)
        if fail:
            raise ValueError("retain the wrapper traceback")
        return user_id

    async def contend(fail):
        return await asyncio.gather(
            act(11, 42, fail), act(11, 42, False), return_exceptions=True
        )

    previous = asyncio.run(contend(True))
    assert isinstance(previous[0], ValueError) and previous[1] == 42
    assert asyncio.run(contend(False)) == [42, 42]
