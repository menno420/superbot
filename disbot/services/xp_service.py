"""XP service — the single authority for XP awards and level-up events.

Mirrors :mod:`services.economy_service`: the service is the only path
through which production code should grant XP, so every grant goes
through one place that emits the catalogued ``EVT_XP_AWARDED`` and
(when applicable) ``EVT_LEVEL_UP`` events.

Subscribers — panel-refresh, future analytics, possible XP-audit log —
react to these events instead of polling the DB.

Public API
----------
- ``award(guild_id, user_id, amount, *, source, now=None)``
  Atomic XP increment via the existing ``db.add_xp`` upsert + level
  recalculation.  Returns ``XpAward`` (new_xp, new_level, leveled_up).
  Emits ``EVT_XP_AWARDED`` always and ``EVT_LEVEL_UP`` on level boundary
  crossings.

The existing ``db.add_xp`` remains the implementation primitive — the
service wraps it.  ``db.add_xp`` is kept callable directly only for
unit tests and the legacy on_message path in xp_cog; new code should
go through this module.
"""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID, uuid5

import asyncpg

from core.events import bus
from services import score_service
from services.audit_events import emit_audit_action
from utils import db
from utils.cooldowns import check_cooldown

logger = logging.getLogger("bot.xp_service")

EVT_XP_AWARDED = "xp.awarded"
EVT_LEVEL_UP = "xp.level_up"
EVT_XP_RESET = "xp.reset"


@dataclass(frozen=True)
class XpTier:
    """A stable rule identity and the original expected target revision."""

    role_id: int
    threshold_id: int
    level: int
    revision: int


@dataclass(frozen=True)
class XpRules:
    """Trusted configuration, exemptions and bot identity for one award."""

    chain_id: int
    config_revision: int
    actor_id: int
    exempt: bool
    tiers: tuple[XpTier, ...]


@dataclass(frozen=True)
class XpIntake:
    """Opt-in only. No enrollment inference or Discord I/O inside the award.

    The trusted authorizer must spend the exact original event once on this
    connection, authenticate amount, source and generation, and pin the
    configuration revision and exemptions until commit. Return None on doubt.
    The event and its approved snapshot must survive retries unchanged.
    """

    event: UUID
    guild_id: int
    user_id: int
    joined_at: datetime
    enrollment: UUID
    source: str
    authorize: Callable[[asyncpg.Connection, XpIntake, int], Awaitable[XpRules | None]]
    amount: int
    discord_id: int


def _positive(value: int) -> bool:
    return type(value) is int and 0 < value < 2**63


def _check_rules(rules: XpRules, stored: list) -> None:
    if (
        type(rules) is not XpRules
        or not _positive(rules.chain_id)
        or not _positive(rules.config_revision)
        or not _positive(rules.actor_id)
        or type(rules.exempt) is not bool
        or type(rules.tiers) is not tuple
        or len(rules.tiers) > 250
    ):
        raise ValueError("Invalid XP authorization")
    for tier in rules.tiers:
        if (
            type(tier) is not XpTier
            or not _positive(tier.role_id)
            or not _positive(tier.threshold_id)
            or not _positive(tier.level)
            or type(tier.revision) is not int
            or not 0 <= tier.revision < 2**63 - 1
        ):
            raise ValueError("Invalid XP tier")
    if (
        len({t.threshold_id for t in rules.tiers}) != len(rules.tiers)
        or len({t.role_id for t in rules.tiers}) != len(rules.tiers)
        or sorted((t.role_id, t.level) for t in rules.tiers)
        != [tuple(row) for row in stored]
    ):
        raise ValueError("Ambiguous or stale XP rules")


async def _capture_award(
    conn: asyncpg.Connection,
    intake: XpIntake,
    guild_id: int,
    user_id: int,
    source: str,
    amount: int,
    previous: int | None,
    current: int,
) -> None:
    """Pin progression, configuration, exemptions, membership, then targets."""
    from services.role_earned_grants import EarnedCrossing
    from services.role_earned_intake import capture
    from services.role_grant_policy import Kind, Target
    from utils.db import role_grant_enrollment, role_grant_store
    from utils.db.xp import lock_xp_tiers

    if (
        type(intake) is not XpIntake
        or not _positive(guild_id)
        or not _positive(user_id)
        or not _positive(amount)
        or not isinstance(intake.event, UUID)
        or not intake.event.int
        or not isinstance(intake.enrollment, UUID)
        or not intake.enrollment.int
        or intake.guild_id != guild_id
        or intake.user_id != user_id
        or intake.source != source
        or not _positive(intake.amount)
        or intake.amount != amount
        or (source not in ("chat", "command") and not source.startswith("work:"))
        or not await role_grant_enrollment.writable_intake(conn)
    ):
        raise ValueError("Unverified XP producer")
    join = (intake.guild_id, intake.user_id, intake.joined_at)
    if not role_grant_enrollment._join(join):
        raise ValueError("Invalid XP membership")
    stored = await lock_xp_tiers(conn, guild_id)
    rules = await intake.authorize(conn, intake, amount)
    if rules is None:
        raise ValueError("Missing or spent XP authorization")
    _check_rules(rules, stored)
    if not await role_grant_store._lock_member(conn, (*join, intake.enrollment)):
        raise ValueError("Stale XP enrollment")
    if previous is None:
        return
    for tier in sorted(rules.tiers, key=lambda t: t.role_id):
        if previous < tier.level <= current:
            crossing = EarnedCrossing(
                uuid5(intake.event, f"xp:{rules.chain_id}:{tier.threshold_id}"),
                Target(*join, tier.role_id),
                intake.enrollment,
                tier.revision,
                Kind.XP,
                rules.chain_id,
                tier.threshold_id,
                tier.level,
                previous,
                current,
                rules.config_revision,
                rules.actor_id,
            )
            # False denotes a previously witnessed or explicitly denied tier.
            # Missing targets and conflicting event keys abort the transaction.
            await capture(conn, crossing, correction=False, exempt=rules.exempt)


@dataclass(frozen=True)
class XpAward:
    """Result of an XP grant."""

    new_xp: int
    new_level: int
    leveled_up: bool
    delta: int
    source: str
    previous_level: int | None = None
    coordinated: bool = False


@dataclass(frozen=True)
class XpImport:
    """Result of a single bot-to-bot level import."""

    final_xp: int
    final_level: int
    raised: bool
    source: str


@dataclass(frozen=True)
class UserXPRecord:
    """Typed read-only view of an XP row for permission/level checks."""

    xp: int
    level: int
    messages: int


async def get_user_record(
    guild_id: int,
    user_id: int,
) -> UserXPRecord | None:
    """Return the typed XP record for ``user_id`` in ``guild_id``.

    ``utils.db.xp.get_xp`` synthesises an all-zeros dict when no row
    exists. Only an all-zero progression is empty. Work and commands can
    establish real XP before the first chat award.
    """
    row = await db.get_xp(user_id, guild_id)
    messages = int(row.get("messages", 0) or 0)
    xp = int(row.get("xp", 0) or 0)
    level = int(row.get("level", 0) or 0)
    if messages == 0 and xp == 0 and level == 0:
        return None
    return UserXPRecord(xp=xp, level=level, messages=messages)


async def award_message(
    *,
    guild_id: int,
    user_id: int,
    amount: int,
    source: str,
    now: int,
    cooldown: int,
    intake: XpIntake | None = None,
) -> XpAward | None:
    """Decide chat or command eligibility under the same lock as the grant.

    Use the original message check time, so waiting behind another worker
    cannot turn an overlapping message into a later award. The listener
    publishes the committed result after releasing its member turn.
    """
    if source not in ("chat", "command"):
        msg = "Expected a chat or command XP source"
        raise ValueError(msg)
    async with db.transaction() as conn:
        row = await db.get_xp(user_id, guild_id, conn=conn, ensure=True)
        on_cooldown, _ = check_cooldown(row["last_xp"], cooldown, now=now)
        if on_cooldown:
            return None
        return await award(
            guild_id, user_id, amount, source=source, now=now, conn=conn, intake=intake
        )


@asynccontextmanager
async def _award_transaction(
    conn: asyncpg.Connection | None, intake: XpIntake | None
) -> AsyncIterator[asyncpg.Connection]:
    """A rejected coordinated award must roll back even if its caller catches it."""
    if conn is None:
        async with db.transaction() as tx:
            yield tx
    elif intake is None:
        yield conn
    else:
        if not conn.is_in_transaction():
            raise ValueError("Coordinated XP requires an active transaction")
        async with conn.transaction():
            yield conn


async def award(
    guild_id: int,
    user_id: int,
    amount: int,
    *,
    source: str,
    now: int | None = None,
    conn: asyncpg.Connection | None = None,
    intake: XpIntake | None = None,
) -> XpAward:
    """Grant *amount* XP to *user_id* in *guild_id* and emit events.

    Args:
        guild_id: discord guild.
        user_id: target member.
        amount: XP to grant.  Must be > 0.
        source: only "chat" increases Messages. "chat" and "command"
            share the message cooldown. Other awards, including Work and
            staff gifts, leave both fields alone. Preserve historical totals.
        now: optional Unix timestamp for the cooldown column.  Defaults
            to ``int(time.time())``.

        intake: sealed producer authorization for coordinated callers only.
        conn: caller transaction. The caller must run emit_award_events
            after commit when supplying a connection.

    Returns:
        :class:`XpAward` describing the post-award state.

    Raises:
        ValueError: if ``amount <= 0``.
    """
    from services.role_cutover import legacy_blocked, require_xp_route

    correction = source in ("admin:givexp", "admin:modal_grant")
    if intake is not None or (legacy_blocked(guild_id) and not correction):
        require_xp_route(guild_id, intake)
    if amount <= 0:
        msg = f"award amount must be positive, got {amount}"
        raise ValueError(msg)
    ts = now if now is not None else int(time.time())
    count_message = source == "chat"
    # Keep the member row locked until both scorebook entries are durable.
    # A caller such as Work owns its transaction and publishes after commit.
    async with _award_transaction(conn, intake) as tx:
        new_xp, new_level, leveled_up = await db.add_xp(
            user_id,
            guild_id,
            amount,
            ts,
            conn=tx,
            count_message=count_message,
            update_cooldown=count_message or source == "command",
        )
        # Derive the earned boundary from this exact locked increment. A later
        # read could include another award. Repairing a low stored level alone
        # must not make an old threshold count as newly earned.
        previous_level = db.level_progress(new_xp - amount)[0] if leveled_up else None
        if previous_level is not None and previous_level >= new_level:
            leveled_up = False
        if intake is not None:
            await _capture_award(
                tx, intake, guild_id, user_id, source, amount, previous_level, new_level
            )
        # A chat award can straddle a UTC week boundary between writes.
        day = score_service.score_day()
        if not source.startswith("admin:"):  # staff gifts are not an achievement
            await score_service.add(
                guild_id, user_id, score_service.XP, amount, day=day, conn=tx
            )
        if count_message:
            await score_service.add(
                guild_id, user_id, score_service.MESSAGES, day=day, conn=tx
            )

    result = XpAward(
        new_xp,
        new_level,
        leveled_up,
        amount,
        source,
        previous_level=previous_level,
        coordinated=intake is not None,
    )
    if conn is None:
        await emit_award_events(guild_id, user_id, result)
    return result


async def emit_award_events(guild_id: int, user_id: int, result: XpAward) -> None:
    """Publish a committed grant so listeners can read the final balances."""
    await bus.emit(
        EVT_XP_AWARDED,
        guild_id=guild_id,
        user_id=user_id,
        delta=result.delta,
        new_xp=result.new_xp,
        new_level=result.new_level,
        source=result.source,
    )
    if result.leveled_up:
        await bus.emit(
            EVT_LEVEL_UP,
            guild_id=guild_id,
            user_id=user_id,
            new_level=result.new_level,
            source=result.source,
        )


async def import_level(
    guild_id: int,
    user_id: int,
    level: int,
    *,
    source: str,
    now: int | None = None,
) -> XpImport:
    """Set *user_id*'s XP to the migration target for *level* (raise-only).

    The single seam for bot-to-bot XP migration.  Converts a scraped/exported
    *level* into the concrete XP total that reaches it
    (:func:`db.total_xp_for_level`) and writes it via the raise-only
    ``db.set_imported_xp`` primitive, so an import never lowers a member who
    already earned more here and re-running the same import is idempotent.

    Deliberately emits **no** events: unlike :func:`award` it does not fire
    ``EVT_LEVEL_UP`` (a bulk migration must not spam the level-up announce
    channel), and it skips ``EVT_XP_AWARDED`` because an absolute set has no
    meaningful per-message ``delta``.  The batch caller
    (:mod:`services.xp_migration`) records one summary audit action for the
    whole import and optionally syncs level roles.

    Args:
        guild_id: discord guild.
        user_id: target member.
        level: the level the member reached under the other bot.  Must be >= 0.
        source: short label for the import ("import:arcane", ...).
        now: optional Unix timestamp for the ``last_xp`` column on first
            insert.  Defaults to ``int(time.time())``.

    Returns:
        :class:`XpImport` describing the post-import state.

    Raises:
        ValueError: if ``level < 0``.
    """
    if level < 0:
        msg = f"import level must be >= 0, got {level}"
        raise ValueError(msg)
    ts = now if now is not None else int(time.time())
    target_xp = db.total_xp_for_level(level)
    final_xp, final_level, raised = await db.set_imported_xp(
        user_id,
        guild_id,
        target_xp,
        level,
        ts,
    )
    return XpImport(
        final_xp=final_xp,
        final_level=final_level,
        raised=raised,
        source=source,
    )


async def reset(
    guild_id: int,
    user_id: int,
    *,
    source: str,
    actor_id: int | None = None,
    actor_type: str = "system",
) -> None:
    """Clear all XP for *user_id* in *guild_id* and emit ``EVT_XP_RESET``.

    Args:
        guild_id: discord guild.
        user_id: target member whose XP, level and messages go to zero. Coins stay.
        source: short label for the reset ("admin:resetxp",
            "admin:modal_reset", ...).  Surfaces in the event payload
            so subscribers can attribute the action.
        actor_id: optional ID of the admin who triggered the reset.
        actor_type: capability-resolver actor token for the shared audit
            event ("admin" for operator-initiated resets, "system" for
            scripted/automated purges).

    Emits ``EVT_XP_RESET`` after the row is cleared so panel-refresh and
    level-role subscribers can react, then publishes the generic
    ``audit.action_recorded`` event via :func:`emit_audit_action` so an
    XP wipe — a sensitive, operator-initiated mutation — reaches the
    shared audit stream that feeds server logging (it previously did
    not).
    """
    async with db.transaction() as conn:
        await db.clear_xp(user_id, guild_id, conn=conn)
        await score_service.reset_member(
            guild_id,
            user_id,
            score_service.XP,
            score_service.MESSAGES,
            conn=conn,
        )
    await bus.emit(
        EVT_XP_RESET,
        guild_id=guild_id,
        user_id=user_id,
        actor_id=actor_id,
        source=source,
    )
    occurred_at = datetime.now(tz=timezone.utc)
    await emit_audit_action(
        mutation_id=f"xp_reset:{guild_id}:{user_id}:{occurred_at.timestamp()}",
        subsystem="xp",
        mutation_type="reset_xp",
        target=f"member:{user_id}",
        scope="guild",
        guild_id=guild_id,
        prev_value=None,
        new_value=None,
        actor_id=actor_id,
        actor_type=actor_type,
        occurred_at=occurred_at,
    )
