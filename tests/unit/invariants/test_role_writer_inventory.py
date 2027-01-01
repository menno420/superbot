"""Flag direct Discord assignment seams until all writers use grant receipts."""

import ast
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "disbot"
# Explicitly include compensation. Even "undo" can erase another grant.
EXPECTED = Counter({
    ("services/automation_executor.py", "_apply_rule_role", "add_roles"): 1,
    ("services/automation_executor.py", "_apply_rule_role", "remove_roles"): 1,
    ("services/reaction_role_service.py", "_apply_in_turn", "add_roles"): 2,
    ("services/reaction_role_service.py", "_apply_in_turn", "remove_roles"): 2,
    ("services/role_automation.py", "_apply_single", "add_roles"): 1,
    ("services/role_automation.py", "_apply_single", "remove_roles"): 1,
    ("services/role_grants_service.py", "_grant", "add_roles"): 1,
    ("services/role_grants_service.py", "_expire", "remove_roles"): 1,
})


# Discord's HTTPClient uses singular names. Include references, not just
# calls, so binding a method to another name still shows up here.
METHODS = {"add_roles", "remove_roles", "add_role", "remove_role", "edit_member"}


def _replacement(call):
    if any(k.arg == "roles" for k in call.keywords):
        return True
    for kw in call.keywords:
        if kw.arg is not None:
            continue
        if isinstance(kw.value, ast.Dict) and any(
            isinstance(key, ast.Constant) and key.value == "roles"
            for key in kw.value.keys
        ):
            return True
        # An opaque **payload on member.edit requires human inspection.
        if isinstance(call.func, ast.Attribute):
            obj = call.func.value
            if (isinstance(obj, ast.Name) and obj.id in {"member", "fresh"}) or (
                isinstance(obj, ast.Attribute) and obj.attr == "member"
            ):
                return True
    return False


def _writers(node, scope="<module>"):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        scope = node.name
    if isinstance(node, ast.Attribute) and node.attr in METHODS:
        yield scope, node.attr
    if (
        isinstance(node, ast.Attribute) and node.attr == "delete"
        and isinstance(node.value, ast.Name) and node.value.id == "role"
    ):
        yield scope, "delete_role"
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr == "edit" and _replacement(node):
            yield scope, "replace"
        if isinstance(func, ast.Name) and func.id == "getattr" and len(node.args) >= 2:
            name = node.args[1]
            if isinstance(name, ast.Constant) and name.value in METHODS:
                yield scope, name.value
    for child in ast.iter_child_nodes(node):
        yield from _writers(child, scope)


def test_direct_assignment_inventory():
    found = Counter(
        (path.relative_to(ROOT).as_posix(), scope, operation)
        for path in ROOT.rglob("*.py")
        for scope, operation in _writers(ast.parse(path.read_bytes(), filename=str(path)))
    )
    expected = EXPECTED + Counter({
        ("services/role_lifecycle_service.py", "_apply_one", "delete_role"): 1
    })
    assert found == expected, (found - expected, expected - found)


def _guarded(fn):
    if not any(isinstance(d, ast.Name) and d.id == "one_at_a_time" for d in fn.decorator_list):
        return False
    body = fn.body[1:] if ast.get_docstring(fn) is not None else fn.body
    first = next((s for s in body if not isinstance(s, (ast.Import, ast.ImportFrom))), None)
    return (
        isinstance(first, ast.If)
        and ast.unparse(first.test) == "legacy_blocked(guild_id)"
        and isinstance(first.body[0], (ast.Return, ast.Raise))
    )


def test_legacy_writers_check_cutover_in_member_turn_before_side_effects():
    # Timer retirement is also a write even when called independently.
    required = {(path, scope) for path, scope, _ in EXPECTED}
    required.add(("services/role_grants_service.py", "retire_timer"))
    for path, scope in sorted(required):
        tree = ast.parse((ROOT / path).read_bytes())
        functions = [fn for fn in ast.walk(tree)
                     if isinstance(fn, ast.AsyncFunctionDef) and fn.name == scope]
        assert len(functions) == 1 and _guarded(functions[0]), (path, scope)


def test_guard_sees_replacements_aliases_and_lower_level_writes():
    source = """
apply = member.add_roles
member.edit(roles=[])
other.edit(**{"roles": []})
member.edit(**payload)
getattr(user, "remove_roles")(role)
http.add_role(guild, member, role)
http.remove_role(guild, member, role)
http.edit_member(guild, member, **data)
message.edit(**payload)
role.delete()
"""
    assert list(_writers(ast.parse(source))) == [
        ("<module>", name) for name in (
            "add_roles", "replace", "replace", "replace", "remove_roles",
            "add_role", "remove_role", "edit_member", "delete_role",
        )
    ]


def test_guard_refuses_late_wrong_scope_and_nonblocking_checks():
    for body in (
        "await save()\n    if legacy_blocked(guild_id): return False",
        "if legacy_blocked(user_id): return False",
        "if legacy_blocked(guild_id): warn()",
    ):
        fn = ast.parse(f"@one_at_a_time\nasync def write():\n    {body}").body[0]
        assert not _guarded(fn)
