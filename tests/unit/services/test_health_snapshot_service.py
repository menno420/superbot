"""Unit tests for services.health_snapshot_service — PR1 (bot awareness).

Covers the deterministic contract surface that the rest of the
programme relies on:

* severity / status mapping tables are pinned;
* a failed sync source degrades only its own subsystem (isolation);
* an async source that times out is isolated and flags the snapshot
  ``partial`` without breaking collection;
* subsystem ordering is stable;
* finding output is bounded;
* a ``partial`` snapshot never reports ``HEALTHY``.

Redaction is covered separately in ``test_health_redaction.py``.
"""

from __future__ import annotations

import asyncio
import datetime

import pytest

from services import diagnostics_service
from services import health_snapshot_service as hss
from services.health_contracts import (
    FindingSeverity,
    HealthAudience,
    HealthSnapshotRequest,
    OperationalHealthFinding,
    SnapshotStatus,
    SubsystemHealth,
    derive_overall_status,
    status_for_severity,
    worst_status,
)


def _sub(
    name: str,
    status: SnapshotStatus,
    *,
    required: bool = False,
    findings: tuple[OperationalHealthFinding, ...] = (),
) -> SubsystemHealth:
    return SubsystemHealth(
        name=name,
        status=status,
        summary=f"{name} {status.value}",
        generated_at=datetime.datetime.now(tz=datetime.timezone.utc),
        findings=findings,
        required=required,
    )


# --- pure mapping / aggregation -------------------------------------------


def test_status_for_severity_table() -> None:
    assert status_for_severity(FindingSeverity.INFO) is SnapshotStatus.HEALTHY
    assert status_for_severity(FindingSeverity.WARNING) is SnapshotStatus.DEGRADED
    assert status_for_severity(FindingSeverity.ERROR) is SnapshotStatus.DEGRADED
    assert status_for_severity(FindingSeverity.CRITICAL) is SnapshotStatus.CRITICAL


def test_worst_status_ranks_unknown_below_degraded() -> None:
    assert worst_status(()) is SnapshotStatus.HEALTHY
    assert (
        worst_status([SnapshotStatus.HEALTHY, SnapshotStatus.UNKNOWN])
        is SnapshotStatus.UNKNOWN
    )
    assert (
        worst_status([SnapshotStatus.UNKNOWN, SnapshotStatus.DEGRADED])
        is SnapshotStatus.DEGRADED
    )
    assert (
        worst_status([SnapshotStatus.DEGRADED, SnapshotStatus.CRITICAL])
        is SnapshotStatus.CRITICAL
    )


def test_overall_critical_only_from_required() -> None:
    # Optional subsystem critical -> overall degraded, not critical.
    optional_crit = _sub("ai", SnapshotStatus.CRITICAL, required=False)
    healthy_req = _sub("runtime", SnapshotStatus.HEALTHY, required=True)
    assert (
        derive_overall_status((optional_crit, healthy_req)) is SnapshotStatus.DEGRADED
    )
    # Required subsystem critical -> overall critical.
    req_crit = _sub("database", SnapshotStatus.CRITICAL, required=True)
    assert derive_overall_status((req_crit, healthy_req)) is SnapshotStatus.CRITICAL


def test_overall_all_unknown_is_unknown() -> None:
    subs = (
        _sub("a", SnapshotStatus.UNKNOWN, required=True),
        _sub("b", SnapshotStatus.UNKNOWN, required=False),
    )
    assert derive_overall_status(subs) is SnapshotStatus.UNKNOWN


def test_required_unknown_degrades() -> None:
    subs = (
        _sub("runtime", SnapshotStatus.UNKNOWN, required=True),
        _sub("tasks", SnapshotStatus.HEALTHY, required=True),
    )
    assert derive_overall_status(subs) is SnapshotStatus.DEGRADED


def test_optional_unknown_does_not_degrade() -> None:
    subs = (
        _sub("runtime", SnapshotStatus.HEALTHY, required=True),
        _sub("ai", SnapshotStatus.UNKNOWN, required=False),
    )
    assert derive_overall_status(subs) is SnapshotStatus.HEALTHY


def test_partial_never_healthy() -> None:
    subs = (_sub("runtime", SnapshotStatus.HEALTHY, required=True),)
    assert derive_overall_status(subs, partial=False) is SnapshotStatus.HEALTHY
    assert derive_overall_status(subs, partial=True) is SnapshotStatus.DEGRADED


def test_source_vocabulary_maps_are_pinned() -> None:
    assert hss._SECTION_STATUS == {
        "clean": SnapshotStatus.HEALTHY,
        "warning": SnapshotStatus.DEGRADED,
        "fatal": SnapshotStatus.CRITICAL,
        "skipped": SnapshotStatus.UNKNOWN,
    }
    assert hss._SUMMARY_STATUS == {
        "ok": SnapshotStatus.HEALTHY,
        "degraded": SnapshotStatus.DEGRADED,
        "failed": SnapshotStatus.CRITICAL,
        "empty": SnapshotStatus.UNKNOWN,
    }
    # resource_health uses "warn" (not "warning").
    assert hss._RESOURCE_SEVERITY == {
        "info": FindingSeverity.INFO,
        "warn": FindingSeverity.WARNING,
        "error": FindingSeverity.ERROR,
    }


# --- finalize: ordering + bounds ------------------------------------------


def test_finalize_orders_subsystems() -> None:
    unordered = [
        _sub("ai", SnapshotStatus.HEALTHY),
        _sub("runtime", SnapshotStatus.HEALTHY),
        _sub("database", SnapshotStatus.HEALTHY),
    ]
    snap = hss._finalize(unordered, purpose="summary", partial=False)
    assert [s.name for s in snap.subsystems] == ["runtime", "database", "ai"]


def test_finalize_bounds_total_findings() -> None:
    many = tuple(
        OperationalHealthFinding(
            fingerprint=f"x{i}",
            severity=FindingSeverity.WARNING,
            category="x",
            message="m",
            related_subsystem="diagnostics",
        )
        for i in range(40)
    )
    sub = SubsystemHealth(
        name="diagnostics",
        status=SnapshotStatus.DEGRADED,
        summary="many",
        generated_at=datetime.datetime.now(tz=datetime.timezone.utc),
        findings=many,
    )
    snap = hss._finalize([sub], purpose="summary", partial=False)
    assert len(snap.findings) == hss.MAX_TOTAL_FINDINGS


def test_finalize_sorts_findings_by_severity() -> None:
    sub = SubsystemHealth(
        name="diagnostics",
        status=SnapshotStatus.CRITICAL,
        summary="x",
        generated_at=datetime.datetime.now(tz=datetime.timezone.utc),
        findings=(
            OperationalHealthFinding(
                fingerprint="info",
                severity=FindingSeverity.INFO,
                category="c",
                message="m",
                related_subsystem="d",
            ),
            OperationalHealthFinding(
                fingerprint="crit",
                severity=FindingSeverity.CRITICAL,
                category="c",
                message="m",
                related_subsystem="d",
            ),
        ),
    )
    snap = hss._finalize([sub], purpose="summary", partial=False)
    assert snap.findings[0].severity is FindingSeverity.CRITICAL


# --- sync source isolation -------------------------------------------------


def test_safe_wraps_raising_builder() -> None:
    def boom() -> SubsystemHealth:
        raise RuntimeError("kaboom")

    sub = hss._safe(boom, "explodey", required=True)
    assert sub.name == "explodey"
    assert sub.status is SnapshotStatus.UNKNOWN
    assert sub.required is True


def test_failed_diagnostics_provider_is_isolated() -> None:
    """A provider that raises becomes a finding, not an exception."""
    name = "test_health_boom_provider"

    def _raiser() -> dict:
        raise RuntimeError("provider exploded")

    diagnostics_service.register(name, _raiser)
    try:
        sub = hss._diagnostics_subsystem()
    finally:
        diagnostics_service.unregister(name)

    assert sub.status is SnapshotStatus.DEGRADED
    assert sub.facts["failed_count"] >= 1
    assert any(f.related_provider == name for f in sub.findings)


# --- async source isolation ------------------------------------------------


async def test_collect_snapshot_isolates_async_timeout(monkeypatch) -> None:
    async def _slow() -> SubsystemHealth:
        await asyncio.sleep(5)
        raise AssertionError("should have timed out")

    monkeypatch.setattr(hss, "_database_subsystem", _slow)
    monkeypatch.setattr(hss, "DB_TIMEOUT", 0.01)

    snap = await hss.collect_snapshot(HealthSnapshotRequest())
    db = next(s for s in snap.subsystems if s.name == "database")
    assert db.status is SnapshotStatus.CRITICAL  # DB failure_status
    assert snap.partial is True
    # partial must never be reported as healthy.
    assert snap.status is not SnapshotStatus.HEALTHY


async def test_collect_snapshot_isolates_async_exception(monkeypatch) -> None:
    async def _broken() -> SubsystemHealth:
        raise RuntimeError("db down")

    monkeypatch.setattr(hss, "_database_subsystem", _broken)
    snap = await hss.collect_snapshot(HealthSnapshotRequest())
    db = next(s for s in snap.subsystems if s.name == "database")
    assert db.status is SnapshotStatus.CRITICAL
    assert snap.partial is True


# --- smoke: cached collection works in a bare env --------------------------


def test_collect_cached_smoke() -> None:
    snap = hss.collect_cached_snapshot(HealthSnapshotRequest())
    names = {s.name for s in snap.subsystems}
    # process-local subsystems are always present (no bot supplied -> no gateway)
    assert {"runtime", "tasks", "diagnostics", "startup", "ai", "consistency"} <= names
    assert "gateway" not in names
    assert snap.redaction_audience is HealthAudience.GUILD_ADMIN
    assert isinstance(snap.status, SnapshotStatus)


# --- PR4: grouped findings + opt-in errors subsystem -----------------------


def test_group_findings_collapses_shared_fingerprint() -> None:
    findings = [
        OperationalHealthFinding(
            fingerprint="dup",
            severity=FindingSeverity.ERROR,
            category="c",
            message="first",
            occurrence_count=2,
        ),
        OperationalHealthFinding(
            fingerprint="dup",
            severity=FindingSeverity.ERROR,
            category="c",
            message="second",
            occurrence_count=3,
        ),
        OperationalHealthFinding(
            fingerprint="solo",
            severity=FindingSeverity.INFO,
            category="c",
            message="x",
        ),
    ]
    out = hss._group_findings(findings)
    assert len(out) == 2
    dup = next(f for f in out if f.fingerprint == "dup")
    assert dup.occurrence_count == 5
    assert dup.message == "first"  # first occurrence wins for display


def test_group_findings_is_noop_for_unique() -> None:
    findings = [
        OperationalHealthFinding(
            fingerprint=f"u{i}",
            severity=FindingSeverity.WARNING,
            category="c",
            message="m",
        )
        for i in range(3)
    ]
    out = hss._group_findings(findings)
    assert [f.fingerprint for f in out] == ["u0", "u1", "u2"]
    assert all(f.occurrence_count == 1 for f in out)


def test_errors_subsystem_absent_by_default(monkeypatch) -> None:
    monkeypatch.delenv("HEALTH_GROUPED_FINDINGS", raising=False)
    snap = hss.collect_cached_snapshot(HealthSnapshotRequest())
    assert "errors" not in {s.name for s in snap.subsystems}


def test_errors_subsystem_groups_when_enabled(monkeypatch) -> None:
    monkeypatch.setenv("HEALTH_GROUPED_FINDINGS", "1")
    diagnostics_service.register(
        "recent_errors",
        lambda: {"recent": [{"level": "ERROR", "message": "KeyError: cache miss"}] * 3},
    )
    try:
        snap = hss.collect_cached_snapshot(
            HealthSnapshotRequest(audience=HealthAudience.PLATFORM_OWNER)
        )
    finally:
        diagnostics_service.unregister("recent_errors")
    errors = next(s for s in snap.subsystems if s.name == "errors")
    assert errors.facts["recent_error_count"] == 3
    assert errors.facts["group_count"] == 1
    assert any(f.occurrence_count == 3 for f in errors.findings)


def test_errors_subsystem_handles_absent_provider(monkeypatch) -> None:
    monkeypatch.setenv("HEALTH_GROUPED_FINDINGS", "1")
    # No recent_errors provider registered (cog setup not run in unit tests).
    snap = hss.collect_cached_snapshot(HealthSnapshotRequest())
    errors = next(s for s in snap.subsystems if s.name == "errors")
    assert errors.status is SnapshotStatus.HEALTHY
    assert errors.findings == ()


# --- PR5: bounded JSON payload for the AI tool -----------------------------


def test_snapshot_to_payload_is_bounded_and_json_serializable() -> None:
    import json

    snap = hss.collect_cached_snapshot(
        HealthSnapshotRequest(audience=HealthAudience.PLATFORM_OWNER),
    )
    payload = hss.snapshot_to_payload(snap)
    json.dumps(payload)  # enums/datetimes already coerced -> must not raise
    assert payload["schema_version"] == 1
    assert payload["audience"] == "platform_owner"
    assert isinstance(payload["generated_at"], str)  # ISO string, not datetime
    assert isinstance(payload["status"], str)
    assert all(isinstance(s["status"], str) for s in payload["subsystems"])
    assert len(payload["subsystems"]) <= 16
    assert len(payload["findings"]) <= 12


# --- consistency presentation: SKIPPED != "needs attention" ----------------


def test_consistency_subsystem_skipped_sections_are_not_needs_attention() -> None:
    """A SKIPPED consistency section ("not applicable / no data / no context",
    e.g. Bindings checked from a DM, or no binding_backfill rows) must NOT be
    rendered as a WARNING finding or counted as a "blocking section" — only
    WARNING/FATAL sections are actionable.  Regression for the misleading
    "3 blocking sections need attention" health surface.
    """
    from services import platform_consistency as pc

    blocking = (
        pc.SectionResult(
            name="Bindings",
            status=pc.SectionStatus.SKIPPED,
            summary="No guild context (DM invocation).",
            kind=pc.ReadinessKind.BINDINGS,
        ),
        pc.SectionResult(
            name="Binding backfill",
            status=pc.SectionStatus.SKIPPED,
            summary="no `binding_backfill` checkpoint rows.",
            kind=pc.ReadinessKind.BINDING_BACKFILL,
        ),
        pc.SectionResult(
            name="Config arbitration",
            status=pc.SectionStatus.WARNING,
            summary="calls_total=2; fallback=2; missing=0.",
            kind=pc.ReadinessKind.CONFIG_ARBITRATION,
        ),
    )
    sub = hss._build_consistency_subsystem(
        overall_value="warning",
        report_at=hss._now(),
        blocking=blocking,
        source="test",
    )
    # Only the real WARNING section is an actionable finding.
    assert len(sub.findings) == 1
    assert sub.findings[0].related_subsystem == "consistency"
    assert "Config arbitration" in sub.findings[0].message
    # Facts separate actionable from "not applicable".
    assert sub.facts["blocking_sections"] == 1
    assert sub.facts["skipped_sections"] == 2
    assert "Bindings" in sub.facts["skipped_section_names"]
    assert "Binding backfill" in sub.facts["skipped_section_names"]


def test_empty_consistency_cache_drives_degraded_with_no_attention(monkeypatch) -> None:
    """Document the false-alarm mechanism the startup fix targets.

    When the process-local consistency cache is empty (every fresh boot, since
    ``collect_report`` never runs at startup), ``_consistency_subsystem`` returns
    a required ``UNKNOWN``. ``derive_overall_status`` rule 3 then forces the whole
    snapshot to ``degraded`` — yet the summary lists no subsystem in ``attention:``
    (``UNKNOWN`` is not ``DEGRADED``/``CRITICAL``). That confusing "degraded with
    nothing to attend to" is exactly what production logged; the fix is to collect
    a *fresh* consistency report at startup instead of reading the empty cache.
    """
    from services import platform_consistency as pc

    monkeypatch.setattr(pc, "_LAST_REPORT", None)
    sub = hss._consistency_subsystem()
    assert sub.status is SnapshotStatus.UNKNOWN
    assert sub.required is True

    # Alongside healthy subsystems (the real boot shape — runtime/gateway/etc.
    # are HEALTHY), the required UNKNOWN triggers rule 3, not the all-unknown
    # rule 2.
    healthy = SubsystemHealth(
        name="runtime",
        status=SnapshotStatus.HEALTHY,
        summary="ok",
        generated_at=hss._now(),
        source="test",
        required=True,
    )
    subsystems = (healthy, sub)
    overall = hss.derive_overall_status(subsystems)
    assert overall is SnapshotStatus.DEGRADED
    # The smoking gun: degraded overall, but nothing named to attend to.
    summary = hss._overall_summary(overall, subsystems)
    assert summary == "Overall status: degraded."
    assert "attention" not in summary


def test_consistency_subsystem_all_skipped_has_no_findings() -> None:
    """If every blocking section is SKIPPED (e.g. health asked from a DM with no
    backfill rows), the subsystem surfaces zero "needs attention" findings.
    """
    from services import platform_consistency as pc

    blocking = (
        pc.SectionResult(
            name="Bindings",
            status=pc.SectionStatus.SKIPPED,
            summary="No guild context (DM invocation).",
            kind=pc.ReadinessKind.BINDINGS,
        ),
    )
    sub = hss._build_consistency_subsystem(
        overall_value="clean",
        report_at=hss._now(),
        blocking=blocking,
        source="test",
    )
    assert sub.findings == ()
    assert sub.facts["blocking_sections"] == 0
    assert sub.facts["skipped_sections"] == 1


def test_empty_diagnostics_registry_cannot_certify_health(monkeypatch):
    monkeypatch.setattr(diagnostics_service, "_PROVIDERS", {})
    empty = hss._diagnostics_subsystem()
    assert empty.required and empty.status is SnapshotStatus.UNKNOWN
    assert empty.facts == {"provider_count": 0, "failed_count": 0}
    assert "startup" in empty.summary
    assert derive_overall_status(
        (_sub("other", SnapshotStatus.HEALTHY), empty), partial=False
    ) is SnapshotStatus.DEGRADED


def test_lazy_diagnostics_reports_only_providers_actually_sampled(monkeypatch):
    monkeypatch.setattr(diagnostics_service, "_PROVIDERS", {})

    def first():
        diagnostics_service.register("private-second", lambda: {})
        return {}

    diagnostics_service.register("private-first", first)
    for count in (1, 2, 2):
        sample = hss._diagnostics_subsystem()
        assert sample.status is SnapshotStatus.HEALTHY
        assert sample.facts["provider_count"] == count
        assert sample.summary.startswith(f"{count} registered provider")
        assert "first used" in sample.summary and "private-" not in sample.summary

    diagnostics_service.register("private-failure", lambda: {"_error": "secret"})
    failed = hss._diagnostics_subsystem()
    assert failed.status is SnapshotStatus.DEGRADED
    assert failed.summary == "1 of 3 registered providers failing"
    assert failed.findings[0].related_provider == "private-failure"


def test_admin_payload_omits_provider_identity_even_in_fingerprints(monkeypatch):
    import json

    name = "owner-only-provider"
    monkeypatch.setattr(diagnostics_service, "_PROVIDERS", {name: lambda: {"_error": "private-detail"}})
    sample = hss._diagnostics_subsystem()
    raw = hss._finalize([sample], purpose="summary", partial=False)
    admin = hss.project_for_audience(raw, HealthAudience.GUILD_ADMIN)
    public = hss.project_for_audience(raw, HealthAudience.PUBLIC)
    for projected in (admin, public):
        payload = json.dumps(hss.snapshot_to_payload(projected))
        assert name not in payload and "private-detail" not in payload
    for findings in (admin.findings, admin.subsystems[0].findings):
        assert len(findings) == 1
        assert findings[0].fingerprint == "diagnostics.provider_failed"
        assert findings[0].severity is FindingSeverity.ERROR
    owner = hss.project_for_audience(raw, HealthAudience.PLATFORM_OWNER)
    assert name in owner.findings[0].fingerprint
    assert owner.subsystems[0].findings[0].related_provider == name
