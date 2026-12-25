"""Automation mutation pipeline — Phase 9g / Track 6 PR 16.

The canonical write path for ``automation_rules``. Mirrors the
7-step contract from
:class:`services.binding_mutation.BindingMutationPipeline`:

  1. Input validation       — config keys match the registry's
                              ``required_config_keys``; schedule
                              syntax sanity-checked.
  2. Authority validation   — actor must be the guild owner (or
                              ``actor_type='system'`` for setup
                              templates).
  3. Read previous state    — for the audit row's prev_value.
  4. DB write + audit       — single asyncpg transaction via
                              :mod:`utils.db.automation`.
  5. Cache invalidation     — no-op in v1; the scheduler polls
                              every 30 s so there is no in-process
                              cache to invalidate. Documented
                              here for shape parity.
  6. Event emission         — ``automation.rule_changed`` +
                              ``audit.action_recorded`` via the
                              Track 1 shared publisher.
  7. Return result          — with mutation_id for cross-pipeline
                              correlation.

Any rule, by its id:

* :meth:`create_rule`   — insert + emit + audit.
* :meth:`set_enabled`   — switch an existing rule on or off.
* :meth:`delete_rule`   — delete the rule (cascades to runs).

Posts on a schedule (:mod:`services.scheduled_posts`), for the screens:

* :meth:`save_post`, :meth:`switch`, :meth:`delete` and :meth:`set_zone`.

Switching on always works out the next moment, whichever way it is asked: a
timed rule without one never runs.

Authority model: the first three are owner-only. The posts need the
capability ``server_management.posts.configure``, which every administrator
has until the server takes it away; they reach no other kind of rule.
``actor_type`` literals match the existing rollout pipeline:

* ``platform_owner`` — actor_id must be the guild's owner.
* ``system``         — for CI seeds and the setup wizard's
                       template-application path. ``actor_id`` may
                       be None.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Any

import discord

from services import scheduled_posts
from services.audit_events import emit_audit_action
from services.automation_registry import (
    KNOWN_ACTION_KINDS,
    KNOWN_TRIGGER_KINDS,
    UNSUPPORTED_INSTALLABLE_ACTION_KINDS,
    UNSUPPORTED_INSTALLABLE_TRIGGER_KINDS,
    validate_action_config,
    validate_trigger_config,
)
from services.scheduled_posts import PostError
from utils import db as database
from utils import schedule_times
from utils.db import automation as db
from utils.settings_keys import SERVER_TIME_ZONE

logger = logging.getLogger("bot.services.automation_mutation")

EVT_AUTOMATION_RULE_CHANGED = "automation.rule_changed"

_ALLOWED_ACTOR_TYPES: frozenset[str] = frozenset({"platform_owner", "system"})

#: Saving the same new post again within this time is a double click, not a mistake.
_DOUBLE_CLICK = timedelta(minutes=1)

#: Runs whose message is in the channel, or may be.
_WENT_OUT = ("running", "success", "unknown")


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class AutomationMutationError(Exception):
    """Base class for failures from :class:`AutomationMutationPipeline`."""


class InvalidAutomationConfigError(AutomationMutationError):
    """Trigger / action config validation failed."""


class UnauthorizedAutomationMutationError(AutomationMutationError):
    """Actor below the required tier."""


class UnknownAutomationRuleError(AutomationMutationError):
    """``rule_id`` does not exist for the guild."""


# ---------------------------------------------------------------------------
# Result
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AutomationMutationResult:
    mutation_id: str
    rule_id: int
    guild_id: int
    mutation_type: str  # "create" / "set_enabled" / "delete"
    name: str
    trigger_kind: str | None
    action_kind: str | None
    prev_enabled: bool | None
    new_enabled: bool | None
    committed_at: datetime
    event_emitted: bool


@dataclass(frozen=True)
class PostSaved:
    rule_id: int
    name: str
    next_run_at: datetime | None  # None: it is switched off, or it went out already
    notes: tuple[str, ...]  # words worth showing next to "Saved"


@dataclass(frozen=True)
class ZoneChanged:
    zone: str
    stopped: tuple[str, ...]  # switched off, they need a new time: it is past there


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------


class AutomationMutationPipeline:
    """Owner-gated, audit-emitting writer for ``automation_rules``.

    Stateless; instantiate once or per-call.
    """

    async def create_rule(
        self,
        *,
        guild_id: int,
        guild_owner_id: int,
        name: str,
        trigger_kind: str,
        action_kind: str,
        trigger_config: dict[str, Any] | None = None,
        action_config: dict[str, Any] | None = None,
        schedule: str | None = None,
        timezone_str: str = "UTC",
        actor_id: int | None,
        actor_type: str = "platform_owner",
    ) -> AutomationMutationResult:
        # 1. Input validation.
        self._validate_kinds(trigger_kind, action_kind)
        if trigger_kind in UNSUPPORTED_INSTALLABLE_TRIGGER_KINDS:
            raise InvalidAutomationConfigError(
                f"trigger_kind {trigger_kind!r} is known but not installable yet: "
                "nothing starts it.",
            )
        if action_kind in UNSUPPORTED_INSTALLABLE_ACTION_KINDS:
            raise InvalidAutomationConfigError(
                f"action_kind {action_kind!r} is known but not built yet.",
            )
        errors = list(
            validate_trigger_config(trigger_kind, trigger_config or {}),
        ) + list(validate_action_config(action_kind, action_config or {}))
        if errors:
            raise InvalidAutomationConfigError("; ".join(errors))

        # 2. Authority validation.
        self._validate_actor(
            actor_type=actor_type,
            actor_id=actor_id,
            guild_owner_id=guild_owner_id,
        )

        # 3. Read previous (none — create path).
        mutation_id = str(uuid.uuid4())

        # 4. DB write.
        try:
            rule_id = await db.insert_rule(
                guild_id=guild_id,
                name=name,
                trigger_kind=trigger_kind,
                action_kind=action_kind,
                trigger_config=trigger_config or {},
                action_config=action_config or {},
                schedule=schedule,
                timezone=timezone_str,
                created_by=actor_id,
            )
        except Exception:
            logger.exception(
                "AutomationMutationPipeline.create_rule: insert failed for "
                "guild=%d name=%r",
                guild_id,
                name,
            )
            raise

        committed_at = _now_utc()

        # 5. (No cache to invalidate; scheduler polls.)

        # 6. Events.
        event_emitted = await self._emit_event(
            mutation_id=mutation_id,
            rule_id=rule_id,
            guild_id=guild_id,
            mutation_type="create",
            name=name,
            committed_at=committed_at,
        )
        await emit_audit_action(
            mutation_id=mutation_id,
            subsystem="automation",
            mutation_type="create_rule",
            target=f"rule:{name}",
            scope="guild",
            guild_id=guild_id,
            prev_value=None,
            new_value=f"{trigger_kind}->{action_kind}",
            actor_id=actor_id,
            actor_type=actor_type,
            occurred_at=committed_at,
        )

        # 7. Return.
        return AutomationMutationResult(
            mutation_id=mutation_id,
            rule_id=rule_id,
            guild_id=guild_id,
            mutation_type="create",
            name=name,
            trigger_kind=trigger_kind,
            action_kind=action_kind,
            prev_enabled=None,
            new_enabled=False,
            committed_at=committed_at,
            event_emitted=event_emitted,
        )

    async def set_enabled(
        self,
        *,
        guild_id: int,
        guild_owner_id: int,
        rule_id: int,
        enabled: bool,
        actor_id: int | None,
        actor_type: str = "platform_owner",
    ) -> AutomationMutationResult:
        # 2. Authority.
        self._validate_actor(
            actor_type=actor_type,
            actor_id=actor_id,
            guild_owner_id=guild_owner_id,
        )
        # 3 + 4. Read previous and write, in one transaction.
        async with database.transaction() as conn:
            existing = await self._rule_of(guild_id, rule_id, conn)
            prev_enabled = bool(existing.get("enabled"))
            try:
                changed = await self._turn(existing, enabled, conn)
            except PostError as exc:
                raise InvalidAutomationConfigError(exc.words) from exc

        mutation_id = str(uuid.uuid4())
        if not changed:
            # No-op; still emit an audit row so the trail is honest.
            committed_at = _now_utc()
            await emit_audit_action(
                mutation_id=mutation_id,
                subsystem="automation",
                mutation_type="set_enabled",
                target=f"rule:{existing['name']}",
                scope="guild",
                guild_id=guild_id,
                prev_value=str(prev_enabled),
                new_value=str(enabled),
                actor_id=actor_id,
                actor_type=actor_type,
                occurred_at=committed_at,
            )
            return AutomationMutationResult(
                mutation_id=mutation_id,
                rule_id=rule_id,
                guild_id=guild_id,
                mutation_type="set_enabled",
                name=existing["name"],
                trigger_kind=existing["trigger_kind"],
                action_kind=existing["action_kind"],
                prev_enabled=prev_enabled,
                new_enabled=enabled,
                committed_at=committed_at,
                event_emitted=False,
            )

        committed_at = _now_utc()

        # 6. Events.
        event_emitted = await self._emit_event(
            mutation_id=mutation_id,
            rule_id=rule_id,
            guild_id=guild_id,
            mutation_type="set_enabled",
            name=existing["name"],
            committed_at=committed_at,
        )
        await emit_audit_action(
            mutation_id=mutation_id,
            subsystem="automation",
            mutation_type="set_enabled",
            target=f"rule:{existing['name']}",
            scope="guild",
            guild_id=guild_id,
            prev_value=str(prev_enabled),
            new_value=str(enabled),
            actor_id=actor_id,
            actor_type=actor_type,
            occurred_at=committed_at,
        )

        return AutomationMutationResult(
            mutation_id=mutation_id,
            rule_id=rule_id,
            guild_id=guild_id,
            mutation_type="set_enabled",
            name=existing["name"],
            trigger_kind=existing["trigger_kind"],
            action_kind=existing["action_kind"],
            prev_enabled=prev_enabled,
            new_enabled=enabled,
            committed_at=committed_at,
            event_emitted=event_emitted,
        )

    async def delete_rule(
        self,
        *,
        guild_id: int,
        guild_owner_id: int,
        rule_id: int,
        actor_id: int | None,
        actor_type: str = "platform_owner",
    ) -> AutomationMutationResult:
        # 2. Authority.
        self._validate_actor(
            actor_type=actor_type,
            actor_id=actor_id,
            guild_owner_id=guild_owner_id,
        )
        # 3. Read previous.
        existing = await db.get_rule(rule_id)
        if existing is None or existing.get("guild_id") != guild_id:
            raise UnknownAutomationRuleError(
                f"rule_id={rule_id} not found for guild_id={guild_id}",
            )

        mutation_id = str(uuid.uuid4())

        # 4. DB write.
        try:
            await db.delete_rule(rule_id, guild_id)
        except Exception:
            logger.exception(
                "AutomationMutationPipeline.delete_rule: db.delete_rule "
                "failed for rule_id=%d",
                rule_id,
            )
            raise

        committed_at = _now_utc()

        # 6. Events.
        event_emitted = await self._emit_event(
            mutation_id=mutation_id,
            rule_id=rule_id,
            guild_id=guild_id,
            mutation_type="delete",
            name=existing["name"],
            committed_at=committed_at,
        )
        await emit_audit_action(
            mutation_id=mutation_id,
            subsystem="automation",
            mutation_type="delete_rule",
            target=f"rule:{existing['name']}",
            scope="guild",
            guild_id=guild_id,
            prev_value=f"{existing['trigger_kind']}->{existing['action_kind']}",
            new_value=None,
            actor_id=actor_id,
            actor_type=actor_type,
            occurred_at=committed_at,
        )

        return AutomationMutationResult(
            mutation_id=mutation_id,
            rule_id=rule_id,
            guild_id=guild_id,
            mutation_type="delete",
            name=existing["name"],
            trigger_kind=existing["trigger_kind"],
            action_kind=existing["action_kind"],
            prev_enabled=bool(existing.get("enabled")),
            new_enabled=None,
            committed_at=committed_at,
            event_emitted=event_emitted,
        )

    # ------------------------------------------------------------------
    # Posts on a schedule
    # ------------------------------------------------------------------

    async def save_post(
        self,
        guild: discord.Guild,
        member: discord.Member,
        *,
        rule_id: int | None = None,
        name: str = "",
        channel_id: Any,
        trigger_kind: str,
        trigger_config: Mapping[str, Any],
        text: str,
        title: str = "",
        ping_role_id: Any = None,
    ) -> PostSaved:
        """Make a post, or change the one with *rule_id*.

        A new post is switched on. A changed one stays as it was, but one that the
        *bot* stopped goes on again. Raises :class:`PostError` with words for the
        person when something can not be.
        """
        await self._require_posts_right(guild, member)
        async with database.transaction() as conn:
            await db.lock_guild(guild.id, conn)
            rules = await db.list_rules_for_guild(guild.id, conn=conn, lock=True)
            now = _now_utc()
            old = None
            if rule_id is not None:
                old = next((r for r in rules if r["id"] == rule_id), None)
                if old is None or not scheduled_posts.is_post(old):
                    raise UnknownAutomationRuleError(f"no post {rule_id}")
            draft = scheduled_posts.check(
                guild,
                name=name or (old["name"] if old else ""),
                channel_id=channel_id,
                trigger_kind=trigger_kind,
                trigger_config=trigger_config,
                text=text,
                title=title,
                ping_role_id=ping_role_id,
                old=old,
            )
            tz = await scheduled_posts.server_zone(guild.id, conn=conn)
            if not tz:
                if draft.trigger_kind == "scheduled_time":
                    raise PostError("Choose your time zone first.")
                tz = "UTC"
            if old is None:
                saved = await self._insert_post(
                    guild, member, draft, rules, tz, now, conn
                )
            else:
                saved = await self._change_post(old, draft, rules, tz, now, conn)
        await self._announce(
            guild.id,
            member,
            "create_rule" if old is None else "save_post",
            rule_id=saved.rule_id,
            name=saved.name,
            prev_value=old and _describe(old["trigger_kind"], old["trigger_config"]),
            new_value=_describe(draft.trigger_kind, draft.trigger_config),
        )
        return saved

    async def _insert_post(
        self,
        guild: discord.Guild,
        member: discord.Member,
        draft: scheduled_posts.Draft,
        rules: list[dict[str, Any]],
        tz: str,
        now: datetime,
        conn: Any,
    ) -> PostSaved:
        same = next((r for r in rules if r["name"] == draft.name), None)
        if same is not None:
            if (
                same["created_by"] == member.id
                and now - same["created_at"] < _DOUBLE_CLICK
                and same["action_config"] == draft.action_config
                and same["trigger_kind"] == draft.trigger_kind
                and {"start_at": same["trigger_config"].get("start_at")}
                | draft.trigger_config
                == {"start_at": None} | same["trigger_config"]
            ):
                return PostSaved(
                    same["id"],
                    same["name"],
                    same["next_run_at"],
                    draft.notes,
                )
            raise PostError("Two posts can not have the same name.")
        most = scheduled_posts.MOST_POSTS
        if sum(map(scheduled_posts.is_post, rules)) >= most:
            raise PostError(
                f"You have {most} posts, which is the most. Delete one first."
            )
        config, slot = _plan(draft.trigger_kind, draft.trigger_config, tz, now)
        rule_id = await db.insert_rule(
            guild_id=guild.id,
            name=draft.name,
            trigger_kind=draft.trigger_kind,
            action_kind="send_message",
            trigger_config=config,
            action_config=draft.action_config,
            timezone=tz,
            created_by=member.id,
            enabled=True,
            next_run_at=slot,
            conn=conn,
        )
        return PostSaved(rule_id, draft.name, slot, draft.notes)

    async def _change_post(
        self,
        old: dict[str, Any],
        draft: scheduled_posts.Draft,
        rules: list[dict[str, Any]],
        tz: str,
        now: datetime,
        conn: Any,
    ) -> PostSaved:
        rule_id, guild_id = old["id"], old["guild_id"]
        if any(r["name"] == draft.name and r["id"] != rule_id for r in rules):
            raise PostError("Two posts can not have the same name.")
        new = {
            "trigger_kind": draft.trigger_kind,
            "trigger_config": draft.trigger_config,
            "action_config": draft.action_config,
            "timezone": tz,
        }
        same_when = scheduled_posts.same_plan(
            old,
            {**new, "action_config": old["action_config"]},
        )
        # Off by a person stays off. Off by the bot: this change is the repair.
        enabled = bool(old["enabled"] or old["paused_reason"])
        config, slot = draft.trigger_config, old["next_run_at"]
        if not enabled:
            slot = None
        elif not same_when or not old["enabled"]:
            config, slot = _plan(draft.trigger_kind, config, tz, now)
            if old["next_run_at"] is not None and old["next_run_at"] <= now:
                await db.record_unsent(old, "missed", conn=conn)
        if not scheduled_posts.same_plan(old, new):
            await db.skip_queued(rule_id, guild_id, conn=conn)
        await db.update_post(
            rule_id,
            guild_id,
            name=draft.name,
            trigger_kind=draft.trigger_kind,
            trigger_config=config,
            action_config=draft.action_config,
            timezone=tz,
            enabled=enabled,
            next_run_at=slot,
            conn=conn,
        )
        return PostSaved(rule_id, draft.name, slot, draft.notes)

    async def switch(
        self,
        guild: discord.Guild,
        member: discord.Member,
        rule_id: int,
        on: bool,
    ) -> None:
        """Pause a post, or switch it on again."""
        await self._require_posts_right(guild, member)
        async with database.transaction() as conn:
            rule = await self._rule_of(guild.id, rule_id, conn, post=True)
            if on:
                scheduled_posts.check_channel(
                    guild,
                    rule["action_config"].get("channel_id"),
                    card=bool(rule["action_config"].get("title")),
                )
            changed = await self._turn(rule, on, conn)
        if changed:
            await self._announce(
                guild.id,
                member,
                "set_enabled",
                rule_id=rule_id,
                name=rule["name"],
                prev_value=str(not on),
                new_value=str(on),
            )

    async def delete(
        self,
        guild: discord.Guild,
        member: discord.Member,
        rule_id: int,
    ) -> None:
        await self._require_posts_right(guild, member)
        async with database.transaction() as conn:
            rule = await self._rule_of(guild.id, rule_id, conn, post=True)
            await db.delete_rule(rule_id, guild.id, conn=conn)
        await self._announce(
            guild.id,
            member,
            "delete_rule",
            rule_id=rule_id,
            name=rule["name"],
            prev_value=_describe(rule["trigger_kind"], rule["trigger_config"]),
            new_value=None,
        )

    async def set_zone(
        self,
        guild: discord.Guild,
        member: discord.Member,
        name: str,
    ) -> ZoneChanged:
        """Choose the server's time zone. Every timed rule keeps its time on the clock.

        A daily or weekly rule that went out today does not go out a second time today.
        A one-time rule whose time is past in the new zone is switched off and named in
        the answer, so that the screen can ask for a new time.
        """
        await self._require_posts_right(guild, member)
        try:
            place = schedule_times.zone(name)
        except ValueError as exc:
            raise PostError("Choose a place from the list.") from exc
        stopped: list[str] = []
        async with database.transaction() as conn:
            await db.lock_guild(guild.id, conn)
            before = await scheduled_posts.server_zone(guild.id, conn=conn)
            rules = await db.list_rules_for_guild(guild.id, conn=conn, lock=True)
            sent = await db.last_runs(guild.id, _WENT_OUT, conn=conn)
            now = _now_utc()
            await database.set_setting(guild.id, SERVER_TIME_ZONE, name, conn=conn)
            for rule in rules:
                if (
                    rule["trigger_kind"] not in scheduled_posts.TIMED_KINDS
                    or rule["timezone"] == name
                ):
                    continue
                slot = rule["next_run_at"]
                waiting = rule["trigger_kind"] == "scheduled_time" and (
                    await db.skip_queued(rule["id"], guild.id, conn=conn)
                )
                # A one-time post that waits to be sent has no next moment any more.
                if rule["trigger_kind"] == "scheduled_time" and (slot or waiting):
                    if slot is not None and slot <= now:
                        await db.record_unsent(rule, "missed", conn=conn)
                    reason = "time_passed"
                    try:
                        slot = _moved(rule, name, place, sent.get(rule["id"]), now)
                    except ValueError:  # one that can not be read, not the others
                        slot, reason = None, "broken"
                    if slot is None:
                        stopped.append(rule["name"])
                        await db.set_enabled(
                            rule["id"],
                            guild.id,
                            False,
                            paused_reason=reason,
                            conn=conn,
                        )
                await db.set_zone(rule["id"], guild.id, name, slot, conn=conn)
        if before != name:
            await self._announce(
                guild.id,
                member,
                "set_zone",
                rule_id=0,
                name=SERVER_TIME_ZONE,
                prev_value=before or None,
                new_value=name,
            )
        return ZoneChanged(name, tuple(stopped))

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    @staticmethod
    async def _require_posts_right(
        guild: discord.Guild,
        member: discord.Member,
    ) -> None:
        from governance.capability import actor_holds_capability

        may = await actor_holds_capability(member, guild, scheduled_posts.CAPABILITY)
        if not may.allowed:
            raise UnauthorizedAutomationMutationError(may.reason)

    @staticmethod
    async def _rule_of(
        guild_id: int,
        rule_id: int,
        conn: Any,
        *,
        post: bool = False,
    ) -> dict[str, Any]:
        """The rule, locked. One of another server is as unknown as a deleted one."""
        rule = await db.get_rule(rule_id, conn=conn, lock=True)
        if (
            rule is None
            or rule.get("guild_id") != guild_id
            or (post and not scheduled_posts.is_post(rule))
        ):
            raise UnknownAutomationRuleError(
                f"rule_id={rule_id} not found for guild_id={guild_id}",
            )
        return rule

    @staticmethod
    async def _turn(rule: dict[str, Any], on: bool, conn: Any) -> bool:
        """Switch a locked rule on or off; ``False`` when it already was.

        Every way to switch goes through here.
        """
        timed = rule["trigger_kind"] in scheduled_posts.TIMED_KINDS
        planned = rule.get("next_run_at")
        if bool(rule["enabled"]) == on and not (on and timed and planned is None):
            return False
        now = _now_utc()
        config, slot = None, None
        if on and timed:
            config, slot = _plan(
                rule["trigger_kind"],
                rule["trigger_config"],
                rule["timezone"],
                now,
            )
        elif planned is not None and planned <= now:
            await db.record_unsent(rule, "skipped", conn=conn)
        await db.set_enabled(
            rule["id"],
            rule["guild_id"],
            on,
            next_run_at=slot,
            trigger_config=config,
            conn=conn,
        )
        return True

    async def _announce(
        self,
        guild_id: int,
        member: discord.Member,
        what: str,
        *,
        rule_id: int,
        name: str,
        prev_value: str | None,
        new_value: str | None,
    ) -> None:
        """The event and the audit line of one committed change."""
        mutation_id, committed_at = str(uuid.uuid4()), _now_utc()
        await self._emit_event(
            mutation_id=mutation_id,
            rule_id=rule_id,
            guild_id=guild_id,
            mutation_type=what,
            name=name,
            committed_at=committed_at,
        )
        await emit_audit_action(
            mutation_id=mutation_id,
            subsystem="automation",
            mutation_type=what,
            target=f"rule:{name}" if rule_id else name,
            scope="guild",
            guild_id=guild_id,
            prev_value=prev_value,
            new_value=new_value,
            actor_id=member.id,
            actor_type="user",
            occurred_at=committed_at,
        )

    @staticmethod
    def _validate_kinds(trigger_kind: str, action_kind: str) -> None:
        if trigger_kind not in KNOWN_TRIGGER_KINDS:
            raise InvalidAutomationConfigError(
                f"trigger_kind={trigger_kind!r} not in {sorted(KNOWN_TRIGGER_KINDS)}",
            )
        if action_kind not in KNOWN_ACTION_KINDS:
            raise InvalidAutomationConfigError(
                f"action_kind={action_kind!r} not in {sorted(KNOWN_ACTION_KINDS)}",
            )

    @staticmethod
    def _validate_actor(
        *,
        actor_type: str,
        actor_id: int | None,
        guild_owner_id: int,
    ) -> None:
        if actor_type not in _ALLOWED_ACTOR_TYPES:
            raise UnauthorizedAutomationMutationError(
                f"actor_type={actor_type!r} not in {sorted(_ALLOWED_ACTOR_TYPES)}",
            )
        if actor_type == "platform_owner":
            if actor_id is None:
                raise UnauthorizedAutomationMutationError(
                    "actor_type='platform_owner' requires non-None actor_id",
                )
            if actor_id != guild_owner_id:
                raise UnauthorizedAutomationMutationError(
                    f"actor_id={actor_id} is not the guild owner "
                    f"(owner_id={guild_owner_id}); automation_rules "
                    "mutations are owner-only.",
                )

    async def _emit_event(
        self,
        *,
        mutation_id: str,
        rule_id: int,
        guild_id: int,
        mutation_type: str,
        name: str,
        committed_at: datetime,
    ) -> bool:
        from core.events import bus

        try:
            await bus.emit(
                EVT_AUTOMATION_RULE_CHANGED,
                mutation_id=mutation_id,
                rule_id=rule_id,
                guild_id=guild_id,
                mutation_type=mutation_type,
                name=name,
                occurred_at=committed_at.isoformat(),
            )
        except Exception:
            logger.exception(
                "AutomationMutationPipeline._emit_event: bus.emit failed "
                "for mutation_id=%s; DB state correct, event lost.",
                mutation_id,
            )
            return False
        return True


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _describe(trigger_kind: str, config: Mapping[str, Any]) -> str:
    try:
        return schedule_times.in_words(trigger_kind, config)
    except ValueError:
        return trigger_kind


def _plan(
    trigger_kind: str,
    config: Mapping[str, Any],
    tz: str,
    now: datetime,
) -> tuple[dict[str, Any], datetime]:
    """The config to keep and the first moment, for a timed rule that goes on.

    An interval without a start begins to count now.
    """
    kept = dict(config)
    if trigger_kind == "interval" and not kept.get("start_at"):
        kept["start_at"] = now.isoformat()
    try:
        slot = schedule_times.next_slot(trigger_kind, kept, tz, now)
    except ValueError as exc:
        raise PostError("Its time could not be read. Choose the time again.") from exc
    if slot is None:
        raise PostError("That time is already past. Choose a later one.")
    return kept, slot


def _moved(
    rule: Mapping[str, Any],
    name: str,
    place: tzinfo,
    sent: Mapping[str, Any] | None,
    now: datetime,
) -> datetime | None:
    """The next moment in the zone *name*, after today if it went out today already."""
    kind, config = rule["trigger_kind"], rule["trigger_config"]
    slot = schedule_times.next_slot(kind, config, name, now)
    if sent is None or config.get("repeat") == "once":
        return slot
    old_place = schedule_times.zone(rule["timezone"])
    done = sent["scheduled_for"].astimezone(old_place).date()
    while slot is not None and slot.astimezone(place).date() <= done:
        slot = schedule_times.next_slot(kind, config, name, slot)
    return slot


__all__ = [
    "EVT_AUTOMATION_RULE_CHANGED",
    "AutomationMutationError",
    "AutomationMutationPipeline",
    "AutomationMutationResult",
    "InvalidAutomationConfigError",
    "PostError",
    "PostSaved",
    "UnauthorizedAutomationMutationError",
    "UnknownAutomationRuleError",
    "ZoneChanged",
]
