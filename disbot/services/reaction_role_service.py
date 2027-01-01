"""Reaction-role config writes — the audited mutation seam.

Closes a long-standing finding (``audits/general-feature-layer-analysis``): the
role cog wrote reaction-role bindings straight to ``utils.db.roles`` with no
audit trail, unlike every other role mutation (time/XP thresholds, exemptions,
lifecycle) which routes through an audited service. This module is now the
sanctioned write path for emoji reaction-role bindings — it persists via the DB
layer and emits ``audit.action_recorded``, so reaction-role config changes show
up in the same audit/``server_logging`` stream as the rest of the role hub.

Scope: the emoji *config* writes (bind/unbind an emoji → role) are audited.
The emoji member self-assign path (adding/removing the role when someone reacts)
is a Discord mutation, not a DB write, and stays in the cog listener for now;
PR 3 layers the unique/verify modes onto the read seam here.

PR 2 adds the role-**menu** surface on top of ``utils.db.role_menus``: the
audited menu config writes (``create_menu`` / ``update_menu`` / ``delete_menu``)
and the server-side member assignment (``toggle_role`` for the button surface,
``apply_selection`` for the dropdown) with ``unique`` / ``verify`` / ``max_roles``
enforcement. Menu config changes are audited; member self-assignment is not
(high-volume + opt-in per plan §9 — the PR 5 pickup analytics cover usage).

Cycle discipline mirrors the rest of ``services``: cross-package ``services.*``
imports are function-local; top-level imports are limited to stdlib + ``utils``.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone

import discord
from aiohttp import ClientError

from utils import db, role_feasibility
from utils.db import pool
from utils.db import role_menus as menus_db
from utils.member_turns import one_at_a_time

logger = logging.getLogger("bot.services.reaction_role")


async def bind_emoji(
    guild_id: int,
    message_id: int,
    emoji: str,
    role_id: int,
    *,
    actor_id: int | None,
) -> None:
    """Bind an emoji on a message to a role (audited).

    Upserts the ``reaction_roles`` row and emits ``audit.action_recorded`` so
    the operator action is traceable.
    """
    await db.add_reaction_role(guild_id, message_id, emoji, role_id)
    await _emit(
        guild_id,
        mutation_type="set_reaction_role",
        role_id=role_id,
        prev_value=None,
        new_value=f"message={message_id},emoji={emoji}",
        actor_id=actor_id,
    )


async def unbind_emoji(
    guild_id: int,
    message_id: int,
    emoji: str,
    *,
    actor_id: int | None,
    actor_type: str = "admin",
    expected_role_id: int | None = None,
) -> bool:
    """Remove an emoji → role binding from a message (audited).

    ``actor_type`` defaults to ``"admin"`` (an operator removal); the listener
    self-heal passes ``"system"`` so an automatic dead-binding cleanup is
    distinguishable in the audit stream.
    """
    # Only the typed command has no earlier snapshot. An unknown binding
    # retains its attempt audit but can never delete a later addition.
    prev_role = expected_role_id
    if prev_role is None:
        prev_role = await db.get_reaction_role(guild_id, message_id, emoji)
    if prev_role is not None and not await db.remove_reaction_role(
        guild_id, message_id, emoji, prev_role
    ):
        return False
    event = "reaction_role_not_found" if prev_role is None else "remove_reaction_role"
    await _emit(
        guild_id,
        mutation_type=event,
        role_id=prev_role,
        prev_value=f"message={message_id},emoji={emoji}",
        new_value=None,
        actor_id=actor_id,
        actor_type=actor_type,
    )
    return prev_role is not None


async def get_binding(guild_id: int, message_id: int, emoji: str) -> int | None:
    """Resolve the role bound to an emoji on a message (the listener read)."""
    return await db.get_reaction_role(guild_id, message_id, emoji)


async def list_bindings(guild_id: int) -> list[dict]:
    """All emoji reaction-role bindings configured in a guild."""
    return await db.get_all_reaction_roles(guild_id)


async def count_dead_bindings(guild: discord.Guild) -> int:
    """How many emoji bindings point to a role that no longer exists (read-only)."""
    from core.runtime import resources

    return sum(
        1
        for r in await list_bindings(guild.id)
        if resources.resolve_role(guild, role_id=int(r["role_id"])) is None
    )


async def prune_dead_bindings(
    guild: discord.Guild,
    *,
    actor_id: int | None,
) -> list[dict]:
    """Remove every emoji binding whose role no longer exists (audited).

    Reaction-role config silently rots when a bound role is deleted — the binding
    lingers as ``emoji → (deleted role N)`` and can never assign anything. This
    clears those dead rows through the audited :func:`unbind_emoji` seam and
    returns the removed rows (for an operator-facing summary). Live bindings are
    untouched. The creation-side fix lives in the Add flow (#1234); this is the
    cleanup for rows already left behind.
    """
    from core.runtime import resources

    removed: list[dict] = []
    for r in await list_bindings(guild.id):
        if resources.resolve_role(guild, role_id=int(r["role_id"])) is None:
            if await unbind_emoji(
                guild.id,
                int(r["message_id"]),
                r["emoji"],
                actor_id=actor_id,
                expected_role_id=int(r["role_id"]),
            ):
                removed.append(r)
    return removed


# ===========================================================================
# Emoji-surface modes (PR 3) — Carl's `rr <mode> <msg_id>`, per message
# ===========================================================================
# A mode is a property of a reaction-role *message*: 'normal' (react adds /
# un-react removes), 'unique' (one role per message — reacting swaps the
# member's previous pick), or 'verify' (react only ever ADDS; the bot removes
# the reaction afterward and un-reacting never strips the role). Config writes
# are audited; the member self-assign path is not (high-volume, plan §9).


async def reaction_roles_enabled(guild_id: int) -> bool:
    """Whether the emoji reaction-role surface is active for a guild.

    Defaults to ``True`` so every existing binding keeps working after the
    overhaul (the PR-1 zero-behaviour-change guarantee) — an operator can turn
    the whole emoji surface off per guild via the Role settings
    (``reaction_roles_enabled``). Consumed by the ``role_cog`` reaction
    listeners; this is the settings-bridge read (plan §4 PR 3).
    """
    from services.settings_resolution import resolve_value

    return bool(await resolve_value(guild_id, "role", "reaction_roles_enabled", True))


async def set_message_mode(
    *,
    guild_id: int,
    message_id: int,
    mode: str,
    actor_id: int | None,
) -> str:
    """Set a reaction-role message's mode (audited). Returns the stored mode."""
    mode = _validate_mode(mode)
    await db.set_reaction_message_mode(guild_id, message_id, mode)
    await _emit_mode(
        guild_id,
        message_id=message_id,
        prev_value=None,
        new_value=mode,
        actor_id=actor_id,
    )
    return mode


async def get_message_mode(guild_id: int, message_id: int) -> str:
    """Resolve a message's reaction mode (``'normal'`` when unset)."""
    return await db.get_reaction_message_mode(guild_id, message_id)


async def clear_message_mode(
    *,
    guild_id: int,
    message_id: int,
    actor_id: int | None,
) -> None:
    """Reset a message back to the default ``'normal'`` mode (audited)."""
    await db.clear_reaction_message_mode(guild_id, message_id)
    await _emit_mode(
        guild_id,
        message_id=message_id,
        prev_value=None,
        new_value="normal",
        actor_id=actor_id,
    )


async def list_message_modes(guild_id: int) -> dict[int, str]:
    """Map of ``message_id → mode`` for every message with a non-default mode."""
    rows = await db.get_reaction_message_modes(guild_id)
    return {int(r["message_id"]): r["mode"] for r in rows}


async def handle_reaction_add(
    guild: discord.Guild,
    member: discord.Member,
    message_id: int,
    emoji: str,
) -> tuple[RoleMenuOutcome | None, bool]:
    """Apply a reaction-add for the emoji surface, honoring the message's mode.

    Returns ``(outcome, remove_reaction)`` — ``outcome`` is ``None`` when the
    emoji isn't bound to a role; ``remove_reaction`` is ``True`` for ``verify``
    mode so the caller strips the member's reaction (the message stays clean).
    """
    joined_at = member.joined_at
    role_id = await db.get_reaction_role(guild.id, message_id, emoji)
    if role_id is None:
        return None, False
    from services.role_cutover import PAUSED, legacy_blocked

    if legacy_blocked(guild.id):
        return RoleMenuOutcome(note=PAUSED), False
    if not await reaction_roles_enabled(guild.id):
        return None, False
    if await _self_heal_dead_binding(guild, message_id, emoji, role_id):
        return None, False
    return await _reaction(
        guild.id,
        member.id,
        guild,
        joined_at,
        message_id,
        emoji,
        role_id,
        adding=True,
    )


async def handle_reaction_remove(
    guild: discord.Guild,
    member: discord.Member,
    message_id: int,
    emoji: str,
) -> RoleMenuOutcome | None:
    """Apply a reaction-remove for the emoji surface, honoring the message's mode.

    ``normal`` / ``unique`` strip the role on un-react; ``verify`` never does
    (it is add-only), so this is a no-op there.
    """
    joined_at = member.joined_at
    role_id = await db.get_reaction_role(guild.id, message_id, emoji)
    if role_id is None:
        return None
    from services.role_cutover import PAUSED, legacy_blocked

    if legacy_blocked(guild.id):
        return RoleMenuOutcome(note=PAUSED)
    if not await reaction_roles_enabled(guild.id):
        return None
    if await _self_heal_dead_binding(guild, message_id, emoji, role_id):
        return None
    result, _ = await _reaction(
        guild.id,
        member.id,
        guild,
        joined_at,
        message_id,
        emoji,
        role_id,
        adding=False,
    )
    return result


async def _self_heal_dead_binding(
    guild: discord.Guild,
    message_id: int,
    emoji: str,
    role_id: int,
) -> bool:
    """Drop a binding whose role was deleted, the moment a member reacts on it.

    A binding to a deleted role can never assign anything, so the first reaction
    that hits it is a definitive signal it is dead — remove it (audited as a
    ``system`` action) so dead config self-heals without an operator opening the
    panel (the manual 🧹 Clean up button covers the rest). Roles are fully cached
    in discord.py, so ``resolve_role`` returning ``None`` means genuinely deleted,
    not a transient cache miss.
    """
    from core.runtime import resources

    if resources.resolve_role(guild, role_id=role_id) is not None:
        return False
    # Even on a compare miss, stop processing this obsolete reaction.
    await unbind_emoji(
        guild.id,
        message_id,
        emoji,
        actor_id=None,
        actor_type="system",
        expected_role_id=role_id,
    )
    return True


@dataclass(frozen=True)
class _ChoiceProtection:
    interrupted: set[int]
    timed: set[int]
    shared: set[int]


async def _choice_protection(guild_id: int, user_id: int) -> _ChoiceProtection | None:
    """Read under the member turn, before the final member and policy checks."""
    from utils.db import role_grants

    try:
        timers = await role_grants.list_for_member(guild_id, user_id)
        return _ChoiceProtection(
            interrupted={
                row["role_id"]
                for row in timers
                if row.get("expiry_started_at") is not None
            },
            timed={row["role_id"] for row in timers},
            shared=await menus_db.shared_choice_ids(guild_id),
        )
    except Exception:
        logger.exception("Cannot verify role sources in guild %s", guild_id)
        return None


async def _choice_block(
    guild_id: int, protection: _ChoiceProtection | None, touched: tuple[int, ...]
) -> RoleMenuOutcome | None:
    if protection is None:
        return RoleMenuOutcome(
            note="I couldn't check other role sources. Nothing changed. Try again."
        )
    if protection.interrupted.intersection(touched):
        return RoleMenuOutcome(
            note="Nothing changed. Ask a server admin to review an interrupted "
            "timer in Roles → Diagnostics → Review timers."
        )
    if protection.timed.intersection(touched):
        return RoleMenuOutcome(
            note="Nothing changed. A role in this choice has a timer. "
            "Wait for it to end or ask a moderator to review it."
        )
    if not touched:
        return None
    # Another administrator can publish a second source during the REST
    # lookup. Neither a late conflict nor a disappearing one authorizes us.
    try:
        shared = protection.shared | await menus_db.shared_choice_ids(guild_id)
    except Exception:
        logger.exception("Cannot recheck role sources in guild %s", guild_id)
        return RoleMenuOutcome(
            note="I couldn't check other role sources. Nothing changed. Try again."
        )
    if shared.intersection(touched):
        return RoleMenuOutcome(
            note="Nothing changed. A role in this choice is also linked to "
            "another menu, reaction or reward. Ask a moderator to review it."
        )
    return None


@one_at_a_time
async def _reaction(
    guild_id: int,
    user_id: int,
    guild: discord.Guild,
    joined_at: datetime | None,
    message_id: int,
    emoji: str,
    role_id: int,
    *,
    adding: bool,
) -> tuple[RoleMenuOutcome | None, bool]:
    mode = await db.get_reaction_message_mode(guild_id, message_id)
    if not adding and mode == "verify":
        return None, False
    from core.runtime import resources

    # The raw listeners start with a cached member. Never substitute a later
    # membership for this event, even when both join times were unavailable.
    if joined_at is None or joined_at.utcoffset() is None:
        return None, False
    protection = await _choice_protection(guild_id, user_id)
    try:
        member = await guild.fetch_member(user_id)
    except (discord.HTTPException, OSError, ClientError):
        return RoleMenuOutcome(
            note="I couldn't check your current roles. Try again."
        ), False
    if member.joined_at != joined_at:
        return None, False
    siblings: tuple[int, ...] = ()
    if adding and mode == "unique":
        siblings = await _held_sibling_reaction_roles(
            guild, member, message_id, keep=role_id
        )

    async def binding_changed() -> bool:
        return (
            await db.get_reaction_message_mode(guild_id, message_id) != mode
            or not await reaction_roles_enabled(guild_id)
            or await db.get_reaction_role(guild_id, message_id, emoji) != role_id
        )

    if await binding_changed():
        return None, False
    blocked = await _choice_block(guild_id, protection, (role_id, *siblings))
    if blocked is None and adding and mode == "unique":
        current = await _held_sibling_reaction_roles(
            guild, member, message_id, keep=role_id
        )
        if set(current) != set(siblings):
            return None, False
    if blocked is None and await binding_changed():
        return None, False
    cached = resources.resolve_member(guild, user_id)
    if cached is None or cached.joined_at != joined_at or member.joined_at != joined_at:
        return None, False
    if blocked is not None:
        return blocked, False
    result = await _apply(
        member,
        to_add=(role_id,) if adding else (),
        to_remove=siblings if adding else (role_id,),
        guild=guild,
    )
    return result, mode == "verify"


async def _held_sibling_reaction_roles(
    guild: discord.Guild,
    member: discord.Member,
    message_id: int,
    *,
    keep: int,
) -> tuple[int, ...]:
    """The other roles on this message the member holds (unique-mode swap set)."""
    rows = await db.get_reaction_roles_for_message(guild.id, message_id)
    sibling_ids = {int(r["role_id"]) for r in rows}
    held = {r.id for r in member.roles}
    return tuple((sibling_ids & held) - {keep})


# ===========================================================================
# Role menus (PR 2) — config writes (audited) + member assignment (not audited)
# ===========================================================================

# Menu surface styles + assignment modes, validated at the service boundary so a
# bad value never reaches the DB or the renderer.
VALID_STYLES = ("dropdown", "button", "reaction")
VALID_MODES = ("normal", "unique", "verify")


@dataclass(frozen=True)
class RoleOption:
    """One role a menu offers (an immutable view of a ``role_menu_options`` row)."""

    role_id: int
    emoji: str | None = None
    label: str | None = None


@dataclass(frozen=True)
class RoleMenuOutcome:
    """Result of a member interaction, for the ephemeral confirmation."""

    added: tuple[int, ...] = ()
    removed: tuple[int, ...] = ()
    blocked: tuple[int, ...] = ()
    note: str = ""
    receipt: str = ""
    refresh_ids: tuple[int, ...] = ()

    @property
    def changed(self) -> bool:
        return bool(self.added or self.removed)


async def create_menu(
    *,
    guild_id: int,
    channel_id: int,
    title: str,
    description: str | None,
    style: str,
    mode: str,
    max_roles: int,
    options: list[RoleOption],
    theme: str = "default",
    card_template: str | None = None,
    card_text: str | None = None,
    hide_title: bool = False,
    hide_banner_title: bool = False,
    show_counts: bool = False,
    actor_id: int | None,
) -> int:
    """Create a role menu (+ its options) and return ``menu_id`` (audited)."""
    style = _validate_style(style)
    mode = _validate_mode(mode)
    max_roles = max(0, int(max_roles))

    async with pool.transaction() as conn:
        menu_id = await menus_db.create_menu(
            guild_id,
            channel_id,
            title=title,
            description=description,
            style=style,
            mode=mode,
            max_roles=max_roles,
            theme=theme or "default",
            card_template=card_template or None,
            card_text=card_text or None,
            show_counts=bool(show_counts),
            hide_title=hide_title,
            hide_banner_title=hide_banner_title,
            conn=conn,
        )
        await menus_db.replace_options(menu_id, _options_to_rows(options), conn=conn)
    await _emit_menu_audit(
        mutation_type="create_role_menu",
        menu_id=menu_id,
        guild_id=guild_id,
        actor_id=actor_id,
        prev_value=None,
        new_value=_summarize(title, style, mode, max_roles, options, show_counts),
    )
    return menu_id


async def update_menu(
    *,
    menu_id: int,
    guild_id: int,
    title: str,
    description: str | None,
    style: str,
    mode: str,
    max_roles: int,
    options: list[RoleOption],
    theme: str = "default",
    card_template: str | None = None,
    card_text: str | None = None,
    hide_title: bool = False,
    hide_banner_title: bool = False,
    show_counts: bool = False,
    actor_id: int | None,
) -> None:
    """Overwrite a menu's fields + options in place (edit-in-place, audited)."""
    style = _validate_style(style)
    mode = _validate_mode(mode)
    max_roles = max(0, int(max_roles))

    prev = await menus_db.get_menu(menu_id)
    prev_opts = await menus_db.get_options(menu_id)

    async with pool.transaction() as conn:
        await menus_db.update_menu(
            menu_id,
            title=title,
            description=description,
            style=style,
            mode=mode,
            max_roles=max_roles,
            theme=theme or "default",
            card_template=card_template or None,
            card_text=card_text or None,
            show_counts=bool(show_counts),
            hide_title=hide_title,
            hide_banner_title=hide_banner_title,
            conn=conn,
        )
        await menus_db.replace_options(menu_id, _options_to_rows(options), conn=conn)
    await _emit_menu_audit(
        mutation_type="update_role_menu",
        menu_id=menu_id,
        guild_id=guild_id,
        actor_id=actor_id,
        prev_value=(
            _summarize(
                prev["title"],
                prev["style"],
                prev["mode"],
                prev["max_roles"],
                [RoleOption(int(o["role_id"])) for o in prev_opts],
                bool(prev.get("show_counts")),
            )
            if prev
            else None
        ),
        new_value=_summarize(title, style, mode, max_roles, options, show_counts),
    )


async def set_menu_message(
    menu_id: int,
    message_id: int,
    *,
    guild_id: int,
    expected_channel_id: int,
) -> None:
    """Record the posted message id (part of the create/post flow, not audited)."""
    await menus_db.set_menu_message(
        menu_id,
        message_id,
        guild_id=guild_id,
        expected_channel_id=expected_channel_id,
    )


async def menu_posts_deleted(
    guild_id: int, channel_id: int, message_ids: list[int]
) -> int:
    """Forget confirmed missing posts, never the saved menus or assigned roles."""
    if not guild_id or not channel_id or not message_ids:
        return 0
    return await menus_db.clear_deleted_menu_posts(guild_id, channel_id, message_ids)


async def set_menu_location(
    menu_id: int,
    channel_id: int,
    message_id: int,
    *,
    guild_id: int,
    expected_channel_id: int,
    expected_message_id: int | None,
) -> None:
    """Record a reposted menu's new channel + message (post-flow, not audited).

    Used by the manager's **Repost** action, which re-sends a saved menu (e.g.
    after its message was deleted, or to relocate it). The menu's config is
    unchanged, so this mirrors :func:`set_menu_message` rather than the audited
    ``update_menu`` seam.
    """
    await menus_db.set_menu_location(
        menu_id,
        channel_id,
        message_id,
        guild_id=guild_id,
        expected_channel_id=expected_channel_id,
        expected_message_id=expected_message_id,
    )


# ===========================================================================
# Colour-role auto-create — pick a colour, get a role (audited via lifecycle)
# ===========================================================================
# The builder lets an operator pick colours that don't exist as roles yet and
# have the bot create them in one step (owner direction, 2026-06-21). Creation
# goes through the audited ``RoleLifecycleService`` (the only sanctioned
# ``create_role`` caller), never raw ``guild.create_role`` from the view.


def supports_role_gradients(guild: discord.Guild) -> bool:
    """Whether the guild can use Enhanced Role Styles (gradient / holographic).

    Discord unlocks the perk at **3 applied server boosts** (independent of boost
    *level*) and advertises it as a guild feature. Matched defensively — the exact
    flag string shifted during rollout — so the builder offers gradient options
    only when the server can actually use them. The create path also degrades on a
    rejected gradient, so a stale ``True`` here is never fatal.
    """
    feats = {str(f).upper() for f in (getattr(guild, "features", None) or [])}
    if {"ENHANCED_ROLE_COLORS", "ENHANCED_ROLE_COLOURS"} & feats:
        return True
    return any("ROLE" in f and ("COLOR" in f or "COLOUR" in f) for f in feats)


async def ensure_role(
    guild: discord.Guild,
    *,
    name: str,
    color: discord.Color,
    hoist: bool = False,
    mentionable: bool = False,
    secondary: discord.Color | None = None,
    tertiary: discord.Color | None = None,
    actor: object | None,
    reason: str = "Bulk role creation",
    retry_allowed: Callable[[], bool] | None = None,
) -> tuple[int | None, bool, str]:
    """Reuse a same-named role, or create one via the audited lifecycle seam.

    The general "make sure this role exists" primitive shared by the colour
    auto-create flow (:func:`ensure_color_role`) and the bulk role-pack flows
    (creation panel + menu builder). Returns ``(role_id, created, note)``.

    When ``secondary`` is given it attempts an Enhanced-Role-Styles gradient; a
    gradient Discord rejects falls back to a solid colour so the operator still
    gets a role. The **caller** decides whether a gradient is appropriate (e.g.
    only on guilds with the perk — see :func:`ensure_color_role`); this seam just
    attempts what it's handed and degrades. Creation goes through the audited
    ``RoleLifecycleService`` (the only sanctioned ``create_role`` caller), never
    raw ``guild.create_role`` from a view.
    """
    from core.runtime import resources
    from services.role_lifecycle_service import (
        RoleLifecycleRequest,
        RoleLifecycleService,
    )

    name = (name or "").strip()[:100] or "role"
    existing = resources.resolve_role(guild, name=name)
    if existing is not None:
        return existing.id, False, ""

    svc = RoleLifecycleService()

    uncertain = "Creation not confirmed. Check the server roles before retrying."

    async def _create(
        sec: discord.Color | None,
        ter: discord.Color | None,
    ) -> tuple[int | None, str, int | None]:
        try:
            result = await svc.apply(
                guild,
                RoleLifecycleRequest(
                    operation="create",
                    name=name,
                    color=color,
                    hoist=hoist,
                    mentionable=mentionable,
                    secondary_color=sec,
                    tertiary_color=ter,
                    reason=reason,
                ),
                actor,
                actor_type="admin",
            )
        except (asyncio.TimeoutError, OSError, ClientError):
            logger.warning(
                "role creation not confirmed in guild %s", guild.id, exc_info=True
            )
            return None, uncertain, None
        applied = result.applied
        if applied and applied[0].target_id:
            return int(applied[0].target_id), "", None
        status = result.failed[0].http_status if result.failed else None
        return None, result.first_error, status

    role_id, note, status = await _create(secondary, tertiary)
    if role_id is None and secondary is not None and status == 400:
        # A bad request rejects this creation. It does not identify which
        # field failed or establish that the server lacks gradient support.
        if retry_allowed is not None and not retry_allowed():
            return None, False, "Access or roles changed. Review the draft again."
        role_id, note, status = await _create(None, None)
        if role_id is not None:
            note = "Discord rejected the first request. Created a solid colour role."
    if status is not None and (status == 408 or status >= 500):
        note = uncertain
    return role_id, role_id is not None, note


async def ensure_color_role(
    guild: discord.Guild,
    *,
    name: str,
    color: discord.Color,
    secondary: discord.Color | None = None,
    tertiary: discord.Color | None = None,
    actor: object | None,
    retry_allowed: Callable[[], bool] | None = None,
) -> tuple[int | None, bool, str]:
    """Reuse a same-named role, or create a colour role via the audited seam.

    Thin colour-specialised wrapper over :func:`ensure_role`: a gradient/
    holographic style is offered **only** when the guild supports Enhanced Role
    Styles (the perk gate lives here; the create + solid fallback live in
    ``ensure_role``). Returns ``(role_id, created, note)``.
    """
    name = (name or "").strip()[:100] or "colour"
    want_gradient = secondary is not None and supports_role_gradients(guild)
    return await ensure_role(
        guild,
        name=name,
        color=color,
        secondary=secondary if want_gradient else None,
        tertiary=tertiary if want_gradient else None,
        actor=actor,
        reason="Colour role (reaction-role menu)",
        retry_allowed=retry_allowed,
    )


async def delete_menu(
    *,
    menu_id: int,
    guild_id: int,
    actor_id: int | None,
    unpublished_channel_id: int | None = None,
) -> None:
    """Audit only successful deletions, including conditional first-send cleanup."""
    prev = await menus_db.get_menu(menu_id)
    if unpublished_channel_id is None:
        await menus_db.delete_menu(menu_id)
    else:
        await menus_db.delete_menu(
            menu_id,
            guild_id=guild_id,
            unpublished_channel_id=unpublished_channel_id,
        )
    await _emit_menu_audit(
        mutation_type="delete_role_menu",
        menu_id=menu_id,
        guild_id=guild_id,
        actor_id=actor_id,
        prev_value=(prev["title"] if prev else None),
        new_value=None,
    )


# --- Reads (thin pass-throughs so callers never import the DB layer directly) --


async def get_menu(menu_id: int) -> dict | None:
    return await menus_db.get_menu(menu_id)


async def get_menu_options(menu_id: int) -> list[RoleOption]:
    rows = await menus_db.get_options(menu_id)
    return [RoleOption(int(r["role_id"]), r.get("emoji"), r.get("label")) for r in rows]


def can_receive_staff_warning(member: object) -> bool:
    """Restrict sensitive detail to guild admins, independent of panel access."""
    permissions = getattr(member, "guild_permissions", None)
    return getattr(permissions, "administrator", None) is True


async def published_role_ids(
    guild_id: int, bindings: list[dict] | None = None
) -> set[int]:
    """Each self-service role once, regardless of posts or controls."""
    ids = await menus_db.posted_role_ids(guild_id)
    if bindings is None:
        bindings = await list_bindings(guild_id)
    return ids.union(int(row["role_id"]) for row in bindings)


async def warn_staff_gain(
    bot: discord.Client, before: discord.Role, after: discord.Role
) -> None:
    """One advisory per gateway change. Never alter a member or a menu."""
    from utils.role_menu_draft import staff_permissions

    previous = staff_permissions(before)
    gained = tuple(power for power in staff_permissions(after) if power not in previous)
    if not gained:
        return
    from services import server_logging

    try:
        if after.id in await published_role_ids(after.guild.id):
            await server_logging.warn_published_role(bot, after.guild, after.id, gained)
    except Exception:  # noqa: BLE001 - role changes already happened in Discord
        logger.warning("Published role warning unavailable", exc_info=True)


async def list_counted_posts(
    guild_id: int, role_ids: list[int] | None, *, labels: list[int] | None = None
) -> list[dict]:
    """Find affected counters and controls, including menus without counters."""
    return await menus_db.list_counted_posts(guild_id, role_ids, labels or [])


async def list_menus(guild_id: int) -> list[dict]:
    return await menus_db.list_menus(guild_id)


async def list_posted_menus() -> list[dict]:
    return await menus_db.list_posted_menus()


# --- Member self-assignment (server-side mode enforcement, NOT audited) --------


async def toggle_role(
    *,
    menu_id: int,
    member: discord.Member,
    guild: discord.Guild,
    clicked_role_id: int,
    channel_id: int | None = None,
    message_id: int | None = None,
    interaction_id: int | None = None,
    post_matches: Callable[[dict], bool] | None = None,
    review_change: Callable[[tuple[int, ...], tuple[int, ...]], bool] | None = None,
) -> RoleMenuOutcome:
    """Toggle one role for a member (button surface), honoring the menu's mode.

    Re-reads the menu + options from the DB so the menu config (mode / limit) is
    always authoritative — the caller's view state is never trusted for a
    privileged mutation.
    """
    from services.role_cutover import PAUSED, legacy_blocked

    if legacy_blocked(guild.id) and getattr(member, "guild", None) is not guild:
        return RoleMenuOutcome(note=PAUSED)
    return await _select(
        guild.id,
        member.id,
        guild,
        menu_id,
        clicked_role_id,
        [],
        channel_id,
        message_id,
        interaction_id=interaction_id,
        post_matches=post_matches,
        review_change=review_change,
        joined_at=getattr(member, "joined_at", None),
    )


async def apply_selection(
    *,
    menu_id: int,
    member: discord.Member,
    guild: discord.Guild,
    selected_ids: list[int],
    channel_id: int | None = None,
    message_id: int | None = None,
    interaction_id: int | None = None,
    post_matches: Callable[[dict], bool] | None = None,
    review_change: Callable[[tuple[int, ...], tuple[int, ...]], bool] | None = None,
) -> RoleMenuOutcome:
    """Reconcile a member's menu roles to ``selected_ids`` (dropdown surface).

    The dropdown is stateless on a shared message, so each submission *sets* the
    member's menu-roles to exactly what they picked: add the newly-selected,
    remove the de-selected. Mode rules: ``unique`` keeps at most one; ``verify``
    only ever adds; ``max_roles`` caps the count.
    """
    from services.role_cutover import PAUSED, legacy_blocked

    if legacy_blocked(guild.id) and getattr(member, "guild", None) is not guild:
        return RoleMenuOutcome(note=PAUSED)
    return await _select(
        guild.id,
        member.id,
        guild,
        menu_id,
        None,
        list(selected_ids),
        channel_id,
        message_id,
        interaction_id=interaction_id,
        post_matches=post_matches,
        review_change=review_change,
        joined_at=getattr(member, "joined_at", None),
    )


@one_at_a_time
async def _select(
    guild_id: int,
    user_id: int,
    guild: discord.Guild,
    menu_id: int,
    clicked: int | None,
    selected: list[int],
    channel_id: int | None = None,
    message_id: int | None = None,
    interaction_id: int | None = None,
    post_matches: Callable[[dict], bool] | None = None,
    review_change: Callable[[tuple[int, ...], tuple[int, ...]], bool] | None = None,
    *,
    joined_at: datetime | None,
) -> RoleMenuOutcome:
    """Read membership after waiting. Gateway events can lag the previous write."""
    from services.role_cutover import PAUSED, legacy_blocked, menu_envelope

    if legacy_blocked(guild_id):
        from services.role_menu_grants import submit_menu

        # Old static controls cannot authenticate an independent grant choice.
        if review_change is not None:
            return RoleMenuOutcome(note=PAUSED)
        if post_matches is not None:
            current = await menus_db.get_selection(menu_id)
            if current is None or not post_matches(current):
                return RoleMenuOutcome(note="This post is out of date. Reopen Roles.")
        bound = menu_envelope(
            guild_id,
            user_id,
            joined_at,
            interaction_id,
            menu_id,
            channel_id,
            message_id,
            clicked,
            tuple(selected),
        )
        if bound is None or guild.id != guild_id or guild.unavailable:
            return RoleMenuOutcome(note=PAUSED)
        outcome = await submit_menu(bound.original, bound.port)
        if outcome == "confirmed":
            return RoleMenuOutcome(
                refresh_ids=tuple(
                    s.target.role_id for s in bound.original.selection.options
                ),
                receipt="Your choice was saved. Roles from other sources stay active.",
            )
        if outcome == "unchanged":
            return RoleMenuOutcome(receipt="Your choice is already saved.")
        if outcome in {"exclusive", "protected"}:
            return RoleMenuOutcome(
                note="Another grant protects a role in this group. Ask a moderator to review it."
            )
        if outcome == "revoked":
            return RoleMenuOutcome(
                note="A moderator must restore access before you can choose this role."
            )
        return RoleMenuOutcome(
            note="I couldn't confirm this choice. Check your roles and ask a moderator before retrying."
        )

    # A fresh lookup cannot establish which membership made an undated choice.
    if joined_at is None or joined_at.utcoffset() is None:
        return RoleMenuOutcome(
            note="I couldn't verify your membership. Choose your roles again."
        )
    protection = await _choice_protection(guild_id, user_id)
    try:
        member = await guild.fetch_member(user_id)
    except (discord.HTTPException, OSError, ClientError):
        return RoleMenuOutcome(note="I couldn't check your current roles. Try again.")
    if getattr(member, "joined_at", None) != joined_at:
        return RoleMenuOutcome(note="Membership changed. Choose your roles again.")
    # Keep the menu read last. A stale message must not regain access during
    # a slow member fetch. The write path also checks the gateway cache.
    menu = await menus_db.get_selection(menu_id)
    if getattr(member, "joined_at", None) != joined_at:
        return RoleMenuOutcome(note="Membership changed. Choose your roles again.")
    if menu is None or menu["guild_id"] != guild_id:
        return RoleMenuOutcome(note="This menu no longer exists.")
    if (channel_id is not None or message_id is not None) and (
        not message_id
        or menu.get("style") != ("button" if clicked is not None else "dropdown")
        or menu.get("message_id") != message_id
        or menu.get("channel_id") != channel_id
        or post_matches is None
        or not post_matches(menu)
    ):
        return RoleMenuOutcome(
            note="This post is out of date. Open Roles to find the current menu."
        )
    option_ids = set(menu["role_ids"])
    mode = menu["mode"]
    limit = 1 if mode == "unique" else int(menu["max_roles"])
    held = _held_menu_roles(member, option_ids)
    if clicked is not None:
        if clicked not in option_ids:
            return RoleMenuOutcome(note="That role isn't part of this menu.")
        if clicked in held and mode == "verify":
            return RoleMenuOutcome(note="You already have that role (verify menu).")
        desired = (
            {clicked} if mode == "unique" and clicked not in held else held ^ {clicked}
        )
    else:
        if not option_ids.issuperset(selected):
            return RoleMenuOutcome(
                note="This menu changed. Check the choices and try again."
            )
        if mode == "unique" and len(selected) > 1:
            return RoleMenuOutcome(note="This menu now allows one role. Choose again.")
        desired = set(selected)
        if mode == "verify":
            desired.update(held)

    additions = tuple(sorted(desired - held))
    if limit and len(desired) > limit and additions:
        return RoleMenuOutcome(
            blocked=additions,
            note=f"You can pick at most {limit} role(s) here — remove one first."
            if mode != "verify"
            else f"You already reached the limit of {limit} here. Ask a moderator for help.",
        )
    removals = tuple(sorted(held - desired))
    blocked = await _choice_block(guild_id, protection, additions + removals)
    if blocked is None and (additions or removals):
        if await menus_db.get_selection(menu_id) != menu:
            return RoleMenuOutcome(
                note="This menu changed. Reopen Roles and try again."
            )
    if getattr(member, "joined_at", None) != joined_at:
        return RoleMenuOutcome(note="Membership changed. Choose your roles again.")
    if blocked is not None:
        return blocked
    # A legacy control carries no configuration identity. Show a preview,
    # then compare again here, after the member turn and fresh reads.
    if review_change is not None and not review_change(additions, removals):
        return RoleMenuOutcome(note="The requested changes need a fresh review.")
    return await _apply(member, to_add=additions, to_remove=removals, guild=guild)


# --- Internal helpers ------------------------------------------------------


def _held_menu_roles(member: discord.Member, option_ids: set[int]) -> set[int]:
    """The subset of this menu's roles the member currently holds."""
    return {r.id for r in member.roles} & option_ids


async def _apply(
    member: discord.Member,
    *,
    to_add: tuple[int, ...],
    to_remove: tuple[int, ...],
    guild: discord.Guild,
) -> RoleMenuOutcome:
    """Keep the Discord mutation and temporary-grant retirement in one turn."""
    return await _apply_in_turn(
        guild.id, member.id, member, to_add=to_add, to_remove=to_remove, guild=guild
    )


@one_at_a_time
async def _apply_in_turn(
    guild_id: int,
    user_id: int,
    member: discord.Member,
    *,
    to_add: tuple[int, ...],
    to_remove: tuple[int, ...],
    guild: discord.Guild,
) -> RoleMenuOutcome:
    """Resolve role ids, drop ones the bot can't manage, then add/remove."""
    from services.role_cutover import PAUSED, legacy_blocked

    if legacy_blocked(guild_id):
        return RoleMenuOutcome(note=PAUSED)

    add_roles, add_blocked = _resolve_manageable(guild, to_add)
    remove_roles, remove_blocked = _resolve_manageable(guild, to_remove)

    blocked = tuple(add_blocked) + tuple(remove_blocked)

    if blocked:
        return RoleMenuOutcome(
            blocked=blocked,
            note="I can't manage every role in that choice. Nothing changed. Ask a moderator.",
        )

    from core.runtime import resources

    joined_at = getattr(member, "joined_at", None)
    seen_in_cache = False
    changed = RoleMenuOutcome(note="Membership changed. Choose your roles again.")

    def membership_changed() -> bool:
        # A partial cache is normal. Use it to notice a newer membership,
        # never to replace the roles returned by the REST read.
        nonlocal seen_in_cache
        if joined_at is None:
            return False
        cached = resources.resolve_member(guild, user_id)
        if cached is None:
            return seen_in_cache
        seen_in_cache = True
        return cached.joined_at != joined_at

    # Keep unrelated Discord roles intact. Only undo changes made in this turn.
    held_before = {role.id for role in member.roles}
    done_add: list[discord.Role] = []
    done_remove: list[discord.Role] = []
    attempted_add = attempted_remove = 0
    try:
        for role in add_roles:
            if membership_changed():
                return changed
            attempted_add += 1
            await member.add_roles(role, reason="Role menu")
            done_add.append(role)
        for role in remove_roles:
            if membership_changed():
                return changed
            attempted_remove += 1
            await member.remove_roles(role, reason="Role menu")
            done_remove.append(role)
    except (discord.HTTPException, asyncio.TimeoutError, OSError, ClientError) as exc:
        blocked = to_add + to_remove
        if isinstance(exc, discord.NotFound) and exc.code == 10007:
            return changed  # Unknown Member. No rollback against a later join.
        if (
            not isinstance(exc, discord.HTTPException)
            or exc.status == 408
            or exc.status >= 500
        ):
            # A lost response can mean Discord applied the last operation.
            try:
                observed = await guild.fetch_member(user_id)
                if getattr(observed, "joined_at", None) != joined_at:
                    return changed
                current = {r.id for r in observed.roles}
            except discord.NotFound:
                return changed
            except (discord.HTTPException, asyncio.TimeoutError, OSError, ClientError):
                logger.warning(
                    "Cannot reconcile interrupted role choice in guild %s", guild_id
                )
            else:
                # Include the call whose reply was lost, never later steps.
                # A change to an unsent role belongs to another actor.
                done_add = [
                    r
                    for r in add_roles[:attempted_add]
                    if r.id in current - held_before
                ]
                done_remove = [
                    r
                    for r in remove_roles[:attempted_remove]
                    if r.id in held_before - current
                ]
        for role in reversed(done_add.copy()):
            if role.id in held_before:
                done_add.remove(role)
                continue
            try:
                if membership_changed():
                    return changed
                await member.remove_roles(role, reason="Undo failed role menu change")
                done_add.remove(role)
            except (discord.HTTPException, asyncio.TimeoutError, OSError, ClientError):
                logger.warning(
                    "Role menu could not undo addition in guild %s", guild_id
                )
        for role in reversed(done_remove.copy()):
            if role.id not in held_before:
                done_remove.remove(role)
                continue
            try:
                if membership_changed():
                    return changed
                await member.add_roles(role, reason="Undo failed role menu change")
                done_remove.remove(role)
            except (discord.HTTPException, asyncio.TimeoutError, OSError, ClientError):
                logger.warning(
                    "Role menu could not restore removal in guild %s", guild_id
                )

    added = tuple(r.id for r in done_add)
    removed = tuple(r.id for r in done_remove)
    if added or removed:
        if membership_changed():
            return changed
        from services import role_grants_service

        await role_grants_service.supersede_grants(guild_id, user_id, added + removed)
        await _record_pickups(guild_id, added, removed)

    note = ""
    if blocked:
        note = "I couldn't finish that change. Check your roles before retrying."
    return RoleMenuOutcome(added=added, removed=removed, blocked=blocked, note=note)


async def _record_pickups(
    guild_id: int,
    added: tuple[int, ...],
    removed: tuple[int, ...],
) -> None:
    """Tally pickup analytics (PR 5, plan §10) — best-effort, aggregate only.

    Counted for every self-assignment (menu *and* emoji surfaces both funnel
    through :func:`_apply`). A stats-write blip must never block the actual role
    mutation, so failures are swallowed at debug level.
    """
    try:
        for role_id in added:
            await menus_db.record_pickup(guild_id, role_id)
        for role_id in removed:
            await menus_db.record_removal(guild_id, role_id)
    except Exception:  # noqa: BLE001 — analytics is non-critical; never block assignment
        logger.debug("reaction_role_service: pickup-stat write failed", exc_info=True)


def _resolve_manageable(
    guild: discord.Guild,
    role_ids: tuple[int, ...],
) -> tuple[list[discord.Role], list[int]]:
    """Split role ids into (manageable Role objects, blocked ids)."""
    from core.runtime import resources

    manageable: list[discord.Role] = []
    blocked: list[int] = []
    for rid in role_ids:
        role = resources.resolve_role(guild, role_id=rid)
        if role is None:
            blocked.append(rid)
            continue
        if role_feasibility.evaluate_role(role, bot_member=guild.me).ok:
            manageable.append(role)
        else:
            blocked.append(rid)
    return manageable, blocked


def _validate_style(style: str) -> str:
    return style if style in VALID_STYLES else "dropdown"


def _validate_mode(mode: str) -> str:
    return mode if mode in VALID_MODES else "normal"


def _options_to_rows(
    options: list[RoleOption],
) -> list[tuple[int, str | None, str | None]]:
    return [(o.role_id, o.emoji, o.label) for o in options]


def _summarize(
    title: str,
    style: str,
    mode: str,
    max_roles: int,
    options: list[RoleOption],
    show_counts: bool = False,
) -> str:
    limit = "∞" if not max_roles else str(max_roles)
    counts = ", counts" if show_counts else ""
    return f"{title!r} [{style}/{mode}, limit={limit}, {len(options)} role(s){counts}]"


async def _emit_menu_audit(
    *,
    mutation_type: str,
    menu_id: int,
    guild_id: int,
    actor_id: int | None,
    prev_value: str | None,
    new_value: str | None,
) -> None:
    from services.audit_events import emit_audit_action

    await emit_audit_action(
        mutation_id=str(uuid.uuid4()),
        subsystem="role",
        mutation_type=mutation_type,
        target=f"role_menu:{menu_id}",
        scope="guild",
        guild_id=guild_id,
        prev_value=prev_value,
        new_value=new_value,
        actor_id=actor_id,
        actor_type="admin",
        occurred_at=datetime.now(tz=timezone.utc),
    )


async def _emit_mode(
    guild_id: int,
    *,
    message_id: int,
    prev_value: str | None,
    new_value: str | None,
    actor_id: int | None,
) -> None:
    """Emit ``audit.action_recorded`` for a per-message reaction-mode change."""
    from services.audit_events import emit_audit_action

    await emit_audit_action(
        mutation_id=str(uuid.uuid4()),
        subsystem="role",
        mutation_type="set_reaction_mode",
        target=f"reaction_message:{message_id}",
        scope="guild",
        guild_id=guild_id,
        prev_value=prev_value,
        new_value=new_value,
        actor_id=actor_id,
        actor_type="admin",
        occurred_at=datetime.now(tz=timezone.utc),
    )


async def _emit(
    guild_id: int,
    *,
    mutation_type: str,
    role_id: int | None,
    prev_value: str | None,
    new_value: str | None,
    actor_id: int | None,
    actor_type: str = "admin",
) -> None:
    """Emit ``audit.action_recorded`` for a reaction-role config mutation."""
    from services.audit_events import emit_audit_action

    await emit_audit_action(
        mutation_id=str(uuid.uuid4()),
        subsystem="role",
        mutation_type=mutation_type,
        target=f"role:{role_id}" if role_id is not None else "role:unknown",
        scope="guild",
        guild_id=guild_id,
        prev_value=prev_value,
        new_value=new_value,
        actor_id=actor_id,
        actor_type=actor_type,
        occurred_at=datetime.now(tz=timezone.utc),
    )


__all__ = [
    "VALID_MODES",
    "VALID_STYLES",
    "RoleMenuOutcome",
    "RoleOption",
    "apply_selection",
    "bind_emoji",
    "clear_message_mode",
    "count_dead_bindings",
    "create_menu",
    "delete_menu",
    "ensure_color_role",
    "ensure_role",
    "get_binding",
    "get_menu",
    "get_menu_options",
    "get_message_mode",
    "handle_reaction_add",
    "handle_reaction_remove",
    "list_bindings",
    "list_counted_posts",
    "list_menus",
    "list_message_modes",
    "list_posted_menus",
    "menu_posts_deleted",
    "prune_dead_bindings",
    "can_receive_staff_warning",
    "published_role_ids",
    "reaction_roles_enabled",
    "set_menu_location",
    "set_menu_message",
    "set_message_mode",
    "supports_role_gradients",
    "toggle_role",
    "unbind_emoji",
    "warn_staff_gain",
    "update_menu",
]
