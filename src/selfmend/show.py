"""Tables for the terminal."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from rich import box
from rich.table import Table
from rich.text import Text

from selfmend.scraper import Result, Value


def repairs_table(result: Result) -> Table:
    table = Table(box=box.SIMPLE_HEAD, pad_edge=False)
    for name in ("field", "was", "now", "sure", "why"):
        table.add_column(name, overflow="fold")
    for repair in result.repairs:
        table.add_row(
            repair.field,
            Text(repair.old, "dim"),
            Text(repair.new, "green"),
            f"{repair.confidence:.2f}",
            Text(repair.evidence),
        )
    for name, reason in result.refused.items():
        table.add_row(name, "", Text("refused", "red"), "", Text(reason))
    return table


def records_table(records: Sequence[Mapping[str, Value]]) -> Table:
    table = Table(box=box.SIMPLE_HEAD, pad_edge=False)
    for name in records[0] if records else ():
        table.add_column(name, overflow="fold")
    for record in records:
        table.add_row(*(Text("" if value is None else str(value)) for value in record.values()))
    return table
