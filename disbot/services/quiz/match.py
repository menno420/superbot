"""The rules of one quiz match: whose turn, who scores, when it ends.

Pure and clock-free: the caller opens a round, hands in answers and closes the
round when time is up. That makes every mode testable without Discord, and
keeps the message on screen a picture of the match instead of the match itself.

A new game mode is a new :class:`Mode` row, not a new engine.
"""

from __future__ import annotations

import enum
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from services.quiz.levels import NORMAL, Helps, Level
from services.quiz.questions import RoundQuestion

MAX_TIEBREAKS = 3


@dataclass(frozen=True)
class Mode:
    """One way to play, as a set of rules."""

    key: str
    label: str
    emoji: str
    description: str
    solo: bool = True
    group: bool = True
    timed: bool = True  # each question has a time limit
    counts: bool = True  # results reach the scores and the leaderboard
    uses_length: bool = True  # the player picks the number of questions
    max_questions: int = 0  # the ceiling when ``uses_length`` is off
    lives: int = 0  # wrong answers until you are out (0 = no limit)
    endless: bool = False  # goes on until the lives of the level are gone
    target: int = 0  # first to this many points wins (0 = no target)
    first_only: bool = False  # only the first right answer scores
    spares_all: bool = False  # nobody loses a life when nobody was right
    total_seconds: int = 0  # one clock for the whole quiz (0 = none)


MODES: dict[str, Mode] = {
    mode.key: mode
    for mode in (
        Mode(
            "classic",
            "Classic",
            "🎯",
            "A set number of questions. Most right answers wins.",
        ),
        Mode(
            "survival",
            "Endless run",
            "🏃",
            "Keep going until your lives are gone. How far do you get?",
            uses_length=False,
            endless=True,
        ),
        Mode(
            "sprint",
            "Sprint",
            "⏱️",
            "As many right answers as you can in 60 seconds.",
            group=False,
            timed=False,
            uses_length=False,
            max_questions=60,
            total_seconds=60,
        ),
        Mode(
            "practice",
            "Practice",
            "📖",
            "No clock and no score.",
            group=False,
            timed=False,
            counts=False,
        ),
        Mode(
            "fastest",
            "Fastest finger",
            "⚡",
            "Only the first right answer gets the point.",
            solo=False,
            first_only=True,
        ),
        Mode(
            "race",
            "Race to 5",
            "🏁",
            "Every right answer is a point. First to five wins.",
            solo=False,
            uses_length=False,
            max_questions=30,
            target=5,
        ),
        Mode(
            "knockout",
            "Knockout",
            "🥊",
            "One wrong answer and you are out. The last one left wins.",
            solo=False,
            uses_length=False,
            max_questions=40,
            lives=1,
            spares_all=True,
        ),
    )
}
# `!trivia`: one open question in a channel. Not in the menus, so not in MODES.
TRIVIA = Mode(
    "trivia",
    "Trivia",
    "🧠",
    "One question for everybody. The first right answer gets the points.",
    solo=False,
    first_only=True,
)
LENGTHS = (5, 10, 20)


class Submit(enum.Enum):
    """What happened to an answer."""

    ACCEPTED = "accepted"
    ALREADY = "already"
    LATE = "late"
    OUT = "out"
    NOT_PLAYING = "not_playing"


@dataclass
class Player:
    """One player's score sheet."""

    user_id: int
    lives: int = 0
    points: int = 0
    asked: int = 0
    correct: int = 0
    streak: int = 0
    best_streak: int = 0
    out_after: int | None = None  # the round in which the last life went
    left: bool = False
    by_topic: dict[str, list[int]] = field(default_factory=dict)  # [asked, correct]


@dataclass(frozen=True)
class RoundResult:
    """How a round ended."""

    number: int
    question: RoundQuestion
    right: tuple[int, ...]
    wrong: tuple[int, ...]
    silent: tuple[int, ...]
    knocked_out: tuple[int, ...]


@dataclass(frozen=True)
class Standing:
    """A player's place; equal results share a place."""

    place: int
    player: Player


class Match:
    """One running quiz."""

    def __init__(
        self,
        mode: Mode,
        questions: Sequence[RoundQuestion],
        player_ids: Iterable[int],
        *,
        length: int,
        level: Level = NORMAL,
    ) -> None:
        self.mode = mode
        self.level = level
        # Without a score there is nothing to save help for.
        self.helps = Helps(level.helps if mode.counts else None)
        self.lives = level.lives if mode.endless else mode.lives
        self.questions = tuple(questions)
        self.players = {
            uid: Player(uid, lives=self.lives) for uid in dict.fromkeys(player_ids)
        }
        wanted = length if mode.uses_length else mode.max_questions
        if mode.endless:
            wanted = len(self.questions)
        # Which question is the last one about its topic.
        self._last_of = {q.question.topic: n for n, q in enumerate(self.questions, 1)}
        self.cleared: str | None = None  # the topic that was just finished
        self.life_back = self.helps_back = False  # what that gave
        self.length = min(wanted, len(self.questions))
        self.asked = 0  # rounds opened so far; also the current round's number
        self.tiebreaks = 0
        self.stopped = False
        self._open = False
        self._eligible: tuple[int, ...] = ()
        self._answers: dict[int, int] = {}

    # ------------------------------------------------------------- the rounds

    @property
    def is_group(self) -> bool:
        return len(self.players) > 1

    @property
    def is_open(self) -> bool:
        return self._open

    @property
    def eligible(self) -> tuple[int, ...]:
        """Who may answer the current question."""
        return self._eligible

    @property
    def answered(self) -> int:
        return len(self._answers)

    @property
    def current(self) -> RoundQuestion:
        return self.questions[self.asked - 1]

    def open_round(self) -> RoundQuestion | None:
        """Ask the next question; ``None`` when the quiz is over."""
        if self._open:
            raise RuntimeError("the current round is still open")
        eligible = self._who_plays_next()
        if self.stopped or not eligible or self.asked >= len(self.questions):
            return None
        self._eligible = tuple(eligible)
        self._answers = {}
        self.cleared = self._clear_topic()
        self.asked += 1
        self._open = True
        return self.current

    def _clear_topic(self) -> str | None:
        """An endless run finished a whole topic: a life and all help back."""
        if not self.mode.endless or not self.asked:
            return None
        topic = self.current.question.topic
        if self._last_of[topic] != self.asked:
            return None
        self.helps_back = bool(self.helps.limit and self.helps.used)
        self.helps.refill()
        self.life_back = False
        for player in self.players.values():
            if 0 < player.lives < self.lives:
                player.lives += 1
                self.life_back = True
        return topic

    @property
    def ran_out(self) -> bool:
        """An endless run that answered every question there is."""
        return (
            self.mode.endless
            and not self._open
            and not self.stopped
            and self.asked == len(self.questions)
            and any(p.lives > 0 and not p.left for p in self.players.values())
        )

    def submit(self, user_id: int, round_number: int, option: int) -> Submit:
        """Lock in an answer. The first one counts."""
        player = self.players.get(user_id)
        if player is None or player.left:
            return Submit.NOT_PLAYING
        if not self._open or round_number != self.asked:
            return Submit.LATE
        if user_id not in self._eligible:
            return Submit.OUT
        if user_id in self._answers:
            return Submit.ALREADY
        # Setting the group waiter's event does not close the round until
        # its task runs. Reject racing guesses before they reach XP or scores.
        if self._first_claimed:
            return Submit.LATE
        self._answers[user_id] = option
        return Submit.ACCEPTED

    @property
    def round_is_done(self) -> bool:
        """Whether waiting any longer can still change this round."""
        if not self._open:
            return False
        waiting = [
            uid
            for uid in self._eligible
            if uid not in self._answers and not self.players[uid].left
        ]
        if not waiting:
            return True
        return self._first_claimed

    @property
    def _first_claimed(self) -> bool:
        return self.mode.first_only and self.current.correct in self._answers.values()

    def may_answer(self, user_id: int) -> bool:
        """Whether this player can still answer the question of now."""
        player = self.players.get(user_id)
        return (
            self._open
            and player is not None
            and not player.left
            and user_id in self._eligible
            and user_id not in self._answers
            and not self._first_claimed
        )

    def close_round(self) -> RoundResult:
        """Score the round."""
        if not self._open:
            raise RuntimeError("no round is open")
        self._open = False
        question = self.current
        right: list[int] = []
        wrong: list[int] = []
        silent: list[int] = []
        knocked_out: list[int] = []
        spared = self.mode.spares_all and question.correct not in self._answers.values()
        scored = False
        for uid in (*self._answers, *self._eligible):
            if uid in right or uid in wrong or uid in silent:
                continue
            player = self.players[uid]
            if uid not in self._answers:
                silent.append(uid)
                if scored and self.mode.first_only:
                    continue  # somebody was faster: not a miss
            is_right = self._answers.get(uid) == question.correct
            if is_right:
                right.append(uid)
            elif uid in self._answers:
                wrong.append(uid)
            self._mark(player, question.question.topic, is_right)
            if is_right and not (self.mode.first_only and scored):
                player.points += 1
                scored = True
            if not is_right and not spared and player.lives > 0:
                player.lives -= 1
                if player.lives == 0:
                    player.out_after = self.asked
                    knocked_out.append(uid)
        return RoundResult(
            self.asked,
            question,
            tuple(right),
            tuple(wrong),
            tuple(silent),
            tuple(knocked_out),
        )

    def leave(self, user_id: int) -> bool:
        """A player gives up; ``False`` when they were not playing."""
        player = self.players.get(user_id)
        if player is None or player.left:
            return False
        player.left = True
        return True

    def stop(self) -> None:
        """End now. An open round is dropped, not scored."""
        self.stopped = True
        if self._open:
            self._open = False
            self.asked -= 1

    @staticmethod
    def _mark(player: Player, topic: str, is_right: bool) -> None:
        tally = player.by_topic.setdefault(topic, [0, 0])
        player.asked += 1
        tally[0] += 1
        if is_right:
            player.correct += 1
            tally[1] += 1
            player.streak += 1
            player.best_streak = max(player.best_streak, player.streak)
        else:
            player.streak = 0

    # -------------------------------------------------------------- the ending

    def _who_plays_next(self) -> list[int]:
        """Who gets the next question; nobody when the quiz is decided."""
        here = [p for p in self.players.values() if not p.left]
        if self.is_group and len(here) < 2:
            return []
        alive = [p for p in here if not self.lives or p.lives > 0]
        if self.lives:
            over = len(alive) <= (1 if self.is_group else 0)
        elif self.mode.target:
            over = any(p.points >= self.mode.target for p in here)
        else:
            over = self.asked >= self.length
        if not over:
            return [p.user_id for p in alive]
        return self._tied_for_first()

    def _tied_for_first(self) -> list[int]:
        """The players a tiebreak question has to separate, if any."""
        if not self.is_group or self.tiebreaks >= MAX_TIEBREAKS:
            return []
        leaders = [s.player for s in self.standings() if s.place == 1]
        if len(leaders) < 2 or leaders[0].points == 0:
            return []
        self.tiebreaks += 1
        return [p.user_id for p in leaders]

    def _rank_key(self, player: Player) -> tuple[bool, float, int]:
        survived = float("inf") if player.out_after is None else player.out_after
        return (not player.left, survived if self.lives else 0, player.points)

    def standings(self) -> list[Standing]:
        """Best first."""
        ordered = sorted(self.players.values(), key=self._rank_key, reverse=True)
        result: list[Standing] = []
        for index, player in enumerate(ordered):
            tied = index > 0 and self._rank_key(player) == self._rank_key(
                ordered[index - 1],
            )
            result.append(Standing(result[-1].place if tied else index + 1, player))
        return result

    def winners(self) -> list[Player]:
        """First place of a group quiz; empty when nobody scored."""
        if not self.is_group:
            return []
        return [
            s.player
            for s in self.standings()
            if s.place == 1 and s.player.points > 0 and not s.player.left
        ]
