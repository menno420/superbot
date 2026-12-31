"""Shared RPS constants + PvP pending-match registry.

Pulled out of cogs/rps_tournament_cog.py during D4 so the view
classes can be hosted in :mod:`views.rps.*` without circular imports
back into the cog.
"""

from __future__ import annotations

from weakref import WeakValueDictionary

# Coins awarded for a free-play (no-bet) win.
_FREE_WIN: int = 30

# One active match per player in a channel on the single gateway worker.
# Reserve both players synchronously before the first await. The pending
# checkpoint uses only the smaller ID, so a pair key alone is insufficient.
_rps_pvp_pending: WeakValueDictionary[tuple[int, int, int], PendingMatch] = (
    WeakValueDictionary()
)


class PendingMatch:
    def __init__(self, guild: int, channel: int, first: int, second: int):
        self.keys = ((guild, channel, first), (guild, channel, second))

    def acquire(self) -> bool:
        if any(key in _rps_pvp_pending for key in self.keys):
            return False
        for key in self.keys:
            _rps_pvp_pending[key] = self
        return True

    def owns(self) -> bool:
        """Both reservations must still belong to this exact view."""
        return all(_rps_pvp_pending.get(key) is self for key in self.keys)

    def release(self) -> None:
        for key in self.keys:
            if _rps_pvp_pending.get(key) is self:
                del _rps_pvp_pending[key]


# PR G1 — game_state checkpoint subsystem string and payload version.
# Single row per match, keyed at the canonical (smallest) player id so
# the natural game_state UNIQUE constraint is honoured.  Bumping the
# version forces ``cog_load`` to drop incompatible payloads instead of
# trying to resume them with the wrong shape.
RPS_PVP_PENDING_SUBSYSTEM = "rps_pvp_pending"
RPS_PVP_PENDING_VERSION = 1

# P0-1 — escrow subsystem for D1 escrow-at-accept.  One row PER player
# (keyed at each player's own id, not the canonical surrogate) holding
# ``{"bet": stake, "peer": other_id}``: per-player rows let the existing
# ``bet``-keyed recovery (cog_load sweep + the 24 h GC) refund each
# player their own stake without a two-party special case.  Money moves
# only through ``services.game_wager_workflow``.
RPS_PVP_ESCROW_SUBSYSTEM = "rps_pvp_escrow"
RPS_PVP_ESCROW_VERSION = 1


def rps_pvp_canonical_user_id(p1_id: int, p2_id: int) -> int:
    """The user_id used as the natural key for an rps_pvp_pending row.

    Either player's id would do; we pick the smaller of the two so two
    different views (one held by each player) write the same row and
    cooperate via the upsert.
    """
    return min(p1_id, p2_id)
