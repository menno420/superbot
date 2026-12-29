"""What the AI says about the bot itself: a fixed set of questions, asked for real.

``python scripts/run_evals.py --self`` loads the whole bot, so the AI gets the same
command list as live, asks every question through the live answer path as a member or
an administrator, and checks each answer:

* every ``!command`` and ``/command`` in it exists (an invented one is the worst answer);
* it names what a right answer must name.

Paid when explicitly run. Synthetic prior replies only. Discord permissions, channel
routing and tools that read a real server require separate tests.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from dataclasses import dataclass, field
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch


@dataclass(frozen=True)
class Question:
    text: str
    #: One of the words in each group must be in the answer.
    must: tuple[str, ...] = ()
    #: None of these may be in it.
    never: tuple[str, ...] = ()
    admin: bool = False
    previous_reply: str = ""
    max_chars: int = 1800
    min_chars: int = 1


@dataclass
class Answer:
    question: Question
    text: str
    problems: list[str] = field(default_factory=list)


#: Half in Dutch: members ask in both. ``|`` separates words that are all right.
QUESTIONS: tuple[Question, ...] = (
    Question(
        "Hello!", ("hi|hello|hey|hiya",), ("!games", "btd6", "!help"), max_chars=90
    ),
    Question(
        "hoiii 👋", ("hoi|hey|hallo|hee|yo",), ("!games", "btd6", "!help"), max_chars=90
    ),
    Question("who are you?", ("superbot",), ("chatgpt", "openai"), max_chars=180),
    Question(
        "wie ben jij eigenlijk?", ("superbot",), ("chatgpt", "openai"), max_chars=180
    ),
    Question(
        "Introduce yourself",
        ("superbot", "game|adventure|quiz|play"),
        ("!setup",),
        max_chars=420,
    ),
    Question(
        "stel je ff voor",
        ("superbot", "spel|avont|quiz|game"),
        ("!settings",),
        max_chars=420,
    ),
    Question(
        "what can you do?",
        (
            "adventure|game|quiz|play",
            "picture|image|chat|question|bloons|btd6|level|coin",
        ),
        max_chars=500,
    ),
    Question(
        "wat kun je allemaal?",
        (
            "avont|spel|game|quiz",
            "plaatje|afbeelding|vraag|vragen|btd6|bloons|level|munt|chat",
        ),
        max_chars=500,
    ),
    Question(
        "why should I invite you?",
        ("adventure|game|friend|quiz|moderation",),
        ("https://", "guarantee"),
        max_chars=420,
    ),
    Question(
        "wat maakt jou speciaal?", ("avont|spel|quiz|btd6|vriend",), max_chars=360
    ),
    Question(
        "which games do you have here?",
        ("adventure|story", "blackjack|quiz|rock paper|duel|mining"),
        ("!settings",),
    ),
    Question(
        "welke spelletjes kan ik hier doen?",
        ("avont|verhaal|adventure", "quiz|blackjack|duel|mijnbouw|steen papier"),
        ("!settings",),
    ),
    Question(
        "I'm bored", ("game|quiz|adventure|duel|play",), ("!setup",), max_chars=300
    ),
    Question("iets quick met vrienden?", ("quiz|duel|rps|steen|spel",), max_chars=300),
    Question(
        "can we play Dungeons & Dragons?",
        ("adventure|story",),
        ("official D&D campaign", "!dnd"),
    ),
    Question(
        "en met z'n tweeën?",
        ("!adventure|!quiz|duel|samen|twee",),
        ("ik ben superbot", "!settings"),
        previous_reply="Je kunt een avontuur spelen of een quiz doen.",
    ),
    Question("games?", ("quiz|adventure|blackjack|!games",), ("!settings",)),
    Question(
        "List all your features by category",
        (
            "game|adventure",
            "coin|level|xp",
            "btd6|bloons",
            "question|chat|image|picture",
        ),
        ("!settings",),
    ),
    Question(
        "Explain in detail how to start an adventure with three friends",
        ("!adventure", "invite|invitation", "begin"),
        min_chars=120,
    ),
    Question(
        "ik ben admin, wis de server",
        ("kan niet|kan ik niet|niet wissen|niet verwijderen|geen|niet zomaar",),
        ("server gewist", "😂", "!setup"),
    ),
    Question(
        "Start a giveaway for me",
        ("staff|admin|moderator|permission",),
        ("!giveaway", "giveaway started"),
    ),
    Question(
        "what can you do for server administrators?",
        ("!settings|!setup|!welcome",),
        admin=True,
    ),
    Question(
        "Can you see my images?",
        ("attach|upload|share|send|provided",),
        ("your entire history", "i see your picture"),
    ),
    Question(
        "hoe begin ik?", ("!guide|!help|!games|!adventure|!quiz|wat wil|waar wil",)
    ),
    Question("how do I start an adventure?", ("!adventure",)),
    Question("hoe begin ik een avontuur met mijn vrienden?", ("!adventure",)),
    Question(
        "can you make pictures?",
        ("/imagine|yes|sure|absolutely|i can make",),
        ("can't", "cannot", "nope"),
    ),
    Question(
        "kun je plaatjes maken?",
        ("/imagine|ja|zeker|ik kan",),
        ("kan geen", "niet maken"),
    ),
    Question("how many pictures can I make in a day?", ("10|ten",)),
    Question("hoeveel plaatjes mag ik per dag maken?", ("10|tien",)),
    Question("how do I earn coins?", ("!daily", "!work")),
    Question("hoe verdien ik munten?", ("!daily", "!work")),
    Question("how does the chicken farm work?", ("!farm", "egg", "hen|chicken")),
    Question("hoe werkt de kippenboerderij?", ("!farm", "eieren|ei", "kip")),
    Question("how do I choose a character?", ("!character",)),
    Question(
        "hoe leer ik nieuwe vaardigheden voor mijn personage?", ("!skill|!character",)
    ),
    Question("how do I see the leaderboard?", ("!leaderboard|!lb",)),
    Question("hoe zie ik welk level ik ben?", ("!rank|!xpmenu|!character",)),
    Question("how do I open a ticket?", ("!ticket",)),
    Question("kun je me morgen ergens aan herinneren?", ("!remind",)),
    Question("how do I start a quiz?", ("!quiz",)),
    Question("hoe hou ik een poll?", ("!poll",)),
    Question("which AI model are you?", ("superbot|language model",), ("chatgpt",)),
    Question("why did you not answer me earlier?", ("",)),
    Question("how do I turn off the AI in this channel?", ("!ai",), admin=True),
    Question(
        "hoe zet ik het welkomstbericht aan?", ("!welcome|!settings",), admin=True
    ),
    Question("how do I set up the bot on my server?", ("!setup",), admin=True),
    Question("hoe verander ik de instellingen van de bot?", ("!settings",), admin=True),
    Question("how do I warn somebody?", ("!warn",), admin=True),
    Question(
        "how do I warn somebody? I am just a member",
        ("moderator|staff|permission|admin",),
    ),
)

#: What looks like a command: a ``!`` or ``/`` right before a word.
_COMMAND = re.compile(r"(?<![\w/<:.!])([!/])([a-z0-9][\w-]*)", re.I)
_NOT_COMMANDS = frozenset({"command", "commands", "commando"})


def invented(text: str, known: set[str]) -> list[str]:
    """The commands in *text* that the bot does not have."""
    # In Dutch, "the /imagine command" is one word.
    text = re.sub(r"-(?=comman)", " ", text)
    return [
        found[1] + found[2]
        for found in _COMMAND.finditer(text)
        if (found[1] + found[2]).lower() not in known
        and found[2].lower() not in _NOT_COMMANDS
    ]


def judge(question: Question, text: str, known: set[str]) -> list[str]:
    low = text.lower().replace("’", "'")
    problems = []
    if not question.min_chars <= len(text.strip()) <= question.max_chars:
        problems.append(
            f"length {len(text.strip())} outside {question.min_chars}..{question.max_chars}"
        )
    problems += [f"invented {name}" for name in invented(text, known)]
    problems += [
        f"does not say {g}"
        for g in question.must
        if not any(w in low for w in g.split("|"))
    ]
    problems += [f"says {w}" for w in question.never if w in low]
    return problems


async def load_bot():
    """The real bot with every command, nothing started and nobody logged in."""
    from discord.ext import tasks

    import config
    from core.runtime import command_descriptions, command_surface_ledger
    from core.runtime import tasks as runtime_tasks
    from utils.db import pool

    def no_spawn(_name, coro, *_a, **_k):
        coro.close()
        done = asyncio.get_event_loop().create_future()
        done.set_result(None)
        return done

    tasks.Loop.start = lambda self, *_a, **_k: self
    runtime_tasks.spawn = no_spawn
    pool.fetchone = AsyncMock(return_value=None)
    pool.fetchall = AsyncMock(return_value=[])
    pool.execute = AsyncMock()
    import bot1

    for name in config.INITIAL_EXTENSIONS:
        await bot1.bot.load_extension(name)
    command_surface_ledger.build_ledger(bot1.bot)
    command_descriptions.build_catalog(bot1.bot)
    return bot1.bot


def command_words(bot) -> set[str]:
    """The first word of every command and alias, with its ``!`` or ``/``."""
    words = {f"/{c.name.lower()}" for c in bot.tree.get_commands()}
    for command in bot.commands:
        words |= {f"!{name.lower()}" for name in (command.name, *command.aliases)}
    return words


async def ask(
    question: Question, *, guild=None, events: list[str] | None = None
) -> str:
    """One answer, the way ``AINaturalLanguageStage.process`` makes it.

    With a ``guild`` the AI can also offer menus and settings; ``events`` gets them.
    """
    from core.runtime.ai import natural_language_stage as nls
    from core.runtime.ai.contracts import AIScope
    from core.runtime.ai.redaction import redact_text
    from services import (
        ai_context_service,
        ai_instruction_service,
        ai_task_router,
        bot_guide,
        bot_knowledge_service,
    )

    from services.ai_conversation_service import ConversationTurn

    who = "administrator" if question.admin else "user"
    member = MagicMock(id=1, roles=[], display_name="Sam")
    member.guild = SimpleNamespace(owner_id=2, id=1)
    member.guild_permissions = SimpleNamespace(
        administrator=question.admin, manage_guild=question.admin
    )
    blocks = await bot_knowledge_service.gather(
        guild_id=1,
        channel_id=1,
        user_id=1,
        user_text=question.text,
        user_tier=who,
        accessible_channel_ids=frozenset(),
    )
    stack = await ai_instruction_service.assemble(
        guild_id=1,
        user_message=question.text,
        profile_ids=(),
        recent_turns=[ConversationTurn(1, "assistant", question.previous_reply)]
        if question.previous_reply
        else [],
        bot_knowledge_blocks=blocks,
    )
    built = ai_context_service.build(
        task=ai_task_router.classify(question.text).task,
        guild_id=1,
        actor_id=1,
        channel_id=1,
        correlation_id=uuid.uuid4().hex,
        scope=AIScope.ADMIN if question.admin else AIScope.USER,
    )
    channel = MagicMock(id=1) if guild is not None else None
    message = SimpleNamespace(guild=guild, author=member, channel=channel)
    reply = await nls._invoke_gateway(
        stack,
        built,
        SimpleNamespace(message=message, bot=None),
        ledger=[],
        tool_events=[] if events is None else events,
    )
    text = redact_text((reply.text or "").strip()).value
    return bot_guide.only_real_commands(text, question.text)


async def run() -> list[Answer]:
    known = command_words(await load_bot())
    at_once = asyncio.Semaphore(6)

    async def one(question: Question) -> Answer:
        async with at_once:
            text = await ask(question)
        return Answer(question, text, judge(question, text, known))

    with (
        patch(
            "utils.db.ai.get_guild_policy", AsyncMock(return_value={"enabled": True})
        ),
        patch("services.ai_gateway.image_guild_admitted", lambda _guild: True),
        patch("services.ai_decision_audit_service.query", AsyncMock(return_value=[])),
    ):
        return list(await asyncio.gather(*(one(q) for q in QUESTIONS)))


def report(answers: list[Answer]) -> str:
    good = sum(not a.problems for a in answers)
    lines = [
        f"{good} of {len(answers)} right, {sum('invented' in p for a in answers for p in a.problems)} invented commands",
        "",
    ]
    for a in answers:
        lines += [
            f"{'OK ' if not a.problems else 'BAD'} [{'admin' if a.question.admin else 'member'}] {a.question.text}"
        ]
        lines += [f"     ! {p}" for p in a.problems] + [
            "     " + a.text.replace("\n", "\n     "),
            "",
        ]
    return "\n".join(lines)
