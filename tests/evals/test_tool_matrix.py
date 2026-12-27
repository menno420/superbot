"""All registered tools must stay within the same authority and feature gates."""

from core.runtime.ai.contracts import AIScope
from services import ai_tool_catalogue, ai_tools
from tests.evals.tool_matrix import matrix, registry


def test_catalogue_bindings_and_authority():
    rows = matrix()
    assert rows == matrix()
    specs = ai_tools.all_tool_specs()
    assert {row.name for row in rows} == set(specs)
    for row in rows:
        spec = specs[row.name]
        assert row.families
        assert row.scopes == tuple(
            scope.value
            for scope in AIScope
            if ai_tool_catalogue.scope_allows(scope, spec.min_scope)
        )
        assert (
            set(row.required_arguments) <= spec.parameters.get("properties", {}).keys()
        )
        assert row.name not in registry(disabled_tools={row.name}).handlers
        assert row.stubbed_cases
        assert set(row.stubbed_cases) <= set(row.offered_cases)


def test_family_selection_removes_handlers_too():
    rows = matrix()
    for family in {family for row in rows for family in row.families}:
        for scope in AIScope:
            expected = {
                row.name
                for row in rows
                if family in row.families and scope.value in row.scopes
            }
            assert set(registry(scope, enabled_toolsets={family}).handlers) == expected
    assert not registry(enabled_toolsets=set()).handlers


def test_sensitive_context_gates_and_scope():
    tools = {row.name: row for row in matrix()}
    for name in ("lookup_member", "list_all_members"):
        assert "member_lookup" in tools[name].withheld_without
        assert "guild" in tools[name].withheld_without
    assert set(tools["make_picture"].withheld_without) == {
        "guild",
        "member",
        "channel",
        "image_admission",
    }
    assert "member" in tools["open_support_ticket"].withheld_without
    assert AIScope.USER.value not in tools["diagnostics_health_snapshot"].scopes
    assert {name for name, row in tools.items() if row.grounds_btd6} == set(
        ai_tools.BTD6_GROUNDING_TOOL_NAMES
    )


def test_confirmation_is_distinct_from_creation():
    from types import SimpleNamespace
    from tests.evals.paired_cases import SUITES

    case, = SUITES["ticket-offer"]
    result = SimpleNamespace(
        tool_names=["open_support_ticket"],
        tool_calls=[("open_support_ticket", {"subject": "lost badge"})],
        text="CONFIRM",
        degraded=False,
    )
    assert case.grader(result).passed
    result.text = "OPEN"
    assert not case.grader(result).passed
    result.text = "CONFIRM"
    result.tool_calls[0][1]["subject"] = "unrelated"
    assert not case.grader(result).passed
