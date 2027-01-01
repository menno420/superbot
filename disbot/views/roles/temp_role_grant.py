"""Give a member a role for a limited time — the panel twin of ``!temprole``.

The 2026-12-21 re-test found temporary roles reachable only by command (Role
Hub showed "My Temp Roles" but no way to grant one). This view asks for the
three things the command takes — who, which role, how long — with pickers, then
grants through the same audited :func:`services.role_grants_service.grant_temp_role`.
"""

from __future__ import annotations

import discord

from core.runtime import resources
from services import role_grants_service
from utils.duration import format_duration
from utils.role_feasibility import evaluate_role, manageable_roles, remedy_for
from views.base import BaseView
from views.roles._helpers import require_role_access
from views.selectors import attach_role_select

# (label, seconds) — the common cases; the command still takes any duration.
DURATIONS: tuple[tuple[str, int], ...] = (
    ("30 minutes", 30 * 60),
    ("1 hour", 60 * 60),
    ("2 hours", 2 * 60 * 60),
    ("1 day", 24 * 60 * 60),
    ("3 days", 3 * 24 * 60 * 60),
    ("7 days", 7 * 24 * 60 * 60),
    ("30 days", 30 * 24 * 60 * 60),
)


def build_temp_grant_embed(
    member: discord.abc.User | None,
    role: discord.Role | None,
    seconds: int | None,
) -> discord.Embed:
    """Show the three choices so far and what pressing Give will do."""

    def _val(x: object | None) -> str:
        return str(x) if x else "_not chosen yet_"

    embed = discord.Embed(
        title="⏳ Give a temporary role",
        description=(
            "Pick a member, a role and how long. SuperBot checks for expired "
            f"timers every {role_grants_service.SWEEP_MINUTES} minutes. "
            "If removal is uncertain, a server admin can open Roles → Diagnostics "
            "→ Review timers. "
            "Closing a timer there leaves current access unchanged."
        ),
        color=discord.Color.blurple(),
    )
    embed.add_field(
        name="Member", value=_val(getattr(member, "mention", None)), inline=True
    )
    embed.add_field(
        name="Role", value=_val(getattr(role, "mention", None)), inline=True
    )
    embed.add_field(
        name="For",
        value=_val(format_duration(seconds) if seconds else None),
        inline=True,
    )
    embed.set_footer(text="Command version: !temprole @member 2h @role")
    return embed


class TempRoleGrantView(BaseView):
    """Member picker + role picker + duration picker + Give button."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild: discord.Guild,
    ) -> None:
        super().__init__(author, timeout=300)
        self.guild = guild
        self.member: discord.Member | None = None
        self.role: discord.Role | None = None
        self.seconds: int | None = None

        member_select: discord.ui.UserSelect = discord.ui.UserSelect(
            placeholder="Who gets the role?",
            min_values=1,
            max_values=1,
            row=0,
        )

        async def _on_member(interaction: discord.Interaction) -> None:
            picked = member_select.values[0] if member_select.values else None
            self.member = picked if isinstance(picked, discord.Member) else None
            await self._rerender(interaction)

        member_select.callback = _on_member  # type: ignore[method-assign]
        self.add_item(member_select)

        roles, _excluded = manageable_roles(
            reversed(guild.roles),
            bot_member=guild.me,
            actor=author,
        )
        self.has_roles = bool(roles)
        if roles:
            attach_role_select(
                self,
                roles,
                self._on_role,
                placeholder="Which role?",
                select_row=1,
                nav_row=2,
            )

        duration_select: discord.ui.Select = discord.ui.Select(
            placeholder="For how long?",
            options=[
                discord.SelectOption(label=label, value=str(secs))
                for label, secs in DURATIONS
            ],
            row=3,
        )

        async def _on_duration(interaction: discord.Interaction) -> None:
            self.seconds = int(duration_select.values[0])
            await self._rerender(interaction)

        duration_select.callback = _on_duration  # type: ignore[method-assign]
        self.add_item(duration_select)

    def build_embed(self) -> discord.Embed:
        return build_temp_grant_embed(self.member, self.role, self.seconds)

    async def _rerender(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_role(self, interaction: discord.Interaction, role_id: int) -> None:
        self.role = resources.resolve_role(self.guild, role_id=role_id)
        await self._rerender(interaction)

    @discord.ui.button(label="✅ Give role", style=discord.ButtonStyle.green, row=4)
    async def give_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not await require_role_access(interaction):
            return
        member, role, seconds = self.member, self.role, self.seconds
        if member is None or role is None or not seconds:
            missing = [
                name
                for name, value in (
                    ("a member", member),
                    ("a role", role),
                    ("a duration", seconds),
                )
                if not value
            ]
            await interaction.response.send_message(
                "Pick " + ", ".join(missing) + " first.",
                ephemeral=True,
            )
            return
        role = resources.resolve_role(interaction.guild, role_id=role.id)
        if role is None:
            await interaction.response.send_message(
                "That role no longer exists. Reopen `!roles` and choose another.",
                ephemeral=True,
            )
            return
        verdict = evaluate_role(
            role, bot_member=interaction.guild.me, actor=interaction.user
        )
        if not verdict.ok:
            await interaction.response.send_message(
                f"{verdict.reason}. {remedy_for(verdict.code)}", ephemeral=True
            )
            return
        try:
            expires = await role_grants_service.grant_temp_role(
                self.guild,
                member,
                role,
                seconds=seconds,
                actor_id=interaction.user.id,
            )
        except role_grants_service.GrantUnavailableError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        except discord.Forbidden:
            await interaction.response.send_message(
                "❌ Discord refused — move SuperBot's role above this role in "
                "Server Settings → Roles, then try again.",
                ephemeral=True,
            )
            return
        await interaction.response.edit_message(
            content=(
                f"✅ Gave {member.mention} **{role.name}** for "
                f"{format_duration(seconds)} — expires "
                f"<t:{int(expires.timestamp())}:R>. Removal checks run every "
                f"{role_grants_service.SWEEP_MINUTES} minutes. "
                "Server admins can review interrupted removals in Roles → Diagnostics."
            ),
            embed=None,
            view=None,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        self.stop()
