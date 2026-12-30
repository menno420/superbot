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

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from typing import Any

import discord

from core.runtime import resources
from core.runtime.interaction_helpers import (
    safe_defer,
    safe_edit,
    safe_followup,
    was_replaced,
)
from core.runtime.permission_checks import member_has_perms_or_owner
from utils import role_feasibility, role_packs
from utils import role_menu_presentation as presentation
from utils.role_menu_draft import (
    MAX_MENU_ROLES,
    MENU_RULES,
    DraftRole,
    RoleMenuDraft,
    draft_of,
    staff_power,
    with_id,
)
from views.base import BaseView
from views.navigation import attach_back_button, back_to
from views.roles import role_menu_publish as publishing
from views.roles._helpers import _COLOR_OPTIONS
from views.roles.role_menu_view import (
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
        self._active: asyncio.Task[Any] | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await super().interaction_check(interaction):
            return False
        # Owner OR manage_roles (admins implicitly hold manage_roles). Q-0212.
        if not member_has_perms_or_owner(interaction.user, manage_roles=True):
            await interaction.response.send_message(
                "You need the **Manage Roles** permission to do that.",
                ephemeral=True,
            )
            return False

        # discord.py runs the check and callback in one task. Cover the whole
        # turn, including work before redraw, shared pickers and modal submits.
        task = asyncio.current_task()
        active = self._active
        if (
            (active is not None and not active.done() and active is not task)
            or self.is_finished()
            or self._lost_panel(interaction)
            or self._old_control(interaction)
        ):
            await interaction.response.send_message(
                "Use the latest controls once the menu has updated.",
                ephemeral=True,
            )
            return False
        if task is not None and task is not active:
            self._active = task
            task.add_done_callback(self._release)
        return True

    def _release(self, task: asyncio.Task[Any]) -> None:
        if self._active is task:
            self._active = None

    def _lost_panel(self, interaction: discord.Interaction) -> bool:
        """A previous screen can still have registered listeners.

        Trust Discord's current controls only on the same message.
        A recorded replacement always wins, even with an old payload.
        """
        message = self.message
        if message is None or not self.lost_message(message):
            return False
        source = getattr(interaction, "message", None)
        if (
            source is None
            or source.id != message.id
            or was_replaced(message.id, self, self._made_at)
        ):
            return True
        visible = {
            control
            for row in source.components
            for item in getattr(row, "children", ())
            if (control := getattr(item, "custom_id", None))
        }
        expected = {
            control
            for child in self.children
            if (control := getattr(child, "custom_id", None))
        }
        return not expected or visible != expected

    def _old_control(self, interaction: discord.Interaction) -> bool:
        if getattr(interaction, "type", None) is not discord.InteractionType.component:
            return False
        control = (interaction.data or {}).get("custom_id")
        return not any(
            getattr(item, "custom_id", None) == control for item in self.children
        )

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
        edited = await safe_edit(
            interaction,
            content=content,
            embed=embed,
            view=view,
            attachments=files or [],
            replace_panel=True,
        )
        if not edited:
            await safe_followup(
                interaction,
                "I couldn't confirm the update. Check `!rolemenu` before retrying. "
                "Unsaved edits may be lost.",
                ephemeral=True,
            )


# ---------------------------------------------------------------------------
# The menus of a server
# ---------------------------------------------------------------------------


def _recipe_options() -> list[discord.SelectOption]:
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
    return options


class RoleMenuListView(_OneMessageView):
    """A server's role menus: open one to see, change, repost, copy or delete it."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild: discord.Guild,
        channel: discord.abc.MessageableChannel | None,
        parent: BaseView | None = None,
        *,
        back_label: str = "↩ Back to Roles",
    ) -> None:
        super().__init__(author, guild, parent)
        self._unconfirmed_reposts: set[int] = set()
        self.back_label = back_label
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
                "Pick a template below or press **➕ New menu from scratch** to choose your own roles. Every suggestion is optional."
            )
        self.clear_items()
        self._choose(
            "Create a menu · template or start empty…",
            _recipe_options(),
            self._quick_start,
            0,
        )
        if choices:
            self._choose("Open a menu…", choices, self._open, 2)
        self._button(
            "➕ New menu from scratch", self._new, 1, discord.ButtonStyle.success
        )
        if pages > 1:
            self._button("◀ Previous", self._turn(-1), 1, disabled=self._page == 0)
            self._button("Next ▶", self._turn(1), 1, disabled=self._page >= pages - 1)
        if self.parent is not None:
            attach_back_button(
                self,
                label=self.back_label,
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

    async def _quick_start(
        self, interaction: discord.Interaction, values: list[str]
    ) -> None:
        builder = RoleMenuBuilder(
            interaction.user,
            self.guild,
            publishing.as_messageable(self.channel)
            or publishing.as_messageable(interaction.channel),
            parent=self,
        )
        await builder._pick_recipe(interaction, values)

    async def _new(self, interaction: discord.Interaction) -> None:
        await self._quick_start(interaction, [_EMPTY])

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
        rows = publishing.option_dicts(self.options)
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
            if int(menu["menu_id"]) in self._unconfirmed_reposts:
                content = (
                    "⚠️ I couldn't confirm the repost. Check the channel for a new "
                    "message and reopen `!rolemenu` before posting again."
                )
            else:
                self._button("📤 Post it again", self._repost, 2)
            self._button("📋 Copy", self._copy, 2)
            self._button("🗑️ Delete", self._ask_delete, 2, discord.ButtonStyle.danger)
            if posted:
                url = publishing.message_url(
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
            channel=publishing.as_messageable(self.channel) if as_copy else None,
        )
        await builder._show(interaction)

    async def _delete(self, interaction: discord.Interaction) -> None:
        await self._act(interaction, delete=True)

    async def _repost(self, interaction: discord.Interaction) -> None:
        await self._act(interaction, delete=False)

    async def _act(self, interaction: discord.Interaction, *, delete: bool) -> None:
        menu = self.menu
        if menu is None or not await safe_defer(interaction):
            return
        menu_id = int(menu["menu_id"])
        if not delete:
            if menu_id in self._unconfirmed_reposts:
                await self._show(interaction)
                return
            # Cancellation can leave a Discord message without a saved link.
            # Remember the menu even when navigating away and back in this panel.
            self._unconfirmed_reposts.add(menu_id)
        result = await publishing.act_on_preview(
            interaction.client,
            self.guild,
            interaction.user,
            menu_id,
            publishing.menu_revision(menu, self.options),
            delete=delete,
            elsewhere=self.channel,
        )
        if not delete and result.kind != "uncertain":
            self._unconfirmed_reposts.discard(menu_id)
        if result.kind == "deleted":
            await self.show_list(interaction, f"🗑️ **{menu['title']}** is deleted.")
        elif await self._load(interaction, menu_id):
            icon = "📤" if result.done else "⚠️"
            await self._show(interaction, note=f"{icon} {result.words}")


# ---------------------------------------------------------------------------
# Making or changing one menu
# ---------------------------------------------------------------------------


class _Destination(discord.ui.ChannelSelect[Any]):
    def __init__(self, builder: RoleMenuBuilder) -> None:
        name = getattr(builder.channel, "name", None)
        super().__init__(
            channel_types=[discord.ChannelType.text, discord.ChannelType.news],
            placeholder=f"Post in #{name} · Change channel…"
            if name
            else "Choose a channel to post in…",
            row=4,
        )
        self.builder = builder

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.builder._pick_channel(interaction, self.values[0].id)


class RoleMenuBuilder(_OneMessageView):
    """The steps of making or changing one menu, always with its preview."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild: discord.Guild,
        channel: publishing.GuildMessageable | None,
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
        # A previous save says nothing about the permissions a role has today.
        self._allowed: set[publishing.StaffApproval] = set()
        self._question: publishing.StaffApproval | None = None
        self._revision: str | None = None
        self._expected = (
            publishing.snapshot(self.draft) if menu_id is not None else None
        )
        self._saved = frozenset(r.role_id for r in self.draft.roles if r.role_id)
        self._asking: list[DraftRole] = []
        self._after_asking = "roles"
        self._choices: list[DraftRole] = []
        self._suggestions: set[object] = set()
        self._page = 0
        self._pack = ""
        self._busy = False
        self._creation_unconfirmed = False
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
        channel: publishing.GuildMessageable | None = None,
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
        builder = cls(
            author,
            guild,
            channel
            or publishing.as_messageable(
                publishing.post_channel(guild, int(menu["channel_id"])),
            ),
            parent=parent,
            menu_id=None if as_copy else int(menu["menu_id"]),
            draft=draft,
        )
        if not as_copy:
            builder._revision = publishing.menu_revision(menu, options)
        return builder

    # -- drawing -----------------------------------------------------------

    def build_message(self) -> tuple[discord.Embed, list[discord.File]]:
        """The menu itself, or on the first step what can be made."""
        if self.screen in {"start", "templates"}:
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
        restart = "start again" if self.menu_id is None else "reopen the saved menu"
        recovery = (
            "\nUnsaved changes expire after 10 minutes idle or a restart. "
            f"Use `!rolemenu` to {restart}."
        )
        if self.screen == "start":
            return note or None
        if self.screen == "templates":
            return (
                "Choosing a template will replace the entire draft, including your own "
                "roles and design. Existing Discord roles stay unchanged." + recovery
            )
        where = self.channel.mention if self.channel is not None else "your channel"
        if self.screen == "posted":
            return f"✅ **Your menu is in {where}.** {note}".strip()
        if self.menu_id is None:
            top = (
                f"👀 **This is what members will see in {where}.** "
                "This draft is not posted yet."
            )
        else:
            top = (
                f"👀 **This is what members will see in {where}.** "
                "Your changes are not saved yet."
            )
        if self.screen in {"main", "guide", "review"}:
            new = ", ".join(r.name for r in self.draft.new_roles)
            existing = len(self.draft.roles) - len(self.draft.new_roles)
            style = "Buttons" if self.draft.style == "button" else "Dropdown"
            top += f"\n{style} · {self.draft.rule_words} · {existing} existing"
            if new:
                top += (
                    f"\nCreate on publish: {discord.utils.escape_mentions(new[:350])}"
                )
            if self.screen == "review":
                top += f"\nPeople who can see {where} can use this menu. Check the destination before publishing."
        top += recovery
        asks = {
            "cancel": "Discard these changes? The posted menu and existing roles stay as they are.",
            "guide": (
                "**What can members choose?** Check the roles below, or edit Roles.\n"
                "**How?** Buttons show short lists. A dropdown saves space.\n"
                "**One or several?** One colour, several games. Keep the current rule or change it.\n"
                "**Where?** Check the channel above, then review."
            ),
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
        if self._asking:
            current = self._question
            if current is None:
                return "This role has changed. Leave it out and select it again."
            lines.append(
                f"⚠️ **{current.name}** · ID {current.role_id} {current.warning}."
            )
        if len(self._asking) > 1:
            lines.append(f"{len(self._asking) - 1} more to review separately.")
        return "\n".join(
            [*lines, "Every member could give this to themselves. Add it anyway?"]
        )

    def _draw(self) -> None:
        """Rebuild the controls for the step that is showing."""
        kept = {role.role_id for role in self.draft.roles}
        self._allowed = {item for item in self._allowed if item.role_id in kept}
        self.clear_items()
        if self.screen in {"start", "templates"}:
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
        options = _recipe_options()
        self._choose("What should members pick?", options, self._pick_recipe, 0)
        if self.screen == "templates":
            self._button("Keep editing", self._go("main"), 1)
        elif self.parent is not None:
            self._button("↩ Back", self._leave, 1)

    def _draw_main(self) -> None:
        draft = self.draft
        self._button(f"🏷️ Edit roles ({len(draft.roles)})", self._open_roles, 2)
        self._button("📝 Title & text", self._open_words, 2)
        self._button(f"☝️ {draft.rule_words}", self._go("rule"), 2)
        self._button("🎨 Design & banner", self._go("look"), 2)
        if self.menu_id is None:
            self.add_item(_Destination(self))
        if any(r.choice_token in self._suggestions for r in draft.roles):
            self._button("Remove suggested roles", self._replace_suggestions, 2)
        new = len(draft.new_roles)
        roles = f" and make {new} new role{'' if new == 1 else 's'}" if new else ""
        verb = "🚀 Post" if self.menu_id is None else "💾 Save"
        if draft.roles:
            self._button(f"{verb}{roles}", self._commit, 3, discord.ButtonStyle.success)
        else:
            self._button(
                "Choose roles to continue",
                self._open_roles,
                3,
                discord.ButtonStyle.primary,
            )
        if self.menu_id is None:
            self._button("🎭 Templates", self._go("templates"), 3)

        self._button("Guide", self._go("guide"), 3)
        if self.parent is not None:
            self._button("Cancel", self._go("cancel"), 3)

    async def _replace_suggestions(self, interaction: discord.Interaction) -> None:
        self.draft.roles = [
            r for r in self.draft.roles if r.choice_token not in self._suggestions
        ]
        self._suggestions.clear()
        self.draft.template = None
        await self._open_roles(interaction)

    def _draw_cancel(self) -> None:
        self._button("Keep editing", self._go("main"), 1)
        self._button("Discard draft", self._leave, 1, discord.ButtonStyle.danger)

    def _draw_guide(self) -> None:
        self._button("Roles", self._open_roles, 1)
        self._button(
            "Use buttons" if self.draft.style == "dropdown" else "Use dropdown",
            self._swap_style,
            1,
        )
        self._button("One or several?", self._go("rule"), 1)
        if self.menu_id is None:
            self._button("Where?", self._go("channel"), 1)
        self._button("Back to editor", self._go("main"), 2)
        self._button("Advanced", self._go("look"), 2)
        self._button("Review", self._go("review"), 2, discord.ButtonStyle.primary)

    def _draw_review(self) -> None:
        self._button("Back", self._go("guide"), 1)
        self._button("Edit", self._go("main"), 1)
        if self.menu_id is None and self.channel is None:
            self._button("Choose channel", self._go("channel"), 1)
        elif self.draft.roles:
            self._button(
                "Save changes" if self.menu_id else "Publish",
                self._commit,
                1,
                discord.ButtonStyle.success,
            )
        else:
            self._button("Choose roles", self._open_roles, 1)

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
            for pack in role_packs.member_packs()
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
                for key, label, about in MENU_RULES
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
            self._button("Banner text", self._open_banner_words, 3)
            self._button(
                "Show banner title" if draft.hide_banner_title else "Hide banner title",
                self._toggle_banner_title,
                4,
            )
        self._button(
            "Show message title" if draft.hide_title else "Hide message title",
            self._toggle_title,
            4,
        )
        self._button("✓ Done", self._go("main"), 4, discord.ButtonStyle.success)

    async def _toggle_title(self, interaction: discord.Interaction) -> None:
        self.draft.hide_title = not self.draft.hide_title
        await self._show(interaction)

    async def _toggle_banner_title(self, interaction: discord.Interaction) -> None:
        self.draft.hide_banner_title = not self.draft.hide_banner_title
        await self._show(interaction)

    def _draw_staff(self) -> None:
        self._question = publishing.staff_approval(self.guild, self._asking[0])
        self._button("Leave it out", self._refuse_staff, 1, discord.ButtonStyle.success)
        if self._question is not None:
            self._button(
                "Add it anyway", self._allow_staff, 1, discord.ButtonStyle.danger
            )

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
            if power:
                about = f"⚠️ Staff role: {power}"
            if mine.role_id is not None:
                suffix = f" · ID {mine.role_id}"
                about = about[: 100 - len(suffix)] + suffix
            options.append(
                discord.SelectOption(
                    label=mine.name[:100],
                    value=str(index),
                    emoji=mine.emoji or None,
                    description=about,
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
            self.stop()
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
        self._suggestions.clear()
        self._allowed.clear()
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
        self._suggestions.update(r.choice_token for r in draft.roles)
        note = "These roles are suggestions. Edit them or keep the design and use your own."
        if len(draft.roles) < len(suggested):
            note = "I left out protected or ambiguous matches. Check Roles to choose specific roles."
        await self._show(interaction, "main", note)

    def _adopt(self, mine: DraftRole) -> DraftRole:
        return publishing.adopt(self.guild, mine)

    def _power(self, mine: DraftRole) -> str | None:
        return publishing.power(self.guild, mine)

    def _refused(self, mine: DraftRole) -> str | None:
        return publishing.refused(self.guild, self._author, mine, self._saved)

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
        # Re-selecting a removed suggestion is an explicit choice.
        self._suggestions.intersection_update(r.choice_token for r in self.draft.roles)
        self.draft.template = None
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
            elif (
                self._power(mine)
                and publishing.staff_approval(self.guild, mine) not in self._allowed
            ):
                ask.append(mine)
            elif not self.draft.add(mine):
                notes.append(f"⚠️ A menu holds {MAX_MENU_ROLES} roles at most.")
                break
        if wanted:
            self.draft.template = None
        text = "\n".join(notes)[:900]
        if ask:
            self._asking = ask
            self._after_asking = self.screen
            await self._show(interaction, "staff", text)
            return
        if self._asking:
            await self._show(interaction, "staff", text)
        else:
            await self._show(interaction, note=text)

    async def _refuse_staff(self, interaction: discord.Interaction) -> None:
        if self._asking:
            self.draft.drop(self._asking.pop(0))
        if self._asking:
            await self._show(interaction, "staff")
        else:
            await self._show(interaction, self._after_asking)

    async def _allow_staff(self, interaction: discord.Interaction) -> None:
        # Approve only the ID shown, even when several staff roles were ticked.
        if self._asking:
            mine = self._asking[0]
            current = publishing.staff_approval(self.guild, mine)
            if current is None or current != self._question:
                await self._show(interaction, "staff", "Role changed. Review it again.")
                return
            self._asking.pop(0)
            self.screen = self._after_asking
            self._allowed.add(current)
            await self._add(interaction, [mine])
            if not self.draft.has(mine):
                self._allowed.discard(current)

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
        target = publishing.as_messageable(
            resources.resolve_channel(self.guild, channel_id=channel_id),
        )
        if target is None:
            await self._show(interaction, note="⚠️ That channel is no longer there.")
            return
        problem = publishing.cannot_post(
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
        if self._creation_unconfirmed:
            await self._show(
                interaction,
                "main",
                "Posting was interrupted. Check the channel and open `!rolemenu` "
                "to look for the saved menu before starting a new one.",
            )
            return
        # A cancelled create can leave both a row and a Discord post. Keep
        # this editor fenced until publish returns a definite result.
        self._creation_unconfirmed = self.menu_id is None
        result = await publishing.publish(
            interaction.client,
            self.guild,
            interaction.user,
            self.draft,
            channel=self.channel,
            menu_id=self.menu_id,
            allowed=self._allowed,
            saved=self._saved,
            expected=self._expected,
            expected_revision=self._revision,
        )
        self._creation_unconfirmed = False
        if result.kind == "staff":
            self._asking, self._after_asking = list(result.asks), "main"
            await self._show(interaction, "staff")
        elif result.kind in ("posted", "saved", "uncertain"):
            self.menu_id, self._posted_url = result.menu_id, result.url
            self._saved = frozenset(r.role_id for r in self.draft.roles if r.role_id)
            self.draft.template = None
            self._suggestions.clear()
            self._allowed.clear()
            self._expected = publishing.snapshot(self.draft)
            self._revision = result.revision
            screen = "main" if result.kind == "uncertain" else "posted"
            await self._show(interaction, screen, result.words)
        elif result.kind == "unreached":
            await self._show(
                interaction,
                "main",
                f"💾 {result.words} Check the channel first. Open `!rolemenu` and "
                "select the saved menu. If the post is there, restore access, "
                "choose **Change** and save again. Only choose **Post it again** "
                "if you confirm the post is missing.",
            )
        else:
            if result.kind == "gone":
                self.menu_id = None
            screen = "channel" if result.kind == "channel" else "main"
            words = result.words.replace("\n", "\n⚠️ ")
            await self._show(interaction, screen, f"⚠️ {words}")


# ---------------------------------------------------------------------------
# Forms
# ---------------------------------------------------------------------------


class _BuilderModal(discord.ui.Modal):
    """A form of the builder; its answer lands in the same message."""

    def __init__(self, builder: RoleMenuBuilder) -> None:
        super().__init__()
        self.builder = builder
        self._opened_on = (builder.screen, builder.draft.as_json())

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        builder = self.builder
        if not await builder.interaction_check(interaction):
            return False
        if (
            builder.is_finished()
            or builder._busy
            or self._opened_on != (builder.screen, builder.draft.as_json())
        ):
            await interaction.response.send_message(
                "This form is out of date. Nothing changed. Use the latest editor "
                "or open `!rolemenu` if it expired.",
                ephemeral=True,
            )
            return False
        return True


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
