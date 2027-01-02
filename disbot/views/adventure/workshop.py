"""Private, author-bound character creation from either Adventure launcher."""

from __future__ import annotations

import discord

from core.runtime.interaction_helpers import (
    is_private,
    safe_defer,
    safe_edit,
    safe_followup,
)
from services import command_routing
from services.adventure import workshop_ai
from services.adventure.bestiary import modifier
from services.adventure.concept import Concept
from services.adventure.heroes import HEROES, SKILLS
from services.adventure.places import place_id
from services.adventure.workshop import POWERS, Draft, RevisionNeededError, Workshop
from services.adventure_station import Roster, load_roster, save_roster
from views.adventure.render import ADVENTURE_COLOR
from views.base import BaseView

_POWER = {
    "phase": "Phase · no grip on the chain or valve. Telekinesis lets you lift the chain once.",
    "telekinesis": "Telekinesis · +2 on your first chain attempt, even if it fails.",
    "overload": "Overload · +2 on your first two rolls. Later rolls cost 3 HP.",
}
_REOPEN = "Reopen /adventure → My characters to resume."
_STALE = "That sheet changed. " + _REOPEN
_CONSENT = (
    "Discuss with AI and AI review send your draft, recent discussion and question for AI checks and generation. "
    "Each uses a server AI text attempt, even if refused. Leave out personal info."
)
_PRIVACY = "Saved privately on this server. Your party may see your hero and powers, never your draft or discussion."


def _parse(
    name: str, origin: str, stats: str, powers: str, hero: str
) -> tuple[Concept, tuple[str, ...]]:
    numbers = stats.replace(",", " ").split()
    if len(numbers) != len(SKILLS) or not all(
        n.isascii() and n.isdecimal() for n in numbers
    ):
        raise ValueError("Enter four whole numbers, for example 100 0 0 0.")
    requested = tuple(powers.lower().replace(",", " ").split())
    if not set(requested) <= set(POWERS) or len(requested) != len(set(requested)):
        raise ValueError(
            "Use phase, telekinesis or overload once each. Keep other powers in your story."
        )
    kind = hero.lower().strip()
    if kind not in HEROES:
        raise ValueError("Choose " + ", ".join(HEROES) + ".")
    return Concept(
        name.strip(),
        kind,
        origin.strip(),
        dict(zip(SKILLS, map(int, numbers), strict=True)),
    ), requested


async def _allowed(i: discord.Interaction) -> bool:
    return bool(
        i.guild_id
        and i.permissions.view_channel
        and not await command_routing.feature_refusal(
            "adventure", i.channel, i.user, everywhere=True
        )
    )


async def open_workshop(interaction: discord.Interaction) -> None:
    """Always create a private response, including from a public prefix menu."""
    guild = interaction.guild_id
    if (
        not guild
        or interaction.response.is_done()
        or not await safe_defer(interaction, ephemeral=True, thinking=True)
    ):
        return
    if not await _allowed(interaction):
        await interaction.edit_original_response(
            content="Adventure is unavailable here."
        )
        return
    try:
        roster = await load_roster(guild, interaction.user.id)
        view = Characters(interaction.user, guild, roster)
    except ValueError:
        await interaction.edit_original_response(
            content="Can't open your roster now. " + _REOPEN
        )
        return
    view.message = await interaction.edit_original_response(
        embed=view.embed(), view=view
    )


class Characters(BaseView):
    """Render a snapshot only. Every write starts from a fresh version check."""

    def __init__(
        self,
        user: discord.User | discord.Member,
        guild: int,
        roster: Roster,
        key: int = 0,
        page: int = 0,
        *,
        fresh_reply: bool = False,
    ):
        super().__init__(user, timeout=600)
        self.scope = (guild, user.id)
        self.version = roster.version
        self.key = key
        self.selected = roster.selected
        self.page = page
        # Only this submission passed the current channel's story checks.
        self.fresh_reply = fresh_reply
        self.busy = False
        drafts = roster.workshop.drafts(*self.scope)
        self.draft: Draft | None = drafts.get(key)
        self.confirmed = {
            k: b.revision
            for k in drafts
            if (b := roster.workshop.current(*self.scope, k))
        }
        if not self.draft:
            self.add_item(
                Control("Create character", "create", 0, discord.ButtonStyle.success)
            )
            if drafts:
                self.add_item(Picker(self, drafts))
                if page:
                    self.add_item(Control("Previous", "previous", 2))
                if len(drafts) > (page + 1) * 25:
                    self.add_item(Control("Next", "next", 2))
            return
        d = self.draft
        self.add_item(Control("Edit draft", "edit", 0))
        if self.fresh_reply and d.suggestion:
            self.add_item(Control("Edit AI suggestion", "suggestion", 0))
        self.add_item(Control("Discuss with AI", "interview", 1))
        self.add_item(Control("AI review", "review", 1))
        if d.reviewed:
            self.add_item(
                Control("Confirm & select", "confirm", 2, discord.ButtonStyle.success)
            )
        elif not d.powers and self.confirmed.get(key) != d.revision:
            self.add_item(
                Control("Review without AI", "basic", 2, discord.ButtonStyle.primary)
            )
        if key in self.confirmed and self.selected != key:
            self.add_item(
                Control(f"Select saved v{self.confirmed[key].number}", "select", 2)
            )
        self.add_item(Control("My characters", "home", 3))

    def embed(self) -> discord.Embed:
        em = discord.Embed(title="My characters", colour=ADVENTURE_COLOR)
        em.set_footer(text=_REOPEN)
        if self.selected in self.confirmed:
            rev = self.confirmed[self.selected]
            em.add_field(
                name="Selected for /adventure → Ticket Engine",
                value=f"{rev.concept.name} · v{rev.number}",
                inline=False,
            )
        if not self.draft:
            em.description = (
                "Invent a character for the **Ticket Engine**. Explain their world, powers and limits. "
                "Share 100 points across four skills. You can play without AI by leaving powers blank.\n\n"
                + _PRIVACY
            )
            return em
        d = self.draft
        c = d.revision.concept
        state = "Saved" if self.confirmed.get(self.key) == d.revision else "Draft"
        em.title = f"{state} v{d.revision.number} · {c.name}"
        em.description = c.reasoning
        stats = {k: v + d.extra.get(k, 0) for k, v in c.allocation.items()}
        em.add_field(
            name=f"{HEROES[c.hero].label} · {HEROES[c.hero].health} HP · d20 bonuses",
            value="\n".join(
                f"{SKILLS[k][1]} {v} (+{modifier(v)})" for k, v in stats.items()
            ),
            inline=False,
        )
        em.add_field(
            name="Ticket Engine rules"
            if state == "Saved" or d.reviewed
            else "Requested rules · review before play",
            value=("\n".join(_POWER[p] for p in d.powers) or "No special mechanics.")
            + "\nEverything else in your story is fiction only.",
            inline=False,
        )
        if self.fresh_reply and d.reply:
            em.add_field(
                name="AI · suggestions never change your draft",
                value=d.reply[:1024],
                inline=False,
            )
        if self.fresh_reply and d.reasons:
            em.add_field(
                name="Review notes", value="\n".join(d.reasons)[:1024], inline=False
            )
        if d.reply and not self.fresh_reply:
            em.add_field(
                name="Discussion saved",
                value="Ask a follow-up here. Earlier AI replies stay in their original panel.",
                inline=False,
            )
        if d.reviewed:
            em.add_field(
                name="Ready to confirm",
                value="Check the whole sheet. Edits require a new review.",
                inline=False,
            )
        em.add_field(name="Optional AI", value=_CONSENT, inline=False)
        return em

    def owns(self, i: discord.Interaction) -> bool:
        return (i.guild_id, i.user.id) == self.scope and is_private(i.message)

    async def run(
        self,
        i: discord.Interaction,
        op: str,
        *,
        key: int = 0,
        text: str = "",
        changes: tuple[Concept, tuple[str, ...]] | None = None,
    ) -> None:
        if not self.owns(i):
            await safe_followup(i, "Open your own private roster.", ephemeral=True)
            return
        if self.busy:
            await safe_followup(
                i,
                "Still waiting. Reopen My characters to edit in the meantime.",
                ephemeral=True,
            )
            return
        self.busy = True
        try:
            if not await safe_defer(i):
                return
            if not await _allowed(i):
                await safe_followup(i, "Adventure is unavailable here.", ephemeral=True)
                return
            roster = await load_roster(*self.scope)
            if roster.version != self.version and op != "home":
                raise ValueError(_STALE)
            ws = roster.workshop
            if (
                self.key
                and op != "home"
                and ws.drafts(*self.scope).get(self.key) != self.draft
            ):
                raise ValueError(_STALE)
            page = self.page

            if op in ("home", "next", "previous", "open"):
                page += {"next": 1, "previous": -1, "home": -page}.get(op, 0)
            else:
                key = self.key
                seen = self.draft.revision.number if self.draft else 0
                if changes:
                    concept, powers = changes
                    key = key or max(ws.drafts(*self.scope), default=0) + 1
                    ws.edit(
                        *self.scope,
                        key,
                        concept,
                        seen=seen,
                        powers=powers,
                        extra=self.draft.extra if self.draft else None,
                    )
                elif op == "basic":
                    ws.review_basic(*self.scope, key, seen=seen)
                elif op == "confirm":
                    ws.confirm(*self.scope, key, seen=seen)
                    roster.selected = key
                elif op == "select" and key in self.confirmed:
                    roster.selected = key
                elif op in ("interview", "review"):
                    await self.ask(i, ws, op, text)
                else:
                    raise ValueError(_STALE)
                await save_roster(roster)
            view = Characters(
                i.user,
                self.scope[0],
                roster,
                key,
                page,
                fresh_reply=op in ("interview", "review"),
            )
            await safe_edit(i, embed=view.embed(), view=view, replace_panel=True)
        except AIUnavailableError as exc:
            await safe_followup(
                i,
                f"{exc} Retry later, or remove requested powers and review without AI.",
                ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except (ValueError, PermissionError) as exc:
            message = (
                "Your roster is full. Select an existing saved character to play."
                if str(exc) == "This private roster is full."
                else _STALE
            )
            await safe_followup(i, message, ephemeral=True)
        finally:
            self.busy = False

    async def ask(
        self, i: discord.Interaction, ws: Workshop, op: str, text: str
    ) -> None:
        async def consent() -> bool:
            return (
                self.owns(i)
                and await _allowed(i)
                and (await load_roster(*self.scope)).version == self.version
            )

        channel_id = place_id(i.channel)
        if not channel_id:
            raise ValueError(_STALE)
        request = ws.request(
            *self.scope,
            self.key,
            op,
            text or "Review my whole character, including powers and limits.",
        )
        reply = await workshop_ai.suggest(
            request,
            guild_id=self.scope[0],
            player_id=self.scope[1],
            channel_id=channel_id,
            permitted_and_consented=consent,
        )
        if reply["status"] in ("unsupported", "unavailable"):
            raise AIUnavailableError(
                discord.utils.escape_markdown(reply.get("message") or "AI unavailable.")
            )
        if op == "interview":
            ws.interview(*self.scope, self.key, request, reply)
        else:
            try:
                ws.review(*self.scope, self.key, request, reply)
            except RevisionNeededError:
                pass  # The reply is valid. Save its reasoning so the player can respond.


class AIUnavailableError(ValueError):
    """No proposal was approved for this request."""


class Picker(discord.ui.Select):
    def __init__(self, panel: Characters, drafts: dict[int, Draft]):
        start = panel.page * 25
        options = []
        for key, d in list(drafts.items())[start : start + 25]:
            status = "Saved" if panel.confirmed.get(key) == d.revision else "Draft"
            options.append(
                discord.SelectOption(
                    label=f"{key} · {d.revision.concept.name}",
                    value=str(key),
                    description=f"{status} v{d.revision.number}",
                )
            )
        super().__init__(placeholder="Choose a character", options=options, row=1)
        self.panel = panel

    async def callback(self, i: discord.Interaction) -> None:
        await self.panel.run(i, "open", key=int(self.values[0]))


class Control(discord.ui.Button):
    def __init__(
        self,
        label: str,
        op: str,
        row: int,
        style: discord.ButtonStyle = discord.ButtonStyle.secondary,
    ):
        super().__init__(label=label, row=row, style=style)
        self.op = op

    async def callback(self, i: discord.Interaction) -> None:
        panel = self.view
        if not isinstance(panel, Characters) or not panel.owns(i):
            await safe_followup(i, "Open your own private roster.", ephemeral=True)
            return
        if self.op in ("create", "edit", "suggestion"):
            await i.response.send_modal(Edit(panel, self.op == "suggestion"))
        elif self.op == "interview":
            await i.response.send_modal(Discussion(panel))
        else:
            await panel.run(i, self.op)


class Discussion(discord.ui.Modal, title="Discuss with AI"):
    def __init__(self, panel: Characters):
        super().__init__(timeout=600)
        self.panel = panel
        self.question: discord.ui.TextInput = discord.ui.TextInput(
            label="Question or rebuttal to send with draft",
            style=discord.TextStyle.paragraph,
            max_length=1200,
        )
        self.add_item(self.question)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not self.question.value.strip():
            await safe_followup(
                interaction, "Write a question or explanation first.", ephemeral=True
            )
            return
        await self.panel.run(interaction, "interview", text=self.question.value)


class Edit(discord.ui.Modal):
    def __init__(self, panel: Characters, suggestion: bool = False):
        super().__init__(
            title="Edit AI suggestion" if suggestion else "Your private character",
            timeout=600,
        )
        self.panel = panel
        draft = panel.draft
        c = (
            (draft.suggestion if suggestion else draft.revision.concept)
            if draft
            else None
        )
        self.inputs: list[discord.ui.TextInput] = [
            discord.ui.TextInput(
                label="Name", max_length=60, default=c.name if c else None
            ),
            discord.ui.TextInput(
                label="Origin, laws, powers and limits",
                style=discord.TextStyle.paragraph,
                max_length=1200,
                default=c.reasoning if c else None,
            ),
            discord.ui.TextInput(
                label="100 points · Might Agility Wits Heart",
                max_length=30,
                default=" ".join(str(c.allocation[k]) for k in SKILLS)
                if c
                else "25 25 25 25",
            ),
            discord.ui.TextInput(
                label="Rules · phase, telekinesis, overload",
                required=False,
                default=" ".join(draft.powers) if draft else None,
                max_length=70,
            ),
            discord.ui.TextInput(
                label="Hero · warrior, scout, mage, healer, wanderer",
                default=c.hero if c else "wanderer",
                max_length=20,
            ),
        ]
        for item in self.inputs:
            self.add_item(item)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not self.panel.owns(interaction):
            await safe_followup(
                interaction, "Open your own private roster.", ephemeral=True
            )
            return
        try:
            changes = _parse(*(box.value for box in self.inputs))
        except ValueError as exc:
            retry = Retry(
                interaction.user, self.panel, [box.value for box in self.inputs]
            )
            await safe_followup(interaction, str(exc), ephemeral=True, view=retry)
            return
        await self.panel.run(interaction, "edit", changes=changes)


class Retry(BaseView):
    """Keep the unsaved story private while the player fixes an invalid field."""

    def __init__(
        self, user: discord.Member | discord.User, panel: Characters, values: list[str]
    ):
        super().__init__(user, timeout=300)
        self.panel = panel
        self.values = values

    @discord.ui.button(label="Correct my entries", style=discord.ButtonStyle.primary)
    async def correct(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if not self.panel.owns(interaction):
            await safe_followup(
                interaction, "Open your own private roster.", ephemeral=True
            )
            return
        form = Edit(self.panel)
        for box, value in zip(form.inputs, self.values, strict=True):
            box.default = value
        await interaction.response.send_modal(form)
