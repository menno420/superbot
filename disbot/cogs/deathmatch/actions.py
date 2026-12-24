"""Deathmatch action helpers (PR 6).

Who may duel whom, for every way a duel can start.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord

if TYPE_CHECKING:
    # Type-only — ``Deathmatch`` is used solely to annotate the ``cog``
    # parameter of ``has_existing_duel``; at runtime that helper only reads
    # ``cog.active_duels`` (a dict). Guarding the import behind TYPE_CHECKING
    # removes the module-level ``actions → deathmatch_cog`` runtime edge that
    # closed the actions ↔ deathmatch_cog ↔ deathmatch_panel import cycle.
    from cogs.deathmatch_cog import Deathmatch

# ---------------------------------------------------------------------------
# Duel-key helpers
# ---------------------------------------------------------------------------


def make_duel_key(p1_id: int, p2_id: int) -> tuple[int, int]:
    """Stable duel-key matching the cog's existing
    ``tuple(sorted([author_id, opponent_id]))`` shape.
    """
    a, b = sorted((p1_id, p2_id))
    return (a, b)


def has_existing_duel(
    cog: Deathmatch,
    user_a_id: int,
    user_b_id: int,
) -> str | None:
    """Return an error message if either user is already in any duel,
    else ``None``.

    Mirrors the cog's ``!deathmatch`` body check:
        for existing_key in self.active_duels:
            if author.id in existing_key or opponent.id in existing_key:
                return error
    """
    key = make_duel_key(user_a_id, user_b_id)
    if key in cog.active_duels:
        return "A duel between you and that opponent is already in progress."
    for existing in cog.active_duels:
        if user_a_id in existing or user_b_id in existing:
            return "Either you or the opponent is already in a duel."
    return None


# ---------------------------------------------------------------------------
# PvP challenge check — extracted from the !deathmatch command body
# ---------------------------------------------------------------------------


def can_challenge_human(
    author: discord.Member,
    opponent: discord.Member,
) -> str | None:
    """Validate that ``author`` can challenge ``opponent`` to a PvP
    duel. Returns an error message or ``None`` if the pair is valid.

    The command body at ``cogs/deathmatch_cog.py:271-276`` does the
    same checks. The panel's "Challenge Player" path uses this; the
    panel's "Fight Bot" path bypasses ``opponent.bot`` (that's the
    whole point).
    """
    if opponent.id == author.id:
        return "You cannot challenge yourself!"
    if opponent.bot:
        return "You cannot PvP-challenge a bot — use Fight Bot instead."
    return None
