"""Content-free usage contract. Only canonical names from code belong here.

A scope follows asyncio child tasks. Discord entry points get deterministic
IDs, child attempts get fresh ones, and retries of a *write* keep their ID.
No database, Discord, service or network calls on the emission path.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal, get_args
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

Kind = Literal[
    "command",
    "interaction",
    "job",
    "task",
    "provider",
    "budget",
    "delivery",
    "sample",
    "stage",
]
Outcome = Literal[
    "ok",
    "denied",
    "blocked",
    "error",
    "timeout",
    "limited",
    "unavailable",
    "duplicate",
    "cancelled",
    "degraded",
    "cached",
]
Actor = Literal["member", "system", "unknown"]
Provider = Literal[
    "", "openai", "anthropic", "cloudflare", "youtube", "btd6", "paragon"
]
_LABEL = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_. -]{0,79}")
_MODEL = re.compile(
    r"(?:gpt-|claude-|o[134](?:-|$)|omni-moderation-|@cf/black-forest-labs/flux-)[a-zA-Z0-9_.-]{0,64}"
)


@dataclass(frozen=True)
class Scope:
    root: UUID
    guild: int | None
    actor: Actor


@dataclass(frozen=True)
class Event:
    event_id: UUID
    root: UUID
    occurred: datetime
    guild: int | None
    actor: Actor
    kind: Kind
    feature: str
    outcome: Outcome
    duration_ms: int | None = None
    provider: Provider = ""
    model: str = ""
    # SDK-reported fields. None means unreported, never inferred free.
    fresh: int | None = None
    cached: int | None = None
    written: int | None = None
    output: int | None = None
    input_total: int | None = None
    # Modeled generation units are separate from reservations in ai_image_usage.
    neuron_tenths: int | None = None
    rss_bytes: int | None = None
    pool_busy: int | None = None
    count: int = 1
    version: int = 1


_current: ContextVar[Scope | None] = ContextVar("usage_scope", default=None)
sink: Callable[[Event], None] | None = None


def identity(source: str, key: int | str | None) -> UUID:
    return uuid5(NAMESPACE_URL, f"superbot/{source}/{key}") if key else uuid4()


def discord_scope(snowflake: int | None, guild: int | None) -> Scope:
    return Scope(identity("discord", snowflake), guild, "member")


def begin_slash(snowflake: int, guild: int | None) -> None:
    """Installed in Discord's per-interaction task, inherited by completion."""
    _current.set(discord_scope(snowflake, guild))


@contextmanager
def bind(scope: Scope) -> Iterator[None]:
    token = _current.set(scope)
    try:
        yield
    finally:
        _current.reset(token)


def child(guild: int | None, actor: Actor = "unknown") -> Scope:
    parent = _current.get()
    if parent and (guild is None or parent.guild in (None, guild)):
        return Scope(
            parent.root,
            guild or parent.guild,
            actor if actor != "unknown" else parent.actor,
        )
    return Scope(uuid4(), guild, actor)


def quantity(value: object) -> int | None:
    return value if type(value) is int and 0 <= value < 2**63 else None


def record(
    kind: Kind,
    feature: str,
    outcome: Outcome = "ok",
    *,
    scope: Scope | None = None,
    unique: bool = False,
    started: float | None = None,
    provider: Provider = "",
    model: str = "",
    fresh: int | None = None,
    cached: int | None = None,
    written: int | None = None,
    output: int | None = None,
    input_total: int | None = None,
    neuron_tenths: int | None = None,
    rss_bytes: int | None = None,
    pool_busy: int | None = None,
    count: int = 1,
) -> None:
    if sink is None:
        return
    # Observability must never replace a handler result or its exception.
    with suppress(Exception):
        context = scope or _current.get() or child(None)
        if (
            kind not in get_args(Kind)
            or outcome not in get_args(Outcome)
            or provider not in get_args(Provider)
        ):
            return
        label = (
            feature
            if isinstance(feature, str) and _LABEL.fullmatch(feature)
            else "unknown"
        )
        safe_model = model if not model or _MODEL.fullmatch(model) else "other"
        sink(
            Event(
                event_id=identity(kind, context.root.hex) if unique else uuid4(),
                root=context.root,
                occurred=datetime.now(timezone.utc),
                guild=quantity(context.guild),
                actor=context.actor,
                kind=kind,
                feature=label,
                outcome=outcome,
                duration_ms=max(0, round((time.monotonic() - started) * 1000))
                if started is not None
                else None,
                provider=provider,
                model=safe_model,
                fresh=quantity(fresh),
                cached=quantity(cached),
                written=quantity(written),
                output=quantity(output),
                input_total=quantity(input_total),
                neuron_tenths=quantity(neuron_tenths),
                rss_bytes=quantity(rss_bytes),
                pool_busy=quantity(pool_busy),
                count=quantity(count) or 1,
            )
        )


@dataclass
class Observation:
    outcome: Outcome = "ok"
    fresh: int | None = None
    cached: int | None = None
    written: int | None = None
    output: int | None = None
    input_total: int | None = None
    neuron_tenths: int | None = None

    def http_status(self, status: int) -> None:
        if status == 429:
            self.outcome = "limited"
        elif status >= 400:
            self.outcome = "error"


@contextmanager
def observe(
    kind: Kind,
    feature: str,
    *,
    provider: Provider = "",
    model: str = "",
    unique: bool = False,
) -> Iterator[Observation]:
    """One completed operation, including exceptions and cancelled SDK awaits."""
    started = time.monotonic()
    obs = Observation()
    try:
        yield obs
    except asyncio.CancelledError:
        obs.outcome = "cancelled"
        raise
    except (TimeoutError, asyncio.TimeoutError):
        obs.outcome = "timeout"
        raise
    except Exception as exc:
        if obs.outcome == "ok":
            obs.outcome = "error"
            with suppress(Exception):
                if getattr(exc, "status_code", None) == 429:
                    obs.outcome = "limited"
                elif type(exc).__name__ == "APITimeoutError":
                    obs.outcome = "timeout"
        raise
    finally:
        record(
            kind,
            feature,
            obs.outcome,
            started=started,
            provider=provider,
            model=model,
            unique=unique,
            fresh=obs.fresh,
            cached=obs.cached,
            written=obs.written,
            output=obs.output,
            input_total=obs.input_total,
            neuron_tenths=obs.neuron_tenths,
        )


@contextmanager
def direct(interaction: object, feature: str) -> Iterator[Observation]:
    """One direct callback. Use fixed labels only, never Discord payloads.

    The same Discord identity as the router makes redelivery idempotent
    at the writer's existing storage boundary.
    """
    scope = discord_scope(
        getattr(interaction, "id", None), getattr(interaction, "guild_id", None)
    )
    with bind(scope), observe("interaction", feature, unique=True) as observation:
        yield observation


@contextmanager
def scheduled(
    feature: str, guild: int | None = None, *, claim: int | None = None
) -> Iterator[Observation]:
    """An actual run, isolated from the command that started a background loop."""
    scope = Scope(identity("job/" + feature, claim), guild, "system")
    with bind(scope), observe("job", feature, unique=True) as observation:
        yield observation


def committed(guild: int, feature: str, *, receipt: int | None = None) -> None:
    """One result after commit. Never count the two legs of a transfer separately.

    Only pass a durable, unique receipt when the domain has one. Other commits
    receive fresh event IDs. Storage retries reuse that ID, and multiple real
    results of one command must not collapse into the command's interaction ID.
    """
    scope = child(guild)
    if receipt is not None:
        scope = Scope(
            identity(f"result/{guild}/{feature}", receipt), guild, scope.actor
        )
    record("task", feature, scope=scope, unique=receipt is not None)
