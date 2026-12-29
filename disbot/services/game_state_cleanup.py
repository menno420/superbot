"""Stale game-state cleanup provider (RC-7).

Owns the ADR-002 refund-on-abandon semantics that used to live inline in
``core.runtime.session_gc._sweep_stale_game_state``.  Registered with
``core.runtime.cleanup_registry`` (via :func:`install`, called once from
``bot1`` at startup) so the GC scheduler can reclaim stale ``game_state`` rows
— and refund any staked coins — without ``session_gc`` importing the economy or
game-state services.

Layer: ``services`` — may import ``core`` and sibling services.
"""

from __future__ import annotations

import logging

from core.runtime.cleanup_registry import CleanupResult, register
from services import game_state_service, game_wager_workflow

# Logged under the GC logger so operator log filters / alerts on the existing
# "game_state GC refund" lines keep working unchanged — RC-7 preserves the
# observable refund behaviour, only its ownership moves.
logger = logging.getLogger("bot.runtime.gc")

PROVIDER_NAME = "game_state"


async def sweep_stale_game_state() -> CleanupResult:
    """Refund staked coins on every stale game_state row, then delete it.

    Returns ``CleanupResult(removed, refunded)``.

    A stale row is one older than ``game_state_service.GAME_STATE_TTL_HOURS``
    (24 h by default).  In production this is rare: the cog should call
    ``clear`` on natural game completion, so only crashes / forced
    cog_unloads leave rows behind.

    A failed refund rolls back the deletion. The next sweep can retry.
    Display-only checkpoints are removed without paying a second stake.
    """
    try:
        stale = await game_state_service.list_stale()
    except Exception as exc:
        logger.error("game_state stale-list failed: %s", exc, exc_info=True)
        return CleanupResult()
    rows_removed = 0
    refunds_issued = 0
    for row in stale:
        try:
            amount = await game_wager_workflow.recover_checkpoint(
                row,
                row["subsystem"],
                reason=f"game_state:gc:{row['subsystem']}",
            )
            if amount is not None:
                rows_removed += 1
                refunds_issued += int(amount > 0)
        except Exception as exc:
            logger.warning(
                "game_state GC refund failed for id=%s subsystem=%r: %s",
                row["id"],
                row["subsystem"],
                exc,
            )
    return CleanupResult(removed=rows_removed, refunded=refunds_issued)


def install() -> None:
    """Register this provider with the cleanup registry.

    Called once from ``bot1`` startup, before ``session_gc.start()``.  Idempotent
    (re-install overwrites the same name).
    """
    register(PROVIDER_NAME, sweep_stale_game_state)
