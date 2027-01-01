"""Find the right panel from plain words: "block a word", "see my XP".

Help lists features and Settings lists setting groups. Both ask a new owner to
know what the thing is called first; ``!help block a word`` answered "No command
or category found" (live test 2026-12-22).

This is a *search* over what the bot already declares, not a second list of its
features. Features come from :data:`utils.subsystem_registry.SUBSYSTEMS` and
settings from :func:`core.runtime.subsystem_schema.all_schemas`, so a new
feature is findable the day it is registered. :data:`TASKS` only adds the words
people use for a job when no feature is named after it, and says which panel does
that job. Every task has exactly one destination (see
:mod:`views.settings.destinations`), so Help, Settings and setup agree on it.

Matching is local, deterministic and offline: no AI, nothing stored, and the
words someone typed are never logged.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache

MAX_RESULTS = 5


@dataclass(frozen=True)
class Entry:
    """One thing a person can be taken to."""

    title: str
    destination: str
    subsystem: str  # whose visibility decides who may see it
    words: str = ""  # other ways to say it
    detail: str = ""  # one plain line shown under the title
    emoji: str = ""
    panel_permission: str = ""  # specific action inside a broader staff panel
    action: str = ""


def _task(
    title: str,
    destination: str,
    subsystem: str,
    words: str,
    detail: str = "",
    emoji: str = "",
    *,
    panel_permission: str = "",
    action: str = "",
) -> Entry:
    return Entry(
        title, destination, subsystem, words, detail, emoji, panel_permission, action
    )


#: Jobs by the words people use. One destination each; keep titles as "do this".
TASKS: tuple[Entry, ...] = (
    _task(
        "Guide: how the bot works",
        "member:guide",
        "help",
        "guide manual tutorial beginner getting started explain basics learn members handleiding uitleg gids beginnen hoe werkt",
        "How the bot works, step by step. Or use `/guide`.",
        "📖",
    ),
    _task(
        "Read the guide for owners and staff",
        "member:guide.staff",
        "moderation",
        "guide manual tutorial admin administrator moderator owner server beheerder eigenaar handleiding uitleg gids",
        "From the first set-up to when something does not work.",
        "🛡️",
    ),
    _task(
        "See handy commands",
        "member:guide.handy",
        "help",
        "cheat sheet cheatsheet useful commands list of commands shortcuts tips tricks hidden commands spiekbriefje handige commando commandos lijst",
        "Useful commands that Help does not list, with an example of each.",
        "⚡",
    ),
    _task(
        "Look something up in Bloons TD 6",
        "panel:btd6",
        "btd6",
        "bloons btd6 btd tower hero round paragon monkeys odyssey boss race",
        "Towers, heroes, rounds, live events and your own stats.",
        "🐵",
    ),
    _task(
        "Check channel permissions",
        "panel:channel",
        "channel",
        "channel info details check permissions access kanaal info rechten controleren kanaalrechten",
        "For a private report, type `!channelinfo #channel` with the channel mention or ID.",
        panel_permission="administrator",
    ),
    _task(
        "Rename a channel",
        "panel:channel",
        "channel",
        "rename channel change name kanaal hernoemen naam wijzigen",
        "Use `!rename <channel ID> <new-name>`. Check the ID first. This changes the name immediately.",
        panel_permission="administrator",
    ),
    _task(
        "Create a channel or category",
        "panel:channel",
        "channel",
        "create channel channels categories category make add categorie maken aanmaken kanalen",
        "Create Channel → Custom names. Add a new category or pick an existing one. New categories use server defaults.",
        panel_permission="administrator",
    ),
    _task(
        "Schedule an announcement",
        "panel:server_management",
        "server_management",
        "post announcement schedule scheduled posts aankondiging plaatsen",
        "Open Posts → New post to choose a channel and time.",
        "📣",
        panel_permission="administrator",
        action="schedule_post",
    ),
    # --- keeping the server tidy
    _task(
        "Block words",
        "config:blocked_words",
        "cleanup",
        "block ban forbid stop a word bad words blacklist profanity swear filter slur prohibited list",
        "Messages with these words are removed.",
        "🚫",
    ),
    _task(
        "Stop spam, invite links and mass pings",
        "panel:automod",
        "automod",
        "block stop spam flood invite links caps shouting pings mentions advertising automod",
        "Choose what is removed automatically.",
        "🧹",
    ),
    _task(
        "Protect against raids and brand-new accounts",
        "settings:security",
        "security",
        "raid protection attack new accounts age alt lockdown slowmode bots joining",
        "",
        "🛡️",
    ),
    _task(
        "Filter images",
        "settings:image_moderation",
        "image_moderation",
        "block nsfw images pictures photos scan porn",
        "",
        "🖼️",
    ),
    _task(
        "Warn, time out, kick or ban someone",
        "panel:moderation",
        "moderation",
        "warn mute timeout kick ban unban punish remove member moderate",
        "",
        "🔨",
    ),
    _task(
        "Choose who can moderate",
        "settings:moderation",
        "moderation",
        "moderator role mods staff who can warn ban kick permissions reason dm members why warnings limit",
        "",
        "🛡️",
    ),
    # --- logs
    _task(
        "See deleted and edited messages",
        "settings:logging",
        "logging",
        "where do deleted messages go log deleted edited messages message log channel record history",
        "Pick the log channel and turn on message logging.",
        "🗒️",
    ),
    _task(
        "Keep a log of joins, bans and role changes",
        "settings:logging",
        "logging",
        "log channel mod log audit who joined left banned kicked role changes server log",
        "",
        "📋",
    ),
    # --- people arriving, roles
    _task(
        "Create a role",
        "panel:role",
        "role",
        "createrole create role rol maken aanmaken",
        "Open Create to choose a name and review the new role.",
        "🗂️",
        panel_permission="manage_roles",
    ),
    _task(
        "Give a temporary role",
        "panel:role",
        "role",
        "temporary temp temprole grant expire duration hour minute",
        "Open Temp Roles to choose a member, role and duration.",
        "⏳",
        panel_permission="manage_roles",
    ),
    _task(
        "Assign a role to a member",
        "panel:role",
        "role",
        "manual assignment grant give",
        "Use Temp Roles for a limited grant. For a permanent manual grant, edit the member’s roles in Discord.",
        "🎭",
        panel_permission="manage_roles",
    ),
    _task(
        "Rename or delete a role",
        "panel:role",
        "role",
        "manage roles rename edit recolour delete role rol verwijderen hernoemen",
        "Open Manage to review the role. Deletion requires confirmation and cannot be undone.",
        "🗂️",
        panel_permission="manage_roles",
    ),
    _task(
        "Give a role when someone joins",
        "settings:welcome",
        "welcome",
        "auto role autorole new members newcomers join role entry role automatically everyone gets rollen bij binnenkomst",
        "Set “Entry role”.",
        "🎟️",
    ),
    _task(
        "Welcome new members",
        "settings:welcome",
        "welcome",
        "welcome greeting message join hello goodbye farewell leave card dm",
        "",
        "👋",
    ),
    _task(
        "Let members pick their own roles",
        "panel:role",
        "role",
        "self roles selfroles autorole auto role new role menu rolemenu colour color buttons dropdown make create choose games zelf rollen kiezen",
        "Preview buttons or a dropdown before posting.",
        "🎭",
        panel_permission="manage_roles",
        action="role_menu",
    ),
    _task(
        "React to a message for roles",
        "panel:role",
        "role",
        "reaction roles reactroles reactionroles emoji reactie rollen bericht",
        "Link emoji on a message to roles.",
        "💬",
        panel_permission="manage_roles",
        action="role_reaction",
    ),
    _task(
        "Give a role for a level or for time in the server",
        "panel:role",
        "role",
        "level role reward rank xp role days tenure automatic after months",
        "",
        "🏅",
    ),
    # --- help desk
    _task(
        "Let staff answer tickets",
        "config:help_desk",
        "ticket",
        "ticket staff support role help desk helpdesk who answers setup transcript modmail turn on",
        "Choose the staff role and post the button.",
        "🎫",
    ),
    _task(
        "Ask the staff for help",
        "panel:ticket",
        "ticket",
        "ask for support contact staff open a ticket report someone problem talk to mods private",
        "Open a private ticket.",
        "🎫",
    ),
    # --- giveaways
    _task(
        "Run a giveaway",
        "panel:proof_channel",
        "proof_channel",
        "start giveaway raffle prize draw winner contest requirements chances tickets",
        "Press Start a giveaway. You see it first, and choose who can enter.",
        "🎉",
        panel_permission="manage_channels",
    ),
    _task(
        "Change how giveaways work",
        "settings:proof_channel",
        "proof_channel",
        "giveaway settings turn off giveaways winners proof channel minutes",
        "",
        "🎉",
    ),
    # --- event sign-ups
    _task(
        "See who is joining an event",
        "panel:event_signup",
        "event_signup",
        "event sign up signup rsvp attendance who plays bloons social season team percent",
        "Press Bloons Social Season or Another event.",
        "📋",
        panel_permission="manage_channels",
    ),
    # --- xp, economy, games
    _task(
        "See my rank, level and XP",
        "panel:xp",
        "xp",
        "my xp level rank progress points how much experience",
        "",
        "⭐",
    ),
    _task(
        "Change how fast members earn XP",
        "config:xp",
        "xp",
        "xp rate speed settings level up message channel faster slower cooldown",
        "",
        "⚙️",
    ),
    _task(
        "See the leaderboard",
        "panel:leaderboard",
        "leaderboard",
        "top members ranking highest best most active richest",
        "",
        "🏆",
    ),
    _task(
        "Fishing",
        "panel:fishing",
        "fishing",
        "fishlog fishdex vissen vangsten",
        "Cast a line or open Fishdex to see your catches privately.",
        "🎣",
    ),
    _task(
        "Play a game",
        "panel:games",
        "games",
        "play games something fun bored minigame blackjack mining rps duel",
        "",
        "🎮",
    ),
    _task(
        "Earn and spend coins",
        "panel:economy",
        "economy",
        "money coins daily work job shop buy balance wallet currency pay",
        "",
        "🪙",
    ),
    _task(
        "See my items",
        "panel:inventory",
        "inventory",
        "my inventory items bag stuff things i own",
        "",
        "🎒",
    ),
    # --- me
    _task(
        "Choose my roles",
        "member:roles",
        "community",
        "pick get my roles give myself a role self role colour color change my role",
        "Where to pick roles in this server.",
        "🎭",
    ),
    _task(
        "Change my preferences",
        "member:preferences",
        "utility",
        "my superbot personal settings mijn persoonlijke instellingen voorkeuren privacy preferences opt out hide me leaderboard notifications profile privacy compact help",
        "Open My SuperBot privately, or use `/myprofile`.",
        "👤",
    ),
    _task(
        "See what is new",
        "member:news",
        "utility",
        "whats new news changelog updates improvements release notes nieuws wat is er nieuw verbeteringen",
        "Read it privately, or use `/whatsnew`. Admins choose a channel for it there.",
        "🆕",
    ),
    _task(
        "Make Help shorter for me",
        "member:help.home_look",
        "help",
        "help layout guided compact short simple look long smaller style my help",
        "Only changes what you see.",
        "👤",
    ),
    _task(
        "Change the background of my member card",
        "member:utility.card_background",
        "utility",
        "member card profile background picture image style look customise",
        "Only for you, only in this server.",
        "🖼️",
    ),
    _task(
        "Change the look of the rank card",
        "member:xp.rank_embed_style",
        "xp",
        "rank card picture image text compact style look",
        "Only changes what you see.",
        "👤",
    ),
    _task(
        "Thank someone",
        "panel:karma",
        "karma",
        "thanks thank karma reputation rep points helpful",
        "",
        "🙏",
    ),
    # --- fun
    _task(
        "Play an adventure",
        "panel:adventure",
        "adventure",
        "adventure story rpg dungeon dragons dnd dice quest coop party friends fight play together alone",
        "A story with choices, dice and fights, for one to four people.",
        "🏰",
    ),
    _task(
        "Play a quiz",
        "panel:quiz",
        "quiz",
        "quiz trivia questions play alone challenge friend duel pvp everybody knockout tournament knowledge norse mythology bloons limbus",
        "Play alone, challenge someone, or play with the whole channel.",
        "🧠",
    ),
    _task(
        "Choose the quiz topics and the time per question",
        "settings:quiz",
        "quiz",
        "quiz settings topics off time seconds per question who may start staff only",
        "",
        "🧠",
    ),
    _task(
        "Try the speech styles",
        "panel:uwulock",
        "uwulock",
        "talk like a pirate speak speech style styles gangster uwu pig latin uwulock speechlock accent funny voice translate",
        "Try a style, or see who has one.",
        "🏴‍☠️",
    ),
    _task(
        "Change how speech styles work",
        "settings:uwulock",
        "uwulock",
        "speech styles settings pirate gangster uwu pig latin turn on off default style strength minutes",
        "",
        "🏴‍☠️",
    ),
    _task(
        "Count swearing in a jar",
        "settings:swearjar",
        "swearjar",
        "swear jar swearing cursing count fine words",
        "",
        "🫙",
    ),
    _task(
        "Highlight popular messages",
        "config:starboard",
        "community",
        "starboard hall of fame star best messages pin favourites",
        "",
        "⭐",
    ),
    _task(
        "Show member counts in the channel list",
        "settings:counters",
        "counters",
        "member count counter voice channel number of members stats",
        "",
        "🔢",
    ),
    # --- the bot itself
    _task(
        "Choose where commands work",
        "hub:command_access",
        "settings",
        "limit commands to a channel only allow bot channel disable commands restrict where members can use",
        "",
        "🚪",
    ),
    _task(
        "Choose what the AI does in this channel",
        "hub:ai_here",
        "ai",
        "ai replies here this channel quiet stop answering only when mentioned mute bot chat",
        "Shows what applies here, and why.",
        "🤖",
    ),
    _task(
        "Let the AI look at pictures and GIFs",
        "hub:ai_pictures",
        "ai",
        "ai see images photos pictures gifs screenshots vision describe react",
        "Off until you turn it on.",
        "🖼️",
    ),
    _task(
        "Turn AI replies on or off",
        "hub:ai_server",
        "ai",
        "ai chat bot replies answers talk chatgpt artificial intelligence channel stop talking mode",
        "",
        "🤖",
    ),
    _task(
        "Change what Help shows",
        "config:help_appearance",
        "help",
        "help menu appearance hide rename category customise customize",
        "",
        "✏️",
    ),
    _task(
        "Change any setting",
        "hub:settings",
        "settings",
        "settings configure config options change customise customize manage",
        "",
        "⚙️",
    ),
)

_STOP = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "bot",
        "by",
        "can",
        "do",
        "does",
        "for",
        "from",
        "get",
        "go",
        "goes",
        "have",
        "how",
        "i",
        "in",
        "is",
        "it",
        "its",
        "let",
        "make",
        "me",
        "my",
        "of",
        "on",
        "or",
        "our",
        "people",
        "should",
        "so",
        "some",
        "someone",
        "something",
        "that",
        "the",
        "their",
        "them",
        "they",
        "this",
        "to",
        "turn",
        "use",
        "want",
        "we",
        "what",
        "when",
        "where",
        "which",
        "who",
        "will",
        "with",
        "you",
        "your",
        "see",
        "show",
        "server",
        "set",
        "up",
        "setup",
        "add",
        "change",
        "choose",
        "enable",
    ],
)

# Different words for one idea, folded together on both sides of the match.
_SAME: dict[str, str] = {
    alias: word
    for word, aliases in {
        "block": "ban forbid prohibit blacklist disallow prevent filter",
        "word": "phrase profanity slur",
        "swear": "curse cuss swearing cursing",
        "join": "arrive newcomer new",
        "ticket": "modmail helpdesk",
        "support": "help assist assistance",
        "giveaway": "raffle draw contest",
        "xp": "exp experience",
        "message": "msg post",
        "delete": "remove erase deleted removed",
        "picture": "image photo pic",
        "coin": "money cash currency",
        "colour": "color",
        "preference": "pref",
        "log": "audit record",
        "staff": "mod moderator admin team",
        "speech": "talk speak voice accent",
        "channel": "room",
    }.items()
    for alias in aliases.split()
}


def _stem(word: str) -> str:
    # Plural first, so "settings" and "setting" end up the same.
    for ends in (("ies", "s"), ("ing", "ed", "es")):
        for end in ends:
            if word.endswith(end) and len(word) - len(end) >= 3:
                word = word[: -len(end)] + ("y" if end == "ies" else "")
                break
    return word


_SAME_STEMS = {_stem(alias): _stem(word) for alias, word in _SAME.items()}


@lru_cache(maxsize=4096)
def _fold(word: str) -> str:
    stem = _stem(word)
    return _SAME_STEMS.get(stem, stem)


def _raw_tokens(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.casefold().replace("’", "").replace("'", ""))


def _tokens(text: str) -> list[str]:
    """Meaningful words of ``text``; every word when all of them are filler."""
    raw = _raw_tokens(text)
    return list(
        dict.fromkeys(_fold(w) for w in ([w for w in raw if w not in _STOP] or raw))
    )


_AUDIENCES = {"member", "user", "people", "player"}
_CHOICES = {"choose", "pick", "select", "opt", "subscribe"}
_TOPICS = {
    "game",
    _fold("gaming"),
    "interest",
    "colour",
    "pronoun",
    "announcement",
    "notification",
    "verification",
    "event",
    "ping",
    "alert",
    "role",
}


# Only translate within a member-choice request. Global aliases would
# change unrelated searches for games, announcements and personal roles.
_DUTCH_OPT_IN = {
    "leden": "member",
    "gebruikers": "user",
    "spelers": "player",
    "kiezen": "choose",
    "selecteren": "select",
    "rollen": "role",
    "rol": "role",
    "spel": "game",
    "spellen": "game",
    "kleur": "colour",
    "kleuren": "colour",
    "meldingen": "notification",
    "aankondigingen": "announcement",
}
_DUTCH_FILLER = {
    "hoe",
    "ik",
    "kan",
    "laat",
    "laten",
    "wil",
    "dat",
    "zelf",
    "hun",
    "een",
    "kunnen",
    "voor",
    "mijn",
    "de",
}


def _member_opt_in(raw: set[str]) -> bool:
    """Recognize who chooses what, without guessing from a topic alone."""
    if raw & {"leden", "gebruikers", "spelers"}:
        raw = {_DUTCH_OPT_IN.get(w, w) for w in raw - _DUTCH_FILLER}
    words = {_fold(w) for w in raw if w not in _STOP or w in {"choose", "people"}}
    return bool(
        words & _AUDIENCES
        and words & _CHOICES
        and words & _TOPICS
        and words
        <= _AUDIENCES
        | _CHOICES
        | _TOPICS
        | {
            "play",
            "name",
            "own",
            "preference",
            "participate",
            "receive",
            "self",
        }
    )


def search_terms(text: str) -> list[str]:
    """Normalize narrow intents without rewriting compound requests."""
    words = _tokens(text)
    terms = set(words) - {"ik", "wil", "mijn", "bekijken", "zien", "heb", "welke"}
    # Keep audience and choice verbs before filler removal ("people", "choose").
    # Only fold a single opt-in topic. A second task must still reach normal ranking.
    raw = set(_raw_tokens(text))
    # Match the entire request. In particular "zelf kiezen" from a member
    # should never turn into the staff action for configuring those choices.
    personal = (
        raw
        - _DUTCH_FILLER
        - {"welke", "wat", "mag", "heb", "hoeveel", "waar", "zien", "bekijken", "het"}
    )

    def about(subjects: str, modifiers: str = "") -> bool:
        topic = set(subjects.split())
        return bool(personal & topic) and personal <= topic.union(modifiers.split())

    if (
        "hun" not in raw
        and ("mijn" in raw or {"welke", "ik"} <= raw)
        and about("rol rollen", "kiezen selecteren aanpassen veranderen")
    ):
        return ["pick", "role"]
    if about("munten muntjes saldo geld portemonnee"):
        return ["balance"]
    if about("spullen inventaris items rugzak"):
        return ["inventory"]
    if about("baan werk beroep", "veranderen wisselen kiezen"):
        return ["job"]
    if about(
        "avontuur avonturen",
        "starten beginnen spelen met vrienden vriend samen verder gaan",
    ):
        return ["adventure"]
    if "spelen" in personal and about(
        "vriend vrienden", "samen met spelen nodig die uit uitnodigen"
    ):
        return ["play", "game"]
    if personal & {"verberg", "verbergen"} and about(
        "scorebord ranglijst", "op me mezelf naam verberg verbergen"
    ):
        return ["hide", "leaderboard"]
    if "mijn" in raw and about("gegevens data", "downloaden exporteren verwijderen"):
        return ["privacy", "preference"]
    if _member_opt_in(raw) or (
        raw & {"rolmenu", "rollenmenu"}
        and raw
        <= _DUTCH_FILLER | {"maak", "maken", "zet", "klaar", "rolmenu", "rollenmenu"}
    ):
        return ["member", "rolemenu"]
    if (
        "role" in terms
        and "rolemenu" in terms
        and terms <= {"find", "exist", "list", "manage", "edit", "role", "rolemenu"}
    ):
        return ["member", "rolemenu"]
    if "new" in raw and terms == {"create", "join", "role"}:
        return ["createrole"]
    if "role" in terms and terms & {"give", "assign", "grant"}:
        if terms <= {"role", "give", "assign", "grant", "member", "user", "manually"}:
            return ["assign", "role", "member"]
        if terms & {"hour", "minute", "temp", "temporary"} and not raw & {
            "and",
            "after",
        }:
            return ["temporary", "role"]
    role_terms = terms - {"een", "hoe", "kan"}
    if role_terms in ({"create", "role"}, {"rol", "maken"}, {"rol", "aanmaken"}):
        return ["createrole"]
    if role_terms in ({"rename", "role"}, {"rol", "hernoemen"}):
        return ["rename", "role"]
    fish = {"fish", "vissen", "vis"}
    history = {"caught", "gevangen", "log", "collection", "history"}
    if terms & fish and terms & history and terms <= fish | history:
        return ["fishlog"]
    if terms in ({"fishdex"}, {"vangsten"}, {"catch", "history"}, {_fold("catches")}):
        return ["fishlog"]
    return words


def tokens(text: str) -> list[str]:
    """The same folding of words, for other plain-words searches."""
    return _tokens(text)


#: What kind of screen is meant, not which one: "welcome settings", "games menu".
_KIND = frozenset({"menu", "menus", "panel", "page", "screen", "setting", "settings"})
_SETTINGS = frozenset({"setting", "settings"})


def only_filler(text: str) -> bool:
    """Whether ``text`` says nothing to search for: "how do I set up the bot"."""
    return all(word in _STOP for word in _raw_tokens(text))


def _declared_entries() -> list[Entry]:
    """Features and settings as the bot itself declares them."""
    from core.runtime.subsystem_schema import all_schemas
    from utils.feature_cards import cards
    from utils.subsystem_registry import SUBSYSTEMS

    entries = []
    for key, meta in SUBSYSTEMS.items():
        display = str(meta.get("display_name") or key)
        commands = " ".join(
            [
                *(meta.get("entry_points") or ()),
                *(meta.get("tags") or ()),
                cards()[key].words if key in cards() else "",
            ],
        )
        entries.append(
            Entry(
                display,
                f"panel:{key}",
                key,
                f"{key.replace('_', ' ')} {commands}",
                str(meta.get("description") or ""),
                str(meta.get("emoji") or ""),
            ),
        )
        schema = all_schemas().get(key)
        for spec in schema.settings if schema is not None else ():
            label = spec.name.replace("_", " ")
            entries.append(
                Entry(
                    f"{display}: {label}",
                    f"settings:{key}",
                    key,
                    "",
                    str(getattr(spec, "hint", "") or "").split(". ")[0],
                    "⚙️",
                ),
            )
    return entries


@dataclass(frozen=True)
class _Indexed:
    entry: Entry
    title: frozenset[str]
    words: frozenset[str]
    detail: frozenset[str]
    curated: bool


def _build_index() -> tuple[list[_Indexed], dict[str, float]]:
    """The index, rebuilt only when a feature or setting has been registered."""
    from core.runtime.subsystem_schema import all_schemas

    return _index_of(sum(1 + len(s.settings) for s in all_schemas().values()))


@lru_cache(maxsize=1)
def _index_of(_declared: int) -> tuple[list[_Indexed], dict[str, float]]:
    rows = [
        _Indexed(
            entry,
            frozenset(_tokens(entry.title)),
            frozenset(_tokens(entry.words)) if entry.words else frozenset(),
            frozenset(_tokens(entry.detail)) if entry.detail else frozenset(),
            curated,
        )
        for curated, entries in ((True, TASKS), (False, _declared_entries()))
        for entry in entries
    ]
    counts: dict[str, int] = {}
    for row in rows:
        for word in row.title | row.words | row.detail:
            counts[word] = counts.get(word, 0) + 1
    # A word many entries share says little about which one is meant.
    weight = {w: 1.0 + math.log(len(rows) / n) for w, n in counts.items()}
    return rows, weight


def _strength(word: str, among: frozenset[str]) -> float:
    """1.0 for the word itself, less for a beginning of it or a typo of it."""
    if word in among:
        return 1.0
    if len(word) < 4:
        return 0.0
    near = max(
        (SequenceMatcher(None, word, o).ratio() for o in among if len(o) >= 4),
        default=0.0,
    )
    if near >= 0.85:
        return 0.8
    if any(o.startswith(word) or (len(o) >= 5 and word.startswith(o)) for o in among):
        return 0.7
    return 0.0


def needs_settings(destination: str) -> bool:
    """Whether ``destination`` is a place to set something up."""
    return destination.partition(":")[0] in {"settings", "config", "hub"}


# Split only independently understood actions. "Roles and permissions" and
# "give a role after joining" must keep the original whole-query ranking.
_CLAUSES = (
    (
        r"what can (?:you|superbot) do|how (?:do i use superbot|does superbot work)"
        r"|wat (?:kan|kun) (?:je|jij|superbot)(?: allemaal)?|hoe (?:gebruik ik|werkt) superbot",
        "beginner guide",
    ),
    (
        r"(?:mijn )?(?:inventaris|spullen) (?:zien|bekijken)"
        r"|(?:check|see|show) my (?:inventory|items)",
        "inventory",
    ),
    (
        r"(?:zelf )?(?:mijn |een )?rol(?:len)? (?:kiezen|selecteren)|(?:pick|choose) my roles?",
        "pick role",
    ),
    (r"(?:mijn )?saldo (?:zien|bekijken)|(?:check|see|show) my balance", "balance"),
    (r"vissen|fish|go fishing", "fish"),
    (
        r"(?:(?:de|een) )?rol(?:len)? beheren|(?:hoe |waar )?beheer ik (?:de )?rol(?:len)?"
        r"|manage roles?",
        "manage roles",
    ),
    (r"(?:een )?rol(?:len)? geven|(?:assign|give) a role", "assign role member"),
    (r"(?:een )?kanaal (?:maken|aanmaken)|create a channel", "create channel"),
    (
        r"(?:een )?tijdelijke rol geven|(?:assign|give) a temporary role",
        "temporary role",
    ),
    (
        r"(?:post|schedule) an announcement|(?:een )?aankondiging plaatsen",
        "schedule announcement",
    ),
    (r"spelen (?:een )?quiz|(?:een )?quiz spelen|play a quiz", "play quiz"),
)


def _clause(phrase: str) -> str | None:
    if _member_opt_in(set(phrase.split())):
        return "member rolemenu"
    phrase = re.sub(r"^(?:hoe kan ik|ik wil|how can i|i want to) ", "", phrase)
    return next(
        (query for pattern, query in _CLAUSES if re.fullmatch(pattern, phrase)), None
    )


def find(
    query: str,
    *,
    allowed: Callable[[Entry], bool] = lambda _entry: True,
    limit: int = MAX_RESULTS,
) -> list[Entry]:
    """The best entries for ``query`` the person may open, best first.

    One entry per destination, so the same panel is never offered twice. An
    empty list means nothing fits: better said than a wrong guess.
    """
    if len(query) <= 200:
        parts = re.split(r" (?:en|and) ", " ".join(_raw_tokens(query)))
        clauses = [_clause(part) for part in parts]
        single = clauses[0] in {"beginner guide", "manage roles"} or (
            clauses[0] == "pick role"
            and bool({"ik", "mijn", "my"}.intersection(parts[0].split()))
        )
        if (len(parts) > 1 or single) and all(clauses):
            # Rank before filtering so a denied action cannot become a
            # weaker, unrelated match. The caller resolves each gate.
            actions: dict[str, Entry] = {}
            for clause in clauses:
                for entry in _rank(clause or "", lambda _: True, 1):
                    if allowed(entry):
                        actions.setdefault(entry.destination, entry)
            return list(actions.values())[: max(0, limit)]
    return _rank(query, allowed, limit)


def _rank(query: str, allowed: Callable[[Entry], bool], limit: int) -> list[Entry]:
    raw = _raw_tokens(query[:200])
    # "Menu" distinguishes self-service from creation, rewards and join roles.
    if {"role", "roles"}.intersection(raw) and "reaction" not in raw:
        raw = ["rolemenu" if w in {"menu", "menus"} else w for w in raw]
    subject = [w for w in raw if w not in _KIND]
    about = bool(subject) and not all(w in _STOP for w in subject)
    asked = search_terms(" ".join(subject) if about else query[:200])
    if not asked:
        return []
    wants_settings = about and not _SETTINGS.isdisjoint(raw)
    rows, weight = _build_index()
    rare = max(weight.values(), default=1.0)
    total = sum(weight.get(w, rare) for w in asked)
    scored: list[tuple[float, int, Entry]] = []
    # A complete curated match should not fall back to a game sharing one
    # noun when the intended task is unavailable in this channel.
    terms = set(asked)
    complete = len(terms) > 1 and any(
        row.curated and terms <= row.title | row.words for row in rows
    )
    for order, row in enumerate(rows):
        if (complete or terms == {"createrole"}) and not terms <= row.title | row.words:
            continue
        hit = matched = 0.0
        for word in asked:
            value = weight.get(word, rare)
            best = max(
                1.0 * _strength(word, row.title),
                0.9 * _strength(word, row.words),
                0.5 * _strength(word, row.detail),
            )
            hit += value * best
            matched += value if best >= 0.4 else 0.0
        if matched < 0.5 * total:
            continue
        # A title that says only what was asked beats one that says more.
        focus = len(row.title & set(asked)) / max(1, len(row.title))
        score = hit / total + 0.15 * focus + (0.25 if row.curated else 0.0)
        if wants_settings and needs_settings(row.entry.destination):
            score += 0.4
        scored.append((score, -order, row.entry))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    found: dict[str, Entry] = {}
    best_score = scored[0][0] if scored else 0.0
    for score, _order, entry in scored:
        if score < 0.45 * best_score or len(found) >= limit:
            break
        if entry.destination not in found and allowed(entry):
            found[entry.destination] = entry
    return list(found.values())


__all__ = [
    "MAX_RESULTS",
    "TASKS",
    "Entry",
    "find",
    "only_filler",
    "search_terms",
    "tokens",
]
