"""How a quiz looks: the embeds and the answer buttons. No state, no I/O."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime

import discord

from services.quiz.match import Match, Mode, Player, RoundResult, Standing
from services.quiz.names import LANGUAGES, translate
from services.quiz.questions import DIFFICULTIES, RoundQuestion
from services.quiz.topics import label

QUIZ_EMOJI = "🧠"
QUIZ_COLOR = discord.Color.from_rgb(88, 101, 242)
RIGHT_COLOR = discord.Color.green()
WRONG_COLOR = discord.Color.red()
DONE_COLOR = discord.Color.gold()

NO_PINGS = discord.AllowedMentions.none()
_MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}
_SHOWN_PLAYERS = 15
_SHOWN_MISTAKES = 5

AnswerHandler = Callable[[discord.Interaction, int, int], Awaitable[None]]
NamesHandler = Callable[[discord.Interaction, str], Awaitable[None]]


def relative(when: datetime) -> str:
    return f"<t:{int(when.timestamp())}:R>"


def plural(count: int, one: str, many: str) -> str:
    return f"{count:,} {one if count == 1 else many}"


def mode_text(mode: Mode, length: int) -> str:
    """The mode, with the number of questions where that is a choice."""
    return f"{mode.emoji} {mode.label}" + (
        f" · {length} questions" if mode.uses_length else ""
    )


def percent(correct: int, asked: int) -> int:
    return round(100 * correct / asked) if asked else 0


class AnswerButton(discord.ui.Button):
    """One option. It knows its round, so a late press is recognised."""

    def __init__(
        self,
        text: str,
        option: int,
        round_number: int,
        handler: AnswerHandler,
    ) -> None:
        super().__init__(
            label=text,
            style=discord.ButtonStyle.primary,
            row=option // 2,
        )
        self.option = option
        self.round_number = round_number
        self.handler = handler

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.handler(interaction, self.round_number, self.option)


class NamesButton(discord.ui.Button):
    """Shows the names of a question in another language."""

    def __init__(
        self,
        language: str,
        handler: NamesHandler,
        *,
        row: int,
        shown: bool = False,
    ) -> None:
        super().__init__(
            label="Original names" if shown else f"{LANGUAGES[language]} names",
            emoji="🔤",
            style=discord.ButtonStyle.secondary,
            row=row,
        )
        self.language = language
        self.handler = handler

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.handler(interaction, self.language)


def reveal_buttons(
    question: RoundQuestion,
    chosen: int | None = None,
) -> list[discord.ui.Button]:
    """The options after the answer: green is right, red is what you picked."""
    buttons: list[discord.ui.Button] = []
    for option, text in enumerate(question.options):
        style, emoji = discord.ButtonStyle.secondary, None
        if option == question.correct:
            style, emoji = discord.ButtonStyle.success, "✅"
        elif option == chosen:
            style, emoji = discord.ButtonStyle.danger, "❌"
        buttons.append(
            discord.ui.Button(
                label=text,
                style=style,
                emoji=emoji,
                disabled=True,
                row=option // 2,
            ),
        )
    return buttons


def _progress(match: Match) -> str:
    if match.tiebreaks:
        return "Tiebreak"
    if match.mode.uses_length:
        return f"Question {match.asked} of {match.length}"
    return f"Question {match.asked}"


def question_embed(
    match: Match,
    *,
    deadline: datetime | None,
    status: Sequence[str] = (),
    above: str = "",
    shown: RoundQuestion | None = None,
) -> discord.Embed:
    """The question that is being asked now; ``shown`` is it in other names."""
    question = (shown or match.current).question
    lines = [above, ""] if above else []
    lines += [f"### {question.prompt}", ""]
    lines += status
    if deadline is not None:
        lines.append(f"⏳ {relative(deadline)}")
    embed = discord.Embed(
        title=f"{QUIZ_EMOJI} {_progress(match)}",
        description="\n".join(lines),
        color=QUIZ_COLOR,
    )
    embed.set_footer(
        text=f"{label(question.topic)} · {DIFFICULTIES[question.difficulty]} · "
        f"{match.mode.label}",
    )
    return embed


def answer_text(question: RoundQuestion) -> str:
    asked = question.question
    others = [
        f"{label_}: {other}"
        for language, label_ in LANGUAGES.items()
        for other in [translate(asked.topic, asked.answer, language)]
        if other != asked.answer
    ]
    also = f" ({', '.join(others)})" if others else ""
    text = f"The answer is **{asked.answer}**{also}."
    return f"{text}\n{question.question.why}" if question.question.why else text


def names_text(match: Match, shown: RoundQuestion, language: str) -> str:
    """The private copy of a question for who asked for other names."""
    lines = [f"🔤 **{LANGUAGES[language]} names** · {_progress(match)}"]
    if shown == match.current:
        lines.append("Nothing changes in this question.")
    else:
        lines.append(f"### {shown.question.prompt}")
        lines += [
            f"• {original} → **{other}**" if other != original else f"• **{original}**"
            for original, other in zip(
                match.current.options, shown.options, strict=True
            )
        ]
    lines.append("-# Press your answer above. The next questions come here too.")
    return "\n".join(lines)


def hearts(player: Player, mode: Mode) -> str:
    return "❤️" * player.lives + "🖤" * (mode.lives - player.lives)


def names(user_ids: Sequence[int]) -> str:
    shown = " ".join(f"<@{uid}>" for uid in user_ids[:_SHOWN_PLAYERS])
    more = len(user_ids) - _SHOWN_PLAYERS
    return f"{shown} and {more} more" if more > 0 else shown


def standing_lines(standings: Sequence[Standing], mode: Mode) -> list[str]:
    """Places, best first."""
    lines = []
    for standing in standings[:_SHOWN_PLAYERS]:
        player = standing.player
        medal = _MEDALS.get(standing.place, f"{standing.place}.")
        note = ""
        if player.left:
            note = " · left"
        elif mode.lives:
            note = f" · {hearts(player, mode)}"
        lines.append(
            f"{medal} <@{player.user_id}> · **{player.points}** "
            f"{'point' if player.points == 1 else 'points'}{note}",
        )
    if len(standings) > _SHOWN_PLAYERS:
        lines.append(f"…and {len(standings) - _SHOWN_PLAYERS} more")
    return lines


def round_embed(match: Match, result: RoundResult) -> discord.Embed:
    """A group round after time is up: the answer, who had it, the score."""
    question = result.question
    lines = [f"### {question.question.prompt}", "", answer_text(question), ""]
    if result.right:
        lines.append(f"✅ {names(result.right)}")
    else:
        lines.append("Nobody had it.")
    if result.knocked_out:
        lines.append(f"💀 Out: {names(result.knocked_out)}")
    embed = discord.Embed(
        title=f"{QUIZ_EMOJI} {_progress(match)}",
        description="\n".join(lines),
        color=RIGHT_COLOR if result.right else WRONG_COLOR,
    )
    embed.add_field(
        name="Score",
        value="\n".join(standing_lines(match.standings()[:5], match.mode)),
        inline=False,
    )
    return embed


def solo_result_embed(
    match: Match,
    topic: str,
    mistakes: Sequence[RoundQuestion],
    *,
    note: str = "",
    xp_lines: Sequence[str] = (),
) -> discord.Embed:
    """The end of a solo quiz: the score and what to remember."""
    player = next(iter(match.players.values()))
    lines = [f"## {player.correct} of {player.asked} right"]
    if note:
        lines.insert(0, note)
    if player.best_streak >= 3:
        lines.append(f"🔥 Best streak: {player.best_streak} in a row")
    if not match.mode.counts:
        lines.append("-# Practice does not count for the leaderboard.")
    lines += xp_lines
    embed = discord.Embed(
        title=f"{QUIZ_EMOJI} {label(topic)} · {match.mode.label}",
        description="\n".join(lines),
        color=DONE_COLOR,
    )
    if mistakes:
        shown = [
            # The last line is the clue of a question that quotes one.
            f"• {q.question.prompt.splitlines()[-1].lstrip('> ')}\n"
            f"  → **{q.question.answer}**"
            for q in mistakes[:_SHOWN_MISTAKES]
        ]
        if len(mistakes) > _SHOWN_MISTAKES:
            shown.append(f"…and {len(mistakes) - _SHOWN_MISTAKES} more")
        embed.add_field(
            name="Good to remember",
            value=_fit(shown, 1024),
            inline=False,
        )
    return embed


def _fit(lines: Sequence[str], limit: int) -> str:
    """As many whole lines as fit in one embed field."""
    kept: list[str] = []
    used = 0
    for line in lines:
        if used + len(line) + 1 > limit:
            break
        kept.append(line)
        used += len(line) + 1
    return "\n".join(kept)


def group_result_embed(
    match: Match,
    topic: str,
    *,
    note: str = "",
    xp_lines: Sequence[str] = (),
) -> discord.Embed:
    """The end of a group quiz: the winner and the places."""
    winners = match.winners()
    if len(winners) == 1:
        headline = f"## 🏆 <@{winners[0].user_id}> wins!"
    elif winners:
        headline = f"## 🤝 A tie: {names([w.user_id for w in winners])}"
    else:
        headline = "## Nobody scored this time"
    lines = [note, headline] if note else [headline]
    lines += ["", *standing_lines(match.standings(), match.mode)]
    if xp_lines:
        lines += ["", *xp_lines]
    embed = discord.Embed(
        title=f"{QUIZ_EMOJI} {label(topic)} · {match.mode.label}",
        description="\n".join(lines),
        color=DONE_COLOR,
    )
    embed.set_footer(text=plural(match.asked, "question", "questions"))
    return embed
