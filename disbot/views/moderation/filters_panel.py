"""The automatic filters in Discord: which ones work where, and whose choice that is.

The same answer as the filters page of the control panel, from the same functions
(:mod:`services.message_filters`). Without a channel it is about the whole server;
with one, about that channel or category.
"""

from __future__ import annotations

from typing import Any

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit
from services import (
    automod_config,
    command_routing,
    filter_places,
    message_filters,
)
from services.change_words import setting_name
from services.message_filters import BY_KEY, FILTERS, Decision, Filter
from utils.ui_constants import MOD_COLOR
from views.base import HubView, interaction_is_admin
from views.settings.open_settings import OpenSettingsPageButton

_DOES = {
    "warn": "removes and warns",
    "remove": "only removes",
    "staff": "only tells staff",
}
_PLACES = [
    discord.ChannelType.text,
    discord.ChannelType.news,
    discord.ChannelType.forum,
    discord.ChannelType.voice,
    discord.ChannelType.stage_voice,
    discord.ChannelType.category,
]
_MAX_DIFFERENT = 12


def _dot(on: bool) -> str:
    return "🟢" if on else "⚫"


class FiltersPanel(HubView):
    """Look at the server or one place, pick a filter, and switch it there."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild: discord.Guild,
        state: dict[str, Any],
        policy: automod_config.AutomodPolicy,
    ) -> None:
        super().__init__(author)
        self.guild = guild
        self.state = state
        self.policy = policy
        self.place: Any = None
        self.picked: str | None = None
        self.note = ""
        self._drawn: list[discord.ui.Item[Any]] = []
        self._draw()

    @classmethod
    async def create(
        cls, author: discord.Member | discord.User, guild: discord.Guild
    ) -> FiltersPanel:
        return cls(
            author,
            guild,
            await message_filters.server_state(guild),
            await automod_config.load_policy(guild.id),
        )

    # ── what works here ─────────────────────────────────────────────────────

    def _filter(self, key: str) -> dict[str, Any]:
        return next(f for f in self.state["filters"] if f["key"] == key)

    @property
    def _is_category(self) -> bool:
        return isinstance(self.place, discord.CategoryChannel)

    def _decide(self, f: Filter) -> Decision:
        own = self._chosen(f)
        return (
            message_filters.follow(self._decide(BY_KEY[f.within]), own)
            if f.within
            else own
        )

    def _chosen(self, f: Filter) -> Decision:
        rules = {
            (c["scope"], int(c["id"])): {
                command_routing.FILTER_PREFIX + key: on
                for key, on in c["filters"].items()
            }
            for c in self.state["choices"]
        }
        channel_id, category_id = (
            (None, self.place.id)
            if self._is_category
            else command_routing.place_of(self.place)
        )
        return message_filters.decide(
            f.key,
            server_on=self._filter(f.key)["on"],
            rules=rules,
            channel_id=channel_id,
            category_id=category_id,
            skipped={int(i) for i in self.state["skipped"].get(f.feature, ())},
        )

    @property
    def values(self) -> filter_places.PlaceValues:
        """Every action and number that a place has of its own."""
        return {
            (c["scope"], int(c["id"])): c.get("values") or {}
            for c in self.state["choices"]
        }

    @property
    def own(self) -> dict[str, filter_places.Value]:
        """Those of the place that is open."""
        scope = "category" if self._is_category else "channel"
        return self.values.get((scope, self.place.id), {}) if self.place else {}

    def _in_place(self, name: str, server: Any) -> tuple[Any, bool]:
        """What *name* is in the open place, and whether that differs from the server."""
        channel_id, category_id = (
            (None, self.place.id)
            if self._is_category
            else command_routing.place_of(self.place)
        )
        found = filter_places.nearest(
            self.values, name, channel_id=channel_id, category_id=category_id
        )
        return (server, False) if found is None else (found[0], True)

    def _different_here(self, f: Filter) -> str:
        """The own action and numbers of *f* in the open place, in words."""
        said = []
        for name in f.place_settings:
            server = (
                self._filter(f.key)["action"]
                if name == f.action
                else getattr(self.policy, name)
            )
            value, differs = self._in_place(name, server)
            if differs:
                words = (
                    _DOES.get(str(value)) or f"{setting_name(f.feature, name)}: {value}"
                )
                said.append(words)
        return f" · {', '.join(said)}" if said else ""

    def _waits(self, f: Filter) -> bool:
        """Whether the main switch of the message filters keeps *f* from working."""
        return f.feature == "automod" and not self.state["main"]

    def _why(self, f: Filter, decision: Decision) -> str:
        # About the messages, not the filter: "On" was read as "links are allowed".
        word = "Filtered" if decision.on else "Allowed"
        if self._waits(f):
            return "Allowed, because message filters are off for the whole server"
        if decision.source == "server":
            return f"{word}, like the server"
        if decision.source == "skipped":
            return "Allowed: all message filters skip this channel"
        if decision.source == "within":
            return f"Allowed, because {BY_KEY[f.within].name.lower()} are allowed here"
        if decision.source == "category" and not self._is_category:
            return f"{word}, from its category"
        return f"{word}: chosen here"

    # ── showing ─────────────────────────────────────────────────────────────

    def build_embed(self) -> discord.Embed:
        embed = discord.Embed(color=MOD_COLOR)
        lines = [self.note, ""] if self.note else []
        if self.place is None:
            embed.title = "🛡️ Automatic filters: whole server"
            if not self.state["main"]:
                lines += [
                    "⚫ **Message filters are off.** None of the first six work, "
                    "in no channel. Switch them on below.",
                    "",
                ]
            for f in FILTERS:
                now = self._filter(f.key)
                on = now["on"] and not self._waits(f)
                if f.within:
                    on = on and self._filter(f.within)["on"]
                does = f" · {_DOES[now['action']]}" if on else ""
                if f.key == "words" and now["on"] and not self.state["words"]:
                    does = " · the list is still empty"
                lines.append(f"{_dot(on)} {f.emoji} **{f.name}**{does}")
                lines.append(f"-# {message_filters.about(f, self.policy)}")
            embed.add_field(
                name="Where it is different",
                value=self._different(),
                inline=False,
            )
            embed.add_field(
                name="Staff",
                value=(
                    "Left alone by every filter."
                    if self.state["skip_staff"]
                    else "Filtered like everybody else."
                ),
                inline=False,
            )
            embed.set_footer(text="Pick a channel to make an exception for it.")
        else:
            name = self.place.name
            kind = "" if self._is_category else "#"
            embed.title = f"🛡️ Automatic filters: {kind}{name}"[:256]
            for f in FILTERS:
                decision = self._decide(f)
                on = decision.on and not self._waits(f)
                lines.append(f"{_dot(on)} {f.emoji} **{f.name}**")
                here = self._different_here(f) if on else ""
                lines.append(f"-# {self._why(f, decision)}{here}")
            embed.set_footer(
                text=(
                    "Counts for its channels, unless one has its own choice."
                    if self._is_category
                    else "A thread follows its channel."
                )
            )
        embed.description = "\n".join(lines)
        return embed

    def _different(self) -> str:
        off: dict[int, list[str]] = {}
        on: dict[int, list[str]] = {}
        for choice in self.state["choices"]:
            for key, chosen in choice["filters"].items():
                (on if chosen else off).setdefault(int(choice["id"]), []).append(key)
        for feature, places in self.state["skipped"].items():
            for place in places:
                kept = {*off.get(int(place), ()), *on.get(int(place), ())}
                off.setdefault(int(place), []).extend(
                    f.key
                    for f in FILTERS
                    if f.feature == feature and not f.within and f.key not in kept
                )
        own_values = {
            int(c["id"]): [
                f.name
                for f in FILTERS
                if set(f.place_settings) & set(c.get("values") or {})
            ]
            for c in self.state["choices"]
        }
        lines = []
        for channel in self.guild.channels:
            parts = [
                f"{word}: {', '.join(f.name for f in FILTERS if f.key in found[channel.id])}"
                for word, found in (("allowed", off), ("filtered", on))
                if found.get(channel.id)
            ]
            if own_values.get(channel.id):
                parts.append(f"own rules: {', '.join(own_values[channel.id])}")
            if parts:
                name = (
                    f"📁 {channel.name}"
                    if isinstance(channel, discord.CategoryChannel)
                    else channel.mention
                )
                lines.append(f"{name} {' · '.join(parts)}")
        if len(lines) > _MAX_DIFFERENT:
            lines = [
                *lines[:_MAX_DIFFERENT],
                f"…and {len(lines) - _MAX_DIFFERENT} more",
            ]
        text = "\n".join(lines) or "Nowhere. Every channel follows the server."
        return text if len(text) <= 1024 else f"{text[:1000]}\n…"

    def _draw(self) -> None:
        # Only what is drawn here: Help puts its own way back on this panel.
        for item in self._drawn:
            self.remove_item(item)
        others = list(self.children)
        self.add_item(_PlaceSelect(self))
        self.add_item(_FilterSelect(self))
        f = BY_KEY.get(self.picked or "")
        own: bool | None = None
        works = False
        if f is not None:
            now = self._filter(f.key)
            if self.place is None:
                own = now["on"]
            else:
                decision = self._chosen(f)
                mine = "category" if self._is_category else "channel"
                if decision.source in (mine, "skipped"):
                    own = decision.on
                works = self._decide(f).on
        above = "category" if getattr(self.place, "category_id", None) else "server"
        yes, no = ("On", "Off") if self.place is None else ("Filter", "Allow")
        for value, label in ((True, yes), (False, no), (None, f"Same as {above}")):
            if value is None and self.place is None:
                continue
            chosen = f is not None and own is value
            style = discord.ButtonStyle.secondary
            if chosen:
                style = {
                    True: discord.ButtonStyle.success,
                    False: discord.ButtonStyle.danger,
                    None: discord.ButtonStyle.primary,
                }[value]
            name = label if f is None else f"{f.name}: {label.lower()}"
            self.add_item(_ChooseButton(name, value, style, off=f is None or chosen))
        if self.place is not None:
            if f is not None and works and f.place_settings:
                self.add_item(_ActionSelect(f, self.own.get(f.action), above=above))
                if len(f.place_settings) > 1:
                    self.add_item(_NumbersButton(f, "Numbers here"))
            self.add_item(_ServerButton())
        else:
            if f is not None and f.place_settings:
                self.add_item(_ActionSelect(f, self._filter(f.key)["action"]))
            if f is not None and not f.within:
                self.add_item(
                    _NumbersButton(f, "Numbers and text" if f.numbers else "The text")
                )
            self.add_item(_MainButton(self.state["main"]))
            self.add_item(_WordsButton())
            self.add_item(_StaffButton(self.state["skip_staff"] is True))
            more = OpenSettingsPageButton("automod", row=4)
            more.label, more.style = "⚙️ More settings", discord.ButtonStyle.secondary
            self.add_item(more)
        self._drawn = [item for item in self.children if item not in others]

    async def refresh(self, interaction: discord.Interaction) -> None:
        self.state = await message_filters.server_state(self.guild)
        self.policy = await automod_config.load_policy(self.guild.id)
        self._draw()
        await safe_edit(interaction, embed=self.build_embed(), view=self)

    # ── changing ────────────────────────────────────────────────────────────

    async def may_change(self, interaction: discord.Interaction) -> bool:
        if interaction_is_admin(interaction):
            return True
        await interaction.response.send_message(
            "Only server admins can change the filters.", ephemeral=True
        )
        return False

    async def set_server(
        self, interaction: discord.Interaction, feature: str, name: str, value: Any
    ) -> None:
        from services.settings_mutation import SettingsMutationPipeline, save_warning

        result = await SettingsMutationPipeline().set_value(
            self.guild, feature, name, value, interaction.user
        )
        self.note = save_warning(result) or "✅ Saved. It works right away."

    async def set_numbers(
        self, interaction: discord.Interaction, f: Filter, typed: dict[str, str]
    ) -> None:
        """Save the numbers of *f* that are different, and say which one can not be."""
        from services.settings_mutation import (
            SettingsCoercionError,
            SettingsValidationError,
        )

        if self.place is not None:
            values = {name: text.strip() or None for name, text in typed.items()}
            await self.set_here(interaction, values)
            return
        refused = []
        self.note = "Nothing changed."
        for name, text in typed.items():
            now = self._filter(f.key).get("text") if name == f.text else None
            if text.strip() == str(getattr(self.policy, name, now or "")):
                continue
            try:
                await self.set_server(interaction, f.feature, name, text.strip())
            except (SettingsCoercionError, SettingsValidationError):
                if name == f.text:
                    refused.append(
                        "⚠️ The text was not saved: it has at most "
                        f"{automod_config.MAX_TEXT_LENGTH} letters."
                    )
                    continue
                low, high = automod_config.LIMITS[name]
                refused.append(
                    f"⚠️ **{setting_name(f.feature, name)}** was not saved: "
                    f"it has to be a number from {low} to {high}."
                )
        if refused:
            self.note = "\n".join(refused)

    async def set_here(
        self, interaction: discord.Interaction, values: dict[str, Any]
    ) -> None:
        """Save an action or numbers for the open place; ``None`` is "same as above"."""
        if self.guild.get_channel(self.place.id) is None:
            self.place = None
            self.note = "That channel is no longer there."
            return
        try:
            await message_filters.set_values(
                self.guild,
                interaction.user,
                scope_type="category" if self._is_category else "channel",
                scope_id=self.place.id,
                values=values,
            )
        except filter_places.FilterValueError as wrong:
            self.note = f"⚠️ Not saved: {wrong.words}."
            return
        self.note = "✅ Saved. It works right away."

    async def choose(self, interaction: discord.Interaction, on: bool | None) -> None:
        f = BY_KEY[self.picked or ""]
        if self.place is None:
            await self.set_server(interaction, f.feature, f.setting, bool(on))
            return
        if self.guild.get_channel(self.place.id) is None:
            self.place = None
            self.note = "That channel is no longer there."
            return
        _, warning = await message_filters.choose(
            self.guild,
            interaction.user,
            scope_type="category" if self._is_category else "channel",
            scope_id=self.place.id,
            choices={f.key: on},
        )
        self.note = warning or "✅ Saved. It works right away."


class _PlaceSelect(discord.ui.ChannelSelect):  # type: ignore[type-arg]
    def __init__(self, panel: FiltersPanel) -> None:
        super().__init__(
            placeholder="Choose a channel or category…",
            channel_types=_PLACES,
            default_values=[panel.place] if panel.place is not None else [],
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        panel: FiltersPanel = self.view  # type: ignore[assignment]
        await safe_defer(interaction)
        panel.place = panel.guild.get_channel(self.values[0].id)
        panel.note = "" if panel.place else "I can't see that channel."
        await panel.refresh(interaction)


class _FilterSelect(discord.ui.Select):  # type: ignore[type-arg]
    def __init__(self, panel: FiltersPanel) -> None:
        super().__init__(
            placeholder="Choose a filter to change…",
            options=[
                discord.SelectOption(
                    label=f.name,
                    value=f.key,
                    emoji=f.emoji,
                    description=message_filters.about(f, panel.policy)[:100],
                    default=f.key == panel.picked,
                )
                for f in FILTERS
            ],
            row=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        panel: FiltersPanel = self.view  # type: ignore[assignment]
        await safe_defer(interaction)
        panel.picked, panel.note = self.values[0], ""
        await panel.refresh(interaction)


class _ChooseButton(discord.ui.Button):  # type: ignore[type-arg]
    def __init__(
        self, label: str, value: bool | None, style: discord.ButtonStyle, *, off: bool
    ) -> None:
        super().__init__(label=label, style=style, disabled=off, row=3)
        self.value = value

    async def callback(self, interaction: discord.Interaction) -> None:
        panel: FiltersPanel = self.view  # type: ignore[assignment]
        if not await panel.may_change(interaction):
            return
        await safe_defer(interaction)
        await panel.choose(interaction, self.value)
        await panel.refresh(interaction)


class _ActionSelect(discord.ui.Select):  # type: ignore[type-arg]
    """What a filter does with a message, for the server or, with *above*, one place."""

    SAME = "same"

    def __init__(self, f: Filter, now: Any, above: str = "") -> None:
        options = [
            discord.SelectOption(
                label=f"{f.name}: {does}"[:100], value=value, default=value == now
            )
            for value, does in _DOES.items()
        ]
        if above:
            label = f"{f.name}: does the same as the {above}"
            options.insert(
                0,
                discord.SelectOption(
                    label=label[:100], value=self.SAME, default=now is None
                ),
            )
        super().__init__(placeholder="What happens…", options=options, row=2)
        self.filter = f

    async def callback(self, interaction: discord.Interaction) -> None:
        panel: FiltersPanel = self.view  # type: ignore[assignment]
        if not await panel.may_change(interaction):
            return
        await safe_defer(interaction)
        value = self.values[0]
        if panel.place is not None:
            here = {self.filter.action: None if value == self.SAME else value}
            await panel.set_here(interaction, here)
        else:
            await panel.set_server(
                interaction, self.filter.feature, self.filter.action, value
            )
        await panel.refresh(interaction)


class _NumbersButton(discord.ui.Button):  # type: ignore[type-arg]
    def __init__(self, f: Filter, label: str) -> None:
        super().__init__(label=label, style=discord.ButtonStyle.secondary, row=3)
        self.filter = f

    async def callback(self, interaction: discord.Interaction) -> None:
        panel: FiltersPanel = self.view  # type: ignore[assignment]
        if await panel.may_change(interaction):
            await interaction.response.send_modal(_NumbersModal(panel, self.filter))


class _NumbersModal(discord.ui.Modal):
    def __init__(self, panel: FiltersPanel, f: Filter) -> None:
        super().__init__(title=f.name[:45])
        self.panel = panel
        self.filter = f
        self.boxes: dict[str, discord.ui.TextInput[Any]] = {}
        here = panel.place is not None
        numbers = [n for n in f.numbers if not here or n in f.place_settings]
        for name in numbers:
            low, high = automod_config.LIMITS[name]
            server = getattr(panel.policy, name)
            same = f"Empty is the same as above; the server has {server}"
            box: discord.ui.TextInput[Any] = discord.ui.TextInput(
                label=setting_name(f.feature, name)[:45],
                default=str(panel.own.get(name, "")) if here else str(server),
                placeholder=same if here else f"From {low} to {high}",
                required=not here,
                max_length=4,
            )
            self.boxes[name] = box
        if not here:
            now = panel._filter(f.key)
            words: discord.ui.TextInput[Any] = discord.ui.TextInput(
                label="What the member reads, after the name",
                default=now.get("text") or "",
                placeholder=str(now.get("our_text") or "")[:100],
                required=False,
                max_length=automod_config.MAX_TEXT_LENGTH,
                style=discord.TextStyle.paragraph,
            )
            self.boxes[f.text] = words
        for item in self.boxes.values():
            self.add_item(item)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        # The rights are asked again: they can be gone since the window opened.
        if not await self.panel.may_change(interaction):
            return
        await safe_defer(interaction)
        typed = {name: str(box.value) for name, box in self.boxes.items()}
        await self.panel.set_numbers(interaction, self.filter, typed)
        await self.panel.refresh(interaction)


class _StaffButton(discord.ui.Button):  # type: ignore[type-arg]
    def __init__(self, left_alone: bool) -> None:
        super().__init__(
            label="Filter staff too" if left_alone else "Leave staff alone",
            emoji="🛡️",
            style=discord.ButtonStyle.secondary,
            row=4,
        )
        self.left_alone = left_alone

    async def callback(self, interaction: discord.Interaction) -> None:
        panel: FiltersPanel = self.view  # type: ignore[assignment]
        if not await panel.may_change(interaction):
            return
        await safe_defer(interaction)
        await panel.set_server(
            interaction, "automod", "skip_staff", not self.left_alone
        )
        await panel.refresh(interaction)


class _ServerButton(discord.ui.Button):  # type: ignore[type-arg]
    def __init__(self) -> None:
        super().__init__(
            label="Whole server", emoji="🏠", style=discord.ButtonStyle.secondary, row=4
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        panel: FiltersPanel = self.view  # type: ignore[assignment]
        await safe_defer(interaction)
        panel.place, panel.note = None, ""
        await panel.refresh(interaction)


class _MainButton(discord.ui.Button):  # type: ignore[type-arg]
    def __init__(self, on: bool) -> None:
        super().__init__(
            label="Switch message filters off" if on else "Switch message filters on",
            style=(
                discord.ButtonStyle.secondary if on else discord.ButtonStyle.success
            ),
            row=4,
        )
        self.on = on

    async def callback(self, interaction: discord.Interaction) -> None:
        panel: FiltersPanel = self.view  # type: ignore[assignment]
        if not await panel.may_change(interaction):
            return
        await safe_defer(interaction)
        await panel.set_server(interaction, "automod", "enabled", not self.on)
        await panel.refresh(interaction)


class _WordsButton(discord.ui.Button):  # type: ignore[type-arg]
    def __init__(self) -> None:
        super().__init__(
            label="Blocked words",
            emoji="🚫",
            style=discord.ButtonStyle.secondary,
            row=4,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        from views.settings.domain_openers import open_prohibited_words

        panel: FiltersPanel = self.view  # type: ignore[assignment]
        if not await panel.may_change(interaction):
            return
        embed, view = await open_prohibited_words(interaction)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


__all__ = ["FiltersPanel"]
