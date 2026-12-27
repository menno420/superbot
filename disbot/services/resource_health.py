"""Resource-health inspector — Phase 9d / Track 2 PR 4.

Pure-read inspector that joins each subsystem's declared
:class:`~core.runtime.subsystem_schema.BindingSpec` with the live
binding row from ``subsystem_bindings`` and the actual Discord
resource (channel / role / category / thread / member) in the guild
cache. The output is a frozen tuple of
:class:`ResourceHealthFinding` records consumed downstream by
:mod:`services.setup_readiness` (Track 2 PR 5) and by the future
repair previews (Track 2 PR 6).

**Read-only.** No DB writes. No Discord resource creation. No
mutation calls. Tests pin both invariants via static AST asserts.

Status codes:

* ``ok``                 — binding present, resolved, kind matches,
                           permissions/hierarchy OK.
* ``not_configured``     — optional binding has no row yet.
* ``missing``            — required binding has no row yet.
* ``unbound``            — row exists with ``target_id IS NULL`` or
                           status ``unresolved``.
* ``stale_binding``      — row's ``target_id`` no longer resolves to
                           a live resource.
* ``wrong_type``         — resolved resource exists but its kind does
                           not match the spec's :class:`BindingKind`.
* ``permission_blocked`` — resource exists but the bot lacks the
                           permissions it needs (view/send/embed for
                           channels; manage for roles).
* ``hierarchy_blocked``  — role exists but sits at or above the
                           bot's top role, so the bot cannot manage
                           it.
* ``unknown``            - binding storage, cache or permission data
                           is unavailable, or the kind is unsupported.

Severity tiers:

* ``info``  — informational only; no operator action required.
* ``warn``  — best-effort issue; the bot may degrade silently.
* ``error`` — blocker for the affected subsystem; fix to restore
              full function.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import discord

from core.runtime.guild_resources import resolve_member, resolve_role
from core.runtime.subsystem_schema import BindingKind, BindingSpec, all_schemas
from services.setup_capabilities import Action, Capability, Status, assess
from utils.db import bindings as bindings_db

logger = logging.getLogger("bot.services.resource_health")

OK = "ok"
NOT_CONFIGURED = "not_configured"
MISSING = "missing"
UNBOUND = "unbound"
STALE_BINDING = "stale_binding"
WRONG_TYPE = "wrong_type"
PERMISSION_BLOCKED = "permission_blocked"
HIERARCHY_BLOCKED = "hierarchy_blocked"
UNKNOWN = "unknown"

STATUS_CODES: frozenset[str] = frozenset(
    {
        OK,
        NOT_CONFIGURED,
        MISSING,
        UNBOUND,
        STALE_BINDING,
        WRONG_TYPE,
        PERMISSION_BLOCKED,
        HIERARCHY_BLOCKED,
        UNKNOWN,
    },
)

SEV_INFO = "info"
SEV_WARN = "warn"
SEV_ERROR = "error"

SEVERITIES: frozenset[str] = frozenset({SEV_INFO, SEV_WARN, SEV_ERROR})


@dataclass(frozen=True)
class ResourceHealthFinding:
    """A single health verdict for one (subsystem, binding) slot."""

    subsystem: str
    binding_name: str
    kind: BindingKind
    status: str
    severity: str
    message: str
    target_id: int | None = None


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


async def inspect(guild: discord.Guild) -> tuple[ResourceHealthFinding, ...]:
    """Return one :class:`ResourceHealthFinding` per declared binding.

    The findings are sorted by ``(subsystem, binding_name)`` so consumers
    get a stable order across calls.
    """
    schemas = all_schemas()
    if not schemas:
        return ()

    rows_by_key = await _load_binding_rows(guild.id)
    staff_roles: list[discord.Role] = []
    if rows_by_key and any(
        is_staff_log(subsystem, name) and row.get("target_id") is not None
        for (subsystem, name), row in rows_by_key.items()
    ):
        from services.server_logging import log_staff_roles

        staff_roles = await log_staff_roles(guild)

    findings: list[ResourceHealthFinding] = []
    for subsystem, schema in sorted(schemas.items()):
        for spec in schema.bindings:
            if rows_by_key is None:
                findings.append(
                    ResourceHealthFinding(
                        subsystem,
                        spec.name,
                        spec.kind,
                        UNKNOWN,
                        SEV_WARN,
                        "Could not read the saved configuration. Check again later.",
                    ),
                )
                continue
            row = rows_by_key.get((subsystem, spec.name))
            findings.append(_inspect_one(guild, subsystem, spec, row, staff_roles))
    return tuple(findings)


def inspect_choice(
    guild: discord.Guild,
    subsystem: str,
    spec: BindingSpec,
    target_id: int,
    staff_roles: Iterable[discord.Role],
) -> ResourceHealthFinding:
    """The verdict for a choice that is not saved yet, such as a prepared change."""
    return _inspect_one(guild, subsystem, spec, {"target_id": target_id}, staff_roles)


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


async def _load_binding_rows(
    guild_id: int,
) -> dict[tuple[str, str], dict[str, Any]] | None:
    """One DB read; key by ``(subsystem, binding_name)``."""
    try:
        rows = await bindings_db.list_for_guild(guild_id)
    except Exception:
        logger.exception(
            "resource_health: bindings_db.list_for_guild failed for guild=%d; "
            "every finding will be marked as unknown.",
            guild_id,
        )
        return None
    return {(r["subsystem"], r["binding_name"]): r for r in rows}


def _inspect_one(
    guild: discord.Guild,
    subsystem: str,
    spec: BindingSpec,
    row: dict[str, Any] | None,
    staff_roles: Iterable[discord.Role],
) -> ResourceHealthFinding:
    """Produce a :class:`ResourceHealthFinding` for one declared slot."""
    # 1. No row → missing (if required) / not_configured (if optional).
    if row is None:
        if spec.required:
            return ResourceHealthFinding(
                subsystem=subsystem,
                binding_name=spec.name,
                kind=spec.kind,
                status=MISSING,
                severity=SEV_ERROR,
                message=(
                    f"required binding {subsystem}.{spec.name} has no row; "
                    "operator must bind it before this subsystem is usable."
                ),
            )
        return ResourceHealthFinding(
            subsystem=subsystem,
            binding_name=spec.name,
            kind=spec.kind,
            status=NOT_CONFIGURED,
            severity=SEV_INFO,
            message=(f"optional binding {subsystem}.{spec.name} is not configured."),
        )

    target_id = row.get("target_id")
    row_status = row.get("status")

    # 2. Row exists but unbound (NULL target_id or status=unresolved).
    if target_id is None or row_status == "unresolved":
        return ResourceHealthFinding(
            subsystem=subsystem,
            binding_name=spec.name,
            kind=spec.kind,
            status=UNBOUND,
            severity=SEV_WARN,
            message=(
                f"binding {subsystem}.{spec.name} exists but points at no "
                "live resource (cleared or never resolved)."
            ),
            target_id=None,
        )

    # A missing cache during startup is not evidence that a resource was deleted.
    if getattr(guild, "unavailable", False) is True:
        return ResourceHealthFinding(
            subsystem,
            spec.name,
            spec.kind,
            UNKNOWN,
            SEV_WARN,
            "Server details are unavailable. Check again after reconnecting.",
            target_id,
        )

    # 3. Resolve the live resource by kind. Per-kind branch.
    if spec.kind is BindingKind.CHANNEL:
        return _inspect_channel(subsystem, spec, target_id, guild, staff_roles)
    if spec.kind is BindingKind.CATEGORY:
        return _inspect_category(subsystem, spec, target_id, guild)
    if spec.kind is BindingKind.ROLE:
        return _inspect_role(subsystem, spec, target_id, guild)
    if spec.kind is BindingKind.THREAD:
        return _inspect_thread(subsystem, spec, target_id, guild)
    if spec.kind is BindingKind.MEMBER:
        return _inspect_member(subsystem, spec, target_id, guild)

    return ResourceHealthFinding(
        subsystem=subsystem,
        binding_name=spec.name,
        kind=spec.kind,
        status=UNKNOWN,
        severity=SEV_WARN,
        message=(
            f"binding kind {spec.kind!r} is not handled by resource_health; "
            "extend the inspector when adding new BindingKind values."
        ),
        target_id=target_id,
    )


# ---------------------------------------------------------------------------
# Per-kind probes (pure, in-memory; no I/O)
# ---------------------------------------------------------------------------


def is_staff_log(subsystem: str, name: str) -> bool:
    """The staff log slots use a private overwrite template even for reuse."""
    return subsystem == "logging" or (subsystem, name) in {
        ("economy", "log_channel"),
        ("moderation", "mod_channel"),
    }


def _checked(
    subsystem: str,
    spec: BindingSpec,
    target_id: int,
    display: str,
    check: Capability,
) -> ResourceHealthFinding:
    if check.available:
        return _ok(subsystem, spec, target_id, display)
    status = {
        Status.UNKNOWN: UNKNOWN,
        Status.HIERARCHY: HIERARCHY_BLOCKED,
    }.get(check.status, PERMISSION_BLOCKED)
    missing = ", ".join(p.replace("_", " ").title() for p in check.missing)
    return ResourceHealthFinding(
        subsystem,
        spec.name,
        spec.kind,
        status,
        SEV_WARN if status == UNKNOWN else SEV_ERROR,
        f"Missing {missing}. {check.reason}" if missing else check.reason,
        target_id,
    )


def _inspect_channel(
    subsystem: str,
    spec: BindingSpec,
    target_id: int,
    guild: discord.Guild,
    staff_roles: Iterable[discord.Role],
) -> ResourceHealthFinding:
    channel = guild.get_channel(target_id)
    if channel is None:
        return _stale(subsystem, spec, target_id)
    if isinstance(channel, discord.TextChannel):
        action = (
            Action.PRIVATE_LOG if is_staff_log(subsystem, spec.name) else Action.EMBED
        )
    elif isinstance(
        channel, (discord.VoiceChannel, discord.StageChannel)
    ) and not is_staff_log(subsystem, spec.name):
        action = Action.VOICE
    else:
        return _wrong_type(subsystem, spec, target_id, channel)
    return _checked(
        subsystem,
        spec,
        target_id,
        f"#{channel.name}",
        assess(action, guild, channel=channel, staff_roles=staff_roles),
    )


def _inspect_category(
    subsystem: str,
    spec: BindingSpec,
    target_id: int,
    guild: discord.Guild,
) -> ResourceHealthFinding:
    category = guild.get_channel(target_id)
    if category is None:
        return _stale(subsystem, spec, target_id)
    if not isinstance(category, discord.CategoryChannel):
        return _wrong_type(subsystem, spec, target_id, category)
    return _checked(
        subsystem,
        spec,
        target_id,
        category.name,
        assess(Action.VIEW, guild, channel=category),
    )


def _inspect_role(
    subsystem: str,
    spec: BindingSpec,
    target_id: int,
    guild: discord.Guild,
) -> ResourceHealthFinding:
    role = resolve_role(guild, role_id=target_id)
    if role is None:
        return _stale(subsystem, spec, target_id)
    return _checked(
        subsystem,
        spec,
        target_id,
        f"@{role.name}",
        assess(Action.MANAGE_ROLE, guild, role=role),
    )


def _inspect_thread(
    subsystem: str,
    spec: BindingSpec,
    target_id: int,
    guild: discord.Guild,
) -> ResourceHealthFinding:
    thread = guild.get_thread(target_id)
    if thread is None:
        return _stale(subsystem, spec, target_id)
    return _checked(
        subsystem,
        spec,
        target_id,
        f"#{thread.name}",
        assess(Action.POST, guild, channel=thread),
    )


def _inspect_member(
    subsystem: str,
    spec: BindingSpec,
    target_id: int,
    guild: discord.Guild,
) -> ResourceHealthFinding:
    member = resolve_member(guild, target_id)
    if member is None:
        return _stale(subsystem, spec, target_id)
    return _ok(subsystem, spec, target_id, str(member))


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _stale(subsystem: str, spec: BindingSpec, target_id: int) -> ResourceHealthFinding:
    return ResourceHealthFinding(
        subsystem=subsystem,
        binding_name=spec.name,
        kind=spec.kind,
        status=STALE_BINDING,
        severity=SEV_ERROR,
        message=(
            f"Cannot see the saved {spec.kind.value} for {subsystem}.{spec.name}. "
            "Recheck access and the server cache before replacing it."
        ),
        target_id=target_id,
    )


def _wrong_type(
    subsystem: str,
    spec: BindingSpec,
    target_id: int,
    resource: Any,
) -> ResourceHealthFinding:
    return ResourceHealthFinding(
        subsystem=subsystem,
        binding_name=spec.name,
        kind=spec.kind,
        status=WRONG_TYPE,
        severity=SEV_ERROR,
        message=(
            f"binding {subsystem}.{spec.name} declares kind={spec.kind.value} "
            f"but target_id={target_id} resolves to {type(resource).__name__}."
        ),
        target_id=target_id,
    )


def _ok(
    subsystem: str,
    spec: BindingSpec,
    target_id: int,
    display: str,
) -> ResourceHealthFinding:
    return ResourceHealthFinding(
        subsystem=subsystem,
        binding_name=spec.name,
        kind=spec.kind,
        status=OK,
        severity=SEV_INFO,
        message=f"binding {subsystem}.{spec.name} resolves to {display}.",
        target_id=target_id,
    )


__all__ = [
    "HIERARCHY_BLOCKED",
    "MISSING",
    "NOT_CONFIGURED",
    "OK",
    "PERMISSION_BLOCKED",
    "ResourceHealthFinding",
    "SEVERITIES",
    "SEV_ERROR",
    "SEV_INFO",
    "SEV_WARN",
    "STALE_BINDING",
    "STATUS_CODES",
    "UNBOUND",
    "UNKNOWN",
    "WRONG_TYPE",
    "inspect",
    "is_staff_log",
]
