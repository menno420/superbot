"""Refresh the registry tables. Run from the repository root with no keys."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "disbot"))
if __name__ == "__main__":
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    os.environ["DISCORD_BOT_TOKEN_PRODUCTION"] = "offline"

from services.adventure.bestiary import CREATURES  # noqa: E402
from services.adventure.heroes import HEROES, SKILL_STATS, SKILLS  # noqa: E402
from services.adventure.levels import LEVELS  # noqa: E402
from services.adventure.story import stories  # noqa: E402
from services.fights import moves  # noqa: E402
from utils import characters, skill_trees  # noqa: E402

MARKER = "<!-- registry tables -->"
DOCUMENT = ROOT / "docs/planning/adventure-catalogue.md"


def tables() -> str:
    """Render the checked-in catalogue from the same data the previews use."""
    rows = [
        "## Training",
        "",
        "| Stat | Trained by | Check | Other use |",
        "|---|---|---|---|",
    ]
    checks = {stat: SKILLS[key][1] for key, stat in SKILL_STATS.items()}
    for key, stat in characters.STATS.items():
        actions = ", ".join(
            a for a, shares in characters.TRAINS.items() if key in shares
        )
        rows.append(
            f"| {stat.label} | {actions} | {checks.get(key, '—')} | {stat.helps} |"
        )
    rows += [
        "",
        "## Hero classes",
        "",
        "| Class | HP | Power | Type | Special | "
        + " | ".join(s[1] for s in SKILLS.values())
        + " |",
        "|---|---:|---:|---|---|" + "---:|" * len(SKILLS),
    ]
    for h in HEROES.values():
        skills = " | ".join(str(h.skills[k]) for k in SKILLS)
        rows.append(
            f"| {h.label} | {h.health} | {h.power} | {h.kind} | {h.special} | {skills} |"
        )
    rows += [
        "",
        "## Skill tree contributions",
        "",
        "Maximum from all relevant ranks before equipment or combat caps.",
        "",
    ]
    limits = skill_trees.perks({k: s.most for k, s in skill_trees.SKILLS.items()})
    for key, description in skill_trees.FIGHT_EFFECTS.items():
        rows.append(f"- `{key}` {description.format(limits.get(key, 0))}")
    rows += [
        "",
        "## Combat actions",
        "",
        "| Action | Effect | Shared rest in rounds |",
        "|---|---|---:|",
    ]
    for move in [*moves.LABELS.values(), *moves.SPECIALS.values()]:
        cost = str(move.rest) if isinstance(move, moves.Special) else "—"
        rows.append(f"| {move.label} (`{move.key}`) | {move.description} | {cost} |")
    rows.extend(
        [
            "",
            "## Difficulty",
            "",
            "| Level | Target shift | HP factor | Damage shift | Extra hero factor |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for level in LEVELS.values():
        rows.append(
            f"| {level.label} | {level.target:+} | {level.health} | {level.damage:+} | {level.per_hero} |"
        )
    rows += ["", "## Story resources and enemies", ""]
    for story in stories().values():
        rows += [
            f"### {story.title}",
            "",
            "Items — "
            + ", ".join(
                f"{item.label} (`{item.key}`)" for item in story.items.values()
            ),
            "",
        ]
        for enemy in story.enemies.values():
            extra = ""
            if enemy.half:
                extra = f" At half HP weak to {enemy.half.weak or '—'}, strong against {enemy.half.strong or '—'}."
            rows.append(
                f"- {enemy.name} (`{enemy.key}`) · {enemy.health} HP · {enemy.damage} damage · weak to {enemy.weak or '—'} · strong against {enemy.strong or '—'} · heals {enemy.heals:.0%} · scales {enemy.scales:.0%}.{extra}"
            )
        rows.append("")
    rows += ["## Invented individuals", ""]
    for key, c in CREATURES.items():
        e = c.enemy
        rows += [
            f"### {e.name} (`{key}`)",
            "",
            f"{c.temperament.capitalize()} {c.species}, {c.variant}. {c.history} **Goal** — {c.motive}",
            "",
            f"{c.archetype.title()} checks · {e.health} HP · {e.damage} damage · weak to {e.weak or '—'} · strong against {e.strong or '—'} · heals {e.heals:.0%} · scales {e.scales:.0%} · steam {c.steam} · {', '.join(c.senses)} · immune to {', '.join(c.immune) or 'nothing listed'}.",
            "",
            f"**Warning** — {e.wind_up} **Counterplay** — {c.limitation}",
            "",
        ]
    return "\n".join(rows)


if __name__ == "__main__":
    intro, _ = DOCUMENT.read_text(encoding="utf-8").split(MARKER)
    DOCUMENT.write_text(intro + MARKER + "\n\n" + tables(), encoding="utf-8")
