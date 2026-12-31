"""Flag direct Discord assignment seams until all writers use grant receipts."""

import ast
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "disbot"
# Explicitly include compensation. Even "undo" can erase another grant.
EXPECTED = Counter({
    ("services/automation_executor.py", "_handle_assign_role", "add_roles"): 1,
    ("services/automation_executor.py", "_handle_remove_role", "remove_roles"): 1,
    ("services/reaction_role_service.py", "_apply_in_turn", "add_roles"): 2,
    ("services/reaction_role_service.py", "_apply_in_turn", "remove_roles"): 2,
    ("services/role_automation.py", "_apply_single", "add_roles"): 1,
    ("services/role_automation.py", "_apply_single", "remove_roles"): 1,
    ("services/role_grants_service.py", "_grant", "add_roles"): 1,
    ("services/role_grants_service.py", "_expire", "remove_roles"): 1,
})


def _writers(node, scope="<module>"):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        scope = node.name
    if isinstance(node, ast.Attribute) and node.attr in {"add_roles", "remove_roles"}:
        yield scope, node.attr
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr in {"edit", "edit_member"} and any(k.arg == "roles" for k in node.keywords):
            yield scope, "replace"
    for child in ast.iter_child_nodes(node):
        yield from _writers(child, scope)


def test_direct_assignment_inventory():
    found = Counter(
        (path.relative_to(ROOT).as_posix(), scope, operation)
        for path in ROOT.rglob("*.py")
        for scope, operation in _writers(ast.parse(path.read_bytes(), filename=str(path)))
    )
    assert found == EXPECTED, (found - EXPECTED, EXPECTED - found)


def test_guard_sees_replacement_and_method_alias():
    assert list(_writers(ast.parse("apply = member.add_roles\nmember.edit(roles=[])"))) == [
        ("<module>", "add_roles"), ("<module>", "replace")
    ]
