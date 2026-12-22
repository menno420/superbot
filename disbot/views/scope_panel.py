"""One panel for "what applies here, and why", at any level.

A setting can be decided for the server, then changed for a category, a channel
or one member. Every such setting has the same four questions: what applies now,
who decided it, what happens if I remove the exception, and how do I change it.
:class:`ScopePanel` answers them once; a feature only describes itself with a
:class:`ScopedSetting`.

What applies must come from the resolver the feature really runs on (see
``views/ai/policy/where.py``), never from a second set of rules here.

Saving re-reads first: permission may be gone, the channel may be deleted, or
someone else may have changed the setting while this panel was open. In that last
case nothing is overwritten and the panel shows what is set now.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from utils.ui_constants import INFO_COLOR
from views.base import HubView


class ScopeError(Exception):
    """The change cannot be made; the message is safe to show."""


@dataclass(frozen=True)
class Choice:
    """One value a person can pick, in their words."""

    value: str
    label: str
    detail: str = ""


@dataclass(frozen=True)
class InEffect:
    """What applies right now, as the feature itself resolves it."""

    value: str  # "Stays quiet"
    decided_by: str  # "this channel", "the server"
    levels: tuple[tuple[str, str | None], ...]  # broad to specific; None = not set
    own: object | None = None  # the stored exception; None = follows
    picked: str | None = None  # which Choice the exception is
    without: str = ""  # what would apply with the exception removed
    notes: tuple[str, ...] = ()


class ScopedSetting(ABC):
    """A setting that can differ for one place or one person."""

    title: str
    choices: tuple[Choice, ...]
    follow_label = "Use server default"
    audience = "This changes it for everyone here."

    @abstractmethod
    async def read(self, interaction: discord.Interaction) -> InEffect:
        """What applies now, from the resolver the feature runs on."""

    @abstractmethod
    async def write(self, interaction: discord.Interaction, own: object | None) -> None:
        """Store the exception, or remove it when ``own`` is ``None``."""

    def exception_for(self, value: str, own: object | None) -> object:
        """The exception to store when ``value`` is picked."""
        del own
        return value

    def check(self, interaction: discord.Interaction) -> None:  # noqa: B027
        """Raise :class:`ScopeError` when this person may not change it now."""

    def extras(self) -> list[discord.ui.Item]:
        """More controls for the same place, on row 2."""
        return []


def build_scope_embed(
    setting: ScopedSetting,
    state: InEffect,
    note: str = "",
) -> discord.Embed:
    """What applies, who decided it, and what removing the exception does."""
    lines = [f"Now: **{state.value}**", f"Decided by {state.decided_by}."]
    if state.own is not None and state.without:
        lines.append(f"Without this exception: **{state.without}**.")
    lines.extend(state.notes)
    embed = discord.Embed(
        title=setting.title,
        description=(f"{note}\n\n" if note else "") + "\n".join(lines),
        color=INFO_COLOR,
    )
    embed.set_footer(text=setting.audience)
    return embed


class _ChangeSelect(discord.ui.Select):  # type: ignore[type-arg]
    def __init__(self, setting: ScopedSetting, state: InEffect) -> None:
        super().__init__(
            placeholder="Change it here…",
            options=[
                discord.SelectOption(
                    label=choice.label,
                    value=choice.value,
                    description=choice.detail[:100] or None,
                    default=choice.value == state.picked,
                )
                for choice in setting.choices
            ],
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        panel: ScopePanel = self.view  # type: ignore[assignment]
        own = panel.setting.exception_for(self.values[0], panel.state.own)
        await panel.save(interaction, own)


class ScopePanel(HubView):
    """Change it, go back to the default, ask why, or undo."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        setting: ScopedSetting,
        state: InEffect,
    ) -> None:
        super().__init__(author)
        self.setting = setting
        self.state = state
        self._undo_to: tuple[object | None] | None = None
        self._own_items: list[discord.ui.Item] = []
        self._draw()

    def _draw(self) -> None:
        # Only this panel's own controls: a Back button added by whoever opened
        # it stays where it is.
        for item in self._own_items:
            self.remove_item(item)
        follow = discord.ui.Button(  # type: ignore[var-annotated]
            label=self.setting.follow_label,
            disabled=self.state.own is None,
            row=1,
        )
        follow.callback = self._follow  # type: ignore[method-assign]
        why = discord.ui.Button(label="Why?", emoji="❔", row=1)  # type: ignore[var-annotated]
        why.callback = self._why  # type: ignore[method-assign]
        items = [_ChangeSelect(self.setting, self.state), follow, why]
        if self._undo_to is not None:
            undo = discord.ui.Button(label="Undo", emoji="↩️", row=1)  # type: ignore[var-annotated]
            undo.callback = self._undo  # type: ignore[method-assign]
            items.append(undo)
        self._own_items = [*items, *self.setting.extras()]
        for item in self._own_items:
            self.add_item(item)

    async def save(self, interaction: discord.Interaction, own: object | None) -> None:
        """Store ``own`` if nothing changed since this panel was drawn."""
        if not await safe_defer(interaction):
            return
        try:
            self.setting.check(interaction)
            now = await self.setting.read(interaction)
            if now.own != self.state.own:
                self._undo_to = None
                note = (
                    "⚠️ This was changed while your panel was open, so nothing was "
                    "saved. Below is what is set now."
                )
            else:
                await self.setting.write(interaction, own)
                self._undo_to = (now.own,)
                now = await self.setting.read(interaction)
                note = "✅ Saved."
        except ScopeError as exc:
            await safe_followup(interaction, f"❌ {exc}", ephemeral=True)
            return
        self.state = now
        self._draw()
        await safe_edit(
            interaction,
            embed=build_scope_embed(self.setting, now, note),
            view=self,
        )

    async def _follow(self, interaction: discord.Interaction) -> None:
        await self.save(interaction, None)

    async def _undo(self, interaction: discord.Interaction) -> None:
        if self._undo_to is not None:
            await self.save(interaction, self._undo_to[0])

    async def _why(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        try:
            self.setting.check(interaction)
            state = await self.setting.read(interaction)
        except ScopeError as exc:
            await safe_followup(interaction, f"❌ {exc}", ephemeral=True)
            return
        embed = discord.Embed(
            title=f"Why “{state.value}”?",
            description="\n".join(
                f"{where}: {f'**{says}**' if says else 'nothing set'}"
                for where, says in state.levels
            )
            + f"\n\nThe lowest line that says something counts: {state.decided_by}.",
            color=INFO_COLOR,
        )
        await safe_followup(interaction, embed=embed, ephemeral=True)


async def open_scope(
    interaction: discord.Interaction,
    setting: ScopedSetting,
) -> tuple[discord.Embed, ScopePanel]:
    """The panel for ``setting``. Raises :class:`ScopeError` when not allowed."""
    setting.check(interaction)
    state = await setting.read(interaction)
    return (
        build_scope_embed(setting, state),
        ScopePanel(interaction.user, setting, state),
    )


__all__ = [
    "Choice",
    "InEffect",
    "ScopeError",
    "ScopePanel",
    "ScopedSetting",
    "build_scope_embed",
    "open_scope",
]
