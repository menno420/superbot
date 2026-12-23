"""The rules of a quiz match, mode by mode."""

from __future__ import annotations

import pytest

from services.quiz.match import MAX_TIEBREAKS, MODES, Match, Submit
from services.quiz.questions import Question, RoundQuestion

# ruff: noqa: S101

RIGHT, WRONG = 0, 1
A, B, C = 1, 2, 3


def _match(mode: str, players=(A, B), length=3, pool=60) -> Match:
    questions = [
        RoundQuestion(
            Question(f"q{n}", "t", "k", 1, "?", "yes", ("a", "b", "c")),
            ("yes", "a", "b", "c"),
            RIGHT,
        )
        for n in range(pool)
    ]
    return Match(MODES[mode], questions, players, length=length)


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


def test_survival_solo_ends_with_the_third_miss():
    match = _match("survival", (A,))
    _round(match, a=RIGHT)
    _round(match)  # saying nothing costs a life too
    _round(match, a=WRONG)
    result = _round(match, a=WRONG)
    assert result.knocked_out == (A,)
    assert match.open_round() is None
    assert match.players[A].points == 1


def test_survival_last_one_standing_wins_even_with_fewer_points():
    match = _match("survival", (A, B, C))
    _round(match, a=WRONG, b=RIGHT, c=RIGHT)
    for _ in range(2):
        _round(match, a=RIGHT, b=WRONG, c=WRONG)
    last = _round(match, a=RIGHT, b=WRONG, c=WRONG)
    assert set(last.knocked_out) == {B, C}
    assert match.open_round() is None
    assert [p.user_id for p in match.winners()] == [A]
    assert _places(match) == {A: 1, B: 2, C: 2}


def test_survival_everybody_out_at_once_goes_to_a_tiebreak():
    match = _match("survival")
    _round(match, a=RIGHT, b=RIGHT)
    for _ in range(3):
        _round(match, a=WRONG, b=WRONG)
    match.open_round()
    assert set(match.eligible) == {A, B}
    match.submit(A, match.asked, RIGHT)
    match.submit(B, match.asked, WRONG)
    match.close_round()
    assert match.open_round() is None
    assert [p.user_id for p in match.winners()] == [A]


def test_fastest_finger_closes_on_the_first_right_answer():
    match = _match("fastest")
    match.open_round()
    match.submit(B, 1, WRONG)
    assert match.round_is_done is False
    match.submit(A, 1, RIGHT)
    assert match.round_is_done
    match.close_round()
    assert (match.players[A].points, match.players[B].points) == (1, 0)


def test_fastest_finger_slower_players_are_not_marked_wrong():
    match = _match("fastest", (A, B, C))
    match.open_round()
    match.submit(A, 1, RIGHT)
    match.close_round()
    assert match.players[C].asked == 0


def test_race_ends_at_five_points():
    match = _match("race")
    for _ in range(5):
        _round(match, a=RIGHT, b=WRONG)
    assert match.open_round() is None
    assert [p.user_id for p in match.winners()] == [A]


def test_leaving_a_duel_hands_the_win_to_the_other():
    match = _match("classic", length=5)
    _round(match, a=RIGHT, b=WRONG)
    _round(match, a=RIGHT, b=RIGHT)
    assert match.leave(A) is True
    assert match.leave(A) is False
    assert match.open_round() is None
    assert [p.user_id for p in match.winners()] == [B]


def test_somebody_who_left_does_not_hold_up_the_round():
    match = _match("classic", (A, B, C))
    match.open_round()
    match.submit(A, 1, RIGHT)
    match.submit(B, 1, RIGHT)
    assert not match.round_is_done
    match.leave(C)
    assert match.round_is_done


def test_running_out_of_questions_ends_the_quiz():
    match = _match("classic", (A,), length=20, pool=4)
    assert match.length == 4
    for _ in range(4):
        _round(match, a=RIGHT)
    assert match.open_round() is None


def test_a_sprint_ignores_the_chosen_length():
    match = _match("sprint", (A,), length=2)
    for _ in range(10):
        _round(match, a=RIGHT)
    assert match.open_round() is not None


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
    assert mode.uses_length or mode.max_questions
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
