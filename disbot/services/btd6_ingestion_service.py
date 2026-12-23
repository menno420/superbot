"""BTD6 ingestion orchestration service.

Drives the fetch → parse → store cycle for registered
BTD6 data sources.  DB writes go through utils.db.btd6_sources;
this module contains no raw SQL.

Each source fetch is protected by a per-(source_key, path_params_hash)
asyncio Lock.  The lock check is best-effort: if the lock is already
held when checked, the call is recorded as 'skipped' and returns
immediately.  The async with block below the check guarantees the
lock is always released on every exit path.

Dependency chains (e.g. CT index → CT tiles) are driven by
refresh_with_dependencies().  Child fetches use entity_key values
from the current index run's written_entity_keys — not stale DB rows.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

from services import (
    btd6_fact_store,
    btd6_fetch_service,
    btd6_patch_service,
    btd6_source_parser,
    btd6_source_registry,
)
from services import (  # noqa: F401  — triggers registration side-effects
    parsers as _parsers_pkg,
)
from utils.db import btd6_sources as btd6_sources_db

logger = logging.getLogger("bot.services.btd6_ingestion")


# ---------------------------------------------------------------------------
# Shared types
# ---------------------------------------------------------------------------


IngestionReason = Literal["scheduled", "manual", "dependency"]


@dataclass(frozen=True)
class IngestionResult:
    source_key: str
    status: Literal[
        "ok",
        "fetch_error",
        "parse_error",
        "store_error",
        "skipped",
        "disabled",
        "interrupted",
    ]
    fact_count: int
    duration_ms: int
    error_code: str | None
    run_id: int | None
    written_entity_keys: tuple[str, ...] = ()
    # Free-form exception detail from the failed step (e.g. the
    # ``EnvelopeError`` message from a parser). Persisted in the
    # ``btd6_ingestion_runs.error_message`` column; surfaced in the
    # admin refresh summary so operators don't have to grep the DB
    # to see why ``parse_exception`` fired.
    error_message: str | None = None
    # When each written event starts and ends (ms), for the kinds that have it.
    event_windows: dict[str, tuple[int, int]] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Per-(source_key, path_params_hash) lock registry
# ---------------------------------------------------------------------------

_locks: dict[tuple[str, str], asyncio.Lock] = {}
_locks_mutex = asyncio.Lock()


async def _lock_for(source_key: str, path_params_hash: str) -> asyncio.Lock:
    key = (source_key, path_params_hash)
    async with _locks_mutex:
        if key not in _locks:
            _locks[key] = asyncio.Lock()
        return _locks[key]


# ---------------------------------------------------------------------------
# Core refresh
# ---------------------------------------------------------------------------


async def refresh_source(
    source_key: str,
    *,
    path_params: dict[str, str] | None = None,
    reason: IngestionReason = "scheduled",
    started_by_user_id: int | None = None,
) -> IngestionResult:
    start_ms = time.monotonic()

    # 1. Resolve source row.
    source_row = await btd6_source_registry.get_by_key(source_key)
    if source_row is None:
        return IngestionResult(
            source_key=source_key,
            status="disabled",
            fact_count=0,
            duration_ms=0,
            error_code="source_not_registered",
            run_id=None,
        )

    # 2. Compute path_params_hash.
    if path_params is not None:
        path_params_hash = hashlib.sha256(
            json.dumps(path_params, sort_keys=True).encode(),
        ).hexdigest()
    else:
        path_params_hash = ""

    # 3. Best-effort lock check — not atomic; skipping is optimistic.
    lock = await _lock_for(source_key, path_params_hash)
    if lock.locked():
        run_id = await btd6_sources_db.insert_ingestion_run(
            source_key=source_key,
            status="skipped",
            triggered_by=reason,
            path_params_json=path_params,
            started_by_user_id=started_by_user_id,
        )
        return IngestionResult(
            source_key=source_key,
            status="skipped",
            fact_count=0,
            duration_ms=int((time.monotonic() - start_ms) * 1000),
            error_code=None,
            run_id=run_id,
        )

    async with lock:
        run_id = await btd6_sources_db.insert_ingestion_run(
            source_key=source_key,
            status="running",
            triggered_by=reason,
            path_params_json=path_params,
            started_by_user_id=started_by_user_id,
        )
        try:
            return await _run_ingestion(
                source_key=source_key,
                source_row=source_row,
                path_params=path_params,
                path_params_hash=path_params_hash,
                run_id=run_id,
                reason=reason,
                started_by_user_id=started_by_user_id,
                start_ms=start_ms,
            )
        except asyncio.CancelledError:
            duration_ms = int((time.monotonic() - start_ms) * 1000)
            await btd6_sources_db.update_ingestion_run(
                run_id,
                status="interrupted",
                finished_at=datetime.now(timezone.utc),
                duration_ms=duration_ms,
                error_code="task_cancelled",
            )
            raise


async def _run_ingestion(
    *,
    source_key: str,
    source_row: dict[str, Any],
    path_params: dict[str, str] | None,
    path_params_hash: str,
    run_id: int,
    reason: str,
    started_by_user_id: int | None,
    start_ms: float,
) -> IngestionResult:
    source_id = int(source_row["id"])

    def _elapsed() -> int:
        return int((time.monotonic() - start_ms) * 1000)

    async def _fail(
        status: str,
        error_code: str,
        error_message: str | None = None,
        status_code: int | None = None,
    ) -> IngestionResult:
        await btd6_sources_db.update_ingestion_run(
            run_id,
            status=status,
            finished_at=datetime.now(timezone.utc),
            duration_ms=_elapsed(),
            error_code=error_code,
            error_message=error_message,
            status_code=status_code,
        )
        return IngestionResult(
            source_key=source_key,
            status=status,  # type: ignore[arg-type]
            fact_count=0,
            duration_ms=_elapsed(),
            error_code=error_code,
            run_id=run_id,
            error_message=error_message,
        )

    # 5. Fetch.
    try:
        fetch_result = await btd6_fetch_service.fetch(
            source_key,
            path_params=path_params,
        )
    except btd6_fetch_service.BTD6FetchRefusedError as err:
        return await _fail("disabled", err.reason)
    except btd6_fetch_service.BTD6FetchHTTPError as err:
        return await _fail(
            "fetch_error",
            str(err.status_code),
            status_code=err.status_code,
        )
    except Exception as err:
        # A timeout has no text of its own, so always name the kind of error.
        detail = f"{type(err).__name__}: {err}".removesuffix(": ")
        return await _fail("fetch_error", "unexpected_fetch_error", detail)

    # 6. Keep the raw page only when it could not be read: it is there to find out
    # why, nothing else uses it, and a copy of every page filled the database.
    async def _fail_parse(code: str, message: str | None = None) -> IngestionResult:
        try:
            await btd6_sources_db.insert_source_snapshot(
                source_id=source_id,
                status_code=fetch_result.status_code,
                raw_body_hash=fetch_result.raw_body_hash,
                raw_body=fetch_result.raw_body,
            )
        except Exception:
            logger.warning(
                "snapshot write failed for %s run %d",
                source_key,
                run_id,
                exc_info=True,
            )
        return await _fail("parse_error", code, message)

    # 7. Look up parser.
    parser = btd6_source_parser.get(source_key)
    if parser is None:
        return await _fail_parse("no_parser")

    # 8. JSON-decode body.
    try:
        payload = json.loads(fetch_result.raw_body)
    except json.JSONDecodeError:
        return await _fail_parse("invalid_json")

    # 9. Parse.
    try:
        facts = parser.parse(payload, game_version=None, path_params=path_params)
    except Exception as err:
        return await _fail_parse("parse_exception", str(err))

    # 10. Store. ``patch_notes`` sources own a dedicated table
    # (btd6_patch_notes, read by btd6_knowledge_api.get_patch_notes), so
    # route them through btd6_patch_service rather than the generic fact
    # store. The version strings double as written_entity_keys.
    source_kind = str(source_row.get("source_kind") or "")
    windows: dict[str, tuple[int, int]] = {}
    try:
        if source_kind == "patch_notes":
            written_keys = tuple(
                await btd6_patch_service.store_parsed_notes(
                    facts,
                    source_id=source_id,
                ),
            )
            fact_count = len(written_keys)
        else:
            results = await btd6_fact_store.store_facts(
                facts,
                default_source_id=source_id,
            )
            fact_count = len(results)
            written_keys = tuple(r.entity_key for r in results)
            windows = _event_windows(facts)
    except Exception as err:
        return await _fail("store_error", "store_exception", str(err))

    # 11. Update run to ok.
    duration_ms = _elapsed()
    await btd6_sources_db.update_ingestion_run(
        run_id,
        status="ok",
        finished_at=datetime.now(timezone.utc),
        duration_ms=duration_ms,
        fact_count=fact_count,
        raw_body_hash=fetch_result.raw_body_hash,
        status_code=fetch_result.status_code,
        path_params_hash=path_params_hash or None,
    )

    # 12. Return result.
    return IngestionResult(
        source_key=source_key,
        status="ok",
        fact_count=fact_count,
        duration_ms=duration_ms,
        error_code=None,
        run_id=run_id,
        written_entity_keys=written_keys,
        event_windows=windows,
    )


def _event_windows(facts: list[dict[str, Any]]) -> dict[str, tuple[int, int]]:
    """Start and end of every fact that is an event with a known time."""
    windows = {}
    for fact in facts:
        body = fact.get("body_json") or {}
        start, end = body.get("start_ms"), body.get("end_ms")
        if isinstance(start, int) and isinstance(end, int):
            windows[str(fact["entity_key"])] = (start, end)
    return windows


# ---------------------------------------------------------------------------
# Dependency chains
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _DependencySpec:
    child_source: str
    path_param_builder: Callable[[str], dict[str, str]]
    # Cap on the number of parent entity_keys expanded into child runs.
    # ``None`` means no cap — use only when the upstream fanout is
    # bounded by the API itself (e.g. ``nk_btd6_maps`` always returns
    # 3 filter names).
    max_child_keys: int | None = None
    # Leaderboards: an event that has not started has no scores to ask for.
    started_only: bool = False


def _child_keys(
    spec: _DependencySpec,
    parent: IngestionResult,
    now_ms: float,
) -> list[str]:
    """Which of the parent's entries to expand, the most useful first.

    The API lists events weeks ahead, newest first, so the plain first few are all
    still to come. What runs now goes first, then what is closest to now. Entries
    without a time (maps, challenges) keep the API's order.
    """

    def away(key: str) -> float:
        start, end = parent.event_windows.get(key, (0, now_ms))
        return max(start - now_ms, now_ms - end, 0)

    keys = [
        key
        for key in parent.written_entity_keys
        if not spec.started_only or parent.event_windows.get(key, (0, 0))[0] <= now_ms
    ]
    return sorted(keys, key=away)[: spec.max_child_keys]


# Two-level chains (parent → filter → one) use one entry per hop;
# ``refresh_with_dependencies`` is recursive (depth cap ``_MAX_DEPTH``)
# so the leaf source is reached in a single supervisor cycle.
#
# ``difficulty="standard"`` / ``"easy"`` defaults are documented limitations:
# the boss / odyssey metadata endpoints require a difficulty in the path,
# and a richer multi-difficulty fan-out needs a typed path-param builder
# that is deferred to a follow-up PR.
_DEPENDENCY_CHAINS: dict[str, list[_DependencySpec]] = {
    # CT: 1-level (parent → per-tile child).
    "nk_btd6_ct": [
        _DependencySpec(
            child_source="nk_btd6_ct_tiles",
            path_param_builder=lambda ct_id: {"ctID": ct_id},
        ),
    ],
    # Maps: 2-level (parent → filter → one).
    "nk_btd6_maps": [
        _DependencySpec(
            child_source="nk_btd6_maps_filter",
            path_param_builder=lambda filter_name: {"mapFilter": filter_name},
        ),
    ],
    "nk_btd6_maps_filter": [
        _DependencySpec(
            child_source="nk_btd6_maps_one",
            path_param_builder=lambda map_id: {"mapID": map_id},
            max_child_keys=10,
        ),
    ],
    # Challenges: same 2-level shape as maps.
    "nk_btd6_challenges": [
        _DependencySpec(
            child_source="nk_btd6_challenges_filter",
            path_param_builder=lambda filter_name: {
                "challengeFilter": filter_name,
            },
        ),
    ],
    "nk_btd6_challenges_filter": [
        _DependencySpec(
            child_source="nk_btd6_challenges_one",
            path_param_builder=lambda ch_id: {"challengeID": ch_id},
            max_child_keys=10,
        ),
    ],
    # Races: 1-level fan-out into two child kinds (metadata + leaderboard).
    "nk_btd6_races": [
        _DependencySpec(
            child_source="nk_btd6_races_metadata",
            path_param_builder=lambda race_id: {"raceID": race_id},
            max_child_keys=5,
        ),
        _DependencySpec(
            child_source="nk_btd6_races_leaderboard",
            path_param_builder=lambda race_id: {"raceID": race_id},
            max_child_keys=3,
            started_only=True,
        ),
    ],
    # Bosses: 1-level; difficulty hardcoded (see deferred list above).
    # Leaderboard fan-out is standard solo only (matches the slash-UX
    # default in /btd6 leaderboard boss). Elite / multi-team-size
    # combos are deferred until ingestion fan-out supports them.
    "nk_btd6_bosses": [
        _DependencySpec(
            child_source="nk_btd6_bosses_metadata",
            path_param_builder=lambda boss_id: {
                "bossID": boss_id,
                "difficulty": "standard",
            },
            max_child_keys=5,
        ),
        _DependencySpec(
            child_source="nk_btd6_bosses_leaderboard",
            path_param_builder=lambda boss_id: {
                "bossID": boss_id,
                "type": "standard",
                "teamSize": "1",
            },
            max_child_keys=3,
            started_only=True,
        ),
    ],
    # Odyssey: 1-level; difficulty hardcoded.
    "nk_btd6_odyssey": [
        _DependencySpec(
            child_source="nk_btd6_odyssey_diff",
            path_param_builder=lambda odyssey_id: {
                "odysseyID": odyssey_id,
                "difficulty": "easy",
            },
            max_child_keys=5,
        ),
    ],
    # Events: parent-only — no child parsers exist.
}


# Recursion cap. Depth 0 = top-level parent; depth 1 = first child level;
# depth 2 = the leaf in the two-level chains (maps_one, challenges_one).
# Guard is placed AFTER child execution at this depth so the leaf runs.
_MAX_DEPTH = 2


async def refresh_with_dependencies(
    source_key: str,
    *,
    path_params: dict[str, str] | None = None,
    reason: IngestionReason = "scheduled",
    started_by_user_id: int | None = None,
    _depth: int = 0,
) -> list[IngestionResult]:
    """Refresh a source and recursively expand declared dependency chains.

    Child fetches use entity_key values from the current parent run —
    not stale DB rows — so only IDs present in the latest fetch are
    expanded. Recursion is capped at ``_MAX_DEPTH`` so the two-level
    chains (parent → filter → one) reach the leaf but can't run away.

    The ``_depth`` kwarg is internal; callers must not pass it.

    Child runs always record ``reason="dependency"`` (independent of the
    parent's reason). Operator attribution flows through
    ``started_by_user_id``, which is propagated unchanged at every depth.
    This keeps ``triggered_by`` meaning "this run's role" and lets audit
    queries distinguish operator-initiated child fan-out from a child
    that was scheduled as part of a cron cycle.
    """
    results: list[IngestionResult] = []
    parent_result = await refresh_source(
        source_key,
        path_params=path_params,
        reason=reason,
        started_by_user_id=started_by_user_id,
    )
    results.append(parent_result)
    if parent_result.status != "ok":
        return results
    if _depth >= _MAX_DEPTH:
        logger.debug(
            "btd6 ingestion chain depth cap reached at %s (depth=%d)",
            source_key,
            _depth,
        )
        return results
    for spec in _DEPENDENCY_CHAINS.get(source_key, []):
        for entity_key in _child_keys(spec, parent_result, time.time() * 1000):
            child_results = await refresh_with_dependencies(
                spec.child_source,
                path_params=spec.path_param_builder(entity_key),
                reason="dependency",
                started_by_user_id=started_by_user_id,
                _depth=_depth + 1,
            )
            results.extend(child_results)
    if _depth == 0:
        logger.info(
            "btd6 ingestion chain parent=%s total=%d",
            source_key,
            len(results),
        )
    return results


async def refresh_source_or_dependencies(
    source_key: str,
    *,
    reason: IngestionReason = "scheduled",
    started_by_user_id: int | None = None,
) -> list[IngestionResult]:
    """Single public entry point for command surfaces.

    Sources with a declared dependency chain go through
    :func:`refresh_with_dependencies` (returning parent + children);
    others return a one-item list with the direct refresh result. Unknown
    source keys yield a structured ``status="disabled"`` /
    ``error_code="source_not_registered"`` result rather than raising.
    """
    if source_key in _DEPENDENCY_CHAINS:
        return await refresh_with_dependencies(
            source_key,
            reason=reason,
            started_by_user_id=started_by_user_id,
        )
    return [
        await refresh_source(
            source_key,
            reason=reason,
            started_by_user_id=started_by_user_id,
        ),
    ]


__all__ = [
    "IngestionReason",
    "IngestionResult",
    "refresh_source",
    "refresh_source_or_dependencies",
    "refresh_with_dependencies",
]
