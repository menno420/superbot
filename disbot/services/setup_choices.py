"""Typed wizard settings owned by command access, moderation and tickets.

Use the existing set_setting draft slots for versioning and replacement.
Only these exact keys have a domain-specific reader and writer.
"""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

import discord

from services.setup_change_plan import ChangeValue

COMMAND = ("command_access", "policy")
TICKET = ("ticket", "configuration")
STAFF = ("moderation", "moderator_role")
NEW_STAFF = "new Staff role"
MODES = {
    "all_channels": "Anywhere on the server",
    "selected_channels": "Only in selected channels",
    "disabled_except_bootstrap": "Off for members, admins only",
}


def handles(op: Any) -> bool:
    key = op.subsystem, op.setting_name
    return op.kind == "set_setting" and key in (COMMAND, TICKET, STAFF)


def command_text(mode: str | None, ids: Any) -> str:
    mode = mode or "all_channels"
    label = MODES.get(mode, "Unknown policy")
    if mode == "selected_channels":
        label += ": " + ", ".join(f"<#{cid}>" for cid in sorted(ids))
    return label


def _commands(raw: str) -> tuple[str, list[int]]:
    mode, ids = json.loads(raw)
    if mode not in MODES or not isinstance(ids, list) or len(ids) > 25:
        raise ValueError("Invalid command access choice")
    if any(type(i) is not int or i <= 0 for i in ids) or bool(ids) != (
        mode == "selected_channels"
    ):
        raise ValueError("Pick valid command channels")
    if len(set(ids)) != len(ids):
        raise ValueError("Choose each channel only once.")
    return mode, ids


def _tickets(raw: str) -> tuple[int, int | None, bool]:
    role, log, create = json.loads(raw)
    if type(role) is not int or role <= 0 or type(create) is not bool:
        raise ValueError("Pick a staff role")
    if log is not None and (type(log) is not int or log <= 0 or create):
        raise ValueError("Invalid transcript destination")
    return role, log, create


def words(op: Any, value: Any) -> str:
    if op.subsystem == COMMAND[0]:
        return command_text(*value)
    if op.subsystem == TICKET[0]:
        enabled, role, log, create = value
        place = (
            "new private #ticket-transcripts"
            if create
            else f"<#{log}>"
            if log
            else "no transcript log"
        )
        staff = f"<@&{role}>" if role else "no staff role"
        return f"{'On' if enabled else 'Off'} · {staff} · {place}"
    return NEW_STAFF if value == NEW_STAFF else f"<@&{value}>" if value else "not set"


async def compare(
    op: Any, guild: Any
) -> tuple[ChangeValue, ChangeValue, bool, str, bool]:
    from services import command_access_service, ticket_service
    from services.settings_resolution import resolve_setting
    from services.setup_capabilities import Action, assess

    blocked = ""
    creates = False
    provenance = None
    current: Any
    proposed: Any
    if op.subsystem == COMMAND[0]:
        mode, ids = _commands(op.value)
        saved = await command_access_service.get_policy_snapshot(guild.id)
        if saved.mode is not None and saved.mode not in MODES:
            raise ValueError("Unknown command policy")
        current = (
            saved.mode or "all_channels",
            sorted(saved.allowed_channels) if saved.mode == "selected_channels" else [],
        )
        proposed = (mode, sorted(ids))
        if any(not isinstance(guild.get_channel(i), discord.TextChannel) for i in ids):
            blocked = "A selected text channel is missing. Choose channels again."
    elif op.subsystem == TICKET[0]:
        role, log, creates = _tickets(op.value)
        cfg = await ticket_service.get_config(guild.id)
        current = (
            bool(cfg and cfg.enabled),
            cfg.staff_role_id if cfg else None,
            cfg.log_channel_id if cfg else None,
            False,
        )
        proposed = (True, role, log, creates)
        blocked = ticket_service.setup_issue(guild, role, log) or ""
        if creates and not assess(Action.CREATE_LOG, guild).available:
            blocked = "Choose a private transcript channel or give me Manage Channels."
        if creates and any(c.name == "ticket-transcripts" for c in guild.text_channels):
            blocked = "A transcript channel already exists. Choose it or another private channel."
    else:
        from core.runtime.guild_resources import resolve_role

        existing = await resolve_setting(guild.id, *STAFF)
        if existing is None or not existing.valid:
            raise ValueError("I couldn't read the current staff role.")
        current = existing.value
        provenance = getattr(existing, "provenance", None)
        proposed = op.value
        creates = proposed == NEW_STAFF
        if not creates:
            if proposed != "":
                target = resolve_role(guild, role_id=proposed)
                if (
                    target is None
                    or target.id == guild.id
                    or target.guild.id != guild.id
                ):
                    blocked = "Choose an existing staff role other than @everyone."
        elif any(r.name.casefold() == "staff" for r in guild.roles):
            blocked = (
                "A Staff role already exists. Pick the right role under Your staff."
            )
        elif not assess(Action.CREATE_ROLE, guild).available:
            blocked = "Choose an existing role or give me Manage Roles."
    return (
        ChangeValue(value=current, provenance=provenance),
        ChangeValue(value=proposed),
        current != proposed,
        blocked,
        creates,
    )


async def _check_access(guild: Any, actor: Any, *, tickets: bool) -> None:
    from core.runtime.permission_checks import member_has_perms_or_owner
    from services import setup_access, setup_session

    if actor.guild.id != guild.id or not setup_access.can_apply_setup(
        actor, await setup_session.resume_session(guild.id)
    ):
        raise PermissionError("Setup access changed")
    if tickets and not member_has_perms_or_owner(actor, manage_guild=True):
        raise PermissionError("Manage Server is required for tickets")


async def _check_created_choice(
    op: Any, guild: Any, actor: Any, previous: ChangeValue
) -> None:
    """Discord creation yields control. Check the concrete target before binding."""
    await _check_access(guild, actor, tickets=op.subsystem == TICKET[0])
    current, _, _, blocked, _ = await compare(op, guild)
    if current != previous or blocked:
        raise ValueError(blocked or "The saved setting changed. Check changes again.")


async def apply_choice(
    op: Any, guild: Any, actor: Any, actor_type: str, label: str
) -> Any:
    from services import command_access_service, ticket_mutation
    from services.role_lifecycle_service import (
        RoleLifecycleRequest,
        RoleLifecycleService,
    )
    from services.setup_operations import SetupOperationResult, _save_setting

    await _check_access(guild, actor, tickets=op.subsystem == TICKET[0])
    current, _, changed, blocked, creates = await compare(op, guild)
    if blocked:
        raise ValueError(blocked)
    if changed:
        if op.subsystem == COMMAND[0]:
            mode, ids = _commands(op.value)
            await command_access_service.set_policy(
                guild_id=guild.id, mode=mode, channel_ids=ids or None, actor_id=actor.id
            )
        elif op.subsystem == TICKET[0]:
            role, log, create = _tickets(op.value)
            if create:
                result = await ticket_mutation.create_log_channel(
                    guild, actor.id, staff_role_id=role, bind=False
                )
                if not result.success or result.channel_id is None:
                    raise ValueError(result.message)
                log = result.channel_id
                await _check_created_choice(
                    replace(op, value=json.dumps([role, log, False])),
                    guild,
                    actor,
                    current,
                )
            saved_ticket = await ticket_mutation.update_config(
                guild.id,
                actor.id,
                enabled=True,
                staff_role_id=role,
                log_channel_id=log,
                clear_log_channel=log is None,
            )
            if not saved_ticket.success:
                raise ValueError(saved_ticket.message)
        else:
            if creates:
                made = await RoleLifecycleService().apply(
                    guild,
                    RoleLifecycleRequest(operation="create", name="Staff"),
                    actor,
                    confirmed=True,
                    actor_type=actor_type,
                )
                if not made.applied or not made.applied[0].target_id:
                    raise ValueError("Could not create Staff. Check Manage Roles.")
                op = replace(op, value=str(made.applied[0].target_id))
                await _check_created_choice(op, guild, actor, current)
            return await _save_setting(op, guild, actor, actor_type, label)
    return SetupOperationResult(status="applied", operation=op, label=label)
