"""How an adventure looks: a stored game goes in, an embed and buttons come out.

No state and no I/O, so any message can be painted again at any time. Every
button carries the adventure and the turn it belongs to in its ``custom_id``;
the interaction router brings the press back, also after a restart.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

import discord

from core.runtime.persistent_views import PersistentView
from services.adventure import rules
from services.adventure.heroes import HEROES, SKILLS, SPECIALS
from services.adventure.state import Adventure, Foe, Hero
from services.adventure.story import Enemy, Option, Story, Task, Together
from services.adventure_service import (
    ACTIVE,
    CANCELLED,
    FINISHED,
    LOBBY,
    PAUSED,
    Deeds,
    Game,
)
from services.fights import engine, words
from services.fights.moves import KINDS, LABELS, statuses
from utils.skill_trees import FIGHT_EFFECTS, describe

ADVENTURE_EMOJI = "🏰"
ADVENTURE_COLOR = discord.Color.from_rgb(126, 87, 194)
FIGHT_COLOR = discord.Color.from_rgb(200, 60, 50)
DONE_COLOR = discord.Color.gold()
OVER_COLOR = discord.Color.dark_grey()
NO_PINGS = discord.AllowedMentions.none()

PREFIX = "adventure"
_BAR = 10
_TURN_ENDS = "-# This turn ends"
_WAITING = "Waiting for <@"


def custom_id(action: str, adventure_id: int, *parts: object) -> str:
    return ":".join([PREFIX, action, str(adventure_id), *map(str, parts)])


def relative(when: datetime) -> str:
    return f"<t:{int(when.timestamp())}:R>"


def _who(user_id: int) -> str:
    return f"<@{user_id}>"


def _all(user_ids: list[int]) -> str:
    names = [_who(uid) for uid in user_ids]
    return " and ".join(filter(None, [", ".join(names[:-1]), names[-1]]))


def _bar(now: int, most: int) -> str:
    full = round(_BAR * now / most) if most else 0
    return "▰" * max(full, 1 if now else 0) + "▱" * (_BAR - max(full, 1 if now else 0))


# ------------------------------------------------------------ what happened


def _chosen(event: dict[str, Any], _story: Story) -> str:
    tie = "🎲 A tie, so the dice chose. " if event["tie"] else ""
    if not event["users"]:
        return f"{tie}You chose **{event['label']}**."
    return f"{tie}{_all(event['users'])} chose **{event['label']}**."


def _mid_sentence(label: str) -> str:
    """An item's name after "the"."""
    return label.lower().removeprefix("the ")


def _roll(event: dict[str, Any], story: Story) -> str:
    emoji, skill = SKILLS[event["skill"]]
    helped = (
        f", helped by the {_mid_sentence(story.items[event['item']].label)}"
        if event["item"] in story.items
        else ""
    )
    low = event.get("low", 1)
    trained = f" (from {low} to 20)" if low > 1 else ""
    if event.get("other"):
        trained += (
            f" (not their thing: the lower of {event.get('first') or event['die']}"
        )
        trained += f" and {event['other']})"
    if event.get("first"):
        trained += f", a second try after {event['first']},"
    return (
        f"🎲 {_who(event['user'])} rolls {event['die']}{trained} + {event['bonus']} "
        f"({emoji} {skill}{helped}) = **{event['die'] + event['bonus']}**, needs "
        f"{event['target']}: {'✅ **it works!**' if event['won'] else '❌ **it fails.**'}"
    )


def _move(event: dict[str, Any], story: Story) -> str:
    enemy = story.enemies.get(event.get("enemy", ""))
    return words.tell(
        event,
        _who(event["user"]),
        f"the {enemy.name}" if enemy else "the enemy",
    )


def _big_hit(event: dict[str, Any], story: Story) -> str:
    name = story.enemies[event["enemy"]].name
    if not event["users"]:
        return f"✨ The big hit of the {name} hits **nobody!**"
    line = f"💥 The {name}'s big hit lands on {_all(event['users'])}: "
    line += f"**-{event['amount']}**."
    if event["down"]:
        line += f" Knocked out: {_all(event['down'])}!"
    return line


def _hit(event: dict[str, Any], story: Story) -> str:
    enemy = story.enemies[event["enemy"]]
    if event.get("how") == engine.BLOCKED:
        return f"💨 The {enemy.name} can't reach {_who(event['user'])}."
    if event.get("how") == engine.TOO_LATE:
        return f"🌀 {_who(event['user'])} sees the trick of the {enemy.name} coming."
    if event.get("how") == engine.THROUGH:
        return (
            f"🌀 The {enemy.name} tricks past the guard of {_who(event['user'])}: "
            f"**-{event['amount']}**"
            + (" and they are knocked out!" if event["down"] else ".")
        )
    end = " and is knocked out!" if event["down"] else "."
    if event.get("back"):
        end += f" They hit back for **{event['back']}**."
    return f"{enemy.emoji} The {enemy.name} hits {_who(event['user'])}: **-{event['amount']}**{end}"


def _item(story: Story, key: str) -> str:
    item = story.items[key]
    return f"{item.emoji} **{item.label}**"


def _enemy(event: dict[str, Any], story: Story) -> str:
    return story.enemies[event["enemy"]].name


# What the Dungeon Master put in between, by kind of menu entry.
_DETOURS = {"side": "🧭", "enemy": "⚔️", "find": "🎁"}

# One line per kind of event. A new event needs a line here; a test checks it.
EVENT_LINES: dict[str, Any] = {
    "chosen": _chosen,
    "detour": lambda e, _s: f"\n{_DETOURS.get(e['entry'], '🧭')} **{e['title']}**",
    "roll": _roll,
    "task": lambda e, _s: f"**{e['label']}**: {_all(e['users'])}",
    "told": lambda e, _s: f"-# {e['text']}",
    "undone": lambda e, _s: (
        f"🕳️ Some of you did the same, so {e['count']} "
        f"{'task was' if e['count'] == 1 else 'tasks were'} left undone."
    ),
    "opened": lambda e, s: f"💥 That works! The {_enemy(e, s)} is open now.",
    "regrows": lambda e, s: f"🌱 The {_enemy(e, s)} heals **{e['amount']}**.",
    "changes": lambda e, s: f"\n⚡ {s.enemies[e['enemy']].half.text}\n",
    "text": lambda e, _s: f"\n{e['text']}\n",
    "found": lambda e, s: f"🎒 You now have: {_item(s, e['item'])}",
    "lost": lambda e, s: f"🎒 Used: {_item(s, e['item'])}",
    "hurt_all": lambda e, _s: f"💔 Everybody loses {e['amount']} health.",
    "healed_all": lambda e, _s: f"💚 Everybody gets up to {e['amount']} health back.",
    "weakened": lambda e, s: f"{_item(s, e['item'])} makes the enemy weaker!",
    "move": _move,
    "tripped": lambda e, s: f"🪢 The {_enemy(e, s)} falls and loses its turn.",
    "wind_up": lambda e, s: f"⚠️ The {_enemy(e, s)} prepares a big hit.",
    "guards": lambda e, s: f"🛡️ The {_enemy(e, s)} raises its guard.",
    "blocked": lambda e, s: f"🛡️ The {_enemy(e, s)} hits nobody.",
    "poison": lambda e, s: f"☠️ Poison takes **{e['amount']}** from the {_enemy(e, s)}.",
    "hit": _hit,
    "big_hit": _big_hit,
    "beaten": lambda e, s: f"🏆 **The {_enemy(e, s)} is beaten!**",
    "defeated": lambda e, s: f"🌑 **The {_enemy(e, s)} is too strong.**",
}


# What the written story says; the AI's own words take the place of these.
_WRITTEN = frozenset({"text", "told"})


def event_text(events: list[dict[str, Any]], story: Story, told: str = "") -> str:
    """What happened in the last turn; *told* is that in the words of the AI.

    The rolls, the damage and the items are always the game's own lines.
    """
    lines = [f"📜 {told}\n"] if told else []
    for event in events:
        if told and event["kind"] in _WRITTEN:
            continue
        line = EVENT_LINES.get(event["kind"])
        if line is not None:
            lines.append(line(event, story))
    return "\n".join(lines).strip()


# ------------------------------------------------------------------ the lobby


def setup_text(game: Game) -> str:
    level, pace = game.level, game.pace
    return (
        f"{level.emoji} {level.label} · {pace.emoji} {pace.label} ({pace.description})"
    )


def hero_line(key: str) -> str:
    hero = HEROES[key]
    top = max(hero.skills.values())
    best = [name for name, points in hero.skills.items() if points == top]
    # Equally good at everything: one skill in front would tell the wrong thing.
    emoji, label = SKILLS[best[0]] if len(best) == 1 else ("⚖️", "All-round")
    special = SPECIALS[hero.special]
    return (
        f"{hero.emoji} **{hero.label}** · {emoji} {label} · {hero.description}\n"
        f"-# {special.emoji} {special.label}: {special.description}"
    )


def lobby_embed(game: Game) -> discord.Embed:
    story = game.story
    title = f"{story.emoji} {story.title}" if story else "An adventure"
    if game.status == LOBBY and story is not None:
        lines = [story.teaser, "", setup_text(game), f"⏱️ {story.minutes}", ""]
        lines += [hero_line(key) for key in HEROES]
        lines += ["", f"**The party ({len(game.party)} of {rules.MAX_PARTY})**"]
        lines += [
            f"{HEROES[p.hero].emoji} {_who(p.user_id)}, {HEROES[p.hero].label}"
            for p in game.party
        ] or ["Nobody yet. Pick a hero below!"]
        lines += [
            "",
            f"{_who(game.host_id)} begins the story. You can also play alone.",
        ]
        return discord.Embed(
            title=title,
            description="\n".join(lines),
            color=ADVENTURE_COLOR,
        )
    party = _all([p.user_id for p in game.party]) if game.party else "Nobody"
    where = f" in <#{game.thread_id}>" if game.thread_id else " below"
    if game.status == FINISHED and story is not None:
        ending = story.endings.get(game.ending or "")
        text = f"{party} finished this story{where}."
        if ending is not None:
            text += f"\n\n{ending.emoji} **{ending.title}**"
        color = DONE_COLOR
    elif game.status == CANCELLED:
        text, color = f"This adventure stopped. {game.note}", OVER_COLOR
    else:
        verb = "is" if len(game.party) == 1 else "are"
        text, color = f"{party} {verb} playing{where}.", ADVENTURE_COLOR
    return discord.Embed(title=title, description=text, color=color)


# ------------------------------------------------------------------- the turn


def _party_lines(story: Story, state: Adventure) -> list[str]:
    lines = []
    for hero in state.party:
        kind = hero.hero_class
        line = f"{kind.emoji} {_who(hero.user_id)} ❤️ {hero.health}/{hero.most}"
        if state.foe is not None:
            special = SPECIALS[kind.special]
            if not hero.is_standing:
                line += " · knocked out"
            elif hero.rest:
                line += f" · {special.emoji} {_name(hero)} in {hero.rest}"
            else:
                line += f" · {special.emoji} {_name(hero)} ready"
            if hero.status:
                line += f" · {statuses(hero.status)}"
        line += _choice_text(story, state, hero)
        lines.append(line)
    return lines


def _name(hero: Hero) -> str:
    """The own move, or all special moves together: they rest together."""
    return "special moves" if hero.moves else SPECIALS[hero.hero_class.special].label


def _choice_text(story: Story, state: Adventure, hero: Hero) -> str:
    choice = state.choices.get(hero.user_id)
    if choice is None:
        return ""
    if state.foe is not None:
        if choice == rules.SPECIAL:
            return f" · ✅ {SPECIALS[hero.hero_class.special].label}"
        return f" · ✅ {(LABELS.get(choice) or SPECIALS[choice]).label}"
    option = story.scenes[state.scene].option(choice)
    return f" · ✅ {option.label}" if option else ""


def _option_line(state: Adventure, option: Option | Task) -> str:
    line = f"{option.emoji} **{option.label}**"
    if isinstance(option, Task):
        emoji, skill = SKILLS[option.check.skill]
        hero, chance = rules.best_for(state, option)
        return f"{line} · {emoji} {skill}, {hero.hero_class.emoji} {chance}%"
    if option.check is None:
        return line
    emoji, skill = SKILLS[option.check.skill]
    return f"{line} · {emoji} {skill}, {rules.chance(state, option)}%"


def _together_line(state: Adventure, both: Together) -> str:
    size = min(len(state.party), len(both.tasks))
    if size == 1:
        return "🤝 **Take the task that suits you.**"
    line = "🤝 **Everybody takes a different task.** "
    line += "One of them may go wrong. " if rules.slips(size) else ""
    return (
        f"{line}Each one that goes wrong costs all of you {both.hurt} health.\n"
        "-# The chance is for the hero who is best at it. Who is not good at "
        "something rolls twice and keeps the lower one."
    )


def turn_embed(game: Game, deeds: Mapping[int, Deeds] | None = None) -> discord.Embed:
    """The newest message of an adventure that has begun."""
    story, state, scene = game.story, game.state, game.scene
    if story is None or state is None or scene is None or not game.can_go_on:
        return discord.Embed(
            title=f"{ADVENTURE_EMOJI} Adventure",
            description=(
                f"This adventure stopped. {game.note}".strip()
                if game.status == CANCELLED
                else "This story was changed, so this adventure can't go on."
            ),
            color=OVER_COLOR,
        )
    parts = []
    happened = event_text(state.events, story, game.told)
    if happened:
        parts += [happened, "━━━━━━━━━━━━"]
    is_first_round = state.foe is None or state.foe.round == 1
    if is_first_round:
        parts += [f"### {scene.title}", scene.text, ""]
    color = ADVENTURE_COLOR
    if game.status == FINISHED:
        parts += _ending_lines(game, story, deeds or {})
        color = DONE_COLOR
    else:
        if state.foe is not None:
            color = FIGHT_COLOR
            enemy = story.enemies[state.foe.key]
            parts.append(
                f"{enemy.emoji} **{enemy.name}** "
                f"{_bar(state.foe.health, state.foe.most)} "
                f"{state.foe.health}/{state.foe.most}",
            )
            parts += _sides(enemy, state.foe)
            if state.foe.status:
                parts.append(statuses(state.foe.status))
            if state.foe.winding_up:
                parts.append(
                    f"⚠️ {_wind_up(enemy, state.foe)} **A big hit on everybody is coming!** "
                    "Defend stops it.",
                )
            elif state.foe.guarding:
                parts.append("🛡️ **It raises its guard.** Only a Trick gets past.")
            parts.append("")
        elif game.status == ACTIVE:
            if scene.together is not None:
                parts.append(_together_line(state, scene.together))
            parts += [_option_line(state, o) for o in rules.options(story, state)]
            parts.append("")
        parts += _party_lines(story, state)
        if state.items:
            parts.append("🎒 " + " · ".join(_plain_item(story, i) for i in state.items))
        parts += _status_lines(game, state)
    embed = discord.Embed(
        title=f"{story.emoji} {story.title}",
        description="\n".join(parts),
        color=OVER_COLOR if game.status in (CANCELLED, PAUSED) else color,
    )
    if game.status == ACTIVE and scene.options and len(state.party) > 1:
        embed.set_footer(
            text="Most votes win. The chance is for when you all choose it.",
        )
    return embed


def _plain_item(story: Story, key: str) -> str:
    item = story.items[key]
    return f"{item.emoji} {item.label}"


def _wind_up(enemy: Enemy, foe: Foe) -> str:
    return enemy.half.wind_up if foe.changed and enemy.half else enemy.wind_up


def _sides(enemy: Enemy, foe: Foe) -> list[str]:
    """What an enemy is weak and strong against, and what it can do."""
    weak, strong = rules.sides(enemy, foe)
    found = [
        f"{word} against {KINDS[kind][0]} {KINDS[kind][1]}"
        for word, kind in (("weak", weak), ("strong", strong))
        if kind
    ]
    lines = [f"-# {' · '.join(found).capitalize()}"] if found else []
    can = [
        text
        for has, text in (
            (enemy.heals, "🌱 It heals every round"),
            (enemy.scales, "🐲 Its scales stop a part of every hit"),
        )
        if has
    ]
    if can and foe.open:
        lines.append(
            f"💥 **It is open** for {foe.open} more "
            f"{'round' if foe.open == 1 else 'rounds'}: hit it hard!",
        )
    elif can:
        lines.append(
            f"{'. '.join(can)}. **Hit its weak side, poison it or trip it** to "
            "stop that.",
        )
    return lines


def _status_lines(game: Game, state: Adventure) -> list[str]:
    if game.status == PAUSED:
        return ["", "⏸️ **Paused.** Nobody chose anything, so the story waits for you."]
    if game.status == CANCELLED:
        return ["", f"🛑 **This adventure stopped.** {game.note}"]
    waiting = state.waiting_for
    lines = [""]
    if waiting and len(state.party) > 1:
        hint = (
            " You can change your choice until the turn ends." if state.choices else ""
        )
        lines.append(f"Waiting for {_all([hero.user_id for hero in waiting])}.{hint}")
    if game.deadline is not None:
        choice = "you choose" if len(state.party) == 1 else "everyone has chosen"
        lines.append(f"{_TURN_ENDS} {relative(game.deadline)}, or when {choice}.")
    return lines


def turned_page(page: discord.Embed) -> discord.Embed:
    """An older page without what is only true while its turn is going on."""
    page = page.copy()
    lines = (page.description or "").split("\n")
    page.description = "\n".join(
        line for line in lines if not line.startswith((_TURN_ENDS, _WAITING))
    ).rstrip()
    page.remove_footer()
    return page


def _ending_lines(
    game: Game,
    story: Story,
    deeds: Mapping[int, Deeds],
) -> list[str]:
    ending = story.endings.get(game.ending or "")
    lines = []
    if ending is not None:
        lines += [f"{ending.emoji} **The end: {ending.title}**", ""]
    for player in game.party:
        done = deeds.get(player.user_id, Deeds())
        did = [
            f"{done.rolls_won} {'roll' if done.rolls_won == 1 else 'rolls'} won",
            f"{done.damage} damage",
        ]
        lines.append(
            f"{HEROES[player.hero].emoji} {_who(player.user_id)} · {' · '.join(did)}",
        )
    lines += ["", f"-# This story has {len(story.endings)} endings."]
    return lines


# ----------------------------------------------------------------- the buttons


class AdventureButtons(PersistentView):
    """Buttons that are only ids: the router handles the press (see the cog)."""

    SUBSYSTEM = "adventure"
    STANDARD_NAV = False  # a public message, for everybody in the party

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return True  # the service knows who plays

    def button(
        self,
        custom_id: str,
        label: str,
        emoji: str,
        style: discord.ButtonStyle = discord.ButtonStyle.primary,
        row: int = 0,
    ) -> None:
        self.add_item(
            discord.ui.Button(
                label=label,
                emoji=emoji,
                style=style,
                custom_id=custom_id,
                row=row,
            ),
        )


def lobby_buttons(game: Game) -> AdventureButtons | None:
    if game.status != LOBBY:
        return None
    view = AdventureButtons()
    for hero in HEROES.values():
        view.button(
            custom_id("hero", game.id, hero.key),
            hero.label,
            hero.emoji,
        )
    view.button(
        custom_id("begin", game.id),
        "Begin",
        "▶️",
        discord.ButtonStyle.success,
        row=1,
    )
    _more(view, game)
    return view


def _more(view: AdventureButtons, game: Game) -> None:
    view.button(
        custom_id("more", game.id),
        "More",
        "⚙️",
        discord.ButtonStyle.secondary,
        row=1,
    )


def turn_buttons(game: Game, *, can_type: bool = False) -> AdventureButtons | None:
    """What the party can press; *can_type* adds the box for own words."""
    story, state = game.story, game.state
    view = AdventureButtons()
    if game.status == FINISHED:
        view.button(
            custom_id("again", game.id),
            "Play again",
            "🔁",
            discord.ButtonStyle.success,
        )
        return view
    if game.status == PAUSED:
        view.button(
            custom_id("resume", game.id),
            "Go on",
            "▶️",
            discord.ButtonStyle.success,
        )
        _more(view, game)
        return view
    if story is None or state is None or game.status != ACTIVE or not game.can_go_on:
        return None
    if state.foe is not None:
        for key, move in LABELS.items():
            view.button(
                custom_id("pick", game.id, state.turn, key),
                move.label,
                move.emoji,
                (
                    discord.ButtonStyle.danger
                    if key == rules.ATTACK
                    else discord.ButtonStyle.primary
                ),
            )
    else:
        for option in rules.options(story, state):
            view.button(
                custom_id("pick", game.id, state.turn, option.key),
                option.label,
                option.emoji,
            )
    if can_type:
        view.button(
            custom_id("say", game.id, state.turn),
            "Say what you do",
            "💬",
            discord.ButtonStyle.secondary,
            row=1,
        )
    _more(view, game)
    return view


def fight_help() -> str:
    """The three moves everybody has, and what your hits are made of."""
    return "\n".join(
        f"{move.emoji} **{move.label}**: {move.description}."
        for key, move in LABELS.items()
        if key != rules.SPECIAL
    )


def sheet_embed(game: Game, user_id: int) -> discord.Embed:
    """A member's own hero, only for them."""
    player = game.player(user_id)
    if player is None:
        return discord.Embed(
            title=f"{ADVENTURE_EMOJI} This adventure",
            description="You are not in this adventure. Start your own with `!adventure`.",
            color=ADVENTURE_COLOR,
        )
    kind = HEROES[player.hero]
    hero = game.state.hero(user_id) if game.state else None
    skills = " · ".join(
        f"{emoji} {label} +{rules.skill_of(hero, key) if hero else kind.skills[key]}"
        for key, (emoji, label) in SKILLS.items()
    )
    trained = [
        f"{SKILLS[key][1]} {low} to 20"
        for key, low in (hero.lowest if hero else {}).items()
        if low > 1
    ]
    if hero and hero.spell:
        trained.append(f"special moves +{hero.spell}")
    if trained:
        skills += f"\n🎲 Your training helps: {', '.join(trained)}"
    learned = describe(
        {
            effect: amount
            for effect, amount in (hero.perks if hero else {}).items()
            if effect in FIGHT_EFFECTS and not effect.startswith("roll_")
        },
    )
    if learned:
        skills += f"\n🌳 Your skills: {learned}"
    special = SPECIALS[kind.special]
    return discord.Embed(
        title=f"{kind.emoji} You are the {kind.label}",
        description=(
            f"❤️ {hero.health if hero else kind.health} of "
            f"{hero.most if hero else kind.health} health\n"
            f"{skills}\n\n"
            + "\n".join(
                f"{m.emoji} **{m.label}**: {m.description}."
                for m in (special, *(SPECIALS[k] for k in (hero.moves if hero else [])))
            )
            + f"\n-# After a special move they rest for {rules.SPECIAL_REST} rounds.\n"
            f"{KINDS[kind.kind][0]} Your hits are {KINDS[kind.kind][1]}.\n\n"
            "A roll is a 20-sided die plus your skill. Everybody who chooses the same "
            f"adds {rules.HELP_BONUS}, and the right item adds {rules.ITEM_BONUS}.\n\n"
            + fight_help()
        ),
        color=ADVENTURE_COLOR,
    )


__all__ = [
    "ADVENTURE_COLOR",
    "ADVENTURE_EMOJI",
    "EVENT_LINES",
    "NO_PINGS",
    "PREFIX",
    "AdventureButtons",
    "custom_id",
    "event_text",
    "lobby_buttons",
    "lobby_embed",
    "sheet_embed",
    "turn_buttons",
    "turn_embed",
    "turned_page",
]
