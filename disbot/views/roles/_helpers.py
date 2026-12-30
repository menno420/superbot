"""Shared helpers for the role-management panel views.

Hosts the colour-picker presets (``_COLOR_OPTIONS``), the role-creation presets
(``ROLE_PRESETS`` — quick-create templates shown ONLY in the role creation
menu), and the ``_parse_color`` helper.

The generic ``_find_role_normalized`` lookup now lives in
``views.selectors._resource_helpers`` so it can be consumed by code that
does not belong to the role-management subsystem (Phase 0 of the
platform roadmap). This module re-exports it for back-compat.

**2026-06-21:** the hardcoded ``_DEFAULT_THRESHOLDS`` tier names
(``Neu/Normal/Iron/Gold/Diamand/Netherite/Beacon``) and the ``_ensure_defaults``
seed routine were **removed** (owner directive).  Role automation now loads only
roles that exist on the server — no fictional name-based rows are ever
persisted.  Curated *names* live on as ``ROLE_PRESETS``, but exclusively as a
convenience in the role creation menu (``RoleCreatePanel``); they never touch
automation, diagnostics, or any other surface.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

import discord
from discord.ext import commands

from core.runtime import resources
from core.runtime.interaction_helpers import is_private, safe_followup
from core.runtime.permission_checks import member_has_perms_or_owner
from utils import role_packs
from views.base import BaseView
from views.selectors._resource_helpers import _find_role_normalized

__all__ = [
    "_COLOR_OPTIONS",
    "ROLE_PRESETS",
    "RolePreset",
    "RoleAutomationPanel",
    "finish_role_picker",
    "parse_xp_auto_assign",
    "role_write_target",
    "threshold_access",
    "retry_threshold",
    "require_role_access",
    "_find_role_normalized",
    "_parse_color",
]

_COLOR_OPTIONS = [
    ("Red", "#e74c3c"),
    ("Crimson", "#c0392b"),
    ("Orange", "#e67e22"),
    ("Gold", "#f1c40f"),
    ("Yellow", "#ffeb3b"),
    ("Lime", "#a4d007"),
    ("Green", "#2ecc71"),
    ("Emerald", "#1abc9c"),
    ("Teal", "#009688"),
    ("Cyan", "#00bcd4"),
    ("Blue", "#3498db"),
    ("Blurple", "#5865f2"),
    ("Navy", "#34495e"),
    ("Purple", "#9b59b6"),
    ("Magenta", "#e91e63"),
    ("Pink", "#ff79c6"),
    ("Brown", "#795548"),
    ("Grey", "#95a5a6"),
    ("White", "#ffffff"),
    ("Black", "#000000"),
]


@dataclass(frozen=True)
class RolePreset:
    """A quick-create role template.

    Presets are *creation conveniences only* — a name + appearance starting
    point an operator can pick instead of typing everything by hand.  They are
    surfaced **exclusively** in the role creation menu (``RoleCreatePanel``):
    deliberately absent from diagnostics, time/XP automation, and every other
    surface, and they persist nothing until the operator actually creates the
    role.  This replaced the old hardcoded ``_DEFAULT_THRESHOLDS`` tier names,
    which leaked into automation as phantom "missing role" rows.
    """

    name: str
    color: str  # hex, e.g. "#3498db"
    hoist: bool = False
    description: str = ""


# The quick-create presets ARE the ⭐ Essentials role pack (``utils.role_packs``)
# — one data source, so enlarging the pack enlarges this single-create dropdown
# too (and the bulk-create flow shows the same names as a multiselect). Converted
# to ``RolePreset`` for the creation menu's name+colour staging, which only reads
# name / color / hoist / description. Extend via the pack, not here.
_ESSENTIALS = role_packs.get_pack("essentials")
ROLE_PRESETS: list[RolePreset] = [
    RolePreset(r.name, r.color, hoist=r.hoist, description=r.description)
    for r in (_ESSENTIALS.roles if _ESSENTIALS else ())
]


def _parse_color(value: str) -> discord.Color:
    """Parse '#ff0000' or 'ff0000' into a discord.Color."""
    value = value.strip().lstrip("#")
    return discord.Color(int(value, 16))


async def role_write_target(
    ctx: commands.Context, argument: str
) -> discord.Role | None:
    """Resolve a prefix write without guessing between same-name roles."""
    guild = ctx.guild
    if guild is None:
        await ctx.send("Use this command in a server.", delete_after=10)
        return None

    value = argument.strip()
    # The final keyword-only argument includes quotes around multiword names.
    if len(value) >= 2 and value[0] == value[-1] == '"':
        if any(item.name == value for item in guild.roles):
            await ctx.send(
                "A role name includes those quotes. Mention the exact role "
                "or paste its role ID. Nothing changed.",
                delete_after=20,
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return None
        value = value[1:-1]
    mention = re.fullmatch(r"<@&([0-9]+)>", value)
    if mention or re.fullmatch(r"[0-9]{15,20}", value):
        # A stale ID must never fall back to a role named after that ID.
        role = resources.resolve_role(guild, role_id=mention[1] if mention else value)
    else:
        if sum(item.name == value for item in guild.roles) > 1:
            await ctx.send(
                "Several roles have that name. Mention the exact role or paste "
                "its role ID. Nothing changed.",
                delete_after=20,
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return None
        role = resources.resolve_role(guild, name=value)
    if role is None:
        await ctx.send(
            "I couldn't find that role. Check its name, mention it or paste its ID.",
            delete_after=20,
            allowed_mentions=discord.AllowedMentions.none(),
        )
    return role


def parse_xp_auto_assign(value: str) -> bool | None:
    """Blank means enabled on both XP forms. Unknown answers require a retry."""
    answer = value.strip().casefold()
    if answer in ("no", "nee", "n", "false", "0", "off", "uit"):
        return False
    if answer in ("", "yes", "ja", "y", "true", "1", "on", "aan"):
        return True
    return None


async def require_role_access(
    interaction: discord.Interaction, *, automation: bool = False
) -> bool:
    """Recheck the Role Hub's native gate on a child control or submitted form."""
    permission = "administrator" if automation else "manage_roles"
    if interaction.guild is not None and member_has_perms_or_owner(
        interaction.user, **{permission: True}
    ):
        return True
    reason = (
        "Only server admins can configure role automation."
        if automation
        else "You need **Manage Roles**."
    )
    await interaction.response.send_message(
        f"{reason} Reopen `!roles` for your current options.",
        ephemeral=True,
    )
    return False


class RoleAutomationPanel(BaseView):
    """The hub's administrator check follows each automation page."""

    ctx: commands.Context

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await super().interaction_check(interaction):
            return False
        return await require_role_access(interaction, automation=True)


class _RetryThreshold(discord.ui.Button[BaseView]):
    """Reopen a rejected form even when Discord keeps its role selected."""

    def __init__(
        self, role: discord.Role, build: Callable[[], discord.ui.Modal]
    ) -> None:
        super().__init__(label=f"Try again · {role.name}"[:80])
        self.build = build

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await require_role_access(interaction, automation=True):
            return
        if self.view is None or self.view.is_finished():
            await interaction.response.send_message(
                "Reopen the role picker to try again.", ephemeral=True
            )
            return
        await interaction.response.send_modal(self.build())


async def retry_threshold(
    interaction: discord.Interaction,
    picker: BaseView | None,
    role: discord.Role,
    reason: str,
    build: Callable[[], discord.ui.Modal],
) -> None:
    """Replace only the original private picker. Never change the shared hub."""
    if picker is None or picker.is_finished() or not is_private(interaction.message):
        await interaction.response.send_message(reason, ephemeral=True)
        return
    picker.clear_items()
    picker.add_item(_RetryThreshold(role, build))
    await interaction.response.edit_message(
        content=reason, view=picker, allowed_mentions=discord.AllowedMentions.none()
    )


async def finish_role_picker(
    interaction: discord.Interaction,
    picker: discord.ui.View | None,
    receipt: str,
) -> None:
    """Replace the deferred private picker, leaving the shared panel alone."""
    if picker is not None:
        picker.stop()
    mentions = discord.AllowedMentions.none()
    message: discord.Message | None
    try:
        message = await interaction.edit_original_response(
            content=receipt, view=None, embed=None, allowed_mentions=mentions
        )
    except discord.HTTPException:
        message = await safe_followup(
            interaction, receipt, ephemeral=True, allowed_mentions=mentions
        )
    if message is not None:
        await message.delete(delay=15)


async def threshold_access(
    interaction: discord.Interaction,
    panel: RoleAutomationPanel,
    picker: discord.ui.View | None,
) -> bool:
    """Check current ownership and administrator access after deferral."""
    guild = interaction.guild
    if (
        guild is not None
        and guild.id == panel.ctx.guild.id
        and interaction.user.id == panel.ctx.author.id
        and not panel.is_finished()
        and not panel.lost_message(panel.message)
        and (picker is None or not picker.is_finished())
    ):
        actor = resources.resolve_member(guild, interaction.user.id)
        if actor is not None and member_has_perms_or_owner(actor, administrator=True):
            return True
    await safe_followup(
        interaction,
        "This picker is no longer available. Reopen `!roles` as an administrator.",
        ephemeral=True,
    )
    return False
