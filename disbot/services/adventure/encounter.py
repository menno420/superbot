"""Private, single-writer rehearsal. Compile plans into normal Adventure options.

Only the host supplies seats, scenario settings and stored receipts. No player
text, arbitrary events, provider instructions or saved bonuses are replayed.
"""

from __future__ import annotations

import hashlib
import json
import random
from copy import deepcopy
from dataclasses import dataclass, replace
from time import monotonic
from typing import Any

from services.adventure import rules
from services.adventure.bestiary import CREATURES, modifier
from services.adventure.concept import _positive, _unique
from services.adventure.story import Check, Ending, Option, Outcome, Scene, Story, check
from services.adventure.workshop import Build

ENGINE = CREATURES["engine"]
_LIMIT = 8


@dataclass(frozen=True)
class Plan:
    op: str
    target: str
    source: str
    label: str
    skill: str = ""
    dc: int = 0

    def effect(self) -> dict[str, str]:
        return dict(op=self.op, target=self.target, source=self.source)


@dataclass(frozen=True, eq=False)
class Preview:
    revision: int
    plan: Plan
    summary: str
    expires: float


def _story() -> Story:
    # Each window is a separate, forward-only decision. The last carriage
    # closes at the station. Recompile only the current options before a roll.
    scenes = {
        key: Scene(key, title, title, ending=Ending(key, title, "🚂"))
        for key, title in (("free", "Escaped together"), ("late", "The doors shut"))
    }
    for i in range(1, _LIMIT + 1):
        key = f"car{i}"
        scenes[key] = Scene(
            key,
            "Brake van",
            "The inspector guards the exit.",
            (
                Option("escape", "Escape", "🚪", Outcome("Outside.", "free")),
                Option("wait", "Wait", "⌛", Outcome("Time passes.", _next(i))),
            ),
        )
    story = Story(
        "brakevan",
        "Last stop",
        "🚂",
        ENGINE.motive,
        "5",
        "car1",
        enemies={"engine": ENGINE.enemy},
        scenes=scenes,
    )
    check(story)
    return story


def _next(turn: int) -> str:
    return f"car{turn + 1}" if turn < _LIMIT else "late"


class Encounter:
    """One local two-seat session. Calls to confirm are synchronous, without awaits."""

    def __init__(
        self,
        guild: int,
        seats: tuple[Build, Build],
        *,
        chain: bool = True,
        steam: int = ENGINE.steam,
        seed: int = 0,
        level: int = 2,
    ):
        self.guild = _positive(guild)
        if (
            len(seats) != 2
            or len({_positive(b.owner_id) for b in seats}) != 2
            or any(_positive(b.guild_id) != guild for b in seats)
            or type(chain) is not bool
            or type(steam) is not int
            or not 0 <= steam <= ENGINE.steam
            or type(level) is not int
            or level not in (1, 2, 3, 4)
            or type(seed) is not int
        ):
            raise ValueError("Check seats and scenario.")
        self._seats = seats
        self._settings = dict(chain=chain, steam=steam, seed=seed, level=level)
        self.story = _story()
        self.state = rules.begin(
            self.story, level, [(b.owner_id, b.revision.concept.hero) for b in seats]
        )
        self._dice = random.Random(seed)
        self.chain = chain
        self.steam = steam
        self._request: tuple[dict[str, Any], dict[str, Any]] | None = None
        self._pending: Preview | None = None
        self._journal: list[dict[str, Any]] = []
        self._used: set[int] = set()
        self._charges: dict[int, int] = {}
        self._heard = False
        self._condition = ""
        self._helper = 0

    @property
    def actor(self) -> int:
        return self._seats[(self.state.turn - 1) % 2].owner_id

    @property
    def revision(self) -> int:
        return self.state.turn - 1

    def _seat(self, guild: int, actor: int) -> Build:
        if _positive(guild) != self.guild or _positive(actor) != self.actor:
            raise PermissionError("This is another player's turn.")
        if self.state.ending:
            raise ValueError("This journey ended.")
        return self._seats[self.revision % 2]

    def _plans(self, seat: Build) -> dict[str, Plan]:
        plans = {"escape": Plan("escape", "party", "exit", "Lead everyone out")}
        if ENGINE.can_observe("hearing") and "distract" not in ENGINE.immune:
            plans["distract"] = Plan(
                "distract",
                "engine",
                f"player_{self.revision % 2 + 1}",
                "Distract the Engine",
                "heart",
                15 if self._heard else 11,
            )
        if (
            self.chain
            and "immobilize" not in ENGINE.immune
            and ("phase" not in seat.powers or self._lift(seat))
        ):
            plans["immobilize"] = Plan(
                "immobilize", "engine", "chain", "Chain wheel to brake", "might", 15
            )
        # A written alternative to the quick choices. A bare spirit cannot
        # grip the pressure valve. No generic "disable" operation is granted.
        if self.steam and "phase" not in seat.powers:
            plans["vent"] = Plan(
                "vent", "engine", "valve", "Drain steam through the valve", "wits", 15
            )
        return plans

    def _lift(self, seat: Build) -> bool:
        return "telekinesis" in seat.powers and seat.owner_id not in self._used

    def options(self, guild: int, actor: int) -> tuple[str, ...]:
        return tuple(self._plans(self._seat(guild, actor)))

    def request(self, guild: int, actor: int, text: str) -> dict[str, Any]:
        seat = self._seat(guild, actor)
        if not isinstance(text, str) or not text.strip() or len(text) > 200:
            raise ValueError("Describe one action in 1–200 characters.")
        objects = [dict(id="exit", label="Exit")]
        if self.chain:
            objects.append(dict(id="chain", label="Brake chain"))
        if self.steam:
            objects.append(dict(id="valve", label="Pressure valve"))
        request: dict[str, Any] = dict(
            v=1,
            kind="action",
            revision=self.revision,
            text=text,
            draft={},
            scene=dict(
                actor=f"player_{self.revision % 2 + 1}",
                entities=[
                    dict(
                        id="engine",
                        label=ENGINE.enemy.name,
                        conditions={
                            "distract": ["distracted"],
                            "immobilize": ["wheel bound"],
                        }.get(self._condition, []),
                    ),
                    dict(
                        id=f"player_{self.revision % 2 + 1}",
                        label="Acting player",
                        side="party",
                    ),
                ],
                objects=objects,
            ),
            allowed=dict(effects=list(self._plans(seat))),
            history=[r["events"][-1]["text"] for r in self._journal[-3:]],
        )

        self._pending = None
        self._request = request, deepcopy(request)
        return request

    def suggest(
        self, guild: int, actor: int, request: dict[str, Any], reply: dict[str, Any]
    ) -> Preview:
        seat = self._seat(guild, actor)
        if (
            not self._request
            or request is not self._request[0]
            or request != self._request[1]
        ):
            raise ValueError("Stale suggestion.")
        self._request = None
        data = reply.get("data")
        if (
            type(reply.get("v")) is int
            and reply["v"] == 1
            and reply.get("kind") == "action"
            and type(reply.get("revision")) is int
            and reply["revision"] == self.revision
            and reply.get("status") == "propose"
            and isinstance(data, dict)
            and isinstance(data.get("intent"), str)
            and data["intent"].strip()
        ):
            for plan in self._plans(seat).values():
                if data.get("effects") == [plan.effect()]:
                    return self.quick(guild, actor, plan.op)
        raise ValueError("No matching plan. Choose one available action.")

    def _bonus(self, seat: Build, plan: Plan) -> tuple[int, str, int]:
        if not plan.skill:
            return 0, "", 0
        bonus = modifier(seat.points[plan.skill])
        why = [f"{plan.skill} +{bonus}"]
        cost = 0
        if plan.op == "immobilize":
            if self._condition == "distract":
                bonus += 4
                why.append(f"P{self._helper} distraction +4")
            if self._lift(seat):
                bonus += 2
                why.append("telekinesis +2 (spent)")
        if "overload" in seat.powers:
            if self._charges.get(seat.owner_id, 0) < 2:
                bonus += 2
                why.append("overload +2")
            else:
                cost = 3
                why.append("overheated −3 HP")
        return bonus, ", ".join(why), cost

    def quick(self, guild: int, actor: int, op: str) -> Preview:
        seat = self._seat(guild, actor)
        plan = self._plans(seat).get(op)
        if not plan:
            raise ValueError("That action or resource is unavailable.")
        self._request = None
        self._pending = Preview(
            self.revision, plan, self._summary(seat, plan), monotonic() + 90
        )
        return self._pending

    def _summary(self, seat: Build, plan: Plan) -> str:
        actor = seat.owner_id
        _, why, cost = self._bonus(seat, plan)
        hero = self.state.hero(actor)
        if not hero or hero.health <= cost:
            raise ValueError("Too exhausted. Use the exit.")
        detail = (
            f"{why} vs {plan.dc + self.state.level.target}"
            if plan.skill
            else (
                "Pursuit spends 1 steam and stops you (party −2 HP)"
                if self._chase()
                else "Clear exit"
            )
        )
        return f"{plan.label} · {detail.replace('(spent)', '(will spend)')}"

    def can_respond(self, move: str) -> bool:
        """Only the wheel is bound. The Engine can still call for tickets."""
        if self.state.ending:
            return False
        if move == "pursue":
            return self.steam > 0 and self._condition != "immobilize"
        return move == "speak"

    def _chase(self) -> bool:
        return self.can_respond("pursue")

    def confirm(self, guild: int, actor: int, ticket: Preview) -> str:
        seat = self._seat(guild, actor)
        if (
            ticket is not self._pending
            or ticket.revision != self.revision
            or ticket.summary != self._summary(seat, ticket.plan)
            or monotonic() >= ticket.expires
            or self._plans(seat).get(ticket.plan.op) != ticket.plan
        ):
            raise ValueError("Expired or replaced. Preview again.")
        plan = ticket.plan
        bonus, why, cost = self._bonus(seat, plan)
        state = deepcopy(self.state)
        hero = state.hero(actor)
        if not hero or hero.health <= cost:
            raise ValueError("Too exhausted.")
        chase = plan.op == "escape" and self._chase()
        onward = _next(state.turn)
        if plan.skill:
            hero.perks[f"roll_{plan.skill}"] = (
                bonus - hero.hero_class.skills[plan.skill]
            )
            win = {
                "distract": "Distracted for one action.",
                "immobilize": "Wheel locked for one action.",
                "vent": "The boiler empties.",
            }[plan.op]
            choice = Option(
                plan.op,
                plan.label,
                "🎲",
                Outcome(win, onward),
                Check(plan.skill, plan.dc),
                Outcome("The Engine resists.", onward),
            )
        else:
            choice = Option(
                plan.op,
                plan.label,
                "🚪",
                Outcome(
                    "Pursuit blocks you. −1 steam." if chase else "Everyone escapes.",
                    onward if chase else "free",
                    hurt=2 if chase else 0,
                ),
            )
        scene = replace(self.story.scenes[state.scene], options=(choice,))
        story = replace(self.story, scenes={**self.story.scenes, state.scene: scene})
        rules.choose(story, state, actor, plan.op)
        row: dict[str, Any] = dict(
            turn=state.turn, scene=state.scene, choices={str(actor): plan.op}
        )
        dice = deepcopy(self._dice)
        rules.resolve(story, state, dice)
        original = self.state.hero(actor)
        if original:
            hero.perks = dict(original.perks)
        hero.health -= cost
        roll = next((e for e in state.events if e["kind"] == "roll"), None)
        result = next(e for e in state.events if e["kind"] == "text")
        outcome = result["text"]
        if chase:
            outcome += " Party −2 HP each (minimum 1)."
        if roll:
            roll.pop("agreed_odds", None)
            roll.pop("actual_odds", None)
            roll["skill_bonus"] = modifier(seat.points[plan.skill])
            roll["team_bonus"] = (
                4 if plan.op == "immobilize" and self._condition == "distract" else 0
            )
            roll["power_bonus"] = bonus - roll["skill_bonus"] - roll["team_bonus"]
            if roll["power_bonus"]:
                # Generic journal readers show a single bonus when they
                # cannot render the full breakdown in the text event.
                roll["allocation_bonus"] = roll.pop("skill_bonus")
            outcome += (
                f" d20 {roll['die']} + {roll['bonus']} vs {roll['target']} ({why})."
            )
        if self._condition == "immobilize" and not state.ending:
            outcome += " Wheel freed."
        if plan.op == "distract":
            self._heard = True
            outcome += " It knows that call now."
        if plan.op == "immobilize" and self._lift(seat):
            self._used.add(actor)
        if roll and "overload" in seat.powers:
            self._charges[actor] = self._charges.get(actor, 0) + 1
        if plan.op == "vent" and roll and roll["won"]:
            self.steam = 0
        self._condition = (
            plan.op
            if plan.op in ("distract", "immobilize")
            and roll
            and roll["won"]
            and not state.ending
            else ""
        )
        self._helper = self.revision % 2 + 1
        if self._condition == "immobilize":
            self.chain = False
            if self.can_respond("speak"):
                outcome += " It calls for tickets."
        if chase:
            self.steam -= 1
        self.state, self._dice, self._pending = state, dice, None
        if state.ending:
            outcome += " " + story.scenes[state.scene].title + "."
        else:
            intent = "Will pursue" if self._chase() else "Cannot pursue"
            outcome += (
                f" {intent} · steam {self.steam}. P{self.revision % 2 + 1}: "
                + "/".join(self._plans(self._seats[self.revision % 2]))
            )
        state.events.remove(result)
        state.events.append(dict(kind="text", text=outcome))
        row["events"] = state.events
        self._journal.append(deepcopy(row))
        return outcome

    def journal(self, guild: int, actor: int) -> list[dict[str, Any]]:
        if _positive(guild) != self.guild or _positive(actor) not in [
            b.owner_id for b in self._seats
        ]:
            raise PermissionError("Party only.")
        return deepcopy(self._journal)

    def save(self) -> str:
        """Trusted host only. Replay never imports health, effects or raw player prose."""
        return json.dumps(
            dict(
                v=1,
                guild=self.guild,
                settings=self._settings,
                seats=[
                    [
                        b.owner_id,
                        b.revision.character_id,
                        b.revision.number,
                        b.revision.concept.hero,
                        b.powers,
                        dict(b.points),
                    ]
                    for b in self._seats
                ],
                journal=hashlib.sha256(
                    json.dumps(self._journal, sort_keys=True).encode()
                ).hexdigest(),
                actions=[next(iter(r["choices"].values())) for r in self._journal],
            ),
            sort_keys=True,
        )

    @classmethod
    def restore(cls, guild: int, seats: tuple[Build, Build], raw: str) -> Encounter:
        if not isinstance(raw, str) or len(raw) > 2048:
            raise ValueError("Invalid receipt.")
        try:
            data = json.loads(raw, object_pairs_hook=_unique)
        except RecursionError as exc:
            raise ValueError("Invalid receipt.") from exc
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("actions"), list)
            or len(data["actions"]) > _LIMIT
            or not isinstance(data.get("settings"), dict)
            or data["settings"].keys() != {"chain", "steam", "seed", "level"}
        ):
            raise ValueError("Invalid replay.")
        game = cls(guild, seats, **data["settings"])
        for op in data["actions"]:
            if not isinstance(op, str):
                raise ValueError("Invalid replay.")
            game.confirm(guild, game.actor, game.quick(guild, game.actor, op))
        if game.save() != json.dumps(data, sort_keys=True):
            raise ValueError("Different seats or unsupported save.")
        return game
