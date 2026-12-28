"""Make and look after role menus: one message that updates itself.

``RoleMenuListView`` shows a server's menus. ``RoleMenuBuilder`` makes or changes
one. Two rules of the owner shape both (2026-12-28):

* **Always a preview.** Every step shows the menu exactly as members will see it,
  drawn by the same code as the posted menu.
* **In place.** A step replaces the content of the same message. Nothing opens a
  second message underneath.

A role from a ready-made menu, or a new one, is only made when the menu is posted.
Everything is saved through the audited :mod:`services.reaction_role_service`.
Authority (Manage Roles) is checked on every press and every submitted form.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Awaitable, Callable
from typing import Any

import discord

from core.runtime import resources
from core.runtime.interaction_helpers import safe_defer, safe_edit
from core.runtime.permission_checks import member_has_perms_or_owner
from utils import role_feasibility, role_packs
from utils import role_menu_presentation as presentation
from utils.role_menu_draft import (
    MAX_MENU_ROLES,
    DraftRole,
    RoleMenuDraft,
    draft_of,
    staff_power,
    with_id,
)
from views.base import BaseView
from views.navigation import attach_back_button, back_to
from views.roles._helpers import _COLOR_OPTIONS, _parse_color
from views.roles.role_menu_view import (
    RoleMenuView,
    build_menu_message,
    select_bounds,
    select_placeholder,
)
from views.selectors import attach_channel_select

logger = logging.getLogger("bot.views.role_menu_builder")

_Press = Callable[[discord.Interaction], Awaitable[None]]
_Pick = Callable[[discord.Interaction, list[str]], Awaitable[None]]

_PAGE = 25
#: "No banner" in the list; Discord rejects an empty value.
_NO_CARD = "__none__"
_EMPTY = "__empty__"
_COLOURS = "__colours__"
_GRADIENTS = "__gradients__"
#: Packs whose roles are for staff or for the bot, not for members to pick.
_NOT_FOR_MEMBERS = {"essentials", "staff"}

_RULES = (
    ("one", "One", "Choosing another swaps it."),
    ("any", "As many as they like", "They can also give a role back."),
    ("2", "Two at most", ""),
    ("3", "Three at most", ""),
    ("5", "Five at most", ""),
    ("keep", "They keep what they pick", "Nobody can take it off here."),
)

# A guild channel a menu can be posted in — all have ``.send`` / ``.mention`` /
# ``.id`` (narrower than ``MessageableChannel``, which also covers DM/group).
_GuildMessageable = (
    discord.TextChannel | discord.Thread | discord.VoiceChannel | discord.StageChannel
)


def _as_messageable(channel: object) -> _GuildMessageable | None:
    """Narrow an interaction/guild channel to a postable guild channel, or None."""
    if isinstance(
        channel,
        (
            discord.TextChannel,
            discord.Thread,
            discord.VoiceChannel,
            discord.StageChannel,
        ),
    ):
        return channel
    return None


def _cannot_post(channel: Any, me: Any, *, picture: bool) -> str | None:
    """Why the bot can not post a menu in *channel*, or ``None``."""
    perms = channel.permissions_for(me)
    in_thread = isinstance(channel, discord.Thread)
    needed = [
        ("View Channel", perms.view_channel),
        (
            "Send Messages",
            perms.send_messages_in_threads if in_thread else perms.send_messages,
        ),
        ("Embed Links", perms.embed_links),
    ]
    if picture:
        needed.append(("Attach Files", perms.attach_files))
    missing = [name for name, allowed in needed if not allowed]
    if not missing:
        return None
    return f"I can't post in {channel.mention}. I need: {', '.join(missing)}."


def _option_dicts(options: list[Any]) -> list[dict[str, Any]]:
    """Convert service ``RoleOption`` rows → the dicts the view/embed read."""
    return [{"role_id": o.role_id, "emoji": o.emoji, "label": o.label} for o in options]


def _message_url(guild_id: int, channel_id: int, message_id: int) -> str:
    return f"https://discord.com/channels/{guild_id}/{channel_id}/{message_id}"


class _Button(discord.ui.Button[Any]):
    def __init__(self, label: str, press: _Press, **kwargs: Any) -> None:
        super().__init__(label=label[:80], **kwargs)
        self._press = press

    async def callback(self, interaction: discord.Interaction) -> None:
        await self._press(interaction)


class _Select(discord.ui.Select[Any]):
    def __init__(
        self,
        placeholder: str,
        options: list[discord.SelectOption],
        pick: _Pick,
        **kwargs: Any,
    ) -> None:
        super().__init__(placeholder=placeholder[:150], options=options, **kwargs)
        self._pick = pick

    async def callback(self, interaction: discord.Interaction) -> None:
        await self._pick(interaction, list(self.values))


class _OneMessageView(BaseView):
    """A panel that draws every step into its own message."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild: discord.Guild,
        parent: BaseView | None,
    ) -> None:
        super().__init__(author, timeout=600)
        self.guild = guild
        self.parent = parent

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await super().interaction_check(interaction):
            return False
        # Owner OR manage_roles (admins implicitly hold manage_roles). Q-0212.
        if member_has_perms_or_owner(interaction.user, manage_roles=True):
            return True
        await interaction.response.send_message(
            "You need the **Manage Roles** permission to do that.",
            ephemeral=True,
        )
        return False

    def _button(
        self,
        label: str,
        press: _Press,
        row: int,
        style: discord.ButtonStyle = discord.ButtonStyle.secondary,
        **kwargs: Any,
    ) -> None:
        self.add_item(_Button(label, press, row=row, style=style, **kwargs))

    def _choose(
        self,
        placeholder: str,
        options: list[discord.SelectOption],
        pick: _Pick,
        row: int,
        **kwargs: Any,
    ) -> None:
        self.add_item(_Select(placeholder, options, pick, row=row, **kwargs))

    def _preview_menu(
        self,
        menu: dict[str, Any],
        options: list[dict[str, Any]],
        *,
        rows: int,
    ) -> None:
        """The list or the buttons members get, for looking at only."""
        if menu["style"] == "button":
            room = rows * 5
            shown = options if len(options) <= room else options[: room - 1]
            for index, option in enumerate(shown):
                self.add_item(
                    discord.ui.Button(
                        label=(option.get("label") or "role")[:80],
                        emoji=option.get("emoji") or None,
                        disabled=True,
                        row=index // 5,
                    ),
                )
            if len(shown) < len(options):
                self.add_item(
                    discord.ui.Button(
                        label=f"and {len(options) - len(shown)} more",
                        disabled=True,
                        row=rows - 1,
                    ),
                )
            if options:
                return
        if not options:
            self._choose(
                "The roles come here",
                [discord.SelectOption(label="No roles yet", value=_EMPTY)],
                self._only_preview,
                0,
                disabled=True,
            )
            return
        low, high = select_bounds(menu["mode"], int(menu["max_roles"]), len(options))
        self._choose(
            select_placeholder(menu["mode"]),
            [
                discord.SelectOption(
                    label=(option.get("label") or "role")[:100],
                    value=str(index),
                    emoji=option.get("emoji") or None,
                )
                for index, option in enumerate(options)
            ],
            self._only_preview,
            0,
            min_values=low,
            max_values=high,
        )

    async def _only_preview(
        self,
        interaction: discord.Interaction,
        _values: list[str],
    ) -> None:
        await self._show(
            interaction,
            note="That is the preview: members can pick there, nothing changed.",
        )

    async def _show(
        self,
        interaction: discord.Interaction,
        screen: str | None = None,
        note: str = "",
    ) -> None:
        raise NotImplementedError

    async def _swap(
        self,
        interaction: discord.Interaction,
        *,
        content: str | None,
        embed: discord.Embed,
        view: discord.ui.View,
        files: list[discord.File] | None = None,
    ) -> None:
        """Put another step in this message."""
        await safe_edit(
            interaction,
            content=content,
            embed=embed,
            view=view,
            attachments=files or [],
            replace_panel=True,
        )


# ---------------------------------------------------------------------------
# The menus of a server
# ---------------------------------------------------------------------------


class RoleMenuListView(_OneMessageView):
    """A server's role menus: open one to see, change, repost, copy or delete it."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild: discord.Guild,
        channel: discord.abc.MessageableChannel | None,
        parent: BaseView | None = None,
    ) -> None:
        super().__init__(author, guild, parent)
        self.channel = channel
        self.menu: dict[str, Any] | None = None
        self.options: list[Any] = []
        self._page = 0
        self._note = ""

    async def build_embed(self) -> discord.Embed:
        """The list, read anew; it also redraws the controls that belong to it."""
        from services import reaction_role_service

        self.menu = None
        menus = await reaction_role_service.list_menus(self.guild.id)
        pages = max(1, -(-len(menus) // _PAGE))
        self._page = min(self._page, pages - 1)
        shown = menus[self._page * _PAGE : (self._page + 1) * _PAGE]
        embed = discord.Embed(
            title="🧾 Role menus",
            color=presentation.theme_color(None),
        )
        lines = []
        choices = []
        for menu in shown:
            options = await reaction_role_service.get_menu_options(int(menu["menu_id"]))
            words = RoleMenuDraft.from_menu(menu, options)
            count = f"{len(options)} role{'' if len(options) == 1 else 's'}"
            where = (
                f"in <#{menu['channel_id']}>"
                if menu.get("message_id")
                else "not posted yet"
            )
            lines.append(
                f"**{menu['title']}** · {words.rule_words} · {count} · {where}"
            )
            choices.append(
                discord.SelectOption(
                    label=(menu["title"] or "Role menu")[:100],
                    value=str(menu["menu_id"]),
                    description=f"{words.rule_words} · {count}"[:100],
                ),
            )
        if lines:
            embed.description = "\n".join(lines)[:4000]
        else:
            embed.description = (
                "Members pick their own roles from a message in your server: name "
                "colours, games, notifications and more.\n\n"
                "Press **➕ New menu**. You see it before anything is posted."
            )
        self.clear_items()
        if choices:
            self._choose("Open a menu…", choices, self._open, 0)
        self._button("➕ New menu", self._new, 1, discord.ButtonStyle.success)
        if pages > 1:
            self._button("◀ Previous", self._turn(-1), 1, disabled=self._page == 0)
            self._button("Next ▶", self._turn(1), 1, disabled=self._page >= pages - 1)
        if self.parent is not None:
            attach_back_button(
                self,
                label="↩ Back",
                custom_id="role:menus:back",
                parent_builder=back_to(self.parent),
                row=1,
            )
        return embed

    def _turn(self, step: int) -> _Press:
        async def turn(interaction: discord.Interaction) -> None:
            self._page = max(0, self._page + step)
            await self.show_list(interaction)

        return turn

    async def show_list(self, interaction: discord.Interaction, note: str = "") -> None:
        if not await safe_defer(interaction):
            return
        embed = await self.build_embed()
        await self._swap(interaction, content=note or None, embed=embed, view=self)

    async def _new(self, interaction: discord.Interaction) -> None:
        builder = RoleMenuBuilder(
            interaction.user,
            self.guild,
            _as_messageable(self.channel) or _as_messageable(interaction.channel),
            parent=self,
        )
        await builder._show(interaction)

    async def _open(self, interaction: discord.Interaction, values: list[str]) -> None:
        if await self._load(interaction, int(values[0])):
            await self._show(interaction, "menu")

    async def _load(self, interaction: discord.Interaction, menu_id: int) -> bool:
        """Read one menu again; back to the list when somebody deleted it."""
        from services import reaction_role_service

        if not await safe_defer(interaction):
            return False
        menu = await reaction_role_service.get_menu(menu_id)
        if menu is None or int(menu["guild_id"]) != self.guild.id:
            await self.show_list(interaction, "That menu no longer exists.")
            return False
        self.menu = menu
        self.options = await reaction_role_service.get_menu_options(menu_id)
        return True

    async def _show(
        self,
        interaction: discord.Interaction,
        screen: str | None = None,
        note: str = "",
    ) -> None:
        """One menu as members see it, with what can be done to it."""
        menu = self.menu
        if menu is None:
            await self.show_list(interaction, note)
            return
        rows = _option_dicts(self.options)
        embed, files = build_menu_message(menu, rows, self.guild)
        self.clear_items()
        if screen == "delete":
            content = (
                f"🗑️ **Delete “{menu['title']}”?** Its message goes too, and this "
                "can't be undone. The roles stay, and members keep them."
            )
            self._button("Delete the menu", self._delete, 0, discord.ButtonStyle.danger)
            self._button("↩ Keep it", self._back_to_menu, 0)
        else:
            posted = menu.get("message_id")
            content = (
                f"👀 **This is what members see in <#{menu['channel_id']}>.**"
                if posted
                else "👀 **This is what members will see.** It is not posted yet."
            )
            self._preview_menu(menu, rows, rows=2)
            self._button("✏️ Change", self._change, 2, discord.ButtonStyle.primary)
            self._button("📤 Post it again", self._repost, 2)
            self._button("📋 Copy", self._copy, 2)
            self._button("🗑️ Delete", self._ask_delete, 2, discord.ButtonStyle.danger)
            if posted:
                url = _message_url(
                    self.guild.id, int(menu["channel_id"]), int(menu["message_id"])
                )
                self.add_item(discord.ui.Button(label="Go to it", url=url, row=3))
            self._button("↩ All menus", self.show_list, 3)
        await self._swap(
            interaction,
            content=f"{content}\n{note}" if note else content,
            embed=embed,
            view=self,
            files=files,
        )

    async def _back_to_menu(self, interaction: discord.Interaction) -> None:
        await self._show(interaction, "menu")

    async def _ask_delete(self, interaction: discord.Interaction) -> None:
        await self._show(interaction, "delete")

    async def _change(self, interaction: discord.Interaction) -> None:
        await self._edit(interaction, as_copy=False)

    async def _copy(self, interaction: discord.Interaction) -> None:
        await self._edit(interaction, as_copy=True)

    async def _edit(self, interaction: discord.Interaction, *, as_copy: bool) -> None:
        if self.menu is None or not await self._load(
            interaction, int(self.menu["menu_id"])
        ):
            return
        builder = RoleMenuBuilder.from_menu(
            interaction.user,
            self.guild,
            self.menu,
            self.options,
            parent=self,
            as_copy=as_copy,
            channel=_as_messageable(self.channel) if as_copy else None,
        )
        await builder._show(interaction)

    async def _delete(self, interaction: discord.Interaction) -> None:
        from services import reaction_role_service

        if self.menu is None or not await self._load(
            interaction, int(self.menu["menu_id"])
        ):
            return
        menu = self.menu
        await reaction_role_service.delete_menu(
            menu_id=int(menu["menu_id"]),
            guild_id=self.guild.id,
            actor_id=interaction.user.id,
        )
        await self._delete_message(menu)
        await self.show_list(interaction, f"🗑️ **{menu['title']}** is deleted.")

    async def _repost(self, interaction: discord.Interaction) -> None:
        """Send a saved menu again, in its own channel if that still exists."""
        from services import reaction_role_service

        if self.menu is None or not await self._load(
            interaction, int(self.menu["menu_id"])
        ):
            return
        menu = self.menu
        target = _as_messageable(
            resources.resolve_channel(self.guild, channel_id=int(menu["channel_id"])),
        ) or _as_messageable(self.channel)
        if target is None:
            await self._show(
                interaction, note="⚠️ I can't find a channel to post it in."
            )
            return
        problem = _cannot_post(
            target, self.guild.me, picture=bool(menu.get("card_template"))
        )
        if problem:
            await self._show(interaction, note=f"⚠️ {problem}")
            return
        rows = _option_dicts(self.options)
        view = RoleMenuView(menu, rows)
        embed, files = build_menu_message(menu, rows, self.guild)
        try:
            message = await target.send(embed=embed, view=view, files=files)
        except discord.HTTPException:
            logger.warning("role menu could not be posted again", exc_info=True)
            await self._show(interaction, note="⚠️ Discord refused the message.")
            return
        await reaction_role_service.set_menu_location(
            int(menu["menu_id"]), target.id, message.id
        )
        interaction.client.add_view(view, message_id=message.id)
        # The old message only goes when the new one is there.
        await self._delete_message(menu)
        if await self._load(interaction, int(menu["menu_id"])):
            await self._show(interaction, note=f"📤 Posted again in {target.mention}.")

    async def _delete_message(self, menu: dict[str, Any]) -> None:
        """Best-effort: remove a menu's posted message."""
        if not (menu.get("message_id") and menu.get("channel_id")):
            return
        channel = resources.resolve_channel(
            self.guild,
            channel_id=int(menu["channel_id"]),
        )
        if isinstance(channel, discord.abc.Messageable):
            try:
                message = await channel.fetch_message(int(menu["message_id"]))
                await message.delete()
            except discord.HTTPException:
                logger.debug("old role menu message not deleted", exc_info=True)


# ---------------------------------------------------------------------------
# Making or changing one menu
# ---------------------------------------------------------------------------


class RoleMenuBuilder(_OneMessageView):
    """The steps of making or changing one menu, always with its preview."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild: discord.Guild,
        channel: _GuildMessageable | None,
        *,
        parent: BaseView | None = None,
        menu_id: int | None = None,
        draft: RoleMenuDraft | None = None,
    ) -> None:
        super().__init__(author, guild, parent)
        self.channel = channel
        self.menu_id = menu_id
        self.draft = draft or RoleMenuDraft()
        self.screen = "main" if draft is not None else "start"
        # Staff roles somebody said yes to; those of a saved menu were chosen before.
        self._allowed = {role.role_id for role in self.draft.roles if role.role_id}
        self._saved = frozenset(self._allowed)
        self._asking: list[DraftRole] = []
        self._after_asking = "roles"
        self._choices: list[DraftRole] = []
        self._page = 0
        self._pack = ""
        self._busy = False
        self._posted_url = ""
        self._draw()

    @classmethod
    def from_menu(
        cls,
        author: discord.Member | discord.User,
        guild: discord.Guild,
        menu: dict[str, Any],
        options: list[Any],
        parent: BaseView | None = None,
        *,
        as_copy: bool = False,
        channel: _GuildMessageable | None = None,
    ) -> RoleMenuBuilder:
        """Load a saved menu: to change it, or as a copy that becomes a new menu."""
        draft = RoleMenuDraft.from_menu(menu, options)
        if as_copy:
            draft.title = f"{draft.title} (copy)"[:100]
        # Show a role by the name it has now, not the one it had when it was added.
        for index, mine in enumerate(draft.roles):
            role = resources.resolve_role(guild, role_id=mine.role_id)
            if role is not None and mine.role_id is not None:
                draft.roles[index] = with_id(mine, mine.role_id, role.name)
        return cls(
            author,
            guild,
            channel
            or _as_messageable(
                resources.resolve_channel(guild, channel_id=int(menu["channel_id"])),
            ),
            parent=parent,
            menu_id=None if as_copy else int(menu["menu_id"]),
            draft=draft,
        )

    # -- drawing -----------------------------------------------------------

    def build_message(self) -> tuple[discord.Embed, list[discord.File]]:
        """The menu itself, or on the first step what can be made."""
        if self.screen == "start":
            embed = discord.Embed(
                title="🎭 New role menu",
                description="**What should members pick?**\n\n"
                + "\n".join(
                    f"**{t.label}**\n{t.about}" for t in presentation.templates()
                )
                + "\n**✨ Start empty**\nUse roles you already have.",
                color=presentation.theme_color(None),
            )
            embed.set_footer(text="You see the menu first. Nothing is posted yet.")
            return embed, []
        return build_menu_message(
            self.draft.menu_row(), self.draft.option_rows(), self.guild
        )

    def build_embed(self) -> discord.Embed:
        return self.build_message()[0]

    def content(self, note: str = "") -> str | None:
        """The lines above the preview: what this is, and what this step asks."""
        if self.screen == "start":
            return note or None
        where = self.channel.mention if self.channel is not None else "your channel"
        if self.screen == "posted":
            return f"✅ **Your menu is in {where}.** {note}".strip()
        if self.menu_id is None:
            top = (
                f"👀 **This is what members will see in {where}.** "
                "Nothing is posted or created yet."
            )
        else:
            top = (
                f"👀 **This is what members will see in {where}.** "
                "Your changes are not saved yet."
            )
        asks = {
            "roles": "🏷️ Tick the roles members may pick.",
            "ready": "📦 Choose a group, then tick its roles.",
            "rule": "How many may one member pick?",
            "channel": "📍 Where should the menu go?",
            "look": "🎨 Choose how it looks.",
            "staff": self._staff_question(),
        }.get(self.screen, "")
        return "\n".join(line for line in (top, note, asks) if line)

    def _staff_question(self) -> str:
        lines = []
        for mine in self._asking:
            role = resources.resolve_role(self.guild, role_id=mine.role_id)
            power = staff_power(role) or "has extra permissions"
            lines.append(f"⚠️ **{mine.name}** {power}.")
        return "\n".join(
            [*lines, "Every member could give this to themselves. Add it anyway?"]
        )

    def _draw(self) -> None:
        """Rebuild the controls for the step that is showing."""
        self.clear_items()
        if self.screen == "start":
            self._draw_start()
            return
        if self.screen == "posted":
            if self._posted_url:
                self.add_item(
                    discord.ui.Button(label="👀 Go to it", url=self._posted_url)
                )
            self._button("✏️ Change it", self._go("main"), 0)
            self._button("➕ Another one", self._another, 0)
            if self.parent is not None:
                self._button("↩ All menus", self._leave, 0)
            return
        main = self.screen == "main"
        self._preview_menu(
            self.draft.menu_row(), self.draft.option_rows(), rows=2 if main else 1
        )
        if main:
            self._draw_main()
        else:
            getattr(self, f"_draw_{self.screen}")()

    def _draw_start(self) -> None:
        options = [
            discord.SelectOption(label=t.label, value=t.key, description=t.about[:100])
            for t in presentation.templates()
        ]
        options.append(
            discord.SelectOption(
                label="✨ Start empty",
                value=_EMPTY,
                description="Use roles you already have.",
            ),
        )
        self._choose("What should members pick?", options, self._pick_recipe, 0)
        if self.parent is not None:
            self._button("↩ Back", self._leave, 1)

    def _draw_main(self) -> None:
        draft = self.draft
        self._button(f"🏷️ Roles ({len(draft.roles)})", self._open_roles, 2)
        self._button("📝 Words", self._open_words, 2)
        self._button(f"☝️ {draft.rule_words}", self._go("rule"), 2)
        self._button("🎨 Look", self._go("look"), 2)
        if self.menu_id is None:
            name = getattr(self.channel, "name", None)
            self._button(
                f"📍 #{name}"[:40] if name else "📍 Channel", self._go("channel"), 2
            )
        new = len(draft.new_roles)
        roles = f" and make {new} new role{'' if new == 1 else 's'}" if new else ""
        verb = "🚀 Post" if self.menu_id is None else "💾 Save"
        self._button(f"{verb}{roles}", self._commit, 3, discord.ButtonStyle.success)
        if self.menu_id is None:
            self._button("🎭 Another kind", self._go("start"), 3)
        if self.parent is not None:
            self._button("↩ All menus", self._leave, 3)

    def _draw_roles(self) -> None:
        self._draw_ticks(self._choices, row=1)
        pages = -(-len(self._choices) // _PAGE)
        if pages > 1:
            self._button("◀ Previous", self._turn(-1), 2, disabled=self._page == 0)
            self._button(
                "More roles ▶", self._turn(1), 2, disabled=self._page + 1 >= pages
            )
        self._button("✓ Done", self._go("main"), 3, discord.ButtonStyle.success)
        self._button("➕ New role", self._open_new_role, 3)
        self._button("📦 Ready-made roles", self._go("ready"), 3)

    def _draw_ready(self) -> None:
        options = [
            discord.SelectOption(
                label="🎨 Name colours",
                value=_COLOURS,
                default=self._pack == _COLOURS,
            ),
        ]
        if self._gradients_work():
            options.append(
                discord.SelectOption(
                    label="✨ Two-colour names",
                    value=_GRADIENTS,
                    default=self._pack == _GRADIENTS,
                ),
            )
        options += [
            discord.SelectOption(
                label=pack.label,
                value=pack.key,
                description=pack.description[:100],
                default=self._pack == pack.key,
            )
            for pack in role_packs.packs()
            if pack.key not in _NOT_FOR_MEMBERS
        ]
        self._choose("Choose a group…", options[:_PAGE], self._pick_pack, 1)
        if self._pack:
            self._draw_ticks(self._pack_roles(), row=2)
        self._button("✓ Done", self._go("main"), 3, discord.ButtonStyle.success)
        self._button("↩ My own roles", self._open_roles, 3)

    def _draw_rule(self) -> None:
        self._choose(
            "Members may pick…",
            [
                discord.SelectOption(
                    label=label,
                    value=key,
                    description=about or None,
                    default=key == self.draft.rule,
                )
                for key, label, about in _RULES
            ],
            self._pick_rule,
            1,
        )
        self._button("✓ Done", self._go("main"), 2, discord.ButtonStyle.success)

    def _draw_channel(self) -> None:
        channels = list(self.guild.text_channels)
        if channels:
            attach_channel_select(
                self,
                channels,
                self._pick_channel,
                placeholder="Post the menu in…",
                select_row=1,
                nav_row=2,
            )
        self._button("✓ Done", self._go("main"), 3, discord.ButtonStyle.success)

    def _draw_look(self) -> None:
        draft = self.draft
        self._choose(
            "Colour of the bar…",
            [
                discord.SelectOption(
                    label=f"Bar: {t.label}", value=t.key, default=t.key == draft.theme
                )
                for t in presentation.themes()
            ],
            self._pick_theme,
            1,
        )
        cards = [("No banner", _NO_CARD)] + [
            (f"Banner: {card.label}", card.key)
            for card in presentation.card_templates()
        ]
        self._choose(
            "Banner above the menu…",
            [
                discord.SelectOption(
                    label=label,
                    value=key,
                    default=key == (draft.card_template or _NO_CARD),
                )
                for label, key in cards
            ],
            self._pick_card,
            2,
        )
        other = "a list" if draft.style == "button" else "buttons"
        self._button(f"Use {other}", self._swap_style, 3)
        self._button(
            "Hide the count" if draft.show_counts else "Show how many picked it",
            self._swap_counts,
            3,
        )
        if draft.card_template:
            self._button("Words on the banner", self._open_banner_words, 3)
        self._button("✓ Done", self._go("main"), 4, discord.ButtonStyle.success)

    def _draw_staff(self) -> None:
        self._button("Leave it out", self._refuse_staff, 1, discord.ButtonStyle.success)
        self._button("Add it anyway", self._allow_staff, 1, discord.ButtonStyle.danger)

    def _draw_ticks(self, choices: list[DraftRole], *, row: int) -> None:
        """A list where the roles of the menu are ticked, one page at a time."""
        start = self._page * _PAGE if self.screen == "roles" else 0
        shown = choices[start : start + _PAGE]
        if not shown:
            self._choose(
                "You have no roles I can give. Make a new one.",
                [discord.SelectOption(label="No roles", value=_EMPTY)],
                self._only_preview,
                row,
                disabled=True,
            )
            return
        options = []
        for index, mine in enumerate(shown):
            role = resources.resolve_role(self.guild, role_id=mine.role_id)
            power = staff_power(role)
            about = "New: made when you post" if mine.is_new else "In your server"
            options.append(
                discord.SelectOption(
                    label=mine.name[:100],
                    value=str(index),
                    emoji=mine.emoji or None,
                    description=f"⚠️ Staff role: {power}" if power else about,
                    default=self.draft.has(mine),
                ),
            )

        async def ticked(interaction: discord.Interaction, values: list[str]) -> None:
            chosen = {int(value) for value in values}
            await self._set_ticks(interaction, shown, chosen)

        self._choose(
            "Tick the roles members may pick…",
            options,
            ticked,
            row,
            min_values=0,
            max_values=len(options),
        )

    async def _show(
        self,
        interaction: discord.Interaction,
        screen: str | None = None,
        note: str = "",
    ) -> None:
        self.screen = screen or self.screen
        self._draw()
        embed, files = self.build_message()
        await self._swap(
            interaction,
            content=self.content(note),
            embed=embed,
            view=self,
            files=files,
        )

    def _go(self, screen: str) -> _Press:
        async def go(interaction: discord.Interaction) -> None:
            await self._show(interaction, screen)

        return go

    async def _leave(self, interaction: discord.Interaction) -> None:
        if isinstance(self.parent, RoleMenuListView):
            await self.parent.show_list(interaction)

    async def _another(self, interaction: discord.Interaction) -> None:
        builder = RoleMenuBuilder(
            interaction.user, self.guild, self.channel, parent=self.parent
        )
        await builder._show(interaction)

    # -- the choices -------------------------------------------------------

    async def _pick_recipe(
        self,
        interaction: discord.Interaction,
        values: list[str],
    ) -> None:
        recipe = presentation.get_template(values[0])
        if recipe is None:
            self.draft = RoleMenuDraft()
            await self._open_roles(interaction)
            return
        draft = draft_of(recipe)
        # Use a role of that name when there is one, unless it is staff or too high.
        suggested = [self._adopt(role) for role in draft.roles]
        draft.roles = [
            r for r in suggested if not self._refused(r) and not self._power(r)
        ]
        self.draft = draft
        await self._show(interaction, "main")

    def _adopt(self, mine: DraftRole) -> DraftRole:
        """*mine* as the role of that name in the server, when there is one."""
        if not mine.is_new:
            return mine
        role = resources.resolve_role(self.guild, name=mine.name)
        return with_id(mine, role.id, role.name) if role is not None else mine

    def _power(self, mine: DraftRole) -> str | None:
        return staff_power(resources.resolve_role(self.guild, role_id=mine.role_id))

    def _refused(self, mine: DraftRole) -> str | None:
        """Why this role can not be given by the bot or by this person."""
        if mine.is_new or mine.role_id in self._saved:
            return None
        role = resources.resolve_role(self.guild, role_id=mine.role_id)
        if role is None:
            return f"**{mine.name}** is no longer there."
        verdict = role_feasibility.evaluate_role(
            role,
            bot_member=self.guild.me,
            actor=self._author if isinstance(self._author, discord.Member) else None,
        )
        if verdict.ok:
            return None
        return f"**{mine.name}** can't be used: {role_feasibility.remedy_for(verdict.code)}"

    async def _open_roles(self, interaction: discord.Interaction) -> None:
        manageable, _ = role_feasibility.manageable_roles(
            self.guild.roles,
            bot_member=self.guild.me,
            actor=(
                interaction.user
                if isinstance(interaction.user, discord.Member)
                else None
            ),
        )
        rest = [DraftRole(role.name, role.id) for role in reversed(manageable)]
        self._choices = [
            *self.draft.roles,
            *(role for role in rest if not self.draft.has(role)),
        ]
        self._page = 0
        await self._show(interaction, "roles")

    def _turn(self, step: int) -> _Press:
        async def turn(interaction: discord.Interaction) -> None:
            self._page = max(0, self._page + step)
            await self._show(interaction)

        return turn

    async def _set_ticks(
        self,
        interaction: discord.Interaction,
        shown: list[DraftRole],
        chosen: set[int],
    ) -> None:
        """Keep what other pages chose; only this page's ticks change."""
        for index, mine in enumerate(shown):
            if index not in chosen:
                self.draft.drop(mine)
        await self._add(interaction, [shown[index] for index in sorted(chosen)])

    async def _add(
        self,
        interaction: discord.Interaction,
        wanted: list[DraftRole],
        note: str = "",
    ) -> None:
        """Add roles, but ask first about one that gives a member staff power."""
        notes = [note] if note else []
        ask = []
        for mine in map(self._adopt, wanted):
            if self.draft.has(mine):
                continue
            refused = self._refused(mine)
            if refused:
                notes.append(f"⚠️ {refused}")
            elif self._power(mine) and mine.role_id not in self._allowed:
                ask.append(mine)
            elif not self.draft.add(mine):
                notes.append(f"⚠️ A menu holds {MAX_MENU_ROLES} roles at most.")
                break
        text = "\n".join(notes)[:900]
        if ask:
            self._asking = ask
            self._after_asking = self.screen
            await self._show(interaction, "staff", text)
            return
        await self._show(interaction, note=text)

    async def _refuse_staff(self, interaction: discord.Interaction) -> None:
        for mine in self._asking:
            self.draft.drop(mine)
        self._asking = []
        await self._show(interaction, self._after_asking)

    async def _allow_staff(self, interaction: discord.Interaction) -> None:
        self._allowed |= {mine.role_id for mine in self._asking if mine.role_id}
        wanted, self._asking = self._asking, []
        self.screen = self._after_asking
        await self._add(interaction, wanted)

    def _gradients_work(self) -> bool:
        from services.reaction_role_service import supports_role_gradients

        return supports_role_gradients(self.guild)

    def _pack_roles(self) -> list[DraftRole]:
        if self._pack == _COLOURS:
            found = [DraftRole(name, color=value) for name, value in _COLOR_OPTIONS]
        elif self._pack == _GRADIENTS:
            found = [
                DraftRole(
                    preset.name,
                    color=f"#{preset.primary:06x}",
                    secondary=f"#{preset.secondary:06x}",
                )
                for preset in presentation.gradient_presets()
            ]
        else:
            pack = role_packs.get_pack(self._pack)
            found = [
                DraftRole(role.name, emoji=role.emoji, color=role.color)
                for role in (pack.roles if pack else ())
            ]
        return [self._adopt(role) for role in found]

    async def _pick_pack(
        self,
        interaction: discord.Interaction,
        values: list[str],
    ) -> None:
        self._pack = values[0]
        await self._show(interaction)

    async def _pick_rule(
        self,
        interaction: discord.Interaction,
        values: list[str],
    ) -> None:
        self.draft.set_rule(values[0])
        await self._show(interaction, "main")

    async def _pick_channel(
        self,
        interaction: discord.Interaction,
        channel_id: int,
    ) -> None:
        target = _as_messageable(
            resources.resolve_channel(self.guild, channel_id=channel_id),
        )
        if target is None:
            await self._show(interaction, note="⚠️ That channel is no longer there.")
            return
        problem = _cannot_post(
            target, self.guild.me, picture=bool(self.draft.card_template)
        )
        if problem:
            await self._show(interaction, note=f"⚠️ {problem}")
            return
        self.channel = target
        await self._show(interaction, "main")

    async def _pick_theme(
        self,
        interaction: discord.Interaction,
        values: list[str],
    ) -> None:
        self.draft.theme = values[0]
        await self._show(interaction)

    async def _pick_card(
        self,
        interaction: discord.Interaction,
        values: list[str],
    ) -> None:
        self.draft.card_template = None if values[0] == _NO_CARD else values[0]
        await self._show(interaction)

    async def _swap_style(self, interaction: discord.Interaction) -> None:
        self.draft.style = "dropdown" if self.draft.style == "button" else "button"
        await self._show(interaction)

    async def _swap_counts(self, interaction: discord.Interaction) -> None:
        self.draft.show_counts = not self.draft.show_counts
        await self._show(interaction)

    async def _open_words(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(_WordsModal(self))

    async def _open_banner_words(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(_BannerModal(self))

    async def _open_new_role(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(_NewRoleModal(self))

    # -- post or save ------------------------------------------------------

    async def _commit(self, interaction: discord.Interaction) -> None:
        if self._busy:
            await safe_defer(interaction)  # a second press while the first one works
            return
        self._busy = True
        try:
            if await safe_defer(interaction):
                await self._post_or_save(interaction)
        finally:
            self._busy = False

    async def _post_or_save(self, interaction: discord.Interaction) -> None:
        channel = self.channel
        # Somebody may have made, changed or deleted a role in the meantime.
        self.draft.roles = [self._adopt(role) for role in self.draft.roles]
        self.draft.roles = [
            role
            for role in self.draft.roles
            if role.is_new
            or resources.resolve_role(self.guild, role_id=role.role_id) is not None
        ]
        if not self.draft.roles:
            await self._show(interaction, "main", "⚠️ Add at least one role first.")
            return
        refused = [text for role in self.draft.roles if (text := self._refused(role))]
        if refused:
            await self._show(interaction, "main", "⚠️ " + "\n⚠️ ".join(refused)[:900])
            return
        ask = [
            role
            for role in self.draft.roles
            if self._power(role) and role.role_id not in self._allowed
        ]
        if ask:
            self._asking, self._after_asking = ask, "main"
            await self._show(interaction, "staff")
            return
        if self.menu_id is None:
            if channel is None:
                await self._show(interaction, "channel", "⚠️ Choose a channel first.")
                return
            problem = _cannot_post(
                channel, self.guild.me, picture=bool(self.draft.card_template)
            )
            if problem:
                await self._show(interaction, "main", f"⚠️ {problem}")
                return
        made, failed = await self._make_roles(interaction)
        if failed:
            did = f" I did make: {', '.join(made)}." if made else ""
            await self._show(
                interaction,
                "main",
                f"⚠️ I could not make {failed} Nothing is posted.{did}"[:900],
            )
            return
        count = f"{len(made)} new role{'' if len(made) == 1 else 's'}"
        note = f"I made {count}." if made else ""
        if self.menu_id is None:
            await self._post(interaction, channel, note)
        else:
            await self._save(interaction, note)

    async def _make_roles(
        self,
        interaction: discord.Interaction,
    ) -> tuple[list[str], str]:
        """Make the new roles; the draft remembers each, so a retry makes no double."""
        from services import reaction_role_service

        made: list[str] = []
        for index, mine in enumerate(self.draft.roles):
            if not mine.is_new:
                continue
            role_id, created, why = await reaction_role_service.ensure_color_role(
                self.guild,
                name=mine.name,
                color=_parse_color(mine.color),
                secondary=_parse_color(mine.secondary) if mine.secondary else None,
                actor=interaction.user,
            )
            if role_id is None:
                return made, f"**{mine.name}**: {why or 'Discord refused it.'}"
            self.draft.roles[index] = with_id(mine, role_id)
            if created:
                made.append(mine.name)
        return made, ""

    def _fields(self, interaction: discord.Interaction) -> dict[str, Any]:
        """What both saving and posting hand to the service."""
        from services.reaction_role_service import RoleOption

        draft = self.draft
        return {
            "guild_id": self.guild.id,
            "title": draft.title,
            "description": draft.description,
            "style": draft.style,
            "mode": draft.mode,
            "max_roles": draft.max_roles,
            "options": [
                RoleOption(role_id=role.role_id, emoji=role.emoji, label=role.name)
                for role in draft.roles
                if role.role_id is not None
            ],
            "theme": draft.theme,
            "card_template": draft.card_template,
            "card_text": draft.card_text,
            "show_counts": draft.show_counts,
            "actor_id": interaction.user.id,
        }

    async def _post(
        self,
        interaction: discord.Interaction,
        channel: Any,
        note: str,
    ) -> None:
        from services import reaction_role_service as service

        menu_id = await service.create_menu(
            channel_id=channel.id, **self._fields(interaction)
        )
        menu = await service.get_menu(menu_id)
        rows = _option_dicts(await service.get_menu_options(menu_id))
        view = RoleMenuView(menu, rows)
        embed, files = build_menu_message(menu or {}, rows, self.guild)
        try:
            message = await channel.send(embed=embed, view=view, files=files)
        except discord.HTTPException:
            logger.warning("role menu could not be posted", exc_info=True)
            # Without its message the menu would stay behind as a second one.
            await service.delete_menu(
                menu_id=menu_id, guild_id=self.guild.id, actor_id=interaction.user.id
            )
            await self._show(
                interaction, "main", f"⚠️ Discord refused the message. {note}".strip()
            )
            return
        await service.set_menu_message(menu_id, message.id)
        interaction.client.add_view(view, message_id=message.id)
        self.menu_id = menu_id
        self._posted_url = _message_url(self.guild.id, channel.id, message.id)
        await self._show(
            interaction, "posted", f"{note} Members can pick right away.".strip()
        )

    async def _save(self, interaction: discord.Interaction, note: str) -> None:
        from services import reaction_role_service as service

        if self.menu_id is None:  # pragma: no cover - guarded by _post_or_save
            return
        if await service.get_menu(self.menu_id) is None:
            self.menu_id = None
            await self._show(
                interaction,
                "main",
                "⚠️ Somebody deleted this menu. You can post it as a new one.",
            )
            return
        await service.update_menu(menu_id=self.menu_id, **self._fields(interaction))
        menu = await service.get_menu(self.menu_id) or {}
        rows = _option_dicts(await service.get_menu_options(self.menu_id))
        view = RoleMenuView(menu, rows)
        channel = resources.resolve_channel(
            self.guild,
            channel_id=int(menu.get("channel_id") or 0),
        )
        updated = False
        if menu.get("message_id") and isinstance(channel, discord.abc.Messageable):
            try:
                message = await channel.fetch_message(int(menu["message_id"]))
                embed, files = build_menu_message(menu, rows, self.guild)
                # ``attachments=`` replaces the card (or clears it when [] —
                # so removing a card on edit drops the old image too).
                await message.edit(embed=embed, view=view, attachments=files)
                interaction.client.add_view(view, message_id=message.id)
                self._posted_url = message.jump_url
                updated = True
            except discord.HTTPException:
                logger.info("posted role menu not updated", exc_info=True)
        if updated:
            await self._show(interaction, "posted", f"Your changes are live. {note}")
            return
        await self._show(
            interaction,
            "main",
            "💾 Saved, but I can't reach the posted message. Press **↩ All menus**, "
            "open this menu and choose **📤 Post it again**.",
        )


# ---------------------------------------------------------------------------
# Forms
# ---------------------------------------------------------------------------


class _BuilderModal(discord.ui.Modal):
    """A form of the builder; its answer lands in the same message."""

    def __init__(self, builder: RoleMenuBuilder) -> None:
        super().__init__()
        self.builder = builder

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await self.builder.interaction_check(interaction)


class _WordsModal(_BuilderModal, title="Words on the menu"):  # type: ignore[call-arg]
    title_in = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="Title",
        placeholder="Pick your roles",
        max_length=100,
    )
    desc_in = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="Text under the title",
        style=discord.TextStyle.paragraph,
        required=False,
        max_length=2000,
    )

    def __init__(self, builder: RoleMenuBuilder) -> None:
        super().__init__(builder)
        self.title_in.default = builder.draft.title
        self.desc_in.default = builder.draft.description or ""

    async def on_submit(self, interaction: discord.Interaction) -> None:
        self.builder.draft.title = self.title_in.value.strip() or "Pick your roles"
        self.builder.draft.description = self.desc_in.value.strip() or None
        await self.builder._show(interaction)


class _BannerModal(_BuilderModal, title="Words on the banner"):  # type: ignore[call-arg]
    text_in = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="Second line on the banner",
        placeholder="e.g. Choose your roles below",
        required=False,
        max_length=80,
    )

    def __init__(self, builder: RoleMenuBuilder) -> None:
        super().__init__(builder)
        self.text_in.default = builder.draft.card_text or ""

    async def on_submit(self, interaction: discord.Interaction) -> None:
        self.builder.draft.card_text = self.text_in.value.strip() or None
        await self.builder._show(interaction)


def read_colour(text: str) -> str | None:
    """A colour name from the list or a code like ``#ff8800``, as ``#rrggbb``."""
    text = text.strip()
    for name, value in _COLOR_OPTIONS:
        if name.casefold() == text.casefold():
            return value
    if re.fullmatch(r"#?[0-9a-fA-F]{6}", text):
        return "#" + text.lstrip("#").lower()
    return None


class _NewRoleModal(_BuilderModal, title="New role"):  # type: ignore[call-arg]
    names_in = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="Name (one per line for several)",
        style=discord.TextStyle.paragraph,
        placeholder="Artist\nWriter",
        max_length=1000,
    )
    colour_in = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="Colour (a name or a code)",
        placeholder="Blue or #3498db",
        required=False,
        max_length=20,
    )
    second_in = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="Second colour, for a two-colour name",
        required=False,
        max_length=20,
    )

    def __init__(self, builder: RoleMenuBuilder) -> None:
        super().__init__(builder)
        if not builder._gradients_work():
            self.remove_item(self.second_in)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        typed = (self.colour_in.value, self.second_in.value)
        colours = [read_colour(text) if text else None for text in typed]
        wrong = [
            text
            for text, value in zip(typed, colours, strict=True)
            if text and not value
        ]
        names = [part.strip()[:100] for part in self.names_in.value.split("\n")]
        wanted = [
            DraftRole(
                name,
                color=colours[0] or DraftRole.color,
                secondary=colours[1],
            )
            for name in names
            if name
        ]
        if wrong:
            await self.builder._show(
                interaction,
                note=f"⚠️ I don't know the colour “{wrong[0]}”. Try Blue, or a code "
                "like #3498db. No role was added.",
            )
            return
        known = self.builder._choices
        for role in map(self.builder._adopt, wanted):
            if not any(role.same_as(mine) for mine in known):
                known.insert(0, role)
        self.builder._page = 0
        await self.builder._add(interaction, wanted)


__all__ = ["RoleMenuBuilder", "RoleMenuListView", "read_colour"]
