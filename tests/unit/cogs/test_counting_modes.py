"""Regression tests for counting game modes.

skip: ``skip N`` is skip counting — N, 2N, 3N, … (``multiples N`` is the
same game).  History: it first counted +1 and merely omitted a hardcoded
``[5,10]`` list; then it stepped by N anchored at 1 (1, 6, 11), which is
not what anyone means by "skip counting by 5".

random: a guess-the-secret-number game — the bot announces a window
containing a hidden target; a wrong guess halves the window toward the
target (min width 10) WITHOUT resetting the count; a correct guess
advances the count and rolls a fresh target + window.
"""

from __future__ import annotations

from types import SimpleNamespace

from cogs.counting import game_logic
from cogs.counting.handler import compute_decision


def _msg(content: str):
    return SimpleNamespace(
        content=content,
        author=SimpleNamespace(id=1, mention="<@1>", bot=False),
    )


def _state(mode: str, **over) -> dict:
    base = {
        "mode": mode,
        "current_count": 0,
        "last_user": None,
        "taking_turns": False,
        "reset_on_wrong_count": False,
        "leaderboard": {},
        "sequence_index": 0,
        "step": 1,
    }
    base.update(over)
    return base


# --- skip / multiples -------------------------------------------------------


def _run(cd: dict, mode: str, n: int) -> list:
    seq = []
    for _ in range(n):
        nxt = game_logic.calculate_expected_count(cd, cd["current_count"], mode)
        cd["current_count"] = nxt  # simulate accepting nxt
        seq.append(nxt)
    return seq


def test_skip_counts_in_jumps_of_n():
    assert _run(_state("skip", step=5), "skip", 5) == [5, 10, 15, 20, 25]


def test_skip_in_progress_legacy_offset_continues():
    # A match started under the old 1, 6, 11 anchoring keeps going +N.
    cd = _state("skip", step=5, current_count=11)
    assert _run(cd, "skip", 2) == [16, 21]


def test_skip_rejects_off_step_number():
    cd = _state("skip", step=5, current_count=5)
    d = compute_decision(message=_msg("6"), channel_data=cd, user_id="1")
    assert d.accepted is False
    assert "10" in (d.reply or "")


def test_skip_accepts_on_step_number():
    cd = _state("skip", step=5, current_count=5)
    d = compute_decision(message=_msg("10"), channel_data=cd, user_id="1")
    assert d.accepted is True
    assert cd["current_count"] == 10


def test_multiples_is_playable():
    # Regression: expected was current+1 AND a multiple — unwinnable for N>1.
    cd = _state("multiples", multiple=3, step=1)
    assert _run(cd, "multiples", 4) == [3, 6, 9, 12]
    cd = _state("multiples", multiple=3, step=1, current_count=3)
    d = compute_decision(message=_msg("6"), channel_data=cd, user_id="1")
    assert d.accepted is True


# --- prime / custom / reverse ---------------------------------------------


def test_prime_is_playable():
    # Regression: expected was current+1, so 0 → 1 (not prime) — stuck forever.
    assert _run(_state("prime"), "prime", 6) == [2, 3, 5, 7, 11, 13]
    cd = _state("prime", current_count=7)
    d = compute_decision(message=_msg("8"), channel_data=cd, user_id="1")
    assert d.accepted is False and "11" in (d.reply or "")


def test_custom_sequence_wraps_instead_of_expecting_none():
    cd = _state("custom", custom_sequence=[4, 8])
    for value in ("4", "8", "4"):
        d = compute_decision(message=_msg(value), channel_data=cd, user_id="1")
        assert d.accepted is True, value
    assert cd["sequence_index"] == 1


def test_reverse_countdown_completes_and_restarts():
    cd = _state("reverse", current_count=1)
    d = compute_decision(message=_msg("0"), channel_data=cd, user_id="1")
    assert d.accepted is True
    assert "Countdown complete" in (d.reply or "")
    assert cd["current_count"] == game_logic.REVERSE_START


# --- names / descriptions ----------------------------------------------------


def test_channel_names_are_readable():
    assert game_logic.channel_name_for("skip", jump=5) == "skip-counting-by-5"
    assert game_logic.channel_name_for("multiples", jump=3) == "skip-counting-by-3"
    assert game_logic.channel_name_for("reverse") == "countdown-from-1000"
    assert game_logic.channel_name_for("random") == "guess-the-number"
    assert game_logic.describe_mode({"mode": "skip", "step": 5}).startswith(
        "Skip counting by 5",
    )


# --- edit / delete call-outs -------------------------------------------------


def test_edit_of_last_count_is_called_out_once():
    from cogs.counting.handler import tamper_notice

    cd = _state("normal", current_count=39)
    msg = SimpleNamespace(
        id=99,
        content="40",
        author=SimpleNamespace(id=1, mention="<@1>", bot=False),
    )
    assert compute_decision(message=msg, channel_data=cd, user_id="1").accepted
    # Same number, extra text → ignored.
    assert tamper_notice(cd, message_id="99", kind="edit", new_content="40 ") is None
    note = tamper_notice(cd, message_id="99", kind="edit", new_content="39")
    assert note and "**40**" in note and "**41**" in note
    assert tamper_notice(cd, message_id="99", kind="delete") is None  # fired once


def test_delete_of_older_message_is_ignored():
    from cogs.counting.handler import tamper_notice

    cd = _state("normal", current_count=5, last_message_id="7", last_value=5)
    assert tamper_notice(cd, message_id="6", kind="delete") is None
    assert "deleted" in (tamper_notice(cd, message_id="7", kind="delete") or "")


# --- random -----------------------------------------------------------------


def test_start_random_round_target_inside_window_above_count():
    for _ in range(50):
        target, lo, hi = game_logic.start_random_round(7)
        assert lo <= target <= hi
        assert target > 7
        assert lo > 7  # the whole window sits above the current count
        assert hi - lo >= 10


def test_narrow_random_range_halves_keeps_target_floors_at_10():
    lo, hi = 0, 200
    target = 123
    prev = hi - lo
    for _ in range(12):
        lo, hi = game_logic.narrow_random_range(lo, hi, target)
        assert lo <= target <= hi  # target stays inside
        assert hi - lo >= 10  # never below width 10
        assert hi - lo <= prev  # never widens
        prev = hi - lo
    assert hi - lo == 10  # converges to the floor


def test_random_correct_guess_advances_and_rerolls():
    cd = _state("random", next_expected=42, range_lo=30, range_hi=60)
    d = compute_decision(message=_msg("42"), channel_data=cd, user_id="1")
    assert d.accepted is True
    assert cd["current_count"] == 42
    assert cd["next_expected"] > 42  # fresh target above the new count
    assert cd["range_lo"] <= cd["next_expected"] <= cd["range_hi"]
    assert cd["leaderboard"]["1"] == 1


def test_random_wrong_guess_narrows_without_reset():
    cd = _state("random", current_count=0, next_expected=42, range_lo=30, range_hi=60)
    d = compute_decision(message=_msg("31"), channel_data=cd, user_id="1")
    assert d.accepted is False
    assert d.delete_message is False  # guesses are part of play, not deleted
    assert cd["current_count"] == 0  # a wrong guess does NOT reset
    assert cd["range_lo"] <= 42 <= cd["range_hi"]
    assert (cd["range_hi"] - cd["range_lo"]) <= 30  # window narrowed


def test_random_reinitialises_when_state_missing():
    cd = _state("random", next_expected=None, range_lo=None, range_hi=None)
    compute_decision(message=_msg("5"), channel_data=cd, user_id="1")
    assert isinstance(cd["next_expected"], int)
    assert isinstance(cd["range_lo"], int)
    assert isinstance(cd["range_hi"], int)
    assert cd["range_lo"] <= cd["next_expected"] <= cd["range_hi"]
