"""Confirm one short-lived, explicitly selected reward binding. No grants."""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from time import monotonic

import discord

from services.audit_events import emit_audit_action
from utils.db import roles
from utils.guild_config_accessors import invalidate_xp_threshold_roles
from utils.role_feasibility import evaluate_role
from utils.role_menu_draft import staff_permissions

log = logging.getLogger("bot")


class ReviewDeniedError(ValueError):
    """A safe message for the reviewing administrator."""


@dataclass(frozen=True)
class Review:
    guild_id: int
    actor_id: int
    joined: datetime
    row: dict
    role_id: int
    name: str
    permissions: int


async def inspect_target(
    client: discord.Client,
    guild_id: int,
    actor_id: int,
    row: dict,
    role_id: int,
) -> Review:
    """Fetch a fresh guild so Member permissions use fresh roles and owner."""
    guild = await client.fetch_guild(guild_id)
    if guild.id != guild_id or guild.unavailable or client.user is None:
        raise ReviewDeniedError("I couldn't verify this server.")
    me = await guild.fetch_member(client.user.id)
    actor = await guild.fetch_member(actor_id)
    if (
        actor.id != actor_id
        or me.id != client.user.id
        or actor.guild is not guild
        or me.guild is not guild
        or not actor.guild_permissions.administrator
        or actor.joined_at is None
        or actor.is_timed_out()
    ):
        raise ReviewDeniedError("Only a current server administrator can link a rule.")
    role = next((r for r in guild.roles if r.id == role_id), None)
    if role is None or role.guild is not guild:
        raise ReviewDeniedError(
            "The selected role is gone. Check its ID and choose again."
        )
    verdict = evaluate_role(role, bot_member=me, actor=actor)
    if not verdict.ok:
        raise ReviewDeniedError(verdict.reason)
    if staff_permissions(role):
        raise ReviewDeniedError("Choose a reward role without staff permissions.")
    if row.get("role_id") is not None:
        raise ReviewDeniedError("That rule already has a role ID.")
    return Review(
        guild_id,
        actor_id,
        actor.joined_at,
        dict(row),
        role.id,
        role.name,
        role.permissions.value,
    )


async def confirm(
    client: discord.Client,
    review: Review,
    *,
    guild_id: int,
    actor_id: int,
    deadline: float,
) -> bool:
    """Return audit delivery status. A false result still means committed."""
    if (guild_id, actor_id) != (review.guild_id, review.actor_id):
        raise ReviewDeniedError("Reopen the review in the original server.")
    row = review.row

    async def revalidate() -> None:
        current = await asyncio.wait_for(
            inspect_target(client, guild_id, actor_id, row, review.role_id),
            timeout=5,
        )
        if monotonic() >= deadline:
            raise ReviewDeniedError("This review expired. No link was saved.")
        if current != review:
            raise ReviewDeniedError(
                "The role or your membership changed. Review again."
            )

    await roles.link_reviewed_threshold(
        guild_id,
        row["role_name"],
        days_required=row["days_required"],
        level_required=row["level_required"],
        xp_auto_assign=row["xp_auto_assign"],
        display_name=row["display_name"],
        revision=row["revision"],
        schedule_revision=row["schedule_revision"],
        reviewed_role_id=review.role_id,
        reviewed_role_name=review.name,
        revalidate=revalidate,
    )
    invalidate_xp_threshold_roles(guild_id)
    try:
        return await emit_audit_action(
            mutation_id=str(uuid.uuid4()),
            subsystem="role_automation",
            mutation_type="link_reviewed_threshold",
            target=f"role:{review.role_id}",
            scope="guild",
            guild_id=guild_id,
            prev_value=f"Unlinked rule {row['role_name']}",
            new_value=f"Linked to {review.name} ({review.role_id})",
            actor_id=actor_id,
            actor_type="user",
            occurred_at=datetime.now(tz=timezone.utc),
        )
    except Exception:
        log.exception("Reward rule saved but audit unavailable in guild %s", guild_id)
        return False
