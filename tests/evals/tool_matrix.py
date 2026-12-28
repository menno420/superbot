"""Offline AI Lab inventory. Run via python -m tests.evals.tool_matrix.

Each row describes actual registered handlers and synthetic case exposure. A case
offering a spec is not proof of correct arguments, successful invocation or delivery.
All contexts are synthetic. No production handler or provider is called.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from types import SimpleNamespace
from unittest.mock import patch

if __name__ == "__main__":
    import os
    import sys
    from pathlib import Path

    os.environ.setdefault("DISCORD_BOT_TOKEN_PRODUCTION", "EVAL_TOKEN_PLACEHOLDER")
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "disbot"))

from core.runtime.ai import feature_flags
from core.runtime.ai.contracts import AIScope
from services import ai_gateway, ai_tool_catalogue, ai_tools
from tests.evals.cases import CASES
from tests.evals.paired_cases import SUITES


@dataclass(frozen=True)
class ToolCoverage:
    name: str
    families: tuple[str, ...]
    min_scope: str
    scopes: tuple[str, ...]
    withheld_without: tuple[str, ...]
    required_arguments: tuple[str, ...]
    freshness: str
    grounds_btd6: bool
    schema_bytes: int
    offered_cases: tuple[str, ...]
    stubbed_cases: tuple[str, ...]


def registry(scope=AIScope.SYSTEM, *, without="", **policy):
    """Build the real registry with independently controlled context and flags."""
    with (
        patch.object(
            feature_flags,
            "ai_server_member_lookup_enabled",
            return_value=without != "member_lookup",
        ),
        patch.object(
            ai_gateway,
            "image_guild_admitted",
            return_value=without != "image_admission",
        ),
    ):
        result = ai_tools.build_registry(
            scope=scope,
            guild_id=1,
            actor_id=2,
            guild=None if without == "guild" else SimpleNamespace(id=1),
            member=None if without == "member" else SimpleNamespace(id=2),
            channel=None if without == "channel" else SimpleNamespace(id=3),
            **policy,
        )
    names = [spec.name for spec in result.specs]
    if len(set(names)) != len(names) or set(names) != set(result.handlers):
        raise ValueError("spec/handler mismatch")
    if not all(callable(handler) for handler in result.handlers.values()):
        raise ValueError("non-callable handler")
    return result


def matrix() -> tuple[ToolCoverage, ...]:
    specs = ai_tools.all_tool_specs()
    catalogue = ai_tool_catalogue.CATALOGUE
    scopes = {scope: registry(scope).handlers for scope in AIScope}
    if (
        specs.keys() != catalogue.keys()
        or specs.keys() != scopes[AIScope.SYSTEM].keys()
    ):
        raise ValueError("catalogue and live registry disagree")
    missing = {
        key: registry(without=key).handlers
        for key in ("guild", "member", "channel", "member_lookup", "image_admission")
    }
    cases = [
        (f"{suite}/{case.id}", case)
        for suite, group in [("golden", CASES), *sorted(SUITES.items())]
        for case in group
    ]
    rows = []
    for name, spec in sorted(specs.items()):
        metadata = catalogue[name]
        offered = [
            (key, case)
            for key, case in cases
            if any(tool.name == name for tool in case.tools)
        ]
        schema = {
            "name": name,
            "description": spec.description,
            "parameters": spec.parameters,
        }
        rows.append(
            ToolCoverage(
                name,
                tuple(sorted(metadata.toolsets)),
                spec.min_scope.value,
                tuple(
                    scope.value
                    for scope, handlers in scopes.items()
                    if name in handlers
                ),
                tuple(key for key, handlers in missing.items() if name not in handlers),
                tuple(sorted(spec.parameters.get("required", ()))),
                metadata.freshness,
                metadata.grounding_domain == "btd6",
                len(
                    json.dumps(
                        schema, ensure_ascii=False, separators=(",", ":")
                    ).encode()
                ),
                tuple(key for key, _ in offered),
                tuple(key for key, case in offered if name in case.tool_results),
            )
        )
    return tuple(rows)


if __name__ == "__main__":
    print(json.dumps([asdict(row) for row in matrix()], indent=2))
