"""Offline character workshop. Never imported by the live game.

The caller supplies trusted Discord identity, a private roster and game records.
Only the existing hero key crosses into combat. Proposed abilities and allocation
describe intent for review and confer no powers, training or rewards.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING

from services.adventure.heroes import HEROES, SKILLS

if TYPE_CHECKING:
    from services.adventure_service import Game


def _text(value: str, limit: int) -> None:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"Provide between 1 and {limit} characters.")


def _positive(value: int) -> int:
    if type(value) is not int or value < 1:
        raise ValueError("Expected a positive whole number.")
    return value


def _unique(items: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate roster field.")
    return result


@dataclass(frozen=True, repr=False)
class Ability:
    proposal: str
    limitation: str

    def __post_init__(self) -> None:
        _text(self.proposal, 300)
        _text(self.limitation, 300)


@dataclass(frozen=True, repr=False)
class Concept:
    name: str
    hero: str
    reasoning: str
    allocation: Mapping[str, int]
    abilities: tuple[Ability, ...] = ()

    def __post_init__(self) -> None:
        _text(self.name, 60)
        _text(self.reasoning, 1200)
        if not isinstance(self.hero, str) or self.hero not in HEROES:
            raise ValueError("Choose an existing Adventure class for play.")
        if not isinstance(self.allocation, Mapping):
            raise ValueError("Expected an allocation by skill.")
        points = dict(self.allocation)
        if (
            points.keys() != SKILLS.keys()
            or any(type(n) is not int or n < 0 for n in points.values())
            or sum(points.values()) != 100
        ):
            raise ValueError("Share 100 whole points across the four skills.")
        abilities = tuple(self.abilities)
        if len(abilities) > 8 or any(not isinstance(a, Ability) for a in abilities):
            raise ValueError("Propose up to eight abilities with limitations.")
        object.__setattr__(self, "allocation", MappingProxyType(points))
        object.__setattr__(self, "abilities", abilities)


@dataclass(frozen=True)
class Revision:
    character_id: int
    number: int
    concept: Concept = field(repr=False)


@dataclass(frozen=True)
class Memory:
    adventure_id: int
    story: str
    ending: str
    revision: Revision


class Roster:
    """One member in one guild. Keep draft edits separate from pinned play."""

    def __init__(self, guild_id: int, owner_id: int) -> None:
        self._guild = _positive(guild_id)
        self._owner = _positive(owner_id)
        self._drafts: dict[int, Revision] = {}
        self._approved: dict[int, Revision] = {}
        self._seats: dict[int, Revision] = {}
        self._history: dict[int, Memory] = {}

    def _authorize(self, guild_id: int, actor: int) -> None:
        if (_positive(guild_id), _positive(actor)) != (self._guild, self._owner):
            raise PermissionError("This roster is private.")

    def propose(
        self,
        guild_id: int,
        actor: int,
        character_id: int,
        concept: Concept,
        *,
        seen: int,
    ) -> Revision:
        self._authorize(guild_id, actor)
        previous = self._drafts.get(_positive(character_id))
        if not isinstance(concept, Concept):
            raise ValueError("A validated concept is required.")
        if type(seen) is not int or seen != (previous.number if previous else 0):
            raise ValueError("Review the latest draft first.")
        draft = Revision(character_id, seen + 1, concept)
        self._drafts[character_id] = draft
        return draft

    def confirm(self, guild_id: int, actor: int, draft: Revision) -> None:
        self._authorize(guild_id, actor)
        if self._drafts.get(_positive(draft.character_id)) is not draft:
            raise ValueError("Review the latest draft first.")
        self._approved[draft.character_id] = draft

    def current(
        self, guild_id: int, actor: int, character_id: int, *, draft: bool = False
    ) -> Revision | None:
        self._authorize(guild_id, actor)
        versions = self._drafts if draft else self._approved
        return versions.get(_positive(character_id))

    def select(self, game: Game, actor: int, approved: Revision) -> tuple[int, str]:
        """Supply one existing rules.begin seat while the lobby is open."""
        self._authorize(game.guild_id, actor)
        game_id = _positive(game.id)
        player = game.player(actor)
        if (
            game.status != "lobby"
            or not player
            or _positive(player.user_id) != actor
            or game_id in self._history
        ):
            raise ValueError("Join an open lobby first.")
        pinned = self._seats.get(game_id)
        if pinned is not None and pinned is not approved:
            raise ValueError("A different revision is already pinned to this seat.")
        if (
            pinned is None
            and self._approved.get(_positive(approved.character_id)) is not approved
        ):
            raise ValueError("Select a confirmed revision.")
        if player.hero != approved.concept.hero:
            raise ValueError("The lobby class differs from the character.")
        self._seats[game_id] = approved
        return actor, approved.concept.hero

    def remember(self, game: Game, actor: int) -> Memory:
        self._authorize(game.guild_id, actor)
        pinned = self._seats.get(_positive(game.id))
        state = game.state
        hero = state.hero(actor) if state else None
        player = game.player(actor)
        scene = game.scene
        if (
            not pinned
            or game.status != "finished"
            or not state
            or not player
            or not hero
            or _positive(player.user_id) != actor
            or _positive(hero.user_id) != actor
            or hero.is_gone
            or hero.kind != pinned.concept.hero
            or player.hero != hero.kind
            or state.story != game.story_key
            or not state.ending
            or state.ending != game.ending
            or not scene
            or not scene.ending
            or scene.ending.key != state.ending
        ):
            raise ValueError("A matching completed adventure is required.")
        memory = Memory(game.id, state.story, state.ending, pinned)
        if self._history.setdefault(game.id, memory) != memory:
            raise ValueError("The recorded ending differs.")
        return self._history[game.id]

    def history(
        self, guild_id: int, actor: int, character_id: int
    ) -> tuple[Memory, ...]:
        self._authorize(guild_id, actor)
        _positive(character_id)
        return tuple(
            m for m in self._history.values() if m.revision.character_id == character_id
        )

    def to_json(self, guild_id: int, actor: int) -> str:
        """Private, trusted storage only. Never accept user-supplied saves."""
        self._authorize(guild_id, actor)
        revisions = {
            (r.character_id, r.number): r
            for group in (self._drafts, self._approved, self._seats)
            for r in group.values()
        }
        rows = []
        for (key, number), revision in sorted(revisions.items()):
            c = revision.concept
            rows.append(
                [
                    key,
                    number,
                    self._approved.get(key) is revision,
                    c.name,
                    c.hero,
                    c.reasoning,
                    dict(c.allocation),
                    [asdict(a) for a in c.abilities],
                ]
            )
        return json.dumps(
            {
                "version": 1,
                "guild": guild_id,
                "owner": actor,
                "revisions": rows,
                "seats": [
                    [k, r.character_id, r.number] for k, r in self._seats.items()
                ],
                "history": [
                    [m.adventure_id, m.story, m.ending] for m in self._history.values()
                ],
            }
        )

    @classmethod
    def from_json(cls, guild_id: int, actor: int, raw: str) -> Roster:
        """Restore only the expected owner and schema, checking every reference."""
        data = json.loads(raw, object_pairs_hook=_unique)
        roster = cls(guild_id, actor)
        try:
            roster._authorize(data["guild"], data["owner"])
            revisions = {}
            for key, n, approved, name, hero, reason, points, abilities in data[
                "revisions"
            ]:
                concept = Concept(
                    name, hero, reason, points, tuple(Ability(**a) for a in abilities)
                )
                rev = Revision(_positive(key), _positive(n), concept)
                revisions[key, n] = roster._drafts[key] = rev
                if approved:
                    roster._approved[key] = rev
            for game, key, n in data["seats"]:
                if _positive(n) > roster._approved[_positive(key)].number:
                    raise ValueError("An unconfirmed draft cannot play.")
                roster._seats[_positive(game)] = revisions[key, n]
            for game, story, ending in data["history"]:
                _text(story, 200)
                _text(ending, 200)
                roster._history[game] = Memory(
                    game, story, ending, roster._seats[_positive(game)]
                )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Invalid roster.") from exc
        # Round-tripping catches duplicates, unknown fields, wrong scalar types
        # (including boolean IDs) and noncanonical revision order.
        if json.dumps(data, sort_keys=True) != json.dumps(
            json.loads(roster.to_json(guild_id, actor)), sort_keys=True
        ):
            raise ValueError("Invalid or unsupported roster.")
        return roster
