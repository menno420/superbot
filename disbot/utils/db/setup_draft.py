"""Setup draft operations — DB primitives (Setup Wizard).

Owns the read/write surface for the ``setup_draft_operations`` table
created by migration 035 and extended by migration 045 with
provenance columns (``section_slug``, ``staging_kind``, ``group_id``,
``parent_seq``).  Higher-level callers (:mod:`services.setup_draft`)
wrap these primitives; nothing outside this module + the service
issues raw SQL against the table.

Contract:

* Inserts are upserts on the slot key
  ``(guild_id, op_kind, subsystem, COALESCE(setting_name, ''),
  COALESCE(binding_name, ''))`` — a second draft for the same slot
  supersedes the first within a session.  ``seq`` is bumped to the
  new MAX+1 so the replaced row sorts at the back of the operator's
  draft list (it is logically a new edit, not the old one).
* Reads are ordered by ``seq`` ascending so callers reconstruct the
  operator's edit history in order.
* ``clear`` removes every row for a guild — invoked by Final Review
  on successful apply and by ``setup_session.mark_complete`` /
  ``dismiss``.
* ``replace_recommended_for_section`` is the sole writer of
  ``staging_kind='recommended'``; it performs a transactional
  conflict preflight that refuses to overwrite non-recommended rows.
* ``delete_by_ids`` / ``delete_by_seqs`` remove specific rows by
  stable identity; the recovery path uses these instead of matching
  by label or rendered text.

The per-server transaction lock serializes inserts and preset refreshes.
The upsert uses PostgreSQL's ``ON CONFLICT`` on the slot index. Channel
creation and selection also replace one another within the transaction.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, nullcontext
from datetime import datetime
from typing import Any

from utils.db import pool

logger = logging.getLogger("bot.db.setup_draft")


_KNOWN_OP_KINDS: frozenset[str] = frozenset(
    {
        "bind_channel",
        "bind_role",
        "bind_category",
        "bind_thread",
        "bind_member",
        "clear_binding",
        "set_setting",
        "create_channel",
        "create_role",
        "create_category",
        "add_automation_rule",
        "enable_automation_rule",
        "disable_automation_rule",
        # Per-feature op kinds staged by Setup Wizard sections.  Each is
        # routed by a dedicated dispatch arm in services.setup_operations:
        # _apply_set_cleanup_policy / _apply_set_cog_routing /
        # _apply_set_role_threshold / _apply_create_managed_role.
        #
        # set_role_threshold + create_managed_role landed with migration 059
        # (the former closes a PR11 gap where the roles section's op was
        # wired into the dispatcher but never this gate; the latter is the
        # PR13 role-template create op).  Keep this set, the dispatcher's
        # _KNOWN_KINDS, and the migration-059 CHECK in lockstep — pinned by
        # tests/unit/db/test_setup_draft_op_kind_parity.py.
        "set_cleanup_policy",
        "set_cog_routing",
        "set_role_threshold",
        "create_managed_role",
    },
)


# Valid staging_kind values.  ``None`` (legacy / not-yet-classified)
# is also accepted on the read path and treated as "manual / preserve".
_STAGING_KINDS: frozenset[str] = frozenset(
    {"recommended", "custom", "preset", "manual", "repair"},
)


@asynccontextmanager
async def edit(guild_id: int) -> AsyncIterator[Any]:
    """Serialize a draft edit with the other setup writers for this server."""
    async with pool.transaction() as conn:
        await conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended('setup_draft', $1))",
            guild_id,
        )
        yield conn


async def insert(
    *,
    guild_id: int,
    session_started_at: datetime,
    op_kind: str,
    subsystem: str,
    binding_name: str | None,
    setting_name: str | None,
    target_id: int | None,
    target_name: str | None,
    target_kind: str | None,
    value_raw: str | None,
    resource_mode: str | None,
    resource_name: str | None,
    existing_id: int | None,
    automation_rule_id: int | None,
    automation_rule_name: str | None,
    trigger_kind: str | None,
    action_kind: str | None,
    trigger_config: dict[str, Any] | None,
    action_config: dict[str, Any] | None,
    schedule: str | None,
    timezone: str | None,
    actor_id: int | None,
    label: str,
    metadata: dict[str, Any] | None,
    section_slug: str | None = None,
    staging_kind: str | None = None,
    group_id: str | None = None,
    parent_seq: int | None = None,
    conn: Any = None,
) -> int:
    """Insert or replace a draft op row; return the resulting ``seq``.

    Slot key (``guild_id``, ``op_kind``, ``subsystem``, ``setting_name``,
    ``binding_name``) is unique per guild.  When a row already exists
    for the slot, the existing row is replaced with the new content
    and assigned a fresh ``seq`` (current MAX+1 within the guild) so
    the operator-visible order reflects the latest edit.

    Provenance columns (``section_slug``, ``staging_kind``,
    ``group_id``, ``parent_seq``) come from migration 045 and are all
    nullable for backward compatibility.  ``staging_kind`` must be
    one of :data:`_STAGING_KINDS` or ``None``.  This primitive does
    NOT enforce the "only :func:`replace_recommended_for_section`
    writes ``'recommended'``" rule — the service layer does.  Callers
    that bypass the service to write ``'recommended'`` directly are a
    bug; the rule is enforced in :mod:`services.setup_draft`.

    The CHECK on ``op_kind`` is also enforced at the SQL layer, but
    we validate here for an earlier failure with a friendlier traceback.
    """
    if op_kind not in _KNOWN_OP_KINDS:
        raise ValueError(
            f"op_kind must be one of {sorted(_KNOWN_OP_KINDS)}, got {op_kind!r}",
        )
    if not subsystem:
        raise ValueError("subsystem must be non-empty")
    if not label:
        raise ValueError("label must be non-empty")
    if staging_kind is not None and staging_kind not in _STAGING_KINDS:
        raise ValueError(
            f"staging_kind must be one of {sorted(_STAGING_KINDS)} or None, "
            f"got {staging_kind!r}",
        )

    trigger_json = json.dumps(trigger_config) if trigger_config is not None else None
    action_json = json.dumps(action_config) if action_config is not None else None
    metadata_json = json.dumps(metadata) if metadata is not None else None

    # We allocate seq inside the upsert: COALESCE(MAX(seq), 0) + 1
    # within the same guild.  The unique index ensures only one row
    # per slot survives.
    async with edit(guild_id) if conn is None else nullcontext(conn) as writer:
        # A channel can be created OR chosen. The old index includes op_kind,
        # so remove its opposite in the same transaction as the upsert.
        if binding_name and op_kind in {"bind_channel", "create_channel"}:
            await writer.execute(
                """DELETE FROM setup_draft_operations
                    WHERE guild_id = $1 AND subsystem = $2 AND binding_name = $3
                      AND op_kind = $4""",
                guild_id,
                subsystem,
                binding_name,
                "bind_channel" if op_kind == "create_channel" else "create_channel",
            )
        row = await writer.fetchrow(
            """
        INSERT INTO setup_draft_operations (
            guild_id, session_started_at, seq, op_kind, subsystem,
            binding_name, setting_name, target_id, target_name, target_kind,
            value_raw, resource_mode, resource_name, existing_id,
            automation_rule_id, automation_rule_name, trigger_kind, action_kind,
            trigger_config_json, action_config_json, schedule, timezone,
            actor_id, label, metadata_json,
            section_slug, staging_kind, group_id, parent_seq
        )
        VALUES (
            $1, $2,
            (SELECT COALESCE(MAX(seq), 0) + 1
               FROM setup_draft_operations
              WHERE guild_id = $1),
            $3, $4,
            $5, $6, $7, $8, $9,
            $10, $11, $12, $13,
            $14, $15, $16, $17,
            $18::JSONB, $19::JSONB, $20, $21,
            $22, $23, $24::JSONB,
            $25, $26, $27, $28
        )
        ON CONFLICT (
            guild_id, op_kind, subsystem,
            COALESCE(setting_name, ''),
            COALESCE(binding_name, '')
        ) DO UPDATE SET
            session_started_at   = EXCLUDED.session_started_at,
            seq                  = (SELECT COALESCE(MAX(seq), 0) + 1
                                      FROM setup_draft_operations
                                     WHERE guild_id = EXCLUDED.guild_id),
            target_id            = EXCLUDED.target_id,
            target_name          = EXCLUDED.target_name,
            target_kind          = EXCLUDED.target_kind,
            value_raw            = EXCLUDED.value_raw,
            resource_mode        = EXCLUDED.resource_mode,
            resource_name        = EXCLUDED.resource_name,
            existing_id          = EXCLUDED.existing_id,
            automation_rule_id   = EXCLUDED.automation_rule_id,
            automation_rule_name = EXCLUDED.automation_rule_name,
            trigger_kind         = EXCLUDED.trigger_kind,
            action_kind          = EXCLUDED.action_kind,
            trigger_config_json  = EXCLUDED.trigger_config_json,
            action_config_json   = EXCLUDED.action_config_json,
            schedule             = EXCLUDED.schedule,
            timezone             = EXCLUDED.timezone,
            actor_id             = EXCLUDED.actor_id,
            label                = EXCLUDED.label,
            metadata_json        = EXCLUDED.metadata_json,
            section_slug         = EXCLUDED.section_slug,
            staging_kind         = EXCLUDED.staging_kind,
            group_id             = EXCLUDED.group_id,
            parent_seq           = EXCLUDED.parent_seq,
            created_at           = NOW()
        RETURNING seq
        """,
            guild_id,
            session_started_at,
            op_kind,
            subsystem,
            binding_name,
            setting_name,
            target_id,
            target_name,
            target_kind,
            value_raw,
            resource_mode,
            resource_name,
            existing_id,
            automation_rule_id,
            automation_rule_name,
            trigger_kind,
            action_kind,
            trigger_json,
            action_json,
            schedule,
            timezone,
            actor_id,
            label,
            metadata_json,
            section_slug,
            staging_kind,
            group_id,
            parent_seq,
        )
    return int(row["seq"])


async def list_rows(guild_id: int, *, conn: Any = None) -> list[dict[str, Any]]:
    """Return every draft row for ``guild_id`` ordered by ``seq`` asc.

    Rows include the provenance columns added in migration 045
    (``section_slug``, ``staging_kind``, ``group_id``, ``parent_seq``);
    callers may treat ``staging_kind`` of ``None`` as
    "legacy / manual / preserve".
    """
    rows = await (conn if conn is not None else pool.get()).fetch(
        """
        SELECT id, guild_id, session_started_at, seq, op_kind, subsystem,
               binding_name, setting_name, target_id, target_name, target_kind,
               value_raw, resource_mode, resource_name, existing_id,
               automation_rule_id, automation_rule_name, trigger_kind,
               action_kind, trigger_config_json, action_config_json,
               schedule, timezone, actor_id, label, metadata_json, created_at,
               section_slug, staging_kind, group_id, parent_seq
          FROM setup_draft_operations
         WHERE guild_id = $1
         ORDER BY seq ASC
        """,
        guild_id,
    )
    return [dict(r) for r in rows]


async def list_by_section(
    guild_id: int,
    section_slug: str,
) -> list[dict[str, Any]]:
    """Return draft rows for ``guild_id`` filtered to ``section_slug``,
    ordered by ``seq`` asc.

    Rows with ``section_slug IS NULL`` (legacy / null-provenance) are
    NOT returned by this helper; callers that need them should use
    :func:`list_rows` and filter in Python.
    """
    rows = await pool.get().fetch(
        """
        SELECT id, guild_id, session_started_at, seq, op_kind, subsystem,
               binding_name, setting_name, target_id, target_name, target_kind,
               value_raw, resource_mode, resource_name, existing_id,
               automation_rule_id, automation_rule_name, trigger_kind,
               action_kind, trigger_config_json, action_config_json,
               schedule, timezone, actor_id, label, metadata_json, created_at,
               section_slug, staging_kind, group_id, parent_seq
          FROM setup_draft_operations
         WHERE guild_id = $1
           AND section_slug = $2
         ORDER BY seq ASC
        """,
        guild_id,
        section_slug,
    )
    return [dict(r) for r in rows]


async def delete_by_ids(guild_id: int, ids: list[int], *, conn: Any = None) -> int:
    """Delete draft rows whose ``id`` is in ``ids`` for ``guild_id``.

    Returns the number of rows deleted.  Used by the partial-apply
    recovery view to drop specific rows by stable row identity —
    never by label or rendered text.  No-op when ``ids`` is empty.
    """
    if not ids:
        return 0
    row = await (conn if conn is not None else pool.get()).fetchrow(
        """
        WITH deleted AS (
            DELETE FROM setup_draft_operations
             WHERE guild_id = $1
               AND id = ANY($2::BIGINT[])
             RETURNING 1
        )
        SELECT COUNT(*) AS n FROM deleted
        """,
        guild_id,
        ids,
    )
    return int(row["n"]) if row else 0


async def delete_by_seqs(guild_id: int, seqs: list[int]) -> int:
    """Delete draft rows whose ``seq`` is in ``seqs`` for ``guild_id``.

    Returns the number of rows deleted.  ``seq`` is monotonic per
    guild but not globally unique, so this is a per-guild scope.
    No-op when ``seqs`` is empty.
    """
    if not seqs:
        return 0
    row = await pool.get().fetchrow(
        """
        WITH deleted AS (
            DELETE FROM setup_draft_operations
             WHERE guild_id = $1
               AND seq = ANY($2::INT[])
             RETURNING 1
        )
        SELECT COUNT(*) AS n FROM deleted
        """,
        guild_id,
        seqs,
    )
    return int(row["n"]) if row else 0


async def delete_exact(guild_id: int, ids: list[int], seqs: list[int]) -> int:
    """Delete rows whose ``id`` and ``seq`` both match, pairwise; return the count.

    Staging a slot again keeps the row's ``id`` and gives it a new ``seq``, so
    the pair names one version of a row. A newer version is left alone.
    """
    if not ids:
        return 0
    row = await pool.get().fetchrow(
        """
        WITH deleted AS (
            DELETE FROM setup_draft_operations
             WHERE guild_id = $1
               AND (id, seq) IN (
                   SELECT * FROM unnest($2::BIGINT[], $3::INT[])
               )
             RETURNING 1
        )
        SELECT COUNT(*) AS n FROM deleted
        """,
        guild_id,
        ids,
        seqs,
    )
    return int(row["n"]) if row else 0


async def clear(guild_id: int) -> int:
    """Delete every draft row for ``guild_id``; return the row count.

    Invoked by ``/setup-reset`` and ``setup_session.dismiss``. Final Review
    uses :func:`delete_exact`.  No-op when the guild has no drafts.
    """
    row = await pool.get().fetchrow(
        """
        WITH deleted AS (
            DELETE FROM setup_draft_operations
             WHERE guild_id = $1
             RETURNING 1
        )
        SELECT COUNT(*) AS n FROM deleted
        """,
        guild_id,
    )
    return int(row["n"]) if row else 0


async def count(guild_id: int) -> int:
    """Return the number of drafts pending for ``guild_id``."""
    row = await pool.get().fetchrow(
        "SELECT COUNT(*) AS n FROM setup_draft_operations WHERE guild_id = $1",
        guild_id,
    )
    return int(row["n"]) if row else 0


__all__ = [
    "clear",
    "count",
    "delete_by_ids",
    "delete_by_seqs",
    "delete_exact",
    "insert",
    "list_by_section",
    "list_rows",
]
