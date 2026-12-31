"""Economy service — the only path through which coin balances mutate.

Addresses CRIT-9 from the platform-hardening plan.  Previously
``economy_cog``, ``blackjack_cog``, ``rps_tournament_cog`` and
``proof_channel_cog`` each mutated ``xp.coins`` directly via
``db.add_coins`` / ``db.set_coins`` — no shared audit trail, no event,
no place to enforce overdraft policy.

Every public function here:

1. Performs the balance write atomically (asyncpg UPDATE with a single
   transaction when more than one row is touched).
2. Inserts an immutable row in ``economy_audit_log`` recording delta,
   actor, and reason.
3. Emits ``EVT_BALANCE_CHANGED`` on the EventBus so subscribers
   (panel-refresh scheduler, future analytics) can react without
   reaching into the DB.

Public API
----------
- ``credit(guild_id, user_id, amount, *, reason, actor_id=None)``
- ``debit(guild_id, user_id, amount, *, reason, actor_id=None,
          allow_overdraft=False)``
- ``transfer(guild_id, from_user, to_user, amount, *, reason,
             actor_id=None)``
- ``bet_and_settle(guild_id, user_id, bet, outcome_delta, *, reason,
                   actor_id=None)``

All amounts are non-negative.  ``debit`` and ``transfer`` raise
:class:`InsufficientFundsError` when the user cannot afford the move
unless ``allow_overdraft=True`` is passed.

Workflow legs (Q-0071)
----------------------
``debit_in_txn`` / ``credit_in_txn`` are the transaction-aware variants
for **domain workflow services** that must commit a coin leg atomically
with a domain-inventory leg (shop purchase, mining market/repair).  They
write balance + audit on the caller's connection and **emit no event** —
the owning workflow emits ``EVT_BALANCE_CHANGED`` after its transaction
commits (the :func:`transfer` precedent).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from core.events import bus
from core.runtime import usage
from services import score_service
from utils import db
from utils.member_turns import one_at_a_time

if TYPE_CHECKING:
    import asyncpg

logger = logging.getLogger("bot.economy_service")

# Event name — also listed in core/events_catalogue.KNOWN_EVENTS.
EVT_BALANCE_CHANGED = "economy.balance_changed"


class InsufficientFundsError(RuntimeError):
    """Raised when a debit/transfer would overdraw a user's balance."""


async def credit(
    guild_id: int,
    user_id: int,
    amount: int,
    *,
    reason: str,
    actor_id: int | None = None,
) -> int:
    """Add *amount* coins to *user_id* in *guild_id*; return new balance.

    *amount* must be > 0.  Use :func:`debit` for negative-direction moves.
    """
    if amount <= 0:
        msg = f"credit amount must be positive, got {amount}"
        raise ValueError(msg)
    async with db.transaction() as conn:
        new_balance = await db.credit_coins(user_id, guild_id, amount, conn=conn)
        await db.insert_economy_audit(
            guild_id, user_id, actor_id, amount, new_balance, reason, conn=conn
        )
    # After commit: a scorebook miss is logged there and must not undo the coins.
    if score_service.is_earned(reason):
        await score_service.add(guild_id, user_id, score_service.COINS, amount)
    usage.committed(guild_id, "economy.credit")
    await bus.emit(
        EVT_BALANCE_CHANGED,
        guild_id=guild_id,
        user_id=user_id,
        delta=amount,
        new_balance=new_balance,
        reason=reason,
    )
    return new_balance


async def debit(
    guild_id: int,
    user_id: int,
    amount: int,
    *,
    reason: str,
    actor_id: int | None = None,
    allow_overdraft: bool = False,
) -> int:
    """Subtract *amount* coins from *user_id*; return new balance.

    *amount* must be > 0.  Raises :class:`InsufficientFundsError` if the
    balance would go negative unless *allow_overdraft* is true (which
    floors at zero, matching the existing ``db.add_coins`` GREATEST(0, …)
    semantics).
    """
    if amount <= 0:
        msg = f"debit amount must be positive, got {amount}"
        raise ValueError(msg)
    async with db.transaction() as conn:
        # One statement decides and takes, so two debits can't spend the same coins.
        taken = await db.try_debit_coins(user_id, guild_id, amount, conn=conn)
        if taken is None:
            if not allow_overdraft:
                current = await db.get_coins(user_id, guild_id, conn=conn)
                raise InsufficientFundsError(
                    f"user={user_id} has {current} coins, needs {amount}",
                )
            taken = await db.credit_coins(user_id, guild_id, -amount, conn=conn)
        new_balance = taken
        await db.insert_economy_audit(
            guild_id, user_id, actor_id, -amount, new_balance, reason, conn=conn
        )
    usage.committed(guild_id, "economy.debit")
    await bus.emit(
        EVT_BALANCE_CHANGED,
        guild_id=guild_id,
        user_id=user_id,
        delta=-amount,
        new_balance=new_balance,
        reason=reason,
    )
    return new_balance


async def debit_in_txn(
    conn: asyncpg.Connection,
    guild_id: int,
    user_id: int,
    amount: int,
    *,
    reason: str,
    actor_id: int | None = None,
) -> int:
    """Debit inside a caller-owned transaction; return the new balance.

    The conditional UPDATE decides affordability and writes in one
    statement (no read-then-write race); :class:`InsufficientFundsError`
    is raised without writing anything when the balance is short — the
    owning workflow's transaction rolls every other leg back with it.
    Emits **no event**: the workflow emits after commit.
    """
    if amount <= 0:
        msg = f"debit amount must be positive, got {amount}"
        raise ValueError(msg)
    new_balance = await db.try_debit_coins(user_id, guild_id, amount, conn=conn)
    if new_balance is None:
        current = await db.get_coins(user_id, guild_id, conn=conn)
        raise InsufficientFundsError(
            f"user={user_id} has {current} coins, needs {amount}",
        )
    await db.insert_economy_audit(
        guild_id,
        user_id,
        actor_id,
        -amount,
        new_balance,
        reason,
        conn=conn,
    )
    return new_balance


async def credit_in_txn(
    conn: asyncpg.Connection,
    guild_id: int,
    user_id: int,
    amount: int,
    *,
    reason: str,
    actor_id: int | None = None,
) -> int:
    """Credit inside a caller-owned transaction; return the new balance.

    Emits **no event**: the owning workflow emits after commit.
    """
    if amount <= 0:
        msg = f"credit amount must be positive, got {amount}"
        raise ValueError(msg)
    new_balance = await db.credit_coins(user_id, guild_id, amount, conn=conn)
    await db.insert_economy_audit(
        guild_id,
        user_id,
        actor_id,
        amount,
        new_balance,
        reason,
        conn=conn,
    )
    if score_service.is_earned(reason):
        await score_service.add(
            guild_id,
            user_id,
            score_service.COINS,
            amount,
            conn=conn,
        )
    return new_balance


async def lock_wallets_in_txn(
    conn: asyncpg.Connection, guild_id: int, *user_ids: int
) -> None:
    """Reserve even absent wallets in member order before locking other funds."""
    for user in sorted(user_ids):
        await db.credit_coins(user, guild_id, 0, conn=conn)


async def transfer(
    guild_id: int,
    from_user: int,
    to_user: int,
    amount: int,
    *,
    reason: str,
    actor_id: int | None = None,
) -> tuple[int, int]:
    """Move *amount* coins from one user to another atomically.

    Returns ``(new_from_balance, new_to_balance)``.  Raises
    :class:`InsufficientFundsError` if *from_user* cannot afford it.

    The two writes run inside one asyncpg transaction so an
    intermediate failure cannot leave the source debited without
    crediting the destination.
    """
    if amount <= 0:
        msg = f"transfer amount must be positive, got {amount}"
        raise ValueError(msg)
    if from_user == to_user:
        msg = "transfer from_user and to_user must differ"
        raise ValueError(msg)
    async with db.transaction() as conn:
        # Both rows in a fixed order: two members who pay each other can't block.
        await lock_wallets_in_txn(conn, guild_id, from_user, to_user)
        new_from = await debit_in_txn(
            conn,
            guild_id,
            from_user,
            amount,
            reason=reason,
            actor_id=actor_id,
        )
        new_to = await db.credit_coins(to_user, guild_id, amount, conn=conn)
        await db.insert_economy_audit(
            guild_id,
            to_user,
            actor_id,
            amount,
            new_to,
            reason,
            conn=conn,
        )

    # Emit outside the transaction — subscribers should not block commit.
    usage.committed(guild_id, "economy.transfer")
    await bus.emit(
        EVT_BALANCE_CHANGED,
        guild_id=guild_id,
        user_id=from_user,
        delta=-amount,
        new_balance=new_from,
        reason=reason,
    )
    await bus.emit(
        EVT_BALANCE_CHANGED,
        guild_id=guild_id,
        user_id=to_user,
        delta=amount,
        new_balance=new_to,
        reason=reason,
    )
    return new_from, new_to


@one_at_a_time
async def bet_and_settle(
    guild_id: int,
    user_id: int,
    bet: int,
    outcome_delta: int,
    *,
    reason: str,
    actor_id: int | None = None,
) -> int:
    """Apply a round's result only while the bet is still held, in one step.

    For a round that is decided at once, so nothing is escrowed.  *bet* is the
    wagered amount (non-negative).  *outcome_delta* is the net change after
    settlement (positive = win; negative = loss, never more than the bet).  The
    audit row records the net delta with the supplied reason.

    The wallet stays locked from the check to the write, so two rounds, or a
    round and a purchase, can't both spend the same coins.

    Returns the new balance.  Raises :class:`InsufficientFundsError` if
    the user cannot afford the bet; nothing moves then.
    """
    if bet < 0 or outcome_delta < -bet:
        msg = f"invalid bet={bet} outcome_delta={outcome_delta}"
        raise ValueError(msg)
    async with db.transaction() as conn:
        await lock_wallets_in_txn(conn, guild_id, user_id)
        current = await db.get_coins(user_id, guild_id, conn=conn)
        if current < bet:
            raise InsufficientFundsError(
                f"user={user_id} has {current} coins, needs {bet}",
            )
        if outcome_delta == 0:  # a tie: nothing moved, nothing to record
            return current
        new_balance = await db.credit_coins(user_id, guild_id, outcome_delta, conn=conn)
        await db.insert_economy_audit(
            guild_id,
            user_id,
            actor_id,
            outcome_delta,
            new_balance,
            reason,
            conn=conn,
        )
        if outcome_delta > 0 and score_service.is_earned(reason):
            await score_service.add(
                guild_id, user_id, score_service.COINS, outcome_delta, conn=conn
            )
    usage.committed(
        guild_id, "economy.debit" if outcome_delta < 0 else "economy.credit"
    )
    await bus.emit(
        EVT_BALANCE_CHANGED,
        guild_id=guild_id,
        user_id=user_id,
        delta=outcome_delta,
        new_balance=new_balance,
        reason=reason,
    )
    return new_balance


async def refund(
    guild_id: int,
    user_id: int,
    amount: int,
    *,
    reason: str,
    actor_id: int | None = None,
) -> int:
    """Return *amount* coins to *user_id* — alias for :func:`credit`.

    Distinct entry point so audit-log readers can filter on
    ``reason LIKE '%:refund:%'`` to recover money-flow events caused
    by graceful shutdowns or interrupted games (e.g. blackjack hand
    cancelled by restart).

    The audit row's reason field captures the original transaction
    context so refunds remain attributable.
    """
    return await credit(
        guild_id=guild_id,
        user_id=user_id,
        amount=amount,
        reason=reason,
        actor_id=actor_id,
    )
