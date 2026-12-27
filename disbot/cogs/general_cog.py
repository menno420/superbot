from __future__ import annotations

import json
import logging
import os
import random

import discord
from discord import app_commands
from discord.ext import commands

from core.runtime.interaction_helpers import safe_defer, safe_followup
from services import command_reach
from services.quiz import topics
from services.quiz_service import QuizError
from utils import dice
from utils.ui_constants import GENERAL_COLOR, SUCCESS_COLOR
from views.base import BaseView, send_panel
from views.hub_children import HubChildButton
from views.quiz.trivia import Running, Trivia

logger = logging.getLogger("bot")

_CONTENT_PATH = os.path.join(
    os.path.dirname(__file__),
    "..",
    "data",
    "json",
    "general_content.json",
)

EIGHTBALL = [
    "Yes!",
    "No.",
    "Maybe.",
    "Ask again later.",
    "It is certain.",
    "Definitely not.",
    "Signs point to yes.",
    "Don't count on it.",
]

GREETINGS = ["Hello!", "Hi there!", "Greetings!", "Hey!", "What's up?"]

MOTIVATIONS = [
    "Believe in yourself and all that you are!",
    "Every expert was once a beginner. Keep going.",
    "You are capable of amazing things.",
    "Small steps every day lead to big results.",
    "Difficult roads often lead to beautiful destinations.",
]


def _load_content() -> dict:
    try:
        with open(_CONTENT_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        logger.error("Failed to load general_content.json: %s", exc)
        return {}


def _overview_embed() -> discord.Embed:
    """What the Fun menu offers."""
    return discord.Embed(
        title="🎲 Fun",
        description=(
            "**💡 Fact** — random interesting fact\n"
            "**😄 Joke** — random joke\n"
            "**💬 Quote** — famous quote\n"
            "**🧠 Trivia** — a question for the whole channel\n"
            "**💪 Motivate** — motivational message\n"
            "**🎱 8-Ball** — yes/no question modal\n"
            "**👋 Greet** — random greeting\n"
            "**🎲 Roll** — one die; `!roll d20`, `!pick`, `!flip` and `!teams` "
            "do more\n"
            "**🍃 420** — a little relaxed wisdom"
        ),
        color=GENERAL_COLOR,
    )


class General(commands.Cog):
    def __init__(self, bot) -> None:
        self.bot = bot
        content = _load_content()
        self._facts: list[str] = content.get("facts", [])
        self._jokes: list[str] = content.get("jokes", [])
        self._quotes: list[str] = content.get("quotes", [])
        self.open_trivia: Running = {}

    @commands.cooldown(rate=3, per=10, type=commands.BucketType.user)
    @commands.command(
        name="generalmenu",
        aliases=["gmenu"],
        help="Open the interactive General panel.",
    )
    async def general_menu(self, ctx: commands.Context) -> None:
        """Entry-point command for the General subsystem panel.

        The subsystem_registry's entry_points list must contain at least one
        actually-registered command — this command is that anchor (the help
        menu uses it to map "general" → this cog).
        """
        view = _GeneralPanelView(ctx.author, self)
        await send_panel(ctx, embed=_overview_embed(), view=view)

    async def build_help_menu_view(
        self,
        interaction: discord.Interaction,
    ) -> tuple[discord.Embed, discord.ui.View]:
        """Help-menu direct-navigation hook.

        Called from the Help navigation (the Utility hub panel) when the
        user opens "General".  Returns the same (embed, view) pair that
        !generalmenu would produce, so the help message can be replaced in
        place with the General panel — no secondary navigation step required.
        Governance has already been resolved at the help layer.
        """
        view = _GeneralPanelView(interaction.user, self)  # type: ignore[arg-type]
        return _overview_embed(), view

    @commands.command(name="fact", help="Sends a random interesting fact.")
    async def fact(self, ctx):
        if not self._facts:
            await ctx.send("No facts available.")
            return
        embed = discord.Embed(
            title="💡 Random Fact",
            description=random.choice(self._facts),
            color=GENERAL_COLOR,
        )
        await ctx.send(embed=embed)

    @commands.command(name="joke", help="Sends a random joke.")
    async def joke(self, ctx):
        if not self._jokes:
            await ctx.send("No jokes available.")
            return
        embed = discord.Embed(
            title="😄 Random Joke",
            description=random.choice(self._jokes),
            color=GENERAL_COLOR,
        )
        await ctx.send(embed=embed)

    @commands.command(name="quote", help="Sends a random famous quote.")
    async def quote(self, ctx):
        if not self._quotes:
            await ctx.send("No quotes available.")
            return
        embed = discord.Embed(
            title="💬 Quote",
            description=random.choice(self._quotes),
            color=GENERAL_COLOR,
        )
        await ctx.send(embed=embed)

    @commands.guild_only()
    @commands.command(
        name="trivia",
        help="Asks everybody in the channel a question.",
    )
    async def trivia(self, ctx: commands.Context, *, topic: str = "") -> None:
        key = topics.find(topic) if topic.strip() else topics.MIXED
        if key is None:
            await ctx.send(
                "I have no questions about that. Try `!trivia`, or a topic like "
                "`!trivia norse`.",
            )
            return
        try:
            await Trivia(
                self.open_trivia,
                ctx.channel,
                ctx.guild,
                ctx.author,
                key,
            ).post()
        except QuizError as exc:
            await ctx.send(f"❌ {exc}")

    @commands.command(name="motivate", help="Sends a motivational message.")
    async def motivate(self, ctx):
        embed = discord.Embed(
            title="💪 Motivation",
            description=random.choice(MOTIVATIONS),
            color=SUCCESS_COLOR,
        )
        await ctx.send(embed=embed)

    @commands.command(
        name="eightball",
        aliases=["8ball"],
        help="Ask the Magic 8-Ball a yes/no question.",
    )
    async def eightball(self, ctx, *, question: str):
        embed = discord.Embed(title="🎱 Magic 8-Ball", color=GENERAL_COLOR)
        embed.add_field(name="Question", value=question, inline=False)
        embed.add_field(name="Answer", value=random.choice(EIGHTBALL), inline=False)
        await ctx.send(embed=embed)

    # Chance: everything random here comes from utils.dice.

    async def _show_chance(self, ctx: commands.Context, make) -> None:
        try:
            # Some servers delete commands, so the answer says who asked.
            text = f"-# {ctx.author.mention}\n{make()}"
        except dice.DiceError as exc:
            text = f"❌ {exc}"
        # Fifty long names in many teams don't fit in one message.
        pages = commands.Paginator(prefix="", suffix="")
        for line in text.split("\n"):
            for start in range(0, len(line), 1900):
                pages.add_line(line[start : start + 1900])
        for page in pages.pages:
            await ctx.send(
                page.strip(),
                allowed_mentions=discord.AllowedMentions.none(),
            )

    @commands.command(name="roll", aliases=["dice"])
    async def roll(self, ctx: commands.Context, *, what: str = "") -> None:
        """Roll dice: d20, 2d6+3, 10-20 or d20 best."""
        await self._show_chance(ctx, lambda: dice.roll(dice.parse(what)).line)

    @app_commands.command(name="roll", description="Roll dice, fairly.")
    @app_commands.describe(what="Like d20, 2d6+3, 10-20 or d20 best")
    async def roll_slash(
        self,
        interaction: discord.Interaction,
        what: str = "",
    ) -> None:
        try:
            line = dice.roll(dice.parse(what)).line
        except dice.DiceError as exc:
            await interaction.response.send_message(f"❌ {exc}", ephemeral=True)
            return
        await interaction.response.send_message(
            line, ephemeral=command_reach.answers_privately(interaction)
        )

    @commands.command(name="flip", aliases=["coinflip"])
    async def flip(self, ctx: commands.Context) -> None:
        """Flip a coin."""
        await self._show_chance(ctx, lambda: dice.flip()[1])

    @commands.command(name="pick", aliases=["choose"])
    async def pick(self, ctx: commands.Context, *, options: str = "") -> None:
        """Pick one of the things you name."""
        await self._show_chance(
            ctx,
            lambda: dice.pick(dice.split_options(options))[1],
        )

    @commands.command(name="teams")
    async def teams(
        self,
        ctx: commands.Context,
        count: int | None = None,
        *,
        names: str = "",
    ) -> None:
        """Divide names into random teams."""
        await self._show_chance(
            ctx,
            lambda: dice.teams(
                dice.split_options(names),
                2 if count is None else count,
            )[1],
        )

    @commands.command(name="greet", help="Greets you with a random greeting.")
    async def greet(self, ctx):
        embed = discord.Embed(
            title="👋 Greeting",
            description=f"{random.choice(GREETINGS)} {ctx.author.mention}",
            color=GENERAL_COLOR,
        )
        await ctx.send(embed=embed)


# ---------------------------------------------------------------------------
# General Panel View
# ---------------------------------------------------------------------------


class _EightBallModal(discord.ui.Modal, title="🎱 Magic 8-Ball"):  # type: ignore[call-arg]
    question = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="Ask a yes/no question",
        placeholder="Will I win the lottery?",
        max_length=200,
        required=True,
    )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        embed = discord.Embed(title="🎱 Magic 8-Ball", color=GENERAL_COLOR)
        embed.add_field(name="Question", value=str(self.question), inline=False)
        embed.add_field(name="Answer", value=random.choice(EIGHTBALL), inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=False)


class _GeneralPanelView(BaseView):
    """Interactive panel for the General subsystem.

    Mirrors the pattern of _UtilityPanelView in utility_cog.py: each button
    edits the same message in place with a result embed.  Public=True so the
    panel can be shared in a channel context.
    """

    SUBSYSTEM = "general"

    def __init__(self, author: discord.Member | discord.User, cog: General):
        super().__init__(author, public=True, timeout=300)
        self._cog = cog
        self.add_item(
            HubChildButton(
                hub_key="general",
                subsystem="four_twenty",
                label="🍃 420",
                style=discord.ButtonStyle.green,
                row=2,
            ),
        )

    def _build_overview(self) -> discord.Embed:
        return _overview_embed()

    def _random_or_empty(self, pool: list[str], label: str) -> str:
        return random.choice(pool) if pool else f"No {label} available."

    @discord.ui.button(label="💡 Fact", style=discord.ButtonStyle.blurple, row=0)
    async def fact_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        embed = discord.Embed(
            title="💡 Random Fact",
            description=self._random_or_empty(self._cog._facts, "facts"),
            color=GENERAL_COLOR,
        )
        embed.set_footer(text="Click ↩ Overview to return.")
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="😄 Joke", style=discord.ButtonStyle.blurple, row=0)
    async def joke_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        embed = discord.Embed(
            title="😄 Random Joke",
            description=self._random_or_empty(self._cog._jokes, "jokes"),
            color=GENERAL_COLOR,
        )
        embed.set_footer(text="Click ↩ Overview to return.")
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="💬 Quote", style=discord.ButtonStyle.blurple, row=0)
    async def quote_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        embed = discord.Embed(
            title="💬 Quote",
            description=self._random_or_empty(self._cog._quotes, "quotes"),
            color=GENERAL_COLOR,
        )
        embed.set_footer(text="Click ↩ Overview to return.")
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="🧠 Trivia", style=discord.ButtonStyle.grey, row=1)
    async def trivia_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        guild, channel = interaction.guild, interaction.channel
        if not await safe_defer(interaction):
            return
        if guild is None or channel is None:
            await safe_followup(
                interaction, "Trivia works in a server.", ephemeral=True
            )
            return
        try:
            await Trivia(
                self._cog.open_trivia,
                channel,  # type: ignore[arg-type]
                guild,
                interaction.user,
                topics.MIXED,
            ).post()
        except QuizError as exc:
            await safe_followup(interaction, f"❌ {exc}", ephemeral=True)

    @discord.ui.button(label="💪 Motivate", style=discord.ButtonStyle.grey, row=1)
    async def motivate_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        embed = discord.Embed(
            title="💪 Motivation",
            description=random.choice(MOTIVATIONS),
            color=SUCCESS_COLOR,
        )
        embed.set_footer(text="Click ↩ Overview to return.")
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="🎱 8-Ball", style=discord.ButtonStyle.grey, row=1)
    async def eightball_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        await interaction.response.send_modal(_EightBallModal())

    @discord.ui.button(label="👋 Greet", style=discord.ButtonStyle.green, row=2)
    async def greet_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        embed = discord.Embed(
            title="👋 Greeting",
            description=f"{random.choice(GREETINGS)} {interaction.user.mention}",
            color=GENERAL_COLOR,
        )
        embed.set_footer(text="Click ↩ Overview to return.")
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="🎲 Roll", style=discord.ButtonStyle.green, row=2)
    async def roll_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        embed = discord.Embed(
            title="🎲 Dice",
            description=dice.roll(dice.Dice()).line,
            color=GENERAL_COLOR,
        )
        embed.set_footer(text="Click ↩ Overview to return.")
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="↩ Overview", style=discord.ButtonStyle.secondary, row=2)
    async def overview_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        await interaction.response.edit_message(embed=self._build_overview(), view=self)


async def setup(bot):
    await bot.add_cog(General(bot))
