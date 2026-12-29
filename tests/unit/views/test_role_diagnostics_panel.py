"""Role DiagnosticsPanel — the operator's window into role-automation health.

Pins the pure ``_format_preflight`` summary so the panel surfaces the exact
blockers ``role_automation.apply`` enforces before mutating (missing Manage
Roles / role above the bot / configured role gone) — the live diagnostic for
the "role_automation.apply failed for member" degradation.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from services.role_automation import PreflightResult
from views.roles.diagnostics_panel import _format_pickups, _format_preflight


def test_format_preflight_flags_missing_manage_roles():
    out = _format_preflight(PreflightResult(bot_has_manage_roles=False))
    assert "Manage Roles" in out
    assert out.startswith("🔴")


def test_format_preflight_all_clear():
    out = _format_preflight(PreflightResult(bot_has_manage_roles=True))
    assert out.startswith("🟢")


def test_format_preflight_reports_hierarchy_and_missing():
    out = _format_preflight(
        PreflightResult(
            bot_has_manage_roles=True,
            hierarchy_blockers=("Veteran",),
            missing_roles=("Ghost",),
        ),
    )
    assert out.startswith("⚠️")
    assert "above my top role: Veteran" in out
    assert "missing: Ghost" in out


def test_retired_roles_cannot_hide_active_choices_or_trigger_archive_advice():
    rows = [{"role_id": n, "picked": 1, "removed": 0} for n in range(12)]
    with patch(
        "views.roles.diagnostics_panel.resources.resolve_role",
        side_effect=[None] * 6 + [SimpleNamespace(name=f"Role{n}") for n in range(6)],
    ):
        text = _format_pickups(object(), rows)
    assert "Role0" in text and "Role4" in text and "Role5" not in text
    assert "excluded from this list: 6" in text
    assert "archiv" not in text and "id:" not in text


def test_only_missing_roles_and_no_history_have_clear_empty_states():
    with patch(
        "views.roles.diagnostics_panel.resources.resolve_role", return_value=None
    ):
        text = _format_pickups(object(), [{"role_id": 77, "picked": 1, "removed": 0}])
    assert "No pickups" in text and "77" not in text
    assert "excluded" not in _format_pickups(object(), [])
