"""A setup draft in memory, with the identity rules of the real table.

A row keeps its ``id`` when the same slot is staged again, but gets a new ``seq``
(the upsert in ``utils/db/setup_draft.py``). Only the pair says "this exact row".
"""

from __future__ import annotations

from dataclasses import replace

from services.setup_draft import DraftOperationRow
from services.setup_operations import SetupOperation


def draft_row(op: SetupOperation, number: int) -> DraftOperationRow:
    return DraftOperationRow(
        id=number,
        seq=number,
        section_slug=None,
        staging_kind="manual",
        group_id=None,
        parent_seq=None,
        label=op.kind,
        op=op,
    )


def rows_of(*ops: SetupOperation) -> list[DraftOperationRow]:
    return [draft_row(op, number) for number, op in enumerate(ops, start=1)]


class DraftStore:
    """Stands in for ``services.setup_draft``: patch ``list_rows`` and ``discard``."""

    def __init__(self, *ops: SetupOperation) -> None:
        self.rows = rows_of(*ops)
        self._next = len(self.rows) + 1

    def stage(self, op: SetupOperation) -> None:
        self.rows.append(draft_row(op, self._next))
        self._next += 1

    def edit(self, number: int, op: SetupOperation) -> None:
        """Stage the slot of row *number* again: same id, new seq."""
        self.rows = [
            replace(row, seq=self._next, op=op) if row.id == number else row
            for row in self.rows
        ]
        self._next += 1

    async def list_rows(self, _guild_id: int) -> list[DraftOperationRow]:
        return list(self.rows)

    async def discard(self, _guild_id: int, rows: list[DraftOperationRow]) -> int:
        gone = {(row.id, row.seq) for row in rows}
        before = len(self.rows)
        self.rows = [row for row in self.rows if (row.id, row.seq) not in gone]
        return before - len(self.rows)
