"""Shared **📦 Role Packs** flow — bulk role creation from a curated catalogue.

Mirrors the 🎨 Colours auto-create UX (``role_menu_builder._ColourRolesView``):
pick a **category** (gaming / staff / pronouns / …), then a **multiselect** of the
predefined roles in it, then review before creating (reuse a
same-named role, else create through the audited
:func:`services.reaction_role_service.ensure_role` → ``RoleLifecycleService``).

Used by two surfaces so the behaviour is identical on both:

* the standalone role-creation panel (:class:`views.roles.creation_panel.RoleCreatePanel`)
  — bulk-create roles into the server;
* the role-menu builder (:mod:`views.roles.role_menu_builder`) — bulk-create **and**
  add the new roles to the menu draft (pass an ``on_created`` hook).

Layer: a thin UI over the service — no DB writes, no role math here. Authority
(``manage_roles``) is re-checked at commit time (``.claude/rules/discord-views.md``).
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable

import discord

from core.runtime import resources
from core.runtime.interaction_helpers import safe_defer
from core.runtime.permission_checks import member_has_perms_or_owner
from utils import role_packs
from views.base import BaseView
from views.roles._helpers import _COLOR_OPTIONS, _parse_color
from views.selectors import attach_multi_select

# Invoked after roles are created/reused, with the resulting role ids — lets the
# menu builder fold the new roles into its draft. ``None`` = create-only.
_RoleSpec = tuple[str, discord.Color, bool]
OnRolesReady = Callable[[discord.Interaction, "list[int]"], Awaitable[None]]


def _can_manage(interaction: discord.Interaction) -> bool:
    # Owner OR manage_roles (admins implicitly hold manage_roles). Q-0212.
    return member_has_perms_or_owner(interaction.user, manage_roles=True)


class _PackCategorySelect(discord.ui.Select):
    """Pick which role pack (category) to create roles from."""

    def __init__(self, flow: RolePackView) -> None:
        self._flow = flow
        super().__init__(
            placeholder="Pick a role pack…",
            row=0,
            options=[
                discord.SelectOption(
                    label=pack.label[:100],
                    value=pack.key,
                    description=(pack.description[:100] or None),
                )
                for pack in role_packs.packs()
            ],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await self._flow._on_pack(interaction, self.values[0])


class RolePackView(BaseView):
    """Pick a pack → select roles → review → create."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild: discord.Guild,
        *,
        on_created: OnRolesReady | None = None,
    ) -> None:
        super().__init__(author, timeout=180)
        self.guild = guild
        self.on_created = on_created
        self._pack: role_packs.RolePack | None = None
        self.remove_item(self.back_btn)
        self.add_item(_PackCategorySelect(self))

    @discord.ui.button(
        label="✏️ Custom (bulk)",
        style=discord.ButtonStyle.blurple,
        row=1,
    )
    async def custom_bulk_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        """Type several custom role names → optional colour → bulk-create them."""
        if not _can_manage(interaction):
            await interaction.response.send_message(
                "You need the **Manage Roles** permission to do that.",
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(_CustomBulkModal(self))

    async def _on_pack(self, interaction: discord.Interaction, key: str) -> None:
        pack = role_packs.get_pack(key)
        if pack is None:  # pragma: no cover - select can only emit known keys
            await safe_defer(interaction)
            return
        if self._pack is not None or self.is_finished():
            await safe_defer(interaction)
            return
        self._pack = pack
        self.clear_items()
        self.add_item(self.back_btn)
        options = [
            discord.SelectOption(
                label=role.name[:100],
                value=role.name,
                description=(role.description[:100] or None),
                emoji=role.emoji,
            )
            for role in pack.roles
        ]
        attach_multi_select(
            self,
            options,
            self._on_roles,
            placeholder=f"Roles to create from {pack.label}…"[:150],
            min_values=1,
            max_values=len(options),
            select_row=0,
        )
        await interaction.response.edit_message(
            content=(
                f"Pick roles from **{pack.label}** to review before creating "
                "(existing same-named roles are reused, not duplicated):"
            ),
            view=self,
        )

    @discord.ui.button(label="Back to packs", row=2)
    async def back_btn(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await _restart_packs(interaction, self, self)

    async def _on_roles(
        self,
        interaction: discord.Interaction,
        values: list[str],
    ) -> None:
        if self.is_finished() or self._pack is None or not values:
            await safe_defer(interaction)
            return
        self.stop()
        await interaction.response.edit_message(
            content=(
                f"**{self._pack.label}** · {', '.join(values)}\n"
                "Create missing roles and reuse any with matching names?"
            ),
            view=_PackReview(interaction.user, self, values),
        )


async def _restart_packs(
    interaction: discord.Interaction, current: BaseView, flow: RolePackView
) -> None:
    if current.is_finished():
        await safe_defer(interaction)
        return
    current.stop()
    await interaction.response.edit_message(
        content="Pick a category to review roles, or choose Custom (bulk).",
        embed=None,
        view=RolePackView(interaction.user, flow.guild, on_created=flow.on_created),
    )


class _PackReview(BaseView):
    def __init__(
        self,
        author: discord.Member | discord.User,
        flow: RolePackView,
        names: list[str],
        *,
        custom_specs: list[_RoleSpec] | None = None,
    ) -> None:
        super().__init__(author, timeout=180)
        self.custom_specs = custom_specs
        self.flow = flow
        self.names = names
        self.existing = self._matches()

    def _matches(self) -> dict[str, set[int]]:
        # Include every match so a new duplicate also invalidates the review.
        found: dict[str, set[int]] = {}
        for role in getattr(self.flow.guild, "roles", ()):
            if role.name in self.names:
                found.setdefault(role.name, set()).add(role.id)
        return found

    @discord.ui.button(label="Create or reuse", style=discord.ButtonStyle.green)
    async def confirm_btn(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        if self.is_finished():
            await safe_defer(interaction)
            return
        self.stop()
        if _can_manage(interaction) and self.existing != self._matches():
            await interaction.response.edit_message(
                content="The matching roles changed. Nothing created. Pick the pack again to review.",
                embed=None,
                view=RolePackView(
                    interaction.user, self.flow.guild, on_created=self.flow.on_created
                ),
            )
            return
        if self.custom_specs is not None:
            await _create_roles(
                interaction,
                self.flow,
                self.custom_specs,
                reason="Bulk role creation (custom)",
                review=self,
            )
            return
        await _commit_pack_roles(interaction, self.flow, self.names, review=self)

    @discord.ui.button(label="Back to packs")
    async def back_btn(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await _restart_packs(interaction, self, self.flow)


async def _commit_pack_roles(
    interaction: discord.Interaction,
    view: RolePackView,
    names: list[str],
    *,
    review: _PackReview | None = None,
) -> None:
    """Create/reuse one role per picked pack name; report + run the on_created hook."""
    pack = view._pack
    if pack is None or not names:
        await interaction.response.send_message(
            "Pick at least one role.",
            ephemeral=True,
        )
        return
    by_name = {role.name: role for role in pack.roles}
    specs: list[_RoleSpec] = []
    for name in names:
        spec = by_name.get(name)
        if spec is None:  # pragma: no cover - select only emits catalogue names
            continue
        try:
            color = _parse_color(spec.color)
        except (ValueError, OverflowError):  # pragma: no cover - constant data
            color = discord.Color.default()
        specs.append((spec.name, color, spec.hoist))
    await _create_roles(
        interaction, view, specs, reason="Bulk role creation (pack)", review=review
    )


# ---------------------------------------------------------------------------
# Custom bulk creation — type many names, optional preset colour
# ---------------------------------------------------------------------------


def _parse_role_names(raw: str, *, limit: int = 25) -> list[str]:
    """Split free-text into role names (one per line / comma-separated), deduped.

    Case-insensitive de-dup preserving first-seen order; names capped at 100
    chars (Discord's limit) and the batch capped at ``limit`` (extras dropped).
    """
    seen: set[str] = set()
    names: list[str] = []
    for part in re.split(r"[\n,]+", raw or ""):
        name = part.strip()[:100]
        if not name:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        names.append(name)
        if len(names) >= limit:
            break
    return names


class _CustomBulkModal(discord.ui.Modal, title="Bulk-create custom roles"):  # type: ignore[call-arg]
    """Collect several custom role names, then offer an optional preset colour."""

    names_in = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="Role names",
        style=discord.TextStyle.paragraph,
        placeholder="One per line, or comma-separated — e.g.\nArtist\nWriter, Gamer",
        max_length=2000,
    )

    def __init__(self, flow: RolePackView) -> None:
        super().__init__()
        self.flow = flow

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if self.flow.is_finished() or self.flow._pack is not None:
            await safe_defer(interaction)
            return
        if not _can_manage(interaction):
            await interaction.response.send_message(
                "You need **Manage Roles**. Nothing changed.", ephemeral=True
            )
            return
        names = _parse_role_names(self.names_in.value, limit=26)
        if len(names) > 25 or any(
            len(part.strip()) > 100 for part in re.split(r"[\n,]+", self.names_in.value)
        ):
            await interaction.response.send_message(
                "Use up to 25 different names, each at most 100 characters. Nothing changed.",
                ephemeral=True,
            )
            return
        if not names:
            await interaction.response.send_message(
                "❌ Enter at least one role name.",
                ephemeral=True,
            )
            return
        self.flow.stop()
        await interaction.response.edit_message(
            content=(
                f"**{len(names)}** custom role(s). Pick one colour for all, "
                "choose per-role colours or use no colour. Review before creating."
            ),
            embed=discord.Embed(description="\n".join(names)),
            view=_BulkColourView(self.flow, names),
        )


class _ColourPresetSelect(discord.ui.Select):
    """Single-pick preset colour applied to every custom role in the batch."""

    def __init__(self, view: _BulkColourView) -> None:
        self._view = view
        super().__init__(
            placeholder="Pick a colour for these roles (optional)…",
            row=0,
            max_values=1,
            options=[
                discord.SelectOption(label=label, value=hex_value)
                for label, hex_value in _COLOR_OPTIONS
            ],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        try:
            color = _parse_color(self.values[0])
        except (ValueError, OverflowError):  # pragma: no cover - constant data
            color = None
        await _review_custom_roles(interaction, self._view, color)


class _BulkColourView(BaseView):
    """Optional preset-colour picker for a batch of custom roles."""

    def __init__(self, flow: RolePackView, names: list[str]) -> None:
        super().__init__(flow._author, timeout=180)
        self.flow = flow
        self.names = names
        self.add_item(_ColourPresetSelect(self))

    @discord.ui.button(
        label="🎨 Per-role colours",
        style=discord.ButtonStyle.blurple,
        row=1,
    )
    async def per_role_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        """Walk each name with its own colour picker (the emote→role-walk method)."""
        if not _can_manage(interaction):
            await interaction.response.send_message(
                "You need the **Manage Roles** permission to do that.",
                ephemeral=True,
            )
            return
        if self.is_finished():
            await safe_defer(interaction)
            return
        self.stop()
        walker = _PerRoleColourView(self.flow, self.names)
        await interaction.response.edit_message(
            content=walker.prompt(), embed=None, view=walker
        )

    @discord.ui.button(label="Back to packs", row=1)
    async def back_btn(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await _restart_packs(interaction, self, self.flow)

    @discord.ui.button(
        label="No colour",
        style=discord.ButtonStyle.grey,
        row=1,
    )
    async def no_colour_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        await _review_custom_roles(interaction, self, None)


async def _review_custom_roles(
    interaction: discord.Interaction,
    view: _BulkColourView,
    color: discord.Color | None,
) -> None:
    """Review the typed custom names with one shared colour (or default)."""
    specs = [(name, color or discord.Color.default(), False) for name in view.names]
    await _review_colours(interaction, view, view.flow, specs)


async def _review_colours(
    interaction: discord.Interaction,
    current: BaseView,
    flow: RolePackView,
    specs: list[_RoleSpec],
) -> None:
    if current.is_finished():
        await safe_defer(interaction)
        return
    current.stop()
    if not _can_manage(interaction):
        await interaction.response.edit_message(
            content="You need **Manage Roles**. Nothing changed.", embed=None, view=None
        )
        return
    review = _PackReview(
        interaction.user, flow, [name for name, _, _ in specs], custom_specs=specs
    )
    palette = {value: label for label, value in _COLOR_OPTIONS}
    lines = []
    for name, colour, _ in specs:
        if len(review.existing.get(name, ())) > 1:
            lines.append(f"Skip · {name} · Several roles match")
        elif name in review.existing:
            lines.append(f"Reuse unchanged · {name}")
        else:
            label = palette.get(str(colour), "") if colour.value else "Default"
            code = f" {colour}" if colour.value else ""
            lines.append(f"Create · {name} · {label}{code}")
    await interaction.response.edit_message(
        content="Review the roles below. Existing roles keep their colours.",
        embed=discord.Embed(description="\n".join(lines)),
        view=review,
    )


# ---------------------------------------------------------------------------
# Per-role colour walk — one colour picker per name (the emote→role-walk method)
# ---------------------------------------------------------------------------


#: The colour walk's "No colour" option value (Discord rejects an empty value).
_NO_COLOUR = "__none__"


class _PerRoleColourSelect(discord.ui.Select):
    """One step of the walk: pick the current role's colour (or no colour)."""

    def __init__(self, walker: _PerRoleColourView) -> None:
        self._walker = walker
        super().__init__(
            placeholder=f"Colour for {walker.current_name}…"[:150],
            row=0,
            max_values=1,
            options=[
                # Never an empty value: Discord rejects it (HTTP 400).
                discord.SelectOption(label="⬜ No colour (default)", value=_NO_COLOUR),
                *(
                    discord.SelectOption(label=label, value=hex_value)
                    for label, hex_value in _COLOR_OPTIONS
                ),
            ],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if self not in self._walker.children:
            await safe_defer(interaction)
            return
        await self._walker._on_pick(interaction, self.values[0])


class _PerRoleColourView(BaseView):
    """Walk each custom name, picking its own colour — mirrors ``_BindEmotesView``.

    The reaction-role flow walks each emote with its own role picker; this walks
    each role name with its own colour picker, then reviews them together
    before creating roles through the shared :func:`_create_roles` seam.
    """

    def __init__(self, flow: RolePackView, names: list[str]) -> None:
        super().__init__(flow._author, timeout=300)
        self.flow = flow
        self.names = names
        self.index = 0
        self.specs: list[_RoleSpec] = []
        self._attach()

    @property
    def current_name(self) -> str:
        return self.names[self.index]

    def prompt(self) -> str:
        return (
            f"Pick a colour for **{self.current_name}** "
            f"({self.index + 1}/{len(self.names)}):"
        )

    def _attach(self) -> None:
        self.clear_items()
        self.add_item(_PerRoleColourSelect(self))
        if self.index:
            self.add_item(self.previous_btn)
        self.add_item(self.back_btn)

    @discord.ui.button(label="Previous colour", row=1)
    async def previous_btn(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        if self.is_finished() or not self.index:
            await safe_defer(interaction)
            return
        self.index -= 1
        self.specs.pop()
        self._attach()
        await interaction.response.edit_message(content=self.prompt(), view=self)

    @discord.ui.button(label="Back to packs", row=1)
    async def back_btn(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await _restart_packs(interaction, self, self.flow)

    async def _on_pick(self, interaction: discord.Interaction, hex_value: str) -> None:
        if self.is_finished() or self.index >= len(self.names):
            await safe_defer(interaction)
            return
        if not _can_manage(interaction):
            self.stop()
            await interaction.response.edit_message(
                content="You need **Manage Roles**. Nothing changed.",
                embed=None,
                view=None,
            )
            return
        color = discord.Color.default()
        if hex_value and hex_value != _NO_COLOUR:
            try:
                color = _parse_color(hex_value)
            except (ValueError, OverflowError):  # pragma: no cover - constant data
                color = discord.Color.default()
        self.specs.append((self.current_name, color, False))
        self.index += 1
        if self.index < len(self.names):
            self._attach()
            await interaction.response.edit_message(content=self.prompt(), view=self)
            return
        await _review_colours(interaction, self, self.flow, self.specs)


# ---------------------------------------------------------------------------
# Shared creator
# ---------------------------------------------------------------------------


async def _create_roles(
    interaction: discord.Interaction,
    flow: RolePackView,
    specs: list[_RoleSpec],
    *,
    reason: str,
    review: _PackReview | None = None,
) -> None:
    """Create/reuse each ``(name, colour, hoist)`` spec; report + run on_created.

    The shared tail of both bulk paths (pack picks + custom names): defer (several
    role creations are multiple API calls), create through the audited
    ``ensure_role`` seam, report created/reused/failed, then fold the new ids into
    the menu draft via the optional ``on_created`` hook.
    """
    from services import reaction_role_service

    if not _can_manage(interaction):
        if review:
            await interaction.response.edit_message(
                content="You need **Manage Roles**. Nothing changed.",
                embed=None,
                view=None,
            )
            return
        await interaction.response.send_message(
            "You need the **Manage Roles** permission to do that.",
            ephemeral=True,
        )
        return
    if not specs:
        await interaction.response.send_message(
            "Nothing to create.",
            ephemeral=True,
        )
        return
    if review:
        await interaction.response.edit_message(
            content="Creating roles…", embed=None, view=None
        )
    elif not await safe_defer(interaction, ephemeral=True, thinking=True):
        return

    created: list[str] = []
    reused: list[str] = []
    role_ids: list[int] = []
    notes: list[str] = []
    for name, color, hoist in specs:
        actor = (
            resources.resolve_member(flow.guild, interaction.user.id)
            if hasattr(flow.guild, "get_member")
            else interaction.user
        )
        if not member_has_perms_or_owner(actor, manage_roles=True):
            notes.append("Stopped because you no longer have Manage Roles.")
            role_ids.clear()  # do not advance the editor after revocation
            break
        # Discord callbacks and other staff may change the next role while
        # awaiting the previous creation. Never silently change reuse targets.
        if review and review.existing.get(name) != review._matches().get(name):
            notes.append(f"{name}: matching role changed. Review it again.")
            continue
        if review and len(review.existing.get(name, ())) > 1:
            notes.append(f"{name}: Several roles match. Choose a unique name.")
            continue
        role_id, was_created, note = await reaction_role_service.ensure_role(
            flow.guild,
            name=name,
            color=color,
            hoist=hoist,
            actor=interaction.user,
            reason=reason,
        )
        if role_id is None:
            notes.append(f"{name}: {note or 'could not be created'}")
            continue
        role_ids.append(role_id)
        (created if was_created else reused).append(name)
        if note:
            notes.append(f"{name}: {note}")

    parts: list[str] = []
    if created:
        parts.append(f"📦 Created {', '.join(created)}")
    if reused:
        parts.append(f"♻️ Reused existing {', '.join(reused)}")
    if notes:
        parts.append("\n".join(notes))
    receipt = "\n".join(parts) or "No roles were created."
    if review:
        if len(receipt) > 2000:
            await interaction.edit_original_response(
                content=f"Created {len(created)}, reused {len(reused)}.",
                embed=discord.Embed(description=receipt[:4096]),
                view=None,
            )
        else:
            await interaction.edit_original_response(content=receipt, view=None)
    else:
        await interaction.followup.send(receipt, ephemeral=True)
    if flow.on_created is not None and role_ids:
        await flow.on_created(interaction, role_ids)


__all__ = ["OnRolesReady", "RolePackView"]
