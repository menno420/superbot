"""Binding mutation pipeline.

The canonical write path for ``subsystem_bindings``.  Mirrors the
step contract of :class:`~governance.writes.GovernanceMutationPipeline`:

  1. Input validation       — subsystem declared, binding declared,
                              kind matches the declared ``BindingSpec``
  2. Authority validation   — capability-native (ADR-005 A1): the actor
                              must hold ``BindingSpec.capability_required``
  3. Target validation      — dispatch via
                              :func:`core.runtime.bindings.validate_binding_target`
                              (resource kinds vs MEMBER kind)
  4. Read old value         — for the audit row
  5. DB write + audit       — single transaction via
                              :mod:`utils.db.bindings`
  6. Event emission         — companion ``audit.action_recorded`` +
                              EVT_BINDING_CHANGED, both best-effort

Binding reads (:func:`core.runtime.bindings.get_binding` →
:func:`utils.db.bindings.get_one`) hit the DB on every call, but some
*derived* config caches fold a binding in — the XP config accessor caches
``xp.announce_channel``.  :func:`_invalidate_derived_caches` drops
those after every commit; add a branch there when another cache starts
reading a binding.

If event emission raises **after** a successful DB commit, the error
is logged but not re-raised; the DB state is correct and the next
event consumer will reconcile on its next read (mirrors
:class:`GovernanceMutationPipeline`'s best-effort emission contract).

Boundary notes (source-verified):

  * Setup-wizard binding drafts apply through this pipeline —
    :mod:`services.setup_operations` routes every ``bind_*`` op-kind
    to :meth:`BindingMutationPipeline.set_binding`.
  * Resource provisioning (channel/role creation) is owned by
    :class:`services.resource_provisioning.ResourceProvisioningPipeline`,
    which composes ``set_binding`` to bind what it creates.
  * No permission-aware target validation yet —
    :func:`core.resources.discovery.validate_resource_permissions`
    is still NotImplementedError.
  * Authority is capability-native (ADR-005 A1): resolved via
    :func:`governance.capability.actor_holds_capability` against
    ``BindingSpec.capability_required`` (empty resolves to the admin floor).

Actor model (parity with :class:`services.settings_mutation.SettingsMutationPipeline`):

  * ``actor_type='user'`` / ``'moderator'`` / ``'admin'`` — a Discord
    member initiated the write; ``actor`` is that member and the
    capability check applies.
  * ``actor_type='system'`` / ``'backfill'`` — a scripted / lifecycle
    write (e.g. the economy-log auto-provision on guild join).  ``actor``
    may be ``None`` and the capability check is bypassed inside
    :func:`governance.capability.actor_holds_capability` (it short-circuits
    on the actor_type).  Because ``binding_audit_log.actor_id`` is
    ``NOT NULL`` (unlike ``settings_mutation_audit``, which permits NULL),
    a system write records the bot's own id (``guild.me.id``) as the
    audit ``actor_id`` — ``actor_type`` is the real discriminator.  This
    is what lets a Discord-resource pointer be set by an automatic path
    *and* still live in the binding lane (the P0-3 pointer-lane
    convergence: a pointer has one canonical binding owner, no parallel
    scalar).
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

import discord

from core.resources.status import ResourceStatus
from core.runtime.bindings import BindingValue, get_binding, validate_binding_target
from core.runtime.subsystem_schema import (
    BindingKind,
    BindingSpec,
    SubsystemSchema,
    get_schema,
)
from services.audit_events import emit_audit_action
from utils.db import bindings as bindings_db
from utils.subsystem_registry import SUBSYSTEMS

logger = logging.getLogger("bot.services.binding_mutation")

# ---------------------------------------------------------------------------
# Canonical event name + result type
# ---------------------------------------------------------------------------

EVT_BINDING_CHANGED = "bindings.changed"

# Recognized actor types.  ``binding_audit_log`` (migration 022) carries
# no CHECK on ``actor_type`` and its docstring anticipates
# ``'user'`` / ``'system'`` / ``'backfill'``; we mirror the
# ``settings_mutation`` set so the pipeline rejects a typo'd actor type
# rather than writing an unrecognised discriminator.  ``setup_delegate``
# (Q-0098) is the delegated-Setup apply actor — minted only by
# services.setup_operations.apply_operations; this table needs no migration
# because it has no DB CHECK.
_ALLOWED_ACTOR_TYPES: frozenset[str] = frozenset(
    {"user", "moderator", "admin", "system", "backfill", "setup_delegate"},
)


class BindingMutationError(Exception):
    """Base class for failures from :class:`BindingMutationPipeline`."""


class BindingAlreadyChosenError(BindingMutationError):
    """An automatic first choice lost to a saved decision, including a clear."""


class InvalidBindingActorTypeError(BindingMutationError):
    """Raised when ``actor_type`` is not in :data:`_ALLOWED_ACTOR_TYPES`."""


class UnknownSubsystemError(BindingMutationError):
    """Raised when the mutation targets a subsystem not in SUBSYSTEMS."""


class UndeclaredBindingError(BindingMutationError):
    """Raised when the binding_name is not declared in the SubsystemSchema."""


class BindingKindMismatchError(BindingMutationError):
    """Raised when the declared kind disagrees with the caller's kind."""


class UnauthorizedBindingMutationError(BindingMutationError):
    """Raised when the calling member does not hold sufficient authority."""


@dataclass(frozen=True)
class BindingMutationResult:
    """Outcome of a successful (or partially successful) mutation."""

    mutation_id: str
    guild_id: int
    subsystem: str
    binding_name: str
    old_target_id: int | None
    new_target_id: int | None
    old_status: ResourceStatus
    new_status: ResourceStatus
    committed_at: datetime
    event_emitted: bool


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------


class BindingMutationPipeline:
    """Centralized orchestration for ``subsystem_bindings`` writes.

    Instances are stateless — create one per mutation request.  Two
    public methods:

    * :meth:`set_binding` — bind a target to a slot (or rebind).
    * :meth:`clear_binding` — clear an existing binding back to
      ``UNRESOLVED``.

    Both methods follow the same 6-step contract documented in the
    module docstring.  Callers MUST NOT touch
    :mod:`utils.db.bindings`'s mutation primitives directly; the
    pipeline is the only legitimate writer.
    """

    def __init__(self) -> None:
        # No instance state.
        pass

    # ------------------------------------------------------------------
    # Public surface
    # ------------------------------------------------------------------

    async def set_binding(
        self,
        guild: discord.Guild,
        subsystem: str,
        binding_name: str,
        kind: BindingKind,
        target_id: int,
        actor: discord.Member | discord.User | None,
        *,
        actor_type: str = "user",
        only_if_absent: bool = False,
        only_if_empty: bool = False,
    ) -> BindingMutationResult:
        """Bind ``target_id`` to ``(subsystem, binding_name)``.

        ``actor_type`` defaults to ``'user'`` (member-initiated; the
        capability check applies).  ``'system'`` / ``'backfill'`` writes
        pass ``actor=None`` and bypass the capability check (see the
        module "Actor model" note) — used by lifecycle paths such as the
        economy-log auto-provision on guild join.

        Raises:
            BindingAlreadyChosenError: the slot no longer meets the requested absence or empty-channel condition.
            UnknownSubsystemError: ``subsystem`` not in SUBSYSTEMS.
            UndeclaredBindingError: schema does not declare ``binding_name``.
            BindingKindMismatchError: declared kind disagrees with ``kind``.
            InvalidBindingActorTypeError: ``actor_type`` not recognised.
            UnauthorizedBindingMutationError: actor below the authority floor.
        """
        self._validate_actor_type(actor_type)
        spec = self._resolve_spec(subsystem, binding_name, kind)
        await self._validate_authority(spec, guild, actor, actor_type)

        new_status = await validate_binding_target(guild, kind, target_id)
        old = await get_binding(guild.id, subsystem, binding_name)
        return await self._commit(
            guild=guild,
            subsystem=subsystem,
            binding_name=spec.name,
            kind=kind,
            new_target_id=target_id,
            new_status=new_status,
            old=old,
            actor=actor,
            actor_type=actor_type,
            only_if_absent=only_if_absent,
            only_if_empty=only_if_empty,
        )

    async def clear_binding(
        self,
        guild: discord.Guild,
        subsystem: str,
        binding_name: str,
        kind: BindingKind,
        actor: discord.Member | discord.User | None,
        *,
        actor_type: str = "user",
    ) -> BindingMutationResult:
        """Clear the binding at ``(subsystem, binding_name)``.

        The slot row remains so the schema-declared binding stays
        discoverable; ``target_id`` is set to NULL and ``status`` to
        ``unresolved``.  ``actor_type`` follows the same model as
        :meth:`set_binding`.
        """
        self._validate_actor_type(actor_type)
        spec = self._resolve_spec(subsystem, binding_name, kind)
        await self._validate_authority(spec, guild, actor, actor_type)

        actor_id = self._resolve_actor_id(actor, guild)
        old = await get_binding(guild.id, subsystem, binding_name)
        # Clearing before the first automatic pickup must also survive a restart.
        if (
            old.target_id is None
            and old.last_updated_at is None
            and (subsystem, binding_name) != ("economy", "log_channel")
        ):
            # Nothing to clear; treat as a no-op success rather than
            # raise — clearing an already-unbound slot is idempotent.
            return BindingMutationResult(
                mutation_id=str(uuid.uuid4()),
                guild_id=guild.id,
                subsystem=subsystem,
                binding_name=binding_name,
                old_target_id=None,
                new_target_id=None,
                old_status=ResourceStatus.UNRESOLVED,
                new_status=ResourceStatus.UNRESOLVED,
                committed_at=_now_utc(),
                event_emitted=False,
            )

        mutation_id = str(uuid.uuid4())
        try:
            await bindings_db.clear_with_audit(
                kind=kind.value,
                guild_id=guild.id,
                subsystem=subsystem,
                binding_name=binding_name,
                actor_id=actor_id,
                actor_type=actor_type,
                mutation_id=mutation_id,
                old_target_id=old.target_id,
                old_status=old.status.value,
            )
        except Exception:
            logger.exception(
                "BindingMutationPipeline.clear_binding: DB transaction "
                "failed for (guild=%d, subsystem=%r, binding=%r); "
                "no event emission.",
                guild.id,
                subsystem,
                binding_name,
            )
            raise

        _invalidate_derived_caches(guild.id, subsystem)
        committed_at = _now_utc()
        # Phase 9c.2: companion ``audit.action_recorded`` event via the
        # shared publisher. Best-effort; failure is logged inside the
        # helper, not propagated.
        await emit_audit_action(
            mutation_id=mutation_id,
            subsystem=subsystem,
            mutation_type="clear_binding",
            target=f"binding:{subsystem}.{binding_name}",
            scope="guild",
            guild_id=guild.id,
            prev_value=str(old.target_id) if old.target_id is not None else None,
            new_value=None,
            actor_id=actor_id,
            actor_type=actor_type,
            occurred_at=committed_at,
        )
        event_emitted = await self._emit_event(
            mutation_id=mutation_id,
            guild_id=guild.id,
            subsystem=subsystem,
            binding_name=binding_name,
            old_target_id=old.target_id,
            new_target_id=None,
            old_status=old.status.value,
            new_status=ResourceStatus.UNRESOLVED.value,
            committed_at=committed_at,
        )
        return BindingMutationResult(
            mutation_id=mutation_id,
            guild_id=guild.id,
            subsystem=subsystem,
            binding_name=binding_name,
            old_target_id=old.target_id,
            new_target_id=None,
            old_status=old.status,
            new_status=ResourceStatus.UNRESOLVED,
            committed_at=committed_at,
            event_emitted=event_emitted,
        )

    # ------------------------------------------------------------------
    # Step helpers
    # ------------------------------------------------------------------

    def _resolve_spec(
        self,
        subsystem: str,
        binding_name: str,
        kind: BindingKind,
    ) -> BindingSpec:
        """Steps 1: subsystem declared, binding declared, kind matches."""
        if subsystem not in SUBSYSTEMS:
            msg = (
                f"unknown subsystem {subsystem!r}; "
                f"not in utils.subsystem_registry.SUBSYSTEMS"
            )
            raise UnknownSubsystemError(msg)

        schema: SubsystemSchema | None = get_schema(subsystem)
        if schema is None:
            msg = (
                f"subsystem {subsystem!r} has no registered SubsystemSchema; "
                f"register one in the cog's cog_load() before binding"
            )
            raise UndeclaredBindingError(msg)

        for spec in schema.bindings:
            if spec.name == binding_name:
                if spec.kind != kind:
                    msg = (
                        f"binding {subsystem!r}/{binding_name!r} declared "
                        f"kind={spec.kind!r} but caller supplied kind={kind!r}"
                    )
                    raise BindingKindMismatchError(msg)
                return spec

        msg = (
            f"binding {binding_name!r} not declared in SubsystemSchema "
            f"for {subsystem!r}; declared bindings: "
            f"{[s.name for s in schema.bindings]}"
        )
        raise UndeclaredBindingError(msg)

    def _validate_actor_type(self, actor_type: str) -> None:
        """Reject an unrecognised ``actor_type`` before any write."""
        if actor_type not in _ALLOWED_ACTOR_TYPES:
            raise InvalidBindingActorTypeError(
                f"actor_type={actor_type!r} not in {sorted(_ALLOWED_ACTOR_TYPES)}",
            )

    @staticmethod
    def _resolve_actor_id(
        actor: discord.Member | discord.User | None,
        guild: discord.Guild,
    ) -> int:
        """Audit ``actor_id`` for the write.

        ``binding_audit_log.actor_id`` is ``NOT NULL`` (migration 022), so a
        system write (``actor=None``) records the bot's own id — the
        automatic actor — and relies on ``actor_type`` as the discriminator.
        """
        if actor is not None:
            return actor.id
        me = guild.me
        return me.id if me is not None else 0

    async def _validate_authority(
        self,
        spec: BindingSpec,
        guild: discord.Guild,
        actor: discord.Member | discord.User | None,
        actor_type: str,
    ) -> None:
        """Step 2: capability-native authority (ADR-005 A1).

        The actor must hold ``spec.capability_required``; an empty capability
        resolves to the administrator floor.  ``actor_type='system'`` /
        ``'backfill'`` bypass the check inside
        :func:`governance.capability.actor_holds_capability` (it short-circuits
        on the actor_type, as the settings pipeline relies on).  Resolution
        (and any per-guild revoke overlay) lives in that module.
        """
        from governance.capability import actor_holds_capability

        decision = await actor_holds_capability(
            actor,
            guild,
            spec.capability_required,
            actor_type=actor_type,
        )
        if not decision.allowed:
            raise UnauthorizedBindingMutationError(decision.reason)

    async def _commit(
        self,
        *,
        guild: discord.Guild,
        subsystem: str,
        binding_name: str,
        kind: BindingKind,
        new_target_id: int,
        new_status: ResourceStatus,
        old: BindingValue,
        actor: discord.Member | discord.User | None,
        actor_type: str,
        only_if_absent: bool,
        only_if_empty: bool = False,
    ) -> BindingMutationResult:
        """Steps 5-6: write+audit, then best-effort emission.

        The old value (step 4) is read by the public methods and passed
        in via ``old``.
        """
        actor_id = self._resolve_actor_id(actor, guild)
        mutation_id = str(uuid.uuid4())
        try:
            written = await bindings_db.upsert_with_audit(
                only_if_absent=only_if_absent,
                only_if_empty=only_if_empty,
                guild_id=guild.id,
                subsystem=subsystem,
                binding_name=binding_name,
                kind=kind.value,
                target_id=new_target_id,
                status=new_status.value,
                actor_id=actor_id,
                actor_type=actor_type,
                mutation_id=mutation_id,
                old_target_id=old.target_id,
                old_status=old.status.value,
            )
        except Exception:
            logger.exception(
                "BindingMutationPipeline._commit: DB transaction "
                "failed for (guild=%d, subsystem=%r, binding=%r); "
                "no event emission.",
                guild.id,
                subsystem,
                binding_name,
            )
            raise

        if (only_if_absent or only_if_empty) and not written:
            raise BindingAlreadyChosenError

        _invalidate_derived_caches(guild.id, subsystem)
        committed_at = _now_utc()
        # Phase 9c.2: companion ``audit.action_recorded`` event via the
        # shared publisher. Best-effort; failure is logged inside the
        # helper, not propagated.
        await emit_audit_action(
            mutation_id=mutation_id,
            subsystem=subsystem,
            mutation_type="upsert_binding",
            target=f"binding:{subsystem}.{binding_name}",
            scope="guild",
            guild_id=guild.id,
            prev_value=str(old.target_id) if old.target_id is not None else None,
            new_value=str(new_target_id),
            actor_id=actor_id,
            actor_type=actor_type,
            occurred_at=committed_at,
        )
        event_emitted = await self._emit_event(
            mutation_id=mutation_id,
            guild_id=guild.id,
            subsystem=subsystem,
            binding_name=binding_name,
            old_target_id=old.target_id,
            new_target_id=new_target_id,
            old_status=old.status.value,
            new_status=new_status.value,
            committed_at=committed_at,
        )
        return BindingMutationResult(
            mutation_id=mutation_id,
            guild_id=guild.id,
            subsystem=subsystem,
            binding_name=binding_name,
            old_target_id=old.target_id,
            new_target_id=new_target_id,
            old_status=old.status,
            new_status=new_status,
            committed_at=committed_at,
            event_emitted=event_emitted,
        )

    async def _emit_event(
        self,
        *,
        mutation_id: str,
        guild_id: int,
        subsystem: str,
        binding_name: str,
        old_target_id: int | None,
        new_target_id: int | None,
        old_status: str,
        new_status: str,
        committed_at: datetime,
    ) -> bool:
        """Step 6: best-effort EVT_BINDING_CHANGED emission.

        Returns ``True`` if the event was emitted successfully; ``False``
        if emission raised.  Emission failures after a successful DB
        commit are logged and swallowed — the DB state is correct, and
        subscribers reconcile on their next read (mirrors
        :class:`GovernanceMutationPipeline`'s best-effort contract).
        """
        from core.events import bus

        try:
            await bus.emit(
                EVT_BINDING_CHANGED,
                mutation_id=mutation_id,
                guild_id=guild_id,
                subsystem=subsystem,
                binding_name=binding_name,
                old_target_id=old_target_id,
                new_target_id=new_target_id,
                old_status=old_status,
                new_status=new_status,
                occurred_at=committed_at.isoformat(),
            )
        except Exception:
            logger.exception(
                "BindingMutationPipeline._emit_event: emission failed for "
                "mutation_id=%s; DB state is correct, event lost.",
                mutation_id,
            )
            return False
        return True


def _invalidate_derived_caches(guild_id: int, subsystem: str) -> None:
    """Drop config caches that fold a binding in, after a committed write."""
    if subsystem == "xp":
        from utils.guild_config_accessors import invalidate_xp_config

        invalidate_xp_config(guild_id)


def _now_utc() -> datetime:
    """Return a tz-aware "now" — INV-N forbids bare datetime.utcnow."""
    return datetime.now(timezone.utc)


__all__ = [
    "EVT_BINDING_CHANGED",
    "BindingAlreadyChosenError",
    "BindingKindMismatchError",
    "BindingMutationError",
    "BindingMutationPipeline",
    "BindingMutationResult",
    "InvalidBindingActorTypeError",
    "UnauthorizedBindingMutationError",
    "UndeclaredBindingError",
    "UnknownSubsystemError",
]
