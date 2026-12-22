#!/usr/bin/env python3.10
"""Scan ``disbot/cogs/**`` for the command surface (stdlib, AST only).

Produces the data behind the dashboard's `/commands` cog-and-command explorer:
every cog, the commands it declares, each command's **invocation type**
(prefix / slash / both), and whether it is **button-backed** (a panel action or a
command that opens a Discord UI view). Never imports ``disbot`` — pure AST, so it
runs in CI with no extra dependencies.

Invocation type is read from the decorator:

* ``@commands.command`` / ``@commands.group``            -> ``prefix``
* ``@app_commands.command`` / ``@app_commands.group``    -> ``slash``
* ``@commands.hybrid_command`` / ``@commands.hybrid_group`` -> ``both``
* ``@<group>.command`` / ``@<group>.group``              -> subcommand (inherits
  the parent group's type)

Button-backed is the project's own model (see
``core/runtime/command_surface_ledger.py``): a command declared
``extras={"classification": "panel_action"}`` *is* a panel button's action, and a
command whose body opens a view (``panel_manager`` / ``send_panel`` / ``*View(`` /
``view=``) shows buttons. Either makes ``button_backed`` true.

Reliability (Q-0105): **unverified** — confirm against the live ledger a few times
before trusting it; delete this seam if it drifts. It is a convenience generator.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
COGS_DIR = REPO_ROOT / "disbot" / "cogs"

# decorator path -> (invocation type, is_group)
_COMMAND_DECORATORS: dict[str, tuple[str, bool]] = {
    "commands.command": ("prefix", False),
    "command": ("prefix", False),
    "commands.hybrid_command": ("both", False),
    "hybrid_command": ("both", False),
    "app_commands.command": ("slash", False),
    "commands.group": ("prefix", True),
    "group": ("prefix", True),
    "commands.hybrid_group": ("both", True),
    "hybrid_group": ("both", True),
    "app_commands.group": ("slash", True),
    # module-level registrations (e.g. bot1.py's @bot.command / @bot.tree.command)
    "bot.command": ("prefix", False),
    "bot.group": ("prefix", True),
    "bot.tree.command": ("slash", False),
    "tree.command": ("slash", False),
}
_SUBCOMMAND_LEAVES = {"command", "group", "subcommand"}
# Group *constructors* assigned to a class attribute (vs. the decorated-method form
# handled by _COMMAND_DECORATORS). discord.py slash groups are very commonly declared
# as a class attribute — ``my_group = app_commands.Group(name="…", …)`` — with their
# subcommands decorated ``@my_group.command(…)``. The decorator-only scan missed both
# the group and every subcommand under it (BUG-0023 slash under-coverage). Maps the
# constructor's dotted path -> invocation type.
_GROUP_CONSTRUCTORS: dict[str, str] = {
    "app_commands.Group": "slash",
    "Group": "slash",
    "commands.HybridGroup": "both",
    "HybridGroup": "both",
}
_PANEL_TOKENS = ("panel_manager", "send_panel", "View(", "view=")
# Acronym-aware CamelCase -> snake_case: split before a Capitalised word that
# follows an acronym run (HTTPServer -> HTTP_Server) and between a lower/digit
# and a capital (RockPaper -> Rock_Paper); an acronym (+digit) run stays whole.
_ACRONYM_BOUNDARY_RE = re.compile(r"([A-Z]+)([A-Z][a-z])")
_WORD_BOUNDARY_RE = re.compile(r"([a-z0-9])([A-Z])")

# Cog classes whose derived snake_case name is NOT their registry subsystem key.
# These cogs belong to a parent subsystem (the split into sub-cogs is an
# implementation detail), so the dashboard joins them to the parent's registry
# entry (emoji / display name / routing key) instead of rendering them generic.
# Verified against utils/subsystem_registry.py: ``btd6`` ("BTD6 Assistant") and
# ``rps_tournament`` ("Rock Paper Scissors") are real subsystem keys. Cogs whose
# parent is genuinely ambiguous (ParagonCog / SetupCog / HermesCog) are NOT mapped
# here — they stay in check_dashboard_data's unresolved allow-list, by intent.
_COG_SUBSYSTEM_OVERRIDES: dict[str, str] = {
    "BTD6EventsCog": "btd6",
    "BTD6OpsCog": "btd6",
    "BTD6ReferenceCog": "btd6",
    "BTD6StrategyCog": "btd6",
    "RockPaperScissorsCog": "rps_tournament",
}


def _truncate(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _cog_to_subsystem(class_name: str) -> str:
    """Normalise a cog class name to its snake_case subsystem key.

    An explicit override wins first (a sub-cog whose registry subsystem is its
    parent's, e.g. ``BTD6EventsCog`` -> ``btd6``). Otherwise acronym-aware so a
    run of capitals stays together: ``AICog`` -> ``ai``, ``BTD6Cog`` -> ``btd6``,
    ``XPCog`` -> ``xp`` — the snake_case keys the SUBSYSTEMS registry actually
    uses, not ``a_i`` / ``b_t_d6`` / ``x_p``. This makes the dashboard's
    cog->subsystem join (header emoji/name + the routing key) resolve instead of
    silently falling back to a generic card.
    """
    if class_name in _COG_SUBSYSTEM_OVERRIDES:
        return _COG_SUBSYSTEM_OVERRIDES[class_name]
    base = class_name[:-3] if class_name.endswith("Cog") else class_name
    step1 = _ACRONYM_BOUNDARY_RE.sub(r"\1_\2", base)
    return _WORD_BOUNDARY_RE.sub(r"\1_\2", step1).lower()


def _is_cog(class_node: ast.ClassDef) -> bool:
    """True if the class subclasses ``commands.Cog`` (a real, loadable cog).

    A command-bearing *mixin* (e.g. ``PlatformCommandsMixin``) returns False — its
    commands are real (inherited by a cog) but it is not itself a loaded cog, so it
    must not inflate the cog count.
    """
    for base in class_node.bases:
        node: ast.expr = base
        while isinstance(node, ast.Attribute):
            if node.attr.endswith("Cog"):
                return True
            node = node.value
        if isinstance(node, ast.Name) and node.id.endswith("Cog"):
            return True
    return False


def _decorator_path(dec: ast.expr) -> str:
    """Dotted path of a decorator, e.g. ``commands.command`` or ``mygroup.command``."""
    node = dec.func if isinstance(dec, ast.Call) else dec
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def _kwarg(call: ast.Call | None, name: str) -> object:
    if call is None:
        return None
    for kw in call.keywords:
        if kw.arg == name:
            try:
                return ast.literal_eval(kw.value)
            except (ValueError, TypeError, SyntaxError):
                return None
    return None


def _classification(call: ast.Call | None) -> str:
    extras = _kwarg(call, "extras")
    if isinstance(extras, dict):
        value = extras.get("classification") or extras.get("alias_classification")
        if isinstance(value, str):
            return value
    return ""


def _docstring_first_line(method: ast.AST) -> str:
    doc = (
        ast.get_docstring(method)
        if isinstance(method, ast.FunctionDef | ast.AsyncFunctionDef)
        else None
    )
    return doc.strip().splitlines()[0] if doc else ""


def _find_groups(body: list[ast.stmt]) -> dict[str, tuple[str, str]]:
    """Map a group *method/function* name -> (command name, invocation type).

    Works on a class body OR a module body (the unified ``/btd6`` tree declares
    its groups at module level). A fixpoint pass resolves *nested* groups: a
    ``@<parent>.group(...)`` decorated function inherits the parent group's type,
    but only once the parent itself is known — so we re-scan until no new group is
    discovered (e.g. ``btd6`` -> ``strat`` -> its subcommands).
    """
    groups: dict[str, tuple[str, str]] = {}
    changed = True
    while changed:
        changed = False
        for item in body:
            if not isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            if item.name in groups:
                continue
            for dec in item.decorator_list:
                path = _decorator_path(dec)
                call = dec if isinstance(dec, ast.Call) else None
                spec = _COMMAND_DECORATORS.get(path)
                if spec and spec[1]:  # a top-level group decorator
                    name = _kwarg(call, "name")
                    gname = name if isinstance(name, str) else item.name
                    groups[item.name] = (gname, spec[0])
                    changed = True
                    break
                parts = path.split(".")
                if len(parts) == 2 and parts[0] in groups and parts[1] == "group":
                    # nested subcommand-group — inherits the parent group's type.
                    _parent, ptype = groups[parts[0]]
                    name = _kwarg(call, "name")
                    gname = name if isinstance(name, str) else item.name
                    groups[item.name] = (gname, ptype)
                    changed = True
                    break
    return groups


def _find_attr_groups(
    body: list[ast.stmt],
) -> dict[str, tuple[str, str, str, str | None]]:
    """Map an attribute-assigned group var -> (command name, type, brief, parent var).

    Catches the ``my_group = app_commands.Group(name="…", description="…")`` form
    (and ``HybridGroup``) that ``_find_groups`` (decorated *methods* only) misses —
    in a class body OR a module body (the unified ``/btd6`` slash tree assigns its
    groups, including nested ``parent=…`` subgroups, at module level). The variable
    name is the key because subcommands reference it as ``@my_group.command`` ->
    the same ``parts[0]`` lookup ``_scan_method`` already does. ``parent var`` is
    the variable name of the ``parent=`` group when set (else None), so a nested
    slash subgroup is recorded under its parent rather than as a second top-level.
    """
    out: dict[str, tuple[str, str, str, str | None]] = {}
    for item in body:
        targets: list[str] = []
        value: ast.expr | None = None
        if isinstance(item, ast.Assign):
            value = item.value
            for tgt in item.targets:
                if isinstance(tgt, ast.Name):
                    targets.append(tgt.id)
        elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
            value = item.value
            targets.append(item.target.id)
        if not targets or not isinstance(value, ast.Call):
            continue
        kind = _GROUP_CONSTRUCTORS.get(_decorator_path(value))
        if kind is None:
            continue
        name = _kwarg(value, "name")
        desc = _kwarg(value, "description")
        brief = desc if isinstance(desc, str) else ""
        parent_var: str | None = None
        for kw in value.keywords:
            if kw.arg == "parent" and isinstance(kw.value, ast.Name):
                parent_var = kw.value.id
        for var in targets:
            cmd_name = name if isinstance(name, str) else var
            out[var] = (cmd_name, kind, brief, parent_var)
    return out


#: Check decorator -> who may run the command; ``perms_or_owner`` names a permission.
_ACCESS_CHECKS: dict[str, str] = {
    "is_owner": "owner",
    "admin_or_owner": "administrator",
    "app_admin_or_owner": "administrator",
    "is_admin_or_owner": "administrator",
    "staff_or_owner": "staff",
    "_require_mod": "moderator",
    "_require_mod_slash": "moderator",
}
_PERMISSION_CHECKS = frozenset(
    {"perms_or_owner", "app_perms_or_owner", "has_permissions", "default_permissions"},
)


def _access(method: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """Who the command's own check lets in, or ``""`` when it declares none."""
    for dec in method.decorator_list:
        leaf = _decorator_path(dec).rsplit(".", 1)[-1]
        if leaf in _ACCESS_CHECKS:
            return _ACCESS_CHECKS[leaf]
        if leaf in _PERMISSION_CHECKS and isinstance(dec, ast.Call):
            named = [kw.arg for kw in dec.keywords if kw.arg]
            if named:
                return named[0]
    return ""


def _scan_method(
    method: ast.AST,
    source: str,
    groups: dict[str, tuple[str, str]],
) -> dict | None:
    if not isinstance(method, ast.FunctionDef | ast.AsyncFunctionDef):
        return None
    kind: str | None = None
    is_group = False
    parent: str | None = None
    call: ast.Call | None = None
    for dec in method.decorator_list:
        path = _decorator_path(dec)
        spec = _COMMAND_DECORATORS.get(path)
        if spec is not None:
            kind, is_group = spec
            call = dec if isinstance(dec, ast.Call) else None
            break
        parts = path.split(".")
        if len(parts) == 2 and parts[0] in groups and parts[1] in _SUBCOMMAND_LEAVES:
            parent, kind = groups[parts[0]]
            is_group = parts[1] == "group"
            call = dec if isinstance(dec, ast.Call) else None
            break
    if kind is None:
        return None
    name = _kwarg(call, "name")
    cmd_name = name if isinstance(name, str) else method.name
    aliases = _kwarg(call, "aliases")
    brief = _kwarg(call, "brief") or _kwarg(call, "description") or _kwarg(call, "help")
    if not isinstance(brief, str) or not brief:
        brief = _docstring_first_line(method)
    classification = _classification(call)
    body = ast.get_source_segment(source, method) or ""
    has_panel = any(tok in body for tok in _PANEL_TOKENS)
    return {
        "name": cmd_name,
        "type": kind,
        "is_group": is_group,
        "parent": parent,
        "access": _access(method),
        "aliases": (
            [a for a in aliases if isinstance(a, str)]
            if isinstance(aliases, list)
            else []
        ),
        "brief": _truncate(brief, 160),
        "classification": classification,
        "has_panel": has_panel,
        "button_backed": classification == "panel_action" or has_panel,
    }


def _scan_body(
    body: list[ast.stmt],
    source: str,
    *,
    cog_name: str,
    file: str,
    subsystem: str,
    is_cog: bool,
) -> dict | None:
    """Scan a class OR module body for its command surface (shared by both).

    The unified ``/btd6`` tree declares its groups + subcommands at module level,
    so the same group resolution that handled cog class attributes now serves both.
    """
    groups = _find_groups(body)
    attr_groups = _find_attr_groups(body)
    # Attribute-assigned groups feed subcommand resolution the same way method
    # groups do (``@<var>.command`` -> parent lookup on ``parts[0]``).
    groups.update(
        {var: (name, kind) for var, (name, kind, _b, _p) in attr_groups.items()},
    )
    commands: list[dict] = []
    # Synthesize a record for each attribute-assigned group so it is counted like a
    # decorated-method group (which _scan_method already emits). The bot's live tree
    # counts the group itself plus each subcommand (BUG-0023 reconciliation); a
    # nested ``parent=…`` slash group is parented to its parent group's name.
    for _var, (name, kind, brief, parent_var) in attr_groups.items():
        parent_name: str | None = None
        if parent_var is not None and parent_var in attr_groups:
            parent_name = attr_groups[parent_var][0]
        elif parent_var is not None and parent_var in groups:
            parent_name = groups[parent_var][0]
        commands.append(
            {
                "name": name,
                "type": kind,
                "is_group": True,
                "parent": parent_name,
                "access": "",
                "aliases": [],
                "brief": _truncate(brief, 160),
                "classification": "",
                "has_panel": False,
                "button_backed": False,
            },
        )
    for item in body:
        cmd = _scan_method(item, source, groups)
        if cmd is not None:
            commands.append(cmd)
    if not commands:
        return None
    commands.sort(key=lambda c: (c["parent"] or "", c["name"]))
    return {
        "cog": cog_name,
        "file": file,
        "subsystem": subsystem,
        "is_cog": is_cog,
        "commands": commands,
    }


def _scan_class(class_node: ast.ClassDef, source: str, rel_path: str) -> dict | None:
    return _scan_body(
        class_node.body,
        source,
        cog_name=class_node.name,
        file=rel_path,
        subsystem=_cog_to_subsystem(class_node.name),
        is_cog=_is_cog(class_node),
    )


def _module_subsystem(rel_path: str) -> str:
    """Subsystem key for a module-level command tree, by package path.

    The unified ``/btd6`` tree lives in ``disbot/cogs/btd6/_unified.py``; anything
    under a ``cogs/<key>/`` *package* belongs to that subsystem so the dashboard
    joins it to the right card rather than rendering a generic ``(_unified.py)``.
    A top-level ``cogs/<file>.py`` module (not a package) names no subsystem.
    """
    norm = rel_path.replace("\\", "/")
    marker = "disbot/cogs/"
    if marker in norm:
        rest = norm.split(marker, 1)[1]
        head = rest.split("/", 1)[0]
        if "/" in rest and not head.endswith(".py"):
            return head
    return ""


def _scan_module(tree: ast.Module, source: str, rel_path: str) -> dict | None:
    """Scan module-level commands (e.g. ``bot1.py``; the unified ``/btd6`` tree)."""
    return _scan_body(
        tree.body,
        source,
        cog_name=f"({Path(rel_path).name})",
        file=rel_path,
        subsystem=_module_subsystem(rel_path),
        is_cog=False,
    )


def scan_commands(repo_root: Path = REPO_ROOT) -> list[dict]:
    """Return one record per cog/module that declares commands."""
    cogs_dir = repo_root / "disbot" / "cogs"
    files = sorted(cogs_dir.rglob("*.py"))
    bot1 = repo_root / "disbot" / "bot1.py"
    if bot1.exists():
        files.append(bot1)
    out: list[dict] = []
    for path in files:
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source)
        except (OSError, SyntaxError):
            continue
        rel = path.relative_to(repo_root).as_posix()
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                cog = _scan_class(node, source, rel)
                if cog is not None:
                    out.append(cog)
        module = _scan_module(tree, source, rel)
        if module is not None:
            out.append(module)
    out.sort(key=lambda c: c["cog"])
    return out


def summarise(cogs: list[dict]) -> dict:
    """Aggregate counts across all scanned cogs/commands."""
    cmds = [c for cog in cogs for c in cog["commands"]]
    by_type: dict[str, int] = {}
    for c in cmds:
        by_type[c["type"]] = by_type.get(c["type"], 0) + 1
    return {
        "cogs": sum(1 for cog in cogs if cog.get("is_cog")),
        "command_classes": len(cogs),
        "commands": len(cmds),
        "top_level_prefix": sum(
            1 for c in cmds if c["type"] in ("prefix", "both") and not c["parent"]
        ),
        "subcommands": sum(1 for c in cmds if c["parent"]),
        "slash": sum(1 for c in cmds if c["type"] == "slash" and not c["parent"]),
        "by_type": by_type,
        "button_backed": sum(1 for c in cmds if c["button_backed"]),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan the cog command surface.")
    parser.add_argument("--summary", action="store_true", help="print counts only")
    args = parser.parse_args(argv)
    cogs = scan_commands()
    if args.summary:
        print(json.dumps(summarise(cogs), indent=2))
    else:
        print(json.dumps({"summary": summarise(cogs), "cogs": cogs}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
