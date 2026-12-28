"""Map an inbound message to an :class:`AITask`.

M2 ships two routes:

* ``AITask.BTD6_ANSWER`` — message looks like a BTD6 question.
* ``AITask.GENERAL_NL_ANSWER`` — fallback.

The classifier is deterministic and cheap: a keyword scan, not an
LLM call. Real intent classification can land in M4 once BTD6 has
real facts to ground against.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass

from core.runtime.ai.contracts import AITask
from utils.btd6.keywords import degree_in_text, has_btd6_context
from utils.projmoon.keywords import has_limbus_context

_YOUTUBE_URL_RE = re.compile(
    r"(?:https?://)?(?:www\.)?(?:youtube\.com/(?:watch\?v=|shorts/)|youtu\.be/)([A-Za-z0-9_-]{11})",
)
_VIDEO_QUESTION_WORDS = frozenset(
    {"what", "explain", "how", "why", "summarize", "describe", "tell"},
)


def _count_youtube_urls(text: str) -> int:
    return len(_YOUTUBE_URL_RE.findall(text))


def _has_question_intent(text: str) -> bool:
    words = frozenset(text.lower().split())
    return bool(words & _VIDEO_QUESTION_WORDS)


# Fast-path hint, NOT the correctness gate. Anything this list (and the
# entity-alias matcher below) misses is still handled keyword-free: the model
# self-identifies BTD6 questions and calls the ``btd6_lookup`` tool, governed
# by the BTD6 grounding discipline in services.ai_instruction_service. The list
# exists only so an obvious BTD6 message routes to auto-grounding without a tool
# round-trip — and as the fallback path when AI_TOOLS_ENABLED is off.
#
# Curated to avoid over-routing: bare "event" / "active" / "right now" /
# "leaderboard" / "stale" must NOT be here (they'd over-route server events,
# "is the bot active", XP leaderboard, etc.). Most hero names are omitted on
# purpose — the entity-alias matcher below already covers them. The live-
# state phrases (current/what/active boss/race/event/odyssey) are pinned by
# tests/unit/services/test_ai_task_router_btd6_natural.py because they also gate
# the richer enrichment in services.btd6_ai_knowledge_block_service.
#
# Specific entries below are explicit because the entity-alias matcher provably
# misses them (verified against the dataset):
#   * "obyn"      — the hero is "Obyn Greenfoot"; the bare "obyn" alias is 4
#                   chars and dropped by the matcher's ``len(al) > 4`` filter.
#   * "desperado" — a real tower, but the matcher skips single-word tower names
#                   as too generic, so "desperado" alone never matched.
#   * "impoppable" / "half cash" — difficulty / mode tokens (same class as
#                   "deflation" / "apopalypse" already here) that route a clear
#                   BTD6 question to auto-grounding.
# "paragon" is deliberately NOT here — it is legitimate English ("a paragon of
# virtue") so a bare substring would over-route; paragon questions usually name
# a tower ("paragon dart monkey" → "monkey") or fall to the tool path.
# NOTE: multi-word upgrade and paragon *proper names* (e.g. "grand saboteur",
# "apex plasma master") are still not in the fast-path — many upgrade names are
# generic ("triple shot", "quick shots") so loading them wholesale would
# over-route. Those questions rely on the model's ``btd6_lookup`` tool call
# (reliable on Claude after AI PR1); a curated distinctive-name pass is a
# follow-up.
#
# The curated tuple itself now lives in ``utils.btd6.keywords`` so the
# router and answer guard share the same keywords and word boundaries.


# ---------------------------------------------------------------------------
# Entity-alias cache — lazy, thread-safe, dataset-backed
# ---------------------------------------------------------------------------

_entity_aliases_lock = threading.Lock()
_entity_aliases: tuple[frozenset[str], frozenset[str]] | None = None  # (multi, single)


def _get_entity_aliases() -> tuple[frozenset[str], frozenset[str]]:
    """Return (multi_word_phrases, single_word_tokens) from the BTD6 dataset.

    Built once from the fixture JSON on first call and cached for the
    process lifetime. Falls back to empty sets if the dataset is
    unavailable, keeping the router lightweight and fault-tolerant.

    Multi-word phrases are matched as substrings; single-word tokens are
    matched against the whitespace-tokenised word set so generic words
    like 'ice' or 'bomb' are not treated as BTD6 anchors — only
    unambiguous hero names (Gwendolin, Sauda, Corvus, …) are included
    in the single-word set.
    """
    global _entity_aliases
    if _entity_aliases is not None:
        return _entity_aliases
    with _entity_aliases_lock:
        if _entity_aliases is not None:
            return _entity_aliases
        try:
            from services import btd6_data_service

            ds = btd6_data_service.get_dataset()
        except Exception:
            _entity_aliases = (frozenset(), frozenset())
            return _entity_aliases

        multi: set[str] = set()
        single: set[str] = set()

        for tower in ds.towers:
            name = tower.canonical.lower()
            if " " in name:
                multi.add(name)
            # Single-word tower aliases are too generic (bomb, ice, glue…) —
            # skip them to avoid false positives on non-BTD6 messages.

        for hero in ds.heroes:
            name = hero.canonical.lower()
            if " " in name:
                multi.add(name)
            else:
                # Hero canonical names are distinctive enough for whole-word
                # matching (gwendolin, sauda, corvus, quincy, etienne, …).
                single.add(name)
            # Include unambiguous aliases too (e.g. "brickell", "fusty").
            for alias in hero.aliases:
                al = alias.lower()
                if " " in al:
                    multi.add(al)
                elif len(al) > 4:  # skip ultra-short aliases (q, eti, ado…)
                    single.add(al)

        for boss in ds.bosses:
            # Boss canonical names (bloonarius, lych, vortex, dreadbloon,
            # phayze, blastapopoulos, diamondback) are distinctive words —
            # without them a boss question routes to the general path and the
            # model answers from memory unguarded ("elite lych hp per tier"
            # served the Standard table as Elite; BUG-0002, 2026-06-11).
            name = boss.canonical.lower()
            if " " in name:
                multi.add(name)
            elif len(name) > 3:
                single.add(name)

        _entity_aliases = (frozenset(multi), frozenset(single))
        return _entity_aliases


def _looks_like_btd6_entity(lowered: str) -> bool:
    """True when the text references a BTD6 tower or hero by name/alias.

    Tokens are matched both raw and with a trailing possessive/plural "s"
    stripped: "what are geraldos items" must hit the "geraldo" token (live
    miss 2026-06-11 — the possessive routed general and the model freelanced
    the item list; the resolver got this fold in #703, the router never did).
    """
    multi, single = _get_entity_aliases()
    if any(phrase in lowered for phrase in multi):
        return True
    if not single:
        return False
    raw = re.findall(r"[a-z0-9]+", lowered)
    tokens = frozenset(raw) | frozenset(
        t[:-1] for t in raw if len(t) > 4 and t.endswith("s")
    )
    return bool(tokens & single)


# Tower single-word names/aliases (sniper, boomerang, glue, dart, …) — the tokens
# _get_entity_aliases() deliberately drops as too collision-prone to be a BTD6
# signal on their own. They become a safe signal ONLY behind an explicit
# Monkey-Knowledge cue: "which MK affects the sniper" is unambiguously BTD6, but
# unguarded it routed GENERAL and the deterministic MK floor never ran (the model
# then grounding-refused; owner live-test 2026-06-18). 4-char floor keeps the
# ultra-short collision-prone ones (sub/ice/ace) out even with the cue.
_tower_alias_lock = threading.Lock()
_tower_single_aliases: frozenset[str] | None = None


def _get_tower_single_aliases() -> frozenset[str]:
    global _tower_single_aliases
    if _tower_single_aliases is not None:
        return _tower_single_aliases
    with _tower_alias_lock:
        if _tower_single_aliases is not None:
            return _tower_single_aliases
        out: set[str] = set()
        try:
            from services import btd6_data_service

            ds = btd6_data_service.get_dataset()
        except Exception:
            _tower_single_aliases = frozenset()
            return _tower_single_aliases
        for tower in ds.towers:
            for surface in (tower.canonical, *tower.aliases):
                s = surface.lower()
                if " " not in s and len(s) >= 4:
                    out.add(s)
        _tower_single_aliases = frozenset(out)
        return _tower_single_aliases


_MK_CUE_RE = re.compile(r"\bmonkey\s+knowledges?\b|\bmk\b", re.I)


def _looks_like_mk_tower_question(lowered: str) -> bool:
    """A Monkey-Knowledge question naming a tower — even by a short single-word
    alias the general entity matcher drops.

    Gated on the MK cue so a bare common word ("sniper", "glue") only counts as
    BTD6 when "monkey knowledge"/"mk" is also present. Multi-word tower names and
    hero/boss tokens already route via :func:`_looks_like_btd6_entity`; this adds
    the dropped single-word tower aliases under the cue.
    """
    if not _MK_CUE_RE.search(lowered):
        return False
    multi, _single = _get_entity_aliases()
    if any(phrase in lowered for phrase in multi):
        return True
    tokens = frozenset(re.findall(r"[a-z0-9]+", lowered))
    return bool(tokens & _get_tower_single_aliases())


# "r53"-style round shorthand (live miss 2026-06-11: "How much do I have on
# r70 if I had 26932 at the end of r53" routed general — the model assembled
# tool numbers wrongly with no number guard). The trailing \b rejects
# "r2d2"-style tokens (digit→letter is no boundary). Conservative: two
# round tokens read as BTD6 rounds talk on their own; a single one needs a
# money cue so "there r 5 of us" stays general.
_R_ROUND_RE = re.compile(r"\br\s?\d{1,3}\b")
# "income"/"earn" joined 2026-06-11: "list all the ways you can increase your
# farm income" carried no other money cue and froze the general path.
_MONEY_CUE_RE = re.compile(
    r"\bcash\b|\bmoney\b|\bhow much\b|\bincome\b|\bearns?\b|\bearning\b"
    r"|\bpays? (?:back|off|for itself)\b|\bpayback\b|\bper round\b",
)


# "How much money rounds 81 till 100" and "total cash earned in rounds 1 through 100"
# reached the general path (live test 2026-12-23).
_ROUND_NUMBER_RE = re.compile(r"\brounds?\s?\d{1,3}\b")
# "Which rounds have camo leads" reached the general path, and the model said they do
# not exist (2026-12-23).
_ROUND_BLOON_RE = re.compile(
    r"\brounds?\b.*\b(?:camos?|(?:camo |first )lead|leads|purples?|ceramics?|regrows?|fortified|moabs?|bfbs?"
    r"|zomgs?|ddts?|bads|blimps?|rainbows?|zebras?)\b"
    r"|\b(?:camos?|leads|first lead|ceramics?|moabs?|bfbs?|zomgs?|ddts?|blimps?)\b.*\brounds?\b",
)
_GAIN_RE = re.compile(r"\bearned\b|\bgain(?:ed|s)?\b|\bafford\b")


def _looks_like_round_shorthand(lowered: str) -> bool:
    hits = _R_ROUND_RE.findall(lowered)
    if len(hits) >= 2:
        return True
    if _ROUND_BLOON_RE.search(lowered):
        return True
    if _ROUND_NUMBER_RE.search(lowered) or hits:
        if _MONEY_CUE_RE.search(lowered) or _GAIN_RE.search(lowered):
            return True
    return bool(hits) and _MONEY_CUE_RE.search(lowered) is not None


# Short tower aliases the entity matcher deliberately drops (≤4 chars — too
# collision-prone bare), rescued here only WITH a money cue: "how much money
# does a 420 farm make" carried no other BTD6 signal and froze the general
# path (live miss 2026-06-11 — unguarded freelance income numbers). The cue
# requirement keeps "how do I farm coins" (mining) and ordinary chat general.
_SHORT_ALIAS_MONEY_TOKENS = frozenset({"farm", "farms"})

# Entity-less follow-up shape ("does IT make coins at the end of the round?").
# Routes BTD6 only when the caller says the recent conversation was BTD6
# (``conversation_btd6_context``) — the conversation-carryover grounding
# (services.btd6_context_service, PR #668) lives on the BTD6 path and was
# unreachable for exactly this shape: text-only classification cannot see the
# conversation (live miss 2026-06-11, the checklist's own Tier-1.4 phrase).
# "those"/"these" cover item-list follow-ups ("which of those items can
# damage lead", live 2026-06-11); bare "that" stays out — too common in
# ordinary chat ("what was that?") for a low-confidence route.
_FOLLOWUP_PRONOUN_RE = re.compile(r"\b(?:it|its|they|them|those|these)\b")
_QUESTION_SHAPE_RE = re.compile(
    r"^(?:does|do|did|is|are|was|were|can|could|will|would|should|"
    r"what|how|why|when|which|who)\b|\?\s*$",
)


# A reply to the bot's own Bloons answer that carries on from it ("balance pops and
# cash", "make all of those even out", "what about hard"). "Bruh" or "thanks" does not.
_REPLY_SUBJECT_RE = re.compile(
    r"\b(?:pops?|cash|money|costs?|price|degrees?|rounds?|tiers?|t5s?|easy|medium|hard"
    r"|impoppable|chimps|abr|co-?op|solo|dps|damage|range|upgrades?|path|instead)\b"
    r"|^(?:and|what about|how about)\b",
)


def _carries_on(lowered: str) -> bool:
    text = " ".join(re.sub(r"<@[!&]?\d+>", " ", lowered).split())
    return len(text.split()) >= 3 and bool(
        _FOLLOWUP_PRONOUN_RE.search(text) or _REPLY_SUBJECT_RE.search(text),
    )


def _looks_like_short_alias_money(lowered: str) -> bool:
    if _MONEY_CUE_RE.search(lowered) is None:
        return False
    tokens = frozenset(re.findall(r"[a-z0-9]+", lowered))
    return bool(tokens & _SHORT_ALIAS_MONEY_TOKENS)


# The Banana Farm's own upgrades, whose names are ordinary words: "how much does a
# 0-3-0 bank make per round" reached the general path, so the model guessed. They
# count only with an upgrade code or a per-round cue beside them.
_FARM_UPGRADE_RE = re.compile(
    r"\bbanks?\b|\bmarket ?places?\b|\bcentral markets?\b|\bwall street\b|\bbrfs?\b",
)
_UPGRADE_CODE_RE = re.compile(r"(?<![\d$,.-])[0-5]-?[0-5]-?[0-5](?![\d%,.-]\d|\d|%)")
_PER_ROUND_RE = re.compile(r"\b(?:per|a|each|every) round\b")


def _looks_like_farm_upgrade_money(lowered: str) -> bool:
    if _FARM_UPGRADE_RE.search(lowered) is None:
        return False
    if _PER_ROUND_RE.search(lowered):
        return True
    return bool(_UPGRADE_CODE_RE.search(lowered) and _MONEY_CUE_RE.search(lowered))


# Ordinary player questions that carry no curated keyword ("420 sniper cost", "can
# ninja see camo", "what is the hp of a bad"). A wide question set on 2026-12-23
# sent 40 of 93 to the general path, where nothing is looked up or checked.
_BLOONS_WORD_RE = re.compile(
    r"\bcamos?\b|\bcrosspath\w*|\bdps\b|\bpierce\b|\bpop(?:s|ping)?\b|\bt5s?\b"
    r"|\btier (?:[1-5]|one|two|three|four|five)s?\b|\bparagons?\b|\brelics?\b"
    r"|\bupgrades?\b|\brange\b",
)
# Phrases that name the game by themselves.
_BLOONS_PHRASE_RE = re.compile(
    r"\bct (?:relics?|events?|teams?|tiles?|maps?|tickets?)\b|\brelics?\b.*\bct\b"
    r"|\b(?:v?tsg|sun god|sun temple)\b|\bremovables?\b"
    r"|\b(?:cheapest|strongest|best|most expensive) (?:t5|tier (?:5|five))s?\b"
    r"|\b(?:cheapest|strongest|most expensive|weakest) paragons?\b"
    r"|\b(?:what|which|how many|list|all)\b.{0,20}\bparagons\b"
    r"|\b(?:which|what) (?:banana )?farm is (?:the )?best\b|\bbest banana farm\b"
    r"|\bpops? (?:lead|purple|black|white|zebra|ceramic|camo)s?\b"
    r"|\b(?:comes?|is|spawns?|beat|on|at|by|past) (?:on )?r\d{2,3}\b(?! hard)",
)
# "BAD" the blimp: only with a blimp's health, round or spawn next to it.
_BAD_BLIMP_RE = re.compile(
    r"\b(?:hp|health|rbe|layers?) (?:of|does) (?:a|the|one) (?:fortified )?bad\b"
    r"|\b(?:a|the|first|fortified) bads? (?:have|has|come|comes|spawn|spawns|appear"
    r"|appears|split|splits|hp|health|rbe)\b|\bfortified bads?\b",
)
_MAP_LIST_RE = re.compile(
    r"\bmaps\b.*\b(?:water|land[- ]only)\b|\bland[- ]only maps\b"
    r"|\b(?:beginner|intermediate|advanced|expert) maps\b|\bhow many maps (?:are there|exist)\b",
)
_FACT_CUE_RE = re.compile(
    r"\bhow (?:much|many)\b|\bcosts?\b|\bprices?\b|\bwhat (?:does|do|is|are)\b"
    r"|\bincome\b|\bdamage\b|\bstats?\b|\babilit\w+\b",
)

# Plain "420 sniper": the digits must sit right before the tower, or a price or a
# weight ("the boat trip was 250 euro") reads as an upgrade code.
_DASHED_CODE_RE = re.compile(r"(?<![\d-])[0-5]-[0-5]-[0-5](?![\d-])")
_CODE_THEN_WORD_RE = re.compile(
    r"(?<![\d$,.-])[0-5]{3}\s+([a-z]+)(?:\s+([a-z]+))?",
)
_KNOWLEDGE_RE = re.compile(r"\bknowledges?\b|\bmk\b")
_OTHER_GAMES_TOO = frozenset({"health potion", "road spikes"})

_game_names_lock = threading.Lock()
_tower_words: frozenset[str] | None = None
_proper_names: tuple[frozenset[str], frozenset[str]] | None = None


def _get_tower_words() -> frozenset[str]:
    """Every one-word tower name or alias, the short ones included (ace, sub)."""
    global _tower_words
    with _game_names_lock:
        if _tower_words is None:
            try:
                from services import btd6_data_service

                _tower_words = frozenset(
                    surface.lower()
                    for tower in btd6_data_service.get_dataset().towers
                    for surface in (tower.canonical, *tower.aliases)
                    if " " not in surface and len(surface) >= 3
                )
            except Exception:  # noqa: BLE001 — a cue only; never break routing
                return frozenset()
        return _tower_words


def _get_proper_names() -> tuple[frozenset[str], frozenset[str]]:
    """``(distinctive, ordinary)`` multi-word names from the game data.

    Paragon names stand on their own ("navarch of the seas"). Upgrade and power
    names are often plain English ("cash drop", "long range"), so the short upgrade
    names are left out and the rest count only in a question about a cost or an
    effect. Monkey Knowledge names have their own leg, behind the word "knowledge".
    """
    global _proper_names
    with _game_names_lock:
        if _proper_names is None:
            try:
                from services import btd6_data_service
                from utils.btd6 import paragon_math

                data = btd6_data_service.get_dataset()
                upgrades = {
                    name.lower()
                    for tower in data.towers
                    for names in (tower.upgrade_paths or {}).values()
                    for name in names
                }
                ordinary = {name for name in upgrades if len(name) >= 12} | {
                    power.canonical.lower() for power in data.powers
                }
                _proper_names = (
                    frozenset(p.name.lower() for p in paragon_math.PARAGONS),
                    frozenset(
                        name
                        for name in ordinary - _OTHER_GAMES_TOO
                        if len(name.split()) > 1
                    ),
                )
            except Exception:  # noqa: BLE001 — a cue only; never break routing
                return frozenset(), frozenset()
        return _proper_names


def _get_knowledge_names() -> frozenset[str]:
    try:
        from services import btd6_data_service

        return frozenset(
            entry.canonical.lower()
            for entry in btd6_data_service.get_dataset().monkey_knowledge
        )
    except Exception:  # noqa: BLE001 — a cue only; never break routing
        return frozenset()


def _looks_like_player_question(lowered: str) -> bool:
    """A Bloons question in players' own words, without the game's name in it."""
    if (
        _BLOONS_PHRASE_RE.search(lowered)
        or _BAD_BLIMP_RE.search(lowered)
        or _MAP_LIST_RE.search(lowered)
    ):
        return True
    words = re.findall(r"[a-z0-9]+", lowered)
    towers = _get_tower_words()

    def is_tower(word: str | None) -> bool:
        return bool(word) and (word in towers or str(word).rstrip("s") in towers)

    if any(is_tower(word) for word in words) and (
        _DASHED_CODE_RE.search(lowered) or _BLOONS_WORD_RE.search(lowered)
    ):
        return True
    if any(
        is_tower(word)
        for match in _CODE_THEN_WORD_RE.finditer(lowered)
        for word in match.groups()
    ):
        return True
    distinctive, ordinary = _get_proper_names()
    joined = f" {' '.join(words)} "
    if any(f" {name} " in joined for name in distinctive):
        return True
    if _KNOWLEDGE_RE.search(lowered) and any(
        f" {name} " in joined for name in _get_knowledge_names()
    ):
        return True
    return bool(_FACT_CUE_RE.search(lowered)) and any(
        f" {name} " in joined for name in ordinary
    )


# A question about the conversation itself is never a BTD6 follow-up, even with
# "it" in it: "why does it need to be connected to what we just talked about?
# you can start a new conversation" rode the follow-up leg onto the BTD6 path,
# the model answered the (non-BTD6) topic and the grounding guard refused it
# (owner live-test 2026-12-16, ai-review entry #19).
_CONVERSATION_META_RE = re.compile(
    # Conversation-MANAGEMENT intent only — "like we talked about" refers back
    # to the game discussion and must keep the follow-up leg (Codex, #2473);
    # bare "start over/again" and "need to be connected to" are gameplay too
    # ("does it start again each round", "does it need to be connected to a village").
    r"\b(?:new|fresh|different|another) (?:conversation|convo|topic|chat)\b"
    r"|\bchange (?:the )?(?:subject|topic)\b"
    r"|\btalk about something else\b",
)


def _looks_like_conversation_followup(lowered: str) -> bool:
    stripped = lowered.strip()
    if _CONVERSATION_META_RE.search(stripped):
        return False
    return bool(
        _FOLLOWUP_PRONOUN_RE.search(stripped) and _QUESTION_SHAPE_RE.search(stripped),
    )


# "which paragon is the cheapest", "how much does a paragon cost".
_PARAGON_PRICE_RE = re.compile(
    r"^(?=.*\bparagons?\b)(?=.*\b(?:cheapest|expensive|costs?|prices?|priciest)\b)",
    re.S,
)


def _looks_like_paragon_degree(lowered: str) -> bool:
    """A paragon-at-a-degree question ("d67 dart", "dart paragon at degree 67").

    Only paragons have degrees (1-100). On the unguarded general path the model
    misreads the "d67" shorthand as an upgrade path "0-6-7" and refuses it
    exists (BUG-0015, live miss 2026-06-16) — so route these to BTD6 grounding,
    where the per-degree stats are surfaced and the number guard applies.
    Conservative: a degree token AND a paragon reference — the word "paragon",
    or a tower / paragon that actually resolves from the text. A bare "degree 5"
    (or "d67") with no paragon stays general, so academic/temperature "degree"
    and dice "d6" chatter never over-route.
    """
    if degree_in_text(lowered) is None:
        return False
    if "paragon" in lowered:
        return True
    try:
        from services import btd6_stats_service

        return btd6_stats_service.resolve_paragon(lowered) is not None
    except Exception:  # noqa: BLE001 — defensive: cue only, never break routing
        return False


# "power" only directly after "paragon" ("paragon power") — "a paragon of
# power" is ordinary English.
_PARAGON_MECHANICS_RE = re.compile(
    r"\bparagons?\s+power\b"
    r"|\bparagons?\b.{0,40}\b(?:degrees?|sacrific\w*)\b"
    r"|\b(?:degrees?|sacrific\w*)\b.{0,40}\bparagons?\b",
)


def _looks_like_paragon_question(lowered: str) -> bool:
    """A question naming a tower's paragon ("what does the ace paragon cost").

    "paragon" alone is not a keyword ("a paragon of virtue"), and the tower
    surfaces these questions use (sniper / ace / sub / boat) are the short
    single-word aliases the entity matcher drops — so "what does the sniper
    paragon cost" routed general and the model answered prices from memory
    (owner live-test 2026-12-16). Conservative: the word "paragon" AND a
    paragon that actually resolves from the text.
    """
    if "paragon" not in lowered:
        return False
    # Degree mechanics with no tower named ("how does paragon degree work") —
    # "paragon" next to degree/power/sacrifice wording is unambiguous.
    if _PARAGON_MECHANICS_RE.search(lowered):
        return True
    try:
        from services import btd6_stats_service

        return btd6_stats_service.resolve_paragon(lowered) is not None
    except Exception:  # noqa: BLE001 — defensive: cue only, never break routing
        return False


_map_alias_lock = threading.Lock()
_map_aliases: tuple[frozenset[str], frozenset[str]] | None = None  # (multi, single)
_MAP_CUE_RE = re.compile(r"\bmaps?\b")
# A map name is an ordinary word ("logs", "resort"), so beyond the "map" cue it
# must sit right next to "map" ("the ascent map") or come with a map-property
# word — otherwise "the map of the logs in my server" over-routes.
_MAP_PROPERTY_CUE_RE = re.compile(
    r"\b(?:water|land|naval|removables?|obstacles?|difficulty|beginner"
    r"|intermediate|advanced|expert)\b",
)


def _get_map_aliases() -> tuple[frozenset[str], frozenset[str]]:
    global _map_aliases
    if _map_aliases is not None:
        return _map_aliases
    with _map_alias_lock:
        if _map_aliases is not None:
            return _map_aliases
        multi: set[str] = set()
        single: set[str] = set()
        try:
            from services import btd6_data_service

            ds = btd6_data_service.get_dataset()
        except Exception:
            _map_aliases = (frozenset(), frozenset())
            return _map_aliases
        for game_map in ds.maps:
            for surface in (game_map.canonical, *game_map.aliases):
                words = re.findall(r"[a-z0-9]+", surface.lower())
                if len(words) > 1:
                    multi.add(" ".join(words))
                elif words and len(words[0]) >= 4:
                    single.add(words[0])
        _map_aliases = (frozenset(multi), frozenset(single))
        return _map_aliases


def _looks_like_named_map_question(lowered: str) -> bool:
    """A question about one named map ("is cubism a water map").

    Map names are mostly ordinary words (cubism, ascent, logs, resort), so a
    name alone is no BTD6 signal — gated on the word "map". Unguarded these
    routed general and the model guessed water/removables from memory (owner
    live-test 2026-12-16).
    """
    multi, single = _get_map_aliases()
    words = re.findall(r"[a-z0-9]+", lowered)
    joined = " " + " ".join(words) + " "
    property_cue = bool(_MAP_PROPERTY_CUE_RE.search(lowered))
    # A multi-word map name with a property word is distinctive on its own
    # ("does dark castle have removables").
    if property_cue and any(f" {phrase} " in joined for phrase in multi):
        return True
    if not _MAP_CUE_RE.search(lowered):
        return False
    for phrase in multi:
        if f" {phrase} " in joined and (
            property_cue
            or f" {phrase} map" in joined
            or f" map {phrase} " in joined
            or f" maps {phrase} " in joined
        ):
            return True
    for i, word in enumerate(words):
        if word not in single:
            continue
        if property_cue:
            return True
        neighbours = words[max(i - 1, 0) : i] + words[i + 1 : i + 2]
        if any(n in ("map", "maps") for n in neighbours):
            return True
    return False


@dataclass(frozen=True)
class RoutedTask:
    task: AITask
    route: str  # short string for the audit row (e.g. "btd6.answer")
    confidence: float  # 0.0 .. 1.0 — informational only in M2
    # True when the conversation-cue follow-up leg (not the message text)
    # carried the BTD6 route — the grounding layer uses it to force the
    # conversation-carryover facts even when the text grounds something
    # (the "which of those can damage lead" partial-grounding miss).
    via_conversation_cue: bool = False


def classify(
    message_text: str,
    *,
    channel_is_strategy_intake: bool = False,
    conversation_btd6_context: bool = False,
    replies_to_btd6_answer: bool = False,
) -> RoutedTask:
    """Return the routed task for ``message_text``.

    BTD6-related questions route to :attr:`AITask.BTD6_ANSWER` so
    M3+ can layer in real fact retrieval. Everything else falls back
    to :attr:`AITask.GENERAL_NL_ANSWER`.

    When ``channel_is_strategy_intake`` is True (M4 — the channel is
    bound to ``btd6.strategy_submission_channel``) and the message
    looks BTD6-related, route to :attr:`AITask.BTD6_STRATEGY_REVIEW`
    so the message flows into the strategy review pipeline.

    ``conversation_btd6_context=True`` means the caller observed BTD6
    content in the channel's recent conversation floor. It does NOT
    force the BTD6 route — it only lets an entity-less *follow-up
    question* ("does it make coins at the end of the round?") reach
    the BTD6 path, where the conversation-carryover grounding can
    resolve the pronoun. Standalone non-BTD6 questions (no follow-up
    pronoun) stay general regardless of the flag.

    ``replies_to_btd6_answer=True``: the member pressed Reply on a Bloons answer
    of the bot, so a message that carries on from it is a Bloons question too.
    """
    lowered = (message_text or "").lower()
    via_cue = False
    looks_btd6 = has_btd6_context(lowered)
    if not looks_btd6:
        looks_btd6 = _looks_like_btd6_entity(lowered)
    if not looks_btd6:
        looks_btd6 = _looks_like_round_shorthand(lowered)
    if not looks_btd6:
        looks_btd6 = _looks_like_short_alias_money(lowered)
    if not looks_btd6:
        looks_btd6 = _looks_like_farm_upgrade_money(lowered)
    if not looks_btd6:
        looks_btd6 = _looks_like_paragon_degree(lowered) or bool(
            _PARAGON_PRICE_RE.search(lowered),
        )
    if not looks_btd6:
        looks_btd6 = _looks_like_mk_tower_question(lowered)
    if not looks_btd6:
        looks_btd6 = _looks_like_paragon_question(lowered)
    if not looks_btd6:
        looks_btd6 = _looks_like_named_map_question(lowered)
    if not looks_btd6:
        looks_btd6 = _looks_like_player_question(lowered)
    if not looks_btd6 and conversation_btd6_context:
        looks_btd6 = via_cue = _looks_like_conversation_followup(lowered)
    if not looks_btd6 and replies_to_btd6_answer:
        looks_btd6 = via_cue = _carries_on(lowered)
    if channel_is_strategy_intake and looks_btd6:
        return RoutedTask(
            task=AITask.BTD6_STRATEGY_REVIEW,
            route="btd6.strategy_review",
            confidence=0.7,
        )
    if looks_btd6:
        return RoutedTask(
            task=AITask.BTD6_ANSWER,
            route="btd6.answer",
            confidence=0.6,
            via_conversation_cue=via_cue,
        )
    # Project Moon (Limbus) — checked AFTER BTD6 (BTD6 keywords never collide
    # with the distinctive Limbus tokens) so a Limbus question reaches the
    # projmoon grounding path. ``has_limbus_context`` is curated to avoid
    # over-routing (no bare Sin/status words), so this is a low-false-positive
    # route; standalone non-Limbus chatter stays general.
    if has_limbus_context(message_text or ""):
        return RoutedTask(
            task=AITask.PROJMOON_ANSWER,
            route="projmoon.answer",
            confidence=0.6,
        )
    url_count = _count_youtube_urls(message_text or "")
    if url_count >= 2:
        return RoutedTask(
            task=AITask.VIDEO_COMPARE,
            route="video.compare",
            confidence=0.90,
        )
    if url_count == 1 and _has_question_intent(message_text or ""):
        return RoutedTask(task=AITask.VIDEO_QA, route="video.qa", confidence=0.80)
    if url_count == 1:
        return RoutedTask(
            task=AITask.VIDEO_DESCRIBE,
            route="video.describe",
            confidence=0.85,
        )
    return RoutedTask(
        task=AITask.GENERAL_NL_ANSWER,
        route="general.nl_answer",
        confidence=0.4,
    )


_SCREEN_READING = re.compile(
    r"\b(?:read|transcribe|what colou?r|which colou?r|look again|can you see|"
    r"what does (?:the |this )?(?:highlighted |selected )?(?:tower|hero|label) say|"
    r"(?:which|what) (?:tower|hero|round|number|label) (?:is )?(?:highlighted|selected|circled|pictured|shown|visible)|"
    r"lees|welke kleur|kijk nog|welke (?:tower|toren|held|ronde) (?:is )?(?:geselecteerd|gemarkeerd|omcirkeld|zichtbaar))\b",
    re.I,
)
_GAME_QUESTION = re.compile(
    r"\b(?:costs?|prices?|stats?|upgrades?|damage|pops?|income|best|should|"
    r"strategy|unlock|range|attacks?|speed|pierce|cooldown|ability|abilities|when|"
    r"can(?! you (?:see|read|transcribe))|does(?! (?:the |this )?(?:highlighted |selected )?(?:tower|hero|label) say)|"
    r"how|why|kost|prijs|schade|beste|waarom|hoe|aanval|bereik|snelheid|wanneer)\b",
    re.I,
)
_GENERIC_LABELS = re.compile(r"\b(?:towers?|hero(?:es)?|rounds?)\b", re.I)


def with_picture(routed: RoutedTask, user_text: str) -> RoutedTask:
    """Refine a weak game hint only after decoding the actual image.

    A visible tower label can belong to any game. Keep named game entities,
    mechanics, strategy intake and independent routing signals authoritative.
    """
    if (
        routed.task is AITask.BTD6_ANSWER
        and _SCREEN_READING.search(user_text)
        and not _GAME_QUESTION.search(user_text)
    ):
        remaining = classify(_GENERIC_LABELS.sub(" ", user_text))
        if remaining.task is AITask.GENERAL_NL_ANSWER:
            return remaining
    return routed


__all__ = ["RoutedTask", "classify", "with_picture"]
