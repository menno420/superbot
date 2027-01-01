"""The member-facing role menu — a restart-durable button/dropdown self-role panel.

This is the modern surface Carl-bot lacks at its core (plan §4 PR 2 / Surface B):
a public message anyone can click to self-assign roles, with **server-side** mode
enforcement (``unique`` / ``verify`` / ``max_roles``) and an **ephemeral**
confirmation — no stale reactions, no "un-react to remove" confusion.

It is a :class:`PersistentView` so it survives restarts: every component carries a
static ``role_menu:{menu_id}:…`` custom_id, and :func:`reattach_role_menus` re-binds
a fresh view to each posted menu message at boot. The view holds only the menu's
*immutable config* (menu id + the option list), never per-user state — every click
acts on ``interaction.user`` and the authoritative menu row is re-read inside the
audited service.

All assignment goes through :mod:`services.reaction_role_service`; this module is a
thin UI over that seam (no DB writes, no role math here).
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import logging
from time import monotonic

import discord
from aiohttp import ClientError
from discord.ext import commands

from core.runtime import resources
from core.runtime.interaction_helpers import safe_defer, safe_followup
from core.runtime.persistent_views import PersistentView
from utils import role_menu_presentation as presentation
from utils import role_menu_render
from utils.role_menu_draft import MAX_MENU_ROLES
from views.base import BaseView, handle_view_error
from views.roles import role_menu_counter

logger = logging.getLogger("bot.views.role_menu")


# The attachment filename a banner card is sent under (the embed image references
# ``attachment://`` this name); kept stable so an edit replaces the same slot.
_CARD_FILENAME = "role_menu_card.png"


def build_menu_embed(
    menu: dict,
    options: list[dict],
    guild: discord.Guild,
) -> discord.Embed:
    """Render a menu row + its options into its themed embed."""
    theme = presentation.get_theme(menu.get("theme"))
    embed = discord.Embed(
        title=None
        if menu.get("hide_title")
        else menu.get("title") or "Pick your roles",
        description=menu.get("description") or None,
        color=theme.color,
    )

    # Live sign-up counter (opt-in, migration 103): current holders per role +
    # the distinct total, computed in one pass and rendered inline + in the footer.
    show_counts = bool(menu.get("show_counts"))
    counts: dict[int, int] = {}
    total = 0
    if show_counts:
        counts, total = role_menu_counter.collect_counts(
            guild,
            [int(opt["role_id"]) for opt in options],
        )

    lines: list[str] = []
    for opt in options:
        # A builder's preview may hold roles that are made when the menu is posted.
        role = (
            None
            if opt.get("new")
            else resources.resolve_role(guild, role_id=int(opt["role_id"]))
        )
        if role is None and not opt.get("new"):
            continue
        emoji = opt.get("emoji")
        name = role.mention if role else f"**{str(opt.get('label'))[:30]}**"
        line = f"{emoji} {name}" if emoji else name
        if show_counts:
            line += f" · {role_menu_counter.format_count(counts.get(int(opt['role_id']), 0))}"
        lines.append(line)
    if lines:
        embed.add_field(name="Roles", value="\n".join(lines), inline=False)

    footer = _menu_footer(menu, getattr(guild, "id", 0))
    if show_counts:
        footer = f"{footer}  ·  {role_menu_counter.format_total(total)}"
    embed.set_footer(text=footer)
    return embed


def _menu_footer(menu: dict, guild_id: int) -> str:
    mode = menu.get("mode", "normal")
    max_roles = int(menu.get("max_roles") or 0)
    hint = {
        "unique": "Pick one — choosing another swaps it.",
        "verify": "Tap to claim — this menu only ever adds a role.",
    }.get(mode)
    if mode == "normal" and menu.get("style", "dropdown") != "button":
        from services.role_cutover import legacy_blocked

        hint = (
            "Select roles to keep from this menu. Other grants stay active."
            if legacy_blocked(guild_id)
            else "Select every role you want to keep. Unselected roles on this menu are removed."
        )
        if max_roles:
            hint += f" Choose up to {max_roles}."
    elif not hint and max_roles:
        hint = f"You can hold up to {max_roles} of these roles."
    return (
        hint
        or presentation.get_theme(menu.get("theme")).footer
        or "Pick the roles you want."
    )


def _version(menu: dict, ids: list[int]) -> str:
    """Bind the submitted control to the ordered choices and their rules."""
    parts = (
        menu.get("style", "dropdown"),
        menu.get("mode", "normal"),
        int(menu.get("max_roles") or 0),
        tuple(ids),
        menu.get("title") or "Pick your roles",
        menu.get("description") or "",
        menu.get("card_text") or "",
        bool(menu.get("hide_title")),
        bool(menu.get("hide_banner_title")),
    )
    return ":" + hashlib.blake2s(repr(parts).encode(), digest_size=12).hexdigest()


def _matches_post(
    message: discord.Message, menu_id: int, menu: dict, *, legacy: bool = False
) -> bool:
    """Compare Discord's post, not the view rebuilt from newer rows on restart."""
    if len(message.embeds) != 1 or not menu["role_ids"]:
        return False
    footer = message.embeds[0].footer.text or ""
    if footer.partition("  ·  ")[0] != _menu_footer(menu, menu["guild_id"]):
        return False
    prefix = f"role_menu:{menu_id}:"
    suffix = "" if legacy else _version(menu, menu["role_ids"])
    controls = []
    for row in message.components:
        if not isinstance(row, discord.ActionRow):
            return False
        for item in row.children:
            if isinstance(item, discord.Button) and item.custom_id == prefix + "roster":
                continue
            controls.append(item)
    if menu["style"] == "button":
        return len(controls) == len(menu["role_ids"]) and all(
            isinstance(item, discord.Button)
            and item.custom_id == f"{prefix}role:{rid}{suffix}"
            for item, rid in zip(controls, menu["role_ids"], strict=True)
        )
    if len(controls) != 1 or not isinstance(controls[0], discord.SelectMenu):
        return False
    select = controls[0]
    return (
        select.custom_id == prefix + "select" + suffix
        and [opt.value for opt in select.options] == list(map(str, menu["role_ids"]))
        and (select.min_values, select.max_values)
        == select_bounds(menu["mode"], menu["max_roles"], len(menu["role_ids"]))
    )


def render_menu_card(menu: dict) -> bytes | None:
    """Render a menu's optional banner card → PNG bytes, or ``None`` (no card / no PIL).

    Returns ``None`` when the menu carries no ``card_template``, the template key is
    unknown, or Pillow is unavailable — so every caller degrades to embed-only. The
    card's accent is the menu theme's colour so the banner matches the embed.
    """
    card = presentation.get_card_template(menu.get("card_template"))
    if card is None:
        return None
    theme = presentation.get_theme(menu.get("theme"))
    return role_menu_render.render_role_menu_card(
        style=card.style,
        title=menu.get("title") or "Pick your roles",
        hide_title=bool(menu.get("hide_banner_title")),
        overlay=(menu.get("card_text") or None),
        accent=theme.color.to_rgb(),
    )


def build_menu_message(
    menu: dict,
    options: list[dict],
    guild: discord.Guild,
) -> tuple[discord.Embed, list[discord.File]]:
    """Compose a menu's message body: the themed embed + an optional banner card.

    When the menu has a banner card (and Pillow is available) the embed's image is
    set to the attached card; otherwise the file list is empty and the embed is
    image-free. Callers send with ``files=`` (post/repost) or edit with
    ``attachments=`` (edit-in-place) — passing ``[]`` removes a prior card cleanly.
    """
    embed = build_menu_embed(menu, options, guild)
    card_bytes = render_menu_card(menu)
    if card_bytes is None:
        return embed, []
    embed.set_image(url=f"attachment://{_CARD_FILENAME}")
    return embed, [discord.File(io.BytesIO(card_bytes), filename=_CARD_FILENAME)]


def select_placeholder(mode: str) -> str:
    """What the closed list says: the rule of the menu, not always "roles"."""
    return "Pick one…" if mode == "unique" else "Select all roles you want to keep…"


def select_bounds(mode: str, max_roles: int, option_count: int) -> tuple[int, int]:
    """Return ``(min_values, max_values)`` for a dropdown given the menu's mode."""
    if mode == "unique":
        max_values = 1
    elif max_roles:
        max_values = min(max_roles, option_count)
    else:
        max_values = option_count
    return 0, max(1, min(max_values, MAX_MENU_ROLES))


class _RoleButton(discord.ui.Button):
    """One role-per-button toggle (the ``style='button'`` surface)."""

    def __init__(
        self,
        menu_id: int,
        role_id: int,
        label: str,
        emoji: str | None,
    ) -> None:
        super().__init__(
            label=label[:80],
            emoji=emoji or None,
            style=discord.ButtonStyle.secondary,
            custom_id=f"role_menu:{menu_id}:role:{role_id}",
        )
        self._menu_id = menu_id
        self._role_id = role_id

    async def callback(self, interaction: discord.Interaction) -> None:
        await _handle_toggle(
            interaction,
            self._menu_id,
            self._role_id,
        )


class _RoleSelect(discord.ui.Select):
    """The multi-select dropdown surface (the default)."""

    def __init__(
        self,
        menu_id: int,
        options: list[discord.SelectOption],
        *,
        min_values: int,
        max_values: int,
        placeholder: str = "Pick your roles…",
    ) -> None:
        super().__init__(
            custom_id=f"role_menu:{menu_id}:select",
            placeholder=placeholder,
            min_values=min_values,
            max_values=max_values,
            options=options or [discord.SelectOption(label="— no roles —", value="0")],
            disabled=not options,
        )
        self._menu_id = menu_id

    async def callback(self, interaction: discord.Interaction) -> None:
        values = tuple(self.values)
        if any(
            type(v) is not str
            or not v.isascii()
            or not v.isdecimal()
            or len(v) > 19
            or v.startswith("0")
            or int(v) >= 2**63
            for v in values
        ) or len(set(values)) != len(values):
            if await safe_defer(interaction, ephemeral=True, thinking=True):
                await safe_followup(
                    interaction,
                    "Invalid role choice. Reopen the current menu.",
                    ephemeral=True,
                )
            return
        selected = [int(v) for v in values]
        await _handle_selection(
            interaction,
            self._menu_id,
            selected,
        )


class _RosterButton(discord.ui.Button):
    """An ephemeral "who picked each option" roster (counted menus only).

    Read-only: it lists current holders (``role.members``), the same opt-in public
    membership the counter already surfaces — so it adds no privacy surface over
    what Discord's member list already shows.
    """

    def __init__(self, menu_id: int) -> None:
        super().__init__(
            label="Who's in?",
            emoji="👥",
            style=discord.ButtonStyle.primary,
            custom_id=f"role_menu:{menu_id}:roster",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await _handle_roster(interaction, self.view)


class RoleMenuView(PersistentView):
    """A restart-durable self-role menu rendered from a ``role_menus`` row.

    Construct with the menu row + its option rows. The no-argument form yields an
    empty view; real instances come from :func:`reattach_role_menus` and the
    builder's Post.

    NOT registered in the persistent-view anchor registry (no ``register()``):
    a role menu is a **public, data-driven message** (one persistent view per
    ``role_menus`` row), re-bound at boot by :func:`reattach_role_menus` keyed on
    the table — unlike the per-user, anchor-owned hub panels the registry's
    ``restore_anchors`` path is for (``RoleHubPanelView`` owns ``SUBSYSTEM='role'``
    there). Registering it would both collide with that key and trip the
    identity-contract ``SUBSYSTEMS`` parity check. Persistence still works: each
    component carries a static ``role_menu:{menu_id}:*`` custom_id and the view is
    bound with ``bot.add_view(..., message_id=...)``.
    """

    # The menu is a public, shared message — any member self-assigns — so the
    # anchor-ownership check in PersistentView does not apply (overridden below).

    def __init__(
        self,
        menu: dict | None = None,
        options: list[dict] | None = None,
        *,
        legacy: bool = False,
    ) -> None:
        super().__init__()
        self.menu = menu
        self.options = options or []
        if menu is None:
            return
        menu_id = int(menu["menu_id"])
        style = menu.get("style", "dropdown")
        if style == "button":
            self._build_buttons(menu_id)
        else:
            self._build_select(menu_id)
        if not legacy:
            version = _version(
                menu, [int(o["role_id"]) for o in self.options[:MAX_MENU_ROLES]]
            )
            for child in self.children:
                if isinstance(child, (discord.ui.Button, discord.ui.Select)):
                    child.custom_id = f"{child.custom_id}{version}"
        # The "Who's in?" roster rides the same opt-in as the counter, and only
        # when there's component room (Discord caps a view at 25 components — a
        # full 25-role button menu has none; RSVPs are small, so this never bites).
        if menu.get("show_counts") and len(self.children) < 25:
            self.add_item(_RosterButton(menu_id))

    def _build_buttons(self, menu_id: int) -> None:
        for opt in self.options[:MAX_MENU_ROLES]:
            label = opt.get("label") or f"Role {opt['role_id']}"
            self.add_item(
                _RoleButton(menu_id, int(opt["role_id"]), label, opt.get("emoji")),
            )

    def _build_select(self, menu_id: int) -> None:
        if self.menu is None:  # pragma: no cover - guarded by __init__
            return
        select_options: list[discord.SelectOption] = []
        for opt in self.options[:MAX_MENU_ROLES]:
            select_options.append(
                discord.SelectOption(
                    label=(opt.get("label") or f"Role {opt['role_id']}")[:100],
                    value=str(opt["role_id"]),
                    emoji=opt.get("emoji") or None,
                ),
            )
        min_values, max_values = select_bounds(
            self.menu.get("mode", "normal"),
            int(self.menu.get("max_roles") or 0),
            len(select_options),
        )
        self.add_item(
            _RoleSelect(
                menu_id,
                select_options,
                min_values=min_values,
                max_values=max_values,
                placeholder=select_placeholder(self.menu.get("mode", "normal")),
            ),
        )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        """Public menu — any guild member may self-assign (no ownership gate)."""
        return interaction.guild is not None and isinstance(
            interaction.user,
            discord.Member,
        )

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
        item: discord.ui.Item,  # type: ignore[type-arg]
    ) -> None:
        await handle_view_error(self, interaction, error, item)


# ---------------------------------------------------------------------------
# Interaction handlers (shared by both surfaces) — thin over the audited service
# ---------------------------------------------------------------------------


async def _handle_toggle(
    interaction: discord.Interaction,
    menu_id: int,
    role_id: int,
) -> None:
    await _choose(interaction, menu_id, role_id, ())


async def _handle_selection(
    interaction: discord.Interaction,
    menu_id: int,
    selected_ids: list[int],
) -> None:
    await _choose(interaction, menu_id, None, tuple(selected_ids))


_Change = tuple[tuple[int, ...], tuple[int, ...]]


class _LegacyReview(BaseView):
    """One private decision for one member and one exact proposed change."""

    def __init__(
        self,
        member: discord.Member,
        post: discord.Message,
        menu_id: int,
        clicked: int | None,
        selected: tuple[int, ...],
        version: str,
        change: _Change,
    ) -> None:
        super().__init__(member, timeout=60)
        self.deadline = monotonic() + 60
        self.member_id = member.id
        self.joined = member.joined_at
        self.post = post
        self.menu_id = menu_id
        self.clicked = clicked
        self.selected = selected
        self.version = version
        self.change = change

    def _claim(self, interaction: discord.Interaction) -> bool:
        member, guild = _require_member(interaction)
        if (
            self.is_finished()
            or member is None
            or guild is None
            or member.id != self.member_id
            or self.joined is None
            or member.joined_at != self.joined
            or self.post.guild is not guild
            or interaction.channel_id != self.post.channel.id
        ):
            return False
        self.stop()
        return True

    async def finish(self, interaction: discord.Interaction, content: str) -> None:
        """Only replace the private preview. A lost edit must never replay a choice."""
        try:
            await interaction.edit_original_response(
                content=content,
                view=None,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except (discord.HTTPException, ClientError, OSError, asyncio.TimeoutError):
            await safe_followup(
                interaction,
                content,
                ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )

    @discord.ui.button(label="Confirm changes", style=discord.ButtonStyle.green)
    async def confirm(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        if self._claim(interaction):
            await _choose(interaction, self.menu_id, self.clicked, self.selected, self)

    @discord.ui.button(label="Cancel")
    async def cancel(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        if self._claim(interaction) and await safe_defer(interaction):
            await self.finish(interaction, "Cancelled. No changes.")


async def _choose(
    interaction: discord.Interaction,
    menu_id: int,
    clicked: int | None,
    selected: tuple[int, ...],
    review: _LegacyReview | None = None,
) -> None:
    from services import reaction_role_service

    member, guild = _require_member(interaction)
    if member is None or guild is None:
        return
    fresh_response = interaction.response.type is None
    if review is None:
        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
    elif not await safe_defer(interaction):
        return
    elif monotonic() >= review.deadline:
        await review.finish(interaction, "Review expired. Reopen the menu. No changes.")
        return
    post = review.post if review else interaction.message
    if post is None or interaction.channel_id is None:
        await safe_followup(interaction, "This menu is unavailable.", ephemeral=True)
        return
    control = "select" if clicked is None else f"role:{clicked}"
    original = f"role_menu:{menu_id}:{control}"
    submitted = (interaction.data or {}).get("custom_id")
    legacy = review is not None or submitted == original
    version = ""
    preview: list[_Change] = []
    add_only = False

    def matches(menu: dict) -> bool:
        nonlocal version, add_only
        version = _version(menu, menu["role_ids"])
        if legacy:
            # Mentions render the latest name, even on an earlier preview.
            # Bind the actual review to the role state observed at that time.
            identities = []
            for rid in menu["role_ids"]:
                role = resources.resolve_role(guild, role_id=rid)
                if role is None:
                    return False
                identities.append((rid, role.name, role.permissions.value))
            version += repr(identities)
            add_only = menu["mode"] == "verify"
        if review is not None:
            if review.version != version:
                return False
        elif submitted != original + ("" if legacy else version):
            return False
        return _matches_post(post, menu_id, menu, legacy=legacy)

    def approved(add: tuple[int, ...], remove: tuple[int, ...]) -> bool:
        if review is None:
            preview.append((add, remove))
            return False
        return monotonic() < review.deadline and review.change == (add, remove)

    if clicked is None:
        outcome = await reaction_role_service.apply_selection(
            menu_id=menu_id,
            member=member,
            guild=guild,
            channel_id=interaction.channel_id,
            message_id=post.id,
            interaction_id=interaction.id,
            post_matches=matches,
            selected_ids=list(selected),
            review_change=approved if legacy else None,
        )
    else:
        outcome = await reaction_role_service.toggle_role(
            menu_id=menu_id,
            member=member,
            guild=guild,
            channel_id=interaction.channel_id,
            message_id=post.id,
            interaction_id=interaction.id,
            post_matches=matches,
            clicked_role_id=clicked,
            review_change=approved if legacy else None,
        )
    if preview:
        additions, removals = preview[0]
        if not additions and not removals:
            await safe_followup(interaction, "No changes.", ephemeral=True)
            return
        lines = [
            "**Check these changes** · This older menu needs confirmation within 60 seconds."
        ]
        if add_only:
            lines.append("This menu only adds roles. You can't leave them here.")
        for label, ids in (("Add", additions), ("Remove", removals)):
            if ids:
                lines.append(
                    label + " " + ", ".join(f"<@&{rid}> (`{rid}`)" for rid in ids)
                )
        panel = _LegacyReview(
            member, post, menu_id, clicked, selected, version, preview[0]
        )
        panel.message = await safe_followup(
            interaction,
            "\n".join(lines),
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
            view=panel,
        )
        return
    refresh = getattr(outcome, "refresh_ids", ())
    role_menu_counter.schedule_count_refresh(
        post,
        refresh
        if isinstance(refresh, tuple) and refresh
        else (*outcome.added, *outcome.removed),
    )
    if review is not None:
        await review.finish(interaction, _format_outcome(guild, outcome))
        return
    content = _format_outcome(guild, outcome)
    try:
        message = await safe_followup(interaction, content, ephemeral=True)
    except (ClientError, OSError, asyncio.TimeoutError):
        message = None
    if (
        message is None
        and fresh_response
        and interaction.response.type
        is discord.InteractionResponseType.deferred_channel_message
    ):
        # Only our own ephemeral thinking response. Never edit the shared
        # component post or rerun a role mutation after losing its receipt.
        try:
            message = await interaction.edit_original_response(
                content=content, allowed_mentions=discord.AllowedMentions.none()
            )
        except (discord.HTTPException, ClientError, OSError, asyncio.TimeoutError):
            logger.warning("Role choice receipt unavailable", exc_info=True)
    if message is not None:
        await message.delete(delay=15)


async def _handle_roster(
    interaction: discord.Interaction,
    view: discord.ui.View | None,
) -> None:
    """Only show the current, opted-in roster on its active post."""
    from services import reaction_role_service
    from views.roles.role_menu_publish import option_dicts, reserve_post

    if interaction.guild is None:
        return
    if not await safe_defer(interaction, ephemeral=True, thinking=True):
        return
    source = getattr(view, "menu", None)
    menu_id = source["menu_id"] if source else None
    embed = None
    # The opt-in flag and role list must come from the same edit. Never use
    # a previous menu's approval to show holders of replacement roles.
    async with reserve_post(interaction.guild.id, menu_id) as reserved:
        if reserved and menu_id is not None:
            menu = await reaction_role_service.get_menu(menu_id)
            if (
                menu
                and menu.get("show_counts")
                and menu["guild_id"] == interaction.guild.id
                and interaction.channel_id is not None
                and menu["channel_id"] == interaction.channel_id
                and interaction.message is not None
                and menu.get("message_id") == interaction.message.id
            ):
                options = await reaction_role_service.get_menu_options(menu_id)
                embed = role_menu_counter.build_roster_embed(
                    menu, option_dicts(options), interaction.guild
                )
    if embed is None:
        await safe_followup(interaction, "This roster is unavailable.", ephemeral=True)
        return
    message = await safe_followup(interaction, embed=embed, ephemeral=True)
    if message is not None:
        await message.delete(delay=45)


def _require_member(
    interaction: discord.Interaction,
) -> tuple[discord.Member | None, discord.Guild | None]:
    if interaction.guild is None or not isinstance(interaction.user, discord.Member):
        return None, None
    return interaction.user, interaction.guild


def _format_outcome(guild: discord.Guild, outcome) -> str:  # type: ignore[no-untyped-def]
    """Turn a service ``RoleMenuOutcome`` into an ephemeral confirmation string."""

    def names(ids: tuple[int, ...]) -> str:
        out = []
        for rid in ids:
            role = resources.resolve_role(guild, role_id=rid)
            out.append(f"**{role.name}**" if role else f"role {rid}")
        return ", ".join(out)

    parts: list[str] = []
    if outcome.added:
        parts.append(f"✅ Added {names(outcome.added)}")
    if outcome.removed:
        parts.append(f"➖ Removed {names(outcome.removed)}")
    receipt = getattr(outcome, "receipt", "")
    if isinstance(receipt, str) and receipt:
        parts.append(receipt)
    if outcome.note:
        parts.append(f"⚠️ {outcome.note}")
    if not parts:
        return "No changes."
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Restart recovery — re-bind a fresh view to every posted menu message at boot
# ---------------------------------------------------------------------------

_REATTACHED_ONCE = False
_RESTORING = False
_BOUND_POSTS: set[int] = set()


def reset_reattach_state() -> None:
    """Reset startup state between tests."""
    global _REATTACHED_ONCE
    _REATTACHED_ONCE = False
    _BOUND_POSTS.clear()


async def reattach_role_menus(bot: commands.Bot) -> int:
    """Retry incomplete startup once, then allow recovery on the next ready event."""
    global _REATTACHED_ONCE, _RESTORING
    if _REATTACHED_ONCE or _RESTORING:
        return 0
    _RESTORING = True
    restored = 0
    try:
        for attempt in range(2):
            if attempt:
                await asyncio.sleep(1)
            count, complete = await _restore_posts(bot)
            restored += count
            if complete:
                _REATTACHED_ONCE = True
                _BOUND_POSTS.clear()
                break
        else:
            logger.error("Role menu recovery incomplete. Will retry on reconnect.")
        if restored:
            logger.info("reattach_role_menus: re-bound %d role menu(s)", restored)
        return restored
    finally:
        _RESTORING = False


async def _restore_posts(bot: commands.Bot) -> tuple[int, bool]:
    """Reload locations before retrying. Never register the same post twice."""
    from services import reaction_role_service

    try:
        menus = await reaction_role_service.list_posted_menus()
    except Exception:
        logger.warning("Could not load posted role menus", exc_info=True)
        return 0, False
    restored = 0
    complete = True
    for menu in menus:
        message_id = menu.get("message_id")
        if not message_id or int(message_id) in _BOUND_POSTS:
            continue
        try:
            opts = await reaction_role_service.get_menu_options(int(menu["menu_id"]))
            options = [
                {"role_id": o.role_id, "emoji": o.emoji, "label": o.label} for o in opts
            ]
            # Existing public messages keep their old IDs. Register both forms
            # without changing Discord or trusting a client-side message copy.
            bot.add_view(
                RoleMenuView(menu, options, legacy=True), message_id=int(message_id)
            )
            bot.add_view(RoleMenuView(menu, options), message_id=int(message_id))
            _BOUND_POSTS.add(int(message_id))
            restored += 1
        except Exception as exc:
            complete = False
            logger.warning(
                "reattach_role_menus: could not re-bind menu %s (msg=%s): %s",
                menu.get("menu_id"),
                message_id,
                exc,
            )
    return restored, complete


__all__ = [
    "MAX_MENU_ROLES",
    "RoleMenuView",
    "build_menu_embed",
    "build_menu_message",
    "reattach_role_menus",
    "render_menu_card",
    "reset_reattach_state",
]
