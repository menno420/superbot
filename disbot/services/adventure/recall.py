"""What the party did before, read back from the journal and nothing else.

The storyteller and the Dungeon Master get these lines, so that they can refer back
to an earlier choice. Every line says only what the players saw: where they were,
what they picked, how it went and what they got. No members, no numbers.
"""

from __future__ import annotations

from typing import Any

from services.adventure.story import Story

MOST = 8  # turns, the latest ones


def _did(event: dict[str, Any], story: Story) -> str:
    kind = event.get("kind")
    if kind in ("chosen", "task"):
        return f"chose “{event.get('label', '')}”"
    if kind == "roll":
        return "it worked" if event.get("won") else "it failed"
    if kind in ("found", "lost"):
        item = story.items.get(event.get("item", ""))
        if item is None:
            return ""
        return f"{'got' if kind == 'found' else 'gave up'} {item.label}"
    if kind in ("beaten", "defeated"):
        enemy = story.enemies.get(event.get("enemy", ""))
        if enemy is None:
            return ""
        return f"{'beat' if kind == 'beaten' else 'lost to'} the {enemy.name}"
    if kind == "detour":
        return f"came upon “{event.get('title', '')}”"
    return ""


def so_far(story: Story, turns: list[dict[str, Any]], most: int = MOST) -> list[str]:
    """One line for each turn in which something happened that can come back."""
    lines = []
    for turn in turns:
        scene = story.scenes.get(turn.get("scene", ""))
        if scene is None:
            continue
        did = [_did(event, story) for event in turn.get("events", ())]
        did = [part for part in did if part]
        if did:
            lines.append(f"{scene.title}: {', '.join(did)}.")
    return lines[-most:] if most > 0 else []


__all__ = ["MOST", "so_far"]
