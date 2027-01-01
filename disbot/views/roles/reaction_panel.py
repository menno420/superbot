"""Interactive reaction-role panel (overhaul PR 3).

Converts the old read-only ``ReactionRolesPanel`` (display + refresh only) into a
full add / remove / mode editor for the **legacy emoji** surface, closing the
``ui-view-adoption-audit`` P1 "hand-rolled, display-only" finding. Every write
routes through the audited :mod:`services.reaction_role_service` (no DB writes in
views, per ``docs/architecture.md``); authority (``manage_roles``) is re-checked at
callback time (``.claude/rules/discord-views.md``).

The modern button/dropdown **role menus** keep their own builder (the 🛠️ Role
Menus entry → ``role_menu_builder``); this panel owns the emoji bindings + Carl's
per-message modes (normal / unique / verify).
"""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from core.runtime import resources
from core.runtime.permission_checks import member_has_perms_or_owner
from utils.emoji_tokens import parse_emotes
from utils.membership import same_membership
from utils.ui_constants import ROLE_COLOR
from views.base import BaseView
from views.navigation import attach_back_button, back_to
from views.paginated_select import PaginatedSelectView
from views.selectors import attach_role_select

_MODE_LABEL = {
    "normal": "Normal — react adds, un-react removes",
    "unique": "Unique — one role per message, older reactions stay highlighted",
    "verify": "Verify — add-only, reaction removed",
}


def can_bind(
    guild: discord.Guild, actor: discord.Member | discord.User, role: discord.Role
) -> bool:
    from utils.role_feasibility import evaluate_role
    from utils.role_menu_draft import staff_power

    return (
        isinstance(actor, discord.Member)
        and actor.guild.id == guild.id == role.guild.id
        and not staff_power(role)
        and evaluate_role(role, bot_member=guild.me, actor=actor).ok
    )


def _can_manage(interaction: discord.Interaction) -> bool:
    # Owner OR manage_roles (admins implicitly hold manage_roles). Q-0212.
    return member_has_perms_or_owner(interaction.user, manage_roles=True)


async def _deny(interaction: discord.Interaction) -> None:
    await interaction.response.send_message(
        "You need the **Manage Roles** permission to do that.",
        ephemeral=True,
    )


class ReactionRolesPanel(BaseView):
    """Add / remove / mode editor for a guild's emoji reaction-role bindings."""

    def __init__(
        self,
        ctx: commands.Context,
        parent: BaseView | None = None,
        *,
        summary: bool = False,
    ) -> None:
        super().__init__(ctx.author, timeout=300)
        self.ctx = ctx
        self.summary = summary
        self.target_id: int | None = None
        self.target_emoji: str | None = None
        self.parent = parent

        if parent is not None:
            attach_back_button(
                self,
                label="↩ Back",
                custom_id="role:reaction:back",
                parent_builder=back_to(parent),
                row=2,
            )

    # -- presentation -------------------------------------------------------

    async def build_embed(self) -> discord.Embed:
        from services import reaction_role_service

        rows = await reaction_role_service.list_bindings(self.ctx.guild.id)
        modes = await reaction_role_service.list_message_modes(self.ctx.guild.id)
        menus = await reaction_role_service.list_menus(self.ctx.guild.id)

        embed = discord.Embed(title="💬 Reaction Roles", color=ROLE_COLOR)
        dead = 0
        if rows and self.summary:
            embed.description = (
                f"Emoji choices set up: {len(rows)}. "
                "**Remove** opens a private list. Picking an item removes it."
            )
        elif rows:
            lines = []
            for r in rows:
                role = resources.resolve_role(self.ctx.guild, role_id=r["role_id"])
                if role is None:
                    dead += 1
                role_str = role.mention if role else f"*(deleted role {r['role_id']})*"
                lines.append(f"`{r['message_id']}` · {r['emoji']} → {role_str}")
            embed.description = "\n".join(lines)[:4096]
        else:
            embed.description = (
                "No emoji reaction roles yet.\n\n"
                "Choose **➕ Add** to give members a role when they react to a message. "
                "Create a button or dropdown menu with **🛠️ Role Menus** or `!rolemenu`."
            )
        if modes and not self.summary:
            embed.add_field(
                name="⚙️ Message modes",
                value="\n".join(f"`{mid}` → **{mode}**" for mid, mode in modes.items())[
                    :1024
                ],
                inline=False,
            )
        embed.add_field(
            name="🛠️ Role menus",
            value=(
                f"{len(menus)} button/dropdown menu(s) configured."
                if menus
                else "None yet — tap **🛠️ Role Menus** to build one."
            ),
            inline=False,
        )
        if dead:
            embed.add_field(
                name="⚠️ Needs cleanup",
                value=(
                    f"{dead} binding(s) point to a **deleted role** — tap "
                    "**🧹 Clean up** to remove them."
                ),
                inline=False,
            )
        embed.set_footer(text="You can also use Apps → Add reaction role on a message.")
        return embed

    async def _rerender(self) -> None:
        if self.message and not self.lost_message(self.message):
            await self.message.edit(embed=await self.build_embed(), view=self)

    # -- add / remove emoji bindings ---------------------------------------

    @discord.ui.button(label="➕ Add", style=discord.ButtonStyle.green, row=0)
    async def add_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not _can_manage(interaction):
            await _deny(interaction)
            return
        if self.target_id:
            modal = _AddBindingModal(self)
            modal.message_id_in.default = str(self.target_id)
            modal.emoji_in.default = self.target_emoji
            await interaction.response.send_modal(modal)
            return
        await interaction.response.send_message(
            "Which message should members react to? **New message** posts when you submit "
            "the form. You’ll choose the roles afterwards.",
            view=_AddSourceView(self),
            ephemeral=True,
        )

    @discord.ui.button(label="🗑️ Remove", style=discord.ButtonStyle.red, row=0)
    async def remove_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not _can_manage(interaction):
            await _deny(interaction)
            return
        from services import reaction_role_service

        rows = await reaction_role_service.list_bindings(self.ctx.guild.id)
        if not rows:
            await interaction.response.send_message(
                "No emoji roles to remove yet.",
                ephemeral=True,
            )
            return
        # Short opaque values keep the exact original emoji (including
        # custom emoji colons) and both IDs on the server across pages.
        bindings = {
            str(i): (int(r["message_id"]), r["emoji"], int(r["role_id"]))
            for i, r in enumerate(rows)
        }

        async def unlink(pick: discord.Interaction, values: list[str]) -> None:
            binding = bindings.get(values[0]) if len(values) == 1 else None
            await self._do_remove(pick, binding)

        options = []
        for key, (message_id, emoji, role_id) in bindings.items():
            role = resources.resolve_role(self.ctx.guild, role_id=role_id)
            rname = role.name if role else f"role {role_id}"
            options.append(
                discord.SelectOption(
                    label=f"{emoji} → {rname}"[:100],
                    value=key,
                    description=f"Message ID: {message_id} · Role ID: {role_id}",
                ),
            )
        await interaction.response.send_message(
            "Pick an emoji and role to unlink immediately:",
            view=PaginatedSelectView(
                interaction.user,
                options,
                unlink,
                placeholder="Choose a binding…",
            ),
            ephemeral=True,
        )

    async def _do_remove(
        self,
        interaction: discord.Interaction,
        binding: tuple[int, str, int] | None,
    ) -> None:
        if not _can_manage(interaction) or interaction.guild_id != self.ctx.guild.id:
            await _deny(interaction)
            return
        from services import reaction_role_service

        removed = False
        if binding is not None:
            message_id, emoji, role_id = binding
            removed = await reaction_role_service.unbind_emoji(
                self.ctx.guild.id,
                message_id,
                emoji,
                actor_id=interaction.user.id,
                expected_role_id=role_id,
            )
        await interaction.response.edit_message(
            content=(
                "Unlinked this emoji. Existing roles and reactions stay. "
                "Use Mode to reset the message’s rules."
                if removed
                else "This link changed or disappeared. Nothing was removed. "
                "Open Remove again to see the latest links."
            ),
            view=None,
        )
        await self._rerender()

    # -- per-message mode (normal / unique / verify) -----------------------

    @discord.ui.button(label="⚙️ Mode", style=discord.ButtonStyle.blurple, row=0)
    async def mode_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not _can_manage(interaction):
            await _deny(interaction)
            return
        from services import reaction_role_service

        rows = await reaction_role_service.list_bindings(self.ctx.guild.id)
        bound = {int(r["message_id"]) for r in rows}
        modes = await reaction_role_service.list_message_modes(self.ctx.guild.id)
        message_ids = sorted(bound.union(modes))
        if not message_ids:
            await interaction.response.send_message(
                "Choose Add first. Mode changes how members use reactions on a message.",
                ephemeral=True,
            )
            return
        options = [
            discord.SelectOption(
                label=f"message {mid}"[:100],
                value=str(mid),
                description=(
                    _MODE_LABEL.get(modes.get(mid, "normal"), "Normal")
                    if mid in bound
                    else f"No linked roles · Clear saved mode ({modes[mid]})"
                ),
            )
            for mid in message_ids
        ]
        await interaction.response.send_message(
            "Choose a message to change how reactions work or clear a saved mode:",
            view=PaginatedSelectView(
                interaction.user,
                options,
                self._pick_mode,
                placeholder="Choose a message…",
            ),
            ephemeral=True,
        )

    async def _pick_mode(
        self,
        interaction: discord.Interaction,
        values: list[str],
    ) -> None:
        if not _can_manage(interaction):
            await _deny(interaction)
            return
        from services import reaction_role_service

        message_id = int(values[0])
        rows = await reaction_role_service.list_bindings(self.ctx.guild.id)
        linked = any(int(row["message_id"]) == message_id for row in rows)
        options = (
            [
                discord.SelectOption(label=_MODE_LABEL[m], value=f"{message_id}:{m}")
                for m in ("normal", "unique", "verify")
            ]
            if linked
            else [
                discord.SelectOption(
                    label="Clear saved mode", value=f"{message_id}:normal"
                )
            ]
        )
        await interaction.response.edit_message(
            content=(
                f"How should reactions behave on message `{message_id}`?"
                if linked
                else f"Message `{message_id}` has no linked roles. Clear its saved mode? No roles or messages will change."
            ),
            view=PaginatedSelectView(
                interaction.user,
                options,
                self._apply_mode,
                placeholder="Mode…",
            ),
        )

    async def _apply_mode(
        self,
        interaction: discord.Interaction,
        values: list[str],
    ) -> None:
        if not _can_manage(interaction):
            await _deny(interaction)
            return
        from services import reaction_role_service

        message_id_str, mode = values[0].split(":", 1)
        if mode == "normal":
            await reaction_role_service.clear_message_mode(
                guild_id=self.ctx.guild.id,
                message_id=int(message_id_str),
                actor_id=interaction.user.id,
            )
            note = f"Cleared the saved mode for `{message_id_str}`. New reactions use Normal."
        else:
            rows = await reaction_role_service.list_bindings(self.ctx.guild.id)
            if not any(int(r["message_id"]) == int(message_id_str) for r in rows):
                await interaction.response.edit_message(
                    content="No roles are linked to that message anymore. Nothing changed.",
                    view=None,
                )
                return
            await reaction_role_service.set_message_mode(
                guild_id=self.ctx.guild.id,
                message_id=int(message_id_str),
                mode=mode,
                actor_id=interaction.user.id,
            )
            note = f"⚙️ Message `{message_id_str}` now uses **{_MODE_LABEL[mode]}**."
            if mode == "unique":
                note += (
                    "\nTell members the latest reaction wins. To switch back, "
                    "remove the old reaction and add it again."
                )
        await interaction.response.edit_message(
            content=note,
            view=None,
        )
        await self._rerender()

    # -- modern menus + refresh --------------------------------------------

    @discord.ui.button(label="🛠️ Role Menus", style=discord.ButtonStyle.primary, row=1)
    async def menus_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not _can_manage(interaction):
            await _deny(interaction)
            return
        from views.roles.role_menu_builder import RoleMenuListView

        view = RoleMenuListView(
            interaction.user,
            interaction.guild,
            interaction.channel,
            parent=self,
            back_label="↩ Back to Reaction Roles",
        )
        await interaction.response.edit_message(
            embed=await view.build_embed(),
            view=view,
        )
        view.message = interaction.message

    @discord.ui.button(label="🔄 Refresh", style=discord.ButtonStyle.grey, row=1)
    async def refresh_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not _can_manage(interaction):
            await _deny(interaction)
            return
        await interaction.response.edit_message(
            embed=await self.build_embed(),
            view=self,
        )

    @discord.ui.button(label="🧹 Clean up", style=discord.ButtonStyle.grey, row=1)
    async def cleanup_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not _can_manage(interaction):
            await _deny(interaction)
            return
        from services import reaction_role_service

        removed = await reaction_role_service.prune_dead_bindings(
            self.ctx.guild,
            actor_id=interaction.user.id,
        )
        if removed:
            lines = "\n".join(
                f"{r['emoji']} (deleted role) on message `{r['message_id']}`"
                for r in removed
            )
            content = f"🧹 Removed {len(removed)} dead binding(s):\n{lines}"[:1900]
        else:
            content = "No links were removed. Refresh to check the latest bindings."
        await interaction.response.send_message(content, ephemeral=True)
        await self._rerender()


# ---------------------------------------------------------------------------
# Sub-flow: add bindings (pick the message → emote(s) → per-emote role pickers)
# ---------------------------------------------------------------------------
# One message can carry many emotes, each mapped to its OWN role (owner
# direction, 2026-06-21). The operator first chooses WHICH message via
# `_AddSourceView` — most-recent / pick-recent / new-message / by-id, mirroring
# Carl's setup methods so nobody has to copy-paste a raw id — then types one or
# more emotes, and the flow walks each emote picking its role (💀→A, ❤️→B, 😘→C).


def _embed_text(embed: object) -> str:
    """What an embed-only message is recognised by: its title, else other text."""
    fields = getattr(embed, "fields", None) or ()
    candidates = (
        getattr(embed, "title", None),
        getattr(getattr(embed, "author", None), "name", None),
        getattr(embed, "description", None),
        getattr(fields[0], "name", None) if fields else None,
    )
    for text in candidates:
        cleaned = " ".join((text or "").split())
        if cleaned:
            return cleaned
    return ""


def _message_label(message: object) -> str:
    """A one-line picker label for a message: ``author: preview``."""
    author = getattr(getattr(message, "author", None), "display_name", "") or "unknown"
    content = " ".join((getattr(message, "content", "") or "").split())
    if not content:
        embeds = getattr(message, "embeds", None)
        if embeds:
            content = _embed_text(embeds[0]) or "[embed]"
        elif getattr(message, "attachments", None):
            content = "[attachment]"
        else:
            content = "[no text]"
    return f"{author}: {content}"


def _message_desc(message: object) -> str:
    """The select-option description for a recent message (its id)."""
    return f"id {getattr(message, 'id', '?')}"


def _panel_message_id(panel: ReactionRolesPanel) -> int | None:
    """The panel's own message id, so the picker never offers it as a target."""
    return getattr(getattr(panel, "message", None), "id", None)


def _is_command_message(message: object) -> bool:
    """A member's bot command (``!reactroles`` …) — never a reaction-role target.

    The 2026-12-21 re-test saw the picker offer the very command that opened it.
    Bot-posted embeds stay: a bot message is a normal reaction-role target.
    """
    from config import PREFIX

    author = getattr(message, "author", None)
    if getattr(author, "bot", False):
        return False
    content = str(getattr(message, "content", "") or "")
    return bool(PREFIX) and content.startswith(PREFIX)


async def _recent_messages(
    channel: discord.abc.Messageable,
    *,
    exclude_id: int | None,
    limit: int = 20,
) -> list[discord.Message]:
    """Recent messages in a channel (newest first), minus the panel's own.

    Degrades to an empty list when history can't be read (missing permission),
    so the caller can route the operator to By-ID / New-message instead.
    """
    out: list[discord.Message] = []
    try:
        async for message in channel.history(limit=limit):
            if exclude_id is not None and message.id == exclude_id:
                continue
            if _is_command_message(message):
                continue
            out.append(message)
    except (discord.Forbidden, discord.HTTPException):
        return []
    return out


class _AddSourceView(BaseView):
    """Choose how to identify the message to bind reaction roles to.

    Replaces the bare "type a Message ID" step with Carl-style setup methods;
    every path lands in the same per-emote role picker (:class:`_BindEmotesView`).
    """

    def __init__(self, panel: ReactionRolesPanel) -> None:
        super().__init__(panel.ctx.author, timeout=180)
        self.panel = panel

    @discord.ui.button(label="📍 Most recent", style=discord.ButtonStyle.grey, row=0)
    async def recent_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not _can_manage(interaction):
            await _deny(interaction)
            return
        channel = interaction.channel
        if not isinstance(channel, discord.abc.Messageable):
            await interaction.response.send_message(
                "Open this in a server text channel.",
                ephemeral=True,
            )
            return
        messages = await _recent_messages(
            channel,
            exclude_id=_panel_message_id(self.panel),
            limit=5,
        )
        if not messages:
            await interaction.response.send_message(
                "I couldn't find a recent message here — try **🔢 By ID** or "
                "**🆕 New message**.",
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(_EmotesModal(self.panel, messages[0].id))

    @discord.ui.button(label="📜 Pick recent", style=discord.ButtonStyle.grey, row=0)
    async def pick_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not _can_manage(interaction):
            await _deny(interaction)
            return
        channel = interaction.channel
        if not isinstance(channel, discord.abc.Messageable):
            await interaction.response.send_message(
                "Open this in a server text channel.",
                ephemeral=True,
            )
            return
        messages = await _recent_messages(
            channel,
            exclude_id=_panel_message_id(self.panel),
            limit=20,
        )
        if not messages:
            await interaction.response.send_message(
                "No recent messages here — try **🔢 By ID** or **🆕 New message**.",
                ephemeral=True,
            )
            return
        options = [
            discord.SelectOption(
                label=_message_label(m)[:100],
                value=str(m.id),
                description=_message_desc(m)[:100],
            )
            for m in messages
        ]
        panel = self.panel

        async def _on_pick(pick: discord.Interaction, values: list[str]) -> None:
            if not _can_manage(pick) or pick.guild_id != panel.ctx.guild.id:
                await _deny(pick)
                return
            await pick.response.send_modal(_EmotesModal(panel, int(values[0])))

        await interaction.response.edit_message(
            content="Pick the message to add reaction roles to:",
            view=PaginatedSelectView(
                interaction.user,
                options,
                _on_pick,
                placeholder="Recent messages…",
            ),
        )

    @discord.ui.button(label="🆕 New message", style=discord.ButtonStyle.green, row=0)
    async def new_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not _can_manage(interaction):
            await _deny(interaction)
            return
        await interaction.response.send_modal(_NewMessageModal(self.panel))

    @discord.ui.button(label="🔢 By ID", style=discord.ButtonStyle.grey, row=0)
    async def id_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not _can_manage(interaction):
            await _deny(interaction)
            return
        await interaction.response.send_modal(_AddBindingModal(self.panel))


async def _has_choices(
    panel: ReactionRolesPanel, interaction: discord.Interaction
) -> bool:
    guild = panel.ctx.guild
    if any(can_bind(guild, interaction.user, role) for role in guild.roles):
        return True
    await interaction.response.send_message(
        "Nothing changed. Create a non-staff role below both your top role and SuperBot’s first. Use `!roles` → Create.",
        ephemeral=True,
    )
    return False


class _NewMessageModal(discord.ui.Modal, title="Post a reaction-role message"):  # type: ignore[call-arg]
    """Post a fresh message/embed, then bind reaction roles to it."""

    title_in = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="Embed title (optional)",
        placeholder="e.g. Pick your roles",
        required=False,
        max_length=100,
    )
    text_in = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="Message text",
        style=discord.TextStyle.paragraph,
        placeholder="React below to pick up a role!",
        max_length=2000,
    )
    emoji_in = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="Emoji(s)",
        placeholder="💀 ❤️ 😘  — one or more (each gets its own role)",
        max_length=200,
    )

    def __init__(self, panel: ReactionRolesPanel) -> None:
        super().__init__()
        self.panel = panel

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if (
            not _can_manage(interaction)
            or interaction.guild_id != self.panel.ctx.guild.id
        ):
            await _deny(interaction)
            return
        if not await _has_choices(self.panel, interaction):
            return
        emotes = parse_emotes(self.emoji_in.value)
        if not emotes:
            await interaction.response.send_message(
                "❌ Enter at least one emoji.",
                ephemeral=True,
            )
            return
        channel = interaction.channel
        if not isinstance(channel, discord.abc.Messageable):
            await interaction.response.send_message(
                "I can't post a message in this channel.",
                ephemeral=True,
            )
            return
        title = self.title_in.value.strip()
        text = self.text_in.value.strip()
        try:
            if title:
                message = await channel.send(
                    embed=discord.Embed(
                        title=title,
                        description=text or None,
                        color=ROLE_COLOR,
                    ),
                )
            else:
                message = await channel.send(
                    content=text or "React below to pick up a role:",
                    allowed_mentions=discord.AllowedMentions.none(),
                )
        except (discord.Forbidden, discord.HTTPException):
            await interaction.response.send_message(
                "I couldn't post a message here — I'm missing permission to send "
                "messages in this channel.",
                ephemeral=True,
            )
            return
        view = _BindEmotesView(self.panel, message.id, emotes)
        await interaction.response.send_message(
            content="Message posted. No roles linked yet. " + view.prompt(),
            view=view,
            ephemeral=True,
        )


class _AddBindingModal(discord.ui.Modal, title="Add reaction role"):  # type: ignore[call-arg]
    message_id_in = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="Message ID",
        placeholder="Right-click a message → Copy Message ID",
        max_length=25,
    )
    emoji_in = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="Emoji(s)",
        placeholder="🎮  or  💀 ❤️ 😘  — one or more (each gets its own role)",
        max_length=200,
    )

    def __init__(self, panel: ReactionRolesPanel) -> None:
        super().__init__()
        self.panel = panel

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if (
            not _can_manage(interaction)
            or interaction.guild_id != self.panel.ctx.guild.id
        ):
            await _deny(interaction)
            return
        raw = self.message_id_in.value.strip()
        try:
            message_id = int(raw)
        except ValueError:
            await interaction.response.send_message(
                "❌ The message ID must be a number.",
                ephemeral=True,
            )
            return
        if not await _has_choices(self.panel, interaction):
            return
        emotes = parse_emotes(self.emoji_in.value)
        if not emotes:
            await interaction.response.send_message(
                "❌ Enter at least one emoji.",
                ephemeral=True,
            )
            return
        view = _BindEmotesView(self.panel, message_id, emotes)
        await interaction.response.send_message(
            content=view.prompt(),
            view=view,
            ephemeral=True,
        )


class _EmotesModal(discord.ui.Modal, title="Add reaction emotes"):  # type: ignore[call-arg]
    """Collect emote(s) for an already-chosen message → per-emote role pickers.

    Used once the message is known (the picker / most-recent paths), and by the
    "add more emotes" toast on an existing binding — so the operator never re-types
    the message id.
    """

    emoji_in = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="Emoji(s)",
        placeholder="💀 ❤️ 😘  — one or more (each gets its own role)",
        max_length=200,
    )

    def __init__(self, panel: ReactionRolesPanel, message_id: int) -> None:
        super().__init__()
        self.panel = panel
        self.message_id = message_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if (
            not _can_manage(interaction)
            or interaction.guild_id != self.panel.ctx.guild.id
        ):
            await _deny(interaction)
            return
        if not await _has_choices(self.panel, interaction):
            return
        emotes = parse_emotes(self.emoji_in.value)
        if not emotes:
            await interaction.response.send_message(
                "❌ Enter at least one emoji.",
                ephemeral=True,
            )
            return
        view = _BindEmotesView(self.panel, self.message_id, emotes)
        await interaction.response.send_message(
            content=view.prompt(),
            view=view,
            ephemeral=True,
        )


class _BindEmotesView(BaseView):
    """Walks each typed emote, picking and committing its own role binding."""

    def __init__(
        self,
        panel: ReactionRolesPanel,
        message_id: int,
        emotes: list[str],
    ) -> None:
        super().__init__(panel.ctx.author, timeout=300)
        self.panel = panel
        self.message_id = message_id
        self.emotes = emotes
        self.index = 0
        self._binding = False
        self.bound: list[tuple[str, str]] = []
        self._attach_picker()

    @property
    def _current(self) -> str:
        return self.emotes[self.index]

    def prompt(self) -> str:
        return (
            f"Pick the role for {self._current} "
            f"({self.index + 1}/{len(self.emotes)}) on message `{self.message_id}`:"
        )

    def _attach_picker(self) -> None:
        step = self.index

        async def pick(interaction: discord.Interaction, role_id: int) -> None:
            await self._on_pick(interaction, role_id, step=step)

        self.clear_items()
        attach_role_select(
            self,
            self.panel.ctx.guild.roles,
            pick,
            role_filter=lambda role: can_bind(
                self.panel.ctx.guild, self.panel.ctx.author, role
            ),
            placeholder=f"Role for {self._current}…",
        )

    async def _on_pick(
        self,
        interaction: discord.Interaction,
        role_id: int,
        *,
        step: int | None = None,
    ) -> None:
        # A dispatched callback can outlive its picker. Never queue that
        # choice for the next emoji, even if the previous redraw has finished.
        if (
            self._binding
            or (step is not None and step != self.index)
            or self.index >= len(self.emotes)
            or self.is_finished()
        ):
            await interaction.response.send_message(
                "Use the latest picker once it has updated.",
                ephemeral=True,
            )
            return
        self._binding = True
        try:
            await self._bind_current(interaction, role_id)
        finally:
            self._binding = False

    async def _bind_current(
        self,
        interaction: discord.Interaction,
        role_id: int,
    ) -> None:
        from services import reaction_role_service

        if (
            not _can_manage(interaction)
            or interaction.guild_id != self.panel.ctx.guild.id
        ):
            await _deny(interaction)
            return
        role = resources.resolve_role(self.panel.ctx.guild, role_id=role_id)
        if role is None or not can_bind(self.panel.ctx.guild, interaction.user, role):
            await interaction.response.send_message(
                "Choose a non-staff role below both your highest role and mine.",
                ephemeral=True,
                delete_after=15,
            )
            return
        if not isinstance(interaction.channel, discord.abc.Messageable):
            await _deny(interaction)
            return
        joined_at = getattr(interaction.user, "joined_at", None)
        try:
            await interaction.channel.fetch_message(self.message_id)
        except discord.HTTPException:
            await interaction.response.send_message(
                "I cannot read that message here. Check the channel and message ID.",
                ephemeral=True,
                delete_after=15,
            )
            return
        # The message lookup can outlive the guild cache, actor or role.
        # Recheck the selected ID against current authority before binding.
        guild = interaction.client.get_guild(self.panel.ctx.guild.id)
        if (
            guild is None
            or guild is not self.panel.ctx.guild
            or guild.unavailable
            or guild.me is None
            or self.is_finished()
        ):
            await interaction.response.send_message(
                "Reopen Reaction Roles to check the latest server state.",
                ephemeral=True,
            )
            return
        actor = resources.resolve_member(guild, interaction.user.id)
        if actor is None or not same_membership(
            getattr(actor, "joined_at", None),
            joined_at,
            (guild.id, interaction.user.id),
        ):
            await interaction.response.send_message(
                "I couldn't verify your membership. Reopen Reaction Roles.",
                ephemeral=True,
            )
            return
        if not member_has_perms_or_owner(actor, manage_roles=True):
            await _deny(interaction)
            return
        role = resources.resolve_role(guild, role_id=role_id)
        if role is None or not can_bind(guild, actor, role):
            await interaction.response.send_message(
                "That role is no longer available. Choose a non-staff role "
                "below both your highest role and mine.",
                ephemeral=True,
            )
            return
        emote = self._current
        await reaction_role_service.bind_emoji(
            guild.id,
            self.message_id,
            emote,
            role_id,
            actor_id=actor.id,
        )
        role = resources.resolve_role(self.panel.ctx.guild, role_id=role_id)
        self.bound.append((emote, role.name if role else f"role {role_id}"))
        self.index += 1
        if self.index < len(self.emotes):
            self._attach_picker()
            await interaction.response.edit_message(content=self.prompt(), view=self)
            return
        await self._finish(interaction)

    async def _finish(self, interaction: discord.Interaction) -> None:
        pairs = ", ".join(f"{e} → **{r}**" for e, r in self.bound)
        # Respond fast (the reaction adds below are HTTP calls), then revise the
        # message only if some reaction couldn't be added.
        await interaction.response.edit_message(
            content=f"✅ Bound {pairs}.",
            view=_AfterBindView(self.panel, self.message_id),
        )
        note = await self._add_reactions(interaction)
        if note:
            await interaction.edit_original_response(
                content=f"✅ Bound {pairs}.{note}",
                view=_AfterBindView(self.panel, self.message_id),
            )
        await self.panel._rerender()

    async def _add_reactions(self, interaction: discord.Interaction) -> str:
        """Best-effort: seed each bound emote on the target message."""
        channel = interaction.channel
        if not isinstance(channel, discord.abc.Messageable):
            return ""
        try:
            message = await channel.fetch_message(self.message_id)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            return (
                "\n*(I couldn't reach that message to add the reactions — add them "
                "yourself, or members can react.)*"
            )
        failed: list[str] = []
        for emote, _ in self.bound:
            try:
                await message.add_reaction(emote)
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                failed.append(emote)
        if failed:
            return (
                "\n*(I couldn't add "
                + " ".join(failed)
                + " automatically — add them to the message, or members can react.)*"
            )
        return ""


class _AfterBindView(BaseView):
    """Post-bind toast offering a one-tap path to bind more emotes here."""

    def __init__(self, panel: ReactionRolesPanel, message_id: int) -> None:
        super().__init__(panel.ctx.author, timeout=300)
        self.panel = panel
        self.message_id = message_id

    @discord.ui.button(label="➕ Add more emotes", style=discord.ButtonStyle.green)
    async def more_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not _can_manage(interaction):
            await _deny(interaction)
            return
        await interaction.response.send_modal(
            _EmotesModal(self.panel, self.message_id),
        )


# -- entry points outside the panel ---------------------------------------------

REACTION_ROLE_MENU_NAME = "Add reaction role"


async def add_reaction_role_from_message(
    interaction: discord.Interaction,
    message: discord.Message,
) -> None:
    """Message context menu: right-click a message → Apps → Add reaction role.

    Skips the message-id step entirely — the clicked message is the target —
    and goes straight to the same emote → role flow as the panel's ➕ Add.
    """
    if interaction.guild is None:
        await interaction.response.send_message(
            "Reaction roles only work inside a server.",
            ephemeral=True,
        )
        return
    if not _can_manage(interaction):
        await _deny(interaction)
        return
    from core.runtime.interaction_helpers import help_ctx_shim

    panel = ReactionRolesPanel(help_ctx_shim(interaction))  # type: ignore[arg-type]
    await interaction.response.send_modal(_EmotesModal(panel, message.id))


def build_reaction_role_menu() -> app_commands.ContextMenu:
    """The "Add reaction role" message action, hidden from members without
    Manage Roles (the callback re-checks; Discord's default is only a hint).
    """
    menu = app_commands.ContextMenu(
        name=REACTION_ROLE_MENU_NAME,
        callback=add_reaction_role_from_message,
    )
    menu.guild_only = True
    menu.default_permissions = discord.Permissions(manage_roles=True)
    return menu


PARTIAL_ARGS_NOTE = (
    "Missing the emoji or role (or I couldn't find that role). Use "
    "`!reactroles <message_id> <emoji> <@role>`, or **➕ Add** below to pick "
    "the role. I kept your message ID and any emoji you supplied."
)


async def open_reaction_roles_panel(
    ctx: commands.Context,
    *,
    partial: bool = False,
    message_id: int | None = None,
    emoji: str | None = None,
) -> None:
    """Send the Reaction Roles panel (``!reactroles`` without full arguments).

    ``partial`` adds a note when some arguments were given but not all.
    """
    panel = ReactionRolesPanel(ctx)
    panel.target_id, panel.target_emoji = message_id, emoji
    panel.message = await ctx.send(
        content=PARTIAL_ARGS_NOTE if partial else None,
        embed=await panel.build_embed(),
        view=panel,
    )
