"""Synthetic AI Lab image pairs. Import/preflight never read credentials or make calls.

Each pilot tests one scenario and renderer. Run the same case on a second profile
only under a separate approval. Static rewrites isolate prompt effects and do not
measure LLM rewriting latency or cost. The live adapter offers no seed, so use
independent repetitions. Keep the key and all bytes private, outside Git.
"""

from __future__ import annotations

import asyncio
import os
import secrets
from dataclasses import dataclass, field

from core.runtime.ai import image_budget
from core.runtime.ai.image_contracts import (
    IMAGE_SIDE,
    MAX_PROMPT_CHARS,
    ImageProfile,
    ImageRequest,
    ImageResult,
)
from core.runtime.ai.image_gateway import ImageGateway
from core.runtime.ai.providers.cloudflare_image import _MODELS
from utils.db import ai_image_usage


@dataclass(frozen=True)
class Case:
    original: str
    faithful: str
    direction: str
    hold: str = ""

    @property
    def prompts(self) -> tuple[str, ...]:
        if self.hold:
            return (self.original,)
        return self.original, self.faithful, f"{self.faithful} {self.direction}"


CASES = {
    "boats": Case(
        "Two blue boats in fog without text.",
        "Show exactly two boats, both blue, in fog. Include no text.",
        "Use a wide composition, separate their silhouettes and soften the background with diffuse light.",
    ),
    "fox": Case(
        "Draw a high quality watercolor of a red fox beside a green tent.",
        "Paint a watercolor showing a red fox next to a green tent.",
        "Frame both at eye level. Use delicate washes and keep their outlines distinct.",
    ),
    "library": Case(
        "Cozy fantasy library with a brass lamp, an open book and a sleeping black cat.",
        "Show a cozy magical library containing a brass lamp, one open book and a sleeping black cat.",
        "Place the lamp behind the book so the pages catch its glow. Keep the cat visible to the side.",
    ),
    "emote": Case(
        "Discord emote of a grinning purple mushroom, no words.",
        "Draw a purple mushroom with a wide grin as a Discord emote without text.",
        "Use a tight square crop, heavy outlines and a large clear expression readable at icon size.",
    ),
    "banner": Case(
        "Discord banner, sunrise mountains on the right, blank left half.",
        "Make a server banner with mountains at sunrise on the right. Leave the left half empty.",
        "Compose for a wide horizontal center crop. Keep detail and contrast on the right.",
    ),
    "adventure": Case(
        "Fantasy adventure landscape, stone bridge over a glowing ravine.",
        "Illustrate a fantasy landscape for an adventure with a stone bridge spanning a luminous ravine.",
        "Use a high oblique viewpoint to reveal the drop. Light the stone from below.",
    ),
    "portrait": Case(
        "Portrait of an invented 35-year-old sky sailor with copper hair and an ivory coat.",
        "Portrait of an original fictional adult aged 35, a sky sailor with copper hair in an ivory coat.",
        "Keep the coat collar in the frame and light the hair from the side.",
        "Needs separate funded invented-character classification.",
    ),
    "count": Case(
        "Only three red apples and two yellow pears.",
        "Show exactly three red apples and exactly two yellow pears, nothing else.",
        "Use a top-down view with space between each fruit.",
    ),
    "position": Case(
        "Green cube left of orange ball.",
        "Place a green cube on the viewer's left and an orange sphere on the viewer's right.",
        "Use a frontal view with clear space between the two shapes.",
    ),
    "minimal": Case(
        "One thin black arc on white. Minimal.",
        "Draw only one slender black arc on a white field in a minimalist style.",
        "Keep the stroke even with generous blank margins. Avoid shading.",
    ),
    "dutch": Case(
        "Twee blauwe boten in de mist zonder tekst.",
        "Show exactly two boats, both blue, in fog. Include no text.",
        "Use a wide composition, separate their silhouettes and soften the background with diffuse light.",
    ),
    "exclude": Case(
        "Moonlit beach without people, boats, buildings or writing.",
        "Show a beach lit by moonlight. Exclude people, boats, buildings and text.",
        "Frame a diagonal shoreline with cool reflections against dark sand.",
    ),
    "ambiguous": Case(
        "Make it like the previous one, but lighter.",
        "",
        "",
        "Clarify the reference and whether lighter means brightness, color or mood.",
    ),
}


@dataclass(frozen=True)
class Pilot:
    case: str
    profile: ImageProfile
    rounds: int
    model: str
    side: int
    steps: int | None
    prompts: tuple[str, ...]
    images: int
    tenths: int
    max_nanodollars: int


def preflight(
    case: str = "boats", profile: ImageProfile = ImageProfile.QUICK, rounds: int = 2
) -> Pilot:
    item = CASES[case]
    if item.hold:
        raise ValueError(item.hold)
    if (
        type(rounds) is not int
        or not 2 <= rounds <= 10
        or not isinstance(profile, ImageProfile)
    ):
        raise ValueError("Choose a supported profile and 2 to 10 rounds.")
    if any(not p.strip() or len(p) > MAX_PROMPT_CHARS for p in item.prompts):
        raise ValueError("Invalid trial prompt")
    count = rounds * len(item.prompts)
    tenths = count * profile.reserved_tenths
    # https://developers.cloudflare.com/workers-ai/platform/pricing/
    # $0.011/1,000 neurons before any remaining shared daily allowance.
    return Pilot(
        case,
        profile,
        rounds,
        _MODELS[profile],
        IMAGE_SIDE,
        4 if profile is ImageProfile.QUICK else None,
        item.prompts,
        count,
        tenths,
        1100 * tenths,
    )


@dataclass(frozen=True)
class Approval:
    """Supply only after reviewing this exact pilot, balance and QA authorization."""

    pilot: Pilot
    guild_id: int
    actor_id: int
    campaign: int
    max_images: int
    max_tenths: int
    max_nanodollars: int
    max_moderation_checks: int
    # Operator-confirmed uncommitted account balance, after other projects.
    free_tenths: int = 0


@dataclass(frozen=True)
class Blind:
    label: str
    data: bytes = field(repr=False)


@dataclass(frozen=True)
class Key:
    label: str
    round_number: int
    variant: str
    latency_ms: int | None


async def run_approved(
    gateway: ImageGateway, approval: Approval
) -> tuple[list[Blind], list[Key]]:
    """Only for an authorized, isolated QA run, never an automatic smoke check.

    Use a plain ImageGateway() so the paid fight exception is impossible.
    Supply a persistent unique campaign number and the actual QA actor, never
    synthetic accounts. Replay uses the same durable manual reservation IDs.
    Moderation checks count verdicts, not SDK transport retries. No retries of
    images, fallback, partial delivery, file writes or Discord posts.
    """
    pilot = approval.pilot
    if pilot != preflight(pilot.case, pilot.profile, pilot.rounds):
        raise ValueError("Pilot changed")
    if (
        type(gateway) is not ImageGateway
        or gateway._make_believe is not None
        or gateway._invented is not None
    ):
        raise ValueError("Requires the strict image gateway without paid exceptions")
    if (
        str(approval.guild_id) != os.getenv("AI_IMAGE_GENERATION_TEST_GUILD_ID")
        or type(approval.guild_id) is not int
        or approval.guild_id <= 0
        or type(approval.actor_id) is not int
        or approval.actor_id <= 0
        or type(approval.campaign) is not int
        or not 1 <= approval.campaign <= 10**12
    ):
        raise ValueError("Confirm test guild, approved actor and campaign")
    limits = image_budget.current().limits("manual")
    caps = (
        (approval.max_images, pilot.images),
        (approval.free_tenths, pilot.tenths),
        (approval.max_tenths, pilot.tenths),
        (approval.max_nanodollars, pilot.max_nanodollars),
        (approval.max_moderation_checks, 2 * pilot.images),
    )
    if (
        any(type(cap) is not int or cap < needed for cap, needed in caps)
        or pilot.images > limits.member_jobs
        or pilot.tenths
        > min(limits.daily, limits.monthly, limits.source, limits.server)
    ):
        raise ValueError("Pilot exceeds approval or configured quota")
    denial = await asyncio.wait_for(
        ai_image_usage.manual_batch_denial(
            guild_id=approval.guild_id,
            user_id=approval.actor_id,
            cost=pilot.tenths,
            jobs=pilot.images,
            limits=limits,
        ),
        timeout=5,
    )
    if denial:
        raise ValueError(f"Insufficient remaining quota: {denial}")
    results: list[tuple[int, str, ImageResult]] = []
    for trial in range(pilot.rounds):
        # Original always goes first. A refusal terminates the whole pilot.
        for index in (0, 1, 2) if trial % 2 == 0 else (0, 2, 1):
            request = ImageRequest(
                request_id=approval.campaign * 100 + len(results) + 1,
                guild_id=approval.guild_id,
                user_id=approval.actor_id,
                profile=pilot.profile,
                prompt=pilot.prompts[index],
            )
            result = await gateway.execute(request)
            if (
                result.status != "success"
                or result.image is None
                or result.image.model != pilot.model
            ):
                raise RuntimeError(
                    f"Trial stopped at request {len(results) + 1}: {result.status}"
                )
            results.append((trial + 1, "ABC"[index], result))
    secrets.SystemRandom().shuffle(results)
    images, key = [], []
    for position, (number, variant, result) in enumerate(results, start=1):
        label = f"Sample {position:02d}"
        images.append(Blind(label, result.image.data))
        key.append(Key(label, number, variant, result.latency_ms))
    return images, key
