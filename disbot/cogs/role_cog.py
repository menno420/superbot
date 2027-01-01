from __future__ import annotations

import logging
from types import SimpleNamespace

import discord
from discord.ext import commands, tasks

from core.runtime import panel_manager, resources, usage
from core.runtime.permission_checks import (
    admin_or_owner,
    member_has_perms_or_owner,
    perms_or_owner,
)
from services import reaction_role_service, role_automation
from services.lifecycle import SUCCESS
from services.role_lifecycle_service import RoleLifecycleRequest, RoleLifecycleService
from utils import db
from utils.db import role_grants
from utils.db.roles import ThresholdConflictError
from utils.guild_config_accessors import invalidate_xp_threshold_roles
from utils.helpers import normalize_name
from utils.membership import note_departure, same_membership
from utils.ui_constants import ROLE_COLOR
from views.private_panel import launch_private, private_report
from views.roles import role_menu_counter
from views.roles._helpers import _find_role_normalized, _parse_color, role_write_target
from views.roles.hub_panel import (  # noqa: F401 — re-exported for callers/tests
    RoleHubPanelView,
    _build_role_hub_embed,
    _CtxAdapter,
)
from views.roles.reaction_panel import (
    build_reaction_role_menu,
    open_reaction_roles_panel,
)

logger = logging.getLogger("bot")


def _format_role_check_result(result: role_automation.ApplyResult) -> str:
    """Operator-facing summary of a time-role reconciliation run.

    Surfaces failures (with their classified cause) instead of the old
    success-only line that reported "0 assignment(s) made" while every member
    silently 403'd — the signal that hid the role-automation degradation.
    """
    if not result.failed:
        return f"✅ Role check complete — {result.succeeded} assignment(s) made."
    return (
        f"⚠️ Role check complete — {result.succeeded} made, "
        f"{result.failed} failed ({role_automation.summarize_failures(result)}).\n"
        "Open **!roles → 🔧 Diagnostics** to see what's blocking role automation."
    )


class RoleCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.role_check.start()

    async def cog_load(self) -> None:
        from cogs.role.schemas import register_schemas

        register_schemas()  # role-automation stacking toggles (Settings hub).
        self._reaction_menu = build_reaction_role_menu()
        self.bot.tree.add_command(self._reaction_menu)

    def cog_unload(self) -> None:
        self.role_check.cancel()
        self.bot.tree.remove_command(
            self._reaction_menu.name, type=self._reaction_menu.type
        )

    # ------------------------------------------------------------------ background loop

    @tasks.loop(hours=24)
    async def role_check(self) -> None:
        for guild in list(self.bot.guilds):
            try:
                with usage.scheduled("roles.daily", guild.id):
                    await self._assign_roles(guild)
            except Exception:
                logger.exception("Daily role check failed in guild=%s", guild.id)

    @role_check.before_loop
    async def before_role_check(self) -> None:
        await self.bot.wait_until_ready()

    # ------------------------------------------------------------------ core assignment logic

    async def _assign_roles(
        self,
        guild: discord.Guild,
        ctx: commands.Context = None,
    ) -> int:
        """Assign time-based roles to all members.

        Returns the count of successful assignments. Delegates the
        decision + mutation to
        :mod:`services.role_automation` so that audit events
        (``audit.action_recorded``) are emitted for every change and
        the guild-wide batch shares logic with
        :meth:`on_member_join`.
        """
        thresholds = await db.get_role_thresholds(guild.id)
        threshold_objs = role_automation.time_thresholds_from_rows(thresholds or [])
        if not threshold_objs:
            if ctx:
                await private_report(
                    ctx,
                    "✅ Role check complete — 0 assignment(s) made.",
                    permission="administrator",
                )
            return 0

        from services import role_exemption_service, role_grants_service

        exempt = await role_exemption_service.get_exempt_role_ids(guild.id)
        keep_previous = await role_exemption_service.time_roles_stack(guild.id)

        timed = await role_grants.timed_roles(guild.id)
        members, unread = await role_grants_service.batch_members(guild)
        assignments = role_automation.compute_assignments(
            SimpleNamespace(roles=guild.roles, members=members.values()),
            threshold_objs,
            timed=timed,
            exempt_role_ids=exempt.time,
            keep_previous_tier=keep_previous,
        )
        result = await role_automation.apply(
            guild,
            assignments,
            actor_id=None,
            actor_type="system",
        )

        if ctx:
            summary = _format_role_check_result(result)
            if unread:
                if not result.failed:
                    summary = f"{result.succeeded} assignment(s) made."
                summary += f"\n⚠️ I couldn't check {unread} member(s). Try again."
            await private_report(ctx, summary, permission="administrator")
        return result.succeeded

    # ------------------------------------------------------------------ primary commands

    @commands.command(name="roles")
    async def roles_hub(self, ctx: commands.Context) -> None:
        """Open the role management hub."""
        view = RoleHubPanelView.for_actor(ctx.author)
        embed = view.build_embed()
        msg = await panel_manager.get_or_render_panel(ctx, "role", embed, view)
        view.message = msg

    async def build_help_menu_view(
        self,
        interaction: discord.Interaction,
    ) -> tuple[discord.Embed, discord.ui.View]:
        """Help-menu direct-navigation hook (returns the role management hub)."""
        view = RoleHubPanelView.for_actor(interaction.user)
        return view.build_embed(), view

    @commands.command(name="rolesettings")
    @admin_or_owner()
    async def rolesettings(self, ctx: commands.Context) -> None:
        """Open the role management hub (alias for !roles)."""
        await ctx.invoke(self.roles_hub)

    @commands.command(
        name="roleinfo",
        aliases=["ri"],
        help="Show a role's details. Usage: !roleinfo <@role|name|id>",
    )
    @commands.guild_only()
    async def roleinfo(self, ctx: commands.Context, *, role: discord.Role) -> None:
        """Read-only role detail card — the role sibling of !channelinfo / !info user.

        Member-tier and read-only (no mutation, so no audited seam): anyone can
        look up a role's colour, member count, position, flags, and notable
        permissions. Closes the assessment punch-list's "utility roleinfo" gap.
        The rendering lives in ``views.roles.role_info`` (the cog stays a thin
        resolve → render → send wrapper).
        """
        from views.roles.role_info import build_role_info_embed

        embed = build_role_info_embed(role, requested_by=ctx.author)
        await ctx.send(embed=embed)

    # ------------------------------------------------------------------ compatibility aliases (hidden)

    @commands.command(name="rolemenu", aliases=["selfroles"])
    @perms_or_owner(manage_roles=True)
    async def rolemenu(self, ctx: commands.Context) -> None:
        """Build a self-assign role menu (dropdown or buttons) for members."""
        from views.roles.role_menu_builder import RoleMenuListView

        view = RoleMenuListView(
            ctx.author,
            ctx.guild,
            ctx.channel,
            parent=RoleHubPanelView.for_actor(ctx.author),
        )
        embed = await view.build_embed()
        embed.set_footer(text="Everyone here can see the draft. Only you can edit it.")
        view.message = await panel_manager.get_or_render_panel(ctx, "role", embed, view)

    @commands.command(
        name="rolecreator",
        hidden=True,
        extras={"classification": "legacy_duplicate"},
    )
    @perms_or_owner(manage_roles=True)
    async def rolecreator(self, ctx: commands.Context) -> None:
        """Open the role hub (use !roles instead)."""
        await ctx.invoke(self.roles_hub)

    @commands.command(name="assignroles")
    @admin_or_owner()
    async def assign_roles_cmd(self, ctx: commands.Context) -> None:
        """Manually run time-based role assignment for all members."""
        await ctx.send("🔄 Running role assignment…")
        await self._assign_roles(ctx.guild, ctx)

    @commands.command(
        name="createrole",
        hidden=True,
        extras={"classification": "panel_action"},
    )
    @perms_or_owner(manage_roles=True)
    async def createrole(
        self,
        ctx: commands.Context,
        name: str,
        color: str = "000000",
        hoist: str = "no",
    ) -> None:
        """Create a role (use !roles → Create instead)."""
        try:
            col = _parse_color(color)
        except (ValueError, OverflowError):
            await ctx.send(
                "❌ Invalid color — use a hex code like `#3498db`.",
                delete_after=10,
            )
            return
        do_hoist = hoist.lower() in ("yes", "true", "1", "y")
        result = await RoleLifecycleService().apply(
            ctx.guild,
            RoleLifecycleRequest(
                operation="create",
                name=name,
                color=col,
                hoist=do_hoist,
            ),
            ctx.author,
            actor_type="admin",
        )
        if result.outcome == SUCCESS:
            await private_report(
                ctx,
                f"✅ Created role **{result.steps[0].target_name}**.",
                permission="manage_roles",
            )
        else:
            await private_report(
                ctx,
                f"❌ Could not create role: {result.first_error}",
                permission="manage_roles",
            )

    @commands.command(
        name="deleterole",
        hidden=True,
        extras={"classification": "panel_action"},
    )
    @perms_or_owner(manage_roles=True)
    async def deleterole(self, ctx: commands.Context, *, role: str) -> None:
        """Delete a role by name or mention."""
        from views.roles.management_panel import ManagementPanel

        target = await role_write_target(ctx, role)
        if target is None:
            return
        role_id = target.id

        async def build(
            interaction: discord.Interaction,
        ) -> tuple[discord.Embed, discord.ui.View | None]:
            return ManagementPanel(ctx).review_delete(interaction, role_id)

        await launch_private(ctx, build, permission="manage_roles")

    @commands.command(
        name="setrole",
        hidden=True,
        extras={"classification": "panel_action"},
    )
    @admin_or_owner()
    async def setrole(
        self,
        ctx: commands.Context,
        days: int,
        *,
        role_name: str,
    ) -> None:
        """Add or update a time-based role threshold."""
        if days < 0:
            await ctx.send("Days must be 0 or greater.", delete_after=5)
            return
        key = normalize_name(role_name)
        if sum(normalize_name(r.name) == key for r in ctx.guild.roles) > 1:
            await ctx.send(
                "Several roles match that name. Choose one in `!roles` → Time Roles.",
                delete_after=20,
            )
            return
        discord_role = _find_role_normalized(ctx.guild, role_name)
        store_name = discord_role.name if discord_role else role_name
        # Audited seam (P0C): route through role_automation so the change is
        # audited. role_id is captured when the named role resolves (rename-safe);
        # the legacy free-text path keeps a name-only write (role_id=None).
        try:
            await role_automation.set_time_threshold(
                guild_id=ctx.guild.id,
                role_id=discord_role.id if discord_role else None,
                role_name=store_name,
                days=days,
                actor_id=ctx.author.id,
            )
        except ThresholdConflictError as exc:
            await private_report(ctx, str(exc), permission="administrator")
            return
        await private_report(
            ctx,
            f"✅ Role **{store_name}** will be assigned after **{days}** day(s).",
            permission="administrator",
        )

    @commands.command(
        name="unsetrole",
        hidden=True,
        extras={"classification": "panel_action"},
    )
    @admin_or_owner()
    async def unsetrole(self, ctx: commands.Context, *, role_name: str) -> None:
        """Remove a role from time-based assignment."""
        thresholds = await db.get_role_thresholds(ctx.guild.id)
        key = normalize_name(role_name)
        matches = [
            r
            for r in thresholds
            if normalize_name(r["role_name"]) == key and role_automation.is_time_tier(r)
        ]
        live = [r for r in ctx.guild.roles if normalize_name(r.name) == key]
        if len(matches) > 1:
            await ctx.send(
                "Several time rules match. Choose one in `!roles` → Time Roles.",
                delete_after=20,
            )
            return
        if not matches or len(live) > 1:
            await ctx.send(
                "Choose a single time rule in `!roles` → Time Roles.",
                delete_after=20,
            )
            return
        match = matches[0]["role_name"]
        role_id = matches[0].get("role_id")
        if role_id is not None and (not live or live[0].id != role_id):
            await ctx.send(
                "The role changed. Check its ID in `!roles` → Time Roles.",
                delete_after=20,
            )
            return
        # Audited seam: the field-specific clear (preserves any XP config on the
        # row; drops it only when no automation remains) + audit emit live in
        # role_automation. The cache invalidate also runs there; this local call
        # keeps the cog's invalidator wiring pinned by test_xp_cog_caching.
        try:
            await role_automation.clear_time_threshold(
                guild_id=ctx.guild.id,
                role_name=match,
                role_id=role_id,
                actor_id=ctx.author.id,
            )
        except ThresholdConflictError as exc:
            await private_report(ctx, str(exc), permission="administrator")
            return
        invalidate_xp_threshold_roles(ctx.guild.id)
        await private_report(
            ctx,
            f"✅ Removed **{match}** from time-based assignment.",
            permission="administrator",
        )

    @commands.command(
        name="debugroles",
        hidden=True,
        extras={"classification": "internal_admin"},
    )
    @admin_or_owner()
    async def debug_roles(self, ctx: commands.Context) -> None:
        """Print all role names for verification."""
        names = [r.name for r in ctx.guild.roles]
        await private_report(ctx, f"Roles: {', '.join(names)}")

    @commands.command(
        name="refreshmembers",
        hidden=True,
        extras={"classification": "internal_admin"},
    )
    @admin_or_owner()
    async def refresh_members(self, ctx: commands.Context) -> None:
        """Force-fetch all members from Discord."""
        await ctx.guild.chunk()
        await ctx.send("✅ Member list refreshed.")

    # ------------------------------------------------------------------ reaction role system

    @commands.Cog.listener()
    async def on_raw_message_delete(
        self, payload: discord.RawMessageDeleteEvent
    ) -> None:
        if payload.guild_id:
            await reaction_role_service.menu_posts_deleted(
                payload.guild_id, payload.channel_id, [payload.message_id]
            )

    @commands.Cog.listener()
    async def on_raw_bulk_message_delete(
        self, payload: discord.RawBulkMessageDeleteEvent
    ) -> None:
        if payload.guild_id:
            await reaction_role_service.menu_posts_deleted(
                payload.guild_id, payload.channel_id, list(payload.message_ids)
            )

    @commands.Cog.listener()
    async def on_raw_member_remove(self, payload: discord.RawMemberRemoveEvent) -> None:
        note_departure(payload.guild_id, payload.user.id)

    @commands.Cog.listener()
    async def on_raw_reaction_add(
        self,
        payload: discord.RawReactionActionEvent,
    ) -> None:
        if payload.user_id == self.bot.user.id:
            return
        guild = self.bot.get_guild(payload.guild_id)
        if not guild:
            return
        member = resources.resolve_member(guild, payload.user_id)
        if not member or member.bot:
            return
        # An old add can reach the listener after the cache already changed.
        who = (guild.id, payload.user_id)
        if payload.member is None or not same_membership(
            payload.member.joined_at, member.joined_at, who
        ):
            return
        joined_at = member.joined_at
        # The audited service owns mode enforcement (normal/unique/verify) and
        # the per-guild reaction_roles_enabled gate; the cog only strips the
        # reaction afterward for verify mode (so the message stays clean).
        _outcome, strip_reaction = await reaction_role_service.handle_reaction_add(
            guild,
            member,
            payload.message_id,
            str(payload.emoji),
        )
        if strip_reaction and joined_at is not None:
            current = resources.resolve_member(guild, payload.user_id)
            if current is not None and same_membership(
                current.joined_at, joined_at, who
            ):
                await self._strip_reaction(payload, current)

    @commands.Cog.listener()
    async def on_raw_reaction_remove(
        self,
        payload: discord.RawReactionActionEvent,
    ) -> None:
        guild = self.bot.get_guild(payload.guild_id)
        if not guild:
            return
        member = resources.resolve_member(guild, payload.user_id)
        if not member or member.bot:
            return
        await reaction_role_service.handle_reaction_remove(
            guild,
            member,
            payload.message_id,
            str(payload.emoji),
        )

    async def _strip_reaction(
        self,
        payload: discord.RawReactionActionEvent,
        member: discord.Member,
    ) -> None:
        """Remove a member's reaction (verify mode keeps the message clean)."""
        channel = self.bot.get_channel(payload.channel_id)
        if not isinstance(channel, discord.abc.Messageable):
            return
        try:
            await channel.get_partial_message(payload.message_id).remove_reaction(
                payload.emoji,
                member,
            )
        except (discord.Forbidden, discord.NotFound, discord.HTTPException):
            pass

    @commands.command(name="reactroles", aliases=["reactionroles", "reaktionsrollen"])
    @perms_or_owner(manage_roles=True)
    async def setup_reaction_roles(
        self,
        ctx: commands.Context,
        message_id: int | None = None,
        emoji: str | None = None,
        *,
        role: str | None = None,
    ) -> None:
        """Attach a reaction role. Usage: !reactroles <message_id> <emoji> <@role> (alone: menus)"""
        if message_id is None or emoji is None or role is None:
            if message_id is not None:
                await open_reaction_roles_panel(
                    ctx, partial=True, message_id=message_id, emoji=emoji
                )
            else:
                await open_reaction_roles_panel(ctx, partial=False)
            return
        target = await role_write_target(ctx, role)
        if target is None:
            return
        try:
            message = await ctx.fetch_message(message_id)
        except discord.NotFound:
            await ctx.send("❌ Message not found in this channel.", delete_after=8)
            return
        except discord.Forbidden:
            await ctx.send("❌ I can't read that message.", delete_after=8)
            return

        from views.roles.reaction_panel import can_bind

        actor = resources.resolve_member(ctx.guild, ctx.author.id)
        if actor is None or not member_has_perms_or_owner(actor, manage_roles=True):
            await ctx.send("You need Manage Roles to bind reactions.", delete_after=12)
            return
        current = resources.resolve_role(ctx.guild, role_id=target.id)
        if current is None or not can_bind(ctx.guild, actor, current):
            await ctx.send(
                "Choose a non-staff role below both your highest role and mine.",
                delete_after=12,
            )
            return
        await reaction_role_service.bind_emoji(
            ctx.guild.id,
            message_id,
            emoji,
            current.id,
            actor_id=actor.id,
        )
        try:
            await message.add_reaction(emoji)
        except discord.HTTPException:
            await private_report(
                ctx,
                "⚠️ Role saved, but I couldn't add the reaction (invalid emoji?).",
                permission="manage_roles",
            )
            return
        await private_report(
            ctx,
            f"✅ Reaction role set: reacting with {emoji} assigns "
            f"**{current.name}** (ID {current.id}).",
            permission="manage_roles",
        )

    @commands.command(name="removereactrole")
    @perms_or_owner(manage_roles=True)
    async def remove_reaction_role(
        self,
        ctx: commands.Context,
        message_id: int,
        emoji: str,
    ) -> None:
        """Remove a reaction role binding. Usage: !removereactrole <message_id> <emoji>"""
        removed = await reaction_role_service.unbind_emoji(
            ctx.guild.id,
            message_id,
            emoji,
            actor_id=ctx.author.id,
        )
        await private_report(
            ctx,
            (
                f"✅ Reaction role for {emoji} on that message removed."
                if removed
                else "No link removed. Check the latest bindings with !listreactroles."
            ),
            permission="manage_roles",
        )

    @commands.command(name="listreactroles")
    @perms_or_owner(manage_roles=True)
    async def list_reaction_roles(self, ctx: commands.Context) -> None:
        """List all active reaction roles in this server."""
        rows = await reaction_role_service.list_bindings(ctx.guild.id)
        if not rows:
            await private_report(
                ctx, "No reaction roles configured.", permission="manage_roles"
            )
            return
        lines = []
        for r in rows:
            role = resources.resolve_role(ctx.guild, role_id=r["role_id"])
            role_str = role.mention if role else f"<deleted role {r['role_id']}>"
            lines.append(f"Message `{r['message_id']}` · {r['emoji']} → {role_str}")
        embed = discord.Embed(
            title="⚙️ Reaction Roles",
            description="\n".join(lines),
            color=ROLE_COLOR,
        )
        await private_report(ctx, embed=embed, permission="manage_roles")

    # All assignment paths (including manual Discord changes, reactions,
    # expiry and rewards) update the member cache via these same events.
    @commands.Cog.listener()
    async def on_member_update(
        self, before: discord.Member, after: discord.Member
    ) -> None:
        changed = {r.id for r in before.roles} ^ {r.id for r in after.roles}
        role_menu_counter.roles_changed(after.guild, list(changed))

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        role_menu_counter.roles_changed(
            member.guild, [r.id for r in member.roles if r.id != member.guild.id]
        )

    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role) -> None:
        # A new menu can reach Discord before its new roles reach our cache.
        role_menu_counter.roles_changed(role.guild, [role.id], labels=True)

    @commands.Cog.listener()
    async def on_guild_role_update(
        self, before: discord.Role, after: discord.Role
    ) -> None:
        if before.name != after.name:
            role_menu_counter.roles_changed(after.guild, [after.id], labels=True)
        await reaction_role_service.warn_staff_gain(self.bot, before, after)

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role) -> None:
        role_menu_counter.roles_changed(role.guild, [role.id], labels=True)

    @commands.Cog.listener()
    async def on_guild_available(self, guild: discord.Guild) -> None:
        # Membership may have changed while the worker was disconnected.
        role_menu_counter.roles_changed(guild, None)

    # ------------------------------------------------------------------ on_member_join

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        role_menu_counter.roles_changed(
            member.guild, [r.id for r in member.roles if r.id != member.guild.id]
        )
        if member.bot:
            return
        thresholds = await db.get_role_thresholds(member.guild.id)
        if not thresholds:
            return

        # XP-only rows are skipped; XP+time rows are granted by days but never
        # stripped on time grounds (see role_automation.time_thresholds_from_rows).
        threshold_objs = role_automation.time_thresholds_from_rows(thresholds)
        from services import role_exemption_service

        exempt = await role_exemption_service.get_exempt_role_ids(member.guild.id)
        keep_previous = await role_exemption_service.time_roles_stack(member.guild.id)
        plan = role_automation.explain_assignment_for(
            member.guild,
            member,
            threshold_objs,
            timed=await role_grants.timed_roles(member.guild.id, member.id),
            exempt_role_ids=exempt.time,
            keep_previous_tier=keep_previous,
        )
        if plan is None:
            return
        result = await role_automation.apply(
            member.guild,
            (plan,),
            actor_id=None,
            actor_type="system",
        )
        if result.failed:
            # Don't swallow a join-time failure: log it (WARNING — a single
            # member, not a flood) with the classified cause so an operator
            # isn't left guessing why a new member never got their role.
            logger.warning(
                "on_member_join: role assignment failed for member=%s in guild=%s — %s",
                member.id,
                member.guild.id,
                role_automation.summarize_failures(result),
            )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(RoleCog(bot))
    logger.info("RoleCog loaded.")
