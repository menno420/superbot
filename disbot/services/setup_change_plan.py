"""Setup operation change plan — PR-04a.

The :func:`services.setup_operations.preflight_operations` function
returns a list of :class:`ChangePlanEntry` records describing what a
batch of :class:`SetupOperation` items would change.  The Final
Review screen shows it before apply, in the words of
:mod:`services.setup_change_text`.

**Read-only contract.**  Every read adapter that contributes to a
``ChangePlanEntry`` is forbidden from writing to the DB or calling a
mutation pipeline.  The invariant test
``tests/unit/invariants/test_setup_preflight_readonly.py`` enforces
this with AST checks.  A heavy read (>10 ms) should populate
``read_error`` with the ``"preflight: skipped (heavy)"`` sentinel
rather than blocking the preflight.

Sentinels are spelled out as module-level constants so the
ChangePlanEntry instances can be serialised to a diagnostics dict
view without serialising raw Python objects.

Public surface::

    RiskLevel        — Literal: low | medium | high | unknown
    ChangeValueKind  — Literal: value | absent | unknown
    ChangeValue      — frozen dataclass wrapping a value + kind
    ChangePlanEntry  — frozen dataclass per operation
    ABSENT           — convenience sentinel ChangeValue(kind="absent")
    UNKNOWN          — convenience sentinel ChangeValue(kind="unknown")
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

RiskLevel = Literal["low", "medium", "high", "unknown"]
ChangeValueKind = Literal["value", "absent", "unknown"]


@dataclass(frozen=True)
class ChangeValue:
    """A sum type over (concrete value, absent, unknown).

    Using a small wrapper instead of bare ``Any`` keeps the rendered
    diff legible — "absent" and "unknown" are common signals for
    create_* and unsupported preflight kinds.
    """

    kind: ChangeValueKind = "value"
    value: Any = None
    # An explicit choice can equal the inherited value it replaced.
    provenance: str | None = None

    def __repr__(self) -> str:  # noqa: D401 — short form for embeds
        if self.kind == "value":
            return repr(self.value)
        return self.kind.upper()


ABSENT: ChangeValue = ChangeValue(kind="absent")
UNKNOWN: ChangeValue = ChangeValue(kind="unknown")


# ---------------------------------------------------------------------------
# PR-04a — Normalized preflight comparison
# ---------------------------------------------------------------------------


# Strings that ``utils.db.get_setting`` may return for a "no value
# stored" cell, in addition to ``None``.  Treated as equivalent to
# ``None`` so a freshly-set value to "" or an unset row to "" is not
# rendered as a misleading diff.  Aligns with the convention used by
# the settings mutation pipeline (see ``services.settings_resolution``
# canonical accessors).
_NORMALIZED_EMPTY: frozenset[str] = frozenset({"", "None", "null"})

# Strings that normalize to ``True`` / ``False`` for boolean settings.
# Settings stored as canonical strings ("true"/"false", "yes"/"no",
# "on"/"off") should compare equal to the boolean form an operator
# stages from the wizard.
#
# Note: ``"0"`` / ``"1"`` are deliberately **not** in these sets — they
# parse as ints below.  Mixing numeric and boolean equivalence here
# would let a stored ``"1"`` collapse to a staged ``True`` via Python's
# ``True == 1`` semantics, which would hide a real type-mismatch bug
# from the operator (false no-op).  See ``values_equivalent`` for the
# strict-bool guard that complements this.
_TRUTHY_TOKENS: frozenset[str] = frozenset({"true", "yes", "on"})
_FALSY_TOKENS: frozenset[str] = frozenset({"false", "no", "off"})


def _normalize_for_compare(value: Any) -> Any:
    """Return a canonical form of ``value`` for the preflight diff.

    The settings layer stores everything as TEXT, so naive string
    comparison would either hide real type mismatches (``int 1`` vs
    string ``"1"``) or surface false positives (``bool True`` vs
    string ``"true"``).  The normalizer collapses common equivalent
    forms so the preflight diff only flags **observable** changes.

    Rules (deliberately small — bigger normalization is the settings
    layer's job):

    * ``None`` → ``None``.
    * Strings ``""`` / ``"None"`` / ``"null"`` → ``None`` (DB layer
      sometimes stores the empty form for "unset").
    * Booleans → ``True`` / ``False`` directly.
    * Strings matching ``_TRUTHY_TOKENS`` → ``True``.
    * Strings matching ``_FALSY_TOKENS`` → ``False``.
    * Numeric strings → ``int`` if exactly parseable, else stripped
      string.
    * Other strings → stripped + lowercased so trailing whitespace
      / case drift does not show as a diff.
    * Everything else: returned unchanged.

    The normalizer is deterministic and side-effect-free.  Adding a
    new equivalence here costs one entry; the comparison itself
    remains a single ``==``.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        s = value.strip()
        if s in _NORMALIZED_EMPTY:
            return None
        lowered = s.lower()
        if lowered in _TRUTHY_TOKENS:
            return True
        if lowered in _FALSY_TOKENS:
            return False
        # Numeric coercion — only exact int parse so we don't
        # accidentally collapse "1.0" with "1" for non-numeric keys.
        try:
            return int(s)
        except ValueError:
            pass
        return lowered
    return value


def values_equivalent(current: Any, proposed: Any) -> bool:
    """Return ``True`` when the preflight should treat the two values
    as the same observable state.

    Use this in every preflight adapter that needs to decide
    ``would_change``.  Centralising the rule here means a new
    equivalence (e.g. canonical channel-ID string vs int) is one edit
    rather than a sweep of adapters.

    **Strict bool/int separation.**  Python's ``True == 1`` and
    ``False == 0`` would otherwise let a stored numeric setting
    collapse with a staged boolean (and vice versa), which would hide
    a real type mismatch from the operator as a misleading "no
    change" render.  This guard makes the equivalence asymmetric on
    bool-ness: if exactly one side normalizes to a ``bool`` and the
    other to a non-``bool``, they are **not** equivalent.

    Operator-safe rule of thumb: when in doubt, render the diff.
    A false diff is noise; a false no-op is the operator clicking
    "Apply" thinking nothing changes when something does.
    """
    nc = _normalize_for_compare(current)
    np = _normalize_for_compare(proposed)
    # bool is a subclass of int in Python, so plain ``nc == np`` would
    # report ``True == 1`` as equivalent.  Block that by checking
    # bool-ness on both sides before deferring to ``==``.
    if isinstance(nc, bool) != isinstance(np, bool):
        return False
    return nc == np


@dataclass(frozen=True)
class ChangePlanEntry:
    """Per-operation preflight result.

    Fields:

    * ``op`` — the :class:`services.setup_operations.SetupOperation`
      this entry describes (the dispatcher does not consume this
      back; it is here so a Final Review embed can render the op
      summary alongside the diff).
    * ``current`` — the current value read from the DB / canonical
      service.  ``ABSENT`` when no current value exists (e.g. a
      ``create_*`` op or an unbound slot); ``UNKNOWN`` when the read
      adapter could not determine the current state (and likely set
      ``read_error``).
    * ``proposed`` — the value the op would produce.  Always set;
      ``ABSENT`` only for ``clear_binding`` (the op explicitly
      removes the slot).
    * ``would_change`` — ``True`` if applying the op would change
      observable state, ``False`` if the proposed value matches
      ``current``.  Conservative: when the current value is
      ``UNKNOWN``, ``would_change`` is set to ``True``.
    * ``risk`` — best-effort severity from
      ``op.metadata["risk"]`` if present, else ``"unknown"``.
    * ``rollback_note`` — human-readable rollback hint from
      ``op.metadata["rollback_note"]`` if present, else the empty
      string.
    * ``affected`` — string identifiers of additional state that
      would be touched (e.g. cleanup policy scope).  Populated by
      adapters; defaults to empty.
    * ``read_error`` — short ``type:message`` string when the read
      adapter raised or skipped.  ``None`` means the read succeeded
      (or never ran, for op kinds without a v1 adapter).
    * ``preflight_skipped_reason`` — ``None`` by default; set to
      ``"heavy"`` / ``"no_adapter"`` / etc. when this op kind has no
      read adapter or the read was deliberately skipped.
    * ``creates`` — applying makes a new channel, role or category.
    * ``blocked`` — why this would be refused right now, in words for
      the server owner; empty when nothing is known to be in the way.
    """

    op: Any  # SetupOperation (typed via forward ref in setup_operations)
    label: str
    current: ChangeValue
    proposed: ChangeValue
    would_change: bool
    risk: RiskLevel = "unknown"
    rollback_note: str = ""
    affected: tuple[str, ...] = field(default_factory=tuple)
    read_error: str | None = None
    preflight_skipped_reason: str | None = None
    creates: bool = False
    blocked: str = ""


__all__ = [
    "ABSENT",
    "UNKNOWN",
    "ChangePlanEntry",
    "ChangeValue",
    "ChangeValueKind",
    "RiskLevel",
    "values_equivalent",
]
