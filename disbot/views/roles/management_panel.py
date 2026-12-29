from __future__ import annotations

import discord
from discord.ext import commands

from core.runtime import resources
from core.runtime.interaction_helpers import safe_defer, safe_followup
from core.runtime.permission_checks import member_has_perms_or_owner
from services.lifecycle import SUCCESS
from services.role_lifecycle_service import RoleLifecycleRequest, RoleLifecycleService
from utils.role_feasibility import (
    EVERYONE,
    RoleFeasibility,
    evaluate_role,
    manageable_roles,
    remedy_for,
)
from utils.ui_constants import ROLE_COLOR
from views.base import BaseView
from views.navigation import attach_back_button, back_to
from views.roles._helpers import _parse_color, require_role_access
from views.selectors import attach_multi_role_select, attach_role_select


class ManagementPanel(BaseView):
    """View, edit, and delete server roles."""

    def __init__(self, ctx: commands.Context, parent: BaseView | None = None) -> None:
        super().__init__(ctx.author, timeout=300)
        self.ctx = ctx
        self.parent = parent
        self._last_excluded: list[RoleFeasibility] = []

        if parent is not None:
            attach_back_button(
                self,
                label="↩ Back",
                custom_id="role:management:back",
                parent_builder=back_to(parent),
                row=1,
            )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await super().interaction_check(interaction):
            return False
        return await require_role_access(interaction)

    async def build_embed(self) -> discord.Embed:
        guild = self.ctx.guild
        # Render each role as a mention so Discord shows it in the role's own
        # colour (matching the reaction-role panel) — mentions in an embed never
        # ping. Falls back to the plain name for the rare role that can't mention.
        lines = []
        for role in reversed(guild.roles):
            if role == guild.default_role:
                continue
            label = getattr(role, "mention", None) or f"**{role.name}**"
            count = sum(1 for member in guild.members if role in member.roles)
            lines.append(f"{label} — {count} {'member' if count == 1 else 'members'}")
        description = "\n".join(lines) or "No roles found."
        if len(description) > 3800:
            description = description[:3790] + "\n…"
        embed = discord.Embed(
            title="🗂️ Role Management",
            description=description,
            color=ROLE_COLOR,
        )
        embed.set_footer(text="Create · Edit · Delete roles using the buttons below.")
        return embed

    async def _rerender(self) -> None:
        if self.message:
            await self.message.edit(embed=await self.build_embed(), view=self)

    def _editable_roles(self, interaction: discord.Interaction) -> list[discord.Role]:
        """Roles the bot AND the acting member can manage (edit/delete targets).

        Filters out @everyone, integration-managed roles, and anything at/above
        the bot's top role or (unless the actor owns the server) the actor's top
        role — so the picker only offers roles the action can succeed on.
        """
        manageable, self._last_excluded = manageable_roles(
            interaction.guild.roles,
            bot_member=interaction.guild.me,
            actor=interaction.user,
        )
        return manageable

    def _nothing_to_pick(self, verb: str) -> str:
        """Why the picker is empty, and what to do about it."""
        return explain_no_roles(verb, self._last_excluded)

    def review_delete(
        self, interaction: discord.Interaction, role_id: int | list[int]
    ) -> tuple[discord.Embed, discord.ui.View | None]:
        """Both written and picker requests bind the exact details shown."""
        ids = [role_id] if isinstance(role_id, int) else role_id
        reviewed: dict[int, tuple[str, int]] = {}
        lines = []
        if interaction.guild.me is None:
            return discord.Embed(
                description="Cannot verify SuperBot’s role. Reopen `!roles`."
            ), None
        for rid in dict.fromkeys(ids):
            role = resources.resolve_role(interaction.guild, role_id=rid)
            if role is None:
                return discord.Embed(
                    description=f"Role {rid} no longer exists. Reopen `!roles` to review the list."
                ), None
            verdict = evaluate_role(
                role, bot_member=interaction.guild.me, actor=interaction.user
            )
            if not verdict.ok:
                return discord.Embed(
                    description=f"Cannot delete role {rid}. {verdict.reason}. {remedy_for(verdict.code)}"
                ), None
            count = len(role.members)
            reviewed[rid] = (role.name, count)
            name = discord.utils.escape_markdown(role.name)
            lines.append(f"{name} · ID {rid} · Members in cache: {count}")
        lines.append(
            "Counts may be incomplete. Roles are checked separately. Deleted roles lose all assignments. This cannot be undone."
        )
        description = "\n".join(lines)
        if not reviewed or len(description.encode("utf-16-le")) > 8000:
            return discord.Embed(
                description="Choose a smaller group so every role can be shown before deletion."
            ), None
        return (
            discord.Embed(
                title="Delete this role?"
                if len(reviewed) == 1
                else f"Delete {len(reviewed)} roles?",
                description=description,
            ),
            _ConfirmDeleteView(self, reviewed),
        )

    @discord.ui.button(label="📝 Create", style=discord.ButtonStyle.green, row=0)
    async def create_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        from views.roles.creation_panel import RoleCreatePanel

        panel = RoleCreatePanel(self.ctx, parent=self)
        panel.message = self.message
        await interaction.response.edit_message(
            embed=panel.build_embed(),
            view=panel,
        )

    @discord.ui.button(label="✏️ Edit Role", style=discord.ButtonStyle.blurple, row=0)
    async def edit_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        roles = self._editable_roles(interaction)
        if not roles:
            await interaction.response.send_message(
                self._nothing_to_pick("edit"),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            "Pick a role to edit:",
            view=_EditRolePickView(self, roles),
            ephemeral=True,
        )

    @discord.ui.button(label="🗑️ Delete Role", style=discord.ButtonStyle.red, row=0)
    async def delete_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        roles = self._editable_roles(interaction)
        if not roles:
            await interaction.response.send_message(
                self._nothing_to_pick("delete"),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            "Select one or more roles to delete, then press **🗑️ Delete Selected**:",
            view=_DeleteRolesView(self, roles),
            ephemeral=True,
        )


def explain_no_roles(verb: str, excluded: list[RoleFeasibility]) -> str:
    """Empty-picker message: what was hidden, why, and the next step."""
    excluded = [i for i in excluded if i.code != EVERYONE]
    if not excluded:
        return f"There are no roles to {verb} yet — press **📝 Create** to make one."
    counts: dict[str, int] = {}
    for item in excluded:
        counts[item.code] = counts.get(item.code, 0) + 1
    lines = [f"No roles you can {verb} right now."]
    for code, n in counts.items():
        reason = next(i.reason for i in excluded if i.code == code)
        step = remedy_for(code)
        lines.append(f"• {n} role(s): {reason}." + (f" {step}" if step else ""))
    return "\n".join(lines)


class _EditRolePickView(BaseView):
    """Ephemeral picker: choose the role to edit, then open the edit modal."""

    def __init__(self, parent: ManagementPanel, roles: list[discord.Role]) -> None:
        super().__init__(parent._author, timeout=120)
        self.parent = parent
        attach_role_select(self, roles, self._on_select)

    async def _on_select(
        self,
        interaction: discord.Interaction,
        role_id: int,
    ) -> None:
        if not await require_role_access(interaction):
            return
        role = resources.resolve_role(interaction.guild, role_id=role_id)
        if role is None:
            await interaction.response.send_message(
                "That role no longer exists.",
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(EditRoleModal(self.parent, role, self))


class EditRoleModal(discord.ui.Modal, title="Edit Role"):  # type: ignore[call-arg]
    new_name = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="New name (blank = keep)",
        max_length=100,
        required=False,
    )
    new_color = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="New color hex e.g. #ff0000 (blank = keep)",
        max_length=7,
        required=False,
    )

    def __init__(
        self,
        parent: ManagementPanel,
        role: discord.Role,
        picker: _EditRolePickView | None = None,
    ) -> None:
        super().__init__()
        self.picker = picker
        self.parent = parent
        self.role = role
        # The role is already chosen (no "find by name" field): show which one
        # in the modal title so the operator has confirmation.
        self.title = f"Edit Role: {role.name}"[:45]
        self.new_name.placeholder = role.name
        self.new_color.placeholder = str(role.color)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not await require_role_access(interaction):
            return
        new_name = self.new_name.value.strip() or None
        new_color = None
        if self.new_color.value.strip():
            try:
                new_color = _parse_color(self.new_color.value)
            except (ValueError, OverflowError):
                await interaction.response.send_message(
                    "❌ Invalid color — use hex like `#ff0000`.",
                    ephemeral=True,
                )
                return

        if new_name is None and new_color is None:
            await interaction.response.send_message(
                "Nothing to change — provide a new name or color.",
                ephemeral=True,
            )
            return

        # A modal opened by the private picker defers a message update.
        # Keep that source as the target rather than creating a second panel.
        if not await safe_defer(interaction, ephemeral=True):
            return
        actor = resources.resolve_member(interaction.guild, interaction.user.id)
        role = resources.resolve_role(interaction.guild, role_id=self.role.id)
        if actor is None or not member_has_perms_or_owner(actor, manage_roles=True):
            await safe_followup(
                interaction, "I couldn't confirm your role access.", ephemeral=True
            )
            return
        if role is None:
            await safe_followup(
                interaction, "That role no longer exists.", ephemeral=True
            )
            return
        verdict = evaluate_role(role, bot_member=interaction.guild.me, actor=actor)
        if not verdict.ok:
            await safe_followup(
                interaction,
                f"{verdict.reason}. {remedy_for(verdict.code)} Reopen `!roles` to choose again.",
                ephemeral=True,
            )
            return
        result = await RoleLifecycleService().apply(
            interaction.guild,
            RoleLifecycleRequest(
                operation="edit",
                role_id=role.id,
                name=new_name,
                color=new_color,
            ),
            actor,
            actor_type="admin",
        )
        if result.outcome != SUCCESS:
            await safe_followup(
                interaction,
                f"❌ Could not edit role: {result.first_error}",
                ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return
        if self.picker is not None:
            self.picker.stop()
        name = discord.utils.escape_markdown(new_name or role.name)
        receipt = f"✅ Updated **{name}**."
        if new_color is not None:
            receipt += f" Color: `{new_color}`."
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
        await self.parent._rerender()


class _DeleteRolesView(BaseView):
    """Ephemeral multi-select of deletable roles → a confirmation step.

    Replaces the old single-select-deletes-immediately flow: an operator picks
    one or more roles, then presses **Delete Selected** to reach an explicit
    confirmation before anything is removed.
    """

    def __init__(self, parent: ManagementPanel, roles: list[discord.Role]) -> None:
        super().__init__(parent._author, timeout=120)
        self.parent = parent
        self._roles_by_id = {r.id: r for r in roles}
        self.selected_ids: list[int] = []
        attach_multi_role_select(
            self,
            roles,
            self._on_pick,
            placeholder="Select roles to delete…",
            min_values=0,
            select_row=0,
            nav_row=1,
        )

    async def _on_pick(
        self,
        interaction: discord.Interaction,
        role_ids: list[int],
    ) -> None:
        self.selected_ids = role_ids
        # Just record the selection; the Delete-Selected button drives the
        # confirmation. Ack without changing the message.
        await safe_defer(interaction)

    @discord.ui.button(
        label="🗑️ Delete Selected",
        style=discord.ButtonStyle.red,
        row=2,
    )
    async def confirm_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not await require_role_access(interaction):
            return
        if not self.selected_ids or any(
            rid not in self._roles_by_id for rid in self.selected_ids
        ):
            await interaction.response.send_message(
                "Pick at least one role from this list first.", ephemeral=True
            )
            return
        preview, controls = self.parent.review_delete(interaction, self.selected_ids)
        if controls is None:
            await interaction.response.send_message(embed=preview, ephemeral=True)
            return
        await interaction.response.edit_message(
            content=None, embed=preview, view=controls
        )


class _ConfirmDeleteView(BaseView):
    """Final confirm/cancel for a batched role delete."""

    def __init__(
        self, parent: ManagementPanel, reviewed: dict[int, tuple[str, int]]
    ) -> None:
        super().__init__(parent._author, timeout=60)
        self.parent = parent
        self.reviewed = reviewed.copy()
        self._spent = False

    @discord.ui.button(
        label="✅ Confirm delete",
        style=discord.ButtonStyle.red,
        row=0,
    )
    async def confirm(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if self._spent:
            await interaction.response.send_message("Already handled.", ephemeral=True)
            return
        self._spent = True
        if not await safe_defer(interaction, ephemeral=True):
            return
        deleted: list[str] = []
        failed: list[str] = []
        for rid, snapshot in self.reviewed.items():
            actor = resources.resolve_member(interaction.guild, interaction.user.id)
            if actor is None or interaction.guild.me is None:
                failed.append("Stopped. Cannot verify membership. Reopen `!roles`.")
                break
            if not member_has_perms_or_owner(
                interaction.user, manage_roles=True
            ) or not member_has_perms_or_owner(actor, manage_roles=True):
                failed.append(
                    "Stopped. You need Manage Roles. Reopen !roles after access is restored."
                )
                break
            role = resources.resolve_role(interaction.guild, role_id=rid)
            if role is None:
                failed.append(f"Role {rid} no longer exists")
                continue
            verdict = evaluate_role(role, bot_member=interaction.guild.me, actor=actor)
            if not verdict.ok:
                failed.append(
                    f"{role.name} ({verdict.reason}. {remedy_for(verdict.code)})"
                )
                continue
            if (role.name, len(role.members)) != snapshot:
                failed.append(f"Role {rid} changed. Reopen `!roles` for a new preview")
                continue
            name = f"{role.name} ({rid})"
            result = await RoleLifecycleService().apply(
                interaction.guild,
                RoleLifecycleRequest(operation="delete", role_id=role.id),
                actor,
                confirmed=True,
                actor_type="admin",
            )
            if result.outcome == SUCCESS:
                deleted.append(name)
            else:
                failed.append(f"{name} ({result.first_error})")
        parts: list[str] = []
        if deleted:
            parts.append(f"🗑️ Deleted {len(deleted)}: {', '.join(deleted)}.")
        if failed:
            parts.append(f"❌ Failed {len(failed)}: {'; '.join(failed)}.")
        outcome = " ".join(parts) or "Nothing deleted."
        if len(outcome.encode("utf-16-le")) > 4000:
            outcome = outcome[:940] + "… Reopen `!roles` to check the current list."
        # Replace the confirmation (and its buttons) with the outcome, so the
        # spent Confirm/Cancel pair can't be pressed again after success.
        try:
            await interaction.edit_original_response(
                content=outcome,
                allowed_mentions=discord.AllowedMentions.none(),
                embed=None,
                view=None,
            )
        except discord.HTTPException:
            await interaction.followup.send(
                outcome,
                allowed_mentions=discord.AllowedMentions.none(),
                ephemeral=True,
            )
        current = resources.resolve_member(interaction.guild, interaction.user.id)
        if current is not None and member_has_perms_or_owner(
            current, manage_roles=True
        ):
            await self.parent._rerender()
        self.stop()

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary, row=0)
    async def cancel(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if self._spent:
            await interaction.response.send_message("Already handled.", ephemeral=True)
            return
        self._spent = True
        await interaction.response.edit_message(
            content="Cancelled — no roles deleted.",
            embed=None,
            view=None,
        )
        self.stop()
