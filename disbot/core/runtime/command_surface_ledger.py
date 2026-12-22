"""Command surface ledger — Phase 2 PR-12.

An immutable, in-memory catalogue of every command entrypoint the bot
exposes — prefix commands AND slash commands (PR-06b) — together
with their owner subsystem, visibility tier, and any group/alias
relationships.

The ledger is **read-only** and **builder-driven**: ``build_ledger(bot)``
walks the live ``bot.commands`` surface and the interaction router's
prefix registry once, returns a frozen ``CommandSurfaceLedger``, and
caches it for later diagnostics access.  Tests and admin commands
that want to inspect the surface ask the cache directly via
``get_cached_ledger()``.

This module does NOT duplicate
:func:`utils.subsystem_registry.validate_identity_contract`.  The
validator emits *findings* (action-oriented warnings); the ledger
emits *data* (a queryable index).  Both consume the same source data
(SUBSYSTEMS + bot.commands + router prefixes), so a future
PanelRegistry can call ``ledger.by_subsystem("economy")`` without
re-walking ``bot.commands``.

Public surface:

    CommandSurfaceEntry      — frozen dataclass per command
    Classification           — Literal of canonical classification values
    CLASSIFICATIONS          — tuple of all canonical classification values
    HIDDEN_ROUTE_CLASSIFICATIONS — classifications valid on a Discord-hidden route
    ALIAS_DELIBERATION_THRESHOLD — alias count requiring an alias disposition
    RouterPrefixEntry        — frozen dataclass per registered router prefix
    LedgerFindings           — frozen dataclass with orphan/duplicate buckets
    CommandSurfaceLedger     — frozen aggregate snapshot
    build_ledger(bot)        — walks the live surface, caches, returns ledger
    get_cached_ledger()      — last-built ledger, or None if not built
    cog_name_to_subsystem(s) — normalise a cog class name to a SUBSYSTEMS key

Completeness invariant (DT04, consolidated plan 2026-06-10 Batch 2):
``build_ledger`` reports every route whose *surface contradicts its
classification state* in ``findings.unclassified_entry_points`` — a
Discord-hidden command without a deliberate hidden-route
classification, or an alias pile (>= ALIAS_DELIBERATION_THRESHOLD)
without a declared alias disposition.  The static mirror of the same
rules runs in CI over the cog sources
(``tests/unit/runtime/test_command_surface_ledger.py``), so the
finding bucket stays empty by construction.

Diagnostics provider name: ``"command_surface_ledger"``.
"""

from __future__ import annotations

import datetime
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Literal, get_args

logger = logging.getLogger("bot.runtime.command_surface_ledger")


# ---------------------------------------------------------------------------
# Public types
# ---------------------------------------------------------------------------


# PR-06a — Classification contract.
#
# Each command entrypoint is classified so help/navigation surfaces and
# the readiness embed can decide whether to render, dim, hide, or warn
# about a command without consulting the help cog directly.  PR-06a
# ships only the type + the default; PR-06b wires slash-command
# ingestion; PR-06c sweeps the cogs to annotate.
#
# Values:
#
# * ``primary_entrypoint`` — the canonical command operators use.
#   Default for unannotated commands so PR-06a is purely additive.
# * ``power_user_shortcut`` — alternative spelling kept for fluency;
#   help may dim it after PR-06c.
# * ``panel_action`` — invoked from a panel button rather than typed;
#   help can omit from the prefix-typed listing.
# * ``legacy_duplicate`` — an alias kept around for backwards-compat;
#   PR-06c may filter from help suggestions.
# * ``internal_admin`` — surfaced only to staff/operators.
# * ``hidden`` — never surfaced in help (still callable).
# * ``deprecated`` — surfaced with a deprecation warning.
Classification = Literal[
    "primary_entrypoint",
    "power_user_shortcut",
    "panel_action",
    "legacy_duplicate",
    "internal_admin",
    "hidden",
    "deprecated",
]

# Canonical tuple of every classification value.  Used by the
# invariant test to assert nothing has drifted between the Literal and
# any classification registry added by PR-06c.
CLASSIFICATIONS: tuple[Classification, ...] = get_args(Classification)

# Completeness invariant (DT04) — the two deliberateness rules.
#
# A command hidden via Discord's ``hidden=True`` decorator flag must say
# *why* it is hidden by declaring one of these classifications.  The
# default ``primary_entrypoint`` contradicts a hidden surface (a route
# cannot be both the canonical operator entrypoint and invisible), and
# ``power_user_shortcut`` is by contract a *visible* fluency spelling —
# so neither is acceptable on a hidden route.
HIDDEN_ROUTE_CLASSIFICATIONS: frozenset[Classification] = frozenset(
    {
        "panel_action",
        "legacy_duplicate",
        "internal_admin",
        "hidden",
        "deprecated",
    },
)

# A command carrying this many aliases (or more) is an alias *pile* —
# a compatibility/fluency surface in its own right — and must declare a
# deliberate alias disposition via ``extras["alias_classification"]``
# (e.g. the leaderboard's nine legacy per-game aliases, Q-A03).  One or
# two abbreviation aliases (``!bal``, ``!lb``) stay below the line and
# share their command's classification implicitly.
ALIAS_DELIBERATION_THRESHOLD = 3


@dataclass(frozen=True)
class CommandSurfaceEntry:
    """A single command entrypoint registered with the bot."""

    name: str
    cog_name: str
    subsystem: str | None
    visibility_tier: str | None
    aliases: tuple[str, ...] = ()
    parent_group: str | None = None
    is_declared: bool = False
    kind: str = "prefix"  # reserved values: "prefix" | "slash"
    # PR-06a: classification defaults to ``primary_entrypoint`` so
    # adding the field is purely additive.  PR-06c populates this from
    # per-cog declarations (decorator or metadata map) and surfaces
    # the unclassified set as a finding.
    classification: Classification = "primary_entrypoint"
    # DT04 — deliberateness metadata.  ``classification_declared`` is
    # True only when the cog carried a *valid* explicit
    # ``extras["classification"]`` (a silent fallback to the default is
    # not a declaration).  ``discord_hidden`` mirrors the prefix
    # decorator's ``hidden=True`` flag so consumers can see when the
    # Discord surface and the ledger classification disagree.
    # ``alias_classification`` is the declared disposition of the
    # entry's aliases (``extras["alias_classification"]``) — ``None``
    # means the aliases share the command's own classification.
    classification_declared: bool = False
    discord_hidden: bool = False
    alias_classification: Classification | None = None


@dataclass(frozen=True)
class RouterPrefixEntry:
    """An interaction-router prefix → owner subsystem mapping."""

    prefix: str
    subsystem: str | None


@dataclass(frozen=True)
class LedgerFindings:
    """Cross-cutting checks computed at build time."""

    orphan_cog_subsystems: tuple[str, ...] = ()
    duplicate_command_names: tuple[str, ...] = ()
    duplicate_alias_names: tuple[str, ...] = ()
    undeclared_entry_points: tuple[str, ...] = ()
    router_prefix_unknown: tuple[str, ...] = ()
    # DT04: routes whose surface contradicts their classification
    # state — ``hidden:<name>`` (Discord-hidden without a valid
    # hidden-route classification) and ``aliases:<name>`` (alias pile
    # without a declared alias disposition).  Kept empty by the static
    # CI mirror of the same rules; a non-empty bucket on a live bot
    # means a cog drifted past the invariant (e.g. a hot-loaded
    # extension CI never saw).
    unclassified_entry_points: tuple[str, ...] = ()

    @property
    def total(self) -> int:
        return (
            len(self.orphan_cog_subsystems)
            + len(self.duplicate_command_names)
            + len(self.duplicate_alias_names)
            + len(self.undeclared_entry_points)
            + len(self.router_prefix_unknown)
            + len(self.unclassified_entry_points)
        )


@dataclass(frozen=True)
class CommandSurfaceLedger:
    """An immutable snapshot of the command surface at a point in time."""

    version: int
    built_at: datetime.datetime
    entries: tuple[CommandSurfaceEntry, ...]
    router_prefixes: tuple[RouterPrefixEntry, ...]
    findings: LedgerFindings
    # Reserved for a future PR that wires app_commands.
    slash_entries: tuple[CommandSurfaceEntry, ...] = field(default_factory=tuple)

    def by_subsystem(self, subsystem: str) -> tuple[CommandSurfaceEntry, ...]:
        return tuple(e for e in self.entries if e.subsystem == subsystem)

    def find(self, name: str) -> CommandSurfaceEntry | None:
        """Return the entry whose primary ``name`` matches, or the first
        entry that declares ``name`` as an alias.  Primary names take
        precedence over aliases so a command's canonical entry always
        wins when both forms collide (the collision itself is reported
        as a ``duplicate_alias_names`` finding).
        """
        for entry in self.entries:
            if entry.name == name:
                return entry
        for entry in self.entries:
            if name in entry.aliases:
                return entry
        return None

    def subsystem_for_command(self, name: str) -> str | None:
        """Return the owning subsystem for *name*; alias-aware via
        :meth:`find`.  Returns ``None`` when neither a primary name
        nor an alias matches.
        """
        entry = self.find(name)
        return entry.subsystem if entry is not None else None


# ---------------------------------------------------------------------------
# Module state — cached last-built ledger
# ---------------------------------------------------------------------------

_CACHED: CommandSurfaceLedger | None = None

_LEDGER_VERSION = 1

# Cog class name normalisation: trim the "Cog" suffix, then split
# CamelCase into snake_case so a *multi-word* cog class resolves to its
# multi-word subsystem key (Q-0026).  Before the snake_case pass,
# `ServerManagementCog` collapsed to `servermanagement` and
# `ProofChannelCog` to `proofchannel` — the latter silently failed to
# match the registry's real `proof_channel` key.  Now:
#   EconomyCog          → economy            (single word, unchanged)
#   ServerManagementCog → server_management
#   ProofChannelCog     → proof_channel
#   FourTwentyCog       → four_twenty
# Acronym runs stay collapsed (no spurious split): BTD6Cog → btd6,
# AICog → ai.
_COG_SUFFIX_RE = re.compile(r"cog$", re.IGNORECASE)
# Standard two-pass CamelCase → snake_case inflection.  Pass 1 inserts a
# boundary before an "Upper + lower-run" preceded by any char
# ("ServerManagement" → "Server_Management"); pass 2 catches the
# "lower/digit → Upper" boundary ("btd6Ops" → "btd6_Ops").  Together
# they leave all-caps acronym runs ("AI", "BTD6") intact.
_CAMEL_HEAD_RE = re.compile(r"(.)([A-Z][a-z]+)")
_CAMEL_TAIL_RE = re.compile(r"([a-z0-9])([A-Z])")


def _snake(cog_name: str) -> str:
    stripped = _COG_SUFFIX_RE.sub("", cog_name)
    snaked = _CAMEL_HEAD_RE.sub(r"\1_\2", stripped)
    return _CAMEL_TAIL_RE.sub(r"\1_\2", snaked).lower()


def cog_feature_key(cog_name: str) -> str | None:
    """The feature a cog belongs to, for one split over several cogs too.

    ``CreatureBattleCog`` → ``creature``: the longest leading part of the name
    that is a registered subsystem.
    """
    from utils.subsystem_registry import SUBSYSTEMS

    words = _snake(cog_name).split("_")
    leading = ("_".join(words[:n]) for n in range(len(words), 0, -1))
    return next((key for key in leading if key in SUBSYSTEMS), None)


def cog_name_to_subsystem(cog_name: str) -> str | None:
    """Normalise a cog class name to a SUBSYSTEMS key, or None on miss.

    Strips a trailing ``Cog`` then converts CamelCase to snake_case, so a
    multi-word cog class resolves to its snake_case subsystem key — e.g.
    ``ServerManagementCog`` → ``server_management`` (Q-0026).  The output
    contract is **snake_case**: every multi-word subsystem must register
    its key in that form so this round-trips (pinned by
    ``test_multiword_cog_names_convert_to_snake_case`` and the
    registered-subsystem round-trip identity test).  Returns ``None``
    when the resulting key is not a registered subsystem.
    """
    snaked = _snake(cog_name)
    # Function-local: utils.subsystem_registry transitively touches
    # core.runtime, so we keep this import inside the function to
    # match the cycle-sensitive discipline used by other runtime
    # modules.
    from utils.subsystem_registry import SUBSYSTEMS

    return snaked if snaked in SUBSYSTEMS else None


def _reset_for_tests() -> None:
    global _CACHED
    _CACHED = None


# ---------------------------------------------------------------------------
# Builder
# ---------------------------------------------------------------------------


def _declared_classification(
    cmd: object,
    key: str = "classification",
) -> Classification | None:
    """Return the *valid* declared classification under ``extras[key]``.

    ``None`` means "no deliberate declaration" — the key is absent,
    extras is not a dict, or the value is not a canonical
    classification.  (The static CI invariant fails loudly on invalid
    literals so a typo cannot silently demote to ``None`` here.)
    """
    extras = getattr(cmd, "extras", None)
    if not isinstance(extras, dict):
        return None
    raw = extras.get(key)
    if raw in CLASSIFICATIONS:
        return raw  # type: ignore[return-value]
    return None


def _classification_from_command(cmd: object) -> Classification:
    """Read ``cmd.extras["classification"]`` if present.

    PR-06c: cogs declare a classification by passing
    ``extras={"classification": "panel_action"}`` to the
    ``@commands.command`` / ``@app_commands.command`` decorator.  An
    unknown or absent value falls back to ``"primary_entrypoint"``
    so PR-06c is purely additive — every existing command keeps its
    default identity unless its cog opts in.
    """
    return _declared_classification(cmd) or "primary_entrypoint"


def _walk_commands(bot: object) -> list[CommandSurfaceEntry]:
    """Walk ``bot.commands`` and build one entry per command + alias.

    Subcommands of a group are recorded with ``parent_group`` set to
    the group's qualified name.  Aliases are recorded as separate
    entries with ``is_alias=True`` semantics carried via the
    ``aliases`` field of the primary entry rather than duplicated
    entries — duplicates would confuse "subsystem_for_command" if a
    cog happened to use the same string as an alias to a different
    command (we detect that as ``duplicate_alias_names`` in findings).
    """
    entries: list[CommandSurfaceEntry] = []
    walk = getattr(bot, "walk_commands", None)
    if walk is None:
        return entries
    for cmd in walk():
        cog = getattr(cmd, "cog", None)
        cog_name = cog.__class__.__name__ if cog is not None else ""
        subsystem = cog_name_to_subsystem(cog_name) if cog_name else None
        visibility_tier = _visibility_for(subsystem)
        parent = getattr(cmd, "parent", None)
        parent_name = parent.qualified_name if parent is not None else None
        aliases = tuple(getattr(cmd, "aliases", ()) or ())
        is_declared = _is_declared_entry_point(
            cmd.name,
            cmd.qualified_name,
            subsystem,
        )
        declared = _declared_classification(cmd)
        entries.append(
            CommandSurfaceEntry(
                name=cmd.qualified_name,
                cog_name=cog_name,
                subsystem=subsystem,
                visibility_tier=visibility_tier,
                aliases=aliases,
                parent_group=parent_name,
                is_declared=is_declared,
                kind="prefix",
                classification=declared or "primary_entrypoint",
                classification_declared=declared is not None,
                # ``is True`` keeps test doubles (MagicMock attributes)
                # from reading as hidden; a real Command carries a bool.
                discord_hidden=getattr(cmd, "hidden", False) is True,
                alias_classification=_declared_classification(
                    cmd,
                    key="alias_classification",
                ),
            ),
        )
    return entries


def _walk_slash_commands(bot: object) -> list[CommandSurfaceEntry]:
    """Walk ``bot.tree`` and build one entry per registered slash command.

    PR-06b: 5 setup slash commands (``/setup-status``, ``/setup-reset``,
    ``/setup-skip``, ``/setup-unskip``, ``/setup-depth``) are
    registered today but were previously invisible to the ledger
    because the walker only enumerated prefix commands.  This walk
    runs over ``bot.tree.walk_commands()`` (discord.py
    ``CommandTree.walk_commands``) and emits one
    ``CommandSurfaceEntry`` per slash command with ``kind="slash"``.

    Groups (``app_commands.Group``) are flattened — only leaf
    commands are emitted, with ``parent_group`` set to the group's
    qualified name.  ``binding`` (the cog instance) is read via
    ``getattr`` so a missing attribute (e.g. unbound) yields
    ``cog_name=""`` rather than raising.

    The default ``classification`` is left at ``"primary_entrypoint"``;
    PR-06c will annotate the setup slash commands as panel actions
    where appropriate.
    """
    entries: list[CommandSurfaceEntry] = []
    tree = getattr(bot, "tree", None)
    if tree is None:
        return entries
    walk = getattr(tree, "walk_commands", None)
    if walk is None:
        return entries
    try:
        iter_cmds = walk()
    except Exception as exc:  # noqa: BLE001 — best-effort walk
        logger.warning(
            "command_surface_ledger: slash walk_commands raised %s",
            exc,
        )
        return entries
    for cmd in iter_cmds:
        # Skip groups; only leaf commands carry a callable binding.
        # discord.py's ``app_commands.Group`` does not have a
        # ``callback`` attribute — leaf ``Command`` instances do.
        if not hasattr(cmd, "callback"):
            continue
        binding = getattr(cmd, "binding", None)
        cog_name = binding.__class__.__name__ if binding is not None else ""
        subsystem = cog_name_to_subsystem(cog_name) if cog_name else None
        visibility_tier = _visibility_for(subsystem)
        parent = getattr(cmd, "parent", None)
        parent_name = (
            getattr(parent, "qualified_name", None) if parent is not None else None
        )
        qualified_name = getattr(cmd, "qualified_name", None) or getattr(
            cmd,
            "name",
            "",
        )
        is_declared = _is_declared_entry_point(
            getattr(cmd, "name", ""),
            qualified_name,
            subsystem,
        )
        declared = _declared_classification(cmd)
        entries.append(
            CommandSurfaceEntry(
                name=qualified_name,
                cog_name=cog_name,
                subsystem=subsystem,
                visibility_tier=visibility_tier,
                aliases=(),
                parent_group=parent_name,
                is_declared=is_declared,
                kind="slash",
                classification=declared or "primary_entrypoint",
                classification_declared=declared is not None,
                # Slash commands have no Discord ``hidden`` flag and no
                # aliases; both deliberateness rules are prefix-only.
                discord_hidden=False,
                alias_classification=None,
            ),
        )
    return entries


# PR-06c — Command visibility policy.
#
# Canonical set of classifications the help renderer must exclude
# from command listings and dropdowns.  Lives **only** in this
# module so ``cogs.help_cog`` and any future panel surface (slash
# autocomplete, /platform listings, etc.) consume a single source of
# truth instead of re-declaring the rule.
#
# Per the classification contract docstring above:
#
# * ``primary_entrypoint`` / ``power_user_shortcut`` — always render.
# * ``panel_action`` / ``internal_admin`` — render only inside their
#   specific surfaces (we treat them as visible here; permission
#   tiers handle the audience).
# * ``hidden`` — never render in help (still callable directly).
# * ``legacy_duplicate`` — alias kept for backwards compat; render
#   would clutter the help embed without informing the operator, so
#   we hide it.
# * ``deprecated`` — rendered with a deprecation badge per the
#   contract.  The Classification docstring promises deprecated
#   commands are surfaced with a deprecation warning; treating
#   deprecated as visible aligns the runtime behaviour with that
#   promise.  If a command should disappear immediately, classify
#   it ``hidden`` rather than ``deprecated``.
_HELP_HIDDEN_CLASSIFICATIONS: frozenset[Classification] = frozenset(
    {"hidden", "legacy_duplicate"},
)


def is_hidden_from_help(entry: CommandSurfaceEntry) -> bool:
    """Return ``True`` if the help renderer should omit ``entry``.

    Canonical policy: ``hidden`` / ``legacy_duplicate`` are filtered
    out of the dropdown and the per-cog command listing.  Deprecated
    commands deliberately remain visible so operators see the
    deprecation badge — see the docstring on
    ``_HELP_HIDDEN_CLASSIFICATIONS`` above for the rationale.

    Used downstream by ``cogs.help_cog._get_visible_commands`` and
    any future panel surface that needs to decide whether a command
    appears in a public listing.
    """
    return entry.classification in _HELP_HIDDEN_CLASSIFICATIONS


def classification_from_command_extras(cmd: object) -> Classification:
    """Read ``cmd.extras["classification"]`` from a live command object.

    Mirrors :func:`_classification_from_command` (used by
    :func:`build_ledger`) but is exported for callers that need to
    consult the classification on a ``commands.Command`` without
    rebuilding the ledger — e.g. ``cogs.help_cog`` filtering at
    render time.  An unknown or missing classification falls back to
    ``"primary_entrypoint"`` so the policy is purely additive.
    """
    return _classification_from_command(cmd)


def is_command_hidden_from_help(cmd: object) -> bool:
    """Apply :func:`is_hidden_from_help` directly to a command object.

    Centralises the visibility policy so ``cogs.help_cog`` does not
    re-declare ``_HELP_HIDDEN_CLASSIFICATIONS`` locally.  Reads the
    classification via :func:`classification_from_command_extras` and
    returns ``True`` when the classification is in the canonical
    hidden set.
    """
    return classification_from_command_extras(cmd) in _HELP_HIDDEN_CLASSIFICATIONS


def _visibility_for(subsystem: str | None) -> str | None:
    if subsystem is None:
        return None
    from utils.subsystem_registry import SUBSYSTEMS

    meta = SUBSYSTEMS.get(subsystem)
    if meta is None:
        return None
    tier = meta.get("visibility_tier")
    return str(tier) if tier is not None else None


def _is_declared_entry_point(
    bare_name: str,
    qualified_name: str,
    subsystem: str | None,
) -> bool:
    """A subsystem's ``entry_points`` list may use either bare command
    names (``"daily"``) or qualified group-subcommand pairs
    (``"platform consistency"``).  Match either form so subcommands
    are correctly flagged as declared without forcing SUBSYSTEMS to
    pick one convention.
    """
    if subsystem is None:
        return False
    from utils.subsystem_registry import SUBSYSTEMS

    meta = SUBSYSTEMS.get(subsystem)
    if meta is None:
        return False
    declared = meta.get("entry_points") or ()
    return bare_name in declared or qualified_name in declared


def _walk_router_prefixes() -> list[RouterPrefixEntry]:
    """Snapshot the interaction-router prefix registry."""
    from core.runtime import interaction_router
    from utils.subsystem_registry import SUBSYSTEMS

    prefixes = list(getattr(interaction_router, "_handlers", {}).keys())
    return [
        RouterPrefixEntry(
            prefix=p,
            subsystem=p if p in SUBSYSTEMS else None,
        )
        for p in sorted(prefixes)
    ]


def _compute_findings(
    entries: list[CommandSurfaceEntry],
    router_prefixes: list[RouterPrefixEntry],
) -> LedgerFindings:
    """Cross-cutting checks once the data is in hand."""
    from utils.subsystem_registry import SUBSYSTEMS

    # Orphan: cog name normalised to a key that does not exist in
    # SUBSYSTEMS.  We surface the unique cog names that produced
    # orphan entries so reviewers can rename or register them.
    orphans: set[str] = set()
    for e in entries:
        if not e.cog_name:
            continue
        if e.subsystem is None:
            orphans.add(e.cog_name)

    # Duplicate names: same qualified_name registered by >1 cog.
    name_counts: dict[str, set[str]] = {}
    for e in entries:
        name_counts.setdefault(e.name, set()).add(e.cog_name)
    dup_names = tuple(sorted(n for n, cogs in name_counts.items() if len(cogs) > 1))

    # Duplicate aliases: any alias that collides with a primary
    # command name OR with another command's alias.
    primary_names = {e.name for e in entries}
    alias_to_owners: dict[str, set[str]] = {}
    for e in entries:
        for a in e.aliases:
            alias_to_owners.setdefault(a, set()).add(e.name)
    dup_aliases: set[str] = set()
    for alias, owners in alias_to_owners.items():
        if alias in primary_names:
            dup_aliases.add(alias)
        if len(owners) > 1:
            dup_aliases.add(alias)

    # Undeclared entry points: SUBSYSTEMS lists a command that has
    # no live registration.  Mirrors the validator's
    # entry_point_missing_command finding but as queryable data.
    live_names = primary_names | {a for e in entries for a in e.aliases}
    undeclared: list[str] = []
    for sub, meta in SUBSYSTEMS.items():
        for declared in meta.get("entry_points") or ():
            if declared not in live_names:
                undeclared.append(f"{sub}.{declared}")
    undeclared.sort()

    # Router prefix unknown: an interaction-router prefix that does
    # not correspond to a declared subsystem.
    unknown_prefixes = tuple(
        sorted(p.prefix for p in router_prefixes if p.subsystem is None),
    )

    # DT04 completeness invariant — a route whose surface contradicts
    # its classification state.  Two rules (the static CI mirror in
    # tests/unit/runtime/test_command_surface_ledger.py enforces the
    # same two over the cog sources):
    #
    # * ``hidden:<name>``  — Discord-hidden command without a valid
    #   hidden-route classification (absent, invalid, or a visible-only
    #   value like the default ``primary_entrypoint``).
    # * ``aliases:<name>`` — alias pile (>= ALIAS_DELIBERATION_THRESHOLD)
    #   without a declared ``alias_classification`` disposition.
    unclassified: list[str] = []
    for e in entries:
        if e.discord_hidden and not (
            e.classification_declared
            and e.classification in HIDDEN_ROUTE_CLASSIFICATIONS
        ):
            unclassified.append(f"hidden:{e.name}")
        if (
            len(e.aliases) >= ALIAS_DELIBERATION_THRESHOLD
            and e.alias_classification is None
        ):
            unclassified.append(f"aliases:{e.name}")

    return LedgerFindings(
        orphan_cog_subsystems=tuple(sorted(orphans)),
        duplicate_command_names=dup_names,
        duplicate_alias_names=tuple(sorted(dup_aliases)),
        undeclared_entry_points=tuple(undeclared),
        router_prefix_unknown=unknown_prefixes,
        unclassified_entry_points=tuple(sorted(unclassified)),
    )


def build_ledger(bot: object) -> CommandSurfaceLedger:
    """Walk the live command surface and return a frozen ledger snapshot.

    Caches the result for later diagnostics access; call again to
    refresh after a hot-reload.  The function is sync-safe: it does
    not perform I/O.

    PR-06b: in addition to prefix commands (``bot.walk_commands``),
    the builder now walks ``bot.tree.walk_commands`` to populate
    ``slash_entries``.  Missing trees or older bots without an
    ``app_commands`` surface gracefully degrade to an empty
    ``slash_entries`` tuple.
    """
    entries = _walk_commands(bot)
    slash_entries = _walk_slash_commands(bot)
    router_prefixes = _walk_router_prefixes()
    findings = _compute_findings(entries, router_prefixes)
    ledger = CommandSurfaceLedger(
        version=_LEDGER_VERSION,
        built_at=datetime.datetime.now(tz=datetime.timezone.utc),
        entries=tuple(entries),
        router_prefixes=tuple(router_prefixes),
        findings=findings,
        slash_entries=tuple(slash_entries),
    )
    global _CACHED
    _CACHED = ledger
    logger.info(
        "command_surface_ledger: built v%d — %d prefix command(s), "
        "%d slash command(s), %d router prefix(es), %d finding(s)",
        ledger.version,
        len(ledger.entries),
        len(ledger.slash_entries),
        len(ledger.router_prefixes),
        findings.total,
    )
    return ledger


def get_cached_ledger() -> CommandSurfaceLedger | None:
    """Return the last built ledger, or None if :func:`build_ledger`
    has not yet been called this process.
    """
    return _CACHED


# ---------------------------------------------------------------------------
# Diagnostics provider
# ---------------------------------------------------------------------------


def _snapshot() -> dict[str, Any]:
    """Stable diagnostics snapshot — counts + findings counts only.

    Does NOT include the full entries list (which would explode the
    diagnostics payload).  Operators wanting the full list call
    :func:`get_cached_ledger` from a REPL or future admin command.
    """
    ledger = _CACHED
    if ledger is None:
        return {
            "status": "not_built",
            "hint": "call command_surface_ledger.build_ledger(bot) after cogs load.",
        }
    return {
        "status": "built",
        "version": ledger.version,
        "built_at": ledger.built_at.isoformat(),
        "command_count": len(ledger.entries),
        "router_prefix_count": len(ledger.router_prefixes),
        "slash_entry_count": len(ledger.slash_entries),
        "findings_total": ledger.findings.total,
        "findings": {
            "orphan_cog_subsystems": len(ledger.findings.orphan_cog_subsystems),
            "duplicate_command_names": len(ledger.findings.duplicate_command_names),
            "duplicate_alias_names": len(ledger.findings.duplicate_alias_names),
            "undeclared_entry_points": len(ledger.findings.undeclared_entry_points),
            "router_prefix_unknown": len(ledger.findings.router_prefix_unknown),
            "unclassified_entry_points": len(
                ledger.findings.unclassified_entry_points,
            ),
        },
    }


def _register_diagnostics() -> None:
    from services import diagnostics_service

    diagnostics_service.register("command_surface_ledger", _snapshot)


_register_diagnostics()


__all__ = [
    "ALIAS_DELIBERATION_THRESHOLD",
    "CLASSIFICATIONS",
    "Classification",
    "CommandSurfaceEntry",
    "CommandSurfaceLedger",
    "HIDDEN_ROUTE_CLASSIFICATIONS",
    "LedgerFindings",
    "RouterPrefixEntry",
    "build_ledger",
    "classification_from_command_extras",
    "cog_name_to_subsystem",
    "get_cached_ledger",
    "is_command_hidden_from_help",
    "is_hidden_from_help",
]
