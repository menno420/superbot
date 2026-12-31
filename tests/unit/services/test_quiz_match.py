"""The rules of a quiz match, mode by mode."""

from __future__ import annotations

from dataclasses import replace

import pytest

from services.quiz.levels import EASY, HARD, NORMAL
from services.quiz.match import MAX_TIEBREAKS, MODES, Match, Submit
from services.quiz.questions import Question, RoundQuestion
from views.quiz.render import cleared_text

# ruff: noqa: S101

RIGHT, WRONG = 0, 1
A, B, C = 1, 2, 3


def _match(
    mode: str, players=(A, B), length=3, pool=60, level=NORMAL
) -> Match:
    questions = [
        RoundQuestion(
            Question(f"q{n}", "t", "k", 1, "?", "yes", ("a", "b", "c")),
            ("yes", "a", "b", "c"),
            RIGHT,
        )
        for n in range(pool)
    ]
    return Match(MODES[mode], questions, players, length=length, level=level)


def _round(match: Match, **answers: int):
    """Play one round; answers by player name (a=…, b=…)."""
    assert match.open_round() is not None
    for name, option in answers.items():
        uid = {"a": A, "b": B, "c": C}[name]
        assert match.submit(uid, match.asked, option) is Submit.ACCEPTED
    return match.close_round()


def _places(match: Match) -> dict[int, int]:
    return {s.player.user_id: s.place for s in match.standings()}


def test_classic_most_right_answers_wins():
    match = _match("classic")
    _round(match, a=RIGHT, b=WRONG)
    result = _round(match, a=RIGHT)
    assert (result.right, result.wrong, result.silent) == ((A,), (), (B,))
    _round(match, a=WRONG, b=RIGHT)
    assert match.open_round() is None
    assert [p.user_id for p in match.winners()] == [A]
    assert _places(match) == {A: 1, B: 2}
    assert match.players[A].best_streak == 2
    assert match.players[B].by_topic == {"t": [3, 1]}


def test_only_the_first_answer_counts_and_late_ones_are_refused():
    match = _match("classic")
    match.open_round()
    assert match.submit(A, 1, WRONG) is Submit.ACCEPTED
    assert match.submit(A, 1, RIGHT) is Submit.ALREADY
    assert match.submit(99, 1, RIGHT) is Submit.NOT_PLAYING
    assert not match.round_is_done
    assert match.submit(B, 1, RIGHT) is Submit.ACCEPTED
    assert match.round_is_done
    assert match.close_round().right == (B,)
    assert match.submit(A, 1, RIGHT) is Submit.LATE  # after the round
    match.open_round()
    assert match.submit(A, 1, RIGHT) is Submit.LATE  # an old button
    assert match.players[A].points == 0


def test_a_tie_gets_a_tiebreak_for_the_leaders_only():
    match = _match("classic", (A, B, C), length=1)
    _round(match, a=RIGHT, b=RIGHT, c=WRONG)
    match.open_round()
    assert match.eligible == (A, B)
    assert match.submit(C, match.asked, RIGHT) is Submit.OUT
    match.submit(A, match.asked, WRONG)
    match.submit(B, match.asked, RIGHT)
    match.close_round()
    assert match.open_round() is None
    assert [p.user_id for p in match.winners()] == [B]


def test_a_tie_that_never_breaks_is_shared():
    match = _match("classic", length=1)
    rounds = 0
    while match.open_round() is not None:
        for uid in (A, B):
            match.submit(uid, match.asked, RIGHT)
        match.close_round()
        rounds += 1
    assert rounds == 1 + MAX_TIEBREAKS
    assert {p.user_id for p in match.winners()} == {A, B}
    assert _places(match) == {A: 1, B: 1}


def test_nobody_scoring_means_no_winner_and_no_tiebreak():
    match = _match("classic", length=1)
    _round(match)
    assert match.open_round() is None
    assert match.winners() == []


def test_solo_ends_at_its_length_without_a_winner():
    match = _match("classic", (A,), length=2)
    _round(match, a=RIGHT)
    _round(match, a=RIGHT)
    assert match.open_round() is None
    assert match.winners() == []


@pytest.mark.parametrize("level", [EASY, NORMAL, HARD], ids=lambda x: x.label)
def test_an_endless_run_ends_with_the_last_life(level):
    match = _match("survival", (A,), pool=200, level=level)
    for _ in range(100):  # there is no limit to being right
        _round(match, a=RIGHT)
    for _ in range(level.lives - 1):
        assert _round(match, a=WRONG).knocked_out == ()
    assert _round(match).knocked_out == (A,)  # saying nothing costs a life too
    assert match.open_round() is None
    assert match.players[A].points == 100
    assert not match.ran_out


def test_an_endless_run_with_others_is_won_by_the_last_one_left():
    match = _match("survival", (A, B, C))
    _round(match, a=WRONG, b=RIGHT, c=RIGHT)
    _round(match, a=RIGHT, b=WRONG, c=WRONG)
    last = _round(match, a=RIGHT, b=WRONG, c=WRONG)
    assert set(last.knocked_out) == {B, C}
    assert match.open_round() is None
    assert [p.user_id for p in match.winners()] == [A]
    assert _places(match) == {A: 1, B: 2, C: 2}


def test_an_endless_run_everybody_out_at_once_goes_to_a_tiebreak():
    match = _match("survival")
    _round(match, a=RIGHT, b=RIGHT)
    for _ in range(2):
        _round(match, a=WRONG, b=WRONG)
    match.open_round()
    assert set(match.eligible) == {A, B}


def test_finishing_a_topic_gives_a_life_and_the_helps_back():
    first, second = _match("survival", (A,), pool=3), _match("survival", (A,), pool=2)
    other = [
        replace(q, question=replace(q.question, topic="u")) for q in second.questions
    ]
    match = Match(MODES["survival"], [*first.questions, *other], [A], length=5)
    assert match.helps.take(A, 1, "names")
    _round(match, a=WRONG)
    assert match.cleared is None
    _round(match, a=RIGHT)
    _round(match, a=RIGHT)
    assert (match.players[A].lives, match.helps.left(A)) == (1, 2)
    _round(match, a=RIGHT)
    assert match.cleared == "t"
    assert (match.players[A].lives, match.helps.left(A)) == (2, 3)
    _round(match, a=RIGHT)
    assert match.cleared is None
    assert match.open_round() is None
    assert match.ran_out  # every question there is
    assert match.players[A].lives == match.lives  # never more than at the start


@pytest.mark.parametrize(
    ("level", "wrong", "use_help", "said"),
    [
        (NORMAL, 1, True, "You get a life and your helps back."),
        (NORMAL, 1, False, "You get a life back."),
        (NORMAL, 0, True, "You get your helps back."),
        (NORMAL, 0, False, ""),
        (EASY, 0, True, ""),  # its helps never run out
        (HARD, 1, False, "You get a life back."),  # it has no helps
    ],
)
def test_a_finished_topic_only_promises_what_you_got(level, wrong, use_help, said):
    old = _match("survival", (A,), pool=2, level=level)
    new = [replace(q, question=replace(q.question, topic="u")) for q in old.questions]
    match = Match(MODES["survival"], [*old.questions, *new], [A], length=4, level=level)
    if use_help:
        assert match.helps.take(A, 1, "names")
    _round(match, a=WRONG if wrong else RIGHT)
    _round(match, a=RIGHT)
    match.open_round()
    text = cleared_text(match)
    assert "is finished!" in text
    assert ("You get" in text) is bool(said)
    assert said in text


def test_stop_drops_the_open_round():
    match = _match("sprint", (A,))
    _round(match, a=RIGHT)
    match.open_round()
    match.stop()
    assert match.open_round() is None
    assert match.players[A].asked == 1


@pytest.mark.parametrize("mode", MODES.values(), ids=lambda m: m.key)
def test_every_mode_can_be_played_somehow_and_fits_a_menu(mode):
    assert mode.solo or mode.group
    assert mode.uses_length or mode.max_questions or mode.endless
    assert len(f"{mode.label}: {mode.description}") <= 100


def test_knockout_drops_who_is_wrong_and_spares_all_when_nobody_is_right():
    match = _match("knockout", (A, B, C))
    assert _round(match, a=WRONG, b=WRONG).knocked_out == ()  # nobody was right
    assert _round(match, a=RIGHT, b=RIGHT).knocked_out == (C,)  # silent is wrong too
    match.open_round()
    assert match.eligible == (A, B)
    match.submit(A, match.asked, RIGHT)
    match.submit(B, match.asked, WRONG)
    match.close_round()
    assert match.open_round() is None
    assert [p.user_id for p in match.winners()] == [A]
    assert _places(match) == {A: 1, B: 2, C: 3}


@pytest.mark.parametrize("later", [RIGHT, WRONG])
def test_fastest_closes_before_the_group_task_reveals_the_answer(later):
    match = _match("fastest", players=(A, B, C))
    for number in range(1, 4):
        assert match.open_round()
        assert match.submit(A, number, WRONG) is Submit.ACCEPTED
        assert match.may_answer(B)
        assert match.submit(B, number, RIGHT) is Submit.ACCEPTED
        assert match.round_is_done
        # Another callback can run before the group waiter calls close_round.
        assert match.submit(B, number, WRONG) is Submit.ALREADY
        assert not match.may_answer(C)
        assert match.submit(C, number, later) is Submit.LATE
        assert match.close_round().right == (B,)
    # The topic tally feeds the board, correct feeds XP eligibility.
    assert match.players[B].by_topic == {"t": [3, 3]}
    assert match.players[A].by_topic == {"t": [3, 0]}
    assert match.players[C].by_topic == {}
    assert match.players[C].correct == match.players[C].points == 0


def test_classic_still_accepts_multiple_correct_answers():
    match = _match("classic")
    match.open_round()
    assert match.submit(A, 1, RIGHT) is Submit.ACCEPTED
    assert match.may_answer(B)
    assert match.submit(B, 1, RIGHT) is Submit.ACCEPTED
    assert match.close_round().right == (A, B)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode, expected", [
    ("fastest", [(A, 4)]),
    ("classic", [(A, 5), (B, 6)]),
])
async def test_individual_quiz_xp_at_settlement_and_replay(monkeypatch, mode, expected):
    """QA35 scores, plus a third player below the three-answer threshold."""
    from contextlib import asynccontextmanager
    from unittest.mock import AsyncMock, Mock, call

    from services import game_xp_service as xp
    from services import quiz_service as quiz

    match = _match(mode, players=(C, B, A), length=5)
    if mode == "fastest":
        for _ in range(3):
            _round(match, b=WRONG, a=RIGHT)
        for _ in range(2):
            _round(match, a=WRONG, b=WRONG, c=RIGHT)
    else:
        for i in range(5):
            _round(match, a=RIGHT if i < 4 else WRONG, b=RIGHT, c=RIGHT if i < 2 else WRONG)
    assert match.open_round() is None

    conn = object()

    @asynccontextmanager
    async def transaction():
        yield conn

    monkeypatch.setattr(quiz.pool, "transaction", transaction)
    monkeypatch.setattr(quiz.db, "finish", AsyncMock(side_effect=[True, False]))
    monkeypatch.setattr(quiz.db, "add_result", AsyncMock())
    monkeypatch.setattr(quiz.db, "add_score", AsyncMock())
    monkeypatch.setattr(quiz.usage, "committed", Mock())
    monkeypatch.setattr(xp.score_service, "add", AsyncMock())
    monkeypatch.setattr(xp.character_service, "train", AsyncMock())
    monkeypatch.setattr(xp.db, "lock_game_xp", AsyncMock())
    monkeypatch.setattr(xp.db, "get_game_xp_row", AsyncMock(return_value={"day": None}))
    monkeypatch.setattr(xp.db, "get_total_xp", AsyncMock(return_value=43))
    monkeypatch.setattr(xp.db, "add_game_xp", AsyncMock(return_value=10))
    monkeypatch.setattr(xp, "emit_award_events", AsyncMock())
    day = xp.score_service.score_day()
    monkeypatch.setattr(xp.score_service, "score_day", lambda: day)

    awards = await quiz.record_group(77, 42, match)
    assert await quiz.record_group(77, 42, match) == []
    assert [(a.user_id, a.amount) for a in awards] == expected
    assert xp.db.add_game_xp.await_args_list == [
        call(uid, 42, xp.GAME_QUIZ, amount, day=day, conn=conn) for uid, amount in expected
    ]
    assert xp.emit_award_events.await_args_list == [call(a) for a in awards]
