"""Game-mode arithmetic for the counting game.

Pure functions, no Discord or DB dependencies — testable in isolation.
"""

from __future__ import annotations

import math
import random

# Where a fresh match starts.  ``reverse`` is a countdown to 0; every
# other mode counts up from 0 (the first expected number is mode-specific).
REVERSE_START = 1000

# Modes that advance a ``sequence_index`` on every accepted count.
SEQUENCE_MODES = ("fibonacci", "squares", "cubes", "factorials", "custom")


def starting_count(mode: str) -> int:
    """The ``current_count`` a fresh (or reset) match of *mode* starts at."""
    return REVERSE_START if mode == "reverse" else 0


def jump_size(channel_data: dict) -> int:
    """The jump N for ``skip`` / ``multiples`` (``multiples`` stores it as
    ``multiple``; legacy ``multiples`` rows carry ``step=1``).
    """
    if channel_data.get("mode") == "multiples" and channel_data.get("multiple"):
        return max(1, int(channel_data["multiple"]))
    return max(1, int(channel_data.get("step", 1) or 1))


def next_prime(after: int) -> int:
    """The smallest prime strictly greater than *after*."""
    candidate = max(2, after + 1)
    while not is_prime(candidate):
        candidate += 1
    return candidate


def calculate_expected_count(
    channel_data: dict,
    current_count: int,
    mode: str,
) -> int | None:
    """Return the next expected count for *channel_data* under *mode*.

    ``custom`` returns ``None`` only for an empty sequence; a finished
    sequence wraps around to its first number.
    """
    if mode == "reverse":
        return current_count - channel_data.get("step", 1)
    if mode in ("skip", "multiples"):
        # Skip counting by N: N, 2N, 3N, …  (``!start_match skip 5`` →
        # 5, 10, 15).  ``multiples N`` is the same game.  A match already
        # in progress (e.g. a legacy 1, 6, 11 channel) keeps its offset and
        # simply continues +N.
        n = jump_size({**channel_data, "mode": mode})
        if current_count < 1:
            return n
        return current_count + n
    if mode == "prime":
        return next_prime(current_count)
    if mode == "random":
        # Use the pre-rolled value so it doesn't change between calls.
        return channel_data.get("next_expected", current_count + 1)
    if mode == "fibonacci":
        a, b = 0, 1
        for _ in range(channel_data.get("sequence_index", 0) + 1):
            a, b = b, a + b
        return a
    if mode == "squares":
        index = channel_data.get("sequence_index", 0) + 1
        return index**2
    if mode == "cubes":
        index = channel_data.get("sequence_index", 0) + 1
        return index**3
    if mode == "factorials":
        index = channel_data.get("sequence_index", 0) + 1
        return math.factorial(index)
    if mode == "custom":
        sequence = channel_data.get("custom_sequence") or []
        if not sequence:
            return None
        index = channel_data.get("sequence_index", 0)
        return sequence[index % len(sequence)]
    # normal — simple step increment.
    return current_count + channel_data.get("step", 1)


def describe_mode(channel_data: dict) -> str:
    """One human line saying what to count, e.g. ``Skip counting by 5 — 5, 10, 15, …``."""
    mode = channel_data.get("mode", "normal")
    if mode in ("skip", "multiples"):
        n = jump_size(channel_data)
        return f"Skip counting by {n} — {n}, {2 * n}, {3 * n}, …"
    if mode == "reverse":
        return f"Countdown from {REVERSE_START} to 0 — {REVERSE_START - 1}, {REVERSE_START - 2}, …"
    if mode == "prime":
        return "Prime numbers only — 2, 3, 5, 7, 11, …"
    if mode == "fibonacci":
        return "Fibonacci — 1, 1, 2, 3, 5, 8, …"
    if mode == "squares":
        return "Square numbers — 1, 4, 9, 16, …"
    if mode == "cubes":
        return "Cube numbers — 1, 8, 27, 64, …"
    if mode == "factorials":
        return "Factorials — 1, 2, 6, 24, 120, …"
    if mode == "random":
        return "Guess the secret number — the bot gives a range and higher/lower hints"
    if mode == "custom":
        seq = channel_data.get("custom_sequence") or []
        shown = ", ".join(str(n) for n in seq[:6]) + (", …" if len(seq) > 6 else "")
        return f"Custom sequence (repeats) — {shown}"
    return "Count up by 1 — 1, 2, 3, …"


def channel_name_for(mode: str, *, jump: int | None = None) -> str:
    """A readable Discord channel name for a new match of *mode*.

    Discord lower-cases text-channel names and turns spaces into hyphens,
    so ``skip counting: 5`` is rendered as ``skip-counting-by-5``; the
    full human description goes in the channel topic instead.
    """
    if mode in ("skip", "multiples"):
        return f"skip-counting-by-{jump or 1}"
    return {
        "normal": "counting",
        "reverse": f"countdown-from-{REVERSE_START}",
        "random": "guess-the-number",
        "prime": "prime-counting",
        "fibonacci": "fibonacci-counting",
        "squares": "square-counting",
        "cubes": "cube-counting",
        "factorials": "factorial-counting",
        "custom": "custom-counting",
    }.get(mode, f"{mode}-counting")


def is_prime(number: int) -> bool:
    """Check whether *number* is prime (positive integers only)."""
    if number < 2:
        return False
    if number == 2:
        return True
    if number % 2 == 0:
        return False
    return all(number % i != 0 for i in range(3, int(number**0.5) + 1, 2))


# ---------------------------------------------------------------------------
# Random mode — "guess the secret number in a shrinking range"
# ---------------------------------------------------------------------------
# The bot rolls a secret target above the current count and announces a wide
# window that contains it.  Each wrong guess halves the window toward the
# target (never below a width of 10); a correct guess advances the count and
# rolls a fresh target + window.  The target sits at a random (non-centred)
# position inside the window so it can't be solved by always guessing the
# midpoint.
_RANDOM_MIN_GAP = 10  # smallest announced range width
_RANDOM_MIN_JUMP = 10  # target is at least this far above the current count
_RANDOM_MAX_JUMP = 60  # ...and at most this far
_RANDOM_MIN_INIT_GAP = 30  # initial window is wide and randomly sized
_RANDOM_MAX_INIT_GAP = 180


def _random_window(target: int, width: int, *, floor: int) -> tuple[int, int]:
    """A window of ``max(width, 10)`` containing *target* at a random
    position, with the low bound never below *floor*.
    """
    width = max(_RANDOM_MIN_GAP, width)
    lo_min = max(floor, target - width)
    lo = random.randint(lo_min, target) if lo_min < target else target
    hi = lo + width
    if hi < target:  # safety — keep the target strictly inside the window
        hi = target
    return lo, hi


def start_random_round(current_count: int) -> tuple[int, int, int]:
    """Roll a fresh secret target above *current_count* plus its initial
    (wide, randomly sized) window.  Returns ``(target, range_lo, range_hi)``.
    """
    target = current_count + random.randint(_RANDOM_MIN_JUMP, _RANDOM_MAX_JUMP)
    width = random.randint(_RANDOM_MIN_INIT_GAP, _RANDOM_MAX_INIT_GAP)
    lo, hi = _random_window(target, width, floor=current_count + 1)
    return target, lo, hi


def narrow_random_range(
    range_lo: int,
    range_hi: int,
    target: int,
) -> tuple[int, int]:
    """Halve the announced window toward *target* after a wrong guess,
    never below a width of 10.  Returns the new ``(range_lo, range_hi)``.
    """
    width = max(_RANDOM_MIN_GAP, (range_hi - range_lo) // 2)
    return _random_window(target, width, floor=0)


def top_counters(
    leaderboard: dict[str, int],
    limit: int = 10,
) -> list[tuple[str, int]]:
    """Rank a channel's leaderboard tally, highest first.

    *leaderboard* is the per-channel ``{user_id: correct-count}`` map that
    ``handler`` increments on every accepted count.  Returns ``(user_id, count)``
    pairs sorted by count descending, with ``user_id`` as a stable tie-break.
    Entries with a non-positive count are dropped (nothing to show).  ``limit <=
    0`` returns the whole ranked list.  Pure — no Discord/DB.
    """
    ranked = sorted(
        ((uid, count) for uid, count in leaderboard.items() if count > 0),
        key=lambda kv: (-kv[1], kv[0]),
    )
    return ranked if limit <= 0 else ranked[:limit]
