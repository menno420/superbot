"""The review of the latest whole draft: does it hold, and can the game run it."""

from __future__ import annotations

from typing import Any

from services.adventure.imagination import decode, prompts
from services.adventure.imagination.contract import PROPOSE, Request, scrub, view
from services.adventure.imagination.effects import MOVES, checked, ops

VERDICTS = ("accept", "revise", "unmodelled")
MAX_REASONS = 8
_CHECKS = {
    "costs_cancelled": "A cost cancelled by another power",
    "loopholes": "Loophole",
    "synergies": "Powers together",
}
_HEADLINES = {
    "accept": "This holds together.",
    "revise": "This needs another pass.",
    "unmodelled": "Worth playing with, but the game can't run all of it yet.",
}
_STORY_ONLY = "None of this changes what you can do in play yet."

_TASK = """\
Review the whole draft as it is now. Only its current text counts; an earlier \
objection that the new text answers is gone, and you say so.

Judge two things apart. Does the fiction hold together: internal consistency, not \
real physics. Can the game run it: only the ops in allowed_ops exist. A persuasive \
argument can settle the first and never the second.

Review the combined build, not each power alone. costs_cancelled: a drawback that \
another power removes. loopholes: a rule that only holds through a very unlikely \
escape. synergies: powers that multiply each other. Write an empty string where there \
is nothing. Stacking powers is allowed when the price is real and reachable in play: \
an elemental drawing on every element at once may grow stronger and risk consuming \
itself. A weakness that never matters is not a price. Invincibility may be argued \
for; never invent a counter the player did not agree to, and never promise it will \
work in play.

verdict accept: it holds and needs nothing the game lacks. revise: name what to \
change, as short reasons. unmodelled: it may hold, but needs something not in \
allowed_ops; list each such thing in unmodelled.

When draft.powers exists, those are the mechanics the player asks for. accept then \
means the fiction holds and every one of them is justified: list each once in \
effects. Other wishes in the prose stay story only; name them in unmodelled without \
refusing the draft for them.

effects: only ops from allowed_ops, target "self", source "innate" or an ability id \
from the draft; may be empty. party_questions: what the group of players has to \
decide, such as a power level."""


def _offered(request: Request) -> list[str]:
    return [o for o in ops(request) if o not in MOVES]


def prompt(request: Request) -> dict[str, Any]:
    view(request.scene)  # a wrong scene is refused before a call is spent
    offered = _offered(request)
    return prompts.build(
        "review",
        request,
        _TASK,
        scrub(
            {
                "draft": request.draft,
                "history": request.history,
                "player_says": request.text,
                "allowed_ops": offered,
            },
        ),
        {
            "verdict": prompts.words(list(VERDICTS)),
            "summary": prompts.STRING,
            **dict.fromkeys(_CHECKS, prompts.STRING),
            "reasons": prompts.strings(),
            "effects": prompts.effects(offered),
            "unmodelled": prompts.strings(),
            "party_questions": prompts.strings(),
        },
        tokens=1200,
        seconds=30.0,
    )


async def read(request: Request, raw: Any) -> tuple[str, str, dict[str, Any], str]:
    answer = decode.fields(
        raw,
        "verdict",
        "summary",
        *_CHECKS,
        "reasons",
        "effects",
        "unmodelled",
        "party_questions",
    )
    verdict = decode.pick(answer["verdict"], VERDICTS)
    summary = decode.text(answer["summary"], 400)
    reasons = decode.texts(answer["reasons"], 6, 300)
    for name, label in _CHECKS.items():
        if found := decode.text(answer[name], 300, empty=True):
            reasons.append(f"{label}: {found}")
    missing = decode.texts(answer["unmodelled"], 5, 200)
    proposed = checked(request, view(request.scene), answer["effects"], review=True)
    asked = request.draft.get("powers")
    story_only = "The game can't run this yet"
    if isinstance(asked, list):
        # Declared mechanics: all of them are justified, or it is not accepted.
        story_only = "Story only, the game won't run it"
        wanted = [p for p in asked if isinstance(p, str)]
        left = [p for p in wanted if p not in {e["op"] for e in proposed}]
        if verdict == "accept" and left:
            verdict = "revise"
            reasons.insert(0, f"Not yet justified: {', '.join(left)[:200]}")
        proposed = [e for e in proposed if e["op"] in wanted]
    elif missing and verdict == "accept":
        verdict = "unmodelled"  # it can't be both
    limits = [f"{story_only}: {m}" for m in missing]
    limits += [
        f"For your group to decide: {q}"
        for q in decode.texts(answer["party_questions"], 3, 200)
    ]
    # What can't be run and what the group decides must survive the cut.
    limits = limits[:MAX_REASONS]
    effects = proposed if verdict == "accept" else []
    message = f"{_HEADLINES[verdict]} {summary}"
    if verdict == "accept" and not effects:
        message = f"{message} {_STORY_ONLY}"
    data = {
        "verdict": verdict,
        "reasons": reasons[: MAX_REASONS - len(limits)] + limits,
        "effects": effects,
    }
    return PROPOSE, message, data, ""
