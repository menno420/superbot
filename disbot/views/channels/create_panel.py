"""Channel-creation sub-panel + its supporting category / modal widgets.

A ``_CreateSubView`` opens from the main hub's "Create Channel" button.
The view holds a multi-select **name** picker (preset names) plus any
free-form names added through ``_CustomNameModal``, and a single
**category** selection.  Pressing "Create Channel" creates *every* chosen
name under that one category in a single pass (audit P1-10 — the
create-side sibling of the restrict/delete/visibility multi-select
panels), then summarises the per-channel outcome.

The category picker stays single-select on purpose: a batch of channels
shares one category.  It is the shared windowed
``views.paginated_select.attach_windowed_select`` (◀/▶ nav over a long
category list — no front-truncation, the #1040 class).  ``_CustomNameModal``
edits the custom list without disturbing the preset selection.
"""

from __future__ import annotations

import asyncio
import logging

import discord
from discord.ext import commands

from core.runtime.interaction_helpers import safe_defer
from core.runtime.panel_recovery import restore_parent_or_send_fresh
from services.channel_lifecycle_service import ChannelLifecycleService
from services.lifecycle import BLOCKED
from utils.ui_constants import ERROR_COLOR, SUCCESS_COLOR, WARNING_COLOR
from views.base import BaseView, interaction_is_admin
from views.channels._helpers import _CATEGORY_PRESETS, _NAME_PRESETS
from views.navigation import attach_back_button
from views.paginated_select import attach_windowed_select
from views.selectors import attach_multi_select

logger = logging.getLogger("bot")


class _CreateSubView(BaseView):
    """Channel-creation sub-panel: multi-name picker + single category."""

    REQUIRED_PERMISSION = "administrator"

    def __init__(
        self,
        ctx: commands.Context,
        *,
        manager_message: discord.Message | None,
    ):
        super().__init__(ctx.author, timeout=120)
        self.ctx = ctx
        self.manager_message = manager_message
        # Two name sources composed into ``all_names``: preset multi-select
        # + free-form modal entries.
        self.selected_presets: list[str] = []
        self.custom_names: list[str] = []
        self.chosen_cat: str | None = None
        self._applying = False
        self._categories = {c.name: c.id for c in ctx.guild.categories}

        # Category options: existing guild categories first, then presets.
        # Windowed below (◀/▶) — no front-truncation, so a guild with many
        # categories keeps every one selectable (the #1040 class).
        existing_cats = list(self._categories)
        cat_options = [
            discord.SelectOption(label=c, description="Existing category")
            for c in existing_cats
        ]
        for p in _CATEGORY_PRESETS:
            if p not in existing_cats:
                cat_options.append(
                    discord.SelectOption(label=p, description="New category"),
                )
        if not cat_options:
            cat_options = [discord.SelectOption(label=p) for p in _CATEGORY_PRESETS]

        # Name picker is the shared multi-select primitive.  ``min_values=0``
        # so an admin can rely solely on custom names; "Create" validates
        # that the composed set is non-empty.
        attach_multi_select(
            self,
            [discord.SelectOption(label=p, value=p) for p in _NAME_PRESETS],
            self._on_names_selected,
            placeholder="Pick one or more channel names…",
            min_values=0,
            select_row=0,
            nav_row=3,
        )
        attach_windowed_select(
            self,
            cat_options,
            self._on_category_picked,
            placeholder="Pick a category…",
            select_row=1,
            nav_row=4,
        )

        async def _build_parent(
            _interaction: discord.Interaction,
        ) -> tuple[discord.Embed, discord.ui.View]:
            from views.channels.main_panel import _ChannelManagerView

            manager = _ChannelManagerView(self.ctx)
            manager.message = self.manager_message
            return manager.build_embed(), manager

        attach_back_button(
            self,
            label="↩️ Back",
            custom_id="channels:create:back",
            parent_builder=_build_parent,
            row=2,
        )

    @property
    def all_names(self) -> list[str]:
        """Preset + custom names, de-duplicated, order preserved."""
        ordered: dict[str, None] = {}
        for name in [*self.selected_presets, *self.custom_names]:
            ordered[name] = None
        return list(ordered)

    async def _on_names_selected(
        self,
        interaction: discord.Interaction,
        values: list[str],
    ) -> None:
        self.selected_presets = values
        try:
            await interaction.response.edit_message(
                embed=self.build_embed(),
                view=self,
            )
        except discord.HTTPException:
            await safe_defer(interaction)

    async def _on_category_picked(
        self,
        interaction: discord.Interaction,
        values: list[str],
    ) -> None:
        self.chosen_cat = values[0] if values else None
        try:
            await interaction.response.edit_message(
                embed=self.build_embed(),
                view=self,
            )
        except discord.HTTPException:
            await safe_defer(interaction)

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
        item: discord.ui.Item,
    ) -> None:
        logger.error("CreateSubView error on %s: %s", item, error, exc_info=True)
        msg = f"❌ {type(error).__name__}: {error}"
        try:
            if not interaction.response.is_done():
                await interaction.response.send_message(msg, ephemeral=True)
            else:
                await interaction.followup.send(msg, ephemeral=True)
        except Exception:
            pass

    def build_embed(self) -> discord.Embed:
        embed = discord.Embed(
            title="➕ Create Channel",
            description=(
                "Pick one or more names and a category, then press "
                "**Create Channel**.\n"
                "Use **Custom names** to paste or edit a list, one per line. Existing text channels in the same category stay unchanged."
            ),
            color=SUCCESS_COLOR,
        )
        names = self.all_names
        embed.add_field(
            name=f"Selected name{'s' if len(names) != 1 else ''}",
            value=(", ".join(f"`{n}`" for n in names) if names else "*(none)*"),
            inline=False,
        )
        embed.add_field(
            name="Selected category",
            value=(
                f"`{self.chosen_cat}` · inherits category permissions"
                if self.chosen_cat in self._categories
                else f"New · `{self.chosen_cat}` · server defaults, no privacy lock"
                if self.chosen_cat
                else "No category · server defaults, no privacy lock"
            ),
            inline=True,
        )
        return embed

    @discord.ui.button(
        label="Custom names",
        style=discord.ButtonStyle.grey,
        emoji="✏️",
        row=2,
    )
    async def custom_name_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ):
        await interaction.response.send_modal(_CustomNameModal(self))

    @discord.ui.button(
        label="Create Channel",
        style=discord.ButtonStyle.green,
        emoji="✅",
        row=2,
    )
    async def create_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        names = self.all_names
        if not names:
            await interaction.response.send_message(
                "Please select or enter at least one channel name first.",
                ephemeral=True,
            )
            return

        if not interaction_is_admin(interaction) or not interaction.guild:
            await interaction.response.send_message(
                "Channel setup access is required.", ephemeral=True
            )
            return
        if self._applying or self.is_finished():
            await interaction.response.send_message(
                "Already submitted. Check the channel list.", ephemeral=True
            )
            return
        guild = interaction.guild
        category_name = self.chosen_cat
        category_id = self._categories.get(category_name) if category_name else None
        if category_name:
            matches = [
                c.id
                for c in guild.categories
                if c.name.casefold() == category_name.casefold()
            ]
            if matches != ([category_id] if category_id is not None else []):
                await interaction.response.send_message(
                    "Category changed or ambiguous. Reopen Channels and check access before creating.",
                    ephemeral=True,
                )
                return
        existing = (
            {
                c.name.casefold()
                for c in guild.text_channels
                if c.category_id == category_id
            }
            if category_id or not category_name
            else set()
        )
        pending = [name for name in names if name.casefold() not in existing]
        if not pending:
            await interaction.response.send_message(
                "All selected text channels already exist here. Nothing changed.",
                ephemeral=True,
            )
            return
        taken = {c.name.casefold() for c in guild.channels}
        conflicts = [
            n
            for n in pending
            if n.casefold() in taken
            or (category_name and category_name.casefold() == n.casefold())
        ]
        if conflicts:
            await interaction.response.send_message(
                "Already used outside this selection. Change these names before creating: "
                + ", ".join(conflicts),
                ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return
        self._applying = True
        if not await safe_defer(interaction, ephemeral=True):
            self._applying = False
            return

        # Channel + category creation route through the audited lifecycle seam
        # (P0-4 PR 2, Q-0100). A category failure blocks the whole batch — every
        # channel would otherwise land in the wrong place.
        result = await ChannelLifecycleService().create_channels(
            guild,
            pending,
            interaction.user,
            category_id=category_id,
            category_name=None if category_id else category_name,
            actor_type="admin",
        )
        if result.outcome == BLOCKED:
            self._applying = False
            await interaction.followup.send(f"❌ {result.first_error}", ephemeral=True)
            return

        created: list[str] = []
        renamed: list[str] = []
        forbidden: list[str] = []
        failed: list[str] = []
        for step in result.steps:
            if step.ok:
                ch = guild.get_channel(step.target_id)
                mention = ch.mention if ch is not None else step.target_name
                created.append(mention)
                if ch is not None and ch.name != step.target_name:
                    renamed.append(f"`{step.target_name}` → {mention}")
            elif step.error == "missing permission":
                forbidden.append(step.target_name)
            else:
                logger.warning(
                    "Channel create failed | name=%r err=%s",
                    step.target_name,
                    step.error,
                )
                failed.append(step.target_name)

        result_embed = self._build_result_embed(
            created=created,
            renamed=renamed,
            forbidden=forbidden,
            failed=failed,
        )

        if len(pending) != len(names):
            result_embed.add_field(
                name="Already present", value=f"{len(names) - len(pending)} unchanged"
            )
        if forbidden or failed:
            await interaction.followup.send(embed=result_embed, ephemeral=True)
        for item in self.children:
            item.disabled = True

        # Result embed lives on the same parent message; recovery utility
        # falls back to sending a fresh message if the parent is gone.
        success_anchor = await restore_parent_or_send_fresh(
            interaction=interaction,
            parent_message=self.manager_message,
            channel=interaction.channel,
            embed=result_embed,
            view=self,
        )
        if success_anchor is None:
            await interaction.followup.send(embed=result_embed, ephemeral=True)

        self.stop()

        # Brief visual pause before restoring the manager panel
        await asyncio.sleep(2)
        from views.channels.main_panel import _ChannelManagerView

        manager = _ChannelManagerView(self.ctx)
        # Track whichever message currently hosts our success embed —
        # could be the original parent or the fresh fallback.
        restore_target = success_anchor or self.manager_message
        restored = await restore_parent_or_send_fresh(
            interaction=interaction,
            parent_message=restore_target,
            channel=interaction.channel,
            embed=manager.build_embed(),
            view=manager,
        )
        if restored is not None:
            manager.message = restored

    def _build_result_embed(
        self,
        *,
        created: list[str],
        renamed: list[str],
        forbidden: list[str],
        failed: list[str],
    ) -> discord.Embed:
        if not created:
            title, color = "❌ Creation Failed", ERROR_COLOR
        elif forbidden or failed:
            title, color = "➕ Creation Results", WARNING_COLOR
        else:
            title, color = "✅ Channels Created", SUCCESS_COLOR
        embed = discord.Embed(title=title, color=color)
        if created:
            in_cat = f" in **{self.chosen_cat}**" if self.chosen_cat else ""
            embed.add_field(
                name=f"✅ Created{in_cat}",
                value=", ".join(created),
                inline=False,
            )
        if renamed:
            embed.add_field(
                name="✏️ Renamed (name was taken / sanitised)",
                value="\n".join(renamed)[:1024],
                inline=False,
            )
        if forbidden:
            embed.add_field(
                name="🚫 Permission denied",
                value=", ".join(f"`{n}`" for n in forbidden),
                inline=False,
            )
        if failed:
            embed.add_field(
                name="⚠️ Failed",
                value=", ".join(f"`{n}`" for n in failed),
                inline=False,
            )
        embed.set_footer(text="Returning to the management panel…")
        return embed

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.red, emoji="❌", row=2)
    async def cancel_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        from views.channels.main_panel import _ChannelManagerView

        manager = _ChannelManagerView(self.ctx)
        manager.message = self.manager_message
        await interaction.response.edit_message(
            embed=manager.build_embed(),
            view=manager,
        )
        self.stop()


class _CustomNameModal(discord.ui.Modal, title="Custom text channels"):  # type: ignore[call-arg]
    channel_name = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="Names, one per line (up to 20)",
        style=discord.TextStyle.paragraph,
        placeholder="general-chat\ngame-night\nscreenshots",
        max_length=440,
    )
    category = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="New category (server defaults, not private)",
        required=False,
        max_length=100,
    )

    def __init__(self, view: _CreateSubView):
        super().__init__()
        self._view = view
        self.channel_name.default = "\n".join(view.custom_names)
        if view.chosen_cat and view.chosen_cat not in view._categories:
            self.category.default = view.chosen_cat

    async def on_submit(self, interaction: discord.Interaction):
        names = list(
            dict.fromkeys(
                "-".join(line.lower().split())
                for line in self.channel_name.value.splitlines()
                if line.strip()
            )
        )
        category = self.category.value.strip()
        if not names or len(names) > 20 or any(len(n) > 100 or "`" in n for n in names):
            await interaction.response.send_message(
                "Enter 1–20 names, each up to 100 characters without backticks.",
                ephemeral=True,
            )
            return
        if category and (
            "`" in category
            or any(
                c.name.casefold() == category.casefold()
                for c in self._view.ctx.guild.categories
            )
        ):
            await interaction.response.send_message(
                "Use a new name without backticks or choose an existing category in the picker.",
                ephemeral=True,
            )
            return
        if (
            self._view.is_finished()
            or self._view._applying
            or not interaction_is_admin(interaction)
        ):
            await interaction.response.send_message(
                "Reopen Channels with setup access.", ephemeral=True
            )
            return
        if not await safe_defer(interaction):
            return
        self._view.custom_names = names
        if category:
            self._view.chosen_cat = category
        await restore_parent_or_send_fresh(
            interaction=interaction,
            parent_message=self._view.manager_message or interaction.message,
            channel=interaction.channel,
            embed=self._view.build_embed(),
            view=self._view,
        )
