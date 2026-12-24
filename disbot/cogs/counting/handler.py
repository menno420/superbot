"""V/M/A handler for the counting on_message hot path (Phase S2.1 / H-2).

Implements the **Validate / Mutate / Apply** pattern documented in
``docs/architecture.md`` §"Realtime / event-driven systems":

  * :func:`compute_decision` — pure-ish function (state-in,
    decision-out; mutates ``channel_data`` in place).  MUST be called
    under the channel's ``scope_locks.lock_for(...)`` block.
  * :func:`apply_decision` — performs the Discord I/O.  MUST be called
    OUTSIDE the scope_lock so a slow API roundtrip cannot stall
    concurrent messages on the same or other channels.

This split fixes H-2 from the audit: the original
``cogs/counting_cog.py:on_message`` held a cog-wide ``self.lock``
across every Discord ``message.delete`` / ``channel.send`` / ``add_reaction``
call, serialising EVERY counting message in the bot through one
critical section.  After the refactor, the lock holds only for the
in-memory state transition (microseconds) and is released before any
Discord API call.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import discord

from cogs.counting import game_logic
from services import moderation_service
from utils.written_maths import parsing

logger = logging.getLogger("bot.counting.handler")


@dataclass(frozen=True)
class CountingDecision:
    """Side-effects for one counting message.

    Computed under ``scope_locks.lock_for(f"counting:channel:{cid}")``
    and applied OUTSIDE the lock.  ``state_mutated`` tells the caller
    to spawn the persistence task.
    """

    accepted: bool
    delete_message: bool = False
    reply: str | None = None
    add_reaction: str | None = None
    state_mutated: bool = False
    # Seconds before the bot's reply auto-deletes; ``None`` keeps it.
    # Random mode's range hints must persist so players can see the
    # current window between guesses.
    reply_delete_after: int | None = 5


def is_bot_command(bot: Any, content: str | None) -> bool:
    """True when ``content`` invokes a real SuperBot command (``!counting``).

    Re-test 2026-12-21: typing ``!counting`` in the counting channel opened
    the manager *and* was deleted and logged as ``counting.invalid`` — a
    working command recorded as a wrong count. A registered command is never
    a move; unknown ``!words`` still are. Fail-safe: ``False``.
    """
    text = (content or "").strip()
    if not text:
        return False
    try:
        import config

        prefix = config.PREFIX
        if not prefix or not text.startswith(prefix):
            return False
        name = text[len(prefix) :].split(maxsplit=1)
        return bool(name) and bot.get_command(name[0].lower()) is not None
    except Exception:  # noqa: BLE001 — a cue only; never break the game
        return False


def compute_decision(
    *,
    message: discord.Message,
    channel_data: dict[str, Any],
    user_id: str,
) -> CountingDecision:
    """Validate the message, mutate ``channel_data`` in place, return a Decision.

    MUST be called under the channel's scope_lock — ``channel_data`` is
    mutated for success and reset paths.

    The pure-ish shape (state-in / decision-out, no Discord I/O) makes
    the listener unit-testable without a Discord mock harness.
    """
    mode = channel_data.get("mode", "normal")
    taking_turns = channel_data.get("taking_turns", False)
    current_count = channel_data.get("current_count", 0)
    last_user = channel_data.get("last_user")
    reset_on_wrong = channel_data.get("reset_on_wrong_count", False)

    parsed = parsing.parse_message(message.content)
    if parsed is None:
        _log_rejected(message.content, parsed, None)
        return CountingDecision(
            accepted=False,
            delete_message=True,
            reply=(
                f"{message.author.mention}, please send a valid number "
                f"or mathematical expression."
            ),
        )

    if mode == "random":
        return _decide_random(channel_data, parsed, user_id)

    expected = game_logic.calculate_expected_count(channel_data, current_count, mode)
    if expected is None:
        return CountingDecision(
            accepted=False,
            delete_message=True,
            reply="This counting channel has no sequence configured — ask staff to restart it.",
        )

    if parsed != expected:
        _log_rejected(message.content, parsed, expected)
        if reset_on_wrong:
            _reset_channel_data(channel_data, mode)
            return CountingDecision(
                accepted=False,
                delete_message=True,
                reply=(
                    f"{message.author.mention}, incorrect count! "
                    f"The count has been reset."
                ),
                state_mutated=True,
            )
        return CountingDecision(
            accepted=False,
            delete_message=True,
            reply=(
                f"{message.author.mention}, incorrect count! "
                f"The next number should be {expected}."
            ),
        )

    if taking_turns and user_id == last_user:
        return CountingDecision(
            accepted=False,
            delete_message=True,
            reply=f"{message.author.mention}, you cannot count twice in a row!",
        )

    # Success — mutate channel_data in place.
    channel_data["current_count"] = parsed
    channel_data["last_user"] = user_id
    channel_data["last_count_time"] = datetime.now(tz=timezone.utc).timestamp()
    _remember_last_message(channel_data, message, parsed)
    if mode in game_logic.SEQUENCE_MODES:
        index = channel_data.get("sequence_index", 0) + 1
        sequence = channel_data.get("custom_sequence") or []
        if mode == "custom" and sequence:
            index %= len(sequence)  # the sequence repeats
        channel_data["sequence_index"] = index
    leaderboard = channel_data.get("leaderboard", {})
    leaderboard[user_id] = leaderboard.get(user_id, 0) + 1
    channel_data["leaderboard"] = leaderboard

    if mode == "reverse" and parsed <= 0:
        # Countdown finished — celebrate and start a new one (leaderboard kept).
        channel_data["current_count"] = game_logic.starting_count(mode)
        channel_data["last_user"] = None
        return CountingDecision(
            accepted=True,
            add_reaction="🎉",
            state_mutated=True,
            reply=(
                f"🎉 Countdown complete — {message.author.mention} landed **0**! "
                f"Starting again from {game_logic.REVERSE_START}: the next number "
                f"is **{game_logic.REVERSE_START - 1}**."
            ),
            reply_delete_after=None,
        )

    return CountingDecision(
        accepted=True,
        add_reaction="✅",
        state_mutated=True,
    )


def _log_rejected(content: str, parsed: int | None, expected: int | None) -> None:
    """Log the raw text of a rejected count (escaped, truncated) so a symbol
    the parser misreads can be diagnosed from the logs — the message itself
    is deleted, so nothing else keeps it.
    """
    logger.info(
        "counting: rejected %s (parsed=%s, expected=%s)",
        ascii(content[:80]),
        parsed,
        expected,
    )


def _remember_last_message(channel_data: dict[str, Any], message, value: int) -> None:
    """Record the accepted message so an edit/delete of it can be called out."""
    msg_id = getattr(message, "id", None)
    channel_data["last_message_id"] = str(msg_id) if msg_id is not None else None
    channel_data["last_value"] = value


def _reset_channel_data(channel_data: dict[str, Any], mode: str) -> None:
    """Wipe channel_data to the start-of-match state, preserving config.

    Mirrors the inline reset block that lived in the pre-refactor
    listener.  The reset-target for ``current_count`` is mode-specific
    (``game_logic.starting_count``: 1000 for ``reverse``, else 0).
    """
    channel_data["current_count"] = game_logic.starting_count(mode)
    channel_data["sequence_index"] = 0
    channel_data["last_message_id"] = None
    channel_data["last_user"] = None
    channel_data["leaderboard"] = {}
    channel_data["last_count_time"] = datetime.now(tz=timezone.utc).timestamp()


def _decide_random(
    channel_data: dict[str, Any],
    parsed: int,
    user_id: str,
) -> CountingDecision:
    """Decision for ``random`` mode — a guess-the-secret-number game.

    A hidden ``next_expected`` target sits inside an announced
    ``[range_lo, range_hi]`` window.  A correct guess advances the count
    and rolls a fresh target + wide window; a wrong guess halves the
    window toward the target (min width 10) and re-announces it with a
    higher/lower hint.  Wrong guesses do NOT reset the count — players
    keep narrowing until they land it, and their guesses stay in the
    channel as part of play.
    """
    target = channel_data.get("next_expected")
    lo = channel_data.get("range_lo")
    hi = channel_data.get("range_hi")
    if not (isinstance(target, int) and isinstance(lo, int) and isinstance(hi, int)):
        # Legacy / missing state — (re)initialise a round so play continues.
        target, lo, hi = game_logic.start_random_round(
            int(channel_data.get("current_count", 0) or 0),
        )
        channel_data["next_expected"] = target
        channel_data["range_lo"], channel_data["range_hi"] = lo, hi

    if parsed == target:
        channel_data["current_count"] = parsed
        channel_data["last_user"] = user_id
        leaderboard = channel_data.get("leaderboard", {})
        leaderboard[user_id] = leaderboard.get(user_id, 0) + 1
        channel_data["leaderboard"] = leaderboard
        n_target, n_lo, n_hi = game_logic.start_random_round(parsed)
        channel_data["next_expected"] = n_target
        channel_data["range_lo"], channel_data["range_hi"] = n_lo, n_hi
        return CountingDecision(
            accepted=True,
            add_reaction="✅",
            state_mutated=True,
            reply=(
                f"✅ Correct — it was **{parsed}**! "
                f"Next secret number is between **{n_lo}–{n_hi}**."
            ),
            reply_delete_after=None,
        )

    n_lo, n_hi = game_logic.narrow_random_range(lo, hi, target)
    channel_data["range_lo"], channel_data["range_hi"] = n_lo, n_hi
    direction = "Higher" if parsed < target else "Lower"
    # A guess such as 999! is longer than a Discord message may be.
    guess = f"**{parsed}**" if abs(parsed) < 10**20 else "that"
    return CountingDecision(
        accepted=False,
        state_mutated=True,
        reply=f"❌ Not {guess}. {direction} — it's between **{n_lo}–{n_hi}**.",
        reply_delete_after=None,
    )


def tamper_notice(
    channel_data: dict[str, Any],
    *,
    message_id: str,
    kind: str,
    new_content: str | None = None,
) -> str | None:
    """Call out an edit/delete of the LAST accepted count, or return ``None``.

    Without this, a player can edit ``40`` into ``39`` after it was accepted
    and the channel reads as if the count jumped (39 → 42).  Only the most
    recent accepted message is tracked; an edit that keeps the same number
    (typo fix, added text) is ignored.  Clears the tracked id when it fires,
    so the caller must hold the channel's scope_lock and persist on a
    non-``None`` result.
    """
    if not message_id or message_id != channel_data.get("last_message_id"):
        return None
    value = channel_data.get("last_value")
    if kind == "edit":
        if new_content is None or parsing.parse_message(new_content) == value:
            return None
        verb = "edited"
    else:
        verb = "deleted"
    channel_data["last_message_id"] = None
    mode = channel_data.get("mode", "normal")
    user = channel_data.get("last_user")
    who = f"<@{user}>" if user else "Someone"
    line = f"⚠️ {who} {verb} their count of **{value}**."
    if mode == "random":
        return line
    expected = game_logic.calculate_expected_count(
        channel_data,
        channel_data.get("current_count", 0),
        mode,
    )
    return f"{line} The count is still **{value}** — the next number is **{expected}**."


async def apply_decision(
    decision: CountingDecision,
    message: discord.Message,
) -> None:
    """Apply Discord side-effects.  MUST be called OUTSIDE the scope_lock.

    Each Discord call is independently guarded with try/except so a
    single ``Forbidden`` (e.g. missing manage_messages perm) does not
    skip the remaining steps.

    Deletions route through ``moderation_service.auto_delete`` so the
    ``mod_logs`` audit table and ``EVT_MOD_ACTION`` event bus see
    every counting-rule removal — closing the §2.2 gap (CountingCog
    deletes were previously invisible to moderation audit).
    """
    if decision.delete_message:
        await moderation_service.auto_delete(
            message,
            reason=decision.reply or "Invalid count",
            rule="counting.invalid",
        )
    if decision.reply:
        try:
            await message.channel.send(
                decision.reply,
                delete_after=decision.reply_delete_after,
            )
        except discord.Forbidden:
            pass
    if decision.add_reaction:
        try:
            await message.add_reaction(decision.add_reaction)
        except discord.Forbidden:
            pass
