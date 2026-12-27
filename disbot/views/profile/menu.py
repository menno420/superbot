"""Private, recoverable member navigation. Public Help never renders these choices."""

from __future__ import annotations

import discord

from core.runtime import usage
from core.runtime.interaction_helpers import safe_defer, safe_followup
from services import member_menu as menus
from services.governance_service import GovernanceContext
from services.help_projection import project_help
from views.base import BaseView
from views.navigation import help_nav_attachments


async def catalog(interaction: discord.Interaction) -> dict[str, str]:
    return menus.available(
        await project_help(GovernanceContext.from_interaction(interaction))
    )


async def home(interaction: discord.Interaction) -> None:
    from views.profile.home import show_home

    await show_home(interaction)


class PersonalPage(BaseView):
    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await super().interaction_check(interaction):
            return False
        if not interaction.message or not interaction.message.flags.ephemeral:
            await interaction.response.send_message(
                "Reopen /myprofile privately.", ephemeral=True
            )
            return False
        return True

    @discord.ui.button(label="My SuperBot", row=4)
    async def back_home(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await home(interaction)


class Picker(discord.ui.Select):
    def __init__(
        self, action: str, label: str, items: dict[str, str], row: int
    ) -> None:
        self.action = action
        super().__init__(
            placeholder=label,
            row=row,
            options=[
                discord.SelectOption(label=name[:100], value=key)
                for key, name in items.items()
            ],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        key = self.values[0]
        if self.action == "open":
            await launch(interaction, key)
            return
        await save(interaction, self.action, key)


async def launch(interaction: discord.Interaction, key: str) -> None:
    from cogs.help.route import HelpOpener, HelpRoute, open_route
    from cogs.help_cog import _attach_back_to_help_button

    if not await safe_defer(interaction):
        return
    projection = await project_help(GovernanceContext.from_interaction(interaction))
    if key not in menus.available(projection):
        await safe_followup(
            interaction,
            "No longer available here. Check this server or channel's rules.",
            ephemeral=True,
        )
        return
    kind, _, target = key.partition(":")
    if target == "games" and kind == "hub":
        await display(interaction, games=True)
        return
    route = HelpRoute(target, "hub" if kind == "hub" else "subsystem", target)
    embed, view = await open_route(
        route, HelpOpener.from_interaction(interaction), projection=projection
    )
    if view is None:
        await safe_followup(
            interaction,
            "This panel is temporarily unavailable. Try /help.",
            ephemeral=True,
        )
        return
    _attach_back_to_help_button(view)
    await interaction.edit_original_response(
        embed=embed, view=view, attachments=help_nav_attachments(view)
    )


class MenuPage(PersonalPage):
    def __init__(
        self,
        author: discord.Member | discord.User,
        names: dict[str, str],
        saved: menus.Choices,
        *,
        editing: bool = False,
        games: bool = False,
        page: int = 0,
    ) -> None:
        super().__init__(author)
        self.editing, self.games, self.page = editing, games, page
        pins = {k: names[k] for k in saved.pins if k in names}
        visible = {k: v for k, v in names.items() if k not in saved.hidden}
        if editing:
            self.title = "Customize · this server"
            self.text = "Hide removes a shortcut and its pin. Progress, participation and direct commands stay the same. Restore here anytime."
            self.customize.label = "Help layout"
            keys = list(names)[page * 25 : (page + 1) * 25]
            for row, (action, label, subset) in enumerate(
                (
                    ("pin", "Pin a favorite", [k for k in visible if k not in pins]),
                    ("unpin", "Unpin a favorite", list(pins)),
                    ("hide", "Hide from my menus", list(visible)),
                    ("restore", "Restore hidden items", list(saved.hidden)),
                )
            ):
                items = {k: names[k] for k in keys if k in subset}
                if items:
                    self.add_item(Picker(action, label, items, row))
            count = len(names)
        else:
            self.remove_item(self.reset)
            self.title = "My games" if games else "My menu"
            self.text = "Only for you here. Use Customize to hide or restore items. Find something searches all available features. Try a free round in Games or look for reminders in Utility."
            items = {
                k: v
                for k, v in visible.items()
                if k.startswith("game:" if games else "hub:")
            }
            count = len(items)
            if pins:
                self.add_item(Picker("open", "★ Favorites", pins, 0))
                self.text += "\n**Favorites** · " + " · ".join(pins.values())
            chunk = dict(list(items.items())[page * 25 : (page + 1) * 25])
            if chunk:
                self.add_item(
                    Picker(
                        "open", "Play a game" if games else "Open a category", chunk, 1
                    )
                )
                self.text += "\n\n" + " · ".join(chunk.values())
            else:
                self.text += "\nNo visible items here. Try Customize or All features."
            from views.finder import FindButton

            self.add_item(FindButton(custom_id="personal:find", row=3))
        if count <= 25:
            self.remove_item(self.next_page)
        self.pages = max(1, (count + 24) // 25)

    @discord.ui.button(label="Customize", row=4)
    async def customize(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        if not self.editing:
            await show_menu(interaction, editing=True)
            return

        from views.private_panel import private_response
        from views.settings.destinations import DestinationError, open_destination

        if not await safe_defer(interaction):
            return
        try:
            embed, view = await open_destination(interaction, "member:help.home_look")
        except DestinationError as exc:
            await safe_followup(interaction, str(exc), ephemeral=True)
            return
        await private_response(interaction, embed, view)

    @discord.ui.button(label="All features", row=4)
    async def all_features(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        from cogs.help_cog import resolve_help_panel_state

        if await safe_defer(interaction):
            embed, view = await resolve_help_panel_state(interaction)
            await interaction.edit_original_response(
                embed=embed, view=view, attachments=help_nav_attachments(view)
            )

    @discord.ui.button(label="Next page", row=4)
    async def next_page(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        if await safe_defer(interaction):
            await display(
                interaction,
                editing=self.editing,
                games=self.games,
                page=(self.page + 1) % self.pages,
            )

    @discord.ui.button(label="Reset pins & hidden", row=4)
    async def reset(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await interaction.response.edit_message(
            embed=discord.Embed(
                title="Clear favorites and restore hidden items?",
                description="Only in this server. Progress, layout, privacy and invitations stay as they are.",
            ),
            view=ConfirmReset(interaction.user),
            attachments=[],
        )


class ConfirmReset(PersonalPage):
    @discord.ui.button(label="Confirm reset")
    async def yes(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await save(interaction, "reset", "")

    @discord.ui.button(label="Cancel")
    async def no(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await show_menu(interaction, editing=True)


async def save(interaction: discord.Interaction, action: str, key: str) -> None:
    if not await safe_defer(interaction):
        return
    with usage.direct(interaction, "personal.save") as event:
        try:
            changed = await menus.change(
                interaction.user.id,
                interaction.guild_id or 0,
                action,
                key,
                await catalog(interaction),
            )
        except Exception:
            event.outcome = "error"
            await safe_followup(
                interaction,
                "Could not confirm the change. Check availability or the five-pin limit, then reopen /myprofile.",
                ephemeral=True,
            )
            return
        if changed:
            usage.committed(
                interaction.guild_id or 0, "personal.menu", receipt=interaction.id
            )
    await display(
        interaction,
        editing=True,
        note={
            "hide": "Hidden from private menus. Direct commands still work.",
            "restore": "Restored to your menus.",
            "pin": "Pinned to Favorites.",
            "unpin": "Removed from Favorites.",
            "reset": "All items restored and pins cleared.",
        }[action],
    )


async def display(
    interaction: discord.Interaction,
    *,
    editing: bool = False,
    games: bool = False,
    page: int = 0,
    note: str = "",
) -> None:
    try:
        saved = await menus.choices(interaction.user.id, interaction.guild_id or 0)
        view = MenuPage(
            interaction.user,
            await catalog(interaction),
            saved,
            editing=editing,
            games=games,
            page=page,
        )
    except Exception:
        await safe_followup(
            interaction,
            "Cannot load your menu right now. Try /myprofile again.",
            ephemeral=True,
        )
        return
    embed = discord.Embed(title=view.title, description=view.text)
    if note:
        embed.add_field(name="Updated", value=note, inline=False)
    await interaction.edit_original_response(embed=embed, view=view, attachments=[])


async def show_menu(interaction: discord.Interaction, *, editing: bool = False) -> None:
    if await safe_defer(interaction):
        await display(interaction, editing=editing)


def privacy_embed() -> discord.Embed:
    return discord.Embed(
        title="Privacy & Data · this server",
        description=(
            "**Public** · Your member card can show your name, join time, account year, title, level and rank. "
            "Hide on Leaderboard to omit your title, level and rank from public cards. "
            "Wallet lookups are private unless you allow others to check your total. Old posts, rankings and other game results may still show amounts.\n\n"
            "**Your choices** · Hiding a menu only changes shortcuts. Visibility controls who sees scores. "
            "Participation and subscriptions affect individual features. Changes are recorded for audit.\n\n"
            "**Records** · The bot keeps progress, transactions and settings by server. Leaving or opting out "
            "does not guarantee deletion. Ask server staff about access or removal. Moderation records and backups may remain.\n\n"
            "**External services** · AI answer levels are saved per server. Choose Auto to clear your level. AI requests may include recent messages. Keep private details out of chat. "
            "Manage your cross-server game key under BTD6 account."
        ),
    )


def account_embed() -> discord.Embed:
    return discord.Embed(
        title="Connected accounts · BTD6",
        description=(
            "An Open Access Key lets SuperBot request your game stats from Ninja Kiwi. "
            "In BTD6 open **Settings → Account → Open Data API** and generate a key.\n\n"
            "Enter it only in the private form. Choose **Remember my key** on the result to store it "
            "in the bot database for your Discord account across servers. Remembering another key replaces it. "
            "Disconnect removes the saved copy, not backups or the key at Ninja Kiwi.\n\n"
            "Shared it by mistake? Remove the post and replace the key in BTD6. "
            "Use BTD6 → My Stats to look up a saved account."
        ),
    )


class PrivacyPage(PersonalPage):
    @discord.ui.button(label="AI answer level", row=1)
    async def answer_level(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        from views.navigation import attach_back_button
        from views.profile.answer_level import AnswerLevel
        from views.scope_panel import open_scope

        if not await safe_defer(interaction):
            return

        async def back(
            it: discord.Interaction,
        ) -> tuple[discord.Embed, discord.ui.View]:
            return privacy_embed(), PrivacyPage(it.user)

        embed, panel = await open_scope(interaction, AnswerLevel())
        attach_back_button(
            panel,
            label="Privacy & Data",
            custom_id="profile:level_back",
            parent_builder=back,
        )
        await interaction.edit_original_response(
            embed=embed, view=panel, attachments=[]
        )

    @discord.ui.button(label="Leaderboard visibility")
    async def rankings(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await feature(interaction, "leaderboard")

    @discord.ui.button(label="Levels - alerts")
    async def levels(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await feature(interaction, "xp")

    @discord.ui.button(label="Wallet, challenges & layout", row=1)
    async def invites(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await feature(interaction, "help")


async def feature(interaction: discord.Interaction, name: str) -> None:
    from views.profile.editor import ProfileSubsystemEditorView

    if not await safe_defer(interaction):
        return
    view = await ProfileSubsystemEditorView.create(
        interaction.user, interaction.guild_id or 0, name
    )
    await interaction.edit_original_response(
        embed=await view.build_embed(), view=view, attachments=[]
    )


class Connections(PersonalPage):
    @discord.ui.button(label="Enter or replace privately")
    async def enter(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        from views.btd6.profile_view import PlayerKeyModal

        if "hub:btd6" not in await catalog(interaction):
            await interaction.response.send_message(
                "BTD6 is not available here. You can still disconnect.", ephemeral=True
            )
            return
        await interaction.response.send_modal(PlayerKeyModal())

    @discord.ui.button(label="Disconnect…")
    async def disconnect(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await interaction.response.edit_message(
            embed=discord.Embed(
                title="Forget your BTD6 key across all servers?",
                description="Removes the saved key from the bot. Your game account stays intact. Existing backups may retain older copies.",
            ),
            view=ConfirmDisconnect(interaction.user),
            attachments=[],
        )


class ConfirmDisconnect(PersonalPage):
    @discord.ui.button(label="Forget my key")
    async def forget(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        from views.btd6.profile_view import _forget

        if await safe_defer(interaction):
            if await _forget(interaction):
                await interaction.edit_original_response(
                    embed=discord.Embed(title="Disconnected"),
                    view=PersonalPage(interaction.user),
                    attachments=[],
                )
