"""Giveaway requirements and tickets: the pure rules."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone

import pytest

from services import giveaway_rules as gr
from services.giveaway_rules import GiveawayRules, MemberFacts, ScoreNeed

_START = datetime(2026, 12, 25, 15, 0, tzinfo=timezone.utc)
A, B, C = 1, 2, 3


def _missing(rules: GiveawayRules, **facts) -> list[str]:
    facts.setdefault("scores", tuple(0 for _ in rules.scores))
    roles = frozenset(facts.pop("roles", ()))
    member = MemberFacts(role_ids=roles, **facts)
    return [c.need for c in gr.missing(rules, member, _START)]


def test_without_rules_everybody_enters_with_equal_chances():
    assert _missing(gr.NO_RULES) == []
    assert gr.NO_RULES.to_json() == {}
    assert gr.chance_lines(gr.NO_RULES) == gr.requirement_lines(gr.NO_RULES, _START) == []
    new, old = MemberFacts(), MemberFacts(level=90, member_days=900, losses=9)
    assert gr.tickets(gr.NO_RULES, new).total == gr.tickets(gr.NO_RULES, old).total


def test_one_or_all_of_the_roles():
    any_of = GiveawayRules(roles=(A, B))
    assert _missing(any_of, roles=[B]) == []
    assert len(_missing(any_of, roles=[C])) == 1
    all_of = replace(any_of, all_roles=True)
    assert len(_missing(all_of, roles=[B])) == 1
    assert _missing(all_of, roles=[A, B]) == []


def test_everything_missing_is_named_with_what_the_member_has():
    rules = GiveawayRules(
        min_level=5, min_xp=1000, min_member_days=7, min_account_days=30,
        scores=(ScoreNeed("battles", 5, 7),),
    )
    member = MemberFacts(level=3, xp=400, member_days=1, account_days=2, scores=(1,))
    found = gr.missing(rules, member, _START)
    assert [(c.need, c.have) for c in found] == [
        ("Level 5", "you are level 3"),
        ("1,000 XP", "you have 400"),
        ("7 days in this server", "you are here for 1 day"),
        ("A Discord account of at least 30 days", "yours is 2 days old"),
        ("Creature battles: 5 won since 18 December 2026", "you have 1 won"),
    ]
    enough = MemberFacts(level=5, xp=1000, member_days=7, account_days=30, scores=(5,))
    assert gr.missing(rules, enough, _START) == []


def test_a_bypass_role_skips_requirements_but_not_an_exclusion():
    rules = GiveawayRules(min_level=5, excluded_roles=(B,), bypass_roles=(A,))
    assert _missing(rules, roles=[A]) == []
    assert _missing(rules, roles=[A, B]) != []
    assert _missing(rules, roles=[B], level=9) == ["Not have the role <@&2>"]


def test_tickets_add_up_and_say_why():
    rules = GiveawayRules(
        role_tickets=((A, 5), (B, 7)), per_level=1, per_month=2, per_loss=3,
        max_tickets=100,
    )
    member = MemberFacts(role_ids=frozenset({A}), level=4, member_days=65, losses=2)
    mine = gr.tickets(rules, member)
    assert mine.total == 10 + 5 + 4 + 4 + 6
    assert mine.lines == (
        "10 that everybody starts with",
        "+5 for the role <@&1>",
        "+4 for level 4",
        "+4 for 60 days in this server",
        "+6 for 2 giveaways in a row without a win",
    )


def test_the_maximum_holds_and_a_recent_win_lowers_it():
    rules = GiveawayRules(**gr.SUGGESTED_CHANCES)
    assert gr.tickets(rules, MemberFacts(level=400)).total == 50
    assert gr.tickets(rules, MemberFacts(level=400, days_since_win=29)).total == 25
    assert gr.tickets(rules, MemberFacts(level=400, days_since_win=30)).total == 50
    assert gr.tickets(rules, MemberFacts(days_since_win=0)).total == 5


def test_everybody_keeps_a_ticket():
    rules = GiveawayRules(win_keep=1)
    assert gr.tickets(rules, MemberFacts(days_since_win=0)).total == 1


def test_rules_survive_storage_and_unknown_fields():
    import json

    rules = GiveawayRules(
        roles=(A, B), all_roles=True, bypass_roles=(C,), min_level=2,
        scores=(ScoreNeed("fishing", 3, 30),), role_tickets=((A, 4),), win_keep=25,
    )
    stored = json.loads(json.dumps(rules.to_json()))
    assert GiveawayRules.from_json({**stored, "from_a_newer_bot": 1}) == rules
    assert GiveawayRules.from_json({}) is GiveawayRules.from_json(None) is gr.NO_RULES


def test_using_rules_again_leaves_out_deleted_roles():
    rules = GiveawayRules(roles=(A, B), role_tickets=((A, 4), (C, 1)), min_level=2)
    assert rules.only_roles([A]) == GiveawayRules(
        roles=(A,), role_tickets=((A, 4),), min_level=2,
    )


def test_every_score_category_is_counted_per_day_and_fits_one_menu():
    boards = gr.score_boards()
    assert {"xp", "messages", "battles", "deathmatch", "fishing"} <= {b.name for b in boards}
    assert 0 < len(boards) <= 25
    assert all(b.stat for b in boards)


@pytest.mark.parametrize("board", [b.name for b in gr.score_boards()])
def test_every_score_reads_as_a_sentence(board):
    assert "since 25 December 2026" in gr.score_need_text(ScoreNeed(board, 5), _START)
