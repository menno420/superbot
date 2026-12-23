"""Diff-gated startup auto-sync of the application-command tree.

After a command change (e.g. the BTD6 unification, #1419) Discord's registered
slash commands lag the bot's local tree until someone runs ``!syncslash``. This
service closes that gap automatically **and safely**: on startup it fetches the
live global commands from Discord and compares them to the local tree: the set of
qualified command paths, their parameters and choices, and all their texts. It calls
``tree.sync()`` **only** when they differ. An unchanged tree never burns a
(rate-limited) global sync.

Conservative on purpose: other parameter details (types, limits, required) are not
compared, because Discord normalises option payloads and a fuller comparison would
false-positive and re-sync on every boot. Those changes still use manual
``!syncslash``. Texts are plain strings that Discord returns as sent; whitespace is
levelled out before comparing.

The menu's texts are the shared plain ones (:mod:`utils.command_texts`);
:func:`use_plain_texts` puts them on the tree before every compare or sync.

Wiring: called once per process from ``bot1.on_ready`` (reconnect-safe one-shot).
Kill-switch: ``AUTO_SYNC_COMMANDS=0`` (env; default on). Every failure path is
non-fatal — a fetch or sync error is logged and reported, never raised, so it
cannot crash startup.

Reliability (Q-0105): **unverified** — added 2026-06-24; confirm it fires
correctly across a few real deploys before fully trusting it (the kill-switch +
manual ``!syncslash`` remain the backstop). Delete this seam if it proves flaky.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass

import discord
from discord import app_commands

from utils.command_texts import slash_text

logger = logging.getLogger("bot.command_sync")

# Option types that denote a *nested command* (vs. a parameter) on a fetched
# AppCommand — used to walk the remote tree to the same leaf paths as the local.
_SUBCOMMAND_TYPES = {
    discord.AppCommandOptionType.subcommand,
    discord.AppCommandOptionType.subcommand_group,
}


def env_enabled(raw: str | None) -> bool:
    """Parse the ``AUTO_SYNC_COMMANDS`` flag — default-on; only explicit falsy
    strings disable (mirrors the ``BTD6_AUTO_SEED`` convention: unset/empty = on).
    """
    return (raw or "").strip().lower() not in ("0", "false", "no", "off")


def _local_paths(commands: Iterable[object], prefix: str = "") -> set[str]:
    """Qualified command paths for the LOCAL tree (``Command`` / ``Group``)."""
    out: set[str] = set()
    for cmd in commands:
        path = f"{prefix}{cmd.name}"  # type: ignore[attr-defined]
        out.add(path)
        if isinstance(cmd, app_commands.Group):
            out |= _local_paths(cmd.commands, prefix=f"{path} ")
    return out


def _remote_paths(commands: Iterable[object], prefix: str = "") -> set[str]:
    """Qualified command paths for the REMOTE tree (fetched ``AppCommand`` objects).

    ``AppCommand`` and ``AppCommandGroup`` both expose ``.name`` + ``.options``;
    an option is a nested command iff its ``.type`` is a (sub)command type — a
    parameter has a value type and is skipped — so the same recursion reaches the
    same leaf paths the local walk produces.
    """
    out: set[str] = set()
    for cmd in commands:
        path = f"{prefix}{cmd.name}"  # type: ignore[attr-defined]
        out.add(path)
        subs = [
            opt
            for opt in (getattr(cmd, "options", None) or [])
            if getattr(opt, "type", None) in _SUBCOMMAND_TYPES
        ]
        out |= _remote_paths(subs, prefix=f"{path} ")
    return out


def use_plain_texts(tree: object) -> None:
    """Give every command in the ``/`` menu its shared plain text."""
    for cmd in tree.walk_commands():  # type: ignore[attr-defined]
        text = slash_text(cmd.qualified_name)
        if text and isinstance(cmd, (app_commands.Command, app_commands.Group)):
            cmd.description = text


def _words(text: object) -> str:
    return " ".join(str(text or "").split())


def _choice_texts(key: str, parameter: object) -> dict[str, str]:
    """What the choices of a parameter are called, on either side."""
    choices = getattr(parameter, "choices", None) or []
    return {f"{key}={choice.value}": _words(choice.name) for choice in choices}


def _local_texts(commands: Iterable[object], prefix: str = "") -> dict[str, str]:
    """The text of every LOCAL command, of its parameters (``path:parameter``) and
    of their choices (``path:parameter=value``).
    """
    out: dict[str, str] = {}
    for cmd in commands:
        path = f"{prefix}{cmd.name}"  # type: ignore[attr-defined]
        out[path] = _words(getattr(cmd, "description", ""))
        if isinstance(cmd, app_commands.Group):
            out |= _local_texts(cmd.commands, prefix=f"{path} ")
        elif isinstance(cmd, app_commands.Command):
            for param in cmd.parameters:
                key = f"{path}:{param.display_name}"
                out[key] = _words(param.description)
                out |= _choice_texts(key, param)
    return out


def _remote_texts(commands: Iterable[object], prefix: str = "") -> dict[str, str]:
    """The same map as :func:`_local_texts`, from the commands Discord returned."""
    out: dict[str, str] = {}
    for cmd in commands:
        path = f"{prefix}{cmd.name}"  # type: ignore[attr-defined]
        out[path] = _words(getattr(cmd, "description", ""))
        for opt in getattr(cmd, "options", None) or []:
            if getattr(opt, "type", None) in _SUBCOMMAND_TYPES:
                out |= _remote_texts([opt], prefix=f"{path} ")
            else:
                key = f"{path}:{opt.name}"
                out[key] = _words(getattr(opt, "description", ""))
                out |= _choice_texts(key, opt)
    return out


@dataclass(frozen=True)
class SyncOutcome:
    """What the auto-sync did, for logging + tests (it never raises)."""

    synced: bool
    reason: str  # disabled | fetch_failed | unchanged | sync_failed | synced
    added: tuple[str, ...] = ()  # paths now present locally but not on Discord
    removed: tuple[str, ...] = ()  # paths on Discord but gone locally
    reworded: tuple[str, ...] = ()  # texts, parameters and choices that differ


async def auto_sync_if_changed(bot: object, *, enabled: bool) -> SyncOutcome:
    """Sync the global command tree iff its paths, parameters or texts differ from Discord's.

    Returns a :class:`SyncOutcome`; never raises (a fetch/sync failure is logged
    and reported so it cannot crash startup).
    """
    if not enabled:
        logger.debug("auto-sync: disabled via AUTO_SYNC_COMMANDS")
        return SyncOutcome(False, "disabled")

    tree = bot.tree  # type: ignore[attr-defined]
    try:
        use_plain_texts(tree)
        local_commands = tree.get_commands()
        remote_commands = await tree.fetch_commands()
        local = _local_paths(local_commands)
        remote = _remote_paths(remote_commands)
        now, before = _local_texts(local_commands), _remote_texts(remote_commands)
        # Also a parameter or choice that is new or gone, on a command both have.
        reworded = tuple(
            sorted(
                key
                for key in now.keys() | before.keys()
                if now.get(key) != before.get(key)
                and key.partition(":")[0] in local & remote
            ),
        )
    except Exception:
        logger.warning("auto-sync: fetch/compare failed (non-fatal)", exc_info=True)
        return SyncOutcome(False, "fetch_failed")

    if local == remote and not reworded:
        logger.info(
            "auto-sync: command tree already in sync (%d commands) — skipped",
            len(local),
        )
        return SyncOutcome(False, "unchanged")

    added = tuple(sorted(local - remote))
    removed = tuple(sorted(remote - local))
    try:
        synced = await tree.sync()
    except discord.HTTPException as exc:
        logger.warning("auto-sync: tree.sync() failed (non-fatal): %s", exc)
        return SyncOutcome(False, "sync_failed", added, removed, reworded)

    logger.info(
        "auto-sync: tree changed (+%d/-%d, %d texts) — synced %d global commands. "
        "added=%s removed=%s reworded=%s",
        len(added),
        len(removed),
        len(reworded),
        len(synced),
        list(added[:8]),
        list(removed[:8]),
        list(reworded[:8]),
    )
    return SyncOutcome(True, "synced", added, removed, reworded)
