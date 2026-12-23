"""Provider registry for ``!rank`` and ``!leaderboard`` (PR G).

One :class:`RankProvider` per category. A provider only says what its numbers
are; everything a board must do the same way for all of them lives in the base
class:

* members who pressed "Hide me", and members who left, are not shown;
* "this week" and "this month" come from the scorebook
  (:mod:`services.score_service`), and so does a detail (one species, one topic);
* :meth:`~RankProvider.top` (ten rows) and :meth:`~RankProvider.member_rank`
  (one member's place) are two views on the same :meth:`~RankProvider.standings`,
  so they can never disagree.

The registry is read via :func:`get_provider` (alias-aware) and
:func:`provider_names`. New categories are added by registering a provider here,
not by editing a cog. The all-time numbers of the older categories still come
from the feature's own table, because that also knows losses, levels or species.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import discord

from core.runtime import resources
from services import game_run_service, score_service
from services.game_xp_service import game_display
from services.quiz import topics as quiz_topics
from services.quiz.levels import LEVELS, level_of
from utils import db
from utils.creatures import creature_names
from utils.db import game_runs as game_runs_db
from utils.db import quiz as quiz_db
from utils.fishing import fish_names
from utils.scenes import DEFAULT as DEFAULT_SCENE

_TOP = 10
_DEEP = 500  # how far down a member's own place is looked up


@dataclass(frozen=True)
class RankEntry:
    """One row in a ranked top-N response.

    ``label`` is the fully-rendered text that follows the rank/medal
    prefix — e.g. ``"**Alice** — Level 5 (250 XP)"``.

    ``name`` / ``score`` / ``value_text`` are the *structured* projection
    of the same row, consumed by the leaderboard **image card**
    (``render_leaderboard_image``): the plain display name (no markdown),
    the numeric primary statistic that drives the bar width, and the short
    value text drawn at the bar's end (e.g. ``"250 XP"`` / ``"5W / 2L"``).
    """

    label: str
    name: str | None = None
    score: float | None = None
    value_text: str | None = None


@dataclass(frozen=True)
class Standing:
    """One member on a board, before a name is looked up."""

    user_id: int
    score: int
    text: str  # after the name in a list
    short: str  # at the end of the bar on the card


class RankProvider(ABC):
    """Abstract base for a leaderboard category.

    Subclasses must define the class-level metadata attributes and implement
    :meth:`all_time`. With a ``stat`` they get the periods, and with
    ``detail_label`` also a second menu ("only pike").
    """

    name: str
    display_title: str
    select_label: str
    select_emoji: str | None
    empty_hint: str
    # The card_render skin the leaderboard image card renders in. A safe
    # default ("midnight"); get_theme() falls back to the default skin on an
    # unknown key, so an override can never take a render down.
    card_theme: str = "midnight"
    # The background of its picture (a name in utils.scenes.SCENES).
    scene: str = DEFAULT_SCENE
    # The scorebook stat behind the periods; empty when there are none.
    stat: str = ""
    # A board about one detail only (crafting is one game of the game XP).
    fixed_detail: str | None = None
    # What the second menu is called; empty when there is nothing to choose.
    detail_label: str = ""
    # Extra "Hide me" switches, besides the one for all leaderboards.
    hidden_by: tuple[str, ...] = ()

    @abstractmethod
    async def all_time(self, guild: discord.Guild) -> list[Standing]:
        """Everybody's all-time standing, highest first, nobody left out."""

    def amount(self, amount: int) -> str:
        """An amount from the scorebook in words, e.g. ``"12 caught"``."""
        return f"{amount:,}"

    def detail_name(self, detail: str) -> str:
        """What a member reads for a detail."""
        return detail.replace("_", " ").title()

    def scene_of(self, detail: str | None) -> str:
        """The background for this board, or for one detail of it."""
        return self.scene

    async def details(self, guild: discord.Guild) -> list[str]:
        """The details somebody here has scored on."""
        if not self.detail_label:
            return []
        return await score_service.details(guild.id, self.stat)

    async def hidden(self, guild: discord.Guild) -> set[int]:
        return await score_service.hidden_members(guild.id, *self.hidden_by)

    async def part(
        self,
        guild: discord.Guild,
        period: str,
        detail: str | None,
    ) -> list[Standing]:
        """One period or one detail, from the scorebook."""
        return [
            Standing(user_id, amount, self.amount(amount), self.amount(amount))
            for user_id, amount in await score_service.ranking(
                guild.id,
                self.stat,
                detail=detail or self.fixed_detail,
                period=period,
            )
        ]

    async def standings(
        self,
        guild: discord.Guild,
        *,
        period: str = score_service.ALL_TIME,
        detail: str | None = None,
        keep: int | None = None,
    ) -> list[Standing]:
        """The board as everybody may see it, highest first.

        ``keep`` is a member who stays in even when hidden, to tell them their
        own place.
        """
        if period == score_service.ALL_TIME and detail is None:
            rows = await self.all_time(guild)
        else:
            rows = await self.part(guild, period, detail)
        hidden = await self.hidden(guild)
        # Without the full member list somebody unknown may still be here.
        complete = guild.chunked is True
        return [
            row
            for row in rows
            if row.user_id == keep
            or not (
                row.user_id in hidden
                or (complete and resources.resolve_member(guild, row.user_id) is None)
            )
        ]

    async def top(
        self,
        guild: discord.Guild,
        *,
        period: str = score_service.ALL_TIME,
        detail: str | None = None,
    ) -> list[RankEntry]:
        """Return up to 10 ranked rows, sorted highest-first."""
        return entries(guild, await self.standings(guild, period=period, detail=detail))

    async def member_rank(
        self,
        guild: discord.Guild,
        user_id: int,
    ) -> tuple[int | None, str | None]:
        """``(place, value)`` for one member, or ``(None, None)`` when the
        member is not on this board. The caller decides who may see it.
        """
        rows = await self.standings(guild, keep=user_id)
        for place, row in enumerate(rows, start=1):
            if row.user_id == user_id:
                return place, row.text
        return None, None


def entries(guild: discord.Guild, standings: list[Standing]) -> list[RankEntry]:
    """The first ten standings with names."""
    result = []
    for row in standings[:_TOP]:
        name = resources.member_display(guild, row.user_id)
        result.append(
            RankEntry(
                label=f"**{name}** — {row.text}",
                name=name,
                score=float(row.score),
                value_text=row.short,
            ),
        )
    return result


class ScorebookProvider(RankProvider):
    """A category whose every number, all time too, is in the scorebook."""

    async def all_time(self, guild: discord.Guild) -> list[Standing]:
        rows = await score_service.ranking(
            guild.id,
            self.stat,
            detail=self.fixed_detail,
        )
        return [Standing(u, n, self.amount(n), self.amount(n)) for u, n in rows]


# ---------------------------------------------------------------------------
# Concrete providers
# ---------------------------------------------------------------------------


class XpProvider(RankProvider):
    name = "xp"
    display_title = "🏆 XP Leaderboard"
    select_label = "XP"
    select_emoji = "🏆"
    empty_hint = "No XP earned yet. Chat in this server to start ranking up."
    stat = score_service.XP
    hidden_by = ("xp",)

    def amount(self, amount: int) -> str:
        return f"{amount:,} XP"

    async def all_time(self, guild: discord.Guild) -> list[Standing]:
        rows = await db.fetchall(
            "SELECT user_id, xp, level FROM xp WHERE guild_id=$1 AND xp > 0 "
            "ORDER BY xp DESC, user_id",
            (guild.id,),
        )
        return [
            Standing(
                r["user_id"],
                r["xp"],
                f"Level {r['level']} ({r['xp']} XP)",
                f"{r['xp']:,} XP",
            )
            for r in rows
        ]


class MessagesProvider(ScorebookProvider):
    """Chat messages. Only the ones that earn XP count, so spamming does not
    help: the XP cooldown lets one message per minute through (by default).
    """

    name = "messages"
    display_title = "💬 Message Leaderboard"
    select_label = "Messages"
    select_emoji = "💬"
    empty_hint = "No messages counted yet. Say hello! One message per minute counts."
    stat = score_service.MESSAGES
    hidden_by = ("xp",)

    def amount(self, amount: int) -> str:
        return f"{amount:,} {'message' if amount == 1 else 'messages'}"


class CoinsProvider(RankProvider):
    """All time is the balance; a period is what was earned in it."""

    name = "coins"
    display_title = "🪙 Coin Leaderboard"
    select_label = "Coins"
    select_emoji = "🪙"
    empty_hint = (
        "No coin totals yet. Use `!daily` once per day or `!work` to start earning."
    )
    stat = score_service.COINS

    def amount(self, amount: int) -> str:
        return f"{amount:,} 🪙 earned"

    async def all_time(self, guild: discord.Guild) -> list[Standing]:
        rows = await db.fetchall(
            "SELECT user_id, coins FROM xp WHERE guild_id=$1 AND coins > 0 "
            "ORDER BY coins DESC, user_id",
            (guild.id,),
        )
        return [
            Standing(
                r["user_id"],
                r["coins"],
                f"{r['coins']} 🪙",
                f"{r['coins']:,} 🪙",
            )
            for r in rows
        ]


class JobsProvider(ScorebookProvider):
    name = "jobs"
    display_title = "💼 Work Leaderboard"
    select_label = "Jobs worked"
    select_emoji = "💼"
    empty_hint = "Nobody has worked yet. Use `!work` to do a shift."
    stat = score_service.JOBS
    detail_label = "All jobs"

    def amount(self, amount: int) -> str:
        return f"{amount:,} {'shift' if amount == 1 else 'shifts'}"


class MiningProvider(ScorebookProvider):
    """Ore dug up, not ore held: selling never costs a place."""

    name = "mining"
    display_title = "⛏️ Mining Leaderboard"
    scene = "cave"
    select_label = "Ore mined"
    select_emoji = "⛏️"
    empty_hint = "No ore mined yet. Use `!mine` to start digging."
    card_theme = "abyss"  # the underground / deep-cave skin
    stat = score_service.ORES
    detail_label = "All ores"

    def amount(self, amount: int) -> str:
        return f"{amount:,} ore"


class CreaturesProvider(RankProvider):
    """The creature-catch game — ranked by total creatures caught.

    Reads the catalog-scoped ``top_collectors`` (only current-roster
    creatures count, so a superseded roster never inflates totals).
    """

    name = "creatures"
    display_title = "🐾 Creature Collector Leaderboard"
    scene = "forest"
    select_label = "Creatures"
    select_emoji = "🐾"
    empty_hint = "No creatures caught yet. Use `!catch` to start your collection."
    card_theme = "verdant"  # the nature / collection skin
    stat = score_service.CREATURES
    detail_label = "All creatures"

    def amount(self, amount: int) -> str:
        return f"{amount:,} caught"

    async def all_time(self, guild: discord.Guild) -> list[Standing]:
        rows = await db.top_collectors(guild.id, creature_names(), limit=_DEEP)
        return [
            Standing(u, n, f"{n} caught ({kinds} species)", self.amount(n))
            for u, n, kinds in rows
        ]


class BattlesProvider(ScorebookProvider):
    name = "battles"
    display_title = "⚔️ Creature Battle Leaderboard"
    scene = "forest"
    select_label = "Creature battles"
    select_emoji = "🐲"
    empty_hint = "No creature battles won yet. Use `!cbattle` to challenge somebody."
    card_theme = "verdant"
    stat = score_service.BATTLES

    def amount(self, amount: int) -> str:
        return f"{amount:,} won"


class FishingProvider(RankProvider):
    """The fishing game — ranked by total fish caught.

    Reads the catalog-scoped ``top_fishers`` (only current-roster species count,
    so a superseded catalog never inflates totals — the ``creatures`` pattern).
    """

    name = "fishing"
    display_title = "🎣 Fishing Leaderboard"
    scene = "sea"
    select_label = "Fishing"
    select_emoji = "🎣"
    empty_hint = "No one has cast a line yet. Use `!fish` to start fishing."
    card_theme = "tidal"  # the ocean / surf skin
    stat = score_service.FISH
    detail_label = "All fish"

    def amount(self, amount: int) -> str:
        return f"{amount:,} caught"

    async def all_time(self, guild: discord.Guild) -> list[Standing]:
        rows = await db.top_fishers(guild.id, fish_names(), limit=_DEEP)
        return [
            Standing(u, n, f"{n} caught ({kinds} species)", self.amount(n))
            for u, n, kinds in rows
        ]


class FarmProvider(RankProvider):
    """The chicken farm — all time by flock size, a period by eggs collected.

    Flock size is the durable "biggest farm" statistic; the stored ``eggs`` is
    the momentary unsettled balance, so it is deliberately not ranked.
    """

    name = "farm"
    display_title = "🐔 Chicken Farm Leaderboard"
    scene = "fields"
    select_label = "Farm"
    select_emoji = "🐔"
    empty_hint = "No farms yet. Use `!farm` to start your coop."
    card_theme = "harvest"  # the sunlit-field / harvest skin
    stat = score_service.EGGS

    def amount(self, amount: int) -> str:
        return f"{amount:,} 🥚 collected"

    async def all_time(self, guild: discord.Guild) -> list[Standing]:
        rows = await db.top_farmers(guild.id, limit=_DEEP)
        return [
            Standing(
                u,
                hens,
                f"{hens} {'hen' if hens == 1 else 'hens'} (coop Lv {coop})",
                f"{hens:,} 🐔",
            )
            for u, hens, coop in rows
        ]


class QuizProvider(RankProvider):
    name = "quiz"
    display_title = "🧠 Quiz Leaderboard"
    scene = "questions"
    select_label = "Quiz"
    select_emoji = "🧠"
    empty_hint = "Nobody has finished a quiz yet. Use `!quiz` to be the first."
    stat = score_service.QUIZ
    detail_label = "All topics"

    def amount(self, amount: int) -> str:
        return f"{amount:,} point" if amount == 1 else f"{amount:,} points"

    def detail_name(self, detail: str) -> str:
        topic = quiz_topics.TOPICS.get(detail)
        return topic.label if topic else super().detail_name(detail)

    def scene_of(self, detail: str | None) -> str:
        topic = quiz_topics.TOPICS.get(detail or "")
        return topic.scene if topic else self.scene

    async def all_time(self, guild: discord.Guild) -> list[Standing]:
        rows = await quiz_db.top(guild.id, None, _DEEP)
        return [
            Standing(
                r["user_id"],
                r["points"],
                f"{self.amount(r['points'])} "
                f"({round(100 * r['correct'] / max(1, r['asked']))}% right)",
                self.amount(r["points"]),
            )
            for r in rows
        ]


class RunProvider(RankProvider):
    """The best endless run. A record is not a sum, so it has no periods."""

    unit: str  # what a run counts, e.g. "right"
    detail_label = "All levels"

    @abstractmethod
    async def runs(self, guild: discord.Guild) -> list[tuple[int, int, int]]:
        """``(user_id, level, amount)``: everybody's best run per level."""

    async def details(self, guild: discord.Guild) -> list[str]:
        return [str(key) for key in LEVELS]

    def detail_name(self, detail: str) -> str:
        return level_of(int(detail)).label

    async def all_time(self, guild: discord.Guild) -> list[Standing]:
        return await self._records(guild, None)

    async def part(
        self,
        guild: discord.Guild,
        period: str,
        detail: str | None,
    ) -> list[Standing]:
        return await self._records(guild, detail)

    async def _records(
        self,
        guild: discord.Guild,
        detail: str | None,
    ) -> list[Standing]:
        """One level by how far it went; all levels by what that is worth."""
        best: dict[int, Standing] = {}
        for user_id, key, amount in await self.runs(guild):
            level = level_of(key)
            if detail is not None and str(level.key) != detail:
                continue
            text = f"{amount:,} {self.unit}"
            if detail is None:
                text += f" on {level.label}"
            score = amount if detail is not None else amount * level.points
            before = best.get(user_id)
            if before is None or score > before.score:
                best[user_id] = Standing(user_id, score, text, text)
        return sorted(best.values(), key=lambda s: (-s.score, s.user_id))


class QuizRunProvider(RunProvider):
    name = "runs"
    display_title = "🏃 Endless Run Records"
    scene = "questions"
    select_label = "Quiz: endless run"
    select_emoji = "🏃"
    empty_hint = "Nobody has a record yet. Press **Endless run** in `!quiz`."
    unit = "right"

    async def runs(self, guild: discord.Guild) -> list[tuple[int, int, int]]:
        return [
            (row["user_id"], row["level"], int(row["correct"]))
            for row in await quiz_db.best_runs(guild.id)
        ]


class DuelRunProvider(RunProvider):
    name = "duelruns"
    display_title = "🏃 Endless Duel Records"
    scene = "forge"
    select_label = "Deathmatch: endless run"
    select_emoji = "🏃"
    empty_hint = "Nobody has a record yet. Press **Endless run** in `!deathmatch`."
    unit = "beaten"

    async def runs(self, guild: discord.Guild) -> list[tuple[int, int, int]]:
        return [
            (row["user_id"], row["level"], row["best"])
            for row in await game_runs_db.best(guild.id, game_run_service.DEATHMATCH)
        ]


class GameXpProvider(RankProvider):
    """The shared cross-game progression track (game_xp_service)."""

    name = "gamexp"
    display_title = "🎮 Game Level Leaderboard"
    select_label = "Game Level"
    select_emoji = "🎮"
    empty_hint = (
        "No game XP earned yet. Play `!mine`, craft gear, or explore to "
        "start levelling."
    )
    stat = score_service.GAME_XP
    detail_label = "All games"

    def amount(self, amount: int) -> str:
        return f"{amount:,} XP"

    def detail_name(self, detail: str) -> str:
        return game_display(detail)[1]

    async def all_time(self, guild: discord.Guild) -> list[Standing]:
        rows = await db.top_total_xp(guild.id, limit=_DEEP)
        result = []
        for user_id, total in rows:
            level, _, _ = db.level_progress(total)
            result.append(
                Standing(
                    user_id,
                    total,
                    f"Level {level} ({total} XP)",
                    f"Lv {level} · {total:,} XP",
                ),
            )
        return result


class CraftingProvider(RankProvider):
    """Crafting-game XP (the old ``crafting_top`` leaderboard, reborn)."""

    name = "crafting"
    display_title = "🔧 Crafting Leaderboard"
    scene = "forge"
    select_label = "Crafting"
    select_emoji = "🔧"
    empty_hint = "No crafting XP yet. Craft or repair gear at the 🔧 Workshop."
    card_theme = "ember"  # the forge / fire skin
    stat = score_service.GAME_XP
    fixed_detail = "crafting"

    def amount(self, amount: int) -> str:
        return f"{amount:,} XP"

    async def all_time(self, guild: discord.Guild) -> list[Standing]:
        rows = await db.top_game_xp(guild.id, "crafting", limit=_DEEP)
        return [Standing(u, xp, f"{xp} crafting XP", f"{xp:,} XP") for u, xp in rows]


class DeathmatchProvider(RankProvider):
    name = "deathmatch"
    display_title = "⚔️ Deathmatch Leaderboard"
    scene = "forge"
    select_label = "Deathmatch"
    select_emoji = "⚔️"
    empty_hint = (
        "No deathmatch results yet. Start a match with `!deathmatch` to appear here."
    )
    card_theme = "ember"  # the combat / fire skin
    stat = score_service.DEATHMATCH

    def amount(self, amount: int) -> str:
        return f"{amount:,} won"

    async def all_time(self, guild: discord.Guild) -> list[Standing]:
        rows = await db.get_deathmatch_leaderboard(guild.id, limit=_DEEP)
        return [
            Standing(r["user_id"], r["wins"], text, text)
            for r in rows
            for text in (f"{r['wins']}W / {r['losses']}L",)
        ]


class RpsProvider(RankProvider):
    name = "rps"
    display_title = "✂️ RPS Leaderboard"
    select_label = "RPS"
    select_emoji = "✂️"
    empty_hint = (
        "No RPS games played yet. Challenge someone with `!rps` to appear here."
    )
    stat = score_service.RPS

    def amount(self, amount: int) -> str:
        return f"{amount:,} won"

    async def all_time(self, guild: discord.Guild) -> list[Standing]:
        rows = await db.rps_get_leaderboard(guild.id, limit=_DEEP)
        return [
            Standing(r["user_id"], r["wins"], text, text)
            for r in rows
            for text in (f"{r['wins']}W / {r['losses']}L / {r['ties']}T",)
        ]


class CountingProvider(RankProvider):
    name = "counting"
    display_title = "🔢 Counting Leaderboard"
    select_label = "Counting"
    select_emoji = "🔢"
    empty_hint = (
        "No counting activity yet. Count in the counting channel to appear here."
    )
    stat = score_service.COUNTS

    def amount(self, amount: int) -> str:
        return f"{amount:,} counts"

    async def all_time(self, guild: discord.Guild) -> list[Standing]:
        state = await db.get_counting_state(guild.id)
        totals: dict[int, int] = {}
        for ch_data in state.get("channels", {}).values():
            for uid_str, cnt in ch_data.get("leaderboard", {}).items():
                try:
                    uid = int(uid_str)
                except (TypeError, ValueError):
                    continue
                totals[uid] = totals.get(uid, 0) + int(cnt)
        ranked = sorted(totals.items(), key=lambda x: x[1], reverse=True)
        return [Standing(u, n, f"{n} counts", f"{n:,} counts") for u, n in ranked]


class KarmaProvider(RankProvider):
    name = "karma"
    display_title = "✨ Karma Leaderboard"
    select_label = "Karma"
    select_emoji = "✨"
    empty_hint = "No karma yet. Thank a helpful member with `!thanks @user`."
    stat = score_service.KARMA

    def amount(self, amount: int) -> str:
        return f"{amount:,} ✨"

    async def all_time(self, guild: discord.Guild) -> list[Standing]:
        rows = await db.top_karma(guild.id, _DEEP)
        return [
            Standing(
                r["user_id"],
                r["karma_points"],
                f"{r['karma_points']} ✨",
                f"{r['karma_points']:,} ✨",
            )
            for r in rows
        ]


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


_PROVIDERS: dict[str, RankProvider] = {
    p.name: p
    for p in (
        XpProvider(),
        MessagesProvider(),
        CoinsProvider(),
        JobsProvider(),
        QuizProvider(),
        QuizRunProvider(),
        DuelRunProvider(),
        MiningProvider(),
        FishingProvider(),
        CreaturesProvider(),
        BattlesProvider(),
        FarmProvider(),
        GameXpProvider(),
        CraftingProvider(),
        DeathmatchProvider(),
        RpsProvider(),
        CountingProvider(),
        KarmaProvider(),
    )
}

# Alias map — historical ``!leaderboard`` shortcuts that should resolve
# to the same provider. Pin compatibility for existing operators.
ALIASES: dict[str, str] = {
    "lb": "xp",
    "rankings": "xp",
    "chat": "messages",
    "work": "jobs",
    "job": "jobs",
    "ores": "mining",
    "ore": "mining",
    "trivia": "quiz",
    "run": "runs",
    "endless": "runs",
    "duelrun": "duelruns",
    "duels": "duelruns",
    "minelb": "mining",
    "miningleaderboard": "mining",
    "creature": "creatures",
    "creaturelb": "creatures",
    "fishlb": "fishing",
    "fishingleaderboard": "fishing",
    "anglerlb": "fishing",
    "farmlb": "farm",
    "farming": "farm",
    "chickenlb": "farm",
    "gxp": "gamexp",
    "gamelevel": "gamexp",
    "game_xp": "gamexp",
    "crafting_top": "crafting",
    "craftlb": "crafting",
    "dm_leaderboard": "deathmatch",
    "dm_lb": "deathmatch",
    "board": "deathmatch",
    "rpslb": "rps",
    "countlb": "counting",
    "counting_leaderboard": "counting",
    "rep": "karma",
    "reputation": "karma",
    "karmalb": "karma",
}


def provider_names() -> list[str]:
    """Return the canonical provider names in registration order."""
    return list(_PROVIDERS.keys())


def get_provider(name: str) -> RankProvider | None:
    """Resolve a provider by canonical name or alias.

    Returns ``None`` if the key is unknown — callers handle that as
    an operator error (typed wrong category).
    """
    key = name.lower().strip()
    key = ALIASES.get(key, key)
    return _PROVIDERS.get(key)


__all__ = [
    "ALIASES",
    "RankEntry",
    "RankProvider",
    "ScorebookProvider",
    "Standing",
    "entries",
    "get_provider",
    "provider_names",
]
