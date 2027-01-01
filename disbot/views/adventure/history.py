"""Private journal pages built from completed turns, oldest first."""

from __future__ import annotations

from typing import Any

from services.adventure_service import ACTIVE, FINISHED, PAUSED, Game
from views.adventure.render import event_text

_LIMIT = 900


def _chunks(title: str, body: str) -> list[str]:
    """Keep the turn on each page and prefer breaks between event lines."""
    header = title[:160] + "\n"
    room = _LIMIT - len(header)
    result = []
    while len(body) > room:
        end = body.rfind("\n", 0, room + 1)
        if end <= 0:
            end = body.rfind(" ", 0, room + 1)
        if end <= 0:
            end = room
        result.append(header + body[:end])
        body = body[end:].lstrip()
    if body or not result:
        result.append(header + body)
    return result


def pages(game: Game, turns: list[dict[str, Any]]) -> list[str]:
    """Use only the visited scenes and their public results.

    The party's inventory today cannot tell us which options were visible
    then. Show votes from the result, never raw choices or unopened routes.
    """
    story = game.story
    if story is None:
        return ["This story is no longer available."]
    result = []
    previous = None
    fight_round = 0
    for row in turns:
        if game.state and row["turn"] >= game.state.turn:
            continue  # The party advanced after the membership check.
        scene = story.scenes.get(row["scene"])
        if scene and scene.ending:
            scene = None  # Updated story, never reveal another ending.
        header = f"### Turn {row['turn']}"
        lines = []
        if scene:
            header += f" · {scene.title}"
            if scene.fight:
                fight_round = fight_round + 1 if previous == scene.key else 1
                header += f" · Round {fight_round}"
            if not scene.fight or previous != scene.key:
                lines.append(scene.text)
        previous = row["scene"]
        events = row["events"]
        try:
            summary = event_text(events, story, row.get("told") or "")
        except (KeyError, AttributeError, TypeError):
            # A story update may have removed an old item or enemy.
            summary = ""
        lines.append(summary or "The details of this turn are unavailable.")
        if any(e.get("automatic") and e["kind"] == "move" for e in events):
            lines.append("Auto-defend means no move was chosen before time ran out.")
        result.extend(_chunks(header, "\n\n".join(lines)))

    final = game.scene
    if (
        game.status == FINISHED
        and final
        and final.ending
        and final.ending.key == game.ending
    ):
        result.extend(_chunks(f"### Ending · {final.ending.title}", final.text))
    return result or ["Your first turn will appear here once it ends."]


def guidance(game: Game, user_id: int) -> str:
    """Explain this snapshot without sharing pending choices."""
    state, scene = game.state, game.scene
    if not state or not scene:
        return ""
    if game.status == PAUSED:
        return "Paused. Press **Go on** on the game message to resume."
    if game.status != ACTIVE:
        return ""
    if user_id in state.choices:
        action = "Your choice is in. You can change it until the turn ends."
    elif state.foe:
        hero = state.hero(user_id)
        if not hero or not hero.is_standing:
            return "You're knocked out. You'll get up after this fight."
        action = "Pick a move. If only others act, you automatically Defend."
    elif scene.together:
        action = (
            "Pick a task. Split up to cover more tasks. Only chosen tasks are tried."
        )
    else:
        action = "Vote for a plan. The most votes win. Ties are settled at random."
    return f"**Now · {scene.title}**\n{action} If nobody acts, the game pauses."
