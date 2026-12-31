"""The writer inventory is the cutover gate, so probe what it cannot see."""

from __future__ import annotations

import ast

import pytest

from tests.unit.invariants.test_role_writer_inventory import _writers


@pytest.mark.xfail(strict=True, reason="inventory only matches literal attributes")
@pytest.mark.parametrize(
    "source",
    [
        'getattr(member, "add_roles")(role)',
        'kwargs = {"roles": []}\nmember.edit(**kwargs)',
        "bot.http.add_role(guild_id, user_id, role_id)",
        "bot.http.remove_role(guild_id, user_id, role_id)",
        "role.delete()",
    ],
)
def test_inventory_sees_indirect_role_writes(source):
    assert list(_writers(ast.parse(source)))
